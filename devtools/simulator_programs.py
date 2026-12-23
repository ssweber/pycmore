"""What is special to the simulator of one C-more. `cmore_simulator` has everything else.

The user approved only the simulator of C-more 9.03, so `CM5` is the only `Program`. Its points are
those of a panel of 480 x 272 pixels.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import cmore_desktop as cd

Point = tuple[int, int]
Color = tuple[int, ...]


@dataclass(frozen=True)
class Program:
    """What is special to the simulator of one C-more. A point is in the client area of a window."""

    editor: cd.Editor
    command: int
    dialog: str  # The title of the dialog that the command opens.
    button: str  # The button in it that starts the simulator.
    environment: Mapping[str, str]
    exe: str
    panel_title: str
    control_title: str
    origin: Point  # Where the client area starts in the picture of a window.
    first_row: Point  # In the first row of the Screen List of the control window, left of its text.
    row_height: int
    rows: int  # The number of rows that the Screen List shows.
    chosen: Color  # The color of the row of the screen that the panel shows.
    keypad: Point  # In the title of the keypad for numbers.
    keypad_color: Color
    keys: Mapping[str, Point]  # Of the keypad.
    points: Mapping[str, Point]  # In other windows and lists that C-more draws by itself.
    alarm_height: int  # The height of a row of an alarm list.


_DIGITS = {str(n): (99 + 41 * ((n - 1) % 3), 127 - 40 * ((n - 1) // 3)) for n in range(1, 10)}
CM5 = Program(
    editor=cd.CM5,
    command=cd.SIMULATION,
    dialog="Simulate",
    button="Start",
    # With this drawing method of Qt, PrintWindow can read the control window.
    environment={"QT_QUICK_BACKEND": "software"},
    exe="EA-Run.exe",
    panel_title="C-more Simulation",
    control_title="Simulation",
    origin=(8, 31),
    first_row=(11, 70),
    row_height=22,
    rows=13,
    chosen=(178, 223, 255),
    keypad=(90, 8),
    keypad_color=(49, 0, 247),
    keys=_DIGITS
    | {"0": (99, 167), "-": (99, 207), ".": (139, 207), "Enter": (355, 248), "Cancel": (264, 248)},
    points={
        "table menu": (160, 252),
        "table Write": (185, 213),
        "table OK": (199, 175),
        "table close": (20, 252),
        "wheels last +": (330, 48),  # In the window of a thumbwheel with 4 wheels.
        "wheels Enter": (203, 222),
        "alarms first row": (150, 115),  # Of a list that starts at y = 70.
        "alarms Activated": (430, 97),  # The name of the column.
        "past Activated": (260, 97),
        "alarms Confirm": (437, 248),
    },
    alarm_height=18,
)
