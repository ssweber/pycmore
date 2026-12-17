# CLICK preset

C-more's Tag Name Database, Import, CSV Format "CLICK" reads the nickname CSV that CLICK and pyclickplc's `write_csv` write. `pycmore.click.tags_from_nicknames` returns the `Tag` objects that the preset creates from the same records. The evidence is `go-no-go/q2_click_nicknames.csv` and the export after the import, `go-no-go/q2_tags_after.CSV`, in `tests/fixtures/cmore/v9.03/`. The README there has the answer to question 2.

```python
from pyclickplc import read_csv
from pycmore.click import tags_from_nicknames
from pycmore.tags import format_tag_csv

tags = tags_from_nicknames(read_csv("nicknames.csv"))
data = format_tag_csv(tags)  # the bytes of the C-more export after the import
```

pyclickplc is an optional dependency: `pip install pycmore[click]`. `import pycmore` works without it.

## What the preset does

On import the preset sets Device to DEV001 and Protocol to AutomationDirect CLICK Ethernet. In the Q2 import, Overwrite Existing Tags was off.

| Nickname CSV | C-more tag |
| --- | --- |
| `Nickname` | `TagName`, unchanged |
| `Address` | `Address`, unchanged (`X001`, `C1`, `TXT1`) |
| `Data Type` | `DataType`, chosen by bank (table below) |
| `Initial Value` | dropped |
| `Retentive` | dropped. `Retentive` is 0 on every tag, also for the DS, DD, DF and TXT rows that say Yes |
| `Address Comment` | dropped. The tag database has no comment column |
| (none) | `ProtocolID` 113, `DeviceName` `DEV001`, `ArrayStart` 0, `ArrayEnd` 0 |
| (none) | `DataCount` 1, or 40 for a `TXT` row |

| Bank | CLICK `Data Type` | C-more `DataType` |
| --- | --- | --- |
| X, Y, C, T | `BIT` | `Discrete` |
| DS | `INT` | `Signed_int_16` |
| DD | `INT2` | `Signed_int_32` |
| DF | `FLOAT` | `Floating_PT_32` |
| TXT | `TEXT` | `Ascii_String` |

The fixture has one row per bank in this table, each with a distinct nickname. The go-no-go README also says that `X001_LBL` got "attribute R". The tag CSV has no column for that, so `Tag` has no field for it.

## Column mapping for the round trip

To compare a CLICK-layout file with a C-more-layout export (#16), map the records with `tags_from_nicknames`. Then compare the result with `read_tag_csv` of the export. The mapping:

| CLICK column | `Tag` field | C-more column |
| --- | --- | --- |
| `Address` | `address` | `Address` |
| `Nickname` | `tag_name` | `TagName` |
| `Data Type` | `data_type` | `DataType` |
| `Retentive` | `retentive`, always False | `Retentive` |
| `Initial Value`, `Address Comment` | none | none |

`tags_from_nicknames` skips a record with an empty nickname. It sorts the rest by bank (X, Y, C, T, DS, DD, DF, TXT) and then by address. In the fixture the export keeps the order of the CLICK file. No file shows what C-more does with a file in another order.

## Not confirmed

No file shows these. #16 has to find them out in C-more.

- The banks CT, SC, DH, XD, YD, TD, CTD and SD. `tags_from_nicknames` raises `ValueError` for a record with a nickname in one of them.
- A CLICK row with no nickname. The function skips it. No file shows whether the preset imports it, or with what name.
- The order of the export when the CLICK file lists the rows in another order than bank, then address.
- A `DataCount` for a `TXT` row other than 40. The fixture has only TXT1.
- The longest nickname and the nicknames that C-more refuses. CLICK limits a nickname to 24 characters, and the test candidate uses that length.
- What the preset does with a row whose address already has a tag, when Overwrite Existing Tags is on.
