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
