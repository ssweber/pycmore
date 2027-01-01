"""Live tests of the numbers that objects show, compare and write, for every type of tag.

`value_matrix` has the table and says how it is made, and `value_parts` has the screens. The tests run in the simulators
of C-more 9.03, of the EA9 editor 6.80 and of C-more Micro 4.51, in one session for each. In 9.03, two more sessions have
the screens that the Screen List of the first one cannot reach. A session has only the screens of the tests that run.
This runs the bars in 9.03 only:

    pytest tests/test_simulator_values_live.py -k "9.03 and bar"

The tests run only with ``PYCMORE_LIVE=1``. What a simulator shows is no proof for a panel.
"""

from __future__ import annotations

import sys
import time
import warnings
from collections.abc import Callable, Generator
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import cmore_simulator as cs  # noqa: E402

from pycmore.ea9._object import StyledObject, get_field  # noqa: E402
from pycmore.ea9.objects import Screen as Plain  # noqa: E402
from pycmore.screens import write_ea9, write_micro  # noqa: E402
from pycmore.tags import TagDataType  # noqa: E402

from . import value_matrix as vm  # noqa: E402
from . import value_parts as parts  # noqa: E402
from .test_simulator_live import drag_slider, import_project  # noqa: E402

pytestmark = pytest.mark.cmore

T = TagDataType
UP, DOWN = (0.25, 0.7), (0.75, 0.7)
STARTS = 6
"""How many numbers an `up_down` starts from: the ones nearest to 0 and to the ends of its type."""
BOXES = (vm.NOTE, vm.LOADED)
"""The bits that the part "signals" shows."""


class Run:
    """A simulator with the screens of some parts."""

    def __init__(self, sim: cs.Simulator, project: parts.Project) -> None:
        self.sim, self.project = sim, project
        sim.open(vm.CALIBRATION)
        self.reader = vm.Reader(sim.settle())

    def pages(self, part: str) -> list[parts.Page]:
        """Return the screens of *part*. A C-more Micro has none for some of them."""
        found = [page for page in self.project.pages if page.part == part]
        if not found:
            pytest.skip(f"A C-more Micro has no {part}.")
        return found

    def look(self, page: parts.Page, name: str, picture: cs.Picture) -> vm.Look:
        """Return what `value_matrix.Part.fault` needs to know about the object *name* of *page*."""
        (obj,) = [o for o in self.sim.screens[page.number].objects if o.name == name]
        assert isinstance(obj, StyledObject)
        return vm.Look(self.project.program, picture, obj, self.reader)

    def load(self, value: float, data_type: TagDataType) -> None:
        """Press the button that writes *value* into the tag of *data_type*."""
        self.sim.press(vm.LOADS[vm.VALUES[data_type].index(value)])

    def got(self, page: parts.Page, data_type: TagDataType, value: float) -> str | None:
        """Say what the display of *data_type* on *page* shows instead of *value*, or return None."""
        (cell,) = [c for c in page.cells if c.name == f"got {vm.short(data_type)}"]
        assert isinstance(cell, vm.Cell)
        return cell.differs(self.look(page, cell.name, self.sim.settle()), value)


@contextmanager
def started(project: parts.Project, out: Path) -> Generator[Run]:
    """Start the simulator with *project*. *out* is a folder for the pictures."""
    program = project.program
    path = out / ("values.mgp" if program == vm.MICRO else "values.eap9")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        write: Any = write_micro if program == vm.MICRO else write_ea9
        write(path, project.screens, project.tags)
    screens: tuple[Any, ...] = project.screens
    if program == vm.CM5:
        screens = (Plain(1, "Screen 1"), *screens)

    def opened(session: Any) -> None:
        if program == vm.CM5:
            import_project(session, path)
        else:
            session.open(path)

    with cs.simulate(opened, screens, project.tags, out, program=vm.PROGRAMS[program]) as running:
        yield Run(running, project)


@pytest.fixture(scope="module", params=list(vm.PANELS))
def run_with(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Generator[Callable[[str], Run]]:
    """Return a function that returns the run with the screens of a part. It ends the run before."""
    program = request.param
    asked = {
        mark.args[0]
        for item in request.session.items
        if item.path == Path(__file__) and f"[{program}" in item.name
        for mark in item.iter_markers("part")
    }
    projects = parts.sessions(program, asked)
    of_part = {page.part: project for project in projects for page in project.pages}
    with ExitStack() as running:
        now: Run | None = None

        def run_with(part: str) -> Run:
            nonlocal now
            # A C-more Micro has no screens for some parts, and `Run.pages` skips their tests.
            project = of_part.get(part, now.project if now else projects[0])
            if now is None or now.project is not project:
                now = None
                running.close()
                now = running.enter_context(started(project, tmp_path_factory.mktemp("values")))
            return now

        yield run_with


@pytest.fixture
def run(request: pytest.FixtureRequest, run_with: Callable[[str], Run]) -> Run:
    (mark,) = request.node.iter_markers("part")
    return run_with(mark.args[0])


def part(name: str) -> Any:
    return pytest.param(name, marks=pytest.mark.part(name))


# ---------------------------------------------------------------- shown numbers

SHOWN = (
    "display",
    "entry",
    "visible",
    "states",
    "pictures",
    "shapes",
    "bar",
    "ring",
    "gauge",
    "slider",
    "old",
    "zones",
    "wheels",
    "ticks",
    "formats",
    "focused",
)


@pytest.mark.parametrize("shown", map(part, SHOWN))
def test_each_object_shows_the_number_of_its_tag(run: Run, shown: str) -> None:
    faults, blind = {}, []
    for page in run.pages(shown):
        run.sim.open(page.number)
        pictures = []
        # The numbers of a scale do not follow the tag.
        for load in vm.LOADS[:1] if shown == "ticks" else vm.LOADS:
            run.sim.press(load)
            pictures.append(run.sim.picture(f"{page.title} {load}".replace(" ", "_")))
        for cell in page.cells:
            looks = [run.look(page, cell.name, picture) for picture in pictures]
            wrong = [fault for load, look in enumerate(looks) if (fault := cell.fault(look, load))]
            if wrong:
                faults[cell.name] = wrong
            # If a cell takes the picture of each number for that of the next one, the test sees nothing.
            if shown != "ticks" and not any(
                cell.fault(look, (load + 1) % len(looks)) for load, look in enumerate(looks)
            ):
                blind.append(cell.name)
    assert faults == {}
    assert blind == []


@pytest.mark.part("copied")
def test_a_button_copies_a_number_of_each_type(run: Run) -> None:
    (page,) = run.pages("copied")
    run.sim.open(page.number)
    faults = []
    for n, load in enumerate(vm.LOADS):
        run.sim.press(load)
        run.sim.press("Copy")
        faults += [(t, wrong) for t in vm.TYPES if (wrong := run.got(page, t, vm.VALUES[t][n]))]
        (words,) = [cell for cell in page.cells if isinstance(cell, parts.Words)]
        if wrong := words.fault(run.look(page, words.name, run.sim.settle()), n):
            faults.append((words.data_type, wrong))
    assert faults == []


# ---------------------------------------------------------------- written numbers

_WHOLE = {
    t: [(str(end), end) for end in ends] + [(str(ends[1] + 1), None)]
    for t, ends in vm.WHOLE_NUMBERS.items()
}
TYPED: dict[Any, list[tuple[str, float | None]]] = {
    **_WHOLE,
    T.FLOATING_PT_32: [("-999.999", -999.999), ("1234.567", 1234.567), ("0.001", 0.001)],
}
"""The keys, and the number in the tag after them. None stands for a number that C-more must not accept."""


@pytest.mark.part("typed")
@pytest.mark.parametrize("data_type", vm.TYPES)
def test_a_typed_number_is_in_the_tag(run: Run, data_type: TagDataType) -> None:
    page = next(p for p in run.pages("typed") if f"got {vm.short(data_type)}" in str(p.cells))
    run.sim.open(page.number)
    run.sim.press("A")
    before, faults = 0.0, []
    for keys, wanted in TYPED[data_type]:
        taken = run.sim.type(vm.short(data_type), keys)
        if wanted is None and taken and run.project.program == vm.EA9:
            # The keypad of the EA9 editor ignores a digit that it has no room for, and shows the number without it.
            wanted = int(keys[:-1])
        before = before if wanted is None else wanted
        if taken != (wanted is not None) or run.got(page, data_type, before):
            faults.append((keys, taken, run.got(page, data_type, before)))
    assert faults == []


@pytest.mark.part("stepped")
@pytest.mark.parametrize("data_type", vm.TYPES)
def test_an_up_down_stops_at_the_ends_of_each_type(run: Run, data_type: TagDataType) -> None:
    page = next(p for p in run.pages("stepped") if f"got {vm.short(data_type)}" in str(p.cells))
    run.sim.open(page.number)
    low, high = vm.WHOLE_NUMBERS.get(data_type, (-(10**9), 10**9))
    faults = []
    for start in sorted(vm.VALUES[data_type], key=lambda n: min(n - low, high - n, abs(n)))[
        :STARTS
    ]:
        for place, step in ((UP, 1), (DOWN, -1)):
            run.load(start, data_type)
            run.sim.press(vm.short(data_type), part=place)
            wanted = min(max(start + step, low), high)
            if wrong := run.got(page, data_type, wanted):
                faults.append((start, step, wrong))
    assert faults == []


@pytest.mark.part("summed")
@pytest.mark.parametrize("data_type", vm.TYPES)
def test_an_up_down_adds_to_the_number_of_another_tag(run: Run, data_type: TagDataType) -> None:
    page = next(p for p in run.pages("summed") if f"got {vm.short(data_type)}" in str(p.cells))
    run.sim.open(page.number)
    low, high = vm.WHOLE_NUMBERS.get(data_type, (-(10**9), 10**9))
    faults = []
    for load, name in enumerate(vm.LOADS[:STARTS]):
        for place, step in ((UP, 1), (DOWN, -1)):
            run.sim.press(name)
            run.sim.press(vm.short(data_type), part=place)
            wanted = min(max(vm.next_to(data_type, load) + step, low), high)
            if wrong := run.got(page, data_type, wanted):
                faults.append((name, step, wrong))
    assert faults == []


@pytest.mark.part("chosen")
@pytest.mark.parametrize("data_type", parts.CHOICES)
def test_each_button_of_a_selector_writes_its_number(run: Run, data_type: TagDataType) -> None:
    page = next(p for p in run.pages("chosen") if f"got {vm.short(data_type)}" in str(p.cells))
    run.sim.open(page.number)
    count, faults = parts.buttons_of(data_type), []
    # A number that has bits above those of the buttons. A press must clear them.
    other = max(map(int, vm.VALUES[data_type]), key=abs)
    kept = 0
    (selector,) = [c for c in page.cells if c.name == f"selector {vm.short(data_type)}"]
    if said := vm.said(selector, run.project.program):
        assert "a press changes only the lower 16 bits of the tag" in " ".join(said)
        kept = other >> 16 << 16
        assert kept, "The warning is about no number here."
    for button in range(count):
        run.load(other, data_type)
        run.sim.press(vm.short(data_type), part=((button + 0.5) / count, 0.7))
        if wrong := run.got(page, data_type, kept + 2**button):
            faults.append((button, wrong))
    assert faults == []


@pytest.mark.part("dragged")
@pytest.mark.parametrize("data_type", vm.TYPES)
def test_a_slider_writes_both_ends_of_its_range(run: Run, data_type: TagDataType) -> None:
    page = next(p for p in run.pages("dragged") if f"got {vm.short(data_type)}" in str(p.cells))
    run.sim.open(page.number)
    (slider,) = [c for c in page.cells if isinstance(c, parts.Dial) and c.data_type == data_type]
    run.sim.press("A")
    faults = []
    for end, wanted in zip((1, 0), reversed(slider.ends()), strict=True):
        look = run.look(page, slider.name, run.sim.settle())
        left, right, handle, middle = slider.track(look)
        # The finger goes past the end of the track.
        there = right + 12 if end else left - 12
        drag_slider(run.sim, (round(handle), middle), (there, middle))
        if wrong := run.got(page, data_type, wanted):
            faults.append((end, wrong))
    assert faults == []


# ---------------------------------------------------------------- recorded numbers


@pytest.mark.part("trend")
def test_a_trend_draws_the_number_of_each_type(run: Run) -> None:
    faults = []
    for page in run.pages("trend"):
        run.sim.open(page.number)
        heights: dict[str, list[tuple[float, float]]] = {cell.name: [] for cell in page.cells}
        for load, name in enumerate(vm.LOADS[:STARTS]):
            run.sim.press(name)
            # The panel records once a second.
            time.sleep(2.5)
            picture = run.sim.settle()
            for cell in page.cells:
                assert isinstance(cell, parts.Trend)
                height = cell.height(run.look(page, cell.name, picture))
                heights[cell.name].append((cell.part(load), height))
        for name, found in heights.items():
            # The highest and the lowest number say where the two ends of the scale are.
            (low, first), (high, last) = min(found), max(found)
            whole = (last - first) / (high - low)
            assert whole > 40, name
            faults += [
                (name, part, height)
                for part, height in found
                if abs(first + (part - low) * whole - height) > 3
            ]
    assert faults == []


# ---------------------------------------------------------------- bits between the panel and the PLC


@pytest.mark.part("signals")
def test_the_panel_and_the_plc_tell_each_other_with_bits(run: Run) -> None:
    (page,) = run.pages("signals")
    run.sim.open(page.number)

    def seen() -> dict[str, bool]:
        """Return which bits are on, and which entry has the focus."""
        picture = run.sim.settle()
        looks = {name: run.look(page, name, picture) for name in ("Number", "Text", *BOXES)}
        found = {name: parts.has_focus(look) for name, look in looks.items()}
        for name in BOXES:
            look = looks[name]
            rect = look.obj.rect
            at = look.picture.at(rect.x + rect.width // 2, rect.y + rect.height // 2)
            found[name] = at == look.color(get_field(look.obj, "on_color"))
        return found

    nothing = {"Number": False, "Text": False, vm.NOTE: False, vm.LOADED: False}
    assert seen() == nothing
    # An entry sets its bit after the operator enters a number, and the answer clears it. The simulator of the EA9
    # editor draws nothing while it waits, so there the answer comes first.
    waits = run.project.program == vm.CM5
    if not waits:
        run.sim.press("Yes")
    run.sim.type("Ask", "12")
    if waits:
        assert seen() == nothing | {vm.NOTE: True, "Number": True}
        run.sim.press("Yes")
    assert seen() == nothing
    run.sim.press("Quiet")
    # A bit presses a recipe button.
    run.sim.press("Go")
    loaded = nothing | {vm.LOADED: True, "Text": True}
    assert seen() == loaded
    # With the answer, a recipe button clears its bit. Without it, a CM5 panel waits and takes no press.
    run.sim.press("Yes")
    run.sim.press("Tell")
    assert seen() == loaded
    if waits:
        run.sim.press("Quiet")
        run.sim.press("Tell")
        assert seen()[vm.NOTE]
