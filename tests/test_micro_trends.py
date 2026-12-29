"""Test `trend` for a C-more Micro: what the call accepts, and what the project then has.

`tests/test_simulator_micro_trends_live.py` tests what the operator sees.
"""

from __future__ import annotations

import re
import sys
import warnings
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore import Tag, TagDataType
from pycmore.ea9 import _micro
from pycmore.ea9._container import MICRO
from pycmore.ea9._fonts import Font
from pycmore.ea9._records import Property, format_project, parse_project
from pycmore.ea9._schema import LabelPosition
from pycmore.ea9._script import made_script
from pycmore.ea9.kinds.trends import IntervalUnit, LineTrendGraph, SampleBy
from pycmore.ea9.micro import ScreenProject, read_micro, write_micro
from pycmore.ea9.move import move_screens
from pycmore.ea9.objects import StaticText
from pycmore.ea9.svg import to_svg
from pycmore.screens import (
    PANEL_4IN,
    PANEL_EA3_4IN,
    PANEL_EA3_6IN,
    PLANT_LIGHT,
    LayoutError,
    PanelSize,
    numeric_display,
    panel,
    screen,
    trend,
    write_ea9,
)

from .ea9_reports import whole_texts

_T = TagDataType
TAGS = [
    Tag("Level", _T.SIGNED_INT_16),
    Tag("Flow", _T.UNSIGNED_INT_16),
    Tag("Heat", _T.FLOATING_PT_32),
    Tag("Trigger", _T.DISCRETE),
    *(Tag(f"T{n}", _T.SIGNED_INT_16) for n in range(9)),
]
SIZES = pytest.mark.parametrize("size", [PANEL_EA3_4IN, PANEL_EA3_6IN], ids=["4 inch", "6 inch"])
windows = pytest.mark.skipif(sys.platform != "win32", reason="Tags need the Jet database.")


def _screens(add: Callable[[], None], size: PanelSize = PANEL_EA3_4IN) -> Any:
    with panel(size, PLANT_LIGHT, tags=TAGS) as hmi, screen(1, "Main", title_bar=False):
        add()
    return hmi.screens


def _call(**values: Any) -> Callable[[], None]:
    """Return a call of `trend` with *values*. Without them, it has a tag and limits."""
    values = {"label": "Level", "tag": "Level", "limits": (0, 100), **values}
    return lambda: trend(**values)


def _trend_of(screens: Any) -> LineTrendGraph:
    (obj,) = (each for each in screens[0].objects if isinstance(each, LineTrendGraph))
    return obj


def _added(size: PanelSize = PANEL_EA3_4IN, **values: Any) -> LineTrendGraph:
    return _trend_of(_screens(_call(**values), size))


def _problem(**values: Any) -> str:
    with pytest.raises(LayoutError) as caught:
        _screens(_call(**values))
    (problem,) = caught.value.problems
    return problem


def _read(folder: Path, **values: Any) -> ScreenProject:
    write_micro(folder / "new.mgp", _screens(_call(**values)), TAGS)
    return read_micro(folder / "new.mgp")


def _seconds(obj: LineTrendGraph) -> int:
    """Return the time from the first point to the last one of a full graph."""
    assert obj.points is not None and obj.interval is not None and obj.interval_unit is not None
    size = {IntervalUnit.SECONDS: 1, IntervalUnit.MINUTES: 60, IntervalUnit.HOURS: 3600}
    return (obj.points - 1) * obj.interval * size[obj.interval_unit]


def _changed(folder: Path, change: Callable[[tuple[Property, ...]], Any], **values: Any) -> Any:
    """Return what `read_micro` reads after *change* changed the settings of the trend in the file."""
    _read(folder, **values)
    project = parse_project((folder / "new.mgp").read_bytes(), MICRO)
    (page,) = (each for each in project.screens if each.objects)
    record, *others = page.objects
    assert record.type_name == "LineGraph"
    objects = (replace(record, properties=tuple(change(record.properties))), *others)
    screens = tuple(replace(p, objects=objects) if p is page else p for p in project.screens)
    (folder / "old.mgp").write_bytes(format_project(replace(project, screens=screens), MICRO))
    return read_micro(folder / "old.mgp")


# ---------------------------------------------------------------- the call


@SIZES
def test_the_call_is_that_of_a_cm5(size: PanelSize) -> None:
    obj = _added(size=size, minutes=10)
    assert [*_micro.refusals(obj)] == []
    assert (obj.tags, obj.range.minimum, obj.range.maximum) == (("Level",), 0, 100)
    assert _seconds(obj) == 600
    assert obj.rect.bottom <= size.height - 8


@pytest.mark.parametrize("minutes", [1 / 6, 0.5, 1, 7, 10, 60, 1000, 23 * 7 * 24 * 60])
def test_the_graph_covers_the_minutes_with_at_most_24_points(minutes: float) -> None:
    obj = _added(minutes=minutes)
    assert obj.points is not None and 4 <= obj.points <= 24
    assert minutes * 60 - 1e-6 <= _seconds(obj) <= minutes * 60 * 1.1 + 1


def test_a_longer_time_is_an_error() -> None:
    assert "which is 23 weeks." in _problem(minutes=24 * 7 * 24 * 60)


def test_a_trigger_tag_takes_the_place_of_the_time() -> None:
    obj = _added(settings={"trigger_tag": "Trigger"})
    assert (obj.sample_by, obj.trigger_state, obj.points) == (SampleBy.TAG, 1, 24)


@windows
def test_the_file_has_the_stored_points_of_the_dialog(tmp_path: Path) -> None:
    """A graph of 10 points from the dialog of EA1-PGM stores 11."""
    seen: dict[int, Any] = {}

    def look(properties: tuple[Property, ...]) -> tuple[Property, ...]:
        seen.update({item.id: item.value for item in properties if item.id in (0x235C, 0x335B)})
        return properties

    _changed(tmp_path, look, settings={"points": 10, "interval": 10})
    assert seen == {0x235C: 10, 0x335B: 11}


def test_a_trend_has_at_most_8_lines() -> None:
    names = [f"T{n}" for n in range(9)]
    problem = _problem(tag=None, tags=names)
    assert "A trend has at most 8 lines. Add another trend for the others." in problem
    # Without dashes, only the color tells the lines apart.
    assert len({*(_added(tag=None, tags=names[:8]).line_colors or ())}) == 8


@pytest.mark.parametrize(
    ("setting", "advice"),
    [
        ({"points": 25, "interval": 5}, "Its graph has 4 to 24 points."),
        ({"stored_points": 100}, "It keeps no points for later. Set it to None."),
        ({"times": True}, "Its graph shows no times."),
        ({"buttons.scroll": True}, "Its graph has no buttons."),
        ({"buttons.pause": True}, "Its graph has no buttons."),
        ({"buttons.stop": True}, "Its graph has no buttons."),
        ({"line_styles": ("thick_solid",)}, "line_colors can tell the lines apart."),
        ({"back_color": 3}, "Set chart_color."),
        ({"grid_color": 3}, "Set axis_color."),
        ({"number_color": 3}, "Set axis_color."),
    ],
    ids=lambda value: next(iter(value)) if isinstance(value, dict) else "",
)
def test_what_a_micro_cannot_do_is_an_error_with_advice(
    setting: dict[str, Any], advice: str
) -> None:
    problem = _problem(settings=setting)
    assert next(iter(setting)) in problem and advice in problem


@pytest.mark.parametrize(
    "settings",
    [
        {"points": 24, "interval": 5},
        {"stored_points": None},
        {"x_axis.title": "10 minutes"},
        {"buttons.scroll": False, "buttons.stop": False},
        {"line_colors": (3,)},
        {"chart_color": 3},
        {"axis_color": 3},
    ],
    ids=lambda settings: next(iter(settings)),
)
def test_the_advice_works(settings: dict[str, Any]) -> None:
    assert [*_micro.refusals(_added(settings=settings))] == []


# ---------------------------------------------------------------- the names of the lines


@SIZES
def test_each_name_is_a_text_inside_the_rectangle_of_the_call(size: PanelSize) -> None:
    names = {"Level": "Tank", "Flow": "Pump", "Heat": "Oil"}
    page = _screens(_call(tag=None, tags=names, at=(8, 8, 300, 150)), size)
    graph = _trend_of(page)
    texts = [each for each in page[0].objects if isinstance(each, StaticText)]
    assert len(page[0].objects) == 1 + len(texts)
    assert [text.content.text for text in texts] == [*names.values()]
    assert tuple(text.content.text_color for text in texts) == graph.line_colors
    assert (graph.rect.x, graph.rect.y, graph.rect.width) == (8, 8, 300)
    assert graph.rect.bottom <= min(text.rect.y for text in texts)
    assert max(text.rect.bottom for text in texts) == 158
    assert max(text.rect.right for text in texts) <= 308
    assert [refusal for each in page[0].objects for refusal in _micro.refusals(each)] == []


def test_one_line_has_no_name_below_the_graph() -> None:
    assert len(_screens(_call())[0].objects) == 1


# ---------------------------------------------------------------- the file


@windows
def test_a_trend_reads_back_as_the_call_made_it(tmp_path: Path) -> None:
    settings = {"x_axis.title": "1 minute", "y_axis.title": "Liters", "label.position": "bottom"}
    project = _read(tmp_path, minutes=1, settings=settings)
    assert project.losses == ()
    obj = _trend_of(project.screens)
    made = _added(minutes=1, settings=settings)
    assert obj.tags == ("LEVEL",)  # C-more Micro has names in capitals only.
    for path in ("rect", "points", "interval", "interval_unit", "range", "line_colors"):
        assert getattr(obj, path) == getattr(made, path), path
    assert (obj.x_axis.title, obj.y_axis.title) == ("1 minute", "Liters")
    assert obj.label.position is LabelPosition.BOTTOM
    assert obj.extra == ()


@windows
def test_a_trigger_tag_reads_back_without_an_interval(tmp_path: Path) -> None:
    project = _read(tmp_path, settings={"trigger_tag": "Trigger"})
    obj = _trend_of(project.screens)
    assert project.losses == ()
    assert (obj.trigger_tag, obj.interval) == ("TRIGGER", None)
    # So `write_micro` accepts what `read_micro` read.
    write_micro(tmp_path / "again.mgp", project.screens, project.tags)


@windows
def test_a_trend_without_settings_has_the_defaults_of_ea1_pgm(tmp_path: Path) -> None:
    keep = {0x61F6, 0xB08D, 0x267D}  # The name, the tags and the data type.
    project = _changed(tmp_path, lambda items: [item for item in items if item.id in keep])
    obj = _trend_of(project.screens)
    assert (obj.line_colors, obj.decimals) == ((0,), 2)
    assert (obj.x_axis.title, obj.y_axis.title) == ("X Axis", "Y Axis")
    moved = _trend_of(move_screens(project, PANEL_4IN).screens)
    # 9 intervals of 60 seconds, from 0 to 100.
    assert (moved.points, moved.interval, moved.range.maximum) == (9, 60, 100.0)


@windows
@pytest.mark.parametrize("on", [False, True])
def test_the_tags_of_the_limits_are_named(tmp_path: Path, on: bool) -> None:
    def change(items: tuple[Property, ...]) -> list[Property]:
        (tags,) = (item.value for item in items if item.id == 0xB08D)
        assert isinstance(tags, tuple)
        tag: Any = tags[0][1]
        return [*items, Property(0x1353, on), Property(0x3078, tag), Property(0x3079, tag)]

    project = _changed(tmp_path, change)
    found = {loss.setting: loss for loss in project.losses}
    if on:
        # The panel would take its scale from the tags, and pycmore cannot write that.
        assert {*found} == {"Range", "LowTag", "HighTag"}
        with pytest.raises(ValueError, match="The scale then takes its ends from two tags"):
            write_micro(tmp_path / "no.mgp", project.screens, project.tags)
    else:
        assert {*found} == {"LowTag", "HighTag"} and all(loss.note for loss in project.losses)
        write_micro(tmp_path / "again.mgp", project.screens, project.tags)


@windows
def test_the_script_makes_the_call(tmp_path: Path) -> None:
    script = made_script(_read(tmp_path, minutes=5))
    assert script.missing == 0
    assert "trend(" in script.text and "Different" not in script.text


@windows
def test_the_script_makes_the_names_of_the_lines_one_time(tmp_path: Path) -> None:
    old = _read(tmp_path, tag=None, tags={"Level": "Tank", "Flow": "Inlet"})
    script = made_script(old)
    assert (script.missing, "Different" in script.text) == (0, False)
    (line,) = (line for line in script.text.splitlines() if "legend" in line)
    assert '"legend": False' in line
    # Each name is a text of the old project, and the call of the trend does not add it again.
    assert [script.text.count(f'text("{name}"') for name in ("Tank", "Inlet")] == [1, 1]


@windows
def test_a_trend_moves_to_a_cm5(tmp_path: Path) -> None:
    project = _read(tmp_path, minutes=10, settings={"x_axis.title": "10 minutes"})
    obj = _trend_of(project.screens)
    moved = move_screens(project, PANEL_4IN)
    new = _trend_of(moved.screens)
    # Both show the same time: the first point of a CM5 is one interval after the left edge.
    assert (new.points, new.interval) == ((obj.points or 0) - 1, obj.interval)
    assert (new.buttons.scroll, new.back_color) == (True, obj.chart_color)
    assert (new.range, new.x_axis.title) == (obj.range, "10 minutes")
    write_ea9(tmp_path / "moved.eap9", moved.screens, moved.tags)


def _moved_time(folder: Path, **settings: Any) -> tuple[Any, ...]:
    """Return the points, the interval, its unit and the notes about them after a move to a CM5."""
    moved = move_screens(_read(folder, settings=settings), PANEL_4IN)
    new = _trend_of(moved.screens)
    names = ("points", "interval", "interval_unit")
    notes = [str(loss) for loss in moved.losses if loss.setting in names]
    write_ea9(folder / "moved.eap9", moved.screens, moved.tags)
    return new.points, new.interval, new.interval_unit, "\n".join(notes)


@windows
@pytest.mark.parametrize(
    ("points", "interval", "unit", "expected"),
    [
        (10, 60, "seconds", (9, 60, IntervalUnit.SECONDS)),
        # A CM5 has at least 4 points, and each one adds an interval: 3 x 5 and 5 x 3 are both 15 seconds.
        (4, 5, "seconds", (5, 3, IntervalUnit.SECONDS)),
        # The longest interval of a CM5 is 3600 seconds, 1440 minutes or 168 hours.
        (10, 7200, "seconds", (9, 120, IntervalUnit.MINUTES)),
        (10, 20000, "seconds", (10, 300, IntervalUnit.MINUTES)),
        (10, 2880, "minutes", (9, 48, IntervalUnit.HOURS)),
    ],
)
def test_a_move_keeps_the_time_of_the_graph(
    tmp_path: Path, points: int, interval: int, unit: str, expected: tuple[int, int, IntervalUnit]
) -> None:
    settings = {"points": points, "interval": interval, "interval_unit": unit}
    *found, notes = _moved_time(tmp_path, **settings)
    assert tuple(found) == expected
    seconds = {"seconds": 1, "minutes": 60, "hours": 3600}
    new = found[0] * found[1] * seconds[found[2].name.lower()]
    assert new == (points - 1) * interval * seconds[unit]
    assert "shows the same time." in notes


@windows
@pytest.mark.parametrize(
    ("points", "interval", "unit", "expected", "note"),
    [
        (4, 1, "seconds", (4, 1, IntervalUnit.SECONDS), "The graph shows 4 seconds."),
        (24, 32767, "hours", (99, 168, IntervalUnit.HOURS), "The graph shows 16632 hours."),
    ],
)
def test_a_note_says_the_time_that_a_move_changes(
    tmp_path: Path, points: int, interval: int, unit: str, expected: tuple[Any, ...], note: str
) -> None:
    settings = {"points": points, "interval": interval, "interval_unit": unit}
    *found, notes = _moved_time(tmp_path, **settings)
    assert tuple(found) == expected
    assert note in notes


@windows
@pytest.mark.parametrize(
    ("points", "new", "note"),
    [(10, 9, "shows as many readings."), (4, 4, "shows one reading more,")],
)
def test_a_move_keeps_the_readings_of_a_trigger(
    tmp_path: Path, points: int, new: int, note: str
) -> None:
    found, _, _, notes = _moved_time(tmp_path, points=points, trigger_tag="Trigger")
    assert found == new
    assert note in notes


# ---------------------------------------------------------------- the size


def _placed(size: PanelSize, at: tuple[int, int, int, int], **values: Any) -> tuple[Any, str]:
    """Return the objects of a trend at *at*, and the warnings of its call."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        screens = _screens(_call(**{"tag": None, "label": "", "at": at, **values}), size)
    return screens[0].objects, "\n".join(whole_texts(caught))


def _names(count: int, name: str) -> dict[str, str]:
    return {f"T{n}": f"{name} {n}" for n in range(1, count + 1)}


LONG = "Temperature of the water in the big tank"
TOO_SMALL: dict[str, tuple[tuple[int, int], dict[str, Any]]] = {
    "8 long names": ((200, 100), {"tags": _names(8, "Temperature number")}),
    "8 long names, tiny": ((30, 10), {"tags": _names(8, "Temperature number")}),
    "8 names without a space": (
        (200, 100),
        {"tags": _names(8, "Temperatureofthewaterinthebigtank")},
    ),
    "2 names": ((300, 80), {"tags": _names(2, "Level")}),
    "2 names, label": ((300, 80), {"label": "Tank", "tags": _names(2, "Level")}),
    "name of 40 characters": ((160, 80), {"tags": {"T1": LONG, "T2": "B"}}),
    "vertical title": (
        (300, 130),
        {"tags": _names(2, "Level"), "settings": {"y_axis.title": "Liters in tank"}},
    ),
    "horizontal title": (
        (150, 130),
        {"tags": _names(2, "Level"), "settings": {"x_axis.title": "The last ten minutes"}},
    ),
    "numbers of the scale": (
        (300, 100),
        {"tags": _names(2, "Level"), "settings": {"y_axis.major": 10}},
    ),
    "high label": ((200, 20), {"label": "A\nB\nC", "tags": {"T1": "One"}}),
    "wide label": ((60, 150), {"label": "The level of the tank", "tags": {"T1": "One"}}),
}


@SIZES
@pytest.mark.parametrize("case", TOO_SMALL)
def test_the_advice_about_the_size_is_right(size: PanelSize, case: str) -> None:
    (width, height), values = TOO_SMALL[case]
    objects, warned = _placed(size, (8, 8, width, height), **values)
    # The message has the size of the call, and one advice for the graph and the names together.
    assert warned.count(f"is {width} x {height} pixels.") == warned.count(" pixels. ") == 1
    both = re.search(r"Make it (\d+) x (\d+) pixels", warned)
    one = re.search(r"Make it (\d+) pixels (wide|high)", warned)
    if both:
        width, height = int(both[1]), int(both[2])
    else:
        assert one is not None, warned
        width, height = (int(one[1]), height) if one[2] == "wide" else (width, int(one[1]))
    larger, left = _placed(size, (8, 8, width, height), **values)
    assert left == ""
    assert len(larger) == len(objects)


@SIZES
@pytest.mark.parametrize("case", TOO_SMALL)
def test_the_graph_and_the_names_stay_in_the_rectangle_of_the_call(
    size: PanelSize, case: str
) -> None:
    (width, height), values = TOO_SMALL[case]
    objects, _ = _placed(size, (8, 8, width, height), **values)
    for each in objects:
        assert each.rect.x >= 8 and each.rect.right <= 8 + width, each.name
        assert each.rect.y >= 8 and each.rect.bottom <= 8 + height, each.name
        assert each.rect.width >= 1 and each.rect.height >= 1
    graph, *names = objects
    assert graph.rect.height >= height // 2
    assert all(name.rect.y >= graph.rect.bottom for name in names)


def test_many_names_do_not_cover_the_object_below() -> None:
    def add() -> None:
        tags = _names(8, "Temperature number")
        trend(tags=tags, limits=(0, 100), at=(8, 8, 200, 100))
        numeric_display("Level", tag="Level", at=(8, 112, 200, 60))

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        (screen_,) = _screens(add)
    (display,) = (each for each in screen_.objects if each.name.startswith("ND"))
    others = [each for each in screen_.objects if each is not display]
    assert len(others) == 9
    assert all(each.rect.bottom <= display.rect.y for each in others)
    assert any("is 200 x 100 pixels." in text for text in whole_texts(caught))


def test_a_shorter_title_or_fewer_divisions_help_too() -> None:
    for case, advice, setting in (
        ("vertical title", "or use a shorter title", {"y_axis.title": "Liters"}),
        ("numbers of the scale", "or set y_axis.major to a smaller number", {"y_axis.major": 5}),
    ):
        (width, height), values = TOO_SMALL[case]
        at = (8, 8, width, height)
        assert advice in _placed(PANEL_EA3_4IN, at, **values)[1]
        assert _placed(PANEL_EA3_4IN, at, **{**values, "settings": setting})[1] == ""


def test_a_trend_near_the_edge_of_the_panel_needs_room_first() -> None:
    # The panel is 272 pixels high.
    _, fits = _placed(PANEL_EA3_4IN, (8, 200, 200, 40), tags={"T1": "One"})
    assert "Make it 64 pixels high." in fits
    _, warned = _placed(PANEL_EA3_4IN, (8, 220, 200, 40), tags={"T1": "One"})
    assert "Make it 64 pixels high, and make room for that on the screen." in warned


def test_a_long_title_in_another_language_is_a_warning() -> None:
    titles = ("Tank", "A title that is much too long", *["Tank"] * 7)
    _, warned = _placed(
        PANEL_EA3_4IN, (8, 8, 300, 150), tags={"T1": "One"}, settings={"y_axis.title": titles}
    )
    assert "In language 2, C-more cuts off the title 'A title that is much too long'" in warned


def test_the_preview_and_the_warning_have_the_same_advice() -> None:
    objects, warned = _placed(PANEL_EA3_4IN, (8, 8, 200, 100), tags=_names(8, "Temperature number"))
    (advice,) = re.findall(r"Make it \d+ pixels high\.", warned)
    graph = next(each for each in objects if isinstance(each, LineTrendGraph))
    assert all(flaw.endswith(advice) for _, flaw in graph.text_flaws(micro=True))


def test_if_no_size_shows_everything_the_advice_has_both_changes() -> None:
    values: dict[str, Any] = {"tags": _names(2, "Level")}
    _, warned = _placed(PANEL_EA3_6IN, (8, 8, 172, 55), label="W" * 40, **values)
    size = re.search(r"Make it (\d+) x (\d+) pixels, and use a shorter label", warned)
    assert size is not None, warned
    at = 8, 8, int(size[1]), int(size[2])
    assert _placed(PANEL_EA3_6IN, at, label="Tank", **values)[1] == ""


@windows
def test_a_trend_that_is_far_too_low_is_still_written(tmp_path: Path) -> None:
    objects, warned = _placed(PANEL_EA3_4IN, (8, 8, 100, 30), tags=_names(8, "Temperature number"))
    assert len(objects) == 9 and "is 100 x 30 pixels." in warned
    assert (
        len(
            _read(tmp_path, tags=_names(8, "Temperature number"), at=(8, 8, 100, 30), tag=None)
            .screens[0]
            .objects
        )
        == 9
    )


@pytest.mark.parametrize("tags", [{"T1": "One"}, {"T1": "One", "T2": "Two"}])
def test_a_font_for_the_numbers_is_an_error(tags: dict[str, str]) -> None:
    problem = _problem(tag=None, tags=tags, settings={"number_font": Font("Arial", 30)})
    assert "settings['number_font'] is " in problem
    assert "always have the font KOYO6x8LO there. Leave it out." in problem


# ---------------------------------------------------------------- the preview


def _preview(width: int, height: int, **settings: Any) -> tuple[str, str]:
    """Return the preview of a trend without a label, and the warnings of its call."""
    call = _call(label="", at=(8, 8, width, height), settings=settings)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        screens = _screens(call)
    return to_svg(screens[0], PANEL_EA3_4IN), "\n".join(whole_texts(caught))


def test_the_preview_has_the_chart_of_ea1_pgm() -> None:
    # EA1-PGM saved this place for a scale of three characters without titles.
    picture, _ = _preview(300, 150, **{"x_axis.tick_numbers": False})
    assert re.search(r'd="M37 13v136h267"', picture)


def test_the_preview_marks_only_what_it_does_not_draw() -> None:
    assert "Not shown" not in _preview(300, 150)[0]
    assert "Not shown: chart_effect" in _preview(300, 150, chart_effect="vertical_1")[0]


@pytest.mark.parametrize(("width", "height"), [(128, 64), (127, 64), (128, 63)])
def test_a_small_graph_has_no_scale(width: int, height: int) -> None:
    # EA1-PGM leaves out the scale and its marks below 128 x 64.
    picture, warned = _preview(width, height)
    with_scale = (width, height) == (128, 64)
    assert ("C-more has no room for its scale." in warned) == (not with_scale)
    assert (">100</text>" in picture) == with_scale


def test_a_title_with_a_character_that_the_panel_leaves_out_is_a_warning() -> None:
    assert "out of the title" in _preview(300, 150, **{"y_axis.title": "\u00b0C"})[1]
    assert "out of the title" not in _preview(300, 150, **{"y_axis.title": "Celsius"})[1]
