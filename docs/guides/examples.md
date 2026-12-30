# Screen examples

Copy an example, and change its function until it fits your machine. pycmore has no `pump()` or `tank()`, because every plant has its own.

[Objects and roles](screens-objects.md) explains the functions that the examples call, and [Screens from Python](screens.md) how to place the objects. Each example runs on its own and saves a preview.

To put the screens into your project, import `write_ea9` from `pycmore.screens` and add `write_ea9("new.eap9", hmi, workspace="plant")` at the end. `plant` is the folder that `pycmore pull plant` makes from the project that is open in C-more. **Do not leave out `workspace=`.** Without it, a button can end up on the wrong PLC. [Into your project](screens-import.md) has all the steps.

The names and addresses are made up, so replace them with those of your machine. The examples are for a CM5 panel with 7 inch in landscape. If something does not fit on another CM5 panel, you get a warning or an error. [C-more Micro](screens-micro.md) lists what those panels can show.

## In the PLC, for every example

- A button such as Start turns its bit on while the operator presses it. If the panel loses its connection during the press, the PLC does not see that the operator let go, and the bit stays on.
- So let Start, Open, Close and the buttons to turn on an output by hand act only on the rising edge of their bit. Otherwise a bit that stays on starts the pump again after a Stop or a fault.
- **A Stop on a screen is not an emergency stop.** It does nothing while the panel is off or has no connection to the PLC. Wire the emergency stop as your safety standard requires.

## Inputs and outputs

This script makes a lamp for each X and Y address that has a nickname in CLICK. An output also gets a button if there is a second nickname for it, such as `Fan_Hand` for `Fan`:

```python
import pyclickplc

from pycmore import Device
from pycmore.screens import PANEL_7IN, Panel, button, grid, lamp, pages

records = pyclickplc.read_csv("nicknames.csv").values()
tags = Device("click").read_nicknames(r for r in records if r.memory_type in ("X", "Y", "C"))
names = [tag.tag_name for tag in tags]
inputs = [tag.tag_name for tag in tags if tag.address.startswith("X")]
outputs = [tag.tag_name for tag in tags if tag.address.startswith("Y")]
by_hand = [name for name in outputs if f"{name}_Hand" in names]


def point(name):
    lamp(name.replace("_", " "), tag=name)


def hand_button(name):
    button(name.replace("_", " "), tag=f"{name}_Hand", lamp=name)


with Panel(PANEL_7IN, tags=tags) as hmi:
    for part in pages("Inputs", inputs, per_screen=12, start=10, next="Outputs"):
        with grid(4, 3):
            for name in part:
                point(name)
    for part in pages("Outputs", outputs, per_screen=12, start=20, back="Inputs", next="By hand"):
        with grid(4, 3):
            for name in part:
                point(name)
    for part in pages("By hand", by_hand, per_screen=12, start=30, back="Outputs"):
        with grid(4, 3):
            for name in part:
                hand_button(name)

hmi.save_preview("preview")
```

![Twelve lamps in three rows, with the names of the inputs above them](images/inputs.svg)

![Eight buttons with the names of the outputs](images/by-hand.svg)

A hand button writes its own bit on a C address, and not the output. It is green while the output is on.

**In the PLC:** turn the output on at the rising edge of `Fan_Hand`, and only in hand mode, with your interlocks in the same rung. Turn it off when the bit goes off, and at the latest after a time limit, because the bit can stay on after a lost connection.

**To change it:** set `per_screen` to the number of cells of your `grid`. If you have no inputs, no outputs or no hand buttons, remove that loop and the `back=` or `next=` that names it. The import adds every tag of `tags` to your project, so filter the records further if you do not want all C addresses.

## Pumps

Two pumps beside each other, on a 7 inch and on a 4 inch panel:

```python
from pycmore import Device
from pycmore.screens import PANEL_4IN, PANEL_7IN, Panel, Screen, button, group, lamp
from pycmore.screens import numeric_display, row

tags = []
plc = Device("click")
for n in (1, 2):
    tags += [
        plc.tag(f"Pump{n}_Run", f"Y{n}"),
        plc.tag(f"Pump{n}_Start", f"C{n}"),
        plc.tag(f"Pump{n}_Stop", f"C{100 + n}"),
        plc.tag(f"Pump{n}_Fault", f"C{200 + n}"),
        plc.tag(f"Pump{n}_Speed", f"DS{n}"),
    ]


def pump(name, title):
    with group(title, grow=1):
        with row():
            button("Start", tag=f"{name}_Start", lamp=f"{name}_Run", on="Running", grow=1)
            button("Stop", tag=f"{name}_Stop", role="stop", grow=1)
        with row():
            lamp("Fault", tag=f"{name}_Fault", role="danger", on="FAULT", off="OK", grow=1)
            numeric_display("Speed, rpm", tag=f"{name}_Speed", grow=1)


def pump_screens(size):
    with Panel(size, tags=tags) as hmi:
        with Screen(1, "Pumps"):
            with row(grow=1):
                pump("Pump1", "Well pump")
                pump("Pump2", "Booster pump")
    return hmi


hmi = pump_screens(PANEL_7IN)
hmi.save_preview("preview/7 inch")
pump_screens(PANEL_4IN).save_preview("preview/4 inch")
```

![Two pumps, each with Start, Stop, a fault lamp and a speed](images/pump-tiles.svg)

![The same two pumps on a 4 inch panel, with smaller buttons](images/pump-tiles-4-inch.svg)

Only the size changes for the 4 inch panel. `grow=1` divides the space, so the tiles shrink with the screen.

**In the PLC:** the rising edge of Start turns the output on, and the rung keeps it on (a seal-in). Stop and the fault turn it off, also while Start is pressed.

**To change it:** add what your pumps have, such as a `numeric_entry` for the speed. For more pumps, use `pages`, as for the inputs.

## Tanks

A level bar with a lamp for the high level at its top and one for the low level at its bottom:

```python
from pycmore import Device
from pycmore.screens import PANEL_7IN, Panel, Screen, bar, column, group, lamp, row, spacer

tags = []
plc = Device("click")
for n in (1, 2):
    tags += [
        plc.tag(f"Tank{n}_Level", f"DS{100 + n}"),
        plc.tag(f"Tank{n}_High", f"C{300 + n}"),
        plc.tag(f"Tank{n}_Low", f"C{400 + n}"),
    ]


def tank(name, title):
    with group(title, grow=1):
        with row(grow=1):
            bar("Level, %", tag=f"{name}_Level", limits=(0, 100), look="up", grow=1)
            with column():
                lamp("High level", tag=f"{name}_High", role="danger", on="HIGH", off="OK")
                spacer()
                lamp("Low level", tag=f"{name}_Low", role="warning", on="LOW", off="OK")


with Panel(PANEL_7IN, tags=tags) as hmi:
    with Screen(1, "Tanks"):
        with row(grow=1):
            tank("Tank1", "Raw water")
            tank("Tank2", "Clean water")

hmi.save_preview("preview")
```

![Two tanks, each with an upright bar and two lamps](images/tanks.svg)

**In the PLC:** use two limits for each bit. For example, turn the high bit on at 90 % and off at 85 %. Then waves in the tank do not make the lamp blink.

**To change it:** set `limits=` to the range of your level, such as `(0, 2500)` for millimeters. For a list of past alarms, use `alarm_list(history=True)`, and add an event for each bit to your project.

## Valves

A valve with an output for each direction and two limit switches:

```python
from pycmore import Device
from pycmore.screens import PANEL_7IN, Panel, Screen, button, group, row, valve

valves = ["Inlet", "Outlet", "Drain"]
tags = []
plc = Device("click")
for n, name in enumerate(valves, start=1):
    tags += [
        plc.tag(f"{name}_Opened", f"X{n}"),
        plc.tag(f"{name}_Closed", f"X{100 + n}"),
        plc.tag(f"{name}_Open_Cmd", f"C{500 + n}"),
        plc.tag(f"{name}_Close_Cmd", f"C{600 + n}"),
    ]


def valve_tile(name):
    with group(name, grow=1):
        valve("State", opened=f"{name}_Opened", closed=f"{name}_Closed", horizontal="stretch")
        button("Open", tag=f"{name}_Open_Cmd", grow=1)
        button("Close", tag=f"{name}_Close_Cmd", grow=1)


with Panel(PANEL_7IN, tags=tags) as hmi:
    with Screen(1, "Valves"):
        with row(grow=1):
            for name in valves:
                valve_tile(name)

hmi.save_preview("preview")
```

![Three valves, each with its state, Open and Close](images/valves.svg)

**In the PLC:** a press turns the output for its direction on, and the other output off. Turn the output off when the limit switch of that direction is on, or after a time limit. After the time limit, also turn on a fault.

The valve says MOVING while both switches are off. It also says MOVING while both are on, which is a fault of a switch. [`valve`](screens-objects.md#valve) shows how to tell the two apart.

**To change it:** for a valve with one limit switch, replace `valve` with a `lamp`.

## Setpoints

A table with the actual value and the setpoint of each control loop:

```python
from pycmore import Device
from pycmore.screens import PANEL_7IN, Panel, Screen, grid, numeric_display, numeric_entry, row
from pycmore.screens import text

loops = {  # the unit, and the lowest and highest setpoint
    "Boiler": ("°C", (20, 95)),
    "Supply": ("°C", (20, 70)),
    "Flow": ("l/min", (0, 250)),
    "Pressure": ("bar", (0, 6)),
}
tags = []
plc = Device("click")
for n, name in enumerate(loops, start=1):
    tags += [plc.tag(f"{name}_PV", f"DS{200 + n}"), plc.tag(f"{name}_SP", f"DS{300 + n}")]


def loop(name, unit, limits):
    text(f"{name}, {unit}")
    numeric_display("", tag=f"{name}_PV", decimals=1, horizontal="stretch")
    numeric_entry("", tag=f"{name}_SP", limits=limits, decimals=1, horizontal="stretch")


with Panel(PANEL_7IN, tags=tags) as hmi:
    with Screen(1, "Setpoints"):
        with row():
            for heading in ("Loop", "Actual", "Setpoint"):
                text(heading)
        with grid(3):
            for name, (unit, limits) in loops.items():
                loop(name, unit, limits)

actual = {"Boiler_PV": 683, "Supply_PV": 551, "Flow_PV": 1204, "Pressure_PV": 32}  # 683 is 68.3
setpoints = {"Boiler_SP": 700, "Supply_SP": 550, "Flow_SP": 1200, "Pressure_SP": 35}
hmi.save_preview("preview", values=actual | setpoints)
```

![A table with the headings Loop, Actual and Setpoint. The boiler has 68.3 °C, and its setpoint is 70.0](images/setpoints.svg)

**In the PLC:** a DS address holds whole numbers, so 50.5 °C is 505 there. Scale both values that way. The limits are only in the panel, so check the setpoint in the PLC too if something else can write it. If a number is wrong on the panel, read [My number is wrong on the panel](screens-objects.md#my-number-is-wrong-on-the-panel).

**To change it:** pass another `decimals=` to both numbers. Both need the same one. In a DF address, 50.5 is 50.5.

### Setpoints on a small panel

A C-more Micro has no room for a row of headings, so each number has a label here. Three rows fit on an EA3-T4CL, and two on an EA3-T6CL. `pages` puts the others on a second screen:

```python
from pycmore import Device
from pycmore.screens import PANEL_EA3_4IN, PANEL_EA3_6IN, Panel, grid, numeric_display
from pycmore.screens import numeric_entry, pages, text

zones = {  # the unit, and the lowest and highest setpoint
    "Oven": ("°C", (20, 250)),
    "Dryer": ("°C", (20, 90)),
    "Cooler": ("°C", (2, 30)),
    "Belt": ("Hz", (0, 60)),
}
tags = []
plc = Device("click")
for n, name in enumerate(zones, start=1):
    tags += [plc.tag(f"{name}_PV", f"DS{500 + n}"), plc.tag(f"{name}_SP", f"DS{600 + n}")]


def zone(name, unit, limits):
    text(f"{name}, {unit}")
    numeric_display("Actual", tag=f"{name}_PV", decimals=1, grow=1)
    numeric_entry("Setpoint", tag=f"{name}_SP", limits=limits, decimals=1, grow=1)


def setpoint_screens(size, rows):
    with Panel(size, tags=tags) as hmi:
        for part in pages("Setpoints", zones, per_screen=rows, start=1):
            with grid(3, rows):
                for name in part:
                    zone(name, *zones[name])
    return hmi


setpoint_screens(PANEL_EA3_4IN, rows=3).save_preview("preview/EA3-T4CL")
setpoint_screens(PANEL_EA3_6IN, rows=2).save_preview("preview/EA3-T6CL")
```

To get the file for C-more Micro, pass what `setpoint_screens` returns to [`write_micro`](screens-micro.md).

## Hand, Off, Auto and the step of a sequence

A selector for each motor, and the step of the machine as a text:

```python
from pycmore import Device
from pycmore.screens import PANEL_7IN, Panel, Screen, button, lamp, row, selector, text_display

steps = {0: "Ready", 1: "Filling", 2: "Mixing", 3: "Draining", 9: "Stopped by a fault"}
motors = ["Pump", "Mixer"]
plc = Device("click")
tags = [plc.tag("Step", "DS401")]
for n, name in enumerate(motors, start=1):
    tags += [
        plc.tag(f"{name}_Run", f"Y{100 + n}"),
        plc.tag(f"{name}_Hand", f"C{700 + n}"),
        plc.tag(f"{name}_Auto", f"C{800 + n}"),
        plc.tag(f"{name}_Stop", f"C{900 + n}"),
    ]


def motor(name):
    with row():
        selector(name, tags={f"{name}_Hand": "Hand", f"{name}_Auto": "Auto"}, off="Off")
        lamp(name, tag=f"{name}_Run", on="RUNNING", off="STOPPED")
        button("Stop", tag=f"{name}_Stop", role="stop")


with Panel(PANEL_7IN, tags=tags) as hmi:
    with Screen(1, "Batch"):
        text_display("Step", tag="Step", states=steps, roles={9: "danger"}, horizontal="stretch")
        for name in motors:
            motor(name)

hmi.save_preview("preview")
```

![The step at the top, and a selector, a lamp and a Stop for each of two motors](images/batch.svg)

**In the PLC:** Hand starts the motor at once. Let it count only while Auto is off. Turn both bits off on Stop, on a fault and at the start of the PLC. Otherwise the motor can start again by itself.

**To change it:** write your own steps into `steps`, with a text for each number that the PLC can write. For a number without a text, the panel shows an empty gray field.

## Menu and settings

A button for each screen, and a screen with the settings of the panel:

```python
from pycmore import Device
from pycmore.screens import PANEL_7IN, Panel, Screen, brightness, clock, grid, lamp
from pycmore.screens import language_button, row, screen_button, system_button, volume

plc = Device("click")
tags = [plc.tag("Any_Pump_Run", "Y201"), plc.tag("Tank_Full", "X201")]


def menu(*titles):
    with Screen(1, "Menu"):
        with grid(2, grow=1):
            for title in titles:
                screen_button(title, to=title, grow=1)


def settings():
    with Screen(90, "Settings", back="Menu"):
        with row():
            brightness("Brightness")
            volume("Volume")
            system_button("Screen off", action="screen_off")
        with row():
            clock("Time")
            system_button("Hour +", action="hour_up")
            system_button("Hour -", action="hour_down")
        with row():
            language_button("English", language=1)
            language_button("Deutsch", language=2)


with Panel(PANEL_7IN, tags=tags) as hmi:
    menu("Pumps", "Tanks", "Settings")
    with Screen(10, "Pumps", back="Menu"):
        lamp("Pump", tag="Any_Pump_Run")
    with Screen(20, "Tanks", back="Menu"):
        lamp("Tank", tag="Tank_Full", on="FULL", off="NOT FULL")
    settings()

hmi.save_preview("preview")
```

![A menu with the buttons Pumps, Tanks and Settings](images/menu.svg)

![Brightness, volume, the clock, and a button for each language](images/settings.svg)

**To change it:** replace the lamps with your own functions, such as `pump` and `tank` above, and add their tags. A button of the menu finds its screen by the title.

The language buttons change only texts that have a translation, and pycmore writes the same text for every language. So [translate the texts](screens-import.md#translations) after the import, or remove the row.
