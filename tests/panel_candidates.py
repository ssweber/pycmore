"""A screen for each size of a panel, with an object in each corner and one in the middle.

`tests/test_ea9_panels.py` writes the screens, and `tests/test_ea9_panels_live.py` imports them into blank
projects. Only the places and the sizes matter here. Other tests check what the objects do.
"""

from __future__ import annotations

from typing import Any

from pycmore.ea9 import build
from pycmore.ea9._panels import PanelSize
from pycmore.tags import Tag, TagDataType

#: The model in C-more's list of panels, and its size.
MODELS = {
    "CM5-T4W": build.PANEL_4IN,
    "CM5-T7W": build.PANEL_7IN,
    "CM5-T10W": build.PANEL_10IN,
    "CM5-T12W": build.PANEL_12IN,
    "CM5-T15W": build.PANEL_15IN,
    "CM5-T22W": build.PANEL_22IN,
    "CM5-RHMI": build.PANEL_RHMI,
}
MICRO_MODELS = {"EA3-T4CL": build.PANEL_EA3_4IN, "EA3-T6CL": build.PANEL_EA3_6IN}
#: The EA9 panels that do not have the size of a CM5 panel, or of another one here.
EA9_MODELS = {
    "EA9-T6CL": build.PANEL_EA9_6IN,
    "EA9-T10CL": build.PANEL_EA9_10IN,
    "EA9-T15CL": build.PANEL_EA9_15IN,
    "EA9-RHMI": build.PANEL_EA9_RHMI,
}
PANELS, MICRO, EA9 = (
    {
        f"{model} {way}": panel
        for model, size in models.items()
        for way, panel in (("landscape", size), ("portrait", size.portrait))
    }
    for models in (MODELS, MICRO_MODELS, EA9_MODELS)
)
TITLE = "Corners"
TAGS = [
    Tag("Panel Bit", TagDataType.DISCRETE),
    Tag("Panel Number", TagDataType.SIGNED_INT_16),
]


def name(number: int) -> str:
    """Return the name of an object. `devtools/ea9_sheet.py` reads the digits of the Property List from it."""
    return f"0123456789 {number}"


def corners(size: PanelSize) -> Any:
    """Return the panel of *size* with the screen."""
    width, height = (110, 60) if size.small else (200, 96)
    right, bottom = size.width - width, size.height - height
    with build.panel(size, tags=TAGS) as hmi:
        with build.screen(1, TITLE, title_bar=False):
            build.button("Start", tag="Panel Bit", at=(0, 0, width, height), name=name(1))
            build.lamp("Running", tag="Panel Bit", at=(right, 0, width, height), name=name(2))
            build.numeric_entry("", tag="Panel Number", at=(0, bottom, width, height), name=name(3))
            build.button("Stop", tag="Panel Bit", at=(right, bottom, width, height), name=name(4))
            middle = (right // 2, bottom // 2, width, height)
            build.numeric_display("", tag="Panel Number", at=middle, name=name(5))
    return hmi


def places(hmi: Any) -> dict[str, tuple[int, int, int, int]]:
    """Return the left, top, right and bottom edge of each named object."""
    (screen,) = hmi.screens
    return {
        obj.name: (obj.rect.x, obj.rect.y, obj.rect.right, obj.rect.bottom)
        for obj in screen.objects
        if obj.name.startswith("0123456789")
    }
