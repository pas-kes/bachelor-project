# Protocol: benchmark infrastructure and first baseline (2026-10-06)

Branch `create_64bit_benchmarks` at `eb72bbf6` against master `a815b3b7`, perf suite `benchmarks/`.

At this point nothing in the QLever code had changed that should affect the performance. The goal of the day was a measurement setup that I can trust before the `SplitLayoutId` PRs are merged, and a first check that the prep PRs that were already merged cost nothing.

Short result:

- The prep PRs show no measurable slowdown: end to end the queries are 1.0 % slower (geometric mean of the client time), which is inside the noise of the setup.
- The setup detects differences of about 5 % for queries of 15 to 40 ms, nothing smaller. On the scientists data set differences below 10 % per query are not reliable.
- The old harness measured mostly cache hits. The new runners switch the cache off, alternate the order of the builds and record index build, server start, memory and query times.
- A lambda instead of `&Id::isUndefined` costs nothing, and the `isCheap` check of `MultiColumnJoin` costs about 3 % of a cheap join.

## 1. Question

1. How do I measure "PR X made QLever N % slower or faster", for single operations (QLever's `benchmark/` framework) and end to end (index, server, queries)?
2. How big is the noise of my machine?
3. Do the prep PRs that were merged so far (mainly the lambdas instead of pointers to members, A6) cost anything?

## 2. What is in the measured branch

"new" is the local branch `create_64bit_benchmarks` at `eb72bbf6`, "old" is master `a815b3b7`. The diff has 39 files, +2327 / -133 lines. The branch merges these PR branches:

| Part | PR branch | What it adds or changes | Relevant at runtime |
|---|---|---|---|
| Column types of the split layout | `create_64bit_id_base_classes` (#3462, merged on 2026-10-08) | `IdRef`, `IdColumn`, `IdColumnIterator`, `IdColumnVector`, `SplitLayoutIdBitRepresentation`, their tests and `IdColumnBenchmark`. Nothing uses them yet | no |
| Lambdas instead of pointers to members | `create_64bit_id_replace_lambdas` (#3460, merged on 2026-10-07) | `isUndefinedL`, `isDefinedL`, `getBitsL`, `getDatatypeL` and their use in `MultiColumnJoin`, `OptionalJoin`, `Minus`, `ExistsJoin`, `EmptyPath`, `JoinAlgorithms.h` and others | yes, the same code path |
| Benchmarks | `create_64bit_benchmarks` | `LambdaReplacementBenchmark`, `UndefHandlingBenchmark`, `DatatypeTrivialBenchmark` | no, own binaries |
| `Datatype` header | `create_64bit_id_extract_datatype` (#3615) | `Datatype`, `isDatatypeTrivial` and `toString` in `src/global/Datatype.h` with unchanged logic | no |

Not in the branch: `assign_swap`, `remaining_changes`, `trivial_type_changes`, `tie_to_array` and `bytes_per_column_entry`. So the end-to-end comparison mainly measures the lambda replacement.

## 3. Method

Micro benchmarks: three new benchmarks in `benchmark/splitLayout/`, each run several times with a warm-up. While writing them I fixed four mistakes: the first measurement was slower because of cold caches (a warm-up is needed), an array size known at compile time changed the generated code (I use a `std::vector` now), a lazy `transform` measured nothing, and groups were copied instead of referenced.

End to end, the old harness measured cache hits (`computeResult: 0ms`), so its numbers were useless. I replaced it by two runners:

- `archive/old-benchmark-scripts/run_ab_benchmark.py` starts the native binaries itself. In every round and for every build it builds a fresh index (wall time, CPU time, peak RSS, sizes per file type), starts a fresh server (load time, peak RSS) and runs all queries (client and server time).
- `archive/old-benchmark-scripts/qlever_ab.py` uses QLever's own `qlever` tool (`index`, `start`, `benchmark-queries`, `stop`) and can run each build in a Docker container that is built from the `Dockerfile` of the repository, like in the CI.

The rules for both:

- The server cache is off (`--cache-max-size 0B`; `--cache-max-num-entries 0` does not switch it off). On 2026-11-20 I found that small results are cached anyway, see `PROTOCOL_end_to_end_benchmarks_2026-11-20.md`.
- Fixed inputs: `dataset/scientists.nt` (369,661 triples) and the frozen `queries_no_text.json` (55 queries).
- A/B in one session, the order alternates per round (A B, then B A), 2 warm-ups and 5 repetitions per query, median per round.
- I report ratios new/old with their range over the rounds, not absolute times, so that results can be compared between machines.
- `context.json` records machine, sha256 of binaries and inputs and the state of the charger.

Two problems on the way: the Docker build with 4 builder CPUs ran out of memory in the VM (swap full at step 758 of 877), with 2 builder CPUs it works and takes 28 minutes, so `--build-cpus 2` is the default. And the first image tag (commit and diff) caused rebuilds that were not needed, now it is a hash of the contents of the build inputs.

Machine: Apple M5, 10 CPUs, 16 GB, on the charger. Docker VM with 10 CPUs and 11.7 GiB, containers with `--cpus 4 --memory 8g --threads 4`.

## 4. Results

### 4.1 Micro benchmarks

| Benchmark | Question | Result |
|---|---|---|
| `LambdaReplacementBenchmark` | Is a lambda slower than `&Id::isUndefined` or `&Id::getBits` (A6)? | equal in the realistic patterns (`any_of`, `find`, lookup of the graph) |
| `UndefHandlingBenchmark` | What do the `isCheap` check of `MultiColumnJoin` and the generic path with `UNDEF` cost? | cheap path 0.061 s, with 1 % `UNDEF` in a join column 0.56 to 0.58 s (1 million rows, 2 join columns), so the generic path is about 9 times slower. The `isCheap` scan takes about 2 ms, about 3 % of the cheap join |
| `DatatypeTrivialBenchmark` | `isDatatypeTrivial` with `contains` or with `switch`? | `contains` about 1.5 ms, `switch` about 2.5 ms for 10 million datatypes, the same for 3 data sets |

I also added the test `MultiColumnJoin.undefInJoinColumns` (`UNDEF` only left, only right and on both sides). It passes.

### 4.2 Noise floor

The same binary under both labels (A/A):

| Run | Queries | Geometric mean of the client time | Per query | Index build | Server start |
|---|---|---|---|---|---|
| native, 3 rounds x 5 repetitions | 55 | 0.993 (19 of 55 "slower") | up to +-15 % for queries below a few ms | +-10 % | +-14 to 24 % |
| container, 2 rounds | 8 | 1.002 | 0.95 to 1.03 (one outlier up to 1.14) | | |

The container setup works end to end and has no systematic offset.

### 4.3 Master against the benchmark branch

Container mode, 5 rounds x 5 repetitions, all 55 queries (`results/qab_20261006_160305/`):

| Metric | Ratio new/old | Range over the rounds |
|---|---|---|
| index size (all parts) | 1.000 (9.026 MiB both) | |
| index build, wall time | 1.007 | 0.62 to 1.05 |
| server start | 0.976 | 0.78 to 1.31 |
| server peak RSS (sampled with `docker stats`) | 1.070 | 0.85 to 1.19 |
| client time, geometric mean | 1.010 | 0.988 to 1.018 per round |
| server execution time, geometric mean | 1.025 | whole ms of 1 to 3 ms, not usable |
| server planning time, geometric mean | 0.979 | whole ms |

- 36 of 55 queries are slower, but only 3 in all 5 rounds: `06_scientists-order-by-aggregate-count` (1.048), `11_giant-int-scientists` (1.027) and `51_CONCAT` (1.020). No query is faster in all 5 rounds.
- By the time of the baseline: queries of 5 to 15 ms have a median ratio of 1.001 (n=30), queries of 15 to 40 ms 1.006 (n=25).
- The biggest single value is `08_group-by-profession-average-height` with 1.105 and a range of 0.85 to 1.20, which is noise.

## 5. Interpretation

- The overall difference of 1 % is as large as the spread of the geometric mean between the rounds (about +-1.5 %) and lies inside the noise per query (+-5 % in the containers, +-15 % for very small queries).
- With pure noise a query goes in the same direction in all 5 rounds with a probability of about 6 % (2 x (1/2)^5). For 55 queries I expect about 3.4 such queries, and I see 3.
- Even with identical sources two binaries can differ by 1 to 2 % because of code layout and inlining.
- The index files have exactly the same size, so no change of the format got in.

So the prep PRs show no measurable slowdown. The setup can detect effects of about 5 % for queries of 15 to 40 ms.

## 6. Limits

- The data set is tiny (queries of 5 to 40 ms, index of 9 MiB). Effects of a bigger `Id` on memory and caches do not show up.
- The memory sampling with `docker stats` is coarse, and in container mode CPU time and peak RSS of the index build are not recorded.
- The server times are whole milliseconds.
- Only 5 rounds, on a laptop with the Docker VM in the background.

## 7. Open points

What happened to the next steps of that day:

| Step | State |
|---|---|
| A/A run with the identical image and exactly the settings of 4.3 | not done |
| a larger data set | done on 2026-11-20 (Olympics and a part of DBLP, `PROTOCOL_end_to_end_benchmarks_2026-11-20.md`) |
| run the three flagged queries with more rounds, profile query 06 | not done, superseded by the profile of 2026-11-20 |
| archive one run of master as baseline | done in the form of the build directories of 2026-11-19 (`bench-builds/`) |
| use `qlever index-stats` | replaced by the phases from the log (`run_layout_eval.py`) |

## 8. Reproduce

```bash
cd benchmarks
python3 archive/old-benchmark-scripts/qlever_ab.py --container --cpus 4 --memory 8g --threads 4 \
  --rounds 5 --reps 5 --warmup 2 \
  --checkout old=<master-sha> --target new=<path-to-qlever-checkout> \
  --workdir <scratch-dir>
```

Raw data: `benchmarks/end-to-end/runs/qab_20261006_160305/` and `results/aa_noise_2026-10-06/` (`report.txt`, `summary.csv`, `measurements.csv`, `context.json`).
