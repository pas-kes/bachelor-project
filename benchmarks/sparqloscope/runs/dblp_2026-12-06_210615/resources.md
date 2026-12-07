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
