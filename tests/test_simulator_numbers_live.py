"""Live tests of numbers with a point in the simulators of C-more 9.03 and of the EA9 editor 6.80.

Each object with a Floating_PT_32 tag stands next to the same object with a tag that holds whole numbers, whose point
`decimals` puts in. The whole number is right in both simulators without the setting Data Type, so it shows what the other
one must look like. The tests run only with ``PYCMORE_LIVE=1``. What a simulator shows is no proof for a panel.
"""

from __future__ import annotations

import sys
import time
import warnings
from collections.abc import Generator
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import cmore_simulator as cs  # noqa: E402
import simulator_programs as programs  # noqa: E402

from pycmore.ea9.objects import Screen as Plain  # noqa: E402
from pycmore.ea9.objects import StyledObject  # noqa: E402
from pycmore.screens import (  # noqa: E402
    PANEL_4IN,
    PLANT_LIGHT,
    Panel,
    Screen,
    bar,
    gauge,
    numeric_display,
    numeric_entry,
    recipe_button,
    row,
    slider,
    trend,
    up_down,
    write_ea9,
)
from pycmore.tags import Tag, TagDataType  # noqa: E402

from .test_simulator_live import import_project, line  # noqa: E402

pytestmark = pytest.mark.cmore

FLOAT, WHOLE = TagDataType.FLOATING_PT_32, TagDataType.SIGNED_INT_32
PLACES = range(4)
VALUES = tuple(map(Decimal, ("12.7", "-12.7", "0.04", "-0.256", "1234.567", "0")))
TYPED = tuple(map(Decimal, ("-12", "-12.5", "0.04", "-0.256", "-20", "125")))
STEPPED = Decimal("14.2")
TAGS = [
    *(Tag(name, FLOAT) for name in ("F", "Got", *(f"T{n}" for n in PLACES))),
    *(Tag(name, WHOLE) for name in ("Want", "Scaled_Want", *(f"W{n}" for n in PLACES))),
]
SHOW, ENTER, BARS, GAUGES, SLIDERS, TRENDS, TYPE = range(10, 17)
SCALED: Any = {
    "scaling.enabled": True,
    "scaling.plc1": -100,
    "scaling.plc2": 100,
    "scaling.display1": -1000,
    "scaling.display2": 1000,
}


def whole(value: Decimal, places: int) -> int:
    return round(value.scaleb(places))


def set_buttons(values: tuple[Decimal, ...], **options: Any) -> None:
    with row(gap=2):
        for value in values:
            wanted = {f"W{n}": whole(value, n) for n in PLACES}
            wanted |= {"Want": whole(value, 3), "Scaled_Want": whole(value, 2)}
            recipe_button(f"{value}", values={"F": value, "Got": value, **wanted}, **options)


def build() -> Any:
    size: Any = {"width": 115, "height": 52}
    options: Any = {"title_bar": False, "padding": 2, "gap": 2}
    with warnings.catch_warnings(), Panel(PANEL_4IN, PLANT_LIGHT, tags=TAGS) as hmi:
        warnings.simplefilter("ignore")
        for number, add in ((SHOW, numeric_display), (ENTER, numeric_entry)):
            with Screen(number, add.__name__, **options):
                set_buttons(VALUES, width=76, height=36)
                for tag in ("F", "W"):
                    with row(gap=2):
                        for n in PLACES:
                            name = tag if tag == "F" else f"W{n}"
                            add("N", tag=name, name=f"{tag} {n}", decimals=n, digits=7, **size)
                with row(gap=2):
                    # 0.1 of the tag is 1 on the panel, so 12.7 shows as 127.0.
                    add(
                        "S", tag="F", name="F scaled", decimals=1, digits=6, settings=SCALED, **size
                    )
                    add("S", tag="Scaled_Want", name="W scaled", decimals=1, digits=6, **size)
        limits: Any = {"limits": (-20, 20), "decimals": 1}
        for number, look, high in ((BARS, bar, 100), (GAUGES, gauge, 200), (SLIDERS, slider, 107)):
            with Screen(number, look.__name__, **options):
                set_buttons(VALUES[:2], width=76, height=36)
                with row(gap=2):
                    for tag in ("F", "W1"):
                        name = f"{look.__name__} {tag}"
                        # With the same digits, the boxes for the number have the same width.
                        settings: Any = {"display.total_digits": 7}
                        look(
                            "N",
                            tag=tag,
                            name=name,
                            width=236,
                            height=high,
                            settings=settings,
                            **limits,
                        )
        with Screen(TRENDS, "Trends", **options):
            set_buttons(VALUES[:2], width=76, height=36)
            with row(gap=2):
                for tag in ("F", "W0"):
                    name = f"trend {tag}"
                    trend(
                        "N", tag=tag, name=name, limits=(-20, 20), minutes=1, width=236, height=200
                    )
        with Screen(TYPE, "Typing", **options):
            set_buttons((*TYPED, STEPPED), width=64, height=36)
            with row(gap=2):
                for n in PLACES:
                    numeric_entry(f"E{n}", tag=f"T{n}", decimals=n, digits=7, **size)
            with row(gap=2):
                for n in PLACES:
                    numeric_display("N", tag=f"T{n}", name=f"Got {n}", decimals=3, digits=7, **size)
            with row(gap=2):
                numeric_display("N", tag="Want", name="Want", decimals=3, digits=7, **size)
                numeric_display("N", tag="F", name="Stepped", decimals=3, digits=7, **size)
                up_down("Step", tag="F", step=Decimal("0.5"), width=115, height=70)
    return hmi


@pytest.fixture(scope="module", params=["9.03", "6.80"])
def sim(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Generator[cs.Simulator]:
    out, ea9 = tmp_path_factory.mktemp("numbers"), request.param == "6.80"
    hmi = build()
    write_ea9(out / "numbers.eap9", hmi)
    screens = hmi.screens if ea9 else (Plain(1, "Screen 1"), *hmi.screens)

    def opened(session: Any) -> None:
        if ea9:
            session.open(out / "numbers.eap9")
        else:
            import_project(session, out / "numbers.eap9")

    program = programs.EA9 if ea9 else programs.CM5
    with cs.simulate(opened, screens, TAGS, out, program=program) as running:
        yield running


def same(sim: cs.Simulator, first: str, second: str, columns: int = 0) -> bool:
    """Return whether two objects of the same size have equal pixels, except in at most *columns* columns."""
    sim.settle()
    one, two = sim.pixels(first), sim.pixels(second)
    pixel = len(cs.WHITE)
    differ = {
        n // pixel for a, b in zip(one, two, strict=True) for n in range(len(a)) if a[n] != b[n]
    }
    return len(differ) <= columns


@pytest.mark.parametrize("screen", [SHOW, ENTER], ids=["display", "entry"])
def test_a_floating_point_number_shows_with_each_number_of_decimals(
    sim: cs.Simulator, screen: int
) -> None:
    sim.open(screen)
    seen = set()
    for value in VALUES:
        sim.press(f"{value}")
        for n in PLACES:
            # A number that is not 0 and has only zeros in its decimals shows with an exponent.
            if value and not whole(value, n):
                assert not same(sim, f"F {n}", f"W {n}")
            else:
                assert same(sim, f"F {n}", f"W {n}"), (value, n)
            seen.add(b"".join(sim.pixels(f"W {n}")))
        assert same(sim, "F scaled", "W scaled"), value
    assert len(seen) > 12  # The pictures are not all of an empty object.


def digits(sim: cs.Simulator, name: str) -> list[bytes]:
    """Return the pixels of the number in the box below a bar, without the free space beside it.

    The list is empty if the picture does not show the two sides of the box and a number between them.
    """
    rows = sim.pixels(name)[78:94]
    points = [[row[n : n + 3] for n in range(0, len(row), 3)] for row in rows]
    dark = [[sum(point) < 200 for point in column] for column in zip(*points, strict=True)]
    # Only the two sides of the box are dark from the top to the bottom.
    sides = [n for n, column in enumerate(dark) if all(column)]
    ink = [n for n in range(sides[0] + 1, sides[1]) if any(dark[n])] if len(sides) == 2 else []
    return [row[3 * ink[0] : 3 * ink[-1] + 3] for row in rows] if ink else []


def test_a_bar_shows_a_floating_point_number(sim: cs.Simulator) -> None:
    sim.open(BARS)
    found = []
    for value in VALUES[:2]:
        sim.press(f"{value}")
        # In 6.80, the two bars do not have the same length, so only the numbers can be equal. One picture of many had
        # more dark columns than the two sides, so the test waits for a picture of the whole box.
        sim.wait(
            f"two bars with {value}",
            lambda: digits(sim, "bar F") == digits(sim, "bar W1") != [],
        )
        found.append(digits(sim, "bar W1"))
    assert found[0] != found[1]


@pytest.mark.parametrize("screen", [GAUGES, SLIDERS], ids=["gauge", "slider"])
def test_a_scale_shows_a_floating_point_number(sim: cs.Simulator, screen: int) -> None:
    sim.open(screen)
    name = {GAUGES: "gauge", SLIDERS: "slider"}[screen]
    pictures = set()
    for value in VALUES[:2]:
        sim.press(f"{value}")
        # In 9.03, a mark of the second gauge is one pixel further to the left. A digit has more columns.
        assert same(sim, f"{name} F", f"{name} W1", columns=2), value
        pictures.add(b"".join(sim.pixels(f"{name} F")))
    assert len(pictures) == 2


def test_a_trend_draws_a_floating_point_number(sim: cs.Simulator) -> None:
    sim.open(TRENDS)
    rects = [
        obj.rect
        for obj in sim.screens[TRENDS].objects
        if isinstance(obj, StyledObject) and obj.name.startswith("trend ")
    ]
    ends = []
    for value in VALUES[:2]:
        sim.press(f"{value}")
        time.sleep(4)
        lines = [line(sim, (r.x + 30, r.y + 30, r.right - 4, r.bottom - 25)) for r in rects]
        assert all(lines), value
        # The other tag has the next whole number.
        assert lines[0][-1] == pytest.approx(lines[1][-1], abs=3), value
        ends.append(lines[0][-1])
    assert ends[0] > ends[1] + 40


def test_a_typed_number_goes_into_the_tag_as_it_is(sim: cs.Simulator) -> None:
    sim.open(TYPE)
    for entry, value in (
        (0, "-12"),
        (1, "-12.5"),
        (2, "0.04"),
        (3, "-0.256"),
        (1, "-20"),
        (1, "125"),
    ):
        sim.press(value)
        assert sim.type(f"E{entry}", value), (entry, value)
        assert same(sim, f"Got {entry}", "Want"), (entry, value)


def test_a_step_changes_a_floating_point_number(sim: cs.Simulator) -> None:
    sim.open(TYPE)
    sim.press(f"{STEPPED}")
    wanted = sim.pixels("Want")
    assert sim.pixels("Stepped") == wanted
    for part in ((0.25, 0.7), (0.75, 0.7)):
        for _ in range(3):
            sim.press("Step", part=part)
        sim.settle()
        # Three steps to one side, and three back.
        assert (sim.pixels("Stepped") == wanted) == (part[0] > 0.5)
