# Protocol: IdTable micro benchmarks, master against all of D1 (2026-11-19)

Branch `integration_d1_2026-11-19` (master `8fbe1b19` plus all seven D1 PRs, local), master `8fbe1b19`, each with and without `USE_SPLIT_LAYOUT`.

I wanted to know what the split columns of D1 cost or gain before the last PR (D1f, the switch) goes in. For this I merged all D1 PRs into one local integration branch and ran the existing micro benchmarks that work on an `IdTable` on master and on this branch, each with and without the flag.

Short result:

- Without the flag the integration branch is as fast as master (1.00 in all benchmarks).
- With the flag the split columns make the expressions faster (0.83 against the split `Id` in `std::vector<Id>` columns, the classification of datatypes even 0.33 to 0.46).
- They make the merge join 40 % and the hash join 10 % slower, and the sort of an `IdTable` 17 % (one thread) to 35 % (ten threads).
- The split `Id` alone (B against A) already makes the merge join 84 % and the sort 44 % slower. That is outside D1, but it matters for the decision about the default.

## 1. Question

1. Does D1 cost anything without the flag?
2. With the flag, what do the split columns change in the joins, the sort, the expressions and the row comparison, compared with the split `Id` in `std::vector<Id>` columns?

## 2. Setup

- Apple M5 (10 cores), 16 GB RAM, macOS, Apple clang 21.0.0, Release
  (`-O3 -DNDEBUG`), C++20, libc++, ccache. Load average below 2 before every
  round.
- master: `8fbe1b19` (ad-freiburg/qlever).
- Integration: local branch `integration_d1_2026-11-19` (not pushed), worktree
  `worktrees/integration_d1`. It is master `8fbe1b19` plus the origin state of
  all seven D1 branches, merged in this order without conflicts:

| PR | Branch | Commit |
|---|---|---|
| D1a #3945 | create_64bit_id_idtable_column_traits | 495bd371 |
| D1b #3944 | create_64bit_id_split_idref | fb3ed444 |
| D1c #3943 | create_64bit_id_split_column_serialization | e3d3f02f |
| D1d-1 #3962 | create_64bit_id_split_column_expressions | b9732283 |
| D1d-2 #3942 | create_64bit_id_split_column_call_sites | 35019d39 |
| D1e #3946 | create_64bit_id_split_column_tests | f4d3525c |
| D1f #3947 | create_64bit_id_split_columns_switch | 79713a87 |

  I checked that the diff of every branch is contained in the result. The only
  line that differs is the comment above the column types in `IdTable.h` from
  D1a, which D1f replaces on purpose.

- Four configurations, each with its own build directory in
  `dev-builds/qlever/bench-builds/`:

| Name | Source | `USE_SPLIT_LAYOUT` | What it is |
|---|---|---|---|
| A | master | OFF | today's QLever |
| B | master | ON | split `Id` (`SplitLayoutId`), columns still `std::vector<Id>` |
| C | integration | OFF | all of D1 without the flag |
| D | integration | ON | split `Id` and split columns (two arrays per column) |

  The ratios I look at: C/A shows if D1 costs anything without the flag. D/A is
  the whole effect of the split layout with the columns. D/B is the effect of
  the split columns alone, because B already has the split `Id`.

## 3. Benchmarks

The micro benchmarks in `benchmark/` that use an `IdTable` or the column types:

- `JoinAlgorithmBenchmark`: sort, merge/galloping join and hash join of two
  `IdTable`s with 20 columns, five benchmark classes with growing sizes and
  ratios.
- `BlockIndirectSortBenchmark`: parallel and single threaded sort, among
  others of `IdTable<3>` and `IdTable<0>` with 7 columns.
- `SparqlExpressionBenchmark`: arithmetic and the numeric classification over
  columns of 100k rows, 50 repetitions per measurement.
- `TieVsArrayBenchmark`: comparison of a row of an `IdTable` with a triple.
- `IdColumnBenchmark`: `IdColumnVector` alone (push_back, range constructor,
  iteration, sort).

`GroupByHashMapBenchmark` also uses an `IdTable`, but it already aborts on
master: the test `QueryExecutionContext` only allows 20 MB and the benchmark
wants 80 MB (`AllocationExceedsLimitException`). It has no configuration option
for this, so I left it out.

## 4. Method

- `bench-builds/run_bench.sh` runs all benchmarks in rounds. In every
  round the order of the configurations rotates (A B C D, then B C D A, and so
  on). Before every round it waits until the load average is below 2. All
  rounds started with a load between 1.3 and 2.0.
- 15 rounds for `TieVsArray`, `IdColumn`, `SparqlExpression` and
  `BlockIndirectSort`.
- `JoinAlgorithmBenchmark` takes 18.5 minutes per run with the default sizes
  (up to 10M rows), so 4 configurations times several rounds would take many
  hours. I ran it with `-s max-bigger-table-rows:1000000,random-seed:42` (91 s
  per run) and 7 rounds. The fixed seed is important, without it every run
  creates other tables.
- `bench-builds/analyze.py` takes the median over the rounds for every single
  measurement and computes the ratios. For the overview I use the geometric
  mean of the ratios. For the join I add up the medians per operation and only
  count measurements above 1 ms, below that the times are too noisy.
- Noise: the median of IQR/median per measurement is about 1 % for
  `BlockIndirectSort`, 2 to 3 % for the join, the expressions and
  `IdColumn`, and 10 % for `TieVsArray` without the flag (2 % with it). So
  differences below 5 % (10 % for `TieVsArray`) are not meaningful.
- Raw data: `bench-builds/results-2026-11-19/` (268 JSON files), full table in
  `bench-builds/analysis.txt`, copied to
  `benchmarks/micro/runs/micro_idtable_2026-11-19/`.

## 5. Results

### 5.1 Overview (geometric mean of the ratios)

| Benchmark | Measurements | B/A | C/A | D/A | D/B |
|---|---|---|---|---|---|
| JoinAlgorithmBenchmark | 858 | 1.46 | 1.00 | 1.76 | 1.21 |
| BlockIndirectSortBenchmark | 17 | 1.10 | 1.00 | 1.22 | 1.11 |
| SparqlExpressionBenchmark | 104 | 1.07 | 1.00 | 0.89 | 0.83 |
| TieVsArrayBenchmark | 2 (with flag) | 1.15 | 0.93 | 1.55 | 1.10 |
| IdColumnBenchmark | 4 | 0.81 | 1.00 | 0.80 | 0.99 |

C/A is 1.00 everywhere (the 0.93 of `TieVsArray` is inside its noise). D1
without the flag costs nothing.

### 5.2 JoinAlgorithmBenchmark by operation

Sum of the medians over all measurements above 1 ms, all five classes together:

| Operation | Measurements | Sum A [s] | B/A | C/A | D/A | D/B |
|---|---|---|---|---|---|---|
| Sort | 171 | 27.35 | 1.44 | 0.98 | 1.27 | 0.88 |
| Merge/galloping join | 192 | 2.98 | 1.84 | 1.00 | 2.59 | 1.40 |
| Hash join | 228 | 7.06 | 1.26 | 1.00 | 1.38 | 1.10 |

The five classes on their own give the same picture (merge join D/B between
1.31 and 1.49, hash join between 1.06 and 1.25, sort between 0.83 and 0.96).

Already the split `Id` alone (B) makes the join slower, most of all the merge
join (1.84). The split columns add another 40 % for the merge join and 10 % for
the hash join. The sort before the merge join gets faster with the split
columns (0.88), but stays slower than master.

### 5.3 BlockIndirectSortBenchmark

The sorts of `uint64_t`, 64 byte structs and strings do not use an `Id` and are
at 1.00 in all configurations. The sorts of an `IdTable`:

| Measurement | A [ms] | B/A | D/A | D/B |
|---|---|---|---|---|
| `IdTable<3>`, 20M rows, 10 threads | 354.5 | 1.30 | 1.75 | 1.35 |
| `IdTable<3>`, 20M rows, 1 thread | 1866.7 | 1.14 | 1.33 | 1.17 |
| `IdTable<0>`, 7 columns, 10M rows, 10 threads | 381.1 | 1.26 | 1.62 | 1.29 |
| `IdTable<0>`, 7 columns, 10M rows, 1 thread | 1381.2 | 1.17 | 1.38 | 1.18 |

The cancellable variants are the same within 2 %. With 10 threads the split
columns cost more than with one thread (1.35 against 1.17), so I think the
sort is limited by memory bandwidth there.

### 5.4 SparqlExpressionBenchmark

The split columns make the expressions faster (D/B 0.83 on average).

- The classification alone (only the datatypes are read) takes 0.33 to 0.46 of
  the time in D compared to B for homogeneous and two-type columns. This fits
  the assembly from D1d-1, where only the datatype bytes are loaded. With three
  or more datatypes it is 0.86 to 0.98.
- The fast paths for multiplication and addition (`BinaryExpression`,
  `NaryExpression`) take 0.54 to 0.88 of the time of B for homogeneous
  columns.
- The generic paths (`Generic add`, generic fallback) stay at about 1.00.
- Some numeric fallbacks with shuffled mixed input are slower (D/B up to 1.15
  for 35 % int, 35 % double, 30 % undef), but there D/A is still at or below
  1.0, because B is faster than A there.

### 5.5 TieVsArrayBenchmark and IdColumnBenchmark

- `TieVsArray`: with the flag only the `std::array` variant exists (`std::tie`
  cannot bind to the proxies). It costs 1.46 (`<`) and 1.36 (`==`) with the
  split `Id` alone and another 9 to 11 % with the split columns.
- `IdColumn` measures `IdColumnVector` directly, so it is the same type in B and
  D, and D/B is 1.00 as expected. B/A is the difference between the legacy and
  the split `Id` inside the split vector (iteration 0.43, range constructor
  0.94, sort 1.08). I have not looked into why the iteration is so much
  faster with the split `Id`.

## 6. Interpretation

- D1 is free without the flag. This is the most important result for merging
  D1a to D1f, because the flag is off by default.
- With the flag there are two effects. The split `Id` itself (B against A)
  already makes join and sort slower. This is not part of D1 and was already
  on master. The split columns (D against B) help everywhere a column is read
  as a whole (expressions, classification), and cost where whole rows are
  moved or compared (merge join, sort of an `IdTable`, row comparison). With
  two arrays per column a row touches twice as many memory areas.
- I have not yet looked at the assembly of the merge join and the sort with
  split columns, so I do not know yet if the 40 % and 30 % come from the memory
  layout or from code that could be better (for example the proxies in the
  comparator or in the copy of the rows into the result).

## 7. Limits

- One machine (Apple M5, macOS, Apple clang 21).
- `JoinAlgorithmBenchmark` only up to 1 million rows (the default sizes go up to 10 million and take 18.5 minutes per run).
- No numbers for `GROUP BY`, because `GroupByHashMapBenchmark` aborts already on master.
- I have not looked at the assembly of the merge join and the sort, so I do not know yet whether their cost comes from the layout or from the code.

## 8. Open points

Also in `plan/TODO_id_refactor_performance.md`.

- Merge/galloping join with split columns: D/B 1.40. Look at the assembly of
  the row copy into the result and of the comparison, then decide if this is
  inherent in the layout.
- Sort of an `IdTable` with split columns (`blockIndirectSort`): D/B 1.17 with
  one thread, 1.35 with ten threads.
- The split `Id` alone already makes the joins slower (B/A 1.84 for the merge
  join). This is outside D1, but it matters for the decision about the final
  switch.
- `GroupByHashMapBenchmark` aborts on master because of the 20 MB limit of the
  test context. It is a bug of the benchmark, not of D1, but without it I have
  no numbers for GROUP BY.
- Run the join once with the default sizes (up to 10M rows) for D against B,
  to see if the ratios hold for bigger tables.

## 9. Reproduce

```bash
cd ~/dev-builds/qlever/bench-builds
./build_all.sh
./run_all.sh
python3 analyze.py results-2026-11-19 --md
python3 join_summary.py
```

`build_all.sh` configures and builds the four directories one after another
(`-j6`, only the benchmark targets, about 6 minutes each with ccache).
