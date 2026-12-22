"""Check and show the values that a caller passes, for error messages."""

from __future__ import annotations

import re
from enum import Enum

from .. import _common

__all__ = ["character_problem", "shown"]


def shown(value: object) -> str:
    """Return *value* as a caller writes it, such as `ButtonAction.TOGGLE` for a member of an enum."""
    if isinstance(value, Enum):
        return f"{type(value).__name__}.{value.name}"
    if isinstance(value, tuple) and any(isinstance(item, Enum) for item in value):
        return f"({', '.join(map(shown, value))}{',' if len(value) == 1 else ''})"
    return _common.shown(value)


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
