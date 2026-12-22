"""The themes: the colors, frame and fonts that each role gets.

The code of a screen names a role of an object, such as `run`. A theme maps each role to two
color numbers of the palette. `dataclasses.replace` changes one role of a theme.
"""

from __future__ import annotations

from dataclasses import dataclass, fields, replace

from ._fonts import Font

FRAMES = frozenset({0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 16, 18, 24, 25, 29, 30})
"""The numbers of the frame types of the editor."""


@dataclass(frozen=True)
class Colors:
    """A text color and a back color, as numbers 0 to 127 of the palette."""

    text: int
    back: int

    def __post_init__(self) -> None:
        for value in (self.text, self.back):
            if type(value) is not int or not 0 <= value <= 127:
                raise ValueError(f"A color number is {value!r}. It must be 0 to 127.")


@dataclass(frozen=True, kw_only=True)
class Theme:
    """The colors of each role, the frame of the controls and the fonts."""

    page: Colors  # The background of a screen.
    title: Colors  # The title bar.
    label: Colors  # A text on the page, and the label of an object.
    off: Colors  # A lamp or a toggle button that is off.
    neutral: Colors  # A button with no particular job.
    setpoint: Colors  # A value that the operator can change.
    reading: Colors  # A value that the operator can only read.
    run: Colors
    warning: Colors
    fault: Colors
    start: Colors
    stop: Colors
    reset: Colors
    frame: int
    title_font: Font = Font("Arial", 20, bold=True)
    label_font: Font = Font("Arial", 11)
    value_font: Font = Font("Arial", 22, bold=True)
    button_font: Font = Font("Arial", 16, bold=True)
    note_font: Font = Font("Arial", 10)

    def __post_init__(self) -> None:
        for item in fields(self):
            value = getattr(self, item.name)
            if item.name == "frame":
                if value not in FRAMES:
                    raise ValueError(f"The frame of a theme is {value!r}. It is not a frame type.")
            elif item.name.endswith("_font"):
                if not isinstance(value, Font):
                    raise TypeError(f"Pass {item.name} of a theme as a Font.")
            elif not isinstance(value, Colors):
                raise TypeError(f"Pass {item.name} of a theme as Colors.")


WHITE_START = Colors(0, 15)
BLACK_STOP = Colors(15, 2)

PLANT_LIGHT = Theme(
    page=Colors(2, 13),
    title=Colors(15, 4),
    label=Colors(2, 13),
    off=Colors(4, 12),
    neutral=Colors(4, 12),
    setpoint=Colors(0, 15),
    reading=Colors(0, 14),
    run=Colors(0, 90),
    warning=Colors(0, 24),
    fault=Colors(15, 17),
    start=Colors(0, 33),
    stop=Colors(15, 18),
    reset=Colors(15, 53),
    frame=16,
)
"""The default theme: light gray, a soft green running lamp, green Start and red Stop."""

PLANT_LIGHT_PLAIN_BUTTONS = replace(PLANT_LIGHT, start=WHITE_START, stop=BLACK_STOP)
"""`PLANT_LIGHT` with a white Start and a black Stop."""

PLANT_DARK = Theme(
    page=Colors(14, 2),
    title=Colors(15, 0),
    label=Colors(12, 2),
    off=Colors(11, 4),
    neutral=Colors(11, 4),
    setpoint=Colors(15, 0),
    reading=Colors(14, 3),
    run=Colors(0, 90),
    warning=Colors(0, 24),
    fault=Colors(15, 17),
    start=Colors(0, 14),
    stop=Colors(15, 0),
    reset=Colors(15, 53),
    frame=16,
)

CLASSIC = Theme(
    page=Colors(0, 12),
    title=Colors(15, 52),
    label=Colors(0, 12),
    off=Colors(15, 5),
    neutral=Colors(15, 5),
    setpoint=Colors(0, 15),
    reading=Colors(32, 0),
    run=Colors(0, 32),
    warning=Colors(0, 24),
    fault=Colors(15, 17),
    start=Colors(0, 33),
    stop=Colors(15, 18),
    reset=Colors(15, 51),
    frame=25,
)
