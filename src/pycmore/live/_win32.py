"""The Win32 calls that the live commands make, behind a small interface that tests can fake.

`System` lists what the live commands may ask of Windows. `Win32System` makes the calls
with `ctypes` and decides nothing. It works on the desktop of the calling thread, which is
the user's desktop for a command that the user runs.
"""

from __future__ import annotations

import ctypes
import os
import sys
import tempfile
import threading
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeVar

from ._editors import PROGRAMS

# MSAA state bits and roles (oleacc.h).
STATE_UNAVAILABLE = 0x1
STATE_CHECKED = 0x10
STATE_MIXED = 0x20
STATE_INVISIBLE = 0x8000
ROLE_LISTITEM = 34
ROLE_PUSHBUTTON = 43

T = TypeVar("T")


class NoAnswer(Exception):
    """Raised by a read if the window *hwnd* exists and did not answer in time."""

    def __init__(self, hwnd: int) -> None:
        super().__init__(f"The window {hwnd:#x} did not answer.")
        self.hwnd = hwnd


class WindowGone(Exception):
    """Raised by a read if the window *hwnd* does not exist."""

    def __init__(self, hwnd: int) -> None:
        super().__init__(f"The window {hwnd:#x} is gone.")
        self.hwnd = hwnd


@dataclass(frozen=True)
class Window:
    """A visible top-level window. *title* is None if the window exists and did not answer
    WM_GETTEXT."""

    hwnd: int
    cls: str
    title: str | None
    owner: int
    enabled: bool


@dataclass(frozen=True)
class Control:
    """A child window of a top-level window, at any depth. `System.text` reads its text."""

    hwnd: int
    parent: int
    cls: str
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
    def check(self) -> int:
        """The bits that say whether a check box is checked. They are 0 for other controls."""
        return self.state & (STATE_CHECKED | STATE_MIXED)


@dataclass(frozen=True)
class ListItem:
    """What MSAA reports for one item of a list view. *rect* is in screen coordinates, as
    (left, top, right, bottom)."""

    name: str | None
    role: int | None
    rect: tuple[int, int, int, int]


@dataclass(frozen=True)
class Capture:
    """The pixels of a window: top-down rows of 32-bit BGRA."""

    width: int
    height: int
    bgra: bytes


class System(ABC):
    """What the live commands may ask of Windows.

    `controls`, `client_area` and each method that says so raise WindowGone if the window does not
    exist. `text`, `accessible`, `capture`, `list_items`, `list_item` and `list_item_at` ask the
    window, and raise NoAnswer if it does not answer in time. So if one of these returns None, the
    window has no such thing, or Windows cannot read it. In a `Window`, a *title* of None means that
    the window did not answer.
    """

    @abstractmethod
    def ea_pgm_processes(self) -> list[int]:
        """Return the pid of each running program of `PROGRAMS`: EA-PGM.exe and EA1-PGM.exe."""

    @abstractmethod
    def programs(self) -> dict[int, str]:
        """Return the file name, in lower case, of each running program of `PROGRAMS` by its pid.

        It has those of every Windows user, also if Windows does not tell pycmore their `exe_path`.
        """

    @abstractmethod
    def in_this_session(self, pid: int) -> bool:
        """Return whether *pid* runs in the Windows session of pycmore. pycmore sees no window of another session.

        If Windows denies the answer, the process is of another user, and the result is False.

        Raises:
            OSError: Windows does not say. The process can have ended.
        """

    @abstractmethod
    def exe_path(self, pid: int) -> Path | None:
        """Return the path of the program that *pid* runs, or None if Windows does not say."""

    @abstractmethod
    def file_version(self, path: Path) -> tuple[int, int, int, int] | None:
        """Return the file version of *path*, or None if it has none."""

    @abstractmethod
    def windows(self, pid: int) -> list[Window]:
        """Return the visible top-level windows of *pid* on this thread's desktop."""

    @abstractmethod
    def titles(self, pid: int) -> list[tuple[str, str]]:
        """Return the class and the title of each visible top-level window of *pid* on this
        thread's desktop.

        It sends no message. So it also works while the program does not answer.

        Raises:
            OSError: Windows does not list the windows.
        """

    @abstractmethod
    def exists(self, hwnd: int) -> bool:
        """Return whether the window *hwnd* exists. It sends no message."""

    @abstractmethod
    def controls(self, hwnd: int) -> list[Control]:
        """Return the child windows of *hwnd*, at any depth. It sends no message.

        Raises:
            WindowGone: *hwnd* does not exist.
        """

    @abstractmethod
    def text(self, hwnd: int) -> str:
        """Return the text of *hwnd*, which is its title if it has one.

        Raises:
            WindowGone: *hwnd* does not exist.
            NoAnswer: *hwnd* did not answer in time.
        """

    @abstractmethod
    def accessible(self, hwnd: int) -> Accessible | None:
        """Return what MSAA reports for *hwnd*, or None if MSAA cannot read it. Raise as `text`
        does."""

    @abstractmethod
    def post_command(self, hwnd: int, command_id: int) -> None:
        """Post WM_COMMAND *command_id* to *hwnd*."""

    @abstractmethod
    def default_action(self, hwnd: int, timeout: float) -> bool:
        """Do the MSAA default action of *hwnd*, which presses a button.

        Return False if the window did not answer, MSAA refused, or the press did not return
        within about twice *timeout* s. tests/test_cli_live.py presses the OK button of the
        Tag Name Database this way on the runner's hidden desktop. No test has pressed it on
        your own screen.
        """

    @abstractmethod
    def users_of(self, path: Path) -> list[int]:
        """Return the pids of the processes that hold *path* open."""

    @abstractmethod
    def capture(self, hwnd: int) -> Capture | None:
        """Return the pixels that *hwnd* paints, or None if Windows could not capture them.
        Raise as `text` does."""

    @abstractmethod
    def temp_root(self) -> Path:
        """Return the user's temp folder, in its long form."""

    @abstractmethod
    def minimized(self, hwnd: int) -> bool:
        """Return whether *hwnd* is minimized. It can be a top-level window or an MDI child."""

    @abstractmethod
    def client_area(self, hwnd: int) -> tuple[int, int, int, int] | None:
        """Return the client area of *hwnd* in screen coordinates, or None if Windows does
        not say. Raise WindowGone if *hwnd* does not exist."""

    @abstractmethod
    def list_items(self, hwnd: int) -> list[ListItem] | None:
        """Return what MSAA reports for each item of the list view *hwnd*, or None if MSAA
        cannot read every item. Raise as `text` does."""

    @abstractmethod
    def list_item(self, hwnd: int, index: int) -> ListItem | None:
        """Return the item at *index*, from 0, of the list view *hwnd*, or None if MSAA cannot
        read it. Raise as `text` does."""

    @abstractmethod
    def list_item_at(self, hwnd: int, x: int, y: int) -> int | None:
        """Return the index, from 0, of the item that the list view *hwnd* finds at the screen
        coordinates *x*, *y*, or None if it finds none there. Raise as `text` does.

        The rectangle of an item can be larger than the picture and the text that the list view
        counts as the item.
        """

    @abstractmethod
    def scroll_to_item(self, hwnd: int, index: int) -> None:
        """Send LVM_ENSUREVISIBLE for the item at *index*, from 0, to the list view *hwnd*."""

    @abstractmethod
    def post_double_click(self, hwnd: int, x: int, y: int) -> None:
        """Post the messages of a double-click at the screen coordinates *x*, *y* to *hwnd*.

        The mouse does not move.
        """

    @abstractmethod
    def activate_mdi_child(self, client: int, child: int) -> None:
        """Send WM_MDIACTIVATE for the window *child* to the MDI client window *client*.

        If the window does not answer in time, it can still act on the message later.
        """

    @abstractmethod
    def post_close(self, hwnd: int) -> None:
        """Post WM_CLOSE to *hwnd*."""


# ---------------------------------------------------------------------------- Win32

WM_NULL = 0x0000
WM_GETTEXT = 0x000D
WM_GETTEXTLENGTH = 0x000E
WM_CLOSE = 0x0010
WM_COMMAND = 0x0111
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_MDIACTIVATE = 0x0222
LVM_GETITEMCOUNT = 0x1004
LVM_ENSUREVISIBLE = 0x1013
MK_LBUTTON = 0x0001
SMTO_ABORTIFHUNG = 0x0002
GW_OWNER = 4
PW_RENDERFULLCONTENT = 0x2
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TH32CS_SNAPPROCESS = 0x2
OBJID_CLIENT = 0xFFFFFFFC
VT_I4 = 3
_MESSAGE_TIMEOUT_MS = 5000
#: How long pycmore waits for a call that has no timeout of its own, in seconds.
_CALL_TIMEOUT = 5.0
#: The same for a read of a whole list, which asks for each item. A project can have hundreds.
_LIST_TIMEOUT = 15.0
_ULONG_PTR = ctypes.c_size_t
_CCH_RM_SESSION_KEY = 33
_ERROR_MORE_DATA = 234


class _ProcessEntry(ctypes.Structure):
    _fields_ = [
        ("dwSize", ctypes.c_ulong),
        ("cntUsage", ctypes.c_ulong),
        ("th32ProcessID", ctypes.c_ulong),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", ctypes.c_ulong),
        ("cntThreads", ctypes.c_ulong),
        ("th32ParentProcessID", ctypes.c_ulong),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", ctypes.c_ulong),
        ("szExeFile", ctypes.c_wchar * 260),
    ]


class _FixedFileInfo(ctypes.Structure):
    _fields_ = [
        (name, ctypes.c_ulong)
        for name in (
            "dwSignature",
            "dwStrucVersion",
            "dwFileVersionMS",
            "dwFileVersionLS",
            "dwProductVersionMS",
            "dwProductVersionLS",
            "dwFileFlagsMask",
            "dwFileFlags",
            "dwFileOS",
            "dwFileType",
            "dwFileSubtype",
            "dwFileDateMS",
            "dwFileDateLS",
        )
    ]


class _BitmapInfoHeader(ctypes.Structure):
    _fields_ = [
        ("biSize", ctypes.c_ulong),
        ("biWidth", ctypes.c_long),
        ("biHeight", ctypes.c_long),
        ("biPlanes", ctypes.c_ushort),
        ("biBitCount", ctypes.c_ushort),
        ("biCompression", ctypes.c_ulong),
        ("biSizeImage", ctypes.c_ulong),
        ("biXPelsPerMeter", ctypes.c_long),
        ("biYPelsPerMeter", ctypes.c_long),
        ("biClrUsed", ctypes.c_ulong),
        ("biClrImportant", ctypes.c_ulong),
    ]


class _Guid(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_ulong),
        ("Data2", ctypes.c_ushort),
        ("Data3", ctypes.c_ushort),
        ("Data4", ctypes.c_ubyte * 8),
    ]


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


class _RmUniqueProcess(ctypes.Structure):
    _fields_ = [("dwProcessId", ctypes.c_ulong), ("ProcessStartTime", ctypes.c_ulonglong)]


class _RmProcessInfo(ctypes.Structure):
    _fields_ = [
        ("Process", _RmUniqueProcess),
        ("strAppName", ctypes.c_wchar * 256),
        ("strServiceShortName", ctypes.c_wchar * 64),
        ("ApplicationType", ctypes.c_int),
        ("AppStatus", ctypes.c_ulong),
        ("TSSessionId", ctypes.c_ulong),
        ("bRestartable", ctypes.c_int),
    ]


# IAccessible's vtable: IUnknown (3 slots), IDispatch (4), then its own properties.
_RELEASE = 2
_GET_ACC_NAME = 10
_GET_ACC_ROLE = 13
_GET_ACC_STATE = 14
_ACC_LOCATION = 22
_ACC_HIT_TEST = 24
_ACC_DO_DEFAULT_ACTION = 25
_COINIT_APARTMENTTHREADED = 0x2


class _Refused(Exception):
    """Raised by a call to MSAA that failed."""


class Win32System(System):
    """The real `System`, through `ctypes`.

    Raises:
        OSError: On a platform other than Windows, when it is created.
    """

    def __init__(self) -> None:
        if sys.platform != "win32":
            raise OSError("pycmore's live commands run only on Windows.")
        from ctypes import wintypes as w

        self._w = w
        self.WNDENUMPROC = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        u = ctypes.WinDLL("user32", use_last_error=True)
        u.EnumWindows.argtypes = [self.WNDENUMPROC, w.LPARAM]
        u.EnumChildWindows.argtypes = [w.HWND, self.WNDENUMPROC, w.LPARAM]
        u.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
        u.GetWindowThreadProcessId.restype = w.DWORD
        for name in ("IsWindowVisible", "IsWindowEnabled", "IsWindow", "IsIconic"):
            getattr(u, name).argtypes = [w.HWND]
            getattr(u, name).restype = w.BOOL
        for name in ("GetClassNameW", "GetWindowTextW"):
            getattr(u, name).argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
        u.GetWindow.argtypes = [w.HWND, w.UINT]
        u.GetWindow.restype = w.HWND
        u.GetParent.argtypes = [w.HWND]
        u.GetParent.restype = w.HWND
        u.GetWindowRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
        u.GetClientRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
        u.GetClientRect.restype = w.BOOL
        for name in ("ClientToScreen", "ScreenToClient"):
            getattr(u, name).argtypes = [w.HWND, ctypes.POINTER(w.POINT)]
            getattr(u, name).restype = w.BOOL
        u.SendMessageTimeoutW.argtypes = [
            w.HWND,
            w.UINT,
            w.WPARAM,
            w.LPARAM,
            w.UINT,
            w.UINT,
            ctypes.POINTER(_ULONG_PTR),
        ]
        u.SendMessageTimeoutW.restype = _ULONG_PTR
        u.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
        u.PostMessageW.restype = w.BOOL
        u.GetThreadDesktop.argtypes = [w.DWORD]
        u.GetThreadDesktop.restype = w.HANDLE
        u.SetThreadDesktop.argtypes = [w.HANDLE]
        u.SetThreadDesktop.restype = w.BOOL
        u.PrintWindow.argtypes = [w.HWND, w.HDC, w.UINT]
        u.PrintWindow.restype = w.BOOL
        u.GetDC.argtypes = [w.HWND]
        u.GetDC.restype = w.HDC
        u.ReleaseDC.argtypes = [w.HWND, w.HDC]
        self.user32 = u

        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateToolhelp32Snapshot.argtypes = [w.DWORD, w.DWORD]
        k.CreateToolhelp32Snapshot.restype = w.HANDLE
        k.Process32FirstW.argtypes = [w.HANDLE, ctypes.POINTER(_ProcessEntry)]
        k.Process32FirstW.restype = w.BOOL
        k.Process32NextW.argtypes = [w.HANDLE, ctypes.POINTER(_ProcessEntry)]
        k.Process32NextW.restype = w.BOOL
        k.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
        k.OpenProcess.restype = w.HANDLE
        k.QueryFullProcessImageNameW.argtypes = [
            w.HANDLE,
            w.DWORD,
            w.LPWSTR,
            ctypes.POINTER(w.DWORD),
        ]
        k.QueryFullProcessImageNameW.restype = w.BOOL
        k.ProcessIdToSessionId.argtypes = [w.DWORD, ctypes.POINTER(w.DWORD)]
        k.ProcessIdToSessionId.restype = w.BOOL
        k.CloseHandle.argtypes = [w.HANDLE]
        k.GetTempPathW.argtypes = [w.DWORD, w.LPWSTR]
        k.GetTempPathW.restype = w.DWORD
        k.GetLongPathNameW.argtypes = [w.LPCWSTR, w.LPWSTR, w.DWORD]
        k.GetLongPathNameW.restype = w.DWORD
        self.kernel32 = k

        v = ctypes.WinDLL("version", use_last_error=True)
        v.GetFileVersionInfoSizeW.argtypes = [w.LPCWSTR, ctypes.POINTER(w.DWORD)]
        v.GetFileVersionInfoSizeW.restype = w.DWORD
        v.GetFileVersionInfoW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p]
        v.GetFileVersionInfoW.restype = w.BOOL
        v.VerQueryValueW.argtypes = [
            ctypes.c_void_p,
            w.LPCWSTR,
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(w.UINT),
        ]
        v.VerQueryValueW.restype = w.BOOL
        self.version = v

        g = ctypes.WinDLL("gdi32", use_last_error=True)
        g.CreateCompatibleDC.argtypes = [w.HDC]
        g.CreateCompatibleDC.restype = w.HDC
        g.CreateDIBSection.argtypes = [
            w.HDC,
            ctypes.c_void_p,
            w.UINT,
            ctypes.POINTER(ctypes.c_void_p),
            w.HANDLE,
            w.DWORD,
        ]
        g.CreateDIBSection.restype = w.HBITMAP
        g.SelectObject.argtypes = [w.HDC, w.HGDIOBJ]
        g.SelectObject.restype = w.HGDIOBJ
        g.DeleteObject.argtypes = [w.HGDIOBJ]
        g.DeleteDC.argtypes = [w.HDC]
        self.gdi32 = g

        o = ctypes.WinDLL("oleacc")
        o.AccessibleObjectFromWindow.argtypes = [
            w.HWND,
            w.DWORD,
            ctypes.POINTER(_Guid),
            ctypes.POINTER(ctypes.c_void_p),
        ]
        o.AccessibleObjectFromWindow.restype = ctypes.c_long
        self.oleacc = o

        aut = ctypes.WinDLL("oleaut32")
        aut.SysStringLen.argtypes = [ctypes.c_void_p]
        aut.SysStringLen.restype = w.UINT
        aut.SysFreeString.argtypes = [ctypes.c_void_p]
        aut.VariantClear.argtypes = [ctypes.POINTER(_Variant)]
        aut.VariantClear.restype = ctypes.c_long
        self.oleaut32 = aut

        rm = ctypes.WinDLL("rstrtmgr")
        rm.RmStartSession.argtypes = [ctypes.POINTER(w.DWORD), w.DWORD, w.LPWSTR]
        rm.RmStartSession.restype = w.DWORD
        rm.RmRegisterResources.argtypes = [
            w.DWORD,
            w.UINT,
            ctypes.POINTER(w.LPCWSTR),
            w.UINT,
            ctypes.c_void_p,
            w.UINT,
            ctypes.c_void_p,
        ]
        rm.RmRegisterResources.restype = w.DWORD
        rm.RmGetList.argtypes = [
            w.DWORD,
            ctypes.POINTER(w.UINT),
            ctypes.POINTER(w.UINT),
            ctypes.POINTER(_RmProcessInfo),
            ctypes.POINTER(w.DWORD),
        ]
        rm.RmGetList.restype = w.DWORD
        rm.RmEndSession.argtypes = [w.DWORD]
        rm.RmEndSession.restype = w.DWORD
        self.rstrtmgr = rm

    # ------------------------------------------------------------------ helpers

    def _send(self, hwnd: int, msg: int, wparam: int = 0, lparam: Any = 0, ms: int = 0) -> Any:
        result = _ULONG_PTR()
        answered = self.user32.SendMessageTimeoutW(
            hwnd,
            msg,
            wparam,
            lparam,
            SMTO_ABORTIFHUNG,
            ms or _MESSAGE_TIMEOUT_MS,
            ctypes.byref(result),
        )
        return result.value if answered else None

    def _ask(self, hwnd: int, msg: int, wparam: int = 0, lparam: int = 0) -> int:
        """Return what *hwnd* answers to *msg*. Raise WindowGone or NoAnswer if there is no
        answer."""
        result = self._send(hwnd, msg, wparam, lparam)
        if result is None:
            raise NoAnswer(hwnd) if self.exists(hwnd) else WindowGone(hwnd)
        return result

    def _limited(self, hwnd: int, call: Callable[[], T], seconds: float = _CALL_TIMEOUT) -> T:
        """Return the result of *call*, which asks *hwnd* through a function without a timeout.

        A window can stop answering between the check here and the call. So *call* runs on a thread
        of its own. If it has not returned after *seconds*, the thread stays behind, and this
        method raises NoAnswer.
        """
        self._ask(hwnd, WM_NULL)
        desktop = self.user32.GetThreadDesktop(threading.get_native_id())
        results: list[T] = []
        errors: list[BaseException] = []

        def run() -> None:
            # A thread starts on the desktop of its process, and the caller can be on another one.
            # COM can create a window, and SetThreadDesktop fails after that.
            self.user32.SetThreadDesktop(desktop)
            initialized = ctypes.windll.ole32.CoInitializeEx(None, _COINIT_APARTMENTTHREADED) >= 0
            try:
                results.append(call())
            except BaseException as err:  # The caller's thread raises it.
                errors.append(err)
            finally:
                if initialized:
                    ctypes.windll.ole32.CoUninitialize()

        thread = threading.Thread(target=run, name="pycmore-read", daemon=True)
        thread.start()
        thread.join(seconds)
        if errors:
            raise errors[0]
        if not results:
            raise NoAnswer(hwnd) if self.exists(hwnd) else WindowGone(hwnd)
        return results[0]

    def _from_msaa(
        self, hwnd: int, read: Callable[[int], T], seconds: float = _CALL_TIMEOUT
    ) -> T | None:
        """Return what *read* returns for the MSAA object of *hwnd*, or None if MSAA refuses.

        MSAA can also refuse because the window did not answer for a moment. So after a refusal,
        read a second time.
        """

        def call() -> T:
            obj = self._accessible_object(hwnd)
            if obj is None:
                raise _Refused
            try:
                return read(obj)
            finally:
                self._method(obj, _RELEASE)(obj)

        for _ in range(2):
            try:
                return self._limited(hwnd, call, seconds)
            except _Refused:
                continue
        self._ask(hwnd, WM_NULL)
        return None

    def _class_name(self, hwnd: int) -> str:
        buffer = ctypes.create_unicode_buffer(256)
        self.user32.GetClassNameW(hwnd, buffer, 256)
        return buffer.value

    def _method(self, obj: int, index: int, *argtypes: Any) -> Any:
        vtable = ctypes.cast(ctypes.c_void_p(obj), ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))
        prototype = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)
        return prototype(vtable[0][index])

    def _take_bstr(self, bstr: ctypes.c_void_p) -> str | None:
        """Return the text of *bstr* and free it."""
        if not bstr.value:
            return None
        text = ctypes.wstring_at(bstr.value, self.oleaut32.SysStringLen(bstr.value))
        self.oleaut32.SysFreeString(bstr.value)
        return text

    def _read_list_item(self, obj: int, index: int) -> ListItem:
        child = _Variant(vt=VT_I4, value=index + 1)
        left, top, width, height = (ctypes.c_long() for _ in range(4))
        longs = [ctypes.POINTER(ctypes.c_long)] * 4
        locate = self._method(obj, _ACC_LOCATION, *longs, _Variant)
        pointers = [ctypes.byref(n) for n in (left, top, width, height)]
        if locate(obj, *pointers, child) != 0:
            raise _Refused
        bstr = ctypes.c_void_p()
        get_name = self._method(obj, _GET_ACC_NAME, _Variant, ctypes.POINTER(ctypes.c_void_p))
        name = self._take_bstr(bstr) if get_name(obj, child, ctypes.byref(bstr)) == 0 else None
        role_out = _Variant()
        get_role = self._method(obj, _GET_ACC_ROLE, _Variant, ctypes.POINTER(_Variant))
        ok = get_role(obj, child, ctypes.byref(role_out)) == 0
        role = role_out.value & 0xFFFFFFFF if ok and role_out.vt == VT_I4 else None
        self.oleaut32.VariantClear(ctypes.byref(role_out))
        x, y = left.value, top.value
        return ListItem(name, role, (x, y, x + width.value, y + height.value))

    # ------------------------------------------------------------------ System

    def ea_pgm_processes(self) -> list[int]:
        return [*self.programs()]

    def programs(self) -> dict[int, str]:
        k = self.kernel32
        snapshot = k.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        if snapshot in (None, self._w.HANDLE(-1).value):
            raise ctypes.WinError(ctypes.get_last_error())
        found: dict[int, str] = {}
        try:
            entry = _ProcessEntry()
            entry.dwSize = ctypes.sizeof(_ProcessEntry)
            more = k.Process32FirstW(snapshot, ctypes.byref(entry))
            while more:
                if (name := entry.szExeFile.casefold()) in PROGRAMS:
                    found[entry.th32ProcessID] = name
                more = k.Process32NextW(snapshot, ctypes.byref(entry))
        finally:
            k.CloseHandle(snapshot)
        return found

    def _session(self, pid: int) -> int:
        number = self._w.DWORD()
        if not self.kernel32.ProcessIdToSessionId(pid, ctypes.byref(number)):
            raise ctypes.WinError(ctypes.get_last_error())
        return number.value

    def in_this_session(self, pid: int) -> bool:
        try:
            return self._session(pid) == self._session(os.getpid())
        except PermissionError:
            return False

    def exe_path(self, pid: int) -> Path | None:
        handle = self.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return None
        try:
            size = self._w.DWORD(32768)
            buffer = ctypes.create_unicode_buffer(size.value)
            if not self.kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
                return None
            return Path(buffer.value)
        finally:
            self.kernel32.CloseHandle(handle)

    def file_version(self, path: Path) -> tuple[int, int, int, int] | None:
        size = self.version.GetFileVersionInfoSizeW(str(path), None)
        if not size:
            return None
        data = ctypes.create_string_buffer(size)
        if not self.version.GetFileVersionInfoW(str(path), 0, size, data):
            return None
        pointer = ctypes.c_void_p()
        length = self._w.UINT()
        if not self.version.VerQueryValueW(data, "\\", ctypes.byref(pointer), ctypes.byref(length)):
            return None
        if not pointer.value or length.value < ctypes.sizeof(_FixedFileInfo):
            return None
        info = _FixedFileInfo.from_address(pointer.value)
        ms, ls = info.dwFileVersionMS, info.dwFileVersionLS
        return ms >> 16, ms & 0xFFFF, ls >> 16, ls & 0xFFFF

    def _visible_windows(self, pid: int) -> list[int]:
        """Return the handle of each visible top-level window of *pid* on this desktop.

        Raises:
            OSError: Windows does not list the windows.
        """
        u = self.user32
        hwnds: list[int] = []

        def callback(hwnd: int, _: int) -> bool:
            owner = self._w.DWORD()
            u.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
            if owner.value == pid and u.IsWindowVisible(hwnd):
                hwnds.append(hwnd)
            return True

        # On a desktop without windows, EnumWindows returns 0 too, but sets no error.
        ctypes.set_last_error(0)
        if not u.EnumWindows(self.WNDENUMPROC(callback), 0) and (err := ctypes.get_last_error()):
            raise ctypes.WinError(err)
        return hwnds

    def titles(self, pid: int) -> list[tuple[str, str]]:
        found = []
        for hwnd in self._visible_windows(pid):
            # For a window of another process, GetWindowTextW reads the title that Windows keeps.
            buffer = ctypes.create_unicode_buffer(1024)
            self.user32.GetWindowTextW(hwnd, buffer, len(buffer))
            found.append((self._class_name(hwnd), buffer.value))
        return found

    def windows(self, pid: int) -> list[Window]:
        u = self.user32
        silent: set[int] = set()
        found = []
        try:
            hwnds = self._visible_windows(pid)
        except OSError:
            # The commands then say that the program shows no main window.
            hwnds = []
        for hwnd in hwnds:
            # A thread that does not answer for one window does not answer for its others.
            thread = u.GetWindowThreadProcessId(hwnd, None)
            title = None
            try:
                if thread not in silent:
                    title = self.text(hwnd)
            except WindowGone:
                continue
            except NoAnswer:
                silent.add(thread)
            found.append(
                Window(
                    hwnd=hwnd,
                    cls=self._class_name(hwnd),
                    title=title,
                    owner=u.GetWindow(hwnd, GW_OWNER) or 0,
                    enabled=bool(u.IsWindowEnabled(hwnd)),
                )
            )
        return found

    def exists(self, hwnd: int) -> bool:
        return bool(self.user32.IsWindow(hwnd))

    def text(self, hwnd: int) -> str:
        length = self._ask(hwnd, WM_GETTEXTLENGTH)
        buffer = ctypes.create_unicode_buffer(length + 1)
        self._ask(hwnd, WM_GETTEXT, length + 1, ctypes.addressof(buffer))
        return buffer.value

    def controls(self, hwnd: int) -> list[Control]:
        u = self.user32
        hwnds: list[int] = []

        def callback(child: int, _: int) -> bool:
            hwnds.append(child)
            return True

        u.EnumChildWindows(hwnd, self.WNDENUMPROC(callback), 0)
        if not self.exists(hwnd):
            raise WindowGone(hwnd)
        result = []
        for child in hwnds:
            rect = self._w.RECT()
            u.GetWindowRect(child, ctypes.byref(rect))
            result.append(
                Control(
                    hwnd=child,
                    parent=u.GetParent(child) or 0,
                    cls=self._class_name(child),
                    visible=bool(u.IsWindowVisible(child)),
                    enabled=bool(u.IsWindowEnabled(child)),
                    rect=(rect.left, rect.top, rect.right, rect.bottom),
                )
            )
        return result

    def _accessible_object(self, hwnd: int, ms: int = 0) -> int | None:
        # AccessibleObjectFromWindow has no timeout of its own. Ask first whether the window
        # answers.
        if self._send(hwnd, WM_NULL, ms=ms) is None:
            return None
        pointer = ctypes.c_void_p()
        result = self.oleacc.AccessibleObjectFromWindow(
            hwnd, OBJID_CLIENT, ctypes.byref(_IID_IACCESSIBLE), ctypes.byref(pointer)
        )
        if result != 0 or not pointer.value:
            return None
        return pointer.value

    def accessible(self, hwnd: int) -> Accessible | None:
        return self._from_msaa(hwnd, self._read_accessible)

    def _read_accessible(self, obj: int) -> Accessible:
        self_child = _Variant(vt=VT_I4, value=0)
        out = _Variant()
        role_out = _Variant()
        try:
            get_state = self._method(obj, _GET_ACC_STATE, _Variant, ctypes.POINTER(_Variant))
            if get_state(obj, self_child, ctypes.byref(out)) != 0 or out.vt != VT_I4:
                raise _Refused
            state = out.value & 0xFFFFFFFF
            get_role = self._method(obj, _GET_ACC_ROLE, _Variant, ctypes.POINTER(_Variant))
            ok = get_role(obj, self_child, ctypes.byref(role_out)) == 0
            role = role_out.value & 0xFFFFFFFF if ok and role_out.vt == VT_I4 else None
            bstr = ctypes.c_void_p()
            get_name = self._method(obj, _GET_ACC_NAME, _Variant, ctypes.POINTER(ctypes.c_void_p))
            name = None
            if get_name(obj, self_child, ctypes.byref(bstr)) == 0:
                name = self._take_bstr(bstr)
            return Accessible(name=name, role=role, state=state)
        finally:
            self.oleaut32.VariantClear(ctypes.byref(out))
            self.oleaut32.VariantClear(ctypes.byref(role_out))

    def post_command(self, hwnd: int, command_id: int) -> None:
        if not self.user32.PostMessageW(hwnd, WM_COMMAND, command_id, 0):
            raise ctypes.WinError(ctypes.get_last_error())

    def default_action(self, hwnd: int, timeout: float) -> bool:
        # accDoDefaultAction is a cross-process call that returns only when EA-PGM's click
        # handler returns, so a modal box in that handler would block it. Make the call on a
        # thread of its own, and stop waiting after *timeout*.
        result: list[bool] = []

        def press() -> None:
            initialized = ctypes.windll.ole32.CoInitializeEx(None, _COINIT_APARTMENTTHREADED) >= 0
            try:
                obj = self._accessible_object(hwnd, ms=max(1, int(timeout * 1000)))
                if obj is None:
                    result.append(False)
                    return
                try:
                    do = self._method(obj, _ACC_DO_DEFAULT_ACTION, _Variant)
                    result.append(do(obj, _Variant(vt=VT_I4, value=0)) == 0)
                finally:
                    self._method(obj, _RELEASE)(obj)
            finally:
                if initialized:
                    ctypes.windll.ole32.CoUninitialize()

        thread = threading.Thread(target=press, name="pycmore-press", daemon=True)
        thread.start()
        thread.join(timeout * 2)
        return bool(result) and result[0]

    def users_of(self, path: Path) -> list[int]:
        rm = self.rstrtmgr
        session = self._w.DWORD()
        key = ctypes.create_unicode_buffer(_CCH_RM_SESSION_KEY)
        if rm.RmStartSession(ctypes.byref(session), 0, key):
            raise OSError("The Restart Manager did not start a session.")
        try:
            names = (self._w.LPCWSTR * 1)(str(path))
            if rm.RmRegisterResources(session, 1, names, 0, None, 0, None):
                raise OSError(f"The Restart Manager did not accept {path}.")
            needed, count, reasons = self._w.UINT(), self._w.UINT(0), self._w.DWORD()
            while True:
                infos = (_RmProcessInfo * max(count.value, 1))()
                error = rm.RmGetList(
                    session, ctypes.byref(needed), ctypes.byref(count), infos, ctypes.byref(reasons)
                )
                if error == _ERROR_MORE_DATA:
                    count = self._w.UINT(needed.value)
                    continue
                if error:
                    raise OSError(f"The Restart Manager could not list the users of {path}.")
                return [infos[i].Process.dwProcessId for i in range(count.value)]
        finally:
            rm.RmEndSession(session)

    def capture(self, hwnd: int) -> Capture | None:
        # PrintWindow sends the window a message and has no timeout.
        result = self._limited(hwnd, lambda: self._print(hwnd))
        if result is None:
            self._ask(hwnd, WM_NULL)  # Raises if the window closed or stopped answering.
        return result

    def _print(self, hwnd: int) -> Capture | None:
        rect = self._w.RECT()
        self.user32.GetWindowRect(hwnd, ctypes.byref(rect))
        width, height = rect.right - rect.left, rect.bottom - rect.top
        if width <= 0 or height <= 0:
            return None
        u, g = self.user32, self.gdi32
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
                return None
            previous = g.SelectObject(memory, bitmap)
            printed = u.PrintWindow(hwnd, memory, PW_RENDERFULLCONTENT)
            g.SelectObject(memory, previous)
            if not printed:
                return None
            return Capture(width, height, ctypes.string_at(bits.value, width * height * 4))
        finally:
            if bitmap:
                g.DeleteObject(bitmap)
            if memory:
                g.DeleteDC(memory)
            u.ReleaseDC(None, screen)

    def temp_root(self) -> Path:
        buffer = ctypes.create_unicode_buffer(32768)
        length = self.kernel32.GetTempPathW(32768, buffer)
        path = buffer.value if length else tempfile.gettempdir()
        long = ctypes.create_unicode_buffer(32768)
        if self.kernel32.GetLongPathNameW(path, long, 32768):
            path = long.value
        return Path(os.path.normpath(path))

    def minimized(self, hwnd: int) -> bool:
        return bool(self.user32.IsIconic(hwnd))

    def client_area(self, hwnd: int) -> tuple[int, int, int, int] | None:
        rect, origin = self._w.RECT(), self._w.POINT(0, 0)
        if self.user32.GetClientRect(hwnd, ctypes.byref(rect)) and self.user32.ClientToScreen(
            hwnd, ctypes.byref(origin)
        ):
            return origin.x, origin.y, origin.x + rect.right, origin.y + rect.bottom
        if not self.exists(hwnd):
            raise WindowGone(hwnd)
        return None

    def list_items(self, hwnd: int) -> list[ListItem] | None:
        def read(obj: int) -> list[ListItem]:
            # MSAA's own count includes the column header.
            count = self._ask(hwnd, LVM_GETITEMCOUNT)
            return [self._read_list_item(obj, index) for index in range(count)]

        return self._from_msaa(hwnd, read, _LIST_TIMEOUT)

    def list_item(self, hwnd: int, index: int) -> ListItem | None:
        return self._from_msaa(hwnd, lambda obj: self._read_list_item(obj, index))

    def list_item_at(self, hwnd: int, x: int, y: int) -> int | None:
        def read(obj: int) -> int | None:
            child = _Variant()
            try:
                long = ctypes.c_long
                hit_test = self._method(obj, _ACC_HIT_TEST, long, long, ctypes.POINTER(_Variant))
                if hit_test(obj, x, y, ctypes.byref(child)) < 0:
                    raise _Refused
                if child.vt != VT_I4:  # The point is outside the list.
                    return None
                number = ctypes.c_long(child.value & 0xFFFFFFFF).value
                return number - 1 if number > 0 else None  # 0 is the list itself.
            finally:
                self.oleaut32.VariantClear(ctypes.byref(child))

        return self._from_msaa(hwnd, read)

    def scroll_to_item(self, hwnd: int, index: int) -> None:
        self._send(hwnd, LVM_ENSUREVISIBLE, index, 0)

    def post_double_click(self, hwnd: int, x: int, y: int) -> None:
        point = self._w.POINT(x, y)
        if not self.user32.ScreenToClient(hwnd, ctypes.byref(point)):
            raise ctypes.WinError(ctypes.get_last_error())
        where = (point.y & 0xFFFF) << 16 | (point.x & 0xFFFF)
        for message, buttons in (
            (WM_LBUTTONDOWN, MK_LBUTTON),
            (WM_LBUTTONUP, 0),
            (WM_LBUTTONDBLCLK, MK_LBUTTON),
            (WM_LBUTTONUP, 0),
        ):
            self._post(hwnd, message, buttons, where)

    def activate_mdi_child(self, client: int, child: int) -> None:
        self._send(client, WM_MDIACTIVATE, child)

    def post_close(self, hwnd: int) -> None:
        self._post(hwnd, WM_CLOSE)

    def _post(self, hwnd: int, message: int, wparam: int = 0, lparam: int = 0) -> None:
        if not self.user32.PostMessageW(hwnd, message, wparam, lparam):
            raise ctypes.WinError(ctypes.get_last_error())
