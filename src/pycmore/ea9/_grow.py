"""The size that ``font="grow"`` finds, after the layout has placed the objects.

`with_grown_fonts` gets the objects in their final rectangles, as they are with the fonts of the theme. It changes only
fonts, so the layout does not run again. A font fits if `pycmore.ea9.build` then says nothing about an object that it
does not also say with the font of the theme. So the check that warns the user also decides the size.

Three limits are only for ``"grow"``, and no warning mentions them:

- A larger text leaves `StyledObject.grow_margin` pixels free inside each edge of its room.
- If the panel knows only the name of a tag, the number fits for each data type for which it fits with the font of the
  theme. So `write_ea9` accepts the object as it does without ``"grow"``.
- A line for a text from a tag has room for `StyledObject.longest_word`. pycmore does not know the words, and C-more
  breaks a word that is longer than the line.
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
from ._rect import NO_PLACE


class Said(NamedTuple):
    """What `panel` says about an object in its rectangle.

    `texts` are its warnings and errors, and `cut` says whether a text or a number does not fit. `tight` has a sentence
    for each text that leaves no margin, also for one that does not grow, such as a label. `types` are the data types
    of an unknown tag for which the number fits, or "" for an object without such a tag. `word` is
    `StyledObject.longest_word`. If `cut` is True, the last three are empty.
    """

    texts: frozenset[str]
    cut: bool
    tight: frozenset[str] = frozenset()
    types: frozenset[str] = frozenset()
    word: int = 0

    def fits(self, before: Said) -> bool:
        """Return whether every text and number fits as well as in *before*. A warning can still differ."""
        if self.cut or self.word < before.word:
            return False
        return self.tight <= before.tight and self.types >= before.types


# Gets an object, its rectangle, and ``grown=True`` if its font is larger than that of the theme.
Check = Callable[..., Said]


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

    *name* is the field of the theme that has their font. A member that would get another warning at the size that fits
    all of them does not hold the others back. Such members find a size of their own.
    """
    before = {n: check(placed[n].node, placed[n].rect, grown=False) for n, _ in members}
    if any(each.cut for each in before.values()):
        return placed
    first: Any = placed[members[0][0]].node
    for font in larger_fonts(getattr(first.make.theme, name)):
        tried, warned = {}, set()
        for n, paths in members:
            tried[n] = replace(placed[n], node=_with_font(placed[n].node, paths, font))
            if tried[n].node is placed[n].node:
                continue
            now = check(tried[n].node, tried[n].rect, grown=True)
            if not now.fits(before[n]):
                # This object probably stops the next size too, so it comes first.
                members.sort(key=lambda member, stop=n: member[0] != stop)
                break
            if not now.texts <= before[n].texts:
                warned.add(n)
        else:
            if not warned:
                return [tried.get(n, item) for n, item in enumerate(placed)]
            if len(warned) < len(members):
                for apart in (True, False):
                    part = [member for member in members if (member[0] in warned) is apart]
                    placed = _grown(placed, name, part, check)
                return placed
    return placed


def _with_font(leaf: Any, paths: tuple[str, ...], font: Font) -> Leaf:
    """Return *leaf* with *font* at *paths*, or on a C-more Micro with the font that shows there instead.

    Return *leaf* itself if it already has that font. Several sizes of *font* can show in one KOYO font.
    """
    make = leaf.make
    styled = _styled(make.obj, make.theme, make.role)
    fields = {}
    for path in paths:
        shown = visible_font(type(styled), path, font) if styled.micro else font
        old = get_field(styled, path)
        fields[path] = (shown,) * len(old) if isinstance(old, tuple) else shown
    same = all(get_field(styled, path) == value for path, value in fields.items())
    return leaf if same else with_set(leaf, fields)
