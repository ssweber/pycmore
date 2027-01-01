"""What is special to the simulator of one C-more. `cmore_simulator` has everything else.

`CM5` is the simulator of C-more 9.03. `T4CL` and `T6CL` are those of C-more Micro 4.51 for an EA3-T4CL
and an EA3-T6CL, which run only from a temporary copy of the program folder. The points of `CM5` and
`T4CL` are those of a panel of 480 x 272 pixels. `T6CL` has no points for a keypad.

`EA9` is the simulator of the EA9 editor 6.80 for an EA9-T7CL, which has 800 x 480 pixels. It also runs only from a
temporary copy. Each keypad and each popup window is a window of its own there, but the points of `EA9` count from the panel.
The program can set the volume of Windows, so `simulate` refuses a screen with a `volume` there. The key CAP of the
keypad for texts can press Caps Lock of the computer. So that keypad takes a press only on a point of `points` whose
name starts with ``letters``. Never add CAP to them.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace

import cmore_desktop as cd

Point = tuple[int, int]
Color = tuple[int, ...]


@dataclass(frozen=True)
class Program:
    """What is special to the simulator of one C-more. A point is in the client area of a window."""

    editor: cd.Editor
    command: int
    dialog: str | None  # The title of the dialog that the command opens, or None for no dialog.
    button: str  # The button in it that starts the simulator.
    environment: Mapping[str, str]
    exe: str  # The program of the window with the panel.
    control_exe: str  # The program of the control window.
    panel_title: str
    control_title: str
    # The class of the Screen List, if it is a window of its own in the control window.
    list_class: str | None
    # Where the client area starts in the picture of the window with the panel, and in that of the
    # window with the Screen List.
    origin: Point
    list_origin: Point
    panel_at: Point  # Where the panel starts in the client area of its window.
    first_row: Point  # In the first row of the Screen List, left of its text.
    row_height: int
    rows: int  # The number of rows that the Screen List shows.
    chosen: Color  # The color of the row of the screen that the panel shows.
    # Points near the two ends of the scroll bar of the Screen List, or None if no test scrolls it.
    bar_ends: tuple[Point, Point] | None
    # The most seconds that the panel needs to show the screen that the list has chosen, or to close the
    # keypad.
    lag: float
    # A point of the keypad for numbers in each place where it can open, and how far it is to the right
    # there. Without the keypad, no screen of a test may have `keypad_color` at these points.
    keypads: Mapping[Point, int]
    keypad_color: Color
    keys: Mapping[str, Point]  # Of the keypad in the place 0.
    quick_keys: bool  # Whether the keypad takes a press of 0.08 s that comes 0.08 s after another.
    clear: str | None  # The key to press before the digits, if they do not replace the old number.
    points: Mapping[str, Point]  # In other windows and lists that C-more draws by itself.
    alarm_height: int  # The height of a row of an alarm list.
    color_bits: int = 0xFF  # The bits of each part of a color that the panel shows.
    # Whether the Screen List is a list box of Windows. Then its rows are read, and the mouse wheel scrolls it.
    list_box: bool = False
    # Whether the mouse wheel scrolls a list box whose rows Windows does not tell. Its rows are those of the screens.
    wheel: bool = False
    # The text of the window in the one with the panel that takes the touches, or None if that one takes them.
    touch_text: str | None = None
    # Whether C-more opens each keypad, each of its menus and each popup window as a window of Windows.
    opens_windows: bool = False
    # The title of the keypad for texts, if a press there may go only to the points ``letters ...`` of `points`.
    letters_title: str | None = None


_DIGITS = {str(n): (99 + 41 * ((n - 1) % 3), 127 - 40 * ((n - 1) // 3)) for n in range(1, 10)}
# The keypad for the password of a screen of a CM5-T4W. It opens in the middle of the panel.
_CM5_PASSWORD = {
    f"password {n}": (164 + 38 * ((n - 1) % 3), 183 - 36 * ((n - 1) // 3)) for n in range(1, 10)
}
_CM5_PASSWORD |= {
    "password title": (150, 30),
    "password ENT": (299, 219),
    "password ESC": (299, 111),
}
CM5 = Program(
    editor=cd.CM5,
    command=cd.SIMULATION,
    dialog="Simulate",
    button="Start",
    # With this drawing method of Qt, PrintWindow can read the control window.
    environment={"QT_QUICK_BACKEND": "software"},
    exe="EA-Run.exe",
    control_exe="EA-Run.exe",
    panel_title="C-more Simulation",
    control_title="Simulation",
    list_class=None,
    origin=(8, 31),
    list_origin=(8, 31),
    panel_at=(0, 0),
    first_row=(11, 70),
    row_height=22,
    rows=13,
    chosen=(178, 223, 255),
    bar_ends=((133, 70), (133, 334)),
    lag=0,
    keypads={(90, 8): 0},  # In its title.
    keypad_color=(49, 0, 247),
    keys=_DIGITS
    | {"0": (99, 167), "-": (99, 207), ".": (139, 207), "Enter": (355, 248), "Cancel": (264, 248)},
    quick_keys=True,
    clear=None,
    points={
        "table menu": (160, 252),
        "table Write": (185, 213),
        "table OK": (199, 175),
        "table close": (20, 252),
        "wheels last +": (330, 48),  # In the window of a thumbwheel with 4 wheels.
        "wheels Enter": (203, 222),
        "letters a": (100, 88),  # On the keypad for letters.
        "letters b": (140, 88),
        "letters 1": (180, 208),
        "letters 2": (220, 208),
        "letters Enter": (380, 48),
        "alarms first row": (150, 115),  # Of a list that starts at y = 70.
        "alarms Activated": (430, 97),  # The name of the column.
        "past Activated": (260, 97),
        "alarms Confirm": (437, 248),
        "slider start": (316, 85),  # Of the slider with the limits 0 and 100.
        "slider end": (465, 85),
        "trend pause": (182, 252),
        "trend newest": (278, 252),
        "trend clear": (312, 252),
        "trend stop": (344, 252),
    }
    | _CM5_PASSWORD,
    alarm_height=18,
)
# The keypad for the password of a screen of an EA9-T7CL. It opens in the middle of the panel.
_EA9_PASSWORD = {
    f"password {n}": (324 + 39 * ((n - 1) % 3), 286 - 36 * ((n - 1) // 3)) for n in range(1, 10)
}
_EA9_PASSWORD |= {
    "password title": (307, 139),
    "password ENT": (468, 322),
    "password ESC": (468, 213),
}
# The simulator of the EA9 editor 6.80, for an EA9-T7CL. It runs only from a copy of the program folder.
EA9 = replace(
    CM5,
    editor=cd.EA9,
    environment={},
    list_class="ListBox",
    list_origin=(2, 2),
    first_row=(8, 6),
    row_height=13,
    rows=5,
    bar_ends=None,
    list_box=True,
    touch_text="Child",
    opens_windows=True,
    letters_title="Text Entry",
    keypads={(250, 120): 0},  # In its title.
    keys={str(n): (259 + 40 * ((n - 1) % 3), 232 - 40 * ((n - 1) // 3)) for n in range(1, 10)}
    | {
        "0": (259, 272),
        "-": (259, 312),
        ".": (299, 312),
        "Enter": (514, 352),
        "Cancel": (424, 352),
    },
    points={
        "wheels last +": (485, 145),  # In the window of a thumbwheel with 4 wheels.
        "wheels Enter": (340, 315),
        "table menu": (755, 466),
        "table page down": (667, 426),
        "table Load": (425, 427),
        "table OK": (358, 265),
        "table close": (43, 466),
        "letters a": (259, 192),
        "letters b": (299, 192),
        "letters 1": (339, 312),
        "letters 2": (379, 312),
        "letters Enter": (539, 152),
        "alarms first row": (150, 122),
        "alarms Activated": (407, 100),
        "past Activated": (252, 100),
        "alarms Confirm": (437, 238),
        "slider start": (303, 110),
        "slider end": (480, 110),
        "trend older": (22, 114),
        "trend newest": (105, 114),
        "trend pause": (258, 114),
        "trend clear": (298, 114),
        "trend stop": (338, 114),
    }
    | _EA9_PASSWORD,
    alarm_height=20,
)
# The keypad for a text of an EA3-T4CL. It fills the panel.
_LETTERS = {
    f"letters {key}": (109 + 38 * (n % 6), 58 + 38 * (n // 6))
    for n, key in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ1234567890")
}
_LETTERS |= {
    f"letters {key}": (353, 58 + 38 * n)
    for n, key in enumerate(("CAP", " ", "ESC", "BS", "CLR", "ENT"))
}
# The keypad for the password of a screen of an EA3-T4CL. It opens in the middle of the panel.
_MICRO_PASSWORD = {
    f"password {key}": (135 + 52 * (n % 3), 178 - 52 * (n // 3))
    for n, key in enumerate("123456789")
}
_MICRO_PASSWORD |= {"password 0": (187, 230), "password ENT": (317, 230), "password ESC": (317, 75)}
T4CL = Program(
    editor=cd.MICRO,
    command=cd.MICRO_SIMULATION,
    dialog=None,
    button="",
    environment={},
    exe="EA3_T4CL.exe",
    control_exe="Panel.exe",
    panel_title="EA3-T4CL",
    control_title="Simulation",
    list_class="TListBox",
    origin=(3, 26),
    list_origin=(2, 2),
    panel_at=(40, 64),  # The frame of the panel is around it.
    first_row=(2, 1),  # Lower in the row, a digit can be there.
    row_height=14,
    rows=4,
    chosen=(0, 120, 215),
    bar_ends=None,
    lag=2,  # It took up to 0.8 s.
    keypads={(2, 260): 0, (478, 260): 208},  # It opens beside the entry.
    keypad_color=(128, 128, 128),
    keys={
        key: (x, y)
        for y, keys in ((75, "789"), (127, "456"), (180, "123"), (231, "-0."))
        for key, x in zip(keys, (32, 83, 136), strict=True)
    }
    | {"Cancel": (214, 75), "Clear": (214, 180), "Enter": (214, 231)},
    quick_keys=False,  # It lost digits.
    clear="Clear",
    points=_LETTERS | _MICRO_PASSWORD,
    alarm_height=0,
    color_bits=0xF8,
    wheel=True,
)
T6CL = replace(
    T4CL,
    exe="EA3_T6CL.exe",
    panel_title="EA3-T6CL",
    panel_at=(64, 62),
    keypads={},  # No test types here.
    keys={},
)
