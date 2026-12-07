# Report: a 64-bit payload for the `Id` of QLever (status of 2026-12-07)

This report sums up my bachelor project: the problem, the ways to solve it, my approach, the pitfalls, how my plan changed and what the result is. The details are in the plan (`../plan/PLAN_split_layout_id.md`), the open points (`../plan/TODO_id_refactor_performance.md`), the protocols and the raw data in `../benchmarks/`.

## 1. The problem

QLever stores every value of a query result and of the index as an `Id`. An `Id` is one 64-bit word: the upper 4 bits hold the datatype (`Int`, `Double`, `VocabIndex`, `LocalVocabIndex`, `Date`, `GeoPoint`, ...), the lower 60 bits the value. This is compact and fast. A column of an `IdTable` is a plain array of `Id`s, and comparing two `Id`s is mostly comparing two integers. The price is that every value only has 60 bits:

- Integers outside of `[-2^59, 2^59)` cannot be stored inline.
- Doubles lose the lowest 4 bits of the mantissa. Two doubles that differ only there get the same `Id`, so `DISTINCT`, `GROUP BY` and joins can merge different values. On Wikidata this changes 262 triples.
- All indexes (vocabulary, blank nodes, local vocabulary) are limited to 2^60, and every encoding in the payload (encoded IRIs, dates, geo points) has to fit into 60 bits.

The goal of my project is an `Id` with a full 64-bit payload and the datatype in its own byte. The new class itself is not the hard part. QLever has grown for years with the assumption that an `Id` is one 64-bit word: `getBits()` as a hash or sort key, `sizeof(Id) == 8` in memory estimates and file formats, 60 bits in encodings, `Id&` in generic code. And QLever is developed actively by several people, so a change that touches everything at once is hard to review and to keep up to date.

## 2. How others solve this

For the value itself there are three common representations:

- The type tag in spare bits of the value (pointer tagging, NaN boxing, the 64-bit node ids of Jena TDB). Compact and fast, but the payload is always smaller than 64 bits. That is the current `Id`.
- A separate tag field (a tagged union). The payload is complete, but with alignment a value has 16 bytes. For QLever this is the new `SplitLayoutId` as a single value.
- A structure of arrays: tags and payloads in two arrays, like column stores and Apache Arrow do. A column needs 9 bytes per entry, but `column[i]` cannot return a real reference any more, only a proxy, like `std::vector<bool>`. For QLever these are the split columns.

So I use a separate tag for single values and a structure of arrays for columns.

For changing a central type in a large code base, a big rewrite on one branch gives one huge PR that nobody can review. That was my first approach (section 5). The alternative is branch by abstraction: introduce an abstraction, build the new implementation behind it, switch. Every step is a small PR that keeps master green. In QLever the switch has to be at compile time, because the `Id` decides `sizeof`, templates and the layout of the columns, and the old `Id` stays as a second configuration.

The problems of proxy references are well known from `std::vector<bool>` and the ranges library: code with `T&` does not compile, `auto x = *it` copies the proxy and still writes to the original, pointers to members do not work, `std::tie` cannot bind to it. The usual answers are `decltype(auto)`, `auto&&` or the value type, ADL `swap` and a proxy whose assignment writes through. Most of my preparation PRs are exactly these changes.

## 3. My approach

The `SplitLayoutId` lives next to the folded `Id` in `src/engine/idTable/splitLayout/`. The CMake option `USE_SPLIT_LAYOUT` chooses at build time which class `Id` is. Both classes share the common base `IdBase`, so the tests of the shared API run for both. The work is cut into phases of small PRs:

- A, preparation on master: generic code that works with proxy elements.
- B, the new `Id` and its column types (`IdColumnVector`, `IdRef`).
- C, existing code that no longer assumes 8 bytes or 60 bits.
- D, the integration behind the option, a CI job with it, and the split columns in `IdTable` (D1).
- E, the index format: the index records its layout, single `Id`s with 9 bytes on disk, a converter.
- F, the decision about the default.
- P, the performance of the split layout.

Two rules hold for every PR: with the option off nothing changes, neither the behaviour nor the speed, and with the option on the new `Id` uses its full range from the start.

## 4. Pitfalls

Most of the problems I expected showed up, and some more:

- Proxies in generic code. Pointers to members like `&Id::isUndefined` became lambdas (#3460), `T&` in the element access became `decltype(auto)` (#3578). `std::tie` on table rows needs lvalues, so I wrote `ad_utility::tie`, which keeps lvalues as references and stores proxies by value, with a trait `qlever::isProxy` that a proxy type has to opt in to (#3577). A copy of a proxy still writes to the column, so the columns return a restricted reference that can only be assigned as an rvalue (#3721). `ql::ranges::for_each` also calls the function with an `Id&`, which needed a constructor of `IdRef` from `SplitLayoutId&`.
- `getBits()` as an integer. With the split `Id` it returns a struct, so `getBits() + 1`, hashes of the bits and raw writes of the bits broke (#3776, #3797).
- Fixed 60 bits and 8 bytes. The marker bit of the split vocabulary, the cells of the geo grid, the number of blocks of the `BlankNodeManager` and several tests assumed 60 bits, memory estimates and tests assumed 8 bytes per `Id` (#3792, #3793, #3796, #3869).
- Different results by design. Tests that relied on the rounding of doubles had to hold for both `Id`s (#3798).
- The index format. `Id`s were written raw with `sizeof(Id) == 8` at several places. Columns are written as two compressed arrays since #3880, single `Id`s with 9 bytes come with #4020, and the layout of an index is checked with #4069.
- Master moves fast. New code keeps adding the old assumptions, for example `SegmentLocalId` with 4 bits above a 60-bit vocabulary index. That is why vocabulary indexes still have 60 bits in both layouts.
- A wrong macro name. Early commits of D1 used a macro that no longer existed after a rename. Their `#ifdef`s had no effect, and the split build was green for the wrong reason until I noticed it.
- Measuring. QLever caches small results even with a cache size of 0, so my first runs measured cache hits. On my Mac with Apple Clang the split layout looked 12 % slower, in Docker with GCC 13 it is 2.9 times as slow, because GCC does not inline the comparisons of the proxies (section 6).
- The reviews. Many review comments were about incomplete sweeps (a pattern fixed in some places but not all), duplicated code and changes that did not belong to the PR. Since then I build every PR in both layouts, search the whole code for the pattern and review my own diff before I open a PR.

## 5. How the plan changed

- My first approach (#3442) changed `ValueId` in place, with a converter, the split columns and some optimizations on one branch. It worked, but was far too big to review. Its documentation is in `../archive/old-in-place-refactor/`. The column aliases and the lambdas became the first two PRs of the new plan.
- The new plan (2026-10-02) builds the new `Id` next to the old one. Instead of renaming the 829 uses of `ValueId`, the folded class moved into its own namespace and `ValueId` became an alias of `Id` (#3646).
- In the review of #3862 Johannes asked for a common CRTP base instead of a copy of `ValueId`. This became `IdBase`.
- D1 was first one local branch with 52 files and became seven PRs that build on each other, each green in both layouts. The switch itself (D1f, #3947) was the last and smallest one.
- E1 first wrote an entry into `meta-data.json` (#4021). The final version is a flag in the index format version (#4069), which needs no new entry.
- The converter of existing indexes (E3) is built in a first version but postponed, Johannes wants to look at it when the split layout is less experimental.
- Since 2026-12-03 the main measurement is Sparqloscope in Docker instead of my own queries on the Mac, and the order of the performance work follows its profiles.

## 6. Results

### 6.1 Correctness

With the option on, QLever builds, passes the whole test suite and gives the same result sizes on all 105 Sparqloscope queries and my own queries. With the option off nothing changes, also not the speed (micro benchmarks 0.99 to 1.03, end-to-end 0.99 to 1.00). A CI job builds and tests with the option on every PR.

### 6.2 Memory

A split column needs 9 instead of 8 bytes per entry, 12.5 % more. In the Sparqloscope runs the peak memory of the server is 1.3 times that of legacy (dblp-medium and dblp-large), the index is 1 % bigger and the index build needs 1.1 times the memory on dblp-medium. Single `Id`s outside of columns (rows, hash maps, expression results) have 16 bytes, which is why some queries need much more: `distinct-count-object-high-multiplicity` needs 8.6 GB in split and 4.6 GB in legacy.

### 6.3 Query time

| Data set (Sparqloscope, Docker, GCC 13) | split/legacy | split16/legacy | P0/legacy |
|---|---|---|---|
| scientists (0.37 M triples) | 1.29 | 1.06 | |
| Olympics (1.78 M triples) | 1.63 | 1.04 | |
| part of DBLP (116 M triples) | 2.24 | 1.19 | |
| dblp-medium (609 M triples) | 2.87 | 1.25 | 1.62 |
| dblp-large (1.3 B triples) | 2.78 to 2.90 | 1.28 | |

The numbers are the geometric mean over all queries of the median over three rounds (`../benchmarks/sparqloscope/RESULTS_sparqloscope.md`). split16 is the split `Id` in plain columns of 16-byte `Id`s, without proxies. It is much closer to legacy, so most of the cost does not come from the bigger values but from the proxies of the split columns.

The profiles of the queries above 2 (dblp-medium) put 446 of their 527 s of extra time into comparisons of two proxies: the zipper join and `IndexNestedLoopJoin::matchLeft` (`minus-join-3-chain-2` is 26 times as slow). A proxy builds a 16-byte `Id` from the two arrays for every comparison. Apple Clang inlines this and keeps the `Id` in registers, GCC 13 does not, and even when it is forced inline it keeps the `Id` on the stack. That is why my Mac showed only 12 % on the full DBLP. The experiment P0 compares the datatype byte and the payload of the proxies directly and brings dblp-medium from 2.87 to 1.62. What is left is mainly the evaluation of expressions with 16-byte `Id`s, `COUNT(DISTINCT)` and the sort of rows of proxies (point 1.10 of the TODO list).

### 6.4 Index build

The index build of split takes 2.0 times as long on dblp-medium and 1.9 times on dblp-large (`../benchmarks/sparqloscope/RESOURCES_sparqloscope.md`). The four permutation phases carry almost 80 % of the extra time. A profile on 5 million triples shows that it comes from sorting rows of split columns: every swap of a row touches 8 arrays instead of one row, and the comparator builds an `Id` from both arrays for every cell (point 1.12 of the TODO list). P0 does not change this.

## 7. Where I am

| Phase | State |
|---|---|
| A, preparation | done |
| B, the new `Id` | done (#3862) |
| C, code independent of the `Id` | done |
| D, integration | done, split columns since #3947. The split layout in more CI configurations is open (#4068, #4084) |
| E, index format | layout check #4069 and 9-byte `Id`s #4020 open, converter E3 postponed, open decisions in `../plan/DECISIONS_index_format.md` |
| F, default | legacy stays the default until the split layout is fast enough |
| P, performance | inlining of the comparison merged (#4065), P0 as an experiment, the rest is the topic of my bachelor thesis |

42 pull requests, 31 merged, 5 open (one of them a draft), 6 closed and replaced. The list is in `../README.md`.

The split layout works and is on master. What is left is mainly speed: the comparisons of proxies (P0, as a PR next), the copy of columns (P1), the sort (P2), the expressions (P4, P6) and the index build (P5). The order and the reasons are in section 4 P of the plan.
