"""Show one screen of the open project after another, save a picture of each, and go back.

C-more has one canvas, and it shows the active screen only. So pycmore switches to each screen
before it saves the picture. This module sends EA-PGM nothing but these four:

- WM_MDIACTIVATE to the MDI client, for a screen window that the MDI client holds.
- LVM_ENSUREVISIBLE to the Screen List, for an item that MSAA lists.
- A posted double-click to the Screen List, at a point where the list finds that item.
- WM_CLOSE to a screen window that appeared after pycmore double-clicked its item.

This module checks that C-more is not busy before each of them, and a tooltip does not count as
busy. It never moves the mouse and never sets the foreground window.

A read has three results. It returns a value, or it raises `WindowGone`, or it raises `NoAnswer`
because C-more does not answer. So no code can take the silence for a closed window or an empty list.
`_Camera` repeats a read without an answer until C-more answers or the time limit of the step ends.

Each step has the same time limit, and no other limit cuts it short. So if pycmore says that C-more
did not do something within that time, C-more had all of it. A run has a limited number of steps, so
it ends. `ScreenTimes` says how long that can take.
"""

from __future__ import annotations

import hashlib
import math
import re
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from typing import TypeVar

from ._cmore import (
    IGNORED_CLASSES,
    TITLE,
    Shot,
    Target,
    canvas_in,
    database_reasons,
    is_main,
    mdi_windows,
    reasons_in,
    save_capture,
)
from ._screenshot import is_blank
from ._win32 import (
    ROLE_LISTITEM,
    Capture,
    Control,
    ListItem,
    NoAnswer,
    System,
    Window,
    WindowGone,
)

SCREEN_LIST_TITLE = "Screen List"
_SCREEN = re.compile(r"#(\d+) ?(.*)", re.DOTALL)
_ITEM = re.compile(r"(\d+) - ?(.*)", re.DOTALL)
_NOT_IN_FILE_NAMES = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
#: How far from the left edge of an item pycmore tries to double-click, in pixels, if the list
#: does not find the item in the middle of its rectangle.
_CLICK_INSETS = (8, 24)

T = TypeVar("T")


class ScreensError(RuntimeError):
    """Raised when pycmore does not save every screen that it was asked for, or cannot go back.

    *code* is "busy", "minimized", "no_screen_list", "unknown_screen", "file", "stopped",
    "screens_changed", "not_restored" or "interrupted". *details* lists more lines for the user.
    *saved* holds each picture that pycmore saved before the error. *restored* is False if C-more
    is not as it was at the start, or if pycmore cannot tell.
    """

    def __init__(self, code: str, message: str, details: list[str] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.details = details or []
        self.saved: list[ScreenShot] = []
        self.restored = True


class _OutOfTime(ScreensError):
    """Raised when the time limit of a step ended and C-more had left a read without an answer."""

    def __init__(self) -> None:
        super().__init__("stopped", "C-more did not answer in time, so pycmore stopped.")


class _ListChanged(ScreensError):
    """Raised when the Screen List is no longer as pycmore read it."""

    def __init__(self, screen: Screen) -> None:
        super().__init__(
            "stopped", f"C-more's Screen List changed before pycmore opened screen {screen}."
        )


class _Closed(ScreensError):
    """Raised when C-more's main window is gone."""

    def __init__(self) -> None:
        super().__init__("stopped", "C-more's main window is gone, so pycmore stopped.")


@dataclass(frozen=True)
class Screen:
    """A screen of the project: its number and its name."""

    number: int
    name: str

    def __str__(self) -> str:
        return f"#{self.number} {self.name}".rstrip()


@dataclass(frozen=True)
class ScreenShot:
    """A picture that pycmore saved, and the screen that it shows. *same_as* is the screen
    whose earlier picture is the same, or None."""

    screen: Screen
    shot: Shot
    same_as: Screen | None = None


@dataclass
class ScreenTimes:
    """How long pycmore waits, in seconds.

    `step_timeout` limits each step: the wait until C-more is ready for a message, the wait until
    pycmore sees the effect of the message, and the wait for a picture. A silence of C-more counts
    towards it. If every step takes 20 seconds, these are the limits of a run that starts with N open
    screens:

    - Read what C-more shows at the start: 40 seconds.
    - Show one screen, save its picture and close it again: 200 seconds plus 40 for each of the N.
    - Put C-more back, with `_TRIES` tries: 480 seconds plus 120 for each of the N.

    One read can run some seconds past the end of its step.

    C-more may be busy for `grace` before pycmore stops. A picture counts as painted once it has
    not changed for `settle`. A picture that has one color, or that is the same as an earlier
    picture of the run, must stay so for `doubt`. If C-more stops answering, these three start
    again.
    """

    step_timeout: float = 20.0
    grace: float = 3.0
    settle: float = 0.3
    doubt: float = 2.0
    poll: float = 0.1


def file_name(screen: Screen) -> str:
    """Return the file name of the picture of *screen*: ``<number> - <name>.png``.

    Each character that Windows refuses in a file name becomes ``_``.
    """
    return f"{screen.number} - {_NOT_IN_FILE_NAMES.sub('_', screen.name)}.png"


def _screen_of(title: str | None, project: str) -> Screen | None:
    """Return the screen that the title of a screen window names, or None if it names none."""
    prefix = f"{project} - "
    if title is None or not title.startswith(prefix):
        return None
    match = _SCREEN.fullmatch(title[len(prefix) :])
    return Screen(int(match[1]), match[2].strip()) if match else None


@dataclass(frozen=True)
class _ScreenList:
    """The Screen List of the Navigation panel, with the index of each screen's item."""

    hwnd: int
    index: dict[Screen, int]

    def find(self, number: int) -> Screen | None:
        return next((s for s in self.index if s.number == number), None)


@dataclass(frozen=True)
class _Frame:
    """A screen window. *screen* is the screen that its title names, or None if it names none."""

    hwnd: int
    title: str
    screen: Screen | None


@dataclass(frozen=True)
class _View:
    """The MDI client, the screen windows in it with the topmost first, and the canvas in the
    topmost one."""

    client: int
    frames: list[_Frame]
    canvas: Control | None


@dataclass(frozen=True)
class _Picture:
    """A picture of a screen that C-more has painted, and the title of the screen's window."""

    capture: Capture
    title: str
    same_as: Screen | None


@dataclass
class _Opening:
    """A double-click that pycmore posted to open a screen.

    `seen` is True once the screen had a window. `closing` is the handle of the window that
    pycmore sent WM_CLOSE to.
    """

    seen: bool = False
    closing: int | None = None


#: C-more 9.03 remembers the last 12 screens that it showed, also those that are closed again. To
#: show another one, it forgets the one that it showed longest ago, and closes its window without
#: a message. tests/test_cli_screens_live.py checks this.
MAX_WINDOWS = 12

#: How many times pycmore tries to put C-more back if C-more does not answer in time.
_TRIES = 3


def _item_screen(item: ListItem | None) -> Screen | None:
    if item is None or item.role != ROLE_LISTITEM:
        return None
    match = _ITEM.fullmatch(item.name or "")
    return Screen(int(match[1]), match[2].strip()) if match else None


def _click_point(system: System, hwnd: int, index: int, item: ListItem) -> tuple[int, int] | None:
    """Return a point, in screen coordinates, where the Screen List *hwnd* finds the item at
    *index*, or None.

    The point is in the part of the item's rectangle that the list shows. The rectangle can hold
    empty space. In a thumbnail view, the space is around the picture, and the middle is on the
    item. In a view with one item per row, the space is to the right of the text, and the left end
    is on the item. pycmore asks the list whether a point is on the item.
    """
    area = system.client_area(hwnd)
    if area is None:
        return None
    left, top = max(item.rect[0], area[0]), max(item.rect[1], area[1])
    right, bottom = min(item.rect[2], area[2]), min(item.rect[3], area[3])
    if left >= right or top >= bottom:
        return None
    y = (top + bottom) // 2
    for x in ((left + right) // 2, *(left + inset for inset in _CLICK_INSETS)):
        if x < right and system.list_item_at(hwnd, x, y) == index:
            return x, y
    return None


class _Reader:
    """Reads the windows of one EA-PGM. Each method reads once.

    It raises NoAnswer if C-more does not answer. If C-more's main window is gone, it can raise
    WindowGone or find nothing, so `_Camera` checks that window after each read.
    """

    def __init__(self, system: System, target: Target) -> None:
        self.system = system
        self.target = target
        self.main = target.main.hwnd
        self.project = target.project or ""

    def _windows(self) -> list[Window]:
        windows = self.system.windows(self.target.pid)
        for window in windows:
            if window.title is None and window.cls not in IGNORED_CLASSES:
                raise NoAnswer(window.hwnd)
        return windows

    def blocked(self) -> list[str]:
        """Return each reason why C-more is busy that its windows show, without tooltips."""
        return reasons_in(self._windows(), self.target, tooltips=False)

    def busy(self) -> list[str]:
        """Return each reason why C-more is busy."""
        return self.blocked() + database_reasons(self.system, self.target)

    def view(self) -> _View:
        controls = self.system.controls(self.main)
        client, windows = mdi_windows(controls)
        frames, canvas = [], None
        for window in windows:
            try:
                title = self.system.text(window.hwnd)
            except WindowGone:  # C-more closed it after it had listed its windows.
                continue
            if not frames:
                canvas = canvas_in(controls, window)
            frames.append(_Frame(window.hwnd, title, _screen_of(title, self.project)))
        return _View(client, frames, canvas)

    def titled(self) -> Screen | None:
        for window in self._windows():
            match = TITLE.match(window.title or "") if is_main(window) else None
            if match and window.hwnd == self.main and match["project"] == self.project:
                return _screen_of(f"{self.project} - {match['screen']}", self.project)
        return None

    def list_window(self) -> int | None:
        found = []
        for control in self.system.controls(self.main):
            if control.visible and control.cls.casefold() == "syslistview32":
                # The panel around the list has the title, and the list has none.
                try:
                    if self.system.text(control.parent) == SCREEN_LIST_TITLE:
                        found.append(control.hwnd)
                except WindowGone:
                    continue
        return found[0] if len(found) == 1 else None


class _Camera:
    """Shows screens of one EA-PGM and takes their pictures. `go_back` undoes the changes.

    `_step` gives the block of a `with` statement a time limit, also if C-more keeps going silent. A
    step never runs inside another one, so nothing cuts it short.
    """

    def __init__(
        self,
        system: System,
        target: Target,
        times: ScreenTimes,
        clock: Callable[[], float],
        sleep: Callable[[float], None],
    ) -> None:
        self.system = system
        self.target = target
        self.reader = _Reader(system, target)
        self.times = times
        self.clock = clock
        self.sleep = sleep
        #: The time on the clock when the step ends.
        self.end = math.inf
        #: Whether C-more left the last read without an answer, and how many times it stopped
        #: answering.
        self.silent = False
        self.silences = 0
        with self._step():
            self._check_start()
            view = self.view()
        first = view.frames[0].screen if view.frames else None
        if first is None:
            raise ScreensError("stopped", f"{target.describe()} shows no screen.")
        self.first: Screen = first
        #: The screen windows at the start, the topmost first.
        self.original = view.frames
        #: The screens whose item pycmore double-clicked. A screen leaves this dict only when
        #: pycmore has seen that its window is gone.
        self.opened: dict[Screen, _Opening] = {}
        #: Whether pycmore asked C-more to show another screen.
        self.switched = False
        #: How many screens pycmore can open before C-more closes a window to make room.
        self.room = 0
        #: The screen that pycmore asked C-more to switch to, until pycmore has seen the switch.
        self.switching: Screen | None = None
        #: The switches that C-more did not make in time.
        self.missed: list[Screen] = []
        #: The screen whose picture pycmore read last, if pycmore asked for no change since.
        self.steady: Screen | None = None
        #: The screen of each picture that the canvas has held, by the picture's hash.
        self.seen: dict[str, Screen] = {}

    def _check_start(self) -> None:
        """Raise ScreensError if C-more is busy or minimized."""
        if reasons := self._ask(self.reader.busy):
            raise ScreensError(
                "busy",
                "C-more is busy, so pycmore saved nothing. Finish or close what is open in "
                "C-more, then run the command again.",
                reasons,
            )
        if self.system.minimized(self.reader.main):
            raise ScreensError(
                "minimized",
                "C-more is minimized, so pycmore cannot switch its screens. Restore its window, "
                "then run the command again. The window may stay behind other windows.",
            )

    # ------------------------------------------------------------------ reading

    @contextmanager
    def _step(self) -> Generator[None, None, None]:
        """End the waits of the `with` block after `step_timeout`."""
        self.end = self.clock() + self.times.step_timeout
        try:
            yield
        finally:
            self.end = math.inf

    def _ask(self, read: Callable[[], T]) -> T:
        """Return the result of *read*. Repeat it while C-more does not answer.

        A read outside a step is a step of its own. Raise _OutOfTime when the step ends. Raise
        _Closed if C-more's main window is gone. If another window is gone, raise WindowGone.
        """
        end = min(self.end, self.clock() + self.times.step_timeout)
        waited = False
        while True:
            try:
                result = read()
            except WindowGone:
                if self.system.exists(self.reader.main):
                    raise
                raise _Closed from None
            except NoAnswer:
                self.silences += not waited
                self.silent = waited = True
                if self.clock() >= end:
                    raise _OutOfTime from None
                self.sleep(self.times.poll)
            else:
                self.silent = False
                if not self.system.exists(self.reader.main):
                    raise _Closed
                return result

    def view(self) -> _View:
        return self._ask(self.reader.view)

    def titled(self) -> Screen | None:
        """Return the screen that the main window's title names, or None if the title names
        another project or no screen."""
        return self._ask(self.reader.titled)

    def showing(self, screen: Screen) -> tuple[_Frame, Control] | None:
        """Return the screen window and the canvas if C-more shows *screen*, or None.

        The main window's title and the title of the topmost screen window must both name
        *screen*, and the canvas must be inside that window.
        """
        if self.titled() != screen:
            return None
        view = self.view()
        if not view.frames or view.frames[0].screen != screen or view.canvas is None:
            return None
        return view.frames[0], view.canvas

    def list_window(self) -> int | None:
        """Return the handle of the Screen List, or None if the Navigation panel does not show
        it."""
        return self._ask(self.reader.list_window)

    def screen_list(self) -> _ScreenList | None:
        """Return the Screen List and its items, or None if the Navigation panel does not show
        it."""
        with self._step():
            while True:
                hwnd = self.list_window()
                if hwnd is None:
                    return None
                try:
                    items = self._ask(partial(self.system.list_items, hwnd))
                    break
                except WindowGone:  # Look for the list again.
                    if self.clock() >= self.end:
                        return None
                    self.sleep(self.times.poll)
        if not items:
            raise ScreensError(
                "no_screen_list",
                "pycmore could not read the screens in C-more's Screen List. Check that the list "
                "shows them, then run the command again.",
            )
        index: dict[Screen, int] = {}
        for position, item in enumerate(items):
            screen = _item_screen(item)
            if screen is None:
                raise ScreensError(
                    "stopped",
                    f"C-more's Screen List holds the item {item.name!r}, which pycmore cannot "
                    "read as a screen.",
                )
            index[screen] = position
        return _ScreenList(hwnd, index)

    # ------------------------------------------------------------------ waiting

    def _ready(self, read: Callable[[], T]) -> T:
        """Wait until C-more answers and is not busy, and return the result of *read*.

        If C-more stopped answering during the checks or during *read*, start again, because it
        can be busy or show something else after that. So pycmore can send a message right after
        this method. Raise ScreensError if C-more stays busy for `grace`.
        """
        with self._step():
            busy_since: float | None = None
            while True:
                silences = self.silences
                reasons = self._ask(self.reader.busy)
                if reasons:
                    now = self.clock()
                    if busy_since is None or self.silences != silences:
                        busy_since = now
                    if now >= min(busy_since + self.times.grace, self.end):
                        raise ScreensError(
                            "stopped", "C-more became busy, so pycmore stopped.", reasons
                        )
                else:
                    busy_since = None
                    result = read()
                    if self.silences == silences:
                        return result
                    if self.clock() >= self.end:
                        raise _OutOfTime
                self.sleep(self.times.poll)

    def _poll(self, done: Callable[[], T | None], problem: str) -> T | None:
        """Return the first result of *done* that is not None, or None when the step ends.

        Raise ScreensError, with *problem* in its message, if C-more shows a dialog for `grace`.
        """
        with self._step():
            blocked_since: float | None = None
            while True:
                silences = self.silences
                reasons = self._ask(self.reader.blocked)
                now = self.clock()
                if reasons:
                    if blocked_since is None or self.silences != silences:
                        blocked_since = now
                    if now >= blocked_since + self.times.grace:
                        raise ScreensError(
                            "stopped",
                            f"{problem}. C-more shows a window that pycmore did not expect. Read "
                            "it in C-more.",
                            reasons,
                        )
                else:
                    blocked_since = None
                    result = done()
                    if result is not None:
                        return result
                if self.clock() >= self.end:
                    return None
                self.sleep(self.times.poll)

    def _wait(self, done: Callable[[], T | None], problem: str) -> T:
        """Return the first result of *done* that is not None. Raise ScreensError with *problem*
        when the step ends, or if C-more shows a dialog."""
        result = self._poll(done, problem)
        if result is None:
            raise ScreensError("stopped", f"{problem} within {self.times.step_timeout:g} seconds.")
        return result

    # ------------------------------------------------------------------ steps

    def _activate(self, frame: _Frame, *, again: bool = False) -> None:
        """Make the screen window *frame* the active one.

        If it is active, send nothing, because pycmore could not see when C-more has acted on
        the message. With *again*, send the message also then.
        """
        screen = frame.screen
        if screen is None:
            raise ScreensError(
                "stopped", f"C-more's window {frame.title!r} does not name a screen of the project."
            )

        def look() -> tuple[int, bool]:
            view = self.view()
            if frame.hwnd not in {f.hwnd for f in view.frames}:
                raise ScreensError("stopped", f"The window of screen {screen} is gone.")
            return view.client, self.showing(screen) is not None

        client, active = self._ready(look)
        if active and not again:
            return
        self.steady = None
        self.switched = True
        self.switching = screen
        self.system.activate_mdi_child(client, frame.hwnd)
        self._wait(lambda: self.showing(screen), f"C-more did not switch to screen {screen}")
        self.switching = None

    def _find(self, screen: Screen, listed: _ScreenList) -> tuple[int, int]:
        """Return the point to double-click, or raise ScreensError if pycmore must not open
        *screen*.

        The list can have changed since pycmore read it. So find it and read the item again.
        """
        index = listed.index[screen]
        try:
            item = None
            if self.list_window() == listed.hwnd:
                item = self._ask(lambda: self.system.list_item(listed.hwnd, index))
            if item is None or _item_screen(item) != screen:
                raise _ListChanged(screen)
            point = self._ask(partial(_click_point, self.system, listed.hwnd, index, item))
        except WindowGone:
            raise _ListChanged(screen) from None
        if point is None:
            raise ScreensError(
                "stopped",
                f"pycmore found no place to double-click screen {screen} in C-more's Screen "
                "List. Make the Navigation panel larger.",
            )
        self._check_unchanged(screen, self.view().frames)
        return point

    def _open(self, screen: Screen, listed: _ScreenList) -> None:
        """Open *screen* with a double-click on its item in the Screen List."""
        self._ready(lambda: None)
        self.system.scroll_to_item(listed.hwnd, listed.index[screen])
        point = self._ready(lambda: self._find(screen, listed))
        if self.room <= 0:
            raise ScreensError(
                "stopped",
                f"pycmore did not open screen {screen}, because C-more could close another one.",
            )
        self.steady = None
        self.switched = True
        opening = self.opened[screen] = _Opening()
        self.room -= 1
        try:
            self.system.post_double_click(listed.hwnd, *point)
        except OSError:
            if self.system.exists(listed.hwnd):
                raise
            del self.opened[screen]  # No window got the double-click.
            raise _ListChanged(screen) from None
        self._wait(lambda: self.showing(screen), f"C-more did not open screen {screen}")
        opening.seen = True
        if lost := self._lost(self.view().frames):
            raise ScreensError("stopped", f"C-more opened screen {screen}. {lost[0]}")

    def _lost(self, frames: list[_Frame]) -> list[str]:
        """Return each screen window of the start that is not in *frames* or shows another screen,
        one line each."""
        now = {f.hwnd: f.title for f in frames}
        return [
            f"C-more does not show the window {f.title!r}, which was open at the start. Open the "
            "screen again in C-more."
            for f in self.original
            if now.get(f.hwnd) != f.title
        ]

    def _check_unchanged(self, screen: Screen, frames: list[_Frame]) -> None:
        """Raise ScreensError if *frames*, the open windows, are not those of the start and those that
        pycmore opened. Then `room` can be wrong, and C-more could close a window if pycmore
        opened *screen*."""
        known = {f.hwnd for f in self.original}
        added = [f for f in frames if f.hwnd not in known and f.screen not in self.opened]
        if added or self._lost(frames):
            raise ScreensError(
                "screens_changed",
                "The screens that are open in C-more changed during the run, so pycmore did not "
                f"open screen {screen}. Run the command again, and do not work in C-more while it "
                "runs.",
            )

    def _make_room(self, frames: list[_Frame]) -> None:
        """Make sure that C-more closes none of *frames*, the open windows, when pycmore opens a
        screen.

        C-more closes the window of the screen that it showed longest ago (see `MAX_WINDOWS`).
        So pycmore switches to each open window, from the bottom one to the top one, which keeps
        their order. It does so again once C-more has shown as many others as it can remember.
        """
        # C-more shows the top window again after each close, so a single window is safe.
        if len(frames) > 1:
            if self.room > 0:
                return
            for frame in reversed(frames):
                self._activate(frame)
        self.room = MAX_WINDOWS - len(frames)

    def show(self, screen: Screen, listed: _ScreenList | None) -> None:
        """Switch to *screen*. Open it if it has no window."""
        with self._step():
            if self.showing(screen):
                return
            active, frames = self.titled(), self.view().frames
        frame = next((f for f in frames if f.screen == screen), None)
        if frame is None:
            if listed is None:
                raise ScreensError("stopped", f"The window of screen {screen} is gone.")
            self._check_unchanged(screen, frames)
            self._make_room(frames)
        if active is not None and self.steady != active:
            # The picture of the next screen must differ from this one, or pycmore waits longer.
            self.picture(active)
        if frame is not None:
            self._activate(frame)
        elif listed is not None:
            self._open(screen, listed)

    def _capture(self, hwnd: int) -> Capture | None:
        """Return the picture of the canvas *hwnd*, or None if there is none yet or C-more has
        closed that window. It can have made another canvas."""
        try:
            return self._ask(lambda: self.system.capture(hwnd))
        except WindowGone:
            return None

    def picture(self, screen: Screen) -> _Picture:
        """Return the picture of *screen*, which C-more shows, once C-more has painted it."""
        with self._step():
            last: Capture | None = None
            since = 0.0
            before = silences = self.silences
            while True:
                shown = self.showing(screen)
                capture = self._capture(shown[1].hwnd) if shown else None
                # C-more can have switched to another screen during the capture.
                if shown and not self.showing(screen):
                    shown = None
                now = self.clock()
                if (
                    shown is None
                    or capture is None
                    or capture != last
                    or self.silences != silences  # C-more does not paint while it is silent.
                ):
                    last, since, silences = (capture if shown else None), now, self.silences
                else:
                    digest = _digest(capture)
                    same = self.seen.get(digest, screen)
                    doubtful = same != screen or is_blank(capture)
                    if now - since >= (self.times.doubt if doubtful else self.times.settle):
                        self.seen.setdefault(digest, screen)
                        self.steady = screen
                        return _Picture(capture, shown[0].title, same if same != screen else None)
                if now >= self.end:
                    if self.silences != before:
                        raise _OutOfTime
                    raise ScreensError(
                        "stopped",
                        f"Within {self.times.step_timeout:g} seconds, pycmore got no picture of "
                        f"screen {screen} that stayed the same."
                        if shown
                        else f"C-more stopped showing screen {screen} before pycmore had its "
                        "picture.",
                    )
                self.sleep(self.times.poll)

    def _opened_window(self, screen: Screen) -> _Frame | None:
        """Return the window of *screen* if it was not open at the start, or None."""
        known = {f.hwnd for f in self.original}
        frames = self.view().frames
        return next((f for f in frames if f.hwnd not in known and f.screen == screen), None)

    def close(self, screen: Screen) -> None:
        """Close the window of *screen*, whose item pycmore double-clicked.

        If C-more has not opened the window yet, wait for it. *screen* stays in `opened` if no
        window appeared.
        """
        opening = self.opened[screen]
        if not opening.seen:
            problem = f"C-more did not open screen {screen}"
            if self._poll(lambda: self._opened_window(screen), problem) is None:
                return
            opening.seen = True
        if opening.closing is None:
            frame = self._ready(lambda: self._opened_window(screen))
            if frame is not None:
                self.steady = None
                # First, so that Ctrl+C cannot lead to a second WM_CLOSE.
                opening.closing = frame.hwnd
                try:
                    self.system.post_close(frame.hwnd)
                except OSError:
                    if self.system.exists(frame.hwnd):
                        raise
        self._wait(
            lambda: all(f.hwnd != opening.closing for f in self.view().frames) or None,
            f"C-more did not close screen {screen}",
        )
        del self.opened[screen]
        self._wait(
            self._settled,
            f"C-more closed screen {screen}, but it did not show the name of the next one",
        )

    def _settled(self) -> bool | None:
        """Return True if the main window's title names the topmost screen window, else None.

        C-more activates another screen window after it has closed one.
        """
        frames = self.view().frames
        return True if self.titled() == (frames[0].screen if frames else None) else None

    # ------------------------------------------------------------------ the way back

    def go_back(self, *, interrupted: bool) -> tuple[list[str], bool]:
        """Close the screens that pycmore opened, and put the screen windows back in the order
        that they had at the start.

        Return what pycmore could not undo, one line each, and whether the user pressed Ctrl+C.
        *interrupted* tells whether the user did so before. The way back goes on after the first
        Ctrl+C and stops at the second. If C-more does not answer in time, start again, `_TRIES`
        times in all.
        """
        if self.silent and not self.switched:
            return [], interrupted  # pycmore changed nothing, so there is nothing to wait for.
        tries = 0
        while tries < _TRIES:
            try:
                return self._undo() + self._left(), interrupted
            except _OutOfTime:
                tries += 1
            except _Closed:
                break
            except KeyboardInterrupt:
                if interrupted:
                    stopped = "You stopped pycmore before it had put C-more back as it was."
                    self.times = replace(self.times, step_timeout=0)  # Read once, and do not wait.
                    try:
                        return [stopped, *self._left()], True
                    except (_OutOfTime, _Closed):
                        return [stopped, *self._unknown()], True
                interrupted = True
        return self._unknown(), interrupted

    def _undo(self) -> list[str]:
        """Close the screens that pycmore opened, and restore the order. Return the problems."""
        problems: list[str] = []
        for screen in sorted(self.opened, key=lambda s: s.number):
            opening = self.opened[screen]
            try:
                self.close(screen)
            except (_OutOfTime, _Closed):
                raise
            except (ScreensError, OSError) as err:
                if screen in self.opened:
                    did = "opened" if opening.seen else "asked C-more to open"
                    problems += [f"pycmore {did} screen {screen} and could not close it: {err}"]
                else:
                    problems += [str(err)]
                problems += getattr(err, "details", [])
        try:
            self._restore_order()
        except (_OutOfTime, _Closed):
            raise
        except (ScreensError, OSError) as err:
            problems += [f"pycmore could not go back to screen {self.first}: {err}"]
            problems += getattr(err, "details", [])
        return problems

    def _restore_order(self) -> None:
        late = False
        if self.switching is not None:
            # C-more can still make a switch that pycmore asked for. Let it do so first.
            screen = self.switching
            problem = f"C-more did not switch to screen {screen}"
            late = self._poll(lambda: self.showing(screen), problem) is None
            self.switching = None
            if late:
                self.missed.append(screen)
        frames = {f.hwnd: f for f in self.view().frames}
        order = [f.hwnd for f in self.original if f.hwnd in frames]
        if not order:
            raise ScreensError("stopped", "The screens that were open at the start are gone.")
        # Each activated window goes to the top. Find how few of them pycmore must activate.
        known = [h for h in frames if h in order]
        count = 0
        while [h for h in known if h not in order[:count]] != order[count:]:
            count += 1
        # A window that the user opened during the run can be on top. After a late switch,
        # pycmore asks for the first screen again, so that C-more gets that message last.
        if late or next(iter(frames)) != order[0]:
            count = max(count, 1)
        if self.switched and len(order) > 1:
            # C-more closes the window that it showed longest ago. This puts that order back too.
            count = len(order)
        for hwnd in reversed(order[:count]):
            # C-more did not switch to a screen in `missed` before, so do not wait for it again.
            if hwnd == order[0] or frames[hwnd].screen not in self.missed:
                self._activate(frames[hwnd], again=late and hwnd == order[0])
        top = frames[order[0]].screen or self.first
        self._wait(lambda: self.showing(top), f"C-more did not switch to screen {top}")

    def _pending(self) -> list[str]:
        """Return the switches that C-more may still make, one line each."""
        switches = [*self.missed, *([self.switching] if self.switching else [])]
        return [
            f"pycmore did not see C-more switch to screen {screen}. C-more may still do so."
            for screen in dict.fromkeys(switches)
            if screen != self.first
        ]

    def _unknown(self) -> list[str]:
        """Return what `_left` returns, for a C-more that is gone or does not answer."""
        if not self.system.exists(self.reader.main):
            return [
                "C-more's main window is gone, so pycmore did not put its screens back. At the "
                f"start, it showed screen {self.first}."
            ]
        return [
            *(
                f"pycmore double-clicked screen {screen} in the Screen List. If C-more shows "
                "the screen, close it in C-more."
                for screen in self.opened
            ),
            *self._pending(),
            "C-more did not answer in time, so pycmore cannot tell what it shows. When it "
            f"answers again, look at its screens. At the start, it showed screen {self.first}.",
        ]

    def _left(self) -> list[str]:
        """Return how C-more differs from the start, and what it may still do, one line each."""
        with self._step():
            frames, titled = self.view().frames, self.titled()
        known = [f.hwnd for f in self.original]
        shown = [f.screen for f in frames if f.hwnd not in known]
        lines = [
            f"C-more has not opened screen {screen} yet, and it may still do so. If it does, "
            "close the screen in C-more."
            for screen, opening in self.opened.items()
            if not opening.seen and screen not in shown
        ]
        lines += self._pending()
        lines += [
            f"C-more shows the window {f.title!r}, which was not open at the start. Close it in "
            "C-more if you do not need it."
            for f in frames
            if f.hwnd not in known
        ]
        lines += self._lost(frames)
        still = [f.hwnd for f in frames if f.hwnd in known]
        if titled != self.first:
            lines.append(f"C-more does not show screen {self.first}, as it did at the start.")
        elif still != [h for h in known if h in still]:
            lines.append("The screen windows are not in the order that they had at the start.")
        return lines


def _digest(capture: Capture) -> str:
    return hashlib.sha256(f"{capture.width} {capture.height} ".encode() + capture.bgra).hexdigest()


def _file_error(path: Path, err: OSError) -> ScreensError:
    return ScreensError(
        "file",
        f"pycmore could not write {path}: {err.strerror or err}. Check that the folder can be "
        "written and that the file is not open in another program.",
    )


def _start(
    system: System,
    target: Target,
    times: ScreenTimes | None,
    clock: Callable[[], float],
    sleep: Callable[[float], None],
) -> _Camera:
    return _Camera(system, target, times or ScreenTimes(), clock, sleep)


def _no_list(why: str) -> ScreensError:
    return ScreensError(
        "no_screen_list",
        f"C-more does not show the Screen List, and {why}. Open the Navigation panel in C-more "
        "and choose its Screen tab, then run the command again.",
    )


def _check_windows(camera: _Camera, *, opens: bool) -> None:
    """Raise ScreensError if one of the screen windows is minimized, or if pycmore *opens* a
    screen and C-more has no room for its window."""
    if opens and len(camera.original) >= MAX_WINDOWS:
        raise ScreensError(
            "too_many_screens",
            f"{len(camera.original)} screens are open in C-more, and pycmore needs to open one "
            f"more. C-more keeps at most {MAX_WINDOWS} screens open, so it would close one of them. "
            "Close a screen in C-more, then run the command again.",
        )
    for frame in camera.original:
        if camera.system.minimized(frame.hwnd):
            raise ScreensError(
                "minimized",
                f"The window {frame.title!r} is minimized inside C-more, so pycmore did not "
                "switch screens. Restore or close that window in C-more, then run the command "
                "again.",
            )


def _take(
    camera: _Camera,
    jobs: list[tuple[Screen, Path]],
    listed: _ScreenList | None,
    full: bool,
) -> list[ScreenShot]:
    """Save a picture of each screen of *jobs* to its path, and go back to the first screen."""
    saved: list[ScreenShot] = []
    error: ScreensError | None = None
    cause: BaseException | None = None
    interrupted = False
    if any(screen != camera.first for screen, _ in jobs):
        opened = [f.screen for f in camera.original]
        _check_windows(camera, opens=any(screen not in opened for screen, _ in jobs))
    try:
        for screen, path in jobs:
            camera.show(screen, listed)
            picture = camera.picture(screen)
            same, note = picture.same_as, ""
            if same is not None:
                note = (
                    f"The picture of screen {screen} is the same as the picture of screen "
                    f"{same}. If the two screens should differ, look at them in C-more."
                )
            try:
                shot = save_capture(picture.capture, picture.title, path, full=full, note=note)
            except OSError as err:
                raise _file_error(path, err) from err
            saved.append(ScreenShot(screen, shot, same))
            if screen in camera.opened:
                camera.close(screen)
    except ScreensError as err:
        error, cause = err, err.__cause__
    except OSError as err:  # Windows refused a message to C-more.
        error = ScreensError("stopped", f"Windows could not send C-more a message: {err}")
        cause = err
    except KeyboardInterrupt:
        interrupted = True
    except BaseException as err:
        for problem in camera.go_back(interrupted=True)[0]:
            err.add_note(problem)
        raise
    problems, interrupted = camera.go_back(interrupted=interrupted)
    if error is None and interrupted:
        error = ScreensError("interrupted", "You stopped pycmore with Ctrl+C.")
    if error is None and problems:
        text = "pycmore saved the pictures, but it could not leave C-more as it was."
        if camera.silent:
            text = (
                "pycmore saved the pictures. Then C-more did not answer, so pycmore could not "
                "check that it left C-more as it was."
            )
        error = ScreensError("not_restored", text)
    if error is not None:
        error.details += problems
        error.saved = saved
        error.restored = not problems
        raise error from cause
    return saved


def save_screen(
    system: System,
    target: Target,
    number: int,
    path: Path,
    *,
    full: bool = False,
    times: ScreenTimes | None = None,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> ScreenShot:
    """Save a picture of the screen *number* of the open project to *path*.

    If the screen is not open, pycmore opens it from the Screen List and closes it again. At
    the end, C-more shows the screen that it showed at the start.

    Raises:
        ScreensError: C-more was busy, minimized or did not do what pycmore asked, the Screen
            List does not show, the project has no screen *number*, or pycmore could not write
            *path*.
    """
    camera = _start(system, target, times, clock, sleep)
    screens = [f.screen for f in camera.original if f.screen is not None]
    screen = next((s for s in screens if s.number == number), None)
    listed = None
    if screen is None:
        listed = camera.screen_list()
        if listed is None:
            raise _no_list(f"screen {number} is not open")
        screen = listed.find(number)
        if screen is None:
            raise ScreensError(
                "unknown_screen",
                f"The project has no screen {number}. It has these screens:",
                [str(s) for s in sorted(listed.index, key=lambda s: s.number)],
            )
    return _take(camera, [(screen, path)], listed, full)[0]


def save_all(
    system: System,
    target: Target,
    folder: Path,
    *,
    full: bool = False,
    times: ScreenTimes | None = None,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> list[ScreenShot]:
    """Save a picture of every screen of the open project to *folder*, and return the pictures
    by screen number. `file_name` names the files. pycmore makes *folder* if it is missing.

    Raises:
        ScreensError: For the reasons that `save_screen` lists, or because pycmore could not
            make *folder*. `saved` holds the pictures that pycmore saved.
    """
    camera = _start(system, target, times, clock, sleep)
    listed = camera.screen_list()
    if listed is None:
        raise _no_list("pycmore reads the project's screens there")
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as err:
        raise _file_error(folder, err) from err
    open_screens = [f.screen for f in camera.original if f.screen in listed.index]
    closed = sorted((s for s in listed.index if s not in open_screens), key=lambda s: s.number)
    # The open screens go last, from the bottom window to the top one. Each switch moves a
    # window to the top, so this leaves the windows in the order that they had.
    jobs = [*closed, *reversed(open_screens)]
    saved = _take(camera, [(s, folder / file_name(s)) for s in jobs], listed, full)
    return sorted(saved, key=lambda s: s.screen.number)
