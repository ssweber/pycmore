"""Live test that C-more 9.03 keeps the buttons of `picture_button` when it imports the screens.

The test runs only with PYCMORE_LIVE=1, as tests/test_cli_live.py does. `tests/test_ea9_images_live.py`
compares the pictures of the buttons with the preview, and `tests/test_simulator_live.py` tests what
the buttons do.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9._schema import ButtonAction
from pycmore.ea9.build import PANEL_4IN, panel, picture, picture_button, row, screen, when
from pycmore.ea9.kinds import BitmapButton, DynamicBitmap
from pycmore.ea9.kinds.pictures import NO_COLOR
from pycmore.ea9.objects import Screen
from pycmore.tags import Tag, TagDataType
from tests.test_ea9_images_live import write_files
from tests.test_ea9_popup_windows_live import imported
from tests.test_ea9_project_live import PALETTE, object_problems, uses_of

pytestmark = pytest.mark.cmore

TAGS = [
    Tag("One", TagDataType.DISCRETE),
    Tag("Two", TagDataType.DISCRETE),
    Tag("Level", TagDataType.SIGNED_INT_16),
]
# C-more has one type for a button and a lamp. This setting tells them apart.
MODE, LAMP, BUTTON = 0xA20, 1, 2
# The settings of each picture that C-more stores in another way than EA9: whether it stretches the
# picture, which is True if the setting is missing, the back color and the clear color.
STORED = {"on": (0x2C4, 0xDC, 0x73C), "off": (0x2CB, 0xDE, 0x73D)}
LEAVE_OUT = [
    f"{state}.{name}"
    for state in STORED
    for name in ("picture", "keep_ratio", "stretch", "back_color", "transparent_color")
]


def picture_problems(obj: DynamicBitmap, values: dict[int, Any]) -> list[str]:
    """Return each setting in `STORED` that C-more stored with another value than *obj* has."""
    problems = []
    for state, (stretch, back, clear) in STORED.items():
        image = getattr(obj, state)
        color = image.transparent_color
        expected = {
            stretch: bool(image.stretch),
            back: "clear" if image.back_color == NO_COLOR else PALETTE[image.back_color],
            clear: None if color is None else bytes(color).hex(),
        }
        stored = values.get(back)
        found = {
            stretch: values.get(stretch, True),
            back: PALETTE[12] if stored is None else f"{stored & 0xFFFFFF:06x}",
            clear: None if clear not in values else f"{values[clear] & 0xFFFFFF:06x}",
        }
        if stored is not None and not stored >> 24:
            found[back] = "clear"
        if found != expected:
            problems.append(f"{obj.name}: {state} is {found}, not {expected}.")
    return problems


def build_buttons(folder: Path) -> Screen:
    """Return a screen where each setting of a button has a value that C-more does not leave out."""
    tile, valve, _ = write_files(folder)
    both: dict[str, Any] = {"on": valve, "off": tile}
    settings: Mapping[str, Any] = {
        "release_delay": 3,
        "label.position": "bottom",
        "label.alignment": "left",
        "label.text_color": 5,
        "label.back_color": 6,
        "on.back_color": 7,
        "off.back_color": 8,
        "locked": True,
        "sound": "beep",
    }
    with panel(PANEL_4IN, tags=TAGS) as hmi, screen(2, "Buttons", title_bar=False):
        with row():
            picture_button(tile, tag="One")
            picture_button(
                **both,
                tag="One",
                feedback="Two",
                action="momentary_off",
                label="Valve",
                press_delay=2,
                visible=when("Level", ">", 5),
                settings=settings,
            )
            picture(**both, tag="Two")
        size: dict[str, Any] = {"width": 140, "height": 90}
        with row():
            for frame, action in (("none", "set_on"), ("raised", "set_off"), ("double", "toggle")):
                picture_button(valve, tag="Two", action=action, settings={"frame": frame}, **size)
    return hmi.screens[0]


def test_cmore_keeps_every_setting_of_a_picture_button(tmp_path: Path) -> None:
    page = build_buttons(tmp_path)
    rows, names, objects = imported(tmp_path, [page], TAGS, "live test of the buttons of an .eap9")

    assert {row[0]: row[-1] for row in rows} == {
        tag.tag_name: uses_of([page], tag.tag_name) for tag in TAGS
    }
    problems, seen = [], []
    for obj, item in zip(page.objects, objects[page.number], strict=True):
        if isinstance(obj, DynamicBitmap):
            problems += object_problems(obj, item, names, leave_out=LEAVE_OUT)
            problems += picture_problems(obj, item["values"])
            mode = BUTTON if isinstance(obj, BitmapButton) else LAMP
            assert item["values"][MODE] == mode
            seen.append(obj)
    assert problems == []
    assert {obj.action for obj in seen if isinstance(obj, BitmapButton)} == {*ButtonAction}
    assert len(seen) == 6
