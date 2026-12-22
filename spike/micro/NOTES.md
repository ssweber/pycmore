# Writing C-more Micro projects in Python

EA1-PGM 4.51 is the program of C-more Micro. It saves a project as an `.mgp` file. These notes say
what the file holds and what EA1-PGM did with files that Python wrote. All runs were on the hidden
desktop, on copies of the samples that EA1-PGM installs. Only the color panels of the EA3 series
matter for pycmore. The samples for other panels are evidence for the file format.

The scripts in this folder made the files and the runs:

- `change.py` moves a button and reverses a text, also with a wrong checksum. It also compares two
  projects.
- `add_objects.py` adds a push button on a new CLICK tag, and a text.
- `new_project.py` makes a blank project in EA1-PGM.
- `import_screens.py` imports the screens of one project into a copy of another.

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

`import_screens.py` imported a screen that Python made into a copy of the EA3-T4CL sample. It ran three
times, with File > Import > Project Data. In each saved file the four old screens and all old tags were
as before, except for 0x30D8 and 0x36BC of two rectangles.

| Imported | Result |
| --- | --- |
| Screen 7, only "Screen Data" checked | Screen 7 is there. Its tag became an internal tag without an address. |
| Screen 1, which the target has too | EA1-PGM gave the screen the next free number, 5. It asked nothing. |
| Screen 7, with "Tag Name Database" checked | Screen 7 is there, and its tag has the CLICK address C0123. |

So check "Tag Name Database" too. Without it, the screen loses its PLC addresses, and EA1-PGM gives no
warning. No run tried a tag whose name the target has already.

EA1-PGM gave the tag the next free `TagID`, and the font the next free number. It also moved the top edge
0x3773 of the button from 37 to 35.

## The blank base

`devtools/micro_base.py` packs a blank project for an EA3-T4CL in landscape, with a CLICK on the serial
port, as `src/pycmore/ea9/base_ea3_t4cl.mgp.gz`. EA1-PGM made that project with `new_project.py`. The
script changes no byte. It refuses a project with an object or a font, and one that names the user, the
computer or a user's folder.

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
- 0x2778 counts the buttons and the entries of a screen from 1. It may be the tab index of the
  Setup menu. Nobody has tested that.
