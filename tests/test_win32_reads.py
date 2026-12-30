"""Test that a read of `Win32System` tells a value, a closed window and a silent window apart.

The test makes invisible windows on a thread of its own process. That thread can stop answering
messages for as long as a test needs. C-more does not run, and no desktop is made.
"""

from __future__ import annotations

import ctypes
import os
import queue
import sys
import threading
import time
from collections.abc import Callable, Iterator
from typing import Any

import pytest

from pycmore.live import _win32
from pycmore.live._win32 import NoAnswer, Win32System, WindowGone

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="needs Windows")

LVM_INSERTITEMW = 0x104D


class Item(ctypes.Structure):
    """LVITEMW, as far as lParam."""

    _fields_ = [
        ("mask", ctypes.c_uint),
        ("item", ctypes.c_int),
        ("subitem", ctypes.c_int),
        ("state", ctypes.c_uint),
        ("state_mask", ctypes.c_uint),
        ("text", ctypes.c_wchar_p),
        ("text_max", ctypes.c_int),
        ("image", ctypes.c_int),
        ("param", ctypes.c_ssize_t),
    ]


class Host:
    """Three invisible windows on one thread: `main`, and in it the list view `list` with two
    items, and `label`."""

    def __init__(self) -> None:
        self.jobs: queue.Queue[Callable[[], Any] | None] = queue.Queue()
        self.ready = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        assert self.ready.wait(10)

    def _run(self) -> None:
        from ctypes import wintypes as w

        u = ctypes.WinDLL("user32", use_last_error=True)
        u.CreateWindowExW.argtypes = [
            *(w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD),
            *(ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int),
            *(w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID),
        ]
        u.CreateWindowExW.restype = w.HWND
        u.DestroyWindow.argtypes = [w.HWND]
        u.SendMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, ctypes.c_void_p]
        ctypes.WinDLL("comctl32").InitCommonControls()

        def make(cls: str, text: str, parent: int | None) -> int:
            style = 0x40000000 if parent else 0x80000000  # WS_CHILD or WS_POPUP, not visible
            hwnd = u.CreateWindowExW(0, cls, text, style, 0, 0, 200, 100, parent, None, None, None)
            assert hwnd, ctypes.WinError(ctypes.get_last_error())
            return hwnd

        self.main = make("STATIC", "main", None)
        self.list = make("SysListView32", "", self.main)
        self.label = make("STATIC", "label", self.main)
        for index, name in enumerate(("1 - Main", "2 - Settings")):
            item = Item(mask=1, item=index, text=name)
            u.SendMessageW(self.list, LVM_INSERTITEMW, 0, ctypes.addressof(item))
        self.destroy = u.DestroyWindow
        self.ready.set()
        message = w.MSG()
        while True:
            while u.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
                u.DispatchMessageW(ctypes.byref(message))
            try:
                job = self.jobs.get(timeout=0.005)
            except queue.Empty:
                continue
            if job is None:
                u.DestroyWindow(self.main)
                return
            job()

    def close(self, hwnd: int) -> None:
        done = threading.Event()
        self.jobs.put(lambda: (self.destroy(hwnd), done.set()))
        assert done.wait(10)

    def stop(self) -> None:
        self.jobs.put(None)
        self.thread.join(10)


@pytest.fixture
def host() -> Iterator[Host]:
    host = Host()
    yield host
    host.stop()


@pytest.fixture
def silent(host: Host) -> Iterator[Host]:
    """A host whose thread answers no message until the test ends."""
    end, begun = threading.Event(), threading.Event()
    host.jobs.put(lambda: (begun.set(), end.wait(30)))
    assert begun.wait(10)
    yield host
    end.set()


#: Each read that raises, and the window that it asks.
READS: list[tuple[str, Callable[[Win32System, int], Any]]] = [
    ("label", lambda system, hwnd: system.text(hwnd)),
    ("list", lambda system, hwnd: system.accessible(hwnd)),
    ("list", lambda system, hwnd: system.capture(hwnd)),
    ("list", lambda system, hwnd: system.list_items(hwnd)),
    ("list", lambda system, hwnd: system.list_item(hwnd, 1)),
    ("list", lambda system, hwnd: system.list_item_at(hwnd, 5, 5)),
]
NAMES = ["text", "accessible", "capture", "list_items", "list_item", "list_item_at"]


def test_the_reads_return_what_the_window_has(host: Host) -> None:
    system = Win32System()
    capture = system.capture(host.list)
    assert capture is not None and (capture.width, capture.height) == (200, 100)
    assert system.capture(host.label) is None  # A hidden STATIC window answers and paints nothing.
    items = system.list_items(host.list)
    assert items is not None and [i.name for i in items] == ["1 - Main", "2 - Settings"]
    assert system.list_item(host.list, 1) == items[1]
    assert system.list_item(host.list, 7) is None  # The list answers, and has no such item.
    assert (system.text(host.label), system.text(host.list)) == ("label", "")
    assert {host.list, host.label} <= {c.hwnd for c in system.controls(host.main)}
    state = system.accessible(host.list)
    assert state is not None and state.invisible


@pytest.mark.parametrize(("window", "read"), READS, ids=NAMES)
def test_a_read_of_a_closed_window_says_that_it_is_gone(host: Host, window: str, read) -> None:
    system = Win32System()
    hwnd = getattr(host, window)
    host.close(hwnd)
    assert not system.exists(hwnd)
    with pytest.raises(WindowGone):
        read(system, hwnd)
    with pytest.raises(WindowGone):
        system.client_area(hwnd)
    with pytest.raises(WindowGone):
        system.controls(hwnd)
    assert hwnd not in [c.hwnd for c in system.controls(host.main)]


@pytest.mark.parametrize(("window", "read"), READS, ids=NAMES)
def test_a_read_of_a_silent_window_says_that_it_does_not_answer(
    silent: Host, window: str, read, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_win32, "_MESSAGE_TIMEOUT_MS", 50)
    system = Win32System()
    hwnd = getattr(silent, window)
    assert system.exists(hwnd)
    with pytest.raises(NoAnswer):
        read(system, hwnd)


def test_the_child_windows_of_a_silent_window_are_listed_without_a_wait(silent: Host) -> None:
    start = time.monotonic()
    found = Win32System().controls(silent.main)
    assert time.monotonic() - start < 2  # It asks none of them.
    assert {silent.list, silent.label} <= {c.hwnd for c in found}


def test_titles_does_not_take_a_failure_for_no_window(
    host: Host, monkeypatch: pytest.MonkeyPatch
) -> None:
    system = Win32System()
    assert system.titles(os.getpid()) == []  # The windows of the test are not visible.
    error = 5
    monkeypatch.setattr(system.user32, "EnumWindows", lambda *_: ctypes.set_last_error(error) and 0)
    with pytest.raises(PermissionError):
        system.titles(os.getpid())
    assert system.windows(os.getpid()) == []
    error = 0  # EnumWindows on a desktop without windows
    assert system.titles(os.getpid()) == []


def test_the_session_of_a_process() -> None:
    system = Win32System()
    assert system.in_this_session(os.getpid())
    # Windows denies the answer for the process System, unless the test runs as an administrator.
    assert not system.in_this_session(4) or system._session(os.getpid()) == 0  # noqa: SLF001
    with pytest.raises(OSError):
        system.in_this_session(0xFFFFFFF0)


def test_a_call_that_does_not_return_counts_as_no_answer(host: Host) -> None:
    """PrintWindow and MSAA have no timeout. The window can go silent after the check."""
    system = Win32System()
    end = threading.Event()
    try:
        with pytest.raises(NoAnswer):
            system._limited(host.label, lambda: end.wait(30), 0.05)  # noqa: SLF001
        host.close(host.label)
        with pytest.raises(WindowGone):
            system._limited(host.label, lambda: None)  # noqa: SLF001
    finally:
        end.set()


def test_an_error_of_a_call_reaches_the_caller(host: Host) -> None:
    def fail() -> None:
        raise OSError("no")

    with pytest.raises(OSError, match="no"):
        Win32System()._limited(host.label, fail)  # noqa: SLF001


def test_a_window_that_closes_during_the_read_is_left_out(
    host: Host, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It gives no title, but it is gone. A window that closed must not count as silent."""
    system = Win32System()
    read = system.text

    def close_then_read(hwnd: int) -> str:
        if hwnd == host.label:
            host.close(hwnd)
        return read(hwnd)

    monkeypatch.setattr(system, "text", close_then_read)
    monkeypatch.setattr(system, "_visible_windows", lambda pid: [host.label, host.main])
    windows = system.windows(os.getpid())
    assert [(w.hwnd, w.title) for w in windows] == [(host.main, "main")]
