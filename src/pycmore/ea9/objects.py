"""The dataclasses of a screen and of its objects.

A field that is None, or a flag that is False, is not written, so the editor uses its default.
A color, font or frame that is None and that the role of the object styles gets the value of
the theme. A property that no field can hold is in `extra`. An object of another type is a
`RawObject`.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import KW_ONLY, dataclass, field
from typing import Any, ClassVar

from ._fonts import Font
from ._records import ObjectRecord, Property, ScreenRecord
from ._rect import Rect
from ._schema import (
    SCHEMA,
    UNKNOWN,
    Alignment,
    ButtonAction,
    Condition,
    FontRef,
    Justify,
    LabelAlignment,
    LabelPosition,
    ObjectStyle,
    Prop,
    SoundType,
    TagRef,
)

TextValue = str | tuple[str, ...]

# The last line of the description of an object that has a role. `own` lists the fields that the
# object sets itself and that the role would style.
_MARKER = re.compile(r"(?:\A|\n)\[pycmore role=([a-z]+)(?: own=([a-z_.,]+))?\]\Z")
_DESCRIPTION = 0x61F7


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
    """The colors and the font of the number that a numeric entry shows."""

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


@dataclass(frozen=True)
class Visibility:
    """Shows the object only while a tag has a value."""

    enabled: bool = False
    tag: str | None = None
    condition: Condition | None = None
    value: float | None = None


@dataclass(frozen=True)
class Range:
    """The lowest and the highest number that the operator can enter."""

    enabled: bool = False
    minimum: float | None = None
    maximum: float | None = None


@dataclass(frozen=True)
class Scaling:
    """Maps the number in the PLC to the number on the screen."""

    enabled: bool = False
    plc1: float | None = None
    plc2: float | None = None
    display1: float | None = None
    display2: float | None = None


@dataclass(frozen=True)
class Focus:
    """Gives the object the keypad focus while a tag has a value."""

    enabled: bool = False
    tag: str | None = None
    condition: Condition | None = None
    value: float | None = None


@dataclass(frozen=True)
class Notification:
    """Sets a tag when the operator enters a number, and waits for a handshake tag."""

    enabled: bool = False
    tag: str | None = None
    handshake_tag: str | None = None
    timeout: int | None = None


_GROUPS: dict[str, type] = {
    "on": Caption,
    "off": Caption,
    "content": Caption,
    "value": ValueStyle,
    "label": Label,
    "visibility": Visibility,
    "range": Range,
    "scaling": Scaling,
    "focus": Focus,
    "notification": Notification,
}


def _groups(type_name: str) -> list[str]:
    """Return the names of the fields of *type_name* that hold a group of settings."""
    return list(dict.fromkeys(p.path.split(".")[0] for p in SCHEMA[type_name] if "." in p.path))


def _get(obj: object, path: str) -> Any:
    for name in path.split("."):
        obj = getattr(obj, name)
    return obj


def _is_set(value: object) -> bool:
    return value is not None and value is not False


def _marker(type_name: str, description: object) -> tuple[str, str | None, frozenset[str]]:
    """Return the text before the marker, the role and the own fields of a description.

    The role is None if *description* does not end with the marker of a role of *type_name*.
    """
    if isinstance(description, str) and (match := _MARKER.search(description)):
        if match[1] in _CLASSES[type_name].ROLES:
            own = frozenset(match[2].split(",") if match[2] else ())
            return description[: match.start()], match[1], own
    return str(description), None, frozenset()


@dataclass(frozen=True)
class _ScreenObject:
    """What every object with a dataclass has."""

    ROLES: ClassVar[tuple[str, ...]]

    name: str
    rect: Rect
    _: KW_ONLY
    role: str | None = None
    frame: int | None = None
    visibility: Visibility = field(default_factory=Visibility)
    locked: bool = False
    description: str | None = None
    tail: bytes = b"\x01"
    extra: tuple[Property, ...] = ()

    def __post_init__(self) -> None:
        type_name = type(self).__name__
        owner = f"{type_name} {self.name!r}"

        def fail(path: str, value: object, problem: str, error: type = ValueError) -> Exception:
            shown = repr(value)
            shown = shown if len(shown) <= 40 else shown[:40] + "..."
            return error(f"{owner}: {path} is {shown}. {problem}")

        if not isinstance(self.name, str) or not self.name:
            raise fail("name", self.name, "Pass a name.")
        if not isinstance(self.rect, Rect):
            raise fail("rect", self.rect, "Pass a Rect.", TypeError)
        edges = (self.rect.x, self.rect.y, self.rect.right, self.rect.bottom)
        if not all(-0x8000 <= edge <= 0x7FFF for edge in edges):
            raise fail("rect", self.rect, "Each edge must be -32768 to 32767.")
        if self.role is not None and self.role not in self.ROLES:
            raise fail("role", self.role, f"Pass None or one of {', '.join(self.ROLES)}.")
        for group in _groups(type_name):
            value = getattr(self, group)
            if type(value) is not _GROUPS[group]:
                raise fail(group, value, f"Pass a {_GROUPS[group].__name__}.", TypeError)
        for prop in SCHEMA[type_name]:
            value = _get(self, prop.path)
            if value is None:
                continue
            if problem := prop.rule.check(value):
                raise fail(prop.path, value, problem)
        if self.description is not None:
            if not self.description:
                raise fail("description", self.description, "Pass None for no description.")
            if _marker(type_name, self.description)[1] is not None:
                raise fail("description", self.description, "It ends with the mark of a role.")
        if not isinstance(self.tail, bytes) or len(self.tail) > 0xFFFF:
            raise fail("tail", self.tail, "Pass at most 65535 bytes.")
        self._check_extra(fail)

    def _check_extra(self, fail: Any) -> None:
        if not isinstance(self.extra, tuple) or not all(
            isinstance(item, Property) for item in self.extra
        ):
            raise fail("extra", self.extra, "Pass a tuple of Property.", TypeError)
        props = {prop.id: prop for prop in SCHEMA[type(self).__name__]}
        counts = Counter(item.id for item in self.extra)
        for item in self.extra:
            if (prop := props.get(item.id)) is None:
                continue
            taken = _is_set(_get(self, prop.path))
            if item.id == _DESCRIPTION:
                taken = taken or self.role is not None
            # A reader puts a value in the field if the field can hold it. The names of tags
            # and fonts depend on the maps, so the converter checks those.
            readable = not isinstance(prop.rule, TagRef | FontRef) and counts[item.id] == 1
            if readable:
                # An empty description is not a value of the field.
                empty = item.id == _DESCRIPTION and not item.value
                readable = not empty and prop.rule.decode(item.value) is not UNKNOWN
            if taken or readable:
                raise fail("extra", f"{item.id:#06x}", f"Set the field {prop.path} instead.")


@dataclass(frozen=True)
class PushButton(_ScreenObject):
    """A button that changes a discrete tag."""

    ROLES: ClassVar[tuple[str, ...]] = ("neutral", "start", "stop", "reset", "run")

    _: KW_ONLY
    role: str | None = "neutral"
    tag: str | None = None
    action: ButtonAction | None = None
    object_style: ObjectStyle | None = None
    on: Caption = field(default_factory=Caption)
    off: Caption = field(default_factory=Caption)
    label: Label = field(default_factory=Label)
    press_delay: bool = False
    press_delay_time: int | None = None
    release_delay: bool = False
    release_delay_time: int | None = None
    sound: SoundType | None = None
    password: bool = False


@dataclass(frozen=True)
class IndicatorLight(_ScreenObject):
    """A lamp that shows a discrete tag."""

    ROLES: ClassVar[tuple[str, ...]] = ("run", "warning", "fault")

    _: KW_ONLY
    role: str | None = "run"
    tag: str | None = None
    object_style: ObjectStyle | None = None
    on: Caption = field(default_factory=Caption)
    off: Caption = field(default_factory=Caption)
    label: Label = field(default_factory=Label)


@dataclass(frozen=True)
class NumericEntry(_ScreenObject):
    """A number that the operator can change, or read with the role `reading`.

    The defaults of `keypad`, `total_digits` and `scaling` are those of a project that
    C-more 9.03 converted. The role changes only how the object looks.
    """

    ROLES: ClassVar[tuple[str, ...]] = ("setpoint", "reading")

    _: KW_ONLY
    role: str | None = "setpoint"
    tag: str | None = None
    object_style: ObjectStyle | None = None
    keypad: int | None = 11401
    value: ValueStyle = field(default_factory=ValueStyle)
    justify: Justify | None = None
    total_digits: int | None = 4
    fractional_digits: int | None = None
    comma_separator: bool = False
    prefix: str | None = None
    suffix: str | None = None
    use_display_tag: bool = False
    display_tag: str | None = None
    use_decimal_point_tag: bool = False
    decimal_point_tag: str | None = None
    label: Label = field(default_factory=Label)
    range: Range = field(default_factory=Range)
    scaling: Scaling = field(default_factory=lambda: Scaling(plc2=9999.0, display2=9999.0))
    focus: Focus = field(default_factory=Focus)
    notification: Notification = field(default_factory=Notification)
    password: bool = False

    def __post_init__(self) -> None:
        super().__post_init__()
        total, part = self.total_digits, self.fractional_digits
        if total is not None and part is not None and part > total:
            raise ValueError(
                f"NumericEntry {self.name!r}: fractional_digits is {part}. It must be at most "
                f"total_digits, which is {total}."
            )


@dataclass(frozen=True)
class StaticText(_ScreenObject):
    """A text that does not change."""

    ROLES: ClassVar[tuple[str, ...]] = ("label", "title", "page")

    _: KW_ONLY
    role: str | None = "label"
    content: Caption = field(default_factory=Caption)
    advanced: bool = False


_CLASSES: dict[str, type[_ScreenObject]] = {
    cls.__name__: cls for cls in (PushButton, IndicatorLight, NumericEntry, StaticText)
}


def _record_rect(record: ObjectRecord) -> Rect | None:
    left, top, right, bottom = record.rect
    if right <= left or bottom <= top:
        return None
    return Rect(left, top, right - left, bottom - top)


def _readable_name(record: ObjectRecord, props: tuple[Prop, ...]) -> bool:
    names = [item for item in record.properties if item.id == props[0].id]
    return len(names) == 1 and bool(names[0].value) and props[0].rule.check(names[0].value) is None


def _too_many_digits(record: ObjectRecord) -> bool:
    """Return True if *record* is a numeric entry with more fractional than total digits."""
    values = {item.id: item.value for item in record.properties}
    total, part = values.get(0x2684), values.get(0x2685)
    if record.type_name != "NumericEntry":
        return False
    return isinstance(total, int) and isinstance(part, int) and part > total


def _is_readable(record: ObjectRecord) -> bool:
    """Return True if a dataclass can hold *record*."""
    props = SCHEMA.get(record.type_name)
    return (
        props is not None
        and _record_rect(record) is not None
        and _readable_name(record, props)
        and not _too_many_digits(record)
    )


@dataclass(frozen=True)
class RawObject:
    """An object that has no dataclass, such as a `Group`, as its record."""

    record: ObjectRecord

    def __post_init__(self) -> None:
        if not isinstance(self.record, ObjectRecord):
            raise TypeError(f"RawObject: pass an ObjectRecord, not {type(self.record).__name__}.")
        if _is_readable(self.record):
            raise ValueError(
                f"RawObject {self.record.name!r}: record is a {self.record.type_name}. "
                "Use its dataclass."
            )

    @property
    def name(self) -> str | None:
        """The name of the object, or None if it does not have one."""
        return self.record.name


ScreenObject = PushButton | IndicatorLight | NumericEntry | StaticText | RawObject


@dataclass(frozen=True)
class Screen:
    """A screen.

    `head` and `settings` are the bytes of a screen record that pycmore does not decode. Take
    them from a screen of the base project.
    """

    number: int
    title: str
    objects: tuple[ScreenObject, ...] = ()
    _: KW_ONLY
    head: bytes
    settings: bytes
    note: str = ""

    def __post_init__(self) -> None:
        ScreenRecord(self.head, self.number, self.title, self.note, self.settings, ())
        if not isinstance(self.objects, tuple) or not all(
            isinstance(item, ScreenObject) for item in self.objects
        ):
            raise TypeError(f"Screen {self.number}: pass objects as a tuple of screen objects.")
