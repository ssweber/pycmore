# The pycmore command

`pycmore` reads and changes the project that you have open in C-more 9.03. You work in a folder of text files, the workspace:

1. `pull` writes the project's tags, messages and alarms into the folder.
2. You edit the files.
3. `diff` shows what would change.
4. `push` writes the changes into the open project.
5. You check them in C-more and save the project there.

The [quickstart](../getting-started/quickstart.md) does this once from start to end. If you installed pycmore with `uv add`, write `uv run pycmore` for `pycmore`. [Command details](command-details.md) has every option, rule and exit code.

Most commands also work on a project that is open in the EA9 editor or in C-more Micro. You can push tags, messages and alarms in EA9, and tags and messages in C-more Micro. See [EA9 and C-more Micro](#ea9-and-c-more-micro).

## Commands

| Command | What it does |
|---|---|
| `pycmore status` | Show which C-more and project pycmore found, and whether C-more is busy. |
| `pycmore list tags` | List the tags of the open project. Also `list messages` and `list events`. |
| `pycmore get tag NAME` | Show one tag. Also `get message N` and `get event N`. |
| `pycmore pull DIR` | Write the project's records to the workspace `DIR`. |
| `pycmore restore DIR` | Put back workspace files that `pull` replaced. See [Get your edits back](#get-your-edits-back). |
| `pycmore diff DIR` | Show what `push DIR` would add and update. |
| `pycmore push DIR` | Write the workspace into the open project. |
| `pycmore undo DIR` | Take the last push back out of the open project. See [Take a push back](#take-a-push-back). |
| `pycmore add-nicknames CSV DIR` | Add the tags of a CLICK nickname CSV to the workspace `DIR`. See [CLICK nicknames](nicknames.md). |
| `pycmore screenshot OUT.png` | Save the screen that C-more shows as a PNG file. See [Screen pictures](screenshots.md). |
| `pycmore add-screens FILE.eap9 DIR` | Check the tags of an `.eap9` or `.mgp` file before you import its screens, and add the missing ones to the workspace `DIR`. See [Check screens before an import](#check-screens-before-an-import). |
| `pycmore convert-screens FILE.eap9` | Make a `.cmpv` file for C-more from an `.eap9` file that pycmore wrote. See [Convert screens](#convert-screens). |
| `pycmore check-languages FILE.eap9 TEXTS.xls` | Check the translations in a Language Edit file before you import it. See [Check translations](#check-translations). |
| `pycmore write-script OLD.eap9 NEW.py` | Write a Python script that makes the screens of an old project of the EA9 editor or of C-more Micro. See [Start from an old project](screens-old-project.md). |

Inside a workspace, you can leave out `DIR`: after `cd plant`, run `pycmore push`. This works for `pull`, `diff`, `push`, `undo` and `add-screens`. `restore` and `add-nicknames` need the folder, such as `pycmore restore .`.

A workspace belongs to one project. If you have another one open, `pull`, `diff` and `push` stop and name both. `undo` stops if the last push from the folder went to another project. pycmore compares only the names of the project files, so after Save Project As with a new name, run `pycmore pull --force` once.

`--dry-run` shows what `push`, `undo`, `add-nicknames` or `add-screens` would do, and writes nothing. `--json` prints one JSON object, for a script or an AI agent. `pycmore push --help` lists the options of a command.

If two C-more windows are open and pycmore cannot tell which one you mean, it lists them with the name of the program and stops. Pick one with `--pid` or `--hwnd`.

## EA9 and C-more Micro

pycmore works on the project that you have open in one of these programs:

| Program | Version | Projects |
|---|---|---|
| C-more Programming Software for CM5 | 9.03 | `.cmpv` |
| C-more EA9 Programming Software | 6.80 | `.eap9` |
| C-more Micro Programming Software | 4.51 | `.mgp` |

The commands and the workspace files are the same for all three. A command that does not work in the open program stops and says so:

| Command | C-more 9.03 | EA9 | C-more Micro |
|---|---|---|---|
| `status`, `list`, `get`, `pull`, `diff` | yes | yes | yes |
| `push`, `undo` | yes | yes | tags and messages |
| `add-screens` | yes | yes | yes, with an `.mgp` file |
| `screenshot` | yes | no | no |

**EA9 and C-more Micro can save a push by itself.** After a `push` or an `undo`, both programs ask to save when you close the project. If Auto Save is on, they also write the change into your project file without asking. You find Auto Save in EA9 under File > Auto Save and Backup, and in C-more Micro in Project Option. See [EA9](../limits.md#ea9-may-save-a-push-by-itself) and [C-more Micro](../limits.md#c-more-micro-may-save-a-push-by-itself).

EA9 and C-more Micro have a palette of 128 colors. `push` refuses another color, and names the closest one. The other limits of EA9 are those of C-more 9.03.

C-more Micro has tighter limits than C-more 9.03. For example, tag names are in capitals, and message numbers end at 255. `push` refuses a record that is past them, and says why. [The rules for C-more Micro](command-details.md#the-rules-for-c-more-micro) lists the limits.

`pull` does not get the alarms of a C-more Micro project. C-more Micro writes them only into the saved `.mgp` file, and `pull` says so. `push` refuses a workspace with events in `events.json`.

A workspace belongs to one program. If you pulled it from an EA9 project, `pull` and `diff` refuse to use it for a project in another program.

## The workspace

```text
plant/
  tags.csv
  messages.json
  events.json
  AGENTS.pycmore.md
  cmore-cheatsheet.md
  AGENTS.md
  CLAUDE.md
  .pycmore/
```

Edit the first three files, and leave `.pycmore` alone. pycmore keeps its records and its backups there. The next four files are for [an AI agent](#work-with-an-ai-agent), and `cmore-cheatsheet.md` is also for you. Use one folder for each project.

`tags.csv` has the format of C-more's own tag export, so you can also open it in a spreadsheet. [Tags](../formats/tags.md#columns) describes the columns. Save it in Windows-1252, as it was. If you have a Modbus device, import the file into the spreadsheet with the column `Address` as text. If you just open it, the spreadsheet removes the zeros at the start of an address such as `00012`. Then it is another address.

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
- `texts` holds one text for each of C-more's nine languages, language 1 first.
- The `state` of a trigger is `"ON"` or `"OFF"` for a Discrete tag. For a number it is `"Outside"` or `"Range"`, which means inside the range.
- The `data_type` of a trigger must match the tag. [This table](command-details.md#the-data-type-of-a-trigger) lists them.

pycmore works on events whose trigger is one tag and whose only action is an Alarm. `pull` lists each record that it [leaves out](command-details.md#what-pull-leaves-out), and why. Change those in C-more.

## Work with an AI agent

`pull` writes `AGENTS.pycmore.md`, a guide for an AI agent that opens the folder. It says which files to edit, what each command does, and that an agent pushes only if you asked for it. The guide fits the program that you pulled from. Beside it, `pull` writes `cmore-cheatsheet.md`, the [cheat sheet](cheatsheet.md) for writing screens. The guide tells the agent to read it first.

- pycmore writes both files again at each pull. Put your own notes for the agent in `AGENTS.md`.
- If there is no `AGENTS.md` or no `CLAUDE.md`, `pull` writes a short one that names the guide.
- In an `AGENTS.md` or a `CLAUDE.md` that exists, pycmore changes only its own line. That is a line with only `<!-- pycmore:guidance -->`, or the whole line that an older pycmore wrote. If you add text to that line, pycmore leaves it as it is. If your file does not name the guide, `pull` tells you. To get the link, add a line with only that marker, and pull again.
- If you have a `cmore-cheatsheet.md` of your own in the folder, pycmore leaves it as it is and tells you.
- `write-script` writes both files next to the script. It creates no `AGENTS.md` and no `CLAUDE.md`, because they would also count for the other projects below that folder.
- With `--no-agents`, `pull` and `write-script` write and change none of these files.

## Look at the changes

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

`+` is a record that `push` would add, and `~` is one that it would update. If the project changed since the pull, the last line says that `push` will refuse.

## Push the changes

```text
> pycmore push plant
Wrote to plant.cmpv: 1 tag added, 1 message updated, 1 event updated.
Enabled events that were disabled in C-more: 1.
Backup of EA_.mdb: plant\.pycmore\backups\plant-EA_-20261217-093000.mdb
C-more's Tag Name Database opened and closed with OK.
Save the project in C-more to keep the changes.
```

`push` checks your changes first. If one of them is not valid, it lists every problem and writes nothing. It makes a backup of the project's database before it writes.

You see C-more's Tag Name Database open and close. pycmore does that so that C-more 9.03 and EA9 ask you to save the project. In C-more Micro, Project Option opens and closes too. The OK in Project Option makes C-more Micro ask. Do not use C-more until the command ends. Auto Save of [EA9](../limits.md#ea9-may-save-a-push-by-itself) and of [C-more Micro](../limits.md#c-more-micro-may-save-a-push-by-itself) may then save the push without you. You can go on editing and push again without a pull.

`push` adds and updates. Removing a line from a file deletes nothing in the project. To delete a record or rename a tag, do it in C-more, then run `pull` again.

If you imported a Language Edit file that changes an object's OffText, read [Language Edit can crash C-more](../limits.md#language-edit-can-crash-c-more) before you push.

## Take a push back

```bash
pycmore undo plant
```

`undo` takes the last push back out of the open project, before or after you saved it. Your files keep the edits, so you can correct them and push again. Your work on screens stays. Save the project in C-more afterwards.

`undo` refuses if somebody changed a tag, a message or an event in C-more since the push, or if an object uses a tag that the push added. [When `undo` refuses](../limits.md#when-undo-refuses) says what to do then.

## If the project changed since the pull

`push` refuses if someone changed a tag, a message or an event in C-more after the pull. To go on:

1. Run `pycmore pull plant --force`. It first backs up the edits that only your files hold.
2. Make your edits again and push.

## Get your edits back

`pull` replaces the three files. If that would lose an edit, it copies them to `.pycmore/edits` first and prints the folder. To put the newest copy back:

```bash
pycmore restore plant
pycmore diff plant
```

Look at `diff` before you push. The files hold old values, and a push would undo what somebody changed in C-more since then. `pycmore restore plant list` shows the older copies. [Backups of your edits](command-details.md#backups-of-your-edits) has the details.

## Check screens before an import

**This is early work.** [Screens from Python](screens.md) shows how to write an `.eap9` file, or an `.mgp` file for C-more Micro. The Python module for it, `pycmore.screens`, can still change.

When you import screens, C-more imports their tags too. If your project has a tag with the same name and another address, C-more adds a second tag without a message, and the imported screens use the second one. `add-screens` finds such tags before you import.

Pull first. When you write the `.eap9` file in Python, pass the workspace: `write_ea9("station.eap9", hmi, workspace="plant")`. The file then has the PLCs of your project, so the import adds no second PLC and can find your tags. Then run `add-screens`:

```text
> pycmore add-screens station.eap9 plant
tags: 1 to add, 0 in tags.csv and not pushed, 1 unchanged
  + tag Pump1_Cmd
      data_type: Discrete
      address: C150
      device_name: DEV001
      protocol_id: 113
screens: 2 to import
  #1 Main
  #2 Pumps
Wrote plant\tags.csv.
Next:
  1. Run pycmore push plant. Until then, do not import.
  2. Save the project in C-more.
  3. Run pycmore convert-screens station.eap9. It writes station.cmpv.
  4. In C-more, choose File > Import > Project Data and open that .cmpv file.
  5. Tick Screen Data and Tag Name Database, and nothing else. Select all screens and press OK.
```

It adds the tags that the project lacks to `tags.csv`. It changes nothing in C-more. When you run it again after the push, it says that you can import.

For a project in the EA9 editor or in C-more Micro, the command is the same. The steps at the end are those of your program. Both import the file as it is, so you do not need `convert-screens`. For C-more Micro, write the file with `write_micro("station.mgp", hmi, workspace="plant")`. If you pass `messages` to `write_micro`, `add-screens` compares them too, and adds the missing ones to `messages.json`.

If a tag would go wrong, `add-screens` writes nothing and lists every problem:

```text
1 tag of station.eap9 would go wrong in an import, so pycmore wrote nothing.
  Valve Open: another address.
      station.eap9: C4 on DEV001, Discrete
      the project: C3 on DEV001, Discrete (0 uses)
      C-more would add the tag Valve Open(1) and use that one.
```

Below the list, it says what you can do. [What `add-screens` checks](command-details.md#what-add-screens-checks) has every rule.

## Convert screens

**This is early work**, as `add-screens` is. Converted screens have run on one panel, a CM5-T4W.

`convert-screens` makes a `.cmpv` file from an `.eap9` file that pycmore wrote. You can import the `.cmpv` file into your project:

```text
> pycmore convert-screens station.eap9
Converted station.eap9 with C-more 9.3.0.111.
screens: 1, 2
Wrote station.cmpv.
To import the screens into your project:
  1. Open your project in C-more 9.03.
  2. Choose File > Import > Project Data.
  3. Import station.cmpv with Tag Name Database ticked. Without the tick, C-more makes internal tags without an address instead.
If your project has a tag with the same name but another address, C-more adds a second tag, such as Pump1_Cmd(1). The imported screens use the second one. pycmore add-screens finds such tags before the import.
If the number of a screen is taken, C-more gives the screen another free number. It also changes the buttons that go to that screen.
The screens and tags that your project has already stay as they are.
```

The command starts a C-more of its own on a desktop that you cannot see, and ends it afterwards. You can keep working in the C-more that you have open. When C-more 9.03 starts, it can connect to the panel whose address it saved last. That holds for this hidden C-more too. pycmore transfers nothing to a panel. If `station.cmpv` exists already, add `--force` to replace it. pycmore finds C-more 9.03 where it is installed, and you can [name the folder](screens-import.md#where-c-more-is-installed). [What `convert-screens` does](command-details.md#what-convert-screens-does) has the details.

## Check translations

**This is early work**, as `add-screens` is.

`check-languages` compares a file of C-more's Language Edit with an `.eap9` file that pycmore wrote. Run it after somebody has translated the texts, and before you import them. [Translations](screens-import.md#translations) has all the steps.

```bash
pycmore check-languages station.eap9 texts.xls
```

It lists every problem:

```text
texts.xls has 2 problems. Correct them before you import the file into C-more.
  Screen 1 "Pumps", PB_Start, language 2: 'Beschleunigungen' for 'Start' does not fit. The object is 120 x 60 pixels. C-more breaks the word 'Beschleunigungen', which needs 179 pixels of width and has 120. Make it at least 179 pixels wide, or use a shorter word or a smaller font.
  Screen 1 "Pumps", ST_Ready, language 2: the text is empty. Write the translation of 'Ready'.
  Language 2: 1 text is the same as in language 1: 'OK'. Check whether the translation is missing.
```

The last line is not a problem if the text is right in both languages. The command changes neither file, and it needs no C-more. [What `check-languages` checks](command-details.md#what-check-languages-checks) has every check.
