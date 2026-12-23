"""Collect what a `panel` block says about its screens: the errors and the warnings."""

from __future__ import annotations

import warnings
from collections.abc import Callable
from typing import Any, NamedTuple

from pycmore.ea9._layout import LayoutError, LayoutWarning


class Report(NamedTuple):
    """What a call said. Each warning starts with its file and line, as Python prints it."""

    errors: tuple[str, ...]
    warnings: tuple[str, ...]


def report(fill: Callable[[], Any]) -> Report:
    """Call *fill*, which has a `panel` block, and return what it says."""
    errors: tuple[str, ...] = ()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            fill()
        except LayoutError as error:
            errors = error.problems
    assert all(found.category is LayoutWarning for found in caught), caught
    return Report(errors, tuple(f"{w.filename}:{w.lineno}: {w.message}" for w in caught))
