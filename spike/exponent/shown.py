"""Show Floating_PT_32 numbers in a simulator, with "Disable Exponent Notation" checked and not checked.

    python spike/exponent/shown.py 9.03|6.80 on|off OUT

OUT gets a picture of each screen for each number, and `texts.json` with the texts of the entries and the displays.
The simulator opens the `.eap9` file itself, and imports nothing.
"""

from __future__ import annotations

import json
import sys
import warnings
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "devtools"), str(Path(__file__).parent)]

import cmore_simulator as cs  # noqa: E402
from box import set_box  # noqa: E402

from pycmore import screens as sc  # noqa: E402
from pycmore.ea9._records import (  # noqa: E402
    ObjectRecord,
    Property,
    format_project,
    parse_project,
)
from pycmore.ea9.kinds import CLASSES  # noqa: E402
from pycmore.tags import Tag, TagDataType  # noqa: E402
from tests import value_matrix as vm  # noqa: E402

VALUES = (0, 0.02, -0.004, 0.5, 12.7, 999999, 12345678, 1e20)
VALUES += (0.00006, -0.4, 99.96, 1234.567, -12.7, 9999999, 0.05)
NAME = 0x61F6
LETTERS = "ABCDEFGHIJKLMNO"
TAGS = [Tag("F", TagDataType.FLOATING_PT_32)]
SEVEN = [(7, places) for places in range(4)]
FEW = [(3, 0), (4, 2), (2, 1), (5, 3)]
EXTRA: list[tuple[str, dict[str, Any]]] = [
    ("commas", {"comma_separator": True}),
    ("zeros", {"justify": "leading_zeros"}),
    ("left", {"justify": "trailing_spaces"}),
    ("ends", {"prefix": "x", "suffix": "k"}),
]

Placed = tuple[str, tuple[int, int], Any]


def numbers(function: str, program: str) -> Iterator[Placed]:
    def cell(name: str, digits: int, places: int, settings: dict[str, Any]) -> Placed:
        def add(rect: tuple[int, int, int, int]) -> None:
            style = sc.Style(frame="simple", font=vm.FONTS[program])
            getattr(sc, function)(
                "",
                tag="F",
                name=name,
                digits=digits,
                decimals=places,
                settings=settings,
                style=style,
                at=rect,
            )

        return name, (230, 28), add

    for digits, places in (*SEVEN, *FEW):
        yield cell(f"{function[8]} digits={digits} decimals={places}", digits, places, {})
    for name, settings in EXTRA:
        yield cell(f"{function[8]} {name} decimals=1", 7, 1, settings)


def scales(function: str, program: str) -> Iterator[Placed]:
    size = {"bar": (236, 78), "slider": (236, 100), "gauge": (236, 196)}[function]

    def cell(digits: int, places: int) -> Placed:
        name = f"{function} digits={digits} decimals={places}"

        def add(rect: tuple[int, int, int, int]) -> None:
            settings: Any = {"display.total_digits": digits, "display.font": vm.FONTS[program]}
            settings["divisions.tick_numbers"] = False
            getattr(sc, function)(
                "", tag="F", name=name, limits=(0, 100), decimals=places, settings=settings, at=rect
            )

        return name, size, add

    yield from (cell(*each) for each in (*SEVEN, (3, 0), (4, 1)))


TICKS = [
    ((0, 0.04), 2, 7),
    ((0, 0.04), 0, 7),
    ((0, 0.04), 1, 7),
    ((0, 1e8), 0, 7),
    ((0, 1000), 0, 3),
]
"""The limits of a scale with 4 divisions, and the decimals and the digits that the file then has."""


def ticks(program: str) -> Iterator[Placed]:
    for function in ("bar", "gauge", "slider", "trend"):
        for limits, places, digits in TICKS:
            size = {"trend": (236, 196), "gauge": (236, 196)}.get(function, (236, 100))
            name = f"{function} scale {limits[1]:g} digits={digits} decimals={places}"

            def add(rect: Any, function: str = function, name: str = name) -> None:
                extra: Any = {"minutes": 1} if function == "trend" else {"decimals": 1}
                if function != "trend":
                    extra["settings"] = {"divisions.major": 4, "display.shown": False}
                getattr(sc, function)("", tag="F", name=name, limits=(0, 100), at=rect, **extra)

            yield name, size, add


def with_scales(path: Path) -> None:
    """Write the numbers of `TICKS` into the file *path*, also those that pycmore refuses."""
    project = parse_project(path.read_bytes())

    def changed(record: ObjectRecord) -> ObjectRecord:
        name = next((str(p.value) for p in record.properties if p.id == NAME), "")
        if " scale " not in name:
            return record
        limits, places, digits = next(
            each
            for each in TICKS
            if name.endswith(f"scale {each[0][1]:g} digits={each[2]} decimals={each[1]}")
        )
        new: dict[str, Any] = {"range.maximum": float(limits[1])}
        if record.type_name == "LineTrendGraph":
            new |= {"decimals": places, "y_axis.major": 4}
        else:
            new |= {
                "divisions.major": 4,
                "divisions.decimals": places,
                "display.total_digits": digits,
                "display.fractional_digits": places,
            }
        ids = {each.path: each.id for each in CLASSES[record.type_name].SETTINGS}
        properties = {each.id: each for each in record.properties}
        for path_, value in new.items():
            properties[ids[path_]] = Property(ids[path_], value)
        return replace(record, properties=tuple(properties.values()))

    screens = tuple(replace(s, objects=tuple(map(changed, s.objects))) for s in project.screens)
    path.write_bytes(format_project(replace(project, screens=screens)))


def build(program: str) -> tuple[Any, ...]:
    size = vm.PANELS[program]
    plain: Any = {"title_bar": False, "padding": 0, "gap": 0}
    parts = {
        "display": numbers("numeric_display", program),
        "entry": numbers("numeric_entry", program),
        **{f: scales(f, program) for f in ("bar", "gauge", "slider")},
        "ticks": ticks(program),
    }
    with warnings.catch_warnings(), sc.Panel(size, sc.PLANT_LIGHT, tags=TAGS) as hmi:
        warnings.simplefilter("ignore")
        with sc.Screen(1, vm.CALIBRATION, **plain):
            vm.calibration(program)
        number = 2
        for part, cells in parts.items():
            pages: list[list[tuple[Any, tuple[int, int, int, int]]]] = [[]]
            x, y, high = 2, 30, 0
            for _, (wide, tall), add in cells:
                if x + wide > size.width - 2:
                    x, y, high = 2, y + high + 1, 0
                if y + tall > size.height - 2:
                    pages.append([])
                    x, y, high = 2, 30, 0
                pages[-1].append((add, (x, y, wide, tall)))
                x, high = x + wide + 1, max(high, tall)
            for n, page in enumerate(pages, 1):
                with sc.Screen(number, f"{part} {n}", **plain):
                    for i, value in enumerate(VALUES):
                        sc.recipe_button(
                            LETTERS[i], values={"F": value}, at=(2 + 30 * i, 2, 28, 26)
                        )
                    for add, rect in page:
                        add(rect)
                number += 1
    return hmi.screens


def main() -> None:
    program, box, out = sys.argv[1], sys.argv[2] == "on", Path(sys.argv[3]).resolve()
    out.mkdir(parents=True)
    screens, path = build(program), out / "shown.eap9"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        sc.write_ea9(path, screens, TAGS)
    with_scales(path)
    set_box(path, box)
    texts: dict[str, dict[str, str]] = {}
    with cs.simulate(
        lambda s: s.open(path), screens, TAGS, out, program=vm.PROGRAMS[program]
    ) as sim:
        sim.open(1)
        reader = vm.Reader(sim.settle())
        for screen in screens[1:]:
            sim.open(screen.number)
            loads = "A" if screen.title.startswith("ticks") else LETTERS
            for n, letter in enumerate(loads):
                sim.press(letter)
                sim.settle()
                picture = sim.picture(f"{screen.title} {letter}".replace(" ", "_"))
                for obj in screen.objects:
                    name = getattr(obj, "name", "") or ""
                    if name.startswith(("display ", "entry ", "d ", "e ")) or name[1:2] == " ":
                        seen = reader.read(picture, vm.inside(obj, program))
                        texts.setdefault(name, {})[f"{VALUES[n]:g}"] = seen
                (out / "texts.json").write_text(json.dumps(texts, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
