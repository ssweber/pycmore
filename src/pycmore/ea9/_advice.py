"""What helps if a row, a column or a grid needs more height than it has, and ``grow=1`` alone does not help.

`advise_smaller` makes each change in the tree of the screen and builds the screen again. It gives an advice only if
the objects then fit and nothing else is wrong.
"""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import replace
from functools import partial
from itertools import chain
from typing import Any

from . import _blocks
from ._calls import KINDS, Make, _fault, _styled, inside_of
from ._draw import frame_growth
from ._fonts import Font, font_code
from ._layout import (
    Box,
    Layout,
    Leaf,
    Node,
    Warned,
    _Call,
    _call,
    _objects_in,
    _tracks,
)
from ._object import with_fields
from ._sizes import TOUCH
from ._values import word_list
from .kinds.numbers import _Number

_Change = Callable[[Box], Box]


def advise_smaller(
    layouts: Sequence[Layout],
    warned: Iterable[Warned],
    more: Callable[[Mapping[object, Any]], Collection[str]],
) -> list[Warned]:
    """Return *warned*, the warnings about *layouts*, with one advice for each container that is not high enough.

    *more* is that of `advise_grow`. A container that already has the advice to pass ``grow=1`` gets no other one. A
    screen gets one advice at most, because two of them could work alone and not together.
    """
    warned = list(warned)
    advised = {each.screen for each in warned if "Or pass grow=1 to " in each.text}
    found: dict[frozenset[_Call], str] = {}
    result = []
    for each in warned:
        full = each.full
        if isinstance(full, Box) and "pixels of height" in each.text:
            calls = frozenset(map(_call, _objects_in(full)))
            screens = {
                layout.number for layout in layouts if calls & set(map(_call, layout.leaves))
            }
            if calls not in found and not screens & advised:
                found[calls] = _advice(full, layouts, more)
                if found[calls]:
                    advised |= screens
            each = each._replace(text=each.text + found.get(calls, ""))
        result.append(each)
    return result


def _advice(
    full: Box,
    layouts: Sequence[Layout],
    more: Callable[[Mapping[object, Any]], Collection[str]],
) -> str:
    """Return a sentence with the first change of *full* that helps, or "" if none does."""
    leaves, result = _objects_in(full), partial(_result, full, layouts, more)
    changes = chain(_headings(full), _lower_heights(leaves, result), _fonts(leaves))
    for text, calls, change in changes:
        if result(calls, change) == "":
            return f" Or {text}, and they fit."
    return ""


def _result(
    full: Box,
    layouts: Sequence[Layout],
    more: Callable[[Mapping[object, Any]], Collection[str]],
    calls: frozenset[_Call],
    change: _Change,
) -> str:
    """Return "" if everything fits after *change* of the objects of *calls*, "full" if there is still too little
    room, or "wrong" if something else is wrong.
    """
    screens = {}
    for layout in layouts:
        if calls.isdisjoint(map(_call, layout.leaves)):
            continue
        built, problems, after = layout.again(change)
        known = {
            (each.source, each.name, each.text)
            for each in layout.warned
            if each.source != full.source
        }
        found = [each for each in after if (each.source, each.name, each.text) not in known]
        if any(each.full for each in found):
            return "full"
        if problems or found:
            return "wrong"
        screens[layout.number] = built
    return "" if set(more({})).issuperset(more(screens)) else "wrong"


def _changed(box: Box, change: Callable[[Leaf], Leaf]) -> Box:
    """Return *box* with *change* made to each object in it."""

    def made(node: Node) -> Node:
        if isinstance(node, Box):
            return _changed(node, change)
        return change(node) if isinstance(node, Leaf) else node

    return replace(box, children=tuple(map(made, box.children)))


def _lower_heights(
    leaves: Sequence[Leaf], result: Callable[[frozenset[_Call], _Change], str]
) -> Iterator[tuple[str, frozenset[_Call], _Change]]:
    """Yield the advice to lower each ``height=`` that is above a certain height, if that makes enough room.

    That is the largest height that makes enough room, so that no object is lower than it has to be. *result* is
    `_result` for the container.
    """
    chosen = {id(each): h for each in leaves if isinstance(h := each.options.height, int)}
    if not chosen:
        return
    calls = frozenset(_call(leaf) for leaf in leaves if id(leaf) in chosen)
    # An object that an operator presses gets a warning below this height.
    least = TOUCH if any(leaf.pressable for leaf in leaves if id(leaf) in chosen) else 20
    heights = range(least, max(chosen.values()))

    def lowered(height: int) -> _Change:
        def lower(leaf: Leaf) -> Leaf:
            own = leaf.options.height
            if _call(leaf) not in calls or not isinstance(own, int) or own <= height:
                return leaf
            return replace(leaf, options=replace(leaf.options, height=height))

        return partial(_changed, change=lower)

    def is_full(height: int) -> bool:
        return result(calls, lowered(height)) == "full"

    # A container that is too full with the lowest objects is too full with higher ones.
    if not heights or is_full(least):
        return
    height = least + bisect_left(heights[1:], True, key=is_full)
    higher = [leaf for leaf in leaves if chosen.get(id(leaf), 0) > height]
    kinds = dict.fromkeys(leaf.kind for leaf in higher)
    text = f"pass height={height} to each {word_list(kinds)} in it"
    if len(higher) < sum(leaf.kind in kinds for leaf in leaves):
        text = f"lower each height= above {height} to {height} ({word_list(kinds)})"
    yield text, calls, lowered(height)


def _headings(full: Box) -> Iterable[tuple[str, frozenset[_Call], _Change]]:
    """Yield the advice to give the objects of the grid *full* labels in place of the row of headings above it."""
    calls = frozenset(_call(leaf) for leaf in _objects_in(full) if _can_have_label(leaf))
    if full.kind != "grid" or not calls:
        return

    def change(box: Box) -> Box:
        children: list[Node] = []
        for child in box.children:
            if not isinstance(child, Box):
                children.append(child)
                continue
            labeled = calls & set(map(_call, _objects_in(child)))
            above = children[-1] if children else None
            if child.kind == "grid" and labeled and (texts := _texts_of(above)):
                columns = len(_tracks(child.columns, 1) or ())
                if len(texts) == columns:
                    children.pop()
                    flow = [
                        _with_label(each, texts[n % columns])
                        if isinstance(each, Leaf) and _call(each) in calls
                        else each
                        for n, each in enumerate(child.children)
                    ]
                    child = replace(child, children=tuple(flow))
            else:
                child = change(child)
            children.append(child)
        return replace(box, children=tuple(children))

    yield (
        "remove the headings above it and pass each heading as the label of its objects",
        calls,
        change,
    )


def _texts_of(node: Node | None) -> list[str]:
    """Return the texts of *node* if it is a row or a grid of texts, or an empty list."""
    if not isinstance(node, Box) or node.kind not in ("row", "grid"):
        return []
    texts = [
        child.text or ""
        for child in node.children
        if isinstance(child, Leaf) and child.kind == "text"
    ]
    return texts if len(texts) == len(node.children) else []


def _can_have_label(leaf: Leaf) -> bool:
    """Return whether the function of *leaf* accepts a label and this call has none."""
    make = leaf.make
    if not isinstance(make, Make) or make.obj is None or leaf.options.at is not None:
        return False
    # The label of a group is an object too, and no function of its own adds it.
    known = leaf.kind in KINDS and "label" in KINDS[leaf.kind].arguments
    return known and make.obj.shown_label() is None


def _with_label(leaf: Leaf, text: str) -> Leaf:
    """Return *leaf* as if its call had the label *text*."""
    kind = KINDS[leaf.kind]
    size, small = kind.labeled or (kind.size, kind.small)
    return _remade(
        leaf, {"label.shown": True, "label.text": text}, (small if _blocks.is_small() else size)[1]
    )


def _remade(leaf: Leaf, fields: Mapping[str, Any], height: int | None) -> Leaf:
    """Return *leaf* with *fields* set in its object, and with the standard height for *height*."""
    make: Any = leaf.make
    obj = with_fields(make.obj, fields)
    styled, project = _styled(obj, make.theme, make.role), obj.from_call[1]
    if height is not None:
        if _blocks.is_small() and not styled.COUNTS_FRAME and not _blocks.is_micro():
            height += frame_growth(styled.shown_frame())
        height = styled.standard_height(height, project)
    return replace(
        leaf,
        make=replace(make, obj=obj),
        size=(leaf.size[0], height),
        inside=leaf.inside and inside_of(styled),
        fault=partial(_fault, styled, project),
    )


def _fonts(leaves: Sequence[Leaf]) -> Iterable[tuple[str, frozenset[_Call], _Change]]:
    """Yield the advice to pass ``grow=1`` and a smaller font to the numbers in *leaves*."""
    numbers = {
        id(leaf): number
        for leaf in leaves
        if (number := _number_of(leaf)) and leaf.options.height is None
    }
    growing = [leaf for leaf in leaves if leaf.kind != "text"]
    if not numbers or len(numbers) < len(growing):
        return
    calls = frozenset(map(_call, growing))
    kinds = word_list(dict.fromkeys(leaf.kind for leaf in growing))
    tried: set[Font] = set()
    for height in range(TOUCH, 20, -1):
        fonts = {number.lower_font(height) for number in numbers.values()}
        (font, *others) = fonts
        if others or font is None or font in tried:
            continue
        tried.add(font)

        def smaller(leaf: Leaf, font: Font = font) -> Leaf:
            if _call(leaf) not in calls or not _number_of(leaf):
                return leaf
            remade = _remade(leaf, {"value.font": font}, leaf.size[1])
            return replace(remade, options=replace(leaf.options, grow=1))

        yield (
            f"pass grow=1 and style=Style(font={font_code(font)}) to each {kinds} in it",
            calls,
            partial(_changed, change=smaller),
        )


def _number_of(leaf: Leaf) -> _Number | None:
    """Return the number that *leaf* shows, with its look, or None if it shows none."""
    make = leaf.make
    if not isinstance(make, Make) or not isinstance(make.obj, _Number):
        return None
    if leaf.kind not in ("numeric_display", "numeric_entry"):
        return None
    styled = _styled(make.obj, make.theme, make.role)
    assert isinstance(styled, _Number)
    return styled
