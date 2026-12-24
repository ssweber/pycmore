"""Check that each tag of a panel is one number to the operator.

If a tag holds whole numbers, an object with `decimals=` only puts a point into the number: 505 shows as 50.5.
Another object of the same tag can show 505, or compare the tag with 80 where the author means 80.0.

Each type says what it does with a tag. `StyledObject.tag_points` yields the tags that the operator reads or
enters, and `StyledObject.tag_numbers` the numbers that C-more compares with a tag or writes to it.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from typing import TYPE_CHECKING, NamedTuple

from ..tags import Tag, TagDataType
from ._checks import _comparisons, call_of
from ._object import ProjectContents, StyledObject, get_field
from ._schema import WHOLE_NUMBERS, Condition
from ._values import shown

if TYPE_CHECKING:
    from .objects import Screen

_EXAMPLE = 505
_UP = (Condition.GREATER, Condition.GREATER_OR_EQUAL)
_DOWN = (Condition.LESS, Condition.LESS_OR_EQUAL)


class _Use(NamedTuple):
    """What an object does with a tag."""

    call: str
    point: int | str | None
    """What `StyledObject.tag_points` yields, or None if the operator does not read the number there."""
    numbers: list[tuple[float, ...]]
    """What `StyledObject.tag_numbers` yields."""
    comparisons: list[tuple[Condition, float]]
    has_decimals: bool
    """Whether the function of the object has `decimals=` for a tag that holds whole numbers."""
    shares: bool
    """Whether other tags of the object have the same range, as in a `trend` with several lines."""


class _Limits(NamedTuple):
    """The limits of an object that shows a tag with a point, as the tag has them."""

    low: float
    high: float
    places: int


def number_warnings(screens: Iterable[Screen], tags: Mapping[str, Tag]) -> Iterator[str]:
    """Yield a warning for each object for which a tag is another number than for an object with a point.

    There is one for each tag and object. *tags* are those that are known.
    """
    uses: dict[str, list[_Use]] = {}
    for screen in screens:
        for obj in screen.objects:
            if isinstance(obj, StyledObject):
                for name, use in _uses(obj, f"{call_of(obj)} on screen {screen.number}", tags):
                    uses.setdefault(name, []).append(use)
    for name, found in uses.items():
        first = next((use for use in found if use.point), None)
        if first is None:
            continue
        with_limits = [
            (use, _Limits(*numbers, use.point))
            for use in found
            if isinstance(use.point, int) and use.point
            for numbers in use.numbers
            if len(numbers) == 2 and numbers[0] < numbers[1]
        ]
        for use in found:
            if use.point is not None and _differs(use.point, first.point):
                yield _point_warning(name, use, first)
            elif with_limits and (wrong := _wrong_number(use, [each for _, each in with_limits])):
                yield _number_warning(name, use, wrong, with_limits[0][0])


def _uses(obj: StyledObject, call: str, tags: Mapping[str, Tag]) -> Iterator[tuple[str, _Use]]:
    """Yield the name of each tag of *obj* that holds whole numbers, and what *obj* does with it."""
    obj = obj.in_file(ProjectContents(tags, None))[0]  # With the numbers in the tag.
    points = {get_field(obj, path): point for path, point in obj.tag_points()}
    numbers: dict[str, list[tuple[float, ...]]] = {}
    for name, found in obj.tag_numbers():
        numbers.setdefault(name, []).append(found)
    comparisons: dict[str, list[tuple[Condition, float]]] = {}
    for _, group, tag in _comparisons(obj, tags):
        if group.value is not None:
            compared = Condition(group.condition or Condition.EQUAL), group.value
            comparisons.setdefault(tag.tag_name, []).append(compared)
    for name in {**points, **numbers, **comparisons}:
        kind = tags[name].data_type if name in tags else None
        if kind in WHOLE_NUMBERS and kind != TagDataType.DISCRETE:
            own = numbers.get(name, []), comparisons.get(name, [])
            shares = any(len(each) == 2 for each in own[0]) and len(numbers) > 1
            yield name, _Use(call, points.get(name), *own, hasattr(obj, "POINT"), shares)


def _differs(one: int | str, two: int | str | None) -> bool:
    """Return whether two objects surely show the same number in two ways.

    A tag can set the point where another object has it with `decimals=`. Nothing tells whether it does.
    """
    return one != two and (isinstance(one, int) and isinstance(two, int) or 0 in (one, two))


def _wrong_number(use: _Use, limits: list[_Limits]) -> tuple[float, ...] | None:
    """Return the numbers of *use* that look like those that the operator reads, or None.

    *limits* are those of the other objects. A number can be right if it is right for one of them.
    """
    # An object that shows the number has converted its own numbers.
    numbers = use.numbers if use.point is None else []
    ranges = [each for each in numbers if len(each) == 2]
    # The other numbers of an object with a range, such as the edges of zones, count as the range does.
    for each in ranges or numbers:
        check = _is_far if ranges else _is_outside
        if all(check(each, there) for there in limits):
            return each
    for condition, value in use.comparisons:
        if all(_is_outside((value,), there) for there in limits) or all(
            _is_nearly_always(condition, value, there) for there in limits
        ):
            return (value,)
    return None


def _is_far(numbers: tuple[float, ...], there: _Limits) -> bool:
    """Return whether a range has a fifth of *there* or less, and numbers that the operator reads there.

    A range for a part of the numbers is allowed. So its numbers must also be at most twice those that the
    operator reads. The sign does not count.
    """
    low, high = numbers
    largest = max(abs(there.low), abs(there.high)) / 10**there.places
    return 5 * (high - low) <= there.high - there.low and max(abs(low), abs(high)) <= 2 * largest


def _is_outside(numbers: tuple[float, ...], there: _Limits) -> bool:
    """Return whether a number is outside the limits, and inside them as the operator reads it."""
    (value,) = numbers
    seen = value * 10**there.places
    return not there.low <= value <= there.high and there.low <= seen <= there.high


def _is_nearly_always(condition: Condition, value: float, there: _Limits) -> bool:
    """Return whether a comparison is true for at least 4/5 of the limits, but should be for less than half.

    The second part takes *value* as the operator reads it. So ``when("Level", ">", 80)`` is wrong for 0.0 to 100.0. The comparison is then true above 8.0.
    """

    def part(value: float) -> float:
        above = (there.high - value) / (there.high - there.low)
        return min(1, max(0, above if condition in _UP else 1 - above))

    if condition not in (*_UP, *_DOWN):
        return False
    return part(value) >= 0.8 and 0 < part(value * 10**there.places) < 0.5


def _point_warning(name: str, here: _Use, there: _Use) -> str:
    """Return the warning that *here* and *there* put the point of the tag *name* at two places."""
    text = f"{here.call} uses the tag {name!r} with other decimals than {there.call}. "
    if isinstance(here.point, str) or isinstance(there.point, str):
        by_tag = here.point if isinstance(here.point, str) else there.point
        side, other = ("here", "there") if by_tag == here.point else ("there", "here")
        return (
            f"{text}{_EXAMPLE} in the tag shows as {_EXAMPLE} {other}. The tag {by_tag!r} sets the point "
            f"{side}, so {_EXAMPLE} can show as {_seen(_EXAMPLE, 1)}. Use the same decimals in both."
        )
    one, two = (_seen(_EXAMPLE, use.point) for use in (here, there))
    advice = "Pass the same decimals= to both."
    if not here.has_decimals:
        advice = "The first object has no decimals=. Use a numeric_entry in its place."
    return f"{text}{_EXAMPLE} in the tag shows as {one} here and as {two} there. {advice}"


def _number_warning(name: str, here: _Use, numbers: tuple[float, ...], there: _Use) -> str:
    """Return the warning that *here* has *numbers* as the operator reads them at *there*."""
    places = there.point
    assert isinstance(places, int)

    def said(each: Iterable[str]) -> str:
        return " to ".join(each)

    kind = "numbers" if len(numbers) > 1 else "a number"
    more = (
        " If its other tags count in another way, use an object of its own for each."
        if here.shares
        else ""
    )
    shows = "it" if there is here else there.call
    return (
        f"{here.call} uses {said(map(_whole, numbers))} as {kind} in the tag {name!r}. To the "
        f"operator, that is {said(_seen(each, places) for each in numbers)}, because {shows} shows "
        f"the tag with decimals={places}. If you mean {said(f'{each:.{places}f}' for each in numbers)}, pass "
        f"{said(_whole(each * 10**places) for each in numbers)}.{more}"
    )


def _whole(value: float) -> str:
    return shown(int(value) if value == int(value) else value)


def _seen(value: float, places: int | str | None) -> str:
    """Return the number *value* of a tag as an object with *places* digits after the point shows it."""
    places = places if isinstance(places, int) else 0
    return f"{value / 10**places:.{places}f}"
