# Screens from Python

Write the screens of a panel as Python code, look at the pictures, and import them into your C-more project. If you have never used pycmore, start with [Your first screen](../getting-started/first-screen.md).

**Try your screens on a copy of the project first.** Our test screens ran in the simulators of C-more 9.03, the EA9 editor and C-more Micro, and some of them on a CM5-T4W panel, but on [no other panel](../limits.md). Read the [changelog](https://github.com/ssweber/pycmore/blob/main/CHANGELOG.md) before you upgrade.

## Install

You need Windows, C-more 9.03 and [uv](https://docs.astral.sh/uv/getting-started/installation/). For an EA9 panel, you need the [EA9 editor 6.80](screens-import.md#import-into-an-ea9-project), and for a C-more Micro [C-more Micro 4.51](screens-micro.md).

```bash
uv init --bare --python 3.13 plant-hmi  # a folder for your scripts
cd plant-hmi
uv add "pycmore[click]"  # version 0.4 or later
```

Without uv, run `pip install "pycmore[click]"`. Then write `python conveyor.py` for `uv run conveyor.py`, and `pycmore` for `uv run pycmore`. Do not use `uv tool install`: your scripts cannot import pycmore then.

## A complete example

Open **a copy** of your project in C-more, because C-more can save by itself. Get its PLCs and its tags:

```text
> uv run pycmore pull plant
Pulled plant.cmpv into plant:
  4 tags
  1 message
  1 event
Wrote AGENTS.pycmore.md, cmore-cheatsheet.md, AGENTS.md and CLAUDE.md for AI agents.
```

Save this script as `conveyor.py` next to the folder `plant`:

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
    with Screen(101, "Conveyor"):  # a number that your project does not have
        with row():
            button("Jog", tag="Jog")  # on while the operator presses it
            lamp("Jogging", tag="Jog")
            numeric_display("Speed, rpm", tag="Speed")

# 850 is a sample value for the picture.
hmi.save_preview("preview", values={"Speed": 850})
# This replaces an old conveyor.eap9 without asking.
write_ea9("conveyor.eap9", hmi, workspace="plant")
```

Run it with `uv run conveyor.py`, and open `preview/index.html` in your browser:

![A screen with a Jog button, a lamp and a number in one row](images/conveyor.svg)

When you like the screen, bring it into the project:

```bash
# Add the new tags to the files in "plant", and then to the open project.
uv run pycmore add-screens conveyor.eap9 plant
uv run pycmore push plant

# Save the project in C-more. Then make conveyor.cmpv, which C-more can import.
uv run pycmore convert-screens conveyor.eap9
```

In C-more, choose File > Import > Project Data and open `conveyor.cmpv`. Tick Screen Data and Tag Name Database, and nothing else. Select all screens and press OK.

[Into your project](screens-import.md) has all steps up to the running panel. **Keep `workspace=`.** Without it, a button can end up on the wrong PLC. Leave it out only to try pycmore without a project.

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
| nothing | It has the standard size for the panel. |
| `width=240`, `height=100` | It has that size in pixels. |
| `grow=1` | It fills the space that is left, in both directions. `grow=2` gets twice as much. |
| `horizontal="stretch"` | It is as wide as its column or its grid cell. In a row, `vertical="stretch"` does the same for the height. |
| `at=(x, y, width, height)` | It has an exact place, counted from the corner of the block around it. |

- The first argument is the label above the object. `""` is no label.
- `spacer()` is empty space. It pushes what follows to the end of the row.
- `row`, `column`, `grid`, `group` and `stack` accept the options of the table too.

## Repeated tiles and many screens

Write a function for what repeats, and call it where you want the objects:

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

`pages` makes a screen for each part of the list, here the screens 10, 11 and 12, and links them with Back and Next. `title_bar` adds your own objects to the bar at the top. If a screen has several rows, pass their number too, as in `grid(4, 3)`.

The same code makes the screens for [another panel](screens-look.md#another-panel-size):

```python
hmi = pump_screens(PANEL_4IN)
hmi.save_preview("preview/4 inch")
```

![The same screen on a 4 inch panel, with smaller buttons and texts](images/pumps-4-inch.svg)

If the screens differ, write the loop yourself. `back=` and `next=` of `Screen` add the same buttons:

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

- `to=`, `back=` and `next=` accept the title or the number of a screen. A title works only inside one `Panel` block.
- **Do not change the number of a screen later.** C-more and your PLC know the screen by it.
- A button can only open a screen that is in the same file. To reach the new screens from an old one, [add a button in C-more](screens-import.md#try-the-new-screens-first).

[Screen examples](examples.md) has functions for pumps, tanks, valves and more.

## A password for a screen

`password=` names the group of people that can open the screen:

```python
with Panel(PANEL_7IN, tags=tags) as hmi:
    with Screen(1, "Menu"):
        screen_button("Settings", to="Settings")
    with Screen(2, "Settings", back="Menu", password="Managers"):
        numeric_entry("Setpoint, mm", tag="Setpoint", limits=(0, 2000))
```

For several groups, pass a list, as in `password=["Managers", "Engineers"]`. The groups are Managers, Engineers, Supervisors, Maintenance, Shift 1 Operators, Shift 2 Operators, Shift 3 Operators and General. If a group has another name in your project, still write the name from this list. The order in C-more is the same.

**Set the passwords in C-more**, under Setup > Configure Password. pycmore never writes one. In a new project of C-more 9.03, all groups have the same password.

These open without a password:

- **The start screen**, when the panel starts, also if it has `password=`.
- **A `Popup`.** Pass `password=` to each `Screen` that opens the window, and do not open it from the start screen.
- **A single button.** `password=` is only for a whole screen.

This was tried in C-more's simulators for CM5, EA9 and C-more Micro, not on a panel.

## Warnings and errors

**A warning** does not stop pycmore. Five lamps are too wide for a 4 inch panel:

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

Each line has the place in your code and a word for the kind. What helps is below, once for each kind. `index.html` has the whole text of each warning, except those from `write_ea9` and `write_micro`.

| Kind | What it says |
|---|---|
| `access` | An old screen or object has a password, an interlock or a press delay, and the new one does not. |
| `tags` | Two objects write the same tag, or two tags have the same address. Often one is a copy whose tag nobody changed. |
| `numbers`, `check` | The operator and the PLC may read a number differently, such as 50.5 and 505. |
| `stop`, `window`, `press` | An operator may not reach a Stop, a window may not open or close, or a press does something that the operator does not see. |
| `overlap` | Objects lie on each other. |
| `digits`, `text`, `layout` | A number, a text or an object does not fit. |
| `small` | An object is small for a finger. |
| `drawing`, `look`, `unused` | A drawing is hard to see, an object gets another look, or an argument has no effect. |
| `file` | pycmore leaves something out of the file. |

**Correct each `access` and `stop` warning before you use the screen.** Others can be right as they are, such as two objects that set one tag on purpose.

In the preview, a red dashed outline is a text that C-more does not show in full.

**An error** stops the script, and pycmore writes no file. It lists the problems of all screens:

```python
with Panel(PANEL_4IN, tags=pump_tags) as hmi:
    with Screen(1, "Pumps"):
        lamp("Pump 1", tag="Pupm1_Run")
```

```text
LayoutError: Screen 1 "Pumps": lamp "Pump 1" (Pupm1_Run) at pumps.py:3: tag is 'Pupm1_Run'. There is no tag with that name in tags. Did you mean 'Pump1_Run'?
```

## What pycmore does not do

- It does not change a screen that you drew in C-more. An import only adds screens.
- It does not import the screens and does not transfer a project. You do both [in C-more](screens-import.md).
- It writes no messages and no alarms into the `.eap9` file. `text_lookup` and `alarm_list` show those of your project.

**Test each screen on the panel before you use it.**

**Do not rely on a panel for the safety of people.** A button on a screen is not an emergency stop. Wire the emergency stop as your safety standard requires.

## Next steps

- [Objects and roles](screens-objects.md): a picture and the code of each object
- [Screen examples](examples.md): pumps, tanks and setpoints to copy
- [Tags and PLCs](screens-tags.md): the tags of a CLICK, a Productivity, a Do-more or another PLC
- [Sizes, fonts and colors](screens-look.md): themes, and the constant of your panel
- [Into your project](screens-import.md): every step up to the running panel
- [Translations](translations.md): the texts in other languages
- [C-more Micro](screens-micro.md): what differs on an EA3-T4CL and an EA3-T6CL
- [Start from an old project](screens-old-project.md): a script from the screens that you have
