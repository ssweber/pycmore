"""The differences between C-more Micro and EA9, as data.

The dataclasses in `pycmore.ea9.kinds` describe the objects of both programs. `TYPES` has the settings
that EA1-PGM 4.51 knows for each type, and the numbers of the values that differ. `refusals` says what
C-more Micro does not have. `micro_record` turns the record of an EA9 object into one for an `.mgp`
file, and `ea9_record` does the reverse. All three work from the table and name no type.

To write another type for C-more Micro, add its row to `TYPES`. `devtools/micro_bindings.py` prints the
settings of a type. If EA9 needs a setting that EA1-PGM does not have, `MicroType.values` can say so. If a
setting decides what a press does or when an object shows, find out first what its numbers mean in EA1-PGM.
`_UNPROVEN` is for a setting for which nobody knows it. If C-more Micro does not have the type, but objects of
another type can take its place, add its row to `IN_PARTS` instead, and write `StyledObject.parts` for it. A row
is not enough for two things:

- A setting that EA1-PGM needs and that no EA9 object has. `micro_record` must calculate it.
- A setting whose values in an array have other numbers in C-more Micro. `values` is only for a setting
  with one value. `MicroType.earlier` is for values at other positions of an array.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from ..live._editors import MICRO_LIMITS
from ..tags import Tag
from ._fonts import Font, FontName, cell, koyo_font
from ._number_formats import DATATYPE as _DATATYPE
from ._number_formats import number_format
from ._object import StyledObject, get_field, with_fields
from ._passwords import NO_PASSWORD, PasswordGroups
from ._records import ObjectRecord, Property
from ._schema import (
    LABEL,
    LANGUAGES,
    Alignment,
    Choice,
    Each,
    FillEffect,
    Frame,
    Justify,
    One,
    Rule,
    listed,
    single,
)
from ._values import cut, shown, word_list

MAX_TAG_NAME = MICRO_LIMITS.tag_name
MAX_STRING = MICRO_LIMITS.string
MAX_USED_TAGS = 2046
MAX_TITLE = 32
SCRIPT_ADDS = 100
"""What `write_script` adds to the number of each screen of an `.mgp` file, if all those numbers are free."""
# EA1-HELP.chm calls texts, pictures and shapes static objects, and all others dynamic objects. A 3
# inch panel holds only 32 dynamic objects.
MAX_STATIC, MAX_DYNAMIC = 255, 64

PANEL_TYPE_AT = 60
"""The byte of the first section that has the type of the panel."""
PANEL_TYPE = 20
"""The type of the panel of the blank projects, an EA3-T4CL in landscape."""
WRITTEN_TYPES = {(480, 272): PANEL_TYPE, (272, 480): 21, (320, 240): 16, (240, 320): 17}
"""The type of each panel that pycmore writes, by its width and height: an EA3-T4CL and an EA3-T6CL."""
_SIZES = {
    **dict.fromkeys((0, 1, 2, 3, 18, 19, 22), (128, 64)),
    **dict.fromkeys((4, 6, 8, 10, 16), (320, 240)),
    **dict.fromkeys((12, 14), (800, 600)),
    20: (480, 272),
}
# After each type for a panel in landscape comes the one for portrait, if the panel has both.
PANELS = _SIZES | {
    n + 1: (high, wide) for n, (wide, high) in _SIZES.items() if (wide, high) != (128, 64)
}
"""The width and the height of each type of panel, from HMIType.ini in the program folder."""

_COLOR = {12: "EA3-T8CL", 14: "EA3-T10CL", 16: "EA3-T6CL", 20: "EA3-T4CL"}
COLOR_PANELS = _COLOR | {n + 1: name for n, name in _COLOR.items()}
"""The name of each type of panel of the EA3 series that has colors, from the same file."""

# The left, top, right and bottom edge of the area inside the frame and the label, on the screen. EA1-PGM
# calculates them when it draws the object. If EA1-PGM has not drawn an object, it saves the object without
# them.
_EDGES = {0x3772, 0x3773, 0x3774, 0x3775}
# Of a picture with several states: the value of the tag for each picture, and the back effects.
_STATE_VALUES, _BACK_EFFECTS = 0xC2D1, 0xB2D8
_POINTS, _STORED_POINTS = (
    0x235C,
    0x335B,
)  # Of a trend: those in view, and those that the panel keeps.
# The settings that pycmore calculates.
_ORDER = 0x2778
"""The position of an object among those of the screen that an operator can press, from 1.

EA1-PGM calls it TabIndex. The help says that the arrow keys of a keypad bezel select the objects in this
order.
"""
_READTAG, _WRITETAG, _ROLLOVER = 0x306A, 0x306B, 0x1749
_TAGOPTION = 0x2676
# The tags of a recipe button, and their values.
_TAGS, _RECIPE_NUMBERS, _RECIPE_TEXTS, _RECIPE_TYPES = 0xB085, 0xD57C, 0xE57E, 0xA57D
_TEXT_VALUE = 7  # The number of a text in _RECIPE_TYPES.
RECIPE_ZEROS: Mapping[int, float] = {_RECIPE_NUMBERS: 0.0, _RECIPE_TYPES: 0}
"""The arrays of a `Recipe` from which both editors leave out this value."""
_BUTTON_COUNT = 0x2675
_MOST_BUTTONS = 16
# The text of a button that has none in the file, by the type and the ID of the texts. # is the number of the
# button. The EA9 editor and EA1-PGM leave these texts out of the file.
_BUTTON_TEXTS: Mapping[str, Mapping[int, str]] = {
    "RadioButton": {0xE2A3: "On #", 0xE2A8: "Off #"},
    "TriStateSwitch": {0xE29E: "Button #"},
}
# Where each value comes from, with 1 for another tag, and the numbers of these tags.
_RECIPE_SOURCES, _RECIPE_SOURCE_TAGS = 0xA57B, 0xB095

FUNCTION_KEYS = (0x276D, 0x2771, *range(0x2793, 0x27A1))
"""The settings with the function key that does the same as a press of the object, 1 for F1.

An object with several buttons has one for each button, in this order. In the simulator of an EA3-T6CL, the first
two pressed the up arrow and the down arrow of an `up_down` and of a `brightness`, and the first three pressed the
buttons 1 to 3 of both kinds of `selector`.
"""
_KEY_ACTIONS = 0xA76E
"""What each function key of a `Function` object does, from F1. Print.ini has the numbers."""
_ACTIONS = {1: "was a shift key", 2: "showed another screen"}
_ARROWS = {0x276D: "the up arrow", 0x2771: "the down arrow"}
_BUTTONS = {key: f"button {n}" for n, key in enumerate(FUNCTION_KEYS, 1)}


def function_keys(
    obj: StyledObject | ObjectRecord, *, screen: int | None = None, name: str = "this object"
) -> str:
    """Return a sentence for each function key of *obj*, or "" if it has none.

    The sentences name *screen*, the number of the old screen, and call the object *name*.
    """
    if isinstance(obj, ObjectRecord):
        kind, items = obj.type_name.removeprefix("Tx"), obj.properties
        style = next((item.value for item in items if item.id == _STYLE), None)
    else:
        kind, items = TYPES[type(obj).__name__].name, obj.extra
        style = getattr(obj, "object_style", None)
    parts: Mapping[int, str] = {}
    two = style == 1 or any(item.id == 0x2771 and item.value for item in items)
    if kind == "AdjustContrast" or (kind == "IncDecValue" and two):
        parts = _ARROWS
    elif kind in ("RadioButton", "TriStateSwitch"):
        parts = _BUTTONS
    at, found = "" if screen is None else f" of screen {screen}", list[str]()
    for item in dict.fromkeys(items):
        if item.id in FUNCTION_KEYS and item.value:
            what = f"{parts[item.id]} of {name}" if item.id in parts else name
            found.append(f"Function key F{item.value}{at} did the same as a press of {what}.")
        elif item.id == _KEY_ACTIONS and isinstance(item.value, tuple):
            found += [
                f"Function key F{n + 1}{at} {_ACTIONS.get(action, 'did something')}."
                for n, action in item.value
                if action
            ]
    return " ".join((*found, "pycmore does not write function keys.")) if found else ""


# Maps the number of a value in EA9 to its number in EA1-PGM, by the ID of the setting. For None, pycmore
# writes no property, and EA1-PGM uses its default. A value that is not here is refused.
_FRAME = 0x21FB
# EA1-PGM draws the effects Mixed1 to Mixed5a as an empty box or as a solid color.
_MIXED = {*range(112, 118), *range(128, 132)}
# The other effects with an "a" go to white in EA9. EA1-PGM and its simulator draw them as dark as the ones without
# an "a", and its dialog does not offer them.
_LIGHT = {int(effect): int(effect) & 0xFF for effect in sorted(FillEffect) if effect > 0xFF}
_EFFECTS = {
    int(effect): int(effect) for effect in sorted(FillEffect) if effect not in {*_MIXED, *_LIGHT}
}
_VALUES: Mapping[int, Mapping[int, int | None]] = {
    **dict.fromkeys((0x328D, 0x3292, 0x3297), _EFFECTS),
    # Print.ini in the program folder has the numbers of the frames: None is 0, Theme 1, Line 2, Button-1 3,
    # Button-2 4 and Button-3 5. Button-1 hardly looks raised, so Button-2 is "raised".
    _FRAME: {
        Frame.NONE: 0,
        Frame.DEFAULT: 1,
        Frame.SIMPLE: 2,
        Frame.THREE_D_1: 4,
        Frame.THREE_D_3: 5,
    },
    # The keypad. C-more Micro has only its own.
    0x36C9: {11401: None, 11404: None},
}
# The settings of a screen button that say where it goes. Without the first two, the third one decides.
_GOTOSCREEN, _SCREENNAME, _SCREENNUMBER = 0x26A4, 0x66A6, 0x36A5
# Print.ini calls the numbers Power Up Screen, Forward Screen, Previous Screen and Other Screen.
TARGETS: Mapping[object, str] = {
    0: "The button shows the power-up screen.",
    1: "The button goes forward in the screens that the operator has seen.",
    2: "The button goes back to the previous screen.",
}
"""What a screen button does for each value of GOTOSCREEN except `_BY_NUMBER`."""
_BY_NUMBER = Property(_GOTOSCREEN, 3)
# Bits 0 to 11 of the IDs, as in `Property.key`.
_TARGET_KEYS = {number & 0xFFF for number in (_GOTOSCREEN, _SCREENNAME, _SCREENNUMBER)}
# A button cannot have the frame None, so its numbers start at Theme.
_BUTTON_FRAME: Mapping[int, Mapping[int, int | None]] = {
    _FRAME: {Frame.DEFAULT: 0, Frame.SIMPLE: 1, Frame.THREE_D_1: 3, Frame.THREE_D_3: 4}
}
# Of the frames that C-more Micro does not have, these look most like 3D3 there, and the others like 3D1.
# They were chosen by eye.
_LIKE_DOUBLE = {Frame.AQUA, Frame.BLACK, Frame.GRAY_3, Frame.GRAY_4, Frame.GREEN}


@dataclass(frozen=True)
class Joined:
    """A setting of C-more Micro that does the job of several settings of EA9."""

    setting: int
    parts: tuple[int, ...]
    """The IDs of the settings of EA9. One that `MicroType.has` stays in the record too."""
    values: Mapping[tuple[int, int, int], int]
    """The number of `setting` for the values of `parts`. A part without a value counts as 0."""


@dataclass(frozen=True)
class MicroType:
    """An object type of C-more Micro."""

    name: str
    """The name of the type in an `.mgp` file, without ``Tx``."""
    settings: frozenset[int]
    """The IDs of its settings, as the DLL of the type lists them."""
    ignored: frozenset[int] = frozenset()
    """Those of `settings` that EA1-PGM does not use. It saves an object without them."""
    calculated: frozenset[int] = frozenset()
    """Those of `settings` that EA1-PGM saves with any value, because it does not use them.

    `StyledObject.fitted` can write them. A caller cannot set them, and `ea9_record` leaves them out.
    """
    static: bool = False
    """True for an object that EA1-PGM counts as static."""
    values: Mapping[int, Mapping[Any, int | None]] = field(default_factory=dict)
    """The values that differ in this type only. `_VALUES` has those of every type.

    If `has` is False for a setting, a value with None here means that C-more Micro does not need the
    setting. pycmore then writes nothing for it. Any other value of the setting is refused.
    """
    defaults: Mapping[int, Any] = field(default_factory=dict)
    """What `read_micro` puts in the field of a setting that a file does not have.

    It is what EA1-PGM means in that case. A group with a field `enabled` gets it only if that field is
    True. Any other field without a setting stays None, which stands for the default of the program.
    """
    limits: Mapping[int, int] = field(default_factory=dict)
    """The most characters of a text, if C-more 9.03 accepts longer ones."""
    earlier: Mapping[int, int] = field(default_factory=dict)
    """How many positions earlier each value of an array is in C-more Micro."""
    same_as: Mapping[int, int] = field(default_factory=dict)
    """The settings that C-more Micro does not use, each with the setting that it uses in its place.

    Both fields must have the same value. pycmore writes only the setting that C-more Micro uses, and
    `ea9_record` puts its value in both fields.
    """
    unused: Mapping[int, int] = field(default_factory=dict)
    """The settings that changed nothing in the simulator, each with the ID of the setting that turns it on.

    If that setting is on, `ea9_record` leaves them out and returns them, so `read_micro` has a note about each. If
    it is off, the field keeps the number, except for a setting that is in `calculated` too.
    """
    unused_with: Mapping[int, tuple[int, str]] = field(default_factory=dict)
    """For a setting of `unused`, the ID of another switch and the sentences that the note adds if it is on."""
    renamed: Mapping[int, int] = field(default_factory=dict)
    """The settings of EA9 that have another ID in C-more Micro, each with that ID."""
    joined: Joined | None = None
    zeros: Mapping[int, float] = field(default_factory=dict)
    """The arrays from which EA1-PGM leaves out this value, with one position for each of `_TAGS`."""
    firsts: Mapping[int, Any] = field(default_factory=dict)
    """The arrays of an object with pictures from which EA1-PGM leaves out this value at position 0 only."""
    usual: Mapping[int, Any] = field(default_factory=dict)
    """The arrays that EA1-PGM saves with this value for each picture. `ea9_record` leaves such an array out."""
    replaced: Mapping[int, int] = field(default_factory=dict)
    """The settings whose 0 does the same as this value, which pycmore writes. EA1-PGM leaves out the 0."""
    advice: Mapping[int, str] = field(default_factory=dict)
    """What to do instead, for a value that `values` does not have."""
    koyo: frozenset[int] = frozenset()
    """The fonts that must be a KOYO font. In any other font, the simulator of an EA3-T4CL showed nothing."""
    needs: tuple[int, object, str] | None = None
    """The ID of a setting, the only value that pycmore accepts for it, and the error for any other value."""
    apart: frozenset[int] = frozenset()
    """The settings of EA9 for which `StyledObject.parts` adds another object, such as a text for a label.

    A caller of `pycmore.screens` can set them. `write_micro` refuses an object that has one of them, unless it
    is False.
    """
    unusual_defaults: Mapping[int, float | None] = field(default_factory=dict)
    """The defaults of EA1-PGM that differ from those of the other types.

    `move_screens` has the usual ones. `ea9_record` does not use these.
    """

    def has(self, key: int) -> bool:
        """Return True if objects of this type can have the setting *key*."""
        return key in self.settings and key not in self.ignored

    def accepts(self, key: int) -> bool:
        """Return True if a caller can set the setting *key* of this type."""
        if self.joined is not None and key in (self.joined.setting, *self.joined.parts):
            return key != self.joined.setting
        if key in self.apart:
            return True
        return self.has(key) and not (
            key in self.calculated or key in self.unused or key in _UNPROVEN
        )


# The settings of the types, as EA1-PGM 4.51 lists them. tests/test_micro_settings.py compares them
# with its DLLs.
_COMMON = {0x307D, 0x61F6, 0x61F7, 0x21FB, 0x11FC, 0x13E9, 0x23EB, 0x53EC, 0x2778, 0x1779}
_BOXED = _COMMON | {0x30EE, 0x30EF, 0x3132, 0x1259, 0x625A, 0x225C, 0x225D, *_EDGES}
_ON_OFF = {
    *(0x3065, 0x2674),
    *(0x30DB, 0x30DC, 0x312E, 0x6290, 0x1291, 0x3292, 0x2294),
    *(0x30DD, 0x30DE, 0x312F, 0x6295, 0x1296, 0x3297, 0x2299),
}
_DELAYS = {0x13B9, 0x23BA, 0x13BB, 0x23BC}
# That a text blinks, or the color behind it: of an object with one text, for ON and for OFF. EA1-PGM hides the
# check boxes for them in its dialogs, but it keeps the values of a file.
_BLINKING = {0x128C, 0x128E, 0x1291, 0x1293, 0x1296, 0x1298}
STILL = "Nothing blinks in the simulator of C-more Micro. Leave it out."
_TRANSPARENT = 0x16A9
# Settings that EA1-PGM saves, but pycmore refuses because nobody knows what a panel does with them.
_UNPROVEN: Mapping[int, str] = {
    **dict.fromkeys(
        _DELAYS,
        "EA1-PGM does not show this delay in its dialog, and its help does not name it. So nobody knows "
        "what a C-more Micro does with it.",
    ),
    _TRANSPARENT: "No test has shown what a C-more Micro does with it.",
}
_NUMBER = {
    *(
        0x3065,
        0x306D,
        0x30D9,
        0x30DA,
        0x312D,
        0x128C,
        0x328D,
        0x1385,
        0x5386,
        0x5387,
        0x5388,
        0x5389,
    ),
    *(0x267D, 0x1682, 0x2683, 0x2684, 0x2685, 0x16E9, 0x66EA, 0x66EB, 0x177E),
}
# The total digits. EA1-PGM 4.51 leaves out a 3 when it saves a numeric entry or a numeric display.
_DIGITS = {0x2684: 3}
# The scaling of a number and of a bar, each setting with the switch. The dialogs of EA1-PGM for a number do not
# have it, and in the simulator of an EA3-T4CL it changed nothing. EA1-PGM can still save numbers for it, with the
# switch off.
_SCALING = dict.fromkeys((0x1385, *range(0x5386, 0x538A)), 0x1385)
_NO_SCALING = "It shows the number in the tag. Scale the number in the PLC. If only the point is wrong, pass decimals=."
_SCALED_LIMITS = "The limits of the entry count for the number in the tag. If they were meant for the scaled number, change them."
# The switch and the display tag of a numeric entry. The dialog of EA1-PGM has one tag, "Data Entry Tag & Data
# Display Tag". In the simulator of an EA3-T4CL, the entry showed the tag that it writes, with the switch on and off.
_DISPLAY_TAG = {0x1681: 0x1681, 0x306C: 0x1681}
_NO_DISPLAY_TAG = "The entry shows the tag that it writes. Add a numeric_display with the other tag next to the entry."
_TEXT = {0x30D9, 0x30DA, 0x312D, 0x628B, 0x328D, 0x228F}
# The text of a tag. 0x277A and 0x177E are for a text that scrolls.
_STRING = (_BOXED | _TEXT) - {0x628B} | {0x3075, 0x128C, 0x128E, 0x16AC, 0x277A, 0x177E}
_SHAPE = (_COMMON - {0x21FB, 0x11FC}) | {0x2452, 0x26B6, 0x26B8, 0x30D6, 0x36B9}
_AREA = _SHAPE | {0x30D7, 0x30D8, 0x36BA, 0x36BB, 0x36BC}
# C-more 9.03 needs EXTENSION for the condition of a shape or a text. EA1-PGM has no such setting for a
# shape, and it saves a text without it.
_NO_EXTENSION: Mapping[int, Mapping[int, int | None]] = {0x11FA: {True: None}}
_ANGLE = 0x36B9
# The color and the fill effect of a shape while its bit is off. EA1-PGM has no bit for a rectangle or a
# circle. In the samples, many of these numbers are not colors or effects at all.
_OFF_LOOK = frozenset({0x30D8, 0x36BC})
# EA1-PGM draws every edge of a rectangle and of a circle as a solid line, and it does not turn them.
_SHAPE_VALUES = {**_NO_EXTENSION, 0x26B6: {0: 0}, _ANGLE: {0: None}}

_STYLE = 0x2674
_MOVEMENT, _START, _SWEEP = 0x2698, 0x3360, 0x3361
# The start angle and the sweep of each style of a gauge in EA1-PGM, for a needle that moves clockwise.
_ARCS = ((270, 180), (90, 180), (180, 180), (0, 180), (315, 90), (135, 90), (225, 90), (45, 90))
# The needle that moves counter-clockwise starts at the other end of the same arc.
_ARC_STYLES = {(start, sweep, 0): n for n, (start, sweep) in enumerate(_ARCS)} | {
    ((start + sweep) % 360, sweep, 1): n for n, (start, sweep) in enumerate(_ARCS)
}
SCALE_FONT = Font("KOYO6x8LO", 6)
"""The font of the numbers next to the divisions of a bar and of a gauge. Nothing can change it."""
# Without the digits, `decimals=` counts only for the limits in the tag and for the divisions.
_UNUSED_POINT: Mapping[int, int | None] = dict.fromkeys(range(16))
# In the simulator of an EA3-T4CL, a start in the middle, scaling and blinking changed nothing.
_BAR_UNUSED = {
    **dict.fromkeys((0x1359, 0x535A), 0x1359),
    **_SCALING,
    **{0x16AD: 0x16AD, 0x16AF: 0x16AF},
}
# The tag of each band, with its source. In the simulator, the band began at the number of its value.
_BAND_TAGS = {0x3077: 0x2322, 0x3078: 0x2325, 0x3079: 0x2328, 0x307A: 0x232B}
# The names of the lines, their switch and two buttons of a trend. They changed nothing in the simulator of an
# EA3-T4CL.
_TREND_UNUSED = {0xE69B: 0x169C, 0x169C: 0x169C, 0x1303: 0x1303, 0x1304: 0x1304}
# The switches of what only an EA9 panel adds to a trend: the names and their check boxes, the times, the buttons,
# and the tags that stop the recording and clear it.
_TREND_SWITCHES = (0x169C, 0x11FA, 0x1765, 0x14BD, 0x14BE, 0x1303, 0x1304, 0x14B1, 0x14B2)
_NO_DIGITS = "It shows no digits there. Leave it out, or set it to False. A numeric_display can show the number."
_NO_TAG = (
    "A band starts at a fixed number there. Set its value, and leave out its source and its tag."
)

# The settings of the two pictures of an object. EA1-PGM calculates the size of the picture for on in the object
# (0x42C9), and that of the picture for off (0x42D0).
_PICTURE_SIZES = frozenset({0x42C9, 0x42D0})
_TWO_PICTURES = {
    *(0x6192, 0x12C4, 0x12C5, 0x22C6, 0x30E0, 0x32C7, 0x12C8, 0x473C, 0x42C9, 0x374E, 0x374F),
    *(0x6193, 0x12CB, 0x12CC, 0x22CD, 0x30E1, 0x32CE, 0x12CF, 0x473D, 0x42D0, 0x374A, 0x374B),
}
_PICTURE_NUMBERS = 0xE194
_PICTURE_ARRAYS = {_PICTURE_NUMBERS, 0x92D3, 0x92D4, 0x92D5, 0xA2D6, 0xB118, 0xB2D8, 0x92D9}
_WHITE = 0xFFFFFF
# A picture in EA1-PGM is stretched in its own shape, white is clear in it, and it has no back color. C-more 9.03
# does the reverse without these settings.
_ONE_PICTURE_DEFAULTS = {
    **{key: ((0, True),) for key in (0x92D4, 0x92D5, 0x92D9)},
    **{0xB118: ((0, 255),), 0x473C: _WHITE},
}
_TWO_PICTURES_DEFAULTS = {
    **dict.fromkeys((0x12C4, 0x12C5, 0x12C8, 0x12CB, 0x12CC, 0x12CF), True),
    **{0x30E0: 255, 0x30E1: 255, 0x473C: _WHITE, 0x473D: _WHITE},
}
# The look of the buttons of a list that is always open, and how it places them.
_OPEN_LIST = frozenset(
    {0x30DB, 0x30DC, 0x312E, 0x1291, 0x3292, 0x1293, 0x2294, 0x30DD, 0x30DE, 0x1296, 0x3297, 0x1298}
    | {_STYLE, 0x2735, 0x2736, 0x2737, 0x1739, 0x173A}
)
_NO_OPEN_LIST = (
    "C-more Micro has no list with a button for each screen. Use a row with a screen_button for each screen. Or "
    'pass settings={"object_type": "popup", "content.text": "Screens"} for one button that opens the list.'
)
_TURN_THE_FILE = "Turn the picture in its file."

TYPES: Mapping[str, MicroType] = {
    "PushButton": MicroType(
        "PushButton",
        frozenset(_BOXED | _ON_OFF | _DELAYS | {0x2673, 0x276D}),
        values=_BUTTON_FRAME,
    ),
    # Nobody has tried a longer text in EA1-PGM.
    "IndicatorLight": MicroType(
        "IndicatorLight", frozenset(_BOXED | _ON_OFF), limits={0x6290: 40, 0x6295: 40}
    ),
    "GraphicIndicatorLight": MicroType(
        "GraphicIndicatorLight",
        frozenset(
            (_BOXED - _EDGES)
            | (_ON_OFF - {0x30DC, 0x3292, 0x2294, 0x30DE, 0x3297, 0x2299})
            | _DELAYS
            | {0x307B, 0x30C9, 0x11FA, 0x325B, 0x13B7, 0x23B8, 0x23BD, 0x63BE}
            | {0x141B, 0x141C, 0x241D, 0x2673}
        ),
        # The fill effect of the label changed nothing in the simulator of an EA3-T4CL.
        ignored=frozenset({0x325B}),
        # These changed nothing there either: the texts, their colors, fonts and blinking, the back color, and
        # EXTENSION, which EA1-PGM turns on in each object that it makes.
        calculated=frozenset(
            {0x30DB, 0x312E, 0x6290, 0x1291, 0x30DD, 0x312F, 0x6295, 0x1296, 0x30C9, 0x11FA}
        ),
        defaults={_FRAME: Frame.NONE, _STYLE: 0},
        unusual_defaults={_FRAME: Frame.NONE},
    ),
    "IndicatorButton": MicroType(
        "IndicatorButton",
        frozenset(_BOXED | (_ON_OFF - {0x3065}) | _DELAYS | {0x3066, 0x3067, 0x2673, 0x276D}),
        values=_BUTTON_FRAME,
    ),
    "IncDecValue": MicroType(
        "IncDecValue",
        frozenset(
            (_BOXED | _TEXT)
            | {_READTAG, _WRITETAG, 0x325B, 0x128C, 0x128E, 0x1353, 0x5354, 0x5355}
            | {0x2674, _DATATYPE, 0x267E, 0x567F, 0x5680, 0x276D, 0x2771}
        ),
        # In the simulator of an EA3-T4CL, the number stopped at both ends of the six integer types.
        values={_ROLLOVER: {False: None}},
        advice={
            _ROLLOVER: "The number stops at its lowest and at its highest value. Leave it out."
        },
        # The dialog shows only READTAG. In the simulator, a press changed that tag, also if WRITETAG was
        # another one.
        same_as={_WRITETAG: _READTAG},
        defaults={
            # There is no default for the data type. In the simulator, an object without one added to and
            # subtracted from all seven types of number like one with the type of its tag.
            _ROLLOVER: False,
            0x567F: 1.0,  # The number that a press adds, and the one that it subtracts.
            0x5680: 1.0,
            0x5354: 0.0,  # The lowest number that the buttons can set.
        },
    ),
    "RadioButton": MicroType(
        "RadioButton",
        frozenset(
            _BOXED
            | (_ON_OFF - {0x3065, 0x6290, 0x6295})
            | {0xB08D, 0x30C9, 0x325B, 0x1293, 0x1298, 0xE2A3, 0xE2A8, 0x2675, _TAGOPTION, 0x3686}
            | {0x276D, 0x2771, *range(0x2793, 0x27A1)}
        ),
        # The dialog does not show the choice "Set by Discrete Tags". In the simulator of an EA3-T4CL, a press
        # on such a button changed no tag, or ended the simulator.
        values={_TAGOPTION: {1: 1}},
        advice={
            _TAGOPTION: "In its simulator, no button with a Discrete tag of its own worked. Pass one tag that "
            "holds an integer, or two Discrete tags and off=."
        },
        defaults={0x2675: 2},  # The number of buttons.
        unusual_defaults={0x30DE: 16},
    ),
    "TriStateSwitch": MicroType(
        "TriStateSwitch",
        frozenset(
            _BOXED
            | {0xB08D, 0xE29E, 0x2674, 0x312D, 0x228F, 0x325B, 0x276D, 0x2771, 0x2793}
            | {0x30DB, 0x30DC, 0x1291, 0x3292, 0x1293, 0x30DD, 0x30DE, 0x1296, 0x3297, 0x1298}
        ),
        # In C-more 9.03, the tags are at the positions 1 and 2, because the first button has none. With
        # them there, the simulator of an EA3-T4CL ended at a press. At 0 and 1, each press was right.
        earlier={0xB08D: 1},
    ),
    "NumericEntry": MicroType(
        "NumericEntry",
        frozenset(
            _BOXED
            | _NUMBER
            | _DELAYS
            | {0x306C, 0x325B, 0x1353, 0x5354, 0x5355, 0x2674, 0x1681, 0x36C9, 0x276D}
        ),
        ignored=frozenset({0x325B}),  # The fill effect of the label.
        # Only the style with a keypad. The other one uses the function keys of the panel there. In EA9, it is
        # for another input device.
        values={0x2674: {0: 0}},
        defaults={
            **_DIGITS,
            0x5354: 0.0,  # The lowest number that an operator can enter.
            0x36C9: 11401,  # The keypad. It is the default of the field too.
        },
        unused=_SCALING | _DISPLAY_TAG,
        unused_with={0x1385: (0x1353, _SCALED_LIMITS)},
        advice={0x1385: _NO_SCALING, 0x1681: _NO_DISPLAY_TAG},
    ),
    "NumericDisplay": MicroType(
        "NumericDisplay",
        frozenset(_BOXED | _NUMBER),
        defaults=_DIGITS,
        unused=_SCALING,
        advice={0x1385: _NO_SCALING},
    ),
    "ChangeScreen": MicroType(
        "ScreenChangePushButton",
        frozenset(_BOXED | _TEXT | {0x128C, 0x2674, 0x26A4, 0x36A5, 0x66A6, 0x276D}),
        values=_BUTTON_FRAME,
        defaults={_SCREENNUMBER: 1},
    ),
    "ScreenSelector": MicroType(
        "ScreenSelector",
        frozenset(
            _BOXED
            | _TEXT
            | {0x11F9, 0x325B, 0x128C, 0x128E, 0x276D, 0x176C, 0x1730, 0xB731}
            | {0x2733, 0x2734, 0x2738}
            | _OPEN_LIST
        ),
        # Its dialog has no such list. In the simulator of an EA3-T4CL, the list was black, without its texts.
        needs=(0x2733, 1, _NO_OPEN_LIST),
        calculated=_OPEN_LIST,
        # Without a text, the simulator showed this one.
        defaults={0x1730: True, 0x2733: 1, 0x2734: 2, 0x628B: "\t".join(["Screen Selector"] * 9)},
        unusual_defaults={_FRAME: Frame.NONE},
    ),
    "AdjustContrast": MicroType(
        "AdjustContrast",
        frozenset((_COMMON - {_FRAME, 0x11FC}) | _EDGES | {0x30D9, 0x30DA, 0x312D, 0x276D, 0x2771}),
        # The text for the label can have only the effects of EA1-PGM.
        values={_FRAME: {Frame.NONE: None}, 0x325B: _EFFECTS},
        defaults={_FRAME: Frame.NONE},
        koyo=frozenset({0x312D}),
        apart=frozenset(prop.id for prop in LABEL),
    ),
    "BarMeter": MicroType(
        "BarGraph",
        frozenset(
            (_BOXED - {_FRAME, 0x11FC})
            | {0x3065, 0x309B, 0x30C9, 0x30CD, 0x30D0, 0x30D1, 0x30D6, *range(0x30EA, 0x30EE)}
            | {0x1353, 0x5354, 0x5355, 0x1359, 0x535A, 0x1385, *range(0x5386, 0x538A), _STYLE}
            | {0x1693, 0x16AD, 0x16AF, 0x16F6, *range(0x26F7, 0x26FA), 0x26FE}
            | {0x277F, 0x2780, 0x1781, 0x5782, 0x1783, 0x1784, 0x2791}
        ),
        # The range always counts, with and without its switch.
        calculated=frozenset({0x1353, *_BAR_UNUSED}),
        unused=_BAR_UNUSED,
        values={
            _STYLE: {n: n for n in range(4)},
            _FRAME: {Frame.NONE: None},
            0x30C9: {n: n for n in range(128)},
            0x16FA: {False: None},
            0x26FB: {Justify.LEADING_SPACES: None},
            0x2685: _UNUSED_POINT,
            0x3134: {SCALE_FONT: None},
        },
        advice={
            _STYLE: "It has no ring. Use up, down, right or left.",
            0x30C9: "A bar without a fill is black there. Pass a color.",
            0x16FA: _NO_DIGITS,
        },
        renamed={0x30D1: 0x30EB, 0x30D0: 0x30EA},
        defaults={
            _FRAME: Frame.NONE,
            _STYLE: 0,
            0x16FA: False,
            **{0x16F6: True, 0x1693: True},  # The scale and its numbers.
            0x26F7: 2,  # The large divisions and the small ones.
            0x26F8: 2,
            0x5354: 0.0,
            0x5355: 9999.0,
            **{0x1781: False, 0x2791: 0, 0x5782: 0.0, 0x1783: False},  # The target line.
        },
        unusual_defaults={
            **{0x30C9: 15, 0x30D1: 50, 0x30D0: 15, 0x5355: 9999.0},
            **{0x30D6: 0, 0x30EC: 24, 0x30ED: 15},
        },
    ),
    "AnalogMeter": MicroType(
        "AnalogMeter",
        frozenset(
            (_BOXED - {*_EDGES, _ORDER, 0x1779})
            | {0x3065, *range(0x3077, 0x307B), 0x30C9, 0x30CD, 0x30CE, *range(0x30E9, 0x30EE)}
            | {0x1321, 0x2322, 0x5323, 0x1324, 0x2325, 0x5326}
            | {0x1327, 0x2328, 0x5329, 0x132A, 0x232B, 0x532C}
            | {0x5354, 0x5355, 0x23EA, _STYLE, 0x3686, 0x168F, 0x3691, 0x3692, 0x1693, 0x3694}
            | {_MOVEMENT, 0x377B, 0x377C, 0x377D, 0x177E}
        ),
        # The last three are the center and the radius, which EA1-PGM calculates.
        calculated=frozenset({*_BAND_TAGS, 0x377B, 0x377C, 0x377D}),
        unused=_BAND_TAGS,
        values={
            0x30C9: {n: n for n in range(128)},
            0x2362: {0: None},
            0x1695: {False: None},
            0x2683: {Justify.LEADING_SPACES: None},
            0x2685: _UNUSED_POINT,
            0x3134: {SCALE_FONT: None},
            # In the simulator of an EA3-T4CL, a band with a tag began at the number of its value.
            **dict.fromkeys((0x2322, 0x2325, 0x2328, 0x232B), {0: 0}),
        },
        advice={
            **dict.fromkeys((0x2322, 0x2325, 0x2328, 0x232B), _NO_TAG),
            _STYLE: "Its look follows its arc. Pass start_angle and sweep in settings=, such as 90 and 180.",
            0x30C9: "A gauge without a fill is black there. Pass a color.",
            0x2362: "Its needle is a thin line. Leave it out.",
            0x1695: _NO_DIGITS,
        },
        joined=Joined(_STYLE, (_START, _SWEEP, _MOVEMENT), _ARC_STYLES),
        defaults={
            0x2362: 0,
            0x1695: False,
            **{0x168F: True, 0x1693: True, 0x3691: 5, 0x3692: 3},
            0x5354: 0.0,
            0x5355: 100.0,
            # The bands, which show if the file does not say it, and where they start or end.
            **dict.fromkeys((0x1321, 0x1324, 0x1327, 0x132A), True),
            **{0x5323: 20.0, 0x5326: 40.0, 0x5329: 60.0, 0x532C: 80.0},
            # They start at a fixed number.
            **dict.fromkeys((0x2322, 0x2325, 0x2328, 0x232B), 0),
        },
        unusual_defaults={
            **{0x30C9: 15, 0x30E9: 15, 0x5355: 100.0},
            **{0x30EA: 50, 0x30EB: 24, 0x30EC: 33, 0x30ED: 16},
        },
    ),
    "LineTrendGraph": MicroType(
        "LineGraph",
        frozenset(
            (_BOXED - {_FRAME, 0x11FC, _ORDER, 0x1779})
            | {0x3073, 0x3078, 0x3079, 0xB08D, 0x30C9, 0xB0CF, 0x30E6, 0x30E7, 0x30E8, 0x325B}
            | {0x1353, 0x5354, 0x5355, 0x335B, 0x235C, 0x235D, 0x3686, 0x3694, _DATATYPE, 0x177E}
            | {0x12F5, 0x32F6, 0x32F7, *range(0x12F8, 0x12FB), 0x62FB}
            | {0x12FC, 0x32FD, 0x32FE, *range(0x12FF, 0x1302), 0x6302, 0x1303, 0x1304}
            | {0xA699, 0xA69A, 0xE69B, 0x169C, 0x269D, 0x369E, 0x269F, 0x26A0}
        ),
        # In the simulator of an EA3-T4CL, none of these changed the graph. `micro_record` writes the stored points
        # (0x335B). Its dialog hides the number of readings for an average (0x235D).
        calculated=frozenset({0x335B, 0x235D, 0xA699, 0xA69A, *_TREND_UNUSED}),
        unused=_TREND_UNUSED,
        apart=frozenset({0xE69B, 0x169C, 0x3133}),  # The names of the lines and their font.
        values={
            _FRAME: {Frame.NONE: None},
            **dict.fromkeys((0x3686, 0x325B), _EFFECTS),
            0x235C: {n: n for n in range(4, 25)},
            0x3133: {
                SCALE_FONT: None
            },  # The theme can have another one, for the names of the lines.
            **dict.fromkeys(_TREND_SWITCHES, {False: None}),
            **dict.fromkeys((0x2766, 0x268E), dict.fromkeys(range(4))),  # How it writes a time.
        },
        advice={
            0x235C: "Its graph has 4 to 24 points.",
            0x335B: "It keeps no points for later. Set it to None.",
            0x1765: "Its graph shows no times. Leave it out.",
            0x3133: "The numbers of its scale always have the font KOYO6x8LO there. Leave it out.",
            **dict.fromkeys(
                (0x14BD, 0x14BE, 0x1303, 0x1304),
                "Its graph has no buttons. Leave it out, or set it to False.",
            ),
            **dict.fromkeys(
                (0xA699, 0xA69A),
                "Each line is thin and solid there. Leave it out. line_colors can tell the lines apart.",
            ),
            0x30FC: "The chart fills the whole object there. Set chart_color.",
            **dict.fromkeys(
                (0x3126, 0x3127),
                "The grid and the numbers have the color of the axes there. Set axis_color.",
            ),
        },
        defaults={
            _FRAME: Frame.NONE,
            **dict.fromkeys(_TREND_SWITCHES, False),
            **{0x269D: 0, 0x369E: 60, 0x269F: 0, 0x235C: 10, 0x5354: 0.0, 0x5355: 100.0},
            # The divisions. Without small ones, a large one has 1 part.
            **{0x32F6: 9, 0x32F7: 1, 0x32FD: 2, 0x32FE: 2},
            **dict.fromkeys((0x12F5, *range(0x12F8, 0x12FB)), True),
            **dict.fromkeys((0x12FC, *range(0x12FF, 0x1302)), True),
        },
        unusual_defaults={0x30C9: 15, 0x5355: 100.0},
    ),
    "LookupText": MicroType(
        "LookupText",
        # The look of the text, the back color and the scroll text of C-more Micro have no field.
        frozenset(_BOXED | {0x3065, 0x30DA, 0x328D, 0x128E, 0x228F, 0x277A, 0x177E}),
    ),
    "TextEntry": MicroType(
        "TextEntry",
        frozenset(_STRING | {0x325B, 0x141B, 0x141C, 0x241D, 0x2674, 0x36C9, 0x276D}),
        ignored=frozenset({0x325B}),  # The fill effect of the label.
        # The same style and keypad as for a numeric entry. 11005 and 11405 are the keypads for a text in EA9.
        values={0x2674: {0: 0}, 0x36C9: {11405: None, 11005: None}},
        defaults={0x36C9: 11405},
        koyo=frozenset({0x312D}),
    ),
    "DynamicText": MicroType(
        "DynamicText",
        frozenset(_STRING | {0x3074, 0x26A0, 0x26AA, 0x56AB}),  # The last four are the trigger.
        koyo=frozenset({0x312D}),
    ),
    "Recipe": MicroType(
        "RecipeButton",
        frozenset(
            (_BOXED | _TEXT)
            | {_TAGS, _RECIPE_NUMBERS, _RECIPE_TEXTS, _RECIPE_TYPES}
            | {_RECIPE_SOURCES, _RECIPE_SOURCE_TAGS, 0x128C, 0x2674, 0x2678, 0x276D}
        ),
        values=_BUTTON_FRAME,
        # In the simulator of an EA3-T4CL, a press wrote 0 to a tag without a number.
        zeros=RECIPE_ZEROS,
    ),
    "StaticBitmap": MicroType(
        "StaticBitmap",
        frozenset(
            (_COMMON - {0x21FB, 0x11FC})
            | _PICTURE_ARRAYS
            | {0x11FA, 0x145A, 0x473C, 0x374A, 0x374B, 0x1792}
        ),
        static=True,
        values={_ANGLE: {0: None}},
        defaults=_ONE_PICTURE_DEFAULTS,
        unusual_defaults={0xB2D8: None},
        advice={_ANGLE: _TURN_THE_FILE},
    ),
    "DynamicBitmap": MicroType(
        "DynamicBitmap",
        frozenset((_BOXED - _EDGES) | _TWO_PICTURES | {0x3065, 0x12C3, 0x12CA, 0x1792}),
        calculated=_PICTURE_SIZES,
        defaults=_TWO_PICTURES_DEFAULTS,
    ),
    "BitmapButton": MicroType(
        "BitmapButton",
        frozenset(
            (_BOXED - _EDGES) | _TWO_PICTURES | _DELAYS | {0x3066, 0x3067, 0x2673, 0x276D, 0x1792}
        ),
        calculated=_PICTURE_SIZES,
        defaults=_TWO_PICTURES_DEFAULTS,
    ),
    "MultiStateBitmap": MicroType(
        "MultiStateBitmap",
        frozenset(
            (_BOXED | _PICTURE_ARRAYS)
            | {0x3065, 0x325B, 0x26A1, 0x26A2, 0x26A3, 0x32DC, 0xC2D1, 0xC2DA, 0xC2DD, 0xE2DB}
            | {0xB74C, 0xB74D, 0x1792}
        ),
        # The dialog of EA1-PGM saves the size of the object in 0xB74C and 0xB74D. EA1-PGM changes both to 0 when it
        # opens the project and saves it again. `micro_record` writes the back effects (0xB2D8).
        calculated=frozenset({0xC2DD, 0xB2D8, 0xB74C, 0xB74D}),
        firsts={0xC2D1: 0, 0x92D4: False, 0x92D5: False, 0x92D9: True, 0xC2DA: _WHITE},
        defaults={0x26A1: 0},
        unusual_defaults={_FRAME: Frame.NONE},
        usual={0xA2D6: Alignment.CENTER, 0xE2DB: ""},
        # This is Bit Number in the dialog. The file then has the number of the tag for each bit, such as 4 for bit 2.
        # In the simulator, the picture showed while the tag had exactly that number, as with Image Number.
        replaced={0x26A2: 1},
    ),
    "StaticText": MicroType(
        "StaticText",
        frozenset(_COMMON | _TEXT | {0x11FA, _TRANSPARENT}),
        ignored=frozenset({0x11FA}),
        static=True,
        values=_NO_EXTENSION,
    ),
    "Rectangle": MicroType(
        "Rectangle",
        frozenset(_AREA | {0x2674, 0x26BD, 0x3076, 0x56C1}),
        ignored=frozenset({0x3076, _ANGLE}),  # The tag of a bit, and the angle.
        calculated=_OFF_LOOK,
        static=True,
        values=_SHAPE_VALUES,
    ),
    "Circle": MicroType(
        "Circle",
        frozenset(_AREA | {0x1453}),
        ignored=frozenset({_ANGLE}),
        calculated=_OFF_LOOK,
        static=True,
        values=_SHAPE_VALUES,
    ),
    "Line": MicroType(
        "Line",
        frozenset(_SHAPE | {0x16B7, 0x2674}),
        static=True,
        # A FILL of False says that the line has its own color and not that of a bit. In C-more Micro, a
        # line has no bit.
        values={**_NO_EXTENSION, 0x36BA: {False: None}},
    ),
}
"""The types of C-more Micro, by the name of the EA9 type."""

_NO_BLINKING = "A text cannot blink there. Leave it out."
IN_PARTS: Mapping[str, MicroType] = {
    "MultiStateIndicator": MicroType(
        "StaticText",
        frozenset(),
        values={
            0x26A1: {1: None},
            **dict.fromkeys((0xB2A0, 0x325B), _EFFECTS),
            **dict.fromkeys((0x929F, 0x92A1), {False: None}),
        },
        advice={
            0x26A1: "For a number without a text, only the label can show. Leave it out, and add a text to states= "
            "for each number.",
            0x929F: _NO_BLINKING,
            0x92A1: _NO_BLINKING,
            0x11FE: "Leave it out.",
        },
    ),
}
"""The types that C-more Micro does not have, and that `StyledObject.parts` builds there from objects of another type.

`MicroType.name` is that type. A function of `pycmore.screens` can add such an object, and `write_micro` refuses one
that nobody split into its parts. A row has only the settings that the parts cannot have with every value. A caller
can set every other one. For an array, `MicroType.values` has the values that each of its items can have.
"""


@dataclass(frozen=True)
class Refusal:
    """Something that an object has and C-more Micro does not.

    `path` is None if the caller must remove the whole object.
    """

    path: str | None
    value: object
    reason: str

    def __str__(self) -> str:
        if self.path is None:
            return self.reason
        return f"{self.path} is {cut(shown(self.value))}. {self.reason}"


def _values(kind: MicroType, key: int, rule: Rule | None = None) -> Mapping[int, int | None] | None:
    """Return the values that C-more Micro has for the setting *key*, or None if it has all of them.

    *rule* is the rule of the field. Every fill effect has the same values, so no type needs a row for one.
    """
    if rule is not None and is_effect(rule):
        return _EFFECTS
    return kind.values.get(key) or _VALUES.get(key)


def is_effect(rule: Rule) -> bool:
    """Return True if *rule* is that of a fill effect, or of a tuple of them."""
    each = single(rule)
    return isinstance(each, Choice) and each.enum is FillEffect


def _dark(effect: int) -> int:
    """Return the fill effect that C-more Micro draws for *effect*."""
    return FillEffect(_LIGHT[effect]) if effect in _LIGHT else effect


def blinks(obj: StyledObject) -> dict[str, Any]:
    """Return the settings of *obj* that let a text or its background blink, by path.

    `read_micro` keeps them, and nothing blinks on a C-more Micro.
    """
    return {
        prop.path: value
        for prop in obj.SETTINGS
        if prop.id in _BLINKING and (value := get_field(obj, prop.path))
    }


def _named(type_name: str, article: str = "a") -> str:
    """Return *type_name* after *article*, which is ``a`` or ``A``."""
    return f"{article}{'n' if type_name[0] in 'AEIOU' else ''} {type_name}"


def nearest_frame(frame: Frame, cls: type[StyledObject] | None = None) -> Frame:
    """Return *frame* if C-more Micro has it, or the frame there that looks most like it.

    With *cls*, return a frame that an object of that type can have. A button cannot have the frame None.
    """
    kind = None if cls is None else TYPES.get(cls.__name__)
    if frame == Frame.NONE and kind is not None and kind.values is _BUTTON_FRAME:
        return Frame.SIMPLE
    if frame in _VALUES[_FRAME]:
        return frame
    return Frame.THREE_D_3 if frame in _LIKE_DOUBLE else Frame.THREE_D_1


def with_micro_look(obj: StyledObject, before: StyledObject) -> StyledObject:
    """Return *obj* with a look that C-more Micro can show.

    *obj* is *before* with the look of a theme. A setting that C-more Micro does not have for the type gets the
    value of *before* back. A font that does not show there becomes a KOYO font.
    """
    if (kind := TYPES.get(type(obj).__name__)) is None:
        return obj
    fields: dict[str, Any] = {}
    for prop in obj.SETTINGS:
        if prop.id in kind.calculated or not (kind.has(prop.id) or prop.id in kind.apart):
            fields[prop.path] = get_field(before, prop.path)
        elif prop.id in kind.koyo:
            fields[prop.path] = visible_font(type(obj), prop.path, get_field(obj, prop.path))
    return with_fields(obj, fields)


def visible_font(cls: type[StyledObject], path: str, value: Any) -> Any:
    """Return *value*, for the field at *path* of a *cls*. A font that would not show there becomes a KOYO font."""
    kind = TYPES.get(cls.__name__)
    if kind is None or not isinstance(value, Font):
        return value
    only_koyo = any(prop.path == path and prop.id in kind.koyo for prop in cls.SETTINGS)
    return koyo_font(value) if only_koyo else value


_LACKS = "{} does not have this setting in C-more Micro."
_APART = "Leave it out, and add a StaticText."


def missing(cls: type[StyledObject], path: str) -> str | None:
    """Return why a caller cannot set the field at *path* of a *cls* for C-more Micro, or None.

    `refusals` accepts a value of such a field if C-more Micro does not need the setting.
    """
    kind = TYPES.get(cls.__name__)
    key = next((prop.id for prop in cls.SETTINGS if prop.path == path), None)
    if kind is None or key is None or kind.accepts(key):
        return None
    reason = _LACKS.format(_named(cls.__name__, "A"))
    return f"{_UNPROVEN.get(key, reason)} Leave it out."


def without_refused(obj: StyledObject, found: Iterable[Refusal]) -> StyledObject:
    """Return *obj* with the default for each setting that *found*, from `refusals`, names.

    A value with its own advice in `MicroType.advice` stays. Without it, the rules of an object would judge the
    tags of a selector as those of another kind.
    """
    kind, blank = TYPES.get(type(obj).__name__), type(obj)("?", obj.rect)
    advised = {prop.path for prop in obj.SETTINGS if kind and prop.id in kind.advice}
    paths = {item.path for item in found if item.path is not None} - {"extra"} - advised
    return with_fields(obj, {path: get_field(blank, path) for path in paths})


def refusals(
    obj: StyledObject, *, fitted: bool = False, in_call: bool = False
) -> Iterator[Refusal]:
    """Yield each thing of *obj* that C-more Micro does not have.

    Pass True for *fitted* if *obj* comes from `StyledObject.fitted`. That method can write the settings
    of `MicroType.calculated`, which a caller cannot set. Pass True for *in_call* if a caller of a function set the
    fields. Then `StyledObject.parts` adds the objects for the settings of `MicroType.apart` and for a type of
    `IN_PARTS`, and a setting without an effect is refused that an old project can have.
    """
    type_name = type(obj).__name__
    kind = TYPES.get(type_name) or (IN_PARTS.get(type_name) if in_call else None)
    if kind is None:
        reason = f"pycmore cannot write {_named(type_name)} for C-more Micro. {obj.MICRO_ADVICE}"
        yield Refusal(None, None, reason)
        return
    if kind.needs is not None:
        key, needed, reason = kind.needs
        if any(prop.id == key and get_field(obj, prop.path) != needed for prop in obj.SETTINGS):
            yield Refusal(None, None, reason)
            return
    on = {prop.id for prop in obj.SETTINGS if get_field(obj, prop.path) is True}
    for prop in obj.SETTINGS:
        value = get_field(obj, prop.path)
        if not prop.rule.is_set(value) or (fitted and prop.id in kind.calculated):
            continue
        # EA1-PGM saves numbers for the scaling of a number object also with the scaling off.
        if prop.id not in kind.calculated and kind.unused.get(prop.id, prop.id) not in {
            prop.id,
            *on,
        }:
            continue
        if in_call and value and prop.id in _BLINKING and kind.accepts(prop.id):
            yield Refusal(prop.path, value, STILL)
            continue
        if prop.id in kind.apart:
            # A switch that is off needs no other object, and `parts` adds one for a switch that is on.
            if value is False or (in_call and (value is True or prop.id not in kind.values)):
                continue
            if not in_call:
                yield Refusal(prop.path, value, f"{_LACKS.format(_named(type_name, 'A'))} {_APART}")
                continue
        if kind.joined and prop.id in kind.joined.parts and not kind.has(prop.id):
            continue
        if (most := kind.limits.get(prop.id)) is not None:
            longest = max(map(len, value if isinstance(value, tuple) else (value,)))
            if longest > most:
                reason = f"It has {longest} characters. The most is {most} on a C-more Micro."
                yield Refusal(prop.path, value, reason)
        if prop.id in kind.koyo and cell(value.name) is None:
            use = koyo_font(value)
            reason = (
                "In the simulator of C-more Micro, this text shows only in a KOYO font. "
                f'Use Font("{use.name}", {use.size}).'
            )
            yield Refusal(prop.path, value, reason)
            continue
        if prop.id in kind.same_as:
            continue
        if kind.same_as and (
            other := next((r for r in obj.SETTINGS if kind.same_as.get(r.id) == prop.id), None)
        ):
            unused = get_field(obj, other.path)
            if unused is not None and unused != value:
                reason = f"C-more Micro has one tag for this and for {other.path}, which is {shown(unused)}."
                yield Refusal(prop.path, value, f"{reason} Leave {prop.path} out.")
            continue
        values = _values(kind, prop.id, prop.rule)
        # A value that EA1-PGM has for other types has no effect on a type without the setting.
        there = prop.id in kind.values or kind.has(prop.id) or type_name in IN_PARTS
        rule, each = single(prop.rule), (value,)
        if rule is not prop.rule and isinstance(value, tuple):
            each = tuple(one for one in value if one is not None)
        if values is not None and all(
            one in values and (there or values[one] is None) for one in each
        ):
            continue
        if advice := kind.advice.get(prop.id):
            yield Refusal(prop.path, value, f"C-more Micro does not have that. {advice}")
        elif reason := missing(type(obj), prop.path):
            yield Refusal(prop.path, value, reason)
        elif values is not None:
            enum = rule.enum if isinstance(rule, Choice) else None
            choices = ", ".join(str(int(choice)) for choice in values)
            if enum is not None:
                choices = listed(enum, values)
            if len(values) > 1:
                choices = f"one of {choices}"
            elif enum is not None:
                choices = shown(enum(next(iter(values))))
            reason = f"In C-more Micro, it can be only {choices}."
            if enum is FillEffect and all(_dark(one) in values for one in each):
                dark: Any = _dark(value)
                if isinstance(value, tuple):
                    dark = tuple(None if one is None else _dark(one) for one in value)
                use = f"like {shown(dark)}. Use that one, or leave it out."
                reason = f"C-more Micro draws it dark, {use}"
            yield Refusal(prop.path, value, reason)
    if refusal := _joined_refusal(obj, kind):
        yield refusal
    counts = Counter(item.id for item in obj.extra)
    # One of the settings of `MICRO_FIXED` alone, or with another value, does something else than all of them.
    ids = {item.id for item in obj.MICRO_FIXED}
    held = [item for item in obj.extra if item.id in ids]
    alone = len(held) == len(ids) and set(held) == set(obj.MICRO_FIXED)
    foreign = [] if alone else held
    own_ids = {own: key for key, own in kind.renamed.items()}
    for item in obj.extra:
        what = f"the property {item.id:#06x}"
        if name := obj.setting_name(item.id):
            what += f", {name}"
        if kind.has(_SCREENNUMBER) and (where := _other_target(item)):
            # Advice to remove only the setting would make it a button for screen 1.
            yield Refusal(None, item, f"{where} pycmore cannot write such a button. Remove it.")
            continue
        if not kind.has(item.id):
            why = f"{_named(type_name, 'A')} does not have it in C-more Micro."
        elif item.id in own_ids:
            why = f"Set {next(p.path for p in obj.SETTINGS if p.id == own_ids[item.id])} instead."
        elif item.id in _UNPROVEN:
            why = _UNPROVEN[item.id]
        elif item.id in _EDGES:
            why = "EA1-PGM calculates it."
        elif item.id == _ORDER:
            why = "pycmore calculates it."
        elif item in foreign:
            why = obj.REFUSED_EXTRA.get(item.id, "pycmore always writes the same value.")
        elif counts[item.id] > 1:
            why = "It is there more than once, and nobody knows which one C-more Micro uses."
        else:
            continue
        yield Refusal("extra", item, f"It has {what}. {why} Remove it from extra.")


def _joined_refusal(obj: StyledObject, kind: MicroType) -> Refusal | None:
    """Return the refusal of values that `Joined.values` does not have together, or None."""
    if (joined := kind.joined) is None:
        return None
    paths = {prop.id: prop.path for prop in obj.SETTINGS}
    has = tuple(get_field(obj, paths[key]) or 0 for key in joined.parts)
    if has in joined.values:
        return None
    # C-more Micro has the other parts too, so the caller does not have to change those.
    own = [n for n, key in enumerate(joined.parts) if not kind.has(key)]
    rows = [
        row for row in joined.values if all(n in own or row[n] == has[n] for n in range(len(row)))
    ]
    wrong = next((n for n in own if all(row[n] != has[n] for row in rows)), own[0])
    choices = word_list((" and ".join(str(row[n]) for n in own) for row in rows), ", or ")
    path, names = paths[joined.parts[wrong]], " and ".join(paths[joined.parts[n]] for n in own)
    reason = f"In C-more Micro, {names} can be only {choices}."
    return Refusal(path, get_field(obj, path), reason)


def _other_target(item: Property) -> str | None:
    """Return what a screen button with *item* does, or None if it goes to the screen of its number.

    An ID with the key of one of the three settings but another kind also counts, because nobody knows what
    EA1-PGM does with it.
    """
    if item.id == _SCREENNAME:
        return "The button names its screen, so it may not go to the screen of its number."
    if item.id == _SCREENNUMBER or item == _BY_NUMBER or item.key not in _TARGET_KEYS:
        return None
    unknown = "pycmore does not know where the button goes."
    return TARGETS.get(item.value, unknown) if item.id == _GOTOSCREEN else unknown


def title_problem(title: str) -> str | None:
    """Return why a screen of C-more Micro cannot have *title*, or None."""
    length = len(title.encode("utf-16-le", "surrogatepass")) // 2
    if title.strip() and length <= MAX_TITLE:
        return None
    return f"In C-more Micro, a screen needs a title of 1 to {MAX_TITLE} characters."


BLANK_COLOR = 15
"""The background color of a blank screen: white, in both editors."""


def page_settings(color: int, password: PasswordGroups = NO_PASSWORD) -> bytes:
    """Return the `settings` of a screen with the background *color* and the groups of *password*.

    The other bytes are those of the blank screen that EA1-PGM made. The blank screen of the EA9 editor has the same bytes.
    """
    return bytes((password, color, 0, 0, 5, 0, 0, 0, 0, 0, 0))


def background(settings: bytes | None) -> int | None:
    """Return the background color in the `settings` of a screen, or None if it has no color."""
    return settings[1] if settings is not None and settings[1] <= 127 else None


def micro_record(
    obj: StyledObject, record: ObjectRecord, tags: Mapping[str, Tag], order: int
) -> ObjectRecord:
    """Return the record for C-more Micro of *obj*, whose record for EA9 is *record*.

    *order* is the position of the object among those of its screen that an operator can press.
    `refusals` must have nothing for *obj*.
    """
    kind = TYPES[type(obj).__name__]
    properties = []
    for item in record.properties:
        value: Any = item.value
        if item.id in kind.same_as or not kind.has(item.id):
            continue
        if (values := _values(kind, item.id)) is not None:
            value = values[value]
        if value is not None and (shift := kind.earlier.get(item.id)):
            pairs: Any = value
            value = tuple((position - shift, each) for position, each in pairs)
        if value is not None:
            properties.append(Property(kind.renamed.get(item.id, item.id), value))
    if kind.joined:
        found = {item.id: item.value for item in record.properties}
        key: Any = tuple(found.get(part, 0) for part in kind.joined.parts)
        properties.append(Property(kind.joined.setting, kind.joined.values[key]))
    data_type = data_type_property(obj, tags)
    if data_type is not None and all(item.id != _DATATYPE for item in properties):
        properties.append(data_type)
    if kind.has(_STORED_POINTS):
        # The dialog of EA1-PGM stores one point more than the graph shows.
        points = next((item.value for item in properties if item.id == _POINTS), None)
        seen = points if isinstance(points, int) else kind.defaults[_POINTS]
        properties.append(Property(_STORED_POINTS, seen + 1))
    if kind.has(_STATE_VALUES):
        # The dialog writes these zeros. Without them, EA1-PGM saves any number.
        states = next((item.value for item in properties if item.id == _STATE_VALUES), None)
        count = len(states) if isinstance(states, tuple) else 0
        properties.append(Property(_BACK_EFFECTS, tuple((n, 0) for n in range(count))))
    if obj.PRESSABLE and kind.has(_ORDER):
        properties.append(Property(_ORDER, order))
    return replace(record, type_name=kind.name, properties=tuple(properties))


NOT_USED = "C-more Micro does not use it."


def data_type_property(obj: StyledObject, tags: Mapping[str, Tag]) -> Property | None:
    """Return the DATATYPE that `micro_record` writes for *obj*, or None if it writes none."""
    if not TYPES[type(obj).__name__].has(_DATATYPE):
        return None
    tag = tags.get(obj.shown_tag() or "")
    return None if tag is None else number_format(tag)


def ea9_record(
    record: ObjectRecord, cls: type[StyledObject]
) -> tuple[ObjectRecord, tuple[tuple[Property, str], ...]]:
    """Return the record for EA9 of *record*, an object of the type *cls* from an `.mgp` file.

    This is the reverse of `micro_record`. The second item of the result has each setting of *record* that
    is lost, with the reason. The dataclass keeps every setting of the new record, in a field or in
    `extra`. It keeps a setting that the file has with two values in `extra`, because a field holds one. If
    both are equal, one of them goes. EA1-PGM itself saves the back effect of an `up_down` twice.

    The record has `MicroType.defaults` for the settings that the file does not have at all. A setting
    with a value that no field can hold gets no default.

    These are neither in the record nor lost: what EA1-PGM calculates or does not use, a hidden label that
    *cls* has no field for, a flag that is off, and the position from `micro_record`. `order_kept` checks
    the position.
    """
    kind = TYPES[cls.__name__]
    ids = {prop.path: prop.id for prop in cls.SETTINGS}
    flags = {prop.id for prop in cls.SETTINGS if prop.rule.unset is False}
    rules = {prop.id: prop.rule for prop in cls.SETTINGS}
    lost: list[tuple[Property, str]] = []
    record = _with_dark_effects(record, kind, rules, lost)
    if kind.joined:
        record = _with_parts(record, kind, kind.joined, lost)
    counts = Counter(item.id for item in record.properties)
    on = {item.id for item in record.properties if item.value is True and counts[item.id] == 1}
    on |= {key for key, value in kind.defaults.items() if value is True and not counts[key]}
    elsewhere = any(_other_target(item) for item in record.properties)
    has = {item.id: item.value for item in record.properties}
    dropped = {*_EDGES, _ORDER, *kind.calculated}
    if "label" not in cls.groups() and Property(_LABEL_SHOWN, True) not in record.properties:
        dropped |= {prop.id for prop in LABEL}
    kept: list[Property] = []
    renamed = {own: key for key, own in kind.renamed.items()}
    for item in record.properties:
        if (shift := kind.earlier.get(item.id)) and isinstance(item.value, tuple):
            moved = tuple((position + shift, each) for position, each in item.value)
            item = Property(item.id, moved)
        once = counts[item.id] == 1
        # A flag is True, and the source TAG of a band is 1.
        if has.get(kind.unused.get(item.id, 0)) == 1:
            switch, more = kind.unused_with.get(item.id, (0, ""))
            lost.append((item, f"{NOT_USED} {more}" if has.get(switch) is True else NOT_USED))
            continue
        if item.id in dropped or (once and (item == _BY_NUMBER or _is_off(item, flags))):
            continue
        if once and item.id in kind.usual and isinstance(item.value, tuple):
            if all(each == kind.usual[item.id] for _, each in item.value):
                continue
        if item.id in kind.same_as or item.id in kind.renamed:
            lost.append((item, NOT_USED))
        elif item.id in renamed:
            kept.append(Property(renamed[item.id], item.value))
        elif item.id == _SCREENNUMBER and elsewhere:
            why = "The button may go to another place than the screen of this number."
            lost.append((item, f"{why} {_NOT_KEPT}"))
        elif not once or (values := _values(kind, item.id, rules.get(item.id))) is None:
            kept.append(item)
        elif values is _EFFECTS and isinstance(item.value, tuple):
            if all(each in values for _, each in item.value):
                kept.append(item)
            else:
                lost.append((item, _NO_VALUE))
        elif found := [n for n, own in values.items() if own is not None and own == item.value]:
            kept.append(Property(item.id, found[0]))
        # In the list of each type, Button-1 follows Line.
        elif item.id == _FRAME and item.value == (values[Frame.SIMPLE] or 0) + 1:
            kept.append(Property(item.id, Frame.THREE_D_1))
            why = "This is Button-1 of EA1-PGM. The object has 'raised', and write_micro writes Button-2."
            lost.append((item, why))
        else:
            lost.append((item, _NO_VALUE))
    kept = _with_firsts(with_zeros(kept, kind.zeros), kind)
    for key, same in kind.replaced.items():
        if not counts[key] or (counts[key] == 1 and has[key] == 0):
            kept = [*(item for item in kept if item.id != key), Property(key, same)]
    for unused, used in kind.same_as.items():
        kept += [
            Property(unused, item.value) for item in kept if item.id == used and counts[used] == 1
        ]
    for path, key in ids.items():
        if key not in kind.defaults or counts[key] or (key == _SCREENNUMBER and elsewhere):
            continue
        switch = ids.get(f"{path.rpartition('.')[0]}.enabled")
        if switch is None or switch in on:
            kept.append(Property(key, kind.defaults[key]))
    kept = with_button_texts(kept, cls.__name__)
    return replace(record, type_name=cls.__name__, properties=tuple(kept)), tuple(lost)


def _with_dark_effects(
    record: ObjectRecord,
    kind: MicroType,
    rules: Mapping[int, Rule],
    lost: list[tuple[Property, str]],
) -> ObjectRecord:
    """Return *record* with the effect that C-more Micro draws in place of each light one. Add those to *lost*.

    *rules* has the rule of each field by the ID of its setting in EA9. A setting that the file has twice with one
    value is in the result once.
    """
    renamed = {own: key for key, own in kind.renamed.items()}
    items = []
    for item in dict.fromkeys(record.properties):
        rule = rules.get(renamed.get(item.id, item.id))
        if rule is not None and is_effect(rule) and item.id not in kind.calculated:
            pairs: Any = item.value if isinstance(item.value, tuple) else ((0, item.value),)
            if any(each in _LIGHT for _, each in pairs):
                known = {*FillEffect}
                effects = [FillEffect(each) if each in known else each for _, each in pairs]
                dark = tuple((position, int(_dark(each))) for position, each in pairs)
                each_one = isinstance(rule, Each) and not isinstance(rule, One)
                has = tuple(map(_dark, effects)) if each_one else _dark(effects[0])
                why = f"C-more Micro draws it dark. The object has {shown(has)}."
                old = tuple(enumerate(effects)) if isinstance(item.value, tuple) else effects[0]
                lost.append((Property(item.id, old), why))
                item = Property(item.id, dark if isinstance(item.value, tuple) else dark[0][1])
        items.append(item)
    return replace(record, properties=tuple(dict.fromkeys(items)))


def _with_parts(
    record: ObjectRecord, kind: MicroType, joined: Joined, lost: list[tuple[Property, str]]
) -> ObjectRecord:
    """Return *record* with `Joined.parts` in place of `Joined.setting`.

    If no row of `Joined.values` has its number, add it to *lost*.
    """
    has = {item.id: item.value for item in record.properties}
    others = tuple(item for item in record.properties if item.id != joined.setting)
    numbers = [item for item in record.properties if item.id == joined.setting]
    if len(numbers) > 1:
        lost += [(item, f"The file has more than one value. {_NOT_KEPT}") for item in numbers]
        return replace(record, properties=others)
    number = has.get(joined.setting, 0)
    for row, value in joined.values.items():
        parts = [Property(key, part) for key, part in zip(joined.parts, row, strict=True)]
        if value == number and all(
            has.get(item.id, item.value or 0) == item.value for item in parts
        ):
            new = (item for item in parts if not kind.has(item.id))
            return replace(record, properties=(*others, *new))
    lost.append((Property(joined.setting, number), f"pycmore has no such value. {_NOT_KEPT}"))
    return replace(record, properties=others)


def with_zeros(items: list[Property], zeros: Mapping[int, float]) -> list[Property]:
    """Return *items* with each value that the editor left out because of *zeros*, as `MicroType.zeros`."""
    if not zeros:
        return items
    counts = Counter(item.id for item in items)
    # A setting that the file has twice stays as it is, because no field can hold it.
    arrays: dict[int, Any] = {item.id: item.value for item in items if counts[item.id] == 1}
    if _TAGS not in arrays or any(
        counts[key] > 1 for key in (*zeros, _RECIPE_TEXTS, _RECIPE_SOURCES)
    ):
        return items
    # A text has no number, also if the file lacks the text. Neither has a value from another tag.
    others = {position for position, _ in arrays.get(_RECIPE_TEXTS, ())}
    others |= {
        n for n, kind_of_value in arrays.get(_RECIPE_TYPES, ()) if kind_of_value == _TEXT_VALUE
    }
    others |= {position for position, source in arrays.get(_RECIPE_SOURCES, ()) if source}
    for key, value in zeros.items():
        found = dict(arrays.get(key, ()))
        for position, _ in arrays[_TAGS]:
            if key != _RECIPE_NUMBERS or position not in others:
                found.setdefault(position, value)
        items = [item for item in items if item.id != key]
        if found:
            items.append(Property(key, tuple(sorted(found.items()))))
    return items


def with_button_texts(items: list[Property], type_name: str) -> list[Property]:
    """Return *items* with the text of each button of a *type_name* that the editor left out."""
    counts = Counter(item.id for item in items)
    # A setting that the file has twice stays as it is, because no field can hold it.
    values: dict[int, Any] = {item.id: item.value for item in items if counts[item.id] == 1}
    # A TriStateSwitch always has three buttons.
    count = values.get(_BUTTON_COUNT) if type_name == "RadioButton" else 3
    for key, text in _BUTTON_TEXTS.get(type_name, {}).items():
        # A damaged file can have a number of buttons that no object can have. The reader reports it.
        if counts[key] > 1 or not isinstance(count, int) or count > _MOST_BUTTONS:
            continue
        texts = dict(values.get(key, ()))
        for n in range(count):
            texts.setdefault(n, "\t".join([f"{text}{n + 1}"] * LANGUAGES))
        items = [item for item in items if item.id != key]
        items.append(Property(key, tuple(sorted(texts.items()))))
    return items


def _with_firsts(items: list[Property], kind: MicroType) -> list[Property]:
    """Return *items* with each value that EA1-PGM left out because of `MicroType.firsts`."""
    counts = Counter(item.id for item in items)
    if not kind.firsts or not counts[_PICTURE_NUMBERS]:
        return items
    for key, value in kind.firsts.items():
        found: Any = next((item.value for item in items if item.id == key), ())
        if counts[key] > 1 or any(position == 0 for position, _ in found):
            continue
        items = [item for item in items if item.id != key]
        items.append(Property(key, ((0, value), *found)))
    return items


_NOT_KEPT = "The object does not have it."
_NO_VALUE = f"pycmore has no such value for C-more Micro. {_NOT_KEPT}"
_LABEL_SHOWN = next(prop.id for prop in LABEL if prop.path == "label.shown")


def _is_off(item: Property, flags: set[int]) -> bool:
    """Return True if *item* is one of *flags* and False. The field is False without it too."""
    return item.id in flags and item.value is False


def order_kept(records: Iterable[ObjectRecord]) -> bool:
    """Return True if the positions that `micro_record` calculates have the order of those in *records*.

    *records* are the objects of a screen in an `.mgp` file that an operator can press. An object without
    a position counts as 0, because EA1-PGM leaves out the 0 of the first one. A trend never has a position.
    """
    kinds = {kind.name: kind for kind in TYPES.values()}
    found = [
        next((item.value for item in record.properties if item.id == _ORDER), 0)
        for record in records
        if (kind := kinds.get(record.type_name)) is None or kind.has(_ORDER)
    ]
    return found == sorted(found)


# What EA1-PGM 4.51 means if a file does not have a setting, by the path of its field or by the last part of
# the path. It leaves out exactly these values when it saves. C-more 9.03 can have other defaults.
_DEFAULTS: Mapping[str, Any] = {
    "frame": Frame.DEFAULT,
    "tag_option": 1,
    **dict.fromkeys(
        ("action", "object_style", "operation", "ends", "turn", "angle", "line_style"), 0
    ),
    **dict.fromkeys(("divisions.color", "needle_color", "movement", "source"), 0),
    **dict.fromkeys(("axis_color", "title_color", "chart_effect"), 0),
    **dict.fromkeys(("condition", "position", "fractional_digits", "text_color", "line_color"), 0),
    "back_color": 12,
    "on.back_color": 32,
    "label.back_color": 15,
    "on_color": 16,
    "back_effect": FillEffect.SOLID,
    "font": Font(FontName.ARIAL, 9),
    "alignment": Alignment.CENTER,
    "justify": Justify.LEADING_SPACES,
    "visibility.value": 1.0,
    "line_width": 1,
    "fill": True,
    "ellipse": False,
    "sides": 8,
    **dict.fromkeys(("corner", "scaling.plc1", "scaling.display1", "range.minimum"), 0.0),
    **dict.fromkeys(("scaling.plc2", "scaling.display2", "range.maximum"), 65535.0),
}


def groups_off(obj: StyledObject) -> set[str]:
    """Return the groups of fields of *obj* that their switch turns off, such as a label that does not show.

    The range of a bar has no switch, so it is never off.
    """
    paths = (prop.path.rpartition(".") for prop in obj.SETTINGS)
    return {
        group
        for group, _, last in paths
        if group and last in ("enabled", "shown") and not getattr(getattr(obj, group), last)
    }


def micro_defaults(obj: StyledObject) -> dict[str, Any]:
    """Return the defaults of EA1-PGM for the fields of *obj* that are None and have an effect.

    A field stays None if `extra` has its setting, as for a setting that a file has with two values.
    """
    found: dict[str, Any] = {}
    kind = TYPES.get(type(obj).__name__)
    if kind is None:
        return found
    unused, elsewhere = obj.ignored(), {item.id for item in obj.extra}
    off = groups_off(obj)
    for prop in obj.SETTINGS:
        group, _, last = prop.path.rpartition(".")
        # A label that does not show and a condition that is off need nothing.
        used = group not in off and prop.path not in unused
        if not used or prop.id in elsewhere or not kind.accepts(prop.id):
            continue
        if get_field(obj, prop.path) is None:
            usual = _DEFAULTS.get(prop.path, _DEFAULTS.get(last))
            found[prop.path] = kind.unusual_defaults.get(prop.id, usual)
    return found
