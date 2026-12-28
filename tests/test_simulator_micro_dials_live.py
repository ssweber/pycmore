"""Live tests of `bar` and `gauge` in the simulator of an EA3-T4CL, and after a move to a CM5-T4W.

They run `build_dials` of `tests/simulator_micro_project.py`. Each test compares the pixels of the panel with the part
of the scale that the number in the tag stands for. The places are those of the preview, so the tests also show that
the preview is right. The simulator of an EA3-T6CL shows only where the objects are.

The tests run only with ``PYCMORE_LIVE=1``. They need C-more Micro 4.51 and C-more 9.03. No panel has shown these
results.
"""

from __future__ import annotations

import math
import sys
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import cmore_simulator as cs  # noqa: E402
from simulator_programs import T4CL, T6CL  # noqa: E402

from pycmore import Tag, TagDataType  # noqa: E402
from pycmore.ea9._draw import Canvas  # noqa: E402
from pycmore.ea9._object import ProjectContents  # noqa: E402
from pycmore.ea9.kinds.meters import BarMeter  # noqa: E402
from pycmore.screens import (  # noqa: E402
    PANEL_EA3_4IN,
    PANEL_EA3_6IN,
    PLANT_LIGHT,
    bar,
    grid,
    panel,
    recipe_button,
    row,
    screen,
    write_micro,
)
from tests import simulator_micro_project as project  # noqa: E402
from tests.simulator_micro_project import (  # noqa: E402
    ARCS,
    BARS,
    FILLED,
    GAUGES,
    LOOKS,
    NEEDLE,
    PARTS,
    SCALES,
    SET,
    TRACK,
)
from tests.test_simulator_micro_live import MICRO, MOVED, _object, simulator  # noqa: E402

pytestmark = pytest.mark.cmore


# This test comes first, because it has its own C-more.
def test_the_edges_of_a_bar_and_a_gauge_on_an_ea3_t6cl_are_those_of_the_preview(
    tmp_path: Path,
) -> None:
    hmi = project.build_dials(PANEL_EA3_6IN)
    path = project.write(tmp_path, PANEL_EA3_6IN, project.build_dials)
    tags = hmi.tags.values()
    with cs.simulate(lambda s: s.open(path), hmi.screens, tags, tmp_path, program=T6CL) as running:
        for title in (BARS, GAUGES):
            running.open(title)
            picture = running.settle()
            obj = next(screen for screen in hmi.screens if screen.title == title).objects[0]
            rect, page = obj.rect, picture.at(319, 239)
            x, y = rect.x + rect.width // 2, rect.y + 1
            assert picture.at(rect.x + 1, y) != page != picture.at(x, rect.bottom - 2)
            assert picture.at(rect.right, y) == page == picture.at(x, rect.bottom)


GOALS = ((20, 70), (40, 40), (80, 30), (60, 120))
"""The number of the bar and that of its target. The last target is outside the range."""
LINE, ABOVE, TRACK_ABOVE = 24, 20, 7
_T = TagDataType
# Pairs of types for the tags of the bar and of its target that `write_micro` accepts.
PAIRS = [(t, t) for t in _T if t not in (_T.DISCRETE, _T.ASCII_STRING)]
PAIRS += [(_T.SIGNED_INT_16, _T.UNSIGNED_INT_32), (_T.UNSIGNED_INT_32, _T.SIGNED_INT_16)]


# This one has its own C-more too.
def test_the_target_line_and_the_colors_above_it_are_those_of_the_preview(tmp_path: Path) -> None:
    tags = [Tag(f"{kind}{n}", pair[n]) for pair in PAIRS for n in (0, 1) for kind in [_name(pair)]]
    look: Any = {"divisions.shown": False, "bar_color": FILLED, "track_color": TRACK}
    look |= {"target.color": LINE, "target.colors_above": True}
    look |= {"target.bar_color": ABOVE, "target.track_color": TRACK_ABOVE}
    with panel(PANEL_EA3_4IN, PLANT_LIGHT, tags=tags) as hmi:
        with screen(1, "Main", title_bar=False, gap=2, padding=2):
            with grid(5, gap=2):
                for n, pair in enumerate(PAIRS):
                    way: Any = ("up", "down", "left", "right")[n % 4]
                    follows = look | {"target.tag": f"{_name(pair)}1"}
                    size: dict[str, Any] = {"width": 90, "height": 70, "name": _name(pair)}
                    bar(
                        "",
                        tag=f"{_name(pair)}0",
                        limits=(0, 100),
                        look=way,
                        settings=follows,
                        **size,
                    )
                fixed = look | {"target.value": 40}
                size = {"width": 90, "height": 70, "name": "Fixed"}
                bar("", tag=tags[0], limits=(0, 100), settings=fixed, **size)
            with row(gap=2):
                for numbers in GOALS:
                    values = {tag.tag_name: numbers[int(tag.tag_name[-1])] for tag in tags}
                    recipe_button(str(numbers), values=values, width=110, height=44)
    path = tmp_path / "target.mgp"
    write_micro(path, hmi)
    bars = [obj for obj in hmi.screens[0].objects if isinstance(obj, BarMeter)]
    assert len(bars) == len(PAIRS) + 1
    with cs.simulate(lambda s: s.open(path), hmi.screens, tags, tmp_path, program=T4CL) as running:
        for number, goal in GOALS:
            running.press(str((number, goal)))
            picture = running.settle()
            for old in bars:
                tag = next(tag for tag in tags if tag.tag_name == old.tag)
                obj: Any = old.fitted(ProjectContents({tag.tag_name: tag}, None, True))
                track = obj.straight(obj._inside(Canvas(micro=True), obj.rect))
                box, lying = track.bar, track.lying
                x, y = box.x + box.width // 2, box.y + box.height // 2
                across = (
                    range(box.x + 1, box.right - 1) if lying else range(box.y + 1, box.bottom - 1)
                )
                points = [picture.at(n, y) if lying else picture.at(x, n) for n in across]
                target = 40 if obj.name == "Fixed" else goal
                fill, back = (ABOVE, TRACK_ABOVE) if number > target else (FILLED, TRACK)
                case = f"{obj.name}, {number}, {target}"
                line = [n for n, point in enumerate(points) if point == running.color(LINE)]
                assert {*points} - {running.color(LINE)} == {
                    running.color(fill),
                    running.color(back),
                }, case
                assert len(line) == (target <= 100), case
                if line:
                    part = line[0] / len(points)
                    assert (part if obj._forward() else 1 - part) == pytest.approx(
                        target / 100, abs=0.03
                    ), case


def _name(pair: tuple[TagDataType, TagDataType]) -> str:
    return "".join(f"{kind[0]}{kind[-2:]}" for kind in pair).upper()


@pytest.fixture(scope="module", params=[MICRO, MOVED])
def sim(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Generator[cs.Simulator]:
    out = tmp_path_factory.mktemp("simulator")
    with simulator(request.param, out, project.build_dials) as running:
        yield running


def _drawn(sim: cs.Simulator, screen: str, name: str) -> tuple[Any, Any]:
    """Return the object *name* as `draw_inside` gets it, and the box inside its frame."""
    obj = _object(sim, screen, name)
    micro = sim.program.exe != "EA-Run.exe"
    # `write_micro` writes the tag names in capitals, so the moved screens have those.
    tag = next(tag for tag in project.DIAL_TAGS if tag.tag_name.upper() == obj.tag.upper())
    obj = obj.fitted(ProjectContents({obj.tag: tag}, None, micro))
    return obj, obj._inside(Canvas(micro=micro), obj.rect)


def _filled(sim: cs.Simulator, screen: str, name: str) -> float:
    """Return which part of the bar *name* has the color of its number, from the end of the lowest one."""
    obj, box = _drawn(sim, screen, name)
    track, picture = obj.straight(box), sim.settle()
    bar, lying = track.bar, track.lying
    x, y = bar.x + bar.width // 2, bar.y + bar.height // 2
    colors = {sim.color(FILLED), sim.color(TRACK)}
    assert picture.at(x, y) in colors, name
    # The preview of a CM5 is several pixels off for a short bar, so the picture says where the bar ends.
    first = last = x if lying else y
    while picture.at(*((first - 1, y) if lying else (x, first - 1))) in colors:
        first -= 1
    while picture.at(*((last + 1, y) if lying else (x, last + 1))) in colors:
        last += 1
    if obj.micro:
        ends = (bar.x, bar.right) if lying else (bar.y, bar.bottom)
        assert (first, last + 1) == pytest.approx(ends, abs=3), name
    points = [picture.at(n, y) if lying else picture.at(x, n) for n in range(first, last + 1)]
    lit = [point == sim.color(FILLED) for point in points]
    # The number starts at one end, and the direction decides which one.
    assert sorted(lit, reverse=obj._forward()) == lit, name
    return sum(lit) / len(lit)


def _pointed(sim: cs.Simulator, screen: str, name: str) -> float:
    """Return which part of its arc the needle of the gauge *name* points at.

    That is less than 0 or more than 1 for a needle that is past an end.
    """
    obj, box = _drawn(sim, screen, name)
    dial, rect, picture = obj._arc(box), obj.rect, sim.settle()
    center = dial.x, dial.y
    needle = [
        (x, y)
        for y in range(rect.y, rect.bottom)
        for x in range(rect.x, rect.right)
        if picture.at(x, y) == sim.color(NEEDLE) and math.dist((x, y), center) > dial.radius * 0.5
    ]
    assert max(math.dist(point, center) for point in needle) > dial.radius * 0.7, name
    # The direction of the pixels counts, because the preview of a CM5 has the center some pixels off.
    mx, my = (sum(values) / len(needle) for values in zip(*needle, strict=True))
    across = sum((x - mx) ** 2 - (y - my) ** 2 for x, y in needle)
    turn = math.atan2(2 * sum((x - mx) * (y - my) for x, y in needle), across) / 2
    if math.cos(turn) * (mx - dial.x) + math.sin(turn) * (my - dial.y) < 0:
        turn += math.pi

    def away(part: float) -> float:
        x, y = dial.point(part, dial.radius)
        return abs(math.remainder(math.atan2(y - dial.y, x - dial.x) - turn, math.tau))

    return min((n / 100 for n in range(-50, 151)), key=away)


@pytest.mark.parametrize("button", PARTS)
def test_the_operator_sees_the_number_of_the_tag(sim: cs.Simulator, button: str) -> None:
    # A bar and a needle stop at the ends. A needle past an end would be a tenth away.
    part = min(max(PARTS[button], 0), 1)
    sim.open(SET)
    sim.press(button)
    sim.open(BARS)
    for tag in (*SCALES, "Tenths"):
        assert _filled(sim, BARS, f"BM_{tag}") == pytest.approx(part, abs=0.02), tag
    sim.open(GAUGES)
    for tag in (*SCALES, "Tenths"):
        assert _pointed(sim, GAUGES, f"AM_{tag}") == pytest.approx(part, abs=0.04), tag


def test_each_look_shows_a_quarter(sim: cs.Simulator) -> None:
    sim.open(SET)
    sim.press("Quarter")
    sim.open(LOOKS)
    for look in ("up", "down", "left"):
        assert _filled(sim, LOOKS, look) == pytest.approx(0.25, abs=0.03), look
    for name in ("Back", *(f"Arc {start} {sweep}" for start, sweep in ARCS)):
        # A needle here can be about 12 pixels long, and one pixel is then 0.05 of a quarter circle.
        assert _pointed(sim, LOOKS, name) == pytest.approx(0.25, abs=0.06), name


def test_the_zones_of_a_gauge_are_the_numbers_that_the_operator_sees(sim: cs.Simulator) -> None:
    sim.open(SET)
    sim.press("Low")
    sim.open(GAUGES)
    obj, box = _drawn(sim, GAUGES, "AM_Tenths")
    dial, picture, bands = obj._arc(box), sim.settle(), obj.bands()
    colors = [sim.color(n) for n in (obj.normal_color, *(band.color for band in bands.values()))]
    assert len({*colors}) == 3

    def seen(part: float) -> set[cs.Color]:
        """Return which of the three colors the arc has at *part*."""
        # The gauge of a CM5 can be half as large again as in the preview.
        points = (dial.point(part, dial.radius * n / 100) for n in range(80, 170, 2))
        return {picture.at(round(x), round(y)) for x, y in points} & {*colors}

    # The zones are 50 to 80 and 80 to 100 of the numbers that the operator sees.
    for part, color in ((0.45, 0), (0.55, 1), (0.75, 1), (0.85, 2)):
        assert seen(part) == {colors[color]}, part
