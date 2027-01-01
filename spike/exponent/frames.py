"""Measure at which width C-more 9.03 shows the digits of a scale if its screen opens with an exponent in the tag.

Usage: ``python spike/exponent/frames.py OUT ["bar raised up"...]``. It writes a project with internal tags and runs it in
C-more's simulator. Each screen has one frame, without or with a label. Its bars, sliders or gauges are wider and wider.
The number has 5 decimals, so that its exponent is much longer than 7 digits. Each screen opens while the tag has the
exponent. Then the number becomes an ordinary one, and then the one with the exponent again. For each of these, it prints
how many pixels wider than the text, the frame and its groove each object is, and how many pixels wide its digits are.
"""

import sys
import warnings
from pathlib import Path
from typing import Any, NamedTuple

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "devtools")]

import cmore_simulator as cs  # noqa: E402

from pycmore import screens as sc  # noqa: E402
from pycmore.ea9._draw import Lines, _depths, text_edges  # noqa: E402
from pycmore.ea9._object import Label  # noqa: E402
from pycmore.ea9._schema import FRAMES  # noqa: E402
from pycmore.ea9.kinds._scales import Scale  # noqa: E402
from pycmore.ea9.kinds.numbers import number_text  # noqa: E402
from pycmore.tags import Tag, TagDataType  # noqa: E402
from tests import value_matrix as vm  # noqa: E402
from tests.value_parts import NEEDLE  # noqa: E402

TAG = Tag("F", TagDataType.FLOATING_PT_32)
VALUES = {"B": -44_444_444.0, "C": 0.5}
FONT = sc.Font("Courier New", 10, bold=True)
ONLY: list[str] = []
PLACES, HEIGHT, SIZE = 5, 138, sc.PANEL_7IN


class Case(NamedTuple):
    frame: Any
    label: str
    look: Any = "up"
    function: str = "bar"


def cases() -> list[Case]:
    """Return a frame of each depth, without and with a label, and other directions for the frame of `CLASSIC`."""
    depths: dict[Any, str] = {}
    for name, frame in FRAMES.items():
        depths.setdefault(_depths(frame)[:2], name)
    names = [*depths.values(), "simple"]
    found = [Case(name, label) for name in names for label in ("", "N")]
    more = [Case(name, "N", "right") for name in ("simple", "raised")]
    more += [Case(name, "N", "left") for name in ("simple", "raised", "none")]
    more += [Case(name, "N", "right", "slider") for name in ("simple", "raised", "none")]
    more += [Case(name, "", "round", "gauge") for name in ("simple", "raised", "none")]
    return [
        case
        for case in [*found, *more]
        if not ONLY or f"{case.function} {case.frame} {case.look}" in ONLY
    ]


def text_width(case: Case) -> int:
    """Return how wide the text is. Only a bar that grows to the left has no spaces in front of the number."""
    value = VALUES["B"]
    text = number_text(value, TagDataType.FLOATING_PT_32, 7, PLACES, None, micro=False)
    text = text.strip() if case.look == "left" and case.function == "bar" else text
    return int(Lines((text,), FONT).width(text)[0])


def add(case: Case, at: tuple[int, int, int, int]) -> None:
    settings: dict[str, Any] = {"divisions.tick_numbers": False, "display.text_color": NEEDLE}
    settings |= {"display.font": FONT}
    if case.function != "gauge":
        settings["track_color"] = 80
    if case.function == "bar":
        settings["bar_color"] = 80
    options: dict[str, Any] = {"limits": (0, 1), "decimals": PLACES, "at": at}
    if case.function != "gauge":
        options["look"] = case.look
    style = sc.Style(frame=case.frame)
    getattr(sc, case.function)(
        case.label, tag="F", name=f"W{at[2]}", settings=settings, style=style, **options
    )


def build() -> tuple[list[Case], list[Any]]:
    found = cases()
    with sc.Panel(SIZE, sc.PLANT_LIGHT, tags=[TAG]) as hmi:
        for number in range(1, len(found) + 2):
            with sc.Screen(number, f"F{number}", title_bar=False, padding=0, gap=0):
                for n, (letter, value) in enumerate(VALUES.items()):
                    sc.recipe_button(letter, values={"F": value}, at=(2 + 64 * n, 2, 60, 32))
                if number == 1:
                    continue
                case = found[number - 2]
                label = Label(text=case.label, font=sc.Font("Arial", 12)) if case.label else None
                least = text_width(case) + text_edges(FRAMES[case.frame], label, groove=True)[0]
                x, y = 2, 36
                for wide in range(least - 4, least + 8):
                    if x + wide > SIZE.width - 2:
                        x, y = 2, y + HEIGHT + 2
                    add(case, (x, y, wide, HEIGHT))
                    x += wide + 2
    return found, [*hmi.screens]


def span(picture: cs.Picture, obj: Scale) -> int:
    """Return how many pixels wide the digits of *obj* are, or 0 if there are none."""
    rect = obj.rect
    found = [
        x
        for x in range(rect.x, rect.right)
        for y in range(rect.y, rect.bottom)
        if (rgb := picture.at(x, y))[0] > 200 and rgb[1] < 110 and rgb[2] < 110
    ]
    return max(found) - min(found) + 1 if found else 0


def main() -> None:
    out = Path(sys.argv[1])
    ONLY.extend(sys.argv[2:])
    out.mkdir(parents=True, exist_ok=True)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        found, screens = build()
        sc.write_ea9(out / "frames.eap9", screens, [TAG])
    with cs.simulate(
        lambda session: session.open(out / "frames.eap9"),
        screens,
        [TAG],
        out,
        program=vm.PROGRAMS[vm.CM5],
    ) as sim:
        sim.open(1)
        sim.press("B")
        for screen, case in zip(screens[1:], found, strict=True):
            sim.open(screen.number)
            bars = [obj for obj in screen.objects if isinstance(obj, Scale)]
            for n, letter in enumerate(" CB"):
                if letter != " ":
                    sim.press(letter)
                sim.settle()
                picture = sim.picture(f"{screen.number:02}_{n}")
                label = Label(text=case.label, font=sc.Font("Arial", 12)) if case.label else None
                least = text_width(case) + text_edges(FRAMES[case.frame], label, groove=True)[0]
                spans = (f"{b.rect.width - least}:{span(picture, b)}" for b in bars)
                print(*case, letter or "-", *spans, flush=True)


if __name__ == "__main__":
    main()
