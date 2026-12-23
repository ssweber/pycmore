# C-more Micro screens from the same code

A user builds a screen once and writes it for C-more 9.03 or for C-more Micro. This page says how
pycmore does that for the panel EA3-T4CL in landscape. It covers nine object types: push button, lamp,
numeric entry, numeric display, screen button, text, rectangle, circle and line.

The facts about C-more Micro come from the files of EA1-PGM 4.51: the property lists and the dialogs in its
DLLs, `Print.ini`, the installed samples and the help. "What EA1-PGM did" has the results of our runs.

## What the user calls

```python
from pycmore.ea9.build import PANEL_EA3_4IN, button, panel, screen
from pycmore.ea9.micro import write_micro

with panel(PANEL_EA3_4IN) as hmi:
    with screen(1, "Pump 1"):
        button("Start", tag="PUMP1_START", role="start")

write_micro("pump.mgp", hmi.screens, tags, click="serial")  # or click="ethernet"
```

`click` has no default, because a project has one PLC connection and pycmore cannot guess it. A tag of
the CLICK has the device name `DEV001`. Its `protocol_id` can be 107 (serial) or 113 (Ethernet), and
`click` decides which one the project gets. So the tags for C-more 9.03 fit without a change.

## Where the difference lives

A `Screen` holds the same dataclasses for both programs. `src/pycmore/ea9/_micro.py` has what differs, as
data:

- For each type, its name in C-more Micro and the IDs of the settings that it has there.
- The number of a value in C-more Micro, if it differs from the number in EA9. This holds for the frame,
  the keypad and the style of a numeric entry.
- The settings that C-more 9.03 needs and C-more Micro does not have. pycmore writes nothing for them.
- The limits of a project.

One function in that module turns the record of an EA9 object into a record for C-more Micro. It works
from the tables and names no type. The modules in `kinds/` do not change. A type without a row in the
table is refused.

To add a type, add its row. The rectangle, the circle and the line needed only their rows. A row is not
enough in three cases:

- EA1-PGM needs a setting that no EA9 object has. The function must then calculate it.
- The values in an array have other numbers in C-more Micro. The table can translate only a setting with
  one value.
- The type shows a picture. `_images.py` cannot read the section with the pictures of an `.mgp` file,
  because that section does not end with the four zero bytes of an `.eap9` file.

No type with an array, such as a radio button, has a row yet. These functions are errors on a C-more
Micro: `selector`, `screen_list`, `switch`, `lamp_button`, `slider`, `stepper`, `thumbwheel`, `bar`,
`gauge`, `message`, `alarm_list`, `text_display`, `text_entry`, `clock`, `language_button` and `picture`.

The function calculates these settings of EA1-PGM:

| Setting | Value |
| --- | --- |
| 0x2778 | The position of a button or an entry among those of its screen, from 1. No EA9 object has it. |
| 0x267D, DATATYPE | The data type of a number, from the type of the tag that the object shows. EA9 has the setting too, but pycmore does not write it there. |
| Byte 1 of the screen settings | The page color. For EA9, pycmore draws a text over the whole page instead. |

## Objects that overlap

EA1-PGM has the warning "Overlapping objects may not work on the panel as expected". So pycmore refuses two
objects that overlap, also with `on_top=True`. The error names both. For the same reason, the page color is
the background of the screen, because a text over the whole page would overlap every object.

One case is allowed. A shape without a fill or a condition may lie behind other objects. The samples
of AutomationDirect do this:

- On each of the four screens of "EA3-T4CL Example 3", rectangles lie behind the push buttons, screen
  buttons, numeric entries, numeric displays, a bar graph and an analog meter.
- "Example1", "Example2" and "Screen examples" have rectangles behind a bar graph, texts and switches.

None of these rectangles has a fill. No sample has a shape with a condition behind another object.

So `group` draws a frame without a fill on a C-more Micro, and its texts and labels have the colors of the
page. A `box` or a `circle` has a fill, so it is an error behind other objects. The error says how to
remove the fill: `settings={"fill": False}`.

pycmore is stricter here than some samples. On screen 9 of "Example2" and of "Screen examples", texts lie
behind bitmap buttons. On screen 5 of both, texts lie on switches. "Example1" has a picture behind a
screen selector. pycmore refuses such texts, because EA1-PGM warns about objects that overlap.

The comparison uses the rectangles of the objects. For a turned line, it uses the smallest upright
rectangle around it.

## Settings that you cannot use

| Type | Fields that you cannot set for C-more Micro |
| --- | --- |
| `PushButton` | `on.back_blink`, `off.back_blink`, `label.back_effect`, `press_delay`, `press_delay_seconds`, `release_delay`, `release_delay_seconds`, `sound`, `password`, `locked` |
| `IndicatorLight` | `on.back_blink`, `off.back_blink`, `label.back_effect`, `locked` |
| `NumericEntry` | `value.back_blink`, `label.back_effect`, all of `focus`, all of `notification`, `password`, `locked` |
| `NumericDisplay` | `value.back_blink`, `label.back_effect`, `locked` |
| `ChangeScreen` | `content.back_blink`, `locked` |
| `StaticText` | `advanced`, `content.text_blink`, `content.back_blink`, `locked` |
| `Rectangle` | `advanced`, `tag`, `off_color`, `angle`, `locked` |
| `Circle` | `advanced`, `tag`, `off_color`, `angle`, `locked` |
| `Line` | `advanced`, `fill`, `tag`, `on_color`, `off_color`, `locked` |

Two of these are no error, because C-more Micro does not need them. In C-more 9.03, `advanced` turns on the
condition of a shape or a text. A `fill` of False says there that a line has its own color.

The DLLs list some of these settings, but EA1-PGM drops them when it saves the project: `advanced` of a
text, `label.back_effect` of a numeric entry, `tag` of a rectangle, and `angle` of a rectangle and a
circle. Its picture shows a rectangle or a circle that is not turned. So `box(tag=...)`,
`circle(tag=...)` and `line(tag=...)` are errors on a C-more Micro.

Without a tag, a rectangle or a circle has only one color, so `off_color` is an error too. For a shape with
a condition, pycmore writes the color of `on_color` as the second color, as it does for C-more 9.03.

EA1-PGM saves the delays of a button. pycmore refuses them for the reason in "What a press does".

Some values are missing too:

- **Frames:** C-more Micro has eight frames of its own. pycmore uses None, Theme (the default, 1), Line for
  Simple (16) and Button-1 for 3D1 (25), and refuses any other frame. Their numbers depend on the type. For
  a button and a screen button, Theme is 0, Line 1 and Button-1 2, and there is no None. For the other
  types, None is 0, Theme 1, Line 2 and Button-1 3.
- **Fill effects:** EA1-PGM draws the ten effects Mixed1 to Mixed5a as an empty box or as a solid color.
  pycmore refuses them. The other 45 look as their names in EA9 say.
- **Line styles:** EA1-PGM draws the edge of a rectangle or a circle as a solid line. pycmore refuses the
  dashed and the dotted style there. A line can have them.
- **Keypads:** a numeric entry has only the keypad of the system. The two default keypads of pycmore, 11401
  and 11404, become that keypad. pycmore refuses any other one.
- **Style of a numeric entry:** Style 2 uses the function keys of the panel, which is not what it does in
  EA9. pycmore refuses it.

## What a press does, and when an object shows

A wrong number in such a setting could move a machine or hide an alarm. So pycmore writes the setting only
if the files of EA1-PGM show what its numbers mean:

| Setting | What shows the meaning of its numbers |
| --- | --- |
| The action of a button, 0x2673 | `Print.ini` in the program folder has the text that EA1-PGM prints for each number: 0 is Toggle, 1 Momentary On, 2 Momentary Off, 3 Set On and 4 Set Off. The dialog of a push button stores the same numbers. |
| The comparison of a condition, 0x23EB | The dialog of each of the nine types has the list `=`, `<>`, `<`, `>`, `<=` and `>=`. It stores the position of the chosen one, from 0. |
| The screen of a screen button, 0x36A5 | In "EA3-T4CL Example 3", the buttons "Oven 2 Screen", "Oven 3 Screen" and "Oven 4 Screen" have the numbers 2, 3 and 4. |

These are the numbers of EA9. `tests/test_micro_settings.py` compares pycmore with `Print.ini` and with the
lists in the dialogs. That a dialog stores the position comes from its code, in the files `OBJPPG_EATx*.dll`.
No test checks that.

pycmore refuses the press delay and the release delay of a button. The dialog of EA1-PGM has both on a part
that it never shows. The help does not name them, and no sample has one. The lists in that part have the
same times as EA9, but nobody knows whether a panel uses a delay.

## Conditions on a Discrete tag

For a dynamic text with a Discrete tag, the help of EA1-PGM offers only ON or OFF, and no comparison. Nobody
has checked what a panel does with "not equal to 1". So `write_micro` uses the rule of `write_ea9`. It writes
`when("Fault", "!=", 1)` as "equal to 0", which is right in both cases. It refuses a dataclass that compares
a Discrete tag in another way than with `Condition.EQUAL`.

## Errors

A type, a setting or a value that C-more Micro lacks is a `LayoutError` when the block of the screen
closes. The message names the call, its line and the setting. If the theme set the value, the message says
so. `write_micro` checks the same again, for a screen that was made for another panel or without
`pycmore.ea9.build`. It names the screen, the object and the setting. For a setting that C-more Micro lacks,
only this error appears, and not the one of `write_ea9`. For a password, that one would say to set it in
C-more after the import.

`write_micro` also checks these limits:

- A screen has a title of 1 to 32 characters.
- A tag name has at most 40 characters, and a string tag holds at most 40.
- A project has at most 2046 tags in use.
- A screen has at most 255 texts and shapes, and at most 64 objects of the other types.
- Each object lies inside 480 x 272 pixels.
- A font is Arial or one that C-more Micro 4.51 ships: the 13 KOYO fonts and the 8 DSEG fonts.
  C-more Micro does not ship Arial, but most computers have it. `Font` accepts one size for a KOYO
  font, the one that draws it with the pixels in its name.

It does not check the 32 KB of tag memory. The help asks for capital letters in a tag name, but EA1-PGM
keeps small letters, so pycmore accepts them.

## What EA1-PGM did

`tests/test_micro_project_live.py` has the live tests, and `spike/micro/run_screens.py` runs them. The tests
write a list of what each object must look like, next to each picture. We compared each picture with its
list on December 22, 2026.

- EA1-PGM opens, draws and saves a project with each setting that pycmore accepts for the nine types, for a
  CLICK on the serial port and on Ethernet. The saved file has the same settings, except for defaults,
  which EA1-PGM leaves out. In an earlier run, we also opened the saved files again, and the pictures were
  the same.
- The colors, the fonts, the labels, the styles of a rectangle, a circle without a fill and the arrows of a
  line look as they should.
- `fractional_digits` is the number of decimals. With 6 digits and 2 decimals, the picture shows 1234.51.
- The saved file has the comparison and the value of each condition as pycmore wrote them. EA1-PGM leaves
  out "equal" and the value 1, which are the defaults. No picture shows a condition.
- EA1-PGM draws the 22 fonts that `write_micro` accepts, and keeps their names, sizes and flags in the
  saved file. Each KOYO font has the pixels in its name.
- It draws Arial with about 4/3 pixels for each point, which is more than C-more 9.03. The layout
  calculates with the size of C-more 9.03. So on a C-more Micro, a text in Arial is wider than the layout
  expects: about 13 percent at 11 points, the size of the labels, and 3 percent at 22.
- The picture shows a button and a lamp as they are while the bit is on.
- EA1-PGM turns a line around its middle.
- EA1-PGM calculates the edges of the area inside the frame, 0x3772 to 0x3775. pycmore does not write them.
- An import with "Screen Data" and "Tag Name Database" into another project keeps the screens and the tags.
  With the flag 0x10 in the font list, the import turned Arial into KOYO6x8LO. So pycmore writes 0 there.

The runs cannot settle the points in this table, because the picture of the editor does not show them.

| Assumption | What would settle it |
| --- | --- |
| An unsigned number needs no DATATYPE. `Print.ini` has the numbers of the data types, but not the default. In the pictures, only a signed number has a minus sign. | A project in which somebody made a numeric entry for an unsigned tag |
| DATATYPE is that of the display tag, if a numeric entry has one. | A project in which somebody made a numeric entry with a display tag |
| A shape shows its condition without `advanced`. | A project in which somebody set a condition in EA1-PGM, and then a panel |
| A button and a lamp look right while the bit is off. | A panel, or the dialog of the object in EA1-PGM |
| A control on the frame of a `group` works. | A panel |
