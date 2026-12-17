# Go/no-go evidence (issue #4)

Each test ran on a copy of a project, never on `fixture.cmpv`, `fixture_before.cmpv` or a base project. The import dialogs reported "Import Completed." in every test, and C-more showed no import log.

Q1 and Q3 ran on copies of the fixture project as it was before issue #20 changed it. That project is `fixture_before.cmpv`, and its exports are the `*_before` files here. They were the fixture files when Q1 and Q3 ran, and they were moved here unchanged when the fixture was exported again.

Inputs, which C-more did not write:

- `q1_tag_import.csv`, written by hand in C-more's tag CSV format.
- `q2_make_click_csv.py`, and `q2_click_nicknames.csv`, which it writes with pyclickplc.
- `q3_make_import.py`, and `q3_language_import.xls`, which it writes with `pycmore._xls`.
- `q4_make_imports.py`, and the three `q4_import_*.xls` files, which it writes with `pycmore._xls`.
- `q5_make_imports.py`, and `q5_messages_numbers.xls` and `q5_messages_text.xls`, which it writes with `pycmore._xls`.
- `q5_message_import.py`, which drives C-more for Q5, and the `result.json` and `import_completed.png` files that it wrote in `q5/numbers/` and `q5/text/`.

C-more wrote every other file here.

## Q1: does an imported address change keep objects bound?

On a copy of `fixture_before.cmpv`, Tag Name Database, Import, CSV Format "C-more (Default)", Overwrite Existing Tags on, imported `q1_tag_import.csv`. It points three existing tags at new addresses:

| Tag | Bound to | Before | After |
| --- | --- | --- | --- |
| `Speed SP` | `NE_Speed`, event 2 (and message 5, not checked) | DS7 | DS20 |
| `Run, Lamp` | `Lamp_Run` | Y002 | Y005 |
| `Timer Done` | event 3 | T4 | T9 |

What C-more showed:

- The tag list kept 157 tags (138 system and 19 user), so the import changed the tags in place and added none. The three tags kept Used = Yes (`q1_tagdb_after.png`).
- `q1_tags_after.CSV` differs from `q1_tags_before.CSV` only in the three addresses. `q1_tags_used_after.CSV` differs from `q1_tags_used_before.CSV` the same way, so the three tags are still in use.
- `q1_events_simple_after.XLS` equals `q1_events_simple_before.XLS` cell for cell. Events refer to a tag by name.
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

`q3_language_before.XLS` keys each row by Key1 (screen name, or `<Message>` or `<AlarmActionAlarm>`), Key2 (object name, or message or event number) and Key3 (the property: `OnText`, `OffText`, `LabelText` or `Text`). Key4 is a running number. No column holds a position or a numeric object id.

On a copy of `fixture_before.cmpv`, File, Import, Language Edit (`WM_COMMAND` 40369), "My file contains a Header Row" on, imported `q3_language_import.xls`. That file is `q3_language_before.XLS` with three texts changed:

| Row | Column | Before | After |
| --- | --- | --- | --- |
| Screen 1 / PB_Pump / OnText | Language1 | `Pump On` | `Pump On (L1 import)` |
| `<Message>` / 8 / Text | Language1 | `Tank level low, check valve` | `Tank low (L1 import)` |
| Screen 1 / PB_Fan / OnText | Language2 | `On` | `Läuft (L2 import)` |

Answer: yes. `q3_language_after.XLS` differs from `q3_language_before.XLS` in exactly these three cells. `q3_messages_after.XLS` differs from `q3_messages_before.XLS` only in message 8's String1, so the Language 1 change reached the Message Database.

The Language Edit row for `NE_Speed` holds only its label text (`NUM ENT/DISPLAY`). The export has no row for its prefix or suffix.

## Q4: how does Language Edit identify an object across screens?

Each step ran on one copy of the fixture project (`../fixture.cmpv`), in this order. After each step, File, Export, Language Edit wrote the file named in the table. Every export lists the alarm and message rows first, then each screen's objects. The steps changed only screens and objects, so only the screen rows below are shown.

| Step | What the agent did | Export |
| --- | --- | --- |
| 0 | Nothing | `q4_00_start.XLS` |
| 1 | Screen, Rename Screen: `Screen 1` to `Main Panel` | `q4_01_renamed.XLS` |
| 2 | Screen, Duplicate Screen on `Main Panel`. C-more made screen 2, `Screen 2`, with the same four objects and the same object names. | `q4_02_duplicated.XLS` |
| 3 | Rename Screen: `Screen 2` to `Main Panel`. C-more accepted it. | `q4_03_same_screen_name.XLS` |
| | Rename Screen: screen 2 back to `Screen 2` | (none) |
| 4 | On screen 2, select `PB_Pump` in the Property List, Edit, Copy, then Edit, Paste | `q4_04_paste_same_screen.XLS` |
| 5 | On `Main Panel`, Edit, Paste | `q4_05_paste_other_screen.XLS` |
| 6 | On each screen, open the pasted object's dialog and type the name `PB_Pump`. C-more refused it with "Error OBJ-002 : Name already exist". The agent typed `Pump_Copy` instead, on both screens. | `q4_06_manual_names.XLS` |
| 7 | Screen, New Screen (screen 3, `Screen 3`, empty), then Edit, Paste | `q4_07_paste_empty_screen.XLS` |

Rows that the steps show (Key1 | Key2 | Key3 | Key4):

```text
step 0   Screen 1     | PB_Pump   | OnText    | 0000000008
step 1   Main Panel   | PB_Pump   | OnText    | 0000000008
step 2   Main Panel   | PB_Pump   | OnText    | 0000000008
         Screen 2     | PB_Pump   | OnText    | 0000000018
step 3   1:Main Panel | PB_Pump   | OnText    | 0000000008
         2:Main Panel | PB_Pump   | OnText    | 0000000018
step 4   Screen 2     | BtnInd1   | OnText    | 0000000028
step 5   Main Panel   | BtnInd1   | OnText    | 0000000018
         Screen 2     | PB_Pump   | OnText    | 0000000021
step 6   Main Panel   | Pump_Copy | OnText    | 0000000018
         Screen 2     | Pump_Copy | OnText    | 0000000031
step 7   Screen 3     | BtnInd1   | OnText    | 0000000034
```

What the exports show:

- Key1 is the screen's name. When two screens have the same name, Key1 is the screen number, a colon and the name (`1:Main Panel`). When the names differ, Key1 has no number.
- Two screens can hold objects with the same name. Their rows differ only in Key1 and Key4.
- One screen cannot hold two objects with the same name. The object dialog refuses the second name with "Error OBJ-002 : Name already exist".
- Paste does not keep the name. The copy is named `BtnInd1`, C-more's default name for a new Button/Indicator. The copy kept the texts of `PB_Pump` (`Pump On`, `Pump Off`). This happened on the same screen, on a screen that holds a `PB_Pump`, and on an empty screen.
- A pasted object's rows come after the other objects of its screen. Key4 numbers every row of the file in order, so a paste renumbers every row after it. Step 5 moved Screen 2's `PB_Pump` OnText from 18 to 21.

### Import: does C-more match a row by Key1 to Key3, or by Key4?

`q4_make_imports.py` reads `q4_07_paste_empty_screen.XLS` and writes three import files. Each changes Language1 of `Main Panel / PB_Pump / OnText` and `Screen 2 / PB_Pump / OnText` to a text that names the file and the row:

| Import file | Rows | Key4 | Export after the import |
| --- | --- | --- | --- |
| `q4_import_a_reordered.xls` | in reverse order | as exported | `q4_08_after_import_a.XLS` |
| `q4_import_b_renumbered.xls` | in order | reversed: the first row has the last number | `q4_09_after_import_b.XLS` |
| `q4_import_c_blank_key4.xls` | in order | blank in the two changed rows | `q4_10_after_import_c.XLS` |

The agent imported the three files in this order, on the same copy, with File, Import, Language Edit (`WM_COMMAND` 40369) and "My file contains a Header Row" on. Each export differs from the export before it in the two changed cells only. For example, after file B the row `Main Panel | PB_Pump | OnText` holds `B Main Panel PB_Pump` and keeps Key4 `0000000008`. No other row changed, though file B gave every row another row's Key4. The order of the rows in each export is the order before the import.

Answer: C-more matches an imported row by Key1, Key2 and Key3. It ignores Key4 and the order of the rows. A blank Key4 imports.

Not tested: an import whose Key1 is `N:Name` for two screens that share a name, and objects in popup screens or groups. The fixture has no popup or group.

## Q5: does C-more import a Message Database file from `write_xls`, and must a number be a number cell?

This question belongs to issue #21. C-more's Message Database export holds number cells (MsgID, the two colors, TextSize, SoundRepeat) and boolean cells (TextForeBlink, TextBackBlink, Log, Sound).

`q5_make_imports.py` writes two files with the same three messages, 20, 21 and 22. The fixture project has none of them. The rows are written in the script. None comes from a fixture.

| Import file | Cells |
| --- | --- |
| `q5_messages_numbers.xls` | Number and boolean cells, where C-more's export has them. |
| `q5_messages_text.xls` | Text only. A number is written in decimal digits, and a flag is `True` or `False`. |

`q5_message_import.py` ran each file in its own EA-PGM session, on a new copy of `fixture.cmpv`. It exported the Message Database to `before.XLS`, imported a copy of the file, and exported again to `after.XLS`. `result.json` holds the SHA-256 of the copy, which equals the committed file. The import ran with "My file contains a Header Row" on and "Overwrite existing messages" off, as the Import Message Database dialog opens. The script read both check boxes through MSAA before it pressed Import. `result.json` in `q5/numbers/` and `q5/text/` records the run.

What C-more did, for both files:

- It showed "Import Completed." (`import_completed.png`) and no import log.
- `before.XLS` holds the same rows as `../fixture_messages.XLS`.
- `after.XLS` holds messages 5, 8 and 12 unchanged, and then 20, 21 and 22. The rows of 20, 21 and 22 equal the rows in `q5_make_imports.py`, cell for cell and with the same cell types. C-more exported the text file's numbers and flags as number and boolean cells.

Answer: yes. C-more 9.03 imports a Message Database file from `write_xls` and gives back the same rows. It accepts a number or a flag written either as a number or boolean cell, or as text.

Not tested: a column that mixes text and number cells. Jet's Excel driver chooses a column's type from the first rows, as many as its `TypeGuessRows` setting names (8 by default). Without `IMEX=1` in the connection string, it reads a cell of another type as empty. The connection string that `docs/prd.md` quotes for C-more, `Excel 8.0;HDR=No`, has no `IMEX`. No run has checked what C-more does with such a column. Message text that holds only digits, such as `123`, was not tested either.
