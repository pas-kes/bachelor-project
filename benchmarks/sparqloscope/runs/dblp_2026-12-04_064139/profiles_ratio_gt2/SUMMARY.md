# Profiles of the Sparqloscope queries with a ratio above 2 (2026-12-04)

I profiled the 53 queries that are more than 2 times as slow in split as in legacy on dblp-medium or dblp-large (run `dblp_2026-12-04_064139`). Setup: dblp-medium, the images of master d002d306 (GCC 13, Release), a throwaway container per build with the settings of the benchmark (14g, 4 CPUs, 12G for queries, kernel bug workaround off) and `--privileged` for `perf`. Per query one warm run, then `perf record -e cpu-clock -F 199 --call-graph dwarf` while the query runs repeatedly until about 3 s are sampled. Per query and build the folder has the flat report (`*-flat.txt`, self time), the inclusive report (`*-inclusive.txt`) and the runtime tree of QLever (`*-tree.json`). The scripts are `benchmarks/scripts/profile_sparqloscope.py` (with `--queries queries_gt2.txt`) and `benchmarks/scripts/summarize_profiles.py`.

The plan is the same in both builds for 52 of the 53 queries, and the one exception (G) is a tie of the planner that is decided at random, so the extra time comes from the operations themselves. I put every query into the group of its main cause. Many queries have a second cause from another group (for example the chain queries also spend time in the joins of group A).

| Group | Main cause | Queries | Extra time of split, sum over the queries |
|---|---|---|---|
| A | comparison of two proxies in the zipper join | 22 | 109 s |
| B | `IndexNestedLoopJoin::matchLeft` | 5 | 337 s |
| C | sort of `IdTable` rows | 5 | 25 s |
| D | evaluation of expressions | 15 | 31 s |
| E | `COUNT(DISTINCT)` | 2 | 4 s |
| F | `TransitivePath` | 3 | 1 s |
| G | `MultiColumnJoin` | 1 | 20 s |

## A. Comparison of two proxies in the zipper join

Queries: `join-2-large-large`, `join-2-largest-result`, `join-2-large-large-with-large-result`, `join-3-star-largest-sum-of-join-sizes`, `optional-join-large-large`, `optional-join-2-large-large-with-large-result`, `optional-join-3-star-1`, `optional-join-3-star-2`, `minus-join-large-large`, `minus-join-2-large-large-with-large-result`, `minus-join-3-star-1`, `minus-join-3-star-2`, `exists-join-3-star-1`, `exists-join-3-star-2`, `union-constraint-from-star`, `union-constraint-small-join`, `union-constraint-large-join`, `distinct-count-object-wrong-sort-order`, `exists-join-small-large`, `exists-join-2-large-large-with-large-result`, `exists-join-2-large-large-with-small-join-result-1` and `-2`.

In the joins (`Join`, `OptionalJoin`, `Minus`) 50 to 80 % of the time is in `operator<=>(BasicIdRefWithRestrictedAccess<true>, BasicIdRefWithRestrictedAccess<true>)`, called from `zipperJoinWithUndef`. GCC does not inline it, so every comparison of the join is a function call that first builds two `Id`s from the arrays. The operator is the C++20 branch in `IdRef.h` (lines 287 to 297), a plain `auto` friend that calls `compareThreeWay` of the proxy, which is not always inlined either. So the always inlined common case of `Id::compareThreeWay` does not help here. In legacy the same join spends about 20 % in `IdBase::compareThreeWay`. The `ExistsJoin` queries call the out-of-line `BasicIdRefWithRestrictedAccess<true>::compareThreeWay(const Id&)` from `LazyExistsJoinImpl::get()` instead.

## B. `IndexNestedLoopJoin::matchLeft`

Queries: `minus-join-3-chain-1`, `minus-join-3-chain-2`, `exists-join-3-chain-1`, `exists-join-3-chain-2`, `optional-join-3-chain-2`.

The same cause as in point 1.9 of `TODO_id_refactor_performance.md`: `equal_range` of a proxy in a split column, with the comparison inlined, but every operand is built as a 16-byte `Id` on the stack and copied several times. 66 to 97 % of the time is in `matchLeft`. These 5 queries make up most of the extra time of the whole benchmark.

## C. Sort of `IdTable` rows

Queries: `join-3-chain-largest-sum-of-join-sizes`, `optional-join-3-chain-1`, `group-by-count-object-wrong-sort-order`, `group-by-complex-aggregate`, `group-by-count-object-low-multiplicity`.

The operation `Sort` is about 10 times as slow (for example 2723 ms instead of 286 ms in `join-3-chain-largest-sum-of-join-sizes`). The time is in `IdTableUtils::sort` and in `blockSort::detail::isSorted`, both compare rows of proxies. In `group-by-count-object-low-multiplicity` also `CompressedRelationReader::getDistinctColIdsAndCounts` with `isSameId` (40 %) and the `OrderBy`. This is point 1.2 and 1.4 of the TODO list.

## D. Evaluation of expressions

Queries: `filter-few-results`, `filter-many-results`, `union-constraint-filter-restrictive` (all `FILTER(?s = ?o)` or `!=`), `group-by-implicit-numeric-sum`, `-min`, `-max`, `group-by-implicit-string-min`, `-max`, `numeric-greater`, `numeric-filter-bin-search-fifty-fifty`, `-seventy-thirty`, `number-of-literals`, `number-of-blank-nodes`, `exists-join-large-small`, `exists-join-large-large`.

The time is in the `std::visit` of the expression results (`variant` with `VectorWithMemoryLimit<Id>`, 16 bytes per entry), in `std::vector<SplitLayoutId>::emplace_back`, in `compareIdsImpl` and in the value getters (`NumericValueGetter`, `IsValidValueGetter`, `IsSomethingValueGetter`, `EffectiveBooleanValueGetter`, `OrderByComparator::getTermKind`), which all take a `SplitLayoutId`. The two `exists-join` queries are in this group because most of their extra time is in the `Filter EXISTS` (the `EffectiveBooleanValueGetter`), not in the join. This is point 1.5 and 2.5 of the TODO list.

## E. `COUNT(DISTINCT)`

Queries: `distinct-count-object-high-multiplicity`, `distinct-count-object-low-multiplicity`.

About 70 % in `getUniqueElements`: a `remove_if_view` over a `transform_view` of a split column, which builds an `Id` per entry and puts it into a hash set with 16-byte keys. The high multiplicity query is also the one that needs 8.6 GB instead of 4.6 GB on dblp-large (point 2.6).

## F. `TransitivePath`

Queries: `transitive-path-plus`, `transitive-path-small-join-and-plus`, `transitive-path-large-join-and-plus`.

About 55 % in `std::ranges::equal_range` over a split column (not inlined, called per node), and 13 to 20 % in the `std::unordered_set<SplitLayoutId>` with `AbslHashValue` of 16-byte keys.

## G. `MultiColumnJoin`

Query: `multicolumn-join-large`.

The time is in `std::ranges::lexicographical_compare` over row references of proxies (75 %), the `MultiColumnJoin` takes 21.7 s instead of 1.5 s. So it is the same kind of cause as A, only for rows instead of single `Id`s.

In the profiled run split used another plan than legacy (two scans of `POS` joined on `?o ?s` instead of two scans of `PSO` joined on `?s ?o`). That is not a difference of the layouts. Both plans have exactly the same estimated cost (305576451) and the same multiplicities, only swapped. `QueryPlanner::merge` puts the candidates into an `ad_utility::HashMap<std::string, SubtreePlanVec>` keyed by the sort order, and `findCheapestExecutionTree` takes the first plan with the minimal cost (`min_element`). The order of the plans is the iteration order of the hash map, which is a `boost::unordered_flat_map` with `absl::Hash`, and `absl::Hash` takes the address of a global variable as its seed (`MixingHashState::Seed()`), which changes with every start of the process (ASLR). So on a tie the plan is chosen at random per server start. I checked it with 5 restarts per build: legacy took `PSO` 5 times, split took `PSO` 4 times and `POS` once. The time of split is the same for both plans (20.6 to 21.4 s), so the plan does not explain the factor.
