# Protocol: end-to-end benchmarks of the legacy and the split layout (2026-11-20)

Builds A to D of `PROTOCOL_layout_benchmarks_2026-11-20.md` (master and the D1 integration branch, each with and without `USE_SPLIT_LAYOUT`), perf suite `benchmarks/`.

The micro benchmarks show what the split layout changes in single operations. Here I wanted to see what arrives in real queries: index build, server start, memory and query time on three data sets of growing size, and in the end a repetition of the evaluation that Hannah made on Wikidata for the split layout PR.

Short result:

- C (D1 without the flag) is the same as A on all data sets, in time (0.99 to 1.00) and memory.
- D needs 9 to 34 % more server memory than A, B 42 to 85 %. On the part of DBLP B runs out of memory in one query that A, C and D answer.
- D needs 17 to 21 % more server time than A, B 11 to 15 % (geometric mean of `computeResult`). The worst queries are joins on several columns, `DISTINCT`, `GROUP BY`, `ORDER BY` and exports, with up to 46 %. String queries do not change.
- The index build takes 20 to 23 % longer with the split `Id`, with and without split columns. The time goes to the phases that sort `Id`s, the peak memory to the parser batches.
- QLever caches small results even with `--cache-max-size 0B`. All runners now clear the cache before every query.

## 1. Question

1. Do the effects of the micro benchmarks show up in whole queries, and how big are they?
2. How do memory and time change with the size of the data?
3. Does D1 without the flag cost anything end to end?
4. How do my numbers compare with Hannah's evaluation of the split `Id` on Wikidata, and where do the peak memory and the time of the index build come from?

## 2. Setup

The four builds:

| Name | Source | `USE_SPLIT_LAYOUT` | Bytes per entry of an `IdTable` |
|---|---|---|---|
| A | master `8fbe1b19` with the benchmark branch | off | 8 |
| B | master `8fbe1b19` with the benchmark branch | on | 16 |
| C | integration branch (master, D1a to D1f, benchmarks, `875510c5`) | off | 8 |
| D | integration branch | on | 9 |

The binaries `qlever-index` and `qlever-server` are from the build directories `E-benchbranch-legacy` (A), `F-benchbranch-split` (B), `C-integration-legacy` (C) and `D-integration-split` (D) in `dev-builds/qlever/bench-builds/`. Machine: Apple M5, 10 cores, 16 GB, macOS, Apple clang 21, Release.

The data sets:

| Data set | Source | Triples | Queries | Runner | Rounds |
|---|---|---|---|---|---|
| scientists | QLever's e2e test (`dataset/scientists.nt`) | 0.37 million | 55 frozen (`queries_no_text.json`) | `run_ab_benchmark.py` | 10 rounds, 5 repetitions, 2 warm-ups |
| Olympics | `olympics.nt` of wallscope/olympics-rdf (the file of the Qleverfile) | 1.78 million | 28 own (`queries_olympics.json`) | `run_ab_benchmark.py` | 10 rounds, 5 repetitions, 2 warm-ups |
| DBLP part | first 100 million lines of `dblp.ttl.gz` (version of 19.11.2026), cut at the end of a statement | 116 million (1.86 million publications) | 50 own (`queries_dblp_extended.json`) | `run_ab_index_once.py` | 5 rounds, 3 repetitions, 1 warm-up |

- `run_ab_benchmark.py` builds a fresh index in every round and runs all queries on a fresh server. The order of the builds alternates from round to round.
- For DBLP a fresh index per round takes too long (about 45 s per build and target). `run_ab_index_once.py` builds the index of every build once (and measures it once) and then runs the query rounds, each on a fresh server.
- The full DBLP knowledge graph (1.3 billion triples) needs about 20 GB of RAM for the index build, my laptop has 16 GB. The part contains publications with authors, venues, years, number of creators and signatures, but no person records.
- My own queries cover joins of several scans, joins on two columns, `GROUP BY` with `COUNT`, `AVG`, `MIN`, `MAX`, `SAMPLE` and `GROUP_CONCAT`, `HAVING`, `DISTINCT`, `ORDER BY` with `LIMIT` and `OFFSET`, `FILTER` with comparisons, arithmetic and string functions, `BIND`, `OPTIONAL`, `MINUS`, `EXISTS` and `NOT EXISTS`, `UNION`, `VALUES`, subqueries, a sequence and a transitive property path, and exports of 10 000 to 300 000 rows. Before a run I execute all queries once on A and D and check that they work and return the same number of rows.
- Settings: `e2e-build-settings.json`, `olympics-build-settings.json` and `dblp-build-settings.json` (`num-triples-per-batch` 5 million). `--memory 4GB` for Olympics and `--memory 6GB --index-memory 4G` for DBLP.

The cache. The server runs with `--cache-max-size 0B`, but QLever counts small results with 0 bytes and keeps them anyway (the server reports a cache size of 0 while it answers from the cache). `--cache-max-num-entries 0` does not help either. In my first runs, queries of 0.4 to 3 s answered in less than 1 ms. Since then `run_query` in `run_ab_benchmark.py` calls `cmd=clear-cache` before every query (the time for that is not measured). All numbers in this protocol are from runs with this fix. The first runs with cache hits are kept in `results/ab_layout_2026-11-20/`, `results/ab_layout_olympics_2026-11-20/` and `results/ab_layout_dblp_2026-11-20/`, but they are superseded.

The server reports `computeResult` in whole milliseconds. I use it for the ratios of the queries (geometric mean over the queries with at least 1 ms in A), because it does not contain parsing, planning, export and HTTP. The client time is given for comparison.

## 3. Results

### 3.1 Overview

![Server time relative to A](../../archive/evaluation-2026-11/figures/fig04_query_time.svg)

| Data set | Queries | B/A | C/A | D/A |
|---|---|---|---|---|
| scientists, `computeResult` | 27 | 1.149 | 0.993 | 1.166 |
| scientists, client time | 55 | 1.061 | 0.997 | 1.045 |
| Olympics, `computeResult` | 23 | 1.109 | 1.004 | 1.184 |
| Olympics, client time | 28 | 1.077 | 1.002 | 1.129 |
| DBLP part, `computeResult` | 47 (B: 46) | 1.126 | 1.000 | 1.210 |
| DBLP part, client time | 50 (B: 49) | 1.107 | 1.002 | 1.182 |

![Memory relative to A](../../archive/evaluation-2026-11/figures/fig03_memory.svg)

| Memory | A | B/A | C/A | D/A |
|---|---|---|---|---|
| server peak, scientists | 106 MiB | 1.42 | 1.01 | 1.09 |
| server peak, Olympics | 124 MiB | 1.47 | 0.99 | 1.13 |
| server peak, DBLP part | 2963 MiB | 1.85 | 1.00 | 1.34 |
| index build peak, scientists | 143 MiB | 1.34 | 1.00 | 1.05 |
| index build peak, Olympics | 489 MiB | 1.32 | 1.01 | 1.08 |
| index build peak, DBLP part | 4252 MiB | 1.45 | 1.00 | 1.26 |

The index build peak of DBLP is from the single build of the query run. The three builds of section 4 give 1.25 for both B and D, so the 1.45 of B is probably an outlier of that one build.

### 3.2 Scientists

| Metric | A | B/A | C/A | D/A |
|---|---|---|---|---|
| index build, wall time | 0.344 s | 1.10 | 1.00 | 1.11 |
| index size, total | 9.02 MiB | 1.08 | 1.00 | 1.06 |
| index size, permutations | 7.11 MiB | 1.04 | 1.00 | 1.02 |
| index size, patterns | 0.47 MiB | 1.93 | 1.00 | 1.93 |
| server start | 0.027 s | 1.03 | 1.00 | 1.03 |

The queries take only 0.4 to 11 ms, so fixed costs dominate and the client time changes only by 5 %. One query sticks out: `34 scoping-of-subqueries` (`SELECT ?cls (COUNT(?s) AS ?cnt) { { SELECT DISTINCT ?cls { ?s <is-a> ?cls } } ?s <is-a> ?cls } GROUP BY ?cls`) takes 2.5 times as long in D and 1.5 times in B (server time 2 ms in A, client time 4.1 ms). The client time is 1.64 times as long in D, with a range of 1.53 to 1.69 over the rounds, so it is not noise. It is the only query where D is clearly slower than B.

The patterns file is almost twice as big in B and D. It does not go through `idColumnByteIO`, so it stores whole `Id`s with 16 bytes.

### 3.3 Olympics

| Metric | A | B/A | C/A | D/A |
|---|---|---|---|---|
| index build, wall time | 1.13 s | 1.14 | 1.00 | 1.15 |
| index size, permutations | 21.3 MiB | 1.06 | 1.00 | 1.04 |
| index size, vocabulary | 15.4 MiB | 1.00 | 1.00 | 1.00 |

With more data per query the row-wise operations show up. The queries with the biggest D/A (server time):

| Query | A [ms] | B/A | D/A |
|---|---|---|---|
| 22 exists-athletes-with-medal | 5 | 1.40 | 1.60 |
| 06 distinct-athlete-event-count | 12 | 1.17 | 1.42 |
| 04 medals-per-athlete-top | 5 | 1.20 | 1.40 |
| 05 athletes-per-games-distinct | 8 | 1.13 | 1.38 |

With server times of 5 to 12 ms one millisecond is already 8 to 20 %, so the single ratios are coarse. For 04, 05 and 06 the smallest ratio of D over the rounds is still above the biggest ratio of B, for 22 the ranges overlap.

These are `EXISTS`, `DISTINCT` and joins with `GROUP BY`. `16 order-by-height-limit` (`ORDER BY DESC(?h) ?a LIMIT 100`) is the opposite: 0.38 of A in both split builds. Since B and D are the same, it comes from the split `Id`. The heights are numbers, and the legacy `Id` stores doubles with 4 bits less, so `ORDER BY` may take another path. I only checked the number of rows, not the order.

### 3.4 DBLP part

![Server time per DBLP query](../../archive/evaluation-2026-11/figures/fig06_dblp_queries.svg)

| Metric | A | B/A | C/A | D/A |
|---|---|---|---|---|
| index build, wall time | 38.3 s | 1.22 | 1.03 | 1.22 |
| index build, CPU time | 354.6 s | 1.21 | 1.02 | 1.20 |
| index size, total | 2002 MiB | 1.03 | 1.00 | 1.01 |
| index size, permutations | 1551 MiB | 1.04 | 1.00 | 1.01 |
| index size, vocabulary | 450 MiB | 1.00 | 1.00 | 1.00 |

Query `14 multi-column-join-author-stream` (a join on author and venue) fails in B in every round: "Tried to allocate 1.6 GB, but only 1.2 GB were available". A, C and D answer it with the same limit of 6 GB. With 16 bytes per entry the intermediate result no longer fits.

The 15 queries with the biggest D/A (server time, range over the 5 rounds in brackets):

| Query | A [ms] | B/A | D/A | D/B |
|---|---|---|---|---|
| 15 order-by-title-limit | 13 | 1.62 | 1.46 [1.46..1.58] | 0.90 |
| 05 coauthor-pairs-count | 391 | 1.16 | 1.46 [1.42..1.49] | 1.26 |
| 22 export-100000-rows | 42 | 1.36 | 1.40 [1.38..1.49] | 1.04 |
| 42 distinct-stream-year-author | 418 | 1.29 | 1.39 [1.37..1.42] | 1.08 |
| 20 values-two-types-join | 139 | 1.33 | 1.37 [1.37..1.41] | 1.03 |
| 14 multi-column-join-author-stream | 2388 | fails | 1.37 [1.36..1.39] | |
| 48 values-years-join | 44 | 1.23 | 1.36 [1.33..1.40] | 1.11 |
| 04 authors-per-stream-distinct-top | 179 | 1.21 | 1.35 [1.34..1.39] | 1.12 |
| 33 count-distinct-authors-stream-year | 285 | 1.24 | 1.34 [1.33..1.36] | 1.09 |
| 26 last-author-two-column-join | 405 | 1.19 | 1.34 [1.33..1.38] | 1.12 |
| 40 join-of-two-equal-subqueries | 74 | 1.12 | 1.32 [1.31..1.34] | 1.18 |
| 03 streams-per-year-top | 72 | 1.22 | 1.32 [1.32..1.36] | 1.08 |
| 07 avg-creators-per-year | 55 | 1.20 | 1.31 [1.27..1.35] | 1.09 |
| 23 join-author-paper-stream-count | 71 | 1.10 | 1.28 [1.25..1.32] | 1.17 |
| 12 minus-without-doi | 18 | 1.00 | 1.28 [1.28..1.44] | 1.28 |

- 44 of 47 queries are slower in D than in A, 41 of 46 in B.
- The queries dominated by strings are the same in all builds: `GROUP_CONCAT` (1.03), `CONTAINS` on titles (1.00), `STRLEN` of all titles (1.00) and the unsorted export (client time 1.00).
- The transitive path (`publishedAsPartOf+`, code changed in D1d-2) is 17 % slower in D and 8 % in B.
- Faster with the split `Id`: `38 filter-year-in-list` (0.87 in D, 0.92 in B), and `30 strstarts-venue-group` takes 8 ms in B against 23 to 24 ms in A, C and D in every round. The second one happens only in B, so it is not the split `Id` alone, maybe the planner chooses another plan there.
- Queries 29, 44 and 47 report `computeResult` 0 ms also with the cache cleared, because they are answered lazily or from the index directly. For them only the client time counts.

## 4. Index build and memory like on the split layout PR

On the split layout PR Hannah evaluated the 16-byte `SplitLayoutId` against the 8-byte `ValueId` on the complete Wikidata (17.8 billion triples, AMD Ryzen 9 9950X with 16 cores, 256 GB, `--stxxl-memory 20G`, the first ten example queries of qlever.dev/wikidata, three runs on a freshly started server). I repeated this in small on the DBLP part with all four builds (script `run_layout_eval.py`):

- Every index is built three times in alternating order. The time of every phase comes from the timestamps in the log of `qlever-index`.
- Then every build runs the 50 queries three times, each time on a freshly started server, each query once, without warm-up and with the cache cleared before every query. The totals are client times.
- `--index-memory 4G`, `--memory 6GB`. The load average was about 3 during this run (other programs were open), so the query totals are noisy. The build times are robust against this.

![Index build of the DBLP part](../../archive/evaluation-2026-11/figures/fig08_index_build.svg)

| | A | B | C | D | B/A | C/A | D/A |
|---|---|---|---|---|---|---|---|
| Index build, total | 40.34 s | 49.41 s | 41.14 s | 48.50 s | 1.23 | 1.02 | 1.20 |
| Parsing | 18.62 s | 19.50 s | 18.65 s | 19.37 s | 1.05 | 1.00 | 1.04 |
| Vocabulary merge | 2.31 s | 2.44 s | 2.37 s | 2.38 s | 1.05 | 1.02 | 1.03 |
| Local to global IDs | 2.89 s | 4.30 s | 2.93 s | 3.96 s | 1.48 | 1.01 | 1.37 |
| SPO + SOP | 5.04 s | 7.01 s | 5.24 s | 7.16 s | 1.39 | 1.04 | 1.42 |
| OSP + OPS | 5.11 s | 7.70 s | 5.15 s | 6.99 s | 1.51 | 1.01 | 1.37 |
| Internal PSO + POS | 0.37 s | 0.54 s | 0.38 s | 0.48 s | 1.46 | 1.03 | 1.29 |
| PSO + POS | 5.90 s | 7.86 s | 6.25 s | 7.71 s | 1.33 | 1.06 | 1.31 |
| Peak memory of `qlever-index` | 4.12 GB | 5.15 GB | 4.23 GB | 5.13 GB | 1.25 | 1.03 | 1.25 |
| Index size | 1.955 GB | 2.013 GB | 1.955 GB | 1.975 GB | 1.03 | 1.00 | 1.01 |
| 49 queries, total of each run | 20.36 / 20.43 / 18.75 s | 21.94 / 20.70 / 20.57 s | 20.39 / 19.46 / 20.35 s | 22.03 / 20.97 / 22.06 s | 1.02 | 1.00 | 1.08 |
| First ten queries, total of each run | 4.49 / 4.39 / 3.33 s | 4.56 / 3.91 / 3.52 s | 4.47 / 3.65 / 4.40 s | 4.72 / 3.70 / 4.75 s | 0.89 | 1.00 | 1.07 |
| Peak memory of `qlever-server` | 2.88 GB | 4.88 GB | 2.89 GB | 3.71 GB | 1.70 | 1.00 | 1.29 |

The GB in this table are GiB (bytes divided by 2^30). All four builds have 116,426,680 triples and return the same number of rows for all queries. Query 14 fails in B and is left out of the totals of all builds.

Next to Hannah's numbers (B against A):

| Metric | Wikidata | DBLP part |
|---|---|---|
| index build, total | 1.89 | 1.23 |
| parsing | 1.21 | 1.05 |
| vocabulary merge | 1.14 | 1.05 |
| local to global IDs | 1.96 | 1.48 |
| permutations | 2.06 to 2.44 | 1.33 to 1.51 |
| peak memory of `qlever-index` | 1.35 | 1.25 |
| index size | 1.035 | 1.03 |
| query total | 1.36 | 1.02 |
| peak memory of `qlever-server` | 1.83 | 1.70 |

- The pattern of the index build is the same as on Wikidata, only weaker. Parsing and the vocabulary merge hardly change, the cost is in the phases that convert, sort and write `Id`s. On the small index parsing is almost half of the build, on Wikidata the permutations dominate.
- D builds the index as slowly as B. The index builder sorts rows of `Id`s and not `IdTable` columns, so the split columns do not help there.
- The index of D is 1 % bigger than the one of A, the one of B 3 % (Wikidata 3.5 %).
- The peak memory of the server is the clearest difference between B and D: 1.70 against 1.29.
- The query totals are lower than the geometric mean of section 3, because three long string queries (34, 09, 28) make up 60 % of the total and barely depend on the layout. With one run per query and no warm-up the totals of the first ten queries vary by up to 35 % between runs, so the ratio 0.89 for B says nothing.
- On Wikidata the split index has 262 more triples, `xsd:double` values that differ only in the 4 bits that the legacy `Id` drops. The DBLP part has no `xsd:double` literals at all (checked with `grep`), so this does not show up here.

## 5. Where the peak memory comes from

In section 4 the peak memory of the server is 1.70 in B and only 1.29 in D, while the peak memory of the index build is 1.25 in both. To find the cause I traced the memory over time for A, B and D. For the server I sampled the RSS every 50 ms while every query ran once (`trace_memory_queries.py`). For the index build I sampled every 2 ms with `proc_pid_rusage` and split the samples by the phases of the log (`trace_memory_index.py`). For the index build I use the physical footprint and not the RSS, because the RSS on macOS drops when the system compresses pages under memory pressure. With other programs open the RSS of the index build was only 3.7 to 3.9 GB in all builds, while the footprint showed the same ratio as `ru_maxrss` in section 4.

### 5.1 Server

In all three builds the peak comes from query 14 (`multi-column-join-author-stream`), all other queries stay below 1.1 GB. Its `MultiColumnJoin` gives 56.4 million rows with 4 columns, and the `StripColumns` above it copies 2 of them with `clone`. While it copies, the input and the copy are in memory at the same time:

| Build | Result of the join | Copy with 2 columns | Sum | Measured peak |
|---|---|---|---|---|
| A (8 bytes per entry) | 1.81 GB | 0.90 GB | 2.71 GB | 2.58 GB |
| B (16 bytes per entry) | 3.61 GB | 1.80 GB | 5.41 GB | 4.18 GB, then the query fails |
| D (9 bytes per entry) | 2.03 GB | 1.02 GB | 3.05 GB | 3.58 GB |

In B the query hits the limit of 6 GB for queries and fails, so its peak stays below the sum. In D the peak is about 0.5 GB above the sum. That fits the two temporary vectors of `IdColumnVector::insertImpl`, which `clone` uses: for one column they grow with `push_back` up to 2^26 entries (512 MiB of payloads and 64 MiB of datatypes), and while they grow the old buffer is still there. These vectors use `std::allocator`, so the memory limit of the server does not see them. This is a calculation and not a measurement of the vectors themselves.

### 5.2 Index build

| Phase | A | D |
|---|---|---|
| Parsing | 3.68 GB | 5.26 GB |
| Vocabulary merge | 1.77 GB | 1.82 GB |
| Local to global IDs | 4.25 GB | 4.76 GB |
| SPO + SOP | 2.51 GB | 2.61 GB |
| OSP + OPS | 4.07 GB | 4.22 GB |
| Internal PSO + POS | 3.58 GB | 3.63 GB |
| PSO + POS | 2.60 GB | 2.42 GB |
| Whole build | 4.25 GB | 5.26 GB |

- The permutations need the same memory in all builds. The external sorter computes the number of rows of a block from its memory limit in bytes (`blocksizeForMemory` in `CompressedExternalIdTable.h`), so with bigger `Id`s it only makes smaller blocks.
- The peak of D is in the parsing. Each of the 10 parser threads collects the triples of its batch in a `std::vector<IdRow>` (`localTriples_` in `PartialVocabularyBuilder.h`) with `IdRow = std::array<Id, 4>` (`IndexBuilderTypes.h`). That is 32 bytes per row in A and 64 bytes with the split `Id`. A batch has about 3.9 million rows and the vector grows without `reserve` to about 4.2 million, so the 10 threads hold about 1.3 GB in A and 2.7 GB with the split `Id`. The measured difference is 1.58 GB.
- During the conversion from local to global IDs each of the 10 workers reads the ID map of its partial vocabulary into a `std::vector<IdMapEntry>` and then into a `HashMap<VocabIndex, Id>`. An `IdMapEntry` is a `VocabIndex` and an `Id`, 16 bytes in A and 24 bytes with the split `Id`. These maps are not part of the memory limit of the index build.
- None of these places is a column of an `IdTable`, so the split columns do not help and B and D need the same memory. I traced the index build only for A and D, because B has the same `ru_maxrss` as D in section 4.

## 6. Interpretation

- D1 without the flag costs nothing end to end.
- The effects of the micro benchmarks arrive in the queries, the more the bigger the data. On scientists fixed costs hide most of them, on DBLP joins, sorts and `GROUP BY` on rows dominate, which is where the split columns are slower than the 16-byte columns.
- In memory the split columns are clearly better than the 16-byte columns, and with bigger intermediate results this decides whether a query runs at all.
- So the split columns trade memory for time: close to today in memory, about 7 % slower than the 16-byte columns and about 20 % slower than today on the bigger data sets. Where the time goes and what can be won back is in `ANALYSIS_query_paths_split_layout_2026-11-20.md`.
- The index build does not profit from D1. Its cost lies in the phases that sort `Id`s and in buffers outside of `IdTable`.

## 7. Limits

- One machine (Apple M5, macOS). The DBLP part is 150 times smaller than Wikidata and has no person records.
- No data set has updates, so `LocatedTriples` is not used.
- `computeResult` has a resolution of 1 ms. On scientists most queries are below 5 ms.
- I compared only the number of rows of the results, not their contents and order.
- The memory of the server is the peak over a whole run, so it shows the biggest query and not a typical one.

## 8. Open points

Also in `plan/TODO_id_refactor_performance.md`.

- Measure again after the fix of `clone` (DBLP queries 46, 42, 43, 26 and query 14 for the memory).
- `16 order-by-height-limit` (Olympics) and `30 strstarts-venue-group` (DBLP, only B): compare the query plans and check that the order of the results is the same.
- The patterns file stores whole `Id`s with 16 bytes.
- The parser batches and the ID maps of the index builder hold `Id`s with 16 bytes.
- Report to the QLever developers that `--cache-max-size 0B` does not switch off the cache for small results.
- A data set with updates and a bigger one (if a machine with more memory is available).

## 9. Reproduce

All commands from `dev-builds/qlever/bench-builds/`, `<scripts>` is `benchmarks/scripts/` of this folder.

Scientists (for Olympics add `--memory 4GB --nt-file ~/dev-builds/data/olympics.nt --settings-file <scripts>/olympics-build-settings.json --queries-json <scripts>/queries_olympics.json`):

```bash
python3 <scripts>/run_ab_benchmark.py --target A-master-legacy=$PWD/E-benchbranch-legacy --target B-master-split=$PWD/F-benchbranch-split --target C-integration-legacy=$PWD/C-integration-legacy --target D-integration-split=$PWD/D-integration-split --rounds 10 --reps 5 --warmup 2 --out-dir $PWD/e2e-scientists-nocache-2026-11-20
```

DBLP part (the part is made with `gunzip -c dblp.ttl.gz | awk 'NR<=100000000{print;next} /^$/{exit} {print}' > dblp-100M.ttl`):

```bash
python3 <scripts>/run_ab_index_once.py <same four --target options> --nt-file ~/dev-builds/data/dblp/dblp-100M.ttl --settings-file <scripts>/dblp-build-settings.json --queries-json <scripts>/queries_dblp_extended.json --rounds 5 --reps 3 --warmup 1 --memory 6GB --index-memory 4G --out-dir $PWD/e2e-dblp-extended-2026-11-20 --workdir $PWD/e2e-dblp-2026-11-20/work --reuse-index
```

Section 4:

```bash
python3 <scripts>/run_layout_eval.py <same four --target options> --nt-file ~/dev-builds/data/dblp/dblp-100M.ttl --settings-file <scripts>/dblp-build-settings.json --queries-json <scripts>/queries_dblp_extended.json --builds 3 --runs 3 --out-dir $PWD/eval-dblp-2026-11-20
```

Section 5: `python3 <scripts>/trace_memory_queries.py <label> <build dir> <out dir>` (index build with 50 ms sampling, then every query once) and `python3 <scripts>/trace_memory_index.py <label> <build dir> <out dir>` (index build with 2 ms sampling).

Results in `benchmarks/`: `ab_layout_nocache_2026-11-20/`, `ab_layout_olympics_nocache_2026-11-20/`, `ab_layout_dblp_2026-11-20/` (index and server of section 3.4), `ab_layout_dblp_extended_2026-11-20/`, `eval_dblp_2026-11-20/`, `memtrace_dblp_2026-11-20/`.
