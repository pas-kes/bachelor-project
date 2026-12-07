# Evaluation: the split layout of the `Id` in QLever (status of 2026-11-26)

This document sums up what my measurements say about the split layout: what it costs in memory and time, what the split columns of D1 change, where the time goes, and what can be won back. It is the base for my final blog post. Every number comes from one of the protocols in `protocols/` and from the raw data in `benchmarks/`. The figures are made by `archive/evaluation-2026-11/figures/make_figures.py` from the CSV files in `archive/evaluation-2026-11/figures/data/`, which `archive/evaluation-2026-11/figures/collect_data.py` takes from the raw data. Section 10 lists the source of every part.

Short result:

- The code for the split layout costs nothing as long as the flag is off. With D1 merged and `USE_SPLIT_LAYOUT` off, QLever is as fast as master in all micro benchmarks (0.99 to 1.03) and all end-to-end runs (0.99 to 1.00), and needs the same memory.
- With the flag on and split columns, a column entry of an `IdTable` needs 9 instead of 8 bytes. The server needs 9 to 34 % more memory than today, the split `Id` in plain `std::vector<Id>` columns needs 42 to 85 % more. On the part of DBLP one query only runs with split columns, with 16 bytes per entry it runs out of memory.
- The queries are slower: 17 to 21 % more server time with split columns, 11 to 15 % with the split `Id` alone (geometric mean over the queries of three data sets). Queries that are dominated by strings do not change, joins on several columns, `DISTINCT`, `GROUP BY` and `ORDER BY` are up to 46 % slower.
- Almost half of the extra time (44 % on DBLP) comes from one place in my code, the element-wise copy in `IdTable::clone`. It is not a property of the layout and can be fixed with two `memcpy` per column.
- The index build takes 20 to 23 % longer and needs 25 % more peak memory with the split `Id`, with and without split columns. The cost is in the phases that sort `Id`s and in buffers outside of `IdTable`, which D1 does not touch.
- On the full DBLP (609 million triples, D1f against its master) the pattern stays the same: index build 18 % slower, index 1 % bigger, 48 queries 12 % slower in total. The peak memory of the index build grows only by 5 %, because the parser buffers that dominate on the part do not grow with the data. E2 (9 instead of 16 bytes per single `Id` on disk) changes nothing measurable except a smaller patterns file (section 6.2).

## 1. The question

QLever stores every value of the index and of a query result as an `Id`. Today an `Id` is one 64-bit word: 4 bits for the datatype and 60 bits for the value (`FoldedValueId`). That is compact and fast, but integers only have 60 bits, doubles lose the last 4 bits of their mantissa, and every index (vocabulary, blank nodes, local vocabulary) is limited to 2^60. The goal of my project is an `Id` with a full 64-bit payload and the datatype in its own byte (`SplitLayoutId`), selected at build time with the CMake option `USE_SPLIT_LAYOUT`. The background is in `REPORT_64bit_id.md`.

As a single value the new `Id` needs 16 bytes (9 used, 7 padding). In the columns of an `IdTable` the payloads and the datatypes can be stored in two separate arrays, then an entry needs 9 bytes. Figure 1 shows the three forms.

![The three ways an Id is stored](figures/fig01_id_layouts.svg)

Figure 1: the legacy `Id`, the split `Id` as a value, and the split columns of D1.

I wanted to answer four questions:

1. Does the code for the split layout cost anything when the flag is off? This decides whether the PRs can be merged at all, because the flag is off by default.
2. What does the split `Id` alone cost (16 bytes per entry in `std::vector<Id>` columns)?
3. What do the split columns change, and what is the cost of the whole split layout compared with today?
4. Where exactly does the time go, and what can be won back?

## 2. What I built

From 23.09. to 21.11.2026 I opened 36 pull requests in `ad-freiburg/qlever`. 26 are merged, 5 are open (four of them are the rest of D1), and 5 were closed and replaced by better cut versions. The phases A to F come from `plan/PLAN_split_layout_id.md`: A prepares the generic code for proxy references, B builds the new `Id`, C removes the assumptions of 8 bytes and 60 bits from the existing code, D integrates everything behind the flag and adds the split columns (D1).

![Timeline of the pull requests](figures/fig02_pr_timeline.svg)

Figure 2: all pull requests from opening to merge.

The measurements below use the state of D1 from 2026-11-19, merged into one local integration branch. Of its seven PRs six are merged by now, only the switch D1f is still open. Their reviews may have changed details, so the numbers describe D1 as it was on 2026-11-19.

## 3. Setup and method

### 3.1 Four builds

| Name | Source | `USE_SPLIT_LAYOUT` | `Id` | Column of an `IdTable` | Bytes per entry |
|---|---|---|---|---|---|
| A | master `8fbe1b19` | off | legacy, 8 bytes | `std::vector<Id>` | 8 |
| B | master `8fbe1b19` | on | split, 16 bytes | `std::vector<Id>` | 16 |
| C | master plus D1a to D1f | off | legacy, 8 bytes | `std::vector<Id>` | 8 |
| D | master plus D1a to D1f | on | split, 16 bytes | `IdColumnVector`, two arrays | 9 |

The ratios answer the questions of section 1: C/A is the cost of D1 with the flag off, B/A the cost of the split `Id`, D/B the effect of the split columns alone, and D/A the whole split layout against today. A ratio below 1 means faster or smaller than the reference.

### 3.2 Machine and rules

- Apple M5 (10 cores), 16 GB RAM, macOS, Apple clang 21, Release (`-O3 -DNDEBUG`), C++20, libc++.
- Only ratios from the same session count, never absolute times between sessions.
- The order of the builds rotates from round to round, so that drift of the machine hits all builds alike.
- A round starts only when the load average is below 2 (except the run of section 6.2, where it was about 3).

### 3.3 Benchmarks

| Kind | What | Repetitions | Protocol |
|---|---|---|---|
| Micro, `IdTable` | the existing benchmarks of joins, sort, expressions, row comparison | 15 rounds (join 7) | `benchmarks/micro/PROTOCOL_idtable_benchmarks_2026-11-19.md` |
| Micro, layout | 16 new benchmarks for every place where the layouts behave differently | 15 rounds | `benchmarks/micro/PROTOCOL_layout_benchmarks_2026-11-20.md` |
| End to end | index build, server start, queries on three data sets | 5 to 10 rounds | `benchmarks/end-to-end/PROTOCOL_end_to_end_benchmarks_2026-11-20.md` |
| Profile | time per operation from QLever's runtime information, `sample` | 5 runs per query | `benchmarks/end-to-end/ANALYSIS_query_paths_split_layout_2026-11-20.md` |

The three data sets of the end-to-end runs:

| Data set | Triples | Index (A) | Queries | Time of a query in A |
|---|---|---|---|---|
| scientists (QLever's e2e test) | 0.37 million | 9 MiB | 55 frozen queries | 0.4 to 11 ms |
| Olympics | 1.78 million | 37 MiB | 28 own queries | 0.6 to 175 ms |
| DBLP, first 100 million lines of `dblp.ttl` | 116 million | 2.0 GB | 50 own queries | 3 ms to 5.4 s |
| full DBLP, only for section 6.2 | 609 million | 10.2 GB | the same 50 queries (48 run) | below 10 ms to 18 s |

The own queries cover the operations where the layouts differ: joins on one and several columns, `GROUP BY`, `DISTINCT`, `ORDER BY` with `LIMIT` and `OFFSET`, `FILTER`, `OPTIONAL`, `MINUS`, `EXISTS`, `UNION`, `VALUES`, property paths, string functions and exports.

One pitfall cost me a day: QLever keeps small results in its cache even with `--cache-max-size 0B`, because they count as 0 bytes. All runners now clear the cache before every query (`cmd=clear-cache`), and all numbers below are from runs with this fix.

## 4. Results

### 4.1 With the flag off nothing changes

| Benchmark | C/A |
|---|---|
| 16 layout micro benchmarks, geometric mean per benchmark | 0.99 to 1.03 |
| existing `IdTable` micro benchmarks | 0.98 to 1.00 (`TieVsArray` 0.93, inside its noise of 10 %) |
| server time, scientists / Olympics / DBLP | 0.993 / 1.004 / 1.000 |
| server peak memory, all three data sets | 0.99 to 1.01 |
| index build time and size | 1.00 to 1.03 |

The biggest value, 1.03 for `IdPrimitivesBenchmark`, comes from two measurements of a few milliseconds and is inside the noise. So D1 can be merged without a cost for the default build.

### 4.2 Memory

![Memory of B and D relative to A](figures/fig03_memory.svg)

Figure 3: peak memory of the server and of the index build relative to A.

| What | A | B/A | D/A |
|---|---|---|---|
| entry of an `IdTable` column | 8 B | 2.00 | 1.13 |
| server peak, scientists | 106 MiB | 1.42 | 1.09 |
| server peak, Olympics | 124 MiB | 1.47 | 1.13 |
| server peak, DBLP part | 2963 MiB | 1.85 | 1.34 |
| index build peak, scientists | 143 MiB | 1.34 | 1.05 |
| index build peak, Olympics | 489 MiB | 1.32 | 1.08 |
| index build peak, DBLP part | 4215 MiB | 1.25 | 1.25 |
| index on disk, permutations (DBLP part) | 1551 MiB | 1.04 | 1.01 |

The split columns keep the memory of the server close to today, the 16-byte columns of B do not. The bigger the data, the bigger the difference: on DBLP the server needs 34 % more memory with split columns and 85 % more with 16-byte columns. With the same limit of 6 GB for queries, B fails the join on two columns of query 14 ("Tried to allocate 1.6 GB, but only 1.2 GB were available"), while A, C and D answer it.

The server of D needs more than the 12.5 % of the column entry because some data structures keep whole `Id`s with 16 bytes: hash maps and sets with `Id` keys, the results of expressions (`VectorWithMemoryLimit<Id>`), and the temporary vectors of `IdColumnVector::insertImpl` (section 5). For query 14 alone this is about 0.5 GB on top of the columns. On disk the split columns are almost free: the compressed permutations are 1 % bigger than today, because ZSTD compresses the datatype array very well.

### 4.3 Query time

![Server time relative to A on the three data sets](figures/fig04_query_time.svg)

Figure 4: geometric mean of the server time (`computeResult`) per query relative to A.

| Data set | Queries | B/A | C/A | D/A | D/B |
|---|---|---|---|---|---|
| scientists | 27 | 1.149 | 0.993 | 1.166 | 1.01 |
| Olympics | 23 | 1.109 | 1.004 | 1.184 | 1.07 |
| DBLP part | 47 (B: 46) | 1.126 | 1.000 | 1.210 | 1.07 |

Only queries with at least 1 ms of server time count, because the server reports whole milliseconds. The client time (including parsing, planning, export and HTTP) shows the same order with smaller ratios, for DBLP 1.107 (B) and 1.182 (D) over all 50 queries.

On all three data sets the split columns are slower than the 16-byte columns (D/B 1.01 to 1.07). They trade memory for time: D needs much less memory than B and a bit more time. Against today the whole split layout costs about a fifth of the server time on the bigger data sets.

![Server time per DBLP query](figures/fig06_dblp_queries.svg)

Figure 5: server time of every DBLP query relative to A, sorted by D/A.

The single queries spread from 0.87 to 1.46 in D:

- The worst queries are `ORDER BY` with `LIMIT` (15, 1.46), the count of coauthor pairs (05, 1.46), the export of 100 000 rows (22, 1.40), `DISTINCT` on three columns (42, 1.39), joins with `VALUES` (20, 48) and joins and `GROUP BY` on several columns (04, 26, 33, about 1.34).
- Queries that are dominated by strings do not change: `GROUP_CONCAT` of author names (34, 1.03), `CONTAINS` on titles (09, 1.00), `STRLEN` of all titles (28, 1.00).
- Two queries are faster in a split build: `38 filter-year-in-list` (0.87 in D, 0.92 in B), and `30 strstarts-venue-group` takes 0.35 of the time in B only. I have not found out why (the query plans are not compared yet).

### 4.4 What the split columns change in detail

The 16 layout micro benchmarks measure the places in the code where the layouts behave differently. Figure 6 shows D against B, so the split `Id` is the same and only the storage of the columns differs.

![Micro benchmarks, D relative to B](figures/fig05_micro_split_columns.svg)

Figure 6: geometric mean per micro benchmark, D relative to B.

The picture is clear:

- Faster with split columns: everything that copies whole columns as bytes. Writing a cached result is 0.43 of B, the `Filter` on a sorted column 0.67, `insertAtEnd` of a whole table 0.64, the compression of permutation blocks 0.84, the merge of the external sorter 0.52. Reading only the datatype array is cheap: the classification of expressions takes 0.33 to 0.46 of the time of B (`SparqlExpressionBenchmark`).
- Slower with split columns: everything that compares or moves single rows over several columns. `Sort` on two columns 1.19, the merge of updates (`mergeTriples`) 1.41, joins on two columns with `UNDEF` 1.74, the merge join 1.40. A row touches twice as many memory areas, and every entry goes through a proxy.
- The outlier is `IdTable::clone` with 2.36 (4.75 against A). Every benchmark that contains a clone (`ResultLimitOffset`, `IdTableResizeClone`) shows it. Section 5 explains it.

The split `Id` itself (B against A) is slower almost everywhere, mostly because it is twice as big: loops over vectors of `Id`s take twice as long. The comparison of `Id`s with mixed datatypes is 5 to 6 times slower than one comparison of a `uint64_t`, in a real `std::sort` this shrinks to 15 %.

## 5. Where the time goes

To find the places to change I took the time of every operation from QLever's runtime information for all 50 DBLP queries on A, B and D (5 runs each, cache cleared, median), and sampled the server with the macOS profiler for four queries.

![Extra time per operation](figures/fig07_operations.svg)

Figure 7: time of D minus time of A per operation, summed over the 50 DBLP queries.

| Operation | A [ms] | D [ms] | D/A | Share of the difference |
|---|---|---|---|---|
| StripColumns | 544 | 1403 | 2.58 | 44 % |
| Sort | 1053 | 1474 | 1.40 | 23 % |
| Join | 1191 | 1544 | 1.30 | 16 % |
| MultiColumnJoin | 224 | 295 | 1.32 | 12 % |
| Filter | 2582 | 2546 | 0.99 | 10 % |
| TransitivePath | 241 | 380 | 1.58 | 6 % |
| GroupBy | 10802 | 10332 | 0.96 | minus 19 % |

The sums of A and D are over the 49 queries that run in all builds, the share is over all 50 queries (total difference 2420 ms). The sums are dominated by a few long string queries, which is why the ratio of the whole sum (1.09) is smaller than the geometric mean over the queries (1.21).

What the operations do with the `Id`s:

1. `StripColumns` removes the columns that are not needed any more and copies the rest with `IdTable::clone`. For split columns `clone` calls `IdColumnVector::insert`, which converts every entry into an `Id`, pushes payload and datatype into two temporary vectors without `reserve`, and then inserts them. So every entry is copied twice, element by element, instead of one `memcpy` per array. The same `clone` is used by `Sort`, `OrderBy`, `Bind`, `Union`, `ExistsJoin` and others via `Result::cloneIdTable`. The temporary vectors use the default allocator, so the memory limit of the query does not see them.
2. `Sort` compares every sort column twice (first `!=`, then `<`), and with split columns every comparison reads two arrays. Swapping two rows swaps two arrays per column through proxies.
3. `Join` and `MultiColumnJoin` write every entry of the result through a proxy and check it for `UNDEF` with the full comparison (`isUndefined()` is `== makeUndefined()`), although the datatype alone would be enough.
4. `Filter` with a comparison of two variables stores its result as a vector of 16-byte `Id`s and copies the passing rows entry by entry.

`GroupBy`, `IndexScan` (with the decompression of two ZSTD frames per column) and the expressions on single columns are not a problem, they are even faster in D.

## 6. The index build

### 6.1 Phases

![Index build of the DBLP part](figures/fig08_index_build.svg)

Figure 8: time and peak memory per phase of the index build of the DBLP part.

| Phase | A [s] | B/A | D/A |
|---|---|---|---|
| Parsing | 18.62 | 1.05 | 1.04 |
| Vocabulary merge | 2.31 | 1.05 | 1.03 |
| Local to global IDs | 2.89 | 1.48 | 1.37 |
| SPO + SOP | 5.04 | 1.39 | 1.42 |
| OSP + OPS | 5.11 | 1.51 | 1.37 |
| PSO + POS (with the internal ones) | 6.27 | 1.34 | 1.31 |
| Total | 40.34 | 1.23 | 1.20 |

The time goes to the phases that convert, sort and write `Id`s. Parsing and the vocabulary merge hardly change. D builds the index as slowly as B, because the index builder sorts rows of `Id`s (`std::array<Id, N>`) and not columns of an `IdTable`.

The peak memory of the index build (5.26 against 4.25 GB physical footprint) is in the parsing in D and in the conversion to global IDs in A. Each of the 10 parser threads collects its batch of triples in a `std::vector<std::array<Id, 4>>`, which needs 64 instead of 32 bytes per triple, about 1.4 GB more in total. The ID maps of the vocabulary merger (`IdMapEntry`) grow from 16 to 24 bytes. The external sorter is not the problem: it computes its block size from its memory limit in bytes, so it needs the same memory in all builds.

### 6.2 Comparison with the evaluation on Wikidata

Hannah evaluated the split `Id` (B against A, at the head of #3862) on the complete Wikidata with 17.8 billion triples on a machine with 16 cores and 256 GB. I repeated the same table in small on the DBLP part (three builds per configuration, three query runs on a freshly started server):

| Metric | Wikidata B/A (Hannah) | DBLP part B/A | DBLP part D/A | full DBLP D/A |
|---|---|---|---|---|
| index build, total | 1.89 | 1.23 | 1.20 | 1.18 |
| parsing | 1.21 | 1.05 | 1.04 | 1.01 |
| vocabulary merge | 1.14 | 1.05 | 1.03 | 1.07 |
| local to global IDs | 1.96 | 1.48 | 1.37 | 1.40 |
| permutations | 2.06 to 2.44 | 1.33 to 1.51 | 1.29 to 1.42 | 1.25 to 1.41 |
| peak memory of `qlever-index` | 1.35 | 1.25 | 1.25 | 1.05 |
| index size | 1.035 | 1.03 | 1.01 | 1.01 |
| peak memory of `qlever-server` | 1.83 | 1.70 | 1.29 | 1.07 |
| query total (her 10, my 49 or 48 queries) | 1.36 | 1.02 | 1.08 | 1.12 |

The memory ratios of the server are a bit lower than in section 4.2, because this run executes every query only once. The pattern of the index build is the same as on Wikidata, only weaker. On the small index parsing is almost half of the build, while on Wikidata the permutations dominate (and probably run out of the CPU caches much more often). The memory of the server shows the effect of the split columns most clearly. The query totals of my run are not meaningful: three long string queries make up 60 % of the total, and one run per query without warm-up varies by up to 35 %. The geometric mean of section 4.3 is the better measure.

The last column is from the full DBLP (609 million triples, D1f against its master `ba7b74cc`, `benchmarks/end-to-end/PROTOCOL_full_dblp_benchmark_2026-11-24.md`). The pattern of the build stays the same, but the peak memory of the index build grows only by 5 %, because on the full DBLP the peak is in the permutations, where the external sorter limits its memory in bytes, and no longer in the parser buffers. The peak memory of the server is capped there by the memory limit of query 14, which fails in both builds. E2 on top of D1f changes nothing measurable in time and memory (index 6 MB smaller, all other ratios between 0.99 and 1.02), only the patterns file shrinks from 1.93 to 1.12 times the size in A.

All builds return the same number of rows for all queries on all data sets. On Wikidata the split index has 262 more triples, `xsd:double` values that differ only in the 4 bits the legacy `Id` drops. The DBLP part has no doubles, so the triple counts are equal there.

## 7. What it means

- The split layout works and is correct in all tests and benchmarks, and it costs nothing as long as the flag is off. The PRs can be merged without a risk for the default build.
- With the flag on, the split columns are the right storage: they keep the memory close to today (the column entry 12.5 %, the server 9 to 34 %) and avoid the failure of B on bigger intermediate results. The price is time: about 7 % more than the 16-byte columns and about 20 % more than today on the bigger data sets.
- A large part of that time is not the layout but my code. The element-wise `clone` alone explains 44 % of the extra time on DBLP. The double comparison in the sort comparator and the full comparison for `UNDEF` cost both layouts something, but the split layout more.
- What remains after these fixes is the real cost of the layout: rows that touch two arrays per column, comparisons of two fields, and `Id`s of 16 bytes outside of `IdTable` columns (hash maps, expression results, the index builder).
- For the decision about the default (F1 of the plan), the current numbers are an upper bound of the cost. They should be measured again after the fixes of section 8.

## 8. What can be won back

From `benchmarks/end-to-end/ANALYSIS_query_paths_split_layout_2026-11-20.md`, ordered by the expected gain:

| Step | Place | Change | Expected effect |
|---|---|---|---|
| 1 | `IdColumnVector::insertImpl` and the range constructor | copy `rawPayloads()` and `rawDatatypes()` with one `memcpy` each, no temporary vectors | `clone` close to A, my estimate 30 to 50 % of the extra query time, and 0.5 GB less memory in query 14 |
| 2 | comparator of `IdTableUtils::sort`, `AddCombinedRowToIdTable::flush` | one `compareThreeWay` per column, `UNDEF` check on the datatype only | `Sort` and joins faster in both layouts |
| 3 | `IdBase::compareThreeWay` | branch-free comparison of datatype and payload as one 128-bit value | mixed comparisons, `DISTINCT`, sort |
| 4 | `Filter`, `Sort` | filter of two columns with a bit vector and column-wise copy, sort by a permutation | only after measuring 1 to 3 |
| 5 | index builder | parser batches column-wise (9 bytes per entry), smaller `IdMapEntry` | up to 1.4 GB less peak memory in the index build of the DBLP part |

Steps 1 and 2 are small and local. After every step I measure the micro benchmark of the place and then the DBLP run again (`run_ab_index_once.py --reuse-index`).

## 9. Limits

- All measurements are from one machine (Apple M5, macOS, Apple clang). Linux with GCC can inline differently, which changed results by up to 20 % in `benchmarks/micro/PROTOCOL_tie_vs_array_2026-10-08.md`.
- The biggest data set is the full DBLP with 609 million triples, but only for the index build and the totals of section 6.2. The detailed query measurements are from the part of DBLP with 116 million triples. Wikidata is 30 times bigger than the full DBLP, and the effects of the layout grow with the data (section 6.2).
- No data set has updates, so `LocatedTriples` and the merge of updates are only covered by a micro benchmark.
- The server reports whole milliseconds, so queries below about 5 ms have a coarse ratio.
- The times per operation are not exact when results are passed on lazily, and the profiler samples are not normalized to the number of queries. I use them to find the hot code, not for exact ratios.
- The expected effects in section 8 are estimates, not measurements.

## 10. Sources

| Part | Protocol | Raw data in `benchmarks/` |
|---|---|---|
| 3, 4.1, 4.4 micro benchmarks | `benchmarks/micro/PROTOCOL_idtable_benchmarks_2026-11-19.md`, `benchmarks/micro/PROTOCOL_layout_benchmarks_2026-11-20.md` | `micro_idtable_2026-11-19/`, `micro_layout_2026-11-20/` |
| 4.2, 4.3 end to end | `benchmarks/end-to-end/PROTOCOL_end_to_end_benchmarks_2026-11-20.md`, sections 2 and 3 | `ab_layout_nocache_2026-11-20/`, `ab_layout_olympics_nocache_2026-11-20/`, `ab_layout_dblp_extended_2026-11-20/` |
| 4.2 memory of query 14, 6.1 memory per phase | `benchmarks/end-to-end/PROTOCOL_end_to_end_benchmarks_2026-11-20.md`, section 5 | `memtrace_dblp_2026-11-20/` |
| 5 time per operation | `benchmarks/end-to-end/ANALYSIS_query_paths_split_layout_2026-11-20.md` | `profile_ops_dblp_2026-11-20/` |
| 6 index build, Wikidata comparison | `benchmarks/end-to-end/PROTOCOL_end_to_end_benchmarks_2026-11-20.md`, section 4 | `eval_dblp_2026-11-20/` |
| 6.2 full DBLP, E2 | `benchmarks/end-to-end/PROTOCOL_full_dblp_benchmark_2026-11-24.md` | `eval_dblp_full_d1f_2026-11-24/`, `eval_dblp_full_e2_2026-11-24/`, `eval_dblp_full_probe_2026-11-24/` |
| 2 pull requests | `plan/PLAN_split_layout_id.md` | `archive/evaluation-2026-11/figures/data/prs.csv` |

To draw the figures again:

```bash
cd figures
python3 collect_data.py
python3 make_figures.py
```
