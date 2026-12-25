"""Colors as C-more 9.03 stores them in its export files.

C-more writes a color as a signed 32-bit integer of the form 0xAARRGGBB. Opaque black is
`-16777216` (0xFF000000), opaque white is `-1` and opaque red is `-65536`. The
`ExportEventManager.ini` in the C-more install folder describes a palette of 0 to 127. The
export files of C-more 9.03 do not use it. The exports of the EA9 editor do, and the functions that
read events and messages turn its numbers into colors.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["Color"]

_INT32_MIN = -(2**31)
_INT32_MAX = 2**31 - 1


@dataclass(frozen=True)
class Color:
    """An ARGB color. Each channel is an integer from 0 to 255, and `alpha` 255 is opaque."""

    red: int
    green: int
    blue: int
    alpha: int = 255

    def __post_init__(self) -> None:
        for name in ("red", "green", "blue", "alpha"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 255:
                raise ValueError(f"Color {name} must be an integer from 0 to 255, got {value!r}.")

    @classmethod
    def from_cmore(cls, value: int) -> Color:
        """Return the color for C-more's signed 32-bit integer *value*.

        Raises:
            ValueError: *value* does not fit in a signed 32-bit integer.
        """
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"A C-more color is an integer, got {value!r}.")
        if not _INT32_MIN <= value <= _INT32_MAX:
            raise ValueError(f"A C-more color is a signed 32-bit integer, got {value}.")
        unsigned = value & 0xFFFFFFFF
        return cls(
            red=(unsigned >> 16) & 0xFF,
            green=(unsigned >> 8) & 0xFF,
            blue=unsigned & 0xFF,
            alpha=unsigned >> 24,
        )

    def to_cmore(self) -> int:
        """Return C-more's signed 32-bit integer for this color."""
        unsigned = (self.alpha << 24) | (self.red << 16) | (self.green << 8) | self.blue
        return unsigned - 2**32 if unsigned > _INT32_MAX else unsigned

    @property
    def rgb(self) -> tuple[int, int, int]:
        """The red, green and blue channels."""
        return (self.red, self.green, self.blue)
