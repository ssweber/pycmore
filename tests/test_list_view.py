"""Test how pycmore reads and double-clicks a Windows list view, in each of its views.

The list view is in a process of its own (tests/list_view_host.py), on a desktop that no one
sees. C-more does not run. The test shows how the control of Windows behaves. It does not show
which view C-more's Screen List uses.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from pycmore.live._screens import _Camera, _item_screen
from pycmore.live._win32 import ROLE_LISTITEM, Win32System

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="needs Windows")

ROWS = 30
HOST = Path(__file__).with_name("list_view_host.py")


@pytest.fixture
def desktop() -> Iterator[tuple[str, int]]:
    """A desktop that no one sees: its name and its handle."""
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.CreateDesktopW.restype = ctypes.c_void_p
    user32.CloseDesktop.argtypes = [ctypes.c_void_p]
    name = f"pycmore-list-{os.getpid()}"
    handle = user32.CreateDesktopW(name, None, None, 0, 0x10000000, None)
    assert handle, ctypes.WinError(ctypes.get_last_error())
    yield name, handle
    user32.CloseDesktop(handle)


@pytest.mark.parametrize("view", ["icon", "report", "small icon", "list"])
def test_the_double_click_reaches_the_item_in_each_view(
    desktop: tuple[str, int], view: str
) -> None:
    name, handle = desktop
    host = subprocess.Popen(
        [sys.executable, str(HOST), name, view, str(ROWS)], stdout=subprocess.PIPE, text=True
    )
    box: dict[str, Any] = {}

    def check() -> None:
        try:
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            user32.SetThreadDesktop.argtypes = [ctypes.c_void_p]
            assert user32.SetThreadDesktop(handle)
            assert host.stdout is not None
            hwnd = int(host.stdout.readline())
            system = Win32System()
            items = system.list_items(hwnd)
            assert items is not None
            assert [i.role for i in items] == [ROLE_LISTITEM] * ROWS
            assert [i.name for i in items] == [f"{n} - S{n}" for n in range(1, ROWS + 1)]
            camera = _Camera.__new__(_Camera)
            camera.system = system
            for index in (0, 7, ROWS - 1, 3):
                system.scroll_to_item(hwnd, index)
                item = system.list_item(hwnd, index)
                assert item is not None and _item_screen(item) is not None
                point = camera._click_point(hwnd, index, item)  # noqa: SLF001
                assert point is not None, (index, item, system.client_area(hwnd))
                system.post_double_click(hwnd, *point)
                assert int(host.stdout.readline()) == index, (point, item)
                if view == "icon":  # The picture has an empty margin around it.
                    left, top = item.rect[:2]
                    assert system.list_item_at(hwnd, left + 8, point[1]) is None, (left, top)
        except BaseException as err:  # The test thread raises it.
            box["error"] = err

    thread = threading.Thread(target=check, daemon=True)
    thread.start()
    thread.join(30)
    host.kill()
    host.wait()
    thread.join(5)
    assert not thread.is_alive()
    if "error" in box:
        raise box["error"]
