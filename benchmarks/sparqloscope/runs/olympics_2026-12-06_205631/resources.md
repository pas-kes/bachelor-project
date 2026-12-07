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
