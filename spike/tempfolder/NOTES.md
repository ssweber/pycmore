# Where an open C-more project lives on disk

Two live runs of EA-PGM 9.03 (file version 9.3.0.111) on the hidden desktop answered this, on
December 17, 2026. Each run opened a copy of `tests/fixtures/cmore/v9.03/fixture.cmpv` in its
`--out` folder through `cmore_session`. The scripts in this folder made the runs.

- `probe.py` opens the copy, imports a tag CSV, an Event Manager file (Simple layout) and a
  Language Edit file, exports the Event Manager and Language Edit, presses Save Project and
  closes the project. At each step it lists the files that changed under `%TEMP%`, the
  `CMv9` folder, the install folder, `%LOCALAPPDATA%\VirtualStore`, `Documents\AutomationDirect`
  and `--out`, and the files that EA-PGM holds open (`psutil`). Before launch and after exit
  it also walks all of `%TEMP%` and `%APPDATA%`. A thread polls `%TEMP%`, the `CMv9` folder,
  `--out` and EA-PGM's open files every 0.2 s. The runner refuses Save Project since #48, so
  `probe.py` no longer runs as it is.
- `probe2.py` opens the copy, exports the Event Manager, renames event 3 in the working
  `EA_.mdb`, exports the Event Manager again, and closes without saving. It called an
  earlier `mdbexec.ps1` that took only `-Sql`.
- `mdb.ps1` lists the tables of a copy of an `.mdb`, read-only, with each column's type, and
  can dump each table. `mdbexec.ps1` runs SQL in one transaction. Both need 32-bit Windows
  PowerShell, which has Jet 4.0.
- `crc.py` compares each entry of a `.cmpv` with a file of the same name in a folder, by size
  and by the CRC-32 that the zip records for the plain bytes.

The imported Language Edit file was `ontext_l1` from `tests/offtext_candidates.py`. It changes
the Language1 OnText of `Lamp_Run` from `Running` to `Lamp on`.

## The working folder

EA-PGM makes the folder `%TEMP%\CMv9 (XXXXXXXX)` when it starts, before any project is open.
`XXXXXXXX` is the handle of EA-PGM's main window, in hex. In the first run the main window was
`0x174E0A3A` and the folder was `CMv9 (174E0A3A)`. The name did not match the process id.

At startup the folder holds only empty subfolders: `12Conv`, `ObjectList`, `Panel` (with
`Recipe`, `Sound`, `g`), `Recipe`, `Sound`, `Video`, `_PANELINFO` and `g`.

When a project opens, EA-PGM unpacks every entry of the `.cmpv` into a subfolder `~cmsv` for a
moment. Then the folder root holds these files, and `~cmsv` is gone:

| File | What it holds |
| --- | --- |
| `EA_.mdb` | A Jet 4.0 database: tags, devices, the Event Manager, messages, and the mail and FTP address books. |
| `Scr1.kescr` | Screen 1 and its objects. A binary file that starts with `EA-SCR`. It holds the object texts that Language Edit shows. |
| `TagDB_Filter.xml`, `MsgDB_Filter.xml` | The filter settings of the Tag Name Database and Message Database dialogs (XML). |
| `EventMgr_Filter.xml` | The same for the Event Manager. It appears when the Event Manager is first opened. |
| `_Header.ini` | The project header (UTF-16 INI): version, maker, project type, protection. |

`MQTT` and `Web` subfolders are added as well. Right after the open, each of these files is
byte for byte the same as its entry in the `.cmpv`.

The `CMRun.*`, `*.inf`, `TransFile.ini`, `UsedMem.ini`, `_LogSetting.ini` and
`_RuntimeSetting.ini` entries of the `.cmpv` are not in the folder while the project is open.
EA-PGM writes them on Save (see below).

EA-PGM also holds Jet temp files `%TEMP%\JETxxxx.tmp` open while it uses the database.

## The tables of `EA_.mdb`

`Alarm`, `AlarmActionAlarm`, `AlarmActionBklight`, `AlarmActionExp`, `AlarmActionFTP`,
`AlarmActionMail`, `AlarmActionMath`, `AlarmActionMsgBox`, `AlarmActionScrCap`,
`AlarmActionScrChg`, `AlarmActionSound`, `AlarmActionTag`, `AlarmActionTagCopy`,
`AlarmEventDate`, `AlarmEventExp`, `AlarmEventScr`, `AlarmEventTag`, `AlarmEventTagComb`,
`AlarmEventTagCombParam`, `Device`, `FTPAddrBook`, `MailAddrBook`, `Message` and `Tag`.

There is no table for Language Edit. The text tables have 32 text columns (`Text1` to
`Text32`, `String1` to `String32`), where the export has nine.

`Tag` has the columns `TagID`, `DeviceID`, `TagName`, `Ref`, `DataType`, `DataCount`,
`Retentive`, `MemoryType`, `Address`, `Bit`, `Flag`, `ArrayStart` and `ArrayEnd`. `Ref`
seems to count the uses of a tag. The `Ref` of `Bit "Q"` went from 2 to 3 after the import
of events that use it. The change showed up in the copy taken after the Event Manager export
that followed the import, not in the copy taken right after the import. The sync runs below
say more about `Ref` (Results, point 3, and "Not tested by the sync runs").

## When each file changes

| Step | `EA_.mdb` | `Scr1.kescr` | Other |
| --- | --- | --- | --- |
| Tag import | `Tag` gains the rows | no change | `TagDB_Filter.xml` changes |
| Event Manager import | `Alarm*` tables change | no change | `EventMgr_Filter.xml` appears |
| Event Manager export | file changes, one `Tag.Ref` changes | no change | |
| Language Edit import (OnText) | file changes, no table changes | no change | |
| Language Edit export | file changes, no table changes | no change | |
| Save Project | no change | rewritten | `__EARUN_TMP.run\` appears, see below |
| Close Project | deleted | deleted | the folder keeps only its empty subfolders |

So the tag, event and message data reach `EA_.mdb` as each import ends. The OnText change of
the Language Edit import stayed in EA-PGM's memory until Save. The file changes in the rows
"no table changes" are Jet writing to the file when EA-PGM opens and closes it. No table
dumped differently.

Between steps, EA-PGM held no handle on `EA_.mdb`, and there was no `EA_.ldb`. The poller saw
EA-PGM hold `EA_.mdb` and `EA_.ldb` during a step. So EA-PGM seems to open the database for
each dialog or import and close it again. The poller looked every 0.2 s.

On Save Project, EA-PGM writes the runtime files (`CMRun.*`, `DEV001.inf`, `INTERNAL.inf`,
`TransFile.ini`, `UsedMem.ini`, `_LogSetting.ini`, `_RuntimeSetting.ini` and copies of the
three filter files) to `CMv9 (...)\__EARUN_TMP.run\`. Then it writes the `.cmpv`. Every
entry of the saved `.cmpv` had the size and CRC-32 of the file of the same name in the
working folder or in `__EARUN_TMP.run`. So the `.cmpv` is a zip of the working folder plus
the runtime files that Save builds.

The `.cmpv` is a zip whose entries are deflated and encrypted with the traditional PKWARE
scheme (flag bit 0 set, method 8, no AES header). `crc.py` reads the headers only. It cannot
read the contents without the password.

`Scr1.kescr` kept its size of 1,275 bytes after the OnText change, because `Running` and
`Lamp on` both have seven characters. Seven bytes changed, at every second offset from 931 to
943. At each of them, the old byte XOR the new byte equals the old character XOR the new
character. From this one change, the file may hold the text as UTF-16 XORed with a key
stream. No one has decoded the key stream.

## Save Project writes outside `--out`

Save Project copied the project file as it was before the save to
`Documents\AutomationDirect\C-moreCM5\Backup\probe.cmbk`. That file has the hash of
`fixture.cmpv`, which `probe.py` had copied to `--out` and opened. AGENTS.md says the runner
writes nothing outside `--out`. The runner's own steps use only Save Project As. The backup
folder holds no `pipeline.cmbk`, although every `pipeline` run saves `pipeline.cmpv` with
Save Project As. So Save Project As probably writes no backup. That is a guess from the file
names, and no run has checked it. The run left `probe.cmbk` in place.

## What is left after exit

After EA-PGM ends, `CMv9 (...)` stays in `%TEMP%` with its empty subfolders. When EA-PGM
started again, the folder of the run before was gone, and a new one appeared. Both runs saw
this. A full walk of `%TEMP%` and `%APPDATA%` before and after the first run found no other
change that EA-PGM made.

## What two EA-PGMs share

The runner may run while Sam has C-more open. It gives its EA-PGM a temp folder of its own, and
`tests/test_isolation_live.py` checks that the working folder of the other EA-PGM stays as it
was. The two EA-PGMs still share these things. No test checks what one of them does to the
other through them.

On 2026-12-22, a trial compared 75 runs beside a second EA-PGM or EA1-PGM with single runs, and
found no difference. It compared the values under the registry keys of 9.03 and EA1-PGM, and the
sizes and times of the files in the folders below, before and after each group of runs. Only the
last folders of the imports and exports had changed. The trial did not use the clipboard. It
listed the processes about every 4 seconds and saw no WebView2 process of its EA-PGMs.

In an earlier round of the same day, 22 of 23 paired runs were equal. One sheet stopped because the
Property List did not scroll. The cause is unknown. The same stop had come before while only one
run was allowed. `devtools/ea9_sheet.py` has sent such a scroll again since then.

The trial had six jobs: a small and a large sheet of `devtools/ea9_sheet.py`, one pipeline, one
round trip of `events-simple`, `tests/test_ea9_project_live.py`, and one test in which EA1-PGM opens
and saves a project. It did not cover these things:

- EA-PGM 6.80.
- `push`, `undo` and `add-screens`, and `screenshot` outside the project test.
- The import of screens, and the live tests of dials, pictures and messages.
- Anything else that EA1-PGM does.
- The files that differ between two single runs. In a saved project they are `EA_.mdb`,
  `CMRun.prj` and others, and for the pipeline also `CMRun.tag`, `CMRun.mes` and `CMRun.alm`.

- The registry key `HKCU\Software\WinSystem\EA-PGM 9.3.0.111`, where C-more 9.03 keeps its
  settings. Its subkey `Settings\Import/Export` holds the last folder of each import and export,
  in the values `AlarmMessage Path`, `TagNameDB Path`, `MessageDB Path`, `LanguageEdit Path` and
  `ProjectData Path`. After import runs of the runner, all five held folders of tests. So a
  file dialog in the user's C-more may start in such a folder. Nobody has tested that.
  `convert_ea9` imports and exports nothing. `tests/test_ea9_cmpv_live.py` checks that a
  conversion changes no value under the key.
- `%APPDATA%\AutomationDirect\C-moreCM5\Setting`.
- `Documents\AutomationDirect`, where Save Project writes its backup. The runner never sends
  Save Project.
- The clipboard. The hidden desktop is in the same window station (`WinSta0`) as Sam's.
- Possibly the WebView2 user data folder. EA-PGM starts WebView2 processes. If both EA-PGMs use
  one user data folder, they may share one browser process. If the runner's EA-PGM started it,
  it ends with the runner's session. The live test prints the folder that the runner's EA-PGM
  uses.

## EA-PGM reads a change to the working `EA_.mdb`

`probe2.py` exported the Event Manager, then changed `Alarm.EventName` of event 3 from
`Timer done; idle` to `Timer done; PROBE` in the working `EA_.mdb`. It used Jet through
32-bit PowerShell, while the project was open and no dialog was up. The next export held
`Timer done; PROBE`. The working file still held it after the export. When the run closed the
project, EA-PGM asked to save changes, and the run answered No.

So the Event Manager dialog reads the `Alarm` tables from `EA_.mdb` each time it opens. The
run tested one field of one table. The sync runs below found the same for the Tag Name
Database and the Message Database.

## Not seen

- The poller did not see `%TEMP%\__tagImport\`, `importTemp.csv` or `_tempExport.*` during
  the imports and exports. A file that lives for less than 0.2 s can slip past it.
- EA-PGM held no `.cmpv` open while the project was open.

## Not tested

- Whether EA-PGM honours `TMP` or `TEMP` in its environment. `Win32Desktop._launch` passed no
  environment to `CreateProcessW` in these runs. `tests/test_isolation_live.py` checks it.
- Whether EA-PGM, when it starts, also removes the folder of an EA-PGM that still runs.
  The same file checks it with two EA-PGMs that have different temp folders.
- What happens if an outside program writes `EA_.mdb` while an EA-PGM dialog has it open.

The sync runs below answer two questions that this list held before: whether a change to the
working `EA_.mdb` reaches the `.cmpv`, and how tag and message edits behave.

# Writing tags, messages and events into the working `EA_.mdb`

Three more runs on December 17, 2026 tested a "sync to an open project" that writes straight
into the working `EA_.mdb`. Each run held the C-more lock over two EA-PGM sessions on the
hidden desktop, and opened a copy of `fixture.cmpv` in its `--out` folder. The runs saved only
with Save Project As, into `--out`. The scripts take `OUT` and `SCRATCH` from the command line
and do not check them, so both must be new scratch folders, never a folder under
`Documents\AutomationDirect`.

- `sync_probe.py import` builds the records of `records()` with pycmore's writers and
  imports them through C-more: tags and messages with overwrite on, events with overwrite off.
- `sync_probe.py direct` runs `sync.sql` on the working `EA_.mdb` instead.
- `nodialog_probe.py` runs `sync.sql` and saves before it opens any dialog.
- `compare_sync.py` compares the exports and the table dumps of two runs.

## The records

| Kind | Added | Changed |
| --- | --- | --- |
| Tags | `Sync Bit` (Discrete, DEV001 `C100`), `Sync S16` (DEV001 `DS100`), `Sync F32` (DEV001 `DF100`), `Sync Text` (internal string, 10 characters) | `Ctr Done` moves from `CT5` to `CT6` |
| Messages | message 20, two languages | String1 of message 8 |
| Events | event 5, `Sync Bit` ON raises an alarm | |

The Tag Name Database has no comment column, so the run changed an address.

## What C-more's import writes

The import run copied `EA_.mdb` after the three imports. `sync.sql` holds those rows as SQL.
Before the live run, `sync.sql` was run on a copy of the import run's starting `EA_.mdb`, and
every table then dumped the same as after C-more's import.

- **Tag**: `TagID` is the next number after the largest (10020 to 10023). `DeviceID` is 2 for
  DEV001 and 1 for `<INTERNAL>`. A CLICK address is split: `MemoryType` `C` and `Address`
  `100`. An internal tag has empty strings in both. `DataType` is a number: 0 Discrete, 1
  S16, 2 S32, 3 U16, 4 U32, 5 BCD16, 6 BCD32, 7 F32, 8 string. `Bit` and `Flag` are 255.
  `Ref` is 0.
- **Message**: the import writes `String1` to `String9`, with `""` for an empty text, and
  leaves `String10` to `String32` null. It fills every other column.
- **Events**: one row each in `Alarm`, `AlarmEventTag` and `AlarmActionAlarm`. `Alarm.Action`
  is `0 5 1`. `AlarmActionAlarm.ActionID` is 5, one more than the largest in the fixture.
  `AlarmEventTag.TagID` is the `TagID` of the trigger tag. `AlarmEventTag.LimitMax` is
  4294967295 and `ExprString` is `0`. `Text2` to `Text32` are `""`.

Jet refused `sync.sql` with "Syntax error in INSERT INTO statement" until every column name
was bracketed.

## Results

1. **Tags.** The tag export after the direct writes held the four new tags and `CT6`. The run
   exported the Tag Name Database once before the writes, so the dialog had been open. The
   Tag Name Database reads `EA_.mdb` each time it opens. No reload step was needed.
2. **Messages.** The message export after the writes held message 20 and the new String1 of
   message 8.
3. **Events.** The Event Manager export held event 5 with the trigger `Sync Bit`.
   - `Tag.Ref` of `Sync Bit` stayed 0 after the writes, and it also stayed 0 after C-more's
     own event import. It became 1 in both runs after the next Event Manager export. The
     runner closes the Event Manager with OK after each export.
   - In `nodialog_probe.py`, the project was saved with `Ref` 0, and the saved project
     reopened with `Ref` 0. EA-PGM showed no box and no log. `Ref` became 1 after the Event
     Manager export.
   - In the same run, after the save, C-more imported event 6 whose trigger is `Sync S16`, a
     tag that only `sync.sql` had added. The import ended with "Import Completed." and no log,
     and `AlarmEventTag.TagID` of event 6 is 10021. So C-more's import also reads the tags
     from `EA_.mdb`.
4. **Persistence.** Each run saved with Save Project As, ended EA-PGM, and opened the saved
   project in a new EA-PGM. Every row of `sync.sql` was there. All four exports held the same rows
   as the exports of the import run. EA-PGM showed no import log and no box other than
   "Import Completed." and "Export Completed.". When a run closed a project after a database
   dialog had been open, EA-PGM asked to save changes, and the run answered No.
5. **Direct writes against C-more's import.** `compare_sync.py` found the same rows in the
   direct run and the import run for every kind, at every stage: after the writes and after
   the reopen. It found the same table dumps of `EA_.mdb` at every step, `Ref` included. The
   Language Edit export grew from 19 to 21 rows in both runs.

## Not tested by the sync runs

- Deleting a tag, a message or an event, and renaming a tag that an event or a screen object
  uses.
- Whether the tag lists of screen objects and their dialogs read `EA_.mdb` again. Only the Tag Name Database, the Event
  Manager, the Message Database and the imports were tested.
- Whether `Ref` counts uses by screen objects, and what a wrong `Ref` changes. In the
  fixture, `Bit "Q"` has `Ref` 2, and only event 1 uses it as a trigger. It kept `Ref` 2
  through every Event Manager export. So `Ref` seems to count more than event triggers.
- A write while a dialog is open, a write while an import runs, and two writes in a row
  with no EA-PGM step between them.
- Actions other than an alarm, triggers other than a tag, and devices.
- Whether a write alone marks the project as changed. The next section answers it.

# A step that makes EA-PGM count the project as changed

Two runs on December 17, 2026 looked for a step that makes EA-PGM ask "Save changes?" when
the project closes, after `sync.sql` has written to the working `EA_.mdb`. `dirtyflag_probe.py`
made the runs. It holds the C-more lock and starts one EA-PGM on the hidden desktop for each
variant. Each session opens a new copy of `fixture.cmpv` in its own `--out` folder, runs
`sync.sql` on the working `EA_.mdb` with no dialog open, does the variant's step and closes
the project. When EA-PGM asked to save, the run answered No. No run saved the project.
`dirtyflag_run1.json` and `dirtyflag_run2.json` hold what each run recorded.

ClickNick makes CLICK count a project as changed by opening File > Import > Nickname and
pressing Cancel in the Open dialog. Variants `tagdb_import_cancel` and `nosql_import_cancel`
try the same in the Tag Name Database.

| Variant | `sync.sql` | Step | "Save changes?" on close |
| --- | --- | --- | --- |
| `control` | yes | none | no |
| `tagdb_cancel` | yes | open the Tag Name Database, press Cancel | no |
| `tagdb_import_cancel` | yes | open the Tag Name Database, press Import, press Cancel in the Open dialog, press Cancel in the Tag Name Database | no |
| `nosql_import_cancel` | no | the same as `tagdb_import_cancel` | no |
| `tagdb_ok` | yes | open the Tag Name Database, press OK | yes |
| `nosql_ok` | no | open the Tag Name Database, press OK | yes |

## Results

1. A direct write to `EA_.mdb` does not mark the project as changed. If the user opens no
   dialog and closes the project, EA-PGM closes it without a prompt, so the writes would not be saved.
2. A cancelled import does not mark the project as changed. EA-PGM showed no window after
   the Cancel in the Open dialog. The step that works for CLICK does not work for EA-PGM.
3. Closing the Tag Name Database with OK marks the project as changed, with or without
   `sync.sql`. Closing it with Cancel does not.
4. The main frame's title read `C-more HMI (Ver9.03) - [probe.cmpv - #1 Screen 1]` at every
   step while the project was open, before and after the step that marked the project as
   changed. The title shows no "modified" marker. No control text of the main frame held `*`
   or "modif". The run read only the main frame's own control texts, so a marker in a status
   bar or a child window outside it would not have been seen.
   The run read both through Win32 and did not judge them from a screenshot.
5. The Tag Name Database is a WinForms window. Its buttons are Duplicate Tags, Filter, Saved
   Filters, Help, Cancel, OK, Replace, Export, Import, Fill Down, System Tags, Paste, Copy,
   Delete, Edit, Add and Unused Tags.

## What OK in the Tag Name Database writes

Run 2 copied the files of the working folder before the Tag Name Database opened and after
it closed with OK, and dumped the tables of `EA_.mdb`. Those copies and dumps are not
committed. The JSON records hold only each file's hash, so the values below cannot be checked
from the repo.

- In `tagdb_ok`, OK changed one cell. `Tag.Ref` of `Sync Bit` went from 0 to 1. Event 5 of
  `sync.sql` uses `Sync Bit` as its trigger. The Event Manager export set the same `Ref` in
  the sync runs. So OK also sets the `Ref` that a direct write leaves at 0.
- In `nosql_ok`, every table dumped the same before and after OK. The bytes of `EA_.mdb`
  changed. The sync runs saw Jet do this when EA-PGM opens and closes the file.
- In both variants, OK rewrote `TagDB_Filter.xml`. Its `DeviceIDString` went from `0,1\n` to
  `0,1\n-2,1\n1,1\n2,1\n`. This element seems to list the devices that the dialog's filter
  shows, as `<id>,1` lines. That reading is a guess from the file. No run checked what the
  dialog shows with each value. The file is an entry of the `.cmpv`, so a save after OK
  stores the new value.
- `Scr1.kescr`, `MsgDB_Filter.xml` and `_Header.ini` did not change.

## Recommendation

After a write to the working `EA_.mdb`, open the Tag Name Database (command 40396) and close
it with OK. This is the smallest step that the runs found. The dialog reads the tags from
`EA_.mdb` when it opens, so open it after the write, not before.

The step has a cost: OK also rewrites `TagDB_Filter.xml`, a setting that is saved with the
project. The runs do not show which change sets the "changed" flag: the `Ref` update, the
rewrite of the filter file or something inside EA-PGM.

## Not tested by these runs

- What EA-PGM does if the user answers Yes to "Save changes?" after this step. Yes probably
  runs Save Project, which writes a backup outside `--out` (#48), so the runs always answered
  No. The sync runs showed that the rows survive Save Project As.
- OK in the Message Database or the Event Manager.
- A top-level import command, such as Language Edit's Import, cancelled in its file dialog.
  The brief asked for it only if the Tag Name Database's import was unclear. That
  import gave a clear answer, so this was skipped.
- Whether the writes are gone after a close with no prompt. No run reopened such a project.
- What OK does while the user has an edit open in the Tag Name Database, or while another
  dialog is up.
- Whether OK rewrites `TagDB_Filter.xml` in a project whose filter the user has set.
