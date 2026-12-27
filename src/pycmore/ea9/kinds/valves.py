"""The valve, which shows two limit switches."""

from __future__ import annotations

import math
from collections.abc import Iterator, Mapping
from dataclasses import KW_ONLY, dataclass, field
from enum import IntEnum
from typing import TYPE_CHECKING, Any, ClassVar, Literal, Unpack

from ...tags import device_name
from .._calls import Call, Common, adds
from .._checks import same_address
from .._draw import (
    Box,
    Canvas,
    Face,
    add_text,
    draw_control,
    fit_text,
    hex_color,
    picture_room,
    rect_element,
    text_edges,
    text_lines,
)
from .._fonts import Font
from .._object import Label, ProjectContents, StyledObject, ValueStyle
from .._palette import contrast
from .._rect import Rect
from .._schema import (
    COLOR,
    DISCRETE,
    END,
    FONT,
    FRAME_TYPE,
    LABEL,
    NAME,
    ON_OFF,
    VISIBILITY,
    Each,
    Frame,
    LanguageText,
    Prop,
    TagRef,
    choice,
    rows,
)
from .._sizes import LABELED_BUTTON

if TYPE_CHECKING:
    from .._settings import ValveSettings
    from ..themes import Theme

__all__ = ["TextPosition", "ValveIndicator", "ValveStyle", "valve"]


class ValveStyle(IntEnum):
    """The side of the valve that has the actuator."""

    UP = 1
    DOWN = 0
    RIGHT = 2
    LEFT = 3


class TextPosition(IntEnum):
    """Where the text of the state is: at one side of the valve, or on its actuator."""

    TOP = 0
    BOTTOM = 1
    LEFT = 2
    RIGHT = 3
    ON_OBJECT = 4


_STATES = 3  # Open, closed, and neither or both.
_OPEN, _CLOSED, _BETWEEN = range(_STATES)
_ARRAYS = ("texts", "text_colors", "back_colors", "text_blink", "back_blink")
_BLACK, _WHITE = 0, 15
_GRAY = 12  # C-more fills the object with this color if `transparent` is not True.
# The parts of the object in C-more's simulator. A text at a side takes a part of the object, and the
# valve is a square in the rest, with a margin. The actuator is a part of that square.
_STRIP = 0.3
_MARGIN = 5
_ACTUATOR = 5 / 7, 0.19
_SHADE = 10  # The height of the gray shade at the bottom of the frame `simple`.
_SMALLEST = 8  # The least width of a valve. C-more draws a smaller one as a dot, or not at all.


@dataclass(frozen=True)
class ValveIndicator(StyledObject):
    """A valve with the state that its two limit switches report.

    `opened` is on while the valve is open, and `closed` while it is closed. C-more has three looks:

    - open, while only `opened` is on
    - closed, while only `closed` is on
    - the third look, while both are off, and also while both are on

    `texts`, `text_colors`, `back_colors`, `text_blink` and `back_blink` have an entry for each look, in
    this order. `back_colors` are the colors of the valve. A valve with `back_blink` changes between that
    color and its opposite, such as yellow and blue. With `transparent`, the valve has no gray area behind
    it. All this was seen in C-more's simulator.

    `write_ea9` refuses these:

    - only one tag, because C-more then shows a wrong state. In C-more's simulator, a valve with only
      `opened` was closed while the tag was off, and moving while it was on.
    - the same tag, or two tags with the same address, for both
    - a tuple that does not have three entries
    - a size that leaves no room for the valve
    - a fill effect for the valve in `extra`, because C-more drops it
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *rows(
            ("opened", 0x3090, TagRef(DISCRETE, needed=True, writes=False)),
            ("closed", 0x3091, TagRef(DISCRETE, needed=True, writes=False)),
            ("object_style", 0x2674, choice(ValveStyle)),
            ("text_position", 0x228F, choice(TextPosition)),
            ("texts", 0xE29E, Each(LanguageText(40), _STATES, gaps=False)),
            ("text_colors", 0xB10E, Each(COLOR, _STATES, gaps=False)),
            ("back_colors", 0xB10F, Each(COLOR, _STATES, gaps=False)),
            ("text_font", 0x312D, FONT),
            ("text_blink", 0x929F, Each(ON_OFF, _STATES, gaps=False)),
            ("back_blink", 0x92A1, Each(ON_OFF, _STATES, gaps=False)),
            ("transparent", 0x16F2, ON_OFF),
        ),
        *LABEL,
        *VISIBILITY,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = ("page",)
    EXTRA_NAMES: ClassVar[Mapping[int, str]] = {0xB2A0: "TEXTBACKEFFECTARRAY"}
    REFUSED_EXTRA: ClassVar[Mapping[int, str]] = {
        0xB2A0: "C-more fills the valve with one color and drops the effect."
    }
    MICRO_ADVICE: ClassVar[str] = "Use two lamps instead, one for each limit switch."
    COUNTS_FRAME: ClassVar[bool] = True
    DRAWN: ClassVar[frozenset[str]] = frozenset(
        {
            *("object_style", "text_position", "transparent", "text_font"),
            *("texts", "text_colors", "back_colors"),
        }
    )
    NO_LOOK: ClassVar[frozenset[str | int]] = frozenset({"opened", "closed"})

    _: KW_ONLY
    opened: str | None = None
    closed: str | None = None
    object_style: ValveStyle | None = None
    text_position: TextPosition | None = None
    texts: tuple[str | tuple[str, ...], ...] | None = None
    text_colors: tuple[int, ...] | None = None
    back_colors: tuple[int, ...] | None = None
    text_font: Font | None = None
    text_blink: tuple[bool, ...] | None = None
    back_blink: tuple[bool, ...] | None = None
    transparent: bool | None = None
    label: Label = field(default_factory=Label)

    @property
    def _position(self) -> TextPosition:
        # In C-more, the text is on the actuator if the file does not say where it is.
        return TextPosition.ON_OBJECT if self.text_position is None else self.text_position

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        # Green and red mean the opposite in some plants. So an open valve is white, and a closed one gray.
        backs = [_WHITE, theme.border, theme.warning.back]
        if self.back_colors is not None and len(self.back_colors) == _STATES:
            backs = list(self.back_colors)
        clear = self.transparent is not False
        behind = backs if self._position == TextPosition.ON_OBJECT else [_GRAY] * _STATES
        texts = [max(_BLACK, _WHITE, key=lambda color: contrast(color, back)) for back in behind]
        if clear and self._position != TextPosition.ON_OBJECT:
            texts = [theme.label.text] * _STATES
        return {
            "frame": theme.frame,
            "transparent": True,
            "text_colors": tuple(texts),
            "back_colors": tuple(backs),
            "text_font": theme.button_font,
        }

    def problems(self, project: ProjectContents) -> Iterator[str]:
        both = ""
        if self.opened is not None and self.opened == self.closed:
            both = f"opened and closed are both {self.opened!r}"
        opened, closed = self.known_tag(project, "opened"), self.known_tag(project, "closed")
        if not both and opened and same_address(opened, closed):
            both = (
                f"opened is {self.opened!r} and closed is {self.closed!r}, and both have the address "
                f"{opened.address} of {device_name(opened)}"
            )
        if both:
            yield (
                f"{both}. The valve would never be open or closed. Pass a tag for each limit switch."
            )
        for name in _ARRAYS:
            if (value := getattr(self, name)) is not None and len(value) != _STATES:
                yield (
                    f"{name} has {len(value)} {'entry' if len(value) == 1 else 'entries'}. Pass three: "
                    "for open, for closed, and for neither or both."
                )
        if self.placed and (problem := self._no_room(self.rect)):
            yield f"rect is {self.rect.width} x {self.rect.height} pixels. {problem}"

    # -------------------------------------------------------------------- the size

    def _inside(self, rect: Rect) -> tuple[int, int]:
        """Return the width and the height that the frame and the label leave in *rect*."""
        across, down = text_edges(self.shown_frame(), self.shown_label(), groove=True)
        return rect.width - across, rect.height - down

    def _valve_side(self, room: tuple[int, int]) -> int:
        """Return the width of the valve, which is as high as wide, in an object with *room* inside."""
        part = 1 if self._position == TextPosition.ON_OBJECT else 1 - _STRIP
        return int(part * min(room)) - 2 * _MARGIN

    def _text_room(self, room: tuple[int, int]) -> tuple[int, int]:
        """Return the length and the height that a line of text has in an object with *room* inside."""
        width, height = room
        if self._position == TextPosition.ON_OBJECT:
            side = self._valve_side(room)
            return round(_ACTUATOR[0] * side), round(_ACTUATOR[1] * side)
        if self._position in (TextPosition.LEFT, TextPosition.RIGHT):
            return height, round(_STRIP * width)
        return width, round(_STRIP * height)

    def _no_room(self, rect: Rect) -> str | None:
        """Return why C-more shows no valve in the size of *rect*, or None."""
        room = self._inside(rect)
        if self._valve_side(room) >= _SMALLEST:
            return None
        part = 1 if self._position == TextPosition.ON_OBJECT else 1 - _STRIP
        least = math.ceil((_SMALLEST + 2 * _MARGIN) / part)
        width, height = least + rect.width - room[0], least + rect.height - room[1]
        return (
            f"C-more has no room for the valve. Make it at least {width} x {height} pixels"
            f"{self.or_thinner_frame()}."
        )

    def size_problem(self, rect: Rect, *, touch: int, project: ProjectContents) -> str | None:
        return self._no_room(rect)

    def standard_width(self, width: int, project: ProjectContents) -> int:
        """Return *width*, or more if a text on the actuator needs it."""
        # With a width of 1, the layout asks for the least one. The user can make the object smaller.
        if width == 1 or self._position != TextPosition.ON_OBJECT:
            return width
        return max(
            width,
            self._least() + text_edges(self.shown_frame(), self.shown_label(), groove=True)[0],
        )

    def standard_height(self, height: int, project: ProjectContents) -> int:
        """Return *height*, or more if the frame, the label or a text needs it."""
        taken = text_edges(self.shown_frame(), self.shown_label(), groove=True)[1]
        return max(height, self._least() + taken)

    def _least(self) -> int:
        """Return the least height inside the frame that shows each word of the texts.

        For a text on the actuator, it is the least width too.
        """
        found = [text_lines(text, self.text_font) for text in self.texts or ()]
        words = [(lines, word) for lines in found for line in lines.lines for word in line.split()]
        long = max((math.ceil(lines.width(word)[0]) for lines, word in words), default=0)
        high = max((lines.text_height(micro=False) for lines in found), default=0)
        if self._position == TextPosition.ON_OBJECT:
            return math.ceil(max(long / _ACTUATOR[0], high / _ACTUATOR[1])) + 2 * _MARGIN + 1
        if self._position in (TextPosition.LEFT, TextPosition.RIGHT):
            return long
        return math.ceil(high / _STRIP)

    # -------------------------------------------------------------------- the preview

    def states(self) -> dict[str, str]:
        return {
            "off": "while it is closed",
            "on": "while it is open",
            "between": "while both switches are off, or both are on",
        }

    def look_tags(self) -> tuple[str, ...]:
        return tuple(tag for tag in (self.opened, self.closed) if tag is not None)

    def value_state(self, state: str) -> str:
        opened = self.seen.get(self.opened, state == "on")
        closed = self.seen.get(self.closed, state == "off")
        return "between" if bool(opened) == bool(closed) else "on" if opened else "off"

    def draw(self, canvas: Canvas, state: str) -> None:
        number = {"on": _OPEN, "off": _CLOSED}.get(state, _BETWEEN)

        def entry(values: tuple[Any, ...] | None, default: Any) -> Any:
            return values[number] if values is not None and number < len(values) else default

        frame, label, rect = self.shown_frame(), self.shown_label(), self.rect
        back: int | None = _GRAY
        if self.transparent:
            # C-more fills it with the back color of the label. Without a label, the page shows.
            back = None if label is None else label.back_color
        # The edges of a frame stay gray.
        edges = _GRAY if frame else back
        empty = Face(text_lines("", None), ValueStyle(back_color=edges), empty=None, sunken=True)
        start = len(canvas.out)
        draw_control(canvas, rect, frame, label, empty)
        if back is None and frame:
            del canvas.out[start]  # The first element fills the object, and here the page shows.
        box = picture_room(rect, frame, label, sunken=True)
        if back != edges and back is not None:
            sides = (1, 1, 1, _SHADE) if frame == Frame.SIMPLE else (0, 0, 0, 0)
            canvas.out.append(rect_element(box.inset(*sides), hex_color(back)))
        strip, rest = self._parts(box)
        side = self._valve_side((box.width, box.height))
        place = self._draw_valve(canvas, rest, side, hex_color(entry(self.back_colors, _GRAY)))
        self._draw_text(
            canvas,
            strip or place,
            entry(self.texts, None),
            entry(self.text_colors, _BLACK),
        )

    def _parts(self, box: Box) -> tuple[Box | None, Box]:
        """Return the part of *box* for the text, or None if it is on the valve, and the other part."""
        across, down = round(_STRIP * box.width), round(_STRIP * box.height)
        left, right = box.width - across, box.height - down
        return {
            TextPosition.TOP: (box.inset(0, 0, 0, right), box.inset(0, down, 0, 0)),
            TextPosition.BOTTOM: (box.inset(0, right, 0, 0), box.inset(0, 0, 0, down)),
            TextPosition.LEFT: (box.inset(0, 0, left, 0), box.inset(across, 0, 0, 0)),
            TextPosition.RIGHT: (box.inset(left, 0, 0, 0), box.inset(0, 0, across, 0)),
            TextPosition.ON_OBJECT: (None, box),
        }[self._position]

    def _draw_valve(self, canvas: Canvas, box: Box, side: int, fill: str) -> Box:
        """Draw the valve in the middle of *box*, *side* pixels wide, and return its actuator."""
        side = max(side, 0)
        x, y = box.x + (box.width - side) / 2, box.y + (box.height - side) / 2
        turn = ValveStyle.DOWN if self.object_style is None else self.object_style

        def at(across: float, down: float) -> tuple[float, float]:
            """Return a point of the valve. The arguments are for one with the actuator at the top."""
            across, down = {
                ValveStyle.UP: (across, down),
                ValveStyle.DOWN: (across, 1 - down),
                ValveStyle.RIGHT: (1 - down, across),
                ValveStyle.LEFT: (down, across),
            }[turn]
            return x + side * across, y + side * down

        width, height = _ACTUATOR
        start = (1 - width) / 2
        shapes = (
            ((0.39, height), (0.61, height), (0.61, 0.64), (0.39, 0.64)),
            ((0, 0.29), (1, 1), (1, 0.29), (0, 1)),
            ((start, 0), (1 - start, 0), (1 - start, height), (start, height)),
        )
        for shape in shapes:
            points = " ".join(f"{a:.1f},{b:.1f}" for a, b in (at(*point) for point in shape))
            canvas.out.append(
                f'<polygon points="{points}" fill="{fill}" stroke="#000000" stroke-width="1"/>'
            )
        (left, top), (right, bottom) = at(start, 0), at(1 - start, height)
        left, right, top, bottom = (*sorted((left, right)), *sorted((top, bottom)))
        return Box(round(left), round(top), round(right - left), round(bottom - top))

    def _draw_text(self, canvas: Canvas, box: Box, text: Any, color: int) -> None:
        """Draw *text* in *box*. C-more turns it if it is beside the valve."""
        size, position = (self.rect.width, self.rect.height), self._position
        on_valve = position == TextPosition.ON_OBJECT
        upright = position in (TextPosition.TOP, TextPosition.BOTTOM)
        other = "use a smaller font"
        if on_valve:
            upright = self.object_style not in (ValveStyle.RIGHT, ValveStyle.LEFT)
            other += ", or put the text above the valve with the text_position 'top'"
        lines, flaw = fit_text(
            canvas,
            text_lines(text, self.text_font),
            self._text_room(self._inside(self.rect)),
            size,
            share=(1, _STRIP) if upright and not on_valve else (0, 0),
            other=other if on_valve else "",
        )
        if upright:
            add_text(canvas, lines, box, color, flaw=flaw, checked=True)
            return
        # C-more turns the text to the right at the left side, and to the left at the right side.
        to_right = position == TextPosition.LEFT or (
            on_valve and self.object_style == ValveStyle.LEFT
        )
        x, y = box.x + box.width / 2, box.y + box.height / 2
        turned = Box(round(x - box.height / 2), round(y - box.width / 2), box.height, box.width)
        canvas.out.append(f'<g transform="rotate({90 if to_right else -90} {x} {y})">')
        add_text(canvas, lines, turned, color, checked=True)
        canvas.out.append("</g>")
        if flaw:
            canvas.flag(flaw, box.x, box.y, box.width, box.height)


@adds(
    ValveIndicator,
    size=LABELED_BUTTON[0],
    small=LABELED_BUTTON[1],
    prefix="VA",
    forms=(("opened", "closed"),),
)
def valve(
    label: str,
    *,
    opened: object | None = None,
    closed: object | None = None,
    look: Literal["up", "down", "right", "left"] | None = None,
    **common: Unpack[Common[ValveSettings]],
) -> None:
    """Add a valve that shows its two limit switches, with *label* above it.

    *opened* is a Discrete tag that is on while the valve is open. *closed* is a Discrete tag that is on
    while it is closed. The valve is white and says OPEN, or gray and says CLOSED. While both tags are off,
    it is yellow and says MOVING.

    C-more also shows MOVING while both tags are on. That is a fault of the limit switches, and the valve
    can then be open or closed. This was seen in C-more's simulator. The guide "Screens from Python" shows
    a valve that says FAULT for it.

    For a valve with one limit switch, use a `lamp`:

        lamp("V7", tag="V7_Open", on="OPEN", off="NOT OPEN")

    *look* is the side of the actuator, ``up`` if you leave it out. ``settings=`` changes the texts and the
    colors. Each has three entries: for open, for closed, and for the rest:

        valve(
            "V8",
            opened="V8_Open",
            closed="V8_Closed",
            settings={"texts": ("AUF", "ZU", "FÄHRT"), "back_colors": (33, 18, 24)},
        )
    """
    call = Call("valve", label, common, look=look)
    call.label(label)
    call.default("object_style", ValveStyle.UP)
    # At the bottom, the frame `simple` has a gray shade, which makes a light text hard to read.
    call.default("text_position", TextPosition.TOP)
    call.default("texts", ("OPEN", "CLOSED", "MOVING"))
    if opened is None or closed is None:
        missing, other = ("opened", closed) if opened is None else ("closed", opened)
        advice = "Pass a tag for each limit switch."
        if other is not None:
            text = "CLOSED" if opened is None else "OPEN"
            advice = (
                "With one tag, C-more shows a wrong state. For a valve with one limit switch, use a "
                f'lamp with on="{text}" and off="NOT {text}".'
            )
        call.wrong(missing, None, advice)
    if opened is not None:
        call.tag(opened, "opened", "opened")
    if closed is not None:
        call.tag(closed, "closed", "closed")
    call.place("page")
