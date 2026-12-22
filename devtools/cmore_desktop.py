"""Define the desktop calls that the C-more runner makes, and their Win32 version.

The runner drives EA-PGM only through ``Desktop``. EA-PGM is the program of C-more Programming
Software. ``EDITORS`` lists the two versions that the runner accepts: C-more 9.03 for CM5
projects, and C-more 6.80 for EA9 projects. Tests can then check the runner's rules against a
fake. The Win32 version (``Win32Desktop``) is thin: each method makes a few Win32 calls and
decides nothing.

``Win32Desktop`` starts EA-PGM on a desktop of its own that no one sees. It never shows a
window on the user's screen. ``Desktop`` checks these rules before ``Win32Desktop`` sends
anything:

- ``Desktop.launch`` refuses an EA-PGM whose file version is not that of its ``Editor``.
- ``Desktop.command`` sends a ``WM_COMMAND`` only if its id is in ``ALLOWED_COMMANDS``.
- ``Desktop.press`` presses only a push button, split button, check box or radio button that
  MSAA reports as available and visible.
- ``Desktop.select`` selects an item only in a combo box that MSAA reports as available and
  visible, and only an item that the box lists once. The WM_COMMAND that it sends to the
  box's parent holds a code from ``ALLOWED_NOTIFICATIONS``.
- ``Desktop.command``, ``Desktop.press``, ``Desktop.select`` and ``Desktop.set_text`` refuse a
  window of a process that the desktop did not launch.
- ``Desktop.combo_box``, ``Desktop.list_box`` and ``Desktop.list_view_count`` send their
  messages only to a window of the matching class.

``cmore_session`` takes the C-more lock, launches EA-PGM and, when the ``with`` block ends,
ends EA-PGM with its child processes and frees the lock. It does so also on an error.

A session may run while the user has C-more open. Sam ruled so on 2026-12-18. The session's
EA-PGM gets a temp folder of its own, so that its working folder is not next to the one that
holds the user's open project. That folder is ``CMv9 (<hwnd>)`` for 9.03 and ``EA9 (<hwnd>)``
for 6.80. ``cmore_session`` checks that the working folder appeared there before it yields. The
runner ends only processes that it launched, and sends messages only to their windows.

This module sends no control-specific message to a control unless the caller asks for it. A
live run in December 2026 crashed EA-PGM twice while a script sent combo box and list box
messages to every control of a dialog. ``Desktop.controls`` reads each control's text by
``WM_GETTEXT`` only.
"""

from __future__ import annotations

import ctypes
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from abc import abstractmethod
from collections.abc import Callable, Generator
from contextlib import AbstractContextManager, contextmanager, nullcontext, suppress
from ctypes import wintypes
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from pycmore.live import _hidden

# The scripts that import this module find these names in it. The timeouts and _delete_tree are
# not in the list. A test that replaces one of them must replace it in _hidden, where it is read.
from pycmore.live._hidden import (  # noqa: F401
    _TEMP_PREFIX,
    BM_CLICK,
    CM5,
    COINIT_MULTITHREADED,
    CREATE_SUSPENDED,
    CREATE_UNICODE_ENVIRONMENT,
    EA_PGM,
    GENERIC_ALL,
    GW_OWNER,
    JOB_OBJECT_BASIC_PROCESS_ID_LIST,
    JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    OBJID_CLIENT,
    PRESSABLE_ROLES,
    PW_RENDERFULLCONTENT,
    ROLE_CHECKBUTTON,
    ROLE_PUSHBUTTON,
    ROLE_RADIOBUTTON,
    ROLE_SPLITBUTTON,
    SMTO_ABORTIFHUNG,
    STATE_CHECKED,
    STATE_INVISIBLE,
    STATE_SELECTED,
    STATE_UNAVAILABLE,
    SUPPORTED_VERSION,
    TH32CS_SNAPPROCESS,
    VT_I4,
    WAIT_OBJECT_0,
    WM_COMMAND,
    WM_GETTEXT,
    WM_GETTEXTLENGTH,
    WM_NULL,
    WM_SETTEXT,
    Accessible,
    CmoreRunningError,
    Control,
    DesktopError,
    Editor,
    ForbiddenCommandError,
    ForeignWindowError,
    IsolationError,
    Pressed,
    PressRefusedError,
    VersionError,
    Window,
    _find_other_ea_pgms,
    _on_desktop_thread,
    _remove_temp_folder,
    _wait_isolated,
    check_version,
    environment_block,
    read_file_version,
)

EA9 = Editor(
    "EA-PGM 6.80",
    Path(r"C:\Program Files (x86)\AutomationDirect\C-more_EA9_V6\EA-PGM.exe"),
    (6, 80),
    "C-more",
    "C-more Programming Software (Ver6.80)",
    "EA9",
    ".eap9",
)
EDITORS = {"cm5": CM5, "ea9": EA9}

# EA-PGM's command ids. Except for Import Project Data and the two Language Edit ids, each is
# in EA-PGM.exe's string table, with the same id in 9.03 and in 6.80. No run has sent those
# three ids to 6.80.
OPEN_PROJECT = 40362
CLOSE_PROJECT = 40363
# From the File menu in the resources of EA-PGM.exe 9.03. A run in December 2026 opened the
# dialog with it.
IMPORT_PROJECT_DATA = 40297
SAVE_PROJECT = 40364
SAVE_PROJECT_AS = 40365
TAG_NAME_DATABASE = 40396
MESSAGE_DATABASE = 40397
EVENT_MANAGER = 40398
LANGUAGE = 40407
DUPLICATE_SCREEN = 40340
# Language Edit's Import and Export are only in the File menu. UIA and MSAA do not see that
# menu, and the string table does not name these ids. They come from a live run in December
# 2026 that opened both dialogs with them.
LANGUAGE_IMPORT = 40369
LANGUAGE_EXPORT = 40376

ALLOWED_COMMANDS = {
    OPEN_PROJECT: "Open Project",
    CLOSE_PROJECT: "Close Project",
    IMPORT_PROJECT_DATA: "Import Project Data",
    # Not Save Project: it also copies the project as it was before the save to
    # Documents\AutomationDirect\C-moreCM5\Backup\<name>.cmbk, outside --out. Save Project As
    # left no .cmbk after the pipeline runs.
    SAVE_PROJECT_AS: "Save Project As",
    TAG_NAME_DATABASE: "Tag Name Database",
    MESSAGE_DATABASE: "Message Database",
    EVENT_MANAGER: "Event Manager",
    LANGUAGE: "Language",
    DUPLICATE_SCREEN: "Duplicate Screen",
    LANGUAGE_IMPORT: "Language Edit Import",
    LANGUAGE_EXPORT: "Language Edit Export",
}

# The notification codes that ``Desktop.select`` may send to a combo box's parent in a
# WM_COMMAND. ``ALLOWED_COMMANDS`` lists the menu commands, and this table lists the
# notifications. CBN_SELCHANGE is the code that a combo box sends when a user picks an item.
CBN_SELCHANGE = 1
ALLOWED_NOTIFICATIONS = {CBN_SELCHANGE: "CBN_SELCHANGE"}

# Commands that talk to a panel, change a project for good or write outside --out.
# ``check_command`` names them when it refuses one. The names are from EA-PGM.exe's string
# table.
_NEVER = {
    SAVE_PROJECT: "Save Project",
    40244: "Update Firmware",
    40292: "Save as Protected",
    40302: "Project Transfer",
    40445: "Read From Panel",
    40520: "Change Panel IP/Name",
}

# ``Desktop.select`` selects items only in a control with this role.
ROLE_COMBOBOX = 46


class SelectRefusedError(RuntimeError):
    """Raised when ``Desktop.select`` refuses to select an item."""


class LockHeldError(RuntimeError):
    """Raised when another run holds the C-more lock."""


def check_command(command_id: int) -> str:
    """Return the name of *command_id* if the runner may send it.

    Raise ForbiddenCommandError if not.
    """
    name = ALLOWED_COMMANDS.get(command_id)
    if name is None:
        what = _NEVER.get(command_id, "a command with no name in the runner")
        raise ForbiddenCommandError(
            f"The runner refused to send WM_COMMAND {command_id} ({what}). "
            "It sends only the commands in ALLOWED_COMMANDS."
        )
    return name


def is_class(cls: str, base: str) -> bool:
    """Return whether the window class *cls* is the common control *base* or its WinForms form.

    *base* is in lower case, for example ``"combobox"``. WinForms names its classes like
    ``WindowsForms10.COMBOBOX.app.0.2bf8098_r6_ad1``.
    """
    name = cls.casefold()
    return name == base or name.startswith(f"windowsforms10.{base}.")


@dataclass(frozen=True)
class Selected:
    """The result of ``Desktop.select``.

    *items* and *before* are the combo box's items and its selected index before the
    selection. *answered* is True if the box and its parent answered within the timeout.
    *after* is the selected index and the box's text that the desktop read back, or None if
    it could not read them.
    """

    items: tuple[str, ...]
    before: int
    answered: bool
    after: tuple[int, str | None] | None


@dataclass(frozen=True)
class Crash:
    """A crash of a process, as Windows' Application log records it (Application Error 1000).

    *time* is the event's time in UTC, such as ``2026-12-17T22:22:05Z``. *module* is the file
    name of the module that faulted, *offset* the offset of the fault in it, and
    *exception_code* the exception, such as ``c0000005`` for an access violation. The record
    holds no path, no user and no machine name.
    """

    time: str
    pid: int
    app: str
    app_version: str
    module: str
    module_version: str
    exception_code: str
    offset: str


_EVENT_NS = "{http://schemas.microsoft.com/win/2004/08/events/event}"


def parse_crashes(text: str) -> list[Crash]:
    """Return the crashes in *text*, the XML of Application Error events that ``wevtutil qe
    /f:xml`` printed.

    wevtutil prints one ``<Event>`` element after another with no root element. An event
    whose ``ProcessId`` is not a number is left out.
    """
    root = ElementTree.fromstring(f"<Events>{text}</Events>")
    crashes = []
    for event in root.iter(f"{_EVENT_NS}Event"):
        created = event.find(f"{_EVENT_NS}System/{_EVENT_NS}TimeCreated")
        stamp = created.get("SystemTime", "") if created is not None else ""
        data = {
            item.get("Name"): item.text or ""
            for item in event.iter(f"{_EVENT_NS}Data")
            if item.get("Name")
        }
        try:
            pid = int(data.get("ProcessId", ""), 0)
        except ValueError:
            continue
        crashes.append(
            Crash(
                time=stamp.split(".")[0].rstrip("Z") + "Z" if stamp else "",
                pid=pid,
                app=data.get("AppName", ""),
                app_version=data.get("AppVersion", ""),
                module=data.get("ModuleName", ""),
                module_version=data.get("ModuleVersion", ""),
                exception_code=data.get("ExceptionCode", ""),
                offset=data.get("FaultingOffset", ""),
            )
        )
    return crashes


def application_crashes(since: datetime) -> list[Crash]:
    """Return every crash that Windows' Application log recorded at or after *since*.

    *since* must be aware of its time zone. The function runs ``wevtutil``, which reads the
    log without administrator rights. It raises DesktopError if wevtutil fails.
    """
    stamp = since.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    query = (
        "*[System[Provider[@Name='Application Error'] and (EventID=1000) and "
        f"TimeCreated[@SystemTime>='{stamp}']]]"
    )
    try:
        done = subprocess.run(
            ["wevtutil", "qe", "Application", f"/q:{query}", "/f:xml"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise DesktopError(f"wevtutil could not read the Application log: {exc}") from exc
    return parse_crashes(done.stdout)


class Desktop(_hidden.Desktop):
    """What the runner may do on the desktop."""

    def command(self, hwnd: int, command_id: int) -> str:
        """Post WM_COMMAND *command_id* to *hwnd* and return the command's name.

        This is the only way the runner sends a command. Before it sends anything, it raises
        ForbiddenCommandError in two cases: the command is outside ALLOWED_COMMANDS, or *hwnd*
        belongs to a process that this desktop did not launch.
        """
        name = check_command(command_id)
        self._check_owner(hwnd, ForbiddenCommandError, f"send WM_COMMAND {command_id} to")
        self._post_command(hwnd, command_id)
        return name

    def select(self, hwnd: int, text: str, notification: int = CBN_SELCHANGE) -> Selected:
        """Select the item *text* in the combo box *hwnd* and read the box back.

        This is the only way the runner changes a combo box. ``Win32Desktop`` sends
        CB_SETCURSEL to the box. Then it sends its parent the WM_COMMAND that the box sends
        when a user picks an item: the code *notification* with the box's id and handle.
        That WM_COMMAND goes only to the box's parent. If *text* is already selected, it
        sends nothing.

        Before it sends anything, it raises SelectRefusedError in these cases:

        - *notification* is not in ``ALLOWED_NOTIFICATIONS``.
        - *hwnd* belongs to a process that this desktop did not launch.
        - *hwnd*'s class is not a combo box, or its MSAA role is not a combo box.
        - MSAA cannot read the box, or reports it unavailable or invisible.
        - The box cannot be read, or it does not list *text* exactly once.

        The caller checks ``Selected.after``.
        """
        if notification not in ALLOWED_NOTIFICATIONS:
            raise SelectRefusedError(
                f"Refused to select {text!r} in {hwnd:#x}: the notification code "
                f"{notification} is not in ALLOWED_NOTIFICATIONS."
            )
        self._check_owner(hwnd, SelectRefusedError, "select an item in")
        if not is_class(self.class_name(hwnd), "combobox"):
            raise SelectRefusedError(
                f"Refused to select {text!r} in {hwnd:#x}: its class is "
                f"{self.class_name(hwnd)!r}, not a combo box."
            )
        state = self.accessible(hwnd)
        if state is None:
            raise SelectRefusedError(
                f"Refused to select {text!r} in {hwnd:#x}: MSAA cannot read it."
            )
        if state.unavailable or state.invisible:
            why = "unavailable" if state.unavailable else "invisible"
            raise SelectRefusedError(
                f"Refused to select {text!r} in {hwnd:#x}: MSAA reports it {why}."
            )
        if state.role != ROLE_COMBOBOX:
            raise SelectRefusedError(
                f"Refused to select {text!r} in {hwnd:#x}: its MSAA role is {state.role}, "
                "not a combo box."
            )
        box = self._combo_box(hwnd)
        if box is None:
            raise SelectRefusedError(
                f"Refused to select {text!r} in {hwnd:#x}: the box did not answer."
            )
        items, before = box
        if items.count(text) != 1:
            raise SelectRefusedError(
                f"Refused to select {text!r} in {hwnd:#x}: the box lists it "
                f"{items.count(text)} times. Its items are {items}."
            )
        index = items.index(text)
        answered = True
        if before != index:
            answered = self._select(hwnd, index, notification)
        box = self._combo_box(hwnd)
        after = None if box is None else (box[1], self.read_text(hwnd))
        return Selected(items=tuple(items), before=before, answered=answered, after=after)

    def combo_box(self, hwnd: int) -> tuple[list[str], int] | None:
        """Return a combo box's items (CB_GETLBTEXT) and its selected index (CB_GETCURSEL, -1
        for none). It only reads.

        Return None if *hwnd* does not answer. Also return None, and send nothing, if *hwnd* is
        not a combo box.
        """
        if not is_class(self.class_name(hwnd), "combobox"):
            return None
        return self._combo_box(hwnd)

    def list_box(self, hwnd: int) -> tuple[list[str], int] | None:
        """Return a list box's items (LB_GETTEXT) and its selected index (LB_GETCURSEL, -1 for
        none). It only reads.

        Return None if *hwnd* does not answer. Also return None, and send nothing, if *hwnd* is
        not a list box.
        """
        if not is_class(self.class_name(hwnd), "listbox"):
            return None
        return self._list_box(hwnd)

    def list_view_count(self, hwnd: int) -> int | None:
        """Return a list view's LVM_GETITEMCOUNT.

        Return None if *hwnd* does not answer. Also return None, and send nothing, if *hwnd* is
        not a list view.
        """
        if not is_class(self.class_name(hwnd), "syslistview32"):
            return None
        return self._list_view_count(hwnd)

    @abstractmethod
    def _select(self, hwnd: int, index: int, notification: int) -> bool:
        """Select item *index* in the combo box *hwnd*, send its parent the WM_COMMAND with
        the code *notification*, and return whether both answered."""

    @abstractmethod
    def _combo_box(self, hwnd: int) -> tuple[list[str], int] | None: ...

    @abstractmethod
    def _list_box(self, hwnd: int) -> tuple[list[str], int] | None: ...

    @abstractmethod
    def _list_view_count(self, hwnd: int) -> int | None: ...

    @abstractmethod
    def crashes(self, pid: int, since: datetime) -> list[Crash]:
        """Return the crashes of the process *pid* that Windows' Application log recorded at
        or after *since*."""


# ---------------------------------------------------------------------------
# The C-more lock


def default_lock_path(repo: Path | None = None) -> Path:
    """Return the path of the C-more lock: ``pycmore-wt/.bob/cmore.lock`` next to the main
    checkout of the git repository at *repo*.

    *repo* is this file's repository if you leave it out. The path is the same for the main
    checkout and for each of its worktrees.
    """
    folder = repo if repo is not None else Path(__file__).resolve().parent
    common = subprocess.run(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        cwd=folder,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    main_checkout = Path(common).parent
    return main_checkout.parent / "pycmore-wt" / ".bob" / "cmore.lock"


_DELETE_LOCK = "If no run is under way, delete the file."


def _pid_runs(pid: int) -> bool:
    """Return whether a process with the id *pid* runs on this machine."""
    if sys.platform == "win32":
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            # Access denied means that the process exists and belongs to someone else.
            return ctypes.get_last_error() == ERROR_ACCESS_DENIED
        try:
            code = wintypes.DWORD()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return True
            return code.value == STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)  # Signal 0 only checks whether the process exists
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class CmoreLock:
    """The lock file that lets only one run drive EA-PGM on this machine at a time.

    It does not stop the user from running C-more.

    ``acquire`` creates the file with a line that names *owner*. It raises LockHeldError if
    the file already exists. ``release`` deletes the file, but only if it still holds that
    line.
    """

    def __init__(self, path: Path, owner: str) -> None:
        self.path = path
        self.line = f"{owner} (pid {os.getpid()}, {datetime.now().isoformat(timespec='seconds')})"
        self._held = False

    def acquire(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            raise LockHeldError(self._held_message()) from None
        # If the line cannot be written, delete the file, so that no lock is left that no
        # run owns.
        try:
            file = os.fdopen(fd, "w", encoding="utf-8")
        except BaseException:
            os.close(fd)
            self.path.unlink(missing_ok=True)
            raise
        try:
            with file:
                file.write(self.line + "\n")
        except BaseException:
            self.path.unlink(missing_ok=True)
            raise
        self._held = True

    def _held_message(self) -> str:
        try:
            holder = self.path.read_text(encoding="utf-8").strip()
        except OSError:
            holder = "?"
        message = f"C-more is in use: the lock {self.path} exists and says {holder!r}."
        found = re.search(r"\(pid (\d+),", holder)
        if found is None:
            return f"{message} Run again once that run has ended. {_DELETE_LOCK}"
        pid = int(found.group(1))
        if _pid_runs(pid):
            return f"{message} A process with pid {pid} runs. Run again once that run has ended."
        return f"{message} No process with pid {pid} runs. {_DELETE_LOCK}"

    def release(self) -> None:
        if not self._held:
            return
        self._held = False
        try:
            if self.path.read_text(encoding="utf-8").strip() == self.line:
                self.path.unlink()
        except FileNotFoundError:
            pass

    @property
    def held(self) -> bool:
        """Whether this object has acquired the lock and not released it."""
        return self._held

    def __enter__(self) -> CmoreLock:
        self.acquire()
        return self

    def __exit__(self, kind: object, error: BaseException | None, trace: object) -> None:
        try:
            self.release()
        except OSError as exc:
            # An exception that already ends the with block matters more than the lock file.
            if error is None:
                raise
            error.add_note(f"The C-more lock {self.path} was not freed: {exc}")


@contextmanager
def cmore_session(
    owner: str,
    *,
    lock_path: Path | None = None,
    exe: Path | None = None,
    editor: Editor = CM5,
    desktop_factory: Callable[[], Desktop] | None = None,
    held: CmoreLock | None = None,
) -> Generator[tuple[Desktop, int]]:
    """Take the C-more lock, launch *editor* on a hidden desktop, and yield the desktop and pid.

    *exe* is the program to launch, if it is not at ``editor.exe``.

    *owner* is the text that the lock file shows to other runs. When the ``with`` block ends,
    also by an exception, the session ends every process that it launched and then frees the
    lock. It raises LockHeldError if another run holds the lock, and nothing starts.

    The session may run while another EA-PGM runs, such as the user's. ``other_ea_pgm`` of the
    desktop says whether one did. If the desktop's ``refuses_other_ea_pgm`` is True, the session
    raises CmoreRunningError instead, and nothing starts.

    EA-PGM gets a new folder as its ``%TEMP%``, and ``temp_folder`` of the desktop is its path.
    Before the session yields, it waits for EA-PGM's working folder, such as ``CMv9 (<hwnd>)``,
    to appear there. If it does not appear, the session ends EA-PGM and raises IsolationError.
    This check comes after EA-PGM has started, so it cannot undo what EA-PGM did to the user's
    ``%TEMP%``.
    The session deletes the folder once EA-PGM has ended. If EA-PGM could not be ended, or if
    Python itself is ended, the folder stays.

    If the session cannot end EA-PGM or delete the folder, it raises DesktopError. If another
    exception already ends the session, it adds the failure to that exception as a note instead.

    Pass *held* to run more than one session under one lock. *held* is a ``CmoreLock`` that
    the caller has acquired. The session then neither takes the lock nor frees it, and
    *owner* and *lock_path* are not used.
    """
    factory = desktop_factory if desktop_factory is not None else Win32Desktop
    if held is not None:
        if not held.held:
            raise ValueError("cmore_session: the lock passed as held is not acquired.")
        lock: AbstractContextManager[object] = nullcontext()
    else:
        lock = CmoreLock(lock_path if lock_path is not None else default_lock_path(), owner)
    with lock:
        desktop = factory()
        temp: Path | None = None
        pid: int | None = None
        error: BaseException | None = None
        try:
            running = _find_other_ea_pgms(desktop)
            if running and desktop.refuses_other_ea_pgm:
                raise CmoreRunningError(
                    f"EA-PGM already runs on this machine (pid {', '.join(map(str, running))}). "
                    "This run needs to be the only one. Close C-more and run again."
                )
            # resolve() also turns a short 8.3 path into the long one.
            temp = Path(tempfile.mkdtemp(prefix=_TEMP_PREFIX)).resolve()
            pid = desktop.launch(exe or editor.exe, temp, editor)
            _wait_isolated(desktop, pid, temp, editor)
            yield desktop, pid
        except BaseException as exc:
            error = exc
            raise
        finally:
            # The user may have opened C-more during the session.
            with suppress(Exception):
                _find_other_ea_pgms(desktop, pid)
            try:
                desktop.shutdown()
                # Not reached if shutdown raised, because EA-PGM may still use the folder then.
                if temp is not None:
                    _remove_temp_folder(temp)
            except Exception as exc:
                if error is None:
                    raise
                error.add_note(f"The session's cleanup failed too. {type(exc).__name__}: {exc}")


def wait_window(
    desktop: Desktop,
    pid: int,
    match: Callable[[Window], bool],
    timeout: float = 30.0,
    poll: float = 0.25,
) -> Window:
    """Return the first visible top-level window of *pid* for which *match* returns True.

    Raise TimeoutError, with the titles of the windows that *pid* shows, if none matches
    within *timeout* seconds.
    """
    end = time.monotonic() + timeout
    while True:
        windows = desktop.windows(pid)
        for window in windows:
            if match(window):
                return window
        if time.monotonic() >= end:
            shown = [(w.cls, w.title) for w in windows]
            raise TimeoutError(f"No matching window after {timeout} s. Windows of {pid}: {shown}")
        time.sleep(poll)


def dump(desktop: Desktop, pid: int, folder: Path, label: str) -> Path:
    """Write every visible window of *pid* and its controls to ``<label>.json`` in *folder*.

    Save a PNG of each window next to it. Return the path of the JSON file.
    """
    folder.mkdir(parents=True, exist_ok=True)
    found: list[dict[str, Any]] = []
    for window in desktop.windows(pid):
        shot = folder / f"{label}_{window.hwnd:x}.png"
        record = asdict(window)
        record["png"] = shot.name if desktop.screenshot(window.hwnd, shot) else None
        record["controls"] = [asdict(control) for control in desktop.controls(window.hwnd)]
        found.append(record)
    path = folder / f"{label}.json"
    path.write_text(json.dumps({"pid": pid, "windows": found}, indent=1), encoding="utf-8")
    return path


CB_GETCOUNT = 0x0146
CB_GETCURSEL = 0x0147
CB_GETLBTEXT = 0x0148
CB_GETLBTEXTLEN = 0x0149
CB_SETCURSEL = 0x014E
LB_GETCURSEL = 0x0188
LB_GETTEXT = 0x0189
LB_GETTEXTLEN = 0x018A
LB_GETCOUNT = 0x018B
LVM_GETITEMCOUNT = 0x1004
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
ERROR_ACCESS_DENIED = 5
STILL_ACTIVE = 259


def is_error(result: int) -> bool:
    """Return whether *result*, a message's answer, is -1 (CB_ERR, LB_ERR).

    SendMessageTimeoutW returns the answer as an unsigned number. A 32-bit control's -1 can
    arrive as 0xFFFFFFFF or as 0xFFFFFFFFFFFFFFFF, so only the low 32 bits count.
    """
    return result & 0xFFFFFFFF == 0xFFFFFFFF


class Win32Desktop(_hidden.Win32Desktop, Desktop):
    """The real desktop, with the runner's commands, combo boxes, lists and crash records."""

    @_on_desktop_thread
    def _select(self, hwnd: int, index: int, notification: int) -> bool:
        u = self._api.user32
        selected = self._send(hwnd, CB_SETCURSEL, index)
        if selected is None or is_error(selected):
            return False
        parent = u.GetParent(hwnd)
        if not parent:
            return False
        # WinForms runs a ComboBox's SelectedIndexChanged when its parent reflects this
        # notification back to the box. CB_SETCURSEL alone sends no notification.
        wparam = (notification << 16) | (u.GetDlgCtrlID(hwnd) & 0xFFFF)
        return self._send(parent, WM_COMMAND, wparam, hwnd) is not None

    def crashes(self, pid: int, since: datetime) -> list[Crash]:
        return [
            crash
            for crash in application_crashes(since)
            if crash.pid == pid and crash.app == "EA-PGM.exe"
        ]

    def _items(
        self, hwnd: int, count: int, length: int, get: int, current: int
    ) -> tuple[list[str], int] | None:
        total = self._send(hwnd, count)
        if total is None or is_error(total):
            return None
        items: list[str] = []
        for index in range(total):
            size = self._send(hwnd, length, index)
            if size is None or is_error(size):
                return None
            buffer = ctypes.create_unicode_buffer(size + 1)
            if self._send(hwnd, get, index, ctypes.addressof(buffer)) is None:
                return None
            items.append(buffer.value)
        selected = self._send(hwnd, current)
        if selected is None:
            return None
        return items, -1 if is_error(selected) else selected

    @_on_desktop_thread
    def _combo_box(self, hwnd: int) -> tuple[list[str], int] | None:
        return self._items(hwnd, CB_GETCOUNT, CB_GETLBTEXTLEN, CB_GETLBTEXT, CB_GETCURSEL)

    @_on_desktop_thread
    def _list_box(self, hwnd: int) -> tuple[list[str], int] | None:
        return self._items(hwnd, LB_GETCOUNT, LB_GETTEXTLEN, LB_GETTEXT, LB_GETCURSEL)

    @_on_desktop_thread
    def _list_view_count(self, hwnd: int) -> int | None:
        return self._send(hwnd, LVM_GETITEMCOUNT)
