# C-more 9.03 fixtures

C-more Programming Software 9.03 (EA-PGM file version 9.3.0.111) wrote every file in this folder except the inputs in `go-no-go/` that its README names. Do not edit these files. `.gitattributes` keeps their bytes.

An agent built the projects through the EA-PGM dialogs, with EA-PGM running on a hidden desktop. No file here was edited after C-more wrote it.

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
| 8 | `Tank level low, check valve` | `Füllstand niedrig, "Ventil" prüfen` | 16 | blue (0,127,255) | green, blinks | no | Beep, 3 times |
| 12 | `Only Language 1 has text` | (empty) | 20 | black (default) | grey (default) | no | Beep, loop |

### Events

Each event has one tag trigger and one Alarm action.

| No. | Name | Trigger | Language 1 | Deutsch | Alarm options |
| --- | --- | --- | --- | --- | --- |
| 1 | `Pump fault, "A"` | `Bit "Q"` ON | `Pump fault` | `Pumpenstörung` | Show in Alarm List, Require Confirmation, banner text red and blinking, banner back yellow |
| 2 | `Überdrehzahl` | `Speed SP` Outside Range, Min -120, Max 1500 | `Speed out of range` | `Drehzahl außerhalb` | not in Alarm List, banner text blue, banner back green and blinking |
| 3 | `Timer done; idle` | `Timer Done` OFF | `Timer done, no German text` | (empty) | Show in Alarm List, Save file to SD1, no banner. The event is disabled. |

Neither event export holds the event's Enable flag. Their `Valid` column holds the alarm action's check box in the Sequence List, not the event's Enable flag. It reads True for event 3 too.

### Objects on screen 1

| Name | Object | Tag | Texts |
| --- | --- | --- | --- |
| `PB_Pump` | Button/Indicator, button | `Bit "Q"` | OFF `Pump Off`, ON `Pump On` |
| `PB_Fan` | Button/Indicator, button | `Int Bit` | OFF `Fan Stop`, ON `Fan Run` |
| `Lamp_Run` | Button/Indicator, indicator | `Run, Lamp` | OFF `Idle`, ON `Running` |
| `NE_Speed` | Numeric Entry/Display, entry with on-screen keypad | `Speed SP` | prefix `SP:`, suffix `rpm` |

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

Things a reader of these files needs to know:

- The tag CSV is cp1252 with CRLF line ends. `Température` is the single byte 0xE9.
- The tag and message `.xls` exports hold number cells, for example ProtocolID `113` and MsgID `5`. The event and Language Edit exports hold only text cells.
- Only the event exports end with an `End Of Record (DO NOT MODIFY THIS ROW)` row. The event, message and Language Edit exports have a `_DO NOT MODIFY THIS ROW_` row under the header. The tag export has neither.
- The Language Edit export carries each row's screen name, object name and property in Key1 to Key3, and a running number in Key4. It carries no position.

## Go/no-go evidence

`go-no-go/` holds the evidence for the three go/no-go questions of issue #4. Its README gives the answers.
