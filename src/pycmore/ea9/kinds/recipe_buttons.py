"""The buttons that write a value to each of several tags."""

from __future__ import annotations

import re
import struct
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import KW_ONLY, dataclass, field, replace
from enum import IntEnum
from typing import TYPE_CHECKING, Any, ClassVar, Literal, Self, Unpack

from ...live._project import CLICK_PROTOCOLS
from ...tags import Tag, TagDataType
from .._calls import Call, Common, _cut, adds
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
from .._values import shown
from .numbers import NOTIFICATION, Notification

if TYPE_CHECKING:
    from .._settings import RecipeButtonSettings
    from ..themes import Theme

__all__ = ["Recipe", "RecipeType", "recipe_button"]

_MOST = 99  # The most values in C-more's table of a recipe.
_ANY_TAG = TagTypes(frozenset(TagDataType), "Pass a tag for each value.")
_TEXT = Text(128)
TWICE = "The tag is there twice. Pass each tag one time."
_OWN_VALUES = "It says where the values come from. Without it, C-more writes those of the object."
# In C-more 9.03, the dialog of a recipe fails on a larger number.
_LARGEST_FLOAT = 7.9e28
_PRINTABLE = re.compile("[ -~]+")
_ADDRESS = re.compile("([A-Z]+)([0-9]{1,9})", re.IGNORECASE)
# The CLICK addresses that the help of C-more 9.03 calls Read Only.
_READ_ONLY = re.compile("(X|XD|SC|SD)[0-9]+", re.IGNORECASE)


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

    The value of a tag is at the same place in `numbers`, or in `texts` for an Ascii_String tag.
    `write_ea9` sets `data_types` from the types of the tags. `"discrete"` says that the
    number stands for True or False, and `write_ea9` then refuses a tag of another type.

    A Discrete tag with no number is off. The sample projects of the EA9 editor have such rows, and
    pycmore assumes that the editor leaves out the number of a bit that is off. `write_ea9` writes
    the 0. It refuses a tag of another type that has no value.

    The help of C-more says that the recipe also loads when `load_tag` comes on, while
    `use_load_tag` is on and the screen with the object is active.

    `write_ea9` refuses every `password`, because pycmore cannot set the password group yet. It also
    refuses these settings in `extra`: an interlock, because C-more drops it, and the settings for
    another source of the values.
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *rows(
            ("tags", 0xB085, Each(TagRef(_ANY_TAG, needed=True), _MOST, gaps=False)),
            ("numbers", 0xD57C, Each(NUMBER, _MOST)),
            ("texts", 0xE57E, Each(_TEXT, _MOST)),
            ("data_types", 0xA57D, Each(choice(RecipeType), _MOST)),
            ("use_load_tag", 0x1760, FLAG),
            ("load_tag", 0x30A0, TagRef(DISCRETE, "use_load_tag")),
        ),
        *STYLE,
        *content_rows(40),
        *LABEL,
        *NOTIFICATION,
        *VISIBILITY,
        *PASSWORD,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = ("neutral", "start", "stop", "reset", "run")
    PRESSABLE: ClassVar[bool] = True
    EXTRA_NAMES: ClassVar[Mapping[int, str]] = {0x2678: "RECIPE", 0xA57B: "SOURCESELECTARRAY"}
    REFUSED_EXTRA: ClassVar[Mapping[int, str]] = NO_INTERLOCK | dict.fromkeys(
        EXTRA_NAMES, _OWN_VALUES
    )
    ARGUMENTS: ClassVar[Mapping[str, str]] = {"tags": "values"}
    # What a press writes and when, PASSWORDMASTER and PASSWORDGROUP.
    NO_LOOK: ClassVar[frozenset[str | int]] = frozenset(
        {"tags", "numbers", "texts", "data_types", "use_load_tag", "load_tag", 0x141C, 0x241D}
    ) | {prop.path for prop in NOTIFICATION}
    PLACEHOLDERS: ClassVar[frozenset[str]] = frozenset({"RECIPE"})

    _: KW_ONLY
    tags: tuple[str, ...] | None = None
    numbers: tuple[float | None, ...] | None = None
    texts: tuple[str | None, ...] | None = None
    data_types: tuple[RecipeType | None, ...] | None = None
    use_load_tag: bool = False
    load_tag: str | None = None
    object_style: ObjectStyle | None = None
    content: Caption = field(default_factory=Caption)
    label: Label = field(default_factory=Label)
    notification: Notification = field(default_factory=Notification)
    password: bool = False

    def _values(self) -> Iterator[tuple[str, bool | float | str]]:
        """Yield each tag with its value."""
        for n, name in enumerate(self.tags or ()):
            number, text, kind = (
                values[n] if values and n < len(values) else None
                for values in (self.numbers, self.texts, self.data_types)
            )
            value = number if text is None else text
            if value is None:
                value = "" if kind == RecipeType.TEXT else False
            if kind == RecipeType.DISCRETE and value in (0, 1):
                value = bool(value)
            yield name, value

    def used_tags(self) -> Iterator[tuple[str, str, TagTypes]]:
        values = {f"tags[{n}]": value for n, (_, value) in enumerate(self._values())}
        for path, name, types in super().used_tags():
            yield path, name, types_for(values[path]) if path in values else types

    def problems(self, project: ProjectContents) -> Iterator[str]:
        names = self.tags or ()
        # `type_problems` reports a tag of another type.
        known = {
            path: project.tags[name]
            for path, name, types in self.used_tags()
            if name in project.tags and project.tags[name].data_type in types.types
        }
        for path in ("numbers", "texts", "data_types"):
            if names and len(getattr(self, path) or ()) > len(names):
                yield f"{path} has more values than tags has tags. {_ANY_TAG.choose}"
        owners: dict[tuple[str, str], str] = {}
        for n, (name, value) in enumerate(self._values()):
            tag = known.get(f"tags[{n}]")
            reason = value_problem(value, tag)
            if name in names[:n]:
                reason = TWICE
            if reason:
                yield f"values has {shown(value)} for {name!r}. {reason}"
            if tag and (other := address_problem("values", tag, owners)):
                yield other

    def fitted(self, project: ProjectContents) -> Self:
        types = tuple(_TYPES[project.tags[name].data_type] for name in self.tags or ())
        numbers = _numbers([value for _, value in self._values()])
        return replace(super().fitted(project), data_types=types or None, numbers=numbers)

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        return {
            "frame": theme.frame,
            **colored("content", theme.colors(role), theme.button_font),
        }

    def face(self, state: str) -> Face:
        content = self.content
        return Face(text_lines(content.text, content.font), content, content.alignment)

    def remark(self) -> str | None:
        found = [f"{shown(value)} to {name}" for name, value in self._values()]
        return f"A press writes {', '.join(found)}." if found else None


def _addresses(tag: Tag) -> list[tuple[str, str]]:
    """Return the device and the address of each value that *tag* has in a CLICK."""
    found = _ADDRESS.fullmatch(tag.address)
    if found is None or tag.protocol_id not in CLICK_PROTOCOLS:
        return []
    bank, first = found[1].upper(), int(found[2])
    # A TXT address holds one character, and a CLICK has 1000 of them.
    count = min(tag.data_count, 1000) if bank == "TXT" else 1
    return [(tag.device_name, f"{bank}{number}") for number in range(first, first + count)]


def address_problem(argument: str, tag: Tag, owners: dict[tuple[str, str], str]) -> str | None:
    """Return the problem if *tag* has an address of a tag in *owners*, or None.

    *argument* is the name of the argument that has the tags. *owners* has the addresses of the tags
    before *tag*, and gets those of *tag*.
    """
    for address in _addresses(tag):
        if (other := owners.setdefault(address, tag.tag_name)) != tag.tag_name:
            return (
                f"{argument} has {other!r} and {tag.tag_name!r}, which both write to "
                f"{address[1]} of {address[0]}. Pass only one of them."
            )
    return None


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
    if tag.protocol_id in CLICK_PROTOCOLS and _READ_ONLY.fullmatch(tag.address):
        return f"The address {tag.address} is read-only in C-more. Pass another tag."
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


def _numbers(values: Sequence[bool | float | str]) -> tuple[float | None, ...] | None:
    """Return `Recipe.numbers` for *values*. A text has no number, and a bit is 0 or 1."""
    return _array([None if isinstance(v, str) else int(v) if v in (0, 1) else v for v in values])


@adds(Recipe, size=BUTTON, small=SMALL_BUTTON, labeled=LABELED_BUTTON, prefix="RC")
def recipe_button(
    text: str,
    *,
    values: Mapping[Any, float | bool | str],
    role: str = "neutral",
    label: str | None = None,
    look: Literal["style_1", "style_2"] | None = None,
    **common: Unpack[Common[RecipeButtonSettings]],
) -> None:
    """Add a push button that writes a value to each of several tags.

    *values* maps 1 to 99 tags to their values, such as ``{"Speed": 100, "Heat": True}``. Each tag
    is a `Tag` or the name of a tag. True and False are for a Discrete tag. A string is always a
    text for an Ascii_String tag, and never the name of a tag to copy.

    A value that its tag cannot hold is an error, and so are two tags with the same address in the
    PLC. For a Floating_PT_32 tag, pass at most 6 digits, and at most 6 of them after the decimal
    point. A value is the number in the tag. If a tag holds whole numbers and its display has
    ``decimals=1``, pass 825 for 82.5.

    In C-more's simulator, a press wrote a bit, a whole number, a decimal number and a text. A
    `text_display` then showed a short text without the rest of the longer text before it. No one has
    checked whether the rest stays in a PLC. To be sure, fill the text with spaces.

    *role* is ``neutral``, ``start``, ``stop``, ``reset`` or ``run``, as for `button`.
    """
    call = Call("recipe_button", text, common, label=label, look=look)
    call.text("text", text, "content.text")
    if not isinstance(values, Mapping) or not 1 <= len(values) <= _MOST:
        reason = f"Pass a mapping from each tag to its value, with 1 to {_MOST} tags."
        call.wrong("values", values, reason)
    else:
        problems = [
            f"values has {_cut(value)} for {shown(tag)}. {reason}"
            for tag, value in values.items()
            if (reason := plain_problem(value, tag))
        ]
        call.problems += problems
        if not problems and call.tags(values, argument="values"):
            bit, found = RecipeType.DISCRETE, list(values.values())
            fields = {
                "numbers": _numbers(found),
                "texts": _array([v if isinstance(v, str) else None for v in found]),
                "data_types": _array([bit if isinstance(v, bool) else None for v in found]),
            }
            call.set("values", values, fields)
    call.place(role)
