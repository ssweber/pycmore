"""Live test of the limits of objects with decimals in C-more 9.03.

`convert_ea9` converts two screens on a hidden desktop, and the test reads the limits and the zones back
from the file that C-more wrote. The screens fit a CM5-T4W. `build_decimals` says what to try on a panel.

The test runs only with PYCMORE_LIVE=1, as tests/test_cli_live.py does.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import project
from pycmore.ea9._object import StyledObject
from pycmore.ea9.build import (
    PANEL_4IN,
    bar,
    gauge,
    numeric_display,
    numeric_entry,
    panel,
    row,
    screen,
    screen_button,
    slider,
)
from pycmore.ea9.cmpv import convert_ea9
from pycmore.ea9.objects import Screen
from pycmore.ea9.project import write_ea9
from pycmore.tags import Tag, TagDataType
from tests.test_cmore_runner import cd, cr
from tests.test_ea9_project_live import read_screen

T = TagDataType
TAGS = [
    Tag("Percent", T.SIGNED_INT_16),
    Tag("Offset", T.SIGNED_INT_32),
    Tag("Ratio", T.FLOATING_PT_32),
    Tag("Level", T.UNSIGNED_INT_16),
]
# The keys of the settings in the file of C-more.
LOW, HIGH, START, EDGE_1, EDGE_2 = 0x354, 0x355, 0x35A, 0x329, 0x32C
# The numbers in the file, by the label of the object.
EXPECTED = {
    "0.0 to 100.0": {LOW: 0, HIGH: 1000},
    "-5.00 to 5.00": {LOW: -500, HIGH: 500},
    "0.5 to 99.5": {LOW: 0.5, HIGH: 99.5},
    "Slider": {LOW: 0, HIGH: 1000},
    "Gauge": {LOW: 0, HIGH: 1000, EDGE_1: 600, EDGE_2: 805},
    "Bar": {LOW: 0, HIGH: 1000, START: 505},
}


def build_decimals() -> tuple[Screen, ...]:
    """Return the two screens.

    On a panel, each entry must accept the two numbers of its label and refuse a number outside them. The
    display next to it shows the number in the tag. If the slider is at its right end, "In the tag" must
    show 1000, the gauge and the bar must be full, and the gauge must be in its red zone.
    """
    size: dict[str, Any] = {"grow": 1, "height": 60}
    scale: dict[str, Any] = {"limits": (0, 100), "digits": 4, "decimals": 1}
    with panel(PANEL_4IN) as hmi:
        with screen(51, "Limits with decimals"):
            with row(grow=1):
                numeric_entry("0.0 to 100.0", tag="Percent", limits=(0, 100), decimals=1, **size)
                numeric_entry("-5.00 to 5.00", tag="Offset", limits=(-5, 5), decimals=2, **size)
                numeric_entry("0.5 to 99.5", tag="Ratio", limits=(0.5, 99.5), decimals=1, **size)
            with row(grow=1):
                numeric_display("Percent, in the tag", tag="Percent", **size)
                numeric_display("Offset, in the tag", tag="Offset", **size)
                screen_button("Scales", to=52, **size)
        with screen(52, "Scales with decimals", title_bar=False):
            with row(grow=1):
                slider("Slider", tag="Level", grow=1, **scale)
                start = {"bipolar.enabled": True, "bipolar.value": 50.5}
                bar("Bar", tag="Level", grow=1, settings=start, **scale)
            with row(grow=1):
                zones = {"warning": (60, 80.5), "danger": (80.5, 100)}
                gauge("Gauge", tag="Level", zones=zones, grow=2, **scale)
                numeric_display("In the tag", tag="Level", **size)
                screen_button("Limits", to=51, **size)
    return hmi.screens


def test_the_screens_can_be_written(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Jet, which writes the tags, runs only on Windows.
    monkeypatch.setattr(project, "_add_tags", lambda section, *_, **__: section)
    write_ea9(tmp_path / "decimals.eap9", build_decimals(), TAGS)


@pytest.mark.cmore
def test_cmore_keeps_the_limits_of_the_number_in_the_tag(tmp_path: Path) -> None:
    pages = build_decimals()
    source, converted = tmp_path / "decimals.eap9", tmp_path / "decimals.cmpv"
    write_ea9(source, pages, TAGS)
    out = tmp_path / "reopened"
    out.mkdir()
    owner = "live test of the decimals"
    with cd.CmoreLock(cd.default_lock_path(), owner) as lock:
        with cd.StartTurn(lock.path):
            assert convert_ea9(source, converted, timeout=cr.STEP_TIMEOUT).screens == (51, 52)
        with cd.cmore_session(owner, held=lock) as (desktop, pid):
            s = cr.Session(desktop, pid, out, cr.Settings())
            s.start()
            s.open(converted)
            assert desktop.temp_folder is not None
            files = {p.name: p.read_bytes() for p in desktop.temp_folder.rglob("Scr*.kescr")}
            s.close()

    found = {}
    for page in pages:
        _, objects = read_screen(files[f"Scr{page.number}.kescr"])
        by_place = {each["rect"]: each["values"] for each in objects}
        for obj in page.objects:
            assert isinstance(obj, StyledObject)
            label, box = getattr(obj, "label", None), obj.rect
            if label is None or label.text not in EXPECTED:
                continue
            values = by_place[box.x, box.y, box.right, box.bottom]
            # C-more leaves out a lowest number of 0.
            found[label.text] = {key: values.get(key, 0) for key in EXPECTED[label.text]}
    assert found == EXPECTED
