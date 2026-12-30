# Tags and PLCs

This page shows how to make the tags for your screens. It starts with a CLICK, and the other PLCs follow. If you installed pycmore with `uv add`, write `uv run pycmore` for `pycmore`.

Each object names its tag. Pass the tags to `Panel(tags=...)`. All of them go into the file, and so does a `Tag` that you pass to an object. You can make them in three ways:

```python
from pycmore import Device, Tag, read_tags_csv

# From the nicknames that you exported from CLICK or ClickNick
plc = Device("click")
tags = plc.read_nicknames("nicknames.csv")

# From the project that you pulled
tags = read_tags_csv("plant/tags.csv")

# By hand
tags = [
    plc.tag("Pump Run", "Y1"),
    Tag("Batch Count", "Signed_int_32"),  # an internal tag of the panel
]
```

- The name of a tag is `tag.tag_name`. So `for tag in tags: lamp(tag.tag_name, tag=tag)` makes a lamp for each tag of a list. `read_tags_csv(...)` and `read_micro(...).tags` are dicts with the names as keys, so write `for tag in tags.values():` for them.
- `Device("click")` is a CLICK on Ethernet with the name `DEV001`, as in a new project of C-more. If the CLICK has another name in C-more, pass that name: `Device("click", "PRESS")`.
- In a new project, `ip="192.0.2.10"` sets the address of the CLICK. An import into your project keeps the address that the project has, and `add-screens` refuses the file if yours is another one.
- The import adds every tag of the file to your project, also a tag that no screen uses. So pass only the nicknames that the panel needs. [CLICK nicknames](nicknames.md#choose-the-nicknames) shows how to choose them.
- pycmore checks each tag before it writes the file. A name that is not in `tags` is an error. If a tag has the same name except for capitals, spaces, `_` or two swapped letters, the error suggests that tag. A number tag for a lamp is an error too.
- Two different tags with one name are an error, also in two `Panel` blocks whose screens go into one file.
- A button on an address that C-more can only read, such as X001, is an error. If two names on your screens have the same address, you get a warning. **For a DirectLOGIC, a Modbus device, a MicroLogix and a Siemens S7, pycmore checks neither.** Check these addresses yourself.
- `write_ea9(..., tags=...)` gives the same screens other addresses, for example for a second machine. Pass every tag of `Panel(tags=...)` that a screen uses, with the same data type. A `Tag` that you passed only to an object keeps its address, unless `tags` has one with its name.

## A Productivity

```python
from pycmore import Device
from pycmore.screens import PANEL_7IN, Panel, Screen, lamp, numeric_display, row

pack = Device("productivity", "PACK", ip="192.0.2.11")
tags = pack.read_tags("line_Basic.csv")
tags += [
    pack.tag("Pack_Speed", "S16-000001"),
    pack.tag("Pack_Count", "S16-000002", "Unsigned_int_16"),
    pack.tag("Pack_Fault", "S16-000003/4"),  # bit 4 of the number
    pack.tag("Pack_Name", "STR-000002", data_count=20),
]

with Panel(PANEL_7IN, tags=tags) as hmi:
    with Screen(1, "Packer"), row():
        lamp("Running", tag="Pack_Run")
        numeric_display("Speed", tag="Pack_Speed", suffix=" rpm")
```

- **The file.** The Productivity Suite writes `line_Basic.csv` next to the project `line` each time that you save. `read_tags` returns a tag for each row. It leaves out the more than 100 system tags that the Suite adds. Pass `system_tags=True` to get those too. It also leaves out a row with an address that C-more does not have, and a warning names its line.
- **One more tag:** use `tag` for a name that the file does not have. Two tags with one name are an error.
- **An address** is the System ID of the Suite, such as `S16-000001`, `AR1F32-000004(3)` or `DI-0.1.1.5`. `S16000001`, as C-more writes it, works too.
- **The data type** follows from the address. You pass one only to change the sign of a number.
- **A string** needs `data_count`, its Number of Characters in the Suite.
- **A C-more Micro** has only strings with an even number of characters up to 40, and names of up to 40 characters. If a tag does not fit and nothing uses it, `write_micro` leaves it out, and a warning lists it. If an object or an alarm uses it, `write_micro` raises `ValueError`. Change the string in the Suite, or change the tag: `dataclasses.replace(tag, data_count=40)`.
- **A button or an entry field** cannot write to `DI`, `MST`, `AIS32`, `AIF32`, `SBR`, `SWR` and `SSTR`. pycmore raises `ValueError` if one does.
- **To import the screens,** pass your project as `workspace`. Then run `add-screens` and `push`, as in [Into your project](screens-import.md). `push` adds the tags that your project lacks.

`Device("productivity serial", "PACK", station=3)` is a Productivity on the serial port. We have not tested whether C-more uses this `station`, so check it in C-more after the import.

C-more 9.03, the EA9 editor and C-more Micro imported such files on our computers. We have not tested them on a panel or with a Productivity. Which addresses are read-only comes from the help of C-more. [Tags of a Productivity](../formats/tags.md#tags-of-a-productivity) lists the address types.

## A Do-more

This section is for a BRX too, because Do-more Designer programs both. Write `"do-more"` for each of them.

```python
from pycmore import Device
from pycmore.screens import PANEL_7IN, Panel, Screen, lamp, numeric_display, row

line = Device("do-more", "LINE", ip="192.0.2.12")
tags = line.read_tags("line.csv")
tags += [
    line.tag("Line_Speed", "N20"),
    line.tag("Rinse_Done", "T20.Done"),
    line.tag("Line_Fault", "V21/3"),  # bit 3 of the word
    line.tag("Operator", "SS5", data_count=20),
]

with Panel(PANEL_7IN, tags=tags) as hmi:
    with Screen(1, "Line"), row():
        lamp("Pump", tag="Pump_Run")
        lamp("Rinse done", tag="Rinse_Done")
        numeric_display("Speed", tag="Line_Speed", suffix=" rpm")
        numeric_display("Mix time, s", tag="Mix_Time.Acc", decimals=3)
```

- **The file.** In Do-more Designer, choose File > Export > C-more Tags with "Built-ins Only", and check "All Nicknames". Without that check mark, Designer exports only the nicknames that the program uses. A second export of the same session leaves out the tags of the first, unless you press "UN-Ignore" before it.
- **What `read_tags` leaves out.** A tag needs a nickname. The file also has a row for each address that the program uses without one, and `read_tags` leaves those out. It also leaves out the names that Designer itself gives, such as `$FirstScan`. Pass `system_tags=True` to get those. If the driver does not have an address, a warning names its line. If no nickname is left, a warning says what to check in Designer.
- **What Designer leaves out,** without a message: a nickname on a part of an address other than a bit, such as `D11:R`, `V12:UB0` or `V20:SD`, and one on `RX` or `RY`. C-more's driver has no such address. In the PLC program, copy the value to an address of its own, and make a tag of that one.
- **A timer, a counter or a clock** has a tag for each part. The nickname `Mix_Time` gives `Mix_Time.Acc` and `Mix_Time.Done`. The `Acc` of a timer counts milliseconds, so `decimals=3` shows it in seconds. That comes from the texts in Do-more Designer 2.11. We have not checked it with a PLC.
- **An address** is one of the built-in memory, such as `V10`, `X0`, `T10.Done` or `UDT2.Minutes`. `V21:3`, as Designer writes a bit, is the same as `V21/3`. For a bit from 8 to 15 of a `DLV`, use `read_tags` or `tag` and not C-more's own import of the file, because that import takes another bit: bit 8 for `DLV2000:10`. If you already imported such a file in C-more, check each `DLV` tag with a bit from 8 to 15 there, and correct it.
- **The data type** follows from the address, as in the export: V is unsigned, N and D are signed, and R is a real number. You can pass another one that C-more offers, such as `line.tag("Offset", "V30", "Signed_int_16")`.
- **A string** has 64 characters in SS and 128 in SL, unless you pass `data_count`. A C-more Micro has at most 40. If a longer one is on a screen, `write_micro` raises `ValueError`. Change the tag: `dataclasses.replace(tag, data_count=40)`. If nothing uses it, `write_micro` leaves it out, and a warning lists it.
- **A button or an entry field** cannot write to the bits of a timer or a counter, such as `T10.Done`, nor to `SDT`, `LastMSG` and `LastERR`. pycmore raises `ValueError` if one does.
- **To import the screens,** pass your project as `workspace`. Then run `add-screens` and `push`, as in [Into your project](screens-import.md).

pycmore makes tags only for the C-more driver "Do-more Ethernet (Built-in memory only)". That driver cannot reach a memory block that you added in Designer, or a PID loop. For those, C-more has the driver for symbolic addresses, and pycmore does not write its tags. `read_tags` refuses an export with "Symbolic (All)".

C-more 9.03, the EA9 editor and C-more Micro stored the same tags for our files as for the export itself, except for those bits of a `DLV`. We have not tested them on a panel or with a Do-more or a BRX. Which addresses are read-only comes from the help of C-more. [Tags of a Do-more](../formats/tags.md#tags-of-a-do-more) lists the memory types.

## Several PLCs

Make a `Device` with its own name for each PLC. The names are those that the PLCs have in C-more:

```python
from pycmore import Device
from pycmore.screens import PANEL_7IN, Panel, Screen, lamp, row

press = Device("click", "PRESS", ip="192.0.2.10")
oven = Device("click", "OVEN", ip="192.0.2.11")
mixer = Device("click serial", "MIXER", station=3)
tags = [
    press.tag("Press_Run", "Y1"),
    oven.tag("Oven_Run", "Y1"),
    mixer.tag("Mixer_Run", "Y1"),
]

with Panel(PANEL_7IN, tags=tags) as hmi:
    with Screen(1, "Line"), row():
        lamp("Press", tag="Press_Run")
        lamp("Oven", tag="Oven_Run")
        lamp("Mixer", tag="Mixer_Run")
```

- **The names of the tags must differ**, because an object names only its tag. If two CLICKs run the same program, give each one a prefix: `press.read_nicknames("nicknames.csv", prefix="Press_")`.
- **`"click serial"`** is a CLICK on the serial port, and `station` is its number there. Set the baud rate and the port in C-more.
- **A Productivity and a Do-more** can be beside a CLICK, also on one screen. [A Productivity](#a-productivity) and [A Do-more](#a-do-more) show how to make their tags.
- **For another kind of PLC**, take the tags from your project, as in [A Modbus device or another PLC](#a-modbus-device-or-another-plc).
- **If you import the screens into your project**, pass `workspace=`. [The numbers of the PLCs](screens-import.md#the-numbers-of-the-plcs) says why.

C-more 9.03, the EA9 editor and C-more Micro imported such files on our computers. We have not tested several PLCs on a panel, and we have not tested `station` with a CLICK.

## A Modbus device or another PLC

`Device` cannot make the tags of a PLC that is no CLICK, Productivity or Do-more. Take them from your project instead. Add the PLC and its tags in C-more, and run `pycmore pull drive`. For a drive with Modbus TCP, the file `drive/tags.csv` then has rows like these:

```csv
"ProtocolID","DeviceName","TagName","DataType","DataCount","Retentive","Address","ArrayStart","ArrayEnd"
211,"DRIVE","Drive_Speed","Unsigned_int_16",1,0,"40001",0,0
211,"DRIVE","Drive_Fault","Discrete",1,0,"40002/03",0,0
211,"DRIVE","Drive_Run","Discrete",1,0,"00001",0,0
```

`40002/03` is bit 3 of the register 40002. This script makes a screen with the three tags:

```python
from pycmore import read_tags_csv
from pycmore.screens import PANEL_7IN, Panel, Screen, lamp, numeric_display, row, write_ea9

tags = read_tags_csv("drive/tags.csv")

with Panel(PANEL_7IN, tags=tags) as hmi:
    with Screen(101, "Drive"), row():
        lamp("Drive", tag="Drive_Run", on="RUNNING", off="STOPPED")
        lamp("Fault", tag="Drive_Fault", role="danger", on="FAULT", off="OK")
        numeric_display("Speed", tag="Drive_Speed", suffix=" rpm")

hmi.save_preview("preview")
write_ea9("drive.eap9", hmi, workspace="drive")
```

- **`workspace=` is necessary here.** The file gets the settings of the PLC from it.
- **To add a tag**, write a row into `drive/tags.csv` and run `pycmore push drive`. This works for the PLCs in [Bits and parts of an address](../formats/tags.md#bits-and-parts-of-an-address). For any other PLC, add the tag in C-more and pull again.
- **For a C-more Micro**, pull from C-more Micro and write the file with `write_micro`. Or use the tags of a saved project: `read_micro("old.mgp").tags`.

We have not tested this on a panel or with a Modbus device.
