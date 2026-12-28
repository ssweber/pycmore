"""Live tests of labels with several lines and of low `text_lookup` objects in the simulator of an EA3-T4CL.

They run the project of `write_labels` in `tests/simulator_micro_project.py`. Some of its objects are too low for what
they show, so that the tests see what C-more Micro 4.51 leaves out.

The tests run only with ``PYCMORE_LIVE=1``. They need C-more Micro 4.51. No panel has shown these results.
"""

from __future__ import annotations

import sys
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import cmore_simulator as cs  # noqa: E402
from simulator_programs import T4CL  # noqa: E402

from pycmore.ea9._draw import Lines, box_inside, micro_label_lines  # noqa: E402
from pycmore.ea9._micro_messages import hidden_messages  # noqa: E402
from pycmore.ea9._rect import Rect  # noqa: E402
from pycmore.screens import PANEL_EA3_4IN  # noqa: E402
from tests import simulator_micro_project as project  # noqa: E402
from tests.simulator_micro_project import (  # noqa: E402
    FONTS,
    LABEL_BACK,
    LABELED,
    LABELED_FONTS,
    LABELS,
    LETTERS,
    LOOKUP_CASES,
    LOOKUPS,
    Labeled,
)

pytestmark = pytest.mark.cmore


@pytest.fixture(scope="module")
def sim(tmp_path_factory: pytest.TempPathFactory) -> Generator[cs.Simulator]:
    out = tmp_path_factory.mktemp("simulator")
    path, screens, tags = project.write_labels(out)
    with cs.simulate(lambda s: s.open(path), screens, tags, out, program=T4CL) as running:
        yield running


def _objects(sim: cs.Simulator, title: str) -> dict[str, Any]:
    (found,) = (screen for screen in sim.screens.values() if screen.title == title)
    return {str(obj.name): obj for obj in found.objects}


def _ink(sim: cs.Simulator, picture: cs.Picture, rect: Rect) -> int:
    """Return how many pixels of *rect* have the color of the texts."""
    red = sim.color(LETTERS)
    return sum(
        picture.at(x, y) == red
        for y in range(rect.y, rect.bottom)
        for x in range(rect.x, rect.right)
    )


@pytest.mark.parametrize(("title", "cases"), [(LABELS, LABELED), (FONTS, LABELED_FONTS)])
def test_a_label_of_several_lines_takes_the_height_that_pycmore_calculates(
    sim: cs.Simulator, title: str, cases: list[Labeled]
) -> None:
    sim.open(title)
    picture, back, objects = sim.settle(), sim.color(LABEL_BACK), _objects(sim, title)
    for n, each in enumerate(cases):
        obj = objects[f"L{n}"]
        rect, line = obj.rect, Lines(("",), each.font).micro_height
        # The letters are in the middle, so there are none in this column.
        rows = sum(picture.at(rect.x + 8, y) == back for y in range(rect.y, rect.bottom))
        # In a frame, the last pixel of the label is a black line.
        assert rows in (line * each.given, line * each.given - 1), each
        assert micro_label_lines(obj.shown_label(), rect.height, obj.MICRO_REST) == each.given, each
        if each.kind == "numeric_entry" and each.lines > 1:
            top = box_inside(rect, obj.shown_frame(), obj.shown_label(), micro=True).y
            assert picture.at(rect.x + 8, top - 2) == back != picture.at(rect.x + 8, top), each


def test_a_lookup_shows_only_the_lines_that_have_room(sim: cs.Simulator) -> None:
    sim.open(LOOKUPS)
    sim.press("Set")
    picture, objects = sim.settle(), _objects(sim, LOOKUPS)
    _, messages = project.with_messages(LOOKUP_CASES)
    inks = {n: _ink(sim, picture, objects[f"M{n}"].rect) for n in messages}
    # A digit has the same pixels in each object, so the pixels say how many there are.
    digit = {
        each.font: inks[n] / each.seen
        for n, each in enumerate(LOOKUP_CASES, 1)
        if each.seen == len(each.text.replace(" ", ""))
    }
    for n, each in enumerate(LOOKUP_CASES, 1):
        assert inks[n] == each.seen * digit[each.font], each
        said = hidden_messages(objects[f"M{n}"], [messages[n]], PANEL_EA3_4IN.height)
        what = "nothing" if not each.seen else "only a part of the message"
        if each.seen == len(each.text.replace(" ", "")):
            assert said is None, each
        else:
            assert said is not None and f"shows {what} for the value {n} of its tag." in said, each
