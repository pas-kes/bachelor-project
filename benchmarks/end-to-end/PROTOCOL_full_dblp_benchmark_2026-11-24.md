# Protocol: the split layout on the full DBLP (2026-11-24)

Branches: D1f (`create_64bit_id_split_columns_switch`, PR #3947) and E2 (`create_64bit_id_split_id_serialization`), measured against their master `ba7b74cc`.

## 1. Why

Hannah evaluated the split layout on the complete Wikidata on the split layout PR (https://github.com/ad-freiburg/qlever/pull/3862#issuecomment-6838148656). Johannes suggested a benchmark on DBLP, which I can start on my own machine and later send as a script so that they run it on a bigger one. Until now I only had the part of DBLP with 116 million triples (`benchmarks/end-to-end/PROTOCOL_end_to_end_benchmarks_2026-11-20.md`, section 4), because I thought that the full DBLP needs about 20 GB of RAM for the index build. That was a guess and it was wrong: the full DBLP builds with less than 7 GB.

Questions:

1. What does D1f (split columns with `USE_SPLIT_LAYOUT`) cost on the full DBLP compared to the master it is based on, in the same form as Hannah's table?
2. What does E2 (only payload and datatype are serialized, 9 instead of 16 bytes per `Id` on disk) change on top of D1f?

Short result:

- The index build takes 18 % longer with D1f, the phases that convert, sort and write `Id`s 25 to 41 % longer. Parsing and the vocabulary merge hardly change. That is the same pattern as on the part of DBLP and on Wikidata.
- The peak memory of the index build grows only by 5 % (on the part of DBLP 25 %), because on the full DBLP the peak is in the permutations and no longer in the parsing.
- The index is 1.4 % bigger. The 48 queries take 12 % longer in total.
- E2 changes nothing measurable in time and memory: the index gets 6 MB smaller (0.06 %), everything else is within 2 %. Only the patterns file shrinks clearly, from 1.93 to 1.12 times the size in A.

## 2. Setup

The builds:

| Name | Commit | `USE_SPLIT_LAYOUT` | Build directory in `dev-builds/qlever/bench-builds/` |
|---|---|---|---|
| A | master `ba7b74cc` (the base of D1f) | off | `G-d1fmaster-legacy` |
| D | D1f `efc83c1e` | on | `H-d1f-split` |
| E2 | E2 `943dffa7` (directly on top of D1f) | on | `I-e2-split` |

All three are built from detached worktrees (`worktrees/bench_d1f_master`, `bench_d1f`, `bench_e2`) with `Release` (`-O3 -DNDEBUG`), `LOGLEVEL=DEBUG` like the earlier benchmark builds, only the targets `qlever-index` and `qlever-server`. Machine: Apple M5, 10 cores, 16 GB, macOS, Apple clang 21. All other programs were closed, the load average was below 0.2 at the start of every query run except one (1.3 to 1.4).

Data: the full `dblp.ttl.gz` of 19.11.2026, unpacked to a file of 26.6 GB with 533 million lines. It gives 608,894,429 triples plus 66,785,847 internal triples. Settings `dblp-build-settings.json` (`num-triples-per-batch` 5 million), `--index-memory 4G`, server with `--memory 6GB`.

Method: `run_layout_eval.py`, like on the part of DBLP. Every index is built three times in alternating order, the time of every phase comes from the log of `qlever-index`. Then every build runs all 50 queries of `queries_dblp_extended.json` three times, each time on a freshly started server, each query once, without warm-up and with the cache cleared before every query. The totals are client times. The two questions are two separate runs (A with D, then D with E2).

Before the real run I built the index once with D and traced the memory with `trace_memory_index.py` (which now takes the input file as an optional fourth argument), and ran every query once on a D server:

| Phase | Peak physical footprint of D |
|---|---|
| Parsing | 6.10 GB |
| Vocabulary merge | 2.03 GB |
| Local to global IDs | 5.10 GB |
| SPO + SOP | 4.54 GB |
| OSP + OPS | 7.03 GB |
| Internal PSO + POS | 5.18 GB |
| PSO + POS | 4.47 GB |

The build took 4.3 minutes without any swapping, the index has 10 GB. 48 queries work. Query 14 (`multi-column-join-author-stream`) hits the memory limit of 6 GB, its join has about 5 times as many rows as on the part of DBLP. Query 34 (`group-concat-author-names`) hits the default timeout of 30 s of the runner. Both fail in all builds and are left out of all totals. I did not change the queries, so that they stay the same as on the part of DBLP.

## 3. D1f against master

In the form of Hannah's table:

| | split layout (D) | default layout (A) | ratio |
|---|---|---|---|
| Index build, total | 4:10.1 min | 3:31.9 min | 1.18 |
| Parsing | 1:35.8 min | 1:35.1 min | 1.01 |
| Vocabulary merge | 15.30 s | 14.29 s | 1.07 |
| Local to global IDs | 19.40 s | 13.86 s | 1.40 |
| SPO + SOP | 36.49 s | 25.82 s | 1.41 |
| OSP + OPS | 38.76 s | 29.20 s | 1.33 |
| Internal PSO + POS | 3.67 s | 2.93 s | 1.25 |
| PSO + POS | 40.74 s | 30.42 s | 1.34 |
| Peak memory of qlever-index | 6.64 GB | 6.34 GB | 1.05 |
| Index size | 10.380 GB | 10.238 GB | 1.01 |
| 48 queries, total of each run | 66.77 / 62.54 / 65.12 s | 58.21 / 60.67 / 55.56 s | 1.12 |
| First ten queries, total of each run | 21.47 / 17.29 / 20.00 s | 20.04 / 20.41 / 15.84 s | 1.00 |
| Peak memory of qlever-server | 6.60 GB | 6.16 GB | 1.07 |

The GB are GiB. Both builds have the same number of triples and return the same number of rows for all queries. The three builds of each layout differ by less than 2 % in time.

Next to the part of DBLP and to Hannah's Wikidata numbers:

| Metric | Wikidata B/A (Hannah) | DBLP part D/A | full DBLP D/A |
|---|---|---|---|
| index build, total | 1.89 | 1.20 | 1.18 |
| parsing | 1.21 | 1.04 | 1.01 |
| vocabulary merge | 1.14 | 1.03 | 1.07 |
| local to global IDs | 1.96 | 1.37 | 1.40 |
| permutations | 2.06 to 2.44 | 1.29 to 1.42 | 1.25 to 1.41 |
| peak memory of `qlever-index` | 1.35 | 1.25 | 1.05 |
| index size | 1.035 | 1.01 | 1.01 |
| query total | 1.36 | 1.08 | 1.12 |
| peak memory of `qlever-server` | 1.83 | 1.29 | 1.07 |

Hannah compared the 16-byte `SplitLayoutId` (B), my columns are D with 9 bytes per entry. So her numbers are an upper bound for mine.

Observations:

- The pattern of the index build is the same on all three data sets: parsing and the vocabulary merge hardly change, the cost is in the conversion to global IDs and in the permutations. On the full DBLP these phases are about half of the build, on Wikidata they are 80 %, which is why her total ratio is much higher.
- The peak memory of the index build is now only 5 % higher. On the part of DBLP the peak of D was in the parsing (the buffers of the 10 parser threads, which have twice the size with the split `Id`). Those buffers depend on the batch size and not on the size of the data, so they are about as big on the full DBLP. The trace of D shows the peak now in `OSP + OPS` (7.0 GB footprint), and the external sorter limits its memory in bytes, so it needs about the same in both layouts. I only traced D, so for A this is a conclusion and not a measurement.
- The index is 142 MB bigger, all of it in the permutations (8.391 against 8.249 GB). The vocabulary is the same (1.989 GB). The extra bytes are the datatype frames of the split columns.
- The query total is 12 % higher. Three long queries (the string queries 09 and 28 and the transitive path 46) make up almost 60 % of the total and barely depend on the layout, so the ratio of the other queries is higher. The first ten queries contain query 09 with 15 s and say nothing (1.00).
- The peak memory of the server says little here. Query 14 runs up to the memory limit of 6 GB in both builds before it fails, so both peaks are set by the limit and not by the layout.

## 4. E2 on top of D1f

| | D (D1f) | E2 | E2/D |
|---|---|---|---|
| Index build, total | 4:10.4 min | 4:12.0 min | 1.01 |
| Parsing | 1:35.9 min | 1:37.3 min | 1.01 |
| Vocabulary merge | 15.23 s | 15.18 s | 1.00 |
| Local to global IDs | 19.50 s | 19.94 s | 1.02 |
| SPO + SOP | 36.46 s | 36.47 s | 1.00 |
| OSP + OPS | 38.70 s | 38.76 s | 1.00 |
| Internal PSO + POS | 3.71 s | 3.68 s | 0.99 |
| PSO + POS | 40.90 s | 40.64 s | 0.99 |
| Peak memory of qlever-index | 6.72 GB | 6.77 GB | 1.01 |
| Index size | 10.380 GB | 10.374 GB | 1.00 |
| 48 queries, total of each run | 66.74 / 67.86 / 62.47 s | 67.13 / 62.44 / 67.39 s | 1.01 |
| First ten queries, total of each run | 21.70 / 21.85 / 17.57 s | 21.55 / 17.44 / 21.72 s | 0.99 |
| Peak memory of qlever-server | 6.30 GB | 6.43 GB | 1.02 |

Same number of triples and same result sizes for all queries, the same two queries fail.

- E2 makes the index 6 MB smaller (8.391 against 8.385 GB in the permutations). Already in D1f the columns of a block are written as two ZSTD frames per column, one with the payloads and one with the datatypes, so the 7 padding bytes never reached the blocks. E2 only removes them from the metadata of the blocks and relations (the first and last triple of every block, the `Id` of every relation), and there are only about 20,000 blocks per permutation.
- The patterns file shrinks from 341 to 197 KB (A: 176 KB). The patterns are a `CompactVectorOfStrings<Id>`, whose `Id`s now have 9 instead of 16 bytes. Before E2 this file was 1.93 times as big as in A, now it is 1.12 times.
- Time and memory do not change, all ratios are between 0.99 and 1.02, which is the noise of these runs. The D numbers of this run match the ones of section 3 within 1 %.
- So E2 is a cleanup of the on-disk format (and of the binary export) and not an optimization.

## 5. Limits

- One machine with 16 GB. The peak memory of the server is capped by the memory limit of query 14, a machine with more RAM and a higher limit would show the real peak.
- The queries were written for the part of DBLP. On the full DBLP two of them fail, and the full data set has person records that no query uses.
- One run per query and no warm-up, like Hannah's evaluation. The geometric mean of the server time over several rounds (as in `benchmarks/end-to-end/PROTOCOL_end_to_end_benchmarks_2026-11-20.md`, section 3) would be the better measure for single queries, I did not run it on the full DBLP.

## 6. Open points

- Adapt the queries to the full DBLP (query 14 with a smaller join, query 34 with a `LIMIT`), so that all of them run and the peak memory of the server means something.
- Run the same on a bigger machine, as Johannes suggested. The script and the queries are enough for that, the data set is the public `dblp.ttl.gz`.
- Measure again after the fixes P1 to P3 of `plan/PLAN_split_layout_id.md`.

## 7. Reproduce

```bash
cd benchmarks/scripts
python3 run_layout_eval.py --target A-master=<build of A> --target D-d1f-split=<build of D> \
  --nt-file dblp.ttl --settings-file dblp-build-settings.json \
  --queries-json queries_dblp_extended.json --out-dir <out-dir>
python3 trace_memory_index.py D <build of D> <out-dir> dblp.ttl
```

The raw data is in `benchmarks/end-to-end/runs/eval_dblp_full_d1f_2026-11-24/`, `eval_dblp_full_e2_2026-11-24/` and `eval_dblp_full_probe_2026-11-24/` (memory trace, build log and one run of all queries on D).
