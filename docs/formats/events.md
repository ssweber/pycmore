# Event Manager, Simple (Alarm Only) layout

`pycmore.events` reads and writes the file that C-more writes with Event Manager, Export, Simple (Alarm Only). Event Manager, Import reads the same layout. The fixtures are `fixture_events_simple.XLS` and `EvtMgr_simple.XLS` in `tests/fixtures/cmore/v9.03/`. The first is built for the field-mapping test. The second is an export of a sample project.

```python
from pycmore.events import read_events_xls, write_events_xls

events = read_events_xls("fixture_events_simple.XLS")
write_events_xls("out.xls", events)  # the rows that C-more wrote
```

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
| `TagDataType` | `Event.trigger.data_type` | `D` (Discrete), `S16`, `S32` |
| `AlarmState` | `Event.trigger.state` | `ON`, `OFF`, `Outside` (Outside Range), `Range` (Inside Range) |
| `LimitMin`, `LimitMax` | `Event.trigger.limit_min`, `limit_max` | `0` and `4294967295` when the event has no range. The sample project holds `0` and `0`. |
| `Week` to `EveryMin` | none | Empty in every row. They belong to a Date & Time trigger. |
| `Valid` | `Event.alarm.enabled` | The check box of the Alarm action in the Sequence List |
| `Text1` to `Text9` | `Event.alarm.texts` | One alarm text for each language. An unused language is empty. |
| `Log` | `Event.alarm.show_in_list` | "Show in Alarm List" |
| `Confirmation` | `Event.alarm.require_confirmation` | "Require Confirmation" |
| `AlarmSave` | `Event.alarm.save_to_sd` | "Save file to SD1" |
| `AlarmDisplay` | `Event.alarm.show_banner` | The banner |
| `AlarmTextColor`, `AlarmBackColor` | `Event.alarm.text_color`, `back_color` | Signed 32-bit ARGB integers, for example `-16777216` for black. See `pycmore.colors.Color`. |
| `AlarmTextBlink`, `AlarmBackBlink` | `Event.alarm.text_blink`, `back_blink` | `True` or `False` |

`read_events_xls` raises `ValueError` for a cell in `Week` to `EveryMin`, and for any row between the first empty row and the `End Of Record` row that is not empty.

## What C-more never exports

- The event's Enable flag. An event that is disabled in C-more exports with `Valid` True. Event 3 of the fixture is one.
- Any action other than Alarm. Event 4 of the fixture also has a Sound action, and its row shows only the Alarm action (unchecked, so `Valid` is False). A program that reads this layout and writes it back to C-more loses the Enable flag and every other action of each event.
- A Date & Time trigger. C-more greys out the Alarm action for that trigger.

## Limits not confirmed

Issue #16 tests these in C-more with the events of `build_candidate_events` in `tests/event_candidates.py`.

- The largest event number, the longest event name, and the longest alarm text. The 256 asterisks of row 2 suggest 256 characters for a text.
- The values of `TagDataType` and `AlarmState` other than those in the fixtures.
- A Floating PT 32 range. `limit_min` and `limit_max` are integers, so `read_events_xls` raises `ValueError` for a decimal limit.
- What Import does with a tag that does not exist in the project, with a duplicate `EventNo`, and with Overwrite off.
- Whether Import accepts an event whose only action is an unchecked Alarm action.
