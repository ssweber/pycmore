# Tags and PLCs

Each object on a screen names its tag. Make the tags first, and pass them to `Panel(tags=tags)`:

```python
from pycmore import Device, Tag, read_tags_csv

# From the nicknames that you exported from CLICK or ClickNick
plc = Device("click")  # a CLICK on Ethernet with the name DEV001
tags = plc.read_nicknames("nicknames.csv")

# From the project that you pulled, as a dict by name
tags = read_tags_csv("plant/tags.csv")

# By hand
tags = [
    plc.tag("Pump Run", "Y1"),
    Tag("Batch Count", "Signed_int_32"),  # an internal tag of the panel
]
```

- **The name of the PLC:** write the one that it has in C-more, such as `Device("click", "PRESS")`.
- **The address:** pass `ip="192.0.2.10"` for a new project. An import into your project keeps the address that the project has.
- **Pass only the tags that the panel needs.** The import adds all of them to your project. [Choose the nicknames](nicknames.md#choose-the-nicknames) shows how.
- **A second machine:** `write_ea9("line2.eap9", hmi, tags=line2_tags)` writes the same screens with other addresses. Pass every tag that a screen uses. A `Tag` that you passed only to an object keeps its old address, unless `line2_tags` has one with its name.

pycmore refuses a name that is not in `tags`, and suggests a similar one. For a CLICK, a Productivity and a Do-more, it also refuses a button on a read-only address such as X001, and warns if two tags have one address. **For any other PLC, check the addresses yourself.**

## Several PLCs

Give each PLC a `Device` with the name that it has in C-more:

```python
from pycmore import Device
from pycmore.screens import PANEL_7IN, Panel, Screen, lamp, row

press = Device("click", "PRESS", ip="192.0.2.10")
oven = Device("click", "OVEN", ip="192.0.2.11")
mixer = Device("click serial", "MIXER", station=3)  # on the serial port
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

- **The names of the tags must differ**, because an object names only its tag. If two CLICKs run the same program, add a prefix: `press.read_nicknames("nicknames.csv", prefix="Press_")`.
- **If you import the screens into your project**, pass `workspace=`. Otherwise a button can run [the wrong machine](screens-import.md#the-right-plc).
- **For a PLC on the serial port**, set the baud rate and the port in C-more, and check the station there.

The three programs imported such files. Nobody has tested several PLCs on a panel.

## A Productivity

```python
from pycmore import Device
from pycmore.screens import PANEL_7IN, Panel, Screen, lamp, numeric_display, row

pack = Device("productivity", "PACK", ip="192.0.2.11")

# The Productivity Suite writes this file next to the project "line" at each save.
tags = pack.read_tags("line_Basic.csv")

# Tags that the file does not have
tags += [
    pack.tag("Pack_Speed", "S16-000001"),  # the System ID in the Suite
    pack.tag("Pack_Count", "S16-000002", "Unsigned_int_16"),
    pack.tag("Pack_Fault", "S16-000003/4"),  # bit 4 of the number
    pack.tag("Pack_Name", "STR-000002", data_count=20),  # the Number of Characters
]

with Panel(PANEL_7IN, tags=tags) as hmi:
    with Screen(1, "Packer"), row():
        lamp("Running", tag="Pack_Run")
        numeric_display("Speed", tag="Pack_Speed", suffix=" rpm")
```

- **`read_tags` leaves out** the system tags of the Suite, and warns about each row with an address that C-more does not have. To get the system tags too, pass `system_tags=True`.
- **A button or an entry field** cannot write to `DI`, `MST`, `AIS32`, `AIF32`, `SBR`, `SWR` and `SSTR`.
- **On a C-more Micro**, a string has at most 40 characters and an even number of them. Change it in the Suite, or in your code: `dataclasses.replace(tag, data_count=40)`.
- **On the serial port**, write `Device("productivity serial", "PACK", station=3)`. Check the station in C-more after the import.

The three programs imported such files. We have not tested them on a panel or with a Productivity. [Tags of a Productivity](../formats/tags.md#tags-of-a-productivity) lists the addresses.

## A Do-more

Do-more Designer programs a BRX too, so write `"do-more"` for both.

```python
from pycmore import Device
from pycmore.screens import PANEL_7IN, Panel, Screen, lamp, numeric_display, row

line = Device("do-more", "LINE", ip="192.0.2.12")

# In Designer: File > Export > C-more Tags, with "Built-ins Only" and "All Nicknames"
tags = line.read_tags("line.csv")

# Tags that the file does not have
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

- **A tag is missing?** It needs a nickname in Designer. A second export in the same session leaves out the tags of the first, unless you press "UN-Ignore" before it.
- **Designer leaves out** a nickname on a part of an address, such as `D11:R` or `V12:UB0`, and one on `RX` or `RY`, without a message. Copy the value to an address of its own in the PLC program.
- **A timer** has a tag for each part: `Mix_Time.Acc` counts milliseconds, so `decimals=3` shows seconds. That comes from the texts in Designer. We have not checked it with a PLC.
- **A bit from 8 to 15 of a `DLV`:** use `read_tags` or `tag`, and not C-more's own import of the file, because that import takes another bit. If you imported such a file in C-more, check these tags there.
- **A button or an entry field** cannot write to a bit of a timer or a counter, such as `T10.Done`, nor to `SDT`, `LastMSG` and `LastERR`.
- **On a C-more Micro**, a string has at most 40 characters: `dataclasses.replace(tag, data_count=40)`.

pycmore uses the C-more driver "Do-more Ethernet (Built-in memory only)". It cannot reach a PID loop or a memory block that you added in Designer.

The three programs imported such files. We have not tested them on a panel or with a Do-more or a BRX. [Tags of a Do-more](../formats/tags.md#tags-of-a-do-more) lists the addresses.

## A Modbus device or another PLC

`Device` cannot make the tags of another PLC, so take them from your project. Add the PLC and its tags in C-more, and pull:

```bash
# Copy the PLC and its tags into the folder drive.
pycmore pull drive
```

For a drive with Modbus TCP, `drive/tags.csv` then has rows like these. `40002/03` is bit 3 of the register 40002:

```csv
"ProtocolID","DeviceName","TagName","DataType","DataCount","Retentive","Address","ArrayStart","ArrayEnd"
211,"DRIVE","Drive_Speed","Unsigned_int_16",1,0,"40001",0,0
211,"DRIVE","Drive_Fault","Discrete",1,0,"40002/03",0,0
211,"DRIVE","Drive_Run","Discrete",1,0,"00001",0,0
```

This script makes a screen with the three tags:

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
write_ea9("drive.eap9", hmi, workspace="drive")  # The file gets the PLC from the folder.
```

- **To add a tag**, write a row into `drive/tags.csv` and run `pycmore push drive`. [This table](../limits.md#plcs) says for which PLCs that works. For the others, add the tag in C-more and pull again.
- **For a C-more Micro**, use `write_micro`. You can also take the tags of a saved project: `read_micro("old.mgp").tags`.

We have not tested this on a panel or with a Modbus device.

## Next steps

- [Into your project](screens-import.md): add the tags and import the screens
- [CLICK nicknames](nicknames.md): nicknames that change later
