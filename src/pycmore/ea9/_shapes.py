"""The shapes of a frame and of a fill effect in the SVG preview.

`FRAMES` and `_ACROSS` have the numbers, so no frame and no effect has code of its own. They come from pictures of the
simulators of C-more 9.03, of the EA9 editor 6.80 and of C-more Micro 4.51.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from itertools import pairwise
from typing import NamedTuple

from ._palette import PALETTE
from ._schema import FillEffect, Frame


def decimal(value: float) -> str:
    """Return *value* with at most two digits after the point."""
    return f"{value:.2f}".rstrip("0").rstrip(".")


@dataclass(frozen=True)
class Box:
    """A rectangle that can have a size of 0."""

    x: int
    y: int
    width: int
    height: int

    @property
    def right(self) -> int:
        return self.x + self.width

    @property
    def bottom(self) -> int:
        return self.y + self.height

    def inset(self, left: int, top: int, right: int, bottom: int) -> Box:
        """Return the box with each side moved inward. It stays inside this box."""
        return Box(
            min(self.x + left, self.right),
            min(self.y + top, self.bottom),
            max(0, self.width - left - right),
            max(0, self.height - top - bottom),
        )


def hex_color(number: int) -> str:
    """Return color *number* of the palette, such as `#ff0000`."""
    return "#" + PALETTE[number]


def shade(number: int, factor: float) -> str:
    """Return color *number* mixed with black if *factor* < 0, or with white if it is > 0.

    A factor of -0.5 halves each channel. A factor of 0.5 moves each channel half way to 255.
    """
    parts = []
    for start in (0, 2, 4):
        part = int(PALETTE[number][start : start + 2], 16)
        part = part * (1 + factor) if factor < 0 else part + (255 - part) * factor
        parts.append(f"{int(part):02x}")
    return "#" + "".join(parts)


def rect_element(box: Box, fill: str) -> str:
    """Return *box* filled with *fill*."""
    return (
        f'<rect x="{box.x}" y="{box.y}" width="{box.width}" height="{box.height}" fill="{fill}"/>'
    )


def stroke_element(box: Box, color: str, extra: str = "") -> str:
    """Return a line one pixel wide on the outermost pixels of *box*."""
    return (
        f'<rect x="{decimal(box.x + 0.5)}" y="{decimal(box.y + 0.5)}" width="{max(0, box.width - 1)}" '
        f'height="{max(0, box.height - 1)}" fill="none" stroke="{color}"{extra}/>'
    )


def polygon_element(points: Iterable[tuple[int, int]], fill: str) -> str:
    """Return the shape with the corners *points*, filled with *fill*.

    Its edges are sharp, as on a panel. So nothing shines through between two shapes that meet at a slant.
    """
    corners = " ".join(f"{x},{y}" for x, y in points)
    return f'<polygon points="{corners}" fill="{fill}" shape-rendering="crispEdges"/>'


# ---------------------------------------------------------------- frames

# A side of a frame is made of bands, listed from the outer edge inward. Each band is a width in pixels and its
# color: a factor for `shade`, or a color that does not depend on the back color of the object.
Bands = tuple[tuple[int, float | str], ...]


class Sides(NamedTuple):
    """The bands of the four sides of a frame. They meet at a slant in each corner."""

    left: Bands
    top: Bands
    right: Bands
    bottom: Bands

    def __add__(self, inner: object) -> Sides:
        """Return the sides with those of *inner* inside them."""
        assert isinstance(inner, Sides)
        return Sides(*(a + b for a, b in zip(self, inner, strict=True)))

    @property
    def depth(self) -> int:
        """The pixels of the widest side."""
        return max(sum(width for width, _ in bands) for bands in self)


def _each(bands: Bands, *, top: Bands | None = None, bottom: Bands | None = None) -> Sides:
    """Return *bands* for each side that has none of its own."""
    return Sides(bands, bands if top is None else top, bands, bands if bottom is None else bottom)


def _fixed(left: str, top: str, right: str, bottom: str) -> Sides:
    """Return sides from colors such as `3*ffffff`, a band of three pixels."""

    def bands(colors: str) -> Bands:
        parts = [part.rpartition("*") for part in colors.split()]
        return tuple((int(width or 1), f"#{color}") for width, _, color in parts)

    return Sides(bands(left), bands(top), bands(right), bands(bottom))


NO_SIDES = _each(())
_RAISED = _each(
    ((2, -0.5), (3, -0.2), (1, -0.125), (2, -0.05)),
    top=((1, -0.5), (4, 2 / 3), (1, 1 / 3), (1, 0.2), (1, 0.1)),
)
_DEFAULT = _each(
    ((2, -0.5), (2, -0.2), (1, -0.125), (1, -0.05)),
    top=((1, -0.5), (3, 2 / 3), (1, 1 / 3), (1, 0.2)),
)
_WIDE_EDGE: Bands = ((1, -0.2), (1, -0.125))
_THIN_EDGE: Bands = ((1, -0.2),)
_RAISED_LAMP = _each(
    ((2, -0.86), (3, -0.72), (1, -0.57), (2, -0.5), *_WIDE_EDGE),
    top=((1, -0.86), (4, -0.5), (1, -0.57), (1, -0.72), (1, -0.86), *_WIDE_EDGE),
    bottom=((2, -0.86), (3, -0.72), (1, -0.57), (2, -0.5), (2, 2 / 3)),
)
_DEFAULT_LAMP = _each(
    ((2, -0.86), (2, -0.72), (1, -0.57), (1, -0.5), *_THIN_EDGE),
    top=((1, -0.86), (3, -0.5), (1, -0.57), (1, -0.72), *_THIN_EDGE),
    bottom=((2, -0.86), (2, -0.72), (1, -0.57), (1, -0.5), (1, 2 / 3)),
)
_DOUBLE = _each(((4, -0.5),))
_DOUBLE_GROOVE = _each(((3, 2 / 3), (3, -0.5)))
# The line of light under the top of a double frame, and the shadow above its bottom.
_LINES = Sides((), ((1, 2 / 3),), (), ((1, -2 / 3),))
_THREE_D_4 = Sides(((4, 2 / 3),), ((4, 2 / 3),), *[((2, -2 / 3), (2, -0.5))] * 2)
_AQUA = _fixed(
    "4a8aca 4c8ac7 66a1db 7bb2ea",
    "d1daeb cddff7 bbddff 98c4f3",
    "5091d3 4f8fcf 67a5e0 7bb4eb",
    "558cc2 5e90c3 739fcc 789fc8",
)
_AQUA_GROOVE = _fixed(
    "cbcbcb bcbcbc a6a6a6 969696 939393",
    "eeeeee c1c1c1 979797 838383 979797",
    "c0c0c0 bdbdbd a2a2a2 878787 9d9d9d dadada",
    "7f7f7f acacac b2b2b2 a3a3a3 dcdcdc fefefe",
)
_BLACK = _fixed(
    "233223 5a625a 4d544d 202d20",
    "253325 5c645c 4d544d 202d20",
    "202d20 4b524b 596159 233123",
    "202d20 4a514a 5a625a 253325",
)
_CLASSIC = _fixed(*["000000 3*ffffff"] * 2, *["000000 3*505050"] * 2)
_CLASSIC_GROOVE = _fixed(*["000000 3*808080 000000"] * 2, *["000000 3*808080 000000 ffffff"] * 2)
_CLASSIC_2 = _fixed(*["000000 2*ffffff"] * 2, *["000000 2*505050"] * 2)
_CLASSIC_2_GROOVE = _fixed(*["000000 3*808080"] * 2, *["000000 3*808080 000000"] * 2)
_GRAY_1 = _fixed(*["c0c0c0 dddddd ffffff"] * 2, *["000000 808080 c0c0c0"] * 2)
_GRAY_2 = _fixed(*["c0c0c0 dddddd"] * 2, *["000000 808080"] * 2)
_GRAY_3 = _fixed(
    "212223 606262 77797a 878d8f",
    "929899 616566 76797a 686e6f",
    "adb1b2 66696a 626565 2f3132",
    "414647 2d3031 2e3031 8d9294",
)
_GRAY_4 = _fixed(
    "d1d1d1 f0f0f0 f1f1f1 c6c6c6",
    "f1f1f1 f9f9f9 f5f5f5 cacaca",
    "d3d3d3 f0f0f0 f2f2f2 d0d0d0",
    "a1a1a1 dadada dddddd a4a4a4",
)
_GRAY_5 = _fixed(
    "9f9f9f e5e5e5 f0f0f0 f3f3f3",
    "e0e0e0 ececec f9f9f9 f6f6f6",
    "616161 a0a0a0 afafaf aeaeae",
    "676767 969696 b6b6b6 b0b0b0",
)
_GREEN = _fixed(
    "227e1e 58bd12 4ba20f 1f721b",
    "24831f 5ac112 4ba20f 1f721b",
    "1f721b 4a9e0f 57bb12 227c1e",
    "1f721b 489b0f 58bd12 24831f",
)
_GROOVE = _fixed(*["ffffff 808080 000000"] * 2, *["ffffff c0c0c0 808080 c0c0c0"] * 2)


class Look(NamedTuple):
    """A frame around the face of a button, and around that of a lamp or a display, which has a groove."""

    button: Sides
    lamp: Sides


FRAMES: Mapping[int, Look] = {
    Frame.NONE: Look(NO_SIDES, NO_SIDES),
    Frame.DEFAULT: Look(_DEFAULT, _DEFAULT_LAMP),
    Frame.THREE_D_1: Look(_RAISED, _RAISED_LAMP),
    Frame.THREE_D_2: Look(_RAISED, _RAISED + _each(_WIDE_EDGE, bottom=((2, 2 / 3),))),
    Frame.THREE_D_3: Look(_DOUBLE + _LINES, _DOUBLE + _DOUBLE_GROOVE + _LINES),
    Frame.THREE_D_4: Look(_THREE_D_4, _THREE_D_4),
    Frame.THREE_D_5: Look(_DEFAULT, _DEFAULT_LAMP),
    Frame.THREE_D_6: Look(_DEFAULT, _DEFAULT + _each(_THIN_EDGE, bottom=((1, 2 / 3),))),
    Frame.AQUA: Look(_AQUA, _AQUA + _AQUA_GROOVE),
    Frame.BLACK: Look(_BLACK, _BLACK + _GROOVE),
    Frame.CLASSIC: Look(_CLASSIC, _CLASSIC + _CLASSIC_GROOVE),
    Frame.CLASSIC_2: Look(_CLASSIC_2, _CLASSIC_2 + _CLASSIC_2_GROOVE),
    Frame.GRAY_1: Look(_GRAY_1, _GRAY_1 + _GROOVE),
    Frame.GRAY_2: Look(_GRAY_2, _GRAY_2 + _GROOVE),
    Frame.GRAY_3: Look(_GRAY_3, _GRAY_3 + _GROOVE),
    Frame.GRAY_4: Look(_GRAY_4, _GRAY_4 + _GROOVE),
    Frame.GRAY_5: Look(_GRAY_5, _GRAY_5 + _GROOVE),
    Frame.GREEN: Look(_GREEN, _GREEN + _GROOVE),
}
"""The frames of C-more 9.03, and of the EA9 editor 6.80, which draws all but `EA9_FRAMES` the same. The simple frame is
not here, because it has a shade at the bottom: `_draw._simple_face` draws it."""
EA9_FRAMES: Mapping[int, Look] = {
    Frame.AQUA: Look(
        _AQUA,
        _AQUA
        + _fixed(
            "bfbfbf b5b5b5 989898 868686 939393",
            "eeeeee c1c1c1 979797 838383 979797",
            "c0c0c0 bdbdbd a2a2a2 878787 9d9d9d dadada",
            "7f7f7f acacac b2b2b2 a3a3a3 dcdcdc fefefe",
        ),
    ),
    Frame.CLASSIC_2: Look(
        _CLASSIC_2,
        _CLASSIC_2
        + _fixed(*["000000 2*808080 000000"] * 2, *["000000 2*808080 000000 ffffff"] * 2),
    ),
}
"""The frames that look different in the EA9 editor 6.80."""

MICRO_FRAMES: Mapping[int, Sides] = {
    Frame.NONE: NO_SIDES,
    Frame.SIMPLE: _fixed(*["000000"] * 4),
    Frame.DEFAULT: _fixed(*["000000 f8f8f8 000000"] * 2, *["3*000000"] * 2),
    Frame.THREE_D_1: _fixed(*["000000"] * 2, *["4*000000"] * 2),
    Frame.THREE_D_3: _fixed(*["000000 2*f8f8f8 000000"] * 4),
}
"""The frames that pycmore writes for C-more Micro."""
MICRO_GROOVE = _fixed(*["f8f8f8 000000"] * 4)
"""What the face of a lamp or of a display has inside each frame of C-more Micro but None."""


def side_elements(box: Box, color: int, sides: Sides) -> list[str]:
    """Return *sides* along the inside of *box*, for an object with the back color *color*."""
    x, y, r, b = box.x, box.y, box.right, box.bottom
    corners = {
        "top": lambda d, e: ((x + d, y + d), (r - d, y + d), (r - e, y + e), (x + e, y + e)),
        "bottom": lambda d, e: ((x + d, b - d), (r - d, b - d), (r - e, b - e), (x + e, b - e)),
        "left": lambda d, e: ((x + d, y + d), (x + d, b - d), (x + e, b - e), (x + e, y + e)),
        "right": lambda d, e: ((r - d, y + d), (r - d, b - d), (r - e, b - e), (r - e, y + e)),
    }
    result = []
    for where in ("top", "bottom", "left", "right"):
        at = 0
        for width, factor in getattr(sides, where):
            fill = factor if isinstance(factor, str) else shade(color, factor)
            result.append(polygon_element(corners[where](at, at + width), fill))
            at += width
    return result


# ---------------------------------------------------------------- fill effects

# The line of a gradient from its start to its end, in parts of the width and of the height.
_Line = tuple[int, int, int, int]
_RIGHT, _LEFT, _BELOW, _ABOVE = (0, 0, 1, 0), (1, 0, 0, 0), (0, 0, 0, 1), (0, 1, 0, 0)
# The color at some places of that line: the place from 0 to 1, and a factor for `shade`. None is the end of the
# effect, which `_end` returns.
_Stops = tuple[tuple[float, float | None], ...]

_TO_END: _Stops = ((0, 0), (1, None))
# The variants 1 to 4 of an effect: to the end, from the end, to the middle and from the middle.
_VARIANTS: tuple[_Stops, ...] = (
    _TO_END,
    ((0, None), (1, 0)),
    ((0, 0), (0.5, None), (1, 0)),
    ((0, None), (0.5, 0), (1, None)),
)


def _light_to_dark(middle: float) -> tuple[_Stops, _Stops]:
    """Return the gradient from white to the end, and the one in the other direction."""
    return ((0, 1), (middle, 0), (1, None)), ((0, None), (1 - middle, 0), (1, 1))


# Mixed3 and Mixed5 look like a pipe with an edge on each side. Mixed3a and Mixed5a are the same from the other side.


def _pipe(length: int, *, turned: bool = False) -> _Stops:
    """Return the stops of Mixed3 and Mixed5 on *length* pixels. With *turned*, return those of Mixed3a and Mixed5a.

    At each end, a fifteenth of the length is a dark edge. Its color changes by the same step with each whole pixel, so
    the stops are at the middle of a pixel.
    """
    edge = length // 15
    first, last = (-0.5, -2 / 3) if turned else (-2 / 3, -0.5)
    light = [(edge / length, 0.9), (7 / 16, -0.1), (1 / 2, -1 / 6), (1 - edge / length, 0.0)]
    if turned:
        light = [(1 - at, factor) for at, factor in reversed(light)]
    if not edge:
        return tuple(light)
    half = 0.5 / edge
    return (
        *((0, first), (0.5 / length, first), (edge / length, first * half)),
        *light,
        *((1 - (edge - 0.5) / length, 0), (1, last * (1 - half))),
    )


_ACROSS: Mapping[int, tuple[_Line, _Stops | Callable[[int], _Stops]]] = {
    **{FillEffect.HORIZONTAL_1 + n: (_BELOW, stops) for n, stops in enumerate(_VARIANTS)},
    **{FillEffect.VERTICAL_1 + n: (_RIGHT, stops) for n, stops in enumerate(_VARIANTS)},
    **{FillEffect.DIAGONAL_UP_1 + n: ((0, 0, 1, 1), stops) for n, stops in enumerate(_VARIANTS)},
    **{FillEffect.DIAGONAL_DOWN_1 + n: ((1, 0, 0, 1), stops) for n, stops in enumerate(_VARIANTS)},
    FillEffect.MIXED_1: (_RIGHT, _light_to_dark(1 / 2)[0]),
    FillEffect.MIXED_1A: (_RIGHT, _light_to_dark(1 / 2)[1]),
    FillEffect.MIXED_3: (_RIGHT, _pipe),
    FillEffect.MIXED_3A: (_RIGHT, partial(_pipe, turned=True)),
    FillEffect.MIXED_4: (_BELOW, _light_to_dark(1 / 2)[0]),
    FillEffect.MIXED_4A: (_BELOW, _light_to_dark(1 / 2)[1]),
    FillEffect.MIXED_5: (_BELOW, _pipe),
    FillEffect.MIXED_5A: (_BELOW, partial(_pipe, turned=True)),
}
"""The effects with one gradient over the whole object. An effect with an `a` above 0xFF has the same shape as the one
without it, and its end is white."""
_ACROSS_EA9: Mapping[int, tuple[_Line, _Stops]] = {
    FillEffect.MIXED_1: (_RIGHT, _light_to_dark(1 / 3)[0]),
    FillEffect.MIXED_1A: (_RIGHT, _light_to_dark(1 / 3)[1]),
    FillEffect.MIXED_4: (_BELOW, _light_to_dark(1 / 3)[0]),
    FillEffect.MIXED_4A: (_BELOW, _light_to_dark(1 / 3)[1]),
}
"""The effects of `_ACROSS` whose color has another place on an EA9 panel."""
_DIAGONAL = range(FillEffect.DIAGONAL_UP_1, FillEffect.DIAGONAL_DOWN_4 + 1)
_BANDS = 64
"""How many bands of one color the preview draws for a diagonal effect of an EA9 panel or a C-more Micro."""


def _end(effect: int, *, pale: bool) -> float:
    """Return the factor for the end of *effect*. *pale* is that of `fill_elements`."""
    if effect > 0xFF:
        return 1
    return -0.5 if pale or effect not in _ACROSS else -2 / 3


def _factor(stops: Sequence[tuple[float, float]], at: float) -> float:
    """Return the factor for `shade` at the place *at* of a gradient with *stops*."""
    for (start, one), (end, two) in pairwise(stops):
        if start <= at <= end and start < end:
            return one + (two - one) * (at - start) / (end - start)
    return stops[-1][1]


def _diagonal_elements(
    box: Box, color: int, stops: _Stops, end: float, *, mirrored: bool
) -> list[str]:
    """Return a diagonal effect as an EA9 panel and a C-more Micro draw it. *mirrored* is for the one from the right.

    Each line of one color goes from the left side to the top. On a wide object, its left end moves from the top to the
    bottom corner while its other end moves the same number of pixels to the right corner. So only the lines of a square
    are parallel. The half behind the diagonal is the same, turned by 180 degrees.
    """
    width, height = box.width, box.height
    factors = [(at, end if factor is None else factor) for at, factor in stops]

    def ends(at: float) -> tuple[tuple[float, float], tuple[float, float]]:
        """Return the lower left and the upper right end of the line at the place *at*, from 0 to 1."""
        if at > 0.5:
            (x1, y1), (x2, y2) = ends(1 - at)
            return (width - x2, height - y2), (width - x1, height - y1)
        rest = min(width, height) * (1 - 2 * at)
        return (0, height - rest), (width - rest, 0)

    def point(x: float, y: float) -> str:
        return f"{decimal(box.right - x if mirrored else box.x + x)},{decimal(box.y + y)}"

    result = []
    for n in range(_BANDS):
        (left, top), (next_left, next_top) = ends(n / _BANDS), ends((n + 1) / _BANDS)
        corners = [left, top, next_top, next_left]
        if n == 0:
            corners = [(0, 0), next_top, next_left]
        elif n == _BANDS - 1:
            corners = [left, top, (width, height)]
        points = " ".join(point(*corner) for corner in corners)
        fill = shade(color, _factor(factors, (n + 0.5) / _BANDS))
        result.append(f'<polygon points="{points}" fill="{fill}" shape-rendering="crispEdges"/>')
    return result


def _gradient(color: int, line: _Line, stops: _Stops, end: float) -> tuple[str, str]:
    """Return a gradient as the element that defines it and as the value of `fill`."""
    parts = [
        (f"{at:.4f}".rstrip("0").rstrip("."), shade(color, end if factor is None else factor))
        for at, factor in stops
    ]
    # The name has all that the gradient depends on, so that the same name never has two looks.
    name = "-".join(["fill", "".join(map(str, line)), *(f"{at}_{fill[1:]}" for at, fill in parts)])
    x1, y1, x2, y2 = line
    inner = "".join(f'<stop offset="{at}" stop-color="{fill}"/>' for at, fill in parts)
    return (
        f'<linearGradient id="{name}" x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}">{inner}</linearGradient>',
        f"url(#{name})",
    )


_Part = tuple[tuple[tuple[int, int], ...], _Line, _Stops]


def _parts(box: Box, effect: int, *, pale: bool) -> list[_Part]:
    """Return the corners, the line and the stops of each part of *box* that has a gradient of its own.

    A later part can lie over an earlier one. *pale* is that of `fill_elements`.
    """
    x, y, r, b = box.x, box.y, box.right, box.bottom
    whole = (x, y), (r, y), (r, b), (x, b)
    effect &= 0xFF
    if effect in _ACROSS:
        line, stops = (_ACROSS_EA9 if pale and effect in _ACROSS_EA9 else _ACROSS)[effect]
        if not isinstance(stops, tuple):
            stops = stops(box.width if line == _RIGHT else box.height)
        return [(whole, line, stops)]
    if 0 <= (n := effect - FillEffect.CORNER_1) < 4:
        # One corner has the color of the object. From the opposite corner, a line at 45 degrees divides the box. Each
        # gradient is as long as the shorter side.
        (near, far), across = ((r, x), _LEFT) if n % 2 else ((x, r), _RIGHT)
        (high, low), down = ((b, y), _ABOVE) if n // 2 else ((y, b), _BELOW)
        m = min(box.width, box.height)
        if box.width > box.height:
            start = far + m if n % 2 else far - m
            return [
                (whole, down, _TO_END),
                (((start, high), (far, high), (far, low)), across, _TO_END),
            ]
        start = low + m if n // 2 else low - m
        return [(whole, across, _TO_END), (((near, start), (near, low), (far, low)), down, _TO_END)]
    if effect in (FillEffect.CENTER_1, FillEffect.CENTER_2):
        (_, edge), (_, middle) = stops = _VARIANTS[1 if effect == FillEffect.CENTER_1 else 0]
        m = min(box.width, box.height) // 2
        high = m / box.height
        both = ((0, edge), (high, middle), (1 - high, middle), (1, edge))
        return [
            (whole, _BELOW, both),
            (((x, y), (x + m, y + m), (x + m, b - m), (x, b)), _RIGHT, stops),
            (((r, y), (r - m, y + m), (r - m, b - m), (r, b)), _LEFT, stops),
        ]
    return []


def _edged_elements(box: Box, color: int, *, turned: bool, pale: bool) -> list[str]:
    """Return the effect Mixed2, which looks like a frame of 5 pixels. With *turned*, return Mixed2a.

    *pale* is that of `fill_elements`.
    """
    long, short = (box.height, box.width) if turned else (box.width, box.height)

    def part(x: int, y: int, width: int, height: int, factor: float) -> str:
        if turned:
            return rect_element(Box(box.x + y, box.y + x, height, width), shade(color, factor))
        return rect_element(Box(box.x + x, box.y + y, width, height), shade(color, factor))

    edge = 5
    long_in, short_in = long - 2 * edge, short - 2 * edge
    if min(long_in, short_in) < 2:
        return [rect_element(box, shade(color, -0.5))]
    result = [
        part(0, 0, long, short, -0.5),
        part(edge, 0, long_in, short, -0.75),
        part(edge, edge, long_in, short_in, 0),
    ]
    fade = short // 16
    dark, more = (-0.35, 1.45) if pale else (-0.5, 0.4)
    for n in range(fade):
        factor = dark * (1 - (n + 0.5) / (fade + more))
        result.append(part(edge, edge + n, long_in, 1, factor))
        result.append(part(edge, short - edge - 1 - n, long_in, 1, factor))
    result.append(part(edge, edge, 1, short_in, 2 / 3))
    result.append(part(long - edge, edge, 1, short_in, -0.75))
    return result


def fill_elements(
    box: Box,
    color: int,
    effect: int | None,
    *,
    pale: bool,
    inner: Box | None = None,
    ellipse: int | None = None,
) -> list[str]:
    """Return *box* filled with *color* and with the fill effect *effect*.

    *pale* is True on an EA9 panel and on a C-more Micro. Their effects are less dark than those of a CM5. *inner* is
    what the sides of a frame leave of *box*. An effect with a shape of its own, such as Center1, lies in it, and a
    gradient lies over all of *box*. With *ellipse*, the result has only the part in the ellipse that leaves this number
    of pixels free at each side of *box*.
    """
    effect, inner = effect or 0, inner or box
    result = [rect_element(box, hex_color(color))]
    if effect in (FillEffect.MIXED_2, FillEffect.MIXED_2A):
        result += _edged_elements(inner, color, turned=effect == FillEffect.MIXED_2A, pale=pale)
    elif effect and min(inner.width, inner.height) > 1:
        place = box if effect & 0xFF in _ACROSS else inner
        end = _end(effect, pale=pale)
        for corners, line, stops in _parts(place, effect, pale=pale):
            if pale and effect & 0xFF in _DIAGONAL:
                result += _diagonal_elements(place, color, stops, end, mirrored=line[0] == 1)
                continue
            definition, fill = _gradient(color, line, stops, end)
            result += [definition, polygon_element(corners, fill)]
    if ellipse is None:
        return result
    middle = f'cx="{decimal(box.x + box.width / 2)}" cy="{decimal(box.y + box.height / 2)}"'
    across, down = (max(side / 2 - ellipse, 0) for side in (box.width, box.height))
    radii = f'rx="{decimal(across)}" ry="{decimal(down)}"'
    name = f"round-{box.x}-{box.y}-{box.width}-{box.height}-{ellipse}"
    return [
        f'<clipPath id="{name}"><ellipse {middle} {radii}/></clipPath>',
        f'<g clip-path="url(#{name})">{"".join(result)}</g>',
    ]
