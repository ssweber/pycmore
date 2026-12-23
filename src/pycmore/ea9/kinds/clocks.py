"""The clocks."""

from __future__ import annotations

from dataclasses import KW_ONLY, dataclass, field
from enum import IntEnum
from typing import TYPE_CHECKING, Any, ClassVar, Unpack

from .._calls import Call, Common, adds
from .._draw import DEFAULT_FONT, FRAME_3D, FRAME_DOUBLE, WHITE, Face, Lines
from .._object import Label, StyledObject, ValueStyle, colored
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
    Prop,
    choice,
    group,
    rows,
)
from .._sizes import TOUCH
from .._values import shown

if TYPE_CHECKING:
    from ..themes import Theme

__all__ = ["ClockDate", "ClockStyle", "DigitalClock", "clock"]


class ClockStyle(IntEnum):
    """What a clock shows."""

    TIME = 0
    DATE = 1
    TIME_AND_DATE = 2


class ClockDate(IntEnum):
    """How a clock writes the date."""

    DD_MMM_YY = 0
    DD_MM_YY = 1
    MM_DD_YY = 2
    YY_MM_DD = 3


_WIDTH_12 = 280  # The standard width of a clock with 12 hours.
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
        why = f"content is {shown(self.content)}. Pass ClockStyle.TIME_AND_DATE, or leave"
        return {path: f"{why} {path} out." for path in paths}

    def face(self, state: str) -> Face:
        twelve = self.hours_24 is False
        time = "02:05" if twelve else "14:05"
        time += "" if self.seconds is False else ":36"
        time += " PM" if twelve else ""
        date = _DATES[self.date_format or 0]
        both = f"{time} {date}"
        # The frame `raised` has 9 pixels on each side, and the edge of the face inside it has 9 more. In
        # `double`, all of them take 27 pixels together.
        sides = {FRAME_3D: 36, FRAME_DOUBLE: 27}.get(self.shown_frame() or 0, 4)
        width = self.rect.width - sides
        font = self.value.font or DEFAULT_FONT
        texts = {
            None: (time,),
            ClockStyle.TIME: (time,),
            ClockStyle.DATE: (date,),
            # C-more writes the date below the time if both do not fit on a line.
            ClockStyle.TIME_AND_DATE: (
                (both,) if Lines((both,), font).width(both)[0] < width else (time, date)
            ),
        }
        return Face(Lines(texts[self.content], font), self.value, empty=WHITE)


@adds(DigitalClock, size=(240, 96), small=(228, TOUCH), prefix="CK")
def clock(label: str, **common: Unpack[Common]) -> None:
    """Add the time and the date of the panel, with *label* above them.

    The clock shows 24 hours, seconds and a date such as 22-DEC-26. Set `content`, `hours_24`,
    `seconds` or `date_format` in ``settings=`` to change that. A clock with 12 hours also shows AM or
    PM, so it is wider on a panel that is larger than 4 inch. C-more writes the date below the time if
    both do not fit on one line, and it can cut the date off there.
    """
    call = Call("clock", label, common)
    call.label(label)
    size = (_WIDTH_12, 96) if call.setting("hours_24") is False else None
    call.place("reading", size=size, small=(228, TOUCH))
