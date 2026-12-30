"""Test the boxes, lines and circles, and the `group` that uses a box as its panel."""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import objects as ea9_objects
from pycmore.ea9._fonts import Font
from pycmore.ea9._object import ProjectContents
from pycmore.ea9._palette import contrast
from pycmore.ea9._records import ObjectRecord, Property
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import Alignment, Condition
from pycmore.ea9.build import (
    PANEL_4IN,
    PANEL_7IN,
    PANEL_EA3_4IN,
    PLANT_LIGHT,
    LayoutError,
    Panel,
    PanelSize,
    Screen,
    box,
    button,
    circle,
    column,
    grid,
    group,
    lamp,
    line,
    numeric_display,
    row,
    stack,
    text,
    when,
)
from pycmore.ea9.kinds.shapes import (
    Circle,
    Line,
    LineEnds,
    LineStart,
    LineStyle,
    Rectangle,
    RectangleStyle,
)
from pycmore.ea9.objects import Caption, PushButton, StaticText, Visibility
from pycmore.ea9.project import write_ea9
from pycmore.ea9.svg import to_svg
from pycmore.ea9.themes import Colors
from pycmore.tags import Tag, TagDataType
from tests.ea9_types import (
    COMMON,
    MATERIAL,
    RECT,
    THEMES,
    Row,
    check_field,
    check_fields_are_complete,
    check_round_trip,
    check_settings,
    properties,
    read,
    screen_of,
    write,
)

from .ea9_reports import cut_texts, report

LIGHT = PLANT_LIGHT.with_fonts()
SUCCESS, IDLE, DANGER = LIGHT.success.back, LIGHT.idle.back, LIGHT.danger.back
FILL, ADVANCED = 0x36BA, 0x11FA

SHAPE: list[Row] = [row for row in COMMON if row[0] != "frame"] + [
    ("advanced", True, "Misc/Advanced"),
    ("line_width", 3, "General/Line Width"),
    ("line_color", 105, "General/Line Color"),
    ("angle", 45, "General/Angle"),
]
AREA: list[Row] = [
    *SHAPE,
    ("line_style", LineStyle.DOT, "General/Outline Style"),
    ("fill", False, "General/Fill"),
    ("tag", "tag2", "General/Fill/Tag Name"),
    ("on_color", 106, "General/Fill/Fill Color when ON"),
    ("off_color", 107, "General/Fill/Fill Color when OFF"),
]
FIELDS: dict[type, list[Row]] = {
    Rectangle: [
        *AREA,
        ("object_style", RectangleStyle.POLYGON, "General/Object Style"),
        ("sides", 5, "General/No. of Sides"),
        ("corner", 12.5, "RATIOOFFSET"),
    ],
    Circle: [*AREA, ("ellipse", True, "General/Ellipse")],
    Line: [
        *SHAPE,
        ("line_style", LineStyle.DASH, "General/Line Style"),
        ("fill", True, "General/Line Color"),
        ("tag", "tag2", "General/Line Color/Tag Name"),
        ("on_color", 106, "General/Line Color/Line Color when ON"),
        ("off_color", 107, "General/Line Color/Line Color when OFF"),
        ("ends", LineEnds.BOTH, "General/Object Style"),
        ("fixed", True, "General/Fix Horizontal or Vertical"),
        ("turn", 2, "TURN"),
    ],
}
ANIMATION = {"MOVE", "DIRECTIONTYPE", "MOVETYPE", "SIZE", "SIZEXTAG", "SIZEYTAG", "ROTATION"}
ANIMATION |= {"ROTATIONTYPE", "ANIMESTYLE", "SIZEBASEPOINT", "ROTATIONBASEPOINT", "MOVEXTAGID"}
ANIMATION |= {"MOVEYTAGID", "POINTTAGID", "SIZEXTAGID", "SIZEYTAGID", "ROTATIONTAGID"}
ANIMATION |= {"MOVESCALEPLC1", "MOVESCALEPLC2", "MOVEPOINT"}
ANIMATION |= {f"SCALE{a}SIZE{b}{n}" for a in "XY" for b in ("PLC", "DISPLAY") for n in (1, 2)}
ANIMATION |= {f"SCALEROTATION{b}{n}" for b in ("PLC", "DISPLAY") for n in (1, 2)}
# C-more ignores the fill effects, and the turn of a shape that is not a line.
WITHOUT_A_FIELD: dict[type, set[str]] = {
    Rectangle: ANIMATION | {"ANTIALIASING", "HIDE", "TURN", "ONFILLEFFECT", "OFFFILLEFFECT"},
    Circle: ANIMATION | {"ANTIALIASING", "HIDE", "TURN", "ONFILLEFFECT", "OFFFILLEFFECT"},
    Line: ANIMATION | {"ANTIALIASING", "HIDE"},
}


@pytest.mark.parametrize("cls", FIELDS)
def test_every_field_has_a_row(cls: type) -> None:
    check_fields_are_complete(cls, FIELDS[cls])


@pytest.mark.parametrize(
    ("cls", "path", "value", "label"),
    [
        pytest.param(cls, *row, id=f"{cls.__name__}-{row[0]}")
        for cls, rows in FIELDS.items()
        for row in rows
    ],
)
def test_a_field_writes_the_property_of_its_label(
    cls: type, path: str, value: Any, label: str
) -> None:
    check_field(cls, path, value, label)


@pytest.mark.parametrize("cls", FIELDS)
def test_the_settings_agree_with_the_table(cls: type) -> None:
    check_settings(cls, WITHOUT_A_FIELD[cls])


@pytest.mark.parametrize("cls", FIELDS)
def test_an_object_reads_back_as_it_was_written(cls: type) -> None:
    check_round_trip(cls, FIELDS[cls])


@pytest.mark.parametrize("cls", FIELDS)
def test_fill_is_a_number_in_the_file(cls: Any) -> None:
    for value in (True, False):
        written = properties(cls("X", Rect(0, 0, 9, 9), fill=value))[FILL]
        assert (type(written), written) == (int, int(value))


@pytest.mark.parametrize("cls", FIELDS)
@pytest.mark.parametrize("angle", [-360, -1, 0, 360])
def test_an_angle_can_be_negative(cls: Any, angle: int) -> None:
    obj = cls("X", Rect(0, 0, 9, 9), angle=angle)

    assert properties(obj)[0x36B9] == angle % 0x10000
    assert read(write(screen_of(obj))).objects == (obj,)


@pytest.mark.parametrize("stored", [361, 0x10000 - 361])
def test_an_angle_that_the_editor_does_not_offer_stays_in_extra(stored: int) -> None:
    record = ObjectRecord("Line", (0, 0, 9, 9), (Property(0x61F6, "X"), Property(0x36B9, stored)))
    template = write(screen_of())
    (obj,) = read(replace(template, objects=(record,))).objects

    assert isinstance(obj, Line)
    assert (obj.angle, obj.extra) == (None, (Property(0x36B9, stored),))


def shapes(fill: Any, theme: Any = LIGHT, **options: Any) -> list[Any]:
    """Return the objects of a screen that *fill* fills, without the page."""
    with Panel(PANEL_7IN, theme) as hmi:
        with Screen(1, "Test", title_bar=False, **options):
            fill()
    return list(hmi.screens[0].objects[1:])


def problems_of(fill: Any) -> tuple[str, ...]:
    with pytest.raises(LayoutError) as caught:
        shapes(fill)
    return caught.value.problems


def warnings_of(fill: Any) -> tuple[str, ...]:
    errors, found = report(lambda: shapes(fill))
    assert errors == ()
    return found


def rects(objects: list[Any]) -> list[tuple[int, int, int, int]]:
    return [(o.rect.x, o.rect.y, o.rect.width, o.rect.height) for o in objects]


COMMON_OPTIONS: Any = {
    "at": (10, 20, 300, 40),
    "name": "Mine",
    "visible": when("Step", ">=", 3),
    "settings": {"line_width": 4, "description": "About"},
}
MINE: Any = {
    "name": "Mine",
    "rect": Rect(10, 20, 300, 40),
    "visibility": Visibility(True, "Step", Condition.GREATER_OR_EQUAL, 3),
    "description": "About",
    "line_width": 4,
    "line_color": LIGHT.border,
    "tag": "Bit",
}


def test_box_puts_each_argument_in_its_field() -> None:
    (found,) = shapes(lambda: box(tag="Bit", role="warning", **COMMON_OPTIONS))

    back = LIGHT.warning.back
    assert found == Rectangle(**MINE, fill=True, on_color=back, off_color=IDLE)


def test_circle_puts_each_argument_in_its_field() -> None:
    (found,) = shapes(lambda: circle(tag="Bit", role="danger", **COMMON_OPTIONS))

    assert found == Circle(**MINE, ellipse=True, fill=True, on_color=DANGER, off_color=IDLE)


def test_line_puts_each_argument_in_its_field() -> None:
    (found,) = shapes(lambda: line(tag="Bit", role="danger", **COMMON_OPTIONS))

    mine = MINE | {"line_color": DANGER}
    assert found == Line(**mine, fill=True, on_color=DANGER, off_color=LIGHT.border)


@pytest.mark.parametrize("theme", THEMES)
def test_a_shape_without_arguments_is_a_part_of_the_page(theme: Any) -> None:
    def fill() -> None:
        box()
        circle()
        line()

    area, disc, divider = shapes(fill, theme)

    for obj in (area, disc):
        assert (obj.fill, obj.on_color, obj.off_color) == (True, theme.panel.back, None)
        assert obj.line_color == theme.border
    assert (divider.line_color, divider.line_width) == (theme.border, 2)
    # Only the line shows an area of the Material themes.
    assert theme.panel.back != theme.page.back or theme in MATERIAL
    assert min(contrast(theme.border, each.back) for each in (theme.panel, theme.page)) >= 2.5


def test_a_shape_with_a_tag_runs() -> None:
    (obj,) = shapes(lambda: box(tag="Bit"))

    assert (obj.on_color, obj.off_color) == (SUCCESS, IDLE)


@pytest.mark.parametrize("function", [box, circle, line])
def test_a_panel_has_no_color_for_a_bit(function: Any) -> None:
    (problem,) = problems_of(lambda: function(tag="Bit", role="panel"))

    assert (
        "role is 'panel'. It is for a shape without tag=. Pass one of success (running" in problem
    )


@pytest.mark.parametrize("function", [box, circle, line])
def test_an_error_about_the_role_offers_a_panel_only_to_a_shape_without_a_tag(
    function: Any,
) -> None:
    (with_tag,) = problems_of(lambda: function(tag="Bit", role="stopped"))
    (without,) = problems_of(lambda: function(role="stopped", at=(0, 0, 100, 100)))

    assert "role is 'stopped'. Pass one of success (running" in with_tag
    assert "panel" not in with_tag
    assert "Pass one of panel, success (running" in without


# The settings that C-more needs for a tag.

CONTENTS = ProjectContents({"Bit": Tag("Bit", TagDataType.DISCRETE)}, {1})
SHOWN = Visibility(enabled=True, tag="Bit")


@pytest.mark.parametrize("cls", FIELDS)
def test_a_shape_with_a_tag_or_a_condition_is_advanced(cls: Any) -> None:
    plain = cls("X", Rect(0, 0, 9, 9))

    assert not plain.fitted(CONTENTS).advanced
    assert replace(plain, tag="Bit").fitted(CONTENTS).advanced
    assert replace(plain, visibility=SHOWN).fitted(CONTENTS).advanced
    assert ADVANCED in properties(replace(plain, tag="tag1").fitted(CONTENTS))


def test_a_text_with_a_condition_is_advanced() -> None:
    plain = StaticText("X", Rect(0, 0, 9, 9))

    assert not plain.fitted(CONTENTS).advanced
    assert replace(plain, visibility=SHOWN).fitted(CONTENTS).advanced


def test_a_text_can_be_transparent() -> None:
    with Panel(PANEL_7IN) as hmi, Screen(1, "Test", title_bar=False):
        text("Tank 1", settings={"transparent": True})
    obj = hmi.screens[0].objects[-1]
    assert isinstance(obj, StaticText) and obj.transparent
    with pytest.raises(LayoutError, match="No test has shown what a C-more Micro does with it."):
        with Panel(PANEL_EA3_4IN), Screen(1, "Test"):
            text("Tank 1", settings={"transparent": True})


def test_a_line_without_a_tag_does_not_take_its_color_from_a_bit() -> None:
    plain = Line("X", Rect(0, 0, 9, 1), visibility=SHOWN)

    assert plain.fitted(CONTENTS).fill is False
    assert replace(plain, fill=True).fitted(CONTENTS).fill is False
    assert replace(plain, tag="Bit").fitted(CONTENTS).fill is None


def test_a_tag_that_is_not_a_bit_is_refused(tmp_path: Any) -> None:
    objects = tuple(shapes(lambda: box(tag="Bit")))

    with pytest.raises(ValueError, match="tag is 'Bit', a tag of the type.*Pass a Discrete tag"):
        write_ea9(
            tmp_path / "a.eap9",
            [ea9_objects.Screen(1, "Test", objects)],
            [Tag("Bit", TagDataType.SIGNED_INT_16)],
        )


def test_a_tag_without_fill_is_refused() -> None:
    obj = Rectangle("X", Rect(0, 0, 9, 9), tag="Bit", fill=False)

    assert list(obj.problems(CONTENTS)) == [
        "tag is 'Bit' and fill is False. Set fill to True, or remove the tag."
    ]


@pytest.mark.parametrize("cls", [Rectangle, Circle])
@pytest.mark.parametrize("style", [LineStyle.DASH, LineStyle.DOT])
def test_a_wide_dashed_edge_of_an_advanced_shape_is_refused(cls: Any, style: LineStyle) -> None:
    plain = cls("X", Rect(0, 0, 9, 9), line_width=3, line_style=style)

    assert list(plain.problems(CONTENTS)) == []
    for change in ({"tag": "Bit"}, {"visibility": SHOWN}, {"advanced": True}):
        (problem,) = replace(plain, **change).problems(CONTENTS)
        assert problem.startswith(f"line_width is 3 and line_style is {style.name.lower()!r}. ")
        assert list(replace(plain, line_width=1, **change).problems(CONTENTS)) == []
        solid = replace(plain, line_style=LineStyle.SOLID, **change)
        assert list(solid.problems(CONTENTS)) == []


def test_a_line_style_can_be_a_plain_number() -> None:
    plain: Any = 1
    shape = Rectangle("X", Rect(0, 0, 9, 9), line_width=3, line_style=plain, advanced=True)

    (problem,) = shape.problems(CONTENTS)
    assert problem.startswith("line_width is 3 and line_style is 'dash'. ")


@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_EA3_4IN], ids=["cm5", "micro"])
def test_a_line_with_a_setting_that_the_preview_cannot_draw_has_a_mark(size: PanelSize) -> None:
    def said(**settings: Any) -> bool:
        with Panel(size) as hmi, Screen(1, "Main"):
            line(settings=settings)
        return "Not shown" in to_svg(hmi.screens[0], size)

    assert not said()
    assert not said(ends="none")
    # Only the simulator of C-more Micro has shown that this setting changes nothing.
    assert said(fixed=True) != size.micro
    assert said(ends="both")


def test_a_fixed_line_with_an_angle_is_refused() -> None:
    obj = Line("X", Rect(0, 0, 9, 9), fixed=True, angle=30)

    assert list(obj.problems(CONTENTS)) == [
        "fixed is True and angle is 30. C-more removes the angle of a fixed line. "
        "Set fixed to False, or remove the angle."
    ]
    assert list(replace(obj, fixed=False).problems(CONTENTS)) == []
    assert list(replace(obj, angle=0).problems(CONTENTS)) == []


# The direction and the size of a line.


def test_a_line_crosses_its_container() -> None:
    def fill() -> None:
        line()
        with row(height=100):
            line()
            with column(width=200):
                line()
                line(width=50, horizontal="right")
            line(height=40)
        with grid(2, height=60):
            line()

    assert rects(shapes(fill)) == [
        (16, 16, 768, 1),
        (16, 33, 1, 100),
        (33, 33, 200, 1),
        (183, 50, 50, 1),
        (249, 63, 1, 40),
        (16, 178, 376, 1),
    ]


def test_a_line_does_not_make_its_container_grow() -> None:
    def fill() -> None:
        with row():
            lamp("A", tag="Bit")
            line()
            with column():
                lamp("B", tag="Bit")
                line()

    first, vertical, second, horizontal = shapes(fill)
    assert (first.rect.height, vertical.rect.height) == (80, 97)
    assert (second.rect.width, horizontal.rect.width) == (160, 160)


def test_a_container_that_has_only_a_line_has_a_place() -> None:
    def fill() -> None:
        with row():
            line()

    assert rects(shapes(fill)) == [(16, 16, 1, 448)]


@pytest.mark.parametrize(
    ("container", "option", "message"),
    [
        (column, "height", "height is 9. In a column, a line is horizontal. Remove height=, or"),
        (column, "grow", "grow is 9. In a column, a line is horizontal. Remove grow=, or"),
        (row, "width", "width is 9. In a row, a line is vertical. Remove width=, or"),
        (row, "grow", "grow is 9. In a row, a line is vertical. Remove grow=, or"),
    ],
)
def test_a_line_that_would_be_tilted_is_refused(container: Any, option: str, message: str) -> None:
    options: Any = {option: 9}

    def fill() -> None:
        with container():
            line(**options)

    assert any(message in problem for problem in problems_of(fill))


@pytest.mark.parametrize(
    ("at", "thick", "side"),
    [
        ((9, 9, 300, 2), None, "height"),
        ((9, 9, 2, 300), None, "width"),
        ((9, 9, 90, 4), 4, "height"),
    ],
)
def test_a_thickness_in_at_is_refused(at: Any, thick: int | None, side: str) -> None:
    settings: Any = {"line_width": thick} if thick else {}
    (problem,) = problems_of(lambda: line(at=at, settings=settings))

    assert "The line would be tilted" in problem and f"Pass a {side} of 1." in problem
    assert len(shapes(lambda: line(at=(9, 9, 90, 40), settings=settings))) == 1


# Shapes behind other objects.


def test_a_shape_with_at_lies_behind_what_follows_it() -> None:
    def fill() -> None:
        box(at=(0, 0, 400, 300))
        circle(at=(10, 10, 200, 200))
        button("Go", tag="Bit", at=(20, 20, 160, 80))

    assert [type(o).__name__ for o in shapes(fill)] == ["Rectangle", "Circle", "PushButton"]


def test_a_shape_that_covers_an_earlier_object_is_an_overlap() -> None:
    def fill() -> None:
        button("Go", tag="Bit", at=(20, 20, 160, 80))
        box(at=(0, 0, 400, 300))

    (problem,) = warnings_of(fill)
    assert re.search(r"box .* overlaps button .*Or call box\(\) first, so that the box", problem)


def test_a_shape_without_at_is_not_behind() -> None:
    def fill() -> None:
        box()
        button("Go", tag="Bit", at=(20, 20, 160, 80))

    (problem,) = warnings_of(fill)
    assert "overlaps box" in problem and "on_top" not in problem
    assert problem.endswith("Or place the box itself with at=, so that the box lies behind.")


def _control() -> None:
    button("STOP", tag="Bit", at=(20, 20, 160, 80), role="stop")


def _group() -> None:
    with group("Pump", at=(0, 0, 300, 200)):
        pass


def _group_on_top() -> None:
    with group("Pump", at=(0, 0, 300, 200), on_top=True):
        pass


def _group_in_a_container_on_top() -> None:
    with column(at=(0, 0, 300, 200), on_top=True):
        with group("Pump", grow=1):
            pass


def _growing_box() -> None:
    with column(at=(0, 0, 300, 200)):
        box(grow=1)


def _group_with_a_button() -> None:
    with group("Tank", at=(0, 0, 300, 200)):
        button("Go", tag="Bit")


FIRST = "Move one of them. Or call box() first, so that the box lies behind."
ALONE = "Move one of them."


@pytest.mark.parametrize(
    ("first", "second", "advice"),
    [
        (_control, _group, ALONE),
        (_control, _group_on_top, ALONE),
        (_group_on_top, _control, ALONE),
        (_control, _group_in_a_container_on_top, ALONE),
        (_group, _control, ALONE),
        (_group_with_a_button, _group_on_top, ALONE),
        (
            _control,
            _growing_box,
            "Move one of them. Or place the box itself with at= and call box() first, so that the "
            "box lies behind.",
        ),
        (_control, lambda: box(at=(0, 0, 300, 200)), FIRST),
        (_group_with_a_button, lambda: box(at=(0, 0, 300, 200)), FIRST),
        (
            _control,
            lambda: box(at=(0, 0, 300, 200), on_top=True),
            "Move one of them. Or call box() first and remove on_top=True, so that the box lies "
            "behind.",
        ),
        (
            lambda: line(at=(0, 50, 300, 1), on_top=True),
            _control,
            "Move one of them. Or call line() first and remove on_top=True, so that the line lies "
            "behind.",
        ),
    ],
)
def test_no_shape_covers_a_control(first: Any, second: Any, advice: str) -> None:
    def fill() -> None:
        first()
        second()

    # `tests/test_ea9_presses.py` tests the second warning about a Stop.
    (problem,) = [each for each in warnings_of(fill) if " overlaps " in each]
    assert problem.endswith(f" pixels. {advice}")


def _go() -> None:
    button("Go", tag="Go", at=(20, 20, 100, 80))


def _stacked_box(**options: Any) -> None:
    with stack(at=(0, 0, 200, 200), **options):
        box()


def _stacked_box_in_a_column_on_top() -> None:
    with column(at=(0, 0, 200, 200), on_top=True), stack(grow=1):
        box()


OUT = "take the box out of its stack, place it with at="


@pytest.mark.parametrize(
    ("first", "second", "advice"),
    [
        (_stacked_box, _go, f"{OUT} and call box() first"),
        (_go, _stacked_box, f"{OUT} and call box() first"),
        (_go, lambda: _stacked_box(on_top=True), f"{OUT} and call box() first"),
        (
            _go,
            _stacked_box_in_a_column_on_top,
            f"{OUT}, call box() first and remove on_top=True",
        ),
    ],
)
def test_the_advice_for_a_shape_in_a_stack_works(first: Any, second: Any, advice: str) -> None:
    """A stack refuses ``at=`` for its objects, so the shape must leave it."""

    def fill() -> None:
        first()
        second()

    def followed() -> None:
        box(at=(0, 0, 200, 200))
        _go()

    (problem,) = warnings_of(fill)
    assert problem.endswith(f"Move one of them. Or {advice}, so that the box lies behind.")
    assert warnings_of(followed) == ()
    assert [type(obj) for obj in shapes(followed)] == [Rectangle, PushButton]


def test_a_shape_above_another_object_of_its_stack_stays_there() -> None:
    """Outside the stack, the circle would lie behind the lamp that it covers."""

    def fill() -> None:
        with stack(at=(0, 0, 200, 200)):
            circle(visible="Fault")
            lamp("Run", tag="Run")
        button("Go", tag="Go", at=(20, 20, 100, 80))

    (problem,) = (found for found in warnings_of(fill) if "overlaps circle" in found)
    assert problem.endswith(" pixels. Move one of them.")


def test_a_shape_that_leaves_its_group_with_on_top_covers_nothing() -> None:
    def fill() -> None:
        button("STOP", tag="Bit", at=(20, 60, 160, 80), on_top=True)
        with group("Pump", at=(0, 0, 300, 200)):
            box(on_top=True)

    (problem,) = warnings_of(fill)
    assert 'button "STOP"' in problem and "overlaps box at" in problem
    assert problem.endswith("remove on_top=True, so that the box lies behind.")


def test_a_control_on_top_can_lie_over_a_shape_and_a_group() -> None:
    def fill() -> None:
        with group("Pump", at=(0, 0, 300, 200)):
            pass
        box(at=(400, 0, 300, 200))
        button("One", tag="Bit", at=(20, 60, 160, 80), on_top=True)
        button("Two", tag="Bit", at=(420, 60, 160, 80), on_top=True)

    assert [o.name for o in shapes(fill)][-2:] == ["PB_Bit", "PB_Bit_2"]


@pytest.mark.parametrize(
    ("function", "angle", "reason"),
    [
        (box, 45, "The turned shape could leave its rectangle and cover other objects. Pass 180"),
        (box, -90, "The turned shape could leave its rectangle and cover other objects. Pass 180"),
        (circle, 45, "The angle of a circle must be 0."),
        (circle, 180, "The angle of a circle must be 0."),
        (line, 45, "The angle of a line must be 0. For a slanted line, pass at="),
        (line, 180, "The angle of a line must be 0. For a slanted line, pass at="),
    ],
)
def test_a_turned_shape_is_refused(function: Any, angle: int, reason: str) -> None:
    (problem,) = problems_of(lambda: function(settings={"angle": angle}))

    assert f"settings['angle'] is {angle}. {reason}" in problem
    assert len(shapes(lambda: function(settings={"angle": 0}))) == 1


@pytest.mark.parametrize("angle", [180, -180])
def test_a_box_can_be_upside_down(angle: int) -> None:
    def fill() -> None:
        box(at=(0, 0, 300, 100), settings={"angle": angle})
        text("T", at=(10, 10, 60, 32))

    area, label = shapes(fill)
    assert (area.angle, label.content.back_color) == (angle, LIGHT.panel.back)


# One color or two.


@pytest.mark.parametrize("function", [box, circle, line])
def test_only_the_argument_tag_sets_the_tag(function: Any) -> None:
    (problem,) = problems_of(lambda: function(settings={"tag": "Bit"}))
    assert "settings['tag'] sets a field that tag= decides." in problem

    (problem,) = problems_of(lambda: function(settings={"off_color": 5}))
    assert "settings['off_color'] sets a field that tag= decides." in problem

    (problem,) = problems_of(lambda: function(tag="Bit", settings={"fill": False}))
    assert "settings['fill'] sets a field that tag= decides." in problem


@pytest.mark.parametrize("path", ["fill", "on_color"])
def test_a_line_without_a_tag_has_only_the_line_color(path: str) -> None:
    (problem,) = problems_of(lambda: line(settings={path: 1}))

    assert f"settings['{path}'] sets a field that tag= decides." in problem


def test_a_shape_without_a_tag_has_one_color_in_the_file() -> None:
    (found,) = shapes(lambda: box(visible="Bit", settings={"on_color": 17}))
    by_hand = Rectangle("X", Rect(0, 0, 9, 9), on_color=5, off_color=6, visibility=SHOWN)
    advanced = Circle("X", Rect(0, 0, 9, 9), on_color=5, advanced=True)

    for obj, color in ((found, 17), (by_hand, 5), (advanced, 5)):
        fitted = obj.fitted(CONTENTS)
        assert (fitted.on_color, fitted.off_color) == (color, color)


# Texts and labels on an area.


def _backs(objects: list[Any]) -> list[tuple[int, int]]:
    found = [getattr(obj, "label", None) or obj.content for obj in objects]
    return [(each.text_color, each.back_color) for each in found]


@pytest.mark.parametrize("theme", THEMES)
def test_a_label_has_the_color_of_the_area_below_it(theme: Any) -> None:
    def controls() -> None:
        with row():
            lamp("L", tag="Bit")
            numeric_display("N", tag="Number")
            text("T", width=50)

    def fill() -> None:
        with row():
            controls()
        with group("Pump"):
            controls()
        box(at=(0, 300, 700, 170))
        with column(at=(10, 310, 600, 150)):
            controls()

    objects = [obj for obj in shapes(fill, theme) if not isinstance(obj, Rectangle)]
    page, area = theme.label, theme.panel
    # The fourth is the label of the group.
    assert _backs(objects) == [(page.text, page.back)] * 3 + [(area.text, area.back)] * 7


def test_an_object_that_is_partly_on_an_area_has_the_color_of_the_page() -> None:
    def fill() -> None:
        box(at=(0, 0, 100, 100))
        text("T", at=(50, 10, 60, 32))
        circle(at=(200, 0, 100, 100))
        text("T", at=(201, 1, 50, 32))
        text("T", at=(225, 34, 50, 32))
        box(at=(400, 0, 200, 100), settings={"fill": False})
        text("T", at=(410, 10, 50, 32))

    texts = [obj for obj in shapes(fill) if isinstance(obj, StaticText)]
    page, area = LIGHT.label.back, LIGHT.panel.back
    assert [back for _, back in _backs(texts)] == [page, page, area, page]


def test_a_text_on_an_area_can_be_read() -> None:
    def fill() -> None:
        box(at=(0, 0, 300, 100), role="danger")
        text("T", at=(10, 10, 60, 32))
        box(at=(0, 100, 300, 100), tag="Bit")
        text("T", at=(10, 110, 60, 32))
        box(at=(0, 200, 300, 100), settings={"on_color": 52})
        text("T", at=(10, 210, 60, 32))
        # The upper one of two areas counts.
        box(at=(0, 300, 300, 100))
        box(at=(0, 300, 200, 90), role="warning")
        text("T", at=(10, 310, 60, 32))
        text("T", at=(10, 350, 60, 32), role="title")

    texts = [obj for obj in shapes(fill) if isinstance(obj, StaticText)]
    pairs = [LIGHT.danger, LIGHT.idle, Colors(15, 52), LIGHT.warning, LIGHT.title]
    assert _backs(texts) == [(pair.text, pair.back) for pair in pairs]


def test_a_text_skips_an_area_that_shows_at_another_time() -> None:
    area: Any = {"at": (0, 0, 300, 200)}

    def modes(quiet: Any, note: Any, loud: Any = "Mode2") -> list[int]:
        def fill() -> None:
            box(**area, visible=quiet)
            box(**area, visible=loud, role="danger")
            text("T", at=(10, 10, 60, 32), visible=note)

        return [back for _, back in _backs(shapes(fill)[2:])]

    assert modes("Mode1", "Mode1") == [LIGHT.panel.back]
    assert modes("Mode1", "Mode2") == [DANGER]
    assert modes(None, None) == [LIGHT.panel.back]
    # No area shows whenever the text does, so the highest one counts.
    assert modes("Mode1", None) == [DANGER]
    assert modes(None, "Mode1", loud=None) == [DANGER]


def test_a_text_on_one_area_with_a_condition_has_its_color() -> None:
    def fill() -> None:
        box(at=(0, 0, 300, 200), visible="Mode1", role="danger")
        text("T", at=(10, 10, 60, 32))

    assert _backs(shapes(fill)[1:]) == [(LIGHT.danger.text, DANGER)]


def test_a_color_that_the_call_sets_stays() -> None:
    def fill() -> None:
        with group("Pump"):
            text("T", settings={"content.back_color": 33})

    assert _backs(shapes(fill)[2:]) == [(LIGHT.panel.text, 33)]


# The group.


def test_a_group_is_a_box_a_label_and_the_objects() -> None:
    def fill() -> None:
        with group("Pump 1", at=(100, 50, 300, 200), gap=8, padding=(20, 10)):
            button("Go", tag="Bit")

    back, label, go = shapes(fill)

    assert back == Rectangle(
        "GR_Pump_1",
        Rect(100, 50, 300, 200),
        line_color=LIGHT.border,
        fill=True,
        on_color=LIGHT.panel.back,
    )
    assert label == StaticText(
        "ST_Pump_1",
        Rect(120, 60, 260, 27),
        frame=0,
        content=Caption(
            text="Pump 1",
            text_color=LIGHT.panel.text,
            back_color=LIGHT.panel.back,
            font=LIGHT.button_font,
            alignment=Alignment.LEFT,
        ),
    )
    assert rects([go]) == [(120, 95, 160, 80)]


def test_a_group_is_as_wide_as_its_widest_object_or_its_label() -> None:
    def fill() -> None:
        with row():
            with group("A"):
                lamp("L", tag="Bit")
            with group("A label that is wider than a lamp"):
                lamp("L", tag="Bit")

    objects = shapes(fill)
    assert objects[0].rect.width == 160 + 2 * 12
    assert objects[3].rect.width > 160 + 2 * 12
    # The red mark of the preview would say that the text is wider than its box.
    assert "#ff0000" not in to_svg(ea9_objects.Screen(1, "Test", tuple(objects)), PANEL_7IN)


def test_each_line_of_a_label_makes_the_group_higher() -> None:
    def one() -> None:
        with group("A"):
            box()

    def two() -> None:
        with group("A\nB"):
            box()

    assert shapes(two)[0].rect.height == shapes(one)[0].rect.height + 23


def test_an_empty_group_shows_its_label() -> None:
    def fill() -> None:
        with group("A"):
            pass

    assert rects(shapes(fill)) == [(16, 16, 768, 51), (28, 28, 744, 27)]


def test_a_group_in_a_group_is_drawn_after_the_outer_one() -> None:
    def fill() -> None:
        with group("Outer"):
            with group("Inner"):
                lamp("L", tag="Bit")

    names = [obj.name for obj in shapes(fill)]
    assert names == ["GR_Outer", "ST_Outer", "GR_Inner", "ST_Inner", "IL_Bit"]


def test_a_group_on_top_stays_together() -> None:
    def fill() -> None:
        with group("Top", at=(0, 0, 300, 200), on_top=True):
            lamp("L", tag="Bit")
        lamp("Below", tag="Bit", at=(320, 20, 160, 80))

    names = [obj.name for obj in shapes(fill)]
    # The lamp in the group is the first call, so it has the name without a number.
    assert names == ["IL_Bit_2", "GR_Top", "ST_Top", "IL_Bit"]


def test_an_object_that_overlaps_a_group_has_one_problem() -> None:
    def fill() -> None:
        with group("Pump", at=(0, 0, 300, 200)):
            lamp("L", tag="Bit")
        lamp("Other", tag="Bit", at=(20, 20, 160, 80))

    (problem,) = warnings_of(fill)
    assert 'lamp "Other" (Bit)' in problem and 'overlaps group "Pump"' in problem


def test_two_objects_that_overlap_in_a_group_are_reported() -> None:
    def fill() -> None:
        with group("Pump", at=(0, 0, 300, 200)):
            lamp("L", tag="Bit")
            lamp("Other", tag="Bit", at=(20, 40, 160, 80))

    (problem,) = warnings_of(fill)
    assert 'overlaps lamp "L"' in problem


def test_a_text_in_a_group_has_the_color_of_the_panel() -> None:
    def fill() -> None:
        text("Outside")
        with group("Pump"):
            with row():
                text("Inside")
                text("Title", role="title")

    outside, _, _, inside, title = shapes(fill)
    backs = [obj.content.back_color for obj in (outside, inside, title)]
    assert backs == [LIGHT.label.back, LIGHT.panel.back, LIGHT.title.back]


def test_an_object_that_covers_the_label_of_its_group_gets_the_y_below_it() -> None:
    def fill(y: int, title_bar: bool = False) -> Any:
        def inside() -> None:
            with group("Pump", at=(50, 100, 300, 300)):
                box(at=(0, y, 200, 100))

        return inside

    (problem,) = warnings_of(fill(0))
    assert re.search(r'box .* covers 188 x 27 pixels of the label of group "Pump" at', problem)
    assert problem.endswith("Use a y of 39 or more in at=.")
    assert len(shapes(fill(39))) == 3


def test_a_label_that_is_wider_than_its_group_is_a_warning() -> None:
    label = "A very long label for a narrow group"

    def narrow() -> None:
        with group(label, width=184):
            pass

    def cell() -> None:
        with grid(4):
            with group(label, grow=1):
                pass

    for fill in (narrow, cell):
        (problem,) = warnings_of(fill)
        assert f'group "{label}" (called from' in problem
        assert f"C-more cuts off the text {label!r}, which needs " in problem
        assert "has too little room for its label. " in problem
        assert re.search(
            r"Make the group \d+ pixels wider, or use a shorter text or a smaller font\.$", problem
        )


@pytest.mark.parametrize(
    ("size", "cut", "whole"),
    [(PANEL_7IN, (180, 198), (199, 204)), (PANEL_4IN, (116, 129), (130, 136))],
)
def test_the_label_of_a_group_needs_the_width_that_c_more_showed(
    size: PanelSize, cut: tuple[int, int], whole: tuple[int, int]
) -> None:
    """C-more 9.03 left out the last word of "Pump number one" at the widths of *cut*."""
    # The label had this font on the 4 inch panel.
    small = {"button_font": Font("Arial", 11, bold=True), "smallest_text": 11}
    theme = replace(PLANT_LIGHT, **small) if size.small else PLANT_LIGHT

    def warned(width: int, label: str = "Pump number one") -> str:
        def fill() -> None:
            with Panel(size, theme) as hmi, Screen(1, "Test", title_bar=False):
                with group(label, width=width):
                    pass
            screens.extend(hmi.screens)

        screens: list[ea9_objects.Screen] = []
        return " ".join(cut_texts(screens, size, report(fill).warnings).values())

    assert all(map(warned, cut)) and not any(map(warned, whole))
    # The width in the warning is enough.
    for label in ("Pump number one", "Pump number one\nand its valve"):
        for width in (100, *cut):
            (more,) = re.findall(r"Make the group (\d+) pixels wider", warned(width, label))
            assert not warned(width + int(more), label)


@pytest.mark.parametrize("label", [None, " ", "\n"])
def test_a_blank_label_is_refused(label: Any) -> None:
    def fill() -> None:
        with group(label):
            pass

    (problem,) = problems_of(fill)
    assert problem.endswith('Pass a text, or "" for a panel without a label.')


@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_EA3_4IN], ids=["cm5", "micro"])
def test_a_group_without_a_label_is_a_panel_around_its_objects(size: PanelSize) -> None:
    def rects(label: str) -> dict[str, Rect]:
        with Panel(size) as hmi, Screen(1, "Test", title_bar=False):
            with group(label):
                lamp("L", tag="Bit")
        objects: Any = hmi.screens[0].objects
        return {obj.name: obj.rect for obj in objects if obj.name != "ST_Page"}

    plain, labeled = rects(""), rects("Pump")
    assert list(plain) == ["GR", "IL_Bit"]
    assert list(labeled) == ["GR_Pump", "ST_Pump", "IL_Bit"]
    lamp_rect, edge = plain["IL_Bit"], plain["GR"]
    assert lamp_rect.y - edge.y == edge.bottom - lamp_rect.bottom
    assert edge.height < labeled["GR_Pump"].height


def test_a_warning_about_space_names_the_group() -> None:
    def fill() -> None:
        with group("Pump", height=60):
            lamp("L", tag="Bit")

    assert any(re.search(r'group "Pump" .* needs \d+ pixels', p) for p in warnings_of(fill))


def test_the_label_of_a_group_leaves_the_edge_free() -> None:
    def fill(padding: Any) -> Any:
        def inside() -> None:
            with group("Pump", at=(0, 0, 300, 200), padding=padding):
                lamp("L", tag="Bit")

        return inside

    assert rects(shapes(fill(0)))[1:] == [(1, 1, 298, 27), (0, 44, 160, 80)]
    assert rects(shapes(fill((0, 5))))[1] == (1, 5, 298, 27)


def test_a_group_has_no_visible() -> None:
    with pytest.raises(TypeError, match="visible"):
        group("Pump", visible="Bit")  # ty: ignore


# The preview.


def _svg(obj: Any, state: str = "off") -> str:
    return to_svg(ea9_objects.Screen(1, "Test", (obj,)), PANEL_7IN, state=state)


def test_the_preview_shows_the_color_of_the_bit() -> None:
    for function, element in ((box, "rect"), (circle, "ellipse"), (line, "line")):
        (obj,) = shapes(lambda function=function: function(tag="Bit"))
        assert _svg(obj, "on") != _svg(obj, "off")
        assert f"<{element} " in _svg(obj) and "Not shown" not in _svg(obj)


def test_the_preview_draws_a_line_between_the_corners_of_its_turn() -> None:
    down = _svg(Line("L", Rect(10, 20, 30, 40)))
    assert 'x1="10.5" y1="20.5" x2="39.5" y2="59.5"' in down
    for turn, same in zip(LineStart, (True, False, False, True), strict=True):
        found = _svg(Line("L", Rect(10, 20, 30, 40), turn=turn))
        assert (found == down) is same


def _points(obj: Rectangle) -> list[tuple[float, ...]]:
    """Return the corners of the polygon in the preview of *obj*."""
    (points,) = re.findall(r'<polygon points="([^"]+)"', _svg(obj))
    return [tuple(map(float, point.split(","))) for point in points.split()]


@pytest.mark.parametrize(
    ("form", "expected"),
    [
        # C-more 9.03 drew these corners, to a pixel, in a rectangle of 101 x 80 pixels with a line of 1 pixel.
        ({"look": "trapezoid", "corner": 0.25}, [(25, 0), (75, 0), (100, 79), (0, 79)]),
        ({"look": "trapezoid"}, [(20, 0), (80, 0), (100, 79), (0, 79)]),
        ({"look": "parallelogram", "corner": 0.5}, [(50, 0), (100, 0), (50, 79), (0, 79)]),
        ({"look": "parallelogram"}, [(30, 0), (100, 0), (70, 79), (0, 79)]),
        ({"look": "triangle"}, [(50, 0), (50, 0), (100, 79), (0, 79)]),
        ({"look": "polygon", "sides": 4}, [(0, 0), (100, 0), (100, 79), (0, 79)]),
        ({"look": "polygon", "sides": 5}, [(50, 0), (100, 28), (75, 79), (25, 79), (0, 28)]),
        (
            {"look": "polygon", "sides": 6},
            [(25, 0), (75, 0), (100, 40), (75, 79), (25, 79), (0, 40)],
        ),
        (
            {"look": "polygon"},
            [(25, 0), (75, 0), (100, 20), (100, 59), (75, 79), (25, 79), (0, 59), (0, 20)],
        ),
    ],
)
def test_the_preview_has_the_corners_that_c_more_draws(form: Any, expected: Any) -> None:
    (obj,) = shapes(lambda: box(at=(20, 30, 101, 80), settings=form))

    found = _points(obj)
    assert len(found) == len(expected)
    for (x, y), (across, down) in zip(found, expected, strict=True):
        # The middle of a pixel is half a pixel beyond its edge.
        assert abs(x - 20.5 - across) <= 1 and abs(y - 30.5 - down) <= 1
    assert "Not shown" not in _svg(obj)


@pytest.mark.parametrize(
    ("corner", "radii"), [(12.0, ("12", "12")), (60.0, ("50", "39.5")), (None, ("6", "6"))]
)
def test_the_preview_rounds_the_corners(corner: float | None, radii: tuple[str, str]) -> None:
    obj = Rectangle("R", Rect(20, 30, 101, 80), object_style=RectangleStyle.ROUNDED, corner=corner)

    assert f'rx="{radii[0]}" ry="{radii[1]}"' in _svg(obj)


def test_the_preview_turns_a_box() -> None:
    plain = Rectangle("R", Rect(10, 20, 30, 40))

    assert 'transform="rotate(45 25 40)"' in _svg(replace(plain, angle=45))
    assert "transform" not in _svg(replace(plain, angle=360))


# A triangle.


def test_a_triangle_is_a_trapezoid_with_its_corners_in_the_middle() -> None:
    objects = shapes(
        lambda: [box(look="triangle"), box(settings={"look": "triangle"}, name="Other")]
    )

    for obj in objects:
        assert (obj.object_style, obj.corner, obj.angle) == (RectangleStyle.TRAPEZOID, 0.5, None)


@pytest.mark.parametrize("path", ["corner"])
@pytest.mark.parametrize("arguments", [{"look": "triangle"}, {}])
def test_the_look_of_a_triangle_decides_its_corner(path: str, arguments: Any) -> None:
    settings = {path: 0.2} if arguments else {path: 0.2, "look": "triangle"}
    (problem,) = problems_of(lambda: box(**arguments, settings=settings))

    assert f"settings['{path}'] sets a field that look= decides. Use look= instead." in problem


@pytest.mark.parametrize("angle", [90, 270, -90])
def test_a_triangle_can_point_to_the_side(angle: int) -> None:
    (obj,) = shapes(lambda: box(look="triangle", settings={"angle": angle}))

    assert obj.angle == angle
    assert obj.rect.width == obj.rect.height
    (flaw,) = warnings_of(
        lambda: box(look="triangle", width=110, height=80, settings={"angle": angle})
    )
    assert (
        f"C-more turns it by {angle} degrees and then draws it 80 x 110 pixels, so it leaves its "
        "rectangle and can cover other objects. Pass the same number for width= and height=."
    ) in flaw
    assert "is 110 x 80 pixels." in flaw


def _refused(**arguments: Any) -> str:
    (problem,) = problems_of(lambda: box(**arguments))
    return problem


@pytest.mark.parametrize("look", [None, "rectangle", "rounded", "trapezoid", "triangle"])
def test_only_a_polygon_has_sides(look: Any) -> None:
    assert (
        "settings['sides'] has no effect, because only a polygon has sides. Pass look='polygon', or "
        "leave sides out."
    ) in _refused(look=look, settings={"sides": 5})


@pytest.mark.parametrize("look", [None, "rectangle", "polygon"])
def test_a_corner_needs_a_look_that_has_one(look: Any) -> None:
    assert (
        "settings['corner'] has no effect, because only these looks have it: 'rounded', 'trapezoid', "
        "'parallelogram'. Pass one of them, or leave corner out."
    ) in _refused(look=look, settings={"corner": 0.25})
    # C-more writes a corner of 0 for a rectangle.
    assert shapes(lambda: box(look=look, settings={"corner": 0, "sides": None}))


@pytest.mark.parametrize(
    ("look", "wrong", "right", "advice"),
    [
        ("rounded", (-1, 0.25), (0, 1, 60), "it is a radius in pixels. Pass 1 or more."),
        ("trapezoid", (-1, 0.6, 6), (0, 0.5), "it is a part of the width. Pass 0 to 0.5."),
        (
            "parallelogram",
            (-0.1, 1, 1.5),
            (0, 0.8),
            "it is a part of the width. Pass 0 or more, and less than 1.",
        ),
    ],
)
def test_the_range_of_a_corner_depends_on_the_look(
    look: Any, wrong: Any, right: Any, advice: str
) -> None:
    for corner in wrong:
        problem = _refused(look=look, settings={"corner": corner})
        assert f"settings['corner'] is {corner}. For a " in problem and advice in problem
    for corner in right:
        (obj,) = shapes(lambda corner=corner: box(look=look, settings={"corner": corner}))
        assert obj.corner == corner


@pytest.mark.parametrize(
    ("style", "corner"),
    [
        (RectangleStyle.ROUNDED, -1),
        (RectangleStyle.TRAPEZOID, 0.6),
        (RectangleStyle.PARALLELOGRAM, 1.5),
    ],
)
def test_an_object_with_a_corner_out_of_range_is_not_written(
    style: RectangleStyle, corner: float, tmp_path: Path
) -> None:
    obj = Rectangle("R", Rect(0, 0, 80, 60), object_style=style, corner=corner)
    with pytest.raises(ValueError, match=re.escape(f"corner is {corner}. For a ")):
        write_ea9(tmp_path / "a.eap9", [ea9_objects.Screen(1, "One", (obj,))], [])


def test_the_values_that_the_editors_write_themselves_are_no_problem() -> None:
    # EA1-PGM 4.51 adds the first corner to a polygon, and the EA9 editor writes the second.
    polygon = Rectangle("R", RECT, object_style=RectangleStyle.POLYGON, corner=0.25)
    for obj in (polygon, Rectangle("R", RECT, corner=0.0)):
        assert [*obj.problems(ProjectContents({}, None)), *obj.ignored_problems()] == []


def test_a_triangle_cannot_be_slanted() -> None:
    (problem,) = problems_of(lambda: box(look="triangle", settings={"angle": 45}))

    assert "settings['angle'] is 45." in problem and "Pass 90, 180 or 270" in problem


@pytest.mark.parametrize("look", [2, RectangleStyle.TRAPEZOID, "trapezoid"])
def test_a_look_can_be_a_word_or_a_member(look: Any) -> None:
    if look == 2 and type(look) is int:
        (problem,) = problems_of(lambda: box(look=look))
        assert problem.endswith("look is 2. Pass the word 'trapezoid'.")
        return
    (obj,) = shapes(lambda: box(look=look))
    assert obj.object_style is RectangleStyle.TRAPEZOID


def test_a_triangle_is_not_a_surface_for_a_text() -> None:
    def fill() -> None:
        box(look="triangle", at=(0, 0, 300, 100))
        text("T", at=(120, 60, 60, 32))

    assert shapes(fill)[1].content.back_color != LIGHT.panel.back


def test_a_circle_that_is_no_ellipse_keeps_its_proportions() -> None:
    assert 'rx="14.5" ry="14.5"' in _svg(Circle("C", Rect(10, 20, 30, 40)))
    assert 'rx="14.5" ry="19.5"' in _svg(Circle("C", Rect(10, 20, 30, 40), ellipse=True))


@pytest.mark.parametrize(
    ("shape", "reach"),
    [
        (Line("L", Rect(0, 0, 400, 1), angle=90), "(200, -200) to (200, 200)"),
        (Line("L", Rect(0, 10, 1, 200), angle=90), "(-100, 110) to (100, 110)"),
        (Rectangle("R", Rect(0, 0, 100, 100), angle=45), "(-21, -21) to (121, 121)"),
        (Circle("C", Rect(0, 0, 400, 10), ellipse=True, angle=90), "(195, -195) to (205, 205)"),
        (Line("L", Rect(760, 100, 1, 200), angle=90), "(660, 200) to (860, 200)"),
        (Line("L", Rect(100, 460, 200, 1), angle=90), "(200, 360) to (200, 560)"),
    ],
)
def test_a_shape_that_is_turned_past_the_edge_gives_a_warning(shape: Any, reach: str) -> None:
    """C-more's simulator did not show the part past the edge."""

    (warning,) = shape.warnings_left(CONTENTS)
    assert f"so it reaches from {reach}." in warning
    assert not list(shape.problems(CONTENTS))
    assert replace(shape, angle=360).warnings_left(CONTENTS) == []
    assert shape.warnings_left(replace(CONTENTS, micro=True)) == []  # It does not turn a shape.


@pytest.mark.parametrize(
    "shape",
    [
        Rectangle("R", Rect(20, 20, 100, 100), angle=45),
        Line("L", Rect(0, 0, 101, 3), angle=1),
        Line("L", Rect(0, 0, 400, 1), angle=90, fixed=True),
        Circle("C", Rect(0, 0, 100, 100), angle=45),
        Circle("C", Rect(0, 0, 400, 10), angle=90),
        # An object without an angle may reach past the right edge too.
        Rectangle("R", Rect(700, 100, 200, 200), angle=180),
    ],
)
def test_a_shape_that_the_panel_shows_gives_no_warning(shape: Any) -> None:
    assert shape.warnings_left(CONTENTS) == []


def test_the_preview_turns_a_line_and_an_ellipse() -> None:
    line = Line("L", Rect(100, 100, 41, 1), angle=90, line_color=0)
    ellipse = Circle("C", Rect(100, 100, 41, 21), angle=30, ellipse=True)
    svg = to_svg(ea9_objects.Screen(1, "A", (line, ellipse)), PANEL_7IN)
    assert 'transform="rotate(90 120.5 100.5)"' in svg
    assert 'transform="rotate(30 120.5 110.5)"' in svg
    assert "angle" not in svg
