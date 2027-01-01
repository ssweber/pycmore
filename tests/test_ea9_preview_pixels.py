"""Compare pixels of the preview with those of C-more's simulators, for each fill effect and each frame.

`fixtures/preview_pixels.json` has the colors of a few pixels from pictures of the simulators of C-more 9.03, of the EA9
editor 6.80 and of C-more Micro 4.51. Each entry has the object, its size, and the colors by their place in the object.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from pycmore import screens as sc
from pycmore.ea9._schema import FillEffect, Frame, words
from pycmore.ea9.svg import to_svg
from tests.svg_pixels import pixels, rgb

SIZES = {"9.03": sc.PANEL_4IN, "6.80": sc.PANEL_EA9_7IN, "4.51": sc.PANEL_EA3_4IN}
MEASURED: list[dict[str, Any]] = json.loads(
    (Path(__file__).parent / "fixtures" / "preview_pixels.json").read_text("utf-8")
)
# The simulator of C-more Micro has fewer colors, and the preview draws a diagonal effect there with straight lines.
NEAR = {"9.03": 12, "6.80": 12, "4.51": 16}


def name_of(entry: dict[str, Any]) -> str:
    settings, (width, height) = entry["settings"], entry["size"]
    look = settings.get("off.back_effect", f"frame-{settings['frame']}")
    return f"{entry['program']}-{entry['function']}-{look}-{width}x{height}"


@pytest.mark.parametrize("entry", MEASURED, ids=name_of)
def test_the_preview_has_the_colors_of_the_simulator(entry: dict[str, Any]) -> None:
    size = SIZES[entry["program"]]
    with sc.Panel(size) as hmi, sc.Screen(1, "Main", title_bar=False):
        call = getattr(sc, entry["function"])
        call("", tag="Bit", at=(0, 0, *entry["size"]), settings=entry["settings"])
    color = pixels(to_svg(hmi.screens[0], size))
    near = NEAR[entry["program"]]
    wrong = []
    for x, y, measured in entry["pixels"]:
        drawn = color(x, y)
        if max(abs(a - b) for a, b in zip(drawn, rgb(measured), strict=True)) > near:
            wrong.append((x, y, measured, "".join(f"{round(part):02x}" for part in drawn)))
    assert wrong == [], "x, y, the color in the simulator, the color in the preview"


@pytest.mark.parametrize("program", SIZES)
def test_each_effect_of_a_button_and_each_frame_of_a_button_and_a_lamp_was_measured(
    program: str,
) -> None:
    found = [entry for entry in MEASURED if entry["program"] == program]
    effects, frames = set(words(FillEffect)) - {"solid"}, set(words(Frame))
    if program == "4.51":
        # C-more Micro has five frames, and neither the mixed effects nor the light ones.
        effects = {word for word in effects if not (word[-1] == "a" or word.startswith("mixed"))}
        frames = {"none", "simple", "default", "raised", "double"}
    shown = {each["settings"].get("off.back_effect") for each in found}
    assert shown - {None, "solid"} == effects
    for function in ("button", "lamp"):
        framed = [
            each for each in found if name_of(each).startswith(f"{program}-{function}-frame-")
        ]
        # C-more Micro has no button without a frame.
        missing = {"none"} if (program, function) == ("4.51", "button") else set()
        assert {each["settings"]["frame"] for each in framed} == frames - missing


@pytest.mark.parametrize("frame", ["simple", "default", "raised", "double"])
@pytest.mark.parametrize("width", [1, 2, 3, 5, 6, 8, 20])
@pytest.mark.parametrize("function", ["lamp", "button"])
def test_a_small_object_on_a_micro_keeps_its_frame_inside(
    function: str, width: int, frame: str
) -> None:
    with sc.Panel(sc.PANEL_EA3_4IN) as hmi, sc.Screen(1, "Main", title_bar=False):
        call = getattr(sc, function)
        call("", tag="Bit", at=(50, 50, width, 40), settings={"frame": frame})
    picture = to_svg(hmi.screens[0], sc.PANEL_EA3_4IN)
    corners = [pair for each in re.findall(r'points="([^"]+)"', picture) for pair in each.split()]
    assert all(50 <= float(pair.split(",")[0]) <= 50 + width for pair in corners)
