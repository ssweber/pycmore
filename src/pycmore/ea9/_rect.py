"""The rectangle of an object on a panel."""

from __future__ import annotations

from dataclasses import dataclass

from ._values import shown


@dataclass(frozen=True)
class Rect:
    """A position and a size in panel pixels, as in the Property List of C-more."""

    x: int
    y: int
    width: int
    height: int

    def __post_init__(self) -> None:
        for name in ("x", "y", "width", "height"):
            value = getattr(self, name)
            if type(value) is not int:
                raise ValueError(f"{name} must be a whole number, not {shown(value)}.")
        if self.width < 1 or self.height < 1:
            raise ValueError(
                f"The size {shown(self.width)} x {shown(self.height)} must be at least 1 x 1."
            )

    @property
    def right(self) -> int:
        """The first column to the right of the rectangle."""
        return self.x + self.width

    @property
    def bottom(self) -> int:
        """The first row below the rectangle."""
        return self.y + self.height

    @property
    def edges(self) -> tuple[int, int, int, int]:
        """The left, top, right and bottom edge, for `shared_size`."""
        return self.x, self.y, self.right, self.bottom

    def overlaps(self, other: Rect) -> bool:
        """Return whether the two rectangles have a pixel in common."""
        across = self.x < other.right and other.x < self.right
        return across and self.y < other.bottom and other.y < self.bottom


EDGE = 2
"""How many pixels of their edges two objects may share. Many old projects have such places, and nothing is lost there."""


def shared_size(
    one: tuple[float, float, float, float], other: tuple[float, float, float, float]
) -> tuple[float, float] | None:
    """Return the width and the height of what two areas share, or None if they share nothing or only an `EDGE`.

    An area is its left, top, right and bottom edge. A thin line that crosses an object shares more than an edge.
    """
    sizes = []
    for start, end, first, last in ((*one[::2], *other[::2]), (*one[1::2], *other[1::2])):
        size = min(end, last) - max(start, first)
        if size <= 0 or (size <= EDGE and size < min(end - start, last - first)):
            return None
        sizes.append(size)
    return sizes[0], sizes[1]


#: The rectangle of an object that the layout could not place. No object of a panel can start at -1.
#: It is large, so that every look fits in it.
NO_PLACE = Rect(-1, -1, 1000, 1000)
