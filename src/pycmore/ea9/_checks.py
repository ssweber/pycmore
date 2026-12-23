"""Check the tags that an object names, before C-more sees the file.

`write_ea9` calls these for every object. A function that adds an object calls them for the tags that
it knows, which are those of ``panel(tags=...)`` and those that the caller passed as a `Tag`. So the
caller gets the problem together with the problems of the layout.
"""

from __future__ import annotations

import operator
from collections.abc import Callable, Iterator, Mapping
from dataclasses import replace
from functools import partial
from typing import Any

from ..tags import Tag, TagDataType
from ._object import StyledObject, get_field
from ._schema import WHOLE_NUMBERS, Condition
from ._values import shown


def written(obj: StyledObject, path: str) -> str:
    """Return the words of the caller for the field at *path*, if they differ, or *path*."""
    if argument := obj.ARGUMENTS.get(path.partition("[")[0]):
        return argument
    group, _, last = path.partition(".")
    if group != "visibility" or not (obj.visibility.bit or obj.visibility.from_when):
        return path
    return "visible" if last == "tag" else f"visible.{last}"


def names_tag(field: str, tag: str) -> str:
    """Return the start of the problem that *field*, in the words of the caller, names *tag*."""
    return f"{field} {'has' if field in ('tags', 'values', 'recipes') else 'is'} {tag!r}"


def needed_tag_problems(obj: StyledObject) -> Iterator[str]:
    """Yield a problem for each tag that *obj* needs and does not have."""
    for path, switch, types in obj.missing_tags():
        why = "" if switch is None else f"{switch} is {shown(get_field(obj, switch))}, and "
        yield f"{why}{path} is None. {types.choose}"


def unknown_tag_problems(
    obj: StyledObject, tags: Mapping[str, Tag], said: Callable[[str], str] | None = None
) -> Iterator[str]:
    """Yield a problem for each field of *obj* whose tag is not in *tags*, the tags of the project.

    *said* is that of `type_problems`.
    """
    said = said or partial(written, obj)
    for path, name, _ in obj.used_tags():
        if name not in tags:
            yield f"{names_tag(said(path), name)}. There is no tag with that name in tags."


def type_problems(
    obj: StyledObject, tags: Mapping[str, Tag], said: Callable[[str], str] | None = None
) -> Iterator[str]:
    """Yield a problem for each field of *obj* whose tag has a wrong data type.

    *said* returns the words of the caller for the path of a field. Without it, `written` does.
    """
    said = said or partial(written, obj)
    for path, name, types in obj.used_tags():
        tag = tags.get(name)
        if tag is not None and tag.data_type not in types.types:
            what = names_tag(said(path), name)
            yield f"{what}, a tag of the type {tag.data_type}. {types.choose}"


_COMPARE: dict[Condition, Callable[[float, float], bool]] = {
    Condition.EQUAL: operator.eq,
    Condition.NOT_EQUAL: operator.ne,
    Condition.LESS: operator.lt,
    Condition.GREATER: operator.gt,
    Condition.LESS_OR_EQUAL: operator.le,
    Condition.GREATER_OR_EQUAL: operator.ge,
}


def _comparisons(obj: StyledObject, tags: Mapping[str, Tag]) -> Iterator[tuple[str, Any, Tag]]:
    """Yield the name, the group and the tag of each comparison of *obj* that is on.

    A comparison is a group with `tag`, `condition` and `value`, such as `visibility`.
    """
    for name in obj.groups():
        group = getattr(obj, name)
        if not all(hasattr(group, item) for item in ("enabled", "tag", "condition", "value")):
            continue
        tag = tags.get(group.tag or "")
        if group.enabled and tag is not None:
            yield name, group, tag


def _bit_value(group: Any) -> int | None:
    """Return the one value of a bit, 0 or 1, for which the comparison of *group* is true, or None."""
    compare = _COMPARE[Condition.EQUAL if group.condition is None else group.condition]
    value = 1 if group.value is None else group.value
    found = [bit for bit in (0, 1) if compare(bit, value)]
    return found[0] if len(found) == 1 else None


def comparison_problems(
    obj: StyledObject, tags: Mapping[str, Tag], said: Callable[[str], str] | None = None
) -> Iterator[str]:
    """Yield a problem for each comparison of *obj* that its tag does not allow.

    Such a comparison is the same for every value of the tag, or C-more ignores it. *said* is that of
    `type_problems`.
    """
    said = said or partial(written, obj)
    for name, group, tag in _comparisons(obj, tags):
        if (
            tag.data_type == TagDataType.DISCRETE
            and group.condition not in (None, Condition.EQUAL)
            and not getattr(group, "from_when", False)
            and (bit := _bit_value(group)) is not None
        ):
            yield (
                f"{said(f'{name}.condition')} is {Condition(group.condition).name}. The tag "
                f"{group.tag!r} is of the type {tag.data_type}, and C-more compares such a tag only "
                f"with ON or OFF. Set {said(f'{name}.condition')} to Condition.EQUAL and "
                f"{said(f'{name}.value')} to {bit}."
            )
            continue
        value, known = group.value, shown(group.value)
        if value is None and tag.data_type == TagDataType.DISCRETE:
            value, known = 1, "None, and C-more then uses 1"
        if value is None or tag.data_type not in WHOLE_NUMBERS:
            continue
        what = f"{said(f'{name}.value')} is {known}. The tag {group.tag!r} is of the type"
        if value != int(value):
            yield f"{what} {tag.data_type}, which holds whole numbers. Pass a whole number."
            continue
        low, high = WHOLE_NUMBERS[tag.data_type]
        sometimes, always = {
            Condition.EQUAL: (low <= value <= high, False),
            Condition.NOT_EQUAL: (True, not low <= value <= high),
            Condition.LESS: (value > low, value > high),
            Condition.GREATER: (value < high, value < low),
            Condition.LESS_OR_EQUAL: (value >= low, value >= high),
            Condition.GREATER_OR_EQUAL: (value <= high, value <= low),
        }[Condition.EQUAL if group.condition is None else group.condition]
        if always or not sometimes:
            yield (
                f"{what} {tag.data_type}, which holds {low} to {high}. So the comparison is "
                f"{'always' if always else 'never'} true. Change the value or the comparison."
            )


def with_bit_values(obj: StyledObject, tags: Mapping[str, Tag]) -> StyledObject:
    """Return *obj* with each comparison of `when` with a Discrete tag as equal to 0 or 1."""
    changes = {}
    for name, group, tag in _comparisons(obj, tags):
        if (
            tag.data_type == TagDataType.DISCRETE
            and getattr(group, "from_when", False)
            and (bit := _bit_value(group)) is not None
        ):
            changes[name] = replace(group, condition=Condition.EQUAL, value=bit)
    return replace(obj, **changes)
