"""Tests of the rules in devtools/cmore_desktop.py: the allowlist, the guarded press, the
version check and the C-more lock.

The unit tests run against ``FakeDesktop`` on any system. The test marked ``cmore`` launches
EA-PGM on a hidden desktop. It runs only with PYCMORE_LIVE=1.
"""

from __future__ import annotations

import dataclasses
import json
import os
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import cmore_desktop as cd  # noqa: E402

EXE = Path("EA-PGM.exe")
ENABLED = cd.Accessible(name="OK", role=43, state=0)  # ROLE_SYSTEM_PUSHBUTTON


class FakeDesktop(cd.Desktop):
    """A desktop that records what the rules let through.

    *states* maps a hwnd to what MSAA reports for it before a press. After a press, MSAA
    reports *after* for that hwnd if it is set, and None if the press closed the control.
    Every hwnd belongs to the launched process 4242 unless *owners* says otherwise. Its class
    is "Button" unless *classes* says otherwise. *shutdown_error* is raised by ``shutdown``.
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
    ) -> None:
        self.version = version
        self.running = running or []
        self.states = dict(states or {})
        self.after = after or {}
        self.owners = owners or {}
        self.classes = classes or {}
        self.shutdown_error = shutdown_error
        self.reads: list[tuple[str, int]] = []
        self.texts: list[tuple[int, str]] = []
        self.started: list[Path] = []
        self.commands: list[tuple[int, int]] = []
        self.clicks: list[int] = []
        self.shutdowns = 0
        self.windows_shown: list[cd.Window] = []
        self.controls_shown: dict[int, list[cd.Control]] = {}
        # A combo box's items and selected index, or None for a box that does not answer.
        self.combos: dict[int, tuple[list[str], int] | None] = {}
        self.selects: list[tuple[int, int]] = []
        self.select_ignored = False
        # The box or its parent did not answer the selection in time.
        self.select_unanswered = False

    def _launch(self, exe: Path) -> int:
        self.started.append(exe)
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
        return self.shutdowns == 0

    def shutdown(self) -> None:
        self.shutdowns += 1
        if self.shutdown_error is not None:
            raise self.shutdown_error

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

    def _combo_box(self, hwnd: int) -> tuple[list[str], int] | None:
        self.reads.append(("combo", hwnd))
        if hwnd in self.combos:
            box = self.combos[hwnd]
            return None if box is None else (list(box[0]), box[1])
        return ["a", "b"], 1

    def _list_box(self, hwnd: int) -> tuple[list[str], int] | None:
        self.reads.append(("list", hwnd))
        return ["a"], -1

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


@pytest.mark.parametrize("command_id", [40302, 40445, 40244, 40292, 40520, cd.SAVE_PROJECT])
def test_command_refuses_a_panel_command_and_names_it(command_id: int) -> None:
    desktop = FakeDesktop()
    with pytest.raises(cd.ForbiddenCommandError, match=cd._NEVER[command_id]):
        desktop.command(1, command_id)
    assert desktop.commands == []


def test_command_refuses_an_unknown_id() -> None:
    desktop = FakeDesktop()
    with pytest.raises(cd.ForbiddenCommandError, match="no name in the runner"):
        desktop.command(1, 12345)
    assert desktop.commands == []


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
        "set_text",
        "combo_box",
        "list_box",
        "list_view_count",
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


def test_launch_starts_ea_pgm_9_03() -> None:
    desktop = FakeDesktop(version=(9, 3, 0, 111))
    assert desktop.launch(EXE) == 4242
    assert desktop.started == [EXE]


@pytest.mark.parametrize("version", [(9, 2, 0, 5), (9, 30, 0, 0), (10, 3, 0, 0), None])
def test_launch_refuses_another_version(version: tuple[int, int, int, int] | None) -> None:
    desktop = FakeDesktop(version=version)
    with pytest.raises(cd.VersionError, match="only EA-PGM 9.03"):
        desktop.launch(EXE)
    assert desktop.started == []


# ---------------------------------------------------------------- the lock


def test_lock_creates_and_deletes_its_file(tmp_path: Path) -> None:
    path = tmp_path / ".bob" / "cmore.lock"
    with cd.CmoreLock(path, "tester") as lock:
        assert path.read_text(encoding="utf-8") == lock.line + "\n"
        assert lock.line.startswith("tester (pid ")
    assert not path.exists()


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
        path.write_text("someone else\n", encoding="utf-8")
    assert path.read_text(encoding="utf-8") == "someone else\n"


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
    assert not path.exists()
    lock.release()
    assert not path.exists()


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


# ---------------------------------------------------------------- the session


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


def test_session_refuses_while_ea_pgm_runs(tmp_path: Path) -> None:
    path = tmp_path / "cmore.lock"
    fake = FakeDesktop(running=[99])
    with pytest.raises(cd.CmoreRunningError, match="pid 99"):
        with cd.cmore_session("tester", lock_path=path, exe=EXE, desktop_factory=lambda: fake):
            pytest.fail("the session started")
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


def test_session_frees_the_lock_when_shutdown_fails(tmp_path: Path) -> None:
    path = tmp_path / "cmore.lock"
    fake = FakeDesktop(shutdown_error=cd.DesktopError("1 process(es) still run"))
    with pytest.raises(cd.DesktopError, match="still run"):
        with cd.cmore_session("tester", lock_path=path, exe=EXE, desktop_factory=lambda: fake):
            pass
    assert fake.shutdowns == 1
    assert not path.exists()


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
    lock = cd.default_lock_path()
    with cd.cmore_session("cmore_desktop smoke test", lock_path=lock) as (desktop, pid):
        assert lock.exists()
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
        # must refuse OK when it is disabled. The test never presses an enabled OK.
        [ok] = [c for c in controls if c.text == "OK" and c.id == 1 and c.visible]
        state = desktop.accessible(ok.hwnd)
        assert state is not None
        assert state.unavailable == (not ok.enabled)
        if state.unavailable:
            with pytest.raises(cd.PressRefusedError, match="unavailable"):
                desktop.press(ok.hwnd)

        # Cancel closes the dialog and leaves EA-PGM with no project.
        [cancel] = [c for c in controls if c.text == "Cancel" and c.visible]
        pressed = desktop.press(cancel.hwnd)
        assert pressed.before.name == "Cancel"
        assert not pressed.before.unavailable
        assert not pressed.before.invisible
        cd.wait_window(desktop, pid, lambda w: w.hwnd == main.hwnd, timeout=5)
        end = cd.time.monotonic() + 10
        while start.hwnd in [w.hwnd for w in desktop.windows(pid)]:
            assert cd.time.monotonic() < end, "Start a Project did not close"
            cd.time.sleep(0.2)
        assert desktop.alive(pid)
    assert not desktop.alive(pid)
    assert desktop.cmore_processes() == []
    assert not lock.exists()
