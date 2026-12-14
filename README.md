# Bachelor project: a 64-bit payload for the `Id` of QLever

[QLever](https://github.com/ad-freiburg/qlever) stores every value of its index and of a query result as an `Id`, one 64-bit word with 4 bits for the datatype and 60 bits for the value. So integers only have 60 bits, doubles lose 4 bits of precision, and every index and encoding is limited to 60 bits. In my bachelor project I added a second `Id` to QLever, the `SplitLayoutId`, with a full 64-bit payload and the datatype in its own byte. It is chosen at build time with the CMake option `USE_SPLIT_LAYOUT`. The columns of an `IdTable` then store payloads and datatypes in two arrays (split columns, 9 instead of 8 bytes per entry). Everything went into QLever as small pull requests, and with the option off nothing changes.

This repository has my documentation: the report, the plan, the open points and all measurements with their raw data.

## Status (2026-12-07)

- 42 pull requests in `ad-freiburg/qlever`, 31 merged. The new `Id`, the split columns and a CI job with the option are on master. Open are the layout as a flag in the index format version (#4069), single `Id`s with 9 bytes on disk (#4020), a fix of the C++17 build (#4084), a test PR with the sanitizers (#4068, not for merging) and the 64-bit `GeoPoint` as a draft (#3894).
- With the option on, QLever builds, passes all tests and gives the same results. It is correct, but slower. In my main measurement (Sparqloscope on DBLP, 105 queries, Docker with GCC 13) split is 2.9 times as slow as legacy in the geometric mean, the index build takes 2 times as long and the server needs 1.3 times the memory. Hannah measured 3.8 times on Wikidata.
- Most of the extra query time comes from comparisons of the proxies of split columns, not from the layout itself: with 16-byte `Id`s in plain columns split is only 1.25 times as slow. A first fix (P0, comparing datatype and payload directly) brings the geometric mean from 2.87 to 1.62. Making the split layout fast is the topic of my bachelor thesis, which continues the plan, the open points and the main table in [pas-kes/bachelor-thesis](https://github.com/pas-kes/bachelor-thesis). New results, among them P0 as PR #4142, are only documented there.
- A converter of existing indexes to the split layout (E3) is postponed until the split layout is less experimental.

## What to read

| File | What it gives |
|---|---|
| `reports/REPORT_64bit_id.md` | the whole project in one document: the problem, the options, my approach, the pitfalls, how the plan changed, the results |
| `benchmarks/sparqloscope/RESULTS_sparqloscope.md` | the main table of split against legacy, one row per change |
| `benchmarks/sparqloscope/RESOURCES_sparqloscope.md` | index build per phase, memory and index size of the same runs |
| `plan/PLAN_split_layout_id.md` | the phases A to F and P with all pull requests and the next steps |
| `plan/TODO_id_refactor_performance.md` | the open points, each with the next step |
| `plan/DECISIONS_index_format.md` | the open decisions about the index format of the split layout |
| `benchmarks/README.md` | the benchmarks and how to reproduce a row of the main table |

## Folders

| Folder | Content |
|---|---|
| `reports/` | the report |
| `plan/` | plan, open points, decisions about the index format |
| `benchmarks/` | scripts, protocols and raw data of all measurements |
| `protocols/` | protocols that are not benchmarks (audit of the code, design questions) |
| `archive/` | my first approach, the runners and the evaluation of November, not maintained |

## Terms

- Folded or legacy `Id`: `foldedValueId::ValueId`, one 64-bit word with 4 bits datatype and 60 bits payload.
- Split `Id`: `SplitLayoutId`, a 64-bit payload and one byte for the datatype, 16 bytes in memory because of the padding, 9 bytes on disk.
- `Id` and `ValueId`: aliases of the `Id` of the current build, chosen by `USE_SPLIT_LAYOUT`. `IdBase` is the common base class of both.
- Split columns: with the option, a column of an `IdTable` is an `IdColumnVector` with one array of payloads and one of datatypes. Its elements are proxies (`IdRef`), not `Id&`.
- split16: an experiment, the split `Id` in plain `std::vector<Id>` columns (16 bytes per entry, no proxies).
- The phases A to F and P and names like D1f or P0 are the steps of `plan/PLAN_split_layout_id.md`.

## Protocols

| Date | Protocol | Short answer |
|---|---|---|
| 2026-10-06 | `benchmarks/end-to-end/PROTOCOL_benchmark_baseline_2026-10-06.md` | A/B runners without cache, noise of about 10 % per query on scientists, the first prep PRs cost nothing |
| 2026-10-08 | `benchmarks/micro/PROTOCOL_tie_vs_array_2026-10-08.md` | `std::tie` or `std::array` for row comparisons only depends on the inlining of `compareThreeWay` |
| 2026-10-18 | `protocols/PROTOCOL_idref_from_id_2026-10-18.md` | `ql::ranges::for_each` also passes an `Id&`, solved by a constructor of `IdRef` from `SplitLayoutId&` |
| 2026-11-01 | `protocols/PROTOCOL_geopoint_64bit_2026-11-01.md` | a 64-bit `GeoPoint` works but is not worth it now |
| 2026-11-02 | `protocols/PROTOCOL_audit_id_assumptions_2026-11-02.md` | places that assume 8 bytes or 60 bits without a compile error, one real problem left (the index did not record its layout) |
| 2026-11-19 | `benchmarks/micro/PROTOCOL_idtable_benchmarks_2026-11-19.md` | split columns: expressions faster, merge join 40 % and sort 17 to 35 % slower |
| 2026-11-20 | `benchmarks/micro/PROTOCOL_layout_benchmarks_2026-11-20.md` | column-wise operations faster, row-wise slower, `clone` 4.75 times as slow because of my code |
| 2026-11-20 | `benchmarks/end-to-end/PROTOCOL_end_to_end_benchmarks_2026-11-20.md` | on my Mac 17 to 21 % more server time and 9 to 34 % more server memory, index build 20 % slower |
| 2026-11-20 | `benchmarks/end-to-end/ANALYSIS_query_paths_split_layout_2026-11-20.md` | where the queries lose time: `clone` 44 % of the difference, then `Sort` and the joins |
| 2026-11-24 | `benchmarks/end-to-end/PROTOCOL_full_dblp_benchmark_2026-11-24.md` | full DBLP on my Mac: index build 18 % slower, index 1 % bigger, queries 12 % slower |
| 2026-11-30 | `benchmarks/micro/PROTOCOL_compare_three_way_inline_2026-11-30.md` | always inlining the comparison of `Id`s: folded joins 0.71, split `mergeTriples` 0.80 |
| 2026-12-07 | `benchmarks/micro/PROTOCOL_idref_compare_2026-12-07.md` | comparisons of proxies with GCC 3 to 20 times as fast with P0, Sparqloscope 2.87 to 1.62 |

## Pull requests

All my pull requests in `ad-freiburg/qlever` ([list on GitHub](https://github.com/ad-freiburg/qlever/pulls/pas-kes)), status of 2026-12-07.

| PR | Phase | Title | Status |
|---|---|---|---|
| [#3442](https://github.com/ad-freiburg/qlever/pull/3442) | first approach | Replace 64bit datatype/payload mix with a full 64 bit payload + 8 bit datatype | closed, replaced |
| [#3457](https://github.com/ad-freiburg/qlever/pull/3457) | A1 | Introduce IdColumn/ConstIdColumn as type aliases for ql::span<Id> and span<const Id> | closed, replaced |
| [#3458](https://github.com/ad-freiburg/qlever/pull/3458) | A6 | Replace &Id::method pointer-to-member usages with equivalent lambdas | closed, replaced |
| [#3459](https://github.com/ad-freiburg/qlever/pull/3459) | A1 | Introduce `IdColumnRef` and `ConstIdColumnRef` as aliases for `ql::span<Id>` and `ql::span<const Id>` | merged on 2026-09-27 |
| [#3460](https://github.com/ad-freiburg/qlever/pull/3460) | A6 | Replace pointers-to-member like `&Id::isUndefined` by forwarding lambdas like `Id::isUndefinedL` | merged on 2026-10-07 |
| [#3462](https://github.com/ad-freiburg/qlever/pull/3462) | B0 | Add `IdColumnVector`, `IdColumnRef` and `IdRef` for `Id` columns in the split layout | merged on 2026-10-08 |
| [#3553](https://github.com/ad-freiburg/qlever/pull/3553) | A7 | Introduce `BYTES_PER_ID_COLUMN_ENTRY` for the size of an `IdTable` column entry | merged on 2026-10-16 |
| [#3575](https://github.com/ad-freiburg/qlever/pull/3575) | A3 | Use unqualified `swap()` instead of `std::swap()` in `IdTableRow.h` | closed, replaced |
| [#3576](https://github.com/ad-freiburg/qlever/pull/3576) | A5 | Add the owning alias `IdColumn` and use the column aliases at the remaining column sites | merged on 2026-10-09 |
| [#3577](https://github.com/ad-freiburg/qlever/pull/3577) | A4 | Prepare the row comparisons in `LocatedTriples.cpp` for proxy references instead of `Id&` | merged on 2026-10-23 |
| [#3578](https://github.com/ad-freiburg/qlever/pull/3578) | A2 | Prepare the element access of `IdTable` rows and its users for proxy references instead of `Id&` | merged on 2026-10-16 |
| [#3615](https://github.com/ad-freiburg/qlever/pull/3615) | B1 | Move the `Datatype` enum from `ValueId.h` into its own header `Datatype.h` | merged on 2026-10-09 |
| [#3646](https://github.com/ad-freiburg/qlever/pull/3646) | C7 | Move `ValueId` into the namespace `foldedValueId` and include it only via `Id.h` | merged on 2026-10-10 |
| [#3677](https://github.com/ad-freiburg/qlever/pull/3677) | C1 | Add `getDatatypeBits()` and `getPayloadBits()` to `ValueId` and use them instead of shifting `getBits()` | closed, replaced |
| [#3695](https://github.com/ad-freiburg/qlever/pull/3695) | B3 C1 | Add `getDatatypeBits`, `getPayloadBits` and a matching `fromBits` to `ValueId` and remove the temporary bridge of the split layout | merged on 2026-10-21 |
| [#3719](https://github.com/ad-freiburg/qlever/pull/3719) | C1 C2 | Use type aliases for the payload, datatype and bit representation of an `Id` | merged on 2026-10-23 |
| [#3721](https://github.com/ad-freiburg/qlever/pull/3721) | B9 | Restrict the `IdRef` returned by the split layout columns | merged on 2026-10-23 |
| [#3776](https://github.com/ad-freiburg/qlever/pull/3776) | C8 | Add `ValueId::incremented()` and use it instead of `getBits() + 1` | merged on 2026-10-23 |
| [#3792](https://github.com/ad-freiburg/qlever/pull/3792) | C3 | Derive the marker bits of the split vocabulary and the `isExternal` check from the width of a vocabulary index | merged on 2026-10-31 |
| [#3793](https://github.com/ad-freiburg/qlever/pull/3793) | C3 | Do not assume a 60-bit `Id::maxIndex` in the `BlankNodeManager` and in three tests | merged on 2026-10-27 |
| [#3796](https://github.com/ad-freiburg/qlever/pull/3796) | C6 | Do not assume 8 bytes per `Id` in tests | merged on 2026-10-31 |
| [#3797](https://github.com/ad-freiburg/qlever/pull/3797) | C1 | Do not use the bit representation of an `Id` as a plain integer | merged on 2026-11-04 |
| [#3798](https://github.com/ad-freiburg/qlever/pull/3798) | C3 | Do not rely on the reduced precision of doubles in tests | merged on 2026-10-31 |
| [#3862](https://github.com/ad-freiburg/qlever/pull/3862) | B2-B8 D2 | Add the `SplitLayoutId` behind the CMake variable `USE_SPLIT_LAYOUT` | merged on 2026-11-13 |
| [#3869](https://github.com/ad-freiburg/qlever/pull/3869) | C3 | Take the number of WKT type bits of `GeometryInfo` from `GeoPoint` instead of `ValueId` | merged on 2026-11-06 |
| [#3874](https://github.com/ad-freiburg/qlever/pull/3874) | C9 | Select the version of the binary export by the layout of `Id` | merged on 2026-11-06 |
| [#3880](https://github.com/ad-freiburg/qlever/pull/3880) | C4 C5 | Separate the bytes of `Id` columns on disk from their layout in memory | merged on 2026-11-08 |
| [#3882](https://github.com/ad-freiburg/qlever/pull/3882) | D3 | Add a CI job that builds and tests with `USE_SPLIT_LAYOUT` | merged on 2026-11-14 |
| [#3894](https://github.com/ad-freiburg/qlever/pull/3894) | later | Use 64-bit `GeoPoint`s with the split layout and store the WKT type in its own field | draft |
| [#3942](https://github.com/ad-freiburg/qlever/pull/3942) | D1d-2 | Prepare the joins, the binary export and the relation statistics for split columns in `IdTable` | merged on 2026-11-20 |
| [#3943](https://github.com/ad-freiburg/qlever/pull/3943) | D1c | Prepare the named result cache serialization for split columns in `IdTable` | merged on 2026-11-21 |
| [#3944](https://github.com/ad-freiburg/qlever/pull/3944) | D1b | Prepare `IdRef` and the split column iterator for split columns in `IdTable` | merged on 2026-11-21 |
| [#3945](https://github.com/ad-freiburg/qlever/pull/3945) | D1a | Derive the element and column types of `IdTable` from `ColumnStorageTraits` | merged on 2026-11-21 |
| [#3946](https://github.com/ad-freiburg/qlever/pull/3946) | D1e | Prepare the tests for split columns in `IdTable` | merged on 2026-11-21 |
| [#3947](https://github.com/ad-freiburg/qlever/pull/3947) | D1f | Store the columns of `IdTable` as split columns with `USE_SPLIT_LAYOUT` | merged on 2026-11-28 |
| [#3962](https://github.com/ad-freiburg/qlever/pull/3962) | D1d-1 | Prepare the SPARQL expressions for split columns in `IdTable` | merged on 2026-11-21 |
| [#4020](https://github.com/ad-freiburg/qlever/pull/4020) | E2 | Serialize plain `SplitLayoutId` without its padding | open |
| [#4021](https://github.com/ad-freiburg/qlever/pull/4021) | E1 | Refuse to load an index that was built with the other layout of `Id` | closed, replaced by #4069 |
| [#4065](https://github.com/ad-freiburg/qlever/pull/4065) | P3 | Always inline the common case of `Id::compareThreeWay` and the comparisons of `ad_utility::tie` | merged on 2026-12-02 |
| [#4068](https://github.com/ad-freiburg/qlever/pull/4068) | D7 | Run the sanitizer jobs with the split layout (not for merging) | open, test only |
| [#4069](https://github.com/ad-freiburg/qlever/pull/4069) | E1b | Store the split layout as a flag in the index format version | open |
| [#4084](https://github.com/ad-freiburg/qlever/pull/4084) | D7 | Fix C++17 build and a dangling reference with the split layout | open |
