"""Collect what a `panel` block says about its screens: the errors and the warnings."""

from __future__ import annotations

import re
import warnings
from collections.abc import Callable, Iterable
from dataclasses import replace
from typing import Any, NamedTuple
from unittest import mock

from pycmore.ea9 import _blocks
from pycmore.ea9._blocks import LayoutError, LayoutWarning
from pycmore.ea9._layout import merged
from pycmore.ea9._object import StyledObject
from pycmore.ea9._panels import PanelSize
from pycmore.ea9.objects import Screen, StaticText
from pycmore.ea9.svg import to_svg

CUT = re.compile(
    "C-more (breaks the|cuts off the|has no room for|leaves out a part of|shows only the icons|"
    "shows an empty box)"
)
"""The start of each warning that C-more does not show a text whole."""


class Report(NamedTuple):
    """What a call said. Each warning starts with its file and line, as Python prints it."""

    errors: tuple[str, ...]
    warnings: tuple[str, ...]


def cut_texts(screens: Iterable[Screen], size: PanelSize, warned: Iterable[str]) -> dict[str, str]:
    """Return the warnings about texts by the call that added the object.

    Check for each object that the preview has a red mark if there is such a warning, and none if there is
    not. That must be so in the picture of each state.
    """
    cut = [text for text in warned if CUT.search(text)]
    found: dict[str, str] = {}
    named: set[str] = set()
    for screen in screens:
        for obj in screen.objects:
            assert isinstance(obj, StyledObject)
            call = obj.added_by or "the screen itself"
            alone = replace(screen, objects=(obj,))
            red = {"#ff0000" in to_svg(alone, size, state=state) for state in ("off", "on")}
            # A warning names the object and its size. A group is a rectangle and a label, and the user does
            # not know the size of the label.
            of = f" is {obj.rect.width} x {obj.rect.height} pixels. "
            if grouped := call.startswith("group "):
                of = " has too little room for its label. "
            words = f"Screen {screen.number} ", call.rpartition(" at ")[0]
            said = [
                text
                for text in cut
                if all(word in text for word in words)
                and (of in text or " has characters that its font does not have. " in text)
            ]
            if grouped and not isinstance(obj, StaticText):
                said = []
            assert red == {bool(said)}, (call, said)
            found.update((call, text) for text in said)
            named.update(said)
    assert set(cut) == named, "A warning is about no object."
    return found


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


def report_each(fill: Callable[[], Any]) -> Report:
    """Do the same as `report`, but do not merge the warnings of one line of code."""

    def alone(warned: list[Any]) -> list[Any]:
        return [each for one in warned for each in merged([one])]

    with mock.patch.object(_blocks, "merged", alone):
        return report(fill)
