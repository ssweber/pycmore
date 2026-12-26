"""Live tests of `trend` in the simulator of an EA3-T4CL, and after a move to a CM5-T4W.

They run `build_trends` of `tests/simulator_micro_project.py`. The simulator of an EA3-T6CL shows only where the
objects are.

The tests run only with ``PYCMORE_LIVE=1``. They need C-more Micro 4.51 and C-more 9.03. No panel has shown these
results.
"""

from __future__ import annotations

import math
import re
import sys
import time
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import cmore_simulator as cs  # noqa: E402
from simulator_programs import T4CL, T6CL  # noqa: E402

from pycmore.ea9._object import StyledObject  # noqa: E402
from pycmore.ea9.kinds.trends import LineTrendGraph  # noqa: E402
from pycmore.ea9.svg import to_svg  # noqa: E402
from pycmore.screens import PANEL_EA3_4IN, PANEL_EA3_6IN  # noqa: E402
from tests import simulator_micro_project as project  # noqa: E402
from tests.simulator_micro_project import KINDS, LEVEL, PARTS, PENS, SCALES  # noqa: E402
from tests.test_simulator_micro_live import MICRO, MOVED, _object, simulator  # noqa: E402

pytestmark = pytest.mark.cmore

# The panel reads the tag each second. In the simulator of an EA3-T4CL, it was each 1.2 seconds.
FEW_READINGS = 4


# This test comes first, because it has its own C-more.
@pytest.mark.parametrize(
    ("program", "size"),
    [(T4CL, PANEL_EA3_4IN), (T6CL, PANEL_EA3_6IN)],
    ids=["EA3-T4CL", "EA3-T6CL"],
)
def test_the_edges_and_the_axes_are_those_of_the_preview(
    tmp_path: Path, program: cs.Program, size: Any
) -> None:
    hmi = project.build_trends(size)
    path = project.write(tmp_path, size, project.build_trends)
    with cs.simulate(lambda s: s.open(path), hmi.screens, (), tmp_path, program=program) as running:
        for screen in hmi.screens:
            running.open(screen.number)
            picture = running.settle()
            page = picture.at(size.width - 2, size.height - 2)
            graphs = [obj for obj in screen.objects if isinstance(obj, LineTrendGraph)]
            # The preview draws both axes of a graph as one path.
            axes = re.findall(r'd="M(\d+) (\d+)v(\d+)h(\d+)"', to_svg(screen, size))
            assert len(graphs) == len(axes) > 0
            for obj, axis in zip(graphs, axes, strict=True):
                rect, x = obj.rect, obj.rect.x + 8
                y = rect.y + 24
                # The names of the lines are texts below the graph, and their names start with that of the graph.
                own = [each for each in screen.objects if str(each.name).startswith(obj.name)]
                bottom = max(each.rect.bottom for each in own if isinstance(each, StyledObject))
                assert picture.at(rect.x, y) != page != picture.at(x, bottom - 1), obj.name
                assert picture.at(rect.right, y) == page == picture.at(x, bottom), obj.name
                ink = running.color(obj.axis_color or 0)
                left, top, high, wide = map(int, axis)
                for dx, dy in ((0, high // 3), (wide // 3, high)):
                    assert ink in {
                        picture.at(left + dx + a, top + dy + b)
                        for a, b in ((0, 0), (-1, 0), (0, -1))
                    }, obj.name


@pytest.fixture(scope="module", params=[MICRO, MOVED])
def where(request: pytest.FixtureRequest) -> str:
    return request.param


@pytest.fixture(scope="module")
def sim(where: str, tmp_path_factory: pytest.TempPathFactory) -> Generator[cs.Simulator]:
    out = tmp_path_factory.mktemp("simulator")
    with simulator(where, out, project.build_trends) as running:
        yield running


def _line(sim: cs.Simulator, screen: str, name: str, number: int = 0) -> dict[int, int]:
    """Return the height of line *number* of the trend *name* at each x that has it.

    A height is the distance in pixels from the lower edge of the object.
    """
    obj = _object(sim, screen, name)
    rect, wanted, picture = obj.rect, sim.color(obj.line_colors[number]), sim.picture()
    found = {
        x: [rect.bottom - y for y in range(rect.y, rect.bottom) if picture.at(x, y) == wanted]
        for x in range(rect.x, rect.right)
    }
    return {x: sum(heights) // len(heights) for x, heights in found.items() if heights}


def _press(sim: cs.Simulator, part: str) -> None:
    sim.press(part)
    time.sleep(1.2 * FEW_READINGS)


def _newest(sim: cs.Simulator, name: str) -> tuple[int, int]:
    """Return the x and the height of the newest point of the trend *name*."""
    return max(_line(sim, KINDS, name).items())


def test_the_line_is_at_the_height_of_the_number(sim: cs.Simulator, where: str) -> None:
    sim.open(KINDS)
    heights: dict[str, dict[str, int]] = {}
    for part in ("Low", "High", "Quarter"):
        _press(sim, part)
        heights[part] = {name: _newest(sim, f"TR_{name}")[1] for name in SCALES}
    for name in SCALES:
        low, high, quarter = (heights[part][name] for part in ("Low", "High", "Quarter"))
        assert (quarter - low) / (high - low) == pytest.approx(PARTS["Quarter"], abs=0.05), name
        if where == MICRO:
            # The chart ends 9 pixels above the lower edge and 5 below the upper one.
            rect = _object(sim, KINDS, f"TR_{name}").rect
            assert (low, high) == pytest.approx((9, rect.height - 5), abs=2), name


def test_the_line_of_a_micro_stays_at_the_edge_past_a_limit(sim: cs.Simulator, where: str) -> None:
    sim.open(KINDS)
    for limit, past in (("High", "Above"), ("Low", "Below")):
        _press(sim, limit)
        x, height = _newest(sim, "TR_S16")
        _press(sim, past)
        later, still = _newest(sim, "TR_S16")
        stays = later >= x and abs(still - height) <= 1
        # The line of a CM5 leaves the graph, and its last point moves to the left.
        assert stays == (where == MICRO), past


def test_a_trigger_tag_adds_a_point_to_each_line(sim: cs.Simulator, where: str) -> None:
    sim.open(PENS)
    sim.press("Numbers")
    sim.open(LEVEL)
    sim.open(PENS)
    lengths = []
    for _ in range(6):
        sim.press("Add")
        time.sleep(1.5)
        lengths.append(len(_line(sim, PENS, "TR_Pens")))
    # The tag is on after the first press, off after the second, and so on.
    assert lengths[0] == lengths[1] < lengths[2] == lengths[3] < lengths[4] == lengths[5]
    # One point draws no line. A Micro has its first point when the screen opens.
    assert (lengths[0] > 0) == (where == MICRO)
    tank, set_point = ({*_line(sim, PENS, "TR_Pens", n).values()} for n in (0, 1))
    # 200 is above 0 on the scale of -100 to 300, by half of its height.
    assert min(tank) > max(set_point) + 20


def test_each_line_has_its_name_below_the_graph(sim: cs.Simulator) -> None:
    sim.open(PENS)
    picture = sim.settle()
    obj = _object(sim, PENS, "TR_Pens")
    colors = [sim.color(number) for number in obj.line_colors]
    areas = [_object(sim, PENS, f"TR_Pens_Line{n}").rect for n in (1, 2)]
    for area, color in zip(areas, colors, strict=True):
        seen = {
            picture.at(x, y) for x in range(area.x, area.right) for y in range(area.y, area.bottom)
        }
        # A CM5 blends the edges of a letter with the color behind it.
        assert min(math.dist(each, color) for each in seen) < 30


def test_the_graph_of_a_micro_starts_again_when_its_screen_opens(
    sim: cs.Simulator, where: str
) -> None:
    sim.open(LEVEL)
    sim.wait("The trend draws no line", lambda: len(_line(sim, LEVEL, "TR_Level")) > 60, timeout=20)
    before = len(_line(sim, LEVEL, "TR_Level"))
    sim.open(PENS)
    time.sleep(3)
    sim.open(LEVEL)
    after = len(_line(sim, LEVEL, "TR_Level"))
    assert (after < before) == (where == MICRO)
