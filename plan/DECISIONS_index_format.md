# Open decisions about the index format of the split layout (status of 2026-12-07)

The split `Id` has 64 bits of payload instead of 60 and 8 bits for the datatype instead of 4. Most of the index already uses this (integers, doubles, pointers, single `Id`s and columns on disk), but some encodings still only use 60 bits or keep a format of the folded `Id`. This document lists what still has to be decided, each with an example of the situation today, the options with a possible solution in the code, and my choice. It is meant for the discussion with my supervisor.

All of these points change the bytes of a split index, but not of a folded one. As long as the split layout is experimental, that needs no new version, a split index is simply built again (point 1). But each of them changes how a folded index would have to be converted to the split layout (E3, postponed until the split layout is less experimental), so it is still good to decide them before the converter comes.

## Overview

| # | Topic | Today | My choice | Effort if changed |
|---|---|---|---|---|
| 1 | Version of the split format | shared version, the layout is a flag in it | no version while the split layout is experimental, an own version in the upper bits later | none now, small later |
| 2 | Vocabulary indexes | 60 bits | 64 bits, `SegmentLocalId` with its own layout | medium |
| 3 | `GeoPoint` | 30 bits per coordinate | keep for now | medium (draft #3894) |
| 4 | `Date` | 59 of 64 bits used, seconds in steps of 1/1024 s, time zones in full hours | seconds and ms as fields, 1/10 ms in the split layout, time zones in quarters of an hour | medium |
| 5 | Encoded IRIs | 8 tag bits, 14 digits | keep | small |
| 6 | Datatype byte | 14 of 16 values used, 4 bits reserved | no split-only datatypes | none |
| 7 | Relation metadata | `col0Id_` with 16 bytes | keep | small |
| 8 | Binary export, octet stream | 16 bytes per `Id` | tendency: binary export column-wise like the split columns, octet stream to clarify | medium |
| 9 | Converter | postponed | decide 1 to 5 first | |
| 10 | Datatypes per block | not stored | 16 bits per block and column for the prefilter | small to medium |

## Already decided

- Columns on disk: 9 bytes per entry, all payloads followed by all datatypes in two ZSTD frames per column (C4, #3880).
- Single `Id`s on disk (block metadata, patterns, named cached queries): 9 bytes, payload and datatype without the padding (E2, #4020).
- The layout of an index: a flag in the index format version, so a binary refuses an index with the other layout (E1b, #4069, open).
- Integers use the full `int64_t`, doubles are stored bit exact (#3862).
- The folded `Id` stays as a second configuration, the flag does not go away.
- E1 and E2 got no own version number, because there are no users of the split layout yet.

## 1. The version of the split format

Today (#4069, open, replaces E1 #4021). The layout is a flag in the index format version: the upper 32 bits of its pull request number are flags of the binary, bit 32 is `USE_SPLIT_LAYOUT`. So a folded and a split index never have the same version, and loading an index with the other layout fails with a short message.

The problem. Say we use the free bits of a `Date` (point 4) in the split layout. A split index built before that change has the same version as one built after it, so a new binary would load the old index without an error and read every `Date` wrong. Raising the shared version would also mark every folded index as old, although nothing changed for it.

Options:

1. Raise the shared version. Every folded index then needs an upgrade step that changes nothing, or a rebuild.
2. An own version for the split format in some of the other upper bits of the pull request number, raised for every change that only concerns the split layout. A folded binary ignores these bits, so the folded format is not touched. The binary export already works like this: it has the version 1337 for the split layout.
3. No version as long as the split layout is experimental, and a rebuild of every split index after each change. That is what happens today.

My choice: 3 as long as the split layout is experimental. There are no users of split indexes yet, only my own benchmark indexes, and those are simply built again after such a change. The price is that a new binary would read an old split index without an error but with wrong `Id`s. Option 2 becomes necessary as soon as the split layout is used productively (and before the converter E3 comes).

## 2. Vocabulary indexes: 60 or 64 bits

Today a `VocabIndex` only uses 60 of the 64 bits. The topmost of them is the marker (0 normal vocabulary, 1 geo vocabulary), a WKT literal also has the cell of the geo grid below it, the rest is the position.

The reason is the vocabulary merger of the index build. Every word gets a temporary `SegmentLocalId` (never stored in the index): 4 bits for the sub-vocabulary plus the finished index of the `Id` (60 bits), with marker and cell already in it. At the end the merger adds the words of the previous segments (`globalIdOf`). 4 + 60 = 64, so the `Id` cannot get more.

The goal is to use the 64 bits of the split `Id`. Options:

1. Keep 60 bits. Gives away what the split layout is for.
2. The `SegmentLocalId` stores sub-vocabulary, cell and position separately, without the marker. `globalIdOf` adds the previous words to the position and only then builds the 64-bit index, the marker is the number of the sub-vocabulary (`addMarker(index, sub)`, as today, only later).
3. `SegmentLocalId` with two fields: simple, but the entries of the merger grow from 16 to 24 bytes.
4. The sub-vocabulary in another field of the merger entry (`partialVocabularyIndex_`): works, but mixes two meanings in one field.

Example for option 2, a WKT literal in cell 5, position 1 in its segment, 1000 geo words before it:

```
today, Id:      0000  1  000000000000000000101  00000000000000000000000000001111101001    = 0x08000140000003e9
                free  m  cell 5 (21 bits)       position 1001 (38 bits)

option 2, Id:   1  000000000000000000101  000000000000000000000000000000001111101001       = 0x80001400000003e9
                m  cell 5 (21 bits)       position 1001 (42 bits)
```

What option 2 means:

- Normal words keep their `Id`, only the WKT literals change. The folded layout does not change at all (same code, marker in bit 59).
- The entries of the merger stay at 16 bytes, the vocabulary files stay the same, no field is used for something else.
- Every level of the geo grid holds 16 times as many WKT literals, the highest allowed level goes from 28 to 29.
- No new version as long as the split layout is experimental (point 1), split indexes are built again.
- Code: the word writers return the cell instead of the finished index, `SegmentLocalId` gets its new fields, `globalIdOf` puts the index together, `numVocabIndexBits` becomes 64. The points to check are in `TODO_id_refactor_performance.md` 3.3.

My choice: 2. The work is in the vocabulary merger, which is still being rebuilt, so this needs the opinion of Johannes.

## 3. `GeoPoint`: 30 or 32 bits per coordinate

Today. A `GeoPoint` stores latitude and longitude with 30 bits each in 60 bits (`GeoPoint.h:94`). The 4 bits above are used by `GeometryInfo`, which stores the centroid of a geometry as a `GeoPoint` and puts the WKT type (point, line, polygon, ...) into these bits (`GeometryInfo.cpp:63`).

Example: the Freiburg Minster at 47.9956 N, 7.8529 E is quantized to two 30-bit numbers, which are then interleaved (`ZOrder`) or put one after the other (`LatMajor`), depending on the encoding of the index:

```
latitude:  round((47.9956 + 90) / 180 * (2^30 - 1)) = 823,175,817 (30 bits)
longitude: round((7.8529 + 180) / 360 * (2^30 - 1)) = 560,293,098 (30 bits)
```

| | 30 bits per coordinate | 32 bits per coordinate |
|---|---|---|
| step of the latitude | about 1.9 cm | about 0.5 cm |
| step of the longitude at the equator | about 3.7 cm | about 0.9 cm |

Options:

1. Keep 30 bits. Centimetres are enough for almost every use, GPS itself is not more precise.
2. 32 bits with the split layout (draft #3894). The WKT type gets its own byte in `GeometryInfo` (the record stays 48 bytes because of the padding), so the centroid can use all 64 bits. `GeoPoint::numDataBits` becomes 64 with the split layout. The geo vocabulary changes in both layouts (the new byte), the points only in the split layout.

Possible solution for 2: is already written in #3894, with the format version 7 of the `GeometryInfo` records for both layouts. A converter would have to re-quantize every point (decode the coordinates, encode them with 32 bits). That keeps the order of the points, but the converted points are not more precise than before.

What changes in the bits, for the encoding `LatMajor` (latitude in the upper half, longitude in the lower half) and the Freiburg Minster:

```
today, a GeoPoint in the payload (60 bits used):
  0000 | lat (30 bits) | lng (30 bits)
  0000 | 823,175,817   | 560,293,098      = 0x0c442aa2616564ea

option 2, split layout (64 bits used):
  lat (32 bits)   | lng (32 bits)
  3,292,703,271   | 2,241,172,394       = 0xc442aa27859593aa
```

The centroid of a geometry in `GeometryInfo` is the same `GeoPoint`, but today its upper 4 bits hold the WKT type:

```
today:     WKT type (4 bits) | lat (30 bits) | lng (30 bits)                 one 64-bit word
option 2:  lat (32 bits) | lng (32 bits),  and the WKT type in its own byte  64 bits + 1 byte (in the padding of the record)
```

With `ZOrder` the bits of latitude and longitude are interleaved instead, but the widths change in the same way. A converted point gets its two lowest bits per coordinate as zero, because a folded index only knows 30 bits.

My choice: 1 for now. #3894 waits for a decision of Johannes anyway, and the gain is small (`protocols/PROTOCOL_geopoint_64bit_2026-11-01.md`).

## 4. `Date`: the free bits

Today a `Date` uses 57 bits (`Date.h:150`): year (15 bits, -9999 to 9999), month (4), day (5), hour (5), minute (6), seconds (16 bits, in steps of 1/1024 s) and time zone (6 bits, full hours). `DateYearOrDuration` adds 2 bits for the kind of value, so 59 of 64 bits are used. The split layout has 5 free bits.

Two problems of today: time zones with minutes are rounded down to full hours (`+05:30` becomes `+05:00`, `DateYearDuration.cpp:94`), and dates are compared bit by bit, so the time zone only breaks ties instead of being converted to UTC (`TODO<joka921>` in `Date.h`). The first one is solved by my choice below, the second one concerns QLever as a whole and stays as it is.

The question is whether the split layout uses its 5 free bits for a finer time. The seconds field is the last field before the time zone, so a wider seconds field keeps the order of the bits.

| Seconds field | Bits | Resolution | Exact for decimal values | Fits into the split layout |
|---|---|---|---|---|
| today, 1/1024 s | 16 | about 1 ms | no (0.001 s is not exact) | yes |
| milliseconds | 16 | 1 ms | yes | yes, also into the folded layout |
| 1/10 ms | 20 | 0.1 ms | yes | yes, 4 of the 5 free bits |
| 1/32768 s | 21 | about 31 µs | no | yes, all 5 free bits |
| microseconds | 26 | 1 µs | yes | no, 5 bits too many |

What changes in the bits, for the seconds `12.345`:

```
today:        12.345 * 1024  = 12641 (rounded)   0011 0001 0110 0001                  16 bits, back: 12.3447...
milliseconds: 12.345 * 1000  = 12345             0011 0000 0011 1001                  16 bits, back: 12.345
1/10 ms:      12.345 * 10000 = 123450            0001 1110 0010 0011 1010             20 bits, back: 12.345
```

All fields above the seconds move up by as many bits as the seconds field grows, and the 5 free bits shrink accordingly.

Options:

1. Keep 1/1024 s.
2. Exact milliseconds with the same 16 bits. Works in both layouts, so a `Date` stays the same in both, but it changes the folded format too (every stored `Date` with seconds changes).
3. 1/10 ms (20 bits), only in the split layout. Exact for 4 decimals, 1 bit stays free.
4. Microseconds. Does not fit without giving up something else (for example a smaller range of years, but years outside -9999 to 9999 already have their own encoding in `DateYearOrDuration`).

With options 3 and 4 a `Date` depends on the layout: the class needs the width of the seconds field as a parameter, and the folded and the split index store different bits for the same date.

My choice:

- Seconds and milliseconds as separate fields: seconds (0 to 59, 6 bits) and milliseconds (0 to 999, 10 bits). Together 16 bits, as today, but exact and as simple as the other fields (no division by 1024).
- Only in the split layout a field for the tenths of a millisecond (0 to 9, 4 bits), so 0.1 ms, exact for 4 decimal places. Microseconds do not fit: 60 million values per minute need at least 26 bits, also as a floating point number.
- The last free bit goes to the time zone: 7 instead of 6 bits, counted in quarters of an hour. From -14:00 to +14:00 (the range that XSD allows) these are 113 values plus "none" and `Z`, 115 of 128, so `+05:30` (India) and `+05:45` (Nepal) are stored exactly instead of being rounded down. QLever accepts up to ±23 hours today. With that range only half hours would fit into 7 bits (95 values), quarter hours would need 187 values and 8 bits. So the range has to be limited to ±14:00, as in the standard.

```
folded:  kind (2) | year (15) | month (4) | day (5) | hour (5) | minute (6) | second (6) | ms (10) | time zone (7)                 = 60 bits
split:   kind (2) | year (15) | month (4) | day (5) | hour (5) | minute (6) | second (6) | ms (10) | 1/10 ms (4) | time zone (7)  = 64 bits
```

Example `"2026-11-26T14:30:12.3456+05:30"`: second `12`, ms `345`, in the split layout tenths `6`, time zone `+05:30` (22 quarters of an hour). The folded layout loses the `6`.

Consequences:

- Every field gets finer from top to bottom, so the comparison stays a comparison of the 64-bit words. The time zone still only breaks ties, the order across time zones (UTC) is not part of this.
- A `Date` depends on the layout only by the field for the tenths. Seconds, milliseconds and time zone are the same in both layouts.
- No bit is left in either layout. A third bit for the kind of value (more XSD types such as `xsd:time`) would then need a bit from somewhere else.
- The folded format changes as well (milliseconds instead of 1/1024 s, time zones with minutes), so this needs the opinion of Johannes. The parser has to store the minutes of the time zone instead of rounding them (`DateYearDuration.cpp:94`), and the export has to print them.
- A converter from folded to split would set the tenths to 0 and move the fields above them up by 4 bits.

## 5. Encoded IRIs: how many tag bits

Today. An IRI like `<http://www.wikidata.org/entity/Q42>` is stored directly in the `Id` if its prefix is in the list of `encoded-iri-prefixes`. The `Id` then has the datatype `EncodedVal`, a tag (the number of the prefix in the list) and the digits, 4 bits per digit (`EncodedIriManager.h`):

```
folded: tag (8 bits) | digits (52 bits, up to 13 digits)
split:  tag (8 bits) | digits (56 bits, up to 14 digits)
```

| Layout | Tag bits | Prefixes | Bits for the digits | Digits |
|---|---|---|---|---|
| folded | 8 | 256 | 52 | 13 |
| split today | 8 | 256 | 56 | 14 |
| split with 12 tag bits | 12 | 4096 | 52 | 13 |

Example of the difference: `<https://example.org/id/12345678901234>` (14 digits) is a word of the vocabulary in a folded index, but an `EncodedVal` in a split index. That is the reason why the converter has to reject such an index.

Options:

1. Keep 8 tag bits and 14 digits.
2. 12 tag bits: 16 times as many prefixes and the same 13 digits as the folded layout.

Possible solution for 2: one template argument (`EncodedIriManagerImpl<Id::numDataBits, 12, ...>` in `EncodedIriManager.h`), the JSON of the prefixes stays the same. Every `EncodedVal` of a split index changes, and the tests that count the digits.

What changes in the bits, for `<http://www.wikidata.org/entity/Q42>` if `http://www.wikidata.org/entity/Q` is the prefix with tag 3. The digits are nibbles with the value digit + 1, left-aligned (`4` becomes `5`, `2` becomes `3`):

```
folded (60 bits):           tag (8 bits, bits 52 to 59) | digits (52 bits)
                            0x03                        | 0x5300000000000      = 0x0035300000000000
split today (64 bits):      tag (8 bits, bits 56 to 63) | digits (56 bits)
                            0x03                        | 0x53000000000000     = 0x0353000000000000
split with 12 tag bits:     tag (12 bits, bits 52 to 63) | digits (52 bits)
                            0x003                        | 0x5300000000000     = 0x0035300000000000
```

With 12 tag bits the word of the split layout is exactly the word of the folded layout, as long as the tag is below 256. A converter could then keep the payload of every `EncodedVal`, and the problem with 14 digits disappears, because both layouts accept the same IRIs.

My choice: 1. The 14th digit is rarely needed (Wikidata has at most 9 digits, OSM about 11), and nobody hit the limit of 256 prefixes as far as I know. 2 would be just as good, it is a change without a known need.

## 6. The datatype byte

Today. The split `Id` has 8 bits for the datatype, the folded one 4. The enum `Datatype` has 14 values (`Undefined`, `Bool`, `Int`, `Double`, `VocabIndex`, `LocalVocabIndex`, `SecondaryVocabIndex`, `TextRecordIndex`, `Date`, `GeoPoint`, `WordVocabIndex`, `BlankNodeIndex`, `EncodedVal`, `TripleTermIndex`) and is shared, so 2 values are left in the folded layout.

Example: a new datatype for exact decimals (`xsd:decimal` with more digits than a double) would take one of the two free values in both layouts. A 17th datatype would only fit into the split layout.

Options:

1. New datatypes only as long as they fit into 4 bits. The upper 4 bits of the byte stay zero and are reserved.
2. Datatypes that only exist in the split layout. Then the code of both layouts differs in which values an `Id` can have, and every `switch` over the datatype needs an `#ifdef`.

Possible solution for 1: a `static_assert(qlever::enumSize<Datatype> <= 16)` next to the enum, so that the limit is visible.

What changes in the bits:

```
folded:  datatype (4 bits, bits 60 to 63 of the word) | payload (60 bits)
split:   payload (64 bits) | datatype byte: 0000 dddd   (upper 4 bits zero, 16 values usable)
option 2:                    datatype byte: dddd dddd   (256 values, only in the split layout)
```

For example `Date` has the value 8: `1000` in the folded `Id`, `0000 1000` in the split one.

My choice: 1 as long as the folded layout is supported.

## 7. Relation metadata with 16-byte `Id`s

Today. Since E2 single `Id`s are written with 9 bytes, except the first `Id` of the relation metadata (`col0Id_`). That file is written as an array of structs, so it keeps all 16 bytes including the 7 bytes of padding.

Example: on the full DBLP `PSO` has 116 relations. Only relations that are large enough get an entry of their own in this file, so the padding costs at most a few kilobytes per permutation.

Options:

1. Keep it.
2. Write the entries field by field with 9 bytes per `Id`, like `PermutedTriple` in E2. The file then no longer has the layout of an array of structs, which only matters for the split layout.

What changes in the bytes of one `col0Id_`:

```
today:     payload (8 bytes) | datatype (1 byte) | padding (7 bytes)   = 16 bytes
option 2:  payload (8 bytes) | datatype (1 byte)                        = 9 bytes
```

My choice: 1. It is not worth a change of the format.

## 8. Binary export and octet stream

Today. Both exports write each `Id` with `sizeof(Id)` bytes. For a result with three columns that is 48 bytes per row in the split layout, 27 of them used (3 times 9) and 21 padding. The binary export has the version 1337 for the split layout (`MediaTypes.h:53`), and its import reads the `Id`s raw as well. The octet stream export is also offered in the JavaScript bindings (`QleverEmscriptenBindings.cpp:94`).

Options:

1. Keep 16 bytes.
2. 9 bytes per `Id`, row by row: 27 bytes per row in the example.
3. Per batch all payloads of a column followed by all its datatypes, like the columns on disk:
   ```
   batch of n rows: column 0: n payloads (8 n bytes), n datatypes (n bytes), column 1: ...
   ```
   Also 27 bytes per row, but the payloads can be copied with one `memcpy` from the split columns and compress better.

Possible solution for 3: `ExportBatch::addRow` collects a batch column by column (the columns of an `IdTable` are already split), the import (`StringMapping::remapId` and the reader of the batches) reads it the same way. Export and import are both QLever and change together, so only the version 1337 has to be raised. For the octet stream I would first find out who reads it (the QLever UI, the JavaScript bindings) before I change it.

What changes in the bytes, for one row with three `Id`s:

```
today:     p0 (8) d0 (1) pad (7) | p1 (8) d1 (1) pad (7) | p2 (8) d2 (1) pad (7)    = 48 bytes
option 2:  p0 (8) d0 (1) | p1 (8) d1 (1) | p2 (8) d2 (1)                            = 27 bytes
option 3:  for a batch of n rows: p0 of all rows (8 n) | d0 of all rows (n) | p1 ... = 27 n bytes
```

Tendency: option 3 for the binary export, the same layout as the split columns (`IdColumnVector`) and the columns on disk (C4, `IdColumnByteIO.h`), so the payloads and datatypes of a column can be copied as two blocks. Export and import change together, so only the version 1337 has to be raised, and when the split layout is no longer experimental, 1337 should become a normal version number. The octet stream stays until it is clear who uses it.

## 9. When the converter comes

Johannes wants to look at E3 only when the split layout is less experimental. The code is in my main checkout (branch `create_64bit_id_legacy_to_split_converter`), not built and not tested. Today it keeps the payload of every datatype except integers, doubles and encoded IRIs. Every decision above that changes the bits adds a case:

| Decision | What the converter would have to do |
|---|---|
| 1, own version (once the split layout is productive) | write the version of the split format into the configuration |
| 2, option 2 or 3 | move the marker and the cell bits of every WKT literal, the normal words stay |
| 3, option 2 | re-quantize every `GeoPoint` and convert the `GeometryInfo` records of the geo vocabulary |
| 4 | move the fields above the time zone up by 4 bits and set the tenths to 0 (the folded index is upgraded to the new `Date` first) |
| 5, option 2 | re-encode every `EncodedVal` with 12 tag bits |

So the converter should be picked up again only after 1 to 5 are decided.

## 10. A summary of the datatypes per block

Today the metadata of a block has its first and last triple, but nothing about which datatypes occur in it. A filter like `FILTER(isLiteral(?o))` or `DATATYPE(?o) = xsd:date` can only skip a block if the first and the last `Id` already exclude it.

Idea: when a block is written, compute from its datatype array which datatypes occur, as 16 bits (one bit per datatype, the enum has 14 values), and write them into the block metadata. With split columns this is one pass over 1 byte per entry, with the folded layout over the upper 4 bits of every `Id`.

```
bit n stands for the datatype with the value n (Int = 2, VocabIndex = 4, Date = 8, see the list in point 6)
block with Int, VocabIndex and Date:   0000 0001 0001 0100   = 0x0114
filter isBlank (BlankNodeIndex = 11): bit 11 not set, the block is skipped
filter isNumeric (Int or Double):      bit 2 set, the block has to be read
filter DATATYPE = xsd:boolean (Bool):  bit 1 not set, the block is skipped
```

Options:

1. No summary.
2. 2 bytes per block and column in the block metadata, used by the prefilter (`PrefilterExpressionIndex.cpp`).

It is a change of the format of the block metadata (in both layouts, or only in the split one). The gain depends on how common filters on the datatype are. My choice: 2, measured on queries with `isLiteral`, `isNumeric` and `DATATYPE` (part of my thesis).

## Not a decision about the format

- Temporary files of the index build (the ID maps, the mapped triples) and the parser batches still use 16-byte `Id`s. They are not kept after the build, so they are a question of performance (P5 in `PLAN_split_layout_id.md`), not of the format.
- The entities of the text index are stored as a `VocabIndex` because they did not fit into the 60-bit integer. Changing that brings nothing (`TODO_id_refactor_performance.md` 3.8).
- `LocalVocabIndex` is never written to disk.
