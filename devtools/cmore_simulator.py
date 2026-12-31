"""Run a project in the simulator of C-more, and do what an operator does.

    with simulate(lambda s: s.open(project), hmi.screens, tags, out) as sim:
        sim.open("35 Decimal limits")
        assert not sim.type("0 to 100", "50.0")
        assert sim.value("Percent") == 0

EA-PGM 9.03 opens the project on a hidden desktop and starts its simulator, `EA-Run.exe`. That can
take a minute, so run many tests in one `simulate` block. With ``program=T4CL``, it is the simulator of
C-more Micro for an EA3-T4CL, and a test reads the same.

The simulator shows a number only as pixels, and this module does not recognize text. So the project
has marks. `marks("Percent", 0, 500)` adds a small box for each of these numbers, and C-more shows a
box only while the tag has its number. `Simulator.value` looks which box shows.

`AGENTS.md` has the rules for the simulators. `simulator_programs` has everything that is special to one
of them.
"""

from __future__ import annotations

import os
import time
import zlib
from collections.abc import Callable, Generator, Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from unittest.mock import patch

import cmore_desktop as cd
import cmore_runner as cr
import ea9_neighbor
import ea9_state
import micro_copy
import micro_state
from simulator_programs import CM5, Color, Point, Program

from pycmore.ea9._draw import PALETTE
from pycmore.ea9._schema import LanguageText
from pycmore.ea9.micro import read_micro
from pycmore.ea9.objects import Screen, StyledObject
from pycmore.screens import box, when
from pycmore.tags import Tag, read_tags_csv

Part = tuple[float, float]

WM_MOUSEMOVE, WM_LBUTTONDOWN, WM_LBUTTONUP = 0x200, 0x201, 0x202
MK_LBUTTON = 1

MARK = "Mark"
MARK_COLOR = 56  # A bright pink, which no theme uses.
MARK_SIZE = 12
WHITE = (255, 255, 255)


class SimulatorError(RuntimeError):
    """Raised when the simulator does not do what the test asked for, such as show a screen."""


def marks(tag: str, *values: float) -> None:
    """Add a box for each of *values* to the open `row` or `column` of a screen.

    C-more shows a box only while *tag* has its number. For a Discrete tag, the numbers are 0 and 1.
    """
    for number in values:
        box(
            name=f"{MARK} {tag} {number}",
            width=MARK_SIZE,
            height=MARK_SIZE,
            visible=when(tag, "==", number),
            settings={"on_color": MARK_COLOR},
        )


def color(number: int) -> Color:
    """Return the red, green and blue of color *number* of C-more's palette."""
    return tuple(bytes.fromhex(PALETTE[number]))


class Picture:
    """The pixels of a PNG that `Desktop.screenshot` wrote. A point counts from *origin*."""

    def __init__(self, data: bytes, origin: Point = (0, 0)) -> None:
        # `Desktop.screenshot` writes 8-bit RGB with one IDAT chunk and no filter.
        self._stride = 1 + 3 * int.from_bytes(data[16:20], "big")
        start = data.index(b"IDAT")
        size = int.from_bytes(data[start - 4 : start], "big")
        self.rows = zlib.decompress(data[start + 4 : start + 4 + size])
        self._origin = origin

    def at(self, x: int, y: int) -> Color:
        """Return the red, green and blue of a point."""
        return tuple(self.row(x, y, 1))

    def row(self, x: int, y: int, width: int) -> bytes:
        """Return three bytes for each of the *width* points from (*x*, *y*) to the right."""
        start = (y + self._origin[1]) * self._stride + 1 + 3 * (x + self._origin[0])
        return self.rows[start : start + 3 * width]


class SimulatorDesktop(cd.Win32Desktop):
    """The desktop of the runner, which can also send mouse messages to the simulator."""

    def simulators(self, exe: str) -> set[int]:
        """Return the pid of each *exe* that the session of this desktop started."""
        running, _ = self._child_processes()
        return {pid for pid, name in running.items() if name.casefold() == exe.casefold()}

    def mouse(self, exe: str, hwnd: int, message: int, at: Point, *, held: bool = False) -> None:
        """Post the mouse *message* to *hwnd*, a window of an *exe* that this session started.

        Raise ForeignWindowError for any other window, and send nothing.
        """
        if (pid := self.window_pid(hwnd)) is None or pid not in self.simulators(exe):
            owner = f"it belongs to process {pid}, which is no {exe} of this session."
            raise cd.ForeignWindowError(f"Sent no mouse message to {hwnd:#x}: {owner}")
        self._post_mouse(hwnd, message, MK_LBUTTON if held else 0, at)

    @cd._on_desktop_thread
    def _post_mouse(self, hwnd: int, message: int, buttons: int, at: Point) -> None:
        point = (at[1] & 0xFFFF) << 16 | at[0] & 0xFFFF
        if not self._api.user32.PostMessageW(hwnd, message, buttons, point):
            raise self._api.error()


@dataclass(frozen=True)
class Window:
    """A popup window: the *number* of the screen in it, and the point where that screen starts."""

    number: int
    x: int
    y: int


class Simulator:
    """The simulator while it runs a project. `simulate` makes it."""

    def __init__(
        self,
        desktop: SimulatorDesktop,
        program: Program,
        screens: Iterable[Screen],
        out: Path,
        windows: tuple[int, int],
    ) -> None:
        self.desktop, self.program, self.out = desktop, program, out
        self.screens = {s.number: s for s in sorted(screens, key=lambda s: s.number)}
        self._panel, self._list = windows

    def picture(self, name: str = "last") -> Picture:
        """Save a picture of the panel as ``name.png`` in the out folder, and return its pixels."""
        (x, y), (left, top) = self.program.origin, self.program.panel_at
        return self._shot(self._panel, name, (x + left, y + top))

    def _shot(self, hwnd: int, name: str, origin: Point) -> Picture:
        if not self.desktop.screenshot(hwnd, path := self.out / f"{name}.png"):
            raise SimulatorError("The simulator did not draw its window.")
        return Picture(path.read_bytes(), origin)

    def settle(self, timeout: float = 2.0) -> Picture:
        """Wait until the panel stops changing, or until *timeout*, and return the picture."""
        return self._still(self.picture, timeout)

    def _still(self, look: Callable[[], Picture], timeout: float) -> Picture:
        end = time.monotonic() + timeout
        last, picture = None, look()
        while time.monotonic() < end and (last is None or picture.rows != last.rows):
            time.sleep(0.15)
            last, picture = picture, look()
        return picture

    def wait(self, what: str, true: Callable[[], bool], timeout: float = 5.0) -> None:
        """Wait until *true* returns True. Raise SimulatorError with *what* if it does not."""
        end = time.monotonic() + timeout
        while not true():
            if time.monotonic() > end:
                self.picture("stopped")
                raise SimulatorError(f"{what} within {timeout:g} s. See stopped.png in {self.out}.")
            time.sleep(0.1)

    def color(self, number: int) -> Color:
        """Return the red, green and blue that the panel shows for color *number* of the palette."""
        return tuple(part & self.program.color_bits for part in color(number))

    @property
    def shown(self) -> int | None:
        """The number of the screen that the panel shows, from the Screen List."""
        x, y = self.program.first_row
        for numbers, picture in self._listed():
            for row, number in enumerate(numbers):
                if picture.at(x, y + row * self.program.row_height) == self.program.chosen:
                    return number
        return None

    def _listed(self) -> Iterator[tuple[list[int], Picture]]:
        """Yield the numbers of the screens that the Screen List shows, and a picture of the list.

        If the list has more rows than it shows, scroll it to its other end and yield again.
        """
        numbers, rows = list(self.screens), self.program.rows
        picture = self._list_picture()
        if len(numbers) <= rows or self.program.bar_ends is None:
            yield numbers[:rows], picture
            return
        first = self._is_at(picture, True)
        for end in (first, not first):
            yield numbers[-rows:] if end else numbers[:rows], self._scroll(picture, end)

    def _list_picture(self) -> Picture:
        return self._shot(self._list, "control", self.program.list_origin)

    def _is_at(self, picture: Picture, end: bool) -> bool:
        """Return whether the Screen List shows its first rows, or its last ones for *end*."""
        assert self.program.bar_ends is not None
        # The bar is a clear gray, so its color depends on the color of the row below it.
        return picture.at(*self.program.bar_ends[end]) not in (WHITE, self.program.chosen)

    def _scroll(self, picture: Picture, end: bool) -> Picture:
        """Scroll the Screen List to its first rows, or to its last ones for *end*."""
        (x, y), height = self.program.first_row, self.program.row_height
        near, far = (x, y + height), (x, y + (self.program.rows - 1) * height)
        for _ in range(8):
            if self._is_at(picture, end):
                return picture
            self._drag(self._list, *((far, near) if end else (near, far)), 6)
            # The list goes on moving after the drag, and a press on a moving list only stops it.
            picture = self._still(self._list_picture, 5)
        raise SimulatorError("The Screen List did not scroll to its end.")

    def value(self, tag: str, window: Window | None = None) -> float | None:
        """Return the number of *tag*, or None if no mark on the screen shows it."""
        found = [obj for obj in self._objects(window) if obj.name.startswith(f"{MARK} {tag} ")]
        if not found:
            raise SimulatorError(f"The screen has no marks for {tag}.")
        picture, pink = self.settle(), self.color(MARK_COLOR)
        lit = [o.name for o in found if picture.at(*self._middle(o, window)) == pink]
        if len(lit) > 1:
            raise SimulatorError(f"The marks {lit} show at the same time.")
        return float(lit[0].rpartition(" ")[2]) if lit else None

    def pixels(self, name: str) -> list[bytes]:
        """Return the rows of pixels of the object *name*.

        If two objects of the same type and size have equal pixels, they show the same value.
        """
        (rect,) = [obj.rect for obj in self._objects(None) if obj.name == name]
        picture = self.settle()
        return [picture.row(rect.x, y, rect.width) for y in range(rect.y, rect.bottom)]

    def open(self, screen: int | str) -> None:
        """Choose *screen*, a number or a title, in the Screen List, and wait until it shows.

        `Program.rows` says how many rows the list shows. *screen* must be one of the first or of the last
        ones, because this class scrolls the list only to its two ends.
        """
        numbers = [s.number for s in self.screens.values() if screen in (s.number, s.title)]
        if len(numbers) != 1:
            raise SimulatorError(f"The project has {len(numbers)} screens {screen!r}.")
        # `shown` can scroll the list, so ask it before the list scrolls to the row.
        before = self.picture().rows if self.shown != numbers[0] else None
        for listed, _ in self._listed():
            if numbers[0] in listed:
                break
        else:
            most = self.program.rows
            ends = (
                f"the first {most}"
                if self.program.bar_ends is None
                else f"the first or the last {most}"
            )
            raise SimulatorError(f"{screen!r} is not in {ends} rows of the list.")
        row, (x, y) = listed.index(numbers[0]), self.program.first_row
        with self._pressed(self._list, (x, y + row * self.program.row_height)):
            time.sleep(0.15)
        self.wait(f"The panel did not show {screen!r}", lambda: self.shown == numbers[0])
        end = time.monotonic() + self.program.lag
        while time.monotonic() < end and self.picture().rows == before:
            time.sleep(0.05)
        self.settle()

    def press(
        self,
        text: str,
        *,
        hold: float = 0.15,
        part: Part = (0.5, 0.5),
        window: Window | None = None,
    ) -> None:
        """Press the object with the text, label or name *text* for *hold* seconds.

        *part* is the place in the object. (0, 0) is its top left corner, and (1, 1) the bottom right
        one. *window* is the popup window that has the object.
        """
        self.tap(self.place(text, part, window), hold)

    def place(self, text: str, part: Part = (0.5, 0.5), window: Window | None = None) -> Point:
        """Return the point that `press` presses."""
        objects = [obj for obj in self._objects(window) if obj.PRESSABLE]
        found = [obj for obj in objects if text in _texts(obj)]
        if len(found) != 1:
            raise SimulatorError(f"The screen has {len(found)} objects {text!r} to press, not one.")
        return self._middle(found[0], window, part)

    @contextmanager
    def held(self, text: str, part: Part = (0.5, 0.5)) -> Generator[None]:
        """Hold the object with *text* during the ``with`` block. *part* is that of `press`."""
        with self._pressed(self._panel, self.place(text, part)):
            yield
        self.settle()

    def tap(self, at: Point, hold: float = 0.15) -> None:
        """Press the point *at* of the panel for *hold* seconds, and wait until nothing changes."""
        self._touch(at, hold)
        self.settle()

    def _touch(self, at: Point, hold: float, after: float = 0.2) -> None:
        with self._pressed(self._panel, at):
            time.sleep(hold)
        time.sleep(after)

    def drag(self, start: Point, end: Point, steps: int = 12) -> None:
        """Move a finger over the panel from *start* to *end*."""
        self._drag(self._panel, start, end, steps)
        self.settle()

    def _drag(self, hwnd: int, start: Point, end: Point, steps: int) -> None:
        with self._pressed(hwnd, start, end):
            for n in range(1, steps + 1):
                time.sleep(0.03)
                x, y = (a + (b - a) * n // steps for a, b in zip(start, end, strict=True))
                self._mouse(hwnd, WM_MOUSEMOVE, (x, y), held=True)

    @property
    def keypad(self) -> int | None:
        """How far to the right the keypad for numbers is, or None if the panel does not show it."""
        picture = self.settle()
        for point, right in self.program.keypads.items():
            if picture.at(*point) == self.program.keypad_color:
                return right
        return None

    def _keypad_closes(self) -> bool:
        """Return whether the keypad closes within `Program.lag`, the time that the panel can need."""
        end = time.monotonic() + self.program.lag
        while (closed := self.keypad is None) is False and time.monotonic() < end:
            time.sleep(0.05)
        return closed

    def _tap_key(self, key: str) -> None:
        if (right := self.keypad) is None:
            raise SimulatorError(f"The keypad closed before the key {key!r}.")
        x, y = self.program.keys[key]
        self.tap((x + right, y))

    def type(self, text: str, number: str, window: Window | None = None) -> bool:
        """Press the entry *text*, type *number* and press Enter. Return whether C-more took it.

        Only a floating-point tag has the key ``.``. For another tag, its press does nothing, and
        the last digits are the decimals. If C-more refuses the number, press Cancel.
        """
        self.press(text, window=window)
        if (right := self.keypad) is None:
            raise SimulatorError(f"No keypad opened for {text!r}.")
        clear = [self.program.clear] if self.program.clear else []
        for key in (*clear, *number):
            if self.program.quick_keys:
                x, y = self.program.keys[key]
                self._touch((x + right, y), 0.08, 0.08)
            else:
                self._tap_key(key)
        self._tap_key("Enter")
        if self._keypad_closes():
            return True

        def cancelled() -> bool:
            # C-more Micro takes no press for some seconds, while it shows a message about the limit.
            self._tap_key("Cancel")
            return self._keypad_closes()

        self.wait("Cancel did not close the keypad", cancelled, 15)
        return False

    def _objects(self, window: Window | None) -> Sequence[StyledObject]:
        number = self.shown if window is None else window.number
        if number is None:
            raise SimulatorError("The Screen List does not say which screen the panel shows.")
        return [obj for obj in self.screens[number].objects if isinstance(obj, StyledObject)]

    @staticmethod
    def _middle(obj: StyledObject, window: Window | None, part: Part = (0.5, 0.5)) -> Point:
        x, y = (window.x, window.y) if window else (0, 0)
        rect = obj.rect
        return x + rect.x + int(rect.width * part[0]), y + rect.y + int(rect.height * part[1])

    def _mouse(self, hwnd: int, message: int, at: Point, *, held: bool = False) -> None:
        exe = self.program.control_exe
        if hwnd == self._panel:
            exe, (left, top) = self.program.exe, self.program.panel_at
            at = at[0] + left, at[1] + top
        self.desktop.mouse(exe, hwnd, message, at, held=held)

    @contextmanager
    def _pressed(self, hwnd: int, at: Point, end: Point | None = None) -> Generator[None]:
        self._mouse(hwnd, WM_LBUTTONDOWN, at, held=True)
        try:
            yield
        finally:
            self._mouse(hwnd, WM_LBUTTONUP, end or at)


def _texts(obj: StyledObject) -> set[str]:
    """Return the name of *obj* and the texts that it shows, with a space for each line break."""
    values = [value for _, rule, value in obj.items() if isinstance(rule, LanguageText)]
    return {obj.name, *(" ".join(value.split()) for value in values if isinstance(value, str))}


def _check_tags(tags: Iterable[Tag]) -> None:
    if outside := [tag.tag_name for tag in tags if not tag.is_internal]:
        raise ValueError(f"The simulator must not talk to a PLC. Not internal: {outside}.")


def start(session: cr.Session, desktop: SimulatorDesktop, program: Program) -> tuple[int, int]:
    """Start the simulator for the open project.

    Return the window with the panel and the one with the Screen List.
    """
    session.command(program.command)
    if program.dialog is not None:
        dialog = session.settle(
            "simulate", (), target=lambda w: w.title == program.dialog and w.enabled
        )
        session.click("simulate", dialog, program.button)

    def find(exe: str, title: str) -> int | None:
        windows = (window for pid in desktop.simulators(exe) for window in desktop.windows(pid))
        return next((window.hwnd for window in windows if window.title == title), None)

    end = time.monotonic() + session.settings.timeout
    while time.monotonic() < end:
        desktop.check_processes()
        panel = find(program.exe, program.panel_title)
        control = find(program.control_exe, program.control_title)
        if control and program.list_class:
            lists = [c for c in desktop.controls(control) if c.cls == program.list_class]
            control = lists[0].hwnd if lists else None
        if panel and control:
            return panel, control
        time.sleep(0.1)
    raise SimulatorError(f"{program.exe} did not show its two windows in time.")


@contextmanager
def started_editor(
    program: Program, result: dict[str, Any], *, alone: bool = False
) -> Generator[tuple[cd.Desktop, int]]:
    """Start the editor of *program* on a hidden desktop. EA1-PGM and EA-PGM 6.80 run from a copy of their
    folder.

    For these two, put what the guard over the user's files and settings found into *result*. With *alone*,
    EA-PGM 6.80 or EA1-PGM starts only if no other run holds a slot of the C-more lock.
    """
    owner, factory, editor = "simulator", SimulatorDesktop, program.editor
    if editor == cd.CM5:
        with cd.cmore_session(owner, editor=editor, desktop_factory=factory) as started:
            yield started
        return
    micro = editor == cd.MICRO
    with (
        cd.CmoreLock(cd.default_lock_path(), owner, micro=micro, alone=alone) as lock,
        micro_state.guard(result) if micro else ea9_state.guard(result),
        micro_copy.copied_program(lock, editor=editor) as exe,
    ):
        if not micro:
            ea9_neighbor.check(lock.path.parent)
        with cd.cmore_session(
            owner, exe=exe, editor=editor, desktop_factory=factory, held=lock
        ) as started:
            yield started


def _tags_of(session: cr.Session, program: Program) -> Iterable[Tag]:
    """Return the tags of the open project, as the editor writes them to a file.

    C-more can add tags to a project when it opens it or imports a file.
    """
    if program.editor == cd.MICRO:
        session.save_as(saved := session.out / "simulated.mgp")
        return read_micro(saved).tags.values()
    kinds = cr.EA9_KINDS if program.editor == cd.EA9 else cr.KINDS
    exported = cr.export_kind(session, "tags", kinds["tags"], "simulated-tags")
    return read_tags_csv(exported).values()


@contextmanager
def simulate(
    open_project: Callable[[cr.Session], object],
    screens: Iterable[Screen],
    tags: Iterable[Tag],
    out: Path,
    *,
    program: Program = CM5,
) -> Generator[Simulator]:
    """Start C-more on a hidden desktop and run a project in the simulator.

    *open_project* gets the session and opens the project in it, such as ``lambda s: s.open(copy)``.
    *screens* are all screens of the project, also an empty one that C-more added. If one is missing,
    `Simulator.shown` can name a wrong screen, because it counts the rows of the Screen List. *tags* are
    the tags of the project. *out* is a folder for the pictures.
    """
    # Those of C-more Micro and of EA-PGM 6.80 run only from a copy.
    cd.check_command(program.command, program.editor, copied=program.editor != cd.CM5)
    _check_tags(tags)
    with (
        patch.dict(os.environ, program.environment),
        started_editor(program, {}) as (desktop, pid),
    ):
        assert isinstance(desktop, SimulatorDesktop)
        session = cr.Session(desktop, pid, out, cr.Settings(), False, program.editor)
        session.start()
        open_project(session)
        _check_tags(_tags_of(session, program))
        sim = Simulator(desktop, program, screens, out, start(session, desktop, program))
        sim.wait("The simulator showed no screen", lambda: sim.shown is not None, 30)
        sim.settle()
        yield sim
