# Event Manager

`pycmore.events` reads and writes the two files that C-more writes with Event Manager, Export:

- Simple (Alarm Only): one row for each event, with a tag trigger and its Alarm action. `read_events_xls`, `write_events_xls` and `format_events_xls` handle this layout.
- All: one row for each event's trigger and one row for each of its actions. `read_events_all_xls`, `write_events_all_xls` and `format_events_all_xls` handle this layout.

Event Manager, Import reads both layouts. Pick All or Simple(Alarm) in its dialog to match the file.

```python
from pycmore import (
    AlarmAction,
    Device,
    Event,
    ScheduleTrigger,
    SoundAction,
    TagAction,
    TagTrigger,
    format_events_xls,
    read_events_all_xls,
    read_events_xls,
    write_events_all_xls,
)

events = read_events_xls("fixture_events_simple.XLS")  # {1: Event(...), ...}
everything = read_events_all_xls("fixture_events_all.XLS")  # every action of each event

speed = Device("click").tag("Speed SP", "DS7")
events[5] = Event(
    number=5,
    name="Speed out of range",
    trigger=TagTrigger.for_tag(speed, "Outside", -120, 1500),  # data type S16
    actions=[AlarmAction(texts=["Speed out of range"])],  # languages 2 to 9 are ""
)
data = format_events_xls(events)  # the bytes of a Simple-layout file

start = Event(
    number=6,
    name="Weekday start",
    trigger=ScheduleTrigger(["MON", "TUE", "WED", "THU", "FRI"]),
    actions=[SoundAction(repeat=2), TagAction("Run, Lamp", on=True)],
)
write_events_all_xls("out.xls", [events[5], start])  # returns 2
```

An `Event` holds a number, a name, a trigger and a tuple of actions in the order of the Sequence List. A new event has one `AlarmAction` with its defaults. `Event.alarm` returns the first `AlarmAction` of the event, or None.

Each reader returns a dict keyed by event number, in file order, and raises `ValueError` if two events have the same number. Each writer accepts that dict or any iterable of `Event` objects and writes the events in the order given. It raises `ValueError` if two events have the same number. `format_*` returns the bytes of the file, and `write_*` returns the number of events written.

The Simple writer raises `ValueError` for an event whose trigger is not a `TagTrigger`, or whose actions are not exactly one `AlarmAction`. Write such an event with the All writer.

## Limits

Each writer takes a keyword-only `check_limits`, True by default. With it on, the writer raises `ValueError` for a value past a limit that C-more showed in a round trip, and writes nothing. The message names the event, the field, the size and the limit. Pass `check_limits=False` to write the value anyway, for example to probe C-more. The writers always refuse a control character, such as a zero byte.

| Limit | Simple writer | All writer | What C-more did past it |
| --- | --- | --- | --- |
| Alarm text, in each language | 64 characters | 64 characters | Refused the event with a log row: "The maximum number Text1 characters was exceeded." |
| Event name | 40 characters | none | The Simple import refused the event with a log row: "EventName is an illegal character string." The All import accepted 60 characters. |
| Event number | 999 | none | The Simple import dropped event 1000 with no log row. The All import accepted events 0 and 1000. |
| Actions of one event | | 16 | The All import kept the first 16 and dropped the rest with no log row. |
| Alarm, Sound, Screen Capture, Backlight and Screen Change actions | | one of each type in an event | For each of these types, the All import kept an event's first action and dropped the others with no log row. It kept two or more Message Box, Tag, Tag Copy and Math actions in one event. |

The writers count an alarm text without its complete embedded values (`<!<` to `!>`). C-more counts the text after it expands an embedded value, so the writer cannot know the full length.

With `check_limits` on, the All writer also refuses these events, which C-more refused with a log row in the `events_all_refusals` runs:

- An event with no checked action: "Unable to add to Event Manager Database. No action is registered for the trigger." C-more refused an event with no action and an event whose only action was unchecked.
- A `ScheduleTrigger` with no day: "Week is an illegal character string."
- A `TagCombinationTrigger` of one tag, or with a `combination` outside the numbers that C-more accepted for its tag count (see [Triggers](#triggers)): "ConditionNum Data Range Error." or "CombinationType Data Range Error."
- A `SoundAction` whose `repeat` is not 0 to 10. C-more refused 11 and -1: "SoundRepeat Data Range Error."
- Any `FTPAction`. C-more refused every FTP action that a run imported: "SendAddress is an illegal character string." pycmore cannot check an FTP action's fields until a run imports one.

The rest of this page describes what each import did with a file. The runs are in `tests/fixtures/cmore/v9.03/roundtrip/`, and their README lists them. The Mail run used a copy of a C-more sample project, because the base projects have no address book. Its `result.json` is `tests/fixtures/cmore/v9.03/events-all/mail_import_export.result.json`.

## Simple layout

The fixtures are `fixture_events_simple.XLS` and `EvtMgr_simple.XLS` in `tests/fixtures/cmore/v9.03/`. The first is built for the field-mapping test. The second is an export of a sample project.

### File

- A BIFF8 `.xls` workbook with one sheet, `EventMgr`.
- Every cell is a text cell, not a number cell. A number is written in decimal digits, and a flag is `True` or `False`. `read_events_xls` rejects a number cell.
- The rows are:
  1. The header, with 31 column names.
  2. A row that starts with `_DO NOT MODIFY THIS ROW_` and holds 256 asterisks in each of the columns `Text1` to `AlarmBackBlink`.
  3. One row for each event.
  4. Three empty rows.
  5. A row that holds `End Of Record (DO NOT MODIFY THIS ROW)` in its first cell.

### Columns

| Column | Field | Values in the fixtures |
| --- | --- | --- |
| `EventNo` | `Event.number` | 1 to 4 |
| `EventName` | `Event.name` | |
| `TagName` | `Event.trigger.tag_name` | |
| `TagDataType` | `Event.trigger.data_type`, a `TriggerDataType` | `D` (Discrete), `S16`, `S32` |
| `AlarmState` | `Event.trigger.state`, a `TriggerState` | `ON`, `OFF`, `Outside` (Outside Range), `Range` (Inside Range) |
| `LimitMin`, `LimitMax` | `Event.trigger.limit_min`, `limit_max` | `0` and `4294967295` when the event has no range. The sample project holds `0` and `0`. |
| `Week` to `EveryMin` | none | Empty in every row. They belong to a Date & Time trigger. |
| `Valid` | `Event.alarm.enabled` | The check box of the Alarm action in the Sequence List |
| `Text1` to `Text9` | `Event.alarm.texts` | One alarm text for each language. An unused language is empty. `AlarmAction` accepts up to nine texts and fills the rest with "". |
| `Log` | `Event.alarm.show_in_list` | "Show in Alarm List" |
| `Confirmation` | `Event.alarm.require_confirmation` | "Require Confirmation" |
| `AlarmSave` | `Event.alarm.save_to_sd` | "Save file to SD1" |
| `AlarmDisplay` | `Event.alarm.show_banner` | The banner |
| `AlarmTextColor`, `AlarmBackColor` | `Event.alarm.text_color`, `back_color` | Signed 32-bit ARGB integers, for example `-16777216` for black. See `pycmore.colors.Color`. A file from the EA9 editor has palette numbers here. See [Colors in a file from the EA9 editor](#colors-in-a-file-from-the-ea9-editor). |
| `AlarmTextBlink`, `AlarmBackBlink` | `Event.alarm.text_blink`, `back_blink` | `True` or `False` |

`read_events_xls` raises `ValueError` for a cell in `Week` to `EveryMin`, and for any row between the first empty row and the `End Of Record` row that is not empty.

### Colors in a file from the EA9 editor

The EA9 editor 6.80 writes a color as a number from 0 to 127. It is the number of a color in the EA9 palette: 0 is black and 24 is yellow. The rest of the file is as C-more 9.03 writes it, so nothing else in it shows which program wrote it.

`read_events_xls` and `read_events_all_xls` look at every alarm color of the file. If each one is a number from 0 to 127, they return the colors of the palette. In a file from C-more 9.03, such a number would be an invisible color.

For the same reason, the writers refuse events whose alarm colors are all invisible with an ARGB number from 0 to 127. Pass `check_limits=False` to write them anyway. `read_events_xls` then reads them as palette colors.

pycmore writes only ARGB numbers. The EA9 editor refused an event with such colors, in the Simple and in the All layout. Its log said `AlarmTextColor Data Range Error`.

### What the Simple export leaves out

- The event's Enable flag. An event that is disabled in C-more exports with `Valid` True. Event 3 of the fixture is one. Neither layout holds the Enable flag.
- Every action other than Alarm. Event 4 of the fixture also has a Sound action. Its row shows only the Alarm action (unchecked, so `Valid` is False). Read the All layout to keep the other actions.
- An event with a trigger other than a tag. C-more greys out the Alarm action for a Date & Time trigger.

### What the Simple import does

The round trips of issue #16 imported the events of `tests/event_candidates.py` into CM5-T4W and CM5-T7W projects. Both panels gave the same results.

C-more imported the events of `build_candidate_events` unchanged. They hold unicode, commas, quotes and semicolons in names and texts, an empty name, empty texts, every flag value, the colors black and white, and the full `S16` and `S32` ranges.

C-more refused each of these events with a row in its import log. It imported the rest of the file.

- A name or an alarm text past the limits in the table above.
- An event whose tag the project lacks: "Unable to add to Event Manager Database."
- An event number that the project or an earlier row of the file holds, with Overwrite Existing Event Manager off: "Unable to add to Event Manager Database. Event with Event No 40 is already exists Event Manager Database." With Overwrite on, C-more replaced an event that the project held. No run tested a number that appears twice in one file with Overwrite on.

## All layout

The fixtures are in `tests/fixtures/cmore/v9.03/`:

- `fixture_events_all.XLS`: the All export of the fixture project, built for the field-mapping test. Its events have tag triggers, Alarm actions and one Sound action.
- `EvtMgr_all.XLS`: the All export of C-more's Event Manager sample project. It holds Alarm, Tag, Tag Copy, Sound, Message Box, Screen Capture and Screen Change actions, and Tag, Date & Time and Screen triggers.
- `events-all/mail_import_export.XLS`: C-more's export after it imported three Mail actions into a copy of a sample project with an address book.

Each trigger and action type has this ground truth:

| Type | Ground truth |
| --- | --- |
| `EventTag`, `Alarm`, `Sound` | The field-mapping fixture, `EvtMgr_all.XLS` and the `events_all` round trip |
| `EventDate`, `EventScreen`, `Tag`, `TagCopy`, `MessageBox`, `ScreenCapture`, `ScreenChange` | `EvtMgr_all.XLS` and the `events_all` round trip |
| `EventTagCombination`, `Backlight`, `Math` | The `events_all` round trip only: C-more exported what pycmore wrote. No C-more file shows these fields with distinct values, so a reader and writer that swap two of them would pass. |
| `Mail` | One import and export in a sample project: `Title1`, `Message1` and an empty `AttachedFileInfo`. No run tried the other titles and messages or an attachment. |
| `FTP` | The schema row only. C-more refused every FTP action that a run imported. |

No file that C-more wrote holds a byte-swap flag set to `True`. Event 124 of the `events_all` round trip sets `ByteSwap`, `SrcByteSwap` and `DstByteSwap` each on its own row, and C-more exported them unchanged.

### File

- A BIFF8 `.xls` workbook with one sheet, `EventMgr`. Every cell is a text cell.
- The header has 26 columns: `EventNo`, `EventType`, `EventName` and `Field1` to `Field23`. The meaning of each `Field` column depends on the row's type.
- Four schema rows follow the header, one for each trigger type. Each row holds the type in `EventType` and the names of its fields in the `Field` columns.
- Then comes the `_DO NOT MODIFY THIS ROW_` row, with 256 asterisks in each `Field` column.
- Eleven schema rows follow, one for each action type, with `Valid` in `EventName`.
- Then the events. An event's first row is its trigger, numbered `<event>-00`, with the event name in `EventName`. One row follows for each action, numbered `<event>-01`, `<event>-02` and so on. An action row holds `True` or `False` in `EventName`. That cell is the action's check box in the Sequence List, the action's `enabled` field.
- Three empty rows and the `End Of Record (DO NOT MODIFY THIS ROW)` row end the file.

`read_events_all_xls` checks every schema row against C-more's. It raises `ValueError` for a row out of order, an unknown type, a trigger type on an action row, a cell past the type's last field, and a number cell. The message names the file, the row and the column.

### Triggers

| `EventType` | Class | Fields |
| --- | --- | --- |
| `EventTag` | `TagTrigger(tag_name, data_type, state, limit_min, limit_max)` | `TagName`, `TagDataType`, `AlarmState`, `LimitMin`, `LimitMax` in `Field1` to `Field5` |
| `EventDate` | `ScheduleTrigger(days, start_time, end_time, all_day, every_hour, every_minute)` | `Week`, `StartTime`, `EndTime`, `AllDayEvent`, `EveryHour`, `EveryMin` in `Field6` to `Field11` |
| `EventScreen` | `ScreenTrigger(screen_number, when)` | `ScreenNumber`, `WhenScreenIs` in `Field12` and `Field13` |
| `EventTagCombination` | `TagCombinationTrigger(combination, tags)` | `ConditionNum`, `CombinationType`, then five fields for each tag in `Field3` to `Field22` |

- `TriggerDataType` holds the codes of C-more's tag data types: `D`, `S16`, `S32`, `U16`, `U32`, `B16` and `B32` (BCD), `F32` and `A` (Ascii). C-more accepted each code but `A` in a Tag trigger. The code must match the tag's data type: C-more refused an `S32` trigger on an `S16` tag with "TagDataType Data Range Error." `TagTrigger.for_tag` picks the code from a `Tag`.
- A limit is an int, or a float for an `F32` tag. C-more accepted `-1.5` and `2.5`. The writers write a float in decimal digits with a decimal point, such as `0.00001` or `2.0`.
- `ScheduleTrigger.days` holds `Weekday` members. The trigger stores them from Sunday to Saturday, the order of C-more's exports. C-more refused an empty `Week`, and the All writer refuses a trigger with no day.
- C-more exports a time as `H:MM` padded with spaces to eight characters, such as `8:00    `. pycmore writes the same.
- `ScreenTrigger.when` is `ScreenState.OPENED` or `ScreenState.CLOSED`. The screen must exist in the project: C-more refused screen 99 with "The project does not have a screen with the target number."
- `TagCombinationTrigger` holds one to four `TagTrigger` conditions. C-more accepted a `CombinationType` of 1 and 2 for two tags, 3 to 6 for three tags and 7 to 11 for four tags. It refused one tag, 3 for two tags, 2 and 7 for three tags, and 6 and 12 for four tags. The All writer refuses these and any other number outside the accepted range.

### Actions

| `EventType` | Class | Fields |
| --- | --- | --- |
| `Alarm` | `AlarmAction` | The same fields as the Simple layout, from `Text1` |
| `Tag` | `TagAction(tag_name, data_type, on, value, value_format, byte_swap)` | `TagName`, `TagDataType`, `WriteState`, `WriteValue`, `DataType`, `ByteSwap` |
| `TagCopy` | `TagCopyAction(source, source_data_type, destination, destination_data_type, source_byte_swap, destination_byte_swap)` | `SrcTagName`, `SrcTagDataType`, `DstTagName`, `DstTagDataType`, `SrcByteSwap`, `DstByteSwap` |
| `Sound` | `SoundAction(sound_file, repeat)` | `SoundFile`, `SoundRepeat` |
| `ScreenCapture` | `ScreenCaptureAction(screen_number, file_name, quality)` | `ScreenNumber`, `SaveFileName`, `CaptureQuality` |
| `Mail` | `MailAction(address, titles, messages, attachment)` | `SendAddress`, `Title1` to `Title9`, `Message1` to `Message9`, `AttachedFileInfo` |
| `FTP` | `FTPAction(address, file)` | `SendAddress`, `SendFileInfo` |
| `Backlight` | `BacklightAction(on)` | `Backlight`: `ON` or `OFF` |
| `ScreenChange` | `ScreenChangeAction(screen)` | `ScreenChange`: a screen number or a `SpecialScreen` |
| `MessageBox` | `MessageBoxAction(icon, titles, texts)` | `Icon`, `Title1` to `Title9`, `Text1` to `Text9` |
| `Math` | `MathAction(tag_name, formula, number_format)` | `TagName`, `DataType`, `Formula` |

Every action class also has `enabled`, the action's check box. The values below are the ones that C-more accepted or refused in a run:

- `TagAction.value_format` is a `ValueFormat`. It must suit the tag. C-more accepted `Discrete` for a bit, `Signed Decimal` for `S16`, `Unsigned Decimal` and `Octal` for `U16`, `Unsigned Decimal` for `U32`, `BCD` for `B16` and `B32`, `Floating Point` for `F32` and `Ascii String` for `A`. It refused `Octal` for `S16` and `BCD` for `U16`, with a log row that says "Data Type" does not match the data type of the tag. It refused the Hex values `1F` and `FFFF` for `U16`: "WriteValue Data Range Error." `on` is the `WriteState` column. `value` is text, written as given.
- `TagCopyAction`: C-more accepted copies between tags of one data type. It refused a copy from `U16` to `F32` with "DstTagDataType Data Range Error.DstTagName not found.", although the project had the `F32` tag.
- `SoundAction.repeat`: C-more accepted 0 to 10 and refused 11 and -1. The All writer refuses a value outside 0 to 10. An empty `sound_file` is the beep.
- `ScreenCaptureAction.quality`: C-more accepted 20, 40, 60, 80 and 100, the values that its dialog offers. A screen number other than 0 must exist in the project: C-more refused screen 99. It accepted screen 0.
- `MailAction.address` names entries of the project's address book. In the Mail run C-more accepted `No.1`, `No.2` and `No.1,No.2`, and refused `1` and `Mail1`: "SendAddress is an illegal character string."
- `ScreenChangeAction.screen` is a screen number that exists in the project, or `SpecialScreen.POWER_UP`, `PREVIOUS` or `FORWARD`. C-more refused screen 99 with "ScreenChange Data Range Error."
- `MessageBoxAction.icon` is a `MessageBoxIcon`: `INFORMATION`, `QUESTION`, `EXCLAMATION` or `ERROR`.
- `MathAction.formula` names a tag as `<Tag Name>`. `number_format` is a `MathFormat`, `Dec` or `Hex`. The `events_all` candidate writes formulas such as `SIN ( 1 ) ` and `1H`, and C-more exported them unchanged.

### What the All import does

The round trips of issue #11 imported the events of `tests/event_all_candidates.py` into CM5-T4W and CM5-T7W projects, after a tag import of the tags they name. Both panels gave the same results.

C-more imported the events of `build_candidate_events_all` unchanged, with no import log. They hold every trigger type, every trigger data type but `A`, decimal limits, every combination number at the ends of its range, every action type but Mail and FTP, every icon, special screen and capture quality, byte swaps, unchecked actions, an event of 11 actions with its Alarm action last, unicode, commas and quotes, and event 999.

C-more refused each event of `build_refused_events_all` with a row in its import log. The bullets above and the list under [Limits](#limits) quote its messages. `Event` accepts an empty `actions` and actions that are all unchecked, because the Simple layout reads such an event from C-more. The All writer refuses both.

## Not confirmed

- FTP. C-more refused every FTP action that a run imported, in a base project and in a sample project with an address book. `FTPAction` follows the schema row, not an export of an FTP action. `read_events_all_xls` reads FTP rows, and the All writer refuses an `FTPAction` unless `check_limits` is off.
- Mail: the fields past `Title1` and `Message1`, an attachment, what C-more does with a Mail action in a project with no address book, and whether an event keeps a second Mail action.
- `TagCombinationTrigger`, `BacklightAction` and `MathAction` field order. Only the `events_all` round trip covers them (see the ground-truth table above).
- The order of `Week`. The trigger writes the days from Sunday to Saturday, as C-more exports them. No committed run imported them in another order.
- Whether C-more rewrites a formula in another form, such as `1+2` or `SIN(1)`, and which tag forms it refuses. No committed run imported one.
- A capture quality other than 20, 40, 60, 80 and 100. No committed run imported one.
- `CombinationType` 0 for two tags. The All writer refuses it as below the accepted range, and no run imported it.
- Which combination each `CombinationType` stands for, such as "a AND b" or "(a OR b) AND c". The file holds only the number.
- Which check boxes of the trigger dialog `AllDayEvent`, `EveryHour` and `EveryMin` stand for, and their ranges. The defaults of `ScheduleTrigger` come from `ExportEventManager.ini` in the C-more install folder.
- A trigger on an Ascii tag. No run imported one.
- What a sound repeat of 0 does on the panel.
- A Hex value in a Tag action. C-more refused `1F` and `FFFF`. No run found a Hex value that it accepts.
- The Simple layout with a data type other than `D`, `S16` and `S32`, or with a float limit. The Simple writer writes them, but only All-layout runs imported them.
- Whether the All import accepts an enabled Alarm action on a Date & Time or Screen trigger. The C-more dialog greys out the Alarm action for those triggers.
