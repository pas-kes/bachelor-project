# Protocol: comparison of the proxies of split columns (2026-12-07)

Experiment for step P0 of the plan, on master `d002d306` (with #4065). Not a branch yet, the variants are patches in full clones under `~/dev-builds/qlever/checkouts/` (`p0-base`, `p0`, `pA`, `split16`). Measured on 2026-12-07 on an Apple M5, natively with Apple Clang and in Docker with GCC 13.3 (Ubuntu 24.04, the same image and flags as the `Dockerfile` of QLever).

The Sparqloscope profiles of 2026-12-04 put most of the extra time of the split layout into comparisons of the proxies `BasicIdRefWithRestrictedAccess` (groups A, B and G, points 1.9 and 1.10 of `TODO_id_refactor_performance.md`). GCC does not inline them, and every comparison builds a 16-byte `SplitLayoutId` on the stack. Here I check a fix with a micro benchmark and look at how far the proxies are then from a plain `Id`.

Short result:

- P0 compares the datatype byte and the payload directly from the two arrays, always inlined. Only if one side is a `LocalVocabIndex`, a function that is never inlined builds two `Id`s and calls `Id::compareThreeWay`. With GCC this makes the loops 3 to 20 times as fast. In Sparqloscope on dblp-medium the geometric mean of split against legacy goes from 2.87 to 1.62.
- With Apple Clang P0 gains 10 to 17 % in the search, the join and the sort, and almost nothing in the plain loops. Clang already inlined the proxy operators before.
- Variant A, only `AD_ALWAYS_INLINE` on the proxy operators and the rest delegated to `Id` as before, does not work with GCC. Everything is inlined, but the `Id` stays on the stack, because the rare path `compareThreeWayWithLocalVocab` takes it by reference. So P0 has to pass the bits by value to its rare path.
- With P0 the proxies are as fast as a column of 16-byte `Id`s (split16) in the search, the join and the comparison with an `Id` (0.99 to 1.06), and faster in `==` (0.26), because P0 has its own equality. What is left against legacy (1.03 to 1.33 in the engine functions, 3.6 for a plain `<`) is the comparison of the split `Id` itself, split16 has the same.

## 1. Question

1. Does a comparison of proxies without building an `Id` remove the slowdown with GCC?
2. Can it reuse `IdBase::compareThreeWay` of #4065, that is, is it enough to inline the proxy operators?
3. How far are the proxies of a split column then from a plain `Id`?

## 2. Variants

| Name | What |
|---|---|
| base | master `d002d306`, split layout |
| p0 | base plus the P0 patch in `IdRef.h` (`patches/p0_idref_inline_compare.patch`) |
| pA | base plus `AD_ALWAYS_INLINE` on `operator Id()`, `toId()`, `compareThreeWay(const Id&)`, `operator==` and `operator<=>` of the proxy, `==` as `compareThreeWay(...) == 0` |
| split16 | base with `IdColumnStorage` as `std::vector<Id>`, so 16-byte `SplitLayoutId`s in the columns and no proxies (`patches/split16_no_split_columns.patch`) |
| legacy | master `d002d306` without `USE_SPLIT_LAYOUT` |

P0 in detail: `compareThreeWay(const Id&)`, `operator==` and `operator<=>` (proxy with `Id` and proxy with proxy) and the C++17 operators call the private static functions `compareBits` and `equalBits` with the four values (datatype and payload of both sides). They check that neither datatype is `LocalVocabIndex`, then compare the datatypes and, if they are equal, the payloads (`equalBits`: both equal). All of them are `AD_ALWAYS_INLINE`. Otherwise they call `compareWithLocalVocab`, `AD_NO_INLINE`, which builds two `Id`s with `Id::fromBits` and calls `Id::compareThreeWay`. So the logic for `LocalVocabIndex` is not copied.

## 3. Setup

New benchmark `benchmark/IdRefCompareBenchmark.cpp`. It works on real `IdTable` columns, so the same code measures the proxies with the split layout and plain `Id`s with legacy and split16:

- 20M rows with 4 distinct values, comparison of neighbours with `<`, `<=>` and `==`, and of every element with an `Id` with `<` and `==`,
- `std::equal_range` in 20M sorted rows for 2M search values, once with the elements of a second column as search value (proxy against proxy, as in `IndexNestedLoopJoin::matchLeft`) and once with `Id`s,
- the real `zipperJoinWithUndef` over 2 x 20M sorted rows and `IdTableUtils::sort` of 5M rows,
- 20M rows of integers of which 1 % are a `LocalVocabIndex` (the rare path, without dereferencing the pointer).

Native: Release builds of the preset `release-split` in the clones (`p0-base/build-split`, `p0/build-split`), 15 runs in alternating order, median. The load was about 4 at the start (a build had just finished), so the native numbers have more noise than usual.

GCC: a builder image with the packages of the QLever `Dockerfile` plus ccache, the same `cmake` flags as the `Dockerfile` plus `-DUSE_SPLIT_LAYOUT=ON`. All five variants run in one container, 15 rounds in rotated order (base p0 pA split16 legacy, p0 pA split16 legacy base, ...), median. Load below 2 at the end.

## 4. Results

Apple Clang, ms, median of 15 runs:

| | base | p0 | p0 / base |
|---|---:|---:|---:|
| element < element | 12.05 | 11.98 | 0.99 |
| element <=> element | 10.67 | 10.53 | 0.99 |
| element == element | 9.41 | 8.21 | 0.87 |
| element < `Id` | 9.00 | 8.23 | 0.91 |
| element == `Id` | 6.51 | 6.12 | 0.94 |
| `equal_range`, elements | 614.96 | 510.01 | 0.83 |
| `equal_range`, `Id`s | 600.19 | 512.03 | 0.85 |
| `zipperJoinWithUndef` | 174.56 | 151.27 | 0.87 |
| `IdTableUtils::sort` | 386.20 | 349.47 | 0.90 |
| 1 % `LocalVocabIndex`, < | 13.43 | 13.68 | 1.02 |
| 1 % `LocalVocabIndex`, == | 10.99 | 8.71 | 0.79 |

GCC 13, ms, median of 15 runs:

| | base | p0 | pA | split16 | legacy | p0 / base | pA / base | p0 / split16 | p0 / legacy |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| element < element | 342.71 | 34.21 | 263.54 | 33.57 | 9.50 | 0.10 | 0.77 | 1.02 | 3.60 |
| element <=> element | 344.94 | 59.34 | 263.49 | 33.94 | 9.51 | 0.17 | 0.76 | 1.75 | 6.24 |
| element == element | 203.71 | 8.65 | 263.66 | 33.62 | 6.41 | 0.04 | 1.29 | 0.26 | 1.35 |
| element < `Id` | 180.58 | 31.89 | 180.75 | 31.98 | 9.40 | 0.18 | 1.00 | 1.00 | 3.40 |
| element == `Id` | 180.45 | 8.43 | 180.63 | 30.74 | 5.14 | 0.05 | 1.00 | 0.27 | 1.64 |
| `equal_range`, elements | 1531.11 | 560.06 | 1331.73 | 560.51 | 447.15 | 0.37 | 0.87 | 1.00 | 1.25 |
| `equal_range`, `Id`s | 973.47 | 552.35 | 978.33 | 548.14 | 443.53 | 0.57 | 1.01 | 1.01 | 1.25 |
| `zipperJoinWithUndef` | 1391.25 | 154.81 | 1495.28 | 146.80 | 149.72 | 0.11 | 1.07 | 1.05 | 1.03 |
| `IdTableUtils::sort` | 1630.83 | 468.52 | 1712.68 | 428.10 | 353.28 | 0.29 | 1.05 | 1.09 | 1.33 |
| 1 % `LocalVocabIndex`, < | 342.57 | 15.75 | 263.93 | 14.33 | 9.62 | 0.05 | 0.77 | 1.10 | 1.64 |
| 1 % `LocalVocabIndex`, == | 203.50 | 11.73 | 264.26 | 10.26 | 7.40 | 0.06 | 1.30 | 1.14 | 1.59 |

Functions that are not inlined, counted with `nm` in the GCC binaries of the benchmark:

| | base | p0 | pA |
|---|---:|---:|---:|
| `compareThreeWay` of the proxy | 9 | 0 | 0 |
| `operator<=>`, `operator==`, `toId` of the proxy | 0 | 0 | 0 |
| rare path (`compareWithLocalVocab` or `compareThreeWayWithLocalVocab`) | 0 | 3 | 1 |

In the Clang binaries none of the proxy functions is out of line, before and after.

## 5. Why variant A does not help

In pA everything is inlined, and `element < Id` is still exactly as slow as in base (180 ms). The assembly of the loop (`countLessThanId`) shows why: per element GCC stores the payload and the datatype into a `SplitLayoutId` on the stack, zeroes the 7 bytes of padding with three separate stores, copies the 16 bytes four more times with `ldp` and `stp`, and then loads the datatype byte from the stack again for the check of `LocalVocabIndex`. That is the same pattern as in the profile of `matchLeft` (point 1.9 of the TODO list). The reason is the call of the rare path: `compareThreeWayWithLocalVocab(const Derived& other)` takes the `Id` by reference, so the `Id` needs an address, and GCC keeps it in memory for the whole comparison. In split16 the `Id`s already are in memory, so there this costs nothing.

P0 passes the four values by value to its rare path, and the common path never needs an `Id`. Then everything stays in registers. So the reuse of #4065 only works for the rare path, not for the common one.

## 6. How far the proxies are from an `Id`

With P0 the proxies are as fast as a column of 16-byte `Id`s for everything that the engine does: `equal_range` 1.00 and 1.01, `zipperJoinWithUndef` 1.05, `element < Id` 1.00, the sort 1.09. In `==` they are even faster (0.26), because `equalBits` compares the bits directly, while `Id::operator==` is `compareThreeWay(...) == 0` and goes through the datatype branch. That is the dedicated `operator==` of P3b, which helps the `Id` the same way.

Only `<=>` of two neighbours is slower than split16 (59 against 34 ms). I have not looked at the assembly of this loop yet.

The rest against legacy is not the proxy but the split `Id`: split16 has the same 3.4 to 3.6 for a plain `<` and 1.25 for `equal_range`. Legacy compares one 64-bit word, the split `Id` compares the datatype and then the payload with a branch. In the joins it hardly matters (1.03), in the sort it does (1.33).

## 7. Next

1. P0 as a branch on master with tests for all branches of the rare path (both sides `LocalVocabIndex`, `LocalVocabIndex` against `VocabIndex` and `SecondaryVocabIndex`, against `Int`, mirrored), proxy against proxy and proxy against `Id`, `==` of two `LocalVocabIndex` with the same word in different entries.
2. Reuse where it is possible: the comparison of datatype and payload exists already in `SplitLayoutIdBitRepresentation::compareThreeWay` and `operator==`, so a static version with the four values there could be used by both.
3. Check the other read functions of the proxy (point 1.7), they all go through `toId()` and probably have the same stack pattern with GCC.
4. P3b: the dedicated `operator==` for `Id`, now with a measured gain for split16 (`==` 34 against 9 ms of P0).
5. Look at `<=>` of two proxies (59 against 34 ms).
