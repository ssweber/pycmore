"""Call one function, such as `button`, on a screen, and return what it added or what pycmore said."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from pycmore.ea9._blocks import LayoutError
from pycmore.ea9._panels import PANEL_7IN
from pycmore.ea9.build import panel, screen
from pycmore.ea9.themes import CLASSIC, Theme

from .ea9_reports import report


def added(fill: Callable[[], None], theme: Theme = CLASSIC) -> Any:
    """Return the object that *fill* adds to a screen. *fill* must add exactly one."""
    with panel(PANEL_7IN, theme) as hmi, screen(1, "Test", title_bar=False):
        fill()
    (_, obj) = hmi.screens[0].objects
    return obj


def warning(fill: Callable[[], None]) -> str:
    """Return the only warning about the object that *fill* adds. There must be no error."""
    errors, (found,) = report(lambda: added(fill))
    assert errors == (), errors
    return found


def problem(fill: Callable[[], None]) -> str:
    """Return the only error about the object that *fill* adds."""
    with pytest.raises(LayoutError) as caught:
        added(fill)
    (found,) = caught.value.problems
    return found
