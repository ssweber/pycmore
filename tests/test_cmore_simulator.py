"""Tests of devtools/cmore_simulator.py that need no C-more.

`FakeSimulator` stands for the desktop. It draws the marks of the screen that it shows, and a press on
a button writes 1 to its tag.
"""

from __future__ import annotations

import sys
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from pycmore.ea9._draw import PALETTE
from pycmore.live._hidden import _png
from pycmore.screens import PANEL_4IN, PLANT_LIGHT, button, numeric_display, panel, row, screen
from pycmore.tags import Tag, TagDataType, write_tags_csv

DEVTOOLS = Path(__file__).resolve().parents[1] / "devtools"
sys.path.insert(0, str(DEVTOOLS))

import cmore_desktop as cd  # noqa: E402
import cmore_simulator as cs  # noqa: E402

PANEL, CONTROL, OTHER = 1, 2, 3
TAGS = [Tag("Count", TagDataType.SIGNED_INT_16), Tag("Run", TagDataType.DISCRETE)]


def screens() -> Any:
    with panel(PANEL_4IN, PLANT_LIGHT, tags=TAGS) as hmi:
        with screen(7, "Second"), row():
            cs.marks("Run", 0, 1)
        with screen(3, "First"):
            with row():
                cs.marks("Count", 0, 500)
                button("Start\nnow", tag="Run")
                numeric_display("Start now", tag="Count")
            with row():
                button("Twice", tag="Run")
                button("Twice", tag="Run")
    return hmi.screens


class FakeSimulator:
    """A desktop with a simulator that shows the screen 3 at the start."""

    def __init__(self) -> None:
        self.shown = 3
        self.values = {"Count": 0.0, "Run": 0.0}
        self.sent: list[tuple[int, int, cs.Point, bool]] = []
        self.screens = {page.number: page for page in screens()}

    def screenshot(self, hwnd: int, path: Path) -> bool:
        width, height = 500, 400
        pixels = bytearray(b"\xff" * width * height * 4)
        left, top = cs.CM5.origin

        def paint(x: int, y: int, color: cs.Color) -> None:
            at = 4 * ((y + top) * width + x + left)
            pixels[at : at + 3] = bytes(reversed(color))

        if hwnd == CONTROL:
            x, y = cs.CM5.first_row
            paint(x, y + cs.CM5.row_height * [3, 7].index(self.shown), cs.CM5.chosen)
        else:
            red, green, blue = bytes.fromhex(PALETTE[cs.MARK_COLOR])
            for obj in self.screens[self.shown].objects:
                shows = obj.visibility
                if shows.tag and self.values[shows.tag] == (shows.value or 0):
                    middle = obj.rect.x + obj.rect.width // 2, obj.rect.y + obj.rect.height // 2
                    paint(*middle, (red, green, blue))
        path.write_bytes(_png(width, height, bytes(pixels)))
        return True

    def mouse(self, exe: str, hwnd: int, message: int, at: cs.Point, *, held: bool = False) -> None:
        self.sent.append((hwnd, message, at, held))
        if hwnd == CONTROL and message == cs.WM_LBUTTONUP:
            self.shown = [3, 7][(at[1] - cs.CM5.first_row[1]) // cs.CM5.row_height]


@pytest.fixture
def desktop() -> FakeSimulator:
    return FakeSimulator()


@pytest.fixture
def sim(desktop: FakeSimulator, tmp_path: Path) -> cs.Simulator:
    fake: Any = desktop
    return cs.Simulator(fake, cs.CM5, screens(), tmp_path, (PANEL, CONTROL))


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
    with panel(PANEL_4IN, PLANT_LIGHT, tags=tags) as hmi, screen(1, "Test"), row():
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


def test_a_press_goes_to_the_object_with_the_text(
    desktop: FakeSimulator, sim: cs.Simulator
) -> None:
    (rect,) = [obj.rect for obj in desktop.screens[3].objects if obj.name == "PB_Start_now"]
    sim.press("Start now", hold=0)
    middle = (rect.x + rect.width // 2, rect.y + rect.height // 2)
    assert desktop.sent == [
        (PANEL, cs.WM_LBUTTONDOWN, middle, True),
        (PANEL, cs.WM_LBUTTONUP, middle, False),
    ]
    assert sim.place("Start now", (0, 0), cs.Window(3, 100, 50)) == (rect.x + 100, rect.y + 50)
    for text, count in (("Twice", 2), ("Count", 0)):
        with pytest.raises(cs.SimulatorError, match=f"{count} objects '{text}'"):
            sim.press(text)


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
    tags = [*TAGS, Tag("Pressure", TagDataType.SIGNED_INT_16, "DS1", "DEV001", 113)]
    with pytest.raises(ValueError, match="Not internal: \\['Pressure'\\]"):
        with cs.simulate(lambda _: pytest.fail("C-more started"), (), tags, tmp_path):
            pass


def test_only_an_approved_simulator_starts(tmp_path: Path) -> None:
    for program in (
        replace(cs.CM5, editor=cd.MICRO),
        replace(cs.CM5, editor=cd.MICRO, command=40324),
        replace(cs.CM5, editor=cd.EA9),
    ):
        with pytest.raises(cd.ForbiddenCommandError):
            with cs.simulate(
                lambda _: pytest.fail("C-more started"), (), TAGS, tmp_path, program=program
            ):
                pass


def test_the_tags_of_the_open_project_decide(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The caller passes no tag, but the project has one of a PLC."""
    write_tags_csv(
        tmp_path / "tags.csv", [Tag("Pressure", TagDataType.SIGNED_INT_16, "DS1", "DEV001", 113)]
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
