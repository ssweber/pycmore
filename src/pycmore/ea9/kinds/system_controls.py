"""The controls of the panel itself: `system_button`, `brightness` and `volume`.

None of them has a tag.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import KW_ONLY, dataclass, field, replace
from itertools import count
from typing import TYPE_CHECKING, Any, ClassVar, Literal, Self, Unpack

from .._calls import Call, Common, adds
from .._draw import (
    DEFAULT_FONT,
    Box,
    Canvas,
    Face,
    Lines,
    add_text,
    between_sides,
    decimal,
    draw_control,
    hex_color,
    rect_element,
    stroke_element,
    text_lines,
)
from .._fonts import Font
from .._object import Caption, Label, ProjectContents, StyledObject, ValueStyle, colored
from .._palette import contrast
from .._records import Property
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
    PASSWORD,
    STYLE,
    VISIBILITY,
    Alignment,
    Looks,
    ObjectStyle,
    Prop,
    choice,
    content_rows,
    group,
    rows,
)
from .._sizes import BUTTON, LABELED_BUTTON, SMALL_BUTTON, TOUCH
from .._values import shown
from .texts import LEFT_OUT, font_as_read, label_text, without_label
from .up_downs import StepOperation

if TYPE_CHECKING:
    from .._settings import BrightnessSettings, SystemButtonSettings, VolumeSettings
    from ..themes import Theme

__all__ = [
    "ActiveScreenSaver",
    "AdjustContrast",
    "IncDecHour",
    "VolumeControl",
    "brightness",
    "system_button",
    "volume",
]

# PASSWORDMASTER and PASSWORDGROUP.
_PASSWORD = frozenset({0x141C, 0x241D})
_BACK = (
    ("back_color", 0x30DA, COLOR),
    ("back_effect", 0x328D, EFFECT),
    ("back_blink", 0x128E, FLAG),
)
_REST = (*LABEL, *VISIBILITY, *PASSWORD, *END)
#: C-more's own color of the buttons with arrows. No setting changes it, or the black of the arrows.
_BUTTON_COLOR = 12
#: The least contrast of the back color of a `volume` with its black bars, for a theme and for a caller.
_CLEAR, _VISIBLE = 4.5, 3


@dataclass(frozen=True)
class _SystemButton(StyledObject):
    """What the buttons with a text have in common. It is not a type of the editor."""

    ROLES: ClassVar[tuple[str, ...]] = ("secondary",)
    PRESSABLE: ClassVar[bool] = True
    REFUSED_EXTRA: ClassVar[Mapping[int, str]] = NO_INTERLOCK

    _: KW_ONLY
    content: Caption = field(default_factory=Caption)
    label: Label = field(default_factory=Label)
    password: bool = False

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        return {
            "frame": theme.frame,
            **colored("content", theme.colors(role), theme.button_font),
        }

    def face(self, state: str) -> Face:
        content = self.content
        lines = text_lines(content.text, content.font)
        return Face(lines, content, content.alignment, narrow=True)


@dataclass(frozen=True)
class ActiveScreenSaver(_SystemButton):
    """A button that turns the screen of the panel off.

    `write_ea9` refuses every `password`, because pycmore cannot set the password group of an object yet. It also
    refuses an interlock in `extra`, because C-more drops it.
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *STYLE,
        *content_rows(40),
        *LABEL,
        *VISIBILITY,
        *PASSWORD,
        *END,
    )
    NO_LOOK: ClassVar[frozenset[str | int]] = _PASSWORD
    PLACEHOLDERS: ClassVar[frozenset[str]] = frozenset({"ACTIVATE SCREEN SAVER"})

    _: KW_ONLY
    object_style: ObjectStyle | None = None


@dataclass(frozen=True)
class IncDecHour(_SystemButton):
    """A button that adds an hour to the clock of the panel or subtracts one.

    C-more has another style, which shows the hour with two arrows. No field holds it. A password and an
    interlock are as for `ActiveScreenSaver`.
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *rows(("operation", 0x267E, choice(StepOperation))),
        *content_rows(40),
        *LABEL,
        *VISIBILITY,
        *PASSWORD,
        *END,
    )
    NO_LOOK: ClassVar[frozenset[str | int]] = _PASSWORD | {"operation"}
    PLACEHOLDERS: ClassVar[frozenset[str]] = frozenset({"INCDEC HOUR"})

    _: KW_ONLY
    operation: StepOperation | None = None


@dataclass(frozen=True)
class _SystemArrows(StyledObject):
    """What `AdjustContrast` and `VolumeControl` have in common. It is not a type of the editor.

    The buttons are below the part that shows the value. Pictures of C-more 9.03 with several sizes, fonts
    and frames show their places.
    """

    ROLES: ClassVar[tuple[str, ...]] = ("reading",)
    PRESSABLE: ClassVar[bool] = True
    COUNTS_FRAME: ClassVar[bool] = True
    REFUSED_EXTRA: ClassVar[Mapping[int, str]] = NO_INTERLOCK
    NO_LOOK: ClassVar[frozenset[str | int]] = _PASSWORD
    BUTTONS: ClassVar[int]
    """The number of buttons."""

    _: KW_ONLY
    value: ValueStyle = field(default_factory=ValueStyle)
    label: Label = field(default_factory=Label)
    password: bool = False

    def _above(self, height: int) -> int:
        """Return how many pixels are above the buttons in a room of *height* pixels."""
        raise NotImplementedError

    def _button_width(self, width: int) -> int:
        """Return the width of a button in a room of *width* pixels."""
        return width // self.BUTTONS

    def _room(self, rect: Rect) -> Box:
        """Return *rect* without the label and the frame."""
        return between_sides(super().pressed_box(rect), self.shown_frame())

    def pressed_box(self, rect: Rect) -> Box:
        """Return a box in which each button has its true size. It leaves out the gaps between them."""
        room = self._room(rect)
        above, width = self._above(room.height), self.BUTTONS * self._button_width(room.width)
        return Box(room.x + (room.width - width) // 2, room.y + above, width, room.height - above)

    def standard_width(self, width: int, project: ProjectContents) -> int:
        if width == 1:
            # The layout asks for the least width. Return 1, because a narrow object still works. Its buttons
            # are only too small, and the layout warns about that.
            return 1
        boxes = ((n, self.pressed_box(Rect(0, 0, n, 1000))) for n in count(width))
        return next(n for n, box in boxes if box.width >= self.BUTTONS * TOUCH)

    def standard_height(self, height: int, project: ProjectContents) -> int:
        boxes = ((n, self.pressed_box(Rect(0, 0, 1000, n))) for n in count(height))
        return next(n for n, box in boxes if box.height >= TOUCH)

    def _draw_buttons(self, canvas: Canvas) -> list[Box]:
        """Draw the label, the frame and the empty buttons. Return the part above them, and each button."""
        back = _BUTTON_COLOR if self.value.back_color is None else self.value.back_color
        frame, nothing = self.shown_frame(), Lines((), DEFAULT_FONT)
        face = Face(nothing, ValueStyle(back_color=back))
        draw_control(canvas, self.rect, frame, self.shown_label(), face)
        room, pressed = self._room(self.rect), self.pressed_box(self.rect)
        width = pressed.width // self.BUTTONS
        parts = [Box(room.x, room.y, room.width, pressed.y - room.y)]
        for n in range(self.BUTTONS):
            x = room.x + (room.width - width) * n // (self.BUTTONS - 1)
            part = Box(x, pressed.y, width, pressed.height)
            if part.width > 0 and part.height > 0:
                rect = Rect(part.x, part.y, part.width, part.height)
                face = Face(nothing, ValueStyle(back_color=_BUTTON_COLOR))
                draw_control(canvas, rect, frame, None, face)
            parts.append(part)
        return parts


def _arrow(box: Box, across: int, down: int) -> str:
    """Return a black triangle in the middle of *box* that points in the direction (*across*, *down*)."""
    size = max(0, min(box.width, box.height)) * 0.3
    x, y = box.x + box.width / 2, box.y + box.height / 2
    tip = x + across * size, y + down * size
    base = [
        (x - across * size + s * down * size, y - down * size + s * across * size) for s in (-1, 1)
    ]
    points = " ".join(f"{decimal(px)},{decimal(py)}" for px, py in (tip, *base))
    return f'<polygon points="{points}" fill="#000000"/>'


@dataclass(frozen=True)
class AdjustContrast(_SystemArrows):
    """The brightness of the screen as a number, with a button to raise it and one to lower it.

    The colors and the font are those of the number. The buttons are always light gray with black arrows.

    On a C-more Micro, the arrows and the edges have the color of the number, and the buttons have its back
    color. The type has no frame and no label there. `parts` adds a `StaticText` for the label.
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *group(
            "value",
            ("text_color", 0x30D9, COLOR),
            ("font", 0x312D, FONT),
            ("text_blink", 0x128C, FLAG),
            *_BACK,
        ),
        *_REST,
    )
    PLACEHOLDERS: ClassVar[frozenset[str]] = frozenset({"ADJUST DISPLAY"})
    BUTTONS: ClassVar[int] = 2
    # On a C-more Micro, `parts` has a text of its own for the label, and that takes only its own lines.
    MICRO_REST: ClassVar[int | None] = None

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        return {"frame": theme.frame, **colored("value", theme.colors(role), theme.button_font)}

    def as_read(self, project: ProjectContents) -> tuple[Self, list[tuple[str, object, str]]]:
        obj, notes = super().as_read(project)
        font = font_as_read(self, self.value.font, project)
        return replace(obj, value=replace(obj.value, font=font)), notes

    def _number(self) -> Lines:
        return Lines(("10",), self.value.font or (LEFT_OUT if self.micro else DEFAULT_FONT))

    def _above(self, height: int) -> int:
        if self.micro:
            # EA1-PGM has a line above the number and one below it.
            return max(0, min(self._number().line_height + 2, height))
        return max(0, min(2 * self._number().label_height, height // 2))

    def grow_margin(self) -> int:
        # On a C-more Micro, `_above` has one pixel above and below the number in any font.
        return 0 if self.micro else super().grow_margin()

    def _room(self, rect: Rect) -> Box:
        if not self.micro:
            return super()._room(rect)
        room, _ = without_label(rect, self.shown_label(), micro=True)
        return Box(room.x, room.y, room.width, room.height)

    def parts(self) -> tuple[StyledObject, ...]:
        label = self.shown_label()
        rect, strip = without_label(self.rect, label, micro=True)
        if not self.micro or label is None or strip is None:
            return (self,)
        return replace(self, rect=rect, label=Label()), label_text(self, label, strip)

    def _draw_micro(self, canvas: Canvas) -> None:
        """Draw what the simulator of an EA3-T4CL shows."""
        room, below = self._room(self.rect), self.pressed_box(self.rect)
        back = _BUTTON_COLOR if self.value.back_color is None else self.value.back_color
        ink = hex_color(self.value.text_color or 0)
        number = Box(room.x, room.y, room.width, below.y - room.y)
        middle = Box(room.x + (room.width - 1) // 2, below.y - 1, 1, below.height + 1)
        line = Box(room.x, below.y - 1, room.width, 1)
        canvas.out.append(rect_element(room, hex_color(back)))
        canvas.out.extend(rect_element(each, ink) for each in (line, middle))
        canvas.out.append(stroke_element(room, ink))
        add_text(canvas, self._number(), number, self.value.text_color or 0)
        top, bottom = below.y + 3, below.bottom - 3
        sides = (room.x + 2, middle.x - 1), (middle.x + 2, room.right - 3)
        for (left, right), (base, tip) in zip(sides, ((bottom, top), (top, bottom)), strict=True):
            if left < right and top < bottom:
                points = f"{left},{base} {right},{base} {decimal((left + right) / 2)},{tip}"
                canvas.out.append(f'<polygon points="{points}" fill="{ink}"/>')

    def draw(self, canvas: Canvas, state: str) -> None:
        if canvas.micro:
            replace(self, micro=True)._draw_micro(canvas)
            return
        number, up, down = self._draw_buttons(canvas)
        add_text(canvas, self._number(), number, self.value.text_color or 0)
        canvas.out.extend((_arrow(up, 0, -1), _arrow(down, 0, 1)))


@dataclass(frozen=True)
class VolumeControl(_SystemArrows):
    """The volume of the panel as ten bars, with buttons for quieter, mute and louder.

    `value.back_color` is the color behind the bars, which are always black. The buttons are as in
    `AdjustContrast`. C-more has another style, which is one button with a text. No field holds its settings.
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (*NAME, *FRAME_TYPE, *group("value", *_BACK), *_REST)
    # OBJECTSTYLE. Without it, C-more shows the button with a text.
    FIXED: ClassVar[tuple[Property, ...]] = (Property(0x2674, 1),)
    PLACEHOLDERS: ClassVar[frozenset[str]] = frozenset({"VOLUME", "VOLUME CONTROL"})
    BUTTONS: ClassVar[int] = 3

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        back = theme.colors(role).back
        clear = contrast(0, back) >= _CLEAR
        return {"frame": theme.frame, "value.back_color": back if clear else _BUTTON_COLOR}

    def problems(self, project: ProjectContents) -> Iterator[str]:
        if reason := _bars_problem(self.value.back_color):
            yield f"value.back_color is {self.value.back_color}. {reason}"

    def _above(self, height: int) -> int:
        # The bars, and the words MIN and MAX.
        return max(0, min(24 + height // 5, height))

    def _button_width(self, width: int) -> int:
        return max(0, width * 3 // 10)

    def draw(self, canvas: Canvas, state: str) -> None:
        bars, quieter, mute, louder = self._draw_buttons(canvas)
        out, high = canvas.out, max(1, bars.height - 24)
        for n in range(10):
            left, right = (bars.x + 4 + (bars.width - 8) * edge // 10 for edge in (n, n + 1))
            top, height = (4, high) if n < 5 else (2 + high // 2, 4)
            if right - left > 1:
                bar = Box(left, bars.y + top, right - left - 1, height)
                out.append(rect_element(bar, "#000000"))
        words = Lines(("MIN",), Font("Arial", 8)), Lines(("MAX",), Font("Arial", 8))
        if bars.width >= 100:  # C-more leaves the words out of a small object.
            line = Box(bars.x, bars.y + 6 + high, bars.width, 14)
            for each, side in zip(words, (Alignment.LEFT, Alignment.RIGHT), strict=True):
                add_text(canvas, each, line, 0, side, checked=True)
        size = max(0, min(mute.width, mute.height)) * 0.4
        x, y = mute.x + mute.width / 2, mute.y + mute.height / 2
        speaker = ((-1, -0.35), (-0.55, -0.35), (0, -0.85), (0, 0.85), (-0.55, 0.35), (-1, 0.35))
        points = " ".join(f"{decimal(x + a * size)},{decimal(y + b * size)}" for a, b in speaker)
        out.append(f'<polygon points="{points}" fill="#000000"/>')
        for part in (0.35, 0.7):
            radius, half = decimal(part * size * 1.3), part * size
            out.append(
                f'<path d="M{decimal(x + 0.2 * size)} {decimal(y - half)}A{radius} {radius} 0 0 1 '
                f'{decimal(x + 0.2 * size)} {decimal(y + half)}" fill="none" stroke="#000000" stroke-width="2"/>'
            )
        out += [_arrow(quieter, -1, 0), _arrow(louder, 1, 0)]


def _bars_problem(back: object) -> str | None:
    """Return why the bars of a `volume` cannot be seen on the color *back*, or None."""
    if not isinstance(back, int) or COLOR.check(back) or contrast(0, back) >= _VISIBLE:
        return None
    return (
        "C-more draws the bars in black, so the operator could not see them. Pass a lighter color."
    )


_ACTIONS = {"hour_up": StepOperation.ADD, "hour_down": StepOperation.SUBTRACT}


@adds(
    ActiveScreenSaver,
    IncDecHour,
    size=BUTTON,
    small=SMALL_BUTTON,
    labeled=LABELED_BUTTON,
    prefix="SY",
    # With it, a button for the hour accepts the word "rectangle", although `IncDecHour` has no such field.
    looks=Looks(frozenset(ObjectStyle), ObjectStyle),
)
def system_button(
    text: str,
    *,
    action: Literal["screen_off", "hour_up", "hour_down"],
    label: str | None = None,
    look: Literal["rectangle", "round"] | None = None,
    **common: Unpack[Common[SystemButtonSettings]],
) -> None:
    """Add a push button that turns the screen off or changes the hour of the panel's clock.

    *action* is one of these:

    - ``screen_off`` turns the backlight off, for example to clean the screen. In C-more's simulator, the next
      touch only turned the screen on again. It did not press the button below the finger. C-more's help
      lists what else turns the screen on, such as an alarm or a screen change by the PLC.
    - ``hour_up`` and ``hour_down`` add an hour to the clock of the panel or subtract one, for daylight
      saving time.

    Nobody has tried the buttons on a panel. Nobody has pressed ``hour_up`` and ``hour_down`` in the
    simulator either, because they could change the clock of the PC. What they do is from C-more's help.
    """
    call = Call("system_button", text, common, label=label, look=look)
    operation = _ACTIONS.get(action) if isinstance(action, str) else None
    if operation is not None:
        call.cls = IncDecHour
        if call.setting("look") not in (None, ObjectStyle.RECTANGLE):
            call.refuse(
                "look",
                f"The button with action={shown(action)} is always a rectangle. Pass 'rectangle', or leave "
                "look= out.",
            )
        call.set("action", action, {"operation": operation})
    elif action != "screen_off":
        call.wrong("action", action, "Pass one of 'screen_off', 'hour_up', 'hour_down'.")
    call.text("text", text, "content.text")
    call.place("secondary")


@adds(AdjustContrast, size=(160, 136), small=(149, 128), prefix="BR")
def brightness(label: str, **common: Unpack[Common[BrightnessSettings]]) -> None:
    """Add the brightness of the screen, with *label* above it, a button to raise it and one to lower it.

    C-more's help says that the up arrow makes the screen brighter, and the down arrow makes it darker. In
    C-more's simulator, a press did not change the number. Nobody has tried it on a panel.

    The buttons are always light gray with black arrows. The colors and the font in ``settings=`` are those
    of the number. A frame with thick sides, such as ``raised``, makes the object larger, so that each
    button has room for a finger.

    On a C-more Micro, the arrows have the color of the number, and the buttons have its back color. The
    object has no frame there, and the label is a separate text. In the simulator of an EA3-T4CL, a press
    changes the number.
    """
    call = Call("brightness", label, common)
    call.label(label)
    call.place("reading", parts=(AdjustContrast.BUTTONS, 1))


@adds(VolumeControl, size=(240, 136), small=(228, 128), prefix="VO")
def volume(label: str, **common: Unpack[Common[VolumeSettings]]) -> None:
    """Add the volume of the panel as ten bars, with *label* above them, and three buttons below.

    The buttons are quieter, mute and louder. In C-more's simulator, each press of an arrow changed one bar,
    and mute turned the sound off and on again. Nobody has tried them on a panel. A CM5 panel needs a USB
    audio adapter to play a sound file.

    The bars and the arrows are always black. ``settings={"value.back_color": 15}`` changes the color behind
    the bars. A frame with thick sides makes the object larger, as with `brightness`.
    """
    call = Call("volume", label, common)
    call.label(label)
    back = call.setting("value.back_color")
    if reason := _bars_problem(back):
        call.wrong("settings['value.back_color']", back, reason)
    call.place("reading", parts=(VolumeControl.BUTTONS, 1))
