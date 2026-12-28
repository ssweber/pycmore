"""Calculate the rectangles of a screen from rows, columns and grids.

This module has the frozen records of a tree, and `arrange`, which turns the tree and a rectangle into
the rectangle of each object. `_blocks` collects the tree from ``with`` blocks.

A screen stacks its objects from top to bottom, as `column` does. `row` places them from
left to right, and `grid` places them in cells.

**Size.** An object with no size has the standard size of its kind. A kind has one for a 4 inch panel
and one for every larger panel. ``grow=1`` or more makes the object fill.

A grid fills its space unless you give it ``width=`` or ``height=``. A row or a column fills
across the direction of the screen, row or column that it is in. Along that direction it is as
large as its items need, unless something in it grows in that direction. A row on a screen is
therefore as high as its highest object, and ``button(grow=1)`` in the row makes the row fill
the height. ``row(grow=1)`` also fills, and so does a row or column in a grid cell. These items
count as growing, at any depth:

- an object or a row or column with ``grow=1`` or more
- an object with no standard size in that direction, such as a text for the width
- a grid that has no size in that direction
- a spacer with no size, along its own row or column
- a row or column that holds items with ``at=``, or a line, and no other item that asks for space
  in that direction

An item with ``at=`` does not count towards the size of its row or column.

These items ask for no space in a direction:

- a spacer, across its row or column
- a line, across its row or column. It fills that direction.
- a row or column with no size and no ``grow``, if none of its items asks for space in that
  direction

If an item asks for no space along its screen, row or column, it is left out, and so is its gap.
An empty row on a screen therefore takes no space. If an item asks for no space in the other
direction, it does not change the size of its container there. An empty ``column(width=200)`` in
a row keeps its width, and does not change the height of the row.

**grow.** In a row or a column, ``grow`` divides the pixels that are left along the row or
column. ``grow=2`` gets twice as many pixels as ``grow=1``. A growing object also fills the
space across the row or column, unless you give it a size in that direction. So
``button(grow=1)`` in a row is as high as the row, and ``button(grow=1, height=80)`` in a row
is 80 pixels high. If you set both ``grow`` and the size along the row or column, the size counts. In
a grid, a growing object fills its cell.

A growing number never gets narrower than its longest value needs. If its share of a row is less, it
gets the width of that value, and the other growing objects divide the rest. If its column or its cell
is narrower, it extends past the right edge of it.

Some kinds have no standard size in one direction. A text has no standard width, for
example. Such an object fills that direction also with ``grow=0``.

**Alignment.** An item that does not fill the height of its row or grid cell is halfway between
top and bottom, and an item that does not fill the width of its column or grid cell is at the
left. A text is therefore level with the middle of a taller button next to it. ``vertical=`` and
``horizontal=`` change the position.

**stretch.** ``horizontal="stretch"`` makes an object as wide as its column or its cell, and
``vertical="stretch"`` makes it as high as its row or its cell::

    with column(grow=1):
        button("Start", tag="Start", horizontal="stretch")

If a column has no width of its own, a stretched object still counts with its standard width. The same
holds for the height in a row. A stretched number never gets narrower than its longest value needs.
``grow=1`` stretches the object too, but it also divides the space along the row or column.

**at.** ``at=(x, y, width, height)`` places an object or a container at an exact position,
counted from the corner of the container that it is in. The object takes no space in that
container.

**on_top.** You can set ``on_top=True`` on an object and on a container. Two objects may
overlap if one of them has an ``on_top=True``, its own or a container's, that the other does
not have. A shape and a group cannot use it to lie over a control or a text. On a C-more Micro, you get
a warning about each place where objects lie on each other, also with ``on_top=True``. The section "A C-more
Micro" says when there is none. C-more draws a later object above an earlier one, so ``on_top`` also changes
the order of the objects of a screen:

- The objects with no ``on_top=True`` on them or around them come first.
- Then each outermost object or container that has ``on_top=True`` follows, with everything in
  it. Inside such a container the same two rules apply again.

In each group the order is that of the calls, except in a stack. You get a warning about another overlap. If an operator
can press both objects, the warning says that a press works only the upper one. There is no warning if the conditions of
the two objects never show both. Two objects may share 1 or 2 pixels of their edges, because nothing is lost there.
A stack and another object share one warning. If the object lies above a Stop of the stack, the warning names the Stop.
If a press there also works only the upper one of two other objects, the warning names those two.

**stack.** A stack gives all its objects the rectangle of the largest one. Its first object lies on top, and
each one lies above those that follow it. A stack grows if one of its objects does.
A text or another object without a standard size gets the size of the others.

**A shape behind objects.** A shape, such as a box, may lie behind other objects if you place the
shape itself with ``at=`` and call it before them. A shape without ``at=`` may not. A shape
may never lie over a control or a text, not even with ``on_top=True``.

A picture may lie behind other objects too. But you get a warning if a picture covers half or more of another
one, and both show a tag. You also get one if a box with a fill covers half or more of a shape or a picture that has a
tag or a ``visible=`` of its own. There is none if they are in one stack, or if the upper one has
``on_top=True``. A lamp with a drawing counts as a picture.

**A C-more Micro.** EA1-PGM warns that objects that overlap may not work on the panel as expected. So a
warning names the objects of each place. There is no warning in these cases:

- The conditions of the objects never show both.
- The lower one is a shape or a picture without a condition or a tag, so it never changes. The samples of AutomationDirect
  have such pictures and frames behind objects of many types.
- The lower one is a shape without a fill. It hides nothing.

**The title bar.** The title bar of a screen places its items from left to right, as a row does. The title
comes first, then the objects of each `title_bar` block, and then the buttons that `screen` adds.

**group.** A group is a column with a panel behind its objects and a label as its first item. A group
with the label ``""`` has only the panel. The panel fills the rectangle of the group. The objects
inside do not overlap the panel. For an object outside, the group counts as one object. A group may
never lie over a control or a text, not even with ``on_top=True``.

**What does not fit.** Every object keeps its size, and pycmore builds the screen. If a row, a column
or a grid has too little space, its last objects extend past its right or bottom edge, never past the
left or the top. Then nothing in it grows. A growing object gets its standard size. A text gets the
width of its longest line, and another object without a standard size gets 1 pixel. A growing
spacer gets nothing. If something extends past its row, column, cell or group, the items that
follow it move, so that they do not overlap. An item with ``at=`` does not move and moves nothing.
`LayoutWarning` tells you about each of these, and about everything else that is only ugly or
hard to use, such as an object that is too small for a finger or an argument that has no effect.
`LayoutError` is for a value that is not allowed, and for a screen that would show something false.

If several objects of a grid are larger than their cells, the grid gets one warning for them. An object in a
column or a row of a fixed size, such as ``"50px"``, still gets its own. If one line of code adds several
objects and the same warning is true of each, they share one warning that names them. A warning about too
little space advises ``grow=1`` only if you can pass it to everything that the same lines of code add in the
panel. Each of these objects must be in something that is too full. With ``grow=1``, each one must fit, with
enough room for a finger and for its texts, and there must be no other warning.

**gap and padding.** ``gap`` is the space between two neighbors. ``padding`` is the space
inside the edge of a container. It is one number, or two: left and right, then top and
bottom. The gaps and the padding of a screen are 16 pixels, or 8 on a 4 inch panel, unless you choose them.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Collection, Container, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import partial
from itertools import accumulate, product
from operator import is_
from typing import Any, NamedTuple

from ._object import Flaw, StyledObject
from ._overlaps import (
    Pair,
    has_fill,
    hides_state,
    may_cover_later,
    pair_in,
    place_warnings,
    press_both,
    press_text,
)
from ._panels import PanelSize
from ._rect import NO_PLACE, Rect, shared_size
from ._sizes import GAP, TOUCH, Size
from ._values import cut, is_whole, shown, word_list

# The largest coordinate that a screen holds.
MAX_SIDE = 0x7FFF

_HORIZONTAL = ("left", "center", "right", "stretch")
_VERTICAL = ("top", "center", "bottom", "stretch")
_SIDES = ("width", "height")
_AXES = ("x", "y")
_ALIGN = ("horizontal", "vertical")
_ALIGN_DEFAULT = ("left", "center")
# A size that everything fits in, for the checks of an item that has no usable position.
_ROOMY_AREA = ((0, 0), (1_000_000, 1_000_000))
# The ASCII control characters other than a tab and a line break.
_CONTROLS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


@dataclass(frozen=True)
class Source:
    """The place of a call in the code of the caller.

    `notes` says which call it is, if several calls have the same line.
    """

    file: str
    line: int
    notes: str = ""

    def __str__(self) -> str:
        return f"{self.file}:{self.line}{self.notes}"

    def caller_and_rest(self) -> tuple[str, str]:
        """Return the two parts of `notes` without the parentheses: the place of the caller, and which call it is."""
        notes = self.notes.strip(" ()")
        found = re.match(r"called from .*:\d+(?:, |$)", notes)
        end = found.end() if found else 0
        return notes[:end].removesuffix(", "), notes[end:]


NOWHERE = Source("?", 0)


class Warned(NamedTuple):
    """A warning: the call that it is about, and what is wrong."""

    #: Python prints the file and the line before the message.
    source: Source
    text: str
    #: The object that `text` is about, which comes before it. `merged` leaves a warning without one alone.
    name: str = ""
    #: Whether the object is a Stop.
    stop: bool = False
    #: The container that is too full, or the object that is too large for its place.
    full: Node | None = None
    #: The number of the screen, and the start of each message about it.
    screen: object = None
    start: str = ""
    #: What `text` calls the screen, such as "the screen at main.py:7".
    whole: str = ""
    #: `name` without the tag.
    short: str = ""


class Message(NamedTuple):
    """The message of one or more warnings. `start` names the screen and comes before `text`."""

    source: Source
    start: str
    text: str
    #: Whether `text` has the line of each object.
    has_lines: bool = False


_NAMED = 8
"""The most objects of one line of code that a warning names, unless more of them are Stops."""
_ALIKE = 3
"""How many objects of a screen share one warning, if they have the same `Flaw` in different lines of code.

Below that, each has its own, because that one says more about the object.
"""


def merged(warned: Iterable[Warned]) -> list[tuple[Source, str]]:
    """Return the place and the whole message of each of `messages`."""
    return [(each.source, f"{each.start}{each.text}") for each in messages(warned)]


def messages(warned: Iterable[Warned]) -> list[Message]:
    """Return the messages for the warnings *warned*.

    Warnings about one line of code become one if they say the same. It names each object. So do those of a screen
    that have the same `Flaw`. That one names the line of each object too.
    """
    found: dict[object, list[Warned]] = {}
    for number, each in enumerate(warned):
        text = each.text.replace(each.whole, "the screen") if each.whole else each.text
        same = (each.source.file, each.source.line, text) if each.name else number
        found.setdefault(same, []).append(each)
    alike: dict[object, list[Warned]] = {}
    for first, *others in found.values():
        if isinstance(flaw := first.text, Flaw) and first.name and not others:
            alike.setdefault(_kind_of(first, flaw), []).append(first)
    result = []
    for same in found.values():
        first = same[0]
        group = alike.get(_kind_of(first, first.text), []) if isinstance(first.text, Flaw) else []
        if len(group) >= _ALIKE and any(each is first for each in group):
            if first is group[0]:
                result.append(Message(first.source, first.start, _of_several(group), True))
            continue
        text = f"{first.name}{first.source.notes} {first.text}" if first.name else first.text
        result.append(Message(first.source, first.start, text + _all_named(same)))
    return result


def _kind_of(warned: Warned, flaw: Flaw) -> object:
    return warned.start, warned.source.file, flaw.what, flaw.advice


def _of_several(group: Sequence[Warned]) -> str:
    """Return the message for the objects of *group*, which have the same `Flaw`. It has the line of each one."""
    # One caller of all the objects does not tell them apart.
    parts = [each.source.caller_and_rest() for each in group]
    one_caller = len({caller for caller, _ in parts}) == 1
    notes = [
        rest if one_caller else ", ".join(filter(None, (caller, rest))) for caller, rest in parts
    ]
    names = []
    for each, note in zip(group, notes, strict=True):
        assert isinstance(each.text, Flaw)
        detail = one_line(each.text.detail)
        said = [detail, f"line {each.source.line}", *([note] if note else [])]
        # An object without a text has its tag in its name, and the detail can be that tag.
        name = each.short.removesuffix(f" ({detail})")
        names.append(f"{name} ({', '.join(said)})")
    flaw = group[0].text
    assert isinstance(flaw, Flaw)
    note = next(
        (each.text.note for each in group if isinstance(each.text, Flaw) and each.text.note), ""
    )
    return f"{len(group)} {flaw.what}: {word_list(names)}. {flaw.advice}{note}"


def _all_named(same: Sequence[Warned]) -> str:
    """Return a sentence that names the objects of the warnings *same*, or "" if there is only one."""
    several = len({each.screen for each in same}) > 1
    count = Counter((each.screen, each.name) for each in same)
    stops: dict[str, bool] = {}
    for each in same:
        # The notes tell two objects with the same name apart.
        name = each.name + each.source.notes * (count[each.screen, each.name] > 1)
        name = f"{name} on screen {shown(each.screen)}" if several else name
        stops[name] = each.stop or stops.get(name, False)
    if len(stops) == 1:
        return ""
    # A list that is too long must not leave out a Stop.
    kept = sorted(stops, key=lambda name: not stops[name])[: max(_NAMED, sum(stops.values()))]
    names = [name for name in stops if name in kept]
    if more := len(stops) - len(names):
        names.append(f"{more} more")
    return f" The same line of code does this {len(stops)} times: {word_list(names)}."


# The records of the tree. `arrange` checks their values.


@dataclass(frozen=True)
class Options:
    """What the caller said about the size and position of one item."""

    width: int | None = None
    height: int | None = None
    grow: int | None = None
    at: tuple[int, int, int, int] | None = None
    horizontal: str | None = None
    vertical: str | None = None
    on_top: bool = False


@dataclass(frozen=True)
class Leaf:
    """One object of a screen.

    `make` returns the object for its rectangle. `size` is the standard width and height of
    the kind. A side that is None has no standard size, and the object fills it. `name` is the
    name that the caller chose, which no other object of the screen may have. `problems` are
    the faults of the arguments that only the function that called `place` can find. `parts` is the
    number of columns and rows of buttons in the object, so that each one can be checked for touch.
    `spans` is for an object that fills the space across its row or column, but asks for only this
    number of pixels there. For a line it is 0. `shape` is for an object that may lie behind others,
    if it has `at`.
    `least` is the width that the object needs for what it shows, such as the longest value of a number.
    An object that has a standard width never gets less when it grows. Another one, such as a text, gets
    this width if nothing in its row grows. `any_type` says that `least` has room for a number of every
    type, because the caller passed only the name of the tag.
    `inside` returns the width and height that an object of a given size leaves for its buttons. If
    it is None, the buttons have all of the object.
    `fault` gets a width, a height and the smallest size for a finger. It returns why the object cannot
    have that size, or None, and what is only ugly or hard to use at that size, or None.
    `refused` says that the panel does not have the kind, so the caller must remove the object.
    `arrange` then reports `problems` and calculates the layout without the object.
    `warnings` are about the arguments, like `problems`, but the object is built all the same.
    `condition` is a `Visibility` if the object shows only while that is true.
    `narrower` returns what the user can do so that the object needs less width, as the ends of sentences.
    `moved` is by how many places C-more draws the object later than the order of the calls says. A
    `stack` sets it, because its first object lies on top.
    `areas` is for a call that adds several objects, such as a lamp with a drawing on a CM5. It gets the
    rectangle of the call. For each object, it returns the rectangle and whether the object is a shape.
    `note` is the `StyledObject.label_note` for a message about too little room to press.
    """

    make: Callable[[Rect], object]
    kind: str
    size: Size
    pressable: bool
    text: str | None = None
    tag: str | None = None
    options: Options = field(default_factory=Options)
    source: Source = NOWHERE
    name: str | None = None
    problems: tuple[str, ...] = ()
    parts: tuple[int, int] = (1, 1)
    spans: int | None = None
    shape: bool = False
    inside: Callable[[int, int], tuple[int, int]] | None = None
    fault: Callable[[int, int, int], tuple[str | None, str | None]] | None = None
    refused: bool = False
    least: int = 1
    any_type: bool = False
    warnings: tuple[str, ...] = ()
    condition: Any = None
    moved: int = 0
    narrower: Callable[[], list[str]] | None = None
    areas: Callable[[Rect], tuple[tuple[Rect, bool], ...]] | None = None
    note: str = ""


@dataclass(frozen=True)
class Spacer:
    """Empty space."""

    options: Options = field(default_factory=Options)
    source: Source = NOWHERE


@dataclass(frozen=True)
class Box:
    """A screen, row, column, group, grid or stack.

    `columns` and `rows` are for a grid only. `backdrop` is the object behind the items of a group.
    `problems` are those that only the function that opened the box can find, as in a `Leaf`.
    """

    kind: str
    children: tuple[Leaf | Spacer | Box, ...] = ()
    gap: int | tuple[int, int] = GAP
    padding: int | tuple[int, int] = 0
    columns: int | Sequence[int | str] = 1
    rows: int | Sequence[int | str] | None = None
    options: Options = field(default_factory=Options)
    source: Source = NOWHERE
    backdrop: Leaf | None = None
    problems: tuple[str, ...] = ()


Node = Leaf | Spacer | Box


_IN_A_STACK = "A stack puts all its objects in one spot, and decides which one is on top."
#: The options that an item cannot have, by the kind of its container, and why. No message may advise them there.
REFUSED_OPTIONS: Mapping[str, Mapping[str, str]] = {
    "stack": {"at": _IN_A_STACK, "on_top": _IN_A_STACK},
    "title bar": {"at": "The title bar places its objects from left to right."},
}


@dataclass(frozen=True)
class Placed:
    """An item of the tree, its rectangle and the rectangle of its container."""

    node: Node
    rect: Rect
    inside: Rect
    #: The position in the tree of each container that has `on_top` and holds the item, the
    #: outermost first. The position of the item follows if it has `on_top` itself.
    on_top: tuple[int, ...] = ()


# The calculation. It uses (x, y) and (width, height) pairs, because a layout that does not
# fit has sizes that `Rect` refuses.

_Pair = tuple[int, int]
_Area = tuple[_Pair, _Pair]
_Flags = tuple[bool, bool]
# A size in pixels, or None and the share of the pixels that are left.
_Spec = tuple[int | None, int]


@dataclass(frozen=True)
class _Found:
    node: Node
    area: _Area
    inside: _Area
    #: `Placed.on_top` of the item.
    tops: tuple[int, ...]
    #: The position in the tree of each group that the item is in, the outermost first.
    groups: tuple[int, ...]
    #: "panel" for the panel of a group, "label" for its label, "text" for an object of `Leaf.areas` that is no
    #: shape, and "" for every other item.
    part: str = ""
    #: The position in the tree of the stack that the item is in.
    stack: int | None = None
    #: True for everything in the title bar. It lies below the rest of the screen, also if its calls come later.
    in_bar: bool = False
    #: The options that its container refuses.
    refused: Collection[str] = ()


class _Slot(NamedTuple):
    """The place of an item in a row, column or grid."""

    area: _Area
    #: Where its cell ends on the right and at the bottom.
    end: _Pair
    #: For the width and the height: True if there is too little space, so nothing in the item grows.
    tight: _Flags


def arrange(
    box: Box,
    rect: Rect,
    *,
    touch: int = TOUCH,
    reserved: Sequence[str] = (),
    micro: bool = False,
    finished: bool = True,
    bar: tuple[Box, Rect] | None = None,
) -> tuple[tuple[Placed, ...], list[str], list[Warned]]:
    """Return the rectangle of each item below *box*, which fills *rect*, the problems and the warnings.

    The items are in the order of the calls, and a container comes before its items. A spacer
    with a size of 0 is left out, and so is a row or column that takes no space. No object may have
    a name of *reserved*. *micro* is `PanelSize.micro`.

    If a problem leaves an object without a usable rectangle, its rectangle is `NO_PLACE`. If *box* is
    not *finished*, no object has a usable rectangle.

    *bar* is the title bar of the screen and its rectangle. The result has its items first.
    """
    solver = _Solver(touch, micro)
    for each, place in [*([bar] if bar else []), (box, rect)]:
        solver.in_bar = each is not box
        area = ((place.x, place.y), (place.width, place.height)) if finished else _ROOMY_AREA
        solver.box(solver.without_refused(each), area)
    if not finished:
        solver.lose(0)
    solver.check_edges()
    unplaced = solver.lost | solver.refused
    solver.check_overlaps()
    solver.check_names(reserved)
    placed = []
    for found in solver.found:
        rect = NO_PLACE
        if id(found.node) not in unplaced:
            if min(found.area[1]) <= 0:
                continue
            rect = Rect(*found.area[0], *found.area[1])
        placed.append(Placed(found.node, rect, _rect(found.inside), found.tops))
    return tuple(placed), solver.problems, solver.warnings


def size_messages(
    node: Leaf, width: int, height: int, *, touch: int, micro: bool
) -> tuple[list[str], list[str]]:
    """Return the problems and the warnings of `arrange` about *node* at *width* x *height* pixels."""
    solver = _Solver(touch, micro)
    solver.check_size(node, width, height)
    return solver.problems, [warned.text for warned in solver.warnings]


@dataclass(frozen=True)
class Layout:
    """One screen, for `advise_grow`."""

    number: object
    #: Its objects, also those in the title bar.
    leaves: tuple[Leaf, ...]
    warned: tuple[Warned, ...]
    #: Changes the tree of the screen, and that of its title bar, with the function that it gets. Then it builds the
    #: screen again. It returns what `panel` builds, the problems and the warnings.
    again: Callable[[Callable[[Box], Box]], tuple[Any, list[str], list[Warned]]]


_Call = tuple[str, int, str]


def _call(leaf: Leaf) -> _Call:
    """Return the line of code that added *leaf*, and the function."""
    return leaf.source.file, leaf.source.line, leaf.kind


def advise_grow(
    layouts: Sequence[Layout],
    warned: Iterable[Warned],
    more: Callable[[Mapping[object, Any]], Collection[str]],
) -> list[Warned]:
    """Return *warned*, the warnings about *layouts*, with the advice to pass ``grow=1`` where it helps.

    *more* gets what `Layout.again` built, by the number of the screen. It returns the messages about all screens
    together, with these in place of the old ones.
    """
    warned = list(warned)
    crowded = {id(leaf) for each in warned if each.full for leaf in _objects_in(each.full)}
    helps: dict[frozenset[_Call], bool] = {}
    # All calls that a warning advises to change, and the screens with these changes.
    advised: frozenset[_Call] = frozenset()
    screens: dict[object, Any] = {}
    said = set(more({})) if crowded else set()

    def works(calls: frozenset[_Call]) -> bool:
        """Return whether ``grow=1`` in *calls* helps, alone and together with the other advice."""
        nonlocal advised
        alone = _with_growing(layouts, calls, calls, crowded)
        if not alone or not said.issuperset(more(alone)):
            return False
        both = _with_growing(layouts, calls, advised | calls, crowded) if advised else alone
        if not both or not said.issuperset(more(screens | both)):
            return False
        advised |= calls
        screens.update(both)
        return True

    result = []
    for each in warned:
        # An object that is lower than a finger, such as a text, has no pixels to give.
        growing = [
            leaf
            for leaf in (_objects_in(each.full) if each.full else ())
            if leaf.kind != "group" and not leaf.options.grow and (leaf.size[1] or 0) >= TOUCH
        ]
        moving = set(map(id, _objects_in(each.full))) if each.full else set()
        skipped = (
            [leaf for leaf in leaves(each.full) if id(leaf) not in moving] if each.full else []
        )
        # The advice cannot name an object that is only left out because the row or group around it has at=.
        if growing and each.full and all(leaf.options.at is not None for leaf in skipped):
            calls = frozenset(map(_call, growing))
            if calls not in helps:
                helps[calls] = works(calls)
            if helps[calls]:
                kinds = word_list(dict.fromkeys(leaf.kind for leaf in growing))
                # `Layout.again` leaves an object with at= as it is.
                free = " without at=" if skipped else ""
                what = f"each {kinds}{free} in it, and they fit"
                if isinstance(each.full, Leaf):
                    what = f"the {kinds}, and it fits"
                each = each._replace(text=f"{each.text} Or pass grow=1 to {what}.")
        result.append(each)
    return result


def _with_growing(
    layouts: Iterable[Layout],
    calls: Collection[_Call],
    growing: Collection[_Call],
    crowded: Container[int],
) -> dict[object, Any]:
    """Return what `Layout.again` builds for each screen that has one of *calls*, with ``grow=1`` in *growing*.

    Return an empty dict if something still does not fit, or if there is another warning. *crowded* has the `id`
    of each object in something that is too full.
    """
    screens = {}
    for layout in layouts:
        if not any(_call(leaf) in calls for leaf in layout.leaves):
            continue
        changed = {id(leaf) for leaf in layout.leaves if _call(leaf) in growing}
        if not all(leaf in crowded for leaf in changed):
            return {}
        built, problems, warned = layout.again(partial(with_grow, growing=changed))
        known = {
            (each.source, each.name, each.text)
            for each in layout.warned
            if not (each.full and any(id(leaf) in changed for leaf in _objects_in(each.full)))
        }
        if problems or any((each.source, each.name, each.text) not in known for each in warned):
            return {}
        screens[layout.number] = built
    return screens


def leaves(node: Node) -> list[Leaf]:
    """Return *node* itself if it is an object, or every object in it."""
    if isinstance(node, Box):
        return [leaf for child in node.children for leaf in leaves(child)]
    return [node] if isinstance(node, Leaf) else []


def _objects_in(node: Node) -> list[Leaf]:
    """Return *node* itself if it is an object, or the objects in it that have no `at`."""
    if isinstance(node, Box):
        flow = [child for child in node.children if child.options.at is None]
        return [leaf for child in flow for leaf in _objects_in(child)]
    return [node] if isinstance(node, Leaf) else []


def with_grow(box: Box, growing: Container[int]) -> Box:
    """Return *box* with ``grow=1`` on each object whose `id` is in *growing*."""

    def changed(node: Node) -> Node:
        if isinstance(node, Box):
            return with_grow(node, growing)
        return replace(node, options=replace(node.options, grow=1)) if id(node) in growing else node

    return replace(box, children=tuple(map(changed, box.children)))


def drawing_order(placed: Sequence[Placed]) -> list[Placed]:
    """Return *placed* in the order that C-more draws, the lowest item first.

    If an item has every `on_top` of another item and at least one more, it comes after that
    item. The items in a container that has `on_top` stay together.
    """
    # A tuple sorts before each longer tuple that starts with it. Items with equal tuples keep the
    # order of the calls, except in a stack.
    places = {id(item): index + getattr(item.node, "moved", 0) for index, item in enumerate(placed)}
    return sorted(placed, key=lambda item: (item.on_top, places[id(item)]))


def _rect(area: _Area) -> Rect:
    return Rect(*area[0], *area[1])


def one_line(text: object) -> str:
    # Half of a surrogate pair and a control character cannot be printed, so each is shown as
    # an escape.
    printable = str(text).encode("utf-8", "backslashreplace").decode("utf-8")
    printable = _CONTROLS.sub(lambda found: f"\\x{ord(found[0]):02x}", printable)
    return "\\n".join(printable.splitlines())


def _words(node: Node, *, tag: bool = True) -> str:
    """Return the kind of *node*, and its text and its tag if it has them. Without *tag*, only one of the two."""
    if isinstance(node, Leaf):
        words = [node.kind]
        if node.text:
            words.append(f'"{cut(one_line(node.text))}"')
        if node.tag and (tag or not node.text):
            words.append(f"({one_line(node.tag)})")
        return " ".join(words)
    if isinstance(node, Box) and node.backdrop is not None:
        return _words(node.backdrop)
    return f"the {node.kind if isinstance(node, Box) else 'spacer'}"


def name_of(node: Node) -> str:
    return f"{_words(node)} at {node.source}"


def name_beside(node: Node, other: Node) -> str:
    """Return `name_of` the object *node* for a warning about *other*. In the same file, it has only the line.

    A warning gives *other* the place of its caller. So the caller must be in that file too.
    """
    source, own = node.source, other.source
    own_caller, _ = own.caller_and_rest()
    if source.file != own.file or (own_caller and f" {source.file}:" not in own_caller):
        return name_of(node)
    caller, rest = source.caller_and_rest()
    if caller == own_caller:
        caller = ""
    notes = ", ".join(filter(None, (caller, rest)))
    return f"{_words(node)} at line {source.line}" + f" ({notes})" * bool(notes)


def never_both(node: Node, other: Node) -> bool:
    """Return True if the conditions of the two objects never show both."""
    one, two = (each.condition if isinstance(each, Leaf) else None for each in (node, other))
    return one is not None and two is not None and one.never_with(two)


def _is_stop(node: Node) -> bool:
    return isinstance(node, Leaf) and getattr(node.make, "role", None) == "stop"


def warning(node: Node, text: str, *, full: bool = False) -> Warned:
    """Return the warning that *node* and then *text* say. *full* says that it goes into `Warned.full`."""
    short = _words(node, tag=False)
    return Warned(
        node.source, text, _words(node), _is_stop(node), node if full else None, short=short
    )


def _is_background(found: _Found) -> bool:
    """Return True for a shape that the caller placed with `at`."""
    return found.part != "panel" and _is_shape(found) and found.node.options.at is not None


def _topped(found: _Found, article: str = "the") -> str:
    """Return the words for what needs ``on_top=True``, so that the object *found* gets it."""
    assert isinstance(found.node, Leaf)
    name = f"{article} {found.node.kind}"
    return f"the stack of {name}" if "on_top" in found.refused else name


def _state_advice(lower: _Found, upper: _Found, over: tuple[float, float]) -> str | None:
    """Return what to do if *upper* hides the state that *lower* shows, or None if it does not.

    Both must be pictures with a tag, or *upper* is a filled box and *lower* a shape or a picture with a tag or a
    condition.
    *over* is the width and the height of the part that *upper* covers. The caller has
    checked that the conditions of the two can show both.
    """
    one, two = lower.node, upper.node
    if not (isinstance(one, Leaf) and isinstance(two, Leaf)):
        return None
    if upper.part != "panel" and lower.tops == upper.tops:
        made = _made(lower), _made(upper)
        if made[0] and made[1] and hides_state(made[0], made[1], over):
            text = (
                f"The other one shows a state, and this {two.kind} covers half of it or more. "
                "Move one of them."
            )
            if upper.stack is not None or not _is_background(upper):
                return text
            return f"{text} Or call {two.kind}() first, so that this one lies behind."
    if not (one.tag and two.tag):
        return None
    # A lamp is a shape only if it has a drawing.
    pictures = {one.kind, two.kind} <= {"picture", "lamp"} and _is_shape(lower) and _is_shape(upper)
    half = 2 * over[0] * over[1] >= lower.area[1][0] * lower.area[1][1]
    if not (pictures and half) or lower.tops != upper.tops:
        return None
    text = (
        f"Both show a state, and this {two.kind} covers half of the other one or more. "
        "Move one of them."
    )
    if one.areas or lower.stack is not None:
        # With `on_top`, the upper one could still cover the label of the lower one, or a button of its stack.
        return text
    # What lies on the upper one needs `on_top` too, to stay above it.
    where = _topped(upper, "this")
    return f"{text} If both must stay there, set on_top=True on {where} and on each object that lies on it."


def _is_shape(found: _Found) -> bool:
    """Return True for a shape and for the panel of a group."""
    if found.part:
        return found.part == "panel"
    return isinstance(found.node, Leaf) and found.node.shape


def _hides(upper: _Found, lower: _Found) -> bool:
    """Return True if *upper* is a shape or a group that may not lie over *lower*."""
    return _is_shape(upper) and (lower.part == "panel" or not _is_shape(lower))


def _overlap(one: _Found, other: _Found) -> tuple[float, float] | None:
    """Return the width and the height of what the two share, as `shared_size`."""
    return shared_size(_edges(one.area), _edges(other.area))


def _edges(area: _Area) -> tuple[int, int, int, int]:
    (x, y), (width, height) = area
    return x, y, x + width, y + height


def _made(found: _Found) -> StyledObject | None:
    """Return the object of *found* in its place, or None if its call has a problem."""
    node = found.node
    if not isinstance(node, Leaf) or node.problems or min(found.area[1]) < 1:
        return None
    (x, y), (width, height) = found.area
    made = node.make(Rect(x, y, width, height))
    return made if isinstance(made, StyledObject) else None


def _may_lie_over(parts: Iterable[_Found], others: Sequence[_Found]) -> bool:
    """Return True if no shape or group of *parts* would hide one of *others*."""
    return not any(
        _hides(part, other) and _overlap(part, other) is not None
        for part in parts
        for other in others
    )


def _can_rise(found: _Found, own: int, parts: list[_Found], others: list[_Found]) -> bool:
    """Return True if ``on_top=True`` puts *found* over *others* without a shape over a control.

    *own* is the number of the object, or of its stack, in the order of the calls. *parts* are all
    parts of *found* and of its stack, because they rise together.
    """
    # `tops` has the number of each block and object with on_top=True that *found* is in. The object with
    # the higher `tops` is drawn later, so compare what *found* would have with what the others have.
    rises = own not in found.tops and (*found.tops, own) > others[0].tops
    return rises and _may_lie_over(parts, others)


def _split(found: _Found) -> list[_Found]:
    """Return *found*, or an item for each object of `Leaf.areas`."""
    areas = found.node.areas if isinstance(found.node, Leaf) else None
    (x, y), (width, height) = found.area
    if areas is None or min(width, height) < 1:
        return [found]
    return [
        replace(
            found,
            area=((x + rect.x, y + rect.y), (rect.width, rect.height)),
            part="" if is_shape else "text",
        )
        for rect, is_shape in areas(Rect(0, 0, width, height))
    ]


def _overlap_advice(
    lower: _Found, upper: _Found, first: _Found, rising: Sequence[_Found], stack: _Found | None
) -> str:
    """Return what to do about two objects that overlap.

    The advice never leads to a shape or a group over a control. *first* is the object that the message names
    first. *rising* has each of the two for which `_can_rise` returns True. *stack* is the stack of the shape:
    that of *upper* if it hides *lower*, and otherwise that of *lower*.
    """
    covers = _hides(upper, lower)
    shape, other = (upper, lower) if covers else (lower, upper)
    # A text from `Leaf.areas` must not lie behind another object. So the advice to put it there would only
    # lead to the next warning.
    if shape.part != "panel" and _is_shape(shape) and not getattr(shape.node, "areas", None):
        assert isinstance(shape.node, Leaf)
        kind = shape.node.kind
        # The title bar lies below the rest of the screen, so there the order of the calls does not help.
        below = covers and lower.in_bar and not shape.in_bar and not lower.tops
        steps = []
        if below or "at" in (stack or shape).refused:
            if stack is None and any(other is each for each in rising):
                assert isinstance(other.node, Leaf)
                behind = f"the other {kind}" if other.node.kind == kind else f"the {kind}"
                top = _topped(other)
                return (
                    f"Move one of them. Or set on_top=True on {top}, so that {behind} lies behind."
                )
        elif stack is not None:
            assert isinstance(stack.node, Box)
            if stack.node.children[-1] is not shape.node:
                # Outside the stack, the shape would lie behind objects that it must cover.
                return "Move one of them."
            # In a stack, at= is an error. The shape was the lowest object of the stack, so it must stay
            # behind the others.
            steps = [
                f"take the {kind} out of its stack",
                "place it with at=",
                f"call {kind}() first",
            ]
            # An on_top=True of the stack itself does not count for a shape outside it.
            tops = stack.tops[:-1] if stack.node.options.on_top is True else stack.tops
            if covers and tops > lower.tops:
                steps.append("remove on_top=True")
        else:
            steps = [] if _is_background(shape) else [f"place the {kind} itself with at="]
            if covers:
                steps.append(f"call {kind}() first")
            if covers and upper.tops != lower.tops:
                steps.append("remove on_top=True")
        if steps:
            return f"Move one of them. Or {word_list(steps)}, so that the {kind} lies behind."
    # A group has no visible=, so nothing takes turns with it.
    if "panel" in (lower.part, upper.part) or not rising:
        return "Move one of them."
    top = rising[0]
    assert isinstance(lower.node, Leaf) and isinstance(upper.node, Leaf)
    article = "the other" if top is not first and lower.node.kind == upper.node.kind else "the"
    return (
        "Move one of them. If visible= never shows both at the same time, set on_top=True on "
        f"{_topped(top, article)}."
    )


def _main_axis(box: Box) -> int | None:
    """Return 0 for a row or a title bar, 1 for a column, a group or a screen, and otherwise None."""
    return {"row": 0, "title bar": 0, "grid": None, "stack": None}.get(box.kind, 1)


def _explicit(node: Node, axis: int) -> int | None:
    value = getattr(node.options, _SIDES[axis])
    # `_Solver.check_options` reports a value that is not allowed.
    return value if is_whole(value, 1) else None


def pair_of(value: object) -> _Pair | None:
    """Return a number or two numbers as (horizontal, vertical), or None if not allowed."""
    values: tuple[Any, ...] = value if isinstance(value, tuple) else (value, value)
    if len(values) == 2 and all(is_whole(v, 0) for v in values):
        return values[0], values[1]
    return None


def _grow(node: Node) -> int | None:
    # `_Solver.check_options` reports a value that is not allowed.
    return node.options.grow if is_whole(node.options.grow, 0) else None


def _extent(node: Node, axis: int, main: int | None) -> _Spec | None:
    """Return the space that *node* asks for along *axis*, or None if it asks for none.

    *main* is the direction of the screen, row or column that *node* is in, or None in a stack. The
    result is a size in pixels, or None and the weight with which the item grows.
    """
    if (size := _explicit(node, axis)) is not None:
        return size, 0
    grow = _grow(node)
    if isinstance(node, Spacer):
        return (None, grow or 1) if axis == main and grow != 0 else None
    if grow:
        return None, grow
    if isinstance(node, Leaf):
        if node.spans is not None and axis != main:
            return (node.spans, 0) if node.spans else None
        standard = node.size[axis]
        return (None, 1) if standard is None else (standard, 0)
    own = _main_axis(node)
    if node.kind == "grid":
        return None, 1
    flow = [child for child in node.children if child.options.at is None]
    asked = [_extent(child, axis, own) for child in flow]
    if node.kind == "stack" and any(_fixed(child, axis) for child in flow):
        # An object without a standard size, such as a text, takes that of the others if it has room.
        asked = [
            (_natural(child, axis, None), 0)
            if isinstance(child, Leaf) and not _grow(child)
            else found
            for child, found in zip(flow, asked, strict=True)
        ]
    extents = [found for found in asked if found is not None]
    if not extents:
        # An object, and an item with `at`, needs a container that has a place.
        needed = len(flow) < len(node.children) or any(isinstance(item, Leaf) for item in flow)
        return (None, 1) if needed else None
    sizes = [size for size, _ in extents if size is not None]
    return (None, 1) if len(sizes) < len(extents) else (_total(node, axis, sizes), 0)


def _total(box: Box, axis: int, sizes: Sequence[int]) -> int:
    """Return the pixels along *axis* that *box* needs for items of *sizes*, its gaps and its padding."""
    # `_Solver` reports a padding or a gap that is not allowed.
    edges = 2 * (pair_of(box.padding) or (0, 0))[axis]
    if box.kind == "stack" or _main_axis(box) == 1 - axis:
        return max(sizes, default=0) + edges
    return sum(sizes) + (pair_of(box.gap) or (0, 0))[axis] * max(len(sizes) - 1, 0) + edges


def _fixed(node: Node, axis: int) -> int | None:
    """Return the size of *node* across its row or column, or in a grid cell.

    None means that it fills the space.
    """
    if (size := _explicit(node, axis)) is not None:
        return size
    if _grow(node) or _stretches(node, axis):
        return None
    if isinstance(node, Box) and node.kind == "stack":
        return (_extent(node, axis, None) or (None,))[0]
    return node.size[axis] if isinstance(node, Leaf) else None


def _stretches(node: Node, axis: int) -> bool:
    return getattr(node.options, _ALIGN[axis]) == "stretch"


def _pixels(track: object) -> int | None:
    """Return the width of a track such as ``"120px"``, or None if it is not one."""
    if not (isinstance(track, str) and track.endswith("px") and track[:-2].isdecimal()):
        return None
    try:
        return int(track[:-2])
    except ValueError:  # More digits than Python turns into a number.
        return None


def _tracks(value: object, default: int) -> list[_Spec] | None:
    """Return the columns or rows of a grid, or None if *value* is not a count or a list of tracks."""
    if value is None:
        return [(None, 1)] * default
    # More tracks than the largest panel has pixels cannot fit.
    if isinstance(value, int) and is_whole(value, 1) and value <= MAX_SIDE:
        return [(None, 1)] * value
    if not isinstance(value, list | tuple) or not value:
        return None
    specs: list[_Spec] = []
    for track in value:
        if is_whole(track, 1):
            specs.append((None, track))
        elif pixels := _pixels(track):
            specs.append((pixels, 0))
        else:
            return None
    return specs


def _in_tracks(
    flow: Sequence[Node], columns: Sequence[_Spec], rows: Sequence[_Spec], axis: int
) -> list[int]:
    """Return the size of each column (axis 0) or row (axis 1) of a grid if nothing in it grows."""
    specs = (columns, rows)[axis]
    sizes = [1 if size is None else size for size, _ in specs]
    for index, child in enumerate(flow):
        number = divmod(index, len(columns))[1 - axis]
        if number < len(specs) and specs[number][0] is None:
            sizes[number] = max(sizes[number], _natural(child, axis, None))
    return sizes


def _natural(node: Node, axis: int, main: int | None) -> int:
    """Return the pixels that *node* needs along *axis* if nothing in it grows.

    *main* is the direction of the row or column that it is in, or None in a grid.
    """
    if (size := _explicit(node, axis)) is not None:
        return size
    if isinstance(node, Spacer):
        return 0
    if isinstance(node, Leaf):
        spans = node.spans if axis != main else None
        return spans or node.size[axis] or (1 if axis else node.least)
    own = _main_axis(node)
    flow = [child for child in node.children if child.options.at is None]
    if node.kind == "grid":
        # `_Solver` reports a value that is not allowed.
        columns = _tracks(node.columns, 1) or [(None, 1)]
        rows = _tracks(node.rows, -(-len(flow) // len(columns))) or [(None, 1)]
        sizes = _in_tracks(flow, columns, rows, axis)
    else:
        sizes = [_natural(item, axis, own) for item in flow if _extent(item, axis, own)]
    return max(1, _total(node, axis, sizes))


def _least(node: Node, axis: int) -> int:
    """Return the smallest size that *node* gets when it grows, or 0 if it has none."""
    if isinstance(node, Box) and node.kind == "stack":
        return max((_least(child, axis) for child in node.children), default=0)
    return node.least if isinstance(node, Leaf) and axis == 0 and node.size[0] else 0


def _narrower(nodes: Sequence[Node]) -> str:
    """Return what the user can do so that *nodes* need less width. It starts with a space, or is empty."""
    found: dict[str, list[str]] = {}
    for node in nodes:
        if isinstance(node, Leaf) and node.narrower and _explicit(node, 0) is None:
            if ways := node.narrower():
                found.setdefault(", or ".join(ways), []).append(_words(node))
    return "".join(f" To make {word_list(names)} narrower, {way}." for way, names in found.items())


def _needs(
    axis: int, has: int, items: str, total: int, gaps: int, padding: int, largest: str = ""
) -> str:
    """Return the warning that a container needs more pixels than the *has* that it has.

    *items* says what needs *total* pixels, such as "the rows need". *largest* is a sentence about the largest item,
    with a space before it.
    """
    needs = [f"{items} {shown(total)}", f"the gaps need {shown(gaps)}"]
    if padding:
        needs.append(f"the padding needs {shown(padding)}")
    listed = word_list(needs)
    need = total + gaps + padding
    return (
        f"needs {shown(need)} pixels of {_SIDES[axis]} and has {shown(has)}. "
        f"{listed[0].upper()}{listed[1:]}.{largest} Remove {shown(need - has)} pixels."
    )


class _Solver:
    def __init__(self, touch: int, micro: bool = False) -> None:
        self.touch = touch
        self.micro = micro
        self.problems: list[str] = []
        self.warnings: list[Warned] = []
        self.found: list[_Found] = []
        #: The `id` of each item with a problem in its own values, size or name.
        self.refused: set[int] = set()
        #: The `id` of each item whose position cannot be calculated.
        self.lost: set[int] = set()
        #: `_Found.stack` of each item in a stack, by the `id` of the item.
        self.stacks: dict[int, int] = {}
        #: `_Found.in_bar` of the items that `box` places.
        self.in_bar = False

    def report(self, problem: str) -> None:
        self.problems.append(problem)

    def warn(self, node: Node, text: str, *, full: bool = False) -> None:
        """Add the `warning` with these arguments."""
        self.warnings.append(warning(node, text, full=full))

    def lose(self, start: int) -> None:
        """Note that the items of `found` from *start* have no position."""
        self.lost.update(id(found.node) for found in self.found[start:])

    def without_refused(self, box: Box) -> Box:
        """Report each object below *box* that has `refused`, and return a copy without them.

        If there is none, return *box* itself.
        """
        children: list[Node] = []
        for child in box.children:
            if isinstance(child, Leaf) and child.refused:
                for problem in child.problems:
                    self.report(f"{name_of(child)}: {problem}")
            else:
                children.append(self.without_refused(child) if isinstance(child, Box) else child)
        same = len(children) == len(box.children) and all(map(is_, children, box.children))
        return box if same else replace(box, children=tuple(children))

    def box(
        self,
        box: Box,
        area: _Area,
        tight: _Flags = (False, False),
        tops: tuple[int, ...] = (),
        groups: tuple[int, ...] = (),
    ) -> _Pair:
        """Place the items of *box*, and return where they end on the right and at the bottom.

        *tight* is that of `_Slot`. If an item ends after its cell, the items that follow it move.
        """
        for child in box.children:
            before = len(self.problems)
            self.check_options(child, box)
            if len(self.problems) > before:
                self.refused.add(id(child))
        flow = [child for child in box.children if child.options.at is None]
        if box.kind == "grid":
            slots, columns = self.grid(box, flow, area, tight)
        elif box.kind == "stack":
            slots, columns = self.stack(box, flow, area), 1
        else:
            slots = self.line(box, flow, area, tight)
            columns = len(flow) if _main_axis(box) == 0 else 1
        # How far the items of a line and of the lines below it move, and the end of all items.
        right, down, below = 0, 0, 0
        ends = area[0]
        numbered = enumerate(slots)
        for child in box.children:
            if child.options.at is not None:
                before, start = len(self.problems), len(self.found)
                child_area = self.exact(child, box, area)
                wrong = len(self.problems) > before
                self.item(child, child_area, area, (False, False), tops, groups, box.kind)
                if wrong:
                    self.lose(start)
                continue
            index, slot = next(numbered)
            if index % columns == 0:
                right, down = 0, below
            if slot is None:
                if isinstance(child, Box):
                    self.left_out(child)
                continue
            ((x, y), size), end, child_tight = slot
            # The label of a group is its first item. A group can have no label.
            is_label = isinstance(child, Leaf) and child.kind == "group"
            part = "label" if box.backdrop is not None and is_label else ""
            child_area = ((x + right, y + down), size)
            last = self.item(child, child_area, area, child_tight, tops, groups, box.kind, part)
            right = max(right, last[0] - end[0])
            below = max(below, last[1] - end[1])
            ends = max(ends[0], last[0]), max(ends[1], last[1])
        return ends

    def left_out(self, box: Box) -> None:
        """Check the values of a row or column that takes no space, and of what is in it.

        Such a box holds no object.
        """
        self.pair(box, "padding", box.padding)
        self.gap(box)
        for child in box.children:
            self.check_options(child, box)
            if isinstance(child, Box):
                self.left_out(child)

    def gap(self, box: Box) -> int:
        """Return the gap of a row, column or screen."""
        gap = box.gap
        if isinstance(gap, int) and is_whole(gap, 0):
            return gap
        self.report(f"{name_of(box)} has gap={shown(gap)}. Use a whole number of 0 or more.")
        return 0

    def item(
        self,
        node: Node,
        area: _Area,
        inside: _Area,
        tight: _Flags,
        tops: tuple[int, ...],
        groups: tuple[int, ...],
        parent: str,
        part: str = "",
    ) -> _Pair:
        """Add *node* to `found` with what is in it, and return its end as `box` does.

        *parent* is the kind of the container that it is in.
        """
        end = area[0][0] + area[1][0], area[0][1] + area[1][1]
        if node.options.on_top is True:
            # The number of items before this one is its position in the tree.
            tops = (*tops, len(self.found))
        position = len(self.found)
        stack = self.stacks.get(id(node))
        refused = REFUSED_OPTIONS.get(parent, ())
        found = _Found(node, area, inside, tops, groups, part, stack, self.in_bar, refused)
        self.found.append(found)
        for text in node.warnings if isinstance(node, Leaf) else ():
            self.warn(node, text)
        if isinstance(node, Box):
            if node.backdrop is not None:
                panel = replace(found, node=node.backdrop, part="panel", stack=None)
                self.found.append(panel)
                groups = (*groups, position)
            last = self.box(node, area, tight, tops, groups)
            return max(end[0], last[0]), max(end[1], last[1])
        # An object with a refused value can get another size later. `check_edges` reports a size that no
        # project file can hold.
        if isinstance(node, Leaf) and id(node) not in self.refused and max(area[1]) <= MAX_SIDE:
            self.check_size(node, *area[1])
        return end

    def check_size(self, node: Leaf, width: int, height: int) -> None:
        """Report why *node* cannot be *width* x *height* pixels, and warn if that is too small."""
        what = f"is {width} x {height} pixels."
        problem, flaw = node.fault(width, height, self.touch) if node.fault else (None, None)
        if problem:
            self.refused.add(id(node))
            self.report(f"{name_of(node)} {what} {problem}")
        if flaw:
            self.warn(node, f"{what} {flaw}")
        if not node.pressable:
            return
        columns, rows = node.parts
        pressed = node.inside(width, height) if node.inside else (width, height)
        each = (pressed[0] // columns, pressed[1] // rows)
        if min(each) >= self.touch:
            return
        if pressed != (width, height):
            what += (
                f" Its label, its frame and what it shows leave {pressed[0]} x {pressed[1]} pixels "
                "to press."
            )
        if node.parts != (1, 1):
            what += f" Each of its {columns * rows} buttons is {each[0]} x {each[1]} pixels."
        low, narrow = each[1] < self.touch, each[0] < self.touch
        sides = [("too low", "lower")] * low + [("too narrow", "narrower")] * narrow
        few = " and ".join(more for _, more in sides)
        advice = (
            f"An object that an operator presses should be at least {self.touch} x {self.touch} on "
            "this panel."
        )
        text = f"{what} That is {' and '.join(too for too, _ in sides)}. {advice}{node.note}"
        others = "objects are"
        if node.parts != (1, 1):
            others = "objects have buttons that are"
        elif pressed != (width, height):
            others = "objects have an area to press that is"
        self.warn(
            node,
            Flaw(
                text,
                what=f"{others} {few} than {self.touch} pixels",
                detail=f"{each[0]} x {each[1]}",
                advice=advice,
                note=node.note,
            ),
        )

    def check_options(self, node: Node, parent: Box) -> None:
        options = node.options
        name = name_of(node)
        for problem in () if isinstance(node, Spacer) else node.problems:
            self.report(f"{name}: {problem}")
        if parent.kind == "stack":
            if not isinstance(node, Leaf):
                self.report(
                    f"{name} is in a stack, which holds only objects, such as a lamp. Use one stack for "
                    "each spot."
                )
            for key, reason in REFUSED_OPTIONS["stack"].items():
                if getattr(options, key):
                    self.report(f"{name} has {key}=. {reason} Remove {key}=.")
        for side in _SIDES:
            value = getattr(options, side)
            if value is not None and not is_whole(value, 1):
                self.report(f"{name} has {side}={shown(value)}. Use a whole number of 1 or more.")
        grow = options.grow
        if grow is not None and not is_whole(grow, 0):
            self.report(f"{name} has grow={shown(grow)}. Use a whole number of 0 or more.")
            grow = None
        if type(options.on_top) is not bool:
            self.report(f"{name} has on_top={shown(options.on_top)}. Use True or False.")
        for axis, choices in enumerate((_HORIZONTAL, _VERTICAL)):
            value = getattr(options, _ALIGN[axis])
            if value is not None and value not in choices:
                allowed = ", ".join(f'"{choice}"' for choice in choices)
                self.report(f"{name} has {_ALIGN[axis]}={shown(value)}. Use one of {allowed}.")
        # The rest has no effect, and the layout ignores it.
        if options.at is not None:
            for key in ("width", "height", "grow", "horizontal", "vertical"):
                if getattr(options, key) is not None:
                    self.warn(
                        node,
                        f"has at= and {key}=. at= sets the position and the size. Remove {key}=.",
                    )
            return
        if isinstance(node, Box) and grow == 0:
            self.warn(node, "has grow=0. Leave grow out, or use 1 or more to make it fill.")
        main = _main_axis(parent)
        sized = [getattr(options, side) is not None for side in _SIDES]
        if isinstance(node, Spacer):
            unused = []
            if main is None:
                unused = [key for key in (*_SIDES, "grow") if getattr(options, key) is not None]
            elif sized[1 - main]:
                unused = [_SIDES[1 - main]]
            for key in unused:
                self.warn(
                    node,
                    f"has {key}={shown(getattr(options, key))}, which has no effect in a "
                    f"{parent.kind}. Remove {key}=.",
                )
            if main is None:
                return
            if grow == 0 and not sized[main]:
                self.warn(
                    node,
                    f"has grow=0 and no {_SIDES[main]}, so it takes no space. Remove the spacer, or "
                    f"give it a {_SIDES[main]}.",
                )
        elif grow and grow > 1 and main is None and not all(sized):
            self.warn(
                node,
                f"has grow={shown(grow)}. In a {parent.kind}, {shown(grow)} has the same effect as 1. Use "
                "grow=1.",
            )
        if grow and main is not None and sized[main]:
            self.warn(
                node,
                f"has grow={shown(grow)} and {_SIDES[main]}=. In a {parent.kind}, both set the "
                f"{_SIDES[main]}, so grow has no effect. Remove one.",
            )
        elif grow and all(sized):
            self.warn(
                node,
                f"has grow={shown(grow)}, width= and height=, so grow has no effect. Remove it.",
            )
        for axis in (0, 1):
            value = getattr(options, _ALIGN[axis])
            if value is None:
                continue
            if axis == main:
                way = "from left to right" if axis == 0 else "from top to bottom"
                advice = "Use spacer() to move an object."
                if value == "stretch":
                    advice = "Use grow=1 to make an object fill the space."
                self.warn(
                    node, f"has {_ALIGN[axis]}=. A {parent.kind} places its objects {way}. {advice}"
                )
            elif value == "stretch":
                if sized[axis]:
                    side = _SIDES[axis]
                    self.warn(
                        node,
                        f'has {side}= and {_ALIGN[axis]}="stretch". Both set the {side}, and {side}= '
                        "counts. Remove one.",
                    )
            elif parent.kind == "stack" or _fixed(node, axis) is None:
                self.warn(
                    node,
                    f"fills the {_SIDES[axis]}, so {_ALIGN[axis]}= cannot move it. Remove "
                    f"{_ALIGN[axis]}=.",
                )

    def pair(self, box: Box, name: str, value: object) -> _Pair:
        """Return *value*, a number or two numbers, as (horizontal, vertical)."""
        if (sides := pair_of(value)) is not None:
            return sides
        self.report(
            f"{name_of(box)} has {name}={shown(value)}. Use a whole number of 0 or more, or two of "
            "them."
        )
        return 0, 0

    def split(
        self,
        box: Box,
        axis: int,
        has: int,
        edges: _Pair,
        specs: Sequence[_Spec],
        natural: Sequence[int],
        tight: bool,
        what: str,
        any_type: int = 0,
        items: Sequence[bool] = (),
        narrower: Callable[[], str] = str,
    ) -> tuple[list[int], bool]:
        """Divide *has* pixels of *box*. Return the lengths, and True if there is too little space.

        *edges* is the padding on both sides together, and the gap. *natural* has the length of each part
        if nothing grows. With *tight*, the parts get these lengths. *any_type* is the width of the numbers
        that `Leaf.any_type` made this wide. *items* is for a screen. It has False for each part that is
        a spacer. *narrower* returns the advice about the parts that can have less width.
        """
        padding, gap = edges
        gaps = gap * max(len(specs) - 1, 0)
        # An object needs 1 pixel to grow, and a spacer none.
        least = [min(size, 1) for size in natural]
        parts = zip(specs, least, strict=True)
        fixed = sum(least if size is None else size for (size, _), least in parts)
        left = has - fixed - gaps - padding
        if tight or left < 0:
            total = sum(natural)
            if total + gaps + padding > has:
                advice = ""
                ends = accumulate(natural, lambda end, length: end + gap + length)
                count = sum(e + padding <= has and i for e, i in zip(ends, items, strict=False))
                if left < 0 <= left + any_type:
                    advice = (
                        " pycmore does not know the type of a tag that you pass by its name. If you pass "
                        "panel(tags=...), the Tag or digits=, the number can be narrower."
                    )
                elif 0 < count < sum(items):
                    which = f"The first {count}" if count > 1 else "Only the first"
                    advice = (
                        f" {which} of its {sum(items)} items fit{'s' * (count == 1)}. You can put the "
                        "others on another screen."
                    )
                else:
                    advice = narrower()
                needs = _needs(axis, has, f"the {what} need", total, gaps, padding)
                self.warn(box, needs + advice, full=True)
            return list(natural), True
        left = has - gaps - padding - sum(size for size, _ in specs if size is not None)
        total = sum(weight for size, weight in specs if size is None)
        lengths = [left * weight // total if size is None else size for size, weight in specs]
        growing = [index for index, (size, _) in enumerate(specs) if size is None]
        rest = left - sum(lengths[index] for index in growing)
        for index in growing[:rest]:
            lengths[index] += 1
        if any(length < size for length, size in zip(lengths, least, strict=True)):
            self.warn(
                box,
                f"has grow values that leave 0 pixels of {_SIDES[axis]} for one of its objects. Use "
                "grow values that are closer together.",
            )
            return list(natural), True
        return lengths, False

    def line(self, box: Box, flow: list[Node], area: _Area, tight: _Flags) -> list[_Slot | None]:
        """Return the place of each item of a row, column or screen.

        An item that takes no space has None.
        """
        main = _main_axis(box)
        assert main is not None
        cross = 1 - main
        origin, size = area
        padding = self.pair(box, "padding", box.padding)
        gap = self.gap(box)
        extents = [_extent(child, main, main) for child in flow]
        kept = [child for child, extent in zip(flow, extents, strict=True) if extent is not None]
        specs = [extent for extent in extents if extent is not None]
        natural = [_natural(child, main, main) for child in kept]
        least = [_least(child, main) for child in kept]
        if box.kind == "title bar":
            # The title comes first, so it gets the free width that it needs before the others do.
            free = size[main] - _total(box, main, [fixed or 1 for fixed, _ in specs])
            for n, (fixed, _) in enumerate(specs):
                if fixed is None:
                    least[n] = max(least[n], min(natural[n], max(free, 0) + 1))
                    free -= max(least[n] - 1, 0)
        edges = (2 * padding[main], gap)
        items = [not isinstance(child, Spacer) for child in kept] if box.kind == "screen" else []
        while True:
            any_type = sum(
                child.least
                for child, (fixed, _) in zip(kept, specs, strict=True)
                if isinstance(child, Leaf)
                and child.any_type
                and _explicit(child, main) is None
                and fixed == _least(child, main)
            )
            lengths, short = self.split(
                box,
                main,
                size[main],
                edges,
                specs,
                natural,
                tight[main],
                "objects",
                any_type,
                items,
                partial(_narrower, kept) if main == 0 else str,
            )
            # A growing number whose share is too narrow gets its least. The others divide the rest.
            small = [n for n in range(len(kept)) if specs[n][0] is None and lengths[n] < least[n]]
            if not small:
                break
            for n in small:
                specs[n] = least[n], 0
        room = size[cross] - 2 * padding[cross]
        across = [_fixed(child, cross) for child in kept]
        narrow = tight[cross]
        needed = 2 * padding[cross] + (1 if None in across else 0)
        if needed > size[cross]:
            self.warn(
                box,
                f"needs {shown(needed)} pixels of {_SIDES[cross]} and has {shown(size[cross])}. "
                f"Remove {shown(needed - size[cross])} pixels.",
            )
            room, narrow = max([1, *(_natural(child, cross, main) for child in kept)]), True
        places = []
        position = origin[main] + padding[main]
        for child, (fixed, _), length, side in zip(kept, specs, lengths, across, strict=True):
            start, side = self.across(child, cross, origin[cross] + padding[cross], room, side, box)
            corner = (position, start) if main == 0 else (start, position)
            wide, high = (length, side) if main == 0 else (side, length)
            flags = (short and fixed is None, narrow)
            places.append(
                _Slot(
                    (corner, (wide, high)),
                    (corner[0] + wide, corner[1] + high),
                    flags if main == 0 else (flags[1], flags[0]),
                )
            )
            position += length + gap
        placed = iter(places)
        return [None if extent is None else next(placed) for extent in extents]

    def across(
        self,
        node: Node,
        axis: int,
        start: int,
        room: int,
        fixed: int | None,
        box: Box,
        told: bool = False,
    ) -> _Pair:
        """Return the position and the size of *node* in *room* pixels of *box*.

        *told* says that a warning about *box* covers what does not fit.
        """
        if fixed is None:
            if (fixed := _least(node, axis)) <= room:
                return start, room
        if fixed > room:
            where = f"its cell in {name_of(box)}" if box.kind == "grid" else name_of(box)
            if not told:
                self.warn(
                    node,
                    f"needs {shown(fixed)} pixels of {_SIDES[axis]} and {where} has {shown(room)}. "
                    f"Remove {shown(fixed - room)} pixels.{'' if axis else _narrower([node])}",
                    full=True,
                )
            return start, fixed
        align = getattr(node.options, _ALIGN[axis]) or _ALIGN_DEFAULT[axis]
        if align == "center":
            start += (room - fixed) // 2
        elif align in ("right", "bottom"):
            start += room - fixed
        return start, fixed

    def tracks(self, box: Box, name: str, value: object, default: int) -> list[_Spec]:
        """Return the columns or rows of a grid. *value* is a count or a list of tracks."""
        specs = _tracks(value, default)
        if specs is not None:
            return specs
        self.report(
            f"{name_of(box)} has {name}={shown(value)}. Use a count of 1 to {MAX_SIDE}, or a "
            'list such as ["120px", 1, 2].'
        )
        return [(None, 1)] * max(default, 1)

    def grid(
        self, box: Box, flow: list[Node], area: _Area, tight: _Flags
    ) -> tuple[list[_Slot], int]:
        """Return the place of each item of a grid, and the number of columns."""
        origin, size = area
        padding = self.pair(box, "padding", box.padding)
        gap = self.pair(box, "gap", box.gap)
        columns = self.tracks(box, "columns", box.columns, 1)
        needed_rows = -(-len(flow) // len(columns))
        rows = self.tracks(box, "rows", box.rows, needed_rows)
        cells = len(columns) * len(rows)
        if len(flow) > cells:
            self.warn(
                box,
                f"has {len(flow)} objects and {cells} cells. Add rows or columns, or remove objects.",
            )
        starts: list[list[int]] = []
        lengths: list[list[int]] = []
        short: list[list[bool]] = []
        #: For each column and each row, whether the warning about the grid is about its objects too.
        told: list[list[bool]] = []
        for axis, specs, what in ((0, columns, "columns"), (1, rows, "rows")):
            edges = 2 * padding[axis], gap[axis]
            length, less = self.split(
                box,
                axis,
                size[axis],
                edges,
                specs,
                _in_tracks(flow, columns, rows, axis),
                tight[axis],
                what,
            )
            cells = [
                (child, divmod(n, len(columns))[1 - axis])
                for n, child in enumerate(flow)
                if n < len(columns) * len(rows)
            ]
            small = not less and self.small_cells(
                box, axis, size[axis], edges, specs, length, cells
            )
            flags = [less and fixed is None for fixed, _ in specs]
            covered = [small and fixed is None for fixed, _ in specs]
            if axis == 1:
                # The objects without a cell go into rows below the grid, as high as its last row.
                more = max(0, needed_rows - len(rows))
                length += length[-1:] * more
                flags += flags[-1:] * more
                covered += [False] * more
            told.append(covered)
            position = origin[axis] + padding[axis]
            start = []
            for each in length:
                start.append(position)
                position += each + gap[axis]
            starts.append(start)
            lengths.append(length)
            short.append(flags)
        slots = []
        for index, child in enumerate(flow):
            row, column = divmod(index, len(columns))
            x, y = starts[0][column], starts[1][row]
            wide, high = lengths[0][column], lengths[1][row]
            left, width = self.across(child, 0, x, wide, _fixed(child, 0), box, told[0][column])
            top, height = self.across(child, 1, y, high, _fixed(child, 1), box, told[1][row])
            slots.append(
                _Slot(
                    ((left, top), (width, height)),
                    (x + wide, y + high),
                    (short[0][column], short[1][row]),
                )
            )
        return slots, len(columns)

    def small_cells(
        self,
        box: Box,
        axis: int,
        has: int,
        edges: _Pair,
        specs: Sequence[_Spec],
        lengths: Sequence[int],
        cells: Sequence[tuple[Node, int]],
    ) -> bool:
        """Warn about the grid *box* if several objects are larger than their cells. Return whether it did.

        *axis*, *has*, *edges* and *specs* are those of `split`, and *lengths* is what it returned. *cells* has each
        item with the number of its row or column.
        """
        needed = []
        for node, track in cells:
            if specs[track][0] is None:  # The caller chose the pixels of any other row or column.
                fixed = _fixed(node, axis)
                needed.append((_least(node, axis) if fixed is None else fixed, track, node))
        if sum(need > lengths[track] for need, track, _ in needed) < 2:
            return False
        padding, gap = edges
        # The rows divide the space by weight, so the item that needs the most for each weight decides.
        share = max(-(-need // specs[track][1]) for need, track, _ in needed)
        total = sum(share * weight if size is None else size for size, weight in specs)
        most, _, largest = max(needed, key=lambda each: each[0])
        what = ("column", "row")[axis]
        items = f"the {len(specs)} {what}s need" if len(specs) > 1 else f"the {what} needs"
        example = (
            f" The {('widest', 'highest')[axis]} object is {_words(largest)} with {shown(most)}."
        )
        text = _needs(axis, has, items, total, gap * (len(specs) - 1), padding, example)
        if axis and box.rows is None:
            # Each row has the same height, so the number of rows that fit does not depend on which ones stay.
            fits = (has - padding + gap) // (share + gap)
            if 0 < fits < len(specs):
                rows = f"{fits} of its {len(specs)} rows fit{'s' * (fits == 1)}"
                text += f" Only {rows}. You can put the others on another screen."
        self.warn(box, text + ("" if axis else _narrower([largest])), full=True)
        return True

    def stack(self, box: Box, flow: list[Node], area: _Area) -> list[_Slot]:
        """Return the place of each item of a stack. All of them have the same."""
        origin, size = area
        wide, high = (
            max([size[n], *(self.across(node, n, 0, size[n], None, box)[1] for node in flow)])
            for n in (0, 1)
        )
        for node in flow:
            self.stacks[id(node)] = len(self.found) - 1
            for side, pixels in zip(_SIDES, (wide, high), strict=True):
                if (own := getattr(node.options, side)) not in (None, pixels):
                    self.warn(
                        node,
                        f"has {side}={shown(own)}, and its stack gives every object {pixels} pixels of "
                        f"{side}. Remove {side}=, or set it on the stack.",
                    )
        end = origin[0] + wide, origin[1] + high
        return [_Slot((origin, (wide, high)), end, (False, False))] * len(flow)

    def exact(self, node: Node, box: Box, area: _Area) -> _Area:
        """Return the area of an item with `at`. If a value is not allowed, report it."""
        at = node.options.at
        if box.kind == "title bar":
            reason = REFUSED_OPTIONS[box.kind]["at"]
            self.report(f"{name_of(node)} has at=. {reason} Remove at=.")
            return _ROOMY_AREA
        if not (
            isinstance(at, tuple)
            and len(at) == 4
            and all(type(value) is int for value in at)
            and min(at[2:]) >= 1
        ):
            self.report(
                f"{name_of(node)} has at={shown(at)}. Use (x, y, width, height) in whole pixels, with "
                "a width and height of 1 or more."
            )
            # Check the values inside it, in a space that everything fits in.
            return _ROOMY_AREA
        origin, size = area
        for axis in (0, 1):
            start, end = at[axis], at[axis] + at[axis + 2]
            if start < 0:
                self.report(
                    f"{name_of(node)} starts at {_AXES[axis]} = {shown(start)}. It must be 0 or more."
                )
            if end > size[axis]:
                extent = "wide" if axis == 0 else "high"
                if box.kind == "screen" and axis == 1 and origin[1] > 0:
                    tail = f". The area below the title bar is {size[axis]} pixels {extent}."
                elif box.kind == "screen":
                    tail = f". The panel is {size[axis]} pixels {extent}."
                else:
                    tail = f" in {name_of(box)}. The {box.kind} is {size[axis]} pixels {extent}."
                self.warn(node, f"ends at {_AXES[axis]} = {shown(end)}{tail}")
        return (origin[0] + at[0], origin[1] + at[1]), (at[2], at[3])

    def check_edges(self) -> None:
        """Report each object that ends at a position that a project file cannot hold."""
        for found in self.found:
            end = max(map(sum, zip(*found.area, strict=True)))
            if end <= MAX_SIDE or id(found.node) in self.lost or not isinstance(found.node, Leaf):
                continue
            self.lost.add(id(found.node))
            self.report(
                f"{name_of(found.node)} ends at the position {shown(end)}. A project file holds "
                f"positions up to {MAX_SIDE}."
            )

    def check_names(self, reserved: Sequence[str]) -> None:
        # C-more may not tell names apart that differ only in the case of their letters.
        taken = {name.casefold(): "an object that the screen adds itself" for name in reserved}
        for found in self.found:
            node = found.node
            if not isinstance(node, Leaf) or not isinstance(node.name, str):
                continue
            key = node.name.casefold()
            if key in taken:
                self.refused.add(id(node))
                self.report(
                    f"{name_of(node)} has name={shown(node.name)}. That is the name of {taken[key]}."
                )
            else:
                taken[key] = name_of(node)

    def check_overlaps(self) -> None:
        whole = [
            # The panel of a group stands for the group, one position lower. An object stands for its
            # stack.
            (
                found,
                (
                    *found.groups,
                    index - (found.part == "panel") if found.stack is None else found.stack,
                ),
            )
            for index, found in enumerate(self.found)
            if id(found.node) not in self.lost and isinstance(found.node, Leaf)
        ]
        leaves, places = [], {}
        for index, (found, chain) in enumerate(whole):
            for part in _split(found):
                leaves.append((part, chain))
                # As in `drawing_order`.
                places[id(part)] = (found.tops, index + getattr(found.node, "moved", 0))
        pairs = [
            (earlier, later, chain, other, index, before, over)
            for index, (later, chain) in enumerate(leaves)
            for before, (earlier, other) in enumerate(leaves[:index])
            if (over := _overlap(earlier, later)) is not None
            and not never_both(earlier.node, later.node)
        ]
        built: dict[int, StyledObject | None] = {}

        def made_of(found: _Found) -> StyledObject | None:
            if id(found) not in built:
                built[id(found)] = _made(found)
            return built[id(found)]

        def can_press(one: _Found, two: _Found) -> bool:
            """Return whether an operator can press both objects in one place."""
            lower, upper = made_of(one), made_of(two)
            return bool(lower and upper and press_both(lower, upper, micro=self.micro))

        # The lower and the upper object of each pair, by the chains of the later and the earlier one.
        spots: dict[tuple[tuple[int, ...], tuple[int, ...]], list[tuple[_Found, _Found]]] = {}
        if not self.micro:
            # A stack and another object have one warning, about the first pair that needs one. So a pair with a Stop
            # below comes before the other pairs of the same two, and first the pair where a press misses the Stop.
            # On a C-more Micro, `Pair.stops` names each Stop.
            starts: dict[tuple[int, ...], int] = {}
            for index, (_, chain) in enumerate(leaves):
                starts.setdefault(chain, index)

            def turn(pair: tuple[Any, ...]) -> tuple[int, int, int]:
                earlier, later, chain, other, *_ = pair
                low, high = sorted((earlier, later), key=lambda found: places[id(found)])
                rank = 2 if not _is_stop(low.node) else 0 if can_press(low, high) else 1
                return starts[chain], starts[other], rank

            pairs.sort(key=turn)
            for earlier, later, chain, other, *_ in pairs:
                low, high = sorted((earlier, later), key=lambda found: places[id(found)])
                spots.setdefault((chain, other), []).append((low, high))

        def presses(
            low: _Found, high: _Found, about: Node, others: Sequence[tuple[_Found, _Found]]
        ) -> str:
            """Return which object a press works, for the pair that a warning names and for the *others* there.

            *about* is the object that has the warning.
            """
            says = []
            if own := can_press(low, high):
                says.append(f"A press there works only {name_beside(high.node, about)}. ")
            # The first sentence is true of each pair with the same upper object.
            if both := [
                each for each in others if can_press(*each) and not (own and each[1] is high)
            ]:
                lower, upper = (name_beside(each.node, about) for each in both[0])
                says.append(f"{press_text(f'where {upper} lies above {lower}', len(both) - 1)} ")
            return "".join(says)

        reported: set[tuple[int, int]] = set()
        order = sorted(range(len(leaves)), key=lambda n: places[id(leaves[n][0])])
        drawn = {index: n for n, index in enumerate(order)}
        shared: dict[tuple[int, int], Pair] = {}
        objects: dict[int, StyledObject] = {}
        behind: dict[int, str] = {}
        # The number in `drawn` of the panel of each group, by the position of the group in the tree.
        groups: dict[int, int] = {}
        for index, (found, chain) in enumerate(leaves if self.micro else ()):
            if found.part == "panel" and (backdrop := _made(found)):
                groups[chain[-1]] = drawn[index]
                objects[drawn[index]] = backdrop

        def standing_for(index: int, chain: tuple[int, ...], other: tuple[int, ...]) -> int:
            """Return the number of a leaf, or that of the panel of a group with the leaf and without the other one."""
            apart = next((a for a, b in zip(chain, other, strict=False) if a != b), None)
            return drawn[index] if apart is None else groups.get(apart, drawn[index])

        def advised(
            earlier: _Found, later: _Found, chain: tuple[int, ...], other_chain: tuple[int, ...]
        ) -> tuple[_Found, _Found, str]:
            """Return the object that a message names first, the other one, and what to do about the two."""
            lower, upper = sorted((earlier, later), key=lambda found: places[id(found)])
            # Name the object with `at` first, because the caller can move it.
            first, second, chains = later, earlier, (chain, other_chain)
            if first.node.options.at is None and second.node.options.at is not None:
                first, second, chains = second, first, (other_chain, chain)
            # An object rises with all its parts, or with its stack.
            one, two = ([part for part, own in leaves if own == each] for each in chains)
            rising = [first] if _can_rise(first, chains[0][-1], one, two) else []
            if _can_rise(second, chains[1][-1], two, one):
                rising.append(second)
            position = (upper if _hides(upper, lower) else lower).stack
            stack = None if position is None else self.found[position]
            advice = _overlap_advice(lower, upper, first, rising, stack)
            if self.micro and _hides(upper, lower) and (shape := _made(upper)):
                # Behind the others too, a C-more Micro may have to draw this shape again.
                if may_cover_later(shape) and advice.endswith("lies behind."):
                    if not has_fill(shape):
                        advice = "Move one of them."
                    else:
                        advice += ' Then also pass settings={"fill": False} to it, because it has a visible=.'
            return first, second, advice

        def share_parts(one: int, two: int) -> bool:
            """Return whether an object of each group or stack has a `Pair` with one of the other, by their positions."""
            for first, second in product(
                *([p for p, own in leaves if n in own] for n in (one, two))
            ):
                low, high = sorted((first, second), key=lambda found: places[id(found)])
                over, lower, upper = _overlap(low, high), _made(low), _made(high)
                if (
                    over is None
                    or lower is None
                    or upper is None
                    or never_both(low.node, high.node)
                ):
                    continue
                if pair_in({0: lower, 1: upper}, 0, 1, over, micro=True):
                    return True
            return False

        # Each group, and an object that overlaps the objects in it. `place_warnings` has the warning for these.
        apart: set[tuple[int, int]] = set()
        # The panel of a group comes before its objects. So an object that overlaps the group has one
        # problem, and not one for each object in the group.
        for earlier, later, chain, other_chain, number, other_number, over in pairs:
            if other_chain[-1] in later.groups:
                continue
            lower, upper = sorted((earlier, later), key=lambda found: places[id(found)])
            covers = _hides(upper, lower)
            if any((a, b) in reported for a in other_chain for b in chain):
                continue
            made = made_of(lower), made_of(upper)
            # The label of a group that has the other object too gets its own warning.
            own_label = (
                earlier.part == "label" and other_chain[:-1] == chain[: len(other_chain) - 1]
            ) or (later.part == "label" and chain[:-1] == other_chain[: len(chain) - 1])
            if self.micro and made[0] and made[1] and not own_label:
                low, high = sorted((drawn[number], drawn[other_number]))
                objects |= {low: made[0], high: made[1]}
                if pair := pair_in(objects, low, high, over, micro=True):
                    # A group and another object have one warning, so the panel stands for the objects in the group.
                    one = standing_for(number, chain, other_chain)
                    two = standing_for(other_number, other_chain, chain)
                    if drawn[number] == high:
                        one, two = two, one
                    size = _overlap(leaves[order[one]][0], leaves[order[two]][0])
                    if size is None:
                        # An object extends past its group, and only that part lies there.
                        one, two, size = pair[:3]
                    before = shared.get((one, two), Pair(one, two, size, None))
                    stops = (low,) if _is_stop(leaves[order[low]][0].node) else ()
                    shared[one, two] = before._replace(
                        pressed=pair.pressed or before.pressed, stops=(*before.stops, *stops)
                    )
                    if covers and high == two and high not in behind:
                        *_, advice = advised(earlier, later, chain, other_chain)
                        behind[high] = advice.removeprefix("Move one of them.").strip()
                    continue
                key = other_chain[-1], chain[-1]
                if "panel" in (lower.part, upper.part) and share_parts(*key):
                    apart.add(key)
                if any((a, b) in apart for a in other_chain for b in chain):
                    continue
            if chain == other_chain:
                continue
            allowed = earlier.tops != later.tops or _is_background(lower)
            advice = _state_advice(lower, upper, over)
            if allowed and not (covers or advice):
                continue
            reported.add((other_chain[-1], chain[-1]))
            size = f"{over[0]} x {over[1]} pixels"
            others = spots.get((chain, other_chain), [])
            if advice:
                pressed = presses(lower, upper, upper.node, others)
                self.warn(
                    upper.node,
                    f"overlaps {name_beside(lower.node, upper.node)} by {size}. {pressed}{advice}",
                )
                continue
            if "label" in (lower.part, upper.part):
                label, other = (lower, upper) if lower.part == "label" else (upper, lower)
                advice = "Move it below the label."
                if other.node.options.at is not None:
                    end = label.area[0][1] + label.area[1][1] - other.inside[0][1]
                    advice = f"Use a y of {end} or more in at=."
                name = name_beside(label.node, other.node)
                self.warn(other.node, f"covers {size} of the label of {name}. {advice}")
                continue
            first, second, advice = advised(earlier, later, chain, other_chain)
            pressed = presses(lower, upper, first.node, others)
            self.warn(
                first.node,
                f"overlaps {name_beside(second.node, first.node)} by {size}. {pressed}{advice}",
            )

        def name_in(number: int, about: int) -> str:
            return name_beside(*(leaves[order[n]][0].node for n in (number, about)))

        stacked = [n for n, index in enumerate(order) if leaves[index][0].stack is not None]
        for (most, *_), text in place_warnings(
            shared.values(), objects, name_in, behind, stacked=stacked, groups=groups.values()
        ):
            self.warn(leaves[order[most]][0].node, text)


WINDOW_EDGE = 1
"""The pixels that the line around a window takes on each side."""


def window_size(
    window: tuple[int | None, int | None], bar: Box, box: Box, top: int, panel: PanelSize
) -> PanelSize:
    """Return the size of what a window shows: a title bar with the height *top*, and *box* below it.

    *window* has the outer width and height, or None. Without a number, the window has room for its
    objects, but it is never larger than *panel*.
    """
    places = [child.options.at for child in box.children if is_at(child.options.at)]
    wide, high = (
        max([_natural(box, axis, None), *(sum(at[axis::2]) for at in places if at)])
        for axis in (0, 1)
    )
    needed = max(wide, _natural(bar, 0, None)), high + top
    width, height = (
        (min(need + 2 * WINDOW_EDGE, most) if given is None else given) - 2 * WINDOW_EDGE
        for given, need, most in zip(window, needed, (panel.width, panel.height), strict=True)
    )
    return replace(panel, width=width, height=height)


def is_at(at: object) -> bool:
    return isinstance(at, tuple) and len(at) == 4 and all(type(value) is int for value in at)
