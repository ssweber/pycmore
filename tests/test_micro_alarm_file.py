"""Tests of `write_micro_alarms`: what it refuses, the copy of the old file, and a write that stops half way.

`tests/test_micro_alarms.py` checks which bytes of a file change, and `tests/test_micro_alarms_live.py` opens such files
in EA1-PGM.
"""

from __future__ import annotations

import sys
import warnings
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore import Device, Tag, TagDataType
from pycmore.ea9 import _alarm_file, project
from pycmore.ea9._container import MICRO as MICRO_FILE
from pycmore.ea9._container import format_container, parse_container
from pycmore.ea9._micro_alarms import _HEAD
from pycmore.ea9.objects import Screen
from pycmore.live._cmore import pids_shown
from pycmore.live._editors import EA9, EDITORS, MICRO
from pycmore.live._win32 import Window
from pycmore.screens import (
    PANEL_EA3_4IN,
    LayoutWarning,
    MicroAlarm,
    read_micro,
    when,
    write_micro,
    write_micro_alarms,
)

from . import micro_fields as fields
from .ea9_reports import whole_texts
from .live_fakes import FakeSystem

SAVED = Path(__file__).parent / "fixtures" / "cmore-micro" / "v4.51" / "alarms.mgp"
OLD = fields.ALARMS["alarms"]
TITLE = f"{MICRO.open_title} - [other.mgp - #1 Main]"
pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="The tags need Jet.")


class Programs(FakeSystem):
    """The programs that run on this computer. Each has the pid, the file and the titles of its windows."""

    def __init__(self, temp: Path) -> None:
        super().__init__(temp, pids=())
        self.shown: dict[int, tuple[Path | None, list[str]]] = {}
        self.before_look: Callable[[int], None] = lambda number: None
        self.looks = 0
        self.elsewhere: set[int] = set()  # The programs of another Windows session.
        self.blind = False  # Whether Windows lists no windows.

    def ea_pgm_processes(self) -> list[int]:
        self.looks += 1
        self.before_look(self.looks)
        return list(self.shown)

    def exe_path(self, pid: int) -> Path | None:
        return self.shown[pid][0]

    def in_this_session(self, pid: int) -> bool:
        return pid not in self.elsewhere

    def titles(self, pid: int) -> list[tuple[str, str]]:
        if self.blind:
            raise OSError("Access is denied")
        return [] if pid in self.elsewhere else super().titles(pid)

    def windows(self, pid: int) -> list[Window]:
        return [Window(n, "Afx:1", title, 0, True) for n, title in enumerate(self.shown[pid][1])]


@pytest.fixture
def programs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Programs:
    system = Programs(tmp_path / "temp")
    monkeypatch.setattr(_alarm_file, "_system", lambda: system)
    return system


@pytest.fixture
def path(tmp_path: Path, programs: Programs) -> Path:
    copy = tmp_path / "line3.mgp"
    copy.write_bytes(SAVED.read_bytes())
    return copy


def _changed(text: str = "Pump 1 fault") -> list[MicroAlarm]:
    return [replace(OLD[0], text=text), *OLD[1:]]


def _files(path: Path) -> dict[str, bytes]:
    return {each.name: each.read_bytes() for each in path.parent.iterdir() if each.is_file()}


@pytest.fixture
def unchanged(path: Path) -> Iterator[None]:
    """Check that the test leaves the file as it was, and no other file beside it."""
    before = _files(path)
    yield
    assert _files(path) == before


# What it writes


def test_the_example_of_the_guide(path: Path) -> None:
    alarms = list(read_micro(path).alarms)
    alarms[0] = replace(alarms[0], text="Pump 1 fault")
    copy = write_micro_alarms(str(path), alarms)
    assert copy == path.with_name("line3-old.mgp")
    assert _files(path) == {"line3.mgp": path.read_bytes(), "line3-old.mgp": SAVED.read_bytes()}
    assert list(read_micro(path).alarms) == alarms == _changed()


def test_each_change_gets_a_copy_of_its_own(path: Path) -> None:
    copies, contents = [], []
    for text in ("First", "Second", "Third"):
        contents.append(path.read_bytes())
        copies.append(write_micro_alarms(path, _changed(text)))
    assert [copy.name for copy in copies if copy] == [
        "line3-old.mgp",
        "line3-old2.mgp",
        "line3-old3.mgp",
    ]
    assert [copy.read_bytes() for copy in copies if copy] == contents


def test_the_same_alarms_write_nothing(path: Path, unchanged: None) -> None:
    assert write_micro_alarms(path, read_micro(path).alarms) is None


def test_a_condition_can_have_small_letters_or_the_tag(path: Path) -> None:
    new = [
        MicroAlarm("Small", when("Fault_bit".replace("_", " "), "==", 1)),
        MicroAlarm("Tag", when(read_micro(path).tags["COUNT WORD"], ">", 5)),
    ]
    write_micro_alarms(path, new)
    assert [alarm.condition for alarm in read_micro(path).alarms] == [
        when("FAULT BIT", "==", 1),
        when("COUNT WORD", ">", 5),
    ]


def test_the_alarms_of_another_project(path: Path, tmp_path: Path) -> None:
    other = tmp_path / "other"
    other.mkdir()
    source = other / "old.mgp"
    source.write_bytes(SAVED.read_bytes())
    old = read_micro(source).alarms
    write_micro_alarms(path, old[3:6])
    assert read_micro(path).alarms == OLD[3:6]
    # The tag with the name of an alarm is another one in that project.
    tags = dict(old[0].known_tags)
    tags["FAULT BIT"] = Tag("FAULT BIT", TagDataType.DISCRETE, "C7", Device("click"))
    before = path.read_bytes()
    with pytest.raises(
        ValueError, match="Alarm 1 'Pump fault': its tag 'FAULT BIT' is Discrete C7"
    ):
        write_micro_alarms(path, [replace(old[0], known_tags=tags)])
    with pytest.raises(
        ValueError, match="its tag 'FAULT BIT' is Discrete C7 of .* it is Discrete C21 of"
    ):
        write_micro_alarms(path, [MicroAlarm("New", when(tags["FAULT BIT"], "==", 1))])
    assert path.read_bytes() == before


# What it refuses


@pytest.mark.parametrize("title", [TITLE, MICRO.title, "Step 1: Panel"])
def test_it_refuses_while_c_more_micro_is_open(
    path: Path, programs: Programs, unchanged: None, title: str
) -> None:
    programs.shown[77] = (MICRO.exe, [title])
    with pytest.raises(RuntimeError) as error:
        write_micro_alarms(path, _changed())
    text = str(error.value)
    assert "C-more Micro is open (process ID 77), so pycmore wrote nothing." in text
    assert "Save your project there, close C-more Micro and run the script again." in text


def test_it_looks_for_c_more_micro_again_before_the_write(
    path: Path, programs: Programs, unchanged: None
) -> None:
    def opened(number: int) -> None:
        if number == 2:
            programs.shown[78] = (MICRO.exe, [TITLE])

    programs.before_look = opened
    with pytest.raises(RuntimeError, match="is open .process ID 78"):
        write_micro_alarms(path, _changed())
    assert programs.looks == 2


def test_a_hidden_c_more_micro_and_another_program_do_not_count(
    path: Path, programs: Programs
) -> None:
    programs.shown = {5: (MICRO.exe, []), 6: (None, []), 7: (EA9.exe, ["C-more"])}
    assert write_micro_alarms(path, _changed())
    assert pids_shown(programs, EDITORS["ea9"]) == [7]


def test_it_refuses_while_another_user_has_c_more_micro_open(
    path: Path, programs: Programs, unchanged: None
) -> None:
    programs.shown = {5: (EA9.exe, ["C-more"]), 6: (MICRO.exe, [TITLE])}
    programs.elsewhere = {5, 6}  # pycmore sees none of their windows.
    with pytest.raises(RuntimeError, match=r"is open \(process ID 6\).* another user of this"):
        write_micro_alarms(path, _changed())


@pytest.mark.parametrize("fails", ["the list", "the windows"])
def test_it_refuses_if_it_cannot_look(
    path: Path, programs: Programs, unchanged: None, fails: str
) -> None:
    def fail(number: int) -> None:
        raise OSError("Access is denied")

    if fails == "the list":
        programs.before_look = fail
    else:
        programs.shown[9] = (MICRO.exe, [])
        programs.blind = True
    with pytest.raises(RuntimeError, match="could not find out whether C-more Micro is open"):
        write_micro_alarms(path, _changed())


def test_it_refuses_a_file_that_changed_during_the_run(path: Path, programs: Programs) -> None:
    def saved(number: int) -> None:
        if number == 2:
            path.write_bytes(b"saved by another program")

    programs.before_look = saved
    with pytest.raises(RuntimeError, match=r"line3\.mgp changed while pycmore ran"):
        write_micro_alarms(path, _changed())
    assert _files(path) == {"line3.mgp": b"saved by another program"}


def test_a_save_during_the_copy_is_not_lost(path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    before = path.read_bytes()
    real = _alarm_file._replace_file

    def copy(target: Path, data: bytes, **options: Any) -> None:
        real(target, data, **options)
        if "-old" in target.name:
            path.write_bytes(b"saved on another computer")

    monkeypatch.setattr(_alarm_file, "_replace_file", copy)
    with pytest.raises(RuntimeError, match=r"line3\.mgp changed while pycmore ran") as error:
        write_micro_alarms(path, _changed())
    assert _files(path) == {"line3.mgp": b"saved on another computer", "line3-old.mgp": before}
    assert "line3-old.mgp" in error.value.__notes__[0]


def test_it_refuses_a_file_with_other_tags_at_the_same_path(path: Path) -> None:
    """The alarms can be equal in two projects while the tags are not."""
    alarms = _two_tags(path, "C1", "C50")
    _two_tags(path, "C7", "C1")
    with pytest.raises(ValueError, match="'PUMP_FAULT' is Discrete C1 of .* it is Discrete C7 of"):
        write_micro_alarms(path, [replace(alarms[0], text="Pump 1 fault")])


def _two_tags(path: Path, fault: str, guard: str) -> tuple[MicroAlarm, ...]:
    """Write a project with an alarm on PUMP_FAULT, and return the alarms that `read_micro` reads."""
    plc = Device("click")
    names = {"PUMP_FAULT": fault, "GUARD_OPEN": guard}
    tags = [Tag(name, TagDataType.DISCRETE, address, plc) for name, address in names.items()]
    alarm = MicroAlarm("Pump fault", when(tags[0], "==", 1))
    write_micro(path, [Screen(1, "Main", panel=PANEL_EA3_4IN)], tags, alarms=[alarm])
    return read_micro(path).alarms


def test_it_refuses_alarms_that_are_older_than_the_file(path: Path) -> None:
    old = read_micro(path).alarms
    # Somebody adds an alarm in C-more Micro after the script read the alarms.
    write_micro_alarms(path, OLD[:5])
    before = _files(path)
    with pytest.raises(RuntimeError, match="changed after read_micro read them"):
        write_micro_alarms(path, old[1:3])
    assert _files(path) == before


def test_it_names_all_problems_at_once(path: Path, unchanged: None) -> None:
    new = [
        replace(OLD[0], text="x" * 129),
        replace(OLD[1], text="90 °C"),
        MicroAlarm("Pmup", when("FAULT_BIT", "==", 1)),
        MicroAlarm("Setup", when("sys go to setup menu", "==", 1)),
    ]
    with pytest.raises(ValueError) as error:
        write_micro_alarms(path, new)
    lines = str(error.value).splitlines()
    assert len(lines) == 4
    assert "C-more Micro saves only 128 of them right" in lines[0]
    assert "printable ASCII" in lines[1]
    assert "no tag with that name in the project. Did you mean 'FAULT BIT'?" in lines[2]
    assert "'SYS GO TO SETUP MENU' is a system tag" in lines[3]
    assert "Setup > Alarm Control Setup" in lines[3]


@pytest.mark.parametrize(
    ("wrong", "error", "text"),
    [
        (lambda path: (OLD, path), TypeError, "Pass the path of the file first"),
        (lambda path: (path, OLD[0]), TypeError, "Expected a list of MicroAlarm records"),
        (lambda path: (path, ["Fault"]), TypeError, "Pass a MicroAlarm"),
        (lambda path: (path.with_name("a.eap9"), OLD), ValueError, "does not end in .mgp"),
        (lambda path: (path.with_name("gone.mgp"), OLD), FileNotFoundError, "gone.mgp"),
    ],
)
def test_wrong_arguments(
    path: Path, unchanged: None, wrong: Any, error: type[Exception], text: str
) -> None:
    with pytest.raises(error, match=text):
        write_micro_alarms(*wrong(path))


def test_another_system_than_windows(
    path: Path, unchanged: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    with pytest.raises(RuntimeError, match="write_micro_alarms works only on Windows"):
        write_micro_alarms(path, _changed())


# A record that pycmore cannot write


def _with_records(path: Path, *records: bytes) -> None:
    """Put *records* into the file instead of its alarms."""
    file = parse_container(path.read_bytes(), MICRO_FILE)
    section = file.sections[1] or b""
    size = sum(_HEAD.size + len(alarm.text) for alarm in OLD)
    section = section[:-size] + b"".join(records) + bytes(_HEAD.size) * (16 - len(records))
    sections = (file.sections[0], section, *file.sections[2:])
    path.write_bytes(format_container(replace(file, sections=sections), MICRO_FILE))


def _record(path: Path, tag: str, text: bytes, actions: int = 8, led: int = 0) -> bytes:
    numbers = {name: number for number, name in _alarm_file.read_alarm_file(path).names.items()}
    number = numbers.get(tag, 999)
    return _HEAD.pack(number, 0, 0xFF, 0, actions, 0, led, 0, 0, len(text)) + text


def test_an_alarm_that_pycmore_cannot_keep_is_never_lost(path: Path) -> None:
    lost = [_record(path, "GONE", b"One"), _record(path, "GONE", b"Two")]
    _with_records(path, *lost, _record(path, "FAULT BIT", b"Three"))
    before = _files(path)
    with pytest.raises(ValueError) as error:
        write_micro_alarms(path, [MicroAlarm("New", when("NOTHING", "==", 1))])
    lines = str(error.value).splitlines()
    assert [
        name in line for name, line in zip(("'One'", "'Two'", "'New'"), lines, strict=True)
    ] == [True] * 3
    assert _files(path) == before


def test_an_unchanged_alarm_with_a_system_tag_or_a_long_text_stays(path: Path) -> None:
    records = [
        _record(path, "SYS GO TO SETUP MENU", b"Setup"),
        _record(path, "FAULT BIT", b"x" * 200),
        _record(path, "FAULT BIT", b"Three"),
    ]
    _with_records(path, *records)
    first, second, third = read_micro(path).alarms
    write_micro_alarms(path, [first, second, replace(third, text="3")])
    data = path.read_bytes()
    assert records[0] in data and records[1] in data
    with pytest.raises(ValueError, match="is a system tag"):
        write_micro_alarms(path, [replace(read_micro(path).alarms[0], text="Menu")])


def test_a_value_of_an_action_that_is_off_is_not_lost_without_a_word(path: Path) -> None:
    _with_records(
        path,
        _record(path, "FAULT BIT", b"First", led=3),
        _record(path, "FAULT BIT", b"Second", led=2),
    )
    first, second = read_micro(path).alarms
    with warnings.catch_warnings(record=True) as given:
        warnings.simplefilter("always")
        write_micro_alarms(path, [first, replace(second, text="2")])
    (said,) = whole_texts(given)
    assert "Alarm 2 'Second' of the old alarms: led is 'F3'." in said and "LED Blink is off" in said
    assert "The file no longer has this value." in said


def test_another_spelling_of_a_condition_keeps_the_record(path: Path) -> None:
    """A value that is off is lost only if the alarm changes."""
    record = _record(path, "FAULT BIT", b"Trip", led=4)
    _with_records(path, record)
    (alarm,) = read_micro(path).alarms
    assert alarm.condition == when("FAULT BIT", "==", 1) and alarm.led is None
    same = replace(alarm, condition=when("FAULT BIT", "!=", 0))
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert write_micro_alarms(path, [same]) is None


def test_a_changed_condition_with_a_system_tag_is_no_old_alarm(path: Path) -> None:
    _with_records(path, _record(path, "SYS GO TO SETUP MENU", b"Setup"))
    (alarm,) = read_micro(path).alarms
    other = replace(alarm, condition=replace(alarm.condition, value=1 - alarm.condition.value))
    with pytest.raises(ValueError, match="is a system tag"):
        write_micro_alarms(path, [other])


def test_a_new_text_that_the_panel_cuts_off_gets_a_warning_at_the_call(path: Path) -> None:
    with pytest.warns(LayoutWarning, match="Pump") as given:
        write_micro_alarms(
            path, _changed("Pump 1 in the cellar has a fault. Look at the red valve.")
        )
    assert given[0].lineno and "test_micro_alarm_file.py" in given[0].filename
    assert "The operator sees only the first 53" in whole_texts(given)[0]
    with warnings.catch_warnings():
        warnings.simplefilter("error")  # The text stays, so there is no second warning.
        alarms = read_micro(path).alarms
        write_micro_alarms(path, [*alarms[:-1], replace(alarms[-1], text="End")])


# A write that stops


@pytest.mark.parametrize("error", [OSError("disk full"), KeyboardInterrupt()], ids=repr)
@pytest.mark.parametrize("step", ["new", "copy", "last"])
def test_a_write_that_stops_leaves_the_old_file(
    path: Path, monkeypatch: pytest.MonkeyPatch, step: str, error: BaseException
) -> None:
    before = path.read_bytes()
    write, rename = Path.write_bytes, project.os.replace

    def write_bytes(target: Path, data: bytes) -> int:
        if ("-old" in target.name) == (step == "copy") and step != "last":
            write(target, data[:100])
            raise error
        return write(target, data)

    def replace_(source: Path, target: Path) -> None:
        if step == "last":
            raise error
        rename(source, target)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "write_bytes", write_bytes)
        patch.setattr(project.os, "replace", replace_)
        with pytest.raises(type(error)) as caught:
            write_micro_alarms(path, _changed())
    notes = getattr(caught.value, "__notes__", [])
    assert [str(path.with_name("line3-old.mgp")) in note for note in notes] == [True] * (
        step == "last"
    )
    left = _files(path)
    # The copy is complete before the last step, so it stays.
    copy = {"line3-old.mgp": before} if step == "last" else {}
    assert left == {"line3.mgp": before, **copy}
    write_micro_alarms(path, _changed())
    assert read_micro(path).alarms[0].text == "Pump 1 fault"


def test_a_file_that_nobody_may_write_stays_and_gets_no_copy(path: Path, unchanged: None) -> None:
    path.chmod(0o444)
    try:
        with pytest.raises(PermissionError):
            write_micro_alarms(path, _changed())
    finally:
        path.chmod(0o666)


def test_a_new_copy_never_replaces_a_file(path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    old = path.with_name("line3-old.mgp")
    old.write_bytes(b"mine")
    monkeypatch.setattr(_alarm_file, "copy_path", lambda path: old)  # It appears after the check.
    before = _files(path)
    with pytest.raises(FileExistsError):
        write_micro_alarms(path, _changed())
    assert _files(path) == before


def test_write_micro_has_the_same_limit(tmp_path: Path, programs: Programs) -> None:
    screens, tags = fields.PROJECTS["controls"]
    alarm = MicroAlarm("x" * 129, when(fields.ALARM_TAGS[0], "==", 1))
    with pytest.raises(ValueError, match="has 129 characters. C-more Micro saves only 128"):
        write_micro(tmp_path / "p.mgp", screens, tags, alarms=[alarm])
