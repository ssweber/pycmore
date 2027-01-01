"""Live tests of ``Panel(exponents=False)`` in the simulators of C-more 9.03 and of the EA9 editor 6.80.

C-more opens a project of pycmore with the box Disable Exponent Notation checked, and imports a file without it. Each
number must show as in the preview, to the last character. `tests/test_ea9_exponents.py` has the numbers of one run.

There is one session for each program. The tests run only with ``PYCMORE_LIVE=1``. What a simulator shows is no proof
for a panel.
"""

from __future__ import annotations

import sys
import warnings
from collections.abc import Callable, Generator, Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any, NamedTuple

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import cmore_simulator as cs  # noqa: E402
from import_screens import import_screens  # noqa: E402

from pycmore import screens as sc  # noqa: E402
from pycmore.ea9._object import ProjectContents  # noqa: E402
from pycmore.ea9._rect import Rect  # noqa: E402
from pycmore.ea9.kinds.meters import AnalogMeter  # noqa: E402
from pycmore.ea9.kinds.numbers import Pointed, _Number  # noqa: E402
from pycmore.tags import Tag, TagDataType  # noqa: E402

from . import value_matrix as vm  # noqa: E402
from .value_parts import framed  # noqa: E402

pytestmark = pytest.mark.cmore

TAG = Tag("F", TagDataType.FLOATING_PT_32)
POINT, POINTS = "Point", 2
TAGS = [TAG, Tag("Other", TagDataType.FLOATING_PT_32), Tag(POINT, TagDataType.UNSIGNED_INT_16)]
"""Besides the tag of the objects, the one that an entry with a display tag writes, and one with the number of decimals."""
PLAIN: Any = {"title_bar": False, "padding": 0, "gap": 0}
VALUES = (
    *(
        0,
        0.02,
        -0.004,
        0.5,
        12.7,
        999_999,
        12_345_678,
        1e20,
        0.00006,
        -0.4,
        99.96,
        1234.567,
        -12.7,
        9_999_999,
        0.05,
    ),
    # With 0 to 3 decimals, each of these has 7 digits and a minus sign. So it fills the narrowest object.
    *(-8_888_888, -888_888.8, -88_888.88, -8888.888, -1e20),
)
LETTERS = "ABCDEFGHIJKLMNOPQRST"
FORMATS: tuple[tuple[int, int, dict[str, Any]], ...] = (
    *((7, places, {}) for places in range(4)),
    *((3, 0, {}), (4, 2, {}), (2, 1, {}), (5, 3, {})),
    (7, 1, {"comma_separator": True}),
    (7, 1, {"justify": "leading_zeros"}),
    (7, 1, {"justify": "trailing_spaces"}),
    (7, 1, {"prefix": "x", "suffix": "k"}),
    (
        *(7, 1),
        {
            "scaling.enabled": True,
            **{
                "scaling.plc1": 0,
                "scaling.plc2": 10,
                "scaling.display1": 0,
                "scaling.display2": 20,
            },
        },
    ),
    (7, 0, {"use_decimal_point_tag": True, "decimal_point_tag": POINT}),
)
"""The digits, the decimals and the other settings of the displays and the entries."""
NUMBERS = ("numeric_display", "numeric_entry")
SCALES = ("bar", "gauge", "slider")
IMPORTED = "Imported"


class Cell(NamedTuple):
    """An object, how large it is, and what adds it at a place."""

    size: tuple[int, int]
    add: Callable[[tuple[int, int, int, int]], None]


def numbers(function: str, program: str, *, narrow: bool) -> Iterator[Cell]:
    """Yield a cell for each of `FORMATS`. With *narrow*, it has the smallest width that pycmore accepts."""
    shown = (7, 1, {"use_display_tag": True, "display_tag": "F"})
    for digits, places, settings in (*FORMATS, *[shown] * (function == "numeric_entry")):

        def add(
            at: tuple[int, int, int, int],
            digits: int = digits,
            places: int = places,
            settings: dict[str, Any] = settings,
        ) -> None:
            getattr(sc, function)(
                "",
                tag="Other" if "display_tag" in settings else "F",
                digits=digits,
                # The point can come from a tag.
                decimals=None if "decimal_point_tag" in settings else places,
                settings=settings,
                style=sc.Style(frame="simple", font=vm.FONTS[program]),
                at=at,
            )

        width = 200
        if narrow:
            size = vm.PANELS[program]
            with sc.Panel(size, sc.PLANT_LIGHT, tags=TAGS, exponents=False) as hmi:
                with sc.Screen(1, "Alone", **PLAIN):
                    add((0, 0, width, 28))
            (obj,) = [each for each in hmi.screens[0].objects if isinstance(each, _Number)]
            known = {tag.tag_name: tag for tag in TAGS}
            contents = ProjectContents(known, None, panel=replace(size, exponents=False))
            width = obj.standard_width(1, contents)
            assert width < 200
        yield Cell((width, 28), add)


def scales(program: str) -> Iterator[Cell]:
    """Yield a bar, a gauge and a slider with digits, for each of some formats."""
    dial = (198, 180) if program == vm.EA9 else (158, 118)
    for function, size in zip(SCALES, ((200, 78), dial, (200, 100)), strict=True):
        for digits, places in ((7, 0), (7, 1), (7, 2), (3, 0)):

            def add(
                at: tuple[int, int, int, int],
                function: str = function,
                digits: int = digits,
                places: int = places,
            ) -> None:
                settings: dict[str, Any] = {
                    "divisions.tick_numbers": False,
                    "display.total_digits": digits,
                    "display.font": vm.FONTS[program],
                }
                getattr(sc, function)(
                    "", tag="F", limits=(0, 100), decimals=places, settings=settings, at=at
                )

            yield Cell(size, add)


def load_buttons() -> None:
    for n, value in enumerate(VALUES):
        values = {"F": value, POINT: POINTS}
        sc.recipe_button(LETTERS[n], values=values, at=(2 + 23 * n, 2, 22, 26))


def build(program: str) -> tuple[Any, Any]:
    """Return the panel of the project, and that of the file that C-more imports into it."""
    size, parts = vm.PANELS[program], {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for function in NUMBERS:
            parts[function] = [*numbers(function, program, narrow=False)]
            parts[f"narrow {function}"] = [*numbers(function, program, narrow=True)]
        parts["scales"] = [*scales(program)]
        with sc.Panel(size, sc.PLANT_LIGHT, tags=TAGS, exponents=False) as hmi:
            with sc.Screen(1, vm.CALIBRATION, **PLAIN):
                vm.calibration(program)
            number = 2
            for part, cells in parts.items():
                pages: list[list[tuple[Cell, tuple[int, int]]]] = [[]]
                x, y, high = 2, 32, 0
                for cell in cells:
                    if x + cell.size[0] > size.width - 2:
                        x, y, high = 2, y + high + 2, 0
                    if y + cell.size[1] > size.height - 2:
                        pages.append([])
                        x, y, high = 2, 32, 0
                    pages[-1].append((cell, (x, y)))
                    x, high = x + cell.size[0] + 2, max(high, cell.size[1])
                for n, page in enumerate(pages, 1):
                    with sc.Screen(number, f"{part} {n}", **PLAIN):
                        load_buttons()
                        for cell, at in page:
                            cell.add((*at, *cell.size))
                    number += 1
        # This panel shows exponents. The box of the project decides.
        with sc.Panel(size, sc.PLANT_LIGHT, tags=TAGS) as other, sc.Screen(90, IMPORTED, **PLAIN):
            load_buttons()
            style = sc.Style(frame="simple", font=vm.FONTS[program])
            sc.numeric_display("", tag="F", decimals=1, style=style, at=(2, 40, 200, 28))
    return hmi, other


@pytest.fixture(scope="module", params=[vm.CM5, vm.EA9])
def run(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory) -> Generator[Any]:
    program, out = request.param, tmp_path_factory.mktemp("exponents")
    hmi, other = build(program)
    project, source = out / "project.eap9", out / "source.eap9"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        sc.write_ea9(project, hmi)
        sc.write_ea9(source, other)

    def opened(session: Any) -> None:
        imported = source
        if program == vm.CM5:
            imported = out / "source.cmpv"
            session.open(source)
            session.save_as(imported)
            session.close()
        session.open(project)
        import_screens(session, imported, True)

    screens = (*hmi.screens, *other.screens)
    with cs.simulate(opened, screens, TAGS, out, program=vm.PROGRAMS[program]) as sim:
        sim.open(1)
        yield program, sim, vm.Reader(sim.settle())


def read(program: str, picture: cs.Picture, obj: Any, reader: vm.Reader) -> str:
    """Return the digits of *obj* in *picture*, without spaces."""
    if isinstance(obj, _Number):
        return reader.read(picture, vm.inside(obj, program))
    return reader.read(picture, box(picture, obj))


def box(picture: cs.Picture, obj: Any) -> Rect:
    """Return the inside of the box with the digits of a scale. Leave out the parts that can look like such a box."""
    rect = obj.rect
    if isinstance(obj, AnalogMeter):
        # The middle of the needle is below the digits.
        return framed(picture, Rect(rect.x, rect.y, rect.width, rect.height - 18))
    # The filled part of a bar and the handle of a slider are above the digits.
    return framed(picture, Rect(rect.x, rect.bottom - 30, rect.width, 30))


def preview(obj: Any, value: float) -> str:
    """Return the digits of the preview of *obj* with *value*, without spaces."""
    if getattr(obj, "use_decimal_point_tag", False):
        # The preview does not draw a point that comes from a tag.
        obj = replace(obj, use_decimal_point_tag=False, fractional_digits=POINTS)
    seen = replace(obj, seen={"F": value}, exponents=False)
    text = seen._digits() if isinstance(obj, _Number) else seen._digits_text()
    return text.replace(" ", "")


@pytest.mark.parametrize(
    "part", [*NUMBERS, *(f"narrow {each}" for each in NUMBERS), "scales", IMPORTED]
)
def test_each_number_shows_as_in_the_preview(run: Any, part: str) -> None:
    program, sim, reader = run
    pages = [s for s in sim.screens.values() if s.title.startswith(part)]
    assert pages
    faults = []
    for screen in pages:
        sim.open(screen.number)
        shown = [obj for obj in screen.objects if isinstance(obj, Pointed)]
        assert shown
        for letter, value in zip(LETTERS, VALUES, strict=True):
            sim.press(letter)
            sim.settle()
            picture = sim.picture(f"{screen.title}_{letter}".replace(" ", "_"))
            for obj in shown:
                if obj.scaling.enabled and abs(value) > 1e15:
                    # An EA9 panel shows the last 7 digits, and here they depend on how C-more rounds.
                    continue
                seen, wanted = read(program, picture, obj, reader), preview(obj, value)
                if seen != wanted:
                    faults.append((screen.title, obj.name, value, seen, wanted))
    assert faults == []
