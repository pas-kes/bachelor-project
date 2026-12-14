# Sparqloscope results

This is my main table for the performance of the split layout against the legacy layout. From now on every change that should make split faster gets a run here, so the table shows how the gap closes over time. The other benchmarks (micro benchmarks, the 55 queries of the end-to-end runner) stay useful to explain a result, but this table is the one I compare against. How to reproduce a row is in `../README.md`, the Qleverfiles of the data sets are in `qleverfiles/`.

## 1. Fixed conditions

Every row uses the same conditions, so the rows can be compared directly. If a run has to differ, the script writes the difference into the column Note, and I do not compare that row with the others.

- Benchmark: the Sparqloscope benchmark for DBLP (`dblp.benchmark.tsv`, 105 queries, sha256 `27212919...`, also in the `context.json` of every run).
- Datasets: `dblp-medium` is the default for every change (DBLP without citations, 609 million triples, the queries take about an hour, building both indexes about 30 minutes more). `dblp-large` (current DBLP with citations, 1.3 billion triples) only for milestones, for example after a group of fixes is merged.
- Builds: old is legacy, new is split. Both images are built from the same commit, only `-DUSE_SPLIT_LAYOUT=ON` differs (GCC 13 in the `Dockerfile` of QLever, Release). The column Commit is that commit.
- Machine: my Mac with Apple M5 and 16 GB, Docker Desktop. The server runs in a container with `--memory 14g` (no swap) and `--cpus 4`, the server gets `--memory-for-queries 12G`, the kernel bug workaround is off for the index build and the server.
- Rounds: 3, the order alternates (old new, new old, old new). Every round starts a fresh server after the page cache of the Docker VM was emptied, and the cache of QLever is cleared before every query.
- Timeout 180 s. A failed query counts with twice the timeout (like the paper).
- The index is built once per commit and layout and then reused. A change of the index format needs a new index.

The command for one row (from `benchmarks/`, for `dblp-large` only the data directory changes):

```bash
python3 scripts/sparqloscope_ab.py --data-dir ~/dev-builds/data/dblp-medium --benchmark ~/dev-builds/sparqloscope/benchmarks/dblp.benchmark.tsv --target legacy=$HOME/dev-builds/qlever/qlever --target split=$HOME/dev-builds/qlever/qlever --split-layout split --note "<what changed>"
```

`--render-only` writes the two tables below again from `history.csv` without a run.

## 2. Rules before a run

- The checkout is clean and on the commit I want to measure, the note says what changed (for example the PR).
- No other containers and no builds run at the same time, the load average is below 2 at the start (it is in `context.json`).
- If possible on AC power. The column Power says what it was, a run on battery is fine on this machine (the runs of 2026-12-03 and 2026-12-04 gave almost the same ratio), but I write it down.
- The result size of every query must be the same in all rounds and in both builds, otherwise the script writes it into the Note and the row says nothing about speed.
- I take a change of the ratio of less than about 5 % as noise, like for the other benchmarks. A single query can vary more, especially the short ones below 50 ms.

## 3. Runs

The tables of section 3 and 4 are generated from `history.csv` by `../scripts/sparqloscope_ab.py`, I do not edit them by hand. Times are the geometric mean over all queries of the median over the rounds, in seconds. Ratio is new/old of these means, below 1 means split is faster. Median ratio and min/max ratio are over the per-query ratios of the queries that never failed. Queries > 2 and > 1.5 count the queries with a ratio above 2 and 1.5. Index old/new is the time of the index build in minutes if the run built the index, otherwise "reused". The details of a run (time per query in `per_query.csv`, the raw YAML of `qlever benchmark-queries`, logs and `context.json`) are in `runs/<Run>/`.

<!-- runs:begin -->
| Date | Commit | Dataset | Power | Failed old/new | Geomean old (s) | Geomean new (s) | Ratio | Median ratio | Min/max ratio | Queries > 2 | Queries > 1.5 | Index old/new (min) | Run | Note |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2026-12-03 | `d002d306` | dblp-large | AC | 0/0 | 0.256 | 0.743 | 2.900 | 2.040 | 0.87 / 25.78 | 53 | 65 | 35 / 67 | `dblp_2026-12-03_221256` | index built in run aborted/dblp_2026-12-03_103507 |
| 2026-12-04 | `d002d306` | dblp-medium | battery | 0/0 | 0.221 | 0.637 | 2.876 | 1.963 | 0.87 / 26.33 | 52 | 67 | 10 / 20 | `dblp_2026-12-04_064139` |  |
| 2026-12-04 | `d002d306` / `d002d306+dirty` | dblp-medium | AC | 0/0 | 0.223 | 0.278 | 1.246 | 1.146 | 0.89 / 2.93 | 5 | 23 | 10 / 12 | `dblp_2026-12-04_141919` | split16: split layout without split columns (IdTable stores the 16-byte SplitLayoutId), patch on d002d306; legacy index reused from dblp_2026-12-04_064139 |
| 2026-12-06 | `d002d306` | scientists | AC | 0/0 | 0.015 | 0.019 | 1.287 | 1.129 | 0.97 / 3.50 | 6 | 26 | reused | `scientists_2026-12-06_204706` | legacy, split and split16 in one run; split16 = split layout without split columns (IdTable stores the 16-byte SplitLayoutId), patch on d002d306; benchmark generated for scientists (90 queries); 90 queries |
| 2026-12-06 | `d002d306` / `d002d306+dirty` | scientists | AC | 0/0 | 0.015 | 0.016 | 1.057 | 1.050 | 0.92 / 1.37 | 0 | 0 | reused | `scientists_2026-12-06_204706` | legacy, split and split16 in one run; split16 = split layout without split columns (IdTable stores the 16-byte SplitLayoutId), patch on d002d306; benchmark generated for scientists (90 queries); 90 queries |
| 2026-12-06 | `d002d306` | olympics | AC | 0/0 | 0.017 | 0.028 | 1.627 | 1.112 | 0.92 / 7.42 | 32 | 37 | reused | `olympics_2026-12-06_205631` | legacy, split and split16 in one run; split16 = split layout without split columns (IdTable stores the 16-byte SplitLayoutId), patch on d002d306; benchmark generated for Olympics (90 queries); 90 queries |
| 2026-12-06 | `d002d306` / `d002d306+dirty` | olympics | AC | 0/0 | 0.017 | 0.018 | 1.040 | 1.033 | 0.88 / 1.27 | 0 | 0 | reused | `olympics_2026-12-06_205631` | legacy, split and split16 in one run; split16 = split layout without split columns (IdTable stores the 16-byte SplitLayoutId), patch on d002d306; benchmark generated for Olympics (90 queries); 90 queries |
| 2026-12-06 | `d002d306` | dblp-part | AC | 0/0 | 0.058 | 0.131 | 2.236 | 1.435 | 0.77 / 15.60 | 45 | 50 | 2 / 3 | `dblp_2026-12-06_210615` | legacy, split and split16 in one run; split16 = split layout without split columns (IdTable stores the 16-byte SplitLayoutId), patch on d002d306; part of DBLP (116 M triples) |
| 2026-12-06 | `d002d306` / `d002d306+dirty` | dblp-part | AC | 0/0 | 0.058 | 0.069 | 1.188 | 1.137 | 0.80 / 2.55 | 5 | 11 | 2 / 2 | `dblp_2026-12-06_210615` | legacy, split and split16 in one run; split16 = split layout without split columns (IdTable stores the 16-byte SplitLayoutId), patch on d002d306; part of DBLP (116 M triples) |
| 2026-12-06 | `d002d306` | dblp-large | AC | 0/0 | 0.268 | 0.744 | 2.781 | 2.005 | 0.38 / 26.04 | 53 | 65 | 35 / 67 | `dblp_2026-12-06_221550` | legacy, split and split16 in one run; indexes of legacy and split reused (3G sort memory, aborted/dblp_2026-12-03_103507) |
| 2026-12-06 | `d002d306` / `d002d306+dirty` | dblp-large | AC | 0/1 | 0.268 | 0.342 | 1.277 | 1.191 | 0.27 / 2.59 | 5 | 17 | 35 / 58 | `dblp_2026-12-06_221550` | legacy, split and split16 in one run; split16 = split layout without split columns (IdTable stores the 16-byte SplitLayoutId), patch on d002d306; its index needs --stxxl-memory 6G (3G fails in the merge, aborted/dblp_2026-12-06_214051), legacy and split were built with 3G; distinct-count-object-high-multiplicity fails in split16 in all rounds (tried to allocate 8.6 GB with 7 GB left of the 12G for queries) |
| 2026-12-07 | `d002d306` | dblp-medium | AC | 0/0 | 0.221 | 0.633 | 2.869 | 1.939 | 0.68 / 26.10 | 52 | 60 | 10 / 20 | `dblp_2026-12-07_053913` | legacy, split and splitp0 in one run; legacy and split indexes reused from dblp_2026-12-04_064139 |
| 2026-12-07 | `d002d306` / `d002d306+dirty` | dblp-medium | AC | 0/0 | 0.221 | 0.358 | 1.621 | 1.335 | 0.68 / 9.02 | 32 | 42 | 10 / 19 | `dblp_2026-12-07_053913` | splitp0 = split with the comparisons of IdRef done directly on the datatype and payload, always inlined (P0 experiment, patch on d002d306, checkouts/p0); legacy and split indexes reused from dblp_2026-12-04_064139 |
| 2026-12-08 | `a1c08a60` | dblp-medium | AC | 0/0 | 0.218 | 0.628 | 2.881 | 2.104 | 0.84 / 40.94 | 54 | 65 | reused | `dblp_2026-12-08_210803` | master a1c08a60; splitcmp = IdRef comparisons ae818e0d, splitmixin = IdReadMixin aba5cf8a, splitmerged = both merged without toId 380e41cc; split targets share the split index |
| 2026-12-08 | `a1c08a60` / `ae818e0d` | dblp-medium | AC | 0/0 | 0.218 | 0.324 | 1.486 | 1.167 | 0.71 / 8.22 | 23 | 35 | reused | `dblp_2026-12-08_210803` | master a1c08a60; splitcmp = IdRef comparisons ae818e0d, splitmixin = IdReadMixin aba5cf8a, splitmerged = both merged without toId 380e41cc; split targets share the split index |
| 2026-12-08 | `a1c08a60` / `aba5cf8a` | dblp-medium | AC | 0/0 | 0.218 | 0.615 | 2.825 | 1.900 | 0.56 / 41.07 | 52 | 63 | reused | `dblp_2026-12-08_210803` | master a1c08a60; splitcmp = IdRef comparisons ae818e0d, splitmixin = IdReadMixin aba5cf8a, splitmerged = both merged without toId 380e41cc; split targets share the split index |
| 2026-12-08 | `a1c08a60` / `380e41cc` | dblp-medium | AC | 0/0 | 0.218 | 0.322 | 1.479 | 1.174 | 0.72 / 8.19 | 22 | 36 | reused | `dblp_2026-12-08_210803` | master a1c08a60; splitcmp = IdRef comparisons ae818e0d, splitmixin = IdReadMixin aba5cf8a, splitmerged = both merged without toId 380e41cc; split targets share the split index |
| 2026-12-09 | `a1c08a60` / `42f3bde6` | dblp-medium | AC | 0/0 | 0.218 | 0.322 | 1.477 | 1.186 | 0.73 / 9.48 | 19 | 35 | reused | `dblp_2026-12-09_021015` | splitcmpnoinl = ae818e0d without AD_ALWAYS_INLINE on IdRef::operator Id and toId (= e03ff96c); split index; legacy medians taken from run dblp_2026-12-08_210803 |
<!-- runs:end -->

## 4. Representative queries

The overall ratio hides which cause a fix touched. So I follow one query per cause group from the profiles of 2026-12-04 (`runs/dblp_2026-12-04_064139/profiles_ratio_gt2/SUMMARY.md`, point 1.10 of `../../plan/TODO_id_refactor_performance.md`). The table shows the ratio new/old of these queries per run.

| Group | Cause | Query |
|---|---|---|
| A | comparison of two proxies in the zipper join | `join-2-large-large` |
| B | `IndexNestedLoopJoin::matchLeft` | `minus-join-3-chain-2` |
| C | sort of `IdTable` rows | `join-3-chain-largest-sum-of-join-sizes` |
| D | evaluation of expressions | `filter-few-results` |
| E | `COUNT(DISTINCT)` | `distinct-count-object-low-multiplicity` |
| F | `TransitivePath` | `transitive-path-plus` |
| G | `MultiColumnJoin` | `multicolumn-join-large` |

<!-- queries:begin -->
| Date | Dataset | New | A | B | C | D | E | F | G | Run |
|---|---|---|---|---|---|---|---|---|---|---|
| 2026-12-03 | dblp-large | split | 12.22 | 25.79 | 4.01 | 8.56 | 2.08 | 3.45 | 11.61 | `dblp_2026-12-03_221256` |
| 2026-12-04 | dblp-medium | split | 9.12 | 26.33 | 3.35 | 9.14 | 2.05 | 3.38 | 11.87 | `dblp_2026-12-04_064139` |
| 2026-12-04 | dblp-medium | split16 | 1.08 | 1.30 | 1.83 | 2.23 | 1.15 | 1.13 | 1.07 | `dblp_2026-12-04_141919` |
| 2026-12-06 | scientists | split | 1.47 | 2.18 | 1.63 | 1.64 | 1.12 | 1.64 |  | `scientists_2026-12-06_204706` |
| 2026-12-06 | scientists | split16 | 0.94 | 1.06 | 0.92 | 1.21 | 1.07 | 1.11 |  | `scientists_2026-12-06_204706` |
| 2026-12-06 | olympics | split | 3.41 | 2.79 | 2.82 | 1.92 | 1.29 |  |  | `olympics_2026-12-06_205631` |
| 2026-12-06 | olympics | split16 | 1.01 | 0.89 | 1.02 | 1.10 | 1.05 |  |  | `olympics_2026-12-06_205631` |
| 2026-12-06 | dblp-part | split | 9.36 | 1.06 | 1.02 | 8.20 | 2.69 | 1.02 | 12.15 | `dblp_2026-12-06_210615` |
| 2026-12-06 | dblp-part | split16 | 1.10 | 1.47 | 1.05 | 2.10 | 1.16 | 1.11 | 1.24 | `dblp_2026-12-06_210615` |
| 2026-12-06 | dblp-large | split | 12.40 | 26.04 | 3.59 | 8.64 | 2.03 | 3.22 | 11.22 | `dblp_2026-12-06_221550` |
| 2026-12-06 | dblp-large | split16 | 0.99 | 1.28 | 1.28 | 2.19 | 1.49 | 1.08 | 1.31 | `dblp_2026-12-06_221550` |
| 2026-12-07 | dblp-medium | split | 10.88 | 26.10 | 5.50 | 8.72 | 2.13 | 3.50 | 10.34 | `dblp_2026-12-07_053913` |
| 2026-12-07 | dblp-medium | splitp0 | 1.35 | 1.41 | 1.62 | 8.77 | 2.12 | 1.52 | 2.43 | `dblp_2026-12-07_053913` |
| 2026-12-08 | dblp-medium | split | 10.29 | 40.94 | 5.27 | 8.94 | 2.10 | 3.43 | 10.64 | `dblp_2026-12-08_210803` |
| 2026-12-08 | dblp-medium | splitcmp | 1.12 | 1.21 | 1.18 | 7.91 | 4.01 | 1.64 | 1.08 | `dblp_2026-12-08_210803` |
| 2026-12-08 | dblp-medium | splitmixin | 10.59 | 41.07 | 5.34 | 8.89 | 2.17 | 3.45 | 9.69 | `dblp_2026-12-08_210803` |
| 2026-12-08 | dblp-medium | splitmerged | 1.07 | 1.39 | 1.06 | 7.86 | 3.93 | 1.66 | 1.09 | `dblp_2026-12-08_210803` |
| 2026-12-09 | dblp-medium | splitcmpnoinl | 1.22 | 1.20 | 1.18 | 8.94 | 2.07 | 1.52 | 1.06 | `dblp_2026-12-09_021015` |
<!-- queries:end -->

## 5. Runs without a row

The runs in `runs/aborted/` (2026-12-02 to 2026-12-06, all on `dblp-large`) did not finish, so they have no row. Most of them I made while I searched for the memory settings: with `--memory 6g` and `9g` the server was killed or the queries hit the memory limit of QLever, and with `--memory-for-queries 11G` split still failed, because `distinct-count-object-high-multiplicity` needs 8.6 GB in split and 4.6 GB in legacy. The last one (`dblp_2026-12-06_214051`) is the index of split16 that failed with 3G of sort memory. The run `dblp_2026-12-03_103507` built the indexes of `dblp-large` that the run of 2026-12-03 reused.
