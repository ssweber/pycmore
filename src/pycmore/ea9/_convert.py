"""Turn a `Screen` into a `ScreenRecord` and back."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from typing import Any

from ._fonts import Font
from ._records import ObjectRecord, Property, ScreenRecord
from ._schema import SCHEMA, UNKNOWN, FontRef, Maps, Prop, TagRef
from .objects import (
    _CLASSES,
    _GROUPS,
    RawObject,
    Screen,
    ScreenObject,
    _get,
    _groups,
    _is_readable,
    _is_set,
    _record_rect,
    _ScreenObject,
)


def screen_fonts(screen: Screen) -> tuple[Font, ...]:
    """Return the fonts that `screen_to_record` needs a number for, each one time.

    The fonts of a `RawObject` are numbers already, so they are not in the result.
    """
    result: dict[Font, None] = {}
    for obj in screen.objects:
        if isinstance(obj, RawObject):
            continue
        for prop in SCHEMA[type(obj).__name__]:
            if isinstance(prop.rule, FontRef) and (font := _get(obj, prop.path)) is not None:
                result[font] = None
    return tuple(result)


def _numbers(maps: Maps, prop: Prop) -> Mapping[Any, int]:
    return maps.tags if isinstance(prop.rule, TagRef) else maps.fonts


def _names(numbers: Mapping[Any, int], what: str) -> dict[int, Any]:
    result: dict[int, Any] = {}
    for name, number in numbers.items():
        if type(number) is not int or not 0 <= number <= 0xFFFF:
            raise ValueError(
                f"The number of the {what} {name!r} is {number!r}. It must be 0 to 65535."
            )
        if number in result:
            raise ValueError(
                f"{result[number]!r} and {name!r} have the same {what} number {number}."
            )
        result[number] = name
    return result


def _object_record(obj: _ScreenObject, maps: Maps) -> ObjectRecord:
    type_name = type(obj).__name__
    owner = f"{type_name} {obj.name!r}"
    props = SCHEMA[type_name]
    counts = Counter(item.id for item in obj.extra)
    for prop in props:
        if isinstance(prop.rule, TagRef | FontRef) and counts[prop.id] == 1:
            stored = next(item.value for item in obj.extra if item.id == prop.id)
            if stored in _numbers(maps, prop).values():
                raise ValueError(
                    f"{owner}: extra has the property {prop.id:#06x}. "
                    f"Set the field {prop.path} instead."
                )
    written = []
    for prop in props:
        value = _get(obj, prop.path)
        if not _is_set(value):
            continue
        if isinstance(prop.rule, TagRef | FontRef):
            numbers = _numbers(maps, prop)
            if value not in numbers:
                what = "tags" if isinstance(prop.rule, TagRef) else "fonts"
                raise ValueError(
                    f"{owner}: {prop.path} is {value!r}. The {what} that you passed do not have it."
                )
            written.append(Property(prop.id, numbers[value]))
        else:
            written.append(Property(prop.id, prop.rule.encode(value)))
    rect = obj.rect
    return ObjectRecord(
        type_name,
        (rect.x, rect.y, rect.right, rect.bottom),
        (*written, *obj.extra),
        obj.tail,
    )


def _object(record: ObjectRecord, names: tuple[dict, dict]) -> ScreenObject:
    if not _is_readable(record):
        return RawObject(record)
    type_name = record.type_name
    props = SCHEMA[type_name]
    by_id = {prop.id: prop for prop in props}
    counts = Counter(item.id for item in record.properties)
    values: dict[str, Any] = {prop.path: None for prop in props}
    extra = []
    for item in record.properties:
        prop = by_id.get(item.id)
        value = UNKNOWN
        if prop is not None and counts[item.id] == 1:
            if isinstance(prop.rule, TagRef | FontRef):
                value = names[isinstance(prop.rule, FontRef)].get(item.value, UNKNOWN)
            else:
                value = prop.rule.decode(item.value)
        if value is UNKNOWN:
            extra.append(item)
        else:
            assert prop is not None
            values[prop.path] = value

    for prop in props:
        if values[prop.path] is None and prop.rule.check(False) is None:
            values[prop.path] = False

    arguments: dict[str, Any] = {k: v for k, v in values.items() if "." not in k}
    for group in _groups(type_name):
        start = f"{group}."
        arguments[group] = _GROUPS[group](
            **{k.removeprefix(start): v for k, v in values.items() if k.startswith(start)}
        )
    rect = _record_rect(record)
    assert rect is not None
    obj = _CLASSES[type_name](rect=rect, tail=record.tail, extra=tuple(extra), **arguments)
    assert isinstance(obj, ScreenObject)  # Each class of _CLASSES is one.
    return obj


def screen_to_record(
    screen: Screen,
    *,
    tags: Mapping[str, int] | None = None,
    fonts: Mapping[Font, int] | None = None,
    template: ScreenRecord | None = None,
) -> ScreenRecord:
    """Return the record of *screen*.

    *tags* maps the name of each tag to its number. *fonts* maps each font to its number in the
    font list, as `add_fonts` returns it. A `head` or `settings` of the screen that is None is
    taken from *template*, such as a screen of the base project.

    Raises:
        ValueError: A tag or a font is not in the maps, a value does not fit, or the screen
            needs a template. The message names the object or the screen, and the field.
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
    maps = Maps(tags or {}, fonts or {})
    _names(maps.tags, "tag")
    _names(maps.fonts, "font")
    objects = tuple(
        obj.record if isinstance(obj, RawObject) else _object_record(obj, maps)
        for obj in screen.objects
    )
    return ScreenRecord(head, screen.number, screen.title, screen.note, settings, objects)


def screen_from_record(
    record: ScreenRecord,
    *,
    tags: Mapping[str, int] | None = None,
    fonts: Mapping[Font, int] | None = None,
) -> Screen:
    """Return the screen of *record*.

    A tag or font number that the maps do not have stays in the `extra` of its object.
    """
    names = (_names(tags or {}, "tag"), _names(fonts or {}, "font"))
    return Screen(
        record.number,
        record.title,
        tuple(_object(obj, names) for obj in record.objects),
        head=record.head,
        settings=record.settings,
        note=record.note,
    )
