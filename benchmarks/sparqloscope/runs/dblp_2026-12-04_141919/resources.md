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
