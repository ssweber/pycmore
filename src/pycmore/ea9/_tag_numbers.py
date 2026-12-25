"""Check that each tag of a panel is one number to the operator.

If a tag holds whole numbers, an object with `decimals=` only puts a point into the number: 505 shows as 50.5.
Another object of the same tag can show 505, or compare the tag with 80 where the author means 80.0.

Each type says what it does with a tag. `StyledObject.tag_points` yields the tags that the operator reads or
enters, and `StyledObject.tag_numbers` the numbers that C-more compares with a tag or writes to it.
`StyledObject.tag_copies` yields two tags that get the same number, so both need the same point.
"""

from __future__ import annotations

import re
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
    digits: bool = True
    """Whether the operator reads the number in digits. `StyledObject.shows_number` says so."""
    unmarked: bool = False
    """Whether only the limits of the object say where the point is, as for a bar without any numbers."""
    source: str | None = None
    """The tag whose number a press copies to this one."""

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
    screens: Iterable[Screen],
    tags: Mapping[str, Tag],
    told: Collection[object] = (),
    alarms: Iterable[tuple[str, str, Condition, float]] = (),
) -> Iterator[NumberWarning]:
    """Yield a warning for each line of code with an object for which a tag is not the number that it should be.

    If one object has a fault with several tags, there is a warning for each of them. *tags* are those that
    are known. *told* has the `NumberWarning.about` of the earlier warnings. *alarms* are those of a C-more
    Micro. Each has the words for the alarm, the name of its tag, the comparison and the number.
    """
    uses: dict[str, list[_Use]] = {}
    count = 0
    for screen in screens:
        for obj in screen.objects:
            if isinstance(obj, StyledObject) and not obj.is_label:
                count += 1
                for name, use in _uses(obj, count, screen.number, tags):
                    uses.setdefault(name, []).append(use)
    for number, (call, name, condition, value) in enumerate(alarms, count + 1):
        if name in tags and tags[name].data_type != TagDataType.DISCRETE:
            use = _Use(call, number, number, 0, None, [], [(condition, value)], False, False)
            uses.setdefault(name, []).append(use)
    lines: dict[object, list[_Fault]] = {}
    for name, found in uses.items():
        for fault in (*_faults(name, found), *_copy_faults(name, uses)):
            if fault.about not in told:
                lines.setdefault(fault.use.line, []).append(fault)
    for faults in lines.values():
        first = [each for each in faults if each.use.number == faults[0].use.number]
        more = _said_again(first, faults)
        for each in first:
            yield NumberWarning(each.text + more, tuple(fault.about for fault in faults))


def _said_again(first: list[_Fault], faults: list[_Fault]) -> str:
    """Return the sentence that the line of *first* has other objects with a fault, or an empty text."""
    objects, screens = (
        len({each.use.number for each in faults}),
        len({each.use.screen for each in faults}),
    )
    if objects == 1:
        return ""
    tags = list(dict.fromkeys(each.tag for each in faults))
    parts = [f" on {screens} screens"] * (screens > 1)
    if len(tags) > len(first):
        parts.append(f" for the tags {', '.join(map(repr, tags))}")
    return f" The same line of code does this{','.join(parts) or f' {objects} times'}."


def _uses(
    obj: StyledObject, number: int, screen: int, tags: Mapping[str, Tag]
) -> Iterator[tuple[str, _Use]]:
    """Yield the name of each tag of *obj* that holds whole numbers, and what *obj* does with it."""
    call = call_of(obj)
    # `added_by` ends with the file and the line, and can have a note about the caller or about a loop.
    place = re.sub(r" \((called from .*|call \d+)\)$", "", call).rpartition(" at ")[2]
    line = (call.partition(" ")[0], place) if obj.added_by else number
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
    sources = {name: source for source, name in obj.tag_copies()}
    for name in {**points, **numbers, **comparisons, **sources}:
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
                    obj.shows_number(),
                    name in points and points[name] is None,
                    sources.get(name),
                ),
            )


def _usual(uses: Iterable[_Use]) -> _Use | None:
    """Return the first of *uses* with the usual number of digits after the point, or None if none is known.

    Most objects are right, so they say where the point is. 0 counts only if all objects have it.
    """
    known = [(use, use.point) for use in uses if isinstance(use.point, int)]
    fixed = [each for each in known if each[1]] or known
    count = Counter(point for _, point in fixed)
    return max(fixed, key=lambda each: (count[each[1]], -each[1]), default=(None, 0))[0]


def _pointed(uses: list[_Use]) -> _Use | None:
    """Return the object of *uses* that says where the point is, or None if no object shows the tag with one."""
    first = _usual(uses)
    if first is not None and first.point:
        return first
    return next((use for use in uses if isinstance(use.point, str)), None)


def _copy_faults(name: str, uses: Mapping[str, list[_Use]]) -> Iterator[_Fault]:
    """Yield a fault for each object that copies a number to the tag *name* from a tag with another point.

    If no object shows the tag *name*, compare the tags that the objects copy to it with the first of them.
    """
    read = [(use, there) for use in uses[name] if (there := _usual(uses.get(use.source or "", ())))]
    other, more, here = name, "", _usual(uses[name])
    if here is None and read:
        other, here = str(read[0][0].source), read[0][1]
        more = f" {read[0][0].call} writes the number of {other!r} to {name!r} too."
    for use, there in read:
        if here is None or here.point == there.point:
            continue
        one, two = (_seen(_EXAMPLE, each.point) for each in (there, here))
        verb, word = _says(there, here)
        advice = "Pass the same decimals= to both."
        for scale, other_use in ((there, here), (here, there)):
            if _is_bare_scale(scale):
                advice = _scale_advice(scale, f"decimals={other_use.point} and", scale.call)
        yield _Fault(
            name,
            use,
            use.source,
            f"{use.call} writes the number of the tag {use.source!r} to {name!r}.{more} The operator reads "
            f"{use.source!r} and {other!r} with different decimals. {_EXAMPLE} {verb} {word} {one} in "
            f"{there.call} and {word} {two} in {here.call}. {advice}",
        )
    if _usual(uses[name]) is None:
        yield from _copy_range_faults(name, uses)


def _copy_range_faults(name: str, uses: Mapping[str, list[_Use]]) -> Iterator[_Fault]:
    """Yield a fault for each scale without any numbers for the tag *name*, if an object copies a number to that
    tag from one with a point, and no object shows the tag *name*.
    """
    for copy in uses[name]:
        source = uses.get(copy.source or "", [])
        if (there := _pointed(source)) is None:
            continue
        for use in uses[name]:
            if own := _unlike_others(use, _ranges(source)):
                text = f"{copy.call} writes the number of the tag {copy.source!r} to {name!r}. "
                yield _Fault(name, use, own, text + _range_warning(name, use, own, there))
        return


def _faults(name: str, uses: list[_Use]) -> Iterator[_Fault]:
    """Yield each fault of *uses*, the objects of the tag *name*. The order of the objects changes only which
    of them a warning names.
    """
    if (first := _pointed(uses)) is None:
        return
    limits = _limits(uses, first, first.point) if isinstance(first.point, int) else []
    known = _ranges(uses)
    if limits:
        # The author can also pass the numbers that the operator reads. `_wrong_number` tells whether they did.
        known |= {_as_operator(each, limits[0].places) for each in known}
    for use in uses:
        if use.point is not None and _differs(use.point, first.point):
            yield _Fault(name, use, use.point, _point_warning(name, use, first))
        elif own := _unlike_others(use, known):
            yield _Fault(name, use, own, _range_warning(name, use, own, first))
        elif limits and (wrong := _wrong_number(use, limits)):
            yield _Fault(name, use, wrong, _number_warning(name, use, wrong, limits[0]))


def _limits(uses: list[_Use], first: _Use, places: int) -> list[_Limits]:
    """Return the limits of the objects that show the tag with a point, those with *places* first.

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
        return sorted(found, key=lambda each: each.places != places)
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
        wrong = _is_wrong_range if ranges else _is_wrong
        if all(wrong(each, there) for there in limits):
            return each
    for condition, value in use.comparisons:
        if all(_is_misleading(condition, value, there) for there in limits):
            return (value,)
    return None


def _ranges(uses: Iterable[_Use]) -> set[tuple[float, ...]]:
    """Return the ranges of the objects of *uses* with a point, as the tag has them."""
    return {each for use in uses if use.point for each in use.numbers if len(each) == 2}


def _unlike_others(use: _Use, known: Collection[tuple[float, ...]]) -> tuple[float, ...] | None:
    """Return the range of *use*, such as a bar without any numbers, if nothing tells which numbers its author means.

    Return None if it is one of *known*, the ranges that other objects explain.
    """
    ranges = (each for each in use.numbers if len(each) == 2)
    return next((each for each in ranges if each not in known), None) if use.unmarked else None


def _as_operator(numbers: tuple[float, ...], places: int) -> tuple[float, ...]:
    """Return the numbers that the operator reads for *numbers* in the tag, such as 80 for 800."""
    return tuple(each / 10**places for each in numbers)


def _as_read(numbers: tuple[float, ...], there: _Limits) -> tuple[float, ...]:
    """Return the numbers for the tag if the author passed those that the operator reads, such as 800 for 80."""
    return tuple(each * 10**there.places for each in numbers)


def _is_wrong(numbers: tuple[float, ...], there: _Limits) -> bool:
    """Return whether a number is outside the limits, and inside as the operator reads it.

    Another number outside can be right, such as that of an alarm or of a broken sensor. 0 is the same number
    with a point and without.
    """
    (value,), (read,) = numbers, _as_read(numbers, there)
    return value != 0 and not there.low <= value <= there.high and there.low <= read <= there.high


def _is_wrong_range(numbers: tuple[float, ...], there: _Limits) -> bool:
    """Return whether a range has at most a fifth of the limits, and fits to them as the operator reads it.

    Another range can be right. A close view has a part of the limits, and an entry can have narrow limits.
    A close view near zero, such as 0.0 to 10.0 of 100.0, looks the same as a mistake.
    """

    def part(numbers: tuple[float, ...]) -> float:
        low, high = numbers
        return (min(high, there.high) - max(low, there.low)) / (there.high - there.low)

    read = _as_read(numbers, there)
    return part(numbers) <= 0.2 and part(read) >= 0.5 and max(map(abs, read)) <= 2 * there.largest


def _is_misleading(condition: Condition, value: float, there: _Limits) -> bool:
    """Return whether a comparison is not the one that the author means.

    It is not in each of these cases:

    - `_is_wrong` is true for *value*.
    - The comparison is true for at least 4/5 of the limits, and for less than half as the operator reads it.
      So ``when("Level", ">", 80)`` is wrong for 0.0 to 100.0. The comparison is true above 8.0.
    - It is a low alarm that is just below the limits as the operator reads it. So
      ``when("Level", "<", 15)`` is wrong for 20.0 to 80.0. The alarm would come below 1.5.
    """

    def part(value: float) -> float:
        above = (there.high - value) / (there.high - there.low)
        return min(1, max(0, above if condition in _UP else 1 - above))

    if _is_wrong((value,), there):
        return True
    (read,) = _as_read((value,), there)
    if condition in _DOWN and 0 < there.low / 2 <= read < there.low:
        return True
    return condition in (*_UP, *_DOWN) and part(value) >= 0.8 and 0 < part(read) < 0.5


def _says(*uses: _Use) -> tuple[str, str]:
    """Return what a number in a tag does in *uses*: it "shows as" another one, or it "stands for" it.

    Without digits, a bar or the needle of a gauge only points at the number.
    """
    return ("shows", "as") if all(use.digits for use in uses) else ("stands", "for")


def _point_warning(name: str, here: _Use, there: _Use) -> str:
    """Return the warning that *here* and *there* put the point of the tag *name* at two places."""
    text = f"{here.call} uses the tag {name!r} with other decimals than {there.call}. "
    verb, word = _says(here, there)
    if isinstance(there.point, str):
        both = f"Let {there.point!r} set the point in both, or pass the same decimals= to both."
        return (
            f"{text}{_EXAMPLE} in the tag {verb} {word} {_EXAMPLE} here. The tag {there.point!r} sets the "
            f"point there, so {_EXAMPLE} can show as {_seen(_EXAMPLE, 1)}. "
            f"{_scale_advice(here, 'the same decimals= to both, and') if _is_bare_scale(here) else both}"
        )
    one, two = (_seen(_EXAMPLE, use.point) for use in (here, there))
    advice = "Pass the same decimals= to both."
    if not here.has_decimals:
        advice = f"A {here.function} has no decimals=. Use a numeric_entry in its place."
    if _is_bare_scale(here):
        advice = _scale_advice(here, f"decimals={there.point} and")
    return f"{text}{_EXAMPLE} in the tag {verb} {word} {one} here and {word} {two} there. {advice}"


def _is_bare_scale(use: _Use) -> bool:
    """Return whether *use* is a bar, a gauge or a slider that shows no digits, but maybe numbers next to its scale."""
    return use.has_decimals and not use.digits and not use.point


def _on_scale(use: _Use) -> str:
    """Return the words for the numbers of a scale that must be inside its limits, or an empty text."""
    if all(len(each) == 2 for each in use.numbers):
        return ""
    # An object that no call added has the name of its class.
    return (
        "the numbers of its zones" if use.function in ("gauge", "AnalogMeter") else "bipolar.value"
    )


def _scale_advice(use: _Use, way: str, to: str = "this one") -> str:
    """Return how to give *use*, a scale without digits, the point of another object. *way* sets the decimals."""
    more = f" and {_on_scale(use)}" if _on_scale(use) else ""
    return (
        f"Without digits, the numbers next to the scale have no point. Pass {way} "
        f'settings={{"divisions.tick_numbers": False}} to {to}, with limits={more} as the operator reads them.'
    )


def _range_warning(name: str, here: _Use, numbers: tuple[float, ...], there: _Use) -> str:
    """Return the warning that only the author can tell whether the limits *numbers* of *here* are right.

    *there* shows the number with a point, and *here* has no decimals.
    """
    # Nothing tells the number of a tag that sets the point, so the warning has an example.
    places = there.point if isinstance(there.point, int) else 1
    read = _as_operator(numbers, places)
    why = f"With the decimals of {there.call}"
    if isinstance(there.point, str):
        why = f"The tag {there.point!r} sets the point in {there.call}. If {there.point!r} is 1"
    change = f", and change {_on_scale(here)} in the same way" if _on_scale(here) else ""

    def seen(each: Iterable[float]) -> str:
        return " to ".join(f"{value:.{places}f}" for value in each)

    def limits(each: Iterable[float]) -> str:
        return f"limits=({', '.join(map(_whole, each))})"

    return (
        f"{here.call} has no decimals, so its limits are the numbers in the tag {name!r}, "
        f"{' to '.join(map(_whole, numbers))}. {why}, that is {seen(read)}. Pass "
        f"{limits(read)}, decimals={places} for that range{change}. If you mean {seen(numbers)}, pass "
        f"{limits(numbers)}, decimals={places}."
    )


def _number_warning(name: str, here: _Use, numbers: tuple[float, ...], there: _Limits) -> str:
    """Return the warning that the *numbers* of *here* do not fit to *there*."""

    def seen(each: Iterable[float]) -> str:
        return " to ".join(_seen(value, there.places) for value in each)

    def in_tag(each: Iterable[float]) -> str:
        return " to ".join(map(_whole, each))

    kind = "numbers" if len(numbers) > 1 else "a number"
    shows = "it" if there.shows is here else there.shows.call
    shows += " shows the tag with" if there.shows.digits else " has"
    if there.has is here:
        limits = "Its limits"
    else:
        limits = f"The limits {'there' if there.has is there.shows else f'of {there.has.call}'}"
    more = ""
    meant = _as_read(numbers, there)
    if here.shares:
        what = here.function
        more = f" If the other tags of the {what} have no point, make a {what} for each."
    return (
        f"{here.call} uses {in_tag(numbers)} as {kind} in the tag {name!r}. To the operator, that is "
        f"{seen(numbers)}, because {shows} decimals={there.places}. {limits} are "
        f"{seen((there.low, there.high))}. If you mean {seen(meant)}, pass {in_tag(meant)}.{more}"
    )


def _whole(value: float) -> str:
    return shown(int(value) if value == int(value) else value)


def _seen(value: float, places: int | str | None) -> str:
    """Return the number *value* of a tag as an object with *places* digits after the point shows it."""
    places = places if isinstance(places, int) else 0
    return f"{value / 10**places:.{places}f}"
