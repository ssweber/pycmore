"""Test how pycmore reads and double-clicks a Windows list view, in each of its views.

The list view is in a process of its own (tests/list_view_host.py), on a desktop that no one
sees. C-more does not run. The test shows how the control of Windows behaves. It does not show
which view C-more's Screen List uses.
"""

from __future__ import annotations

import ctypes
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from functools import partial
from pathlib import Path
from typing import Any, TypeVar

import pytest

from pycmore.live._screens import _click_point, _item_screen
from pycmore.live._win32 import ROLE_LISTITEM, WM_NULL, NoAnswer, Win32System

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="needs Windows")

T = TypeVar("T")
ROWS = 30
HOST = Path(__file__).with_name("list_view_host.py")
#: The seconds that one helper has for the whole test.
LIMIT = 30.0


class Helper:
    """A helper process and the lines that it prints.

    `line` fails with one text if the process ended, and with another if it runs but prints
    nothing before the limit.
    """

    def __init__(self, *args: str, limit: float = LIMIT) -> None:
        self.limit = limit
        self.deadline = time.monotonic() + limit
        self.errors = tempfile.TemporaryFile()
        self.process = subprocess.Popen(
            [sys.executable, *args], stdout=subprocess.PIPE, stderr=self.errors, text=True
        )
        self.lines: queue.Queue[str | None] = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        assert self.process.stdout is not None
        for text in self.process.stdout:
            self.lines.put(text)
        self.lines.put(None)

    def line(self, expected: str, state: Callable[[], str] = lambda: "") -> str:
        """Return the next line. *expected* names it in the text of a failure, and *state*
        returns a sentence about a helper that runs but prints nothing."""
        try:
            text = self.lines.get(timeout=max(0.0, self.deadline - time.monotonic()))
        except queue.Empty:
            pytest.fail(
                f"The helper runs, but it did not print {expected} within {self.limit:g} s of "
                f"its start. {state()}".rstrip()
            )
        if text is None:
            code = self.process.wait(10)
            self.errors.seek(0)
            errors = self.errors.read().decode(errors="replace").strip()
            pytest.fail(
                f"The helper ended with exit code {code} before it printed {expected}. Its error "
                f"output: {errors or 'none'}"
            )
        return text

    def stop(self) -> None:
        self.process.kill()
        self.process.wait()
        self.errors.close()


@pytest.fixture(scope="module")
def desktop() -> Iterator[tuple[str, int]]:
    """The name and the handle of the desktop that every test of this module uses. No one sees it."""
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
    host = Helper(str(HOST), name, view, str(ROWS))
    box: dict[str, Any] = {}

    def check() -> None:
        try:
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            user32.SetThreadDesktop.argtypes = [ctypes.c_void_p]
            assert user32.SetThreadDesktop(handle)
            hwnd = int(host.line("the handle of its list view"))
            system = Win32System()

            def state() -> str:
                if system._send(hwnd, WM_NULL) is None:  # noqa: SLF001
                    return "Its list view does not answer messages, so its thread is stuck."
                return "Its list view answers messages."

            def read(get: Callable[[], T | None], name: str) -> T:
                try:
                    value = get()
                except NoAnswer:
                    value = None
                if value is None:
                    pytest.fail(f"pycmore could not read {name}. {state()}")
                return value

            items = read(lambda: system.list_items(hwnd), "the items")
            assert [i.role for i in items] == [ROLE_LISTITEM] * ROWS
            assert [i.name for i in items] == [f"{n} - S{n}" for n in range(1, ROWS + 1)]
            for index in (0, 7, ROWS - 1, 3):
                system.scroll_to_item(hwnd, index)
                item = read(partial(system.list_item, hwnd, index), f"item {index}")
                assert _item_screen(item) is not None
                find = partial(_click_point, system, hwnd, index, item)
                point = read(find, f"a point on item {index} at {item.rect}")
                system.post_double_click(hwnd, *point)
                clicked = int(host.line(f"the double-click on item {index}", state))
                if clicked != index:
                    pytest.fail(
                        f"The double-click at {point} arrived, but on item {clicked} and not on "
                        f"item {index} at {item.rect}. The number -1 means no item."
                    )
                if view == "icon":  # The picture has an empty margin around it.
                    left, top = item.rect[:2]
                    assert system.list_item_at(hwnd, left + 8, point[1]) is None, (left, top)
        except BaseException as err:  # The test thread raises it.
            box["error"] = err

    thread = threading.Thread(target=check, daemon=True)
    thread.start()
    thread.join(LIMIT + 10)
    stuck = thread.is_alive()
    host.stop()
    thread.join(5)
    if stuck:
        pytest.fail("A call from the test to the list view did not return.")
    if "error" in box:
        raise box["error"]


def test_a_helper_that_ended_fails_with_its_exit_code_and_errors() -> None:
    helper = Helper("-c", "import sys; sys.exit('no desktop')")
    try:
        with pytest.raises(pytest.fail.Exception, match="ended with exit code 1.*no desktop"):
            helper.line("the double-click on item 0")
    finally:
        helper.stop()


def test_a_helper_that_prints_nothing_fails_with_its_state() -> None:
    helper = Helper("-c", "import time; time.sleep(60)", limit=1)
    try:
        with pytest.raises(pytest.fail.Exception, match="The helper runs, but .* It is stuck."):
            helper.line("the double-click on item 0", lambda: "It is stuck.")
    finally:
        helper.stop()
