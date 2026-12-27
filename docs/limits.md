# Known limits

What pycmore does not do, what C-more 9.03 does that can surprise you, and what nobody has tested.

## What you need

- The `pycmore` command works on Windows only, with C-more Programming Software 9.03 (file version 9.3). It refuses any other version.
- `status`, `list`, `get`, `pull` and `diff` also work on a project that is open in the EA9 editor 6.80 or in C-more Micro 4.51. `push` and `undo` work in both too, but in C-more Micro only for tags and messages. pycmore cannot read or write the alarms of an open C-more Micro project. `push` was not tested with an EA9 panel. See [EA9 and C-more Micro](guides/command.md#ea9-and-c-more-micro).
- The command works on a project that is open in C-more. It cannot open or read a `.cmpv` file. `convert-screens` needs no open project. It writes a `.cmpv` file with a C-more of its own.
- The command adds and changes internal tags and the tags of these PLCs: a CLICK or a Productivity on Ethernet or on the serial port, a DirectLOGIC (ECOM or K-Sequence), a Do-more (built-in memory), a Modbus TCP device, a MicroLogix on EtherNet/IP and a Siemens S7 on Ethernet. `pull` also shows the tags of any other PLC, and `push` refuses to add or change one. If your `tags.csv` has a tag on a bit or a part of such a PLC, do not import the file in C-more, because nobody has tested how C-more writes that address. [Bits and parts of an address](formats/tags.md#bits-and-parts-of-an-address) has the driver numbers.
- For a DirectLOGIC, a Do-more, a Modbus device, a MicroLogix and a Siemens S7, pycmore does not warn you if two tags have the same address, or if a button writes to an address that is read-only.
- The files that the Python functions write were imported in C-more 9.03, most of them into projects for the CM5-T4W and the CM5-T7W. The `.eap9` files with screens were also imported in the EA9 editor 6.80, with an object of each type. The `.mgp` files were opened and imported in C-more Micro Programming Software 4.51 only, most of them for the EA3-T4CL.
- `read_tags_csv` reads the tag CSV of C-more Micro 4.51 too, and C-more Micro imports the file of `write_tags_csv`. It writes the names in capitals, and [it has other limits](formats/tags.md#the-csv-of-c-more-micro). pycmore cannot read or write its message and alarm files.
- For the other CM5 panels, the EA9 panels, the EA3-T6CL and the panels in portrait, only the places and the sizes of a few objects were checked. That was in the programming software and not on a panel. Nobody tried an import into a project for an EA9-T8CL, an EA9-T12CL or a panel whose name ends in `-R`. Each of them has the pixels of an EA9 panel that was tried. Of the EA9 panels, only the EA9-T7CL was tried in portrait.
- AutomationDirect did not make pycmore and does not support it.

## What the command does not write

`push` adds and updates tags, messages and events, and in C-more Micro only tags and messages. Do the following in C-more, then run `pull` again:

- Delete a tag, a message or an event. `push` never deletes, and `undo` deletes only what the last push added.
- Rename a tag. If you change a name in `tags.csv`, `push` adds a second tag and keeps the first.
- Add or change an object on a screen.
- Change a tag's data type while an event or an object uses the tag.
- Change a system tag.
- Enable or disable an event. The workspace files do not show whether an event is enabled. `push` enables each event that it adds or updates, as C-more's own import does. `diff` says so for an event that is disabled in C-more.

`push` also refuses, or `pull` leaves out:

| Record | What the command cannot handle |
|---|---|
| Tag | A change of a tag on a PLC that is not in the list above. `pull` reads such a tag. |
| Tag | A CLICK address in the bank SC, SD, XD or YD, or a bit of a CLICK address, such as `DS9/03`. |
| Tag | A name or address with a character that the Windows-1252 code page does not have. |
| Message or alarm text | An embedded value, which shows the live value of a tag in the text. |
| Event | A trigger that is a date and time, a screen, or a combination of tags. |
| Event | A trigger on a string tag. |
| Event | Any action other than one Alarm. An event with an Alarm and a Sound is left out too. |
| Event | An Alarm action whose check box is off. |

Use [C-more's import files](guides/files.md) for events with other triggers and actions.

`push` refuses to add events to some projects, because an event already has a number that C-more would give to the new one. [If an event number is already taken](guides/command-details.md#if-an-event-number-is-already-taken) says what to do.

## Sizes

| Value | Limit |
|---|---|
| Tag name | 128 characters |
| `Ascii_String` tag | 2 to 128 characters, an even number |
| Message number | 1 to 999 with the command, up to 999 with the Python functions |
| Message text | 200 characters |
| Text size of a message | 1 to 500 |
| Sound repeat of a message | 0 to 10. C-more exports 0 for a sound that loops. |
| Event number | 1 to 999 with the command, up to 999 in the Simple layout. The All layout has no such limit. |
| Event name | 40 characters with the command and in the Simple layout |
| Alarm text | 64 characters |

C-more Micro has tighter limits than C-more 9.03. For example, tag names are in capitals, and message numbers end at 255. See [its rules](guides/command-details.md#the-rules-for-c-more-micro).

When pycmore's tests imported a longer text or a higher number, C-more 9.03 refused the record and wrote a line in its import log. The event number was the exception. C-more dropped event 1000 of a Simple file without a line in the log.

For messages and events, the lowest number, 1, is a rule of the `pycmore` command. C-more accepted event 0 from a file in the All layout. [File formats](formats/index.md) has the details, and the limits of the other actions.

## EA9 may save a push by itself

After `push` and `undo`, the EA9 editor asks to save when you close the project.

**Auto Save of EA9 can write the change into your `.eap9` file before that, with no question.** You find the setting under File > Auto Save and Backup. It applies to every project that you open. In a test with Auto Save at 5 minutes, EA9 wrote the project file 5 minutes after the push. EA9 still asked at the close. The answer was No, and the file kept the push.

With Backup Save on too, EA9 first copies the old project to `NAME.bak9` in the folder that File > Auto Save and Backup names. `NAME` is the name of the project file. The help of EA9 says that the next save replaces this copy. So do not rely on it to take a push back.

After such a save, closing without saving does not take the push back. Run `pycmore undo DIR`. In a test, `undo` worked after the project was saved and opened again. Nobody has tested it after an Auto Save. If `undo` refuses, [put back the backup of the database](#put-back-the-backup-of-the-database). If you do not want EA9 to save by itself, turn Auto Save off before you push, or work on a copy of the project.

## C-more Micro may save a push by itself

C-more Micro does not ask to save a change that another program made in its database. So `push` and `undo` also open Project Option and close it with OK. C-more Micro then asks to save when you close the project.

**That OK also lets Auto Save write the change into your `.mgp` file, with no question.** Auto Save is a setting in Project Option. A project that pycmore wrote has it on, every 30 minutes. In a test with Auto Save at 5 minutes, C-more Micro wrote the project file 5 minutes after that OK and asked nothing at the close.

With Backup Save on too, C-more Micro first copies the old project to `NAME.bak` in the folder that Project Option names. `NAME` is the name of the project file. The next Auto Save replaces this copy. In the test, the `.bak` file held the project from before the push after the first Auto Save, and the project with the push after the second one. So do not rely on the `.bak` file to take a push back. Nobody has tested Auto Save with Backup Save off.

After such a save, closing without saving does not take the push back. Run `pycmore undo DIR`. In the test, `undo` also worked after an Auto Save, and the next Auto Save wrote its result into the `.mgp` file. If `undo` refuses, [put back the backup of the database](#put-back-the-backup-of-the-database). If you do not want C-more Micro to save by itself, turn Auto Save off before you push, or work on a copy of the project.

If the OK in Project Option fails, the output says that C-more may not ask. Save the project yourself then. Auto Save may still save the change before you do.

## C-more may save by itself

pycmore never saves your project. C-more may save a pushed change before you do. It has a feature named "Auto Save and Backup", and it seemed to save one open project by itself, twice, 30 minutes apart. Nobody has tested this. If you are not sure about a push, work on a copy of the project.

## Undo a push

`pycmore undo DIR` takes the last push from the workspace `DIR` back out of the open project. It works before and after a save, and it keeps your work on screens. [What `undo` does](guides/command-details.md#what-undo-does) describes it. Use it first.

`undo` refuses if it cannot tell the push from other changes. Then go back by hand. There are three ways. pycmore's live tests tried `undo` and all three on a small project in C-more 9.03. Each time, the tables of the project's database and C-more's exports were the same as before the push.

### When `undo` refuses

| What `undo` says | What you can do |
|---|---|
| The project is not exactly as the last push left it. | Somebody changed a tag, a message, an event, a device or an address book after the push. Change the records back in C-more if you know how they were, then run `undo` again. If you do not, put back the backup of the database. |
| An object on a screen, or something else, uses a tag of the push. | Take the tag off the object. Open the Tag Name Database and close it with OK. Then run `undo` again. |
| The project holds nothing of the last push. | You closed the project without saving it, or the push failed. An earlier push may still be in the project. To take that one back, go back by hand. |
| The last push went to another project. | Open that project, then run `undo` again. If you saved it under a new name, use Save Project As with the old name in another folder, then run `undo` again. |
| The folder holds no push that pycmore can undo. | Go back by hand. `undo` takes back one push, the last one, and it needs the file `.pycmore/last_push.json` that `push` writes. |
| The folder's record of the last push is damaged. | Go back by hand. |
| The backup is missing, or is not the one that the push made. | Open a copy of the project from before the push. |

### Before you pull, make a copy

1. Save the project in C-more.
2. Copy the project's file, `.cmpv`, `.eap9` or `.mgp`, to another folder in File Explorer.
3. Run `pycmore pull`.

Do not make the copy with C-more's Save Project As. C-more then has the copy open, and `push` changes the copy. If the copy has another name, `push` refuses, because the workspace was pulled from a project with the old name.

### After a push that you do not want

Run `pycmore undo`. If it refuses, go back by hand.

First copy `tags.csv`, `messages.json` and `events.json` from the workspace to another folder. After a push, pycmore no longer counts your changes as edits. The next `pull` replaces the files without asking for `--force`. The same is true if C-more crashes before you save the project. If the files hold a record that the project does not hold with the same values, `pull` [backs them up](guides/command-details.md#backups-of-your-edits) first. `pycmore restore` puts back only those three files. It does not undo a push.

Then choose a way back:

- **You have not saved since the push, and can lose everything else that you changed since the last save.** Close the project, answer No if C-more asks to save the changes, and open it again. Then look for one record of the push. If it is still there, C-more had saved the project, so use another way. EA9 and C-more Micro ask after a push, and their Auto Save may have saved the project already. If C-more does not ask, it sees nothing to save: it may have saved the project already, or the last step of `push` failed. Look for the record in these cases too.
- **You have a copy of the project's file from before the push.** Close the project and open the copy. It holds nothing that you changed after you made it.
- **You want to keep the work that you did on screens since the push, or you have no copy.** Put back the backup of the database. You can do this before or after a save.

### Put back the backup of the database

`push` copies the project's database, `EA_.mdb`, before it writes. The database holds these records, and the backup replaces all of them, also those that you changed in C-more since the push:

- devices
- tags
- messages
- events, with their triggers and actions
- the mail address book and the FTP address book

The database of a C-more Micro project does not hold its alarms, so they stay as they are. pycmore's tests tried these steps in C-more Micro once, after a push that added a tag and a message. The database then had the same tags and messages as before the push, and the alarm was the same. Nobody has tried these steps in EA9.

The screens are not in the database, so they stay as they are. If an object on a screen uses a tag that was added since the push, the tag is gone afterwards. Nobody has tested what C-more does then.

Step 7 opens the Tag Name Database. If you imported a change to an OffText, read [Language Edit can crash C-more](#language-edit-can-crash-c-more) before you start.

1. Copy the project's file, `.cmpv`, `.eap9` or `.mgp`, to another folder in File Explorer. The copy holds the project as C-more last saved it.
2. Open the project in C-more if it is not open, and close every dialog. From here to step 6, do not close or restart C-more. Its working folder changes with each start.
3. Run `pycmore status`. If more than one C-more is open, add `--pid` to choose the one with your project. Check that the output names your project and says `idle: pycmore may push.` Note the path after `working folder:`.

    If two open projects have the same name, show a different screen in each C-more. Then run `pycmore status --pid` for each one. The line `screen:` tells you which one is yours. If you cannot tell them apart, stop here.

4. Find the backup. `push` printed its path. Without `--backup-dir`, it is in `.pycmore\backups` in the workspace, and its name holds the project's name and the time of the push. Use only a backup of this project. To undo several pushes, use the backup of the first one. `undo` makes a backup too, with `-before-undo` in its name. It holds the project as it was before the undo.
5. In PowerShell, copy the database as it is now to a folder that exists. Replace the paths with your own, and use a new file name each time:

    ```powershell
    Copy-Item -LiteralPath "WORKING FOLDER\EA_.mdb" -Destination "OTHER FOLDER\EA_after_push.mdb" -ErrorAction Stop
    ```

    Check in File Explorer that `EA_after_push.mdb` is there. If it is not, stop here.

6. Put the backup in place:

    ```powershell
    Copy-Item -LiteralPath "BACKUP.mdb" -Destination "WORKING FOLDER\EA_.mdb" -ErrorAction Stop
    ```

7. Open the Tag Name Database in C-more and press OK. Without this step, C-more 9.03 may close the project without asking you to save it. C-more Micro does not ask with this step either. To make it ask, open Project Option in the File menu and close it with OK. Do step 9 before you close the project.
8. Look at the devices, tags and messages in C-more. In C-more 9.03 and EA9, look at the events and both address books too.
9. Save the project with Save Project As, under a new name. Run `pycmore pull DIR --force` before you push again. Without `--force`, `pull` refuses because the project has another name.

**A sound file may be missing.** If the push took a sound file off the last message that played it, and C-more has saved since, the project no longer holds the sound. The backup brings back only its name. Choose the file again in the Message Database. Nobody has tested that. C-more drops the sound in the same way after its own import into the Message Database.

### If you have neither a copy nor a backup

In C-more 9.03, look for `Documents\AutomationDirect\C-moreCM5\Backup\<name>.cmbk`. C-more's Save Project writes this file from the project as it was before the save. It holds the project from before the push only if C-more has saved once since the push. Copy the file to another folder before you save the project again, because the next save may replace it. Nobody has tested how to restore a project from it.

### What the undo tests did not cover

- Save Project. The tests saved only with Save Project As.
- C-more on your own screen. The tests ran it on a desktop that you cannot see.
- A tag that you put on an object in C-more's screen editor. The test of `undo` pushed a tag with the internal number that a button already used.
- A use of a tag outside screens, events and messages, such as in the panel's settings. `undo` relies on C-more's own count of the uses. Nobody has tested whether the count includes these.
- The backup put back after C-more was closed and started again. The test closed and opened the project in the same C-more.
- Changes made in C-more between the push and a way back by hand, on screens or in the database.
- The restored project on a panel.
- A crash of C-more after the push, or a push that ended with an error.

## Language Edit can crash C-more

This is a fault of C-more 9.03. It happens without pycmore too.

File, Import, Language Edit can change language 1 of an object's OffText, the text that a button or indicator shows while it is off. C-more applies the change. After such an import, C-more 9.03 crashed when the Tag Name Database was opened and exported. In some tests it crashed after OK was pressed in the Tag Name Database. After an import that emptied the text, C-more ended or stopped working at the next import into the Message Database. The crash also followed a file that C-more had exported.

**`pycmore push` and `pycmore undo` open the Tag Name Database and press OK, so they may set off this crash.** After an import that changes language 1 of an OffText, do these steps first. Until then, do not run `pycmore push` or `pycmore undo`, and do not open the Tag Name Database or the Message Database.

1. Save the project with Save Project As.
2. Close C-more and start it again.
3. Open the project that you saved.

If you gave the project another name, pull it into a new workspace.

In a test, a project that was saved with Save Project As after such an import, and opened in a new C-more, exported everything without a crash. Nobody has tested Save Project. In that test, Language Edit was exported before the save. Nobody has tested a save with no export first. Nobody has tested `push` after these steps.

A change to language 1 of these texts has led to the crash in a test too. Do the same steps after it:

- a text of a selector while the button is off (`OffTextArray`)
- a text of a valve (`TextArray`)
- the text of a box (`Text`), which is empty unless you wrote one

Nobody has tested the steps for these texts.

A change to languages 2 to 9 of the OffText did not lead to the crash. Neither did a change to language 1 of an OnText or a LabelText. Most of these tests used one object of each kind.

pycmore's writers refuse an empty language 1 of a screen object, unless it was empty in the file that you read. They cannot tell whether the text is empty in the project too. So import a file only into the project that it was exported from. They accept a changed language 1, because they cannot tell whether it changes the project. [The Language Edit notes](formats/language.md#after-you-change-language1-of-an-offtext-a-valve-text-or-a-box-text) have the details, and [issue #39](https://github.com/ssweber/pycmore/issues/39) tracks the fault.

## Export Language Edit just before an import

C-more 9.03 can stop an import of Language Edit with "Failed to open document." In the tests, this happened for the texts of the fifth and every later screen if Language Edit was not exported since the project was opened. Use File, Export, Language Edit first, and import the file before you close the project. The import then worked for all screens.

## C-more keeps 12 screens open

C-more 9.03 remembers the last 12 screens that it showed. When it shows another one, it closes the window of the oldest without a message. If 12 screens are open, `pycmore screenshot` refuses to open one more. Close a screen in C-more first. See [Screen pictures](guides/screenshots.md#before-you-start).

## FTP actions

C-more refused every FTP action that pycmore's tests imported. `write_events_all_xls` refuses an `FTPAction` unless you pass `check_limits=False`.

## Untested

Screens from a project that pycmore converted have run on one panel, a CM5-T4W. The project from `pycmore convert-screens` is for a panel of 800 x 480 pixels. C-more imports its screens into a project for a panel of another size without a message. [`pycmore add-screens`](guides/command-details.md#what-add-screens-checks) compares the sizes. For a C-more Micro it cannot. There, check yourself that the panel in your code is the panel of your project. These cases of the command have been tested only with a stand-in for C-more:

- You turned off the "Start a Project" window that C-more shows when it starts.
- C-more shows its "What's New" window.

pycmore's live test runs C-more on a desktop that you cannot see, with each screen window at its default place. These cases have not been tested:

- C-more on your own screen, with other windows over it or minimized. That includes `screenshot` and the steps of `push` and `undo` that close the Tag Name Database with OK.
- The pictures of screens that look different, in the live test. Its 21 screens look the same, so it checks each screen's window title and not its picture. In a trial by hand on a project with six screens, five of them different, the pictures matched the screens' names.
- `screenshot --screen` and `screenshot --all` in the views of C-more's Screen List other than thumbnails.
- `screenshot` with C-more's zoom at another value than 100%, or with the view scrolled.
- Panes or screens of C-more that you moved out of its main window. `push` counts every visible window of C-more other than its main window as busy, including a tooltip. A tooltip that stays up during the last step ends `push` with exit 4, after the write.
- A tag name that differs from another only in case. Nobody has tested what C-more does with one in a tag CSV. When it imports screens, it adds the tag under a name such as `pump(1)`. `push` refuses such a name.
- An event update that leaves Save to SD as it was, on an event whose hidden `AlarmSaveTo` column holds a value other than 0 or 255. `push` keeps the stored value. Nobody has checked what C-more's import writes there.
- An added event in a project that holds a Mail or FTP action. C-more numbers the rows of each action type that was tested on its own, and `push` assumes the same for these two.
- A dialog that C-more opens while `push` writes. `push` checks that C-more is idle before the write and before the last step, and the write checks that no row changed. A dialog that opens between those checks has not been tried.

Each note under [File formats](formats/index.md) lists what is not confirmed about that file.
