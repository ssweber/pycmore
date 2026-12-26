"""Tests of the panel sizes: where the objects are, and which panels the writers accept."""

from __future__ import annotations

import re
import sys
import warnings
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore import screens
from pycmore.ea9 import build
from pycmore.ea9._container import MICRO as FORMAT
from pycmore.ea9._container import parse_container
from pycmore.ea9._micro import PANEL_TYPE_AT
from pycmore.ea9._panels import CM5_PANELS, EA9_MODELS, EA9_PANELS, PanelSize
from pycmore.ea9._records import parse_screen
from pycmore.ea9.micro import _overlap_problems, read_micro, write_micro
from pycmore.ea9.objects import Screen
from pycmore.ea9.project import write_ea9
from pycmore.live._screenshot import PANEL_SIZES, is_panel
from pycmore.tags import Tag, TagDataType

from .panel_candidates import EA9, MICRO, PANELS, TAGS, corners

windows = pytest.mark.skipif(sys.platform != "win32", reason="The tags need the Jet database.")
EACH_PANEL = pytest.mark.parametrize("size", (PANELS | EA9).values(), ids=PANELS | EA9)

# The projects for all panels have the same tags.
pytestmark = pytest.mark.usefixtures("jet_memory")


def _filled(size: PanelSize) -> Any:
    """Return a panel with screens that a user could write, and no place or size."""
    with build.panel(size) as hmi:
        with build.screen(1, "Pump", next=2):
            with build.row():
                build.button("Start", tag="Start", role="start")
                build.lamp("Running", tag="Run")
            with build.row():
                build.numeric_display("Flow", tag="Flow", digits=4)
                build.numeric_entry("Speed", tag="Speed", digits=4)
        with build.screen(2, "Tank", back=1):
            build.text("Level")
            with build.row():
                build.screen_button("Pump", to=1)
                build.box()
    return hmi


def _edges(objects: Any) -> dict[str, tuple[int, int, int, int]]:
    """Return the left, top, right and bottom edge of each object. A record has these four numbers."""
    return {
        obj.name: obj.rect
        if isinstance(obj.rect, tuple)
        else (obj.rect.x, obj.rect.y, obj.rect.right, obj.rect.bottom)
        for obj in objects
    }


def test_the_constants_are_the_sizes_of_the_cm5_panels() -> None:
    assert {(size.width, size.height) for size in CM5_PANELS} == set(PANEL_SIZES)
    assert [size for size in CM5_PANELS if size.small] == [build.PANEL_4IN]


def test_the_ea9_panels() -> None:
    sizes = {name: (size.width, size.height) for name, size in EA9_PANELS.items()}
    assert sizes == {
        "PANEL_EA9_6IN": (320, 240),
        "PANEL_EA9_7IN": (800, 480),
        "PANEL_EA9_8IN": (800, 600),
        "PANEL_EA9_10IN": (800, 600),
        "PANEL_EA9_10IN_WIDE": (1024, 600),
        "PANEL_EA9_12IN": (800, 600),
        "PANEL_EA9_15IN": (1024, 768),
        "PANEL_EA9_RHMI": (1280, 720),
    }
    assert {name: getattr(screens, name) for name in sizes} == EA9_PANELS
    assert {name for _, name in EA9_MODELS.values()} == EA9_PANELS.keys()
    assert [name for name, size in EA9_PANELS.items() if size.small] == ["PANEL_EA9_6IN"]


def test_panels_with_the_same_pixels_are_equal() -> None:
    """`read_ea9` finds the panel by its pixels, so each number of pixels must have one `PanelSize`."""
    known: dict[tuple[int, int], PanelSize] = {}
    for size in (*CM5_PANELS, *EA9_PANELS.values()):
        assert known.setdefault((size.width, size.height), size) == size


def test_portrait_turns_a_panel() -> None:
    assert build.PANEL_10IN.portrait == PanelSize(600, 1024)
    assert build.PANEL_4IN.portrait == PanelSize(272, 480, small=True)
    assert build.PANEL_10IN.portrait.portrait == build.PANEL_10IN.portrait


# Two standard buttons beside each other are too wide for a panel of 240 x 320 pixels. The next test is about it.
FITTING = {
    name: size for name, size in (PANELS | MICRO | EA9).items() if "T6CL portrait" not in name
}


@pytest.mark.parametrize("size", FITTING.values(), ids=FITTING)
def test_the_standard_sizes_fit_on_each_panel(size: PanelSize) -> None:
    with warnings.catch_warnings(action="error"):
        hmi = _filled(size)
    for screen in hmi.screens:
        for obj in screen.objects:
            assert obj.rect.right <= size.width
            assert obj.rect.bottom <= size.height


@pytest.mark.parametrize(("columns", "width"), [(1, None), (2, 100), (2, None)])
def test_an_ea3_t6cl_in_portrait_has_two_columns_only_with_a_width(
    columns: int, width: int | None
) -> None:
    with warnings.catch_warnings(record=True) as warned:
        warnings.simplefilter("always")
        with (
            build.panel(build.PANEL_EA3_6IN.portrait),
            build.screen(1, "Main"),
            build.grid(columns),
        ):
            for number in range(3 * columns):
                build.button(str(number), tag="Panel Bit", width=width)
    assert bool(warned) == (columns == 2 and width is None)


@windows
@EACH_PANEL
def test_write_ea9_keeps_each_place(tmp_path: Path, size: PanelSize) -> None:
    hmi = corners(size)
    file = tmp_path / "corners.eap9"
    write_ea9(file, hmi)
    (record,) = parse_container(file.read_bytes()).screens
    assert _edges(parse_screen(record).objects) == _edges(hmi.screens[0].objects)


@pytest.mark.parametrize("as_list", [False, True])
@pytest.mark.parametrize(
    ("size", "panel_type"), list(zip(MICRO.values(), (20, 21, 16, 17), strict=True)), ids=MICRO
)
def test_write_micro_names_the_panel(
    tmp_path: Path, size: PanelSize, panel_type: int, as_list: bool
) -> None:
    with build.panel(size) as hmi, build.screen(1, "Corners", title_bar=False):
        build.box(at=(size.width - 60, size.height - 60, 60, 60))
    file = tmp_path / "corners.mgp"
    write_micro(file, hmi.screens if as_list else hmi, click="serial")
    project = parse_container(file.read_bytes(), FORMAT)
    first = project.sections[0]
    assert first is not None and first[PANEL_TYPE_AT] == panel_type
    objects = parse_screen(project.screens[0], FORMAT).objects
    assert _edges(objects) == _edges(hmi.screens[0].objects)


@windows
@pytest.mark.parametrize("model", MICRO)
def test_a_copy_of_a_micro_project_keeps_its_panel(tmp_path: Path, model: str) -> None:
    hmi = corners(MICRO[model])
    file, copy = tmp_path / "corners.mgp", tmp_path / "copy.mgp"
    write_micro(file, hmi, click="ethernet")
    old = read_micro(file)
    assert (old.panel, old.model, old.losses) == (hmi.size, model.split()[0], ())
    write_micro(copy, old.screens, old.tags, click="ethernet")
    project = read_micro(copy)
    assert (project.panel, project.model) == (hmi.size, model.split()[0])
    assert {screen.panel for screen in project.screens} == {hmi.size}
    assert _edges(project.screens[0].objects) == _edges(hmi.screens[0].objects)


def test_write_micro_needs_the_panel_of_each_screen(tmp_path: Path) -> None:
    known = _filled(build.PANEL_EA3_6IN).screens[0]
    unknown = Screen(2, "Tank")
    with pytest.raises(ValueError, match="Screen 2 does not say .*panel=PANEL_EA3_4IN"):
        write_micro(tmp_path / "a.mgp", [known, unknown], TAGS, click="serial")
    with pytest.raises(TypeError, match="Screen 2: panel is 'EA3-T6CL'. Pass a PanelSize"):
        replace(unknown, panel="EA3-T6CL")
    write_micro(tmp_path / "a.mgp", [replace(unknown, panel=known.panel)], click="serial")


def test_a_page_with_a_text_names_the_constant_of_its_size() -> None:
    with build.panel(PanelSize(240, 320, small=True)) as hmi, build.screen(1, "Main"):
        build.text("Level")
    problems = "\n".join(_overlap_problems("Screen 1", hmi.screens[0]))
    assert "build the screen with panel(PANEL_EA3_6IN.portrait)" in problems


@pytest.mark.parametrize(
    ("sizes", "said"),
    [
        (
            (build.PANEL_4IN, build.PANEL_10IN),
            "panels of 480 x 272 pixels (screen 1) and 1024 x 600 pixels (screen 2)",
        ),
        (
            (build.PANEL_EA3_4IN, build.PANEL_EA3_6IN),
            "480 x 272 pixels (C-more Micro, screen 1) and 320 x 240 pixels (C-more Micro, screen 2)",
        ),
        (
            (build.PANEL_4IN, build.PANEL_EA3_4IN),
            "480 x 272 pixels (screen 1) and 480 x 272 pixels (C-more Micro, screen 2)",
        ),
    ],
)
def test_screens_for_two_panels_are_refused(
    tmp_path: Path, sizes: tuple[PanelSize, PanelSize], said: str
) -> None:
    screens = [_filled(size).screens[n] for n, size in enumerate(sizes)]
    with pytest.raises(ValueError, match=re.escape(said)):
        write_ea9(tmp_path / "two.eap9", screens, TAGS)
    with pytest.raises(ValueError, match=re.escape(said)):
        write_micro(tmp_path / "two.mgp", screens, TAGS, click="serial")
    assert not list(tmp_path.iterdir())


def test_a_size_that_is_no_number_is_named_by_panel() -> None:
    width: Any = "1024"
    size = PanelSize(width, 600).portrait
    with pytest.raises(build.LayoutError, match="size.width='1024'"), build.panel(size):
        pass


@pytest.mark.parametrize(
    ("size", "advised"),
    [(build.PANEL_4IN, False), (build.PANEL_7IN, False), (build.PANEL_22IN, True)],
)
def test_advice_about_a_height_knows_the_panel(size: PanelSize, advised: bool) -> None:
    long = Tag("Long", TagDataType.ASCII_STRING, data_count=100)
    with pytest.raises(build.LayoutError) as caught, build.panel(size, tags=[long]):
        with build.screen(1, "Main"):
            build.text_display("", tag="Long", width=160, height=60)
    assert ("pixels high" in str(caught.value)) == advised


@pytest.mark.parametrize(("size", "advised"), [(build.PANEL_7IN, False), (build.PANEL_22IN, True)])
def test_advice_about_a_scale_knows_the_panel(size: PanelSize, advised: bool) -> None:
    settings = {"divisions.major": 20, "divisions.tick_numbers": True}
    with pytest.raises(build.LayoutError) as caught, build.panel(size), build.screen(1, "Main"):
        build.bar("S", tag="S", limits=(-32768, 32767), width=300, height=150, settings=settings)
    assert ("ake it at least" in str(caught.value)) == advised


def test_is_panel() -> None:
    assert is_panel(1024, 600) and is_panel(600, 1024)
    assert not is_panel(1000, 600)
