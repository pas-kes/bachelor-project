# Protocol: `std::tie` vs. `std::array` for row comparisons (2026-10-08)

Branch `create_64bit_id_tie_to_array`, PR [#3577](https://github.com/ad-freiburg/qlever/pull/3577) (A4, merged on 2026-10-23). Measured from 2026-10-08 to 2026-10-19 on macOS and in a Linux container.

`LocatedTriples.cpp` compares rows of an `IdTable` with `std::tie(row[0], ...)`. `std::tie` cannot bind to the proxy objects that a split column returns instead of `Id&`. My first fix was a `std::array<Id, N>{row[0], ...}`, which copies the `Id`s, so I wanted to know if the comparisons get slower. The answer turned out to depend much more on the compiler than on the array.

Short result:

- Whether the array or `std::tie` is faster depends only on whether the compiler inlines `ValueId::compareThreeWay`, not on the array itself. With everything inlined all variants are equally fast.
- In the real loop (`mergeTriplesImpl`) `compareThreeWay` is not inlined with any of the three compilers. There the array is faster than `std::tie` on Apple Clang (49.7 against 67.7 ms) and g++ (53.6 against 109.3 ms) and as fast on clang 18.
- As soon as `compareThreeWay` is made inlinable (cheap case inline, the `LocalVocabIndex` case out of line), `std::tie` becomes 30 to 60 % faster and beats the array. For the planned split `Id` the array is among the slowest variants.
- So the PR keeps `std::tie` for `Id&` and stores proxies by value (variant B, which became `ad_utility::tie` with the trait `qlever::isProxy`). It is the same code as master for `Id&`.
- Bigger gains than the choice of the tuple: one three-way comparison per row instead of `lessThan` and `equal` (30 to 65 % of the comparison time), and the check for `LocalVocabIndex` (about half of the comparison time).

## 1. Question

1. Does `std::array` instead of `std::tie` make the row comparisons of `LocatedTriples` slower?
2. Why are the variants different, and does it hold on other compilers?
3. Which variant should the PR use, now and for the split layout?

## 2. Setup

Two benchmarks:

1. A micro benchmark (`benchmark/TieVsArrayBenchmark.cpp` and a standalone copy): the comparison of a located triple with a row of an `IdTable`, `<` and `==`, as in `LocatedTriples.cpp`. 5 million rows, row `i` is `(i/4, i/2, i)`, the triple is equal, one smaller or one larger in one of the three positions, so every comparison is decided in all three columns. Every variant is its own function that is not inlined. 15 runs in alternating order, median.
2. A realistic benchmark (`benchmarks/micro/tie_variants_benchmark/TieVariantsBenchmark.cpp`, not part of QLever): the loop of `LocatedTriplesPerBlock::mergeTriplesImpl`, a sorted block merged with sorted located triples (random data with a fixed seed, about one located triple per 100 rows), with the comparison lambdas inlined into the loop as in the real code. Blocks of about 100 000 and 3 million rows. Every variant has to give the same result as `std::tie`, otherwise the benchmark aborts.

The variants: `std::tie` (references), `std::tuple<Id, Id, Id>` (copies), `std::array<Id, 3>` (copies), a hand-written comparison of the entries one after the other ("helper", no tuple), "helper (bits)" without the `LocalVocabIndex` check (only a reference for what that check costs, wrong in general), A (`std::tie` for lvalues, a tuple of `Id`s for proxies) and B (a tuple of references for lvalues and of proxies for proxies, the code of `tieHelper`).

The rows of the realistic benchmark come from four sources: `Id&` from an `IdTable` (today), the real proxy `ConstIdRef` over three `IdColumnVector`s with the legacy `Id` ("bridge"), and a stand-in for the planned `SplitLayoutId` (datatype byte and 64-bit payload) as `Id&` and as proxy ("future").

Machines and compilers: Apple M5, Apple Clang with libc++, `-O3`, C++20. Linux: a container with `ubuntu:24.04` (the base image of QLever's `Dockerfile`) on the Docker VM of the same Mac, so aarch64, with g++ 13.3 and clang 18.1.3 and libstdc++.

## 3. Results

### 3.1 Micro benchmark on macOS

| Variant | `triple < row` | `triple == row` |
|---|---|---|
| `std::tie` (references) | 10.0 ms | 10.2 ms |
| `std::tuple<Id>` (copies) | 12.1 ms | 12.2 ms |
| `std::array<Id, 3>` (copies) | 6.9 ms | 7.2 ms |
| hand-written, `compareThreeWay` | 7.7 ms | 7.1 ms |

The array is faster (array/tie 0.64 to 0.73 in all runs, about 0.6 ns per row). In QLever's benchmark infrastructure (`TieVsArrayBenchmark -p`) it is the same: `<` 9.7 to 10.7 ms with tie and 6.6 to 7.6 ms with the array.

### 3.2 The reason: inlining

The tuple of copies is as slow as `std::tie`, so it is not references against copies. Tuple and array end in the same `ValueId::compareThreeWay`. The assembly of the benchmark loops shows the difference:

| Function | Instructions | Calls of `ValueId::compareThreeWay` |
|---|---|---|
| `std::tie` | 62 | 3 (one per element) |
| `std::tuple<Id>` | 73 | 3 |
| `std::array` | 264 | none on the normal path |
| hand-written | 287 | none on the normal path |

In the real `LocatedTriples.cpp` it is the same: master (tie) has 384 calls of `compareThreeWay`, the array version 324 calls and 11 % more code. With `-mllvm -inline-threshold=5000` everything is inlined, and then all variants are equally fast:

| Variant | default | everything inlined |
|---|---|---|
| `std::tie` `<` | 10.6 ms | 6.6 ms |
| `std::array` `<` | 7.0 ms | 6.6 ms |
| `std::tuple<Id>` `<` | 12.4 ms | 7.0 ms |
| `std::tie` `==` | 10.9 ms | 7.1 ms |
| `std::array` `==` | 7.8 ms | 7.3 ms |
| `std::tuple<Id>` `==` | 12.7 ms | 7.1 ms |

### 3.3 Micro benchmark on Linux

Median of 3 runs with 15 repetitions, 5 million rows, "normal" build and two ways to force the inlining (raised limits of the inliner, and `[[gnu::flatten]]` on the benchmark functions):

| Compiler | Comparison | Variant | normal | raised limits | `flatten` |
|---|---|---|---|---|---|
| g++ 13 | `<` | `std::tie` | 7.4 ms | 8.0 ms | 7.4 ms |
| g++ 13 | `<` | `std::array` | 8.3 ms | 8.2 ms | 6.8 ms |
| g++ 13 | `==` | `std::tie` | 5.5 ms | 6.1 ms | 6.0 ms |
| g++ 13 | `==` | `std::array` | 7.6 ms | 7.8 ms | 7.6 ms |
| clang 18 | `<` | `std::tie` | 10.9 ms | 6.3 ms | 10.9 ms |
| clang 18 | `<` | `std::array` | 13.1 ms | 6.7 ms | 6.3 ms |
| clang 18 | `==` | `std::tie` | 11.0 ms | 5.6 ms | 10.9 ms |
| clang 18 | `==` | `std::array` | 8.2 ms | 6.0 ms | 6.7 ms |

- g++ inlines `compareThreeWay` everywhere in these small functions, so forcing changes almost nothing. The array is a bit slower with `==` in all builds, I do not know why.
- With clang the times jump between about 6 ms and 11 to 13 ms depending on whether the call is inlined. With everything inlined tie and array take the same time.
- In the normal build the hand-written comparison is the fastest variant on Linux (5.9 and 6.7 ms for `<`).

This micro benchmark turned out to be misleading for g++: in the real `mergeTriplesImpl` g++ does not inline `compareThreeWay` (section 3.5).

### 3.4 Splitting `ValueId::compareThreeWay`

In the review Johannes suggested to keep only the cheap standard case in `compareThreeWay` (no `LocalVocabIndex` involved, compare the bits) and to always inline it, and to put the rest into a function that is not inlined:

```cpp
// the rare case, not inlined
AD_NO_INLINE QL_CONSTEXPR auto compareThreeWayOneIsLocalVocab(
    const ValueId& other) const {
  // both are LocalVocabIndex, or exactly one: unchanged code from before
}

// the common case, always inlined
AD_ALWAYS_INLINE QL_CONSTEXPR auto compareThreeWay(const ValueId& other) const {
  using enum Datatype;
  if (getDatatype() != LocalVocabIndex &&
      other.getDatatype() != LocalVocabIndex) {
    return ql::compareThreeWay(_bits, other._bits);
  }
  return compareThreeWayOneIsLocalVocab(other);
}
```

Micro benchmark on the Mac, two binaries run alternately 15 times (`compareThreeWay_split.patch`):

| Comparison | Variant | before | with the split |
|---|---|---|---|
| `triple < row` | `std::tie` | 10.8 ms [9.6..12.0] | 6.2 ms [6.1..7.4] |
| `triple < row` | `std::array<Id, 3>` | 8.0 ms [7.1..8.3] | 8.1 ms [7.9..9.0] |
| `triple == row` | `std::tie` | 10.1 ms [9.5..11.2] | 5.9 ms [5.7..6.3] |
| `triple == row` | `std::array<Id, 3>` | 8.2 ms [7.2..8.9] | 6.5 ms [6.3..6.9] |

`std::tie` gets about 40 % faster and is then the fastest variant, the array does not change for `<` because it was already inlined.

### 3.5 Realistic benchmark

First the real code. I compiled `LocatedTriples.cpp` of master (`std::tie`), of variant A and of the array version and counted the calls of `compareThreeWay` in the six `mergeTriplesImpl<...>` functions:

| Build | `std::tie` and A | array |
|---|---|---|
| Apple Clang | up to 8 calls | not checked |
| g++ 13 | 2, 4, 4, 6, 6, 8 | 2, 4, 4, 2, 2, 2 |
| clang 18 | 2, 4, 4, 6, 6, 8 | 2, 2, 2, 3, 3, 4 |

So `compareThreeWay` is not inlined in the real loop with any compiler (two calls per compared column), and master and A give exactly the same code.

The results, milliseconds for 20 million processed rows, median of 13 rounds (Apple Clang) and 9 rounds (Linux). Every cell is "without / with" the split of `compareThreeWay` from 3.4.

Rows from the `IdTable` (`Id&`), two comparisons per row as in `mergeTriplesImpl`:

| Variant | Apple Clang | g++ 13 | clang 18 |
|---|---|---|---|
| `std::tie` (master) | 67.7 / 47.0 | 109.3 / 44.2 | 70.8 / 71.0 |
| A | 67.6 / 46.4 | 107.8 / 44.3 | 71.0 / 70.4 |
| B | 67.6 / 46.9 | 107.9 / 44.3 | 70.4 / 73.9 |
| `std::array<Id, 3>` | 49.7 / 53.0 | 53.6 / 54.4 | 69.5 / 64.8 |
| helper | 69.8 / 43.4 | 95.9 / 41.8 | 72.4 / 44.4 |
| helper (bits) | 24.6 / 24.5 | 17.1 / 17.1 | 16.8 / 16.9 |

The same with one three-way comparison per row:

| Variant | Apple Clang | g++ 13 | clang 18 |
|---|---|---|---|
| `std::tie` (master) | 41.1 / 31.5 | 38.9 / 27.8 | 42.9 / 43.0 |
| A | 41.1 / 31.4 | 38.9 / 28.4 | 43.2 / 42.9 |
| B | 41.1 / 32.0 | 38.9 / 28.0 | 43.1 / 41.3 |
| `std::array<Id, 3>` | 34.4 / 32.7 | 33.3 / 37.5 | 45.8 / 40.6 |
| helper | 39.7 / 30.4 | 38.0 / 28.4 | 42.6 / 30.5 |
| helper (bits) | 18.3 / 17.2 | 16.9 / 16.8 | 25.2 / 25.2 |

The full merge with allocation of the result and copy of the rows (two comparisons):

| Variant | Apple Clang | g++ 13 | clang 18 |
|---|---|---|---|
| `std::tie` (master) | 94.2 / 75.7 | 130.7 / 99.7 | 129.1 / 116.3 |
| A | 94.3 / 74.6 | 130.4 / 99.7 | 131.2 / 116.7 |
| B | 96.1 / 75.5 | 129.8 / 99.6 | 130.4 / 115.9 |
| `std::array<Id, 3>` | 83.7 / 83.1 | 127.7 / 108.3 | 117.8 / 112.0 |
| helper | 95.5 / 69.1 | 140.0 / 97.2 | 117.5 / 86.6 |

Proxy rows of the bridge (`ConstIdRef` over `IdColumnVector`, legacy `Id`), two comparisons. `std::tie` does not compile here:

| Variant | Apple Clang | g++ 13 | clang 18 |
|---|---|---|---|
| A | 76.4 / 59.4 | 116.1 / 63.0 | 79.4 / 81.3 |
| B | 104.5 / 100.9 | 105.7 / 62.4 | 89.7 / 53.8 |
| `std::array<Id, 3>` | 60.8 / 67.4 | 63.4 / 76.0 | 77.3 / 72.2 |
| helper | 67.4 / 42.3 | 122.7 / 46.6 | 70.8 / 42.7 |

Future layout (stand-in for `SplitLayoutId`), two comparisons, build "without" only. Each cell is "`FutureId&` / proxy":

| Variant | Apple Clang | g++ 13 | clang 18 |
|---|---|---|---|
| `std::tie` | 66.9 / not possible | 48.0 / not possible | 73.8 / not possible |
| A | 67.1 / 59.5 | 45.3 / 50.6 | 70.8 / 56.6 |
| B | 67.0 / 70.2 | 47.0 / 59.2 | 70.7 / 60.7 |
| `std::array<Id, 3>` | 55.9 / 57.4 | 76.0 / 72.6 | 64.5 / 72.3 |
| helper | 44.9 / 44.9 | 55.1 / 51.2 | 37.6 / 37.9 |
| helper (bits) | 35.0 / 34.8 | 22.9 / 25.2 | 28.9 / 28.4 |

The raw numbers (all groups, both block sizes, minima) are in `benchmarks/micro/tie_variants_benchmark/results/`.

## 4. Interpretation and decision

- For `Id&` rows A and B are the same code and the same speed as `std::tie`, so they cost nothing today.
- The array is faster today only because `compareThreeWay` is not inlined in the real loop. It would be slower as soon as that is fixed, and it is among the slowest variants for the future layout on g++ and clang 18.
- So the PR uses B: the same code as master for `Id&`, and proxies stored by value. In the review it became the generic helper `ad_utility::tie` in `util/Tie.h`, with the trait `qlever::isProxy` (`util/IsProxy.h`) that a proxy type has to opt in to, so that other temporaries are rejected at compile time. A scan of the template instantiations of all 637 translation units with `clang-query` showed that only the row references of `IdTable` and `IdRef` are used with it, and all of them are marked.
- For proxies A is faster than B on Apple Clang and g++, but not everywhere (clang 18 with the split: 53.8 against 81.3 ms for the bridge proxy). The hand-written helper is the most robust choice, but it needs a change of the callers.
- The bigger levers are separate changes: inlining the cheap case of `compareThreeWay` (30 % on Apple Clang, 60 % on g++), one three-way comparison per row (30 to 65 % of the comparison time) and the `LocalVocabIndex` check (about half of the comparison time).
- Two builds of the same code can differ by up to 20 %. I only trust patterns that show up in several compilers or in both block sizes.

## 5. Limits

- Only aarch64 (the M5 Mac and the Docker VM on it, which shares the CPU with macOS), not x86-64. On Linux only libstdc++ with g++ 13.3 and clang 18.1.3, not all compilers of the CI and not libc++.
- `SplitLayoutId` was a stand-in, and the proxy rows were built from the real `IdColumnVector` but without an `IdTable` around them.
- Synthetic data (1 % located triples, no `LocalVocabIndex`).
- C++17 mode and GCC 8 were not tried.

## 6. Open points

Also in `plan/TODO_id_refactor_performance.md`.

- Measure A against B again with the real proxies of the split layout (now that `SplitLayoutId` and the split columns exist), with `TieVariantsBenchmark` and the real `mergeTriples`. The micro benchmark of 2026-11-20 (`LocatedTriplesMergeBenchmark`) shows `mergeTriples` 41 % slower with split columns than with 16-byte columns.
- Measure on x86-64 with the compilers of the CI (g++ 11 to 13, clang 16 to 21), with libc++ on Linux and in C++17 mode.
- The split of `ValueId::compareThreeWay`: effect on code size, joins and sort, the test suite, GCC 8 in C++17 mode. If it holds, it is a PR of its own.
- One three-way comparison per row in `mergeTriplesImpl`.
- A test on block level instead of the `LocalVocabIndex` check per comparison, if that is possible.

## 7. Reproduce

```bash
cd build
cmake --build . --target TieVsArrayBenchmark
./benchmark/TieVsArrayBenchmark -p
```

- Inlining check: add `-mllvm -inline-threshold=5000` to the compile command of the benchmark file.
- Linux: mount the repository into an `ubuntu:24.04` container under `/repo` (mounting it at its own path did not work), install `g++`, `clang`, `libboost1.83-dev` and `libicu-dev`, and compile the micro benchmark with the `-D` and `-I` flags of the ninja command of a test, plus the stubs for four functions that are never called on the normal path. For `flatten` add `-DFLATTEN=[[gnu::flatten]]`.
- Section 3.4: build `TieVsArrayBenchmark` at the tip of the branch, copy the binary, apply `compareThreeWay_split.patch`, build again and run both binaries alternately 15 times.
- Section 3.5 (all files in `benchmarks/micro/tie_variants_benchmark/`): on the Mac build `TieVariantsBenchmark` in two worktrees (without and with the patch) and run `python3 run_alternating_mac.py <without> <with> 13`. On Linux `linux/Dockerfile` builds the toolchain image, `linux/build.sh` compiles with the flags of `linux/flags_container.txt`, `linux/run_linux.py` runs the binaries alternately, and `linux/compile_real.sh` with `linux/analyze.py` counts the calls of `compareThreeWay` in the real `mergeTriplesImpl`.
