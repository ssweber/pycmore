# The `pycmore` command

```console
$ pycmore status
$ pycmore pull plant
$ pycmore diff plant
$ pycmore push plant
```

`pycmore` reads and changes the C-more project that you have open in C-more Programming
Software 9.03 (EA-PGM) on this computer. It works on the tags, the messages and the events
whose trigger is one tag and whose only action is an Alarm. It runs on Windows only.

You work in a folder, the workspace. `pull` writes the project's records into it. You edit
the files, `diff` shows what would change, and `push` writes the changes into the open
project. Then you save the project in C-more. pycmore never saves the project for you. C-more
may save a pushed change before you do. It has a feature named "Auto Save and Backup", and it
seemed to save one open project by itself, twice, 30 minutes apart. Nobody has tested this.

## Commands

| Command | What it does |
|---|---|
| `status` | Show which EA-PGM and project pycmore found, and whether C-more is busy. |
| `list tags`, `list messages`, `list events` | List the records of the open project. |
| `get tag NAME`, `get message N`, `get event N` | Show one record. |
| `screenshot OUT.png` | Save the screen that EA-PGM shows as a PNG file. |
| `screenshot OUT.png --screen N` | Save the screen with the number `N`. |
| `screenshot --all DIR` | Save every screen of the project, one PNG file each. |
| `pull DIR` | Write the project's records to the workspace `DIR`. |
| `diff DIR` | Show what `push DIR` would add and update. |
| `push DIR` | Write the workspace into the open project. |
| `add-nicknames NICKNAMES.csv DIR` | Add the tags of a CLICK nickname CSV to the workspace `DIR`. |

Every command accepts these options, before or after its name:

- `--json` prints one JSON object instead of text. The object has `ok`, `command` and
  `exit_code`. When the command fails, `error` holds a `code`, a `message` and a list of
  `details`.
- `--hwnd HWND` or `--pid PID` picks one EA-PGM when more than one shows its main window on
  your desktop. If more than one does and you give neither option, pycmore stops and lists
  them. An EA-PGM with no main window on
  your desktop does not count. `status --json` lists each EA-PGM that pycmore found, with its
  window handle and pid, and under `hidden` the pid of each one without a main window. When
  `status` fails, `error.details` lists them.

`pull` takes `--force`. `push` takes `--dry-run` and `--backup-dir DIR`. `screenshot` takes
`--full`. `add-nicknames` takes `--device NAME` and `--dry-run`.

Only `push` changes the project. `status`, `list`, `get`, `screenshot`, `pull` and `diff`
read it. `screenshot --screen` and `screenshot --all` also switch the screen that C-more shows,
and switch back at the end. `add-nicknames` changes the workspace and does not use the project.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | The command did what it says. |
| 1 | pycmore refused the input or the request, and wrote nothing to the project. |
| 2 | The command line is not valid. |
| 3 | pycmore found no single EA-PGM 9.03 with a project open, or C-more is busy. `screenshot` also exits with 3 if it could not show a screen, if it could not put C-more back as it was, or if you stopped it with Ctrl+C. |
| 4 | pycmore wrote to the project, or cannot tell whether it did, and a step failed. |
| 5 | pycmore could not read the database, or the database refused the write and rolled it back. pycmore wrote nothing to the project. |

After exit 4, the output says which step failed and names the backup of `EA_.mdb` from
before the write. `--json` sets `written` to `true`, or to `null` when pycmore cannot tell.
That happens when the Jet worker stops or sends no valid answer during the write. Run
`diff DIR` to see what the project holds.

## The workspace

```text
plant/
  tags.csv
  messages.json
  events.json
  .pycmore/base.json
  .pycmore/backups/
```

`tags.csv` is in the format of C-more's Tag Name Database export. `pull` writes the same
bytes that C-more's export writes for the project. You can open it in a spreadsheet or
import it in C-more.

`messages.json` and `events.json` hold one JSON object per record, in the order of the
project. A key that you leave out takes pycmore's default. pycmore leaves out empty texts at
the end of the list. A color is `#RRGGBB`, or `#AARRGGBB` when it is not opaque.

```json
{
  "format": "pycmore.events",
  "version": 1,
  "events": [
    {
      "number": 20,
      "name": "Tank high",
      "trigger": {"type": "tag", "tag_name": "Tank Level", "data_type": "F32",
                  "state": "Outside", "limit_min": 0.5, "limit_max": 95.0},
      "actions": [{"type": "alarm", "texts": ["Tank level high"], "require_confirmation": true}]
    }
  ]
}
```

The `state` of a trigger is `ON` or `OFF` for a Discrete tag. For any other tag it is
`Outside` or `Range`. The `data_type` of a trigger must match the tag's data type. A
trigger on an S16 tag has `"data_type": "S16"`, for example.

`.pycmore/base.json` records what the project held at the pull. `push` reads it to find
changes that someone made in C-more after the pull. It also lists the project's devices and
tags for `add-nicknames`.

### What `pull` leaves out

`pull` lists each record that it leaves out, with the reason:

- a tag that uses one bit of a word,
- a tag whose name or address holds a character that `tags.csv` cannot hold. The file uses
  the Windows-1252 code page, as C-more's export does.
- a message or alarm text that holds an embedded value (`<!<...!>` in C-more's export),
- an event whose trigger is not one tag, or whose actions are not one Alarm.

C-more's Event Manager shows the type "Tag" for two kinds of event: one whose trigger is one
tag, and one whose trigger combines several tags. pycmore works only with the first. For the
second, it says "its trigger is a combination of tags". It also names the Date & Time and
Screen triggers. It names every action type but Mail and FTP. For these two it shows the type
number that `EA_.mdb` holds.

`pull` does not write C-more's system tags, such as `SYS ...`. C-more's export leaves them
out too.

`push` refuses to change a record that `pull` left out. Change such a record in C-more.

## What `diff` shows

```console
$ pycmore diff plant
tags: 1 to add, 0 to update, 6 unchanged
messages: 0 to add, 1 to update, 0 unchanged
events: 1 to add, 0 to update, 3 unchanged
  + tag Tank High
      data_type: Discrete
      address: C100
      device_name: DEV001
      protocol_id: 113
  ~ message 8
      texts: ["Tank low"] -> ["Tank level low"]
  + event 20
      name: Tank high
      trigger.tag_name: Tank High
      trigger.state: ON
      actions[0].texts: ["Tank level high"]
      actions[0].show_in_list: True
      actions[0].show_banner: True
```

`diff` lists each field that an update changes. For an added record, it lists these fields:

- each field that does not hold its default,
- a tag's data type and device,
- the texts of a message or an alarm,
- an event's name, trigger tag and trigger state, and the limits if the state is `Outside`
  or `Range`,
- whether the alarm is shown in the alarm list and as a banner.

Empty texts at the end of a list are left out. `--json` lists every field and every text, so
it also shows the defaults that `push` writes, such as the colors of a message.

## What `push` does

1. It refuses while C-more is busy. C-more is busy while it shows a dialog, while its main
   window is disabled, while `EA_.ldb` exists, or while a program holds `EA_.mdb` open.
   Close the dialog in C-more and run `push` again.
2. It reads the workspace and the project. It checks each record that the push adds or
   changes. If any of those records is not valid, `push` lists every problem and writes
   nothing.
3. It refuses if the tags, messages or events of the project changed since the pull. Run
   `pull DIR --force` to start again from the project. That discards your edits.
4. It copies `EA_.mdb` to `DIR/.pycmore/backups`, or to the folder that `--backup-dir`
   names.
5. It checks again that C-more is not busy.
6. It adds and updates the records in one transaction. The transaction first reads the
   tables again. If any row changed since step 2, the transaction rolls back and `push`
   refuses. If the database refuses one statement, the transaction rolls all of them back.
7. It reads every changed record back from the database and compares it with the
   workspace.
8. It opens C-more's Tag Name Database and closes it with OK. This step makes C-more ask
   to save the project. pycmore opens the dialog only while C-more is not busy, and
   accepts only a Tag Name Database window that appeared after it asked. Before it presses
   OK, pycmore checks through MSAA that the button is an available, visible push button.
   It presses the button through MSAA. If C-more shows a window that pycmore does not
   expect, pycmore stops and presses nothing more. You then see the window in C-more.
9. It prints how many records it added and updated, the numbers of the events that it
   enabled, and the path of the backup. Then it reminds you to save the project in C-more.

`push --dry-run` does what `diff` does. Run it, or `diff`, to see each change.

`push` adds and updates records. It never deletes one. `diff` lists the records that the
project holds and the workspace does not, under "not deleted (v1)". To delete a record,
delete it in C-more.

### The rules that `push` checks

`push` checks only the records that it adds or changes. A record that the project already
holds unchanged stays as it is, even if `push` would refuse to write it.

- A tag's device must be one of the project's devices, with the same protocol id. An
  internal tag has no address.
- pycmore knows the addresses of the CLICK driver only. A CLICK tag's address must be in
  one of the banks X, Y, C, T, CT, DS, DD, DH, DF, TD, CTD and TXT, within CLICK's range,
  and the bank must hold the tag's data type. A tag on any other driver is refused.
- pycmore refuses to change the data type of a tag that the project uses. A tag counts as
  used if an event's trigger names it, or if the `Ref` column of the tag in `EA_.mdb` is
  not 0.
- The name of an added tag must differ from the name of every other tag in more than
  case. That includes the system tags and the other tags of the push.
- An event's trigger tag must be in the project or in the same push.
- `push` gives an added event the numbers that C-more's own import would give it in the
  `EventID` and `ActionID` columns of `EA_.mdb`. If another event of the project already has
  one of these numbers in the same table, `push` refuses to add any event. To go on, import
  one event with C-more's Event Manager, with Overwrite Existing Event Manager on. C-more then
  numbers every event again. Run `pull DIR --force` after that. It discards your edits, so copy
  them first.
- `push` also refuses to add events if the rows of `AlarmEventTag` or `AlarmActionAlarm` are
  not the ones that the `Alarm` table lists. Add the events in C-more then.
- An event's Alarm action must be checked. C-more's import refuses an event with no
  checked action.
- A text must not hold an embedded value.
- The limits of pycmore's writers hold, such as message numbers up to 999.

C-more's import enables a disabled event when it updates the event. `push` does the same,
and `diff` says so for each such event.

## `add-nicknames`

```console
$ pycmore pull plant
$ pycmore add-nicknames nicknames.csv plant
tags: 1 to add, 1 to update, 1 unchanged, 1 skipped (device DEV001)
  ~ tag Tank Level
      address: DS20 -> DS21
  + tag Pump Run
      data_type: Discrete
      address: Y001
      device_name: DEV001
      protocol_id: 113
  skipped Valve 2 Open (C3): C3 is the address of 'Valve Open'. Did you rename it to 'Valve 2 Open' in CLICK? If so, push your edits, rename the tag in C-more, then pull again.
Wrote plant\tags.csv. Run pycmore diff plant to see what push would change.
$ pycmore diff plant
$ pycmore push plant
```

`add-nicknames` reads a nickname CSV that CLICK, ClickNick or pyclickplc wrote, and adds its
tags to the workspace's `tags.csv`. It works on files only, so C-more does not have to run.
It needs pyclickplc: `pip install "pycmore[click]"`.

Pull before you run `add-nicknames`. The workspace does not know which tags you put on a
screen since the last pull, and `push` refuses to change the data type of such a tag.

The command uses every row that has a nickname. To choose the tags, choose the rows that you
export. ClickNick's Address Editor can export only the rows that its filter shows.

| Nickname | What the command does |
|---|---|
| The workspace has no such tag. | It adds the tag that C-more's CLICK import preset creates. |
| The workspace has the tag at the same address. | It leaves the tag as it is. |
| The workspace has the tag at another address. | It updates the address. If the new bank cannot hold the tag's data type, it also sets the bank's data type and data count. The other fields stay as they are. |

The command skips a nickname in the cases below. It lists each one with the reason, writes
the others, and exits with 0.

- The address belongs to a tag whose name is not in the CSV. You probably renamed it in
  CLICK. pycmore does not rename tags.
- The address belongs to a tag that the CSV has at another address, and the command skipped
  that move.
- The address belongs to a tag that the project has and `tags.csv` does not. The command
  cannot see this for a tag that `pull` left out.
- The name differs from another tag or nickname only in case.
- The project has a tag with the name, but `tags.csv` does not. It can be a system tag or a
  tag that `pull` left out.
- The tag is an internal tag or belongs to another device.
- The address is in the CT, SC, DH, XD, YD, TD, CTD or SD bank. No C-more file shows what the
  CLICK preset does with these banks. A tag that the workspace already has can still move to
  CT, DH, TD or CTD if the bank can hold the tag's data type.
- The tag is at the same address, but the bank cannot hold the data type that the tag has in
  `tags.csv`.
- The new address changes the data type of a tag that the project or an event uses.
- The name holds a character that `tags.csv` cannot hold, or it holds only spaces.

To rename a tag, or to change the data type of a tag in use, follow this order:

1. Run `push`, so that the workspace holds no edits.
2. Change the tag in C-more.
3. Run `pull`.

If you change the tag in C-more first, `push` refuses. If you pull before you push, `pull`
refuses.

The command writes nothing and exits with 1 if the CSV or the workspace is not valid, if the
CSV has the same nickname on two addresses or an address with a nickname on two rows, or if it
cannot tell which CLICK device to use.
It uses the CLICK device that the workspace's tags use. If they use none, it uses the
project's only CLICK device. If there is more than one to choose from, name the device with
`--device NAME`.

`--dry-run` shows the changes and writes nothing. `--json` lists the changes as `diff --json`
does, and the skipped nicknames in `skipped`, each with a `code` and a `reason`.

## `screenshot`

```console
$ pycmore screenshot screen.png
Saved 480x272 of plant.cmpv - #1 Screen 1 to screen.png.
```

`screenshot` saves the panel's screen that EA-PGM shows, without the ribbon and without the
grey area around the screen. `--full` saves the whole canvas, with the grey area.

pycmore does not read the size of the screen from the project. It finds the size in the
picture instead. It leaves out the columns at the right and the rows at the bottom that are
entirely C-more's grey (192, 192, 192). It crops the picture only if what remains has the size
of a CM5 panel, upright or not: 480x272, 800x480, 1024x600, 1280x800, 1366x768 or 1920x1080.
For a screen that is larger than C-more's view, the part of that size that fits in the view is
enough.

| What C-more shows | What `screenshot` saves |
|---|---|
| The screen has the same grey along its whole right or bottom edge, as a screen with that background color does. | The whole canvas. The output says so. |
| C-more's zoom is not 100%, or the view is scrolled so that a part of the screen is out of sight. | The whole canvas, in most cases. The output says so. |
| The screen is larger than C-more's view. | The part that the view shows, without the grey. The output says that a part may be missing. |

The check can be wrong in two cases, and the picture then leaves out a part of the screen:

- The screen ends in the same grey, and the part that is not grey has exactly the size of a
  smaller CM5 panel.
- The zoom is not 100% or the view is scrolled, and the part that C-more shows has the size of
  a CM5 panel.

Both are more likely when the screen is larger than C-more's view, because only the width or
the height has to match. Use `--full` if a part of the screen is missing.

`--json` reports the size of the saved picture in `width` and `height`. It sets `cropped` to
`true` if the picture leaves out a part of the canvas, and `note` holds the text about an
uncertain crop.

If every pixel of the canvas has the same color, the output says that the capture is blank,
and `--json` sets `"blank": true`. The exit code is 0 in all of these cases.

### Screens that C-more does not show

```console
$ pycmore screenshot --all pictures
Saved 480x272 of plant.cmpv - #1 Main to pictures\1 - Main.png.
Saved 480x272 of plant.cmpv - #2 Settings to pictures\2 - Settings.png.
2 screens
$ pycmore screenshot settings.png --screen 2
Saved 480x272 of plant.cmpv - #2 Settings to settings.png.
```

`--all` makes the folder if it is missing, and replaces a picture that has the same file name.
A file name is the screen's number and name. Each of the characters `< > : " / \ | ? *` in the
name becomes `_`.

C-more draws only the screen that it shows. So pycmore switches C-more to each screen, saves
the picture, and goes back to the screen that C-more showed at the start. It opens a screen
that is not open, and closes it again. Screens that you had open stay open, in the same order.
C-more remembers the last 12 screens that it showed, also those that are closed again. To show
another one, it closes the screen that it showed longest ago. So pycmore switches to each of your
open screens before it opens others, again after some of them, and at the end. C-more then closes
none of yours if you do not work in C-more during the run.

You see the screens change if C-more is in view. pycmore does not move the mouse and does not
bring C-more to the front.

Do not work in C-more while the command runs. Before you start it:

- Close any dialog of C-more. pycmore refuses while C-more is busy, as `push` does. Here, a
  tooltip does not count.
- Restore C-more's window if it is minimized. It can stay behind other windows. Also restore or
  close a screen window that is minimized inside C-more.
- Choose the Screen tab of C-more's Navigation panel. pycmore opens screens from the Screen
  List there. It can scroll the list and select an item in it. `--screen N` does not need the
  list if screen `N` is already open.
- If 12 screens are open and you want a picture of one that is not, close one first. C-more keeps
  at most 12 screens open, and closes another one without a message when it opens one more. So
  pycmore exits with 3 and changes nothing in C-more. It still saves screens that are already
  open.

If the project has no screen `N`, pycmore exits with 1 and lists the screens.

pycmore saves a picture once C-more shows the right screen and the picture has stopped
changing. If the picture is the same as the one of an earlier screen, pycmore waits 2 seconds
longer. If it is still the same, pycmore saves it and says so.

If C-more does not show a screen as expected, or opens a dialog, pycmore stops. It closes the
screens that it opened and goes back to the first screen, unless a dialog prevents that. Then
it exits with 3. The output lists the pictures that it saved, and everything that it could not
put back. If it could not put C-more back after a file error, it exits with 3 too.

Before pycmore opens a screen, it checks that the open screens are still those of the start. If
you opened or closed one during the run, pycmore opens no more screens, goes back to the first
screen and exits with 3. A screen that you opened stays open. pycmore cannot see a screen that
you opened and closed again between two checks. C-more remembers that screen too, so it can then
close one of yours.

You can stop the command with Ctrl+C. pycmore then closes the screens that it opened, goes back
to the first screen and exits with 3. This can take some seconds. If you press Ctrl+C again,
pycmore stops at once, and the output lists the screens that stay open.

With `--screen`, `--json` adds `screen`, with the `number` and the `name`, and `same_as`. If the
picture is the same as one that pycmore read earlier in the run, `same_as` holds the number of
that screen. Otherwise it is `null`. With `--all`, `--json` prints the `folder` and a list
`screens`. Each entry has the keys that `--screen` prints. When the command fails, `saved` lists
the pictures in the same form.

## How pycmore reaches the project

C-more keeps the open project in a working folder,
`%TEMP%\CMv9 (<main window handle>)`. The tags, messages and events are in the Jet
database `EA_.mdb` there.

pycmore reads and writes `EA_.mdb` through the 32-bit Windows PowerShell
(`C:\Windows\SysWOW64\WindowsPowerShell\v1.0\powershell.exe`) and the Jet 4.0 OLE DB
provider that Windows includes. It works from 64-bit Python and needs neither admin
rights nor an extra Python package.

## Untested

pycmore's live test runs C-more on a hidden desktop, with each screen window at its
default place. These cases have not been tested:

- EA-PGM on your own screen, with other windows over it or with EA-PGM minimized. That
  includes `screenshot` and the OK step of `push`.
- The pictures of screens that look different, in the live test. Its 21 screens look the same, so
  it checks each screen's window title and not its picture. In a trial by hand on a project with
  six screens, five of them different, the pictures matched the screens' names.
- `screenshot --screen` and `screenshot --all` in the views of C-more's Screen List other than
  thumbnails.
- `screenshot` with C-more's zoom at another value than 100%, or with the view scrolled.
- Panes or screens of EA-PGM that you moved out of its main window. `push` counts every
  visible window of EA-PGM other than its main window as busy, including a tooltip. A
  tooltip that stays up during the OK step ends `push` with exit 4, after the write.
- A tag name that differs from another only in case. C-more's own handling of such names
  has not been measured. `push` refuses them.
- An event update that leaves Save to SD as it was, on an event whose hidden
  `AlarmSaveTo` column holds a value other than 0 or 255. `push` keeps the stored value.
  Nobody has checked what C-more's import writes there.
- An added event in a project that holds a Mail or FTP action. C-more numbers the rows of
  each action type that was tested on its own, and `push` assumes the same for these two.
- A dialog that C-more opens while `push` writes. `push` checks that C-more is idle before
  the write and before the OK step, and the transaction checks that no row changed. A
  dialog that opens between those checks has not been tried.
