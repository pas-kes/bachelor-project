# Protocol: inlining the comparison of `Id`s (2026-11-30)

Branch `create_64bit_id_compare_three_way_inline` on master `aa3b87c7`, commits `7b61546b` (split of `compareThreeWay`), `1253d7f3` (benchmark), `bd44f96f` (`Tie`), `092f1bdd` (`mergeTriplesImpl`, `PermutedTriple`) and the comment change in `IdBase.h`. Measured from 2026-11-28 to 2026-11-30 on an Apple M5 with Apple Clang (Release, `-O3`).

In `PROTOCOL_tie_vs_array_2026-10-08.md` I saw that the row comparisons of `LocatedTriples` mainly depend on whether `compareThreeWay` is inlined. This branch makes that happen for both layouts and checks what it brings in the hot loops of the engine.

Short result:

- `IdBase::compareThreeWay` is split into the common case without a `LocalVocabIndex` (always inlined) and `compareThreeWayWithLocalVocab` (never inlined). In `LocatedTriples.cpp` all 456 (folded) and 413 (split) calls of `compareThreeWay` are gone, the file is 6 to 8 % smaller.
- Folded gets faster everywhere: sort of an `IdTable` 0.95, zipper join 0.71, `std::sort` of `Id`s 0.84, single comparisons 0.56 (`<`) and 0.67 (`==`), `mergeTriples` 0.74.
- The split layout first gained much less for triples. The reason is not the memory but the inliner of clang: the tuple comparison of libc++ for three split `Id`s costs 275, the threshold is 250. Folded is at 235 and 245, just below.
- `ad_utility::tie` now returns `Tie`, a `std::tuple` with its own always inlined comparisons. With it, triples are compared as fast relative to master as with folded (0.84 for `<`, 0.63 for `==`).
- With the inlined `Tie` the two lambdas in `mergeTriplesImpl` became too large for the split layout and were called for every row (`mergeTriples` 1.06). One `compareThreeWay` instead of `<` and `==` fixed it (0.80).
- A dedicated `operator==` for `Id` and a branch-free comparison of the split `Id` did not pay off in this branch, see sections 7 and 8.

## 1. Question

1. How much does it bring if the common case of the `Id` comparison is always inlined?
2. Why does the split layout gain less, and what can be done about it without changing the layout?
3. Does it arrive in the real functions (`mergeTriples`, `locateTriplesInPermutation`, sorting `IdTriple`s)?

## 2. What I changed

1. `IdBase::compareThreeWay` (`src/global/IdBase.h`): if neither `Id` is a `LocalVocabIndex`, it returns `compareBitwiseImpl`, marked `AD_ALWAYS_INLINE`. Everything else moved unchanged into the private `compareThreeWayWithLocalVocab` with `AD_NO_INLINE`, so that the inlined part stays small. `operator==` is unchanged.
2. `Tie` (`src/util/Tie.h`): `ad_utility::tie` returns `Tie<Ts...>`, derived from `std::tuple<Ts...>`. It has a recursive `compareThreeWay` (one element per template step, stops at the first difference), an `isEqual` as a fold over `&&`, and the operators `<=>` and `==` in C++20, `== != < <= > >=` in C++17. All of them are `AD_ALWAYS_INLINE`. `tuple_size` and `tuple_element` are specialized, so that a `Tie` stays tuple-like.
3. `IdTriple::compareThreeWay` and `PermutedTriple::tieWithoutGraph` use `ad_utility::tie` instead of `std::tie`.
4. `mergeTriplesImpl` (`src/index/LocatedTriples.cpp`): one `compareThreeWay` of the tied located triple and row instead of the lambdas `lessThan` and `equal`.
5. `benchmark/IdCompareThreeWayBenchmark.cpp`: a new benchmark with the real engine functions and with plain loops, see section 3.

## 3. Setup

`IdCompareThreeWayBenchmark` measures:

- the real `IdTableUtils::sort` (5M rows, 3 columns, the first two with few distinct values) and `zipperJoinWithUndef` (2 x 10M sorted `Id`s),
- `std::sort` of 10M `Id`s,
- 60M pairs of single `Id`s with `<` and `==` (every third pair equal),
- 30M pairs of triples with `std::tie` and with `ad_utility::tie`, `<` and `==` (equal in the first one or two positions),
- 60M pairs of `Id`s of which 1 % are a `LocalVocabIndex`,
- the real `std::sort` of 5M `IdTriple`s, `LocatedTriple::locateTriplesInPermutation` (5M triples into 100k blocks) and `LocatedTriplesPerBlock::mergeTriples` (a block of 5M rows with 1M updates).

Every measurement works on data that is much bigger than the caches, and every data set only lives in its own scope, so that the largest one never shares the memory with the others.

Method: master and the branch are built in the same worktree (`bench_d1f_master`, build dirs G for folded and J for split), the branch as a patch on top. 15 runs in alternating order, median. During the run I log the swapouts and compressions of macOS. The final numbers are from a quiet machine (load below 2, IDEs closed, on power), without swap and without compression.

For the details of the inliner I compiled single files with the Release flags of the build (`compile_commands.json`, without the PCH) and looked at the assembly, the LLVM IR and the remarks `-Rpass-missed=inline`. Small questions I measured with a standalone benchmark (`eqbench.cpp` in the results folder), best of 5 runs in one process, median over 3 to 5 rounds.

## 4. Results

`IdCompareThreeWayBenchmark`, median of 15 runs, ms, ratio branch against master:

| | folded master | folded branch | ratio | split master | split branch | ratio |
|---|---:|---:|---:|---:|---:|---:|
| `IdTableUtils::sort`, 5M rows | 702 | 669 | 0.95 | 870 | 738 | 0.85 |
| `zipperJoinWithUndef`, 2 x 10M | 97 | 68 | 0.71 | 101 | 76 | 0.75 |
| `std::sort`, 10M `Id`s | 548 | 462 | 0.84 | 621 | 566 | 0.91 |
| 60M `Id` pairs, `<` | 43 | 24 | 0.56 | 133 | 113 | 0.85 |
| 60M `Id` pairs, `==` | 42 | 28 | 0.67 | 131 | 94 | 0.72 |
| 30M triple pairs, `std::tie` `<` | 65 | 37 | 0.58 | 121 | 128 | 1.05 |
| 30M triple pairs, `std::tie` `==` | 57 | 24 | 0.42 | 104 | 97 | 0.93 |
| 30M triple pairs, `ad_utility::tie` `<` | 57 | 31 | 0.55 | 102 | 86 | 0.84 |
| 30M triple pairs, `ad_utility::tie` `==` | 57 | 23 | 0.41 | 103 | 65 | 0.63 |
| 60M `Id` pairs, 1 % `LocalVocabIndex`, `<` | 47 | 25 | 0.53 | 61 | 38 | 0.62 |
| `std::sort` of 5M `IdTriple`s | 410 | 398 | 0.97 | 467 | 457 | 0.98 |
| `locateTriplesInPermutation`, 5M into 100k blocks | 458 | 445 | 0.97 | 479 | 480 | 1.00 |
| `mergeTriples`, 5M rows, 1M updates | 61 | 45 | 0.74 | 68 | 55 | 0.80 |

Assembly of `LocatedTriples.cpp`:

| | folded master | folded branch | split master | split branch |
|---|---:|---:|---:|---:|
| calls of `compareThreeWay` | 456 | 0 | 413 | 0 |
| calls of the rare case | | 134 | | 135 |
| calls of the libc++ tuple comparison | 0 | 8 | 14 | 8 |
| lines of assembly | 80252 | 75460 | 84567 | 78091 |

The 8 calls of the tuple comparison that are left are in `processBlockForVacuum`, which builds a `std::tuple<ConstIdRef, ...>` on purpose for `set_intersection` and is rare. `IdTriple::compareThreeWay` stays one call per comparison of two `IdTriple`s (181 places), with everything inlined inside. Inlining the comparison of four `Id`s at 181 places would make the file much bigger and only speed up the sort of the updates.

Sorting `IdTriple`s and `locateTriplesInPermutation` barely change. In the sort, moving the triples costs more than comparing them, and `locateTriplesInPermutation` does a binary search over 100k blocks per triple, where the cache misses dominate. Both are not slower, and for the sort of the split layout the ranges of the 15 runs do not overlap (465 to 470 against 455 to 460 ms).

## 5. Why the split layout gained less at first

My first guess was that the loops over the triples of the split layout are limited by the memory, because a pair of triples has 96 bytes. That was wrong. With 50k pairs, which fit into the L2 cache, the split layout was exactly as slow as with 20M pairs from the main memory (203 against 205 ms for `<` on master).

The real reason is the inliner. Clang only inlines a function if its cost is below a threshold, 250 at `-O3`. It counts about 5 per instruction, about 25 plus 5 per argument for a call, and nothing for `phi`, constant address offsets and loads from the local tuple of the caller. The remarks show the cost of the libc++ function `__tuple_compare_three_way` for three elements after `compareThreeWay` was inlined into it:

| | `<` | `==` |
|---|---:|---:|
| folded | 235 | 245 |
| split | 275 | 275 |

Per element the split layout needs about 5 instructions more in the IR: the datatype byte and the payload are loaded separately, the datatypes are compared, a branch decides whether the payloads are compared, and then the payloads are loaded and compared. Folded loads one 64-bit word and compares it once. So the tuple comparison of the split layout stays a call for every pair of triples, and the caller has to build both tuples of references in memory for that call.

I tried to get below 250 with other ways of writing the same code. None of them worked, because LLVM normalizes them to almost the same IR:

| Variant | cost |
|---|---:|
| as it is | 275 |
| `select` instead of a branch for datatype and payload | 280 |
| one check for `LocalVocabIndex` with `\|` instead of `&&` | 275 |
| `[[gnu::cold]]` on the rare case | 275 |
| datatype and payload as one 128-bit number | 335 |

The biggest part of the cost is the call of the rare case (about 35 per element) and the check for `LocalVocabIndex` (about 20), which folded has as well. Folded is only by chance just below the threshold. With four elements, like the `std::tie` in `IdTriple`, folded is not inlined either: after the split of `compareThreeWay` alone, `LocatedTriples.cpp` had 145 calls of the tuple comparison of four folded `Id`s.

## 6. `Tie`

Instead of fighting the threshold, `Tie` brings its own comparisons, which do not depend on it. Things I learned on the way:

- Every level of the chain has to be always inlined. I removed `AD_ALWAYS_INLINE` from single levels and counted the calls in `LocatedTriples.cpp`. Without it at the operators, 4 (folded) and 8 (split) calls of `operator<=>` stay in `mergeTriplesImpl`. Without it at the inner functions, 140 and 148 calls stay. The reason is that the inliner works from the inside out: once the comparison of the elements is inlined into a function, that function is no longer small, and its caller does not inline it any more. The same happened with the wrapper `ql::compareThreeWay` in `IdTriple`, therefore `IdTriple` now calls the member `compareThreeWay` of the `Tie` directly.
- `compareThreeWay` as a recursion over the index (`compareThreeWay<I + 1>`, end with `if constexpr`) and as a fold expression give exactly the same assembly. The recursion is easier to read, and `auto` with `?:` finds the common comparison category without a type alias.
- For `isEqual` the recursion was slower. The `&& true` at its end makes clang emit a branch for the last element instead of a `cset`. With unpredictable data that was 1.2 to 1.34 times as slow, in one case 2.2. So `isEqual` stays a fold.
- `always_inline` on the comparisons of `IdRef` made no difference with clang, all of them were inlined anyway. I left it out. Whether GCC needs it I could not check here.
- `Tie` compiles and works in C++17 (`-DQLEVER_CPP_17`) and C++20 with Apple Clang, checked with a small program. GCC 8 of the C++17 CI job I could only check through the CI.

## 7. A dedicated `operator==` for `Id`

The paper P1185 ("`<=> != ==`") is the reason why C++20 separates `==` from `<=>`: an equality can be cheaper than the three-way comparison. I tried several variants with the standalone benchmark (split layout, ms for 60M comparisons, two builds of the same code: normal and with `-falign-loops=64`):

| `Tie` `==`, split | today | v4 | v7 |
|---|---|---|---|
| predictable, L2 | 60 / 130 | 80 / 80 | 89 / 89 |
| predictable, main memory (20M) | 127 / 133 | 81 / 81 | 90 / 90 |
| random, L2 | 73 / 164 | 71 / 71 | 89 / 89 |
| random, main memory (20M) | 213 / 209 | 217 / 217 | 90 / 90 |

- v4: `operator==` compares only the bits if no `Id` is a `LocalVocabIndex`, and `SplitLayoutIdBitRepresentation::operator==` is branch-free (`((datatype_ ^ other.datatype_) | (payload_ ^ other.payload_)) == 0`). For folded the assembly is identical to today.
- v7: v4 and in addition `Tie::isEqual` with `&` instead of `&&`, so without stopping at the first difference.
- Variants that first check "bits equal" and only then the `LocalVocabIndex` broke down with random data (single `Id`s from the main memory 37 against 87 ms with folded).

The most important lesson: the code of today is very sensitive to where the loop lies in memory. The same source took 60 or 130 ms, only depending on the alignment of the loop. My first comparison (own `==` 1.5 times as slow) was such a layout effect and not a property of the code. v4 is stable and never worse than the bad layout of today. v7 is up to 3 times as fast when it is random which element differs and the data comes from the main memory, but 10 to 15 % slower otherwise.

v4 is not part of this branch yet. I want to decide it separately, because it changes `operator==` of `Id`.

## 8. `std::tie` with the split layout

`std::tie` `<` of split triples stays slightly above 1 (1.05 in the big benchmark, up to 1.2 from the main memory in the standalone benchmark). On master the tuple comparison was inlined into the loop and called the small `compareThreeWay` up to three times. On the branch `compareThreeWay` is inside the tuple comparison, which is now too big and called once per pair, with a stack frame and two tuples in memory. In the cache this is faster, from the main memory a bit slower. My guess is that the loop loses the overlap of the memory accesses across the call, I did not prove it.

`[[clang::preserve_most]]` on the rare case makes the stack frame smaller (one `stp` instead of two) and helps in the L2, but not from the main memory, and it only exists in clang. I did not use it.

Because of this I switched the last places that compare `Id`s with `std::tie` to `ad_utility::tie` (`IdTriple`, `PermutedTriple::tieWithoutGraph`), so that no comparison of `Id`s depends on the inliner of libc++ any more. The other `std::tie`s in the code are assignments, returns or do not contain `Id`s. The `(VocabIndex, Id)` pair in `IndexRebuilder.cpp` has only two elements, which libc++ inlines for both layouts.

## 9. Problems and pitfalls of the measurements

- With CLion and Rider open (about 5 GB) macOS compressed up to 4.6 GB of the 60M triple pairs of the split layout. The medians stayed similar, but single runs went from 250 to 890 ms, and the measurement right after the big data set was wrong (`LocalVocabIndex` row 0.71 instead of 0.58). Since then I log the compressions and use 30M triple pairs.
- Repeating small loops over the same data does not measure the comparison but the branch predictor, which learns the pattern of 1000 pairs. I use one pass over much more data instead.
- Alignment of the code can change a result by a factor of 2 (section 7). Results that look surprising I check with a second build with `-falign-loops=64` before I believe them.
- `-Rpass-missed=inline` together with the LLVM IR of the callee is the quickest way to see why something is not inlined. The `opt` of Homebrew (LLVM 18) cannot read the IR of Apple Clang 21 (`llvm.ucmp`), so I computed the costs per instruction by hand from the IR.
- The first benchmark repeated small loops 10 times, and one with 80M pairs needed more memory than the Mac had free. Both I replaced.

## 10. Open points

- v4 (own `operator==` and branch-free equality of `SplitLayoutIdBitRepresentation`): decide and measure in the big benchmark.
- GCC: count the calls in `LocatedTriples.cpp` with a GCC build (Docker). If the operators of `IdBase` (`QL_DEFINE_CUSTOM_THREEWAY_OPERATOR`, `operator==`, the static `compareThreeWay`) are not inlined there, they need `always_inline` through a new variant of the macro in `backports/three_way_comparison.h`.
- `std::tie` of split triples stays slightly slower than master from the main memory. Only relevant for code that still uses `std::tie` for `Id`s.
- Hannah measured Wikidata with the split layout: index build 1.5 times and queries 3.8 times as slow. The next steps from there are `clone` (P1, used by every in-memory `Sort`, which copies its input) and the comparator of `IdTableUtils::sort`, which compares every column twice (P2). The second one applies to both layouts.

## 11. How to reproduce

- Benchmark: `cmake --build . --target IdCompareThreeWayBenchmark -j6` in `build-legacy/` and `build-split/`, then `./benchmark/IdCompareThreeWayBenchmark -p` or `-w result.json`.
- Master against branch: patch the branch changes of `IdBase.h`, `Tie.h`, `IdTriple.h`, `CompressedRelationMetadata.h` and `LocatedTriples.cpp` into a worktree of master, build both states, run 15 times in alternating order and take the median.
- Inline costs: compile the file with the flags of `compile_commands.json` without the PCH and add `-Rpass-missed=inline -Rpass=inline`.
- Raw results and the standalone benchmark: `runs/compare_three_way_inline_2026-11-30/` (`eqbench.cpp` has one more loop for `std::tie` than the run in `equality_variants.json`).
