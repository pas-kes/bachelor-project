| | A-master-folded | B-master-split | D-d1f-split | B-master-split/A-master-folded | D-d1f-split/A-master-folded |
|---|---|---|---|---|---|
| Index build, total | 3:34.8 min | 4:13.7 min | 4:15.9 min | 1.18 | 1.19 |
| Parsing | 1:36.4 min | 1:38.9 min | 1:38.8 min | 1.03 | 1.03 |
| Vocabulary merge | 14.85 s | 15.05 s | 15.42 s | 1.01 | 1.04 |
| Local to global IDs | 13.96 s | 18.54 s | 19.62 s | 1.33 | 1.41 |
| SPO + SOP | 25.79 s | 34.91 s | 37.15 s | 1.35 | 1.44 |
| OSP + OPS | 29.64 s | 40.85 s | 39.35 s | 1.38 | 1.33 |
| Internal PSO + POS | 3.05 s | 3.85 s | 3.82 s | 1.26 | 1.25 |
| PSO + POS | 30.13 s | 39.81 s | 41.39 s | 1.32 | 1.37 |
| Peak memory of qlever-index | 6.81 GB | 7.93 GB | 7.27 GB | 1.16 | 1.07 |
| Index size | 10.238 GB | 10.552 GB | 10.380 GB | 1.03 | 1.01 |
| 48 queries, total of each run | 60.04 / 62.13 / 56.47 s | 64.44 / 66.72 / 62.21 s | 66.56 / 62.31 / 66.63 s | 1.07 | 1.11 |
| First ten queries, total of each run | 20.98 / 20.59 / 16.52 s | 21.24 / 21.43 / 19.04 s | 21.53 / 17.36 / 21.52 s | 1.03 | 1.05 |
| Peak memory of qlever-server | 6.15 GB | 7.04 GB | 7.11 GB | 1.14 | 1.16 |

Triples (SPO): A-master-folded [608894429], B-master-split [608894429], D-d1f-split [608894429]
Queries with different result sizes: none
Queries left out because they failed: 14_multi-column-join-author-stream (A-master-folded, B-master-split, D-d1f-split), 34_group-concat-author-names (A-master-folded, B-master-split, D-d1f-split)
