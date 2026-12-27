"""An old C-more Micro project, as somebody placed it by hand, for the tests of `write_script`.

The buttons differ by some pixels, and only the left part of the screen is in use, because the project came from a
smaller panel. The headings are texts. The names are made up.
"""

from __future__ import annotations

import warnings
from pathlib import Path
from typing import Any

from pycmore import Device, Tag, TagDataType
from pycmore.ea9.micro import ScreenProject
from pycmore.screens import (
    PANEL_EA3_4IN,
    Font,
    LayoutWarning,
    MicroAlarm,
    button,
    lamp,
    numeric_display,
    numeric_entry,
    panel,
    screen,
    screen_button,
    text,
    text_entry,
    when,
)

_PLC = Device("click", "MIXER")
_BITS = (
    "MIX_RUN MIX_START MIX_STOP PUMP_RUN PUMP_START PUMP_STOP FAN_RUN FAN_START FAN_STOP HEAT_RUN"
)
_BITS += " HEAT_A HEAT_B LIGHT_A LIGHT_B HAND LID_SHUT EMPTY HORN_OFF RESET"
TAGS = [
    *(_PLC.tag(name, f"C{n}") for n, name in enumerate(_BITS.split(), 1)),
    *(
        _PLC.tag(name, f"DS{n}")
        for n, name in enumerate(("SPEED", "SPEED_SET", "LEVEL", "STEP"), 1)
    ),
    _PLC.tag("BATCHES", "DD1"),
    Tag("RECIPE", TagDataType.ASCII_STRING, "TXT1", _PLC, data_count=12),
]
_SMALL: Any = {"font": Font("Arial", 12)}


def screens() -> Any:
    """Return the panel with the old screens."""
    with warnings.catch_warnings():
        # The old buttons are too small, and the numbers have fewer digits than their tags.
        warnings.simplefilter("ignore", LayoutWarning)
        with panel(PANEL_EA3_4IN, tags=TAGS) as hmi:
            with screen(1, "SCR1", title_bar=False):
                text("MIXER 3", at=(70, 3, 180, 26), **_SMALL)
                lamp("Mixer", tag="MIX_RUN", at=(5, 38, 71, 52))
                button("Start", tag="MIX_START", at=(83, 36, 62, 54))
                button("Stop", tag="MIX_STOP", at=(151, 39, 66, 50))
                numeric_display("Speed", tag="SPEED", digits=4, at=(225, 35, 90, 55))
                lamp("Pump", tag="PUMP_RUN", at=(8, 100, 66, 52))
                button("Start", tag="PUMP_START", at=(80, 98, 66, 54))
                button("Stop", tag="PUMP_STOP", at=(153, 101, 60, 50))
                numeric_entry(
                    "Setpoint", tag="SPEED_SET", limits=(0, 1500), digits=4, at=(224, 98, 90, 56)
                )
                screen_button("Heater", to="HEATER", at=(6, 190, 92, 50))
                screen_button("Service", to="SERVICE", at=(110, 188, 100, 52))
                screen_button("Recipe", to="RECIPE", at=(219, 191, 95, 50))
            with screen(2, "HEATER", title_bar=False):
                text("HEATER", at=(110, 4, 90, 22), **_SMALL)
                lamp("Heater", tag="HEAT_RUN", at=(10, 40, 90, 60))
                button("ON", tag="HEAT_A", at=(112, 42, 90, 56))
                button("OFF", tag="HEAT_B", at=(211, 38, 95, 63))
                button("Fan ON", tag="FAN_START", at=(12, 118, 90, 50))
                button("Halt", tag="FAN_STOP", at=(112, 116, 90, 55))
                screen_button("Back", to="SCR1", at=(225, 190, 88, 50))
            with screen(3, "SERVICE", title_bar=False):
                text("SERVICE", at=(100, 2, 120, 24), **_SMALL)
                numeric_display("Level", tag="LEVEL", digits=4, at=(8, 34, 90, 55))
                numeric_display("Step", tag="STEP", digits=2, at=(108, 32, 86, 57))
                numeric_display("Batches", tag="BATCHES", digits=5, at=(204, 33, 110, 56))
                lamp("Lid", tag="LID_SHUT", at=(8, 100, 72, 52))
                lamp("Empty", tag="EMPTY", at=(86, 98, 104, 52))
                button("Hand", tag="HAND", action="toggle", at=(200, 101, 84, 50))
                button("Reset", tag="RESET", at=(8, 186, 84, 52))
                screen_button("Main", to="SCR1", at=(228, 188, 86, 50))
            with screen(4, "RECIPE", title_bar=False):
                text("RECIPE", at=(100, 2, 120, 24), **_SMALL)
                screen_button("Zurück", to="SCR1", at=(232, 2, 82, 50))
                text_entry("Name", tag="RECIPE", at=(8, 60, 220, 56))
                numeric_display("Step", tag="STEP", digits=2, at=(240, 60, 72, 56))
                button("Horn off", tag="HORN_OFF", at=(12, 180, 110, 50))
                screen_button(">>", to="NOTES", at=(230, 180, 84, 50))
            with screen(5, "NOTES", title_bar=False):
                button("ON", tag="LIGHT_A", at=(10, 20, 100, 60))
                button("OFF", tag="LIGHT_B", at=(120, 20, 100, 60))
                lamp("Lid", tag="LID_SHUT", at=(10, 120, 100, 60))
                screen_button("Back", to="RECIPE", at=(230, 190, 84, 50))
    return hmi


def project() -> ScreenProject:
    """Return the old screens as a project that no file has."""
    hmi = screens()
    alarms = (MicroAlarm("MIXER EMPTY", when("EMPTY", "==", 1), beep=True),)
    return ScreenProject(
        PANEL_EA3_4IN,
        hmi.screens,
        {tag.tag_name: tag for tag in TAGS},
        losses=(),
        alarms=alarms,
        path=Path("mixer.mgp"),
    )
