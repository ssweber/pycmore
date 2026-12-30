"""The buttons that write a value, or the value of another tag, to each of several tags."""

from __future__ import annotations

import re
import struct
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import KW_ONLY, dataclass, field, replace
from decimal import Decimal
from enum import IntEnum
from typing import TYPE_CHECKING, Any, ClassVar, Literal, Self, Unpack

from ...tags import Tag, TagDataType
from .._calls import Call, Common, _cut, adds
from .._checks import shares_address
from .._draw import Face, text_lines
from .._object import Caption, Label, ProjectContents, StyledObject, colored
from .._schema import (
    DISCRETE,
    END,
    FLAG,
    FRAME_TYPE,
    LABEL,
    NAME,
    NO_INTERLOCK,
    NUMBER,
    NUMERIC,
    PASSWORD,
    STYLE,
    VISIBILITY,
    WHOLE_NUMBERS,
    Each,
    ObjectStyle,
    Prop,
    TagRef,
    TagTypes,
    Text,
    choice,
    content_rows,
    rows,
)
from .._sizes import BUTTON, LABELED_BUTTON, SMALL_BUTTON
from .._values import plain, shown
from ..themes import BUTTONS
from .numbers import NOTIFICATION, Notification

if TYPE_CHECKING:
    from .._settings import RecipeButtonSettings
    from ..themes import Theme

__all__ = ["Recipe", "RecipeSource", "RecipeType", "recipe_button"]

_MOST = 99  # The most values in C-more's table of a recipe.
_ANY_TAG = TagTypes(frozenset(TagDataType), "Pass a tag for each value.")
_TEXT = Text(128)
TWICE = "The tag is there twice. Pass each tag one time."
_OWN_VALUES = "It says where the values come from. Without it, C-more writes those of the object."
_BOTH = "values has a value for this tag too. Pass each tag in only one of the two."
_FROM = " To write the value of another tag, use values_from=."
_NO_COPY = "sources does not say that the button copies from it."
# In C-more 9.03, the dialog of a recipe fails on a larger number.
_LARGEST_FLOAT = 7.9e28
_PRINTABLE = re.compile("[ -~]+")


class RecipeType(IntEnum):
    """How C-more writes a value of a recipe to its tag."""

    DISCRETE = 0
    SIGNED = 1
    UNSIGNED = 2
    HEX = 3
    OCTAL = 4
    BCD = 5
    FLOAT = 6
    TEXT = 7


class RecipeSource(IntEnum):
    """Where C-more gets a value of a recipe."""

    VALUE = 0
    TAG = 1


_TYPES: dict[str, RecipeType] = {
    TagDataType.DISCRETE: RecipeType.DISCRETE,
    TagDataType.SIGNED_INT_16: RecipeType.SIGNED,
    TagDataType.SIGNED_INT_32: RecipeType.SIGNED,
    TagDataType.UNSIGNED_INT_16: RecipeType.UNSIGNED,
    TagDataType.UNSIGNED_INT_32: RecipeType.UNSIGNED,
    TagDataType.BCD_INT_16: RecipeType.BCD,
    TagDataType.BCD_INT_32: RecipeType.BCD,
    TagDataType.FLOATING_PT_32: RecipeType.FLOAT,
    TagDataType.ASCII_STRING: RecipeType.TEXT,
}


@dataclass(frozen=True)
class Recipe(StyledObject):
    """A button that writes a value to each of its `tags`.

    The value of a tag is at the same place in `numbers`, or in `texts` for an Ascii_String tag. If `sources`
    has `RecipeSource.TAG` at that place, the button writes the value of the tag in `source_tags` instead.
    `write_ea9` sets `data_types` from the types of the tags. `"discrete"` says that the
    number stands for True or False, and `write_ea9` then refuses a tag of another type.

    A Discrete tag with no number is off. The sample projects of the EA9 editor have such rows, and
    pycmore assumes that the editor leaves out the number of a bit that is off. `write_ea9` writes
    the 0. It refuses a tag of another type that has no value.

    The help of C-more says that the recipe also loads when `load_tag` comes on, while
    `use_load_tag` is on and the screen with the object is active.

    `write_ea9` refuses every `password`, because pycmore cannot set the password group of an object yet. It also
    refuses these settings in `extra`: an interlock, because C-more drops it, and the setting for the values
    of a recipe sheet.
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *rows(
            ("tags", 0xB085, Each(TagRef(_ANY_TAG, needed=True, writes=True), _MOST, gaps=False)),
            ("numbers", 0xD57C, Each(NUMBER, _MOST)),
            ("texts", 0xE57E, Each(_TEXT, _MOST)),
            ("data_types", 0xA57D, Each(choice(RecipeType), _MOST)),
            ("sources", 0xA57B, Each(choice(RecipeSource), _MOST)),
            ("source_tags", 0xB095, Each(TagRef(_ANY_TAG, needed=False, writes=False), _MOST)),
            ("use_load_tag", 0x1760, FLAG),
            ("load_tag", 0x30A0, TagRef(DISCRETE, "use_load_tag", writes=False)),
        ),
        *STYLE,
        *content_rows(40),
        *LABEL,
        *NOTIFICATION,
        *VISIBILITY,
        *PASSWORD,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = BUTTONS
    PRESSABLE: ClassVar[bool] = True
    EXTRA_NAMES: ClassVar[Mapping[int, str]] = {0x2678: "RECIPE"}
    REFUSED_EXTRA: ClassVar[Mapping[int, str]] = NO_INTERLOCK | dict.fromkeys(
        EXTRA_NAMES, _OWN_VALUES
    )
    ARGUMENTS: ClassVar[Mapping[str, str]] = {
        "tags": "values",
        "sources": "values_from",
        "source_tags": "values_from",
    }
    IN_TAG: ClassVar[Mapping[str, str]] = {"numbers": "tags"}
    # What a press writes and when, PASSWORDMASTER and PASSWORDGROUP.
    NO_LOOK: ClassVar[frozenset[str | int]] = frozenset(
        {"tags", "numbers", "texts", "data_types", "sources", "source_tags"}
        | {"use_load_tag", "load_tag", 0x141C, 0x241D}
    ) | {prop.path for prop in NOTIFICATION}
    PLACEHOLDERS: ClassVar[frozenset[str]] = frozenset({"RECIPE"})

    _: KW_ONLY
    tags: tuple[str, ...] | None = None
    numbers: tuple[float | None, ...] | None = None
    texts: tuple[str | None, ...] | None = None
    data_types: tuple[RecipeType | None, ...] | None = None
    sources: tuple[RecipeSource | None, ...] | None = None
    source_tags: tuple[str | None, ...] | None = None
    use_load_tag: bool = False
    load_tag: str | None = None
    object_style: ObjectStyle | None = None
    content: Caption = field(default_factory=Caption)
    label: Label = field(default_factory=Label)
    notification: Notification = field(default_factory=Notification)
    password: bool = False

    def press_effect(self) -> dict[str, object]:
        return super().press_effect() | {name: value for _, name, value in self._values()}

    def seen_tags(self) -> set[str]:
        # The button does not show the value of a tag that it writes or copies.
        hidden = ("tags", "source_tags")
        shown = {path for path, *_ in self.used_tags() if path.partition("[")[0] not in hidden}
        return super().seen_tags() & {name for path, name, _ in self.used_tags() if path in shown}

    def argument_at(self, path: str) -> str | None:
        field_name, _, index = path.rstrip("]").partition("[")
        if field_name != "tags" or not index:
            return None
        return "values_from" if self._copies(int(index)) else "values"

    def _copies(self, n: int) -> bool:
        """Return whether the button copies the value of row *n* from another tag."""
        return self.sources is not None and self.sources[n : n + 1] == (RecipeSource.TAG,)

    def tag_copies(self) -> Iterator[tuple[str, str]]:
        for n, (name, source) in enumerate(
            zip(self.tags or (), self.source_tags or (), strict=False)
        ):
            if source is not None and self._copies(n):
                yield source, name

    def _values(self) -> Iterator[tuple[int, str, bool | float | str]]:
        """Yield the index, the tag and the value of each row that does not copy its value."""
        for n, name in enumerate(self.tags or ()):
            if self._copies(n):
                continue
            number, text, kind = (self._at(path, n) for path in ("numbers", "texts", "data_types"))
            value = number if text is None else text
            if value is None:
                value = "" if kind == RecipeType.TEXT else False
            if kind == RecipeType.DISCRETE and value in (0, 1):
                value = bool(value)
            yield n, name, value

    def used_tags(self) -> Iterator[tuple[str, str, TagTypes]]:
        values = {f"tags[{n}]": value for n, _, value in self._values()}
        for path, name, types in super().used_tags():
            if path in values:
                types = types_for(values[path])
                if isinstance(values[path], str):
                    types = replace(types, choose=types.choose + _FROM)
            yield path, name, types

    def as_read(self, project: ProjectContents) -> tuple[Self, list[tuple[str, object, str]]]:
        reasons = {
            "numbers": "The button copies the value of another tag there.",
            "texts": "The button copies the value of another tag there.",
            "source_tags": "The button writes a fixed value there.",
        }
        fields: dict[str, Any] = {}
        obj, found = super().as_read(project)
        for path, reason in reasons.items():
            values = getattr(self, path)
            used = [
                value if self._copies(n) == (path == "source_tags") else None
                for n, value in enumerate(values or ())
            ]
            if (kept := _array(used)) != values:
                fields[path] = kept
                # C-more can leave a 0 there.
                if any(value and used[n] is None for n, value in enumerate(values)):
                    found.append((path, values, f"A part of it has no effect. {reason}"))
        return replace(obj, **fields), found

    def problems(self, project: ProjectContents) -> Iterator[str]:
        names = self.tags or ()
        # `tag_problems` reports a tag of another type.
        known = {
            path: project.tags[name]
            for path, name, types in self.used_tags()
            if name in project.tags and project.tags[name].data_type in types.types
        }
        for path in ("numbers", "texts", "data_types", "sources", "source_tags"):
            if names and len(getattr(self, path) or ()) > len(names):
                yield f"{path} has more values than tags has tags. {_ANY_TAG.choose}"
        for n, name, value in self._values():
            tag = known.get(f"tags[{n}]")
            reason = value_problem(value, tag) or self._type_problem(n, tag)
            if name in names[:n]:
                reason = TWICE
            if reason:
                yield f"values has {shown(value)} for {name!r}. {reason}"
            if source := self._at("source_tags", n):
                yield f"source_tags has {source!r} for {name!r}. {_NO_COPY}"
        for n, name in enumerate(names):
            if not self._copies(n):
                continue
            source = self._at("source_tags", n)
            if source is None:
                yield f"sources says that the button copies the value for {name!r}, and source_tags has no tag."
                continue
            tag = known.get(f"tags[{n}]")
            reason = self._copy_problem(source, name, project) or self._type_problem(n, tag)
            if name in names[:n]:
                reason = TWICE if self._copies(names.index(name)) else _BOTH
            elif self._at("numbers", n) is not None or self._at("texts", n) is not None:
                reason = _BOTH
            if reason:
                yield f"values_from has {source!r} for {name!r}. {reason}"

    def _at(self, path: str, n: int) -> Any:
        """Return the value of row *n* in the field at *path*, or None."""
        return next(iter((getattr(self, path) or ())[n : n + 1]), None)

    def _copy_problem(self, source: str, name: str, project: ProjectContents) -> str | None:
        """Return why the button cannot copy the value of the tag *source* to the tag *name*, or None."""
        if source == name:
            return "It is the same tag. Pass the tag that has the value."
        tags = project.tags
        read, written = tags.get(source), tags.get(name)
        for other in self.tags or ():
            if other == source or shares_address(read, tags.get(other)):
                same = "" if other == source else f", because {other!r} has the same address"
                return (
                    f"The button also writes to {source!r}{same}. Nobody has tested which of its two values a "
                    "press then copies. Use another tag for one of them."
                )
        if read is None or written is None:
            return None
        return copy_problem(read, written, micro=project.micro)

    def _type_problem(self, n: int, tag: Tag | None) -> str | None:
        """Return why the type of value *n* is wrong for *tag*, or None.

        `fitted` writes the type of the tag. So any type of a whole number is right for a signed or an
        unsigned tag, if it is not BCD. In the simulator of C-more Micro, a hexadecimal or an octal value wrote
        the same number to an unsigned tag as a decimal one.
        """
        kind = self._at("data_types", n)
        if kind is None or tag is None or kind == (own := _TYPES[tag.data_type]):
            return None
        integers = (RecipeType.SIGNED, RecipeType.UNSIGNED)
        if kind in (*integers, RecipeType.HEX, RecipeType.OCTAL) and own in integers:
            return None
        return (
            f"data_types has {shown(kind)} for it, and the tag has the type {tag.data_type}. The type does "
            "not fit the tag. Leave data_types out."
        )

    def fitted(self, project: ProjectContents) -> Self:
        types = tuple(_TYPES[project.tags[name].data_type] for name in self.tags or ())
        values: list[bool | float | str | None] = [None] * len(types)
        for n, _, value in self._values():
            values[n] = value
        obj = replace(super().fitted(project), data_types=types or None, numbers=_numbers(values))
        # The number of `RecipeSource.VALUE` is 0, and a row without a number has it too.
        copies = [RecipeSource.TAG if self._copies(n) else None for n in range(len(types))]
        return replace(obj, sources=_array(copies))

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        return {
            "frame": theme.frame,
            **colored("content", theme.colors(role), theme.button_font),
        }

    def face(self, state: str) -> Face:
        content = self.content
        return Face(text_lines(content.text, content.font), content, content.alignment)

    def remark(self) -> str | None:
        found = [f"{shown(value)} to {name}" for _, name, value in self._values()]
        found += [f"the value of {source} to {name}" for source, name in self.tag_copies()]
        return f"A press writes {', '.join(found)}." if found else None


def types_for(value: bool | float | str) -> TagTypes:
    """Return the types of tag that *value* is for."""
    said = f"The value {shown(value)}"
    if isinstance(value, str):
        text = frozenset({TagDataType.ASCII_STRING})
        return TagTypes(text, f"{said} is a text, and only an Ascii_String tag holds one.")
    if isinstance(value, bool):
        return TagTypes(DISCRETE.types, f"{said} is only for a Discrete tag.")
    numbers = NUMERIC.types | DISCRETE.types
    return TagTypes(numbers, f"{said} is a number, and an Ascii_String tag holds a text.")


def plain_problem(value: object, tag: object) -> str | None:
    """Return why no recipe can have *value*, or None. `value_problem` has the rules for each tag.

    *tag* is the tag or its name, for the text of the problem.
    """
    if isinstance(value, str):
        # The rule of `texts` would name the place of the text and not its tag.
        if reason := _TEXT.check(value):
            is_text = isinstance(tag, Tag) and tag.data_type == TagDataType.ASCII_STRING
            return value_problem(value, tag if is_text else None) or reason
    elif not isinstance(value, bool) and NUMBER.check(value):
        return "Pass True, False, a text, or a finite number that a double holds exactly."
    return None


def value_problem(value: bool | float | str, tag: Tag | None) -> str | None:
    """Return why a recipe cannot write *value* to *tag*, or None.

    *tag* has one of the types of `types_for`, or it is None if it is not known.
    """
    if isinstance(value, str) and not _PRINTABLE.fullmatch(value):
        if not value:
            return "C-more shows no value for an empty text. Pass a space."
        return "Pass only printable ASCII characters. No test has shown what a PLC gets for others."
    if tag is None:
        return None
    if isinstance(value, str):
        if len(value) <= tag.data_count:
            return None
        return f"The text has {len(value)} characters, and the tag holds {tag.data_count}."
    if tag.data_type == TagDataType.FLOATING_PT_32:
        return _float_problem(value)
    low, high = WHOLE_NUMBERS[tag.data_type]
    if value == int(value) and low <= value <= high:
        return None
    return f"The tag is of the type {tag.data_type}. Pass a whole number, {low} to {high}."


def copy_problem(source: Tag, tag: Tag, *, micro: bool) -> str | None:
    """Return why a recipe cannot copy the value of *source* to *tag*, or None.

    The rules come from presses in the simulators of C-more 9.03 and of C-more Micro 4.51, on a *micro*. Both
    wrote 4464 for 70000 from a tag with 32 bits to one with 16. In the other direction, both were right, except
    that C-more Micro wrote 65531 for -5.
    """
    if _TYPES[source.data_type] != _TYPES[tag.data_type]:
        return (
            f"It is a tag of the type {source.data_type}, and {tag.tag_name!r} is of the type "
            f"{tag.data_type}. Nobody has tested what C-more writes then. Pass two tags of the same type."
        )
    if source.data_type == TagDataType.ASCII_STRING:
        if source.data_count <= tag.data_count:
            return None
        return (
            f"It holds {source.data_count} characters, and {tag.tag_name!r} holds {tag.data_count}. C-more "
            "cuts off the rest without a message. Pass a tag that holds as many characters or fewer."
        )
    if source.data_type in WHOLE_NUMBERS and tag.data_type in WHOLE_NUMBERS:
        (low, high), (least, most) = (WHOLE_NUMBERS[each.data_type] for each in (source, tag))
        if low < least or high > most:
            return (
                f"It holds numbers up to {high}, and {tag.tag_name!r} holds {least} to {most}. For a larger "
                "number, C-more writes a wrong one. Pass two tags of the same type."
            )
        if micro and low < 0 and source.data_type != tag.data_type:
            return (
                f"It is a tag of the type {source.data_type}, and {tag.tag_name!r} is of the type "
                f"{tag.data_type}. In its simulator, a C-more Micro wrote 65531 for -5 then. Pass two tags of "
                "the same type."
            )
    return None


def _float_problem(value: float) -> str | None:
    """Return why a Floating_PT_32 tag would not get *value* as the caller wrote it, or None."""
    if abs(value) > _LARGEST_FLOAT:
        return f"The dialog of a recipe fails on a number beyond {_LARGEST_FLOAT:g}."
    (single,) = struct.unpack("<f", struct.pack("<f", value))
    # A tag holds each number with 6 digits, and most with 7. C-more's table shows 6 decimals.
    short, nearest = (round(float(f"{single:.{digits}g}"), 6) for digits in (6, 7))
    if value in (short, nearest) or value == single == round(single, 6):
        return None
    return (
        "The tag is of the type Floating_PT_32, which holds about 7 digits, and C-more shows 6 "
        f"decimals. Pass {shown(nearest)}."
    )


def _array(values: Sequence[Any]) -> tuple[Any, ...] | None:
    """Return *values* without the None at their end, or None if nothing is left."""
    last = max((n for n, value in enumerate(values, 1) if value is not None), default=0)
    return tuple(values[:last]) or None


def _numbers(values: Sequence[bool | float | str | None]) -> tuple[float | None, ...] | None:
    """Return `Recipe.numbers` for *values*. A text has no number, and a bit is 0 or 1."""
    return _array([None if isinstance(v, str) else int(v) if v in (0, 1) else v for v in values])


@adds(Recipe, size=BUTTON, small=SMALL_BUTTON, labeled=LABELED_BUTTON, prefix="RC")
def recipe_button(
    text: str,
    *,
    values: Mapping[Any, float | Decimal | bool | str] | None = None,
    values_from: Mapping[Any, object] | None = None,
    role: str = "secondary",
    label: str | None = None,
    look: Literal["rectangle", "round"] | None = None,
    **common: Unpack[Common[RecipeButtonSettings]],
) -> None:
    """Add a push button that writes a value to each of several tags.

    *values* maps 1 to 99 tags to their values, such as ``{"Speed": 100, "Heat": True}``. Each tag
    is a `Tag` or the name of a tag. True and False are for a Discrete tag. A string is always a
    text for an Ascii_String tag, and never the name of a tag. To write the value of another tag, use
    *values_from*.

    A value that its tag cannot hold is an error, and so are two tags with the same address in the
    PLC. For a Floating_PT_32 tag, pass at most 6 digits, and at most 6 of them after the decimal
    point. A value is the number in the tag. If a tag holds whole numbers and its display has
    ``decimals=1``, pass 825 for 82.5, or ``Decimal("82.5")``.

    *values_from* maps each tag to the tag that has its value. With ``{"Speed": "Cola_Speed"}``, ``Speed`` gets
    the value that ``Cola_Speed`` has at the press. As in *values*, the button writes the first tag of each
    pair. So an operator can change the recipe on the panel, if a screen has a
    `numeric_entry` for ``Cola_Speed``. With *values*, only a new transfer of the project changes the recipe. A
    call can have both, with 1 to 99 tags together, and each tag in only one of them.

    Both tags of a pair need the same data type. An Unsigned_int_16 can also go to an Unsigned_int_32, a
    BCD_int_16 to a BCD_int_32, and a text to a tag for a longer one. A Signed_int_16 can go to a Signed_int_32
    on a CM5 only. The button cannot write to a tag that it reads.

    In C-more's simulator, a press wrote a bit, a whole number, a decimal number and a text. A
    `text_display` then showed a short text without the rest of the longer text before it. No one has
    checked whether the rest stays in a PLC. To be sure, fill the text with spaces.

    *role* is a role of a `button`.
    """
    call = Call("recipe_button", text, common, label=label, look=look)
    call.text("text", text, "content.text")
    given = {
        name: pairs
        for name, pairs in (("values", values), ("values_from", values_from))
        if pairs is not None
    }
    fixed = "values_from" if [*given] == ["values_from"] else "values"
    call.decide(fixed, "tags", "numbers", "texts", "data_types")
    call.decide("values_from", "sources", "source_tags")
    count = sum(len(pairs) for pairs in given.values() if isinstance(pairs, Mapping))
    wrong = [
        name
        for name, pairs in given.items()
        if not isinstance(pairs, Mapping) or not pairs or count > _MOST
    ]
    if wrong:
        what = {"values": "its value", "values_from": "the tag that has its value"}[wrong[0]]
        both = " in values and values_from together" if values and values_from else ""
        reason = f"Pass a mapping from each tag to {what}, with 1 to {_MOST} tags{both}."
        call.wrong(wrong[0], given[wrong[0]], reason)
    elif given:
        names = _set_values(call, values) if values else ()
        if values_from:
            _set_sources(call, values_from, names)
            call.decide(fixed, "tags")
    elif not call.reported("values", "values_from"):
        call.problems.append(
            "Pass values= with a value for each tag, such as {'Speed': 100}, or values_from= with the tag "
            "that has the value for each tag, such as {'Speed': 'Cola_Speed'}."
        )
    call.place(role)


def _set_values(call: Call, values: Mapping[Any, object]) -> tuple[str, ...]:
    """Set the fields for `values` and return the names of its tags, or report what is wrong and return ()."""
    held = {tag: plain(value) for tag, value in values.items()}
    problems = [
        f"values has {_cut(value)} for {shown(tag)}. {reason}{_FROM * isinstance(values[tag], Tag)}"
        for tag, value in held.items()
        if (reason := plain_problem(value, tag))
    ]
    call.problems += problems
    if problems or not (names := call.tags(held, argument="values")):
        return ()
    bit, given = RecipeType.DISCRETE, list(held.values())
    fields = {
        "numbers": _numbers(given),
        "texts": _array([v if isinstance(v, str) else None for v in given]),
        "data_types": _array([bit if isinstance(v, bool) else None for v in given]),
    }
    call.set("values", values, fields)
    return names


def _set_sources(call: Call, pairs: Mapping[Any, object], names: tuple[str, ...]) -> None:
    """Set the fields for `values_from`, whose tags come after *names*, or report what is wrong."""
    written = call.names("values_from", tuple(pairs))
    read = call.names("values_from", tuple(pairs.values()), " To write a fixed value, use values=.")
    # With only the written tags, the button would write False to them.
    if written and read:
        none = (None,) * len(names)
        fields = {
            "tags": (*names, *written),
            "source_tags": (*none, *read),
            "sources": (*none, *[RecipeSource.TAG] * len(read)),
        }
        call.set("values_from", pairs, fields)
