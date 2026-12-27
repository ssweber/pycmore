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

    def overlaps(self, other: Rect) -> bool:
        """Return whether the two rectangles have a pixel in common."""
        across = self.x < other.right and other.x < self.right
        return across and self.y < other.bottom and other.y < self.bottom


#: The rectangle of an object that the layout could not place. No object of a panel can start at -1.
#: It is large, so that every look fits in it.
NO_PLACE = Rect(-1, -1, 1000, 1000)
