"""A project for C-more Micro that uses each setting of its types, and a comparison of two projects.

The tests of `write_micro` and the live test of EA1-PGM use both. Only shapes lie behind other objects.
`built` makes screens with `pycmore.ea9.build`, and the others are dataclasses. `expected` says what each
object must look like in EA1-PGM.
"""

from __future__ import annotations

import json
import tempfile
from collections.abc import Iterator
from dataclasses import replace
from enum import IntEnum
from pathlib import Path
from typing import Any

from pycmore.ea9 import _micro, build
from pycmore.ea9._container import MICRO
from pycmore.ea9._draw import Lines, hex_color
from pycmore.ea9._fonts import MICRO_FONTS, Font, _read_list, cell
from pycmore.ea9._object import get_field
from pycmore.ea9._panels import PANEL_EA3_4IN
from pycmore.ea9._records import ObjectRecord, ProjectRecord, parse_project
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
from pycmore.ea9.kinds.buttons import IndicatorButton
from pycmore.ea9.kinds.selectors import RadioButton, SelectorStyle, TagOption, TriStateSwitch
from pycmore.ea9.kinds.shapes import (
    Circle,
    Line,
    LineEnds,
    LineStart,
    LineStyle,
    Rectangle,
    RectangleStyle,
)
from pycmore.ea9.kinds.up_downs import _FORMATS, IncDecValue, StepOperation, UpDownStyle
from pycmore.ea9.objects import (
    Caption,
    ChangeScreen,
    EntryStyle,
    IndicatorLight,
    Label,
    NumericDisplay,
    NumericEntry,
    PushButton,
    Range,
    Scaling,
    Screen,
    ScreenObject,
    StaticText,
    StyledObject,
    ValueStyle,
    Visibility,
)
from pycmore.live._jet import JetDatabase
from pycmore.tags import Tag, TagDataType

from .ea9_candidates import click

T = TagDataType
LONG_NAME = "LONG " + "N" * 35  # 40 characters, the most that C-more Micro accepts.
SMALL, BOLD, ITALIC, LARGE = (
    Font("Arial", 9),
    Font("Arial", 10, bold=True),
    Font("Arial", 11, italic=True),
    Font("Arial", 14, bold=True, italic=True),
)


# `click` sets the protocol of a tag for C-more 9.03. `write_micro` sets the one of the project.
NUMBERS = [
    click("DS SIGNED", T.SIGNED_INT_16, "DS4500"),
    click("DD SIGNED", T.SIGNED_INT_32, "DD1000"),
    click("DH WORD", T.UNSIGNED_INT_16, "DH500"),
    click("DD UNSIGNED", T.UNSIGNED_INT_32, "DD12"),
    click("DS BCD", T.BCD_INT_16, "DS11"),
    click("DD BCD", T.BCD_INT_32, "DD13"),
    click("DF FLOAT", T.FLOATING_PT_32, "DF499"),
]
TAGS = [
    click("C BIT", T.DISCRETE, "C0123"),
    click("X BIT", T.DISCRETE, "X001"),
    click("Y BIT", T.DISCRETE, "Y002"),
    click(LONG_NAME, T.DISCRETE, "C2000"),
    Tag("INTERNAL BIT", T.DISCRETE),
    *NUMBERS,
    Tag("INTERNAL WORD", T.UNSIGNED_INT_16),
    click("TXT TEXT", T.ASCII_STRING, "TXT1", 40),
]
# The only size in points of each KOYO font, by the height of its characters in pixels.
KOYO_SIZES = {6: 5, 8: 6, 16: 12, 32: 24, 64: 48}
WHEN = Visibility(enabled=True, tag="DS SIGNED", condition=Condition.LESS_OR_EQUAL, value=7.0)


def _cell(number: int, columns: int = 4, height: int = 60) -> Rect:
    """Return the rectangle of cell *number* of a grid that fills the panel."""
    row, column = divmod(number, columns)
    width = 480 // columns
    return Rect(4 + width * column, 4 + (height + 6) * row, width - 8, height)


def _caption(number: int, text: str, font: Font = SMALL) -> Caption:
    """Return a caption with each setting that C-more Micro has. *number* chooses the values."""
    return Caption(
        text=text,
        text_color=number,
        back_color=100 + number,
        back_effect=16 + number % 4,
        font=font,
        alignment=Alignment(number % 9),
        text_blink=True,
    )


def _label(number: int, **values: Any) -> Label:
    positions = [(p, a) for p in LabelPosition for a in LabelAlignment]
    position, alignment = positions[number % len(positions)]
    text = f"Label {number}"
    colors = {"text_color": 20 + number, "back_color": 60 + number}
    return Label(
        shown=True, text=text, font=BOLD, position=position, alignment=alignment, **colors, **values
    )


def micro_screen(
    number: int, title: str, objects: tuple[ScreenObject, ...] = (), **more: Any
) -> Screen:
    """Return a screen for an EA3-T4CL. `write_micro` refuses a screen that names no panel."""
    return Screen(number, title, objects, panel=PANEL_EA3_4IN, **more)


def _buttons() -> Screen:
    objects: list[ScreenObject] = []
    pressed = [TAGS[0], *TAGS[2:5]]  # C-more cannot write to an input, X.
    for n, action in enumerate(ButtonAction):
        button = PushButton(
            f"PB {action.name}",
            _cell(n),
            frame=(1, 16, 25, 18)[n % 4],
            tag=pressed[n % len(pressed)].tag_name,
            action=action,
            object_style=ObjectStyle(n % 2),
            on=_caption(2 * n, f"On {n}"),
            off=_caption(2 * n + 1, f"Off {n}", ITALIC),
            label=_label(n),
            description=f"Description {n}",
        )
        objects.append(button)
    conditional = PushButton(
        "PB Condition",
        _cell(5),
        tag="C BIT",
        action=ButtonAction.MOMENTARY_ON,
        visibility=WHEN,
        off=Caption(text="Two\r\nlines", font=SMALL),
    )
    plain = PushButton("PB Plain", _cell(6), tag="C BIT")
    return micro_screen(1, "Buttons", (*objects, conditional, plain))


def _lamps() -> Screen:
    lamps = [
        IndicatorLight(
            f"IL {n}",
            _cell(n),
            frame=(0, 1, 16, 25, 18)[n % 5],
            tag="C BIT",
            object_style=ObjectStyle(n % 2),
            on=_caption(n + 2, f"On {n}", LARGE),
            off=_caption(n + 7, f"Off {n}"),
            label=_label(n),
            description=f"Lamp {n}",
            # Every comparison but equal, which is the default.
            visibility=replace(WHEN, condition=Condition(n)) if n else Visibility(),
        )
        for n in range(6)
    ]
    return micro_screen(2, "Lamps", tuple(lamps))


def _value(number: int) -> ValueStyle:
    return ValueStyle(
        text_color=number,
        back_color=110 + number,
        back_effect=32 + number % 4,
        font=(SMALL, BOLD, ITALIC, LARGE)[number % 4],
        text_blink=bool(number % 2),
    )


def _entries() -> Screen:
    objects: list[ScreenObject] = [
        NumericEntry(f"NE {n}", _cell(n), tag=tag.tag_name, value=_value(n), frame=1)
        for n, tag in enumerate(NUMBERS)
    ]
    full = NumericEntry(
        "NE Full",
        _cell(8, height=80),
        frame=25,
        tag="DH WORD",
        object_style=EntryStyle.KEYPAD,
        value=_value(8),
        justify=Justify.LEADING_ZEROS,
        total_digits=5,
        fractional_digits=2,
        comma_separator=True,
        prefix="Pre",
        suffix="Suf",
        use_decimal_point_tag=True,
        decimal_point_tag="INTERNAL WORD",
        use_display_tag=True,
        display_tag="DD SIGNED",  # Another data type than that of `tag`.
        label=_label(5),
        range=Range(enabled=True, minimum=1.0, maximum=250.5),
        scaling=Scaling(enabled=True, plc1=2.0, plc2=4000.0, display1=3.0, display2=100.0),
        visibility=WHEN,
        description="Every setting",
    )
    decimals = NumericEntry(
        "NE Decimals", _cell(7), tag="DF FLOAT", total_digits=6, fractional_digits=2
    )
    return micro_screen(3, "Entries", (*objects, full, decimals))


def _displays() -> Screen:
    objects: list[ScreenObject] = [
        NumericDisplay(
            f"ND {n}", _cell(n), tag=tag.tag_name, value=_value(n), justify=Justify(n % 3)
        )
        for n, tag in enumerate(NUMBERS)
    ]
    full = NumericDisplay(
        "ND Full",
        _cell(8, height=80),
        frame=16,
        tag="DD UNSIGNED",
        value=_value(9),
        justify=Justify.TRAILING_SPACES,
        total_digits=8,
        fractional_digits=3,
        comma_separator=True,
        prefix="<",
        suffix=">",
        use_decimal_point_tag=True,
        decimal_point_tag="DH WORD",
        label=_label(3),
        scaling=Scaling(enabled=True, plc1=5.0, plc2=6000.0, display1=7.0, display2=80.0),
        visibility=WHEN,
        description="Every setting",
    )
    decimals = NumericDisplay(
        "ND Decimals", _cell(7), tag="DH WORD", total_digits=5, fractional_digits=1
    )
    return micro_screen(4, "Displays", (*objects, full, decimals))


def _texts() -> Screen:
    def texts(n: int) -> Caption:
        return replace(_caption(n, f"Text {n}"), text_blink=False)

    objects: list[ScreenObject] = [
        StaticText(f"ST {n}", _cell(n), frame=(0, 16, 25, 18)[n % 4], content=texts(n))
        for n in range(4)
    ]
    objects.append(
        StaticText(
            "ST Full",
            _cell(4),
            content=Caption(text=("One", *(f"Language {n}" for n in range(2, 10))), font=SMALL),
            advanced=True,
            visibility=WHEN,
            description="Every setting",
        )
    )
    objects += [
        ChangeScreen(f"SB {n}", _cell(4 + n), screen=n, content=Caption(text=str(n), font=SMALL))
        for n in range(1, 7)
    ]
    objects.append(
        ChangeScreen(
            "SB Full",
            _cell(11),
            frame=16,
            screen=2,
            content=_caption(5, "Every setting"),
            visibility=WHEN,
            description="Every setting",
        )
    )
    return micro_screen(5, "Texts and screen buttons", tuple(objects))


def _shapes() -> Screen:
    corners = {
        RectangleStyle.ROUNDED: 12.0,
        RectangleStyle.TRAPEZOID: 0.25,
        RectangleStyle.PARALLELOGRAM: 0.25,
    }
    objects: list[ScreenObject] = [
        Rectangle(
            f"BX {style.name}",
            _cell(n),
            object_style=style,
            corner=corners.get(style),
            sides=6 if style is RectangleStyle.POLYGON else None,
            line_width=1 + n % 4,
            line_color=16 + n,
            on_color=(32, 50, 80, 24, 100)[n],
            fill=True,
        )
        for n, style in enumerate(RectangleStyle)
    ]
    objects += [
        Rectangle(
            "BX Condition",
            _cell(6),
            on_color=50,
            line_style=LineStyle.SOLID,
            line_color=16,
            visibility=WHEN,
            description="Every setting",
        ),
        Rectangle("BX Empty", _cell(7), fill=False, line_color=16, line_width=2),
        # `box(look="triangle")` writes this one.
        Rectangle(
            "BX TRIANGLE",
            _cell(5),
            object_style=RectangleStyle.TRAPEZOID,
            corner=0.5,
            line_color=16,
            on_color=24,
            fill=True,
        ),
        Circle("CI Round", _cell(8), on_color=33, line_color=16, line_width=2, fill=True),
        Circle(
            "CI Full",
            _cell(9),
            ellipse=True,
            on_color=50,
            line_color=16,
            line_style=LineStyle.SOLID,
            fill=True,
            visibility=WHEN,
            description="Every setting",
        ),
        Circle("CI Empty", _cell(14), fill=False, line_color=16, line_width=2),
        Line(
            "LN Down",
            _cell(10),
            line_color=16,
            line_width=2,
            ends=LineEnds.END,
            turn=LineStart.TOP_LEFT,
        ),
        Line(
            "LN Up",
            _cell(12),
            line_color=16,
            line_width=2,
            ends=LineEnds.START,
            turn=LineStart.TOP_RIGHT,
        ),
        Line(
            "LN Back",
            _cell(13),
            line_color=16,
            line_width=2,
            ends=LineEnds.END,
            turn=LineStart.BOTTOM_RIGHT,
        ),
        # The angle turns this line into the cell below it, so nothing else lies there.
        Line(
            "LN Full",
            _cell(11),
            line_color=50,
            line_width=1,
            line_style=LineStyle.DASH,
            ends=LineEnds.BOTH,
            turn=LineStart.BOTTOM_LEFT,
            angle=90,
            visibility=WHEN,
            description="Every setting",
        ),
        Line("LN Level", Rect(4, 268, 470, 1), line_color=33, line_width=4, fixed=True),
    ]
    return micro_screen(6, "Shapes", tuple(objects))


def _selectors() -> Screen:
    """Return a screen with `selector` objects that have an Off."""
    selectors = [
        TriStateSwitch(
            f"TS {n}",
            Rect(4 + 240 * (n % 2), 4 + 90 * (n // 2), 228, 86),
            frame=(1, 16, 0, 25, 18)[n],
            tags=(None, "C BIT", "INTERNAL BIT"),
            object_style=SelectorStyle(n == 4),
            texts=(f"Off {n}", f"Hand {n}", ("Auto", *(f"Language {k}" for k in range(2, 10)))),
            font=SMALL,
            alignment=Alignment(n),
            on=replace(_value(n), font=None, back_blink=True),
            off=replace(_value(n + 10), font=None, back_blink=True),
            label=_label(n, back_effect=16 + n % 4),
            visibility=WHEN if n == 1 else Visibility(),
            description=f"Selector {n}",
        )
        for n in range(5)
    ]
    return micro_screen(10, "Selectors", tuple(selectors))


def _controls() -> Screen:
    """Return a screen with the buttons with a lamp, the up and down buttons and the radio buttons."""
    seen: Any = {"visibility": WHEN, "description": "Every setting"}
    none: Any = {}
    lamps = [
        IndicatorButton(
            f"LB {action.name}",
            _cell(n, columns=5),
            frame=(1, 16, 25, 18)[n % 4],
            tag="C BIT",
            lamp="X BIT",
            action=action,
            object_style=ObjectStyle(n % 2),
            on=_caption(2 * n, f"On {n}"),
            off=_caption(2 * n + 1, "F" * 40 if n == 4 else f"Off {n}"),
            label=_label(n),
            **(seen if n == 1 else none),
        )
        for n, action in enumerate(ButtonAction)
    ]
    # Each data type. The last one has two buttons and no text.
    up_downs = [
        IncDecValue(
            f"UD {n}",
            _cell(5 + n, columns=5),
            frame=(0, 1, 16, 25, 18)[n % 5],
            read_tag=tag.tag_name,
            write_tag=tag.tag_name,
            object_style=UpDownStyle(n == 6),
            data_type=_FORMATS[T(tag.data_type)],
            operation=StepOperation(n % 2),
            add_amount=1.0 + n,
            subtract_amount=1.0 + n % 3,
            content=Caption(back_effect=16)
            if n == 6
            else replace(_caption(n, f"{n}"), back_blink=True),
            label=_label(n, back_effect=16 + n % 4),
            range=Range(enabled=True, minimum=0.0 + n, maximum=90.0 + n) if n % 2 else Range(),
            **(seen if n == 1 else none),
        )
        for n, tag in enumerate(NUMBERS)
    ]
    counts = (2, 3, 16)
    radios = [
        RadioButton(
            f"SE {n}",
            Rect((244, 4, 124)[n], (136, 204, 204)[n], (232, 112, 352)[n], 62),
            frame=(16, 25, 18)[n],
            tag_option=TagOption.WORD_TAG,
            button_count=count,
            tags=("DH WORD",),
            object_style=SelectorStyle((2, 0, 0)[n]),
            back_color=40 + n,
            back_effect=16 + n,
            on_texts=tuple(f"N{k}" for k in range(count)),
            off_texts=tuple(f"F{k}" for k in range(count)),
            on=replace(_caption(n, "x"), text=None, back_blink=True),
            off=replace(_caption(n + 9, "x"), text=None, back_blink=True),
            label=_label(n + 2, back_effect=16 + n),
            **(seen if n == 1 else none),
        )
        for n, count in enumerate(counts)
    ]
    return micro_screen(11, "More controls", (*lamps, *up_downs, *radios))


def _fills() -> Screen:
    """Return a screen with a text for each fill effect. Each text shows the number of its effect."""
    texts = [
        StaticText(
            f"ST {effect}",
            _cell(n, columns=10, height=36),
            frame=0,
            content=Caption(str(effect), 0, 33, effect, SMALL),
        )
        for n, effect in enumerate(_micro._EFFECTS)
    ]
    return micro_screen(9, "Fill effects", tuple(texts))


def fill() -> None:
    """Add an object of each type with the functions that every panel has."""
    with build.row():
        build.button("Start", tag="C BIT", role="start", width=136, height=76)
        build.lamp("Running", tag="Y BIT", width=136, height=76)
        build.screen_button("Back", to=1, width=136, height=76)
    with build.row():
        build.numeric_entry("Speed", tag="DS SIGNED", limits=(0, 1800), width=140)
        build.numeric_display("Flow", tag="DF FLOAT", width=140)
        build.text("Pump 1", visible=build.when("DS SIGNED", ">", 5))


def built() -> tuple[Screen, ...]:
    with build.panel(build.PANEL_EA3_4IN) as hmi:
        with build.screen(7, "From the builder"):
            fill()
        with build.screen(8, "Shapes from the builder"):
            with build.row():
                with build.group("Pump 1"), build.row():
                    build.button("Start", tag="C BIT", role="start", width=130)
                    build.lamp("Running", tag="Y BIT", width=130)
                with build.column():
                    build.box(width=60, height=40)
                    # EA1-PGM shows only ON or OFF for a Discrete tag, so pycmore writes "equal to 0".
                    build.box(visible=build.when("C BIT", "!=", 1), width=60, height=40)
                    build.circle(role="fault", visible="X BIT", width=60, height=40)
                    build.line(width=60)
    return hmi.screens


def screens() -> tuple[Screen, ...]:
    own = (_buttons(), _lamps(), _entries(), _displays(), _texts(), _shapes())
    return (*own, *built(), _fills(), _selectors(), _controls())


def pages(screen: Screen) -> list[Screen]:
    """Return copies of *screen* that have its objects in the part that a picture of EA1-PGM shows.

    That part is 245 pixels wide. An object that is wider starts at the left of a page. Each copy has the
    number 1, because EA1-PGM shows the screen with the lowest number.
    """
    found, left = [], [obj for obj in screen.objects if isinstance(obj, StyledObject)]
    while left:
        start = min(obj.rect.x for obj in left)
        here = [o for o in left if o.rect.width > 240 or o.rect.right <= start + 240]
        left = [obj for obj in left if obj not in here]
        shift = max(start - 4, 0)
        moved = (replace(o, rect=replace(o.rect, x=max(o.rect.x - shift, 0))) for o in here)
        found.append(replace(screen, number=1, objects=tuple(moved)))
    return found


def font_pages() -> list[Screen]:
    """Return screens that show each font of C-more Micro, in the part that a picture shows.

    The text of a KOYO font is its size in pixels, so the picture shows whether each character has it.
    """
    found: list[list[StaticText]] = [[]]
    y = 4
    for name in MICRO_FONTS.text:
        pixels = cell(name)
        font = Font(name, 20 if pixels is None else KOYO_SIZES[pixels[1]])
        text = f"{pixels[0]}x{pixels[1]}" if pixels else "12.5"
        height = Lines((text,), font).line_height + 12
        if y + height > 260:
            found.append([])
            y = 4
        caption = Caption(text=text, text_color=0, back_color=15, font=font)
        found[-1].append(StaticText(name, Rect(4, y, 236, height), content=caption))
        y += height + 4
    return [micro_screen(1, "Fonts", tuple(objects)) for objects in found]


# The names of the frames in EA1-PGM, if their numbers follow the list in its dialog.
_FRAMES: dict[Any, str] = {
    None: "the default",
    0: "None",
    1: "Theme",
    16: "Line",
    25: "Button-2",
    18: "Button-3",
}
# What the picture cannot show, by the name of the field or of its group. `off` is the look while the
# bit is off. EA1-PGM shows a button and a lamp as they are while the bit is on.
_UNSEEN = {"name", "description", "action", "visibility", "range", "scaling", "tag", "screen"}
_UNSEEN |= {"decimal_point_tag", "display_tag", "text_blink", "shown", "frame", "advanced"}
_UNSEEN |= {
    "lamp",
    "read_tag",
    "write_tag",
    "data_type",
    "add_amount",
    "subtract_amount",
    "tag_option",
}
_UNSEEN |= {"tags", "operation", "rollover"}
_UNSEEN |= {"use_decimal_point_tag", "use_display_tag", "keypad", "fixed", "off"}


def _effects() -> dict[str, str]:
    table = Path(__file__).resolve().parents[1] / "devtools" / "ea9_settings.json"
    return json.loads(table.read_text(encoding="utf-8"))["lists"]["fill effects"]


def expected(screen: Screen) -> list[str]:
    """Return a line for each object of *screen* that says what it must look like in EA1-PGM.

    A line has only what the picture of the editor can show. The colors are those of the palette, and the
    fill effects have their names in the EA9 editor.
    """
    effects = _effects()
    color = _micro.background(screen.settings)
    lines = [f"Page: {'the default color' if color is None else hex_color(color)}"]
    for obj in screen.objects:
        assert isinstance(obj, StyledObject)
        seen = []
        if "frame" in {prop.path for prop in obj.SETTINGS}:
            seen.append(f"frame {_FRAMES[obj.frame]}")
        unfilled = getattr(obj, "fill", None) is False
        for path, _, value in obj.items():
            field = path.rpartition(".")[2]
            if _UNSEEN & {field, path.partition(".")[0]} or (path == "on_color" and unfilled):
                continue
            # The decimals then come from a tag, and the editor does not know its value.
            if path == "fractional_digits" and getattr(obj, "use_decimal_point_tag", False):
                continue
            if field == "justify":
                # The number fills its digits, so zeros before it look the same as spaces.
                side = "left" if value == Justify.TRAILING_SPACES else "right"
                seen.append(f"the number at the {side}")
                continue
            if field.endswith("_color"):
                if isinstance(value, tuple):
                    value = f"#{bytes(value).hex().upper()}"
                else:
                    value = "none" if value == 255 else hex_color(value)
            elif field == "back_effect":
                value = effects[str(value)]
            elif isinstance(value, IntEnum):
                value = value.name
            elif isinstance(value, Font):
                styles = [style for style in ("bold", "italic") if getattr(value, style)]
                value = " ".join([value.name, str(value.size), *styles])
            elif isinstance(value, tuple):
                value = repr(value[0])
            elif isinstance(value, str):
                value = repr(value)
            seen.append(f"{path} {value}")
        rect = obj.rect
        where = f"at ({rect.x}, {rect.y}), {rect.width} x {rect.height}"
        lines.append(f"{type(obj).__name__} {obj.name!r} {where}: {', '.join(seen)}")
    return lines


# EA1-PGM calculates the edges of the area inside the frame.
_RECALCULATED = {0x3772, 0x3773, 0x3774, 0x3775, 0x377B, 0x377C, 0x377D}
# It also calculates the size of each picture, and the stored points of a trend.
_RECALCULATED |= {0x42C9, 0x42D0, 0xC2DD, 0x335B}
# In a copy of a sample, EA1-PGM saved other values of these in each run, for a rectangle that has no bit.
# So a difference counts only if the first file has the setting.
_UNSET_MEMORY = {"0x30d8", "0x36bc"}
_NAME = 0x61F6
# EA1-PGM saves an object without a setting that has its default. We opened such files again, and their
# pictures were the same as before. A picture cannot show 0x2673, 0x23EB, 0x53EC, 0x5354, 0x30DD and
# 0x30DE: the action, the condition and its value, the lowest number of a range, and two colors that a
# button or a lamp has while its bit is off. For these, the only evidence of the default is that EA1-PGM
# leaves the value out. `test_the_comparison_notices_each_lost_setting` checks that the candidate also has
# another value of each setting, so a setting that EA1-PGM always drops is a difference.
_DEFAULTS: dict[int, Any] = {
    **dict.fromkeys((0x225D, 0x23EB, 0x2452, 0x2673, 0x2674, 0x26B6, 0x328D), 0),
    **dict.fromkeys((0x30D6, 0x30D9, 0x30DB, 0x30DD, 0x30EE), 0),
    **dict.fromkeys((0x2683, 0x26B8, 0x36A5, 0x36BA), 1),
    **dict.fromkeys((0x225C, 0x228F, 0x2294), 4),
    **dict.fromkeys((0x30DA, 0x30DE), 12),
    0x2684: 3,
    0x5354: 0.0,
    0x53EC: 1.0,
}
# The defaults that differ in one type, or that only one type has.
_DEFAULTS_OF: dict[str, dict[int, Any]] = {
    "AnalogMeter": {
        **dict.fromkeys((0x1321, 0x1324, 0x1327, 0x132A, 0x168F, 0x1693), True),
        **dict.fromkeys((0x2322, 0x2325, 0x2328, 0x232B, 0x30CD), 0),
        0x3692: 3,
    },
    "BarGraph": {0x1693: True, 0x16F6: True, 0x30CD: 0},
    "IncDecValue": {0x267D: 0, 0x267E: 0, 0x567F: 1.0, 0x5680: 1.0, 0x5355: 65535.0},
    "LineGraph": {
        **dict.fromkeys((0x12F5, *range(0x12F8, 0x12FB)), True),
        **dict.fromkeys((0x12FC, *range(0x12FF, 0x1302)), True),
        **dict.fromkeys((0x267D, 0x269D, 0x269F, 0x26A0, 0x325B, 0x3686), 0),
        **{0x30C9: 15, 0x30E6: 0, 0x30E7: 0, 0x30E8: 0, 0x5355: 100.0},
        **{0x32F6: 9, 0x32F7: 0, 0x32FD: 2, 0x32FE: 2, 0x3694: 2, 0x235C: 10, 0x369E: 60},
    },
    "RadioButton": {0x2675: 2, 0x2676: 1, 0x30C9: 12, 0x30DE: 16, 0x3686: 0},
    "ScreenSelector": {0x1730: True, 0x2733: 1, 0x2734: 2},
}
_ONE = dict.fromkeys((0x92D4, 0x92D5, 0x92D9), ((0, True),)) | {
    0xB118: ((0, 255),),
    0x473C: 0xFFFFFF,
}
_BOTH = {
    **dict.fromkeys((0x12C4, 0x12C5, 0x12C8, 0x12CB, 0x12CC, 0x12CF), True),
    **{0x30E0: 255, 0x30E1: 255, 0x473C: 0xFFFFFF, 0x473D: 0xFFFFFF},
}
_DEFAULTS_OF |= {
    "StaticBitmap": _ONE,
    "DynamicBitmap": _BOTH,
    "BitmapButton": _BOTH,
    "MultiStateBitmap": {0x26A1: 0},
}
# EA1-PGM leaves these out for the first picture of a MultiStateBitmap, and only for that one.
_FIRSTS = {0xC2D1: 0, 0x92D4: False, 0x92D5: False, 0x92D9: True, 0xC2DA: 0xFFFFFF}
# It adds these for each of its other pictures.
_FOR_EACH = {0xA2D6: 4, 0xB74C: 0, 0xB74D: 0, 0xE2DB: ""}
_DEFAULT_FRAMES = {
    "PushButton": 0,
    "IndicatorButton": 0,
    "ScreenChangePushButton": 0,
    "GraphicIndicatorLight": 0,
}  # The theme for a button, and none for a drawing. In the other types it is 1.
# EA1-PGM adds these if an object does not have them.
_ADDED: dict[int, Any] = {
    **dict.fromkeys((0x312D, 0x312E, 0x312F, 0x3132), ("Arial", 9, 0)),
    0x56C1: 0.25,  # The corner, for a polygon.
}
_FONTS = {0x312D, 0x312E, 0x312F, 0x3132}
_TAGS = {0x3065, 0x3066, 0x3067, 0x306A, 0x306B, 0x306C, 0x306D, 0x3073, 0x307D}


def tag_rows(project: ProjectRecord) -> dict[int, dict[str, Any]]:
    """Return the rows of the table `Tag`, by `TagID`."""
    section = project.sections[6]
    assert section is not None
    with tempfile.TemporaryDirectory(prefix="pycmore-") as folder:
        path = Path(folder) / "tags.mdb"
        path.write_bytes(section[48:])
        rows = JetDatabase(path).query("SELECT * FROM Tag").dicts()
    return {int(row["TagID"]): row for row in rows}


def _settings(
    obj: ObjectRecord, tags: dict[int, dict[str, Any]], fonts: dict[Any, Any]
) -> dict[str, Any]:
    """Return the settings of *obj* by ID, with the name of each tag and the font of each number."""
    found: dict[str, Any] = {"type": obj.type_name, "rect": obj.rect}
    for item in obj.properties:
        value: Any = item.value
        if item.id in _TAGS:
            value = tags[value]["TagName"]
        elif item.id in (0xD57C, 0xA57D):
            # EA1-PGM leaves out a 0 of the numbers and of the data types of a recipe button.
            value = tuple(pair for pair in value if pair[1])
        elif item.id == 0xB0CF:
            # EA1-PGM leaves out the color of a line of a trend if it is 16 times the position of the line.
            value = tuple((at, color) for at, color in value if color != 16 * at)
        elif item.id in (0xB08D, 0xB085, 0xB095):
            value = tuple((at, tags[number]["TagName"]) for at, number in value)
        elif item.id in _FONTS:
            value = fonts[value]
        elif obj.type_name == "MultiStateBitmap" and isinstance(value, tuple):
            # EA1-PGM saves other back effects each time.
            if item.id == 0xB2D8 or {each for _, each in value} == {_FOR_EACH.get(item.id)}:
                continue
            if item.id in _FIRSTS:
                value = tuple(pair for pair in value if pair != (0, _FIRSTS[item.id]))
                if not value:
                    continue
        found[f"{item.id:#06x}"] = value
    return found


def _by_name(project: ProjectRecord) -> dict[int, dict[str, dict[str, Any]]]:
    first = project.sections[0]
    assert first is not None
    fonts = {entry.number: (entry.name, entry.size, entry.flags) for entry in _read_list(first)[0]}
    tags = tag_rows(project)
    result: dict[int, dict[str, dict[str, Any]]] = {}
    for screen in project.screens:
        # EA1-PGM sets byte 5 to the number of numeric entries.
        settings = (screen.settings[:5] + screen.settings[6:]).hex()
        # The order decides which object lies behind another one.
        order = [obj.name for obj in screen.objects]
        about = {
            "title": screen.title,
            "note": screen.note,
            "settings": settings,
            "order": order,
        }
        objects = {str(obj.name): _settings(obj, tags, fonts) for obj in screen.objects}
        assert len(objects) == len(screen.objects)
        result[screen.number] = {"": about, **objects}
    return result


def _tags_by_name(project: ProjectRecord) -> dict[str, dict[str, Any]]:
    # The number of a tag can change, so it does not count.
    return {
        str(row["TagName"]): {k: v for k, v in row.items() if k != "TagID"}
        for row in tag_rows(project).values()
    }


def differences(written: bytes, saved: bytes) -> list[str]:
    """Return a line for each setting and each tag that differs between two `.mgp` files.

    It compares screens by number, objects and tags by name, and the numbers of tags and fonts by what
    they stand for. It also compares the order of the objects of each screen. It leaves out what EA1-PGM
    calculates, a default that only one file has, and 0x30D8 and 0x36BC of an object if the first file
    does not have them.
    """
    first, second = parse_project(written, MICRO), parse_project(saved, MICRO)
    return [
        *_compare("tag", _tags_by_name(first), _tags_by_name(second)),
        *_compare_screens(_by_name(first), _by_name(second)),
    ]


def _compare_screens(first: dict[int, Any], second: dict[int, Any]) -> Iterator[str]:
    if first.keys() != second.keys():
        yield f"screens {sorted(first)} -> {sorted(second)}"
    for number in sorted(first.keys() & second.keys()):
        yield from _compare(f"screen {number}", first[number], second[number])


def _compare(
    what: str, first: dict[str, dict[str, Any]], second: dict[str, dict[str, Any]]
) -> Iterator[str]:
    skipped = {f"{key:#06x}" for key in _RECALCULATED}
    for name in sorted(first.keys() | second.keys()):
        if name not in first or name not in second:
            yield f"{what} {name!r}: only in the {'second' if name in second else 'first'} file"
            continue
        one, two = first[name], second[name]
        unset = _UNSET_MEMORY - one.keys()
        for key in sorted((one.keys() | two.keys()) - skipped - unset):
            if key not in two and _is_default(key, one):
                continue
            if key not in one and _is_added(key, two[key]):
                continue
            if key == "0xb731" and key not in one and one.get("0x1730", True):
                continue  # A list of all screens. EA1-PGM saves their numbers too.
            if key not in one or key not in two or one[key] != two[key]:
                yield f"{what} {name!r}: {key} {one.get(key)!r} -> {two.get(key)!r}"


def _is_default(key: str, settings: dict[str, Any]) -> bool:
    """Return True if EA1-PGM leaves out the setting *key* of an object with *settings*."""
    if not key.startswith("0x"):
        return False
    if key == "0x21fb":
        return settings[key] == _DEFAULT_FRAMES.get(settings["type"], 1)
    known = _DEFAULTS | _DEFAULTS_OF.get(settings["type"], {})
    return int(key, 16) in known and settings[key] == known[int(key, 16)]


def _is_added(key: str, value: Any) -> bool:
    return key.startswith("0x") and int(key, 16) in _ADDED and value == _ADDED[int(key, 16)]


def unnoticed_losses(project: bytes) -> list[str]:
    """Return each setting of *project* whose loss `differences` would not report.

    For each type and each setting, it compares *project* with a copy in which no object of that type has
    the setting. It leaves out a setting for which pycmore writes only the default.
    """
    first = _by_name(parse_project(project, MICRO))
    kinds = {kind.name: kind for kind in _micro.TYPES.values()}
    used = {
        (obj["type"], key)
        for objects in first.values()
        for obj in objects.values()
        for key in obj
        if key.startswith("0x")
    }
    found = []
    for name, key in sorted(used):
        values = _micro._values(kinds[name], int(key, 16)) or {}
        if values and all(_is_default(key, {"type": name, key: v}) for v in values.values()):
            continue
        second = {
            number: {
                each: {k: v for k, v in obj.items() if k != key or obj.get("type") != name}
                for each, obj in objects.items()
            }
            for number, objects in first.items()
        }
        if not list(_compare_screens(first, second)):
            found.append(f"{name} {key}")
    return found


def unused_settings() -> dict[str, set[str]]:
    """Return the fields of each type that a caller can set and no object of `screens` sets."""
    found: dict[str, set[str]] = {}
    for screen in screens():
        for obj in screen.objects:
            assert isinstance(obj, StyledObject)
            name = type(obj).__name__
            known = _micro.TYPES[name]
            left = found.setdefault(name, {p.path for p in obj.SETTINGS if known.accepts(p.id)})
            left -= {p.path for p in obj.SETTINGS if p.rule.is_set(get_field(obj, p.path))}
    return found
