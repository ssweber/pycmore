# The settings of the Panel Manager in a project file

`read_ea9`, `read_micro` and `pycmore write-script` name the settings of the Panel Manager that differ from
those of a new project. The table `EA9_SETTINGS` or `MICRO_SETTINGS` in `src/pycmore/ea9/_panel_manager.py` has each setting that they know.

The settings are in the second section of an `.eap9` or `.mgp` file, which starts with ``EA-ATR``. The places below count
from the start of that section. A number with two bytes has the lower one first. A text has its size before it, in UTF-16
with one zero byte at the end.

## How a place is proven

We changed only the bytes of one setting in a file of pycmore, and compared the result with the unchanged file. The runs
were on December 31, 2026 and January 1, 2027. No test repeats them.

- For C-more Micro, EA1-PGM 4.51 opened each file for an EA3-T4CL and an EA3-T6CL. `spike/settings/micro_manager.py` read
  every visible control of its Panel Manager. In each case, only the control of that setting differed.
- For EA9, the runner may not open the Panel Manager. So `spike/settings/ea9_simulator.py` ran each file in the simulator
  of C-more 9.03 and compared pictures of the same steps. The simulator of the EA9 editor 6.80 ran three of the files. What
  a simulator shows is no proof for a panel.

## EA9

| Setting | Place | New project | What the run showed |
|---|---|---|---|
| Start Screen Number | 2 bytes at 60 | 1 | With 2, the simulator of 9.03 started with screen 2. |
| Alarm Display Time (sec) | byte 62 | 5 | With two active alarms, the banner in the simulator of 6.80 changed after 5 seconds, and after 12 with 12. |
| Default Language Number | byte 66, 0 for language 1 | 1 | With 2 in the byte, the simulator of 9.03 showed a message, the alarm list and the banner in language 3. |
| Display Large Key Pad On Panel | bit 0x04 of byte 67 | off | With the bit, the keypad of an entry in the simulator of 9.03 was larger. |
| Disable Exponent Notation | bit 0x20 of byte 67 | off | See [the architecture](ea9-architecture.md#disable-exponent-notation). `PanelSize.exponents` has it. |
| Default Frame Style | text at 76 | 3D5 | With Aqua, an entry with the frame `default` had a blue frame in the simulator of 9.03. The runs tried no other name. The names are from frame.ini of the EA9 editor. |
| Alarm Banner Text Size | the last 2 bytes of each language | 9 | The dialog offers 9, 14 and 18, as PanelMgr.dll of 9.03 and of the EA9 editor says. In the simulator of 9.03, the banner was higher with 14, and higher still with 18. |

An entry of a language is its name, a byte, its font and two sizes of 2 bytes. The nine entries end 13 bytes before the end
of the section, in the base of pycmore and in the nine samples of the EA9 editor. Before them are the password groups,
which pycmore does not read.

Blank projects of the EA9 editor 6.80 for an EA9-T6CL, an EA9-T10WCL and an EA9-T15CL have the same bytes from byte 60 on
as the base of pycmore. One for an EA9-RHMI differs in the bit 0x01 of byte 68. `read_ea9` knows that.

If a number is outside the range of its dialog, pycmore does not name it. The ranges are 1 to 999 for the start screen, 1
to 60 seconds for the Alarm Display Time and 1 to 9 for the language.

These settings have no proof, so pycmore does not name them. The general line about the section ``EA-ATR`` covers them. The
places are from the code of the editor, and nobody has confirmed them:

| Setting | Likely place | Why it is left out |
|---|---|---|
| Enable Anti-Aliasing | bit 0x02 of byte 68 | A diagonal line, a circle and texts looked the same with it, in both simulators. |
| Alarm Screen Style | bit 0x04 of byte 68 | The alarm list looked the same with it, in both simulators. |
| Bitmap Option, Add Header Row into Log file, Show Mouse Cursor, Enable Beep | bits 0x10 and 0x40 of byte 67, bit 0x01 of byte 68, bit 0x01 of byte 67 | The pictures looked the same in the simulator of 9.03. |
| Error Banner Text Size | the first size of each language | It made no difference to the alarm banner. An error banner needs a PLC, and the simulator runs only internal tags. |
| Error Banner colors, Start Screen Saver, Alarm Queue Size, the places for data, and the others | | No run tried them. |

## C-more Micro

| Setting | Place | New project | What the Panel Manager showed |
|---|---|---|---|
| Start Screen Number | 2 bytes at 60 | 1 | 2 for 2. |
| Numeric Entry and Text Entry Clear Option | the upper half of byte 68 | 1, off | Checked for 2. |
| Enable Text Antialiasing | byte 74 | 0, on | Checked for 1 too, and not checked for 2. The installed sample "EA3-T4CL Example 3.mgp", which C-more Micro 4.31 saved, has 2, and its box is not checked. In copies of it with 0 and 1, the box is checked. |
| Touch Screen / Function Key Beep | bit 0x01 of byte 67 | on | Disable without the bit. |
| Frame Style | text at 75, then a picture and a width for entries, and both for displays | Classic2 | Green with the name and the pictures of Green. The names and the pictures are from EA_.ini of C-more Micro. |

Blank projects of EA1-PGM for an EA1-S3ML, an EA1-T6CL, an EA3-S3ML and an EA3-T8CL have the same bytes from byte 60 on
as the base of pycmore for an EA3-T4CL.

pycmore names a frame style only if its pictures belong to the name. The Panel Manager does not show the bytes of a
language, a large keypad or the lower half of byte 68. So pycmore does not name them either.
