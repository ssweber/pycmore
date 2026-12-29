"""The boxes, lines and circles.

C-more uses the condition of `visible=` and the colors of a bit only if `advanced` is set.
`write_ea9` sets it for them.
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Mapping, Set
from dataclasses import KW_ONLY, dataclass, replace
from enum import IntEnum
from typing import TYPE_CHECKING, Any, ClassVar, Literal, Self, Unpack

from .. import _blocks
from .._calls import Call, Common, adds, current_theme
from .._draw import Canvas, decimal, hex_color
from .._object import ProjectContents, StyledObject
from .._schema import (
    COLOR,
    DISCRETE,
    END,
    FLAG,
    NAME,
    NUMBER,
    ON_OFF,
    UNKNOWN,
    VISIBILITY,
    Choice,
    Int,
    Looks,
    OnOff,
    Prop,
    TagRef,
    choice,
    rows,
)
from .._sizes import BUTTON, SMALL_BUTTON
from .._values import shown
from .._warned import NAME as OBJECT
from .._warned import Flaw
from ..themes import STATES, role_advice

if TYPE_CHECKING:
    from .._rect import Rect
    from .._settings import BoxSettings, CircleSettings, LineSettings
    from ..themes import Theme

__all__ = [
    "BoxLook",
    "Circle",
    "Line",
    "LineEnds",
    "LineStart",
    "LineStyle",
    "Rectangle",
    "RectangleStyle",
    "box",
    "circle",
    "line",
]

_TOLERANCE = 1  # A turned shape may reach this many pixels past the edge of the panel.
# C-more uses these for a color that is not in the file.
_BLACK, _RED = 0, 16


class RectangleStyle(IntEnum):
    """The form of a `Rectangle`, by its number in the file. `BoxLook` describes the forms."""

    RECTANGLE = 0
    ROUNDED = 1
    TRAPEZOID = 2
    PARALLELOGRAM = 3
    POLYGON = 4


class BoxLook(IntEnum):
    """The form of a `box`.

    The setting `corner` is the radius of a rounded corner in pixels. For a trapezoid and a
    parallelogram it is a part of the width, such as 0.25. The most is 0.5 for a trapezoid, and it must be
    less than 1 for a parallelogram. The setting `sides` is for a polygon. A triangle points up. To turn it,
    set `angle` to 90, 180 or 270.
    """

    RECTANGLE = 0
    ROUNDED = 1
    TRAPEZOID = 2
    PARALLELOGRAM = 3
    POLYGON = 4
    # Not a number of C-more. It is a trapezoid whose two upper corners meet in the middle.
    TRIANGLE = 5


class LineStyle(IntEnum):
    """How a line is drawn."""

    SOLID = 0
    DASH = 1
    DOT = 2


class LineEnds(IntEnum):
    """The arrows of a `line`. Its setting `turn` says where the line starts."""

    NONE = 0
    END = 1
    START = 2
    BOTH = 3


class LineStart(IntEnum):
    """The corner of its rectangle where a line starts. It ends in the opposite corner."""

    TOP_LEFT = 0
    TOP_RIGHT = 1
    BOTTOM_LEFT = 2
    BOTTOM_RIGHT = 3


@dataclass(frozen=True)
class _OnOffNumber(OnOff):
    """An `OnOff` that the file holds as the number 1 or 0."""

    def encode(self, value: Any) -> int:
        return int(value)

    def decode(self, stored: Any) -> Any:
        return bool(stored) if type(stored) is int and stored in (0, 1) else UNKNOWN


#: The thickness of a line that has no `line_width` of its own, in pixels.
_LINE_WIDTH = 2


@dataclass(frozen=True)
class Angle(Int):
    """An angle in degrees. The file holds a negative one as its 16-bit two's complement."""

    def encode(self, value: Any) -> int:
        return int(value) % 0x10000

    def decode(self, stored: Any) -> Any:
        if type(stored) is not int:
            return UNKNOWN
        value = stored - 0x10000 if stored >= 0x8000 else stored
        return UNKNOWN if self.check(value) else value


_ADVANCED = rows(("advanced", 0x11FA, FLAG))
_LINE = rows(
    ("line_width", 0x26B8, Int(1, 4)),
    ("line_color", 0x30D6, COLOR),
    ("line_style", 0x26B6, choice(LineStyle)),
)
_ANGLE = rows(("angle", 0x36B9, Angle(-360, 360)))
_FILL = rows(
    ("fill", 0x36BA, _OnOffNumber()),
    ("tag", 0x3076, TagRef(DISCRETE, needed=False, writes=False)),
    ("on_color", 0x30D7, COLOR),
    ("off_color", 0x30D8, COLOR),
)


@dataclass(frozen=True)
class _Shape(StyledObject):
    """What the three shapes have in common. It is not a type of the editor."""

    ROLES: ClassVar[tuple[str, ...]] = ("panel", *STATES)
    SHAPE: ClassVar[bool] = True
    NO_LOOK: ClassVar[frozenset[str | int]] = frozenset({"advanced"})
    DRAWN: ClassVar[frozenset[str]] = frozenset(
        {"line_width", "line_color", "line_style", "fill", "on_color", "off_color"}
    )

    _: KW_ONLY
    advanced: bool = False
    line_width: int | None = None
    line_color: int | None = None
    line_style: LineStyle | None = None
    angle: int | None = None
    fill: bool | None = None
    tag: str | None = None
    on_color: int | None = None
    off_color: int | None = None

    def problems(self, project: ProjectContents) -> Iterator[str]:
        if self.tag is not None and self.fill is False:
            yield f"tag is {self.tag!r} and fill is False. Set fill to True, or remove the tag."

    def warnings_left(self, project: ProjectContents) -> list[str]:
        found = super().warnings_left(project)
        if turned := self._turned(project):
            left, top, right, bottom = turned
            # Like an object without an angle, the rectangle itself may reach past the right or the lower edge.
            across = max(project.panel.width, self.rect.right) + _TOLERANCE
            down = max(project.panel.height, self.rect.bottom) + _TOLERANCE
            if min(left, top) < -_TOLERANCE or right > across or bottom > down:
                text = (
                    f"has the angle {self.angle}. C-more turns it around its middle, so it reaches from "
                    f"({round(left)}, {round(top)}) to ({round(right)}, {round(bottom)}). The panel does "
                    "not show the part past its edge. Move the shape, or change the angle."
                )
                short = (
                    f"{OBJECT} has the angle {self.angle}, and reaches past the edge of the panel"
                )
                advice = ("Move the shape, or change its angle.",)
                found.append(Flaw(text, kind="drawing", short=short, advice=advice))
        return found

    def _corners(self) -> tuple[tuple[float, float], ...]:
        """Return the corners as parts of the width and of the height, or () if no angle changes the shape."""
        return ()

    def _turned(self, project: ProjectContents) -> tuple[float, float, float, float] | None:
        """Return the left, top, right and bottom of the shape after its turn, or None without a turn."""
        rect, corners = self.rect, self._corners()
        # A C-more Micro does not turn a shape.
        if not (self.angle or 0) % 360 or not self.placed or project.micro or not corners:
            return None
        turn = math.radians(self.angle or 0)
        cos, sin = math.cos(turn), math.sin(turn)
        points = [((x - 0.5) * rect.width, (y - 0.5) * rect.height) for x, y in corners]
        across = [rect.x + rect.width / 2 + x * cos - y * sin for x, y in points]
        down = [rect.y + rect.height / 2 + x * sin + y * cos for x, y in points]
        return min(across), min(down), max(across), max(down)

    def fitted(self, project: ProjectContents) -> Self:
        if self.tag is not None:
            return replace(self, advanced=True)
        if not self.advanced and not self.visibility.enabled:
            return self
        # C-more converts an advanced shape to one that has a color for each state of a bit. Without
        # a tag there is no bit, so both colors are the same.
        return replace(self, advanced=True, off_color=self.on_color)

    def _fill_color(self, state: str) -> int:
        """Return the color of the area, or of a line with a tag."""
        color = self.off_color if self.tag is not None and state == "off" else self.on_color
        return _RED if color is None else color

    def _turn(self, canvas: Canvas) -> str:
        """Return the attribute that turns the drawing around its middle, or nothing."""
        if canvas.micro or not (self.angle or 0) % 360:
            return ""
        x, y = self.rect.x + self.rect.width / 2, self.rect.y + self.rect.height / 2
        return f' transform="rotate({self.angle} {decimal(x)} {decimal(y)})"'

    def _stroke(self, color: int) -> str:
        width = self.line_width or 1
        dashes = {LineStyle.DASH: "6 3", LineStyle.DOT: "2 2"}.get(
            self.line_style or LineStyle.SOLID
        )
        dashed = f' stroke-dasharray="{dashes}"' if dashes else ""
        return f'stroke="{hex_color(color)}" stroke-width="{width}"{dashed}'


class _Area(_Shape):
    """What a rectangle and a circle have in common."""

    def problems(self, project: ProjectContents) -> Iterator[str]:
        yield from super().problems(project)
        # The field also accepts a plain number, which has no name.
        width, style = self.line_width or 1, LineStyle(self.line_style or LineStyle.SOLID)
        if width > 1 and style is not LineStyle.SOLID and self.fitted(project).advanced:
            yield (
                f"line_width is {width} and line_style is {shown(style)}. C-more draws a dashed or "
                "dotted edge 1 pixel wide if the shape has a tag or a condition, or if advanced is "
                "True. Set line_width to 1 or line_style to 'solid'."
            )

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        color = theme.colors(role).back
        return {
            "line_color": theme.border,
            "fill": True,
            "on_color": color,
            # Without a tag, `fitted` sets this color if the file needs it.
            "off_color": None if self.tag is None else theme.idle.back,
        }

    def _holds(self, rect: Rect) -> bool:
        """Return True if the area covers all of *rect*."""
        own = self.rect
        return (
            own.x <= rect.x
            and own.y <= rect.y
            and rect.right <= own.right
            and rect.bottom <= own.bottom
        )

    def surface(self, rect: Rect) -> int | None:
        if self.fill is False or (self.angle or 0) % 180 or not self._holds(rect):
            return None
        # One color cannot match both states of a bit. The texts match the area while it is off.
        return self._fill_color("off")

    def _paint(self, state: str) -> str:
        inside = "none" if self.fill is False else hex_color(self._fill_color(state))
        edge = _BLACK if self.line_color is None else self.line_color
        return f'fill="{inside}" {self._stroke(edge)}'


# Pictures of C-more 9.03 show the numbers below. Those for `corner` are for a file without it.
_RADIUS = 6
_SLOPES = {RectangleStyle.TRAPEZOID: 0.2, RectangleStyle.PARALLELOGRAM: 0.3}
_WITH_CORNER = (RectangleStyle.ROUNDED, RectangleStyle.TRAPEZOID, RectangleStyle.PARALLELOGRAM)
#: The corners of a polygon as parts of its width and of its height, by its number of sides.
_POLYGONS: dict[int, tuple[tuple[float, float], ...]] = {
    4: ((0, 0), (1, 0), (1, 1), (0, 1)),
    5: ((0.5, 0), (1, 0.35), (0.75, 1), (0.25, 1), (0, 0.35)),
    6: ((0.25, 0), (0.75, 0), (1, 0.5), (0.75, 1), (0.25, 1), (0, 0.5)),
    8: (
        *((0.25, 0), (0.75, 0), (1, 0.25), (1, 0.75)),
        *((0.75, 1), (0.25, 1), (0, 0.75), (0, 0.25)),
    ),
}


_RADIUS_RANGE = "For a rounded box, it is a radius in pixels. Pass 1 or more."


def _corner_problem(style: RectangleStyle | None, corner: float | None) -> str | None:
    """Return why C-more would draw another form than *style* with *corner*, or None."""
    if corner is None:
        return None
    if style is RectangleStyle.TRAPEZOID and not 0 <= corner <= 0.5:
        return "For a trapezoid, it is a part of the width. Pass 0 to 0.5."
    if style is RectangleStyle.PARALLELOGRAM and not 0 <= corner < 1:
        return "For a parallelogram, it is a part of the width. Pass 0 or more, and less than 1."
    if style is RectangleStyle.ROUNDED and corner < 0:
        return _RADIUS_RANGE
    return None


@dataclass(frozen=True)
class Rectangle(_Area):
    """A rectangle, or another form of `RectangleStyle`.

    If `tag` is set, the area has `on_color` while the bit is on, and `off_color` while it is off.
    Without a tag it has `on_color`. If `fill` is None, C-more fills the area. If an advanced
    rectangle has no tag, `write_ea9` writes `on_color` in place of its `off_color`.
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *_ADVANCED,
        *_LINE,
        *rows(
            ("object_style", 0x2674, choice(RectangleStyle)),
            ("sides", 0x26BD, Choice(frozenset({4, 5, 6, 8}))),
        ),
        *_ANGLE,
        *_FILL,
        *VISIBILITY,
        *END,
        *rows(("corner", 0x56C1, NUMBER)),
    )
    DRAWN: ClassVar[frozenset[str]] = _Shape.DRAWN | {"object_style", "sides", "corner", "angle"}

    _: KW_ONLY
    object_style: RectangleStyle | None = None
    sides: int | None = None
    corner: float | None = None

    def ignored(self) -> dict[str, str]:
        if self.given is None:
            # C-more's editors write these settings themselves, such as a corner of 0.25 for a polygon.
            return {}
        found = {}
        if self.object_style is not RectangleStyle.POLYGON:
            found["sides"] = "only a polygon has sides. Pass look='polygon', or leave sides out."
        if self.object_style not in _WITH_CORNER and self.corner:
            words = ", ".join(shown(BoxLook(style)) for style in _WITH_CORNER)
            found["corner"] = (
                f"only these looks have it: {words}. Pass one of them, or leave corner out."
            )
        return found

    def problems(self, project: ProjectContents) -> Iterator[str]:
        yield from super().problems(project)
        if reason := _corner_problem(self.object_style, self.corner):
            yield f"corner is {shown(self.corner)}. {reason}"

    def _holds(self, rect: Rect) -> bool:
        whole = (None, RectangleStyle.RECTANGLE, RectangleStyle.ROUNDED)
        return self.object_style in whole and super()._holds(rect)

    def size_warning(self, rect: Rect, *, touch: int) -> str | None:
        if not (self.angle or 0) % 180 or rect.width == rect.height:
            return None
        text = (
            f"C-more turns it by {self.angle} degrees and then draws it {rect.height} x {rect.width} "
            "pixels, so it leaves its rectangle and can cover other objects. Pass the same number "
            "for width= and height=."
        )
        short = f"{OBJECT} leaves its rectangle, because C-more turns it by {self.angle} degrees"
        advice = ("Pass the same number for width= and height=.",)
        return Flaw(text, kind="drawing", short=short, advice=advice)

    def _corners(self) -> tuple[tuple[float, float], ...]:
        return self._slanted() or _POLYGONS[4]

    def _slanted(self) -> tuple[tuple[float, float], ...] | None:
        """Return the corners as parts of the width and of the height, or None for a rectangle."""
        style = RectangleStyle(self.object_style or RectangleStyle.RECTANGLE)
        if style is RectangleStyle.POLYGON:
            return _POLYGONS[self.sides or 8]
        if style not in _SLOPES:
            return None
        part = _SLOPES[style] if self.corner is None else self.corner
        right = 1 - part if style is RectangleStyle.TRAPEZOID else 1
        bottom = 1 if style is RectangleStyle.TRAPEZOID else 1 - part
        return (part, 0), (right, 0), (bottom, 1), (0, 1)

    def draw(self, canvas: Canvas, state: str) -> None:
        inset, rect = (self.line_width or 1) / 2, self.rect
        x, y = rect.x + inset, rect.y + inset
        width, height = max(0, rect.width - 2 * inset), max(0, rect.height - 2 * inset)
        paint = self._paint(state)
        paint += self._turn(canvas)
        if (corners := self._slanted()) is not None:
            points = " ".join(
                f"{decimal(x + across * width)},{decimal(y + down * height)}"
                for across, down in corners
            )
            canvas.out.append(f'<polygon points="{points}" stroke-linejoin="round" {paint}/>')
            return
        if self.object_style == RectangleStyle.ROUNDED:
            radius = _RADIUS if self.corner is None else max(0, self.corner)
            across, down = min(radius, width / 2), min(radius, height / 2)
            paint = f'rx="{decimal(across)}" ry="{decimal(down)}" {paint}'
        canvas.out.append(
            f'<rect x="{decimal(x)}" y="{decimal(y)}" width="{decimal(width)}" '
            f'height="{decimal(height)}" {paint}/>'
        )


@dataclass(frozen=True)
class Circle(_Area):
    """A circle or an ellipse. The colors are those of a `Rectangle`."""

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *_ADVANCED,
        *_LINE,
        *rows(("ellipse", 0x1453, ON_OFF)),
        *_ANGLE,
        *_FILL,
        *VISIBILITY,
        *END,
    )
    DRAWN: ClassVar[frozenset[str]] = _Shape.DRAWN | {"ellipse", "angle"}

    _: KW_ONLY
    ellipse: bool | None = None

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        return {"ellipse": True, **super().look(theme, role)}

    def _corners(self) -> tuple[tuple[float, float], ...]:
        # A circle stays the same. For an ellipse, 72 points of its edge are enough.
        around = [math.radians(5 * n) for n in range(72)] if self.ellipse else []
        return tuple((0.5 + math.cos(a) / 2, 0.5 + math.sin(a) / 2) for a in around)

    def _holds(self, rect: Rect) -> bool:
        own = self.rect
        across, down = own.width, own.height
        if not self.ellipse:
            across = down = min(across, down)
        # Twice the distance from the middle, so that the numbers are whole.
        x = max(abs(2 * edge - 2 * own.x - own.width) for edge in (rect.x, rect.right))
        y = max(abs(2 * edge - 2 * own.y - own.height) for edge in (rect.y, rect.bottom))
        return (x * down) ** 2 + (y * across) ** 2 <= (across * down) ** 2

    def draw(self, canvas: Canvas, state: str) -> None:
        inset = (self.line_width or 1) / 2
        rect = self.rect
        across, down = rect.width, rect.height
        if not self.ellipse:
            across = down = min(across, down)
        canvas.out.append(
            f'<ellipse cx="{decimal(rect.x + rect.width / 2)}" '
            f'cy="{decimal(rect.y + rect.height / 2)}" rx="{decimal(max(0, across / 2 - inset))}" '
            f'ry="{decimal(max(0, down / 2 - inset))}" {self._paint(state)}{self._turn(canvas)}/>'
        )


@dataclass(frozen=True)
class Line(_Shape):
    """A line from one corner of its rectangle to the opposite one.

    A rectangle that is 1 pixel high holds a horizontal line, and one that is 1 pixel wide a
    vertical line. `turn` is the corner where the line starts. `fixed` keeps the line horizontal or vertical while
    somebody draws it in the editor. In the simulator of C-more Micro, it changes nothing. Nobody has compared a line
    with it and one without it on a CM5 or an EA9 panel. A line that has it cannot have an `angle`.
    If `tag` is set, the line has `on_color` while the bit is on, and `off_color` while it is off. Otherwise it has
    `line_color`. If an advanced line has no tag, `write_ea9` writes `on_color` in place of its `off_color`, and a
    `fill` of False.
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *_ADVANCED,
        *_LINE,
        *rows(("ends", 0x2674, choice(LineEnds)), ("fixed", 0x16B7, FLAG)),
        *_ANGLE,
        *_FILL,
        *VISIBILITY,
        *END,
        *rows(("turn", 0x2452, choice(LineStart))),
    )
    DRAWN: ClassVar[frozenset[str]] = _Shape.DRAWN | {"turn", "angle"}
    PLAIN: ClassVar[Mapping[str, object]] = {"ends": LineEnds.NONE}

    _: KW_ONLY
    ends: LineEnds | None = None
    fixed: bool = False
    turn: LineStart | None = None

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        colors = theme.colors(role)
        color = theme.border if role == "panel" else colors.back
        found: dict[str, Any] = {"line_width": _LINE_WIDTH, "line_color": color}
        if self.tag is not None:
            found |= {"fill": True, "on_color": color, "off_color": theme.border}
        return found

    def problems(self, project: ProjectContents) -> Iterator[str]:
        yield from super().problems(project)
        if self.fixed and self.angle:
            yield (
                f"fixed is True and angle is {self.angle}. C-more removes the angle of a fixed "
                "line. Set fixed to False, or remove the angle."
            )

    def fitted(self, project: ProjectContents) -> Self:
        obj = super().fitted(project)
        # With `advanced`, C-more takes the color from a bit unless the file has a fill of False.
        return replace(obj, fill=False) if obj.tag is None and obj.advanced else obj

    def drawn_now(self, micro: bool) -> Set[str]:
        # A line with it looked the same in the simulator of C-more Micro. Nobody has tested it on another panel.
        return {"fixed"} if micro else set()

    def _corners(self) -> tuple[tuple[float, float], ...]:
        if self.fixed:
            return ()  # C-more removes its angle.
        if self.turn in (LineStart.TOP_RIGHT, LineStart.BOTTOM_LEFT):
            return (1, 0), (0, 1)
        return (0, 0), (1, 1)

    def draw(self, canvas: Canvas, state: str) -> None:
        rect = self.rect
        color = _RED if self.line_color is None else self.line_color
        if self.tag is not None:
            color = self._fill_color(state)
        x, right = rect.x + 0.5, rect.right - 0.5
        y, bottom = rect.y + 0.5, rect.bottom - 0.5
        if self.turn in (LineStart.TOP_RIGHT, LineStart.BOTTOM_LEFT):
            y, bottom = bottom, y
        canvas.out.append(
            f'<line x1="{decimal(x)}" y1="{decimal(y)}" x2="{decimal(right)}" '
            f'y2="{decimal(bottom)}" {self._stroke(color)}{self._turn(canvas)}/>'
        )


def _role(call: Call, tag: object, role: str | None, common: Common[Any]) -> str:
    """Set the tag of a shape, and return its role.

    Report a role that does not fit the tag, and a setting that would make the shape show something
    else than the call says.
    """
    settings = common.get("settings")
    angle = settings.get("angle") if isinstance(settings, Mapping) else None
    # The layout checks only the rectangle. A box that is upside down stays inside it.
    allowed = 180 if call.cls is Rectangle else 360
    if call.setting("look") is BoxLook.TRIANGLE:
        allowed = 90  # `size_warning` reports one that is not square.
    if type(angle) is int and angle % allowed:
        reason = "The turned shape could leave its rectangle and cover other objects."
        if allowed == 90:
            reason += " Pass 90, 180 or 270, or remove the angle."
        elif call.cls is Rectangle:
            reason += " Pass 180 to turn it upside down, or remove the angle."
        elif call.cls is Line:
            reason = "The angle of a line must be 0."
            if "at" not in _blocks.refused_options():
                reason += " For a slanted line, pass at= with a width and a height."
        else:
            reason = "The angle of a circle must be 0. For an ellipse, pass width= and height=."
        call.wrong("settings['angle']", angle, reason)
    # Only `tag=` chooses between one color and two.
    call.decide("tag", "tag", "off_color" if tag is None else "fill")
    if call.cls is Line and tag is None:
        call.decide("tag", "fill", "on_color")
    if tag is None:
        return "panel" if role is None else role
    call.tag(tag)
    known = current_theme().known_roles(STATES)
    if role is None or role in known:
        return role or "success"
    # The type also accepts "panel", for a shape without a tag.
    reason = "It is for a shape without tag=. " if role == "panel" else ""
    call.wrong("role", role, f"{reason}{role_advice(role, known)}")
    return "success"


def _check_corner(call: Call) -> None:
    """Report a `corner` that is out of range for the look of a box."""
    look, corner = call.setting("look"), call.setting("corner")
    # `place` reports a wrong value of another kind itself, and a `corner` that the look does not have.
    if not isinstance(look, BoxLook) or look is BoxLook.TRIANGLE or NUMBER.check(corner):
        return
    assert isinstance(corner, int | float)
    reason = _corner_problem(RectangleStyle(look), corner)
    if look is BoxLook.ROUNDED and 0 < corner < 1:
        reason = _RADIUS_RANGE  # The caller took it for a part of the width.
    if reason:
        call.refuse("corner", reason)


_BOX_LOOKS = Looks(
    frozenset(BoxLook),
    BoxLook,
    {BoxLook.TRIANGLE: {"object_style": RectangleStyle.TRAPEZOID, "corner": 0.5}},
)


@adds(Rectangle, size=BUTTON, small=SMALL_BUTTON, prefix="BX", looks=_BOX_LOOKS)
def box(
    *,
    tag: object = None,
    role: str | None = None,
    look: Literal["rectangle", "rounded", "trapezoid", "parallelogram", "polygon", "triangle"]
    | None = None,
    **common: Unpack[Common[BoxSettings]],
) -> None:
    """Add a filled rectangle.

    Without *tag*, it is a panel, a quiet area behind other objects. To put it behind them, call it
    first and place it with ``at=``. A text or a label then gets the color of the box, if its whole
    object lies on the box. `group` does all this for you, with a label.

    On a C-more Micro this worked in the simulator, and nobody has tried it on a panel. If yours shows the objects
    on the box wrong, pass ``settings={"fill": False}``. Then the box is only a frame.

    With *tag*, a Discrete tag, it shows the bit. It has the color of *role* while the bit is on,
    and the color of a lamp that is off while the bit is off.

    *role* is ``panel`` or a role of a `lamp`, such as ``success``. Without *role*, a box with a tag gets
    ``success``. Any other box gets ``panel``.

    A box can have another form and be upside down. This one is a hopper:

        box(look="trapezoid", settings={"angle": 180})

    A triangle points up. With an ``angle`` of 90 it points to the right, with 180 down and with 270 to
    the left:

        box(look="triangle", settings={"angle": 90})

    With 90 and 270, its width and its height must be the same. If they are not, C-more draws the
    triangle outside its rectangle, and pycmore warns.
    """
    call = Call("box", None, common, look=look)
    role = _role(call, tag, role, common)
    _check_corner(call)
    angle = call.setting("angle")
    sideways = type(angle) is int and angle % 180 != 0
    size, small = ((80, 80), (60, 60)) if sideways else (BUTTON, SMALL_BUTTON)
    call.place(role, size=size, small=small)


@adds(Circle, size=(80, 80), small=(60, 60), prefix="CI")
def circle(
    *, tag: object = None, role: str | None = None, **common: Unpack[Common[CircleSettings]]
) -> None:
    """Add a filled circle. It becomes an ellipse if its width and height differ.

    *tag* and *role* are those of `box`.
    """
    call = Call("circle", None, common)
    call.place(_role(call, tag, role, common))


def _check_slope(call: Call, common: Common[Any]) -> None:
    """Report an `at` that gives a slightly tilted line, because its height is the thickness."""
    at, settings = common.get("at"), common.get("settings")
    if not (isinstance(at, tuple) and len(at) == 4 and all(type(side) is int for side in at)):
        return
    thick = settings.get("line_width") if isinstance(settings, Mapping) else None
    thick = thick if type(thick) is int else _LINE_WIDTH
    width, height = at[2:]
    if width != height and 2 <= min(width, height) <= max(thick, _LINE_WIDTH):
        side = "height" if height < width else "width"
        call.wrong(
            "at",
            at,
            f"The line would be tilted, because it goes from corner to corner. Pass a {side} of 1. "
            "The setting line_width sets the thickness.",
        )


@adds(Line, size=(None, 1), prefix="LN")
def line(
    *, tag: object = None, role: str | None = None, **common: Unpack[Common[LineSettings]]
) -> None:
    """Add a line that divides its container.

    In a row the line is vertical. In every other container it is horizontal. It fills the space in
    its direction, unless you give a vertical line ``height=`` or a horizontal line ``width=``.
    With ``at=(x, y, width, height)``, the line goes from the top left corner of that rectangle to
    the bottom right corner. A height of 1 gives a horizontal line, and a width of 1 a vertical one.

    The line is 2 pixels thick, also with a height of 1. ``settings={"line_width": 4}`` changes
    that.

    *tag* and *role* are those of `box`. While the bit is off, the line looks like one with no tag.
    """
    call = Call("line", None, common)
    kind = _blocks.container()
    vertical = kind == "row"
    way, along, across = ("vertical", "height", "width")
    if not vertical:
        way, along, across = ("horizontal", "width", "height")
    options: Mapping[str, object] = common
    for option in (across, "grow"):
        if options.get("at") is None and options.get(option) is not None:
            reason = (
                f"In a {kind}, a line is {way}. Remove {option}=, or set its length with {along}=."
            )
            call.wrong(option, options[option], reason)
    _check_slope(call, common)
    call.place(_role(call, tag, role, common), size=(1, None) if vertical else (None, 1), spans=0)
