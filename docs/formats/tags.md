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
| `Retentive` | `retentive` | 0 or 1. The Tag Add dialog offers it only for an internal tag |
| `Address` | `address` | `X001`, `DS7`, `TXT16`. Empty for an internal tag. See also [Bits and parts of an address](#bits-and-parts-of-an-address) |
| `ArrayStart` | `array_start` | 0, except for one tag of a [Productivity](#tags-of-a-productivity), which has 5 |
| `ArrayEnd` | `array_end` | 0, except for that tag, which has 9 |

Rows are in the order of the export: internal tags first, then the tags of each device.

`TagDataType` has one member for each of the nine `DataType` values above. They are the nine data types that the Tag Add dialog of C-more 9.03 offers, and `fixture_tags.CSV` holds a tag of each. `Tag` accepts a member or its text and stores the member. It raises `ValueError` for any other text and lists the nine values in the message, so `read_tags_csv` refuses a file with another `DataType`.

## What C-more never exports

- The 138 system tags. A new project exports the header only.
- Tag comments, the Used flag and the tag's objects. The tag database has no comment column.
- Array tags. The Tag Add dialog offers no array. C-more imported a tag with 5 in `ArrayStart` and 9 in `ArrayEnd` and exported the same numbers, but what they mean is not known. The Import dialog's "Import Array Element" option is disabled with the C-more (Default) CSV format.
- With Unused Tags off, the tags that no object, message or event uses. `fixture_tags_used.CSV` holds seven of the 19 tags.

## Jet's type guessing

C-more reads an imported CSV through Jet's text driver, which guesses the type of a column from its first rows. In the round trips of issue #16, Jet changed no tag name. The import kept every name below as text, and the export after the import held it unchanged:

- In `tags.csv`, the names `12345`, `007`, `1E5` and `0x1F`, a name with a comma, a name with a double quote, a name that starts with a digit, and a name of non-ASCII letters that cp1252 has.
- In `jet_tags.csv`, the first nine tags have names that look like numbers: `007`, `12345`, `1E3`, `0x1F`, `00042`, `2E5`, `-5`, `1.50` and `98765`. Tags 20 to 29 have ten more such names, such as `0079` and `1E39`.

`format_tags_csv` quotes every text cell. No run tested a file without quotes, so it is not known whether the quotes are what keep these names as text. The runs are in `tests/fixtures/cmore/v9.03/roundtrip/`, and their README lists them.

## Limits

The round trips of issue #16 showed these limits on both CM5-T4W and CM5-T7W projects. C-more refused a tag past a limit with a row in its import log, and it imported the other tags of the file.

- A tag name holds up to 128 characters. A longer name gets "Error GUI-180 : Tag Name has more than 128 characters."
- An `Ascii_String` tag of a CLICK or a Do-more, and an internal one, holds an even number of characters from 2 to 128. The log says "No. of characters must be between 2 and 128." or "No. of characters must be an even number." A Productivity has [other limits](#tags-of-a-productivity).
- C-more imported a PLC tag with `Retentive` 1 and exported it with `Retentive` 1. The Tag Add dialog offers Retentive only for an internal tag.

In one other test, C-more's import dropped the address of an internal tag. It imported an internal tag with the address `C10`, wrote no line in the import log, and exported the tag with an empty address.

`format_tags_csv` and `write_tags_csv` raise `ValueError` for a tag past the name limit or the `Ascii_String` limit, and nothing is written. They also refuse two tags with one name, and a CLICK, a Productivity or a Do-more whose name is not 1 to 8 letters, digits or `_`. Pass `check_limits=False` to write a tag past a limit, or a PLC with another name, anyway. They always refuse a control character, such as a zero byte, in the name, the address or the PLC of a tag. They always refuse two PLCs with one name and the tags of two old projects, because a button for one machine could then run the other. `Tag` itself refuses an address without a `device`, because no file that C-more wrote holds such a tag. The writers do not check `Retentive`. `format_tags_csv` also raises `ValueError` for a character that cp1252 does not have and for a line break in a text cell, because no C-more file holds one. Which characters outside cp1252 C-more replaces is not known.

The CSV does not say which PLC a tag is from, only the name of the PLC. So do not merge the files of two machines whose PLCs have the same name. pycmore cannot refuse them, and a button for one machine can then run the other.

## Tags of a Productivity

The fixtures are `productivity/productivity.cmpv` and `productivity/productivity_tags.CSV` in `tests/fixtures/cmore/v9.03/`. `ProtocolID` is 212 for a Productivity on Ethernet and 201 for one on the serial port. We imported 869 tags into C-more 9.03, the EA9 editor 6.80 and C-more Micro 4.51. They cover each address type, the first and the last address of each range, and the address just past each end. The three programs accepted the same addresses. No PLC and no panel was connected.

### Address types

| Address type | Data type | Also offered | Bits | A panel can write it |
| --- | --- | --- | --- | --- |
| `C`, `SBRW` | `Discrete` | | | yes |
| `SBR` | `Discrete` | | | no |
| `S16`, `SWRW` | `Signed_int_16` | `Unsigned_int_16` | 16 | yes |
| `SWR` | `Signed_int_16` | `Unsigned_int_16` | 16 | no |
| `US8` | `Unsigned_int_16` | `Signed_int_16` | 8 | yes |
| `US16` | `Unsigned_int_16` | `Signed_int_16` | 16 | yes |
| `BCD16` | `BCD_int_16` | | 16 | yes |
| `S32` | `Signed_int_32` | `Unsigned_int_32` | 32 | yes |
| `BCD32` | `BCD_int_32` | | 32 | yes |
| `F32` | `Floating_PT_32` | | | yes |
| `STR` | `Ascii_String` | | | yes |
| `SSTR` | `Ascii_String` | | | no |
| `DI`, `MST` | `Discrete` | | | no |
| `DO` | `Discrete` | | | yes |
| `AIS32` | `Signed_int_32` | `Unsigned_int_32` | | no |
| `AOS32` | `Signed_int_32` | `Unsigned_int_32` | | yes |
| `AIF32` | `Floating_PT_32` | | | no |

`AR1` or `AR2` before `C`, `US8`, `S16`, `US16`, `BCD16`, `S32`, `BCD32`, `F32` or `STR` is an element of an array with one or two indexes. It has the data types and the bits of its element.

- **Data type:** the one that the "Productivity Series" import of C-more gives the tag. "Also offered" is the other one in the dialog "Tag Name - Add". The import of a tag CSV does not check it. It accepted `C000010` as a `Floating_PT_32`. pycmore refuses that.
- **Bits:** a `Discrete` tag can be one bit of the number, and C-more exports it as `S16000001/03`. C-more does not check the number of the bit, and accepted `S16000010/16`. pycmore refuses that.
- **Writing:** the last column comes from the help of C-more. No one has tested it.

### Addresses

| Form | In C-more | In the Productivity Suite | Accepted |
| --- | --- | --- | --- |
| Number | `S16000001` | `S16-000001` | 1 to 999999 |
| Element with one index | `AR1S16000011(3)` | `AR1S16-000011(3)` | Index 1 to 65535 |
| Element with two indexes | `AR2S16000011(3)(4)` | not known | The same for each index |
| Module | `DI0.1.1.5` | `DI-0.1.1.5` | Group 0 to 99, base 0 to 5, slot 0 to 15, point 1 to 255 |

- C-more refuses the dash of the Suite. It then adds the tag as an internal one, and writes a warning in the import log. `Device.tag` accepts both forms and removes the dash.
- C-more compares the digits as text. An import of screens with `S161` adds a second tag beside `S16000001`. `Device.tag` always writes 6 digits. If your project has a tag with fewer digits, `write_ea9` and `write_micro` copy them from `workspace`.
- The help of C-more gives modules up to slot 16 and point 256. The programs refused both.

### Strings

C-more 9.03 and the EA9 editor accept 1 to 128 characters for `STR`, also an odd number. For `SSTR`, they accepted 50 and refused 52. C-more Micro changes the length without a message. An odd number becomes the next even one, and a number above 40 becomes 40. `write_micro` refuses such a string if something in the file uses it. If nothing does, it leaves the string out and gives a warning.

### The file of the Productivity Suite

The Productivity Suite writes `<project>_Basic.csv` next to the project at each save. C-more 9.03 imports it with the CSV Format "Productivity Series". `Device.read_tags` makes the same tags, except as the list below says. The import of C-more Micro also changes the length of a string that it cannot have. The first line has the names of the columns and starts with `## System ID`. The second is `## 2.0`. pycmore reads these columns:

| Column | `Tag` field |
| --- | --- |
| `System ID` | `address`, without the dash. The data type follows from it |
| `Tag Name` | `tag_name` |
| `Number of Characters` | `data_count` of a string. A number above 128 becomes 128, as in C-more 9.03 |

- Each element of an array has its own row, such as `AR1S16-000001(1)`.
- C-more drops the comment and the initial value, and so does pycmore.
- The Suite adds more than 100 tags of the types `SBR`, `SBRW`, `SWR`, `SWRW` and `SSTR`. C-more imports them. `Device.read_tags` leaves them out unless you pass `system_tags=True`.
- C-more makes an internal tag of a row whose address it refuses. `Device.read_tags` leaves the row out, and one warning lists the line, the name and the address of each such row.
- We do not know how the Suite writes an element with two indexes. C-more drops a row with `AR2F32-000005(1,2)` without quotes, and gives no message. `Device.read_tags` reads it as `AR2F32-000005(1)(2)`.

## Tags of a Do-more

Do-more Designer programs a Do-more and a BRX, and C-more has the same driver for both. `ProtocolID` is 2510 for the driver "Do-more Ethernet (Built-in memory only)". pycmore makes tags only for this driver. The memory types are those of the dialog "Tag Name - Add" of C-more 9.03:

| Memory | Data type | Also offered | Bits | Read-only |
| --- | --- | --- | --- | --- |
| `X`, `Y`, `C`, `ST`, `DLX`, `DLY`, `DLC`, `MI`, `MC` | `Discrete` | | | |
| `V`, `DLV` | `Unsigned_int_16` | `Signed_int_16`, `BCD_int_16` | 0 to 15 | |
| `PL` | `Unsigned_int_16` | | 0 to 15 | |
| `N`, `MIR`, `MHR` | `Signed_int_16` | `Unsigned_int_16`, `BCD_int_16` | 0 to 15 | |
| `WX`, `WY` | `Signed_int_16` | `Unsigned_int_16`, `BCD_int_16` | | |
| `D` | `Signed_int_32` | `Unsigned_int_32`, `BCD_int_32` | 0 to 31 | |
| `DST` | `Signed_int_32` | | | |
| `R` | `Floating_PT_32` | | | |
| `T0.Acc`, `CT0.Acc` | `Signed_int_32` | | | |
| `T0.Done`, `T0.Zero`, `T0.Timing`, `T0.Reset` | `Discrete` | | | Yes |
| `CT0.Done`, `CT0.Zero`, `CT0.Reset`, `CT0.DnDone` | `Discrete` | | | Yes |
| `UDT0.Date`, `UDT0.Time` | `Signed_int_32` | | | |
| `UDT0.Year`, `.Month`, `.Day`, `.DayOfWeek`, `.Hour`, `.Minutes`, `.Second` | `Unsigned_int_16` | | | |
| `SDT0`, with the parts of `UDT0` | As `UDT0` | | | Yes |
| `SS` | `Ascii_String`, 64 characters | | | |
| `SL` | `Ascii_String`, 128 characters | | | |
| `LastMSG`, `LastERR` | `Ascii_String`, 128 characters | | | Yes |

- **Data type:** the one in the export of Do-more Designer. `Device.tag` gives it to a tag if you pass none.
- **Read-only:** the help of C-more says so. For the parts of a timer and a counter, the export of Designer says it too.
- **Numbers:** those of `DLX`, `DLY`, `DLC` and `DLV` are octal. pycmore does not check an address against the size of the memory, because you can change that in Designer.
- **A string** has an even number of characters from 2 to 128, and at most 40 in C-more Micro.

### The file of Do-more Designer

Designer writes the file with File > Export > C-more Tags. C-more 9.03 and the EA9 editor import it with the CSV Format "Do-more", and C-more Micro recognizes it. `tests/fixtures/domore/line.csv` and `bits.csv` are shortened ones. The file is text with sections. A section starts with `#BEGIN` and ends with `#END`, and a line with `//` is a comment. The first line has the version of the export:

- `#DM_EXPORT_VERSION 2` is the file of "Built-ins Only".
- `#DM_EXPORT_VERSION 3` is the file of "Symbolic (All)", for the driver with symbolic addresses. With the driver for the built-in memory, C-more imports only a part of the tags, and it drops some of the others without a message. `Device.read_tags` refuses the file.

pycmore reads the section `DM_NICKNAMES`. Its rows have five columns without a header:

| Column | Example | `Tag` field |
| --- | --- | --- |
| Nickname | `Word_Bit` | `tag_name` |
| Data type | `DISCRETE` | `data_type`. `STRING` is `Ascii_String` |
| Element | `V11:3` | `address`, here `V11/03` |
| Kind of block | `BBLOCK` | |
| Block | `V` | |

- Designer counts the bits of a `DLV` from 0 to 15 in decimal, and C-more's own import reads the number as octal. So its import of `DLV2000:10` gives bit 8 instead of bit 10, and that of `:8` and `:9` gives bit 0. The log has no message. `Device.read_tags` gives the bit that you see in Designer, `DLV2000/10(12)`.
- The three programs give an `SS` 64 characters and an `SL` 128, also if the block list of the file has another length. C-more warns about each `SL` in its import log. C-more Micro shortens both to 40.
- The minutes of a clock have the name `Minutes` in this file and in C-more, and `Minute` in Designer.
- C-more makes a tag of a row without a nickname, with the address as its name. `Device.read_tags` leaves the row out.
- C-more also imports the names that start with `$`. `Device.read_tags` leaves them out unless you pass `system_tags=True`.
- C-more 9.03 and the EA9 editor refuse a row with a block of the user, and C-more Micro makes an internal tag of it. `Device.read_tags` leaves the row out, and one warning lists the line, the name and the address of each such row.

## Bits and parts of an address

A tag can use one bit of a word, or a part of a timer or a counter. `Tag.address` and `tags.csv` have the text that you see in C-more's Tag Name Database. C-more's export has the same text, with the two exceptions below. A project does not store the text. It stores the address in four cells: `MemoryType`, `Address`, `Bit` and `Flag`. A `Bit` or a `Flag` of 255 means that the address has none.

C-more 9.03, the EA9 editor 6.80 and C-more Micro 4.51 showed the same texts and stored the same cells for these PLCs. C-more Micro does not have the driver for the S7. No PLC and no panel was connected.

| PLC | `ProtocolID` | What the tag uses | Text | Cells |
| --- | --- | --- | --- | --- |
| DirectLOGIC, ECOM or K-Sequence | 111 or 100 | Bit 3 of a word | `V2010/03(03)` | `V`, `2010`, 3, 255 |
| | | Bit 8 of a word | `V2010/08(10)` | `V`, `2010`, 8, 255 |
| | | Timer or counter bit | `T5`, `CT3` | `T`, `5`, 255, 255 |
| Do-more, built-in memory | 2510 | Bit of a word | `V10/03` | `V`, `10`, 3, 255 |
| | | Bit of a word of the DirectLOGIC memory | `DLV2000/08(10)` | `DLV`, `2000`, 8, 255 |
| | | Part of a timer, a counter or a clock | `T0.Done`, `T0.Acc` | `T.Done`, `0`, 255, 255 |
| Modbus TCP | 211 | Bit of a register | `40001/03` | `4`, `0001`, 3, 255 |
| MicroLogix, EtherNet/IP | 407 | Bit of a word | `N7:0/03` | `N`, `7:0`, 3, 255 |
| | | Part of a timer, a counter or a control block | `T4:0.DN` | `T`, `4:0`, 255, 2 |
| | | Bit of the word in such a part | `T4:0.ACC/03` | `T`, `4:0`, 3, 13 |
| Siemens S7, Ethernet | 903 | Bit of a byte | `M10/03` | `M`, `10`, 3, 255 |
| | | Bit of a byte in data block 1 | `DB.DBX1.0/03` | `DB.DBX`, `1.0`, 3, 255 |
| Productivity | 212 or 201 | Bit of a number | `S16000001/03` | `S16`, `000001`, 3, 255 |

A Do-more has no tag on a bit of a part, such as `T0.Acc/3`. The import makes an internal tag of it. An S7 and a Modbus device have no parts.

The fixtures are `plcs_tags.CSV`, which C-more 9.03 exported, and `plcs_cells.json`, the cells in its project. Both are in `tests/fixtures/cmore/v9.03/plcs/`.

### Where the export and the import differ

If you import C-more's export again, C-more adds no tag and changes no cell, except in the first of these cases:

- **A bit of a part in a MicroLogix.** C-more shows and exports `T4:0/03.ACC`. Its import reads that text as bit 3 of `T4:0` and drops the part. `tags.csv` has `T4:0.ACC/03`, which the import reads correctly. `push` refuses `T4:0/03.ACC`. The dialog "Tag Name - Add" does not offer such a bit, so only an import can have made the tag.
- **A Modbus address in C-more Micro.** The export has the character `'` before it: `'40001/03`. The Tag Name Database shows `40001/03`, and `tags.csv` has that text. The import accepts both. `read_tags_csv` removes the `'`.

### What `push` accepts

`push` stores the same cells as C-more's own import of `tags.csv`. The import accepts more than the dialog "Tag Name - Add" offers. For example, it accepts `V10/16` for a word with 16 bits. If the import cannot read an address, it makes an internal tag and warns only in its log. `push` accepts only an address and a data type that the dialog offers. The one exception is the bit of a part in a MicroLogix. `push` also accepts only a spelling that C-more was seen to read. It refuses any other one, and the message says why. These rules hold for every PLC in the table except a Productivity:

- **The letters** are as in the table. `v10` and `T0.DONE` are refused.
- **The bit** can have one digit. `V10/3` is the same address as `V10/03`, and `push` writes no change for it.
- **The bits of a DirectLOGIC** have two numbers. The first is decimal, and the one in brackets is octal. The import reads a single number as octal, so `V2010/10` is bit 8. `push` accepts a single number only from 0 to 7. For the others, write both, such as `V2010/08(10)`.
- **The other digits stay as they are.** C-more stores them as text, so `V10` and `V010` are two addresses. An address can have zeros at the start, but not more digits than the highest address: `V02010` and not `V002010`.
- **A Modbus address** has 5 or 6 digits. This is a rule of pycmore. C-more 9.03 also imports `0001` and `4000003`, and stores them with these digits. But a spreadsheet removes the zeros at the start of an address, and `12` can then be `00012` or `10002`. So `push` refuses another number of digits, unless a tag of the same PLC in the project already has that address.
- **A MicroLogix** has only one file of each of the types S, O and I. Write their addresses as `S:1`, `O:0` and `I1:0`. `push` also reads `O0:0` as `O:0`, as C-more's import does. It refuses `S2:1` and `I:0`, and names the right form. Only the files T, C and R have parts.
- **A string of a MicroLogix** in an `ST` file has up to 82 characters. C-more imported 82 and refused 84.
- **C-more Micro** stores a Modbus number with four digits, or five above 9999. `push` refuses `400010` there and tells you to write `40010`.

A bit of a CLICK is not in the table, because the dialog offers none. An import can make such a tag. C-more exports it as `DS9/03`, and `pull` writes the same text. `push` refuses to add or change it.

For any other PLC, nobody has tested these texts. `pull` writes a bit as `/3` and a flag as its number, such as `.2`. `push` refuses to add or change such a tag.

`plcs_spellings.json` in the folder of the fixtures has the cells that C-more 9.03 stored for about 2900 spellings of addresses.

## The CSV of C-more Micro

`read_tags_csv` also reads the CSV that C-more Micro Programming Software 4.51 exports. The fixtures are `tags.CSV` and `tags_quotes.CSV` in `tests/fixtures/cmore-micro/v4.51/tables/`. The columns, their order, the nine data types, the encoding and the line ends are those of C-more 9.03. These things differ:

| | C-more 9.03 | C-more Micro 4.51 |
| --- | --- | --- |
| Header | Quoted | Not quoted |
| Text cells | All quoted | Only `TagName` is quoted |
| A double quote in a tag name | Doubled | Not doubled: `"Bit "Q""` |
| `Retentive` | 0 or 1 | `False` or `True` |
| Order of the rows | Internal tags first | By data type |

`ProtocolID` is 107 for a CLICK on the serial port and 113 for a CLICK on Ethernet. For a Productivity, it is 212 or 201, as in C-more 9.03.

If another program saves the file, it can double the quotes inside a name. `read_tags_csv` cannot see that, and it then returns the name with both quotes.

C-more Micro also imports the file that `write_tags_csv` writes, so you need no other function for it. In a run with 19 tags, it imported every tag with its data type, its address, its length and Retentive. Among them were each data type, a name with a comma and a name with a double quote. The CLICK of the project was on the serial port, and the tags had `protocol_id` 107.

C-more Micro changes or refuses these tags:

- It writes a name in capitals. `Lower Température` becomes `LOWER TEMPÉRATURE`.
- It refuses a name of more than 40 characters, with "Error GUI-180" in its import log.
- It changes the length of a string tag without a message. A tag of 41, 42 or 128 characters got 40, and so did one of 39.

`write_tags_csv` checks the limits of C-more 9.03, so it does not refuse a name of 41 characters or a string tag of 42.

C-more Micro could not import a name with a double quote from a file in its own layout. For such a tag, use the file of `write_tags_csv`.
