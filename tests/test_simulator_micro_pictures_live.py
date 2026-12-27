"""Live tests of pictures from files in the simulators of an EA3-T4CL, an EA3-T6CL and a CM5-T4W.

They run `build_pictures` of `tests/simulator_micro_project.py`. Each file has another color in each quarter, so a test
sees where a picture is, how large it is and that nothing turned it.

The tests run only with ``PYCMORE_LIVE=1``. They need C-more Micro 4.51 and C-more 9.03. No panel has shown these results.
"""

from __future__ import annotations

import sys
from collections.abc import Generator
from functools import partial
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import cmore_simulator as cs  # noqa: E402
from simulator_programs import T6CL  # noqa: E402

from pycmore.ea9._draw import picture_room  # noqa: E402
from pycmore.screens import PANEL_EA3_6IN  # noqa: E402
from tests import simulator_micro_project as project  # noqa: E402
from tests.simulator_micro_project import MANY, PICTURES, QUARTERS  # noqa: E402
from tests.test_simulator_micro_live import MICRO, MOVED, _object, simulator  # noqa: E402

pytestmark = pytest.mark.cmore


@pytest.fixture(scope="module", params=[MICRO, MOVED])
def sim(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Generator[cs.Simulator]:
    out = tmp_path_factory.mktemp("simulator")
    with simulator(request.param, out, partial(project.build_pictures, out)) as running:
        running.open(PICTURES)
        yield running


def _near(one: Any, other: Any) -> bool:
    # The panel shows only 5 bits of each part of a color.
    return max(abs(a - b) for a, b in zip(one, other, strict=True)) <= 8


def _check(panel: cs.Picture, obj: Any, file: str, page: Any) -> None:
    """Check each quarter of the picture *file* in *obj*, close to its corner and to its middle."""
    room = picture_room(
        obj.rect, obj.shown_frame(), obj.shown_label(), sunken=obj.SUNKEN, micro=obj.micro
    )
    scale = min(room.width / 32, room.height / 20)
    width, height = 32 * scale, 20 * scale
    left, top = room.x + (room.width - width) / 2, room.y + (room.height - height) / 2
    for n, color in enumerate(QUARTERS[file]):
        row, column = divmod(n, 2)
        for near in (0.12, 0.38):
            x = left + width * (1 - near if column else near)
            y = top + height * (1 - near if row else near)
            seen = panel.at(int(x), int(y))
            assert _near(seen, page if color is None else color), (obj.name, n, near, seen)


def test_each_picture_is_where_the_preview_draws_it(sim: cs.Simulator) -> None:
    panel = sim.settle()
    page = panel.at(478, 270)
    for name, file in (
        ("Own", "all"),
        ("Twice", "all"),
        ("High", "all"),
        ("Less", "all"),
        ("Clear", "clear"),
        ("Lamp", "off"),
        ("Button", "off"),
    ):
        _check(panel, _object(sim, PICTURES, name), file, page)


def test_a_press_changes_the_pictures_of_the_bit(sim: cs.Simulator) -> None:
    seen = _object(sim, PICTURES, "Seen").rect
    middle = seen.x + seen.width // 4, seen.y + seen.height // 4
    for on in (False, True, False):
        panel = sim.settle()
        page = panel.at(478, 270)
        for name in ("Lamp", "Button"):
            _check(panel, _object(sim, PICTURES, name), "on" if on else "off", page)
        assert (panel.at(*middle) == page) is not on
        sim.press("Button")


def test_each_number_shows_its_picture_and_any_other_none(sim: cs.Simulator) -> None:
    obj = _object(sim, PICTURES, "States")
    for file in (None, "one", None, "two", None):
        panel = sim.settle()
        page = panel.at(478, 270)
        if file is None:
            points = [
                (x, y)
                for x in range(obj.rect.x, obj.rect.right)
                for y in (obj.rect.y, obj.rect.y + 9)
            ]
            assert {panel.at(x, y) for x, y in points} == {page}
        else:
            _check(panel, obj, file, page)
        sim.press("Step", part=(0.25, 0.5))


def test_an_object_with_17_pictures_shows_the_first_the_16th_and_the_last(
    sim: cs.Simulator,
) -> None:
    obj = _object(sim, PICTURES, "Many")
    assert len(obj.pictures) == len(MANY) == 17
    for n in (0, 15, 16):
        assert sim.type("Many Step", str(n))
        panel = sim.settle()
        _check(panel, obj, MANY[n], panel.at(478, 270))


def test_a_picture_of_an_ea3_t6cl_is_where_the_preview_draws_it(tmp_path: Path) -> None:
    make = partial(project.build_pictures, tmp_path)
    hmi, path = make(PANEL_EA3_6IN), project.write(tmp_path, PANEL_EA3_6IN, make)
    tags = hmi.tags.values()
    with cs.simulate(lambda s: s.open(path), hmi.screens, tags, tmp_path, program=T6CL) as running:
        running.open(PICTURES)
        panel = running.settle()
        page = panel.at(318, 238)
        for obj in hmi.screens[0].objects:
            files = {"Clear": "clear", "Lamp": "off", "Button": "off"}
            if obj.name != "Seen":
                _check(panel, obj, files.get(str(obj.name), "all"), page)
