"""The rules of the settings, and the rows of the settings that several object types share.

A row has the path of a field in a dataclass, the property ID and a rule. The dataclass of each
type in `pycmore.ea9.kinds` lists its rows in `SETTINGS`.

The file often has the place of a value in a list of C-more. A field with a time has the rule
`Seconds`, so a caller passes seconds. Any other such field has an enum with the names of the list.
A caller writes the name of a member in small letters, such as `"toggle"` for `ButtonAction.TOGGLE`.
The member works too, and the dataclass always holds the member. A dataclass also accepts the number of
the member, which `read_micro` passes. A function of `pycmore.screens` refuses that number, and
`word_problem` has its message. The colors and the keypads have only numbers.

The IDs, choices and limits are those of the table `devtools/ea9_settings.json`. A rule says
which values a field accepts and how the property holds them. A field with the value `Rule.unset`
of its rule has no property. The editor then uses its default. That value is None, or False for a
`Flag`.
"""

from __future__ import annotations

import difflib
import math
import operator
import re
import sys
from collections.abc import Callable, Collection, Generator, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from enum import Enum, IntEnum
from functools import lru_cache
from typing import Any, ClassVar, Literal, get_args

from ..tags import TagDataType
from ._fonts import Font
from ._images import Picture
from ._records import _encode_text
from ._values import character_problem, cut, shown, word_list

LANGUAGES = 9  # A text that C-more can translate has one part for each language.
LAST_SCREEN = 999
"""The highest screen number. The editor refuses a number outside 1 to 999."""

# The editor's names of settings that have no field in at least one dataclass. A type adds its own
# names in `EXTRA_NAMES`.
SETTING_NAMES = {
    0x16A9: "TRANSPARENT",
    0x11F9: "DISPLAYFRAME",
    0x11FC: "INNERLINE",  # Only a C-more Micro has it.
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


ActionName = Literal["toggle", "momentary_on", "momentary_off", "set_on", "set_off"]
"""What a button does to its tag.

- `"toggle"`: each press changes the tag to its other state.
- `"momentary_on"`: the tag is on while the operator presses the button.
- `"momentary_off"`: the tag is off while the operator presses the button. In C-more's simulator, it was on after
  the press, also if it was off before.
- `"set_on"`: a press turns the tag on.
- `"set_off"`: a press turns the tag off.
"""


class ButtonAction(IntEnum):
    """What a press does to the tag. `ActionName` says what each word does."""

    TOGGLE = 0
    MOMENTARY_ON = 1
    MOMENTARY_OFF = 2
    SET_ON = 3
    SET_OFF = 4


class Press(Enum):
    """What a press does to a tag, if it does more than write one value."""

    TOGGLE = "toggle"
    MOMENTARY_ON = "momentary_on"
    MOMENTARY_OFF = "momentary_off"
    ANY = "any"
    """The operator chooses the value, as in a `numeric_entry`."""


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
    CENTER = 4
    RIGHT = 5
    BOTTOM_LEFT = 6
    BOTTOM_CENTER = 7
    BOTTOM_RIGHT = 8


class LabelAlignment(IntEnum):
    """Where the text of a label is."""

    LEFT = 3
    CENTER = 4
    RIGHT = 5


class LabelPosition(IntEnum):
    """Which side of the object the label is on."""

    TOP = 0
    BOTTOM = 1


class ObjectStyle(IntEnum):
    """The shape of a button or a lamp. C-more calls them Style 1 and Style 2."""

    RECTANGLE = 0
    ROUND = 1


class Justify(IntEnum):
    """The digits that a number does not need: zeros or spaces before it, or spaces after it."""

    LEADING_ZEROS = 0
    LEADING_SPACES = 1
    TRAILING_SPACES = 2


class SoundType(IntEnum):
    """The sound of a button. Set a sound of C-more's library in C-more, after the import."""

    BEEP = 0
    SOUND_LIBRARY = 1


DELAYED_PASSWORD = (
    "press_delay is on. C-more has no password for a button with a press delay, so anyone could "
    "press the button. Leave password out. For a password, leave press_delay out too, and set the "
    "password in C-more after the import. Without press_delay, a short touch is enough to press the "
    "button."
)
"""Why the password of a button with a press delay has no effect."""
NO_PASSWORD_GROUP = (
    "pycmore cannot set the password group of an object yet, and nobody knows whether a panel asks for a "
    "password without a group. Leave it out. Pass password= to Screen, or set the password of the object in "
    "C-more after the import."
)
"""Why `write_ea9` refuses a password."""
# Only the types that use NO_INTERLOCK were tested in C-more 9.03. No one has tested an interlock of
# the other types that have one in the EA9 editor, such as NumericEntry.
NO_INTERLOCK = dict.fromkeys(
    (0x13ED, 0x23EF, 0x307B, 0x53F0),
    "C-more drops the interlock of this object, so the operator could always press it.",
)
"""Why `write_ea9` refuses the settings of an interlock in `extra`, by property ID."""
LIBRARY_SOUND = "A sound from the library has a name that pycmore cannot check."


FrameName = Literal[
    "none",
    "simple",
    "raised",
    "double",
    "default",
    "3d2",
    "3d4",
    "3d5",
    "3d6",
    "aqua",
    "black",
    "classic",
    "classic2",
    "gray1",
    "gray2",
    "gray3",
    "gray4",
    "gray5",
    "green",
]
"""The name of a frame. The first five work on every panel."""


class Frame(IntEnum):
    """The frame around an object. The editor calls the frames with THREE_D 3D1 to 3D6.

    A caller writes the name of `FrameName`, and an object shows it: `frame='raised'`.
    """

    NONE = 0
    DEFAULT = 1
    THREE_D_1 = 25
    THREE_D_2 = 24
    THREE_D_3 = 18
    THREE_D_4 = 12
    THREE_D_5 = 29
    THREE_D_6 = 30
    SIMPLE = 16
    AQUA = 2
    BLACK = 3
    CLASSIC = 4
    CLASSIC_2 = 5
    GRAY_1 = 6
    GRAY_2 = 7
    GRAY_3 = 8
    GRAY_4 = 9
    GRAY_5 = 10
    GREEN = 11

    @property
    def written(self) -> str:
        """The name in quotes, as a caller writes it."""
        return repr(next(name for name, frame in FRAMES.items() if frame is self))

    def __repr__(self) -> str:
        return self.written


_EDITOR_FRAMES: Mapping[str, Frame] = {
    frame.name.lower().replace("three_d_", "3d").replace("_", ""): frame for frame in Frame
}
FRAMES: Mapping[str, Frame] = {
    name: _EDITOR_FRAMES[{"raised": "3d1", "double": "3d3"}.get(name, name)]
    for name in get_args(FrameName)
}
"""The frame of each name in `FrameName`."""


class FillEffect(IntEnum):
    """How a back color fills its area."""

    SOLID = 0
    HORIZONTAL_1 = 16
    HORIZONTAL_2 = 17
    HORIZONTAL_3 = 18
    HORIZONTAL_4 = 19
    HORIZONTAL_1A = 3856
    HORIZONTAL_2A = 3857
    HORIZONTAL_3A = 3858
    HORIZONTAL_4A = 3859
    VERTICAL_1 = 32
    VERTICAL_2 = 33
    VERTICAL_3 = 34
    VERTICAL_4 = 35
    VERTICAL_1A = 3872
    VERTICAL_2A = 3873
    VERTICAL_3A = 3874
    VERTICAL_4A = 3875
    DIAGONAL_UP_1 = 48
    DIAGONAL_UP_2 = 49
    DIAGONAL_UP_3 = 50
    DIAGONAL_UP_4 = 51
    DIAGONAL_UP_1A = 3888
    DIAGONAL_UP_2A = 3889
    DIAGONAL_UP_3A = 3890
    DIAGONAL_UP_4A = 3891
    DIAGONAL_DOWN_1 = 64
    DIAGONAL_DOWN_2 = 65
    DIAGONAL_DOWN_3 = 66
    DIAGONAL_DOWN_4 = 67
    DIAGONAL_DOWN_1A = 3904
    DIAGONAL_DOWN_2A = 3905
    DIAGONAL_DOWN_3A = 3906
    DIAGONAL_DOWN_4A = 3907
    CORNER_1 = 80
    CORNER_2 = 81
    CORNER_3 = 82
    CORNER_4 = 83
    CORNER_1A = 3920
    CORNER_2A = 3921
    CORNER_3A = 3922
    CORNER_4A = 3923
    CENTER_1 = 96
    CENTER_2 = 97
    CENTER_1A = 3936
    CENTER_2A = 3937
    MIXED_1 = 112
    MIXED_2 = 116
    MIXED_3 = 114
    MIXED_4 = 128
    MIXED_5 = 130
    MIXED_1A = 113
    MIXED_2A = 117
    MIXED_3A = 115
    MIXED_4A = 129
    MIXED_5A = 131


def words(enum: type[IntEnum]) -> Mapping[str, Any]:
    """Return each member of *enum* by the word that a caller writes for it."""
    return FRAMES if enum is Frame else {item.name.lower(): item for item in enum}


def offered(enum: type[IntEnum]) -> Mapping[str, Any]:
    """Return `words` without the one that `write_ea9` always refuses."""
    return {word: at for word, at in words(enum).items() if at is not SoundType.SOUND_LIBRARY}


def listed(enum: type[IntEnum], values: Collection[int] | None = None) -> str:
    """Return the words of *enum* for a message. With *values*, return only those of these numbers."""
    found = offered(enum).items()
    return ", ".join(repr(word) for word, item in found if values is None or item in values)


# What a caller can write for a part of a word. A date without `_dashes` has slashes.
_SAME = (
    *(("middle", "center"), ("centre", "center"), ("upper", "top"), ("lower", "bottom")),
    *(("grey", "gray"), ("/", "_"), ("_slashes", "")),
)
# C-more calls the middle of the left edge "left".
_EDGE = re.compile("^(?:center_(left|right|center)|(left|right)_center)$")


def nearest(text: str, known: Collection[str]) -> str:
    """Return a question that names each word of *known* that *text* can mean, or an empty text."""
    text = text.casefold().strip()
    for other, right in _SAME:
        text = text.replace(other, right)
    word = re.sub("[^a-z0-9]+", "_", text).strip("_")
    word = _EDGE.sub(r"\1\2", word)
    if not word:
        return ""
    if text in known:
        close = [text]
    elif word in known:
        close = [name for name in known if name in (word, f"{word}_dashes")]
    else:
        parts = set(word.split("_"))
        close = [name for name in known if f"_{word}" in f"_{name}"]
        close = close or [name for name in known if parts <= set(name.split("_"))]
    if not close:
        scores = {name: difflib.SequenceMatcher(None, name, word).ratio() for name in known}
        # Two words with almost the same score, such as two endings, are equally close.
        least = max(0.6, max(scores.values()) - 0.05)
        close = [name for name, score in scores.items() if score >= least]
    return f"Did you mean {word_list(map(repr, close), ' or ')}?" if close else ""


UNKNOWN: Any = object()
"""What `Rule.decode` returns for a value that the field cannot hold."""


@dataclass(frozen=True)
class Maps:
    """The numbers that the file uses for the names of tags, for fonts and for pictures."""

    tags: Mapping[str, int] = field(default_factory=dict)
    fonts: Mapping[Font, int] = field(default_factory=dict)
    pictures: Mapping[Picture, int] = field(default_factory=dict)

    def of(self, rule: Ref) -> Mapping[Any, int]:
        """Return the numbers for a field with *rule*."""
        return getattr(self, rule.table)


Names = Mapping[str, Mapping[int, Any]]
"""The reverse of `Maps`: the name or font of each number, by the name of the field of `Maps`."""


class Rule:
    """Which values a field accepts, and how its property holds them.

    `check` returns what is wrong with a value, or None. `encode` returns the value of the
    property. `decode` returns the value of the field, or `UNKNOWN`. `accepts` says which
    values the field accepts, for a message about a property that `decode` cannot read.

    `store` and `load` do the same as `encode` and `decode`, with the numbers that the project uses
    for the names of tags, for fonts and for pictures.
    """

    unset: ClassVar[bool | None] = None
    """The value of a field that has no property."""

    @property
    def accepts(self) -> str:
        raise NotImplementedError

    @property
    def refers(self) -> bool:
        """True if the property holds numbers that are right only in their own project."""
        return False

    def is_set(self, value: object) -> bool:
        """Return True if a field with *value* has a property."""
        return value is not self.unset

    def items(self, path: str, value: Any) -> Iterator[tuple[str, Rule, Any]]:
        """Yield the path, the rule and the value of each single value of a field that is set."""
        yield path, self, value

    def store(self, value: Any, maps: Maps) -> Any:
        return self.encode(value)

    def load(self, stored: Any, names: Names) -> Any:
        return self.decode(stored)

    def check(self, value: object) -> str | None:
        raise NotImplementedError

    def held(self, value: Any) -> Any:
        """Return *value*, which `check` accepts, as the dataclass holds it."""
        return value

    def encode(self, value: Any) -> Any:
        return value

    def decode(self, stored: Any) -> Any:
        return UNKNOWN if self.check(stored) else stored


@dataclass(frozen=True)
class Flag(Rule):
    """A setting that is off when the file does not have it. False writes no property."""

    unset: ClassVar[bool | None] = False

    @property
    def accepts(self) -> str:
        return "It takes True or False, and False writes no property."

    def check(self, value: object) -> str | None:
        return None if type(value) is bool else "Pass True or False."

    def decode(self, stored: Any) -> Any:
        # A field that is False has no property, so it cannot hold a property that is False.
        return True if stored is True else UNKNOWN


@dataclass(frozen=True)
class OnOff(Rule):
    """A setting that can be on when the file does not have it. So False writes a property too.

    A field that is None writes no property, and the editor uses its default.
    """

    @property
    def accepts(self) -> str:
        return "It takes True or False."

    def check(self, value: object) -> str | None:
        return None if type(value) is bool else "Pass True or False."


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
    """One of *values*. With an *enum*, a caller writes the word for one of its members."""

    values: frozenset[int]
    enum: type[IntEnum] | None = None

    @property
    def accepts(self) -> str:
        return f"It takes {self._choices}."

    @property
    def _choices(self) -> str:
        found = (
            listed(self.enum, self.values)
            if self.enum
            else ", ".join(map(str, sorted(self.values)))
        )
        return f"one of {found}" if "," in found else found

    def check(self, value: object) -> str | None:
        if isinstance(value, int) and not isinstance(value, bool) and value in self.values:
            return None
        if self.enum is None:
            return f"It must be {self._choices}."
        first = ""
        if isinstance(value, str):
            if words(self.enum).get(value) in self.values:
                return None
            first = nearest(value, offered(self.enum))
        elif isinstance(value, IntEnum):
            # Without this, a word that both enums have would look right.
            first = f"It is a member of {type(value).__name__}."
        return f"{first} Pass {self._choices}.".strip()

    def held(self, value: Any) -> Any:
        if self.enum is None:
            return value
        return words(self.enum)[value] if isinstance(value, str) else self.enum(value)

    def encode(self, value: Any) -> int:
        return int(value)

    def decode(self, stored: Any) -> Any:
        # The file holds a number. A word in it is not a value of the property.
        if isinstance(stored, str) or self.check(stored):
            return UNKNOWN
        return stored if self.enum is None else self.enum(stored)


def choice(enum: type[IntEnum]) -> Choice:
    return Choice(frozenset(enum), enum)


@dataclass(frozen=True)
class Looks(Choice):
    """The words of ``look=``, for a function where a word does more than set `object_style`.

    Pass it to `adds` as *looks*. Then ``look=`` and ``settings={"look": ...}`` accept the words of *enum*. If a
    word has no entry in `fields`, it sets `object_style` to its member. If the type has no `object_style`, the
    word sets no field.
    The function itself sets `Call.cls` for a word that adds another type of object.
    """

    fields: Mapping[IntEnum, Mapping[str, Any]] = field(default_factory=dict)
    """The fields that a word sets, by their paths. ``settings=`` then refuses them."""

    def check(self, value: object) -> str | None:
        if type(value) is int and value in self.values and self.enum is not None:
            # `word_problem` would call it the number in C-more's file, which is wrong for some words.
            return f"Pass the word {shown(self.enum(value))}."
        return super().check(value)


def single(rule: Rule) -> Rule:
    """Return the rule of each value of an array, or *rule* itself."""
    return rule.rule if isinstance(rule, Each) else rule


def word_problem(rule: Rule, value: object) -> str | None:
    """Return why *value* needs a word in place of a number, or None.

    *rule* itself refuses a number that no word has.
    """
    each = single(rule)
    if not isinstance(each, Choice) or each.enum is None:
        return None
    for item in value if isinstance(value, tuple) else (value,):
        # `check` refuses True, although it is equal to 1.
        if type(item) is int and item in each.values:
            member = each.enum(item)
            if member is SoundType.SOUND_LIBRARY:
                return f"{LIBRARY_SOUND} Pass 'beep', or leave it out."
            return f"Pass the word {shown(member)}. {item} is its number in C-more's file."
    return None


@dataclass(frozen=True)
class FrameChoice(Choice):
    """A frame. An error also knows the names that the editor has for the frames."""

    def check(self, value: object) -> str | None:
        problem = super().check(value)
        if problem and isinstance(value, str):
            word = value.casefold()
            if word in _EDITOR_FRAMES and word not in FRAMES:
                return f"C-more's {word.upper()} is {_EDITOR_FRAMES[word].written} here."
            return nearest(value, FRAMES) or problem
        return problem


@dataclass(frozen=True)
class Seconds(Rule):
    """A time in seconds. The property holds its place in C-more's list, which starts at 0.5."""

    @property
    def accepts(self) -> str:
        return "It takes 0.5 to 10 seconds, in steps of 0.5."

    def check(self, value: object) -> str | None:
        if isinstance(value, int | float) and not isinstance(value, bool):
            if 0.5 <= value <= 10 and value * 2 == int(value * 2):
                return None
        return "Pass a number of seconds. C-more has the times 0.5 to 10, in steps of 0.5."

    def encode(self, value: Any) -> int:
        return int(value * 2) - 1

    def decode(self, stored: Any) -> Any:
        if type(stored) is not int or self.check(seconds := (stored + 1) / 2):
            return UNKNOWN
        return seconds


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
    return _problem_of(text, limit) if isinstance(text, str) else "Pass a string."


@lru_cache(maxsize=1024)
def _problem_of(text: str, limit: int) -> str | None:
    # Each copy of an object checks all its texts again, so most calls have a text that was checked before.
    if len(text) > limit:
        return f"It has {len(text)} characters. The most is {limit}."
    try:
        _encode_text(text)
    except ValueError as error:
        return str(error)
    return character_problem(text)


_ANY_LENGTH: ContextVar[bool] = ContextVar("_ANY_LENGTH", default=False)


@contextmanager
def any_length() -> Generator[None]:
    """Let a `LanguageText` accept a text of any length, to draw a translation that is only in C-more.

    C-more 9.03 accepts longer texts than the EA9 editor.
    """
    token = _ANY_LENGTH.set(True)
    try:
        yield
    finally:
        _ANY_LENGTH.reset(token)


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
        elif isinstance(value, tuple) and len(value) == LANGUAGES:
            if all(isinstance(part, str) for part in value) and len(set(value)) == 1:
                return "Its nine texts are equal. Pass that text as a string."
            parts = value
        else:
            return "Pass a string, or a tuple of nine strings."
        for part in parts:
            if isinstance(part, str) and "\t" in part:
                return "A text cannot have a tab."
            limit = sys.maxsize if _ANY_LENGTH.get() else self.limit
            if problem := _text_problem(part, limit):
                return problem
        return None

    def encode(self, value: Any) -> str:
        return "\t".join((value,) * LANGUAGES if isinstance(value, str) else value)

    def decode(self, stored: Any) -> Any:
        if not isinstance(stored, str):
            return UNKNOWN
        parts = tuple(stored.split("\t"))
        if len(parts) == LANGUAGES + 1 and not parts[-1]:
            parts = parts[:-1]  # The dialog of a Message Display adds a tab after the last text.
        if len(parts) != LANGUAGES:
            return UNKNOWN
        value = parts[0] if len(set(parts)) == 1 else parts
        return UNKNOWN if self.check(value) else value


@dataclass(frozen=True)
class TagTypes:
    """The data types of the tags that a setting accepts, and what to tell the caller to pass."""

    types: frozenset[TagDataType]
    choose: str


WHOLE_NUMBERS: dict[str, tuple[int, int]] = {
    TagDataType.DISCRETE: (0, 1),
    TagDataType.SIGNED_INT_16: (-(2**15), 2**15 - 1),
    TagDataType.SIGNED_INT_32: (-(2**31), 2**31 - 1),
    TagDataType.UNSIGNED_INT_16: (0, 2**16 - 1),
    TagDataType.UNSIGNED_INT_32: (0, 2**32 - 1),
    TagDataType.BCD_INT_16: (0, 9999),
    TagDataType.BCD_INT_32: (0, 99999999),
}
"""The lowest and the highest number of each data type that holds whole numbers."""


# `devtools/ea9_settings.json` has the `tag_group` of each setting, which limits the tags that the
# editor offers for it. The bits of a group are in the enum TagGroup of the editor's
# PPGLIB_Managed.dll. BT_NUM is 254, BT_VISIBLE is 127 and BT_BCD16_UINT16 is 40.
DISCRETE = TagTypes(frozenset({TagDataType.DISCRETE}), "Pass a Discrete tag.")
NUMERIC = TagTypes(
    frozenset(TagDataType) - {TagDataType.DISCRETE, TagDataType.ASCII_STRING},
    "Pass a tag that holds a number.",
)
DECIMAL_POINT = TagTypes(
    frozenset({TagDataType.BCD_INT_16, TagDataType.UNSIGNED_INT_16}),
    f"Pass a tag of the type {TagDataType.BCD_INT_16} or {TagDataType.UNSIGNED_INT_16}.",
)
COMPARED = TagTypes(
    frozenset(TagDataType) - {TagDataType.FLOATING_PT_32, TagDataType.ASCII_STRING},
    "Pass a Discrete tag, or a tag that holds a whole number.",
)


class Ref(Rule):
    """A field whose property holds a number from a list of the project.

    The number is right only in its own project. `table` is the name of the field of `Maps` with
    the numbers.
    """

    table: ClassVar[str]

    @property
    def refers(self) -> bool:
        return True

    def store(self, value: Any, maps: Maps) -> int:
        return maps.of(self)[value]

    def load(self, stored: Any, names: Names) -> Any:
        return names[self.table].get(stored, UNKNOWN)


@dataclass(frozen=True)
class TagRef(Ref):
    """The name of a tag. The property holds the number of the tag.

    `write_ea9` refuses a tag of another data type than those of `types`.

    `writes` says whether C-more writes to the tag, such as when an operator presses the object, or only
    reads it. Each type must say it.

    `needed` says when an object needs the tag: True for always, False for never, or the path of the
    setting that needs it while it is on. `StyledObject.is_on` says when a setting is on. A type
    must choose one. None is for a type that has not chosen, and tests/test_ea9_first_use.py refuses it.
    """

    table: ClassVar[str] = "tags"
    types: TagTypes
    needed: bool | str | None = None
    writes: bool = field(kw_only=True)

    def check(self, value: object) -> str | None:
        if not isinstance(value, str) or not value:
            return "Pass the name of a tag."
        return character_problem(value)


@dataclass(frozen=True)
class FontRef(Ref):
    """A font. The property holds the number of the font in the font list."""

    table: ClassVar[str] = "fonts"

    def check(self, value: object) -> str | None:
        return None if isinstance(value, Font) else "Pass a Font."


@dataclass(frozen=True)
class PictureRef(Ref):
    """A picture. The property holds its number in the section with the pictures, such as `<4>`."""

    table: ClassVar[str] = "pictures"

    def check(self, value: object) -> str | None:
        if not isinstance(value, Picture):
            return "Pass a Picture."
        if value.transparent is not None:
            return (
                "The file holds the transparent color in the object. Set transparent_color there."
            )
        return None

    def store(self, value: Any, maps: Maps) -> Any:
        return f"<{super().store(value, maps)}>"

    def load(self, stored: Any, names: Names) -> Any:
        if not (isinstance(stored, str) and stored[:1] == "<" and stored[-1:] == ">"):
            return UNKNOWN
        found = {f"<{number}>": picture for number, picture in names[self.table].items()}
        return found.get(stored, UNKNOWN)


@dataclass(frozen=True)
class Each(Rule):
    """A tuple with a value for each part of an object, such as each button or state.

    The property is an array, and its index 0 belongs to the first part. None is a part that has no
    entry. *rule* is the rule of each value, and *most* is the highest number of parts. If *gaps* is
    False, each part needs an entry.
    """

    rule: Rule
    most: int
    gaps: bool = True

    def __post_init__(self) -> None:
        if self.rule.unset is not None:
            raise TypeError("A Flag cannot be in an array. Use OnOff, because each entry counts.")

    @property
    def accepts(self) -> str:
        return f"It takes a tuple of 1 to {self.most} values. For each value: {self.rule.accepts}"

    @property
    def refers(self) -> bool:
        return self.rule.refers

    def check(self, value: object) -> str | None:
        if not isinstance(value, tuple) or not 1 <= len(value) <= self.most:
            return f"Pass a tuple of 1 to {self.most} values."
        for index, item in enumerate(value):
            if item is not None and (problem := self.rule.check(item)):
                return f"[{index}] is {cut(shown(item))}. {problem}"
        if not self.gaps and None in value:
            return f"[{value.index(None)}] is None. Each value is needed."
        if value[-1] is None:
            return "The last value is None. Leave it out, because the file does not hold it."
        return None

    def held(self, value: Any) -> Any:
        found = tuple(None if item is None else self.rule.held(item) for item in value)
        # Not ==, because a member of an enum is equal to its number.
        return value if all(map(operator.is_, found, value)) else found

    def items(self, path: str, value: Any) -> Iterator[tuple[str, Rule, Any]]:
        for index, item in enumerate(value):
            if item is not None:
                yield from self.rule.items(f"{path}[{index}]", item)

    def encode(self, value: Any) -> Any:
        return tuple((n, self.rule.encode(v)) for n, v in enumerate(value) if v is not None)

    def store(self, value: Any, maps: Maps) -> Any:
        return tuple((n, self.rule.store(v, maps)) for n, v in enumerate(value) if v is not None)

    def decode(self, stored: Any) -> Any:
        return self._read(stored, self.rule.decode)

    def load(self, stored: Any, names: Names) -> Any:
        return self._read(stored, lambda item: self.rule.load(item, names))

    def _read(self, stored: Any, read: Callable[[Any], Any]) -> Any:
        """Return the tuple of the array *stored*, or `UNKNOWN` if one of its values is not known.

        A tuple cannot hold an array whose indexes do not go up.
        """
        if not isinstance(stored, tuple) or not stored:
            return UNKNOWN
        indexes = [index for index, _ in stored]
        if indexes != sorted(set(indexes)) or indexes[-1] >= self.most:
            return UNKNOWN
        result: list[Any] = [None] * (indexes[-1] + 1)
        for index, item in stored:
            result[index] = read(item)
            if result[index] is UNKNOWN:
                return UNKNOWN
        value = tuple(result)
        return UNKNOWN if self.check(value) else value


@dataclass(frozen=True)
class One(Each):
    """A single value that the file holds as an array with one entry."""

    most: int = 1

    @property
    def accepts(self) -> str:
        return self.rule.accepts

    def check(self, value: object) -> str | None:
        return self.rule.check(value)

    def held(self, value: Any) -> Any:
        return self.rule.held(value)

    def items(self, path: str, value: Any) -> Iterator[tuple[str, Rule, Any]]:
        yield from self.rule.items(path, value)

    def encode(self, value: Any) -> Any:
        return super().encode((value,))

    def store(self, value: Any, maps: Maps) -> Any:
        return super().store((value,), maps)

    def _read(self, stored: Any, read: Callable[[Any], Any]) -> Any:
        if not isinstance(stored, tuple) or [index for index, _ in stored] != [0]:
            return UNKNOWN
        return read(stored[0][1])


FLAG = Flag()
ON_OFF = OnOff()
FONT = FontRef()
COLOR = Int(0, 127)
EFFECT = choice(FillEffect)
NUMBER = Number()
FRAME = FrameChoice(frozenset(Frame), Frame)


@dataclass(frozen=True)
class Prop:
    """A setting: the path of its field, such as `on.back_color`, its property ID and rule."""

    path: str
    id: int
    rule: Rule


def group(prefix: str, *items: tuple[str, int, Rule]) -> tuple[Prop, ...]:
    """Return the rows of the group of fields with the name *prefix*."""
    return tuple(Prop(f"{prefix}.{name}", key, rule) for name, key, rule in items)


def rows(*items: tuple[str, int, Rule]) -> tuple[Prop, ...]:
    """Return the rows of fields that are in no group."""
    return tuple(Prop(name, key, rule) for name, key, rule in items)


OPTIONS: Mapping[str, tuple[str, ...]] = {
    "look": ("object_style",),
    "press_delay": ("press_delay", "press_delay_seconds"),
    "release_delay": ("release_delay", "release_delay_seconds"),
    "label": ("label.shown", "label.text"),
    "record_tag": ("record_by_tag", "record_tag"),
    "clear_tag": ("clear_by_tag", "clear_tag"),
    "x_axis.title": ("x_axis.title_shown", "x_axis.title"),
    "y_axis.title": ("y_axis.title_shown", "y_axis.title"),
}
"""The settings with another name than their field, or with two fields, and the paths of the fields.

If there are two paths, the first is the flag that turns the second one on. An entry applies to each
function that has an argument with its name, and ``settings=`` then refuses the paths. An entry with
the name of its own flag, such as ``release_delay``, needs no argument.

``look`` changes how an object is drawn, and never what a press does. If ``object_style`` of a type
changes what a press does, its function has no ``look``. If a word of ``look`` sets more than
``object_style``, or adds another type of object, give `adds` a `Looks`.

To give another setting an argument, add an entry. Add the argument to the signature of each function
whose object has the fields, and pass it on to `Call`. Then run ``devtools/gen_settings.py``. The
paths are the same for all functions. So an argument that sets ``on.font`` of a button and
``value.font`` of a number needs more than an entry. A setting with a dot in its name gets another name
with its argument, so old code with the setting stops with an error.
"""
OPTION_OF = {path: name for name, paths in OPTIONS.items() for path in paths}


@dataclass(frozen=True)
class Setting:
    """What ``settings=`` calls *name*, with the rows of the fields that it sets."""

    name: str
    props: tuple[Prop, ...]
    looks: Looks | None = None

    @property
    def rule(self) -> Rule:
        return self.looks or self.props[-1].rule

    def fields(self, value: Any) -> dict[str, Any]:
        """Return the fields for *value*, by path. None and "" turn off a setting that has a flag."""
        if self.looks is not None:
            plain = {prop.path: value for prop in self.props}
            if value is None:
                return plain
            return dict(self.looks.fields.get(self.looks.held(value), plain))
        *flags, last = self.props
        if flags and value == "":
            value = None
        return {**{flag.path: value is not None for flag in flags}, last.path: value}


def settings_of(
    props: tuple[Prop, ...], arguments: Collection[str], looks: Looks | None = None
) -> dict[str, Setting]:
    """Return the settings of a function with *arguments* whose object has the rows *props*.

    *looks* has the words of ``look``, if the function has words of its own.
    """
    found: dict[str, Setting] = {}
    for prop in props:
        option = OPTION_OF.get(prop.path, "")
        name = option if option in {*arguments, *OPTIONS.get(option, ())} else prop.path
        before = found[name].props if name in found else ()
        found[name] = Setting(name, (*before, prop))
    if looks is not None:
        found["look"] = Setting("look", found["look"].props if "look" in found else (), looks)
    return found


def caption(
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
    """Return the rows of a `Caption`: its property IDs, and the most characters of its text."""
    return group(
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


# The rows that several types share. The order of the rows of a type is the order of the properties
# in the file.
NAME = rows(("name", 0x61F6, Text(40)))
FRAME_TYPE = rows(("frame", 0x21FB, FRAME))
STYLE = rows(("object_style", 0x2674, choice(ObjectStyle)))
ON = caption("on", 0x6290, 0x30DB, 0x30DC, 0x3292, 0x312E, 0x2294, 0x1291, 0x1293)
OFF = caption("off", 0x6295, 0x30DD, 0x30DE, 0x3297, 0x312F, 0x2299, 0x1296, 0x1298)
LABEL = group(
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
VISIBILITY = group(
    "visibility",
    ("enabled", 0x13E9, FLAG),
    ("tag", 0x307D, TagRef(COMPARED, "visibility.enabled", writes=False)),
    ("condition", 0x23EB, choice(Condition)),
    ("value", 0x53EC, NUMBER),
)
PASSWORD = rows(("password", 0x141B, FLAG))
END = rows(("locked", 0x11FE, FLAG), ("description", 0x61F7, Text(400)))


def content_rows(limit: int) -> tuple[Prop, ...]:
    """Return the rows of the only text of an object, which has at most *limit* characters."""
    return caption(
        "content", 0x628B, 0x30D9, 0x30DA, 0x328D, 0x312D, 0x228F, 0x128C, 0x128E, limit=limit
    )


def tag_row(types: TagTypes, *, writes: bool) -> tuple[Prop, ...]:
    """Return the row of the tag that an object shows or changes. Every object needs it.

    *writes* is that of `TagRef`.
    """
    return rows(("tag", 0x3065, TagRef(types, needed=True, writes=writes)))
