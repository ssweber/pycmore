"""Check and show the values that a caller passes, for error messages."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from enum import Enum, IntEnum
from typing import Any

from .. import _common
from .._common import character_problem, word_list
from ..tags import Tag

__all__ = [
    "character_problem",
    "cut",
    "first_text",
    "is_whole",
    "plain",
    "plain_keys",
    "shown",
    "word_list",
]


def shown(value: object) -> str:
    """Return *value* as a caller writes it, such as `'toggle'` for `ButtonAction.TOGGLE`.

    A `Tag` is shown by its name, and a frame by the name of `FrameName`.
    """
    if isinstance(value, IntEnum):
        return getattr(value, "written", repr(value.name.lower()))
    if isinstance(value, Enum):
        return f"{type(value).__name__}.{value.name}"
    if isinstance(value, tuple) and any(isinstance(item, Enum | Tag) for item in value):
        return f"({', '.join(map(shown, value))}{',' if len(value) == 1 else ''})"
    if isinstance(value, Mapping) and any(isinstance(key, Enum | Tag) for key in value):
        return f"{{{', '.join(f'{shown(key)}: {shown(item)}' for key, item in value.items())}}}"
    # Its other fields would hide the mistake, because an error shows only the start of a long value.
    return _common.shown(value.tag_name if isinstance(value, Tag) else value)


def first_text(value: Any) -> str:
    """Return the text of a field in the first language, or "" if it has none."""
    return (value[0] if isinstance(value, tuple) else value) or ""


def cut(text: str, most: int = 40) -> str:
    """Return *text*, or only its first *most* characters if it would fill an error message."""
    return text if len(text) <= most else text[:most] + "..."


def plain(value: Any) -> Any:
    """Return the `int` of a member of an `IntEnum`, and any other *value* as it is.

    An author can write the steps of a PLC program or the screens of a panel as an `IntEnum`. Call this for an
    argument with such a number before you check it. True stays True, so the check still refuses it.
    """
    return int(value) if isinstance(value, int) and not isinstance(value, bool) else value


def plain_keys(value: Any) -> Any:
    """Return the mapping *value* with `plain` keys, and any other *value* as it is."""
    if isinstance(value, Mapping):
        return {plain(key): item for key, item in value.items()}
    return value


def is_whole(value: object, least: int) -> bool:
    return type(value) is int and value >= least


def some_of(names: Sequence[str]) -> str:
    """Return the first three of *names* as a list for a sentence, and how many more there are."""
    return word_list([*names[:3], *([f"{len(names) - 3} more"] if len(names) > 3 else [])])


def joined(pairs: Iterable[tuple[int, int]]) -> list[list[int]]:
    """Return the numbers of *pairs* in groups. Two numbers of one pair are in one group."""
    groups: list[set[int]] = []
    for pair in pairs:
        touched = [group for group in groups if group & set(pair)]
        groups = [group for group in groups if group not in touched]
        groups.append(set(pair).union(*touched))
    return sorted(sorted(group) for group in groups)
