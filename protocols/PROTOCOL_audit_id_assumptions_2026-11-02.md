# Protocol: audit of the assumptions about the size of an `Id` (2026-11-02)

Branch `create_64bit_id_split_layout_flag` (on master `fd1586b6`), point C0 of `plan/PLAN_split_layout_id.md`.

C0 was planned as an audit before C1: sort all uses of `getBits()`, `fromBits()`, `Id::T` and `numDataBits` by what they need the bits for. In practice the build with `-DUSE_SPLIT_LAYOUT=ON` found every place that uses `Id::T` as a plain integer, because they do not compile with the struct of the split layout (this gave #3719, #3695 and #3797). What the compiler cannot find are places that compile in both layouts but silently assume 8 bytes per `Id`, 60 payload bits or 4 datatype bits. This audit looks only for those.

Short result:

- The compiler found almost everything. One real problem is left that gives wrong results without an error: the index does not record the layout of the `Id`, so a split build loads a legacy index (and the other way around) and reads every `Id` wrong.
- `EncodedIriManager` takes its width from `Id::numDataBits`, so the split layout encodes IRIs with up to 14 instead of 13 digits. I keep this on purpose, the extra bits cost nothing.
- Some differences are the point of the refactor (full integers and doubles) or its cost (byte limits hold half as many rows with 16-byte columns). They matter for the A/B benchmarks.
- Everything else (hash keys, string keys of the cache, the widths of vocabulary indices, all memory estimates with `BYTES_PER_ID_COLUMN_ENTRY`) is fine in both layouts.

## 1. Question

Which places compile in both layouts, but assume 8 bytes per `Id`, 60 payload bits or 4 datatype bits, and give wrong or different results with the split layout?

## 2. Method

I searched `src`, `test` and `benchmark` for these patterns and read every hit outside of the two `Id` classes:

| Pattern | Hits in `src` | Hits in `test` and `benchmark` |
|---|---|---|
| `getBits()` | 51 | 118 |
| `fromBits(` | 31 | 89 |
| `Id::T` | 32 | 18 |
| `numDataBits` | 24 | 14 |
| `numDatatypeBits` | 18 | 9 |
| `numVocabIndexBits` | 12 | 10 |
| `maxIndex` | 19 | 40 |
| `sizeof(Id)`, `sizeof(ValueId)` | 7 | 9 |
| `sizeof(Id::T)` | 1 | 5 |
| `bit_cast` | 34 | 11 |

On top of that I searched for fixed shifts by 60 or 4 bits, for comments with "8 bytes" and for memory limits in tests and runtime parameters.

## 3. Results

### 3.1 Places that need a change

The index format does not know the layout. `IndexImpl::writeConfiguration` writes `qlever::indexFormatVersion`, and `checkIndexFormatVersion` compares it on load. The version is the same in both layouts, so a split build loads a legacy index without an error and reads all `Id`s wrong (16 instead of 8 bytes per column entry, also in the block metadata). The same holds for the persisted updates (`DeltaTriples::writeToDisk`, own `formatVersion = 1`), the blobs of named cached queries (they call `checkIndexFormatVersion`), the cached index of the `SpatialJoin` and the materialized views. The temporary files of the index build are not a problem, because the same binary writes and reads them. My plan: write the layout into the configuration of the index (a missing entry means legacy) and reject a mismatch in `checkIndexFormatVersion`, which also covers the blobs. This is E1 of the plan.

`EncodedIriManager` takes its width from `Id::numDataBits` (`EncodedIriManager.h:303`, `EncodedIriManagerImpl<Id::numDataBits, 8, AlwaysOnPrefixes>`). Legacy: 60 bits, 8 for the prefix and 52 for the digits, up to 13 digits. Split: 64 bits, 56 for the digits, up to 14 digits. It compiles and the tests pass, but the same data gives a different index (IRIs with 14 digits are an `EncodedVal` in the split build and a `VocabIndex` in the legacy build), and `ORDER BY` on such IRIs can differ because comparisons of `EncodedVal`s are not semantic yet. I keep it: it only concerns IRIs with exactly 14 digits, none of my data has them, and unlike for the `GeoPoint` the extra bits cost nothing. Any later change of the width (for example 12 tag bits for 4096 prefixes) is a change of the index format anyway.

`Union.checkChunkSizeSplitsProperly` uses `getQec()` with its limit of 100 MB. Its tables need about 56 MB with 8 bytes per `Id` and about 112 MB with 16 bytes. With the split columns of D1 (9 bytes) it needs about 63 MB and passes again, so D1f removes the skip.

### 3.2 Intended differences that matter for the A/B benchmarks

| Difference | Legacy | Split |
|---|---|---|
| integers | wrap silently at 60 bits (`NBitInteger<60>`), values from 2^59 change | full `int64_t` |
| doubles | the lowest 4 bits of the mantissa are dropped | the full double |
| limits in bytes (`memory-for-queries`, cache sizes, `sort-in-memory-threshold`, the memory of the index build) | 8 bytes per entry | half as many rows with 16-byte columns, 9 bytes with split columns |
| binary export | version 1 | its own version (#3874) |
| plain `octet-stream` export | `sizeof(Id)` raw bytes per `Id` | the same, without a version (TODO in `ExportQueryExecutionTrees.cpp`) |
| atomics of 16 bytes in `LocalVocabEntry` | lock-free | need `libatomic` on Linux (now linked in `CMakeLists.txt`) |

All internal estimates use `BYTES_PER_ID_COLUMN_ENTRY` and adapt by themselves.

### 3.3 Places that are fine in both layouts

- All uses of `getBits()` in `src` as a hash key, for equality or for a bitwise comparison (`DeltaTriples`, `IndexRebuilder`, `DistinctCol0Ids`, `PathSearch`, `CompressedRelationReader::computeUniqueGraphIds`, `DistinctGraphs`, `GraphComputation`, `CanonicalRowOrder`, `MetaDataHandler`, `OrderByComparator`, `ValueIdComparators`, `bitsOfIdWithoutLocalVocab`). The bit representation of the split layout hashes its fields and compares datatype first, the same order as the legacy bits.
- The string forms of the bits in `ExportIds.cpp` and `LiteralExpression.h`, which only serve as cache keys. They look different but stay unique.
- Everything that uses `numVocabIndexBits` (60 in both layouts): `SplitVocabulary`, `SegmentLocalId`, `GeoCellGrid`, `PartialVocabIndexWithExternalFlag`, `BlankNodeManager`.
- All memory computations with `BYTES_PER_ID_COLUMN_ENTRY` and all tests that compute their sizes with `sizeof(Id)`.
- The tests with fixed bit patterns of their own encodings (`NibbleEncodingTest`, `EncodedIriPatternTest`, `BlobDiffTest`).
- `GeometryInfo` (#3869), the binary export (#3874), `TripleSerializer`, `MaterializedViews` and `OrderByComparatorTest` (#3797).

### 3.4 Outdated comments

These still work, but their numbers are only true for 8 bytes per `Id`: the comments "rows x 3 cols x 8 bytes" in `test/SortTest.cpp` (the threshold of `externalSortLazyInput` is reached one block earlier, the test still covers what it should), the comment about 100 MB in `SpatialJoinTest.cpp` `ManualConfigurations` (200 MB with 16 bytes, still throws), and the comment above `EncodedIriManager`. I would only change them when I touch the files anyway.

## 4. Limits

- A text search, so places that compute sizes without one of the patterns can be missed. Together with the build with the flag and the full test suite in both layouts I think the rest is small.

## 5. Open points

Also in `plan/TODO_id_refactor_performance.md`.

| Point | State on 2026-11-21 |
|---|---|
| the layout in the index format (E1) | open |
| width of `EncodedIriManager` | kept on purpose, see the 12 tag bits in the TODO file |
| `Union.checkChunkSizeSplitsProperly` | solved by the split columns (D1f removes the skip) |
| `libatomic` on Linux | done, linked in `CMakeLists.txt` |
| doubled byte limits for the split build in the benchmarks | not done, the runs of 2026-11-20 use the same limits for all builds |
