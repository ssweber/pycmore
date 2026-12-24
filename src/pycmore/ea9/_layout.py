"""Calculate the rectangles of a screen from rows, columns and grids.

``with`` blocks collect a tree of frozen records. `arrange` turns the tree and a rectangle
into the rectangle of each object::

    with panel(PANEL_7IN) as hmi:
        with screen(1, "Pumps"):
            with row():
                button("Run", grow=1)  # a function that calls `place`
                spacer()

    hmi.screens  # a tuple of `ScreenLayout`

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
not have. A shape and a group cannot use it to lie over a control or a text. On a C-more Micro, an
object may lie over a control or a text only if their conditions never show both. C-more draws a
later object above an earlier one, so ``on_top`` also changes the order of the objects of a screen:

- The objects with no ``on_top=True`` on them or around them come first.
- Then each outermost object or container that has ``on_top=True`` follows, with everything in
  it. Inside such a container the same two rules apply again.

In each group the order is that of the calls, except in a stack. Another overlap is an error on a C-more Micro, and a
warning on every other panel.

**stack.** A stack gives all its objects the rectangle of the largest one. Its first object lies on top, and
each one lies above those that follow it. A stack grows if one of its objects does.
A text or another object without a standard size gets the size of the others.

**A shape behind objects.** A shape, such as a box, may lie behind other objects if you place the
shape itself with ``at=`` and call it before them. A shape without ``at=`` may not. A shape
may never lie over a control or a text, not even with ``on_top=True``. On a C-more Micro, a shape
with a fill or a condition may not lie behind other objects.

**The title bar.** The title bar of a screen places its items from left to right, as a row does. The title
comes first, then the objects of each `title_bar` block, and then the buttons that `screen` adds.

**group.** A group is a column with a panel behind its objects and a label as its first item. The
panel fills the rectangle of the group. The objects inside do not overlap the panel. For an object
outside, the group counts as one object. A group may never lie over a control or a text, not even
with ``on_top=True``.

**What does not fit.** Every object keeps its size, and pycmore builds the screen. If a row, a column
or a grid has too little space, its last objects extend past its right or bottom edge, never past the
left or the top. Then nothing in it grows. A growing object gets its standard size. A text gets the
width of its longest line, and another object without a standard size gets 1 pixel. A growing
spacer gets nothing. If something extends past its row, column, cell or group, the items that
follow it move, so that they do not overlap. An item with ``at=`` does not move and moves nothing.
`LayoutWarning` tells you about each of these, and about everything else that is only ugly or
hard to use, such as an object that is too small for a finger or an argument that has no effect.
`LayoutError` is for a value that is not allowed, and for a screen that would show something false.

**gap and padding.** ``gap`` is the space between two neighbors. ``padding`` is the space
inside the edge of a container. It is one number, or two: left and right, then top and
bottom. The gaps and the padding of a screen are 16 pixels, or 8 on a 4 inch panel, unless you choose them.

**with.** Use each call to `panel`, `screen`, `row`, `column`, `group` or `grid` in one ``with``
statement. When a screen or a panel closes, it reports each call in it that had no ``with``
statement. It also reports each block in it that was still open, that ended because its
generator was closed, or that ended before a block that was opened after it. If your own
exception ends a block, the block and everything in it are left out, and nothing is reported.
A call in the wrong place ends the panel. Its error also lists the problems of the calls before it,
except those that pycmore can find only when the blocks are closed, such as an overlap.
`row`, `column`, `group` and `grid` raise at once if no screen is open. If you call `screen` or
`panel` outside every block and forget ``with``, nothing reports it.
"""

from __future__ import annotations

import contextlib
import inspect
import re
import sys
import warnings
from collections import Counter
from collections.abc import Callable, Sequence
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from functools import partial
from itertools import accumulate
from operator import is_
from types import FrameType
from typing import Any, NamedTuple

from ._rect import NO_PLACE, Rect
from ._sizes import GAP, SMALL_GAP, TITLE_GAP, TOUCH, Size
from ._values import shown

# The largest coordinate that a screen holds.
_MAX_SIDE = 0x7FFF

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


class LayoutError(ValueError):
    """Raised when pycmore cannot build a screen, or a layout function is called in the wrong place."""

    def __init__(self, problems: Sequence[str]) -> None:
        self.problems = tuple(problems)
        super().__init__("\n".join(self.problems))
        #: The row, column, group or grid that the error ended, for the checks of what is in it.
        self.unfinished: tuple[Box, ...] = ()
        #: The blocks that were open when the error was raised.
        self.inside = _STACK.get()


class LayoutWarning(UserWarning):
    """Issued for each thing that does not fit, is hard to use, has no effect or gets another frame.

    pycmore builds the panel all the same. To get an error instead, call
    ``warnings.simplefilter("error", LayoutWarning)``.
    """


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


_NOWHERE = Source("?", 0)
#: The call that a warning is about, and the text.
Warned = tuple[Source, str]


@dataclass(frozen=True)
class PanelSize:
    """The size of a panel in pixels, and the smallest size that an operator can press.

    `micro` says that the panel is a C-more Micro. Two objects that can show at the same time may not
    overlap there, also not with ``on_top=True``. Only a group, or a shape without a fill or a
    condition, may lie behind other objects.

    `small` says that the objects, the gaps and the fonts are those for a 4 inch panel, which are smaller.
    pycmore does not guess that from the number of pixels.
    """

    width: int
    height: int
    touch: int = TOUCH
    micro: bool = False
    small: bool = False

    @property
    def portrait(self) -> PanelSize:
        """This panel in portrait, such as ``PANEL_10IN.portrait``."""
        if not (_is_whole(self.width, 1) and _is_whole(self.height, 1)):
            return self  # `panel` names the mistake.
        short, long = sorted((self.width, self.height))
        return replace(self, width=short, height=long)


PANEL_4IN = PanelSize(480, 272, small=True)
"""The CM5-T4W, a 4 inch panel of 480 x 272 pixels, in landscape."""
PANEL_7IN = PanelSize(800, 480)
"""The CM5-T7W, a 7 inch panel of 800 x 480 pixels, in landscape."""
PANEL_10IN = PanelSize(1024, 600)
"""The CM5-T10W, a 10 inch panel of 1024 x 600 pixels, in landscape."""
PANEL_12IN = PanelSize(1280, 800)
"""The CM5-T12W, a 12 inch panel of 1280 x 800 pixels, in landscape."""
PANEL_15IN = PanelSize(1366, 768)
"""The CM5-T15W, a 15 inch panel of 1366 x 768 pixels, in landscape."""
PANEL_22IN = PanelSize(1920, 1080)
"""The CM5-T22W, a 22 inch panel of 1920 x 1080 pixels, in landscape."""
PANEL_RHMI = PanelSize(1920, 1080)
"""The CM5-RHMI, which has no screen of its own. A project for it has 1920 x 1080 pixels."""
CM5_PANELS = (PANEL_4IN, PANEL_7IN, PANEL_10IN, PANEL_12IN, PANEL_15IN, PANEL_22IN, PANEL_RHMI)
RHMI_SIZES = ((1280, 800), (1280, 720), (1024, 768), (720, 480), (640, 480))
"""What else a CM5-RHMI project can have if C-more 9.03 converted it from an EA9-RHMI project."""
PANEL_EA3_4IN = PanelSize(480, 272, micro=True, small=True)
"""The EA3-T4CL, a C-more Micro of 480 x 272 pixels, in landscape. `write_micro` writes its screens."""
PANEL_EA3_6IN = PanelSize(320, 240, touch=40, micro=True, small=True)
"""The EA3-T6CL, a C-more Micro of 320 x 240 pixels, in landscape. `write_micro` writes its screens.

Its pixels are almost twice as large as those of the EA3-T4CL, so it has the sizes for a 4 inch panel. The
smallest side of a control is 40 pixels here, about 14 mm. 60 pixels of the EA3-T4CL are about 12 mm. These
numbers are calculated from the size of the display. Nobody has tried them on a panel."""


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
    `in_front` is for an error about an object above this one. It says why ``on_top=True`` does not
    allow that, and is empty if it does.
    `refused` says that the panel does not have the kind, so the caller must remove the object.
    `arrange` then reports `problems` and calculates the layout without the object.
    `warnings` are about the arguments, like `problems`, but the object is built all the same.
    `condition` is a `Visibility` if the object shows only while that is true.
    `narrower` returns what the user can do so that the object needs less width, as the ends of sentences.
    `moved` is by how many places C-more draws the object later than the order of the calls says. A
    `stack` sets it, because its first object lies on top.
    """

    make: Callable[[Rect], object]
    kind: str
    size: Size
    pressable: bool
    text: str | None = None
    tag: str | None = None
    options: Options = field(default_factory=Options)
    source: Source = _NOWHERE
    name: str | None = None
    problems: tuple[str, ...] = ()
    parts: tuple[int, int] = (1, 1)
    spans: int | None = None
    shape: bool = False
    inside: Callable[[int, int], tuple[int, int]] | None = None
    fault: Callable[[int, int, int], tuple[str | None, str | None]] | None = None
    in_front: str = ""
    refused: bool = False
    least: int = 1
    any_type: bool = False
    warnings: tuple[str, ...] = ()
    condition: Any = None
    moved: int = 0
    narrower: Callable[[], list[str]] | None = None


@dataclass(frozen=True)
class Spacer:
    """Empty space."""

    options: Options = field(default_factory=Options)
    source: Source = _NOWHERE


@dataclass(frozen=True)
class Box:
    """A screen, row, column, group, grid or stack.

    `columns` and `rows` are for a grid only. `backdrop` is the object behind the items of a group.
    """

    kind: str
    children: tuple[Leaf | Spacer | Box, ...] = ()
    gap: int | tuple[int, int] = GAP
    padding: int | tuple[int, int] = 0
    columns: int | Sequence[int | str] = 1
    rows: int | Sequence[int | str] | None = None
    options: Options = field(default_factory=Options)
    source: Source = _NOWHERE
    backdrop: Leaf | None = None


Node = Leaf | Spacer | Box


@dataclass(frozen=True)
class Placed:
    """An item of the tree, its rectangle and the rectangle of its container."""

    node: Node
    rect: Rect
    inside: Rect
    #: The position in the tree of each container that has `on_top` and holds the item, the
    #: outermost first. The position of the item follows if it has `on_top` itself.
    on_top: tuple[int, ...] = ()


@dataclass(frozen=True)
class ScreenLayout:
    """The objects that the `make` functions of one `screen` block returned.

    The objects are in the order of `drawing_order`.
    """

    number: int
    title: str
    objects: tuple[object, ...]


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
    #: "panel" for the panel of a group, "label" for its label, and "" for every other item.
    part: str = ""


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


def _one_line(text: object) -> str:
    # Half of a surrogate pair and a control character cannot be printed, so each is shown as
    # an escape.
    printable = str(text).encode("utf-8", "backslashreplace").decode("utf-8")
    printable = _CONTROLS.sub(lambda found: f"\\x{ord(found[0]):02x}", printable)
    return "\\n".join(printable.splitlines())


def _words(node: Node) -> str:
    """Return the kind of *node*, and its text and its tag if it has them."""
    if isinstance(node, Leaf):
        words = [node.kind]
        if node.text is not None:
            words.append(f'"{_one_line(node.text)}"')
        if node.tag:
            words.append(f"({_one_line(node.tag)})")
        return " ".join(words)
    if isinstance(node, Box) and node.backdrop is not None:
        return _words(node.backdrop)
    return f"the {node.kind if isinstance(node, Box) else 'spacer'}"


def _name(node: Node) -> str:
    return f"{_words(node)} at {node.source}"


def _never_both(node: Node, other: Node) -> bool:
    """Return True if the conditions of the two objects never show both."""
    one, two = (each.condition if isinstance(each, Leaf) else None for each in (node, other))
    return one is not None and two is not None and one.never_with(two)


def warning(node: Node, text: str) -> Warned:
    """Return the warning that *node* and then *text* say."""
    # Python prints the file and the line of `source` before the text.
    return node.source, f"{_words(node)}{node.source.notes} {text}"


def _is_background(node: Node) -> bool:
    """Return True if *node* is a shape that the caller placed with `at`."""
    return isinstance(node, Leaf) and node.shape and node.options.at is not None


def _is_shape(found: _Found) -> bool:
    """Return True for a shape and for the panel of a group."""
    return found.part == "panel" or (isinstance(found.node, Leaf) and found.node.shape)


def _overlap_advice(lower: _Found, upper: _Found, first: Node, *, covers: bool) -> str:
    """Return what to do about two objects that overlap.

    The advice never leads to a shape or a group over a control. *first* is the object that the
    message names first. *covers* says that *upper* is a shape or a group that hides *lower*.
    """
    shape = upper if covers else lower
    if shape.part != "panel" and _is_shape(shape):
        assert isinstance(shape.node, Leaf)
        kind = shape.node.kind
        steps = [] if _is_background(shape.node) else [f"place the {kind} itself with at="]
        if covers:
            steps.append(f"call {kind}() first")
        if covers and upper.tops != lower.tops:
            steps.append("remove on_top=True")
        *some, last = steps
        listed = f"{', '.join(some)} and {last}" if some else last
        return f"Move one of them. Or {listed}, so that the {kind} lies behind."
    if isinstance(lower.node, Leaf) and lower.node.in_front and not _is_shape(lower):
        return f"Move one of them. {lower.node.in_front}"
    if _is_shape(lower) or _is_shape(upper):
        return "Move one of them."
    assert isinstance(first, Leaf)
    return (
        "Move one of them. If visible= never shows both at the same time, set on_top=True on the "
        f"{first.kind}."
    )


def _main_axis(box: Box) -> int | None:
    """Return 0 for a row or a title bar, 1 for a column, a group or a screen, and otherwise None."""
    return {"row": 0, "title bar": 0, "grid": None, "stack": None}.get(box.kind, 1)


def _is_whole(value: object, least: int) -> bool:
    return type(value) is int and value >= least


def _explicit(node: Node, axis: int) -> int | None:
    value = getattr(node.options, _SIDES[axis])
    # `_Solver.check_options` reports a value that is not allowed.
    return value if _is_whole(value, 1) else None


def _sides(value: object) -> _Pair | None:
    """Return a number or two numbers as (horizontal, vertical), or None if not allowed."""
    values: tuple[Any, ...] = value if isinstance(value, tuple) else (value, value)
    if len(values) == 2 and all(_is_whole(v, 0) for v in values):
        return values[0], values[1]
    return None


def _grow(node: Node) -> int | None:
    # `_Solver.check_options` reports a value that is not allowed.
    return node.options.grow if _is_whole(node.options.grow, 0) else None


def _standard(node: Leaf, axis: int) -> int | None:
    # `_Solver.check_options` reports a standard size that is not allowed.
    value = node.size[axis]
    return value if _is_whole(value, 1) else None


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
        standard = _standard(node, axis)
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
    edges = 2 * (_sides(box.padding) or (0, 0))[axis]
    if box.kind == "stack" or _main_axis(box) == 1 - axis:
        return max(sizes, default=0) + edges
    return sum(sizes) + (_sides(box.gap) or (0, 0))[axis] * max(len(sizes) - 1, 0) + edges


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
    return _standard(node, axis) if isinstance(node, Leaf) else None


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
    if isinstance(value, int) and _is_whole(value, 1) and value <= _MAX_SIDE:
        return [(None, 1)] * value
    if not isinstance(value, list | tuple) or not value:
        return None
    specs: list[_Spec] = []
    for track in value:
        if _is_whole(track, 1):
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
        return spans or _standard(node, axis) or (1 if axis else node.least)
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
    return "".join(
        f" To make {' and '.join(filter(None, (', '.join(names[:-1]), names[-1])))} narrower, {way}."
        for way, names in found.items()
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
        #: The position in the tree of the stack that an item is in, by the `id` of the item.
        self.stacks: dict[int, int] = {}

    def report(self, problem: str) -> None:
        self.problems.append(problem)

    def warn(self, node: Node, text: str) -> None:
        """Add the warning that *node* and then *text* say."""
        self.warnings.append(warning(node, text))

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
                    self.report(f"{_name(child)}: {problem}")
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
                self.item(child, child_area, area, (False, False), tops, groups)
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
            # The label of a group is its first item.
            part = "label" if box.backdrop is not None and child is box.children[0] else ""
            child_area = ((x + right, y + down), size)
            last = self.item(child, child_area, area, child_tight, tops, groups, part)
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
        if isinstance(gap, int) and _is_whole(gap, 0):
            return gap
        self.report(f"{_name(box)} has gap={shown(gap)}. Use a whole number of 0 or more.")
        return 0

    def item(
        self,
        node: Node,
        area: _Area,
        inside: _Area,
        tight: _Flags,
        tops: tuple[int, ...],
        groups: tuple[int, ...],
        part: str = "",
    ) -> _Pair:
        """Add *node* to `found` with what is in it, and return its end as `box` does."""
        end = area[0][0] + area[1][0], area[0][1] + area[1][1]
        if node.options.on_top is True:
            # The number of items before this one is its position in the tree.
            tops = (*tops, len(self.found))
        position = len(self.found)
        self.found.append(_Found(node, area, inside, tops, groups, part))
        for text in node.warnings if isinstance(node, Leaf) else ():
            self.warn(node, text)
        if isinstance(node, Box):
            if node.backdrop is not None:
                self.found.append(_Found(node.backdrop, area, inside, tops, groups, "panel"))
                groups = (*groups, position)
            last = self.box(node, area, tight, tops, groups)
            return max(end[0], last[0]), max(end[1], last[1])
        # An object with a refused value can get another size later. `check_edges` reports a size that no
        # project file can hold.
        if isinstance(node, Leaf) and id(node) not in self.refused and max(area[1]) <= _MAX_SIDE:
            self.check_size(node, *area[1])
        return end

    def check_size(self, node: Leaf, width: int, height: int) -> None:
        """Report why *node* cannot be *width* x *height* pixels, and warn if that is too small."""
        what = f"is {width} x {height} pixels."
        problem, flaw = node.fault(width, height, self.touch) if node.fault else (None, None)
        if problem:
            self.refused.add(id(node))
            self.report(f"{_name(node)} {what} {problem}")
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
        self.warn(
            node,
            f"{what} An object that an operator presses should be at least {self.touch} x "
            f"{self.touch} on this panel.",
        )

    def check_options(self, node: Node, parent: Box) -> None:
        options = node.options
        name = _name(node)
        if isinstance(node, Leaf):
            for problem in node.problems:
                self.report(f"{name}: {problem}")
        if parent.kind == "stack":
            if not isinstance(node, Leaf):
                self.report(
                    f"{name} is in a stack, which holds only objects, such as a lamp. Use one stack for "
                    "each spot."
                )
            for key in ("at", "on_top"):
                if getattr(options, key):
                    self.report(
                        f"{name} has {key}=. A stack puts all its objects in one spot, and decides "
                        f"which one is on top. Remove {key}=."
                    )
        for side in _SIDES:
            value = getattr(options, side)
            if value is not None and not _is_whole(value, 1):
                self.report(f"{name} has {side}={shown(value)}. Use a whole number of 1 or more.")
        grow = options.grow
        if grow is not None and not _is_whole(grow, 0):
            self.report(f"{name} has grow={shown(grow)}. Use a whole number of 0 or more.")
            grow = None
        if isinstance(node, Leaf):
            for side, standard in zip(_SIDES, node.size, strict=True):
                if standard is not None and not _is_whole(standard, 1):
                    self.report(
                        f"{name} has the standard {side} {shown(standard)}. Use None or a whole "
                        "number of 1 or more."
                    )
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
        if (sides := _sides(value)) is not None:
            return sides
        self.report(
            f"{_name(box)} has {name}={shown(value)}. Use a whole number of 0 or more, or two of "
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
            need = total + gaps + padding
            if need > has:
                needs = [f"the {what} need {shown(total)}", f"the gaps need {shown(gaps)}"]
                if padding:
                    needs.append(f"the padding needs {shown(padding)}")
                listed = f"{', '.join(needs[:-1])} and {needs[-1]}"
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
                self.warn(
                    box,
                    f"needs {shown(need)} pixels of {_SIDES[axis]} and has {shown(has)}. "
                    f"{listed[0].upper()}{listed[1:]}. Remove {shown(need - has)} pixels.{advice}",
                )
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
        self, node: Node, axis: int, start: int, room: int, fixed: int | None, box: Box
    ) -> _Pair:
        """Return the position and the size of *node* in *room* pixels of *box*."""
        if fixed is None:
            if (fixed := _least(node, axis)) <= room:
                return start, room
        if fixed > room:
            where = f"its cell in {_name(box)}" if box.kind == "grid" else _name(box)
            self.warn(
                node,
                f"needs {shown(fixed)} pixels of {_SIDES[axis]} and {where} has {shown(room)}. "
                f"Remove {shown(fixed - room)} pixels.{'' if axis else _narrower([node])}",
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
            f"{_name(box)} has {name}={shown(value)}. Use a count of 1 to {_MAX_SIDE}, or a "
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
        for axis, specs, what in ((0, columns, "columns"), (1, rows, "rows")):
            length, less = self.split(
                box,
                axis,
                size[axis],
                (2 * padding[axis], gap[axis]),
                specs,
                _in_tracks(flow, columns, rows, axis),
                tight[axis],
                what,
            )
            flags = [less and fixed is None for fixed, _ in specs]
            if axis == 1:
                # The objects without a cell go into rows below the grid, as high as its last row.
                more = max(0, needed_rows - len(rows))
                length += length[-1:] * more
                flags += flags[-1:] * more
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
            left, width = self.across(child, 0, x, wide, _fixed(child, 0), box)
            top, height = self.across(child, 1, y, high, _fixed(child, 1), box)
            slots.append(
                _Slot(
                    ((left, top), (width, height)),
                    (x + wide, y + high),
                    (short[0][column], short[1][row]),
                )
            )
        return slots, len(columns)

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
            self.report(
                f"{_name(node)} has at=. The title bar places its objects from left to right. Remove at=."
            )
            return _ROOMY_AREA
        if not (
            isinstance(at, tuple)
            and len(at) == 4
            and all(type(value) is int for value in at)
            and min(at[2:]) >= 1
        ):
            self.report(
                f"{_name(node)} has at={shown(at)}. Use (x, y, width, height) in whole pixels, with "
                "a width and height of 1 or more."
            )
            # Check the values inside it, in a space that everything fits in.
            return _ROOMY_AREA
        origin, size = area
        for axis in (0, 1):
            start, end = at[axis], at[axis] + at[axis + 2]
            if start < 0:
                self.report(
                    f"{_name(node)} starts at {_AXES[axis]} = {shown(start)}. It must be 0 or more."
                )
            if end > size[axis]:
                extent = "wide" if axis == 0 else "high"
                if box.kind == "screen" and axis == 1 and origin[1] > 0:
                    tail = f". The area below the title bar is {size[axis]} pixels {extent}."
                elif box.kind == "screen":
                    tail = f". The panel is {size[axis]} pixels {extent}."
                else:
                    tail = f" in {_name(box)}. The {box.kind} is {size[axis]} pixels {extent}."
                self.warn(node, f"ends at {_AXES[axis]} = {shown(end)}{tail}")
        return (origin[0] + at[0], origin[1] + at[1]), (at[2], at[3])

    def check_edges(self) -> None:
        """Report each object that ends at a position that a project file cannot hold."""
        for found in self.found:
            end = max(map(sum, zip(*found.area, strict=True)))
            if end <= _MAX_SIDE or id(found.node) in self.lost or not isinstance(found.node, Leaf):
                continue
            self.lost.add(id(found.node))
            self.report(
                f"{_name(found.node)} ends at the position {shown(end)}. A project file holds "
                f"positions up to {_MAX_SIDE}."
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
                    f"{_name(node)} has name={shown(node.name)}. That is the name of {taken[key]}."
                )
            else:
                taken[key] = _name(node)

    def check_overlaps(self) -> None:
        leaves = [
            # The panel of a group stands for the group, one position lower. An object stands for its
            # stack.
            (
                found,
                (*found.groups, self.stacks.get(id(found.node), index - (found.part == "panel"))),
            )
            for index, found in enumerate(self.found)
            if id(found.node) not in self.lost and isinstance(found.node, Leaf)
        ]
        pairs = [
            (earlier, later, chain, other)
            for index, (later, chain) in enumerate(leaves)
            for earlier, other in leaves[:index]
        ]
        reported: set[tuple[int, int]] = set()
        # The panel of a group comes before its objects. So an object that overlaps the group has one
        # problem, and not one for each object in the group.
        for earlier, later, chain, other_chain in pairs:
            over = [
                min(
                    earlier.area[0][axis] + earlier.area[1][axis],
                    later.area[0][axis] + later.area[1][axis],
                )
                - max(earlier.area[0][axis], later.area[0][axis])
                for axis in (0, 1)
            ]
            if min(over) <= 0 or other_chain[-1] in later.groups or chain == other_chain:
                continue
            if self.micro and _never_both(earlier.node, later.node):
                continue
            # As in `drawing_order`.
            lower, upper = sorted((earlier, later), key=lambda found: found.tops)
            covers = _is_shape(upper) and (lower.part == "panel" or not _is_shape(lower))
            # On a C-more Micro, `on_top` does not allow an object above a control or a text.
            hidden = self.micro and earlier.tops != later.tops and not _is_shape(lower)
            allowed = earlier.tops != later.tops or _is_background(lower.node)
            if allowed and not (covers or hidden):
                continue
            if any((a, b) in reported for a in other_chain for b in chain):
                continue
            reported.add((other_chain[-1], chain[-1]))
            size = f"{over[0]} x {over[1]} pixels"
            if "label" in (lower.part, upper.part):
                label, other = (lower, upper) if lower.part == "label" else (upper, lower)
                advice = "Move it below the label."
                if other.node.options.at is not None:
                    end = label.area[0][1] + label.area[1][1] - other.inside[0][1]
                    advice = f"Use a y of {end} or more in at=."
                self.overlap(
                    other.node, f"covers {size} of the label of {_name(label.node)}. {advice}"
                )
                continue
            # Name the object with `at` first, because the caller can move it.
            first, second = later.node, earlier.node
            if first.options.at is None and second.options.at is not None:
                first, second = second, first
            self.overlap(
                first,
                f"overlaps {_name(second)} by {size}. "
                f"{_overlap_advice(lower, upper, first, covers=covers)}",
            )

    def overlap(self, node: Node, text: str) -> None:
        """Warn that *node* overlaps another object. On a C-more Micro, report it.

        EA1-PGM says that such objects may not work on the panel.
        """
        if self.micro:
            self.report(f"{_name(node)} {text}")
        else:
            self.warn(node, text)


# The `with` blocks.


@dataclass
class _Open:
    """A block that is open. `screens` is for a panel only."""

    kind: str
    size: PanelSize
    gap: int
    padding: int | tuple[int, int]
    children: list[Node] = field(default_factory=list)
    screens: list[Any] = field(default_factory=list)
    #: The problems and the numbers of the screens that have closed. For a panel only.
    problems: list[str] = field(default_factory=list)
    numbers: list[object] = field(default_factory=list)
    #: The warnings about the screens that have closed. For a panel only.
    warnings: list[Warned] = field(default_factory=list)
    #: What the function that called `panel` gave it.
    context: object = None
    #: `_Screen.known_as` of the screen. For a screen only.
    known_as: tuple[object, ...] = ()
    #: The calls in this block that no `with` statement has used.
    unopened: list[_Block] = field(default_factory=list)
    #: The blocks that a `with` statement opened in this one: the screens of a panel, or the
    #: rows, columns and grids of a screen. The rows, columns and grids of a screen share
    #: both lists with the screen.
    opened: list[_Block] = field(default_factory=list)
    #: The frame that has the body of the screen, while the screen is open.
    frame: FrameType | None = None
    #: The place of the call in the code of the caller.
    source: Source = _NOWHERE
    #: How many calls of each kind in the screen had each place in the source.
    calls: Counter[str] = field(default_factory=Counter)


_STACK: ContextVar[tuple[_Open, ...]] = ContextVar("pycmore_layout", default=())


def _line(frame: FrameType) -> str:
    return f"{frame.f_code.co_filename}:{frame.f_lineno}"


def _body(frame: FrameType) -> FrameType:
    """Return the frame with the body of a `with` statement that *frame* runs.

    A function that `contextlib.contextmanager` decorates runs the `with` statement and then
    yields. The body is in the code that called it.
    """
    while (
        frame.f_code.co_flags & inspect.CO_GENERATOR
        and frame.f_back is not None
        and frame.f_back.f_code.co_filename == contextlib.__file__
        and frame.f_back.f_back is not None
    ):
        frame = frame.f_back.f_back
    return frame


def _source(up: int, call_name: str) -> Source:
    """Return the line of the frame *up* levels above the caller of this function.

    In an open screen, the result can have notes in parentheses. ``called from`` names the
    line in the body of the screen that led to the call. ``call 2`` says that the screen
    reaches the same lines for a second call to *call_name*, as in a loop.
    """
    call = sys._getframe(up + 1)
    source = Source(call.f_code.co_filename, call.f_lineno)
    screen = next((block for block in _STACK.get() if block.frame is not None), None)
    if screen is None:
        return source
    notes = []
    frame = call
    while frame is not None and frame is not screen.frame:
        frame = frame.f_back
    if frame is not None and frame is not call:
        notes.append(f"called from {_line(frame)}")
    place_in_source = " ".join([str(source), *notes])
    counted = f"{call_name} {place_in_source}"
    screen.calls[counted] += 1
    if (number := screen.calls[counted]) > 1:
        notes.append(f"call {number}")
    return replace(source, notes=f" ({', '.join(notes)})") if notes else source


def context() -> object:
    """Return the *context* of the open panel, or None."""
    stack = _STACK.get()
    return stack[-1].context if stack else None


def is_small() -> bool:
    """Return True if the open panel is a 4 inch panel."""
    stack = _STACK.get()
    return bool(stack) and stack[-1].size.small


def is_micro() -> bool:
    """Return True if the open panel is a C-more Micro."""
    stack = _STACK.get()
    return bool(stack) and stack[-1].size.micro


def open_screen() -> tuple[object, ...]:
    """Return the number and the titles of the open screen, or () if no screen is open."""
    return next((block.known_as for block in _STACK.get() if block.kind == "screen"), ())


def open_size() -> PanelSize:
    """Return the size of the open panel, or `PANEL_7IN` if no panel is open."""
    stack = _STACK.get()
    return stack[-1].size if stack else PANEL_7IN


def container() -> str | None:
    """Return the kind of the innermost open block, such as "row", or None."""
    stack = _STACK.get()
    return stack[-1].kind if stack else None


def in_title_bar() -> bool:
    """Return True if a `title_bar` block is open."""
    return any(block.kind == "title_bar" for block in _STACK.get())


def _inside() -> str:
    """Return a sentence with the innermost open block, or "" if there is none."""
    stack = _STACK.get()
    return f" It is inside {stack[-1].kind}() at {stack[-1].source}." if stack else ""


def _innermost(call: str, source: Source, *objects: Leaf) -> _Open:
    """Return the block that a call to *call* adds *objects* to."""
    stack = _STACK.get()
    if not stack or stack[-1].kind == "panel":
        own = [f"{_name(leaf)}: {problem}" for leaf in objects for problem in leaf.problems]
        raise LayoutError([f"{call}() at {source} must be called inside a screen() block.", *own])
    return stack[-1]


class _Block:
    """One call that a `with` statement must use, once.

    The `with` statement pushes an `_Open` on entry and removes it on exit.
    """

    def __init__(self, name: str, source: Source) -> None:
        self.name = name
        self.source = source
        self._open: _Open | None = None
        #: None until the block ends, "" if it ended as a `with` block does, and otherwise
        #: what went wrong.
        self._fault: str | None = None
        stack = _STACK.get()
        # Outside every block, nothing closes that could report a missing `with`.
        self._waiting = stack[-1].unopened if stack else None
        if self._waiting is not None:
            self._waiting.append(self)

    def _claim(self) -> None:
        """Note that a `with` statement uses the call, and refuse a second one."""
        if self._waiting is not None and self in self._waiting:
            self._waiting.remove(self)
        if self._open is not None:
            raise LayoutError(
                [
                    f"{self.name}() at {self.source} was already used in a with statement. Call "
                    f"{self.name}() again for each with statement."
                ]
            )

    def _push(self, block: _Open) -> None:
        self._open = block
        block.source = self.source
        _STACK.set((*_STACK.get(), block))

    def _end(self, kind: object, *, holds_blocks: bool) -> None:
        """Remove the block from the stack, and note how it ended.

        A screen or a panel *holds_blocks*. It also removes the blocks that are still open
        inside it, and it reports them. A row, column or grid removes only itself, so that
        the blocks of other code stay open.
        """
        stack = _STACK.get()
        innermost = bool(stack) and stack[-1] is self._open
        for index, block in enumerate(stack):
            if block is self._open:
                after = () if holds_blocks else stack[index + 1 :]
                _STACK.set((*stack[:index], *after))
        if isinstance(kind, type) and issubclass(kind, GeneratorExit):
            self._fault = "was in a generator that was closed before the block ended"
        elif not holds_blocks and not innermost:
            self._fault = "ended while a block that was opened after it was still open"
        else:
            self._fault = ""

    def _lost(self, error: LayoutError | None) -> list[str]:
        """Return a problem for each call and block in this one that can lose objects.

        If an *error* ended this block, it can also leave a generator with an open block, or end the loop
        over `pages` that it was raised in. That is no problem then.
        """
        assert self._open is not None
        problems = [
            f'{call.name}() at {call.source} was never opened. Write "with {call.name}():".'
            for call in self._open.unopened
        ]
        for block in self._open.opened:
            if block._fault == "" or (block._fault is None and error):
                continue
            if block.name == "pages":
                if not (error and any(each is block._open for each in error.inside)):
                    problems.append(
                        f"pages() at {block.source}: the loop did not run to its end, so screens are "
                        "missing. Do not leave it with break, return or an exception."
                    )
                continue
            fault = block._fault or f"was still open when the {self.name} closed"
            problems.append(
                f"{block.name}() at {block.source} {fault}. Open each block with a with "
                "statement, and run a generator that has a with block to its end."
            )
        return problems


class _Panel(_Block):
    def __init__(
        self,
        size: PanelSize,
        gap: int,
        padding: int | tuple[int, int],
        source: Source,
        context: object,
    ) -> None:
        super().__init__("panel", source)
        self.context = context
        self.size = size
        self.gap = gap
        self.padding = padding
        self._screens: list[Any] = []
        self._warnings: list[Warned] = []

    @property
    def warnings(self) -> tuple[str, ...]:
        """The text of each `LayoutWarning` about the screens that have closed."""
        return tuple(text for _, text in self._warnings)

    def warn(self, text: str) -> None:
        """Add a warning about the call of `panel`."""
        self._warnings.append((self.source, text))

    @property
    def screens(self) -> tuple[Any, ...]:
        """The screens whose `screen` block closed without an error.

        Each is what the *finish* function of its screen returned.
        """
        return tuple(self._screens)

    def __enter__(self) -> _Panel:
        self._claim()
        if _STACK.get():
            raise LayoutError(
                [f"panel() at {self.source} cannot be inside another block.{_inside()}"]
            )
        self._push(
            _Open(
                "panel",
                self.size,
                self.gap,
                self.padding,
                screens=self._screens,
                warnings=self._warnings,
                context=self.context,
            )
        )
        return self

    def __exit__(self, kind: object, error: object, traceback: object) -> None:
        self._end(kind, holds_blocks=True)
        assert self._open is not None
        found = self._open.problems
        if kind is None or isinstance(error, LayoutError):
            # A call without `with` comes first, because it can be the reason for the others.
            ended = error if isinstance(error, LayoutError) else None
            problems = [*self._lost(ended), *found]
            if ended:
                problems += ended.problems
            try:
                for source, text in self._warnings:
                    warnings.warn_explicit(text, LayoutWarning, source.file, source.line)
            finally:
                # The error also comes if a filter turns the warnings into errors.
                if problems:
                    raise LayoutError(problems) from ended
        elif found and isinstance(error, Exception):
            error.add_note("\n".join(["The screens before this error have problems too:", *found]))


Finish = Callable[[int, str, tuple[Placed, ...], PanelSize, list[str], list[Warned]], object]
"""Return the screen. Add the problems and the warnings about its objects to the two lists. If there is a
problem, return None."""


WINDOW_EDGE = 1
"""The pixels that the line around a window takes on each side."""


def _window_size(
    window: tuple[int | None, int | None], bar: Box, box: Box, top: int, panel: PanelSize
) -> PanelSize:
    """Return the size of what a window shows: a title bar with the height *top*, and *box* below it.

    *window* has the outer width and height, or None. Without a number, the window has room for its
    objects, but it is never larger than *panel*.
    """
    places = [child.options.at for child in box.children if _is_at(child.options.at)]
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


def _is_at(at: object) -> bool:
    return isinstance(at, tuple) and len(at) == 4 and all(type(value) is int for value in at)


def _layout_screen(
    number: int,
    title: str,
    placed: tuple[Placed, ...],
    size: PanelSize,
    problems: list[str],
    warned: list[Warned],
) -> ScreenLayout | None:
    if problems:
        return None
    objects = tuple(p.node.make(p.rect) for p in drawing_order(placed) if isinstance(p.node, Leaf))
    return ScreenLayout(number, title, objects)


class _Screen(_Block):
    def __init__(
        self,
        number: int,
        title: str,
        gap: int | None,
        padding: int | tuple[int, int] | None,
        source: Source,
        top: int,
        reserved: Sequence[str],
        problems: Sequence[str],
        finish: Finish,
        bar: tuple[Sequence[Node], Sequence[Node]],
    ) -> None:
        super().__init__("screen", source)
        #: The texts of further warnings about the screen.
        self.flaws: list[str] = []
        self.top = top
        self.bar = bar
        self.reserved = reserved
        self.problems = problems
        self.finish = finish
        self.number = number
        self.title = title
        #: The number of the screen and the titles that find it.
        self.known_as: tuple[object, ...] = (number, title)
        self.gap = gap
        self.padding = padding
        #: The width and the height of a window, if this is the screen that a window shows. For one that is
        #: None, the objects decide.
        self.window: tuple[int | None, int | None] | None = None

    def __enter__(self) -> None:
        self._claim()
        stack = _STACK.get()
        if len(stack) != 1:
            forgotten = (
                "" if stack else ' No panel is open. Write "with panel(...):" around the screens.'
            )
            raise LayoutError(
                [
                    f"{self.name}() at {self.source} must be called directly inside a panel() block."
                    f"{_inside()}{forgotten}",
                    *(f"{self.name}() at {self.source}: {problem}" for problem in self.problems),
                ]
            )
        panel = stack[0]
        self._panel = panel
        panel.opened.append(self)
        body = sys._getframe(1)
        # The generator of `pages` runs the `with` statement, and the body is in the loop.
        body = body.f_back if self.name == "pages" else _body(body)
        self._push(
            _Open(
                "screen",
                panel.size,
                panel.gap,
                panel.padding,
                context=panel.context,
                known_as=self.known_as,
                frame=body,
            )
        )

    def __exit__(self, kind: object, error: object, traceback: object) -> None:
        self._end(kind, holds_blocks=True)
        block = self._open
        assert block is not None
        # The frame refers to this block through its local variables.
        block.frame = None
        # After a call in the wrong place, the checks still run for what came before it.
        ended = error if isinstance(error, LayoutError) else None
        if kind is not None and ended is None:
            return
        finished = ended is None
        problems = self._lost(ended)
        if not _is_whole(self.number, 1):
            problems.append(
                f"the screen at {self.source} has number={shown(self.number)}. Use a whole number of "
                "1 or more."
            )
        elif self.number in self._panel.numbers:
            problems.append(f"the screen at {self.source} has the number of an earlier screen.")
        self._panel.numbers.append(self.number)
        below: list[Node] = []
        in_bar = list(self.bar[0])
        for child in (*block.children, *(ended.unfinished if ended else ())):
            if not (isinstance(child, Box) and child.kind == "title_bar"):
                below.append(child)
                continue
            if self.top:
                in_bar += child.children
            else:
                # The layout checks the objects all the same, so that one error has all problems.
                below += child.children
                problems.append(
                    f"title_bar() at {child.source} is in a screen without a title bar. Remove "
                    "title_bar=False from the screen."
                )
        bar = Box("title bar", (*in_bar, *self.bar[1]), gap=TITLE_GAP, source=self.source)
        box = Box(
            "screen",
            tuple(below),
            gap=block.gap if self.gap is None else self.gap,
            padding=block.padding if self.padding is None else self.padding,
            source=self.source,
        )
        size, top = block.size, self.top
        if self.window:
            size = _window_size(self.window, bar, box, top, size)
        problems += [f"{self.name}() at {self.source}: {problem}" for problem in self.problems]
        if size.height <= top:
            problems.append(
                f"the screen at {self.source} has a title bar of {top} pixels, and the panel is "
                f"{size.height} pixels high. Set title_bar=False."
            )
            top = 0
        placed, found, warned = arrange(
            box,
            Rect(0, top, size.width, size.height - top),
            touch=size.touch,
            reserved=self.reserved,
            micro=size.micro,
            finished=finished,
            bar=(bar, Rect(0, 0, size.width, top)) if top else None,
        )
        problems += found
        title = f' "{_one_line(self.title)}"' if self.title else ""
        # `_one_line` cannot take the `str` of a number with too many digits.
        self.said = name = f"Screen {shown(self.number)}{title}"
        screen = self.finish(self.number, self.title, placed, size, problems, warned)
        if finished and not problems:
            self._panel.screens.append(screen)
        # The panel reports the problems of all its screens when it closes.
        self._panel.problems += [f"{name}: {problem}" for problem in problems]
        warned += [(self.source, text) for text in self.flaws]
        self._panel.warnings += [(source, f"{name}: {text}") for source, text in warned]


class _Container(_Block):
    def __init__(
        self,
        kind: str,
        options: Options,
        source: Source,
        gap: int | tuple[int, int] | None,
        padding: int | tuple[int, int],
        columns: int | Sequence[int | str] = 1,
        rows: int | Sequence[int | str] | None = None,
        *,
        backdrop: Leaf | None = None,
        first: tuple[Leaf, ...] = (),
        finish: Callable[[tuple[Node, ...]], tuple[Node, ...]] | None = None,
    ) -> None:
        # A call in the wrong place raises here, as the call for an object does.
        _innermost(kind, source, *first)
        super().__init__(kind, source)
        self.options = options
        self.gap = gap
        self.padding = padding
        self.columns = columns
        self.rows = rows
        self.backdrop = backdrop
        self.first = first
        #: Gets the items when the block closes, and returns those to place.
        self.finish = finish

    def __enter__(self) -> None:
        self._claim()
        parent = _innermost(self.name, self.source)
        if self.name == "title_bar" and parent.kind != "screen":
            raise LayoutError(
                [
                    f"title_bar() at {self.source} must be called directly inside a screen() block."
                    f"{_inside()}"
                ]
            )
        self._parent = parent
        parent.opened.append(self)
        self._earlier_calls = list(parent.unopened)
        self._push(
            _Open(
                self.name,
                parent.size,
                parent.gap,
                parent.padding,
                context=parent.context,
                unopened=parent.unopened,
                opened=parent.opened,
            )
        )

    def _forget_contents(self) -> None:
        """Remove the calls and the blocks that were made inside this block.

        Only for a block that the caller's exception ends while no block after it is open.
        """
        opened = self._parent.opened
        del opened[opened.index(self) + 1 :]
        self._parent.unopened[:] = [
            call for call in self._parent.unopened if call in self._earlier_calls
        ]

    def __exit__(self, kind: object, error: object, traceback: object) -> None:
        self._end(kind, holds_blocks=False)
        ended = error if isinstance(error, LayoutError) else None
        if kind is not None and ended is None:
            if not self._fault:
                self._forget_contents()
            return
        block = self._open
        assert block is not None
        children = (*self.first, *block.children, *(ended.unfinished if ended else ()))
        if self.finish and not ended:
            children = self.finish(children)
        box = Box(
            self.name,
            children,
            gap=block.gap if self.gap is None else self.gap,
            padding=self.padding,
            columns=self.columns,
            rows=self.rows,
            # Whether these two have an effect depends on all the items.
            options=replace(self.options, horizontal=None, vertical=None)
            if ended
            else self.options,
            source=self.source,
            backdrop=self.backdrop,
        )
        if ended:
            ended.unfinished = (box,)
        else:
            self._parent.children.append(box)


def panel(
    size: PanelSize,
    *,
    gap: int | None = None,
    padding: int | tuple[int, int] | None = None,
    context: object = None,
    depth: int = 1,
) -> _Panel:
    """Collect the screens of a panel.

    *gap* is the gap of each screen, row, column and grid that is given none. *padding* is
    the padding of each screen that is given none. It is one number, or two: left and right,
    then top and bottom. Without them, both are 16 pixels, or 8 on a 4 inch panel. `context`
    returns *context* inside the panel. *depth* is the number of calls from the line of the user to
    `panel`, as for `place`.

    Raises:
        LayoutError: a value is not allowed.
    """
    source = _source(depth, "panel")
    standard = SMALL_GAP if isinstance(size, PanelSize) and size.small else GAP
    gap = standard if gap is None else gap
    padding = standard if padding is None else padding
    if isinstance(size, PanelSize):
        problems = [
            f"panel() at {source} has size.{name}={shown(value)}. Use a whole number of {least} to "
            f"{_MAX_SIDE}."
            for name, value, least in (
                ("width", size.width, 1),
                ("height", size.height, 1),
                ("touch", size.touch, 0),
            )
            if not (_is_whole(value, least) and value <= _MAX_SIDE)
        ]
    else:
        problems = [
            f"panel() at {source} has size={shown(size)}. Pass a PanelSize, such as PANEL_7IN."
        ]
    if not _is_whole(gap, 0):
        problems.append(
            f"panel() at {source} has gap={shown(gap)}. Use a whole number of 0 or more."
        )
    sides = padding if isinstance(padding, tuple) else (padding, padding)
    if len(sides) != 2 or not all(_is_whole(side, 0) for side in sides):
        problems.append(
            f"panel() at {source} has padding={shown(padding)}. Use a whole number of 0 or more, "
            "or two of them."
        )
    if problems:
        raise LayoutError(problems)
    return _Panel(size, gap, padding, source, context)


def screen(
    number: int,
    title: str = "",
    *,
    gap: int | None = None,
    padding: int | tuple[int, int] | None = None,
    top: int = 0,
    reserved: Sequence[str] = (),
    problems: Sequence[str] = (),
    finish: Finish = _layout_screen,
    bar: tuple[Sequence[Node], Sequence[Node]] = ((), ()),
    depth: int = 1,
) -> _Screen:
    """Collect the objects of one screen, and calculate their rectangles when the block closes.

    *gap* is between the objects that are directly on the screen. A row, column or grid on
    the screen has the gap of the panel unless you give it one. *padding* is the space inside
    the edge of the screen. It is one number, or two: left and right, then top and bottom.

    The objects of the block are placed below the first *top* rows of the panel. *reserved*
    and *problems* are names that no object may have and faults to report with the screen.
    When the block closes without a problem, the panel gets what *finish* returns. `Finish` describes
    *finish*. If the screen has a problem, the panel raises `LayoutError` when its own block closes,
    with the problems of all screens. It also issues the warnings of all screens then. *bar* has the items
    of the title bar that come before those of the `title_bar` blocks, and those that come after them.
    *depth* is as for `place`.
    """
    source = _source(depth, "screen")
    return _Screen(number, title, gap, padding, source, top, reserved, problems, finish, bar)


def title_bar() -> _Container:
    """Place the objects of the block in the title bar of the screen, from left to right:

        with screen(3, "Pump details", back="Pumps"):
            with title_bar():
                screen_button("Menu", to="Menu")

    The objects come after the title and before Back and Next, and follow the rules of `row`, but none can
    have ``at=``. Open the block directly in that of the screen.

    A button, a lamp or a box is 88 x 60 pixels, or 64 x 60 on a 4 inch panel. Any other object has its
    standard size for a 4 inch panel. Some of them, such as a switch, are higher than the bar and get a
    warning. So does a lamp with a label and a thick frame, as in the theme `CLASSIC`. It fits with
    ``settings={"frame": 16}``, the simple frame.

    On a C-more Micro nothing lies behind the objects. Where an object has no fill, as in the corners of a
    `circle` or inside a `group`, the bar shows the color of the page.
    """
    return _Container("title_bar", Options(), _source(1, "title_bar"), None, 0)


def row(
    *,
    gap: int | None = None,
    padding: int | tuple[int, int] = 0,
    width: int | None = None,
    height: int | None = None,
    grow: int | None = None,
    at: tuple[int, int, int, int] | None = None,
    horizontal: str | None = None,
    vertical: str | None = None,
    on_top: bool = False,
) -> _Container:
    """Place the objects of the block from left to right.

    On a screen or in a column, the row is as high as its highest object, unless something in it
    grows in height. In a row, it fills the height and is as wide as its items need, unless
    something in it grows in width. An object that does not fill the height is halfway between top
    and bottom.
    """
    options = Options(width, height, grow, at, horizontal, vertical, on_top)
    return _Container("row", options, _source(1, "row"), gap, padding)


def column(
    *,
    gap: int | None = None,
    padding: int | tuple[int, int] = 0,
    width: int | None = None,
    height: int | None = None,
    grow: int | None = None,
    at: tuple[int, int, int, int] | None = None,
    horizontal: str | None = None,
    vertical: str | None = None,
    on_top: bool = False,
) -> _Container:
    """Place the objects of the block from top to bottom.

    In a row, the column is as wide as its widest object, unless something in it grows in width.
    On a screen or in a column, it fills the width and is as high as its items need, unless
    something in it grows in height.
    """
    options = Options(width, height, grow, at, horizontal, vertical, on_top)
    return _Container("column", options, _source(1, "column"), gap, padding)


def grid(
    columns: int | Sequence[int | str],
    rows: int | Sequence[int | str] | None = None,
    *,
    gap: int | tuple[int, int] | None = None,
    padding: int | tuple[int, int] = 0,
    width: int | None = None,
    height: int | None = None,
    grow: int | None = None,
    at: tuple[int, int, int, int] | None = None,
    horizontal: str | None = None,
    vertical: str | None = None,
    on_top: bool = False,
) -> _Container:
    """Place the objects of the block in cells, from left to right and then down.

    *columns* is a number of equal columns, or a list such as ``["120px", 1, 2]``. A string
    is a width in pixels, and numbers divide the pixels that are left. *rows* has the same
    forms. If *rows* is None, the grid has as many equal rows as its objects need. *gap* can be
    two numbers, between columns and then between rows. An object that does not fill its cell is
    at the left, halfway between top and bottom.
    """
    options = Options(width, height, grow, at, horizontal, vertical, on_top)
    return _Container("grid", options, _source(1, "grid"), gap, padding, columns, rows)


def spacer(*, width: int | None = None, height: int | None = None, grow: int | None = None) -> None:
    """Add empty space to the open block.

    A spacer with no size along its row or column fills like an object with ``grow=1``. With
    ``grow=0`` and no size there, it takes no space.
    """
    source = _source(1, "spacer")
    options = Options(width=width, height=height, grow=grow)
    _innermost("spacer", source).children.append(Spacer(options, source))


def place(
    make: Callable[[Rect], object],
    *,
    kind: str,
    size: Size,
    pressable: bool,
    text: str | None = None,
    tag: str | None = None,
    width: int | None = None,
    height: int | None = None,
    grow: int | None = None,
    at: tuple[int, int, int, int] | None = None,
    horizontal: str | None = None,
    vertical: str | None = None,
    on_top: bool = False,
    name: str | None = None,
    problems: tuple[str, ...] = (),
    parts: tuple[int, int] = (1, 1),
    spans: int | None = None,
    shape: bool = False,
    inside: Callable[[int, int], tuple[int, int]] | None = None,
    fault: Callable[[int, int, int], tuple[str | None, str | None]] | None = None,
    in_front: str = "",
    refused: bool = False,
    least: int = 1,
    any_type: bool = False,
    narrower: Callable[[], list[str]] | None = None,
    warnings: tuple[str, ...] = (),
    condition: Any = None,
    depth: int = 1,
) -> None:
    """Add an object to the open block.

    A function such as ``button()`` calls this. *kind* is its name. `Leaf` describes *make*,
    *size*, *name*, *problems*, *parts*, *spans*, *shape*, *inside*, *fault*, *in_front*, *refused*,
    *least*, *any_type*, *narrower*, *warnings* and *condition*. *pressable* says that an operator presses the object.
    Errors and warnings show *text*, *tag* and the line that called the function. *depth* is the number of
    functions between that line and `place`.

    Raises:
        LayoutError: no `screen` block is open.
    """
    source = _source(depth + 1, kind)
    options = Options(width, height, grow, at, horizontal, vertical, on_top)
    leaf = Leaf(
        make,
        kind,
        size,
        pressable,
        text,
        tag,
        options,
        source,
        name,
        problems,
        parts,
        spans,
        shape,
        inside,
        fault,
        in_front,
        refused,
        least,
        any_type,
        warnings,
        condition,
        narrower=narrower,
    )
    _innermost(kind, source, leaf).children.append(leaf)
