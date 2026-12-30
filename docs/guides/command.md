# The pycmore command

`pycmore` reads and changes the project that you have open in C-more 9.03. You work in a folder of text files, the workspace:

1. `pull` writes the project's tags, messages and alarms into the folder.
2. You edit the files.
3. `diff` shows what would change.
4. `push` writes the changes into the open project.
5. You check them in C-more and save the project there.

The [quickstart](../getting-started/quickstart.md) does this once from start to end. Most commands also work in [the EA9 editor and in C-more Micro](#ea9-and-c-more-micro). If you installed pycmore with `uv add`, write `uv run pycmore` for `pycmore`.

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

- Inside a workspace, you can leave out `DIR`: after `cd plant`, run `pycmore push`. Only `restore` and `add-nicknames` need it, as in `pycmore restore .`.
- `--dry-run` shows what `push`, `undo`, `add-nicknames` or `add-screens` would do, and writes nothing.
- A workspace belongs to one project. After Save Project As with a new name, run `pycmore pull --force` once.
- If two C-more windows are open, pycmore can ask you to pick one with `--pid`.

[Command details](command-details.md) has every option, rule and exit code.

## EA9 and C-more Micro

The commands and the workspace files are the same in all three programs:

| Command | C-more 9.03 (`.cmpv`) | EA9 editor 6.80 (`.eap9`) | C-more Micro 4.51 (`.mgp`) |
|---|---|---|---|
| `status`, `list`, `get`, `pull`, `diff` | yes | yes | yes |
| `push`, `undo` | yes | yes | tags and messages |
| `add-screens` | yes | yes | yes, with an `.mgp` file |
| `screenshot` | yes | no | no |

- **EA9 and C-more Micro can save a push by themselves**, without asking. Work on a copy of the project, or [turn Auto Save off](recovery.md#c-more-can-save-by-itself) first.
- **Alarms of a C-more Micro** are not in the workspace. Change them in Setup > Alarm Control Setup.
- **Colors:** both have a palette of 128 colors. `push` refuses another one and names the closest.
- **C-more Micro has tighter limits.** For example, tag names are in capitals, and message numbers end at 255. [The rules for C-more Micro](command-details.md#the-rules-for-c-more-micro) lists them.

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

Edit the first three files, and leave `.pycmore` alone. pycmore keeps its records and its backups there. The other files are for [an AI agent](#work-with-an-ai-agent). Use one folder for each project.

`tags.csv` has the format of C-more's own tag export. [Tags](../formats/tags.md#columns) describes the columns. If you open it in a spreadsheet, watch two things:

- Save it in Windows-1252, as it was.
- **If you have a Modbus device**, import the file with the column `Address` as text. Otherwise the spreadsheet turns `00012` into `12`, which is another address.

`messages.json` and `events.json` hold one JSON object for each record:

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

- The keys are the fields of [`Message`](../reference/api/messages.md), and of [`Event`, `TagTrigger` and `AlarmAction`](../reference/api/events.md). A key that you leave out takes pycmore's default.
- `texts` holds one text for each of C-more's nine languages, language 1 first.
- The `state` of a trigger is `"ON"` or `"OFF"` for a Discrete tag. For a number it is `"Outside"` or `"Range"`, which means inside the range.
- The `data_type` of a trigger must match the tag. [This table](command-details.md#the-data-type-of-a-trigger) lists them.

pycmore works on events whose trigger is one tag and whose only action is an Alarm. `pull` lists each record that it [leaves out](command-details.md#what-pull-leaves-out), and why. Change those in C-more.

## Work with an AI agent

`pull` writes `AGENTS.pycmore.md`, a guide for an AI agent that opens the folder. It says which files to edit, what each command does, and that an agent pushes only if you asked for it. The [cheat sheet](cheatsheet.md) beside it is for writing screens. `write-script` writes both next to the script.

- **Put your own notes in `AGENTS.md`.** pycmore writes the guide again at each pull.
- If you have an `AGENTS.md` or a `CLAUDE.md` already, pycmore adds no link to the guide. To get one, add a line with only `<!-- pycmore:guidance -->`, and pull again.
- With `--no-agents`, `pull` and `write-script` write none of these files.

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

`push` checks your changes first. If one of them is not valid, it lists every problem and writes nothing.

- **Do not use C-more until the command ends.** Its Tag Name Database opens and closes by itself, and in C-more Micro also Project Option. C-more then asks you to save when you close the project.
- **`push` never deletes.** To delete a record or rename a tag, do it in C-more, then run `pull` again.
- **`push` enables each event that it adds or updates.** `diff` shows a note if an event is disabled in C-more.
- **After an import of Language Edit**, C-more [can crash](translations.md#language-edit-can-crash-c-more) during a push. Read that first if the file changed `Language1`.

You can go on editing and push again without a pull.

## Take a push back

```bash
# Take the last push back out of the open project. Then save the project in C-more.
pycmore undo plant
```

`undo` works before and after a save. Your files keep the edits, so you can correct them and push again. Your work on screens stays.

`undo` refuses if somebody changed a record in C-more since the push, or if an object uses a tag that the push added. [When `undo` refuses](recovery.md#when-undo-refuses) says what to do then.

## If the project changed since the pull

`push` refuses if someone changed a tag, a message or an event in C-more after the pull. To go on:

```bash
# Back up the edits that only your files hold, and get the project again.
pycmore pull plant --force
```

Then make your edits again and push.

## Get your edits back

If a `pull` would lose an edit, it copies the three files to `.pycmore/edits` first and prints the folder.

```bash
# Put the newest copy back. "pycmore restore plant list" shows the older ones.
pycmore restore plant

# Look at the changes before you push. The files hold old values.
pycmore diff plant
```

**A push would undo what somebody changed in C-more since then.** [Backups of your edits](command-details.md#backups-of-your-edits) has the details.

## Check screens before an import

An import of screens brings their tags too. If your project has a tag with the same name and another address, C-more adds a second tag without a message, and the screens use that one. `add-screens` finds such tags before you import, and adds the missing ones to `tags.csv`:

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

It changes nothing in C-more. When you run it again after the push, it says that you can import. [Into your project](screens-import.md) has all the steps, also for the EA9 editor and C-more Micro.

If a tag would go wrong, `add-screens` writes nothing, lists every problem and says what you can do:

```text
1 tag of station.eap9 would go wrong in an import, so pycmore wrote nothing.
  Valve Open: another address.
      station.eap9: C4 on DEV001, Discrete
      the project: C3 on DEV001, Discrete (0 uses)
      C-more would add the tag Valve Open(1) and use that one.
```

[What `add-screens` checks](command-details.md#what-add-screens-checks) has every rule.

## Convert screens

`convert-screens` makes a `.cmpv` file for C-more 9.03 from an `.eap9` file that pycmore wrote:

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

- The command starts a C-more of its own that you cannot see, and ends it afterwards. You can keep working in yours.
- **When C-more 9.03 starts, it can connect to the panel whose address it saved last.** That holds for this hidden C-more too. pycmore transfers nothing to a panel.
- If `station.cmpv` exists already, add `--force` to replace it.

[What `convert-screens` does](command-details.md#what-convert-screens-does) has the details, and says what to do if pycmore does not find C-more.

## Check translations

`check-languages` compares a file of C-more's Language Edit with an `.eap9` file that pycmore wrote. Run it before you import the texts. [Translations](translations.md) has all the steps.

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
