"""The settings that have a field in a dataclass.

Each row has the path of the field, the property ID and a rule.

The IDs, choices and limits are those of the table `devtools/ea9_settings.json`. A rule says
which values a field accepts and how the property holds them. A field that is None, or a flag
that is False, has no property. The editor then uses its default.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any

from ._fonts import Font
from ._records import _encode_text
from ._values import character_problem

_LANGUAGES = 9  # A text that C-more can translate has one part for each language.
MAX_DIGITS = 11
"""The most digits that the editor allows for a number."""
LAST_SCREEN = 999
"""The highest screen number. The editor refuses a number outside 1 to 999."""

# The editor's names of the settings that have no field in a dataclass.
SETTING_NAMES = {
    0x16A9: "TRANSPARENT",
    0x11F9: "DISPLAYFRAME",
    0x11FF: "HIDE",
    0x1259: "LABEL",
    0x13B9: "ONDELAY",
    0x13BB: "OFFDELAY",
    0x13ED: "INTERLOCK",
    0x141B: "PASSWORD",
    0x141C: "PASSWORDMASTER",
    0x16F0: "FORMAT",
    0x1742: "AUTO_DECIMAL",
    0x1748: "CALCSTR",
    0x17E3: "SCROLL",
    0x17E4: "HORIZONTAL",
    0x225C: "LABELALIGNMENT",
    0x225D: "LABELPOSITION",
    0x23BA: "ONDELAYTIME",
    0x23BC: "OFFDELAYTIME",
    0x23BD: "SOUNDLIBRARY",
    0x23EA: "VISIBLEEDGE",
    0x23EF: "INTERLOCKCONDITION",
    0x241D: "PASSWORDGROUP",
    0x2674: "OBJECTSTYLE",
    0x267D: "DATATYPE",
    0x26A4: "GOTOSCREEN",
    0x2787: "KEYPADPOSITION",
    0x307B: "INTERLOCKTAGID",
    0x307C: "SOUNDTAGID",
    0x30EE: "LABELFORECOLOR",
    0x30EF: "LABELBACKCOLOR",
    0x3132: "LABELFONTID",
    0x325B: "LABELBACKEFFECT",
    0x3786: "TABINDEX",
    0x37E5: "UPDATEINTERVAL",
    0x37E6: "UPDATETIME",
    0x53F0: "INTERLOCKVALUE",
    0x625A: "LABELTEXT",
    0x63BE: "SOUNDNAME",
    0x66A6: "SCREENNAME",
    0x66F1: "FORMATTEXT",
    0x6747: "EXPRSTRING",
}


class ButtonAction(IntEnum):
    """What a push button does to its tag."""

    TOGGLE = 0
    MOMENTARY_ON = 1
    MOMENTARY_OFF = 2
    SET_ON = 3
    SET_OFF = 4


class Condition(IntEnum):
    """How the value of a tag is compared."""

    EQUAL = 0
    NOT_EQUAL = 1
    LESS = 2
    GREATER = 3
    LESS_OR_EQUAL = 4
    GREATER_OR_EQUAL = 5


class Alignment(IntEnum):
    """Where a text is in its object."""

    TOP_LEFT = 0
    TOP_CENTER = 1
    TOP_RIGHT = 2
    LEFT = 3
    MIDDLE = 4
    RIGHT = 5
    BOTTOM_LEFT = 6
    BOTTOM_CENTER = 7
    BOTTOM_RIGHT = 8


class LabelAlignment(IntEnum):
    """Where the text of a label is."""

    LEFT = 3
    MIDDLE = 4
    RIGHT = 5


class LabelPosition(IntEnum):
    """Which side of the object the label is on."""

    TOP = 0
    BOTTOM = 1


class ObjectStyle(IntEnum):
    """The drawing style of a control."""

    STYLE_1 = 0
    STYLE_2 = 1


class Justify(IntEnum):
    """How a number fills its digits."""

    LEADING_ZEROS = 0
    LEADING_SPACES = 1
    TRAILING_SPACES = 2


class SoundType(IntEnum):
    """The sound of a button.

    `write_ea9` refuses `SOUND_LIBRARY`, because it cannot check the name of the sound.
    """

    BEEP = 0
    SOUND_LIBRARY = 1


# The numbers of the list "fill effects" in the table.
EFFECTS = frozenset(
    {0, *range(16, 20), *range(32, 36), *range(48, 52), *range(64, 68), *range(80, 84)}
    | {96, 97, *range(112, 118), 128, 129, 130, 131}
    | {*range(3856, 3860), *range(3872, 3876), *range(3888, 3892), *range(3904, 3908)}
    | {*range(3920, 3924), 3936, 3937}
)
FRAMES = frozenset({0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 16, 18, 24, 25, 29, 30})
"""The numbers of the frame types of the editor."""
DELAY_TIMES = frozenset(range(20))  # The codes of Press Delay and Release Delay.

UNKNOWN: Any = object()
"""What `Rule.decode` returns for a value that the field cannot hold."""


@dataclass(frozen=True)
class Maps:
    """The numbers that the file uses for the names of tags and for fonts."""

    tags: Mapping[str, int] = field(default_factory=dict)
    fonts: Mapping[Font, int] = field(default_factory=dict)


class Rule:
    """Which values a field accepts, and how its property holds them.

    `check` returns what is wrong with a value, or None. `encode` returns the value of the
    property. `decode` returns the value of the field, or `UNKNOWN`. `accepts` says which
    values the field accepts, for a message about a property that `decode` cannot read.
    """

    @property
    def accepts(self) -> str:
        raise NotImplementedError

    def check(self, value: object) -> str | None:
        raise NotImplementedError

    def encode(self, value: Any) -> Any:
        return value

    def decode(self, stored: Any) -> Any:
        return UNKNOWN if self.check(stored) else stored


@dataclass(frozen=True)
class Flag(Rule):
    @property
    def accepts(self) -> str:
        return "It takes True or False, and False writes no property."

    def check(self, value: object) -> str | None:
        return None if type(value) is bool else "Pass True or False."

    def decode(self, stored: Any) -> Any:
        # A field that is False has no property, so it cannot hold a property that is False.
        return True if stored is True else UNKNOWN


@dataclass(frozen=True)
class Int(Rule):
    low: int
    high: int

    @property
    def accepts(self) -> str:
        return f"It takes {self.low} to {self.high}."

    def check(self, value: object) -> str | None:
        if isinstance(value, int) and not isinstance(value, bool):
            if self.low <= value <= self.high:
                return None
        return f"It must be {self.low} to {self.high}."

    def encode(self, value: Any) -> int:
        return int(value)


@dataclass(frozen=True)
class Choice(Rule):
    values: frozenset[int]
    enum: type[IntEnum] | None = None

    @property
    def accepts(self) -> str:
        return f"It takes one of {', '.join(map(str, sorted(self.values)))}."

    def check(self, value: object) -> str | None:
        if isinstance(value, int) and not isinstance(value, bool) and value in self.values:
            return None
        return f"It must be one of {', '.join(map(str, sorted(self.values)))}."

    def encode(self, value: Any) -> int:
        return int(value)

    def decode(self, stored: Any) -> Any:
        if self.check(stored):
            return UNKNOWN
        return stored if self.enum is None else self.enum(stored)


def choice(enum: type[IntEnum]) -> Choice:
    return Choice(frozenset(enum), enum)


@dataclass(frozen=True)
class Number(Rule):
    @property
    def accepts(self) -> str:
        return "It takes a finite number that a double holds exactly."

    def check(self, value: object) -> str | None:
        if isinstance(value, int | float) and not isinstance(value, bool):
            try:
                if math.isfinite(value) and float(value) == value:
                    return None
            except OverflowError:
                pass
        return "Pass a finite number that a double holds exactly."

    def encode(self, value: Any) -> float:
        return float(value)


def _text_problem(text: object, limit: int) -> str | None:
    if not isinstance(text, str):
        return "Pass a string."
    if len(text) > limit:
        return f"It has {len(text)} characters. The most is {limit}."
    try:
        _encode_text(text)
    except ValueError as error:
        return str(error)
    return character_problem(text)


@dataclass(frozen=True)
class Text(Rule):
    """A text in one language."""

    limit: int

    @property
    def accepts(self) -> str:
        return f"It takes a string of at most {self.limit} characters."

    def check(self, value: object) -> str | None:
        return _text_problem(value, self.limit)


@dataclass(frozen=True)
class LanguageText(Rule):
    """A text that C-more can translate.

    A string is the text in each of the nine languages. A tuple of nine strings gives each
    language its own text. The property holds the nine texts with a tab between them.
    """

    limit: int

    @property
    def accepts(self) -> str:
        return (
            "It takes a string, or a tuple of nine strings. Each has at most "
            f"{self.limit} characters and no tab."
        )

    def check(self, value: object) -> str | None:
        if isinstance(value, str):
            parts: tuple[object, ...] = (value,)
        elif isinstance(value, tuple) and len(value) == _LANGUAGES:
            if all(isinstance(part, str) for part in value) and len(set(value)) == 1:
                return "Its nine texts are equal. Pass that text as a string."
            parts = value
        else:
            return "Pass a string, or a tuple of nine strings."
        for part in parts:
            if isinstance(part, str) and "\t" in part:
                return "A text cannot have a tab."
            if problem := _text_problem(part, self.limit):
                return problem
        return None

    def encode(self, value: Any) -> str:
        return "\t".join((value,) * _LANGUAGES if isinstance(value, str) else value)

    def decode(self, stored: Any) -> Any:
        if not isinstance(stored, str):
            return UNKNOWN
        parts = tuple(stored.split("\t"))
        if len(parts) != _LANGUAGES:
            return UNKNOWN
        value = parts[0] if len(set(parts)) == 1 else parts
        return UNKNOWN if self.check(value) else value


@dataclass(frozen=True)
class TagRef(Rule):
    """The name of a tag. The property holds the number of the tag."""

    def check(self, value: object) -> str | None:
        if not isinstance(value, str) or not value:
            return "Pass the name of a tag."
        return character_problem(value)


@dataclass(frozen=True)
class FontRef(Rule):
    """A font. The property holds the number of the font in the font list."""

    def check(self, value: object) -> str | None:
        return None if isinstance(value, Font) else "Pass a Font."


FLAG = Flag()
TAG = TagRef()
FONT = FontRef()
COLOR = Int(0, 127)
EFFECT = Choice(EFFECTS)
NUMBER = Number()
FRAME = Choice(FRAMES)


@dataclass(frozen=True)
class Prop:
    """A setting: the path of its field, such as `on.back_color`, its property ID and rule."""

    path: str
    id: int
    rule: Rule


def _group(prefix: str, *rows: tuple[str, int, Rule]) -> tuple[Prop, ...]:
    return tuple(Prop(f"{prefix}.{name}", key, rule) for name, key, rule in rows)


def _rows(*rows: tuple[str, int, Rule]) -> tuple[Prop, ...]:
    return tuple(Prop(name, key, rule) for name, key, rule in rows)


def _caption(
    prefix: str,
    text: int,
    fore: int,
    back: int,
    effect: int,
    font: int,
    align: int,
    blink: int,
    back_blink: int,
    limit: int = 40,
) -> tuple[Prop, ...]:
    return _group(
        prefix,
        ("text", text, LanguageText(limit)),
        ("text_color", fore, COLOR),
        ("back_color", back, COLOR),
        ("back_effect", effect, EFFECT),
        ("font", font, FONT),
        ("alignment", align, choice(Alignment)),
        ("text_blink", blink, FLAG),
        ("back_blink", back_blink, FLAG),
    )


_NAME = _rows(("name", 0x61F6, Text(40)))
_FRAME = _rows(("frame", 0x21FB, FRAME))
_TAG = _rows(("tag", 0x3065, TAG))
_STYLE = _rows(("object_style", 0x2674, choice(ObjectStyle)))
_END = _rows(("locked", 0x11FE, FLAG), ("description", 0x61F7, Text(400)))
_ON = _caption("on", 0x6290, 0x30DB, 0x30DC, 0x3292, 0x312E, 0x2294, 0x1291, 0x1293)
_OFF = _caption("off", 0x6295, 0x30DD, 0x30DE, 0x3297, 0x312F, 0x2299, 0x1296, 0x1298)
_LABEL = _group(
    "label",
    ("shown", 0x1259, FLAG),
    ("text", 0x625A, LanguageText(40)),
    ("text_color", 0x30EE, COLOR),
    ("back_color", 0x30EF, COLOR),
    ("back_effect", 0x325B, EFFECT),
    ("font", 0x3132, FONT),
    ("alignment", 0x225C, choice(LabelAlignment)),
    ("position", 0x225D, choice(LabelPosition)),
)
_VISIBILITY = _group(
    "visibility",
    ("enabled", 0x13E9, FLAG),
    ("tag", 0x307D, TAG),
    ("condition", 0x23EB, choice(Condition)),
    ("value", 0x53EC, NUMBER),
)
_PASSWORD = _rows(("password", 0x141B, FLAG))
_CONTENT = (0x628B, 0x30D9, 0x30DA, 0x328D, 0x312D, 0x228F, 0x128C, 0x128E)
_VALUE = _group(
    "value",
    ("font", 0x312D, FONT),
    ("text_color", 0x30D9, COLOR),
    ("back_color", 0x30DA, COLOR),
    ("back_effect", 0x328D, EFFECT),
    ("text_blink", 0x128C, FLAG),
    ("back_blink", 0x128E, FLAG),
)
_DIGITS = _rows(
    ("justify", 0x2683, choice(Justify)),
    ("total_digits", 0x2684, Int(1, MAX_DIGITS)),
    ("fractional_digits", 0x2685, Int(0, MAX_DIGITS)),
    ("comma_separator", 0x16E9, FLAG),
    ("prefix", 0x66EA, Text(8)),
    ("suffix", 0x66EB, Text(8)),
)
_DECIMAL_POINT = _rows(
    ("use_decimal_point_tag", 0x1682, FLAG),
    ("decimal_point_tag", 0x306D, TAG),
)
_SCALING = _group(
    "scaling",
    ("enabled", 0x1385, FLAG),
    ("plc1", 0x5386, NUMBER),
    ("plc2", 0x5387, NUMBER),
    ("display1", 0x5388, NUMBER),
    ("display2", 0x5389, NUMBER),
)

SCHEMA: dict[str, tuple[Prop, ...]] = {
    "PushButton": (
        *_NAME,
        *_FRAME,
        *_TAG,
        *_rows(("action", 0x2673, choice(ButtonAction))),
        *_STYLE,
        *_ON,
        *_OFF,
        *_LABEL,
        *_rows(
            ("press_delay", 0x13B9, FLAG),
            ("press_delay_time", 0x23BA, Choice(DELAY_TIMES)),
            ("release_delay", 0x13BB, FLAG),
            ("release_delay_time", 0x23BC, Choice(DELAY_TIMES)),
            ("sound", 0x23BD, choice(SoundType)),
        ),
        *_VISIBILITY,
        *_PASSWORD,
        *_END,
    ),
    "IndicatorLight": (
        *_NAME,
        *_FRAME,
        *_TAG,
        *_STYLE,
        *_ON,
        *_OFF,
        *_LABEL,
        *_VISIBILITY,
        *_END,
    ),
    "NumericEntry": (
        *_NAME,
        *_FRAME,
        *_TAG,
        *_STYLE,
        *_rows(("keypad", 0x36C9, Int(0, 0xFFFF))),
        *_VALUE,
        *_DIGITS,
        *_rows(("use_display_tag", 0x1681, FLAG), ("display_tag", 0x306C, TAG)),
        *_DECIMAL_POINT,
        *_LABEL,
        *_group(
            "range",
            ("enabled", 0x1353, FLAG),
            ("minimum", 0x5354, NUMBER),
            ("maximum", 0x5355, NUMBER),
        ),
        *_SCALING,
        *_group(
            "focus",
            ("enabled", 0x13F1, FLAG),
            ("tag", 0x3092, TAG),
            ("condition", 0x23F2, choice(Condition)),
            ("value", 0x53F3, NUMBER),
        ),
        *_group(
            "notification",
            ("enabled", 0x1515, FLAG),
            ("tag", 0x3083, TAG),
            ("handshake_tag", 0x3084, TAG),
            ("timeout", 0x4516, Int(0, 0xFFFF)),
        ),
        *_VISIBILITY,
        *_PASSWORD,
        *_END,
    ),
    "NumericDisplay": (
        *_NAME,
        *_FRAME,
        *_TAG,
        *_VALUE,
        *_DIGITS,
        *_DECIMAL_POINT,
        *_LABEL,
        *_SCALING,
        *_VISIBILITY,
        *_END,
    ),
    # The table has only the IDs of this type. Each rule is that of the same ID in another type of
    # SCHEMA, with two exceptions. SCREENNUMBER is in no other type of SCHEMA. The limit of the
    # text is not known, so pycmore uses the 40 characters of a push button.
    # The EA9 editor 6.80 opened and saved a button with all of these settings, and it changed none.
    "ChangeScreen": (
        *_NAME,
        *_FRAME,
        *_rows(("screen", 0x36A5, Int(1, LAST_SCREEN))),
        *_caption("content", *_CONTENT),
        *_VISIBILITY,
        *_END,
    ),
    "StaticText": (
        *_NAME,
        *_FRAME,
        *_caption("content", *_CONTENT, limit=500),
        *_rows(("advanced", 0x11FA, FLAG)),
        *_VISIBILITY,
        *_END,
    ),
}
