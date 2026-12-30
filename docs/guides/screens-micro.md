# C-more Micro

The panels EA3-T4CL and EA3-T6CL use the same code as a CM5 panel. Pass `PANEL_EA3_4IN` or `PANEL_EA3_6IN`, or its `.portrait`, and write the project with `write_micro`. If you installed pycmore with `uv add`, write `uv run pycmore` for `pycmore`.

```python
from pycmore import Device
from pycmore.screens import PANEL_EA3_4IN, Panel, Screen, button, lamp, row, write_micro

plc = Device("click")
tags = [plc.tag("Pump1_Run", "Y1"), plc.tag("Pump1_Start", "C1"), plc.tag("Pump1_Stop", "C101")]

with Panel(PANEL_EA3_4IN, tags=tags) as hmi:
    with Screen(1, "Pumps"), row():
        lamp("Pump 1", tag="Pump1_Run")
        button("Start", tag="Pump1_Start", role="start")
        button("Stop", tag="Pump1_Stop", role="stop")

hmi.save_preview("preview")
write_micro("pumps.mgp", hmi)
```

C-more Micro Programming Software 4.51 opens the `.mgp` file. What you do next depends on your panel:

- **It is new.** The file is its whole project. [A new panel without an old project](screens-import.md#a-new-panel-without-an-old-project) says what to set in it.
- **It has a project already.** Follow [the steps for a project](screens-import.md), with `write_micro("pumps.mgp", hmi, workspace="plant")`. A saved copy of the project works too, such as `workspace="plant.mgp"`.

C-more Micro has only capitals in a tag name, so `write_micro` writes each name in capitals. Your code can say `Pump1`, and the import finds the tag `PUMP1` of your project.

`write_micro` writes each PLC that your tags have.

The EA3-T6CL has fewer pixels than the EA3-T4CL, but they are almost twice as large. So it uses the same sizes, and fewer objects fit: in landscape, two rows of two buttons below the title bar. In portrait, two buttons beside each other fit only with `width=100`. For lamps with a label such as "Pump 1", use `grid(3)` there. In `grid(4)`, C-more Micro leaves out a part of the label. An object that an operator presses should have at least 40 x 40 pixels there.

Rows, columns, grids and groups work as on the other panels. These objects work: `button`, `lamp`, `up_down`, `numeric_entry`, `numeric_display`, `screen_button`, `text_entry`, `text_display`, `recipe_button`, `text_lookup`, `bar`, `gauge`, `trend`, `screen_list`, `brightness`, `text`, `box`, `circle`, `line`, `picture` and `picture_button`. A `selector` works with `off=`, or with one tag that holds an integer. Any other object is an error, and so is a setting that C-more Micro does not have. Each screen needs a title.

A `text_entry` and a `text_display` for the text in a tag show it in a KOYO font, because the simulator of C-more Micro showed nothing in Arial or in a DSEG font. pycmore picks the KOYO font that is about as large as the one of the theme or of `style=`. To choose another KOYO font, pass `settings={"value.font": Font("KOYO8x16LO", 12)}`. The operator can type the letters A to Z, small letters, digits and spaces.

If objects lie on each other and more than one can show at the same time, pycmore builds them and gives a warning. C-more Micro Programming Software warns about it too: such objects may not work on the panel. In its simulator, the upper object stayed whole, and a press worked only the upper one of two buttons. We have not tested this on a panel. Test your screen on yours. There is no warning about a `box` or a `picture` behind other objects if it has no `visible=` and no tag. If your panel shows the objects on a box wrong, pass `settings={"fill": False}` to the box.

There is no warning either if only one object shows at a time. For two objects, use a pair such as `visible="Fault"` and `visible=when("Fault", "==", 0)`. For more objects, let your PLC write a number, and give each object its own value, such as `visible=when("State", "==", 2)`.

The `visible=` of a `text_display` with `states=` can use only the same tag. For a number without a text, a C-more Micro shows only the label. A CM5 also shows an empty gray box.

A `text_lookup` shows the message with the number in its tag. For a C-more Micro, pass the messages to `write_micro`:

```python
from pycmore import Tag, TagDataType
from pycmore.screens import PANEL_EA3_4IN, Font, MicroMessage, Panel, Screen, text_lookup, write_micro

with Panel(PANEL_EA3_4IN, tags=[Tag("Step", TagDataType.UNSIGNED_INT_16)]) as hmi:
    with Screen(1, "Batch"):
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

## Alarms on a C-more Micro

A C-more Micro has up to 16 alarms. An alarm belongs to the project and not to a screen, so it works on every screen. Pass the alarms to `write_micro`:

```python
from pycmore import Tag, TagDataType
from pycmore.screens import PANEL_EA3_4IN, MicroAlarm, Panel, Screen, numeric_display, when, write_micro

tags = [
    Tag("Pump_Fault", TagDataType.DISCRETE),
    Tag("Door_Closed", TagDataType.DISCRETE),
    Tag("Tank_Level", TagDataType.UNSIGNED_INT_16),
]
with Panel(PANEL_EA3_4IN, tags=tags) as hmi:
    with Screen(1, "Tank"):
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

## Drawings of a lamp

C-more Micro has drawings for a lamp, such as a lock. Pass the word for one as `look=`:

```python
from pycmore import Tag, TagDataType
from pycmore.screens import PANEL_EA3_4IN, Panel, Screen, lamp, row, when, write_micro

with Panel(PANEL_EA3_4IN, tags=[Tag("Clamp_Closed", TagDataType.DISCRETE)]) as hmi:
    with Screen(1, "Fill"):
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

pycmore contains none of these drawings. The preview takes them from C-more Micro 4.51 if it is installed on your computer. Otherwise the preview has a box with the word, such as "lock". The `.mgp` file is the same in both cases. If pycmore does not find your C-more Micro, [name its folder](screens-import.md#where-c-more-is-installed).

The same call works for a CM5 panel if C-more Micro is installed on your computer. pycmore then puts the two drawings into the `.eap9` file as a `picture`, with a `text` above it for the label. The checks are those of a `picture` and a `text` too. For example, a button may lie on the drawing, but not on the label. You get a warning if one `lamp` with a drawing or `picture` with a `tag=` covers at least half of another, and both can show at the same time. If you want that, put both in a `stack`, or set `on_top=True` on the upper one. It must not cover a label. Without C-more Micro, the call is an error. Pass two files of your own to `picture(tag="Clamp_Closed", on="locked.png", off="open.png")` then.

If C-more Micro is installed, the preview and the `.eap9` file contain drawings that belong to AutomationDirect. Think of that before you give one of them to somebody.

## Your own pictures on a C-more Micro

`picture` and `picture_button` take the same arguments as on a CM5 panel. This screen shows a logo, a pump that changes with a bit, and a button with a picture:

```python
from pycmore import Tag, TagDataType
from pycmore.screens import PANEL_EA3_4IN, Panel, Screen, picture, picture_button, row, write_micro

with Panel(PANEL_EA3_4IN, tags=[Tag("Pump1_Run", TagDataType.DISCRETE)]) as hmi:
    with Screen(1, "Pump"):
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

## Labels with several lines on a C-more Micro

On a C-more Micro, a label with a line break can take more room than its lines need. If you make the object higher, C-more can add empty lines to the label. The rest of the object can then get less room. With a label of two lines in 12 points, the number in a `numeric_entry` has 37 pixels if the object is 75 pixels high, and only 20 if it is 76.

The label of a `gauge`, of a `brightness` and of a `text_display` with `states=` takes only its own lines. pycmore assumes the same for a `trend`, and nobody has measured that.

The preview shows the room that C-more leaves, and pycmore tells you if that is too little. If the label can take the height that you add, the message names no height. At the standard size, a `bar` and a `selector` have too little room. A label with one line takes only that line. We measured this in the simulator of an EA3-T4CL, and not on a panel.

## Other objects on a C-more Micro

A `bar` and a `gauge` look different on a C-more Micro:

- They show no digits. To show the number too, add a `numeric_display`.
- With `decimals=` and a tag that holds whole numbers, the numbers of the scale would have no point. pycmore refuses that. Pass `settings={"divisions.tick_numbers": False}`, and add a `numeric_display` with the same `decimals=`.
- A `bar` has no frame and cannot be a ring.
- A `bar` can have a line at a target. `settings={"target.value": 80}` draws it at 80, and `settings={"target.tag": "Setpoint"}` at the number in that tag. Add `"target.colors_above": True`, and the bar changes its color while its number is more than the target. We tested this in the simulator, and not on a panel.
- A `gauge` is a half or a quarter of a circle. The error for any other `start_angle` or `sweep` lists what you can pass.

`screen_list` and `brightness` differ too:

- `screen_list` needs `settings={"object_type": "popup", "content.text": "Screens"}`. It is one button that opens a list over the whole panel. The list sorts the screens by number, and its top row is marked. A tap on a marked row shows its screen. A tap on another row marks that row. If you want one button for each screen, use a `row` of `screen_button`s.
- `brightness` has no frame. Its label is a separate text. Its number shows only in a KOYO font, as the text of a `text_entry` does.

## Trends on a C-more Micro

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
| `Popup` | a `Screen` with `back=` |
| `valve` | two `lamp`s, one for each limit switch |
