"""The clocks."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import KW_ONLY, dataclass, field
from enum import IntEnum
from functools import partial
from typing import TYPE_CHECKING, Any, ClassVar, Literal, Unpack

from .._calls import Call, Common, adds
from .._draw import (
    DEFAULT_FONT,
    LIGHT_GRAY,
    WHITE,
    Box,
    Canvas,
    Face,
    Lines,
    add_text,
    box_inside,
    decimal,
    draw_control,
    hex_color,
    text_edges,
)
from .._fonts import Font
from .._object import Label, StyledObject, ValueStyle, colored
from .._palette import contrast
from .._schema import (
    COLOR,
    EFFECT,
    END,
    FLAG,
    FONT,
    FRAME_TYPE,
    LABEL,
    NAME,
    ON_OFF,
    VISIBILITY,
    Looks,
    Prop,
    choice,
    group,
    rows,
)
from .._sizes import TOUCH
from .._values import shown
from .._warned import NAME as OBJECT
from .._warned import Flaw

if TYPE_CHECKING:
    from .._rect import Rect
    from .._settings import ClockSettings
    from ..themes import Theme

__all__ = ["AnalogClock", "ClockDate", "ClockLook", "ClockStyle", "DigitalClock", "clock"]

_BLACK = 0
_RED = 16  # C-more's own color of the second hand is close to it.
_VISIBLE = 3  # The least contrast of the second hand with the face.


class ClockLook(IntEnum):
    """Digits, or a round face with hands. A clock with hands has no date."""

    DIGITAL = 0
    ANALOG = 1


class ClockStyle(IntEnum):
    """What a clock shows."""

    TIME = 0
    DATE = 1
    TIME_AND_DATE = 2


class ClockDate(IntEnum):
    """How a clock writes the date: 22-DEC-26, 22/12/26, 12/22/26 or 26/12/22, in this order."""

    DD_MMM_YY = 0
    DD_MM_YY = 1
    MM_DD_YY = 2
    YY_MM_DD = 3


_WIDTH_12 = 280  # The standard width of a clock with 12 hours.
_FACE, _SMALL_FACE = (160, 184), (110, 128)  # The standard sizes of a clock with hands.
_LEAST_FACE = 60  # With a smaller face, C-more 9.03 draws the numbers over the marks.
# C-more draws the numbers in this size on a face of any size.
_FACE_FONT = Font("Arial", 9)
_DATES = ("22-DEC-26", "22/12/26", "12/22/26", "26/12/22")


@dataclass(frozen=True)
class DigitalClock(StyledObject):
    """The time and the date of the panel.

    `write_ea9` refuses a setting of the time or of the date if `content` leaves that part out.
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *rows(
            ("content", 0x2674, choice(ClockStyle)),
            ("hours_24", 0x168C, ON_OFF),
            ("seconds", 0x168D, ON_OFF),
            ("date_format", 0x268E, choice(ClockDate)),
        ),
        *group(
            "value",
            ("font", 0x312D, FONT),
            ("text_color", 0x30CA, COLOR),
            ("back_color", 0x30C9, COLOR),
            ("back_effect", 0x3686, EFFECT),
            ("text_blink", 0x1688, FLAG),
            ("back_blink", 0x1687, FLAG),
        ),
        *LABEL,
        *VISIBILITY,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = ("reading",)
    DRAWN: ClassVar[frozenset[str]] = frozenset({"content", "hours_24", "seconds", "date_format"})

    _: KW_ONLY
    content: ClockStyle | None = ClockStyle.TIME_AND_DATE
    hours_24: bool | None = True
    seconds: bool | None = True
    date_format: ClockDate | None = ClockDate.DD_MMM_YY
    value: ValueStyle = field(default_factory=ValueStyle)
    label: Label = field(default_factory=Label)

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        return {"frame": theme.frame, **colored("value", theme.colors(role), theme.button_font)}

    def ignored(self) -> dict[str, str]:
        paths: tuple[str, ...] = ()
        # C-more shows the time if content is None.
        if self.content == ClockStyle.DATE:
            paths = ("hours_24", "seconds")
        elif self.content != ClockStyle.TIME_AND_DATE:
            paths = ("date_format",)
        why = f"content is {shown(self.content)}. Pass 'time_and_date', or leave"
        return {path: f"{why} {path} out." for path in paths}

    def face(self, state: str) -> Face:
        twelve = self.hours_24 is False
        time = "02:05" if twelve else "14:05"
        time += "" if self.seconds is False else ":36"
        time += " PM" if twelve else ""
        date = _DATES[self.date_format or 0]
        both = f"{time} {date}"
        room = self.rect.width - text_edges(self.shown_frame(), self.shown_label(), groove=True)[0]
        font = self.value.font or DEFAULT_FONT
        texts = {
            None: (time,),
            ClockStyle.TIME: (time,),
            ClockStyle.DATE: (date,),
            # C-more writes the date below the time if both do not fit on a line.
            ClockStyle.TIME_AND_DATE: (
                (both,)
                if Lines((both,), font).text_width(both, micro=False)[0] <= room
                else (time, date)
            ),
        }
        return Face(Lines(texts[self.content], font), self.value, empty=WHITE, sunken=True)


@dataclass(frozen=True)
class AnalogClock(StyledObject):
    """The time of the panel as a round clock with hands.

    C-more shows the second hand if `second_hand` is None. Without a label, it draws only the round face,
    and no frame.
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *rows(
            ("second_hand", 0x168A, ON_OFF),
            ("back_color", 0x30C9, COLOR),
            ("back_effect", 0x3686, EFFECT),
            ("digit_color", 0x30CA, COLOR),
            ("hand_color", 0x30CB, COLOR),
            ("second_hand_color", 0x30CC, COLOR),
        ),
        *LABEL,
        *VISIBILITY,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = ("reading",)
    DRAWN: ClassVar[frozenset[str]] = frozenset(
        {"second_hand", "back_color", "digit_color", "hand_color", "second_hand_color"}
    )
    PLAIN: ClassVar[Mapping[str, object]] = {"back_effect": 0}
    PLACEHOLDERS: ClassVar[frozenset[str]] = frozenset({"ANALOG CLOCK"})

    _: KW_ONLY
    second_hand: bool | None = False
    back_color: int | None = None
    back_effect: int | None = None
    digit_color: int | None = None
    hand_color: int | None = None
    second_hand_color: int | None = None
    label: Label = field(default_factory=Label)

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        colors = theme.colors(role)
        found = {
            "frame": theme.frame,
            "back_color": colors.back,
            "digit_color": colors.text,
            "hand_color": colors.text,
        }
        if self.second_hand is not False:
            # The red of a fault is hard to see on a dark face, and the yellow of a warning on a light one.
            back = colors.back if self.back_color is None else self.back_color
            clearest = partial(max, key=lambda color: contrast(color, back))
            color = clearest((theme.danger.back, theme.warning.back))
            if contrast(color, back) < _VISIBLE:
                color = clearest((_BLACK, WHITE))
            found["second_hand_color"] = color
        return found

    def ignored(self) -> dict[str, str]:
        if self.second_hand is not False:
            return {}
        why = "second_hand is False. Pass True, or leave second_hand_color out."
        return {"second_hand_color": why}

    def _room(self, rect: Rect) -> Box:
        """Return the part of *rect* in whose middle C-more draws the face."""
        return box_inside(rect, self.shown_frame(), self.shown_label())

    def size_warning(self, rect: Rect, *, touch: int) -> str | None:
        room = self._room(rect)
        if min(room.width, room.height) >= _LEAST_FACE:
            return None
        width, height = (
            side + max(0, _LEAST_FACE - inside)
            for side, inside in ((rect.width, room.width), (rect.height, room.height))
        )
        face = max(0, min(room.width, room.height))
        text = (
            f"Its face is only {face} pixels wide, so its numbers are hard "
            f"to read. Make it at least {width} x {height} pixels{self.or_thinner_frame()}."
        )
        short = f"the face of {OBJECT} is only {face} pixels wide, so its numbers are hard to read"
        return Flaw(text, kind="drawing", short=short, advice=("Make it larger.",))

    def draw(self, canvas: Canvas, state: str) -> None:
        if (label := self.shown_label()) is not None:
            nothing = Face(Lines((), DEFAULT_FONT), ValueStyle(), empty=None)
            draw_control(canvas, self.rect, self.shown_frame(), label, nothing)
        room = self._room(self.rect)
        x, y = room.x + room.width / 2, room.y + room.height / 2
        radius = max(0, min(room.width, room.height) / 2 - 1)

        def point(hours: float, part: float) -> tuple[float, float]:
            """Return the point at *part* of the radius, in the direction of *hours*."""
            angle = math.radians(30 * hours)
            return x + math.sin(angle) * part * radius, y - math.cos(angle) * part * radius

        def color(value: int | None, unset: int) -> str:
            return hex_color(unset if value is None else value)

        digits, hands = color(self.digit_color, 0), color(self.hand_color, 0)
        out = canvas.out
        out.append(
            f'<circle cx="{decimal(x)}" cy="{decimal(y)}" r="{decimal(radius)}" '
            f'fill="{color(self.back_color, LIGHT_GRAY)}"/>'
        )
        # The parts of the radius are those of the pictures of C-more 9.03.
        for hour in range(1, 13):
            across, down = point(hour, 0.87)
            if hour % 3:
                side = radius * 0.095
                out.append(
                    f'<rect x="{decimal(across - side / 2)}" y="{decimal(down - side / 2)}" '
                    f'width="{decimal(side)}" height="{decimal(side)}" fill="{digits}"/>'
                )
            else:
                spot = Box(round(across) - 8, round(down) - 6, 16, 12)
                number = Lines((str(hour),), _FACE_FONT)
                add_text(canvas, number, spot, self.digit_color or 0, checked=True)
        # The time is that of the clock with digits, 14:05:36.
        for hours, length, width in ((14 + 5.6 / 60, 0.5, 0.04), (5.6 / 5, 0.81, 0.035)):
            across, down = point(hours, length)
            out.append(
                f'<path d="M{decimal(x)} {decimal(y)}L{decimal(across)} {decimal(down)}" '
                f'stroke="{hands}" stroke-width="{decimal(max(1, radius * width))}"/>'
            )
        middle = hands
        if self.second_hand is not False:
            middle = color(self.second_hand_color, _RED)
            (across, down), (left, up) = point(36 / 5, 0.85), point(36 / 5, -0.1)
            out.append(
                f'<path d="M{decimal(left)} {decimal(up)}L{decimal(across)} {decimal(down)}" '
                f'stroke="{middle}" stroke-width="1"/>'
            )
        out.append(
            f'<circle cx="{decimal(x)}" cy="{decimal(y)}" r="{decimal(radius * 0.055)}" '
            f'fill="{middle}"/>'
        )


@adds(
    DigitalClock,
    AnalogClock,
    size=(240, 96),
    small=(228, TOUCH),
    prefix="CK",
    looks=Looks(frozenset(ClockLook), ClockLook),
)
def clock(
    label: str,
    *,
    look: Literal["digital", "analog"] | None = None,
    **common: Unpack[Common[ClockSettings]],
) -> None:
    """Add the time of the panel, with *label* above it.

    The clock shows digits and the date: 24 hours, seconds and a date such as 22-DEC-26. Set `content`,
    `hours_24`, `seconds` or `date_format` in ``settings=`` to change that. A clock with 12 hours also shows
    AM or PM, so it is wider on a panel that is larger than 4 inch. C-more writes the date below the time if
    both do not fit on one line, and it can cut the date off there.

    With ``look="analog"``, it is a round clock with hands, without a date:

        clock("Time", look="analog", settings={"second_hand": True})

    It has no second hand unless you set `second_hand`. C-more draws the numbers 12, 3, 6 and 9 very small on
    a clock of any size, and a square for each other hour.
    """
    call = Call("clock", label, common, look=look)
    size, small = None, (228, TOUCH)
    call.other_type = "Only look='analog' has it."
    if call.setting("look") is ClockLook.ANALOG:
        call.cls, call.other_type = AnalogClock, "look='analog' does not have it."
        size, small = _FACE, _SMALL_FACE
    elif call.setting("hours_24") is False:
        size = (_WIDTH_12, 96)
    call.label(label)
    call.place("reading", size=size, small=small)
