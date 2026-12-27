"""Live tests of what pycmore writes for a C-more Micro, in the simulator of 4.51.

They look for faults that a file does not show, such as a limit that the panel compares with another number.
So each type of object that `write_micro` writes must do what its call says.

`tests/simulator_micro_project.py` has the project. The simulator of an EA3-T4CL runs it. Then
`move_screens` moves it to a CM5-T4W, and the simulator of C-more 9.03 runs the same tests, so the same
presses must give the same values. The simulator of an EA3-T6CL shows only where the objects are.

The tests run only with ``PYCMORE_LIVE=1``. They need C-more 9.03 and C-more Micro 4.51, and take about
ten minutes. No panel has shown these results.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Generator
from contextlib import contextmanager
from operator import eq, ge, gt, le, lt, ne
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import cmore_simulator as cs  # noqa: E402
from simulator_programs import T4CL, T6CL  # noqa: E402

from pycmore.ea9._draw import strip_height, text_lines  # noqa: E402
from pycmore.ea9.objects import Caption, Screen, StaticText, StyledObject  # noqa: E402
from pycmore.screens import PANEL_EA3_4IN, PANEL_EA3_6IN  # noqa: E402
from tests import simulator_micro_project as project  # noqa: E402
from tests.simulator_micro_project import BUTTONS, ENTRIES, SHAPES, SHOWN, TAGS, VALUES, Number  # noqa: E402
from tests.test_simulator_live import import_project  # noqa: E402

pytestmark = pytest.mark.cmore

MICRO, MOVED = "EA3-T4CL", "moved to a CM5-T4W"


@pytest.fixture(scope="module", params=[MICRO, MOVED])
def sim(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Generator[cs.Simulator]:
    with simulator(request.param, tmp_path_factory.mktemp("simulator"), project.build) as running:
        yield running


@contextmanager
def simulator(where: str, out: Path, make: Callable[[Any], Any]) -> Generator[cs.Simulator]:
    """Run the project of *make* in the simulator of *where*, which is `MICRO` or `MOVED`."""
    if where == MICRO:
        hmi = make(PANEL_EA3_4IN)
        path, screens, tags = project.write(out, make=make), hmi.screens, hmi.tags.values()
        with cs.simulate(lambda s: s.open(path), screens, tags, out, program=T4CL) as running:
            yield running
    else:
        path, moved = project.write_moved(out, make)
        # The blank project has the empty screen 1.
        screens = (Screen(1, "Screen 1"), *moved.screens)
        tags = moved.tags.values()
        with cs.simulate(lambda s: import_project(s, path), screens, tags, out) as running:
            yield running


def _below_label(obj: StyledObject, frame: int) -> int:
    """Return the first row of *obj* below its label, or below its *frame* if it has none."""
    label = obj.shown_label()
    return obj.rect.y + (frame if label is None else strip_height(label) + 6)


def _object(sim: cs.Simulator, screen: str, name: str) -> Any:
    screens = {found.title: found for found in sim.screens.values()}
    return next(obj for obj in screens[screen].objects if obj.name == name)


# ---------------------------------------------------------------- places, sizes and texts

# These tests come first. Each has its own C-more, and the one of `sim` stays open until the last test.


# The conditions of these do not hold while each tag is 0.
HIDDEN = {"PB_Pair_Run", "box", "line", "display"}


@pytest.mark.parametrize(
    ("program", "size"),
    [(T4CL, PANEL_EA3_4IN), (T6CL, PANEL_EA3_6IN)],
    ids=["EA3-T4CL", "EA3-T6CL"],
)
def test_every_object_and_its_text_is_where_the_preview_draws_it(
    tmp_path: Path, program: cs.Program, size: Any
) -> None:
    hmi = project.build(size)
    path = project.write(tmp_path, size)
    with cs.simulate(
        lambda s: s.open(path), hmi.screens, TAGS, tmp_path, program=program
    ) as running:
        for screen in hmi.screens:
            running.open(screen.number)
            picture = running.picture(f"screen{screen.number}")
            for obj in screen.objects:
                assert isinstance(obj, StyledObject)
                if obj.name not in HIDDEN and not obj.name.startswith((cs.MARK, "ST_Page")):
                    _check_edges(picture, obj, size)
                    _check_text(picture, obj)


def _check_edges(picture: cs.Picture, obj: StyledObject, size: Any) -> None:
    """Check that the pixels change exactly at the edges of *obj*, except at those of the panel."""
    rect, name = obj.rect, obj.name
    x, y = rect.x + rect.width // 3, rect.y + rect.height - 6
    page = picture.at(2, size.height - 2)
    if name in ("text", "ST_Group"):
        return  # It has the color of what is behind it.
    if name == "circle":
        x, y = rect.x + rect.width // 2, rect.y + rect.height // 2
    if name == "PB_Test":  # It is on the frame of a group.
        page = picture.at(rect.x - 3, rect.bottom + 3)
    outside = [(rect.x - 1, y), (rect.right, y), (x, rect.y - 1), (x, rect.bottom)]
    inside = [(rect.x, y), (rect.right - 1, y), (x, rect.y), (x, rect.bottom - 1)]
    for out, own in zip(outside, inside, strict=True):
        assert picture.at(*own) != page, (name, own)
        in_title = name.startswith("ST_Title") and out[1] < rect.bottom
        if 0 <= out[0] < size.width and 0 <= out[1] < size.height and not in_title:
            assert picture.at(*out) == page, (name, out)


def _check_text(picture: cs.Picture, obj: StyledObject) -> None:
    """Check that the text of *obj* is whole, and as wide as the preview takes it to be."""
    caption = getattr(obj, "off", None) or getattr(obj, "content", None)
    # The look of a selector is a `ValueStyle`, and it has no text.
    if not isinstance(caption, Caption) or not (caption.text or "").strip():
        return
    rect, frame = obj.rect, 0 if isinstance(obj, StaticText) else 4
    top = _below_label(obj, 4)
    left, right = rect.x + frame, rect.right - frame
    back = picture.at(right - 1, top)
    ink = [
        x
        for x in range(left, right)
        if any(picture.at(x, y) != back for y in range(top, rect.bottom - 4))
    ]
    lines = text_lines(caption.text, caption.font)
    width = max(lines.text_width(line, micro=True)[0] for line in lines.lines)
    assert ink, obj.name
    assert frame == 0 or ink[0] > left  # A text starts at the edge of its object.
    assert ink[-1] < right - 1
    assert abs(ink[-1] - ink[0] + 1 - width) <= 4, (obj.name, ink[0], ink[-1], width)


# ---------------------------------------------------------------- the same presses on both


def _ink(picture: cs.Picture, obj: StyledObject) -> set[cs.Point]:
    """Return the dark points of the text of *obj*, counted from the left and the top of the text."""
    rect = obj.rect
    dark = [
        (x, y)
        for y in range(_below_label(obj, 2), rect.bottom - 4)
        for x in range(rect.x + 4, rect.right - 4)
        if sum(picture.at(x, y)) < 300
    ]
    assert dark, obj.name
    left, top = min(x for x, _ in dark), min(y for _, y in dark)
    return {(x - left, y - top) for x, y in dark}


def _same_text(
    sim: cs.Simulator, picture: cs.Picture, first: StyledObject, second: StyledObject
) -> bool:
    """Return whether *first* and *second* show the same text in *picture*.

    C-more 9.03 draws a digit at a fraction of a pixel, so a point counts as the same if the other text has
    one at most one pixel away. In pictures of 1.25, no point was left then. In Arial Bold of 18 points, each
    wrong digit that we tried left at least 1 point. In a smaller font some left none, so that is an error.
    """
    one, other = (_ink(picture, obj) for obj in (first, second))
    if sim.program is T4CL:
        return one == other
    for obj in (first, second):
        face = obj.face("on")
        assert face is not None and face.lines.font.size >= 18, (
            f"The font of {obj.name} is too small."
        )
    near = [(x, y) for x in (-1, 0, 1) for y in (-1, 0, 1)]
    return all(
        any((x + dx, y + dy) in there for dx, dy in near)
        for here, there in ((one, other), (other, one))
        for x, y in here
    )


@pytest.mark.parametrize("number", VALUES, ids=lambda number: number.name)
def test_the_limits_and_the_decimals_are_what_the_operator_sees(
    sim: cs.Simulator, number: Number
) -> None:
    name = number.name
    sim.open(ENTRIES)
    held = None
    for typed, held in number.accepted.items():
        assert sim.type(name, typed), typed
        assert held is None or sim.value(name) == held
    for typed in number.refused:
        assert not sim.type(name, typed), typed
        assert held is None or sim.value(name) == held
    # The display shows the last number that the operator could enter, with its point.
    sim.open(SHOWN)
    same, own = (_object(sim, SHOWN, f"{kind}{name}") for kind in ("Same ", "ND_"))
    assert _same_text(sim, sim.picture(), same, own)


def test_each_action_of_a_button_changes_its_tag(sim: cs.Simulator) -> None:
    sim.open(BUTTONS)
    assert sim.value("Press") == sim.value("Release") == 0
    for _ in range(2):
        with sim.held("Hold"):
            assert sim.value("Press") == 1
        assert sim.value("Press") == 0
        with sim.held("Break"):
            assert sim.value("Release") == 0
        assert sim.value("Release") == 1

    # "Test" is on the frame of a group. "Start" and "Stop" are in one spot.
    pump = _object(sim, BUTTONS, "IL_Pair_Run")
    beside = pump.rect.x + 14, pump.rect.y + pump.rect.height // 2  # Of its text.
    widths = {}
    for value, state in ((1, pump.on), (0, pump.off)):
        sim.press("Test")
        assert sim.value("Test") == value
        sim.press("Start" if value else "Stop")
        assert sim.value("Pair_Run") == value
        picture = sim.picture()
        assert picture.at(*beside) == sim.color(state.back_color)
        for name in ("PB_Test", "IL_Pair_Run", "Door"):
            widths[name, value] = max(x for x, _ in _ink(picture, _object(sim, BUTTONS, name)))
    # The texts are "Test is on" and "Test", "Runs" and "Stopped", and "Up" and "Closed".
    assert widths["PB_Test", 1] > 1.5 * widths["PB_Test", 0]
    assert widths["IL_Pair_Run", 0] > 1.5 * widths["IL_Pair_Run", 1]
    assert widths["Door", 0] > 1.5 * widths["Door", 1]


def test_a_selector_with_off_changes_both_tags(sim: cs.Simulator) -> None:
    sim.open(BUTTONS)
    selector = _object(sim, BUTTONS, "SE_Hand")
    rect = selector.rect

    def press(button: int) -> None:
        sim.press("Mode", part=((button + 0.5) / 3, 0.65))

    # A second press on the same button changes nothing.
    for button, tags in ((1, (1, 0)), (1, (1, 0)), (2, (0, 1)), (0, (0, 0)), (0, (0, 0))):
        press(button)
        assert (sim.value("Hand"), sim.value("Auto")) == tags
        picture = sim.settle()
        lit = sim.color(selector.on.back_color)
        found = [
            picture.at(rect.x + 10 + n * rect.width // 3, rect.bottom - 12) == lit for n in range(3)
        ]
        assert found == [n == button for n in range(3)]


def test_each_comparison_shows_its_object(sim: cs.Simulator) -> None:
    shown = {"box": gt, "circle": lt, "line": ge, "text": le, "lamp": ne, "display": eq}
    sim.open(SHAPES)
    for count in (4, 5, 6):
        assert sim.type("Count", str(count))
        picture, found = sim.settle(), {}
        page = picture.at(2, 270)
        for name in shown:
            rect = _object(sim, SHAPES, name).rect
            found[name] = any(
                picture.row(rect.x, y, rect.width) != bytes(page) * rect.width
                for y in range(rect.y, rect.bottom)
            )
        assert found == {name: compare(count, 5) for name, compare in shown.items()}


def test_a_screen_button_finds_its_screen_by_title_and_by_number(sim: cs.Simulator) -> None:
    sim.open(BUTTONS)
    for text, number in (("Go", 5), ("Back", 4)):
        sim.press(text)
        sim.wait(f"{text!r} did not show {number}", lambda number=number: sim.shown == number)
        sim.settle()
