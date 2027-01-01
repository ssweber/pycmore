"""The text that changes with a number."""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import KW_ONLY, dataclass, field, replace
from enum import IntEnum
from itertools import count as numbers_from
from typing import TYPE_CHECKING, Any, ClassVar, Self

from ...tags import TagDataType
from .._calls import NAME_LENGTH
from .._draw import (
    Face,
    FontFlaw,
    TextFlaw,
    in_languages,
    micro_text_edges,
    several_lines,
    text_lines,
)
from .._fonts import Font
from .._object import Caption, Label, ProjectContents, StyledObject, Visibility, Whole
from .._rect import Rect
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
    Condition,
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
from .._values import shown
from .._warned import Flaw
from ..themes import STATES
from .texts import LABEL_SPACE, StaticText, label_height, label_text, without_label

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
_MOST_PIXELS = 1000  # The most pixels that `_way_to_fit` adds to a side.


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
    - a `number_type` other than 1. In the simulators of the EA9 editor 6.80 and of C-more 9.03, 0 to 3 showed the
      same texts for a Signed_int_16 tag, so `read_ea9` always returns 1.

    C-more Micro does not have the type. `parts` has the objects that take its place there.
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
    BCD_STATES: ClassVar[tuple[str, str, str] | None] = ("numbers", "other_number", "text")
    MICRO_ADVICE: ClassVar[str] = (
        "Add a StaticText for each number, with a `visibility` that compares the tag with that number. "
        "text_display() in a `Panel` block does that."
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
    # On a C-more Micro, `parts` has a text of its own for the label, and that takes only its own lines.
    MICRO_REST: ClassVar[int | None] = None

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
        tag, kind = self.known_tag(project, "tag"), obj.number_type
        ids = {prop.path: prop.id for prop in self.SETTINGS}
        if kind != NUMBER_TYPE and all(item.id != ids["number_type"] for item in obj.extra):
            obj = replace(obj, number_type=NUMBER_TYPE)
            if kind is not None:
                why = f"It has no effect. pycmore writes {NUMBER_TYPE}."
                notes = [*notes, ("number_type", kind, why)]
        if tag is not None and tag.data_type == TagDataType.UNSIGNED_INT_32 and obj.numbers:
            obj = replace(obj, numbers=tuple(n % 2**32 for n in obj.numbers))
        return obj, notes

    def wrong_numbers(self, project: ProjectContents) -> Iterator[Flaw]:
        # On a C-more Micro, the conditions of the `parts` compare the number, and not the bits of a BCD tag.
        return iter(()) if project.micro else super().wrong_numbers(project)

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
        if project.micro and self.visibility.enabled and (why := self._condition_problem()):
            yield why
        tag = self.known_tag(project, "tag")
        if tag is None:
            return
        low, high = WHOLE_NUMBERS[tag.data_type]
        if wrong := [number for number in numbers if not low <= number <= high]:
            yield (
                f"There is a text for {wrong[0]}. The tag {self.tag!r} is of the type {tag.data_type}, "
                f"which holds {low} to {high}. Remove that number, or use another tag."
            )

    def _condition_problem(self) -> str | None:
        """Return why the texts of a C-more Micro cannot have the condition of the object, or None.

        Each of them has a condition already, and an object can have only one.
        """
        if self.visibility.tag != self.tag:
            free = next(n for n in numbers_from() if n not in (self.numbers or ()))
            return (
                f"visible= uses the tag {self.visibility.tag!r}. On a C-more Micro, it can use only the tag of the "
                f"text_display. Pass visible=when({shown(self.tag)}, '!=', {free}), and let your PLC write {free} "
                "while the operator must not see the text."
            )
        if not self._seen_numbers():
            return (
                "visible= is false for each number of states=, so no text would ever show. Pass a condition that "
                "is true for at least one of these numbers, or leave visible= out."
            )
        return None

    def _seen_numbers(self) -> list[int]:
        """Return the positions of the numbers for which the condition of the object is true."""
        condition = self.visibility
        return [
            n
            for n, number in enumerate(self.numbers or ())
            if not condition.enabled or condition.is_true(number)
        ]

    def text_height(self, height: int, width: int | None, project: ProjectContents) -> int:
        if not self.micro:
            return super().text_height(height, width, project)
        label = self.shown_label()
        strip = self._strip(label)
        # *height* has room for a label of one line, and the lines after that one add their height.
        one_line = label and replace(label, text="")
        least = max(1, height - self._strip(one_line))
        texts = (self._text(n, self.rect) for n in range(len(self.texts or ())))
        return max((t.text_height(least, width, project) for t in texts), default=0) + strip

    def parts(self) -> tuple[StyledObject, ...]:
        """Return the object, or for a C-more Micro a text for each number.

        Each text shows only while the tag has its number, so no two of them ever show at the same time. For any
        other number, only the label shows. A CM5 shows an empty gray box then. An object for that box would lie
        below each text, and nobody has tried on a panel whether the texts stay whole.
        """
        if not self.micro:
            return (self,)
        found = self._texts()
        kept = {"above": self.above, "description": self.description, "is_label": False}
        found[0] = replace(found[0], name=self.name, **kept)
        way = self._way_to_fit(found)
        flaws = [
            flaw
            if isinstance(flaw, FontFlaw)
            else TextFlaw(f"{start}{flaw}".removesuffix(f" {way}."), f"{start}{flaw.short}")
            for part in found[1:]
            for start, flaw in part.text_flaws(micro=True, way=way)
        ]
        whole = Whole(self.rect, way, tuple(dict.fromkeys(flaws)), self)
        return tuple(replace(part, whole=whole) for part in found)

    def _texts(self) -> list[StaticText]:
        """Return the text of the label, if there is one, and then the texts of the numbers that can show."""
        found, label = [], self.shown_label()
        more = self._strip(label) - label_height(label, micro=True)
        rect, strip = without_label(self.rect, label, micro=True, edges=more)
        if label is not None and strip is not None:
            # A CM5 draws its frame around the label too.
            found.append(replace(label_text(self, label, strip), frame=self.frame))
        for order, n in enumerate(self._seen_numbers()):
            # Without a value of the tag, the preview shows the first text, as for a CM5.
            found.append(replace(self._text(n, rect), in_stack=self.in_stack or order > 0))
        return found

    def _way_to_fit(self, parts: Sequence[StaticText]) -> str | None:
        """Return the change of the object after which each of its *parts* fits, or None if they fit."""

        def is_cut(part: StaticText) -> bool:
            flaws = part.text_flaws(micro=True)
            return any(not isinstance(flaw, FontFlaw) for _, flaw in flaws)

        def larger(obj: StyledObject, wider: int, higher: int) -> Any:
            rect = obj.rect
            size = replace(rect, width=rect.width + wider, height=rect.height + higher)
            return replace(obj, rect=size)

        def fits(wider: int, higher: int) -> bool:
            if several:
                # A low object cuts off the label too. Then the label takes the first pixels that you add.
                return not any(map(is_cut, larger(self, wider, higher)._texts()))
            return not any(is_cut(larger(part, wider, higher)) for part in cut)

        if not (cut := [part for part in parts if is_cut(part)]):
            return None
        several = any(map(several_lines, in_languages(self.shown_label())))
        rect, sizes = self.rect, range(1, _MOST_PIXELS + 1)
        for side, wider, higher in ((rect.height, 0, 1), (rect.width, 1, 0)):
            more = bisect_left(sizes, True, key=lambda n: fits(n * wider, n * higher))
            if more < len(sizes):
                what = "high" if higher else "wide"
                return f"Make it at least {side + sizes[more]} pixels {what}, or use a shorter text or a smaller font"
        return "Use a shorter text or a smaller font"

    def _strip(self, label: Label | None) -> int:
        """Return the height that a text for *label* and its frame needs in each language, or 0 without a label."""
        highest = max((label_height(each, micro=True) for each in in_languages(label)), default=0)
        _, edges = micro_text_edges(self.shown_frame(), None, groove=True, height=0)
        return highest and highest + max(0, edges - LABEL_SPACE)

    def _text(self, n: int, rect: Rect) -> StaticText:
        """Return the text at the position *n* as an object in *rect*."""

        def entry(values: Sequence[Any] | None) -> Any:
            return None if values is None else values[n]

        number = entry(self.numbers)
        look = Caption(
            entry(self.texts),
            entry(self.text_colors),
            entry(self.back_colors),
            entry(self.back_effects),
            entry(self.fonts),
            self.alignment,
        )
        end = f"_Text{number}" if number >= 0 else f"_TextMinus{-number}"
        return StaticText(
            self.name[: NAME_LENGTH - len(end)] + end,
            rect,
            frame=self.frame,
            content=look,
            visibility=Visibility(True, self.tag, Condition.EQUAL, number, from_when=True),
            locked=self.locked,
            added_by=self.added_by,
            known_tags=self.known_tags,
            is_label=True,
            micro=True,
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
