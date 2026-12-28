# CLICK preset

C-more's Tag Name Database, Import, CSV Format "CLICK" reads the nickname CSV that CLICK and pyclickplc's `write_csv` write. `Device.read_nicknames` returns the `Tag` objects that the preset creates from the same file. `Device.tag` returns the tag for one nickname and address. It is the pycmore counterpart of pyclickplc's `make_address_record`. The evidence is `go-no-go/q2_click_nicknames.csv` and the export after the import, `go-no-go/q2_tags_after.CSV`, in `tests/fixtures/cmore/v9.03/`. The README there has the answer to question 2.

```python
from pycmore import Device, format_tags_csv

plc = Device("click")
tags = plc.read_nicknames("nicknames.csv")
text = format_tags_csv(tags)  # the text of the C-more export after the import

pump = plc.tag("Pump Run", "y1")  # a Discrete tag with the address Y001
other = Device("click", "DEV002").read_nicknames("line2.csv", prefix="L2_")
```

`Device.tag` accepts an address in any form that pyclickplc's `parse_address` accepts, and stores it as CLICK displays it. `Device("click")` has the name DEV001 and the protocol 113, the values that the preset set in the Q2 import.

pyclickplc is an optional dependency. `uv add "pycmore[click]"` or `pip install "pycmore[click]"` installs it. `import pycmore` works without it. `Device.tag` and `Device.read_nicknames` raise `ImportError` without it.

## What the preset does

In the Q2 import the preset set Device to DEV001 and Protocol to AutomationDirect CLICK Ethernet. Overwrite Existing Tags was off.

In the round trips of issue #16, the Import dialog showed CSV Format CLICK as soon as it had read the nickname CSV, and Device stayed at `-Default-`. In a run whose `result.json` is not in the repository, the runner left Device at `-Default-`, and the import failed with "Error GUI-007 : Select a device". In the committed `click` runs, the runner selected DEV001, and the import worked. If you import a nickname CSV, check that Device names your CLICK device.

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

To compare a CLICK-layout file with a C-more-layout export (#16), make the tags with `Device.read_nicknames`. Then compare the result with the values of the dict that `read_tags_csv` returns for the export. The mapping:

| CLICK column | `Tag` field | C-more column |
| --- | --- | --- |
| `Address` | `address` | `Address` |
| `Nickname` | `tag_name` | `TagName` |
| `Data Type` | `data_type` | `DataType` |
| `Retentive` | `retentive`, always False | `Retentive` |
| `Initial Value`, `Address Comment` | none | none |

`Device.read_nicknames` skips a record with an empty nickname, and a record with one of CLICK's own system nicknames, such as `_Always_ON` at SC1. It sorts the rest by bank (X, Y, C, T, DS, DD, DF, TXT) and then by address. In the fixture the export keeps the order of the CLICK file. No file shows what C-more does with a file in another order.

## What the round trips showed

The round trips of issue #16 imported `click.csv` into CM5-T4W and CM5-T7W projects. pyclickplc's `write_csv` wrote that file from the records of `build_candidate_records` in `tests/click_candidates.py`. The CSV Tag Name Database export after each import was byte for byte the text that `format_tags_csv(Device("click").read_nicknames(records))` returns. The runs are in `tests/fixtures/cmore/v9.03/roundtrip/`, and their README lists them.

The records cover the first and last address of the X, Y, C, T, DS, DD, DF and TXT banks. Their nicknames hold a comma, a double quote, letters that cp1252 has outside ASCII, a double space, a leading digit, only digits (`007`) and 24 characters. Some records have Retentive Yes, an initial value or an address comment. C-more dropped those values. Both TXT tags got `DataCount` 40.

## Not confirmed

No file shows these.

- The banks CT, SC, DH, XD, YD, TD, CTD and SD. `Device.read_nicknames` raises `ValueError` for a nickname in one of them, unless it is one of CLICK's system nicknames. `Device.tag` accepts an address in CT, DH, TD or CTD if you pass `data_type`. It raises `ValueError` for any address in the others.
- A CLICK row with no nickname. The function skips it. No file shows whether the preset imports it, or with what name.
- The order of the export when the CLICK file lists the rows in another order than bank, then address.
- A nickname that CLICK refuses but C-more might accept, such as one longer than 24 characters.
- What the preset does with a row whose address already has a tag, when Overwrite Existing Tags is on.
