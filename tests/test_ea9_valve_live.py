"""Live test that C-more 9.03 keeps the valves of `valve` when it imports the screens.

The test runs only with PYCMORE_LIVE=1, as tests/test_cli_live.py does. `tests/test_simulator_live.py`
tests what a valve shows.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import objects
from pycmore.ea9.build import PANEL_4IN, Panel, Screen, row, valve, when
from pycmore.ea9.kinds.valves import ValveIndicator
from pycmore.tags import Tag, TagDataType
from tests.test_ea9_popup_windows_live import imported
from tests.test_ea9_project_live import PALETTE, object_problems, uses_of

pytestmark = pytest.mark.cmore

TAGS = [
    *(Tag(name, TagDataType.DISCRETE) for name in ("Open_1", "Closed_1", "Open_2", "Closed_2")),
    Tag("Level", TagDataType.SIGNED_INT_16),
]
# C-more stores each of these as an array with an entry for each look.
COLORS = {"text_colors": 0x10E, "back_colors": 0x10F}
BLINKS = {"text_blink": 0x29F, "back_blink": 0x2A1}
# C-more leaves out an entry with one of these colors, and the position Bottom.
LEFT_OUT = {"text_colors": "000000", "back_colors": "00f300"}
POSITION, BOTTOM = 0x28F, 1
# C-more has a color with no opacity for a valve that is transparent.
BACK = 0xC9
OWN = [*COLORS, *BLINKS, "texts", "text_position", "transparent"]


def build_valves() -> objects.Screen:
    """Return a screen where each setting of a valve has a value that C-more does not leave out."""
    settings: Any = {
        "label.position": "bottom",
        "label.alignment": "left",
        "label.text_color": 5,
        "label.back_color": 6,
        "text_colors": (7, 8, 9),
        "back_colors": (32, 18, 24),
        "text_blink": (True, False, True),
        "back_blink": (False, True, True),
        "locked": True,
    }
    first: Any = {"opened": "Open_1", "closed": "Closed_1"}
    second: Any = {"opened": "Open_2", "closed": "Closed_2"}
    with Panel(PANEL_4IN, tags=TAGS) as hmi, Screen(2, "Valves", title_bar=False):
        with row():
            valve("V1", **first, settings=settings, visible=when("Level", ">", 5))
            valve("V2", **second, look="down")
            valve("V3", **second, look="left", settings={"transparent": False})
        with row():
            for position in ("bottom", "left", "right"):
                valve("V4", **first, look="right", settings={"text_position": position})
    return hmi.screens[0]


def own_problems(obj: ValveIndicator, values: dict[int, Any]) -> list[str]:
    """Return each setting in `OWN` but the texts that C-more stored with another value than *obj* has."""
    problems = []
    if values.get(POSITION, BOTTOM) != obj.text_position:
        problems.append(f"{obj.name}: text_position is {values.get(POSITION)}.")
    if (values.get(BACK, 0xFF << 24) >> 24 == 0) != obj.transparent:
        problems.append(f"{obj.name}: transparent is not {obj.transparent}.")
    for name, key in COLORS.items():
        stored = values.get(key, {})
        found = [f"{stored[n] & 0xFFFFFF:06x}" if n in stored else LEFT_OUT[name] for n in range(3)]
        expected = [PALETTE[color] for color in getattr(obj, name)]
        if found != expected:
            problems.append(f"{obj.name}: {name} is {found}, not {expected}.")
    for name, key in BLINKS.items():
        found = [values.get(key, {}).get(n, False) for n in range(3)]
        expected = list(getattr(obj, name) or (False,) * 3)
        if found != expected:
            problems.append(f"{obj.name}: {name} is {found}, not {expected}.")
    return problems


def test_cmore_keeps_every_setting_of_a_valve(tmp_path: Path) -> None:
    page = build_valves()
    rows, names, objects = imported(tmp_path, [page], TAGS, "live test of the valves of an .eap9")

    assert {row[0]: row[-1] for row in rows} == {
        tag.tag_name: uses_of([page], tag.tag_name) for tag in TAGS
    }
    problems, seen = [], []
    for obj, item in zip(page.objects, objects[page.number], strict=True):
        if isinstance(obj, ValveIndicator):
            problems += object_problems(obj, item, names, leave_out=OWN)
            problems += own_problems(obj, item["values"])
            seen.append(obj)
    assert problems == []
    assert len(seen) == 6
