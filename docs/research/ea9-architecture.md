# Write C-more screens through EA9 projects: architecture

Sam chose this route on December 21, 2026, and pycmore uses it. The [layers](#layers) are in the
private package `pycmore.ea9`, and so is the [builder](#a-builder-on-top). The public names are in `pycmore.screens`, and [the guide](../guides/screens.md) shows
how to use them. This page has the design and what we measured in C-more.

## What pycmore does

You describe a panel's screens in Python. pycmore writes an EA9 project file (`.eap9`).
C-more 9.03 opens it and converts it to a CM5 project. EA9 is an older product line, so we
expect its file format to stay as it is.

## What we know

These results are of December 21, 2026. They come from the first scripts, which `pycmore.ea9` has
replaced, and from C-more 9.03.

- The EA9 editor 6.80 installs nine sample projects, which have the layout of version 6.52.
  `tests/test_ea9_samples.py` splits all nine and rebuilds them byte for byte. The checksum is a
  16-bit XOR.
- Every property of the 342 objects in those samples decodes. The samples use 27 object
  types and 149 properties.
- `PPGLIB_Managed.dll` of the EA9 editor names all 149. It names about 1,000 properties.
- `Manage_PropertyList.dll` defines most object types: the label, property ID, type and
  allowed values of each setting.
- An object keeps the values of its flags after its property stream, as one bit for each flag.
  This holds for all 342 objects. If a bit is 0, both editors read the flag as off.
- C-more 9.03 accepted files from Python in which we moved, resized, renamed, retagged,
  reworded and added an object. We compared the objects again after a save and a reopen.
- A script wrote a CLICK project for a 7 inch panel with three pump screens. Each screen has
  a button, a lamp and a numeric entry. C-more 9.03 converted all nine objects with no
  conversion warning. Their positions and tags match what Python wrote.
- The EA9 editor 6.80 saves a different layout from the samples, which are version 6.52. The
  header has 16 section slots instead of 11, and the file ends with a 64-byte signature.
  Both editors open the 6.52 layout, so pycmore writes that one. It never makes a signature.

## Import into an existing project

File > Import > Project Data of C-more 9.03 adds our screens to a CM5 project. The source must be
a `.cmpv`, because C-more refuses an `.eap9` there. So C-more converts our project first.

`devtools/import_screens.py` ran the import on copies of `fixture.cmpv` on December 21, 2026.
Our three screens became screens 2, 3 and 4. The objects of screen 1 and the 19 tags of the
project did not change.

| Tag Name Database | A tag with that name in the project | Result |
| --- | --- | --- |
| Ticked | None | C-more adds the tag with its address |
| Ticked | Same address | C-more uses the tag that is there |
| Ticked | Another address | C-more adds `Pump1_Cmd(1)` with the new address and uses it on the new screen |
| Not ticked | None | C-more adds an internal tag with no address |
| Not ticked | A CLICK tag | C-more adds an internal tag `Pump1_Cmd(1)` with no address |

The project keeps its own messages and alarms if only Screen Data and Tag Name Database are ticked. A
message object and an alarm list then show those. `tests/test_ea9_messages_live.py` compares every
row of the message, event and tag tables before and after such an import.

C-more showed only "Import Completed." in every case. So pycmore must tick Tag Name Database. It
must also compare its tags with the project's before the import, and report each name that has
another address.

C-more gives an imported screen another number if its number is taken. An earlier screen of the
same import can also take it. C-more then changes the targets of our screen buttons too, so each
button still shows the same screen. We checked this on December 21, 2026 with three projects in
which each screen has a button to every screen. The project that we imported into had only a screen 1.

| Our screens | Their numbers after the import | Targets after the import |
| --- | --- | --- |
| 1, 2, 3, 4, 5 | 2, 3, 4, 5, 6 | 2, 3, 4, 5, 6 |
| 1, 2, 5 | 2, 3, 5 | 2, 3, 5 |
| 1, 11, 12, 13 | 2, 11, 12, 13 | 2, 11, 12, 13 |

C-more also changes the numbers in a screen list. We checked this on December 22, 2026: a list of the
screens 1, 2 and 5 had 2, 3 and 5 after the import, and still marked the open screen. The windows of
`Popup` get the new number too. `tests/test_ea9_import_live.py` imports a button, a window and a screen
list twice into a project that has all their numbers.

The EA9 editor 6.80 imports our `.eap9` file without a conversion. It treats the tags as in the first four
rows of the table above. We did not write down what it makes of a tag in the last row. A screen with a taken
number gets the lowest free one, but the editor does not change the buttons, the windows and the screen
lists. The same test file compares each setting of an object of each type after such an import.

On December 27, 2026, `devtools/renumber_screens.py` gave screens new numbers with Screen > Rename Screen, in C-more
9.03 and in the EA9 editor. Both changed the buttons, the windows, the screen lists and the Screen Change actions of the
events too. Both refused a number that another screen had, with "Error GUI-016". No test repeats these runs.

Two more runs were only in the EA9 editor. In one, it deleted the old screens and gave the new ones their numbers. In the
other, it gave one old screen the number 900, deleted the others, imported screens with the old numbers and deleted 900.
All links of the new screens were right. The editor takes a deleted screen out of the screen lists, but a button to it
keeps its number. It shows "Warning GUI-222" if a window has the deleted screen, and deletes it all the same.

A PLC can also change the screen by its number. We did not check what an import means for that.

## Dataclasses are the format

Frozen dataclasses describe the screens, as they do for tags and events. SVG is an output.

| Need | Dataclasses | SVG with hidden text |
| --- | --- | --- |
| Check a tag, a range or an option before writing | Types and validation | Text that we parse and check ourselves |
| Repeat a screen for three pumps | A loop | A template language |
| Nested options and lists | Nested dataclasses | An encoding that we invent |
| See the layout | Needs a preview | Any browser |
| Survive an edit in Inkscape | Does not apply | Hidden data can be lost |

`to_svg(screen, size)` draws a preview for you, for a review or for an agent. A later function
could read positions back from an edited SVG, matched by object name. It would read only
rectangles. The options stay in Python.

```python
def pump(n: int) -> Screen:
    button = PushButton(
        "PB_Pump", Rect(96, 64, 264, 144), tag=f"Pump{n}_Cmd", label=Label(shown=True, text="Pump")
    )
    lamp = IndicatorLight(
        "Lamp_Run", Rect(96, 272, 264, 144), tag=f"Pump{n}_Run",
        on=Caption("Running"), off=Caption("Stopped"),
    )
    speed = NumericEntry(
        "NE_Speed", Rect(440, 272, 264, 144), tag=f"Pump{n}_Speed",
        range=Range(enabled=True, minimum=0, maximum=1800),
    )
    objects = (
        PLANT_LIGHT.style(button, "success"),
        PLANT_LIGHT.style(lamp, "success"),
        PLANT_LIGHT.style(speed, "setpoint"),
    )
    return Screen(n, f"Pump {n}", objects)

# `tags` has a `pycmore.Tag` for each tag name that the screens use.
write_ea9("pumps.eap9", [pump(n) for n in (1, 2, 3)], tags)
```

`write_ea9` raises an error, and writes no file, if a screen uses a tag that `tags` does not have or if an
object starts left of the panel or above it. An object can extend past the right or the lower edge, because
the screens can be for a panel that is larger than the 800 x 480 pixels of the file. `write_ea9` can write
tags only on Windows.

### The CLICK of the file

C-more matches the tags of an import by the number of their device, and it adds a device if
the project has none with that name. So the file needs the CLICK of the target project. Pass
the folder that `pycmore pull` wrote for that project:

```python
write_ea9("pumps.eap9", hmi, workspace="plant")
```

`write_ea9` reads the number and the settings of each PLC, and the cells of each tag, from
`.pycmore/base.json`. The file has only the PLCs that its tags use.

Without a workspace, `DEV001` gets the number 2. Each other PLC gets a number from 66 to 255 that
follows from its name.

## A builder on top

Most people should not type rectangles. The builder turns a layout into the dataclasses
above. Its style follows [bootstack](https://github.com/israel-dryer/bootstack), a Python GUI
library by the author of ttkbootstrap. Sam suggested it.

```python
with Panel(PANEL_7IN, tags=tags) as hmi:
    for n in (1, 2, 3):
        with Screen(n, f"Pump {n}"):
            with row():
                button("Start", tag=f"Pump{n}_Start", role="start")
                lamp("Status", tag=f"Pump{n}_Run", on="RUNNING", off="STOPPED")
            numeric_entry("Speed, rpm", tag=f"Pump{n}_Speed", limits=(0, 1800))

write_ea9("pumps.eap9", hmi)
```

- Nested `with` blocks show the layout, as rungs do in pyrung.
- `row`, `column` and `grid` calculate each rectangle from `gap`, `padding` and the panel size.
- `role="danger"` names a meaning. A theme maps it to colors, fonts and a frame.
- `hmi.screens` has the same `Screen` objects that `screen_from_record` returns. The builder
  never touches the file.
- The builder has no signals or events. A panel's tags do that job.

## Generated bindings

A script in `devtools/` reads the installed DLLs and lists each object type's settings: ID,
type, label, allowed values and group. The list is a draft for the schema rows, the enums and
the dataclasses. We design the public dataclasses by hand, because the editor splits one idea,
such as a label, over several settings. A test checks that each listed setting is either in
the schema or in a list of known gaps.

## Layers

The first five layers read and write a file. Each of them uses only the ones above it in this table.

| Layer | Module in `pycmore/ea9/` | Knows about | Changes when |
| --- | --- | --- | --- |
| 1. Container | `_container.py` | Sections, offsets, checksum | Almost never |
| 2. Records | `_records.py` | Screens, objects and property streams, with no meaning | Almost never |
| 3. Schema | `_schema.py` | The rules of the properties, and the rows that several types share | We learn a kind of value |
| 4. Objects | `kinds/`, `objects.py` | One module for each family of object types, and the screen | We support an object type |
| 5. Project | `project.py` | Tags, fonts, colors, images, the base project | We support a shared resource |

The builder has five more modules:

| Module in `pycmore/ea9/` | What it does |
| --- | --- |
| `_layout.py` | Calculates the rectangles from rows, columns, grids and stacks, and finds overlaps. |
| `_blocks.py` | Has the `with` blocks, such as `row`, and `place`, which adds an object to the open block. |
| `_calls.py` | Has what the functions of the object types share, such as how they read `settings=`. |
| `_grow.py` | Finds the size for `font="grow"`, after the layout has placed the objects. |
| `build.py` | Has `Panel`, `Screen`, `Popup`, `pages` and `group`. It also exports the functions of `kinds/`, such as `button`. |

The builder uses the schema and the objects, and never the container, the records or the project. The modules in
`kinds/` have both the dataclass of a type and its function, so they use `_calls.py` too.

### The schema is data

A row links a Python field to a property.

```python
Prop("tag", 0x3065, TagRef(DISCRETE))
```

One generic encoder and one generic decoder read the rows. Each dataclass has its rows in
`SETTINGS`. To support another setting, you add a row, a dataclass field and a test. You do not
write parsing code. Settings that many objects share are groups of rows with one nested dataclass
each: `Label`, `Visibility`, `Caption`, `Range` and `Scaling`.

### pycmore never drops what it does not know

- The reader puts a property with no row, or with a value that its field cannot hold, into
  the object's `extra`. The writer writes `extra` back.
- The reader returns an object type that has no dataclass as a `RawObject`.
- The writer leaves out a field that is None and a flag that is False. The editor then uses
  its default.

So pycmore can read a screen with settings that it does not know, and they survive an edit.

### A missing setting has its default

The EA9 editor leaves a setting out of the file if it has its default, and C-more then uses that default. For a new
object, `write_ea9` can choose another value, such as ten digits for a Signed_int_32 tag where the default is five. So
`with_defaults` in `src/pycmore/ea9/_ea9_defaults.py` puts the default into the field of each object that `read_ea9`
reads, if `write_ea9` would write another value. The `choices` of a type name the settings for which `write_ea9` chooses
one. `tests/test_ea9_sweep.py` checks this for each setting whose default is known. An object can have a problem, so `with_defaults` never calls
`fitted`, which needs a valid one.

The tables of that file have these defaults, except those that `read_micro` needs too: the texts of buttons and the
zeros of a recipe are in `src/pycmore/ea9/_micro.py`. `devtools/ea9_settings.json` has none, because the tool
that writes it finds no defaults in the DLLs. The values come from projects that the editor 6.80 opened and saved. Keep
them apart from what the dialog stores in a new object, such as the keypad 11001 of an entry. If a type has a setting
without a default in the tables, `tests/test_ea9_read.py` asks for the default or for a reason.

### An old object keeps its look

`problems` refuses some objects because the numbers next to the divisions are wrong, such as a bar with five digits for
the limits 0 to 100000. An old project can have such a bar, and the operator knows how it looks. So `problems` leaves these
faults out if `read_ea9` made the object (`is_from_ea9`), and `old_warnings` has them as warnings of `write_ea9`. If you
add a check of what an object shows, decide there which of the two it is for an old one.

### References are names

Objects refer to tags and fonts by number in the file. In Python you use the tag's name and a
`Font` value. `screen_to_record` replaces them with the numbers that you pass, and raises an
error for a tag that they do not have. A color is its number in the palette.

`Font` accepts the text fonts that C-more ships for EA9 and CM5 panels, those that C-more Micro
ships, and Arial on every panel. `FontName` lists them. If a call names a font that the open panel does
not have, the error gives the line of the call and lists the fonts that work. pycmore can read a file
with any font, but `write_ea9` and `write_micro` refuse a screen with a font that the panel does not
have.

C-more 9.03 opens a file only if its first section, which lists the fonts and the screens, has at most about 3900
bytes. We opened projects with 128 to 268 fonts on 2026-12-27. C-more opened the one with 175 fonts, whose section
has 3894 bytes. It refused the one with 176 fonts and 3912 bytes, and one with 168 fonts on 104 screens and 3944
bytes. The EA9 editor 6.80 opened the file with 176 fonts, and its copy kept them all. We tried no larger file there.
So `write_ea9` refuses such a file for a panel that only CM5 has, and gives a warning for every other panel.

`Lines` in `_draw.py` calculates the size, the width and the line height of a text for the layout, the
preview and the length check of a `text_display`.

For C-more 9.03, the width is exact. C-more 9.03 draws with Qt and FreeType, and with the font files in its
folder `Font`. `font_widths.txt` has the width of each character and the pairs of letters that move closer
together, such as "To". `devtools/font_widths.py` writes this table from the font files. The docstring of
`pycmore.ea9._font_widths` has the rules, such as how C-more rounds. The letters of a static text do not move
closer together. The title of a screen and the label of a group are static texts too.

We compared the widths with pictures of C-more 9.03. Each text was in an object with the calculated room, and
in one with a pixel less. C-more has 11 fonts, each in four styles. The texts had 8 to 48 points. C-more broke
none of the texts in the larger object, and all but one in the smaller one. The exception is "Operator Login" in
the italic Courier New at 8 points, which needs one pixel less than pycmore says. `tests/test_ea9_text_width.py`
has two texts or more for each font and style, and `tests/test_ea9_text_width_live.py` takes the pictures again.

At 60, 72, 96 and 100 points, we compared only seven short words, mostly "Yard" and "Stop". In the regular and
the italic Times New Roman, C-more draws a text one pixel larger from 80 points on. "Yard" and the number 12345 at 60, 72, 80, 96 and 100
points agree with that to the pixel. We did not try the sizes between 72 and 80. pycmore adds the pixel there too, so that a warning
comes too early and not too late.

The EA9 editor 6.80 has other widths. On 2026-12-26, we drew 280 static texts in both editors, in the 11 fonts at 9 to
36 points, and compared the pictures. 50 of them were more than 5% wider in 6.80. The most was 13%, for Arial and
Verdana at 9 points. Courier New was 8% wider at 14 points and 2% narrower at 11 points. At 26 and 36 points, no
text was more than 4% wider. So one percentage for all texts would warn about many that fit, or miss some that do not.
pycmore gives no warning about this. The simulator of 6.80 draws them wider too. On 2026-12-30, a text in seven sizes from 9
to 26 points was up to 11% wider there in Arial, about 15% in Verdana and 7% in Courier New than pycmore says for C-more 9.03. In
Tahoma and Times New Roman, it was at most 4% wider. `spike/ea9_simulator/text_widths.py` measures this. What an EA9 panel
draws is not known.

On 2027-01-01, we found the rule for Arial in the simulators of 6.80 and of C-more Micro 4.51. Both break a line if the
room is narrower than the width that Windows gives the text. That is the result of `GetTextExtentPoint32W` for Arial at
4/3 pixels for each point, rounded to a whole pixel. Seven texts in Arial 12, Arial 12 bold and Arial 16 bold, each at 14
widths, broke exactly there in both. "Transfer pump" in Arial 12 bold needs 112 pixels, and pycmore says 104 for C-more
9.03. Nobody has tried another font or size. The check of `fit_text` does not know this rule, so it stays silent if the
text needs 104 to 112 pixels. A check with the rule needs a table of these widths. Without other standard sizes it would
warn about objects whose size pycmore chose itself.

"Start the transfer pump" on a button of 110 pixels in Arial 12 bold reaches the frame on both, and still gets no warning.
That is right: its second line, "transfer pump", needs 107 pixels and has 110 on an EA9 panel and 108 on a C-more Micro. So
the panel shows all of it.

`Lines.wrapped` breaks a text as C-more 9.03 and EA1-PGM do. In pictures of both, a button, a lamp and
a static text break at a space. A word breaks only if it is wider than the object, and then after any
letter, also in "Semi-automatic" and "Auto/Manual". If there are too many lines, C-more 9.03 starts at
the top and cuts off the last one, and EA1-PGM leaves out each line that does not fit. Neither
breaks a label. They leave out the words, or the letters of the only word, that do not fit.

The buttons of a selector, a pop-up screen list and an `up_down` with one button break a text in the same
way. A round object has only a square inside its circle for the text, as "Round buttons and lamps" says. A
sideways switch gives each text about a fifth of its width and breaks it. The other switches never break a
line.

`text_room` in `_draw.py` calculates the room of a text. We measured it to the pixel for each type of button,
lamp and display. These have a rule of their own:

- A lamp or a `text_display` of a bit or a number has one pixel less in a frame with a groove if it has a label.
  A `numeric_display`, a `text_display` of a string and a clock keep that pixel.
- A `system_button`, a `language_button` and the buttons of a selector have two pixels more in the frames that
  are not colored. `narrow_depth` has this rule.
- If the width of a selector is not a multiple of its buttons, the first buttons get one pixel more.

Only `fit_text` decides whether C-more shows a text in full. It also judges the labels, the values, the
titles and the label of a group. The preview puts its sentence next to the red mark that it draws. To warn,
`Panel` calls `StyledObject.text_flaws` for each finished object. That method draws the object on an empty
canvas in each state and each language, and collects the sentences. `to_svg` calls it too. If only a text
that the picture does not show is wrong, `to_svg` marks the whole object. That can be a text in another state,
in another language or in an upper object of a `stack`. So an object has a red mark exactly if it has a
warning about a text. A type with other states than off and on, such as a selector, lists them in `states`.
`move_screens` chooses the fonts for a Micro project with `fit_text` too. It also counts the descent of the last
line.

With Back and Next in the bar, C-more 9.03 showed two lines of a title on a 7 inch panel, and three on a 4
inch panel. It showed the label "Pump number one" of a group in full from a width of 199 pixels on a 7
inch panel and 130 on a 4 inch panel. `fit_text` gives the same results.

There is one known gap. If an object with a label is only just high enough for C-more to draw its face, the
face covers the lower part of the label for about 4 pixels of height. `fit_text` says nothing about the
label then. The text of the object has no room at that height, so an object with a text gets a warning.

On C-more 9.03, a text gets a warning from the first pixel that it is too long. A character that the font does
not have is the exception. Its width is an estimate, and the check subtracts 20 percent of it. The table also
leaves out some characters that the fonts have, such as Hebrew, Arabic and Thai.

On a C-more Micro, every width is an estimate. EA1-PGM draws Arial with the font of Windows, and rounds the
width of each character to a whole pixel. The check subtracts 9 percent, so a text that is too long by less
than that gets no warning.

pycmore knows the widths of Latin-1 and of some symbols for a C-more Micro. It does not use the Cyrillic, Greek and
Vietnamese widths of `font_widths.txt` there. We showed 30 such words in EA1-PGM, each in up to four widths, and 4 short
Latin texts at 80 and 100 points. With the widths of the table, pycmore was nearer to EA1-PGM for most Cyrillic
words. But it warned about "Щит" and "Ψύξη" one pixel too early, and was further off for most Vietnamese words.
Without them, it can warn too early about a Greek word: "Αντλία" in Arial 12 needs 43 pixels, and pycmore asks for
47.

Each of the 34 texts needed exactly the width that the Windows function `GetTextExtentPoint32` gives for Arial with
a height of `round(points * 4 / 3)` pixels. A table from this function can replace the estimate.

### The frames and fill effects of the preview

`src/pycmore/ea9/_shapes.py` has the widths and the colors of each frame, and the gradients of each fill effect. They come
from pictures of the simulators of C-more 9.03, EA9 6.80 and C-more Micro 4.51, taken on 2026-12-31 and 2027-01-01. Each frame
was there as a button and as a lamp, in five colors, at two sizes, and with a label at the top and at the bottom. In each
program, each effect was there on a button of 76 x 44 and of 224 x 60 pixels, in two colors. Corner, Center and Diagonal were
also there at 60 x 140. `tests/fixtures/preview_pixels.json` has the colors of some pixels. What we saw:

- 9.03 and 6.80 draw the frames the same, except around a lamp. There, Classic2 has one line more in 6.80, and the left
  side of Aqua is a little darker.
- Default and 3D5 look the same. As buttons, 3D6 looks like them, and 3D2 looks like 3D1.
- An effect makes a color darker by two thirds in 9.03, and by half in 6.80 and 4.51. Corner and Center make it darker
  by half in all three.
- An effect with an `a` ends in white in 9.03 and 6.80. In 4.51 it is the same as the one without.
- A Corner effect has a gradient over the whole object along its short side. At the far end, a triangle with two equal
  sides has the same gradient along the long side.
- 9.03 draws a Diagonal effect as one gradient from corner to corner. 6.80 and 4.51 draw lines of one color, from the left
  side to the top. This table has both ends of three lines on an object of 76 x 44 pixels, in pixels from the top left
  corner. The half below the last line is the same, turned by 180 degrees. Diagonal Down is the mirror image of Diagonal Up.

  | Line | Left end | Upper end |
  | --- | --- | --- |
  | first | 0, 0 | 32, 0 |
  | halfway | 0, 22 | 54, 0 |
  | last | 0, 44 | 76, 0 |

- Mixed3 and Mixed5 have a dark edge at each end. It takes a fifteenth of the length, rounded down.
- Mixed2 has a fade inside its edge, and the fade starts less dark in 6.80 than in 9.03.

### When an EA9 panel shows gray in place of the color

In the simulator of the EA9 editor 6.80, a small lamp with a label had a gray middle. Only its frame had the color of the
state. C-more draws the frame twice: around the object, and around the part without the label. We think that it leaves out
the color if the two frames take the whole width or height.

We took pictures of 437 objects on 2027-01-01. 62 had a gray middle and 282 had their color. The others were round, or
nobody can see their middle between the two frames. `tests/fixtures/ea9_gray_middle.json` has the sizes of the 344. Take the
size of an object. Subtract the outer frame on both sides, and from the height also the label and 5 pixels. `_COLORED_FROM`
in `src/pycmore/ea9/_draw.py` has the smallest side at which we saw the color, for each frame. In each of the 62 gray
objects, a side was smaller than that.

- The frames None, Simple, Default, Double, 3D5 and 3D6 never had a gray middle. A round lamp and an object without a label
  did not either.
- Buttons, switches and text displays were there only with the frame 3D1. pycmore uses the numbers of a lamp for them with
  the other frames, and for other objects with a label, such as a numeric display. We saw no small ones of these.
- A label with two lines takes 2 pixels more than two labels with one line. pycmore adds 2 pixels for the third line too,
  and nobody has looked at that.
- The limits can be up to 5 pixels too high, because we did not take a picture of each size. pycmore warns below them.

### Every project starts from a base

A project also holds panel settings, a network section and a Jet database. We will not build
these from nothing. The writer copies a base project, then replaces the screens and adds the
tags. The base is `src/pycmore/ea9/base_t7cl.eap9.gz`, a blank project for a 7 inch panel and a
CLICK. The EA9 editor 6.80 made the project, and `devtools/ea9_base.py` changes it to the 6.52
layout. The base has bytes that we have not decoded, such as most of the panel and network
settings. `write_ea9` copies them.

The tag rows go into the Jet database. pycmore can already write Jet on Windows through
`pycmore.live._jet`. Layers 1 to 4 are pure Python.

## How we learn a property

Generating beats clicking. Python writes a test sheet: one project with many copies of an
object, each with one setting changed. One editor run then checks all of them.

1. Take the ID, type and allowed values from the decompiled DLL. This is a hypothesis.
2. Write the test sheet with Python.
3. Open it in the hidden EA9 editor. Read each object's Property List and compare.
4. Convert it in C-more 9.03. Compare the exported objects and the pictures.
5. Add the schema row and name the fixture that proves it.

A row without a fixture is not public. Decompiled code stays outside the repo. The repo
holds only our own table of the facts that a run confirmed.

A generated coverage page lists each object type and setting as confirmed, named or unknown.
It shows which holes are left.

## Pictures

The docstring of `_images.py` describes the section. An object refers to a picture with a text such
as `<4>`. These settings go with it. "Samples" means that the samples of the EA9 editor show it, and
"C-more" means that C-more 9.03 drew it that way on 2026-12-22.

| Setting of a `StaticBitmap` | Value | Known from |
| --- | --- | --- |
| BMPNAMEARRAY (0xE194) | `((0, "<4>"),)` | Samples, C-more |
| BMPBACKCOLORARRAY (0xB118) | 255 for no color. Without the setting, C-more fills the object with palette color 12 | C-more |
| BMPSTRETCHARRAY (0x92D5) | On: the picture fills the object. Off: it has its own size | C-more |
| BMPMAINTAINRATIOARRAY (0x92D4) | On, with stretch: the picture keeps its proportions | C-more |
| BMPALIGNMENTARRAY (0xA2D6) | Where a smaller picture stands. 0 is top left. Without the setting it is in the middle | C-more |
| BMPTRANSPARENTARRAY (0x92D9) | On: one color is not drawn | C-more |
| ONTRANSPARENTCOLOR (0x473C) | That color. Without the setting it is white | C-more |
| BITMAPSIZECX, BITMAPSIZECY (0x3458, 0x3459) | The size of the picture in the object, from `drawn_size`. C-more ignores a wrong value | Samples, C-more |

- C-more drops the picture with the number 1 and reports no problem. The number 40000 works.
- C-more ignores the alpha of a 32-bit picture and draws each pixel opaque.
- C-more reduces a picture well. From 160 x 120 and 512 x 384 pixels to 100 x 75 and 40 x 30, each
  part of a color differed by at most 1 of 255 from the mean of the area. It cuts the size to whole
  pixels: a 160 x 120 picture in 101 x 90 pixels became 101 x 75. The preview cuts the size too. C-more
  also reduced a picture of 2048 x 2048 pixels to 120 x 120, but no one has compared its colors.
- pycmore reduces a file with a side of more than 512 pixels before it stores the picture, because a
  picture of 2048 x 2048 pixels adds 12.6 MB to the project.
- With stretch and proportions both on, the picture is in the middle, whatever the alignment is.
  Proportions without stretch do nothing.
- ANGLE (0x36B9) turns the picture clockwise around its middle. On a `StaticBitmap`, TURN and a
  frame type do nothing.
- C-more drops the condition of a `StaticBitmap` and counts no use of its tag. An `AnimationBitmap`
  keeps it. So pycmore uses that type for a picture with `visible=`.
- At its own size, each pixel has the exact color of the source. C-more smooths a stretched
  picture. At the edge of a stretched transparent picture, it mixes the picture with what is behind
  it, and the transparent color does not show.
- A larger picture is cut off at the edges of its object. The middle of the picture stays. If the
  picture is an odd number of pixels too large, one pixel more is cut off at the bottom.
  pycmore assumes the same for the right side, which no run has shown.

The types with several pictures:

- `DynamicBitmap` and `BitmapButton` have a set of settings for ON and one for OFF, such as
  ONBMPNAME (0x6192) and OFFBMPNAME (0x6193).
- C-more turns a `BitmapButton` into a Button/Indicator in the mode "Indicator Button". All five actions, both
  delays, the label and the condition arrive. An import drops an interlock without a message. If the file has
  only one of BUTTONTAGID (0x3067) and INDICATORTAGID (0x3066), C-more leaves the other one empty and shows no
  message. Without a label text, the label says "BITMAP BUTTON".
- C-more gives the picture of a `BitmapButton` the room that the sides of its frame leave: 8 pixels less on
  each side in the frame 3D1, and none less in the frame Simple. A label takes one more pixel. A run compared
  all 19 frames with the preview.
- A picture that fills this room covers the line of the frame Simple. So pycmore changes the size of the picture
  itself for this frame, and leaves the line free. In the frames Default, 3D3, 3D5 and 3D6, the picture covers
  one or two pixels at the inner edge of the frame, and the rest of the frame stays visible. It covers nothing
  of the other frames.
- It draws a `DynamicBitmap` and a `MultiStateBitmap` as a lamp, with a groove in a thick frame. So they have
  less room than a button: 10 pixels less on each side in the frame 3D1. A `MultiStateBitmap` has one pixel
  more at the top and at the left. The preview leaves that pixel out.
- Under the button with a label at the bottom, C-more draws the line one pixel higher than the preview does.
- `MultiStateBitmap` and `AnimationBitmap` have arrays with one entry for each state.
  BMPNUMBERARRAY (0xC2D1) has the value of each state. DYNARR_LENGTH (0x32DC) has the number of
  states. Without it, C-more keeps only the first picture and reports no problem.
- An `AnimationBitmap` shows several pictures only with BITMAP (0x145A) on and a tag in BITMAPTAGID
  (0x307E). This comes from the names of the settings in the editor. The samples have only one
  picture for each.
- `MultiStateBitmap` and `AnimationBitmap` have BMPTRANSPARENTCOLORARRAY (0xC2DA) for the transparent
  colors. An `AnimationBitmap` without it showed the color that must be clear.
- `DynamicBitmap` and `MultiStateBitmap` get a black 3D frame if the file has no frame type.
- An `AnimationBitmap`, a `DynamicBitmap` and a `MultiStateBitmap` keep a condition without EXTENSION
  (0x11FA). In the Property List of C-more, the visibility option of each was on, with the tag and the
  value of the file. With EXTENSION, it was the same.
- Without a back color, C-more fills a `DynamicBitmap` with palette color 12. No one has checked that
  for a `MultiStateBitmap`.
- A `DynamicBitmap` with no picture for OFF stays, and shows nothing while the bit is off.
- C-more's editor shows the picture of the value 0 of a `MultiStateBitmap`. If the values were 10, 20
  and -5, it showed none. If they were 2, 0 and 1, it showed the picture of 0 enlarged, although the
  file had no stretch setting. So pycmore writes the values in order, and an entry for each state in
  each array. We do not know whether the order or the missing entry caused the enlargement.

C-more's editor shows only one state of these types. In C-more's simulator, a `picture` with the states 0, 2
and 5 showed the picture of each, and nothing for 1 and 3. A `picture` of a bit showed both its pictures. No
one has checked the other states on a panel.

## The valve

C-more 9.03 turns a `ValveIndicator` into a Tri-State Indicator. These facts come from a conversion of 41 objects,
and from three projects in the simulator of a CM5-T4W, on 2026-12-23.

| OPENTAGID (0x3090) | CLOSETAGID (0x3091) | The entry of each array that C-more shows |
| --- | --- | --- |
| on | off | 0, open |
| off | on | 1, closed |
| off | off | 2, in travel |
| on | on | 2, in travel |
| on | no tag | 2, in travel |
| off | no tag | 1, closed |
| no tag | on | 1, closed |
| no tag | off | 2, in travel |
| no tag | no tag | 1, closed |

- With one tag, the look is wrong, and C-more reports no problem. So `write_ea9` needs both tags.
- C-more's editor always draws the closed look.
- The conversion drops the fill effects of the valve, TEXTBACKEFFECTARRAY (0xB2A0). DISPLAYFRAME (0x11F9)
  has no visible effect. The other settings arrive.
- OBJECTSTYLE (0x2674) is the side of the actuator: 0 below, 1 above, 2 right, 3 left.
- TEXTBACKCOLORARRAY (0xB10F) fills the valve. Its outline is always black. TEXTBACKBLINKARRAY (0x92A1) changes
  between that color and its complement.
- TEXTTRANSPARENT (0x16F2) replaces the gray area behind the valve with the back color of the label, or with the page
  if there is no label. The edges of the frame stay gray, and so does the shade at the bottom of the frame Simple.
  In a dark theme, a light text at the bottom is hard to read there. So `valve` has its text at the top.
- TEXTALIGNMENT (0x228F) is the place of the text. A text at a side gets 30% of the width or of the height that
  the frame and the label leave. The valve is a square in the middle of the rest, with a margin of 5 pixels. C-more
  turns the text at the left and at the right side.
- With the text on the actuator, the valve gets the whole room. The actuator is 5/7 as long and about 0.19 times as
  thick as the valve is wide.
- C-more breaks a word that is too long, and leaves out each line that has no room. It shows no message.

## The texts for a bit and for a number, and the selector with an Off

These facts come from conversions and from the simulator of a CM5-T4W, on 2026-12-24.

- `text_display` writes an `IndicatorLight` for a bit. In the simulator, a `TriggeredText` with 500 characters
  looked the same, so pycmore has no class for it. C-more keeps 600 characters of an `IndicatorLight`.
- C-more turns a `MultiStateIndicator` into a Message Display. DEFAULTACTION decides what it shows for a number
  without a text. 0 is a message such as MESSAGE 3 NOT PROGRAMMED. 1 is an empty gray area. 2 is the last
  text with its colors, or an empty area if there was none.
- Negative numbers and numbers up to 4000000000 work. The order of the numbers in the array does not matter.
- C-more shows no text in a frame that leaves less room than one line needs, and gives no message.
- A `TriStateSwitch` has three buttons. The first is always Off, and C-more drops a tag at the position 0 of its
  tags. A press on Off turns both tags off. A press on another button turns its tag on and the other tag off.
  This happens when the press starts.
- If the PLC turns both tags on, both buttons have the look for on, and Off does not.
- PRESSDELAY of a `TriStateSwitch` delays every button, also Off. An import drops its interlock.
- A `TriStateSwitch` has no round styles. A `RadioButton` never shows a button without a tag as on, so
  `selector` does not use one for `off=`.
- A `StepSwitch` goes one step on at each press, whichever step the operator presses. It remembers its position
  and does not read the tags. So pycmore has no function for it.

## Shapes and frames

C-more 9.03 showed these facts on 2026-12-22, when it converted probe projects.

| Setting | Value |
| --- | --- |
| EXTENSION (0x11FA), "Advanced" | Without it, C-more takes no color from a tag and turns the visibility off. A `StaticText` also needs it for its visibility. C-more counts a use of the tag even if it turns the visibility off |
| FILL (0x36BA) of a `Rectangle` or a `Circle` | 0: no fill. Without the setting, C-more fills the shape, and with red if it has no color |
| FILL of a `Line` | With EXTENSION, the line takes its color from the tag unless FILL is 0 |
| ONFILLCOLOR, OFFFILLCOLOR (0x30D7, 0x30D8) | The colors for a tag that is on and off. Without EXTENSION, C-more uses the first one |
| LINECOLOR (0x30D6) | Without it, the edge of a shape is black and a `Line` is red |
| LINEWIDTH (0x26B8) | 1 without the setting |
| OBJECTSTYLE (0x2674) of a `Rectangle` | 0 rectangle, 1 rounded, 2 trapezoid, 3 parallelogram, 4 polygon with POLYGON (0x26BD) sides |
| RATIOOFFSET (0x56C1) | The radius of a rounded corner in pixels, or the slope of styles 2 and 3 as a part of the width. Without it, the slope is 0.2 for style 2 and 0.3 for style 3, and the radius is about 6 pixels |
| OBJECTSTYLE of a `Line` | The arrows: 0 none, 1 at the end, 2 at the start, 3 at both |
| TURN (0x2452) of a `Line` | The corner where the line starts: 0 top left, 1 top right, 2 bottom left, 3 bottom right |
| ELLIPSE (0x1453) of a `Circle` | On: it fills its rectangle. Off: a circle in the middle of it |
| TRANSPARENT (0x16A9) of a `StaticText` | On: the text shows what is behind it |
| DISPLAYFRAME (0x11F9) | A `StaticText`, a `Switch`, a `KeyButton` and a `Recipe` look the same with it on and off. The frame type decides |

- A `Line` goes from corner to corner of its rectangle, so a rectangle that is 2 pixels high gives a
  tilted line. A horizontal line needs a height of 1, whatever its LINEWIDTH.
- C-more draws a dashed or dotted edge of a `Rectangle` or a `Circle` 1 pixel wide if the shape has
  EXTENSION, and it changes LINEWIDTH to 1. A `Line` keeps its width. `write_ea9` refuses a wider edge.
- C-more removes the ANGLE of a `Line` that has DRAWFIX (0x16B7). `write_ea9` refuses such a line.
- `box(look="triangle")` writes a trapezoid with a RATIOOFFSET of 0.5. That is a triangle in C-more 9.03 and in
  EA1-PGM 4.51. With more than 0.5, the sides cross. So pycmore needs no dataclass for the type `Triangle`. C-more
  9.03 converts both types to the same object, a Polygon.
- C-more keeps an ANGLE of 180 and draws the shape upside down inside its rectangle.
- With any other ANGLE, C-more turns the shape around the middle of its rectangle, clockwise, and does not make
  it fit. So 90 and 270 swap the width and the height. `box` accepts them only for a triangle, and warns if it is
  not square.
- The file holds a negative ANGLE (0x36B9) as its 16-bit two's complement: -30 is 65506.
- C-more turns each `Frame` into a Grid object and lists it in the window "Conversion Results".
  `convert_ea9` refuses such a project. So pycmore has no `Frame`, and `group` uses a `Rectangle`.
- No one has checked on a panel which color a shape has if it has EXTENSION and a fill but no tag.
  pycmore writes the same color for on and off.

## Clocks, QR codes and controls of the panel

C-more 9.03 and its simulator showed these facts on 2026-12-24.

**`AnalogClock`.** Without a label, C-more draws only the round face, and no frame. The face is a circle in
the middle of the room that the label and the frame leave. SECONDHAND (0x168A) is on if the file does not have
it.

**`QR`.** The file does not have the squares of the code. C-more makes them from TEXT (0x628B).

- Without TEXT, C-more shows a code with the address of its maker.
- C-more encodes the text as UTF-8 and cuts it at the number of its characters. So each letter that is not
  ASCII costs characters at the end. A tab ends the text. C-more gives no message about either.
- A square has `(room - 8) // N` pixels. The room is the smaller side without the label and the frame, and N is
  the number of squares at a side of the code.
- C-more shows a red error in place of the code if a square has no pixel, if the text has more than 2953
  characters, or if QR_VERSION (0x3899) is too small for the text.
- QR_MASKING_PATTERN (0x289C) 1 to 8 are the masks 0 to 7 of the standard.

`tests/test_simulator_live.py` compares each square with a code of the Python package qrcode.

**The controls of the panel.** `ActiveScreenSaver`, `IncDecHour`, `AdjustContrast` and `VolumeControl` become one
type, System Control. OBJECTSTYLE (0x2674) means something else in each:

| Type | 0 | 1 |
| --- | --- | --- |
| `ActiveScreenSaver` | a rectangle with a text | a round button |
| `IncDecHour` | a button with a text | the hour with two arrows |
| `VolumeControl` | a button with a text | ten bars with three buttons |

- `AdjustContrast` always has a number and two arrows. Its buttons and those of the bars are always light gray with
  black symbols, and each has the frame of the object.
- The bars of a `VolumeControl` are always black. Only the back color, its effect and its blinking change
  that style.
- In the simulator, the first touch of a screen that `ActiveScreenSaver` turned off only turned it on.
- In the simulator, the buttons of the volume changed the bars, and those of the brightness did not change the
  number.
- **Never press an `IncDecHour` in the simulator.** It could change the clock of the PC. So nobody has seen what it
  does.

## Objects without a label

On 2026-12-24, C-more 9.03 converted a sheet with objects of 16 functions without a label. Each
function had an object with the frame `simple`. Each one except the volume and the clocks also had one with
`raised` or `double`. EA1-PGM opened a sheet with five of them. LABELSHOWN (0x1259) was off. In both
programs, the frame and the control filled the whole rectangle, with no bar above them, as in the preview. The
preview draws the parts of some objects more simply than C-more, such as the two buttons of an `up_down`.

## Round buttons and lamps

With `look="round"`, C-more 9.03 draws a button, a lamp, a `language_button`, a `recipe_button`, a
`recipe_table_button` and a `system_button` that turns the screen off as a circle. The popup button of a `screen_list` with `popup_style` "round" looks the
same, and so does each button of a `selector` with "round_row" or "round_column". We measured these facts in
pictures of C-more 9.03, in steps of one pixel:

- The circle is in the middle. Its diameter is the smaller side of the object minus 2 pixels, on a 4 inch and
  on a 7 inch panel. An object of 160 x 80 pixels has a circle of 78 pixels.
- Without a label, C-more draws no frame around the circle, also in the frames `raised` and `double`. What
  lies behind the object shows in the corners.
- With a label, C-more draws a black and a white line between the label and the circle, also in the frame
  `none`. A sheet with one object of each type that can have a label shows these lines for every type. In the
  frame `none`, the black line starts 2 pixels after the lines of the label, whose height is
  `Lines.label_height`. Below it are the white line and the object. If the label is below, the object comes
  first, then the black line, the white line and the label.
- With a label, the frame goes around the label and the circle. The area around the circle has the color of
  the label. The circle is then as large as the part beside the label allows.
- The ring at the edge of the circle is the same in each frame except `none`, which has no ring. The ring of a
  button is darker than its color, and that of a lamp is lighter.
- The shape is the same in both states.

The text has a square in the middle of the circle. To get its side, take the smaller side of the part that the
circle lies in, and subtract the thickness of the frame twice. Then subtract a sixth of the result twice for a
button, or a seventh for a lamp, rounded down each time. So a thick frame leaves less room for the text,
although the circle stays the same. "Unconfirmed" in Arial 11 bold needs a round button of 118 x 118 pixels
in the frame `simple`, and one of 134 x 134 in `raised`. C-more breaks a text and cuts it off at the edges of
this square, as it does in a rectangle. `text_room` in `_draw.py` calculates the square, and a warning names
the size that is enough.

`StyledObject.round_size` chooses the standard size of a round object with the same square. It is the smallest
circle that shows every text whole, in every state and every language, with the line breaks of C-more. The
circle is never smaller than the one in an object with the standard height of a rectangle. So a row of round
and rectangular objects stays even. A `width=` or `height=` of the caller does not change the circle that
pycmore calculates for the other side. `round_size` counts the full height of the last line. The warning allows a
few pixels less height, so an object that is up to 5 pixels smaller can be without a warning. C-more can then cut
off the tail of a "g" or a "p" in the last line. On a C-more Micro, `round_size` adds as few pixels as it can to the standard rectangle,
for the width and the height together. A title bar has a fixed height, so the circle there has that height. If
the text has too little room in it, the warning does not ask for a larger object.

C-more breaks a line only at a space. In a sheet, C-more 9.03 broke the word after a no-break space (U+00A0) in
the middle, and not the line at that space. It broke a Japanese text after any character. `Lines.wrapped` and `Lines.word_width` have the same rule. The
Japanese characters were empty boxes in Arial in that sheet.

For a selector, a `language_button` and a `system_button`, the frame takes one pixel less on each side, except
the colored frames.

In C-more's simulator of a CM5-T4W, the whole rectangle of a round button takes the touch, also its corners.
Its label does not. We tried a button with and without a lamp, a `recipe_button` and the popup button of a
`screen_list`. A `language_button`, a `recipe_table_button` and a `system_button` that turns the screen off
take a touch in a corner too. These three had no label. Each round button of a `selector` takes the touch in
the square around its circle, but not in the gap between two circles. Nobody has tried a real panel. To try
one, put a round button on a screen with `at=(20, 20, 120, 120)`. Press at (25, 25), a corner outside the
circle, and see if it reacts.

C-more Micro draws an ellipse that fills the object or the part beside the label. The section "What EA1-PGM did"
in [micro-screens.md](micro-screens.md#what-ea1-pgm-did) has the measurements.

## Conditions and objects in one spot

An object has one condition: VISIBLE (0x13E9), VISIBLETAGID (0x307D), VISIBLECONDITION (0x23EB) and
VISIBLEVALUE (0x53EC). `devtools/ea9_settings.json` has these four for every type of the editor except
`ShowPopupWindow`. So an object cannot depend on two tags. For a Discrete tag, the editor offers the values
ON and OFF, and no comparison.

So if three objects of a `stack` depend on three bits, several can show at the same time, and the upper one
covers the others.

On 2026-12-23, C-more 9.03 imported a screen with stacks of lamps, buttons and a picture. It kept the place,
the order, the tag and the condition of each object. It leaves out the condition "equal" and the value 1,
because they are its defaults. The editor draws every object, whatever its condition, so it shows the
highest object of each stack. That is the first one in the code, and the last one in the file.

What the documents of AutomationDirect say:

- The [help](https://cdn.automationdirect.com/static/helpfiles/c-more/cm5/Content/187.htm) says that
  visibility has a significant cost in CPU resources and noticeably affects how fast a screen updates.
- The page about the
  [graphics of the EA9](https://www.automationdirect.com/c-more/ea9/features/graphics-features) says that
  objects may overlap. If both can be pressed, only the upper one works. A button below a bitmap works.
- We found no document that says what a hidden button does with a touch. In the
  [forum](https://community.automationdirect.com/s/question/0D53u000025WjovCAC/disable-cmore-micro-touch-when-operation-running),
  users of a C-more Micro hide a button to disable it.

On 2026-12-27 we put objects of these types above a button in the simulator of C-more 9.03 for a CM5-T4W. We pressed the
label of each object that has one, and other places where a press does nothing on the object itself. Nobody has tried
this on a panel or for an EA9 panel. It is an assumption that they do the same.

| What a press did | Objects |
|---|---|
| It worked the button below | `lamp`, `numeric_display`, `text`, `text_display`, `text_lookup`, `bar`, `gauge`, `clock` with digits, `valve`, `picture`, `qr`, `box` with and without a fill, `circle`, `line`, and the label of an `up_down` |
| It did not reach the button below | `button`, also with `lamp=`, `picture_button`, `switch`, `selector`, `slider`, `numeric_entry`, `text_entry`, `thumbwheel`, `volume`, `brightness`, `screen_list`, `language_button`, `recipe_button`, `recipe_table_button`, `alarm_list`, `trend`, and `system_button` with `action="screen_off"` |

We did not press a `system_button` that changes the hour, because it sets the clock of the computer that runs the
simulator. We also did not try a `screen_button`, an analog `clock`, a `lamp` with a drawing, a `picture` that changes and a
`selector` with `off=`.

So `stack` warns about an object that can lie above a button, unless its type is in the second row. For a type that
nobody has tried, the warning says that a touch may go through. `PASSES_PRESS` and `STOPS_PRESS` in
`src/pycmore/ea9/_overlaps.py` list the types.

We tried momentary buttons in one spot on a CM5-T4W, with internal tags:

- A press on a button that its own bit hides: the bit went off when the finger was lifted, and the button came
  back.
- A press on Start, after which Stop takes its place, and the reverse: only the bit of the pressed button went
  on. A press of 2 seconds gave the same. One of the two buttons lies below the other, so a press goes through a
  hidden button. C-more's simulator showed the same.

Nobody has tried the following on a panel yet:

- Whether C-more draws the lower object again when the upper one gets hidden.
- Whether both objects, or none, show for a moment when the condition changes.
- Which objects show if the panel loses the connection to the PLC, so that it cannot read the tag.

## Decimals and limits

FRACTIONAL (0x2685) is the number of digits after the point. For a tag that holds whole numbers, C-more only
puts a point between the digits, so 500 shows as 50.0.

On 2026-12-23, a CM5-T4W had a numeric entry with one decimal and the limits 0 and 100 on a Signed_int_16
tag. The keypad showed the limits 0.0 and 10.0. For 50.0, the panel said "Entry too high". So a panel compares
the number in the tag, 500, with the limit.

In `pycmore.screens`, a number of an object with `decimals=` is the number that the operator sees.
The finished object keeps that number. `Pointed.in_file` returns the number in the tag, the errors about
converting it and the warnings. `problems` then checks the converted object. The call, `write_ea9`, `write_micro` and the checks of a screen all use it.

- If the call knew the data type of the tag, `write_ea9` refuses a tag of the other kind. One kind holds whole
  numbers, and the other is Floating_PT_32.
- If somebody changes one of the numbers on the finished object, `write_ea9` refuses it, because nobody can tell
  which number was meant.
- `write_ea9` and `write_micro` give each warning about a number that the call could not give. For example, a
  call of `thumbwheel` that has only the name of its tag cannot say that the tag has more digits than wheels.
- An object that no call made has the numbers of the file.

| Number | What C-more does if the tag holds whole numbers | What pycmore does |
| --- | --- | --- |
| `limits` of `numeric_entry` | The panel compares the number in the tag | Moves the point |
| `limits` of `slider`, `bar` and `gauge` | The scale has the numbers in the tag, and the editor puts the point into the numbers next to it | Moves the point |
| `zones` of `gauge`, `bipolar.value` of `bar` | They are on the same scale as the limits | Moves the point |
| The edge of a band from a tag | It is the number in that tag | Nothing. The docstring of `gauge` says so |
| `divisions.major`, `divisions.minor` | They count divisions. C-more rounds the numbers next to the divisions | Picks them for the limits in the tag |
| `scaling.*`, and `limits` with scaling | The simulator compares the scaled number. It makes that number whole and only puts a point into it | Leaves them as they are and warns if there are decimals |
| `limits` with `use_decimal_point_tag` | C-more ignores FRACTIONAL, says the help | Leaves them as they are and warns |
| `limits` with a `display_tag`, if only one of the two tags holds whole numbers | The simulator compares the number for `tag`, but its keypad shows the limits wrong, such as 1000 or 100..0 for 100.0 | Moves the point for `tag` and warns |
| `limits` of `numeric_entry` on a C-more Micro | C-more's simulator compares the number in the tag. No one has tested a panel | Moves the point |
| `limits` of `up_down` and `trend`, the values of a recipe, `when`, `focus.value` | They are numbers in the tag | Leaves them as they are. Warns if another object shows the tag with a point and the numbers look like those of the operator |
| `step` of `up_down` | It is a number in the tag | Leaves it as it is. `ToCheck` lists it |

`src/pycmore/ea9/_tag_numbers.py` compares all objects of a panel that use one tag. It warns about these:

- An object shows the tag with other decimals than most objects with a point. A tag that sets the point counts
  only against an object without decimals, because it can hold the number of decimals that the other object has.
- A range has at most a fifth of the limits. As the operator reads it, it covers at least half of them, and
  its largest number is at most twice theirs. So most close views get no warning, and neither does a trend beside an entry with narrow limits.
- The value of a recipe or of a comparison is outside the limits, and inside as the operator reads it, such as 50 for
  20.0 to 80.0. Another number outside can be right, such as that of an alarm or of a broken sensor.
- A comparison is true for at least 4/5 of the limits, and for less than half as the operator reads it. So `when("Level", ">", 80)` gets a warning for 0.0 to 100.0.
- A low alarm is just below the limits as the operator reads it, such as `when("Level", "<", 15)` for 20.0 to 80.0.
- A `bar`, a `gauge` or a `slider` has no digits, no numbers next to its scale and no `decimals=`, and another object
  shows its tag with a point. The warning says what its limits are for the operator. There is no warning if an object
  with a point has the same range.
- A `recipe_button` copies a number between two tags that the operator reads with different decimals, or to a tag
  that only such a scale uses.

A scale without digits can still have numbers next to it. C-more shows them without a point, so for the first rule the
scale has 0 decimals.

The limits are those of each object with a point. If none of them has limits, they are the widest range of an
object that uses the number in the tag, such as a `trend`. A number gets a warning only if it fits none of the
limits. The number 0 gets none, because it is the same with a point and without.

It cannot tell whether other numbers are wrong, such as a value of 50 in a recipe for 0.0 to 100.0, a step, or the
number of a comparison if no object of the tag has limits. If the operator reads the tag with decimals, `ToCheck` lists
these numbers. The panel gives one warning for all of them. Python prints the first 10, and `hmi.warnings`
and `index.html` have the list. 0, the objects and alarms of an old project, and the numbers with a warning of
their own are not in it. A warning is about one place, so an equal number in another place of the same call is in
the list. It lacks the numbers of `states=`, and it says nothing about an object with scaling.

A `Decimal` in one of these places is the number that the operator reads. `src/pycmore/ea9/_decimals.py` changes it into
the number in the tag before the function of the type gets its arguments, so no type converts one. The digits that
somebody wrote after the point say how far the point moves. The object holds the number in the tag, and
`StyledObject.meant` the `Decimal` and the field that it is for. A `Decimal` is not in the list, and no check asks
whether it is likely wrong. That holds only for its own field, not for an equal number in another one. A `Decimal`
in `settings=` is an error.

`Readings` in `_tag_numbers.py` says how the operator reads the number of a tag. The list, the check of a `Decimal`,
`save_preview(values=)` and the writers all ask it:

- A button can copy the number of a tag to another one, also over several copies. Then the objects of both tags show it.
  `StyledObject.tag_copies` yields the two tags. An `up_down` with a `read_tag` counts as a copy too.
- If no object shows the tag or one that gets its number, the objects of the tags that its number comes from decide.
- `Screen.shown` has what `Readings` needs from all screens of the panel. So a writer that gets only some of the screens
  gives the same answers. For a screen that still has its number, it takes the objects that are on it. With the
  screens of several panels, it takes the objects of all of them.

When the panel closes, `_tag_numbers.py` compares the digits after the point with all objects that show the number:

- If no object shows the number, nothing contradicts the `Decimal`, so pycmore accepts it.
- An object without `decimals=` has 0 decimals. If at least one object has as many as the `Decimal`, pycmore accepts it.
- If C-more scales the number, shows it as octal or hex, or gets the point from a tag, pycmore cannot know what the
  operator reads. Such an object never matches.
- The scale of a `trend` has the number in the tag. So has a `bar` without any numbers and without `decimals=`. They
  count as 0 decimals if no other object shows the tag. If another object shows one of the tags of a `trend`, that tag
  decides for its other lines too.
- For a floating point tag, only an object that scales the number contradicts the `Decimal`.
- If no object matches, it is an error. The lines of a `trend` can have tags that other objects show with different
  decimals. The error then says to make a trend for each tag.

One line of code gets one warning, with the number of the screens. If one object has a fault with several tags,
there is one for each tag. `Screen.warned` has what the panel said. A writer does not repeat it.

`tests/test_ea9_decimals_live.py` reads the limits, a zone and `bipolar.value` back from the file that C-more
9.03 wrote.

In C-more's simulator, an entry with `limits=(0, 100), decimals=1` on a Signed_int_16 tag accepted 50.0 and
100.0, and the tag got 500 and 1000. It refused 100.1. A slider with the same limits had a scale from 0.0 to
100.0, and wrote 1000 at its right end. A gauge changed its color at the numbers of `zones`, and a bar with a
lowest limit of -50.0 was half full at 0.0. `tests/test_simulator_live.py` repeats these. Nobody has tried them
on a panel.

More about numbers in the simulator:

- A display of a whole-number tag showed #### for a number with more digits than TOTALDIGITS. For a
  Floating_PT_32 tag it showed an exponent, such as 1e+04.
- It showed an exponent also for a Floating_PT_32 number that is not 0 and has only zeros in its decimals. With one
  decimal, -0.004 showed as -4.0e-03. C-more 9.03 put a space for each digit of TOTALDIGITS beside such a number.
  If the text and the spaces did not fit in the width, it broke the line, and the operator saw almost nothing. The
  EA9 editor 6.80 put no such spaces and broke no line. It cut off the last digits, so 1.000e+06 looked like
  1.000e+0.
- The simulator of 6.80 gave each character of a number a whole number of pixels: its width in the font file at 4/3
  pixels for each point, rounded to the nearest pixel. In 20 of 20 measurements with Arial, the sum was the least width
  at which the last digit showed. A bold character of a font without a bold file was one pixel wider.
- With scaling from 0 to 1000 in the tag to 0 to 100 on the panel, an entry wrote 500 for 50, and refused 101. A
  bar with the limits 0 and 100 was half full at 500, and the digits of a bar and a slider showed 50.
- With the same scaling and one decimal, a Signed_int_16 tag with 1000 showed 10.0. A Floating_PT_32 tag showed
  100.0.

## Disable Exponent Notation

The Panel Manager has the box Disable Exponent Notation. In the `.eap9` file, it is the bit 0x20 of byte 67 of the
second section, which starts with ``EA-ATR``. The bit is 0 in the base of pycmore and in the samples of the EA9 editor.
Runs in December 2026 set it only in the file, never in the dialog. Both editors open such a file, and keep the bit when
they save.

`tests/test_simulator_exponents_live.py` compares the numbers of a CM5-T4W and an EA9-T7CL with the preview, in the
simulators of C-more 9.03 and of the EA9 editor 6.80. With the box checked, these rules hold for a Floating_PT_32 tag:

- A small number is rounded to its decimals. With decimals, a negative one keeps its minus sign, as in -0.0. Without
  decimals it shows as 0. The digits of a bar and of a slider differ. In 6.80, they show -0 without decimals. In 9.03,
  a slider shows 0.0 and 0.00, without the sign.
- If a number has more digits than TOTALDIGITS, C-more 9.03 shows `#` for each digit of TOTALDIGITS, without the prefix
  and the suffix. The EA9 editor 6.80 shows the last digits, so 12345678 with one decimal shows as 345678.0.
- For 1e20, 6.80 showed 8000000. A float of 32 bits holds 100000002004087734272 there. So 6.80 seems to know only 15
  digits and to put zeros after them.
- The width for the longest number without an exponent is enough.

One run in each simulator showed the rest. No test repeats it.

- With the box checked, the numbers next to the scale of a bar, a gauge and a slider are rounded in 9.03, and `#` stands
  for each digit of one that is too long. In 6.80, they show in full.
- With the box clear, only the scale of a gauge has exponents in 6.80. In 9.03, those of all three have them.
- In 9.03, the digits of a slider round a small number also with the box clear.
- The scale of a trend never has an exponent.

**With the box clear, a narrow bar cuts an exponent in 9.03.** C-more 9.03 puts a space for each digit beside an
exponent, and draws the box of the digits around both. For -1e-06 with 7 digits, the box was 107 pixels wide in Courier
New 10 bold, 78 in Arial 12 and 146 in Courier New 14 bold. The preview calculates the same widths. The box is in the
middle of the bar, which cuts both sides of a wider box. The box has 3 free pixels on each side, so a bar of 101 or 140
pixels still showed the exponent whole in the two Courier fonts. A bar of 78 pixels showed -1e-0 in the first font. Only
a bar that grows to the left has no such spaces. A `slider` cuts its box in the same way. A `gauge` that pycmore accepts was
wide enough in these fonts. `spike/exponent/bars.py` makes this run, with the frame of the themes only. In it, the number
changed while the screen was open.

**If the screen opens with an exponent, a narrow bar shows no digits in 9.03.** They stay away until the screen opens
again, also if the number becomes an ordinary one. The limit is sharp: one pixel decides. The object needs the width of
the text with its spaces, rounded to the nearest pixel, and what this table adds. `text_edges` calculates the width of a
frame, its groove and the label.

| Object | Beside the text |
|---|---|
| `bar` with a frame | The frame, its groove and the label |
| `bar` without a frame | 6 pixels and the label |
| `bar` with `look="left"` | One pixel more than the other bars, but its text has no spaces |
| `slider` | The frame, the label and 6 pixels, in the frames None, Simple and 3D 1 |
| `gauge` | The frame and the label, but a narrower one only cuts the text |

`spike/exponent/frames.py` measured this with Courier New 10 bold on a CM5-T7W, in a frame of each depth.
`spike/exponent/standard.py` repeated it with the standard width of an upright bar, in three themes on a CM5-T4W and a
CM5-T7W. Nobody has measured a ring.

**An import keeps the box of the project.** A run in each program imported a file into a project, for each of the four
pairs of boxes. The box of the project decided how the imported screen and the old one showed their numbers. The dialog
of the import names nothing of the Panel Manager. `spike/exponent/imported.py` makes these runs. The live test repeats
one pair: the box is checked in the project and clear in the file.

**pycmore can read the box only in an `.eap9` file.** C-more 9.03 encrypts a `.cmpv` file. In its working folder, the
file `CMRun.atr` has the same bit, but only after an import or a save in that session. The working folder of 6.80 has no
such file. `spike/exponent/folder.py` compares these files. So `write_ea9` compares the box only if `workspace=` is an
`.eap9` file.

The user has no such setting for a C-more Micro 4.51, whose simulator never showed an exponent.

Not tested: a real panel, the box in the dialog, `up_down`, `thumbwheel`, scaling, a display tag and a tag that sets
the point.

## Popup windows

A `ShowPopupWindow` shows a screen of the project in a window over the screen that has the object. On
2026-12-23, scripts imported such windows into a project for a CM5-T4W, and ran it in the simulator of C-more
9.03. No sample of the EA9 editor has one.

| Setting | Value |
| --- | --- |
| TRIGGERTAGID (0x3074) | The window is open while this Discrete tag is on |
| SCREENNUMBER (0x36A5) | The screen in the window |
| WINDOWTYPE (0x26CA) | 0 or missing: modal. 1: modeless |
| FRAMECOLOR (0x311D) | The line around the window, 1 pixel wide on each side. The contents start inside it, at the top left |
| HIDE (0x11FF) | The editor does not draw the window. An import keeps it, and the window opens in the simulator |
| SHOWTITLEBAR (0x1700) | Missing: C-more draws no title bar of its own. pycmore writes one of texts and a button |
| INTERLOCKTAGID (0x307B) | An import drops it without a message |

In the simulator:

- A touch on an empty part of a modeless window presses nothing below it.
- While a modal window is open, a touch beside it does nothing. This is also so for a window below it.
- The window that opened last is on top. When the operator comes back to a screen with two open windows, the
  later object of the screen is on top.
- In the simulator of C-more 9.03, a momentary button opens the window until the operator lets go, also if the window is
  modal. In that of the EA9 editor, a modal window closes after about 0.1 s.
- A window on the contents of another window never opened. pycmore puts both on the screen below.
- A `ChangeScreen` in a window changes the whole panel. The bit stays on, and the window is open again when the
  operator comes back.

No one has tried these windows on a panel.

## Password groups of a screen

Screen > Screen Option > Password lists eight groups. An operator needs the password of one of the checked groups to
open the screen. On December 30, 2026, hidden runs tested this in the EA9 editor 6.80 and in C-more 9.03, and in the
simulators of both, for an EA9-T7CL and a CM5-T4W. No one has tried it on a panel.

The first byte of `Screen.settings` has a bit for each group. The table in
[The settings of a screen](micro-screens.md#the-settings-of-a-screen) lists the bits.
`tests/fixtures/ea9/v6.80/password_groups.eap9` is a file that the EA9 editor saved after a run had set each group in the
dialog. `devtools/password_groups.py` makes it.

**A screen keeps its groups.** `tests/test_password_groups_live.py` tests this with two files that `write_ea9` wrote. The
screens of the first file have ``password=``. The second file comes from a script that `pycmore write-script` made from
the fixture.

- After an import into another EA9 project, Screen Option of the EA9 editor shows the groups of each screen. For the
  second file, the bytes in the saved project are also those of the fixture.
- `pycmore convert-screens` converts the files, and C-more 9.03 imports them into two CM5 projects. Screen Option of
  C-more 9.03 then shows the same groups for each screen. It lists the same eight groups in the same order. The test
  reads them in the dialog, and not in the files of C-more 9.03.
- The simulator of C-more 9.03 ran the CM5 project with the first file. The table below says what it did.

**The names and the passwords belong to the project.** Setup > Configure Password has both.

- A user can give a group another name. Screen Option then shows that name.
- An import keeps the names of the project that gets the screens, in both programs. In C-more 9.03, it also keeps that
  project's passwords. The runs did not compare the passwords in the EA9 editor. A screen keeps its bits. So a screen
  for the eighth group is for the eighth group of the project that imports it, whatever its name is there.
- The help of the EA9 editor (topic CM084) says that a name can have up to 20 characters, and that the password of a group
  can also be the value of a tag. No test checks this.

Single runs on December 30, 2026 showed these facts. No test repeats them.

- In a blank project of C-more 9.03, each group already has a password, the same one for all groups. So anyone who knows
  it can open every protected screen until the user sets other passwords. No run looked at this in the EA9 editor.
- C-more 9.03 refuses an empty password ("Please enter a number"). So a group without a password does not exist there.
- The simulator of C-more 9.03 has a Screen List of its own, beside the panel. A choice there asks for the password too.
- In an `.eap9` file, a new name or a new password changes the sections 1 and 6. Section 6 is the Jet database, which
  changes with every save, and none of its tables is about passwords. The names are in section 1, and so probably are
  the passwords. `write_ea9` copies both from its base project, and pycmore reads neither.

**What the simulators of C-more 9.03 and of the EA9 editor 6.80 do:**

| What the operator does | What the panel does |
| --- | --- |
| Presses a `screen_button` or a button of a `screen_list` to a screen with groups | It asks for a password and stays on the old screen |
| Enters the password of one of the groups | It shows the screen |
| Enters a wrong password, none, or that of another group | The keypad stays open, and so does the old screen |
| Goes from one screen with groups to another | It asks again, also for the same group |
| Goes to a screen without a group | It asks for nothing |
| Starts the panel, and the start screen has a group | It shows the start screen **without a password** |
| Then presses a `screen_button` to the start screen, on another screen | It asks, and stays on the other screen |
| Opens a `Popup` whose screen has a group | It opens the window **without a password** |

Two kinds of screens did not get their group from ``password=``. The start screen is one of the CM5 project, so the test
set its group in Screen Option. `Popup` refuses ``password=``, so the test gave the windows the settings of a protected
screen.

The last row holds for a modal and a modeless window, and for a `screen_button` and a `button` that turns the bit on. The
contents of the window are a screen, so Screen Option accepts the groups, and the conversion and the import keep them.
They have no effect. To protect a window, protect each screen that opens it. The start screen shows without a password, so
do not open the window from there.

## The simulator of the EA9 editor

On 2026-12-30, the user allowed hidden runs of the simulator of the EA9 editor 6.80. `tests/test_simulator_live.py` runs the
same project for a CM5-T4W in the simulator of C-more 9.03 and for an EA9-T7CL in that of 6.80. Most tests pass in both
without a change. No one has tried the differences on a panel:

| What | C-more 9.03 | EA9 editor 6.80 |
| --- | --- | --- |
| A whole number with more digits than TOTALDIGITS | #### | Only its last digits, such as 2345 for 12345 |
| An entry or a display on a Floating_PT_32 tag, without Data Type (0x267D) | Right, because the conversion adds the setting | Shows 12.5 as 1.3 with one decimal. The keypad has no `+/-` and no point, and 1, 2, 5 writes 125 |
| The minus sign of an entry with a display tag and one decimal, if only one of the two tags is of the type Floating_PT_32 | The keys for -12.5 write -125 into a float tag | The keypad of a float tag has no `+/-`. The section below has the other faults |
| One line of text or a number in an object that has less room than the height of a line of its font | Shows, if there is room for the digits | Shows nothing |
| The wheels of a `Thumbwheel` that is too low | Show the digits | Are empty |
| A quick finger past the end of a slider | Writes the limit | Writes the last number before the end, such as 48.9 for 50.0 |
| The table of recipes | A finger drags it | The menu has buttons for the pages. The button for Write is Load |
| The lines of a trend | A finger drags them | Only the arrow buttons go to the past |
| The past in a trend | Stands still | Stands still until the memory of the trend is full. Then each new point moves it on |
| A second press on Pause of a trend | The picture goes back to the present | The picture stays in the past until a press on the button for the newest point |
| A confirmation in the list of active alarms | Shows in no other list | Shows in every list |
| The order of an alarm list after a press on a column | Goes back when the screen opens again | Stays |
| A touch in the lower one of two windows | The window stays below | The window comes to the top |
| A momentary button that opens a modal window | The window stays until the operator lets go | The window closes after about 0.1 s |
| `back_blink` behind a `ScreenSelector` | Blinks | Does not blink |

`Lines.ea9_height` has the height of a line in 6.80. It rests on runs with 38 fonts on 2026-12-31, and it can be up to
three pixels too large. For an EA9 panel, the standard sizes and all messages about a height use it. No run measured a
round object, an alarm list or the scale of a trend.

### States and a BCD tag

A `MultiStateIndicator` and a `MultiStateBitmap` compare the BCD code of the number in the tag. So 60 shows the state 96,
because 96 is hexadecimal 60. For 0 to 9, the number and its code are equal. `bcd_state` in `_number_formats.py` has the
rule for each program. BITDATATYPE (0x26A3) with 0 to 5 changed none of this.

| Program | What the simulator does for 10 to 15 | What else is special |
| --- | --- | --- |
| C-more 9.03 | 10 shows the state 10 or the state 16, whichever is first in the list | It reads the bits of a state as BCD too. So 30 shows the state 42, which is hexadecimal 2A |
| EA9 editor 6.80 | 10 shows the state 16 | |
| C-more Micro 4.51 | A `MultiStateBitmap` shows the state 16 for 10 | A `MultiStateIndicator` compares the number itself. EA1-PGM shows "Project conversion error" for a `MultiStateBitmap` with a state such as 10 or 60, whose hexadecimal digits have a letter |

`tests/test_simulator_numbers_live.py` checks the states, a display and an entry with a BCD tag in the simulators of 9.03
and 6.80. Single runs on 2026-12-31 showed that these are right too: a condition, `LookupText`, the limits of an entry,
the buttons for up and down, a bar, a gauge, a trend and a slider. The results for C-more Micro are from single runs.

### An entry with two types of tags

The same test checks which number the simulators of 9.03 and 6.80 write for a float with a signed number and for an
unsigned with a BCD number, in both directions. Everything else here is from single runs on 2026-12-31: what the keypad
shows, the other pairs, and what a C-more Micro does.

| TAGID and DISPLAYTAGID | C-more 9.03 and 6.80 | C-more Micro 4.51 |
| --- | --- | --- |
| A float and a whole number, with one decimal | The keys 1, 2 and 5 write 125 | The keypad shows 1.2 for 1 and 2, and writes 12 |
| A whole number and a float, with one decimal | The keypad shows 12 for 1 and 2, and writes 12, which is 1.2 | The same |
| A float and a whole number, without decimals | Right | Right |
| Unsigned or BCD, and a float | As for each whole number | The keypad has a minus sign, and -12 writes another number, such as 65524 |
| Unsigned and BCD | The keypad shows C for 12, and writes 12 | Right |
| Two other types of whole numbers | Right | Right for BCD and unsigned. No run tried others |

No test there opens the screen with the volume, because that simulator has code that sets the volume of Windows. No run has
imported translations into the EA9 editor.

## Recipe buttons

On 2026-12-22, a script opened the dialog of a `Recipe` in C-more 9.03 and read its table. The recipe had
at least one value of each data type. The table showed each value as the file had it, except as the list
below says.

| Setting | Value |
| --- | --- |
| DESTTAGIDARRAY (0xB085) | The tag of each row, at most 99 |
| SOURCEVALUEARRAY (0xD57C) | The number of a row. In the samples, some rows of a Discrete tag have no number. pycmore reads them as off |
| SOURCESTRVALUEARRAY (0xE57E) | The text of a row |
| DATATYPEARRAY (0xA57D) | 0 Discrete, 1 signed, 2 unsigned, 3 hexadecimal, 4 octal, 5 BCD, 6 floating point, 7 text. A row without it is Discrete |
| SOURCESELECTARRAY (0xA57B) | Where the value of a row comes from. 0 or missing: SOURCEVALUEARRAY or SOURCESTRVALUEARRAY. 1: the tag in SOURCETAGIDARRAY |
| SOURCETAGIDARRAY (0xB095) | The tag that a row copies |
| RECIPE (0x2678) | 0 or missing: the values of the object. 1: a row of a recipe sheet |
| WRITEEVENT (0x1760), WRITEEVENTTAGID (0x30A0) | The dialog calls them Use Write Event Tag. The tag loads the recipe while the screen is active |

- The numbers 3 and 4 are from the program files of C-more. No run has used them.
- The table shows 6 decimals: 1/3 is 0.333333. It shows nothing for an empty text.
- C-more does not check a value: the table showed 40000 for a signed 16-bit tag. `write_ea9` refuses it.
- A number beyond about 7.9e28 makes the dialog fail with a .NET error.
- No one has pressed such a button on a panel. So no one has seen what a panel writes.
- On 2026-12-24, the dialog showed the name of the tag for a row that copies. In the simulator, a press then
  read that tag and wrote its value. Each of the nine data types was right if both tags had the same type.
- A copy from a tag with 16 bits to one with 32 bits was right for signed, unsigned and BCD numbers. In the other
  direction, the simulator wrote only the lowest 16 bits: 4464 for 70000, and 5678 for the BCD number 12345678.
- A copy of a text with 12 characters to a tag for 8 wrote the first 8. A shorter text was right, and nothing of
  the longer text before it was left.
- Nobody has tried a copy between two kinds of numbers, or a button that also writes to a tag that it copies.
  pycmore refuses both.

## Recipe sheets

A `CallRecipe` opens a recipe sheet on the panel. Section 8 of an `.eap9` file has the sheets. C-more
keeps each one in its working folder, as the file `Recipe\<name>.csv`. `src/pycmore/ea9/_sheets.py` has
the layout. On 2026-12-23, scripts opened sheets in C-more 9.03, which shows a cell in red if it does not
accept it.

| Setting | Value |
| --- | --- |
| RECIPEBOOK (0x6679) | The name of the sheet, without `.csv` |
| DISPLAYTYPE (0x26C8) | 1 Display Only, 2 Display & Download, 0 Display, Download & Edit. Missing: Display Only |
| SHEETROWCOUNT (0x3763), SHEETCOLCOUNT (0x3764) | What the panel shows when the table opens. Missing: 10 and 2 |
| NAME_EDIT (0x1809) | C-more 9.03 has no such setting. Nothing in the dialog changes |

- On 2026-12-23, a user opened a sheet of 12 recipes with 7 tags on a CM5-T4W. He dragged the table to
  recipe 12 and to the last tag. To write a recipe, he pressed the number of its row, opened the menu with
  the three-line button, and pressed Write and then OK. A press on a value selects only that value, and Write
  stays gray.
- The end of a tag in the first row is its data type, such as `!Speed:S16`. With `F32`, C-more shows 82.5 as
  82, so pycmore writes the number of decimals, such as `F32.1`.
- A `Floating_PT_32` cell can have at most 1e10, with or without a minus. A larger number is red. A text is
  red if it is longer than the tag.
- The name of a recipe is red if it has a character that is not ASCII. Two recipes can have the same name,
  and a name of 256 characters is accepted. The name of a sheet can have a letter such as `ä`.
- A tag name can have a colon, a comma, a quotation mark, or an exclamation mark at its start.
- C-more opens a sheet of 1000 recipes with 255 tags.
- The dialog has Show Scroll Bars on Panel. The EA9 editor has no such setting, so an `.eap9` file cannot
  turn it on.
- An import brings a sheet and its tags also if Recipe Database is not ticked. If the project has another
  sheet with that name, C-more keeps it, shows no message, and leaves a file `Recipe\(1)` with the other
  text. An equal sheet changes nothing.
- A sheet names its tags by text, and an import does not change that text. If the project has a tag of the
  same name with another address or type, C-more adds `Speed(1)`, and the sheet still says `Speed`. The
  count of uses in the Tag Name Database then rises for the project's `Speed` and not for `Speed(1)`. If
  only the address differs, the window of the sheet shows nothing unusual. If the type differs, it shows a
  name such as `Temp(2)` in red.
- No run has saved a sheet in C-more's own window. The window has no Save button that the runner may
  press, because its toolbar and its menu send a `WM_COMMAND`. A text that a script put into the box of a
  cell did not reach the sheet. So nobody knows how C-more writes a sheet that a user saved. `add-screens`
  compares the numbers as numbers and the other cells as text.

## Trends

`trend` writes a `LineTrendGraph`. C-more 9.03 turns it into a Line Chart. On 2026-12-23, scripts converted
about 1400 of them with different sizes, fonts and settings, and compared the pictures of the screens. The
sizes below are for the inside of the frame, without the label.

**What C-more leaves out.** It gives no message about it.

- Below 156 pixels of width or 111 of height, C-more shows only the lines.
- The legend needs 191 x 191 pixels. A row is 25 pixels high, or more with a larger font. There are at most 4
  rows, and a name that is too long is cut.
- C-more shows the scale and the times together, or none of them. They show if the height without the
  legend, the scroll buttons and a margin is more than twice what the texts above and below the lines take.
- From 191 pixels of height on, the texts above the lines take more. So a graph with one line, a
  label in Arial 11 and numbers in Arial 12 has its scale from 174 to 210 pixels of height, and then only from
  228 on. These are the heights of the whole graph.
- With the times off (0x1765), there is no cursor either. The cursor shows the value at the finger.
- The buttons are 30 x 30 pixels at every size. ``|<<`` and ``>>|`` need 224 pixels of width. The button Stop needs
  288, and Stop with Clear needs 352. Below 224 pixels, nothing brings the operator back to the present.

`LineTrendGraph._room` has these rules. In a few of the pictures, a part appeared up to 4 pixels earlier.

**What C-more changes or loses.**

| Setting | What C-more does |
| --- | --- |
| Data Type (0x267D) | It is not in the screen file of C-more. A type that cannot hold a limit changes the limit: with "signed", 4000000000 becomes 2147483647. So pycmore always writes "floating point", which changed no limit in the test |
| Decimals (0x3694) | Lost with "signed" and "unsigned". For a tag with whole numbers, 1 decimal shows 100 as 100.0, and does not move the point |
| Average (0x235D) | Lost |
| Tags for the limits (0x309B, 0x309C) | Lost |
| Interval (0x369E) | Above 3600 seconds, 1440 minutes or 168 hours, C-more shows another one |
| Log (0x14E3) | It becomes an entry of the Log Manager |

`tests/test_ea9_trends_live.py` compares every other setting after an import into another project.

**What C-more's simulator showed.** `tests/test_simulator_live.py` repeats the runs about
another screen, the finger, the buttons and the tags.

- The panel records the numbers also while it shows another screen, and before anyone has opened the screen.
- A finger drags the lines to the past. They stay there until a press on ``>>|``.
- Pause stops the picture, and the panel goes on recording. Stop stops the recording.
- Clear removes the numbers.
- At first, the line fills the graph from the left.
- `trigger_tag` adds a point when it turns on, or with `trigger_state` 0 when it turns off. One point draws no
  line.
- C-more calls the tag of `record_tag` the Start & Stop Tag. The panel records while it is on, and records
  nothing while it is off. The button Stop changes the same bit.
- `clear_tag` removes the numbers when it turns on. Recording goes on, also while it stays on. While `record_tag`
  is off, the old line stayed in view on a screen, and was gone in a popup. In both, it was gone when the
  recording went on. The button Clear removes the line at once.
- `hide_lines` gives each line a check box in the legend. Without the check mark, the line and its points are
  hidden.
- A line leaves the graph where its number is outside of the limits.

No one has tried a trend on a panel. We do not know what is left after a restart, or how many trends a
screen can have. The help of C-more says that the numbers are gone after a restart.

## Names in Language Edit

`tests/test_ea9_names_live.py` converts a project with every function and exports Language Edit from C-more 9.03. It does so after the conversion, and again after an import of the screens into a blank project. Both files had the same rows:

- Column 1 is the title of the screen. If two screens have one title, it is the number and the title, such as `4:Pump`. A window has its own title there, like a screen.
- Column 2 is the name that pycmore gave the object. C-more changed no name. The project has a name of 40 characters and the name `Größe, 2: Start`. Each object except a `line` has a row, also one without a text.
- Column 3 is the property. An object with a text for each state has `OnText` and `OffText`. A `text`, or a button with one text, has `Text`. The label is `LabelText`. A hidden label has a row too, with a text of the editor such as `PUSHBUTTON`.
- **The texts of an array share columns 1 to 3.** The last column ends with the position of the text, such as `0000000049|1`. These are `OnTextArray` and `OffTextArray` of a `selector`, `EmbeddedDataArray` of a `text_display` with `states=`, `TextArray` of a `valve`, and `LegendsArray` and `YAxis_Label_TextArray` of a `trend`. A `selector` has 32 rows in each array, whatever number of buttons it has. The text of the button of `off=` is in `OnText` and `OffText`, and the array starts with the text of the first tag.

A script then changed one text in such a file and imported it:

- C-more read the position in the last column. Without it, the import changed the text at position 0, and C-more said only "Import Completed."
- The import of a row of the fifth or a later screen stopped with "Failed to open document." if Language Edit was not exported since the project was opened. After an export it worked. `docs/formats/language.md` has the details.

`tests/test_simulator_live.py` presses a `language_button` for each of the languages 1, 3 and 9 in C-more's simulator. The project has a `text` with translations from a Language Edit import, and a message with translations from the Message Database:

- After a press, both showed the text of the language of the button. The panel kept the language after a change of the screen.
- A text of pycmore without a translation stayed the same.
- A message with a text only in language 1 showed that text in the languages 3 and 9 too.

## What the editors write by themselves

pycmore 0.3.0 left out the data type of a number, and an EA9 panel showed 12.5 as 1.3. No sample project had shown that
the setting matters. So `devtools/editor_objects.py` lets the hidden EA9 editor 6.80 and EA1-PGM 4.51 make an object of
each type that pycmore writes: it double-clicks the type in the Object List, chooses the tag and presses OK. An object
with a number is there once for each type of tag. The saved projects are the fixtures `editor_numbers` and
`editor_others`, and `editor_recipes` for C-more Micro.

`tests/test_editor_objects.py` writes the same objects with the simplest call of pycmore and compares every setting.
`tests/editor_reasons.py` has the reason for each difference, and says whether an operator can notice it. If an operator
can, the row has the value of the editor and that of pycmore. The test fails if a difference has no reason, or if a row
is wrong for one object of its type in one of the two programs. It also reads the projects of the editors and writes
their objects again. The test needs tags, so it runs only on Windows, and CI skips it.

These are the facts from the runs of 2026-12-31:

- **Keypad:** the editor gives an entry the keypad 11001, which C-more 9.03 calls "System Default", and pycmore writes
  11401. In the simulator of the EA9 editor, both had the same keys and the same limits for each type of tag.
  In another run, seven entries on an internal `Floating_PT_32` tag had the keypads 11001 to 11004 and 11402 to 11404. In
  the simulators of C-more 9.03 and of the EA9 editor, each keypad had the keys for the sign and for the point. 11001 to
  11004 looked the same, and so did 11402 to 11404.
- **Range and scaling:** the editor writes the largest number of the tag, although both functions are off. In the same
  simulator, the entries of the editor and those of pycmore took and refused the same numbers. In the Property List of
  C-more 9.03, the rows are gray.
- **Up and down:** the object of the EA9 editor has a rollover and no data type. In its simulator, one press changed
  32767 to -32768. An object of pycmore stops there. Before the end, both added and subtracted alike.
- **Trend:** both editors write the data type "unsigned" for every type of tag.
- **Recipe:** the EA9 editor accepts a tag without a value. C-more Micro refuses it with "Error OBJ-106 : Value is not
  within range", and leaves a typed 0 out of the file. Both write the data type that pycmore writes for each type of
  number.
- **Pictures in C-more Micro:** EA1-PGM loaded no picture on the hidden desktop, not even one of its own folder.

### What a missing setting shows

`tests/test_editor_defaults_live.py` puts objects of the EA9 editor next to those that `read_ea9` and `write_ea9` make of
them, in the simulators of the EA9 editor 6.80 and of C-more 9.03. C-more 9.03 gets them by an import. pycmore writes the
default as a value there, so two equal pictures show that C-more uses it. That test has no trend, no QR code with nine
different texts and no scale with too few digits. Those facts come from separate runs.

- **Digits:** an entry, a display and the digits of a slider, a bar and a gauge have five. For 123456, 6.80 showed 23456 and
  9.03 showed `#####`. An entry with five digits on a Signed_int_32 tag accepted 1234567.
- **Scale:** with five digits, 6.80 showed 1000.00 and 100000 in full next to the divisions of a gauge, a bar or a slider.
  9.03 showed 1.00e+03 and `#####` there.
- **Decimals:** the scale of a bar and of a gauge on a Floating_PT_32 tag has two, and the digits have none. For 12.5, 6.80
  showed the digits 13 beside 20.00 on the scale. 9.03 showed 12.50, because it uses the decimals of the scale for both.
  So an import into C-more 9.03 changes such an object, also without pycmore. For 0.25, 6.80 showed 3e-01.
- **Thumbwheel:** it has four wheels, also on an Unsigned_int_16 tag.
- **Pictures:** a transparent picture without a color leaves out white, also inside the drawing.
- **Texts of buttons:** a selector shows "On #1" and "Off #1", and a selector with a button for off shows "Button #1".
- **QR code:** the file has a text for each language. With nine different texts, the code changed with the language in 6.80.
- **Dynamic Text:** while its trigger is off, only the text disappears. The frame stays. In 9.03, the text also shows
  before anything has written the trigger.
- **Message Display:** its number type can be 0 to 3. All four showed the same texts for a Signed_int_16 tag.
- **Trend:** with the data types 0 and 1, the scale has no decimals. For the same whole limits, the data type 2 with 0
  decimals looked the same.

## One runner, two editors

`devtools/cmore_desktop.py` has an `Editor` profile for each version: the path, file version,
window titles and name of the working folder. The rules in `AGENTS.md` are the same for both
editors: hidden desktop, copies only, one lock and an allowlist.

`cmore_runner.py open --editor ea9` opens, saves and closes a project in the EA9 editor. The
command IDs for the Tag Name Database, Message Database, Event Manager, Language and Duplicate
Screen are the same in both editors' string tables. No run has sent those to the EA9 editor.

## Open questions

- **Replacing a screen.** An import always adds screens. We do not know how to update a screen
  that an earlier import added, except to delete the old one in C-more.
- **CLICK.** The conversion kept the address and data type of a tag from each bank that pycmore
  writes. The project that we ran on a CM5-T4W had only internal tags. No one has tested a tag of a CLICK
  on a panel.
- **Conversion losses.** C-more turns EA9 types into CM5 types, such as `PushButton` into
  Button/Indicator. This page names what we saw change for some types, such as [a trend](#trends). No
  table has all the settings that change.
- **Objects that only CM5 has.** EA9 cannot describe them.
