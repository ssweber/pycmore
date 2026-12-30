# Sizes, fonts and colors

This page has the constant of each panel, and shows how to change the fonts, the frames and the colors of your screens. If you installed pycmore with `uv add`, write `uv run pycmore` for `pycmore`.

## Another panel size

The standard sizes, the gaps and the fonts are smaller on a 4 inch panel. For an object that an operator presses, 60 x 60 pixels are recommended. That is about 12 x 12 mm on a CM5-T4W. If the object is smaller, you get a warning, and pycmore builds it all the same. On a CM5-T4W, one person also hit buttons of 44 x 44 pixels (8.7 mm) reliably. An operator in a hurry needs more.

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

For a panel in portrait, add `.portrait`, such as `PANEL_10IN.portrait`. For an EA9 panel, read [Import into an EA9 project](screens-import.md#import-into-an-ea9-project). The last two panels in the table are [C-more Micro](screens-micro.md) panels.

A CM5-RHMI project that C-more converted from an EA9-RHMI project can have another size. Pass that size, such as `PanelSize(720, 480)`.

On a larger panel, the objects keep their size, so more of them fit. The EA9-T6CL has large pixels, so it has the sizes of a 4 inch panel.

Pass the panel of your own project. C-more does not scale the screens when you import them. The size is for the layout only: an `.eap9` file from pycmore is always a project for a 7 inch panel, and the import keeps the places of your objects on every CM5 and EA9 panel. All screens of a file must be for the same panel.

## The themes

A theme has the colors, the frame and the fonts of all objects. If you pass none, `Panel` uses the one in [`pycmore.toml`](#one-look-for-a-whole-project). Without such a file, it uses `PLANT_LIGHT`.

| Theme | Look |
|---|---|
| `PLANT_LIGHT` | light gray, with a soft green for what runs |
| `PLANT_LIGHT_PLAIN_BUTTONS` | the same, with a white Start and a black Stop |
| `PLANT_DARK` | a dark page with light texts |
| `CLASSIC` | a gray page, beveled edges, and green digits on black |
| `MATERIAL_LIGHT` | flat, with an indigo title bar and white buttons, as in Material Design |
| `MATERIAL_DARK` | flat, with a black page and dark gray buttons |

Pass the theme after the size of the panel. This example gives the second screen another theme, to show both:

```python
from pycmore import Tag, TagDataType
from pycmore.screens import MATERIAL_DARK, MATERIAL_LIGHT, PANEL_7IN, Panel, Screen
from pycmore.screens import button, lamp, numeric_display, numeric_entry, row

tags = [Tag(name, TagDataType.DISCRETE) for name in ("Start", "Stop", "Reset", "Jog", "Run")]
tags += [Tag("Speed", TagDataType.SIGNED_INT_16), Tag("Speed SP", TagDataType.SIGNED_INT_16)]


def mixer():
    with row(grow=1):
        lamp("Running", tag="Run", grow=1)
        numeric_display("Speed, rpm", tag="Speed", grow=1)
        numeric_entry("Set point, rpm", tag="Speed SP", grow=1)
    with row(grow=1):
        button("Start", tag="Start", role="start", grow=1)
        button("Stop", tag="Stop", role="stop", grow=1)
        button("Reset", tag="Reset", role="primary", grow=1)
        button("Jog", tag="Jog", grow=1)


with Panel(PANEL_7IN, MATERIAL_LIGHT, tags=tags) as hmi:
    with Screen(1, "Mixer 1"):
        mixer()
    with Screen(2, "Mixer 2", theme=MATERIAL_DARK):
        mixer()

hmi.save_preview("material", values={"Run": 1, "Speed": 1250, "Speed SP": 1300})
```

![Flat white, green, red and blue buttons below a green lamp and two numbers, on a light gray page](images/material-light.svg)

![The same screen on a black page, with dark gray buttons](images/material-dark.svg)

- C-more cannot draw a button with a soft shadow or with slightly round corners, so these two themes are flat. On a C-more Micro, their buttons have a thin edge, because a button there cannot be without one.
- In every theme, C-more draws the arrows of an `up_down` in black on gray. A C-more Micro draws them on white.

## Your own look

Here all buttons are flat, the values have a larger font, and a lamp that is on is blue:

```python
from dataclasses import replace
from functools import partial

from pycmore import Device
from pycmore.screens import PANEL_4IN, PANEL_7IN, PLANT_LIGHT, Colors, Font, Panel, Screen
from pycmore.screens import Style, button, gauge, lamp, numeric_display, row

plc = Device("click")
tags = [plc.tag("Start", "C1"), plc.tag("Stop", "C2")]
tags += [plc.tag("Run", "Y1"), plc.tag("Speed", "DS1")]
large = Font("Arial", 30, bold=True)
theme = replace(PLANT_LIGHT, value_font=large, success=Colors(text=15, back=52))
flat = Style(frame="none")
flat_button = partial(button, style=flat)

with Panel(PANEL_7IN, theme, tags=tags) as hmi:
    with Screen(1, "Pump"):
        with row():
            flat_button("Start", tag="Start", role="start")
            flat_button("Stop", tag="Stop", role="stop")
            lamp("Running", tag="Run")
            numeric_display("Speed, rpm", tag="Speed")
        gauge("Speed, rpm", tag="Speed", limits=(0, 1800), grow=1, font=large)

hmi.save_preview("preview", state="on")
```

![Two buttons without an edge, a blue lamp, and a number and a gauge with large digits](images/look.svg)

- **A theme** is for every object of the panel. To give one screen another theme, pass `theme=` to `Screen`. A theme has the frame, the fonts, and the colors of each role, such as `success` for a lamp. The [table of colors](../reference/api/screen-settings.md#colors) shows the numbers for `Colors`.
- **`value_font`** is for number and text displays and entries. A gauge, a bar, a slider and a clock use `button_font`. So the gauge gets its larger digits from `font=` here. The numbers of a scale use `note_font`. [`Theme`](../reference/api/screens.md#pycmore.screens.Theme) says what each font is for.
- **A `Style`** is for the objects that you pass it to. It has `frame`, `font` and `label_font`. Every function that adds an object accepts `style=`. For only a font, pass `font=large`, which is short for `style=Style(font=large)`. `row`, `column`, `grid`, `group`, `stack`, `Screen`, `Popup`, `pages` and `Panel` accept `font=`, but not `style=`. `partial` makes a function that passes the style each time.
- **`settings=`** replaces a value of the `Style`, and a `Style` replaces a value of the theme. An argument such as `font=` replaces a value of the `Style` too.
- Back and Next have the frame of the theme. For flat ones on a `Screen`, leave out `back=` and `next=`, and put `screen_button("Back", to="Menu", style=flat)` in a `title_bar` block. `pages` always adds its own Back and Next. To make those flat, set `frame="none"` in the theme.
- A font in a theme is for every panel size. For a 4 inch panel, make a second theme with a smaller font.

### A role of your own

Name a role of your own only if none of the [roles](screens-objects.md#the-roles) fits what you mean:

```python
theme = replace(PLANT_LIGHT, roles={"cleaning": Colors(text=15, back=60)})

with Panel(PANEL_7IN, theme, tags=tags) as hmi:
    with Screen(1, "Cleaning"):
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
with Panel(PANEL_4IN, tags=tags) as hmi:
    with Screen(1, "Large texts"):
        with row(grow=1):
            button("Start", tag="Start", grow=1, font="grow")
            button("Stop the pump", tag="Stop", grow=1, font="grow")
        with row(grow=1, font="grow"):
            button("Start", tag="Start", grow=1)
            button("Stop the pump", tag="Stop", grow=1)

hmi.save_preview("preview")
```

![Two rows with the buttons Start and Stop the pump. In the upper row, Start has much larger letters. In the lower row, both have the same size.](images/grow.svg)

In the upper row, each button finds its own size. In the lower row, the buttons share one size, and the text with the least room decides it. `column`, `grid`, `group`, `stack`, `Screen`, `Popup`, `pages` and `Panel` accept `font="grow"` too. With `Screen(1, "Pump", font="grow")`, all buttons of the screen have one size. With `pages` or `Panel(PANEL_4IN, font="grow")`, each screen finds its own sizes. The same code on another panel finds the sizes for that panel.

- `"grow"` changes only the font. The objects keep their places and sizes. To give a text more room, make its object larger, for example with `grow=1`.
- A larger text leaves 4 pixels free at each edge. A C-more Micro puts a number at the right edge, so all 8 are at the left of it. The digits of a `bar`, a `gauge` or a `slider` leave 3, because C-more draws a box around them. The number of a `brightness` on a C-more Micro leaves 1.
- The texts are never smaller than without `"grow"`. If a text does not fit, you get the usual warning.
- Every text counts: the texts of all states, and the longest number that the tag can have. If the number is always shorter, pass `limits=`, such as `limits=(0, 1800)`.
- A translation from Language Edit does not count, because pycmore does not have it when it builds the screen. Run [`pycmore check-languages`](screens-import.md#translations) to find one that is too long. Then pass a `Font` that leaves room for it.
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
with Panel(PANEL_4IN, tags=tags) as hmi:
    with Screen(1, "Frames"), row():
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

Write the theme into a file named `pycmore.toml`. Put it beside the Python file that calls `Panel`, or in a folder above it in the same repository. Each `Panel` without a theme reads the file:

```toml
theme = "plant_light"  # or plant_light_plain_buttons, plant_dark, classic, material_light, material_dark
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
- If you pass a theme, as in `Panel(PANEL_7IN, PLANT_LIGHT)`, pycmore reads no file. `hmi.theme_file` is the path of the file that it read, or None.
- A file that has only [`[programs]`](screens-import.md#where-c-more-is-installed) does not count. `Panel` then looks in the folders above.
- `smallest_label` and `smallest_text` are the smallest sizes that your operators can read. [Text sizes](#text-sizes) describes them.
- The other keys are the fields of [`Theme`](../reference/api/screens.md#pycmore.screens.Theme), such as `alarm_button_font` for the buttons of an `alarm_list`. If a key or a value is wrong, `Panel` raises a `LayoutError` that names the file and the line.
