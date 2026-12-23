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

**Size.** An object with no size has the standard size of its kind. ``grow=1`` or more makes
it fill.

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
is 80 pixels high. You cannot set both ``grow`` and the size along the row or column. In a
grid, a growing object fills its cell.

Some kinds have no standard size in one direction. A text has no standard width, for
example. Such an object fills that direction also with ``grow=0``.

**Alignment.** An item that does not fill the height of its row or grid cell is halfway between
top and bottom, and an item that does not fill the width of its column or grid cell is at the
left. A text is therefore level with the middle of a taller button next to it. ``vertical=`` and
``horizontal=`` change the position.

**at.** ``at=(x, y, width, height)`` places an object or a container at an exact position,
counted from the corner of the container that it is in. The object takes no space in that
container.

**on_top.** You can set ``on_top=True`` on an object and on a container. Two objects may
overlap if one of them has an ``on_top=True``, its own or a container's, that the other does
not have. A shape and a group cannot use it to lie over a control or a text. On a C-more Micro, no
object may lie over a control or a text, also not with ``on_top=True``. C-more draws a later
object above an earlier one, so ``on_top`` also changes the order of the objects of a screen:

- The objects with no ``on_top=True`` on them or around them come first.
- Then each outermost object or container that has ``on_top=True`` follows, with everything in
  it. Inside such a container the same two rules apply again.

In each group the order is that of the calls.

**A shape behind objects.** A shape, such as a box, may lie behind other objects if you place the
shape itself with ``at=`` and call it before them. A shape without ``at=`` may not. A shape
may never lie over a control or a text, not even with ``on_top=True``. On a C-more Micro, a shape
with a fill or a condition may not lie behind other objects.

**group.** A group is a column with a panel behind its objects and a label as its first item. The
panel fills the rectangle of the group. The objects inside do not overlap the panel. For an object
outside, the group counts as one object. A group may never lie over a control or a text, not even
with ``on_top=True``.

**gap and padding.** ``gap`` is the space between two neighbors. ``padding`` is the space
inside the edge of a container. It is one number, or two: left and right, then top and
bottom.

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
import copy
import inspect
import re
import sys
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from operator import is_
from types import FrameType
from typing import Any

from ._rect import NO_PLACE, Rect
from ._values import shown

#: The space between two neighbors, in pixels.
GAP = 16
#: The space inside the edge of a screen, in pixels. Other containers have none.
SCREEN_PADDING = 16
#: The smallest width and height of an object that an operator presses, in pixels.
TOUCH = 60
# The largest coordinate that a screen holds.
_MAX_SIDE = 0x7FFF

_HORIZONTAL = ("left", "center", "right")
_VERTICAL = ("top", "center", "bottom")
_SIDES = ("width", "height")
_AXES = ("x", "y")
_ALIGN = ("horizontal", "vertical")
_ALIGN_DEFAULT = ("left", "center")
# A size that everything fits in, for the checks of an item that has no usable position.
_ROOMY = 1_000_000
# `_Solver.add_advice` calculates the whole screen again for each advice that it tries. It tries at
# most this number divided by the number of items on the screen: 100 for a screen with 100 items.
# Checking the advice together can take as many layouts again. Without a limit, a screen with 300
# objects that are all too large takes many seconds.
_TRIAL_ITEMS = 10_000
# The ASCII control characters other than a tab and a line break.
_CONTROLS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class LayoutError(ValueError):
    """Raised when a layout does not fit, or a layout function is called in the wrong place."""

    def __init__(self, problems: Sequence[str]) -> None:
        self.problems = tuple(problems)
        super().__init__("\n".join(self.problems))
        #: The row, column, group or grid that the error ended, for the checks of what is in it.
        self.unfinished: tuple[Box, ...] = ()


@dataclass(frozen=True)
class PanelSize:
    """The size of a panel in pixels, and the smallest size that an operator can press.

    `micro` says that the panel is a C-more Micro. Objects may not overlap there, also not with
    ``on_top=True``. Only a group, or a shape without a fill or a condition, may lie behind
    other objects.
    """

    width: int
    height: int
    touch: int = TOUCH
    micro: bool = False


PANEL_4IN = PanelSize(480, 272)
PANEL_7IN = PanelSize(800, 480)
PANEL_EA3_4IN = PanelSize(480, 272, micro=True)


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
    `inside` returns the width and height that an object of a given size leaves for its buttons. If
    it is None, the buttons have all of the object.
    `fault` is for a type that knows the size that it needs. It gets a width, a height and the
    smallest size for a finger, and returns why the object cannot have that size, or None.
    `in_front` is for an error about an object above this one. It says why ``on_top=True`` does not
    allow that, and is empty if it does.
    `refused` says that the panel does not have the kind, so the caller must remove the object.
    `arrange` then reports `problems` and calculates the layout without the object.
    """

    make: Callable[[Rect], object]
    kind: str
    size: tuple[int | None, int | None]
    pressable: bool
    text: str | None = None
    tag: str | None = None
    options: Options = field(default_factory=Options)
    source: str = "?"
    name: str | None = None
    problems: tuple[str, ...] = ()
    parts: tuple[int, int] = (1, 1)
    spans: int | None = None
    shape: bool = False
    inside: Callable[[int, int], tuple[int, int]] | None = None
    fault: Callable[[int, int, int], str | None] | None = None
    in_front: str = ""
    refused: bool = False


@dataclass(frozen=True)
class Spacer:
    """Empty space."""

    options: Options = field(default_factory=Options)
    source: str = "?"


@dataclass(frozen=True)
class Box:
    """A screen, row, column, group or grid.

    `columns` and `rows` are for a grid only. `backdrop` is the object behind the items of a group.
    """

    kind: str
    children: tuple[Leaf | Spacer | Box, ...] = ()
    gap: int | tuple[int, int] = GAP
    padding: int | tuple[int, int] = 0
    columns: int | Sequence[int | str] = 1
    rows: int | Sequence[int | str] | None = None
    options: Options = field(default_factory=Options)
    source: str = "?"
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
# A size in pixels, or None and the share of the pixels that are left.
_Spec = tuple[int | None, int]


@dataclass(frozen=True)
class _Found:
    node: Node
    area: _Area
    inside: _Area
    #: False if a problem moved this item or one of its containers. The overlap check
    #: skips the item, because its position means nothing.
    sound: bool
    #: `Placed.on_top` of the item.
    tops: tuple[int, ...]
    #: The position in the tree of each group that the item is in, the outermost first.
    groups: tuple[int, ...]
    #: "panel" for the panel of a group, "label" for its label, and "" for every other item.
    part: str = ""


@dataclass(frozen=True)
class _Advice:
    """The advice to set grow=1 for *nodes*."""

    nodes: tuple[Leaf, ...]
    #: The position in `_Solver.problems` of each problem that the advice solves, and the text
    #: that then ends the problem.
    ends: list[tuple[int, str]] = field(default_factory=list)


class _NewProblem(Exception):
    """Raised when a layout that follows advice has a problem that it did not have before."""


def arrange(
    box: Box,
    rect: Rect,
    *,
    touch: int = TOUCH,
    reserved: Sequence[str] = (),
    micro: bool = False,
    finished: bool = True,
) -> tuple[tuple[Placed, ...], list[str]]:
    """Return the rectangle of each item below *box*, which fills *rect*, and every problem.

    The items are in the order of the calls, and a container comes before its items. A spacer
    with a size of 0 is left out, and so is a row or column that takes no space. No object may have
    a name of *reserved*. *micro* is `PanelSize.micro`.

    If a problem leaves an object without a usable rectangle, its rectangle is `NO_PLACE`. If *box* is
    not *finished*, no object has a usable rectangle.
    """
    solver = _Solver(touch, micro)
    box = solver.without_refused(box)
    area = ((rect.x, rect.y), (rect.width, rect.height))
    if finished:
        solver.solve(box, area, reserved)
        solver.add_advice(box, area, reserved)
    else:
        solver.solve(box, ((0, 0), (_ROOMY, _ROOMY)), reserved, sound=False)
    placed = []
    for found in solver.found:
        rect = NO_PLACE
        if found.sound and id(found.node) not in solver.unplaced:
            if min(found.area[1]) <= 0:
                continue
            rect = Rect(*found.area[0], *found.area[1])
        placed.append(Placed(found.node, rect, _rect(found.inside), found.tops))
    return tuple(placed), solver.problems


def drawing_order(placed: Sequence[Placed]) -> list[Placed]:
    """Return *placed* in the order that C-more draws, the lowest item first.

    If an item has every `on_top` of another item and at least one more, it comes after that
    item. The items in a container that has `on_top` stay together.
    """
    # A tuple sorts before each longer tuple that starts with it. The sort keeps the order of
    # the calls among items with equal tuples.
    return sorted(placed, key=lambda item: item.on_top)


def _rect(area: _Area) -> Rect:
    return Rect(*area[0], *area[1])


def _one_line(text: object) -> str:
    # Half of a surrogate pair and a control character cannot be printed, so each is shown as
    # an escape.
    printable = str(text).encode("utf-8", "backslashreplace").decode("utf-8")
    printable = _CONTROLS.sub(lambda found: f"\\x{ord(found[0]):02x}", printable)
    return "\\n".join(printable.splitlines())


def _name(node: Node) -> str:
    if isinstance(node, Leaf):
        words = [node.kind]
        if node.text is not None:
            words.append(f'"{_one_line(node.text)}"')
        if node.tag:
            words.append(f"({_one_line(node.tag)})")
        return f"{' '.join(words)} at {node.source}"
    if isinstance(node, Box) and node.backdrop is not None:
        return _name(node.backdrop)
    kind = node.kind if isinstance(node, Box) else "spacer"
    return f"the {kind} at {node.source}"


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
    """Return 0 for a row, None for a grid, and 1 for a column, a group or a screen."""
    return {"row": 0, "grid": None}.get(box.kind, 1)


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


def _extent(node: Node, axis: int, main: int) -> _Spec | None:
    """Return the space that *node* asks for along *axis*, or None if it asks for none.

    *main* is the direction of the screen, row or column that *node* is in. The result is a
    size in pixels, or None and the weight with which the item grows.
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
    if own is None:
        return None, 1
    flow = [child for child in node.children if child.options.at is None]
    extents = [found for child in flow if (found := _extent(child, axis, own)) is not None]
    if not extents:
        # An object, and an item with `at`, needs a container that has a place.
        needed = len(flow) < len(node.children) or any(isinstance(item, Leaf) for item in flow)
        return (None, 1) if needed else None
    sizes = [size for size, _ in extents if size is not None]
    if len(sizes) < len(extents):
        return None, 1
    padding = _sides(node.padding)
    # `_Solver` reports a padding or a gap that is not allowed.
    edges = 0 if padding is None else 2 * padding[axis]
    if axis != own:
        return max(sizes) + edges, 0
    gap = node.gap if isinstance(node.gap, int) and node.gap > 0 else 0
    return sum(sizes) + gap * (len(sizes) - 1) + edges, 0


def _fixed(node: Node, axis: int) -> int | None:
    """Return the size of *node* across its row or column, or in a grid cell.

    None means that it fills the space.
    """
    if (size := _explicit(node, axis)) is not None:
        return size
    if isinstance(node, Leaf) and not _grow(node):
        return _standard(node, axis)
    return None


def _pixels(track: object) -> int | None:
    """Return the width of a track such as ``"120px"``, or None if it is not one."""
    if not (isinstance(track, str) and track.endswith("px") and track[:-2].isdecimal()):
        return None
    try:
        return int(track[:-2])
    except ValueError:  # More digits than Python turns into a number.
        return None


def _exchanged(box: Box, nodes: dict[int, Leaf]) -> Box:
    """Return *box* with other objects. *nodes* has the new object for the `id` of an old one."""
    return replace(
        box,
        children=tuple(
            _exchanged(child, nodes) if isinstance(child, Box) else nodes.get(id(child), child)
            for child in box.children
        ),
    )


class _Solver:
    def __init__(self, touch: int, micro: bool = False) -> None:
        self.touch = touch
        self.micro = micro
        # The answers of `Leaf.fault`, which is slow for a scale. `add_advice` asks again for many
        # sizes that `solve` has asked for.
        self.faults: dict[tuple[object, int, int], str | None] = {}
        #: The problems that `report` accepts, and how many times. None accepts every problem.
        self.allowed: Counter[str] | None = None
        self.start()

    def start(self) -> None:
        """Forget the results of an earlier `solve`."""
        self.problems: list[str] = []
        self.found: list[_Found] = []
        #: The `id` of each item with a problem in its own values, size or name.
        self.refused: set[int] = set()
        #: The items of `refused` whose own values or size are wrong, so that they have no place.
        self.unplaced: set[int] = set()
        #: Advice that nobody has tried, by the `id` of its objects. `add_advice` tries it.
        self.advice: dict[tuple[int, ...], _Advice] = {}

    def solve(self, box: Box, area: _Area, reserved: Sequence[str], *, sound: bool = True) -> None:
        self.box(box, area, sound=sound, tops=(), groups=())
        self.unplaced = set(self.refused)
        self.check_overlaps()
        self.check_names(reserved)

    def add_advice(self, box: Box, area: _Area, reserved: Sequence[str]) -> None:
        """Add the advice to set grow=1 to each problem that it solves.

        Each advice that it adds works alone, and all of them also work together. On a screen
        with many items it does not try all the advice, and leaves out the rest.
        """
        most = _TRIAL_ITEMS // max(len(self.found), 1)
        tried = list(self.advice.values())[:most]
        good = [advice for advice in tried if self.works([advice], box, area, reserved)]
        if len(good) > 1 and not self.works(good, box, area, reserved):
            together = good[:1]
            for advice in good[1:]:
                if self.works([*together, advice], box, area, reserved):
                    together.append(advice)
            good = together
        for advice in good:
            for problem, text in advice.ends:
                self.problems[problem] += text

    def works(
        self, followed: Sequence[_Advice], box: Box, area: _Area, reserved: Sequence[str]
    ) -> bool:
        """Calculate the layout again as if the caller *followed* the advice.

        Return True if the layout then accepts the objects that the advice names, and has no
        problem that it does not have without the advice.
        """
        growing = {
            id(node): replace(node, options=replace(node.options, grow=1))
            for advice in followed
            for node in advice.nodes
        }
        trial = copy.copy(self)
        trial.start()
        trial.allowed = Counter(self.problems)
        trial.allowed.subtract(
            self.problems[problem] for advice in followed for problem, _ in advice.ends
        )
        try:
            trial.solve(_exchanged(box, growing), area, reserved)
        except _NewProblem:
            return False
        named = {id(node) for node in growing.values()}
        return not named & trial.refused and all(
            found.sound for found in trial.found if id(found.node) in named
        )

    def report(self, problem: str) -> None:
        if self.allowed is not None:
            self.allowed[problem] -= 1
            if self.allowed[problem] < 0:
                raise _NewProblem
        self.problems.append(problem)

    def advise(self, nodes: Sequence[Leaf], text: str) -> None:
        """Note advice for the last problem. *text* follows the problem if the advice works."""
        advice = self.advice.setdefault(tuple(map(id, nodes)), _Advice(tuple(nodes)))
        advice.ends.append((len(self.problems) - 1, text))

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
        *,
        sound: bool,
        tops: tuple[int, ...],
        groups: tuple[int, ...],
    ) -> None:
        for child in box.children:
            before = len(self.problems)
            self.check_options(child, box)
            if len(self.problems) > before:
                self.refused.add(id(child))
        flow = [child for child in box.children if child.options.at is None]
        if box.kind == "grid":
            areas = self.grid(box, flow, area)
        else:
            areas = self.line(box, flow, area)
        flow_areas = iter(areas)
        for child in box.children:
            if child.options.at is None:
                found = next(flow_areas)
                if found is None:
                    if isinstance(child, Box):
                        self.left_out(child)
                    continue
                child_area, fits = found
            else:
                exact = self.exact(child, box, area)
                if exact is None:
                    # Check the values inside it, in a space that everything fits in.
                    exact = ((0, 0), (_ROOMY, _ROOMY)), False
                child_area, fits = exact
            # The label of a group is its first item.
            part = "label" if box.backdrop is not None and child is box.children[0] else ""
            self.item(
                child,
                child_area,
                area,
                sound=sound and fits,
                tops=tops,
                groups=groups,
                part=part,
            )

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
        *,
        sound: bool,
        tops: tuple[int, ...],
        groups: tuple[int, ...],
        part: str,
    ) -> None:
        if node.options.on_top is True:
            # The number of items before this one is its position in the tree.
            tops = (*tops, len(self.found))
        position = len(self.found)
        self.found.append(_Found(node, area, inside, sound, tops, groups, part))
        if part == "label" and sound:
            assert isinstance(node, Leaf) and node.spans is not None
            if node.spans > area[1][0]:
                self.refused.add(id(node))
                self.report(
                    f"{_name(node)} has a label that needs {node.spans} pixels of width, and there "
                    f"are {area[1][0]}. Make the group wider, or make the label shorter or break "
                    "it into lines."
                )
        if isinstance(node, Box):
            if node.backdrop is not None:
                self.found.append(_Found(node.backdrop, area, inside, sound, tops, groups, "panel"))
                groups = (*groups, position)
            self.box(node, area, sound=sound, tops=tops, groups=groups)
            return
        width, height = area[1]
        # A size below 1 has its own problem. An object with a refused value can get another size later.
        if not isinstance(node, Leaf) or min(width, height) <= 0 or id(node) in self.refused:
            return
        for fault in self.size_faults(node, width, height):
            self.refused.add(id(node))
            self.report(f"{_name(node)} is {width} x {height} pixels.{fault}")

    def size_faults(self, node: Leaf, width: int, height: int) -> Iterator[str]:
        """Yield each reason why *node* cannot be *width* x *height* pixels."""
        fault = None
        if node.fault is not None:
            key = (node.fault, width, height)
            if key not in self.faults:
                self.faults[key] = node.fault(width, height, self.touch)
            fault = self.faults[key]
        if fault:
            yield f" {fault}"
        if node.pressable:
            columns, rows = node.parts
            pressed = node.inside(width, height) if node.inside else (width, height)
            each = (pressed[0] // columns, pressed[1] // rows)
            if min(each) < self.touch:
                buttons = ""
                if pressed != (width, height):
                    buttons = (
                        f" Its label, its frame and what it shows leave {pressed[0]} x "
                        f"{pressed[1]} pixels to press."
                    )
                if node.parts != (1, 1):
                    buttons += (
                        f" Each of its {columns * rows} buttons is {each[0]} x {each[1]} pixels."
                    )
                yield (
                    f"{buttons} An object that an operator presses must be at least {self.touch} x "
                    f"{self.touch} on this panel."
                )

    def check_options(self, node: Node, parent: Box) -> None:
        options = node.options
        name = _name(node)
        if isinstance(node, Leaf):
            for problem in node.problems:
                self.report(f"{name}: {problem}")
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
        if options.at is not None:
            for key in ("width", "height", "grow", "horizontal", "vertical"):
                if getattr(options, key) is not None:
                    self.report(
                        f"{name} has at= and {key}=. at= sets the position and the size. "
                        f"Remove {key}=."
                    )
            return
        if isinstance(node, Box) and grow == 0:
            self.report(f"{name} has grow=0. Leave grow out, or use 1 or more to make it fill.")
        main = _main_axis(parent)
        sized = [getattr(options, side) is not None for side in _SIDES]
        if isinstance(node, Spacer):
            unused = []
            if main is None:
                unused = [key for key in (*_SIDES, "grow") if getattr(options, key) is not None]
            elif sized[1 - main]:
                unused = [_SIDES[1 - main]]
            for key in unused:
                self.report(
                    f"{name} has {key}={shown(getattr(options, key))}, which has no effect in a "
                    f"{parent.kind}. Remove {key}=."
                )
            if main is None:
                return
            if grow == 0 and not sized[main]:
                self.report(
                    f"{name} has grow=0 and no {_SIDES[main]}, so it takes no space. Remove the "
                    f"spacer, or give it a {_SIDES[main]}."
                )
        elif grow and grow > 1 and main is None and not all(sized):
            self.report(
                f"{name} has grow={shown(grow)}. In a grid, {shown(grow)} has the same effect as 1. "
                "Use grow=1."
            )
        if grow and main is not None and sized[main]:
            self.report(
                f"{name} has grow={shown(grow)} and {_SIDES[main]}=. In a {parent.kind}, both set the "
                f"{_SIDES[main]}. Remove one."
            )
        elif grow and all(sized):
            self.report(
                f"{name} has grow={shown(grow)}, width= and height=, so grow has no effect. Remove it."
            )
        for axis in (0, 1):
            value = getattr(options, _ALIGN[axis])
            if value is None:
                continue
            if axis == main:
                way = "from left to right" if axis == 0 else "from top to bottom"
                self.report(
                    f"{name} has {_ALIGN[axis]}=. A {parent.kind} places its objects {way}. "
                    "Use spacer() to move an object."
                )
            elif _fixed(node, axis) is None:
                self.report(
                    f"{name} fills the {_SIDES[axis]}, so {_ALIGN[axis]}= cannot move it. "
                    f"Remove {_ALIGN[axis]}=."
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
        self, box: Box, axis: int, has: int, padding: int, gap: int, specs: list[_Spec], what: str
    ) -> tuple[list[int], bool]:
        """Divide *has* pixels of *box*, and return the lengths and whether they fit."""
        gaps = gap * max(len(specs) - 1, 0)
        fixed = sum(1 if size is None else size for size, _ in specs)
        need = fixed + gaps + 2 * padding
        inner = has - gaps - 2 * padding
        if need > has:
            parts = [f"the {what} need {shown(fixed)}", f"the gaps need {shown(gaps)}"]
            if padding:
                parts.append(f"the padding needs {shown(2 * padding)}")
            listed = f"{', '.join(parts[:-1])} and {parts[-1]}"
            self.report(
                f"{_name(box)} needs {shown(need)} pixels of {_SIDES[axis]} and has {shown(has)}. "
                f"{listed[0].upper()}{listed[1:]}. Remove {shown(need - has)} pixels."
            )
            # A growing item gets all the space, so that its own items cause no more problems.
            room = max(has, 1)
            return [room if size is None else size for size, _ in specs], False
        left = inner - sum(size for size, _ in specs if size is not None)
        total = sum(weight for size, weight in specs if size is None)
        lengths = [left * weight // total if size is None else size for size, weight in specs]
        growing = [index for index, (size, _) in enumerate(specs) if size is None]
        if growing:
            rest = left - sum(lengths[index] for index in growing)
            for index in growing[:rest]:
                lengths[index] += 1
            if any(lengths[index] < 1 for index in growing):
                self.report(
                    f"{_name(box)} has grow values that leave 0 pixels of {_SIDES[axis]} for one "
                    "of its objects. Use grow values that are closer together."
                )
                return [max(length, 1) for length in lengths], False
        return lengths, True

    def line(self, box: Box, flow: list[Node], area: _Area) -> list[tuple[_Area, bool] | None]:
        """Return the area of each item of a row, column or screen, and whether it fits.

        An item that takes no space has None.
        """
        main = _main_axis(box)
        assert main is not None
        cross = 1 - main
        origin, size = area
        padding = self.pair(box, "padding", box.padding)
        gap = self.gap(box)
        extents = [_extent(child, main, main) for child in flow]
        kept = [extent is not None for extent in extents]
        flow = [child for child, keep in zip(flow, kept, strict=True) if keep]
        specs = [extent for extent in extents if extent is not None]
        lengths, fits = self.split(box, main, size[main], padding[main], gap, specs, "objects")
        # The types that know the size that they need, such as a list of alarms, can shrink.
        shrinking = [
            node
            for node, (length, _) in zip(flow, specs, strict=True)
            if isinstance(node, Leaf)
            and node.fault is not None
            and length is not None
            and _explicit(node, main) is None
        ]
        if shrinking and not fits:
            self.advise(shrinking, f" Or set grow=1 for {' and '.join(map(_name, shrinking))}.")
        room = size[cross] - 2 * padding[cross]
        across = [_fixed(child, cross) for child in flow]
        needed = 2 * padding[cross] + (1 if None in across else 0)
        if needed > size[cross]:
            self.report(
                f"{_name(box)} needs {shown(needed)} pixels of {_SIDES[cross]} and has "
                f"{shown(size[cross])}. Remove {shown(needed - size[cross])} pixels."
            )
            room = max([1, size[cross], *(side for side in across if side is not None)])
            fits = False
        areas = []
        position = origin[main] + padding[main]
        for child, length, fixed in zip(flow, lengths, across, strict=True):
            start, side, inside = self.across(
                child, cross, main, origin[cross] + padding[cross], room, fixed, _name(box)
            )
            child_origin = (position, start) if main == 0 else (start, position)
            child_size = (length, side) if main == 0 else (side, length)
            areas.append(((child_origin, child_size), fits and inside))
            position += length + gap
        placed = iter(areas)
        return [next(placed) if keep else None for keep in kept]

    def across(
        self,
        node: Node,
        axis: int,
        main: int | None,
        start: int,
        room: int,
        fixed: int | None,
        where: str,
    ) -> tuple[int, int, bool]:
        """Return the position and size of *node* in *room* pixels, and whether it fits."""
        if fixed is None:
            return start, room, True
        if fixed > room:
            self.report(
                f"{_name(node)} needs {shown(fixed)} pixels of {_SIDES[axis]} and {where} has "
                f"{shown(room)}. Remove {shown(fixed - room)} pixels."
            )
            # grow cannot go with a size along a row or column.
            sized_along = main is not None and _explicit(node, main) is not None
            if isinstance(node, Leaf) and _explicit(node, axis) is None and not sized_along:
                self.advise([node], " Or set grow=1.")
            return start, fixed, False
        align = getattr(node.options, _ALIGN[axis]) or _ALIGN_DEFAULT[axis]
        if align == "center":
            start += (room - fixed) // 2
        elif align in ("right", "bottom"):
            start += room - fixed
        return start, fixed, True

    def tracks(self, box: Box, name: str, value: object, default: int) -> list[_Spec]:
        """Return the columns or rows of a grid. *value* is a count or a list of tracks."""
        if value is None:
            return [(None, 1)] * default
        # More tracks than the largest panel has pixels cannot fit.
        if isinstance(value, int) and _is_whole(value, 1) and value <= _MAX_SIDE:
            return [(None, 1)] * value
        specs: list[_Spec] = []
        if isinstance(value, list | tuple):
            for track in value:
                if _is_whole(track, 1):
                    specs.append((None, track))
                elif pixels := _pixels(track):
                    specs.append((pixels, 0))
                else:
                    break
            else:
                if specs:
                    return specs
        self.report(
            f"{_name(box)} has {name}={shown(value)}. Use a count of 1 to {_MAX_SIDE}, or a "
            'list such as ["120px", 1, 2].'
        )
        return [(None, 1)] * max(default, 1)

    def grid(self, box: Box, flow: list[Node], area: _Area) -> list[tuple[_Area, bool]]:
        """Return the area of each item of a grid, and whether it fits."""
        origin, size = area
        padding = self.pair(box, "padding", box.padding)
        gap = self.pair(box, "gap", box.gap)
        columns = self.tracks(box, "columns", box.columns, 1)
        needed_rows = -(-len(flow) // len(columns))
        rows = self.tracks(box, "rows", box.rows, needed_rows)
        cells = len(columns) * len(rows)
        if len(flow) > cells:
            self.report(
                f"{_name(box)} has {len(flow)} objects and {cells} cells. Add rows or columns, "
                "or remove objects."
            )
        starts: list[list[int]] = []
        lengths: list[list[int]] = []
        fits = True
        for axis, specs, what in ((0, columns, "columns"), (1, rows, "rows")):
            length, inside = self.split(
                box, axis, size[axis], padding[axis], gap[axis], specs, what
            )
            fits = fits and inside
            position = origin[axis] + padding[axis]
            start = []
            for each in length:
                start.append(position)
                position += each + gap[axis]
            starts.append(start)
            lengths.append(length)
        areas = []
        for index, child in enumerate(flow):
            # The grid has reported that it has too few cells. Each extra object goes into
            # the last cell, so that its own values are still checked.
            cell = min(index, cells - 1)
            row, column = divmod(cell, len(columns))
            found = [
                self.across(
                    child,
                    axis,
                    None,
                    starts[axis][number],
                    lengths[axis][number],
                    _fixed(child, axis),
                    f"its cell in {_name(box)}",
                )
                for axis, number in enumerate((column, row))
            ]
            child_area = ((found[0][0], found[1][0]), (found[0][1], found[1][1]))
            sound = fits and found[0][2] and found[1][2] and index < cells
            areas.append((child_area, sound))
        return areas

    def exact(self, node: Node, box: Box, area: _Area) -> tuple[_Area, bool] | None:
        """Return the area of an item with `at`, and whether it is inside *box*."""
        at = node.options.at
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
            return None
        origin, size = area
        fits = True
        for axis in (0, 1):
            start, end = at[axis], at[axis] + at[axis + 2]
            if start < 0:
                fits = False
                self.report(
                    f"{_name(node)} starts at {_AXES[axis]} = {shown(start)}. It must be 0 or more."
                )
            if end > size[axis]:
                fits = False
                extent = "wide" if axis == 0 else "high"
                if box.kind == "screen" and axis == 1 and origin[1] > 0:
                    tail = f". The area below the title bar is {size[axis]} pixels {extent}."
                elif box.kind == "screen":
                    tail = f". The panel is {size[axis]} pixels {extent}."
                else:
                    tail = f" in {_name(box)}. The {box.kind} is {size[axis]} pixels {extent}."
                self.report(f"{_name(node)} ends at {_AXES[axis]} = {shown(end)}{tail}")
        return ((origin[0] + at[0], origin[1] + at[1]), (at[2], at[3])), fits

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
            # The panel of a group stands for the group, whose position is one lower.
            (found, (*found.groups, index - (found.part == "panel")))
            for index, found in enumerate(self.found)
            if found.sound and isinstance(found.node, Leaf)
        ]
        pairs = [
            (earlier, later, chain, other)
            for index, (later, chain) in enumerate(leaves)
            for earlier, other in leaves[:index]
        ]
        reported: set[tuple[int, int]] = set()
        # A group that overlaps an object has one problem, so its panel is compared first.
        for inside in (True, False):
            for earlier, later, chain, other_chain in pairs:
                if (earlier.groups == later.groups) is not inside:
                    continue
                # As in `drawing_order`.
                lower, upper = sorted((earlier, later), key=lambda found: found.tops)
                covers = _is_shape(upper) and (lower.part == "panel" or not _is_shape(lower))
                # On a C-more Micro, `on_top` does not allow an object above a control or a text.
                hidden = self.micro and earlier.tops != later.tops and not _is_shape(lower)
                if not inside:
                    # With on_top, an object of a group can come above one that the panel is below.
                    own = chain[-1] in earlier.groups or other_chain[-1] in later.groups
                    done = any((a, b) in reported for a in other_chain for b in chain)
                    if own or done or not (covers or hidden):
                        continue
                elif not (covers or hidden) and (
                    earlier.tops != later.tops or _is_background(lower.node)
                ):
                    continue
                over = [
                    min(
                        earlier.area[0][axis] + earlier.area[1][axis],
                        later.area[0][axis] + later.area[1][axis],
                    )
                    - max(earlier.area[0][axis], later.area[0][axis])
                    for axis in (0, 1)
                ]
                if min(over) <= 0:
                    continue
                reported.add((other_chain[-1], chain[-1]))
                size = f"{over[0]} x {over[1]} pixels"
                if "label" in (lower.part, upper.part):
                    label, other = (lower, upper) if lower.part == "label" else (upper, lower)
                    advice = "Move it below the label."
                    if other.node.options.at is not None:
                        end = label.area[0][1] + label.area[1][1] - other.inside[0][1]
                        advice = f"Use a y of {end} or more in at=."
                    self.report(
                        f"{_name(other.node)} covers {size} of the label of {_name(label.node)}. "
                        f"{advice}"
                    )
                    continue
                # Name the object with `at` first, because the caller can move it.
                first, second = later.node, earlier.node
                if first.options.at is None and second.options.at is not None:
                    first, second = second, first
                self.report(
                    f"{_name(first)} overlaps {_name(second)} by {size}. "
                    f"{_overlap_advice(lower, upper, first, covers=covers)}"
                )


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
    #: What the function that called `panel` gave it.
    context: object = None
    #: The number that the caller gave the screen. For a screen only.
    number: object = None
    #: The calls in this block that no `with` statement has used.
    unopened: list[_Block] = field(default_factory=list)
    #: The blocks that a `with` statement opened in this one: the screens of a panel, or the
    #: rows, columns and grids of a screen. The rows, columns and grids of a screen share
    #: both lists with the screen.
    opened: list[_Block] = field(default_factory=list)
    #: The frame that has the body of the screen, while the screen is open.
    frame: FrameType | None = None
    #: The place of the call in the code of the caller.
    source: str = "?"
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


def _source(up: int, call_name: str) -> str:
    """Return ``file:line`` of the frame *up* levels above the caller of this function.

    In an open screen, the result can end with notes in parentheses. ``called from`` names the
    line in the body of the screen that led to the call. ``call 2`` says that the screen
    reaches the same lines for a second call to *call_name*, as in a loop.
    """
    call = sys._getframe(up + 1)
    text = _line(call)
    screen = next((block for block in _STACK.get() if block.frame is not None), None)
    if screen is None:
        return text
    notes = []
    frame = call
    while frame is not None and frame is not screen.frame:
        frame = frame.f_back
    if frame is not None and frame is not call:
        notes.append(f"called from {_line(frame)}")
    place_in_source = " ".join([text, *notes])
    counted = f"{call_name} {place_in_source}"
    screen.calls[counted] += 1
    if (number := screen.calls[counted]) > 1:
        notes.append(f"call {number}")
    return f"{text} ({', '.join(notes)})" if notes else text


def context() -> object:
    """Return the *context* of the open panel, or None."""
    stack = _STACK.get()
    return stack[-1].context if stack else None


def is_micro() -> bool:
    """Return True if the open panel is a C-more Micro."""
    stack = _STACK.get()
    return bool(stack) and stack[-1].size.micro


def screen_number() -> object:
    """Return the number of the open screen, or None if no screen is open."""
    return next((block.number for block in _STACK.get() if block.kind == "screen"), None)


def container() -> str | None:
    """Return the kind of the innermost open block, such as "row", or None."""
    stack = _STACK.get()
    return stack[-1].kind if stack else None


def _inside() -> str:
    """Return a sentence with the innermost open block, or "" if there is none."""
    stack = _STACK.get()
    return f" It is inside {stack[-1].kind}() at {stack[-1].source}." if stack else ""


def _innermost(call: str, source: str, *objects: Leaf) -> _Open:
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

    def __init__(self, name: str, source: str) -> None:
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

    def _lost(self, *, finished: bool = True) -> list[str]:
        """Return a problem for each call and block in this one that can lose objects.

        If an error ended this block, it is not *finished*. The same error can leave a generator with
        an open block, so an open block is no problem then.
        """
        assert self._open is not None
        problems = [
            f'{call.name}() at {call.source} was never opened. Write "with {call.name}():".'
            for call in self._open.unopened
        ]
        for block in self._open.opened:
            if block._fault == "" or (block._fault is None and not finished):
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
        source: str,
        context: object,
    ) -> None:
        super().__init__("panel", source)
        self.context = context
        self.size = size
        self.gap = gap
        self.padding = padding
        self._screens: list[Any] = []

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
            problems = [*self._lost(finished=kind is None), *found]
            if problems and isinstance(error, LayoutError):
                raise LayoutError([*problems, *error.problems]) from error
            if problems:
                raise LayoutError(problems)
        elif found and isinstance(error, Exception):
            error.add_note("\n".join(["The screens before this error have problems too:", *found]))


Finish = Callable[[int, str, tuple[Placed, ...], PanelSize, list[str]], object]
"""Return the screen. If it has problems, add those of its objects to the list and return None."""


def _layout_screen(
    number: int, title: str, placed: tuple[Placed, ...], size: PanelSize, problems: list[str]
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
        source: str,
        top: int,
        reserved: Sequence[str],
        problems: Sequence[str],
        finish: Finish,
    ) -> None:
        super().__init__("screen", source)
        self.top = top
        self.reserved = reserved
        self.problems = problems
        self.finish = finish
        self.number = number
        self.title = title
        self.gap = gap
        self.padding = padding

    def __enter__(self) -> None:
        self._claim()
        stack = _STACK.get()
        if len(stack) != 1:
            forgotten = (
                "" if stack else ' No panel is open. Write "with panel(...):" around the screens.'
            )
            raise LayoutError(
                [
                    f"screen() at {self.source} must be called directly inside a panel() block."
                    f"{_inside()}{forgotten}",
                    *(f"screen() at {self.source}: {problem}" for problem in self.problems),
                ]
            )
        panel = stack[0]
        self._panel = panel
        panel.opened.append(self)
        body = _body(sys._getframe(1))
        self._push(
            _Open(
                "screen",
                panel.size,
                panel.gap,
                panel.padding,
                context=panel.context,
                number=self.number,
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
        problems = self._lost(finished=finished)
        if not _is_whole(self.number, 1):
            problems.append(
                f"the screen at {self.source} has number={shown(self.number)}. Use a whole number of "
                "1 or more."
            )
        elif self.number in self._panel.numbers:
            problems.append(f"the screen at {self.source} has the number of an earlier screen.")
        self._panel.numbers.append(self.number)
        box = Box(
            "screen",
            (*block.children, *(ended.unfinished if ended else ())),
            gap=block.gap if self.gap is None else self.gap,
            padding=block.padding if self.padding is None else self.padding,
            source=self.source,
        )
        size, top = block.size, self.top
        problems += [f"screen() at {self.source}: {problem}" for problem in self.problems]
        if size.height <= top:
            problems.append(
                f"the screen at {self.source} has a title bar of {top} pixels, and the panel is "
                f"{size.height} pixels high. Set title_bar=False."
            )
            top = 0
        placed, found = arrange(
            box,
            Rect(0, top, size.width, size.height - top),
            touch=size.touch,
            reserved=self.reserved,
            micro=size.micro,
            finished=finished,
        )
        problems += found
        screen = self.finish(self.number, self.title, placed, size, problems)
        if finished and not problems:
            self._panel.screens.append(screen)
        title = f' "{_one_line(self.title)}"' if self.title else ""
        # `_one_line` cannot take the `str` of a number with too many digits.
        name = f"Screen {shown(self.number)}{title}"
        # The panel reports the problems of all its screens when it closes.
        self._panel.problems += [f"{name}: {problem}" for problem in problems]


class _Container(_Block):
    def __init__(
        self,
        kind: str,
        options: Options,
        source: str,
        gap: int | tuple[int, int] | None,
        padding: int | tuple[int, int],
        columns: int | Sequence[int | str] = 1,
        rows: int | Sequence[int | str] | None = None,
        *,
        backdrop: Leaf | None = None,
        first: tuple[Leaf, ...] = (),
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

    def __enter__(self) -> None:
        self._claim()
        parent = _innermost(self.name, self.source)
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
        box = Box(
            self.name,
            (*self.first, *block.children, *(ended.unfinished if ended else ())),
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
    gap: int = GAP,
    padding: int | tuple[int, int] = SCREEN_PADDING,
    context: object = None,
    depth: int = 1,
) -> _Panel:
    """Collect the screens of a panel.

    *gap* is the gap of each screen, row, column and grid that is given none. *padding* is
    the padding of each screen that is given none. It is one number, or two: left and right,
    then top and bottom. `context` returns *context* inside the panel. *depth* is the number
    of calls from the line of the user to `panel`, as for `place`.

    Raises:
        LayoutError: a value is not allowed.
    """
    source = _source(depth, "panel")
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
    with the problems of all screens. *depth* is as for `place`.
    """
    source = _source(depth, "screen")
    return _Screen(number, title, gap, padding, source, top, reserved, problems, finish)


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

    A spacer with no size along its row or column fills like an object with ``grow=1``. It cannot
    have ``grow=0`` without a size there, because it would then take no space.
    """
    source = _source(1, "spacer")
    options = Options(width=width, height=height, grow=grow)
    _innermost("spacer", source).children.append(Spacer(options, source))


def place(
    make: Callable[[Rect], object],
    *,
    kind: str,
    size: tuple[int | None, int | None],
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
    fault: Callable[[int, int, int], str | None] | None = None,
    in_front: str = "",
    refused: bool = False,
    depth: int = 1,
) -> None:
    """Add an object to the open block.

    A function such as ``button()`` calls this. *kind* is its name. `Leaf` describes *make*,
    *size*, *name*, *problems*, *parts*, *spans*, *shape*, *inside*, *fault*, *in_front* and
    *refused*. *pressable* says that an operator presses the object. Error messages show *text*, *tag*
    and the line that called the function. *depth* is the number of functions between that line and
    `place`.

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
    )
    _innermost(kind, source, leaf).children.append(leaf)
