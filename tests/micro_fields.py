"""Projects for C-more Micro in which a swap of two settings shows.

`tests/test_micro_fields.py` compares each with the fixture that EA1-PGM 4.51 saved. `PROJECTS` has the names
of the fixtures. `devtools/micro_field_fixture.py` makes them, and pictures of each screen in EA1-PGM.

Each screen has the objects of one type. The first object sets every field, and its fields have different
values, except those in `SAME_NUMBER` of `tests/test_micro_fields.py`. A flag has only one value that EA1-PGM
saves, so each other object of the screen sets one flag. EA1-PGM leaves out its defaults when it saves, so few
values are such a default. `test_no_value_is_a_default_of_ea1_pgm` lists them.

The objects lie in the left 240 pixels, the part that a picture of EA1-PGM shows.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from typing import Any

from pycmore.ea9._calls import when
from pycmore.ea9._drawings import Drawing
from pycmore.ea9._fonts import Font
from pycmore.ea9._images import Picture
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import (
    Alignment,
    ButtonAction,
    Condition,
    FillEffect,
    Justify,
    LabelAlignment,
    LabelPosition,
    ObjectStyle,
)
from pycmore.ea9.kinds._scales import DigitalDisplay, DivisionPosition, Divisions
from pycmore.ea9.kinds.buttons import IndicatorButton
from pycmore.ea9.kinds.lamps import GraphicIndicatorLight
from pycmore.ea9.kinds.messages import LookupText
from pycmore.ea9.kinds.meters import (
    AnalogMeter,
    Band,
    BandSource,
    BarMeter,
    BarStyle,
    Movement,
    NeedleStyle,
    TargetLine,
)
from pycmore.ea9.kinds.pictures import (
    BitmapButton,
    DynamicBitmap,
    Image,
    MultiStateBitmap,
    OtherValue,
    StaticBitmap,
)
from pycmore.ea9.kinds.recipe_buttons import Recipe, RecipeSource, RecipeType
from pycmore.ea9.kinds.screen_buttons import ScreenListText, ScreenListType, ScreenSelector
from pycmore.ea9.kinds.selectors import RadioButton, SelectorStyle, TriStateSwitch
from pycmore.ea9.kinds.shapes import (
    Circle,
    Line,
    LineEnds,
    LineStart,
    LineStyle,
    Rectangle,
    RectangleStyle,
)
from pycmore.ea9.kinds.strings import DynamicText, TextEntry
from pycmore.ea9.kinds.system_controls import AdjustContrast
from pycmore.ea9.kinds.trends import (
    IntervalUnit,
    LineTrendGraph,
    SampleBy,
    TrendAxis,
    TrendButtons,
)
from pycmore.ea9.kinds.up_downs import IncDecValue, NumberFormat, StepOperation, UpDownStyle
from pycmore.ea9.micro import MicroAlarm, MicroMessage
from pycmore.ea9.objects import (
    Caption,
    ChangeScreen,
    IndicatorLight,
    Label,
    NumericDisplay,
    NumericEntry,
    PushButton,
    Range,
    Screen,
    StaticText,
    StyledObject,
    ValueStyle,
    Visibility,
)
from pycmore.tags import Device, Tag, TagDataType

from .micro_candidates import micro_screen

T = TagDataType


def _click(name: str, data_type: TagDataType, address: str) -> Tag:
    return Tag(name, data_type, address, Device("click serial"))


TAGS = [
    _click("RUN BIT", T.DISCRETE, "C11"),
    _click("SET WORD", T.SIGNED_INT_16, "DS21"),
    _click("SHOWN DWORD", T.SIGNED_INT_32, "DD31"),
    _click("POINT WORD", T.UNSIGNED_INT_16, "DH41"),
    _click("SEEN WORD", T.SIGNED_INT_16, "DS51"),
]
FONTS = (
    Font("Arial", 10, bold=True),
    Font("Arial", 11, italic=True),
    Font("Arial", 12),
)


def _seen(value: float, condition: Condition = Condition.GREATER_OR_EQUAL) -> Visibility:
    return Visibility(enabled=True, tag="SEEN WORD", condition=condition, value=value)


def _on_off(cls: type[PushButton] | type[IndicatorLight], short: str, **own: Any) -> list[Any]:
    """Return the objects of *cls*, a type with a look for on and one for off."""
    full = cls(
        f"{short} Full",
        Rect(4, 4, 232, 110),
        frame=25,
        tag="RUN BIT",
        object_style=ObjectStyle.ROUND,
        on=Caption("On text", 33, 80, 17, FONTS[0], Alignment.TOP_LEFT, True),
        off=Caption("Off text", 36, 85, 19, FONTS[1], Alignment.BOTTOM_RIGHT, True),
        label=Label(
            shown=True,
            text="Label text",
            text_color=50,
            back_color=90,
            font=FONTS[2],
            alignment=LabelAlignment.RIGHT,
            position=LabelPosition.BOTTOM,
        ),
        visibility=_seen(6.0),
        description=f"{short} note",
        **own,
    )
    return [
        full,
        cls(f"{short} On", _small(0), tag="RUN BIT", on=Caption("On", text_blink=True)),
        cls(f"{short} Off", _small(1), tag="RUN BIT", off=Caption("Off", text_blink=True)),
        cls(f"{short} Label", _small(2), tag="RUN BIT", label=Label(shown=True, text="Label")),
        cls(f"{short} Seen", _small(3), tag="RUN BIT", visibility=_seen(7.0)),
    ]


def _small(number: int, columns: int = 2, top: int = 122, height: int = 64) -> Rect:
    """Return the rectangle of a small object below the first one of the screen."""
    row, column = divmod(number, columns)
    width = 240 // columns
    return Rect(4 + width * column, top + (height + 8) * row, width - 8, height)


def _number(cls: type[NumericEntry] | type[NumericDisplay], short: str, **own: Any) -> list[Any]:
    """Return the objects of *cls*, a type with a number."""
    full = cls(
        f"{short} Full",
        Rect(4, 4, 232, 90),
        frame=16,
        tag="SET WORD",
        value=ValueStyle(
            text_color=33, back_color=80, back_effect=34, font=FONTS[0], text_blink=True
        ),
        justify=Justify.LEADING_ZEROS,
        total_digits=5,
        fractional_digits=2,
        comma_separator=True,
        prefix="Pre",
        suffix="Suf",
        use_decimal_point_tag=True,
        decimal_point_tag="POINT WORD",
        label=Label(
            shown=True,
            text="Label text",
            text_color=50,
            back_color=90,
            font=FONTS[2],
            alignment=LabelAlignment.RIGHT,
            position=LabelPosition.BOTTOM,
        ),
        visibility=_seen(6.0),
        description=f"{short} note",
        **own,
    )

    def small(number: int, name: str, **values: Any) -> Any:
        rect = _small(number, columns=3, top=102, height=48)
        return cls(f"{short} {name}", rect, tag="SET WORD", **values)

    return [
        full,
        small(0, "Blink", value=ValueStyle(text_blink=True)),
        small(1, "Comma", total_digits=3, comma_separator=True),
        small(2, "Point", use_decimal_point_tag=True, decimal_point_tag="POINT WORD"),
        small(3, "Label", label=Label(shown=True, text="Label")),
        small(4, "Scale"),  # `OLDER` says what it has in the fixture.
        small(5, "Seen", visibility=_seen(7.0)),
    ]


def _scaled(plc1: float, plc2: float, display1: float, display2: float) -> dict[str, Any]:
    numbers = {"plc1": plc1, "plc2": plc2, "display1": display1, "display2": display2}
    return {"scaling.enabled": True} | {
        f"scaling.{name}": number for name, number in numbers.items()
    }


# What the objects have in `fields.mgp`, and not here. Nobody can turn scaling on in EA1-PGM, or choose a display tag.
# But an older pycmore wrote both into this project, and EA1-PGM kept them when it saved the file. `read_micro` leaves
# both out. It also returns the limit 950.5 as 950, the highest number that the operator could enter.
_SHOWN = {"use_display_tag": True, "display_tag": "SHOWN DWORD"}
OLDER: dict[str, dict[str, Any]] = {
    "NE Full": {"range.maximum": 950.5, **_SHOWN, **_scaled(12.0, 3400.0, 5.0, 670.0)},
    "NE Display": _SHOWN,
    "NE Scale": _scaled(2.0, 30.0, 4.0, 50.0),
    "ND Full": _scaled(12.0, 3400.0, 5.0, 670.0),
    "ND Scale": _scaled(2.0, 30.0, 4.0, 50.0),
}


def _entries() -> list[Any]:
    own = {
        "range": Range(enabled=True, minimum=8.0, maximum=950.0),
    }

    def small(number: int, name: str, **values: Any) -> NumericEntry:
        rect = _small(number, columns=3, top=102, height=48)
        return NumericEntry(f"NE {name}", rect, tag="SET WORD", **values)

    return [
        *_number(NumericEntry, "NE", **own),
        small(6, "Display"),  # `OLDER` says what it has in the fixture.
        small(7, "Range", range=Range(enabled=True, minimum=9.0, maximum=96.0)),
        # The limits of this entry are off.
        small(8, "Free", range=Range(maximum=97.0)),
    ]


def _screen_buttons() -> list[Any]:
    content = Caption("Go text", 33, 80, 17, FONTS[0], Alignment.TOP_LEFT, True)
    return [
        ChangeScreen(
            "SB Full",
            Rect(4, 4, 232, 110),
            frame=25,
            screen=3,
            content=content,
            visibility=_seen(6.0),
            description="SB note",
        ),
        ChangeScreen("SB Blink", _small(0), screen=4, content=Caption("Go", text_blink=True)),
        ChangeScreen("SB Seen", _small(1), screen=5, visibility=_seen(7.0)),
    ]


def _texts() -> list[Any]:
    content = Caption("Static text", 33, 80, 17, FONTS[0], Alignment.TOP_LEFT)
    return [
        StaticText(
            "ST Full",
            Rect(4, 4, 232, 110),
            frame=25,
            content=content,
            visibility=_seen(6.0),
            description="ST note",
        ),
    ]


def _shapes() -> list[Any]:
    return [
        Rectangle(
            "BX Full",
            Rect(4, 4, 112, 80),
            line_width=3,
            line_color=33,
            object_style=RectangleStyle.ROUNDED,
            corner=14.0,
            on_color=80,
            visibility=_seen(6.0),
            description="BX note",
        ),
        Rectangle(
            "BX Sides",
            Rect(124, 4, 112, 80),
            object_style=RectangleStyle.POLYGON,
            sides=6,
            on_color=82,
        ),
        Rectangle("BX Empty", Rect(4, 92, 112, 60), line_color=36, fill=False),
        Circle(
            "CI Full",
            Rect(124, 92, 112, 60),
            ellipse=True,
            line_width=4,
            line_color=50,
            on_color=85,
            visibility=_seen(7.0),
            description="CI note",
        ),
        Circle("CI Empty", Rect(4, 160, 60, 60), line_color=53, fill=False),
        Circle("CI Seen", Rect(124, 160, 112, 50), on_color=88, visibility=_seen(9.0)),
        Line(
            "LN Full",
            Rect(72, 160, 44, 44),
            line_width=3,
            line_color=66,
            ends=LineEnds.BOTH,
            turn=LineStart.BOTTOM_LEFT,
            visibility=_seen(8.0),
            description="LN note",
        ),
        Line(
            "LN Dash",
            Rect(4, 244, 112, 1),
            line_color=69,
            line_style=LineStyle.DASH,
            fixed=True,
        ),
        Line("LN Angle", Rect(150, 240, 60, 1), line_color=72, angle=30),
    ]


def _selectors() -> list[Any]:
    tags, texts = (None, "RUN BIT", "AUTO BIT"), ("Off", "Hand", "Auto")
    full = TriStateSwitch(
        "TS Full",
        Rect(4, 4, 110, 204),
        frame=18,
        tags=(None, "AUTO BIT", "RUN BIT"),
        object_style=SelectorStyle.COLUMN,
        texts=("First", "Second", "Third"),
        font=FONTS[0],
        alignment=Alignment.TOP_LEFT,
        on=ValueStyle(33, 80, 17, text_blink=True, back_blink=True),
        off=ValueStyle(36, 85, 19, text_blink=True, back_blink=True),
        label=Label(
            shown=True,
            text="Label text",
            text_color=50,
            back_color=90,
            back_effect=18,
            font=FONTS[2],
            alignment=LabelAlignment.RIGHT,
            position=LabelPosition.BOTTOM,
        ),
        visibility=_seen(9.0),
        description="TS note",
    )
    alone: list[tuple[str, dict[str, Any]]] = [
        ("On Text", {"on": ValueStyle(text_blink=True)}),
        ("On Back", {"on": ValueStyle(back_blink=True)}),
        ("Off Text", {"off": ValueStyle(text_blink=True)}),
        ("Off Back", {"off": ValueStyle(back_blink=True)}),
        ("Label", {"label": Label(shown=True, text="Label")}),
        ("Seen", {"visibility": _seen(10.0)}),
    ]
    return [full] + [
        TriStateSwitch(f"TS {name}", Rect(122, 4 + 44 * n, 114, 40), tags=tags, texts=texts, **own)
        for n, (name, own) in enumerate(alone)
    ]


def _lamp_buttons() -> list[Any]:
    look: Any = {"tag": "RUN BIT", "lamp": "LAMP BIT"}
    full = IndicatorButton(
        "LB Full",
        Rect(4, 4, 232, 110),
        frame=18,
        **look,
        action=ButtonAction.SET_ON,
        object_style=ObjectStyle.ROUND,
        on=Caption("On text", 33, 80, 17, FONTS[0], Alignment.TOP_LEFT, True),
        off=Caption("Off text", 36, 85, 19, FONTS[1], Alignment.BOTTOM_RIGHT, True),
        label=_LABEL,
        visibility=_seen(6.0),
        description="LB note",
    )
    return [
        full,
        IndicatorButton("LB On", _small(0), **look, on=Caption("On", text_blink=True)),
        IndicatorButton("LB Off", _small(1), **look, off=Caption("Off", text_blink=True)),
        IndicatorButton("LB Label", _small(2), **look, label=Label(shown=True, text="Label")),
        IndicatorButton("LB Seen", _small(3), **look, visibility=_seen(7.0)),
    ]


_LABEL = Label(
    shown=True,
    text="Label text",
    text_color=50,
    back_color=90,
    font=FONTS[2],
    alignment=LabelAlignment.RIGHT,
    position=LabelPosition.BOTTOM,
)


def _up_downs() -> list[Any]:
    tag: Any = {"read_tag": "POINT WORD", "write_tag": "POINT WORD"}
    tag["data_type"] = NumberFormat.UNSIGNED
    full = IncDecValue(
        "UD Full",
        Rect(4, 4, 232, 80),
        frame=25,
        **tag,
        object_style=None,
        operation=StepOperation.SUBTRACT,
        add_amount=2.0,
        subtract_amount=3.0,
        content=Caption("Less", 33, 80, 17, FONTS[0], Alignment.TOP_LEFT, True, True),
        label=replace(_LABEL, back_effect=18),
        range=Range(enabled=True, minimum=4.0, maximum=500.0),
        visibility=_seen(6.0),
        description="UD note",
    )
    style: Any = {"object_style": None}  # EA1-PGM leaves out the style with one button.
    more: list[tuple[str, Any]] = [
        ("Both", {"object_style": UpDownStyle.UP_DOWN}),
        ("Text", {"content": Caption("Text", text_blink=True)}),
        ("Back", {"content": Caption("Back", back_blink=True)}),
        ("Label", {"label": Label(shown=True, text="Label")}),
        ("Seen", {"visibility": _seen(7.0)}),
        ("Range", {"range": Range(enabled=True, minimum=5.0, maximum=600.0)}),
    ]
    return [full] + [
        IncDecValue(
            f"UD {name}",
            _small(n, top=92, height=50),
            add_amount=6.0 + n,
            subtract_amount=20.0 + n,
            **tag,
            **style | own,
        )
        for n, (name, own) in enumerate(more)
    ]


def _radio_buttons() -> list[Any]:
    words: Any = {"button_count": 3, "tags": ("POINT WORD",)}
    words |= {"on_texts": ("A", "B", "C"), "off_texts": ("a", "b", "c")}
    full = RadioButton(
        "SE Full",
        Rect(4, 4, 232, 90),
        frame=18,
        button_count=4,
        tags=("SET WORD",),
        object_style=SelectorStyle.ROUND_ROW,
        back_color=100,
        back_effect=33,
        on_texts=("1", "2", "3", "4"),
        off_texts=("5", "6", "7", "8"),
        on=Caption(None, 33, 80, 17, FONTS[0], Alignment.TOP_LEFT, True, True),
        off=Caption(None, 36, 85, 19, FONTS[1], Alignment.BOTTOM_RIGHT, True, True),
        label=replace(_LABEL, back_effect=18),
        visibility=_seen(6.0),
        description="SE note",
    )
    alone: list[tuple[str, dict[str, Any]]] = [
        ("On Text", {"on": Caption(text_blink=True)}),
        ("On Back", {"on": Caption(back_blink=True)}),
        ("Off Text", {"off": Caption(text_blink=True)}),
        ("Off Back", {"off": Caption(back_blink=True)}),
        ("Label", {"label": Label(shown=True, text="Label")}),
        ("Seen", {"visibility": _seen(7.0)}),
    ]
    return [full] + [
        RadioButton(f"SE {name}", _small(n, top=102, height=48), **words, **own)
        for n, (name, own) in enumerate(alone)
    ]


SCREENS: Sequence[Screen] = (
    micro_screen(1, "Buttons", tuple(_on_off(PushButton, "PB", action=ButtonAction.SET_OFF))),
    micro_screen(2, "Lamps", tuple(_on_off(IndicatorLight, "IL"))),
    micro_screen(3, "Entries", tuple(_entries())),
    micro_screen(4, "Displays", tuple(_number(NumericDisplay, "ND"))),
    micro_screen(5, "Screen buttons", tuple(_screen_buttons())),
    micro_screen(6, "Texts", tuple(_texts())),
    micro_screen(7, "Shapes", tuple(_shapes())),
)


# `fields.mgp` has the frame Button-1, which pycmore cannot write. So the selectors have a file of their own.
SELECTOR_TAGS = [
    *(tag for tag in TAGS if tag.tag_name in ("RUN BIT", "SEEN WORD")),
    _click("AUTO BIT", T.DISCRETE, "C12"),
]
CONTROLS = (
    micro_screen(1, "Lamp buttons", tuple(_lamp_buttons())),
    micro_screen(2, "Up and down", tuple(_up_downs())),
    micro_screen(3, "Radio buttons", tuple(_radio_buttons())),
)
CONTROL_TAGS = [
    *(tag for tag in TAGS if tag.tag_name != "SHOWN DWORD"),
    _click("LAMP BIT", T.DISCRETE, "C13"),
]
WORD_TAGS = [
    *(tag for tag in TAGS if tag.tag_name != "SHOWN DWORD"),
    _click("LONG WORD", T.UNSIGNED_INT_32, "DD33"),
    _click("OTHER WORD", T.SIGNED_INT_16, "DS61"),
    replace(_click("NAME TEXT", T.ASCII_STRING, "TXT1"), data_count=10),
    replace(_click("OTHER TEXT", T.ASCII_STRING, "TXT21"), data_count=8),
]


def _words() -> list[StyledObject]:
    """Return the objects that show a message, and those that write several values."""
    one: Any = {"tags": ("SET WORD",), "numbers": (5.0,), "data_types": (RecipeType.SIGNED,)}
    label = Label(
        shown=True,
        text="Label text",
        text_color=50,
        back_color=90,
        font=FONTS[2],
        alignment=LabelAlignment.RIGHT,
        position=LabelPosition.BOTTOM,
    )
    return [
        LookupText(
            "MD Full",
            Rect(4, 4, 232, 50),
            frame=25,
            tag="POINT WORD",
            alignment=Alignment.BOTTOM_LEFT,
            label=label,
            visibility=_seen(6.0),
            description="MD note",
        ),
        LookupText(
            "MD Label", _small(0, top=60, height=40), tag="POINT WORD", label=Label(True, "L")
        ),
        LookupText(
            "MD Seen", _small(1, top=60, height=40), tag="POINT WORD", visibility=_seen(7.0)
        ),
        Recipe(
            "RC Full",
            Rect(4, 112, 232, 70),
            frame=18,
            tags=("RUN BIT", "SET WORD", "POINT WORD", "LONG WORD", "NAME TEXT"),
            numbers=(1.0, -12.0, 0.0, 70000.0),
            texts=(None, None, None, None, "Mix 7"),
            data_types=tuple(map(RecipeType, (0, 1, 2, 2, 7))),
            object_style=ObjectStyle.ROUND,
            content=Caption("Own text", 33, 80, 17, FONTS[0], Alignment.TOP_LEFT, True),
            label=label,
            visibility=_seen(8.0),
            description="RC note",
        ),
        Recipe(
            "RC Blink", _small(0, 4, top=190), content=Caption("Blinks", text_blink=True), **one
        ),
        Recipe("RC Label", _small(1, 4, top=190), label=Label(shown=True, text="Label"), **one),
        Recipe("RC Seen", _small(2, 4, top=190), visibility=_seen(9.0), **one),
        Recipe(
            "RC Copy",
            _small(3, 4, top=190),
            tags=("RUN BIT", "SET WORD", "NAME TEXT"),
            numbers=(1.0,),
            data_types=tuple(map(RecipeType, (0, 1, 7))),
            sources=(None, RecipeSource.TAG, RecipeSource.TAG),
            source_tags=(None, "OTHER WORD", "OTHER TEXT"),
        ),
    ]


TEXT_TAGS = [
    replace(_click("OWN TEXT", T.ASCII_STRING, "TXT1"), data_count=4),
    _click("SEEN WORD", T.SIGNED_INT_16, "DS51"),
]
KOYO_FONTS = _SMALL_KOYO, _KOYO = Font("KOYO6x6LO", 5), Font("KOYO8x16LO", 12)


def _tag_texts() -> list[StyledObject]:
    """Return the objects that show the text of a tag."""
    label = Label(
        shown=True,
        text="Label text",
        text_color=50,
        back_color=90,
        font=FONTS[2],
        alignment=LabelAlignment.RIGHT,
        position=LabelPosition.BOTTOM,
    )
    found: list[StyledObject] = []
    for n, (cls, short) in enumerate(((TextEntry, "TE"), (DynamicText, "TD"))):
        top, tag = 4 + 134 * n, "OWN TEXT"
        value = ValueStyle(33, 80, 34, _KOYO, True, True)
        found += [
            cls(
                f"{short} Full",
                Rect(4, top, 232, 60),
                frame=(25, 18)[n],
                tag=tag,
                byte_swap=True,
                value=value,
                alignment=Alignment.BOTTOM_LEFT,
                label=label,
                visibility=_seen(6.0 + n),
                description=f"{short} note",
            ),
            cls(
                f"{short} Small",
                _small(0, 3, top=top + 68, height=40),
                tag=tag,
                value=ValueStyle(font=_SMALL_KOYO, text_blink=True),
            ),
            cls(
                f"{short} Label",
                _small(1, 3, top=top + 68, height=44),
                tag=tag,
                value=ValueStyle(font=_KOYO, back_blink=True),
                label=Label(True, "L"),
            ),
            cls(
                f"{short} Seen",
                _small(2, 3, top=top + 68, height=40),
                tag=tag,
                value=ValueStyle(font=_KOYO, back_blink=True),
                visibility=_seen(8.0 + n),
            ),
        ]
    return found


DIAL_TAGS = [
    _click("OWN REAL", T.FLOATING_PT_32, "DF1"),
    _click("OWN WORD", T.UNSIGNED_INT_16, "DH1"),
    _click("SEEN WORD", T.SIGNED_INT_16, "DS51"),
]
_BANDS = ("low_low", "low", "high", "high_high")
TARGET_TAGS = [
    _click("OWN REAL", T.FLOATING_PT_32, "DF1"),
    _click("AIM REAL", T.FLOATING_PT_32, "DF3"),
]


def _targets() -> list[StyledObject]:
    """Return two bars with a target line. One has it at a number, and the other at the number in a tag."""
    bar: Any = {
        "tag": "OWN REAL",
        "frame": "none",
        "display": DigitalDisplay(shown=False),
        "bar_color": 21,
        "track_color": 22,
        "range": Range(minimum=0.5, maximum=9.5),
        "divisions": Divisions(True, None, 6, 7, 24, True, 3, Font("KOYO6x8LO", 6)),
    }
    value = TargetLine(True, BandSource.STATIC, 4.5, None, 41, True, 42, 43)
    follow = TargetLine(True, BandSource.TAG, None, "AIM REAL", 44, False)
    return [
        BarMeter(
            "BM Target", Rect(4, 4, 232, 100), object_style=BarStyle.RIGHT, target=value, **bar
        ),
        BarMeter(
            "BM Follow", Rect(4, 110, 100, 150), object_style=BarStyle.UP, target=follow, **bar
        ),
    ]


def _dials() -> list[StyledObject]:
    """Return the bars and the gauges."""
    label = Label(
        True,
        "Label text",
        text_color=50,
        back_color=88,
        font=FONTS[2],
        alignment=LabelAlignment.RIGHT,
        # BOTTOM is 1, as RIGHT_BOTTOM and COUNTER_CLOCKWISE are. EA1-PGM leaves out TOP, so "BM Up" and
        # "AM Band 1" have BOTTOM.
        position=LabelPosition.TOP,
    )
    below = Label(True, "L", position=LabelPosition.BOTTOM)
    digits = DigitalDisplay(shown=False)
    # A bar has no frame, and the needle is always thin.
    none: Any = {"display": digits, "frame": "none"}
    thin: Any = {"display": digits, "needle_style": NeedleStyle.THIN_LINE}
    limits = Range(minimum=-12.5, maximum=87.5)
    short = Range(minimum=0.5, maximum=9.5)  # Its numbers with 3 decimals fit next to each other.
    font = Font("KOYO6x8LO", 6)
    found: list[StyledObject] = [
        BarMeter(
            "BM Full",
            Rect(4, 4, 232, 124),
            tag="OWN REAL",
            object_style=BarStyle.RIGHT,
            bar_color=21,
            track_color=22,
            back_color=23,
            divisions=Divisions(True, DivisionPosition.RIGHT_BOTTOM, 6, 7, 24, True, 3, font),
            label=label,
            range=short,
            visibility=_seen(11.0, Condition.LESS_OR_EQUAL),
            description="BM note",
            **none,
        ),
        AnalogMeter(
            "AM Full",
            Rect(238, 4, 150, 124),
            frame=25,
            tag="OWN REAL",
            movement=Movement.COUNTER_CLOCKWISE,
            needle_color=31,
            back_color=32,
            back_effect=33,
            start_angle=225,
            sweep=90,
            divisions=Divisions(True, None, 4, 6, 34, True, 3, font),
            label=label,
            range=short,
            normal_color=35,
            low_low=Band(True, 36, BandSource.STATIC, value=1.5),
            low=Band(True, 37, BandSource.STATIC, value=2.5),
            high=Band(True, 38, BandSource.STATIC, value=6.5),
            high_high=Band(True, 39, BandSource.STATIC, value=7.5),
            visibility=_seen(7.0, Condition.LESS),
            description="AM note",
            **thin,
        ),
    ]
    whole: Any = {"tag": "OWN WORD", "range": Range(minimum=5.0, maximum=95.0)}
    marks = Divisions(True, None, 3, 4, 25, False, None, font)
    hidden = Divisions(False, None, 6, 7, 28, True, None, font)
    shown = Divisions(True, None, 3, 4, 26, True, None, font)
    places = (Rect(390, 4, 44, 124), Rect(436, 4, 44, 124), Rect(358, 202, 50, 66))
    for n, style in enumerate((BarStyle.UP, BarStyle.DOWN, BarStyle.LEFT)):
        found.append(
            BarMeter(
                f"BM {style.name.title()}",
                places[n],
                object_style=style,
                divisions=(marks, hidden, shown)[n],
                label=(below, Label(), Label(True, "L"))[n],
                visibility=_seen(8.0) if style == BarStyle.UP else Visibility(),
                **whole,
                **none,
            )
        )
    for n, name in enumerate(_BANDS):
        bands: Any = {each: Band(enabled=False) for each in _BANDS}
        bands |= {name: Band(True, 40 + n, BandSource.STATIC, value=(10.0, 20.0, 55.0, 65.0)[n])}
        found.append(
            AnalogMeter(
                f"AM Band {n}",
                Rect(4 + 118 * n, 134, 114, 64),
                tag="OWN REAL",
                range=limits,
                start_angle=(90, 180, 0, 315)[n],
                sweep=(180, 180, 180, 90)[n],
                divisions=Divisions(True, None, 4, 5, 27, n > 1, 3, font),
                label=(Label(), below, Label(), Label(True, "L"))[n],
                visibility=_seen(9.0) if n == 3 else Visibility(),
                **thin,
                **bands,
            )
        )
    both: Any = {
        "low_low": Band(True, 44, BandSource.STATIC, value=15.0),
        "low": Band(enabled=False),
        "high": Band(True, 45, BandSource.STATIC, value=50.0),
        "high_high": Band(enabled=False),
    }
    for n, start in enumerate((135, 225, 45)):
        found.append(
            AnalogMeter(
                f"AM Arc {start}",
                Rect(4 + 118 * n, 202, 114, 66),
                start_angle=start,
                sweep=90,
                divisions=(hidden, marks, shown)[n],
                visibility=_seen(4.0) if n == 1 else Visibility(),
                **both,
                **whole,
                **thin,
            )
        )
    return found


DRAWING_TAGS = [
    _click("CLAMP BIT", T.DISCRETE, "C31"),
    _click("SEEN WORD", T.SIGNED_INT_16, "DS51"),
]


def _drawings() -> list[Any]:
    """Return a lamp with each setting, and a small one with each drawing."""
    found: list[Any] = [
        GraphicIndicatorLight(
            "GL Full",
            Rect(4, 4, 156, 125),
            frame=18,
            tag="CLAMP BIT",
            object_style=Drawing.LOCK,
            label=Label(
                shown=True,
                text="Label text",
                text_color=50,
                back_color=90,
                font=FONTS[2],
                alignment=LabelAlignment.RIGHT,
                position=LabelPosition.BOTTOM,
            ),
            visibility=_seen(6.0),
            description="GL note",
        ),
        GraphicIndicatorLight(
            "GL Label",
            Rect(164, 4, 72, 60),
            frame=0,
            tag="CLAMP BIT",
            object_style=Drawing.GREEN_LAMP,
            label=Label(shown=True, text="Label"),
        ),
        GraphicIndicatorLight(
            "GL Seen",
            Rect(164, 68, 72, 60),
            frame=16,
            tag="CLAMP BIT",
            object_style=Drawing.FACE,
            visibility=_seen(7.0),
        ),
    ]
    for n, style in enumerate(Drawing):
        row, column = divmod(n, 8)
        found.append(
            GraphicIndicatorLight(
                f"GL {style.name}",
                Rect(4 + 58 * column, 134 + 27 * row, 54, 25),
                frame=16,
                tag="CLAMP BIT",
                object_style=style,
            )
        )
    return found


PICTURE_TAGS = [
    _click("SHOWN BIT", T.DISCRETE, "C41"),
    _click("COMMAND BIT", T.DISCRETE, "C42"),
    _click("STEP WORD", T.UNSIGNED_INT_16, "DH43"),
    _click("SEEN WORD", T.SIGNED_INT_16, "DS51"),
]
_CLEAR = (255, 0, 255), (0, 255, 255), (255, 255, 0)


def _drawn(number: int, clear: int = 0) -> Picture:
    """Return a picture with the shape and the colors of *number*. Its left half has the color *clear* of `_CLEAR`."""
    width, height = 20 + 2 * number, 14 + number
    row = bytes(_CLEAR[clear]) * (width // 2) + bytes((8 * number, 200, 40)) * (width // 2)
    return Picture(width, height, row * height)


def _pictures() -> list[Any]:
    """Return the objects of the four types that show a picture of a file."""
    full = Image(_drawn(1), 50, None, None, True, _CLEAR[0])
    other = Image(_drawn(2, 1), 90, None, None, True, _CLEAR[1])
    label = Label(
        shown=True,
        text="Label text",
        text_color=51,
        back_color=91,
        font=FONTS[2],
        alignment=LabelAlignment.RIGHT,
        position=LabelPosition.BOTTOM,
    )
    found: list[Any] = [
        StaticBitmap(
            "SB Full",
            Rect(4, 4, 76, 52),
            picture=_drawn(3, 2),
            back_color=60,
            back_effect=FillEffect.VERTICAL_2,
            alignment=Alignment.TOP_RIGHT,
            transparent=True,
            transparent_color=_CLEAR[2],
            visibility=_seen(6.0),
            description="SB note",
        ),
        StaticBitmap(
            "SB Stretch", Rect(84, 4, 72, 24), picture=_drawn(3), back_color=255, stretch=True
        ),
        StaticBitmap(
            "SB Shape",
            Rect(84, 32, 72, 24),
            picture=_drawn(3),
            back_color=255,
            stretch=True,
            keep_ratio=True,
        ),
        StaticBitmap(
            "SB Seen",
            Rect(160, 4, 72, 24),
            picture=_drawn(4),
            back_color=255,
            visibility=_seen(7.0),
        ),
        StaticBitmap(
            "SB Clear",
            Rect(160, 32, 72, 24),
            picture=_drawn(4),
            back_color=255,
            transparent=True,
            transparent_color=_CLEAR[0],
        ),
        DynamicBitmap(
            "DB Full",
            Rect(4, 60, 76, 52),
            frame=18,
            tag="SHOWN BIT",
            on=full,
            off=other,
            visibility=_seen(8.0),
            description="DB note",
        ),
        BitmapButton(
            "BB Full",
            Rect(84, 60, 148, 76),
            frame=25,
            tag="COMMAND BIT",
            lamp="SHOWN BIT",
            action=ButtonAction.SET_ON,
            on=full,
            off=other,
            label=label,
            visibility=_seen(9.0),
            description="BB note",
        ),
        MultiStateBitmap(
            "MB Full",
            Rect(4, 116, 76, 52),
            frame=18,
            tag="STEP WORD",
            count=3,
            values=(2, 5, 9),
            pictures=(_drawn(5), _drawn(6, 1), _drawn(7, 2)),
            keep_ratio=(False, False, True),
            stretch=(False, True, True),
            back_colors=(50, 60, 70),
            transparent=(True, True, True),
            transparent_colors=_CLEAR,
            other_value=OtherValue.LAST_PICTURE,
            visibility=_seen(10.0),
            description="MB note",
        ),
        # EA1-PGM leaves out the 0 and the False of the first picture.
        MultiStateBitmap(
            "MB Zero",
            Rect(84, 140, 72, 28),
            tag="STEP WORD",
            count=2,
            values=(0, 1),
            pictures=(_drawn(5), _drawn(6)),
            keep_ratio=(False, False),
            stretch=(False, False),
            back_colors=(255, 255),
            transparent=(False, False),
            transparent_colors=((255, 255, 255),) * 2,
            other_value=OtherValue.NOTHING,
        ),
        MultiStateBitmap(
            "MB One",
            Rect(160, 140, 72, 28),
            tag="STEP WORD",
            count=1,
            values=(0,),
            pictures=(_drawn(7),),
            keep_ratio=(False,),
            stretch=(False,),
            back_colors=(255,),
            transparent=(False,),
            transparent_colors=((255, 255, 255),),
            other_value=OtherValue.ERROR_MESSAGE,
        ),
    ]
    plain, wide = Image(_drawn(1), 255), Image(_drawn(1), 255, stretch=True)
    same = replace(wide, keep_ratio=True)
    clear = replace(plain, transparent=True, transparent_color=_CLEAR[0])
    pairs = [(wide, plain), (same, plain), (clear, plain), (plain, wide), (plain, same)]
    for n, (on, off) in enumerate([*pairs, (plain, clear), (plain, Image(back_color=70))]):
        x = 4 + 33 * n
        found.append(
            DynamicBitmap(f"DB {n}", Rect(x, 172, 30, 28), tag="SHOWN BIT", on=on, off=off)
        )
        button: Any = {"tag": "COMMAND BIT", "lamp": "SHOWN BIT", "on": on, "off": off}
        found.append(BitmapButton(f"BB {n}", Rect(x, 204, 30, 28), **button))
    flags = {"DB": DynamicBitmap, "BB": BitmapButton}
    for n, (short, cls) in enumerate(flags.items()):
        own: Any = {"lamp": "SHOWN BIT"} if cls is BitmapButton else {}
        seen = cls(
            f"{short} Seen",
            Rect(4 + 40 * n, 236, 36, 30),
            tag="SHOWN BIT",
            on=plain,
            off=plain,
            **own,
        )
        found.append(replace(seen, visibility=_seen(11.0)))
    titled: Any = {"tag": "COMMAND BIT", "lamp": "SHOWN BIT", "on": plain, "off": plain}
    label = Label(shown=True, text="Label")
    return [*found, BitmapButton("BB Label", Rect(84, 236, 60, 34), label=label, **titled)]


MESSAGES: dict[str, tuple[MicroMessage, ...]] = {
    "words": (
        MicroMessage(1, "Idle"),
        MicroMessage(7, "Tank is full", 20, Font("KOYO16x32LO", 24), beep=True, repeat=4),
        MicroMessage(255, "x" * 128, 33, Font("KOYO6x6LOB", 5)),
    )
}
# The TagIDs of the last tags are above 255, so that they need both bytes.
ALARM_TAGS = [
    _click("FAULT BIT", T.DISCRETE, "C21"),
    _click("DOOR BIT", T.DISCRETE, "C22"),
    Tag("COUNT WORD", T.UNSIGNED_INT_16),
    Tag("BCD WORD", T.BCD_INT_16),
    *(Tag(f"FILL {n}", T.SIGNED_INT_32) for n in range(300)),
    _click("LATE BIT", T.DISCRETE, "C23"),
    Tag("LATE WORD", T.UNSIGNED_INT_16),
]
# Each action is alone in one of them, and together with others in another one.
ALARMS: dict[str, tuple[MicroAlarm, ...]] = {
    "alarms": (
        MicroAlarm("Pump fault", when("FAULT BIT", "==", 1), "red", beep=True, led="F1"),
        MicroAlarm("ABCDEFGHIJKLMNOPQRSTU", when("DOOR BIT", "==", 0), ("blue", "yellow")),
        MicroAlarm("", when("COUNT WORD", "==", 0x1234), led="F2"),
        MicroAlarm("", when("COUNT WORD", "!=", 300), beep=True, led="F3"),
        MicroAlarm("Low", when("COUNT WORD", "<", 10), ("purple", "green")),
        MicroAlarm("High", when("COUNT WORD", ">", 900), ("green", "off")),
        MicroAlarm("", when("BCD WORD", "<=", 1234), ("cyan", "normal")),
        MicroAlarm("Full", when("BCD WORD", ">=", 9876)),
        MicroAlarm("", when("LATE WORD", ">=", 65535), beep=True),
        MicroAlarm("", when("LATE BIT", "==", 1), led="F4"),
        MicroAlarm("", when("LATE BIT", "==", 0), led="F5"),
        MicroAlarm("", when("LATE BIT", "==", 1), ("yellow", "blue")),
        MicroAlarm("", when("DOOR BIT", "==", 1), ("off", "purple")),
        MicroAlarm("", when("FAULT BIT", "==", 0), "normal"),
        MicroAlarm("50% & <3> ~", when("LATE WORD", "==", 0), ("normal", "red")),
        MicroAlarm("Last", when("LATE WORD", "!=", 7), ("normal", "cyan"), beep=True),
    )
}
LARGE_KOYO = Font("KOYO16x32LO", 24)
PANEL_TAGS = [_click("SEEN WORD", T.SIGNED_INT_16, "DS51")]
LISTED = (5, 2, 3)


def _lists() -> list[Any]:
    """Return the buttons that open a list of screens."""

    def small(number: int, name: str, **values: Any) -> ScreenSelector:
        fields: dict[str, Any] = {
            "all_screens": True,
            "object_type": ScreenListType.POPUP,
            "button_text": ScreenListText.SCREEN_NUMBER_AND_NAME,
            "content": Caption(name),
        }
        return ScreenSelector(f"SS {name}", _small(number, 3, 102, 48), **{**fields, **values})

    return [
        ScreenSelector(
            "SS Full",
            Rect(4, 4, 232, 90),
            frame=18,
            all_screens=False,
            screens=LISTED,
            object_type=ScreenListType.POPUP,
            button_text=ScreenListText.SCREEN_NUMBER,
            popup_style=ObjectStyle.ROUND,
            content=Caption("Button text", 33, 80, 17, FONTS[0], Alignment.BOTTOM_LEFT, True, True),
            label=Label(
                shown=True,
                text="Label text",
                text_color=50,
                back_color=90,
                back_effect=34,
                font=FONTS[2],
                alignment=LabelAlignment.RIGHT,
                position=LabelPosition.BOTTOM,
            ),
            visibility=_seen(6.0),
            description="SS note",
        ),
        small(0, "All"),
        small(1, "Some", all_screens=False, screens=LISTED),
        small(2, "Name", button_text=ScreenListText.SCREEN_NAME),
        small(3, "Round", popup_style=ObjectStyle.ROUND),
        small(4, "Blink", content=Caption("Blink", text_blink=True)),
        small(5, "Back", content=Caption("Back", back_blink=True)),
        small(6, "Label", label=Label(shown=True, text="Label")),
        small(7, "Seen", visibility=_seen(7.0)),
    ]


def _brightness() -> list[Any]:
    return [
        AdjustContrast(
            "AC Full",
            Rect(4, 4, 232, 110),
            frame=0,
            value=ValueStyle(text_color=33, back_color=80, font=LARGE_KOYO),
            visibility=_seen(6.0),
            description="AC note",
        ),
        AdjustContrast("AC Plain", _small(0), frame=0),
        AdjustContrast("AC Seen", _small(1), frame=0, visibility=_seen(7.0)),
    ]


PANEL = (
    micro_screen(1, "Lists", tuple(_lists())),
    micro_screen(2, "Brightness", tuple(_brightness())),
    micro_screen(3, "Third"),
    micro_screen(5, "Fifth"),
)
TREND_TAGS = [
    _click("OWN REAL", T.FLOATING_PT_32, "DF1"),
    _click("OWN WORD", T.UNSIGNED_INT_16, "DH1"),
    _click("TRIGGER BIT", T.DISCRETE, "C41"),
    _click("SEEN WORD", T.SIGNED_INT_16, "DS51"),
]
_TREND_FLAGS = ("shown", "grid", "tick_numbers", "title_shown")


def _trend(name: str, rect: Rect, **values: Any) -> LineTrendGraph:
    """Return a trend that has nothing of what only an EA9 panel shows."""
    none: Any = dict.fromkeys(
        ("legend", "hide_lines", "stored_points", "times", "time_format", "date_format")
        + ("record_by_tag", "clear_by_tag")
    )
    buttons = TrendButtons(None, None, None, None)
    return LineTrendGraph(name, rect, frame="none", buttons=buttons, **{**none, **values})


def _small_trend(name: str, number: int, off: str = "", **values: Any) -> LineTrendGraph:
    """Return a trend whose axes have each part, except the one at the path *off*."""
    axes = {}
    for axis, major, minor in (("x_axis", 4, 3), ("y_axis", 3, 4)):
        title = f"{axis[0].upper()} {number}"
        flags: Any = {flag: off != f"{axis}.{flag}" for flag in _TREND_FLAGS}
        axes[axis] = TrendAxis(major=major, minor=minor, title=title, **flags)
        if off == f"{axis}.shown":
            # The others have no effect then.
            axes[axis] = TrendAxis(False, None, None, None, None, True, title)
    usual: dict[str, Any] = {
        "tags": ("OWN REAL",),
        "line_colors": (24,),
        "range": Range(minimum=6.0, maximum=96.0),
        "decimals": 5,
        "points": 12,
        "sample_by": SampleBy.TIME,
        "interval": 11,
        "interval_unit": IntervalUnit.MINUTES,
    }
    place = _small(number, 3, 4, 44)
    return _trend(f"LT {name}", place, **{**usual, **axes, **values})


def _trends() -> list[LineTrendGraph]:
    """Return the small trends. Each flag is off, or on, in one of them only."""
    parts = [f"{axis}.{flag}" for axis in ("x_axis", "y_axis") for flag in _TREND_FLAGS]
    by_tag: Any = {"sample_by": SampleBy.TAG, "trigger_tag": "TRIGGER BIT", "trigger_state": 0}
    by_tag |= dict.fromkeys(("interval", "interval_unit"))
    return [
        *(_small_trend(path, n, path) for n, path in enumerate(parts)),
        _small_trend("Label", 8, label=Label(shown=True, text="L")),
        _small_trend("Seen", 9, visibility=_seen(8.0)),
        # An hour has the number 2, which no other object has.
        _small_trend("Hours", 10, interval_unit=IntervalUnit.HOURS),
        _small_trend("Off", 12, **by_tag),
        # EA1-PGM leaves out the color of the second line, because it is 16.
        _small_trend("Two", 11, tags=("OWN WORD", "OWN REAL"), line_colors=(24, 16)),
    ]


TRENDS = (
    micro_screen(
        1,
        "Trend",
        (
            _trend(
                "LT Full",
                Rect(4, 4, 232, 240),
                tags=("OWN REAL", "OWN WORD", "SEEN WORD"),
                line_colors=(21, 22, 23),
                range=Range(minimum=-12.5, maximum=87.5),
                decimals=3,
                points=14,
                sample_by=SampleBy.TAG,
                interval=None,  # It has no effect with a trigger tag. The small trends have one.
                interval_unit=None,
                trigger_tag="TRIGGER BIT",
                trigger_state=1,
                x_axis=TrendAxis(True, 7, 6, True, True, True, "X title", 25),
                y_axis=TrendAxis(True, 4, 8, True, True, True, "Y title", 26),
                chart_color=27,
                chart_effect=33,
                axis_color=28,
                label=Label(
                    shown=True,
                    text="Label text",
                    text_color=50,
                    back_color=90,
                    back_effect=34,
                    font=FONTS[2],
                    alignment=LabelAlignment.RIGHT,
                    position=LabelPosition.BOTTOM,
                ),
                visibility=_seen(9.0),
                description="LT note",
            ),
        ),
    ),
    micro_screen(2, "Small trends", tuple(_trends())),
)
PROJECTS: dict[str, tuple[Sequence[Screen], Sequence[Tag]]] = {
    "fields": (SCREENS, TAGS),
    "selectors": ((micro_screen(1, "Selectors", tuple(_selectors())),), SELECTOR_TAGS),
    "controls": (CONTROLS, CONTROL_TAGS),
    "words": ((micro_screen(1, "Words", tuple(_words())),), WORD_TAGS),
    "texts": ((micro_screen(1, "Texts", tuple(_tag_texts())),), TEXT_TAGS),
    "alarms": ((micro_screen(1, "Alarms"),), ALARM_TAGS),
    "dials": ((micro_screen(1, "Dials", tuple(_dials())),), DIAL_TAGS),
    "targets": ((micro_screen(1, "Targets", tuple(_targets())),), TARGET_TAGS),
    "drawings": ((micro_screen(1, "Drawings", tuple(_drawings())),), DRAWING_TAGS),
    "pictures": ((micro_screen(1, "Pictures", tuple(_pictures())),), PICTURE_TAGS),
    "panel": (PANEL, PANEL_TAGS),
    "trends": (TRENDS, TREND_TAGS),
}


def objects() -> list[StyledObject]:
    """Return the objects of `PROJECTS`."""
    screens = [screen for found, _ in PROJECTS.values() for screen in found]
    return [obj for screen in screens for obj in screen.objects if isinstance(obj, StyledObject)]
