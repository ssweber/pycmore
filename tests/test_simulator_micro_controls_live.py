"""Live tests of the buttons with a lamp, `up_down` and `selector` in the simulator of C-more Micro 4.51.

Most of them run `build_controls` of `tests/simulator_micro_project.py` as `tests/test_simulator_micro_live.py` runs its
project: in the simulator of an EA3-T4CL, and after `move_screens` in that of C-more 9.03 for a CM5-T4W. The
simulator of an EA3-T6CL shows only where the objects are. `build_values` runs only in the one of an EA3-T4CL.

The tests run only with ``PYCMORE_LIVE=1``. They need C-more 9.03 and C-more Micro 4.51. No panel has shown
these results.
"""

from __future__ import annotations

import sys
import time
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import cmore_simulator as cs  # noqa: E402
from simulator_programs import T4CL, T6CL  # noqa: E402

from pycmore.ea9._rect import Rect  # noqa: E402
from pycmore.ea9.objects import StyledObject  # noqa: E402
from pycmore.screens import PANEL_EA3_4IN, PANEL_EA3_6IN  # noqa: E402
from tests import simulator_micro_project as project  # noqa: E402
from tests.simulator_micro_project import (  # noqa: E402
    BITS,
    CHOICE,
    COMMANDS,
    FORMATS,
    FORMS,
    LIMITED,
    LIMITS,
    NUMBERS,
    STEPS,
    TENTHS,
    WORDS,
    Limited,
    Step,
)
from tests.test_simulator_micro_live import MICRO, MOVED, _ink, _object, simulator  # noqa: E402

pytestmark = [pytest.mark.cmore, pytest.mark.filterwarnings("ignore:.*should be at least")]

UP, DOWN = (0.25, 0.7), (0.75, 0.7)


# This test comes first, because each of its runs has its own C-more.
@pytest.mark.parametrize(
    ("program", "size"),
    [(T4CL, PANEL_EA3_4IN), (T6CL, PANEL_EA3_6IN)],
    ids=["EA3-T4CL", "EA3-T6CL"],
)
def test_every_control_is_where_the_preview_draws_it(
    tmp_path: Path, program: cs.Program, size: Any
) -> None:
    hmi = project.build_controls(size)
    path = project.write(tmp_path, size, project.build_controls)
    tags = hmi.tags.values()
    with cs.simulate(
        lambda s: s.open(path), hmi.screens, tags, tmp_path, program=program
    ) as running:
        for screen in hmi.screens:
            running.open(screen.number)
            picture = running.picture(f"screen{screen.number}")
            page = picture.at(2, size.height - 2)
            for obj in screen.objects:
                assert isinstance(obj, StyledObject)
                if not obj.PRESSABLE:
                    continue
                rect = obj.rect
                x, y = rect.x + rect.width // 3, rect.bottom - 6
                outside = [(rect.x - 1, y), (rect.right, y), (x, rect.y - 1), (x, rect.bottom)]
                inside = [(rect.x, y), (rect.right - 1, y), (x, rect.y), (x, rect.bottom - 1)]
                for out, own in zip(outside, inside, strict=True):
                    assert picture.at(*own) != page, (obj.name, own)
                    if 0 <= out[0] < size.width and 0 <= out[1] < size.height:
                        assert picture.at(*out) == page, (obj.name, out)


@pytest.fixture(scope="module", params=[MICRO, MOVED])
def sim(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Generator[cs.Simulator]:
    out = tmp_path_factory.mktemp("simulator")
    with simulator(request.param, out, project.build_controls) as running:
        yield running


def _lit(sim: cs.Simulator, name: str) -> bool:
    """Say whether the button *name* has its color for on.

    C-more 9.03 draws the color a little darker near the edge, so the nearer one of the two colors counts.
    """
    button = _object(sim, COMMANDS, name)
    shown = sim.settle().at(button.rect.x + 10, button.rect.bottom - 10)
    on, off = (sim.color(state.back_color) for state in (button.on, button.off))
    far = [sum(abs(a - b) for a, b in zip(shown, each, strict=True)) for each in (on, off)]
    assert min(far) <= 40 < max(far), (shown, on, off)
    return far[0] < far[1]


def test_a_button_changes_its_tag_and_shows_its_lamp(sim: cs.Simulator) -> None:
    sim.open(COMMANDS)
    for lamp in (0, 1):
        assert sim.value("Run") == lamp
        for _ in range(2):
            with sim.held("Hold"):
                assert sim.value("Press") == 1
                assert _lit(sim, "LB_Press") == lamp  # The button shows its lamp, and not its tag.
            assert sim.value("Press") == 0
            assert _lit(sim, "LB_Press") == lamp
            with sim.held("Break"):
                assert sim.value("Release") == 0
            assert sim.value("Release") == 1
        for value in (1, 0):
            sim.press("Flip")
            assert sim.value("Flip") == value
        for name, value in (("On", 1), ("On", 1), ("Off", 0), ("Off", 0)):
            sim.press(name)
            assert sim.value("Set") == value
        assert sim.value("Run") == lamp  # No button changed the tag that it shows.
        sim.press("Lamp")


@pytest.mark.parametrize("step", STEPS, ids=lambda step: step.name)
def test_an_up_down_stops_at_both_ends_of_the_data_type(sim: cs.Simulator, step: Step) -> None:
    if sim.program is not T4CL and step not in STEPS[:3]:
        pytest.skip("up_down says that nobody has tested this type in C-more 9.03.")
    sim.open(NUMBERS)
    for part, numbers in ((UP, (*step.up, step.up[-1])), (DOWN, (*step.down, step.down[-1]))):
        for number in numbers:
            sim.press(step.name, part=part)
            assert sim.value(step.name) == number


def test_an_up_down_stops_at_its_limits(sim: cs.Simulator) -> None:
    sim.open(NUMBERS)
    for part, numbers in ((UP, (5, 10, 12, 12)), (DOWN, (7, 2, -3, -3))):
        for number in numbers:
            sim.press("Limited", part=part)
            assert sim.value("Limited") == number


@pytest.mark.parametrize(("name", "numbers"), [("More", (4, 8)), ("Less", (-4, -8))])
def test_one_button_adds_or_subtracts(
    sim: cs.Simulator, name: str, numbers: tuple[int, int]
) -> None:
    sim.open(NUMBERS)
    for number, part in zip(numbers, (UP, DOWN), strict=True):
        sim.press(name, part=part)
        assert sim.value(name) == number


def test_a_selector_writes_one_number_and_lights_its_button(sim: cs.Simulator) -> None:
    sim.open(CHOICE)
    selector = _object(sim, CHOICE, "SE_Speed")
    rect, lit = selector.rect, sim.color(selector.on.back_color)
    assert sim.value("Speed") == 0
    for button in (3, 3, 0, 2, 1):
        sim.press("Speed", part=((button + 0.5) / 4, 0.65))
        assert sim.value("Speed") == 2**button
        picture = sim.settle()
        found = [
            picture.at(rect.x + 10 + n * rect.width // 4, rect.bottom - 12) == lit for n in range(4)
        ]
        assert found == [n == button for n in range(4)]


@pytest.fixture(scope="module")
def values(tmp_path_factory: pytest.TempPathFactory) -> Generator[cs.Simulator]:
    """Run `build_values`, only for an EA3-T4CL."""
    with simulator(MICRO, tmp_path_factory.mktemp("values"), project.build_values) as running:
        yield running


def _shows(sim: cs.Simulator, tag: str, value: float) -> bool:
    """Say whether the display of the floating-point *tag* has the same points as the text of *value*."""
    picture = sim.settle()
    same = _ink(picture, _object(sim, TENTHS, f"Same {value:.2f}"))
    return same == _ink(picture, _object(sim, TENTHS, f"ND_{tag}"))


@pytest.mark.parametrize("each", [*LIMITED, *FORMATS], ids=lambda each: each.name)
def test_the_limits_hold_for_each_type_and_format(values: cs.Simulator, each: Limited) -> None:
    values.open(TENTHS if each.name == "F32" else LIMITS if each in LIMITED else FORMS)
    for part, numbers in ((UP, each.up), (DOWN, each.down)):
        for number in numbers:
            values.press(each.name, part=part)
            if each.name == "F32":
                assert _shows(values, each.name, number), number
            else:
                assert values.value(each.name) == number


@pytest.mark.parametrize(("name", "sign"), [("Tenth_Up", 1), ("Tenth_Down", -1)])
def test_one_button_changes_a_floating_point_tag(
    values: cs.Simulator, name: str, sign: int
) -> None:
    values.open(TENTHS)
    for number in (0.1, 0.2):
        values.press(name, part=(0.5, 0.7))
        assert _shows(values, name, sign * number)


def test_the_number_changes_again_while_the_operator_holds_the_button(values: cs.Simulator) -> None:
    values.open(FORMS)
    for part, end in ((UP, 3), (DOWN, 0)):
        with values.held("Held", part=part):
            limit = time.monotonic() + 20
            while values.value("Held") != end and time.monotonic() < limit:
                pass
            assert values.value("Held") == end
    # One press again changes it only once.
    values.press("Held", part=UP)
    assert values.value("Held") == 1


@pytest.mark.parametrize("name", WORDS)
def test_each_button_of_a_selector_writes_its_bit(values: cs.Simulator, name: str) -> None:
    values.open(BITS)
    count = WORDS[name][1]
    selector = _object(values, BITS, f"SE_{name}")
    rect, lit = selector.rect, values.color(selector.on.back_color)
    for button in range(count):
        values.press(name, part=((button + 0.5) / count, 0.7))
        assert values.value(name) == 2**button
        picture = values.settle()
        found = [
            n for n in range(count) if picture.at(_left(rect, n, count), rect.bottom - 6) == lit
        ]
        assert found == [button]


def _left(rect: Rect, button: int, count: int) -> int:
    """Return an x between the left edge of *button* and its text."""
    return rect.x + 2 + round((button + 0.2) * (rect.width - 4) / count)
