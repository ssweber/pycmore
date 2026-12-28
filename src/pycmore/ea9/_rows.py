"""Guess the rows and columns of a screen from the places of its objects, and write their code.

`arranged` makes the guess, and `body_code` writes it, for `pycmore.ea9._script`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from ._code import call, named, with_block
from ._object import StyledObject
from ._rect import Rect
from ._sizes import GAP, TOUCH

if TYPE_CHECKING:
    from ._script import Item

SLACK = 12
"""How many pixels two objects may overlap, or be out of line, and still form a row or a column."""
WIDE_GAP = 110
"""A gap with room for another object of the standard width stays open. Every other gap becomes the standard one."""
HIGH_GAP = TOUCH
"""The same for the height."""
ALIKE = 1.5
"""If the widest object of a row is at most this many times as wide as the narrowest one, all of them get the same width.

People place objects by hand, so the widths of equal buttons differ by some pixels, and a longer text got some more.
A field for a long text beside a short number is at least twice as wide.
"""


BY_HAND = 2
"""How many pixels the places and the sizes of two objects can differ if somebody meant one place for both."""


@dataclass(eq=False)
class Block:
    """Items beside each other (``row``), below each other (``column``), or in one place (``stack``)."""

    kind: str
    parts: Sequence[Block | Item]
    rect: Rect
    #: Whether the objects of a row keep their old widths, also if these are nearly equal. In a column, the rows
    #: then get the free space below them.
    keeps_sizes: bool = False


def _edges(rect: Rect, axis: int) -> tuple[int, int]:
    return (rect.x, rect.right) if axis == 0 else (rect.y, rect.bottom)


def _same_place(one: Rect, other: Rect) -> bool:
    """Return True if all four edges of both objects are nearly the same."""
    pairs = zip(
        (one.x, one.y, one.right, one.bottom),
        (other.x, other.y, other.right, other.bottom),
        strict=True,
    )
    return all(abs(a - b) <= SLACK for a, b in pairs)


def by_hand(one: Rect, other: Rect) -> bool:
    """Return whether the places and the sizes of the two differ by at most `BY_HAND` pixels."""
    pairs = (one.x, other.x), (one.y, other.y), (one.width, other.width), (one.height, other.height)
    return all(abs(a - b) <= BY_HAND for a, b in pairs)


def one_place(items: Sequence[Item]) -> list[list[Item]]:
    """Return the groups of *items* that lie in one place, each with its lowest object first.

    The places and the sizes of each two objects of a group are the same `by_hand`. Each object has a ``visible=``
    that no other one of its group has.
    """
    groups: list[list[Item]] = []
    for item in sorted(items, key=lambda item: item.layer):
        if not (shows := item.arguments.get("visible")):
            continue
        for group in groups:
            if all(
                shows != each.arguments["visible"] and by_hand(item.rect, each.rect)
                for each in group
            ):
                group.append(item)
                break
        else:
            groups.append([item])

    def is_free(group: Sequence[Item]) -> bool:
        """Return whether no other object lies between those of *group*, above one and below another.

        No object lies above a shape of *group* either, because a shape in a stack may not lie behind others.
        """
        low, high = group[0].layer, group[-1].layer
        shape = any(isinstance(each.obj, StyledObject) and each.obj.SHAPE for each in group)
        others = [
            i for i in items if low < i.layer and (shape or i.layer < high) and i not in group
        ]
        return not any(one.rect.overlaps(other.rect) for one in others for other in group)

    return [group for group in groups if len(group) > 1 and is_free(group)]


def has_middle(outer: Rect, inner: Rect) -> bool:
    """Return True if the middle of *inner* lies in *outer*."""
    x, y = inner.x + inner.width / 2, inner.y + inner.height / 2
    return outer.x < x < outer.right and outer.y < y < outer.bottom


def lie_apart(one: Rect, other: Rect) -> bool:
    """Return whether `cut` can put the two objects beside or below each other. Their edges may overlap a little."""
    for axis in (0, 1):
        (_, end), (start, stop) = sorted((_edges(one, axis), _edges(other, axis)))
        if start >= end - SLACK and (start + stop) / 2 > end:
            return True
    return False


def cut(items: Sequence[Item], axis: int) -> list[list[Item]]:
    """Return *items* in the parts that no object connects along *axis*, 0 for x and 1 for y."""
    parts: list[list[Item]] = []
    end = 0
    for item in sorted(items, key=lambda item: _edges(item.rect, axis)):
        start, stop = _edges(item.rect, axis)
        if not parts or (start >= end - SLACK and (start + stop) / 2 > end):
            parts.append([])
        parts[-1].append(item)
        end = max(end, stop)
    return parts


def arranged(items: Sequence[Item]) -> Block | Item | None:
    """Return *items* as rows and columns, or None if some of them overlap and are not in one place."""
    if len(items) == 1:
        return items[0]
    rects = [item.rect for item in items]
    x, y = min(rect.x for rect in rects), min(rect.y for rect in rects)
    right, bottom = max(rect.right for rect in rects), max(rect.bottom for rect in rects)
    around = Rect(x, y, right - x, bottom - y)
    for axis, kind in ((1, "column"), (0, "row")):
        if len(found := cut(items, axis)) > 1:
            parts = [part for each in found if (part := arranged(each)) is not None]
            return Block(kind, parts, around) if len(parts) == len(found) else None
    if not all(_same_place(rects[0], rect) for rect in rects):
        return None
    # The first object of a stack lies on top, and the last one of a screen does.
    return Block("stack", sorted(items, key=lambda item: -item.layer), around)


def leaves(node: Block | Item) -> list[Item]:
    """Return the items of *node* in the order in which `body_code` writes them."""
    if not isinstance(node, Block):
        return [node]
    return [item for part in node.parts for item in leaves(part)]


def rows_of(node: Block | Item) -> list[Block]:
    """Return *node* and the blocks in it that are a row of several objects."""
    if not isinstance(node, Block):
        return []
    inside = [row for part in node.parts for row in rows_of(part)]
    return [node, *inside] if node.kind == "row" and len(node.parts) > 1 else inside


def in_rows(column: Block, room: Rect) -> Block:
    """Return *column*, the one of a whole screen, with a row around each object that leaves much of *room* empty.

    A `spacer` in that row then takes the free space, and the object needs no width in pixels.
    """

    def leaves_room(part: Block | Item) -> bool:
        if isinstance(part, Block) or not part.made or _stays_small(part, "column"):
            return False
        # A row has the standard height, so a higher object stays as it is.
        free = max(part.rect.x - room.x, room.right - part.rect.right)
        return free >= WIDE_GAP and part.rect.height <= ALIKE * TOUCH

    parts = [Block("row", [p], p.rect) if leaves_room(p) else p for p in column.parts]
    return replace(column, parts=parts)


def _stays_small(part: Block | Item, kind: str) -> bool:
    """Return True for a picture, a line, a text in a column and a mark, which is a small shape. They do not grow."""
    if isinstance(part, Block):
        return all(_stays_small(each, "column") for each in part.parts)
    if part.function in ("box", "circle"):
        return min(part.rect.width, part.rect.height) < TOUCH / 2
    return part.function in ("picture", "line") or (part.function == "text" and kind == "column")


def _part_code(node: Block | Item, room: Rect, options: Mapping[str, Any], edge: int) -> str:
    """Return the code of *node*, which gets the *options* from its row or column. *room* is the space for it.

    *edge* is that of `body_code`.
    """
    if not isinstance(node, Block):
        return node.code(options) if node.made else f"{node.code({})}\n{_spacer(options)}"
    if node.kind == "stack":
        items = leaves(node)
        made = [item for item in items if item.made]
        if len(made) > 1:
            return with_block(call("stack", named(options)), [item.code({}) for item in items])
        said = [item.code({}) for item in items if not item.made]
        return "\n".join([*said, made[0].code(options) if made else _spacer(options)])
    body = body_code(node, room, edge)
    if options.get("grow") == 1 and any("grow=" in each for each in body):
        options = {}  # A row or a column grows by itself if one of its objects does.
    return with_block(call(node.kind, named(options)), body)


def _spacer(options: Mapping[str, Any]) -> str:
    # A spacer grows by itself.
    return call("spacer", named({n: v for n, v in options.items() if (n, v) != ("grow", 1)}))


def _spaces(gaps: Sequence[int], unit: int, wide: int) -> list[int]:
    """Return the ``grow=`` of a `spacer` in each of the *gaps*, or 0 for none. An object of *unit* pixels has 1."""
    # The gap beside a spacer is part of the free space. So no object gets smaller than *unit*.
    return [max(1, gap // (unit + GAP)) if gap >= wide else 0 for gap in gaps]


def _has_a_row(column: Block) -> bool:
    """Return whether *column* has a part that is no single object and does not stay small."""
    return any(isinstance(p, Block) and not _stays_small(p, "column") for p in column.parts)


def _has_equal_widths(row: Block, widths: Sequence[int]) -> bool:
    """Return whether the objects of *row* that grow get the same width. *widths* has their old ones."""
    only_texts = all(not isinstance(part, Block) and part.function == "text" for part in row.parts)
    # An object that grows makes its row higher, and a line of texts needs no height.
    return (
        bool(widths) and not (row.keeps_sizes or only_texts) and max(widths) <= ALIKE * min(widths)
    )


def body_code(block: Block, room: Rect, edge: int) -> list[str]:
    """Return the code of the parts of *block*, a row or a column in *room*.

    The old screen has no object to the right of *edge*. If a project moved to a larger panel, much of *room* is there.
    """
    axis = 0 if block.kind == "row" else 1
    wide, sides = (WIDE_GAP, HIGH_GAP), ("width", "height")
    spans = [_edges(part.rect, axis) for part in block.parts]
    start, stop = _edges(room, axis)

    def gaps_to(stop: int) -> list[int]:
        pairs = zip([(0, start), *spans], [*spans, (stop, 0)], strict=True)
        return [after[0] - before[1] for before, after in pairs]

    gaps = gaps_to(stop)
    fills = max(gaps) < wide[axis]
    small = [_stays_small(part, block.kind) for part in block.parts]
    # The row makes an object larger that is too small for a finger, so it counts as that large.
    sizes = [max(end - begin, TOUCH) for begin, end in spans]
    large = [size for size, keeps in zip(sizes, small, strict=True) if not keeps]
    least = min(large, default=1)
    # The grow= of each part, or None if it has a size in pixels. Then that of a spacer in each gap.
    grows = [max(1, round(size / least)) for size in sizes] if fills else None
    spaces = [int(gap >= wide[axis]) for gap in gaps[:-1]] + [0]
    if axis == 0 and _has_equal_widths(block, large):
        within = gaps_to(min(stop, edge))
        size = round(sum(large) / len(large))
        unit = min([size, *(gap for gap in within if gap >= WIDE_GAP)])
        grows, spaces = [round(size / unit)] * len(sizes), _spaces(within, unit, WIDE_GAP)
    elif axis and not (fills or block.keeps_sizes) and _has_a_row(block):
        # A row with a growing object grows too. The spacers keep it from filling the whole screen.
        grows = [max(1, round(size / least)) for size in sizes]
        spaces = _spaces(gaps, least, HIGH_GAP)
    found: list[str] = []
    for n, (part, size, keeps) in enumerate(zip(block.parts, sizes, small, strict=True)):
        if spaces[n]:
            found.append(_spacer({"grow": spaces[n]}))
        options: dict[str, Any] = {}
        if keeps and not isinstance(part, Block) and part.function in ("box", "circle", "picture"):
            options = {"width": part.rect.width, "height": part.rect.height}
        elif not keeps and grows:
            options["grow"] = grows[n]
        elif not keeps and not isinstance(part, Block):
            options[sides[axis]] = size
        if not keeps and not isinstance(part, Block) and part.made:
            own, whole = _edges(part.rect, 1 - axis), _edges(room, 1 - axis)
            last = min(whole[1], edge) if axis else whole[1]
            before, after = own[0] - whole[0], last - own[1]
            if max(before, after) >= wide[1 - axis]:
                options[sides[1 - axis]] = own[1] - own[0]
                if before > 2 * after:
                    name, side = (("vertical", "bottom"), ("horizontal", "right"))[axis]
                    options[name] = side
        inside = {"x": part.rect.x, "width": part.rect.width}
        if axis:
            inside = {"y": part.rect.y, "height": part.rect.height}
        found.append(_part_code(part, replace(room, **inside), options, edge))
    if spaces[-1]:
        found.append(_spacer({"grow": spaces[-1]}))
    return found
