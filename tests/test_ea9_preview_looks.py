"""Test that the preview draws texts, labels, frames and fill effects as C-more's simulators showed them.

The numbers come from pictures of the simulators of C-more 9.03, of the EA9 editor 6.80 and of C-more Micro 4.51.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections.abc import Callable
from typing import Any

import pytest

from pycmore.ea9.kinds.buttons import PushButton
from pycmore.ea9.svg import to_svg
from pycmore.screens import (
    PANEL_4IN,
    PANEL_EA3_4IN,
    PANEL_EA9_7IN,
    PLANT_LIGHT,
    Font,
    Panel,
    PanelSize,
    Screen,
    button,
    lamp,
)

NS = "{http://www.w3.org/2000/svg}"
CM5, EA9, MICRO = PANEL_4IN, PANEL_EA9_7IN, PANEL_EA3_4IN
ARIAL = Font("Arial", 12)


def picture(add: Callable[[], object], size: PanelSize) -> ET.Element:
    """Return the preview of a screen with the object that *add* adds."""
    with Panel(size, PLANT_LIGHT) as hmi, Screen(1, "Main", title_bar=False):
        add()
    return ET.fromstring(to_svg(hmi.screens[0], size).encode())


def text_place(root: ET.Element, text: str) -> tuple[float, float, float]:
    """Return the left end, the right end and the baseline of *text*."""
    (item,) = [each for each in root.iter(f"{NS}text") if each.text == text]
    x, width = float(item.get("x", "")), float(item.get("textLength", ""))
    left = x - {"start": 0.0, "middle": width / 2, "end": width}[item.get("text-anchor", "")]
    return left, left + width, float(item.get("y", ""))


# For a button of 100 x 70 pixels with the text HIH in Arial 12: the pixels between the letters and the left or the right
# side of the button, and the line on which the letters stand.
TEXTS = [
    (CM5, "simple", "left", 1, 40),
    (CM5, "simple", "right", 1, 40),
    (CM5, "simple", "top_left", 1, 15),
    (CM5, "raised", "left", 9, 40),
    (CM5, "raised", "top_left", 9, 23),
    (CM5, "raised", "bottom_right", 9, 57),
    (EA9, "simple", "left", 2, 41),
    (EA9, "simple", "top_left", 2, 16),
    (EA9, "raised", "right", 10, 41),
    (EA9, "raised", "bottom_right", 10, 58),
    (MICRO, "simple", "left", 4, 41),
    (MICRO, "simple", "top_left", 4, 17),
    (MICRO, "simple", "bottom_right", 4, 65),
    (MICRO, "default", "left", 5, 41),
]


@pytest.mark.parametrize(("size", "frame", "side", "gap", "baseline"), TEXTS)
def test_a_text_at_a_side_is_where_the_simulator_shows_it(
    size: PanelSize, frame: str, side: str, gap: int, baseline: int
) -> None:
    settings: Any = {"frame": frame, "off.alignment": side}
    root = picture(
        lambda: button("HIH", tag="Run", at=(0, 0, 100, 70), font=ARIAL, settings=settings), size
    )
    left, right, line = text_place(root, "HIH")
    # The H of Arial has a free pixel on each side.
    assert (100 - right if "right" in side else left) + 1 == pytest.approx(gap, abs=1.5)
    assert line == pytest.approx(baseline, abs=1)


@pytest.mark.parametrize(
    ("size", "frame", "gap"),
    [(CM5, "simple", 1), (CM5, "raised", 9), (EA9, "raised", 10), (MICRO, "simple", 4)],
)
@pytest.mark.parametrize("side", ["left", "right"])
def test_a_label_at_a_side_is_where_the_simulator_shows_it(
    size: PanelSize, frame: str, gap: int, side: str
) -> None:
    settings: Any = {"frame": frame, "label.alignment": side, "label.font": ARIAL}
    root = picture(
        lambda: button("", label="HIH", tag="Run", at=(0, 0, 100, 90), settings=settings), size
    )
    left, right, _ = text_place(root, "HIH")
    assert (100 - right if side == "right" else left) + 1 == pytest.approx(gap, abs=1.5)


@pytest.mark.parametrize("size", [CM5, EA9, MICRO], ids=["CM5", "EA9", "Micro"])
def test_a_text_that_reaches_the_frame_but_fits_has_no_warning(size: PanelSize) -> None:
    """The simulators of the EA9 editor and of C-more Micro show both lines whole, with no pixel between them and the frame."""
    with Panel(size, PLANT_LIGHT) as hmi, Screen(1, "Main", title_bar=False):
        settings: Any = {"frame": "simple"}
        font = Font("Arial", 12, bold=True)
        button(
            "Start the transfer pump", tag="Run", at=(0, 0, 110, 60), font=font, settings=settings
        )
    (obj,) = [each for each in hmi.screens[0].objects if isinstance(each, PushButton)]
    assert list(obj.text_flaws(micro=size.micro)) == []


def rows(root: ET.Element, x: int) -> list[str]:
    """Return the color of each pixel in the column *x* of a picture that has only flat rectangles there."""
    colors: dict[int, str] = {}
    for item in root.iter(f"{NS}rect"):
        left, top, width, height = (float(item.get(n, 0)) for n in ("x", "y", "width", "height"))
        if item.get("fill") != "none" and left <= x < left + width:
            colors.update({y: item.get("fill", "")[1:] for y in range(int(top), int(top + height))})
    return [colors[y] for y in sorted(colors)]


@pytest.mark.parametrize("size", [CM5, EA9], ids=["CM5", "EA9"])
def test_a_label_at_the_bottom_has_the_shade_of_the_simple_frame(size: PanelSize) -> None:
    settings: Any = {
        "frame": "simple",
        "label.position": "bottom",
        "label.back_color": 13,
        "off.back_color": 24,
    }
    root = picture(
        lambda: button("", label="H", tag="Run", at=(0, 0, 80, 70), settings=settings), size
    )
    colors = rows(root, 12)[:70]
    shade = ["cbc8cb", "bbb8bb", "aba8ab", "a09ea0", "8e8c8e"]
    assert colors[60:70] == [color for color in shade for _ in range(2)]
    # The black line is next to the button, and the white one next to the label.
    line = colors.index("000000")
    assert colors[line + 1] == "ffffff" and line == pytest.approx(48, abs=2)
    assert colors[line - 1] == "a4a200"  # The button keeps its own shade.


def test_a_text_at_a_side_of_a_round_lamp_is_where_the_simulator_shows_it() -> None:
    settings: Any = {"off.alignment": "left"}
    root = picture(
        lambda: lamp(
            "",
            off="HIH",
            tag="Run",
            look="round",
            at=(0, 0, 100, 70),
            font=ARIAL,
            settings=settings,
        ),
        CM5,
    )
    left, _, _ = text_place(root, "HIH")
    assert left + 1 == pytest.approx(27, abs=1.5)
