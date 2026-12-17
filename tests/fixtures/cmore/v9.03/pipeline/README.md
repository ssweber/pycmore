# Live pipeline runs (issue #17)

Each folder holds the `result.json` of one run of `devtools/cmore_runner.py pipeline` with C-more 9.03 (EA-PGM file version 9.3.0.111), on a copy of `../fixture.cmpv`, a CM5-T7W project. Both runs were made from commit `7bb248e` with a clean worktree, on December 17, 2026. After that commit, the files that `pipeline_candidates.py` writes did not change, and the runner changed in one way: it now checks that EA-PGM is still running after each session's Close Project. The committed runs did not have that check.

The files are not fixtures. `tests/pipeline_candidates.py` writes each one from dataclasses, and its docstring says how each file differs from the round-trip candidates:

```text
uv run python -m tests.pipeline_candidates OUT
```

`test_pipeline_evidence.py` checks that every file each run imported or compared has the sha256 of the file that `pipeline_candidates.py` writes today.

## What a run does

In one EA-PGM session, the runner opens the copy and exports the Tag Name Database (CSV), the Event Manager in the Simple and the All layout, the Message Database and Language Edit (`start_*`). It imports five files with overwrite off, in this order:

1. `tags.csv`: 36 tags, 20 on DEV001 and 16 internal.
2. `events_simple.xls`: events 31 to 34 and 999.
3. `events_all.xls`: events 101 to 124 and 998.
4. `messages.xls`: messages 20 to 26 and 255.
5. `language.xls`: two alarm texts, two message texts and the OnText of two objects.

It exports every kind again (`imported_*`), saves the project as `pipeline.cmpv`, closes it and ends EA-PGM. In a second session it opens `pipeline.cmpv`, exports every kind a third time (`reopened_*`) and closes the project without saving. The C-more lock stays held between the two sessions.

For each kind, the `expect_*` file holds the rows that the imports must add or change. The run compares it with the rows that differ between `start_*` and `imported_*`, and with those between `start_*` and `reopened_*`. It also compares `imported_*` with `reopened_*`, row for row.

## Runs

| Case | Language Edit file | Result |
| --- | --- | --- |
| `T7W_fixture` | `language.xls` | accepted |
| `T7W_fixture_offtext` | `language_offtext.xls` | failed: EA-PGM crashed after the Language Edit import |

In `T7W_fixture`, every import ended with "Import Completed." and no import log. For every kind, the export after the imports and the export after the reopen held exactly the rows of the `expect_*` file. The reopen changed no row of any export. EA-PGM did not change `pipeline.cmpv` when it closed the project in the second session.

| Kind | Rows of `start_*` | Rows of `imported_*` and `reopened_*` |
| --- | --- | --- |
| tags | 20 | 56 |
| events-simple | 7 | 14 |
| events-all | 27 | 115 |
| messages | 5 | 13 |
| language | 19 | 46 |

The row counts hold the header and the marker and schema rows.

## What the final exports equal

The Language Edit import changes texts that the event and message imports wrote. So the expected rows are those of the imported records with the Language Edit texts applied:

- Messages 20 and 24 hold the nine texts of their Language Edit rows.
- The Alarm actions of events 31 and 101 hold the nine texts of their Language Edit rows, in both Event Manager layouts.
- The Simple layout shows each event that has a tag trigger and an Alarm action, with the Alarm action only. That includes the All events 101 and 120.
- Language Edit shows an `<AlarmActionAlarm>` row for each imported Alarm action, an `<AlarmActionMsgBox>` `Title` row and `Text` row for each imported Message Box action, a `<Message>` row for each imported message, and the two object rows that the file changed.

## Findings

Language Edit numbers the alarms by action, not by event. `T7W_fixture/reopened_language.XLS` is the Language Edit export after the reopen. Its `<AlarmActionAlarm>` rows have Key2 1 to 11. Rows 1 to 4 are the fixture's events 1 to 4. Rows 5 to 11 are events 31, 32, 33, 34, 999, 101 and 120, in the order of the two import files. The six Message Box actions of events 102, 119 and 120 have Key2 1 to 6 in the same order. An earlier run, made before the candidates used these numbers, named the alarms 31 and 101 in Key2. C-more refused both rows with "Data couldn't be found in this project." That run is not committed.

EA-PGM crashed after a Language Edit import that changed an OffText. `language_offtext.xls` is `language.xls` with one more row, which changes all nine texts of `Lamp_Run`'s OffText: `Idle` and eight `Off` become `Lamp off`, `Lampe aus` and `Sprache 3` to `Sprache 9`. C-more imported it with no import log. The runner exported the Tag Name Database. Then EA-PGM's windows were gone while the runner set the options of the Event Manager's export dialog, and the run stopped with this error, which `T7W_fixture_offtext/result.json` holds:

```text
UnexpectedWindowError: 'Export Event Manager Database' has no option 'Simple (Alarm Only)' that MSAA can read.
```

Windows' Application log recorded an access violation of EA-PGM in `qwindows.dll` at offset `0x6a349`. Neither that log entry nor the window dump that the error names is in the repo. Two runs that are not committed did the same. One of them is the earlier run above, whose Language Edit file also held the OffText row. It stopped while the runner closed the Tag Name Database. The other stopped at the same step as the committed run. No run exported Language Edit after the import, so no run shows whether C-more applied the change before EA-PGM ended. The three runs of `language.xls` without that row, one of them committed and one the `cmore` test, ran to the end. The other two are not committed.

Both failures that the runs saw followed an OffText row. In go/no-go Q6, EA-PGM ended, or its Open dialog went away, after an empty one. Here, EA-PGM crashed after `Idle` was changed to `Lamp off`. The run that changed all nine texts of two OnText rows ran to the end. No run has tested whether a LabelText row does the same. The writers do not refuse a changed OffText. Do not import one until a run shows that it is safe. Issue #39 plans to isolate the trigger and, if no fault is found in pycmore's file, to build a minimal reproducer for AutomationDirect.

## Not tested

- A CM5-T4W project. `fixture.cmpv` is the only project with screen objects, messages and alarms, and it is a CM5-T7W project.
- Which part of the OffText row leads to the crash: the OffText property, the new texts, or something else.
- A changed LabelText.
- How Language Edit numbers the Alarm and Message Box actions after an event is deleted or an action is moved.
