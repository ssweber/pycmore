"""The sizes and fonts that a call or a theme does not choose: a set for 4 inch, and one for larger panels.

A larger panel gets more objects, and not larger ones. On a 4 inch panel of 480 x 272 pixels, three rows of
60 pixels and four columns of 110 pixels fit below a title bar of up to 60, with 8 pixels between the
objects and at the edge. The other sizes for 4 inch are parts of that grid:

- 60, 94, 128 and 196 pixels of height are a third, a half, two thirds and all of it.
- 110, 149, 228 and 464 pixels of width are a quarter, a third, a half and all of it.

The function of each type has its two sizes in `adds`. This module has what several modules use. On a
CM5-T4W, one person could press buttons of 44 to 60 pixels reliably, and could read a title, a button text,
a label and a number in `SMALL_FONTS`. That person has good eyesight.
"""

from __future__ import annotations

from ._fonts import Font

Size = tuple[int | None, int | None]
"""A standard width and height. An object fills a side that is None."""

TOUCH = 60
"""The smallest width and height of an object that an operator presses, in pixels."""

GAP, SMALL_GAP = 16, 8
"""The space between two neighbors, and inside the edge of a screen."""
GROUP_PADDING, SMALL_GROUP_PADDING = 12, 8
"""The space inside the edge of a group."""

BUTTON, SMALL_BUTTON = (160, 80), (110, TOUCH)
"""A button, a lamp or a box."""
LABELED_BUTTON = (160, 96), (110, 94)
"""Both sizes of a button with a label above the part that the operator presses."""

TITLE_HEIGHT = 60
"""The height of the title bar on every panel."""
TITLE_BUTTON, SMALL_TITLE_BUTTON = (88, TOUCH), (64, TOUCH)
"""A button in the title bar, such as Back and Next."""
TITLE_GAP = 4
"""The space between two neighbors in the title bar."""

FONTS = {
    "title_font": Font("Arial", 20, bold=True),
    "button_font": Font("Arial", 16, bold=True),
    "label_font": Font("Arial", 11),
    "value_font": Font("Arial", 22, bold=True),
    "note_font": Font("Arial", 10),
}
"""The font of each field of a `Theme` that has none."""
SMALL_FONTS = {
    "title_font": Font("Arial", 14, bold=True),
    "button_font": Font("Arial", 11, bold=True),
    "label_font": Font("Arial", 10),
    "value_font": Font("Arial", 18, bold=True),
    "note_font": Font("Arial", 10),
}
SMALL_ALARM_BUTTON_FONT = Font("Arial", 9)
"""The standard `Theme.alarm_button_font` of a 4 inch panel. With Arial 10, C-more 9.03 leaves out the
texts of the buttons in the frames "raised" and "3d2", in a list that fills the width of 480 pixels."""
