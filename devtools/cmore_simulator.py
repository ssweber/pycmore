"""Run a project in the simulator of C-more, and do what an operator does.

    with simulate(lambda s: s.open(project), hmi.screens, tags, out) as sim:
        sim.open("35 Decimal limits")
        assert not sim.type("0 to 100", "50.0")
        assert sim.value("Percent") == 0

EA-PGM 9.03 opens the project on a hidden desktop and starts its simulator, `EA-Run.exe`. That can
take a minute, so run many tests in one `simulate` block.

The simulator shows a number only as pixels, and this module does not recognize text. So the project
has marks. `marks("Percent", 0, 500)` adds a small box for each of these numbers, and C-more shows a
box only while the tag has its number. `Simulator.value` looks which box shows.

`AGENTS.md` has the rules for the simulator. `simulator_programs.CM5` has everything that is special
to the simulator of 9.03.
"""

from __future__ import annotations

import itertools
import os
import time
import zlib
from collections.abc import Callable, Generator, Iterable, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import patch

import cmore_desktop as cd
import cmore_runner as cr
from simulator_programs import CM5, Color, Point, Program

from pycmore.ea9._draw import PALETTE
from pycmore.ea9._schema import LanguageText
from pycmore.ea9.objects import Screen, StyledObject
from pycmore.screens import box, when
from pycmore.tags import Tag, read_tags_csv

Part = tuple[float, float]

WM_MOUSEMOVE, WM_LBUTTONDOWN, WM_LBUTTONUP = 0x200, 0x201, 0x202
MK_LBUTTON = 1

MARK = "Mark"
MARK_COLOR = 56  # A bright pink, which no theme uses.
MARK_SIZE = 12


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
        self._panel, self._control = windows

    def picture(self, name: str = "last") -> Picture:
        """Save a picture of the panel as ``name.png`` in the out folder, and return its pixels."""
        return self._shot(self._panel, name)

    def _shot(self, hwnd: int, name: str) -> Picture:
        if not self.desktop.screenshot(hwnd, path := self.out / f"{name}.png"):
            raise SimulatorError("The simulator did not draw its window.")
        return Picture(path.read_bytes(), self.program.origin)

    def settle(self, timeout: float = 2.0) -> Picture:
        """Wait until the panel stops changing, or until *timeout*, and return the picture."""
        end = time.monotonic() + timeout
        last, picture = None, self.picture()
        while time.monotonic() < end and (last is None or picture.rows != last.rows):
            time.sleep(0.15)
            last, picture = picture, self.picture()
        return picture

    def wait(self, what: str, true: Callable[[], bool], timeout: float = 5.0) -> None:
        """Wait until *true* returns True. Raise SimulatorError with *what* if it does not."""
        end = time.monotonic() + timeout
        while not true():
            if time.monotonic() > end:
                self.picture("stopped")
                raise SimulatorError(f"{what} within {timeout:g} s. See stopped.png in {self.out}.")
            time.sleep(0.1)

    @property
    def shown(self) -> int | None:
        """The number of the screen that the panel shows, from the Screen List."""
        picture, (x, y) = self._shot(self._control, "control"), self.program.first_row
        for row, number in enumerate(itertools.islice(self.screens, self.program.rows)):
            if picture.at(x, y + row * self.program.row_height) == self.program.chosen:
                return number
        return None

    def value(self, tag: str, window: Window | None = None) -> float | None:
        """Return the number of *tag*, or None if no mark on the screen shows it."""
        found = [obj for obj in self._objects(window) if obj.name.startswith(f"{MARK} {tag} ")]
        if not found:
            raise SimulatorError(f"The screen has no marks for {tag}.")
        picture, pink = self.settle(), color(MARK_COLOR)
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
        """Choose *screen*, a number or a title, in the Screen List, and wait until it shows."""
        numbers = [s.number for s in self.screens.values() if screen in (s.number, s.title)]
        if len(numbers) != 1:
            raise SimulatorError(f"The project has {len(numbers)} screens {screen!r}.")
        row = list(self.screens).index(numbers[0])
        if row >= self.program.rows:
            raise SimulatorError(f"{screen!r} is below the rows that the Screen List shows.")
        x, y = self.program.first_row
        with self._pressed(self._control, (x, y + row * self.program.row_height)):
            time.sleep(0.15)
        self.wait(f"The panel did not show {screen!r}", lambda: self.shown == numbers[0])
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
    def held(self, text: str) -> Generator[None]:
        """Hold the object with *text* during the ``with`` block."""
        with self._pressed(self._panel, self.place(text)):
            yield
        self.settle()

    def tap(self, at: Point, hold: float = 0.15) -> None:
        """Press the point *at* of the panel for *hold* seconds, and wait until nothing changes."""
        with self._pressed(self._panel, at):
            time.sleep(hold)
        time.sleep(0.2)
        self.settle()

    def drag(self, start: Point, end: Point, steps: int = 12) -> None:
        """Move a finger over the panel from *start* to *end*."""
        with self._pressed(self._panel, start, end):
            for n in range(1, steps + 1):
                time.sleep(0.03)
                x, y = (a + (b - a) * n // steps for a, b in zip(start, end, strict=True))
                self._mouse(self._panel, WM_MOUSEMOVE, (x, y), held=True)
        self.settle()

    @property
    def keypad(self) -> bool:
        """Whether the panel shows its keypad for numbers."""
        return self.settle().at(*self.program.keypad) == self.program.keypad_color

    def type(self, text: str, number: str, window: Window | None = None) -> bool:
        """Press the entry *text*, type *number* and press Enter. Return whether C-more took it.

        Only a floating-point tag has the key ``.``. For another tag, its press does nothing, and
        the last digits are the decimals. If C-more refuses the number, press Cancel.
        """
        self.press(text, window=window)
        if not self.keypad:
            raise SimulatorError(f"No keypad opened for {text!r}.")
        for key in (*number, "Enter"):
            self.tap(self.program.keys[key])
        if not self.keypad:
            return True
        self.tap(self.program.keys["Cancel"])
        if self.keypad:
            raise SimulatorError("The keypad stayed open after Cancel.")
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
        self.desktop.mouse(self.program.exe, hwnd, message, at, held=held)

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
    """Start the simulator for the open project, and return its panel and its control window."""
    session.command(program.command)
    dialog = session.settle(
        "simulate", (), target=lambda w: w.title == program.dialog and w.enabled
    )
    session.click("simulate", dialog, program.button)
    end = time.monotonic() + session.settings.timeout
    while time.monotonic() < end:
        for pid in desktop.simulators(program.exe):
            found = {window.title: window.hwnd for window in desktop.windows(pid)}
            if {program.panel_title, program.control_title} <= found.keys():
                return found[program.panel_title], found[program.control_title]
        time.sleep(0.1)
    raise SimulatorError(f"{program.exe} did not show its two windows in time.")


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
    cd.check_command(program.command, program.editor)  # The user approved only some simulators.
    _check_tags(tags)
    with (
        patch.dict(os.environ, program.environment),
        cd.cmore_session("simulator", editor=program.editor, desktop_factory=SimulatorDesktop) as (
            desktop,
            pid,
        ),
    ):
        assert isinstance(desktop, SimulatorDesktop)
        session = cr.Session(desktop, pid, out, cr.Settings())
        session.start()
        open_project(session)
        # C-more can add tags to a project when it opens it or imports a file.
        exported = cr.export_kind(session, "tags", cr.KINDS["tags"], "simulated-tags")
        _check_tags(read_tags_csv(exported).values())
        sim = Simulator(desktop, program, screens, out, start(session, desktop, program))
        sim.wait("The simulator showed no screen", lambda: sim.shown is not None, 30)
        sim.settle()
        yield sim
