"""Live tests of a `lamp` with a drawing in the simulators of an EA3-T4CL and of a CM5-T4W.

They run `build_drawings` of `tests/simulator_micro_project.py`. Each test compares the pixels of the panel with the
drawing files of the installed C-more Micro, and stores neither. The simulator of an EA3-T6CL shows only where the
objects are.

The tests run only with ``PYCMORE_LIVE=1``. They need C-more Micro 4.51 and C-more 9.03. No panel has shown these results.
"""

from __future__ import annotations

import sys
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import cmore_simulator as cs  # noqa: E402
from simulator_programs import T6CL  # noqa: E402

from pycmore.ea9 import _drawings  # noqa: E402
from pycmore.ea9._draw import WHITE, Box, picture_room  # noqa: E402
from pycmore.ea9._images import Picture, PictureFile  # noqa: E402
from pycmore.ea9.kinds.lamps import GraphicIndicatorLight  # noqa: E402
from pycmore.ea9.kinds.pictures import DynamicBitmap  # noqa: E402
from pycmore.ea9.objects import Screen  # noqa: E402
from pycmore.screens import PANEL_4IN, PANEL_EA3_6IN, write_ea9  # noqa: E402
from tests import simulator_micro_project as project  # noqa: E402
from tests.simulator_micro_project import DRAWINGS, OPEN_ONLY  # noqa: E402
from tests.test_simulator_live import import_project  # noqa: E402
from tests.test_simulator_micro_live import MICRO, MOVED, _object, simulator  # noqa: E402

pytestmark = pytest.mark.cmore

LAMPS = ("Clamp", "Fill", "lock", "face", "red_led", "yellow_square")
# `tests/conftest.py` replaces this function, so that no other test finds the program.
PROGRAM = _drawings.micro_folder


@pytest.fixture(autouse=True)
def installed(monkeypatch: pytest.MonkeyPatch, keep_drawings_of_the_computer_out: None) -> None:
    monkeypatch.setattr(_drawings, "micro_folder", PROGRAM)


CM5 = "built for a CM5-T4W"


@pytest.fixture(scope="module", params=[MICRO, MOVED, CM5])
def sim(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Generator[cs.Simulator]:
    out = tmp_path_factory.mktemp("simulator")
    if request.param != CM5:
        with simulator(request.param, out, project.build_drawings) as running:
            running.open(DRAWINGS)
            yield running
        return
    hmi, path = project.build_drawings(PANEL_4IN), out / "drawings.eap9"
    write_ea9(path, hmi)
    screens = (Screen(1, "Screen 1"), *hmi.screens)  # The blank project has the empty screen 1.
    with cs.simulate(lambda s: import_project(s, path), screens, hmi.tags.values(), out) as running:
        running.open(DRAWINGS)
        yield running


def _expected(obj: Any, on: bool) -> tuple[Box, Picture]:
    """Return the drawing for *on* or off as *obj* must show it, and the space that it is in the middle of."""
    if isinstance(obj, DynamicBitmap):
        room = picture_room(obj.rect, obj.shown_frame(), None, sunken=True)
        assert obj.source is not None
        file, scaled = obj.source.files[not on], True
    else:
        room = obj._room(obj.rect)
        found = _drawings.installed_drawing(obj.object_style, min(room.width, room.height), on=on)
        assert found is not None
        drawing, scaled = found
        if not scaled:
            return room, drawing
        file = PictureFile(drawing.width, drawing.height, drawing.pixels)
    by = min(room.width / file.width, room.height / file.height)
    return room, file.on((255, 255, 255), (round(file.width * by), round(file.height * by)))


def _wrong(picture: cs.Picture, obj: Any, on: bool) -> float:
    """Return the part of the pixels of *obj* that differ from the drawing for *on* or off."""
    room, drawing = _expected(obj, on)
    left = int(room.x + room.width // 2 - drawing.width // 2)
    top = int(room.y + room.height // 2 - drawing.height // 2)
    seen = wrong = 0
    for y in range(max(top, int(room.y)), min(top + drawing.height, int(room.bottom))):
        for x in range(max(left, int(room.x)), min(left + drawing.width, int(room.right))):
            at = 3 * ((y - top) * drawing.width + x - left)
            color = tuple(drawing.pixels[at : at + 3])
            if color == drawing.transparent:
                continue
            seen += 1
            wrong += max(abs(a - b) for a, b in zip(color, picture.at(x, y), strict=True)) > 60
    return wrong / seen


def test_on_shows_the_first_drawing_and_off_the_second(sim: cs.Simulator) -> None:
    # Without a press, the clamp is off. The operator of a filling machine must not see a closed lock then.
    for on in (False, True, False):
        picture = sim.settle()
        for name in LAMPS:
            obj = _object(sim, DRAWINGS, name)
            right, other = _wrong(picture, obj, on), _wrong(picture, obj, not on)
            assert right < other, (name, on)
            assert right < 0.12, (name, on)
        hidden = _object(sim, DRAWINGS, OPEN_ONLY).rect
        page = picture.at(478, 270)
        middle = [picture.at(x, hidden.bottom - 12) for x in range(hidden.x + 5, hidden.right - 5)]
        assert (set(middle) == {page}) is on
        sim.press("Toggle")


def test_the_page_shows_around_a_drawing_with_colors(sim: cs.Simulator) -> None:
    picture = sim.settle()
    page = picture.at(478, 270)
    white = sim.color(WHITE)
    corners: dict[str, Any] = {}
    for name in LAMPS:
        room, _ = _expected(_object(sim, DRAWINGS, name), on=False)
        corners[name] = picture.at(int(room.x) + 1, int(room.bottom) - 2)
    assert corners["red_led"] == page
    assert corners["lock"] == corners["face"] == white
    # On a C-more Micro, a label makes the area white.
    micro = isinstance(_object(sim, DRAWINGS, "Fill"), GraphicIndicatorLight)
    assert corners["Fill"] == (white if micro else page)
    # On a CM5, the double frame has a gray groove at this point.
    assert not micro or corners["Clamp"] == white


def test_the_label_of_a_moved_lamp_is_above_the_picture(sim: cs.Simulator) -> None:
    obj = _object(sim, DRAWINGS, "Clamp")
    if isinstance(obj, GraphicIndicatorLight):
        pytest.skip("The label is a part of the lamp on a C-more Micro.")
    label, picture = _object(sim, DRAWINGS, "Clamp_Label").rect, sim.settle()
    dark = [
        (x, y)
        for y in range(label.y, label.bottom)
        for x in range(label.x, label.right)
        if sum(picture.at(x, y)) < 300
    ]
    assert len(dark) > 40
    middle = sum(x for x, _ in dark) / len(dark)
    assert middle == pytest.approx(label.x + label.width / 2, abs=4)


def test_a_drawing_of_an_ea3_t6cl_is_where_the_preview_draws_it(tmp_path: Path) -> None:
    hmi = project.build_drawings(PANEL_EA3_6IN)
    path = project.write(tmp_path, PANEL_EA3_6IN, project.build_drawings)
    tags = hmi.tags.values()
    with cs.simulate(lambda s: s.open(path), hmi.screens, tags, tmp_path, program=T6CL) as running:
        running.open(DRAWINGS)
        picture = running.settle()
        for name in LAMPS:
            obj = next(o for o in hmi.screens[0].objects if o.name == name)
            assert isinstance(obj, GraphicIndicatorLight)
            assert _wrong(picture, obj, on=False) < 0.12, name
