"""Check and show the values that a caller passes, for error messages."""

from __future__ import annotations

import re

_SURROGATE = re.compile("[\ud800-\udfff]")


def shown(value: object) -> str:
    """Return `repr` of *value*, or words for a number too long for Python to turn into text."""
    try:
        return repr(value)
    except ValueError:
        return "a number with too many digits to show"


def surrogate_problem(text: str) -> str | None:
    """Return why *text* cannot be written if it has half of a surrogate pair, or None."""
    found = _SURROGATE.search(text)
    if found is None:
        return None
    return f"It has half of a surrogate pair (U+{ord(found[0]):04X}), which is not a character."
