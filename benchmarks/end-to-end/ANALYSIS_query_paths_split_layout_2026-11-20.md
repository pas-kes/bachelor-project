# Analysis: where the queries lose time with the split layout (2026-11-20)

Integration branch `integration_d1_2026-11-19` (master `8fbe1b19` plus D1a to D1f), worktree `worktrees/integration_d1`. All code locations refer to this branch.

The end-to-end runs (`PROTOCOL_end_to_end_benchmarks_2026-11-20.md`, section 3) show that the queries are slower with split columns: 17 % (scientists), 18 % (Olympics) and 21 % (DBLP, 50 queries) more server time than the legacy layout, measured with `computeResult`. In this document I follow the queries through the code, measure which operations cause the difference, and list the places I have to change for each improvement.

Short result:

- On the 50 DBLP queries, `StripColumns` causes 44 % of the extra time of D against A, `Sort` 23 %, `Join` 16 %, `MultiColumnJoin` 12 % and `Filter` 10 %. `GroupBy` is faster in D.
- `StripColumns` is only a `clone`, and `clone` copies split columns element by element through two temporary vectors. Fixing this is the first and biggest step.
- The sort comparator compares every column twice, and the joins check `UNDEF` with the full comparison. Both are small changes that help both layouts.
- Bigger changes (filter of two columns with a bit vector, sort by a permutation, a branch-free comparison) only make sense after measuring the small ones.

## 1. How I measured it

1. Time per operation. QLever returns the runtime information of a query with
   the time of every operation (`operation_time`, without its children). I ran
   all 50 DBLP queries (`queries_dblp_extended.json`) on the indexes of
   section 3.4 of the end-to-end protocol, on A (master legacy), B (master split) and D
   (integration split), each query 5 times after a warm-up, with the cache
   cleared before every run, and took the median per operation. B misses query
   14 (out of memory, see section 3.4 of the end-to-end protocol). Script:
   `archive/old-benchmark-scripts/profile_ops.py`, results in
   `bench-builds/profile-dblp/`, copied to
   `benchmarks/end-to-end/runs/profile_ops_dblp_2026-11-20/`.
2. Where the CPU time goes inside the operations. I sampled the server with the
   macOS profiler `sample` (8 seconds) while it ran one query in a loop, for
   the queries 05, 26, 42 and 46 on A and D. Scripts
   `archive/old-benchmark-scripts/sample_query.sh` and `sample_topstack.py`,
   results in `bench-builds/samples/`.
3. Reading the code of the operations that the first two steps point to.

## 2. The path of a query

A query goes through the parser and the query planner and is then executed as
a tree of operations. Every operation gets the results of its children as
`IdTable`s (fully materialized or lazily as blocks) and produces a new
`IdTable`. The layout matters wherever an operation reads or writes the `Id`s
of these tables. For the queries of my DBLP set the path is mostly:

1. `IndexScan` reads the blocks of a permutation and decompresses them
   (`CompressedRelationReader::decompressColumn` with `idColumnByteIO`, two
   ZSTD frames per split column).
2. `Join` (zipper or galloping join on one column) compares the join column of
   both inputs and writes the result rows with
   `AddCombinedRowToIdTable::flush`.
3. `MultiColumnJoin`, `OptionalJoin`, `Minus` and `Exists` compare several
   columns and use `findUndefRanges` for `UNDEF`.
4. `Filter` evaluates the expression (for a comparison of two variables in
   `RelationalExpressions.cpp`) and copies the rows that pass.
5. `Sort` (for joins and `GROUP BY`) and `OrderBy` copy their input with
   `Result::cloneIdTable` and sort the rows with `IdTableUtils::sort`.
6. `Distinct`, `GroupBy` and `StripColumns` (which removes the columns that are
   not needed any more) work on the sorted result.
7. The export converts the `Id`s of the result into strings (this is not part
   of `computeResult`).

## 3. Which operations cause the difference

![Extra time per operation](../../archive/evaluation-2026-11/figures/fig07_operations.svg)

Sum of the median operation times over the 49 DBLP queries that run in all
three builds (all except query 14):

| Operation | A [ms] | B [ms] | D [ms] | B/A | D/A | D/B |
|---|---|---|---|---|---|---|
| StripColumns | 544 | 957 | 1403 | 1.76 | 2.58 | 1.47 |
| Join | 1191 | 1385 | 1544 | 1.16 | 1.30 | 1.11 |
| Sort | 1053 | 1354 | 1474 | 1.29 | 1.40 | 1.09 |
| Filter | 2582 | 2438 | 2546 | 0.94 | 0.99 | 1.04 |
| MultiColumnJoin | 224 | 258 | 295 | 1.15 | 1.32 | 1.14 |
| TransitivePath | 241 | 343 | 380 | 1.42 | 1.58 | 1.11 |
| OrderBy | 370 | 448 | 457 | 1.21 | 1.24 | 1.02 |
| Distinct | 77 | 106 | 121 | 1.38 | 1.57 | 1.14 |
| OptionalJoin | 119 | 134 | 148 | 1.13 | 1.24 | 1.10 |
| Minus | 14 | 16 | 21 | 1.14 | 1.50 | 1.31 |
| Bind | 61 | 71 | 71 | 1.16 | 1.16 | 1.00 |
| IndexScan | 176 | 211 | 195 | 1.20 | 1.11 | 0.92 |
| GroupBy | 10802 | 10672 | 10332 | 0.99 | 0.96 | 0.97 |
| whole queries | 17571 | 18499 | 19110 | 1.05 | 1.09 | 1.03 |

These sums are dominated by the few long queries (the `GROUP_CONCAT` of query
34 alone takes 5.4 s in `GroupBy`, the string filters 2 to 3 s), so the ratio
of the whole queries (1.09) is smaller than the geometric mean over the queries
in the end-to-end protocol (1.21), where every query counts the same. For the question
which operation to improve, the sums are the right measure, because they show
where the absolute time goes.

The sum over the 50 queries including query 14 (only A and D) gives the share
of every operation in the difference D minus A (2420 ms): StripColumns 44 %,
Sort 23 %, Join 16 %, MultiColumnJoin 12 %, Filter 10 %, TransitivePath 6 %,
OrderBy 4 %, Distinct 2 %, and GroupBy minus 19 % (it is faster in D).

The operation times do not add up exactly to the query time. For example in
query 46 (transitive path) StripColumns is 847 ms slower in D, but the whole
query only 386 ms, because the `GroupBy` above it is 608 ms faster. I think
the time is attributed differently when results are passed on lazily. So the
shares above are a good guide, but not exact.

The queries with the biggest absolute difference and their operations
(D minus A):

| Query | A [ms] | D [ms] | Operations with the biggest difference |
|---|---|---|---|
| 14 multi-column-join-author-stream | 2419 | 3300 | Filter +280, MultiColumnJoin +210, StripColumns +209 |
| 46 property-path-transitive | 2130 | 2516 | StripColumns +847, TransitivePath +139 |
| 05 coauthor-pairs-count | 388 | 565 | Filter +143, Join +33 |
| 42 distinct-stream-year-author | 410 | 574 | Sort +91, Distinct +42, Join +28 |
| 43 group-author-year-order-by-count | 602 | 753 | Sort +64, GroupBy +38, OrderBy +26 |
| 26 last-author-two-column-join | 395 | 534 | Sort +57, MultiColumnJoin +52, Join +31 |

## 4. The places to change

Ordered by the expected gain. For every point: where in the code, what the
problem is, the evidence, what to do, and how to check it.

### 4.1 Copying a split column element by element (`clone`)

- Where: `IdColumnVector::insertImpl` (`src/engine/idTable/splitLayout/IdColumnVector.h:183`)
  and the range constructor (same file, line 80), called by `IdTable::clone`
  (`src/engine/idTable/IdTable.h:529`), which calls `target.insert(...)` per
  column.
- Users: `StripColumns::computeResult` (`src/engine/StripColumns.cpp:135`,
  `asColumnSubsetView(subset_).clone()`), `Result::cloneIdTable`
  (`src/engine/Result.h:247`) and with it `Sort` (`src/engine/Sort.cpp:98`),
  `OrderBy` (`src/engine/OrderBy.cpp:153`), `Bind`, `ExistsJoin`, `Union`,
  `NeutralOptional`, `RowNumber`, `TextLimit`, `Describe` and the named result
  cache (`src/engine/Operation.cpp:464`). `Minus` clones its left input only
  when the right input is empty (`src/engine/Minus.cpp:194`).
- Problem: `insertImpl` converts every element to an `Id`, pushes payload and
  datatype into two temporary `std::vector`s without `reserve` and then inserts
  them, so every entry is copied twice and not with `memcpy`. The temporary
  vectors also use the default allocator, so they are not counted by the memory
  limit of the query.
- Evidence: `IdTableResizeCloneBenchmark` (`clone` 2.36 times as long as in B,
  4.75 times as long as in A), StripColumns 2.58 times as long in D as in A
  (44 % of the whole difference), and in the samples of query 42 an
  out-of-line `std::vector::emplace_back` with 3.3 % of the samples in D (in A
  a similar function, `__emplace_back_slow_path`, has 1.0 %).
- What to do: if the source is a split column (or a view of one), insert its
  `rawPayloads()` and `rawDatatypes()` ranges directly into the two vectors
  (`std::vector::insert` of contiguous ranges, which becomes a `memcpy`). For
  other sources at least `reserve` and write into the final vectors directly.
- Expected: `clone` close to the time of A (9 instead of 8 bytes per entry), so
  StripColumns, the copy in `Sort`/`OrderBy` and LIMIT/OFFSET get most of their
  difference back. My estimate is 30 to 50 % of the difference D minus A of the
  DBLP queries.
- Check with: `IdTableResizeCloneBenchmark`, `ResultLimitOffsetBenchmark`,
  `IdTableInsertAtEndBenchmark` ("clone (for comparison)"), then DBLP end to
  end (queries 46, 42, 43, 26).

### 4.2 The sort of the rows (`Sort`, and the sort inside `OrderBy`)

- Where: `IdTableUtils::sort` (`src/index/IdTableUtils.cpp:12`), called by
  `Sort::computeResultInMemory` (`src/engine/Sort.cpp:148`). The sort itself
  is `SortConfig::sort` with `blockIndirectSort` and pdqsort on the rows of an
  `IdTableStatic`.
- Problem: (a) for two and more sort columns the comparator compares every
  column twice, first with `!=` and then with `<` (`IdTableUtils.cpp:34`
  and `:48`), so `IdBase::compareThreeWay` runs twice per column; with split
  columns every call reads the entry from two arrays. (b) Swapping two rows
  swaps payload and datatype in two arrays per column, through proxies.
- Evidence: Sort 1.40 times as long in D as in A and 1.09 times as long as in
  B. In the samples of query 42 `iter_swap` of the rows has 4.4 % in D against
  2.9 % in A. `OrderBySortBenchmark`: Sort on two columns D/B 1.19.
- What to do: (a) compare each column once with `compareThreeWay` and return
  on the first non-zero result. This helps both layouts. (b) For split columns
  it could be faster to sort a permutation of row indices by the sort columns
  and then gather every column once (column-wise), instead of swapping whole
  rows. That is a bigger change and needs a benchmark first.
- Check with: `OrderBySortBenchmark`, `BlockIndirectSortBenchmark` (the
  `IdTable` sorts), `JoinAlgorithmBenchmark` ("Time for sorting"), DBLP queries
  42, 43, 26.

### 4.3 Writing the join result (`AddCombinedRowToIdTable::flush`)

- Where: `src/engine/AddCombinedRowToTable.h:282` (`flush`), the lambdas
  `writeJoinColumn` and `writeNonJoinColumn`.
- Problem: for every entry of the result it reads the source entry through the
  column (two arrays with split columns), checks `isUndefined()` or
  `resultId == Id::makeUndefined()` (lines 309, 329, 338, 361, 380), and writes
  it through a proxy. `IdBase::isUndefined` (`src/global/IdBase.h:194`) is
  implemented as `derived() == makeUndefined()`, which goes through the full
  `compareThreeWay` with its checks for `LocalVocabIndex`.
- Evidence: Join 1.30 times as long in D as in A, MultiColumnJoin 1.32,
  OptionalJoin 1.24. `JoinAlgorithmBenchmark` (`PROTOCOL_idtable_benchmarks_2026-11-19.md`): merge
  join D/B 1.40.
- What to do: check for `UNDEF` only on the datatype
  (`getDatatype() == Datatype::Undefined`), which reads only the datatype array
  of a split column, and copy payloads and datatypes of a column in two
  separate loops. Before changing `isUndefined` itself I have to check that
  every `UNDEF` has payload 0 in both layouts (it is created only by
  `makeUndefined`, but `fromBits` could create others).
- Check with: `JoinAlgorithmBenchmark`, `UndefJoinBenchmark`, DBLP queries
  05, 06, 49, 32.

### 4.4 `FILTER` with a comparison of two variables

- Where: the general case of the relational expressions
  (`src/engine/sparqlExpressions/RelationalExpressions.cpp:237` to `:258`) and
  the copy of the rows in `Filter::computeFilterImpl`
  (`src/engine/Filter.cpp:228`, `resultTable.push_back(input[i])`).
- Problem: for `FILTER(?a1 != ?a2)` the expression is evaluated row by row via
  generators and a variant visit, and the boolean result is stored as a
  `VectorWithMemoryLimit<Id>`, so 16 bytes per row with the split `Id`. Then
  the filter evaluates the effective boolean value of every row again and
  copies every passing row with `push_back`, entry by entry through the split
  columns.
- Evidence: query 05, Filter 235 ms in A and 377 ms in D (32.7 million rows).
  In the samples of query 05 in D an out-of-line `std::vector::emplace_back`
  has 19.7 %, `IdTable::push_back` 5.9 % and `RelationalExpression::evaluate`
  6.3 % (1.7 % in A). In total Filter is about the same in all builds, because
  the slow string filters (`CONTAINS`, `STRLEN`) do not depend on the layout.
- What to do: for comparisons of two columns produce the result as a
  bit vector or `SetOfIntervals` and copy the passing rows column by column
  (first collect the row indices, then gather every column), like
  `insertAtEnd` does for intervals.
- Check with: `FilterLayoutBenchmark` ("unsorted column"), DBLP queries 05 and
  14.

### 4.5 Comparing `Id`s in general

- Where: `IdBase::compareThreeWay` (`src/global/IdBase.h:443`) and
  `SplitLayoutIdBitRepresentation::compareThreeWay` (datatype first, then
  payload).
- Problem: the split comparison has two steps and branches on the datatype. On
  columns with mixed datatypes this is much slower than the one comparison of a
  `uint64_t` in the legacy layout.
- Evidence: `IdCompareHashBenchmark`, `<` on mixed `Id`s 6.3 times as long in
  B and D as in A, on positions in the vocabulary 1.47 times. In the samples
  `compareThreeWay` has a slightly bigger share in D (for example 6.9 % against
  4.9 % in query 46).
- What to do: compare datatype and payload as one 128-bit value (datatype in
  the high bits), without a branch. Check in the assembly that the compiler
  produces a branch-free comparison.
- Check with: `IdCompareHashBenchmark`, then `OrderBySortBenchmark` and
  `DistinctBenchmark`, because every sort and `DISTINCT` uses it.

### 4.6 `DISTINCT`

- Where: `Distinct::distinct` (`src/engine/Distinct.cpp:142`, in place) and
  `Distinct::outOfPlaceDistinct` (line 196), both with `matchesRow` (line 135).
- Problem: it compares rows entry by entry with `Id::operator==` (the full
  `compareThreeWay`) and moves rows through proxies.
- Evidence: Distinct 1.57 times as long in D as in A (1.14 times as long as in
  B), `DistinctBenchmark` about 2 times as long in B and D for inputs without
  duplicates.
- What to do: first measure again after 4.1 and 4.5, because most of the cost
  is the comparison. If it is still slow, compare the payload and datatype
  arrays of the key columns directly.
- Check with: `DistinctBenchmark`, DBLP query 42 (the other two queries with a
  `Distinct`, 18 and 21, spend only 2 to 3 ms in it).

### 4.7 Smaller points

- TransitivePath (`src/engine/TransitivePathImpl.h`, hash maps and sets of
  `Id`): 1.58 times as long in D, 1.42 in B, so mostly the 16 bytes of the `Id`
  as a key, plus the StripColumns clone above it. After 4.1 measure again.
- `Minus`: 1.50 times as long in D, but only 7 ms in total in my queries.
- Memory, not time: the binary export writes 16 bytes per entry with padding
  (section 5.2 of `PROTOCOL_layout_benchmarks_2026-11-20.md`), the hash containers keep 16-byte keys, and the
  results of expressions are vectors of 16-byte `Id`s (see 4.4).
- The index build takes 20 to 23 % longer with the split `Id` (DBLP), with and
  without split columns. The time goes to the phases that convert and sort
  `Id`s, the peak memory (25 % more) to the parser batches of
  `std::array<Id, 4>` and the ID maps of the vocabulary merger. Details in
  sections 4 and 5 of the end-to-end protocol. The split columns do not help
  there, it needs its own changes in the index builder.

### 4.8 What does not need work

- `GroupBy` is slightly faster in D than in A (0.96) in my queries. The hash
  map and the sorted variant do not show a problem.
- `IndexScan` and the decompression are faster in D than in B (0.92), the two
  ZSTD frames per column are not a problem.
- Expressions on single columns are faster with split columns
  (`SparqlExpressionBenchmark`, `PROTOCOL_idtable_benchmarks_2026-11-19.md`).

## 5. Order of work

1. 4.1 (`clone`): small, local change in `IdColumnVector`, biggest gain.
2. 4.2 (a) and 4.3 (`UNDEF` check on the datatype): small changes, help both
   layouts or at least do not hurt the legacy layout.
3. 4.5 (branch-free comparison): small change, but needs care with the
   `LocalVocabIndex` case and an assembly check.
4. 4.4 (filter of two columns) and 4.2 (b) (sort by permutation): bigger
   changes, only after measuring how much 1 to 3 already bring.
5. 4.6 and 4.7: measure again after the others.

After every step: the micro benchmark of that point in A to D, then the DBLP
run with `run_ab_index_once.py --reuse-index` (section 9 of the end-to-end protocol).

## 6. Self-check

I went through this document again and checked the claims against the data
and the code:

- The numbers of section 3 come from `profile-dblp/*.json` (medians of 5 runs,
  cache cleared). I recomputed the sums and the share of StripColumns
  (1068 ms of 2420 ms, 44 %) from the files.
- While checking I corrected four things in the first version of this
  document: the line numbers of the comparator (34 and 48, not 22 and 46), the
  names of the functions of `Distinct`, the queries for checking `Distinct`
  (query 02 has no `Distinct` operation), and that `Minus` clones only when its
  right input is empty.
- The code locations are from the integration worktree. I checked that
  StripColumns really clones in the materialized case (line 135), that `Sort`
  clones only for fully materialized inputs that fit into memory (line 98, the
  lazy and the external case do not use `clone`), that the comparator compares
  twice for two and more columns, that `flush` checks `isUndefined` per entry,
  and that the general relational comparison stores its result as a vector of
  `Id`.
- Limits of the evidence: the operation times are not exact when results are
  passed on lazily (query 46). The samples are 8-second windows and not
  normalized to the number of executed queries, and in a release build the
  symbol names can be misleading (identical code folding, inlining: in A the
  copy of `clone` shows up as an `absl::inlined_vector` insert, in query 05 the
  push into the result vector is inlined in A and out of line in D). So I use
  the samples only to see which code is hot, not for exact ratios.
- The expected gain of 4.1 (30 to 50 % of the difference) is an estimate from
  the share of StripColumns and the copy inside `Sort`, not measured. Whether
  4.2 (b) and 4.4 are worth it can only be decided with a prototype.
- The DBLP part contains only publications (no person records), and all
  measurements are from one machine (Apple M5, macOS). Linux with GCC can
  behave differently (see `PROTOCOL_tie_vs_array_2026-10-08.md`).
