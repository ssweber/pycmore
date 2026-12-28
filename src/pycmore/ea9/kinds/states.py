"""The text that changes with a number."""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import KW_ONLY, dataclass, field, replace
from enum import IntEnum
from typing import TYPE_CHECKING, Any, ClassVar, Self

from ...tags import TagDataType
from .._draw import Face, text_lines
from .._fonts import Font
from .._object import Caption, Label, ProjectContents, StyledObject
from .._schema import (
    COLOR,
    COMPARED,
    DISCRETE,
    EFFECT,
    END,
    FONT,
    FRAME_TYPE,
    LABEL,
    NAME,
    ON_OFF,
    UNKNOWN,
    VISIBILITY,
    WHOLE_NUMBERS,
    Alignment,
    Each,
    Int,
    LanguageText,
    Prop,
    Rule,
    TagTypes,
    choice,
    rows,
    tag_row,
)
from ..themes import STATES

if TYPE_CHECKING:
    from ..themes import Theme

__all__ = ["MultiStateIndicator", "OtherNumber"]

MOST_STATES = 255
"""The most texts of a `MultiStateIndicator`. An array of the file has at most 255 entries."""
STATE_TEXT = LanguageText(500)
"""The rule of each text. The editor allows 200 characters, and C-more 9.03 kept 500."""
NUMBER_TYPE = 1
"""The value of NUMBERTYPE that pycmore writes. C-more 9.03 showed the same texts with 0, 1, 2 and 3."""
_LOWEST, _HIGHEST = -(2**31), 2**32 - 1
_WHOLE = TagTypes(
    COMPARED.types - DISCRETE.types,
    "Pass a tag that holds a whole number. For a bit, pass on= and off= in place of states=.",
)


# The look of an object whose number has no text, as in the simulator of C-more 9.03.
_OTHER_FONT, _OTHER_BACK = Font("Arial", 9), 12


class OtherNumber(IntEnum):
    """What a `text_display` shows for a number that is not in ``states=``.

    `error_message` shows the number, as in "MESSAGE 7 NOT PROGRAMMED".
    """

    ERROR_MESSAGE = 0
    NOTHING = 1
    LAST_TEXT = 2


@dataclass(frozen=True)
class StateNumber(Rule):
    """A number of a tag of 16 or 32 bits, with or without a sign.

    The file holds 32 bits, and does not say whether the tag has a sign. So a number above 2147483647 reads
    back as the negative number with the same bits.
    """

    @property
    def accepts(self) -> str:
        return f"It takes {_LOWEST} to {_HIGHEST}."

    def check(self, value: object) -> str | None:
        if type(value) is int and _LOWEST <= value <= _HIGHEST:
            return None
        return f"Pass a whole number from {_LOWEST} to {_HIGHEST}."

    def encode(self, value: Any) -> int:
        return value % 2**32

    def decode(self, stored: Any) -> Any:
        if type(stored) is not int or not 0 <= stored < 2**32:
            return UNKNOWN
        return stored - 2**32 if stored >= 2**31 else stored


def _each(rule: Rule) -> Each:
    return Each(rule, MOST_STATES, gaps=False)


@dataclass(frozen=True)
class MultiStateIndicator(StyledObject):
    """A text for each number of a tag. Each text has its own colors and font.

    `numbers` has the numbers in any order, and `texts` has the text of each. The other tuples have an entry
    for each number too. C-more 9.03 calls the object a Message Display, and it holds its own messages.

    `write_ea9` refuses these:

    - no tag, or no texts
    - a tuple that does not have an entry for each text. Only `back_effects`, `text_blinks` and
      `back_blinks` can be None.
    - a number two times, or one that the tag cannot hold
    - a Floating_PT_32 tag, because C-more finds no text for a number such as 1.5
    - a `number_type` other than 1
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *tag_row(_WHOLE, writes=False),
        *rows(
            ("number_type", 0x26A2, Int(0, 3)),
            ("other_number", 0x26A1, choice(OtherNumber)),
            ("alignment", 0x228F, choice(Alignment)),
            ("used", 0x9708, _each(ON_OFF)),
            ("numbers", 0xC548, _each(StateNumber())),
            ("texts", 0xE70A, _each(STATE_TEXT)),
            ("text_colors", 0xB10E, _each(COLOR)),
            ("back_colors", 0xB10F, _each(COLOR)),
            ("back_effects", 0xB2A0, _each(EFFECT)),
            ("fonts", 0xB140, _each(FONT)),
            ("text_blinks", 0x929F, _each(ON_OFF)),
            ("back_blinks", 0x92A1, _each(ON_OFF)),
        ),
        *LABEL,
        *VISIBILITY,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = ("reading", *STATES)
    MICRO_ADVICE: ClassVar[str] = (
        "In a stack, add a text for each number instead, such as "
        'text("Filling", visible=when("Step", "==", 1)).'
    )
    DRAWN: ClassVar[frozenset[str]] = frozenset(
        {"alignment", "texts", "text_colors", "back_colors", "fonts"}
    )
    # The preview shows a text of the object. `remark` names the numbers.
    NO_LOOK: ClassVar[frozenset[str | int]] = frozenset(
        {"number_type", "other_number", "used", "numbers"}
    )
    PLAIN: ClassVar[Mapping[str, object]] = {
        "back_effects": 0,
        "text_blinks": False,
        "back_blinks": False,
    }
    PLACEHOLDERS: ClassVar[frozenset[str]] = frozenset({"MULTI STATE TEXT"})

    _: KW_ONLY
    tag: str | None = None
    number_type: int | None = None
    other_number: OtherNumber | None = None
    alignment: Alignment | None = None
    #: True for each text. The EA9 editor sets it, and C-more 9.03 showed the same without it.
    used: tuple[bool, ...] | None = None
    numbers: tuple[int, ...] | None = None
    texts: tuple[str | tuple[str, ...], ...] | None = None
    text_colors: tuple[int, ...] | None = None
    back_colors: tuple[int, ...] | None = None
    back_effects: tuple[int, ...] | None = None
    fonts: tuple[Font, ...] | None = None
    text_blinks: tuple[bool, ...] | None = None
    back_blinks: tuple[bool, ...] | None = None
    label: Label = field(default_factory=Label)

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        found: dict[str, Any] = {"frame": theme.frame, "other_number": OtherNumber.NOTHING}
        if count := len(self.texts or ()):
            colors = theme.colors(role)
            # C-more draws a state without its own colors in black on gray, so each state gets them.
            found |= {
                "text_colors": (colors.text,) * count,
                "back_colors": (colors.back,) * count,
                "fonts": (theme.value_font,) * count,
            }
        return found

    def as_read(self, project: ProjectContents) -> tuple[Self, list[tuple[str, object, str]]]:
        obj, notes = super().as_read(project)
        tag = self.known_tag(project, "tag")
        if tag is None or tag.data_type != TagDataType.UNSIGNED_INT_32:
            return obj, notes
        return replace(obj, numbers=self.numbers and tuple(n % 2**32 for n in self.numbers)), notes

    def problems(self, project: ProjectContents) -> Iterator[str]:
        if self.number_type != NUMBER_TYPE:
            yield f"number_type is {self.number_type}. Pass {NUMBER_TYPE}."
        if self.texts is None:
            yield "texts is None. Pass a text for each number."
            return
        count = len(self.texts)
        for name in ("numbers", "used", "text_colors", "back_colors", "fonts"):
            if (found := len(getattr(self, name) or ())) != count:
                yield _uneven(name, found, count)
        for name in ("back_effects", "text_blinks", "back_blinks"):
            entries = getattr(self, name)
            if entries is not None and len(entries) != count:
                yield _uneven(name, len(entries), count)
        numbers = self.numbers or ()
        if len(set(numbers)) < len(numbers):
            yield "numbers has a number two times. Pass each number one time."
        tag = self.known_tag(project, "tag")
        if tag is None:
            return
        low, high = WHOLE_NUMBERS[tag.data_type]
        if wrong := [number for number in numbers if not low <= number <= high]:
            yield (
                f"There is a text for {wrong[0]}. The tag {self.tag!r} is of the type {tag.data_type}, "
                f"which holds {low} to {high}. Remove that number, or use another tag."
            )

    def states(self) -> dict[str, str]:
        numbers = self.numbers or (0,)
        names = ("off", "on", *(f"on {n}" for n in range(2, len(numbers))))
        return {
            name: f"while the number is {number}"
            for name, number in zip(names, numbers, strict=False)
        }

    def value_state(self, state: str) -> str:
        if (value := self.seen.get(self.tag or "")) is None:
            return state
        names = dict(zip(self.numbers or (), self.states(), strict=False))
        return names.get(value, state if self.other_number == OtherNumber.LAST_TEXT else "other")

    def guess(self) -> str | None:
        value = self.seen.get(self.tag or "")
        if self.other_number != OtherNumber.LAST_TEXT or value in (None, *(self.numbers or ())):
            return None
        return f"C-more keeps the last text for {value}, and pycmore does not know that text."

    def face(self, state: str) -> Face:
        if state == "other":
            other = f"MESSAGE {self.seen[self.tag or '']} NOT PROGRAMMED"
            text = None if self.other_number == OtherNumber.NOTHING else other
            style = Caption(text, 0, _OTHER_BACK, font=_OTHER_FONT)
            return Face(text_lines(text, _OTHER_FONT), style, sunken=True)
        n = 0 if state == "off" else int(state.removeprefix("on") or 1)
        n = n if n < len(self.texts or ()) else 0  # With one text, both pictures show it.

        def entry(values: Sequence[Any] | None) -> Any:
            return values[n] if values is not None and n < len(values) else None

        text, font = entry(self.texts), entry(self.fonts)
        style = Caption(text, entry(self.text_colors), entry(self.back_colors), font=font)
        return Face(text_lines(text, font), style, self.alignment, sunken=True)

    def remark(self) -> str | None:
        numbers = self.numbers or ()
        if len(numbers) < 2:
            return None
        more = f" and {len(numbers) - 10} more" if len(numbers) > 10 else ""
        return (
            f"It has a text for each of these numbers: {', '.join(map(str, numbers[:10]))}{more}."
        )


def _uneven(name: str, found: int, count: int) -> str:
    return (
        f"{name} has {found} {'entry' if found == 1 else 'entries'}, and the number of texts is "
        f"{count}. Pass one entry for each text, in the order of the texts."
    )
