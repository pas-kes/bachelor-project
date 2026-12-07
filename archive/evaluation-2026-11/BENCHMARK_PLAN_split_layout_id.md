# Benchmarks for the split layout: method and overview (status of 2026-11-21)

This was my plan for the benchmarks of the split layout. Most of it is done now, so this file describes how I measure, which benchmarks exist, and where their results are. The results themselves are in `../reports/EVALUATION_split_layout.md` and the protocols.

## 1. What the benchmarks have to answer

- Do the PRs cost anything as long as the flag is off? (the prep PRs of A and C, and D1)
- What does the split `Id` cost, and what do the split columns add?
- Which configuration becomes the default (F1 of the plan)?

## 2. How I compare

- The same source tree is built twice, with `USE_SPLIT_LAYOUT` off and on, in separate build directories. For the effect of D1 I build master and an integration branch, so there are four builds A to D (see the evaluation, section 3.1).
- Release build, the same machine, fixed seeds, the laptop on the charger, other programs closed, load average below 2 before every round.
- The order of the builds rotates from round to round, so that drift of the machine (temperature, background load) hits all builds alike.
- Micro benchmarks: at least 15 rounds, median per measurement, geometric mean of the ratios per benchmark. The infrastructure gives only one time per measurement and run, so the repetition is in the runner (`bench-builds/run_bench2.sh`).
- End to end: ratios of the server time (`computeResult`) per query and their geometric mean, plus index build, server start and peak memory. Only ratios from the same session count.
- The result of every measured lambda has to be used (`doNotOptimizeAway` in `benchmark/util/IdLayoutBenchmarkHelpers.h`), otherwise the compiler removes the work.
- If two variants differ more than I expect, I look at the assembly. In `micro/PROTOCOL_tie_vs_array_2026-10-08.md` the inlining was the whole difference.

How to run a micro benchmark: `./benchmark/<Name> -p` prints, `-w out.json` writes JSON, `-o` shows the options, `-s 'key=value'` sets options.

## 3. The micro benchmarks

| Benchmark | What it measures | Where | Protocol |
|---|---|---|---|
| `LambdaReplacementBenchmark`, `UndefHandlingBenchmark`, `DatatypeTrivialBenchmark` | lambdas against pointers to members, the `UNDEF` paths of `MultiColumnJoin`, `isDatatypeTrivial` | merged benchmark branch | `end-to-end/PROTOCOL_benchmark_baseline_2026-10-06.md` |
| `TieVsArrayBenchmark`, `TieVariantsBenchmark` | row comparisons of `LocatedTriples` | QLever, perf suite | `micro/PROTOCOL_tie_vs_array_2026-10-08.md` |
| `JoinAlgorithmBenchmark`, `BlockIndirectSortBenchmark`, `SparqlExpressionBenchmark`, `IdColumnBenchmark` | joins, sort, expressions, `IdColumnVector` | QLever | `micro/PROTOCOL_idtable_benchmarks_2026-11-19.md` |
| 16 layout benchmarks (`IdPrimitives`, `IdCompareHash`, `IdTableRowAppend`, `IdTableInsertAtEnd`, `IdTableResizeClone`, `ResultLimitOffset`, `Distinct`, `OrderBySort`, `UndefJoin`, `GroupByLayout`, `FilterLayout`, `CompressedColumnBlocks`, `ExternalSorter`, `IdTableSerialization`, `BinaryExport`, `LocatedTriplesMerge`) | every place where the layouts behave differently, with the sizes in memory and on disk | branch `create_64bit_id_layout_benchmarks` (local, one commit per benchmark) | `micro/PROTOCOL_layout_benchmarks_2026-11-20.md` |

`GroupByHashMapBenchmark` aborts already on master (20 MB limit of `getQec()`), so it is not part of the runs.

What my first list (2026-10-02) planned and where it ended up: the comparison of `Id`s, sorting columns and rows, `UNDEF` scans, hashing, bulk copies and `clone`, column compression and the memory per `Id` are all covered by the 16 layout benchmarks. Expressions with variable operands are covered by `SparqlExpressionBenchmark`. Only an x86-64 machine is still missing.

## 4. End to end

The perf suite `./` builds indexes, starts servers and runs query lists. Its README describes the runners.

| Runner | What it does | Used for |
|---|---|---|
| `run_ab_benchmark.py` | fresh index and server per round and build, alternating order | scientists, Olympics |
| `run_ab_index_once.py` | every index once, then query rounds on fresh servers | DBLP part |
| `run_layout_eval.py` | three index builds per build with the time of every phase, three query runs on fresh servers | the comparison with Hannah's Wikidata evaluation |
| `qlever_ab.py` | the same with QLever's `qlever` tool, natively or in Docker containers | the baseline of 2026-10-06 |
| `profile_ops.py`, `sample_query.sh` | time per operation from the runtime information, macOS `sample` | where the time goes |
| `trace_memory_queries.py`, `trace_memory_index.py` | memory over time per query and per phase of the index build | where the peak memory comes from |
| `dblp_split_layout_benchmark.sh` | builds one checkout with and without the flag, then three index builds and three runs of the example queries per layout with QLever's `qlever` tool (Linux only) | the run on a bigger machine that Johannes offered |

Things I learned about end-to-end measurements:

- The cache: `--cache-max-size 0B` does not keep small results out of the cache. All runners call `cmd=clear-cache` before every query.
- The server reports whole milliseconds, so queries below about 5 ms have coarse ratios. A bigger data set is the only real fix.
- The noise floor on scientists (A/A run): geometric mean 0.993, single queries up to +-15 %, index build +-10 %.
- On macOS the RSS drops under memory pressure, so for the peak memory of the index build I use the physical footprint.
- The full DBLP (609 million triples) works on my laptop with `--index-memory 4G`, the index build takes about 4 minutes and needs about 7 GB. Two of my 50 DBLP queries fail on it (14 at the memory limit, 34 at the timeout). The first 100 million lines (116 million triples) are enough for quick runs.

## 5. Pitfalls

- Thermal throttling and background programs on a laptop: repeat, rotate the order, take the median.
- No comparison of numbers between different machines or build types.
- Memory numbers from the allocator counters only count what goes through `AllocatorWithLimit`. The temporary vectors of `IdColumnVector::insertImpl` for example do not.
- The compiler can inline differently for variants that look the same.
- A ratio is only as good as the smaller of the two times. For the end-to-end runs I only use queries with at least 1 ms in A.
