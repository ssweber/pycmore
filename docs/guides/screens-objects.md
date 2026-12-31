# Objects and roles

Find the object that you need by its picture. The code above each picture made it. The small examples leave out the `Panel` and the `Screen`, and the pictures show sample values.

| For | Functions |
|---|---|
| Buttons | [`button`](#button) a bit, [`switch`](#switch) on and off, [`selector`](#selector) one of several, [`picture_button`](#picture_button) with a picture, [`screen_button`](#screen_button) another screen, [`screen_list`](#screen_list) all screens |
| Lamps and texts | [`lamp`](#lamp) a bit as a color, [`text_display`](#text_display) a text for a number, [`text_entry`](#text_entry) typing, [`text_lookup`](#text_lookup) messages, [`text`](#text) fixed texts, [`picture`](#picture) files, [`box`, `circle`, `line`](#box-circle-and-line) shapes |
| Numbers | [`numeric_display`](#numeric_display) show, [`numeric_entry`](#numeric_entry) enter, [`up_down`](#up_down) in steps, [`slider`](#slider) drag, [`thumbwheel`](#thumbwheel) digit by digit, [`gauge`](#gauge) needle, [`bar`](#bar) level, [`trend`](#trend) history |
| Alarms and recipes | [`alarm_list`](#alarm_list) alarms, [`recipe_button`](#recipe_button) several tags, [`recipe_table_button`](#recipe_table_button) a table |
| Machine and panel | [`valve`](#valve) limit switches, [`clock`](#clock) time, [`brightness`](#brightness), [`volume`](#volume), [`language_button`](#language_button), [`system_button`](#system_button) screen off, [`qr`](#qr) QR code |
| Several in one place | [`visible=`](#visible) only sometimes, [`stack`](#stack) on top of each other, [`Popup`](#popup) a window |

A whole script looks like this:

```python
from pycmore import Device
from pycmore.screens import PANEL_7IN, Panel, Screen, alarm_list, button, gauge, lamp, row
from pycmore.screens import selector, switch, text, when

plc = Device("click")
tags = [
    plc.tag("Auto", "C1"),
    plc.tag("Reverse", "C2"),
    plc.tag("Fault", "C3"),
    plc.tag("Speed", "DS1"),
    plc.tag("Mode", "DS2"),
]

with Panel(PANEL_7IN, tags=tags) as hmi:
    with Screen(1, "Mixer", next="Alarms"):
        with row():
            switch("Automatic", tag="Auto")
            button("Forward", on="Reverse", tag="Reverse", action="toggle")
            lamp("Fault", tag="Fault", role="danger", on="FAULT", off="OK")
            text("Too fast", width=160, visible=when("Speed", ">", 1500))
        with row(grow=1):
            gauge("Speed, rpm", tag="Speed", limits=(0, 1800), grow=1)
            selector("Mode", tag="Mode", states={1: "Off", 2: "Slow", 4: "Fast"}, grow=1)
    with Screen(2, "Alarms", back="Mixer"):
        alarm_list(grow=1)

hmi.save_preview("preview")
```

![A switch, a button, a lamp, a text, a gauge and a selector with three buttons](images/objects.svg)

[Rows, columns, grids and groups](screens.md#rows-columns-grids-and-groups) shows how to place objects. The [API reference](../reference/api/screens.md) has all arguments. The [cheat sheet](cheatsheet.md#the-objects) says which objects a C-more Micro has.

## Buttons

### `button`

Start, stop or set a bit.

```python
with row():
    # P1_Run is another bit, and lights the button.
    button("Start", tag="P1_Start", role="start", lamp="P1_Run", on="Runs")
    button("Stop", tag="P1_Stop", role="stop")
    button("Reset", tag="P1_Reset", press_delay=2)  # after 2 seconds
    # Changes at each press.
    button("Forward", on="Reverse", tag="P1_Reverse", action="toggle")
```

![Four buttons: Runs in green, Stop in red, and Reset and Forward in gray](images/object-button.svg)

Without `action=`, the bit is on only during the press. `action="set_on"` turns it on and leaves it on, and `"set_off"` turns it off. `lamp=` is for a command that the PLC can refuse. The operator then sees that the pump runs, and not only that somebody pressed the button.

**Pass `role="stop"` to every button that stops something**, also to a `switch`, a `picture_button` or a `recipe_button`. Only then does pycmore warn you if something can cover it.

**Do not write to an output that the PLC program writes too.** If the PLC program writes it too, the press has no effect or only a short one. So on a page that turns on outputs by hand, give each button a bit of its own, such as C1. [Inputs and outputs](examples.md#inputs-and-outputs) shows such a page.

### `switch`

Turn a bit on and off.

```python
with row():
    switch("Light", tag="Light")
    switch("Fan", tag="Fan", look="lever_up")
```

![A rotary switch that is on, and a lever switch that is off](images/object-switch.svg)

### `selector`

Choose one of several.

```python
with row():
    # Two bits. Off turns both off.
    selector("Pump 1", tags={"P1_Hand": "Hand", "P1_Auto": "Auto"}, off="Off")
    # One number. Each button has one bit, so write 1, 2, 4, 8 and so on.
    selector("Mode", tag="Mode", states={1: "Hand", 2: "Off", 4: "Auto"})
```

![Two rows of three buttons. Auto is lit in both](images/object-selector.svg)

**Off is not a Stop.** Add a `button` with `role="stop"`. With `tags=`, both bits can be on at the same time, so write the PLC program in a way that only one of them counts.

### `picture_button`

A button with a picture from a PNG or BMP file.

```python
picture_button("pump.png", tag="P1_Jog")
# A picture for each state of another bit.
picture_button(tag="P1_Start", lamp="P1_Run", on="run.png", off="stop.png")
```

### `screen_button`

Go to another screen, by its title or its number.

```python
with row():
    screen_button("Pumps", to="Pumps")
    screen_button("Tanks", to="Tanks")
```

![Two buttons. Pumps is dark, because that screen is open](images/object-screen-button.svg)

### `screen_list`

A button for each screen. The panel shows the title of the screen on it, and the preview its number.

```python
screen_list(to=["Pumps", "Tanks"])
```

![A row with the buttons Screen 1 and Screen 2](images/object-screen-list.svg)

## Lamps and texts

### `lamp`

Show a bit as a color. A lamp is gray while its bit is off.

```python
with row():
    lamp("Pump 1", tag="P1_Run", on="RUN", off="STOP")
    lamp("Fan", tag="Fan", on="RUN", off="STOP")
    lamp("Fault", tag="P1_Fault", role="danger", on="FAULT", off="OK")
```

![RUN in green, STOP in gray and FAULT in red](images/object-lamp.svg)

Some inputs are on while everything is good, such as the contact of an emergency stop. Make that lamp red while the bit is off:

```python
bad = PLANT_LIGHT.danger
red_when_off = {"off.text_color": bad.text, "off.back_color": bad.back}
lamp(
    "Emergency stop", tag="EStop_OK", on="OK", off="PRESSED", settings=red_when_off
)
```

![A red lamp that says PRESSED](images/object-emergency-stop.svg)

### `text_display`

Show a text for a number, a text for a bit, or the text in a tag.

```python
STEPS = {0: "Ready", 1: "Filling", 2: "Heating", 9: "Too hot"}
COLORS = {2: "warning", 9: "danger"}

with row():
    text_display("Step", tag="Step", states=STEPS, roles=COLORS)
    text_display("Guard", tag="Guard_Open", on="Guard open", off="Guard closed")
text_display("Recipe", tag="Recipe_Name")
```

![Heating in yellow, Guard open and Cola](images/object-text-display.svg)

**Give each number that the PLC can write a text, also 0.** For any other number, the object is empty and gray.

### `text_entry`

Let the operator type a text.

```python
text_entry("Batch", tag="Batch_Name")
```

![A field with the text B-1024](images/object-text-entry.svg)

### `text_lookup`

Show the message of your project that has the number in the tag.

```python
text_lookup("Step", tag="Step")
```

### `text`

A text that does not change.

```python
with row():
    text("Hall 3")
    text("Call service", role="danger")
```

![Hall 3 on the page, and Call service on red](images/object-text.svg)

### `picture`

A PNG or BMP file, or a picture for each state.

```python
picture("logo.png")
picture(tag="P1_Run", on="run.png", off="stop.png")
picture(tag="Step", states={0: "stop.png", 1: "run.png"})
```

### `box`, `circle` and `line`

Shapes. With a `tag=`, a box or a circle has the color of its role while the bit is on.

```python
with row():
    box(width=120, height=80)
    box(tag="P1_Run", look="triangle", width=80, height=80)
    circle(tag="P1_Fault", role="danger", width=80, height=80)
line()
```

![A gray box, a green triangle, a red circle and a line](images/object-shapes.svg)

A [`group`](screens.md#rows-columns-grids-and-groups) puts a box with a label behind other objects.

## Numbers

### `numeric_display`

Show a number.

```python
with row():
    numeric_display("Speed", tag="Speed", suffix=" rpm")
    numeric_display("Level, %", tag="Level", decimals=1)  # the PLC has 505
    # The PLC never sends more than 999.
    numeric_display("Parts", tag="Parts", digits=3, limits=(0, 999))
```

![The numbers 850 rpm, 50.5 and 128](images/object-numeric-display.svg)

A number has room for the longest value of its tag. If you pass fewer `digits=`, pycmore warns you. If the PLC never sends a longer number, say so with `limits=`, and the warning ends. Nothing checks that.

### `numeric_entry`

Let the operator enter a number. A press opens a keypad.

```python
with row():
    numeric_entry("Speed, rpm", tag="Speed", limits=(0, 1800))
    # The operator can enter 0.0 to 100.0.
    numeric_entry("Level, %", tag="Level", limits=(0, 100), decimals=1)
```

![Two fields with 850 and 50.5](images/object-numeric-entry.svg)

`limits=` is only what the operator can enter. If something else can write the tag, check the number in the PLC too.

### `up_down`

Change a number in steps. It does not show the number, so put a `numeric_display` beside it.

```python
with row():
    up_down("Speed", tag="Speed", step=10, limits=(0, 1800))
    numeric_display("Speed, rpm", tag="Speed")
```

![Two buttons with arrows, and the number 850](images/object-up-down.svg)

### `slider`

Drag a rough value. The handle is small, so do not use it for gloves or an exact number.

```python
slider("Fan, %", tag="Fan_Speed", limits=(0, 100))
```

![A slider at 60](images/object-slider.svg)

### `thumbwheel`

Change a number digit by digit. The tag must be an Unsigned_int_16 or a BCD_int_16.

```python
thumbwheel("Count", tag="Count")
```

![A thumbwheel with five digits](images/object-thumbwheel.svg)

### `gauge`

Show a number with a needle, and color parts of its scale.

```python
zones = {"warning": (150, 180), "danger": (180, 200)}
gauge("Pressure", tag="Pressure", limits=(0, 200), zones=zones)
```

![A gauge at 165, in the yellow zone](images/object-gauge.svg)

### `bar`

Show a level. A bar has only one color.

```python
with row():
    bar("Level, %", tag="Level", limits=(0, 100), decimals=1, look="up")
    bar("Speed, rpm", tag="Speed", limits=(0, 1800))
```

![An upright bar at 50.5, and a bar to the right at 850](images/object-bar.svg)

### Numbers and decimals

A DS register of a CLICK holds a whole number. `decimals=1` only puts a point into it:

| In the PLC | Without `decimals=` | With `decimals=1` |
|---|---|---|
| 0 | 0 | 0.0 |
| 505 | 505 | 50.5 |
| 1000 | 1000 | 100.0 |

In your code, some arguments are what the operator reads, and others are the number in the PLC:

| Where | For 50.5, write |
|---|---|
| `limits=` of a `numeric_display`, `numeric_entry`, `gauge`, `bar` or `slider`, and `zones=` | `50.5` |
| `when`, a recipe, a `trend`, an `up_down`, a `MicroAlarm`, and `values=` of `save_preview` | `505` or `Decimal("50.5")` |

`Decimal` is from Python's `decimal` module. Write the quotes, and as many digits after the point as the operator reads: `Decimal("50.0")`, not `Decimal("50")`.

- **Pass the same `decimals=` to every object of a tag.**
- **In a new project, use a floating point tag** for a number with a point, such as a DF register. The tag then holds 50.5, and you write 50.5 in your code. Still pass `decimals=1`, or the panel shows 51. `when` cannot compare such a tag, so let the PLC do that.

### Numbers without an exponent

C-more shows a floating point number near 0 with an exponent, such as `2.0e-02` for 0.02 with `decimals=1`. With `exponents=False`, it shows `0.0`, and each number needs less width:

```python
from pycmore import Device
from pycmore.screens import PANEL_4IN, Panel, Screen, numeric_display

tags = [Device("click").tag("Temp", "DF1")]

with Panel(PANEL_4IN, tags=tags, exponents=False) as hmi:
    with Screen(1, "Oven"):
        numeric_display("Temperature", tag="Temp", decimals=1)
```

**Set this in your project too**, because an import does not bring it. Open Home > Panel Manager in C-more 9.03, or Setup > Panel Manager in the EA9 editor, and check Disable Exponent Notation. `write_ea9` prints a line about it.

A number with too many digits then shows as `####` on a CM5. **An EA9 panel leaves out the first digits**, so 12345 can show as 2345. A C-more Micro never shows an exponent.

### My number is wrong on the panel

- **It shows 505 or 5.05 instead of 50.5.** `decimals=` is missing or different. Pass `decimals=1` to each object of the tag.
- **It shows 51 instead of 50.5.** The tag is a floating point tag, and `decimals=` is missing.
- **A recipe, a trend or `visible=` is wrong by a factor of 10.** It uses the number in the PLC. Write 505 or `Decimal("50.5")`.
- **It shows `####` or `1e+04`.** The number is longer than `digits=`. Pass more digits, or leave `digits=` out.
- **It shows `2.0e-02` instead of 0.0.** Pass [`exponents=False`](#numbers-without-an-exponent) to `Panel`.
- **An EA9 panel shows 2345 instead of 12345.** The number is longer than `digits=` there too.
- **It is the value of something else.** Look at the PLC and the address of the tag in the Tag Name Database. If there is a second tag such as `Speed(1)`, read [Before you transfer](screens-import.md#before-you-transfer).
- **It never changes.** Look in the Tag Name Database whether the tag is an internal one. An import without the tick at Tag Name Database makes such tags. Start again with a copy from before the import, and tick it.
- **It shows 12345 in the preview.** The preview has no PLC. Pass the values, as in `save_preview("preview", values={"Speed": 850})`.

### `trend`

Draw the last minutes of a number.

```python
from pycmore.screens import PANEL_4IN, PANEL_7IN, Panel, Screen, row, trend, write_ea9
from pycmore.tags import Tag, TagDataType

names = {"Boiler_PV": "Boiler", "Supply_PV": "Supply", "Return_PV": "Return"}
tags = [Tag(name, TagDataType.SIGNED_INT_16) for name in ("Level", *names)]

with Panel(PANEL_7IN, tags=tags) as hmi:
    with Screen(1, "History"), row(grow=1):
        trend("Level", tag="Level", limits=(0, 100), grow=1)
        trend("Temperatures", tags=names, limits=(0, 120), minutes=60, grow=1)

hmi.save_preview("preview")
write_ea9("history.eap9", hmi)
```

![A graph with one line, and a graph with three lines and their names](images/trend.svg)

- **An operator can drag the lines to look at the past. The graph then stays there until somebody presses `>>|`.** So keep the scroll buttons.
- **On EA9, use the arrow buttons above the lines.** A finger does not drag the lines there. The double arrow to the right goes back to the newest numbers, also after Pause. When the memory of the graph is full, the past moves on with each new number.
- `minutes=` is 10 if you leave it out. A line leaves the graph while its number is outside `limits=`.
- The panel also records while it shows another screen. C-more's help says that it loses the numbers when its power goes off.
- With `settings={"record_tag": "Record"}`, the panel records **only** while that bit is on.

The recording was tried in C-more's simulator, not on a panel. On a C-more Micro, [a trend does much less](screens-micro.md#trends-on-a-c-more-micro).

If a graph is too small, C-more leaves out parts of it, and pycmore warns you. On a 4 inch panel, leave out the label and make the space around the graph smaller:

```python
with Panel(PANEL_4IN, tags=tags) as hmi:
    with Screen(1, "Temperatures", padding=(8, 6)):
        trend(tags=names, limits=(0, 120), minutes=60, grow=1)
```

## Alarms and recipes

### `alarm_list`

Show the active alarms of your project. `alarm_list(history=True)` shows the past ones.

```python
alarm_list()
```

![A list with example alarms, and buttons below it](images/object-alarm-list.svg)

**An alarm that ends leaves the active list, also if nobody has confirmed it.** To keep it in sight, add a list with `history=True`.

pycmore writes no alarms into the `.eap9` file. Make them in C-more, or [with `pycmore push`](command.md). A C-more Micro has [alarms of its own](screens-micro.md#alarms-on-a-c-more-micro).

### `recipe_button`

Write several tags at once.

```python
with row():
    recipe_button("Cola", values={"Speed": 100, "Heat": True})  # fixed values
    # The operator sets My_Speed. At the press, the button copies it to Speed.
    recipe_button("My drink", values_from={"Speed": "My_Speed"})
    numeric_entry("My speed", tag="My_Speed", limits=(0, 200))
```

![The buttons Cola and My drink, and a field with 120](images/object-recipe-button.svg)

The button copies any value, so set `limits=` on the entry.

### `recipe_table_button`

Open a table of recipes, from which the operator loads one.

```python
DRINKS = {
    "Cola": {"Speed": 100, "Heat": True, "Temp": 82.5},
    "Water": {"Speed": 140, "Heat": False, "Temp": 4.0},
}
recipe_table_button("Drinks", sheet="Drinks", recipes=DRINKS)
```

![A button with the text Drinks](images/object-recipe-table-button.svg)

The operator presses the number of a row, opens the menu with the three lines, and presses Write and then OK. The table is a recipe sheet of C-more, and `sheet=` is its name.

**Run `pycmore add-screens` before each import of a sheet.** For a CM5, it refuses in these two cases. In an import by hand, C-more 9.03 shows no message:

- **Old values.** If your project has a sheet with the same name, C-more keeps the old one.
- **A wrong tag.** If your project has another tag `Speed`, the sheet writes to that one.

With `edit=True`, anyone at the panel can change the table. [A password for the screen](screens.md#a-password-for-a-screen) limits that. The next transfer of the project overwrites the changes.

**Test each recipe with your PLC.** On a CM5-T4W, one recipe was loaded from a table. Everything else was tried only in C-more's simulators, without a PLC.

## Machine and panel

### `valve`

Show the two limit switches of a valve.

```python
with row():
    valve("V1", opened="V1_Open", closed="V1_Closed")
    valve("V2", opened="V2_Open", closed="V2_Closed")
    valve("V3", opened="V3_Open", closed="V3_Closed")
    # A valve with one limit switch is a lamp.
    lamp("V5", tag="V5_Open", on="OPEN", off="NOT OPEN")
```

![Valves that say OPEN in white, CLOSED in gray and MOVING in yellow, and a lamp that says OPEN](images/object-valve.svg)

**MOVING can also mean a fault of the switches.** C-more shows it if both are off, and also if both are on. To see the fault, put a second valve on top that shows only while `V4_Open` is on:

```python
v4 = {"opened": "V4_Open", "closed": "V4_Closed"}
fault = {
    "texts": ("OPEN", "CLOSED", "FAULT"),
    "back_colors": (15, 8, 17),  # white, gray, red
}

with stack():
    valve("V4", **v4, visible="V4_Open", settings=fault)
    valve("V4", **v4)
```

![A red valve that says FAULT](images/object-valve-fault.svg)

None of the colors says that a state is safe. This was tried in C-more's simulator, not on a panel.

### `clock`

The time and the date of the panel.

```python
with row():
    clock("Time")
    clock("Time", look="analog")
```

![A clock with digits and a round clock](images/object-clock.svg)

### `brightness`

The brightness of the screen.

```python
brightness("Brightness")
```

![A number between two arrows](images/object-brightness.svg)

### `volume`

The volume of the panel.

```python
volume("Volume")
```

![Ten bars above three buttons](images/object-volume.svg)

### `language_button`

Change the language of the panel. Only texts that [have a translation](files.md#translate-a-project) change.

```python
with row():
    language_button("English", language=1)
    language_button("Deutsch", language=2)
```

![The buttons English and Deutsch](images/object-language-button.svg)

### `system_button`

Turn the screen off, for example to clean it.

```python
system_button("Screen off", action="screen_off")
```

![A button with the text Screen off](images/object-system-button.svg)

### `qr`

A QR code. The preview shows no real code, so scan it on the panel.

```python
qr("https://example.com/manual", label="Manual")
```

![A square with three corners of a QR code and the text of the code](images/object-qr.svg)

## Several objects in one place

### `visible=`

Show an object only while a bit is on, or while a comparison is true. Every object accepts it.

```python
text("Call service", visible="P1_Fault")
text("Too fast", visible=when("Speed", ">", 1500))
```

For "and" and "or", let the PLC calculate a bit. C-more's help warns that `visible=` slows down a screen, so use it only where the operator needs it.

### `stack`

Put objects on top of each other. **The first one is on top**, so write the most important one first.

```python
from pycmore import Device
from pycmore.screens import PANEL_7IN, Panel, Screen, button, lamp, row, stack, text, when

plc = Device("click")
tags = [
    plc.tag("Pump1_Run", "Y1"),
    plc.tag("Pump1_Manual", "C1"),
    plc.tag("Pump1_Fault", "C2"),
    plc.tag("Pump1_Start", "C3"),
    plc.tag("Pump1_Stop", "C4"),
]

with Panel(PANEL_7IN, tags=tags) as hmi:
    with Screen(1, "Pump 1"):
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

`values=` shows a fault while the pump runs. Without it, the preview shows only the last object of each stack.

- **Here the operator has no Stop while `Pump1_Run` is off.** If you need one, place it beside the stack, without `visible=`.
- **Never cover a Stop.** pycmore warns if something can lie above a button with `role="stop"`. It does not warn about a Start with a `visible=` of its own, so hide the Start while the pump runs, as here.
- **Start the pump on the rising edge of the bit.** A bit that stays on then does not start it again.
- In C-more, the objects lie on each other. Select one by its [name](translations.md#names-in-c-more) in the list at the top of the Property List.

Two stacks were tried on a CM5-T4W, without a PLC. When the bit changed during a press, the press did not go on to the button that appeared there. Try yours before you use it.

### `Popup`

Open a window over a screen while a bit is on.

**While the window is open, no button of the screen below works, not even Stop.** So put a Stop into the window too, with `role="stop"`:

```python
from pycmore import Device, Tag, TagDataType
from pycmore.screens import PANEL_7IN, Panel, Popup, Screen, button, lamp, numeric_display
from pycmore.screens import numeric_entry, row, screen_button

plc = Device("click")
tags = [
    Tag("Show_Pump1", TagDataType.DISCRETE),  # an internal tag of the panel
    plc.tag("Pump1_Run", "Y1"),
    plc.tag("Pump1_Start", "C1"),
    plc.tag("Pump1_Stop", "C2"),
    plc.tag("Pump1_Speed", "DS1"),
    plc.tag("Pump1_Hours", "DS2"),
]

with Panel(PANEL_7IN, tags=tags) as hmi:
    with Screen(1, "Pumps"):
        with row():
            lamp("Pump 1", tag="Pump1_Run", on="RUN", off="STOP")
            button("Stop", tag="Pump1_Stop", role="stop")
            screen_button("Details", to="Pump 1")  # turns Show_Pump1 on
    with Popup(101, "Pump 1", tag="Show_Pump1"):  # Close turns it off
        with row():
            numeric_entry("Speed, rpm", tag="Pump1_Speed", limits=(0, 1800))
            numeric_display("Hours", tag="Pump1_Hours")
        with row():
            button("Start", tag="Pump1_Start", role="start")
            button("Stop", tag="Pump1_Stop", role="stop")

hmi.save_preview("preview")
```

![A window with the title Pump 1, a Close button, two numbers, Start and Stop, over a paler screen](images/popup.svg)

- To keep the screen beside the window working, pass `modal=False`, and place the window with `at=` where it covers no Stop.
- **Never put a question before a Stop.** For a question such as "Start pump 1?", `close="No"` changes the text of the Close button.
- If only the PLC turns the bit on, name the screens, as in `over=["Pumps", "Tanks"]`.
- **The window has no password.** Pass [`password=`](screens.md#a-password-for-a-screen) to each screen that opens it. The start screen has none either, so do not open the window from there.

These windows were tried in C-more's simulator, not on a panel.

## The roles

`role=` says what a color means. The colors should match the lights on the machine. If they do not, change them in [your theme](screens-look.md#your-own-look).

| Role | On a machine | A state of PackML | Color in the default theme |
|---|---|---|---|
| `success` | running, OK, guard closed | Execute | green |
| `info` | the operator has to do something | Held | blue |
| `warning` | close to a limit | Suspended | yellow |
| `danger` | fault | Aborted | red |
| `light` | on, and nothing to do | Stopped, Complete | white |
| `primary` | the main button of a screen, such as Reset | | dark blue |
| `secondary` | any other button | | gray |
| `start`, `stop` | the buttons that start and stop something | | green, red |

```python
from pycmore import Tag, TagDataType
from pycmore.screens import PANEL_4IN, Panel, Screen, lamp, row

bits = [Tag("On", TagDataType.DISCRETE), Tag("Off", TagDataType.DISCRETE)]

with Panel(PANEL_4IN, tags=bits) as hmi:
    with Screen(1, "Roles"), row():
        for role in ("success", "info", "warning", "danger", "light"):
            lamp(role, tag="On", role=role, width=68)
        lamp("off", tag="Off", width=68)

hmi.save_preview("preview", values={"On": 1})
```

![Five lamps that are on, in green, blue, yellow, red and white, and a gray lamp that is off](images/roles.svg)

Lamps, texts and shapes use the first five. A `button` accepts all nine and always has the color of its role, except with `lamp=`.

## Other settings

`font=` changes the font of an object with a text. `settings=` changes what has no argument of its own:

```python
text("Hall 3", height=40, font=Font("Verdana", 24))
switch("Light", tag="Light", settings={"sound": "beep"})
button("Reset", tag="P1_Reset", look="round")  # on a C-more Micro an ellipse
```

The [screen settings](../reference/api/screen-settings.md) list what each object has, its values and what C-more calls them. If you mistype one, the error suggests the right one. `font="grow"` makes a text [as large as it fits](screens-look.md#as-large-as-it-fits).

## Objects without a function

| Object in the EA9 editor | What you can do |
|---|---|
| Step Switch | Use a `button`, let the PLC count the steps, and show them with a `text_display`. |
| Triggered Text | Use `text_display` with `on=` and `off=`. |
| Bitmap Text | Use a `picture` from a PNG file. |
| Triangle | Use `box(look="triangle")`. |
| Frame | Use a `box`, or a `group` with a label. |
| Key Button | `numeric_entry` and `text_entry` open a keypad of C-more. |
| PID Faceplate Bar Meter, PID Faceplate Trend Graph | C-more 9.03 removes them in a conversion. Use a `bar` for each number, and a `trend`. |

pycmore cannot make the objects that only C-more 9.03 has, such as the Pipe and the Polyline. Add them in C-more after the import.

**Put what you add by hand on a screen of its own, if you can.** If you import your screens again, you delete the old ones, and what you added there is gone.
