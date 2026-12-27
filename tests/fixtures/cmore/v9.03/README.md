# C-more 9.03 fixtures

C-more Programming Software 9.03 (EA-PGM file version 9.3.0.111) wrote every file in this folder except the inputs in `go-no-go/` that its README names, the `result.json` files and READMEs in `roundtrip/`, `pipeline/` and `offtext/`, which `devtools/cmore_runner.py` and an agent wrote, the READMEs in `language-arrays/` and `productivity/`, the README and the two `.json` files in `plcs/`, which an agent and `tests/test_plcs_live.py` wrote, and the files in `event-ids/`, which `tests/event_id_runs.py` and an agent wrote. Do not edit these files. `.gitattributes` keeps their bytes.

An agent built the projects through the EA-PGM dialogs, with EA-PGM running on a hidden desktop. The project of `language-arrays/` is the exception: pycmore wrote it, and C-more converted it. No file here was edited after C-more wrote it.

## Base projects (`base/`)

| File | Made with |
| --- | --- |
| `base_T4W.cmpv` | Start a Project, Make a New Project. Project name `base_T4W`. Panel type CM5-T4W (WQVGA 480x272). Orientation Landscape (the default). PLC protocol AutomationDirect CLICK Ethernet. Protocol setup left at its defaults. Saved with Save Project. |
| `base_T7W.cmpv` | The same, with project name `base_T7W` and panel type CM5-T7W (WVGA 800x480). |
| `base_T7W_tags.CSV` | Tag Name Database, Export, File Type CSV, All devices, With Internal Tags and With Unused Tags on. It holds only the header row: a new project has no user tags, and the export leaves out the 138 system tags. |

Each base project has one blank screen (`#1 Screen 1`) and one device, `DEV001`. The CLICK Ethernet defaults in the Protocol Manager are PLC IP 0.0.0.0, port 502, 64 registers and 64 coils per message, 3 retries, timeout 1 x 100 ms, poll time 0.

## Fixture project

`fixture.cmpv` started as a new CM5-T7W project named `fixture`, with the same choices as `base_T7W`. Then it got the following.

### Tags

19 user tags: 15 on DEV001, one per data type and memory type that it offers, and four internal tags:

| Device | Tag name | Data type | Address | Other |
| --- | --- | --- | --- | --- |
| DEV001 | `Start PB` | Discrete | X001 | |
| DEV001 | `Run, Lamp` | Discrete | Y002 | |
| DEV001 | `Bit "Q"` | Discrete | C3 | |
| DEV001 | `Timer Done` | Discrete | T4 | |
| DEV001 | `Ctr Done` | Discrete | CT5 | |
| DEV001 | `Speed SP` | Signed int 16 | DS7 | |
| DEV001 | `Timer Acc` | Signed int 16 | TD8 | |
| DEV001 | `Total Count` | Signed int 32 | DD9 | |
| DEV001 | `Ctr Acc` | Signed int 32 | CTD10 | |
| DEV001 | `Hex Word` | Unsigned int 16 | DH11 | |
| DEV001 | `Batch U32` | Unsigned int 32 | DD12 | |
| DEV001 | `BCD Word` | BCD int 16 | DS13 | |
| DEV001 | `BCD Long` | BCD int 32 | DD14 | |
| DEV001 | `Température` | Floating PT 32 | DF15 | |
| DEV001 | `Recipe Name` | Ascii String | TXT16 | 6 characters |
| `<INTERNAL>` | `Int Bit` | Discrete | | Retentive |
| `<INTERNAL>` | `Int Signed16` | Signed int 16 | | |
| `<INTERNAL>` | `Int Float` | Floating PT 32 | | Retentive |
| `<INTERNAL>` | `Int Text` | Ascii String | | 12 characters |

C-more allows Retentive only on internal tags. It gives X addresses the attribute R by itself.

### Languages

Language #2 is named `Deutsch`, with System Language German and font Tahoma. Languages 1 and 3 to 9 keep their defaults.

### Messages

| No. | Language 1 | Deutsch | Size | Text color | Back color | Log | Sound |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 5 | `Speed, "set": ` + embedded value of `Speed SP` (Numeric, Signed Decimal, 5 digits) + ` rpm` | `Drehzahl größer als Soll` | 12 | red, blinks | yellow | yes | none |
| 8 | `Tank level low, check valve` | `Füllstand niedrig, "Ventil" prüfen` | 16 | blue (0,127,255) | green, blinks | no | `SpeakerTest.wav`, 3 times |
| 12 | embedded value of `Recipe Name` (String, ByteSwap off) + `Only Language 1 has text` | (empty) | 20 | black (default) | grey (default) | yes | Beep, loop |

`SpeakerTest.wav` comes from the `Sound` folder of the C-more installation. The agent chose it with the Browse button, and C-more added it to the project's sound library. The export names it `1-SpeakerTest.wav<1>`, without a path.

Message 8 also has text in Languages 3 to 9:

| Language | Text |
| --- | --- |
| 3 | `Niveau bas, vérifier la vanne` |
| 4 | `Nivel bajo, revise la válvula` |
| 5 | `Livello basso, controllare valvola` |
| 6 | `Laag niveau, klep controleren` |
| 7 | `Nível baixo, verifique a válvula` |
| 8 | `Låg nivå, kontrollera ventilen` |
| 9 | `Niski poziom, sprawdź zawór` |

Message 5's Language 1 text, as `fixture_language.XLS` holds it, has the embedded value in this form: `Speed, "set": <!<Numeric> (Tag Name="Speed SP", Display Data Type=Signed Decimal, Justify=Leading Spaces, Use 1000 Separator=FALSE, Left Format="", Right Format="", Auto Check=FALSE, Total Digits=5, Fractional Digits=0)!> rpm`. Message 12's is `<!<String> (Tag Name="Recipe Name", ByteSwap=False)!>Only Language 1 has text`.

### Events

Each event has one tag trigger and one Alarm action. Event 4 also has a Sound action.

| No. | Name | Trigger | Language 1 | Deutsch | Alarm options |
| --- | --- | --- | --- | --- | --- |
| 1 | `Pump fault, "A"` | `Bit "Q"` ON | `Pump fault` | `Pumpenstörung` | Show in Alarm List, Require Confirmation, banner text red and blinking, banner back yellow |
| 2 | `Überdrehzahl` | `Speed SP` Outside Range, Min -120, Max 1500 | `Speed out of range` | `Drehzahl außerhalb` | not in Alarm List, banner text blue, banner back green and blinking |
| 3 | `Timer done; idle` | `Timer Done` OFF | `Timer done, no German text` | (empty) | Show in Alarm List, Save file to SD1, no banner. The event is disabled. |
| 4 | `Zähler im Fenster` | `Total Count` Inside Range, Min -7000, Max 65000 | `Count inside window` | `Zählerstand im Fenster` | not in Alarm List, Require Confirmation, banner with the default colors, no blinking. The Alarm action is unchecked in the Sequence List. |

Event 4 has text in Languages 3 to 9:

| Language | Text |
| --- | --- |
| 3 | `Compteur dans la fenêtre` |
| 4 | `Contador dentro de la ventana` |
| 5 | `Conteggio nella finestra` |
| 6 | `Teller binnen venster` |
| 7 | `Contagem dentro da janela` |
| 8 | `Räknare inom fönstret` |
| 9 | `Licznik w oknie` |

Event 4's second action is Sound, Beep, once, and it is checked. C-more refuses to add an event whose only action is unchecked ("Error GUI-033 : No Action").

Neither event export holds the event's Enable flag. Their `Valid` column holds the alarm action's check box in the Sequence List, not the event's Enable flag. It reads True for event 3 and False for event 4.

### Objects on screen 1

| Name | Object | Tag | Texts |
| --- | --- | --- | --- |
| `PB_Pump` | Button/Indicator, button | `Bit "Q"` | OFF `Pump Off`, ON `Pump On` |
| `PB_Fan` | Button/Indicator, button | `Int Bit` | OFF `Fan Stop`, ON `Fan Run` |
| `Lamp_Run` | Button/Indicator, indicator | `Run, Lamp` | OFF `Idle`, ON `Running` |
| `NE_Speed` | Numeric Entry/Display, entry with on-screen keypad | `Speed SP` | prefix `SP:`, suffix `rpm` |

In `fixture_language.XLS`, Languages 2 to 9 of a button or indicator hold `On` in the OnText row, `Off` in the OffText row and `BUTTON/IND` in the LabelText row. `NE_Speed` has only a LabelText row, with `NUM ENT/DISPLAY` in all nine languages.

All four objects sit at Left 340, Top 200, 120 x 80, where EA-PGM puts a new object. The agent could not move them on the hidden desktop, so they overlap.

## Exports of the fixture project

| File | Dialog and options |
| --- | --- |
| `fixture_tags.CSV` | Tag Name Database, Export. File Type CSV, All devices, With Internal Tags on, With Unused Tags on. |
| `fixture_tags.XLS` | The same, with File Type XLS. |
| `fixture_tags_used.CSV` | The same as `fixture_tags.CSV`, with With Unused Tags off. |
| `fixture_events_simple.XLS` | Event Manager, Export. Simple (Alarm Only). XLS is the only file type. |
| `fixture_events_all.XLS` | Event Manager, Export. All. |
| `fixture_messages.XLS` | Message Database, Export. XLS is the only file type. |
| `fixture_language.XLS` | File, Export, Language Edit (`WM_COMMAND` 40376). XLS is the only file type. |

C-more chose the file name extensions. It writes them in upper case.

Message 8's sound file and Languages 3 to 9, message 12's embedded value and Log, and event 4 were added for issue #20. The agent made the changes in C-more's dialogs on a copy of `fixture.cmpv`, saved the copy as `fixture.cmpv`, and exported every file again with the options in the table. The exports from before these changes are in `go-no-go/`, because the go/no-go answers compare against them.

Things a reader of these files needs to know:

- The tag CSV is cp1252 with CRLF line ends. `Température` is the single byte 0xE9.
- The tag and message `.xls` exports hold number cells, for example ProtocolID `113` and MsgID `5`. They also hold boolean cells: `Retentive` in the tag export, and `TextForeBlink`, `TextBackBlink`, `Log` and `Sound` in the message export. The event and Language Edit exports hold only text cells.
- Only the event exports end with an `End Of Record (DO NOT MODIFY THIS ROW)` row. The Simple event, message and Language Edit exports have a `_DO NOT MODIFY THIS ROW_` row under the header. In the All event export, that row follows the four trigger schema rows, and the eleven action schema rows follow it. The tag export has neither.
- The Language Edit export carries each row's screen name, object name and property in Key1 to Key3, and a running number in Key4. It carries no position.

## Exports of C-more sample projects

C-more installs its sample projects in the user's `Documents\AutomationDirect\C-more\Project` folder. The runner opened a copy of each one in its `--out` folder, with EA-PGM 9.3.0.111. The `result.json` of each run is in `events-all/`. Both runs were made from a worktree with changes that were not committed, so their git SHA names no exact code.

| Sample project | sha256 |
| --- | --- |
| `sample_alarms_events.eap9` | `ebf2563db4a30e7abbedf5f75818adb963962a1827ae01cfb385f49da3dd0549` |
| `sample multi_source_recipe_address_book.eap9` | `2ca819d2653a2e327cd6f8dbd4de6a472b0146e67dcbea89991a2d15df3c785d` |

| File | Made with |
| --- | --- |
| `EvtMgr_all.XLS` | Event Manager, Export, All, from a copy of `sample_alarms_events.eap9`. The runner exported it before an import (`before.XLS` of a `roundtrip events-all` run, `events-all/EvtMgr_all.result.json`). It holds Tag, Date & Time and Screen triggers and Alarm, Tag, Tag Copy, Sound, Message Box, Screen Capture and Screen Change actions. |
| `events-all/mail_import_export.XLS` | Event Manager, Export, All, from a copy of `sample multi_source_recipe_address_book.eap9`, after a tag import of internal tags and an Event Manager Import (All). A probe script wrote the import file row by row with `pycmore._xls.build_xls`. It held ten events on the tag `Ev Bit`: one Mail action and one FTP action for each of the addresses `No.1`, `1`, `No.2`, `No.1,No.2` and `Mail1`. C-more refused the Mail actions to `1` and `Mail1` and every FTP action, each with a row in its import log. The run is `events-all/mail_import_export.result.json`. The sample project has no events of its own, so the export holds only events 201, 205 and 207. It is the only C-more file here with a Mail action. It shows `SendAddress`, `Title1`, `Message1` and an empty `AttachedFileInfo`. |

## Values that repeat

`EvtMgr_simple.XLS` is the `.xls` writer's reference file, a C-more export of the Event Manager sample project. `EvtMgr_all.XLS` and `events-all/mail_import_export.XLS` are reference files too. They are not field-mapping fixtures, and the rule below does not apply to them.

A field-mapping test can catch a reader that swaps two columns only when the two columns hold different values. In each export, a column has a value that no other column of the same record holds, and no column holds the same value in every record. These are the exceptions, and the reason for each:

| Export | Columns | Why |
| --- | --- | --- |
| all | Empty cells | An empty field is one of the edge cases. Many columns of one record are empty. |
| all | Flag columns: True/False in the tag and event exports, 0/1 in `Retentive` and in the message flags (`TextForeBlink`, `TextBackBlink`, `Log`, `Sound`) | A column with two values must repeat in a record with more than two such columns. |
| `fixture_messages.XLS` | `SoundRepeat` equals the 0/1 flags in messages 5 (1) and 12 (0) | Message 5 has no sound and keeps the default repeat of 1. Message 8 (3) still tells `SoundRepeat` from the flags. |
| tags | `ArrayStart` and `ArrayEnd` are 0 in every record | The Tag Add dialog offers no array, for CLICK tags or internal tags. The tag Import dialog has an "Import Array Element" option, but it is disabled with the C-more (Default) CSV format. The agent did not try to make an array tag. |
| tags | `ProtocolID`, `ArrayStart` and `ArrayEnd` are 0 for the four internal tags | C-more writes ProtocolID 0 for an internal tag. |
| tags | `DataCount` and `Retentive` are both 1 for `Int Bit` and `Int Float` | A Discrete or Floating PT 32 tag has a Data Count of 1, and Retentive is 1 for a retentive tag. |
| `fixture_events_simple.XLS` | `Week`, `StartTime`, `EndTime`, `AllDayEvent`, `EveryHour` and `EveryMin` are empty in every record | These columns belong to a Date & Time trigger. C-more greys out the Alarm action when the trigger is Date & Time, so an event in this export always has a tag trigger. |
| `fixture_events_all.XLS` | `EventType` is the same in every record of one type. The Sound type has one record. | `EventType` names the type. Only event 4 has a Sound action. |
| `fixture_events_all.XLS` | The schema rows, four above `_DO NOT MODIFY THIS ROW_` and eleven below it: `Field23` is empty in every row, and `EventType` equals `Field1` in the `Backlight` and `ScreenChange` rows | C-more writes these rows the same in every export. |
| `fixture_language.XLS` | Languages 2 to 9 of the object rows hold the same text | C-more fills every language of a new object with its default text (`On`, `Off`, `BUTTON/IND`, `NUM ENT/DISPLAY`). The `LabelText` rows hold the default in Language 1 too. |

## Go/no-go evidence

`go-no-go/` holds the evidence for the go/no-go questions of issue #4, and for a fourth question about how Language Edit keys an object. Its README gives the answers.
