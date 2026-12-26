"""Live tests of `screen_list` and `brightness` in the simulator of an EA3-T4CL, and after a move to a CM5-T4W.

They run `build_panel` of `tests/simulator_micro_project.py`. The simulator of an EA3-T6CL shows only where the
objects are.

The tests run only with ``PYCMORE_LIVE=1``. They need C-more Micro 4.51 and C-more 9.03. No panel has shown these
results.
"""

from __future__ import annotations

import sys
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import cmore_simulator as cs  # noqa: E402
from simulator_programs import T4CL, T6CL  # noqa: E402

from pycmore.ea9._object import StyledObject  # noqa: E402
from pycmore.ea9.kinds.system_controls import AdjustContrast  # noqa: E402
from pycmore.screens import PANEL_EA3_4IN, PANEL_EA3_6IN  # noqa: E402
from tests import simulator_micro_project as project  # noqa: E402
from tests.simulator_micro_project import LIGHT, LISTS, PUMPS  # noqa: E402
from tests.test_simulator_micro_live import MICRO, MOVED, _object, simulator  # noqa: E402

pytestmark = pytest.mark.cmore

NUMBERS = {LISTS: 2, LIGHT: 3, PUMPS: 4}
# The middle of each row of the open list. After a move, the list of "Screens" also shows the label.
ROWS = {
    (MICRO, "Screens"): {LIGHT: (100, 50), PUMPS: (100, 82)},
    (MICRO, "Numbers"): {LIGHT: (100, 50), PUMPS: (100, 82)},
    (MOVED, "Screens"): {LIGHT: (340, 41), PUMPS: (340, 80)},
    (MOVED, "Numbers"): {LIGHT: (340, 20), PUMPS: (340, 60)},
}
CLOSE = {MICRO: (450, 25), MOVED: (460, 41)}
ENT = (450, 243)


# This test comes first, because it has its own C-more.
@pytest.mark.parametrize(
    ("program", "size"),
    [(T4CL, PANEL_EA3_4IN), (T6CL, PANEL_EA3_6IN)],
    ids=["EA3-T4CL", "EA3-T6CL"],
)
def test_the_edges_and_the_arrows_are_those_of_the_preview(
    tmp_path: Path, program: cs.Program, size: Any
) -> None:
    hmi = project.build_panel(size)
    path = project.write(tmp_path, size, project.build_panel)
    with cs.simulate(lambda s: s.open(path), hmi.screens, (), tmp_path, program=program) as running:
        for title in (LISTS, LIGHT):
            running.open(title)
            picture = running.settle()
            screen = next(screen for screen in hmi.screens if screen.title == title)
            page = picture.at(2, size.height - 2)
            for obj in screen.objects:
                assert isinstance(obj, StyledObject)
                if obj.name.startswith("ST_Title") or obj.name.endswith("_Label"):
                    continue
                rect, x = obj.rect, obj.rect.x + obj.rect.width // 3
                y = rect.bottom - 6
                assert picture.at(rect.x, y) != page != picture.at(x, rect.bottom - 1), obj.name
                assert picture.at(rect.right, y) == page == picture.at(x, rect.bottom), obj.name
                if isinstance(obj, AdjustContrast):
                    _check_arrows(running, picture, obj)


def _check_arrows(sim: cs.Simulator, picture: cs.Picture, obj: AdjustContrast) -> None:
    """Check the lines around the number and the arrows of *obj*."""
    rect, below = obj.rect, obj.pressed_box(obj.rect)
    ink, back = sim.color(obj.value.text_color or 0), sim.color(obj.value.back_color or 0)
    middle, quarter = rect.x + (rect.width - 1) // 2, rect.width // 4
    # The line below the number, and the one between the buttons.
    assert {picture.at(x, below.y - 1) for x in range(rect.x, rect.right)} == {ink}
    assert {picture.at(middle, y) for y in range(below.y, below.bottom)} == {ink}
    # The up arrow is wide at the bottom, and the down arrow at the top.
    for x, wide, narrow in (
        (rect.x + quarter // 3, below.bottom - 6, below.y + 6),
        (rect.right - quarter // 3, below.y + 6, below.bottom - 6),
    ):
        assert (picture.at(x, wide), picture.at(x, narrow)) == (ink, back)


@pytest.fixture(scope="module", params=[MICRO, MOVED])
def where(request: pytest.FixtureRequest) -> str:
    return request.param


@pytest.fixture(scope="module")
def sim(where: str, tmp_path_factory: pytest.TempPathFactory) -> Generator[cs.Simulator]:
    out = tmp_path_factory.mktemp("simulator")
    with simulator(where, out, project.build_panel) as running:
        yield running


def _open_list(sim: cs.Simulator, where: str, button: str) -> tuple[cs.Point, cs.Color]:
    """Press *button* and wait for its list. Return a point of the list, and its color without the list."""
    sim.open(LISTS)
    x, y = ROWS[where, button][PUMPS]
    at = x + 50, y  # At the right of the text of the row.
    page = sim.settle().at(*at)
    sim.press(button)
    # `settle` can see the old picture twice before the list opens.
    sim.wait("The list did not open", lambda: sim.picture().at(*at) != page)
    sim.settle()
    return at, page


def _shows(sim: cs.Simulator, title: str) -> None:
    sim.wait(f"The panel did not show {title}", lambda: sim.shown == NUMBERS[title])
    sim.settle()


@pytest.mark.parametrize("button", ["Screens", "Numbers"])
@pytest.mark.parametrize("title", [LIGHT, PUMPS])
def test_the_list_shows_the_chosen_screen(
    sim: cs.Simulator, where: str, button: str, title: str
) -> None:
    at, _ = _open_list(sim, where, button)
    row, unmarked = ROWS[where, button][title], sim.picture().at(*at)
    sim.tap(row)
    if (where, title) == (MICRO, PUMPS):
        # The first tap only marks a row. The top row is marked when the list opens.
        sim.wait("The list did not mark the row", lambda: sim.picture().at(*at) != unmarked)
        assert sim.shown == NUMBERS[LISTS]
        sim.tap(ENT if button == "Screens" else row)
    _shows(sim, title)


def test_the_list_closes_without_a_choice(sim: cs.Simulator, where: str) -> None:
    at, page = _open_list(sim, where, "Screens")
    sim.tap(CLOSE[where])
    sim.wait("The list did not close", lambda: sim.picture().at(*at) == page)
    assert sim.shown == NUMBERS[LISTS]


def test_an_arrow_changes_the_number_on_a_micro(sim: cs.Simulator, where: str) -> None:
    sim.open(LIGHT)
    rect = _object(sim, LIGHT, "Plain").rect
    below = _object(sim, LIGHT, "Plain").pressed_box(rect)

    def number() -> list[Any]:
        picture = sim.settle()
        return [
            picture.at(x, y)
            for y in range(rect.y + 1, below.y - 2)
            for x in range(rect.x + 1, rect.right - 1)
        ]

    up, down = ((below.x + below.width * n // 4, below.y + below.height // 2) for n in (1, 3))
    first = number()
    sim.tap(down)
    lower = number()
    sim.tap(up)
    assert number() == first
    # The simulator of C-more 9.03 never changes it. Nobody has tried a panel.
    assert (lower == first) == (where == MOVED)
