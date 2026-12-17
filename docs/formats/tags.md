# Tag Name Database CSV

`pycmore.tags` reads and writes the file that C-more writes with Tag Name Database, Export, File Type CSV. It is also the file that Import reads with CSV Format "C-more (Default)". The fixtures are `fixture_tags.CSV`, `fixture_tags_used.CSV` and `base/base_T7W_tags.CSV` in `tests/fixtures/cmore/v9.03/`.

```python
from pycmore import Tag, TagDataType, format_tags_csv, read_tags_csv, write_tags_csv

tags = read_tags_csv("fixture_tags.CSV")  # {"Int Bit": Tag(...), ...}
text = format_tags_csv(tags)  # the text of the file that C-more wrote
data = text.encode("cp1252")  # the bytes that C-more wrote

tags["Level"] = Tag("Level", TagDataType.FLOATING_PT_32)
write_tags_csv("tags.csv", tags)  # returns 20, the number of tags written
```

`read_tags_csv` returns a dict keyed by tag name, in file order. It raises `ValueError` if two rows have the same name. `format_tags_csv` and `write_tags_csv` accept that dict or any iterable of `Tag` objects, write the tags in the order given, and raise `ValueError` if two tags have the same name. `format_tags_csv` returns a `str`. Encode it as cp1252 and write the bytes unchanged, because the lines already end in CRLF.

## File

- Encoding cp1252, no byte order mark. `Température` is the single byte 0xE9.
- Lines end in CRLF, and the last row ends in CRLF.
- The first row is the header. There is no framing row, no `End Of Record` row and no `_DO NOT MODIFY THIS ROW_` row. A project without user tags gives the header only.
- A text cell is quoted. A number cell is not. A double quote inside a text cell is doubled.

## Columns

| Column | `Tag` field | Values in the fixtures |
| --- | --- | --- |
| `ProtocolID` | `protocol_id` | 113 for DEV001 (AutomationDirect CLICK Ethernet), 0 for an internal tag |
| `DeviceName` | `device_name` | `DEV001`, or `<INTERNAL>` |
| `TagName` | `tag_name` | |
| `DataType` | `data_type`, a `TagDataType` | `Discrete`, `Signed_int_16`, `Signed_int_32`, `Unsigned_int_16`, `Unsigned_int_32`, `BCD_int_16`, `BCD_int_32`, `Floating_PT_32`, `Ascii_String` |
| `DataCount` | `data_count` | 1, or the number of characters of an `Ascii_String` tag |
| `Retentive` | `retentive` | 0 or 1. Only an internal tag can be retentive |
| `Address` | `address` | `X001`, `DS7`, `TXT16`. Empty for an internal tag |
| `ArrayStart` | `array_start` | 0 in every fixture row |
| `ArrayEnd` | `array_end` | 0 in every fixture row |

Rows are in the order of the export: internal tags first, then the tags of each device.

`TagDataType` has one member for each of the nine `DataType` values above. They are the nine data types that the Tag Add dialog of C-more 9.03 offers, and `fixture_tags.CSV` holds a tag of each. `Tag` accepts a member or its text and stores the member. It raises `ValueError` for any other text and lists the nine values in the message, so `read_tags_csv` refuses a file with another `DataType`.

## What C-more never exports

- The 138 system tags. A new project exports the header only.
- Tag comments, the Used flag and the tag's objects. The tag database has no comment column.
- Array tags. The Tag Add dialog offers no array, so no fixture row has a nonzero `ArrayStart` or `ArrayEnd`. The Import dialog's "Import Array Element" option is disabled with the C-more (Default) CSV format.
- With Unused Tags off, the tags that no object, message or event uses. `fixture_tags_used.CSV` holds seven of the 19 tags.

## What Jet could coerce on import

C-more reads an imported CSV through Jet's text driver, which guesses the type of a column from its first rows. Nothing here has been tested in C-more yet. Issue #16 tests these cases in C-more with the tags of `build_candidate_tags` in `tests/tag_candidates.py`.

- `TagName`: a name of only digits (`12345`), with leading zeros (`007`), in exponent form (`1E5`) or in hexadecimal form (`0x1F`) could be read as a number. A leading zero could be lost, or the name could be rewritten as `1E+05`.
- `DeviceName`: a device named with only digits has the same risk. The candidate does not test it.
- `Address`: every C-more address starts with letters, so a column of addresses should stay text.
- `DataCount`, `Retentive`, `ArrayStart`, `ArrayEnd`: they are numbers in the file and are read back as numbers.

## Limits not confirmed

The longest tag name, the largest `Ascii_String` length, which characters outside cp1252 C-more replaces, are not known. Whether C-more accepts `Retentive` 1 on a PLC tag is not known either. C-more only allows it on an internal tag, and `format_tags_csv` does not check it. `format_tags_csv` raises `ValueError` for a character that cp1252 does not have and for a line break in a text cell, because no C-more file holds one. It does not check the other limits.
