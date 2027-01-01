"""Read single pixels of a preview of pycmore, so that a test can compare them with a picture of a simulator.

It knows only what `pycmore.ea9._shapes` draws: rectangles, polygons and linear gradients. It reads no text and nothing
with a clip path.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections.abc import Callable, Sequence

Color = tuple[float, float, float]
Point = tuple[float, float]
_Paint = Callable[[Point], Color]

NS = "{http://www.w3.org/2000/svg}"


def rgb(text: str) -> Color:
    """Return the channels of a color such as `#ff0000` or `ff0000`."""
    digits = text.removeprefix("#")
    return int(digits[:2], 16), int(digits[2:4], 16), int(digits[4:6], 16)


def _inside(corners: Sequence[Point], point: Point) -> bool:
    """Return whether *point* is in the polygon with *corners*."""
    (x, y), found = point, False
    for (x1, y1), (x2, y2) in zip(corners, [*corners[1:], corners[0]], strict=True):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            found = not found
    return found


def _gradient(item: ET.Element, corners: Sequence[Point]) -> _Paint:
    """Return the color at each point of the gradient *item* in a shape with *corners*."""
    xs, ys = [x for x, _ in corners], [y for _, y in corners]
    left, top, width, height = min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)
    x1, y1, x2, y2 = (float(item.get(name, 0)) for name in ("x1", "y1", "x2", "y2"))
    stops = [(float(stop.get("offset", 0)), rgb(stop.get("stop-color", ""))) for stop in item]

    def color(point: Point) -> Color:
        across, down = (point[0] - left) / width, (point[1] - top) / height
        length = (x2 - x1) ** 2 + (y2 - y1) ** 2
        at = ((across - x1) * (x2 - x1) + (down - y1) * (y2 - y1)) / length
        before = [stop for stop in stops if stop[0] <= at] or stops[:1]
        after = [stop for stop in stops if stop[0] > at] or stops[-1:]
        (start, one), (end, two) = before[-1], after[0]
        part = (at - start) / (end - start) if end != start else 0
        red, green, blue = (a + (b - a) * part for a, b in zip(one, two, strict=True))
        return red, green, blue

    return color


def _plain(color: Color) -> _Paint:
    return lambda point: color


def pixels(picture: str) -> Callable[[int, int], Color]:
    """Return a function that returns the color of the pixel at x and y in the SVG *picture*."""
    root = ET.fromstring(picture)
    gradients = {item.get("id"): item for item in root.iter(f"{NS}linearGradient")}
    shapes: list[tuple[Sequence[Point], _Paint]] = []
    for item in root.iter():
        fill = item.get("fill", "none")
        if item.tag == f"{NS}rect":
            x, y, width, height = (float(item.get(n, 0)) for n in ("x", "y", "width", "height"))
            corners = [(x, y), (x + width, y), (x + width, y + height), (x, y + height)]
        elif item.tag == f"{NS}polygon":
            pairs = [pair.split(",") for pair in item.get("points", "").split()]
            corners = [(float(x), float(y)) for x, y in pairs]
        else:
            continue
        if fill.startswith("url(#"):
            shapes.append((corners, _gradient(gradients[fill[5:-1]], corners)))
        elif fill != "none":
            shapes.append((corners, _plain(rgb(fill))))

    def color(x: int, y: int) -> Color:
        point = x + 0.5, y + 0.5
        found = [paint(point) for corners, paint in shapes if _inside(corners, point)]
        return found[-1]

    return color
