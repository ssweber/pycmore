# C-more screens cheat sheet

Screens for a CM5, an EA9 panel or a C-more Micro in Python. More: [the guide](https://pyrung.com/pycmore/guides/screens/) and [examples to copy](https://pyrung.com/pycmore/guides/examples/). `python -m pydoc pycmore.screens.button` prints the help of `button`.

## A complete script

```python
from pycmore import Device, Tag
from pycmore.screens import PANEL_7IN, button, lamp, numeric_display, numeric_entry
from pycmore.screens import panel, row, screen, write_ea9

plc = Device("click")
tags = [
    plc.tag("Start", "C1"),  # a bit
    plc.tag("Stop", "C2"),
    plc.tag("Run", "Y1"),
    plc.tag("Speed", "DS1"),  # a whole number
    Tag("Batch", "Signed_int_16"),  # an internal tag of the panel
]

with panel(PANEL_7IN, tags=tags) as hmi:
    with screen(101, "Pump"):
        with row():
            lamp("Pump", tag="Run", on="RUN", off="STOPPED")
            numeric_display("Speed, rpm", tag="Speed")
            numeric_entry("Batch size", tag="Batch", limits=(0, 500))
        with row(grow=1):
            button("Start", tag="Start", role="start", grow=1)
            button("Stop", tag="Stop", role="stop", grow=1)

hmi.save_preview("preview", values={"Run": True, "Speed": 850})
write_ea9("pump.eap9", hmi, workspace="plant")
```

- `Device`, `Tag` and `read_tags_csv` are in `pycmore`. All other names of pycmore on this page are in `pycmore.screens`.
- Always pass `tags=`, so that pycmore finds a wrong name.
- `workspace=` is the folder of `pycmore pull plant`. The file then has the PLCs of your project. Without a project, leave it out.
- `preview/index.html` has all screens and warnings. A red dashed outline marks a text that does not fit. A `LayoutWarning` has a line for each place in your script and says what helps. pycmore still writes the file. A line with `tags` means that two things share a tag or an address. A `LayoutError` ends the script.
- `write_ea9` and `write_micro` need Windows. They replace a file without asking.

## Panels

| Writer | Constants |
|---|---|
| CM5: `write_ea9` | `PANEL_4IN` 480 x 272, `PANEL_7IN` 800 x 480, `PANEL_10IN` 1024 x 600, `PANEL_12IN` 1280 x 800, `PANEL_15IN` 1366 x 768, `PANEL_22IN` and `PANEL_RHMI` 1920 x 1080 |
| EA9: `write_ea9` | `PANEL_EA9_6IN` 320 x 240, `PANEL_EA9_7IN` 800 x 480, `PANEL_EA9_8IN`, `PANEL_EA9_10IN` and `PANEL_EA9_12IN` 800 x 600, `PANEL_EA9_10IN_WIDE` 1024 x 600, `PANEL_EA9_15IN` 1024 x 768, `PANEL_EA9_RHMI` 1280 x 720 |
| C-more Micro: `write_micro` | `PANEL_EA3_4IN` 480 x 272, `PANEL_EA3_6IN` 320 x 240 |

- Pass the panel of your project, because an import does not scale the screens. For portrait, write `PANEL_4IN.portrait`.
- Below the title bar, a 7 inch panel has room for 4 rows of 4 buttons, and a 4 inch panel for 3 rows of 4.
- An object to press should have at least 60 x 60 pixels, or 40 x 40 on a panel of 320 x 240.
- On a C-more Micro, a screen can have 64 objects plus 255 texts and shapes.

## PLCs and tags

```python
from pycmore import read_tags_csv

press = Device("click", "PRESS", ip="192.0.2.10")
oven = Device("do-more", "OVEN")
tags = [press.tag("Jog", "C1"), press.tag("Recipe", "TXT1", data_count=16)]
tags += [oven.tag("Temp", "R5"), oven.tag("Mix_Done", "T10.Done")]
tags += press.read_nicknames("nicknames.csv", prefix="P_")  # exported from CLICK
project = read_tags_csv("plant/tags.csv")  # a dict by name
tags += [project["Tank Level"]]
```

- `Device` makes a `"click"`, `"click serial"`, `"productivity"`, `"productivity serial"` or `"do-more"` (also for a BRX). For any other PLC, use `read_tags_csv`.
- The second argument is the name of the PLC in C-more. Without it, the name is `DEV001`.
- The types are `Discrete`, `Signed_int_16`, `Signed_int_32`, `Unsigned_int_16`, `Unsigned_int_32`, `BCD_int_16`, `BCD_int_32`, `Floating_PT_32` and `Ascii_String`.
- Pass only the tags that the screens need. The import adds every one to your project.

## Places and sizes

```python
def tile(name):
    with group(name, grow=1):
        lamp("", tag=f"{name}_Run", horizontal="stretch")
        button("Start", tag=f"{name}_Start", role="start", grow=1)

with panel(PANEL_7IN) as hmi:
    with screen(1, "Menu", next="Pumps"):
        with row():  # from left to right
            text("Hall 3", width=200)
            spacer()  # pushes the next object to the right edge
            screen_button("Pumps", to="Pumps")
        with grid(3):  # three equal columns
            for n in range(1, 7):
                lamp(f"Valve {n}", tag=f"V{n}")
        box(at=(16, 380, 768, 30))  # x, y, width, height below the title bar
    for part in pages("Pumps", ["P1", "P2", "P3", "P4"], per_screen=3, start=10, back="Menu"):
        with title_bar():
            screen_button("Home", to=1)
        with row(grow=1):
            for name in part:
                tile(name)
```

- `screen`, `column` and `group` place their objects from top to bottom.
- Without `width=` and `height=`, an object has the standard size for the panel. A `bar` with `look="up"` is then 320 pixels high, a `trend` 240 and a `gauge` 200. On a 4 or 6 inch panel, they have about 172, 196 and 128.
- `grow=1` fills the space that is left, and `grow=2` gets twice as much. `horizontal="stretch"` fills only the width, and `vertical="stretch"` only the height.
- `to=`, `back=` and `next=` accept the title or the number of a screen.
- `popup(201, "Pump 1", tag="Show_Pump1")` is a block like `screen`, for a window that is open while the bit is on. It has a Close button. A `screen_button` to its title turns the bit on. If only the PLC does that, pass the screen as `over=`. A C-more Micro has no `popup`.

## The objects

The first argument is the label above the object, or the text on a button. `""` is no label. Every call works on a CM5 and an EA9 panel.

| Call | What it is for | C-more Micro |
|---|---|---|
| `button("Jog", tag="Jog")` | change a bit | yes |
| `switch("Light", tag="Light")` | turn a bit on and off | no, use `button("Light", tag="Light", action="toggle", on="Light on")` |
| `selector("Mode", tag="Mode", states={1: "Hand", 2: "Off", 4: "Auto"})` | choose one of several | yes |
| `selector("Mode", tags={"P1_Hand": "Hand", "P1_Auto": "Auto"}, off="Off")` | choose with a bit for each | yes |
| `lamp("Pump", tag="Run", on="RUN", off="STOPPED")` | show a bit with a color | yes |
| `valve("V1", opened="V1_Open", closed="V1_Closed")` | show two limit switches | no, use a `lamp` for each |
| `numeric_display("Speed", tag="Speed", suffix=" rpm")` | show a number | yes |
| `numeric_entry("Speed", tag="Speed", limits=(0, 1800))` | enter a number | yes |
| `up_down("Speed", tag="Speed", step=10, limits=(0, 1800))` | change a number, but not show it | yes |
| `slider("Speed", tag="Speed", limits=(0, 1800))` | set a rough number | no, use `up_down` |
| `thumbwheel("Count", tag="Count")` | change an unsigned number digit by digit | no, use `numeric_entry` |
| `bar("Level", tag="Level", limits=(0, 100), look="up")` | show a level | yes |
| `gauge("Speed", tag="Speed", limits=(0, 1800), zones={"danger": (1500, 1800)})` | show a number with a needle | yes |
| `trend("Level", tag="Level", limits=(0, 100), minutes=10)`, `trend("Oven", tags={"Oven_PV": "Oven", "Oven_SP": "Setpoint"}, limits=(0, 300))` | draw the last minutes | yes |
| `text("Hall 3")` | a fixed text | yes |
| `text_display("Step", tag="Step", states={0: "Ready", 1: "Filling"}, roles={1: "success"})` | a text for each number | yes |
| `text_display("Guard", tag="Guard", on="Open", off="Closed")` | a text for a bit | yes |
| `text_display("Recipe", tag="Recipe_Name")` | show the text in a tag | yes |
| `text_entry("Batch", tag="Batch_Name")` | enter a text | yes |
| `text_lookup("Step", tag="Step")` | show the message with the number in the tag | yes |
| `alarm_list()`, `alarm_list(history=True)` | the active or past alarms | no, use `MicroAlarm` |
| `recipe_button("Cola", values={"Speed": 100, "Heat": True})` | write several tags | yes |
| `recipe_button("Cola", values_from={"Speed": "Cola_Speed"})` | copy several tags | yes |
| `recipe_table_button("Drinks", sheet="Drinks", recipes={"Cola": {"Speed": 100}, "Water": {"Speed": 140}})` | choose a recipe from a table | no, use a `recipe_button` for each |
| `screen_button("Pumps", to="Pumps")` | go to a screen | yes |
| `screen_list(to=["Menu", "Pumps"])` | a button for each screen | no, use a `screen_button` for each |
| `picture("logo.png")` | a PNG or BMP file | yes |
| `picture(tag="Run", on="run.png", off="stop.png")`, `picture(tag="Step", states={0: "stop.png", 1: "run.png"})` | a picture for each state | yes |
| `picture_button("pump.png", tag="Jog")`, `picture_button(tag="Jog", on="run.png", off="stop.png")` | a button with a picture | yes |
| `box()`, `circle()`, `line()` | shapes | yes |
| `box(tag="Run", role="success")`, `circle(tag="Run", role="success")` | a shape that a bit colors | no, use a `lamp` |
| `brightness("Brightness")` | change the brightness | yes |
| `clock("Time")`, `volume("Volume")`, `qr("https://example.com")` | time, volume, QR code | no |
| `language_button("Deutsch", language=2)` | change the language | no |
| `system_button("Screen off", action="screen_off")` | turn the screen off to clean it | no |

Each also accepts `width=`, `height=`, `grow=`, `at=`, `visible=`, `style=`, `name=` and `settings=`, but a `line` has only a length. `settings=` is for [the options that have no argument of their own](https://pyrung.com/pycmore/reference/api/screen-settings/), as in `lamp("Fault", tag="Fault", settings={"on.text_blink": True})`.

## Roles

| Role | Meaning |
|---|---|
| `success` | running or OK |
| `info` | the operator has to do something |
| `warning` | suspended or close to a limit |
| `danger` | fault or aborted |
| `light` | on, and nothing to do |
| `primary` | the main button of a screen |
| `secondary` | any other button |
| `start` | a button that starts something |
| `stop` | a button that stops something |

- The first five are for `lamp`, `text`, `box`, `circle`, `line`, `roles=` and `zones=`. A `button` accepts all nine.
- A `lamp` has the color while its bit is on. A `button` always has it. With `lamp=`, it has the color of `secondary` while that bit is off, except a `stop`.

## Buttons

- `action=` is `"momentary_on"`, `"momentary_off"`, `"toggle"`, `"set_on"` or `"set_off"`. **The default is `"momentary_on"`: the bit is on only during the press.**
- With `"toggle"`, pass `on=` too.
- `button("Start", tag="P1_Start", lamp="P1_Run", on="Running")` writes one bit and shows another.
- `press_delay=2` asks for a press of 2 seconds.

## Show an object only sometimes

```python
with panel(PANEL_7IN) as hmi, screen(1, "Pump"):
    with stack():  # in one spot, the first on top
        lamp("Pump", tag="Fault", role="danger", on="FAULT", visible="Fault")
        lamp("Pump", tag="Run", on="RUN", off="STOPPED", visible=when("Fault", "==", 0))
    text("Too hot", role="danger", visible=when("Temp", ">", 80))
```

`visible=` accepts a bit, or one comparison of a tag with a number. For "and" and "or", let the PLC calculate a bit.

## Numbers with a point

Many PLCs store 50.5 as 505. With `decimals=1`, an object shows it as 50.5. Its `limits=` and `zones=` are what the operator reads.

**`when`, `trend`, `up_down`, `recipe_button`, `recipe_table_button` and `save_preview(values=)` use the number in the tag: 505.** Or pass what the operator reads: `decimal.Decimal("50.5")`.

## Fonts and colors

```python
from dataclasses import replace

theme = replace(PLANT_LIGHT, value_font=Font("Arial", 28, bold=True), success=Colors(text=15, back=52))
with panel(PANEL_7IN, theme) as hmi:
    with screen(1, "Look"), row(grow=1, font="grow"):  # one size, as large as the texts fit
        button("Start", tag="Start", grow=1)
        button("Stop", tag="Stop", role="stop", grow=1, style=Style(frame="none"))
```

- The themes are `PLANT_LIGHT`, `PLANT_LIGHT_PLAIN_BUTTONS`, `PLANT_DARK` and `CLASSIC`.
- `font=` is for an object with a text, or for a block such as `panel` or `row`.
- `Colors` uses the numbers 0 to 127 of [this table](https://pyrung.com/pycmore/reference/api/screen-settings/#colors).
- A C-more Micro has only Arial and the KOYO and DSEG fonts.
- The frames `simple`, `raised` and `double` are for every panel.

## Messages and alarms of a C-more Micro

```python
tags = [Tag("STEP", "Unsigned_int_16"), Tag("LEVEL", "Unsigned_int_16")]
with panel(PANEL_EA3_4IN, tags=tags) as hmi, screen(1, "Tank"):
    text_lookup("Step", tag="STEP")

messages = {1: "Filling", 2: "Heating"}
alarms = [MicroAlarm("Tank full", when("LEVEL", ">=", 90), backlight="red")]
write_micro("tank.mgp", hmi, messages=messages, alarms=alarms)
```

A CM5 or an EA9 panel shows the messages and the alarms of your project. `write_ea9` writes none.

## Into your project

1. Open a copy of the project file, because C-more can save by itself. If it has another file name, run `pycmore pull plant --force` once.
2. Run `pycmore add-screens pump.eap9 plant` and `pycmore push plant`. They add the tags that your project lacks. Save the project.
3. Only for a CM5, run `pycmore convert-screens pump.eap9`. It makes `pump.cmpv`.
4. In C-more, choose File > Import > Project Data and open the file. Tick Screen Data and Tag Name Database, and nothing else. Without the second tick, new tags get no address. Select all screens and press OK.
5. To start the panel with a new screen such as 101, set the Start Screen Number under Setup > Panel Manager, in C-more 9.03 under Home > Panel Manager.

For a new C-more Micro panel, the `.mgp` file is the whole project. Its Start Screen Number is 1, so give your first screen the number 1.

For a new CM5 or EA9 panel, first make a project for your panel type in C-more. It has an empty screen 1, so do step 5.

## What costs time

- **A screen number that is taken.** The new screen gets another number. In the EA9 editor and in C-more Micro, your buttons then open the old screen. Use free numbers, such as 101. An import only adds screens, so first delete those of the last import.
- **Message Database.** Never tick it in C-more Micro. If a number is taken, your message gets another one without a warning. `add-screens` and `push` bring the messages.
- **Alarms of a C-more Micro.** An import leaves them behind. Type them under Setup > Alarm Control Setup.
- **Recipe tables.** An import into C-more 9.03 keeps an old table with the same name.
- **Passwords.** pycmore writes none. Set them in C-more after each import.
- **Stop.** pycmore knows a Stop only by `role="stop"`. Then it warns if something can cover it. No button below an open `popup` works without `modal=False`, so put a Stop into the window.
- **Outputs.** If a button and the PLC program both write `Y1`, the press has no lasting effect. Let the button write a bit such as `C1`.
- **A number without a text.** `text_display` is then empty. Give each number that the PLC can write a text, also 0.
- **A `valve`** shows MOVING if both switches are off, and also if both are on.
- **A label with two lines** can take more room on a C-more Micro than its lines need.
- **A `trend` on a C-more Micro** is empty each time that its screen opens.

**A button on a screen is no emergency stop.** Test each screen on the panel.
