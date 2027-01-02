"""Tests of devtools/cmore_simulator.py that need no C-more.

`FakeSimulator` stands for the desktop. It draws the marks of the screen that it shows, and a press on
a button writes 1 to its tag.
"""

from __future__ import annotations

import sys
import time
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from pycmore.ea9._palette import PALETTE
from pycmore.live._hidden import _png
from pycmore.screens import (
    PANEL_4IN,
    PANEL_EA9_7IN,
    PLANT_LIGHT,
    Panel,
    Screen,
    button,
    numeric_display,
    row,
    volume,
)
from pycmore.tags import Device, Tag, TagDataType, write_tags_csv

DEVTOOLS = Path(__file__).resolve().parents[1] / "devtools"
sys.path.insert(0, str(DEVTOOLS))

import cmore_desktop as cd  # noqa: E402
import cmore_simulator as cs  # noqa: E402
from simulator_programs import EA9, T4CL  # noqa: E402

PANEL, CONTROL, OTHER = 1, 2, 3
TAGS = [Tag("Count", TagDataType.SIGNED_INT_16), Tag("Run", TagDataType.DISCRETE)]


@pytest.fixture(autouse=True)
def _no_real_session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep each test from the real lock, the real program folders and a real C-more."""
    monkeypatch.setattr(cd, "default_lock_path", lambda: tmp_path / "cmore.lock")
    for module, name in ((cd, "cmore_session"), (cs.micro_copy, "copied_program")):
        monkeypatch.setattr(module, name, lambda *_, **__: pytest.fail("C-more started"))


def screens() -> Any:
    with Panel(PANEL_4IN, PLANT_LIGHT, tags=TAGS) as hmi:
        with Screen(7, "Second"), row():
            cs.marks("Run", 0, 1)
        with Screen(3, "First"):
            with row():
                cs.marks("Count", 0, 500)
                button("Start\nnow", tag="Run")
                numeric_display("Start now", tag="Count")
            with row():
                button("Twice", tag="Run")
                button("Twice", tag="Run")
    return hmi.screens


class FakeSimulator:
    """A desktop with the simulator of *program* that shows the screen 3 at the start.

    A press at one of `keypad_at` opens the keypad there. Its display takes the digits, and Enter keeps the
    keypad open if *limit* is lower. A closed keypad still shows for half of `Program.lag`.
    """

    def __init__(self, program: cs.Program, limit: int = 7) -> None:
        self.program, self.limit = program, limit
        self.keypad: int | None = None
        self.keypad_at: dict[cs.Point, int] = {}
        self.typed = "9"
        self.old_keypad: tuple[int | None, float] = (
            None,
            0.0,
        )  # A closed one still shows until then.
        self.shown = 3
        self.values = {"Count": 0.0, "Run": 0.0}
        self.sent: list[tuple[int, int, cs.Point, bool]] = []
        self.screens = {page.number: page for page in screens()}
        self.first = 0
        """The index of the first screen that the Screen List shows."""
        self.moving = 0
        """In how many more pictures the Screen List still moves after a drag."""
        self.pressed = 0, 0

    def screenshot(self, hwnd: int, path: Path) -> bool:
        width, height = 600, 400
        pixels = bytearray(b"\xff" * width * height * 4)
        program = self.program
        left, top = program.origin if hwnd == PANEL else program.list_origin
        if hwnd == PANEL:
            left, top = left + program.panel_at[0], top + program.panel_at[1]

        def paint(x: int, y: int, color: cs.Color) -> None:
            at = 4 * ((y + top) * width + x + left)
            pixels[at : at + 3] = bytes(reversed(color))

        if hwnd == CONTROL:
            x, y = program.first_row
            if self.moving:
                self.moving -= 1
                paint(0, self.moving, (1, 1, 1))
            row = sorted(self.screens).index(self.shown) - self.first
            if 0 <= row < program.rows:
                paint(x, y + program.row_height * row, program.chosen)
            for end, first in enumerate((0, len(self.screens) - program.rows)):
                if program.bar_ends and self.first == first:
                    paint(*program.bar_ends[end], (100, 100, 100))
        else:
            pink = bytes.fromhex(PALETTE[cs.MARK_COLOR])
            red, green, blue = (part & program.color_bits for part in pink)
            old, end = self.old_keypad
            keypad = old if time.monotonic() < end else self.keypad
            for point, right in program.keypads.items():
                if right == keypad:
                    paint(*point, program.keypad_color)
            for obj in self.screens[self.shown].objects:
                shows = obj.visibility
                if shows.tag and self.values[shows.tag] == (shows.value or 0):
                    middle = obj.rect.x + obj.rect.width // 2, obj.rect.y + obj.rect.height // 2
                    paint(*middle, (red, green, blue))
        path.write_bytes(_png(width, height, bytes(pixels)))
        return True

    def top_row(self, hwnd: int) -> int:
        assert hwnd == CONTROL and self.program.wheel
        return self.first

    def mouse(
        self, exe: str, hwnd: int, message: int, at: cs.Point, *, held: bool = False, wheel: int = 0
    ) -> None:
        program = self.program
        assert exe == (program.exe if hwnd == PANEL else program.control_exe)
        if message == cs.WM_MOUSEWHEEL:
            assert hwnd == CONTROL and program.wheel
            last = max(0, len(self.screens) - program.rows)
            self.first = min(last, max(0, self.first - wheel // cs.WHEEL_STEP))
            return
        self.sent.append((hwnd, message, at, held))
        if message == cs.WM_LBUTTONDOWN:
            self.pressed = at
        if message != cs.WM_LBUTTONUP:
            return
        if hwnd == CONTROL:
            if rows := (self.pressed[1] - at[1]) // program.row_height:
                last = max(0, len(self.screens) - program.rows)
                self.first = min(last, max(0, self.first + rows))
                self.moving = 4
            elif self.moving:
                self.moving = 0  # As in C-more, a press on a moving list only stops it.
            else:
                row = (at[1] - program.first_row[1]) // program.row_height
                self.shown = sorted(self.screens)[self.first + row]
            return
        at = at[0] - program.panel_at[0], at[1] - program.panel_at[1]
        if self.keypad is None:
            self.keypad = self.keypad_at.get(at)
            return
        (key,) = [key for key, (x, y) in program.keys.items() if (x + self.keypad, y) == at]
        if key == "Clear":
            self.typed = ""
        elif key == "Cancel" or (key == "Enter" and int(self.typed) <= self.limit):
            self.old_keypad = self.keypad, time.monotonic() + program.lag / 2
            self.keypad = None
        elif key == "Enter":
            pass
        elif program.clear is None and self.typed == "9":
            self.typed = key  # The first digit replaces the old number.
        else:
            self.typed += key


@pytest.fixture(params=[cs.CM5, replace(T4CL, lag=0.5)], ids=["CM5", "Micro"])
def desktop(request: pytest.FixtureRequest) -> FakeSimulator:
    return FakeSimulator(request.param)


@pytest.fixture
def sim(desktop: FakeSimulator, tmp_path: Path) -> cs.Simulator:
    fake: Any = desktop
    return cs.Simulator(fake, desktop.program, screens(), tmp_path, (PANEL, CONTROL))


def test_a_value_is_the_number_whose_mark_shows(desktop: FakeSimulator, sim: cs.Simulator) -> None:
    assert sim.value("Count") == 0
    desktop.values["Count"] = 500
    assert sim.value("Count") == 500
    desktop.values["Count"] = 7
    assert sim.value("Count") is None
    with pytest.raises(cs.SimulatorError, match="no marks for Run"):
        sim.value("Run")


def test_a_mark_keeps_every_digit_of_its_number() -> None:
    tags = [Tag("Total", TagDataType.SIGNED_INT_32)]
    with Panel(PANEL_4IN, PLANT_LIGHT, tags=tags) as hmi, Screen(1, "Test"), row():
        cs.marks("Total", 1234567, 1234568)
    names = [str(obj.name) for obj in hmi.screens[0].objects]
    assert names[-2:] == ["Mark Total 1234567", "Mark Total 1234568"]


def test_open_takes_a_title_or_a_number(desktop: FakeSimulator, sim: cs.Simulator) -> None:
    assert sim.shown == 3
    sim.open("Second")
    assert desktop.shown == 7
    assert sim.value("Run") == 0
    sim.open(3)
    assert desktop.shown == 3
    with pytest.raises(cs.SimulatorError, match="0 screens 'Third'"):
        sim.open("Third")


def test_open_scrolls_a_long_screen_list_to_its_ends(tmp_path: Path) -> None:
    desktop = FakeSimulator(cs.CM5)
    rows = cs.CM5.rows
    with Panel(PANEL_4IN, PLANT_LIGHT) as hmi:
        for number in range(1, 2 * rows + 4):
            with Screen(number, f"Screen {number}"):
                pass
    desktop.screens = {page.number: page for page in hmi.screens}
    fake: Any = desktop
    sim = cs.Simulator(fake, cs.CM5, hmi.screens, tmp_path, (PANEL, CONTROL))
    last = len(hmi.screens)
    for number in (last, 1, last - rows + 1, rows):
        sim.open(number)
        assert desktop.shown == sim.shown == number
    for number in (rows + 1, last - rows):
        with pytest.raises(cs.SimulatorError, match=f"{number} is not in the first or the last 13"):
            sim.open(number)
    # The mouse wheel turns the list of C-more Micro to every screen.
    micro = cs.Simulator(fake, T4CL, hmi.screens, tmp_path, (PANEL, CONTROL))
    desktop.program, desktop.first, desktop.shown = T4CL, 0, 1
    for number in (last, 1, rows + 1, rows, last - rows):
        micro.open(number)
        assert desktop.shown == micro.shown == number


def test_a_screen_list_that_does_not_answer_is_no_list_at_its_top(
    desktop: FakeSimulator, sim: cs.Simulator, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(desktop, "top_row", lambda _: None)
    with pytest.raises(cs.SimulatorError, match="did not answer"):
        sim._top_row()


def test_a_press_goes_to_the_object_with_the_text(
    desktop: FakeSimulator, sim: cs.Simulator
) -> None:
    (rect,) = [obj.rect for obj in desktop.screens[3].objects if obj.name == "PB_Run"]
    sim.press("Start now", hold=0)
    left, top = desktop.program.panel_at
    middle = (left + rect.x + rect.width // 2, top + rect.y + rect.height // 2)
    assert desktop.sent == [
        (PANEL, cs.WM_LBUTTONDOWN, middle, True),
        (PANEL, cs.WM_LBUTTONUP, middle, False),
    ]
    assert sim.place("Start now", (0, 0), cs.Window(3, 100, 50)) == (rect.x + 100, rect.y + 50)
    for text, count in (("Twice", 2), ("Count", 0)):
        with pytest.raises(cs.SimulatorError, match=f"{count} objects '{text}'"):
            sim.press(text)


def test_type_uses_the_keypad_where_it_opens(desktop: FakeSimulator, sim: cs.Simulator) -> None:
    entry = sim.place("Start now")
    for right in desktop.program.keypads.values():
        desktop.keypad_at, desktop.typed = {entry: right}, "9"
        assert sim.type("Start now", "5")
        assert desktop.typed == "5"  # Not 95, with the old number.
        assert not sim.type("Start now", "8")
        assert desktop.keypad is None
    desktop.keypad_at = {}
    with pytest.raises(cs.SimulatorError, match="No keypad"):
        sim.type("Start now", "1")


class FakeWindows:
    """The simulator of 6.80 with the windows that C-more opened. The first one of `shown` is on top."""

    POPUP, QUESTION, OK, VIEW, CHILD = 11, 12, 13, 14, 15

    def __init__(self) -> None:
        self.panel = cd.Window(PANEL, "EA9-Run", EA9.panel_title, 0, True, (100, 50, 916, 569))
        self.shown: list[cd.Window] = [self.panel]
        self.view_enabled, self.closes = True, False
        self.sent: list[tuple[int, int, cs.Point]] = []

    def window_pid(self, hwnd: int) -> int | None:
        return 10 if hwnd in {PANEL, self.CHILD, self.OK, *(w.hwnd for w in self.shown)} else None

    def windows(self, pid: int) -> list[cd.Window]:
        return self.shown

    def controls(self, hwnd: int) -> list[cd.Control]:
        if hwnd == self.QUESTION:
            return [cd.Control(self.OK, hwnd, "Button", 1, "OK", True, True, (320, 260, 380, 280))]
        if hwnd != PANEL:
            return []
        rect = (108, 81, 908, 561)
        view = cd.Control(self.VIEW, PANEL, "View", 0, "", True, self.view_enabled, rect)
        return [view, cd.Control(self.CHILD, self.VIEW, "Child", 0, "Child", True, True, rect)]

    def screenshot(self, hwnd: int, path: Path) -> bool:
        left, top, right, bottom = next(w.rect for w in self.shown if w.hwnd == hwnd)
        size = (right - left) * (bottom - top)
        path.write_bytes(_png(right - left, bottom - top, bytes([hwnd, hwnd, hwnd, 255]) * size))
        return True

    def mouse(self, exe: str, hwnd: int, message: int, at: cs.Point, *, held: bool = False) -> None:
        assert exe == EA9.exe
        self.sent.append((hwnd, message, at))
        if self.closes:
            self.shown = [self.panel]


@pytest.fixture
def ea9(tmp_path: Path) -> tuple[FakeWindows, cs.Simulator]:
    fake: Any = FakeWindows()
    windows = PANEL, CONTROL
    return fake, cs.Simulator(fake, EA9, screens(), tmp_path, windows, FakeWindows.CHILD)


# It starts at the point (180, 60) of the panel.
POPUP = cd.Window(FakeWindows.POPUP, "#32770", "", 0, True, (288, 141, 468, 281))


def test_a_touch_reaches_the_window_on_top_at_that_point(
    ea9: tuple[FakeWindows, cs.Simulator],
) -> None:
    fake, sim = ea9
    fake.shown = [POPUP, fake.panel]
    sim.tap((200, 100), hold=0)
    sim.tap((179, 100), hold=0)
    down, up = cs.WM_LBUTTONDOWN, cs.WM_LBUTTONUP
    popup, child = FakeWindows.POPUP, FakeWindows.CHILD
    assert fake.sent == [
        (popup, down, (20, 40)),
        (popup, up, (20, 40)),
        (child, down, (179, 100)),
        (child, up, (179, 100)),
    ]
    picture = sim.picture()
    assert (picture.at(180, 60), picture.at(359, 199)) == ((popup,) * 3, (popup,) * 3)
    assert (picture.at(179, 60), picture.at(360, 199)) == ((PANEL,) * 3, (PANEL,) * 3)


def test_a_disabled_window_gets_no_touch(ea9: tuple[FakeWindows, cs.Simulator]) -> None:
    fake, sim = ea9
    # A modal popup window disables the window around `CHILD`, and the popup windows below it.
    fake.view_enabled = False
    fake.shown = [replace(POPUP, enabled=False), fake.panel]
    for at in ((10, 10), (200, 100)):
        sim.tap(at, hold=0, may_miss=True)
        with pytest.raises(cs.SimulatorError, match="reaches nothing"):
            sim.tap(at, hold=0)
    assert fake.sent == []


def test_a_touch_on_a_button_of_a_question_goes_to_that_button(
    ea9: tuple[FakeWindows, cs.Simulator],
) -> None:
    fake, sim = ea9
    question = replace(POPUP, hwnd=FakeWindows.QUESTION, title="12.Recipe 12")
    fake.shown = [question, replace(fake.panel, enabled=False)]
    sim.tap((222, 189), hold=0)
    button = FakeWindows.OK
    assert fake.sent == [
        (button, cs.WM_LBUTTONDOWN, (10, 10)),
        (button, cs.WM_LBUTTONUP, (10, 10)),
    ]


def test_no_press_reaches_the_key_cap_of_the_ea9_simulator(
    ea9: tuple[FakeWindows, cs.Simulator],
) -> None:
    """CAP can press Caps Lock of the computer."""
    fake, sim = ea9
    keypad = replace(POPUP, title=EA9.letters_title, rect=(345, 187, 671, 456))
    fake.shown = [keypad, replace(fake.panel, enabled=False)]
    cap = (500, 311)
    with pytest.raises(cs.SimulatorError, match="keypad for texts"):
        sim.tap(cap, hold=0)
    assert fake.sent == []
    letters = [at for name, at in EA9.points.items() if name.startswith("letters ")]
    assert not [at for at in letters if abs(at[0] - cap[0]) < 20 and abs(at[1] - cap[1]) < 20]
    sim.tap(EA9.points["letters a"], hold=0)
    assert len(fake.sent) == 2


def test_a_window_that_the_press_closed_gets_no_release(
    ea9: tuple[FakeWindows, cs.Simulator],
) -> None:
    fake, sim = ea9
    fake.shown, fake.closes = [POPUP, replace(fake.panel, enabled=False)], True
    sim.tap((200, 100), hold=0)
    assert fake.sent == [(FakeWindows.POPUP, cs.WM_LBUTTONDOWN, (20, 40))]


class OwnerDesktop(cs.SimulatorDesktop):
    """A desktop that posts nothing, with the processes of a session and one of the user."""

    def __init__(self) -> None:
        self.posted: list[int] = []

    def _child_processes(self) -> tuple[dict[int, str], int]:
        return {10: "ea-run.exe", 11: "helper.exe"}, 2

    def window_pid(self, hwnd: int) -> int | None:
        return {PANEL: 10, CONTROL: 11, OTHER: 99}.get(hwnd)

    def _post_mouse(self, hwnd: int, message: int, buttons: int, at: cs.Point) -> None:
        self.posted.append(hwnd)


def test_mouse_messages_go_only_to_the_simulator_of_the_session() -> None:
    desktop = OwnerDesktop()
    desktop.mouse("EA-Run.exe", PANEL, cs.WM_LBUTTONDOWN, (1, 1), held=True)
    for hwnd in (CONTROL, OTHER, 4):
        with pytest.raises(cd.ForeignWindowError):
            desktop.mouse("EA-Run.exe", hwnd, cs.WM_LBUTTONDOWN, (1, 1), held=True)
    assert desktop.posted == [PANEL]


def test_a_project_with_a_tag_of_a_plc_does_not_start(tmp_path: Path) -> None:
    tags = [*TAGS, Tag("Pressure", TagDataType.SIGNED_INT_16, "DS1", Device("click"))]
    with pytest.raises(ValueError, match="Not internal: \\['Pressure'\\]"):
        with cs.simulate(lambda _: pytest.fail("C-more started"), (), tags, tmp_path):
            pass


def test_only_an_approved_simulator_starts(tmp_path: Path) -> None:
    for program in (
        replace(cs.CM5, editor=cd.MICRO),
        replace(cs.CM5, editor=cd.EA9, command=cd.MICRO_SIMULATION),
        replace(cs.CM5, command=cd.MICRO_SIMULATION),
    ):
        with pytest.raises(cd.ForbiddenCommandError):
            with cs.simulate(
                lambda _: pytest.fail("C-more started"), (), TAGS, tmp_path, program=program
            ):
                pass


@pytest.mark.parametrize(
    "program", [T4CL, replace(T4CL, editor=cd.EA9, command=cd.SIMULATION)], ids=["micro", "ea9"]
)
def test_the_simulators_of_micro_and_ea9_run_from_a_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, program: cs.Program
) -> None:
    steps: list[str] = []

    @contextmanager
    def step(name: str, value: Any = None) -> Generator[Any]:
        steps.append(name)
        try:
            yield value
        finally:
            steps.append(f"end {name}")

    @contextmanager
    def session(owner: str, **options: Any) -> Generator[tuple[Any, int]]:
        assert options["exe"] == tmp_path / program.editor.exe_name
        assert options["editor"] == program.editor
        assert options["held"].allows_micro
        with step("session"):
            yield object.__new__(OwnerDesktop), 1

    def guard(_: dict[str, Any], look: Any = None) -> Any:
        assert look == (cs.ea9_state.take if program.editor == cd.EA9 else None)
        return step("guard")

    alone = []

    class Lock(cd.CmoreLock):
        def __init__(self, *args: Any, **options: Any) -> None:
            alone.append(options["alone"])
            super().__init__(*args, **options)

    monkeypatch.setattr(cd, "CmoreLock", Lock)
    monkeypatch.setattr(cs.micro_state, "guard", guard)
    copied = tmp_path / program.editor.exe_name
    monkeypatch.setattr(cs.micro_copy, "copied_program", lambda _, editor: step("copy", copied))
    monkeypatch.setattr(cd, "cmore_session", session)
    monkeypatch.setattr(cs.cr, "Session", lambda *_: SimpleNamespace(start=lambda: None))
    monkeypatch.setattr(
        cs, "_tags_of", lambda *_: [Tag("P", TagDataType.DISCRETE, "C1", Device("click", "D"))]
    )
    with pytest.raises(ValueError, match="Not internal"):
        with cs.simulate(lambda _: None, (), TAGS, tmp_path, program=program):
            pass
    assert alone == [program.editor == cd.EA9]  # Two simulators of 6.80 never run side by side.
    # The guard looks at the user's folders last, after the copy is gone.
    assert steps == ["guard", "copy", "session", "end session", "end copy", "end guard"]


def test_no_screen_with_a_volume_runs_in_the_simulator_of_ea9(tmp_path: Path) -> None:
    with Panel(PANEL_EA9_7IN) as hmi, Screen(7, "Sound"):
        volume("Volume")
    with pytest.raises(ValueError, match=r"`volume`: \[7\]"):
        with cs.simulate(
            lambda _: pytest.fail("C-more started"), hmi.screens, (), tmp_path, program=EA9
        ):
            pass


def test_the_tags_of_the_open_project_decide(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The caller passes no tag, but the project has one of a PLC."""
    write_tags_csv(
        tmp_path / "tags.csv", [Tag("Pressure", TagDataType.SIGNED_INT_16, "DS1", Device("click"))]
    )
    steps: list[str] = []

    @contextmanager
    def session(*_: Any, **options: Any) -> Generator[tuple[Any, int]]:
        yield object.__new__(OwnerDesktop), 1

    monkeypatch.setattr(cd, "cmore_session", session)
    monkeypatch.setattr(
        cs.cr, "Session", lambda *_: SimpleNamespace(start=lambda: steps.append("start"))
    )
    monkeypatch.setattr(cs.cr, "export_kind", lambda *_: tmp_path / "tags.csv")
    monkeypatch.setattr(cs, "start", lambda *_: pytest.fail("the simulator started"))
    with pytest.raises(ValueError, match="'Pressure'"):
        with cs.simulate(lambda _: steps.append("open"), (), [], tmp_path):
            pass
    assert steps == ["start", "open"]
