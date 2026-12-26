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

`add-screens` goes by these runs. It accepts a tag only if its CLICK has the same name and the same number in the project. If the file and the project have only one CLICK each, the name can differ. It also refuses a CLICK with another address than in the project. These runs did not test addresses. `tests/test_cli_add_screens_live.py` imports such a file.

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

## Not tested

- An array, and a tag that uses a bit of a word.
- A PLC that is not a CLICK.
- A project that has a name twice, in different case.
- The `DeviceID` that C-more gives a CLICK that you add in the Protocol Manager.
- A CLICK on the serial port that you add in C-more.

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
