# Plan: new `SplitLayoutId` next to `ValueId` (status of 2026-12-07)

## 1. Goal

- A new `Id` next to the legacy `Id`: a 64-bit payload and an 8-bit datatype, `sizeof` 16, in `engine/idTable/splitLayout/`.
- It uses the full 64-bit range from the start and does not emulate the 60-bit limits.
- Small PRs, so that switching in the end is only a flag. With the flag off nothing changes, neither the behaviour nor the speed.
- The legacy `Id` stays permanently as a second configuration. It is called `foldedValueId::ValueId` (file `FoldedValueId.h`), and `ValueId` is an alias of whichever `Id` is active.
- One CMake option `USE_SPLIT_LAYOUT` chooses the `Id` at build time. Which one is the default is decided with benchmarks (F1).
- In an `IdTable` the columns of the split layout store payloads and datatypes in two arrays (9 bytes per entry, D1).
- The index records its layout, single `Id`s on disk have 9 bytes, and an index with the folded layout can be converted (E).

## 2. Where I am

| Phase | State |
|---|---|
| A, prep on master | done (6 PRs merged, 1 merged into another) |
| B, the new `Id` | done, `SplitLayoutId` behind the flag since #3862 (2026-11-13) |
| C, existing code independent of the `Id` | done, C10 is solved by D1f |
| D, integration | done, the switch D1f is merged (#3947, 2026-11-28). The split layout runs in one CI job. Open: a test PR with the sanitizers (#4068, not for merging) and a fix of the C++17 build with the split layout (#4084) |
| E, index format | E1 replaced by a flag in the index format version (#4069, open), E2 open (#4020), E3 postponed, E4 done as part of #3880. Open decisions in `DECISIONS_index_format.md` |
| F, default and cleanup | evaluation done on the part of DBLP and on the full DBLP, decision after the performance fixes (P) |
| P, performance of the split columns | started with the inlining of the comparison (#4065, merged on 2026-12-02). Since 2026-12-04 the order follows the Sparqloscope profiles. P0 (comparison of proxies) works as an experiment (Sparqloscope geometric mean 2.87 to 1.62), the branch with tests is next. The rest is the topic of my bachelor thesis |

Next steps, in this order:

1. Get #4069 (layout flag in the index format version), E2 (#4020) and the C++17 fix (#4084) reviewed and merged.
2. P0, the comparison of proxies, as a PR with tests. The Sparqloscope runs of 2026-12-03 and 2026-12-04 (`benchmarks/sparqloscope/RESULTS_sparqloscope.md`) show split 2.9 times as slow in the geometric mean on DBLP (Docker, GCC 13), much more than the 1.12 of my Mac and close to Hannah's 3.8 on Wikidata. The profiles put 466 of the 527 s of extra time and 58 % of the geometric mean ratio into comparisons of proxies that #4065 does not reach (points 1.9 and 1.10 of `TODO_id_refactor_performance.md`). Then P1 (small, can go in parallel), P2 and the expressions (P6 with P4), in the order of the table in section 4. After every fix one Sparqloscope run on dblp-medium, so every step gets a row in the main table. Every improvement that applies to both layouts goes into both, so that the comparison stays fair.
3. Discuss the open decisions about the index format with my supervisor (`DECISIONS_index_format.md`), first the 64-bit vocabulary indexes (point 2). As long as the split layout is experimental, such a change needs no new version, a split index is built again.
4. Measure everything again, on Wikidata on Hannah's machine and on the full DBLP, and decide F1.

All PRs with links and dates are in `../README.md`.

## 3. What I learned about the plan itself

1. The index format had to come before the switch. `Id`s were written raw at several places with `sizeof(Id) == 8`. For the columns this was solved by C4 (`IdColumnByteIO.h`), the rest is E.
2. Changing `using Id = ...` was not enough, because `ValueId` was used about 829 times. C7 moved the legacy class into the namespace `foldedValueId` and made `ValueId` an alias of `Id`, so the old name follows the flag.
3. Typed tests over both `Id`s only work for the shared range. The tests of `IdBase` run for both `Id` types in every build, the edge cases are separate.
4. Both configurations have to stay green forever. The CI job with the flag (D3) runs non-blocking and becomes required when it is green (D5).
5. Cutting a large change into small PRs is a plan of its own. D1 was first one branch and then seven PRs that build on each other, each green in both layouts.
6. My Mac underestimates the cost of the split layout a lot. DBLP on the Mac showed 12 % slower queries, Wikidata on Hannah's machine 3.8 times. Big data on a big machine has to come earlier in the plan, not only at the end. The Sparqloscope runs in Docker with GCC 13 show 2.9 times on DBLP, whether the difference to my Mac comes from the compiler or from the queries is still open (point 1.9 of `TODO_id_refactor_performance.md`).

## 4. PRs

Status: merged, open (open PR), draft (draft or local), todo (not started), closed (closed without merge), moved (moved into another step), postponed. All PRs of A and C are `[solo]`: based on master, independent and without a change of behaviour.

### A: prep on master (done)

The generic code works with proxy elements (`IdRef` is a prvalue and not an `Id&`).

| # | | PR | What it does | Notes |
|---|---|---|---|---|
| A1 | merged | [#3459](https://github.com/ad-freiburg/qlever/pull/3459) | the aliases `IdColumnRef` and `ConstIdColumnRef` | merged on 2026-09-27 |
| A2 | merged | [#3578](https://github.com/ad-freiburg/qlever/pull/3578) | `decltype(auto)` in the element access of `IdTable` and `IdTableRow`, call sites take `Id` or `auto&&` | merged on 2026-10-16. `ColumnStorageTraits` moved to D1 |
| A3 | closed | [#3575](https://github.com/ad-freiburg/qlever/pull/3575) | `swap` via ADL in `IdTableRow` | the one line is part of #3577 |
| A4 | merged | [#3577](https://github.com/ad-freiburg/qlever/pull/3577) | row comparisons of `LocatedTriples` for proxies (`ad_utility::tie`, `qlever::isProxy`) | merged on 2026-10-23, `benchmarks/micro/PROTOCOL_tie_vs_array_2026-10-08.md` |
| A5 | merged | [#3576](https://github.com/ad-freiburg/qlever/pull/3576) | column views instead of copies, the owning alias `IdColumn` | merged on 2026-10-09 |
| A6 | merged | [#3460](https://github.com/ad-freiburg/qlever/pull/3460) | lambdas like `Id::isUndefinedL` instead of `&Id::isUndefined` | merged on 2026-10-07 |
| A7 | merged | [#3553](https://github.com/ad-freiburg/qlever/pull/3553) | `BYTES_PER_ID_COLUMN_ENTRY` for the memory of a column entry | merged on 2026-10-16. 8, 16 with the flag, 9 with D1 |

### B: the new `Id` (done)

| # | | PR | What it does | Notes |
|---|---|---|---|---|
| B0 | merged | [#3462](https://github.com/ad-freiburg/qlever/pull/3462) | column types of the split layout (`IdRef`, column views, iterator, `IdColumnVector`, bit representation) | merged on 2026-10-08 |
| B1 | merged | [#3615](https://github.com/ad-freiburg/qlever/pull/3615) | the `Datatype` enum in its own header | merged on 2026-10-09 |
| B2 to B8 | merged | [#3862](https://github.com/ad-freiburg/qlever/pull/3862) | `SplitLayoutId` with a common CRTP base `IdBase`: bits, `UNDEF`, Int, Double, Bool, comparison, hash, index types, `LocalVocabIndex`, `Date`, `GeoPoint`, the rest of the API, tests | merged on 2026-11-13 together with D2. Line coverage of `SplitLayoutId.h` 98.6 %. The benchmark against the legacy `Id` is done (protocols of 2026-11-19 and 2026-11-20) |
| B3 | merged | [#3695](https://github.com/ad-freiburg/qlever/pull/3695) | `getDatatypeBits()`, `getPayloadBits()` and `fromBits(datatype, payload)`, the bridge removed | merged on 2026-10-21 |
| B9 | merged | [#3721](https://github.com/ad-freiburg/qlever/pull/3721) | the split columns return a restricted reference that can only be assigned as an rvalue | merged on 2026-10-23, `protocols/PROTOCOL_idref_from_id_2026-10-18.md` |

### C: existing code independent of the `Id` (done)

| # | | PR | What it does | Notes |
|---|---|---|---|---|
| C0 | merged | | audit of the places that compile in both layouts but assume 8 bytes or 60 bits | 2026-11-02, `protocols/PROTOCOL_audit_id_assumptions_2026-11-02.md`. Left over: E1 |
| C1 | merged | [#3719](https://github.com/ad-freiburg/qlever/pull/3719), [#3695](https://github.com/ad-freiburg/qlever/pull/3695), [#3797](https://github.com/ad-freiburg/qlever/pull/3797) | `Id::T` is not used as a plain integer | #3797 merged on 2026-11-04 |
| C2 | merged | [#3719](https://github.com/ad-freiburg/qlever/pull/3719) | `LocalVocabEntry` and `IdProxy` without raw bits | merged on 2026-10-23 |
| C3 | merged | [#3793](https://github.com/ad-freiburg/qlever/pull/3793), [#3792](https://github.com/ad-freiburg/qlever/pull/3792), [#3798](https://github.com/ad-freiburg/qlever/pull/3798), [#3869](https://github.com/ad-freiburg/qlever/pull/3869) | no fixed 60 bits (`maxIndex`, marker bits, doubles in tests, geo widths) | #3869 merged on 2026-11-06, `protocols/PROTOCOL_geopoint_64bit_2026-11-01.md` |
| C4, C5 | merged | [#3880](https://github.com/ad-freiburg/qlever/pull/3880) | the bytes of `Id` columns on disk are separate from their layout in memory, no raw `.data()` | merged on 2026-11-08. A split column is written as two ZSTD frames (payloads, datatypes), 9 bytes per entry |
| C6 | merged | [#3553](https://github.com/ad-freiburg/qlever/pull/3553), [#3796](https://github.com/ad-freiburg/qlever/pull/3796) | memory estimates and tests with the bytes per column entry | merged on 2026-10-31 |
| C7 | merged | [#3646](https://github.com/ad-freiburg/qlever/pull/3646) | `foldedValueId::ValueId`, `ValueId` as an alias of `Id`, `Id.h` the only header | merged on 2026-10-10 |
| C8 | merged | [#3776](https://github.com/ad-freiburg/qlever/pull/3776) | `Id::incremented()` instead of `fromBits(getBits() + 1)` | merged on 2026-10-23 |
| C9 | merged | [#3874](https://github.com/ad-freiburg/qlever/pull/3874) | the version of the binary export depends on the layout | merged on 2026-11-06 |
| C10 | open | [#3947](https://github.com/ad-freiburg/qlever/pull/3947) | `Union.checkChunkSizeSplitsProperly` with the flag (112 MB with 16 bytes per entry, limit 100 MB) | solved by the split columns (63 MB), D1f removes the skip |

### D: integration behind the flag

| # | | PR | What it does | Notes |
|---|---|---|---|---|
| D1a | merged | [#3945](https://github.com/ad-freiburg/qlever/pull/3945) | `ColumnStorageTraits.h`, `IdTable` takes its element and column types from the traits, typed `IdTableTest` | merged on 2026-11-21 |
| D1b | merged | [#3944](https://github.com/ad-freiburg/qlever/pull/3944) | `IdRef` from `SplitLayoutId&`, the split column iterator (`shiftLeft`) | merged on 2026-11-21 |
| D1c | merged | [#3943](https://github.com/ad-freiburg/qlever/pull/3943) | serialization of split columns in the named result cache | merged on 2026-11-21 |
| D1d-1 | merged | [#3962](https://github.com/ad-freiburg/qlever/pull/3962) | the SPARQL expressions on split columns | merged on 2026-11-21 |
| D1d-2 | merged | [#3942](https://github.com/ad-freiburg/qlever/pull/3942) | joins, binary export, relation statistics and the other users of columns | merged on 2026-11-20 |
| D1e | merged | [#3946](https://github.com/ad-freiburg/qlever/pull/3946) | the tests for both layouts | merged on 2026-11-21 |
| D1f | merged | [#3947](https://github.com/ad-freiburg/qlever/pull/3947) | the switch: `IdColumnVector` columns and `BYTES_PER_ID_COLUMN_ENTRY` 9 with the flag | merged on 2026-11-28. One alias template `IdColumnStorage` for `IdVector` and `IdColumn`. `ql::ranges::for_each` with `IdRef` on `IdTable` columns is tested in both layouts, the skipped `splitColumnWithIdRefFunctions` is removed. Both layouts build, all tests pass |
| D2 | merged | [#3862](https://github.com/ad-freiburg/qlever/pull/3862) | the CMake option `USE_SPLIT_LAYOUT` switches `Id` to `SplitLayoutId` | merged on 2026-11-13 |
| D3 | merged | [#3882](https://github.com/ad-freiburg/qlever/pull/3882) | CI job with the flag (GCC, Release, expensive tests) | merged on 2026-11-14 |
| D4 | merged | | fix what breaks in this job | done |
| D5 | merged | | make the job required when it is green, keep it permanently | the job is blocking |
| D7 | draft | | the split layout in every CI configuration, not only in one job | today only one job of `native-build-always.yml` (GCC 13, C++20, Release) sets `USE_SPLIT_LAYOUT`. Without it: the C++17 job with the backports (`cpp-17-libqlever.yml`, GCC 8 and Clang 19, builds only `LibQLeverExample`), macOS (`macos.yml`, `macos-appleclang-native.yml`), Conan (`native-build-conan.yml`), WebAssembly (`native-build-with-conan-and-emscripten.yml`), the newest compilers (`native-build-newest-compilers.yml`), the full CI (`native-build-only-if-complete-ci.yml`) and the code coverage. To clarify with Johannes, because it doubles the CI time. Locally first: do the tests build in the split layout with the C++17 backports (`ql::ranges::for_each` with `IdRef` does not compile with range-v3, `TODO_id_refactor_performance.md` section 5). Test branch `create_64bit_id_split_layout_ci_configs` (local, based on upstream master f8b71362): a matrix dimension `split-layout` in all build workflows, so every configuration also runs with the flag. Needs the label `run-full-ci` on a PR. A first step is the test PR [#4068](https://github.com/ad-freiburg/qlever/pull/4068) (not for merging): ASan, UBSan (Clang 16) and TSan (Clang 17) run with the split layout instead of the folded `Id` |
| D6 | moved | | the converter tests and the layout check of `qlever-upgrade-index` with the flag | moved into E3 and postponed with it. In the first version of E3 the shared steps are tested in `IndexConverterBaseTest` in both layouts, `IndexFormatConverterTest` only in the folded build and `SplitLayoutIdConverterTest` only in the split build, and `qlever-upgrade-index` picks the converter by the layout of the index |

Before D1f the split build stored a `std::vector<Id>` (16 bytes) per column, so every D1 PR also passed with the flag. The micro and end-to-end benchmarks of 2026-11-19 and 2026-11-20 measured all of D1 together in a local integration branch.

### E: index format (own series)

| # | | PR | What it does | Notes |
|---|---|---|---|---|
| E1 | closed | [#4021](https://github.com/ad-freiburg/qlever/pull/4021) | the index records the layout of the `Id`, a build with the other layout refuses to load it | closed on 2026-11-30, replaced by E1b. Only a split build writes `"split-id-layout": true` into `meta-data.json`, so the configuration of a legacy index does not change. `applyConfiguration` rejects a mismatch, a missing entry means legacy. This also covers the blobs of named cached queries, which apply the configuration before they read `Id`s. `qlever-upgrade-index` reads the configuration itself, the check there comes with E3 |
| E1b | open | [#4069](https://github.com/ad-freiburg/qlever/pull/4069) | the layout as a flag in the index format version | open, based on master. The upper 32 bits of the pull request number in the index format version are flags of the binary, bit 32 is `USE_SPLIT_LAYOUT`. An index and a binary with different layouts never have the same version, loading fails with a short message that names the flags, and `qlever-upgrade-index` refuses such an index as well. Simpler than E1, because the existing version check does the work and no new entry in `meta-data.json` is needed |
| E2 | draft | [#4020](https://github.com/ad-freiburg/qlever/pull/4020) | single `Id`s outside of columns are written with 9 instead of 16 bytes | draft on `create_64bit_id_split_id_serialization`, rebuilt on master (with the merged D1f) on 2026-12-01. `SplitLayoutId` and its bit representation serialize payload and datatype without the padding, `PermutedTriple` in the block metadata is written field by field (the same 32 bytes for legacy). The file of the relation metadata keeps the layout of an array of structs (for older binaries), so `col0Id_` keeps all 16 bytes there. The binary export is unchanged (16 bytes), its import now reads the `Id`s raw as well. Columns have 9 bytes since C4. Saves about 56 bytes per block, roughly 210 MB on Wikidata. On the full DBLP the index gets 6 MB smaller and the patterns file shrinks from 1.93 to 1.12 times the size of the folded one, time and memory do not change (`benchmarks/end-to-end/PROTOCOL_full_dblp_benchmark_2026-11-24.md`) |
| E3 | postponed | | converter from an index with the folded layout to the split layout | postponed: Johannes wants to look at it when the split layout is less experimental. A first version is on `create_64bit_id_legacy_to_split_converter` (on top of the closed E1 and of E2), not built and not tested. `SplitLayoutIdConverter` converts an index in a current format, a change of the format stays the job of `IndexFormatConverter`. The shared steps moved into `IndexConverterBase`, the folded index is read with `FoldedIndexReader`, and `qlever-upgrade-index` picks the converter. An index with an IRI of 14 digits in its vocabulary is rejected. |
| E4 | merged | [#3880](https://github.com/ad-freiburg/qlever/pull/3880) | write and read the two arrays of a split column without a copy into one buffer | done in #3880 on request of the review (one ZSTD frame per array) |

### P: performance of the split columns (new)

From `../archive/evaluation-2026-11/EVALUATION_split_layout.md`, section 8, `benchmarks/end-to-end/ANALYSIS_query_paths_split_layout_2026-11-20.md` and, since 2026-12-04, the profiles of the Sparqloscope queries above 2 (`benchmarks/sparqloscope/runs/dblp_2026-12-04_064139/profiles_ratio_gt2/SUMMARY.md`, groups A to G, points 1.9 and 1.10 of `TODO_id_refactor_performance.md`).

The table is sorted by the order of work. I sorted by two numbers from Sparqloscope on dblp-medium: the extra time of split summed over the queries of a group (527 s for all 53 queries above 2), and the share of the group in the geometric mean ratio of 2.88, where every query counts the same. The second is the number of the main table, so a group with many queries counts more than one slow query. The earlier micro and end-to-end benchmarks decide where Sparqloscope says nothing, and small independent fixes can go earlier.

| Order | # | | Place | Change | Why |
|---|---|---|---|---|---|
| 1 | P3 | merged | `IdBase::compareThreeWay`, `ad_utility::tie`, `mergeTriplesImpl` | [#4065](https://github.com/ad-freiburg/qlever/pull/4065): the common case without a `LocalVocabIndex` always inlined, the comparisons of `ad_utility::tie` always inlined, one comparison per row in `mergeTriplesImpl` | folded: joins 0.71, single comparisons 0.56. Split: `mergeTriples` 0.80, tied triples 0.84 (`benchmarks/micro/PROTOCOL_compare_three_way_inline_2026-11-30.md`). Merged on 2026-12-02, P0 builds on it. The branch-free 128-bit comparison is not done, it is more expensive for the inliner |
| 2 | P0 | open | comparison of proxies: `operator<=>` of `BasicIdRefWithRestrictedAccess` (`IdRef.h:287` to `297`), `compareThreeWay` of the proxy, the C++17 operators, `IndexNestedLoopJoin::matchLeft` | compare the datatype byte and the payload directly from the two arrays without building an `Id`, convert the search value of `equal_range` once, `AD_ALWAYS_INLINE` on the proxy operators, keep the `LocalVocabIndex` check. Check the assembly with GCC 13 and Apple Clang, a micro benchmark for proxy against proxy and proxy against `Id`, then Sparqloscope on dblp-medium | Sparqloscope groups A, B and G: 28 queries, 466 of the 527 s and 58 % of the geometric mean ratio. If these queries reached legacy, the geometric mean would go from 2.88 to about 1.56. GCC does not inline the proxy `operator<=>` in `zipperJoinWithUndef` (50 to 80 % of the time of the joins), and `matchLeft` builds every operand as a 16-byte `Id` on the stack (`minus-join-3-chain-2` 26 times as slow). Probably also helps C (rows of proxies in `Sort`). Experiment of 2026-12-07 (`benchmarks/micro/PROTOCOL_idref_compare_2026-12-07.md`): geometric mean 2.87 to 1.62, A, B, C, F and G at 1.4 to 2.4, D and E unchanged. Only inlining the proxy operators is not enough with GCC, the bits have to go by value to the rare path. Converting the search value of `equal_range` once is not needed |
| 3 | P1 | todo | `IdColumnVector::insertImpl`, range constructor | copy `rawPayloads()` and `rawDatatypes()` with one `memcpy` each | `clone` 4.75 times as slow as legacy, 44 % of the extra query time on the part of DBLP, 0.5 GB extra memory in a big query. Not among the main causes of the Sparqloscope queries above 2, but small, independent of P0 and used by every in-memory `Sort` |
| 4 | P2 | todo | comparator of `IdTableUtils::sort`, `AddCombinedRowToIdTable::flush` | one `compareThreeWay` per column, `UNDEF` check on the datatype only | Sparqloscope group C: 5 queries, 25 s, 8 % of the geometric mean ratio, `Sort` about 10 times as slow. Micro benchmarks: `Sort` 1.40 and `Join` 1.30 against legacy, helps both layouts. Profile C again after P0, because the sort also compares rows of proxies |
| 5 | P6 | todo | expressions: value getters (`NumericValueGetter`, `IsValidValueGetter`, ...), `compareIdsImpl`, results as `VectorWithMemoryLimit<Id>` | value getters and comparisons on the proxy or on payload and datatype instead of a 16-byte `Id` per entry, results with less than 16 bytes per entry. Needs a design first (open question 1, points 1.8 and 2.5 of `TODO_id_refactor_performance.md`) | Sparqloscope group D: 15 queries, 31 s, 20 % of the geometric mean ratio, the second largest share after A. Many short queries, so few seconds but a large effect on the main number |
| 5 | P4 | todo | `Filter`, `Sort` | bit vector and column-wise copy, sort by a permutation | the bit vector covers the three `FILTER(?s = ?o)` queries of group D (`filter-few-results` 9 times as slow), so together with P6. The sort by a permutation only if C is still slow after P0 and P2 |
| 6 | P3b | todo | `IdBase::operator==`, `SplitLayoutIdBitRepresentation::operator==` | an own `==` that only compares the bits, branch-free for the split `Id` | stable and not slower in the standalone benchmark, the same code for folded. In Sparqloscope `isSameId` takes 40 % of `group-by-count-object-low-multiplicity`. Decide after P0, maybe it becomes part of it |
| 7 | P7 | todo | hash sets and maps with `Id` keys, `getUniqueElements`, `TransitivePath` | hash and store payload and datatype without the padding, no `Id` per entry in the views of `COUNT(DISTINCT)` | Sparqloscope groups E and F: 5 queries, 5 s, 5 % of the geometric mean ratio. But `distinct-count-object-high-multiplicity` needs 8.6 GB instead of 4.6 GB on dblp-large (point 2.6), which forces the 12G for queries in the benchmark |
| own track | P5 | todo | index builder | first a profile per phase, then parser batches column-wise and a smaller `IdMapEntry` | 25 % more peak memory in the index build. In the Sparqloscope runs (Docker, GCC 13, measured once) the index build takes 2.0 times as long on dblp-medium (10 and 20 min) and 1.9 times on dblp-large (35 and 67 min), much more than the 1.18 on my Mac. A profile on dblp-small (2026-12-07) puts most of it into sorting rows of split columns (row swaps over 8 arrays, the comparator builds an `Id` per cell, point 1.12 of `TODO_id_refactor_performance.md`), P0 does not help there. Does not change the main table, but matters for F1 |

### F: default and cleanup

The flag does not go away.

| # | | What it does | Notes |
|---|---|---|---|
| F1 | open | decide the default configuration with benchmarks and write down the decision | evaluation done (`../archive/evaluation-2026-11/EVALUATION_split_layout.md`): split columns cost about 20 % query time and 9 to 34 % server memory against legacy on the part of DBLP, 12 % query time and 18 % index build time on the full DBLP. Hannah's Wikidata run: index build 1.5 times, queries 3.8 times as slow. Sparqloscope on DBLP (Docker, GCC 13): queries 2.9 times as slow in the geometric mean, index build about 2 times. Measure again after P0 to P2 |
| F2 | todo | cleanup: the leftovers in `TODO_id_refactor_performance.md`, the forwarding functions through `toId()` in `BasicIdRef` | |

## 5. Performance: what I expected and what I measured

The points I listed before B2, with what the measurements of 2026-11-19 and 2026-11-20 say (D is the split layout with split columns, A today):

| Point | Expectation | Measured |
|---|---|---|
| memory | 9 bytes per column entry, 16 bytes outside of columns | as expected. Server 9 to 34 % more memory, index build 25 % (DBLP) |
| comparison | two fields instead of one word | `<` on mixed `Id`s 6.3 times as slow, on vocabulary positions 1.47, a real sort 1.15 |
| sorting | proxy iterators move two arrays | `Sort` on two columns 1.41 (1.19 against 16-byte columns) |
| bulk operations | two `memmove` per column | `insertAtEnd` 0.64 of B, but `clone` element by element (P1) |
| getters of `BasicIdRef` | build an `Id` every time | no cost found, the expressions are faster with split columns |
| `UNDEF` | a scan over the datatype array | classification 0.33 to 0.46 of B, but the joins still check `UNDEF` with the full comparison (P2) |
| hashing | two fields | hash set lookup 1.88 against legacy, keys of 16 bytes |
| compression | the datatype array compresses well | compressed permutations 1 % bigger than legacy |

## 6. Differences in behaviour between the two configurations

These differences are permanent. Results at the edges depend on the flag, so tests with limits have to know the configuration.

- Int: the full `int64_t` instead of 60 bits. The legacy `Id` wraps silently from 2^59 on.
- Double: bit exact instead of rounded. Values that had the same `Id` before are different now (`DISTINCT`, `GROUP BY`, joins). On Wikidata this gives 262 more triples.
- Indexes: `maxIndex` is `UINT64_MAX`, but vocabulary indexes keep 60 bits (`numVocabIndexBits`, because of `SegmentLocalId`).
- `LocalVocabIndex`: the pointer uses the full payload, so the `alignas(16)` of `LocalVocabEntry` is not needed any more with the split layout.
- Encoded IRIs: `EncodedIriManager` takes its width from `Id::numDataBits`, so the split layout encodes IRIs with up to 14 instead of 13 digits. That is why the converter (E3) rejects a folded index with such an IRI in its vocabulary.
- `Date` and `GeoPoint`: the encodings stay (60 bits).
- Byte limits (`memory-for-queries`, the cache sizes, `sort-in-memory-threshold`) hold about 11 % fewer rows with split columns (9 instead of 8 bytes per entry) and half as many with 16-byte columns.

## 7. Open questions

Decided:

1. Redirect the names or rename? The legacy class moved into `foldedValueId`, `ValueId` is an alias (C7).
2. Format on disk? A split column has 9 bytes per `Id`, all payloads followed by all datatypes (C4).
3. What do callers of `getBits()` get that want an opaque value? They keep `Id::T` and hash it (C1).
4. One flag or two? One flag.
5. `ColumnStorageTraits` in A2? No, it came with D1a.
6. `ql::ranges::for_each` with an `IdRef` parameter on a split column? Yes, with a constructor of `IdRef` from `SplitLayoutId&` (D1b). Not with the C++17 backports (range-v3), see `TODO_id_refactor_performance.md`.
7. Remove the 19 forwarding functions of `BasicIdRef`? No, after B3 they cost nothing for the split `Id`.
8. A version number for the split format on disk (E1, E2)? No. There are no users of the split layout yet, so E2 needs no new version. The layout itself is a flag in the upper 32 bits of the pull request number of the index format version (E1b), so the two layouts never share a version.
9. A converter from the folded to the split layout (E3)? Not now. Johannes wants to look at it when the split layout is less experimental. If it comes, then only for indexes in a current format and only in this direction, a change of the format is upgraded first with a folded build.

Open:

1. Outside of columns (`IdTableRow`, hash maps, expression results, the index builder): keep the 16-byte struct, or use a packed form? The evaluation shows that these places are a large part of the extra memory.
2. How much CI time is acceptable for the job with the flag (D3 to D5)?
3. Which configuration is the default (F1)? Until then it stays legacy.
4. Does the split layout have to build with the C++17 backports? The CI has no such job, and `ql::ranges::for_each` with `IdRef` does not compile there.
5. How does a change of the index format get its version if it only concerns the split layout? As long as the split layout is experimental: no version, a split index is built again. Once it is used productively, an own version in the layout entry (`DECISIONS_index_format.md`, point 1). The other decisions about the format are in the same file.
