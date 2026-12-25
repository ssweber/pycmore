"""The sizes and fonts that a call or a theme does not choose: a set for 4 inch, and one for larger panels.

A larger panel gets more objects, and not larger ones. On a 4 inch panel of 480 x 272 pixels, three rows of
60 pixels and four columns of 110 pixels fit below a title bar of up to 60, with 8 pixels between the
objects and at the edge. The other sizes for 4 inch are parts of that grid:

- 60, 94, 128 and 196 pixels of height are a third, a half, two thirds and all of it.
- 110, 149, 228 and 464 pixels of width are a quarter, a third, a half and all of it.

The function of each type has its two sizes in `adds`. This module has what several modules use.
"""

from __future__ import annotations

from ._fonts import Font

Size = tuple[int | None, int | None]
"""A standard width and height. An object fills a side that is None."""

TOUCH = 60
"""The smallest width and height of an object that an operator presses, in pixels.

On a CM5-T4W, 60 pixels are about 12 mm. One person pressed buttons of 44, 48, 52, 56 and 60 pixels there, and
hit all of them reliably. 44 pixels are 8.7 mm. `TOUCH` is larger, because operators hurry. The layout warns
about a smaller object, and builds it all the same.
"""

GAP, SMALL_GAP = 16, 8
"""The space between two neighbors, and inside the edge of a screen."""
GROUP_PADDING, SMALL_GROUP_PADDING = 12, 8
"""The space inside the edge of a group."""

BUTTON, SMALL_BUTTON = (160, 80), (110, TOUCH)
"""A button, a lamp or a box."""
LABELED_BUTTON = (160, 104), (110, 94)
"""Both sizes of a button with a label above the part that the operator presses."""
LABEL_BAR, SMALL_LABEL_BAR = 24, 34
"""What the bar with a label adds to the height of an object. Without a label, an object is that much lower,
but never lower than `TOUCH`. On a 4 inch panel, this is a step of the grid of the sizes.
"""

TITLE_HEIGHT = 60
"""The height of the title bar on every panel."""
TITLE_BUTTON, SMALL_TITLE_BUTTON = (88, TOUCH), (64, TOUCH)
"""A button in the title bar, such as Back and Next."""
TITLE_GAP = 4
"""The space between two neighbors in the title bar."""

SMALLEST = 12
"""The size in points below which `panel` warns about a font, unless the theme sets another limit.

A pixel of a CM5-T4W is about 0.2 mm wide. In the sizes in which C-more 9.03 draws Arial, the capitals of 10
points are then about 1.7 mm high, and those of 12 points about 2.1 mm. Nobody has measured them on a panel.
At arm's length, one person with good eyesight could read 10 points there.
"""

FONTS = {
    "title_font": Font("Arial", 20, bold=True),
    "button_font": Font("Arial", 16, bold=True),
    "label_font": Font("Arial", 12),
    "value_font": Font("Arial", 22, bold=True),
    "note_font": Font("Arial", 10),
}
"""The font of each field of a `Theme` that has none.

With a larger `note_font` and the frame "simple", a number of four digits at the end of a `slider` does not fit
over its division. C-more then moves it, and a wider slider does not help.
"""
SMALL_FONTS = {
    "title_font": Font("Arial", 14, bold=True),
    "button_font": Font("Arial", 12, bold=True),
    "label_font": Font("Arial", 12),
    "value_font": Font("Arial", 18, bold=True),
    "note_font": Font("Arial", 10),
}
"""The same for a 4 inch panel."""
