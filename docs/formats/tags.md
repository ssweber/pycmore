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

- Encoding cp1252, no byte order mark. `Température` is the single byte 0xE9. `read_tags_csv` refuses a file that starts with a byte order mark.
- Lines end in CRLF, and the last row ends in CRLF.
- The first row is the header. There is no framing row, no `End Of Record` row and no `_DO NOT MODIFY THIS ROW_` row. A project without user tags gives the header only.
- A text cell is quoted. A number cell is not. A double quote inside a text cell is doubled.

## Columns

| Column | `Tag` field | Values in the fixtures |
| --- | --- | --- |
| `ProtocolID` | `device.protocol` | 113 for DEV001 (AutomationDirect CLICK Ethernet), 0 for an internal tag |
| `DeviceName` | `device.name` | `DEV001`, or `<INTERNAL>`. An internal tag has no `device` |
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

## Jet's type guessing

C-more reads an imported CSV through Jet's text driver, which guesses the type of a column from its first rows. In the round trips of issue #16, Jet changed no tag name. The import kept every name below as text, and the export after the import held it unchanged:

- In `tags.csv`, the names `12345`, `007`, `1E5` and `0x1F`, a name with a comma, a name with a double quote, a name that starts with a digit, and a name of non-ASCII letters that cp1252 has.
- In `jet_tags.csv`, the first nine tags have names that look like numbers: `007`, `12345`, `1E3`, `0x1F`, `00042`, `2E5`, `-5`, `1.50` and `98765`. Tags 20 to 29 have ten more such names, such as `0079` and `1E39`.

`format_tags_csv` quotes every text cell. No run tested a file without quotes, so it is not known whether the quotes are what keep these names as text. The runs are in `tests/fixtures/cmore/v9.03/roundtrip/`, and their README lists them.

## Limits

The round trips of issue #16 showed these limits on both CM5-T4W and CM5-T7W projects. C-more refused a tag past a limit with a row in its import log, and it imported the other tags of the file.

- A tag name holds up to 128 characters. A longer name gets "Error GUI-180 : Tag Name has more than 128 characters."
- An `Ascii_String` tag holds an even number of characters from 2 to 128. The log says "No. of characters must be between 2 and 128." or "No. of characters must be an even number."
- C-more imported a PLC tag with `Retentive` 1 and exported it with `Retentive` 1. The Tag Add dialog offers Retentive only for an internal tag.

In one other test, C-more's import dropped the address of an internal tag. It imported an internal tag with the address `C10`, wrote no line in the import log, and exported the tag with an empty address.

`format_tags_csv` and `write_tags_csv` raise `ValueError` for a tag past the name limit or the `Ascii_String` limit, and nothing is written. They also refuse two tags with one name, and a CLICK whose name is not 1 to 8 letters, digits or `_`. Pass `check_limits=False` to write a tag past a limit, or a CLICK with another name, anyway. They always refuse two PLCs with one name and the tags of two old projects, because a button for one machine could then run the other. `Tag` itself refuses an address without a `device`, because no file that C-more wrote holds such a tag. The writers do not check `Retentive`. `format_tags_csv` also raises `ValueError` for a character that cp1252 does not have and for a line break in a text cell, because no C-more file holds one. Which characters outside cp1252 C-more replaces is not known.

## The CSV of C-more Micro

`read_tags_csv` also reads the CSV that C-more Micro Programming Software 4.51 exports. The fixtures are `tags.CSV` and `tags_quotes.CSV` in `tests/fixtures/cmore-micro/v4.51/tables/`. The columns, their order, the nine data types, the encoding and the line ends are those of C-more 9.03. These things differ:

| | C-more 9.03 | C-more Micro 4.51 |
| --- | --- | --- |
| Header | Quoted | Not quoted |
| Text cells | All quoted | Only `TagName` is quoted |
| A double quote in a tag name | Doubled | Not doubled: `"Bit "Q""` |
| `Retentive` | 0 or 1 | `False` or `True` |
| Order of the rows | Internal tags first | By data type |

`ProtocolID` is 107 for a CLICK on the serial port and 113 for a CLICK on Ethernet.

If another program saves the file, it can double the quotes inside a name. `read_tags_csv` cannot see that, and it then returns the name with both quotes.

C-more Micro also imports the file that `write_tags_csv` writes, so you need no other function for it. In a run with 19 tags, it imported every tag with its data type, its address, its length and Retentive. Among them were each data type, a name with a comma and a name with a double quote. The CLICK of the project was on the serial port, and the tags had `protocol_id` 107.

C-more Micro changes or refuses these tags:

- It writes a name in capitals. `Lower Température` becomes `LOWER TEMPÉRATURE`.
- It refuses a name of more than 40 characters, with "Error GUI-180" in its import log.
- It changes the length of a string tag without a message. A tag of 41, 42 or 128 characters got 40, and so did one of 39.

`write_tags_csv` checks the limits of C-more 9.03, so it does not refuse a name of 41 characters or a string tag of 42.

C-more Micro could not import a name with a double quote from a file in its own layout. For such a tag, use the file of `write_tags_csv`.
