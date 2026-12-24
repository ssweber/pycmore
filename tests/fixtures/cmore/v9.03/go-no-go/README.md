# Go/no-go evidence (issue #4)

Each test ran on a copy of a project, never on `fixture.cmpv`, `fixture_before.cmpv` or a base project. The import dialogs reported "Import Completed." in every test, and C-more showed no import log. Six Q6 runs stopped before their second import, and the Q6 section says where.

Q1 and Q3 ran on copies of the fixture project as it was before issue #20 changed it. That project is `fixture_before.cmpv`, and its exports are the `*_before` files here. They were the fixture files when Q1 and Q3 ran, and they were moved here unchanged when the fixture was exported again.

Inputs, which C-more did not write:

- `q1_tag_import.csv`, written by hand in C-more's tag CSV format.
- `q2_make_click_csv.py`, and `q2_click_nicknames.csv`, which it writes with pyclickplc.
- `q3_make_import.py`, and `q3_language_import.xls`, which it writes with `pycmore._xls`.
- `q4_make_imports.py`, and the three `q4_import_*.xls` files, which it writes with `pycmore._xls`.
- `q5_make_imports.py`, and `q5_messages_numbers.xls` and `q5_messages_text.xls`, which it writes with `pycmore._xls`.
- `q5_message_import.py`, which drives C-more for Q5, and the `result.json` and `import_completed.png` files that it wrote in `q5/numbers/` and `q5/text/`.
- `q6_make_imports.py`, and the ten `q6_*.xls` files, which it writes with `pycmore.write_language_xls`.
- The `result.json` files in `q6/`, which `devtools/cmore_runner.py roundtrip` wrote.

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

`q3_language_before.XLS` keys each row by Key1 (screen name, or `<Message>` or `<AlarmActionAlarm>`), Key2 (object name, message number, or the number of the Alarm action, which is not the event number; see `docs/formats/language.md`) and Key3 (the property: `OnText`, `OffText`, `LabelText` or `Text`). Key4 is a running number. No column holds a position or a numeric object id.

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

This project has no object with several texts, such as a selector. For those, C-more reads the index at the end of Key4. See "Key4" in `docs/formats/language.md`.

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

## Q6: which Language Edit cells does an import change?

Can you import a file that changes one language's text on many rows and leaves the rest of the project alone? Q6 asks three things:

1. A file holds only some of the project's rows. Do the rows that it leaves out stay as they were?
2. A row sets Language2 and leaves the other language cells blank. Does C-more keep the other languages' text or clear it? Above all, what happens to a blank Language1?
3. Does a blank cell act the same in a row whose texts were already blank?

### The files and the runs

`q6_make_imports.py` reads `../fixture_language.XLS`, the Language Edit export of `../fixture.cmpv`, with `pycmore.read_language_xls`. It writes each import file with `pycmore.write_language_xls`. A file holds only the rows that its case names. Each row sets Language2 to a text that names the case and the row, such as `Q6 partial 8 Text`. A blank cell is "". The writer numbers Key4 from 1, so Key4 differs from the project's, and Q4 showed that C-more ignores it.

`devtools/cmore_runner.py roundtrip language FILE --project ../fixture.cmpv` ran each file on its own copy of the project. The runner exported Language Edit to `before.XLS`, imported the file with "My file contains a Header Row" on, and exported again to `after.XLS`. `q6/<case>/` holds the two exports and the runner's `result.json`. Every import ended with "Import Completed." and no import log. Every `before.XLS` holds the same rows as `../fixture_language.XLS`.

The runner's verdict is `mismatch` in every case, and Key4 is the only cause. In each `after.XLS`, every row of the file holds the file's nine texts, and its Key4 is the project's number.

### What changed

Each table lists every cell that differs between `before.XLS` and `after.XLS`. No other cell changed.

`q6_partial.xls` holds three rows. Each has all nine languages as exported, except Language2. The file leaves out the other 14 rows.

| Row | Cell | Before | After |
| --- | --- | --- | --- |
| `<AlarmActionAlarm>` / 2 / Text | Language2 | `Drehzahl außerhalb` | `Q6 partial 2 Text` |
| `<Message>` / 8 / Text | Language2 | `Füllstand niedrig, "Ventil" prüfen` | `Q6 partial 8 Text` |
| Screen 1 / PB_Fan / OffText | Language2 | `Off` | `Q6 partial PB_Fan OffText` |

`q6_blank_others.xls` holds four rows. Each has Language1 as exported, Language2 set, and Language3 to Language9 blank.

| Row | Cell | Before | After |
| --- | --- | --- | --- |
| `<AlarmActionAlarm>` / 1 / Text | Language2 | `Pumpenstörung` | `Q6 blank_others 1 Text` |
| `<AlarmActionAlarm>` / 3 / Text | Language2 | empty | `Q6 blank_others 3 Text` |
| `<Message>` / 8 / Text | Language2 | `Füllstand niedrig, "Ventil" prüfen` | `Q6 blank_others 8 Text` |
| `<Message>` / 8 / Text | Language3 to Language9 | `Niveau bas, vérifier la vanne` to `Niski poziom, sprawdź zawór` | empty |
| Screen 1 / PB_Pump / OnText | Language2 | `On` | `Q6 blank_others PB_Pump OnText` |
| Screen 1 / PB_Pump / OnText | Language3 to Language9 | `On` | empty |

Alarms 1 and 3 had no text in Language3 to Language9 before the import, and they have none after it.

`q6_blank_l1.xls` holds three rows. In each, every language but Language2 is blank.

| Row | Cell | Before | After |
| --- | --- | --- | --- |
| `<AlarmActionAlarm>` / 4 / Text | Language1 | `Count inside window` | empty |
| `<AlarmActionAlarm>` / 4 / Text | Language2 | `Zählerstand im Fenster` | `Q6 blank_l1 4 Text` |
| `<AlarmActionAlarm>` / 4 / Text | Language3 to Language9 | `Compteur dans la fenêtre` to `Licznik w oknie` | empty |
| `<Message>` / 8 / Text | Language1 | `Tank level low, check valve` | empty |
| `<Message>` / 8 / Text | Language2 | `Füllstand niedrig, "Ventil" prüfen` | `Q6 blank_l1 8 Text` |
| `<Message>` / 8 / Text | Language3 to Language9 | `Niveau bas, vérifier la vanne` to `Niski poziom, sprawdź zawór` | empty |
| Screen 1 / PB_Pump / OffText | Language1 | `Pump Off` | empty |
| Screen 1 / PB_Pump / OffText | Language2 | `Off` | `Q6 blank_l1 PB_Pump OffText` |
| Screen 1 / PB_Pump / OffText | Language3 to Language9 | `Off` | empty |

`q6_blank_l1_message.xls` holds message 8 only, with Language1 blank, Language2 set, and Language3 to Language9 as exported.

| Row | Cell | Before | After |
| --- | --- | --- | --- |
| `<Message>` / 8 / Text | Language1 | `Tank level low, check valve` | empty |
| `<Message>` / 8 / Text | Language2 | `Füllstand niedrig, "Ventil" prüfen` | `Q6 blank_l1_message 8 Text` |

`q6_space.xls` holds three rows. Each has all nine languages as exported, except Language2 and the cells below.

| Row | Cell | Before | After |
| --- | --- | --- | --- |
| `<Message>` / 8 / Text | Language2 | `Füllstand niedrig, "Ventil" prüfen` | `Q6 space 8 Text` |
| `<Message>` / 8 / Text | Language3 | `Niveau bas, vérifier la vanne` | one space |
| Screen 1 / PB_Fan / OnText | Language1 | `Fan Run` | one space |
| Screen 1 / PB_Fan / OnText | Language2 | `On` | `Q6 space PB_Fan OnText` |
| Screen 1 / Lamp_Run / OnText | Language2 | `On` | `Q6 space Lamp_Run OnText` with one space before it and one after it |

C-more stored each space as the file holds it. It did not trim the text, and it did not empty a cell that holds one space.

### A blank Language1 in the rest of the project

Q3 showed that a Language1 change reaches the Message Database. To see what a blank Language1 does, the runner ran `roundtrip messages q5_messages_numbers.xls --pre language FILE --project ../fixture.cmpv`, each on a new copy of the project. It imported FILE as Language Edit, exported the Message Database to `before.XLS`, imported `q5_messages_numbers.xls`, which adds messages 20, 21 and 22, and exported again to `after.XLS`. `q6/messages/<FILE's case>/` holds what each run wrote, and `q6/messages/none/` holds a run with no `--pre` file. Every Language Edit import ended with "Import Completed." and no import log.

The `q6_only_l2_*.xls` files hold the rows of `q6_blank_l1.xls`, split up. In each row, every language but Language2 is blank. `q6_blank_l1_object.xls` holds `Screen 1 / PB_Pump / OffText` with Language1 blank, Language2 set and Language3 to Language9 as exported.

| `--pre` file | Rows with a blank Language1 | Runs | Result |
| --- | --- | --- | --- |
| none | none | 1 | accepted |
| `q6_partial.xls` | none | 1 | accepted |
| `q6_blank_others.xls` | none | 1 | accepted |
| `q6_space.xls` | none (`PB_Fan` OnText holds one space) | 1 | accepted |
| `q6_blank_l1_message.xls` | message 8 | 1 | accepted |
| `q6_only_l2_message.xls` | message 8 | 1 | accepted |
| `q6_only_l2_alarm.xls` | alarm 4 | 1 | accepted |
| `q6_blank_l1.xls` | alarm 4, message 8, `PB_Pump` OffText | 2 | failed |
| `q6_only_l2_others.xls` | alarm 4, `PB_Pump` OffText | 1 | failed |
| `q6_only_l2_object.xls` | `PB_Pump` OffText | 2 | failed |
| `q6_blank_l1_object.xls` | `PB_Pump` OffText | 1 | failed |

What the runs show:

- After a blank Language1 for message 8, `before.XLS` holds message 8 with an empty String1. A blank Language1 reaches the Message Database.
- Every run whose `--pre` file left `PB_Pump` OffText with a blank Language1 failed. Every other run was accepted.
- Each failed run stopped after the runner pressed Import in the Message Database window and before the import dialog opened. In four runs EA-PGM's process ended: in three before the Open dialog appeared, and in one after the runner pressed Open. In the other two runs, the Open dialog's file name box was gone when the runner went to type into it; the runs do not show whether EA-PGM had also ended. The runner saw no error box in any of the six. `result.json` holds `status: failed` and the error.
- The `roundtrip language` run of `q6_blank_l1.xls` set the same blank Language1 on `PB_Pump` OffText, then exported Language Edit and closed the project without an error. No file dialog opened after its import.

### Answers

1. Yes. A row that the file leaves out keeps every cell as it was.
2. C-more clears it. An import replaces all nine texts of each row in the file with the file's texts. A blank cell empties that language, Language1 too. A blank Language1 also empties a message's String1 in the Message Database.
3. Yes. A blank cell over a text that was already empty leaves it empty. A blank cell does not keep a text in any row.

A cell that holds one space stores one space, and C-more keeps spaces at either end of a text.

So a file can hold only the rows that you change, but each of those rows must hold all nine texts. To change one language, read the export, set that language in the rows you change, and import only those rows.

A blank Language1 on a screen object's text is unsafe. After it, EA-PGM ended, or its Open dialog went away, in all six runs that tried to import into the Message Database next. A blank Language1 on message 8 or alarm 4 did not lead to this.

### Not tested

- What else fails after a blank Language1 on an object: saving the project, opening the screen, another import or export, or a transfer to a panel. The runs tried only an import into the Message Database.
- Whether a screen object's text emptied in C-more's own dialog leads to the same failure.
- An object property other than `OffText` with a blank Language1, and an object on another screen.
- Whether the Event Manager keeps the empty alarm text of alarm 4. No run exported the Event Manager after the import.
- A row whose key matches nothing in the project.

## Q7: how far does the fault after an object's Language1 import reach?

Issue #39 asked four things about the failure of Q6:

1. Does any file dialog fail after the import, or only the Message Database's?
2. Does it happen for other objects and properties?
3. Can C-more's own dialogs produce the same state?
4. After Save and reopen, does the project still fail?

The runs are in `../offtext/`, and `../offtext/README.md` lists them. Each run imported one Language Edit row of `Lamp_Run`, an indicator on screen 1 of `../fixture.cmpv`. Then it exported Language Edit, the Tag Name Database, the Event Manager and the Message Database. Every import ended with "Import Completed." and no import log. In every run that failed, Windows' Application log recorded the same crash of EA-PGM: an access violation in `qwindows.dll` 5.15.19.0 at offset `0006a349`.

### Answers

1. The question does not fit what the runs found. After every import that changed Language1 of `Lamp_Run`'s OffText, EA-PGM crashed while the runner exported the Tag Name Database. That export opens no file dialog: the runner types the name and folder into the export dialog's own boxes. No run after the #39 imports opened a file dialog. A Language Edit export between the import and that step did not crash. The fault does not need an empty text: a new text `Lamp off` led to it, as did an empty one.
2. Only Language1 of the OffText led to the crash. A changed Language1 of `Lamp_Run`'s OnText or LabelText did not, and neither did a change to Language2 to Language9 of the OffText. The runs tested one object.
3. A Language Edit file that C-more exported, holding the same change, led to the same crash. No run changed the text in C-more's own dialogs.
4. No. One run, `offtext_l1_language_only`, exported only Language Edit after the import, saved the project and ended EA-PGM. In a second run, `saved_offtext_l1`, a new EA-PGM opened that saved project, which holds `Lamp off`, and exported every kind without a crash.

In both visible runs that imported the OffText change, EA-PGM crashed. The visible OnText run did not crash. So it does not come from the runner's hidden desktop. Sam later reproduced the crash by hand, in a new project whose one object is an indicator. `../offtext/README.md` lists the steps.

The writers keep refusing an empty Language1 on a screen object's row. `docs/formats/language.md` says why, and it says to save and restart C-more after an import that changes an OffText's Language1.

### Not tested

- A Save right after the import, with no export first.
- Another database's Import after the import, such as the Message Database import of Q6.
- Changing or clearing Language1 in C-more's own dialogs, then exporting the Tag Name Database.
- Another object type, or an object on another screen.
- An empty Language1 on an OnText or a LabelText.
