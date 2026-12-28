"""The size that ``font="grow"`` finds, after the layout has placed the objects.

`with_grown_fonts` gets the objects in their final rectangles, as they are with the fonts of the theme. It changes only
fonts, so the layout does not run again. A font fits if `pycmore.ea9.build` then says nothing about an object that it
does not also say with the font of the theme. So the check of ``"grow"`` is the one that warns the user.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from typing import Any, NamedTuple

from ._calls import Make, _styled, with_set
from ._fonts import Font, larger_fonts
from ._layout import Leaf, Placed
from ._micro import visible_font
from ._object import get_field
from ._rect import NO_PLACE, Rect


class Said(NamedTuple):
    """What `panel` says about an object in its rectangle. `cut` says whether a text or a number does not fit."""

    texts: frozenset[str]
    cut: bool


Check = Callable[[Leaf, Rect], Said]


def with_grown_fonts(placed: Sequence[Placed], check: Check) -> tuple[Placed, ...]:
    """Return *placed* with the largest font that fits in each object with `Make.growing`.

    The objects of one block that have the same font of the theme get the same size.
    """
    found = list(placed)
    groups: dict[tuple[int, str], list[tuple[int, tuple[str, ...]]]] = {}
    for n, item in enumerate(placed):
        make = item.node.make if isinstance(item.node, Leaf) else None
        if not isinstance(make, Make) or make.obj is None or not make.growing:
            continue
        if item.rect == NO_PLACE:
            continue
        for name, paths in make.growing.paths.items():
            # A font that `advise_smaller` tries is set after the call.
            paths = tuple(path for path in paths if get_field(make.obj, path) is None)
            if paths:
                key = id(make.growing.block or make), name
                groups.setdefault(key, []).append((n, paths))
    for (_, name), members in groups.items():
        found = _grown(found, name, members, check)
    return tuple(found)


def _grown(
    placed: list[Placed], name: str, members: list[tuple[int, tuple[str, ...]]], check: Check
) -> list[Placed]:
    """Return *placed* with the largest font in *members*, which are positions and the settings to change.

    *name* is the field of the theme that has their font.
    """

    def said(item: Placed) -> Said:
        assert isinstance(item.node, Leaf)
        return check(item.node, item.rect)

    before = {}
    for n, _ in members:
        before[n] = said(placed[n])
        if before[n].cut:
            return placed
    first: Any = placed[members[0][0]].node
    for font in larger_fonts(getattr(first.make.theme, name)):
        tried = {}
        for n, paths in members:
            item = replace(placed[n], node=_with_font(placed[n].node, paths, font))
            now = said(item)
            if now.cut or not now.texts <= before[n].texts:
                # This object probably stops the next size too, so it comes first.
                members.sort(key=lambda member, stop=n: member[0] != stop)
                break
            tried[n] = item
        else:
            return [tried.get(n, item) for n, item in enumerate(placed)]
    return placed


def _with_font(leaf: Any, paths: tuple[str, ...], font: Font) -> Leaf:
    """Return *leaf* with *font* at *paths*, or on a C-more Micro with the font that shows there instead."""
    make = leaf.make
    styled = _styled(make.obj, make.theme, make.role)
    fields = {}
    for path in paths:
        shown = visible_font(type(styled), path, font) if styled.micro else font
        old = get_field(styled, path)
        fields[path] = (shown,) * len(old) if isinstance(old, tuple) else shown
    return with_set(leaf, fields)
