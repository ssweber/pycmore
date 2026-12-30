# Sizes, fonts and colors

Choose a theme, change what you do not like, and see it in the preview. The constant of your panel is under [Another panel size](#another-panel-size).

Almost every picture on this page shows this small screen:

```python
from dataclasses import replace

from pycmore import Tag, TagDataType
from pycmore.screens import CLASSIC, MATERIAL_DARK, MATERIAL_LIGHT, PANEL_4IN, PANEL_7IN
from pycmore.screens import PLANT_DARK, PLANT_LIGHT, PLANT_LIGHT_PLAIN_BUTTONS, Colors, Font
from pycmore.screens import Panel, Screen, Style, button, lamp, numeric_display, numeric_entry
from pycmore.screens import row

tags = [Tag(name, TagDataType.DISCRETE) for name in ("Start", "Stop", "Reset", "Jog", "Run")]
tags += [Tag("Speed", TagDataType.SIGNED_INT_16), Tag("Speed SP", TagDataType.SIGNED_INT_16)]
values = {"Run": 1, "Speed": 1250, "Speed SP": 1300}  # for the pictures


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
```

## The themes

A theme has the colors, the frame and the fonts of all objects. Pass it after the size of the panel. For one screen, pass it to the screen, as in `Screen(2, "Night", theme=PLANT_DARK)`.

### `PLANT_LIGHT`

Light gray, with a soft green for what runs. You get this theme if you pass none.

```python
with Panel(PANEL_7IN, PLANT_LIGHT, tags=tags) as hmi, Screen(1, "Mixer"):
    mixer()

hmi.save_preview("plant-light", values=values)
```

![The mixer on a light gray page, with a green Start, a red Stop and a blue Reset](images/plant-light.svg)

### `PLANT_LIGHT_PLAIN_BUTTONS`

The same, with a white Start and a black Stop. Use it if your plant keeps green and red for the state of the machine.

```python
with Panel(PANEL_7IN, PLANT_LIGHT_PLAIN_BUTTONS, tags=tags) as hmi, Screen(1, "Mixer"):
    mixer()

hmi.save_preview("plain-buttons", values=values)
```

![The same screen with a white Start and a black Stop](images/plain-buttons.svg)

### `PLANT_DARK`

A dark page with light texts.

```python
with Panel(PANEL_7IN, PLANT_DARK, tags=tags) as hmi, Screen(1, "Mixer"):
    mixer()

hmi.save_preview("plant-dark", values=values)
```

![The same screen on a dark gray page](images/plant-dark.svg)

### `CLASSIC`

A gray page, beveled edges, and green digits on black.

```python
with Panel(PANEL_7IN, CLASSIC, tags=tags) as hmi, Screen(1, "Mixer"):
    mixer()

hmi.save_preview("classic", values=values)
```

![The same screen in gray, with wide edges and a green number on black](images/classic.svg)

### `MATERIAL_LIGHT`

Flat, with an indigo title bar and white buttons, as in Material Design.

```python
with Panel(PANEL_7IN, MATERIAL_LIGHT, tags=tags) as hmi, Screen(1, "Mixer"):
    mixer()

hmi.save_preview("material-light", values=values)
```

![Flat white, green, red and blue buttons below a green lamp and two numbers, on a light gray page](images/material-light.svg)

### `MATERIAL_DARK`

Flat, with a black page and dark gray buttons.

```python
with Panel(PANEL_7IN, MATERIAL_DARK, tags=tags) as hmi, Screen(1, "Mixer"):
    mixer()

hmi.save_preview("material-dark", values=values)
```

![The same screen on a black page, with dark gray buttons](images/material-dark.svg)

## Your own look

Start from a theme and replace what you want to change. `replace` is from Python's `dataclasses` module.

### A color

Here, a lamp that is on is blue. Every role of [the roles](screens-objects.md#the-roles) has its `Colors`, for the text and for the area behind it. The [table of colors](../reference/api/screen-settings.md#colors) shows the numbers.

```python
theme = replace(PLANT_LIGHT, success=Colors(text=15, back=52))

with Panel(PANEL_7IN, theme, tags=tags) as hmi, Screen(1, "Mixer"):
    mixer()

hmi.save_preview("own-color", values=values)
```

![The mixer with a blue lamp](images/own-color.svg)

### A color with a new meaning

If none of the roles fits what you mean, add one:

```python
theme = replace(PLANT_LIGHT, roles={"cleaning": Colors(text=15, back=60)})

with Panel(PANEL_7IN, theme, tags=tags) as hmi, Screen(1, "Cleaning"):
    lamp("CIP", tag="Run", role="cleaning")
```

You can use it wherever you can use `success`. For a Stop, always pass `role="stop"` and change `stop=` in the theme, because pycmore protects only that role from being covered.

### A font

`value_font` is for numbers and texts to read or enter. The theme also has a `button_font`, a `label_font` and a `title_font`. [`Theme`](../reference/api/screens.md#pycmore.screens.Theme) says what each one is for.

```python
large = Font("Arial", 40, bold=True)
theme = replace(PLANT_LIGHT, value_font=large)

with Panel(PANEL_7IN, theme, tags=tags) as hmi, Screen(1, "Mixer"):
    mixer()

hmi.save_preview("own-font", values=values)
```

![The mixer with large digits](images/own-font.svg)

The [list of fonts](../reference/api/screen-settings.md#fonts) has those of each panel. A C-more Micro has fewer.

### As large as it fits

`font="grow"` finds the largest size for the texts. All buttons and lamps of the screen get one size, and so do all numbers:

```python
with Panel(PANEL_7IN, tags=tags) as hmi, Screen(1, "Mixer", font="grow"):
    mixer()

hmi.save_preview("grow", values=values)
```

![The mixer with texts and digits that fill their objects](images/grow.svg)

- `row(font="grow")` finds one size for a row, and `button("Start", tag="Start", font="grow")` one for that button.
- It changes only the font. To give a text more room, make its object larger, for example with `grow=1`.
- The longest text and the longest number decide. If a number is always shorter, pass `limits=`, such as `limits=(0, 1800)`.
- **It does not know your translations.** Check them with [`pycmore check-languages`](screens-import.md#translations).
- The title bar, an `alarm_list`, a `screen_list` and a round `switch` keep their fonts.

### One object or one row

Every object accepts `font=` and `style=`. A `Style` has a frame and fonts. A `row` or another block accepts `font=` too:

```python
flat = Style(frame="none", font=Font("Arial", 24, bold=True))

with Panel(PANEL_7IN, tags=tags) as hmi, Screen(1, "Mixer"):
    with row(grow=1):
        button("Start", tag="Start", role="start", style=flat, grow=1)
        button("Stop", tag="Stop", role="stop", style=flat, grow=1)
    with row(grow=1, font=Font("Arial", 12)):
        button("Reset", tag="Reset", grow=1)
        button("Jog", tag="Jog", grow=1)

hmi.save_preview("one-row")
```

![Start and Stop without an edge and with large letters, above Reset and Jog with small ones](images/one-row.svg)

## The frames

```python
with Panel(PANEL_4IN, tags=tags) as hmi, Screen(1, "Frames"), row():
    for frame in ("none", "simple", "raised", "double"):
        lamp(frame, tag="Run", style=Style(frame=frame))

hmi.save_preview("frames")
```

![Four lamps with the frames none, simple, raised and double](images/frames.svg)

For all objects, change the theme: `replace(PLANT_LIGHT, frame="raised")`. These four work on every panel, but a button of a C-more Micro gets `simple` in place of `none`.

C-more has 15 more frames. The preview draws a dashed magenta outline for them, and a C-more Micro gets the one in the last column:

| Frame | Look | On a C-more Micro |
|---|---|---|
| `default` | a beveled edge, less wide than `raised` | the same |
| `3d2`, `3d6` | as `raised` and `default`, but with a light groove | `raised` |
| `3d5` | almost as `default` | `raised` |
| `3d4`, `gray5` | a light edge at the left and the top, and a darker one at the right and the bottom | `raised` |
| `classic`, `classic2` | as `3d4`, with black lines. The edge of `classic` is wider. | `raised` |
| `gray1`, `gray2` | thin white and black lines | `raised` |
| `gray3`, `gray4`, `black`, `aqua`, `green` | a dark gray, white, black, blue or green edge | `double` |

## One look for a whole project

Write the theme into a file named `pycmore.toml`, beside your script or in a folder above it in the same repository. Each `Panel` without a theme reads it:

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

The keys are the fields of [`Theme`](../reference/api/screens.md#pycmore.screens.Theme). For a role of your own, write `cleaning = { text = 15, back = 60 }` below the header `[roles]`, after the other keys. If a key is wrong, the error names the file and the line.

If you pass a theme to `Panel`, pycmore does not read the file. `hmi.theme_file` says which file it read.

## Another panel size

Pass the panel of your own project. **C-more does not scale the screens when you import them.**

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

- For a panel in portrait, add `.portrait`, such as `PANEL_10IN.portrait`.
- A CM5-RHMI project can have another size if C-more converted it from an EA9-RHMI project. Pass that size, such as `PanelSize(720, 480)`.
- On a larger panel, the objects keep their size, so more of them fit. Only 4 and 6 inch panels have smaller objects and fonts.
- An `.eap9` file from pycmore is always a project for a 7 inch panel. The import keeps the places of your objects on every CM5 and EA9 panel.

**Make what an operator presses at least 60 x 60 pixels**, or 40 x 40 on a panel of 320 x 240 pixels. 60 pixels are about 12 mm on a CM5-T4W. pycmore warns about a smaller object and builds it all the same.

## Text sizes

pycmore warns about a font with less than 12 points, and uses it all the same. If your operators can read smaller texts, say so in the theme:

```python
theme = replace(PLANT_LIGHT, label_font=Font("Arial", 10), smallest_label=10)
```

- `smallest_label` is for labels, a `text`, the numbers of a scale and an `alarm_list`.
- `smallest_text` is for buttons, lamps, values and titles.
- 0 turns the warnings off.

Stand where your operators stand, and check that you can read every text on the panel.
