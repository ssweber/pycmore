# Screens from Python

Write the screens of a panel as Python code, look at a preview, and import them into your C-more project. The [cheat sheet](cheatsheet.md) has the panels, every object and what costs time on one page.

**This is early work.** The module `pycmore.screens` can change in any release. One project of test screens has run on a CM5-T4W. Nobody has run one on another panel.

You need Windows, Python 3.11 or later and C-more 9.03. For a C-more Micro, you need C-more Micro 4.51 instead, and for an EA9 panel the [EA9 editor 6.80](#import-into-an-ea9-project). pycmore makes tags of a CLICK, a Productivity or a Do-more, and internal tags. It writes the tags of another PLC only if your project has them. Install pycmore 0.2 or later with `pip install "pycmore[click]"`.

## A complete example

Open your project in C-more. In a terminal, copy its tags into a folder:

```text
> pycmore pull plant
Pulled plant.cmpv into plant:
  4 tags
  1 message
  1 event
Wrote AGENTS.pycmore.md, cmore-cheatsheet.md, AGENTS.md and CLAUDE.md for AI agents.
```

If you only want to try pycmore, you need no project. Skip this step, and leave out `workspace="plant"` at the end of the script. Also skip `add-screens` and `push` below. The file then has a CLICK with the name `DEV001` on Ethernet, without an IP address. Pass `ip=` to `Device`, or set the address in C-more.

Then run this script next to the folder `plant`:

```python
from pycmore import Device
from pycmore.screens import PANEL_7IN, button, lamp, numeric_display
from pycmore.screens import panel, row, screen, write_ea9

plc = Device("click")
tags = [
    plc.tag("Jog", "C1"),  # a bit
    plc.tag("Speed", "DS1"),  # a whole number
]

with panel(PANEL_7IN, tags=tags) as hmi:
    with screen(1, "Conveyor"):
        with row():
            button("Jog", tag="Jog")
            lamp("Jogging", tag="Jog")
            numeric_display("Speed, rpm", tag="Speed")

hmi.save_preview("preview")
write_ea9("conveyor.eap9", hmi, workspace="plant")
```

`save_preview` saves `preview/1 - Conveyor.svg`. It also writes `preview/index.html`, one page with all screens and the warnings about them. Open it in a browser:

![A screen with a Jog button, a lamp and a number in one row](images/conveyor.svg)

You gave no position, size, color or font. `row` places the objects from left to right. The tag `Jog` is on while the operator presses the button. The number has room for five digits, because the tag at `DS1` can need five. The preview has no values from the PLC, so it shows digits such as 12345. To see a real situation, pass the values of your tags, such as `values={"Jog": True, "Speed": 850}`.

These names are for files in the folder in which you run Python. Some editors run a script in another folder. If you want the files beside the script, write `HERE = Path(__file__).parent` at its top and `from pathlib import Path` above that, and pass `HERE / "preview"`, `HERE / "conveyor.eap9"` and `HERE / "plant"`.

`write_ea9` writes `conveyor.eap9`, a project file with the screen and the two tags. `workspace="plant"` gives the file the CLICK of your project, with the address that it has there. If the folder has a `conveyor.eap9` already, `write_ea9` replaces it without asking, also if pycmore did not write it.

Compare the tags of the file with your project, and add the two tags to it:

```bash
pycmore add-screens conveyor.eap9 plant
pycmore push plant
```

Save the project in C-more. Then convert the file, so that C-more can import it:

```bash
pycmore convert-screens conveyor.eap9
```

This makes `conveyor.cmpv`. When you convert the file again after a change, add `--force` to replace the old one. Import the screen in C-more:

1. Choose File > Import > Project Data and open `conveyor.cmpv`.
2. Tick Screen Data and Tag Name Database, and nothing else. Select all screens and press OK.

[Into your project](#into-your-project) has all the steps up to the running panel.

## Tags

Each object names its tag. Pass the tags to `panel(tags=...)`. All of them go into the file, and so does a `Tag` that you pass to an object. You can make them in three ways:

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
- Two different tags with one name are an error, also in two `panel` blocks whose screens go into one file. A button on an address that C-more can only read, such as X001, is an error too.
- If two names on your screens have the same address, you get a warning.
- `write_ea9(..., tags=...)` gives the same screens other addresses, for example for a second machine. Pass every tag of `panel(tags=...)` that a screen uses, with the same data type. A `Tag` that you passed only to an object keeps its address, unless `tags` has one with its name.

### A Productivity

```python
from pycmore import Device
from pycmore.screens import PANEL_7IN, lamp, numeric_display, panel, row, screen

pack = Device("productivity", "PACK", ip="192.0.2.11")
tags = pack.read_tags("line_Basic.csv")
tags += [
    pack.tag("Pack_Speed", "S16-000001"),
    pack.tag("Pack_Count", "S16-000002", "Unsigned_int_16"),
    pack.tag("Pack_Fault", "S16-000003/4"),  # bit 4 of the number
    pack.tag("Pack_Name", "STR-000002", data_count=20),
]

with panel(PANEL_7IN, tags=tags) as hmi:
    with screen(1, "Packer"), row():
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
- **To import the screens,** pass your project as `workspace`. Then run `add-screens` and `push` as for a CLICK. `push` adds the tags that your project lacks.

`Device("productivity serial", "PACK", station=3)` is a Productivity on the serial port. We have not tested whether C-more uses this `station`, so check it in C-more after the import.

C-more 9.03, the EA9 editor and C-more Micro imported such files on our computers. We have not tested them on a panel or with a Productivity. Which addresses are read-only comes from the help of C-more. [Tags of a Productivity](../formats/tags.md#tags-of-a-productivity) lists the address types.

### A Do-more

This section is for a BRX too, because Do-more Designer programs both. Write `"do-more"` for each of them.

```python
from pycmore import Device
from pycmore.screens import PANEL_7IN, lamp, numeric_display, panel, row, screen

line = Device("do-more", "LINE", ip="192.0.2.12")
tags = line.read_tags("line.csv")
tags += [
    line.tag("Line_Speed", "N20"),
    line.tag("Rinse_Done", "T20.Done"),
    line.tag("Line_Fault", "V21/3"),  # bit 3 of the word
    line.tag("Operator", "SS5", data_count=20),
]

with panel(PANEL_7IN, tags=tags) as hmi:
    with screen(1, "Line"), row():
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
- **To import the screens,** pass your project as `workspace`. Then run `add-screens` and `push` as for a CLICK.

pycmore makes tags only for the C-more driver "Do-more Ethernet (Built-in memory only)". That driver cannot reach a memory block that you added in Designer, or a PID loop. For those, C-more has the driver for symbolic addresses, and pycmore does not write its tags. `read_tags` refuses an export with "Symbolic (All)".

C-more 9.03, the EA9 editor and C-more Micro stored the same tags for our files as for the export itself, except for those bits of a `DLV`. We have not tested them on a panel or with a Do-more or a BRX. Which addresses are read-only comes from the help of C-more. [Tags of a Do-more](../formats/tags.md#tags-of-a-do-more) lists the memory types.

### Several PLCs

Make a `Device` with its own name for each PLC. The names are those that the PLCs have in C-more:

```python
from pycmore import Device
from pycmore.screens import PANEL_7IN, lamp, panel, row, screen

press = Device("click", "PRESS", ip="192.0.2.10")
oven = Device("click", "OVEN", ip="192.0.2.11")
mixer = Device("click serial", "MIXER", station=3)
tags = [
    press.tag("Press_Run", "Y1"),
    oven.tag("Oven_Run", "Y1"),
    mixer.tag("Mixer_Run", "Y1"),
]

with panel(PANEL_7IN, tags=tags) as hmi:
    with screen(1, "Line"), row():
        lamp("Press", tag="Press_Run")
        lamp("Oven", tag="Oven_Run")
        lamp("Mixer", tag="Mixer_Run")
```

- **The names of the tags must differ**, because an object names only its tag. If two CLICKs run the same program, give each one a prefix: `press.read_nicknames("nicknames.csv", prefix="Press_")`.
- **`"click serial"`** is a CLICK on the serial port, and `station` is its number there. Set the baud rate and the port in C-more.
- **A Productivity and a Do-more** can be beside a CLICK, also on one screen. [A Productivity](#a-productivity) and [A Do-more](#a-do-more) show how to make their tags.
- **For another kind of PLC**, take the tags from your project, as in [A Modbus device or another PLC](#a-modbus-device-or-another-plc).
- **If you import the screens into your project**, pass `workspace=`. [The numbers of the PLCs](#the-numbers-of-the-plcs) says why.

C-more 9.03, the EA9 editor and C-more Micro imported such files on our computers. We have not tested several PLCs on a panel, and we have not tested `station` with a CLICK.

### A Modbus device or another PLC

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
from pycmore.screens import PANEL_7IN, lamp, numeric_display, panel, row, screen, write_ea9

tags = read_tags_csv("drive/tags.csv")

with panel(PANEL_7IN, tags=tags) as hmi:
    with screen(101, "Drive"), row():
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

## Rows, columns, grids and groups

```python
from pycmore import Device
from pycmore.screens import PANEL_7IN, button, grid, group, lamp, numeric_display, numeric_entry
from pycmore.screens import panel, row, screen, spacer

plc = Device("click")
tags = [plc.tag(f"Valve{n}", f"C{n}") for n in range(1, 7)] + [
    plc.tag("Level", "DS1"),
    plc.tag("Setpoint", "DS2"),
]

with panel(PANEL_7IN, tags=tags) as hmi:
    with screen(1, "Rows"):
        with row():
            button("Open 1", tag="Valve1")
            button("Open 2", tag="Valve2", width=240)
            spacer()
            button("Open 3", tag="Valve3")
        with row(grow=1):
            button("Open 4", tag="Valve4", grow=1)
            button("Open 5", tag="Valve5", grow=2)
    with screen(2, "Groups"):
        with row():
            with group("Tank", grow=1):
                numeric_display("Level, mm", tag="Level")
                numeric_entry("Setpoint, mm", tag="Setpoint", limits=(0, 2000), horizontal="stretch")
            with group("Valves", grow=2):
                with grid(3):
                    for n in range(1, 7):
                        lamp(f"Valve {n}", tag=f"Valve{n}", on="OPEN", off="NOT OPEN", horizontal="stretch")

hmi.save_preview("preview")
```

![Two rows. The buttons of the second row fill the rest of the screen, and the right one is twice as wide](images/rows.svg)

![Two groups with a label each. The right one has a grid of six lamps](images/groups.svg)

A screen places its objects from top to bottom, as `column` does. `row` places them from left to right. `grid(3)` fills three equal columns, row by row. `group` is a column with a label and a panel behind it.

| You write | What the object does |
|---|---|
| nothing | It has the standard size for the panel. A number gets wider if its longest value needs more room. An object gets higher if a label with line breaks needs more room. |
| `width=240`, `height=100` | It has that size in pixels. |
| `grow=1` | It fills the space that is left, in both directions. `grow=2` gets twice as much of the row or column. |
| `horizontal="stretch"` | It is as wide as its column or its grid cell, and keeps its height. In a row, `vertical="stretch"` does the same for the height. |
| `at=(x, y, width, height)` | It has an exact place, counted from the corner of the block around it. On a screen, that is the corner below the title bar. |

The label above an object is its first argument. With `""`, the object has no label. Its standard height is then lower, but never below 60 pixels. [The setpoints](examples.md#setpoints) use that for a table with one line of headings. `group("")` is a panel without a label.

`spacer()` adds empty space, and it pushes what follows to the end of the row. `row`, `column`, `grid`, `group` and `stack` accept these options too.

### More objects

```python
from pycmore import Device
from pycmore.screens import PANEL_7IN, alarm_list, button, gauge, lamp, panel, row, screen
from pycmore.screens import selector, switch, text, when

plc = Device("click")
tags = [
    plc.tag("Auto", "C1"),
    plc.tag("Reverse", "C2"),
    plc.tag("Fault", "C3"),
    plc.tag("Speed", "DS1"),
    plc.tag("Mode", "DS2"),
]

with panel(PANEL_7IN, tags=tags) as hmi:
    with screen(1, "Mixer", next="Alarms"):
        with row():
            switch("Automatic", tag="Auto")
            button("Forward", on="Reverse", tag="Reverse", action="toggle")
            lamp("Fault", tag="Fault", role="danger", on="FAULT", off="OK")
            text("Too fast", width=160, visible=when("Speed", ">", 1500))
        with row(grow=1):
            gauge("Speed, rpm", tag="Speed", limits=(0, 1800), grow=1)
            selector("Mode", tag="Mode", states={1: "Off", 2: "Slow", 4: "Fast"}, grow=1)
    with screen(2, "Alarms", back="Mixer"):
        alarm_list(grow=1)

hmi.save_preview("preview")
```

![A switch, a button, a lamp, a text, a gauge and a selector with three buttons](images/objects.svg)

- A `button` keeps its tag on only while the operator presses it. With `action="toggle"`, each press changes the tag to its other state. Such a button looks the same in both states unless you pass `on=`. Then pycmore gives a warning, unless something else on the screen shows the tag. [`ActionName`](../reference/api/screens.md#pycmore.screens.ActionName) lists the other actions.
- A `button` with the tag of an output, such as Y1, writes the output itself. If the PLC program writes it too, the press has no effect or only a short one. So on a page that turns on outputs by hand, give each button a bit of its own, such as C1. [Inputs and outputs](examples.md#inputs-and-outputs) shows such a page.
- `button("Start", tag="Pump1_Start", lamp="Pump1_Run", on="Runs")` writes one bit and shows another. It has the text "Runs" and the color of a running pump only while Pump1_Run is on. That color is the one of the role `success`, which a button with `lamp=` has if you pass no `role=`. A Stop keeps its color in both states, so pass `on=` there. Use `lamp=` if your PLC decides whether a press has an effect. The operator then sees that the pump runs, and not only that the button was pressed.
- `picture_button("gear.png", tag="Setup")` is a button with a picture from a PNG or BMP file. With `on=` and `off=`, it has a picture for each state of its bit. With `lamp=`, its pictures show the state of another bit, and its color stays the same. `role="stop"` gives it the color of a Stop.
- An `alarm_list` shows the active alarms. An alarm that ends leaves the list, also if nobody has confirmed it. To keep such an alarm in sight, add a list with `alarm_list(history=True)`.
- `visible=` takes a Discrete tag, or a comparison with `when`. The object shows only while it is on or true.
- The numbers of a `selector` are 1, 2, 4, 8 and so on, because C-more gives each button one bit.
- For Hand, Off and Auto with a bit for Hand and one for Auto, use `selector("Pump 1", tags={"P1_Hand": "Hand", "P1_Auto": "Auto"}, off="Off")`. Its first button is Off and turns both bits off. Off is not a Stop. For a Stop, add a `button` with `role="stop"`.
- With `tags=`, two bits of a `selector` can be on at the same time. The PLC can turn both on, and for a press the panel writes one bit after the other. Both buttons are then lit, and Off is not. So use the bits in the PLC in a way that only one of them counts.
- A `lamp` is a status with a color, such as RUN in green. With `look="lock"`, it is [a drawing](#drawings-of-a-lamp) of C-more Micro. A `text_display` is words to read. It shows the text in a tag, one of two texts for a bit, or a text for each number.
- `numeric_display`, `numeric_entry`, `gauge`, `bar` and `slider` accept `digits=` and `decimals=`. Their `limits=` are the numbers that the operator sees, and so are the `zones=` of a `gauge`. A `bar` has one color and no `zones=`. With `numeric_entry("Level, %", tag="Level", limits=(0, 100), decimals=1)`, the operator can enter 0.0 to 100.0. If the tag holds whole numbers, C-more only puts a point into the number, so the PLC gets 505 for 50.5. Then pass the same `decimals=` to each object of the tag. pycmore gives a warning if one object shows 505 as 50.5 and another one as 505 or 5.05. If a tag sets the point of an object, pycmore can only compare it with an object without a point.
- If the tag of a `numeric_display` can have more digits than `digits=`, pycmore gives a warning. If your PLC never sends such a number, say so with `limits=`, as in `digits=3, limits=(0, 999)`. The warning then ends. Nothing checks this promise, and C-more does not get it.
- A `trend`, an `up_down`, a recipe and `when` use the number in the tag, such as 505 for 50.5. In a new project, use a floating point tag for a number with a point, because the tag then has 50.5. `when` refuses such a tag, so let the PLC compare it. If an object shows whole numbers with decimals, a warning asks you to check these numbers. `index.html` of `save_preview` lists them all. The warning stays when they are right. To avoid it, pass what the operator reads as a `Decimal` of Python's `decimal` module, such as `Decimal("50.5")` for 505. Write the quotes and each digit that the operator reads, as in `Decimal("50.0")`. If every object that shows the tag scales it or gets its point from a tag, pass the number in the tag. Pass the tags to `panel(tags=...)`, because pycmore must know their types.

Here the PLC writes a number for each step, and the panel shows its text. The step 9 has the color of a fault:

```python
from pycmore.screens import PANEL_7IN, panel, row, screen, text_display
from pycmore.tags import Tag, TagDataType

tags = [Tag("Step", TagDataType.SIGNED_INT_16), Tag("Guard_Open", TagDataType.DISCRETE)]
STEPS = {0: "Ready", 1: "Filling", 2: "Heating", 9: "Too hot"}

with panel(PANEL_7IN, tags=tags) as hmi:
    with screen(1, "Mixer"), row():
        text_display("Step", tag="Step", states=STEPS, roles={9: "danger"})
        text_display("Guard", tag="Guard_Open", on="Guard open", off="Guard closed")
```

While the tag has a number without a text, such as 3, the object is empty and gray. So give each number that the PLC can write a text.

The steps can also be the members of an `IntEnum`, as in `states={Step.FILL: "Filling", Step.HEAT: "Heating"}`.

Some inputs are on while everything is good, such as the contact of an emergency stop. A `lamp` is gray while its bit is off, so give this one the colors of a fault:

```python
from pycmore import Device
from pycmore.screens import PANEL_7IN, PLANT_LIGHT, lamp, panel, row, screen

bad = PLANT_LIGHT.danger
red_when_off = {"off.text_color": bad.text, "off.back_color": bad.back}

with panel(PANEL_7IN, tags=[Device("click").tag("EStop_OK", "X1")]) as hmi:
    with screen(1, "Safety"), row():
        lamp("Emergency stop", tag="EStop_OK", on="OK", off="PRESSED", settings=red_when_off)
```

The lamp says OK in green while the bit is on, and PRESSED in red while it is off. The same call works for a C-more Micro.

These objects need no tag:

- `clock("Time")` shows digits, and `clock("Time", look="analog")` a round clock with hands.
- `qr("https://example.com/manual", label="Manual")` shows a QR code. The text can have only ASCII characters. The preview shows no real code, so scan the code on the panel before you rely on it.
- `system_button("Screen off", action="screen_off")` turns the screen off, for example to clean it. The actions `hour_up` and `hour_down` change the clock of the panel by an hour.
- `brightness("Brightness")` and `volume("Volume")` have arrows that change the brightness of the screen and the volume. A CM5 panel needs a USB audio adapter to play a sound file.
- `language_button("Deutsch", language=2)` changes the language of the panel. It changes only texts that have a translation, so [translate the project](files.md#translate-a-project) after the import.

The [API reference](../reference/api/screens.md) lists every object, such as `bar`, `slider` and `picture`, with its arguments.

### The roles

A role says what a color means. The words are those of Bootstrap, and only `start` and `stop` are from pycmore:

| Role | On a machine, for example | Color in the default theme |
|---|---|---|
| `success` | running, OK, guard closed | green |
| `info` | the operator has to do something, held | blue |
| `warning` | suspended, close to a limit | yellow |
| `danger` | fault, aborted | red |
| `light` | on, and nothing to do: done, control power | white |
| `primary` | the main button of a screen, such as Reset | dark blue |
| `secondary` | any other button | gray |
| `start`, `stop` | the buttons that start and stop something, such as a pump | green, red |

Pass `role="stop"` to every button that stops something, also to the Stop of a single pump. Only for such a button does pycmore check everything that can cover it, also a popup. `danger` is red too, but it is for a fault.

```python
from pycmore import Tag, TagDataType
from pycmore.screens import PANEL_4IN, lamp, panel, row, screen

bits = [Tag("On", TagDataType.DISCRETE), Tag("Off", TagDataType.DISCRETE)]

with panel(PANEL_4IN, tags=bits) as hmi:
    with screen(1, "Roles"), row():
        for role in ("success", "info", "warning", "danger", "light"):
            lamp(role, tag="On", role=role, width=68)
        lamp("off", tag="Off", width=68)

hmi.save_preview("preview", values={"On": 1})
```

![Five lamps that are on, in green, blue, yellow, red and white, and a gray lamp that is off](images/roles.svg)

- The first five are for a state. `lamp`, `text`, `box`, `circle` and `line` accept them as `role=`. A `text_display` with `states=` accepts them in `roles=`, and a `gauge` in `zones=`.
- `button`, `switch`, `picture_button` and `recipe_button` accept all nine. A `screen_button` accepts all except `start` and `stop`. These objects always have the color of their role, so a `switch` with `role="success"` is green while it is off too. A `button` with `lamp=` is different: it has the color only while its bit is on, unless its role is `stop`.

You decide which state gets which role. This display shows some of the states of PackML:

```python
from pycmore.screens import PANEL_7IN, text_display

STATES = {2: "Stopped", 4: "Idle", 5: "Suspended", 6: "Execute", 9: "Aborted", 11: "Held", 17: "Complete"}
ROLES = {2: "light", 5: "warning", 6: "success", 9: "danger", 11: "info", 17: "light"}

with panel(PANEL_7IN, tags=[Tag("State", TagDataType.SIGNED_INT_16)]) as hmi:
    with screen(1, "Filler"):
        text_display("State", tag="State", states=STATES, roles=ROLES)
```

- Idle has no role here, so it has the colors of any other value to read. In the default theme that is a light gray, close to the white of `light`.
- The screen should match the lights on the machine. If the machine shows blue while it is held, give Held the role `info`. If its lights have other colors, change the colors of the roles in [your theme](#your-own-look).

### Recipes

A `recipe_button` writes a value to each of several tags. With `values=`, the values are fixed:

```python
from pycmore.screens import PANEL_7IN, panel, recipe_button, screen

with panel(PANEL_7IN) as hmi, screen(1, "Drinks"):
    recipe_button("Cola", values={"Speed": 100, "Heat": True})
```

With `values_from=`, each tag gets the value that another tag has at the press. Here `Speed` gets the value of `Cola_Speed`. As in `values=`, the button writes to the tag before the colon:

```python
from pycmore.screens import PANEL_7IN, column, numeric_entry, panel, recipe_button, screen

with panel(PANEL_7IN) as hmi, screen(1, "Drinks"), column():
    numeric_entry("Cola speed", tag="Cola_Speed", limits=(0, 200))
    recipe_button("Cola", values_from={"Speed": "Cola_Speed"})
```

- **Use `values=`** if the recipe never changes, or if nobody may change it on the panel. To change it, change your code and transfer the project again.
- **Use `values_from=`** if an operator may change the recipe on the panel, or if your PLC calculates it. Add a `numeric_entry` for each tag that the button copies. Limit what the operator can enter with `limits=`, because the button copies any value. If these tags are those of the PLC, the recipe is in the PLC, and a new transfer of the project does not change it.

One button can have both. The two tags of a copy need the same data type. If an object shows one of them with `decimals=`, show the other one with the same number of decimals.

A `recipe_table_button` is a button that opens a table of recipes on the panel. The operator selects a row and presses Write:

```python
from pycmore.screens import PANEL_7IN, panel, recipe_button, recipe_table_button, row, screen, write_ea9
from pycmore.tags import Tag, TagDataType

tags = [
    Tag("Speed", TagDataType.SIGNED_INT_16),
    Tag("Heat", TagDataType.DISCRETE),
    Tag("Temp", TagDataType.FLOATING_PT_32),
]
DRINKS = {
    "Cola": {"Speed": 100, "Heat": True, "Temp": 82.5},
    "Water": {"Speed": 140, "Heat": False, "Temp": 4.0},
}

with panel(PANEL_7IN, tags=tags) as hmi:
    with screen(1, "Recipes"), row():
        recipe_button("Cola", values=DRINKS["Cola"])
        recipe_table_button("All drinks", sheet="Drinks", recipes=DRINKS)

write_ea9("drinks.eap9", hmi)
```

C-more calls the table a recipe sheet. `sheet=` is its name in your project. With `edit=True`, the operator can also change the values and save them on the panel. Anyone at the panel can do that, because pycmore cannot set a password yet. The next transfer of the project overwrites the values that the operator saved.

To load a recipe, the operator presses the number of its row, opens the menu with the three-line button, and presses Write and then OK. A press on a value selects only that value, and Write stays gray.

The table opens with up to 10 recipes and 5 tags in view. The operator drags the table to see the others, and pycmore warns that this is necessary. To show up to 20 of each, set `sheet_rows` and `sheet_columns`, as in `settings={"sheet_rows": 14}`. If you have more than 20 recipes, split them over several sheets, each with its own `recipe_table_button`. If a recipe has more than 20 tags, use a `recipe_button` for each recipe. It can write 99 tags.

**An import does not replace a recipe sheet.** If your project has a sheet with the same name, C-more 9.03 keeps that one and shows no message. The table on the panel then has the old values. `pycmore add-screens` compares the sheets and refuses if they differ. If you import by hand, compare them yourself in C-more, in the Recipe Database.

**A recipe sheet can write to a wrong tag.** The sheet names its tags by text. If your project has a tag `Speed` with another address or data type than the `Speed` in your code, an import by hand adds yours as `Speed(1)`. The sheet still says `Speed`, so it uses the tag of the project. C-more shows no message. To avoid this, run `pycmore add-screens` before each import. It refuses if one of the tags differs. Without it, compare each tag of your recipes with the Tag Name Database before you import: the exact name, the PLC, the address, the data type, the length of a text and the retentive setting.

**Test each recipe on the panel.** One recipe from a `recipe_table_button` was loaded on a CM5-T4W. In the simulators of C-more and of C-more Micro, a `recipe_button` wrote and copied numbers, bits and texts. Nobody has tested either with a PLC.

### Trends

A `trend` draws the last minutes of a number as a line:

```python
from pycmore.screens import PANEL_4IN, PANEL_7IN, panel, row, screen, trend, write_ea9
from pycmore.tags import Tag, TagDataType

names = {"Boiler_PV": "Boiler", "Supply_PV": "Supply", "Return_PV": "Return"}
tags = [Tag(name, TagDataType.SIGNED_INT_16) for name in ("Level", *names)]

with panel(PANEL_7IN, tags=tags) as hmi:
    with screen(1, "History"), row(grow=1):
        trend("Level", tag="Level", limits=(0, 100), grow=1)
        trend("Temperatures", tags=names, limits=(0, 120), minutes=60, grow=1)

hmi.save_preview("preview")
write_ea9("history.eap9", hmi)
```

![A graph with one line, and a graph with three lines and their names](images/trend.svg)

- `minutes=` is the time from the left edge to the right edge. It is 10 if you leave it out.
- `limits=` is the scale of all lines of the graph. A line leaves the graph while its number is outside.
- The panel also records while it shows another screen. C-more's simulator does this. Nobody has tried it on a panel. C-more's help says that the panel loses the numbers when its power goes off.
- An operator can drag the lines to look at the past. **The graph then stays in the past until the operator presses the button `>>|`.** So keep the scroll buttons. They are on unless you turn them off.
- `settings={"buttons.pause": True, "buttons.stop": True, "buttons.clear": True}` adds three more buttons. Stop and Clear lose numbers, so think about who can press them.
- `settings={"record_tag": "Record"}` lets the PLC decide when the panel records. **The panel records only while that bit is on.** This was seen in C-more's simulator.
- `settings={"times": False}` removes the times and leaves more room for the lines. It also removes the cursor, which shows the value at the finger.

A `trend` on a C-more Micro remembers nothing and has no buttons. [Other objects on a C-more Micro](#other-objects-on-a-c-more-micro) lists the differences.

If a graph is too small, C-more leaves out the legend, the scale and the times, or some buttons, and shows no message. pycmore warns about it and says what helps, and the preview leaves out the same parts. A graph with several lines has no room for everything below the title bar of a 4 inch panel. The title bar can say what the graph shows. So leave out the label, and make the space above and below the graph 2 pixels smaller:

```python
with panel(PANEL_4IN, tags=tags) as hmi:
    with screen(1, "Temperatures", padding=(8, 6)):
        trend(tags=names, limits=(0, 120), minutes=60, grow=1)
```

### Valves

A `valve` shows the two limit switches of a valve:

```python
from pycmore.screens import PANEL_7IN, panel, row, screen, stack, valve

with panel(PANEL_7IN) as hmi:
    with screen(1, "Valves"):
        with row():
            for n in (1, 2, 3):
                valve(f"V{n}", opened=f"V{n}_Open", closed=f"V{n}_Closed")
        with row():
            v4 = {"opened": "V4_Open", "closed": "V4_Closed"}
            with stack():
                fault = {"texts": ("OPEN", "CLOSED", "FAULT"), "back_colors": (15, 8, 17)}
                valve("V4", **v4, visible="V4_Open", settings=fault)
                valve("V4", **v4)

hmi.save_preview("preview")
```

It says OPEN while only the first tag is on, and CLOSED while only the second one is on. Otherwise it says MOVING.

**MOVING can also mean a fault of the switches.** C-more has the same look for both tags off and for both tags on. If you want to see the fault, use two valves in a `stack`, as for V4. The upper one shows only while `V4_Open` is on, so its third text and its third color, red, show only while both tags are on. C-more's simulator showed MOVING for a single valve, and FAULT for the stack.

For a valve with one limit switch, use a `lamp`, such as `lamp("V5", tag="V5_Open", on="OPEN", off="NOT OPEN")`. pycmore refuses a `valve` with one tag, because C-more then shows a wrong state.

An open valve is white, a closed one is gray, and any other one is yellow. None of the colors says that a state is safe. `settings={"back_colors": (33, 18, 24)}` changes them, in the same order as the texts. `look="left"` puts the actuator at the left side.

## Repeated tiles and many screens

Write your own function for what repeats. It calls the same functions. The objects go into the `with` block in which you call it. [Screen examples](examples.md) has such functions for pumps, tanks, valves and more.

```python
from pycmore import Device
from pycmore.screens import PANEL_4IN, PANEL_7IN, button, column, grid, lamp, pages
from pycmore.screens import panel, screen, screen_button, title_bar

pumps = [f"Pump{n}" for n in range(1, 11)]
pump_tags = []
plc = Device("click")
for n, name in enumerate(pumps, start=1):
    pump_tags += [
        plc.tag(f"{name}_Run", f"Y{n}"),
        plc.tag(f"{name}_Start", f"C{n}"),
        plc.tag(f"{name}_Stop", f"C{100 + n}"),
    ]


def pump_tile(name):
    with column():
        lamp(name, tag=f"{name}_Run", grow=1)
        button("Start", tag=f"{name}_Start", role="start", grow=1)
        button("Stop", tag=f"{name}_Stop", role="stop", grow=1)


def pump_screens(size):
    with panel(size, tags=pump_tags) as hmi:
        with screen(1, "Menu"):
            screen_button("Pumps", to="Pumps")
        for part in pages("Pumps", pumps, per_screen=4, start=10):
            with title_bar():
                screen_button("Menu", to="Menu")
            with grid(4):
                for name in part:
                    pump_tile(name)
    return hmi


hmi = pump_screens(PANEL_7IN)
hmi.save_preview("preview/7 inch")
```

![The second of three screens, with the pumps 5 to 8, and with Menu, Back and Next in the title bar](images/pumps.svg)

`pages` makes a screen for each part of the list. Here they are the screens 10, 11 and 12, "Pumps 1 of 3" to "Pumps 3 of 3". With 4 pumps or fewer, there is one screen, and its title is "Pumps". `pages` also adds Back and Next. `title_bar` adds your own objects to the bar at the top.

If you annotate your functions, import `Panel` for the type of `hmi` and `PanelSize` for `PANEL_7IN`: `def pump_screens(size: PanelSize) -> Panel:`.

If a screen has several rows, also pass their number, as in `grid(4, 3)` for 12 objects on each screen. Otherwise a last screen with 2 objects has one high row, and the objects are in the middle of the screen.

`to=`, `back=` and `next=` accept the title of a screen or its number. `to="Pumps"` finds the first of the screens that `pages` makes. `back="Pumps"` finds the last one if the `next=` of those `pages` leads to the screen with that `back=`. A screen still has a number, because C-more and your PLC know it by that number, and it should not change when you add a screen. A title finds only the screens of the same `panel` block, and becomes a number when the block closes. So if you leave out the screen that it names, do not give its number to another screen. If you write the screens of two `panel` blocks for the same panel into one file, use the number between them. `write_ea9` refuses a button to a screen that is not in the file.

`role=` says what an object is for, such as `"start"`, `"stop"` or `"danger"`. [The roles](#the-roles) lists them. The theme of the panel gives each role its colors. To change them on every screen, pass another theme, such as `panel(PANEL_7IN, PLANT_DARK, tags=tags)`. [Your own look](#your-own-look) shows how to make one.

If the screens differ in their titles or in the number of objects, write the loop yourself. `back=` and `next=` of `screen` add the same buttons:

```python
areas = {"Well": pumps[:2], "Filter": pumps[2:6], "Tank": pumps[6:]}

with panel(PANEL_7IN, tags=pump_tags) as hmi:
    with screen(1, "Menu"):
        for area in areas:
            screen_button(area, to=f"{area} pumps")
    for number, (area, names) in enumerate(areas.items(), start=20):
        with screen(number, f"{area} pumps", back="Menu"):
            with grid(4):
                for name in names:
                    pump_tile(name)
```

### Several objects in one spot

`stack` places objects in one spot, one above the other. `visible=` says when each of them shows:

```python
from pycmore import Device
from pycmore.screens import PANEL_7IN, button, lamp, panel, row, screen, stack, text, when

plc = Device("click")
tags = [
    plc.tag("Pump1_Run", "Y1"),
    plc.tag("Pump1_Manual", "C1"),
    plc.tag("Pump1_Fault", "C2"),
    plc.tag("Pump1_Start", "C3"),
    plc.tag("Pump1_Stop", "C4"),
]

with panel(PANEL_7IN, tags=tags) as hmi:
    with screen(1, "Pump 1"):
        with row():
            with stack():
                lamp("Pump 1", tag="Pump1_Fault", role="danger", on="FAULT", visible="Pump1_Fault")
                lamp("Pump 1", tag="Pump1_Manual", role="warning", on="MANUAL", visible="Pump1_Manual")
                lamp("Pump 1", tag="Pump1_Run", on="RUN", off="STOP")
            with stack():
                button("Stop", tag="Pump1_Stop", role="stop", visible="Pump1_Run")
                button("Start", tag="Pump1_Start", role="start", visible=when("Pump1_Run", "==", 0))
            text("Call service", visible="Pump1_Fault")

hmi.save_preview("preview", values={"Pump1_Fault": True, "Pump1_Manual": False, "Pump1_Run": True})
```

![A lamp that says FAULT, a Stop button and the text Call service](images/stacks.svg)

The picture shows a fault while the pump runs. `values=` leaves out each object whose `visible=` is false. A value is the number in the tag, so 725 shows as 72.5 on a number with `decimals=1`. `Decimal("72.5")` is the same.

The first object lies on top. So the lamps read like `if`, `elif` and `else`: FAULT if there is a fault, else MANUAL in manual, else RUN or STOP. Write the most important object first, and the one without a `visible=` last. Outside a stack it is the other way round: with `at=` and `on_top=True`, a later object lies above an earlier one.

Stop shows while the pump runs, and Start shows while it stands still. The text shows that `visible=` also works without a stack.

All objects of a stack get the size of the largest one. In C-more, they lie in one place. The list at the top of the Property List selects one by its [name](#names-in-c-more), such as `IL_Pump1_Fault`. Without `values=`, the preview draws only the last object of a stack, with a blue dotted outline. Point at the object in a browser to read how many objects the stack has. The editor of C-more shows the first one, because it draws them all.

Two stacks were tried on a CM5-T4W. In the first one, a button was hidden by its own bit during the press, and the bit went off at the release. In the second one, a Start and a Stop button took turns, as here. When the pump's bit changed during a press, the press did not go on to the button that appeared there. No PLC was connected. So try yours before you use it, and let your PLC act on the rising edge of a button's bit. Then a bit that stays on does not start the pump again.

Here the operator has no Stop while `Pump1_Run` is off. If you need one that always shows, place it beside the stack, without `visible=`.

If another object can lie above a button with `role="stop"`, pycmore gives a warning with the names of both. That is so in a stack, and also outside one. There is no warning if the two never show at the same time, if the upper one does the same as the Stop, or if the upper one is a button with `role="start"` and a `visible=` of its own. The Stop shows only while that Start is hidden, so hide the Start while the pump runs. There is also no warning if the screen has the same Stop a second time, always visible and with nothing above it. A fault lamp above a Stop gets the warning, also if your PLC never has a fault while the pump runs. pycmore does not know that.

The help of C-more warns that `visible=` slows down the update of a screen. So use it where the operator needs it, and not for every object.

### A window over a screen

`popup` makes a window that opens over a screen while a bit is on:

```python
from pycmore import Device, Tag, TagDataType
from pycmore.screens import PANEL_7IN, button, lamp, numeric_display, numeric_entry
from pycmore.screens import panel, popup, row, screen, screen_button

plc = Device("click")
tags = [
    Tag("Show_Pump1", TagDataType.DISCRETE),  # an internal tag of the panel
    plc.tag("Pump1_Run", "Y1"),
    plc.tag("Pump1_Start", "C1"),
    plc.tag("Pump1_Stop", "C2"),
    plc.tag("Pump1_Speed", "DS1"),
    plc.tag("Pump1_Hours", "DS2"),
]

with panel(PANEL_7IN, tags=tags) as hmi:
    with screen(1, "Pumps"):
        with row():
            lamp("Pump 1", tag="Pump1_Run", on="RUN", off="STOP")
            button("Stop", tag="Pump1_Stop", role="stop")
            screen_button("Details", to="Pump 1")
    with popup(101, "Pump 1", tag="Show_Pump1"):
        with row():
            numeric_entry("Speed, rpm", tag="Pump1_Speed", limits=(0, 1800))
            numeric_display("Hours", tag="Pump1_Hours")
        with row():
            button("Start", tag="Pump1_Start", role="start")
            button("Stop", tag="Pump1_Stop", role="stop")

hmi.save_preview("preview")
```

![A window with the title Pump 1, a Close button, two numbers, Start and Stop, over a paler screen](images/popup.svg)

**While the window is open, no button of the screen below works, not even Stop.** So this window has a Stop of its own. Without it, pycmore gives a warning. pycmore knows a Stop only by `role="stop"`, so pass that to each Stop. `button`, `picture_button`, `recipe_button` and `switch` accept it. A Stop in the window does not count if another object can cover it. [Several objects in one spot](#several-objects-in-one-spot) says when an object counts. If the operator needs the screen beside the window, pass `modal=False`. Then place the window with `at=` where it covers no Stop.

- A `screen_button` to the title of the popup turns the bit on. So does a `button` with `action="set_on"`, and so can your PLC.
- The Close button in the title bar turns the bit off. `close="No"` gives it another text, for example in a window that asks "Start pump 1?". Never put a question before a Stop. The operator must be able to stop the pump with one press.
- The window opens over each screen that has a button for its bit. If only the PLC turns the bit on, name the screens, as in `over=["Pumps", "Tanks"]`.
- The window is as large as its objects need. `width=`, `height=` or `at=` changes that.

In C-more, the contents of the window are a screen of your project, here with the number 101. The screen below has an object `PW_101`, which C-more calls a Popup Window Frame. That object is hidden in the editor, because it would cover the screen. The Object Layer List shows it.

These windows were tried only in C-more's simulator, and not on a panel.

## Another panel size

The function above gets the size of the panel, so the same code makes the screens for a 4 inch panel:

```python
hmi = pump_screens(PANEL_4IN)
hmi.save_preview("preview/4 inch")
```

![The same screen on a 4 inch panel, with smaller buttons and texts](images/pumps-4-inch.svg)

The standard sizes, the gaps and the fonts are smaller on a 4 inch panel. An object that an operator presses should have at least 60 x 60 pixels. That is about 12 x 12 mm on a CM5-T4W. If the object is smaller, you get a warning, and pycmore builds it all the same. On a CM5-T4W, one person also hit buttons of 44 x 44 pixels (8.7 mm) reliably. An operator in a hurry needs more.

Each panel has a constant:

| Panel | Constant | Pixels |
|---|---|---|
| CM5-T4W | `PANEL_4IN` | 480 x 272 |
| CM5-T7W | `PANEL_7IN` | 800 x 480 |
| CM5-T10W | `PANEL_10IN` | 1024 x 600 |
| CM5-T12W | `PANEL_12IN` | 1280 x 800 |
| CM5-T15W | `PANEL_15IN` | 1366 x 768 |
| CM5-T22W | `PANEL_22IN` | 1920 x 1080 |
| CM5-RHMI | `PANEL_RHMI` | 1920 x 1080 |
| EA9-T6CL, EA9-T6CL-R | `PANEL_EA9_6IN` | 320 x 240 |
| EA9-T7CL, EA9-T7CL-R | `PANEL_EA9_7IN` | 800 x 480 |
| EA9-T8CL | `PANEL_EA9_8IN` | 800 x 600 |
| EA9-T10CL | `PANEL_EA9_10IN` | 800 x 600 |
| EA9-T10WCL | `PANEL_EA9_10IN_WIDE` | 1024 x 600 |
| EA9-T12CL | `PANEL_EA9_12IN` | 800 x 600 |
| EA9-T15CL, EA9-T15CL-R | `PANEL_EA9_15IN` | 1024 x 768 |
| EA9-RHMI | `PANEL_EA9_RHMI` | 1280 x 720 |
| EA3-T4CL | `PANEL_EA3_4IN` | 480 x 272 |
| EA3-T6CL | `PANEL_EA3_6IN` | 320 x 240 |

For a panel in portrait, add `.portrait`, such as `PANEL_10IN.portrait`. For an EA9 panel, read [Import into an EA9 project](#import-into-an-ea9-project). The last two panels in the table are [C-more Micro](#c-more-micro) panels.

A CM5-RHMI project that C-more converted from an EA9-RHMI project can have another size. Pass that size, such as `PanelSize(720, 480)`.

On a larger panel, the objects keep their size, so more of them fit. The EA9-T6CL has large pixels, so it has the sizes of a 4 inch panel.

Pass the panel of your own project. C-more does not scale the screens when you import them. The size is for the layout only: an `.eap9` file from pycmore is always a project for a 7 inch panel, and the import keeps the places of your objects on every CM5 and EA9 panel. All screens of a file must be for the same panel.

## Warnings and errors

If something does not fit, you get a warning, and pycmore builds the screen all the same. Five lamps are too wide for a 4 inch panel:

```python
with panel(PANEL_4IN, tags=pump_tags) as hmi:
    with screen(1, "Pumps"):
        with row():
            for name in pumps[:5]:
                lamp(name, tag=f"{name}_Run")

hmi.save_preview("preview/too wide")
```

```text
LayoutWarning: Screen 1 "Pumps": the row needs 582 pixels of width and has 464. The objects need 550 and the gaps need 32. Remove 118 pixels. Or pass grow=1 to each lamp in it, and they fit.
```

![The fifth lamp extends past the right edge of the panel, which is a dashed line](images/too-wide.svg)

The warning suggests `grow=1` only if everything that the same line of your code adds then fits, on all screens of the panel, with enough room for a finger and for the texts. If the same warning is true of several objects of one line, you get one warning that names them. An object with other numbers has a warning of its own.

The preview shows the edge of the panel as a dashed line. `hmi.warnings` has the texts of the warnings.

A text that C-more does not show in full gets a warning too, and the preview has a red dashed outline around it. C-more breaks a long text at a space, but not a label. The preview shows one state and the first language. If a text does not fit in another state or language, the warning names it, and the outline is around the whole object. It is also around the whole object if a text does not fit in an upper object of a `stack`. pycmore does not know your messages, the screen names in a `screen_list` or the text in a tag. It warns about these only if one line has no room.

If C-more leaves out a part of a `trend`, the outline is around the graph.

A gray dashed outline at the right edge of an `alarm_list` means that some columns are hidden. That gets no warning.

A wrong tag, a wrong value, a title that no screen has, or a gauge that is too small for its numbers is an error. You get it when the `panel` block ends. It lists the problems of all screens, each with the line of your code. pycmore writes no file.

If you pass a wrong argument to a function that adds an object, such as `lamp`, the same error names the argument to pass. A wrong argument of `panel`, `screen`, `pages`, `popup`, `row`, `column`, `grid`, `group`, `stack`, `spacer`, `title_bar`, `when`, `Font` or `Style` is a `TypeError` of Python. It ends your program at once.

`write_ea9` checks more when it writes, such as a button with the number of a screen that does not exist. It then raises a `ValueError` and writes no file.

```python
with panel(PANEL_4IN, tags=pump_tags) as hmi:
    with screen(1, "Pumps"):
        lamp("Pump 1", tag="Pupm1_Run")
```

```text
LayoutError: Screen 1 "Pumps": lamp "Pump 1" (Pupm1_Run) at pumps.py:3: tag is 'Pupm1_Run'. There is no tag with that name in tags. Did you mean 'Pump1_Run'?
```

## Other settings

`settings=` sets what no other argument decides. Three settings are arguments too, on the objects that have them: `look=`, `press_delay=` and `label=`. `font=` sets the font of an object that shows text. On a `row` or another block, it is the font for each object inside. A separate label, such as the one above a number, keeps its own font. With `font="grow"`, the text is [as large as it fits](#as-large-as-it-fits).

`press_delay=2` is the same as `settings={"press_delay": 2}`. If you pass both, the error names both. `None` in `settings=` is C-more's own default, which can differ from what you get without the setting.

```python
from pycmore import Device
from pycmore.screens import PANEL_7IN, Font, button, panel, row, screen, switch, text

plc = Device("click")
tags = [plc.tag("Light", "C1"), plc.tag("Reset", "C2")]

with panel(PANEL_7IN, tags=tags) as hmi:
    with screen(1, "Settings"):
        text("Hall 3", height=40, font=Font("Verdana", 24))
        with row():
            switch("Light", tag="Light", look="lever_up", settings={"sound": "beep"})
            button("Reset", tag="Reset", press_delay=2)
```

`look=` changes how C-more draws an object, and never what a press does. The operator must press Reset for 2 seconds before the button reacts. C-more has the times 0.5 to 10 seconds, in steps of 0.5.

With `look="round"`, a button or a lamp is a circle as large as the shorter side of the object. A C-more Micro draws an ellipse instead. The text has less room than in a rectangle.

Without `width=` and `height=`, pycmore chooses the smallest circle that shows the whole text. C-more breaks the text at its spaces, so "Valve open" has two lines. The object is at least as high as a rectangle, and it is wide enough for its label. The buttons of a round `selector` all have the same circle. If you pass only `width=` or only `height=`, the other side has the size that this circle needs. If your size is too small for the text, a warning names one that is enough. In a title bar, the warning asks for a shorter text or a rectangle, because the bar has a fixed height.

On a C-more Micro, a round object starts with the size of a rectangle. It becomes larger only if the text has too little room in the ellipse.

[Screen settings API](../reference/api/screen-settings.md) lists the settings of each object, their values and what C-more calls them. A value from a list is a word in small letters, such as `"lever_up"`. C-more's number for it is an error. If you mistype a setting or a word, the error suggests the right one. An editor that uses Pyright also suggests the settings and the words while you type, if you write the dict in the call. It does not mark a wrong one.

## Your own look

Here all buttons are flat, the values have a larger font, and a lamp that is on is blue:

```python
from dataclasses import replace
from functools import partial

from pycmore import Device
from pycmore.screens import PANEL_4IN, PANEL_7IN, PLANT_LIGHT, Colors, Font, Style, button
from pycmore.screens import gauge, lamp, numeric_display, panel, row, screen

plc = Device("click")
tags = [plc.tag("Start", "C1"), plc.tag("Stop", "C2")]
tags += [plc.tag("Run", "Y1"), plc.tag("Speed", "DS1")]
large = Font("Arial", 30, bold=True)
theme = replace(PLANT_LIGHT, value_font=large, success=Colors(text=15, back=52))
flat = Style(frame="none")
flat_button = partial(button, style=flat)

with panel(PANEL_7IN, theme, tags=tags) as hmi:
    with screen(1, "Pump"):
        with row():
            flat_button("Start", tag="Start", role="start")
            flat_button("Stop", tag="Stop", role="stop")
            lamp("Running", tag="Run")
            numeric_display("Speed, rpm", tag="Speed")
        gauge("Speed, rpm", tag="Speed", limits=(0, 1800), grow=1, font=large)

hmi.save_preview("preview", state="on")
```

![Two buttons without an edge, a blue lamp, and a number and a gauge with large digits](images/look.svg)

- **A theme** is for every object of the panel. To give one screen another theme, pass `theme=` to `screen`. A theme has the frame, the fonts, and the colors of each role, such as `success` for a lamp. The [table of colors](../reference/api/screen-settings.md#colors) shows the numbers for `Colors`.
- **`value_font`** is for number and text displays and entries. A gauge, a bar, a slider and a clock use `button_font`. So the gauge gets its larger digits from `font=` here. The numbers of a scale use `note_font`. [`Theme`](../reference/api/screens.md#pycmore.screens.Theme) says what each font is for.
- **A `Style`** is for the objects that you pass it to. It has `frame`, `font` and `label_font`. Every function that adds an object accepts `style=`. For only a font, pass `font=large`, which is short for `style=Style(font=large)`. `row`, `column`, `grid`, `group`, `stack`, `screen`, `popup`, `pages` and `panel` accept `font=`, but not `style=`. `partial` makes a function that passes the style each time.
- **`settings=`** replaces a value of the `Style`, and a `Style` replaces a value of the theme. An argument such as `font=` replaces a value of the `Style` too.
- Back and Next have the frame of the theme. For flat ones on a `screen`, leave out `back=` and `next=`, and put `screen_button("Back", to="Menu", style=flat)` in a `title_bar` block. `pages` always adds its own Back and Next. To make those flat, set `frame="none"` in the theme.
- A font in a theme is for every panel size. For a 4 inch panel, make a second theme with a smaller font.

### A role of your own

Name a role of your own only if none of the [roles](#the-roles) fits what you mean:

```python
theme = replace(PLANT_LIGHT, roles={"cleaning": Colors(text=15, back=60)})

with panel(PANEL_7IN, theme, tags=tags) as hmi:
    with screen(1, "Cleaning"):
        lamp("CIP", tag="Run", role="cleaning")
```

You can use it wherever you can use `success`. In `pycmore.toml`, write `cleaning = { text = 15, back = 60 }` below the header `[roles]`. Every key below that header is a role, so put this table after the other keys of the theme.

A role of your own is only a color. So pass `role="stop"` to each Stop, because only then does pycmore check everything that can cover it. To change its color, set `stop=` in the theme.

### Text sizes

Labels have 12 points on every panel. Buttons have 12 points in bold on a 4 inch panel, and 16 on a larger one. If you choose a font with less than 12 points, you get a warning, and pycmore uses the font all the same.

If your operators can read smaller texts, say so once in the theme:

```python
small = Font("Arial", 10)
theme = replace(PLANT_LIGHT, label_font=small, smallest_label=10)
```

- `smallest_label` is for labels, a `text`, the numbers of a scale and an alarm list.
- `smallest_text` is for buttons, lamps, values, screen titles and the label of a `group`.
- Set either one to 0 to turn its warnings off.

pycmore chooses a smaller font for two texts, because there is no room for more:

- The numbers of a scale have 10 points. If you set `smallest_label` to more than 12, you get a warning about them.
- The buttons of an `alarm_list` have 12 points in a wide list, and 9 to 11 in a narrow one. A wider list gets larger letters. If 9 points do not fit either, C-more shows only the icons of the buttons, and you get a warning. To use the same font in every list, set `alarm_button_font` in the theme.

On a CM5-T4W, one person with good eyesight could read labels with 10 points at arm's length. Stand where your operators stand, and check that you can read every text.

### As large as it fits

On a small panel, you often want the texts of the buttons as large as they fit. Pass `font="grow"`:

```python
with panel(PANEL_4IN, tags=tags) as hmi:
    with screen(1, "Large texts"):
        with row(grow=1):
            button("Start", tag="Start", grow=1, font="grow")
            button("Stop the pump", tag="Stop", grow=1, font="grow")
        with row(grow=1, font="grow"):
            button("Start", tag="Start", grow=1)
            button("Stop the pump", tag="Stop", grow=1)

hmi.save_preview("preview")
```

![Two rows with the buttons Start and Stop the pump. In the upper row, Start has much larger letters. In the lower row, both have the same size.](images/grow.svg)

In the upper row, each button finds its own size. In the lower row, the buttons share one size, and the text with the least room decides it. `column`, `grid`, `group`, `stack`, `screen`, `popup`, `pages` and `panel` accept `font="grow"` too. With `screen(1, "Pump", font="grow")`, all buttons of the screen have one size. With `pages` or `panel(PANEL_4IN, font="grow")`, each screen finds its own sizes. The same code on another panel finds the sizes for that panel.

- `"grow"` changes only the font. The objects keep their places and sizes. To give a text more room, make its object larger, for example with `grow=1`.
- A larger text leaves 4 pixels free at each edge. A C-more Micro puts a number at the right edge, so all 8 are at the left of it. The digits of a `bar`, a `gauge` or a `slider` leave 3, because C-more draws a box around them. The number of a `brightness` on a C-more Micro leaves 1.
- The texts are never smaller than without `"grow"`. If a text does not fit, you get the usual warning.
- Every text counts: the texts of all states, and the longest number that the tag can have. If the number is always shorter, pass `limits=`, such as `limits=(0, 1800)`.
- A translation from Language Edit does not count, because pycmore does not have it when it builds the screen. Run [`pycmore check-languages`](#translations) to find one that is too long. Then pass a `Font` that leaves room for it.
- Objects share a size only if the theme gives them the same font. So buttons and lamps match, and numbers match. The numbers can be larger than the texts of the buttons.
- An object with a `font=` or a `Style` with a font of its own keeps that font, and does not hold the others back. A block with its own `font="grow"` finds its own size.
- The title bar keeps its fonts. An object in a `title_bar` block grows only if you pass `font="grow"` to it, or to a `row` in that block.
- An `alarm_list` keeps its font, because larger letters leave room for fewer alarms. A `switch` with the usual round knob keeps it too, because larger texts could cover the knob. With another `look=`, its texts grow.
- A `screen_list` with the names of screens keeps its font, and so does a `text_display` or a `text_entry` if pycmore does not know its tag. pycmore cannot tell which texts these show.
- An object that would get a warning at the size of the others finds its own size, and does not hold them back. For example, larger digits in a `brightness` leave less room to press its arrows.
- pycmore does not know which words your PLC writes into a text tag. So each line of a `text_display` or a `text_entry` keeps room for the longest text of the tag, or for a word of 16 letters if the text can be longer. A word with several wide letters, such as WARMUP, can need more room than that. If your texts are always shorter, pass `longest_text=`. They can then be larger.

A `Font` works on these blocks too. `row(font=Font("Arial", 32))` is the font for every object in the row that has none of its own.

### The frames

```python
with panel(PANEL_4IN, tags=tags) as hmi:
    with screen(1, "Frames"), row():
        for frame in ("none", "simple", "raised", "double"):
            lamp(frame, tag="Run", style=Style(frame=frame))

hmi.save_preview("preview")
```

![Four lamps with the frames none, simple, raised and double](images/frames.svg)

The preview draws only these four frames. An object with another frame gets a dashed magenta outline. The table says how C-more 9.03 draws all 19:

| Frame | Look | On a C-more Micro |
|---|---|---|
| `none` | no edge | the same, but a button gets `simple` |
| `simple` | a thin line, and a shade at the bottom | the same |
| `raised`, `default` | a beveled edge, with a dark groove around a lamp or a number. The edge of `raised` is wider. | the same |
| `double` | a thick line, with two more lines around a lamp or a number | the same |
| `3d2` | as `raised`, but with a light groove | `raised` |
| `3d6` | as `default`, but with a light groove | `raised` |
| `3d5` | almost as `default` | `raised` |
| `3d4`, `gray5` | a light edge at the left and the top, and a darker one at the right and the bottom | `raised` |
| `classic`, `classic2` | as `3d4`, with black lines. The edge of `classic` is wider. | `raised` |
| `gray1`, `gray2` | thin white and black lines | `raised` |
| `gray3`, `gray4`, `black`, `aqua`, `green` | a dark gray, white, black, blue or green edge | `double` |

If you choose a frame that a C-more Micro does not have, pycmore warns you and uses the one in the table. The preview of a C-more Micro draws only `none` and `simple`. [Fonts](../reference/api/screen-settings.md#fonts) lists the fonts of each kind of panel. Any other font raises a `LayoutError`.

### One look for a whole project

Write the theme into a file named `pycmore.toml`. Put it beside the Python file that calls `panel`, or in a folder above it in the same repository. Each `panel` without a theme reads the file:

```toml
theme = "plant_light"  # or plant_light_plain_buttons, plant_dark, classic
frame = "raised"
value_font = { name = "Arial", size = 30, bold = true }
success = { text = 15, back = 52 }
smallest_label = 10  # points
smallest_text = 14

[panel_4in]  # replaces these keys on a 4 inch panel
value_font = { name = "Arial", size = 22, bold = true }
smallest_text = 12
```

- Pick `plant_light_plain_buttons` if your plant keeps green and red for the state of the machine. In this theme, Start is white and Stop is black.
- If you pass a theme, as in `panel(PANEL_7IN, PLANT_LIGHT)`, pycmore reads no file. `hmi.theme_file` is the path of the file that it read, or None.
- A file that has only [`[programs]`](#where-c-more-is-installed) does not count. `panel` then looks in the folders above.
- `smallest_label` and `smallest_text` are the smallest sizes that your operators can read. [Text sizes](#text-sizes) describes them.
- The other keys are the fields of [`Theme`](../reference/api/screens.md#pycmore.screens.Theme), such as `alarm_button_font` for the buttons of an `alarm_list`. If a key or a value is wrong, `panel` raises a `LayoutError` that names the file and the line.

### Where C-more is installed

`pycmore convert-screens` needs the installed C-more 9.03, and a [drawing of a lamp](#drawings-of-a-lamp) needs C-more Micro 4.51. pycmore looks for them in Windows' list of installed programs, and then in the usual folders. If it does not find yours, name the folder in `pycmore.toml`:

```toml
[programs]
cm5 = "D:/HMI/C-more HMI Ver9.03"
ea9 = "D:/HMI/C-more_EA9_V6"
micro = "D:/HMI/C-more micro"
```

`cm5` is C-more 9.03, `ea9` is the EA9 editor and `micro` is C-more Micro. Nothing uses `ea9`. Write only the lines that you need. A relative path counts from the folder of the file. A command looks for the file in the current folder, and `panel` looks in the folder of your Python file. Inside a repository or your home folder, it also looks in the folders above, up to the repository or the home folder. It reads the nearest file that has `[programs]`. In `pyproject.toml`, the header is `[tool.pycmore.programs]`. If a folder that you set does not have the program, pycmore says so and does not look anywhere else.

## Into your project

These steps bring your screens from Python to the running panel, with C-more 9.03, the EA9 editor or C-more Micro. Nobody has tested the steps on a panel. If you have no project yet, read [A new panel without an old project](#a-new-panel-without-an-old-project) first.

1. **Make a copy of the project file and open the copy.** Keep the old file until the new screens work on the panel. C-more can save by itself, so closing without saving is not a safe way back.
2. **Choose free screen numbers.** Give each new screen a number that your project does not have, such as 101. [Screen numbers](#screen-numbers) says why.
3. **Write the file with the PLCs of your project.** Run `pycmore pull plant`, and pass `workspace="plant"` to `write_ea9` or `write_micro`.
4. **Add the tags.** Run `pycmore add-screens conveyor.eap9 plant`, or the same with your `.mgp` file. It adds the missing tags to `plant/tags.csv`. For a C-more Micro, it also adds missing messages to `plant/messages.json`. If the import would use a wrong tag or an old recipe sheet, it refuses and says why. Then run `pycmore push plant`, which writes them into the open project, and save the project.
5. **For a CM5 panel, convert the file.** `pycmore convert-screens conveyor.eap9` makes `conveyor.cmpv`. The other two programs import the file as it is.
6. **Import the screens.** Choose File > Import > Project Data and open the file. Tick Screen Data and Tag Name Database, and nothing else. Without the second tick, new tags get no address in the PLC. Select all screens and press OK.
7. **Check the project and save it.** [After the import](#after-the-import) says what to check.
8. **Choose the first screen.** When the panel starts, it shows the screen with the Start Screen Number. You set that number in the Panel Manager. It is under Home in C-more 9.03 and under Setup in the other two programs. Leave the old number there if the operators still need the old screens, and [try the new ones first](#try-the-new-screens-first). Otherwise write the number of your first screen, such as 101.
9. **Transfer the project** with File > Project Transfer. This replaces the project on the panel.
10. **Delete the old screens** when nobody needs them any more. First check whether the PLC, an event or a button on another screen opens one of them ([Screen numbers](#screen-numbers)), and whether they have function keys or passwords that you need. Then use Screen > Delete Screen, change the Start Screen Number if that screen is gone, and transfer the project again.

`add-screens` also compares the size of the screens with the panel, if C-more 9.03 or the EA9 editor shows the whole screen at a zoom of 100%. Otherwise it prints the size that the screens need, and you must check the panel yourself. [The pycmore command](command.md#check-screens-before-an-import) describes `add-screens`, `push` and `convert-screens`.

For a CM5 panel, you can also convert the file by hand. C-more 9.03 opens an `.eap9` file, and you do not need the EA9 software. Open `conveyor.eap9`, confirm the conversion, and use Save Project As to save it as a `.cmpv` file. Then open your own project and import that file.

### The numbers of the PLCs

C-more gives each PLC of a project a number. An import finds the tags of your project by this number, not by the name of the PLC. So pass your project when you write the file: `write_ea9("conveyor.eap9", hmi, workspace="plant")`. `workspace` is the folder of `pycmore pull`. It can also be the `.eap9` file of a project for the EA9 editor, or for `write_micro` the `.mgp` file. The file then has the numbers of your project. Tags from an old project go to the PLC with the same name in your project. If that is another machine, give each of these tags a `Device` with another name: `dataclasses.replace(tag, device=Device("click", "LINE2"))`. If you also use the old screens, give the old project the changed tags first: `old = dataclasses.replace(old, tags=tags)`. Then pass `old.screens`. A PLC that your project does not have gets a number that follows from its name.

A file can have the screens and the tags of one old project, together with your own. pycmore refuses the parts of two, because a button for one machine could then run the other. Write a file for each project, and import both. You can also use the tags of the file that you pass as `workspace`. The names on the old screens then mean these tags. If you make a tag with the `device` of an old tag, as in `old["Run"].device.tag("Jog", "C2")`, it counts as your own, and pycmore cannot refuse it.

You can also pass the screens of several `panel` blocks as a list. pycmore refuses an object that would then use a tag with the same name on another PLC. This also protects the screens and the alarms of an old project. To write the same screens for a second machine, pass the `hmi` of the block and the other tags: `write_ea9("line2.eap9", hmi, tags=line2_tags)`.

Without `workspace`, `DEV001` has the number 2, as in a new project. Each other PLC has the number that follows from its name. If the screens or the tags are from an old EA9 project, the PLCs have the numbers of that project instead. Two things can then go wrong, and C-more shows no message:

- **A button runs the wrong machine.** This happens if the number 2 is another PLC than `DEV001` in your project. It also happens if two names give the same number. That is so for about 1 in 190 pairs of names. If both are in one file, pycmore gives one of them the next number, which can be that of a third name. If the other PLC has a tag with the same name and address, the imported screens use it.
- **The import adds second tags.** This happens if your project has the PLC with another number. For a tag `Jog` that the project has, the import adds `Jog(1)`. It is on the right PLC, but a recipe sheet uses `Jog`.

### After the import

Check these before you save:

- **Tags.** Look in the Tag Name Database for a name such as `Jog(1)`. C-more adds such a tag without a message if your project has a tag `Jog` with another address or data type. The imported screens then use `Jog(1)`, but a recipe sheet uses the `Jog` that your project had before. If a recipe has such a tag, start again with a new copy of the old project file, with the same file name. Give the tag in your code the same PLC, address, data type, text length and retentive setting as the project's tag, or another name. Then convert and import again.
- **Recipe sheets.** Compare each sheet in the Recipe Database with your code. If your project had a sheet with the same name, C-more 9.03 kept the old one without a message.
- **Every screen.** Open each one and compare it with the preview.

### Screen numbers

An import never replaces a screen. If your project has the number of a new screen already, this happens:

| Program | The new screen | The imported buttons to it |
|---|---|---|
| C-more 9.03 | It gets another number. | They open the new screen. |
| EA9 editor, C-more Micro | It gets the lowest free number, without a message. | They open the old screen that has the number. |

In C-more 9.03 and the EA9 editor, the same holds for the imported windows and screen lists.

**Does your PLC use the screen numbers?** Look in Setup > PLC <-> Panel. If "Current Screen" is set, the panel writes the number of its screen to the PLC. If "Switch to Screen Number" is set, the PLC changes the screen. For a CM5 or an EA9 panel, also look for events with the action Screen Change in the Event Manager. If the PLC uses the numbers, change them in the PLC program and in the events, or give the new screens the old numbers.

To give the new screens the old numbers, rename them in C-more:

1. Import the new screens with the numbers from 101, and try them.
2. Delete the old screens with Screen > Delete Screen. Keep the new ones.
3. Open screen 101 and choose Screen > Rename Screen. Under To, write 1 as the Screen Number, and press Rename. Do the same with each new screen.
4. Look at the Start Screen Number in the Panel Manager, and at the events with the action Screen Change. Then transfer the project again.

C-more then changes the number in each button to that screen too, also in Back and Next. C-more 9.03 and the EA9 editor do the same in the screen lists, the windows of `popup` and the events. If another screen has the number, C-more shows an error. We ran these steps in C-more Micro and in the EA9 editor. In C-more 9.03, we tested only Rename Screen.

Leave the numbers from 101 in your script. The next import then finds them free.

**Do not delete the last screen of a project.** C-more Micro then makes an empty screen 1. The import after it gave our screen 1 the number 2, and its buttons opened wrong screens.

### Try the new screens first

With numbers from 101, the old and the new screens can be in one project. While the panel still starts with screen 1, choose a way to the new ones:

- **A button on the old first screen.** Use it if the operators go on with the old screens. In C-more, add a button to screen 1 that opens screen 101, and one to screen 101 that goes back. C-more 9.03 calls the object Screen Change, and the other two programs call it Screen Change Pushbutton. You must add both by hand, because pycmore refuses a button to a screen that is not in its file.
- **The Start Screen Number.** Use it if nobody needs the panel during the test. Set it to 101 and transfer the project, and later back to 1. If your PLC changes the screens already, it can write 101 instead.

The new buttons write to the same addresses as the old ones. So a press on a new screen runs the machine. File > Simulation shows the screens on your computer first.

### Import the screens again

An import only adds screens. So if you change your script later, the screens of the last import must give up their numbers first:

1. Open a new copy of the project. If the copy has another file name than the last one, run `pycmore pull plant --force` once, because a workspace belongs to one file name. If the screens of the last import still have the numbers of your script, such as 101, delete them. If the project has no other screen, give them other numbers with Screen > Rename Screen instead, such as 1.
2. If you changed the recipes of a `recipe_table_button`, delete its sheet in the Recipe Database.
3. Do steps 3 to 7 of [Into your project](#into-your-project) with the new file.
4. Delete the screens of the last import that are left. Then give the new ones their numbers, as in [Screen numbers](#screen-numbers).

What you added by hand to a deleted screen is gone. Check each button on your other screens that opened one. We ran this order in C-more Micro, for a project with no other screen.

### A new panel without an old project

**For a C-more Micro**, `write_micro` writes a whole project. Open the `.mgp` file in C-more Micro with File > Open Project. It has the panel type, the orientation, the screens, the tags, the PLCs, and the messages and the alarms that you passed. Save it under another name, because your script replaces its file at the next run. Then check these before the transfer:

- **The first screen.** The Start Screen Number is 1, also if your file has no screen 1. Give your first screen the number 1, or change it in Setup > Panel Manager.
- **The PLC.** Select it in the Panel Manager. Without `ip=` in `Device`, it has no IP address. For a PLC on the serial port, compare the port, the baud rate and the parity with the PLC. pycmore writes those of a new project.
- **What pycmore does not write:** passwords, function keys, and the settings in Setup > PLC <-> Panel.

Do you add an EA3-T6CL beside an EA3-T4CL that works? Pass the project of the first panel, as in `write_micro("small.mgp", hmi, workspace="large.mgp")`. The new project then has the PLC settings of the first one. C-more Micro opened such files on our computers. We have not transferred one to a panel.

**For a CM5 or an EA9 panel**, the file of `write_ea9` is only for an import, because it is always a project for a 7 inch panel. So choose File > Start Project and Make a New Project. Select your Panel Type, the Orientation and the PLC Protocol, and set the address of the PLC with Protocol Setup. Save the project and follow [the steps for a project](#into-your-project). A new project has an empty screen 1 already.

## Import into an EA9 project

Use the EA9 editor 6.80. Follow [the steps for a project](#into-your-project), with these differences:

- Pass the constant of your panel to `panel`, such as `PANEL_EA9_7IN`.
- If your project has a recipe sheet with the same name and other recipes, the editor adds yours as a second sheet, such as `Recipes(1)`. The new button opens that one.

The editor shows no warning if something does not match. If you forget the tick at Tag Name Database, it makes each missing tag as an internal tag. The screens then look right, but they show no values from the PLC.

The preview and the warnings show how C-more 9.03 draws the objects. The EA9 editor draws many texts wider, so a text that only just fits can break into two lines. In our test, Arial and Verdana were up to 13% wider at 9 points and up to 7% at 16 points. A `trend`, a `gauge` and an `up_down` look a little different. Open each screen in the editor and look at it.

**This was tested only in the EA9 editor.** An object of each type arrived there with all its settings. Nobody has run the screens on an EA9 panel.

## Names in C-more

Each object has a name in C-more. The Property List shows it, and C-more's Language Edit finds a text by the title of the screen and the name of the object. These rules make the name:

1. `name=` is the name.
2. Without it, a call with `tag=`, `tags=` or `opened=` gets the kind and the first tag there: `button("Start", tag="P1_Start")` is `PB_P1_Start`.
3. Any other call gets the kind and the text: `text("Hello")` is `ST_Hello`, and `recipe_button("Cola", values=cola)` is `RC_Cola`.
4. If a name is taken on the screen, the next object gets `_2`, or the next free number.

The kind is two letters, such as `PB` for `button`. An object without a text gets only the kind, and a picture gets the kind and the name of its file. In rules 2 and 3, `_` replaces everything that is not a letter from A to Z or a digit, and a name has at most 40 characters. If you change the text of an object with a tag, its name stays the same. The name of an object without a tag, such as a `text` or a `screen_button`, changes, and Language Edit no longer finds its translations. If you change the title of a screen, Language Edit no longer finds the translations of any text on it. If two objects of the same kind have the same tag, their order in your code decides which one gets `_2`. Pass `name=` to both to avoid that.

## Translations

A CM5 panel can show each text in nine languages. pycmore writes your text in all nine. To translate the texts, you edit a file of C-more in Excel:

1. Import the screens into your project, as [above](#into-your-project).
2. In C-more, choose File > Export > Language Edit and save the file as `texts.xls`.
3. Open it in Excel. `Language1` has the texts of your code. Write the translations into `Language2` to `Language9`, and leave the other columns as they are. Save the file with the type Excel 97-2003 Workbook (*.xls).
4. Run `pycmore check-languages conveyor.eap9 texts.xls`. It finds a translation that is too long for its button, for example. Correct the file and run the command again.
5. In C-more, export Language Edit again, to another file. Then choose File > Import > Language Edit and open `texts.xls`. Without an export since you opened the project, C-more can [stop the import](../limits.md#export-language-edit-just-before-an-import).

`language_button("Deutsch", language=2)` adds a button that changes the language of the panel.

You can also check the file in Python, where `hmi` is your panel. Each problem has a `kind`, a `screen`, an `object` and a `language`:

```python
from pycmore.screens import check_languages

for problem in check_languages(hmi, "texts.xls"):
    if problem.language in (None, 2):
        print(problem)
```

[What `check-languages` checks](command-details.md#what-check-languages-checks) lists the problems.

**Keep `texts.xls`.** If you change your screens and import them again, their texts are not translated. Check the old file against the new `.eap9` file, and import the old file again. An object without a tag has a new name if you changed its text. The command then says which translation has no object. Pass the old name as `name=` in your code to keep it. If you changed the title of a screen, change it in the column Key1 of the file too.

If two screens have the same title, C-more finds their texts by the number of the screen too. The numbers in C-more must then be those in your code.

## C-more Micro

The panels EA3-T4CL and EA3-T6CL use the same code. Pass `PANEL_EA3_4IN` or `PANEL_EA3_6IN`, or its `.portrait`, and write the project with `write_micro`:

```python
from pycmore.screens import PANEL_EA3_4IN, write_micro

hmi = pump_screens(PANEL_EA3_4IN)
write_micro("pumps.mgp", hmi)
```

C-more Micro Programming Software 4.51 opens the `.mgp` file. What you do next depends on your panel:

- **It is new.** The file is its whole project. [A new panel without an old project](#a-new-panel-without-an-old-project) says what to set in it.
- **It has a project already.** Follow [the steps for a project](#into-your-project), with `write_micro("pumps.mgp", hmi, workspace="plant")`. A saved copy of the project works too, such as `workspace="plant.mgp"`.

C-more Micro has only capitals in a tag name, so `write_micro` writes each name in capitals. Your code can say `Pump1`, and the import finds the tag `PUMP1` of your project.

`write_micro` writes each PLC that your tags have.

The EA3-T6CL has fewer pixels than the EA3-T4CL, but they are almost twice as large. So it uses the same sizes, and fewer objects fit: in landscape, two rows of two buttons below the title bar. In portrait, two buttons beside each other fit only with `width=100`. For lamps with a label such as "Pump 1", use `grid(3)` there. In `grid(4)`, C-more Micro leaves out a part of the label. An object that an operator presses should have at least 40 x 40 pixels there.

Rows, columns, grids and groups work as on the other panels. These objects work: `button`, `lamp`, `up_down`, `numeric_entry`, `numeric_display`, `screen_button`, `text_entry`, `text_display`, `recipe_button`, `text_lookup`, `bar`, `gauge`, `screen_list`, `brightness`, `text`, `box`, `circle`, `line`, `picture` and `picture_button`. A `selector` works with `off=`, or with one tag that holds an integer. Any other object is an error, and so is a setting that C-more Micro does not have. Each screen needs a title.

A `text_entry` and a `text_display` for the text in a tag show it in a KOYO font, because the simulator of C-more Micro showed nothing in Arial or in a DSEG font. pycmore picks the KOYO font that is about as large as the one of the theme or of `style=`. To choose another KOYO font, pass `settings={"value.font": Font("KOYO8x16LO", 12)}`. The operator can type the letters A to Z, small letters, digits and spaces.

If objects lie on each other and more than one can show at the same time, pycmore builds them and gives a warning. C-more Micro Programming Software warns about it too: such objects may not work on the panel. In its simulator, the upper object stayed whole, and a press worked only the upper one of two buttons. We have not tested this on a panel. Test your screen on yours. There is no warning about a `box` or a `picture` behind other objects if it has no `visible=` and no tag. If your panel shows the objects on a box wrong, pass `settings={"fill": False}` to the box.

There is no warning either if only one object shows at a time. For two objects, use a pair such as `visible="Fault"` and `visible=when("Fault", "==", 0)`. For more objects, let your PLC write a number, and give each object its own value, such as `visible=when("State", "==", 2)`.

The `visible=` of a `text_display` with `states=` can use only the same tag. For a number without a text, a C-more Micro shows only the label. A CM5 also shows an empty gray box.

A `text_lookup` shows the message with the number in its tag. For a C-more Micro, pass the messages to `write_micro`:

```python
from pycmore import Tag, TagDataType
from pycmore.screens import PANEL_EA3_4IN, Font, MicroMessage, panel, screen, text_lookup, write_micro

with panel(PANEL_EA3_4IN, tags=[Tag("Step", TagDataType.UNSIGNED_INT_16)]) as hmi:
    with screen(1, "Batch"):
        text_lookup("Step", tag="Step")

messages = {
    1: "Filling",
    2: "Mixing",
    3: MicroMessage(3, "Tank is full", text_color=16, font=Font("KOYO16x32LO", 24)),
}
write_micro("batch.mgp", hmi, messages=messages)
```

The simulator showed the messages 1 to 255. For a number without a message, the object was empty.

A C-more Micro shows only whole characters. If the `text_lookup` is too low or too narrow for a character of the message, the operator sees an empty object. `write_micro` warns you about that, and about a long message whose last lines have no room. The warning names the value of the tag. Ignore it if the tag never gets that value.

When you import the project into another one, **do not tick Message Database**. If a number is taken, C-more Micro adds your message under another number and does not warn you. The panel then shows the wrong text. Use `pycmore` for the messages instead:

1. `pycmore add-screens batch.mgp plant` adds the messages that the project lacks to `plant/messages.json`.
2. `pycmore push plant` writes them into the project.

If the project has another text for a number, `add-screens` refuses and shows both texts. You can use the text of the project in your code. You can write your text into `plant/messages.json` and push it. Or you can choose another number for your message, and change your PLC program too.

### Alarms on a C-more Micro

A C-more Micro has up to 16 alarms. An alarm belongs to the project and not to a screen, so it works on every screen. Pass the alarms to `write_micro`:

```python
from pycmore import Tag, TagDataType
from pycmore.screens import PANEL_EA3_4IN, MicroAlarm, numeric_display, panel, screen, when, write_micro

tags = [
    Tag("Pump_Fault", TagDataType.DISCRETE),
    Tag("Door_Closed", TagDataType.DISCRETE),
    Tag("Tank_Level", TagDataType.UNSIGNED_INT_16),
]
with panel(PANEL_EA3_4IN, tags=tags) as hmi:
    with screen(1, "Tank"):
        numeric_display("Level", tag="Tank_Level")

alarms = [
    MicroAlarm("Pump fault", when("Pump_Fault", "==", 1), backlight="red", beep=True, led="F1"),
    MicroAlarm("Tank full", when("Tank_Level", ">=", 90), backlight=("yellow", "normal")),
    MicroAlarm("", when("Door_Closed", "==", 0), led="F5"),
]
write_micro("tank.mgp", hmi, alarms=alarms)
```

- **The first alarm in the list is the most important one.** If the conditions of several alarms are true, the panel shows only the first of these alarms. When that one ends, the next one takes its place.
- **The text** can have the letters, digits and signs of the ASCII table, so no `°` and no `é`. It blinks at the top of the screen and covers a part of the title bar. With `""`, the alarm has no text.
- **A long text** shows only in part, and `write_micro` then warns you. In the simulator, a panel in landscape showed up to 53 characters, an EA3-T4CL in portrait 34 and an EA3-T6CL in portrait 40. Only an EA3-T4CL in landscape has large letters, and only for up to 30 characters. The help of C-more Micro names a limit of 21, so test a longer text on your panel. If you save the project in C-more Micro, it keeps only the first 129 characters of a text. No panel shows the rest, but the project then no longer has it.
- **The condition** needs a tag of the type Discrete, Unsigned_int_16 or BCD_int_16. For any other tag, let your PLC compare the number, and pass the Discrete tag with the result.
- **The number** is the one in the tag. If a `numeric_display` with `decimals=1` shows 90.0, the tag has 900, so pass 900 or `Decimal("90.0")`.
- **`backlight=`** colors the whole screen: `"red"`, `"yellow"`, `"green"`, `"cyan"`, `"blue"`, `"purple"`, `"off"` for a black screen, or `"normal"`. With two colors, the screen blinks between them.
- **`led=`** makes the LED of a function key blink, `"F1"` to `"F5"`. The simulator of an EA3-T6CL shows the LED. The simulator of an EA3-T4CL has no function keys, and nobody has tested `led=` for that panel.
- **`beep=True`** makes the panel beep. The help of C-more Micro says so, but nobody has tested it with pycmore.

The other settings ran in the simulator of an EA3-T4CL. Nobody has tested an alarm on a panel, so check each one there before you rely on it.

**An import does not bring the alarms along.** If you import `tank.mgp` into another project, that project keeps its own alarms and gets none of yours. Type them there under Setup > Alarm Control Setup.

A CM5 panel has no such alarms. It shows events in an `alarm_list`, and [`write_events_xls`](files.md#events-with-an-alarm) writes them. For an event with a beep, use `write_events_all_xls` and add a `SoundAction()`.

### Drawings of a lamp

C-more Micro has drawings for a lamp, such as a lock. Pass the word for one as `look=`:

```python
from pycmore import Tag, TagDataType
from pycmore.screens import PANEL_EA3_4IN, lamp, panel, row, screen, when, write_micro

with panel(PANEL_EA3_4IN, tags=[Tag("Clamp_Closed", TagDataType.DISCRETE)]) as hmi:
    with screen(1, "Fill"):
        with row():
            lamp("Clamp", tag="Clamp_Closed", look="lock")
            lamp("Open", tag="Clamp_Closed", look="red_lamp", visible=when("Clamp_Closed", "==", 0))

write_micro("fill.mgp", hmi)
```

The first lamp shows a closed lock while Clamp_Closed is on, and an open lock while it is off. The simulator of an EA3-T4CL showed this. Nobody has tested it on a panel. A drawing has no text besides its label, so `on=`, `off=` and `role=` are errors.

| `look=` | On | Off |
|---|---|---|
| `power` | a push button with POWER and ON | the same button with OFF |
| `power_dark` | the same as `power` | the button in black, with OFF |
| `pilot` | a push button with ON | the same button with OFF |
| `indicator` | a ring with rays | a black dot |
| `led` | a small lamp with rays | the lamp in black, without rays |
| `lock` | a closed lock with an L | an open lock with a U |
| `contact` | a closed contact | an open contact |
| `face` | a face that smiles, with sunglasses | an angry face |
| `sun` | a sun | a moon |
| `chicken` | a hen | an egg |
| `green_lamp` | a green lamp with eight sides | the same lamp, dark |
| `green_dome` | a round green lamp | the same lamp, dark |
| `green_square` | a green square with a black edge | the same square, dark |
| `green_framed_square` | a green square with a gray edge | the same square, dark |
| `green_led` | a green LED in a dark gray ring | the same LED, dark |
| `green_shiny_led` | a green LED in a light gray ring | the same LED, dark |

Each word with `green_` also exists with `blue_`, `red_`, `white_` and `yellow_`.

pycmore contains none of these drawings. The preview takes them from C-more Micro 4.51 if it is installed on your computer. Otherwise the preview has a box with the word, such as "lock". The `.mgp` file is the same in both cases. If pycmore does not find your C-more Micro, [name its folder](#where-c-more-is-installed).

The same call works for a CM5 panel if C-more Micro is installed on your computer. pycmore then puts the two drawings into the `.eap9` file as a `picture`, with a `text` above it for the label. The checks are those of a `picture` and a `text` too. For example, a button may lie on the drawing, but not on the label. You get a warning if one `lamp` with a drawing or `picture` with a `tag=` covers at least half of another, and both can show at the same time. If you want that, put both in a `stack`, or set `on_top=True` on the upper one. It must not cover a label. Without C-more Micro, the call is an error. Pass two files of your own to `picture(tag="Clamp_Closed", on="locked.png", off="open.png")` then.

If C-more Micro is installed, the preview and the `.eap9` file contain drawings that belong to AutomationDirect. Think of that before you give one of them to somebody.

### Your own pictures on a C-more Micro

`picture` and `picture_button` take the same arguments as on a CM5 panel. This screen shows a logo, a pump that changes with a bit, and a button with a picture:

```python
from pycmore import Tag, TagDataType
from pycmore.screens import PANEL_EA3_4IN, panel, picture, picture_button, row, screen, write_micro

with panel(PANEL_EA3_4IN, tags=[Tag("Pump1_Run", TagDataType.DISCRETE)]) as hmi:
    with screen(1, "Pump"):
        with row():
            picture("logo.png")
            picture(tag="Pump1_Run", on="run.png", off="stop.png")
            picture_button("pump.png", tag="Pump1_Run", action="toggle", label="Pump 1")

write_micro("pump.mgp", hmi)
```

We observed these things in the simulator of an EA3-T4CL. Nobody has tested them on a panel.

- **Colors:** The panel shows fewer colors than your file has. It rounds red, green and blue to 32 steps each, so a soft gradient gets stripes. The preview shows the colors of your file.
- **Clear parts:** A clear pixel of a PNG shows what is below. pycmore mixes a partly clear pixel with the color below it, as on a CM5 panel.
- **Size:** If the picture has to be smaller, pycmore reduces it, because C-more Micro leaves out whole rows and columns of pixels. A larger picture shows each pixel as a block. A file in the size that you need looks best.

A C-more Micro differs in these points:

- A picture of one file can have a `visible=`.
- A picture with `states=` has at most 17 pictures.
- C-more Micro does not turn a picture. Turn it in its file.

C-more Micro stores a picture with 3 bytes for each pixel, and once if several objects show it. A project can become too large for the panel. C-more Micro then shows the error GUI-164 when you send the project, and its help names no size. A picture of 480 x 272 pixels takes about 390 KB.

### Labels with several lines on a C-more Micro

On a C-more Micro, a label with a line break can take more room than its lines need. If you make the object higher, C-more can add empty lines to the label. The rest of the object can then get less room. With a label of two lines in 12 points, the number in a `numeric_entry` has 37 pixels if the object is 75 pixels high, and only 20 if it is 76.

The label of a `gauge`, of a `brightness` and of a `text_display` with `states=` takes only its own lines. pycmore assumes the same for a `trend`, and nobody has measured that.

The preview shows the room that C-more leaves, and pycmore tells you if that is too little. If the label can take the height that you add, the message names no height. At the standard size, a `bar` and a `selector` have too little room. A label with one line takes only that line. We measured this in the simulator of an EA3-T4CL, and not on a panel.

### Other objects on a C-more Micro

A `bar` and a `gauge` look different on a C-more Micro:

- They show no digits. To show the number too, add a `numeric_display`.
- With `decimals=` and a tag that holds whole numbers, the numbers of the scale would have no point. pycmore refuses that. Pass `settings={"divisions.tick_numbers": False}`, and add a `numeric_display` with the same `decimals=`.
- A `bar` has no frame and cannot be a ring.
- A `bar` can have a line at a target. `settings={"target.value": 80}` draws it at 80, and `settings={"target.tag": "Setpoint"}` at the number in that tag. Add `"target.colors_above": True`, and the bar changes its color while its number is more than the target. We tested this in the simulator, and not on a panel.
- A `gauge` is a half or a quarter of a circle. The error for any other `start_angle` or `sweep` lists what you can pass.

`screen_list` and `brightness` differ too:

- `screen_list` needs `settings={"object_type": "popup", "content.text": "Screens"}`. It is one button that opens a list over the whole panel. The list sorts the screens by number, and its top row is marked. A tap on a marked row shows its screen. A tap on another row marks that row. If you want one button for each screen, use a `row` of `screen_button`s.
- `brightness` has no frame. Its label is a separate text. Its number shows only in a KOYO font, as the text of a `text_entry` does.

You write a `trend` the same way for a C-more Micro, but the panel does less with it. These facts are from C-more's simulator:

- **The graph is empty each time that its screen opens.** The panel does not read the tags while it shows another screen, and an operator cannot look at the past.
- It has at most 24 points, for any `minutes=`. With `minutes=10`, the panel reads the tag 21 times. A short peak between two points does not show.
- In the simulator, a graph with `minutes=10` showed the last 12 minutes. Nobody has measured a panel, so yours may do the same.
- It has at most 8 lines. The name of each line is a separate text below the graph. The size that you pass counts for the graph and the names together.
- A line stays at the edge of the graph while its number is outside `limits=`. So a line at the edge can stand for any number past the limit. To show the number too, add a `numeric_display`.
- It has no buttons and shows no times. A title can say how long the graph is, such as `settings={"x_axis.title": "10 minutes"}`. Measure the time on your panel first. If your panel does the same as the simulator, that title is wrong, and the graph shows 12 minutes.

For some of the other objects, you can use this instead:

| On a CM5 panel | On a C-more Micro |
|---|---|
| `switch` | `button` with `action="toggle"` |
| `recipe_table_button` | a `recipe_button` for each recipe |
| `selector` with a Discrete tag for each choice, without `off=` | a `selector` with one integer tag and `states=`, or with two Discrete tags and `off=` |
| `alarm_list` | [`alarms=`](#alarms-on-a-c-more-micro) of `write_micro`, or a `lamp` for each alarm. Neither keeps a list of past alarms. |
| `popup` | a `screen` with `back=` |
| `valve` | two `lamp`s, one for each limit switch |

## Start from an old project

`pycmore write-script` writes a Python script that makes the screens of an `.eap9` file of the EA9 editor or an `.mgp` file of C-more Micro. pycmore guesses the rows, so the script is a start and not a finished one. pycmore cannot read a `.cmpv` file, because C-more encrypts its screens.

1. **Write the script.** The command only reads the project.

    ```bash
    pycmore write-script line3.eap9 line3.py
    ```

2. **Tidy it up.** Run `python line3.py`. It saves a picture of each screen in the folder `preview tidy`, and it writes `line3 tidy.eap9`, or `line3 tidy.mgp` for an `.mgp` file. Both are beside the script, from whichever folder you run it. Read the comments at the top of the script and at the objects. They name what differs from the old project. Change the script and run it again until you like the pictures.
3. **Import the new screens.** Follow [Into your project](#into-your-project) with `line3 tidy.eap9` or `line3 tidy.mgp`. Skip its step 2, because the script has set the screen numbers. For an EA9 project, read [Import into an EA9 project](#import-into-an-ea9-project) too. The new screens use the tags that the project has. If the script has `messages`, read [Messages](#messages-of-an-old-micro-project) first. If it has `alarms`, read [Alarms](#alarms-of-an-old-micro-project).
4. **Set the passwords again.** pycmore writes no password and no interlock. In an `.mgp` file, it writes no press delay either. The top of the script lists each screen and each object that had one. The new ones have none, so anyone at the panel can use them. Set a password for the screen in C-more or in C-more Micro Programming Software. A password for the screen does not replace an interlock or a press delay.
5. **Delete the old screens of an `.mgp` project.** Try the new screens on a panel first. In the Panel Manager, set Start Screen Number to the new first screen, such as 101. pycmore does not write function keys. If the old screens have some, comments in the script name them. Add those keys to the new screens before you delete the old ones. Then delete the old screens with Screen > Delete Screen. The new screens keep their tags. Before you delete tags that you no longer need, open the Tag Name Database and press OK. C-more Micro counts the uses of each tag again only then. [Try the new screens first](#try-the-new-screens-first) says how you reach them while the panel still starts with an old one, and [Screen numbers](#screen-numbers) how the new ones get the old numbers.

For an `.eap9` file, each screen keeps its number, so the old screens must give up theirs before the import. Give one old screen a number that the script does not use, with Screen > Rename Screen. Choose a screen that no event opens, because the events follow the new number. Delete the others, import the new screens, and then delete that one. Then look at the Start Screen Number in the Panel Manager. We ran this order in the EA9 editor. The script says how many events the project has, but it does not make them. To get the events and the messages, open the old project in the EA9 editor 6.80 or in C-more 9.03 and run [`pycmore pull`](command.md#ea9-and-c-more-micro). If you want to `push` them later, open it in the program in which you will push. A folder that you pulled from one program does not work with the other.

For an `.mgp` file, the script adds 100 to the number of each screen, so the old and the new screens can be in one project. If one of those numbers is taken or too high, the new screens get the first free numbers, and the top of the script lists them. A button that goes to another screen goes to the new one.

Parts of such a script look like this:

```text
HERE = Path(__file__).parent

plc = Device("click", ip="192.0.2.10")
tags = [
    plc.tag("P1_START", "C1"),
    plc.tag("P1_STOP", "C2"),
    plc.tag("LEVEL", "DS1"),
]

with screen(1, "Pumps", back="Main"):
    # The title of the old screen was "SCR1".
    with row():
        button("Start", tag="P1_START", role="start", grow=1)
        button("Stop", tag="P1_STOP", role="stop", grow=1)
    with row():
        numeric_display("Level", tag="LEVEL", digits=3, suffix="%", grow=1)
        # Missing: pycmore has no call for KeyButton 'Enter', 90 x 60 at 380, 60.
        spacer()

hmi.save_preview(HERE / "preview tidy")
write_ea9(HERE / "line3 tidy.eap9", hmi, workspace=HERE / "line3.eap9")
```

`HERE` is the folder of the script. If the old project is in the same folder, you can move the folder, and the script still works. If the project is somewhere else, the script has its whole path.

**The tags and the PLCs:**

- The script has a line for each tag that its objects use. If a PLC has more than 12 of them, they share a table of names and addresses. The other tags stay in the old project, and an import does not change them. The top of the script says how many there are, and how to use one.
- A tag of a PLC that is no CLICK, Productivity or Do-more comes from the old file. A comment says so. Keep the old file in its place then.
- The last line passes the old project as `workspace`. So the PLCs keep their numbers and addresses, and the import adds no second PLC. An import also compares some settings of a tag that have no effect, such as Retentive. pycmore copies these from the old project, but a value that you type in the code stays. Without `workspace=`, the import can add every tag again, as `P1_START(1)`. If you import the screens into another project, pass that one: its file, or the folder of `pycmore pull`.

**What the script changes:**

- A text alone at the top of a screen, or with only screen buttons beside it, becomes the title of the screen. The title is then in a title bar, and a comment names the old one. The text must be larger than the other texts. If it could be the name of an object, such as the number below it, it stays a text and the screen gets no title bar. The same holds for a text with a page number or a date, for one that ends in ":", "!" or "?", and for one that two screens have. It also holds if another object overlaps the text or a button beside it. If the objects would then be outside the panel, need smaller fonts or cause more warnings, the screen gets no title bar either.
- On a screen with a title bar, a button "Back" or `<<` becomes `back=`, and "Next" or `>>` becomes `next=`. A button that says it in another way, such as "Return" or "Zurück", goes into a `title_bar` block and keeps its text. So does a Back that had more settings, such as a condition or a password. A button "Menu" or "Main" goes there too, if the only other buttons that open a screen are for back and next. A button that overlaps another object stays where it is, because that object can be a cover that locks it.
- If the widest object of a row is at most 1.5 times as wide as the narrowest one, all objects of the row get the same `grow=`, usually 1, and the same width. Otherwise each object keeps its width, such as a long text field beside a short number.
- Objects that were nearly in line become a row or a column, so their places and sizes change. A frame gets the size of the objects inside it. If the rows do not fit on a screen, if two objects overlap only in part, if a frame would have other objects inside it, or if a stack would hide a warning about a press, each object of that screen has its old place with `at=`. So does a screen that another one shows in a popup window, because the window shows only a part of it. A comment says so. The upper one of two objects stays on top. On a screen where the objects keep their old places, those that lie in one place are in a `stack(at=...)`, if each has a condition of its own and their places and sizes differ by at most 2 pixels. For a CM5 and an EA9 panel, the script makes no stack if two buttons can show at the same time and one press could work either of them. In a stack, you would get no warning that the press works only the upper one. The top of the script lists the screens on which other objects lie on each other.
- The screens get the standard theme of pycmore. It decides the colors, the fonts, the frames, the alignments and the places of the labels. A label that was below its button can be above it. A number or a text that was much larger than the others stays larger.
- A button gets `role="start"` or `role="stop"` if its whole text says so, such as Start, ON, Stop or HALT. A longer text such as "Fan ON" needs a tag that agrees, such as `FAN_START`. A button that turns its bit off is no start, and a toggle gets no role. Neither does a button with a lamp whose color changes, because the color of the role would hide the lamp. A red, yellow or green lamp or shape gets a role too. So does a `text` with exactly the colors of the role `"success"`, `"info"`, `"warning"` or `"danger"`. The top of the script lists these objects. It also lists each object with a strong color that the theme leaves out, such as a yellow button, a lamp that was red when off, or a red text. If a button no longer changes its color, the list says so too. Give them back what the operator needs.
- The script reads the pictures of the old project from PNG files. The command saves them beside the script, as `line3_picture_1.png` and so on. If a file of yours has that name, the picture gets the next number. Keep them beside the script, because it looks for them there. A picture that did not fill its object, or that had another shape, becomes a file in the size of the object. The rest of that file is clear.
- For an object that pycmore cannot make, the script has a comment that starts with `Missing:`. In a row, a `spacer()` keeps its place. The command prints how many there are. Keep the old screen, or add the object by hand after the import. Examples are a button that opens a popup window, a picture that a tag moves, and a recipe button that copies a number to a tag with fewer bits.
- A number or the text of a tag that does not fit gets a smaller font. If the tag holds more characters than fit, the call has `longest_text=`. If the old object had room for more, a comment says so.
- If a text display showed its text only while a trigger was true, it gets `visible=` with that condition. This hides the frame and the label too, and a comment says so.
- For a setting that pycmore cannot write, such as the text of a button in a second language or a picture that is turned by 90 degrees, the object has a comment that starts with `Different in the old project:`. If pycmore refuses the setting, the comment says why. If pycmore does not know a setting, a comment at the top of the screen names the objects that have it. Compare them with the old screen. For the title, Back and Next, the comment is at the top of the screen.

With `--exact`, the screens look as they were: each object keeps its old place, size, colors, font and frame, and each screen its page color. Such a script saves its pictures in `preview` and writes `line3 new.eap9` or `line3 new.mgp`, so you can compare the two. The comments name what still differs. To keep only some screens as they were and tidy the others, name them after the two files, by the title or by the number in the old project: `pycmore write-script line3.eap9 line3.py --exact Main 5`. If a title has only digits, a screen with that number comes first.

### Messages of an old Micro project

If the script has a `text_lookup`, it also has the messages of the old project, in the list `messages`. You can change them there. A message that `write_micro` refuses is only a comment, such as one with a number above 255.

The old project has these messages already. An import never replaces a message. If the number is taken, C-more Micro gives the new message the number after the highest one and does not warn you. The tag of the `text_lookup` still has the old number, so the panel shows the old text. What you do depends on the script:

- **You changed no message.** Do not tick Message Database when you import. The new screens show the messages of the old project.
- **You changed or added a message.** Do not tick Message Database then either. Work in this order:

    1. Open the copy of the project in C-more Micro, and run `pycmore pull plant`. Write each changed text into `plant/messages.json`.
    2. Run `pycmore add-screens "line3 tidy.mgp" plant`. It adds the messages that the project lacks, and names each text that still differs.
    3. Run `pycmore push plant`. Then save the project and import `line3 tidy.mgp`.

    The old screens also show the new messages then.

If the script has no `text_lookup`, it has no messages. Its top says how many the old project has.

### Alarms of an old Micro project

The script has the alarms of the old project in the list `alarms`, and `line3 tidy.mgp` gets them. An alarm that `write_micro` refuses is only a comment, such as one whose tag is a Signed_int_16.

An import does not bring them along, so the old project keeps its own alarms. To change one there, use Setup > Alarm Control Setup.

### The old project in Python

`write_script` does the same as the command. `read_ea9` reads an `.eap9` file, and `read_micro` an `.mgp` file:

```python
from pycmore.screens import read_ea9, write_script

write_script("drinks old.py", read_ea9("drinks.eap9"), exact=True)
```

`exact=["Main", 5]` keeps only these screens as they were.

### If pycmore refuses the project

The command writes the script for any PLC. But if `write_ea9` or `write_micro` cannot write the project, the last line of the script ends with an error. The command says so, and the top of the script lists the reasons. The script still saves the pictures of the screens.

| Reason | What you can do |
|---|---|
| A tag is a system tag of C-more, such as `SYS SECOND`. | Give the object another tag, or leave the object out and add it in C-more. |

## Objects without a function

pycmore has no function for these objects of the EA9 editor. Another function does the job, or you add the object in C-more after the import:

| Object in the EA9 editor | What you can do |
|---|---|
| Step Switch | A `button` and a `text_display`, as below. |
| Triggered Text | `text_display` with `on=` and `off=`. |
| Bitmap Text | A `picture` from a PNG file. |
| Triangle | `box(look="triangle")`. It can point up, down, left or right. On a C-more Micro, it can only point up. |
| Frame | A `box`, or a `group` with a label. |
| Key Button | `numeric_entry` and `text_entry` open a keypad of C-more. |
| Volume Control or Increment/Decrement Hour in another style | `volume` always shows the bars, and `system_button` always one button for the hour. Add another style in C-more. |
| PID Faceplate Bar Meter, PID Faceplate Trend Graph | C-more 9.03 removes them when it converts the file. Use a `bar` for each number, and a `trend` for the graph. |

A Step Switch goes one step on at every press, whichever step the operator presses. It remembers its own position and does not read the tags. Use a button instead, and let the PLC do the steps:

```python
from pycmore.screens import PANEL_7IN, button, panel, row, screen, text_display

with panel(PANEL_7IN) as hmi:
    with screen(1, "Fan"), row():
        button("Next speed", tag="Fan_Next")
        text_display("Fan", tag="Fan_Speed", states={1: "Low", 2: "Medium", 3: "High"})
```

C-more 9.03 also has objects and settings that the EA9 editor does not have, such as the Pipe and the Polyline. No `.eap9` file can have them, so pycmore cannot write them.

**Put what you add by hand on a screen of its own, if you can.** If you change your code later, you delete the old screens in C-more and import the new ones. Everything that you added to an old screen is then gone.

## What pycmore does not do

- It does not change a screen that you drew in C-more. An import only adds screens.
- It does not import the screens into your project, and it does not transfer a project to a panel. You do both [in C-more](#into-your-project).
- It writes no messages, alarms or passwords into the `.eap9` file. `text_lookup` and `alarm_list` show the messages and the alarms of your project. Set a password in C-more after the import.

**Test each screen on the panel before you use it.** One person has tried the sizes and the touch of the test screens on a CM5-T4W. Nobody has checked another panel. pycmore does not claim that a theme meets a standard.

**Do not rely on a panel for the safety of people.** A button on a screen is not an emergency stop. Wire the emergency stop as your safety standard requires.
