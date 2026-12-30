"""Live test of the functions `slider`, `up_down`, `bar`, `gauge` and `thumbwheel` in C-more 9.03.

`convert_ea9` converts a project with these objects on a hidden desktop. The runner opens the
`.cmpv`. The test compares the names, the rectangles and the uses of the tags with the dataclasses,
and saves a picture of each screen in the folder ``reopened/shots`` of its temporary folder.

The test runs only with PYCMORE_LIVE=1, as tests/test_cli_live.py does.
"""

from __future__ import annotations

import struct
from dataclasses import replace
from pathlib import Path

import pytest

from pycmore.ea9 import objects
from pycmore.ea9._object import ProjectContents, StyledObject
from pycmore.ea9.build import (
    CLASSIC,
    PANEL_7IN,
    PLANT_DARK,
    PLANT_LIGHT,
    PLANT_LIGHT_PLAIN_BUTTONS,
    Panel,
    Screen,
    Theme,
    bar,
    column,
    gauge,
    numeric_display,
    row,
    slider,
    thumbwheel,
    up_down,
)
from pycmore.ea9.cmpv import convert_ea9
from pycmore.ea9.kinds.meters import BarStyle
from pycmore.ea9.kinds.sliders import SliderInput, SliderStyle
from pycmore.ea9.kinds.up_downs import ThumbwheelStyle
from pycmore.ea9.project import write_ea9
from pycmore.tags import Tag, TagDataType
from tests.test_cli_live import cli
from tests.test_cmore_runner import cd, cr
from tests.test_ea9_project_live import listed_objects, project_rows, tag_row, uses_of

T = TagDataType
TAGS = [
    Tag("Speed", T.SIGNED_INT_16),
    Tag("Level", T.UNSIGNED_INT_16),
    Tag("Pressure", T.UNSIGNED_INT_32),
    Tag("Batch", T.BCD_INT_16),
    Tag("Flow", T.FLOATING_PT_32),
    Tag("Offset", T.SIGNED_INT_32),
    Tag("Count", T.BCD_INT_32),
]


def _shortest(number: int, name: str, theme: Theme) -> tuple[objects.Screen, ...]:
    """Return a screen with the shortest call of each function."""
    with Panel(PANEL_7IN, theme) as hmi:
        with Screen(number, f"Dials, {name}"):
            with row():
                slider("Speed, rpm", tag="Speed", limits=(0, 1800))
                bar("Level, %", tag="Level", limits=(0, 100))
            with row():
                zones = {"warning": (150, 180), "danger": (180, 200)}
                gauge("Pressure, psi", tag="Pressure", limits=(0, 200), zones=zones)
                up_down("Speed", tag="Speed", step=10, limits=(0, 1800))
                thumbwheel("Batch", tag="Batch")
    return hmi.screens


def _others() -> tuple[objects.Screen, ...]:
    """Return screens with the other directions, zones and data types."""
    with Panel(PANEL_7IN) as hmi:
        with Screen(5, "Upright"), row():
            for style in (SliderStyle.UP, SliderStyle.DOWN):
                settings = {"look": style}
                slider(f"Slider {style.name}", tag="Flow", limits=(0, 1.5), settings=settings)
            for style in (BarStyle.UP, BarStyle.DOWN):
                settings = {"look": style}
                bar(f"Bar {style.name}", tag="Offset", limits=(-50, 50), settings=settings)
        with Screen(6, "Left and rings"):
            with row():
                settings = {"look": SliderStyle.LEFT}
                slider("Slider LEFT", tag="Count", limits=(0, 100), settings=settings)
                settings = {"look": BarStyle.LEFT}
                bar("Bar LEFT", tag="Count", limits=(0, 100), settings=settings)
            with row():
                for style in (BarStyle.CIRCLE_1, BarStyle.CIRCLE_3):
                    settings = {"look": style}
                    name = f"Bar {style.name}"
                    bar(name, tag="Level", limits=(0, 100), height=200, settings=settings)
        with Screen(7, "Zones and types"):
            with row():
                zones = {"danger": ((0, 20), (80, 100)), "warning": ((20, 40), (60, 80))}
                gauge("Zones at both ends", tag="Level", limits=(0, 100), zones=zones, width=240)
                zones = {"warning": (10, 30), "danger": (60, 80)}
                gauge("Zones inside", tag="Speed", limits=(0, 100), zones=zones, width=240)
                gauge("No zones", tag="Flow", limits=(0, 10), width=240)
            with row():
                up_down("Flow", tag="Flow", step=0.5, limits=(0, 10))
                up_down("Count", tag="Count", step=1)
                thumbwheel("Level", tag="Level")
                numeric_display("Count", tag="Count", digits=4, width=100)
        with Screen(8, "Buttons in place", title_bar=False), row():
            enter = {"object_style": ThumbwheelStyle.ENTER}
            thumbwheel("Batch", tag="Batch", digits=3, settings=enter)
            with column():
                on_demand = {"input_type": SliderInput.ON_DEMAND}
                slider("Speed, rpm", tag="Speed", limits=(0, 1800), settings=on_demand)
                tenths = {"display.fractional_digits": 1}
                gauge("Level, %", tag="Level", limits=(0, 100), settings=tenths)
        # The picture shows whether C-more cuts a number that reaches outside the slider.
        with Screen(9, "Long numbers"), row():
            slider("Slider to 10000", tag="Level", limits=(0, 10000))
            bar("Bar to 10000", tag="Level", limits=(0, 10000))
    return hmi.screens


def build_dials() -> tuple[objects.Screen, ...]:
    """Return the screens of the project."""
    themes = {
        "light": PLANT_LIGHT,
        "plain": PLANT_LIGHT_PLAIN_BUTTONS,
        "dark": PLANT_DARK,
        "classic": CLASSIC,
    }
    pages = [_shortest(n, name, theme) for n, (name, theme) in enumerate(themes.items(), 1)]
    return (*(page for part in pages for page in part), *_others())


def _fitted(page: objects.Screen) -> objects.Screen:
    """Return *page* as `write_ea9` writes it."""
    contents = ProjectContents({tag.tag_name: tag for tag in TAGS}, range(1, 10))
    return replace(
        page,
        objects=tuple(
            obj.fitted(contents) if isinstance(obj, StyledObject) else obj for obj in page.objects
        ),
    )


def test_every_object_of_the_project_fits_its_tag() -> None:
    contents = ProjectContents({tag.tag_name: tag for tag in TAGS}, range(1, 10))
    objects = [obj for page in build_dials() for obj in page.objects]

    assert len(objects) == 4 * 8 + 4 * 3 + 4 + 4 + 7 + 4 + 2
    for obj in objects:
        assert isinstance(obj, StyledObject)
        assert [*obj.problems(contents)] == []


@pytest.mark.cmore
def test_cmore_converts_the_dials_and_keeps_their_names_places_and_tags(tmp_path: Path) -> None:
    pages = build_dials()
    source, converted = tmp_path / "dials.eap9", tmp_path / "dials.cmpv"
    write_ea9(source, pages, TAGS)
    out = tmp_path / "reopened"
    out.mkdir()
    owner = "live test of the dials"
    with cd.CmoreLock(cd.default_lock_path(), owner) as lock:
        with cd.StartTurn(lock.path):
            assert convert_ea9(source, converted, timeout=cr.STEP_TIMEOUT).screens == tuple(
                page.number for page in pages
            )
        with cd.cmore_session(owner, held=lock) as (desktop, pid):
            s = cr.Session(desktop, pid, out, cr.Settings())
            s.start()
            s.open(converted)
            names = listed_objects(s, pages[0])
            rows, _ = project_rows(desktop, pid, out / "tables.json")
            assert desktop.temp_folder is not None
            files = {p.name: p.read_bytes() for p in desktop.temp_folder.rglob("Scr*.kescr")}
            code, shots = cli(desktop, "screenshot", "--all", str(out / "shots"), "--pid", str(pid))
            s.close()

    assert code == 0, shots
    assert not any(each["blank"] for each in shots["screens"])
    # The list starts with the object in front.
    assert names == [obj.name for obj in reversed(pages[0].objects)]
    written = [_fitted(page) for page in pages]
    assert rows == [tag_row(tag, uses_of(written, tag.tag_name)) for tag in TAGS]
    for page in pages:
        data = files[f"Scr{page.number}.kescr"]
        for obj in page.objects:
            assert isinstance(obj, StyledObject)
            rect = obj.rect
            stored = struct.pack("<4h", rect.x, rect.y, rect.right, rect.bottom)
            assert stored in data, f"Screen {page.number}: C-more moved {obj.name}."
