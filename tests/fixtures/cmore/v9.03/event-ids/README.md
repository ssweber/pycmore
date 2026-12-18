# Event numbers (issue #55)

`EA_.mdb`, the database of an open project, gives each event's trigger an `EventID` and each of its actions an `ActionID`. One run of `tests/event_id_runs.py` read these numbers after each step of its cases and wrote them to `event_ids.json`. It worked on copies of `../base/base_T7W.cmpv` and `../fixture.cmpv`:

```text
uv run python -m tests.event_id_runs OUT
```

`ids` holds the rows of each table that is not empty. A row of `Alarm` is `AlarmID` (the event number), `EventType`, `EventID` and `Action`. `Action` lists each action's type, `ActionID` and check box. A row of any other table is the `AlarmID` and the `EventID` or `ActionID`.

`tests/test_event_id_evidence.py` checks that the file comes from the cases in `event_id_runs.py`, and that every import in it follows the rule below.

C-more 9.03 wrote the numbers in every import step and every Event Manager step. In four cases the run itself then changed the rows with SQL, in the steps `Delete` and `Renumber`: `gaps`, `larger_elsewhere`, `larger_first` and `issue_55`. The states before the import in those four cases are the run's, not C-more's. The import after them is C-more's.

`git.sha` in the file names a commit of the branch for issue #55, which was squashed. `tests/event_id_runs.py` and `devtools/` are the same in the squashed commit.

## The rule

An Event Manager import numbers each trigger table and each action table on its own, from 1:

1. First come the events that the project already had, in the order of their event numbers. C-more writes new numbers into their rows, so gaps close. An event that the import overwrites keeps its place in this order.
2. Then come the added events. After a Simple import they are in the order of the file. After an All import they are in the order of their event numbers.

So an added event with a tag trigger and one Alarm action gets an `EventID` one more than the number of other rows in `AlarmEventTag`, and an `ActionID` one more than the number of other rows in `AlarmActionAlarm`. Two tables can hold the same number.

## What each case shows

The `EventID` and `ActionID` columns are those of the added events, in the order of the file. The last four columns are what other rules would give the first added event.

| Case | State before the import | Added | `EventID` | `ActionID` | Largest in the table + 1 | Largest in all tables + 1 | Rows in all tables + 1 | First free in the table |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `mixed`, step 2 | Every trigger type, and every action type but Mail and FTP | 20, 21 | 3, 4 | 3, 4 | 3, 3 | 3, 6 | 8, 19 | 3, 3 |
| `others_only`, step 2 | Three tag combination triggers with Sound actions | 20 | 1 | 1 | 1, 1 | 4, 4 | 4, 4 | 1, 1 |
| `boxes_only`, step 2 | Two tag triggers with Message Box actions | 20 | 3 | 1 | 3, 1 | 3, 3 | 3, 3 | 3, 1 |
| `gaps`, step 4 | Set by the run: numbers 1, 3, 4 and 5 in both tables | 6 | 5 | 5 | 6, 6 | 6, 6 | 5, 5 | 2, 2 |
| `larger_elsewhere`, step 4 | Set by the run: 1 and 2 in both tables. A tag combination trigger has 40, and its Sound action has 60. | 20 | 3 | 3 | 3, 3 | 41, 61 | 4, 4 | 3, 3 |
| `larger_first`, step 3 | Set by the run: event 1 has `EventID` 30 and `ActionID` 50. Events 2 and 3 have 2 and 3. | 20 | 4 | 4 | 31, 51 | 31, 51 | 4, 4 | 1, 1 |
| `issue_55`, step 5 | Set by the run: the kinds and the order of the numbers of the project in issue #55, with two Alarm events instead of 16 | 20 | 5 | 3 | 5, 3 | 6, 6 | 6, 6 | 5, 3 |

In the other cases:

- `fixture`: the same as `mixed`, in a project whose events were added in C-more's dialogs.
- `file_order` and `file_order_all`: the order of the added events, and the new numbers of the old ones.
- `overwrite`: an import gives event 2 another trigger and another action. Event 2 leaves `AlarmEventTag` and `AlarmActionAlarm`, and the events after it move up.
- `event_manager`: the run deletes an event with the Delete button of the Event Manager, and adds one with Copy and Paste. After OK, C-more had numbered the rows from 1 without a gap, as an import does.

In `gaps` and `larger_elsewhere`, the Event Manager was opened and closed with OK, with no change. The numbers stayed as they were.

## Types

The `mixed` import shows the number of these types. `EventType` is 0 for a tag, 1 for a date and time, 2 for a screen and 3 for a tag combination. The action types in `Action` are 0 Alarm, 1 Tag, 2 Tag Copy, 3 Sound, 4 Screen Capture, 7 Backlight, 8 Screen Change, 9 Message Box and 10 Math.

## Not tested

- A project with Mail or FTP actions, and the numbers of these two action types.
- An import with Overwrite Existing Event Manager off.
- Add and Edit in the Event Manager.
- How a project gets numbers such as those of issue #55, where a tag combination trigger has 19 and the tag triggers have 1 to 18. C-more wrote no such numbers in these runs. The run wrote them itself in the case `issue_55`.
- A database in which `AlarmEventTag` or `AlarmActionAlarm` has a row that `Alarm` does not list.
- A CM5-T4W project.
