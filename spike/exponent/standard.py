"""Check that an upright bar of the standard width shows its digits if its screen opens with an exponent in the tag.

Usage: ``python spike/exponent/standard.py OUT``. It writes projects with internal tags and runs them in C-more's simulator
for a CM5-T4W and a CM5-T7W. Each screen has two bars with the same theme and decimals: one of the standard width, and one
that is one pixel narrower. For each number, it prints the standard width and how many pixels wide the digits of both are.
"""

import sys
import warnings
from pathlib import Path
from typing import Any

from frames import NEEDLE, TAG, Scale, cs, sc, span, vm

VALUES = {"A": -0.000001, "B": -44_444_444.0}
SIZES = {"CM5-T4W": sc.PANEL_4IN, "CM5-T7W": sc.PANEL_7IN}
THEMES = ("CLASSIC", "MATERIAL_LIGHT", "PLANT_LIGHT")
SETTINGS: Any = {"bar_color": 80, "track_color": 80, "display.text_color": NEEDLE}


def add(places: int, **options: Any) -> None:
    limits = (0, 100)
    sc.bar("N", tag="F", limits=limits, decimals=places, look="up", settings=SETTINGS, **options)


def build(size: Any) -> tuple[list[Any], list[tuple[str, int, int]]]:
    """Return the screens, and the theme, the decimals and the standard width of each screen but the first."""
    screens: list[Any] = []
    cases: list[tuple[str, int, int]] = []
    for name, places in [("CLASSIC", 0), *((name, n) for name in THEMES for n in (1, 2, 3))]:
        theme, number = getattr(sc, name), len(screens) + 1
        with sc.Panel(size, theme, tags=[TAG]) as alone, sc.Screen(1, "A", title_bar=False):
            add(places)
        rect = next(obj.rect for obj in alone.screens[0].objects if isinstance(obj, Scale))
        high = min(rect.height, size.height - 42)
        with sc.Panel(size, theme, tags=[TAG]) as hmi:
            with sc.Screen(number, f"S{number}", title_bar=False):
                for n, (letter, value) in enumerate(VALUES.items()):
                    sc.recipe_button(letter, values={"F": value}, at=(2 + 64 * n, 2, 60, 32))
                # The first screen only writes the number before the others open.
                if screens:
                    cases.append((name, places, rect.width))
                    add(places, name="Standard", at=(4, 36, rect.width, high))
                    add(places, name="Narrow", at=(8 + rect.width, 36, rect.width - 1, high))
        screens += hmi.screens
    return screens, cases


def main() -> None:
    for model, size in SIZES.items():
        out = Path(sys.argv[1]) / model
        out.mkdir(parents=True, exist_ok=True)
        project = out / "standard.eap9"
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            screens, cases = build(size)
            sc.write_ea9(project, screens, [TAG])

        def opened(session: Any, project: Path = project) -> None:
            session.open(project)

        with cs.simulate(opened, screens, [TAG], out, program=vm.PROGRAMS[vm.CM5]) as sim:
            for letter, value in VALUES.items():
                sim.open(1)
                sim.press(letter)
                for screen, case in zip(screens[1:], cases, strict=True):
                    sim.open(screen.number)
                    picture = sim.picture(f"{screen.number:02}_{letter}")
                    bars = [obj for obj in screen.objects if isinstance(obj, Scale)]
                    print(model, value, *case, *(span(picture, bar) for bar in bars), flush=True)


if __name__ == "__main__":
    main()
