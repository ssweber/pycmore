"""The dataclasses of a screen and of its objects.

An object holds what the file holds. A field that is None, or a flag that is False, is not
written, so the editor uses its default. `Theme.style` in `themes.py` returns a copy of an
object with the colors, fonts and frame of a role. A property that no field can hold is in
`extra`. An object is a `RawObject` if its type has no dataclass, or if it has no valid name,
size or number of digits.

`pycmore.ea9.kinds` has the dataclass of each type. This module exports them too.
"""

from __future__ import annotations

from dataclasses import KW_ONLY, dataclass, field
from typing import Any

from ._object import Caption, Label, StyledObject, ValueStyle, Visibility
from ._panels import PanelSize
from ._records import ObjectRecord, ScreenRecord
from ._rect import Rect
from ._schema import LabelPosition, Prop
from ._values import shown
from .kinds import *
from .kinds import CLASSES

__all__ = [
    "Caption",
    "Label",
    "LabelPosition",
    "RawObject",
    "Screen",
    "ScreenObject",
    "StyledObject",
    "ValueStyle",
    "Visibility",
]


def record_rect(record: ObjectRecord) -> Rect | None:
    """Return the rectangle of *record*, or None if it has no size."""
    left, top, right, bottom = record.rect
    if right <= left or bottom <= top:
        return None
    return Rect(left, top, right - left, bottom - top)


def _readable_name(record: ObjectRecord, props: tuple[Prop, ...]) -> bool:
    names = [item for item in record.properties if item.id == props[0].id]
    return len(names) == 1 and bool(names[0].value) and props[0].rule.check(names[0].value) is None


def is_readable(record: ObjectRecord) -> bool:
    """Return True if a dataclass can hold *record*."""
    cls = CLASSES.get(record.type_name)
    return (
        cls is not None
        and record_rect(record) is not None
        and _readable_name(record, cls.SETTINGS)
        and cls.can_hold(record)
    )


@dataclass(frozen=True)
class RawObject:
    """An object that no dataclass holds, as its record.

    Its type has no dataclass, such as `Group`. Or it has no valid name, size or number of
    digits for the dataclass of its type.
    """

    record: ObjectRecord

    def __post_init__(self) -> None:
        if not isinstance(self.record, ObjectRecord):
            raise TypeError(f"RawObject: pass an ObjectRecord, not {type(self.record).__name__}.")
        if is_readable(self.record):
            raise ValueError(
                f"RawObject {self.record.name!r}: record is a {self.record.type_name}. "
                "Use its dataclass."
            )

    @property
    def name(self) -> str | None:
        """The name of the object, or None if it does not have one."""
        return self.record.name


ScreenObject = StyledObject | RawObject


@dataclass(frozen=True)
class Screen:
    """A screen.

    `head` and `settings` are the bytes of a screen record that pycmore does not decode. A
    screen that was read has its own, but `head` is None if it only names a version that pycmore does not write.
    If one of them is None, `screen_to_record` takes it from a template.

    `panel` is the panel that the screen was built for. `write_micro` needs it, and both writers refuse
    screens for different panels in one file. The file of a screen does not have it, so it does not count
    when you compare two screens.

    `warned` says which warnings about the tags of several objects the `Panel` block gave. It has the texts of
    the `address_warnings`, and the `NumberWarning.about` of the `number_warnings`. A writer does not give them
    again.

    `shown` has the objects of all screens of the panel that show the number of a tag or copy it. A writer can get only
    some of the screens, and `pycmore.ea9._tag_numbers.Readings` still knows how the operator reads the tag.

    `project` is the old project that a reader took the screen from, or None. `StyledObject.project` is the same for
    an object, which can get to another screen.
    """

    number: int
    title: str
    objects: tuple[ScreenObject, ...] = ()
    _: KW_ONLY
    head: bytes | None = None
    settings: bytes | None = None
    note: str = ""
    panel: PanelSize | None = field(default=None, compare=False)
    warned: tuple[object, ...] = field(default=(), compare=False, repr=False)
    shown: tuple[Any, ...] = field(default=(), compare=False, repr=False)
    project: Any = field(default=None, compare=False, repr=False)

    def __post_init__(self) -> None:
        if not isinstance(self.panel, PanelSize | None):
            message = f"panel is {shown(self.panel)}. Pass a PanelSize, such as PANEL_7IN."
            raise TypeError(f"Screen {shown(self.number)}: {message}")
        stand_in: dict[str, Any] = {
            "head": b"EA-SCR  \0\0\x34\x06".ljust(300, b"\0"),
            "number": 0,
            "title": "",
            "note": "",
            "settings": bytes(11),
        }
        # One field at a time goes into the record, so an error can name the field.
        for name in stand_in:
            value = getattr(self, name)
            if value is None and name in ("head", "settings"):
                continue
            try:
                ScreenRecord(**{**stand_in, name: value}, objects=())
            except (TypeError, ValueError) as error:
                message = f"Screen {shown(self.number)}: {name} is not valid. {error}"
                exception = type(error)(message)
                vars(exception)["problem"] = str(error)
                raise exception from None
        if not isinstance(self.objects, tuple) or not all(
            isinstance(item, ScreenObject) for item in self.objects
        ):
            raise TypeError(f"Screen {self.number}: pass objects as a tuple of screen objects.")
