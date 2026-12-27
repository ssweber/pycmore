# Which tags C-more uses when you import screens

On December 22, 2026, C-more 9.03 (file version 9.3.0.111) imported generated screens into copies of
`tests/fixtures/cmore/v9.03/fixture.cmpv`. The import was File > Import > Project Data, with Screen
Data and Tag Name Database ticked. `spike/eap9/tag_conflicts.py` made the runs. Its runs are
named `tags`, `devices`, `ids` and `internal`.

Each imported screen had one object for each tag. After each import, the script pressed OK in the
Tag Name Database, and C-more then counted the uses of each tag. The count shows which tag the
imported object uses.

## Results

C-more reported only "Import Completed." each time.

| The tag of the screens | The project has | What C-more did |
| --- | --- | --- |
| `Bit "Q"`, C3 | The same tag | It used the project's tag |
| `Start PB`, X1 | X001 | It added `Start PB(1)` at X1 |
| `run, lamp`, Y002 | `Run, Lamp`, Y002 | It added `run, lamp(1)` at Y002 |
| `total count`, DD99 | `Total Count`, DD9 | It added `total count(1)` at DD99 |
| `Speed SP`, DS7, BCD_int_16 | Signed_int_16 | It added `Speed SP(1)` |
| `Batch U32`, DD12, Signed_int_32 | Unsigned_int_32 | It added `Batch U32(1)` |
| `Timer Done`, internal | T4 on `DEV001` | It added an internal `Timer Done(1)` |
| `Int Bit`, C200 | An internal tag | It added `Int Bit(1)` at C200 |
| `Int Signed16`, internal, Unsigned_int_16 | Signed_int_16 | It added `Int Signed16(1)` |
| `Int Float`, internal, not retentive | Retentive | It added `Int Float(1)` |
| `Hex Word`, DH99 | DH11 | It added `Hex Word(1)` at DH99 |
| `SYS Volume Level`, DH5 | A system tag of C-more | It added `SYS Volume Level(1)` |
| `Other DS`, TD8 | `Timer Acc` at TD8 | It added `Other DS` at TD8 |
| `New bit`, C300 | No tag | It added `New bit` |
| `Bit "Q"`, C003 | C3 | It added `Bit "Q"(1)` at C003 |
| `Timer Acc`, TD8, retentive | Not retentive | It added `Timer Acc(1)` |

In each case where C-more added a tag, the imported object used the added tag.

**Tags that no object uses** are imported too. C-more added `Unused new`. It also added
`Ctr Done(1)` for CT99 against CT5, and `Recipe Name(1)` for 8 characters against 6.

**`Name(1)` exists already.** The same import a second time added `Hex Word(2)` at DH99, although
`Hex Word(1)` had that address. A third import with DH98 added `Hex Word(3)`. So C-more compares an
imported tag only with the tag of the same name, and never uses an earlier `Name(1)`. An import of
the project's own `Hex Word`, DH11, used that tag although `Hex Word(1)` existed.

**A recipe sheet** does not use the added tag. It names its tags by text, so it uses the project's tag of
that name. "Recipe sheets" in [ea9-architecture.md](ea9-architecture.md) describes the run.

## Devices

C-more compares the `DeviceID` of a tag in the file with that of the project's tag. It does not
compare the names of the devices. In the files of these runs, the CLICK has the `DeviceID` 2. In
the fixture, `DEV001` has 2. The project got `PLC9` as 3 and `PLC7` as 4 from the imports.

| The tag of the screens | The project has | What C-more did |
| --- | --- | --- |
| `Bit "Q"`, C3 on `PLC9` (2) | C3 on `DEV001` (2), no `PLC9` | It used the project's tag, and added the device `PLC9` |
| `Bit "Q"`, C3 on `PLC9` (2) | C3 on `DEV001` (2), and `PLC9` (3) | It used the project's tag |
| `Device bit`, C310 on `PLC9` (2) | No tag | It added `Device bit` on `PLC9` (3) |
| `Device bit`, C310 on `PLC9` (2) | C310 on `PLC9` (3) | It added `Device bit(1)` on `PLC9` (3) |
| `Device bit`, C310 on `DEV001` (2) | C310 on `PLC9` (3) | It added `Device bit(1)` on `DEV001` (2) |

So C-more puts an added tag on the device with the name in the file, but it finds an existing tag by
the number. A second import of the same file can therefore add its tags again.

`DeviceID` is one byte. Jet stored 255 when a script wrote 32767 to it, and reported no error.

On 2026-12-25 the same files went into C-more 9.03, the EA9 editor 6.80 and C-more Micro 4.51. The
project and the files came from pycmore, and a script chose the numbers. All three programs did the
same:

| The file has | The project has | What the program did |
| --- | --- | --- |
| `Run`, C1 on `LINE2` (2) | `Run`, C1 on `LINE1` (2) | It used the tag of `LINE1`, so the lamp is on the wrong machine. It added `LINE2` as 3 |
| `Run`, C1 on `LINE2` (174) | `Run`, C1 on `LINE1` (2) | It added `LINE2` as 174 and `Run(1)` on it |
| The same again | The project after that import | It added `Run(2)` on `LINE2`, because `Run` is still the tag of `LINE1` |
| `L3 Run`, C1 on `LINE3` (122) | `LINE1` (143) and `LINE2` (174) | It added `LINE3` as 122 and `L3 Run` on it |
| The same again | The project after that import | It added nothing |
| `L3 Run`, C1 on `LINE3` (122) | PLCs with the numbers 66, 128, 200 and 255 | It added `LINE3` as 122 and `L3 Run` on it |

`add-screens` goes by these runs. It accepts a tag only if its PLC has the same name, number and driver in the project. If the file has only one PLC and the project has only one of that kind, the name can differ. It also refuses a PLC with another address than in the project. "The address of a PLC" below has the runs. `tests/test_cli_add_screens_live.py` imports such a file.

So an added PLC keeps the number of the file if the project does not use that number. Each project was
then saved and opened again, and had the same PLCs and tags. C-more accepted 66 and 255, the lowest and
the highest number that pycmore gives a PLC by its name. No run had a file whose number is taken in a
project with numbers above 65.

`write_ea9` with `workspace=` writes the name and the `DeviceID` of the project's CLICK into the
file. `tests/test_ea9_click_live.py` imports such files. Its projects have a CLICK with another
name and number than `DEV001` and 2, on Ethernet and on the serial port. The test expects no
added device, no added tag and no change in the rows of the devices.
`write_ea9` made the projects with a CLICK on the serial port and with the number 7. C-more only
converted them.

## Only internal tags

The run `internal` imported a file whose two tags are internal, `Int Signed16` and `Int Added`. It
imported the file twice into each project. The second project is a copy of `sample_alarms_events.eap9`
from the EA9 editor. Its `DEV001` has the protocol 100, so it is not a CLICK.

| The project | First import | Second import |
| --- | --- | --- |
| `fixture.cmpv`, which has `Int Signed16` and no device `PLC9`, the CLICK of the file | It used `Int Signed16` and added `Int Added`. It also added the device `PLC9` | It used both tags and added nothing |
| The sample, which has neither tag | It added both tags as internal tags, and no device | It used both tags and added nothing |

## The three programs, value by value

On December 26, 2026, the same tags went into C-more 9.03, the EA9 editor 6.80 and C-more Micro 4.51. pycmore wrote a project and a file of screens for each program, and `spike/eap9/import_values.py` then changed the rows of the tags in both. For C-more 9.03, `convert_ea9` converted the project and the file. Each tag had one object, and the count of uses after OK in the Tag Name Database shows which tag the object uses. Each project also had a second PLC with the number 3 and the protocol 212.

On 2026-12-27, C-more 9.03 converted `fields.eap9`, a project of `write_ea9` and three sample projects of the EA9 editor, and in all five every tag of the user got a number from 10001 on, while the lower numbers, up to 1997, had only system tags.

The import used the tag of the project if both had the same value here, and added `NAME(1)` if one of these differed:

| What differs | 9.03 | EA9 | Micro |
| --- | --- | --- | --- |
| The case of the name, `Lower` against `LOWER` | adds | adds | adds |
| `X1` against `X001` | adds | adds | adds |
| `MemoryType` and `Address`, `DS1` + `0` against `DS` + `10` | adds | adds | adds |
| `Bit`, `Flag`, `ArrayStart` or `ArrayEnd` | adds | adds | adds |
| `DataType` or `Retentive` | adds | adds | adds |
| `DataCount` of a string | adds | adds | adds |
| `DataCount` of a Signed_int_16, 1 against 2 | uses | uses | adds |
| Internal against a PLC, both ways | adds | adds | adds |
| An internal tag with `C` + `7` in the cells against empty cells | adds | adds | adds |

- An internal tag whose cells are Null in the project is the same as one with empty cells in the file. This was tested in the EA9 editor and in C-more Micro.
- A tag with the same array, the same `Bit` or the same `Flag` on both sides is the same tag.
- A tag of the second PLC with the same cells was used. A tag that the project lacked went to that PLC.
- A tag that the project lacks is added, also at the address of another tag. No run changed a row of the devices.

## The address of a PLC

On December 26, 2026, `tests/test_cli_add_screens_programs_live.py` imported a file whose PLCs had the names, the numbers and the drivers of the project, but other addresses. All three programs used the tags of the project. They added no PLC, and each column of the table `Device` had the same value before and after:

| The PLC | The file has | The project has | Program |
| --- | --- | --- | --- |
| A CLICK on Ethernet | 192.0.2.99 | 192.0.2.10 | all three |
| A Productivity on Ethernet | 192.0.2.98 | no address | all three |
| A CLICK on the serial port | station 4 | station 3 | all three |
| The same CLICK | serial port 2 of the panel | serial port 1 | EA9 and Micro |

So an import keeps the address of the project, also an empty one, and shows no message about it. For C-more 9.03, the column "The file has" is that of the `.eap9` file, before C-more converted it. That file had the serial port 1, because a CM5-T7W has no port 2. No run had another PLC port on Ethernet.

## Messages, recipe sheets and screen numbers

Runs on the same day in the EA9 editor and in C-more Micro showed this:

- **The messages of C-more Micro.** The project had 1 Idle, 2 Old and 9 Nine. The file had 1 Idle, 2 Running and 5 New. Without the tick at Message Database, the project kept its three messages and got none. With the tick, it had 1 Idle, 2 Old, 5 New, 9 Nine, 10 Idle and 11 Running.
- **A recipe sheet in the EA9 editor.** A sheet with a taken name and other values came in as `Drinks(1)`, and the imported button opened that one. A sheet with the same values was not added again. For the sheet `Lower` with the values of the project's `lower`, the editor added no sheet, and the button kept the name `Lower`. Nobody has tested whether a panel finds the sheet then.
- **A taken screen number.** Both programs gave the screens 1 and 2 of the file the free numbers 3 and 4. A button to screen 2 still went to screen 2, the old one. The screen 60 kept its number.
- **The files of the screens.** Both programs keep each screen in `Scr<number>.tmp` in the working folder. Nobody has tested whether they delete the file with the screen.
- **The panel.** C-more Micro imported a screen for 480 x 272 pixels into a project for 272 x 480 without a message.

## Not tested

- A project that has a name twice, in different case.
- The `DeviceID` that C-more gives a CLICK that you add in the Protocol Manager.
- A CLICK on the serial port that you add in C-more.
- A PLC whose name differs from that of the file only in case.

## The panel size

No plain file in C-more's working folder has the panel type. `_Header.ini` is the same for a project
of 800 x 480 pixels and one of 480 x 272. No table of `EA_.mdb` is about the panel, and C-more's
main window shows no text with the type of the project's panel.

The picture of the open screen has the size. C-more paints the screen with grey around it, and
`pycmore screenshot` finds the edge. That works only at the zoom of 100% and if the whole screen is
in view.

On December 22, 2026, screens of 800 x 480 pixels went into a project of 480 x 272. C-more showed no
message, did not scale the objects, and left the project's own objects unchanged.
`tests/test_cli_add_screens_live.py` makes the same import with projects of this repo.

In the EA9 editor, the window `AfxFrameOrView100u` shows the screen at its top left corner, with the same grey around it.
The window also has a frame and scroll bars. C-more Micro showed a screen of 272 x 480 pixels at 200%, and its window was
too small for the whole screen. So pycmore does not measure the panel there.
