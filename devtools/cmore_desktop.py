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
import functools
import itertools
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from abc import ABC, abstractmethod
from collections.abc import Callable, Generator, Mapping
from concurrent.futures import ThreadPoolExecutor
from contextlib import AbstractContextManager, contextmanager, nullcontext, suppress
from ctypes import wintypes
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

EA_PGM = Path(r"C:\Program Files (x86)\AutomationDirect\C-more HMI Ver9.03\EA-PGM.exe")
# EA-PGM.exe of C-more 9.03 has the file version 9.3.0.111. The runner accepts any build of 9.3.
SUPPORTED_VERSION = (9, 3)


@dataclass(frozen=True)
class Editor:
    """A version of EA-PGM that the runner accepts."""

    name: str
    exe: Path
    version: tuple[int, int]  # The first two numbers of the file version.
    title: str  # The main frame's title with no project open.
    open_title: str  # The start of that title while a project is open.
    folder: str  # The start of the name of its working folder in %TEMP%.
    suffix: str  # The suffix of the projects that it saves.


CM5 = Editor(
    "EA-PGM 9.03",
    EA_PGM,
    SUPPORTED_VERSION,
    "C-more HMI (Ver9.03)",
    "C-more HMI (Ver9.03)",
    "CMv9",
    ".cmpv",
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
# ``Desktop.select`` selects items only in a control with this role.
ROLE_COMBOBOX = 46


class ForbiddenCommandError(RuntimeError):
    """Raised for a WM_COMMAND outside ALLOWED_COMMANDS, or to a window of another process."""


class PressRefusedError(RuntimeError):
    """Raised when ``Desktop.press`` refuses to press a control."""


class SelectRefusedError(RuntimeError):
    """Raised when ``Desktop.select`` refuses to select an item."""


class VersionError(RuntimeError):
    """Raised for an EA-PGM whose file version is not that of the session's ``Editor``."""


class LockHeldError(RuntimeError):
    """Raised when another run holds the C-more lock."""


class CmoreRunningError(RuntimeError):
    """Raised when an EA-PGM already runs and the desktop's ``refuses_other_ea_pgm`` is True."""


class IsolationError(RuntimeError):
    """Raised when EA-PGM did not make its working folder in the session's own temp folder."""


class ForeignWindowError(RuntimeError):
    """Raised when ``Desktop.set_text`` is given a window of a process that the desktop did
    not launch."""


class DesktopError(RuntimeError):
    """Raised when the hidden desktop or a process on it cannot be set up or ended."""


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


def is_class(cls: str, base: str) -> bool:
    """Return whether the window class *cls* is the common control *base* or its WinForms form.

    *base* is in lower case, for example ``"combobox"``. WinForms names its classes like
    ``WindowsForms10.COMBOBOX.app.0.2bf8098_r6_ad1``.
    """
    name = cls.casefold()
    return name == base or name.startswith(f"windowsforms10.{base}.")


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


class Desktop(ABC):
    """What the runner may do on the desktop."""

    #: Whether ``cmore_session`` refuses to start while another EA-PGM runs.
    refuses_other_ea_pgm = False
    #: The folder that EA-PGM uses as its ``%TEMP%``, or None before ``launch``.
    temp_folder: Path | None = None
    #: Whether ``cmore_session`` saw an EA-PGM that it did not launch, when the session started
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

        This is the only way the runner sends a command. Before it sends anything, it raises
        ForbiddenCommandError in two cases: the command is outside ALLOWED_COMMANDS, or *hwnd*
        belongs to a process that this desktop did not launch.
        """
        name = check_command(command_id)
        self._check_owner(hwnd, ForbiddenCommandError, f"send WM_COMMAND {command_id} to")
        self._post_command(hwnd, command_id)
        return name

    def press(self, hwnd: int, timeout: float = 5.0) -> Pressed:
        """Send BM_CLICK to *hwnd*, wait up to *timeout* seconds, and read its state back.

        ``Win32Desktop`` waits 30 seconds at most, whatever *timeout* is.

        This is the only way the runner presses a control. Before it sends anything, it raises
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
                "The runner presses only push buttons, split buttons, check boxes and radio "
                "buttons."
            )
        answered = self._send_click(hwnd, timeout)
        return Pressed(before=before, answered=answered, after=self.accessible(hwnd))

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
    def _select(self, hwnd: int, index: int, notification: int) -> bool:
        """Select item *index* in the combo box *hwnd*, send its parent the WM_COMMAND with
        the code *notification*, and return whether both answered."""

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

        Raise DesktopError if one of them still runs afterwards. Calling it again does nothing.
        """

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
    def _combo_box(self, hwnd: int) -> tuple[list[str], int] | None: ...

    @abstractmethod
    def _list_box(self, hwnd: int) -> tuple[list[str], int] | None: ...

    @abstractmethod
    def _list_view_count(self, hwnd: int) -> int | None: ...

    @abstractmethod
    def accessible(self, hwnd: int) -> Accessible | None:
        """Return what MSAA reports for *hwnd*, or None if it cannot read it."""

    @abstractmethod
    def screenshot(self, hwnd: int, path: Path) -> bool:
        """Save *hwnd* as a PNG at *path* (PrintWindow) and return whether it could."""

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


def _wait_isolated(desktop: Desktop, pid: int, temp: Path, editor: Editor = CM5) -> None:
    """Wait until EA-PGM has made its working folder in *temp*, such as ``CMv9 (<hwnd>)``.

    Raise IsolationError if EA-PGM ends first, or if the folder does not appear within
    ``_ISOLATION_TIMEOUT`` seconds.
    """
    end = time.monotonic() + _ISOLATION_TIMEOUT
    while not any(path.is_dir() for path in temp.glob(f"{editor.folder} (*)")):
        if not desktop.alive(pid):
            why = "EA-PGM ended before it made its working folder."
        elif time.monotonic() >= end:
            why = f"EA-PGM made no {editor.folder} folder in {temp} within {_ISOLATION_TIMEOUT} s."
        else:
            time.sleep(0.1)
            continue
        with suppress(OSError):
            _find_other_ea_pgms(desktop, pid)
        if desktop.other_ea_pgm:
            why += (
                " Another EA-PGM runs, and this one may have changed its working folder. "
                "Check the project that is open there."
            )
        raise IsolationError(f"{why} The runner sent it no command and ended it.")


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


def _remove_temp_folder(folder: Path) -> None:
    """Delete *folder*, which a session made for its EA-PGM.

    Windows can keep a file in use for a moment after its process has ended, so try again for
    ``_REMOVE_TIMEOUT`` seconds. Raise DesktopError if the folder is still there then.
    """
    end = time.monotonic() + _REMOVE_TIMEOUT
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


def _survivors_message(processes: Mapping[int, str]) -> str:
    """Return the error text for *processes*, the pid and program name of each process that the
    runner started and could not end."""
    listed = ", ".join(f"pid {pid} ({name})" for pid, name in sorted(processes.items()))
    return (
        f"These processes that the runner started still ran after {_SHUTDOWN_TIMEOUT} s: {listed}. "
        "The runner then closed their job, which should end them. If one of these pids still "
        "runs under the same name, end it in Task Manager by its pid. Do not end any other "
        "EA-PGM.exe or msedgewebview2.exe. The runner did not start it, and it may hold a "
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


# ---------------------------------------------------------------------------
# Win32

WM_NULL = 0x0000
WM_SETTEXT = 0x000C
WM_GETTEXT = 0x000D
WM_GETTEXTLENGTH = 0x000E
WM_COMMAND = 0x0111
BM_CLICK = 0x00F5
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
SMTO_ABORTIFHUNG = 0x0002
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
ERROR_ACCESS_DENIED = 5
STILL_ACTIVE = 259
GW_OWNER = 4
GENERIC_ALL = 0x10000000
CREATE_SUSPENDED = 0x00000004
CREATE_UNICODE_ENVIRONMENT = 0x00000400
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
JOB_OBJECT_BASIC_PROCESS_ID_LIST = 3
JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
TH32CS_SNAPPROCESS = 0x2
WAIT_OBJECT_0 = 0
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


def is_error(result: int) -> bool:
    """Return whether *result*, a message's answer, is -1 (CB_ERR, LB_ERR).

    SendMessageTimeoutW returns the answer as an unsigned number. A 32-bit control's -1 can
    arrive as 0xFFFFFFFF or as 0xFFFFFFFFFFFFFFFF, so only the low 32 bits count.
    """
    return result & 0xFFFFFFFF == 0xFFFFFFFF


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
                "The runner ended EA-PGM."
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
        self._processes: dict[int, int] = {}  # pid: process handle, until the process ends
        self._launched: set[int] = set()
        self._closed = False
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
        self._processes[process.dwProcessId] = process.hProcess
        self._launched.add(process.dwProcessId)
        # ``shutdown`` sets _closed before it ends the job. If it set _closed before this
        # check, the process must not run. If it sets it after, ending the job ends the
        # process, which is in the job by now.
        if self._closed:
            api.kernel32.TerminateProcess(process.hProcess, 1)
            api.kernel32.CloseHandle(process.hThread)
            raise DesktopError("The desktop shut down while EA-PGM started. The runner ended it.")
        api.kernel32.ResumeThread(process.hThread)
        api.kernel32.CloseHandle(process.hThread)
        return process.dwProcessId

    @_on_desktop_thread
    def _post_command(self, hwnd: int, command_id: int) -> None:
        if not self._api.user32.PostMessageW(hwnd, WM_COMMAND, command_id, 0):
            raise self._api.error()

    @_on_desktop_thread
    def _send_click(self, hwnd: int, timeout: float) -> bool:
        timeout_ms = int(min(timeout, _MAX_CLICK_TIMEOUT) * 1000)
        return self._send(hwnd, BM_CLICK, timeout_ms=timeout_ms) is not None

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

    def crashes(self, pid: int, since: datetime) -> list[Crash]:
        return [
            crash
            for crash in application_crashes(since)
            if crash.pid == pid and crash.app == "EA-PGM.exe"
        ]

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

    def shutdown(self) -> None:
        if self._closed:
            return
        self._closed = True
        k = self._api.kernel32
        end = time.monotonic() + _SHUTDOWN_TIMEOUT
        survivors: set[int] = set()
        names: dict[int, str] = {}
        stopped = False
        try:
            # Ending EA-PGM first also ends a call on the desktop thread that waits on it.
            self._end_processes()
            # Wait for the call that the desktop thread runs, such as a launch after a
            # Ctrl+C. A process that such a launch started is in the job, or ended.
            try:
                self._thread.submit(lambda: None).result(timeout=_SHUTDOWN_TIMEOUT)
                drained = True
            except TimeoutError:
                drained = False
            self._end_processes()
            for pid, handle in list(self._processes.items()):
                left_ms = max(0, int((end - time.monotonic()) * 1000))
                if k.WaitForSingleObject(handle, left_ms) == WAIT_OBJECT_0:
                    k.CloseHandle(handle)
                    del self._processes[pid]
            # The job also holds the child processes, such as WebView2's.
            while (survivors := self._job_pids()) and time.monotonic() < end:
                time.sleep(0.1)
            survivors |= set(self._processes)
            if survivors:
                with suppress(OSError):
                    names = self._process_names()
            if drained:
                try:
                    self._thread.submit(self._leave_desktop).result(timeout=_SHUTDOWN_TIMEOUT)
                    stopped = True
                except TimeoutError:
                    pass
        finally:
            if self._job is not None:
                k.CloseHandle(self._job)  # Closing the job ends any process that is left
                self._job = None
            self._thread.shutdown(wait=stopped)
            if stopped:
                # CloseDesktop fails while a thread of this process is on the desktop. The
                # desktop thread has ended by now.
                self._api.user32.CloseDesktop(self._desktop)
        if survivors:
            raise DesktopError(
                _survivors_message({pid: names.get(pid, "name unknown") for pid in survivors})
            )
        if not stopped:
            raise DesktopError(
                f"The desktop thread did not stop within {_SHUTDOWN_TIMEOUT} s. "
                f"The handle of the desktop {self._name} stays open until Python ends."
            )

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
