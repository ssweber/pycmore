"""Tests of the rules of src/pycmore/live/_hidden.py that differ from the runner's, and of
what importing pycmore loads.

tests/test_cmore_desktop.py tests the other rules, through the runner's desktop. That desktop
extends the one in _hidden.
"""

from __future__ import annotations

import _thread
import contextlib
import ctypes
import opcode
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import closing
from pathlib import Path
from types import FrameType
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import cmore_desktop as cd  # noqa: E402
import visible_probe as vp  # noqa: E402

from pycmore.live import _hidden  # noqa: E402
from pycmore.live._win32 import Win32System  # noqa: E402

COMMANDS = {40362: "Open Project", 40363: "Close Project", 40365: "Save Project As"}
PID = 4242


@pytest.mark.parametrize(
    ("cls", "base", "expected"),
    [
        ("Button", "button", True),
        ("WindowsForms10.BUTTON.app.0.297b065_r50_ad1", "button", True),
        # The classes in the export dialogs of EA1-PGM 4.51.
        ("TButton", "button", True),
        ("TCheckBox", "button", True),
        ("TRadioButton", "button", True),
        ("TComboBox", "combobox", True),
        ("TEdit", "edit", True),
        ("TEdit", "button", False),
        ("TfrmExportTag", "edit", False),
    ],
)
def test_is_class_knows_the_controls_of_each_program(cls: str, base: str, expected: bool) -> None:
    assert _hidden.is_class(cls, base) is expected


class FakeHidden(_hidden.Desktop):
    """A desktop with the package's rules that records what they let through.

    Every hwnd belongs to the launched process ``PID``, except for hwnd 99.

    ``shutdown`` ends the process. But first, each call raises the next exception in *faults*, and
    the process still runs. If *stuck* is True, every call raises DesktopError after that. If
    *isolated* is False, the process makes no working folder.
    """

    def __init__(self, *faults: BaseException, stuck: bool = False, isolated: bool = True) -> None:
        self.commands: list[tuple[int, int]] = []
        self.faults = list(faults)
        self.stuck = stuck
        self.isolated = isolated
        self.shutdowns = 0
        self.process_runs = False

    def _launch(self, exe: Path, temp: Path) -> int:
        self.process_runs = True
        if self.isolated:
            (temp / "CMv9 (00000100)").mkdir()
        return PID

    def _post_command(self, hwnd: int, command_id: int) -> None:
        self.commands.append((hwnd, command_id))

    def _send_click(self, hwnd: int, timeout: float) -> bool:
        raise NotImplementedError

    def file_version(self, exe: Path) -> tuple[int, int, int, int] | None:
        return 9, 3, 0, 111

    def cmore_processes(self) -> list[int]:
        return []

    def launched(self) -> set[int]:
        return {PID}

    def window_pid(self, hwnd: int) -> int | None:
        return 1 if hwnd == 99 else PID

    def class_name(self, hwnd: int) -> str:
        return "Button"

    def alive(self, pid: int) -> bool:
        return self.process_runs

    def all_ended(self) -> bool:
        return not self.process_runs

    def shutdown(self) -> None:
        self.shutdowns += 1
        if self.faults:
            raise self.faults.pop(0)
        if self.stuck:
            raise _hidden.DesktopError("The process still ran.")
        self.process_runs = False

    def windows(self, pid: int) -> list[_hidden.Window]:
        return []

    def controls(self, hwnd: int) -> list[_hidden.Control]:
        return []

    def read_text(self, hwnd: int) -> str | None:
        return None

    def _set_text(self, hwnd: int, text: str) -> bool:
        raise NotImplementedError

    def accessible(self, hwnd: int) -> _hidden.Accessible | None:
        return None

    def screenshot(self, hwnd: int, path: Path) -> bool:
        return False


# ---------------------------------------------------------------- the two lists of commands


def test_the_package_sends_three_commands() -> None:
    desktop = FakeHidden()
    for command_id, name in COMMANDS.items():
        assert desktop.command(1, command_id) == name
    assert desktop.commands == [(1, command_id) for command_id in COMMANDS]


@pytest.mark.parametrize(
    "command_id", sorted((set(cd.ALLOWED_COMMANDS) | set(cd._NEVER) | {12345}) - set(COMMANDS))
)
def test_the_package_refuses_every_other_command(command_id: int) -> None:
    desktop = FakeHidden()
    with pytest.raises(_hidden.ForbiddenCommandError) as caught:
        desktop.command(1, command_id)
    assert str(caught.value) == (
        f"pycmore refused to send WM_COMMAND {command_id}. To the C-more that it starts itself, "
        "it sends only these commands: Open Project, Close Project, Save Project As."
    )
    assert desktop.commands == []


def test_the_package_refuses_a_command_to_a_window_of_another_process() -> None:
    desktop = FakeHidden()
    with pytest.raises(_hidden.ForbiddenCommandError, match="did not launch"):
        desktop.command(99, _hidden.OPEN_PROJECT)
    assert desktop.commands == []


def test_the_package_and_the_runner_each_keep_their_own_list() -> None:
    for ours in (_hidden.Desktop, _hidden.Win32Desktop):
        assert ours.allowed_commands == COMMANDS
    for runners in (cd.Desktop, cd.Win32Desktop, vp.VisibleDesktop):
        assert runners.allowed_commands is cd.ALLOWED_COMMANDS
    # The runner's Win32Desktop looks in the package's Win32Desktop before the runner's Desktop.
    assert "allowed_commands" not in vars(_hidden.Win32Desktop)
    assert "command" not in vars(_hidden.Win32Desktop)
    assert set(COMMANDS) < set(cd.ALLOWED_COMMANDS)


def test_nothing_can_add_a_command_to_the_list_of_the_package() -> None:
    with pytest.raises(TypeError):
        _hidden.Desktop.allowed_commands[cd.EVENT_MANAGER] = "Event Manager"  # ty: ignore


@pytest.mark.skipif(sys.platform != "win32", reason="Win32Desktop runs only on Windows")
def test_the_win32_desktop_of_the_package_refuses_the_runners_commands() -> None:
    desktop = _hidden.Win32Desktop()
    try:
        with pytest.raises(_hidden.ForbiddenCommandError, match="pycmore refused"):
            desktop.command(1, cd.EVENT_MANAGER)
        with pytest.raises(_hidden.ForbiddenCommandError, match="did not launch"):
            desktop.command(1, _hidden.OPEN_PROJECT)
    finally:
        desktop.shutdown()


# ---------------------------------------------------------------- the session


def test_a_session_yields_the_desktop_of_its_factory_and_deletes_its_temp_folder() -> None:
    fake = FakeHidden()
    with _hidden.hidden_session(lambda: fake) as (desktop, pid):
        assert desktop is fake
        assert pid == PID
        folder = fake.temp_folder
        assert folder is not None and folder.name.startswith("pycmore-ea-")
        assert (folder / "CMv9 (00000100)").is_dir()
        assert fake.commands == []
        assert fake.shutdowns == 0
    assert fake.shutdowns == 1
    assert not folder.exists()


@pytest.fixture
def temp_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Stand in for the user's %TEMP%, where a session makes its temp folder."""
    root = tmp_path.resolve() / "user temp"
    root.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(root))
    return root


def run_session(desktop: _hidden.Desktop, error: BaseException | None = None) -> None:
    """Run a session on *desktop* whose block raises *error*, or nothing if it is None."""
    session = _hidden.hidden_session(lambda: desktop)
    with closing(session), session:
        if error is not None:
            raise error


def full_text(error: BaseException) -> str:
    return "\n".join([str(error), *getattr(error, "__notes__", ())])


def refuse(folder: Path) -> None:
    raise PermissionError("in use")


@pytest.mark.parametrize("error", [None, ValueError("boom"), KeyboardInterrupt()])
def test_the_folder_of_a_process_that_still_runs_stays(
    temp_root: Path, error: BaseException | None
) -> None:
    fake = FakeHidden(stuck=True)
    with pytest.raises((_hidden.DesktopError, ValueError, KeyboardInterrupt)) as caught:
        run_session(fake, error)
    if error is None:
        assert isinstance(caught.value, _hidden.DesktopError)
    else:
        assert caught.value is error
    [folder] = temp_root.iterdir()
    assert (folder / "CMv9 (00000100)").is_dir()
    text = full_text(caught.value)
    assert "The process still ran." in text
    assert f"pid {PID}" in text
    assert str(folder) in text


def test_a_session_starts_only_one_time(temp_root: Path) -> None:
    fakes: list[FakeHidden] = []

    def factory() -> FakeHidden:
        fakes.append(FakeHidden())
        return fakes[-1]

    session = _hidden.hidden_session(factory)
    with closing(session), session:
        pass
    with pytest.raises(RuntimeError, match="Call hidden_session again"):
        with closing(session), session:
            pass
    assert len(fakes) == 1
    # A second start inside the block does not stop the session from ending its process.
    session = _hidden.hidden_session(factory)
    with pytest.raises(RuntimeError, match="Call hidden_session again"):
        with closing(session), session, session:
            pass
    assert [fake.process_runs for fake in fakes] == [False, False]
    assert list(temp_root.iterdir()) == []


def test_close_does_not_raise_an_error_that_the_caller_has_handled(temp_root: Path) -> None:
    session = _hidden.hidden_session(FakeHidden)
    with closing(session):
        with pytest.raises(ValueError, match="boom"):
            with session:
                raise ValueError("boom")
    assert list(temp_root.iterdir()) == []


def test_the_folder_goes_if_the_process_ended_although_shutdown_raised(temp_root: Path) -> None:
    class Untidy(FakeHidden):
        def shutdown(self) -> None:
            super().shutdown()
            raise _hidden.DesktopError("The desktop thread did not stop.")

    with pytest.raises(_hidden.DesktopError, match="did not stop") as caught:
        run_session(Untidy())
    assert "may still run" not in full_text(caught.value)
    assert list(temp_root.iterdir()) == []


@pytest.mark.parametrize("error", [ValueError("boom"), KeyboardInterrupt()])
def test_a_folder_with_a_file_in_use_does_not_replace_the_first_error(
    temp_root: Path, monkeypatch: pytest.MonkeyPatch, error: BaseException
) -> None:
    monkeypatch.setattr(_hidden, "_delete_tree", refuse)
    monkeypatch.setattr(_hidden, "_REMOVE_TIMEOUT", 0.0)
    fake = FakeHidden()
    with pytest.raises(type(error)) as caught:
        run_session(fake, error)
    assert caught.value is error
    assert not fake.process_runs
    [folder] = temp_root.iterdir()
    [note] = error.__notes__
    assert str(folder) in note and "Delete it by hand" in note


def test_a_shutdown_that_ctrl_c_stops_runs_again(temp_root: Path) -> None:
    first, second = KeyboardInterrupt(), KeyboardInterrupt()
    fake = FakeHidden(first, second)
    with pytest.raises(KeyboardInterrupt) as caught:
        run_session(fake)
    assert caught.value is first
    assert first.__notes__ == ["Ctrl+C came again while pycmore was ending its EA-PGM."]
    assert (fake.shutdowns, fake.process_runs) == (3, False)
    assert list(temp_root.iterdir()) == []


def test_ctrl_c_during_the_cleanup_comes_out_with_the_first_error_as_a_note(
    temp_root: Path,
) -> None:
    interrupt = KeyboardInterrupt()
    fake = FakeHidden(interrupt)
    with pytest.raises(KeyboardInterrupt) as caught:
        run_session(fake, ValueError("boom"))
    assert caught.value is interrupt
    [note] = interrupt.__notes__
    assert "ValueError: boom" in note
    assert not fake.process_runs
    assert list(temp_root.iterdir()) == []


def test_ctrl_c_while_the_folder_is_deleted_does_not_leave_the_folder(
    temp_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = _hidden._delete_tree
    faults: list[BaseException] = [PermissionError("in use"), KeyboardInterrupt()]

    def delete_tree(folder: Path) -> None:
        if faults:
            raise faults.pop(0)
        real(folder)

    monkeypatch.setattr(_hidden, "_delete_tree", delete_tree)
    fake = FakeHidden()
    with pytest.raises(KeyboardInterrupt):
        run_session(fake)
    assert (faults, fake.shutdowns) == ([], 1)
    assert list(temp_root.iterdir()) == []


def test_ctrl_c_before_the_launch_returns_names_the_pid_of_a_process_that_still_runs(
    temp_root: Path,
) -> None:
    class Interrupted(FakeHidden):
        def _launch(self, exe: Path, temp: Path) -> int:
            super()._launch(exe, temp)
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt) as caught:
        run_session(Interrupted(stuck=True))
    assert f"pid {PID}" in full_text(caught.value)
    [folder] = temp_root.iterdir()
    assert str(folder) in full_text(caught.value)


def test_the_start_has_the_timeout_of_the_caller(temp_root: Path) -> None:
    session = _hidden.hidden_session(lambda: FakeHidden(isolated=False), timeout=0.01)
    with pytest.raises(_hidden.IsolationError, match="within 0.01 s") as caught:
        with session:
            pytest.fail("the session started")
    assert caught.value.timed_out
    assert str(caught.value).startswith("pycmore sent its own EA-PGM no command and ended it.")
    assert list(temp_root.iterdir()) == []


# ---------------------------------------------------------------- Ctrl+C at any instruction


class CtrlC:
    """Raise KeyboardInterrupt before instruction number *at* that this thread runs in *files*.

    Python raises a real KeyboardInterrupt only at some instructions, such as the first one of a
    function. This class can raise it at every one. If *lines* is True, it counts lines and not
    instructions, and each line only the first time.
    """

    def __init__(self, at: int, files: set[str], *, lines: bool = False) -> None:
        self.at = at
        self.files = files
        self.event = "line" if lines else "opcode"
        self.seen: set[int] = set()
        self.count = 0

    def trace(self, frame: FrameType, event: str, arg: Any) -> Any:
        if frame.f_code.co_filename not in self.files:
            return None
        frame.f_trace_opcodes = self.event == "opcode"
        if frame.f_code.co_code[frame.f_lasti] == opcode.opmap["NOP"]:
            return self.trace  # A NOP cannot raise, and no handler covers the one of a ``try:``.
        if event == self.event and (event == "opcode" or frame.f_lineno not in self.seen):
            self.seen.add(frame.f_lineno)
            self.count += 1
            if self.count == self.at:
                raise KeyboardInterrupt
        return self.trace

    def run(self, work: Callable[[], None]) -> BaseException | None:
        """Call *work* in a thread of its own and return what it raised.

        If the Ctrl+C comes at the instruction that ends an ``except`` block, Python goes on
        handling the block's exception in that thread. In the main thread, the exceptions of
        later tests would have it as their ``__context__``.
        """
        raised: list[BaseException] = []

        def traced() -> None:
            # Python 3.12 traces instructions only if a frame asked for it before settrace.
            sys._getframe().f_trace_opcodes = True
            sys.settrace(self.trace)
            try:
                work()
            except BaseException as error:
                raised.append(error)
            finally:
                sys.settrace(None)

        thread = threading.Thread(target=traced)
        thread.start()
        thread.join()
        return raised[0] if raised else None


SESSION_FILES = {_hidden.__file__, contextlib.__file__}


@pytest.mark.parametrize("stuck", [False, True])
@pytest.mark.parametrize(
    ("isolated", "error", "again"),
    [
        pytest.param(True, None, False, id="a session"),
        pytest.param(True, ValueError, False, id="an error in the block"),
        pytest.param(True, None, True, id="another Ctrl+C in shutdown"),
        pytest.param(False, None, False, id="an error at the start"),
    ],
)
def test_ctrl_c_at_any_instruction_ends_the_process_and_deletes_the_folder(
    temp_root: Path,
    monkeypatch: pytest.MonkeyPatch,
    stuck: bool,
    isolated: bool,
    error: type[Exception] | None,
    again: bool,
) -> None:
    monkeypatch.setattr(_hidden, "_ISOLATION_TIMEOUT", 0.0)
    at = 0
    while True:
        at += 1
        faults = [KeyboardInterrupt()] if again else []
        fake = FakeHidden(*faults, stuck=stuck, isolated=isolated)
        ctrl_c = CtrlC(at, SESSION_FILES)
        raised = ctrl_c.run(lambda f=fake: run_session(f, error() if error else None))
        if ctrl_c.count < at:
            break
        assert isinstance(raised, KeyboardInterrupt), (at, raised)
        folders = list(temp_root.iterdir())
        if fake.process_runs:
            assert stuck, at
            [folder] = folders
            # If Ctrl+C comes after the session has raised its error, the session cannot add the
            # note. Python then sets that error as the context, and a traceback shows both.
            text = full_text(raised) + "\n" + full_text(raised.__context__ or raised)
            assert f"pid {PID}" in text, at
            assert str(folder) in text, at
            _hidden._delete_tree(folder)
        else:
            assert folders == [], at
    assert at > 300


# ---------------------------------------------------------------- the session on Windows

CHARMAP = Path(r"C:\Windows\System32\charmap.exe")
on_windows = pytest.mark.skipif(
    sys.platform != "win32" or not CHARMAP.is_file(), reason="needs charmap.exe of Windows"
)


class Charmap(_hidden.Win32Desktop):
    """The real hidden desktop, with charmap.exe of Windows in place of EA-PGM.

    If `shared` is the name of a desktop that exists, CreateDesktop opens that one and makes
    none. All other code runs as it does for a desktop of its own.
    """

    shared: str | None = None

    def _make_desktop(self) -> int:
        self._name = self.shared or self._name
        return super()._make_desktop()

    def file_version(self, exe: Path) -> tuple[int, int, int, int] | None:
        return 9, 3, 0, 111

    def _launch(self, exe: Path, temp: Path) -> int:
        (temp / "CMv9 (00000100)").mkdir()
        return super()._launch(exe, temp)

    def running(self) -> list[int]:
        """Return the pid of each charmap.exe that this desktop launched and that still runs."""
        return [pid for pid in self._launched if not self._has_ended(pid)]

    def _has_ended(self, pid: int) -> bool:
        """Return whether the process *pid* has ended.

        This method asks the process, because the process list of Windows can still name a
        process for a moment after it has ended.
        """
        k = self._api.kernel32
        handle = k.OpenProcess(_hidden.SYNCHRONIZE, False, pid)
        if not handle:
            return ctypes.get_last_error() == _hidden.ERROR_INVALID_PARAMETER
        try:
            return k.WaitForSingleObject(handle, 0) == _hidden.WAIT_OBJECT_0
        finally:
            k.CloseHandle(handle)


@pytest.fixture(scope="module")
def desktop_name() -> Iterator[str]:
    """The name of one hidden desktop that exists until the last test of this module ends."""
    owner = _hidden.Win32Desktop()
    yield owner.name
    owner.shutdown()


@pytest.fixture
def shared_desktop(desktop_name: str, monkeypatch: pytest.MonkeyPatch) -> str:
    """Make each Charmap of the test use one desktop. Return its name.

    Windows draws every desktop with the same process, the Desktop Window Manager. Many
    desktops in a row can stop it from answering, and then programs hang.
    """
    monkeypatch.setattr(Charmap, "shared", desktop_name)
    return desktop_name


def run_charmap(desktops: list[Charmap], body: Callable[[], None] = lambda: None) -> None:
    """Run a session with charmap.exe and call *body* in it. Add its desktop to *desktops*."""

    def factory() -> Charmap:
        desktops.append(Charmap())
        return desktops[-1]

    session = _hidden.hidden_session(factory, exe=CHARMAP)
    with closing(session), session as (desktop, pid):
        assert desktop.running() == [pid]
        body()


@on_windows
def test_a_real_session_ends_its_process(temp_root: Path) -> None:
    desktops: list[Charmap] = []
    run_charmap(desktops)
    [desktop] = desktops
    assert desktop.all_ended() and desktop.running() == []
    assert desktop._left_desktop and not desktop._desktop and desktop._job is None
    assert list(temp_root.iterdir()) == []
    desktop.shutdown()  # Another call does nothing.


@on_windows
@pytest.mark.usefixtures("shared_desktop")
@pytest.mark.parametrize(
    "step", ["_start_process", "_end_processes", "_wait_for_processes", "_job_pids", "all_ended"]
)
def test_a_real_ctrl_c_in_a_step_of_the_session_ends_the_process(
    temp_root: Path, monkeypatch: pytest.MonkeyPatch, step: str
) -> None:
    real = getattr(Charmap, step)
    calls: list[str] = []

    def interrupted(self: Charmap, *args: Any) -> Any:
        calls.append(step)
        if len(calls) == 1:
            _thread.interrupt_main()
        return real(self, *args)

    monkeypatch.setattr(Charmap, step, interrupted)
    desktops: list[Charmap] = []
    with pytest.raises(KeyboardInterrupt):
        run_charmap(desktops)
    assert calls
    assert [desktop.running() for desktop in desktops] == [[]]
    assert list(temp_root.iterdir()) == []


@on_windows
def test_ctrl_c_at_any_line_of_the_real_shutdown_ends_the_process(
    temp_root: Path, shared_desktop: str
) -> None:
    at = 0
    while True:
        at += 1
        desktops: list[Charmap] = []
        ctrl_c = CtrlC(-1, {_hidden.__file__}, lines=True)

        def count_from_here(run: CtrlC = ctrl_c, number: int = at) -> None:
            run.at, run.count = number, 0
            run.seen.clear()

        raised = ctrl_c.run(lambda d=desktops, f=count_from_here: run_charmap(d, f))
        assert [desktop.running() for desktop in desktops] == [[]], at
        assert [desktop.name for desktop in desktops] == [shared_desktop]
        assert list(temp_root.iterdir()) == [], at
        if ctrl_c.count < at:
            assert raised is None
            break
        assert isinstance(raised, KeyboardInterrupt), at
    assert at > 40


@on_windows
@pytest.mark.usefixtures("shared_desktop")
def test_a_shutdown_that_failed_does_its_work_when_it_is_called_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    desktop = Charmap()
    try:
        pid = desktop._launch(CHARMAP, tmp_path)
        with monkeypatch.context() as patch:
            patch.setattr(_hidden, "_SHUTDOWN_TIMEOUT", 0.2)
            patch.setattr(desktop, "_end_processes", lambda: None)
            with pytest.raises(_hidden.DesktopError, match=rf"pid {pid} \(charmap.exe\)"):
                desktop.shutdown()
    finally:
        desktop.shutdown()
    assert desktop.all_ended() and desktop.running() == []


@on_windows
@pytest.mark.usefixtures("shared_desktop")
def test_the_titles_of_a_process_that_does_not_answer(tmp_path: Path) -> None:
    desktop = Charmap()
    try:
        pid = desktop._launch(CHARMAP, tmp_path)
        end = time.monotonic() + 30
        while not (windows := [w for w in desktop.windows(pid) if w.title]):
            assert time.monotonic() < end, "charmap.exe showed no window"
            time.sleep(0.05)
        shown = [(window.cls, window.title) for window in windows]
        hwnd = windows[0].hwnd

        def titles() -> list[tuple[str, str]]:
            # The desktop thread is on the hidden desktop, where charmap.exe is.
            found = desktop._thread.submit(Win32System().titles, pid).result(timeout=30)
            return [(cls, title) for cls, title in found if title]

        assert titles() == shown
        assert (
            ctypes.WinDLL("ntdll").NtSuspendProcess(ctypes.c_void_p(desktop._processes[pid])) == 0
        )
        assert desktop._send(hwnd, _hidden.WM_NULL, timeout_ms=200) is None
        assert titles() == shown
    finally:
        desktop.shutdown()
    assert desktop.running() == []


# ---------------------------------------------------------------- imports


def test_importing_pycmore_and_its_command_does_not_load_the_hidden_desktop() -> None:
    code = "import sys, pycmore, pycmore.cli; print('pycmore.live._hidden' in sys.modules)"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert done.stdout.strip() == "False"
