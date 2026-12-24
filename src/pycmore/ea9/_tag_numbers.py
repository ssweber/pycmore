"""Check that each tag of a panel is one number to the operator.

If a tag holds whole numbers, an object with `decimals=` only puts a point into the number: 505 shows as 50.5.
Another object of the same tag can show 505, or compare the tag with 80 where the author means 80.0.

Each type says what it does with a tag. `StyledObject.tag_points` yields the tags that the operator reads or
enters, and `StyledObject.tag_numbers` the numbers that C-more compares with a tag or writes to it.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Iterable, Iterator, Mapping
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


class NumberWarning(NamedTuple):
    """A warning about the objects that one line of code adds."""

    text: str
    about: tuple[object, ...]
    """What the warning is about. `number_warnings` does not warn about it again if it is in *told*."""


class _Use(NamedTuple):
    """What an object does with a tag."""

    call: str
    line: object
    """The line of code that added the object, with its function, or the number of the object without one."""
    number: int
    """The number of the object. No two objects have the same one."""
    screen: int
    point: int | str | None
    """What `StyledObject.tag_points` yields, or None if the operator does not read the number there."""
    numbers: list[tuple[float, ...]]
    """What `StyledObject.tag_numbers` yields."""
    comparisons: list[tuple[Condition, float]]
    has_decimals: bool
    """Whether the function of the object has `decimals=` for a tag that holds whole numbers."""
    shares: bool
    """Whether other tags of the object have the same range, as in a `trend` with several lines."""

    @property
    def function(self) -> str:
        """The name of the function that added the object, such as ``trend``."""
        return self.call.partition(" ")[0]


class _Limits(NamedTuple):
    """The lowest and the highest number of a tag, as the tag has them."""

    low: float
    high: float
    places: int
    """The number of digits after the point that the operator reads."""
    shows: _Use
    """The object that shows the tag with *places*."""
    has: _Use
    """The object with the limits."""

    @property
    def largest(self) -> float:
        """The largest number without its sign."""
        return max(abs(self.low), abs(self.high))


class _Fault(NamedTuple):
    """An object for which a tag is another number than for the operator."""

    tag: str
    use: _Use
    wrong: object
    """The numbers of the object, or its number of digits after the point."""
    text: str

    @property
    def about(self) -> tuple[object, ...]:
        """What says that a second warning is about the same."""
        return self.tag, self.use.line, self.wrong


def number_warnings(
    screens: Iterable[Screen], tags: Mapping[str, Tag], told: Collection[object] = ()
) -> Iterator[NumberWarning]:
    """Yield a warning for each line of code with an object for which a tag is not the number that it should be.

    If one object has a fault with several tags, there is a warning for each of them. *tags* are those that
    are known. *told* has the `NumberWarning.about` of the earlier warnings.
    """
    uses: dict[str, list[_Use]] = {}
    count = 0
    for screen in screens:
        for obj in screen.objects:
            if isinstance(obj, StyledObject):
                count += 1
                for name, use in _uses(obj, count, screen.number, tags):
                    uses.setdefault(name, []).append(use)
    lines: dict[object, list[_Fault]] = {}
    for name, found in uses.items():
        for fault in _faults(name, found):
            if fault.about not in told:
                lines.setdefault(fault.use.line, []).append(fault)
    for faults in lines.values():
        first = [each for each in faults if each.use.number == faults[0].use.number]
        more = _said_again(first, faults)
        for each in first:
            yield NumberWarning(each.text + more, tuple(fault.about for fault in faults))


def _said_again(first: list[_Fault], faults: list[_Fault]) -> str:
    """Return the sentence that the line of *first* has other objects with a fault, or an empty text."""
    objects, screens, tags = (
        len({each.use.number for each in faults}),
        len({each.use.screen for each in faults}),
        len({each.tag for each in faults}),
    )
    if objects == 1:
        return ""
    parts = [f" on {screens} screens"] * (screens > 1) + [f" for {tags} tags"] * (tags > len(first))
    return f" The same line of code does this{','.join(parts) or f' {objects} times'}."


def _uses(
    obj: StyledObject, number: int, screen: int, tags: Mapping[str, Tag]
) -> Iterator[tuple[str, _Use]]:
    """Yield the name of each tag of *obj* that holds whole numbers, and what *obj* does with it."""
    call = call_of(obj)
    # `added_by` ends with the file and the line.
    line = (call.partition(" ")[0], call.rpartition(" at ")[2]) if obj.added_by else number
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
            yield (
                name,
                _Use(
                    f"{call} on screen {screen}",
                    line,
                    number,
                    screen,
                    points.get(name),
                    own := numbers.get(name, []),
                    comparisons.get(name, []),
                    hasattr(obj, "POINT"),
                    len(numbers) > 1 and any(len(each) == 2 for each in own),
                ),
            )


def _faults(name: str, uses: list[_Use]) -> Iterator[_Fault]:
    """Yield each fault of *uses*, the objects of the tag *name*. The order of the objects changes only which
    of them a warning names.
    """
    fixed = [(use, use.point) for use in uses if isinstance(use.point, int) and use.point]
    if fixed:
        # Most objects are right, so compare with the usual number of digits after the point.
        count = Counter(point for _, point in fixed)
        first, places = max(fixed, key=lambda each: (count[each[1]], -each[1]))
        limits = _limits(uses, first, places)
    else:
        by_tag = next((use for use in uses if isinstance(use.point, str)), None)
        if by_tag is None:
            return
        first, limits = by_tag, []
    for use in uses:
        if use.point is not None and _differs(use.point, first.point):
            yield _Fault(name, use, use.point, _point_warning(name, use, first))
        elif limits and (wrong := _wrong_number(use, limits)):
            yield _Fault(name, use, wrong, _number_warning(name, use, wrong, limits[0]))


def _limits(uses: list[_Use], first: _Use, places: int) -> list[_Limits]:
    """Return the limits of the objects that show the tag with a point.

    If none of them has limits, return the widest range of an object that uses the number in the tag, such as
    a `trend`. The operator reads it with the *places* of *first*.
    """
    ranges = [
        (use, each) for use in uses for each in use.numbers if len(each) == 2 and each[0] < each[1]
    ]
    if found := [
        _Limits(*each, use.point, use, use)
        for use, each in ranges
        if isinstance(use.point, int) and use.point
    ]:
        return found
    in_tag = [_Limits(*each, places, first, use) for use, each in ranges if not use.point]
    return sorted(in_tag, key=lambda each: (each.low - each.high, each.low))[:1]


def _differs(one: int | str, two: int | str | None) -> bool:
    """Return whether two objects surely show the same number in two ways.

    A tag can set the point where another object has it with `decimals=`. Nothing tells whether it does.
    """
    return one != two and (isinstance(one, int) and isinstance(two, int) or 0 in (one, two))


def _wrong_number(use: _Use, limits: list[_Limits]) -> tuple[float, ...] | None:
    """Return the numbers of *use* that do not fit to *limits*, or None.

    *limits* are those of other objects. A number can be right if it is right for one of them.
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
        if all(_is_misleading(condition, value, there) for there in limits):
            return (value,)
    return None


def _is_far(numbers: tuple[float, ...], there: _Limits) -> bool:
    """Return whether a range is far too small or far too large for *there*.

    It is too small if it has a fifth of the limits or less, and too large if it has five times the limits or
    more. A range for a part of the numbers is allowed, and also limits for a part of the range. So with the
    point one digit further, the largest number must also be about that of *there*. The sign does not count.
    """
    low, high = numbers
    size, limits, largest = high - low, there.high - there.low, max(abs(low), abs(high))
    too_small = 5 * size <= limits and 10 * largest <= 2 * there.largest
    return too_small or (size >= 5 * limits and largest / 10 >= there.largest / 2)


def _is_outside(numbers: tuple[float, ...], there: _Limits) -> bool:
    """Return whether a number is at least 5 times too small or too large for the limits.

    A number that is too small also counts if it fits into the limits as the operator reads it, such as 50 for
    20.0 to 80.0. A number just outside can be right, such as that of an alarm. The sign does not count. 0 is
    the same number with a point and without.
    """
    (value,) = numbers
    if value == 0 or there.low <= value <= there.high:
        return False
    smallest = 0 if there.low <= 0 <= there.high else min(abs(there.low), abs(there.high))
    if abs(value) < smallest:
        return 5 * abs(value) <= smallest or _fits_as_read(value, there)
    return abs(value) >= 5 * there.largest


def _fits_as_read(value: float, there: _Limits) -> bool:
    """Return whether *value* is inside the limits if the author forgot digits after the point."""
    return any(
        there.low <= value * 10**places <= there.high for places in range(1, there.places + 1)
    )


def _is_misleading(condition: Condition, value: float, there: _Limits) -> bool:
    """Return whether a comparison is not the one that an author can mean for *there*.

    It is wrong in each of these cases:

    - `_is_outside` is true for *value*, and the comparison is never true inside the limits.
    - *value* is outside them, and inside as the operator reads it.
    - It is true for at least 4/5 of the limits, and for less than half as the operator reads it. So
      ``when("Level", ">", 80)`` is wrong for 0.0 to 100.0. The comparison is true above 8.0.
    """
    never = {
        Condition.GREATER: value >= there.high,
        Condition.GREATER_OR_EQUAL: value > there.high,
        Condition.LESS: value <= there.low,
        Condition.LESS_OR_EQUAL: value < there.low,
        Condition.EQUAL: True,
    }
    seen = [value * 10**places for places in range(1, there.places + 1)]
    if _is_outside((value,), there) and (never.get(condition) or _fits_as_read(value, there)):
        return True

    def part(value: float) -> float:
        above = (there.high - value) / (there.high - there.low)
        return min(1, max(0, above if condition in _UP else 1 - above))

    if condition not in (*_UP, *_DOWN):
        return False
    return part(value) >= 0.8 and any(0 < part(each) < 0.5 for each in seen)


def _meant(numbers: tuple[float, ...], there: _Limits) -> tuple[float, ...] | None:
    """Return *numbers* with the point at another place, so that they fit to *there*, or None.

    If more than one place is possible, take the one for the largest numbers.
    """
    for places in range(there.places, -there.places - 1, -1):
        moved = [each * 10**places if places > 0 else each / 10**-places for each in numbers]
        if places == 0 or any(each != int(each) for each in moved):
            continue
        fits = [
            abs(each) <= 2 * there.largest if len(numbers) == 2 else there.low <= each <= there.high
            for each in moved
        ]
        if all(fits):
            return tuple(moved)
    return None


def _point_warning(name: str, here: _Use, there: _Use) -> str:
    """Return the warning that *here* and *there* put the point of the tag *name* at two places."""
    text = f"{here.call} uses the tag {name!r} with other decimals than {there.call}. "
    if isinstance(there.point, str):
        return (
            f"{text}{_EXAMPLE} in the tag shows as {_EXAMPLE} here. The tag {there.point!r} sets the "
            f"point there, so {_EXAMPLE} can show as {_seen(_EXAMPLE, 1)}. Let {there.point!r} set the "
            "point in both, or pass the same decimals= to both."
        )
    one, two = (_seen(_EXAMPLE, use.point) for use in (here, there))
    advice = "Pass the same decimals= to both."
    if not here.has_decimals:
        advice = f"A {here.function} has no decimals=. Use a numeric_entry in its place."
    return f"{text}{_EXAMPLE} in the tag shows as {one} here and as {two} there. {advice}"


def _number_warning(name: str, here: _Use, numbers: tuple[float, ...], there: _Limits) -> str:
    """Return the warning that the *numbers* of *here* do not fit to *there*."""

    def seen(each: Iterable[float]) -> str:
        return " to ".join(_seen(value, there.places) for value in each)

    def in_tag(each: Iterable[float]) -> str:
        return " to ".join(map(_whole, each))

    kind = "numbers" if len(numbers) > 1 else "a number"
    shows = "it" if there.shows is here else there.shows.call
    if there.has is here:
        limits = "Its limits"
    else:
        limits = f"The limits {'there' if there.has is there.shows else f'of {there.has.call}'}"
    advice = more = ""
    if meant := _meant(numbers, there):
        advice = f" If you mean {seen(meant)}, pass {in_tag(meant)}."
    if here.shares:
        what = here.function
        more = f" If the other tags of the {what} have no point, make a {what} for each."
    return (
        f"{here.call} uses {in_tag(numbers)} as {kind} in the tag {name!r}. To the operator, that is "
        f"{seen(numbers)}, because {shows} shows the tag with decimals={there.places}. {limits} are "
        f"{seen((there.low, there.high))}.{advice}{more}"
    )


def _whole(value: float) -> str:
    return shown(int(value) if value == int(value) else value)


def _seen(value: float, places: int | str | None) -> str:
    """Return the number *value* of a tag as an object with *places* digits after the point shows it."""
    places = places if isinstance(places, int) else 0
    return f"{value / 10**places:.{places}f}"
