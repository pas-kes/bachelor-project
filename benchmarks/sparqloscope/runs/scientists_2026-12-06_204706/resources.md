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
