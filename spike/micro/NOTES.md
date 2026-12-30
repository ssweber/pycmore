# Writing C-more Micro projects in Python

EA1-PGM 4.51 is the program of C-more Micro. It saves a project as an `.mgp` file. These notes say
what the file holds and what EA1-PGM did with files that Python wrote. All runs were on the hidden
desktop, on copies of the samples that EA1-PGM installs. Only the color panels of the EA3 series
matter for pycmore. The samples for other panels are evidence for the file format.

These scripts made the files and the runs. The first three are in this folder, and the others are in
`devtools/`:

- `change.py` moves a button and reverses a text, also with a wrong checksum. It also compares two
  projects.
- `add_objects.py` adds a push button on a new CLICK tag, and a text.
- `alarm_file.py` asks EA1-PGM about a file with other alarms, and about the file of an open project.
  [docs/research/micro-screens.md](../../docs/research/micro-screens.md#new-alarms-in-a-saved-project) has the answers.
- `micro_new_project.py` makes a blank project in EA1-PGM.
- `micro_import_screens.py` imports the screens of one project into a copy of another.
- `micro_run_screens.py` runs the live tests of `pycmore.ea9.micro.write_micro`, and skips those that have
  passed. It also makes the blank project for a CLICK on Ethernet.

`uv run python devtools/cmore_runner.py open PROJECT.mgp --editor micro --out DIR --save-as NAME.mgp`
opens a copy of a project and saves it under a new name.

## What EA1-PGM did

- A copy of the EA3-T4CL sample opened. EA1-PGM asked whether to convert it, because version 4.31 had
  saved it. The runner answers No, which opens it without a copy of the old file. The saved file has
  version 4.51 in each section and each screen.
- Python reads the saved files and writes them again byte for byte. So 4.51 writes the checksum that
  pycmore calculates.
- A copy with a moved button and a reversed text opened, and both changes are in the saved file.
- With a wrong checksum, and also with the checksum 0, EA1-PGM refused the file: "Error GUI-125 : This
  file is not in a recognizable format."
- A push button on a new CLICK tag and a text opened, in a copy of the sample and in the blank base.
  EA1-PGM drew both. The saved file has both objects, and the tag C0123 with one use. EA1-PGM changed
  one property of the button, 0x3773, from 37 to 38.
- In each save of a project with several screens, EA1-PGM reversed the order of the screens in the
  file. It also changes the order of the fonts. The numbers stay the same, so compare by number.
- Runs that opened copies of the same sample saved different values of 0x30D8 and 0x36BC for
  the same `Rectangle`. EA1-PGM may save memory there that it never set. Do not compare them.
- No run changed a file in the program folder, in its `VirtualStore` folder or in the user's folders of
  C-more, or a registry value of EA1-PGM.
- The first runs did not check the folder that section 0 stores. In the EA3-T4CL sample it is a network
  share, and no run watched that share. `devtools/micro_folder.py` replaces the folder in a copy of a
  sample, and refuses any other project with such a folder.

## Import of a screen

`micro_import_screens.py` imported a screen that Python made into a copy of the EA3-T4CL sample. It ran three
times, with File > Import > Project Data. In each saved file the four old screens and all old tags were
as before, except for 0x30D8 and 0x36BC of two rectangles.

| Imported | Result |
| --- | --- |
| Screen 7, only "Screen Data" checked | Screen 7 is there. Its tag became an internal tag without an address. |
| Screen 1, which the target has too | EA1-PGM gave the screen the next free number, 5. It asked nothing. |
| Screen 7, with "Tag Name Database" checked | Screen 7 is there, and its tag has the CLICK address C0123. |

`micro_run_screens.py` also imported nine screens from `write_micro`, with "Tag Name Database" checked. The
screens and the tags arrived.

So check "Tag Name Database" too. Without it, the screen loses its PLC addresses, and EA1-PGM gives no
warning. No run tried a tag whose name the target has already.

EA1-PGM gave the tag the next free `TagID`, and the font the next free number. It also moved the top edge
0x3773 of the button from 37 to 35.

## What EA1-PGM did with the settings

`micro_run_screens.py` opened the screens of `tests/micro_candidates.py` on December 22, 2026.
[docs/research/micro-screens.md](../../docs/research/micro-screens.md) has what follows for pycmore. These
points help to read a picture or a saved file:

- EA1-PGM shows the screen with the lowest number, at twice its size. A picture has about 245 of the 480
  pixels of the width.
- It saves an object without the settings that have their default. `_DEFAULTS` in
  `tests/micro_candidates.py` lists the ones that we saw.
- Byte 5 of the settings of a screen becomes the number of its numeric entries.
- Flag 0x10 of a font in section 0 changes the font on an import. A regular font needs 0 there.
- A tag name with small letters stays as it is.

## The blank base

`devtools/micro_base.py` packs a blank project for an EA3-T4CL in landscape, with a CLICK on the serial
port, as `src/pycmore/ea9/base_ea3_t4cl.mgp.gz`. `base_ea3_t4cl_ethernet.mgp.gz` is the one for a CLICK on
Ethernet. EA1-PGM made both projects with `micro_new_project.py`. `micro_base.py` changes no byte. It refuses a
project with an object or a font, and one that names the user, the computer or a user's folder.

`devtools/ea9_base.py` changes four things in the blank project of the EA9 editor. This base needs none
of them:

- It drops the sections and the 64 last bytes that only version 6.80 has.
- It writes version 6.52 in each part, because pycmore cannot write 6.80. pycmore writes 4.51.
- It replaces the backup folder of the user. The folder that EA1-PGM stores in section 0 is that of its
  own samples.
- It cuts two things out of the network section that no 6.52 sample has.

## The file

The format is that of an `.eap9` file of version 6.52. `src/pycmore/ea9/_container.py` and
`_records.py` read and write both. An `.mgp` file differs in these points:

- It has 9 section slots.
- Bit 11 of a property ID marks an array. An `.eap9` file uses bit 15.
- The array of property 0x731 has 8-bit indexes.
- The name of each object type starts with `Tx`, except `Group`.

The samples are of the versions 4.31 and 4.40. EA1-PGM 4.51 writes the version 4.51 (0x0433).

| Section | Contents |
| --- | --- |
| 0 | The project: checksum at byte 30, date, panel, protocol, fonts, screens and, as the last text, a folder |
| 1 to 5 | `EA-ATR`, `EA-NET`, `EA-IMG`, `EA-SUD` and `EA-VDO` |
| 6 | 48 bytes with six dates, then the Jet 4.0 database |
| 7 | Two zero bytes in each sample |
| 8 | A list of nine fonts |

In section 0, byte 60 is the panel type and byte 65 the protocol. The font list at byte 70 has the
layout of EA9, so `_fonts.add_fonts` works on it. After the fonts come the list of screen numbers
and the list of protocols.

## Panels

`HMIType.ini` in the program folder lists the panel types. These are the color panels of EA3:

| Type | Panel | Pixels |
| --- | --- | --- |
| 20, 21 | EA3-T4CL, landscape and portrait | 480 x 272, 272 x 480 |
| 16, 17 | EA3-T6CL, landscape and portrait | 320 x 240, 240 x 320 |
| 12, 13 | EA3-T8CL, landscape and portrait | 800 x 600, 600 x 800 |
| 14, 15 | EA3-T10CL, landscape and portrait | 800 x 600, 600 x 800 |

## Colors

A color property is a 16-bit number of a color in a palette, as in EA9. The colors 5, 9, 24, 25, 99
and 111 of a sample for the EA3-T4CL have in the window of EA1-PGM exactly the red, green and blue
of `src/pycmore/ea9/_palette.py`. Byte 1 of the 11 bytes `settings` of a screen is its background
color. No sample is for another EA3 color panel.

## Tags and devices

The tables `Tag` and `Device` have the same columns as in an `.eap9` file, so
`pycmore.live._project.insert_tag` writes a tag. A CLICK device has the protocol 107 on the serial
port and 113 on Ethernet. A C bit is stored as `MemoryType` "C" and `Address` "0123". The number of
a system tag starts at 30001. `Ref` counts the uses of a tag.

These tables or columns of EA9 are missing in Micro: `AlarmActionExp`, `AlarmActionMath`,
`AlarmEventExp`, `AlarmEventTagComb` and `AlarmEventTagCombParam`; `Enable` in `Alarm` and in the
`AlarmEvent` tables; and the `ByteSwap` columns.

## Properties that EA9 does not have

- 0x3772 to 0x3775 are the left, top, right and bottom edge of the area inside the frame of an object
  and under its label, in pixels of the screen. In each push button of the EA3-T4CL sample, that
  area is 3 pixels inside the rectangle, and 17 pixels at the top.
- 0x2778 counts the buttons and the entries of a screen from 1. The table of settings in EA1-PGM.exe calls
  it TabIndex. The help (topic CMM170) says that the arrow keys of a keypad bezel
  follow the tab index, and that its numbers may have gaps. The numbers of the samples have gaps, and some
  objects have none. On two screens of "Example2", they do not follow the order of the objects.

In all samples, the area inside the frame depends on the type and the frame (0x21FB). Without the
setting 0x21FB, it is 3 pixels inside a button or an entry, and 5 pixels inside a lamp or a numeric
display. With the frame 0 it is the whole object, with 2 it is 3 pixels inside, with 5 it is 4, and with
7 it is 1. With the frame 3 it is 1 pixel inside at the left and the top, and 4 at the right and the
bottom. A label adds its height at the top: 14 pixels for Calibri 9 bold, and 8 for KOYO6x8LO 6. One
button of a sample does not follow this rule.

## Settings and limits

`devtools/micro_bindings.py` prints the settings that the DLL of a type lists.
`src/pycmore/ea9/_micro.py` has those of nine types. EA1-PGM.exe has a table with the ID and the name of 537
settings, and `micro_names` in that script reads it.

The help (`EA1-HELP.chm`, topics CMM063, CMM106 and CMM217) and the texts in the programs give these limits:

- A tag name and a string tag have at most 40 characters. The help also says that the letters of a tag
  name must be capitals. All 137 tags of the samples have such names.
- The name of a screen has at most 32 characters, and it cannot be empty.
- A project uses at most 2046 tags and 32 KB of tag memory. pycmore does not check the memory.
- A screen has at most 255 static objects: texts, pictures and shapes. It has at most 64 of all other
  objects, or 32 on a 3 inch panel.
- `Dialog2.dll` has the warning "Overlapping objects may not work on the panel as expected". The help
  (topics CMM203 and CMM201) says that EA1-PGM gives such warnings when the user sends the project to a
  panel, and that the user can turn each one off. The runner never sends a project, so no run can show
  the warning. In the EA3-T4CL sample, rectangles without a fill lie behind the controls of each screen.

`Print.ini` in the program folder has the texts that EA1-PGM prints for the numbers of a setting, such as
the actions of a button, the data types and the frames. The frames are None (0), Theme, Line, Button-1 to
Button-4 and Display (7).

`Print.ini` also has the targets of a screen button, 0x26A4 (GOTOSCREEN): Power Up Screen (0), Forward
Screen (1), Previous Screen (2) and Other Screen (3). 0x276D is the function key of a button.

All 43 screen buttons of the samples have the same hidden label text (0x625A) and a font for it (0x3132).
EA1-PGM 4.51 adds that font when it saves a screen button without one.

The internal tags of the EA3-T4CL sample have NULL in the column `MemoryType`.

`devtools/micro_field_fixture.py` makes `fields.mgp` and `selectors.mgp` in `tests/fixtures/cmore-micro/v4.51`. They
have a distinct value in each field. Its docstring says how to check the pictures.

The EA3-T4CL has an Ethernet port of its own. `Protocol_en.inf` calls the two drivers "AutomationDirect
CLICK Serial" (107) and "AutomationDirect CLICK Ethernet" (113).

## Export and import of the tables

The ids below are in the menus of EA1-PGM.exe 4.51.

| Table | File > Export | File > Import |
| --- | --- | --- |
| Tag Name Database | 40371, CSV or XLS | 40366, CSV or XLS |
| Message Database | 40372, XLS | 40298, XLS |
| Alarm Message | 40439, XLS | none |

The menus have no Event Manager and no Language Edit file. The help says that messages can also be CSV
files. The export dialog of 4.51 offers only XLS.

`devtools/micro_export_tables.py` exports the four files. The runs of 2026-12-24 changed no file and no registry value of the
user. `tests/micro_tables.py` makes the project, and `tests/fixtures/cmore-micro/v4.51/tables` has its exports.

- [docs/formats/tags.md](../../docs/formats/tags.md) and [messages.md](../../docs/formats/messages.md) say how
  the files differ from those of 9.03. The tag XLS has the sheet `TAG` and typed cells, as in 9.03.
- The sheet of the alarm texts is `AlarmLang`. Its columns are AlarmID, Language1 to Language9, Log,
  Confirmation, AlarmSave, AlarmSaveTo, AlarmDisplay, AlarmTextColor, AlarmBackColor, AlarmTextBlink and
  AlarmBackBlink. It has no trigger and no tag, so it is not the file of the Event Manager.
- Before it exports messages or alarm texts, EA1-PGM shows a notice about embedded tags.

No script here imports a table. The button Import saves the folder of the file in the registry, under
`HKCU\Software\WinSystem\EA1-PGM 4.51.0.0\Settings\Import/Export`, as `TagNameDB Path` or `MessageDB Path`. That is
a setting of the user, which a run may not change. On 2026-12-24 the user approved one test. A script that is
not in this repo imported four tag files into projects that pycmore made, tried to import a message file, and put
both values back.

What those runs showed:

- EA1-PGM imports the tag CSV of 9.03 and its own, both with Retentive. It writes the names in capitals.
- It cannot import a name with a double quote from a file in its own layout. The log says "DataType is
  Data Range Error". From the CSV of 9.03, where the quote is doubled, it can.
- It refuses a name of 41 characters with "Error GUI-180" in the log, and imports the other tags of the file.
- It gives a string tag of 39, 41, 42 or 128 characters the length 40. It shows no message about that.
- The log is a window with one text box and no button Export. After OK, the import dialog stays up.
- For messages, a notice about embedded tags comes after the button Import. The run stopped there, so no run has
  imported a message.

Import Project Data does not take `Pump1` for the tag `PUMP1` of the project. In a run on 2026-12-24 it added a second
tag, `Pump1(1)`, with the same address. With the same capitals in both projects, it added none.

The import dialog for tags also has the formats of CLICK, DirectSOFT, Do-more and A-B SLC. No run has used them.

## What makes EA1-PGM ask to save

`save_question.py` wrote one tag into `EA_.mdb` of an open project, did one step and closed the project.
The project had no message and no alarm. In no case did a step change a row, `Tag.Ref` aside.

| Step | Asks to save |
| --- | --- |
| none | no |
| File > Import > Tag Name Database or Message Database, Cancel in the file dialog | no |
| File > Import > Tag Name Database, Cancel in the dialog of the import options | no |
| Tag Name Database, OK or Cancel | no |
| Message Database, Close | no |
| Alarm Control Setup, Cancel; Project Option, Cancel | no |
| File > Import of a CSV with a tag that the project has, unchanged | yes |
| Tag Name Database: Edit a tag, Close, OK | yes |
| Alarm Control Setup, Ok | yes |
| Project Option (File menu), OK | yes |
| Panel Manager, OK | yes |

- Apply in the dialog of a tag is disabled until a value changes.
- Alarm Control Setup, Ok, changed the time that the second section stores for the alarms.
- Panel Manager, OK, changed bytes of the first two sections. Project Option, OK, changed only bytes of
  section 6 in the saved file. Section 6 also differs between two runs that did the same steps.
- Project Option shows Auto Save, every 30 minutes, and Backup Save, both checked in a project that
  pycmore wrote.

`auto_save.py` set Auto Save to 5 minutes, its shortest interval, and Backup Save to a folder in --out.
It saved and opened the project, wrote a tag into the database and waited 5 minutes and 45 seconds.

| After the write | The opened `.mgp` | Asks to save at the close |
| --- | --- | --- |
| nothing | not changed | no |
| Project Option, OK | written after 302 seconds, with no question | no, it was saved |

So after the OK of Project Option, C-more Micro saves the project file of the user by itself. The file in
the backup folder, `auto.bak`, then had the content from before that save.

`auto_save_undo.py` ran `pycmore push` and `pycmore undo` in a project with Auto Save at 5 minutes. Each of the
two adds or takes out one tag and one message, and presses OK in Project Option.

| When | `auto.mgp` | `auto.bak` |
| --- | --- | --- |
| 300 seconds after the OK of the push | has the push | does not have the push |
| at the next interval, with no change in between | not written | not written |
| 300 seconds after the OK of the undo, which came after the first Auto Save | does not have the push | has the push |

- The interval seems to start again with the OK in Project Option. Without that, the save after the undo would
  have come earlier.
- After the undo, the tables had the rows from before the push, `Tag.Ref` aside.
- After another push, the script put back the backup of `EA_.mdb` with the steps in docs/limits.md. The tables
  had the rows from before the push, also after Save Project As and after the project was opened again.
  `read_micro` read the same alarm. It read the same screens as in `auto.mgp`, which EA1-PGM saved.

Project Option shows its settings in a `TComboBox`, a `TEdit` and two `TCheckBox`es. WM_GETTEXT returns the
text of the first two, and MSAA returns the state of a check box.

On a project with two messages and three alarms, `save_question.py --full` saved the project after the
direct write alone, and after the OK of Project Option. `compare_saved.py` read the same screens, tags,
messages, alarms, panel and PLC from both. In the file, only section 6 differed, beyond the bytes that
differ between two saves without the step.
