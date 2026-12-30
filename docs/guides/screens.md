# Screens from Python

Write the screens of a panel as Python code, look at a preview, and import them into your C-more project. If you have never used pycmore, start with [Your first screen](../getting-started/first-screen.md).

This page shows how to place objects and how to write many screens. It also says what the warnings mean, and what pycmore does not do. The other pages have the rest:

- [Objects and roles](screens-objects.md): buttons, trends, recipes, valves and windows, and the meaning of each color
- [Tags and PLCs](screens-tags.md): the tags of a CLICK, a Productivity, a Do-more or another PLC
- [Sizes, fonts and colors](screens-look.md): the constant of your panel, and a look of your own
- [Into your project](screens-import.md): every step up to the running panel
- [Translations](translations.md): the texts in other languages
- [C-more Micro](screens-micro.md): what differs on an EA3-T4CL and an EA3-T6CL
- [Start from an old project](screens-old-project.md): a script from the screens that you have

The [cheat sheet](cheatsheet.md) has the panels, every object and what costs time on one page.

**This is early work.** The module `pycmore.screens` can change in any release. One project of test screens has run on a CM5-T4W. Nobody has run one on another panel.

You need Windows, Python 3.11 or later and C-more 9.03. For a C-more Micro, you need C-more Micro 4.51 instead, and for an EA9 panel the [EA9 editor 6.80](screens-import.md#import-into-an-ea9-project). pycmore makes tags of a CLICK, a Productivity or a Do-more, and internal tags. It writes the tags of another PLC only if your project has them.

## Install

Install pycmore 0.3 or later with [uv](https://docs.astral.sh/uv/getting-started/installation/):

```bash
uv init --bare --python 3.13 plant-hmi
cd plant-hmi
uv add "pycmore[click]"
```

The folder `plant-hmi` is for your scripts. In it, `uv run pump.py` runs the script `pump.py`. For each `pycmore` command in this guide, write `uv run pycmore`, such as `uv run pycmore pull plant`. On a second computer, `uv sync` installs the same version of pycmore from the `uv.lock` in the folder.

Without uv, make the folder yourself, and run `pip install "pycmore[click]"` in it. Then write `python pump.py` for `uv run pump.py`, and `pycmore` for `uv run pycmore`. Do not use `uv tool install` for screens, because your scripts cannot import pycmore then.

## A complete example

Open your project in C-more. In a terminal, copy its tags into a folder:

```text
> uv run pycmore pull plant
Pulled plant.cmpv into plant:
  4 tags
  1 message
  1 event
Wrote AGENTS.pycmore.md, cmore-cheatsheet.md, AGENTS.md and CLAUDE.md for AI agents.
```

If you only want to try pycmore, you need no project. Skip this step, and leave out `workspace="plant"` at the end of the script. Also skip `add-screens` and `push` below. The file then has a CLICK with the name `DEV001` on Ethernet, without an IP address. Pass `ip=` to `Device`, or set the address in C-more.

Then save this script as `conveyor.py` next to the folder `plant`, and run `uv run conveyor.py`:

```python
from pycmore import Device
from pycmore.screens import PANEL_7IN, Panel, Screen, button, lamp, numeric_display, row
from pycmore.screens import write_ea9

plc = Device("click")
tags = [
    plc.tag("Jog", "C1"),  # a bit
    plc.tag("Speed", "DS1"),  # a whole number
]

with Panel(PANEL_7IN, tags=tags) as hmi:
    with Screen(1, "Conveyor"):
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
uv run pycmore add-screens conveyor.eap9 plant
uv run pycmore push plant
```

Save the project in C-more. Then convert the file, so that C-more can import it:

```bash
uv run pycmore convert-screens conveyor.eap9
```

This makes `conveyor.cmpv`. When you convert the file again after a change, add `--force` to replace the old one. Import the screen in C-more:

1. Choose File > Import > Project Data and open `conveyor.cmpv`.
2. Tick Screen Data and Tag Name Database, and nothing else. Select all screens and press OK.

[Into your project](screens-import.md) has all the steps up to the running panel.

## Rows, columns, grids and groups

```python
from pycmore import Device
from pycmore.screens import PANEL_7IN, Panel, Screen, button, grid, group, lamp
from pycmore.screens import numeric_display, numeric_entry, row, spacer

plc = Device("click")
tags = [plc.tag(f"Valve{n}", f"C{n}") for n in range(1, 7)] + [
    plc.tag("Level", "DS1"),
    plc.tag("Setpoint", "DS2"),
]

with Panel(PANEL_7IN, tags=tags) as hmi:
    with Screen(1, "Rows"):
        with row():
            button("Open 1", tag="Valve1")
            button("Open 2", tag="Valve2", width=240)
            spacer()
            button("Open 3", tag="Valve3")
        with row(grow=1):
            button("Open 4", tag="Valve4", grow=1)
            button("Open 5", tag="Valve5", grow=2)
    with Screen(2, "Groups"):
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

## Repeated tiles and many screens

Write your own function for what repeats. It calls the same functions. The objects go into the `with` block in which you call it. [Screen examples](examples.md) has such functions for pumps, tanks, valves and more.

```python
from pycmore import Device
from pycmore.screens import PANEL_4IN, PANEL_7IN, Panel, Screen, button, column, grid, lamp
from pycmore.screens import pages, screen_button, title_bar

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
    with Panel(size, tags=pump_tags) as hmi:
        with Screen(1, "Menu"):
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

`pump_screens` gets the size of the panel, so the same code makes the screens for a 4 inch panel:

```python
hmi = pump_screens(PANEL_4IN)
hmi.save_preview("preview/4 inch")
```

![The same screen on a 4 inch panel, with smaller buttons and texts](images/pumps-4-inch.svg)

[Another panel size](screens-look.md#another-panel-size) has the constant of each panel.

If a screen has several rows, also pass their number, as in `grid(4, 3)` for 12 objects on each screen. Otherwise a last screen with 2 objects has one high row, and the objects are in the middle of the screen.

`to=`, `back=` and `next=` accept the title of a screen or its number. `to="Pumps"` finds the first of the screens that `pages` makes. `back="Pumps"` finds the last one if the `next=` of those `pages` leads to the screen with that `back=`. A screen still has a number, because C-more and your PLC know it by that number, and it should not change when you add a screen. A title finds only the screens of the same `Panel` block, and becomes a number when the block closes. So if you leave out the screen that it names, do not give its number to another screen. If you write the screens of two `Panel` blocks for the same panel into one file, use the number between them. `write_ea9` refuses a button to a screen that is not in the file.

`role=` says what an object is for, such as `"start"`, `"stop"` or `"danger"`. [The roles](screens-objects.md#the-roles) lists them. The theme of the panel gives each role its colors. To change them on every screen, pass another theme, such as `Panel(PANEL_7IN, PLANT_DARK, tags=tags)`. [Your own look](screens-look.md#your-own-look) shows how to make one.

If the screens differ in their titles or in the number of objects, write the loop yourself. `back=` and `next=` of `Screen` add the same buttons:

```python
areas = {"Well": pumps[:2], "Filter": pumps[2:6], "Tank": pumps[6:]}

with Panel(PANEL_7IN, tags=pump_tags) as hmi:
    with Screen(1, "Menu"):
        for area in areas:
            screen_button(area, to=f"{area} pumps")
    for number, (area, names) in enumerate(areas.items(), start=20):
        with Screen(number, f"{area} pumps", back="Menu"):
            with grid(4):
                for name in names:
                    pump_tile(name)
```

## A password for a screen

`password=` of `Screen` names the group of people that can open the screen:

```python
with Panel(PANEL_7IN, tags=tags) as hmi:
    with Screen(1, "Menu"):
        screen_button("Settings", to="Settings")
    with Screen(2, "Settings", back="Menu", password="Managers"):
        numeric_entry("Setpoint, mm", tag="Setpoint", limits=(0, 2000))
```

For several groups, pass a list, as in `password=["Managers", "Engineers"]`. The password of each of them then opens the screen. `pages` accepts `password=` too, for all its screens. The groups are Managers, Engineers, Supervisors, Maintenance, Shift 1 Operators, Shift 2 Operators, Shift 3 Operators and General.

**pycmore never writes a password.** It writes only which groups can open the screen. Each group has one password for the whole project, and the import keeps those of your project. In a blank project of C-more 9.03, each group already has a password, and it is the same for all of them. We do not know this for the EA9 editor. So set your own passwords under Setup > Configure Password.

If your project has other names for the groups, `password=` still accepts only the names above. Each one stands for a place in that list. So `"General"` is the eighth group of your project, whatever its name is there.

These have no password:

- **The screen that the panel shows at the start.** It opens without one, also if it has `password=`. The panel asks when a button opens it later.
- **A `Popup`.** Pass `password=` to each `Screen` that opens the window, and do not open it from the start screen. Then the panel asks before the operator gets to the button of the window.
- **A single button.** `password=` is only for a whole screen.

We tested this in the simulators of C-more 9.03 and of a C-more Micro, and not on a panel. Nobody has tried it on an EA9 panel or in its simulator. A C-more Micro has no `Popup`. `index.html` in the folder of `save_preview` names the groups of each screen.

## Warnings and errors

If something does not fit, you get a warning, and pycmore builds the screen all the same. Five lamps are too wide for a 4 inch panel:

```python
with Panel(PANEL_4IN, tags=pump_tags) as hmi:
    with Screen(1, "Pumps"):
        with row():
            for name in pumps[:5]:
                lamp(name, tag=f"{name}_Run")

hmi.save_preview("preview/too wide")
```

```text
Panel() at pumps.py:1: LayoutWarning: Please check these lines:
pumps.py:3: layout  the row needs 582 pixels of width and has 464. Pass grow=1 to each lamp in it, and they fit

layout  Make something in it smaller, or put something on another screen.

Found 1 warning. It does not stop pycmore. save_preview() explains it in index.html.
```

![The fifth lamp extends past the right edge of the panel, which is a dashed line](images/too-wide.svg)

The warning suggests `grow=1` only if everything that the same line of your code adds then fits, on all screens of the panel, with enough room for a finger and for the texts.

Python prints one `LayoutWarning` for the whole `Panel` block. It has a short line for each place in your code. The word after the number of the line is the kind of the warning, and what helps is below, once for each kind. The kinds come in this order:

| Kind | What it says |
|---|---|
| `access` | An old screen has, or may have, a password, and the new one has none. Or an old object has a password, an interlock or a press delay, and the new one does not. Only `write_ea9` and `write_micro` say so, if `workspace=` is a project file. |
| `tags` | Two objects write the same tag, or two tags have the same address. |
| `numbers` | The operator and the PLC can read a number as different values. |
| `stop`, `window`, `press` | An operator may not reach a Stop, a window may not open or close, or a press does something that the operator does not see. |
| `overlap` | Objects lie on each other. |
| `check` | Your script has a number for the tag, such as 505 for 50.5. Only you know if it is right. |
| `digits` | A number can be longer than its object shows. |
| `small` | An object is small for a finger. |
| `layout`, `text`, `drawing` | Something does not fit, or is hard to see. |
| `look`, `unused` | An object gets another look than you asked for, or an argument has no effect. |
| `file` | A writer leaves something out of the file. |

If a kind has more than 10 lines, Python prints the first 10 and the number of the others. It prints every line about a Stop and every `access` line, also if there are more than 10. If several warnings share a line, the line says how many more there are. `index.html` and `hmi.warnings` have the whole text of every warning of the `Panel` block. `write_ea9` and `write_micro` run after the block, so their warnings are only in the `LayoutWarning` that they give. Its attribute `texts` has the whole texts. Numbers that are too long and objects that are small are in a table there.

`warnings.simplefilter("ignore", LayoutWarning)` turns the warnings off. With `"error"`, the first `Panel` block with a warning ends your program.

The preview shows the edge of the panel as a dashed line.

A text that C-more does not show in full gets a warning too, and the preview has a red dashed outline around it. C-more breaks a long text at a space, but not a label. The preview shows one state and the first language. If a text does not fit in another state or language, the warning names it, and the outline is around the whole object. It is also around the whole object if a text does not fit in an upper object of a `stack`. pycmore does not know your messages, the screen names in a `screen_list` or the text in a tag. It warns about these only if one line has no room.

If C-more leaves out a part of a `trend`, the outline is around the graph.

A gray dashed outline at the right edge of an `alarm_list` means that some columns are hidden. That gets no warning.

A wrong tag, a wrong value, a title that no screen has, or a gauge that is too small for its numbers is an error. You get it when the `Panel` block ends. It lists the problems of all screens, each with the line of your code. pycmore writes no file.

If you pass a wrong argument to a function that adds an object, such as `lamp`, the same error names the argument to pass. A wrong argument of `Panel`, `Screen`, `pages`, `Popup`, `row`, `column`, `grid`, `group`, `stack`, `spacer`, `title_bar`, `when`, `Font` or `Style` is a `TypeError` of Python. It ends your program at once.

`write_ea9` checks more when it writes, such as a button with the number of a screen that does not exist. It then raises a `ValueError` and writes no file.

```python
with Panel(PANEL_4IN, tags=pump_tags) as hmi:
    with Screen(1, "Pumps"):
        lamp("Pump 1", tag="Pupm1_Run")
```

```text
LayoutError: Screen 1 "Pumps": lamp "Pump 1" (Pupm1_Run) at pumps.py:3: tag is 'Pupm1_Run'. There is no tag with that name in tags. Did you mean 'Pump1_Run'?
```

### Two objects with one tag

You get a `tags` warning if two objects with different labels write the same tag in the same way. Then one of them is often a copy whose tag nobody changed:

```text
pumps.py:12: tags  "Batch size" and "Batch time" (line 13) set the same tag, 'Batch_Size'
```

pycmore compares all objects of the panel with which an operator sets a value, such as a `numeric_entry` and a `slider`. Two of these get a warning even if they take turns with `visible=`, because one value then has two labels and the operator sees only one of them.

pycmore also compares the buttons that do the same, such as two that turn on one bit. The text of a button and its `label=` count as its label. If only one of two buttons has a `label=`, pycmore compares only their texts.

If you want both objects, ignore the warning. These get none:

- Two objects with the same label. Capitals, spaces and a unit do not count, so "Speed" and "SPEED (rpm)" are the same.
- Buttons that do different things, such as one that turns a bit on and one that turns it off.
- Buttons and recipe buttons that take turns with `visible=`, so that the operator never sees both.
- Buttons that open the same `Popup`.
- An object without a label, and an object that only shows the tag.

## What pycmore does not do

- It does not change a screen that you drew in C-more. An import only adds screens.
- It does not import the screens into your project, and it does not transfer a project to a panel. You do both [in C-more](screens-import.md).
- It writes no messages, alarms or passwords into the `.eap9` file. `text_lookup` and `alarm_list` show the messages and the alarms of your project. A screen can have [password groups](#a-password-for-a-screen), but you set their passwords in C-more.

**Test each screen on the panel before you use it.** One person has tried the sizes and the touch of the test screens on a CM5-T4W. Nobody has checked another panel. pycmore does not claim that a theme meets a standard.

**Do not rely on a panel for the safety of people.** A button on a screen is not an emergency stop. Wire the emergency stop as your safety standard requires.
