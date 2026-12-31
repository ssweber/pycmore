# Undo and recovery

```bash
# Take the last push back out of the open project. Then save the project in C-more.
pycmore undo plant
```

`undo` works before and after a save. It keeps your work on screens, and your files keep the edits. If you imported a Language Edit file that changes `Language1`, first read [Language Edit can crash C-more](translations.md#language-edit-can-crash-c-more).

## When `undo` refuses

| What `undo` says | What you can do |
|---|---|
| The project is not exactly as the last push left it. | Somebody changed a tag, a message, an event, a device or an address book after the push. If you know the old values, put them back in C-more and run `undo` again. If you do not, [put back the backup](#put-back-the-backup-of-the-database). |
| An object on a screen, or something else, uses a tag of the push. | Take the tag off the object. Open the Tag Name Database and close it with OK. Then run `undo` again. |
| The project holds nothing of the last push. | You closed the project without saving it, or the push failed. To take back an earlier push, [go back by hand](#go-back-by-hand). |
| The last push went to another project. | Open that project, then run `undo` again. If you saved it under a new name, use Save Project As with the old name in another folder, then run `undo` again. |
| The folder holds no push that pycmore can undo, or its record is damaged. | [Go back by hand](#go-back-by-hand). `undo` takes back only the last push. |
| The backup is missing, or is not the one that the push made. | Open a copy of the project from before the push. |

## Go back by hand

First copy `tags.csv`, `messages.json` and `events.json` to another folder. The next `pull` replaces them.

| Your case | The way back |
|---|---|
| You have a copy of the project file from before the push. | Close the project and open the copy. |
| You have not saved since the push, and can lose your other changes since the last save. | Close the project without saving and open it again. Look for a record of the push. If it is still there, C-more [saved by itself](#c-more-can-save-by-itself), so use another way. |
| You want to keep your work on screens, or you have no copy. | [Put back the backup of the database](#put-back-the-backup-of-the-database). |

If you have neither a copy nor a backup, look for `Documents\AutomationDirect\C-moreCM5\Backup\<name>.cmbk`. C-more 9.03 writes the project there as it was before each Save Project. It helps only if C-more has saved once since the push. Copy it to another folder before you save again. Nobody has tested how to restore a project from it.

## Put back the backup of the database

`push` copies the project's database, `EA_.mdb`, before it writes. This backup replaces **all** tags, PLCs, messages, events and address books of the project, also those that you changed in C-more since the push. Your screens stay as they are, and so do the alarms of a C-more Micro.

If an object on a screen uses a tag that was added since the push, the tag is gone afterwards. Nobody has tested what C-more does then. Nobody has tried these steps in the EA9 editor.

**If you imported a Language Edit file that changes `Language1`**, read [Language Edit can crash C-more](translations.md#language-edit-can-crash-c-more) first. Step 7 can cause that crash.

1. Copy the project file to another folder in File Explorer.
2. Open the project in C-more and close every dialog. **Do not close or restart C-more before step 7**, because its working folder changes with each start.
3. Run `pycmore status`. Check that it names your project and says `idle: pycmore may push.` Note the path after `working folder:`.

    If several C-more are open, add `--pid` to choose one. If two of them have a project with the same name, compare the line `screen:` with the screen that each one shows. If you cannot tell them apart, stop here.

4. Find the backup in `.pycmore\backups` in your workspace, or in the folder of `--backup-dir`. Its name has the project and the time of the push. Use only a backup of this project. To take back several pushes, use the backup of the first one. A backup with `-before-undo` in its name is from an `undo`. Use it only to take that `undo` back.
5. In PowerShell, first copy the database as it is now to a folder that exists. Replace the paths with yours, and use a new file name each time:

    ```powershell
    Copy-Item -LiteralPath "WORKING FOLDER\EA_.mdb" -Destination "OTHER FOLDER\EA_after_push.mdb" -ErrorAction Stop
    ```

    If `EA_after_push.mdb` is not in that folder, stop here.

6. Put the backup in place:

    ```powershell
    Copy-Item -LiteralPath "BACKUP.mdb" -Destination "WORKING FOLDER\EA_.mdb" -ErrorAction Stop
    ```

7. Open the Tag Name Database in C-more and close it with OK. In C-more Micro, also open Project Option in the File menu and close it with OK. Otherwise C-more may close the project without asking you to save it.
8. Look at the PLCs, tags, messages and events in C-more.
9. Save the project with Save Project As, under a new name. Before you push again, run `pycmore pull DIR --force`.

If a message has lost its sound, choose the sound file again in the Message Database. The backup has only the name of the file.

## C-more can save by itself

pycmore does not save the project that you have open. C-more can save a push before you do, without asking. Closing the project without saving then does not take the push back.

| Program | What we saw | The setting |
|---|---|---|
| EA9 editor | With Auto Save at 5 minutes, it wrote a push into the `.eap9` file 5 minutes later. | File > Auto Save and Backup |
| C-more Micro | With Auto Save at 5 minutes, it wrote a push into the `.mgp` file 5 minutes later. In a project that pycmore wrote, Auto Save is on, every 30 minutes. | File > Project Option |
| C-more 9.03 | It seemed to save one open project by itself, twice, 30 minutes apart. Nobody has tested this. | Auto Save and Backup |

- **Work on a copy of the project**, or turn Auto Save off before you push.
- **Do not rely on the `.bak9` or `.bak` file** of Backup Save. The next save replaces it.
- `undo` also worked after an Auto Save of C-more Micro. Nobody has tested that in the EA9 editor.

## Make a copy before you push

1. Save the project in C-more.
2. Copy the project file to another folder in File Explorer.
3. Run `pycmore pull`.

Do not make the copy with Save Project As. C-more then has the copy open, and `push` changes the copy.

## What nobody has tested

pycmore's tests tried `undo` and each way back in C-more 9.03 on a small project, and the database was the same as before the push. They put back the backup once in C-more Micro too. They did not cover:

- a restored project on a panel
- a push that ended with an error, or a crash of C-more after a push
