"""Write the guide for AI agents, `AGENTS.pycmore.md`, into a folder that pycmore writes to.

`pull` and `write-script` write the guide. It has no text of the project, so nothing that somebody
typed in C-more can reach an agent as an instruction. The text depends only on the program of the
workspace, or on there being no workspace.

`AGENTS.md` and `CLAUDE.md` belong to the user. `pull` writes a short one if there is none. In one that
exists, pycmore replaces only a line that has nothing but `MARKER`, or a line that an older pycmore wrote.
A line to which the user added text stays as it is. pyrung has a marker of its own, and one file can have
both.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .live._editors import CM5, EA9, MICRO, Editor

GUIDE_FILE = "AGENTS.pycmore.md"
AGENTS_FILE = "AGENTS.md"
CLAUDE_FILE = "CLAUDE.md"
MARKER = "<!-- pycmore:guidance -->"
DOCS = "https://pyrung.com/pycmore"

# In AGENTS.md the marker starts the text. In CLAUDE.md it ends the text, because Claude Code strips a
# comment that starts a line, and the import after it could go too.
AGENTS_LINE = (
    f"{MARKER} Read [{GUIDE_FILE}]({GUIDE_FILE}) before you work in this folder. pycmore writes that "
    "file again at each pull. Keep your own notes in this file. Where your notes differ from that "
    "guide, your notes win."
)
CLAUDE_LINE = f"@{GUIDE_FILE} {MARKER}"
_LINES = {AGENTS_FILE: AGENTS_LINE, CLAUDE_FILE: CLAUDE_LINE}
# The lines that older versions wrote. If you change one of the two lines above, add its old text here.
# Otherwise pycmore takes the old line for text of the user and never replaces it.
_OLD_LINES: dict[str, tuple[str, ...]] = {AGENTS_FILE: (), CLAUDE_FILE: ()}
SEEDS = {
    AGENTS_FILE: f"""\
# Notes for AI agents

{AGENTS_LINE}

## Notes for this project

<!-- What an agent cannot see in the files, such as how you want changes proposed. -->
""",
    CLAUDE_FILE: f"@{AGENTS_FILE}\n{CLAUDE_LINE}\n",
}

_HEAD = """\
# Work on {what} with pycmore

> pycmore writes this file again at each `pull` and `write-script`. Keep your own notes in `AGENTS.md`.
"""

_FOLDER = """\
## This folder

This folder has a copy of the {kinds} of a project that the user had open in
{full_name} at the last pull. {effect}

| File | What it has |
|---|---|
| `tags.csv` | The tags, in the format of C-more's tag export. The encoding is Windows-1252. |
| `messages.json` | The messages, in UTF-8. |
| `events.json` | {events} |
| `.pycmore/` | pycmore's own records and backups. Do not change them. |

Edit the first {editable} files. Keep the encoding of each file, and add no byte-order mark. If you remove or
rename a record in a file, the old one stays in the project. So ask the user to delete or rename it in
{product}, and then pull again.

{records}{limits}"""
_EVENTS = (
    "The alarms, in UTF-8. The trigger of each one is one tag, and its only action is an alarm."
)
_NO_EVENTS = (
    "This file has no events. If you add one, `push` refuses. C-more Micro does not show its alarms to "
    "pycmore. A new project file gets its alarms from `write_micro`, as in the example below."
)
_TAG = """\
To add a tag, copy the row of a similar tag, or put a row such as this into `tags.csv`. Use the device and the
protocol of the project's other tags: `{protocol},"DEV001","{name}","Discrete",1,0,"C1",0,0`.

"""
_MESSAGE = """\
To add a message, put a record with a free number into `messages`: `{"number": 77, "texts": ["Tank is full"]}`.
"""
_EVENT = """\
To add an alarm, put a record with a free number into `events`:

```json
{"number": 20, "name": "Tank high", "actions": [{"type": "alarm", "texts": ["Tank level high"]}],
 "trigger": {"type": "tag", "tag_name": "Tank Level", "data_type": "S16",
             "state": "Outside", "limit_min": 100, "limit_max": 900}}
```

The `data_type` has to match the tag: `D` for Discrete, or `S16`, `S32`, `U16`, `U32`, `B16`, `B32` or `F32`
for a number. The `state` is `ON` or `OFF` for a Discrete tag. For a number it is `Outside` the limits, or
`Range`, which means inside them. `texts` has one text for each language, language 1 first.
"""

_LIMITS = """
{product} has tighter limits than C-more 9.03. For example, the name of a new tag has to be in capitals.
`pycmore push . --dry-run` names each value that is past a limit.

If `write-script` of pycmore wrote a Python script here, read the comment at the top of the script first.
Before an import of its screens, read [the steps for an old project]({docs}/guides/screens/#start-from-an-old-project).
"""

_COMMANDS = """\
## Commands

Run the commands in this folder. The `.` is this folder. `pycmore pull --help` lists the options of `pull`.
With `--json`, a command prints one JSON object. [The guide to the commands]({docs}/guides/command/) has the details.
{changing}

| Command | What it does |
|---|---|
| `pycmore status` | Shows which project is open, and whether {product} is busy. |
| `pycmore pull .` | Copies the project into this folder again. It refuses if you have edits that are not in the project, or if another project is open. With `--force`, it backs up the edits and replaces the files. Ask the user before you use `--force`. |
| `pycmore diff .` | Shows how your files differ from the project. |
| `pycmore restore .` | Puts back the files from the newest backup of your edits. That backup can be from any `pull`, or from an earlier `restore`. Run `pycmore diff .` afterwards. The files have old values, and {old_values} |
"""
_CHECKING = """\
| `pycmore push . --dry-run` | Checks your edits as a push does, and writes nothing. |
| `pycmore add-nicknames nicknames.csv .` | Adds the tags of a CLICK nickname CSV to `tags.csv`. |
"""
_PICTURE = """\
| `pycmore screenshot screen.png` | Saves a picture of the screen that C-more shows. |
| `pycmore screenshot --all pictures` | Saves every screen. It switches the screens in the C-more of the user, so run it only if they asked for these pictures. |
"""
_WRITING = """\
| `pycmore push .` | Adds and updates the records that you edited. |
| `pycmore undo .` | Takes the last push back out of the project. Your files keep the edits. |

**Run `push` only if the user asked for the change to go into {product}.** If they asked only for an edit,
stop after `pycmore diff .` and show them the result. Run `undo` only if they want the push taken back.
"""
_ASKS = f"""\
Neither command saves the project. Tell the user to look at the change in C-more and to save there.

- If the user has imported a Language Edit file, read [Language Edit can crash C-more]({DOCS}/limits/#language-edit-can-crash-c-more)
  before `push` or `undo`. After some of these imports, C-more can crash, and the user loses unsaved work.
- `push` also enables an alarm that you change, if it is disabled in C-more. `diff` shows a note. Tell the user.
"""
_AUTO_SAVE = """
Neither command saves the project. Tell the user to look at the change in {product} and to save there.
**If Auto Save is on in Project Option, {product} saves the change by itself, without asking.** Tell the
user what the output of the command says about that. If it says "Do not save in C-more yet", tell them that first.
"""
_READ_ONLY = """
pycmore cannot write into a project that is open in {full_name}. Show the user the output of
`pycmore diff .`, and ask them to make the changes in {product}.
"""

_CODES = """
If a command fails, its output says why. The project did not change if the exit code is 1 (pycmore refused the
input), 3 (it cannot use an open project, for example because {product} is busy) or 5 (it could not read or
write the database of the project).
"""
_PARTIAL = """\
**After exit code 4, the project may have changed.** Do not push again, and show the user the output.
"""

_SCREEN = """\
## Write a screen

You write screens as Python code. {python} This example runs in this folder on Windows:

```python
{example}```

- Pass only the tags that your screens need, by name in `names`. One tag that pycmore cannot write stops
  `{writer}`, also if no screen uses it. pycmore writes internal tags and most tags of a CLICK, but not `SC5`,
  for example. If a screen needs a tag that pycmore cannot write, tell the user.
- Never change the device or the protocol of a tag in `tags.csv` because of an error. {moves}
- Use the panel of the project, such as {panels}. If you do not know it, ask the user.
- **`{writer}` replaces a file without asking.** Never give it the name of a file of the user.

`save_preview` saves one SVG file for each screen in the folder `preview`. Open it in a browser and look
at it. A red dashed outline marks a text that does not fit. Python also prints a `LayoutWarning` for it,
which says what helps. Correct each one, then show the user the picture.

"""

_PYTHON = """\
Run `python -c "import pycmore.screens"` first. If it
fails, use one of these files in place of `python`:

- After `uv tool install`: `pycmore\\Scripts\\python.exe` in the folder that `uv tool dir` prints.
- In a project with its own environment: often `.venv\\Scripts\\python.exe` in the folder of that project.

If neither has pycmore, ask the user before you install anything."""
_HELP = f"""\
`python -m pydoc pycmore.screens.button` prints the help of `button`. Do the same for the other functions.
[Screens from Python]({DOCS}/guides/screens/) shows what each one is for, and [the examples]({DOCS}/guides/examples/) are whole screens.
"""

_EA9_EXAMPLE = """\
from pycmore import Tag, read_tags_csv
from pycmore.screens import PANEL_7IN, button, lamp, numeric_display
from pycmore.screens import panel, row, screen, write_ea9

names = []  # The tags of tags.csv that your screens need, such as ["Pump Run"].
project = read_tags_csv("tags.csv")  # A dict of the tags by their names.
tags = [project[name] for name in names]
# These two are only for the example. They are in the memory of the panel.
tags += [Tag("Example_Jog", "Discrete"), Tag("Example_Speed", "Signed_int_16")]

with panel(PANEL_7IN, tags=tags) as hmi:
    with screen(1, "Example"):
        with row():
            button("Jog", tag="Example_Jog")
            lamp("Jogging", tag="Example_Jog")
            numeric_display("Speed, rpm", tag="Example_Speed")

hmi.save_preview("preview")
write_ea9("example.eap9", hmi, workspace=".")
"""
_MICRO_EXAMPLE = """\
from pycmore import Tag, read_tags_csv
from pycmore.screens import PANEL_EA3_4IN, MicroAlarm, button, numeric_display
from pycmore.screens import panel, row, screen, when, write_micro

names = []  # The tags of tags.csv that your screens need, such as ["PUMP RUN"].
project = read_tags_csv("tags.csv")  # A dict of the tags by their names.
tags = [project[name] for name in names]
# These two are only for the example. They are in the memory of the panel.
tags += [Tag("EXAMPLE_JOG", "Discrete"), Tag("EXAMPLE_SPEED", "Signed_int_16")]

with panel(PANEL_EA3_4IN, tags=tags) as hmi:
    with screen(101, "Example"):
        with row():
            button("Jog", tag="EXAMPLE_JOG")
            numeric_display("Speed, rpm", tag="EXAMPLE_SPEED")

alarms = [MicroAlarm("Jogging", when("EXAMPLE_JOG", "==", 1), backlight="yellow")]
hmi.save_preview("preview")
write_micro("example.mgp", hmi, click="ethernet", alarms=alarms)
"""

_IMPORT = """\
### Get the screens into the project

pycmore does not import screens. The user does that in C-more. Go on only if they want the screens there:

1. Run `pycmore add-screens example.eap9 .`. It compares the tags of the file with the project, and adds
   the missing ones to `tags.csv`.
2. If `tags.csv` has tags that are not in the project yet, push them first. Ask the user before you run
   `pycmore push .`. Then they save the project.
3. Run `pycmore convert-screens example.eap9`. It writes `example.cmpv`. It starts a second C-more that
   the user does not see. That C-more can connect to the panel whose address C-more saved last, so ask
   the user first.
4. The user chooses File > Import > Project Data and opens `example.cmpv`. They tick Screen Data and Tag
   Name Database, and nothing else. They select all screens and press OK. A second import adds the screens
   again, so they delete the old ones first.
"""
_MICRO_IMPORT = """\
### Get the screens into the project

pycmore does not import screens. The user does that in C-more Micro. Go on only if they want the screens there:

1. Run `pycmore diff .`. If `tags.csv` has tags or addresses that are not in the project yet, push them
   first. Ask the user before you run `pycmore push .`.
2. The user saves the project, chooses File > Import > Project Data and opens the `.mgp` file of your script.
3. They tick Screen Data and Tag Name Database, select all screens and press OK.

- If the project has a tag with the same name and another address, C-more 9.03 adds a second tag, such as
  `SPEED(1)`, and the new screens use that one. Nobody has tested this case in C-more Micro.
- For a CLICK on the serial port, pass `click="serial"`. Its tags have the `ProtocolID` 107 in `tags.csv`.
- An import leaves the alarms behind. The user types them under Setup > Alarm Control Setup.
- Give each new screen a number that the project does not use. Before a second import, the user deletes
  the screens of the first one.
- If your script passes `messages=`, read [the page about C-more Micro]({docs}/guides/screens/#c-more-micro)
  before the import. The panel can show wrong texts if the project has a message with the same number.
"""
_EA9_IMPORT = """\
### Get the screens into the project

pycmore does not import screens. The user does that in the EA9 editor, which opens the `.eap9` file as it is.
Go on only if they want the screens there:

1. Give each new screen a number that the project does not use. If a number is taken, the editor gives the
   screen another one without a message. The buttons to it then open the old screen with that number. Before
   a second import, the user deletes the screens of the first one.
2. Run `pycmore pull .` again, so that `tags.csv` has the addresses of the project, and then run your script
   again. Compare each tag that the script makes by hand with `tags.csv`. If a tag has another address in the
   project, the editor adds a second one, such as `Speed(1)`, and the new screens use that one.
3. The user saves the project, chooses File > Import > Project Data and opens `example.eap9`.
4. They tick Screen Data and Tag Name Database. Without the second one, the new tags have no address in the PLC,
   and the editor does not say so. They select all screens and press OK.
5. They look in the Tag Name Database for new names that end in a number in brackets, such as
   `Speed(1)`. If there is one, they close the project without saving, and you correct the address.
6. They look at each new screen and save the project. The preview shows how C-more 9.03 draws a screen. The
   EA9 editor draws some texts up to 5% wider.

This was tested in the EA9 editor 6.80, and not on a panel. Tell the user that.
[The guide]({docs}/guides/screens/#import-into-an-ea9-project) has more.
"""

_NEVER = """\
## What pycmore never does

pycmore never saves the project, never changes a screen of it, and never transfers it to a panel. It never
deletes a record of the project{except_undo}.
"""

_SCRIPT = f"""\
## This folder

`write-script` of pycmore wrote a Python script here from an old project: an `.eap9` file of the EA9 editor or an
`.mgp` file of C-more Micro. The script makes the screens of that project. The last line has the name of
the file that it writes. The folder has no copy of an open project. If the user wants you to work on
the tags or messages of the project that they have open, run `pycmore pull plant`. It writes the folder
`plant`, which gets a guide of its own.

## Work on the script

{_PYTHON}

1. Read the comment at the top of the script. It says what differs from the old project, and lists each
   password, interlock and press delay that the new screens do not have. Tell the user about these.
2. Run the script with Python, in the folder where the user ran `write-script`. It saves one SVG file for
   each screen in `preview`, and writes `<old name> new.eap9` or `<old name> new.mgp` next to the old
   project. The old project stays as it is.
3. Open the previews in a browser and look at them. A red dashed outline marks a text that does not fit.
   Python also prints a `LayoutWarning` for it, which says what helps.
4. Search the script for `Missing:` and `Different in the old project:`. These comments name what pycmore
   could not write.
5. If the old project had pictures, `write-script` saved them beside the script, with names such as
   `line3_picture_1.png`. The script reads these files, so do not delete or rename them.
6. Change the script and run it again. Show the user the previews.

**Each run replaces that new file without asking.** If the user has changed it, for example its IP address or a
password, a run deletes their work. Give the file another name in the `write_ea9` or `write_micro` call at the
end of the script.

`pycmore write-script old.eap9 new.py --exact` writes a script that keeps the old places, colors and fonts.
Give it a new name. `--force` replaces a script, and your changes with it.

{_HELP}
### Get the screens into the project

pycmore does not import screens. The user does that. For an `.eap9` file, follow
[Import into an EA9 project]({DOCS}/guides/screens/#import-into-an-ea9-project), or
[Into your project]({DOCS}/guides/screens/#into-your-project) if the user has a CM5 now. For an `.mgp` file, the user
does this in C-more Micro:

1. They make a copy of the old project and open the copy.
2. They choose File > Import > Project Data and open `<old name> new.mgp`. They tick Screen Data and Tag Name
   Database, select all screens and press OK.
3. They set the passwords again. Until then, anyone at the panel can use the new screens. A password does not
   replace an interlock or a press delay.

- The old `.mgp` project still has its alarms, so nobody has to type them again. An import leaves the alarms of
  the script behind. If you changed one, the user changes it under Setup > Alarm Control Setup too.
- Before a second import, the user deletes the screens of the first one.
- If the script has `messages`, read
  [Messages of an old Micro project]({DOCS}/guides/screens/#messages-of-an-old-micro-project) before the import.
  Otherwise the panel can show wrong texts.
- The script of an `.eap9` file does not make the events. Its top says how many the old project has.
- [Start from an old project]({DOCS}/guides/screens/#start-from-an-old-project) has all the steps, also those for the
  old screens.
"""

_PROJECTS = {
    CM5.key: "a C-more project",
    EA9.key: "an EA9 project",
    MICRO.key: "a C-more Micro project",
}


def guide(editor: Editor | None) -> str:
    """Return the text of `AGENTS.pycmore.md` for a workspace of *editor*.

    None stands for a folder that has a script of `write-script` and no workspace.
    """
    if editor is None:
        head = _HEAD.format(what="the screens of an old project")
        return "\n".join((head, _SCRIPT, _NEVER.format(except_undo="")))
    pushes = "push" in editor.commands
    names = {"product": editor.product, "full_name": editor.full_name}
    has_events = "events" not in editor.missing_kinds
    folder = _FOLDER.format(
        **names,
        kinds="tags, messages and alarms" if has_events else "tags and messages",
        effect="A change in these files does not reach the project until you push."
        if pushes
        else "A change in these files does not reach the project.",
        events=_EVENTS if has_events else _NO_EVENTS,
        editable="three" if has_events else "two",
        records=_TAG.format(protocol=113, name="PUMP RUN" if editor == MICRO else "Pump Run")
        + _MESSAGE
        + (_EVENT if has_events else ""),
        limits=_LIMITS.format(**names, docs=DOCS) if editor.limits else "",
    )
    commands = _COMMANDS.format(
        **names,
        docs=DOCS,
        changing="Only `push` and `undo` change the project that the user has open."
        if pushes
        else "None of these commands changes the project.",
        old_values="a push would undo what somebody changed in the project since then."
        if pushes
        else "somebody can have changed the project since then.",
    )
    if pushes:
        commands += _CHECKING
    if "screenshot" in editor.commands:
        commands += _PICTURE
    commands += (_WRITING if pushes else _READ_ONLY).format(**names)
    if pushes:
        commands += _AUTO_SAVE.format(**names) if editor.save_dialog else _ASKS
    commands += _CODES.format(**names) + (_PARTIAL if pushes else "")
    micro = editor == MICRO
    example, panels = _EA9_EXAMPLE, "`PANEL_4IN` or `PANEL_10IN`"
    if micro:
        example, panels = _MICRO_EXAMPLE, "`PANEL_EA3_4IN` or `PANEL_EA3_6IN`"
    elif editor == EA9:
        # A project has a screen 1 already, and the editor does not change the buttons to a new number.
        example = example.replace("PANEL_7IN", "PANEL_EA9_7IN").replace("screen(1,", "screen(101,")
        panels = "`PANEL_EA9_6IN` or `PANEL_EA9_10IN`"
    screens = _SCREEN.format(
        python=_PYTHON,
        example=example,
        writer="write_micro" if micro else "write_ea9",
        panels=panels,
        moves="A push would move it to another PLC."
        if pushes
        else "It would be on another PLC then.",
    )
    imports = {CM5.key: _IMPORT, EA9.key: _EA9_IMPORT, MICRO.key: _MICRO_IMPORT}[editor.key]
    imports = imports.format(docs=DOCS)
    never = _NEVER.format(
        except_undo=". Only `undo` does, and only those that the last push added" if pushes else ""
    )
    head = _HEAD.format(what=_PROJECTS[editor.key])
    return "\n".join((head, folder, commands, screens + _HELP, imports, never))


@dataclass
class Written:
    """What `write_guide` did.

    `files` lists the files that it wrote or changed. `unlinked` lists the files of the user that
    do not name the guide. `not_utf8` lists the files of the user that are not UTF-8 text, so pycmore
    cannot tell whether they name it. `error` says which file it could not read or write, and why.
    """

    files: list[str] = field(default_factory=list)
    unlinked: list[str] = field(default_factory=list)
    not_utf8: list[str] = field(default_factory=list)
    error: str | None = None


def with_line(name: str, text: str) -> str:
    """Return *text*, the content of the user's file *name*, with the line of pycmore up to date.

    Replace only a line that is `MARKER` alone, or the whole text that an older pycmore wrote. Spaces
    around it do not count. Every other line stays, also one that has `MARKER` and text of the user.
    Without a line to replace, return *text* as it is. Only the first line of pycmore counts.
    """
    if MARKER not in text:
        return text
    lines = re.split(r"(\r\n|\r|\n)", text)  # The line ends are in the list too.
    for index, line in enumerate(lines):
        found = line.strip(" \t\ufeff")
        if found == _LINES[name]:
            break
        if found == MARKER or found in _OLD_LINES[name]:
            lines[index] = line.replace(found, _LINES[name])
            break
    return "".join(lines)


def write_guide(folder: Path, editor: Editor | None, *, seeds: bool) -> Written:
    """Write `AGENTS.pycmore.md` into *folder*, and bring the user's `AGENTS.md` and `CLAUDE.md` up to
    date.

    With *seeds*, write each of these two that does not exist. This function never raises `OSError`,
    because the command that calls it has done its work already.
    """
    done = Written()
    path = folder / GUIDE_FILE
    try:
        text = guide(editor).encode("utf-8")
        # Git can change the line ends. That is no reason to write the file again.
        if not path.is_file() or path.read_bytes().replace(b"\r\n", b"\n") != text:
            path.write_bytes(text)
            done.files.append(GUIDE_FILE)
        for name in (AGENTS_FILE, CLAUDE_FILE):
            path = folder / name
            agents = folder / AGENTS_FILE
            if name == CLAUDE_FILE and path.exists() and agents.exists() and path.samefile(agents):
                continue  # One file with two names. It has the line for AGENTS.md.
            if path.exists():
                _update(path, done)
            elif seeds:
                # Mode x never replaces a file, also not one that somebody saved just now.
                with path.open("x", encoding="utf-8", newline="\n") as file:
                    file.write(SEEDS[name])
                done.files.append(name)
    except OSError as err:
        done.error = f"{path}: {err.strerror or err}"
    return done


def _update(path: Path, done: Written) -> None:
    """Change the line of pycmore in *path*, a file of the user. Every other byte stays."""
    content = path.read_bytes()
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        done.not_utf8.append(path.name)
        return
    updated = with_line(path.name, text)
    if updated != text:
        path.write_bytes(updated.encode("utf-8"))
        done.files.append(path.name)
    # A CLAUDE.md that imports AGENTS.md leads to whatever that file names.
    imported = path.name == CLAUDE_FILE and f"@{AGENTS_FILE}" in text
    if GUIDE_FILE not in updated and not imported:
        done.unlinked.append(path.name)
