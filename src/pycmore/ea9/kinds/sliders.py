"""The sliders, which an operator drags to change a number."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import KW_ONLY, dataclass
from decimal import Decimal
from enum import IntEnum
from fractions import Fraction
from typing import TYPE_CHECKING, Any, ClassVar, Literal, Unpack

from .._calls import Call, Common, adds
from .._draw import (
    LIGHT_GRAY,
    Box,
    Canvas,
    Lines,
    add_text,
    hex_color,
    rect_element,
    stroke_element,
    text_edges,
)
from .._fonts import Font
from .._schema import (
    COLOR,
    EFFECT,
    END,
    FLAG,
    FRAME_TYPE,
    LABEL,
    NAME,
    NO_INTERLOCK,
    NUMERIC,
    VISIBILITY,
    Prop,
    choice,
    rows,
    tag_row,
)
from ._scales import (
    BUTTON,
    EMPTY_EXPONENT,
    FILL_COLOR,
    LIMITS,
    SLIDER_TRACK,
    Room,
    Scale,
    Track,
    Widest,
    display_rows,
    division_rows,
    set_scale,
)
from .numbers import SCALING

if TYPE_CHECKING:
    from .._settings import SliderSettings
    from ..themes import Theme

__all__ = ["Slider", "SliderInput", "SliderStyle", "slider"]


class SliderStyle(IntEnum):
    """The direction in which the number of a slider goes up."""

    UP = 0
    DOWN = 1
    RIGHT = 2
    LEFT = 3


class SliderInput(IntEnum):
    """A slider writes when the operator presses Enter (`"on_demand"`) or releases the handle."""

    ON_DEMAND = 0
    DIRECT = 1


_HANDLE = (20, 26)  # The size of the handle along the track and across it.
_SHORTEST = 100  # The least length of a track. The handle takes 20 pixels of it.


@dataclass(frozen=True)
class Slider(Scale):
    """A handle that an operator drags to change a number.

    C-more draws the handle 20 x 26 pixels and the track 20 pixels thick, at every size of the
    slider. The buttons Enter and Cancel of the `input_type` `"on_demand"` are 60 x 30 pixels.

    `write_ea9` refuses these, so that the slider shows the number of its tag:

    - The range is not complete, or does not fit the data type of the tag. If `scaling` is on, the
      range does not have to fit the data type.
    - A number next to a division would be rounded.
    - The display has another number of digits than the data type has. For a Floating_PT_32 tag, it
      has no digit before the point for a number above the range.
    - `scaling` is on while the digits or the numbers next to the divisions show. pycmore does not check
      whether the scaled number fits into them. In C-more's simulator, the range is that of the scaled number.
    - An interlock is in `extra`, because C-more drops it.
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *tag_row(NUMERIC, writes=True),
        *rows(
            ("object_style", 0x2674, choice(SliderStyle)),
            ("input_type", 0x26C7, choice(SliderInput)),
            ("track_color", 0x30F9, COLOR),
            ("track_blink", 0x16C6, FLAG),
            ("back_color", 0x30C9, FILL_COLOR),
            ("back_effect", 0x3686, EFFECT),
            ("back_blink", 0x1687, FLAG),
        ),
        *division_rows(0x168F, 0x3691, 0x3692, 0x3694, 0x3690),
        *display_rows(0x1695, 0x2683, 0x30D9, (("back_color", 0x30DA, COLOR),)),
        *LABEL,
        *LIMITS,
        *SCALING,
        *VISIBILITY,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = ("setpoint",)
    SETS_VALUE: ClassVar[bool] = True
    REFUSED_EXTRA: ClassVar[Mapping[int, str]] = NO_INTERLOCK
    # `PRESSABLE` stays False, because no size of the slider makes its handle large enough for a
    # finger. `size_problem` checks the track.
    SUNKEN: ClassVar[bool] = False
    CUT_EXPONENT: ClassVar[str] = EMPTY_EXPONENT
    DRAWN: ClassVar[frozenset[str]] = Scale.DRAWN | {"object_style", "input_type", "track_color"}

    _: KW_ONLY
    object_style: SliderStyle | None = SliderStyle.RIGHT
    input_type: SliderInput | None = SliderInput.DIRECT
    track_color: int | None = None
    track_blink: bool = False
    back_effect: int | None = None
    back_blink: bool = False

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        colors = theme.colors(role)
        return {
            **self.common_look(theme),
            "track_color": colors.text,
            "display.text_color": colors.text,
            "display.back_color": colors.back,
        }

    def _parts(self, box: Box) -> tuple[Track, tuple[Box, ...]]:
        """Return the track in *box*, and the buttons Enter and Cancel if the slider has them."""
        buttons: tuple[Box, ...] = ()
        if self.input_type != SliderInput.DIRECT:
            width, height = BUTTON
            left, top = box.x + (box.width - 2 * width - 5) // 2, box.bottom - height - 4
            buttons = tuple(Box(x, top, width, height) for x in (left, left + width + 5))
            box = box.inset(0, 0, 0, height + 11)
        lying = self.object_style in (SliderStyle.RIGHT, SliderStyle.LEFT)
        forward = self.object_style in (SliderStyle.RIGHT, SliderStyle.DOWN)
        return self.track(box, lying=lying, forward=forward, slider=True), buttons

    def _zeros(self) -> dict[str, Any]:
        # C-more 9.03 rounds a small number of a slider also if the panel shows exponents.
        return {"minus_zero": self.ea9, "rounds": not self.ea9}

    def _exponent_edges(self) -> int:
        # Measured with one font, in the frames None, Simple and 3D 1.
        return super()._exponent_edges() + 6

    def _exponent_numbers(self, total: int, places: int) -> tuple[Fraction, ...]:
        # A small number has no exponent on a CM5. A large one matters only within the limits.
        return tuple(Fraction(str(limit)) for limit in self.limits() or ())

    def ea9_beside(self, number: str, digit: int, point: int) -> int:
        return 4

    def ea9_least_width(self) -> int:
        if self.object_style in (SliderStyle.RIGHT, SliderStyle.LEFT):
            return 0
        # Measured in the simulator of 6.80 with 4 fonts, 5 frames, 3 heights and with and without divisions.
        return 68 + text_edges(self.shown_frame(), self.shown_label(), groove=False)[0]

    def ea9_higher(self) -> int:
        if self.object_style not in (SliderStyle.RIGHT, SliderStyle.LEFT):
            return 0
        # Measured in the simulator of 6.80 with 6 fonts and 6 frames.
        return 10 + 2 * (self.shown_label() is not None) if self._shows_tick_numbers() else 3

    def straight(self, box: Box) -> Track:
        return self._parts(box)[0]

    def room(self, box: Box, widest: Widest | None) -> Sequence[Room]:
        track, buttons = self._parts(box)
        rooms = track.rooms("track", (_SHORTEST, SLIDER_TRACK), widest)
        if buttons:
            width, height = BUTTON
            both = (2 * width + 5, height)
            rooms.append(Room("buttons Enter and Cancel", (box.width, box.height), both))
        return rooms

    def draw_inside(self, canvas: Canvas, box: Box) -> None:
        track, buttons = self._parts(box)
        for button, text in zip(buttons, ("Enter", "Cancel"), strict=False):
            canvas.out.append(rect_element(button, hex_color(LIGHT_GRAY)))
            canvas.out.append(stroke_element(button, "#808080"))
            add_text(canvas, Lines((text,), Font("Arial", 10)), button, 0)
        self.draw_track(canvas, track, self.track_color or 0)
        bar, (along, across) = track.bar, _HANDLE
        width, height = (along, across) if track.lying else (across, along)
        forward = self.object_style in (SliderStyle.RIGHT, SliderStyle.DOWN)
        at = self.value_at() if forward else 1 - self.value_at()
        x = bar.x + int(bar.width * (at if track.lying else 0.5))
        y = bar.y + int(bar.height * (0.5 if track.lying else at))
        handle = Box(x - width // 2, y - height // 2, width, height)
        canvas.out.append(rect_element(handle, "#404040"))
        canvas.out.append(stroke_element(handle, "#808080"))


@adds(Slider, size=(320, 160), small=(228, 128), prefix="SL")
def slider(
    label: str,
    *,
    tag: object,
    limits: tuple[float | Decimal, float | Decimal],
    digits: int | None = None,
    decimals: int | None = None,
    look: Literal["up", "down", "right", "left"] | None = None,
    **common: Unpack[Common[SliderSettings]],
) -> None:
    """Add a slider that changes a number, with *label* above it.

    The handle is 20 x 26 pixels, and a larger slider does not make it larger. That is too small
    for a gloved finger. Use a slider for a rough value. For a value that has to be exact, use
    `up_down` or `numeric_entry`.

    *limits* is the number at each end, the lowest first. The operator drags the handle, and
    C-more writes the number when the operator releases it. The number goes up to the right. For an
    upright slider, pass ``look="up"``.

    `numeric_display` explains *digits* and *decimals*. They count for the scale too. *limits* are the
    numbers that the operator sees. So ``limits=(0, 100), decimals=1`` is a scale from 0.0 to 100.0. In a
    tag that holds whole numbers, that is 0 to 1000.

    A long number at the end of the scale, such as 10000, does not fit over its division. C-more
    then moves the number inside the slider. A wider slider does not help, because C-more makes
    its track wider too. The preview draws the number over its division and marks the slider. An
    upright slider has room for long numbers.

    The slider shows its number in digits. With ``settings={"input_type": "on_demand"}``,
    it writes when the operator presses its button Enter. That button and Cancel are 60 x 30 pixels.

    `write_ea9` refuses a slider that is too small for the longest number of its tag, such as
    -2147483648 for the type Signed_int_32. The error names the size and the settings that help.
    """
    call = Call("slider", label, common, look=look)
    call.label(label)
    set_scale(call, tag, limits, digits, decimals)
    style = call.setting("look", SliderStyle.RIGHT)
    upright = style in (None, SliderStyle.UP, SliderStyle.DOWN)
    size, small = ((176, 320), (110, 172)) if upright else ((320, 160), (228, 128))
    if call.setting("input_type", SliderInput.DIRECT) != SliderInput.DIRECT:
        # The buttons Enter and Cancel need room below the track, and side by side.
        size, small = (size[0], size[1] + 48), (max(small[0], 156), small[1] + 40)
    call.place("setpoint", size=size, small=small)
