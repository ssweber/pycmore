"""Guess the rows and columns of a screen from the places of its objects, and write their code.

`arranged` makes the guess, and `body_code` writes it, for `pycmore.ea9._script`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from ._code import call, named, with_block
from ._rect import Rect
from ._sizes import TOUCH

if TYPE_CHECKING:
    from ._script import Item

SLACK = 12
"""How many pixels two objects may overlap, or be out of line, and still form a row or a column."""
WIDE_GAP = 110
"""A gap with room for another object of the standard width stays open. Every other gap becomes the standard one."""
HIGH_GAP = TOUCH
"""The same for the height."""


@dataclass(eq=False)
class Block:
    """Items beside each other (``row``), below each other (``column``), or in one place (``stack``)."""

    kind: str
    parts: Sequence[Block | Item]
    rect: Rect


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


def _cut(items: Sequence[Item], axis: int) -> list[list[Item]]:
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
        if len(cut := _cut(items, axis)) > 1:
            parts = [part for each in cut if (part := arranged(each)) is not None]
            return Block(kind, parts, around) if len(parts) == len(cut) else None
    if not all(_same_place(rects[0], rect) for rect in rects):
        return None
    # The first object of a stack lies on top, and the last one of a screen does.
    return Block("stack", sorted(items, key=lambda item: -item.layer), around)


def leaves(node: Block | Item) -> list[Item]:
    """Return the items of *node* in the order in which `body_code` writes them."""
    if not isinstance(node, Block):
        return [node]
    return [item for part in node.parts for item in leaves(part)]


def _stays_small(part: Block | Item, kind: str) -> bool:
    """Return True for a picture, a line, a text in a column and a mark, which is a small shape. They do not grow."""
    if isinstance(part, Block):
        return all(_stays_small(each, "column") for each in part.parts)
    if part.function in ("box", "circle"):
        return min(part.rect.width, part.rect.height) < TOUCH / 2
    return part.function in ("picture", "line") or (part.function == "text" and kind == "column")


def _part_code(node: Block | Item, room: Rect, options: Mapping[str, Any]) -> str:
    """Return the code of *node*, which gets the *options* from its row or column. *room* is the space for it."""
    if not isinstance(node, Block):
        return node.code(options) if node.made else f"{node.code({})}\n{_spacer(options)}"
    if node.kind == "stack":
        items = leaves(node)
        made = [item for item in items if item.made]
        if len(made) > 1:
            return with_block(call("stack", named(options)), [item.code({}) for item in items])
        said = [item.code({}) for item in items if not item.made]
        return "\n".join([*said, made[0].code(options) if made else _spacer(options)])
    body = body_code(node, room)
    if options.get("grow") == 1 and any("grow=" in each for each in body):
        options = {}  # A row or a column grows by itself if one of its objects does.
    return with_block(call(node.kind, named(options)), body)


def _spacer(options: Mapping[str, Any]) -> str:
    # A spacer grows by itself.
    return call("spacer", named({n: v for n, v in options.items() if (n, v) != ("grow", 1)}))


def body_code(block: Block, room: Rect) -> list[str]:
    """Return the code of the parts of *block*, a row or a column in *room*."""
    axis = 0 if block.kind == "row" else 1
    wide, sides = (WIDE_GAP, HIGH_GAP), ("width", "height")
    spans = [_edges(part.rect, axis) for part in block.parts]
    start, stop = _edges(room, axis)
    gaps = [b[0] - a[1] for a, b in zip([(0, start), *spans], [*spans, (stop, 0)], strict=True)]
    fills = max(gaps) < wide[axis]
    small = [_stays_small(part, block.kind) for part in block.parts]
    # The row makes an object larger that is too small for a finger, so it counts as that large.
    sizes = [max(end - begin, TOUCH) for begin, end in spans]
    least = min((size for size, keeps in zip(sizes, small, strict=True) if not keeps), default=1)
    found: list[str] = []
    for part, gap, size, keeps in zip(block.parts, gaps, sizes, small, strict=False):
        if gap >= wide[axis]:
            found.append("spacer()")
        options: dict[str, Any] = {}
        if keeps and not isinstance(part, Block) and part.function in ("box", "circle", "picture"):
            options = {"width": part.rect.width, "height": part.rect.height}
        elif not keeps and fills:
            options["grow"] = max(1, round(size / least))
        elif not keeps and not isinstance(part, Block):
            options[sides[axis]] = size
        if not keeps and not isinstance(part, Block) and part.made:
            own, whole = _edges(part.rect, 1 - axis), _edges(room, 1 - axis)
            before, after = own[0] - whole[0], whole[1] - own[1]
            if max(before, after) >= wide[1 - axis]:
                options[sides[1 - axis]] = own[1] - own[0]
                if before > 2 * after:
                    name, side = (("vertical", "bottom"), ("horizontal", "right"))[axis]
                    options[name] = side
        inside = {"x": part.rect.x, "width": part.rect.width}
        if axis:
            inside = {"y": part.rect.y, "height": part.rect.height}
        found.append(_part_code(part, replace(room, **inside), options))
    return found
