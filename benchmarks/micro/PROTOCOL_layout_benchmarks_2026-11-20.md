# Protocol: micro benchmarks of the legacy and the split layout (2026-11-20)

Branch `create_64bit_id_layout_benchmarks` (16 new benchmarks, local), master `8fbe1b19` and the D1 integration branch `integration_d1_2026-11-19`, each with and without `USE_SPLIT_LAYOUT`.

After the first `IdTable` benchmarks (`PROTOCOL_idtable_benchmarks_2026-11-19.md`) I wanted to measure all places where the split layout really behaves differently from the legacy layout, not only the joins, the sort and the expressions. For this I went through all merged `create_64bit*` PRs and the D1 PRs, collected the functions that differ between the layouts, wrote one micro benchmark for each group of them and ran them in the four builds A to D. The end-to-end runs with the same builds are in `PROTOCOL_end_to_end_benchmarks_2026-11-20.md`.

Short result:

- D1 without the flag costs nothing: C/A is between 0.99 and 1.03 in all 16 benchmarks.
- The split columns (D against B) save a lot of memory and make everything faster that copies whole columns as bytes (serialization 0.43, `insertAtEnd` 0.64, compression 0.84, external sorter 0.52, the `Filter` with intervals 0.67).
- They make everything slower that compares or moves single rows over several columns (`Sort` 1.19, the merge of updates 1.41, joins with `UNDEF` 1.74).
- `IdTable::clone` is 2.36 times slower with split columns than with 16-byte columns and 4.75 times slower than in the legacy layout, because `IdColumnVector::insert` copies element by element. This is the biggest single finding and a fault of the code, not of the layout.
- On disk the split columns cost almost nothing: the compressed permutation blocks are 0.5 % bigger than in the legacy layout, the files of the external sorter are the same size.

## 1. Question

1. Which functions behave differently in the two layouts, and which of them can be measured on their own?
2. For each of them: how much faster or slower is the split `Id` (B/A), and what do the split columns add (D/B)?
3. Does D1 without the flag change any of them (C/A)?
4. How big are the data structures in each layout, in memory and on disk?

## 2. Which code differs between the layouts

I went through the diffs of the 23 merged PRs (#3459 to #3882) and of the seven
D1 PRs (#3942 to #3947, #3962). Most of the merged PRs only change names,
aliases, includes, tests or constants and behave the same in both layouts. The
places that really differ:

| Where | Legacy | Split |
|---|---|---|
| `Id` (`FoldedValueId` against `SplitLayoutId`, `IdBase`) | 8 bytes, datatype in the 4 high bits | 16 bytes, of which 9 are used (payload, datatype byte, 7 bytes padding) |
| `getInt`, `getDouble`, `makeFromInt`, `getDatatype` | shift and mask | plain loads and stores |
| comparison and `==` (`compareBitwiseImpl`) | one `uint64_t` comparison | datatype first, then payload |
| `AbslHashValue` | one `uint64_t` | two fields |
| `incremented` | `+ 1` | `+ 1` with a branch for the overflow of the payload |
| columns of `IdTable` (D1) | `std::vector<Id>` | `IdColumnVector`: payloads and datatypes in two arrays, 9 bytes per entry, elements are proxies |
| `BYTES_PER_ID_COLUMN_ENTRY` (#3553) | 8 | 16 on master, 9 with D1; used for block sizes and memory limits of `CompressedExternalIdTable`, `Sort`, `GroupBy`, `IndexScan`, the index build |
| `idColumnByteIO` (#3880) | one chunk per column for ZSTD | two chunks per split column (payloads and datatypes, two ZSTD frames) |
| serialization (D1c) | one array per column | payloads and datatypes as two arrays of the same size (`ParallelArrays`) |
| binary export (#3874) | 8 bytes per entry, version 1 | the bit representation with 16 bytes per entry, own version |
| `ql::shift_left` (D1b) | `memmove` per column | member `shiftLeft` of the split iterator, two `memmove` |

From these I chose the users that can be measured with a micro benchmark and
are not covered yet. The existing benchmarks already cover the join algorithms,
`blockIndirectSort`, the expressions, the row comparison of `LocatedTriples`
(`TieVsArrayBenchmark`) and `IdColumnVector` alone.

## 3. The 16 new benchmarks

Branch `create_64bit_id_layout_benchmarks` (local, not pushed), based on
master `8fbe1b19`, one commit per benchmark. All of them build and run in all
four configurations without warnings.

| Benchmark | What it measures |
|---|---|
| `IdPrimitivesBenchmark` | `makeFromInt`, `getInt`, `makeFromDouble`, `getDouble`, `getDatatype`, `isUndefined`, `incremented`, `getVocabIndex` on 10M `Id`s |
| `IdCompareHashBenchmark` | `<`, `==`, `std::sort`, `absl::Hash`, hash set and hash map of `Id`s, with their memory |
| `IdTableRowAppendBenchmark` | `push_back` and `emplace_back` of rows, 1, 3 and 8 columns |
| `IdTableInsertAtEndBenchmark` | `insertAtEnd` of whole tables, blocks, short intervals, with a permutation |
| `IdTableResizeCloneBenchmark` | `resize`, `reserve`, `clone`, `erase`, `shrinkToFit`, memory per row |
| `ResultLimitOffsetBenchmark` | `Result::applyLimitOffset` (`shift_left` on the columns) |
| `DistinctBenchmark` | the `Distinct` operation on 1 and 3 of 3 columns |
| `OrderBySortBenchmark` | the `Sort` operation on 1 to 3 columns and `ORDER BY` ascending and descending |
| `UndefJoinBenchmark` | `OptionalJoin` and `MultiColumnJoin` on two columns with and without `UNDEF` |
| `GroupByLayoutBenchmark` | `GROUP BY` with `COUNT` and `SUM`, sorted input, hash map, `Sort` + `GROUP BY` |
| `FilterLayoutBenchmark` | the `Filter` operation on a sorted column (intervals) and an unsorted column (booleans) |
| `CompressedColumnBlocksBenchmark` | ZSTD compression and decompression of permutation blocks, compressed bytes per `Id` |
| `ExternalSorterBenchmark` | `CompressedExternalIdTableSorter` with `SortBySPO`, push and merge, size of the file |
| `IdTableSerializationBenchmark` | writing and reading a `NamedResultCache::Value`, owning and without copy, serialized bytes |
| `BinaryExportBenchmark` | `ExportBatch` of the binary export, exported bytes |
| `LocatedTriplesMergeBenchmark` | building `LocatedTriplesPerBlock` and `mergeTriples` for 50 blocks |

Some details that matter for the numbers:

- Every benchmark writes the layout, `sizeof(Id)`, `BYTES_PER_ID_COLUMN_ENTRY`
  and the measured memory of one entry of an `IdTable` into its metadata. The
  memory is measured with an allocator with a limit that is never reached,
  whose counter shows the allocated bytes. Where the layout changes a size
  (hash containers, tables, compressed bytes, file of the sorter, serialized
  and exported bytes), the benchmark reports it as metadata too.
- The data is random with a fixed seed, so all builds measure the same data.
  `Mixed` means 70 % positions in the vocabulary, 15 % integers, 10 % doubles
  and 5 % `UNDEF`.
- The benchmarks of whole operations use their own `QueryExecutionContext`
  with an unlimited allocator, because the context of `getQec()` only allows
  100 MB. The input (a `ValuesForTesting`) is computed once before the
  measurement, so that its copy is not measured.
- On the integration branch the helper writes into the columns with
  `column[i] = ...`, because the restricted reference of a split column can only
  be assigned as a temporary. With a range-for over the column it did not
  compile there.

## 4. Setup and method

- Apple M5 (10 cores), 16 GB RAM, Apple clang 21.0.0, Release (`-O3 -DNDEBUG`),
  C++20, libc++. I closed the other programs before the run.
- The same four configurations as on 2026-11-19, with the new benchmarks merged
  in:

| Name | Source | `USE_SPLIT_LAYOUT` | Bytes per entry of an `IdTable` |
|---|---|---|---|
| A | master `8fbe1b19` + benchmarks | OFF | 8 |
| B | master `8fbe1b19` + benchmarks | ON | 16 |
| C | integration (master + D1a to D1f + benchmarks, `875510c5`) | OFF | 8 |
| D | integration | ON | 9 |

- `bench-builds/run_bench2.sh`: 15 rounds, in every round all 16 benchmarks,
  the order of the configurations rotates (A B C D, then B C D A, ...). Every
  round starts only when the load average is below 2. All 15 rounds started at
  a load between 1.86 and 1.99. Total time 51 minutes.
- `analyze.py` takes the median of the 15 rounds per measurement and the ratios
  of the medians. For the overview I use the geometric mean of the ratios.
  `sizes.py` collects the sizes from the metadata.
- Noise (median of IQR/median per measurement): below 3 % for
  `IdPrimitives`, `IdCompareHash`, `GroupBy`, `OrderBySort`, `UndefJoin`,
  `CompressedColumnBlocks`; 3 to 6 % for `ExternalSorter`, `InsertAtEnd`,
  `LocatedTriplesMerge`; 8 to 15 % for `Distinct`, `Filter`, `BinaryExport`,
  `RowAppend` and `ResizeClone` (legacy) and `ResultLimitOffset` (D); up to
  24 % for the serialization in A and B. So for the last group only
  differences above about 20 % mean something.
- Raw data: `bench-builds/results-layout-2026-11-20/` (960 JSON files), full
  tables in `bench-builds/analysis-layout.md`, sizes in
  `bench-builds/sizes-layout.txt`.

## 5. Results

### 5.1 Overview (geometric mean of the ratios)

![Micro benchmarks, D relative to B](../../archive/evaluation-2026-11/figures/fig05_micro_split_columns.svg)

The figure shows D/B, the table all ratios.

| Benchmark | B/A | C/A | D/A | D/B |
|---|---|---|---|---|
| IdPrimitives | 1.64 | 1.03 | 1.66 | 1.01 |
| IdCompareHash | 1.68 | 1.00 | 1.68 | 1.00 |
| IdTableRowAppend | 1.54 | 1.00 | 1.26 | 0.82 |
| IdTableInsertAtEnd | 1.82 | 1.00 | 1.50 | 0.83 |
| IdTableResizeClone | 1.62 | 1.00 | 2.97 | 1.83 |
| ResultLimitOffset | 2.02 | 1.01 | 3.88 | 1.92 |
| Distinct | 1.69 | 0.99 | 1.62 | 0.96 |
| OrderBySort | 1.19 | 1.00 | 1.31 | 1.10 |
| UndefJoin | 1.10 | 1.00 | 1.55 | 1.41 |
| GroupByLayout | 1.18 | 0.99 | 1.22 | 1.03 |
| FilterLayout | 1.75 | 1.00 | 1.35 | 0.77 |
| CompressedColumnBlocks | 1.17 | 1.00 | 1.00 | 0.86 |
| ExternalSorter | 1.76 | 1.00 | 1.38 | 0.78 |
| IdTableSerialization | 1.31 | 1.02 | 0.77 | 0.59 |
| BinaryExport | 1.03 | 0.99 | 1.04 | 1.02 |
| LocatedTriplesMerge | 1.19 | 1.00 | 1.46 | 1.22 |

C/A is between 0.99 and 1.03. The 1.03 of `IdPrimitives` comes from
`isUndefined` (1.14) and `makeFromInt` (1.07), both measurements of a few
milliseconds, I count this as noise.

### 5.2 Sizes

| What | A | B | D |
|---|---|---|---|
| entry of an `IdTable` (measured) | 8 B | 16 B | 9 B |
| table with 10M rows and 4 columns | 320 MB | 640 MB | 360 MB |
| hash set of 1M distinct `Id`s | 17.8 MB | 33.6 MB | 33.6 MB |
| hash map `Id` to counter, 1M keys | 33.6 MB | 49.3 MB | 49.3 MB |
| serialized named result, per entry | 8.0 B | 16.0 B | 9.0 B |
| binary export, per entry | 8.0 B | 16.0 B | 16.0 B |
| compressed permutation blocks, total | 58.98 MB | 62.27 MB | 59.25 MB |
| compressed objects (mixed column), per `Id` | 5.02 B | 5.34 B | 5.05 B |
| file of the external sorter (100 MB limit), per `Id` | 2.78 B | 2.84 B | 2.78 B |

C has the same sizes as A everywhere. Outside of the `IdTable` (hash
containers, vectors of `Id`) the split `Id` takes 16 bytes in B and D alike.
The binary export writes the bit representation including the 7 bytes of
padding, also with split columns.

### 5.3 The `Id` itself (B against A, D is the same)

| Measurement | A [ms] | B/A |
|---|---|---|
| `getInt` (sum) | 1.07 | 2.03 |
| `getDatatype` | 1.11 | 2.04 |
| `incremented` | 1.47 | 2.09 |
| `getDouble` (sum) | 4.81 | 0.97 |
| `<` on vocabulary positions | 4.72 | 1.47 |
| `<` on mixed `Id`s | 4.72 | 6.33 |
| `==` on mixed `Id`s | 5.54 | 5.34 |
| `std::sort` of mixed `Id`s | 553.9 | 1.15 |
| hash set lookup (vocabulary) | 31.7 | 1.88 |

The loops over a vector of `Id`s take about twice as long, which fits the
twice as many bytes that have to be read, not the missing shifts (they would
make the split `Id` faster). The comparison of mixed `Id`s is 5 to 6 times
slower. My guess is that the split comparison branches on the datatype first
and mispredicts on random datatypes, while the legacy comparison is one
branch-free comparison of `uint64_t`. I have not checked this in the assembly
yet. In a real sort the difference is only 15 %.

### 5.4 Operations on whole columns (split columns help)

| Measurement | A [ms] | B/A | D/A | D/B |
|---|---|---|---|---|
| `insertAtEnd` whole table | 10.3 | 1.99 | 1.28 | 0.64 |
| `insertAtEnd` intervals of 4 rows | 14.6 | 1.10 | 1.34 | 1.22 |
| `Filter` sorted column, 50 % pass | 12.0 | 1.91 | 1.27 | 0.67 |
| `Filter` unsorted column, 50 % pass | 65.7 | 1.49 | 1.46 | 0.98 |
| serialization, write | 28.4 | 1.89 | 0.82 | 0.43 |
| serialization, read without copy | 4.8 | 0.95 | 0.50 | 0.52 |
| compression of the blocks | 327.9 | 1.21 | 1.01 | 0.84 |
| external sorter, merge (100 MB) | 575.7 | 2.41 | 1.25 | 0.52 |

Where whole columns are copied as bytes, D is close to A or even faster (the
serialization). `insertAtEnd` copies with `std::copy` over the proxies of the
split column and still gets 0.64 of B, so the compiler seems to turn this into
fast copies at least for long ranges (I did not check the assembly). For very
short intervals (4 rows) the cost per call dominates and D is slower than B.
The read without copy is twice as fast in D, I think because it only checks
the datatypes array for `LocalVocabIndex`.

### 5.5 `clone` and everything that uses it

| Measurement | A [ms] | B/A | D/A | D/B |
|---|---|---|---|---|
| `clone` (10M rows, 4 columns) | 18.9 | 2.01 | 4.75 | 2.36 |
| `clone` + `erase` of the first quarter | 23.4 | 2.00 | 4.04 | 2.02 |
| `Result::applyLimitOffset`, `OFFSET 10%` | 41.2 | 2.02 | 2.79 | 1.38 |
| `Result::applyLimitOffset`, small window | 18.6 | 2.01 | 4.82 | 2.39 |

`IdTable::clone` calls `target.insert(target.end(), first, last)` per column.
`IdColumnVector::insert` first fills two temporary vectors with `push_back`
element by element and then inserts them, so every entry is copied twice and
without `memcpy`. The `TODO<pas-kes>` at the range constructor of
`IdColumnVector` already says that this is slow. All measurements of
`ResultLimitOffset` contain a clone of the input, so they show the same effect
(the `shift_left` itself is fine: `OFFSET 10%` minus the clone is about
25 ms in D against 22 ms in A). A `clone` that copies the two arrays with
`std::copy` or `insert` of the underlying vectors should bring D close to A.

### 5.6 Operations on single rows (split columns cost)

| Measurement | A [ms] | B/A | D/A | D/B |
|---|---|---|---|---|
| `Sort` on 2 columns, vocabulary | 208.5 | 1.18 | 1.41 | 1.19 |
| `ORDER BY` on 2 columns | 325.3 | 1.15 | 1.16 | 1.01 |
| `GROUP BY`, sorted input, 1M groups | 102.1 | 1.09 | 1.17 | 1.08 |
| `GROUP BY`, hash map, 1M groups | 236.8 | 1.20 | 1.16 | 0.97 |
| `GROUP BY`, `Sort` + `GROUP BY`, 1M groups | 450.7 | 1.16 | 1.33 | 1.15 |
| `Distinct` on 3 columns, many duplicates | 32.7 | 1.29 | 1.26 | 0.98 |
| `mergeTriples`, 10 000 updates | 33.2 | 1.13 | 1.60 | 1.41 |
| `OPTIONAL` on 2 columns, no `UNDEF` | 48.3 | 1.19 | 1.17 | 0.99 |
| `OPTIONAL` on 2 columns, 1 % `UNDEF` | 546.0 | 1.04 | 1.75 | 1.68 |
| join on 2 columns, 1 % `UNDEF` | 541.2 | 1.02 | 1.78 | 1.74 |
| `push_back` into `IdTableStatic<8>` | 65.2 | 1.75 | 2.44 | 1.39 |
| `push_back` into a dynamic `IdTable` with 8 columns | 66.6 | 1.73 | 1.31 | 0.75 |

The `Sort` operation is 15 to 19 % slower with split columns, which fits the
sort of an `IdTable` from 2026-11-19 (17 % with one thread). `ORDER BY`
compares with its own comparator and does not get slower. The merge of updates
(`mergeTriples`) is 41 % slower than in B, which is more than the row
comparison alone (`TieVsArrayBenchmark`, 10 %), so the copy of the rows into
the result has to play a role too. The joins with `UNDEF` are 70 % slower in D,
without `UNDEF` they are the same as in B. `push_back` into an `IdTableStatic`
gets slower with split columns, into a dynamic `IdTable` faster. I cannot
explain these three yet.

### 5.7 External sorter and binary export

The external sorter with the 400 MB limit has two strange numbers: B needs
4.5 times as long for the push, and its merge is faster than in A (0.72). All
configurations write a file of almost the same size there, so I cannot explain
it yet. Maybe the blocks are cut at different places because the number of rows
per block follows from the bytes per entry. The 100 MB case looks normal
(merge D/B 0.52, D/A 1.25). The binary export is the same in all configurations within its
noise (10 %), although B and D write twice as many bytes.

## 6. Interpretation

- For merging D1 the most important result again: without the flag nothing
  changes.
- The split `Id` alone (B) is slower than the legacy `Id` almost everywhere,
  mostly because it is twice as big. The split columns (D) take back a large
  part of that wherever columns are processed as a whole and stay close to the
  legacy layout in memory and on disk.
- What is slower in D than in B are the operations that work row by row on
  several columns: `Sort`, the merge of updates, the joins with `UNDEF`, and
  `clone` because of its element-wise implementation. Except for `clone` I do
  not know yet if this comes from the layout (two arrays per column, so twice
  as many memory areas per row) or from code that could be better (for example
  the proxies in the comparators and in the copy of rows). That needs a look at
  the assembly.
- The binary export keeps 16 bytes per entry with split columns. If the format
  for the split layout wrote only the 9 used bytes (or payloads and datatypes
  separately), it would be almost as small as in the legacy layout.

## 7. Limits

- One machine (Apple M5, macOS, Apple clang 21). The micro benchmarks run single threaded unless the operation itself uses threads.
- Synthetic data with a fixed seed. `Mixed` (70 % vocabulary, 15 % integers, 10 % doubles, 5 % `UNDEF`) is my guess of a typical result, real data can have other mixes.
- Benchmarks with more than 10 % noise (`Distinct`, `Filter`, `BinaryExport`, `RowAppend`, `ResizeClone` in A, the serialization in A and B) only show differences above about 20 %.
- I explain several numbers without having looked at the assembly (the faster `insertAtEnd`, the slower mixed comparison, `push_back` into `IdTableStatic`).

## 8. Open points

Also in `plan/TODO_id_refactor_performance.md`.

- `IdTable::clone` and `IdColumnVector::insert` with split columns: copy the payloads and the datatypes as two blocks (the `TODO<pas-kes>` at the range constructor). Then measure `IdTableResizeCloneBenchmark` and `ResultLimitOffsetBenchmark` again.
- Joins with `UNDEF` (`findUndefRanges` and the zipper join with several columns) are 70 % slower with split columns: look at the assembly.
- `mergeTriples` 41 %, `Sort` 15 to 19 % and `push_back` into `IdTableStatic` 39 % slower with split columns: look at the assembly of the row copy and of the comparators.
- The comparison of mixed `Id`s is 5 to 6 times slower with the split `Id`: check whether the branch on the datatype is the reason and whether a branch-free comparison is possible.
- Binary export: 16 bytes per entry including padding with the split layout. Decide whether the format for the split layout should write only the 9 used bytes.
- `ExternalSorterBenchmark` with 400 MB: find out why the push in B takes 4.5 times as long and its merge is faster than in A.
- More repetitions or bigger inputs for the benchmarks with more than 10 % noise.

## 9. Reproduce

```bash
cd ~/dev-builds/qlever/bench-builds
./run_bench2.sh $PWD/results-layout-2026-11-20 15 IdPrimitivesBenchmark IdCompareHashBenchmark IdTableRowAppendBenchmark IdTableInsertAtEndBenchmark IdTableResizeCloneBenchmark ResultLimitOffsetBenchmark DistinctBenchmark OrderBySortBenchmark UndefJoinBenchmark GroupByLayoutBenchmark FilterLayoutBenchmark CompressedColumnBlocksBenchmark ExternalSorterBenchmark IdTableSerializationBenchmark BinaryExportBenchmark LocatedTriplesMergeBenchmark
python3 analyze.py results-layout-2026-11-20 --md
python3 sizes.py results-layout-2026-11-20
```

The build directories are `E-benchbranch-legacy` (A), `F-benchbranch-split` (B), `C-integration-legacy` (C) and `D-integration-split` (D), built from the worktrees `create_64bit_id_layout_benchmarks` (A, B) and `integration_d1` (C, D). The tables of the analysis and the sizes are copied to `benchmarks/micro/runs/micro_layout_2026-11-20/`, the 960 JSON files stay in `bench-builds/results-layout-2026-11-20/`.
