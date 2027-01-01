"""Measure at which width C-more 9.03 shows the exponent in the digits of a bar, a gauge and a slider whole.

Usage: ``python spike/exponent/bars.py OUT``. It writes a project with internal tags, runs it in C-more's simulator and
saves a picture of each screen for each number. Each row has one font and one direction. The width grows to the right,
around the width of the box that C-more draws for a number with an exponent. The last object of a row is wide.
"""

import sys
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "devtools")]

import cmore_simulator as cs  # noqa: E402

from pycmore import screens as sc  # noqa: E402
from pycmore.ea9._draw import Lines  # noqa: E402
from pycmore.ea9.kinds._scales import Scale  # noqa: E402
from pycmore.ea9.kinds.numbers import number_text  # noqa: E402
from pycmore.tags import Tag, TagDataType  # noqa: E402
from tests import value_matrix as vm  # noqa: E402
from tests.value_parts import framed  # noqa: E402

TAG = Tag("F", TagDataType.FLOATING_PT_32)
FONTS = (
    sc.Font("Courier New", 10, bold=True),
    sc.Font("Arial", 12),
    sc.Font("Courier New", 14, bold=True),
)
VALUES = {"A": -0.000001, "B": -12_345_678.0, "C": 12.0}
STEPS = (-16, -8, -4, -2, 0, 2, 4, 8, 12)
KINDS = (
    ("bar", {"look": "right"}, 78),
    ("bar", {"look": "up"}, 110),
    ("bar", {"look": "down"}, 110),
    ("bar", {"look": "left"}, 78),
    ("gauge", {}, 170),
    ("slider", {}, 100),
)


def box_width(font: sc.Font) -> int:
    """Return the width that pycmore calculates for the box of a number with an exponent."""
    text = number_text(-0.000001, TagDataType.FLOATING_PT_32, 7, 0, None, micro=False)
    return int(Lines((text,), font).width(text)[0]) + 6


def build() -> sc.Panel:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with sc.Panel(vm.PANELS[vm.CM5], sc.PLANT_LIGHT, tags=[TAG]) as hmi:
            number = 1
            for font in FONTS:
                for function, options, height in KINDS:
                    with sc.Screen(
                        number, f"{function} {number}", title_bar=False, padding=0, gap=0
                    ):
                        for n, (_, value) in enumerate(VALUES.items()):
                            sc.recipe_button(
                                "ABC"[n], values={"F": value}, at=(2 + 40 * n, 2, 36, 26)
                            )
                        x, y = 2, 34
                        # The frame and a free edge take 10 pixels. pycmore refuses a smaller object.
                        widths = [box_width(font) + 10 + step for step in STEPS]
                        least = {"bar": 80, "gauge": 160, "slider": 126}[function]
                        for width in (*sorted({max(least, each) for each in widths}), 230):
                            if x + width > 798:
                                x, y = 2, y + height + 4
                            settings = {
                                "divisions.shown": False,
                                "display.font": font,
                            }
                            try:
                                getattr(sc, function)(
                                    "",
                                    tag="F",
                                    limits=(-100, 100),
                                    decimals=0,
                                    settings=settings,
                                    name=f"W{width}",
                                    at=(x, y, width, height),
                                    **options,
                                )
                            except sc.LayoutError as error:
                                print(function, options, font, width, str(error)[:300])
                            x += width + 4
                    number += 1
    return hmi


def main() -> None:
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    hmi = build()
    for font in FONTS:
        print(font, "calculated box", box_width(font))
    project = out / "bars.eap9"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        sc.write_ea9(project, hmi)
    with cs.simulate(
        lambda session: session.open(project), hmi.screens, [TAG], out, program=vm.PROGRAMS[vm.CM5]
    ) as sim:
        for screen in hmi.screens:
            sim.open(screen.number)
            for letter in VALUES:
                sim.press(letter)
                sim.settle()
                picture = sim.picture(f"{screen.number:02}_{letter}")
                for obj in screen.objects:
                    if isinstance(obj, Scale):
                        rect = obj.rect
                        try:
                            found = framed(picture, rect)
                        except (AssertionError, IndexError) as error:
                            found = f"none ({type(error).__name__})"
                        print(screen.number, screen.title, letter, rect, found, flush=True)


if __name__ == "__main__":
    main()
