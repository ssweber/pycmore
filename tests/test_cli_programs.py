"""Tests of the `pycmore` command on projects that are open in the EA9 editor and in C-more Micro.

They use the fakes of tests/live_fakes.py. tests/test_cli_programs_live.py runs the command against the
three programs.
"""

from __future__ import annotations

import io
import json
import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.cli import EXIT_CMORE, EXIT_OK, EXIT_REFUSED, Env, main
from pycmore.colors import Color
from pycmore.ea9._container import MICRO as MICRO_FILE
from pycmore.ea9._devices import target_project
from pycmore.ea9._records import parse_project
from pycmore.ea9._source import tag_database
from pycmore.events import AlarmAction, Event, TagTrigger, read_events_xls
from pycmore.live._cmore import select_target, send_command
from pycmore.live._editors import CM5, EA9, EDITORS, MICRO, Editor, closest_editor
from pycmore.live._project import project_from_tables, queries, read_project, read_tables
from pycmore.live._win32 import STATE_CHECKED, Accessible, Control, Window
from pycmore.live._workspace import WorkspaceError, read_base, read_workspace
from pycmore.messages import read_messages_xls
from pycmore.tags import Device, Tag, TagDataType, format_tags_csv, read_tags_csv
from tests import ea9_tables, micro_tables
from tests.live_fakes import (
    CANCEL,
    DIALOG,
    MAIN,
    FakeDatabase,
    FakeSystem,
    _event,
    _message,
    _tag,
    project_tables,
)
from tests.test_cli import FAST
from tests.test_cli_add_screens import write_screens

TABLES = Path(__file__).parent / "fixtures/cmore-micro/v4.51/tables"
EA9_FILES = Path(__file__).parent / "fixtures/cmore-ea9/v6.80"
BLACK, WHITE, YELLOW = Color(0, 0, 0), Color(255, 255, 255), Color(247, 243, 0)
OTHERS = [EA9, MICRO]
# The commands that work in the program, and those that do not.
WORKING = {
    EA9: "status, list, get, pull, diff, push, undo, add-screens",
    MICRO: "status, list, get, pull, diff, push, undo, add-screens",
}
REFUSED = [
    (editor, command)
    for editor in OTHERS
    for command in ("push", "undo", "screenshot", "add-screens")
    if command not in editor.commands
]
COMMANDS = {
    "push": ["push", "DIR"],
    "undo": ["undo", "DIR"],
    "screenshot": ["screenshot", "PNG"],
    "add-screens": ["add-screens", "EAP9", "DIR"],
}


def tables(editor: Editor) -> dict[str, list[dict[str, Any]]]:
    """Return the rows of a small project, with only the tables and columns that *editor* has."""
    if editor == CM5:
        return project_tables()
    first_system = editor.user_tag_ids.stop
    rows = {
        "Device": [
            {"DeviceID": 1, "DeviceName": "<INTERNAL>", "Protocol": 0},
            {"DeviceID": 2, "DeviceName": "DEV001", "Protocol": 113},
        ],
        "Tag": [
            _tag(1, 2, "RUN CMD", 0, "C", "1"),
            _tag(first_system - 1, 2, "SPEED", 1, "DS", "7"),
            _tag(first_system, 1, "SYS", 0),
        ],
        "Message": [
            _message(5, "Full", TextForeColor=0, TextBackColor=24, TextSize=0),
            _message(6, "Odd color", TextForeColor=0, TextBackColor=128),
        ],
        "Alarm": [],
        "AlarmEventTag": [],
        "AlarmActionAlarm": [],
    }
    alarm, trigger, action = _event(3, 1, 1, 1, "Trip", "Tripped")
    action |= {"AlarmTextColor": 15, "AlarmBackColor": 24}
    rows["Alarm"], rows["AlarmEventTag"], rows["AlarmActionAlarm"] = [alarm], [trigger], [action]
    if editor == MICRO:
        for name in ("Alarm", "AlarmEventTag", "AlarmActionAlarm"):
            del rows[name]
    for name, columns in editor.missing_columns.items():
        for row in rows[name]:
            for column in columns:
                del row[column]
    return rows


MINUTES = Control(0x2003, DIALOG.hwnd, "TComboBox", True, True, (0, 30, 80, 54))
AUTO_SAVE = Control(0x2004, DIALOG.hwnd, "TCheckBox", True, True, (0, 60, 80, 84))


class ProgramSystem(FakeSystem):
    """An open project in *editor*, with the project plant and the suffix of that program."""

    def __init__(self, temp: Path, editor: Editor) -> None:
        super().__init__(temp)
        self.editor = editor
        self.version = (*editor.version, 0, 0)
        self.project = f"plant{editor.suffix}"
        self.dialog_command = editor.tag_name_database
        self.main = replace(MAIN, title=f"{editor.open_title} - [{self.project} - #1 Screen 1]")
        folder = temp / f"{editor.folder} ({MAIN.hwnd:08X})"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "EA_.mdb").write_bytes(b"the project's database")
        self.shown = DIALOG
        self.deaf: set[int] = set()  # Commands that open no dialog.
        self.minutes = "30"  # The interval of Auto Save in Project Option.
        self.auto_save = True
        self.unreadable = 0  # How many reads of the check box MSAA refuses.
        # Runs before each read of the controls of Project Option, with the number of the read.
        self.before_read: Callable[[int], None] = lambda number: None
        self.reads = 0

    def post_command(self, hwnd: int, command_id: int) -> None:
        other = self.editor.save_dialog
        if other is None or command_id != other.command:
            self.shown = DIALOG
            super().post_command(hwnd, command_id)
            return
        self.posted.append(command_id)
        if command_id not in self.deaf:
            self.shown = replace(DIALOG, title=other.title)
            self.dialog = True
            self.reads = 0

    def windows(self, pid: int) -> list[Window]:
        return [self.shown if w == DIALOG else w for w in super().windows(pid)]

    def exe_path(self, pid: int) -> Path | None:
        return self.editor.exe

    def client_area(self, hwnd: int) -> tuple[int, int, int, int] | None:
        return None  # So `add-screens` cannot measure the panel.

    @property
    def option_shown(self) -> bool:
        return self.dialog and self.shown.title == "Project Option"

    def text(self, hwnd: int) -> str:
        if hwnd == MINUTES.hwnd:
            return self.minutes
        return "Auto Save" if hwnd == AUTO_SAVE.hwnd else super().text(hwnd)

    def accessible(self, hwnd: int) -> Accessible | None:
        if hwnd == AUTO_SAVE.hwnd:
            if self.unreadable:
                self.unreadable -= 1
                return None
            return Accessible("Auto Save", 44, STATE_CHECKED if self.auto_save else 0)
        if hwnd in (CANCEL.hwnd, MINUTES.hwnd):
            return Accessible(None, 0, 0)
        return super().accessible(hwnd)

    def controls(self, hwnd: int) -> list[Control]:
        option = hwnd == DIALOG.hwnd and self.option_shown
        if option:
            self.reads += 1
            self.before_read(self.reads)
        controls = super().controls(hwnd)
        if self.editor == MICRO and hwnd == DIALOG.hwnd:
            controls = [replace(c, cls="TButton") for c in controls]
        return [*controls, MINUTES, AUTO_SAVE] if option else controls


class Program:
    """Runs `pycmore` with a project that is open in *editor*. All use the same workspace."""

    def __init__(self, tmp_path: Path, editor: Editor) -> None:
        self.system = ProgramSystem(tmp_path / editor.key, editor)
        self.db = FakeDatabase(tables(editor))
        self.system.on_ok = self.db.count_uses
        self.workspace = tmp_path / "ws"

    def __call__(self, *argv: str) -> tuple[int, dict[str, Any], str]:
        """Return the exit code, the JSON output and the text of a command."""
        _, text = self.run(*argv)
        code, out = self.run(*argv, "--json")
        return code, json.loads(out), text

    def run(self, *argv: str) -> tuple[int, str]:
        """Run a command once, and return the exit code and the output."""
        out = io.StringIO()
        env = Env(system=lambda: self.system, database=self.db, out=out, step_times=FAST)
        paths = {
            "DIR": self.workspace,
            "EAP9": self.workspace.with_name("pumps.eap9"),
            "PNG": self.workspace.with_name("one.png"),
        }
        code = main([str(paths.get(a, a)) for a in argv], env)
        return code, out.getvalue()


@pytest.fixture(params=OTHERS, ids=lambda e: e.product)
def program(request: pytest.FixtureRequest, tmp_path: Path) -> Program:
    return Program(tmp_path, request.param)


def test_status_names_the_program_and_the_commands_that_work(program: Program) -> None:
    editor = program.system.editor
    code, result, text = program("status")
    assert (code, result["busy"]) == (EXIT_OK, [])
    assert result["target"]["program"] == editor.key
    assert result["target"]["project"] == f"plant{editor.suffix}"
    assert result["target"]["folder"].endswith(f"{editor.folder} ({MAIN.hwnd:08X})")
    lines = text.splitlines()
    assert lines[0].startswith(f"{editor.product} {editor.release}")
    assert lines[-2:] == [
        "idle: pycmore may push.",
        f"In {editor.product}, these commands work: {WORKING[editor]}.",
    ]


def test_status_works_with_no_project_open(program: Program) -> None:
    program.system.main = replace(MAIN, title=program.system.editor.title)
    code, result, _ = program("status")
    assert (code, result["target"]["project"]) == (EXIT_OK, None)
    code, result, _ = program("pull", "DIR")
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "no_target")


def test_pull_writes_the_same_files_for_each_program(program: Program) -> None:
    editor = program.system.editor
    code, result, _ = program("pull", "DIR")
    assert code == EXIT_OK, result
    records = read_workspace(program.workspace)
    assert records.tags == [
        Tag("RUN CMD", TagDataType.DISCRETE, "C1", Device("click")),
        Tag("SPEED", TagDataType.SIGNED_INT_16, "DS7", Device("click")),
    ]
    message = records.messages[0]
    assert (message.number, message.text_size) == (5, 0)
    assert (message.text_color, message.back_color) == (BLACK, YELLOW)
    assert result["left_out"]["messages"] == {
        "6": f"its color 128 is not in the palette of {editor.product}"
    }
    assert read_base(program.workspace).editor == editor
    # The pulled workspace has no difference from the project.
    code, result, _ = program("diff", "DIR")
    assert (code, result["changes"], result["changed_in_cmore"]) == (EXIT_OK, [], [])


def test_events_of_an_ea9_project(tmp_path: Path) -> None:
    program = Program(tmp_path, EA9)
    _, pulled, _ = program("pull", "DIR")
    assert pulled["notes"] == {}
    (event,) = read_workspace(program.workspace).events
    assert event == Event(
        3,
        "Trip",
        TagTrigger("RUN CMD"),
        (AlarmAction(("Tripped",), text_color=WHITE, back_color=YELLOW),),
    )


def test_a_micro_project_says_where_its_alarms_are(tmp_path: Path) -> None:
    program = Program(tmp_path, MICRO)
    note = MICRO.missing_kinds["events"]
    code, result, text = program("pull", "DIR", "--force")
    assert (code, result["notes"]) == (EXIT_OK, {"events": note})
    assert note in text
    assert read_workspace(program.workspace).events == []
    code, result, text = program("list", "events")
    assert (code, result["events"], result["note"]) == (EXIT_OK, [], note)
    assert text.splitlines() == ["0 events", note]
    code, result, _ = program("get", "event", "1")
    assert (code, result["error"]["message"]) == (EXIT_REFUSED, note)
    assert program("list", "tags")[1]["note"] is None


def test_get_shows_a_record(program: Program) -> None:
    code, result, _ = program("get", "tag", "SPEED")
    assert (code, result["record"]["address"]) == (EXIT_OK, "DS7")


@pytest.mark.parametrize(
    ("editor", "command"), REFUSED, ids=[f"{e.product}-{c}" for e, c in REFUSED]
)
def test_other_commands_refuse_the_program(tmp_path: Path, editor: Editor, command: str) -> None:
    program = Program(tmp_path, editor)
    program("pull", "DIR")
    write_screens(program.workspace.with_name("pumps.eap9"), [])
    before = json.dumps(program.db.tables)
    code, result, _ = program(*COMMANDS[command])
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "program")
    assert result["error"]["message"] == (
        f"plant{editor.suffix} is open in {editor.full_name}, and pycmore {command} works only in "
        "C-more 9.03. "
        f"In {editor.product}, these commands work: {WORKING[editor]}."
    )
    assert (program.system.posted, program.db.writes) == ([], [])
    assert json.dumps(program.db.tables) == before


@pytest.mark.parametrize("command", [["pull", "DIR"], ["pull", "DIR", "--force"], ["diff", "DIR"]])
def test_a_workspace_of_another_program_is_refused(tmp_path: Path, command: list[str]) -> None:
    assert Program(tmp_path, EA9)("pull", "DIR")[0] == EXIT_OK
    files = {p: p.read_bytes() for p in (tmp_path / "ws").rglob("*") if p.is_file()}
    code, result, _ = Program(tmp_path, MICRO)(*command)
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "other_program")
    assert result["error"]["message"].endswith(
        "was pulled from plant.eap9 in C-more EA9, but plant.mgp is open in C-more Micro. A "
        "workspace is for one program. Pull this project into another folder."
    )
    assert {p: p.read_bytes() for p in files} == files


def test_a_writer_refuses_the_workspace_of_the_other_program(tmp_path: Path) -> None:
    for editor in (EA9, MICRO):
        program = Program(tmp_path / editor.key, editor)
        program("pull", "DIR")
        own = editor == MICRO
        (plc,) = target_project(program.workspace, tmp_path / "new", micro=own).plcs
        assert plc.name == "DEV001"
        file, other = (".eap9", "write_micro") if own else (".mgp", "write_ea9")
        with pytest.raises(ValueError, match=f"cannot import the {file} file .* Use {other} for"):
            target_project(program.workspace, tmp_path / "new", micro=not own)


def type_change(tmp_path: Path, editor: Editor) -> tuple[Program, dict[str, Any]]:
    """Return a program whose workspace changes the type of the tag BIT, and the row of BIT."""
    program = Program(tmp_path, editor)
    bit = _tag(editor.user_tag_ids.start + 500, 1, "BIT", 0)
    program.db.tables["Tag"].append(bit)
    program("pull", "DIR")
    path = program.workspace / "tags.csv"
    tags = {**read_tags_csv(path), "BIT": Tag("BIT", TagDataType.SIGNED_INT_16)}
    path.write_bytes(format_tags_csv(tags).encode("cp1252"))
    return program, bit


@pytest.mark.parametrize("used", [True, False], ids=["used", "unused"])
@pytest.mark.parametrize("editor", EDITORS.values(), ids=lambda e: e.product)
def test_push_counts_the_uses_before_it_changes_a_data_type(
    tmp_path: Path, editor: Editor, used: bool
) -> None:
    """`Tag.Ref` of BIT is 0. With *used*, a screen that was imported since the count uses it."""
    program, bit = type_change(tmp_path, editor)
    program.db.object_uses = [bit["TagID"]] if used else []

    code, result, text = program("push", "DIR", "--dry-run")
    assert code == EXIT_OK, result
    assert "Before it writes, push has C-more count again" in text
    code, result, text = program("diff", "DIR")
    assert (code, result["push_counts_uses"], result["push_refusal"]) == (EXIT_OK, True, None)
    assert "Before it writes, push has C-more count again" in text
    assert program.system.posted == []

    program.system.dialog_opens = False
    code, result, _ = program("push", "DIR")
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "tag_name_database")
    assert program.db.writes == []

    program.system.dialog_opens = True
    code, result, text = program("push", "DIR")
    if used:
        assert (code, result["error"]["code"]) == (EXIT_REFUSED, "invalid")
        assert "Tag 'BIT': its data type changes" in result["error"]["details"][0]
        # `Program` runs each command twice. The second push sees the count at once.
        assert "so C-more can ask you to save the project" in text
        assert program.db.writes == []
    else:
        assert code == EXIT_OK, result
        # `Program` runs each command twice, and the second push finds nothing to do.
        assert len(program.db.writes) == 1
        assert program.db.tables["Tag"][-1]["DataType"] == 1


@pytest.mark.parametrize("editor", [CM5, MICRO], ids=lambda e: e.product)
def test_push_changes_no_data_type_if_a_use_appears_before_the_write(
    tmp_path: Path, editor: Editor
) -> None:
    program, bit = type_change(tmp_path, editor)
    program.db.before_write = lambda: bit.update(Ref=1)
    code, result, _ = program("push", "DIR")
    assert (code, result["error"]["code"]) in [
        (EXIT_REFUSED, "changed_since_pull"),
        (EXIT_REFUSED, "invalid"),  # `Program` runs each command twice.
    ]
    assert program.db.tables["Tag"][-1]["DataType"] == 0


@pytest.mark.parametrize("editor", [CM5, MICRO], ids=lambda e: e.product)
def test_ctrl_c_during_the_count_names_the_open_dialog(tmp_path: Path, editor: Editor) -> None:
    program, _ = type_change(tmp_path, editor)

    def stop() -> None:
        raise KeyboardInterrupt

    program.system.on_ok = stop
    code, result, _ = program("push", "DIR")
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "interrupted")
    assert "It wrote nothing" in result["error"]["message"]
    assert "If C-more shows its Tag Name Database, close it." in result["error"]["message"]
    assert program.db.writes == []


def test_push_refuses_a_workspace_of_another_program(tmp_path: Path) -> None:
    Program(tmp_path, MICRO)("pull", "DIR")
    cm5 = Program(tmp_path, CM5)
    code, result, _ = cm5("push", "DIR")
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "other_program")
    assert cm5.db.writes == []


def test_push_from_an_ea9_workspace_goes_to_ea9_also_beside_other_programs(tmp_path: Path) -> None:
    ea9 = Program(tmp_path, EA9)
    ea9("pull", "DIR")
    path = ea9.workspace / "messages.json"
    path.write_text(
        path.read_text("utf-8")
        .replace("Full", "Empty")
        .replace('"text_size": 0', '"text_size": 12'),
        "utf-8",
    )
    ea9.system = Beside(tmp_path / "ea9", EA9, CM5, MICRO)
    for command, text in (("push", "Empty"), ("undo", "Full")):
        out = io.StringIO()
        env = Env(system=lambda: ea9.system, database=ea9.db, out=out)
        assert main([command, str(ea9.workspace), "--json"], env) == EXIT_OK, out.getvalue()
        assert json.loads(out.getvalue())["target"]["program"] == "ea9"
        assert ea9.db.tables["Message"][0]["String1"] == text


def test_a_workspace_that_names_no_program_is_for_cm5(tmp_path: Path) -> None:
    cm5 = Program(tmp_path, CM5)
    cm5("pull", "DIR")
    path = cm5.workspace / ".pycmore/base.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data.pop("program") == "cm5"
    path.write_text(json.dumps(data), encoding="utf-8")
    assert read_base(cm5.workspace).editor == CM5
    assert cm5("diff", "DIR")[0] == EXIT_OK
    path.write_text(json.dumps({**data, "program": "ea12"}), encoding="utf-8")
    with pytest.raises(WorkspaceError, match="does not know the program 'ea12'"):
        read_base(cm5.workspace)


def test_the_list_names_each_program(tmp_path: Path) -> None:
    editors = {42: CM5, 43: EA9, 44: MICRO, 45: MICRO, 46: EA9}

    class Several(ProgramSystem):
        """Three programs with a project, a hidden C-more Micro and an EA9 editor that hangs."""

        def windows(self, pid: int) -> list[Window]:
            if pid == 45:
                return []
            title = None
            if pid != 46:
                title = f"{editors[pid].open_title} - [p{pid} - #1 Main]"
            return [replace(MAIN, hwnd=pid, title=title)]

        def exe_path(self, pid: int) -> Path | None:
            return editors[pid].exe

        def file_version(self, path: Path) -> tuple[int, int, int, int] | None:
            return next((*e.version, 0, 0) for e in editors.values() if e.exe == path)

    program = Program(tmp_path, CM5)
    program.system = Several(tmp_path, CM5)
    program.system.pids = [42, 43, 44, 45]
    code, result, _ = program("status")
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "no_target")
    assert result["error"]["message"] == (
        "More than one C-more runs. Pick one with --hwnd or --pid."
    )
    assert result["error"]["details"] == [
        "C-more pid 42, window 0x2a: p42",
        "C-more EA9 pid 43, window 0x2b: p43",
        "C-more Micro pid 44, window 0x2c: p44",
        "C-more Micro pid 45: no main window on this desktop",
    ]
    program.system.pids.append(46)
    _, result, _ = program("status")
    assert result["error"]["message"].startswith("C-more EA9 pid 46 does not answer.")
    assert result["error"]["details"][-1] == "C-more EA9 pid 46, window 0x2e: does not answer"


class Beside(ProgramSystem):
    """A project in *editor*, with the pid 42, and one in each of *others*, with the next pids.

    If *silent*, the others do not answer.
    """

    def __init__(self, temp: Path, editor: Editor, *others: Editor, silent: bool = False) -> None:
        super().__init__(temp, editor)
        self.others = {43 + n: other for n, other in enumerate(others)}
        self.silent = silent
        self.pids = [42, *self.others]

    def windows(self, pid: int) -> list[Window]:
        if pid not in self.others:
            return super().windows(pid)
        title = f"{self.others[pid].open_title} - [other - #1 Main]"
        return [replace(MAIN, hwnd=pid, title=None if self.silent else title)]

    def exe_path(self, pid: int) -> Path | None:
        return self.others.get(pid, self.editor).exe

    def file_version(self, path: Path) -> tuple[int, int, int, int] | None:
        return next((*e.version, 0, 0) for e in EDITORS.values() if e.exe == path)


@pytest.mark.parametrize("silent", [False, True])
@pytest.mark.parametrize("command", COMMANDS)
def test_a_command_ignores_the_programs_in_which_it_does_not_work(
    tmp_path: Path, command: str, silent: bool
) -> None:
    program = Program(tmp_path, CM5)
    program("pull", "DIR")
    write_screens(tmp_path / "pumps.eap9", [])
    if command == "undo":
        path = program.workspace / "messages.json"
        path.write_text(
            path.read_text(encoding="utf-8").replace("Tank level low", "Empty"), "utf-8"
        )
        assert program("push", "DIR")[2].startswith("Wrote to")
    options = [] if command == "screenshot" else ["--dry-run"]
    alone = program(*COMMANDS[command], *options)[1]
    assert alone.get("error", {}).get("code") != "no_target"
    program.system = Beside(tmp_path / "cm5", CM5, EA9, MICRO, silent=silent)
    assert program(*COMMANDS[command], *options)[1] == alone
    # The user has to choose between two windows of C-more 9.03.
    program.system = Beside(tmp_path / "cm5", CM5, EA9, CM5)
    _, result, _ = program(*COMMANDS[command], *options)
    assert result["error"]["message"].startswith("More than one C-more runs.")


def test_add_screens_looks_only_at_the_program_of_the_workspace(tmp_path: Path) -> None:
    program = Program(tmp_path, EA9)
    program("pull", "DIR")
    write_screens(tmp_path / "pumps.eap9", [])
    program.system = Beside(tmp_path / "ea9", EA9, MICRO, CM5)
    code, result, _ = program(*COMMANDS["add-screens"])
    assert (code, result["target"]["pid"]) == (EXIT_OK, 42), result


@pytest.mark.parametrize("editor", EDITORS.values(), ids=lambda e: e.product)
def test_pull_and_diff_look_only_at_the_program_of_the_workspace(
    tmp_path: Path, editor: Editor
) -> None:
    program = Program(tmp_path, editor)
    program.system = Beside(
        tmp_path / editor.key, editor, *(e for e in EDITORS.values() if e != editor)
    )
    listed = "More than one C-more runs. Pick one with --hwnd or --pid."
    # There is no workspace yet, so any of the programs can be meant.
    assert program("pull", "DIR")[1]["error"]["message"] == listed
    assert program("pull", "DIR", "--pid", "42")[0] == EXIT_OK
    for command in ("pull", "diff"):
        code, result, _ = program(command, "DIR")
        assert (code, result["target"]["pid"]) == (EXIT_OK, 42), result
    for command in (["status"], ["list", "tags"], ["get", "tag", "RUN CMD"]):
        assert program(*command)[1]["error"]["message"] == listed


def test_an_invisible_color_of_a_9_03_project_can_be_pushed(tmp_path: Path) -> None:
    """All colors of the changed records have an ARGB number from 0 to 127."""
    program = Program(tmp_path, CM5)
    rows = program.db.tables
    rows["Message"] = [_message(77, "Full", TextForeColor=0, TextBackColor=0)]
    for action in rows["AlarmActionAlarm"]:
        action |= {"AlarmTextColor": 0, "AlarmBackColor": 127}
    program("pull", "DIR")
    messages, events = (program.workspace / f"{kind}.json" for kind in ("messages", "events"))
    messages.write_text(
        messages.read_text(encoding="utf-8").replace("Full", "Empty"), encoding="utf-8"
    )
    text = events.read_text(encoding="utf-8")
    name = read_workspace(program.workspace).events[0].name
    events.write_text(text.replace(f'"{name}"', '"Renamed"', 1), encoding="utf-8")
    for command in ("diff", "push"):
        out = io.StringIO()
        env = Env(system=lambda: program.system, database=program.db, out=out)
        code = main([command, str(program.workspace), "--json"], env)
        result = json.loads(out.getvalue())
        assert code == EXIT_OK, result
        assert [c["kind"] for c in result["changes"]] == ["message", "event"]
    assert program.db.tables["Message"][0]["TextForeColor"] == 0


def test_add_nicknames_names_the_next_step_that_works(program: Program) -> None:
    program("pull", "DIR")
    path = program.workspace.with_name("nick.csv")
    path.write_text(
        "Address,Data Type,Nickname,Initial Value,Retentive,Address Comment\n"
        'C2,BIT,"STOP CMD",0,No,""\n',
        encoding="utf-8",
    )
    out = io.StringIO()
    env = Env(system=lambda: program.system, database=program.db, out=out)
    assert main(["add-nicknames", str(path), str(program.workspace)], env) == EXIT_OK
    assert out.getvalue().endswith(
        f"Run pycmore diff {program.workspace} to see what push would change.\n"
    )


@pytest.mark.parametrize("version", [(6, 79, 0, 0), None])
def test_another_version_is_refused(
    tmp_path: Path, version: tuple[int, int, int, int] | None
) -> None:
    program = Program(tmp_path, EA9)
    program.system.version = version
    code, result, _ = program("pull", "DIR")
    assert code == EXIT_CMORE
    assert result["error"]["message"].endswith("pycmore works only with C-more EA9 6.80.")


def test_a_window_of_ea1_pgm_that_nobody_answers_is_not_busy(tmp_path: Path) -> None:
    window = Window(0x77, "Internet Explorer_Hidden", "", 0, True)
    for editor, busy in ((MICRO, False), (EA9, True)):
        program = Program(tmp_path, editor)
        program.system.extra = [window]
        assert bool(program("status")[1]["busy"]) is busy


@pytest.mark.parametrize(
    ("command", "editors"), [(40396, [MICRO]), (40397, [CM5, EA9]), (40438, [CM5, EA9])]
)
def test_a_program_gets_only_its_own_command(
    tmp_path: Path, command: int, editors: list[Editor]
) -> None:
    for editor in editors:
        system = ProgramSystem(tmp_path, editor)
        with pytest.raises(ValueError, match=f"never sends the command {command}"):
            send_command(system, select_target(system), command)
        assert system.posted == []


# ---------------------------------------------------------------------------- the data


def test_the_file_and_the_version_tell_the_program() -> None:
    assert closest_editor(EA9.exe, (6, 60, 0, 0)) == EA9
    assert closest_editor(CM5.exe, (9, 2, 0, 0)) == CM5
    assert closest_editor(MICRO.exe, None) == MICRO
    assert closest_editor(None, None) == CM5


def test_the_titles_of_the_programs_differ() -> None:
    for editor in EDITORS.values():
        for other in EDITORS.values():
            for title in (other.title, f"{other.open_title} - [a - #1 Main]"):
                assert editor.shows(title) == (editor == other), (editor.name, title)


def test_a_color_outside_the_palette_raises() -> None:
    assert EA9.color(24) == YELLOW
    assert CM5.color(-1) == WHITE
    for number in (-1, 128):
        with pytest.raises(ValueError, match="is not in the palette of C-more Micro"):
            MICRO.color(number)


def test_the_queries_leave_out_what_a_program_does_not_have() -> None:
    assert "[Text32]" in queries(CM5)["AlarmActionAlarm"]
    assert "[Text9], [Log]" in queries(EA9)["AlarmActionAlarm"]
    assert set(queries(CM5)) - set(queries(MICRO)) == {"Alarm", "AlarmEventTag", "AlarmActionAlarm"}


def test_the_largest_tag_number_leaves_out_the_system_tags() -> None:
    for editor in OTHERS:
        db = FakeDatabase(tables(editor))
        project = project_from_tables(read_tables(db, editor), editor)
        assert project.max_tag_id == 30000
        assert [name for name, row in project.tag_rows.items() if row.system] == ["SYS"]


@pytest.mark.parametrize("editor", EDITORS.values(), ids=EDITORS)
def test_push_numbers_the_first_tag_of_a_project(tmp_path: Path, editor: Editor) -> None:
    """tests/test_first_tag_live.py compares this number with the one of the program's import."""

    number = 656 if editor == CM5 else editor.user_tag_ids.stop
    program = Program(tmp_path, editor)
    program.db.tables["Tag"] = [_tag(number, 1, "SYS", 0)]
    assert program("pull", "DIR")[0] == EXIT_OK
    (program.workspace / "tags.csv").write_bytes(
        format_tags_csv([Tag("FIRST", "Discrete"), Tag("SECOND", "Discrete")]).encode("cp1252")
    )
    code, text = program.run("push", "DIR")
    assert code == EXIT_OK, text
    numbers = {row["TagName"]: row["TagID"] for row in program.db.tables["Tag"]}
    assert (numbers["FIRST"], numbers["SECOND"]) == (*editor.user_tag_ids[:2],)


@pytest.mark.skipif(sys.platform != "win32", reason="needs the Jet driver of Windows")
def test_an_ea9_database_gives_what_the_editor_exports(tmp_path: Path) -> None:
    """The EA9 editor 6.80 exported the files of EA9_FILES from this project."""
    path = tmp_path / "tables.eap9"
    ea9_tables.write_project(path)
    with tag_database(parse_project(path.read_bytes()).sections[ea9_tables.DATABASE]) as db:
        project = read_project(db, EA9)
    assert list(project.tags.values()) == ea9_tables.TAGS
    assert project.tags == read_tags_csv(EA9_FILES / "tags.CSV")
    assert project.events == read_events_xls(EA9_FILES / "events-simple.XLS")
    assert project.events == {1: ea9_tables.EVENT}
    assert project.messages == read_messages_xls(EA9_FILES / "messages.XLS")
    assert project.messages == {5: ea9_tables.MESSAGE_READ}
    assert project.skipped == {"tags": {}, "messages": {}, "events": {}}


@pytest.mark.skipif(sys.platform != "win32", reason="needs the Jet driver of Windows")
def test_a_micro_database_gives_what_ea1_pgm_exports(tmp_path: Path) -> None:
    """`micro_tables.write_project` makes the project, and EA1-PGM 4.51 exported tags.CSV from it."""
    path = tmp_path / "tables.mgp"
    micro_tables.write_project(path)
    section = parse_project(path.read_bytes(), MICRO_FILE).sections[micro_tables.DATABASE]
    with tag_database(section) as db:
        project = read_project(db, MICRO)
    assert project.tags == read_tags_csv(TABLES / "tags.CSV")
    assert project.skipped == {"tags": {}, "messages": {}, "events": {}}
    first, *_, last = micro_tables.MESSAGES
    message = project.messages[7]
    assert message.text_color == MICRO.color(first[1]) == Color(49, 48, 49)
    assert (message.back_color, message.text_size) == (MICRO.color(first[3]), first[6])
    assert message.texts == tuple(first[12:])
    assert project.messages[255].texts[0] == last[12]


def test_an_error_names_the_program_in_which_to_open_a_project(program: Program) -> None:
    title = program.system.editor.open_title
    program.system.main = replace(program.system.main, title=title)
    code, result, _ = program(*COMMANDS["screenshot"])
    assert code == EXIT_CMORE
    assert "Open a project in C-more 9.03 first." in result["error"]["message"]
