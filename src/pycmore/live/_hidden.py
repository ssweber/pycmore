"""Start EA-PGM on a hidden desktop, drive its windows and end it.

EA-PGM is the program of C-more Programming Software. This module ends only an EA-PGM that it
started. ``command``, ``press`` and ``set_text`` refuse a window of any other process. The calls
that read a window do not check whose it is. ``_win32.py`` has the calls for the EA-PGM that the
user has open.

``Desktop`` defines the calls, so that tests can check its rules against a fake.
``Win32Desktop`` is the Win32 version. It starts EA-PGM on a desktop of its own that no one
sees, and never shows a window on the user's screen. ``Desktop`` checks these rules before
``Win32Desktop`` sends anything:

- ``Desktop.launch`` refuses an EA-PGM whose file version is not that of its ``Editor``.
- ``Desktop.command`` sends a ``WM_COMMAND`` only if its id is in ``Desktop.allowed_commands``.
- ``Desktop.press`` presses only a push button, split button, check box or radio button that
  MSAA reports as available and visible.
- ``Desktop.command``, ``Desktop.press`` and ``Desktop.set_text`` refuse a window of a process
  that the desktop did not launch.

``hidden_session`` launches EA-PGM in a temp folder of its own, and ends EA-PGM with its child
processes when the ``with`` block ends.

``devtools/cmore_desktop.py`` extends ``Desktop`` and ``Win32Desktop`` for the runner, which
sends more commands.
"""

from __future__ import annotations

import ctypes
import functools
import itertools
import os
import secrets
import shutil
import stat
import sys
import tempfile
import time
from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Generic, TypeVar

EA_PGM = Path(r"C:\Program Files (x86)\AutomationDirect\C-more HMI Ver9.03\EA-PGM.exe")
# EA-PGM.exe of C-more 9.03 has the file version 9.3.0.111. pycmore accepts any build of 9.3.
SUPPORTED_VERSION = (9, 3)


@dataclass(frozen=True)
class Editor:
    """A version of EA-PGM that a desktop can launch."""

    name: str
    exe: Path
    version: tuple[int, int]  # The first two numbers of the file version.
    title: str  # The main frame's title with no project open.
    open_title: str  # The start of that title while a project is open.
    folder: str  # The start of the name of its working folder in %TEMP%.
    suffix: str  # The suffix of the projects that it saves.
    start_dialog: str = "Start a Project"  # The start of the title of its first dialog.
    # Classes of windows that it has and that no session has to answer.
    ignored_classes: frozenset[str] = frozenset()


CM5 = Editor(
    "EA-PGM 9.03",
    EA_PGM,
    SUPPORTED_VERSION,
    "C-more HMI (Ver9.03)",
    "C-more HMI (Ver9.03)",
    "CMv9",
    ".cmpv",
)

# EA-PGM's command ids, from the string table of EA-PGM.exe. They are the same in 9.03 and in
# 6.80.
OPEN_PROJECT = 40362
CLOSE_PROJECT = 40363
SAVE_PROJECT_AS = 40365

# MSAA state bits (oleacc.h)
STATE_UNAVAILABLE = 0x1
STATE_SELECTED = 0x2
STATE_CHECKED = 0x10
STATE_INVISIBLE = 0x8000

# MSAA roles (oleacc.h). ``Desktop.press`` presses only controls with one of these roles.
ROLE_PUSHBUTTON = 43
ROLE_CHECKBUTTON = 44
ROLE_RADIOBUTTON = 45
# The Open button of the file dialog that the Message Database's Import button opens is a
# split button.
# BM_CLICK on a split button runs its main action, and does not open its drop-down menu.
ROLE_SPLITBUTTON = 62
PRESSABLE_ROLES = {ROLE_PUSHBUTTON, ROLE_CHECKBUTTON, ROLE_RADIOBUTTON, ROLE_SPLITBUTTON}


class ForbiddenCommandError(RuntimeError):
    """Raised for a WM_COMMAND outside ``Desktop.allowed_commands``, or to a window of another
    process."""


class PressRefusedError(RuntimeError):
    """Raised when ``Desktop.press`` refuses to press a control."""


class VersionError(RuntimeError):
    """Raised for an EA-PGM whose file version is not that of the session's ``Editor``."""


class CmoreRunningError(RuntimeError):
    """Raised when an EA-PGM already runs and the desktop's ``refuses_other_ea_pgm`` is True."""


class IsolationError(RuntimeError):
    """Raised when EA-PGM did not make its working folder in the session's own temp folder.

    *timed_out* is True if EA-PGM still ran when its time was over.
    """

    def __init__(self, message: str, *, timed_out: bool = False) -> None:
        super().__init__(message)
        self.timed_out = timed_out


class ForeignWindowError(RuntimeError):
    """Raised when ``Desktop.set_text`` is given a window of a process that the desktop did
    not launch."""


class DesktopError(RuntimeError):
    """Raised when the hidden desktop or a process on it cannot be set up or ended."""


def check_version(
    exe: Path, version: tuple[int, int, int, int] | None, editor: Editor = CM5
) -> None:
    """Raise VersionError unless *version*, the file version of *exe*, is that of *editor*."""
    wanted = ".".join(map(str, editor.version))
    if version is None:
        raise VersionError(f"{exe} has no file version. This run drives only {editor.name}.")
    if version[:2] != editor.version:
        shown = ".".join(str(part) for part in version)
        raise VersionError(
            f"{exe} has the file version {shown}. This run drives only {editor.name} "
            f"({wanted}.x.x)."
        )


@dataclass(frozen=True)
class Window:
    """A visible top-level window."""

    hwnd: int
    cls: str
    title: str
    owner: int  # GW_OWNER, 0 for none
    enabled: bool
    rect: tuple[int, int, int, int]  # left, top, right, bottom


@dataclass(frozen=True)
class Control:
    """A child window of a top-level window, at any depth.

    *text* is the answer to WM_GETTEXT, or None if the control did not answer.
    """

    hwnd: int
    parent: int
    cls: str
    id: int
    text: str | None
    visible: bool
    enabled: bool
    rect: tuple[int, int, int, int]


# The classes of the controls in the dialogs of EA1-PGM that Borland's library draws.
_BORLAND_CLASSES = {
    "button": {"tbutton", "tcheckbox", "tradiobutton"},
    "combobox": {"tcombobox"},
    "edit": {"tedit"},
}


def is_class(cls: str, base: str) -> bool:
    """Return whether the window class *cls* is a control of the kind *base*.

    *base* is in lower case, for example ``"combobox"``. WinForms names its classes like
    ``WindowsForms10.COMBOBOX.app.0.2bf8098_r6_ad1``, and Borland's library like ``TComboBox``.
    A check box is a ``"button"``, as in Windows.
    """
    name = cls.casefold()
    return (
        name == base
        or name.startswith(f"windowsforms10.{base}.")
        or name in _BORLAND_CLASSES.get(base, ())
    )


@dataclass(frozen=True)
class Accessible:
    """What MSAA reports for a window: its name, its role and its state bits."""

    name: str | None
    role: int | None
    state: int

    @property
    def unavailable(self) -> bool:
        return bool(self.state & STATE_UNAVAILABLE)

    @property
    def invisible(self) -> bool:
        return bool(self.state & STATE_INVISIBLE)

    @property
    def checked(self) -> bool:
        return bool(self.state & STATE_CHECKED)

    @property
    def selected(self) -> bool:
        return bool(self.state & STATE_SELECTED)


@dataclass(frozen=True)
class Pressed:
    """The result of ``Desktop.press``.

    *before* is what MSAA reported before the press.

    *answered* is True if the control returned from BM_CLICK within the timeout. It is False
    if EA-PGM was busy. It is also False if the click opened a modal dialog. The control
    returns from BM_CLICK only when that dialog closes, so the dialog is still open.

    *after* is what MSAA reported after the press. It is None if MSAA can no longer read the
    control, for example because its dialog closed.
    """

    before: Accessible
    answered: bool
    after: Accessible | None


class Desktop(ABC):
    """What pycmore may do on the hidden desktop."""

    #: The commands that ``command`` may send, by id, with their names. A subclass can replace
    #: the whole list. Nothing can add to this one.
    allowed_commands: Mapping[int, str] = MappingProxyType(
        {
            OPEN_PROJECT: "Open Project",
            CLOSE_PROJECT: "Close Project",
            SAVE_PROJECT_AS: "Save Project As",
        }
    )
    #: Whether ``hidden_session`` refuses to start while another EA-PGM runs.
    refuses_other_ea_pgm = False
    #: The folder that EA-PGM uses as its ``%TEMP%``, or None before ``launch``.
    temp_folder: Path | None = None
    #: Whether ``hidden_session`` saw an EA-PGM that it did not launch, when the session started
    #: or when it ended. It is None if the session could not look.
    other_ea_pgm: bool | None = None

    def launch(self, exe: Path, temp: Path, editor: Editor = CM5) -> int:
        """Start *exe* on the hidden desktop with *temp* as its ``%TEMP%`` and return its pid.

        Raise VersionError, before anything starts, if the file version of *exe* is not that
        of *editor*.
        """
        check_version(exe, self.file_version(exe), editor)
        self.temp_folder = temp
        return self._launch(exe, temp)

    def command(self, hwnd: int, command_id: int) -> str:
        """Post WM_COMMAND *command_id* to *hwnd* and return the command's name.

        No other method of this class sends a command. Before it sends anything, it raises
        ForbiddenCommandError in two cases: the command is not in ``allowed_commands``, or
        *hwnd* belongs to a process that this desktop did not launch.
        """
        name = self.allowed_commands.get(command_id)
        if name is None:
            raise ForbiddenCommandError(
                f"pycmore refused to send WM_COMMAND {command_id}. To the C-more that it starts "
                f"itself, it sends only these commands: {', '.join(self.allowed_commands.values())}."
            )
        self._check_owner(hwnd, ForbiddenCommandError, f"send WM_COMMAND {command_id} to")
        self._post_command(hwnd, command_id)
        return name

    def press(self, hwnd: int, timeout: float = 5.0) -> Pressed:
        """Send BM_CLICK to *hwnd*, wait up to *timeout* seconds, and read its state back.

        ``Win32Desktop`` waits 30 seconds at most, whatever *timeout* is.

        No other method of this class presses a control. Before it sends anything, it raises
        PressRefusedError in these cases:

        - *hwnd* belongs to a process that this desktop did not launch.
        - MSAA cannot read the control.
        - MSAA reports the control unavailable or invisible.
        - The control's MSAA role is not a push button, split button, check box or radio
          button.

        WinForms controls answer BM_GETCHECK with 0 whatever their state, so the caller checks
        ``Pressed.after`` instead.
        """
        self._check_owner(hwnd, PressRefusedError, "press")
        before = self.accessible(hwnd)
        if before is None:
            raise PressRefusedError(f"Refused to press {hwnd:#x}: MSAA cannot read it.")
        if before.unavailable or before.invisible:
            why = "unavailable" if before.unavailable else "invisible"
            raise PressRefusedError(
                f"Refused to press {hwnd:#x} ({before.name!r}): MSAA reports it {why}."
            )
        if before.role not in PRESSABLE_ROLES:
            raise PressRefusedError(
                f"Refused to press {hwnd:#x} ({before.name!r}): its MSAA role is {before.role}. "
                "pycmore presses only push buttons, split buttons, check boxes and radio "
                "buttons."
            )
        answered = self._send_click(hwnd, timeout)
        return Pressed(before=before, answered=answered, after=self.accessible(hwnd))

    def set_text(self, hwnd: int, text: str) -> bool:
        """Send WM_SETTEXT and return whether *hwnd* answered.

        Raise ForeignWindowError, and send nothing, if *hwnd* belongs to a process that this
        desktop did not launch.
        """
        self._check_owner(hwnd, ForeignWindowError, "set the text of")
        return self._set_text(hwnd, text)

    def _check_owner(self, hwnd: int, error: type[Exception], what: str) -> None:
        pid = self.window_pid(hwnd)
        if pid is None or pid not in self.launched():
            raise error(
                f"Refused to {what} {hwnd:#x}: it belongs to process {pid}, "
                "which this desktop did not launch."
            )

    @abstractmethod
    def _launch(self, exe: Path, temp: Path) -> int: ...

    @abstractmethod
    def _post_command(self, hwnd: int, command_id: int) -> None: ...

    @abstractmethod
    def _send_click(self, hwnd: int, timeout: float) -> bool:
        """Send BM_CLICK to *hwnd* and return whether it answered within *timeout* seconds."""

    @abstractmethod
    def file_version(self, exe: Path) -> tuple[int, int, int, int] | None:
        """Return the file version of *exe* (major, minor, build, revision), or None if it has
        none."""

    @abstractmethod
    def cmore_processes(self) -> list[int]:
        """Return the pid of every EA-PGM.exe running on this machine, in any version, on any
        desktop."""

    @abstractmethod
    def launched(self) -> set[int]:
        """Return the pid of every process that this desktop launched, running or not."""

    @abstractmethod
    def window_pid(self, hwnd: int) -> int | None:
        """Return the pid of the process that owns *hwnd*, or None if *hwnd* is no window.

        It sends no message.
        """

    @abstractmethod
    def class_name(self, hwnd: int) -> str:
        """Return *hwnd*'s window class (GetClassName). It sends no message."""

    @abstractmethod
    def alive(self, pid: int) -> bool:
        """Return whether the process that this desktop launched as *pid* still runs."""

    @abstractmethod
    def shutdown(self) -> None:
        """End every process that this desktop launched, with their child processes.

        Raise DesktopError if one of them still runs afterwards. If a call raised, or if Ctrl+C
        stopped it, the next call does what is left. After a call that returned, another call
        does nothing.
        """

    @abstractmethod
    def all_ended(self) -> bool:
        """Return whether every process that this desktop launched, and every child process of
        one, is known to have ended. It is also True if the desktop launched none."""

    @abstractmethod
    def windows(self, pid: int) -> list[Window]:
        """Return the visible top-level windows of *pid* on the hidden desktop."""

    @abstractmethod
    def controls(self, hwnd: int) -> list[Control]:
        """Return every child window of *hwnd*, at any depth.

        It sends each child WM_GETTEXT and no other message.
        """

    @abstractmethod
    def read_text(self, hwnd: int) -> str | None:
        """Return *hwnd*'s text by WM_GETTEXT, or None if it does not answer."""

    @abstractmethod
    def _set_text(self, hwnd: int, text: str) -> bool: ...

    @abstractmethod
    def accessible(self, hwnd: int) -> Accessible | None:
        """Return what MSAA reports for *hwnd*, or None if it cannot read it."""

    @abstractmethod
    def screenshot(self, hwnd: int, path: Path) -> bool:
        """Save *hwnd* as a PNG at *path* (PrintWindow) and return whether it could."""


DesktopT = TypeVar("DesktopT", bound=Desktop)

# The start of the name of a session's temp folder. It must not start with the ``folder`` of an
# Editor, because EA-PGM may delete such folders in the user's %TEMP% when it starts.
_TEMP_PREFIX = "pycmore-ea-"
# How long a session waits for EA-PGM to make its working folder, and how long it tries to
# delete the temp folder after EA-PGM has ended, in seconds.
_ISOLATION_TIMEOUT = 90.0
_REMOVE_TIMEOUT = 10.0


def _find_other_ea_pgms(desktop: Desktop, pid: int | None = None) -> list[int]:
    """Return the pids of the EA-PGMs that *desktop* did not launch, and set its
    ``other_ea_pgm``.

    *pid* is the session's EA-PGM, if it has started. Once ``other_ea_pgm`` is True, it stays
    True.
    """
    own = desktop.launched() | {pid}
    others = [other for other in desktop.cmore_processes() if other not in own]
    desktop.other_ea_pgm = bool(desktop.other_ea_pgm or others)
    return others


def _wait_isolated(
    desktop: Desktop,
    pid: int,
    temp: Path,
    editor: Editor = CM5,
    timeout: float | None = None,
) -> None:
    """Wait until EA-PGM has made its working folder in *temp*, such as ``CMv9 (<hwnd>)``.

    Raise IsolationError if EA-PGM ends first, or if the folder does not appear within *timeout*
    seconds. *timeout* is ``_ISOLATION_TIMEOUT`` if it is None.
    """
    timeout = _ISOLATION_TIMEOUT if timeout is None else timeout
    end = time.monotonic() + timeout
    while not [path for path in temp.glob(f"{editor.folder} (*)") if path.is_dir()]:
        ended = not desktop.alive(pid)
        if ended:
            why = "EA-PGM ended before it made its working folder."
        elif time.monotonic() >= end:
            why = f"EA-PGM made no {editor.folder} folder in {temp} within {timeout} s."
        else:
            time.sleep(0.1)
            continue
        with suppress(OSError):
            _find_other_ea_pgms(desktop, pid)
        if desktop.other_ea_pgm:
            why += (
                " Another EA-PGM runs, and pycmore's own may have changed its working folder. "
                "Check the project that is open there."
            )
        raise IsolationError(
            f"pycmore sent its own EA-PGM no command and ended it. {why}", timed_out=not ended
        )


def _remove_read_only(remove: Callable[..., Any], path: str, _: object) -> None:
    """Clear the read-only bit of *path* and delete it. ``shutil.rmtree`` calls this function
    when it could not delete *path*.

    If the failed call was not a delete, raise its error again.
    """
    if remove not in (os.unlink, os.remove, os.rmdir):
        raise  # rmtree calls this function in its except block.
    os.chmod(path, stat.S_IWRITE)
    remove(path)


def _delete_tree(folder: Path) -> None:
    """Delete *folder* with everything in it, read-only files too."""
    if sys.version_info >= (3, 12):
        shutil.rmtree(folder, onexc=_remove_read_only)
    else:
        shutil.rmtree(folder, onerror=_remove_read_only)


def _remove_temp_folder(folder: Path, end: float) -> None:
    """Delete *folder*, which a session made for its EA-PGM.

    Windows can keep a file in use for a moment after its process has ended, so try again until
    ``time.monotonic()`` is *end*. Raise DesktopError if the folder is still there then.
    """
    while True:
        try:
            _delete_tree(folder)
            return
        except FileNotFoundError:
            if not folder.exists():
                return
            error = "a file in it disappeared"
        except OSError as exc:
            error = str(exc)
        if time.monotonic() >= end:
            raise DesktopError(
                f"Could not delete the session's temp folder {folder}: {error}. Delete it by hand."
            )
        time.sleep(0.2)


def _describe(error: BaseException) -> str:
    return f"{type(error).__name__}: {error}".removesuffix(": ")


class HiddenSession(Generic[DesktopT]):
    """One EA-PGM on a hidden desktop, from its start to its end. ``hidden_session`` makes it.

    No other code ends the EA-PGM of a session or deletes its temp folder. ``__enter__``,
    ``__exit__`` and ``close`` all call ``_end``, and ``_end`` keeps these promises:

    - When the session returns or raises, its EA-PGM has ended, or the exception names its pid.
      If Ctrl+C comes after the session has raised that exception, the exception is the
      ``__context__`` of the KeyboardInterrupt. ``_end`` ends only processes that the desktop
      launched.
    - The temp folder is deleted only after every process of the session is known to have ended.
      If the folder stays, the exception says where it is.
    - The first error comes out, and later ones become notes on it. A KeyboardInterrupt always
      comes out. An earlier error then becomes a note on it.
    - A Ctrl+C stops only the step that runs. ``_end`` notes it and goes on until it is done.
      This holds for one Ctrl+C at any moment. If one comes just before ``_end`` begins and a
      second one just before ``close`` calls it again, nothing ends the EA-PGM.

    Python can raise KeyboardInterrupt between the end of a ``with`` block and the first line of
    ``__exit__``. ``_end`` does not run then. ``contextlib.closing`` calls ``close`` in that case,
    so write the ``with`` statement like this::

        session = hidden_session(Win32Desktop)
        with closing(session), session as (desktop, pid):
            ...

    A session starts only one time.
    """

    def __init__(
        self,
        desktop_factory: Callable[[], DesktopT],
        exe: Path | None,
        editor: Editor,
        timeout: float | None,
    ) -> None:
        self._factory = desktop_factory
        self._exe = exe or editor.exe
        self._editor = editor
        self._timeout = timeout
        self._desktop: DesktopT | None = None
        self._temp: Path | None = None
        self._pid: int | None = None
        self._error: BaseException | None = None  # The exception that the session raises
        self._started = False
        # The steps that ``_end`` has finished.
        self._searched = False
        self._shut_down = False
        self._ended = False  # Every process of the session is known to have ended.
        self._remove_until: float | None = None
        self._done = False

    def __enter__(self) -> tuple[DesktopT, int]:
        if self._started:
            raise RuntimeError("This session was started before. Call hidden_session again.")
        self._started = True
        try:
            return self._start()
        except BaseException as exc:
            error = self._end(exc)
        assert error is not None  # ``_end`` returns the exception that it got, or another one.
        raise error

    def __exit__(self, kind: object, exc: BaseException | None, traceback: object) -> None:
        error = self._end(exc)
        if error is not None and error is not exc:
            raise error

    def close(self) -> None:
        """End the session if ``__exit__`` has not done so."""
        exc = sys.exception()
        # Without an active exception, the caller has already handled the session's error.
        if self._done and (self._error is None or exc is None):
            return
        # A Ctrl+C after the end of ``_end`` does not have the session's error as a note yet.
        error = self._end(exc)
        if error is not None and error is not exc:
            raise error

    def _start(self) -> tuple[DesktopT, int]:
        # Each thing goes into its attribute before the next step, so that ``_end`` finds it.
        desktop = self._desktop = self._factory()
        running = _find_other_ea_pgms(desktop)
        if running and desktop.refuses_other_ea_pgm:
            raise CmoreRunningError(
                f"EA-PGM already runs on this machine (pid {', '.join(map(str, running))}). "
                "pycmore did not start it and leaves it alone. This run can start only while "
                "no other EA-PGM runs. Run it again after the user of that C-more has finished "
                "there."
            )
        # resolve() also turns a short 8.3 path into the long one. tempfile.mkdtemp would make
        # the folder before the session knows its name.
        root = Path(tempfile.gettempdir()).resolve()
        self._temp = root / f"{_TEMP_PREFIX}{secrets.token_hex(8)}"
        self._temp.mkdir(mode=0o700)
        self._pid = desktop.launch(self._exe, self._temp, self._editor)
        _wait_isolated(desktop, self._pid, self._temp, self._editor, self._timeout)
        return desktop, self._pid

    def _end(self, error: BaseException | None) -> BaseException | None:
        """End EA-PGM, delete the temp folder, and return the exception that the session raises.

        *error* is the exception that ends the session, or None. If ``_end`` has done its work
        already, it does not do it again.
        """
        while True:
            try:
                if error is not None:
                    self._keep(error)
                self._take_steps()
                return self._error
            except BaseException as exc:  # A Ctrl+C. ``_take_steps`` catches every Exception.
                error = exc

    def _take_steps(self) -> None:
        """Take the steps that are left. If a Ctrl+C stops a step, the next call repeats it."""
        desktop = self._desktop
        if desktop is None or self._done:
            return
        if not self._searched:
            self._searched = True
            # The user may have opened C-more during the session.
            with suppress(Exception):
                _find_other_ea_pgms(desktop, self._pid)
        if not self._shut_down:
            failure: Exception | None = None
            ended = False
            try:
                desktop.shutdown()
            except Exception as exc:
                failure = exc
            with suppress(Exception):
                ended = desktop.all_ended()
            if not ended:
                failure = self._not_ended(desktop, failure)
            if failure is not None:
                self._keep(failure)
            self._ended = ended
            self._shut_down = True
        if self._ended and self._temp is not None:
            if self._remove_until is None:
                self._remove_until = time.monotonic() + _REMOVE_TIMEOUT
            try:
                _remove_temp_folder(self._temp, self._remove_until)
            except Exception as exc:
                self._keep(exc)
        self._done = True

    def _not_ended(self, desktop: DesktopT, failure: Exception | None) -> DesktopError:
        """Return the error for a session whose processes may still run. *failure* is what
        ``shutdown`` raised, or None."""
        parts = []
        if failure is not None:
            parts.append(str(failure) if isinstance(failure, DesktopError) else _describe(failure))
        pids = [] if self._pid is None else [self._pid]
        if not pids:  # A Ctrl+C came before the launch returned the pid.
            with suppress(Exception):
                pids = sorted(desktop.launched())
        shown = f"pid {', '.join(map(str, pids))}" if pids else "its pid is not known"
        parts.append(
            f"The EA-PGM that pycmore started ({shown}), or a child process of it, may still run."
        )
        if self._temp is not None:
            parts.append(
                f"So pycmore kept its temp folder {self._temp}. Delete the folder by hand after "
                "that EA-PGM has ended."
            )
        error = DesktopError(" ".join(parts))
        error.__cause__ = failure
        return error

    def _keep(self, exc: BaseException) -> None:
        """Make *exc* the exception that the session raises, or a note on that exception."""
        first = self._error
        if exc is first:
            return
        if first is None:
            self._error = exc
        elif isinstance(exc, KeyboardInterrupt) and not isinstance(first, KeyboardInterrupt):
            _add_note(exc, f"Before the Ctrl+C, there was another error. {_describe(first)}")
            for note in getattr(first, "__notes__", ()):
                _add_note(exc, note)
            self._error = exc
        elif isinstance(exc, KeyboardInterrupt):
            _add_note(first, "Ctrl+C came again while pycmore was ending its EA-PGM.")
        elif str(exc) != str(first):  # A step that a Ctrl+C stopped can fail in the same way.
            _add_note(first, f"The session's cleanup failed too. {_describe(exc)}")


def _add_note(error: BaseException, note: str) -> None:
    if note not in getattr(error, "__notes__", ()):
        error.add_note(note)


def hidden_session(
    desktop_factory: Callable[[], DesktopT],
    *,
    exe: Path | None = None,
    editor: Editor = CM5,
    timeout: float | None = None,
) -> HiddenSession[DesktopT]:
    """Return a session that launches *editor* on the desktop that *desktop_factory* makes.

    Use it in a ``with`` statement, as ``HiddenSession`` shows. The statement gets the desktop
    and the pid of EA-PGM. ``HiddenSession`` also says how a session ends.

    *exe* is the program to launch, if it is not at ``editor.exe``. *timeout* is how many seconds
    EA-PGM may take to make its working folder. It is ``_ISOLATION_TIMEOUT`` if you leave it out.

    The session does not take the C-more lock. Code in ``devtools/`` uses ``cmore_session``,
    which does.

    The session may run while another EA-PGM runs, such as the user's. ``other_ea_pgm`` of the
    desktop says whether one did. If the desktop's ``refuses_other_ea_pgm`` is True, the session
    raises CmoreRunningError instead, and nothing starts.

    EA-PGM gets a new folder as its ``%TEMP%``, and ``temp_folder`` of the desktop is its path.
    The ``with`` block starts once EA-PGM's working folder, such as ``CMv9 (<hwnd>)``, has
    appeared there. If it does not appear, the session ends EA-PGM and raises IsolationError.
    This check comes after EA-PGM has started, so it cannot undo what EA-PGM did to the user's
    ``%TEMP%``.

    The temp folder stays in these cases:

    - pycmore does not know whether every process of the session has ended.
    - Another program uses a file in the folder for more than ``_REMOVE_TIMEOUT`` seconds.
    - Python itself is ended. Windows then ends EA-PGM.

    In the first two cases, the session raises DesktopError. If another exception already ends
    the session, the failure becomes a note on that exception.
    """
    return HiddenSession(desktop_factory, exe, editor, timeout)


def _survivors_message(processes: Mapping[int, str]) -> str:
    """Return the error text for *processes*, the pid and program name of each process that
    pycmore started and could not end."""
    listed = ", ".join(f"pid {pid} ({name})" for pid, name in sorted(processes.items()))
    return (
        f"These processes that pycmore started still ran after {_SHUTDOWN_TIMEOUT} s: {listed}. "
        "pycmore then closed their job, which should end them. If one of these pids still "
        "runs under the same name, end it in Task Manager by its pid. Do not end any other "
        "EA-PGM.exe or msedgewebview2.exe. pycmore did not start it, and it may hold a "
        "project that is open."
    )


def environment_block(environment: Mapping[str, str], temp: Path) -> str:
    """Return the environment block for CreateProcessW: *environment* with ``TEMP`` and ``TMP``
    set to *temp*.

    Each entry ends with a NUL. The entries are sorted by name without regard to case, as
    CreateProcessW asks. The caller's buffer adds the NUL that ends the block.
    """
    entries = {k: v for k, v in environment.items() if k.upper() not in ("TEMP", "TMP")}
    entries |= {"TEMP": str(temp), "TMP": str(temp)}
    return "".join(f"{name}={entries[name]}\0" for name in sorted(entries, key=str.upper))


# ---------------------------------------------------------------------------
# Win32

WM_NULL = 0x0000
WM_SETTEXT = 0x000C
WM_GETTEXT = 0x000D
WM_GETTEXTLENGTH = 0x000E
WM_COMMAND = 0x0111
BM_CLICK = 0x00F5

SMTO_ABORTIFHUNG = 0x0002

GW_OWNER = 4
GENERIC_ALL = 0x10000000
CREATE_SUSPENDED = 0x00000004
CREATE_UNICODE_ENVIRONMENT = 0x00000400
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
JOB_OBJECT_BASIC_PROCESS_ID_LIST = 3
JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
TH32CS_SNAPPROCESS = 0x2
WAIT_OBJECT_0 = 0
SYNCHRONIZE = 0x100000
ERROR_INVALID_PARAMETER = 87
PW_RENDERFULLCONTENT = 0x2
OBJID_CLIENT = 0xFFFFFFFC  # -4 as a DWORD
COINIT_MULTITHREADED = 0x0
VT_I4 = 3
_MESSAGE_TIMEOUT_MS = 5000
_SHUTDOWN_TIMEOUT = 15.0
# The longest that a Win32Desktop call may take before Win32Desktop ends EA-PGM.
_CALL_TIMEOUT = 60.0
# The longest that ``press`` waits for BM_CLICK, so that the click stays below _CALL_TIMEOUT.
_MAX_CLICK_TIMEOUT = 30.0
_ULONG_PTR = ctypes.c_size_t


class _StartupInfo(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("lpReserved", wintypes.LPWSTR),
        ("lpDesktop", wintypes.LPWSTR),
        ("lpTitle", wintypes.LPWSTR),
        ("dwX", wintypes.DWORD),
        ("dwY", wintypes.DWORD),
        ("dwXSize", wintypes.DWORD),
        ("dwYSize", wintypes.DWORD),
        ("dwXCountChars", wintypes.DWORD),
        ("dwYCountChars", wintypes.DWORD),
        ("dwFillAttribute", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("wShowWindow", wintypes.WORD),
        ("cbReserved2", wintypes.WORD),
        ("lpReserved2", ctypes.c_void_p),
        ("hStdInput", wintypes.HANDLE),
        ("hStdOutput", wintypes.HANDLE),
        ("hStdError", wintypes.HANDLE),
    ]


class _ProcessInformation(ctypes.Structure):
    _fields_ = [
        ("hProcess", wintypes.HANDLE),
        ("hThread", wintypes.HANDLE),
        ("dwProcessId", wintypes.DWORD),
        ("dwThreadId", wintypes.DWORD),
    ]


class _ProcessEntry(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", _ULONG_PTR),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", ctypes.c_wchar * 260),
    ]


class _BasicLimitInformation(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class _ExtendedLimitInformation(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _BasicLimitInformation),
        ("IoInfo", ctypes.c_uint64 * 6),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


class _BasicProcessIdList(ctypes.Structure):
    # Windows declares ProcessIdList with one element, and the caller makes room for more.
    _fields_ = [
        ("NumberOfAssignedProcesses", wintypes.DWORD),
        ("NumberOfProcessIdsInList", wintypes.DWORD),
        ("ProcessIdList", _ULONG_PTR * 1024),
    ]


class _FixedFileInfo(ctypes.Structure):
    _fields_ = [
        ("dwSignature", wintypes.DWORD),
        ("dwStrucVersion", wintypes.DWORD),
        ("dwFileVersionMS", wintypes.DWORD),
        ("dwFileVersionLS", wintypes.DWORD),
        ("dwProductVersionMS", wintypes.DWORD),
        ("dwProductVersionLS", wintypes.DWORD),
        ("dwFileFlagsMask", wintypes.DWORD),
        ("dwFileFlags", wintypes.DWORD),
        ("dwFileOS", wintypes.DWORD),
        ("dwFileType", wintypes.DWORD),
        ("dwFileSubtype", wintypes.DWORD),
        ("dwFileDateMS", wintypes.DWORD),
        ("dwFileDateLS", wintypes.DWORD),
    ]


class _BitmapInfoHeader(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", ctypes.c_long),
        ("biHeight", ctypes.c_long),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", ctypes.c_long),
        ("biYPelsPerMeter", ctypes.c_long),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class _Guid(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


# {618736E0-3C3D-11CF-810C-00AA00389B71}
_IID_IACCESSIBLE = _Guid(
    0x618736E0, 0x3C3D, 0x11CF, (ctypes.c_ubyte * 8)(0x81, 0x0C, 0x00, 0xAA, 0x00, 0x38, 0x9B, 0x71)
)


class _Variant(ctypes.Structure):
    # VARIANT is 16 bytes on 32-bit Windows and 24 bytes on 64-bit Windows.
    _fields_ = [
        ("vt", ctypes.c_ushort),
        ("reserved1", ctypes.c_ushort),
        ("reserved2", ctypes.c_ushort),
        ("reserved3", ctypes.c_ushort),
        ("value", ctypes.c_longlong),
    ] + ([("record", ctypes.c_void_p)] if ctypes.sizeof(ctypes.c_void_p) == 8 else [])


# IAccessible's vtable: IUnknown (3 slots), IDispatch (4), then its own properties.
_RELEASE = 2
_GET_ACC_NAME = 10
_GET_ACC_ROLE = 13
_GET_ACC_STATE = 14


def _png(width: int, height: int, bgra: bytes) -> bytes:
    """Return a PNG of top-down 32-bit BGRA pixels."""
    import struct
    import zlib

    rgb = bytearray(width * height * 3)
    rgb[0::3] = bgra[2::4]
    rgb[1::3] = bgra[1::4]
    rgb[2::3] = bgra[0::4]
    stride = width * 3
    raw = b"".join(b"\x00" + rgb[y * stride : (y + 1) * stride] for y in range(height))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(bytes(raw), 6))
        + chunk(b"IEND", b"")
    )


def _on_desktop_thread(method: Callable[..., Any]) -> Callable[..., Any]:
    """Run *method* on the Win32Desktop's own thread, which is on the hidden desktop.

    Some calls there have no timeout of their own, such as AccessibleObjectFromWindow and
    PrintWindow. If *method* has not returned after ``_CALL_TIMEOUT`` seconds, the wrapper ends
    every process that the desktop launched and raises DesktopError. Ending EA-PGM also ends
    the call that waits on it.
    """

    @functools.wraps(method)
    def call(self: Win32Desktop, *args: Any, **kwargs: Any) -> Any:
        future = self._thread.submit(method, self, *args, **kwargs)
        try:
            return future.result(timeout=self._call_timeout)
        except TimeoutError:
            self._end_processes()
            raise DesktopError(
                f"EA-PGM did not answer {call.__name__} within {self._call_timeout} s. "
                "pycmore ended EA-PGM."
            ) from None

    return call


_desktop_numbers = itertools.count(1)


class _Win32Api:
    """The Win32 functions that Win32Desktop calls, with their argument types set."""

    # Declared here so that a type check on Linux, where __init__ raises at its first line,
    # still knows the attributes.
    WNDENUMPROC: Any
    user32: Any
    kernel32: Any
    version: Any
    gdi32: Any
    oleacc: Any
    ole32: Any
    oleaut32: Any

    def __init__(self) -> None:
        if sys.platform != "win32":
            raise DesktopError("Win32Desktop runs only on Windows.")
        D, H, W = wintypes.DWORD, wintypes.HANDLE, wintypes.HWND
        self.WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, W, wintypes.LPARAM)

        u = ctypes.WinDLL("user32", use_last_error=True)
        u.CreateDesktopW.argtypes = [
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            ctypes.c_void_p,
            D,
            D,
            ctypes.c_void_p,
        ]
        u.CreateDesktopW.restype = H
        u.CloseDesktop.argtypes = [H]
        u.CloseDesktop.restype = wintypes.BOOL
        u.SetThreadDesktop.argtypes = [H]
        u.SetThreadDesktop.restype = wintypes.BOOL
        u.EnumDesktopWindows.argtypes = [H, self.WNDENUMPROC, wintypes.LPARAM]
        u.EnumChildWindows.argtypes = [W, self.WNDENUMPROC, wintypes.LPARAM]
        u.GetWindowThreadProcessId.argtypes = [W, ctypes.POINTER(D)]
        u.GetWindowThreadProcessId.restype = D
        for name in ("IsWindowVisible", "IsWindowEnabled", "IsWindow"):
            getattr(u, name).argtypes = [W]
            getattr(u, name).restype = wintypes.BOOL
        u.GetClassNameW.argtypes = [W, wintypes.LPWSTR, ctypes.c_int]
        u.GetWindow.argtypes = [W, wintypes.UINT]
        u.GetWindow.restype = W
        u.GetParent.argtypes = [W]
        u.GetParent.restype = W
        u.GetDlgCtrlID.argtypes = [W]
        u.GetWindowRect.argtypes = [W, ctypes.POINTER(wintypes.RECT)]
        u.SendMessageTimeoutW.argtypes = [
            W,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
            wintypes.UINT,
            wintypes.UINT,
            ctypes.POINTER(_ULONG_PTR),
        ]
        u.SendMessageTimeoutW.restype = _ULONG_PTR
        u.PostMessageW.argtypes = [W, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        u.PostMessageW.restype = wintypes.BOOL
        u.PrintWindow.argtypes = [W, wintypes.HDC, wintypes.UINT]
        u.PrintWindow.restype = wintypes.BOOL
        u.GetDC.argtypes = [W]
        u.GetDC.restype = wintypes.HDC
        u.ReleaseDC.argtypes = [W, wintypes.HDC]
        self.user32 = u

        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateProcessW.argtypes = [
            wintypes.LPCWSTR,
            wintypes.LPWSTR,
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.BOOL,
            D,
            ctypes.c_void_p,
            wintypes.LPCWSTR,
            ctypes.POINTER(_StartupInfo),
            ctypes.POINTER(_ProcessInformation),
        ]
        k.CreateProcessW.restype = wintypes.BOOL
        k.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        k.CreateJobObjectW.restype = H
        k.SetInformationJobObject.argtypes = [H, ctypes.c_int, ctypes.c_void_p, D]
        k.SetInformationJobObject.restype = wintypes.BOOL
        k.QueryInformationJobObject.argtypes = [
            H,
            ctypes.c_int,
            ctypes.c_void_p,
            D,
            ctypes.POINTER(D),
        ]
        k.QueryInformationJobObject.restype = wintypes.BOOL
        k.AssignProcessToJobObject.argtypes = [H, H]
        k.AssignProcessToJobObject.restype = wintypes.BOOL
        k.TerminateJobObject.argtypes = [H, wintypes.UINT]
        k.TerminateJobObject.restype = wintypes.BOOL
        k.OpenProcess.argtypes = [D, wintypes.BOOL, D]
        k.OpenProcess.restype = H
        k.TerminateProcess.argtypes = [H, wintypes.UINT]
        k.TerminateProcess.restype = wintypes.BOOL
        k.ResumeThread.argtypes = [H]
        k.ResumeThread.restype = D
        k.WaitForSingleObject.argtypes = [H, D]
        k.WaitForSingleObject.restype = D
        k.CloseHandle.argtypes = [H]
        k.CloseHandle.restype = wintypes.BOOL
        k.CreateToolhelp32Snapshot.argtypes = [D, D]
        k.CreateToolhelp32Snapshot.restype = H
        k.Process32FirstW.argtypes = [H, ctypes.POINTER(_ProcessEntry)]
        k.Process32FirstW.restype = wintypes.BOOL
        k.Process32NextW.argtypes = [H, ctypes.POINTER(_ProcessEntry)]
        k.Process32NextW.restype = wintypes.BOOL
        self.kernel32 = k

        v = ctypes.WinDLL("version", use_last_error=True)
        v.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(D)]
        v.GetFileVersionInfoSizeW.restype = D
        v.GetFileVersionInfoW.argtypes = [wintypes.LPCWSTR, D, D, ctypes.c_void_p]
        v.GetFileVersionInfoW.restype = wintypes.BOOL
        v.VerQueryValueW.argtypes = [
            ctypes.c_void_p,
            wintypes.LPCWSTR,
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(wintypes.UINT),
        ]
        v.VerQueryValueW.restype = wintypes.BOOL
        self.version = v

        g = ctypes.WinDLL("gdi32", use_last_error=True)
        g.CreateCompatibleDC.argtypes = [wintypes.HDC]
        g.CreateCompatibleDC.restype = wintypes.HDC
        g.CreateDIBSection.argtypes = [
            wintypes.HDC,
            ctypes.c_void_p,
            wintypes.UINT,
            ctypes.POINTER(ctypes.c_void_p),
            H,
            D,
        ]
        g.CreateDIBSection.restype = wintypes.HBITMAP
        g.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
        g.SelectObject.restype = wintypes.HGDIOBJ
        g.DeleteObject.argtypes = [wintypes.HGDIOBJ]
        g.DeleteDC.argtypes = [wintypes.HDC]
        self.gdi32 = g

        o = ctypes.WinDLL("oleacc")
        o.AccessibleObjectFromWindow.argtypes = [
            W,
            D,
            ctypes.POINTER(_Guid),
            ctypes.POINTER(ctypes.c_void_p),
        ]
        o.AccessibleObjectFromWindow.restype = ctypes.c_long
        self.oleacc = o

        ole = ctypes.WinDLL("ole32")
        ole.CoInitializeEx.argtypes = [ctypes.c_void_p, D]
        ole.CoInitializeEx.restype = ctypes.c_long
        ole.CoUninitialize.argtypes = []
        self.ole32 = ole

        aut = ctypes.WinDLL("oleaut32")
        aut.SysStringLen.argtypes = [ctypes.c_void_p]
        aut.SysStringLen.restype = wintypes.UINT
        aut.SysFreeString.argtypes = [ctypes.c_void_p]
        aut.VariantClear.argtypes = [ctypes.POINTER(_Variant)]
        aut.VariantClear.restype = ctypes.c_long
        self.oleaut32 = aut

    def error(self) -> OSError:
        assert sys.platform == "win32"
        return ctypes.WinError(ctypes.get_last_error())

    def method(self, obj: int, index: int, *argtypes: Any) -> Callable[..., int]:
        """Return the COM method in slot *index* of *obj*'s vtable."""
        assert sys.platform == "win32"
        vtable = ctypes.cast(ctypes.c_void_p(obj), ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))
        address = vtable[0][index]
        prototype = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)
        return prototype(address)


def read_file_version(exe: Path, api: _Win32Api | None = None) -> tuple[int, int, int, int] | None:
    """Return the file version of *exe*, or None if it has none. Create no desktop."""
    api = api or _Win32Api()
    size = api.version.GetFileVersionInfoSizeW(str(exe), None)
    if not size:
        return None
    data = ctypes.create_string_buffer(size)
    if not api.version.GetFileVersionInfoW(str(exe), 0, size, data):
        return None
    pointer = ctypes.c_void_p()
    length = wintypes.UINT()
    if not api.version.VerQueryValueW(data, "\\", ctypes.byref(pointer), ctypes.byref(length)):
        return None
    if not pointer.value or length.value < ctypes.sizeof(_FixedFileInfo):
        return None
    info = _FixedFileInfo.from_address(pointer.value)
    ms, ls = info.dwFileVersionMS, info.dwFileVersionLS
    return ms >> 16, ms & 0xFFFF, ls >> 16, ls & 0xFFFF


class Win32Desktop(Desktop):
    """The real desktop: a hidden desktop of its own, with EA-PGM on it.

    It creates the desktop when you create it, and runs every Win32 call on a thread of its
    own that it moves onto that desktop. The caller's thread stays on the user's desktop.

    Each process that it launches goes into a job object. Closing the job ends every process
    in it, and Windows closes the job when this Python process ends, however it ends.

    It posts each message, or sends it with a timeout. Some calls have no timeout of their
    own, such as AccessibleObjectFromWindow and PrintWindow. If a call on the desktop thread
    takes longer than ``_CALL_TIMEOUT`` seconds, it ends the job and raises DesktopError.
    """

    def __init__(self) -> None:
        self._api = _Win32Api()
        self._call_timeout = _CALL_TIMEOUT
        self._name = f"pycmore-{os.getpid()}-{next(_desktop_numbers)}"
        # The handle of each process by its pid, until ``shutdown`` sees that it has ended.
        self._processes: dict[int, int] = {}
        self._launched: set[int] = set()
        self._closed = False
        self._launching = False  # The desktop thread runs ``_launch``.
        self._left_desktop = False  # The desktop thread has run ``_leave_desktop``.
        self._job = self._create_job()
        self._desktop = self._make_desktop()
        if not self._desktop:
            error = self._api.error()
            self._api.kernel32.CloseHandle(self._job)
            raise DesktopError(f"CreateDesktop failed: {error}")
        self._thread = ThreadPoolExecutor(max_workers=1, thread_name_prefix=self._name)
        try:
            self._thread.submit(self._enter_desktop).result(timeout=self._call_timeout)
        except BaseException:
            self._thread.shutdown(wait=False)
            self._api.user32.CloseDesktop(self._desktop)
            self._api.kernel32.CloseHandle(self._job)
            raise

    def _make_desktop(self) -> int:
        """Create the hidden desktop named ``self._name`` and return its handle, or 0.

        Only the probe in ``devtools/visible_probe.py`` replaces this method.
        """
        return self._api.user32.CreateDesktopW(self._name, None, None, 0, GENERIC_ALL, None)

    def _create_job(self) -> int:
        k = self._api.kernel32
        job = k.CreateJobObjectW(None, None)
        if not job:
            raise DesktopError(f"CreateJobObject failed: {self._api.error()}")
        info = _ExtendedLimitInformation()
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not k.SetInformationJobObject(
            job, JOB_OBJECT_EXTENDED_LIMIT_INFORMATION, ctypes.byref(info), ctypes.sizeof(info)
        ):
            error = self._api.error()
            k.CloseHandle(job)
            raise DesktopError(f"SetInformationJobObject failed: {error}")
        return job

    def _end_processes(self) -> None:
        """End every process in the job. Any thread may call it."""
        if self._job is not None:
            self._api.kernel32.TerminateJobObject(self._job, 1)

    @property
    def name(self) -> str:
        """The desktop's name, in the window station WinSta0. It is the hidden desktop's name,
        or "Default" for the visible probe's desktop."""
        return self._name

    def _enter_desktop(self) -> None:
        # SetThreadDesktop fails once the thread owns a window, and COM can create one. So the
        # thread moves before it initializes COM.
        if not self._api.user32.SetThreadDesktop(self._desktop):
            raise DesktopError(f"SetThreadDesktop failed: {self._api.error()}")
        self._api.ole32.CoInitializeEx(None, COINIT_MULTITHREADED)

    def _leave_desktop(self) -> None:
        self._api.ole32.CoUninitialize()

    def _send(
        self,
        hwnd: int,
        msg: int,
        wparam: int = 0,
        lparam: object = 0,
        timeout_ms: int = _MESSAGE_TIMEOUT_MS,
    ) -> int | None:
        result = _ULONG_PTR()
        answered = self._api.user32.SendMessageTimeoutW(
            hwnd, msg, wparam, lparam, SMTO_ABORTIFHUNG, timeout_ms, ctypes.byref(result)
        )
        return result.value if answered else None

    def _answers(self, hwnd: int) -> bool:
        return self._send(hwnd, WM_NULL) is not None

    @_on_desktop_thread
    def _launch(self, exe: Path, temp: Path) -> int:
        self._launching = True
        try:
            return self._start_process(exe, temp)
        finally:
            self._launching = False

    def _start_process(self, exe: Path, temp: Path) -> int:
        api = self._api
        if self._closed:
            raise DesktopError("The desktop has shut down. Create a new one to launch EA-PGM.")
        startup = _StartupInfo()
        startup.cb = ctypes.sizeof(startup)
        startup.lpDesktop = f"WinSta0\\{self._name}"
        process = _ProcessInformation()
        command_line = ctypes.create_unicode_buffer(f'"{exe}"')
        environment = ctypes.create_unicode_buffer(environment_block(os.environ, temp))
        # The process starts suspended, so it is in the job before it can start a child.
        if not api.kernel32.CreateProcessW(
            str(exe),
            command_line,
            None,
            None,
            False,
            CREATE_SUSPENDED | CREATE_UNICODE_ENVIRONMENT,
            environment,
            str(exe.parent),
            ctypes.byref(startup),
            ctypes.byref(process),
        ):
            raise DesktopError(f"CreateProcess failed for {exe}: {api.error()}")
        if not api.kernel32.AssignProcessToJobObject(self._job, process.hProcess):
            error = api.error()
            api.kernel32.TerminateProcess(process.hProcess, 1)
            api.kernel32.CloseHandle(process.hThread)
            api.kernel32.CloseHandle(process.hProcess)
            raise DesktopError(f"AssignProcessToJobObject failed: {error}")
        try:
            self._prepare_process(process.hProcess)
        except BaseException:
            api.kernel32.TerminateProcess(process.hProcess, 1)
            api.kernel32.CloseHandle(process.hThread)
            api.kernel32.CloseHandle(process.hProcess)
            raise
        self._processes[process.dwProcessId] = process.hProcess
        self._launched.add(process.dwProcessId)
        # ``shutdown`` sets _closed before it ends the job. If it set _closed before this
        # check, the process must not run. If it sets it after, ending the job ends the
        # process, which is in the job by now.
        if self._closed:
            api.kernel32.TerminateProcess(process.hProcess, 1)
            api.kernel32.CloseHandle(process.hThread)
            raise DesktopError("The desktop shut down while EA-PGM started. pycmore ended it.")
        api.kernel32.ResumeThread(process.hThread)
        api.kernel32.CloseHandle(process.hThread)
        return process.dwProcessId

    def _prepare_process(self, handle: int) -> None:
        """Do nothing. A subclass can change the process *handle* here, before its first
        instruction runs. If this method raises, the process ends."""

    @_on_desktop_thread
    def _post_command(self, hwnd: int, command_id: int) -> None:
        if not self._api.user32.PostMessageW(hwnd, WM_COMMAND, command_id, 0):
            raise self._api.error()

    @_on_desktop_thread
    def _send_click(self, hwnd: int, timeout: float) -> bool:
        timeout_ms = int(min(timeout, _MAX_CLICK_TIMEOUT) * 1000)
        return self._send(hwnd, BM_CLICK, timeout_ms=timeout_ms) is not None

    def launched(self) -> set[int]:
        # Only processes that still run. The open handle keeps Windows from reusing a pid,
        # but a process that has ended owns no window to accept.
        return {pid for pid in self._launched if self.alive(pid)}

    def window_pid(self, hwnd: int) -> int | None:
        u = self._api.user32
        if not u.IsWindow(hwnd):
            return None
        pid = wintypes.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value

    def class_name(self, hwnd: int) -> str:
        return self._class_name(hwnd)

    def file_version(self, exe: Path) -> tuple[int, int, int, int] | None:
        return read_file_version(exe, self._api)

    def cmore_processes(self) -> list[int]:
        names = self._process_names()
        return [pid for pid, name in names.items() if name.casefold() == "ea-pgm.exe"]

    def _process_names(self) -> dict[int, str]:
        """Return the pid of every process on this machine and the file name of its program."""
        k = self._api.kernel32
        snapshot = k.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        if snapshot in (None, wintypes.HANDLE(-1).value):
            raise self._api.error()
        found: dict[int, str] = {}
        try:
            entry = _ProcessEntry()
            entry.dwSize = ctypes.sizeof(_ProcessEntry)
            more = k.Process32FirstW(snapshot, ctypes.byref(entry))
            while more:
                found[entry.th32ProcessID] = entry.szExeFile
                more = k.Process32NextW(snapshot, ctypes.byref(entry))
        finally:
            k.CloseHandle(snapshot)
        return found

    def alive(self, pid: int) -> bool:
        # ``shutdown`` closes the handle of each process that has ended and drops its pid.
        handle = self._processes.get(pid)
        if handle is None:
            return False
        return self._api.kernel32.WaitForSingleObject(handle, 0) != WAIT_OBJECT_0

    def _job_pids(self) -> set[int]:
        """Return the pid of every process in the job: those that this desktop launched, and
        their child processes, such as WebView2's."""
        if self._job is None:
            return set()
        info = _BasicProcessIdList()
        if not self._api.kernel32.QueryInformationJobObject(
            self._job,
            JOB_OBJECT_BASIC_PROCESS_ID_LIST,
            ctypes.byref(info),
            ctypes.sizeof(info),
            None,
        ):
            raise self._api.error()
        return set(info.ProcessIdList[: info.NumberOfProcessIdsInList])

    def all_ended(self) -> bool:
        # A launch that the desktop thread still runs can start a process.
        if self._launching:
            return False
        try:
            children = self._job_pids()
        except OSError:
            return False
        return not children and not any(self.alive(pid) for pid in list(self._processes))

    def shutdown(self) -> None:
        # A Ctrl+C can stop this method at any line, and the next call then does what is left.
        # So each step can run twice, and each handle leaves its attribute before it is closed.
        self._closed = True
        end = time.monotonic() + _SHUTDOWN_TIMEOUT
        # Ending EA-PGM first also ends a call on the desktop thread that waits on it.
        self._end_processes()
        # Wait for the call that the desktop thread runs, such as a launch after a Ctrl+C. A
        # process that such a launch started is in the job, or ended.
        drained = self._left_desktop or self._finishes(lambda: None)
        self._end_processes()
        survivors = self._wait_for_processes(end)
        job, self._job = self._job, None
        if job is not None:
            self._api.kernel32.CloseHandle(job)  # Closing the job ends any process that is left
        if drained and not self._left_desktop:
            self._finishes(self._leave_desktop_once)
        if self._left_desktop:
            # CloseDesktop fails while a thread of this process is on the desktop.
            self._thread.shutdown(wait=True)
            desktop, self._desktop = self._desktop, 0
            if desktop:
                self._api.user32.CloseDesktop(desktop)
        if survivors:
            raise DesktopError(_survivors_message(survivors))
        if not self._left_desktop:
            raise DesktopError(
                f"The desktop thread did not stop within {_SHUTDOWN_TIMEOUT} s. "
                f"The handle of the desktop {self._name} stays open until Python ends."
            )

    def _finishes(self, work: Callable[[], None]) -> bool:
        """Run *work* on the desktop thread and return whether it finished in time."""
        try:
            self._thread.submit(work).result(timeout=_SHUTDOWN_TIMEOUT)
        except TimeoutError:
            return False
        return True

    def _leave_desktop_once(self) -> None:
        if not self._left_desktop:
            self._leave_desktop()
            self._left_desktop = True

    def _wait_for_processes(self, end: float) -> dict[int, str]:
        """Wait until every process of this desktop has ended, or ``time.monotonic()`` is *end*.

        Return the pid and the program name of each process that still runs. Keep a handle to
        each of them, so that a later call can tell when it has ended.
        """
        k = self._api.kernel32
        for pid, handle in list(self._processes.items()):
            left_ms = max(0, int((end - time.monotonic()) * 1000))
            if k.WaitForSingleObject(handle, left_ms) == WAIT_OBJECT_0:
                del self._processes[pid]
                k.CloseHandle(handle)
        # The job also holds the child processes, such as WebView2's.
        while (children := self._job_pids()) and time.monotonic() < end:
            time.sleep(0.1)
        for pid in children - set(self._processes):
            handle = k.OpenProcess(SYNCHRONIZE, False, pid)
            # With the handle 0, the process counts as one that still runs.
            if handle or ctypes.get_last_error() != ERROR_INVALID_PARAMETER:
                self._processes[pid] = handle or 0
        names: dict[int, str] = {}
        if self._processes:
            with suppress(OSError):
                names = self._process_names()
        return {pid: names.get(pid, "name unknown") for pid in self._processes}

    def _window_rect(self, hwnd: int) -> tuple[int, int, int, int]:
        rect = wintypes.RECT()
        self._api.user32.GetWindowRect(hwnd, ctypes.byref(rect))
        return rect.left, rect.top, rect.right, rect.bottom

    def _class_name(self, hwnd: int) -> str:
        buffer = ctypes.create_unicode_buffer(256)
        self._api.user32.GetClassNameW(hwnd, buffer, 256)
        return buffer.value

    @_on_desktop_thread
    def windows(self, pid: int) -> list[Window]:
        u = self._api.user32
        hwnds: list[int] = []

        def callback(hwnd: int, _: int) -> bool:
            owner = wintypes.DWORD()
            u.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
            if owner.value == pid and u.IsWindowVisible(hwnd):
                hwnds.append(hwnd)
            return True

        u.EnumDesktopWindows(self._desktop, self._api.WNDENUMPROC(callback), 0)
        return [
            Window(
                hwnd=hwnd,
                cls=self._class_name(hwnd),
                title=self._read_text(hwnd) or "",
                owner=u.GetWindow(hwnd, GW_OWNER) or 0,
                enabled=bool(u.IsWindowEnabled(hwnd)),
                rect=self._window_rect(hwnd),
            )
            for hwnd in hwnds
        ]

    @_on_desktop_thread
    def controls(self, hwnd: int) -> list[Control]:
        u = self._api.user32
        hwnds: list[int] = []

        def callback(child: int, _: int) -> bool:
            hwnds.append(child)
            return True

        u.EnumChildWindows(hwnd, self._api.WNDENUMPROC(callback), 0)
        return [
            Control(
                hwnd=child,
                parent=u.GetParent(child) or 0,
                cls=self._class_name(child),
                id=u.GetDlgCtrlID(child),
                text=self._read_text(child),
                visible=bool(u.IsWindowVisible(child)),
                enabled=bool(u.IsWindowEnabled(child)),
                rect=self._window_rect(child),
            )
            for child in hwnds
            if u.IsWindow(child)  # A child may close while the list is read
        ]

    def _read_text(self, hwnd: int) -> str | None:
        length = self._send(hwnd, WM_GETTEXTLENGTH)
        if length is None:
            return None
        buffer = ctypes.create_unicode_buffer(length + 1)
        if self._send(hwnd, WM_GETTEXT, length + 1, ctypes.addressof(buffer)) is None:
            return None
        return buffer.value

    @_on_desktop_thread
    def read_text(self, hwnd: int) -> str | None:
        return self._read_text(hwnd)

    @_on_desktop_thread
    def _set_text(self, hwnd: int, text: str) -> bool:
        buffer = ctypes.create_unicode_buffer(text)
        return self._send(hwnd, WM_SETTEXT, 0, ctypes.addressof(buffer)) is not None

    @_on_desktop_thread
    def accessible(self, hwnd: int) -> Accessible | None:
        # AccessibleObjectFromWindow has no timeout. Ask first whether the window answers. If
        # it hangs later, the desktop thread's timeout ends EA-PGM.
        if not self._answers(hwnd):
            return None
        api = self._api
        pointer = ctypes.c_void_p()
        result = api.oleacc.AccessibleObjectFromWindow(
            hwnd, OBJID_CLIENT, ctypes.byref(_IID_IACCESSIBLE), ctypes.byref(pointer)
        )
        if result != 0 or not pointer.value:
            return None
        obj = pointer.value
        self_child = _Variant(vt=VT_I4, value=0)  # CHILDID_SELF
        # A role or state can come back as a string. VariantClear frees what a VARIANT holds.
        out = _Variant()
        role_out = _Variant()
        try:
            get_state = api.method(obj, _GET_ACC_STATE, _Variant, ctypes.POINTER(_Variant))
            if get_state(obj, self_child, ctypes.byref(out)) != 0 or out.vt != VT_I4:
                return None
            state = out.value & 0xFFFFFFFF
            get_role = api.method(obj, _GET_ACC_ROLE, _Variant, ctypes.POINTER(_Variant))
            ok = get_role(obj, self_child, ctypes.byref(role_out)) == 0
            role = role_out.value & 0xFFFFFFFF if ok and role_out.vt == VT_I4 else None
            bstr = ctypes.c_void_p()
            get_name = api.method(obj, _GET_ACC_NAME, _Variant, ctypes.POINTER(ctypes.c_void_p))
            name = None
            if get_name(obj, self_child, ctypes.byref(bstr)) == 0 and bstr.value:
                name = ctypes.wstring_at(bstr.value, api.oleaut32.SysStringLen(bstr.value))
                api.oleaut32.SysFreeString(bstr.value)
            return Accessible(name=name, role=role, state=state)
        finally:
            api.oleaut32.VariantClear(ctypes.byref(out))
            api.oleaut32.VariantClear(ctypes.byref(role_out))
            api.method(obj, _RELEASE)(obj)

    @_on_desktop_thread
    def screenshot(self, hwnd: int, path: Path) -> bool:
        # PrintWindow sends the window a message and has no timeout. Ask first whether the
        # window answers. If it hangs later, the desktop thread's timeout ends EA-PGM.
        if not self._answers(hwnd):
            return False
        left, top, right, bottom = self._window_rect(hwnd)
        width, height = right - left, bottom - top
        if width <= 0 or height <= 0:
            return False
        u, g = self._api.user32, self._api.gdi32
        header = _BitmapInfoHeader()
        header.biSize = ctypes.sizeof(_BitmapInfoHeader)
        header.biWidth = width
        header.biHeight = -height  # Top-down
        header.biPlanes = 1
        header.biBitCount = 32
        bits = ctypes.c_void_p()
        screen = u.GetDC(None)
        memory = g.CreateCompatibleDC(screen)
        bitmap = g.CreateDIBSection(screen, ctypes.byref(header), 0, ctypes.byref(bits), None, 0)
        try:
            if not memory or not bitmap or not bits.value:
                return False
            previous = g.SelectObject(memory, bitmap)
            printed = u.PrintWindow(hwnd, memory, PW_RENDERFULLCONTENT)
            g.SelectObject(memory, previous)
            if not printed:
                return False
            pixels = ctypes.string_at(bits.value, width * height * 4)
        finally:
            if bitmap:
                g.DeleteObject(bitmap)
            if memory:
                g.DeleteDC(memory)
            u.ReleaseDC(None, screen)
        path.write_bytes(_png(width, height, pixels))
        return True
