"""Turn a `Screen` into a `ScreenRecord` and back.

The role of an object is not a setting of the editor. The writer keeps it in the description
of the object, as a last line such as `[pycmore role=fault]`. The line also lists the fields
that the object sets itself and that the role would style. The reader removes the line.

The reader returns None for a styled field that is not in that list and has the value of the
theme. Read a screen with the theme that wrote it. With another theme, the reader returns the
numbers of the file, so writing the screen again does not change its colors.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from typing import Any

from ._fonts import Font
from ._records import ObjectRecord, Property, ScreenRecord
from ._schema import SCHEMA, UNKNOWN, FontRef, Maps, Prop, TagRef
from .objects import (
    _CLASSES,
    _DESCRIPTION,
    _GROUPS,
    RawObject,
    Screen,
    ScreenObject,
    _get,
    _groups,
    _is_readable,
    _is_set,
    _marker,
    _record_rect,
    _ScreenObject,
)
from .themes import PLANT_LIGHT, Theme


def _styled(type_name: str, role: str | None, label_shown: bool, theme: Theme) -> dict[str, Any]:
    """Return the value that *theme* gives each field that the role styles."""
    if role is None:
        return {}
    colors = getattr(theme, role)
    if type_name == "StaticText":
        font = {"title": theme.title_font, "page": theme.note_font, "label": theme.label_font}
        return {
            "frame": 0,
            "content.text_color": colors.text,
            "content.back_color": colors.back,
            "content.font": font[role],
        }
    result: dict[str, Any] = {"frame": theme.frame}
    if type_name == "NumericEntry":
        result["value.text_color"] = colors.text
        result["value.back_color"] = colors.back
        result["value.font"] = theme.value_font
    else:
        # A lamp and a toggle button for `run` are gray while off. The other buttons are
        # almost always off, so both states get the colors of the role.
        off = theme.off if type_name == "IndicatorLight" or role == "run" else colors
        for state, pair in (("on", colors), ("off", off)):
            result[f"{state}.text_color"] = pair.text
            result[f"{state}.back_color"] = pair.back
            result[f"{state}.font"] = theme.button_font
    if label_shown:
        result["label.text_color"] = theme.label.text
        result["label.back_color"] = theme.label.back
        result["label.font"] = theme.label_font
    return result


def _object_styled(obj: _ScreenObject, theme: Theme) -> dict[str, Any]:
    label = getattr(obj, "label", None)
    shown = label is not None and label.shown
    return _styled(type(obj).__name__, obj.role, shown, theme)


def screen_fonts(screen: Screen, theme: Theme = PLANT_LIGHT) -> tuple[Font, ...]:
    """Return the fonts that `screen_to_record` needs a number for, each one time.

    The fonts of a `RawObject` are numbers already, so they are not in the result.
    """
    result: dict[Font, None] = {}
    for obj in screen.objects:
        if isinstance(obj, RawObject):
            continue
        styled = _object_styled(obj, theme)
        for prop in SCHEMA[type(obj).__name__]:
            if isinstance(prop.rule, FontRef):
                font = _get(obj, prop.path)
                if font is None and prop.id not in {item.id for item in obj.extra}:
                    font = styled.get(prop.path)
                if font is not None:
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


def _object_record(obj: _ScreenObject, theme: Theme, maps: Maps) -> ObjectRecord:
    type_name = type(obj).__name__
    owner = f"{type_name} {obj.name!r}"
    styled = _object_styled(obj, theme)
    props = SCHEMA[type_name]
    counts = Counter(item.id for item in obj.extra)
    for prop in props:
        if isinstance(prop.rule, TagRef | FontRef) and counts[prop.id] == 1:
            stored = next(item.value for item in obj.extra if item.id == prop.id)
            if stored in _numbers(maps, prop).values():
                raise ValueError(
                    f"{owner}: extra is {prop.id:#06x}. Set the field {prop.path} instead."
                )
    own = []
    written = []
    for prop in props:
        value = _get(obj, prop.path)
        if prop.path in styled:
            if value is not None:
                own.append(prop.path)
            elif not counts[prop.id]:
                value = styled[prop.path]
        if prop.id == _DESCRIPTION and obj.role is not None:
            mark = f"[pycmore role={obj.role}" + (f" own={','.join(own)}" if own else "") + "]"
            value = mark if value is None else f"{value}\n{mark}"
            if problem := prop.rule.check(value):
                raise ValueError(
                    f"{owner}: description and the {len(mark)} characters that keep the role do "
                    f"not fit. {problem}"
                )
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


def _object(record: ObjectRecord, theme: Theme, names: tuple[dict, dict]) -> ScreenObject:
    if not _is_readable(record):
        return RawObject(record)
    type_name = record.type_name
    props = SCHEMA[type_name]
    by_id = {prop.id: prop for prop in props}
    counts = Counter(item.id for item in record.properties)
    values: dict[str, Any] = {prop.path: None for prop in props}
    extra = []
    role, own = None, frozenset()
    for item in record.properties:
        prop = by_id.get(item.id)
        value = UNKNOWN
        if prop is not None and counts[item.id] == 1:
            if isinstance(prop.rule, TagRef | FontRef):
                value = names[isinstance(prop.rule, FontRef)].get(item.value, UNKNOWN)
            elif item.id == _DESCRIPTION:
                text, role, own = _marker(type_name, item.value)
                if role is not None:
                    value = text or None
                    if value is not None and prop.rule.check(value):
                        value, role = UNKNOWN, None
                elif item.value:
                    value = prop.rule.decode(item.value)
            else:
                value = prop.rule.decode(item.value)
        if value is UNKNOWN:
            extra.append(item)
        else:
            assert prop is not None
            values[prop.path] = value

    styled = _styled(type_name, role, bool(values.get("label.shown")), theme)
    for path, themed in styled.items():
        if path not in own and values[path] == themed:
            values[path] = None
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
    obj = _CLASSES[type_name](
        rect=rect, role=role, tail=record.tail, extra=tuple(extra), **arguments
    )
    assert isinstance(obj, ScreenObject)  # Each class of _CLASSES is one.
    return obj


def screen_to_record(
    screen: Screen,
    *,
    tags: Mapping[str, int] | None = None,
    fonts: Mapping[Font, int] | None = None,
    theme: Theme = PLANT_LIGHT,
) -> ScreenRecord:
    """Return the record of *screen*.

    *tags* maps the name of each tag to its number. *fonts* maps each font to its number in the
    font list, as `add_fonts` returns it.

    Raises:
        ValueError: A tag or a font is not in the maps, or a value does not fit. The message
            names the object and the field.
    """
    maps = Maps(tags or {}, fonts or {})
    _names(maps.tags, "tag")
    _names(maps.fonts, "font")
    objects = tuple(
        obj.record if isinstance(obj, RawObject) else _object_record(obj, theme, maps)
        for obj in screen.objects
    )
    return ScreenRecord(
        screen.head, screen.number, screen.title, screen.note, screen.settings, objects
    )


def screen_from_record(
    record: ScreenRecord,
    *,
    tags: Mapping[str, int] | None = None,
    fonts: Mapping[Font, int] | None = None,
    theme: Theme = PLANT_LIGHT,
) -> Screen:
    """Return the screen of *record*.

    A tag or font number that the maps do not have stays in the `extra` of its object.
    """
    names = (_names(tags or {}, "tag"), _names(fonts or {}, "font"))
    return Screen(
        record.number,
        record.title,
        tuple(_object(obj, theme, names) for obj in record.objects),
        head=record.head,
        settings=record.settings,
        note=record.note,
    )
