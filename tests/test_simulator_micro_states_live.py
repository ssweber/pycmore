"""Live tests of `text_display` with `states=` in the simulator of an EA3-T4CL, from C-more Micro 4.51.

They run `build_states` of `tests/simulator_micro_project.py`. Then `move_screens` moves it to a CM5-T4W, and the
simulator of C-more 9.03 runs the same tests. `tests/test_simulator_live.py` tests the display that a CM5 has itself.

The tests run only with ``PYCMORE_LIVE=1``. They need C-more 9.03 and C-more Micro 4.51. No panel has shown
these results.
"""

from __future__ import annotations

import sys
from collections.abc import Generator
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import cmore_simulator as cs  # noqa: E402

from pycmore.ea9._rect import Rect  # noqa: E402
from pycmore.screens import PLANT_LIGHT  # noqa: E402
from tests import simulator_micro_project as project  # noqa: E402
from tests.simulator_micro_project import (  # noqa: E402
    DISPLAYS,
    LOOK_ALIKES,
    ROLES_OF_STATES,
    WITHOUT_TEXT,
    WORDS_OF_STATES,
)
from tests.test_simulator_micro_live import MICRO, MOVED, _object, simulator  # noqa: E402

pytestmark = pytest.mark.cmore


@pytest.fixture(scope="module", params=[MICRO, MOVED])
def sim(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Generator[cs.Simulator]:
    out = tmp_path_factory.mktemp("simulator")
    with simulator(request.param, out, project.build_states) as running:
        yield running


def _pixels(picture: cs.Picture, rect: Rect) -> list[bytes]:
    return [picture.row(rect.x, y, rect.width) for y in range(rect.y, rect.bottom)]


def _colors(picture: cs.Picture, rect: Rect) -> set[bytes]:
    return {row[n : n + 3] for row in _pixels(picture, rect) for n in range(0, len(row), 3)}


@pytest.fixture(scope="module")
def looks(sim: cs.Simulator) -> dict[int, list[bytes]]:
    """Return the pixels of a `text` with the words and the colors of each number."""
    sim.open(LOOK_ALIKES)
    picture = sim.settle()
    found = {
        number: _pixels(picture, _object(sim, LOOK_ALIKES, f"Same {number}").rect)
        for number in WORDS_OF_STATES
    }
    assert len({tuple(rows) for rows in found.values()}) == len(found)
    return found


def test_each_number_shows_its_text_and_its_color(
    sim: cs.Simulator, looks: dict[int, list[bytes]]
) -> None:
    sim.open(DISPLAYS)
    plain, seen, label = (
        _object(sim, DISPLAYS, name).rect for name in ("Plain", "Seen", "Labeled")
    )
    labeled = _object(sim, DISPLAYS, "Labeled_Text2").rect
    start = _pixels(sim.settle(), label)
    # The order goes up and down, and to and from numbers without a text.
    for number in (6, 1, -2, 11, 2, 7, 9, 6, -1, 0, 11, 2):
        assert sim.type("Number", str(number))
        picture = sim.settle()
        # A point between the frame and the text.
        inside = [picture.at(rect.x + 8, rect.y + 8) for rect in (plain, labeled)]
        if number in WITHOUT_TEXT:
            page = bytes(picture.at(2, 2))
            assert _colors(picture, plain) == _colors(picture, labeled) == {page}, number
        else:
            assert _pixels(picture, plain) == looks[number], number
            role = ROLES_OF_STATES.get(number, "reading")
            assert inside == [sim.color(PLANT_LIGHT.colors(role).back)] * 2, number
        # With visible=, the display is gone for a number that does not count, and for one without a text.
        if number > 2 and number in WORDS_OF_STATES:
            assert _pixels(picture, seen) == looks[number], number
        else:
            assert len(_colors(picture, seen)) == 1, number
        assert _pixels(picture, label) == start, number
