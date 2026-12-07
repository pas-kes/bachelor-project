# Index build and memory of the Sparqloscope runs

The same rows as the table in Hannah's blog post, for my Sparqloscope runs in Docker (GCC 13 of the QLever image, 14g for the server, 12G for queries, without the kernel bug workaround, so that freed memory goes back to the system). I made it on 2026-12-07 from the logs that QLever writes itself, with `scripts/resources.py`. Runs of `sparqloscope_ab.py` after that write this table into `resources.md` of their run directory.

How to read it:

- The index build per phase comes from the times in the index log, a phase goes from its first line to the first line of the next phase. The peak memory of `qlever-index` is the largest RSS in the resource log of the index build, one sample per second, so very short peaks can be missing. In all builds of DBLP the peak is in `OSP + OPS`.
- The index size counts the files of the index (permutations, vocabulary, metadata) without logs.
- The index of a run is the one in its volume. Some of them were built in an earlier run, the line under each table says when. All of them were built with the same settings, except split16 on dblp-large: it ran out of sort memory with the 3 GB of the Qleverfile and was built with 6 GB, so its peak memory of the index build is not comparable.
- "Queries, total of each round" is the sum of the times of all queries of one round (105 queries, the cache cleared before every query). The ratio compares the sums over all rounds. Failed queries are not in the sum.
- "Peak memory of qlever-server" is the largest RSS of the server during the round, from its start to the last query.
- The memory per query is the largest RSS of the server while the query runs, median over the rounds. For these runs it comes from the resource log of the server, which has only one sample every 2 s. So the tables only have the queries that took long enough to get a sample in every build, and for a short query the value can be lower than its real peak. New runs sample the RSS every 50 ms. All values per query are in `resources_per_query.csv` of the run.
- On dblp-large the index build of split needs less memory than legacy (8.2 against 9.0 GB, both in `OSP + OPS`). I do not know why yet, on dblp-medium it is the other way round (6.3 against 5.6 GB).

## scientists, run `scientists_2026-12-06_204706`

|  | legacy | split | split16 | split/legacy | split16/legacy |
|---|---|---|---|---|---|
| Index build, total | 0.4 s | 0.6 s | 0.4 s | 1.53 | 1.06 |
| Parsing | 0.3 s | 0.3 s | 0.2 s | 0.98 | 0.93 |
| Vocabulary merge | 0.0 s | 0.0 s | 0.0 s | 0.85 | 0.80 |
| Local to global IDs | 0.0 s | 0.0 s | 0.0 s | 2.56 | 1.44 |
| SPO + SOP | 0.0 s | 0.1 s | 0.0 s | 2.27 | 0.89 |
| OSP + OPS | 0.0 s | 0.1 s | 0.0 s | 3.00 | 1.53 |
| Internal PSO + POS | 0.0 s | 0.0 s | 0.0 s | 2.00 | 1.00 |
| PSO + POS | 0.1 s | 0.2 s | 0.1 s | 2.81 | 1.52 |
| Peak memory of qlever-index | ? | ? | ? |  |  |
| Phase of the peak | ? | ? | ? |  |  |
| Index size | 0.01 GB | 0.01 GB | 0.01 GB | 1.063 | 1.077 |
| Queries, total of each round | 2.7 / 2.6 / 2.7 s | 3.2 / 3.1 / 3.1 s | 2.8 / 2.7 / 2.7 s | 1.17 | 1.01 |
| Peak memory of qlever-server, each round | 0.38 / 0.37 / 0.33 GB | 0.36 / 0.35 / 0.34 GB | 0.40 / 0.39 / 0.37 GB | 0.95 | 1.07 |

legacy: legacy d002d306, index built 2026-12-06 20:46; split: split d002d306, index built 2026-12-06 20:46; split16: split d002d306+dirty, index built 2026-12-06 20:46

Memory per query: no query took long enough to get a sample of the resource log of the server (every 2 s) in every build.

## olympics, run `olympics_2026-12-06_205631`

|  | legacy | split | split16 | split/legacy | split16/legacy |
|---|---|---|---|---|---|
| Index build, total | 1.9 s | 3.2 s | 2.3 s | 1.66 | 1.20 |
| Parsing | 1.2 s | 1.2 s | 1.2 s | 0.99 | 0.98 |
| Vocabulary merge | 0.2 s | 0.2 s | 0.2 s | 1.02 | 0.94 |
| Local to global IDs | 0.0 s | 0.2 s | 0.1 s | 4.72 | 1.66 |
| SPO + SOP | 0.2 s | 0.4 s | 0.2 s | 2.79 | 1.50 |
| OSP + OPS | 0.0 s | 0.2 s | 0.2 s | 5.21 | 4.08 |
| Internal PSO + POS | 0.1 s | 0.1 s | 0.1 s | 2.36 | 1.02 |
| PSO + POS | 0.2 s | 0.8 s | 0.4 s | 3.54 | 1.80 |
| Peak memory of qlever-index | 0.46 GB | 0.52 GB | 0.64 GB | 1.12 | 1.39 |
| Phase of the peak | Parsing | SPO + SOP | PSO + POS |  |  |
| Index size | 0.04 GB | 0.04 GB | 0.04 GB | 1.023 | 1.031 |
| Queries, total of each round | 3.0 / 3.0 / 3.0 s | 4.7 / 4.8 / 4.7 s | 3.0 / 3.0 / 3.1 s | 1.59 | 1.03 |
| Peak memory of qlever-server, each round | 0.35 / 0.34 / 0.35 GB | 0.37 / 0.37 / 0.39 GB | 0.41 / 0.37 / 0.40 GB | 1.10 | 1.16 |

legacy: legacy d002d306, index built 2026-12-06 20:46; split: split d002d306, index built 2026-12-06 20:46; split16: split d002d306+dirty, index built 2026-12-06 20:46

Memory per query: no query took long enough to get a sample of the resource log of the server (every 2 s) in every build.

## dblp-part, run `dblp_2026-12-06_210615`

|  | legacy | split | split16 | split/legacy | split16/legacy |
|---|---|---|---|---|---|
| Index build, total | 1:42 min | 3:14 min | 2:28 min | 1.90 | 1.45 |
| Parsing | 46.3 s | 51.8 s | 50.8 s | 1.12 | 1.10 |
| Vocabulary merge | 6.4 s | 7.0 s | 8.7 s | 1.10 | 1.36 |
| Local to global IDs | 7.0 s | 21.1 s | 13.0 s | 3.01 | 1.85 |
| SPO + SOP | 12.9 s | 40.5 s | 23.6 s | 3.14 | 1.83 |
| OSP + OPS | 14.0 s | 38.6 s | 28.1 s | 2.75 | 2.00 |
| Internal PSO + POS | 1.1 s | 2.9 s | 2.5 s | 2.63 | 2.28 |
| PSO + POS | 14.3 s | 31.8 s | 21.7 s | 2.23 | 1.52 |
| Peak memory of qlever-index | 3.22 GB | 3.40 GB | 4.28 GB | 1.06 | 1.33 |
| Phase of the peak | OSP + OPS | OSP + OPS | OSP + OPS |  |  |
| Index size | 2.10 GB | 2.12 GB | 2.16 GB | 1.010 | 1.030 |
| Queries, total of each round | 45.0 / 43.1 / 43.0 s | 82.6 / 81.7 / 80.9 s | 46.2 / 46.2 / 46.0 s | 1.87 | 1.06 |
| Peak memory of qlever-server, each round | 0.96 / 1.11 / 1.06 GB | 1.38 / 1.19 / 1.30 GB | 1.39 / 1.38 / 1.43 GB | 1.25 | 1.29 |

legacy: legacy d002d306, index built 2026-12-06 21:06; split: split d002d306, index built 2026-12-06 21:08; split16: split d002d306+dirty, index built 2026-12-06 21:11

Peak memory of qlever-server during the query in GB, median over the rounds, the 13 largest of 13 queries (resource log of the server, one sample every 2 s, only queries with a sample in every build):

| Query | legacy | split | split16 | split/legacy | split16/legacy |
|---|---|---|---|---|---|
| group-by-string-groupconcat | 0.88 | 1.30 | 1.39 | 1.48 | 1.59 |
| multicolumn-join-large | 0.64 | 0.69 | 0.95 | 1.08 | 1.48 |
| result-size-xlarge | 0.48 | 0.60 | 0.72 | 1.24 | 1.50 |
| regex-3-contains | 0.51 | 0.50 | 0.61 | 0.98 | 1.19 |
| regex-3-fixed | 0.49 | 0.48 | 0.54 | 0.97 | 1.10 |
| regex-3 | 0.37 | 0.45 | 0.48 | 1.21 | 1.30 |
| result-size-large | 0.38 | 0.47 | 0.44 | 1.24 | 1.14 |
| strlen | 0.36 | 0.45 | 0.47 | 1.26 | 1.33 |
| strafter | 0.37 | 0.46 | 0.46 | 1.25 | 1.26 |
| strstarts | 0.36 | 0.39 | 0.46 | 1.08 | 1.26 |
| strends | 0.36 | 0.39 | 0.45 | 1.09 | 1.27 |
| strbefore | 0.36 | 0.45 | 0.44 | 1.25 | 1.22 |
| optional-join-3-star-1 | 0.36 | 0.37 | 0.41 | 1.00 | 1.12 |

## dblp-medium, run `dblp_2026-12-04_141919`

|  | legacy | split16 | split16/legacy |
|---|---|---|---|
| Index build, total | 9:52 min | 12:21 min | 1.25 |
| Parsing | 4:25 min | 4:35 min | 1.04 |
| Vocabulary merge | 54.9 s | 1:05 min | 1.18 |
| Local to global IDs | 34.3 s | 1:03 min | 1.82 |
| SPO + SOP | 1:09 min | 1:56 min | 1.67 |
| OSP + OPS | 1:17 min | 1:53 min | 1.46 |
| Internal PSO + POS | 9.8 s | 12.2 s | 1.25 |
| PSO + POS | 1:22 min | 1:38 min | 1.20 |
| Peak memory of qlever-index | 5.63 GB | 7.87 GB | 1.40 |
| Phase of the peak | OSP + OPS | OSP + OPS |  |
| Index size | 11.00 GB | 11.34 GB | 1.031 |
| Queries, total of each round | 198.8 / 190.6 / 191.6 s | 219.7 / 213.4 / 216.5 s | 1.12 |
| Peak memory of qlever-server, each round | 4.13 / 4.26 / 4.23 GB | 5.57 / 5.62 / 5.72 GB | 1.34 |

legacy: legacy d002d306, index built 2026-12-04 06:41; split16: split d002d306+dirty, index built 2026-12-04 14:37

Peak memory of qlever-server during the query in GB, median over the rounds, the 20 largest of 38 queries (resource log of the server, one sample every 2 s, only queries with a sample in every build):

| Query | legacy | split16 | split16/legacy |
|---|---|---|---|
| group-by-string-groupconcat | 4.12 | 5.55 | 1.35 |
| exists-join-3-chain-2 | 1.47 | 2.79 | 1.90 |
| multicolumn-join-large | 1.57 | 2.77 | 1.77 |
| optional-join-3-chain-1 | 0.68 | 2.63 | 3.85 |
| distinct-count-object-low-multiplicity | 1.83 | 2.20 | 1.21 |
| join-3-chain-largest-sum-of-join-sizes | 0.74 | 1.88 | 2.55 |
| group-by-complex-aggregate | 1.01 | 1.64 | 1.62 |
| group-by-count-object-wrong-sort-order | 1.00 | 1.05 | 1.05 |
| optional-join-3-chain-2 | 0.73 | 1.01 | 1.40 |
| minus-join-3-chain-2 | 0.71 | 0.98 | 1.39 |
| group-by-implicit-string-max | 0.44 | 0.64 | 1.45 |
| exists-join-3-star-1 | 0.47 | 0.60 | 1.29 |
| exists-join-3-star-2 | 0.46 | 0.60 | 1.28 |
| filter-few-results | 0.43 | 0.59 | 1.37 |
| exists-join-3-chain-1 | 0.46 | 0.56 | 1.21 |
| filter-many-results | 0.47 | 0.55 | 1.18 |
| date-year | 0.45 | 0.54 | 1.20 |
| regex-3-contains | 0.46 | 0.52 | 1.14 |
| regex-3-fixed | 0.43 | 0.49 | 1.16 |
| union-constraint-filter-restrictive | 0.45 | 0.49 | 1.10 |

## dblp-medium, run `dblp_2026-12-07_053913`

|  | legacy | split | splitp0 | split/legacy | splitp0/legacy |
|---|---|---|---|---|---|
| Index build, total | 9:52 min | 19:51 min | 19:27 min | 2.01 | 1.97 |
| Parsing | 4:25 min | 5:01 min | 4:49 min | 1.14 | 1.09 |
| Vocabulary merge | 54.9 s | 1:13 min | 1:07 min | 1.33 | 1.23 |
| Local to global IDs | 34.3 s | 1:51 min | 1:50 min | 3.24 | 3.19 |
| SPO + SOP | 1:09 min | 3:51 min | 3:43 min | 3.35 | 3.22 |
| OSP + OPS | 1:17 min | 3:55 min | 3:55 min | 3.03 | 3.04 |
| Internal PSO + POS | 9.8 s | 18.9 s | 20.0 s | 1.93 | 2.04 |
| PSO + POS | 1:22 min | 3:41 min | 3:44 min | 2.71 | 2.74 |
| Peak memory of qlever-index | 5.63 GB | 6.28 GB | 6.55 GB | 1.12 | 1.16 |
| Phase of the peak | OSP + OPS | OSP + OPS | OSP + OPS |  |  |
| Index size | 11.00 GB | 11.15 GB | 11.15 GB | 1.014 | 1.014 |
| Queries, total of each round | 201.8 / 190.3 / 188.8 s | 696.4 / 689.9 / 691.7 s | 266.1 / 258.2 / 258.4 s | 3.58 | 1.35 |
| Peak memory of qlever-server, each round | 4.10 / 4.21 / 4.29 GB | 5.29 / 5.65 / 5.56 GB | 5.52 / 6.00 / 6.19 GB | 1.32 | 1.44 |

legacy: legacy d002d306, index built 2026-12-04 06:41; split: split d002d306, index built 2026-12-04 06:51; splitp0: split d002d306+dirty, index built 2026-12-07 05:56

Peak memory of qlever-server during the query in GB, median over the rounds, the 20 largest of 36 queries (resource log of the server, one sample every 2 s, only queries with a sample in every build):

| Query | legacy | split | splitp0 | split/legacy | splitp0/legacy |
|---|---|---|---|---|---|
| group-by-string-groupconcat | 4.10 | 5.40 | 5.95 | 1.32 | 1.45 |
| distinct-count-object-low-multiplicity | 1.81 | 2.93 | 2.27 | 1.62 | 1.25 |
| distinct-count-object-high-multiplicity | 2.12 | 2.91 | 2.76 | 1.37 | 1.30 |
| multicolumn-join-large | 1.70 | 2.07 | 1.99 | 1.22 | 1.17 |
| optional-join-3-chain-1 | 1.01 | 1.63 | 1.37 | 1.61 | 1.35 |
| exists-join-3-chain-2 | 1.57 | 1.62 | 1.61 | 1.03 | 1.03 |
| join-3-chain-largest-sum-of-join-sizes | 0.93 | 1.61 | 1.29 | 1.72 | 1.38 |
| group-by-count-object-wrong-sort-order | 1.51 | 1.23 | 0.94 | 0.81 | 0.62 |
| optional-join-3-chain-2 | 0.71 | 0.76 | 0.77 | 1.06 | 1.07 |
| minus-join-3-chain-2 | 0.65 | 0.75 | 0.75 | 1.15 | 1.16 |
| exists-join-3-star-1 | 0.45 | 0.53 | 0.49 | 1.18 | 1.10 |
| exists-join-3-star-2 | 0.48 | 0.51 | 0.49 | 1.07 | 1.02 |
| exists-join-large-large | 0.48 | 0.49 | 0.45 | 1.02 | 0.93 |
| exists-join-3-chain-1 | 0.46 | 0.48 | 0.48 | 1.06 | 1.06 |
| filter-many-results | 0.48 | 0.40 | 0.38 | 0.83 | 0.79 |
| regex-3-contains | 0.47 | 0.44 | 0.41 | 0.94 | 0.88 |
| minus-join-3-star-1 | 0.40 | 0.44 | 0.45 | 1.10 | 1.13 |
| filter-few-results | 0.45 | 0.44 | 0.41 | 0.97 | 0.91 |
| union-constraint-filter-restrictive | 0.43 | 0.40 | 0.45 | 0.92 | 1.04 |
| minus-join-3-chain-1 | 0.44 | 0.44 | 0.44 | 1.02 | 1.01 |

## dblp-large, run `dblp_2026-12-06_221550`

|  | legacy | split | split16 | split/legacy | split16/legacy |
|---|---|---|---|---|---|
| Index build, total | 35:11 min | 1:07:17 h | 58:05 min | 1.91 | 1.65 |
| Parsing | 17:32 min | 19:44 min | 19:12 min | 1.13 | 1.09 |
| Vocabulary merge | 4:28 min | 5:19 min | 7:44 min | 1.19 | 1.74 |
| Local to global IDs | 1:47 min | 5:23 min | 5:02 min | 3.01 | 2.81 |
| SPO + SOP | 3:41 min | 11:43 min | 8:38 min | 3.18 | 2.34 |
| OSP + OPS | 3:53 min | 15:21 min | 7:46 min | 3.95 | 2.00 |
| Internal PSO + POS | 40.0 s | 1:16 min | 1:04 min | 1.90 | 1.60 |
| PSO + POS | 3:09 min | 8:29 min | 8:39 min | 2.69 | 2.75 |
| Peak memory of qlever-index | 9.00 GB | 8.19 GB | 12.53 GB | 0.91 | 1.39 |
| Phase of the peak | OSP + OPS | OSP + OPS | OSP + OPS |  |  |
| Index size | 30.50 GB | 30.76 GB | 31.21 GB | 1.008 | 1.023 |
| Queries, total of each round | 358.4 / 333.5 / 334.1 s | 926.4 / 905.1 / 896.5 s | 395.2 / 375.9 / 379.4 s | 2.66 | 1.12 |
| Peak memory of qlever-server, each round | 4.38 / 4.50 / 4.38 GB | 5.71 / 5.70 / 5.89 GB | 6.54 / 6.76 / 6.86 GB | 1.31 | 1.53 |

legacy: legacy d002d306, index built 2026-12-03 10:35; split: split d002d306, index built 2026-12-03 11:10; split16: split d002d306+dirty, index built 2026-12-06 22:15; failed queries summed over the rounds, not in the totals: split16 3

Peak memory of qlever-server during the query in GB, median over the rounds, the 20 largest of 39 queries (resource log of the server, one sample every 2 s, only queries with a sample in every build):

| Query | legacy | split | split16 | split/legacy | split16/legacy |
|---|---|---|---|---|---|
| distinct-count-object-high-multiplicity | 4.44 | 4.96 | 6.76 | 1.12 | 1.52 |
| group-by-string-groupconcat | 4.21 | 5.70 | 5.70 | 1.36 | 1.36 |
| distinct-count-object-low-multiplicity | 2.07 | 2.49 | 2.76 | 1.20 | 1.34 |
| exists-join-3-chain-2 | 1.52 | 1.82 | 2.73 | 1.19 | 1.79 |
| multicolumn-join-large | 1.89 | 2.12 | 2.58 | 1.12 | 1.36 |
| join-3-chain-largest-sum-of-join-sizes | 0.94 | 1.67 | 2.07 | 1.78 | 2.20 |
| optional-join-3-chain-1 | 1.09 | 1.71 | 1.79 | 1.58 | 1.65 |
| group-by-complex-aggregate | 0.86 | 1.59 | 1.02 | 1.84 | 1.17 |
| optional-join-3-chain-2 | 0.76 | 0.83 | 1.08 | 1.09 | 1.42 |
| minus-join-3-chain-2 | 0.74 | 0.80 | 1.07 | 1.08 | 1.44 |
| exists-join-large-large | 0.53 | 0.54 | 0.67 | 1.01 | 1.26 |
| exists-join-3-star-1 | 0.55 | 0.56 | 0.67 | 1.01 | 1.21 |
| exists-join-3-chain-1 | 0.53 | 0.53 | 0.66 | 0.99 | 1.23 |
| exists-join-3-star-2 | 0.55 | 0.54 | 0.65 | 0.98 | 1.18 |
| filter-few-results | 0.49 | 0.52 | 0.64 | 1.06 | 1.32 |
| filter-many-results | 0.49 | 0.50 | 0.60 | 1.03 | 1.24 |
| union-constraint-filter-restrictive | 0.53 | 0.48 | 0.60 | 0.89 | 1.12 |
| exists-join-large-small | 0.48 | 0.52 | 0.58 | 1.10 | 1.23 |
| regex-3-contains | 0.49 | 0.49 | 0.58 | 1.01 | 1.19 |
| minus-join-3-star-1 | 0.49 | 0.51 | 0.57 | 1.04 | 1.16 |
