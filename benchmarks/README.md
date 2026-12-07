# Benchmarks

All measurements of the split layout: scripts, protocols and the raw data of the runs. Only the ratio split/legacy from the same run says something, absolute times depend on the machine.

| Folder | What it is |
|---|---|
| `sparqloscope/` | my main measurement: [Sparqloscope](https://github.com/ad-freiburg/sparqloscope) on DBLP, 105 queries that cover all features of the engine. `RESULTS_sparqloscope.md` is the main table (one row per change), `RESOURCES_sparqloscope.md` the index build and the memory, `runs/` the raw data |
| `micro/` | protocols of micro benchmarks of single operations (QLever's `benchmark/` framework) and their raw data |
| `end-to-end/` | protocols of my earlier A/B runs on scientists, Olympics and DBLP (index build, memory, own queries), the analysis of where the queries lose time, and the profile of the index build |
| `scripts/` | the scripts of the Sparqloscope runs |
| `dataset/` | the scientists data set of QLever's e2e tests (0.37 million triples) |

The runners of the earlier A/B runs and their query lists are in `../archive/old-benchmark-scripts/`.

## Reproducing a Sparqloscope row

Needed: Docker Desktop with about 15 GB of memory for its VM, the `qlever` tool (`pip install qlever`), a QLever checkout with a real `.git` (not a worktree), and the benchmark file `benchmarks/dblp.benchmark.tsv` of the Sparqloscope repository.

1. Data directory: `sparqloscope/qleverfiles/dblp-medium.Qleverfile` as `Qleverfile` in an empty directory, plus `dblp.ttl` (unpacked from `dblp.ttl.gz` of the DBLP dump, 609 million triples). The other Qleverfiles there are the ones of the other rows.
2. Run (from `benchmarks/`):

```bash
python3 scripts/sparqloscope_ab.py --data-dir <data dir> --benchmark <sparqloscope>/benchmarks/dblp.benchmark.tsv --target legacy=<checkout> --target split=<checkout> --split-layout split --note "<what changed>"
```

The defaults are the fixed conditions of the main table (server container with 14 GB and 4 CPUs, 12 GB for queries, 3 rounds). The first run builds two Docker images (about an hour each) and two indexes (about 10 and 20 minutes for dblp-medium), later runs reuse them. The queries take about an hour per build. The script adds a row to `sparqloscope/history.csv` and writes the tables of `RESULTS_sparqloscope.md` again.

A third `--target` (for example a branch with a fix) gets its own row against the first one from the same rounds.

The evaluation also works without Docker on the raw data in this repository:

```bash
python3 scripts/resources.py sparqloscope/runs/<run>
python3 scripts/sparqloscope_ab.py --render-only
```

## Profiles

`profile_sparqloscope.py` runs given queries under `perf` in a container of the benchmark image on the index volume of a run, `summarize_profiles.py` prints the operations and symbols with the largest difference per query. Both need the images and volumes of a run. The summary of the profiles of all queries above 2 is in `sparqloscope/runs/dblp_2026-12-04_064139/profiles_ratio_gt2/SUMMARY.md`.

```bash
python3 scripts/profile_sparqloscope.py --queries <file with query names> --benchmark <sparqloscope>/benchmarks/dblp.benchmark.tsv --out-dir <out dir> --checkout <checkout>
python3 scripts/summarize_profiles.py <out dir>
```

## Things to know

- QLever keeps small results in its cache even with `--cache-max-size 0B`, so the cache is cleared before every query.
- In the Docker VM QLever never returns freed memory to the system (a workaround for a kernel bug). The runs switch the workaround off, otherwise dblp-large does not fit into 14 GB. The script checks that every query has the same result size in all rounds and builds.
- My Mac with Apple Clang shows much smaller factors than the Docker image with GCC 13 (1.12 against 2.9 on DBLP). The main table uses Docker, because GCC is what the CI and the official image use.
