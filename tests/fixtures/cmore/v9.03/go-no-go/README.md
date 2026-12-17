# Go/no-go evidence (issue #4)

Each test ran on a copy of a project in `spike/work/`, never on `fixture.cmpv` or a base project. The import dialogs reported "Import Completed." in all three tests, and C-more showed no import log.

Inputs, which C-more did not write:

- `q1_tag_import.csv`, written by hand in C-more's tag CSV format.
- `q2_make_click_csv.py`, and `q2_click_nicknames.csv`, which it writes with pyclickplc.
- `q3_make_import.py`, and `q3_language_import.xls`, which it writes with `pycmore._xls`.

C-more wrote every other file here.

## Q1: does an imported address change keep objects bound?

On a copy of `fixture.cmpv`, Tag Name Database, Import, CSV Format "C-more (Default)", Overwrite Existing Tags on, imported `q1_tag_import.csv`. It points three existing tags at new addresses:

| Tag | Bound to | Before | After |
| --- | --- | --- | --- |
| `Speed SP` | `NE_Speed`, event 2 (and message 5, not checked) | DS7 | DS20 |
| `Run, Lamp` | `Lamp_Run` | Y002 | Y005 |
| `Timer Done` | event 3 | T4 | T9 |

What C-more showed:

- The tag list kept 157 tags (138 system and 19 user), so the import changed the tags in place and added none. The three tags kept Used = Yes (`q1_tagdb_after.png`).
- `q1_tags_after.CSV` differs from `../fixture_tags.CSV` only in the three addresses. `q1_tags_used_after.CSV` differs from `../fixture_tags_used.CSV` the same way, so the three tags are still in use.
- `q1_events_simple_after.XLS` equals `../fixture_events_simple.XLS` cell for cell. Events refer to a tag by name.
- The `NE_Speed` and `Lamp_Run` dialogs still name `Speed SP` and `Run, Lamp` (`q1_ne_speed_after.png`, `q1_lamp_run_after.png`).

Answer: yes in the project. The objects and events stay bound to the tag, and the tag now holds the new address. Unproven: whether a panel then reads the new address. That needs a panel or the simulator with a PLC, and this test had neither.

## Q2: does a CLICK nickname CSV import through the CLICK preset?

On a copy of `base_T7W.cmpv`, Tag Name Database, Import, CSV Format CLICK, imported `q2_click_nicknames.csv`. The preset set Device to DEV001 and Protocol to AutomationDirect CLICK Ethernet by itself. Overwrite Existing Tags was off.

The CSV has eight slot-name nicknames: X001 `X001_LBL`, Y001 `Y001_LBL`, C1 `BIT_01`, T1 `TMR_01`, DS1 `NUM_01`, DD1 `NUM_02`, DF1 `REAL_01`, TXT1 `TEXT_01`. X001 and DS1 have an address comment.

Answer: yes. `q2_tags_after.CSV` and `q2_tagdb_after.png` show that C-more named each tag by its nickname, unchanged, at the same address:

| Nickname | C-more data type | Notes |
| --- | --- | --- |
| `X001_LBL`, `Y001_LBL`, `BIT_01`, `TMR_01` | Discrete | `X001_LBL` gets attribute R |
| `NUM_01` | Signed int 16 | |
| `NUM_02` | Signed int 32 | |
| `REAL_01` | Floating PT 32 | |
| `TEXT_01` | Ascii String | Data Count 40 |

The address comments are not imported: the tag database has no comment column. Retentive is False for every tag, though the CSV has Retentive Yes for DS1, DD1, DF1 and TXT1.

## Q3: what does a Language Edit row carry, and can Language 1 change on import?

`../fixture_language.XLS` keys each row by Key1 (screen name, or `<Message>` or `<AlarmActionAlarm>`), Key2 (object name, or message or event number) and Key3 (the property: `OnText`, `OffText`, `LabelText` or `Text`). Key4 is a running number. No column holds a position or a numeric object id.

On a copy of `fixture.cmpv`, File, Import, Language Edit (`WM_COMMAND` 40369), "My file contains a Header Row" on, imported `q3_language_import.xls`. That file is the fixture's export with three texts changed:

| Row | Column | Before | After |
| --- | --- | --- | --- |
| Screen 1 / PB_Pump / OnText | Language1 | `Pump On` | `Pump On (L1 import)` |
| `<Message>` / 8 / Text | Language1 | `Tank level low, check valve` | `Tank low (L1 import)` |
| Screen 1 / PB_Fan / OnText | Language2 | `On` | `Läuft (L2 import)` |

Answer: yes. `q3_language_after.XLS` differs from `../fixture_language.XLS` in exactly these three cells. `q3_messages_after.XLS` differs from `../fixture_messages.XLS` only in message 8's String1, so the Language 1 change reached the Message Database.

The Language Edit row for `NE_Speed` holds only its label text (`NUM ENT/DISPLAY`). The export has no row for its prefix or suffix.
