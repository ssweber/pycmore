# C-more Micro

An EA3-T4CL and an EA3-T6CL use the same code as a CM5 panel. Pass the constant of your panel, and write the project with `write_micro`:

```python
from pycmore import Device
from pycmore.screens import PANEL_EA3_4IN, Panel, Screen, button, lamp, row, write_micro

plc = Device("click")
tags = [
    plc.tag("Pump1_Run", "Y1"),
    plc.tag("Pump1_Start", "C1"),
    plc.tag("Pump1_Stop", "C101"),
]

# PANEL_EA3_6IN is the 6 inch panel. In portrait, write PANEL_EA3_4IN.portrait.
with Panel(PANEL_EA3_4IN, tags=tags) as hmi:
    with Screen(1, "Pumps"), row():  # each screen needs a title
        lamp("Pump 1", tag="Pump1_Run")
        button("Start", tag="Pump1_Start", role="start")
        button("Stop", tag="Pump1_Stop", role="stop")

hmi.save_preview("preview")
write_micro("pumps.mgp", hmi)
```

C-more Micro 4.51 opens the `.mgp` file. What comes next depends on your panel:

- **It is new.** The file is its whole project. [A new panel without an old project](screens-import.md#a-new-panel-without-an-old-project) says what to set in it.
- **It has a project already.** Write `write_micro("pumps.mgp", hmi, workspace="plant")`, and follow [Into your project](screens-import.md). Without `workspace=`, a button can end up on the wrong PLC.

What this page says about the panel was tried in C-more's simulator, not on a panel. Test each screen on yours.

## What is different on a Micro

| On a CM5 panel | On a C-more Micro |
|---|---|
| `switch` | Use a `button` with `action="toggle"`. |
| `selector` with a bit for each choice | Pass `off=` and two bits, or `states=` and one tag with a whole number. |
| `valve` | Use two `lamp`s, one for each limit switch. |
| `Popup` | Use a `Screen` with `back=`. |
| `recipe_table_button` | Use a `recipe_button` for each recipe. |
| `alarm_list` | Use [`alarms=`](#alarms-on-a-c-more-micro) or a `lamp` for each alarm. There is no list of past alarms. |
| messages of the project in a `text_lookup` | Pass [`messages=`](#messages) to `write_micro`. |
| `trend` | It is [empty each time that its screen opens](#trends-on-a-c-more-micro). |
| `bar`, `gauge` | They show no digits. Add a `numeric_display`. A gauge is a half or a quarter of a circle. |
| `numeric_display`, `numeric_entry` with scaling | It is an error. Scale the number in the PLC. |
| `selector` with `states=` on a 32-bit tag | A press changes only the lower 16 bits of the tag. Use a 16-bit tag. |
| `numeric_entry` with a `display_tag` | It is an error. Put a `numeric_display` with that tag next to the entry. |
| `screen_list` | It is one button that opens a list. Besides `to=`, it needs `settings={"object_type": "popup", "content.text": "Screens"}`. |
| `text_entry`, `text_display` of a text in a tag | They use a KOYO font. pycmore picks its size. |
| `button` with `press_delay=` | It is an error. |
| tag names | They are in capitals. Your code can say `Pump1`. |

The [cheat sheet](cheatsheet.md) lists the objects that a C-more Micro has. Any other object or setting is an error that names it.

**Do not put objects on each other.** C-more Micro warns that they may not work on the panel. In the simulator, a press worked only the upper one of two buttons. A `box` or a `picture` behind the others is fine if it never changes.

Objects can take turns in one place if only one shows at a time. Use a pair such as `visible="Fault"` and `visible=when("Fault", "==", 0)`.

On the EA3-T6CL, two rows of two buttons fit below the title bar. In portrait, two buttons fit beside each other with `width=100`.

## Messages

A `text_lookup` shows the message with the number in its tag:

```python
from pycmore import Tag, TagDataType
from pycmore.screens import PANEL_EA3_4IN, Font, MicroMessage, Panel, Screen, text_lookup
from pycmore.screens import write_micro

with Panel(PANEL_EA3_4IN, tags=[Tag("Step", TagDataType.UNSIGNED_INT_16)]) as hmi:
    with Screen(1, "Batch"):
        text_lookup("Step", tag="Step")

messages = {  # the numbers 1 to 255
    1: "Filling",
    2: "Mixing",
    3: MicroMessage(3, "Tank is full", text_color=16, font=Font("KOYO16x32LO", 24)),
}
write_micro("batch.mgp", hmi, messages=messages)
```

**Do not tick Message Database when you import the file into a project.** If a number is taken, C-more Micro gives your message another one and says nothing. The panel then shows the wrong text. Bring the messages into the project with pycmore:

```bash
# Add the new messages to the files in "plant", and then to the open project.
uv run pycmore add-screens batch.mgp plant
uv run pycmore push plant
```

- If the project has another text for a number, `add-screens` stops and shows both.
- For a number without a message, the object is empty. It is empty too if it is too small for the letters, and `write_micro` warns about that.

## Alarms on a C-more Micro

An alarm shows its text at the top of every screen while its condition is true. A project has up to 16:

```python
from pycmore import Tag, TagDataType
from pycmore.screens import PANEL_EA3_4IN, MicroAlarm, Panel, Screen, numeric_display, when
from pycmore.screens import write_micro

tags = [
    Tag("Pump_Fault", TagDataType.DISCRETE),
    Tag("Door_Closed", TagDataType.DISCRETE),
    Tag("Tank_Level", TagDataType.UNSIGNED_INT_16),
]
with Panel(PANEL_EA3_4IN, tags=tags) as hmi:
    with Screen(1, "Tank"):
        numeric_display("Level", tag="Tank_Level")

alarms = [  # the most important one first
    MicroAlarm("Pump fault", when("Pump_Fault", "==", 1), backlight="red", beep=True, led="F1"),
    # The screen blinks between yellow and its usual color.
    MicroAlarm("Tank full", when("Tank_Level", ">=", 90), backlight=("yellow", "normal")),
    # No text, only the LED of the key F5.
    MicroAlarm("", when("Door_Closed", "==", 0), led="F5"),
]
write_micro("tank.mgp", hmi, alarms=alarms)
```

- **An import leaves the alarms behind.** Write them into the file of a project that you have already, [as below](#change-the-alarms-of-a-project).
- **The text covers the top edge of the screen, also a part of the title bar.** Do not put a Stop there.
- **The panel shows only one alarm at a time**, the first in the list whose condition is true.
- **The number is the one in the tag.** If the screen shows 90.0 with `decimals=1`, pass 900 or `Decimal("90.0")`.
- The tag is a Discrete, an Unsigned_int_16 or a BCD_int_16. For any other tag, compare the number in the PLC and use a bit.
- Keep the text to 21 characters, the limit in the help of C-more Micro. It has no `°` and no `é`.
- Nobody has tried `beep=`, or `led=` on an EA3-T4CL.

[`MicroAlarm`](../reference/api/screens.md#pycmore.screens.MicroAlarm) has all colors.

### Change the alarms of a project

The alarms are only in the project file. **Save the project before the pull, and close C-more Micro before the push:**

```bash
# Write the alarms of the project to plant/alarms.json, and edit that file.
pycmore pull plant --alarms line3.mgp

# Look at the changes.
pycmore diff plant --alarms

# Copy the project to line3-old.mgp, then change only its alarms.
pycmore push plant --alarms
```

`alarms.json` has one alarm on each line, the most important one first:

```json
{
  "format": "pycmore.alarms",
  "version": 1,
  "alarms": [
    {"text": "Pump fault", "condition": ["PUMP_FAULT", "==", 1], "backlight": "red", "beep": true},
    {"text": "Tank nearly full", "condition": ["TANK_LEVEL", ">=", 90], "backlight": ["yellow", "normal"], "led": "F1"}
  ]
}
```

An alarm that you take out of the file is deleted at the push. Everything else in the project stays as it is.

- **`push` refuses while C-more Micro is open on your computer.** It cannot see a C-more Micro on another computer. If one has the same file open, its next save puts the old alarms back.
- **Look at the result.** Open the project and check the alarms under Setup > Alarm Control Setup. Nobody has sent such a project to a panel yet.
- **`pycmore undo` does not take this push back.** Close C-more Micro and rename `line3.mgp` to another name. Then rename `line3-old.mgp` to `line3.mgp`. You lose what you saved in the project after the push.

The same in Python:

```python
from dataclasses import replace

from pycmore.screens import read_micro, write_micro_alarms

alarms = list(read_micro("line3.mgp").alarms)  # the most important one first
alarms[0] = replace(alarms[0], text="Pump 1 fault")
write_micro_alarms("line3.mgp", alarms)  # copies the old file to line3-old.mgp first
```

## Trends on a C-more Micro

You write a `trend` as for a CM5 panel, but the panel does less with it:

- **The graph is empty each time that its screen opens.** The panel does not read the tags while it shows another screen, so an operator cannot look at the past.
- **It has at most 24 points**, for any `minutes=`. A short peak between two points does not show.
- **A line at the edge can stand for any number past the limit.** Add a `numeric_display` to show the number.
- It has at most 8 lines, no buttons and no times.
- With `minutes=10`, the graph showed the last 12 minutes. Measure the time on your panel before you write it into a title.

## Drawings of a lamp

C-more Micro has drawings for a lamp, such as a lock. Pass the word for one as `look=`:

```python
from pycmore import Tag, TagDataType
from pycmore.screens import PANEL_EA3_4IN, Panel, Screen, lamp, row, when, write_micro

with Panel(PANEL_EA3_4IN, tags=[Tag("Clamp_Closed", TagDataType.DISCRETE)]) as hmi:
    with Screen(1, "Fill"):
        with row():
            lamp("Clamp", tag="Clamp_Closed", look="lock")  # a closed or an open lock
            lamp("Open", tag="Clamp_Closed", look="red_lamp", visible=when("Clamp_Closed", "==", 0))

write_micro("fill.mgp", hmi)
```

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

- Each word with `green_` also exists with `blue_`, `red_`, `white_` and `yellow_`.
- A drawing has no text besides its label, so `on=`, `off=` and `role=` are errors.
- The preview shows the drawings only if C-more Micro 4.51 is on your computer. If pycmore does not find it, [name its folder](command-details.md#where-c-more-is-installed).
- The same call works for a CM5 panel, but only on a computer with C-more Micro.
- The drawings belong to AutomationDirect. Think of that before you give a preview or an `.eap9` file with one to somebody.

## Your own pictures on a C-more Micro

`picture` and `picture_button` work as on a CM5 panel:

```python
from pycmore import Tag, TagDataType
from pycmore.screens import PANEL_EA3_4IN, Panel, Screen, picture, picture_button, row
from pycmore.screens import write_micro

with Panel(PANEL_EA3_4IN, tags=[Tag("Pump1_Run", TagDataType.DISCRETE)]) as hmi:
    with Screen(1, "Pump"):
        with row():
            picture("logo.png")
            picture(tag="Pump1_Run", on="run.png", off="stop.png")
            picture_button("pump.png", tag="Pump1_Run", action="toggle", label="Pump 1")

write_micro("pump.mgp", hmi)
```

- Save the file in the size that you need. A larger picture on the screen shows blocks.
- The panel has fewer colors, so a soft gradient gets stripes. The preview does not show them.
- If C-more Micro shows the error GUI-164 when you send the project, it is too large for the panel. Use smaller or fewer pictures. One of 480 x 272 pixels takes about 390 KB.

## Bars, gauges and labels

- **A target on a bar:** `settings={"target.value": 80}` draws a line at 80, and `"target.tag": "Setpoint"` at the number in that tag.
- **A scale with a decimal point:** if the tag holds whole numbers, hide the numbers of the scale. Keep `decimals=1`, add `settings={"divisions.tick_numbers": False}`, and put a `numeric_display` with the same `decimals=` beside it.
- **A label with a line break** can take more room than its lines need. Look at the preview, or use a label with one line.
