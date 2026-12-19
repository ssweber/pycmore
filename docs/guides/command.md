# The pycmore command

`pycmore` reads and changes the project that is open in C-more Programming Software 9.03 on the same computer. It runs on Windows only. The [quickstart](../getting-started/quickstart.md) shows one change from start to end.

You work in a folder, the workspace. `pull` writes the project's records into it. You edit the files, `diff` shows what would change, and `push` writes the changes into the open project. Then you save the project in C-more. pycmore never saves it for you, but [C-more may save by itself](../limits.md#c-more-may-save-by-itself).

`undo` takes the last push back, unless it cannot tell the push from other changes. So save the project and copy its `.cmpv` file in File Explorer before you pull. [Undo a push](../limits.md#undo-a-push) says how to go back by hand.

pycmore works on the tags, on the messages, and on the events whose trigger is one tag and whose only action is an Alarm.

## Commands

| Command | What it does |
|---|---|
| `pycmore status` | Show which C-more and project pycmore found, and whether C-more is busy. |
| `pycmore list tags` | List the tags of the open project. Also `list messages` and `list events`. |
| `pycmore get tag NAME` | Show one tag. Also `get message N` and `get event N`. |
| `pycmore pull DIR` | Write the project's records to the workspace `DIR`. |
| `pycmore restore DIR` | Put back workspace files that `pull` replaced. It does not change the project. See [Backups of your edits](#backups-of-your-edits). |
| `pycmore diff DIR` | Show what `push DIR` would add and update. |
| `pycmore push DIR` | Write the workspace into the open project. |
| `pycmore undo DIR` | Take the last push back out of the open project. It does not change your files. See [What `undo` does](#what-undo-does). |
| `pycmore add-nicknames CSV DIR` | Add the tags of a CLICK nickname CSV to the workspace `DIR`. See [CLICK nicknames](nicknames.md). |
| `pycmore screenshot OUT.png` | Save the screen that C-more shows as a PNG file. See [Screen pictures](screenshots.md). |

Only `push` and `undo` change the project. `add-nicknames` and `restore` change the workspace and do not need C-more.

| Option | Commands | What it does |
|---|---|---|
| `--force` | `pull` | Replace files that you edited and have not pushed. Without it, `pull` refuses. |
| `--dry-run` | `push`, `undo`, `add-nicknames` | Show the changes and write nothing. `push --dry-run` fails if a push would refuse now. |
| `--backup-dir DIR` | `push`, `undo` | Put the backup in this folder, not in the workspace. |
| `--device NAME` | `add-nicknames` | Name the CLICK device that the nicknames belong to. |
| `--screen N`, `--all DIR`, `--full` | `screenshot` | Save screen `N`, every screen, or the canvas with the grey area. |
| `--json` | every command | Print one JSON object instead of text. |
| `--hwnd HWND`, `--pid PID` | every command | Pick one C-more when several are open. |
| `--version` | none | Print the version of pycmore. |

You can put `--json`, `--hwnd` and `--pid` before or after the command name. Run `pycmore --help`, or `pycmore push --help`, for the same list.

If more than one C-more shows its main window on your desktop and you give neither `--hwnd` nor `--pid`, pycmore stops and lists them. A C-more with no main window on your desktop does not count. In the Task Manager, the process of C-more is `EA-PGM.exe`.

## The workspace

```text
plant/
  tags.csv
  messages.json
  events.json
  .pycmore/base.json
  .pycmore/last_push.json
  .pycmore/backups/
  .pycmore/edits/
```

Edit the first three files. Leave `.pycmore` alone. `base.json` records what the project held at the pull. `push` uses it to see whether someone changed the project in C-more after the pull. `last_push.json` records what the last push wrote, for `undo`. `push` and `undo` put their backups of the project's database in `backups`. `edits` holds [backups of the three files](#backups-of-your-edits).

Keep the encoding of each file when you save it. `tags.csv` is in Windows-1252, as C-more's export is. `messages.json` and `events.json` are in UTF-8 without a byte-order mark. pycmore refuses a file that starts with a byte-order mark and says which encoding to save it in. If your editor saves `tags.csv` as UTF-8 without one, pycmore cannot tell, and a letter such as `ü` in a tag name becomes other characters.

`tags.csv` is in the format of C-more's Tag Name Database export. `pull` writes the same bytes that C-more's export writes for the project, without the tags that it leaves out. You can open the file in a spreadsheet or import it in C-more. [Tags](../formats/tags.md#columns) describes the columns.

`messages.json` and `events.json` hold one JSON object for each record, in the order of the project:

```json
{
  "format": "pycmore.events",
  "version": 1,
  "events": [
    {
      "number": 20,
      "name": "Tank high",
      "trigger": {"type": "tag", "tag_name": "Tank Level", "data_type": "S16",
                  "state": "Outside", "limit_min": 100, "limit_max": 900},
      "actions": [{"type": "alarm", "texts": ["Tank level high"], "require_confirmation": true}]
    }
  ]
}
```

- A key that you leave out takes pycmore's default. The keys are the fields of [`Message`](../reference/api/messages.md), and of [`Event`, `TagTrigger` and `AlarmAction`](../reference/api/events.md).
- `texts` holds one text for each of C-more's nine languages, language 1 first. pycmore leaves out empty texts at the end of the list.
- A color is `"#RRGGBB"`, or `"#AARRGGBB"` when it is not opaque.
- The `state` of a trigger is `"ON"` or `"OFF"` for a Discrete tag. For a number it is `"Outside"` or `"Range"`, which means inside the range.
- The `data_type` of a trigger must match the tag. Its default is `"D"`, for a Discrete tag:

| Data type of the tag | `data_type` of the trigger |
|---|---|
| `Discrete` | `D` |
| `Signed_int_16`, `Signed_int_32` | `S16`, `S32` |
| `Unsigned_int_16`, `Unsigned_int_32` | `U16`, `U32` |
| `BCD_int_16`, `BCD_int_32` | `B16`, `B32` |
| `Floating_PT_32` | `F32` |

### What `pull` leaves out

`pull` lists each record that it leaves out, with the reason:

- a tag that uses one bit of a word,
- a tag whose name or address holds a character that `tags.csv` cannot hold. The file uses the Windows-1252 code page, as C-more's export does.
- a message or alarm text that holds an embedded value, which shows the live value of a tag,
- an event whose trigger is not one tag, or whose actions are not one Alarm.

C-more's Event Manager shows the type "Tag" for two kinds of event: one whose trigger is one tag, and one whose trigger combines several tags. pycmore works only with the first. For the second, it says "its trigger is a combination of tags".

`pull` does not write or list C-more's system tags, such as `SYS ...`. C-more's export leaves them out too.

`push` refuses to change a record that `pull` left out. Change such a record in C-more.

### Backups of your edits

`pull` replaces the three files. If they hold a record that the project does not hold with the same values, `pull` first copies them to a new folder in `.pycmore/edits`. It prints the folder and lists those records. It also makes the copy if it cannot read one of the files. If the copy fails, `pull` replaces nothing and exits with 1.

For example, C-more closes without saving after a push. The next `pull` then backs up the records that you pushed. A record that somebody changed or deleted in C-more since the last `pull` is backed up too.

`restore` puts the files back:

```bash
pycmore restore plant
pycmore restore plant list
pycmore restore plant 20261217T093000Z
```

The first command uses the newest backup. The second lists the backups, the newest first, with their local time. The third uses an older one. The name of a backup is a time in UTC.

**Run `pycmore diff plant` after `restore`, before you push.** The files hold old values. If somebody has changed a record in C-more since then, `diff` lists it as an update, or as an addition if it was deleted. A push would undo that change. Edit the files to keep what C-more holds.

- If the workspace holds a record that the backup does not, `restore` backs up the workspace's files first. That backup is then the newest, so a second `pycmore restore plant` puts them back.
- `restore` puts back every file of the backup, or none if one cannot be replaced.
- `restore` changes only the three files. To take a push out of the project, use [`undo`](#what-undo-does).
- pycmore keeps the last 20 of these backups and deletes older ones. It makes no second backup of the same files. If a backup already holds them, pycmore renames it to the current time. The old name then no longer works, so run `pycmore restore plant list`. It never deletes a backup in `.pycmore/backups`.

`pull --json` and `restore --json` give the backup that they made in `edits_backup`, which is `null` if they made none:

```json
{
  "name": "20261217T093000Z",
  "folder": "plant\\.pycmore\\edits\\20261217T093000Z",
  "records": {"tags": ["Tank High"], "messages": ["8"]},
  "unreadable": []
}
```

`records` holds the tag names and the message and event numbers, as text. `unreadable` lists the files that pycmore could not read. `restore --json` also gives the name of the backup that it used in `restored`, and the files that it replaced in `files`. `restore DIR list --json` gives `backups`.

## What `diff` shows

```text
> pycmore diff plant
tags: 1 to add, 0 to update, 4 unchanged
messages: 0 to add, 1 to update, 0 unchanged
events: 0 to add, 1 to update, 0 unchanged
  + tag Tank High
      data_type: Discrete
      address: C100
      device_name: DEV001
      protocol_id: 113
  ~ message 8
      texts: ["Tank low"] -> ["Tank level low"]
  ~ event 1
      actions[0].texts: ["Pump fault"] -> ["Pump 1 fault"]
      note: The event is disabled in C-more. C-more's import enables it, and so does this push.
```

`+` is a record that `push` would add, and `~` is one that it would update. For an update, `diff` lists each field that changes. For an added record, it lists the fields that say which record it is or what the operator sees, and each other field that does not hold its default. `--json` lists every field.

If the project holds a record that the workspace does not, `diff` lists it after the words "not deleted". `push` leaves it in the project.

If the project changed since the pull, or pycmore cannot use the backup folder, the last line of `diff` says that `push` will refuse, and why. `diff` still exits with 0. `--json` gives the reason in `push_refusal`, which is `null` if `diff` found none. `diff` does not check whether C-more is busy. `pycmore push DIR --dry-run` makes the checks that `push` makes before it writes, and fails with the same error and exit code. It makes no backup, so it cannot see that you may not write to the backup folder or that the disk is full. It also cannot see that the database will refuse the write.

## What `push` does

1. It refuses if the open project has another file name than the project that you pulled. Pull this project into another folder. It also refuses while C-more is busy. Close the dialog in C-more and run `push` again.
2. It checks each record that it adds or changes. If any of them is not valid, `push` lists every problem and writes nothing.
3. It refuses if the tags, messages or events of the project changed since the pull. See [If the project changed since the pull](#if-the-project-changed-since-the-pull).
4. It copies `EA_.mdb`, the database of the open project, to `.pycmore/backups` in the workspace, or to the folder that `--backup-dir` names.
5. It checks again that C-more is not busy. Then it writes all changes in one transaction. If a row changed in the meantime, or the database refuses one change, the transaction rolls back and the project stays as it was.
6. It reads every changed record back and compares it with the workspace.
7. It opens C-more's Tag Name Database and closes it with OK, so that C-more asks you to save the project. If C-more shows a window that pycmore does not expect, pycmore stops and presses nothing more. You then see the window in C-more.
8. It prints what it wrote and the path of the backup, and reminds you to save the project in C-more.

**Step 7 may crash C-more if you imported a Language Edit file that changes language 1 of an object's OffText.** Before you push, save the project with Save Project As, close C-more, start it again and open the saved project. See [Language Edit can crash C-more](../limits.md#language-edit-can-crash-c-more).

```text
> pycmore push plant
Wrote to plant.cmpv: 1 tag added, 1 message updated, 1 event updated.
Enabled events that were disabled in C-more: 1.
Backup of EA_.mdb: plant\.pycmore\backups\plant-EA_-20261217-093000.mdb
C-more's Tag Name Database opened and closed with OK.
Save the project in C-more to keep the changes.
```

C-more is busy while it shows a dialog or another window of its own, while its main window is disabled, while the file `EA_.ldb` exists, or while a program holds `EA_.mdb` open. A tooltip counts as a window.

After a push, the workspace matches the project. You can edit it and push again without a pull. If you close the project without saving it, or C-more crashes before you save, the project may not hold the records that you pushed. Run `pull`, which [backs them up](#backups-of-your-edits). Then run `restore`, `diff` and `push`.

`push` never deletes a record. To delete one, delete it in C-more, then run `pull` again. `undo` deletes the records that the last push added.

### The rules that `push` checks

`push` checks only the records that it adds or changes. A record that the project already holds unchanged stays as it is, even if `push` would refuse to write it.

Tags:

- The device must be one of the project's devices, with the same protocol id. An internal tag has no address.
- pycmore knows the addresses of the CLICK driver only. A CLICK tag's address must be in one of the banks X, Y, C, T, CT, DS, DD, DH, DF, TD, CTD and TXT, within CLICK's range, and the bank must hold the tag's data type. A tag on any other driver is refused.
- pycmore refuses to change the data type of a tag that the project uses. A tag counts as used if an event's trigger names it, or if C-more has counted a use of it in the project.
- The name of an added tag must differ from the name of every other tag in more than case. That includes the system tags and the other tags of the push.

Messages and events:

- An event's trigger tag must be in the project or in the same push. It cannot be a string tag.
- The Alarm action must be checked, so `enabled` cannot be `false`. C-more's import refuses an event with no checked action.
- A text must not hold an embedded value.
- The limits of pycmore's writers hold, such as message numbers up to 999. [Known limits](../limits.md#sizes) lists them.

Two rules stop only an added event. C-more keeps its own number for each trigger and each action, apart from the event number that you see.

- `push` gives an added event the numbers that C-more's own import would give it. If another event already has one of them, `push` refuses to add any event. See [If an event number is already taken](#if-an-event-number-is-already-taken).
- `push` refuses if C-more's tables of triggers and alarms do not match its list of events. Add the events in C-more then.

### If an event number is already taken

`push` says that it cannot add events yet, because an `EventID` or `ActionID` is already in a table. C-more numbers the triggers and actions again when you import an event that the project already has. Nobody has tested these steps together, so keep the copy of the project until you have checked the result:

1. Save the project in C-more, then copy its `.cmpv` file in File Explorer.
2. Copy your edited workspace files to another folder.
3. Choose an event that is enabled, whose trigger is one tag and whose only action is an Alarm. If the project has no such event, add your new events in C-more.
4. Export the events from C-more's Event Manager with the All layout.
5. Write a file that holds only the event that you chose, here event 1:

```python
from pycmore import read_events_all_xls, write_events_all_xls

events = read_events_all_xls("all_events.XLS")
write_events_all_xls("one_event.xls", [events[1]])
```

Then import that file and start again from the new state of the project:

1. Import `one_event.xls` in the Event Manager. Choose the All layout, and turn on "My file contains a Header Row" and Overwrite Existing Event Manager.
2. Read C-more's import log.
3. Run `pycmore pull plant --force`.
4. Make your edits again and push.

Overwrite replaces the trigger and all actions of the event. Do not use the Simple layout, because it leaves out every action but the Alarm. The event must be enabled because neither layout holds that setting, and the import enables the event.

Language Edit finds the text of an alarm by the number of its action, and these steps change the numbers. Export Language Edit again afterwards, and do not import an older Language Edit file. Its texts could go to the wrong alarms.

### If the project changed since the pull

`push` refuses if someone changed a tag, a message or an event in C-more after the pull. `diff` says so too. To go on:

1. Run `pycmore pull plant --force`. It [backs up your edited files](#backups-of-your-edits) if they hold a record that the project does not.
2. Make your edits again and push.

## What `undo` does

`undo` takes back the last push from this workspace. It deletes the records that the push added. It restores the old values of the records that the push updated. You can run it before or after you save the project in C-more. Do not work in C-more while `undo` runs. It does not change `tags.csv`, `messages.json` or `events.json`.

1. It refuses if the open project has another file name than the project that you pushed to, or while C-more is busy.
2. It compares the backup of `EA_.mdb` that the push made with the open project. If the project is not exactly the backup plus the records of the push, `undo` names the records that differ and refuses. A change on a screen does not count.
3. It refuses if C-more counts a use that the push did not make of a tag that it added or whose data type it changed, such as an object on a screen.
4. It copies `EA_.mdb` as it is now to `.pycmore/backups`, or to the folder that `--backup-dir` names.
5. If the push added a tag or changed a data type, it opens C-more's Tag Name Database and closes it with OK. C-more then counts again how often the project uses each tag. `undo` repeats steps 2 and 3 with that count.
6. It checks again that C-more is not busy, and writes all changes in one transaction. If a row changed in the meantime, the transaction rolls back.
7. It compares every table with the backup of the push.
8. It opens the Tag Name Database and closes it with OK, so that C-more asks you to save the project.

If `undo` refuses, it changes no record. If it refuses after step 5, C-more may still ask you to save the project. [When `undo` refuses](../limits.md#when-undo-refuses) says what you can do.

Your files keep the edits of the push. `pycmore diff DIR` lists them again, and `push` writes them again. To drop them, run `pycmore pull DIR --force`. If the files do not come from the project as it was before the undo, for example because you pulled another project into the folder, the output says so instead.

`undo` takes back one push. Run twice, it refuses the second time.

It lists each record that it deletes with `-`, and each one that it changes back with `~`. It also prints a warning in three cases:

- **The push took a sound file off the last message that played it.** If C-more has saved the project since, the sound is gone from the project. Choose the file again in the Message Database.
- **The push added a message.** pycmore cannot tell whether an object on a screen shows it. If one may, run `undo --dry-run` first and look at the messages that it lists.
- **The push added a tag.** Nobody has tested whether C-more counts uses outside screens, events and messages.

`undo --dry-run` checks and lists the same, and writes nothing. It does not open the Tag Name Database. So it can miss a use of a tag that C-more has not counted yet.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | The command did what it says. |
| 1 | pycmore refused the input or the request, and wrote nothing to the project. |
| 2 | The command line is not valid. |
| 3 | pycmore found no single C-more 9.03 with a project open, or C-more is busy. `undo` also exits with 3 if C-more could not count the uses of the tags, before it wrote anything. `push` and `undo` also exit with 3 if you stop them with Ctrl+C before the write. `screenshot` also exits with 3 if it could not show a screen, if it could not put C-more back as it was, or if you stopped it with Ctrl+C. If it could not write a picture, it exits with 1 when it put C-more back, and with 3 when it did not. |
| 4 | `push` or `undo` wrote to the project, or cannot tell whether it did, and a step failed or you stopped it with Ctrl+C. |
| 5 | pycmore could not read the database, or the database refused the write and rolled it back. pycmore wrote nothing to the project. |

After exit 4, the output says which step failed and names the backup of `EA_.mdb` from before the write. Look at C-more first, and close any dialog that it shows. Then run `pycmore diff DIR` to see what the project holds. After a push with exit 4, `undo` works only if the whole push is in the project. It compares the project with the backup to find out.

C-more may not ask you to save the change. If the output says so, open the Tag Name Database in C-more, close it with OK, then save the project. If you imported a change to an OffText before, read [Language Edit can crash C-more](../limits.md#language-edit-can-crash-c-more) first.

## JSON output

```text
> pycmore get tag "Tank Level" --json
{
  "ok": true,
  "command": "get",
  "kind": "tag",
  "record": {
    "tag_name": "Tank Level",
    "data_type": "Signed_int_16",
    "address": "DS20",
    "device_name": "DEV001",
    "protocol_id": 113,
    "data_count": 1,
    "retentive": false,
    "array_start": 0,
    "array_end": 0
  },
  "exit_code": 0
}
```

Every object has `ok`, `command` and `exit_code`. When the command fails, `error` holds a `code`, a `message` and a list of `details`. If the command line itself is not valid, pycmore prints the usage as text and no JSON.

`push --json` and `undo --json` say in `written` whether they changed the project:

| `written` | When |
|---|---|
| `true` | The command wrote the records. A later step may still have failed. |
| `false` | The command did not change the project. It refused, you stopped it before the write, the database refused the write, there was nothing to push, or you gave `--dry-run`. |
| `null` | pycmore cannot tell. The program that writes to the database stopped or sent no valid answer, or you pressed Ctrl+C during the write. |

`undo --json` lists the records in `changes`, with the `action` `remove` or `revert`, and the warnings in `warnings`.

`list --json` and `pull --json` give the records that they leave out, with the reasons, in `left_out`.

`status --json` lists each C-more that pycmore found, with its window handle and pid, and under `hidden` the pid of each one without a main window. When `status` fails, `error.details` lists them.

## How pycmore reaches the project

C-more keeps the open project in a working folder, `%TEMP%\CMv9 (<main window handle>)`. The tags, messages and events are in the database `EA_.mdb` there. pycmore reads and writes that file.

It uses the 32-bit Windows PowerShell (`C:\Windows\SysWOW64\WindowsPowerShell\v1.0\powershell.exe`) and the Jet 4.0 database driver that Windows includes. It works from 64-bit Python and needs neither admin rights nor another program.
