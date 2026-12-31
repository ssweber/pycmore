"""Tests of `pycmore pull`, `diff` and `push` with `--alarms`, on a file that EA1-PGM 4.51 saved.

`tests/test_micro_alarm_file.py` tests the function that writes the file, and `tests/test_micro_alarms_live.py` opens
such a file in EA1-PGM.
"""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import sys
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from pycmore import Device, cli
from pycmore.cli import (
    EXIT_CMORE,
    EXIT_OK,
    EXIT_PARTIAL,
    EXIT_REFUSED,
    EXIT_USAGE,
    Env,
    main,
)
from pycmore.ea9 import _alarm_file, project
from pycmore.live import _edits
from pycmore.live._alarms import (
    ALARM_BASE_FILE,
    format_alarms_json,
    read_alarm_base,
    read_alarms_json,
)
from pycmore.live._editors import MICRO
from pycmore.live._workspace import ALARMS_FILE, WorkspaceError
from pycmore.screens import MicroAlarm, read_micro, when
from pycmore.tags import Plc

from .test_cli_programs import Program
from .test_edits import Edits
from .test_micro_alarm_file import (
    OLD,
    SAVED,
    TITLE,
    Programs,
    _record,
    _two_tags,
    _with_records,
)

FIRST = "20261217T093000Z"


# ---------------------------------------------------------------------------- alarms.json


def test_alarms_json_has_one_alarm_on_each_line(tmp_path: Path) -> None:
    alarms = [
        MicroAlarm("Pump fault", when("PUMP_FAULT", "==", 1)),
        MicroAlarm(
            'Tank "2" zu voll: 95 °C',
            when("LEVEL", ">=", Decimal("9.50")),
            backlight=("red", "normal"),
            beep=True,
            led="F1",
        ),
    ]
    content = format_alarms_json(alarms)
    assert content.decode("utf-8").splitlines() == [
        "{",
        '  "format": "pycmore.alarms",',
        '  "version": 1,',
        '  "alarms": [',
        '    {"text": "Pump fault", "condition": ["PUMP_FAULT", "==", 1]},',
        '    {"text": "Tank \\"2\\" zu voll: 95 °C", "condition": ["LEVEL", ">=", 9.50], '
        '"backlight": ["red", "normal"], "beep": true, "led": "F1"}',
        "  ]",
        "}",
    ]
    (tmp_path / ALARMS_FILE).write_bytes(content)
    assert read_alarms_json(tmp_path) == alarms
    assert format_alarms_json(read_alarms_json(tmp_path)) == content


def test_the_example_of_the_guide_is_valid(tmp_path: Path) -> None:
    page = Path(__file__).parents[1] / "docs" / "guides" / "screens-micro.md"
    (text,) = re.findall(r"^```json\n(.*?)^```$", page.read_text(encoding="utf-8"), re.M | re.S)
    (tmp_path / ALARMS_FILE).write_text(text, encoding="utf-8")
    alarms = read_alarms_json(tmp_path)
    assert len(alarms) == 2 and format_alarms_json(alarms).decode("utf-8") == text


@pytest.mark.parametrize("alarms", [[], OLD], ids=["none", "every setting"])
def test_a_write_and_a_read_give_the_same_alarms(tmp_path: Path, alarms: list[MicroAlarm]) -> None:
    (tmp_path / ALARMS_FILE).write_bytes(format_alarms_json(alarms))
    assert read_alarms_json(tmp_path) == [*alarms]


def test_alarms_json_names_every_problem(tmp_path: Path) -> None:
    records = [
        "Pump",
        {"text": "A", "condition": ["BIT", "==", 1], "color": "red"},
        {"text": "B"},
        {"text": "C", "condition": ["BIT", "=="]},
    ]
    document = {"format": "pycmore.alarms", "version": 1, "alarms": records}
    (tmp_path / ALARMS_FILE).write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(WorkspaceError) as caught:
        read_alarms_json(tmp_path)
    problems = caught.value.problems
    assert [text.partition("alarm ")[2][0] for text in problems] == ["1", "2", "3", "4"]
    assert "'color'" in problems[1] and '["TANK LEVEL", ">=", 90]' in problems[2]


# ---------------------------------------------------------------------------- the commands


class Alarms:
    """Runs the command on the file line3.mgp and the workspace `plant`, with a clock that a test can move."""

    def __init__(self, folder: Path) -> None:
        self.file = folder / "line3.mgp"
        self.file.write_bytes(SAVED.read_bytes())
        self.workspace = folder / "plant"
        self.system = Programs(folder / "temp")
        self.now = datetime(2026, 12, 17, 9, 30, 0, tzinfo=UTC)

    def text(self, command: str, *argv: str) -> tuple[int, list[str]]:
        out = io.StringIO()
        # No database: a command that opened one would fail.
        env = Env(system=lambda: self.system, database=None, out=out, now=lambda: self.now)
        return main([command, str(self.workspace), *argv], env), out.getvalue().splitlines()

    def __call__(self, command: str, *argv: str) -> tuple[int, dict[str, Any]]:
        code, lines = self.text(command, *argv, "--json")
        return code, json.loads("\n".join(lines))

    def error(self, command: str, *argv: str) -> tuple[int, str, str]:
        code, result = self(command, *argv)
        error = result["error"]
        return code, error["code"], "\n".join([error["message"], *error["details"]])

    def edit(self, alarms: list[MicroAlarm]) -> None:
        (self.workspace / ALARMS_FILE).write_bytes(format_alarms_json(alarms))

    def files(self) -> dict[Path, bytes]:
        return {p: p.read_bytes() for p in self.file.parent.rglob("*") if p.is_file()}


NEW = [replace(OLD[0], text="Pump 1 fault"), *OLD[1:]]


@pytest.fixture
def bare(tmp_path: Path) -> Alarms:
    if sys.platform != "win32":
        pytest.skip("The tags need Jet.")
    return Alarms(tmp_path)


@pytest.fixture
def run(bare: Alarms) -> Alarms:
    code, result = bare("pull", "--alarms", str(bare.file))
    assert code == EXIT_OK, result
    return bare


def test_pull_writes_only_the_alarms(bare: Alarms) -> None:
    code, lines = bare.text("pull", "--alarms", str(bare.file))
    assert (code, lines) == (
        EXIT_OK,
        [f"Pulled the alarms of line3.mgp into {bare.workspace}:", f"  {len(OLD)} alarms"],
    )
    assert {p.relative_to(bare.workspace) for p in bare.workspace.rglob("*") if p.is_file()} == {
        Path(ALARMS_FILE),
        ALARM_BASE_FILE,
    }
    assert read_alarms_json(bare.workspace) == [*OLD]
    assert bare.file.read_bytes() == SAVED.read_bytes()


def test_diff_and_push_agree_about_another_spelling(bare: Alarms) -> None:
    _with_records(bare.file, _record(bare.file, "FAULT BIT", b"Trip", led=4))
    assert bare("pull", "--alarms", str(bare.file))[0] == EXIT_OK
    bare.edit([MicroAlarm("Trip", when("FAULT BIT", "!=", 0))])
    before = bare.file.read_bytes()
    _, result = bare("diff", "--alarms")
    assert (result["counts"]["alarms"]["unchanged"], result["changes"]) == (1, [])
    code, lines = bare.text("push", "--alarms")
    assert (code, lines[0][:15], bare.file.read_bytes()) == (EXIT_OK, "Nothing to push", before)


def test_pull_diff_and_push(run: Alarms) -> None:
    run.edit(NEW)
    code, lines = run.text("diff", "--alarms")
    assert (code, lines) == (
        EXIT_OK,
        [
            f"alarms: 0 to add, 1 to update, 0 to remove, {len(OLD) - 1} unchanged",
            "  ~ alarm 1",
            f'      text: {json.dumps(OLD[0].text)} -> "Pump 1 fault"',
        ],
    )
    copy = run.file.with_name("line3-old.mgp")
    code, lines = run.text("push", "--alarms")
    assert (code, lines) == (
        EXIT_OK,
        [
            "Wrote to line3.mgp: 1 alarm updated.",
            f"Copy of the file from before: {copy}",
            f"To take the push back, close C-more Micro, rename {run.file} to another name, then rename {copy} to "
            "line3.mgp. You then lose what you saved in the project after the push.",
            "Open the project in C-more Micro and check the alarms under Setup > Alarm Control Setup.",
        ],
    )
    assert copy.read_bytes() == SAVED.read_bytes()
    assert list(read_micro(run.file).alarms) == NEW
    # A second push needs no pull, and one without a change writes nothing.
    before = run.files()
    code, lines = run.text("push", "--alarms")
    assert (code, lines) == (
        EXIT_OK,
        ["Nothing to push: line3.mgp holds every alarm of the workspace."],
    )
    assert run.files() == before
    run.edit(NEW[1:])
    code, result = run("push", "--alarms")
    assert (code, result["counts"]["alarms"]["remove"]) == (EXIT_OK, 1)
    assert result["backup"] == str(run.file.with_name("line3-old2.mgp"))
    assert list(read_micro(run.file).alarms) == NEW[1:]


def test_the_way_back_works(run: Alarms) -> None:
    """Do what the output of `push --alarms` says, and get the edits back from the backup. `undo` stays silent."""
    run.edit(NEW)
    code, result = run("push", "--alarms")
    assert code == EXIT_OK
    assert "undo does not cover push --alarms" in run.error("undo")[2]
    run.file.rename(run.file.with_name("line3 with the push.mgp"))
    Path(result["backup"]).rename(run.file)
    assert "--alarms" not in run.error("undo")[2]
    code, name, message = run.error("push", "--alarms")
    assert (code, name) == (EXIT_REFUSED, "changed_since_pull")
    code, result = run("pull", "--alarms")
    assert (code, result["edits_backup"]["records"]) == (EXIT_OK, {"alarms": ["1"]})
    assert read_alarms_json(run.workspace) == [*OLD]
    code, lines = run.text("restore")
    assert code == EXIT_OK and any(f"pycmore diff {run.workspace} --alarms" in x for x in lines)
    assert read_alarms_json(run.workspace) == NEW
    assert run("push", "--alarms")[0] == EXIT_OK
    assert list(read_micro(run.file).alarms) == NEW


def test_diff_shows_added_moved_and_removed_alarms(run: Alarms) -> None:
    added = MicroAlarm("New one", OLD[0].condition, beep=True)
    run.edit([OLD[1], added, *OLD[2:]])
    _, result = run("diff", "--alarms")
    counts = result["counts"]["alarms"]
    assert counts["add"] == counts["remove"] == 1 and counts["unchanged"] == len(OLD) - 1
    assert {(c["kind"], c["action"], c["key"]) for c in result["changes"]} == {
        ("alarm", "remove", "1"),
        ("alarm", "add", "2"),
    }


@pytest.mark.parametrize("options", [[], ["--dry-run"]])
def test_push_refuses_while_c_more_micro_is_open(run: Alarms, options: list[str]) -> None:
    run.edit(NEW)
    run.system.shown[7] = (MICRO_EXE, [TITLE])
    before = run.files()
    code, name, message = run.error("push", "--alarms", *options)
    assert (code, name, run.files()) == (EXIT_CMORE, "cmore_open", before)
    assert "Save your project there, close C-more Micro and run the command again." in message


@pytest.mark.parametrize("blind", [False, True])
def test_pull_and_diff_say_when_the_file_was_saved_if_c_more_micro_can_be_open(
    run: Alarms, blind: bool
) -> None:
    saved = datetime(2026, 12, 17, 8, 5, 9).timestamp()  # In the time zone of this computer.
    os.utime(run.file, (saved, saved))
    assert run("pull", "--alarms")[1]["warnings"] == run("diff", "--alarms")[1]["warnings"] == []
    run.system.shown[7] = (MICRO_EXE, [TITLE])
    run.system.blind = blind
    start = (
        "pycmore could not find out whether C-more Micro is open. line3.mgp"
        if blind
        else "C-more Micro is open, and line3.mgp"
    )
    note = (
        f"{start} was last saved on 2026-12-17 at 08:05:09. Alarms changed in C-more Micro since "
        "then are not in it."
    )
    for command in ("pull", "diff"):
        code, result = run(command, "--alarms")
        assert (code, result["warnings"]) == (EXIT_OK, [note]), command
        assert run.text(command, "--alarms")[1][-1] == note
    # The note also stands below the reason why a push would refuse.
    other = [replace(OLD[0], text="Changed in C-more"), *OLD[1:]]
    run.file.write_bytes(_alarm_file.read_alarm_file(run.file).with_alarms(other)[0])
    os.utime(run.file, (saved, saved))
    code, lines = run.text("diff", "--alarms")
    assert (code, lines[-1]) == (EXIT_OK, note) and "changed since the pull" in lines[-2]


def test_the_note_stands_beside_an_alarm_whose_tag_is_not_saved_yet(run: Alarms) -> None:
    run.edit([MicroAlarm("New", when("NEW TAG", "==", 1))])
    run.system.shown[7] = (MICRO_EXE, [TITLE])
    code, lines = run.text("diff", "--alarms")
    text = "\n".join(lines)
    assert code == EXIT_REFUSED and "no tag with that name" in text
    assert "line3.mgp was last saved on " in text


def test_a_save_during_the_read(run: Alarms, monkeypatch: pytest.MonkeyPatch) -> None:
    """The note has the time before the read, and an error about half a file says what to do."""
    early, late = (datetime(2026, 12, 17, hour).timestamp() for hour in (8, 9))
    os.utime(run.file, (early, early))
    run.system.shown[7] = (MICRO_EXE, [TITLE])
    read, half = _alarm_file.read_alarm_file, run.file.read_bytes()[:5000]

    def save_and_read(path: Path) -> _alarm_file.AlarmFile:
        os.utime(path, (late, late))
        return read(path)

    monkeypatch.setattr(_alarm_file, "read_alarm_file", save_and_read)
    (note,) = run("pull", "--alarms")[1]["warnings"]
    assert "on 2026-12-17 at 08:00:00." in note
    run.file.write_bytes(half)
    code, name, message = run.error("pull", "--alarms")
    assert (code, name) == (EXIT_REFUSED, "file")
    assert message.endswith("If C-more Micro is saving the file just now, run the command again.")


MICRO_EXE = Path("C:/Program Files (x86)/AutomationDirect/C-more/EA1-PGM.exe")


def test_push_looks_again_just_before_the_write(run: Alarms) -> None:
    run.edit(NEW)
    before = run.files()
    run.system.looks = 0

    def open_it(number: int) -> None:
        if number == 2:
            run.system.shown[7] = (MICRO_EXE, [TITLE])

    run.system.before_look = open_it
    code, name, _ = run.error("push", "--alarms")
    assert (code, name, run.files()) == (EXIT_CMORE, "cmore_open", before)


def test_push_refuses_if_the_alarms_in_the_file_changed(run: Alarms) -> None:
    other = [replace(OLD[0], text="Changed in C-more"), *OLD[1:]]
    run.file.write_bytes(_alarm_file.read_alarm_file(run.file).with_alarms(other)[0])
    run.edit(NEW)
    before = run.files()
    code, result = run("diff", "--alarms")
    assert (code, result["push_refusal"]["code"]) == (EXIT_OK, "changed_since_pull")
    code, name, message = run.error("push", "--alarms")
    assert (code, name, run.files()) == (EXIT_REFUSED, "changed_since_pull", before)
    # What the message says works.
    assert f"pycmore pull {run.workspace} --alarms --force" in message
    assert run.error("pull", "--alarms")[1] == "edited"
    code, result = run("pull", "--alarms", "--force")
    assert (code, result["edits_backup"]["records"]) == (EXIT_OK, {"alarms": ["1"]})
    run.edit(NEW)
    assert run("push", "--alarms")[0] == EXIT_OK


def test_a_change_in_the_file_besides_the_alarms_stays(run: Alarms) -> None:
    """The user can change a screen and save between the pull and the push."""
    data = bytearray(run.file.read_bytes())
    file = _alarm_file.parse_container(bytes(data), _alarm_file.MICRO)
    sections = list(file.sections)
    place = next(n for n, each in enumerate(sections) if n > 4 and each)
    sections[place] = bytes(sections[place] or b"") + b"\0\0"
    run.file.write_bytes(
        _alarm_file.format_container(replace(file, sections=tuple(sections)), _alarm_file.MICRO)
    )
    run.edit(NEW)
    code, result = run("push", "--alarms")
    assert code == EXIT_OK, result
    after = _alarm_file.parse_container(run.file.read_bytes(), _alarm_file.MICRO)
    assert after.sections[place] == sections[place]


def test_push_names_every_alarm_that_is_not_valid(run: Alarms) -> None:
    run.edit(
        [
            replace(OLD[0], text="x" * 129),
            MicroAlarm("Bad tag", when("NO SUCH TAG", "==", 1)),
            *OLD[2:],
        ]
    )
    before = run.files()
    for command in ("diff", "push"):
        code, name, message = run.error(command, "--alarms")
        assert (code, name) == (EXIT_REFUSED, "invalid")
        assert "Alarm 1" in message and "Alarm 2" in message
    assert run.error("push", "--alarms", "--dry-run")[:2] == (EXIT_REFUSED, "invalid")
    assert run.files() == before


@pytest.mark.parametrize(
    "record",
    [
        {"text": 5, "condition": ["C-1", "==", 1]},
        {"text": "A", "condition": [["B"], "==", 1]},
        {"text": "A", "condition": ["B", None, "x"]},
        {"text": "A", "condition": [None, "==", True]},
        {"text": None, "condition": [1, 2, 3], "backlight": 5, "beep": "x", "led": ["F1"]},
        {"text": "A", "condition": [OLD[0].condition.tag, "==", 1], "backlight": [["red"], None]},
        {"text": "A", "condition": [OLD[0].condition.tag, "==", 1], "led": {"a": 1.5}},
    ],
)
def test_a_wrong_value_in_alarms_json_is_a_problem_and_no_crash(run: Alarms, record: Any) -> None:
    document = {"format": "pycmore.alarms", "version": 1, "alarms": [record]}
    (run.workspace / ALARMS_FILE).write_text(json.dumps(document), encoding="utf-8")
    before = run.files()
    for command in ("diff", "push"):
        code, name, message = run.error(command, "--alarms")
        assert (code, name) == (EXIT_REFUSED, "invalid"), message
        assert "Alarm 1" in message
    assert run.files() == before


def test_a_dry_run_writes_nothing(run: Alarms) -> None:
    run.edit(NEW)
    before = run.files()
    code, lines = run.text("push", "--alarms", "--dry-run")
    assert (code, lines[-1]) == (EXIT_OK, "This was a dry run, so pycmore wrote nothing.")
    assert run.files() == before


def test_an_alarm_that_pycmore_cannot_read_stops_every_command(bare: Alarms) -> None:
    good = _record(bare.file, str(OLD[0].condition.tag), b"Good")
    _with_records(
        bare.file, good, _record(bare.file, str(OLD[0].condition.tag), b"\xff" * 3, 0, 99)
    )
    if not _alarm_file.read_alarm_file(bare.file).old.problems:
        pytest.fail("The test needs an alarm that pycmore cannot read.")
    before = bare.files()
    code, name, message = bare.error("pull", "--alarms", str(bare.file))
    assert (code, name, bare.files()) == (EXIT_REFUSED, "alarms", before), message


# Names of files


def test_a_moved_file_is_named_once_more(run: Alarms) -> None:
    moved = run.file.with_name("line 3 new.mgp")
    run.file.rename(moved)
    run.edit(NEW)
    for command in ("diff", "push"):
        code, name, message = run.error(command, "--alarms")
        assert (code, name) == (EXIT_REFUSED, "no_file")
        assert f"pycmore {command} {run.workspace} --alarms NEW.mgp" in message
    assert run("push", "--alarms", str(moved))[0] == EXIT_OK
    assert list(read_micro(moved).alarms) == NEW
    base = read_alarm_base(run.workspace)
    assert base is not None and base.file == str(moved)
    assert run("diff", "--alarms")[0] == EXIT_OK


def test_a_push_without_a_change_keeps_the_new_name_too(run: Alarms) -> None:
    moved = run.file.with_name("moved.mgp")
    run.file.rename(moved)
    content = (run.workspace / ALARMS_FILE).read_bytes()
    (run.workspace / ALARMS_FILE).write_bytes(content + b"\n")
    assert run("push", "--alarms", str(moved))[0] == EXIT_OK
    # The pull needs neither the name nor --force.
    assert run("pull", "--alarms")[0] == EXIT_OK


def test_pull_refuses_another_project(run: Alarms) -> None:
    other = run.file.with_name("other.mgp")
    shutil.copy(run.file, other)
    before = run.files()
    code, name, message = run.error("pull", "--alarms", str(other))
    assert (code, name, run.files()) == (EXIT_REFUSED, "other_project", before)
    assert "--force" in message
    assert run("pull", "--alarms", str(other), "--force")[0] == EXIT_OK
    base = read_alarm_base(run.workspace)
    assert base is not None and base.file == str(other)


def test_diff_and_push_refuse_another_file_while_the_old_one_is_there(run: Alarms) -> None:
    other = run.file.with_name("line4.mgp")
    shutil.copy(run.file, other)
    run.edit(NEW)
    before = run.files()
    for command in ("diff", "push"):
        code, name, message = run.error(command, "--alarms", str(other))
        assert (code, name, run.files()) == (EXIT_REFUSED, "other_project", before)
        assert "Pull that project into another folder" in message
        assert "pycmore restore puts them back." in message
    # Another case or a relative path is the same file.
    assert run("push", "--alarms", str(run.file).upper())[0] == EXIT_OK


GUARD = MicroAlarm("Guard open", when("guard_open", "==", 1))


@pytest.mark.parametrize("alarm", [False, True], ids=["no alarm", "an alarm"])
@pytest.mark.parametrize("moved", [False, True], ids=["the same path", "a new path"])
def test_an_alarm_never_goes_onto_another_tag(bare: Alarms, moved: bool, alarm: bool) -> None:
    """Another project has the same names. A hash of the alarms does not show it, also not for a new alarm."""

    def write(path: Path, fault: str, guard: str) -> None:
        alarms = _two_tags(path, fault, guard)
        if not alarm:
            write_micro_alarms_of(path, bare, alarms[:0])

    write(bare.file, "C1", "C50")
    assert bare("pull", "--alarms", str(bare.file))[0] == EXIT_OK
    target = bare.file.with_name("line4.mgp") if moved else bare.file
    bare.file.unlink()
    write(target, "C1", "C2")
    options = ["--alarms", *([str(target)] if moved else [])]
    # Nothing is wrong as long as no alarm uses the tag.
    assert bare("diff", *options)[1]["push_refusal"] is None
    bare.edit([*read_alarms_json(bare.workspace), GUARD])
    before = bare.files()
    code, result = bare("diff", *options)
    assert (code, result["push_refusal"]["code"]) == (EXIT_OK, "changed_since_pull")
    code, name, message = bare.error("push", *options)
    assert (code, name, bare.files()) == (EXIT_REFUSED, "changed_since_pull", before)
    changed = r"GUARD_OPEN was Discrete C50 of DEV001 \(click, .*\), and now it is Discrete C2 of"
    assert re.search(changed, message)
    # What the message says works. After a restore, push cannot see the change, so the pull names it.
    code, result = bare("pull", *options, "--force")
    assert code == EXIT_OK and re.search(
        f"^If you restore the backup.*{changed}", *result["warnings"]
    )
    bare.edit([*read_alarms_json(bare.workspace), GUARD])
    assert bare("push", "--alarms")[0] == EXIT_OK
    assert read_micro(target).alarms[-1].text == "Guard open"


def write_micro_alarms_of(path: Path, run: Alarms, alarms: tuple[MicroAlarm, ...]) -> None:
    path.write_bytes(_alarm_file.read_alarm_file(path).with_alarms(alarms)[0])


def test_an_alarm_can_use_a_tag_that_is_new_since_the_pull(bare: Alarms) -> None:
    _two_tags(bare.file, "C1", "C50")
    assert bare("pull", "--alarms", str(bare.file))[0] == EXIT_OK
    base = bare.workspace / ALARM_BASE_FILE
    data = json.loads(base.read_bytes())
    del data["tags"]["GUARD_OPEN"]
    base.write_text(json.dumps(data), encoding="utf-8")
    bare.edit([*read_alarms_json(bare.workspace), GUARD])
    assert bare("push", "--alarms")[0] == EXIT_OK


def test_a_renamed_project_needs_force_only_once(bare: Alarms) -> None:
    """`base.json` of a plain pull has the name of the project. Only another plain pull changes it."""
    micro = Program(bare.file.parent, MICRO)
    bare.workspace = micro.workspace
    assert micro("pull", "DIR", "--force")[0] == EXIT_OK
    assert micro.system.project == "plant.mgp"
    same = bare.file.with_name("PLANT.mgp")
    bare.file.rename(same)
    assert bare("pull", "--alarms", str(same))[0] == EXIT_OK
    new = same.rename(same.with_name("new.mgp"))
    assert bare.error("pull", "--alarms", str(new))[:2] == (EXIT_REFUSED, "other_project")
    assert bare("pull", "--alarms", str(new), "--force")[0] == EXIT_OK
    assert bare("pull", "--alarms")[0] == EXIT_OK
    bare.edit(NEW)
    assert bare.error("pull", "--alarms")[1] == "edited"


def test_a_plain_pull_says_that_the_alarms_are_from_another_project(tmp_path: Path) -> None:
    if sys.platform != "win32":
        pytest.skip("The tags need Jet.")
    micro = Program(tmp_path, MICRO)
    line = "alarms.json is still from line3.mgp."
    assert line not in micro("pull", "DIR", "--force")[2]
    run = Alarms(tmp_path)
    run.workspace = micro.workspace
    assert run("pull", "--alarms", str(run.file), "--force")[0] == EXIT_OK
    assert line in micro("pull", "DIR", "--force")[2].splitlines()
    micro.system.main = replace(
        micro.system.main, title=f"{MICRO.open_title} - [LINE3.mgp - #1 Screen 1]"
    )
    assert line not in micro("pull", "DIR", "--force")[2]


def test_pull_refuses_the_workspace_of_another_program(bare: Alarms) -> None:
    from .test_cli import Run

    cm5 = Run(bare.file.parent)
    assert cm5("pull", str(cm5.workspace))[0] == EXIT_OK
    bare.workspace = cm5.workspace
    code, name, _ = bare.error("pull", "--alarms", str(bare.file), "--force")
    assert (code, name) == (EXIT_REFUSED, "other_program")


def test_a_name_that_is_wrong(bare: Alarms) -> None:
    assert bare.error("pull", "--alarms")[:2] == (EXIT_USAGE, "no_alarms")
    assert bare.error("diff", "--alarms")[:2] == (EXIT_REFUSED, "no_alarms")
    assert bare.error("push", "--alarms", str(bare.file))[:2] == (EXIT_REFUSED, "no_alarms")
    assert bare.error("pull", "--alarms", "plant")[:2] == (EXIT_USAGE, "usage")
    assert bare.error("pull", "--alarms", "none.mgp")[:2] == (EXIT_REFUSED, "no_file")
    assert not bare.workspace.exists()


def test_push_refuses_a_backup_folder(run: Alarms) -> None:
    code, name, message = run.error("push", "--alarms", "--backup-dir", "backups")
    assert (code, name) == (EXIT_USAGE, "usage") and "--backup-dir" in message


def test_the_commands_work_inside_the_workspace(
    run: Alarms, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(run.workspace)
    out = io.StringIO()
    env = Env(system=lambda: run.system, database=None, out=out, now=lambda: run.now)
    for argv in (["pull", "--alarms"], ["diff", "--alarms"], ["push", "--alarms"]):
        assert main(argv, env) == EXIT_OK, out.getvalue()


# ---------------------------------------------------------------------------- a push that stops


def test_ctrl_c_before_the_write(run: Alarms, monkeypatch: pytest.MonkeyPatch) -> None:
    run.edit(NEW)
    before = run.files()

    def stop(*args: Any) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(_alarm_file, "replace_file", stop)
    code, name, message = run.error("push", "--alarms")
    assert (code, name, run.files()) == (EXIT_CMORE, "interrupted", before)
    assert "did not change the project" in message


def test_ctrl_c_after_the_write_names_the_copy(
    run: Alarms, monkeypatch: pytest.MonkeyPatch
) -> None:
    run.edit(NEW)
    real = _alarm_file.replace_file

    def stop(*args: Any) -> None:
        real(*args)
        raise KeyboardInterrupt

    monkeypatch.setattr(_alarm_file, "replace_file", stop)
    code, name, message = run.error("push", "--alarms")
    assert (code, name) == (EXIT_PARTIAL, "interrupted")
    assert "line3-old.mgp" in message and list(read_micro(run.file).alarms) == NEW


def test_a_failed_comparison_names_the_copy(run: Alarms, monkeypatch: pytest.MonkeyPatch) -> None:
    run.edit(NEW)
    real = _alarm_file.replace_file

    def spoil(*args: Any) -> None:
        real(*args)
        run.file.write_bytes(SAVED.read_bytes())

    monkeypatch.setattr(_alarm_file, "replace_file", spoil)
    code, name, message = run.error("push", "--alarms")
    assert (code, name) == (EXIT_PARTIAL, "after_write")
    assert "line3-old.mgp" in message


def test_a_write_that_fails_leaves_the_file(run: Alarms, monkeypatch: pytest.MonkeyPatch) -> None:
    run.edit(NEW)

    def fail(*args: Any) -> None:
        raise PermissionError(13, "Access is denied")

    monkeypatch.setattr(_alarm_file, "replace_file", fail)
    before = run.files()
    code, name, message = run.error("push", "--alarms")
    assert (code, name, run.files()) == (EXIT_REFUSED, "file", before)
    assert "the file is as it was" in message


def test_an_error_names_a_copy_only_if_there_is_one(
    run: Alarms, monkeypatch: pytest.MonkeyPatch
) -> None:
    run.edit(NEW)
    copy = run.file.with_name("line3-old.mgp")
    real = os.replace

    def locked(source: Any, target: Any) -> None:
        if Path(target) == run.file:
            raise PermissionError(13, "Access is denied")
        real(source, target)

    with monkeypatch.context() as patch:
        patch.setattr(project.os, "replace", locked)
        code, result = run("push", "--alarms")
    assert (code, result["backup"], copy.is_file()) == (EXIT_REFUSED, str(copy), True)
    assert str(copy) in result["error"]["message"]
    copy.unlink()
    run.system.looks = 0

    def open_it(number: int) -> None:
        if number == 2:
            run.system.shown[7] = (MICRO_EXE, [TITLE])

    run.system.before_look = open_it
    code, result = run("push", "--alarms")
    assert (code, copy.exists(), "backup" in result) == (EXIT_CMORE, False, False)


def test_an_edit_during_the_push_stops_it(run: Alarms, monkeypatch: pytest.MonkeyPatch) -> None:
    run.edit(NEW)
    real = cli._alarm_report

    def report(read: Any) -> Any:
        run.edit([*OLD[1:]])
        return real(read)

    monkeypatch.setattr(cli, "_alarm_report", report)
    code, name, _ = run.error("push", "--alarms")
    assert (code, name, run.file.read_bytes()) == (EXIT_REFUSED, "file_changed", SAVED.read_bytes())


# ---------------------------------------------------------------------------- backups and undo


def test_a_pull_that_cannot_back_up_replaces_nothing(
    run: Alarms, monkeypatch: pytest.MonkeyPatch
) -> None:
    run.edit(NEW)
    before = (run.workspace / ALARMS_FILE).read_bytes()

    def fail(*args: Any) -> None:
        raise PermissionError(13, "Access is denied")

    monkeypatch.setattr(_edits, "_back_up", fail)
    code, name, _ = run.error("pull", "--alarms", "--force")
    assert (code, name) == (EXIT_REFUSED, "edits_backup")
    assert (run.workspace / ALARMS_FILE).read_bytes() == before


def test_a_file_that_pycmore_cannot_read_gets_a_backup(run: Alarms) -> None:
    (run.workspace / ALARMS_FILE).write_text("{ broken", encoding="utf-8")
    code, result = run("pull", "--alarms", "--force")
    assert (code, result["edits_backup"]["unreadable"]) == (EXIT_OK, [ALARMS_FILE])
    kept = Path(result["edits_backup"]["folder"]) / ALARMS_FILE
    assert kept.read_text(encoding="utf-8") == "{ broken"


def test_the_two_kinds_of_backup_stay_apart(tmp_path: Path) -> None:
    """A backup of alarms.json does not touch the other three files, and theirs not alarms.json."""
    edits = Edits(tmp_path)
    (edits.workspace / ALARMS_FILE).write_bytes(format_alarms_json(NEW))
    kept = _edits.keep_alarms(edits.workspace, OLD, edits.now)
    assert kept is not None
    assert [p.name for p in kept.folder.iterdir()] == [ALARMS_FILE]
    edits.tick()
    edits.keep_tag("Extra")
    three = edits.files()
    (edits.workspace / ALARMS_FILE).write_bytes(format_alarms_json(OLD))
    edits.tick()
    code, result = edits("restore", edits.ws, FIRST)
    assert (code, result["files"]) == (EXIT_OK, [ALARMS_FILE])
    assert read_alarms_json(edits.workspace) == NEW and edits.files() == three


def test_no_more_than_20_backups_of_alarms(run: Alarms) -> None:
    for number in range(23):
        run.now += timedelta(minutes=1)
        run.edit([replace(OLD[0], text=f"Edit {number}"), *OLD[1:]])
        assert run("pull", "--alarms", "--force")[0] == EXIT_OK
    assert len(os.listdir(run.workspace / ".pycmore" / "edits")) == 20


def test_backups_of_alarms_push_out_no_other_backup(tmp_path: Path) -> None:
    edits = Edits(tmp_path)
    edits.keep_tag("Extra")
    for number in range(22):
        edits.tick()
        alarms = [replace(OLD[0], text=f"Edit {number}")]
        (edits.workspace / ALARMS_FILE).write_bytes(format_alarms_json(alarms))
        _edits.keep_alarms(edits.workspace, OLD, edits.now)
        _edits.prune(edits.workspace)
    kept = _edits.backups(edits.workspace)
    assert [backup.files == [ALARMS_FILE] for backup in kept] == [True] * 20 + [False]
    lines = edits.text("restore", edits.ws, "list")
    assert lines[0].endswith("  alarms.json")
    assert lines[-1].endswith("  tags.csv, messages.json, events.json")


def test_undo_says_that_it_does_not_cover_alarms(run: Alarms) -> None:
    code, _, message = run.error("undo")
    assert code != EXIT_OK and "--alarms" not in message
    run.edit(NEW)
    assert run("push", "--alarms")[0] == EXIT_OK
    _, _, message = run.error("undo")
    copy = run.file.with_name("line3-old.mgp")
    assert (
        f"undo does not cover push --alarms. The copy from before that push is {copy}." in message
    )
    assert "delete" not in message.lower() and "rename" not in message.lower()


def test_the_notes_about_missing_alarms_name_the_option() -> None:
    assert "pycmore pull DIR --alarms FILE.mgp" in MICRO.missing_kinds["events"]


def test_without_the_option_nothing_changes(tmp_path: Path) -> None:
    """A pull without `--alarms` leaves alarms.json alone."""
    from .test_cli import Run

    run = Run(tmp_path)
    assert run("pull", str(run.workspace))[0] == EXIT_OK
    (run.workspace / ALARMS_FILE).write_bytes(b"mine")
    assert run("pull", str(run.workspace), "--force")[0] == EXIT_OK
    assert (run.workspace / ALARMS_FILE).read_bytes() == b"mine"


def test_the_text_of_a_tag_has_the_station_of_an_ethernet_plc(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tag = Device("click", ip="192.0.2.1").tag("Fault", "C1")
    texts = set()
    for station in (1, 2):
        plc = Plc(Device("click"), ("192.0.2.1", station))
        monkeypatch.setattr(_alarm_file, "plc_of", lambda _tag, plc=plc: plc)
        texts.add(_alarm_file._tag_text(tag))  # noqa: SLF001
    assert len(texts) == 2
