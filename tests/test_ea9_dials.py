"""Tests of the functions `slider`, `up_down`, `bar`, `gauge` and `thumbwheel` of `pycmore.ea9`."""

from __future__ import annotations

import math
import re
import warnings
from collections.abc import Callable
from dataclasses import fields, replace
from functools import partial
from itertools import cycle
from typing import Any

import pytest

from pycmore.ea9 import objects, project
from pycmore.ea9._blocks import LayoutError
from pycmore.ea9._checks import needed_tag_problems
from pycmore.ea9._draw import Canvas, hex_color
from pycmore.ea9._ea9_defaults import _default
from pycmore.ea9._fonts import Font
from pycmore.ea9._object import ProjectContents, StyledObject, get_field, with_fields
from pycmore.ea9._palette import contrast
from pycmore.ea9._panels import PANEL_7IN, PANEL_EA9_7IN, PanelSize
from pycmore.ea9._records import Property
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import Condition, Justify, LabelPosition
from pycmore.ea9.build import (
    CLASSIC,
    MATERIAL_DARK,
    MATERIAL_LIGHT,
    PLANT_DARK,
    PLANT_LIGHT,
    Panel,
    Screen,
    bar,
    gauge,
    group,
    row,
    slider,
    thumbwheel,
    up_down,
)
from pycmore.ea9.kinds._scales import NO_FILL, DigitalDisplay, DivisionPosition, Divisions
from pycmore.ea9.kinds.meters import (
    AnalogMeter,
    Band,
    BandSource,
    BarMeter,
    BarStyle,
    Bipolar,
    GaugeStyle,
    Movement,
    NeedleStyle,
)
from pycmore.ea9.kinds.numbers import Range, Scaling
from pycmore.ea9.kinds.sliders import Slider, SliderInput, SliderStyle
from pycmore.ea9.kinds.up_downs import (
    IncDecValue,
    NumberArea,
    NumberFormat,
    StepOperation,
    Thumbwheel,
    ThumbwheelStyle,
    UpDownStyle,
    WheelArea,
    WheelFrame,
    WheelMark,
)
from pycmore.ea9.objects import Caption, Label, Visibility
from pycmore.ea9.project import write_ea9
from pycmore.ea9.svg import to_svg
from pycmore.ea9.themes import STATES
from pycmore.tags import Tag, TagDataType

from .ea9_reports import report, whole_texts
from .ea9_types import (
    COMMON,
    FONT,
    LABEL,
    RECT,
    THEMES,
    Row,
    caption_rows,
    check_field,
    check_fields_are_complete,
    check_round_trip,
    check_settings,
)

T = TagDataType

_SCALING: list[Row] = [
    ("scaling.enabled", True, "Scaling"),
    ("scaling.plc1", 1.0, "Scaling/Scale PLC1"),
    ("scaling.plc2", 2.0, "Scaling/Scale PLC2"),
    ("scaling.display1", 3.0, "Scaling/Scale Display1"),
    ("scaling.display2", 4.0, "Scaling/Scale Display2"),
]
_SCALE: list[Row] = [
    *COMMON,
    *LABEL,
    *_SCALING,
    ("tag", "tag2", "General/Tag Name"),
    ("range.minimum", -5.0, "Range/Min"),
    ("range.maximum", 95.0, "Range/Max"),
    ("divisions.shown", False, "Show Divisions"),
    ("divisions.major", 7, "Show Divisions/No. of Major"),
    ("divisions.minor", 0, "Show Divisions/No. of Minor"),
    ("divisions.color", 41, "Show Divisions/Division Color"),
    ("divisions.tick_numbers", True, "Show Divisions/Tick Number"),
    ("divisions.decimals", 3, "Show Divisions/Tick Number/Floating Point"),
    ("divisions.font", FONT, "Show Divisions/Tick Number/Tick Number Font"),
    ("display.shown", False, "Show Digital Display"),
    ("display.justify", Justify.TRAILING_SPACES, "Show Digital Display/Justify"),
    ("display.total_digits", 6, "Show Digital Display/Total Digits"),
    ("display.fractional_digits", 2, "Show Digital Display/Fractional Digits"),
    ("display.text_color", 42, "Show Digital Display/Digit Color"),
    ("display.font", FONT, "Show Digital Display/Font"),
]
_POSITION: list[Row] = [
    ("divisions.position", DivisionPosition.RIGHT_BOTTOM, "Show Divisions/Position")
]
_BANDS = [("low_low", "Low Low"), ("low", "Low"), ("high", "High"), ("high_high", "High High")]


def _wheel_area(name: str, group: str) -> list[Row]:
    return [
        (f"{name}.mark_color", 51, f"{group}/Mark Color"),
        (f"{name}.back_color", 52, f"{group}/Back Color"),
        (f"{name}.back_effect", 33, f"{group}/Back Color effect"),
        (f"{name}.frame", WheelFrame.NONE, f"{group}/Frame"),
        (f"{name}.frame_color", 53, f"{group}/Frame/Line Color"),
    ]


FIELDS: dict[type, list[Row]] = {
    Slider: [
        *_SCALE,
        *_POSITION,
        ("display.back_color", 43, "Show Digital Display/Back Color"),
        ("object_style", SliderStyle.LEFT, "General/Object Style"),
        ("input_type", SliderInput.DIRECT, "General/Operation Type"),
        ("track_color", 44, "General/Slider Track Color"),
        ("track_blink", True, "General/Slider Track Blink"),
        ("back_color", NO_FILL, "General/Back Color"),
        ("back_effect", 32, "General/Back Color effect"),
        ("back_blink", True, "General/Back Blink"),
    ],
    BarMeter: [
        *_SCALE,
        *_POSITION,
        ("display.back_color", NO_FILL, "Show Digital Display/Back Color"),
        ("object_style", BarStyle.CIRCLE_3, "General/Object Style"),
        ("bar_color", 45, "General/Bar Fore Color"),
        ("bar_effect", 34, "General/Bar Fore Color effect"),
        ("bar_blink", True, "General/Bar Fore Blink"),
        ("track_color", 46, "General/Bar Back Color"),
        ("track_blink", True, "General/Bar Back Blink"),
        ("back_color", 47, "General/Object Back Color"),
        ("back_blink", True, "General/Object Back Blink"),
        ("start_angle", 91, "General/Bar Properties/Start Angle"),
        ("sweep", 271, "General/Bar Properties/Rotate Degree"),
        ("bar_width", 35, "General/Bar Properties/Bar Width[%]"),
        ("bipolar.enabled", True, "General/Bi-polar (Mid. Point)"),
        ("bipolar.value", 45.0, "General/Bi-polar (Mid. Point)/Value"),
    ],
    AnalogMeter: [
        *_SCALE,
        ("object_style", 3, "General/Object Style"),
        ("movement", Movement.COUNTER_CLOCKWISE, "General/Meter Movement"),
        ("needle_style", NeedleStyle.THIN_LINE, "General/Needle Style"),
        ("needle_color", 48, "General/Needle Color"),
        ("back_color", 49, "General/Back Color"),
        ("back_effect", 35, "General/Back Color effect"),
        ("fill_effect", 2, "General/Fill Effect"),
        ("start_angle", 92, "Angle/Position"),
        ("sweep", 272, "Angle/Angle"),
        ("normal_color", 50, "Alarm Band/Normal/Color"),
        *(
            row
            for n, (name, words) in enumerate(_BANDS, 1)
            for row in [
                (f"{name}.enabled", True, f"Alarm Band/{words} Alarm"),
                (f"{name}.color", 60 + n, f"Alarm Band/{words} Alarm/Color"),
                (f"{name}.source", BandSource.TAG, f"Alarm Band/{words} Alarm/Type"),
                (f"{name}.value", 10.0 * n, f"Alarm Band/{words} Alarm/Static"),
                (f"{name}.tag", f"tag{n + 2}", f"Alarm Band/{words} Alarm/Tag"),
            ]
        ),
    ],
    IncDecValue: [
        *COMMON,
        *LABEL,
        *caption_rows("content", "Object Text"),
        ("read_tag", "tag2", "General/Read Tag Name"),
        ("write_tag", "tag3", "General/Write Tag Name"),
        ("object_style", UpDownStyle.ONE_BUTTON, "General/Object Style"),
        ("data_type", NumberFormat.HEX, "Operate/Data Type"),
        ("operation", StepOperation.SUBTRACT, "Operate/Type"),
        ("add_amount", 5.0, "Operate/Add Amount"),
        ("subtract_amount", 6.0, "Operate/Subtract Amount"),
        ("rollover", True, "Operate/Rollover"),
        ("range.enabled", True, "Range"),
        ("range.minimum", -5.0, "Range/Min"),
        ("range.maximum", 95.0, "Range/Max"),
        ("password", True, "Password"),
    ],
    Thumbwheel: [
        *COMMON,
        *LABEL,
        ("tag", "tag2", "General/Tag Name"),
        ("object_style", ThumbwheelStyle.DIRECT, "General/Object Style"),
        ("wheels", 3, "Object Setup/No. of wheels"),
        ("data_type", NumberFormat.HEX, "Object Setup/Data Type"),
        ("back_color", 54, "Object Setup/Back Color"),
        ("back_effect", 48, "Object Setup/Back Color effect"),
        ("back_blink", True, "Object Setup/Back Blink"),
        ("mark", WheelMark.TRIANGLE, "Object Setup/Mark Style"),
        ("rollover", True, "Object Setup/Rollover"),
        *_wheel_area("up", "Up Wheel Area"),
        *_wheel_area("down", "Down Wheel Area"),
        ("number.text_color", 55, "Number Area/Text Color"),
        ("number.back_color", 56, "Number Area/Back Color"),
        ("number.back_effect", 49, "Number Area/Back Color effect"),
        ("number.font", FONT, "Number Area/Font"),
        ("number.text_blink", True, "Number Area/Text Blink"),
        ("number.frame", WheelFrame.LINE, "Number Area/Frame"),
        ("number.frame_color", 57, "Number Area/Frame/Line Color"),
        ("password", True, "Password"),
    ],
}  # fmt: skip
# What unsets the defaults of each class.
_BARE_SCALE = {"divisions": Divisions(), "display": DigitalDisplay()}
BARE: dict[type, dict[str, Any]] = {
    Slider: {**_BARE_SCALE, "object_style": None, "input_type": None},
    BarMeter: {**_BARE_SCALE, "object_style": None},
    AnalogMeter: {
        **_BARE_SCALE,
        "needle_style": None,
        "start_angle": None,
        "sweep": None,
        **{name: Band() for name, _ in _BANDS},
    },
    IncDecValue: {
        "object_style": None,
        "add_amount": None,
        "subtract_amount": None,
        "rollover": None,
    },
    Thumbwheel: {
        "object_style": None,
        "mark": None,
        "rollover": None,
        "up": WheelArea(),
        "number": NumberArea(),
        "down": WheelArea(),
    },
}
# The settings that the editor's Property List does not show, or that need a picture. They have no
# field.
_LOCKS = {"INTERLOCK", "PASSWORDMASTER", "INTERLOCKCONDITION", "PASSWORDGROUP", "INTERLOCKTAGID"}
_LOCKS |= {"INTERLOCKVALUE", "DISPLAYFRAME", "HIDE"}
WITHOUT_A_FIELD: dict[type, set[str]] = {
    Slider: _LOCKS | {"RANGE", "PASSWORD", "TEXTBACKEFFECT", "SLIDEEFFECT"},
    BarMeter: {
        "DISPLAYFRAME", "HIDE", "RANGE", "TRANSPARENT", "METER", "METERMASK", "BACKGROUND",
        "BACKTRANSPARENT", "METERMASKCOLOR", "METERTRANSPARENTCOLOR", "BACKTRANSPARENTCOLOR",
        "METERBMPNAME", "BACKGROUNDBMPNAME", "0x4719", "0x471a",
    },
    AnalogMeter: {
        "DISPLAYFRAME", "HIDE", "RANGE", "ANTIALIASING", "VISIBLEEDGE", "TEXTBACKCOLOR",
        "TEXTBACKEFFECT",
    },
    IncDecValue: _LOCKS,
    Thumbwheel: _LOCKS | {
        "RANGE", "SCALE", "UPWHEEL_OPTION", "DOWNWHEEL_OPTION", "RANGEMIN", "RANGEMAX",
        "SCALEPLC1", "SCALEPLC2", "SCALEDISPLAY1", "SCALEDISPLAY2",
    },
}  # fmt: skip
TYPES = [pytest.param(cls, id=cls.__name__) for cls in FIELDS]
CASES = [
    pytest.param(cls, *row, id=f"{cls.__name__}-{row[0]}")
    for cls, rows in FIELDS.items()
    for row in rows
]


@pytest.mark.parametrize("cls", TYPES)
def test_every_field_has_a_row(cls: type) -> None:
    check_fields_are_complete(cls, FIELDS[cls])


@pytest.mark.parametrize(("cls", "path", "value", "label"), CASES)
def test_a_field_writes_the_property_of_its_label(
    cls: type, path: str, value: Any, label: str
) -> None:
    check_field(cls, path, value, label, BARE[cls])


@pytest.mark.parametrize("cls", TYPES)
def test_the_settings_agree_with_the_table(cls: type) -> None:
    check_settings(cls, WITHOUT_A_FIELD[cls])


@pytest.mark.parametrize("cls", TYPES)
def test_an_object_reads_back_as_it_was_written(cls: type) -> None:
    check_round_trip(cls, FIELDS[cls])


# ---------------------------------------------------------------------------
# The functions. Each test passes every argument with its own value.


def built(add: Callable[[], None], theme: Any = PLANT_LIGHT) -> Any:
    """Return the object of a screen that only *add* fills."""
    with Panel(PANEL_7IN, theme) as hmi:
        with Screen(1, "Test", title_bar=False):
            add()
    ((_, obj),) = [each.objects for each in hmi.screens]
    return obj


COMMONS: dict[str, Any] = {
    "at": (10, 20, 300, 210),
    "name": "N1",
    "visible": "Shown",
    "settings": {"locked": True, "description": "About"},
}
_OBJECT: dict[str, Any] = {
    "frame": PLANT_LIGHT.frame,
    "visibility": Visibility(True, "Shown", Condition.EQUAL, 1),
    "locked": True,
    "description": "About",
    "label": Label(
        True,
        "Speed",
        PLANT_LIGHT.label.text,
        PLANT_LIGHT.label.back,
        font=PLANT_LIGHT.with_fonts().label_font,
        position=LabelPosition.TOP,
    ),
}
_PAGE = PLANT_LIGHT.label
_TICKS = Divisions(
    shown=True,
    minor=2,
    color=_PAGE.text,
    tick_numbers=True,
    font=PLANT_LIGHT.with_fonts().note_font,
)


def _at(obj: Any) -> Any:
    assert (obj.rect.x, obj.rect.y, obj.rect.width, obj.rect.height) == (10, 20, 300, 210)
    return replace(obj, rect=RECT)


def test_slider_sets_every_field_from_its_arguments() -> None:
    obj = built(lambda: slider("Speed", tag="Speed_SP", limits=(-10, 90), **COMMONS))

    setpoint = PLANT_LIGHT.setpoint
    assert _at(obj) == Slider(
        "N1",
        RECT,
        **_OBJECT,
        tag="Speed_SP",
        object_style=SliderStyle.RIGHT,
        input_type=SliderInput.DIRECT,
        track_color=setpoint.text,
        back_color=_PAGE.back,
        divisions=_TICKS,
        display=DigitalDisplay(
            shown=True,
            justify=Justify.LEADING_SPACES,
            text_color=setpoint.text,
            back_color=setpoint.back,
            font=PLANT_LIGHT.with_fonts().button_font,
        ),
        range=Range(minimum=-10, maximum=90),
        scaling=Scaling(),
    )


def test_bar_sets_every_field_from_its_arguments() -> None:
    obj = built(lambda: bar("Speed", tag="Speed_PV", limits=(-10, 90), **COMMONS))

    reading = PLANT_LIGHT.reading
    assert _at(obj) == BarMeter(
        "N1",
        RECT,
        **_OBJECT,
        tag="Speed_PV",
        object_style=BarStyle.RIGHT,
        bar_color=reading.text,
        track_color=reading.back,
        back_color=_PAGE.back,
        divisions=_TICKS,
        display=DigitalDisplay(
            shown=True,
            justify=Justify.LEADING_SPACES,
            text_color=reading.text,
            back_color=reading.back,
            font=PLANT_LIGHT.with_fonts().button_font,
        ),
        range=Range(minimum=-10, maximum=90),
        bipolar=Bipolar(),
        scaling=Scaling(),
    )


def test_gauge_sets_every_field_from_its_arguments() -> None:
    zones = {"warning": (150, 180), "danger": (180, 200)}
    obj = built(lambda: gauge("Speed", tag="Speed_PV", limits=(-10, 200), zones=zones, **COMMONS))

    assert _at(obj) == AnalogMeter(
        "N1",
        RECT,
        **_OBJECT,
        tag="Speed_PV",
        needle_style=NeedleStyle.NEEDLE,
        needle_color=_PAGE.text,
        back_color=_PAGE.back,
        start_angle=270,
        sweep=180,
        divisions=_TICKS,
        display=DigitalDisplay(
            shown=True,
            justify=Justify.LEADING_SPACES,
            text_color=0,
            font=PLANT_LIGHT.with_fonts().button_font,
        ),
        range=Range(minimum=-10, maximum=200),
        scaling=Scaling(),
        normal_color=8,
        low_low=Band(enabled=False),
        low=Band(enabled=False),
        high=Band(True, PLANT_LIGHT.warning.back, BandSource.STATIC, 150),
        high_high=Band(True, PLANT_LIGHT.danger.back, BandSource.STATIC, 180),
    )


def test_up_down_sets_every_field_from_its_arguments() -> None:
    obj = built(lambda: up_down("Speed", tag="Speed_SP", step=5, limits=(-10, 90), **COMMONS))

    secondary = PLANT_LIGHT.secondary
    assert _at(obj) == IncDecValue(
        "N1",
        RECT,
        **_OBJECT,
        write_tag="Speed_SP",
        object_style=UpDownStyle.UP_DOWN,
        add_amount=5,
        subtract_amount=5,
        rollover=False,
        content=Caption(
            text_color=secondary.text,
            back_color=secondary.back,
            font=PLANT_LIGHT.with_fonts().button_font,
        ),
        range=Range(True, -10, 90),
    )


def test_an_up_down_without_limits_has_no_range() -> None:
    obj = built(lambda: up_down("Speed", tag="Speed_SP", step=0.5))

    assert obj.range == Range()
    assert (obj.add_amount, obj.subtract_amount) == (0.5, 0.5)


def test_thumbwheel_sets_every_field_from_its_arguments() -> None:
    obj = built(lambda: thumbwheel("Speed", tag="Speed_SP", digits=3, **COMMONS))

    setpoint, secondary = PLANT_LIGHT.setpoint, PLANT_LIGHT.secondary
    area = WheelArea(secondary.text, secondary.back, frame=WheelFrame.FRAME)
    assert _at(obj) == Thumbwheel(
        "N1",
        RECT,
        **_OBJECT,
        tag="Speed_SP",
        wheels=3,
        back_color=_PAGE.back,
        mark=WheelMark.PLUS_MINUS,
        rollover=True,
        up=area,
        down=area,
        number=NumberArea(
            setpoint.text,
            setpoint.back,
            font=PLANT_LIGHT.with_fonts().value_font,
            frame=WheelFrame.LINE,
            frame_color=_PAGE.text,
        ),
    )


def test_settings_change_what_no_argument_sets() -> None:
    def add() -> None:
        settings = {"look": "up", "divisions.major": 4, "divisions.minor": 5}
        bar("Level", tag="Level", limits=(0, 100), height=300, settings=settings)

    obj = built(add)

    assert obj.object_style is not None and obj.object_style == BarStyle.UP
    assert (obj.divisions.major, obj.divisions.minor) == (4, 5)


@pytest.mark.parametrize("theme", THEMES)
def test_the_digits_of_a_gauge_stand_out_from_every_zone(theme: Any) -> None:
    # Each state has a zone, so the digits stand out from each of them.
    zones = {role: (n * 20, n * 20 + 20) for n, role in enumerate(STATES)}
    obj = built(lambda: gauge("G", tag="G", limits=(0, 100), zones=zones), theme)

    backs = [obj.normal_color, *(band.color for band in obj.bands().values())]
    assert min(contrast(obj.display.text_color, back) for back in backs) >= 3


# ---------------------------------------------------------------------------
# Zones

SUCCESS, WARNING, DANGER = (getattr(PLANT_LIGHT, r).back for r in ("success", "warning", "danger"))
GRAY = 8


@pytest.mark.parametrize(
    ("zones", "normal", "bands"),
    [
        (None, GRAY, {}),
        ({"success": (0, 100)}, SUCCESS, {}),
        ({"danger": (0, 20)}, GRAY, {"low": (20, DANGER)}),
        ({"danger": (80, 100)}, GRAY, {"high": (80, DANGER)}),
        # The order of the mapping does not count.
        (
            {"danger": (90, 100), "warning": (70, 90)},
            GRAY,
            {"high": (70, WARNING), "high_high": (90, DANGER)},
        ),
        (
            {"danger": (0, 10), "warning": (10, 30)},
            GRAY,
            {"low_low": (10, DANGER), "low": (30, WARNING)},
        ),
        # The part without a role is the normal one, also if there is a zone for `success`.
        (
            {"danger": (0, 10), "success": (30, 80)},
            GRAY,
            {"low": (10, DANGER), "high": (30, SUCCESS), "high_high": (80, GRAY)},
        ),
        ({"warning": (0, 40), "success": (40, 100)}, SUCCESS, {"low": (40, WARNING)}),
        # With no gray part and no `success`, the lowest zone is the normal one.
        ({"warning": (0, 40), "danger": (40, 100)}, WARNING, {"high": (40, DANGER)}),
        # A role can have several zones.
        (
            {"warning": ((20, 40), (60, 80)), "danger": ((0, 20), (80, 100))},
            GRAY,
            {
                "low_low": (20, DANGER),
                "low": (40, WARNING),
                "high": (60, WARNING),
                "high_high": (80, DANGER),
            },
        ),
        ({"danger": ((90, 100),)}, GRAY, {"high": (90, DANGER)}),
        # A gray part can be a band. The normal part has two bands on each side.
        (
            {"warning": (10, 20), "danger": (50, 60)},
            GRAY,
            {
                "low_low": (10, GRAY),
                "low": (20, WARNING),
                "high": (50, DANGER),
                "high_high": (60, GRAY),
            },
        ),
    ],
)
def test_the_zones_become_the_bands_of_the_gauge(
    zones: Any, normal: int, bands: dict[str, tuple[float, int]]
) -> None:
    obj = built(lambda: gauge("G", tag="G", limits=(0, 100), zones=zones))

    assert obj.normal_color == normal
    found = {name: (band.value, band.color) for name, band in obj.bands().items()}
    assert found == bands
    assert [*obj.problems(_project(T.SIGNED_INT_16, "G"))] == []


_EDGE_TAGS = [Tag(name, TagDataType.SIGNED_INT_16) for name in ("N", "Hi", "Top")]


def _with_bands(panel: PanelSize, **bands: tuple[int | None, int | str]) -> tuple[Any, str]:
    """Return a gauge with these bands, each a color or None and a fixed edge or a tag, and its warnings."""
    settings: dict[str, Any] = {}
    for name, (color, edge) in bands.items():
        source = ("tag", "tag") if isinstance(edge, str) else ("static", "value")
        values = {"enabled": True, "color": color, "source": source[0], source[1]: edge}
        settings |= {f"{name}.{path}": value for path, value in values.items() if value is not None}
    with warnings.catch_warnings(record=True) as said:
        warnings.simplefilter("always")
        with Panel(panel, CLASSIC, tags=_EDGE_TAGS) as hmi, Screen(1, "A"):
            gauge("G", tag="N", limits=(0, 100), settings=settings)
    (obj,) = (o for o in hmi.screens[0].objects if isinstance(o, AnalogMeter))
    tags = {tag.tag_name: tag for tag in _EDGE_TAGS}
    return obj.fitted(ProjectContents(tags, None, panel=panel)), " ".join(
        str(each.message) for each in said
    )


@pytest.mark.parametrize("panel", [PANEL_7IN, PANEL_EA9_7IN])
def test_a_high_band_with_a_tag_keeps_its_color_on_an_ea9_panel(panel: PanelSize) -> None:
    """In the simulator of the EA9 editor, it has the color of `high_high`, also while that is off."""
    obj, said = _with_bands(panel, high=(60, "Hi"))
    assert (obj.high_high.enabled, obj.high_high.color, obj.low_low.color) == (False, 60, None)
    assert said == ""
    # A fixed edge has its own color, and so have two edges of the same kind.
    obj, said = _with_bands(panel, high=(60, 80))
    assert obj.high_high.color is None and said == ""
    for edges in ((80, 90), ("Hi", "Top"), (80, "Top")):
        obj, said = _with_bands(panel, high=(60, edges[0]), high_high=(50, edges[1]))
        assert obj.high_high.color == 50 and said == ""


def test_a_high_band_that_gets_the_color_of_another_one_gives_a_warning() -> None:
    bands: Any = {"high": (60, "Hi"), "high_high": (50, 90)}
    assert _with_bands(PANEL_7IN, **bands)[1] == ""
    said = " ".join(_with_bands(PANEL_EA9_7IN, **bands)[1].split())
    assert "shows high in the color of high_high on an EA9 panel" in said
    assert "Pass a tag for both, or for none." in said
    same: Any = {"high": (60, "Hi"), "high_high": (60, 90)}
    assert _with_bands(PANEL_EA9_7IN, **same)[1] == ""


def test_a_band_without_a_color_has_the_one_of_c_more() -> None:
    """C-more uses its own colors if the file has none, and those of `high` and `high_high` differ."""
    defaults = [_default(AnalogMeter, f"{name}.color") for name in ("high", "high_high")]
    assert defaults == [33, 16]
    obj, said = _with_bands(PANEL_EA9_7IN, high=(None, "Hi"))
    assert obj.high_high.color == 33 and said == ""
    cases = {(None, None): True, (16, None): False, (None, 33): False, (None, 16): True}
    for (high, outer), warns in cases.items():
        _, said = _with_bands(PANEL_EA9_7IN, high=(high, "Hi"), high_high=(outer, 90))
        assert ("in the color of high_high" in " ".join(said.split())) == warns


@pytest.mark.parametrize(
    ("zones", "message"),
    [
        ({}, "Pass a mapping from a role to its limits"),
        (
            {"stop": (0, 10)},
            "'stop' is not a role of a zone. Pass one of success .*, info .*, warning .*, danger .*, light",
        ),
        ({"danger": 5}, r"zones\['danger'\] is 5. Pass \(lowest, highest\)"),
        ({"danger": (90, 80)}, r"zones\['danger'\] is \(90, 80\). Pass \(lowest, highest\)"),
        (
            {"danger": ((0, 5), (9, 8))},
            r"zones\['danger'\] is \(\(0, 5\), \(9, 8\)\). Pass .*several",
        ),
        ({"danger": ((0, 5), 9)}, r"zones\['danger'\] is \(\(0, 5\), 9\). Pass"),
        ({"danger": ()}, r"zones\['danger'\] is \(\). Pass"),
        ({"danger": "ab"}, r"zones\['danger'\] is 'ab'. Pass"),
        ({"danger": ((0, 5), (90, 101))}, "It must be inside limits"),
        ({"danger": ((0, 50), (40, 100))}, r"zones\['danger'\] starts at 40"),
        ({"danger": (90, 101)}, r"zones\['danger'\] is \(90, 101\). It must be inside limits"),
        (
            {"warning": (50, 80), "danger": (70, 100)},
            r"zones\['danger'\] starts at 70, and the zone before it ends at 80.*Start this one at 80",
        ),
        (
            {"success": (10, 20), "warning": (30, 40), "danger": (50, 60)},
            "the scale has 7 parts, and a gauge has at most 5. Let two zones touch",
        ),
    ],
)
def test_zones_that_a_gauge_cannot_hold_are_refused(zones: Any, message: str) -> None:
    with pytest.raises(LayoutError, match=message):
        built(lambda: gauge("G", tag="G", limits=(0, 100), zones=zones))


def test_a_step_larger_than_the_limits_is_refused() -> None:
    with pytest.raises(LayoutError, match=r"step is 11. It is larger than the distance between"):
        built(lambda: up_down("S", tag="S", step=11, limits=(0, 10)))


# ---------------------------------------------------------------------------
# What `write_ea9` sets and refuses


def _project(data_type: TagDataType, *names: str, **others: TagDataType) -> ProjectContents:
    types = dict.fromkeys(names, data_type) | others
    return ProjectContents({name: Tag(name, kind) for name, kind in types.items()}, {1})


SCALES = [pytest.param(cls, id=cls.__name__) for cls in (Slider, BarMeter, AnalogMeter)]


def _scale(cls: Any, low: Any, high: Any, /, **fields: Any) -> Any:
    return cls("S", RECT, tag="S", range=Range(minimum=low, maximum=high), **fields)


@pytest.mark.parametrize("cls", SCALES)
@pytest.mark.parametrize(
    ("data_type", "low", "high", "major", "decimals", "digits"),
    [
        # A tag with whole numbers has all the digits of its type, whatever the range is.
        (T.SIGNED_INT_16, 0, 100, 5, None, (5, 0)),
        (T.SIGNED_INT_16, 0, 1800, 6, None, (5, 0)),
        (T.SIGNED_INT_16, -50, 50, 4, None, (5, 0)),
        (T.SIGNED_INT_16, 0, 7, 7, None, (5, 0)),
        (T.SIGNED_INT_16, 0, 101, 1, None, (5, 0)),
        (T.UNSIGNED_INT_16, 0, 100, 5, None, (5, 0)),
        (T.SIGNED_INT_32, 0, 100, 5, None, (10, 0)),
        (T.UNSIGNED_INT_32, 0, 4000000000, 4, None, (10, 0)),
        (T.BCD_INT_16, 0, 100, 5, None, (4, 0)),
        (T.BCD_INT_32, 0, 100, 5, None, (8, 0)),
        # A tag with a point always has 7 digits. At least one before the point stays free.
        (T.FLOATING_PT_32, 0, 100, 5, 0, (7, 0)),
        # C-more gives the digits as many decimals as the numbers next to the divisions.
        (T.FLOATING_PT_32, 0, 10, 5, 1, (7, 1)),
        (T.FLOATING_PT_32, 0, 1, 5, 2, (7, 2)),
        (T.FLOATING_PT_32, 0, 1.5, 3, 2, (7, 2)),
        (T.FLOATING_PT_32, -0.5, 0.5, 4, 2, (7, 2)),
        (T.FLOATING_PT_32, 0, 0.001, 5, 5, (7, 5)),
        (T.FLOATING_PT_32, 0, 0.0001, 5, 5, (7, 5)),
        (T.FLOATING_PT_32, 0, 1000.5, 5, 1, (7, 1)),
        (T.FLOATING_PT_32, 0, 999999, 3, 0, (7, 0)),
        # The numbers of 5 divisions need more digits after the point than the 7 digits leave.
        (T.FLOATING_PT_32, 0, 344.738, 2, 3, (7, 3)),
        (T.FLOATING_PT_32, 0, 1034.21, 1, 2, (7, 2)),
        (T.FLOATING_PT_32, 0, 10342.1, 1, 1, (7, 1)),
        (T.FLOATING_PT_32, -459.67, 1000, 1, 2, (7, 2)),
    ],
)
def test_write_ea9_sets_the_divisions_and_digits(
    cls: Any, data_type: Any, low: Any, high: Any, major: int, decimals: Any, digits: Any
) -> None:
    project = _project(data_type, "S")
    obj = _scale(cls, low, high).fitted(project)

    assert (obj.divisions.major, obj.divisions.decimals) == (major, decimals)
    assert (obj.display.total_digits, obj.display.fractional_digits) == digits
    assert obj.display.justify == Justify.LEADING_SPACES
    assert [*obj.problems(project)] == []
    # Each number next to a division is exact, and no two are equal.
    step = (high - low) / major
    numbers = [float(text) for _, text in obj.ticks() if text]
    assert numbers == pytest.approx([low + n * step for n in range(major + 1)], abs=1e-9)


@pytest.mark.parametrize("cls", SCALES)
def test_write_ea9_keeps_the_divisions_and_digits_of_the_caller(cls: Any) -> None:
    divisions = Divisions(shown=True, major=4, tick_numbers=True, decimals=2)
    display = DigitalDisplay(shown=True, total_digits=6, fractional_digits=2)
    obj = _scale(cls, 0, 10, divisions=divisions, display=display)
    project = _project(T.FLOATING_PT_32, "S")

    assert obj.fitted(project) == obj
    assert [*obj.problems(project)] == []


@pytest.mark.parametrize("cls", SCALES)
def test_the_scale_and_the_digits_have_the_same_decimals(cls: Any) -> None:
    # C-more takes DECIMALPOINT or FRACTIONALDIGITS for both, and which one depends on the object.
    project = _project(T.FLOATING_PT_32, "S")
    for shown in (True, False):
        for digits in (True, False):
            for given in ((3, None), (None, 3), (None, None)):
                divisions = Divisions(shown=True, tick_numbers=shown, decimals=given[0])
                display = DigitalDisplay(shown=digits, fractional_digits=given[1])
                obj = _scale(cls, 0, 10, divisions=divisions, display=display).fitted(project)

                assert [*obj.problems(project)] == []
                places = {obj.divisions.decimals, obj.display.fractional_digits}
                if shown or digits:
                    assert len(places) == 1 and None not in places
                    assert given == (None, None) or places == {3}

    divisions, display = Divisions(shown=True, decimals=2), DigitalDisplay(True, None, None, 3)
    (problem,) = _scale(cls, 0, 10, divisions=divisions, display=display).problems(project)
    assert "decimals is 2, and display.fractional_digits is 3" in problem


@pytest.mark.parametrize("cls", SCALES)
def test_a_scale_without_digits_has_room_for_its_numbers(cls: Any) -> None:
    hidden = DigitalDisplay(shown=False)
    # Without TOTALDIGITS, C-more shows ##### for 100000.
    project = _project(T.UNSIGNED_INT_32, "S")
    obj = _scale(cls, 0, 100000, display=hidden)
    assert obj.fitted(project).display.total_digits == 10
    assert [*obj.problems(project)] == []
    few = replace(obj, display=replace(hidden, total_digits=5))
    (problem,) = few.problems(project)
    assert "need 6 digits, and C-more shows ##### for a longer number" in problem
    # The simulator of 6.80 showed 1000000 in full.
    assert [*few.problems(replace(project, panel=PANEL_EA9_7IN))] == []

    # C-more shows 1000.0625 as 1.0001e+03.
    project = _project(T.FLOATING_PT_32, "S")
    (problem,) = _scale(cls, 0, 1000.0625, display=hidden).problems(project)
    assert "need 8 digits, and C-more shows a number with an exponent" in problem
    assert [*_scale(cls, 0, 100.0625, display=hidden).problems(project)] == []


@pytest.mark.parametrize("cls", SCALES)
@pytest.mark.parametrize(
    ("data_type", "low", "high", "message"),
    [
        (T.SIGNED_INT_16, None, 100, "range.minimum is None. Pass the lowest"),
        (T.SIGNED_INT_16, 100, 100, "range.minimum is 100. It must be less than range.maximum"),
        (T.SIGNED_INT_16, 0, 32768, "range.maximum is 32768.*holds -32768 to 32767"),
        (T.UNSIGNED_INT_16, -1, 10, "range.minimum is -1.*holds 0 to 65535"),
        (T.BCD_INT_16, 0, 10000, "range.maximum is 10000.*holds 0 to 9999"),
        (T.SIGNED_INT_16, 0, 2.5, "range.maximum is 2.5.*Pass a whole number"),
        (T.FLOATING_PT_32, 0, 1e11, "range.maximum is .*holds -10000000000 to 10000000000"),
        (T.FLOATING_PT_32, 0, 1e-8, "divisions.decimals can be at most 7"),
    ],
)
def test_write_ea9_refuses_a_range_that_does_not_fit_the_tag(
    cls: Any, data_type: Any, low: Any, high: Any, message: str
) -> None:
    problems = [*_scale(cls, low, high).problems(_project(data_type, "S"))]

    found = [problem for problem in problems if re.search(message, problem)]
    assert found, problems
    assert all("In pycmore.screens, that is limits=." in problem for problem in found)


@pytest.mark.parametrize("cls", SCALES)
@pytest.mark.parametrize(
    ("data_type", "high", "display", "message"),
    [
        (T.SIGNED_INT_16, 100, {"total_digits": 6}, "at most 5 digits"),
        (T.FLOATING_PT_32, 1000000, {}, "above the range"),
        (T.FLOATING_PT_32, 5, {"fractional_digits": 0}, "less than 10 steps"),
        (
            T.FLOATING_PT_32,
            1000000,
            {},
            "Set display.shown to False, or pass a smaller range. In .*limits=",
        ),
    ],
)
def test_write_ea9_refuses_digits_that_could_show_another_number(
    cls: Any, data_type: Any, high: Any, display: Any, message: str
) -> None:
    shown = DigitalDisplay(shown=True, **display)
    obj = _scale(cls, 0, high, display=shown)
    project = _project(data_type, "S")

    (problem,) = obj.problems(project)
    assert message in problem or re.search(message, problem), problem
    hidden = replace(obj, display=replace(shown, shown=False))
    assert [*hidden.problems(project)] == []


@pytest.mark.parametrize("cls", SCALES)
@pytest.mark.parametrize(
    ("data_type", "high", "places", "needed"),
    [
        (T.SIGNED_INT_16, 100, None, 3),
        (T.FLOATING_PT_32, 1000, None, 4),
        (T.FLOATING_PT_32, 100, 2, 5),
    ],
)
def test_write_ea9_accepts_the_digits_that_the_range_needs(
    cls: Any, data_type: Any, high: int, places: int | None, needed: int
) -> None:
    def problems(total: int) -> list[str]:
        display = DigitalDisplay(shown=True, total_digits=total, fractional_digits=places)
        return [*_scale(cls, 0, high, display=display).problems(_project(data_type, "S"))]

    assert problems(needed) == []
    (problem,) = problems(needed - 1)
    assert f"display.total_digits is {needed - 1}. The numbers from 0 to {high} need" in problem
    assert f"need {needed} digits." in problem


# The end of the range, the major divisions, and the digits after the point and in all. The errors about these
# offer every set of changes that an error can offer. The three types share the code, so they take turns.
WITH_CHANGES = [
    (1e-7, 4, 5, 4),
    (1, None, 0, None),
    (1, None, 5, 4),
    (1, 3, None, None),
    (1, 3, 0, None),
    (1, 3, 5, 4),
    (1, 4, 0, None),
    (7, None, 0, 4),
    (7, 3, 0, 4),
    (7, 3, 5, 4),
    (7, 4, 0, 4),
    (7, 4, 5, 4),
    (344.738, None, None, 4),
    (344.738, None, 0, None),
    (344.738, None, 0, 4),
    (344.738, None, 2, 4),
    (344.738, None, 5, None),
    (344.738, None, 5, 4),
    (344.738, 3, None, None),
    (344.738, 3, None, 4),
    (344.738, 3, 2, 4),
    (344.738, 3, 5, None),
    (344.738, 3, 5, 4),
    (344.738, 4, None, None),
    (344.738, 4, None, 4),
    (344.738, 4, 2, 4),
    (344.738, 4, 5, None),
    (344.738, 4, 5, 4),
    (1000.0625, None, 5, None),
    (1000.0625, None, 5, 4),
    (1000.0625, 3, None, 4),
    (1000.0625, 3, 2, None),
    (1000.0625, 3, 5, None),
    (1000.0625, 4, None, None),
    (1000.0625, 4, None, 4),
    (1000.0625, 4, 2, None),
    (1000.0625, 4, 2, 4),
    (1000.0625, 4, 5, None),
    (1000.0625, 4, 5, 4),
    (12345.678, None, None, 4),
    (12345.678, None, 0, 4),
    (12345.678, None, 2, None),
    (12345.678, None, 2, 4),
    (12345.678, None, 5, 4),
    (1000000, None, None, None),
    (1000000, None, None, 4),
    (1000000, None, 2, None),
    (1000000, 3, None, None),
    (1000000, 3, None, 4),
]


@pytest.mark.parametrize(
    ("cls", "high", "major", "places", "total"),
    [
        (cls, *row)
        for cls, row in zip(cycle([Slider, BarMeter, AnalogMeter]), WITH_CHANGES, strict=False)
    ],
)
def test_each_change_that_an_error_names_is_enough(
    cls: Any, high: Any, major: int | None, places: int | None, total: int | None
) -> None:
    divisions = Divisions(shown=True, tick_numbers=True, major=major)
    display = DigitalDisplay(shown=True, total_digits=total, fractional_digits=places)
    obj = _scale(cls, 0, high, divisions=divisions, display=display)
    project = _project(T.FLOATING_PT_32, "S")
    (problem,) = obj.problems(project)
    changes = [
        part
        for part in re.split(r", or |, |[.] ", problem)
        if re.match("(leave out|set) (display|divisions)[.]", part, re.IGNORECASE)
    ]
    assert changes
    for change in changes:
        values: dict[str, Any] = dict.fromkeys(
            re.findall(r"set (\S+) to False", change, re.IGNORECASE), False
        )
        values |= dict.fromkeys(re.findall(r"leave out (\S+)", change, re.IGNORECASE))
        assert [*with_fields(obj, values).problems(project)] == [], change


def test_an_error_about_a_float_says_how_a_longer_number_looks() -> None:
    obj = _scale(Slider, 0, 1000000)

    (problem,) = obj.problems(_project(T.FLOATING_PT_32, "S"))
    assert "the digits of a bar showed 1e+04 for 12345." in problem
    assert "leaves out" not in problem


@pytest.mark.parametrize("cls", SCALES)
def test_a_tag_in_tenths_can_have_a_point(cls: Any) -> None:
    display = DigitalDisplay(shown=True, fractional_digits=1)
    project = _project(T.SIGNED_INT_16, "S")
    hidden = (Divisions(shown=True, tick_numbers=False), Divisions(shown=False))
    for divisions in (Divisions(shown=True, tick_numbers=True), *hidden):
        obj = _scale(cls, 0, 1000, display=display, divisions=divisions)

        assert [*obj.problems(project)] == []
        fitted = obj.fitted(project)
        assert (fitted.display.total_digits, fitted.display.fractional_digits) == (5, 1)
        # The middle of the range is 500. C-more puts the point into the numbers of the divisions.
        assert "50.0" in _texts(fitted)
        assert ("20.0" in _texts(fitted)) == (divisions not in hidden)
        assert "200" not in _texts(fitted)
        # The same digits on a tag with a point, or on one that the preview does not know.
        for each in (obj, obj.fitted(_project(T.FLOATING_PT_32, "S"))):
            assert "500.0" in _texts(each)
            assert ("200.0" in _texts(each)) == (divisions not in hidden)
        assert "500" in _texts(replace(obj, display=DigitalDisplay(shown=True)))
        # The preview does not know the tag, so it marks the object that no project has fitted.
        note = "For a tag that holds whole numbers, C-more puts the point into"
        assert note in _svg(obj)
        assert note not in _svg(obj.fitted(_project(T.FLOATING_PT_32, "S")))
        assert note not in _svg(replace(obj, display=DigitalDisplay(shown=True)))
        (problem,) = replace(obj, display=replace(display, fractional_digits=6)).problems(project)
        assert "must be at most display.total_digits, which is 5" in problem


@pytest.mark.parametrize("cls", SCALES)
@pytest.mark.parametrize(
    ("scaling", "messages"),
    [
        (Scaling(True, 0, 4095, 0, 100), []),
        (Scaling(True), [f"scaling.{n} is None" for n in ("plc1", "plc2", "display1", "display2")]),
        (Scaling(True, 5, 5, 0, 1), ["scaling.plc2 is 5. It must differ"]),
        (Scaling(True, 0, 100, 5, 5), ["scaling.display2 is 5. It must differ"]),
        (Scaling(False), []),
    ],
)
def test_scaling_must_be_complete(cls: Any, scaling: Scaling, messages: list[str]) -> None:
    hidden = {"divisions": Divisions(tick_numbers=False), "display": DigitalDisplay(shown=False)}
    for data_type in (T.SIGNED_INT_16, T.FLOATING_PT_32):
        obj = _scale(cls, 0, 100, scaling=scaling, **hidden)
        problems = [*obj.problems(_project(data_type, "S"))]

        assert len(problems) == len(messages)
        assert all(message in problem for message, problem in zip(messages, problems, strict=True))


@pytest.mark.parametrize("cls", SCALES)
def test_a_scaled_range_does_not_have_to_fit_the_tag(cls: Any) -> None:
    hidden = {"divisions": Divisions(tick_numbers=False), "display": DigitalDisplay(shown=False)}
    scaling = Scaling(True, 0, 4095, -40, 70000.5)
    more: dict[str, Any] = {}
    if cls is AnalogMeter:
        more = {"low": Band(True, value=-20.5), "high": Band(True, value=70000)}
    elif cls is BarMeter:
        more = {"bipolar": Bipolar(True, 0.5)}
    project = _project(T.UNSIGNED_INT_16, "S")
    obj = _scale(cls, -40, 70000.5, scaling=scaling, **hidden, **more)

    assert [*obj.problems(project)] == []
    assert len([*replace(obj, scaling=Scaling()).problems(project)]) >= 2
    (problem,) = _scale(cls, 5, None, scaling=scaling, **hidden).problems(project)
    assert "range.maximum is None" in problem


@pytest.mark.parametrize("cls", SCALES)
@pytest.mark.parametrize("data_type", [T.SIGNED_INT_16, T.BCD_INT_32, T.FLOATING_PT_32])
@pytest.mark.parametrize(
    ("tick_numbers", "digits"), [(True, False), (False, True), (None, None), (None, False)]
)
def test_scaling_is_refused_while_the_object_shows_a_number(
    cls: Any, data_type: Any, tick_numbers: Any, digits: Any
) -> None:
    obj = _scale(
        cls,
        0,
        100,
        scaling=Scaling(True, 0, 4095, 0, 100),
        divisions=Divisions(shown=True, tick_numbers=tick_numbers),
        display=DigitalDisplay(shown=digits),
    )

    (problem,) = obj.problems(_project(data_type, "S"))
    assert "Set display.shown and divisions.tick_numbers to False" in problem


@pytest.mark.parametrize("cls", SCALES)
def test_a_part_without_a_flag_is_as_c_more_shows_it(cls: Any) -> None:
    project = _project(T.SIGNED_INT_16, "S")
    for shown in (True, None):
        ticks = Divisions(shown=shown, tick_numbers=shown, major=9)
        (problem,) = _scale(cls, 0, 100, divisions=ticks).problems(project)
        assert "divisions.major is 9" in problem
        digits = DigitalDisplay(shown=shown, total_digits=6)
        problems = [*_scale(cls, 0, 100, display=digits).problems(project)]
        # C-more shows the divisions without a flag, and not the digits.
        assert len(problems) == (1 if shown else 0)


@pytest.mark.parametrize("cls", SCALES)
@pytest.mark.parametrize(
    ("data_type", "high", "divisions", "message"),
    [
        (T.SIGNED_INT_16, 10, {"major": 20}, "divisions.major is 20.*are not whole numbers"),
        (T.SIGNED_INT_16, 100, {"major": 9}, "divisions.major is 9.*are not whole numbers"),
        (T.SIGNED_INT_16, 100, {"decimals": 1}, "divisions.decimals is 1.*holds whole numbers"),
        (
            T.FLOATING_PT_32,
            1,
            {"major": 4, "decimals": 1},
            "divisions.decimals is 1.*need 2. Leave out",
        ),
        (T.FLOATING_PT_32, 1, {"major": 3}, "at most 7. With 3 large divisions"),
    ],
)
def test_write_ea9_refuses_a_rounded_number_next_to_a_division(
    cls: Any, data_type: Any, high: Any, divisions: Any, message: str
) -> None:
    ticks = Divisions(shown=True, tick_numbers=True, **divisions)
    obj, project = _scale(cls, 0, high, divisions=ticks), _project(data_type, "S")

    (problem,) = obj.problems(project)
    assert re.search(message, problem), problem
    hidden = replace(obj, divisions=replace(ticks, tick_numbers=False))
    assert [*hidden.problems(project)] == []


@pytest.mark.parametrize(
    ("data_type", "value", "message"),
    [
        (T.SIGNED_INT_16, 0, None),
        (T.SIGNED_INT_16, None, "bipolar.value is None"),
        (T.SIGNED_INT_16, 51, "bipolar.value is 51. It must be in the range, -50 to 50"),
        (T.SIGNED_INT_16, 0.5, "Pass a whole number"),
        (T.FLOATING_PT_32, 0, "the editor has no such bar for it"),
    ],
)
def test_the_start_of_a_bipolar_bar_must_fit(
    data_type: Any, value: Any, message: str | None
) -> None:
    obj = _scale(BarMeter, -50, 50, bipolar=Bipolar(True, value))
    problems = [*obj.problems(_project(data_type, "S"))]

    if message is None:
        assert problems == []
    else:
        (problem,) = problems
        assert message in problem


@pytest.mark.parametrize(
    ("bands", "message"),
    [
        ({"low": Band(True)}, "low.value is None. Pass the edge of the band. In pycmore.screens"),
        ({"low": Band(True, value=101)}, "low.value is 101. It must be in the range"),
        ({"low": Band(True, value=2.5)}, "whole number. In pycmore.screens, that is zones=."),
        (
            {"low": Band(True, value=50), "high": Band(True, value=50)},
            "high.value is 50. It must be more than low.value, which is 50",
        ),
        (
            {"high": Band(True, source=BandSource.TAG)},
            "high.source is 'tag', and high.tag is None. Pass",
        ),
        (
            {"high": Band(True, source=BandSource.TAG, tag="F")},
            "high.tag is 'F', a tag of the type Floating_PT_32. Pass a tag of the type of 'S'",
        ),
        ({"high": Band(False, value=500)}, None),
        ({"high": Band(True, source=BandSource.TAG, tag="S")}, None),
    ],
)
def test_the_bands_of_a_gauge_must_fit(bands: dict[str, Band], message: str | None) -> None:
    obj = _scale(AnalogMeter, 0, 100, **bands)
    project = _project(T.SIGNED_INT_16, "S", F=T.FLOATING_PT_32)
    problems = [*needed_tag_problems(obj), *obj.problems(project)]

    if message is None:
        assert problems == []
    else:
        (problem,) = problems
        assert message in problem


FORMATS = {
    T.SIGNED_INT_16: NumberFormat.SIGNED,
    T.SIGNED_INT_32: NumberFormat.SIGNED,
    T.UNSIGNED_INT_16: NumberFormat.UNSIGNED,
    T.UNSIGNED_INT_32: NumberFormat.UNSIGNED,
    T.BCD_INT_16: NumberFormat.BCD,
    T.BCD_INT_32: NumberFormat.BCD,
    T.FLOATING_PT_32: NumberFormat.FLOATING_POINT,
}


@pytest.mark.parametrize("data_type", FORMATS)
def test_an_up_down_gets_the_format_of_its_tag_and_reads_the_same_tag(data_type: Any) -> None:
    project = _project(data_type, "S")
    obj = IncDecValue("I", RECT, write_tag="S").fitted(project)

    assert (obj.data_type, obj.read_tag) == (FORMATS[data_type], "S")
    assert [*obj.problems(project)] == []
    other = NumberFormat.SIGNED if obj.data_type else NumberFormat.BCD
    (problem,) = replace(obj, data_type=other).problems(project)
    assert f"data_type is {other.name.lower()!r}." in problem


def test_an_up_down_keeps_the_tag_that_it_reads() -> None:
    obj = IncDecValue("I", RECT, write_tag="S", read_tag="R", data_type=NumberFormat.HEX)

    project = _project(T.UNSIGNED_INT_16, "S", "R")
    assert obj.fitted(project) == obj
    assert [*obj.problems(project)] == []


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"read_tag": "F"}, "read_tag is 'F', a tag of the type Floating_PT_32"),
        ({"add_amount": 0}, "add_amount is 0. Pass a number above 0"),
        ({"add_amount": 0.5}, "add_amount is 0.5.*that is step="),
        ({"subtract_amount": 40000}, "subtract_amount is 40000.*that is step="),
        ({"range": Range(True, 0)}, "range.maximum is None"),
        ({"range": Range(True, 0, 40000)}, "range.maximum is 40000.*that is limits="),
        # One wrong step gives one problem.
        ({"add_amount": 40000, "subtract_amount": 40000}, "add_amount is 40000.*that is step="),
        ({"add_amount": 0, "subtract_amount": 0}, "add_amount is 0"),
    ],
)
def test_write_ea9_refuses_an_up_down_that_does_not_fit_its_tag(
    fields: dict[str, Any], message: str
) -> None:
    obj = IncDecValue("I", RECT, write_tag="S", **fields)
    (problem,) = obj.problems(_project(T.SIGNED_INT_16, "S", F=T.FLOATING_PT_32))

    assert re.search(message, problem)


@pytest.mark.parametrize(
    ("data_type", "shown_as", "most"),
    [
        (T.UNSIGNED_INT_16, None, 5),
        (T.UNSIGNED_INT_16, NumberFormat.OCTAL, 6),
        (T.UNSIGNED_INT_16, NumberFormat.HEX, 4),
        (T.BCD_INT_16, None, 4),
    ],
)
def test_a_thumbwheel_has_at_most_the_wheels_of_its_tag(
    data_type: Any, shown_as: NumberFormat | None, most: int
) -> None:
    project = _project(data_type, "S")
    obj = Thumbwheel("T", RECT, tag="S", wheels=most, data_type=shown_as)

    assert [*obj.problems(project)] == []
    assert obj.fitted(project).data_type == (shown_as or FORMATS[data_type])
    assert replace(obj, wheels=None).fitted(project).wheels == most
    if most < 6:
        (problem,) = replace(obj, wheels=most + 1).problems(project)
        assert f"at most {most} wheels" in problem


@pytest.mark.parametrize("cls", [Slider, IncDecValue, Thumbwheel])
def test_an_interlock_in_extra_is_refused(cls: Any) -> None:
    for key, value in {0x13ED: True, 0x23EF: 1, 0x307B: 1, 0x53F0: 1.0}.items():
        obj = cls("S", RECT, extra=(Property(key, value),))
        (problem,) = project._extra_problems("S", obj)  # noqa: SLF001
        assert "C-more drops the interlock of this object" in problem
    off = cls("S", RECT, extra=(Property(0x13ED, False),))
    assert not [*project._extra_problems("S", off)]  # noqa: SLF001


@pytest.mark.parametrize("function", [partial(up_down, step=1), thumbwheel])
def test_a_password_is_refused(function: Any) -> None:
    with pytest.raises(LayoutError, match="pycmore cannot set the password group of an object yet"):
        built(lambda: function("S", tag="S", settings={"password": True}))


def test_a_thumbwheel_on_another_type_names_numeric_entry() -> None:
    page = objects.Screen(1, "Test", (Thumbwheel("T", RECT, tag="S"),))

    with pytest.raises(ValueError, match="tag is 'S', a tag of the type Signed.*use numeric_entry"):
        write_ea9("never.eap9", [page], [Tag("S", T.SIGNED_INT_16)])


# ---------------------------------------------------------------------------
# The size of what an operator presses

IN_PLACE = {"object_style": ThumbwheelStyle.DIRECT}
ENTER = {"object_style": ThumbwheelStyle.ENTER}
PRESSED: list[Any] = [
    pytest.param(add, parts, id=name)
    for name, add, parts in [
        ("up_down", lambda **k: up_down("S", tag="S", step=1, **k), (2, 1)),
        ("popup", lambda **k: thumbwheel("S", tag="S", **k), (1, 1)),
        ("wheels", lambda **k: thumbwheel("S", tag="S", settings=IN_PLACE, **k), (5, 2)),
        ("enter", lambda **k: thumbwheel("S", tag="S", settings=ENTER, **k), (5, 2)),
        (
            "3 wheels",
            lambda **k: thumbwheel("S", tag="S", digits=3, settings=IN_PLACE, **k),
            (3, 2),
        ),
    ]
]


# The themes that give an object another size.
SIZE_THEMES = [PLANT_LIGHT, CLASSIC, MATERIAL_LIGHT]


def test_the_other_themes_have_the_frame_and_the_fonts_of_one_of_them() -> None:
    for theme in THEMES:
        if theme not in SIZE_THEMES:
            sized = [f.name for f in fields(theme) if f.type not in ("Colors", "Colors | None")]
            assert "frame" in sized and "value_font" in sized
            sized.remove("border")  # The color of a line.
            same = MATERIAL_LIGHT if theme is MATERIAL_DARK else PLANT_LIGHT
            assert all(getattr(theme, name) == getattr(same, name) for name in sized)


@pytest.mark.parametrize("theme", SIZE_THEMES)
@pytest.mark.parametrize(("add", "parts"), PRESSED)
def test_the_standard_size_leaves_room_for_a_finger(
    add: Any, parts: tuple[int, int], theme: Any
) -> None:
    obj = built(add, theme)
    box = obj.pressed_box(obj.rect)

    assert box.width // parts[0] >= 60 and box.height // parts[1] >= 60
    # The buttons above and below the digits have two fifths of the height of the wheels, so the
    # object loses five pixels for two of theirs.
    for side, part in (("width", parts[0]), ("height", parts[1])):
        less = getattr(box, side) - 60 * part + 1
        size = getattr(obj.rect, side) - less * (3 if part == 2 and side == "height" else 1)
        errors, found = report(partial(built, partial(add, **{side: size}), theme))
        # A thumbwheel without buttons of its own is then also too narrow for its digits.
        cut = isinstance(obj, Thumbwheel) and parts == (1, 1) and side == "width"
        assert ["cut off the sides of its digits" in error for error in errors] == [True] * cut
        assert re.search("and what it shows leave .* pixels to press", " ".join(found))


@pytest.mark.parametrize("theme", SIZE_THEMES)
@pytest.mark.parametrize("input_type", SliderInput)
@pytest.mark.parametrize("style", SliderStyle)
@pytest.mark.parametrize("label", ["S", "S\nT"])
def test_a_slider_has_a_standard_size(label: str, style: Any, input_type: Any, theme: Any) -> None:
    settings = {"input_type": input_type, "look": style}

    def add(**size: Any) -> None:
        slider(label, tag="S", limits=(-32768, 32767), settings=settings, **size)

    obj = built(add, theme)
    assert obj.room_problem(obj.rect, None) is None
    # C-more keeps the thickness of the track, and the track needs a length to drag the handle.
    for size in ({"width": 80}, {"height": 100}):
        with pytest.raises(
            LayoutError, match="slider.*leave .* for the track, and at least .* are needed"
        ):
            built(partial(add, **size), theme)


SHAPES: list[Any] = [
    *(pytest.param(bar, {"look": style}, id=f"bar {style.name}") for style in BarStyle),
    *(pytest.param(slider, {"look": s}, id=f"slider {s.name}") for s in SliderStyle),
    pytest.param(gauge, {}, id="gauge"),
    pytest.param(gauge, {"sweep": 360, "start_angle": 0}, id="round gauge"),
]


@pytest.mark.parametrize("theme", SIZE_THEMES)
@pytest.mark.parametrize(("function", "settings"), SHAPES)
@pytest.mark.parametrize("label", ["S", "S\nT"])
@pytest.mark.parametrize("limits", [(0, 100), (-32768, 32767)])
def test_the_standard_size_leaves_room_for_the_scale(
    function: Any, settings: dict[str, Any], label: str, limits: Any, theme: Any
) -> None:
    obj = built(lambda: function(label, tag="S", limits=limits, settings=settings), theme)

    assert obj.room_problem(obj.rect, None) is None


# In C-more's simulator, no part of a gauge with its least size covered another.
@pytest.mark.parametrize(("function", "least"), [(slider, 113), (bar, 106), (gauge, 115)])
def test_objects_with_a_scale_grow_in_a_row_that_is_high_enough(function: Any, least: int) -> None:
    def add(height: int, **size: int) -> None:
        with Panel(PANEL_7IN), Screen(1, "Test"), row(height=height):
            for n in range(3):
                function(f"S{n}", tag="S", limits=(0, 100), **size)

    assert report(partial(add, least, grow=1)) == ((), ())
    # With their standard size they are too wide for the row. They keep it, and can be read.
    errors, found = report(partial(add, least))
    assert errors == () and "the row needs" in found[0]
    # The numbers of a scale that is too low cover each other, so that is an error.
    with pytest.raises(LayoutError, match=rf"Make it at least \d+ x {least} pixels"):
        add(least - 1, grow=1)


def _least(function: Any, settings: dict[str, Any], theme: Any, **size: int) -> tuple[int, int]:
    """Return the size that the error of an object of *size* asks for."""
    with pytest.raises(LayoutError) as caught:
        built(lambda: function("S", tag="S", limits=(0, 1800), settings=settings, **size), theme)
    found = re.search(r"Make it at least (\d+) x (\d+) pixels", str(caught.value))
    assert found, str(caught.value)
    return int(found[1]), int(found[2])


@pytest.mark.parametrize("theme", SIZE_THEMES)
@pytest.mark.parametrize(("function", "settings"), SHAPES)
def test_an_error_about_the_size_names_the_least_one(
    function: Any, settings: dict[str, Any], theme: Any
) -> None:
    def add(width: int, height: int) -> None:
        function("S", tag="S", limits=(0, 1800), settings=settings, width=width, height=height)

    width, height = _least(function, settings, theme, width=40, height=40)
    obj = built(lambda: add(width, height), theme)
    parts = obj._rooms(obj.rect.width, obj.rect.height, T.BCD_INT_16)
    assert all(min(part.left) >= 20 for part in parts)
    assert _least(function, settings, theme, width=width - 1, height=height) == (width, height)
    assert _least(function, settings, theme, width=width, height=height - 1) == (width, height)


def test_an_error_about_the_size_names_the_settings_that_help() -> None:
    def message(**size: Any) -> str:
        with pytest.raises(LayoutError) as caught:
            built(lambda: bar("Level, %", tag="S", limits=(0, 100), **size))
        return str(caught.value)

    shown = "or set display.shown to False."
    assert "leave 260 x 0 pixels for the bar" in message(height=80)
    assert message(height=80).endswith(shown)
    built(
        lambda: bar(
            "Level, %", tag="S", limits=(0, 100), height=80, settings={"display.shown": False}
        )
    )
    # Neither the digits nor the numbers of the scale take any of the width.
    assert message(width=60).endswith("pixels.")
    assert "set display.shown and divisions.tick_numbers to False" in message(height=64)


def _size_error(obj: Any, data_type: TagDataType) -> str | None:
    """Return what `write_ea9` says about the size of *obj* with a tag of *data_type*, or None."""
    problems = [*obj.problems(_project(data_type, "S"))]
    assert len(problems) <= 1
    assert all(" pixels, and its tag 'S' is of the type " in problem for problem in problems)
    return problems[0] if problems else None


def _accepted(add: Any, data_type: TagDataType, theme: Any) -> tuple[Any, int, int]:
    """Return the object of *add* at the least size that pycmore accepts, and that size."""
    width = height = 60
    while True:
        try:
            obj = built(partial(add, width=width, height=height), theme)
            message = _size_error(obj, data_type)
        except LayoutError as error:
            message = str(error)
        if message is None:
            return obj, width, height
        found = re.search(r"at least (\d+) x (\d+) pixels", message)
        assert found, message
        assert (int(found[1]), int(found[2])) != (width, height)
        width, height = int(found[1]), int(found[2])


def _drawn_texts(picture: str) -> list[tuple[str, float, float, float, float]]:
    """Return each text of a preview without a label, with its left, top, right and bottom."""
    found = []
    pattern = r'<text x="([-\d.]+)" y="([-\d.]+)" .*?font-size="(\d+)".*?textLength="([\d.]+)"[^>]*>([^<]+)<'
    for x, y, size, length, text in re.findall(pattern, picture):
        middle, base, half = float(x), float(y), float(length) / 2
        found.append((text, middle - half, base - 0.72 * int(size), middle + half, base))
    return found


# The middle of each range is a number with the most digits and the sign, if the type has one. The
# preview shows that number.
LONG = [
    (T.SIGNED_INT_16, (-32768, -32766)),
    (T.UNSIGNED_INT_16, (65530, 65534)),
    (T.BCD_INT_16, (9990, 9998)),
    (T.SIGNED_INT_32, (-2147483648, -2147483646)),
    (T.UNSIGNED_INT_32, (4294967290, 4294967294)),
]


# The shortest number, the longest one, and one between them with the other frame. The wide numbers without a sign
# are the first to touch in a horizontal scale.
@pytest.mark.parametrize(
    ("data_type", "limits", "theme"),
    [
        (*LONG[2], PLANT_LIGHT),
        (*LONG[3], PLANT_LIGHT),
        (*LONG[1], PLANT_LIGHT),
        (*LONG[0], CLASSIC),
    ],
    ids=["short", "long", "wide", "classic"],
)
@pytest.mark.parametrize(("function", "settings"), SHAPES)
def test_no_part_covers_another_at_the_least_size(
    function: Any, settings: dict[str, Any], data_type: Any, limits: Any, theme: Any
) -> None:
    add = partial(function, "", tag="S", limits=limits, settings=settings)
    obj, width, height = _accepted(add, data_type, theme)
    fitted = obj.fitted(_project(data_type, "S"))
    texts = _drawn_texts(_svg(fitted))
    # The digits have a larger font than the numbers next to the divisions.
    digits = max(texts, key=lambda text: text[4] - text[2])
    assert digits[0].strip() == str(sum(limits) // 2)
    numbers = [text for text in texts if text is not digits]

    assert len(numbers) >= 2
    for n, (_, left, top, right, bottom) in enumerate(texts):
        for _, *other in texts[n + 1 :]:
            apart = left >= other[2] or right <= other[0] or top >= other[3] or bottom <= other[1]
            assert apart, (texts[n], other)
    _, left, top, right, bottom = digits
    if fitted.straight(fitted._inside(Canvas(), fitted.rect)) is None:
        # Each corner of the digits is inside the hole of the ring, or inside the arc of the gauge.
        ring = [
            [tuple(map(float, point.split(","))) for point in points.split()]
            for points in re.findall(r'<polygon points="([^"]+)" fill="', _svg(fitted))
        ]
        dial = fitted._ring(obj._inside(Canvas(), obj.rect)) if function is bar else None
        dial = dial or fitted._arc(obj._inside(Canvas(), obj.rect))
        arcs = [points for points in ring if len(points) > 12]
        inner = min(math.dist(point, (dial.x, dial.y)) for points in arcs for point in points)
        assert inner >= 15
        for x in (left, right):
            for y in (top, bottom):
                assert math.dist((x, y), (dial.x, dial.y)) <= inner + 0.5
    # One pixel less is refused.
    for size in ({"width": width - 1, "height": height}, {"width": width, "height": height - 1}):
        try:
            assert _size_error(built(partial(add, **size), theme), data_type)
        except LayoutError as error:
            assert " pixels for the " in str(error)


@pytest.mark.parametrize("theme", SIZE_THEMES)
@pytest.mark.parametrize("data_type", [T.SIGNED_INT_16, T.UNSIGNED_INT_16, T.BCD_INT_16])
def test_a_gauge_of_240_x_200_shows_its_digits_for_a_tag_with_16_bits(
    data_type: Any, theme: Any
) -> None:
    obj = built(lambda: gauge("G", tag="S", limits=(0, 1800), width=240, height=200), theme)

    assert obj.display.shown and _size_error(obj, data_type) is None


@pytest.mark.parametrize("theme", SIZE_THEMES)
@pytest.mark.parametrize(("function", "settings"), SHAPES)
def test_the_standard_size_fits_the_digits_of_each_type(
    function: Any, settings: dict[str, Any], theme: Any
) -> None:
    obj = built(lambda: function("S", tag="S", limits=(0, 1800), settings=settings), theme)

    for data_type in (kind for kind, _ in LONG):
        assert _size_error(obj, data_type) is None
    assert _size_error(obj, T.FLOATING_PT_32) is None


@pytest.mark.parametrize("theme", [PLANT_LIGHT, CLASSIC])
@pytest.mark.parametrize("data_type", [*(kind for kind, _ in LONG), T.FLOATING_PT_32])
@pytest.mark.parametrize("settings", [{}, {"sweep": 360, "start_angle": 0}])
def test_the_digits_leave_the_tip_of_the_needle_free_over_the_whole_range(
    settings: dict[str, Any], data_type: TagDataType, theme: Any
) -> None:
    add = partial(gauge, "G", tag="S", limits=(0, 100), settings=settings)
    obj, _, _ = _accepted(add, data_type, theme)
    obj = obj.fitted(_project(data_type, "S"))
    dial = obj._arc(obj._inside(Canvas(), obj.rect))
    widest = obj.widest(data_type)
    right, bottom = widest.box[0] / 2, 12
    top = bottom + widest.box[1]
    # The preview draws the needle at the middle of the range.
    found = re.search(r'<polygon points="([-\d.]+),([-\d.]+) [^ ]+ [^ ]+" fill', _svg(obj))
    assert found
    length = math.dist((float(found[1]), float(found[2])), (dial.x, dial.y))

    for n in range(1001):
        x, y = dial.point(n / 1000, 1)
        across, up = abs(x - dial.x), dial.y - y
        # The needle leaves the digits at their side or at their top.
        leaves = min(
            right / across if across > 1e-9 else math.inf, top / up if up > 1e-9 else math.inf
        )
        hidden = leaves if leaves * up > bottom else 0
        assert length - hidden >= 7.9


@pytest.mark.parametrize("function", [bar, slider])
@pytest.mark.parametrize("size", [10, 24, 32])
def test_the_lowest_number_of_an_upright_scale_stays_above_the_digits(
    function: Any, size: int
) -> None:
    settings = {"look": BarStyle.UP, "divisions.font": Font("Arial", size)}
    add = partial(function, "S", tag="S", limits=(0, 100), settings=settings)
    obj = built(partial(add, width=240, height=320))

    track = obj.straight(obj._inside(Canvas(), obj.rect))
    assert track.digits is not None
    assert max(number.box.bottom for number in track.numbers) <= track.digits.y


def test_an_error_about_the_size_gives_the_right_reason() -> None:
    def message(**arguments: Any) -> str:
        with pytest.raises(LayoutError) as caught:
            built(partial(bar, "S", tag="S", limits=(0, 100), **arguments))
        return str(caught.value)

    # The bar is long enough for its numbers, and too thin.
    assert "at least 100 x 20 are needed. Make it" in message(width=240, height=100)
    assert "are needed so that the numbers next to" in message(width=120, height=160)
    # No size alone makes a hole in a full ring.
    settings = {"look": BarStyle.CIRCLE_1, "bar_width": 100}
    text = message(width=200, height=80, settings=settings)
    assert text.endswith("in its hole. Set bar_width to 25 and make it larger.")


def test_write_ea9_checks_the_size_with_the_type_of_the_tag() -> None:
    zones = {"warning": (60, 80), "danger": (80, 100)}
    small = partial(gauge, "G", tag="S", limits=(0, 100), zones=zones)
    with pytest.raises(LayoutError, match="so that 4 digits fit inside it. Make it at least"):
        built(partial(small, width=240, height=100))

    obj = built(partial(small, width=184, height=160))
    assert _size_error(obj, T.BCD_INT_16) is None
    message = _size_error(obj, T.SIGNED_INT_32)
    assert message and "so that 10 digits and a minus sign fit inside it" in message
    # An object that you build from the dataclasses can have any size.
    assert _size_error(replace(obj, given=None), T.SIGNED_INT_32) is None


@pytest.mark.parametrize(
    ("function", "settings", "size"),
    [
        (gauge, {}, {"width": 160, "height": 160}),
        (gauge, {"display.fractional_digits": 1}, {"width": 160, "height": 160}),
        (gauge, {"display.font": Font("Arial", 20), "divisions.major": 5}, {"width": 220}),
        (bar, {"look": BarStyle.CIRCLE_1, "bar_width": 60}, {"width": 288}),
        (bar, {"look": BarStyle.CIRCLE_1, "display.total_digits": 10}, {"width": 170}),
        (bar, {"look": BarStyle.UP}, {"width": 110}),
        (slider, {"look": SliderStyle.UP}, {"width": 110}),
        (bar, {"divisions.major": 20}, {"width": 320}),
        (bar, {"look": BarStyle.CIRCLE_1, "bar_width": 2}, {"width": 288}),
    ],
)
def test_each_change_that_an_error_about_the_size_names_is_enough(
    function: Any, settings: dict[str, Any], size: dict[str, int]
) -> None:
    def message(settings: dict[str, Any], size: dict[str, int]) -> str | None:
        add = partial(function, "S", tag="S", limits=(0, 2000000), settings=settings, **size)
        try:
            return _size_error(built(add), T.UNSIGNED_INT_32)
        except LayoutError as error:
            return str(error)

    def answer(settings: dict[str, Any], size: dict[str, int]) -> str | None:
        """Return the message after the changes of size that the layout asks for."""
        for _ in range(3):
            if (text := message(settings, size)) is None:
                return None
            found = re.search(r"at least (\d+) x (\d+) pixels", text)
            if found:
                size = {"width": int(found[1]), "height": int(found[2])}
        return message(settings, size)

    text = message(settings, size)
    assert text is not None
    if "Make it at least" in text:
        assert answer(settings, size) is None
    # The error of the layout ends with the way to change the size, and then the settings.
    ways = re.findall(r"((?:leave out [^,]+ and )?set [^,]+ to \w+)", text, re.IGNORECASE)
    assert ways
    for way in ways:
        new = dict(settings)
        out, _, put = way.lower().rpartition("set ")
        for path in re.findall(r"[a-z_]+\.[a-z_]+", out):
            del new[path]
        paths, _, value = put.rpartition(" to ")
        for path in paths.split(" and "):
            new[path] = False if value == "false" else int(value)
        left = message(new, size)
        # The layout does not know the type, so `write_ea9` can still ask for more.
        assert left is None or "its tag" not in text, (way, left)
        assert left is None or "has no effect" not in left


def test_an_error_about_the_digits_says_what_to_leave_out() -> None:
    settings = {"display.fractional_digits": 0}
    obj = built(lambda: gauge("G", tag="S", limits=(0, 5), settings=settings))

    (problem,) = obj.problems(_project(T.FLOATING_PT_32, "S"))
    way = "leave out display.fractional_digits and set display.shown to False"
    assert way in problem
    hidden = {"display.shown": False}
    built(lambda: gauge("G", tag="S", limits=(0, 5), settings=hidden))
    with pytest.raises(LayoutError, match="no effect, because display.shown is not on"):
        built(lambda: gauge("G", tag="S", limits=(0, 5), settings=settings | hidden))


def test_the_preview_draws_an_arc_at_the_place_of_c_more() -> None:
    # Measured in pictures of C-more 9.03, at 240 x 200 pixels: the radius of the arc, and the edges
    # of the digits from the top of the object. The labels had Arial 11.
    fonts = {"label_font": Font("Arial", 11), "smallest_label": 11}
    for theme, kind, limits, radius, edges in (
        (PLANT_LIGHT, T.UNSIGNED_INT_32, (0, 200), 91.5, (143, 173)),
        (PLANT_LIGHT, T.FLOATING_PT_32, (0, 10), 88.3, (143, 173)),
        (CLASSIC, T.UNSIGNED_INT_16, (0, 200), 75, (126, 156)),
    ):
        theme = replace(theme, **fonts)
        obj = built(partial(gauge, "G", tag="S", limits=limits, width=240, height=200), theme)
        obj = obj.fitted(_project(kind, "S"))
        dial = obj._arc(obj._inside(Canvas(), obj.rect))
        assert dial.radius == pytest.approx(radius, abs=1.5)
        digits = obj.digits_box(Rect(0, 0, 240, 200), round(dial.y) - 12)
        assert (digits.y - obj.rect.y, digits.bottom - obj.rect.y) == pytest.approx(edges, abs=1)
    ring = partial(bar, "R", tag="S", limits=(0, 100), width=240, height=200)
    theme = replace(PLANT_LIGHT, **fonts)
    obj = built(partial(ring, settings={"look": BarStyle.CIRCLE_1}), theme)
    dial = obj._ring(obj._inside(Canvas(), obj.rect))
    assert dial.radius == pytest.approx(60, abs=1)


@pytest.mark.parametrize(
    ("size", "angles", "font", "up", "radius"),
    [
        ((118, 132), (270, 180), 12, 19, 28),
        ((236, 128), (270, 180), None, 11, 91),
        ((236, 128), (270, 180), 18, 27, 49),
        ((440, 260), (270, 180), 12, 19, 185),
        ((158, 132), (255, 210), None, 31, 74),
        ((158, 132), (240, 240), None, 49, 57),
        ((158, 132), (270, 210), None, 49, 57),
        ((158, 132), (225, 270), None, 55, 41),
        ((158, 132), (0, 360), None, 55, 50),
        ((158, 132), (90, 180), None, 55, 41),
        ((440, 260), (225, 270), 12, 119, 92),
        ((170, 262), (225, 270), None, 95, 78),
        ((236, 200), (260, 200), 12, 34, 85),
    ],
)
def test_the_preview_draws_a_gauge_at_the_size_of_c_more(
    size: tuple[int, int], angles: tuple[int, int], font: int | None, up: int, radius: int
) -> None:
    """*up* is how far the center is above the lower edge, in pictures of C-more's simulator."""
    settings: dict[str, Any] = {
        "start_angle": angles[0],
        "sweep": angles[1],
        "display.shown": False,
        "divisions.tick_numbers": font is not None,
        "divisions.font": Font("Arial", font or 12),
    }
    at = (0, 0, *size)
    obj = built(lambda: gauge("G", tag="S", limits=(0, 100), at=at, settings=settings))
    dial = obj._arc(obj._inside(Canvas(), obj.rect))
    assert (obj.rect.bottom - dial.y, dial.radius) == pytest.approx((up, radius), abs=4)


def test_the_look_of_a_gauge_decides_where_its_center_is() -> None:
    """C-more's simulator had the center of the looks 2 to 4 and 6 to 8 in the middle of the gauge."""

    def center(look: GaugeStyle) -> float:
        obj = built(
            lambda: gauge(
                "", tag="S", limits=(0, 100), at=(0, 0, 200, 200), settings={"look": look}
            )
        )
        assert "Not shown" not in _svg(obj)
        return obj._arc(obj._inside(Canvas(), obj.rect)).y

    low = {GaugeStyle.STYLE_1, GaugeStyle.STYLE_5}
    assert {look for look in GaugeStyle if center(look) > 150} == low
    assert {center(look) for look in GaugeStyle if look not in low} == {100}


@pytest.mark.parametrize("frame", ["none", "simple", "raised", "double"])
def test_an_up_down_has_two_gray_buttons(frame: str) -> None:
    """C-more's simulator drew a frame around each of them."""
    picture = _svg(built(lambda: up_down("S", tag="S", step=1, settings={"frame": frame})))
    gray = re.findall(rf'<rect [^>]*width="(\d+)"[^>]*fill="{hex_color(12)}"', picture)
    assert len(gray) >= 2 and gray[-1] == gray[-2]
    assert picture.count("<polygon") >= 2


def test_the_preview_draws_the_digits_over_the_needle() -> None:
    picture = _svg(built(lambda: gauge("G", tag="S", limits=(0, 200))))

    # C-more hides the needle behind the digits.
    assert picture.rindex(">100</text>") > picture.index("<circle") > picture.rindex("<line")


def test_the_error_about_the_buttons_of_a_slider_names_the_least_width() -> None:
    settings = {"input_type": SliderInput.ON_DEMAND}
    width, height = _least(slider, settings, PLANT_LIGHT, width=130)

    assert width > 130
    built(
        lambda: slider(
            "S", tag="S", limits=(0, 1800), settings=settings, width=width, height=height
        )
    )


@pytest.mark.parametrize("function", [slider, bar])
def test_the_preview_marks_numbers_that_reach_outside_the_object(function: Any) -> None:
    note = "The numbers next to the divisions reach outside the object."

    def picture(limits: Any, **settings: Any) -> str:
        add = partial(function, "S", tag="S", limits=limits, width=400, settings=settings)
        return _svg(built(add))

    # A wider object does not help, because C-more leaves the same space next to a wider track.
    long = (0, 4000000000)
    assert note in picture(long) and note in picture(long, look="left")
    assert "stroke-dasharray" in picture(long)
    assert note not in picture((0, 1800)) and note not in picture((0, 1800), look="left")
    assert note not in picture(long, look="up")
    assert note not in picture(long, **{"divisions.tick_numbers": False})


def test_the_preview_draws_a_slider_at_the_sizes_of_c_more() -> None:
    def add(width: int, height: int) -> None:
        settings = {"input_type": SliderInput.ON_DEMAND}
        slider("S", tag="S", limits=(0, 100), settings=settings, width=width, height=height)

    # Measured in pictures of C-more 9.03, at 160 x 120 to 400 x 160 pixels.
    for width, height in ((200, 160), (400, 200), (300, 300)):
        obj = built(partial(add, width=width, height=height + 48))
        picture = _svg(obj)

        assert re.search(r'width="20" height="26" fill="#404040"', picture)
        assert re.search(r'width="60" height="30"', picture)
        assert "Enter" in _texts(obj) and "Cancel" in _texts(obj)


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize(("add", "parts"), PRESSED)
def test_a_group_changes_the_colors_and_not_the_room_for_a_finger(
    add: Any, parts: tuple[int, int], theme: Any
) -> None:
    def grouped() -> None:
        with group("Pump"):
            add()

    alone = built(add, theme)
    # A group with the highest of these objects needs more than 480 pixels.
    with Panel(PanelSize(800, 600), theme) as hmi:
        with Screen(1, "Test", title_bar=False):
            grouped()
    obj = hmi.screens[0].objects[-1]

    assert isinstance(obj, StyledObject)
    size, before = obj.pressed_box(obj.rect), alone.pressed_box(alone.rect)
    assert (size.width, size.height) == (before.width, before.height)
    assert get_field(obj, "label.back_color") == theme.panel.back


def test_a_thumbwheel_in_octal_has_room_for_its_six_wheels() -> None:
    settings = {"object_style": ThumbwheelStyle.DIRECT, "data_type": NumberFormat.OCTAL}
    obj = built(lambda: thumbwheel("S", tag="S", settings=settings), CLASSIC)

    fitted = obj.fitted(_project(T.UNSIGNED_INT_16, "S"))
    assert fitted.wheels == 6
    assert fitted.pressed_box(fitted.rect).width // 6 >= 60
    assert _svg(obj) == _svg(fitted)


def test_the_wheels_in_settings_decide_the_size_as_digits_do() -> None:
    def add(settings: dict[str, Any], **more: Any) -> Any:
        settings = {"object_style": ThumbwheelStyle.DIRECT} | settings
        return built(lambda: thumbwheel("S", tag="S", settings=settings, **more))

    assert add({"wheels": 3}) == add({}, digits=3)
    assert add({"wheels": 3}, width=240).wheels == 3
    assert add({"wheels": None}).rect == add({}).rect
    with pytest.raises(LayoutError, match="wheels"):
        add({"wheels": 7})


FORMAT = {name: {"data_type": NumberFormat[name]} for name in ("UNSIGNED", "OCTAL", "HEX", "BCD")}


@pytest.mark.parametrize(
    ("kind", "digits", "settings", "most", "top"),
    [
        (T.UNSIGNED_INT_16, 4, {}, 5, "9999"),
        (T.UNSIGNED_INT_16, None, {"wheels": 4}, 5, "9999"),
        (T.UNSIGNED_INT_16, 3, FORMAT["UNSIGNED"], 5, "999"),
        (T.UNSIGNED_INT_16, 3, FORMAT["OCTAL"], 6, "777 in octal"),
        (T.UNSIGNED_INT_16, 3, FORMAT["HEX"], 4, "FFF in hexadecimal"),
        (T.BCD_INT_16, 3, {}, 4, "999"),
        (T.BCD_INT_16, 3, FORMAT["BCD"], 4, "999"),
        (T.UNSIGNED_INT_16, 5, {}, None, ""),
        (T.UNSIGNED_INT_16, None, {}, None, ""),
        (T.UNSIGNED_INT_16, 6, FORMAT["OCTAL"], None, ""),
        (T.UNSIGNED_INT_16, 4, FORMAT["HEX"], None, ""),
        (T.BCD_INT_16, 4, {}, None, ""),
    ],
)
def test_fewer_wheels_than_the_tag_has_digits_is_a_warning(
    kind: T, digits: int | None, settings: dict[str, Any], most: int | None, top: str
) -> None:
    def build(digits: int | None, settings: dict[str, Any]) -> Callable[[], None]:
        def fill() -> None:
            with Panel(PANEL_7IN, tags=[Tag("Batch", kind)]), Screen(1, "Main"):
                thumbwheel("Batch", tag="Batch", digits=digits, settings=settings)

        return fill

    errors, found = report(build(digits, settings))
    assert errors == ()
    if most is None:
        assert found == ()
        return
    (said,) = found
    assert (
        f"shows {digits or settings['wheels']} of the {most} digits that its tag can have." in said
    )
    assert f"Above {top}, the operator sees" in said and said.endswith(f"above {top}.")
    # What the warning asks for is possible, and ends the warning.
    if digits is None:
        assert f'Pass "wheels": {most} in settings, or' in said
        assert report(build(None, settings | {"wheels": most})) == ((), ())
    else:
        assert f"Pass digits={most}, or" in said
        assert report(build(most, settings)) == ((), ())


@pytest.mark.parametrize("options", [{"digits": 4}, {"settings": {"wheels": 4}}])
def test_the_write_warns_about_the_wheels_if_the_call_did_not_know_the_tag(
    options: dict[str, Any],
) -> None:
    def said(tag: Any, written: Tag) -> tuple[list[str], list[str]]:
        """Return the warnings of the call and those of the write."""
        with warnings.catch_warnings(record=True) as in_call:
            warnings.simplefilter("always")
            obj = built(lambda: thumbwheel("Batch", tag=tag, **options))
        contents = ProjectContents({"Batch": written}, {1})
        in_write = project._object_warnings(objects.Screen(1, "Main", (obj,)), contents)  # noqa: SLF001
        return whole_texts(in_call), [each.text for each in in_write]

    word, bcd = Tag("Batch", T.UNSIGNED_INT_16), Tag("Batch", T.BCD_INT_16)
    more = "digits=5" if "digits" in options else '"wheels": 5 in settings'

    (known,), nothing = said(word, word)
    assert nothing == [] and f"Pass {more}, or" in known
    nothing, (late,) = said("Batch", word)
    assert nothing == [] and late.startswith("Screen 1 'Main', Thumbwheel ")
    assert late.partition(" shows 4")[2] == known.partition(" shows 4")[2] != ""
    assert said("Batch", bcd) == said(bcd, bcd) == ([], [])


def test_the_preview_says_that_the_tag_decides_the_number_of_wheels() -> None:
    note = "For BCD_int_16, C-more shows 4."
    obj = built(lambda: thumbwheel("S", tag="S"))

    assert note in _svg(obj)
    # The preview does not know the tag, so an outline would be on every thumbwheel.
    assert "stroke-dasharray" not in _svg(obj)
    for kind in (T.UNSIGNED_INT_16, T.BCD_INT_16):
        assert note not in _svg(obj.fitted(_project(kind, "S")))
    assert note not in _svg(built(lambda: thumbwheel("S", tag="S", digits=4)))


def test_the_size_of_a_slider_fits_each_type_of_tag() -> None:
    # The numbers next to the divisions are 0 to 7, or 0.0 to 7.0 for a Floating_PT_32 tag.
    def add(width: int) -> None:
        settings = {"look": SliderStyle.UP, "display.shown": False}
        slider("S", tag="S", limits=(0, 7), width=width, height=320, settings=settings)

    def fits(width: int) -> bool:
        try:
            built(lambda: add(width))
        except LayoutError:
            return False
        return True

    least = next(width for width in range(40, 200) if fits(width))
    obj = built(lambda: add(least))
    for kind in (T.SIGNED_INT_16, T.FLOATING_PT_32):
        assert obj.fitted(_project(kind, "S")).room_problem(obj.rect, None) is None


def test_the_preview_takes_a_tag_with_whole_limits_for_whole_numbers() -> None:
    for cls in (Slider, BarMeter, AnalogMeter):
        picture = _svg(_scale(cls, 0, 7))
        assert "3.50" not in picture
        assert "3" in _texts(_scale(cls, 0, 7))
        assert "20.2" not in _svg(_scale(cls, 0, 101))
        assert ">0.75</text>" in _svg(_scale(cls, 0, 1.5))


def test_zones_of_one_role_that_touch_are_one_part() -> None:
    fifths = tuple((n, n + 20) for n in range(0, 100, 20))
    split = built(lambda: gauge("G", tag="G", limits=(0, 200), zones={"warning": fifths}))
    joined = built(lambda: gauge("G", tag="G", limits=(0, 200), zones={"warning": (0, 100)}))

    assert split == joined


# ---------------------------------------------------------------------------
# The preview


def _svg(obj: Any) -> str:
    return to_svg(objects.Screen(1, "Test", (obj,)), PANEL_7IN)


def _texts(obj: Any) -> list[str]:
    """Return the texts that the preview draws, without the spaces around them."""
    return [text.strip() for text in re.findall(r">([^<>]*)</text>", _svg(obj))]


@pytest.mark.parametrize("style", BarStyle)
def test_the_preview_draws_each_shape_of_a_bar(style: BarStyle) -> None:
    obj = _scale(BarMeter, 0, 200, object_style=style, bar_color=33, track_color=99)

    picture = _svg(obj)
    assert "Not shown" not in picture
    for color in (33, 99):
        assert hex_color(color) in picture
    # The number in the middle of the range, and the numbers at its ends. A ring starts where it
    # ends, so it shows only the lowest one there.
    for text in ("100", "0", "200")[: 3 if style <= BarStyle.LEFT else 2]:
        assert f">{text}</text>" in picture


def test_the_preview_draws_the_zones_of_a_gauge() -> None:
    zones = {"warning": (150, 180), "danger": (180, 200)}
    plain = _svg(built(lambda: gauge("G", tag="G", limits=(0, 200))))
    colored = _svg(built(lambda: gauge("G", tag="G", limits=(0, 200), zones=zones)))

    for color in ("#f7f300", "#c60000"):
        assert color not in plain
        assert color in colored


def test_the_preview_marks_what_it_does_not_draw() -> None:
    assert "Not shown: track_blink." in _svg(_scale(Slider, 0, 10, track_blink=True))


def test_the_preview_draws_the_buttons_of_a_thumbwheel() -> None:
    obj = built(lambda: thumbwheel("S", tag="S", settings=ENTER))

    assert "Enter" in _texts(obj) and "Cancel" in _texts(obj)
    assert "Enter" not in _texts(replace(obj, object_style=ThumbwheelStyle.DIRECT))
    # C-more draws them 60 x 30 pixels at most.
    assert 'width="60" height="30"' in _svg(obj)


def test_the_preview_draws_the_movement_of_a_gauge() -> None:
    both = [_scale(AnalogMeter, 0, 10, movement=movement) for movement in Movement]
    first, second = map(_svg, both)
    assert first != second
    assert sorted(_texts(both[0])) == sorted(_texts(both[1]))


def test_the_preview_starts_a_ring_where_c_more_does() -> None:
    # In C-more 9.03, `CIRCLE_1` starts at the top and `CIRCLE_3` at the bottom.
    project = _project(T.SIGNED_INT_16, "S")
    heights = {}
    for style in tuple(BarStyle)[4:]:
        obj = _scale(BarMeter, 0, 100, object_style=style)
        obj = replace(obj, rect=replace(RECT, height=200))
        found = re.findall(r'<text[^>]* y="([\d.]+)"[^>]*>0</text>', _svg(obj.fitted(project)))
        heights[style.name] = float(found[0]) > RECT.y + 100
    assert heights == {"CIRCLE_1": False, "CIRCLE_2": False, "CIRCLE_3": True, "CIRCLE_4": True}


def test_c_more_ignores_the_colors_of_an_up_down_with_two_buttons() -> None:
    settings = {"content.back_color": 24}
    with pytest.raises(LayoutError, match="no effect, because C-more draws two buttons with black"):
        built(lambda: up_down("S", tag="S", step=1, settings=settings))
    settings["object_style"] = UpDownStyle.ONE_BUTTON
    obj = built(lambda: up_down("S", tag="S", step=1, settings=settings))
    assert get_field(obj, "content.back_color") == 24
    # C-more uses this one with two buttons too.
    built(lambda: up_down("S", tag="S", step=1, settings={"content.back_effect": "mixed_2"}))


@pytest.mark.parametrize("theme", [PLANT_LIGHT, PLANT_DARK, CLASSIC])
def test_the_preview_draws_the_direction_of_a_slider(theme: Any) -> None:
    pictures = {
        style: _svg(theme.style(_scale(Slider, 0, 100, object_style=style), "setpoint"))
        for style in SliderStyle
    }
    assert len(set(pictures.values())) == 4


def test_a_band_without_a_flag_is_on() -> None:
    # C-more shows it, so the gauge has the problems and the picture of a band that is on.
    project = _project(T.SIGNED_INT_16, "S")
    (problem,) = _scale(AnalogMeter, 0, 100, low=Band()).problems(project)
    assert "low.value is None" in problem
    on, unset = (_scale(AnalogMeter, 0, 100, low=Band(flag, 24, value=20)) for flag in (True, None))
    assert _svg(on) == _svg(unset)


def test_the_thumbwheel_is_a_popup_unless_the_caller_says_otherwise() -> None:
    # Without the setting, C-more turns the wheels in place, and each press writes to the PLC.
    popup = built(lambda: thumbwheel("S", tag="S"))
    assert popup.object_style == ThumbwheelStyle.POPUP

    in_place = built(lambda: thumbwheel("S", tag="S", settings={"object_style": None}))
    assert in_place.rect.width > popup.rect.width


def test_a_ring_has_the_angles_that_the_editor_sets() -> None:
    project = _project(T.SIGNED_INT_16, "S")
    angles = {}
    for style in BarStyle:
        obj = _scale(BarMeter, 0, 100, object_style=style).fitted(project)
        angles[style.value] = (obj.start_angle, obj.sweep)

    straight = dict.fromkeys(range(4), (None, None))
    assert angles == straight | {4: (90, 360), 5: (90, 360), 6: (270, 360), 7: (270, 360)}
    own = _scale(BarMeter, 0, 100, object_style=BarStyle.CIRCLE_1, start_angle=0, sweep=90)
    assert (own.fitted(project).start_angle, own.fitted(project).sweep) == (0, 90)
