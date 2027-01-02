# Known limits

## What works with what

| | C-more 9.03 | EA9 editor 6.80 | C-more Micro 4.51 |
|---|---|---|---|
| Panels | CM5 | EA9 | EA3-T4CL and EA3-T6CL |
| Import screens from Python | yes, after `convert-screens` | yes | yes |
| Turn an old project into a script | no, because `.cmpv` files are encrypted | yes | yes |
| `pull`, `diff`, `push`, `undo` | tags, messages, alarms | tags, messages, alarms | tags, messages |
| `pull`, `diff`, `push` with `--alarms` | no | no | [alarms of a saved project](guides/screens-micro.md#change-the-alarms-of-a-project) |
| `add-screens` | yes | yes | yes |
| `screenshot` | yes | no | no |

pycmore works with these versions of the programs only. You need Windows. Only the preview, `check-languages` and [the files from Python](guides/files.md) work on any system.

AutomationDirect did not make pycmore and does not support it.

## PLCs

| PLC | Make tags in Python | Change tags with `push` | Warnings about addresses |
|---|---|---|---|
| CLICK, Productivity, Do-more and BRX (built-in memory) | yes | yes | yes |
| DirectLOGIC (ECOM, K-Sequence), Modbus TCP, MicroLogix (EtherNet/IP), Siemens S7 (Ethernet) | no | yes | no |
| Any other | no | no | no |

- If pycmore cannot make the tags, take them [from your project](guides/screens-tags.md#a-modbus-device-or-another-plc).
- **Without warnings about addresses**, check yourself that no two tags have one address, and that no button writes to an address that is read-only.

## Panels

- **One project of test screens has run on a panel**, a CM5-T4W. Everything else was tried only in the programs and in the simulators of C-more 9.03, the EA9 editor and C-more Micro.
- **Most imports were for** a CM5-T4W, a CM5-T7W or an EA3-T4CL.
- **On the other panels and in portrait**, only the places and the sizes of a few objects were checked, in the programs.
- **Nobody has tried an import** into a project for an EA9-T8CL, an EA9-T12CL or a panel whose name ends in `-R`.
- **A C-more Micro shows only 7 digits** of a `Floating_PT_32` number, and the decimals count too. With `decimals=1`, 1,234,567.8 shows as 234567.8. From 10,000,000 on, it shows 0. This is from the simulator of the EA3-T4CL.
- **An EA9 panel also shows only the last 7 digits** if you pass `exponents=False` to `Panel`. With `decimals=1`, 12,345,678 shows as 345678.0. A CM5 shows `#######`. This is from the simulators.
- **Not every missing first digit gives a warning.** pycmore warns only from `decimals=3` on, or about too few `digits=`. For a CM5, it warns only about too few `digits=`. In your own calls, only a `numeric_display` or a `numeric_entry` without `limits=` gets these warnings. So pycmore never warns that the PLC can send a number outside your `limits=`. With scaling or a tag that sets the point, `decimals=3` gives none either.
- **On an EA9 panel, a ring shows the nearest limit** when the number is outside `limits=`, for example 100 for 120. A ring is a `bar` with a look such as `"circle_1"`. Pass wider limits, or put a `numeric_display` next to it. This is from the simulator of the EA9 editor.
- **A narrow `slider` on a CM5 can show no digits** if its `Floating_PT_32` tag holds a number far outside `limits=`, such as -44,444,444, when the screen opens. The digits come back when the screen opens again with a number inside `limits=`. Make the slider wider. This is from the simulator of C-more 9.03.
- **The ON text of a `switch` does not blink on a CM5**, even if you set `on.text_blink`. This is from the simulator of C-more 9.03.
- **Keep the edge of a gauge band inside `limits=`** if the edge comes from a tag. If both edges are below the range, C-more 9.03 draws neither band, and the EA9 editor can draw the edge in the middle of the scale. This is from the simulators.

## What the command does not write

Do these in C-more, then run `pull` again:

- Delete a tag, a message or an event. `push` never deletes, and `undo` deletes only what the last push added.
- Rename a tag. If you change a name in `tags.csv`, `push` adds a second tag.
- Change an object on a screen, or a system tag.
- Change the data type of a tag that an event or an object uses.
- Disable an event. **`push` enables each event that it adds or updates**, and `diff` says so first.

`push` also refuses these, or `pull` leaves them out:

| Record | What the command cannot handle |
|---|---|
| Tag | A CLICK address in the bank SC, SD, XD or YD, or a bit of a CLICK address, such as `DS9/03` |
| Tag | A name or an address with a character that the Windows-1252 code page does not have |
| Message or alarm text | An embedded value, which shows the live value of a tag in the text |
| Event | A trigger that is a date and time, a screen, a string tag or a combination of tags |
| Event | Any action other than one Alarm whose check box is on |

For other events, use [C-more's import files](guides/files.md). If `push` says that an event number is taken, see [Command details](guides/command-details.md#if-an-event-number-is-already-taken).

## Sizes

| Value | Limit |
|---|---|
| Tag name | 128 characters |
| `Ascii_String` tag | 2 to 128 characters, an even number |
| Message number | 1 to 999 |
| Message text | 200 characters |
| Text size of a message | 1 to 500 |
| Sound repeat of a message | 0 to 10. C-more exports 0 for a sound that loops. |
| Event number | 1 to 999 with the command, up to 999 in the Simple layout. The All layout has no such limit. |
| Event name | 40 characters with the command and in the Simple layout |
| Alarm text | 64 characters |

A Productivity has [its own limits for strings](formats/tags.md#strings). C-more Micro has [tighter limits](guides/command-details.md#the-rules-for-c-more-micro): tag names in capitals, for example, and message numbers up to 255.

## What nobody has tested

- `volume`, `brightness`, `qr`, translations, and a `system_button` that turns the screen off, in the simulator of the EA9 editor.
- A panel with a C-more Micro project whose alarms `push --alarms` or `write_micro_alarms` changed. C-more Micro opens such a project.
- What C-more does with a tag CSV that has two names which differ only in case. `push` refuses such a name.
- `push` with a new event in a project that has a Mail or FTP action.

[File formats](formats/index.md) lists what is not confirmed about each file.

## Undo a push

[Undo and recovery](guides/recovery.md) has the steps, also for when `undo` refuses.

### Put back the backup of the database

The steps are in [Undo and recovery](guides/recovery.md#put-back-the-backup-of-the-database).

## C-more may save by itself

[This table](guides/recovery.md#c-more-can-save-by-itself) says when, for each program.

## Language Edit can crash C-more

[Translations](guides/translations.md#language-edit-can-crash-c-more) says which imports cause this, and what to do before a push.
