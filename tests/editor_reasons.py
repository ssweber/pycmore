"""Why an object of pycmore differs from the one that the editor makes by itself.

`problems` compares the two, and `tests/test_editor_objects.py` expects that it finds nothing. It checks each program
on its own:

- Each difference has a row here.
- A row holds for every object of its type. If it has values for each type of tag, it holds for exactly those tags.
- The colors that pycmore gives to the states of an object differ from each other.

If the test finds a new difference, first find out what it does in C-more's simulator. If the operator then sees a
wrong number or a wrong text, change pycmore. Otherwise add a row with the reason.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Any

from .editor_differences import Both


class Kind(StrEnum):
    """What a difference means for the operator."""

    OPERATOR = "changes what the operator sees or can do"
    NO_EFFECT = "had no effect in a simulator of C-more"
    OFF = "belongs to a function that is off in both objects"
    CALL = "the caller of pycmore decides it, and the editor has an example"
    LOOK = "changes only a color, a font, a frame or another part of the look"
    EDITOR = "the editor calculates it or uses it only for itself"


@dataclass(frozen=True)
class Reason:
    """A row of the table. `test_a_row_has_values_if_the_operator_could_see_them` says which kinds need values."""

    kind: Kind
    text: str
    values: tuple[Any, Any] | Mapping[str, tuple[Any, Any]] | None = None
    """The value of the editor and that of pycmore. If they depend on the type of the tag, one pair for each tag.

    None means only that the two differ.
    """


_K = Kind
_THEME = Reason(_K.LOOK, "pycmore takes it from the theme.")
_STYLE = Reason(
    _K.LOOK, "pycmore chooses the style that fits its themes. The object works the same."
)
_SCALE = Reason(_K.LOOK, "pycmore draws a scale with other lines, for the limits of the call.")
_PLACES = (
    "pycmore gives the numbers on a scale as many decimals as the limits need. 0 and 100 need none."
)
_OWN = Reason(_K.CALL, "The caller passes it.")
_NAMES = Reason(_K.CALL, "pycmore makes the name from the text or the tag of the object.")
_PLACE = Reason(
    _K.EDITOR, "The editor calculates where a text or a drawing is, for its own window."
)
_SIZE = Reason(_K.EDITOR, "The editor calculates it from the size of the object or of its picture.")
_SHOWN = Reason(
    _K.OPERATOR,
    "The object of pycmore also shows the number. An operator can read it more exactly than from the scale.",
    (False, True),
)
_NO_BAND = Reason(
    _K.OPERATOR,
    "The editor has four example bands at 20, 40, 60 and 80. They would mark numbers that mean nothing on this "
    "machine. pycmore writes a band only if the caller passes it.",
    (True, False),
)
_ERROR = Reason(
    _K.OPERATOR,
    "For a value that is not in the object, C-more shows an error message such as MESSAGE 7 NOT PROGRAMMED in the "
    "object of the editor. It shows nothing in that of pycmore.",
    (0, 1),
)
# In the Property List of C-more 9.03, the rows of an entry for the scaling and those of an up_down for the range were
# gray.
_SCALING = "The scaling is off in both objects."
_MOMENTARY = Reason(
    _K.OPERATOR,
    "A button of pycmore turns the bit on only during the press. The editor proposes a toggle, which can leave a "
    "motor on. The cheat sheet names the default.",
    (0, 1),
)
_NO_TITLE = Reason(
    _K.OPERATOR,
    "The caller passes the titles of the axes. Without one, there is no title.",
    (True, False),
)
_NO_TICKS = Reason(
    _K.OPERATOR,
    "The editor numbers the points on the time axis. pycmore leaves these numbers out, because they are no times.",
    (True, False),
)
_FULL_COLOR = Reason(
    _K.LOOK,
    "C-more can leave out one color of a picture. pycmore draws the whole picture, unless the caller chooses that "
    "color. The objects of the EA9 editor turn this on and name no color. The simulator of the editor then left out "
    "white.",
)


def _state(values: tuple[Any, Any]) -> Reason:
    return Reason(
        _K.OPERATOR,
        "The color shows a state. pycmore takes it from the role of the object in the default theme.",
        values,
    )


_NO_STATE = Reason(
    _K.OPERATOR,
    "A button of pycmore writes a bit and does not show it, so it keeps its color. With `lamp=` it shows a bit.",
    (32, 12),
)
_NO_BIT = Reason(
    _K.OFF,
    "It is the color while the bit of a shape is on. These shapes have no bit, and always show it.",
    (16, 14),
)
_BEHIND = Reason(
    _K.LOOK, "It is the color behind a picture. The pictures show the state.", (255, 12)
)


def _state_text(editor: str | None, *texts: str) -> Reason:
    """Return the row for the texts of states. A file has each text once for each of the 9 languages."""
    each = tuple("\t".join([text] * 9) for text in texts)
    return Reason(
        _K.OPERATOR,
        "The text shows a state. The caller did not pass one, so pycmore writes its own.",
        (editor, each[0] if len(each) == 1 else tuple(enumerate(each))),
    )


EVERY_TYPE: Mapping[str, Reason] = {
    "name": _NAMES,
    **dict.fromkeys(("label.shown", "label.text", "LABELTEXT", "content.text"), _OWN),
    **dict.fromkeys(("on.text", "off.text", "texts", "on_texts", "off_texts"), _OWN),
    **dict.fromkeys(("picture", "pictures", "on.picture", "off.picture"), _OWN),
    **dict.fromkeys(("0x3772", "0x3773", "0x3774", "0x3775", "0x377b", "0x377c", "0x377d"), _PLACE),
    **dict.fromkeys(("0x42c9", "0x42d0", "0xc2dd", "0x4719", "0x471a"), _SIZE),
    "0x2778": Reason(
        _K.EDITOR,
        "It is the position among the controls of the screen. In the project of pycmore, each object has a screen of "
        "its own.",
    ),
}
"""The reasons that hold for a setting of every type, in all programs."""

LOOKS = frozenset(
    {
        *("frame", "frame_color", "DISPLAYFRAME", "font", "fonts", "text_font", "number_font"),
        *("text_color", "back_color", "back_effect", "line_color", "line_colors"),
        *("line_styles", "point_styles", "line_width", "fill"),
        *("fill_effect", "bar_effect", "chart_effect", "track_color", "bar_color", "needle_color"),
        *("normal_color", "axis_color", "grid_color", "number_color", "title_color", "color"),
    }
)
"""The last parts of the settings that change only the look. They have the reason `_THEME`, except in `_shows_state`."""


STATES = frozenset({"on", "off", "active", "active_confirmed", "inactive"})


def _shows_state(setting: str) -> bool:
    """Return whether *setting* is a color that can tell an operator the state of a tag or of an alarm."""
    state, _, name = setting.rpartition(".")
    return state in STATES and name in ("back_color", "text_color")


_ON_OFF = ("on.back_color", "off.back_color")
DIFFERENT_COLORS: Mapping[str, tuple[str, ...]] = {
    **dict.fromkeys(("IndicatorLight", "IndicatorButton", "TriStateSwitch"), _ON_OFF),
    **dict.fromkeys(("RadioButton", "ScreenSelector"), _ON_OFF),
    "ValveIndicator": ("back_colors",),
    "AlarmMessage2": tuple(
        f"{state}.back_color" for state in ("active", "active_confirmed", "inactive")
    ),
}
"""The colors of the states of a type. With the same color for two states, an operator could not tell them apart."""

_SCALES = {
    "S16": (32767.0, 9999.0),
    **dict.fromkeys(("U16", "S32", "U32", "B32", "F32"), (65535.0, 9999.0)),
}
_SCALING_OFF = Reason(
    _K.OFF,
    f"{_SCALING} In the simulator of the EA9 editor, two entries with these values took and refused the same numbers.",
    _SCALES,
)
_NO_SCALING = Reason(
    _K.NO_EFFECT,
    "C-more Micro has no scaling for a number. In its simulator, objects with the scaling on and with other numbers here "
    "showed the number in the tag.",
    {
        "S16": (32767.0, 9999.0),
        **dict.fromkeys(("U16", "S32", "U32", "B32", "F32"), (None, 9999.0)),
    },
)
_RANGE_OFF = Reason(
    _K.NO_EFFECT,
    "The range is off in both objects. In the simulator of the EA9 editor, both took and refused the same numbers, and "
    "the keypad showed the same limits, those of the type of the tag. Nobody has compared them on C-more Micro.",
    {"S16": (32767.0, 65535.0), "B16": (9999.0, 65535.0)},
)
_DIGITS = "pycmore writes as many digits as the largest number of the tag has. With fewer, the number would not fit."
_EA9_DIGITS = Reason(
    _K.OPERATOR, _DIGITS, {"S32": (5, 10), "U32": (5, 10), "B32": (5, 8), "F32": (5, 7)}
)
_MICRO_DIGITS = Reason(
    _K.OPERATOR,
    _DIGITS,
    {
        **dict.fromkeys(("S16", "U16"), (3, 5)),
        **dict.fromkeys(("S32", "U32"), (3, 10)),
        "B16": (3, 4),
        "B32": (3, 8),
        "F32": (3, 7),
    },
)


def _step_type(values: Mapping[str, tuple[Any, Any]]) -> Reason:
    return Reason(
        _K.NO_EFFECT,
        "The editor leaves the data type out, and pycmore writes that of the tag. In the simulators of the EA9 editor and "
        "of C-more Micro, objects with and without it added and subtracted alike.",
        values,
    )


def _trigger(values: tuple[Any, Any]) -> Reason:
    return Reason(
        _K.OPERATOR,
        "The text of the editor shows only while a tag of the user is on. pycmore takes a system tag, so that the text "
        "always shows. `visible=` hides it.",
        values,
    )


BOTH: Mapping[tuple[str, str], Reason] = {
    ("NumericEntry", "range.maximum"): _RANGE_OFF,
    ("IncDecValue", "range.maximum"): Reason(
        _K.OFF,
        "The range is off in both objects.",
        {"S16": (32767.0, 65535.0), "B16": (9999.0, 65535.0)},
    ),
    **{
        ("AnalogMeter", f"{band}.enabled"): _NO_BAND
        for band in ("low_low", "low", "high", "high_high")
    },
    ("AnalogMeter", "divisions.minor"): _SCALE,
    ("BarMeter", "object_style"): _STYLE,
    ("IndicatorLight", "on.back_color"): _state((32, 90)),
    ("IndicatorLight", "off.text_color"): _state((0, 4)),
    ("IndicatorButton", "on.back_color"): _state((32, 90)),
    ("PushButton", "on.back_color"): _NO_STATE,
    ("RadioButton", "on.back_color"): _state((32, 4)),
    ("RadioButton", "on.text_color"): _state((0, 15)),
    ("RadioButton", "off.back_color"): _state((16, 12)),
    ("TriStateSwitch", "on.back_color"): _state((32, 4)),
    ("TriStateSwitch", "on.text_color"): _state((0, 15)),
    ("Rectangle", "on_color"): _NO_BIT,
    ("Circle", "on_color"): _NO_BIT,
    ("BitmapButton", "on.back_color"): _BEHIND,
    ("BitmapButton", "off.back_color"): _BEHIND,
    **{(name, "action"): _MOMENTARY for name in ("PushButton", "IndicatorButton", "BitmapButton")},
    ("Circle", "ellipse"): Reason(
        _K.LOOK,
        "The editor draws a round circle in a rectangle. pycmore fills the rectangle of the call.",
    ),
    ("MultiStateBitmap", "other_value"): _ERROR,
    ("MultiStateBitmap", "values"): _OWN,
    ("MultiStateBitmap", "transparent"): _FULL_COLOR,
    ("MultiStateBitmap", "transparent_colors"): _FULL_COLOR,
    ("StaticBitmap", "transparent"): _FULL_COLOR,
    **{
        (name, f"{state}.transparent"): _FULL_COLOR
        for name in ("DynamicBitmap", "BitmapButton")
        for state in ("on", "off")
    },
    ("LineTrendGraph", "DATATYPE"): Reason(
        _K.OPERATOR,
        "The editor writes Unsigned for every tag. pycmore writes Floating Point, because C-more then changes no limit "
        "of the scale. The section about trends in docs/research/ea9-architecture.md has the test.",
        (1, 2),
    ),
    ("LineTrendGraph", "x_axis.tick_numbers"): _NO_TICKS,
    ("LineTrendGraph", "x_axis.title_shown"): _NO_TITLE,
    ("LineTrendGraph", "y_axis.title_shown"): _NO_TITLE,
    **{
        ("LineTrendGraph", setting): _SCALE
        for setting in ("x_axis.major", "y_axis.major", "y_axis.minor")
    },
    ("Recipe", "numbers"): Reason(
        _K.CALL,
        "The value of the call is 0. In the EA9 editor nobody typed one, and C-more Micro leaves out a typed 0.",
        (None, ((0, 0.0),)),
    ),
}
"""The reasons for a setting of one type, in the EA9 editor and in C-more Micro."""

_POINTS = Reason(
    _K.OPERATOR, "pycmore calculates it, so that the graph shows the minutes of the call."
)
EA9: Mapping[tuple[str, str], Reason] = {
    **{
        (name, f"scaling.{part}"): _SCALING_OFF
        for name in ("NumericEntry", "NumericDisplay")
        for part in ("plc2", "display2")
    },
    ("NumericEntry", "keypad"): Reason(
        _K.LOOK,
        "It is another look of the keypad. In C-more's simulator, both have the same keys for each type of tag: a sign "
        "for signed tags and floating point, and a point only for floating point.",
        {
            **dict.fromkeys(("S16", "U16", "S32", "U32", "B16", "B32"), (11001, 11401)),
            "F32": (11001, 11404),
        },
    ),
    ("TextEntry", "keypad"): Reason(
        _K.LOOK, "It is the same look as for the keypad of a number.", (11005, 11405)
    ),
    ("NumericEntry", "total_digits"): _EA9_DIGITS,
    ("NumericDisplay", "total_digits"): _EA9_DIGITS,
    **{
        (name, "display.total_digits"): _EA9_DIGITS
        for name in ("Slider", "AnalogMeter", "BarMeter")
    },
    **{(name, "display.shown"): _SHOWN for name in ("Slider", "AnalogMeter", "BarMeter")},
    ("IncDecValue", "data_type"): _step_type(
        {"U16": (0, 1), "U32": (0, 1), "B16": (0, 4), "B32": (0, 4), "F32": (0, 5)}
    ),
    ("IncDecValue", "rollover"): Reason(
        _K.OPERATOR,
        "In C-more's simulator, one press on the object of the editor changed the largest number of the tag to the "
        "smallest. A setpoint must not jump like that, so the object of pycmore stops.",
        (True, False),
    ),
    ("AnalogMeter", "scaling.plc2"): Reason(
        _K.OFF, _SCALING, {"S16": (32767.0, 65535.0), "B16": (9999.0, 65535.0)}
    ),
    ("AnalogMeter", "scaling.display2"): Reason(
        _K.OFF, _SCALING, {"S16": (32767.0, 65535.0), "B16": (9999.0, 65535.0)}
    ),
    **{
        ("AnalogMeter", f"{band}.value"): Reason(
            _K.OFF,
            "The bands are off in the object of pycmore, so it has no start of a band.",
            (value, "?"),
        )
        for band, value in (("low_low", 20.0), ("low", 40.0), ("high", 60.0), ("high_high", 80.0))
    },
    ("DynamicText", "0x26a0"): _trigger((None, 1)),
    ("DynamicText", "0x3074"): _trigger((1, 30001)),
    ("Slider", "object_style"): _STYLE,
    ("Slider", "divisions.minor"): _SCALE,
    ("BarMeter", "divisions.minor"): _SCALE,
    **{
        (name, "divisions.decimals"): Reason(_K.OPERATOR, _PLACES, {"F32": (2, 0)})
        for name in ("AnalogMeter", "BarMeter")
    },
    ("LineTrendGraph", "decimals"): Reason(_K.OPERATOR, _PLACES, (2, 0)),
    ("LineTrendGraph", "points"): replace(_POINTS, values=(10, 60)),
    ("LineTrendGraph", "stored_points"): replace(_POINTS, values=(100, 600)),
    ("LineTrendGraph", "interval"): replace(_POINTS, values=(60, 1)),
    ("MultiStateIndicator", "back_colors"): _state((None, ((0, 14),))),
    ("MultiStateIndicator", "text_colors"): _state((None, ((0, 0),))),
    ("ValveIndicator", "back_colors"): _state((None, ((0, 15), (1, 8), (2, 24)))),
    ("ValveIndicator", "text_colors"): _state((None, ((0, 2), (1, 2), (2, 2)))),
    ("ValveIndicator", "texts"): _state_text(None, "OPEN", "CLOSED", "MOVING"),
    **{
        (name, f"{state.lower()}.text"): _state_text("\t".join([state.title()] * 9), state)
        for name in ("IndicatorLight", "Switch")
        for state in ("ON", "OFF")
    },
    ("Switch", "on.text_color"): _state((35, 0)),
    ("Switch", "off.text_color"): _state((16, 0)),
    ("ScreenSelector", "on.back_color"): _state((12, 4)),
    ("ScreenSelector", "on.text_color"): _state((0, 15)),
    ("AlarmMessage2", "active.back_color"): _state((16, 17)),
    ("AlarmMessage2", "active.text_color"): _state((81, 15)),
    ("AlarmMessage2", "active_confirmed.back_color"): _state((31, 24)),
    ("AlarmMessage2", "inactive.back_color"): _state((15, 14)),
    ("Thumbwheel", "object_style"): _STYLE,
    ("Thumbwheel", "wheels"): Reason(
        _K.OPERATOR,
        "65535 has five digits. With four wheels, an operator could not set it.",
        {"U16": (4, 5)},
    ),
    ("RadioButton", "button_count"): _OWN,
    ("MultiStateIndicator", "number_type"): Reason(
        _K.NO_EFFECT, "C-more 9.03 showed the same texts with each number in this setting.", (0, 1)
    ),
    ("MultiStateIndicator", "other_number"): _ERROR,
    ("MultiStateIndicator", "numbers"): _OWN,
    ("LineTrendGraph", "times"): Reason(
        _K.OPERATOR, "pycmore shows the time of the first and of the last point.", (False, True)
    ),
    ("LineTrendGraph", "legend"): Reason(
        _K.OPERATOR,
        "The label names the tag of a trend with one line, so pycmore shows no legend.",
        (True, False),
    ),
    ("LineTrendGraph", "buttons.stop"): Reason(
        _K.OPERATOR,
        "The button Stop stops the recording for every operator. pycmore shows it only if the caller asks for it.",
        (True, False),
    ),
    ("LineTrendGraph", "buttons.clear"): Reason(
        _K.OPERATOR,
        "The button Clear deletes the recorded line. pycmore shows it only if the caller asks for it.",
        (True, False),
    ),
    ("LineTrendGraph", "x_axis.minor"): _SCALE,
    ("LineTrendGraph", "line_names"): _OWN,
    ("LineTrendGraph", "0x267e"): Reason(
        _K.EDITOR, "No dialog shows it. Each object of the editor had another number there."
    ),
    ("LineTrendGraph", "0x280c"): Reason(_K.LOOK, "It is the style of the scroll buttons."),
    ("ValveIndicator", "object_style"): _STYLE,
    ("ValveIndicator", "text_position"): _STYLE,
    ("AnalogClock", "second_hand"): Reason(
        _K.OPERATOR,
        "pycmore shows a second hand only if the caller sets `second_hand`.",
        (True, False),
    ),
    ("DigitalClock", "content"): Reason(
        _K.OPERATOR, "The editor shows only the time. pycmore shows the date too.", (0, 2)
    ),
    **{
        ("ScreenSelector", setting): Reason(
            _K.CALL, "The editor lists all screens. `screen_list(to=)` names the screens."
        )
        for setting in ("all_screens", "button_text", "button_columns", "screens")
    },
    ("VolumeControl", "0x628b"): Reason(
        _K.OFF,
        "It is the text of the style without bars. Both objects have the style with bars.",
        ("\t".join(["VOLUME CONTROL"] * 9), None),
    ),
    ("IncDecHour", "OBJECTSTYLE"): Reason(
        _K.CALL,
        "The editor shows the hour with two arrows. `system_button` makes a button with a text.",
    ),
    **{
        ("AlarmMessage2", f"columns.{column}"): Reason(
            _K.OPERATOR,
            "The list of pycmore shows only active alarms. `history=True` makes a list with the other times.",
            (True, False),
        )
        for column in ("confirm_text", "confirmed", "deactivated")
    },
    ("AlarmMessage2", "summary"): Reason(
        _K.OPERATOR,
        "The editor lists all alarms, also those that ended. pycmore lists the active ones, and `history=True` the "
        "others.",
        (0, 1),
    ),
    ("AlarmMessage2", "date_format"): Reason(
        _K.OPERATOR,
        "The editor writes 26/12/11, and pycmore writes 11-Dec-26. So nobody takes the day for the year or the month.",
        (7, 0),
    ),
    ("AlarmMessage2", "buttons.each"): Reason(
        _K.OPERATOR,
        "C-more shows each button for which the file has no value. pycmore shows only Page Up/Down, "
        "Line Up/Down, Details and Confirm.",
        (None, tuple((n, 3 <= n <= 6) for n in range(10))),
    ),
    ("QR", "text"): _OWN,
    ("QR", "0xe70a"): _OWN,
    ("CallRecipe", "access"): Reason(
        _K.OPERATOR,
        "An operator can only look at the recipes of the editor. The name `recipe_table_button` promises a button "
        "that loads one.",
        (1, 2),
    ),
    ("CallRecipe", "sheet_rows"): _OWN,
    ("CallRecipe", "sheet_columns"): _OWN,
    **{
        ("ShowPopupWindow", setting): Reason(
            _K.CALL, "`Popup` makes the window with its number and a title bar of its own."
        )
        for setting in ("hidden", "0x1700", "screen", "SCREENNAME", "0x6701")
    },
    **{
        (name, side): Reason(_K.CALL, "pycmore writes the size of the call.")
        for name in ("StaticBitmap", "AnimationBitmap")
        for side in ("drawn_width", "drawn_height")
    },
    ("AnimationBitmap", "transparent"): _FULL_COLOR,
    ("AnimationBitmap", "visibility.enabled"): _OWN,
    ("AnimationBitmap", "visibility.tag"): _OWN,
    **{
        ("BitmapButton", f"{state}.{setting}"): Reason(
            _K.LOOK,
            "pycmore changes the size of the picture itself, so C-more must not stretch it.",
        )
        for state in ("on", "off")
        for setting in ("stretch", "keep_ratio")
    },
}
"""The reasons for a setting of one type, only in the EA9 editor."""

MICRO: Mapping[tuple[str, str], Reason] = {
    **{
        (name, f"scaling.{part}"): _NO_SCALING
        for name in ("NumericEntry", "NumericDisplay")
        for part in ("plc2", "display2")
    },
    ("IncDecValue", "data_type"): _step_type(
        {
            **dict.fromkeys(("S16", "S32"), ("?", 0)),
            **dict.fromkeys(("U16", "U32"), ("?", 1)),
            **dict.fromkeys(("B16", "B32"), ("?", 4)),
            "F32": ("?", 5),
        }
    ),
    **{
        ("IndicatorLight", f"{state.lower()}.text"): _state_text(state.title() + "\t" * 8, state)
        for state in ("ON", "OFF")
    },
    ("DynamicText", "0x26a0"): _trigger((None, 0)),
    ("DynamicText", "0x3074"): _trigger((1, 30002)),
    ("NumericEntry", "total_digits"): _MICRO_DIGITS,
    ("NumericDisplay", "total_digits"): _MICRO_DIGITS,
    ("AnalogMeter", "object_style"): Reason(
        _K.LOOK,
        "pycmore writes the style 0, which is also what C-more Micro takes without the setting.",
    ),
    ("BarMeter", "0x1784"): Reason(
        _K.NO_EFFECT, "It is the outline. A bar with divisions always has one.", (True, None)
    ),
    ("BarMeter", "0x30ea"): _THEME,
    ("BarMeter", "0x30eb"): _THEME,
    ("BarMeter", "divisions.major"): _SCALE,
    ("BarMeter", "range.maximum"): Reason(_K.CALL, _OWN.text, (9999.0, 100.0)),
    **{
        (name, "divisions.decimals"): Reason(_K.OPERATOR, _PLACES, {"F32": ("?", 0)})
        for name in ("AnalogMeter", "BarMeter")
    },
    ("LineTrendGraph", "decimals"): Reason(_K.OPERATOR, _PLACES, ("?", 0)),
    ("LineTrendGraph", "points"): replace(_POINTS, values=(10, 21)),
    ("LineTrendGraph", "stored_points"): replace(_POINTS, values=(11, 22)),
    ("LineTrendGraph", "interval"): replace(_POINTS, values=(60, 3)),
    ("MultiStateBitmap", "0x26a2"): Reason(
        _K.EDITOR,
        "It is the kind of number of each picture. EA1-PGM leaves out the 0, which does the same as the 1 of pycmore.",
    ),
    ("MultiStateBitmap", "0xb2d8"): _THEME,
    ("GraphicIndicatorLight", "0x11fa"): Reason(
        _K.NO_EFFECT, "It is EXTENSION, which changed nothing in the simulator.", (True, None)
    ),
    ("GraphicIndicatorLight", "object_style"): Reason(_K.CALL, "`look=` chooses the drawing."),
    ("Rectangle", "off_color"): Reason(
        _K.OFF,
        "It is the color while the bit is off. A rectangle has no bit in C-more Micro.",
        (26376, None),
    ),
    ("Rectangle", "0x36bc"): Reason(
        _K.EDITOR,
        "It is the fill effect while the bit is off. A rectangle has no bit in C-more Micro.",
    ),
    ("StaticBitmap", "stretch"): Reason(
        _K.LOOK, "pycmore draws the picture as large as its place."
    ),
    ("StaticBitmap", "keep_ratio"): Reason(
        _K.LOOK, "pycmore draws the picture as large as its place."
    ),
}
"""The reasons for a setting of one type, only in C-more Micro."""


_FILLED = "The editor left out the default, and pycmore writes it."
_WINDOW = "EA1-PGM calculates it for its own window."
_PICTURE_SIZE = "The editor calculates it from the picture and the object."
_ANOTHER_NUMBER = "It is the number of the same picture in another file."
_POSITION = "It is the position of the object in the order of the keys. pycmore gives each object the next one."
_ONE_TEXT = "C-more shows no text of these buttons."
_TYPE_OF_TAG = "pycmore writes the type of the tag. The buttons work the same without it."
_SAME_TREND = "The numbers of the scale and the lines are the same with 2."
_NO_DECIMALS = "With the data type of the editor, C-more shows no decimals."
_NINE_TEXTS = (
    "The editor stores the text once for each language, and here the nine texts are the same."
)
_BELOW_ZERO = "Only numbers below 0 look different on the scale, and a note says it."
_NO_COUNT = (
    "The editor left out the defaults. Reset Count is off, because this view does not have it."
)
REWRITTEN: Mapping[bool, Mapping[tuple[str, str], str]] = {
    False: {
        ("", "DISPLAYFRAME"): "The editor calculates it from the frame.",
        ("IncDecValue", "data_type"): _TYPE_OF_TAG,
        ("BarMeter", "0x4719"): "The editor calculates it from the rectangle.",
        ("BarMeter", "0x471a"): "The editor calculates it from the rectangle.",
        ("RadioButton", "on_texts"): _FILLED,
        ("RadioButton", "off_texts"): _FILLED,
        ("TriStateSwitch", "texts"): _FILLED,
        ("MultiStateIndicator", "number_type"): "C-more shows the same texts with 0 and with 1.",
        (
            "MultiStateIndicator",
            "texts",
        ): "The dialog of the editor adds a tab after the last text.",
        **{
            ("MultiStateIndicator", name): _FILLED
            for name in ("numbers", "text_colors", "back_colors")
        },
        ("MultiStateBitmap", "values"): _FILLED,
        ("MultiStateBitmap", "transparent_colors"): _FILLED,
        **{
            key: _PICTURE_SIZE
            for key in (
                *(("MultiStateBitmap", "0xc2dd"), ("StaticBitmap", "0xc2dd")),
                *(("DynamicBitmap", "0x42c9"), ("DynamicBitmap", "0x42d0")),
                *(("BitmapButton", "0x42c9"), ("BitmapButton", "0x42d0")),
            )
        },
        **{
            key: _ANOTHER_NUMBER
            for key in (
                *(("StaticBitmap", "picture"), ("AnimationBitmap", "picture")),
                *(("DynamicBitmap", "on.picture"), ("DynamicBitmap", "off.picture")),
                *(("BitmapButton", "on.picture"), ("BitmapButton", "off.picture")),
            )
        },
        ("LineTrendGraph", "DATATYPE"): _SAME_TREND,
        ("LineTrendGraph", "decimals"): _NO_DECIMALS,
        ("LineTrendGraph", "0x267e"): "The editor writes another number each time that it saves.",
        ("LineTrendGraph", "line_colors"): _FILLED,
        **{
            ("LineTrendGraph", name): "The editor writes 16 entries, also for one line."
            for name in ("line_names", "line_styles", "point_styles")
        },
        ("Recipe", "numbers"): _FILLED,
        **{("ValveIndicator", name): _FILLED for name in ("texts", "text_colors", "back_colors")},
        ("ScreenSelector", "screens"): "It has no effect, because the list shows every screen.",
        ("AlarmMessage2", "buttons.each"): _NO_COUNT,
        ("QR", "text"): _NINE_TEXTS,
        ("QR", "0xe70a"): "It is the same text again.",
    },
    True: {
        **{("", f"0x377{n}"): _WINDOW for n in (2, 3, 4, 5)},
        **{("AnalogMeter", f"0x377{n}"): _WINDOW for n in "bcd"},
        ("", "0x2778"): _POSITION,
        ("IncDecValue", "data_type"): _TYPE_OF_TAG,
        ("IncDecValue", "content.text"): "C-more draws two buttons with triangles, and no text.",
        ("Recipe", "numbers"): _FILLED,
        ("AnalogMeter", "object_style"): _FILLED,
        ("AnalogMeter", "divisions.decimals"): _FILLED,
        ("BarMeter", "divisions.decimals"): _FILLED,
        ("BarMeter", "0x1784"): "A bar with divisions always has a line around it.",
        ("RadioButton", "on_texts"): _FILLED,
        ("RadioButton", "off_texts"): _FILLED,
        ("TriStateSwitch", "texts"): _FILLED,
        ("LineTrendGraph", "DATATYPE"): _BELOW_ZERO,
        ("LineTrendGraph", "decimals"): _NO_DECIMALS,
        **{
            ("LineTrendGraph", name): _FILLED
            for name in ("x_axis.title", "y_axis.title", "line_colors")
        },
        **{
            ("LineTrendGraph", name): "Each line has the usual style of a C-more Micro."
            for name in ("line_styles", "point_styles")
        },
        ("GraphicIndicatorLight", "0x11fa"): "It changed nothing in the simulator.",
        ("TextEntry", "value.font"): "It is the number of the same font in another file.",
        ("AdjustContrast", "value.font"): "It is the number of the same font in another file.",
        ("Rectangle", "off_color"): "The box has no fill, so nobody sees the color.",
        ("Rectangle", "0x36bc"): "The box has no fill, so nobody sees the color.",
        ("ChangeScreen", "LABELTEXT"): "The button shows no label.",
        ("ScreenSelector", "on.text_blink"): "The button that opens the list has no such look.",
        ("ScreenSelector", "next_page"): "EA1-PGM has no such setting for this list.",
        ("ScreenSelector", "previous_page"): "EA1-PGM has no such setting for this list.",
        ("ScreenSelector", "screens"): "It has no effect, because the list shows every screen.",
    },
}
"""Why a setting differs after pycmore read an object of the editor and wrote it again, for EA9 (False) and C-more
Micro (True). A row without a type is for every type."""


def reason(type_name: str, setting: str, micro: bool) -> Reason | None:
    """Return the reason for a difference in *setting*, or None if the table has none."""
    own = (MICRO if micro else EA9).get((type_name, setting)) or BOTH.get((type_name, setting))
    if own is not None:
        return own
    if setting.rpartition(".")[2] in LOOKS and not _shows_state(setting):
        return _THEME
    return EVERY_TYPE.get(setting)


def _holds(row: Reason, pairs: Mapping[str, tuple[Any, Any]]) -> bool:
    """Return whether *row* is right for *pairs*, the values of every object of its type by the tag of each."""
    different = {tag: pair for tag, pair in pairs.items() if pair[0] != pair[1]}
    if isinstance(row.values, Mapping):
        return different == dict(row.values)
    if row.values is None:
        return bool(pairs) and different == dict(pairs)
    return set(pairs.values()) == {row.values}


def problems(objects: Iterable[Both], micro: bool) -> list[str]:
    """Return where *objects*, all those of one program, do not agree with this file."""
    found = []
    types: dict[str, list[Both]] = defaultdict(list)
    for obj in objects:
        types[obj.type_name].append(obj)
        found += [
            f"{obj.type_name} {obj.tag}, {setting}: no reason for {obj.pair(setting)}"
            for setting in obj.differences()
            if reason(obj.type_name, setting, micro) is None
        ]
        colors = []
        for setting in DIFFERENT_COLORS.get(obj.type_name, ()):
            color = obj.pycmore.get(setting)
            colors += [each for _, each in color] if isinstance(color, tuple) else [color]
        if len(set(colors)) < len(colors):
            found.append(f"{obj.type_name}: two states have the same color: {colors}")
    for name, setting in {**BOTH, **(MICRO if micro else EA9)}:
        row = reason(name, setting, micro)
        assert row is not None
        pairs = {obj.tag: obj.pair(setting) for obj in types[name]}
        assert len(pairs) == len(types[name])
        if not _holds(row, pairs):
            found.append(f"{name}, {setting}: {pairs}, and the table has {row.values}")
    return found
