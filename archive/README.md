# Archive

Things that are superseded but that the protocols still refer to. Not maintained.

| Folder | What it is |
|---|---|
| `old-in-place-refactor/` | my first approach: `ValueId` changed in place on the branch `refactor/create_64bit_id_type` (#3442), with split columns and some optimizations on top. Replaced by the new `Id` next to the old one in small PRs. `phase-1-documentation-code-specific-places.md` still explains the idea of the proxy `IdRef` well |
| `evaluation-2026-11/` | the evaluation of all measurements up to 2026-11-30 (my Mac, Apple Clang, my own queries) with its figures and the scripts that drew them, and the benchmark plan of that time. The numbers of the report come from Sparqloscope now |
| `old-benchmark-scripts/` | the A/B runners of the runs up to 2026-11-28 (scientists, Olympics, part and full DBLP), their query lists and index settings, and the `common.py` they use. The protocols in `../benchmarks/end-to-end/` and `../benchmarks/micro/` were made with them |
