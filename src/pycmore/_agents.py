"""Write the guide for AI agents, `AGENTS.pycmore.md`, into a folder that pycmore writes to, and the
cheat sheet for screens, `cmore-cheatsheet.md`, next to it.

`pull` and `write-script` write both. They have no text of the project, so nothing that somebody
typed in C-more can reach an agent as an instruction. The text of the guide depends only on the program
of the workspace, or on there being no workspace. The sheet is the same in every folder. It is a file of
this package, and the documentation site shows the same file.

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
CHEATSHEET_FILE = "cmore-cheatsheet.md"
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

_NOTE = "> pycmore writes this file again at each `pull` and `write-script`."
# A cheat sheet with one of these is a file of pycmore, so pycmore replaces it. The first one ends the note in
# each sheet. The second one is the note of a sheet without that marker. Never change them.
SHEET_MARKER = "<!-- pycmore:cheatsheet -->"
_SHEET_MARKERS = (
    SHEET_MARKER,
    "> pycmore writes this file again at each `pull` and `write-script`.",
)
_SHEET = f"[{CHEATSHEET_FILE}]({CHEATSHEET_FILE})"
_HEAD = f"""\
# Work on {{what}} with pycmore

{_NOTE} Keep your own notes in `AGENTS.md`.

**Read {_SHEET} before you write or change a screen.** It has every object, the
sizes of the panels and what goes wrong most often.
"""

_FOLDER = """\
## This folder

This folder has a copy of the {kinds} of a project that the user had open in
{full_name} at the last pull. A change in these files does not reach the project until you push.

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
    "This file has no events. If you add one, `push` refuses. "
    "`pycmore pull . --alarms FILE.mgp` writes the alarms to `alarms.json`, [as below](#alarms)."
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

_ALARMS = """
## Alarms

pycmore reads and writes the alarms of C-more Micro only in the saved `.mgp` file. **Ask the user to save the
project before the pull, and to close C-more Micro before the push.** `push` refuses while it is open. `pull` and `diff`
then say when the file was last saved. Alarms changed in C-more Micro after that are not in it.

- `pycmore pull . --alarms FILE.mgp` writes `alarms.json`. Later commands need no file name.
- The first alarm in the list has the highest priority. An alarm that you take out is deleted at the next push.
- `pycmore diff . --alarms` shows the changes, and `pycmore push . --alarms` writes them into the file. It first
  copies the file. `undo` does not take this push back, but the output of the push says how to do it.
- Then the user opens the project and checks the alarms under Setup > Alarm Control Setup.
"""
_LIMITS = """
{product} has tighter limits than C-more 9.03. For example, the name of a new tag has to be in capitals.
`pycmore push . --dry-run` names each value that is past a limit.

If `write-script` of pycmore wrote a Python script here, read the comment at the top of the script first.
Before an import of its screens, read [the steps for an old project]({docs}/guides/screens-old-project/).
"""

_COMMANDS = """\
## Commands

Run the commands in this folder. The `.` is this folder. If this folder or one above it has a `uv.lock`
with pycmore in it, write `uv run` before each command. `pycmore pull --help` lists the options of `pull`.
With `--json`, a command prints one JSON object. [The guide to the commands]({docs}/guides/command/) has the details.
Only `push` and `undo` change the project that the user has open.

| Command | What it does |
|---|---|
| `pycmore status` | Shows which project is open, and whether {product} is busy. |
| `pycmore pull .` | Copies the project into this folder again. It refuses if you have edits that are not in the project, or if another project is open. With `--force`, it backs up the edits and replaces the files. Ask the user before you use `--force`. |
| `pycmore diff .` | Shows how your files differ from the project. |
| `pycmore restore .` | Puts back the files from the newest backup of your edits. That backup can be from any `pull`, or from an earlier `restore`. Run `pycmore diff .` afterwards. The files have old values, and a push would undo what somebody changed in the project since then. |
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

- If the user has imported a Language Edit file, read [Language Edit can crash C-more]({DOCS}/guides/translations/#language-edit-can-crash-c-more)
  before `push` or `undo`. After some of these imports, C-more can crash, and the user loses unsaved work.
"""
_ENABLES = """\
`push` also enables an alarm that you change, if it is disabled in C-more. `diff` shows a note. Tell the user.
"""
_AUTO_SAVE = """\
Neither command saves the project. Tell the user to look at the change in {product} and to save there.
**If Auto Save is on in {place}, {product} saves the change by itself, without asking.** Tell the
user what the output of the command says about that. If it says "Do not save in C-more yet", tell them that first.
"""
_CODES = """
If a command fails, its output says why. The project did not change if the exit code is 1 (pycmore refused the
input), 3 (it cannot use an open project, for example because {product} is busy) or 5 (it could not read or
write the database of the project).
**After exit code 4, the project may have changed.** Do not push again, and show the user the output.
"""

_SCREEN = """\
## Write a screen

You write screens as Python code. {python} This example runs in this folder on Windows:

```python
{example}```

- Write the names of the tags that your screens need into `names`. pycmore cannot write every tag, for example `SC5`
  of a CLICK. If `{writer}` refuses a tag that a screen needs, tell the user.
- Never change the device or the protocol of a tag in `tags.csv` because of an error. A push would move it to another PLC.
- If you do not know the panel of the project, ask the user.
- Never give `{writer}` the name of a file of the user.
- Look at `preview/index.html` after each run, and correct each warning on it. Then show the user the preview. The
  `check` lines of the `LayoutWarning` only ask you to check numbers such as 505 for 50.5. A `tags` line says that two
  objects write one tag, or that two tags have one address. If the PLC program does not show what is right, ask the user.
"""

_PYTHON = """\
If this folder or one above it has a `uv.lock` with pycmore in it, run each script with `uv run python`.
Otherwise run `python -c "import pycmore.screens"` first. If it fails, use one of these files in place of `python`:

- After `uv tool install`: `pycmore\\Scripts\\python.exe` in the folder that `uv tool dir` prints.
- In a project with its own environment: often `.venv\\Scripts\\python.exe` in the folder of that project.

If neither has pycmore, ask the user before you install anything."""
_EA9_EXAMPLE = """\
from pycmore import Tag, read_tags_csv
from pycmore.screens import PANEL_7IN, button, lamp, numeric_display
from pycmore.screens import Panel, Screen, row, write_ea9

names = []  # The tags of tags.csv that your screens need, such as ["Pump Run"].
project = read_tags_csv("tags.csv")  # A dict of the tags by their names.
tags = [project[name] for name in names]
# These two are only for the example. They are in the memory of the panel.
tags += [Tag("Example_Jog", "Discrete"), Tag("Example_Speed", "Signed_int_16")]

with Panel(PANEL_7IN, tags=tags) as hmi:
    with Screen(101, "Example"):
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
from pycmore.screens import Panel, Screen, row, when, write_micro

names = []  # The tags of tags.csv that your screens need, such as ["PUMP RUN"].
project = read_tags_csv("tags.csv")  # A dict of the tags by their names.
tags = [project[name] for name in names]
# These two are only for the example. They are in the memory of the panel.
tags += [Tag("EXAMPLE_JOG", "Discrete"), Tag("EXAMPLE_SPEED", "Signed_int_16")]

with Panel(PANEL_EA3_4IN, tags=tags) as hmi:
    with Screen(101, "Example"):
        with row():
            button("Jog", tag="EXAMPLE_JOG")
            numeric_display("Speed, rpm", tag="EXAMPLE_SPEED")

alarms = [MicroAlarm("Jogging", when("EXAMPLE_JOG", "==", 1), backlight="yellow")]
hmi.save_preview("preview")
write_micro("example.mgp", hmi, alarms=alarms, workspace=".")
"""

_IMPORT = f"""\
### Get the screens into the project

pycmore does not import screens. The user does that in {{product}}. Go on only if they want the screens there.
"Into your project" in {_SHEET} has the steps, and "What costs time" says what to
check first. Also keep to these rules:

- Run `pycmore add-screens {{file}} .` before each import. If something would go wrong, it says what you can do.
- Ask the user before you run `pycmore push .`. They save the project after it.
"""
_CM5_IMPORT = """\
- `pycmore convert-screens example.eap9` starts a second C-more that the user does not see. That C-more can
  connect to the panel whose address C-more saved last, so ask the user first.
"""
_EA9_IMPORT = """\
- If the Tag Name Database has a tag such as `Speed(1)` after the import, the user closes the project without
  saving. Correct the address.
- The user looks at each new screen before they save. The editor draws some texts up to 5% wider than the preview.
- This was tested in the EA9 editor 6.80, and not on a panel. Tell the user that. [The guide]({docs}/guides/screens-import/#import-into-an-ea9-project) has more.
"""

_NEVER = """\
## What pycmore never does

pycmore never saves the project that is open, never changes a screen of it, and never transfers it to a panel. It never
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
   password, interlock and press delay that the new screens do not have. Tell the user about these, and keep
   the list until the user has replaced them. A run names them again in `access` lines only if `workspace=` is
   still the old project file. It can miss a screen with another title and another number, an object that you
   moved to another screen, gave another tag or made with another function, and an object that the script does
   not make.
2. Run the script with Python, from any folder. It saves one SVG file for each screen in `preview tidy`, and
   writes `<old name> tidy.eap9` or `<old name> tidy.mgp`. Both are next to the script. The old project stays
   as it is.
3. Look at the previews in a browser, and correct each warning on the page. The `check` lines of the
   `LayoutWarning` ask you to check numbers such as 505 for 50.5. They are those of the old project, so change
   one only if you change the decimals or if the user asks for it. The warning stays. A `tags` line says that two
   objects write one tag. The old project did that too, so ask the user before you change it.
4. Search the script for `Missing:`, `Different in the old project:`, `The old file has no`, `In the old project,` and
   `does not know a setting of`. These comments say what pycmore could not write, and what differs.
5. If the old project had pictures, `write-script` saved them beside the script, with names such as
   `line3_picture_1.png`. The script reads these files, so do not delete or rename them.
6. Change the script and run it again. Show the user the previews.

The last line passes the old project as `workspace`, so the new file has the PLCs of that project. If the user imports
the screens into another project, pass that one: its `.mgp` or `.eap9` file, or the folder of `pycmore pull`. Otherwise a
button can run the wrong machine.

**Each run replaces that new file without asking.** If the user has changed it, for example its IP address or a
password, a run deletes their work. Give the file another name in the `write_ea9` or `write_micro` call at the
end of the script.

`pycmore write-script old.eap9 new.py --exact` writes a script that keeps the old places, colors and fonts.
That script uses the folder `preview` and the name `<old name> new.eap9` or `<old name> new.mgp`.
Give it a new name. `--force` replaces a script, and your changes with it.

### Get the screens into the project

pycmore does not import screens. The user does that. For an `.eap9` file, follow
[Import into an EA9 project]({DOCS}/guides/screens-import/#import-into-an-ea9-project), or
[Into your project]({DOCS}/guides/screens-import/) if the user has a CM5 now. For an `.mgp` file, the user
does this in C-more Micro:

1. They make a copy of the old project and open the copy.
2. They choose File > Import > Project Data and open `<old name> tidy.mgp`. They tick Screen Data and Tag Name
   Database, select all screens and press OK.
3. If a screen has `password=`, they check the passwords of its groups under Setup > Configure Password. A password
   does not replace an interlock or a press delay.

- The old `.mgp` project still has its alarms, so nobody has to type them again. An import leaves the alarms of
  the script behind. If you changed one, change it in the project with `pycmore pull --alarms` and
  `pycmore push --alarms`. Close C-more Micro before the push.
- If the script has `messages`, read
  [Messages of an old Micro project]({DOCS}/guides/screens-old-project/#messages-of-an-old-micro-project) before the import.
  Otherwise the panel can show wrong texts.
- The script of an `.eap9` file does not make the events. Its top says how many the old project has.
- [Start from an old project]({DOCS}/guides/screens-old-project/) has all the steps, also those for the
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
    names = {"product": editor.product, "full_name": editor.full_name}
    has_events = "events" not in editor.missing_kinds
    folder = _FOLDER.format(
        **names,
        kinds="tags, messages and alarms" if has_events else "tags and messages",
        events=_EVENTS if has_events else _NO_EVENTS,
        editable="three" if has_events else "two",
        records=_TAG.format(protocol=113, name="PUMP RUN" if editor == MICRO else "Pump Run")
        + _MESSAGE
        + (_EVENT if has_events else ""),
        limits=("" if has_events else _ALARMS)
        + (_LIMITS.format(**names, docs=DOCS) if editor.limits else ""),
    )
    commands = _COMMANDS.format(**names, docs=DOCS)
    if "screenshot" in editor.commands:
        commands += _PICTURE
    commands += _WRITING.format(**names)
    if editor.auto_save:
        commands += _AUTO_SAVE.format(**names, place=editor.auto_save.place)
    else:
        commands += _ASKS + "- "  # The next sentence is another point of its list.
    if has_events:
        commands += _ENABLES
    commands += _CODES.format(**names)
    micro = editor == MICRO
    example = _MICRO_EXAMPLE if micro else _EA9_EXAMPLE
    if editor == EA9:
        example = example.replace("PANEL_7IN", "PANEL_EA9_7IN")
    screens = _SCREEN.format(
        python=_PYTHON,
        example=example,
        writer="write_micro" if micro else "write_ea9",
    )
    imports = _IMPORT.format(**names, file="example.mgp" if micro else "example.eap9")
    imports += {CM5.key: _CM5_IMPORT, EA9.key: _EA9_IMPORT.format(docs=DOCS)}.get(editor.key, "")
    deletes = ". Only `undo` does, and only those that the last push added"
    if micro:
        deletes += (
            ".\n\n`push --alarms` is different. It changes the saved file, and it deletes an alarm that you took "
            "out of\n`alarms.json`"
        )
    never = _NEVER.format(except_undo=deletes)
    head = _HEAD.format(what=_PROJECTS[editor.key])
    return "\n".join((head, folder, commands, screens, imports, never))


def cheatsheet() -> str:
    """Return the text of `cmore-cheatsheet.md`: the file of this package with a note below its title."""
    title, rest = Path(__file__).with_name(CHEATSHEET_FILE).read_text("utf-8").split("\n", 1)
    return f"{title}\n\n{_NOTE} Keep your own notes in another file. {SHEET_MARKER}\n{rest}"


@dataclass
class Written:
    """What `write_guide` did.

    `files` lists the files that it wrote or changed. `unlinked` lists the files of the user that
    do not name the guide. `not_utf8` lists the files of the user that are not UTF-8 text, so pycmore
    cannot tell whether they name it. `kept` lists a `cmore-cheatsheet.md` of the user, which pycmore did not
    replace. `error` says which file it could not read or write, and why.
    """

    files: list[str] = field(default_factory=list)
    unlinked: list[str] = field(default_factory=list)
    not_utf8: list[str] = field(default_factory=list)
    kept: list[str] = field(default_factory=list)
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
    """Write `AGENTS.pycmore.md` and `cmore-cheatsheet.md` into *folder*, and bring the user's `AGENTS.md`
    and `CLAUDE.md` up to date.

    With *seeds*, write each of these two that does not exist. A `cmore-cheatsheet.md` without a marker of
    pycmore is a file of the user, so it stays as it is. This function never raises `OSError`, because the
    command that calls it has done its work already.
    """
    done = Written()
    path = folder / GUIDE_FILE
    try:
        _replace(path, guide(editor), done)
        path = folder / CHEATSHEET_FILE
        if path.is_file() and not any(m.encode() in path.read_bytes() for m in _SHEET_MARKERS):
            done.kept.append(path.name)
        else:
            _replace(path, cheatsheet(), done)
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


def _replace(path: Path, text: str, done: Written) -> None:
    """Write *text* to *path*, a file of pycmore, if it has another text."""
    content = text.encode("utf-8")
    # Git can change the line ends. That is no reason to write the file again.
    if not path.is_file() or path.read_bytes().replace(b"\r\n", b"\n") != content:
        path.write_bytes(content)
        done.files.append(path.name)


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
