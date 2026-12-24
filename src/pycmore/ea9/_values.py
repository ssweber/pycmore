"""Check and show the values that a caller passes, for error messages."""

from __future__ import annotations

import re
from collections.abc import Mapping
from enum import Enum, IntEnum

from .. import _common
from ..tags import Tag

__all__ = ["character_problem", "is_whole", "shown"]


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


# The ASCII control characters and halves of surrogate pairs. A tab, a line feed and a carriage
# return are allowed.
_UNWRITABLE = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]")


def character_problem(text: str) -> str | None:
    """Return why *text* cannot be written because of one of its characters, or None."""
    found = _UNWRITABLE.search(text)
    if found is None:
        return None
    code = ord(found[0])
    if code >= 0xD800:
        return f"It has half of a surrogate pair (U+{code:04X}), which is not a character."
    return f"It has a control character (U+{code:04X}). Remove it."


def is_whole(value: object, least: int) -> bool:
    return type(value) is int and value >= least
