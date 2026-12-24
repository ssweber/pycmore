"""Two projects for C-more Micro in which a swap of two settings shows.

`tests/test_micro_fields.py` compares each with the fixture that EA1-PGM 4.51 saved. `PROJECTS` has the names
of the fixtures. `devtools/micro_field_fixture.py` makes them, and pictures of each screen in EA1-PGM.

Each screen has the objects of one type. The first object sets every field, and no two of its fields of the
same kind have the same value. A flag has only one value that EA1-PGM saves, so each other object of the
screen sets one flag. EA1-PGM leaves out its defaults when it saves, so only one value is such a default: the
three digits of "NE Comma" and "ND Comma".

The objects lie in the left 240 pixels, the part that a picture of EA1-PGM shows.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from pycmore.ea9._fonts import Font
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import (
    Alignment,
    ButtonAction,
    Condition,
    Justify,
    LabelAlignment,
    LabelPosition,
    ObjectStyle,
)
from pycmore.ea9.kinds.selectors import SelectorStyle, TriStateSwitch
from pycmore.ea9.kinds.shapes import (
    Circle,
    Line,
    LineEnds,
    LineStart,
    LineStyle,
    Rectangle,
    RectangleStyle,
)
from pycmore.ea9.objects import (
    Caption,
    ChangeScreen,
    IndicatorLight,
    Label,
    NumericDisplay,
    NumericEntry,
    PushButton,
    Range,
    Scaling,
    Screen,
    StaticText,
    StyledObject,
    ValueStyle,
    Visibility,
)
from pycmore.tags import Tag, TagDataType

from .micro_candidates import micro_screen

T = TagDataType


def _click(name: str, data_type: TagDataType, address: str) -> Tag:
    return Tag(name, data_type, address, "DEV001", 107)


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


def _seen(value: float) -> Visibility:
    return Visibility(
        enabled=True, tag="SEEN WORD", condition=Condition.GREATER_OR_EQUAL, value=value
    )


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
        scaling=Scaling(enabled=True, plc1=12.0, plc2=3400.0, display1=5.0, display2=670.0),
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
        small(4, "Scale", scaling=Scaling(True, plc1=2.0, plc2=30.0, display1=4.0, display2=50.0)),
        small(5, "Seen", visibility=_seen(7.0)),
    ]


def _entries() -> list[Any]:
    own = {
        "use_display_tag": True,
        "display_tag": "SHOWN DWORD",
        "range": Range(enabled=True, minimum=8.0, maximum=950.5),
    }

    def small(number: int, name: str, **values: Any) -> NumericEntry:
        rect = _small(number, columns=3, top=102, height=48)
        return NumericEntry(f"NE {name}", rect, tag="SET WORD", **values)

    return [
        *_number(NumericEntry, "NE", **own),
        small(6, "Display", use_display_tag=True, display_tag="SHOWN DWORD"),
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
PROJECTS: dict[str, tuple[Sequence[Screen], Sequence[Tag]]] = {
    "fields": (SCREENS, TAGS),
    "selectors": ((micro_screen(1, "Selectors", tuple(_selectors())),), SELECTOR_TAGS),
}


def objects() -> list[StyledObject]:
    """Return the objects of `PROJECTS`."""
    screens = [screen for found, _ in PROJECTS.values() for screen in found]
    return [obj for screen in screens for obj in screen.objects if isinstance(obj, StyledObject)]
