"""Turn a `Screen` into a `ScreenRecord` and back."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from typing import Any

from ._fonts import Font
from ._images import Picture
from ._object import StyledObject, get_field
from ._records import ObjectRecord, Property, ScreenRecord
from ._schema import UNKNOWN, FontRef, Maps, Names, PictureRef, Ref
from ._values import shown
from .kinds import CLASSES
from .objects import RawObject, Screen, ScreenObject, is_readable, record_rect


def screen_fonts(screen: Screen) -> tuple[Font, ...]:
    """Return the fonts that `screen_to_record` needs a number for, each one time.

    The fonts of a `RawObject` are numbers already, so they are not in the result.
    """
    return _values_of(screen, FontRef)


def screen_pictures(screen: Screen) -> tuple[Picture, ...]:
    """Return the pictures that `screen_to_record` needs a number for, each one time.

    The pictures of a `RawObject` are numbers already, so they are not in the result.
    """
    return _values_of(screen, PictureRef)


def _values_of(screen: Screen, kind: type[Ref]) -> tuple[Any, ...]:
    """Return the values of the fields with a rule of the class *kind*, each one time."""
    objects = (obj for obj in screen.objects if not isinstance(obj, RawObject))
    found = (item for obj in objects for item in obj.items())
    return tuple(dict.fromkeys(value for _, rule, value in found if isinstance(rule, kind)))


def _names(numbers: Mapping[Any, int], what: str) -> dict[int, Any]:
    result: dict[int, Any] = {}
    for name, number in numbers.items():
        if type(number) is not int or not 0 <= number <= 0xFFFF:
            raise ValueError(
                f"The number of the {what} {name!r} is {shown(number)}. It must be 0 to 65535."
            )
        if number in result:
            raise ValueError(
                f"{result[number]!r} and {name!r} have the same {what} number {number}."
            )
        result[number] = name
    return result


def _all_names(maps: Maps) -> Names:
    """Return the reverse of *maps*."""
    kinds = {"tags": "tag", "fonts": "font", "pictures": "picture"}
    return {table: _names(getattr(maps, table), what) for table, what in kinds.items()}


def _object_record(obj: StyledObject, maps: Maps, names: Names) -> ObjectRecord:
    type_name = type(obj).__name__
    owner = f"{type_name} {obj.name!r}"
    props = obj.SETTINGS
    counts = Counter(item.id for item in obj.extra)
    for prop in props:
        if prop.rule.refers and counts[prop.id] == 1:
            stored = next(item.value for item in obj.extra if item.id == prop.id)
            if prop.rule.load(stored, names) is not UNKNOWN:
                raise ValueError(
                    f"{owner}: extra has the property {prop.id:#06x}. "
                    f"Set the field {prop.path} instead."
                )
    for path, rule, value in obj.items():
        if isinstance(rule, Ref) and value not in maps.of(rule):
            raise ValueError(
                f"{owner}: {path} is {value!r}. The {rule.table} that you passed do not have it."
            )
    written = [
        Property(prop.id, prop.rule.store(value, maps))
        for prop in props
        if prop.rule.is_set(value := get_field(obj, prop.path))
    ]
    rect = obj.rect
    return ObjectRecord(
        type_name,
        (rect.x, rect.y, rect.right, rect.bottom),
        (*written, *obj.extra),
    )


def _object(record: ObjectRecord, names: Names) -> ScreenObject:
    if not is_readable(record):
        return RawObject(record)
    cls = CLASSES[record.type_name]
    props = cls.SETTINGS
    by_id = {prop.id: prop for prop in props}
    counts = Counter(item.id for item in record.properties)
    values: dict[str, Any] = {prop.path: prop.rule.unset for prop in props}
    extra = []
    for item in record.properties:
        prop = by_id.get(item.id)
        value = UNKNOWN
        if prop is not None and counts[item.id] == 1:
            value = prop.rule.load(item.value, names)
        if value is UNKNOWN:
            extra.append(item)
        else:
            assert prop is not None
            values[prop.path] = value

    arguments: dict[str, Any] = {k: v for k, v in values.items() if "." not in k}
    for group, group_class in cls.groups().items():
        start = f"{group}."
        arguments[group] = group_class(
            **{k.removeprefix(start): v for k, v in values.items() if k.startswith(start)}
        )
    rect = record_rect(record)
    assert rect is not None
    return cls(rect=rect, extra=tuple(extra), **arguments)


def screen_to_record(
    screen: Screen,
    *,
    tags: Mapping[str, int] | None = None,
    fonts: Mapping[Font, int] | None = None,
    pictures: Mapping[Picture, int] | None = None,
    template: ScreenRecord | None = None,
) -> ScreenRecord:
    """Return the record of *screen*.

    *tags* maps the name of each tag to its number. *fonts* maps each font to its number in the
    font list, as `add_fonts` returns it. *pictures* maps each picture to its number, as
    `add_pictures` returns it. A `head` or `settings` of the screen that is None is taken from
    *template*, such as a screen of the base project.

    Raises:
        ValueError: A tag, font or picture is not in the maps, a value does not fit, or the
            screen needs a template. The message names the object or the screen, and the field.
    """
    head, settings = screen.head, screen.settings
    if template is not None:
        head = template.head if head is None else head
        settings = template.settings if settings is None else settings
    if head is None or settings is None:
        missing = "head" if head is None else "settings"
        raise ValueError(
            f"Screen {screen.number}: {missing} is None. Pass template, such as a screen of "
            "the base project."
        )
    maps = Maps(tags or {}, fonts or {}, pictures or {})
    names = _all_names(maps)
    objects = tuple(
        obj.record if isinstance(obj, RawObject) else _object_record(obj, maps, names)
        for obj in screen.objects
    )
    return ScreenRecord(head, screen.number, screen.title, screen.note, settings, objects)


def screen_from_record(
    record: ScreenRecord,
    *,
    tags: Mapping[str, int] | None = None,
    fonts: Mapping[Font, int] | None = None,
    pictures: Mapping[Picture, int] | None = None,
) -> Screen:
    """Return the screen of *record*.

    The number of a tag, font or picture that the maps do not have stays in the `extra` of its
    object.
    """
    names = _all_names(Maps(tags or {}, fonts or {}, pictures or {}))
    return Screen(
        record.number,
        record.title,
        tuple(_object(obj, names) for obj in record.objects),
        head=record.head,
        settings=record.settings,
        note=record.note,
    )
