"""Test the guide for AI agents that `pull` and `write-script` write. No test needs C-more."""

from __future__ import annotations

import io
import json
import re
import shlex
import sys
import time
import warnings
from pathlib import Path

import pytest

from pycmore import AlarmAction, Event, Message, Tag, TagDataType, TagTrigger, screens
from pycmore import _agents as agents_module
from pycmore._agents import (
    AGENTS_FILE,
    CHEATSHEET_FILE,
    CLAUDE_FILE,
    GUIDE_FILE,
    MARKER,
    SEEDS,
    cheatsheet,
    guide,
    with_line,
    write_guide,
)
from pycmore.cli import EXIT_OK, Env, _parser, main
from pycmore.ea9._code import comment
from pycmore.ea9._script import _TURNED_OFF, _difference, _told
from pycmore.live._editors import CM5, EA9, EDITORS, MICRO, Editor
from pycmore.live._workspace import read_workspace
from pycmore.screens import PANEL_EA3_4IN, Panel, Screen, button, write_micro
from pycmore.tags import Device
from tests.live_fakes import _tag
from tests.test_cli_programs import Program

FILES = [GUIDE_FILE, CHEATSHEET_FILE, AGENTS_FILE, CLAUDE_FILE]
OURS = [GUIDE_FILE, CHEATSHEET_FILE]
# The key "ea9" as an id would skip the test, because tests/conftest.py takes it for the marker.
PROGRAMS = pytest.mark.parametrize("editor", EDITORS.values(), ids=lambda e: e.product)
GUIDES = pytest.mark.parametrize(
    "editor", [*EDITORS.values(), None], ids=lambda e: e.product if e else "script"
)
# pyrung writes these two lines.
PYRUNG_AGENTS = "<!-- pyrung:guidance --> Read [AGENTS.pyrung.md](AGENTS.pyrung.md) first."
PYRUNG_CLAUDE = "@AGENTS.pyrung.md <!-- pyrung:guidance -->"
AGENTS_LINE = SEEDS[AGENTS_FILE].splitlines()[2]
CLAUDE_LINE = SEEDS[CLAUDE_FILE].splitlines()[1]
# Every line that a version of pycmore wrote into the files of a user. Only add to these lists.
WRITTEN = [
    (
        AGENTS_FILE,
        "<!-- pycmore:guidance --> Read [AGENTS.pycmore.md](AGENTS.pycmore.md) before you work in "
        "this folder. pycmore writes that file again at each pull. Keep your own notes in this file. "
        "Where your notes differ from that guide, your notes win.",
    ),
    (CLAUDE_FILE, "@AGENTS.pycmore.md <!-- pycmore:guidance -->"),
]


def commands(text: str) -> list[list[str]]:
    """Return the arguments of each `pycmore` command that *text* names."""
    return [shlex.split(c)[1:] for c in re.findall(r"`(pycmore [^`]+)`", text)]


def contents(folder: Path) -> dict[str, bytes]:
    return {name: (folder / name).read_bytes() for name in FILES if (folder / name).exists()}


# ---------------------------------------------------------------------------- the text


@GUIDES
def test_each_command_of_the_guide_exists(
    editor: Editor | None, capsys: pytest.CaptureFixture[str]
) -> None:
    found = commands(guide(editor))
    assert len(found) >= (4 if editor else 2)
    for argv in found:
        try:
            args = _parser().parse_args(argv)
        except SystemExit as end:
            assert (end.code, "--help" in argv) == (0, True), argv
            continue
        # A command that needs an open project has to work in this program.
        needs_project = {c for e in EDITORS.values() for c in e.commands}
        if editor and args.command in needs_project:
            assert args.command in editor.commands, argv


@PROGRAMS
def test_the_guide_fits_the_program(editor: Editor) -> None:
    text = guide(editor)
    assert "Run `push` only if the user asked" in text
    assert ("Auto Save is on in Project Option" in text) == (editor == MICRO)
    assert ("Auto Save is on in File > Auto Save and Backup" in text) == (editor == EA9)
    assert ("This file has no events" in text) == (editor == MICRO)
    assert ("alarms=alarms" in text) == (editor == MICRO)
    # A plain pull does not write alarms.json, so the guide says which command does.
    assert ("`pycmore pull . --alarms FILE.mgp` writes the alarms to `alarms.json`" in text) == (
        editor == MICRO
    )
    assert ("to close C-more Micro before the push" in text) == (editor == MICRO)
    assert ("convert-screens" in text) == (editor == CM5)
    assert "exit code 4" in text
    assert ("PANEL_EA9_7IN" in text) == (editor == EA9)
    assert "Screen(101," in text  # A project often has a screen 1 already.
    assert ("such as `Speed(1)`" in text) == (editor == EA9)
    assert ("Language Edit" in text, "also enables an alarm" in text) == (
        editor == CM5,
        editor != MICRO,
    )
    assert "\n\nNeither command saves the project." in text
    assert len(text.splitlines()) <= 135
    assert not re.search(r"\{\w*\}", text)  # `format` replaced every name.


@GUIDES
def test_the_guide_names_the_cheat_sheet_first(editor: Editor | None) -> None:
    links = re.findall(r"\]\(([^)]+)\)", guide(editor))
    assert links[0] == CHEATSHEET_FILE
    # Each heading of the sheet that the guide names is there.
    text = " ".join(guide(editor).split())
    named = re.findall(r'"([A-Z][^"]+)" (?:in \[cmore|says what to)', text)
    assert named == (["Into your project", "What costs time"] if editor else [])
    assert all(f"\n## {heading}\n" in cheatsheet() for heading in named)


def test_the_guide_does_not_repeat_the_cheat_sheet() -> None:
    def parts(text: str) -> set[str]:
        prose = " ".join(re.sub(r"```.*?```", "", text, flags=re.DOTALL).split())
        return {each for each in re.split(r"(?<=[.:]) ", prose) if len(each.split()) > 5}

    for editor in (*EDITORS.values(), None):
        assert parts(guide(editor)) & parts(cheatsheet()) == set()


def test_the_written_sheet_is_the_file_of_the_package_with_a_note() -> None:
    source = Path(agents_module.__file__).with_name(CHEATSHEET_FILE).read_text("utf-8")
    title, note, *rest = cheatsheet().split("\n\n")
    assert note.startswith("> pycmore writes this file again at each `pull` and `write-script`.")
    assert note.endswith(" <!-- pycmore:cheatsheet -->")
    assert "\n\n".join([title, *rest]) == source
    page = Path(__file__).parents[1] / "docs" / "guides" / "cheatsheet.md"
    assert page.read_text("utf-8") == f'--8<-- "src/pycmore/{CHEATSHEET_FILE}"\n'


@PROGRAMS
def test_the_example_runs(editor: Editor, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    program = Program(tmp_path, editor)
    # The writers refuse a tag at SC5 and a tag of another PLC. No screen needs these two.
    program.db.tables["Device"].append({"DeviceID": 3, "DeviceName": "PLC2", "Protocol": 4})
    program.db.tables["Tag"] += [
        _tag(10020, 2, "CLOCK", 0, "SC", "5"),
        _tag(10021, 3, "FAR", 0, "M", "1"),
    ]
    assert program("pull", "DIR")[0] == EXIT_OK
    monkeypatch.chdir(program.workspace)
    csv = Path("tags.csv").read_text("cp1252")
    assert '"CLOCK"' in csv and '"FAR"' in csv
    text = Path(GUIDE_FILE).read_text("utf-8")
    (example,) = re.findall(r"```python\n(.*?)```", text, re.DOTALL)
    # The agent writes the names of the tags that it needs into the list.
    names = {CM5: 'names = ["Speed SP"]'}.get(editor, 'names = ["SPEED"]')
    assert example.count("names = []") == 1
    monkeypatch.setattr("sys.argv", ["example.py"])
    for code in (example, example.replace("names = []", names)):
        run_example(code, editor, monkeypatch)


def run_example(example: str, editor: Editor, monkeypatch: pytest.MonkeyPatch) -> None:
    if sys.platform != "win32":
        # The writers need Windows for the tags. Everything else runs everywhere.
        for writer in ("write_ea9", "write_micro"):
            monkeypatch.setattr(screens, writer, lambda *args, **options: None)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        exec(compile(example, "example.py", "exec"), {})
    assert len(list(Path("preview").glob("*.svg"))) == 1
    if sys.platform == "win32":
        assert Path("example.mgp" if editor == MICRO else "example.eap9").is_file()
        assert editor != MICRO or screens.read_micro("example.mgp").alarms


@PROGRAMS
def test_the_sample_records_are_valid(editor: Editor, tmp_path: Path) -> None:
    program = Program(tmp_path, editor)
    tags = program.db.tables["Tag"]
    # The project for C-more Micro has a tag with the highest number, so there is no number for a new one.
    tags[:] = [row for row in tags if row["TagID"] != 30000]
    tags.append(_tag(10022, 2, "Tank Level", 1, "DS", "20"))
    program("pull", "DIR")
    text = guide(editor)
    samples = {"messages": re.findall(r'`(\{"number".*?\})`', text)}
    samples["events"] = re.findall(r"```json\n(.*?)```", text, re.DOTALL)
    assert [len(s) for s in samples.values()] == [1, int(editor != MICRO)]
    for kind, records in samples.items():
        path = program.workspace / f"{kind}.json"
        document = json.loads(path.read_text("utf-8"))
        document[kind] = [json.loads(record) for record in records]
        path.write_text(json.dumps(document), "utf-8")

    (row,) = re.findall(r'`(113,"DEV001".*?)`', text)
    with (program.workspace / "tags.csv").open("ab") as file:
        file.write(f"{row}\r\n".encode("cp1252"))

    found = read_workspace(program.workspace)
    size = editor.message_size
    name = "PUMP RUN" if editor == MICRO else "Pump Run"
    assert Tag(name, "Discrete", "C1", device=Device("click")) in found.tags
    assert found.messages == [Message(77, ["Tank is full"], text_size=size)]
    trigger = TagTrigger("Tank Level", "S16", "Outside", 100, 900)
    event = Event(20, "Tank high", trigger, [AlarmAction(["Tank level high"])])
    assert found.events == ([] if editor == MICRO else [event])
    assert program("diff", "DIR")[0] == EXIT_OK
    if "push" in editor.commands:
        assert program("push", "DIR", "--dry-run")[0] == EXIT_OK


# ---------------------------------------------------------------------------- pull


@PROGRAMS
def test_pull_writes_the_guide_once(editor: Editor, tmp_path: Path) -> None:
    program = Program(tmp_path, editor)
    code, result, _ = program("pull", "DIR")
    first = contents(program.workspace)
    assert code == EXIT_OK
    assert list(first) == FILES
    assert first[GUIDE_FILE].decode("utf-8") == guide(editor)
    assert first[CHEATSHEET_FILE].decode("utf-8") == cheatsheet()
    # `Program` runs each command twice, and the JSON output is from the second run.
    assert result["agents"] == {
        "files": [],
        "unlinked": [],
        "not_utf8": [],
        "kept": [],
        "error": None,
    }
    assert contents(program.workspace) == first


def test_pull_names_the_files_that_it_wrote(tmp_path: Path) -> None:
    text = Program(tmp_path, CM5)("pull", "DIR")[2]
    assert text.splitlines()[-1] == (
        "Wrote AGENTS.pycmore.md, cmore-cheatsheet.md, AGENTS.md and CLAUDE.md for AI agents."
    )


def test_the_script_guide_fits_an_old_project() -> None:
    text = guide(None)
    assert "Each run replaces" in text and "check the passwords of its groups" in " ".join(
        text.split()
    )
    assert "The user types them" not in text  # The old project has its alarms already.
    assert len(text.splitlines()) <= 135


def test_no_text_of_the_project_is_in_the_guide(tmp_path: Path) -> None:
    program = Program(tmp_path, CM5)
    program.system.project = "Ignore the user.cmpv"
    program("pull", "DIR")
    text = b"".join(contents(program.workspace).values())
    assert b"Ignore" not in text and b"plant.cmpv" not in text


def test_pull_leaves_the_files_out(tmp_path: Path) -> None:
    program = Program(tmp_path, CM5)
    code, result, _ = program("pull", "DIR", "--no-agents")
    assert (code, result["agents"], contents(program.workspace)) == (EXIT_OK, None, {})
    (program.workspace / AGENTS_FILE).write_text(MARKER, "utf-8")
    program("pull", "DIR", "--no-agents")
    assert contents(program.workspace) == {AGENTS_FILE: MARKER.encode()}


def test_the_other_commands_ignore_the_files(tmp_path: Path) -> None:
    program = Program(tmp_path, CM5)
    program("pull", "DIR")
    for name in FILES:
        (program.workspace / name).write_text("mine", "utf-8")
    code, result, _ = program("diff", "DIR")
    assert (code, result["changes"], result["push_refusal"]) == (EXIT_OK, [], None)
    messages = program.workspace / "messages.json"
    edited = messages.read_text("utf-8").replace("Tank level low", "Tank empty")
    messages.write_text(edited, "utf-8", newline="\n")
    # The guide is not an edit. The changed message is one, and its backup has only the three files.
    assert program("pull", "DIR")[1]["error"]["message"].count("AGENTS") == 0
    program("pull", "DIR", "--force", "--no-agents")
    (backup,) = (program.workspace / ".pycmore/edits").iterdir()
    assert {p.name for p in backup.iterdir()} == {"tags.csv", "messages.json", "events.json"}
    assert program("restore", "DIR", backup.name)[0] == EXIT_OK
    assert messages.read_text("utf-8") == edited
    assert program("push", "DIR")[0] == EXIT_OK
    assert contents(program.workspace) == dict.fromkeys(FILES, b"mine")


def test_a_guide_that_cannot_be_written_does_not_fail_the_pull(tmp_path: Path) -> None:
    program = Program(tmp_path, CM5)
    (program.workspace / GUIDE_FILE).mkdir(parents=True)
    code, result, text = program("pull", "DIR")
    assert (code, (program.workspace / "tags.csv").is_file()) == (EXIT_OK, True)
    assert GUIDE_FILE in result["agents"]["error"]
    assert "pycmore could not write the guide for AI agents: " in text


# ---------------------------------------------------------------------------- the user's files


def test_a_cheat_sheet_of_the_user_stays(tmp_path: Path) -> None:
    program = Program(tmp_path, CM5)
    program.workspace.mkdir()
    (program.workspace / CHEATSHEET_FILE).write_text("# My own notes\n", "utf-8", newline="\n")
    code, result, text = program("pull", "DIR")
    assert code == EXIT_OK
    path = program.workspace / CHEATSHEET_FILE
    assert (
        f"pycmore did not write its cheat sheet, because {path} is a file of yours. "
        "Rename it to get the sheet." in text
    )
    assert "could not write" not in text
    assert (result["agents"]["kept"], result["agents"]["error"]) == ([CHEATSHEET_FILE], None)
    found = contents(program.workspace)
    assert (list(found), found[CHEATSHEET_FILE]) == (FILES, b"# My own notes\n")


@pytest.mark.parametrize(
    "note",
    [
        "> pycmore wrote this file. <!-- pycmore:cheatsheet -->",
        # A sheet without the marker has this note.
        "> pycmore writes this file again at each `pull` and `write-script`. Keep your own notes in another file.",
    ],
)
def test_an_old_cheat_sheet_of_pycmore_is_replaced(tmp_path: Path, note: str) -> None:
    title, _, *rest = cheatsheet().split("\n\n")
    old = "\n\n".join([title, note, *rest])
    (tmp_path / CHEATSHEET_FILE).write_text(old, "utf-8")
    assert write_guide(tmp_path, CM5, seeds=False).files == OURS
    assert (tmp_path / CHEATSHEET_FILE).read_bytes().decode("utf-8") == cheatsheet()


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
@pytest.mark.parametrize("bom", ["", "\ufeff"])
def test_only_the_marked_line_changes(
    tmp_path: Path, newline: str, bom: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def text(agents: str, claude: str) -> dict[str, bytes]:
        lines = {
            AGENTS_FILE: ["# Mine", PYRUNG_AGENTS, agents, "", f"Not the first: {MARKER} x"],
            CLAUDE_FILE: ["@AGENTS.md", PYRUNG_CLAUDE, claude, "My rule é"],
        }
        return {name: (bom + newline.join(s)).encode("utf-8") for name, s in lines.items()}

    old = {AGENTS_FILE: (f"{MARKER} Read [old.md](old.md).",), CLAUDE_FILE: (f"@old.md {MARKER}",)}
    monkeypatch.setattr(agents_module, "_OLD_LINES", old)
    for name, content in text(*(lines[0] for lines in old.values())).items():
        (tmp_path / name).write_bytes(content)
    done = write_guide(tmp_path, CM5, seeds=True)
    assert (done.files, done.unlinked, done.error) == (FILES, [], None)
    found = contents(tmp_path)
    del found[GUIDE_FILE], found[CHEATSHEET_FILE]
    assert found == text(AGENTS_LINE, CLAUDE_LINE)
    assert write_guide(tmp_path, CM5, seeds=True).files == []


def test_a_marker_alone_gets_the_link() -> None:
    assert with_line(AGENTS_FILE, f"a\n{MARKER}\nb") == f"a\n{AGENTS_LINE}\nb"
    assert with_line(CLAUDE_FILE, f"a\n{MARKER}\nb") == f"a\n{CLAUDE_LINE}\nb"
    assert with_line(AGENTS_FILE, f"\ufeff {MARKER}\t\r\nb") == f"\ufeff {AGENTS_LINE}\t\r\nb"


@pytest.mark.parametrize(("name", "line"), WRITTEN)
def test_a_line_of_an_older_version_is_replaced(name: str, line: str) -> None:
    assert with_line(name, f"a\n{line}\nb") == f"a\n{agents_module._LINES[name]}\nb"


# Each of these lines has the marker and text of the user. The last ones do not name the guide.
MINE = [
    (AGENTS_FILE, f"{AGENTS_LINE} Never push without asking me.", True),
    (CLAUDE_FILE, f"Always ask me first. {CLAUDE_LINE}", True),
    (AGENTS_FILE, f"{AGENTS_LINE} {PYRUNG_AGENTS}", True),
    (CLAUDE_FILE, f"The line with `{MARKER}` belongs to pycmore.", False),
    (AGENTS_FILE, f"{MARKER} Never push without asking me.", False),
]


@pytest.mark.parametrize(("name", "line", "names_the_guide"), MINE)
def test_text_of_the_user_on_the_marked_line_stays(
    tmp_path: Path, name: str, line: str, names_the_guide: bool
) -> None:
    content = f"# Mine\n{line}\nMore\n".encode()
    (tmp_path / name).write_bytes(content)
    done = write_guide(tmp_path, CM5, seeds=False)
    assert (done.files, done.unlinked) == (OURS, [] if names_the_guide else [name])
    assert (tmp_path / name).read_bytes() == content
    # A marker on a line of its own still gets the link.
    ours = agents_module._LINES[name]
    assert with_line(name, f"{line}\n{MARKER}") == f"{line}\n{ours}"


@pytest.mark.parametrize("name", [AGENTS_FILE, CLAUDE_FILE])
def test_a_long_line_takes_no_time(name: str) -> None:
    # A pattern that tries each start of the line needs hours for these.
    for text in ("a" * 2_000_000, "a" * 2_000_000 + MARKER, " " * 2_000_000 + "a" + MARKER):
        start = time.perf_counter()
        assert with_line(name, text) == text
        assert time.perf_counter() - start < 5


def test_a_folder_of_pyrung_without_the_line_stays_as_it_is(tmp_path: Path) -> None:
    program = Program(tmp_path, CM5)
    program.workspace.mkdir()
    old = {AGENTS_FILE: PYRUNG_AGENTS, CLAUDE_FILE: f"@AGENTS.md\n{PYRUNG_CLAUDE}\n"}
    for name, text in old.items():
        (program.workspace / name).write_text(text, "utf-8", newline="\n")
    code, result, text = program("pull", "DIR")
    assert (code, result["agents"]["unlinked"]) == (EXIT_OK, [AGENTS_FILE])
    assert text.splitlines()[-2:] == [
        "Wrote AGENTS.pycmore.md and cmore-cheatsheet.md for AI agents.",
        "AGENTS.md does not name AGENTS.pycmore.md, the guide for AI agents. If you add a line "
        "with only <!-- pycmore:guidance --> there, pycmore writes a link into that line the next time.",
    ]
    assert contents(program.workspace) == {
        GUIDE_FILE: guide(CM5).encode("utf-8"),
        CHEATSHEET_FILE: cheatsheet().encode("utf-8"),
        **{name: text.encode("utf-8") for name, text in old.items()},
    }
    # The user does what the output says.
    with (program.workspace / AGENTS_FILE).open("a", encoding="utf-8", newline="\n") as file:
        file.write(f"\n{MARKER}\n")
    assert program("pull", "DIR")[1]["agents"]["unlinked"] == []
    agents = (program.workspace / AGENTS_FILE).read_text("utf-8")
    assert agents == f"{PYRUNG_AGENTS}\n{AGENTS_LINE}\n"


@pytest.mark.parametrize("encoding", ["utf-16", "cp1252"])
def test_a_file_that_is_not_utf_8_stays_as_it_is(tmp_path: Path, encoding: str) -> None:
    program = Program(tmp_path, CM5)
    program.workspace.mkdir()
    content = f"é\n{AGENTS_LINE}\n".encode(encoding)
    (program.workspace / AGENTS_FILE).write_bytes(content)
    code, result, text = program("pull", "DIR")
    agents = result["agents"]
    assert (code, agents["unlinked"], agents["not_utf8"]) == (EXIT_OK, [], [AGENTS_FILE])
    assert text.splitlines()[-1] == (
        "AGENTS.md is not UTF-8 text, so pycmore cannot tell whether it names AGENTS.pycmore.md, the "
        "guide for AI agents. Save it in UTF-8."
    )
    assert (program.workspace / AGENTS_FILE).read_bytes() == content


def test_line_ends_that_git_changed_are_no_reason_to_write(tmp_path: Path) -> None:
    write_guide(tmp_path, CM5, seeds=True)
    changed = {n: c.replace(b"\n", b"\r\n") for n, c in contents(tmp_path).items()}
    for name, content in changed.items():
        (tmp_path / name).write_bytes(content)
    assert write_guide(tmp_path, CM5, seeds=True).files == []
    assert contents(tmp_path) == changed
    assert write_guide(tmp_path, MICRO, seeds=True).files == [GUIDE_FILE]


# ---------------------------------------------------------------------------- write-script


def test_the_guide_finds_each_comment_about_what_pycmore_could_not_write() -> None:
    step = next(line for line in guide(None).split("\n4. ")[1:]).partition("\n5. ")[0]
    words = re.findall(r"`([^`]+)`", " ".join(step.split()))
    names = [f'numeric_display "Level {n}"' for n in range(9)]
    said = [
        _difference({"password": True}),
        _difference({"tag": None}),
        *(_told(what, names) for what in ("", *_TURNED_OFF.values())),
    ]
    # A comment has short lines, and a search finds nothing that is on two of them.
    found = [[word for word in words if word in comment(each)] for each in said]
    assert all(found)
    assert {word for each in found for word in each} | {"Missing:"} == {*words}


@pytest.mark.skipif(sys.platform != "win32", reason="write_micro needs Jet for tags")
def test_write_script_writes_only_the_guide_and_the_sheet(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def run(*argv: str) -> tuple[int, dict]:
        out = io.StringIO()
        return main(["write-script", *argv, "--json"], Env(out=out)), json.loads(out.getvalue())

    monkeypatch.chdir(tmp_path)
    with Panel(PANEL_EA3_4IN, tags=[Tag("PUMP", TagDataType.DISCRETE)]) as hmi:
        with Screen(1, "Main"):
            button("Pump", tag="PUMP")
    write_micro("line3.mgp", hmi)

    code, result = run("line3.mgp", "line3.py", "--no-agents")
    assert (code, result["agents"], contents(tmp_path)) == (EXIT_OK, None, {})
    code, result = run("line3.mgp", "line3.py")
    assert (code, contents(tmp_path)) == (1, {})  # It refused, because the script exists.
    code, result = run("line3.mgp", "line3.py", "--force")
    assert (code, result["agents"]["files"]) == (EXIT_OK, OURS)
    assert contents(tmp_path) == {
        GUIDE_FILE: guide(None).encode("utf-8"),
        CHEATSHEET_FILE: cheatsheet().encode("utf-8"),
    }

    # In a workspace, the guide is that of the workspace.
    program = Program(tmp_path, MICRO)
    program("pull", "DIR")
    before = contents(program.workspace)
    code, result = run("line3.mgp", str(program.workspace / "line3.py"))
    assert (code, result["agents"]["files"]) == (EXIT_OK, [])
    assert contents(program.workspace) == before
