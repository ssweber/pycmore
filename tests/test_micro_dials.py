"""Test `bar` and `gauge` for a C-more Micro: what the call accepts, and what the project then has.

`tests/test_simulator_micro_dials_live.py` tests what the operator sees.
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
from pycmore.ea9._draw import Box, Canvas, hex_color
from pycmore.ea9._fonts import Font
from pycmore.ea9._records import ObjectRecord, Property, format_project, parse_project
from pycmore.ea9.kinds.meters import AnalogMeter, BandSource, BarMeter, TargetLine
from pycmore.ea9.micro import ScreenProject, read_micro, write_micro
from pycmore.ea9.move import MoveError, move_screens
from pycmore.ea9.objects import Screen
from pycmore.screens import (
    PANEL_4IN,
    PANEL_EA3_4IN,
    PANEL_EA3_6IN,
    PLANT_LIGHT,
    LayoutError,
    LayoutWarning,
    PanelSize,
    Style,
    bar,
    gauge,
    panel,
    screen,
    write_ea9,
)
from tests import micro_fields as fields

LEVEL = [Tag("Level", TagDataType.SIGNED_INT_16)]
FIXTURES = Path(__file__).parent / "fixtures/cmore-micro/v4.51"
T = TagDataType
windows = pytest.mark.skipif(
    sys.platform != "win32", reason="write_micro writes tags only on Windows"
)
BOTH: Any = pytest.mark.parametrize("add", [bar, gauge])
NUMBERS = [t for t in T if t not in (T.DISCRETE, T.ASCII_STRING)]


def _add(
    add: Callable[..., None],
    data_type: TagDataType = T.SIGNED_INT_16,
    size: PanelSize = PANEL_EA3_4IN,
    tags: list[Tag] | None = None,
    **options: Any,
) -> Any:
    tags = tags or [Tag("Level", data_type)]
    with panel(size, PLANT_LIGHT, tags=tags) as hmi, screen(1, "Main"):
        add("Level", tag="Level", **{"limits": (0, 100), **options})
    return hmi.screens[0].objects[-1]


def _problem(add: Callable[..., None], *args: Any, **options: Any) -> str:
    with pytest.raises(LayoutError) as caught:
        _add(add, *args, **options)
    (problem,) = caught.value.problems
    return problem


def _changed(folder: Path, obj: Any, *changes: tuple[int, object]) -> ScreenProject:
    """Return what `read_micro` reads of an old project with *obj*, whose settings have *changes*.

    A setting that is None is not in the file.
    """
    write_micro(folder / "new.mgp", [_page(obj)], LEVEL)
    project = parse_project((folder / "new.mgp").read_bytes(), MICRO)
    (page,) = project.screens
    (record,) = page.objects
    others = [item for item in record.properties if item.id not in dict(changes)]
    own = [Property(key, value) for key, value in changes if isinstance(value, bool | int | float)]
    objects = (replace(record, properties=(*others, *own)),)
    changed = replace(project, screens=(replace(page, objects=objects),))
    (folder / "old.mgp").write_bytes(format_project(changed, MICRO))
    return read_micro(folder / "old.mgp")


def _properties(path: Path) -> dict[int, Any]:
    """Return the settings of the only object of the project at *path*."""
    ((record,),) = (page.objects for page in parse_project(path.read_bytes(), MICRO).screens)
    return {item.id: item.value for item in record.properties}


def _filled(obj: Any, color: int, values: dict[str, float]) -> list[Box]:
    """Return the rectangles with *color* in the preview of *obj*, inside its frame."""
    canvas = Canvas(micro=True)
    obj = replace(obj, seen=values, micro=True)
    obj.draw_inside(canvas, obj._inside(canvas, obj.rect))
    pattern = rf'<rect x="(\d+)" y="(\d+)" width="(\d+)" height="(\d+)" fill="{hex_color(color)}"'
    return [Box(*map(int, found)) for found in re.findall(pattern, "".join(canvas.out))]


def _page(obj: Any) -> Screen:
    """Return a screen for an EA3-T4CL that has only *obj*."""
    with panel(PANEL_EA3_4IN) as hmi, screen(1, "Main", title_bar=False):
        pass
    return replace(hmi.screens[0], objects=(obj,))


@BOTH
@pytest.mark.parametrize("size", [PANEL_EA3_4IN, PANEL_EA3_6IN])
@pytest.mark.parametrize("data_type", NUMBERS)
def test_a_plain_call_works_for_each_number(
    add: Callable[..., None], size: PanelSize, data_type: TagDataType
) -> None:
    obj = _add(add, data_type, size)
    assert (obj.range.minimum, obj.range.maximum) == (0, 100)
    assert obj.display.shown is False
    assert [*_micro.refusals(obj)] == []


@BOTH
def test_digits_are_refused_with_the_object_that_can_show_them(add: Callable[..., None]) -> None:
    problem = _problem(add, digits=3)
    assert "digits is 3." in problem
    assert "Leave it out. A numeric_display can show the number." in problem
    _add(add)
    assert "A numeric_display can show the number." in _problem(
        add, settings={"display.shown": True}
    )


@BOTH
def test_decimals_of_a_whole_number_need_a_scale_without_numbers(add: Callable[..., None]) -> None:
    advice = "Set divisions.tick_numbers to False."
    assert advice in _problem(add, decimals=1)
    obj = _add(add, decimals=1, settings={"divisions.tick_numbers": False})
    # 100.0 is 1000 in the tag.
    found, problems = obj.in_tag(Tag("Level", T.SIGNED_INT_16))
    assert (found.range.maximum, problems) == (1000, [])


@BOTH
def test_the_scale_of_a_float_has_the_decimals(add: Callable[..., None]) -> None:
    obj = _add(add, T.FLOATING_PT_32, decimals=1)
    assert obj.completed(T.FLOATING_PT_32).divisions.decimals == 1


@BOTH
@pytest.mark.parametrize(
    ("settings", "reason"),
    [
        ({"divisions.font": Font("Arial", 12)}, "does not have this setting in C-more Micro."),
        ({"display.font": Font("Arial", 12)}, "does not have this setting in C-more Micro."),
        ({"display.fractional_digits": 1}, "does not have this setting in C-more Micro."),
        ({"back_color": 255}, "Pass a color."),
    ],
    ids=str,
)
def test_a_setting_that_c_more_micro_does_not_have_is_refused(
    add: Callable[..., None], settings: dict[str, Any], reason: str
) -> None:
    problem = _problem(add, settings=settings)
    assert reason in problem
    assert f"settings['{next(iter(settings))}'] is " in problem  # What the user wrote.


@BOTH
def test_the_font_of_a_style_that_fits_many_objects_is_no_error(add: Callable[..., None]) -> None:
    style = Style(font=Font("Arial", 14), label_font=Font("Arial", 11))
    obj, plain = _add(add, style=style), _add(add)
    assert obj.display == plain.display
    assert [*_micro.refusals(obj)] == []


def test_a_ring_is_refused() -> None:
    assert "Use up, down, right or left." in _problem(bar, look="circle_1")
    for look in ("up", "down", "right", "left"):
        _add(bar, look=look)


def test_a_bar_has_no_frame() -> None:
    assert _add(bar).frame is None
    assert "Leave it out." in _problem(bar, settings={"frame": "raised"})


def test_the_error_for_an_arc_lists_the_arcs() -> None:
    problem = _problem(gauge, settings={"start_angle": 225, "sweep": 270})
    assert "settings['sweep'] is 270. In C-more Micro, start_angle and sweep can be only" in problem
    assert "90 and 180" in _problem(gauge, look="style_3")
    for start, sweep in _micro._ARCS:
        assert f"{start} and {sweep}" in problem
        _add(gauge, settings={"start_angle": start, "sweep": sweep})


def test_the_error_for_a_reversed_arc_lists_the_reversed_arcs() -> None:
    back = {"movement": "counter_clockwise", "sweep": 90}
    problem = _problem(gauge, settings={**back, "start_angle": 0})
    # The arc from 315 to 45 starts at 45 then.
    _add(gauge, settings={**back, "start_angle": 45})
    assert "settings['start_angle'] is 0." in problem or "sweep" in problem


def test_the_band_of_a_gauge_from_a_tag_is_refused() -> None:
    settings = {"high.enabled": True, "high.source": "tag", "high.value": 80.0}
    assert "A band starts at a fixed number there." in _problem(gauge, settings=settings)
    obj = _add(gauge, zones={"warning": (50, 80), "danger": (80, 100)})
    assert [band.value for band in obj.bands().values()] == [50, 80]


@BOTH
def test_a_size_without_room_names_one_that_works(add: Callable[..., None]) -> None:
    problem = _problem(add, width=70, height=60)
    wide, high = problem.partition("at least ")[2].rpartition("ake it at least ")[2].split(" x ")
    _add(add, width=int(wide), height=int(high.partition(" ")[0]))


@pytest.mark.parametrize("cls", [BarMeter, AnalogMeter])
def test_a_cm5_keeps_its_digits(cls: type) -> None:
    obj = _add(bar if cls is BarMeter else gauge, size=PANEL_4IN)
    assert (type(obj), obj.display.shown, obj.micro) == (cls, True, False)


@pytest.mark.parametrize(
    ("limits", "end"),
    [((-10000, 10000), 15), ((-100, 300), 9), ((0, 100), 9)],
)
def test_the_ends_of_a_lying_bar_are_those_of_the_simulator(
    limits: tuple[int, int], end: int
) -> None:
    # The pictures of an EA3-T4CL show half of the longest number at each end, without its sign.
    obj = _add(bar, look="right", limits=limits).completed(T.SIGNED_INT_16)
    box = obj._inside(Canvas(micro=True), obj.rect)
    inside = obj.straight(box).bar
    assert (inside.x - box.x, box.right - inside.right) == (end, end)


def test_the_preview_draws_a_gauge_where_ea1_pgm_does() -> None:
    project = parse_project((FIXTURES / "dials.mgp").read_bytes(), MICRO)
    saved = {
        settings[0x61F6]: [settings[key] for key in (0x377B, 0x377C, 0x377D)]
        for screen in project.screens
        for record in screen.objects
        if 0x377B in (settings := {item.id: item.value for item in record.properties})
    }
    checked = 0
    for obj in fields._dials():
        # This one is too small for its numbers. The preview has the radius 14, and EA1-PGM saved 24.
        if not isinstance(obj, AnalogMeter) or obj.name == "AM Band 3":
            continue
        tag = next(tag for tag in fields.DIAL_TAGS if tag.tag_name == obj.tag)
        obj = replace(obj, micro=True).completed(tag.data_type)
        dial = obj._arc(obj._inside(Canvas(micro=True), obj.rect))
        assert [dial.x, dial.y, dial.radius] == pytest.approx(saved[obj.name], abs=3), obj.name
        checked += 1
    assert checked == 7


# The pixels between the center of a gauge and that of its number, in pictures of EA1-PGM. The fill of "AM Full"
# hides its other numbers. The first and the last number of "AM Band 2" are not where the preview has them.
NUMBER_PLACES = {
    "AM Full": {"5.000": 0, "7.250": 38, "9.500": 56},  # A quarter at the bottom.
    "AM Arc 45": {"5": 26, "35": 37, "65": 37, "95": 29},  # A quarter on the right.
    "AM Band 2": {"12.500": 32, "37.500": 36, "62.500": 32},  # A half on the right.
}


@pytest.mark.parametrize("name", NUMBER_PLACES)
def test_the_numbers_of_a_gauge_are_where_ea1_pgm_draws_them(name: str) -> None:
    (found,) = (obj for obj in fields._dials() if obj.name == name)
    (tag,) = (tag for tag in fields.DIAL_TAGS if tag.tag_name == found.tag)
    obj: Any = replace(found, micro=True)
    obj = obj.completed(tag.data_type)
    dial = obj._arc(obj._inside(Canvas(micro=True), obj.rect))
    seen = {number.text: number.x - dial.x for number in dial.numbers(dial.radius)}
    wanted = NUMBER_PLACES[name]
    assert {text: seen[text] for text in wanted} == pytest.approx(wanted, abs=3)
    # The numbers do not touch in the pictures. Only the radius of "AM Band 2" is too small.
    assert (obj.room_problem(obj.rect, tag.data_type) is None) == (name != "AM Band 2")


# The name of each setting of the target line, with its number in the file and a value.
TARGET: dict[str, tuple[int, Any]] = {
    "target.enabled": (0x1781, True),
    "target.value": (0x5782, 60.0),
    "target.color": (0x30D6, 24),
    "target.colors_above": (0x1783, True),
    "target.bar_color": (0x30EC, 20),
    "target.track_color": (0x30ED, 7),
}
SETTINGS: Any = {name: value for name, (_, value) in TARGET.items()}


@windows
def test_a_bar_with_a_target_line_has_the_settings_of_ea1_pgm(tmp_path: Path) -> None:
    write_micro(tmp_path / "new.mgp", [_page(_add(bar, settings=SETTINGS))], LEVEL)
    has = _properties(tmp_path / "new.mgp")
    assert {key: has.get(key) for key, _ in TARGET.values()} == dict(TARGET.values())
    found = read_micro(tmp_path / "new.mgp")
    obj: Any = found.screens[0].objects[0]
    wanted = TargetLine(True, BandSource.STATIC, 60.0, None, 24, True, 20, 7)
    assert (obj.target, obj.extra, found.losses) == (wanted, (), ())


@windows
def test_a_target_line_can_follow_a_tag(tmp_path: Path) -> None:
    tags = [*LEVEL, Tag("Goal", T.SIGNED_INT_16)]
    obj = _add(bar, tags=tags, settings={"target.tag": "Goal"})
    write_micro(tmp_path / "new.mgp", [_page(obj)], tags)
    has = _properties(tmp_path / "new.mgp")
    assert (has[0x1781], has[0x2791]) == (True, 1)
    assert has[0x309B] != has[0x3065]
    found = read_micro(tmp_path / "new.mgp")
    seen: Any = found.screens[0].objects[0]
    assert (seen.target.tag, seen.target.source, found.losses) == ("GOAL", BandSource.TAG, ())


def test_one_setting_turns_on_a_target_line_that_a_reader_can_see() -> None:
    target = _add(bar, settings={"target.value": 60}).target
    assert (target.enabled, target.value, target.color) == (True, 60, PLANT_LIGHT.danger.back)
    assert target.bar_color is None
    target = _add(bar, settings={"target.value": 60, "target.colors_above": True}).target
    assert (target.bar_color, target.track_color) == (
        PLANT_LIGHT.warning.back,
        PLANT_LIGHT.reading.back,
    )
    assert _add(bar).target == TargetLine()


def test_the_target_is_a_number_that_the_operator_sees() -> None:
    settings: Any = {"target.value": 50.5, "divisions.tick_numbers": False}
    obj = _add(bar, decimals=1, settings=settings).completed(T.SIGNED_INT_16)
    assert obj.target.value == 505


@pytest.mark.parametrize(
    ("settings", "words"),
    [
        ({"target.enabled": True}, "target.value is None. Pass the number of the target"),
        ({"target.value": 120}, "target.value is 120. It must be in the range, 0 to 100."),
        ({"target.value": 50.5}, "Pass a whole number."),
        ({"target.value": 50, "target.bar_color": 16}, "target.colors_above is not on."),
        ({"target.source": "tag"}, "target.tag"),
    ],
)
def test_a_wrong_target_line_is_an_error(settings: Any, words: str) -> None:
    assert words in _problem(bar, settings=settings)


@pytest.mark.parametrize(
    ("one", "other", "good"),
    [
        (T.SIGNED_INT_16, T.UNSIGNED_INT_32, True),
        (T.FLOATING_PT_32, T.FLOATING_PT_32, True),
        (T.SIGNED_INT_16, T.BCD_INT_16, False),
        (T.SIGNED_INT_16, T.FLOATING_PT_32, False),
        (T.FLOATING_PT_32, T.SIGNED_INT_16, False),
    ],
)
def test_the_tag_of_the_target_must_have_a_type_that_the_bar_compares_rightly(
    one: T, other: T, good: bool
) -> None:
    """The simulator of an EA3-T4CL showed which pairs work."""
    tags = [Tag("Level", one), Tag("Goal", other)]
    if good:
        assert _add(bar, tags=tags, settings={"target.tag": "Goal"}).target.tag == "Goal"
        return
    with pytest.raises(LayoutError, match="target.tag is 'Goal', a tag of the type"):
        _add(bar, tags=tags, settings={"target.tag": "Goal"})


def test_only_a_c_more_micro_has_a_target_line() -> None:
    with pytest.raises(LayoutError, match="Only a bar on a C-more Micro has a target line"):
        _add(bar, size=PANEL_4IN, settings={"target.value": 60})


@pytest.mark.parametrize(
    ("look", "place"), [("up", 0.4), ("down", 0.6), ("right", 0.6), ("left", 0.4)]
)
def test_the_preview_draws_the_target_line(look: str, place: float) -> None:
    settings: Any = SETTINGS | {"divisions.shown": False}
    obj = _add(bar, look=look, settings=settings)
    track = obj.straight(obj._inside(Canvas(micro=True), obj.rect))
    box, lying = track.bar, track.lying
    start, size = (box.x, box.width) if lying else (box.y, box.height)
    (line,) = _filled(obj, 24, {"Level": 20})
    assert min(line.width, line.height) == 1
    assert (line.x if lying else line.y) == pytest.approx(start + size * place, abs=1.5)


def test_the_preview_has_the_colors_above_the_target() -> None:
    obj = _add(bar, settings=SETTINGS)
    for number, above in ((60, False), (61, True)):
        colors = [len(_filled(obj, color, {"Level": number})) for color in (20, 7)]
        assert colors == [above, above], number


@windows
def test_the_target_line_is_a_loss_on_a_cm5(tmp_path: Path) -> None:
    write_micro(tmp_path / "old.mgp", [_page(_add(bar, settings=SETTINGS))], LEVEL)
    old = read_micro(tmp_path / "old.mgp")
    with pytest.raises(MoveError, match="It belongs to the target line of the bar"):
        move_screens(old, PANEL_4IN)
    moved = move_screens(old, PANEL_4IN, allow_loss=True)
    obj: Any = moved.screens[0].objects[-1]  # The page color comes first.
    assert (type(obj), obj.extra) == (BarMeter, ())
    reasons = [loss.reason for loss in moved.losses if not loss.note]
    assert reasons == [BarMeter.MICRO_ONLY[0x1781]] * len(TARGET)


@windows
def test_the_colors_of_a_target_line_that_is_off_are_a_note(tmp_path: Path) -> None:
    old = _changed(tmp_path, _add(bar), (0x30EC, 20), (0x30ED, 7))
    assert [(loss.setting, loss.value, loss.note) for loss in old.losses] == [
        ("target.bar_color", 20, True),
        ("target.track_color", 7, True),
    ]
    obj: Any = move_screens(old, PANEL_4IN).screens[0].objects[-1]
    assert type(obj) is BarMeter


def test_a_setting_that_a_bar_does_not_use_is_a_note() -> None:
    # An old project has the color of the track under the ID of EA9 too.
    properties = (Property(0x61F6, "Old"), Property(0x30EA, 40), Property(0x30D0, 1))
    record, lost = _micro.ea9_record(ObjectRecord("BarGraph", (0, 0, 90, 60), properties), BarMeter)
    assert Property(0x30D0, 40) in record.properties
    assert lost == ((Property(0x30D0, 1), _micro.NOT_USED),)


@windows
def test_a_track_color_that_is_not_used_does_not_stop_a_move(tmp_path: Path) -> None:
    found = _changed(tmp_path, _add(bar), (0x30D0, 1))
    assert [(loss.setting, loss.value, loss.note) for loss in found.losses] == [
        ("track_color", 1, True)
    ]
    assert all(loss.note for loss in move_screens(found, PANEL_4IN).losses)


# These are on in an old project, and changed nothing in the simulator.
UNUSED = {
    "scaling.enabled": (0x1385, True),
    "scaling.plc1": (0x5386, 1.0),
    "scaling.plc2": (0x5387, 2.0),
    "scaling.display1": (0x5388, 3.0),
    "scaling.display2": (0x5389, 4.0),
    "bipolar.enabled": (0x1359, True),
    "bipolar.value": (0x535A, 5.0),
    "track_blink": (0x16AD, True),
    "bar_blink": (0x16AF, True),
}


@windows
def test_each_setting_that_a_bar_does_not_use_is_a_note(tmp_path: Path) -> None:
    found = _changed(tmp_path, _add(bar), *UNUSED.values())
    wanted = {path: (value, _micro.NOT_USED, True) for path, (_, value) in UNUSED.items()}
    assert {loss.setting: (loss.value, loss.reason, loss.note) for loss in found.losses} == wanted
    moved = move_screens(found, PANEL_4IN)
    assert type(moved.screens[0].objects[-1]) is BarMeter
    # Without the switches, nobody set the numbers.
    off = [(key, False if value is True else value) for key, value in UNUSED.values()]
    assert _changed(tmp_path, _add(bar), *off).losses == ()


@windows
def test_the_tag_of_a_band_is_a_note(tmp_path: Path) -> None:
    obj = _add(gauge, zones={"danger": (80, 100)})
    tag, source = (0x3079, 1), (0x2328, 1)
    found = _changed(tmp_path, obj, tag, source)
    notes = [(loss.setting, loss.value) for loss in found.losses if loss.note]
    assert notes == [("high.tag", "LEVEL")]
    # The band starts at its number, so nobody set the tag.
    assert _changed(tmp_path, obj, tag).losses == ()


# EA1-PGM leaves out the 2 large divisions of a bar, and its range from 0 to 9999.
ROUNDED = [
    (bar, T.SIGNED_INT_16, ((0x26F7, None), (0x5354, None), (0x5355, None)), 2),
    (bar, T.SIGNED_INT_16, ((0x26F7, 3),), 3),
    (gauge, T.SIGNED_INT_16, ((0x3691, 3),), 3),
    (gauge, T.FLOATING_PT_32, ((0x3691, 3),), 3),
]


@windows
@pytest.mark.parametrize(("add", "data_type", "changes", "major"), ROUNDED)
def test_an_old_scale_with_rounded_numbers_stays(
    tmp_path: Path, add: Callable[..., None], data_type: TagDataType, changes: Any, major: int
) -> None:
    old = _changed(tmp_path, _add(add), *changes)
    tags = {name: replace(tag, data_type=data_type) for name, tag in old.tags.items()}
    old = replace(old, tags=tags)
    assert old.losses == ()
    with pytest.warns(LayoutWarning, match="shows rounded numbers next to its divisions") as found:
        write_micro(tmp_path / "again.mgp", old.screens, old.tags)
    assert len(found) == 1
    again: Any = read_micro(tmp_path / "again.mgp").screens[0].objects[0]
    assert again.divisions.major == major

    moved = move_screens(old, PANEL_4IN)
    notes = [(loss.setting, loss.value) for loss in moved.losses if loss.note]
    assert ("divisions.major", major) in notes
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        write_ea9(tmp_path / "new.eap9", moved.screens, moved.tags)


@BOTH
def test_a_call_with_rounded_numbers_warns_once_and_its_advice_works(
    tmp_path: Path, add: Callable[..., None]
) -> None:
    def fill(**settings: Any) -> Any:
        with panel(PANEL_EA3_4IN, tags=LEVEL) as hmi, screen(1, "Main"):
            add("Level", tag="Level", limits=(0, 100), settings=settings)
        return hmi

    with pytest.warns(LayoutWarning, match="With 3 large divisions from 0 to 100") as found:
        hmi = fill(**{"divisions.major": 3})
        if sys.platform == "win32":
            write_micro(tmp_path / "new.mgp", hmi)
    (warning,) = found
    advice = "Leave out divisions.major, or set divisions.tick_numbers to False."
    assert str(warning.message).endswith(advice)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        fill()
        fill(**{"divisions.major": 3, "divisions.tick_numbers": False})
