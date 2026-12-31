"""Collect what a `Panel` block says about its screens: the errors and the warnings."""

from __future__ import annotations

import itertools
import re
import warnings
from collections.abc import Callable, Generator, Iterable
from contextlib import contextmanager
from dataclasses import replace
from typing import Any, NamedTuple, cast
from unittest import mock

import pytest

from pycmore.ea9 import _blocks
from pycmore.ea9._blocks import LayoutError, LayoutWarning
from pycmore.ea9._object import StyledObject
from pycmore.ea9._panels import PanelSize
from pycmore.ea9._warned import NAME, OTHERS, merged
from pycmore.ea9.objects import Screen, StaticText
from pycmore.ea9.svg import to_svg

SAME_TAG = "Fine if you want that. Otherwise correct the tag of one."
"""The end of each warning about objects that write the same tag. `tests/test_ea9_same_tag.py` tests them."""
WAY = "Do something"
"""The advice in the flaws that `cut_texts` compares."""
CUT = re.compile(
    "C-more (breaks the|cuts off the|has no room for|may show nothing of|leaves out a part of|shows only the icons|"
    "shows an empty box)"
)
"""The start of each warning that C-more does not show a text whole."""


class Report(NamedTuple):
    """What a call said. Each warning starts with its file and line."""

    errors: tuple[str, ...]
    warnings: tuple[str, ...]


def cut_texts(screens: Iterable[Screen], size: PanelSize, warned: Iterable[str]) -> dict[str, str]:
    """Return the warnings about texts by the call that added the object.

    Check for each object that the preview has a red mark if there is such a warning, and none if there is
    not. That must be so in the picture of each state. Objects that share a `whole` have one warning, with the
    size of the whole. Each of them has the mark if it has a flaw of its own, and the warning says that flaw.
    """
    cut = [text for text in warned if CUT.search(text)]
    found: dict[str, str] = {}
    named: set[str] = set()
    for screen in screens:
        for _, same in itertools.groupby(
            screen.objects, lambda obj: getattr(obj, "whole", None) or id(obj)
        ):
            parts = tuple(same)
            obj = parts[0]
            assert isinstance(obj, StyledObject)
            call = obj.added_by or "the screen itself"
            red = [
                {
                    "#ff0000" in to_svg(replace(screen, objects=(part,)), size, state=state)
                    for state in ("off", "on")
                }
                for part in parts
            ]
            # A warning names the object and its size. A group is a rectangle and a label, and the user does
            # not know the size of the label.
            rect = obj.whole.rect if obj.whole else obj.rect
            of = f" is {rect.width} x {rect.height} pixels. "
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
            if obj.whole is None:
                assert red == [{bool(said)}], (call, said)
            else:
                kept = [part for part in parts if isinstance(part, StyledObject)]
                flaws = [part.text_flaws(micro=size.micro, way=WAY) for part in kept]
                assert red == [{bool(each)} for each in flaws], (call, flaws)
                own = [flaw.removesuffix(f" {WAY}.") for each in flaws for _, flaw in each]
                missing = [flaw for flaw in own if not any(flaw in text for text in said)]
                assert bool(said) == bool(own) and not missing, (call, said, missing)
            found.update((call, text) for text in said)
            named.update(said)
    assert set(cut) == named, "A warning is about no object."
    return found


def whole_texts(caught: Iterable[warnings.WarningMessage]) -> list[str]:
    """Return the whole texts of each `LayoutWarning` in *caught*, and the text of each other warning."""
    return [
        text
        for each in caught
        for text in (
            each.message.texts if isinstance(each.message, LayoutWarning) else (str(each.message),)
        )
    ]


@contextmanager
def warns(match: str) -> Generator[pytest.WarningsRecorder]:
    """Do what `pytest.warns` does for a `LayoutWarning`, but look for *match* in the whole texts."""
    with pytest.warns(LayoutWarning) as caught:
        yield caught
    assert any(re.search(match, text) for text in whole_texts(caught)), (match, whole_texts(caught))


def report(fill: Callable[[], Any]) -> Report:
    """Call *fill*, which has a `Panel` block, and return what it says.

    Leave out the warnings about objects that write the same tag, because most tests have one tag for all.
    """
    errors: tuple[str, ...] = ()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            fill()
        except LayoutError as error:
            errors = error.problems
    assert all(found.category is LayoutWarning for found in caught), caught
    # The short lines have a name in each place for one.
    assert not any(place in str(found.message) for found in caught for place in (NAME, OTHERS))
    said = [each for w in caught for each in cast(LayoutWarning, w.message)._found]
    said = [each for each in said if not each[1].endswith(SAME_TAG)]
    return Report(errors, tuple(f"{source.file}:{source.line}: {text}" for source, text in said))


def report_each(fill: Callable[[], Any]) -> Report:
    """Do the same as `report`, but do not merge the warnings of one line of code."""

    def alone(warned: list[Any]) -> list[Any]:
        return [each for one in warned for each in merged([one])]

    with mock.patch.object(_blocks, "merged", alone):
        return report(fill)
