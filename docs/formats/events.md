# Event Manager, Simple (Alarm Only) layout

`pycmore.events` reads and writes the file that C-more writes with Event Manager, Export, Simple (Alarm Only). Event Manager, Import reads the same layout. The fixtures are `fixture_events_simple.XLS` and `EvtMgr_simple.XLS` in `tests/fixtures/cmore/v9.03/`. The first is built for the field-mapping test. The second is an export of a sample project.

```python
from pycmore import (
    AlarmAction,
    Event,
    Tag,
    TagTrigger,
    format_events_xls,
    read_events_xls,
    write_events_xls,
)

events = read_events_xls("fixture_events_simple.XLS")  # {1: Event(...), ...}
write_events_xls("out.xls", events)  # the rows that C-more wrote; returns 4

speed = Tag("Speed SP", "Signed_int_16", "DS7", "DEV001", 113)
events[5] = Event(
    number=5,
    name="Speed out of range",
    trigger=TagTrigger.for_tag(speed, "Outside", -120, 1500),  # data type S16
    alarm=AlarmAction(texts=["Speed out of range"]),  # languages 2 to 9 are ""
)
data = format_events_xls(events)  # the bytes of the file
```

`read_events_xls` returns a dict keyed by event number, in file order. It raises `ValueError` if two rows have the same `EventNo`. `format_events_xls` and `write_events_xls` accept that dict or any iterable of `Event` objects, write the events in the order given, and raise `ValueError` if two events have the same number. `format_events_xls` returns the bytes of the file. `write_events_xls` returns the number of events written.

## File

- A BIFF8 `.xls` workbook with one sheet, `EventMgr`.
- Every cell is a text cell, not a number cell. A number is written in decimal digits, and a flag is `True` or `False`. `read_events_xls` rejects a number cell.
- The rows are:
  1. The header, with 31 column names.
  2. A row that starts with `_DO NOT MODIFY THIS ROW_` and holds 256 asterisks in each of the columns `Text1` to `AlarmBackBlink`.
  3. One row for each event.
  4. Three empty rows.
  5. A row that holds `End Of Record (DO NOT MODIFY THIS ROW)` in its first cell.

## Columns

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
| `AlarmTextColor`, `AlarmBackColor` | `Event.alarm.text_color`, `back_color` | Signed 32-bit ARGB integers, for example `-16777216` for black. See `pycmore.colors.Color`. |
| `AlarmTextBlink`, `AlarmBackBlink` | `Event.alarm.text_blink`, `back_blink` | `True` or `False` |

`read_events_xls` raises `ValueError` for a cell in `Week` to `EveryMin`, and for any row between the first empty row and the `End Of Record` row that is not empty.

## Trigger data types and states

`TriggerDataType` and `TriggerState` have one member for each value that `fixture_events_simple.XLS` holds:

| Enum | Members |
| --- | --- |
| `TriggerDataType` | `DISCRETE` (`D`), `SIGNED_INT_16` (`S16`), `SIGNED_INT_32` (`S32`) |
| `TriggerState` | `ON`, `OFF`, `OUTSIDE_RANGE` (`Outside`), `INSIDE_RANGE` (`Range`) |

`TagTrigger` accepts a member or its text and stores the member. It raises `ValueError` for any other text and lists the known values in the message, so `read_events_xls` refuses a file with another value. C-more may write other values. Add a member when a C-more file shows its text.

`TagTrigger.for_tag(tag, state, limit_min, limit_max)` returns a trigger on a `Tag`, with the trigger data type of the tag's data type: `D` for `Discrete`, `S16` for `Signed_int_16` and `S32` for `Signed_int_32`. It raises `ValueError` for a tag of another data type, because no file shows the trigger data type for it.

## What C-more never exports

- The event's Enable flag. An event that is disabled in C-more exports with `Valid` True. Event 3 of the fixture is one.
- Any action other than Alarm. Event 4 of the fixture also has a Sound action, and its row shows only the Alarm action (unchecked, so `Valid` is False). A program that reads this layout and writes it back to C-more loses the Enable flag and every other action of each event.
- A Date & Time trigger. C-more greys out the Alarm action for that trigger.

## What Import does

The round trips of issue #16 imported the events of `tests/event_candidates.py` into CM5-T4W and CM5-T7W projects. Both panels gave the same results. The runs are in `tests/fixtures/cmore/v9.03/roundtrip/`, and their README lists them.

C-more imported the events of `build_candidate_events` unchanged. They hold unicode, commas, quotes and semicolons in names and texts, an empty name, empty texts, every flag value, the colors black and white, and the full `S16` and `S32` ranges.

C-more refused these events with a row in its import log, and it imported the other events of the file:

- A name of more than 40 characters: "EventName is an illegal character string."
- An alarm text of more than 64 characters, in any language: "The maximum number Text1 characters was exceeded." The message names the column.
- An event whose tag the project lacks: "Unable to add to Event Manager Database."
- An event number that the project or an earlier row of the file holds, with Overwrite Existing Event Manager off: "Unable to add to Event Manager Database. Event with Event No 40 is already exists Event Manager Database." With Overwrite on, C-more replaced an event that the project held. No run tested a number that appears twice in one file with Overwrite on.

C-more dropped event 1000 and wrote no row about it in its import log. It imported event 999. Do not write an event number above 999.

`format_events_xls` and `write_events_xls` do not check these limits. They refuse two events with the same number.

## Not confirmed

- The values of `TagDataType` and `AlarmState` other than those in the fixtures. `TriggerDataType` and `TriggerState` do not hold them yet.
- A Floating PT 32 range. `limit_min` and `limit_max` are integers, so `read_events_xls` raises `ValueError` for a decimal limit.
- Whether Import accepts an event whose only action is an unchecked Alarm action.
