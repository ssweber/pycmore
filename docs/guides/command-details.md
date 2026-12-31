# Command details

Every option, rule and exit code of the `pycmore` command. [The pycmore command](command.md) shows how to use it.

## Options

| Option | Commands | What it does |
|---|---|---|
| `--force` | `pull` | Replace files that you edited and have not pushed, or files from another project. Without it, `pull` refuses. |
| `--force` | `convert-screens` | Replace the `.cmpv` file if it exists. Without it, `convert-screens` refuses. |
| `--force` | `add-screens` | Go on if the screens do not fit on the panel. It does not skip the check of the tags. |
| `--alarms [FILE.mgp]` | `pull`, `diff`, `push` | Work only on [the alarms of a saved C-more Micro project](#alarms-of-a-c-more-micro). |
| `--no-agents` | `pull`, `write-script` | Do not write [the guide for AI agents](command.md#work-with-an-ai-agent) and the cheat sheet, and do not change `AGENTS.md` or `CLAUDE.md`. |
| `--exe PATH` | `convert-screens` | Use this `EA-PGM.exe` of C-more 9.03. You need it only if pycmore does not [find C-more](#where-c-more-is-installed). |
| `--timeout SECONDS` | `convert-screens` | Set the longest that one step in C-more may take. The default is 300. |
| `--dry-run` | `push`, `undo`, `add-nicknames`, `add-screens` | Show the changes and write nothing. `push --dry-run` fails if a push would refuse now. |
| `--backup-dir DIR` | `push`, `undo` | Put the backup in this folder, not in the workspace. |
| `--device NAME` | `add-nicknames` | Name the CLICK device that the nicknames belong to. |
| `--screen N`, `--all DIR`, `--full` | `screenshot` | Save screen `N`, every screen, or the canvas with the grey area. |
| `--json` | every command | Print one JSON object instead of text. |
| `--hwnd HWND`, `--pid PID` | every command that uses the open C-more | Pick one C-more when several are open. |
| `--version` | none | Print the version of pycmore. |

You can put `--json`, `--hwnd` and `--pid` before or after the command name. `restore`, `add-nicknames`, `convert-screens`, `check-languages` and `write-script` ignore `--hwnd` and `--pid`, because they do not use the C-more that you have open. Run `pycmore --help`, or `pycmore push --help`, for the same list.

If more than one C-more shows its main window on your desktop and you give neither `--hwnd` nor `--pid`, pycmore stops and lists them. Two rules narrow the choice:

- Each command looks only at the programs in which it works. An open EA9 does not matter to `screenshot`, for example.
- If you pulled the workspace before, `pull`, `diff`, `push` and `undo` look only at the program that you pulled it from.

A C-more with no main window on your desktop does not count. In the Task Manager, the process of C-more is `EA-PGM.exe`, and that of C-more Micro is `EA1-PGM.exe`.

## The files

```text
plant/
  tags.csv
  messages.json
  events.json
  AGENTS.pycmore.md
  cmore-cheatsheet.md
  AGENTS.md
  CLAUDE.md
  .pycmore/base.json
  .pycmore/last_push.json
  .pycmore/backups/
  .pycmore/edits/
```

Edit the first three files. The next four are for [an AI agent](command.md#work-with-an-ai-agent). `diff`, `push`, `undo` and `restore` do not use them. Leave `.pycmore` alone. `base.json` records what the project held at the pull, and which program had it open. `push` uses it to see whether someone changed the project in C-more after the pull. `last_push.json` records what the last push wrote, for `undo`. `push` and `undo` put their backups of the project's database in `backups`. `edits` holds [backups of the three files](#backups-of-your-edits).

Keep the encoding of each file when you save it. `tags.csv` is in Windows-1252, as C-more's export is. `messages.json` and `events.json` are in UTF-8 without a byte-order mark. pycmore refuses a file that starts with a byte-order mark and says which encoding to save it in. If your editor saves `tags.csv` as UTF-8 without one, pycmore cannot tell, and a letter such as `ü` in a tag name becomes other characters.

`tags.csv` is in the format of C-more's Tag Name Database export. `pull` writes the rows of C-more's export, without the tags that it leaves out. Two forms of an address differ. [Where the export and the import differ](../formats/tags.md#where-the-export-and-the-import-differ) says which. You can open the file in a spreadsheet or import it in C-more. [Tags](../formats/tags.md#columns) describes the columns.

A spreadsheet removes the zeros at the start of a Modbus address. `00012` becomes `12`. C-more may import such a short number as another address, so pycmore refuses it in `push`. `012345` becomes `12345`, which is a discrete input and not the coil 12345. `push` refuses `12345` if a Modbus tag of the project has `012345`. It cannot see the lost zero if no tag of the project has `012345` yet. So import `tags.csv` into the spreadsheet with the column `Address` as text, and do not just open it.

A tag can use one bit of a word or a part of a timer, such as `V10/03` or `T0.Done`. pycmore knows these addresses for a DirectLOGIC, a Do-more, a Modbus device, a MicroLogix, a Siemens S7 and a Productivity. [Bits and parts of an address](../formats/tags.md#bits-and-parts-of-an-address) has the drivers and the forms. For any other PLC, do not import the file in C-more if it has such a tag. `pull` writes a part as a number there, and nobody has tested whether C-more reads it. C-more makes an internal tag from an address that it cannot read, and warns only in the import log.

In `messages.json` and `events.json`, pycmore leaves out empty texts at the end of a list of texts. A color is `"#RRGGBB"`, or `"#AARRGGBB"` when it is not opaque. EA9 and C-more Micro store a color as a number of a palette. `pull` writes the color that has this number.

The `text_size` of a message is the number that the program stores. For C-more Micro, it is a number in a list of sizes and not a size in points. For example, 0 is 6x6. A message without a `text_size` gets 12 in C-more 9.03. In C-more Micro, it gets 3, which is 8x16.

### The data type of a trigger

A trigger in `events.json` names the data type of its tag. The default is `"D"`.

| Data type of the tag | `data_type` of the trigger |
|---|---|
| `Discrete` | `D` |
| `Signed_int_16`, `Signed_int_32` | `S16`, `S32` |
| `Unsigned_int_16`, `Unsigned_int_32` | `U16`, `U32` |
| `BCD_int_16`, `BCD_int_32` | `B16`, `B32` |
| `Floating_PT_32` | `F32` |

## What `pull` leaves out

`pull` lists each record that it leaves out, with the reason:

- a tag whose name or address holds a character that `tags.csv` cannot hold. The file uses the Windows-1252 code page, as C-more's export does.
- a message whose number is below 1,
- a message or alarm text that holds an embedded value, which shows the live value of a tag,
- an event whose trigger is not one tag, or whose actions are not one Alarm,
- a message or event of an EA9 or C-more Micro project whose color number is not in the palette.

C-more's Event Manager shows the type "Tag" for two kinds of event: one whose trigger is one tag, and one whose trigger combines several tags. pycmore works only with the first. For the second, it says "its trigger is a combination of tags".

`pull` does not write or list C-more's system tags, such as `SYS ...`. C-more's export leaves them out too.

`push` refuses to change a record that `pull` left out. Change such a record in C-more.

## Backups of your edits

`pull` replaces the three files. If they hold a record that the project does not hold with the same values, `pull` first copies them to a new folder in `.pycmore/edits`. It prints the folder and lists those records. It also makes the copy if it cannot read one of the files. If it cannot read `.pycmore/base.json`, it cannot tell which size a message without a `text_size` has. Then it also copies files with such a message. If the copy fails, `pull` replaces nothing and exits with 1.

For example, C-more closes without saving after a push. The next `pull` then backs up the records that you pushed. A record that somebody changed or deleted in C-more since the last `pull` is backed up too.

`restore` puts the files back. It does not need C-more:

```bash
pycmore restore plant
pycmore restore plant list
pycmore restore plant 20261217T093000Z
```

The first command uses the newest backup. The second lists the backups, the newest first, with their local time and their files. The third uses an older one. The name of a backup is a time in UTC.

**Run `pycmore diff plant` after `restore`, before you push.** The files hold old values. If somebody has changed a record in C-more since then, `diff` lists it as an update, or as an addition if it was deleted. A push would undo that change. Edit the files to keep what C-more holds.

- If the workspace holds a record that the backup does not, `restore` backs up the workspace's files first. That backup is then the newest, so a second `pycmore restore plant` puts them back.
- `restore` puts back every file of the backup, or none if one cannot be replaced.
- `restore` changes only the files that the backup has. To take a push out of the project, use [`undo`](#what-undo-does).
- pycmore keeps the last 20 of these backups and deletes older ones. Backups of `alarms.json` count apart. It makes no second backup of the same files. If a backup already holds them, pycmore renames it to the current time. The old name then no longer works, so run `pycmore restore plant list`. It never deletes a backup in `.pycmore/backups`.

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

In the output of `diff`, `+` marks a record that `push` would add, and `~` marks one that it would update. For an update, `diff` lists each field that changes. For an added record, it lists the fields that say which record it is or what the operator sees, and each other field that does not hold its default. `--json` lists every field.

If the project holds a record that the workspace does not, `diff` lists it after the words "not deleted". `push` leaves it in the project.

If the project changed since the pull, or pycmore cannot use the backup folder, the last line of `diff` says that `push` will refuse, and why. `diff` still exits with 0. `--json` gives the reason in `push_refusal`, which is `null` if `diff` found none. If your edits change the data type of a tag, the last line says so. `push` then has C-more count the uses of the tags first, and refuses if the project uses such a tag. `push_counts_uses` in `--json` is `true` then. `diff` does not check whether C-more is busy. `pycmore push DIR --dry-run` makes the checks that `push` makes before it writes, and fails with the same error and exit code. It makes no backup, so it cannot see that you may not write to the backup folder or that the disk is full. It also cannot see that the database will refuse the write. If a data type changes, it cannot see a use of the tag that C-more has not counted yet.

If a record is not valid, `diff` lists every change, then the reasons, and exits with 1. `--json` has the reasons in `error.details`.

## What `push` does

1. It refuses if the open project has another file name than the project that you pulled. Pull this project into another folder. It also refuses while C-more is busy. Close the dialog in C-more and run `push` again.
2. It checks each record that it adds or changes. If any of them is not valid, `push` lists every problem and writes nothing.
3. It refuses if the tags, messages or events of the project changed since the pull. See [If the project changed since the pull](command.md#if-the-project-changed-since-the-pull).
4. It copies `EA_.mdb`, the database of the open project, to `.pycmore/backups` in the workspace, or to the folder that `--backup-dir` names.
5. It checks again that C-more is not busy. Then it writes all changes in one transaction. If a row changed in the meantime, or the database refuses one change, the transaction rolls back and the project stays as it was. If a `pull` replaced the files of the workspace since `push` read them, `push` also stops before the write.
6. It reads every changed record back and compares it with the workspace.
7. It opens C-more's Tag Name Database and closes it with OK, so that C-more asks you to save the project. C-more Micro does not ask after that OK. There, `push` also opens Project Option and closes it with OK. Auto Save of [EA9](recovery.md#c-more-can-save-by-itself) and of [C-more Micro](recovery.md#c-more-can-save-by-itself) may save the push by itself after this step. If somebody changes a setting in Project Option before pycmore presses OK, or opens another window, pycmore does not press OK and exits with 4. A tooltip does not count as a window here. Finish the dialog yourself then. If C-more shows a window that pycmore does not expect, pycmore stops and presses nothing more. You then see the window in C-more.
8. It prints what it wrote and the path of the backup, and reminds you to save the project in C-more.

If your edits change the data type of a tag, `push` also opens the Tag Name Database and closes it with OK before step 4. See [the rules for tags](#the-rules-that-push-checks).

**OK in the Tag Name Database may crash C-more if you imported a Language Edit file that changes language 1 of an object's OffText.** Before you push, save the project with Save Project As, close C-more, start it again and open the saved project. See [Language Edit can crash C-more](translations.md#language-edit-can-crash-c-more).

C-more is busy while it shows a dialog or another window of its own, while its main window is disabled, while the file `EA_.ldb` exists, or while a program holds `EA_.mdb` open. A tooltip counts as a window.

After a push, the workspace matches the project. You can edit it and push again without a pull. If you save an edit while `push` runs, the next `push` writes it. If another `pull` replaces the files after the write, `push` keeps the files of that `pull` and warns you. Run `diff` then, before you push again. If you close the project without saving it, or C-more crashes before you save, the project may not hold the records that you pushed. Run `pull`, which [backs them up](#backups-of-your-edits). Then run `restore`, `diff` and `push`.

`push` never deletes a record. To delete one, delete it in C-more, then run `pull` again. `undo` deletes the records that the last push added.

### The rules that `push` checks

`push` checks only the records that it adds or changes. A record that the project already holds unchanged stays as it is, even if `push` would refuse to write it.

Tags:

- The device must be one of the project's devices, with the same protocol id. An internal tag has no address.
- `push` adds and changes internal tags and the tags of these PLCs: a CLICK, a Productivity, and the five kinds of PLC in [Bits and parts of an address](../formats/tags.md#bits-and-parts-of-an-address). It refuses a tag on any other driver.
- The address of a CLICK tag must be in one of the banks X, Y, C, T, CT, DS, DD, DH, DF, TD, CTD and TXT, within CLICK's range, and the bank must hold the tag's data type. For the other PLCs, C-more's dialog "Tag Name - Add" must offer the address with the data type.
- pycmore refuses to change the data type of a tag that the project uses. A tag counts as used if an event's trigger names it, or if C-more has counted a use of it in the project. C-more does not count when you import a screen. So if a data type changes, `push` opens the Tag Name Database before the write and closes it with OK. C-more then counts the uses again. After this step, C-more 9.03 and EA9 can ask you to save the project, also if `push` then refuses.
- The name of an added tag must differ from the name of every other tag in more than case. That includes the system tags and the other tags of the push.

Messages and events:

- An event's trigger tag must be in the project or in the same push. It cannot be a string tag.
- The Alarm action must be checked, so `enabled` cannot be `false`. C-more's import refuses an event with no checked action.
- A text must not hold an embedded value.
- In EA9, a color must be one of the 128 colors of its palette. `push` names the closest one.
- The limits of pycmore's writers hold, such as message numbers from 1 to 999. [Known limits](../limits.md#sizes) lists them.

Two rules stop only an added event. C-more keeps its own number for each trigger and each action, apart from the event number that you see.

- `push` gives an added event the numbers that C-more's own import would give it. If another event already has one of them, `push` refuses to add any event. See [If an event number is already taken](#if-an-event-number-is-already-taken).
- `push` refuses if C-more's tables of triggers and alarms do not match its list of events. Add the events in C-more then.

### The rules for C-more Micro

In C-more Micro, `push` writes tags and messages. The rules above hold, and these too:

| Value | Rule |
|---|---|
| Name of an added tag | In capitals, at most 40 characters |
| `Ascii_String` tag | At most 40 characters |
| `Ascii_String` tag of a Productivity | An even number of characters. The import of C-more Micro changes an odd one. |
| Modbus address | The number has four digits, or five above 9999: `40010` and not `400010` |
| Message number | 1 to 255 |
| Message text | At most 128 printable ASCII characters. The fonts have no `é` and no `°`. |
| `texts` | One text. The project has one language. |
| `text_size` | 0 to 12, the number of a size: 6x6, 6x6 bold, 6x8, 8x16, 16x16, 32x16, 32x32, 4x6, 8x32, 8x64, 16x32, 16x64 and 32x64 |
| `text_color` | One of the 128 colors of C-more Micro. `push` names the closest one. |
| `sound_repeat` | 1 to 10 |
| `events.json` | No events |

A message in C-more Micro has no `back_color`, `text_blink`, `back_blink`, `log` or `sound_file`. `push` refuses to change them. Leave them out of a message that you add.

`pull` also shows a tag whose name is not in capitals, if the project has one. `push` can change such a tag. `add-nicknames` writes the name of a new tag in capitals.

### If an event number is already taken

`push` says that it cannot add events yet, because an `EventID` or `ActionID` is already in a table. C-more numbers the triggers and actions again when you import an event that the project already has.

In EA9, take the new events out of `events.json` and push your other edits. Then add the events in the EA9 editor and run `pycmore pull` again. The steps below do not work there, because the EA9 editor refuses the colors in the file of `write_events_all_xls`.

In C-more 9.03, follow these steps. Nobody has tested them together, so keep the copy of the project until you have checked the result:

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

## Alarms of a C-more Micro

With `--alarms`, `pull`, `diff` and `push` work on the saved `.mgp` file and only on its alarms. [Change the alarms of a project](screens-micro.md#change-the-alarms-of-a-project) shows the steps. `push` refuses while C-more Micro is open on your computer, whatever project it shows. `pull` and `diff` then say when the file was last saved. Without that note, C-more Micro can still be open on another computer, or have just started.

- **`pull` remembers the file**, so `diff` and `push` need no name. If you moved or renamed it, name it once more, as in `pycmore push plant --alarms NEW.mgp`. While the old file is still there, they refuse another one.
- **`alarms.json` holds the fields of [`MicroAlarm`](../reference/api/screens.md#pycmore.screens.MicroAlarm)**, in UTF-8. Leave out `backlight`, `beep` and `led` if the alarm does not use them.
- **`push` replaces the whole list.** It refuses if the alarms in the file changed since the pull, if an alarm is not valid, or if the project does not have the tag. It also refuses if the tag of an alarm got another type, address or PLC. You can save other changes in C-more Micro between the pull and the push.
- **The copy is beside the project file**, such as `line3-old.mgp`. pycmore never replaces or deletes a copy. `--backup-dir` does not work here.
- `pull` backs up your edits of `alarms.json` as it does with [the other files](#backups-of-your-edits), and `restore` puts them back. The `records` of such a backup are the places of the alarms in the list.
- `push` also refuses while another user of the computer has C-more Micro open. It does not see one that has just started and shows no window yet.
- After the write, `push` reads the file again and compares the alarms. If they differ, it exits with 4 and names the copy.

## What `undo` does

`undo` takes back the last push from this workspace. It deletes the records that the push added. It restores the old values of the records that the push updated. You can run it before or after you save the project in C-more. Do not work in C-more while `undo` runs. It does not change `tags.csv`, `messages.json` or `events.json`.

1. It refuses if the open project has another file name than the project that you pushed to, or while C-more is busy.
2. It compares the backup of `EA_.mdb` that the push made with the open project. If the project is not exactly the backup plus the records of the push, `undo` names the records that differ and refuses. A change on a screen does not count.
3. It refuses if C-more counts a use that the push did not make of a tag that it added or whose data type it changed, such as an object on a screen.
4. It copies `EA_.mdb` as it is now to `.pycmore/backups`, or to the folder that `--backup-dir` names.
5. If the push added a tag or changed a data type, it opens C-more's Tag Name Database and closes it with OK. C-more then counts again how often the project uses each tag. `undo` repeats steps 2 and 3 with that count.
6. It checks again that C-more is not busy, and writes all changes in one transaction. If a row changed in the meantime, the transaction rolls back.
7. It compares every table with the backup of the push.
8. It opens the Tag Name Database and closes it with OK, so that C-more asks you to save the project. In C-more Micro, it then also opens Project Option and closes it with OK, as `push` does.

If `undo` refuses, it changes no record. If it refuses after step 5, C-more may still ask you to save the project. [When `undo` refuses](recovery.md#when-undo-refuses) says what you can do.

Your files keep the edits of the push. `pycmore diff DIR` lists them again, and `push` writes them again. To drop them, run `pycmore pull DIR --force`. If the files do not come from the project as it was before the undo, for example because you pulled another project into the folder, the output says so instead.

`undo` takes back one push. Run twice, it refuses the second time.

It lists each record that it deletes with `-`, and each one that it changes back with `~`. It also prints a warning in three cases:

- **The push took a sound file off the last message that played it.** If C-more has saved the project since, the sound is gone from the project. Choose the file again in the Message Database.
- **The push added a message.** pycmore cannot tell whether an object on a screen shows it. If one may, run `undo --dry-run` first and look at the messages that it lists.
- **The push added a tag.** Nobody has tested whether C-more counts uses outside screens, events and messages.

`undo --dry-run` checks and lists the same, and writes nothing. It does not open the Tag Name Database. So it can miss a use of a tag that C-more has not counted yet.

## What `add-screens` checks

`pycmore add-screens FILE [DIR]` compares the tags of `FILE` with the project that is open in C-more. `FILE` is the file that `write_ea9` or `write_micro` wrote. `DIR` is the workspace of that project. Without `DIR`, it is the current folder. The command refuses if the project changed since the pull.

The workspace says which program the project belongs to, and each program needs its own file:

| Your project | The file |
|---|---|
| `.cmpv`, C-more 9.03 | the `.eap9` file of `write_ea9`. After the check, `convert-screens` makes a `.cmpv` file from it. |
| `.eap9`, the EA9 editor | the `.eap9` file of `write_ea9` |
| `.mgp`, C-more Micro | the `.mgp` file of `write_micro` |

If the file is for another program, the command refuses and names the function that writes the right one.

An import brings every tag of the file, also a tag that no screen uses. It uses the tag of the project only if all of these are the same: the name, the device, the address, the data type, the length of a text, the retentive setting, and the start and the end of an array. Otherwise it adds a second tag, such as `Pump1_Cmd(1)`, and the imported screens use that one. All three programs do this. C-more Micro also adds a second tag if the data count of a number differs. `add-screens` refuses these tags:

- A tag with another address. `X1` and `X001` count as two addresses. So do two bits of a word.
- A tag with another data type, text length, array or retentive setting. In C-more Micro, also one with another data count.
- A tag that is internal on one side and a tag of a PLC on the other.
- A tag whose name differs from one of the project only in case. `write_micro` writes capitals. If your C-more Micro project has a name with small letters, rename that tag in C-more Micro.
- A tag with the name of a system tag.
- A tag on a PLC that the import cannot use. C-more compares the number that it gives each device, not the name. If you pass `workspace` to `write_ea9` or `write_micro`, the file has the PLCs of your project with their numbers. Without `workspace`, `DEV001` has the number 2 in the file, and a CLICK with another name has a number that follows from the name. Your project has that number only if it got the CLICK from an earlier import.
- A tag of a PLC that your project does not have. [The PLC of a tag](#the-plc-of-a-tag) has the rule.
- A tag that the project lacks and that `push` cannot add, such as one of a PLC for which pycmore has [no rules](../limits.md). Add it in C-more, then pull. If the file has no other problem, you can also import it without `add-screens`. The import adds these tags on the PLC that your file names.

It also refuses these tags, because nobody has tested what C-more does with them:

- A tag whose name the project has twice, in different case.
- A tag with the name of one that `pull` leaves out, because pycmore cannot compare it.

### The PLC of a tag

The rule is the same for every kind of PLC. A PLC of the file is the PLC of your project with the same name, if these are the same too:

- The number and the driver. A CLICK on Ethernet and one on the serial port have two drivers.
- Each part of the address that both the file and the project have. On Ethernet, these are the IP address, the port of the PLC and the station. On the serial port, these are the port of the panel and the station.

**An import keeps the address of the project.** If the file has another address, your screens would run another machine than the one in your code. The file has the address that you type in your code, also if you pass `workspace`. If you type none, it has the address of the `workspace`.

The file has station 1, the serial port 1 and the PLC port 502 also if nobody typed them. For a Do-more, these are station 0 and the PLC port 28784. If your project has another value there, you get a note, and C-more keeps that value.

If another PLC of your project has the address of the file, `add-screens` refuses the tags. The name says one machine and the address says another one. The message names both.

**The name can differ in one case.** The file has only one PLC, and your project has only one PLC of that kind, with the same number and driver. A CLICK on Ethernet and one on the serial port count as one kind, and so do the two of a Productivity. No other PLC of the project has the name, not even in another case. The tags then go to the PLC of the project. The import also adds a PLC with the name in the file, so the project then has two. From then on, `add-screens` refuses such a file, because it cannot tell which one you mean. Use the name of the right PLC in your code, and pass `workspace`.

This exception does not apply to a PLC that `Device` cannot make, such as one with the driver 111. Its name must be that of your project.

### The other checks

If `tags.csv` has an edit that you have not pushed, `add-screens` compares with the edited tag, because the next push writes it.

It prints a note, and does not refuse, in these cases:

- Another tag has the address of a tag that it adds.
- The file has an IP address for the PLC, and your project has none for it. C-more keeps the PLC as it is in the project.
- The file has station 1, the serial port 1 or the PLC port 502, or for a Do-more station 0 or the PLC port 28784, and the project has another value. C-more keeps the value of the project.
- The added tags go to a PLC that has no other tags, and another PLC of that kind has some.
- The project has a tag such as `Pump1_Cmd(1)`. An earlier import may have added it.
- The project has no device with the name of the PLC in the file. The import adds a PLC with that name, also if the file has only internal tags. The screens do not use it. If you pass `workspace`, this does not happen.
- The project seems to have a screen with the number of one of yours. The EA9 editor and C-more Micro then give your screen another number, and your buttons go to the old screen. This note is the first of the steps at the end. It says what to do before the import. For C-more 9.03 there is no note, because it changes the buttons too.
- The `.mgp` file has alarms. An import leaves them out. Write them into the saved project [with `push --alarms`](#alarms-of-a-c-more-micro), or type them in C-more Micro, in Setup > Alarm Control Setup.

If `tags.csv` or `messages.json` changes while the command runs, `add-screens` writes nothing and asks you to run it again.

**The messages of a C-more Micro.** A `text_lookup` shows the message that the project has for a number. `add-screens` compares the messages of the `.mgp` file with those of the project and of `messages.json`. It adds a message that the project lacks to `messages.json`, and `push` writes it. If the project has another text for the number, `add-screens` refuses. Only another color, size or sound is a note. **Do not tick Message Database in the import.** If a number is taken, C-more Micro then adds your message again, with the number after the highest one.

**The recipe sheets.** If the project has a recipe sheet with the same name as one of the file, an import of C-more 9.03 keeps the sheet of the project and shows no message. So `add-screens` compares the two sheets and refuses if they are not the same, also with `--force`. It names the recipes that differ. A number can have another form, so 4 and 4.0 are the same. Give your sheet another name, use the values of the project in your code, or delete the sheet in C-more's Recipe Database. The EA9 editor adds your sheet under another name, such as `Drinks(1)`, and your button opens that one, so `add-screens` prints only a note there. In both programs, it refuses a name that differs from a sheet of the project only in case.

**The panel.** C-more imports screens for another panel size without a message. So `add-screens` measures the picture of the screen that C-more shows, and compares it with the area that your screens use. If they do not fit, it refuses, unless you add `--force`. If the screens are for a smaller panel, it tells you that a part of the panel stays empty. It can measure only at a zoom of 100% and if C-more shows the whole screen with grey to its right and below it. If it cannot measure the panel, it prints the size that your screens need, and you must check the panel yourself. That is often so for a panel of 12 inches or more, or in portrait. A screen with the same grey as C-more's own can measure too small. If you know that your screens fit, add `--force`.

It cannot measure the panel of a C-more Micro project. It prints the size of the panel that the `.mgp` file is for. Compare it with your project yourself, also whether the panel stands upright.

With `--json`, the command prints these fields:

- `screens`: the number and the title of each screen.
- `area` and `panel`: the size that the screens need and the size of the panel. For an `.mgp` file, `area` is the size of the panel that the file is for. `panel` is `null` if pycmore could not measure it.
- `counts`: how many tags and messages are to add, waiting for a push, unchanged and in conflict.
- `changes`: the tags and the messages that it adds to the workspace.
- `waiting` and `waiting_messages`: the tags and the numbers of the messages that the workspace has and the next push writes.
- `conflicts`: each tag that would go wrong, or that pycmore cannot add. The `code` of the second kind is `missing`. A conflict has the tag of the file, of the project and of `tags.csv`, the name of the tag that C-more would add, and what you can do. That name is `null` if C-more would add none, or if nobody has tested the case.
- `sheets`: the names of the recipe sheets in the file.
- `sheet_conflicts`: each sheet that an import would leave out, or whose name differs from one of the project only in case, and the reason.
- `message_conflicts`: each message with another text in the project. It has the message of the file, of the project and of `messages.json`.
- `notes`: the notes.
- `written`: whether it changed `tags.csv` or `messages.json`.
- `ready`: whether the project has every tag and message, so that you need no push before the import. It says nothing about the panel. If `panel` is `null`, check the size yourself.

## What `convert-screens` does

`pycmore convert-screens EAP9 [OUT]` converts the file `EAP9` and writes the result to `OUT`. Without `OUT`, the result goes next to `EAP9`, with the ending `.cmpv`. The command needs C-more 9.03 on this computer.

1. It checks both paths. `EAP9` must have the layout that pycmore writes, which is that of version 6.52 of the C-more EA9 editor.
2. It starts a C-more of its own on a desktop that you cannot see.
3. That C-more opens a copy of `EAP9`, converts it and saves it as a `.cmpv` file in a temp folder.
4. pycmore ends that C-more. Then it checks that the saved file has every screen. It does not compare the tags, positions and texts.
5. It writes `OUT`.

If a step fails, `OUT` stays as it was. If C-more reports that it changed an object or left one out, the conversion fails too. If C-more showed a window that stopped the conversion, pycmore saves a picture of the window. The error message names the picture.

You can have your own C-more open. pycmore reads only the titles of its windows. If one of them shows a project with the file name of `OUT`, `convert-screens` refuses, because a later save there could replace the converted file. It cannot tell the folders apart, so it refuses also if that project is in another folder.

Without `convert-screens`, you can do the same by hand: open the `.eap9` file in C-more 9.03, confirm the conversion, and save it with Save Project As as a `.cmpv` file.

If you press Ctrl+C, pycmore ends its C-more first. That can take some seconds. If you end pycmore itself, for example in the Task Manager, Windows ends that C-more too. A folder `pycmore-ea-...` and a folder `pycmore-convert-...` can then stay in your temp folder. You can delete them.

With `--json`, the command prints these fields:

- `path`: the full path of the `.cmpv` file.
- `screens`: the numbers of the screens.
- `version`: the file version of the C-more that converted the file.
- `seconds`: how long the conversion took.

If the command fails, `picture` is the path of the picture, or `null`.

### Where C-more is installed

`convert-screens` needs C-more 9.03, and a [drawing of a lamp](screens-micro.md#drawings-of-a-lamp) needs C-more Micro 4.51. pycmore looks for them in Windows' list of installed programs, and then in the usual folders. If it does not find yours, name the folder in `pycmore.toml`:

```toml
[programs]
cm5 = "D:/HMI/C-more HMI Ver9.03"
micro = "D:/HMI/C-more micro"
```

- A command looks for `pycmore.toml` in the current folder, and `Panel` looks in the folder of your Python file. In a repository or in your home folder, both also look in the folders above.
- In `pyproject.toml`, the header is `[tool.pycmore.programs]`.
- If a folder that you set does not have the program, pycmore says so and does not look anywhere else.

## What `check-languages` checks

`pycmore check-languages EAP9 XLS` compares `XLS`, a Language Edit file, with the screens in `EAP9`. It reads the two files and writes nothing. It finds each text by the title of the screen, the name of the object and the property, as C-more does. These are the problems, by `kind` in the JSON output. If there is one of them, the command exits with 1:

| `kind` | Problem |
|---|---|
| `fit` | A translation does not fit, or C-more breaks it inside a word. The message has a size that is enough. The same kind is for a label of more than 40 characters or a text for off of more than 500. C-more refuses such a row. |
| `font` | A translation has characters that the font of its object does not have. C-more shows an empty box for each. The message names the fonts that have them. [Fonts](../reference/api/screen-settings.md#fonts) lists what each font has. |
| `object` | The file has texts for an object that the screen does not have, for example because it has another name now. C-more refuses these rows. The same kind is for a translation of a state, a button or a line that you removed from your code. |
| `changed` | Language 1 of the file is not the text of your code. An import would change it in C-more, and for some texts C-more can [crash afterwards](translations.md#language-edit-can-crash-c-more). |
| `empty` | A translation is empty. An import would empty the text in C-more. |

Three kinds are only notes. The command prints them too, and they do not change the exit code:

| `kind` | Note |
|---|---|
| `row` | The number of texts of the screens that the file does not have. An import leaves them as they are, so a file with only the rows that you changed is fine. |
| `screen` | The number of rows of screens that `EAP9` does not have. If you changed the title of a screen in your code, change it in the column Key1 of the file too. |
| `same` | The number of texts that are the same as in language 1. There is one line for each language. |

- If a text does not fit in your code either, it is not a problem of the file.
- The command checks a language only if at least one text of the file has a translation in it.
- It only counts the rows of messages and alarms.
- It can miss a title of an axis of a `trend` that is a little too long.
- C-more Micro has no Language Edit, so the command refuses an `.mgp` file.

With `--json`, the command prints these fields:

- `languages`: the languages from 2 to 9 that have a translation.
- `texts`: the number of texts that are in both files.
- `not_checked`: the number of rows of `messages`, which includes alarms, and that of each of the other `screens`.
- `problems`: each problem with its `message`, `kind`, `screen`, `object` and `language`. A value is `null` if the problem is not about one of them.

## What `write-script` writes

`pycmore write-script OLD NEW.py` reads the project `OLD` and writes the script `NEW.py`. `OLD` is an `.eap9` file of the EA9 editor 6.52 or 6.80, or an `.mgp` file of C-more Micro. pycmore looks at the contents of the file, not at its ending. It needs Windows, and no C-more. [Start from an old project](screens-old-project.md) says what the script has.

- `--exact` keeps the old places, sizes, colors, fonts and frames of all screens. The script then saves its previews in another folder and gives its project another name. So a tidy and an exact script can be in one folder. `--exact Main 5` keeps only those of the screens that you name, by the title or by the number in the old project. Put it after the two files.
- If `NEW.py` exists, the command writes nothing, because the file can have your changes. `--force` replaces it.
- The command saves the pictures of the project beside `NEW.py`, as `NEW_picture_1.png` and so on. It never replaces a file for them, also not with `--force`. If you run the command again, it uses the files that it saved before.
- The command names the old file first. In Python, `write_script` takes the new file first.
- If `write_ea9` or `write_micro` refuses the project, for example because a screen uses a system tag, the command still writes the script and exits with 0. It prints the first reason to stderr. [If pycmore refuses the project](screens-old-project.md#if-pycmore-refuses-the-project) says what you can do.
- If `OLD` is in the folder of the script or below it, you can move that folder. Otherwise the script has the whole path of `OLD`.

With `--json`, the command prints these fields:

- `path`: the script.
- `pictures`: the path of each PNG file for the script. A file from an earlier run is in the list too, and so is the picture of a call that is only a comment. The list is empty if the project has no pictures.
- `screens`: the number of screens in it.
- `missing`: the number of objects that are only comments, because pycmore cannot make them.
- `problems`: each reason why `write_ea9` or `write_micro` refuses the project. The list is empty if there is none.
- `agents`: what it did with the guide for AI agents, as in [the output of `pull`](#json-output).

## Exit codes

| Code | Meaning |
|---|---|
| 0 | The command did what it says. |
| 1 | pycmore refused the input or the request, and wrote nothing to the project. `convert-screens` also exits with 1 if C-more did not convert everything in the file or showed an error, or if pycmore could not write the `.cmpv` file. It also exits with 1 if `pycmore.toml` is not valid TOML, has a mistake in its `[programs]`, or names a folder that lacks C-more 9.03. `check-languages` also exits with 1 if it found a problem that is not only a [note](#what-check-languages-checks). `write-script` also exits with 1 if it wrote no script. |
| 2 | The command line is not valid. |
| 3 | `push --alarms` found an open C-more Micro. Or pycmore found no single C-more with a project open, the command does not work in the program that has the project open, or C-more is busy. `push` and `undo` also exit with 3 if C-more could not count the uses of the tags, before they wrote anything. They also exit with 3 if you stop them with Ctrl+C before the write, or if any other error stops them before the write. `screenshot` also exits with 3 if it could not show a screen, if it could not put C-more back as it was, or if you stopped it with Ctrl+C. If it could not write a picture, it exits with 1 when it put C-more back, and with 3 when it did not. `convert-screens` exits with 3 if there is no C-more 9.03, if a C-more has a project with the file name of the result open, or if you stopped it with Ctrl+C. It also exits with 3 if its own C-more ended, took too long or showed a window that pycmore does not know, or if the conversion failed for another reason. |
| 4 | `push` or `undo` wrote to the project, or cannot tell whether it did, and a step failed or you stopped it with Ctrl+C. |
| 5 | pycmore could not read the database, or the database refused the write and rolled it back. pycmore wrote nothing to the project. |

After exit 4 of `push --alarms`, the output names the copy of the project file. It says how to put the copy back, and what you then lose. After any other exit 4, the output says which step failed and names the backup of `EA_.mdb` from before the write. Look at C-more first, and close any dialog that it shows. Then run `pycmore diff DIR` to see what the project holds. After a push with exit 4, `undo` works only if the whole push is in the project. It compares the project with the backup to find out.

In EA9 and C-more Micro, the message can start with "Do not save in C-more yet". pycmore could not check then whether the project is as it should be. Do these steps in this order:

1. Copy the project's `.eap9` or `.mgp` file to another folder in File Explorer. Auto Save may write that file at any time, without asking. It does so if the project has unsaved changes of your own, or if a `push` or an `undo` has already pressed OK in a dialog.
2. Run the command that the message names. `pycmore diff DIR` shows what the project holds. If `undo` cannot tell whether it wrote, the message names `pycmore undo DIR`.
3. If the project is as you want it, save it in C-more. If not, [put back the backup of the database](recovery.md#put-back-the-backup-of-the-database).

Do not count on closing the project without saving. If Auto Save has saved it in the meantime, the write is in the project file.

If the write is right and only the OK at the end failed, the message says to save the project now. EA9 and C-more Micro may not ask then, and Auto Save may save the change without asking.

C-more 9.03 may not ask you to save the change either. If the output of the command says so, open the Tag Name Database in C-more, close it with OK, then save the project. If you imported a change to an OffText before, read [Language Edit can crash C-more](translations.md#language-edit-can-crash-c-more) first.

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
| `false` | The command did not change the project. It refused, you or an error stopped it before the write, the database refused the write, there was nothing to push, or you gave `--dry-run`. |
| `null` | pycmore cannot tell. The program that writes to the database stopped or sent no valid answer, or you pressed Ctrl+C during the write. |

In EA9 and C-more Micro, `push --json` and `undo --json` also have these fields after the last OK:

- `project_option`: the title of the dialog Project Option, and the `seconds` that the step took. Only C-more Micro has it.
- `save`: what can happen to the change.
    - `asks_on_close` is always `true`. The program asks to save when you close the project. If Auto Save has saved the project before that, C-more Micro does not ask. In a test, EA9 still asked.
    - `auto_save_can_save` is always `true`. pycmore does not tell you whether Auto Save is on.
    - `auto_save_backup` is the name of the file to which Backup Save copies the old project.
    - `undo` is the command that takes the push back. Only `push` has it.

If the last OK failed, both fields are missing. Auto Save may still save the change.

`push --json` has its warnings in `warnings`, such as the one about a `pull` that ran at the same time. After exit 4, the text output has them too.

`undo --json` lists the records in `changes`, with the `action` `remove` or `revert`, and the warnings in `warnings`.

`list --json` and `pull --json` give the records that they leave out, with the reasons, in `left_out`. For a C-more Micro project, `note` in `list events --json` and `notes` in `pull --json` say why there are no events.

In `pull --json` and `write-script --json`, `agents` says what pycmore did with [the guide for AI agents](command.md#work-with-an-ai-agent). `files` lists the files that it wrote or changed. `unlinked` lists each `AGENTS.md` or `CLAUDE.md` that does not name the guide. `not_utf8` lists each one that is not UTF-8 text. `kept` lists a `cmore-cheatsheet.md` of your own, which pycmore did not replace. `error` is `null`, or says why pycmore could not write the guide or the cheat sheet. The command still exits with 0 then. With `--no-agents`, `agents` is `null`.

`status --json` lists in `found` each C-more that pycmore found, with its window handle and pid. `hidden` lists the pid of each C-more without a main window. `silent` lists the pid of each C-more that does not answer. When `status` fails, `error.details` lists them.

In `target` and in `found`, `program` is `cm5`, `ea9` or `micro`.

## How pycmore reaches the project

C-more keeps the open project in a working folder, `%TEMP%\CMv9 (<main window handle>)`. The name starts with `EA9` for the EA9 editor and with `C-more micro` for C-more Micro. The tags, messages and events are in the database `EA_.mdb` there. pycmore reads and writes that file.

It uses the 32-bit Windows PowerShell (`C:\Windows\SysWOW64\WindowsPowerShell\v1.0\powershell.exe`) and the Jet 4.0 database driver that Windows includes. It works from 64-bit Python and needs neither admin rights nor another program.
