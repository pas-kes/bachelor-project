# Open points of the `Id` refactor (status of 2026-12-07)

Things I noticed during the work on the split layout and did not fix yet. This list only has open points. Points that are done are removed, their history is in the protocols and in the git history of this file. Every point says where it is, what the problem is, what I want to do next, and where it comes from.

The points of section 1 belong to the steps P0 to P7 of `PLAN_split_layout_id.md`, the order of work is the table of section 4 P there.

## 1. Performance of the split columns

### 1.1 `clone` copies split columns element by element (P1)

- Where: `IdColumnVector::insertImpl` and the range constructor (`src/engine/idTable/splitLayout/IdColumnVector.h`, `TODO<pas-kes>` at the range constructor), used by `IdTable::clone`.
- Problem: every entry is converted to an `Id` and pushed into two temporary `std::vector`s without `reserve`, then inserted. So every entry is copied twice and not with `memcpy`. The temporary vectors use `std::allocator`, so the memory limit of a query does not see them.
- Effect: `clone` 2.36 times as slow as with 16-byte columns and 4.75 times as slow as legacy. `StripColumns` (a `clone`) causes 44 % of the extra query time on DBLP, and the temporary vectors add about 0.5 GB to the peak of query 14.
- Next: if the source is a split column or a view of one, insert `rawPayloads()` and `rawDatatypes()` directly (one `memcpy` each, `reserve` before, then no rollback is needed). Other forward ranges: `std::distance`, `resize` and write into the final arrays. Temporary vectors only for single-pass input iterators, with the rebound `allocator_`. If the source can alias the own column, fall back to the generic path.
- Check: `IdTableResizeCloneBenchmark`, `ResultLimitOffsetBenchmark`, DBLP queries 46, 42, 43, 26 and the memory of query 14.
- Also used by every in-memory `Sort` (`Sort.cpp:97` copies its input with `cloneIdTable`), `OrderBy`, `Bind`, `ExistsJoin`, `Minus` and `Filter` (`moveOrClone` for cached inputs). Hannah's Wikidata run of the split layout (queries 3.8 times as slow) makes this the first candidate.
- Source: `benchmarks/micro/PROTOCOL_layout_benchmarks_2026-11-20.md` 5.5, `benchmarks/end-to-end/ANALYSIS_query_paths_split_layout_2026-11-20.md` 4.1.

### 1.2 Sort comparator and `UNDEF` check (P2)

- Where: `IdTableUtils::sort` (`src/index/IdTableUtils.cpp`, comparator at lines 34 and 48) and `AddCombinedRowToIdTable::flush` (`src/engine/AddCombinedRowToTable.h`).
- Problem: the comparator compares every column twice (`!=`, then `<`). `flush` checks every entry with `isUndefined()`, which is `== makeUndefined()` and goes through the full `compareThreeWay`.
- Next: one `compareThreeWay` per column; `UNDEF` check on the datatype only. Before changing `IdBase::isUndefined` itself, check that every `UNDEF` has payload 0 in both layouts.
- Check: `OrderBySortBenchmark`, `JoinAlgorithmBenchmark`, `UndefJoinBenchmark`, DBLP queries 42, 43, 26, 05, 06.
- This applies to both layouts, so the fix has to be measured for both (Hannah asked for apples-to-apples comparisons).

### 1.3 Comparison of the split `Id` (P3)

- Done in #4065 (merged on 2026-12-02): the common case of `compareThreeWay` is always inlined, `ad_utility::tie` returns a `Tie` with always inlined comparisons, `mergeTriplesImpl` compares once per row. Source: `benchmarks/micro/PROTOCOL_compare_three_way_inline_2026-11-30.md`.
- Open: a dedicated `operator==` for `Id` with a branch-free equality of `SplitLayoutIdBitRepresentation` (v4 in the protocol, section 7). Stable and not slower in the standalone benchmark, for folded the same assembly. Decide and measure it in `IdCompareThreeWayBenchmark`. With GCC there is now a measured gain: in `IdRefCompareBenchmark` `==` of two neighbours takes 34 ms for a column of 16-byte `Id`s (split16) and 9 ms for the proxies with P0, which compare the bits directly (`benchmarks/micro/PROTOCOL_idref_compare_2026-12-07.md`, section 6).
- Open: check the inlining with GCC (calls in `LocatedTriples.cpp`). If the operators of `IdBase` are not inlined there, they need `always_inline` through a new variant of `QL_DEFINE_CUSTOM_THREEWAY_OPERATOR`.
- Not planned: the comparison as one 128-bit number. It makes the inlining more expensive (cost 335 instead of 275) and did not help `std::tie`.

### 1.4 Row-wise operations with split columns

- Joins on two columns with `UNDEF` 1.74 times as slow as with 16-byte columns (`findUndefRanges`, zipper join), `mergeTriples` 1.41, `push_back` into an `IdTableStatic<8>` 1.39, the merge join 1.40, the sort of an `IdTable` 1.17 (one thread) to 1.35 (ten threads).
- Next: look at the assembly of the row copy and of the comparators and decide whether the cost comes from the layout (two arrays per column) or from the code (proxies). Measure after 1.1 and 1.2 again.

### 1.5 Filter of two columns and sort by a permutation (P4)

- `FILTER(?a != ?b)` stores its result as a `VectorWithMemoryLimit<Id>` (16 bytes per row) and copies the passing rows with `push_back` entry by entry (`RelationalExpressions.cpp:237` to `258`, `Filter.cpp:228`).
- Next, only after 1.1 to 1.3 are measured: a bit vector or `SetOfIntervals` as the result and a column-wise copy; for split columns maybe sort a permutation and gather every column once.

### 1.6 Measure again after the fixes

`Distinct` (1.57 against legacy), `TransitivePath` (1.58), `Minus` (1.50, only 7 ms in my queries), and the whole DBLP run. Then decide F1.

### 1.7 Read API of `IdRef`

- Where: `src/engine/idTable/splitLayout/IdRef.h:36` (`TODO<pas-kes>`).
- Problem: most read functions of an `IdRef` on a split column first build an `Id` from the two arrays and then call the function of the `Id`. For `getDatatype()` or a comparison of the datatype alone that reads the payload for nothing.
- Next: after 1.1, check in the profiles whether this shows up. If it does, read the datatype and the payload directly where it is hot.
- New on 2026-12-07: with GCC, `toId()` keeps the 16-byte `Id` on the stack even when everything is inlined, as soon as the `Id` is passed by reference to a function that is not inlined (padding zeroed with three stores, the 16 bytes copied several times). For the comparison this made variant A of P0 as slow as before (`benchmarks/micro/PROTOCOL_idref_compare_2026-12-07.md`, section 5). The other read functions probably have the same pattern, so check their assembly with GCC after P0.

### 1.8 Checks that only need the datatype

- Where: `UNDEF` scans in `MultiColumnJoin.cpp:246`, `OptionalJoin.cpp:356`, `ExistsJoin.cpp:197`, `Minus.cpp:148`, `OrderByOnSortedNumericInput.cpp:56`, `AddCombinedRowToTable.h`; datatype ranges in `ValueIdComparators.h:98` (`IsSomethingExpressions.cpp:51`, `RelationalExpressions.cpp:114`, `PrefilterExpressionIndex.cpp`); the `LocalVocabIndex` check of `mergeTriples`.
- Problem: they read whole `Id`s, on split columns even built from both arrays, although 1 byte of the datatype array would be enough.
- Next: helpers per column on `rawDatatypes()` (`anyUndefined`, `rangeForDatatype`), `isUndefined()` on the datatype only, one check per block for `mergeTriples`, and a summary of the datatypes per block (16 bits in the block metadata) for the prefilter.

### 1.9 Index nested loop join on split columns (Sparqloscope, P0)

- Where: `IndexNestedLoopJoin::matchLeft` (`src/util/joinAlgorithms/IndexNestedLoopJoin.h`), used by `Minus`, `ExistsJoin` and `OptionalJoin` when one side is fully materialized and the sort of the other side can be skipped.
- Effect: in Sparqloscope on DBLP (Docker, GCC 13 of the image) `minus-join-3-chain-2` takes 104 s in split and 4 s in legacy (26 times). The operation `Minus` alone takes 101.8 s instead of 3.3 s, and `perf` puts 96 % of the time into `matchLeft` (72 % in legacy). The factor is the same on dblp-medium and dblp-large and with and without memory limit, and the query is CPU bound (no reads from disk in a warm run), so it does not come from the environment.
- Why this query is so sensitive: for each of the 155 million rows of the right side `matchLeft` does an `equal_range` over the 31 million `Id`s of the left side, about 8 billion comparisons. Legacy needs about 0.4 ns per comparison, so every fixed cost per comparison becomes a large factor.
- Causes I found so far (no fix yet):
  1. Every comparison builds a full 16-byte `SplitLayoutId` on the stack for each operand. GCC stores the payload (8 bytes), the datatype (1 byte) and the 7 bytes of padding with three separate zero stores, and then copies the 16 bytes several times on the way through `operator<(proxy, proxy)`, `toId()`, `Id::fromBits`, `SplitLayoutId::operator<` and `compareThreeWay(const&)`. Legacy does one 8-byte load and a `cmp` in registers. The hottest instructions of the profile are these copies.
  2. Probably store-to-load forwarding stalls: the 16-byte loads read bytes that were just written by four smaller stores. The samples sit right behind these loads, but the Docker VM has no hardware counters, so I could not prove it.
  3. The search value `rightId` is a proxy itself, so `equal_range` compares proxy with proxy and builds the search value again in every comparison instead of converting it once.
  4. Two arrays: every probe reads a payload and a datatype, so two cache lines instead of one. Visible in the profile, but small.
  5. Smaller and in another place: the `Join` on `?c` before the `Minus` takes 1.9 s instead of 0.65 s.
- Not checked yet: whether the `exists-join-*` and `optional-join-*` queries have the same cause (same `matchLeft`), what makes the plain joins like `join-2-large-large` slow (9 to 12 times), and whether Apple Clang shows the same (the native builds in `build-split` and `build-legacy` are from commit 41e8e71, not from master).
- Next: the fix is P0 of the plan (comparison of proxies without building an `Id`), together with 1.3, 1.7 and group A of 1.10.
- Status 2026-12-07: P0 works as an experiment (patch on `d002d306`, `checkouts/p0`, `patches/p0_idref_inline_compare.patch`), a branch with tests is the next step. The proxies compare the datatype byte and the payload directly, always inlined, only for a `LocalVocabIndex` a function that is never inlined builds two `Id`s. In Sparqloscope on dblp-medium (run `dblp_2026-12-07_053913`) `minus-join-3-chain-2` goes from 26.1 to 1.41 against legacy, the geometric mean of split from 2.87 to 1.62. In `IdRefCompareBenchmark` with GCC 13 `equal_range` with a proxy as search value goes from 1531 to 560 ms (legacy 447, split16 561). Cause 3 above (the search value converted once) is not needed any more, the proxy as search value is as fast as an `Id`. Source: `benchmarks/micro/PROTOCOL_idref_compare_2026-12-07.md`.
- Source: runs `dblp_2026-12-03_221256` and `dblp_2026-12-04_064139` in `benchmarks/sparqloscope/runs/`, the profiles of 2026-12-04 are in `dblp_2026-12-04_064139/profile_minus-join-3-chain-2/`.

### 1.10 Causes of the Sparqloscope queries above 2

I profiled the 53 queries with a ratio above 2 on 2026-12-04, the details per query and group are in `benchmarks/sparqloscope/runs/dblp_2026-12-04_064139/profiles_ratio_gt2/SUMMARY.md`. The plan is the same in 52 of them, the exception is a tie of the planner (see G). Groups by main cause (extra time of split summed over the queries of dblp-medium):

- A, 22 queries, 109 s: the comparison of two proxies in `zipperJoinWithUndef` (`Join`, `OptionalJoin`, `Minus`). `operator<=>(BasicIdRefWithRestrictedAccess, BasicIdRefWithRestrictedAccess)` (`IdRef.h:293`) is not inlined by GCC and takes 50 to 80 % of the time. It calls `compareThreeWay` of the proxy, which is not always inlined either, so the inlined common case of 1.3 does not reach it. `ExistsJoin` calls the out-of-line `compareThreeWay(const Id&)` of the proxy.
- B, 5 queries, 337 s: `IndexNestedLoopJoin::matchLeft`, see 1.9.
- C, 5 queries, 25 s: `Sort` about 10 times as slow (`IdTableUtils::sort`, `blockSort::detail::isSorted`), see 1.2 and 1.4.
- D, 15 queries, 31 s: expressions (`FILTER(?s = ?o)`, implicit `GROUP BY` with `MIN`, `MAX`, `SUM`, `ISLITERAL`, `ISBLANK`, `Filter EXISTS`): `std::visit` over results with `VectorWithMemoryLimit<Id>`, `vector<SplitLayoutId>::emplace_back` and value getters that take a `SplitLayoutId`, see 1.5 and 2.5.
- E, 2 queries, 4 s: `COUNT(DISTINCT)` builds an `Id` per entry and hashes 16-byte keys (`getUniqueElements`), see 1.14, 2.5 and 2.6.
- F, 3 queries, 1 s: `TransitivePath`, `equal_range` over a split column not inlined and `unordered_set<SplitLayoutId>`.
- G, 1 query, 20 s: `MultiColumnJoin`, `lexicographical_compare` over rows of proxies takes 75 %, the same kind of cause as A. The other plan in the profiled run (`POS` instead of `PSO`) comes from a tie of the planner: both plans have the same estimated cost, and the planner takes the first of them in the iteration order of a hash map whose `absl::Hash` seed changes with every start of the server. With 5 restarts split took `PSO` 4 times, and the time is the same for both plans.

Status 2026-12-07 after the P0 experiment (run `dblp_2026-12-07_053913`, split against legacy, the representative query of each group): A 10.9 to 1.36, B 26.1 to 1.41, C 5.5 to 1.63, F 3.5 to 1.52, G 10.3 to 2.43, D (8.7) and E (2.1) unchanged. The `exists-join-*` queries are still at 3.7 to 5, so they have another cause that I still have to profile. Queries above 2: 52 before, 32 with P0.

A and B together are 446 of the 527 s of extra time, and both come from the comparison of proxies. Counted as share of the geometric mean ratio (every query the same) A is 42 %, D 20 %, B 14 %, C 8 %, E, F and G together 7 %. So I start with the comparison of proxies (P0 of the plan, covers A, B and G) and measure again before I look at C to F. The order of the other fixes (P2 for C, P6 and P4 for D, P7 for E and F) is in section 4 P of the plan.

### 1.11 Profile the Sparqloscope queries between 1.5 and 2

- When: after the causes of 1.9 and 1.10 are fixed and Sparqloscope ran again on dblp-medium.
- What: the 16 queries with a ratio between 1.5 and 2 on dblp-medium or dblp-large were not profiled: `group-by-implicit-numeric-avg`, `numeric-baseline`, `join-2-small-large`, `optional-join-2-large-large-with-small-join-result-1` and `-2`, `minus-join-2-large-large-with-small-join-result-1` and `-2`, `numeric-filter-bin-search-ninetyfive-five`, `numeric-round`, `numeric-floor`, `numeric-abs`, `numeric-add`, `date-year`, `numeric-ceil`, `join-2-large-large-with-small-result`, `group-by-implicit-numeric-baseline` (the last one only on dblp-large and at 10 ms probably noise). Many of them may get faster with the fixes of 1.9, so first check which ones are still above 1.5 in the new run, then profile those and every query above 2 that is left.
- How: `benchmarks/scripts/profile_sparqloscope.py` and `summarize_profiles.py` (perf in a throwaway container of the benchmark image, flat and inclusive report and the runtime tree of QLever per query and build, see `benchmarks/README.md`). It needs the images and the dblp-medium volumes of the commit that is measured.

### 1.12 Sorting during the permutation phases of the index build

- Where: the sorts of the permutations in the index build (pdqsort and `blockSort` with `mergeRun` over `IdTable` rows), the comparators `SortTriple` (`src/index/ExternalSortFunctors.h:44`) and `pickBitsOfColumns` (`src/index/compressedRelationWriter/CompressedRelationHelpersImpl.h:68`, used by `ComparatorForConstCol0`, `AddBlockOfSmallRelationsToSwitched` and `compressAndWriteBlock`), and `getGraphInfo`.
- Effect: in the Sparqloscope runs the index build of split takes about 2 times as long as legacy (dblp-medium 2.01, dblp-large 1.91), and the four permutation phases carry 78 to 79 % of the extra time. P0 does not change this (splitp0 is as slow as split there). On dblp-small (5M triples) the permutation phases take 1.26 s in legacy, 3.85 s in split and 2.48 s with 16-byte columns (split16).
- Causes from `perf` on dblp-small (samples of 1 ms, legacy / split / split16):
  1. Assigning and swapping rows during the sort: `RowReferenceWithRestrictedAccess::operator=` 97 / 1726 / 616. A row of split columns is 4 columns with 2 arrays each, so 8 separate places in memory instead of one row.
  2. The comparator: `SortTriple::operator()` 0 / 2398 / 511, `pickBitsOfColumns` 0 / 1152 / 0, `operator Row()` 49 / 567 / 0, `std::array` `<=>` 0 / 368 / 0. Every `row[i]` on a split column builds an `Id` from both arrays only to call `getBits()`, and some calls even build a whole `Row` first.
  3. More time in the merge of `blockSort` (`mergeRun` 402 / 1508 / 704), `getGraphInfo` (0 / 368 / 0) and an out-of-line `IdBase::compareThreeWay` (0 / 142 / 0).
- So most of it comes from the proxies and the two arrays, not from the 16 bytes per `Id` (split16 lies in between).
- Next: first let the comparators read the bits directly from the two arrays, without building an `Id` or a `Row` (similar to P0), and measure again. If the row moves still dominate, sort the rows in row form or sort a permutation and then gather every column once (see 1.5 and P4).
- Check: index build of dblp-small and dblp-medium, time of the four permutation phases (`benchmarks/scripts/resources.py` gives them per phase).
- Source: `benchmarks/end-to-end/runs/profile_index_build_dblp-small_2026-12-07/` (`symbols.txt` is the comparison of the symbols, images `a5a0a61d7d30` for legacy and split, `c308fdd9f654` for split16), `benchmarks/sparqloscope/RESOURCES_sparqloscope.md`.

### 1.13 The split `Id` is built on the stack again and again (`padding_`)

Moved to my thesis: section 1a of [TODO_thesis.md](https://github.com/pas-kes/bachelor-thesis/blob/main/plan/TODO_thesis.md), details in [PROTOCOL_count_distinct_inline_2026-12-09.md](https://github.com/pas-kes/bachelor-thesis/blob/main/protocols/PROTOCOL_count_distinct_inline_2026-12-09.md).

### 1.14 `COUNT(DISTINCT ?x)` directly on the split column

Moved to my thesis: [OPT_06_ids_outside_columns.md](https://github.com/pas-kes/bachelor-thesis/blob/main/performance/OPT_06_ids_outside_columns.md), status of 2026-12-09.

## 2. Memory outside of `IdTable` columns

### 2.1 Parser batches of the index build (P5)

- Each of the 10 parser threads collects its batch as `std::vector<IdRow>` with `IdRow = std::array<Id, 4>` (`localTriples_` in `PartialVocabularyBuilder.h`, `IndexBuilderTypes.h:308`). 64 instead of 32 bytes per row, about 1.4 GB more on the DBLP part, and the peak of the whole index build.
- Next: store the batch column-wise with payloads and datatypes apart (9 bytes per entry). The 8 bytes of the legacy `Id` are not enough, a split `double` uses all 64 bits of the payload.

### 2.2 ID maps of the vocabulary merger (P5)

- `IdMapEntry` (`IdMap.h`) and the `HashMap<VocabIndex, Id>` of `IdMapFromPartialIdMapFile` store the global `Id` with 16 bytes, so an entry has 24 instead of 16 bytes. Not counted against the memory limit of the index build.
- The global ID is a vocabulary index or a blank node index (`globalIdOf` in `Segment.h`). Next: store it as an index with one bit for the kind.
- The temporary files of the vocabulary merger write every `Id` with `sizeof(Id)` bytes (`VocabularyMerger.h:130`), 16 instead of 8.
- The temporary ID map files still write an `IdMapEntry` with all 24 bytes, also after E2, because it stays trivially serializable (one `memcpy` for many entries). With the global ID as above it would be 16 bytes and stay trivial.

### 2.3 Binary export writes the padding

- The binary export (`ExportBatch::addRow`) copies the bit representation with `memcpy`, 16 bytes per entry including 7 bytes of padding, also with split columns and after E2. Since E2 the import reads all `Id`s of a row raw as well, so both sides have to change together. Write only the 9 used bytes, or the payloads and the datatypes separately. The format already has its own version 1337 for the split layout and is experimental, so no new version is needed.
- The same for the octet stream export in `ExportQueryExecutionTrees.cpp` (`sizeof(Id)` per `Id`, with a `TODO<pas-kes>` there).

### 2.4 `LocalVocabEntry`: atomics of 16 bytes and `alignas(16)`

- The position cache of `LocalVocabEntry` is a `CopyableAtomic<IdProxy>` for each bound. With the split `Id` these are 16-byte atomics: not lock-free everywhere, a `cmpxchg16b` on x86-64, `libatomic` on Linux (linked in `CMakeLists.txt` for now), and `LocalVocabEntry` grows by 16 bytes. Alternatives: a once-pattern with an atomic state and plain fields, or separate atomics for datatype and payload. Benchmark `positionInVocab()` with several threads, the legacy build must not get slower.
- `LocalVocabEntry` and `BasicLiteralOrIri` are `alignas(16)` only for the legacy `makeFromLocalVocabIndex` (pointer shifted by 4 bits). The split layout does not need it. Johannes agreed to a separate PR: make it depend on the layout, measure `sizeof` with and without it, and check that nothing else relies on it.

### 2.5 Other places with 16-byte `Id`s

Hash maps and sets with `Id` keys (1.88 times as slow lookups, 16-byte keys), results of expressions (`VectorWithMemoryLimit<Id>`), `IdTableRow`. The memory estimate of `ConstructDeduplicator` also counts `sizeof(ValueId)` per entry (`ConstructDeduplicator.cpp:103`). This is open question 1 of the plan: keep the struct of 16 bytes or use a packed form.

### 2.6 Queries that need much more memory in split

- Sparqloscope on dblp-large: `distinct-count-object-high-multiplicity` tries to allocate 8.6 GB in split and 4.6 GB in legacy, and `group-by-string-groupconcat` needs more than 4 GB in split. Probably a vector of 16-byte `Id`s outside the columns. Find the place with a memory trace of the query.
- Until then the Sparqloscope runs need `--memory-for-queries 12G` (section 5 of `benchmarks/sparqloscope/RESULTS_sparqloscope.md`).
- Source: Sparqloscope runs of 2026-12-03.

## 3. Index format and correctness

### 3.1 The layout of the index and the converter (E1, E3)

The layout check is #4069 (open): the layout is a flag in the index format version, so a binary refuses an index with the other layout. E3 is postponed until the split layout is less experimental (decision of Johannes on 2026-11-26). A first version is in the main checkout (branch `create_64bit_id_legacy_to_split_converter`, not committed and not built): `SplitLayoutIdConverter` converts an index with the folded layout in a current format to the split layout, the shared steps are in `IndexConverterBase`, and `qlever-upgrade-index` picks the converter by the layout. Left:

- An index whose vocabulary contains an IRI with 14 digits cannot be converted, because the split layout would encode it as an `Id` (`throwIfVocabularyHasEncodableIris` in `FoldedIndexReader.cpp`). Such an index has to be rebuilt. Re-encoding these IRIs and sorting again would be possible, but is a lot of code for a rare case.
- The test data `test/data/foldedIndexWithLongIris/` was emptied by accident and has to be created again (`generate.sh`, `input.ttl`, `README.md`, the index).
- Build both layouts and run the tests.
- Before that, the decisions of `DECISIONS_index_format.md`, because every change of the bits in the split layout adds a case to the converter.

### 3.2 The `isExternal` flag of `PartialVocabIndexWithExternalFlag`

The flag is the top bit of the index of a word in a partial vocabulary (`IndexBuilderTypes.h:121`). A partial vocabulary only holds the words of one batch of the parser, so its indexes stay far below 2^63, also when the vocabulary indexes get 64 bits (3.3). Only the check `std::min<uint64_t>(ValueId::maxIndex, (1 << 63) - 1)` and the comment should say that, nothing else has to change.

### 3.3 All 64 bits for vocabulary indices

`numVocabIndexBits` is 60 in both layouts only because of `SegmentLocalId`, which packs the index and 4 bits of the sub-vocabulary into one `uint64_t`. Johannes suggested to decouple `SegmentLocalId` from the `Id`. `TODO<pas-kes>` at `numVocabIndexBits` in `SplitLayoutId.h`. Two things depend on `numVocabIndexBits`: the marker bits of `SplitVocabulary` (`SplitVocabulary.h:141`) and the marker and cell bits of `GeoCellGrid` (`GeoCellGrid.h:121` and `185`). Both are computed from the constant, so the code follows, but the `Id`s on disk change (see 3.9).

The way to 64 bits that I would take (`DECISIONS_index_format.md`, point 2, option 2): the `SegmentLocalId` stores sub-vocabulary, cell and position separately and no marker, and `globalIdOf` builds the 64-bit index at the end with `addMarker(index, sub)`. To check when it is built:

- `IdConverterForSegment::globalIndexOf` checks against the 60 bits of `SegmentLocalId::maxIndex` (`Segment.h:112`). It has to check the position bits of the `Id` instead, and the NOTE about carrying into the marker bits goes away.
- `IdConverterForSegment` needs a pointer to the word writer, which provides the function that puts sub-vocabulary, cell and position together. Blank nodes (`sub` 15) stay a `BlankNodeIndex`.
- The constructor of `GeoCellGrid` checks `numCellBits() + 2 <= numVocabIndexBits`. With 64 this allows level 30, the `SegmentLocalId` only level 29.
- `indexOf` and the direct way of writing a word (`WordWriterBase::operator()`) have to give the same index, a test should make sure of that.
- The `SegmentLocalId`s in `SegmentMetaData` also go through `globalIdOf`. Check that nowhere compares their raw bits.
- Tests with fixed bit values (`GeoCellGridTest`, `SplitVocabularyTest`, `SegmentTest`) get other values in the split build.
- The marker stays as wide as needed (1 bit for 2 sub-vocabularies, up to 4 bits for 15). A marker of always 4 bits would make the upper 4 bits of a `VocabIndex` equal to the sub-vocabulary, but costs 3 bits of position today. Only if more sub-vocabularies come.

### 3.4 A 64-bit `GeoPoint`

The cause: `GeometryInfo` stores the WKT type in the upper 4 bits of the centroid (`GeometryInfo.cpp:63`, `GeometryInfo.h:343`), so `GeoPoint::numDataBits` stays 60 (`GeoPoint.h:94`). Draft [#3894](https://github.com/ad-freiburg/qlever/pull/3894): the WKT type gets its own byte of `GeometryInfo` (record stays 48 bytes), format version 7 for both layouts. Waits for the decision of Johannes. Source: `protocols/PROTOCOL_geopoint_64bit_2026-11-01.md`.

### 3.5 12 instead of 8 tag bits for the encoded IRIs (idea)

| Layout | Bits | Tag bits | Prefixes | Bits for the numbers | Digits |
|---|---|---|---|---|---|
| legacy | 60 | 8 | 256 | 52 | 13 |
| split now | 64 | 8 | 256 | 56 | 14 |
| split with 12 tag bits | 64 | 12 | 4096 | 52 | 13 |

The 14th digit is hardly needed (Wikidata has at most 9 digits, OSM about 11), 16 times as many prefixes could help data with many namespaces. First find out whether the 256 prefixes are a real limit anywhere. It is a change of the index format and only makes sense after 3.1.

### 3.6 `LocalVocabEntry` templated on the `Id`

`IdBase::compareThreeWay` has an `if constexpr` on `IdBitRepresentation` whose `else` branch throws for the other `Id`, and the tests skip these comparisons for the other layout. Johannes suggested to template `LocalVocabEntry` (and `IdProxy`) on the `Id`. `TODO<pas-kes>` in `IdBase.h`. The cause is that `IdBitRepresentation` is chosen with an `#ifdef` (`IdBitRepresentation.h:16`) and `IdProxy` is a `TypedIndex` of it (`LocalVocabEntry.h:46`), so a `LocalVocabEntry` only knows the `Id` of the current build. The 16-byte atomics of 2.4 come from the same place.

### 3.7 `Date` with the 4 additional bits

A `Date` leaves 7 bits unused (`Date.h:150`), a `DateYearOrDuration` 5 (`DateYearDuration.h:41`), also with the split layout. The 4 more bits of the payload could give a larger range of years or a finer time. `TODO<pas-kes>` in `IdBase.h:349`. Only worth it if somebody needs it, and it changes the index format (see 3.9).

### 3.8 Entities of the text index as `VocabIndex`

`TextIndexBuilder.cpp:300` stores the entities of a posting as a `VocabIndex` and the words as an `Int`, because an entity index does not always fit into the signed 60-bit integer of the legacy `Id`. With the split layout an `Int` has 64 bits, so the detour is not needed there. Changing it brings nothing, it would only make the code depend on the layout. Keep it, at most mention the split layout in the comment.

### 3.9 What follows if the points above are done

I went through the points of this section and of section 2 once more and looked at what they touch.

- The converter. `FoldedIdConverter` (`FoldedIndexReader.cpp`) keeps the payload of every datatype except `Int`, `Double` and `EncodedVal`. That is only right as long as the split layout uses the same bits as the folded one. 3.3 moves the marker bits of `SplitVocabulary` and the cell bits of `GeoCellGrid`, 3.4 changes the encoding of a `GeoPoint`, 3.5 the tags of the encoded IRIs and 3.7 the encoding of a `Date`. Each of them needs its own conversion in the converter that keeps the order of the `Id`s, else the permutations have to be sorted again. 3.4 also changes the `GeometryInfo` records of the geo vocabulary, which the converter copies unchanged today.
- The index format version. Both layouts share `indexFormatVersion`, and each point above changes only the split index. As long as the split layout is experimental this needs no new version, a split index is built again. Once it is used productively, it gets an own version in the upper bits of the version (`DECISIONS_index_format.md`, point 1).
- `SegmentLocalId` (3.3). If it simply got a 64-bit index next to the sub-vocabulary, the entries of the merger would grow from 16 to 24 bytes. Better: it stores only what the merger needs (sub-vocabulary, cell, position in the segment) in its own layout, and the index of the `Id` is built in `globalIdOf`. Then the entries stay at 16 bytes. Details and bit layouts in `DECISIONS_index_format.md`, point 2.
- The order of 2.4 and 3.6. Removing `alignas(16)` only helps after the 16-byte atomics are gone, because a `std::atomic` of a 16-byte type is aligned to 16 bytes by itself (to check with `alignof`). So first the atomics, then `alignas`. Templating `LocalVocabEntry` on the `Id` also removes the `Id::fromBits(lowerBound.get())` in `LocalVocab.cpp:104`, `IndexRebuilder.cpp:145`, `NamedCacheSecondaryVocabRewriter.cpp:48` and the conversion in `LocalVocabEntry.cpp:91`.
- The binary export (2.3). Writing 9 bytes changes the import as well. The octet stream export is also available in the JavaScript bindings (`QleverEmscriptenBindings.cpp:94`), so a client there reads 16 bytes per `Id`. Find out who uses it before changing it.
- The parser batches (2.1). The external sorter and the permutation writer take rows of `std::array<Id, N>`, so a column-wise batch needs a conversion at the hand-over or a column-wise sorter.

### 3.10 The export rounds doubles to 13 digits

`idToStringAndTypeForEncodedValue` (`ExportIds.cpp:268`) writes a double with `%.13g` (since #2486), or with `%.1f` if it has no fractional part. An exact round trip needs up to 17 digits. So in the split build two doubles that differ only in the last bits are different in the index and in all computations, but look the same in the result. I only saw the difference with something like `(?o - 1.0) * 1e16`.

- For the split build the export should write the shortest string that reads back to the same double. Then 0.1 stays `0.1`, but two different doubles never get the same string. `%.17g` would be exact too, but writes `0.10000000000000001` for 0.1.
- Not for the legacy build: there the stored double already lost 4 bits, so its shortest exact string would be a long number like `0.0999999999999996...`. The `%.13g` hides exactly these bits, and the output for existing users would change.
- `std::to_chars` for doubles needs libstdc++ of GCC 11, the C++17 job of the CI uses GCC 8.4. Portable alternative: try `%.15g`, read it back, and take `%.16g` or `%.17g` if the value differs.
- The test for the export of a large double from #3798 has to be adapted.
- An own small PR, not part of the split layout PRs.

## 4. Benchmarks and measurements

- Unexplained results: Olympics `16 order-by-height-limit` is 0.38 of legacy in both split builds, DBLP `30 strstarts-venue-group` 0.35 in B only, `38 filter-year-in-list` 0.87 in D. Compare the query plans and check that the order of the results is the same (so far I only compared the number of rows).
- `ExternalSorterBenchmark` with 400 MB: the push in B takes 4.5 times as long and its merge is faster than in A. Find out why (number of blocks per run, block boundaries).
- `GroupByHashMapBenchmark` aborts already on master: `getQec()` allows only 20 MB, the benchmark wants 80 MB. Give it its own context or an option for the limit.
- More repetitions or bigger inputs for the micro benchmarks with more than 10 % noise (`Distinct`, `Filter`, `BinaryExport`, the serialization).
- `JoinAlgorithmBenchmark` once with the default sizes (up to 10 million rows) for D against B.
- Linux on x86-64 with GCC (the CI compilers), because inlining decisions changed results by up to 20 % between compilers.
- An end-to-end run with updates on a split index (insert and delete, then queries), so that `LocatedTriples` and the delta triples are covered beyond the unit tests and the micro benchmark. Also as a benchmark: a data set with updates.
- The DBLP queries on the full DBLP: query 14 fails at the memory limit of 6 GB and query 34 at the timeout of 30 s, and query 14 caps the peak memory of the server in all builds. Make the join of 14 smaller and give 34 a `LIMIT`, then run the full DBLP again, also on a bigger machine as Johannes suggested (`benchmarks/end-to-end/PROTOCOL_full_dblp_benchmark_2026-11-24.md`).
- A run of the split builds with doubled byte limits (`memory-for-queries`, cache sizes), to separate the effect of the limits from the effect of the layout.
- The query planner decides ties at random per server start: `QueryPlanner::merge` and `findCheapestExecutionTree` take the first plan with the minimal cost in the iteration order of an `ad_utility::HashMap` keyed by strings, and `absl::Hash` is seeded by an address that changes with ASLR. Seen at `multicolumn-join-large` (scans of `PSO` or `POS` with the same cost). It applies to master and both layouts. For benchmarks this means that a query with a tie can switch its plan between two runs, so compare the plans when a single query jumps. Maybe report it to the QLever developers (a deterministic tie break, for example by the cache key).
- Report to the QLever developers that `--cache-max-size 0B` does not switch off the cache for small results (they count as 0 bytes). The runners clear the cache with `cmd=clear-cache` before every query.

## 4a. Ideas for later (split layout only)

- Integers: with the split layout an integer only overflows beyond `int64_t`, so the fallback of the parser to a double (`integerOverflowBehavior` in `RdfParser.cpp`) is needed much less often. Check that nothing assumes the 60-bit range.
- Doubles are exact, so `DISTINCT`, `GROUP BY` and joins no longer merge different values. Already active (262 more triples on Wikidata), mention it in the thesis as a gain in correctness.
- The datatype byte has 256 values, 14 are used. Possible: short strings of up to 8 bytes directly in the `Id` (no lookup in the vocabulary, like a small string optimization), `xsd:decimal` as a 64-bit fixed point number, `xsd:unsignedLong` in its full range. Each needs a datatype that only the split layout has (`DECISIONS_index_format.md`, point 6), so only when the split layout is the default.

## 5. Small checks

- D4: check the state of the CI job with the flag (#3882) on master.
- `ql::ranges::for_each` with an `IdRef` or `ConstIdRef` parameter on a split column does not compile with the C++17 backports (range-v3), but with `std::ranges` (checked again with a single file on 2026-11-27, both `IdRef` and `ConstIdRef` fail). The reason: the concept `indirectly_unary_invocable` of range-v3 still requires that the function can be called with `iter_common_reference_t` (`range/v3/iterator/concepts.hpp:529`). For a split column that is a temporary `SplitLayoutId`, and an `IdRef` from a temporary is deleted on purpose (`IdRef.h:342`). The common reference is the same with `std::ranges`, but libc++ no longer checks this requirement (`__iterator/concepts.h:246`, the standard dropped it as a defect report, P2997). The split layout has to build with C++17, so this has to be fixed. Next: remove the requirement in the range-v3 fork of QLever (`joka921/range-v3`) like the standard did, to be agreed with Johannes; otherwise no `IdRef` parameter in the backport mode. Check whether production code (not only the test `IdTable.rangeAlgorithmOnColumnWithIdRef`) uses `for_each` with an `IdRef` parameter, and which GCC versions of the CI already drop the requirement.
- `LazyGroupByRange::yieldFinalValue()` in `GroupByImpl.cpp` uses an allocator limit of exactly one row (`BYTES_PER_ID_COLUMN_ENTRY * inWidth_`). With split columns it works because both arrays allocate exactly one element, but there is no margin left.
- `CompressedRelationReader.cpp` runs `ql::ranges::unique` on a temporary block only to count distinct values for the statistics. Counting changes would need no writes. `countDistinctIds` compares bits, `unique` compares semantically, so first decide whether the bits are good enough.
- Six tests of `ServerTest` and four `IndexRebuilder.serverIntegration*` tests crash in `build-coverage` with a stack overflow in `ExportQueryExecutionTrees::selectQueryResultToStream`. Check whether master crashes in the same build.
- Outdated comments with 8 bytes per `Id` (`test/SortTest.cpp`, `SpatialJoinTest.cpp` `ManualConfigurations`, the comment above `EncodedIriManager`). Only change them when I touch the files anyway.
