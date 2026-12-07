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
