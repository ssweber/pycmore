"""Live tests of objects that lie on each other, in the simulators of an EA3-T4CL and of a CM5-T4W.

They run `build_overlaps` of `tests/simulator_micro_project.py`. EA1-PGM warns that such objects may not work on the
panel as expected, and pycmore builds them with a warning. The tests check what pycmore says about them: the upper object
stays whole when only the one below it changes, and a press works the upper one of two objects that can be pressed.

The tests run only with ``PYCMORE_LIVE=1``. They need C-more Micro 4.51 and C-more 9.03. No panel has shown these
results.
"""

from __future__ import annotations

import sys
from collections.abc import Generator
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import cmore_simulator as cs  # noqa: E402
from simulator_programs import T4CL  # noqa: E402

from pycmore.ea9._rect import Rect  # noqa: E402
from tests import simulator_micro_project as project  # noqa: E402
from tests.simulator_micro_project import EDGES, ON_BOXES, ON_EACH_OTHER, PRESSED  # noqa: E402
from tests.test_simulator_micro_live import MICRO, MOVED, _object, simulator  # noqa: E402

pytestmark = [pytest.mark.cmore, pytest.mark.filterwarnings("ignore::UserWarning")]


@pytest.fixture(scope="module", params=[MICRO, MOVED])
def sim(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Generator[cs.Simulator]:
    out = tmp_path_factory.mktemp("simulator")
    with simulator(request.param, out, project.build_overlaps) as running:
        yield running


def _pixels(picture: cs.Picture, rect: Rect) -> list[bytes]:
    return [picture.row(rect.x, y, rect.width) for y in range(rect.y, rect.bottom)]


def test_objects_on_a_box_stay_whole(sim: cs.Simulator) -> None:
    sim.open(ON_BOXES)
    parts = ("number", "entry", "lamp", "button", "bar")
    changes = _object(sim, ON_BOXES, "Changes").rect
    free = changes.right - 4, changes.bottom - 4  # Nothing lies on the box there.
    shown = False
    for level, press in (("55", "Show"), ("7", "Changes button"), ("88", "Still button")):
        assert sim.type("Level", level)
        for name in (press, "Show"):
            sim.press(name)
            shown ^= name == "Show"
            picture = sim.settle()
            back = sim.color(45) if shown else picture.at(2, 2)
            assert picture.at(*free) == back
            for part in parts:
                still, own = (
                    _pixels(picture, _object(sim, ON_BOXES, f"{box} {part}").rect)
                    for box in ("Still", "Changes")
                )
                # The box beside the other one comes and goes below the same objects.
                assert still == own, (level, name, part)


def test_the_upper_object_stays_whole_while_the_lower_one_changes(sim: cs.Simulator) -> None:
    sim.open(ON_EACH_OTHER)
    pairs = {
        ("Low lamp", "High number"): lambda: sim.press("Run"),
        ("Low number", "High lamp"): lambda: sim.type("Level", "4321"),
        **{
            (f"Number {n}", f"Text {n}"): lambda n=n: sim.type("Level", str(888 * n % 1000))
            for n in EDGES
        },
    }
    for (low, high), change in pairs.items():
        lower, upper = (_object(sim, ON_EACH_OTHER, name).rect for name in (low, high))
        before = sim.settle()
        change()
        after = sim.settle()
        assert _pixels(before, lower) != _pixels(after, lower), low
        # `High number` shows the same number as before, and `High lamp` the same state.
        assert _pixels(before, upper) == _pixels(after, upper), high


def test_the_bar_is_whole_again_when_the_lamp_on_it_is_hidden(sim: cs.Simulator) -> None:
    sim.open(ON_EACH_OTHER)
    lamp = _object(sim, ON_EACH_OTHER, "Seen").rect
    inside = Rect(lamp.x + 10, lamp.y + 20, lamp.width - 20, lamp.height - 24)

    def colors() -> int:
        rows = _pixels(sim.settle(), inside)
        return len({row[n : n + 3] for row in rows for n in range(0, len(row), 3)})

    assert sim.type("Level", "100")
    if (
        colors() == 1
    ):  # The bar is full, so only the lamp and its text give the place a second color.
        sim.press("Run")
    assert colors() > 1
    shown = _pixels(sim.settle(), lamp)
    assert sim.type("Level", "30")
    assert _pixels(sim.settle(), lamp) == shown
    assert sim.type("Level", "100")
    sim.press("Run")
    assert colors() == 1
    sim.press("Run")
    assert _pixels(sim.settle(), lamp) == shown


@pytest.mark.parametrize(
    ("at", "changed"),
    [
        ((30, 75), "Low"),
        ((94, 75), "High"),
        ((150, 75), "High"),
        ((295, 75), "Under"),
        ((225, 75), "Under"),
    ],
    ids=["lower one", "both", "upper one", "lamp on a button", "beside the lamp"],
)
def test_a_press_works_only_the_upper_object(sim: cs.Simulator, at: cs.Point, changed: str) -> None:
    assert _pressed(sim, at) == [changed]


def test_a_press_on_the_label_of_a_button_never_works_the_button_below(sim: cs.Simulator) -> None:
    # On a CM5, the label is no part of its button, and it stops the press all the same.
    assert _pressed(sim, (410, 90)) == (["High"] if sim.program is T4CL else [])


def test_the_label_of_an_up_down_lets_a_press_through_only_on_a_cm5(sim: cs.Simulator) -> None:
    assert _pressed(sim, (410, 185)) == ([] if sim.program is T4CL else ["Under"])


@pytest.mark.parametrize("y", [212, 246], ids=["label", "number"])
def test_a_press_goes_through_a_number(sim: cs.Simulator, y: int) -> None:
    assert _pressed(sim, (265, y)) == ["Under"]


def _pressed(sim: cs.Simulator, at: cs.Point) -> list[str]:
    """Press the point *at*, and return the tags that change."""
    sim.open(PRESSED)
    tags = ("Low", "High", "Under")
    before = {tag: sim.value(tag) for tag in tags}
    sim.tap(at)
    after = {tag: sim.value(tag) for tag in tags}
    return [tag for tag in tags if before[tag] != after[tag]]


@pytest.mark.parametrize(
    "at", [(64, 188), (295, 165)], ids=["label on a button", "lamp on an entry"]
)
def test_a_press_opens_the_keypad_of_an_entry(sim: cs.Simulator, at: cs.Point) -> None:
    sim.open(PRESSED)
    low = sim.value("Low")
    sim.tap(at)
    assert sim.keypad is not None
    sim._tap_key("Cancel")
    assert sim.keypad is None
    assert sim.value("Low") == low
