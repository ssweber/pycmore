"""Show displays that have room for their digits and no exponent, with "Disable Exponent Notation" checked.

    python spike/exponent/narrow.py 9.03|6.80 OUT

Each display has the width that pycmore calculates for its longest number without an exponent. The left half of a screen
has the font of the theme, and the right half has the one that `value_matrix.Reader` reads. OUT gets the pictures and
`texts.json` with the texts of the right half.
"""

from __future__ import annotations

import json
import sys
import warnings
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "devtools"), str(Path(__file__).parent)]

import cmore_simulator as cs  # noqa: E402
from box import set_box  # noqa: E402

from pycmore import screens as sc  # noqa: E402
from pycmore.ea9._object import ProjectContents  # noqa: E402
from pycmore.tags import Tag, TagDataType  # noqa: E402
from tests import value_matrix as vm  # noqa: E402

TAG = Tag("F", TagDataType.FLOATING_PT_32)
VALUES = (-8_888_888, -888_888.8, -88_888.88, -8888.888, -0.00001, 1e20, -1e20, -88.8)
CELLS: list[dict[str, Any]] = [
    *({"decimals": places} for places in range(4)),
    {"decimals": 1, "digits": 3},
    {"decimals": 1, "settings": {"prefix": "x", "suffix": "k"}},
]


def build(program: str) -> tuple[Any, ...]:
    size, heights = vm.PANELS[program], 38
    plain: Any = {"title_bar": False, "padding": 0, "gap": 0}
    project = ProjectContents({"F": TAG}, None, panel=size)

    def add(function: str, number: int, options: dict[str, Any], own: bool, wide: int) -> Any:
        style = sc.Style(frame="simple", font=vm.FONTS[program]) if own else None
        at = (2 + (size.width // 2 if own else 0), 32 + heights * number, wide, heights - 2)
        name = f"{function[8]} {number} {own}"
        getattr(sc, function)("", tag="F", name=name, style=style, at=at, **options)

    def needed(function: str, number: int, options: dict[str, Any], own: bool) -> int:
        with sc.Panel(size, sc.PLANT_LIGHT, tags=[TAG]) as alone, sc.Screen(1, "A", **plain):
            add(function, number, options, own, 230)
        (obj,) = [o for o in alone.screens[0].objects if hasattr(o, "_widths")]
        side, digits, _ = obj._widths(project)
        return side + digits

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        cells = [
            (function, number, options, own, needed(function, number, options, own))
            for function in ("numeric_display", "numeric_entry")
            for number, options in enumerate(CELLS)
            for own in (False, True)
        ]
        with sc.Panel(size, sc.PLANT_LIGHT, tags=[TAG]) as hmi:
            with sc.Screen(1, vm.CALIBRATION, **plain):
                vm.calibration(program)
            for screen, function in ((2, "numeric_display"), (3, "numeric_entry")):
                with sc.Screen(screen, function, **plain):
                    for n, value in enumerate(VALUES):
                        at = (2 + 30 * n, 2, 28, 26)
                        sc.recipe_button("ABCDEFGH"[n], values={"F": value}, at=at)
                    for cell in cells:
                        if cell[0] == function:
                            add(*cell)
    return hmi.screens


def main() -> None:
    program, out = sys.argv[1], Path(sys.argv[2]).resolve()
    out.mkdir(parents=True)
    screens, path = build(program), out / "narrow.eap9"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        sc.write_ea9(path, screens, [TAG])
    set_box(path, True)
    texts: dict[str, Any] = {}
    with cs.simulate(
        lambda s: s.open(path), screens, [TAG], out, program=vm.PROGRAMS[program]
    ) as sim:
        sim.open(1)
        reader = vm.Reader(sim.settle())
        for screen in screens[1:]:
            sim.open(screen.number)
            for n, value in enumerate(VALUES):
                sim.press("ABCDEFGH"[n])
                sim.settle()
                picture = sim.picture(f"{screen.title}_{'ABCDEFGH'[n]}")
                for obj in screen.objects:
                    if str(getattr(obj, "name", "")).endswith("True"):
                        seen = reader.read(picture, vm.inside(obj, program))
                        name = f"{obj.name} {obj.rect.width} px"
                        texts.setdefault(name, {})[f"{value:g}"] = seen
                (out / "texts.json").write_text(json.dumps(texts, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
