"""Live test that C-more 9.03 keeps the clocks with hands, the QR codes and the controls of the panel.

The test runs only with PYCMORE_LIVE=1, as tests/test_cli_live.py does. It presses nothing.
`tests/test_simulator_live.py` tests what a press does.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pycmore.ea9 import objects
from pycmore.ea9.build import (
    PANEL_4IN,
    Panel,
    Screen,
    box,
    brightness,
    clock,
    qr,
    row,
    system_button,
    volume,
    when,
)
from pycmore.ea9.kinds.clocks import AnalogClock
from pycmore.ea9.kinds.qr_codes import QR
from pycmore.ea9.kinds.system_controls import (
    ActiveScreenSaver,
    AdjustContrast,
    IncDecHour,
    VolumeControl,
)
from pycmore.ea9.objects import Rectangle, StaticText
from pycmore.tags import Tag, TagDataType
from tests.test_ea9_popup_windows_live import imported
from tests.test_ea9_project_live import object_problems

pytestmark = pytest.mark.cmore

TAGS = [Tag("Level", TagDataType.SIGNED_INT_16)]
# The keys of the text of a code, and of the kind of a control. C-more has one type for these four.
QR_TEXT, CONTROL = 0x28B, 0x991
SYSTEM_CONTROLS: dict[type, int] = {
    ActiveScreenSaver: 1,
    IncDecHour: 2,
    AdjustContrast: 3,
    VolumeControl: 4,
}
SYSTEM = tuple(SYSTEM_CONTROLS)


def build_screens() -> list[objects.Screen]:
    """Return screens where the settings have values that C-more does not leave out."""
    label = {"label.position": "bottom", "label.text_color": 5, "label.back_color": 6}
    with Panel(PANEL_4IN, tags=TAGS) as hmi:
        with Screen(2, "Clocks", title_bar=False):
            with row():
                hands = {"second_hand": True, "second_hand_color": 17, "hand_color": 18}
                clock("A", look="analog", settings=hands | label, visible=when("Level", ">", 5))
                clock("B", look="analog", settings={"digit_color": 51, "back_color": 14})
                box(look="triangle", settings={"angle": 180})
        with Screen(4, "Codes", title_bar=False):
            with row():
                qr("https://example.com/manual", label="Manual")
                qr("&<>\"'\\ %20 ~", settings={"version": 5, "alignment": "top_left"})
            with row():
                qr(
                    "A" * 60,
                    settings={"error_correction": "high", "mask": 3, "locked": True},
                    height=110,
                )
                qr("A" * 300, width=110, height=110)
        with Screen(3, "Controls", title_bar=False):
            with row():
                system_button("Off", action="screen_off", look="round", settings={"locked": True})
                system_button("+1", action="hour_up", label="Hour")
                system_button("-1", action="hour_down", settings={"content.text_color": 7})
            with row():
                brightness("Light", settings={"value.text_color": 7, "value.back_color": 24})
                volume("Sound", settings=label | {"value.back_color": 24})
    return list(hmi.screens)


def test_cmore_keeps_every_setting(tmp_path: Path) -> None:
    screens = build_screens()
    owner = "live test of the controls of the panel in an .eap9"
    _, names, objects = imported(tmp_path, screens, TAGS, owner)

    problems, seen, codes = [], set(), 0
    for page in screens:
        for obj, item in zip(page.objects, objects[page.number], strict=True):
            if isinstance(obj, StaticText):
                continue
            problems += object_problems(obj, item, names)
            seen.add(type(obj))
            if isinstance(obj, QR):
                # C-more encrypts the text. Its length shows that C-more did not cut it off, and
                # tests/test_simulator_live.py compares the code that C-more draws. The file has two bytes
                # for each character, and two more.
                assert item["lengths"][QR_TEXT] == 2 * len(obj.text or "") + 2
                codes += 1
            if isinstance(obj, SYSTEM):
                assert item["values"][CONTROL] == SYSTEM_CONTROLS[type(obj)]
    assert problems == []
    assert seen == {AnalogClock, QR, Rectangle, *SYSTEM}
    assert codes == 4
