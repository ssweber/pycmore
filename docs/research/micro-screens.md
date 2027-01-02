# C-more Micro screens from the same code

A user builds a screen once and writes it for C-more 9.03 or for C-more Micro. This page says how
pycmore does that for the panels EA3-T4CL and EA3-T6CL, in landscape and in portrait. It covers the object
types of the table `TYPES` in `src/pycmore/ea9/_micro.py`. "Where the difference lives" names the functions
that C-more Micro does not have.

The facts about C-more Micro come from the files of EA1-PGM 4.51: the property lists and the dialogs in its
DLLs, `Print.ini`, the installed samples and the help. "What EA1-PGM did" has the results of our runs.

## What the user calls

```python
from pycmore import Device
from pycmore.screens import PANEL_EA3_4IN, Panel, Screen, button, write_micro

plc = Device("click", "PLC")

with Panel(PANEL_EA3_4IN, tags=[plc.tag("PUMP1_START", "C1")]) as hmi:
    with Screen(1, "Pump 1"):
        button("Start", tag="PUMP1_START", role="start")

write_micro("pump.mgp", hmi)
```

The project gets each PLC that the tags name. The first section lists each driver once, after the numbers
of the screens and with the lowest driver first. The word at byte 65 has the lowest driver too. EA1-PGM 4.51
and the EA9 editor 6.80 saved a project with three CLICKs like this.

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
enough in two cases:

- EA1-PGM needs a setting that no EA9 object has. The function must then calculate it.
- The values in an array have other numbers in C-more Micro. The table can translate only a setting with
  one value. If the values are only at other positions, `MicroType.earlier` moves them.

`selector` with `off=` adds a `TriStateSwitch`. An
`.eap9` file has the tags of its second and third button at the positions 1 and 2 of the array. C-more Micro
needs them at 0 and 1, and a `.cmpv` file of C-more 9.03 has them there too. On 2026-12-24, the simulator
of an EA3-T4CL ended at a press on such a button with the tags at 1 and 2. With the tags at 0 and 1, each
press changed the tags as in C-more 9.03.

`text_display` with `on=` and `off=` adds an `IndicatorLight`, so it works on a C-more Micro. The most is 40
characters there, and `MicroType.limits` has that number.

`text_display` with `states=` adds a `MultiStateIndicator`, which EA1-PGM does not have.
`MultiStateIndicator.parts` builds a `StaticText` for each number and one for the label. `IN_PARTS` in `_micro.py` lists the settings that these texts cannot have.

These functions are errors on a C-more Micro: `selector` with a
Discrete tag for each button and without `off=`, `switch`, `slider`, `thumbwheel`,
`alarm_list`, `clock`, `language_button`,
`recipe_table_button`, `Popup`, `valve`, `qr`, `system_button` and
`volume`. A `screen_list` that is always open is an error too.

`brightness` adds an Adjust Contrast. EA1-PGM gives it no label and no frame, so `AdjustContrast.parts` adds a
`StaticText` for the label. `trend` adds a Real Time Graph. It has no legend, so `LineTrendGraph.parts` adds a
`StaticText` for the name of each line.

The function calculates these settings of EA1-PGM:

| Setting | Value |
| --- | --- |
| 0x2778 | The position of a button or an entry among those of its screen, from 1. No EA9 object has it. |
| 0x267D, DATATYPE | The data type of a number, from the type of the tag that the object shows. For EA9, pycmore writes it for an entry and a display. |
| Byte 1 of the screen settings | The page color. For EA9, pycmore draws a text over the whole page instead. |

## Objects that overlap

EA1-PGM has the warning "Overlapping objects may not work on the panel as expected". The help says that
EA1-PGM shows it when the user sends the project to a panel, and that the user can turn it off. In the
AutomationDirect forum, a user of an EA3-T6CL wrote in the thread
[Overlaying indicators](https://community.automationdirect.com/s/question/0D53u000025Wk1pCAC/overlaying-indicators-ea3t6cl)
that an indicator on top covered only some of the objects below it. Another order of the objects had no
effect on the panel. Nobody in the thread found the reason.

Nobody has tried on a panel what the warning means. So `tests/test_simulator_micro_overlaps_live.py` puts objects
on each other in the simulators of C-more Micro 4.51 (EA3-T4CL) and of C-more 9.03 (CM5-T4W). On 2026-12-27, both
gave the results in this table, except for the label of a button. The pictures were taken when the panel had stopped
changing, so they do not show whether something flickers.

| Upper object | Lower object | What changed | What the simulator showed |
|---|---|---|---|
| number, entry, lamp, button, bar | filled box | the values, several times | all of them stay whole |
| the same five | filled box with a condition | the box appears and disappears | all of them stay whole |
| text | number, 1, 3 or 10 pixels under the text | the number | the text stays whole, and hides the lower edge of the number |
| number | lamp | only the lamp | the number stays whole |
| lamp | number or bar | only the lower one | the lamp stays whole |
| lamp with a condition | bar | the lamp disappears and appears | the bar is whole again, and then the lamp |
| button | button, half of it | a press on the shared half | only the upper one works |
| lamp | button or entry | a press on the lamp | the lower one works |
| label of an entry | button | a press on the label | the keypad of the entry opens |
| label of a button | button | a press on the label | on the Micro the upper button works, on the CM5 none does |

On a C-more Micro, a press on the label also worked an `up_down` and a button with a lamp, but not a `selector`.
On the CM5, the label of an `up_down` let the press through to a button below it.

So pycmore builds objects that lie on each other, on each panel. An old project that runs on its panel often has such
places. On a C-more Micro, `Panel` and `write_micro` give one warning for each place. The warning names the objects, says
what is known, and says which object a press works if an operator can press both. A `group` and an object outside it have
one warning together, also if the object lies on several objects of the group. There is no warning in these cases:

- **A shape or a picture that never changes lies behind the others**, also one with a fill. It has no condition and no
  tag, so nothing makes the panel draw it again. The samples of AutomationDirect have rectangles without a fill
  behind push buttons, entries, displays, bar graphs and an analog meter. They also have pictures behind texts, bar
  graphs and buttons, and a picture hides as much as a filled box does. No sample has a filled box there. The
  docstring of `box` says that nobody has tried one on a panel, and how to remove its fill.
- **The lower one is a shape without a fill.** It hides nothing, also if it appears later.
- **The conditions never show both.** Such conditions compare the same tag, as in `when("State", "==", 1)` and
  `when("State", "==", 2)`. On 2026-12-23, EA1-PGM 4.51 opened and saved a project with such objects in one spot,
  and changed nothing.
- **Two objects share only 1 or 2 pixels of their edges.** The samples have more than 40 such places on their screens.

A box with a condition behind other objects has a warning, because the panel must then draw it below objects that are
already there. The simulator did it right.

`write_ea9` warns about objects that no `Panel` block made if the upper one hides something of the lower one. It gives no
warning about a line or a shape without a fill that lies above another object. If the lower object is a shape or a
picture, there is a warning only if a filled box covers half or more of it, and it shows a tag or has a condition.

For a Stop that another object can cover, there is a second warning, as on a CM5 panel.

The page color is the background of the screen. So pycmore needs no text over the whole page, as it does on a CM5.
`group` draws a frame without a fill, as the samples do, and its texts and labels have the colors of the page.

The comparison uses the rectangles of the objects. For a turned line, it uses the smallest upright
rectangle around it.

## Pictures

Section 3 of an `.mgp` file has the pictures in the form of an `.eap9` file: a count, and for each picture its
number, its size and a DIB. Only the end differs. An `.eap9` file has four zero bytes after the last picture, and an
`.mgp` file has nothing. `Format.after_pictures` has the difference.

EA1-PGM has `StaticBitmap`, `DynamicBitmap`, `BitmapButton` and `MultiStateBitmap`. It has no `AnimationBitmap`, which
`picture` uses on a CM5 panel for `visible=`. A `StaticBitmap` obeys a condition in the simulator, and C-more 9.03 drops
the condition of that type. So `picture(file, visible=)` adds a `StaticBitmap` here, and `move_screens` turns one with a
condition into an `AnimationBitmap`.

EA1-PGM leaves out a setting that has its default, as for the other types. These defaults differ from those of
C-more 9.03, so pycmore writes the settings also when they are off:

| Setting | Default of EA1-PGM |
| --- | --- |
| Stretch, keep the shape | True. For a `MultiStateBitmap`, False. |
| Transparent | True |
| Transparent color | White |
| Back color | 255, no color |
| Alignment | The middle |

In a `MultiStateBitmap`, EA1-PGM leaves out the default only in the first item of an array. `MicroType.firsts` has the
values.

The setting NUMBERTYPE of a `MultiStateBitmap` is Bit Number or Image Number in the dialog. Image Number is 1, and
pycmore writes it. Bit Number is 0, and EA1-PGM leaves out the 0. In the simulator, both showed the same picture for
each value from 0 to 6: the one with the value of the tag, and not one for a bit that is on. The reason is in the file.
For the bits 0, 1 and 2, the dialog stores 1, 2 and 4, the numbers of the tag with only that bit on. So pycmore reads
an object with Bit Number as one with Image Number. Nobody has tried it on a panel.

On 2026-12-25, we observed this in the simulator of an EA3-T4CL:

- **Size:** Without both flags, a picture has its own size and is at its alignment. What does not fit is cut off. A
  picture is still stretched if only the flag to stretch is off. So pycmore turns off both.
- **Stretching:** The simulator copies or leaves out whole pixels, also when it makes a picture smaller. So pycmore
  reduces a picture itself. With the shape kept, the size is rounded, not cut as in C-more 9.03.
- **Transparent color:** Only the exact color is clear. A pixel of the color (250, 4, 250) stayed visible with the
  transparent color (255, 0, 255).
- **Colors:** The simulator shows 5 bits of each part of a color.
- **Frame:** The room for the picture is the rectangle without the frame and the label. There is no groove inside the
  frame, as C-more 9.03 has it for a `DynamicBitmap`.
- **States:** A `DynamicBitmap` and a `BitmapButton` changed with the bit. A state without a picture showed only its
  back color. For a value without a picture, a `MultiStateBitmap` showed nothing, the last picture or a small text
  such as "BITMAP 6", as `other_value` says.
- **Order of the numbers:** A `MultiStateBitmap` with the numbers 3 and 1 showed the right picture for each. If a
  number was there twice, the first picture showed, for example that of the first 3 in 3, 1 and 3. A picture and a
  `MultiStateIndicator` did the same in the simulator of a CM5-T4W. So `write_script` keeps the first one.
- **Missing settings:** On a green page, the white pixels of an object without any of these settings showed the page.

`tests/test_simulator_micro_pictures_live.py` compares the pictures with the preview in the simulators of an EA3-T4CL
and an EA3-T6CL. It does the same for the screens of the EA3-T4CL after `move_screens`, in the simulator of a CM5-T4W.

EA1-PGM calculates the sizes ONBMPSIZE, OFFBMPSIZE and BMPSIZEARRAY. The dialog of a `MultiStateBitmap` also saves the
size of the object in 0xB74C and 0xB74D. EA1-PGM changes both to 0 when it opens the project and saves it again.
pycmore reads none of these. In BMPBACKEFFECTARRAY of a `MultiStateBitmap`, the dialog saves 0. Without that array,
EA1-PGM sometimes saved other numbers, such as 34072, so pycmore writes the zeros. The other
numbers changed nothing in the simulator. When EA1-PGM saves the project again, it keeps these zeros, but leaves out
the one for the first picture.

pycmore refuses more than 17 pictures in a `MultiStateBitmap`, because the dialog of EA1-PGM offers 17: "Default" and
the bits 0 to 15. The page `help\EATxMultiStateBitmap.htm` in the program folder of C-more Micro names 16 as the most,
but EA1-PGM opened and saved an object with 17 pictures. In the simulator of an EA3-T4CL, the object showed the
right picture for the first, the 16th and the last value. Nobody has tried an object with more.

The help of EA1-PGM has the error GUI-164, "Project file size is too large". It names no size, so pycmore gives no
warning.

`write_script` saves each picture as a PNG with a number in its name, such as `line3_picture_1.png`. It does not use the
name of the object. `picture` keeps the shape of a file and fills the object with it. A picture that has another place or
shape in its object gets a file in the size of the object, with clear pixels around it.

## Settings that you cannot use

| Type | Fields that you cannot set for C-more Micro |
| --- | --- |
| `PushButton` | `on.back_blink`, `off.back_blink`, `label.back_effect`, `press_delay`, `press_delay_seconds`, `release_delay`, `release_delay_seconds`, `sound`, `password`, `locked` |
| `IndicatorButton` | `on.back_blink`, `off.back_blink`, `label.back_effect`, `press_delay`, `press_delay_seconds`, `release_delay`, `release_delay_seconds`, `sound`, `password`, `locked` |
| `IndicatorLight` | `on.back_blink`, `off.back_blink`, `label.back_effect`, `locked` |
| `GraphicIndicatorLight` | `label.back_effect`, `locked` |
| `IncDecValue` | `rollover`, `password`, `locked` |
| `RadioButton` | `press_delay`, `press_delay_seconds`, `sound`, `password`, `locked` |
| `TriStateSwitch` | `press_delay`, `press_delay_seconds`, `sound`, `password`, `locked` |
| `NumericEntry` | `value.back_blink`, `label.back_effect`, `use_display_tag`, `display_tag`, all of `scaling`, all of `focus`, all of `notification`, `password`, `locked` |
| `NumericDisplay` | `value.back_blink`, `label.back_effect`, all of `scaling`, `locked` |
| `ChangeScreen` | `content.back_blink`, `locked` |
| `ScreenSelector` | `object_style`, `button_columns`, `button_rows`, `button_order`, `next_page`, `previous_page`, `rollover`, all of `on`, all of `off`, `locked` |
| `AdjustContrast` | `frame`, `value.text_blink`, `value.back_effect`, `value.back_blink`, `password`, `locked` |
| `BarMeter` | `frame`, `bar_effect`, `bar_blink`, `track_blink`, `back_blink`, `start_angle`, `sweep`, `bar_width`, all of `bipolar`, `divisions.font`, all of `display`, `label.back_effect`, all of `scaling`, `locked` |
| `AnalogMeter` | `object_style`, `needle_style`, `fill_effect`, `divisions.font`, all of `display`, `label.back_effect`, all of `scaling`, `low_low.tag`, `low.tag`, `high.tag`, `high_high.tag`, `locked` |
| `LineTrendGraph` | `frame`, `line_styles`, `point_styles`, `hide_lines`, `stored_points`, `times`, `time_format`, `date_format`, all of `buttons`, `record_by_tag`, `record_tag`, `clear_by_tag`, `clear_tag`, `back_color`, `grid_color`, `number_color`, `locked` |
| `LookupText` | `label.back_effect`, `locked` |
| `TextEntry` | `label.back_effect`, all of `focus`, `locked` |
| `DynamicText` | `label.back_effect`, `locked` |
| `Recipe` | `use_load_tag`, `load_tag`, `content.back_blink`, `label.back_effect`, all of `notification`, `password`, `locked` |
| `StaticBitmap` | `angle`, `drawn_width`, `drawn_height`, `locked` |
| `DynamicBitmap` | `locked` |
| `BitmapButton` | `label.back_effect`, `press_delay`, `press_delay_seconds`, `release_delay`, `release_delay_seconds`, `sound`, `password`, `locked` |
| `MultiStateBitmap` | `locked` |
| `StaticText` | `advanced`, `transparent`, `content.text_blink`, `content.back_blink`, `locked` |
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

A call refuses the settings that make a text or its back color blink. EA1-PGM keeps them if a file has them, and the
DLLs list them. But its dialogs hide the check box, its help names no blinking text, and its simulator showed every
text without blinking for 15 seconds. That was so for twelve types, such as `PushButton`, `NumericDisplay` and `Recipe`.
`read_micro` and `write_micro` keep the values of an old project. `move_screens` turns each blink off.

Some values are missing too:

- **Frames:** C-more Micro has eight frames of its own. pycmore uses five of them:

  | Name in pycmore | Frame of EA9 | Frame of EA1-PGM | Number | Number for a button |
  | --- | --- | --- | --- | --- |
  | `none` | None (0) | None | 0 | |
  | `default` | Default (1) | Theme | 1 | 0 |
  | `simple` | Simple (16) | Line | 2 | 1 |
  | `raised` | 3D1 (25) | Button-2 | 4 | 3 |
  | `double` | 3D3 (18) | Button-3 | 5 | 4 |

  A button and a screen button cannot have the frame None. `write_micro` refuses it there, and refuses the
  14 other frames of EA9 on every object. The functions of `pycmore.ea9.build` give the nearest frame of
  these five and warn. We compared pictures of C-more 9.03 and EA1-PGM 4.51 to choose the nearest frame.
- **Fill effects:** EA1-PGM draws the ten effects Mixed1 to Mixed5a as an empty box or as a solid color.
  pycmore refuses them. Of the other 45, the 22 with an `a`, such as `horizontal_1a`, go to white in EA9. EA1-PGM and
  its simulator draw them as dark as the ones without an `a`, and its dialog does not offer them. pycmore refuses them
  too, and its message names the dark effect. `read_micro` reads a light effect as the dark one and lists it in `losses`.
- **Line styles:** EA1-PGM draws the edge of a rectangle or a circle as a solid line. pycmore refuses the
  dashed and the dotted style there. A line can have them.
- **Keypads:** a numeric entry has only the keypad of the system. The two default keypads of pycmore, 11401
  and 11404, become that keypad. pycmore refuses any other one.
- **Style of a numeric entry and of a text entry:** Style 2 uses the function keys of the panel, which is not what it does in
  EA9. pycmore refuses it.

## What a press does, and when an object shows

A wrong number in such a setting could move a machine or hide an alarm. So pycmore writes the setting only
if the files of EA1-PGM show what its numbers mean:

| Setting | What shows the meaning of its numbers |
| --- | --- |
| The action of a button, 0x2673 | `Print.ini` in the program folder has the text that EA1-PGM prints for each number: 0 is Toggle, 1 Momentary On, 2 Momentary Off, 3 Set On and 4 Set Off. The dialog of a push button stores the same numbers. |
| The comparison of a condition, 0x23EB | The dialogs of nine types that we opened have the list `=`, `<>`, `<`, `>`, `<=` and `>=`. EA1-PGM stores the position of the chosen one, from 0. |
| The screen of a screen button, 0x36A5 | In "EA3-T4CL Example 3", the buttons "Oven 2 Screen", "Oven 3 Screen" and "Oven 4 Screen" have the numbers 2, 3 and 4. |

These are the numbers of EA9. `tests/test_micro_settings.py` compares pycmore with `Print.ini` and with the
lists in the dialogs. That a dialog stores the position comes from its code, in the files `OBJPPG_EATx*.dll`.
No test checks that.

pycmore refuses the press delay and the release delay of a button. The dialog of EA1-PGM has both on a part
that it never shows. The help does not name them, and no sample has one. The lists in that part have the
same times as EA9, but nobody knows whether a panel uses a delay.

### Up and down buttons

EA9 has a tag that the buttons read and one that they write. The dialog of EA1-PGM shows only one, READTAG. On
2026-12-24, a press in the simulator of an EA3-T4CL changed READTAG, also when WRITETAG was another tag. So pycmore
writes only READTAG, and refuses an object with two different tags. `read_micro` puts the tag in both fields.

C-more Micro has no `rollover`. In the same run, the number stopped at both ends of the six integer types.
The number also stopped at the limits, and at the limit itself if a whole step did not fit. That was so for each
type of tag, and with `data_type` `"hex"` and `"octal"`. If the number was below the lower limit, a press on the
button that adds set the lower limit. Nobody has looked at that case in C-more 9.03. Nobody has tried the button
that subtracts there, or a number above the upper limit.

So a `rollover` of False is right, and pycmore writes nothing for it. True is an error. None is one too, because
C-more 9.03 then goes on at the other end.

A `step` of 0.1 changed a floating-point tag by 0.1. Nobody has tried where such a number stops without limits.
While the operator held a button, the number changed again and again.

A project can have a text on an `up_down` with two buttons. In the simulator, the object looked the same with and
without the text, so `read_micro` drops it with a note. On one button without a text, C-more Micro draws "Up Button",
also if the button subtracts. So `up_down` gives a warning.

If a file has no DATATYPE, `read_micro` leaves the field `data_type` empty, and `write_micro` writes the type of the
tag. EA1-PGM never asks for that type. It saved an object without DATATYPE for each of the seven types of number. On
2026-12-31, we ran the live tests of `up_down` in the simulator of an EA3-T4CL without DATATYPE. The numbers after each
press were the same as with it.

### Selectors

A selector without `off=` can have one tag with an integer, or a Discrete tag for each button. The dialog of EA1-PGM
has this choice, but does not show it. In the simulator, a press on a button with a Discrete tag changed nothing
when the tags were at the positions 0 to 2 of the array. At 1 to 3, the simulator ended at the first press. So pycmore
refuses Discrete tags there. With one integer tag, each button wrote its own bit and lit up: 15 buttons
on a Signed_int_16, and 16 on an Unsigned_int_16, a Signed_int_32 and an Unsigned_int_32.

### Recipe buttons

A recipe button of C-more Micro holds its tags and values in the object, as one of C-more 9.03 does. The arrays have
the same IDs and the same numbers for the data types. On December 24, 2026, a press in the simulator of an EA3-T4CL
wrote the right number to a Discrete tag and to a tag of each of the seven data types for numbers. For the whole
numbers, these were the lowest or the highest number of the type. A press also wrote a text to each of two
Ascii_String tags for 20 characters. Then another button wrote a shorter text to one of them, and nothing of the longer
text was left. A text entry of C-more Micro showed the texts.

EA1-PGM leaves out a 0 and the data type 0 when it saves. In the simulator, a press wrote 0 to a tag without a
number. So `read_micro` puts the 0 back.

A value can also come from another tag. `SourceSelect` (0xA57B) is then 1, and `SrcTagArray` (0xB095) has that tag.
Both IDs and the 1 are the same as in C-more 9.03. On the same day, a press in the simulator copied a value of each of
the nine data types right, if both tags had the same type. It also copied an unsigned and a BCD number from a
tag with 16 bits to one with 32 bits. **For a signed number, it did not extend the sign:** -5 became 65531. C-more
9.03 wrote -5 there. In the other direction, both programs wrote only the lowest 16 bits. A text of 12 characters
in a tag for 8 lost its last four. So `recipe_button` refuses each copy that was wrong.

If a row that copies has a number too, or a row with a fixed value has a source tag, `read_micro` drops the one that
the row does not use and adds a note.

pycmore refuses a data type that does not fit the tag, such as BCD for an unsigned tag. A hexadecimal and an
octal value wrote the same number as a decimal one, so `write_micro` writes them as decimal ones.

### The text of a tag

`text_entry` writes the type TextEntry, and `text_display` writes DynamicText. In both, the tag is StringTag (0x3075).
These facts come from the simulator of an EA3-T4CL on December 24, 2026:

- Both showed a text only in a KOYO font. In Arial and in DSEG14 Classic they were empty. EA1-PGM leaves out
  KOYO6x8LO when it saves, so that is the font of an object without one.
- An object that is lower than a line and its frame is empty. A long text continues on the next line.
  [Messages](#messages) has the heights.
- A press on a text entry opens a keypad with the letters A to Z, the digits, a space and CAP for small letters. It
  takes no more characters than the tag holds. ENT with an empty field empties the tag, and ESC changes nothing.
- With `byte_swap`, an entry and a display swap each pair of characters.

EA1-PGM has a password for a text entry (0x141B). pycmore cannot set its group, so `password=True` is an error.

The first section of a project has a number after the list of protocols. It was 13820 in each project without an
object in a KOYO font, 33316 with KOYO16x32LO, and 50332 with KOYO6x6LO and KOYO8x16LO. pycmore writes 13820, and EA1-PGM wrote the
other numbers when it saved. `read_micro` does not report it.

A DynamicText shows its text only while its trigger is true. Without a trigger it showed two wrong characters. C-more
Micro has no tag like SYS Bit On, which is always on. So pycmore uses the system tag SYS GO TO SETUP MENU with the state
OFF (0x3074 is 30002, and 0x26A0 is 0). While that tag is on, the box is empty. When a button turned it on, the simulator
showed the setup menu and no screen. Nobody has checked on a panel whether the tag is off again after the operator
leaves the menu, or what happens if SYS DISABLE SYSTEM SCREEN (30001) blocks the menu. In both cases, the screen could
show empty boxes. EA1-PGM keeps both settings when it saves.

`MICRO_FIXED` of the class has this pair. It is not the pair of EA9, where 30001 is SYS Bit On.

A text display of an old project can have another trigger, so that its text shows only at times. `read_micro` then
puts the trigger into `extra`, and `losses` names the tag and the condition. `write_micro` and `move_screens` refuse the
object. To keep the condition, set `visibility` in place of the trigger:

```python
from dataclasses import replace

from pycmore.ea9._schema import Condition
from pycmore.ea9.objects import Visibility

# The loss said visible=when('Run', '==', 1).
condition = Visibility(True, "Run", Condition.EQUAL, 1)
display = replace(display, extra=(), visibility=condition)
```

`extra=()` also drops any other setting without a field. With a trigger, the frame stays and only the text goes. With
`visibility`, the whole object goes. If the object already has a condition, let the PLC write one bit for both.

A text display without any trigger gets the one that always shows, and a note in `losses`.

In an old project, the tag can hold more characters than the object shows. `write_micro` refuses that without
`longest_text`, so `read_micro` sets it to the number of characters that fit, and `losses` has a note.

### Labels with several lines

These facts come from about 500 objects in the simulator of an EA3-T4CL on December 27 and 28, 2026. A label of one line
takes that line. For *n* lines, two or more, EA1-PGM gives the label this many lines, with *H* for the height of the
object and *L* for the height of a line of the label:

`lines = min(9n - 8, (H - rest) // L - 1)`

- *rest* is 0 for a `bar` and 4 for the other types, in every frame. Nobody has measured a `picture` or a `picture_button`.
- Nobody has measured a `trend` either. pycmore assumes that its label takes only its own lines.
- pycmore writes the label of a `brightness` and of a `text_display` with `states=` as a text of its own. The height of
  that text does not follow the height of the object.
- Below `(n + 1) * L + rest`, the last lines of the label are not there.
- The most lines, `9n - 8`, was seen for *n* = 2 and 3. For more lines it is an assumption.
- A `gauge` gives a label only its own lines. Below a height of `(n + 1) * L` and up to 10 pixels for the frame, the last
  one is missing. pycmore does not know that.
- In C-more 9.03, a label of two lines took only its two lines, also in a high object.

### Bars and gauges

The facts here come from the simulator of an EA3-T4CL on 2026-12-24 and 2026-12-25. No panel has shown them.

EA1-PGM calls a `bar` BarGraph and a `gauge` AnalogMeter. Both were right for all seven types of a number tag, also
with a negative low limit. Below the low limit, a bar was empty and a needle stopped at the low end. Above the high
limit, the bar was full and the needle stopped at the high end.

| | `bar` | `gauge` |
|---|---|---|
| Direction | 0x2674: 0 up, 1 down, 2 right, 3 left. There is no ring. | 0x2674 chooses one of eight arcs. `_ARCS` in `_micro.py` lists them. 0x2698 swaps the two ends. |
| Colors | 0x30EB is the bar and 0x30EA the track. In EA9, that is 0x30D1 and 0x30D0, which changed nothing here. | As in EA9. |
| Limits | They count with and without 0x1353 (Range). | As in EA9. |
| Frame | None | As in the other types. |
| Not there | A ring, digits, scaling, a start in the middle and blinking | Digits, scaling, other arcs and the wide needle |

The numbers of a scale always have the font KOYO6x8LO, and C-more Micro shows them in full, without an exponent. For a
tag that holds whole numbers, they never have a point, and C-more Micro rounds them. So `decimals=1` with such a tag
is an error, unless `divisions.tick_numbers` is False. For a Floating_PT_32 tag, the scale has the decimals of 0x26F9
(bar) or 0x3694 (gauge). The default is 2.

With the defaults of EA1-PGM, a bar has 2 large divisions from 0 to 9999, so the number in the middle is 4999.5. Old
projects have such scales. So for a C-more Micro, a rounded number is only a warning. For a CM5, `write_ea9` refuses it.
`move_screens` leaves out `divisions.major` of such a scale, with a note, and pycmore chooses other divisions.

A number of a gauge stands fully beside the end of its mark. If the mark is upright, the number is centered above or
below it. Pictures of EA1-PGM show this for three arcs: a quarter at the bottom, a quarter on the right and a half on the
right. For the other arcs, pycmore assumes it. In the picture of the half circle, the first and the last number were not
centered. EA1-PGM moved them to the right, so that they stay in the object. The preview does not move them.

A bar or a gauge without a fill (0x30C9 is 255) was black, so pycmore refuses that color.

A bar on a C-more Micro can have a target line. A CM5 has none, so `move_screens` lists these settings as lost. On
December 27, 2026, the simulator of an EA3-T4CL showed what they do:

| Setting | `settings=` | Effect | Default |
| --- | --- | --- | --- |
| 0x1781 | `target.enabled` | Turns the line on. | Off |
| 0x2791 | `target.source` | 0 is the value, 1 is the tag. | 0 |
| 0x5782 | `target.value` | The value. EA1-PGM removes it if the source is 1. | 0 |
| 0x309B | `target.tag` | The tag. With source 0, it changed nothing. | |
| 0x30D6 | `target.color` | The color of the line, which is 1 pixel thick. | 0 |
| 0x1783 | `target.colors_above` | Turns on the next two. Without 0x1781, it changed nothing. | Off |
| 0x30EC | `target.bar_color` | The whole bar has it while the number is more than the target. | 24 |
| 0x30ED | `target.track_color` | The track has it at the same time. | 15 |

- If the number was equal to the target, the bar had its usual colors.
- A target outside the range had no line. The two colors still followed the target.
- The bar compares the raw values of the two tags. It was right for two tags of one type, and for any two of the types
  Signed_int_16, Unsigned_int_16, Signed_int_32 and Unsigned_int_32. For a Signed_int_16 bar, a BCD tag that holds 50
  gave a line at 80. A Floating_PT_32 bar with a tag of another type had no line. `write_micro` refuses these pairs.

0x1784 is "Outline" in the help of EA1-PGM. If it was off, a bar without divisions had no line around it. A bar with
divisions always had one. pycmore has no field for it.

0x11FC is InnerLine in EA1-PGM. If it is off, a number or a `text_lookup` has no line around the value inside its frame.
It is on by default. pycmore has no field for it, and an exact script names the objects that had it off.

0x16B7 is DrawFix, "Fix Horizontal or Vertical" in the dialog of a line. A line with it looked the same as one without
it.

A gauge without the settings of its bands showed all four, so `write_micro` always writes which ones are on. A band
with a tag began at the number of its own value, and the tag changed nothing. So pycmore refuses the source `tag`.

EA1-PGM leaves out these values when it saves, so they are its defaults: a flag of a gauge or of a scale that is on, 3
small divisions of a gauge, and the scale color 0. It adds the center of a gauge (0x377B and 0x377C) and its radius
(0x377D). `write_micro` leaves those three out, and the simulator showed the gauge at the right place without them.

### Drawings of a lamp

EA1-PGM calls a `lamp` with a drawing GraphicIndicatorLight. The program folder has the drawings, in
`GraphicIndicatorLight/Image`. `GraphicIndicatorLight.ini` beside it lists them: a section for each style, and in it a
line for each size with two files. The project has only the number of the style (0x2674). `Drawing` in `_drawings.py` has a word for each of
the 40 styles. The simulator of an EA3-T4CL showed these facts on 2026-12-25:

- While the tag is on, the panel shows the first file of the line. For the lock, that is the closed one.
- The styles 0 to 9 are black on white. The styles 100 to 129 have colors, and the page shows where their file is
  magenta. With a frame or a label, the panel fills the area around each drawing with white.
- The shorter side of the space inside the frame and the label decides the size. C-more takes the largest file that is
  not larger than it, or the smallest file if all are larger. It draws the file pixel by pixel in the middle, and
  cuts off what does not fit.
- C-more scales a drawing only if the space differs from the file by 8 pixels or more, and the next larger file is
  at least 20 pixels larger or does not exist. So the largest lock, 32 pixels, stays small in a space of 39 pixels and fills one
  of 40. `chosen_size` has this rule, and `tests/test_micro_drawings.py` has the sizes that we saw. The squares, 110 to 119,
  always fill the space.
- Without the setting for the frame, the object has no frame. Without the style, it has the style 0.
- The texts for on and off, their colors, fonts and blinking, the back color (0x30C9), the fill effect of
  the label and 0x11FA changed nothing. So
  `write_micro` leaves them out, and `read_micro` drops them.

A CM5 has no such object. For it, `GraphicIndicatorLight.parts` returns a `DynamicBitmap` with the two largest files, and
a `StaticText` for the label. `lamp` and `move_screens` use both. The layout checks them too: `part_areas` gives it their rectangles
before the objects exist. In a `stack`, each drawing has a white area around it, so that it hides the ones below. The black files have only 32 to 51 pixels, so
pycmore first makes each pixel a square of pixels, up to at least 240. Then C-more 9.03 only reduces the picture. The
simulator of a CM5-T4W showed the right drawing for on and off on 2026-12-25, for screens built for a CM5 and for screens moved from
an EA3-T4CL.

EA1-PGM stores no drawing in the project that it saves. `drawings.mgp` holds none, compared with all 526 files of the
program folder.

### The list of screens and the brightness

On 2026-12-26, these facts came from EA1-PGM 4.51 and the simulators of an EA3-T4CL and a CM5-T4W. No panel has shown
them.

- The simulator draws a Screen Selector with a button for each screen as a black area, and a press on it opens the list
  over the whole panel. So `write_micro` refuses that type.
- The open list has the title "Screen Selector", rows of 32 pixels, and keys for up, down, ESC and ENT. The top row is
  marked at first. A tap on another row marks that row. ENT or a tap on the marked row shows its screen. ESC closes
  the list.
- The rows are in the order of the screen numbers, whatever the order of `to=` is. C-more keeps the order of `to=`. So
  `move_screens` sorts the screens.
- EA1-PGM leaves out the defaults: all screens, the type with one button, and number and name in each row. For all
  screens, it also saves the number of each one.
- An Adjust Contrast shows its number in a box that is 2 pixels higher than the font. The number was 16 at the start,
  and the arrows changed it to 15 and back. With Arial, the simulator shows no number. So pycmore accepts only a KOYO
  font for it. After a move to a CM5, the font is Arial.
- EA1-PGM leaves out the font KOYO6x8LO of an Adjust Contrast when it saves, as it does for the entries. An object
  without a back color was light gray, color 12, in the simulator of an EA3-T6CL.
- The function keys of that simulator worked for objects with several buttons. 0x276D pressed the up arrow of an
  Inc/Dec Value and of an Adjust Contrast, and 0x2771 pressed the down arrow. For a Radio Button and for a Tri State
  Switch, 0x276D, 0x2771 and 0x2793 pressed the buttons 1, 2 and 3.
- The manual gives the brightness of the color panels as 1 to 16. The help of the object speaks only of the contrast
  of the monochrome panels.

### Trends

On 2026-12-26, these facts came from EA1-PGM 4.51 and the simulator of an EA3-T4CL. No panel has shown them. EA1-PGM
calls the type Real Time Graph, and its name in the file is `LineGraph`.

- **What it remembers:** nothing. The graph is empty each time that its screen opens. The help says the same. The first
  point is at the left edge. It has the number of the tag when the screen opened, also with a trigger tag. The line
  begins at the second point. In a full graph, the newest point is at the right edge.
- **How long it is:** `points - 1` intervals. A graph has 4 to 24 points. The dialog accepts an interval up to 32767.
- **The interval:** in the simulator, each interval lasted 1.2 times as long as its number says. For 1, 2, 10, 30 and
  60 seconds, it lasted 1.2, 2.4, 12, 36 and 72 seconds. pycmore writes the number without a correction, because nobody
  has measured a panel.
- **The dialog:** a graph from the dialog of EA1-PGM has the same interval, unit and points in the file as one from
  pycmore. In the simulator, on one screen, both got every point at the same time: every 12.0 seconds for an interval of
  10. So the factor of 1.2 does not come from the file of pycmore.
- **The range:** a line stays at the edge while its number is past a limit. On a CM5, it leaves the graph. EA1-PGM has a
  switch that it calls Dynamic Range (0x1353). With the switch on, the ends of the scale come from two tags
  (0x3078 and 0x3079). Without those tags, the simulator then draws the axes and no line. pycmore does not write
  the switch.
- **The numbers of the scale:** with the data type 2, for floating point, they were right for each type of tag. With the
  data type for unsigned numbers, the scale showed 7196 for -100. So pycmore always writes 2.
- **What has no effect:** `line_styles`, `point_styles`, the names of the lines, the buttons Stop and Clear, and the
  number of readings for an average (0x235D). EA1-PGM saves them all. A graph from its dialog has one stored point (0x335B) more
  than `points`, and pycmore writes the same.
- **Colors:** `chart_color` fills the whole object. The axes, the grid and the numbers of the scale have `axis_color`.
- **Titles:** the title of the vertical axis has its letters below each other. The simulator showed no degree sign and no
  micro sign, and it showed a wrong character for the ohm sign. It cuts off a long title.
- **A small graph:** without a label, below 128 x 64 pixels, there is no scale and no title.
- **The defaults that EA1-PGM leaves out:** 10 points, 60 seconds, a range of 0 to 100, 2 decimals, white behind the
  graph, 9 large divisions for the horizontal axis and 2 for the vertical one, and the titles "X Axis" and "Y Axis". The
  color of a line is 16 times the position of the line, from 0.

## Messages

An object of the type LookupText shows the message with the number in its tag. The messages are in the table
`Message` of the project. `write_micro(messages=)` writes them, and `read_micro` returns them as `messages`.

These facts come from the simulator of an EA3-T4CL on December 24, 2026:

- It shows the messages 1 to 255. For 0, for a higher number such as 256 or 257, and for a number without a message,
  it shows an empty object. C-more 9.03 shows an error text for a number without a message, but nothing for 0.
- The tag can be signed, unsigned or BCD, with 16 or 32 bits. With 16 in the tag, each type showed the message 16.
  A BCD tag did not show the message 22, whose number has the same bits. With 65552 in a tag of 32 bits, whose lower
  16 bits are 16, the object was empty.
- It shows the first 128 characters of a text. The help names the same limit.
- `TextSize` is the place of a KOYO font in a list: 6x6, 6x6 bold, 6x8, 8x16, 16x16, 32x16, 32x32, 4x6, 8x32, 8x64,
  16x32, 16x64 and 32x64, from 0. For a larger number, it uses 4x6.
- `TextForeColor` is a color of the palette. `TextBackColor` changes nothing. The object has the background.
- It draws only parts of characters such as é and °, and it leaves out a line break.

On December 28, 2026, the same simulator showed only whole characters of the KOYO fonts:

- If the room was one pixel too low or too narrow for a character, the object was empty. The frame took these pixels from
  the width and from the height: 0 for None, 6 for Line, 9 for Button-2, 10 for Theme and 12 for Button-3.
- A long text went on in the next line, at a space if there was one. A line without room was not there.
- In the simulator of C-more 9.03, a text that was too high for its object lost only its lower part.

`hidden_messages` in `_micro_messages.py` uses these rules for the warnings of `write_micro`.

EA1-PGM 4.51 imported messages with File > Import > Project Data on the same day, with Message Database ticked. A
message whose number the project had already got the number after the highest one, also if both messages were equal.
In a project with the messages 1, 2, 3 and 9, the messages 1, 2 and 3 of the import became 10, 11 and 12, and 4 stayed 4.
EA1-PGM gave no warning. Without the tick, the project kept its own messages and got none.

In another run, EA1-PGM first deleted those four messages in Database > Message Database. The import then kept the
numbers 1 to 4. `devtools/micro_import_screens.py --delete-messages` repeats that run.

## Alarms

The project has 16 alarms, which Setup > Alarm Control Setup shows. `write_micro(alarms=)` writes them, and
`read_micro` returns them as `alarms`. They are not in the database. The second section of the file ends with 16
records in the order of the priority. A record has 12 bytes and then the text, with one byte for each character:

| Bytes | Value |
| --- | --- |
| 0 to 1 | The TagID. |
| 2 | 255 for a number, 0 for the state of a bit. |
| 3 | The state: 255 for ON, 0 for OFF. |
| 4 | The comparison: `==`, `!=`, `<`, `>`, `<=` and `>=`, from 0. |
| 5 | The actions, as a sum: 1 Beep, 2 LED, 4 Backlight, 8 Banner Message. |
| 6 to 7 | The number, without a sign. |
| 8 | The LED, F1 to F5, from 0. |
| 9 | The color: Current, Blue, Red, Purple, Green, Cyan, Yellow and Off, from 0. |
| 10 | 128 plus the second color if the backlight blinks, or else 0. |
| 11 | The length of the text. |

An empty record has 12 zeros. On December 25, 2026, `devtools/micro_alarms.py` typed 16 alarms into the dialog of
EA1-PGM 4.51. The records that EA1-PGM saved are equal to those of `write_micro`, byte for byte. They are in
`tests/fixtures/cmore-micro/v4.51/alarms.mgp`.

The dialog offers only tags of the types Discrete, Unsigned_int_16 and BCD_int_16, and `write_micro` accepts only
these. EA1-PGM counts the uses of a tag by an alarm in `Tag.Ref` only after OK in the Tag Name Database.
`write_micro` counts them at once.

These facts come from the simulator on the same day, that of an EA3-T4CL if nothing else is said:

- An alarm acts while its condition is true. Each comparison acted at the numbers for which it is true, and not at the
  next number. A BCD tag compared the number that the operator reads.
- Of several alarms that are true, only the first one acts, also if it does nothing that an operator sees.
  When it ends, the next one acts.
- Alarms also acted on tags that the dialog does not offer. A Signed_int_16 tag at -5 was equal to 65531, but -7 was not
  greater than 10. An Unsigned_int_32 and a Floating_PT_32 tag at 5 were equal to 5. `write_micro` refuses these tags,
  because no panel has shown the same.
- The backlight multiplies each color of the screen by the color of the alarm. With "Off", all is black. The
  screen still accepts a press.
- The text has the font KOYO 16x32 and blinks, about 0.7 seconds on and 0.7 seconds off. It covers the top 32 pixels
  of the screen. The simulator draws only parts of characters such as é and °.
- On the other panels, the letters are smaller. On an EA3-T6CL, the text covers only the top 16 pixels.
- The simulator window of an EA3-T4CL has no function keys. The window of an EA3-T6CL has them, and the LED of the right
  key blinked in red. Nobody has listened for the beep.

The help of EA1-PGM names a limit of 21 characters for the text. On December 27, 2026, the dialog accepted 53 and
ignored the rest. EA1-PGM opens a project with longer texts. On December 30, 2026, it saved texts of up to 128
characters as they were. Of texts with 129, 130, 200 and 255 characters, it saved the first 129 and then a character with
the code 7, which nobody had typed. The other alarms stayed right. The simulators showed this much of a text:

| Panel | Letters of 16 x 32 pixels | Letters 8 pixels wide | Letters 6 pixels wide | The most |
| --- | --- | --- | --- | --- |
| EA3-T4CL | up to 30 | 31 and more | | 53 |
| EA3-T4CL in portrait | | all | | 34 |
| EA3-T6CL | | up to 40 | 41 and more | 53 |
| EA3-T6CL in portrait | | up to 30 | 31 and more | 40 |

So `write_micro` writes up to 255 characters, the most that the byte for the length can say, and warns if the panel
shows only a part. No panel has shown a text of more than 21 characters.

An import of a project does not bring its alarms along. EA1-PGM imported one with two alarms on the same day,
with Screen Data, Tag Name Database and Message Database ticked. The dialog has no tick for alarms. A project without
alarms got none, and a project with one alarm kept that one.

### New alarms in a saved project

`AlarmFile.with_alarms` in `_alarm_file.py` returns the bytes of an `.mgp` file with other alarms. In the file, only the 16
records change, and with them the lengths and offsets in the header and the checksum. `write_micro_alarms` writes these
bytes over the file. It works like this:

- An alarm that equals one in the file keeps the bytes of its record. So it also keeps a text with `°`, which pycmore
  does not write, and the values of an action that is off.
- It refuses to replace the alarms if it cannot read them all, or if one of them has a TagID that no tag has.
- It checks each new or changed alarm as `write_micro` does. It also refuses an alarm that has a tag from another
  project, or a `Tag`, if the tag with this name has another type or address in the file.
- It warns about each value of an action that is off that the file loses, such as the F4 of an alarm whose LED Blink is
  off.
- It refuses while a C-more Micro shows a window on the desktop of the user, because the next save there would write the
  old alarms again. "The file of an open project" below has the runs. It looks at the start and just before the write.
- If the number of alarms stays the same, each stays in its row. Otherwise they fill the first rows.

`tests/test_micro_alarms.py` takes the 16 alarms out of `alarms.mgp` and puts them back. The result is the file that
EA1-PGM saved, byte for byte.

These facts come from runs of `spike/micro/alarm_file.py` in EA1-PGM 4.51 on December 30, 2026. The project had three
screens, two messages and three alarms, and EA1-PGM had saved it. `tests/test_micro_alarms_live.py` repeats the first
one:

- EA1-PGM opened the file with 16 alarms, with one, with none and with a longer text. It showed them in the Alarm Control
  Setup and saved them. Compared with a save without new alarms, only the records of the alarms differed. The
  screens were equal byte for byte, and so were the rows of all tables. The same held for the alarm of the installed
  sample "Example1", which version 4.40 had saved.
- `Tag.Ref` can stay as it is. EA1-PGM did not change it when it opened and saved the file. OK in the Tag Name Database
  then counted the alarms right. EA1-PGM refused to delete a tag that only an alarm used, also while its `Ref` was 0:
  "BCD WORD is associated with an object. Unable to delete."
- If no tag has the TagID of an alarm, EA1-PGM opens the project without a message. The dialog shows the alarm with the
  tag `[]`. EA1-PGM keeps the record as it is, also after Ok in that dialog.
- An empty row between two alarms stays, also after Ok in the dialog.
- The dialog offers two system tags besides those of the user: `SYS DISABLE SYSTEM SCREEN` and `SYS GO TO SETUP MENU`.
  `write_micro` and `write_micro_alarms` refuse a new or changed alarm with a system tag.
- Bytes 53 to 59 of the second section are a date and a time: the year in two bytes, then the month, the day, the hour, the
  minute and the second. Ok in the Alarm Control Setup sets them, and a save alone does not. `write_micro` and
  `write_micro_alarms` leave them as they are. Nobody knows what reads them.

### The file of an open project

These facts come from runs of the same script on the same day. EA1-PGM had opened the project with File > Open Project.

- The title of the window has the name of the file, and not its folder. No text of a control in the main window had the
  folder, and neither did a file in the working folder.
- EA1-PGM does not keep the file open. Another program can replace it.
- The current folder of the process was the folder of the project after Open Project and Save Project As. An export into
  another folder changed it to that one. So it is only a hint.
- While the project was open, no registry value of EA1-PGM had its path. The key has a list of recent files. Perhaps
  EA1-PGM writes the list when the user closes the program. No run checked that, because the runner ends EA1-PGM.
- Nobody has tested a project that Windows opened after a double-click on the file.
- Nothing outside EA1-PGM showed that the alarms had changed. After Ok in the Alarm Control Setup, the title and the
  database stayed the same, and the button Save Project was enabled before and after.
- The database in the working folder and the files `Scr1.tmp` and so on have the tables and the screens of the file. If
  they differ from those of an `.mgp` file, that file is another one, or the project has changes that are not saved. If
  they are equal, the alarms can still differ. No run changed a screen to see when EA1-PGM writes its `.tmp` file.

This happened when another program replaced the file of the open project, with other alarms:

| What came next | The file then has |
| --- | --- |
| The user closed the project without a change | the alarms from outside. EA1-PGM asked nothing. |
| Save Project As under the same name | the alarms of the open project. EA1-PGM asked only whether to replace the file. |
| Auto Save | the alarms of the open project. EA1-PGM said nothing. |

So a save removes the change without a warning. With Backup Save on, the folder of the backups then had the file from
outside as `auto.bak`. The runner may not send Save Project, so nobody has tested that command.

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
- No object starts left of the panel or above it. An object can extend past the right or the lower edge.
- A font is Arial or one that C-more Micro 4.51 ships: the 13 KOYO fonts and the 8 DSEG fonts.
  C-more Micro does not ship Arial, but most computers have it. `Font` accepts one size for a KOYO
  font, the one that draws it with the pixels in its name.

It does not check the 32 KB of tag memory. The help asks for capital letters in a tag name. EA1-PGM opens and saves a
project with small letters, but its import of a tag CSV makes capitals of them: `Lower Température` became
`LOWER TEMPÉRATURE`. Import Project Data does not match `Pump1` with the tag `PUMP1` of the project. It adds
`Pump1(1)`, and the imported screen uses that tag. So `write_micro` writes every tag name in capitals, and
refuses two tags whose names differ only in capitals. `read_micro` returns the names as they are in the file.

On December 24, 2026, EA1-PGM imported the screens of a script into a copy of the old project, with Screen Data and
Tag Name Database. The project had the same three tags before and after, and the imported screens used them. Their
`Ref`, the count of the uses of a tag, did not change.

On the same day, EA1-PGM deleted the old screens with Screen > Delete Screen. It asked once for each screen, "Are you
sure you want to delete screen?", and gave no other warning. It kept every tag, also one that only an old screen
used. The new screens used the same tags as before, also after we saved and reopened the project. `Ref` did not
change, so the tag of the old screen still had 1 use. Reopening the project did not correct that. Database > Tag Name
Database and OK did. `devtools/micro_delete_screens.py` repeats these steps, and `tests/test_micro_project_live.py`
checks them.

Runs on December 27, 2026 showed what screen numbers do in EA1-PGM:

- **The old numbers.** `devtools/renumber_screens.py` deletes screens, and gives others new numbers with Screen > Rename
  Screen. The dialog changes only the active screen. EA1-PGM changes the target of every button too, also of Back and
  Next. It refuses a number that another screen has, with "Error GUI-016". `tests/test_micro_project_live.py` imports
  screens beside the old ones, deletes the old ones, renames the new ones and compares the buttons.
- **A second import.** After that, EA1-PGM imported the same file again, deleted the renamed screens and renamed the new
  ones. All buttons went to the right screens. No test repeats this run and the next three.
- **The start screen.** The Panel Manager showed the Start Screen Number 1 for a file of `write_micro` that had only
  the screens 101 and 102.
- **The last screen.** After EA1-PGM deleted the only screen of a project, the project had an empty screen 1, "Screen 1".
  An import of the screens 1 and 2 then gave them the numbers 2 and 3. Their buttons still had the numbers 2 and 1.
- **A deleted target.** EA1-PGM deleted screen 2. The buttons to it on the other screens kept the number 2.
- **The PLC of another project.** A file for an EA3-T6CL had the project of an EA3-T4CL as `workspace`. EA1-PGM opened
  and saved it, and the CLICK had the IP address of that project.

The page "Into your project" of the guide also has these claims from the installed help of the three programs. The
topics CM are in the help of C-more 9.03 and of the EA9 editor, and CMM in that of C-more Micro. No run has checked them:

- The panel starts with the screen of the Start Screen Number: "Panel Manager", CM300 and CMM164.
- A transfer overwrites the project on the panel: "Project Transfer", CM350. CMM182 does not say so for C-more Micro.
- "Current Screen" and "Switch to Screen Number" of PLC <-> Panel: CM309, CM325 and CMM212.
- C-more 9.03 calls the object Screen Change: CM004. The others call it Screen Change Pushbutton: CM191 and CMM210.

The menu items are from the menus in the three EXE files, and Home > Panel Manager from a picture of C-more 9.03.

## Reading a project

```python
from pycmore.screens import read_micro, write_micro

old = read_micro("line3.mgp")
for loss in old.losses:
    print(loss)
write_micro(
    "copy.mgp", old.screens, old.tags, messages=old.messages, alarms=old.alarms
)
```

`read_micro` returns the screens as the dataclasses that a user writes by hand, and the tags. It works only
on Windows, because the tags are in a Jet database. `ea9_record` in `_micro.py` reverses the function that
the writer uses, and both work from the same table.

Each setting of the file is in a field, in the `extra` of its object, or in `losses`. A `Loss` is a part of
the file that `write_micro` would not write again. It names the screen, the object and the setting, and
says why:

- **Other types:** an object of a type without a row in the table is a `RawObject`, such as a scroll text.
- **Values without a counterpart:** for example, the frames Button-4 and Display. The field is then None.
- **The frame Button-1:** the object gets `raised`, and `write_micro` writes Button-2.
- **Values that no field can hold:** for example, a number outside the limits of the field, or a setting that
  the file has with two values. The field is None. `extra` has each value, and `write_micro` refuses the object.
  If the file has a setting twice with one value, the field has it. EA1-PGM saves the back effect of an `up_down`
  twice.
- **Settings without an effect:** the tag that an `up_down` writes, and the text of one with two buttons. A bar can
  have scaling, blinking, a start in the middle, and a second color of the bar or of its track. A gauge can have the
  tag of a band. The loss is a note, and `write_micro` writes the object without them.
- **Texts of a tag:** a text display that shows its text only at times. A text display without a trigger, and a tag
  whose text can be too long for its object, are notes. "The text of a tag" has the details.
- **Refused objects:** what `write_micro` refuses of a single object, such as a delay, a font that C-more Micro
  does not ship, or an object that starts left of the panel or above it.
- **Groups:** the objects of a group are on the screen without it.
- **The project:** a panel other than the EA3-T4CL and the EA3-T6CL, another PLC or other settings of the CLICK.
- **Pictures:** a picture that pycmore cannot read. A picture that no object shows is a note.
- **Alarms:** an alarm that `write_micro` refuses, such as one with a longer text, or one whose tag is not in the
  project. The value of an action that is off is a note. If an alarm has a value that pycmore does not know, one loss says that pycmore cannot read the alarms.
- **Messages:** a second language, and a text with the value of a tag.
- **Tags:** a tag for a bit of a word, a row of the database without a value, and the second of two tags with
  one name.

`losses` does not name some settings that say nothing about the project, such as the center of a gauge, which EA1-PGM
calculates. The docstring of `read_micro` lists them.

`ea9_record` sorts the settings of an object before it adds a default. So a value that no field can hold never
becomes the default without a loss.

EA1-PGM leaves out a setting that has its default. The field is then None, which `write_micro` leaves out
too. These fields get the default as their value:

- The screen of a screen button is 1.
- The minimum of an entry whose limits are on is 0.
- `total_digits` of an entry or a display is 3. EA1-PGM left out the 3 of two objects when it saved
  `tests/fixtures/cmore-micro/v4.51/fields.mgp`.
- The keypad of an entry is 11401, which is the default of the field too.
- A selector has 2 buttons.
- An `up_down` adds and subtracts 1.

An `up_down` also gets a `rollover` of False, and in `write_tag` the tag that it reads.

### The limits of a numeric entry

The setting 0x1353 turns the limits of a numeric entry on. It is the box Range in the dialog. If a file
does not have it, the limits are off, even if the file has a maximum. These facts show it:

- The help (topic CMM318) tells how to make the entry of a tutorial. It never sets the box, and its picture
  of the dialog shows the box empty, a minimum of 0 and a maximum of 9999. The installed sample "Tutorial
  CMM318" is that project. Its entry has no 0x1353 and no minimum, and a maximum of 9999.
- The other eight numeric entries of the samples have the same three values.
- EA1-PGM leaves out defaults. When it saved an entry of pycmore with 0x1353 set, it kept the setting. So the
  default is off.

`read_micro` gives such an entry `Range(enabled=False, maximum=9999.0)`, and `write_micro` keeps the limits
off. If the limits are on and the minimum is missing, the minimum is 0. If the maximum is missing, the field
stays None and `write_micro` refuses the entry. `move_screens` uses 65535, the value that EA1-PGM leaves out.

0.4.0 accepted any limits and up to 11 digits if the scaling of a number was on. We wrote such objects with 0.4.0 and
looked at them in the simulator of an EA3-T4CL:

- An entry takes each number of its tag that is between the limits. With 0.5 and 950.5 on a `Signed_int_16` tag, it
  took 1 and 950, and refused 0 and 951. With 0.2 and 0.8 it took nothing.
- The digits of the object count, and not those of the type. With 7 digits and 6 decimals, 32767 in a `Signed_int_16`
  tag showed as 0.032767. With 5 digits and 5 decimals, 32767 showed as .32767, -32768 as -.32768, and 5 as .00005.
- With 11 digits and 3 decimals, 1234567 in a `Floating_PT_32` tag showed as 1234567.000. With 7 digits, it showed as
  4567.000.

So `read_micro` keeps the digits, and rounds the limits to numbers that the tag can hold. The simulators of 9.03 and 6.80
showed the same whole numbers as that of C-more Micro with the same digits.

The files cannot show what a panel does. The help (topic CMM198) says that a panel shows an error for a
number outside the limits if the box is set. In the simulator of an EA3-T4CL, an entry with the box refused such
a number. An entry without it accepted 9999 and -123 in one run. Nobody has tested an entry on a panel.

If the entry has decimals, the simulator compares the number in the tag. With `limits=(0, 100), decimals=1` on a
Signed_int_16 tag, the file has the limits 0 and 1000. The entry accepted 100.0 and refused 100.1. C-more 9.03
does the same, as [ea9-architecture.md](ea9-architecture.md#decimals-and-limits) says. So `numeric_entry`
writes the same limits for both.

### The target of a screen button

The setting 0x26A4 (GOTOSCREEN) says where a screen button goes. `Print.ini` has its numbers: 0 is the
power-up screen, 1 the next screen of the history, 2 the previous screen and 3 another screen. Without the
setting, the button goes to the screen in 0x36A5. Of the 43 screen buttons in the samples, 7 have the number
2 and 4 have the number 0.

A button can also have the setting 0x66A6 (SCREENNAME). No sample has it, so nobody knows whether the name or
the number then decides.

pycmore writes only buttons for a screen by its number. For any GOTOSCREEN but 3, and for a button with
SCREENNAME, `read_micro` leaves `screen` at None and adds a loss that says what the button does. That is so
even if the file also has a number in 0x36A5. `write_micro` refuses the whole button and says to remove it. So
such a button cannot become one for screen 1.

## What the simulator showed

`tests/test_simulator_micro_live.py` uses each type of object in the simulator of an EA3-T4CL. It does the same
on the same project after `move_screens` moved it to a CM5-T4W, in the simulator of C-more 9.03. Both gave the
same results. Nobody has compared them with a panel.

- **Limits and decimals:** `numeric_entry` had limits and one or two decimals on a tag of each of the seven data
  types for numbers. The highest number was accepted. The next one, such as 100.1 above 100.0, was refused. The
  lowest number gave the same result for the two signed types, and for Unsigned_int_16 with `limits=(10, 6000)`.
  For Unsigned_int_32, the BCD types and Floating_PT_32, the lower limit was 0, and no test goes below it.
- **Shown numbers:** a `numeric_display` with the same decimals then showed the number that the operator had
  typed.
- **Unsigned numbers:** pycmore writes no DATATYPE for them. An entry accepted 6000.0 as 60000 in an
  Unsigned_int_16 tag and 30000000.00 as 3000000000 in an Unsigned_int_32 tag. A display showed both without a
  minus sign.
- **Buttons:** each of the five actions changed the tag as its name says, also on the frame of a `group`. A
  `screen_button` found its screen by title and by number.
- **Conditions:** each of the six comparisons showed its object at the right numbers. That was so for a `box`, a
  `circle`, a `line`, a `text`, a `lamp` and a `numeric_display`.
- **States:** a button and a lamp had their texts for off and for on, and the lamp had both colors.
- **Places:** the entries, displays, buttons, lamps, circles, groups and titles of an EA3-T4CL and of an
  EA3-T6CL are at the pixels where the preview draws them. The test cannot see the edges of a `text` or of the
  title of a `group`, because they have the color behind them. It leaves out what the start value hides: the `box`,
  the `line`, one button and one `numeric_display`.
- **Widths:** each text on a button, on a lamp and in the title is within 4 pixels of the width that the preview
  calculates.

Runs on 2026-12-23 also showed these things about C-more itself, and no test repeats them:

- The keypad opens beside the entry. The digits follow the old number, so an operator must press CLR first to
  replace it. After a number outside the limits, a message covers the keypad for some seconds.
- A momentary button that its own bit hides turned the bit off when the finger left.
- If two buttons share a spot and the first one hides, the press did not go on to the button that appeared.
- A hidden button took no touch.
- The simulator rounds each part of a color down to a multiple of 8.

On 2027-01-02, the simulator of an EA3-T4CL showed the word "Stopped" on a `lamp` in KOYO fonts:

- If the room was exactly as wide as the characters, the word stayed on one line. With one pixel less, its last
  letter went to a second line.
- In bold, each character needed one pixel more than the name of the font says. So the word needs 119 pixels in bold
  KOYO16x16LO, and 112 without bold. The run had the fonts KOYO6x8LO, KOYO8x16LO, KOYO16x16LO and KOYO16x32LO.
- A `button` and a `text` in bold KOYO8x16LO and KOYO16x16LO fit the same rule. The run did not find their exact limit.

## Moving a project to a CM5 or an EA9 panel

```python
from pycmore.ea9.move import move_screens
from pycmore.screens import PANEL_7IN, read_micro, write_ea9

old = read_micro("line3.mgp")
new = move_screens(old, PANEL_7IN)
write_ea9("line3.eap9", new.screens, new.tags)
```

`move_screens` in `move.py` makes a project for a CM5 or an EA9 panel from the screens of `read_micro`. The user
gets the old screen in the size of the new panel, with the same tags and functions. If an object or a function
would be lost, `MoveError` lists it. With `allow_loss=True`, the rest moves, and `new.losses` lists what did not.

- **New panel:** any CM5 or EA9 panel that is turned the same way as the old one.
- **Old panel:** only an EA3-T4CL, EA3-T6CL, EA3-T8CL or EA3-T10CL. The file names the type of its
  panel, and `read_micro` puts these four into `model`. Every other panel is refused: the ones with 128 x 64
  pixels, the monochrome ones and the EA1 ones.
- **Places:** both directions get one factor. For a panel of 480 x 272, it is 5/3. The function calculates the
  edges of an object and not its size, so objects that touch still do.
- **Page:** a text without a frame has the color of the page and fills the panel, as in `pycmore.ea9.build`.
- **Themes:** the function uses no theme, no `Style` and no smallest size of a button or a font. The look
  comes from the old project.
- **Texts:** C-more 9.03 cuts a text that does not fit. So each text and label that does not fit, in any
  language, gets a smaller font and a note. The smallest is 6 points. If that does not fit either, the note says
  that C-more cuts the text. Both programs start another line before a word that does not fit. A text may not
  have more lines than it had in EA1-PGM.
- **Smaller panels:** on a panel with fewer pixels than the old one, such as `PANEL_EA9_6IN`, everything gets
  smaller. Each screen that then has a text below 12 points gets a note with the number of such objects and the
  smallest size. `Panel` warns about a font of the theme below the same size.
- **Tags:** each tag keeps its PLC and its address. The user passes `tags=` for another connection, such as a CLICK
  on Ethernet and not on the serial port. The address cells of a PLC that is not a CLICK come from the CM5 project,
  through `workspace=` of `write_ea9`. An object is lost if its tag in `tags=` is internal and was not, or the
  reverse. It is also lost if the tag has another kind of number: float, signed, unsigned or BCD. The same is true if the tag
  has 16 bits instead of 32, because 16 bits do not hold every number. From 16 to 32 bits is a note.
- **Changed screens:** the user can change the screens between `read_micro` and `move_screens`. Each object has
  in `unread` what its fields could not hold. `replace` keeps that, so a copy has it too, and a new name, another
  screen or a second file changes nothing for the object. If the user gives the field another value, that value
  counts and there is no loss. A setting without a field can be in `extra`. The user drops it by removing it
  there. In all other cases, such as to choose the value that the field already has, the user builds a new
  object. It has no loss. The notes about a group and the Tab Index belong to the number of the screen. They are
  missing if that number changes.
- **Notes:** a `Loss` with `note` is no error. It is a changed look, or something to set in C-more.
- **Left out:** an object with a delay or a function key does not move. A `numeric_entry` or a `numeric_display`
  in octal or hexadecimal does not move either, because nobody knows what it would do without the setting.

### The defaults of EA1-PGM

EA1-PGM and C-more 9.03 can have different defaults. So `move_screens` writes a value for each setting that the
file does not have. `_DEFAULTS` in `_micro.py` has these values. To find them, we wrote 1152 objects with every
color, frame, effect and alignment, and with a few values of each number. EA1-PGM 4.51 left out one value of each
setting when it saved them. `tests/test_micro_move_live.py` checks that it leaves out these.

### The settings of a screen

A screen has 11 bytes of settings. We changed byte 2 and looked at the picture of EA1-PGM. Byte 3 is the
second half of the number in our reading, but no run has a background screen above 255.

| Byte | Meaning |
| --- | --- |
| 0 | A bit for each password group that can open the screen. 0 is no password. |
| 1 | The page color |
| 2 and 3 | The number of the background screen |
| 5 | The number of numeric entries |

The help of EA1-PGM 4.51 describes a password only for a screen, in Screen Option (topic CMM131). The settings of
the types that pycmore writes have no password and no interlock.

`devtools/screen_password.py` set the password option of a screen in EA1-PGM 4.51 on December 29 and 30, 2026. Byte 0
was the only byte of the settings that changed, and it had these values:

| Password option | Byte 0 |
| --- | --- |
| Managers | 0x01 |
| Engineers | 0x02 |
| Supervisors | 0x04 |
| Maintenance | 0x08 |
| Shift 1 Operators | 0x10 |
| Shift 2 Operators | 0x20 |
| Shift 3 Operators | 0x40 |
| General | 0x80 |
| All eight groups | 0xFF |
| Off, also after it was on | 0x00 |
| On, without a group | 0x00 |

The table has the groups in the order of the dialog. The EA9 editor 6.80 has the same option and the same groups (topic
CM384 of its help). Other runs on December 30 set each group there and found the same values. C-more 9.03 showed the
same groups after it converted and imported the screens.

The passwords of the groups are not in the screens. The help says that they are a setting of the whole project, under
Setup > Configure Password (topic CMM029). pycmore does not read or write them. The help also says that a user can
rename a group there, with up to 20 characters. No run has renamed one in EA1-PGM.

On December 30, 2026, the simulator of an EA3-T4CL ran a project whose screens `write_micro` had written with
``password=``. `tests/test_simulator_micro_password_live.py` repeats the first five of these steps and the last one. The
runs typed only 1234, a made-up password, for the group Managers. No panel has shown these results.

| Step | Result |
| --- | --- |
| Import the screens into another project, with "Screen Data" | Byte 0 stays, and the password that the other project had for Managers opens the screen |
| Press a `screen_button` for a screen with a password | A keypad asks for the password, and the first screen stays |
| Type the password of Managers, for a screen with the groups Managers and Engineers | The screen opens |
| Go back and press the button again | The keypad asks again |
| Type the password of Managers, for a screen with only the group General | "Invalid password!", and the screen stays closed |
| Press ENT without a number, for a group whose password no run had set | "Invalid password!", and the screen stays closed |
| Choose the screen in the Screen List of the simulator | The keypad asks too |
| Start the simulator, and the start screen has the group Managers | The start screen shows without a password. When a button opens it later, the keypad asks. |

EA1-PGM refuses an empty password with "Please enter a number." In a project of `write_micro`, it accepts the passwords
of the other groups without a change. So each group probably has a password there, which comes from the blank project of
EA1-PGM. No run has read one. A group without a password is not possible in the dialog.

One point is open: whether the keypad asks if the PLC changes the screen.

`write_script` writes the groups of byte 0 as ``password=``, and `move_screens` keeps the byte. `write_ea9` and
`write_micro` warn if a screen of the ``workspace=`` project has groups and the new screen has none. For any other byte
that they do not know, `write_script`, `write_ea9` and `write_micro` say that it may be a password.

`read_micro` keeps the bytes in `Screen.settings` and reports none of them. `write_micro` writes them again.
`move_screens` reports a background screen as a loss, and also every byte other than 0, 1 and 5 that differs from a
blank screen.

### What C-more 9.03 did

On December 23, 2026, C-more 9.03 imported a moved project that EA1-PGM had saved. The tags and their uses were
right, and so were the places, the numbers and the flags of each object. The test cannot read the texts and the fonts
in C-more's files, so we compared those in the pictures. Two things look different:

- C-more 9.03 draws a number in the middle of its object. EA1-PGM draws it at the right, or at the left with
  `TRAILING_SPACES`.
- The frames have the same names but other shapes and shadows.

## What EA1-PGM did

`tests/test_micro_project_live.py` has the live tests, and `devtools/micro_run_screens.py` runs them. The tests
write a list of what each object must look like, next to each picture. We compared each picture with its
list on December 22, 2026.

- EA1-PGM opens, draws and saves a project with each setting that pycmore accepts for each type, for a
  CLICK on the serial port and on Ethernet. The saved file has the same settings, except for defaults,
  which EA1-PGM leaves out. In an earlier run, we also opened the saved files again, and the pictures were
  the same.
- The station of a CLICK on the serial port is in the column `StationNumber` of the table Device. We wrote 5 to
  `Addr` and 7 to `StationNumber` on December 26, 2026, and the Panel Manager showed 7 as "PLC Slave
  Number(1-247)". Nobody has looked at this in C-more 9.03.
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
- EA1-PGM draws a round button or lamp as an ellipse, not as a circle. The ellipse fills the object, or the
  part beside the label with a white area around it. A button has a black line, and a lamp has a black, a
  white and a black one. The text has the room that it has in a rectangle, but EA1-PGM subtracts the same
  number of pixels on each of the four sides: a sixth of the height of the ellipse, rounded down. "Stop" in
  Arial 12 bold needs a button of 50 pixels width at a height of 40, and one of 70 at a height of 100.
- `move_screens` keeps the look, so C-more 9.03 draws a circle in place of the ellipse. The text can need a
  smaller font there.
- EA1-PGM turns a line around its middle.
- EA1-PGM calculates the edges of the area inside the frame, 0x3772 to 0x3775. pycmore does not write them.
- `read_micro` reads both saved files without a loss. The fields differ from the written objects only by
  defaults that EA1-PGM left out, and by the font Arial 9 and the corner 0.25, which it adds to an object
  without them.
- An import with "Screen Data" and "Tag Name Database" into another project keeps the screens and the tags.
  With the flag 0x10 in the font list, the import turned Arial into KOYO6x8LO. So pycmore writes 0 there.

The runs of the editor cannot settle some points, because its picture does not show them. The simulator settled
them, as "What the simulator showed" says. One result is not in that section: a numeric entry with a display tag
showed the tag that it writes, and not the display tag.
