"""The controls that change a number without a keypad: `up_down` and `thumbwheel`."""

from __future__ import annotations

import math
from collections.abc import Iterator, Mapping
from dataclasses import KW_ONLY, dataclass, field, replace
from decimal import Decimal
from enum import IntEnum
from typing import TYPE_CHECKING, Any, ClassVar, Self, Unpack

from ...tags import Tag, TagDataType
from .._arguments import in_build
from .._calls import Call, Common, adds
from .._draw import (
    CAN_BE_EMPTY,
    DEFAULT_FONT,
    FRAME_NONE,
    FRAME_SIMPLE,
    LIGHT_GRAY,
    WHITE,
    Box,
    Canvas,
    Face,
    Lines,
    add_text,
    between_sides,
    box_inside,
    draw_control,
    hex_color,
    rect_element,
    shade,
    stroke_element,
    text_edges,
    text_lines,
)
from .._fonts import Font
from .._object import (
    Caption,
    Label,
    ProjectContents,
    Shows,
    StyledObject,
    ValueStyle,
    colored,
    with_fields,
)
from .._rect import Rect
from .._schema import (
    COLOR,
    EFFECT,
    END,
    FLAG,
    FONT,
    FRAME_TYPE,
    LABEL,
    NAME,
    NO_INTERLOCK,
    NUMBER,
    NUMERIC,
    ON_OFF,
    PASSWORD,
    VISIBILITY,
    WHOLE_NUMBERS,
    Int,
    Prop,
    TagRef,
    TagTypes,
    choice,
    content_rows,
    group,
    rows,
    tag_row,
)
from .._values import shown
from .._warned import NAME as OBJECT
from .._warned import Flaw
from ._scales import BUTTON
from .numbers import (
    LIMITS_IN_TAG,
    RANGE,
    MoreDigits,
    Range,
    few_digits,
    is_number,
    number_problem,
    range_of_settings,
    range_problems,
    set_limits,
    too_long,
)

if TYPE_CHECKING:
    from .._settings import ThumbwheelSettings, UpDownSettings
    from ..themes import Theme

__all__ = [
    "IncDecValue",
    "NumberArea",
    "NumberFormat",
    "StepOperation",
    "UpDownStyle",
    "Thumbwheel",
    "ThumbwheelStyle",
    "WheelArea",
    "WheelFrame",
    "WheelMark",
    "up_down",
    "thumbwheel",
]


class UpDownStyle(IntEnum):
    """One button with the text of `content`, or two buttons with triangles and no text.

    `"one_button"` only adds or only subtracts, as `operation` says.
    """

    ONE_BUTTON = 0
    UP_DOWN = 1


class StepOperation(IntEnum):
    """What the button of an `up_down` with one button does."""

    ADD = 0
    SUBTRACT = 1


class NumberFormat(IntEnum):
    """How an `up_down` or a thumbwheel reads and writes the number of its tag."""

    SIGNED = 0
    UNSIGNED = 1
    OCTAL = 2
    HEX = 3
    BCD = 4
    FLOATING_POINT = 5


class ThumbwheelStyle(IntEnum):
    """What a press on a thumbwheel does.

    `"popup"` opens a larger thumbwheel with Enter and Cancel. With `"enter"` the wheels turn in place,
    and Enter writes the number. With `"direct"` each press writes the number.
    """

    POPUP = 0
    ENTER = 1
    DIRECT = 2


class WheelMark(IntEnum):
    """The marks on the buttons of a thumbwheel."""

    TRIANGLE = 0
    PLUS_MINUS = 1


class WheelFrame(IntEnum):
    """The frame of a part of a thumbwheel. `"line"` is a line in the color `frame_color`."""

    FRAME = 0
    LINE = 1
    NONE = 2


@dataclass(frozen=True)
class WheelArea:
    """The upper or the lower buttons of a thumbwheel."""

    mark_color: int | None = None
    back_color: int | None = None
    back_effect: int | None = None
    frame: WheelFrame | None = None
    frame_color: int | None = None


@dataclass(frozen=True)
class NumberArea:
    """The digits of a thumbwheel."""

    text_color: int | None = None
    back_color: int | None = None
    back_effect: int | None = None
    font: Font | None = None
    text_blink: bool = False
    frame: WheelFrame | None = None
    frame_color: int | None = None


# How C-more reads the number of a tag of each data type.
_FORMATS = {
    TagDataType.SIGNED_INT_16: NumberFormat.SIGNED,
    TagDataType.SIGNED_INT_32: NumberFormat.SIGNED,
    TagDataType.UNSIGNED_INT_16: NumberFormat.UNSIGNED,
    TagDataType.UNSIGNED_INT_32: NumberFormat.UNSIGNED,
    TagDataType.BCD_INT_16: NumberFormat.BCD,
    TagDataType.BCD_INT_32: NumberFormat.BCD,
    TagDataType.FLOATING_PT_32: NumberFormat.FLOATING_POINT,
}


# What C-more Micro 4.51 shows on an `up_down` with one button and no text.
_NO_TEXT = "Up Button"
_BUTTON_GRAY = 12  # The color of the two buttons in C-more's simulator.


def _format_problem(data_type: NumberFormat | None, tag: Tag | None) -> str | None:
    """Return why the field `data_type` does not fit *tag*, or None."""
    fitting = _FORMATS.get(tag.data_type) if tag is not None else None
    if tag is None or data_type is None or fitting is None or data_type == fitting:
        return None
    if fitting == NumberFormat.UNSIGNED and data_type in (NumberFormat.OCTAL, NumberFormat.HEX):
        return None
    return (
        f"data_type is {shown(data_type)}. The tag {tag.tag_name!r} is of the type {tag.data_type}. "
        f"Leave out data_type, or pass {shown(fitting)}."
    )


@dataclass(frozen=True)
class IncDecValue(StyledObject):
    """Two buttons that add to a number and subtract from it, or one button that does one of them.

    C-more adds to the number of `read_tag` and writes the sum to `write_tag`. If `read_tag` is
    None, `write_ea9` writes `write_tag` for both. If `data_type` is None, `write_ea9` writes the
    one that fits the tag.

    With two buttons, C-more draws black triangles on gray. Of `content`, only `back_effect`
    and `back_blink` then have an effect.

    With a `rollover` of False, C-more turns both of its rollover options off. With True, it turns
    on only the one for a number that goes up. With None, it turns on both.

    `write_ea9` refuses these:

    - The two tags have different data types, or `data_type` does not fit them.
    - An amount is not above 0, or does not fit the data type.
    - The range is on, and it has no numbers, or they do not fit the data type.
    - An interlock is in `extra`, because C-more drops it.

    `write_ea9` refuses every `password`, because pycmore cannot set the password group of an object yet.
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *rows(
            ("read_tag", 0x306A, TagRef(NUMERIC, needed=False, writes=False)),
            ("write_tag", 0x306B, TagRef(NUMERIC, needed=True, writes=True)),
            ("object_style", 0x2674, choice(UpDownStyle)),
            ("data_type", 0x267D, choice(NumberFormat)),
            ("operation", 0x267E, choice(StepOperation)),
            ("add_amount", 0x567F, NUMBER),
            ("subtract_amount", 0x5680, NUMBER),
            ("rollover", 0x1749, ON_OFF),
        ),
        *content_rows(40),
        *LABEL,
        *RANGE,
        *VISIBILITY,
        *PASSWORD,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = ("secondary",)
    REFUSED_EXTRA: ClassVar[Mapping[int, str]] = NO_INTERLOCK
    PLACEHOLDERS: ClassVar[frozenset[str]] = frozenset({_NO_TEXT})
    PRESSABLE: ClassVar[bool] = True
    DRAWN: ClassVar[frozenset[str]] = frozenset({"object_style"})
    # The tags, and what a press does to the number. An `up_down` does not show the number.
    NO_LOOK: ClassVar[frozenset[str | int]] = frozenset(
        {"read_tag", "write_tag", "data_type", "add_amount", "subtract_amount", "rollover"}
        | {prop.path for prop in RANGE}
    )

    IN_TAG: ClassVar[Mapping[str, str]] = dict.fromkeys(
        (*LIMITS_IN_TAG, "add_amount", "subtract_amount"), "write_tag"
    )

    _: KW_ONLY
    read_tag: str | None = None
    write_tag: str | None = None
    object_style: UpDownStyle | None = UpDownStyle.UP_DOWN
    data_type: NumberFormat | None = None
    operation: StepOperation | None = None
    add_amount: float | None = 1
    subtract_amount: float | None = 1
    rollover: bool | None = False
    content: Caption = field(default_factory=Caption)
    label: Label = field(default_factory=Label)
    range: Range = field(default_factory=Range)
    password: bool = False

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        return {
            "frame": theme.frame,
            **colored("content", theme.colors(role), theme.button_font),
        }

    def tag_copies(self) -> Iterator[tuple[str, str]]:
        # The tag gets the other number with a step added, so the point is at the same place.
        if self.read_tag and self.write_tag and self.read_tag != self.write_tag:
            yield self.read_tag, self.write_tag

    def problems(self, project: ProjectContents) -> Iterator[str]:
        tag = self.known_tag(project, "write_tag")
        read = self.known_tag(project, "read_tag")
        if tag is not None and read is not None and tag.data_type != read.data_type:
            yield (
                f"read_tag is {self.read_tag!r}, a tag of the type {read.data_type}. Pass a tag of "
                f"the type of {tag.tag_name!r}, {tag.data_type}."
            )
        if problem := _format_problem(self.data_type, tag):
            yield problem
        amounts = {"add_amount": self.add_amount, "subtract_amount": self.subtract_amount}
        if self.add_amount == self.subtract_amount:
            del amounts["subtract_amount"]  # One problem is enough for the same number.
        for path, value in amounts.items():
            if value is not None and value <= 0:
                yield f"{path} is {shown(value)}. Pass a number above 0.{in_build('step')}"
            elif problem := number_problem(path, value, tag, "step"):
                yield problem
        if self.range.enabled:
            yield from range_problems(self.range, tag)
        if project.micro and self.rollover is None:
            yield (
                "rollover is None. C-more 9.03 then goes on at the other end, and a C-more Micro stops at "
                "each end. Pass False."
            )

    def number_warnings(self, project: ProjectContents) -> Iterator[str]:
        yield from super().number_warnings(project)
        if project.micro and self.object_style != UpDownStyle.UP_DOWN and not self.content.text:
            text = 'settings={"content.text": "Faster"}'
            said = (
                f"has one button without a text. C-more Micro then shows {_NO_TEXT!r} on it, whatever the button "
                f"does. Pass a text, such as {text}."
            )
            short = f"{OBJECT} has no text, and C-more Micro shows {_NO_TEXT!r} on it"
            yield Flaw(said, kind="text", short=short, advice=(f"Pass a text, such as {text}.",))

    def fitted(self, project: ProjectContents) -> Self:
        values: dict[str, Any] = {}
        if self.read_tag is None and self.write_tag is not None:
            values["read_tag"] = self.write_tag
        tag = project.tags.get(self.write_tag or "")
        if self.data_type is None and tag is not None:
            values["data_type"] = _FORMATS.get(tag.data_type)
        return with_fields(self, values)

    def ignored(self) -> dict[str, str]:
        if self.object_style != UpDownStyle.UP_DOWN:
            return {}
        reason = "C-more draws two buttons with black triangles on gray."
        names = ("text", "text_color", "back_color", "font", "alignment", "text_blink")
        return super().ignored() | {f"content.{name}": reason for name in names}

    def pressed_box(self, rect: Rect) -> Box:
        return between_sides(super().pressed_box(rect), self.shown_frame())

    def draw(self, canvas: Canvas, state: str) -> None:
        content, frame, label = self.content, self.shown_frame(), self.shown_label()
        single = self.object_style != UpDownStyle.UP_DOWN
        if not single:
            back = WHITE if canvas.micro else _BUTTON_GRAY
            content = replace(content, text_color=0, back_color=back)
        text = content.text or (_NO_TEXT if canvas.micro else None)
        face = Face(text_lines(text if single else None, content.font), content, content.alignment)
        box = draw_control(canvas, self.rect, frame, label, face)
        if single:
            return
        if not canvas.micro and frame in (None, FRAME_NONE, FRAME_SIMPLE):
            box = box_inside(self.rect, frame, label)  # The buttons share the frame of the object.
        half = box.width // 2
        if canvas.micro:
            canvas.out.append(rect_element(Box(box.x + half, box.y, 1, box.height), "#808080"))
        for x, sign in ((box.x, -1), (box.x + half, 1)):
            button = Box(x, box.y, half, box.height)
            if not canvas.micro and min(half, box.height) > 0:
                draw_control(canvas, Rect(x, box.y, half, box.height), frame, None, face)
            canvas.out.append(_triangle(button, sign, 0, 0.3, wide=canvas.micro))


def _triangle(box: Box, sign: int, color: int, part: float = 0.2, *, wide: bool = False) -> str:
    """Return a triangle in the middle of *box* that points up if *sign* is -1, and down if 1.

    *part* is half of its height, as a part of the smaller side of *box*. With *wide*, the triangle fills
    most of *box*, as EA1-PGM 4.51 draws it.
    """
    size = min(box.width, box.height) * part
    across, down = (box.width * 0.45, box.height * 0.43) if wide else (size, size)
    x, y = box.x + box.width / 2, box.y + box.height / 2
    points = [(x, y + sign * down), (x - across, y - sign * down), (x + across, y - sign * down)]
    text = " ".join(f"{px:.1f},{py:.1f}" for px, py in points)
    return f'<polygon points="{text}" fill="{hex_color(color)}"/>'


# The most wheels for each data type of the tag, as the editor's property list allows.
_WHEELS = {TagDataType.UNSIGNED_INT_16: 5, TagDataType.BCD_INT_16: 4}


_DECIMAL_WHEELS = max(_WHEELS.values())
_FORMAT_WHEELS = {NumberFormat.OCTAL: 6, NumberFormat.HEX: 4, NumberFormat.BCD: 4}


_WHEEL_TAGS = TagTypes(
    frozenset(_WHEELS),
    f"Pass a tag of the type {TagDataType.UNSIGNED_INT_16} or {TagDataType.BCD_INT_16}. For a tag "
    "of another type, use numeric_entry.",
)


def _most_wheels(tag: Tag | None, data_type: object) -> int | None:
    """Return the most wheels for *tag* and the format *data_type*, or None for another type of tag."""
    most = None if tag is None else _WHEELS.get(tag.data_type)
    if most is None or not isinstance(data_type, int) or data_type not in _FORMAT_WHEELS:
        return most
    return _FORMAT_WHEELS[NumberFormat(data_type)]


def _wheels_of(data_type: object) -> int:
    """Return the most wheels for the format *data_type*, or for a decimal number."""
    if isinstance(data_type, int) and data_type in _FORMAT_WHEELS:
        return _FORMAT_WHEELS[NumberFormat(data_type)]
    return _DECIMAL_WHEELS


def _wheel_area(
    name: str, mark: int, back: int, effect: int, frame: int, line: int
) -> tuple[Prop, ...]:
    return group(
        name,
        ("mark_color", mark, COLOR),
        ("back_color", back, COLOR),
        ("back_effect", effect, EFFECT),
        ("frame", frame, choice(WheelFrame)),
        ("frame_color", line, COLOR),
    )


@dataclass(frozen=True)
class Thumbwheel(StyledObject):
    """A number with a button above and below each digit.

    An `object_style` of None is `"direct"` in C-more. If `data_type` is None,
    `write_ea9` writes the one that fits the tag.

    `write_ea9` refuses a `data_type` that does not fit the tag. It also refuses more `wheels` than
    the editor allows. These are 5 for Unsigned_int_16 and 4 for BCD_int_16. For Unsigned_int_16 as
    octal the most is 6, and as hex it is 4. If `wheels` is None, `write_ea9` writes the most.

    With fewer wheels, C-more can show and write a number without its first digits. `thumbwheel` has
    an example from C-more's simulator.

    `write_ea9` refuses an interlock in `extra`, because C-more drops it. It also refuses every
    `password`, because pycmore cannot set the password group of an object yet.
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *tag_row(_WHEEL_TAGS, writes=True),
        *rows(
            ("object_style", 0x2674, choice(ThumbwheelStyle)),
            ("wheels", 0x367C, Int(1, 6)),
            ("data_type", 0x267D, choice(NumberFormat)),
            ("back_color", 0x30DA, COLOR),
            ("back_effect", 0x328D, EFFECT),
            ("back_blink", 0x128E, FLAG),
            ("mark", 0x27F3, choice(WheelMark)),
            ("rollover", 0x1749, ON_OFF),
        ),
        *_wheel_area("up", 0x37F5, 0x37F6, 0x37F7, 0x27F9, 0x37FA),
        *group(
            "number",
            ("text_color", 0x30D9, COLOR),
            ("back_color", 0x3806, COLOR),
            ("back_effect", 0x3807, EFFECT),
            ("font", 0x312D, FONT),
            ("text_blink", 0x128C, FLAG),
            ("frame", 0x2803, choice(WheelFrame)),
            ("frame_color", 0x3804, COLOR),
        ),
        *_wheel_area("down", 0x37FC, 0x37FD, 0x37FE, 0x2800, 0x3801),
        *LABEL,
        *VISIBILITY,
        *PASSWORD,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = ("setpoint",)
    SETS_VALUE: ClassVar[bool] = True
    REFUSED_EXTRA: ClassVar[Mapping[int, str]] = NO_INTERLOCK
    PRESSABLE: ClassVar[bool] = True
    DRAWN: ClassVar[frozenset[str]] = frozenset(
        {"object_style", "wheels", "back_color", "mark"}
        | {f"{a}.{b}" for a in ("up", "down") for b in ("mark_color", "back_color")}
        | {f"{a}.{b}" for a in ("up", "down", "number") for b in ("frame", "frame_color")}
        | {"number.text_color", "number.back_color", "number.font"}
    )
    # What a press does to a digit, and how C-more reads the tag.
    NO_LOOK: ClassVar[frozenset[str | int]] = frozenset({"rollover", "data_type"})
    PLACEHOLDERS: ClassVar[frozenset[str]] = frozenset({"THUMBWHEEL"})

    _: KW_ONLY
    tag: str | None = None
    object_style: ThumbwheelStyle | None = ThumbwheelStyle.POPUP
    wheels: int | None = None
    data_type: NumberFormat | None = None
    back_color: int | None = None
    back_effect: int | None = None
    back_blink: bool = False
    mark: WheelMark | None = WheelMark.PLUS_MINUS
    rollover: bool | None = True
    up: WheelArea = field(default_factory=lambda: WheelArea(frame=WheelFrame.FRAME))
    number: NumberArea = field(default_factory=lambda: NumberArea(frame=WheelFrame.LINE))
    down: WheelArea = field(default_factory=lambda: WheelArea(frame=WheelFrame.FRAME))
    label: Label = field(default_factory=Label)
    password: bool = False

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        colors = theme.colors(role)
        return {
            "frame": theme.frame,
            "back_color": theme.label.back,
            **{f"{area}.mark_color": theme.secondary.text for area in ("up", "down")},
            **{f"{area}.back_color": theme.secondary.back for area in ("up", "down")},
            "number.text_color": colors.text,
            "number.back_color": colors.back,
            "number.frame_color": theme.label.text,
            "number.font": theme.value_font,
        }

    def problems(self, project: ProjectContents) -> Iterator[str]:
        tag = self.known_tag(project, "tag")
        if problem := _format_problem(self.data_type, tag):
            yield problem
            return
        most = self._most_wheels(tag)
        if tag is not None and most is not None and self.wheels is not None and self.wheels > most:
            yield (
                f"wheels is {self.wheels}. The tag {tag.tag_name!r} is of the type "
                f"{tag.data_type}, and its thumbwheel has at most {most} wheels. Pass wheels of at "
                f"most {most}.{in_build('digits')}"
            )
        elif tag is not None and self.placed and self.added_by is not None:
            # The layout has checked the width only if it knew the tag.
            if problem := self._width_problem(self.rect.width, tag):
                yield f"it is {self.rect.width} pixels wide. {problem}"

    def number_warnings(self, project: ProjectContents) -> Iterator[str]:
        """Yield that the tag can have more digits than there are wheels, if it can."""
        yield from super().number_warnings(project)
        # A call adds its object with a height of 1, and the layout sets the real one later.
        if self.placed and self.rect.height > 1 and (flaw := self.empty_flaw(project)):
            yield flaw
        tag, wheels = self.known_tag(project, "tag"), self.wheels
        most = self._most_wheels(tag)
        if tag is None or most is None or wheels is None or wheels >= most:
            return
        octal, hexadecimal = (self.data_type == f for f in (NumberFormat.OCTAL, NumberFormat.HEX))
        top = ("7" if octal else "F" if hexadecimal else "9") * wheels
        top += " in octal" if octal else " in hexadecimal" if hexadecimal else ""
        more = MoreDigits.of(self, "wheels", most)
        then = "the operator sees a wrong number, and a change writes the number without its first digits"
        assert tag is not None
        base = "o" if octal else "X" if hexadecimal else "d"
        _, high = WHOLE_NUMBERS[tag.data_type]
        if self.data_type == NumberFormat.BCD:
            high = 9999
        name = " in octal" if octal else " in hexadecimal" if hexadecimal else ""
        holds = f"0 to {high:{base}}{name}"
        yield too_long(
            few_digits("its tag", wheels, most, top, then, more),
            f"0 to {top}",
            (f"its tag can hold {holds}", holds),
            more,
            "On a thumbwheel, the operator sees a wrong number then, and a change writes it without its first digits.",
        )

    def tag_points(self) -> Iterator[tuple[str, int | str | Shows | None]]:
        other = self.data_type in (NumberFormat.OCTAL, NumberFormat.HEX)
        yield "tag", Shows.OTHER_FORMAT if other else 0

    def _least_width(self, tag: Tag | None, wheels: int, *, ea9: bool = False) -> int:
        """Return the width that the digits need, with *wheels* wheels if nobody knows how many it has.

        In a narrower thumbwheel, C-more 9.03 cut off the sides of the digits. With *ea9*, the simulator of the EA9
        editor shows them at this width too. Below its own least width, it showed none. The result can be some pixels
        too large.
        """
        sides = text_edges(self.shown_frame(), self.shown_label(), groove=False)[0] + 2
        count = self.wheels or self._most_wheels(tag) or wheels
        line = self._line()
        digits = "0ABCDEF" if self.data_type == NumberFormat.HEX else "0"
        widest = max(line.number_width(digit * count, micro=False) for digit in digits)
        # Between two digits are the sides of their wheels, 3 pixels together. The simulator of the EA9 editor needs 9 or
        # 10 pixels beside each digit.
        one = max(line.number_width(digit, micro=False, ea9=True) for digit in digits) + 10
        return max(sides + widest + 3 * count, sides + one * count if ea9 else 0)

    def standard_width(self, width: int, project: ProjectContents) -> int:
        most = _wheels_of(self.data_type)
        tag = self.known_tag(project, "tag")
        return max(width, self._least_width(tag, most, ea9=project.panel.ea9))

    def _width_problem(self, width: int, tag: Tag | None) -> str | None:
        """Return why the digits do not fit in a thumbwheel that is *width* pixels wide, or None."""
        least = self._least_width(tag, min(_WHEELS.values()))
        if width >= least:
            return None
        return (
            f"C-more would cut off the sides of its digits. Make it at least {least} pixels wide"
            f"{self.or_thinner_frame()}."
        )

    def _line(self) -> Lines:
        return Lines(("0",), self.number.font or DEFAULT_FONT)

    def least_height(self, *, ea9: bool) -> int:
        """Return the height at which C-more 9.03 shows the digits whole. It can be some pixels too large.

        The lowest row of a digit is faint, and this height does not count it. With *ea9*, the simulator of the EA9
        editor shows the digits at this height too. Below its own least height, it showed none.
        """
        line = self._line()
        # C-more puts the middle of the line in the middle of the wheel. The digits are 0.77 font sizes high,
        # or higher in a font whose digits are below that middle.
        digit = max(2 * (line.digit_height - 1) - line.line_height, round(0.77 * line.size))
        # C-more 9.03 was observed to use these parts: each button above or below a digit has a fifth of the
        # height of the wheels, and 4 pixels. Enter and Cancel have an eighth of the height, and 11 pixels.
        height = (digit + 8) * 5 / 3
        if self.object_style == ThumbwheelStyle.ENTER:
            height = (height + 11) * 8 / 7
        edges = text_edges(self.shown_frame(), self.shown_label(), groove=False)[1]
        # Measured in the simulator with lines of 18 to 34 pixels. Enter and Cancel take 16 pixels there.
        enter = 16 if self.object_style == ThumbwheelStyle.ENTER else 0
        whole = 2 * line.ea9_height + 18 + enter if ea9 else 0
        return edges + max(math.ceil(height), whole)

    def empty_flaw(self, project: ProjectContents) -> Flaw | None:
        if not project.panel.ea9:
            return None
        tag, width, height = self.known_tag(project, "tag"), self.rect.width, self.rect.height
        high, wide = (
            self.least_height(ea9=True),
            self._least_width(tag, min(_WHEELS.values()), ea9=True),
        )
        if height >= high and width >= wide:
            return None
        if width >= wide:
            now, least, small, larger = (
                f"{height} pixels high",
                f"{high} pixels high",
                "low",
                "higher",
            )
        elif height >= high:
            now, least, small, larger = (
                f"{width} pixels wide",
                f"{wide} pixels wide",
                "narrow",
                "wider",
            )
        else:
            now, least = f"{width} x {height} pixels", f"{wide} x {high} pixels"
            small, larger = "small", "larger"
        text = f"is {now}. {CAN_BE_EMPTY} Make it at least {least}, or use a smaller font."
        short = f"{OBJECT} is too {small} for its font, and an EA9 panel may show it empty"
        advice = (f"Make it {larger}, or use a smaller font.",)
        return Flaw(text, kind="text", short=short, advice=advice)

    def standard_height(self, height: int, project: ProjectContents) -> int:
        return max(
            super().standard_height(height, project), self.least_height(ea9=project.panel.ea9)
        )

    def size_problem(self, rect: Rect, *, touch: int, project: ProjectContents) -> str | None:
        found = self._width_problem(rect.width, self.known_tag(project, "tag"))
        if rect.height >= self.least_height(ea9=False):
            return found
        least = self.least_height(ea9=project.panel.ea9)
        low = "C-more would cut off its digits. Make it at least "
        low += f"{least} pixels high{self.or_thinner_frame()}."
        return f"{low} {found}" if found else low

    def _most_wheels(self, tag: Tag | None) -> int | None:
        """Return the most wheels for *tag* and `data_type`, or None for another type of tag."""
        return _most_wheels(tag, self.data_type)

    def fitted(self, project: ProjectContents) -> Self:
        tag = project.tags.get(self.tag or "")
        if tag is None:
            return self
        values: dict[str, Any] = {}
        if self.data_type is None:
            values["data_type"] = _FORMATS.get(tag.data_type)
        if self.wheels is None:
            values["wheels"] = self._most_wheels(tag)
        return with_fields(self, values)

    def as_read(self, project: ProjectContents) -> tuple[Self, list[tuple[str, object, str]]]:
        obj, notes = super().as_read(project)
        tag = obj.known_tag(project, "tag")
        if tag is not None and obj.data_type is None and tag.data_type == TagDataType.BCD_INT_16:
            # The editor leaves out only the format of an unsigned number.
            why = "C-more takes the number for an unsigned one then. write_ea9 writes 4, for the BCD tag."
            notes = [*notes, ("data_type", None, why)]
        return obj, notes

    def choices(self, project: ProjectContents) -> Mapping[str, Any]:
        return {"wheels": self._most_wheels(self.known_tag(project, "tag"))}

    def remark(self) -> str | None:
        if self.wheels is not None or self.data_type is not None or self.tag in self.seen:
            return None
        unsigned, bcd = TagDataType.UNSIGNED_INT_16, TagDataType.BCD_INT_16
        return (
            f"The picture has {_WHEELS[unsigned]} wheels, as for a tag of the type {unsigned}. For "
            f"{bcd}, C-more shows {_WHEELS[bcd]}."
        )

    def _inside(self, canvas: Canvas, rect: Rect) -> Box:
        """Draw the label, the frame and the background. Return the box for the wheels."""
        back = LIGHT_GRAY if self.back_color is None else self.back_color
        face = Face(Lines((), DEFAULT_FONT), ValueStyle(back_color=back))
        box = draw_control(canvas, rect, self.shown_frame(), self.shown_label(), face)
        return box.inset(3, 3, 3, 3)

    def _button_height(self, box: Box) -> int:
        """Return the height of a button above or below a digit in *box*.

        In pictures of C-more, it is about a fifth of the height of the wheels. The digits have at
        least their line height.
        """
        digit = Lines(("0",), self.number.font or DEFAULT_FONT).line_height
        return max(0, min(box.height // 5, (box.height - digit) // 2))

    def _enter_height(self, box: Box) -> int:
        """Return the height of the buttons Enter and Cancel in *box*, or 0 if it has none."""
        return min(BUTTON[1], box.height // 8) if self.object_style == ThumbwheelStyle.ENTER else 0

    def _wheels_box(self, box: Box) -> Box:
        """Return the part of *box* above the buttons Enter and Cancel."""
        height = self._enter_height(box)
        return box.inset(0, 0, 0, height + 8) if height else box

    def pressed_box(self, rect: Rect) -> Box:
        box = self._inside(Canvas(), rect)
        if self.object_style == ThumbwheelStyle.POPUP:
            return box
        # The buttons above and below the digits. Enter and Cancel are smaller at every size.
        return Box(box.x, box.y, box.width, 2 * self._button_height(self._wheels_box(box)))

    def draw(self, canvas: Canvas, state: str) -> None:
        box = self._inside(canvas, self.rect)
        if height := self._enter_height(box):
            left, top = box.x + box.width // 2 - BUTTON[0] - 5, box.bottom - height - 3
            for x, text in ((left, "Enter"), (left + BUTTON[0] + 10, "Cancel")):
                button = Box(x, top, BUTTON[0], height)
                canvas.out.append(rect_element(button, hex_color(LIGHT_GRAY)))
                canvas.out.append(stroke_element(button, "#808080"))
                other = "set object_style to 'popup', which has no Enter and Cancel here"
                add_text(canvas, Lines((text,), Font("Arial", 8)), button, 0, other=other)
            box = self._wheels_box(box)
        # Without a value, the picture has the most wheels for any tag.
        number, value = self.number, self.seen.get(self.tag)
        tag = None if value is None else self.known_tags.get(self.tag or "")
        wheels = self.wheels or self._most_wheels(tag) or _wheels_of(self.data_type)
        width, quarter = box.width // wheels, self._button_height(box)
        digits = "".join(str((n + 1) % 10) for n in range(wheels))
        if value is not None:
            form = {NumberFormat.OCTAL: "o", NumberFormat.HEX: "X"}.get(self.data_type, "d")
            digits = f"{int(value):{form}}".zfill(wheels)[-wheels:]
        for n in range(wheels):
            x = box.x + n * width
            middle = Box(x, box.y + quarter, width, box.height - 2 * quarter)
            fill = WHITE if number.back_color is None else number.back_color
            _draw_area(canvas, middle, fill, number.frame, number.frame_color)
            digit = Lines((digits[n],), number.font or DEFAULT_FONT)
            add_text(canvas, digit, middle, number.text_color or 0)
            for area, y, sign in ((self.up, box.y, -1), (self.down, middle.bottom, 1)):
                button = Box(x, y, width, quarter)
                fill = LIGHT_GRAY if area.back_color is None else area.back_color
                _draw_area(canvas, button, fill, area.frame, area.frame_color)
                color = area.mark_color or 0
                if self.mark == WheelMark.PLUS_MINUS:
                    canvas.out.extend(_plus_minus(button, sign, color))
                else:
                    canvas.out.append(_triangle(button, sign, color))


def _draw_area(
    canvas: Canvas, box: Box, fill: int, frame: WheelFrame | None, line: int | None
) -> None:
    """Draw a part of a wheel. A frame of None counts as `WheelFrame.FRAME`."""
    canvas.out.append(rect_element(box, hex_color(fill)))
    if frame == WheelFrame.LINE:
        canvas.out.append(stroke_element(box, hex_color(line or 0)))
    elif frame != WheelFrame.NONE:
        canvas.out.append(stroke_element(box, shade(fill, -0.5)))


def _plus_minus(box: Box, sign: int, color: int) -> list[str]:
    """Return a plus in the middle of *box* if *sign* is -1, or a minus if it is 1."""
    size = min(box.width, box.height) // 4
    x, y = box.x + box.width // 2, box.y + box.height // 2
    parts = [rect_element(Box(x - size, y - 1, 2 * size, 2), hex_color(color))]
    if sign == -1:
        parts.append(rect_element(Box(x - 1, y - size, 2, 2 * size), hex_color(color)))
    return parts


@adds(IncDecValue, size=(200, 120), small=(149, 94), prefix="ID")
def up_down(
    label: str,
    *,
    tag: object,
    step: float | Decimal,
    limits: tuple[float | Decimal, float | Decimal] | None = None,
    **common: Unpack[Common[UpDownSettings]],
) -> None:
    """Add two buttons that change a number by *step*, with *label* above them.

    One button adds *step* to the number, and the other one subtracts it. *limits* is the lowest and
    the highest number that the buttons can set. If a whole *step* does not fit, a button sets the limit
    itself. If the number is below the lower limit, the button that adds sets the lower limit, as the simulator
    of C-more Micro showed. Without *limits*, a Signed_int_16 stopped at 32767 and at -32768 in C-more's simulator, and an
    Unsigned_int_16 at 65535 and at 0. An Unsigned_int_32 stopped at 4294967295 and at 0. For another type,
    pass *limits*, because no one has tested what a button does at its end. The number changes again and
    again while the operator holds the button.

    ``settings={"object_style": "one_button"}`` leaves one button. The setting ``"operation"``
    says whether it adds or subtracts. Without it, the button added in C-more's simulator.

    An `up_down` does not show the number. Put a `numeric_display` of the same tag next to it:

        with row():
            up_down("Speed", tag="Speed", step=10, limits=(0, 1800))
            numeric_display("Speed, rpm", tag="Speed")

    *step* and *limits* are the numbers in the tag. If the display of a tag that holds whole numbers has
    ``decimals=1``, a *step* of 5 adds 0.5 there. ``Decimal("0.5")`` is the same step.
    """
    call = Call("up_down", label, common)
    call.label(label)
    valid = limits is not None and set_limits(call, limits, {"range.enabled": True})
    seen: Any = limits if valid else None if limits is not None else range_of_settings(call)
    if not is_number(step) or step <= 0:
        call.wrong("step", step, "Pass a number above 0.")
    elif seen is not None and step > seen[1] - seen[0]:
        given = call.as_given("step", step), call.as_given("limits", seen)
        reason = f"It is larger than the distance between limits, {shown(given[1])}."
        # One of them can be a `Decimal`, and the other one the number in the tag.
        if given != (step, seen):
            reason += f" In the tag, step is {shown(step)} and limits is {shown(seen)}."
        call.wrong("step", step, reason)
    else:
        call.set("step", step, {"add_amount": step, "subtract_amount": step})
    call.tag(tag, path="write_tag")
    double = call.setting("object_style", UpDownStyle.UP_DOWN) == UpDownStyle.UP_DOWN
    call.place("secondary", parts=(2, 1) if double else (1, 1))


@adds(Thumbwheel, size=(200, 136), small=(149, 94), prefix="TW")
def thumbwheel(
    label: str,
    *,
    tag: object,
    digits: int | None = None,
    **common: Unpack[Common[ThumbwheelSettings]],
) -> None:
    """Add a number that the operator changes digit by digit, with *label* above it.

    *tag* must be of the type Unsigned_int_16 or BCD_int_16. For another type, or for limits, use
    `numeric_entry`. *digits* is the number of wheels. Without it, the thumbwheel has 5 for
    Unsigned_int_16 and 4 for BCD_int_16, which are the most. Pass fewer only if the PLC keeps the
    number that short, because the wheels leave out the first digits of a longer one. In C-more's
    simulator, 4 wheels show 12345 as 2345. Enter without a change leaves 12345 in the tag. After one
    press on the + of the last wheel, Enter writes 2346. pycmore warns if the tag can have more digits
    than there are wheels.

    A press opens a larger thumbwheel with Enter and Cancel. For wheels that turn in place, pass
    ``settings={"object_style": "direct"}``. Each press then writes the number at once. The
    buttons above and below each digit must be large enough for a finger, so the thumbwheel is then
    larger. With ``"enter"``, the operator presses Enter to write. C-more draws the buttons Enter and
    Cancel at most 60 x 30 pixels. That is too small for a gloved finger.
    """
    call = Call("thumbwheel", label, common)
    call.label(label)
    if digits is not None:
        call.set("digits", digits, {"wheels": digits})
    call.tag(tag)
    size, small, parts = None, None, (1, 1)
    given = call.setting("wheels") if digits is None else digits
    style = call.setting("object_style", ThumbwheelStyle.POPUP)
    if style != ThumbwheelStyle.POPUP:
        # A wrong number of wheels has its own problem.
        fits = type(given) is int and 0 < given <= max(_FORMAT_WHEELS.values())
        wheels = given if fits else _wheels_of(call.setting("data_type"))
        # Each button above or below a digit has a finger's size. The rest is for the digits, the
        # label, the frames, and the buttons Enter and Cancel.
        height = 400 if style == ThumbwheelStyle.ENTER else 368
        size, small = (wheels * 64 + 48, height), (wheels * 64 + 24, height - 32)
        parts = (wheels, 2)
    call.place("setpoint", size=size, small=small, parts=parts)
