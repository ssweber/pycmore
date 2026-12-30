"""Tests of the rules in devtools/cmore_desktop.py: the allowlist, the guarded press, the
version check, the C-more lock and the session's temp folder.

The unit tests run against ``FakeDesktop`` on any system. The test marked ``cmore`` launches
EA-PGM on a hidden desktop. It runs only with PYCMORE_LIVE=1.
"""

from __future__ import annotations

import dataclasses
import json
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import cmore_desktop as cd  # noqa: E402
import ended_runs  # noqa: E402

from pycmore.live import _hidden  # noqa: E402

EXE = Path("EA-PGM.exe")
# conftest.py replaces this function in every test that does not start C-more.
ask_window_manager = cd._frame_delay
ENABLED = cd.Accessible(name="OK", role=43, state=0)  # ROLE_SYSTEM_PUSHBUTTON


class FakeDesktop(cd.Desktop):
    """A desktop that records what the rules let through.

    *states* maps a hwnd to what MSAA reports for it before a press. After a press, MSAA
    reports *after* for that hwnd if it is set, and None if the press closed the control.
    Every hwnd belongs to the launched process 4242 unless *owners* says otherwise. Its class
    is "Button" unless *classes* says otherwise.
    ``shutdown`` ends the launched process. If *shutdown_error* is set, every call raises it, and
    the process still runs. ``shutdown_faults`` lists exceptions that the first calls raise, one
    for each call, and the process still runs after each of them.
    If *isolated* is False, the launched process makes no working folder in its temp folder.
    *folder* is the start of the name of that working folder.
    """

    def __init__(
        self,
        *,
        version: tuple[int, int, int, int] | None = (9, 3, 0, 111),
        running: list[int] | None = None,
        states: dict[int, cd.Accessible | None] | None = None,
        after: dict[int, cd.Accessible | None] | None = None,
        owners: dict[int, int | None] | None = None,
        classes: dict[int, str] | None = None,
        shutdown_error: Exception | None = None,
        isolated: bool = True,
        folder: str = "CMv9",
    ) -> None:
        self.version = version
        self.folder = folder
        self.running = running or []
        self.states = dict(states or {})
        self.after = after or {}
        self.owners = owners or {}
        self.classes = classes or {}
        self.shutdown_error = shutdown_error
        self.isolated = isolated
        self.reads: list[tuple[str, int]] = []
        self.texts: list[tuple[int, str]] = []
        self.started: list[Path] = []
        self.commands: list[tuple[int, int]] = []
        self.clicks: list[int] = []
        self.shutdowns = 0
        self.shutdown_faults: list[BaseException] = []
        self.process_runs = False
        self.windows_shown: list[cd.Window] = []
        self.controls_shown: dict[int, list[cd.Control]] = {}
        # A combo box's items and selected index, or None for a box that does not answer.
        self.combos: dict[int, tuple[list[str], int] | None] = {}
        self.selects: list[tuple[int, int]] = []
        self.select_ignored = False
        # The box or its parent did not answer the selection in time.
        self.select_unanswered = False
        # The items of a list box, or None for a list that does not answer.
        self.lists: dict[int, list[str] | None] = {}
        self.listed: set[tuple[int, int]] = set()
        # What a list view answers about its selected rows, if it is not the row of the last call.
        self.selected: dict[int, tuple[int, int] | None] = {}
        # The processes that the program started and that still run, and how many it started.
        self.children: dict[int, str] = {}
        self.children_started = 0
        # The path of the program of each of them, if Windows says it.
        self.programs: dict[int, Path] = {}

    def _launch(self, exe: Path, temp: Path) -> int:
        self.started.append(exe)
        self.process_runs = True
        if self.isolated:
            (temp / f"{self.folder} (00000100)" / "Panel").mkdir(parents=True)
        return 4242

    def _post_command(self, hwnd: int, command_id: int) -> None:
        self.commands.append((hwnd, command_id))

    def _send_click(self, hwnd: int, timeout: float) -> bool:
        self.clicks.append(hwnd)
        if hwnd in self.after:
            self.states[hwnd] = self.after[hwnd]
        return True

    def file_version(self, exe: Path) -> tuple[int, int, int, int] | None:
        return self.version

    def cmore_processes(self) -> list[int]:
        return list(self.running)

    def launched(self) -> set[int]:
        return {4242}

    def window_pid(self, hwnd: int) -> int | None:
        return self.owners.get(hwnd, 4242)

    def class_name(self, hwnd: int) -> str:
        return self.classes.get(hwnd, "Button")

    def alive(self, pid: int) -> bool:
        return self.process_runs

    def all_ended(self) -> bool:
        return not self.process_runs

    def shutdown(self) -> None:
        self.shutdowns += 1
        if self.shutdown_faults:
            raise self.shutdown_faults.pop(0)
        if self.shutdown_error is not None:
            raise self.shutdown_error
        self.process_runs = False

    def windows(self, pid: int) -> list[cd.Window]:
        return list(self.windows_shown)

    def controls(self, hwnd: int) -> list[cd.Control]:
        return self.controls_shown.get(hwnd, [])

    def read_text(self, hwnd: int) -> str | None:
        box = self.combos.get(hwnd)
        if box is not None and box[1] >= 0:
            return box[0][box[1]]
        return None

    def _set_text(self, hwnd: int, text: str) -> bool:
        self.texts.append((hwnd, text))
        return True

    def _select(self, hwnd: int, index: int, notification: int) -> bool:
        assert notification in cd.ALLOWED_NOTIFICATIONS
        self.selects.append((hwnd, index))
        box = self.combos.get(hwnd)
        if box is not None and not self.select_ignored:
            self.combos[hwnd] = (box[0], index)
        return not self.select_unanswered

    def _child_processes(self) -> tuple[dict[int, str], int]:
        return dict(self.children), max(self.children_started, len(self.children))

    def program_path(self, pid: int) -> Path | None:
        return self.programs.get(pid)

    def _select_in_list(self, hwnd: int, index: int) -> bool:
        self.selects.append((hwnd, index))
        if not self.select_ignored:
            self.listed.add((hwnd, index))
        return not self.select_unanswered

    def _list_selected(self, hwnd: int, index: int) -> bool:
        return (hwnd, index) in self.listed

    def _combo_box(self, hwnd: int) -> tuple[list[str], int] | None:
        self.reads.append(("combo", hwnd))
        if hwnd in self.combos:
            box = self.combos[hwnd]
            return None if box is None else (list(box[0]), box[1])
        return ["a", "b"], 1

    def _list_box(self, hwnd: int) -> tuple[list[str], int] | None:
        self.reads.append(("list", hwnd))
        if hwnd in self.lists:
            items = self.lists[hwnd]
            return None if items is None else (list(items), -1)
        return ["a"], -1

    def _select_row(self, hwnd: int, index: int) -> None:
        self.selects.append((hwnd, index))

    def _selected_rows(self, hwnd: int) -> tuple[int, int] | None:
        return self.selected.get(hwnd, (1, self.selects[-1][1]))

    def _list_view_count(self, hwnd: int) -> int | None:
        self.reads.append(("list view", hwnd))
        return 3

    def accessible(self, hwnd: int) -> cd.Accessible | None:
        return self.states.get(hwnd)

    def screenshot(self, hwnd: int, path: Path) -> bool:
        path.write_bytes(b"png")
        return True

    #: The crashes that the fake's Application log holds, and how many reads list nothing
    #: before it shows them.
    crash_log: tuple[cd.Crash, ...] = ()
    crash_delay = 0
    crash_reads = 0

    def crashes(self, pid: int, since: datetime) -> list[cd.Crash]:
        self.crash_reads += 1
        if self.crash_reads <= self.crash_delay:
            return []
        return [crash for crash in self.crash_log if crash.pid == pid]


# ---------------------------------------------------------------- the allowlist


def test_command_posts_an_allowed_command() -> None:
    desktop = FakeDesktop()
    assert desktop.command(1, cd.EVENT_MANAGER) == "Event Manager"
    assert desktop.commands == [(1, cd.EVENT_MANAGER)]


@pytest.mark.parametrize("command_id", sorted(cd._NEVER))
def test_command_refuses_a_listed_command_and_names_it(command_id: int) -> None:
    desktop = FakeDesktop()
    with pytest.raises(cd.ForbiddenCommandError, match=cd._NEVER[command_id]):
        desktop.command(1, command_id)
    assert desktop.commands == []


def test_command_refuses_an_unknown_id() -> None:
    desktop = FakeDesktop()
    with pytest.raises(cd.ForbiddenCommandError, match="no name in the runner"):
        desktop.command(1, 12345)
    assert desktop.commands == []


def test_what_only_9_03_and_only_the_other_programs_may_do() -> None:
    assert cd.check_command(cd.SIMULATION) == "Simulation"
    for editor in (cd.EA9, cd.MICRO):
        with pytest.raises(cd.ForbiddenCommandError):
            cd.check_command(cd.SIMULATION, editor)
    assert cd.check_command(cd.SIMULATION, cd.EA9, copied=True) == "Simulation"
    assert set(cd.ALLOWED_COMMANDS) - set(cd.EA9_COMMANDS) == {cd.SIMULATION}
    assert set(cd.EA9_COMMANDS) - set(cd.ALLOWED_COMMANDS) == {cd.DELETE_SCREEN}


def test_no_forbidden_command_is_allowed() -> None:
    assert not set(cd._NEVER) & set(cd.ALLOWED_COMMANDS)


@pytest.mark.parametrize("owner", [99, None])
def test_command_refuses_a_window_of_another_process(owner: int | None) -> None:
    desktop = FakeDesktop(owners={1: owner})
    with pytest.raises(cd.ForbiddenCommandError, match="did not launch"):
        desktop.command(1, cd.EVENT_MANAGER)
    assert desktop.commands == []


def test_set_text_sets_the_text_of_a_launched_window() -> None:
    desktop = FakeDesktop()
    assert desktop.set_text(3, "C:/run/out/project.eap9")
    assert desktop.texts == [(3, "C:/run/out/project.eap9")]


@pytest.mark.parametrize("owner", [99, None])
def test_set_text_refuses_a_window_of_another_process(owner: int | None) -> None:
    desktop = FakeDesktop(owners={3: owner})
    with pytest.raises(cd.ForeignWindowError, match="did not launch"):
        desktop.set_text(3, "text")
    assert desktop.texts == []


def test_win32_desktop_keeps_the_rules_of_desktop() -> None:
    names = (
        "launch",
        "command",
        "press",
        "select",
        "select_in_list",
        "set_text",
        "combo_box",
        "list_box",
        "list_view_count",
        "select_row",
    )
    for name in names:
        assert getattr(cd.Win32Desktop, name) is getattr(cd.Desktop, name), name


def test_a_desktop_call_that_hangs_ends_ea_pgm_and_raises() -> None:
    release = threading.Event()
    ended: list[bool] = []

    class Host:
        """The attributes of Win32Desktop that the desktop thread's wrapper uses."""

        _call_timeout = 0.2
        _thread = ThreadPoolExecutor(max_workers=1)

        def _end_processes(self) -> None:
            ended.append(True)
            release.set()  # Ending EA-PGM ends the call that waits on it

    @cd._on_desktop_thread
    def hang(self: Host) -> str:
        release.wait(5)
        return "late"

    host = Host()
    with pytest.raises(cd.DesktopError, match="did not answer hang within 0.2 s"):
        hang(host)
    assert ended == [True]
    host._thread.shutdown(wait=True)


# ---------------------------------------------------------------- the guarded press


def test_press_clicks_an_enabled_control_and_reads_it_back() -> None:
    checked = cd.Accessible(name="Overwrite", role=44, state=cd.STATE_CHECKED)
    desktop = FakeDesktop(
        states={7: cd.Accessible(name="Overwrite", role=44, state=0)}, after={7: checked}
    )
    pressed = desktop.press(7)
    assert desktop.clicks == [7]
    assert pressed.answered
    assert not pressed.before.checked
    assert pressed.after == checked
    assert pressed.after is not None and pressed.after.checked


def test_press_clicks_a_split_button() -> None:
    # The Open button of a file dialog, as MSAA reports it.
    split = cd.Accessible(name="Open", role=cd.ROLE_SPLITBUTTON, state=0)
    desktop = FakeDesktop(states={7: split}, after={7: None})
    assert desktop.press(7).after is None
    assert desktop.clicks == [7]


@pytest.mark.parametrize(
    ("state", "why"),
    [(cd.STATE_UNAVAILABLE, "unavailable"), (cd.STATE_INVISIBLE, "invisible")],
)
def test_press_refuses_a_split_button_that_msaa_reports_unusable(state: int, why: str) -> None:
    split = cd.Accessible(name="Open", role=cd.ROLE_SPLITBUTTON, state=state)
    desktop = FakeDesktop(states={7: split})
    with pytest.raises(cd.PressRefusedError, match=why):
        desktop.press(7)
    assert desktop.clicks == []


def test_press_reports_a_control_that_closed() -> None:
    desktop = FakeDesktop(states={7: ENABLED}, after={7: None})
    assert desktop.press(7).after is None


@pytest.mark.parametrize(
    ("state", "why"),
    [
        (cd.STATE_UNAVAILABLE, "unavailable"),
        (cd.STATE_INVISIBLE, "invisible"),
        (cd.STATE_UNAVAILABLE | cd.STATE_CHECKED, "unavailable"),
    ],
)
def test_press_refuses_a_control_that_msaa_reports_unusable(state: int, why: str) -> None:
    desktop = FakeDesktop(states={7: cd.Accessible(name="All", role=45, state=state)})
    with pytest.raises(cd.PressRefusedError, match=why):
        desktop.press(7)
    assert desktop.clicks == []


def test_press_refuses_a_control_that_msaa_cannot_read() -> None:
    desktop = FakeDesktop(states={7: None})
    with pytest.raises(cd.PressRefusedError, match="cannot read"):
        desktop.press(7)
    assert desktop.clicks == []


@pytest.mark.parametrize("role", [42, 46, None])  # Text, combo box, unknown
def test_press_refuses_a_control_that_is_no_button(role: int | None) -> None:
    desktop = FakeDesktop(states={7: cd.Accessible(name="Name", role=role, state=0)})
    with pytest.raises(cd.PressRefusedError, match="MSAA role"):
        desktop.press(7)
    assert desktop.clicks == []


@pytest.mark.parametrize("owner", [99, None])
def test_press_refuses_a_window_of_another_process(owner: int | None) -> None:
    desktop = FakeDesktop(states={7: ENABLED}, owners={7: owner})
    with pytest.raises(cd.PressRefusedError, match="did not launch"):
        desktop.press(7)
    assert desktop.clicks == []


# ---------------------------------------------------------------- the guarded selection

COMBO_CLASS = "WindowsForms10.COMBOBOX.app.0.297b065_r50_ad1"
COMBO = cd.Accessible(name="File Type:", role=cd.ROLE_COMBOBOX, state=0)


def _combo_desktop(owners: dict[int, int | None] | None = None) -> FakeDesktop:
    desktop = FakeDesktop(classes={5: COMBO_CLASS}, states={5: COMBO}, owners=owners)
    desktop.combos[5] = (["CSV", "XLS"], 1)
    return desktop


def test_select_selects_the_item_and_reads_it_back() -> None:
    desktop = _combo_desktop()
    selected = desktop.select(5, "CSV")
    assert desktop.selects == [(5, 0)]
    assert selected == cd.Selected(items=("CSV", "XLS"), before=1, answered=True, after=(0, "CSV"))


@pytest.mark.parametrize("code", [0, 2, 9])  # CBN_SELENDOK is 9.
def test_select_refuses_a_notification_outside_the_allowlist(code: int) -> None:
    desktop = _combo_desktop()
    with pytest.raises(cd.SelectRefusedError, match="ALLOWED_NOTIFICATIONS"):
        desktop.select(5, "CSV", notification=code)
    assert desktop.selects == []


def test_the_notification_allowlist_holds_only_cbn_selchange() -> None:
    assert set(cd.ALLOWED_NOTIFICATIONS) == {cd.CBN_SELCHANGE}


def test_select_sends_nothing_when_the_item_is_selected() -> None:
    desktop = _combo_desktop()
    selected = desktop.select(5, "XLS")
    assert desktop.selects == []
    assert selected.after == (1, "XLS")


def test_select_reports_a_box_that_kept_its_item() -> None:
    desktop = _combo_desktop()
    desktop.select_ignored = True
    assert desktop.select(5, "CSV").after == (1, "XLS")


@pytest.mark.parametrize("items", [["XLS"], ["CSV", "CSV", "XLS"]])
def test_select_refuses_an_item_that_the_box_does_not_list_once(items: list[str]) -> None:
    desktop = _combo_desktop()
    desktop.combos[5] = (items, 0)
    with pytest.raises(cd.SelectRefusedError, match="lists it"):
        desktop.select(5, "CSV")
    assert desktop.selects == []


def test_select_refuses_a_box_that_does_not_answer() -> None:
    desktop = _combo_desktop()
    desktop.combos[5] = None
    with pytest.raises(cd.SelectRefusedError, match="did not answer"):
        desktop.select(5, "CSV")
    assert desktop.selects == []


@pytest.mark.parametrize("cls", ["Button", "Edit", "ComboBoxEx32", "WindowsForms10.EDIT.app.0.1"])
def test_select_refuses_a_window_that_is_no_combo_box(cls: str) -> None:
    desktop = _combo_desktop()
    desktop.classes[5] = cls
    with pytest.raises(cd.SelectRefusedError, match="not a combo box"):
        desktop.select(5, "CSV")
    assert desktop.selects == []
    assert desktop.reads == []


@pytest.mark.parametrize(
    ("state", "match"),
    [
        (cd.Accessible(name="x", role=cd.ROLE_COMBOBOX, state=cd.STATE_UNAVAILABLE), "unavailable"),
        (cd.Accessible(name="x", role=cd.ROLE_COMBOBOX, state=cd.STATE_INVISIBLE), "invisible"),
        (cd.Accessible(name="x", role=cd.ROLE_PUSHBUTTON, state=0), "MSAA role"),
        (None, "cannot read"),
    ],
)
def test_select_refuses_a_box_that_msaa_reports_unusable(
    state: cd.Accessible | None, match: str
) -> None:
    desktop = _combo_desktop()
    desktop.states[5] = state
    with pytest.raises(cd.SelectRefusedError, match=match):
        desktop.select(5, "CSV")
    assert desktop.selects == []


@pytest.mark.parametrize("owner", [99, None])
def test_select_refuses_a_window_of_another_process(owner: int | None) -> None:
    desktop = _combo_desktop(owners={5: owner})
    with pytest.raises(cd.SelectRefusedError, match="did not launch"):
        desktop.select(5, "CSV")
    assert desktop.selects == []


LIST = cd.Accessible(name="", role=cd.ROLE_LIST, state=0)


def _list_desktop(owners: dict[int, int | None] | None = None) -> FakeDesktop:
    desktop = FakeDesktop(classes={6: "ListBox"}, states={6: LIST}, owners=owners)
    desktop.lists[6] = ["001 - A", "002 - B"]
    return desktop


def test_select_in_list_selects_the_item_once() -> None:
    desktop = _list_desktop()
    assert desktop.select_in_list(6, "002 - B")
    assert desktop.select_in_list(6, "002 - B")
    assert desktop.selects == [(6, 1)]


@pytest.mark.parametrize("fault", ["select_ignored", "select_unanswered"])
def test_select_in_list_reports_a_list_that_did_not_take_the_item(fault: str) -> None:
    desktop = _list_desktop()
    setattr(desktop, fault, True)
    assert not desktop.select_in_list(6, "002 - B")


@pytest.mark.parametrize(
    ("change", "match"),
    [
        (lambda d: d.classes.update({6: "ComboBox"}), "not a list box"),
        (lambda d: d.states.update({6: COMBO}), "MSAA role"),
        (lambda d: d.states.pop(6), "cannot read"),
        (
            lambda d: d.states.update({6: dataclasses.replace(LIST, state=cd.STATE_UNAVAILABLE)}),
            "unavailable",
        ),
        (lambda d: d.lists.update({6: None}), "did not answer"),
        (lambda d: d.lists.update({6: ["001 - A"]}), "lists it 0 times"),
        (lambda d: d.lists.update({6: ["002 - B", "002 - B"]}), "lists it 2 times"),
        (lambda d: d.owners.update({6: 99}), "did not launch"),
    ],
)
def test_select_in_list_refuses(change: Callable[[FakeDesktop], object], match: str) -> None:
    desktop = _list_desktop()
    change(desktop)
    with pytest.raises(cd.SelectRefusedError, match=match):
        desktop.select_in_list(6, "002 - B")
    assert desktop.selects == []


def test_select_row_selects_only_in_a_list_view_that_works() -> None:
    list_view = cd.Accessible("Messages", cd.ROLE_LIST, 0)
    off = cd.Accessible("Messages", cd.ROLE_LIST, cd.STATE_UNAVAILABLE)
    desktop = FakeDesktop(classes={5: "SysListView32"}, states={5: list_view})
    desktop.select_row(5, 0)
    desktop.select_row(5, 2)
    for index in (-1, 3):  # The list of the fake has 3 rows.
        with pytest.raises(cd.SelectRefusedError, match="the list has 3 rows"):
            desktop.select_row(5, index)
    assert desktop.selects == [(5, 0), (5, 2)]

    for classes, state in (({5: "ListBox"}, list_view), ({5: "SysListView32"}, off)):
        desktop = FakeDesktop(classes=classes, states={5: state})
        with pytest.raises(cd.SelectRefusedError):
            desktop.select_row(5, 0)
        assert desktop.selects == []


@pytest.mark.parametrize("selected", [(0, -1), (1, 1), (2, 2), None])
def test_select_row_raises_if_the_list_selected_other_rows(
    selected: tuple[int, int] | None,
) -> None:
    list_view = cd.Accessible("Screens", cd.ROLE_LIST, 0)
    desktop = FakeDesktop(classes={5: "SysListView32"}, states={5: list_view})
    desktop.selected[5] = selected
    with pytest.raises(cd.SelectRefusedError, match="did not select only row 2"):
        desktop.select_row(5, 2)


# ---------------------------------------------------------------- list reads


@pytest.mark.parametrize(
    ("cls", "method", "kind"),
    [
        ("ComboBox", "combo_box", "combo"),
        ("WindowsForms10.COMBOBOX.app.0.2bf8098_r6_ad1", "combo_box", "combo"),
        ("ListBox", "list_box", "list"),
        ("WindowsForms10.LISTBOX.app.0.2bf8098_r6_ad1", "list_box", "list"),
        ("SysListView32", "list_view_count", "list view"),
        ("WindowsForms10.SysListView32.app.0.2bf8098_r6_ad1", "list_view_count", "list view"),
    ],
)
def test_list_reads_go_to_a_window_of_their_class(cls: str, method: str, kind: str) -> None:
    desktop = FakeDesktop(classes={5: cls})
    assert getattr(desktop, method)(5) is not None
    assert desktop.reads == [(kind, 5)]


@pytest.mark.parametrize("method", ["combo_box", "list_box", "list_view_count"])
@pytest.mark.parametrize("cls", ["Button", "Edit", "ComboBoxEx32", "WindowsForms10.EDIT.app.0.1"])
def test_list_reads_send_nothing_to_another_class(cls: str, method: str) -> None:
    desktop = FakeDesktop(classes={5: cls})
    assert getattr(desktop, method)(5) is None
    assert desktop.reads == []


@pytest.mark.parametrize(
    ("result", "error"),
    [(0xFFFFFFFF, True), (0xFFFFFFFFFFFFFFFF, True), (0, False), (5, False), (0xFFFF, False)],
)
def test_is_error_reads_minus_one_in_either_width(result: int, error: bool) -> None:
    assert cd.is_error(result) is error


# ---------------------------------------------------------------- the version check


def test_launch_starts_ea_pgm_9_03(tmp_path: Path) -> None:
    desktop = FakeDesktop(version=(9, 3, 0, 111))
    assert desktop.launch(EXE, tmp_path) == 4242
    assert desktop.started == [EXE]
    assert desktop.temp_folder == tmp_path


@pytest.mark.parametrize("version", [(9, 2, 0, 5), (9, 30, 0, 0), (10, 3, 0, 0), None])
def test_launch_refuses_another_version(
    tmp_path: Path, version: tuple[int, int, int, int] | None
) -> None:
    desktop = FakeDesktop(version=version)
    with pytest.raises(cd.VersionError, match="only EA-PGM 9.03"):
        desktop.launch(EXE, tmp_path)
    assert desktop.started == []


def test_launch_starts_the_ea9_editor(tmp_path: Path) -> None:
    desktop = FakeDesktop(version=(6, 80, 0, 0))
    assert desktop.launch(cd.EA9.exe, tmp_path, cd.EA9) == 4242


@pytest.mark.parametrize("version", [(9, 3, 0, 111), (6, 52, 0, 0), (6, 8, 0, 0), None])
def test_launch_refuses_another_version_for_the_ea9_editor(
    tmp_path: Path, version: tuple[int, int, int, int] | None
) -> None:
    desktop = FakeDesktop(version=version)
    with pytest.raises(cd.VersionError, match="only EA-PGM 6.80"):
        desktop.launch(cd.EA9.exe, tmp_path, cd.EA9)
    assert desktop.started == []


# ---------------------------------------------------------------- the lock


def lock_files(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.glob("*.lock"))


def test_lock_creates_and_deletes_its_files(tmp_path: Path) -> None:
    path = tmp_path / ".bob" / "cmore.lock"
    with cd.CmoreLock(path, "tester") as lock:
        assert lock_files(path.parent) == ["cmore.lock", "cmore1.lock"]
        assert path.with_name("cmore1.lock").read_text(encoding="utf-8") == lock.line + "\n"
        assert lock.line.startswith("tester (pid ")
    assert lock_files(path.parent) == []


def test_lock_refuses_when_held_and_leaves_the_file(tmp_path: Path) -> None:
    path = tmp_path / "cmore.lock"
    path.write_text("desktop builder\n", encoding="utf-8")
    with pytest.raises(cd.LockHeldError, match="'desktop builder'"):
        with cd.CmoreLock(path, "tester"):
            pass
    assert path.read_text(encoding="utf-8") == "desktop builder\n"


def test_lock_leaves_a_file_that_another_run_wrote(tmp_path: Path) -> None:
    path = tmp_path / "cmore.lock"
    with cd.CmoreLock(path, "tester"):
        for name in ("cmore.lock", "cmore1.lock"):
            (tmp_path / name).write_text("someone else\n", encoding="utf-8")
    assert lock_files(tmp_path) == ["cmore.lock", "cmore1.lock"]


def test_lock_names_a_holder_that_still_runs(tmp_path: Path) -> None:
    path = tmp_path / "cmore.lock"
    path.write_text(f"other run (pid {os.getpid()}, 2026-12-17T10:00:00)\n", encoding="utf-8")
    with pytest.raises(cd.LockHeldError, match=f"A process with pid {os.getpid()} runs"):
        cd.CmoreLock(path, "tester").acquire()


def test_lock_names_a_holder_that_has_ended(tmp_path: Path) -> None:
    process = subprocess.Popen([sys.executable, "-c", "pass"])
    process.wait()
    path = tmp_path / "cmore.lock"
    path.write_text(f"other run (pid {process.pid}, 2026-12-17T10:00:00)\n", encoding="utf-8")
    with pytest.raises(cd.LockHeldError, match=f"No process with pid {process.pid} runs"):
        cd.CmoreLock(path, "tester").acquire()
    assert path.exists()


def test_lock_deletes_its_file_when_the_line_cannot_be_written(tmp_path: Path) -> None:
    path = tmp_path / "cmore.lock"
    lock = cd.CmoreLock(path, "\udcff")  # A lone surrogate has no UTF-8 form
    with pytest.raises(UnicodeEncodeError):
        lock.acquire()
    assert lock_files(tmp_path) == []
    lock.release()
    assert lock_files(tmp_path) == []


def test_lock_deletes_its_file_when_it_cannot_be_opened(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise OSError("refused")

    monkeypatch.setattr(cd.os, "fdopen", refuse)
    path = tmp_path / "cmore.lock"
    with pytest.raises(OSError, match="refused"):
        cd.CmoreLock(path, "tester").acquire()
    assert not path.exists()


def test_default_lock_path_is_next_to_the_main_checkout() -> None:
    path = cd.default_lock_path()
    assert path.parts[-3:] == ("pycmore-wt", ".bob", "cmore.lock")


def test_two_runs_hold_the_lock_and_a_third_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "cmore.lock"
    with cd.CmoreLock(path, "run one"):
        with cd.CmoreLock(path, "run two") as two:
            assert lock_files(tmp_path) == ["cmore.lock", "cmore1.lock", "cmore2.lock"]
            assert (tmp_path / "cmore2.lock").read_text(encoding="utf-8") == two.line + "\n"
            with pytest.raises(cd.LockHeldError, match="run one.*run two"):
                cd.CmoreLock(path, "run three").acquire()
        assert lock_files(tmp_path) == ["cmore.lock", "cmore1.lock"]
    assert lock_files(tmp_path) == []


def test_runs_that_ask_at_the_same_time_never_share_a_slot(tmp_path: Path) -> None:
    path = tmp_path / "cmore.lock"
    guard, active, most, taken = threading.Lock(), 0, 0, 0

    def worker(number: int) -> None:
        nonlocal active, most, taken
        for _ in range(25):
            try:
                with cd.CmoreLock(path, f"run {number}"):
                    with guard:
                        active, taken = active + 1, taken + 1
                        most = max(most, active)
                        assert path.exists()
                    time.sleep(0.001)
                    with guard:
                        active -= 1
            except cd.LockHeldError:
                pass

    with ThreadPoolExecutor(4) as pool:
        for done in [pool.submit(worker, number) for number in range(4)]:
            done.result(timeout=60)
    assert taken and 1 <= most <= 2
    assert lock_files(tmp_path) == []


def acquire_like_old_code(path: Path) -> None:
    """Take the lock as branches do that know only ``cmore.lock``."""
    os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY))


def test_old_code_cannot_start_while_a_slot_is_taken(tmp_path: Path) -> None:
    path = tmp_path / "cmore.lock"
    first, second = cd.CmoreLock(path, "run one"), cd.CmoreLock(path, "run two")
    first.acquire()
    second.acquire()
    first.release()  # The run in the second slot goes on alone.
    with pytest.raises(FileExistsError):
        acquire_like_old_code(path)
    second.release()
    acquire_like_old_code(path)


@pytest.mark.parametrize("text", ["", "old run\n"])
@pytest.mark.parametrize("kind", [{}, {"alone": True}, {"micro": True}])
def test_no_run_starts_beside_old_code_or_a_lock_made_by_hand(
    tmp_path: Path, text: str, kind: dict[str, bool]
) -> None:
    path = tmp_path / "cmore.lock"
    acquire_like_old_code(path)
    path.write_text(text, encoding="utf-8")
    with pytest.raises(cd.LockHeldError, match="cmore.lock exists"):
        cd.CmoreLock(path, "tester", **kind).acquire()
    assert lock_files(tmp_path) == ["cmore.lock"]
    assert path.read_text(encoding="utf-8") == text


def test_a_run_that_must_be_alone_takes_every_slot_or_none(tmp_path: Path) -> None:
    path = tmp_path / "cmore.lock"
    with cd.CmoreLock(path, "alone", alone=True):
        assert lock_files(tmp_path) == ["cmore.lock", "cmore1.lock", "cmore2.lock"]
        with pytest.raises(cd.LockHeldError):
            cd.CmoreLock(path, "other").acquire()
    assert lock_files(tmp_path) == []
    with cd.CmoreLock(path, "other run", micro=True):  # It takes the second slot.
        lock = cd.CmoreLock(path, "alone", alone=True)
        with pytest.raises(cd.LockHeldError, match="'other run"):
            lock.acquire()
        assert not lock.held
        assert lock_files(tmp_path) == ["cmore.lock", "cmore2.lock"]


DEVTOOLS = str(Path(cd.__file__).parent)
CRASH_WITH_A_SLOT = """
import os, pathlib, sys
sys.path.insert(0, sys.argv[1])
import cmore_desktop as cd
cd.CmoreLock(pathlib.Path(sys.argv[2]), sys.argv[3]).acquire()
os._exit(7)
"""


def crash(path: Path, owner: str) -> str:
    """Take a slot of the lock *path* in a process that then ends without freeing it. Return the line in the
    slot."""
    command = [sys.executable, "-c", CRASH_WITH_A_SLOT, DEVTOOLS, str(path), owner]
    before = {slot: cd._read_line(slot) for slot in cd.lock_slots(path)}
    assert subprocess.run(command).returncode == 7
    [line] = [new for slot in before if (new := cd._read_line(slot)) != before[slot]]
    assert line is not None
    return line


@pytest.mark.parametrize("kind", [{}, {"alone": True}, {"micro": True}])
def test_a_run_takes_over_the_slots_of_runs_that_have_ended(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], kind: dict[str, bool]
) -> None:
    path = tmp_path / "cmore.lock"
    with cd.CmoreLock(path, "keeps the first slot"):  # So the two runs end in different slots.
        two = crash(path, "run two")
    one = crash(path, "run one")
    assert lock_files(tmp_path) == ["cmore.lock", "cmore1.lock", "cmore2.lock"]
    with cd.CmoreLock(path, "run three", **kind) as lock:
        lines = [cd._read_line(slot) for slot in cd.lock_slots(path)]
        with pytest.raises(cd.LockHeldError) if "alone" in kind else nullcontext():
            with cd.CmoreLock(path, "run four"):  # It takes the other slot over.
                pass
    assert (
        lines
        == {
            "": [lock.line, two],
            "alone": [lock.line, lock.line],
            "micro": [one, lock.line],
        }["".join(kind)]
    )
    said = capsys.readouterr().err.splitlines()
    assert len(said) == 2
    for number, line in ((1, one), (2, two)):
        text = (
            f"The run {line!r} has ended. Deleted its lock file {tmp_path / f'cmore{number}.lock'}."
        )
        assert text in said
    assert lock_files(tmp_path) == []


def test_only_one_of_many_runs_takes_over_a_slot(tmp_path: Path) -> None:
    path = tmp_path / "cmore.lock"
    for _ in range(3):
        with cd.CmoreLock(path, "keeps the first slot"):
            dead = crash(path, "dead run")
            start = threading.Barrier(4)

            def worker(number: int, start: threading.Barrier = start) -> cd.CmoreLock | None:
                lock = cd.CmoreLock(path, f"run {number}")
                start.wait(timeout=30)
                try:
                    lock.acquire()
                except cd.LockHeldError:
                    return None
                return lock

            with ThreadPoolExecutor(4) as pool:
                [taken] = [lock for lock in pool.map(worker, range(4)) if lock is not None]
            assert cd._read_line(tmp_path / "cmore2.lock") == taken.line != dead
            taken.release()
    assert lock_files(tmp_path) == []


@pytest.mark.parametrize(
    "text",
    [
        "",
        "someone else",
        "run (pid , 2026-12-17T10:00:00)",
        "run (pid {dead}, 2026-12-17T10:00:00) and more",
        "run (pid {live}, 2026-12-17T10:00:00)",
    ],
)
def test_a_run_leaves_a_slot_alone_that_may_be_in_use(tmp_path: Path, text: str) -> None:
    process = subprocess.Popen([sys.executable, "-c", "pass"])
    process.wait()
    text = text.format(dead=process.pid, live=os.getpid())
    path = tmp_path / "cmore.lock"
    (tmp_path / "cmore1.lock").write_text(text, encoding="utf-8")
    with cd.CmoreLock(path, "run two"):
        with pytest.raises(cd.LockHeldError, match=r"cmore1.lock.*cmore2.lock") as caught:
            cd.CmoreLock(path, "run three").acquire()
    live = f"(pid {os.getpid()}," in text
    advice = f"A process with pid {os.getpid()} runs" if live else "If no run is under way"
    assert advice in str(caught.value)
    assert (tmp_path / "cmore1.lock").read_text(encoding="utf-8") == text


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows keeps an open file")
def test_a_slot_of_an_ended_run_that_windows_cannot_delete_stays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cd, "_DELETE_TIMEOUT", 0.1)
    path = tmp_path / "cmore.lock"
    crash(path, "dead run")
    with (tmp_path / "cmore1.lock").open(encoding="utf-8"):
        with cd.CmoreLock(path, "live run"):  # It takes the second slot.
            with pytest.raises(cd.LockHeldError) as caught:
                cd.CmoreLock(path, "tester").acquire()
    dead, live = str(caught.value).split(" C-more is in use: ")
    assert "cmore1.lock" in dead and dead.endswith("without freeing the lock. Delete this file.")
    assert "cmore2.lock" in live and "elete" not in live
    assert "If no run is under way" not in dead
    assert capsys.readouterr().err == ""


CRASH_WITH_A_CHILD = """
import os, pathlib, subprocess, sys
sys.path.insert(0, sys.argv[1])
import cmore_desktop as cd
cd.CmoreLock(pathlib.Path(sys.argv[2]), "dead run").acquire()
code = "import os, time; print(os.getpid(), flush=True); time.sleep(120)"
child = subprocess.Popen([sys._base_executable, "-c", code], stdout=subprocess.PIPE, text=True)
print(child.stdout.readline(), flush=True)
os._exit(7)
"""


@pytest.mark.skipif(sys.platform != "win32", reason="EA-PGM runs only on Windows")
def test_a_slot_stays_taken_while_a_process_of_the_ended_run_runs(tmp_path: Path) -> None:
    path = tmp_path / "cmore.lock"
    command = [sys.executable, "-c", CRASH_WITH_A_CHILD, DEVTOOLS, str(path)]
    done = subprocess.run(command, stdout=subprocess.PIPE, text=True)
    assert done.returncode == 7
    child, run = int(done.stdout), cd._holder(cd._read_line(tmp_path / "cmore1.lock"))
    assert run is not None
    lock = cd.CmoreLock(path, "alone", alone=True)
    try:
        with pytest.raises(cd.LockHeldError) as caught:
            lock.acquire()
        message = str(caught.value)
        assert f"still runs (pid {child})" in message
        assert "elete" not in message
        assert ended_runs.pid_runs(child)
    finally:
        os.kill(child, signal.SIGTERM)
    end = time.monotonic() + 30
    while ended_runs.left_by(run):
        assert time.monotonic() < end
        time.sleep(0.05)
    with lock:
        pass


def test_a_slot_stays_taken_if_windows_does_not_list_the_processes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail() -> dict[int, int]:
        raise OSError("no list")

    path = tmp_path / "cmore.lock"
    crash(path, "dead run")
    monkeypatch.setattr(ended_runs, "_processes", fail)
    with cd.CmoreLock(path, "live run"):  # It takes the second slot.
        with pytest.raises(cd.LockHeldError, match="does not say .* no list"):
            cd.CmoreLock(path, "tester").acquire()


def test_the_lock_gives_up_when_another_run_does_not_let_go(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "cmore.lock"
    monkeypatch.setattr(cd, "_SLOTS_TIMEOUT", 0.0)
    with cd._slots_locked(path):
        with pytest.raises(TimeoutError, match="cmore.slots"):
            cd.CmoreLock(path, "tester").acquire()
    assert lock_files(tmp_path) == []


def test_two_sessions_go_on_at_the_same_time_and_end_only_their_own_ea_pgm(tmp_path: Path) -> None:
    path = tmp_path / "cmore.lock"
    one, two = FakeDesktop(), FakeDesktop()
    session = partial(cd.cmore_session, lock_path=path, exe=EXE)
    with session("run one", desktop_factory=lambda: one):
        with session("run two", desktop_factory=lambda: two):
            assert (len(one.started), len(two.started)) == (1, 1)
            with pytest.raises(cd.LockHeldError, match="run one.*run two"):
                with session("run three", desktop_factory=lambda: pytest.fail("a desktop")):
                    pytest.fail("the session started")
        assert (one.shutdowns, two.shutdowns) == (0, 1)
    assert (one.shutdowns, two.shutdowns) == (1, 1)
    assert lock_files(tmp_path) == []


def test_a_run_of_ea1_pgm_tries_the_last_slot_first(tmp_path: Path) -> None:
    path = tmp_path / "cmore.lock"
    fake = FakeDesktop(version=(4, 51, 0, 0), folder=cd.MICRO.folder)
    session = partial(
        cd.cmore_session, lock_path=path, editor=cd.MICRO, desktop_factory=lambda: fake
    )
    with cd.CmoreLock(path, "first micro run", micro=True):
        assert lock_files(tmp_path) == ["cmore.lock", "cmore2.lock"]
        with cd.CmoreLock(path, "second micro run", micro=True):
            assert lock_files(tmp_path) == ["cmore.lock", "cmore1.lock", "cmore2.lock"]
            with pytest.raises(cd.LockHeldError, match="first micro run"):
                with session("third micro run"):
                    pytest.fail("the session started")
        with cd.CmoreLock(path, "a run of 9.03") as held:
            with pytest.raises(ValueError, match="micro=True"):
                with session("micro", held=held):
                    pytest.fail("the session started")
    assert fake.started == []


def test_a_lock_frees_its_other_slot_when_one_cannot_be_freed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path, second = tmp_path / "cmore.lock", tmp_path / "cmore2.lock"
    lock = cd.CmoreLock(path, "alone", alone=True)
    lock.acquire()
    second.unlink()
    second.mkdir()  # Reading a folder as a file raises an OSError.
    monkeypatch.setattr(cd, "_DELETE_TIMEOUT", 0.0)
    with pytest.raises(OSError):
        lock.release()
    assert lock_files(tmp_path) == ["cmore.lock", "cmore2.lock"]
    second.rmdir()
    assert lock.held
    lock.release()
    assert lock_files(tmp_path) == [] and not lock.held


@pytest.mark.parametrize("name", ["cmore1.lock", "cmore.lock"])
def test_a_release_waits_while_another_process_reads_a_lock_file(tmp_path: Path, name: str) -> None:
    lock = cd.CmoreLock(tmp_path / "cmore.lock", "tester")
    lock.acquire()
    file = (tmp_path / name).open(encoding="utf-8")
    timer = threading.Timer(0.3, file.close)
    timer.start()
    try:
        lock.release()
    finally:
        timer.join()
    assert lock_files(tmp_path) == [] and not lock.held


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows keeps an open file")
def test_a_release_that_failed_can_be_repeated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cd, "_DELETE_TIMEOUT", 0.1)
    lock = cd.CmoreLock(tmp_path / "cmore.lock", "tester")
    lock.acquire()
    with (tmp_path / "cmore1.lock").open(encoding="utf-8"):
        with pytest.raises(PermissionError):
            lock.release()
        assert lock.held
    lock.release()
    assert lock_files(tmp_path) == [] and not lock.held


# ---------------------------------------------------------------- the turn to start EA-PGM


def test_only_one_run_has_the_turn_to_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "cmore.lock"
    first, second = cd.StartTurn(path), cd.StartTurn(path)
    first.acquire()
    monkeypatch.setattr(cd, "_TURN_TIMEOUT", 0.0)
    with pytest.raises(cd.StartTimeoutError, match="Another run kept the turn"):
        second.acquire()
    first.release()
    first.release()
    with second, pytest.raises(cd.StartTimeoutError):
        first.acquire()


def test_the_turn_of_a_process_that_ended_is_free(tmp_path: Path) -> None:
    path = tmp_path / "cmore.lock"
    code = (
        "import os, sys, pathlib; sys.path.insert(0, sys.argv[1]); import cmore_desktop as cd;"
        "cd._frame_delay = lambda timeout: 0.0;"
        "cd.StartTurn(pathlib.Path(sys.argv[2])).acquire(); os._exit(7)"
    )
    devtools = str(Path(cd.__file__).parent)
    assert subprocess.run([sys.executable, "-c", code, devtools, str(path)]).returncode == 7
    with cd.StartTurn(path):
        pass


@pytest.mark.skipif(sys.platform != "win32", reason="asks the Desktop Window Manager of Windows")
def test_the_window_manager_answers_a_call_about_a_window() -> None:
    delay = ask_window_manager(30.0)
    assert delay is not None and 0 <= delay <= 30


def test_a_run_waits_until_the_window_manager_answers_quickly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    delays = [None, 3.5, 0.002]
    monkeypatch.setattr(cd, "_frame_delay", lambda timeout: delays.pop(0))
    monkeypatch.setattr(cd.time, "sleep", lambda seconds: None)
    with cd.StartTurn(tmp_path / "cmore.lock"):
        assert delays == []


def test_a_session_starts_nothing_while_the_window_manager_is_slow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "cmore.lock"
    fake = FakeDesktop()
    monkeypatch.setattr(cd, "_frame_delay", lambda timeout: None)
    monkeypatch.setattr(cd, "_TURN_TIMEOUT", 0.0)
    with pytest.raises(cd.StartTimeoutError, match="Desktop Window Manager"):
        with cd.cmore_session("tester", lock_path=path, exe=EXE, desktop_factory=lambda: fake):
            pytest.fail("the session started")
    assert fake.started == [] and not path.exists()
    monkeypatch.setattr(cd, "_frame_delay", lambda timeout: 0.0)
    with cd.StartTurn(path):  # The session gave the turn back.
        pass


def _start_window(title: str, *, enabled: bool = True, cls: str = "Afx:1") -> cd.Window:
    return cd.Window(hwnd=1, cls=cls, title=title, owner=0, enabled=enabled, rect=(0, 0, 1, 1))


@pytest.mark.parametrize(
    "last",
    [_start_window("Start a Project : Version 9.03 ", cls="#32770"), _start_window(cd.CM5.title)],
    ids=["dialog", "main frame"],
)
def test_a_session_keeps_its_turn_until_ea_pgm_has_started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, last: cd.Window
) -> None:
    path = tmp_path / "cmore.lock"
    fake = FakeDesktop()
    # A splash window, and then the main frame before its first dialog.
    shown = [[], [_start_window("")], [_start_window(cd.CM5.title, enabled=False)], [last]]
    monkeypatch.setattr(cd, "_SHOWN_TIMEOUT", 60.0)
    monkeypatch.setattr(cd.time, "sleep", lambda seconds: None)
    taken = []

    def windows(pid: int) -> list[cd.Window]:
        fd = os.open(cd.StartTurn(path).path, os.O_RDWR)
        try:
            taken.append(not cd._try_lock(fd))
        finally:
            os.close(fd)
        return shown.pop(0)

    monkeypatch.setattr(fake, "windows", windows)
    with cd.cmore_session("tester", lock_path=path, exe=EXE, desktop_factory=lambda: fake):
        assert taken == [True] * 4 and shown == []
        with cd.StartTurn(path):  # Another run can start its EA-PGM.
            pass


def test_a_session_does_not_wait_for_the_windows_of_an_ea_pgm_that_ended(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cd, "_SHOWN_TIMEOUT", 60.0)
    fake = FakeDesktop()
    monkeypatch.setattr(fake, "alive", lambda pid: False)
    begin = time.monotonic()
    with cd.cmore_session(
        "tester", lock_path=tmp_path / "lock", exe=EXE, desktop_factory=lambda: fake
    ):
        assert time.monotonic() - begin < 30


# ---------------------------------------------------------------- the session


@pytest.fixture
def temp_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Stand in for the user's %TEMP%, where a session makes its temp folder."""
    root = tmp_path / "user temp"
    root.mkdir()
    monkeypatch.setattr(_hidden.tempfile, "tempdir", str(root))
    return root


def test_session_launches_then_shuts_down_and_frees_the_lock(tmp_path: Path) -> None:
    path = tmp_path / "cmore.lock"
    fake = FakeDesktop()
    with cd.cmore_session("tester", lock_path=path, exe=EXE, desktop_factory=lambda: fake) as (
        desktop,
        pid,
    ):
        assert desktop is fake
        assert pid == 4242
        assert path.exists()
    assert fake.shutdowns == 1
    assert not path.exists()


def test_session_shuts_down_and_frees_the_lock_on_an_error(tmp_path: Path) -> None:
    path = tmp_path / "cmore.lock"
    fake = FakeDesktop()
    with pytest.raises(ValueError, match="boom"):
        with cd.cmore_session("tester", lock_path=path, exe=EXE, desktop_factory=lambda: fake):
            raise ValueError("boom")
    assert fake.shutdowns == 1
    assert not path.exists()


def test_session_runs_beside_another_ea_pgm_and_says_so(tmp_path: Path) -> None:
    path = tmp_path / "cmore.lock"
    fake = FakeDesktop(running=[99])
    with cd.cmore_session("tester", lock_path=path, exe=EXE, desktop_factory=lambda: fake):
        assert fake.started == [EXE]
        assert fake.other_ea_pgm
    assert fake.shutdowns == 1


def test_session_notes_an_ea_pgm_that_started_later_but_not_its_own(tmp_path: Path) -> None:
    path = tmp_path / "cmore.lock"
    for later, noted in (([4242], False), ([4242, 99], True)):
        fake = FakeDesktop()
        with cd.cmore_session("t", lock_path=path, exe=EXE, desktop_factory=lambda f=fake: f):
            assert not fake.other_ea_pgm
            fake.running = later
        assert fake.other_ea_pgm is noted


def test_session_gives_ea_pgm_a_new_temp_folder_and_deletes_only_that(
    tmp_path: Path, temp_root: Path
) -> None:
    # The working folder of the user's EA-PGM.
    theirs = temp_root / "CMv9 (00ABCDEF)" / "EA_.mdb"
    theirs.parent.mkdir()
    theirs.write_bytes(b"the user's project")
    used = []
    for _ in range(2):
        fake = FakeDesktop(running=[99])
        with cd.cmore_session(
            "tester", lock_path=tmp_path / "lock", exe=EXE, desktop_factory=lambda f=fake: f
        ):
            folder = fake.temp_folder
            assert folder is not None
            assert folder.parent == temp_root.resolve()
            assert not folder.name.startswith("CMv9")
            assert (folder / "CMv9 (00000100)").is_dir()
            used.append(folder)
        assert not folder.exists()
    assert used[0] != used[1]
    assert [p.name for p in temp_root.iterdir()] == ["CMv9 (00ABCDEF)"]
    assert theirs.read_bytes() == b"the user's project"


def dead_pid() -> int:
    process = subprocess.Popen([sys.executable, "-c", "pass"])
    process.wait()
    return process.pid


def old_folder(root: Path, number: int, pid: int | None) -> Path:
    """Make the temp folder of a session. If *pid* is None, no marker file names its run."""
    folder = root / f"pycmore-ea-{number:016x}"
    (folder / "CMv9 (00000100)" / "Panel").mkdir(parents=True)
    file = folder / "CMv9 (00000100)" / "EA_.mdb"
    file.write_bytes(b"project")
    file.chmod(0o444)
    (folder / "log.txt").write_bytes(b"x")
    if pid is not None:
        ended_runs.mark_temp_folder(folder)
        marker = folder / "pycmore-run.txt"
        ours, theirs = (f"(pid {each})".encode() for each in (os.getpid(), pid))
        marker.write_bytes(marker.read_bytes().replace(ours, theirs))
    return folder


windows_only = pytest.mark.skipif(sys.platform != "win32", reason="the runner needs Windows")


def tidy(tmp_path: Path) -> None:
    """Run a session, which first deletes the temp folders of ended runs."""
    fake = FakeDesktop()
    with cd.cmore_session(
        "tester", lock_path=tmp_path / "lock", exe=EXE, desktop_factory=lambda: fake
    ):
        assert fake.temp_folder is not None
        assert ended_runs._maker(fake.temp_folder) == os.getpid()


@windows_only
def test_session_deletes_the_temp_folders_of_ended_runs_only(
    tmp_path: Path, temp_root: Path
) -> None:
    dead = dead_pid()
    gone = [old_folder(temp_root, number, dead) for number in range(3)]
    kept = [old_folder(temp_root, 10, None), old_folder(temp_root, 11, os.getpid())]
    # The user's open project, and folders whose names no session makes.
    for number, name in enumerate(
        ("CMv9 (00ABCDEF)", "pycmore-ea-notes", "pycmore-convert-abcdefgh"), start=20
    ):
        kept.append(old_folder(temp_root, number, dead).rename(temp_root / name))
    changed = old_folder(temp_root, 30, dead)
    with (changed / "pycmore-run.txt").open("a", encoding="ascii") as file:
        file.write("A note of the user.")
    kept.append(changed)
    before = {path: sorted(path.rglob("*")) for path in kept}
    tidy(tmp_path)
    assert not any(folder.exists() for folder in gone)
    assert sorted(temp_root.iterdir()) == sorted(kept)
    assert {path: sorted(path.rglob("*")) for path in kept} == before


@windows_only
@pytest.mark.parametrize("use", ["open(sys.argv[1])", "os.chdir(os.path.dirname(sys.argv[1]))"])
def test_session_leaves_a_temp_folder_that_a_process_uses(
    tmp_path: Path, temp_root: Path, use: str
) -> None:
    folder = old_folder(temp_root, 1, dead_pid())
    files = sorted(folder.rglob("*"))
    code = f"import os, sys; used = {use}; print('uses it', flush=True); input()"
    command = [sys.executable, "-c", code, str(folder / "CMv9 (00000100)" / "EA_.mdb")]
    with subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    ) as process:
        assert process.stdout is not None
        assert process.stdout.readline() == "uses it\n"
        tidy(tmp_path)
        assert sorted(folder.rglob("*")) == files
        process.communicate("\n")
    tidy(tmp_path)
    assert list(temp_root.iterdir()) == []


@windows_only
def test_session_leaves_the_temp_folder_of_an_ea_pgm_that_outlived_its_run(
    tmp_path: Path, temp_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = dead_pid()
    folder = old_folder(temp_root, 1, run)
    # The EA-PGM with pid 70 comes from the run through a process that still runs.
    # Windows used pid 80 again, so 80 and 81 each seem to come from the other.
    listed = {70: 60, 60: run, 80: 81, 81: 80}
    monkeypatch.setattr(ended_runs, "_processes", lambda: listed)
    assert ended_runs.left_by(run) == [60, 70]
    tidy(tmp_path)
    assert folder.is_dir()
    del listed[70], listed[60]
    tidy(tmp_path)
    assert not folder.exists()


@windows_only
def test_a_later_session_goes_on_with_a_folder_that_was_not_deleted_completely(
    tmp_path: Path, temp_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = old_folder(temp_root, 1, dead_pid())

    def refuse(folder: Path) -> None:
        raise PermissionError("in use")

    with monkeypatch.context() as patched:
        patched.setattr(_hidden, "_delete_tree", refuse)
        ended_runs.remove_temp_folders()
    [left] = temp_root.iterdir()
    assert left != folder and (left / "pycmore-run.txt").is_file()
    tidy(tmp_path)
    assert list(temp_root.iterdir()) == []


def test_session_waits_for_the_working_folder_of_its_editor(
    tmp_path: Path, temp_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_hidden, "_ISOLATION_TIMEOUT", 0.0)

    def run(folder: str) -> list[Path]:
        fake = FakeDesktop(version=(6, 80, 0, 0), folder=folder)
        with cd.cmore_session(
            "tester", lock_path=tmp_path / "lock", editor=cd.EA9, desktop_factory=lambda: fake
        ):
            return fake.started

    assert run("EA9") == [cd.EA9.exe]
    with pytest.raises(cd.IsolationError, match="made no EA9 folder"):
        run("CMv9")


@pytest.mark.parametrize("running", [[], [99]])
def test_session_ends_an_ea_pgm_that_is_not_isolated(
    tmp_path: Path, temp_root: Path, monkeypatch: pytest.MonkeyPatch, running: list[int]
) -> None:
    monkeypatch.setattr(_hidden, "_ISOLATION_TIMEOUT", 0.0)
    # A CMv9 folder in the user's %TEMP% is no proof of isolation.
    (temp_root / "CMv9 (00ABCDEF)").mkdir()
    path = tmp_path / "cmore.lock"
    fake = FakeDesktop(running=running, isolated=False)
    with pytest.raises(cd.IsolationError, match="made no CMv9 folder") as caught:
        with cd.cmore_session("tester", lock_path=path, exe=EXE, desktop_factory=lambda: fake):
            pytest.fail("the session yielded")
    assert ("Check the project" in str(caught.value)) is bool(running)
    assert fake.shutdowns == 1
    assert fake.commands == [] and fake.clicks == [] and fake.texts == []
    assert [p.name for p in temp_root.iterdir()] == ["CMv9 (00ABCDEF)"]
    assert not path.exists()


def test_session_stops_if_ea_pgm_ends_before_it_is_isolated(
    tmp_path: Path, temp_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeDesktop(isolated=False)
    monkeypatch.setattr(fake, "alive", lambda pid: False)
    with pytest.raises(cd.IsolationError, match="ended before"):
        with cd.cmore_session(
            "tester", lock_path=tmp_path / "lock", exe=EXE, desktop_factory=lambda: fake
        ):
            pytest.fail("the session yielded")
    assert list(temp_root.iterdir()) == []


def test_session_retries_then_reports_a_temp_folder_that_it_cannot_delete(
    tmp_path: Path, temp_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = _hidden._delete_tree
    failures = [PermissionError("in use")]

    def delete_tree(folder: Path) -> None:
        if failures:
            raise failures.pop()
        real(folder)

    monkeypatch.setattr(_hidden, "_delete_tree", delete_tree)
    path = tmp_path / "cmore.lock"
    fakes = [FakeDesktop(), FakeDesktop()]
    with cd.cmore_session("tester", lock_path=path, exe=EXE, desktop_factory=lambda: fakes[0]):
        pass
    assert list(temp_root.iterdir()) == []
    failures = [PermissionError("in use")]
    monkeypatch.setattr(_hidden, "_REMOVE_TIMEOUT", 0.0)
    with pytest.raises(cd.DesktopError, match="Delete it by hand"):
        with cd.cmore_session("tester", lock_path=path, exe=EXE, desktop_factory=lambda: fakes[1]):
            pass
    assert not path.exists()


def test_session_deletes_a_read_only_file_in_its_temp_folder(
    tmp_path: Path, temp_root: Path
) -> None:
    fake = FakeDesktop()
    with cd.cmore_session(
        "tester", lock_path=tmp_path / "lock", exe=EXE, desktop_factory=lambda: fake
    ):
        assert fake.temp_folder is not None
        file = fake.temp_folder / "CMv9 (00000100)" / "read only.txt"
        file.write_bytes(b"x")
        file.chmod(0o444)
    assert list(temp_root.iterdir()) == []


@pytest.mark.parametrize("kind", [ValueError, KeyboardInterrupt])
@pytest.mark.parametrize("failing", ["shutdown", "delete"])
def test_a_failed_cleanup_does_not_replace_the_error_in_flight(
    tmp_path: Path,
    temp_root: Path,
    monkeypatch: pytest.MonkeyPatch,
    kind: type[BaseException],
    failing: str,
) -> None:
    def refuse(folder: Path) -> None:
        raise PermissionError("in use")

    error = kind("boom")
    fake = FakeDesktop()
    if failing == "shutdown":
        fake.shutdown_error = cd.DesktopError("still ran")
    else:
        monkeypatch.setattr(_hidden, "_delete_tree", refuse)
        monkeypatch.setattr(_hidden, "_REMOVE_TIMEOUT", 0.0)
    path = tmp_path / "cmore.lock"
    with pytest.raises(kind, match="boom") as caught:
        with cd.cmore_session("tester", lock_path=path, exe=EXE, desktop_factory=lambda: fake):
            raise error
    assert caught.value is error
    [note] = error.__notes__
    assert ("still ran" if failing == "shutdown" else "Delete it by hand") in note
    # Either way the folder is still there, and the note says where.
    assert fake.temp_folder is not None and fake.temp_folder.is_dir()
    assert str(fake.temp_folder) in note
    assert ("pid 4242" in note) is (failing == "shutdown")
    assert not path.exists()


def test_a_lock_that_cannot_be_freed_does_not_replace_the_error_in_flight(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(self: cd.CmoreLock) -> None:
        raise PermissionError("in use")

    monkeypatch.setattr(cd.CmoreLock, "release", refuse)
    with pytest.raises(ValueError, match="boom") as caught:
        with cd.CmoreLock(tmp_path / "cmore.lock", "tester"):
            raise ValueError("boom")
    assert "was not freed" in caught.value.__notes__[0]


def test_a_desktop_that_needs_to_be_alone_refuses_while_ea_pgm_runs(tmp_path: Path) -> None:
    path = tmp_path / "cmore.lock"
    fake = FakeDesktop(running=[99])
    fake.refuses_other_ea_pgm = True
    with pytest.raises(cd.CmoreRunningError, match="pid 99") as caught:
        with cd.cmore_session("tester", lock_path=path, exe=EXE, desktop_factory=lambda: fake):
            pytest.fail("the session started")
    # The EA-PGM is not the runner's, so the message must not ask the reader to end it.
    assert "did not start it" in str(caught.value)
    assert "close" not in str(caught.value).casefold()
    assert fake.started == []
    assert fake.shutdowns == 1
    assert not path.exists()


def test_session_refuses_another_version_and_frees_the_lock(tmp_path: Path) -> None:
    path = tmp_path / "cmore.lock"
    fake = FakeDesktop(version=(9, 2, 0, 0))
    with pytest.raises(cd.VersionError):
        with cd.cmore_session("tester", lock_path=path, exe=EXE, desktop_factory=lambda: fake):
            pytest.fail("the session started")
    assert fake.started == []
    assert fake.shutdowns == 1
    assert not path.exists()


def test_session_frees_the_lock_when_shutdown_fails(tmp_path: Path, temp_root: Path) -> None:
    path = tmp_path / "cmore.lock"
    fake = FakeDesktop(shutdown_error=cd.DesktopError("1 process(es) still run"))
    with pytest.raises(cd.DesktopError, match="still run") as caught:
        with cd.cmore_session("tester", lock_path=path, exe=EXE, desktop_factory=lambda: fake):
            pass
    assert fake.shutdowns == 1
    assert not path.exists()
    # A process that still runs may use its temp folder, so the folder stays.
    assert fake.temp_folder is not None and fake.temp_folder.is_dir()
    assert str(fake.temp_folder) in str(caught.value)
    assert "pid 4242" in str(caught.value)


def test_session_frees_the_lock_when_the_desktop_cannot_be_made(tmp_path: Path) -> None:
    path = tmp_path / "cmore.lock"

    def factory() -> FakeDesktop:
        raise cd.DesktopError("CreateDesktop failed")

    with pytest.raises(cd.DesktopError, match="CreateDesktop"):
        with cd.cmore_session("tester", lock_path=path, exe=EXE, desktop_factory=factory):
            pytest.fail("the session started")
    assert not path.exists()


def test_session_starts_nothing_while_the_lock_is_held(tmp_path: Path) -> None:
    path = tmp_path / "cmore.lock"
    path.write_text("other run\n", encoding="utf-8")
    made: list[FakeDesktop] = []

    def factory() -> FakeDesktop:
        made.append(FakeDesktop())
        return made[-1]

    with pytest.raises(cd.LockHeldError):
        with cd.cmore_session("tester", lock_path=path, exe=EXE, desktop_factory=factory):
            pytest.fail("the session started")
    assert made == []
    assert path.read_text(encoding="utf-8") == "other run\n"


def test_sessions_under_a_held_lock_neither_take_nor_free_it(tmp_path: Path) -> None:
    path = tmp_path / "cmore.lock"
    fakes = [FakeDesktop(), FakeDesktop()]
    with cd.CmoreLock(path, "tester") as held:
        line = path.read_text(encoding="utf-8")
        for fake in fakes:
            with cd.cmore_session("other", exe=EXE, desktop_factory=lambda f=fake: f, held=held):
                assert path.read_text(encoding="utf-8") == line
            assert fake.shutdowns == 1
            assert path.read_text(encoding="utf-8") == line
    assert not path.exists()


def test_a_session_refuses_a_held_lock_that_is_not_acquired(tmp_path: Path) -> None:
    lock = cd.CmoreLock(tmp_path / "cmore.lock", "tester")
    made: list[FakeDesktop] = []

    def factory() -> FakeDesktop:
        made.append(FakeDesktop())
        return made[-1]

    with pytest.raises(ValueError, match="not acquired"):
        with cd.cmore_session("tester", exe=EXE, desktop_factory=factory, held=lock):
            pytest.fail("the session started")
    assert made == []


def test_environment_block_replaces_temp_and_tmp_and_sorts_by_name() -> None:
    environment = {"tmp": "old", "Path": "P", "TEMP": "old", "a": "1=2", "B": ""}
    block = cd.environment_block(environment, Path("T"))
    assert block == "a=1=2\0B=\0Path=P\0TEMP=T\0TMP=T\0"


@pytest.mark.skipif(sys.platform != "win32", reason="Win32Desktop runs only on Windows")
def test_shutdown_names_each_process_that_still_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Python stands in for EA-PGM. It starts a child, as EA-PGM starts WebView2.
    script = """
import os, subprocess, sys, time
from pathlib import Path
out = Path(os.environ["PYCMORE_TEST_OUT"])
if "PYCMORE_TEST_CHILD" not in os.environ:
    child = subprocess.Popen([sys.executable], env={**os.environ, "PYCMORE_TEST_CHILD": "1"})
    part = out.with_suffix(".part")
    part.write_text(f"{os.getpid()} {child.pid}", encoding="utf-8")
    part.replace(out)
time.sleep(60)
"""
    (tmp_path / "sitecustomize.py").write_text(script, encoding="utf-8")
    out = tmp_path / "pids.txt"
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    monkeypatch.setenv("PYCMORE_TEST_OUT", str(out))
    monkeypatch.setattr(_hidden, "_SHUTDOWN_TIMEOUT", 1.0)
    desktop = cd.Win32Desktop()
    desktop.watch = cd.cmore_network.Watch(tmp_path)
    try:
        pid = desktop._launch(Path(sys.executable), tmp_path)
        end = cd.time.monotonic() + 30
        while not out.exists():
            assert cd.time.monotonic() < end, "the process did not start its child"
            cd.time.sleep(0.05)
        started = {pid, *map(int, out.read_text(encoding="utf-8").split())}
        assert started <= desktop._job_pids()
        # The processes do not end when the runner ends them.
        monkeypatch.setattr(desktop, "_end_processes", lambda: None)
        with pytest.raises(cd.DesktopError) as caught:
            desktop.shutdown()
    finally:
        desktop.shutdown()
    message = str(caught.value)
    for each in started:
        assert f"pid {each} ({Path(sys.executable).name})" in message
    assert str(os.getpid()) not in cd.re.findall(r"pid (\d+)", message)
    assert "Do not end any other EA-PGM.exe" in message


@pytest.mark.skipif(sys.platform != "win32", reason="Win32Desktop runs only on Windows")
def test_win32_desktop_starts_a_process_with_its_own_temp_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Python stands in for EA-PGM. It imports sitecustomize when it starts.
    script = """
import ctypes, json, os
from pathlib import Path
buffer = ctypes.create_unicode_buffer(32768)
ctypes.windll.kernel32.GetTempPathW(32768, buffer)
seen = {name: os.environ.get(name) for name in ("TEMP", "TMP", "PYCMORE_TEST_OUT")}
seen["GetTempPath"] = buffer.value
Path(seen["PYCMORE_TEST_OUT"]).write_text(json.dumps(seen), encoding="utf-8")
os._exit(0)
"""
    (tmp_path / "sitecustomize.py").write_text(script, encoding="utf-8")
    out = tmp_path / "seen \u00dc.json"
    temp = tmp_path / "private \u00dc"
    temp.mkdir()
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    monkeypatch.setenv("PYCMORE_TEST_OUT", str(out))
    desktop = cd.Win32Desktop()
    desktop.watch = cd.cmore_network.Watch(tmp_path)
    try:
        pid = desktop._launch(Path(sys.executable), temp)
        end = cd.time.monotonic() + 30
        while desktop.alive(pid):
            assert cd.time.monotonic() < end, "the process did not end"
            cd.time.sleep(0.05)
    finally:
        desktop.shutdown()
    seen = json.loads(out.read_text(encoding="utf-8"))
    assert seen["TEMP"] == seen["TMP"] == str(temp)
    assert Path(seen["GetTempPath"]) == temp
    assert seen["PYCMORE_TEST_OUT"] == str(out)


# ---------------------------------------------------------------- waiting and dumping


def _window(hwnd: int, title: str, cls: str = "#32770") -> cd.Window:
    return cd.Window(hwnd=hwnd, cls=cls, title=title, owner=0, enabled=True, rect=(0, 0, 10, 10))


def test_wait_window_returns_the_matching_window() -> None:
    desktop = FakeDesktop()
    desktop.windows_shown = [
        _window(1, "C-more HMI (Ver9.03)"),
        _window(2, "C-more HMI (Ver9.03)", "Afx"),
    ]
    found = cd.wait_window(desktop, 4242, lambda w: w.cls != "#32770", timeout=0)
    assert found.hwnd == 2


def test_wait_window_times_out_with_the_titles_shown() -> None:
    desktop = FakeDesktop()
    desktop.windows_shown = [_window(1, "Start a Project")]
    with pytest.raises(TimeoutError, match="Start a Project"):
        cd.wait_window(desktop, 4242, lambda w: w.title == "Open", timeout=0)


def test_dump_writes_windows_controls_and_pngs(tmp_path: Path) -> None:
    desktop = FakeDesktop()
    desktop.windows_shown = [_window(0x1A, "Start a Project")]
    button = cd.Control(
        hwnd=0x2B,
        parent=0x1A,
        cls="Button",
        id=2,
        text="Cancel",
        visible=True,
        enabled=True,
        rect=(1, 2, 3, 4),
    )
    desktop.controls_shown = {0x1A: [button]}
    path = cd.dump(desktop, 4242, tmp_path / "dump", "start")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["pid"] == 4242
    [window] = data["windows"]
    assert window["title"] == "Start a Project"
    assert window["png"] == "start_1a.png"
    assert (tmp_path / "dump" / "start_1a.png").exists()
    assert window["controls"][0]["text"] == "Cancel"
    assert window["controls"][0]["id"] == 2


# ---------------------------------------------------------------- the crash record

# An Application Error event in the form that ``wevtutil qe /f:xml`` prints it, with the
# machine, the user's SID and the report id replaced.
_EVENT = """<Event xmlns='http://schemas.microsoft.com/win/2004/08/events/event'><System>\
<Provider Name='Application Error'/><EventID>1000</EventID>\
<TimeCreated SystemTime='2026-12-17T22:22:05.3192386Z'/><Computer>PC</Computer>\
<Security UserID='S-1-5-21-0'/></System><EventData>\
<Data Name='AppName'>EA-PGM.exe</Data><Data Name='AppVersion'>9.3.0.111</Data>\
<Data Name='AppTimeStamp'>6af26151</Data><Data Name='ModuleName'>qwindows.dll</Data>\
<Data Name='ModuleVersion'>5.15.19.0</Data><Data Name='ModuleTimeStamp'>69672778</Data>\
<Data Name='ExceptionCode'>c0000005</Data><Data Name='FaultingOffset'>0006a349</Data>\
<Data Name='ProcessId'>0xa628</Data><Data Name='ProcessCreationTime'>0x1</Data>\
<Data Name='AppPath'>C:\\Program Files (x86)\\EA-PGM.exe</Data>\
<Data Name='ModulePath'>C:\\Program Files (x86)\\platforms\\qwindows.dll</Data>\
<Data Name='IntegratorReportId'>0</Data></EventData></Event>"""

_CRASH = cd.Crash(
    time="2026-12-17T22:22:05Z",
    pid=0xA628,
    app="EA-PGM.exe",
    app_version="9.3.0.111",
    module="qwindows.dll",
    module_version="5.15.19.0",
    exception_code="c0000005",
    offset="0006a349",
)


def test_parse_crashes_reads_each_event_and_no_path_or_user() -> None:
    other = _EVENT.replace("0xa628", "0x10").replace("qwindows.dll<", "COMCTL32.dll<")
    crashes = cd.parse_crashes(_EVENT + "\r\n" + other)
    assert crashes[0] == _CRASH
    assert crashes[1].pid == 16 and crashes[1].module == "COMCTL32.dll"
    text = json.dumps([dataclasses.asdict(c) for c in crashes])
    assert "Program Files" not in text and "S-1-5" not in text and "PC" not in text


def test_parse_crashes_reads_no_event_from_empty_output() -> None:
    assert cd.parse_crashes("") == []
    assert cd.parse_crashes(_EVENT.replace("0xa628", "none")) == []


def test_application_crashes_asks_wevtutil_for_the_events_since_a_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = []

    def run(args, **kwargs):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, stdout=_EVENT, stderr="")

    monkeypatch.setattr(cd.subprocess, "run", run)
    since = datetime(2026, 12, 17, 22, 20, tzinfo=UTC)
    assert cd.application_crashes(since) == [_CRASH]
    [args] = calls
    assert args[:3] == ["wevtutil", "qe", "Application"]
    assert "@SystemTime>='2026-12-17T22:20:00.000Z'" in args[3]
    assert "EventID=1000" in args[3] and "Application Error" in args[3]


def test_application_crashes_raises_desktop_error_if_wevtutil_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def run(args, **kwargs):
        raise subprocess.CalledProcessError(1, args)

    monkeypatch.setattr(cd.subprocess, "run", run)
    with pytest.raises(cd.DesktopError, match="Application log"):
        cd.application_crashes(datetime(2026, 1, 1, tzinfo=UTC))


def test_win32_crashes_keeps_only_ea_pgm_with_the_pid(monkeypatch: pytest.MonkeyPatch) -> None:
    # Windows can give a pid that has ended to another process, which can crash in turn.
    other_app = dataclasses.replace(_CRASH, app="notepad.exe")
    other_pid = dataclasses.replace(_CRASH, pid=1)
    monkeypatch.setattr(cd, "application_crashes", lambda since: [other_app, _CRASH, other_pid])
    since = datetime(2026, 12, 17, tzinfo=UTC)
    # crashes() reads nothing of the desktop, so the test skips __init__ and makes no desktop.
    desktop = object.__new__(cd.Win32Desktop)
    assert desktop.crashes(_CRASH.pid, since) == [_CRASH]


def test_without_boxes_reads_no_password(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    classes = {1: "TEdit", 2: "Edit", 3: "WindowsForms10.EDIT.app.0", 4: "Button"}
    base = _hidden.Win32Desktop
    monkeypatch.setattr(base, "_class_name", lambda self, hwnd: classes[hwnd])
    monkeypatch.setattr(base, "_read_text", lambda self, hwnd: "text")
    monkeypatch.setattr(base, "screenshot", lambda self, hwnd, path: True)
    desktop = object.__new__(cd.Win32Desktop)
    with pytest.raises(ZeroDivisionError), desktop.without_boxes():
        assert [desktop._read_text(hwnd) for hwnd in classes] == ["", "", "", "text"]
        assert not desktop.screenshot(1, tmp_path / "picture.png")
        raise ZeroDivisionError
    # The end of the block counts after an error too.
    assert desktop._read_text(1) == "text"
    assert desktop.screenshot(1, tmp_path / "picture.png")


# ---------------------------------------------------------------- live


def _windows_on_this_desktop(pid: int) -> list[int]:
    """Return the windows of *pid* on the calling thread's desktop, the user's screen."""
    import ctypes
    from ctypes import wintypes

    assert sys.platform == "win32"
    user32 = ctypes.WinDLL("user32")
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [proc, wintypes.LPARAM]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    found: list[int] = []

    def callback(hwnd: int, _: int) -> bool:
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid:
            found.append(hwnd)
        return True

    user32.EnumWindows(proc(callback), 0)
    return found


@pytest.mark.cmore
def test_smoke_launches_ea_pgm_hidden_dumps_it_and_ends_it(tmp_path: Path) -> None:
    path = cd.default_lock_path()
    # A second run may hold the other slot, so the test looks only at its own.
    with (
        cd.CmoreLock(path, "cmore_desktop smoke test") as lock,
        cd.cmore_session("cmore_desktop smoke test", held=lock) as (desktop, pid),
    ):
        lines = [cd._read_line(slot) for slot in cd.lock_slots(path)]
        assert lines.count(lock.line) == 1
        main = cd.wait_window(
            desktop,
            pid,
            lambda w: w.title == "C-more HMI (Ver9.03)" and w.cls != "#32770",
            timeout=90,
        )
        # Its title is "Start a Project : Version 9.03 ".
        start = cd.wait_window(
            desktop, pid, lambda w: w.title.startswith("Start a Project"), timeout=60
        )
        assert _windows_on_this_desktop(pid) == []

        path = cd.dump(desktop, pid, tmp_path, "startup")
        data = json.loads(path.read_text(encoding="utf-8"))
        assert main.hwnd in [w["hwnd"] for w in data["windows"]]
        assert all(w["png"] for w in data["windows"])

        controls = desktop.controls(start.hwnd)
        # Start a Project disables OK until a panel type is chosen. C-more remembers the last
        # choice, so OK may start enabled. MSAA must agree with Win32 either way, and press
        # must refuse OK when it is disabled. The test never presses an enabled OK. The page
        # "Read From Panel" shows no OK.
        for ok in [c for c in controls if c.text == "OK" and c.id == 1 and c.visible]:
            state = desktop.accessible(ok.hwnd)
            assert state is not None
            assert state.unavailable == (not ok.enabled)
            if state.unavailable:
                with pytest.raises(cd.PressRefusedError, match="unavailable"):
                    desktop.press(ok.hwnd)

        # Cancel closes the dialog and leaves EA-PGM with no project. The page "Read From Panel"
        # has the button Close instead.
        [cancel] = [c for c in controls if c.text in ("Cancel", "Close") and c.visible]
        pressed = desktop.press(cancel.hwnd)
        assert pressed.before.name == cancel.text
        assert not pressed.before.unavailable
        assert not pressed.before.invisible
        cd.wait_window(desktop, pid, lambda w: w.hwnd == main.hwnd, timeout=5)
        end = cd.time.monotonic() + 10
        while start.hwnd in [w.hwnd for w in desktop.windows(pid)]:
            assert cd.time.monotonic() < end, "Start a Project did not close"
            cd.time.sleep(0.2)
        assert desktop.alive(pid)
    assert not desktop.alive(pid)
    assert pid not in desktop.cmore_processes()
    assert lock.line not in [cd._read_line(slot) for slot in cd.lock_slots(path)]


KILLED_RUN = """
import os, sys, time
sys.path.insert(0, sys.argv[1])
import cmore_desktop as cd
with cd.cmore_session("a run that a test ends") as (desktop, pid):
    print(pid, os.getpid(), desktop.temp_folder, sep="|", flush=True)
    time.sleep(600)
"""


@pytest.mark.cmore
def test_a_run_that_was_killed_leaves_nothing_in_the_way(tmp_path: Path) -> None:
    path = cd.default_lock_path()
    command = [sys.executable, "-c", KILLED_RUN, DEVTOOLS]
    with subprocess.Popen(command, stdout=subprocess.PIPE, text=True) as process:
        assert process.stdout is not None
        ea_pgm, run, folder = process.stdout.readline().strip().split("|")
        temp, run = Path(folder), int(run)
        try:
            assert ended_runs._maker(temp) == run
            assert int(ea_pgm) in ended_runs.left_by(run)
            assert list(temp.glob("CMv9 (*)"))
        finally:
            os.kill(run, signal.SIGTERM)
    # Windows ends the EA-PGM, because the job of the run has no open handle any more.
    end = time.monotonic() + 30
    while ended_runs.left_by(run):
        assert time.monotonic() < end, "the EA-PGM of the killed run still runs"
        time.sleep(0.1)
    holders = [cd._holder(cd._read_line(slot)) for slot in cd.lock_slots(path)]
    assert holders.count(run) == 1
    assert temp.is_dir()
    with cd.cmore_session("live test after a killed run") as (desktop, pid):
        assert desktop.alive(pid)
        assert not temp.exists()
    if holders[0] == run:  # A session takes the second slot only if another run has the first.
        assert run not in [cd._holder(cd._read_line(slot)) for slot in cd.lock_slots(path)]
