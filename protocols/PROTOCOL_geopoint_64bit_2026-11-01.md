# Protocol: a 64-bit `GeoPoint` with the split layout (2026-11-01)

Branch `create_64bit_id_geo_bit_width` (the solution I kept, [#3869](https://github.com/ad-freiburg/qlever/pull/3869), merged on 2026-11-06), experiment branch `exp_geo_full_64bit` and the clean variant `create_64bit_id_geo_64bit_point` (both local). The later draft [#3894](https://github.com/ad-freiburg/qlever/pull/3894) does the 64 bits in another way.

`GeometryInfo` folds the WKT type of a geometry into the upper bits of the bit representation of its centroid. On master it took the number of these bits from `ValueId::numDatatypeBits` and `ValueId::numDataBits`. With the `SplitLayoutId` these are 8 and 64, so the encoding of the geo vocabulary would break (a shift by 64 bits, masks that do not fit the 60 bits of a `GeoPoint`). The question was whether to take the bit widths from `GeoPoint` instead, or to use the full 64-bit payload for a `GeoPoint` with the split layout.

Short result:

- #3869 takes the widths from `GeoPoint` (`numDataBits = 60`, new `numTypeBits = 4`). Then the format of the geo vocabulary does not depend on the layout of the `Id` at all. 6 lines in 3 files.
- A 64-bit `GeoPoint` works technically: all geo tests pass after fixing three tests that contain the old format as constants. The points get four times more precise (from about 2 to 4 cm to 0.5 to 1 cm).
- I kept the 60 bits, because the gain is small, every WKT literal would need 8 bytes more (about 1 GiB on OSM planet), the geo vocabulary would be index-breaking and different in the two layouts, and the two layouts would round coordinates differently, which spoils the A/B benchmark.
- If the 64 bits come, they should be one change of the index format for both layouts at the same time, not a part of the `Id` refactor.

## 1. Question

1. How does `GeometryInfo` get bit widths that are correct in both layouts?
2. Is it worth using all 64 bits for a `GeoPoint` with the split layout?

## 2. The solution I kept

The diff against master has 6 lines in 3 files:

- `GeoPoint.h`: `static constexpr T numTypeBits = 4;` next to `numDataBits = 60`.
- `GeometryInfo.h` and `GeometryInfo.cpp`: the five uses of `ValueId::numDatatypeBits` and `ValueId::numDataBits` use `GeoPoint::numTypeBits` and `GeoPoint::numDataBits` instead.

A fixed 4 is clearer than `64 - numDataBits`, because `numDataBits` is a fixed 60 as well and both are part of the format of a `GeoPoint`. `GeoCellGrid` keeps `ValueId::numVocabIndexBits` (60 in both layouts), because it describes an index into a vocabulary and not the bits of a `GeoPoint`.

| Build | Check | Result |
|---|---|---|
| legacy, `build-coverage` | `GeometryInfoTest` | 31 of 31, the three changed lines run 63, 63 and 86 times |
| legacy, `build-coverage` | `ctest` | 4701 of 4711, the 10 failures are `ServerTest` and `IndexRebuilder.serverIntegration*` with a stack overflow in the coverage build, not related to geo |
| split, `build-exp` | `ctest` | 4699 of 4700, only the known `Union.checkChunkSizeSplitsProperly` |

## 3. The experiment with 64 bits

Base: `create_64bit_id_split_layout_flag` with `origin/master` (`fd1586b6`), #3797 and #3869 merged in, plus two commits that only make it build with the flag (the `static_assert` of the binary export only for the legacy layout, and `SplitLayoutIdTest.cpp` adapted to the private constructors of `LocalVocabEntry` from #3812). Own build directory `build-exp`, Release.

The changes, all only active with the split layout:

- `GeoPoint.h`: `numDataBits = 64`, so 32 bits per coordinate. The rest of the code already handles it (`spreadBits`, `compactBits`, the masks for 0 and 64 bits).
- `GeometryInfo`: the centroid needs all 64 bits, so the WKT type gets its own field `wktType_` with 7 explicit zero bytes after it. A record grows from 48 to 56 bytes.
- `GEOMETRY_INFO_VERSION` 7 with `MIN_LOADABLE_GEOMETRY_INFO_VERSION` 7. This is index-breaking, but an index of the split layout has to be built new anyway.

42 added and 4 removed lines in the three source files. Three tests did not compile because they contain the old format as constants (`GeoPointTest.latMajorEncoding`, the size of 48 bytes in `GeometryInfoTest`, `GeoVocabularyTest.ReadVersion5`). After fixing them:

| Build | Tests | Failed |
|---|---|---|
| base (60 bits) | 4700 | `Union.checkChunkSizeSplitsProperly` |
| experiment (64 bits) | 4699 | `Union.checkChunkSizeSplitsProperly`, `GeoPoint.bitRepresentation` |

`GeoPoint.bitRepresentation` checks the corners against constants for 60 bits, with 64 bits `GeoPoint(90, 180)` correctly has all bits set. All other geo tests pass, also the prefilter of the `SpatialJoin`, the `GeoVocabulary` and the `GeoCellGrid`.

The step of the quantization (111.32 km per degree on the equator):

| Bits per coordinate | Latitude | Longitude |
|---|---|---|
| 30 (now) | 1.68e-7 degrees (1.87 cm) | 3.35e-7 degrees (3.73 cm) |
| 32 (experiment) | 4.19e-8 degrees (0.47 cm) | 8.38e-8 degrees (0.93 cm) |

The clean variant `create_64bit_id_geo_64bit_point` (one commit on master, 6 files, +74 / -15) has the same change with `#ifdef`s around whole statements and tests that derive their constants from `GeoPoint::numDataBits`. Legacy: `GeoPointTest` 10 of 10, `GeometryInfoTest` 31 of 31, `GeoVocabularyTest` 12 of 12. Split: `ctest` 4698 of 4699, only the `Union` test.

## 4. Decision

I keep the 60 bits for now:

- The gain is small: from a few centimeters to a few millimeters, which hardly matters for geo data.
- A `GeometryInfo` grows by 8 bytes per WKT literal. Folding the type into the centroid was done to save about 1 GiB on OSM planet, which the experiment gives up.
- The format of the geo vocabulary would be index-breaking and different in the two layouts.
- The two layouts would round coordinates differently. For the A/B benchmark I want exactly the same results in both builds.
- The bit width of a `GeoPoint` is a property of its own format and should not depend on the layout of an `Id`.

The draft #3894 later took another way: `serializationType_` of `GeometryInfo` shrinks to 8 bits and the WKT type gets the freed byte as its own field, so the record stays 48 bytes. The format changes to version 7 for both layouts, and versions 5 and 6 are converted when read. Johannes has to decide whether he wants this format change.

## 5. Limits

- The coverage build has unrelated failures (`ServerTest`), which I did not check against master.
- I did not measure the size of a real geo vocabulary with 56-byte records.

## 6. Open points

Also in `plan/TODO_id_refactor_performance.md`.

- Decision of Johannes on #3894.
- If the 64 bits come: the width from the `Id` and not from an `#ifdef` in `GeoPoint.h` (a constant next to `IdBitRepresentation`, because `GeoPoint.h` cannot include `global/Id.h`).
