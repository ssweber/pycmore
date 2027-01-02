"""What the dataclass of each object type has in common.

`StyledObject` is the base of the dataclasses in `pycmore.ea9.kinds`. A type overrides what is
special about it. The other modules call these methods, so they need no list of the types. The
groups of fields that several types share, such as `Caption` and `Label`, are here too.
"""

from __future__ import annotations

import itertools
import math
import operator
import re
from collections import Counter
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence, Set
from dataclasses import KW_ONLY, dataclass, field, fields, replace
from enum import Enum
from fractions import Fraction
from functools import cache, partial
from typing import TYPE_CHECKING, Any, ClassVar, NamedTuple, Self, TypeVar, get_type_hints

from ..tags import Tag, TagDataType
from ._decimals import Meant
from ._draw import (
    MICRO_LABEL_REST,
    Box,
    Canvas,
    EmptyFlaw,
    Face,
    Lines,
    TextFlaw,
    box_inside,
    circle_edges,
    circle_room,
    colored_size,
    draw_control,
    edges_of,
    frame_depth,
    in_languages,
    label_growth,
    narrow_depth,
    several_lines,
    size_flaws,
    text_lines,
    text_room,
)
from ._fonts import Font
from ._images import PictureFile
from ._number_formats import bcd_state, is_bcd_code
from ._panels import PANEL_7IN, PanelSize
from ._records import ObjectRecord, Property
from ._rect import NO_PLACE, Rect
from ._schema import (
    DISCRETE,
    END,
    FRAME,
    FRAME_TYPE,
    LANGUAGES,
    NO_PASSWORD_GROUP,
    SETTING_NAMES,
    UNKNOWN,
    VISIBILITY,
    Alignment,
    Condition,
    Each,
    Frame,
    FrameName,
    LabelAlignment,
    LabelPosition,
    LanguageText,
    ObjectStyle,
    Press,
    Prop,
    Rule,
    TagRef,
    TagTypes,
    single,
)
from ._sizes import TOUCH, Size
from ._values import cut, shown
from ._warned import NAME as OBJECT
from ._warned import Flaw

if TYPE_CHECKING:
    from .themes import Colors, Theme

TextValue = str | tuple[str, ...]
GROW_MARGIN = 4
"""The value of `StyledObject.grow_margin` for most types, in pixels."""


@dataclass(frozen=True)
class Caption:
    """A text of an object with its colors and font."""

    text: TextValue | None = None
    text_color: int | None = None
    back_color: int | None = None
    back_effect: int | None = None
    font: Font | None = None
    alignment: Alignment | None = None
    text_blink: bool = False
    back_blink: bool = False


@dataclass(frozen=True)
class ValueStyle:
    """The colors and the font of a value from the PLC."""

    text_color: int | None = None
    back_color: int | None = None
    back_effect: int | None = None
    font: Font | None = None
    text_blink: bool = False
    back_blink: bool = False


@dataclass(frozen=True)
class Label:
    """The label of a control. The editor shows it only if `shown` is True."""

    shown: bool = False
    text: TextValue | None = None
    text_color: int | None = None
    back_color: int | None = None
    back_effect: int | None = None
    font: Font | None = None
    alignment: LabelAlignment | None = None
    position: LabelPosition | None = None


COMPARE: dict[Condition, Callable[[float, float], bool]] = {
    Condition.EQUAL: operator.eq,
    Condition.NOT_EQUAL: operator.ne,
    Condition.LESS: operator.lt,
    Condition.GREATER: operator.gt,
    Condition.LESS_OR_EQUAL: operator.le,
    Condition.GREATER_OR_EQUAL: operator.ge,
}


@dataclass(frozen=True)
class Visibility:
    """Shows the object only while the comparison of a tag with `value` is true.

    `bit` is True if the caller gave only the tag, as in ``visible="Fault"``. While the comparison
    is with 1, `write_ea9` then refuses a tag that is not Discrete.

    `from_when` is True if the condition comes from `when`. For a Discrete tag, C-more 9.03 shows only
    the value, ON or OFF, and not the comparison. So `write_ea9` then writes the condition as equal to
    ON or OFF. Without `from_when`, it refuses another comparison than equal for a Discrete tag.

    The file does not hold `bit` and `from_when`.
    """

    enabled: bool = False
    tag: str | None = None
    condition: Condition | None = None
    value: float | None = None
    bit: bool = field(default=False, compare=False, repr=False)
    from_when: bool = field(default=False, compare=False, repr=False)

    def never_with(self, other: Visibility) -> bool:
        """Return True if this condition and *other* can never be true together."""
        if not self.enabled or not other.enabled or self.tag is None or self.tag != other.tag:
            return False
        # The tag of a condition holds whole numbers, so a result can change only next to one of the values.
        # `Panel` and `write_micro` refuse a value that is not a whole number.
        values = [1 if each.value is None else each.value for each in (self, other)]
        numbers = {value + step for value in values for step in (-1, 0, 1)}
        return not any(self.is_true(number) and other.is_true(number) for number in numbers)

    def is_true(self, number: float) -> bool:
        """Return whether the object shows while the tag has the value *number*."""
        value = 1 if self.value is None else self.value
        return COMPARE[self.condition or Condition.EQUAL](number, value)


TEXT_GROUPS = (Caption, ValueStyle, Label)
"""The groups that hold a text, its colors and its font."""


@dataclass(frozen=True)
class Whole:
    """The object that a caller placed, for each of the objects that `StyledObject.parts` returns for it."""

    rect: Rect
    way: str | None
    """The change of the whole object after which every part fits, as `Canvas.way`. It is None if every part fits."""
    flaws: tuple[TextFlaw, ...] = ()
    """What does not fit in the parts after the first one. The warning about the object says it."""
    placed: StyledObject | None = field(default=None, compare=False, repr=False)
    """The object itself, if C-more Micro does not have its type. `write_micro` then checks its tag and its numbers."""


@dataclass(frozen=True)
class ProjectContents:
    """What an object can refer to in the project that `write_ea9` writes.

    The functions in `pycmore.ea9.build` check an object before there is a project. `tags` then has the
    tags that the panel knows (`pycmore.ea9._checks.PanelTags`), and `screens` is None. So a type says
    nothing about a tag that is not in `tags`. `write_ea9` reports that itself.

    `micro` is True for a project of C-more Micro. `panel` is the panel of the screen, so that no advice
    names a size that is larger. `windows` has the screens that are the contents of a popup window.
    """

    tags: Mapping[str, Tag]
    screens: Collection[int] | None
    micro: bool = False
    panel: PanelSize = PANEL_7IN
    windows: Collection[int] = ()

    @property
    def exponents(self) -> bool:
        """Whether the panel shows a very small or a very large Floating_PT_32 number with an exponent.

        Every check asks this, and `StyledObject.exponents` is the same for the preview.
        """
        return self.panel.exponents and not self.micro

    @property
    def cuts_numbers(self) -> bool:
        """Whether the panel leaves out the first digits of a Floating_PT_32 number that is too long.

        A CM5 shows ``####`` instead.
        """
        return self.micro or (self.panel.ea9 and not self.panel.exponents)


# Each new object reads all its fields by their paths, so a path is split only once.
_getter = cache(operator.attrgetter)


def get_field(obj: object, path: str) -> Any:
    """Return the value of the field at *path*, such as `on.text`."""
    return _getter(path)(obj)


def held(obj: object, path: str) -> Any:
    """Return the value of the field at *path*, or None if the type has no such field."""
    return get_field(obj, path) if hasattr(obj, path.partition(".")[0]) else None


class Unread(NamedTuple):
    """A setting in a project file that no field of the object could hold."""

    setting: str
    """The path of the field, or the editor's name of a setting without a field."""
    value: object
    """The value in the file, or None if the setting is missing there and should not be."""
    reason: str
    has: object
    """The value that the reader gave the field, or None for a setting without a field.

    For a setting in `extra` with a reason of its own, it is the item of `extra`.
    """
    no_effect: bool = False
    """True if the program does not use the setting. `move_screens` then moves the object without it."""


LANGUAGE_EDIT = {
    "OnText": "on.text",
    "OffText": "off.text",
    "Text": "content.text",
    "LabelText": "label.text",
    "OnTextArray": "on_texts",
    "OffTextArray": "off_texts",
    "TextArray": "texts",
    "EmbeddedDataArray": "texts",
}
"""The field that has the text of each Key3 of C-more's Language Edit, for `StyledObject.language_path`."""

# The settings that `StyledObject` has a field for. Some types of the editor lack one of them.
_COMMON = (*FRAME_TYPE, *VISIBILITY, *END)


_WIDE = 1000
"""The pixels that an object without a standard width can have."""
_TRIED = 100
"""How many heights `StyledObject.text_height` tries on a C-more Micro."""

_CHOICE = re.compile(r"(, (?:or |and )?)(?!and |in |make room)")
"""What is between two choices of an advice, such as "Make it 90 pixels high, or use a shorter text."."""
_HEIGHT = re.compile(r"(or )?(make|pass) .*(\d x \d+ pixels|\d pixels high)", re.IGNORECASE)
"""A choice that names a height. Start such advice of a type with "make" or "pass"."""
_PIXELS = re.compile(r"\d pixel")


def _without_height(text: str) -> str:
    """Return the message *text* without each choice of its advice that names a height."""
    kept = []
    for sentence in re.split(r"(?<=[.]) ", text):
        first, *others = _CHOICE.split(sentence)
        choices = [("", first), *zip(others[::2], others[1::2], strict=True)]
        left = [each for each in choices if not _HEIGHT.match(each[1])]
        if not left:
            continue
        if len(left) < len(choices):
            rest = "".join(map("".join, left))[len(left[0][0]) :]
            end = "." * sentence.endswith(".")
            sentence = rest[:1].upper() + rest[1:].removesuffix(".") + end
        kept.append(sentence)
    return " ".join(kept)


def _wrapped_height(texts: Collection[Lines], width: int, *, micro: bool) -> int:
    """Return the height that each of *texts* needs in *width* pixels, as C-more breaks the lines.

    *width* is `Lines.word_width` or more for each of them.
    """
    found = [text.wrapped(width, micro=micro, strict=True)[0] for text in texts]
    return max(
        (max(t.line_height * len(t.lines), t.text_height(micro=micro, tight=True)) for t in found),
        default=0,
    )


class Shows(Enum):
    """How an object shows the number of a tag, if it is not a decimal number with a point at a known place.

    The value says it for a message about the object.
    """

    SCALED = "scales the number"
    OTHER_FORMAT = "shows the number as octal or hex"
    IN_TAG = "has the number in the tag on its scale"
    """As a `trend`. No setting moves the point there, so another object that shows the tag says where the point is."""


@dataclass(frozen=True)
class StyledObject:
    """An object with a dataclass. The class has the name of the type in the EA9 editor."""

    SETTINGS: ClassVar[tuple[Prop, ...]]
    """A row for each field, in the order of the properties in the file."""
    ROLES: ClassVar[tuple[str, ...]]
    """The roles of the type. There is at least one. `Theme.known_roles` adds those that a user has defined."""
    PRESSABLE: ClassVar[bool] = False
    """True if an operator presses the object, so that the layout warns if it is too small for a finger."""
    SHAPE: ClassVar[bool] = False
    """True if an object that is placed with ``at=`` may lie behind the objects that follow it."""
    SETS_VALUE: ClassVar[bool] = False
    """True if the operator sets the value of the tag with the object, as with an entry."""
    BCD_STATES: ClassVar[tuple[str, str, str] | None] = None
    """What `bcd_state` is about, or None: the field with the numbers, that with what the object shows for any other
    number, and whether that is a "text" or a "picture"."""
    PRESSED_INSIDE: ClassVar[bool] = True
    """False if the check for a finger counts the label and the frame around it too."""
    MICRO_LABEL_PRESSED: ClassVar[bool] = True
    """True if a press on the label works the object on a C-more Micro.

    In the simulator it did for a PushButton, an IndicatorButton, an IncDecValue and both entries, and not for a
    RadioButton. Nobody has tried the other types.
    """
    MICRO_REST: ClassVar[int | None] = MICRO_LABEL_REST
    """The `Face.label_rest` of the type."""
    EXTRA_NAMES: ClassVar[Mapping[int, str]] = {}
    """The editor's names of settings with no field, by property ID, that `SETTING_NAMES` lacks."""
    MICRO_ONLY: ClassVar[Mapping[int, str]] = {}
    """What `move_screens` says about a setting that only a C-more Micro has, by property ID.

    The object moves without the setting.
    """
    REFUSED_EXTRA: ClassVar[Mapping[int, str]] = {}
    """Why `write_ea9` refuses a setting in `extra`, by property ID."""
    ARGUMENTS: ClassVar[Mapping[str, str]] = {}
    """The argument that sets a field with another name, by the path of the field.

    The errors about a tag or a number of the tag name the argument.
    """
    IN_TAG: ClassVar[Mapping[str, str]] = {}
    """The paths of the numbers that C-more compares with a tag or writes to it, each with the path of the tag.

    A number that the operator reads as 50.5 is 505 there, if the tag holds whole numbers. `tag_numbers` uses
    this. The value of a comparison, such as `visibility.value`, needs no entry.
    """
    COUNTS_FRAME: ClassVar[bool] = False
    """True if `standard_width` and `standard_height` have room for a frame of any thickness."""
    FROM_FILES: ClassVar[frozenset[str]] = frozenset()
    """The last parts of the paths that `picture_files` decides. A script has the files in place of them."""
    MICRO_ADVICE: ClassVar[str] = "Remove it."
    """What to do if C-more Micro does not have the type."""
    FIXED: ClassVar[tuple[Property, ...]] = ()
    """Settings with no field that `write_ea9` gives every object of the type.

    They are the same in every project, such as the number of a system tag.
    """
    MICRO_FIXED: ClassVar[tuple[Property, ...]] = ()
    """The settings of `FIXED` as C-more Micro needs them. A number can mean something else there."""
    DRAWN: ClassVar[frozenset[str]] = frozenset()
    """The paths of the fields that `face` or `draw` uses, besides those of `TEXT_GROUPS`."""
    NO_LOOK: ClassVar[frozenset[str | int]] = frozenset()
    """What gets no mark in the preview: the paths of fields and the IDs of settings in `extra`.

    Each is proven not to change the look, or `face` or `draw` uses it.
    """
    PLAIN: ClassVar[Mapping[str, object]] = {}
    """The value of a field that the preview shows right, by the path of the field.

    For an array, that is the value of each of its items.

    With another value, the object gets a mark in the preview.
    """
    PLACEHOLDERS: ClassVar[frozenset[str]] = frozenset()
    """The texts that the editor puts in the languages that the user did not write.

    They count only for this type, because a user can write "On" or "VOLUME" on an object of another type.
    """

    @classmethod
    def placeholders(cls) -> Set[str]:
        """Return the texts that the editor puts in the languages that the user did not write."""
        return cls.PLACEHOLDERS | {""}

    name: str
    rect: Rect
    _: KW_ONLY
    frame: FrameName | int | None = None
    visibility: Visibility = field(default_factory=Visibility)
    locked: bool = False
    description: str | None = None
    extra: tuple[Property, ...] = ()
    added_by: str | None = field(default=None, compare=False, repr=False)
    """The call that added the object and its line, for the errors of `write_ea9`.

    It is None for an object that you build yourself. `replace` keeps it, so a copy has the call of the
    first object. The file does not hold this field.
    """
    from_call: tuple[Any, ProjectContents] | None = field(default=None, compare=False, repr=False)
    """The object as its call made it, and what the call knew, for `in_file`.

    It is None if the object has the numbers of the file. The file does not hold this field.
    """
    given: frozenset[str] | None = field(default=None, compare=False, repr=False)
    """The paths in ``settings=`` of the call that added the object.

    It is None for an object that you build yourself. The file does not hold this field.
    """
    meant: tuple[Meant, ...] = field(default=(), compare=False, repr=False)
    """Each `Decimal` in the call that added the object. The file does not hold this field."""
    known_tags: Mapping[str, Tag] = field(default_factory=dict, compare=False, repr=False)
    """The tags of the panel, by name. The file does not hold them."""
    project: Any = field(default=None, compare=False, repr=False)
    """The old project that the object or one of its tags is from, a `ProjectDevices`, or None.

    `replace` keeps it. So a writer sees that a file would have the screens of two machines. The file does not hold
    this field.
    """
    micro: bool = field(default=False, compare=False, repr=False)
    """True if the object is on a screen of a C-more Micro. The file does not hold it."""
    ea9: bool = field(default=False, compare=False, repr=False)
    """True if a function added the object to a screen of an EA9 panel. The file does not hold it."""
    exponents: bool = field(default=True, compare=False, repr=False)
    """False if the object is on a panel that shows no exponents, as `PanelSize.exponents` says.

    The file has one setting for all screens, and none for each object.
    """
    in_stack: bool = field(default=False, compare=False, repr=False)
    """True if the object lies above another one in a `stack`. The preview then leaves it out."""
    above: int = field(default=0, compare=False, repr=False)
    """How many objects lie above this one, if it is the lowest object of a `stack`."""
    seen: Mapping[str, Any] = field(default_factory=dict, compare=False, repr=False)
    """The values of tags that the preview shows, by the name of the tag. The file does not hold them."""
    is_label: bool = field(default=False, compare=False, repr=False)
    """True if `parts` made the object, such as from the label of another one, and it is not the first of them.

    The user wrote only one object, so a check of the condition leaves this one out. The file does not hold it.
    """
    whole: Whole | None = field(default=None, compare=False, repr=False)
    """What the caller placed, if `parts` returned this object as one of several that share a place.

    A message about the size then says the size of that object. The file does not hold this field.
    """
    unread: tuple[Unread, ...] = field(default=(), compare=False, repr=False)
    """The settings that no field of the object could hold, from `read_micro` or `read_ea9`.

    A setting that has no field and is in `extra` is not here.

    `replace` keeps it, so a copy has it too, with any name and on any screen. An entry no longer counts if you
    give its field another value than `Unread.has`. An object that you build yourself has none.
    """

    def __post_init__(self) -> None:
        cls = type(self)
        if "SETTINGS" not in vars(cls):
            raise TypeError(f"{self._owner()}: a subclass of a screen object is not supported.")
        if not isinstance(self.name, str) or not self.name:
            raise self.refusal("name", "Pass a name.")
        if not isinstance(self.rect, Rect):
            raise self.refusal("rect", "Pass a Rect.", TypeError)
        edges = (self.rect.x, self.rect.y, self.rect.right, self.rect.bottom)
        if not all(-0x8000 <= edge <= 0x7FFF for edge in edges):
            raise self.refusal("rect", "Each edge must be -32768 to 32767.")
        for name, group in cls.groups().items():
            if type(getattr(self, name)) is not group:
                raise self.refusal(name, f"Pass a {group.__name__}.", TypeError)
        for prop in cls.SETTINGS:
            value = get_field(self, prop.path)
            if value is None and prop.rule.unset is None:
                continue
            if problem := prop.rule.check(value):
                raise self.refusal(prop.path, problem)
            self._hold(prop, value)
        for path, unset in _absent(cls).items():
            if get_field(self, path) != unset:
                raise self.refusal(path, f"{cls.__name__} does not have this setting.")
        self._check_extra()

    @property
    def placed(self) -> bool:
        """False for an object that the layout could not place. `problems` then ignores `rect`."""
        return self.rect != NO_PLACE

    def described(self) -> str:
        """Return the type and the name of the object, and the call that it comes from, if there is one."""
        source = f" from {self.added_by}" if self.added_by else ""
        return f"{type(self).__name__} {self.name!r}{source}"

    def _hold(self, prop: Prop, value: Any) -> None:
        """Set the field of *prop* to *value* as its rule holds it.

        So the methods of a type always get a member of an enum, also if the caller passed its number.
        """
        held = prop.rule.held(value)
        if held is value:
            return
        name, _, last = prop.path.partition(".")
        held = replace(getattr(self, name), **{last: held}) if last else held
        object.__setattr__(self, name, held)

    def _owner(self) -> str:
        return f"{type(self).__name__} {shown(self.name)}"

    def refusal(self, path: str, problem: str, error: type[Exception] = ValueError) -> Exception:
        """Return the exception for the field at *path*, whose value has *problem*."""
        text = cut(shown(get_field(self, path)))
        exception = error(f"{self._owner()}: {path} is {text}. {problem}")
        # For a caller that names the value in its own way.
        vars(exception).update(path=path, problem=problem)
        return exception

    def _check_extra(self) -> None:
        if not isinstance(self.extra, tuple) or not all(
            isinstance(item, Property) for item in self.extra
        ):
            raise self.refusal("extra", "Pass a tuple of Property.", TypeError)
        if not self.extra:
            return
        owner = self._owner()
        props = {prop.id: prop for prop in self.SETTINGS}
        counts = Counter(item.id for item in self.extra)
        for item in self.extra:
            if (prop := props.get(item.id)) is None:
                continue
            taken = prop.rule.is_set(get_field(self, prop.path))
            # A reader puts a value in the field if the field can hold it. The names of tags
            # and fonts depend on the maps, so the converter checks those.
            readable = not prop.rule.refers and counts[item.id] == 1
            if readable:
                readable = prop.rule.decode(item.value) is not UNKNOWN
            if taken:
                raise ValueError(
                    f"{owner}: the field {prop.path} is set, and extra has its property "
                    f"{item.id:#06x} too. Remove the property from extra."
                )
            if readable:
                raise ValueError(
                    f"{owner}: extra has the property {item.id:#06x}. "
                    f"Set the field {prop.path} instead."
                )

    def items(self) -> Iterator[tuple[str, Rule, Any]]:
        """Yield the path, the rule and the value of each setting that has a property.

        An array gives one item for each of its values, with a path such as `tags[0]`.
        """
        for prop in self.SETTINGS:
            if prop.rule.is_set(value := get_field(self, prop.path)):
                yield from prop.rule.items(prop.path, value)

    def shown_tag(self) -> str | None:
        """Return the tag whose number the object shows, or None."""
        return None

    def tag_types(self, path: str, types: TagTypes) -> TagTypes:
        """Return the types of tag that the field at *path* accepts in this object.

        *types* are those of its rule. A type overrides this if another setting decides them, such
        as an option that says whether the tags are bits or one number. It narrows *types*, and
        calls `super` for the other fields.
        """
        shown = self.visibility
        if path == "visibility.tag" and shown.bit:
            if shown.condition == Condition.EQUAL and shown.value == 1:
                return TagTypes(
                    DISCRETE.types,
                    "Pass a Discrete tag. For a tag that holds a whole number, pass a condition, "
                    f'such as when("{shown.tag}", "==", 1).',
                )
        return types

    def in_file(self, project: ProjectContents) -> tuple[Self, list[str], list[str]]:
        """Return the object with the numbers for the file, their problems, and warnings about them.

        A function accepts the numbers that an operator sees, and its object keeps them. `Pointed` in
        `kinds.numbers` overrides this.
        """
        return self, [], self.warnings_left(project)

    def number_warnings(self, project: ProjectContents) -> Iterator[str]:
        """Yield each warning about the numbers with the tags of *project*, as the end of a sentence."""
        yield from self.wrong_numbers(project)

    def wrong_numbers(self, project: ProjectContents) -> Iterator[Flaw]:
        """Yield a warning for each number that C-more shows or writes wrong with the types of the tags."""
        if flaw := self._bcd_flaw(project):
            yield flaw

    def wrong_shows(self, project: ProjectContents) -> Iterator[str]:
        """Yield the `wrong_numbers`, and the `gray_flaw` or else the `empty_flaw`.

        `move_screens` and `read_ea9` make a note of each.
        """
        yield from self.wrong_numbers(project)
        if project.panel.ea9 and (flaw := self.gray_flaw()):
            yield f"is {self.rect.width} x {self.rect.height} pixels. {flaw}"
        elif flaw := self.empty_flaw(project):
            yield flaw

    def empty_flaw(self, project: ProjectContents) -> str | None:
        """Return that an EA9 panel may show the object empty, because it is too low for its font, or None.

        In a `Panel` block, this is one of the `text_flaws`. A type overrides this if it has no `face` with a text.
        """
        if not project.panel.ea9:
            return None
        flaws = replace(self, ea9=True).text_flaws(micro=False)
        found = next((start + flaw for start, flaw in flaws if isinstance(flaw, EmptyFlaw)), None)
        return found and f"is {self.rect.width} x {self.rect.height} pixels. {found}"

    def least_colored(self) -> tuple[int, int] | None:
        """Return the smallest size at which an EA9 panel shows the color of the object, or None if any size does.

        The label can have more lines in one language than in another, and the one with the most counts.
        """
        label = self.shown_label()
        if label is None or self.is_round() or not self.colors_inside():
            return None
        sizes = [colored_size(self.shown_frame(), each) for each in in_languages(label)]
        return max(filter(None, sizes), default=None)

    def colors_inside(self) -> set[int]:
        """Return the back colors of the part inside the frame, for `gray_flaw`.

        A type with its own `draw` has none, unless it overrides this.
        """
        faces = [face for state in self.states() if (face := self.face(state))]
        return {face.back for face in faces if face.back is not None}

    def can_be_gray(self) -> bool:
        """Return whether the middle of the object can be gray on an EA9 panel, because its frame is too thick."""
        least = self.least_colored()
        return least is not None and (self.rect.width < least[0] or self.rect.height < least[1])

    def gray_flaw(self) -> Flaw | None:
        """Return the warning that the object `can_be_gray`, or None.

        Its advice names a size at which the texts have enough room too, so the object needs no warning about them.
        """
        least = self.least_colored()
        if least is None or not self.can_be_gray():
            return None
        rect = self.rect
        color = "the color of its state" if len(self.colors_inside()) > 1 else "its own color"
        width, height = self._with_room(max(rect.width, least[0]), max(rect.height, least[1]))
        text = (
            f"In the simulator of the EA9 editor, the middle of such an object can be gray instead of {color}. Make it at "
            f"least {width} x {height} pixels{self.or_thinner_frame()}."
        )
        short = (
            f"{OBJECT} is {rect.width} x {rect.height}, too small for its frame, so its middle can be gray instead "
            f"of {color}"
        )
        advice = (f"Make it larger, or use a thinner frame, such as {shown(Frame.SIMPLE)}.",)
        return Flaw(text, kind="look", short=short, advice=advice)

    def _with_room(self, width: int, height: int) -> tuple[int, int]:
        """Return the size from *width* x *height* pixels on at which an EA9 panel shows each text whole.

        It is higher rather than wider if that is enough. If no such size was found, return *width* and *height*.
        """

        def fits(wide: int, high: int) -> bool:
            placed = replace(self, ea9=True, rect=Rect(0, 0, wide, high))
            return not size_flaws(flaw for _, flaw in placed.text_flaws(micro=False))

        heights = range(height, height + _TRIED)
        least = next((high for high in heights if fits(_WIDE, high)), None)
        if least is None:
            return width, height
        if high := next((high for high in heights if high >= least and fits(width, high)), None):
            return width, high
        return next(wide for wide in range(width, _WIDE + 1) if fits(wide, least)), least

    def _bcd_flaw(self, project: ProjectContents) -> Flaw | None:
        """Return the warning about a state that C-more does not show for its number in a BCD tag, or None."""
        if self.BCD_STATES is None:
            return None
        numbers, other_field, what = self.BCD_STATES
        tag = self.known_tag(project, "tag")
        if tag is None or tag.data_type not in (TagDataType.BCD_INT_16, TagDataType.BCD_INT_32):
            return None
        states = [n for n in get_field(self, numbers) or () if n >= 0]
        advice = "Use an unsigned tag for the states, and let your PLC convert the number."
        if (
            project.micro
            and (other := next((n for n in states if not is_bcd_code(n)), None)) is not None
        ):
            text = (
                f'has the state {other}, and its tag is BCD. EA1-PGM then shows "Project conversion error" and does '
                f"not start the simulator. {advice}"
            )
            short = f"EA1-PGM cannot convert the project, because {OBJECT} has the state {other} and a BCD tag"
            return Flaw(text, kind="numbers", short=short, advice=advice)
        cm5 = not (project.micro or project.panel.ea9)
        shows = {n: bcd_state(n, states, cm5=cm5) for n in states}
        wrong = [n for n, state in shows.items() if state != n]
        if not wrong:
            return None
        # Another state misleads the operator more than none.
        number = next((n for n in wrong if shows[n] is not None), wrong[0])
        does = f"shows the state {shows[number]}"
        if shows[number] is None:
            # `OtherNumber` and `OtherValue` have the same numbers. The setting is None until the object has its
            # look, which sets 1. The text must be the same before and after that, or the user gets it twice.
            other = get_field(self, other_field)
            does = {None: "shows nothing", 1: "shows nothing", 2: f"keeps the last {what}"}.get(
                other, "shows an error message"
            )
        text = (
            f"shows the wrong state for some numbers, because its tag is BCD and C-more compares the BCD code. In "
            f"C-more's simulator, it {does} for {number}. {advice}"
        )
        short = f"{OBJECT} {does} for {number}, because its tag is BCD"
        return Flaw(text, kind="numbers", short=short, advice=advice)

    def warnings_left(self, project: ProjectContents) -> list[str]:
        """Return the `number_warnings` that the call that added the object could not give.

        The call itself passes the *project* that it knows, and gets all of them. No call added an object that a
        reader made. For it, these are the `old_warnings`.
        """
        if self.from_call is None:
            return [*self.old_warnings(project)] if is_old(self) else []
        call, known = self.from_call
        said = () if project is known else [*call.number_warnings(known)]
        return [self.about_room(each) for each in self.number_warnings(project) if each not in said]

    def old_warnings(self, project: ProjectContents) -> Iterator[Flaw]:
        """Yield what an object that a reader made shows, where the user can expect something else.

        These are its `number_warnings` about too few digits. A type adds what `problems` refuses only for the object of
        a call. An old object keeps the settings of its project, so the panel shows it as before.
        """
        for flaw in self.number_warnings(project):
            if isinstance(flaw, Flaw) and flaw.kind == "digits":
                yield flaw

    def choices(self, project: ProjectContents) -> Mapping[str, Any]:
        """Return the numbers that `fitted` chooses, by the path of the field, also if the object has a problem.

        A choice is None if it depends on a tag that nobody knows. `read_ea9` compares the choices with the defaults
        of the EA9 editor.
        """
        return {}

    def with_placed_warnings(self) -> tuple[Self, list[str]]:
        """Return the object, and the `number_warnings` that depend on its rectangle.

        The call that added the object did not know the rectangle. No writer repeats the warnings for the
        object that this returns.
        """
        if self.from_call is None:
            return self, []
        call, known = self.from_call
        said = [*call.number_warnings(known)]
        found = [self.about_room(each) for each in self.number_warnings(known) if each not in said]
        return replace(self, from_call=(replace(self, from_call=None), known)), found

    def all_problems(self, project: ProjectContents) -> list[str]:
        """Return the problems of the numbers, or those of the object in the file if there are none."""
        obj, problems, _ = self.in_file(project)
        return [*map(self.about_room, problems or obj.problems(project))]

    def used_tags(self) -> Iterator[tuple[str, str, TagTypes]]:
        """Yield the path and the name of each tag, and the types of tag that the field accepts."""
        for prop in self.SETTINGS:
            rule = single(prop.rule)
            value = get_field(self, prop.path)
            if isinstance(rule, TagRef) and value is not None:
                types = self.tag_types(prop.path, rule.types)
                for path, _, name in prop.rule.items(prop.path, value):
                    yield path, name, types

    def argument_at(self, path: str) -> str | None:
        """Return the argument for the tag at *path*, a path of `used_tags`, or None if `ARGUMENTS` has it.

        A type overrides this if two arguments share a field.
        """
        return None

    def tag_copies(self) -> Iterator[tuple[str, str]]:
        """Yield two tags for each value that a press copies: the one that it reads and the one that it writes.

        The operator reads the numbers of both in the same way, also if the press adds a step to the number.
        """
        yield from ()

    def as_read(self, project: ProjectContents) -> tuple[Self, list[tuple[str, object, str]]]:
        """Return the object as `read_micro` or `read_ea9` returns it, and the notes for its user.

        The object lacks the values that have no effect. An old project can have one, if somebody changed the
        object later. It has the values that its file leaves out and the writer needs. Each note has the path
        of a field or the editor's name of a setting, its value, and the reason.
        """
        # The writer writes the fixed settings again. It refuses any others.
        fixed = self.fixed_settings(project.micro)
        ids = {item.id for item in fixed}
        if {item for item in self.extra if item.id in ids} != set(fixed):
            return self, []
        return replace(self, extra=tuple(item for item in self.extra if item.id not in ids)), []

    def moved_to_cm5(self, project: ProjectContents) -> tuple[Self, list[tuple[str, object, str]]]:
        """Return the object of a C-more Micro as a CM5 or an EA9 panel needs it, and the notes for the user.

        `move_screens` calls this. *project* is the new one. Each note has the path of a field that this changes,
        its old value, and the reason.
        """
        return self, []

    def picture_files(self) -> tuple[PictureFile, ...] | None:
        """Return the picture of each state of the object as a file, for `write_script`.

        Return () if pycmore could read no picture, and None if the type has none.
        """
        return None

    def grown(self, across: Fraction, down: Fraction) -> Self:
        """Return the object for a panel that is *across* times as wide and *down* times as high.

        `move_screens` calls this. The object already has its new rectangle, fonts and lines. A type overrides this
        if something in it has a size of its own.
        """
        return self

    def moved_flaw(self) -> str | None:
        """Return what C-more leaves out of the object at its size, or None. `move_screens` adds a note with it."""
        return None

    def extra_reason(
        self, item: Property, names: Mapping[int, str], project: ProjectContents
    ) -> tuple[object, str] | None:
        """Return the value and the reason for the loss of *item* in `extra`, or None for the usual ones.

        *names* has the tags of the project by number.
        """
        return None

    @classmethod
    def fixed_settings(cls, micro: bool) -> tuple[Property, ...]:
        """Return `MICRO_FIXED` for a C-more Micro, and `FIXED` for the other panels."""
        return cls.MICRO_FIXED if micro else cls.FIXED

    def cuts_text(self, project: ProjectContents) -> bool:
        """Return whether the object is too small for the longest text that it has to show from its tag."""
        return False

    def writes(self, path: str) -> bool:
        """Return whether C-more writes to the tag at *path*, a path of `used_tags`.

        `TagRef.writes` says so. A type overrides this for a tag that has no field of its own.
        """
        return path.partition("[")[0] in _written_paths(type(self))

    def press_effect(self) -> dict[str, object]:
        """Return each tag that a press changes, with `Press` or the value that the press writes.

        A Discrete tag has True or False. The tags are those of `writes`, so a type overrides this only if a
        press does one certain thing, such as a button.
        """
        return {name: Press.ANY for path, name, _ in self.used_tags() if self.writes(path)}

    def looks_same(self) -> bool:
        """Return whether the object shows a bit, and looks the same while that bit is on and off."""
        return False

    def seen_tags(self) -> set[str]:
        """Return the tags whose value changes what the operator sees of the object."""
        effect = self.press_effect()
        return {
            name
            for path, name, _ in self.used_tags()
            if not self.writes(path) or effect.get(name) is Press.ANY
        }

    def keeps_font(self, project: ProjectContents) -> str | None:
        """Return why ``font="grow"`` does not change the font of the object, as a sentence, or None if it does.

        A type overrides this if the checks of pycmore cannot tell which size is too large.
        """
        return None

    def grow_margin(self) -> int:
        """Return how many pixels a text that ``font="grow"`` made larger leaves free inside each edge of its room.

        A type overrides this if C-more draws a box around its text that is as large as the text needs.
        """
        return GROW_MARGIN

    def longest_word(self, project: ProjectContents) -> int:
        """Return the length of the longest word that a line has room for, if the texts come from a tag, or 0.

        ``font="grow"`` never makes it smaller. A type returns at most the length of the longest word that its tag can
        have.
        """
        return 0

    def known_tag(self, project: ProjectContents, path: str) -> Tag | None:
        """Return the tag of the field at *path*, or None if *project* does not have it.

        Return None too if the field does not accept the type of the tag. `tag_problems` in `_checks`
        reports that, and a check of what the tag can hold has no meaning then.
        """
        for field_path, name, types in self.used_tags():
            if field_path == path and (tag := project.tags.get(name)) is not None:
                return tag if tag.data_type in types.types else None
        return None

    def shows_number(self) -> bool:
        """Return whether the operator reads the number of the tag in digits."""
        return True

    def tag_points(self) -> Iterator[tuple[str, int | str | Shows | None]]:
        """Yield the path of each tag whose number the operator reads or enters, and where the point is.

        That is the number of digits after the point, or the name of the tag that sets it. It is None if only the
        limits of the object say where the point is, as for a bar without any numbers.
        `pycmore.ea9._tag_numbers` warns if two objects differ. If the object shows the number in another way, yield
        a member of `Shows`.
        """
        yield from ()

    def tag_numbers(self) -> Iterator[tuple[str, tuple[str, ...], tuple[float, ...]]]:
        """Yield the name of each tag of `IN_TAG`, the path of its number, and the number.

        For a range, yield both paths and both numbers.
        """
        names: dict[str, list[str]] = {}
        for path, name, _ in self.used_tags():
            names.setdefault(path.partition("[")[0], []).append(name)
        ranges: dict[tuple[str, str], dict[str, float]] = {}
        for path, tag in self.IN_TAG.items():
            value = get_field(self, path)
            if isinstance(value, tuple):  # A number for each tag.
                pairs = zip(names.get(tag, ()), value, strict=False)
                yield from ((name, (path,), (each,)) for name, each in pairs if each is not None)
            elif value is not None:
                group = path.rpartition(".")[0] or path
                ranges.setdefault((tag, group), {})[path] = value
        for (tag, _), found in ranges.items():
            yield from ((name, tuple(found), tuple(found.values())) for name in names.get(tag, ()))

    def is_on(self, path: str) -> bool:
        """Return True if the setting at *path* is on, so that the object needs the tag for it.

        `TagRef.needed` names the setting. A type overrides this for a setting that is not a flag.
        """
        return get_field(self, path) is True

    def missing_tags(self) -> Iterator[tuple[str, str | None, TagTypes]]:
        """Yield three things for each tag that the object needs and does not have.

        They are the path of the tag, the path of the setting that needs it, and the types of tag that
        the field accepts. The second is None if the object always needs the tag.
        """
        for prop in self.SETTINGS:
            rule = single(prop.rule)
            if not isinstance(rule, TagRef) or not rule.needed or get_field(self, prop.path):
                continue
            switch = rule.needed if isinstance(rule.needed, str) else None
            if switch is not None:
                # `ignored_problems` reports a setting that has no effect.
                if not self.is_on(switch) or reason_for(switch, self.ignored()):
                    continue
            yield prop.path, switch, self.tag_types(prop.path, rule.types)

    @classmethod
    def groups(cls) -> dict[str, type]:
        """Return the class of each field that holds a group of settings, by the field's name."""
        return _groups(cls)

    @classmethod
    def setting_name(cls, key: int) -> str | None:
        """Return the editor's name of the setting *key*, which has no field, or None."""
        return cls.EXTRA_NAMES.get(key) or SETTING_NAMES.get(key)

    @classmethod
    def can_hold(cls, record: ObjectRecord) -> bool:
        """Return False if `__post_init__` would refuse the values of *record* together.

        The reader puts a single value that a field refuses in `extra`, so do not check that here.
        """
        return True

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        """Return the value that *role* gives each field that it styles, by the path of the field.

        `Theme.style` adds the colors and the font of the label.
        """
        raise NotImplementedError

    def surface(self, rect: Rect) -> int | None:
        """Return the color that the object shows behind all of *rect*, or None.

        A text or a label in *rect* then gets that color as its back color. A type that may lie
        behind other objects overrides this.
        """
        return None

    def setting_problem(self) -> str | None:
        """Return why pycmore cannot look for the files of the object because `pycmore.toml` is wrong, or None."""
        return None

    def problems(self, project: ProjectContents) -> Iterator[str]:
        """Yield why *project* cannot have the object, in sentences that name the field.

        Get a tag with `known_tag`, because `write_ea9` checks the names and the data types of the tags
        itself.
        """
        yield from ()

    def ignored(self) -> dict[str, str]:
        """Return the settings that have no effect with the other settings of this object.

        Each key is the path of a field, or of a group for all its fields. The value is the reason,
        as the rest of a sentence that starts with "It has no effect, because". `write_ea9` refuses
        an object that sets one of them, and so does `settings=` in `pycmore.ea9.build`. `asks_for`
        says which values count as set.
        """
        return {}

    @classmethod
    def asks_for(cls, prop: Prop, value: object) -> bool:
        """Return whether a caller who sets the field of *prop* to *value* expects an effect.

        False turns a setting off, and the EA9 editor writes such values itself. So it asks for
        nothing, unless the default is True. `hours_24=False` asks for 12 hours.
        """
        if value is False:
            return _defaults(cls)[prop.path] is True
        return prop.rule.is_set(value)

    def ignored_problems(self) -> Iterator[str]:
        """Yield a problem for each setting of this object that `ignored` names.

        A theme sets the colors and the font of each text. So they are not a problem. A default is
        not a problem either, because the object has it whether the caller wants it or not.
        """
        reasons = self.ignored()
        for prop in self.SETTINGS:
            if prop.path.rpartition(".")[2] in ("text_color", "back_color", "font"):
                continue
            reason = reason_for(prop.path, reasons)
            value = get_field(self, prop.path)
            if reason is None or value == _defaults(type(self))[prop.path]:
                continue
            if self.asks_for(prop, value):
                yield f"{prop.path} is {shown(value)}. It has no effect, because {reason}"

    def password_problem(self) -> str | None:
        """Return why the password of this object is refused, or None.

        `ignored` gives the reason for a password that C-more ignores.
        """
        if getattr(self, "password", False) and reason_for("password", self.ignored()) is None:
            return NO_PASSWORD_GROUP
        return None

    def pressed_box(self, rect: Rect) -> Box:
        """Return what an operator can press if the object has the rectangle *rect*.

        That is *rect* without the label and the frame around it.
        """
        # A press on the label can work too. Then the empty lines that EA1-PGM adds to the label are no loss.
        rest = None if self.MICRO_LABEL_PRESSED else self.MICRO_REST
        frame, label = self.shown_frame(), self.shown_label()
        return box_inside(rect, frame, label, micro=self.micro, rest=rest)

    def area_to_press(self, *, micro: bool = False) -> tuple[int, int, int, int] | None:
        """Return the edges of what an operator can press, as `Rect.edges`, or None if a press does nothing."""
        # `PRESSABLE` is False for a slider, but the operator changes its tag.
        if not (self.PRESSABLE or self.press_effect()):
            return None
        # In the simulator of C-more 9.03 too, a press on the label of an entry opens the keypad.
        if not self.PRESSED_INSIDE or (micro and self.MICRO_LABEL_PRESSED):
            return self.rect.edges
        box = self.pressed_box(self.rect)
        return box.x, box.y, box.right, box.bottom

    def standard_height(self, height: int, project: ProjectContents) -> int:
        """Return the standard height for the label of the object. *height* has room for one line.

        A higher label adds to it only if an operator presses the object and `PRESSED_INSIDE` is True.
        *project* is that of `size_problem`.
        """
        label = self.shown_label()
        if label is None or not (self.PRESSABLE and self.PRESSED_INSIDE):
            return height
        return height + label_growth(label)

    def label_grows(self) -> bool:
        """Return whether the label takes more lines in a higher object, as `micro_label_lines` says.

        A label that has several lines in only one language counts too.
        """
        if not self.micro or self.MICRO_REST is None:
            return False
        return any(map(several_lines, in_languages(self.shown_label())))

    def for_each_label(self) -> tuple[Self, ...]:
        """Return a copy with the label of each language if the label grows, or only the object itself.

        A label can have more lines in one language than in another, and it then takes more room.
        """
        if not self.label_grows():
            return (self,)
        texts = (label.text for label in in_languages(self.shown_label()))
        return tuple(with_fields(self, {"label.text": text}) for text in texts)

    def label_note(self) -> str:
        """Return what to add to a message about too little room, or "" if the label does not grow."""
        return " Each line of its label takes room from the object." if self.label_grows() else ""

    def without_height(self, text: str) -> str:
        """Return the message *text* without the advice that names a height, if the label can take what you add.

        Each message of a type about its size goes through this. So a type can give its advice as for a label of
        one line.
        """
        return _without_height(text) if self.label_grows() else text

    def about_room(self, text: str) -> str:
        """Return the message *text* `without_height`, and with the `label_note` if it is about the size.

        A `Flaw` stays a `Flaw`, so that objects in different lines of code can share its message.
        """
        note = self.label_note() if _PIXELS.search(text) else ""
        said = self.without_height(text) + note
        return text.but(said, note=note) if isinstance(text, Flaw) else said

    def _height_under_lines(self, label: Label, height: int) -> int:
        """Return *height*, or a larger one with room for each line of *label* and for the drawing below it.

        `micro_label_lines` has the rule. If the drawing never has enough room, return the height that leaves the
        most.
        """
        caption, rest = text_lines(label.text, label.font), self.MICRO_REST or 0
        line = caption.micro_height
        least = max(height, line * (len(caption.lines) + 1) + rest)
        # One pixel more than this, and the label takes one line more.
        most = least + line - 1 - (least - rest) % line
        tried = (Rect(0, 0, _WIDE, high) for high in range(least, least + line))
        return next((r.height for r in tried if not self.size_warning(r, touch=0)), most)

    def text_height(self, height: int, width: int | None, project: ProjectContents) -> int:
        """Return *height*, or a larger one that shows each line of the text and of the label.

        *width* is the standard width, or None if the object fills its container. This counts only the line
        breaks that are in the text. The room for the lines that C-more breaks itself needs ``height=``.
        On an EA9 panel, a line needs the height of `Lines.ea9_height`.
        """
        placed = replace(self, rect=Rect(0, 0, width or _WIDE, height))
        frame, label, found = self.shown_frame(), self.shown_label(), height
        ea9 = project.panel.ea9 and not self.is_round()
        if label and self.label_grows():
            found = self._height_under_lines(label, height)
        for state in self.states():
            face = placed.face(state)
            if face is None:
                continue
            lines = Lines(("",), face.example) if face.example else face.lines
            if not face.example and not any(map(str.strip, lines.lines)):
                continue
            whole = needed = lines.text_height(micro=project.micro, ea9=ea9)
            if len(lines.lines) > 1 or (
                label and len(text_lines(label.text, label.font).lines) > 1
            ):
                # `Lines.text_height` leaves out the descent of the last line. C-more 9.03 cut off more than that
                # from a text under a label of several lines, so this counts whole lines.
                line = lines.micro_height if project.micro else lines.label_height
                whole = max(needed, line * len(lines.lines))
            edges = partial(edges_of, frame, label, face.sunken, micro=project.micro)
            # On a C-more Micro, a label of several lines can leave too little room at one height and enough at
            # the next. If no height shows whole lines, the text without its descent has to be enough. If no
            # height is enough for that either, the layout says so.
            for room in (whole, needed):
                least = max(found, room + edges(0)[1])
                tried = range(least, least + _TRIED)
                if high := next((high for high in tried if high >= room + edges(high)[1]), None):
                    found = high
                    break
        if project.panel.ea9 and (colored := self.least_colored()):
            # The label and the frame can need more than the text, or there is no text.
            found = max(found, colored[1])
        return found

    def round_faces(self, state: str) -> Sequence[Face]:
        """Return what each circle of a round object shows in *state*, one of `states`."""
        face = self.face(state)
        return [] if face is None else [face]

    def round_parts(self) -> tuple[int, int]:
        """Return how many circles a round object has beside each other, and below each other."""
        return 1, 1

    def round_edges(self) -> tuple[int, int]:
        """Return how many pixels of the width and of the height the label and the frames use.

        The circles have the rest.
        """
        return circle_edges(self.shown_frame(), self.shown_label())

    def round_room(self, side: int) -> int:
        """Return the width and the height of the text in a circle that lies in a square of *side* pixels."""
        faces, frame = self.round_faces("off"), self.shown_frame()
        depth = narrow_depth(frame) if any(f.narrow for f in faces) else frame_depth(frame)
        return circle_room(side, depth, lamp=any(f.sunken for f in faces))

    def flat_look(self) -> str:
        """Return what a caller passes for the same object with rectangles in place of circles."""
        return 'look="rectangle"'

    def round_size(
        self, standard: Size, asked: Size, project: ProjectContents, *, fixed: bool = False
    ) -> tuple[int | None, int]:
        """Return the standard size of a round object.

        Its circles are the smallest that show every text whole, in every state and language. C-more breaks
        the lines at their spaces. A circle is never smaller than in an object of the *standard* height, which
        is the height of a rectangle. The width also has room for the label, and for a finger on each circle.

        *asked* is what the caller chose, with None for the other sides. It changes only the size on a C-more
        Micro. The layout uses it in place of the standard size. With *fixed*, as in a title bar, the object
        keeps the *standard* height, and its circle is the one with that height.
        """
        found = (
            face.lines
            for _, obj in self.languages()
            for state in self.states()
            for face in obj.round_faces(state)
            if any(map(str.strip, face.lines.lines))
        )
        texts = list(dict.fromkeys(found))
        width, height = standard[0], standard[1] or 1
        sides, _ = edges_of(self.shown_frame(), None, False, height, micro=project.micro)
        least = 0
        for _, obj in self.languages():
            if label := obj.shown_label():
                lines = text_lines(label.text, label.font)
                wide = max(lines.text_width(line, micro=project.micro)[0] for line in lines.lines)
                least = max(least, math.ceil(wide) + sides)
        if project.micro:
            return self._ellipse_size((max(width or 1, least), height), asked, texts)

        (across, down), (columns, rows) = self.round_edges(), self.round_parts()
        if self.PRESSABLE:
            box = self.pressed_box(Rect(0, 0, _WIDE, height))
            least = max(least, columns * TOUCH + _WIDE - box.width)
        word = max((text.word_width(micro=False) for text in texts), default=0)
        side = max((height - down) // rows, 1)
        # A larger circle can break a line at another space, so each size gets the check.
        room = self.round_room(side)
        while not fixed and room < max(word, _wrapped_height(texts, max(word, room), micro=False)):
            side += 1
            room = self.round_room(side)
        wide = max(columns * side + across, least)
        return width and wide, height if fixed else max(height, rows * side + down)

    def _ellipse_size(
        self, standard: tuple[int, int], asked: Size, texts: Sequence[Lines]
    ) -> tuple[int, int]:
        """Return the size of a round object on a C-more Micro. The ellipse fills it, also at the sides.

        Of all sizes that show each of *texts* whole, this is the one that adds the fewest pixels to the
        *standard* size of a rectangle, for the width and the height together. A side that the caller chose stays.
        If the other one cannot give the texts enough room, it has its standard size.
        """
        frame, label = self.shown_frame(), self.shown_label()
        width, height = asked[0] or standard[0], asked[1] or standard[1]
        word = max((text.word_width(micro=True) for text in texts), default=0)
        whole = [math.ceil(t.text_width(n, micro=True)[0]) for t in texts for n in t.lines]
        high_at = cache(partial(_wrapped_height, texts, micro=True))
        best, fewest = (width, height), None
        for higher in itertools.count():
            size = width, height + higher
            across, down = text_room(
                size, frame, label, groove=not self.PRESSABLE, circle=True, micro=True
            )
            # A width that shows each line without a break is the largest that can help.
            most = across if asked[0] is not None else max(across, *whole, 0)
            widths = range(max(word, across), most + 1)
            found = next((w for w in widths if high_at(w) <= down), None)
            if found is not None and (fewest is None or higher + found - across < fewest):
                fewest = higher + found - across
                best = width + found - across, size[1]
            # A higher ellipse has less width for the text.
            hopeless = asked[0] is not None and across < word
            if asked[1] is not None or hopeless or (fewest is not None and higher >= fewest):
                break
        return best

    def ways_narrower(self, width: int, project: ProjectContents, fits: int) -> list[str]:
        """Return each change after which the object fits in *fits*, the largest width that has room.

        *width* is the width that the object gets if it does not need a larger `standard_width`. It can be larger than
        *fits*. The object then also has to grow or to fill its cell, and the layout says so.

        Each is the end of a sentence, such as ``set divisions.major to 5``. The layout shows them if the object
        is in a row that is too wide.
        """
        return []

    def standard_width(self, width: int, project: ProjectContents) -> int:
        """Return the standard width of the object, which is *width* or more.

        *project* is that of `size_problem`. A type overrides this if what it shows can need more room.
        The layout also uses this for an object with no standard width in a row that is too long.
        """
        return width

    def spare_width(self, project: ProjectContents) -> int:
        """Return by how many pixels an object without a standard width can be narrower than `standard_width`.

        `size_problem` accepts such a width, and the user gets a warning. A type overrides this if it shows only a few
        numbers wrong at that width.
        """
        return 0

    def size_problem(self, rect: Rect, *, touch: int, project: ProjectContents) -> str | None:
        """Return why the object cannot have the size of *rect*, or None.

        The layout calls this for an object with the look of its theme. *touch* is the smallest size
        for a finger, in pixels. *project* has the tags that the call knows. The layout itself checks
        the part that `pressed_box` returns. A type overrides this if it would show something wrong or
        nothing at all, such as a number without its lower half.
        """
        return None

    def size_warning(self, rect: Rect, *, touch: int) -> str | None:
        """Return what is ugly or hard to use if the object has the size of *rect*, or None.

        The layout warns about it and builds the object. *touch* is that of `size_problem`. A type that overrides this
        gives no `gray_flaw`.
        """
        return replace(self, rect=rect).gray_flaw() if self.ea9 else None

    def states(self) -> dict[str, str]:
        """Return each state that `draw` accepts, with words that say when the object is in it.

        Together, the states show every text of the object in every font that it can have.
        """
        return {"off": "while it is off", "on": "while it is on"}

    def look_tags(self) -> tuple[str, ...]:
        """Return the tags whose values decide how the object looks while it shows.

        If only some of them have a value, the object gets a mark. A type overrides this if it has more than one.
        """
        tag = self.shown_tag() or getattr(self, "lamp", None) or getattr(self, "tag", None)
        return () if tag is None or self.looks_same() else (tag,)

    def value_state(self, state: str) -> str:
        """Return the state for `draw` with the values of `seen`, or *state* if they do not decide it.

        A type overrides this if more than one bit decides its look.
        """
        value = next((self.seen.get(tag) for tag in self.look_tags()), None)
        return state if value is None else "on" if value else "off"

    def drawn_now(self, micro: bool) -> Set[str]:
        """Return the paths of the fields that the preview draws only for a value or on a C-more Micro."""
        return frozenset()

    def languages(self) -> Iterator[tuple[int, Self]]:
        """Yield the number of each language, and the object with only the texts of that language.

        Leave out a language with the same texts as an earlier one. A text that the editor put there, such as
        ``STATIC TEXT`` in a `StaticText`, counts as the text of the first language.
        """

        def text(value: Any, n: int) -> Any:
            if not isinstance(value, tuple):
                return value
            return value[0] if value[n] in self.placeholders() else value[n]

        earlier: list[dict[str, Any]] = []
        for n in range(LANGUAGES):
            texts: dict[str, Any] = {}
            for prop in self.SETTINGS:
                value = get_field(self, prop.path)
                if isinstance(prop.rule, LanguageText):
                    texts[prop.path] = text(value, n)
                elif isinstance(prop.rule, Each) and isinstance(prop.rule.rule, LanguageText):
                    texts[prop.path] = value and tuple(text(each, n) for each in value)
            if texts not in earlier:
                earlier.append(texts)
                yield n + 1, with_fields(self, texts)

    def language_path(self, key3: str, index: int | None = None) -> str | None:
        """Return the path of the text that Language Edit calls *key3*, or None if pycmore has no name for it.

        *index* is the index in Key4, for one of several texts. The path is that of `items`, such as ``on.text``
        or ``on_texts[1]``. The object can have no text there. A type overrides this if C-more has another order.
        """
        path = LANGUAGE_EDIT.get(key3)
        return path if path is None or index is None else f"{path}[{index}]"

    def seen_texts(self) -> dict[str, str]:
        """Return each text that an operator can see and C-more can translate, in the first language, by its path.

        The path is that of `items`. A text that no operator sees is not here, such as that of a label that does
        not show. A text can be blank.
        """
        reasons, found = self.ignored(), {}
        for path, rule, value in self.items():
            if not isinstance(rule, LanguageText):
                continue
            text = value[0] if isinstance(value, tuple) else value
            hidden = path == "label.text" and self.shown_label() is None
            if not hidden and not reason_for(path.partition("[")[0], reasons):
                found[path] = text
        return found

    def flaws_in(
        self, state: str, *, micro: bool, way: str | None = None, circle_way: str | None = None
    ) -> list[TextFlaw]:
        """Return a sentence for each text that C-more does not show whole in *state* and in the first language.

        A sentence about characters that the font does not have is a `FontFlaw`.
        """
        canvas = Canvas(micro=micro, way=way, circle_way=circle_way)
        self.draw(canvas, state)
        return canvas.flaws

    def text_flaws(
        self,
        state: str = "off",
        *,
        micro: bool,
        way: str | None = None,
        circle_way: str | None = None,
    ) -> list[tuple[str, TextFlaw]]:
        """Return what is wrong with each text in any state and any language.

        The warnings and the red marks of the preview both come from here. Each item has two parts. The second
        is a sentence. The first is the start of that sentence, such as "In language 2, while it is on, ". It is
        empty if the object looks like that in *state* and the first language. *way* and *circle_way* are those
        of `Canvas`.
        """
        way = way or (self.whole.way if self.whole else self.way_to_fit(micro=micro))
        states = self.states()
        found: dict[TextFlaw, str] = {}
        for number, obj in self.languages():
            for each in sorted(states, key=lambda name: name != state):
                flaws = obj.flaws_in(each, micro=micro, way=way, circle_way=circle_way)
                when = [f"in language {number}"] if number > 1 else []
                when += [states[each]] if each != state else []
                start = "".join(f"{part}, " for part in when)
                for flaw in flaws:
                    # A label or a text that several looks have is there only once.
                    found.setdefault(flaw, start[:1].upper() + start[1:])
        return [(start, flaw.but(self.without_height(flaw))) for flaw, start in found.items()]

    def way_to_fit(self, *, micro: bool) -> str | None:
        """Return the advice for every text that does not fit, as `Canvas.way`, or None.

        With None, the advice for each text counts only what that text needs.
        """
        return None

    def parts(self) -> tuple[StyledObject, ...]:
        """Return the objects that the panel gets for this one. Most types return only themselves.

        The first object has the name of this one. The others need a name that is free on the screen.
        """
        return (self,)

    def part_areas(self, rect: Rect) -> tuple[tuple[Rect, bool], ...]:
        """Return the rectangle of each of `parts` for an object in *rect*, and whether the part has `SHAPE`.

        The layout calls this before `parts`, so that it checks what the panel gets.
        """
        return ((rect, self.SHAPE),)

    def fitted(self, project: ProjectContents) -> Self:
        """Return the object as `write_ea9` writes it to *project*.

        A type can set a field here that depends on the project, such as the data type of its tag.
        `write_ea9` calls this only if no object has a problem, so each tag is there and has a type
        that its field accepts. It checks the result again.
        """
        obj, _, _ = self.in_file(project)
        if not (fixed := self.fixed_settings(project.micro)):
            return obj
        others = tuple(item for item in self.extra if item not in fixed)
        return replace(obj, extra=(*others, *fixed))

    def face(self, state: str) -> Face | None:
        """Return what the preview draws inside the frame while the bits are *state*, on or off.

        Return None if the type has its own `draw`.
        """
        return None

    def draw(self, canvas: Canvas, state: str) -> None:
        """Draw the preview of the object on *canvas*."""
        face = self.face(state)
        if face is None:
            raise NotImplementedError(f"{type(self).__name__} needs `face` or its own `draw`.")
        face = replace(face, circle=self.is_round(), ea9=self.ea9)
        draw_control(canvas, self.rect, self.shown_frame(), self.shown_label(), face)

    def is_round(self) -> bool:
        """Return whether C-more draws the face of the object as a circle."""
        return getattr(self, "object_style", None) is ObjectStyle.ROUND

    def guess(self) -> str | None:
        """Return a sentence about what the preview could show wrong, or None.

        The preview does not know the project. A type overrides this if the data type of its tag can
        change the picture so much that a reader would be misled. The object then gets a mark.
        """
        return None

    def remark(self) -> str | None:
        """Return a sentence for the tooltip of the preview, or None.

        The object gets no mark. `guess` is for a picture that needs one.
        """
        return None

    def or_thinner_frame(self) -> str:
        """Return the end of a sentence that says how to get more room, or nothing for a thin frame."""
        frame = self.shown_frame()
        if frame is None and self.micro:
            frame = Frame.DEFAULT  # EA1-PGM draws it if the file names no frame.
        if frame in (None, Frame.NONE, Frame.SIMPLE):
            return ""
        return f", or choose a frame that takes less room, such as {shown(Frame.SIMPLE)}"

    def shown_label(self) -> Label | None:
        """Return the label that the object shows, or None."""
        label = getattr(self, "label", None)
        return label if isinstance(label, Label) and label.shown else None

    def shown_frame(self) -> int | None:
        """Return the frame number of the object from its field or its `extra`, or None."""
        if self.frame is not None:
            return FRAME.held(self.frame)
        (frame,) = FRAME_TYPE
        for item in self.extra:
            if item.id == frame.id and isinstance(item.value, int):
                return item.value
        return None


def is_old(part: Any) -> bool:
    """Return whether a reader made *part*, an object or an alarm, and not a call in a `Panel` block."""
    return getattr(part, "project", None) is not None and not getattr(part, "added_by", "")


def is_from_ea9(obj: StyledObject) -> bool:
    """Return whether `read_ea9` made *obj*. An EA9 panel shows it as before, also where a call would be refused."""
    return is_old(obj) and not getattr(obj.project, "micro", True)


def reason_for(path: str, reasons: Mapping[str, str]) -> str | None:
    """Return the reason that *reasons* has for the field at *path*, or for its group."""
    return reasons.get(path) or reasons.get(path.partition(".")[0])


@cache
def _groups(cls: type[StyledObject]) -> dict[str, type]:
    names = dict.fromkeys(p.path.split(".")[0] for p in cls.SETTINGS if "." in p.path)
    hints = get_type_hints(cls)
    return {name: hints[name] for name in names}


@cache
def _written_paths(cls: type[StyledObject]) -> frozenset[str]:
    rules = {p.path: single(p.rule) for p in cls.SETTINGS}
    return frozenset(p for p, rule in rules.items() if isinstance(rule, TagRef) and rule.writes)


@cache
def _defaults(cls: type[StyledObject]) -> dict[str, object]:
    """Return the default of each field that has a setting, by path."""
    plain = cls("?", Rect(0, 0, 1, 1))
    return {prop.path: get_field(plain, prop.path) for prop in cls.SETTINGS}


@cache
def _absent(cls: type[StyledObject]) -> dict[str, object]:
    """Return the fields that *cls* has no setting for, by path, with their value when not set.

    They are fields of `StyledObject`, or of a group that the type uses only in part.
    """
    found: dict[str, object] = {prop.path: prop.rule.unset for prop in _COMMON}
    groups: dict[str, Any] = dict(cls.groups())
    for name, group in groups.items():
        found |= {f"{name}.{item.name}": item.default for item in fields(group) if item.compare}
    paths = {prop.path for prop in cls.SETTINGS}
    return {path: unset for path, unset in found.items() if path not in paths}


_Object = TypeVar("_Object", bound=StyledObject)


def with_fields(obj: _Object, values: Mapping[str, Any]) -> _Object:
    """Return *obj* with the fields at the paths of *values* set."""
    changes: dict[str, Any] = {}
    for path, value in values.items():
        group, _, name = path.rpartition(".")
        if group:
            changes[group] = replace(changes.get(group, getattr(obj, group)), **{name: value})
        else:
            changes[name] = value
    return replace(obj, **changes)


def colored(group: str, colors: Colors, font: Font | None) -> dict[str, Any]:
    """Return the values of the two colors and the font of *group*, for `StyledObject.look`."""
    return {
        f"{group}.text_color": colors.text,
        f"{group}.back_color": colors.back,
        f"{group}.font": font,
    }
