"""Define the desktop calls that the C-more runner makes, and their Win32 version.

The runner drives EA-PGM (C-more Programming Software 9.03) only through ``Desktop``. Tests
can then check the runner's rules against a fake. The Win32 version (``Win32Desktop``) is thin:
each method makes a few Win32 calls and decides nothing.

``Win32Desktop`` starts EA-PGM on a desktop of its own that no one sees. It never shows a
window on the user's screen. Three methods of ``Desktop`` hold the rules:

- ``Desktop.launch`` refuses an EA-PGM whose file version is not 9.03.
- ``Desktop.command`` sends a ``WM_COMMAND`` only if its id is in ``ALLOWED_COMMANDS``.
- ``Desktop.press`` refuses a control that MSAA reports unavailable or invisible.

``cmore_session`` takes the C-more lock, launches EA-PGM and, when the ``with`` block ends,
ends EA-PGM with its child processes and frees the lock. It does so also on an error.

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
import subprocess
import sys
import time
from abc import ABC, abstractmethod
from collections.abc import Callable, Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from ctypes import wintypes
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

EA_PGM = Path(r"C:\Program Files (x86)\AutomationDirect\C-more HMI Ver9.03\EA-PGM.exe")
# EA-PGM.exe of C-more 9.03 has the file version 9.3.0.111. The runner accepts any build of 9.3.
SUPPORTED_VERSION = (9, 3)

# EA-PGM's command ids. Except for the two Language Edit ids, each is in EA-PGM.exe's string
# table under the name in ALLOWED_COMMANDS.
OPEN_PROJECT = 40362
CLOSE_PROJECT = 40363
SAVE_PROJECT = 40364
SAVE_PROJECT_AS = 40365
TAG_NAME_DATABASE = 40396
MESSAGE_DATABASE = 40397
EVENT_MANAGER = 40398
LANGUAGE = 40407
# Language Edit's Import and Export are only in the File menu. UIA and MSAA do not see that
# menu, and the string table does not name these ids. They come from a live run in December
# 2026 that opened both dialogs with them.
LANGUAGE_IMPORT = 40369
LANGUAGE_EXPORT = 40376

ALLOWED_COMMANDS = {
    OPEN_PROJECT: "Open Project",
    CLOSE_PROJECT: "Close Project",
    SAVE_PROJECT: "Save Project",
    SAVE_PROJECT_AS: "Save Project As",
    TAG_NAME_DATABASE: "Tag Name Database",
    MESSAGE_DATABASE: "Message Database",
    EVENT_MANAGER: "Event Manager",
    LANGUAGE: "Language",
    LANGUAGE_IMPORT: "Language Edit Import",
    LANGUAGE_EXPORT: "Language Edit Export",
}

# Commands that talk to a panel or change a project for good. ``check_command`` names them
# when it refuses one. The names are from EA-PGM.exe's string table.
_NEVER = {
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


class ForbiddenCommandError(RuntimeError):
    """Raised for a WM_COMMAND outside ALLOWED_COMMANDS."""


class PressRefusedError(RuntimeError):
    """Raised when MSAA cannot read a control, or reports it unavailable or invisible."""


class VersionError(RuntimeError):
    """Raised for an EA-PGM whose file version is not 9.03."""


class LockHeldError(RuntimeError):
    """Raised when another run holds the C-more lock."""


class CmoreRunningError(RuntimeError):
    """Raised when an EA-PGM is already running on this machine."""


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


def check_version(exe: Path, version: tuple[int, int, int, int] | None) -> None:
    """Raise VersionError unless *version*, the file version of *exe*, is 9.3.x.x."""
    if version is None:
        raise VersionError(f"{exe} has no file version. The runner drives only EA-PGM 9.03.")
    if version[:2] != SUPPORTED_VERSION:
        shown = ".".join(str(part) for part in version)
        raise VersionError(
            f"{exe} has the file version {shown}. The runner drives only EA-PGM 9.03 (9.3.x.x)."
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

    *before* is what MSAA reported before the press. *answered* is True when the control
    handled BM_CLICK within the timeout. It is False when the click opened a modal dialog,
    which is then still open. *after* is what MSAA reported after the press, or None when the
    control no longer answers, for example because its dialog closed.
    """

    before: Accessible
    answered: bool
    after: Accessible | None


class Desktop(ABC):
    """What the runner may do on the desktop."""

    def launch(self, exe: Path) -> int:
        """Start *exe* on the hidden desktop and return its pid.

        Raise VersionError, before anything starts, if the file version of *exe* is not 9.03.
        """
        check_version(exe, self.file_version(exe))
        return self._launch(exe)

    def command(self, hwnd: int, command_id: int) -> str:
        """Post WM_COMMAND *command_id* to *hwnd* and return the command's name.

        This is the only way the runner sends a command. It raises ForbiddenCommandError for a
        command outside ALLOWED_COMMANDS, before it sends anything.
        """
        name = check_command(command_id)
        self._post_command(hwnd, command_id)
        return name

    def press(self, hwnd: int, timeout: float = 5.0) -> Pressed:
        """Send BM_CLICK to *hwnd*, wait up to *timeout* seconds, and read its state back.

        This is the only way the runner presses a control. It raises PressRefusedError, and
        sends nothing, if MSAA cannot read the control or reports it unavailable or invisible.
        WinForms controls answer BM_GETCHECK with 0 whatever their state, so the caller checks
        ``Pressed.after`` instead.
        """
        before = self.accessible(hwnd)
        if before is None:
            raise PressRefusedError(f"Refused to press {hwnd:#x}: MSAA cannot read it.")
        if before.unavailable or before.invisible:
            why = "unavailable" if before.unavailable else "invisible"
            raise PressRefusedError(
                f"Refused to press {hwnd:#x} ({before.name!r}): MSAA reports it {why}."
            )
        answered = self._send_click(hwnd, timeout)
        return Pressed(before=before, answered=answered, after=self.accessible(hwnd))

    @abstractmethod
    def _launch(self, exe: Path) -> int: ...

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
    def set_text(self, hwnd: int, text: str) -> bool:
        """Send WM_SETTEXT and return whether *hwnd* answered."""

    @abstractmethod
    def combo_box(self, hwnd: int) -> tuple[list[str], int] | None:
        """Return a combo box's items (CB_GETLBTEXT) and its selected index (CB_GETCURSEL, -1
        for none), or None if it does not answer. It only reads."""

    @abstractmethod
    def list_box(self, hwnd: int) -> tuple[list[str], int] | None:
        """Return a list box's items (LB_GETTEXT) and its selected index (LB_GETCURSEL, -1 for
        none), or None if it does not answer. It only reads."""

    @abstractmethod
    def list_view_count(self, hwnd: int) -> int | None:
        """Return a list view's LVM_GETITEMCOUNT, or None if it does not answer."""

    @abstractmethod
    def accessible(self, hwnd: int) -> Accessible | None:
        """Return what MSAA reports for *hwnd*, or None if it cannot read it."""

    @abstractmethod
    def screenshot(self, hwnd: int, path: Path) -> bool:
        """Save *hwnd* as a PNG at *path* (PrintWindow) and return whether it could."""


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


class CmoreLock:
    """The lock file that lets only one run drive EA-PGM on this machine at a time.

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
            try:
                holder = self.path.read_text(encoding="utf-8").strip()
            except OSError:
                holder = "?"
            raise LockHeldError(
                f"C-more is in use: the lock {self.path} exists and says {holder!r}. "
                "Run again once that run has ended. "
                "If no EA-PGM runs and no run is under way, delete the file."
            ) from None
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            file.write(self.line + "\n")
        self._held = True

    def release(self) -> None:
        if not self._held:
            return
        self._held = False
        try:
            if self.path.read_text(encoding="utf-8").strip() == self.line:
                self.path.unlink()
        except FileNotFoundError:
            pass

    def __enter__(self) -> CmoreLock:
        self.acquire()
        return self

    def __exit__(self, *exc: object) -> None:
        self.release()


@contextmanager
def cmore_session(
    owner: str,
    *,
    lock_path: Path | None = None,
    exe: Path = EA_PGM,
    desktop_factory: Callable[[], Desktop] | None = None,
) -> Generator[tuple[Desktop, int]]:
    """Take the C-more lock, launch *exe* on a hidden desktop, and yield the desktop and pid.

    *owner* is the text that the lock file shows to other runs. When the ``with`` block ends,
    also by an exception, the session ends every process that it launched and then frees the
    lock. It raises LockHeldError if another run holds the lock, and CmoreRunningError if an
    EA-PGM already runs on this machine. In both cases nothing starts.
    """
    factory = desktop_factory if desktop_factory is not None else Win32Desktop
    with CmoreLock(lock_path if lock_path is not None else default_lock_path(), owner):
        desktop = factory()
        try:
            running = desktop.cmore_processes()
            if running:
                raise CmoreRunningError(
                    f"EA-PGM already runs on this machine (pid {', '.join(map(str, running))}). "
                    "Only one EA-PGM may run at a time. Close it and run again."
                )
            pid = desktop.launch(exe)
            yield desktop, pid
        finally:
            desktop.shutdown()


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
LB_GETCURSEL = 0x0188
LB_GETTEXT = 0x0189
LB_GETTEXTLEN = 0x018A
LB_GETCOUNT = 0x018B
LVM_GETITEMCOUNT = 0x1004
ERR = 0xFFFFFFFF  # CB_ERR and LB_ERR (-1) as SendMessageTimeoutW returns them on 64-bit
SMTO_ABORTIFHUNG = 0x0002
GW_OWNER = 4
GENERIC_ALL = 0x10000000
CREATE_SUSPENDED = 0x00000004
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
JOB_OBJECT_BASIC_ACCOUNTING_INFORMATION = 1
JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
TH32CS_SNAPPROCESS = 0x2
WAIT_OBJECT_0 = 0
PW_RENDERFULLCONTENT = 0x2
OBJID_CLIENT = 0xFFFFFFFC  # -4 as a DWORD
COINIT_MULTITHREADED = 0x0
VT_I4 = 3
_MESSAGE_TIMEOUT_MS = 5000
_SHUTDOWN_TIMEOUT = 15.0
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


class _BasicAccountingInformation(ctypes.Structure):
    _fields_ = [
        ("TotalUserTime", ctypes.c_int64),
        ("TotalKernelTime", ctypes.c_int64),
        ("ThisPeriodTotalUserTime", ctypes.c_int64),
        ("ThisPeriodTotalKernelTime", ctypes.c_int64),
        ("TotalPageFaultCount", wintypes.DWORD),
        ("TotalProcesses", wintypes.DWORD),
        ("ActiveProcesses", wintypes.DWORD),
        ("TotalTerminatedProcesses", wintypes.DWORD),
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
    """Run *method* on the Win32Desktop's own thread, which is on the hidden desktop."""

    @functools.wraps(method)
    def call(self: Win32Desktop, *args: Any, **kwargs: Any) -> Any:
        return self._thread.submit(method, self, *args, **kwargs).result()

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


class Win32Desktop(Desktop):
    """The real desktop: a hidden desktop of its own, with EA-PGM on it.

    It creates the desktop when you create it, and runs every Win32 call on a thread of its
    own that it moves onto that desktop. The caller's thread stays on the user's desktop. Each
    process that it launches goes into a job object that ends every process in it when the job
    closes. Windows closes the job when this Python process ends, however it ends. Each message
    is posted, or sent with a timeout, so a hung EA-PGM cannot hang the runner.
    """

    def __init__(self) -> None:
        self._api = _Win32Api()
        self._name = f"pycmore-{os.getpid()}-{next(_desktop_numbers)}"
        self._desktop = self._api.user32.CreateDesktopW(
            self._name, None, None, 0, GENERIC_ALL, None
        )
        if not self._desktop:
            raise DesktopError(f"CreateDesktop failed: {self._api.error()}")
        self._thread = ThreadPoolExecutor(max_workers=1, thread_name_prefix=self._name)
        self._processes: dict[int, int] = {}  # pid: process handle
        self._job: int | None = None
        self._closed = False
        try:
            self._thread.submit(self._enter_desktop).result()
        except BaseException:
            self._thread.shutdown(wait=True)
            self._api.user32.CloseDesktop(self._desktop)
            raise

    @property
    def name(self) -> str:
        """The hidden desktop's name, in the window station WinSta0."""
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
    def _launch(self, exe: Path) -> int:
        api = self._api
        if self._job is None:
            job = api.kernel32.CreateJobObjectW(None, None)
            if not job:
                raise DesktopError(f"CreateJobObject failed: {api.error()}")
            info = _ExtendedLimitInformation()
            info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if not api.kernel32.SetInformationJobObject(
                job, JOB_OBJECT_EXTENDED_LIMIT_INFORMATION, ctypes.byref(info), ctypes.sizeof(info)
            ):
                error = api.error()
                api.kernel32.CloseHandle(job)
                raise DesktopError(f"SetInformationJobObject failed: {error}")
            self._job = job
        startup = _StartupInfo()
        startup.cb = ctypes.sizeof(startup)
        startup.lpDesktop = f"WinSta0\\{self._name}"
        process = _ProcessInformation()
        command_line = ctypes.create_unicode_buffer(f'"{exe}"')
        # The process starts suspended, so it is in the job before it can start a child.
        if not api.kernel32.CreateProcessW(
            str(exe),
            command_line,
            None,
            None,
            False,
            CREATE_SUSPENDED,
            None,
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
        api.kernel32.ResumeThread(process.hThread)
        api.kernel32.CloseHandle(process.hThread)
        return process.dwProcessId

    @_on_desktop_thread
    def _post_command(self, hwnd: int, command_id: int) -> None:
        if not self._api.user32.PostMessageW(hwnd, WM_COMMAND, command_id, 0):
            raise self._api.error()

    @_on_desktop_thread
    def _send_click(self, hwnd: int, timeout: float) -> bool:
        return self._send(hwnd, BM_CLICK, timeout_ms=int(timeout * 1000)) is not None

    def file_version(self, exe: Path) -> tuple[int, int, int, int] | None:
        api = self._api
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

    def cmore_processes(self) -> list[int]:
        k = self._api.kernel32
        snapshot = k.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        if snapshot in (None, wintypes.HANDLE(-1).value):
            raise self._api.error()
        found: list[int] = []
        try:
            entry = _ProcessEntry()
            entry.dwSize = ctypes.sizeof(_ProcessEntry)
            more = k.Process32FirstW(snapshot, ctypes.byref(entry))
            while more:
                if entry.szExeFile.casefold() == "ea-pgm.exe":
                    found.append(entry.th32ProcessID)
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

    def _job_processes(self) -> int:
        if self._job is None:
            return 0
        info = _BasicAccountingInformation()
        if not self._api.kernel32.QueryInformationJobObject(
            self._job,
            JOB_OBJECT_BASIC_ACCOUNTING_INFORMATION,
            ctypes.byref(info),
            ctypes.sizeof(info),
            None,
        ):
            raise self._api.error()
        return info.ActiveProcesses

    def shutdown(self) -> None:
        if self._closed:
            return
        self._closed = True
        k = self._api.kernel32
        survivors = 0
        try:
            if self._job is not None:
                k.TerminateJobObject(self._job, 1)
            end = time.monotonic() + _SHUTDOWN_TIMEOUT
            for pid, handle in list(self._processes.items()):
                left_ms = max(0, int((end - time.monotonic()) * 1000))
                if k.WaitForSingleObject(handle, left_ms) == WAIT_OBJECT_0:
                    k.CloseHandle(handle)
                    del self._processes[pid]
            # The job also holds the child processes, such as WebView2's.
            while (survivors := self._job_processes()) and time.monotonic() < end:
                time.sleep(0.1)
            survivors = max(survivors, len(self._processes))
            if self._job is not None:
                k.CloseHandle(self._job)
                self._job = None
        finally:
            try:
                self._thread.submit(self._leave_desktop).result()
            finally:
                self._thread.shutdown(wait=True)
                # CloseDesktop fails while a thread of this process is on the desktop. The
                # desktop thread has ended by now.
                self._api.user32.CloseDesktop(self._desktop)
        if survivors:
            raise DesktopError(
                f"{survivors} process(es) that the runner started still run after "
                f"{_SHUTDOWN_TIMEOUT} s. End them in Task Manager (EA-PGM.exe, msedgewebview2.exe)."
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
    def set_text(self, hwnd: int, text: str) -> bool:
        buffer = ctypes.create_unicode_buffer(text)
        return self._send(hwnd, WM_SETTEXT, 0, ctypes.addressof(buffer)) is not None

    def _items(
        self, hwnd: int, count: int, length: int, get: int, current: int
    ) -> tuple[list[str], int] | None:
        total = self._send(hwnd, count)
        if total is None or total == ERR:
            return None
        items: list[str] = []
        for index in range(total):
            size = self._send(hwnd, length, index)
            if size is None or size == ERR:
                return None
            buffer = ctypes.create_unicode_buffer(size + 1)
            if self._send(hwnd, get, index, ctypes.addressof(buffer)) is None:
                return None
            items.append(buffer.value)
        selected = self._send(hwnd, current)
        if selected is None:
            return None
        return items, -1 if selected == ERR else selected

    @_on_desktop_thread
    def combo_box(self, hwnd: int) -> tuple[list[str], int] | None:
        return self._items(hwnd, CB_GETCOUNT, CB_GETLBTEXTLEN, CB_GETLBTEXT, CB_GETCURSEL)

    @_on_desktop_thread
    def list_box(self, hwnd: int) -> tuple[list[str], int] | None:
        return self._items(hwnd, LB_GETCOUNT, LB_GETTEXTLEN, LB_GETTEXT, LB_GETCURSEL)

    @_on_desktop_thread
    def list_view_count(self, hwnd: int) -> int | None:
        return self._send(hwnd, LVM_GETITEMCOUNT)

    @_on_desktop_thread
    def accessible(self, hwnd: int) -> Accessible | None:
        # AccessibleObjectFromWindow has no timeout. Ask first whether the window answers.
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
        try:
            out = _Variant()
            get_state = api.method(obj, _GET_ACC_STATE, _Variant, ctypes.POINTER(_Variant))
            if get_state(obj, self_child, ctypes.byref(out)) != 0 or out.vt != VT_I4:
                return None
            state = out.value & 0xFFFFFFFF
            role_out = _Variant()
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
            api.method(obj, _RELEASE)(obj)

    @_on_desktop_thread
    def screenshot(self, hwnd: int, path: Path) -> bool:
        # PrintWindow sends the window a message and has no timeout.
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
