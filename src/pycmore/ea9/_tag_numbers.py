"""Check that each tag of a panel is one number to the operator.

If a tag holds whole numbers, an object with `decimals=` only puts a point into the number: 505 shows as 50.5.
Another object of the same tag can show 505, or compare the tag with 80 where the author means 80.0.

Each type says what it does with a tag. `StyledObject.tag_points` yields the tags that the operator reads or
enters, and `StyledObject.tag_numbers` the numbers that C-more compares with a tag or writes to it.
`StyledObject.tag_copies` yields two tags that get the same number, so both need the same point. `Readings` puts
these together: it says how the operator reads the number of a tag.

A number can be wrong, and nothing tells. So `ToCheck` lists each number of the script that is the one in the tag,
if the operator reads that tag with a point.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Iterable, Iterator, Mapping
from dataclasses import replace
from decimal import Decimal
from itertools import chain
from typing import TYPE_CHECKING, NamedTuple

from ..tags import Tag, TagDataType
from ._calls import COMPARISONS, When
from ._checks import _comparisons, call_of, is_old
from ._decimals import Meant, code_of, places_of
from ._object import ProjectContents, Shows, StyledObject, get_field
from ._schema import WHOLE_NUMBERS, Condition
from ._values import shown, word_list
from ._warned import NAME, NOWHERE, OTHERS, Flaw, Site, beside, site_of

if TYPE_CHECKING:
    from .objects import Screen

_EXAMPLE = 505
_UP = (Condition.GREATER, Condition.GREATER_OR_EQUAL)
_DOWN = (Condition.LESS, Condition.LESS_OR_EQUAL)
_WORDS = {condition: word for word, condition in COMPARISONS.items()}
_STEPS = ("add_amount", "subtract_amount")
"""The fields of `IN_TAG` that no check compares with a range. A step is a distance, and a small one can be right."""


class NumberWarning(NamedTuple):
    """A warning about the objects that one line of code adds."""

    text: Flaw
    about: tuple[object, ...]
    """What the warning is about. `number_warnings` does not warn about it again if it is in *told*."""


class ToCheck(NamedTuple):
    """The numbers of a script that are those in a tag, if the operator reads the tag with a point.

    They can all be right, so this is one warning for all of them.
    """

    text: Flaw
    """The list of them, under the name of each tag. Each has a short line."""
    about: tuple[object, ...]
    """What `number_warnings` leaves out if it is in *told*."""
    on_screens: bool
    """Whether one of them is on a screen, and not in an alarm."""


class _Place(NamedTuple):
    """A number of the script that is the one in a tag, or a range."""

    code: str
    """The part of the call with it, such as ``trend limits=(0, 1000)``. No other place of the call has the same."""
    numbers: tuple[float, ...]
    decimals: tuple[bool, ...]
    """Whether the author wrote each of *numbers* as a `Decimal`."""
    condition: Condition | None = None
    """How the object compares the tag with the number, or None if it is no comparison."""

    @property
    def needs_check(self) -> bool:
        """Whether a number can mean something else. A `Decimal` cannot, and 0 is the same with a point and without."""
        return any(n and not known for n, known in zip(self.numbers, self.decimals, strict=True))


class _Use(NamedTuple):
    """What an object does with a tag."""

    call: str
    line: object
    """The line of code that added the object, with its function, or the number of the object without one."""
    number: int
    """The number of the object. No two objects have the same one."""
    screen: int
    point: int | str | None
    """What `StyledObject.tag_points` yields, or None if the operator does not read the number there, or in another way."""
    numbers: list[_Place]
    """What `StyledObject.tag_numbers` yields, without the steps."""
    steps: list[_Place]
    comparisons: list[_Place]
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
    shows: Shows | None = None
    """How the operator reads the number, if *point* cannot say it."""
    whole: bool | None = True
    """Whether the tag holds whole numbers, or None if its type is not known. For a floating point number, only a scaled
    object moves the point."""
    old: bool = False
    """Whether a reader took the object or the alarm from an old project."""
    meant: tuple[Meant, ...] = ()
    """Each `Decimal` for the tag in the call."""
    site: Site = Site()
    """The object as a short line names it."""

    @property
    def in_tag(self) -> list[_Place]:
        """The numbers that are those in the tag. An object that shows the tag has converted its own numbers."""
        own = [*self.numbers, *self.steps] if self.point is None else []
        return [*own, *self.comparisons]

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
    """The code of the `_Place` with the numbers, or the number of digits after the point."""
    text: Flaw

    @property
    def about(self) -> tuple[object, ...]:
        """What says that a second warning is about the same."""
        return self.tag, self.use.line, self.wrong


class NumberChecks(NamedTuple):
    """What `number_warnings` found."""

    warnings: list[NumberWarning]
    to_check: ToCheck | None
    problems: list[str]
    """Why a `Decimal` is not what the operator reads."""
    shown: tuple[tuple[str, _Use], ...]
    """`Screen.shown` for each screen of a panel with these."""


def number_warnings(
    screens: Iterable[Screen],
    tags: Mapping[str, Tag],
    told: Collection[object] = (),
    alarms: Iterable[tuple[str, str, Condition, float, Meant | None, bool]] = (),
    file: str | None = None,
) -> NumberChecks:
    """Return a warning for each line of code with an object for which a tag is not the number that it should be,
    the other numbers that the user has to check, and a problem for each `Decimal` with other decimals than its tag.

    If one object has a fault with several tags, there is a warning for each of them. *tags* are those that
    are known. *told* has the `about` of the earlier warnings. *alarms* are those of a C-more
    Micro. Each has the words for the alarm, the name of its tag, the comparison, the number, its `Decimal`, and
    whether the alarm is old. A place in *file* has only its line.
    """
    uses: dict[str, list[_Use]] = {}
    others: dict[str, list[_Use]] = {}  # Only a `Decimal` needs a check there.
    count = 0
    screens = [*screens]
    for screen in screens:
        for obj in screen.objects:
            if isinstance(obj, StyledObject) and not obj.is_label:
                count += 1
                for name, use in _uses(obj, count, screen.number, tags):
                    (uses if use.whole else others).setdefault(name, []).append(use)
    for number, (call, name, condition, value, meant, old) in enumerate(alarms, count + 1):
        if name in tags and tags[name].data_type != TagDataType.DISCRETE:
            code = repr(When(name, _WORDS[condition], value))
            place = _Place(code, (value,), (meant is not None,), condition)
            use = _Use(
                call,
                number,
                number,
                0,
                None,
                [],
                [],
                [place],
                False,
                False,
                old=old,
                site=Site(call),
            )
            uses.setdefault(name, []).append(use._replace(meant=(meant,) if meant else ()))
    lines: dict[object, list[_Fault]] = {}
    said = set(told)
    for name, found in uses.items():
        for fault in (*_faults(name, found), *_copy_faults(name, uses)):
            said.add(fault.about)
            if fault.about not in told:
                lines.setdefault(fault.use.line, []).append(fault)
    result = []
    for faults in lines.values():
        first = [each for each in faults if each.use.number == faults[0].use.number]
        more = _said_again(first, faults)
        # The text names the other objects of the line of code at its end. The short lines count them.
        again = [each.text for each in faults if each.use.number != faults[0].use.number]
        for each in first:
            parts = (each.text, *again) if each is first[-1] else ()
            text = each.text.but(each.text + more, parts=parts)
            result.append(NumberWarning(text, tuple(fault.about for fault in faults)))
    # A tag is in `uses` or in `others`, never in both, because its type decides.
    every = uses | others
    readings = Readings(screens, tags, ((name, use) for name in every for use in every[name]))
    problems = [*_decimal_problems(every, readings)]
    return NumberChecks(result, _to_check(uses, readings, said, file), problems, readings.shown)


class _Reading(NamedTuple):
    """How the operator reads a tag on all objects that show its number."""

    points: dict[int, _Use]
    """The numbers of digits after the point, each with the first object that shows it."""
    by_tags: list[str]
    """The tags that set the point of an object."""
    unknown: _Use | None
    """An object for which nothing tells what the operator reads, or None. It is a scaled one only if all are."""
    whole: bool
    """Whether the tag holds whole numbers."""
    plain: bool
    """Whether only scales that never have a point show the number, as that of a `trend`."""
    copied: str
    """Which other tags with the same number an object shows, such as "goes to 'Level'", or an empty text."""

    def shows(self, value: Decimal) -> bool:
        """Return whether an object shows *value* as it is written."""
        if not value or not self.whole:
            # 0 is the same number with a point and without, and so is each number of a floating point tag. Only a
            # scaled object changes it.
            return bool(self.points) or self.unknown is None or self.unknown.shows != Shows.SCALED
        return places_of(value) in self.points


class Readings:
    """How the operator reads each tag of a panel. The list, the check of a `Decimal` and the writers all ask this.

    Each `Screen` of a panel has `shown`, what this needs from all screens. So a writer that gets only some of them
    gives the same answers. *uses* has the objects of *screens* as they are, and the alarms. They replace what `shown`
    has for the screen with that number, because somebody can have changed a finished object. If the screen has another
    number too, the objects of the panel still count.
    """

    def __init__(
        self,
        screens: Iterable[Screen],
        tags: Mapping[str, Tag],
        uses: Iterable[tuple[str, _Use]] | None = None,
    ) -> None:
        self._tags = tags
        self.shown = tuple((name, use) for name, use in uses or () if use.source or _is_shown(use))
        screens = [*screens]
        present = set() if uses is None else {(id(each.shown), each.number) for each in screens}
        panels = {id(each.shown): each.shown for each in screens if each.shown}
        left_out = [
            (name, use)
            for panel, there in panels.items()
            for name, use in there
            if (panel, use.screen) not in present
        ]
        self.mixed = len(panels) > 1 or (bool(panels) and not all(each.shown for each in screens))
        """Whether the screens come from several panels, or from a panel and an old project."""
        self._uses: dict[str, list[_Use]] = {}
        self._to: dict[str, dict[str, None]] = {}
        self._from: dict[str, dict[str, None]] = {}
        for name, use in chain(self.shown, left_out):
            self._uses.setdefault(name, []).append(use)
            if use.source:
                self._to.setdefault(use.source, {})[name] = None
                self._from.setdefault(name, {})[use.source] = None

    def of(self, name: str) -> _Reading | None:
        """Return how the operator reads the number of the tag *name*, or None if no object shows it.

        A button can copy the number to another tag, so the objects of that tag show it too. If no object shows the
        tag or one that gets its number, the objects of the tags that its number comes from decide.
        """
        found: list[_Use] = []
        copied: list[str] = []
        for way, copies in (("goes to", self._to), ("comes from", self._from)):
            if all(_is_plain(use) for use in found):
                names = [name]
                for each in names:  # This also follows the names that it adds.
                    names += [other for other in copies.get(each, ()) if other not in names]
                shows = {
                    each: there
                    for each in names
                    if (there := [use for use in self._uses.get(each, ()) if _is_shown(use)])
                }
                found += [use for there in shows.values() for use in there]
                if others := [repr(each) for each in shows if each != name]:
                    copied.append(f"{way} {word_list(others)}")
        if not found:
            return None
        points: dict[int, _Use] = {}
        for use in found:
            if isinstance(use.point, int):
                points.setdefault(use.point, use)
        by_tags = sorted({use.point for use in found if isinstance(use.point, str)})
        unclear = [use for use in found if not isinstance(use.point, int) and not _is_plain(use)]
        unknown = next(
            (use for use in unclear if use.shows != Shows.SCALED), (unclear or [None])[0]
        )
        if plain := all(_is_plain(use) for use in found):
            # Such an object has no point only because its type or its author gave it none. Another object tells more.
            points = {0: found[0]}
        whole = bool(_is_whole(name, self._tags))
        return _Reading(points, by_tags, unknown, whole, plain, " and ".join(copied))


def _is_whole(name: str, tags: Mapping[str, Tag]) -> bool | None:
    """Return whether the tag *name* holds whole numbers, not only on and off, or None if its type is not known."""
    if name not in tags:
        return None
    return tags[name].data_type in WHOLE_NUMBERS and tags[name].data_type != TagDataType.DISCRETE


def _is_plain(use: _Use) -> bool:
    """Return whether *use* is a scale that has the number in the tag, because its type or its author gave it no point."""
    return use.point is None and (use.shows == Shows.IN_TAG or use.unmarked)


def _is_shown(use: _Use) -> bool:
    """Return whether the operator reads the number of *use* in any way."""
    return use.point is not None or use.shows is not None or use.unmarked


def point_problem(
    value: Decimal,
    number: float,
    names: Iterable[str],
    readings: Readings,
    function: str = "",
    split: bool = False,
) -> str | None:
    """Return why *value* is not what the operator reads for each tag of *names*, or None.

    Each of these tags gets *number*, the number in the tag for *value*. For each tag, an object must show as many
    digits after the point as *value* has. If no object shows the tag, nothing tells. *function* is the one with
    *value*, if that can have several tags. With *split*, the panel that has it does not have all these objects.
    """
    read = {name: each for name in names if (each := readings.of(name))}
    if any(each.whole and not each.plain for each in read.values()):
        # All lines of a `trend` share its scale, so the tag that another object shows decides.
        read = {name: each for name, each in read.items() if not each.plain}
    wrong = {name: each for name, each in read.items() if not each.shows(value)}
    if not wrong:
        return None
    if unknown := [(name, each.unknown) for name, each in wrong.items() if not each.points]:
        name, use = unknown[0]
        assert use is not None  # `Readings.of` returns no reading without either.
        why = (
            f"{use.call} {use.shows.value}"
            if use.shows
            else f"the tag {use.point!r} sets the point in {use.call}"
        )
        return f"{_copied(name, read[name])}pycmore cannot tell what the operator reads for {name!r}, because {why}. Write the number in the tag, without Decimal()."  # fmt: skip
    name, each = next(iter(wrong.items()))
    reads = f"{_copied(name, each)}The operator reads {name!r} with {_ways(each)}."
    if split:
        return f"{reads} The screens do not all come from one panel() block, so write the number in the tag, without Decimal()."  # fmt: skip
    read = {name: each for name, each in read.items() if each.whole and each.points}
    common = sorted(set.intersection(*(set(each.points) for each in read.values())))
    if not common:
        ways = [f"{name!r} with {_ways(each)}" for name, each in read.items()]
        return f"The operator reads {word_list(ways)}. Make a {function} for each tag."
    # `round` fails for a number with more than 28 digits.
    written = [f"{value:.{places}f}" for places in common]
    if fits := [code_of(text) for text in written if Decimal(text) == value]:
        advice = f"Write {word_list(fits, ' or ')}."
    else:
        many = word_list([str(places or "no") for places in common], " or ")
        advice = f"Write a number with {many} digit{'s' * (common != [1])} after the point."
    if common == [0]:
        # The display can lack its `decimals=`. Another type needs other limits then, or has no `decimals=`.
        if len(read) == 1 and each.points[0].function == "numeric_display":
            advice += f" Or pass decimals={places_of(value)} to that numeric_display."
        advice += f" If you mean {_whole(number)} in the tag, write {_whole(number)}."
    return f"{reads} {advice}"


def _copied(name: str, reading: _Reading) -> str:
    """Return the sentence that the objects of *reading* show the number of *name* for another tag, or an empty text."""
    return f"The number of {name!r} {reading.copied}. " if reading.copied else ""


def _ways(reading: _Reading) -> str:
    """Return the numbers of decimals of *reading*, each with its object."""
    found = sorted(reading.points.items())
    return word_list([f"{n} decimal{'s' * (n != 1)} in {use.call}" for n, use in found], " or ")


def _decimal_problems(uses: Mapping[str, list[_Use]], readings: Readings) -> Iterator[str]:
    """Yield the `point_problem` of each `Decimal` of *uses*, with the call that has it."""
    # A `trend` has one `Decimal` for several tags.
    found: dict[tuple[object, ...], tuple[_Use, dict[str, Meant]]] = {}
    for name, there in uses.items():
        for use in there:
            for each in use.meant:
                key = (use.number, each.argument, each.paths, each.where or None)
                if each.argument in ("values", "recipes"):
                    key = (*key, name)  # Each tag has a number of its own.
                found.setdefault(key, (use, {}))[1][name] = each
    said = set()
    for use, tags in found.values():
        one = next(iter(tags.values()))
        # The panel of an object can refuse the `Decimal` that the objects of another panel need. An alarm has none.
        split = readings.mixed and use.screen > 0
        if problem := point_problem(one.value, one.number, tags, readings, use.function, split):
            names = word_list([*map(repr, tags)])
            text = f"{use.call}: {one.argument} has {one.code} for {names}{one.where}. {problem}"
            if text not in said:
                said.add(text)
                yield text


def _to_check(
    uses: Mapping[str, list[_Use]], readings: Readings, said: Collection[object], file: str | None
) -> ToCheck | None:
    """Return the places of *uses* that are not in *said*, or None if there is none."""
    lines, parts, about = [], list[Flaw](), []
    on_screens = False
    for name, found in uses.items():
        reading = readings.of(name)
        if reading is None or not (any(reading.points) or reading.by_tags):
            continue
        points, by_tags = sorted(reading.points), reading.by_tags
        ways = [f"{each} decimal{'s' * (each != 1)}" for each in points]
        ways += [f"the decimals that the tag {each!r} sets" for each in by_tags]
        added: dict[str, tuple[object, ...]] = {}
        for use in (use for use in found if not use.old):
            for place in use.in_tag:
                key = (name, use.line, place.code)
                if key in said or not place.needs_check:
                    continue
                means = [" to ".join(_seen(n, each) for n in place.numbers) for each in points]
                means += [" to ".join(map(_whole, place.numbers)) for _ in by_tags]
                if len(ways) > 1 or by_tags:
                    means = [f"{one} with {way}" for one, way in zip(means, ways, strict=True)]
                what, where = f"means {word_list(means, ' or ')}", _where(use, file)
                line = f"  {where}: {place.code} {what}"
                if line not in added:
                    added[line] = key
                    who = f"{NAME}: " if use.site.source == NOWHERE else ""
                    of = "" if repr(name)[1:-1] in place.code else f" in the tag {name!r}"
                    short = f"{who}{place.code}{of} {what}"
                    parts.append(Flaw(line, kind="check", short=short, place=use.site))
                    on_screens = on_screens or use.screen > 0
        if added:
            copied = f" (its number {reading.copied})" if reading.copied else ""
            lines += [f"{name}{copied} shows with {word_list(ways, ' or ')}:", *added]
            about += added.values()
    if not parts:
        return None
    one = len(parts) == 1
    start = (
        f"{len(parts)} place{' uses' if one else 's use'} the number in a tag that the operator reads with "
        f"decimals. Please check what {'the' if one else 'each'} number means, or write what the operator reads, such "
        'as Decimal("50.5"):'
    )
    advice = (
        "The operator reads the tag with decimals, and the script has the number in the tag.",
        'If the number is right, ignore the line, or write what the operator reads, such as Decimal("50.5").',
    )
    parts = [each.but(each, advice=advice) for each in parts]
    return ToCheck(
        Flaw("\n".join([start, *lines]), kind="check", parts=tuple(parts)), tuple(about), on_screens
    )


def _where(use: _Use, file: str | None) -> str:
    """Return the line of *use*, with the name of its file if that is not *file*. Without a line, name the object."""
    return use.call if use.site.source == NOWHERE else beside(use.site.source, file)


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
    """Yield the name of each tag of *obj* that holds numbers, and what *obj* does with it."""
    call, site = call_of(obj), site_of(obj, screen)
    function = call.partition(" ")[0] if obj.added_by else type(obj).__name__
    # The calls of a loop have the same line.
    source = replace(site.source, caller=None, call=1)
    line = number if source == NOWHERE else (function, source)
    # A C-more Micro has a text for each number of `states=`, and its condition is not one that the author wrote.
    display = obj.whole.placed if obj.whole else None
    meant = (display or obj).meant
    obj = obj.in_file(ProjectContents(tags, None))[0]  # With the numbers in the tag.
    points: dict[str, int | str | Shows | None] = {}
    for path, point in obj.tag_points():
        names = get_field(obj, path)
        points |= dict.fromkeys(names if isinstance(names, tuple) else (names,), point)
    decimals = {(each.tag, path): each for each in meant for path in each.paths}
    numbers: dict[str, list[_Place]] = {}
    steps: dict[str, list[_Place]] = {}
    for name, paths, found in obj.tag_numbers():
        written = [decimals.get((name, path)) for path in paths]
        code = f"{function} {_code(name, paths[0], found, written)}"
        there = steps if paths[0] in _STEPS else numbers
        there.setdefault(name, []).append(_Place(code, found, tuple(map(bool, written))))
    comparisons: dict[str, list[_Place]] = {}
    for path, group, tag in _comparisons(display or obj, tags):
        if group.value is not None:
            condition = Condition(group.condition or Condition.EQUAL)
            code = repr(When(tag.tag_name, _WORDS[condition], group.value))
            if not getattr(group, "from_when", False):
                code = f"{path}.value={_whole(group.value)}"
            known = (tag.tag_name, f"{path}.value") in decimals
            place = _Place(code, (group.value,), (known,), condition)
            comparisons.setdefault(tag.tag_name, []).append(place)
    sources = {name: source for source, name in obj.tag_copies()}
    for name in {**points, **numbers, **steps, **comparisons, **sources}:
        kind = tags[name].data_type if name in tags else None
        whole = _is_whole(name, tags)
        if whole is not False or kind == TagDataType.FLOATING_PT_32:
            point = points.get(name)
            yield (
                name,
                _Use(
                    f"{call} on screen {screen}",
                    line,
                    number,
                    screen,
                    None if isinstance(point, Shows) else point,
                    own := numbers.get(name, []),
                    steps.get(name, []),
                    comparisons.get(name, []),
                    hasattr(obj, "POINT"),
                    len(numbers) > 1 and any(len(each.numbers) == 2 for each in own),
                    obj.shows_number(),
                    name in points and points[name] is None,
                    sources.get(name),
                    point if isinstance(point, Shows) else None,
                    whole,
                    is_old(obj),
                    tuple(each for each in meant if each.tag == name),
                    site,
                ),
            )


def _code(name: str, path: str, numbers: tuple[float, ...], written: Iterable[Meant | None]) -> str:
    """Return the argument of a call that sets *numbers* at *path*, as its author can find it.

    *written* has the `Decimal` of each number that the author wrote as one.
    """
    codes = [each.code if each else _whole(n) for n, each in zip(numbers, written, strict=True)]
    if len(codes) == 2:
        return f"limits=({', '.join(codes)})"
    (value,) = codes
    if path.partition("[")[0] in ("numbers", "recipes"):
        return f"{name!r}: {value} in {'values' if path == 'numbers' else path}"
    return f"{'step' if path in _STEPS else path}={value}"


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


def _fault(
    tag: str, use: _Use, wrong: object, text: str, short: str, other: _Use | None = None
) -> _Fault:
    """Return the fault with the parts of its `Flaw`. *short* names *use*, and also *other* if there is one."""
    advice = (
        "Every object of a tag must read it in the same way.",
        "Pass the same decimals= to each, and write a number as it is in the tag, or as a Decimal.",
    )
    others = (other.site,) if other else ()
    flaw = Flaw(text, kind="numbers", short=short, others=others, advice=advice, place=use.site)
    return _Fault(tag, use, wrong, flaw)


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
        yield _fault(
            name,
            use,
            use.source,
            f"{use.call} writes the number of the tag {use.source!r} to {name!r}.{more} The operator reads "
            f"{use.source!r} and {other!r} with different decimals. {_EXAMPLE} {verb} {word} {one} in "
            f"{there.call} and {word} {two} in {here.call}. {advice}",
            f"{NAME} writes the number of the tag {use.source!r} to {name!r}, and the operator reads them with "
            "different decimals",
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
                warning, short, other = _range_warning(name, use, own.numbers, there)
                yield _fault(name, use, own.code, text + warning, short, other)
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
            yield _fault(name, use, use.point, *_point_warning(name, use, first))
        elif own := _unlike_others(use, known):
            yield _fault(name, use, own.code, *_range_warning(name, use, own.numbers, first))
        elif limits and (wrong := _wrong_number(use, limits)):
            yield _fault(name, use, wrong.code, *_number_warning(name, use, wrong, limits[0]))


def _limits(uses: list[_Use], first: _Use, places: int) -> list[_Limits]:
    """Return the limits of the objects that show the tag with a point, those with *places* first.

    If none of them has limits, return the widest range of an object that uses the number in the tag, such as
    a `trend`. The operator reads it with the *places* of *first*.
    """
    ranges = [
        (use, each.numbers)
        for use in uses
        for each in use.numbers
        if len(each.numbers) == 2 and each.numbers[0] < each.numbers[1]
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


def _wrong_number(use: _Use, limits: list[_Limits]) -> _Place | None:
    """Return the place of the first numbers of *use* that do not fit to *limits*, or None.

    *limits* are those of other objects. A number can be right if it is right for one of them.
    """
    # An object that shows the number has converted its own numbers.
    numbers = [] if use.point is not None else [each for each in use.numbers if each.needs_check]
    ranges = [each for each in numbers if len(each.numbers) == 2]
    # The other numbers of an object with a range, such as the edges of zones, count as the range does.
    for each in ranges or numbers:
        wrong = _is_wrong_range if ranges else _is_wrong
        if all(wrong(each, there) for there in limits):
            return each
    for each in use.comparisons:
        if each.needs_check and all(_is_misleading(each, there) for there in limits):
            return each
    return None


def _ranges(uses: Iterable[_Use]) -> set[tuple[float, ...]]:
    """Return the ranges of the objects of *uses* with a point, as the tag has them."""
    places = (each for use in uses if use.point for each in use.numbers)
    return {each.numbers for each in places if len(each.numbers) == 2}


def _unlike_others(use: _Use, known: Collection[tuple[float, ...]]) -> _Place | None:
    """Return the range of *use*, such as a bar without any numbers, if nothing tells which numbers its author means.

    Return None if it is one of *known*, the ranges that other objects explain.
    """
    ranges = (each for each in use.numbers if len(each.numbers) == 2 and each.numbers not in known)
    return next(ranges, None) if use.unmarked else None


def _as_operator(numbers: tuple[float, ...], places: int) -> tuple[float, ...]:
    """Return the numbers that the operator reads for *numbers* in the tag, such as 80 for 800."""
    return tuple(each / 10**places for each in numbers)


def _as_read(place: _Place, there: _Limits) -> tuple[float, ...]:
    """Return the numbers for the tag if the author passed those that the operator reads, such as 800 for 80.

    A `Decimal` is the number for the tag already.
    """
    each = zip(place.numbers, place.decimals, strict=True)
    return tuple(n if known else n * 10**there.places for n, known in each)


def _is_wrong(place: _Place, there: _Limits) -> bool:
    """Return whether a number is outside the limits, and inside as the operator reads it.

    Another number outside can be right, such as that of an alarm or of a broken sensor. 0 is the same number
    with a point and without.
    """
    (value,), (read,) = place.numbers, _as_read(place, there)
    return value != 0 and not there.low <= value <= there.high and there.low <= read <= there.high


def _is_wrong_range(place: _Place, there: _Limits) -> bool:
    """Return whether a range has at most a fifth of the limits, and fits to them as the operator reads it.

    Another range can be right. A close view has a part of the limits, and an entry can have narrow limits.
    A close view near zero, such as 0.0 to 10.0 of 100.0, looks the same as a mistake.
    """

    def part(numbers: tuple[float, ...]) -> float:
        low, high = numbers
        return (min(high, there.high) - max(low, there.low)) / (there.high - there.low)

    read = _as_read(place, there)
    return (
        part(place.numbers) <= 0.2
        and part(read) >= 0.5
        and max(map(abs, read)) <= 2 * there.largest
    )


def _is_misleading(place: _Place, there: _Limits) -> bool:
    """Return whether a comparison is not the one that the author means.

    It is not in each of these cases:

    - `_is_wrong` is true for *place*.
    - The comparison is true for at least 4/5 of the limits, and for less than half as the operator reads it.
      So ``when("Level", ">", 80)`` is wrong for 0.0 to 100.0. The comparison is true above 8.0.
    - It is a low alarm that is just below the limits as the operator reads it. So
      ``when("Level", "<", 15)`` is wrong for 20.0 to 80.0. The alarm would come below 1.5.
    """

    def part(value: float) -> float:
        above = (there.high - value) / (there.high - there.low)
        return min(1, max(0, above if place.condition in _UP else 1 - above))

    if _is_wrong(place, there):
        return True
    (value,), (read,), condition = place.numbers, _as_read(place, there), place.condition
    if condition in _DOWN and 0 < there.low / 2 <= read < there.low:
        return True
    return condition in (*_UP, *_DOWN) and part(value) >= 0.8 and 0 < part(read) < 0.5


def _says(*uses: _Use) -> tuple[str, str]:
    """Return what a number in a tag does in *uses*: it "shows as" another one, or it "stands for" it.

    Without digits, a bar or the needle of a gauge only points at the number.
    """
    return ("shows", "as") if all(use.digits for use in uses) else ("stands", "for")


def _point_warning(name: str, here: _Use, there: _Use) -> tuple[str, str, _Use]:
    """Return that *here* and *there* put the point of the tag *name* at two places.

    That is the text, the short line and the other object that the line names.
    """
    text = f"{here.call} uses the tag {name!r} with other decimals than {there.call}. "
    verb, word = _says(here, there)
    if isinstance(there.point, str):
        both = f"Let {there.point!r} set the point in both, or pass the same decimals= to both."
        short = (
            f"{_EXAMPLE} in the tag {name!r} {verb} {word} {_EXAMPLE} in {NAME}, and the tag {there.point!r} "
            f"sets the point in {OTHERS}"
        )
        return (
            f"{text}{_EXAMPLE} in the tag {verb} {word} {_EXAMPLE} here. The tag {there.point!r} sets the "
            f"point there, so {_EXAMPLE} can show as {_seen(_EXAMPLE, 1)}. "
            f"{_scale_advice(here, 'the same decimals= to both, and') if _is_bare_scale(here) else both}",
            short,
            there,
        )
    one, two = (_seen(_EXAMPLE, use.point) for use in (here, there))
    advice = "Pass the same decimals= to both."
    if not here.has_decimals:
        advice = f"A {here.function} has no decimals=. Use a numeric_entry in its place."
    if _is_bare_scale(here):
        advice = _scale_advice(here, f"decimals={there.point} and")
    return (
        f"{text}{_EXAMPLE} in the tag {verb} {word} {one} here and {word} {two} there. {advice}",
        f"{_EXAMPLE} in the tag {name!r} {verb} {word} {one} in {NAME}, and {word} {two} in {OTHERS}",
        there,
    )


def _is_bare_scale(use: _Use) -> bool:
    """Return whether *use* is a bar, a gauge or a slider that shows no digits, but maybe numbers next to its scale."""
    return use.has_decimals and not use.digits and not use.point


def _on_scale(use: _Use) -> str:
    """Return the words for the numbers of a scale that must be inside its limits, or an empty text."""
    if all(len(each.numbers) == 2 for each in use.numbers):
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


def _range_warning(
    name: str, here: _Use, numbers: tuple[float, ...], there: _Use
) -> tuple[str, str, _Use]:
    """Return that only the author can tell whether the limits *numbers* of *here* are right.

    That is the text, the short line and the other object that the line names. *there* shows the number with a point,
    and *here* has no decimals.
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

    short = (
        f"the limits of {NAME} are {' to '.join(map(_whole, numbers))} in the tag {name!r}, which the operator "
        f"reads as {seen(read)} in {OTHERS}"
    )
    return (
        f"{here.call} has no decimals, so its limits are the numbers in the tag {name!r}, "
        f"{' to '.join(map(_whole, numbers))}. {why}, that is {seen(read)}. Pass "
        f"{limits(read)}, decimals={places} for that range{change}. If you mean {seen(numbers)}, pass "
        f"{limits(numbers)}, decimals={places}.",
        short,
        there,
    )


def _number_warning(name: str, here: _Use, place: _Place, there: _Limits) -> tuple[str, str]:
    """Return the text and the short line that the numbers of *place*, in the call *here*, do not fit to *there*."""
    numbers = place.numbers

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
    meant = _as_read(place, there)
    if here.shares:
        what = here.function
        more = f" If the other tags of the {what} have no point, make a {what} for each."
    return (
        f"{here.call} uses {in_tag(numbers)} as {kind} in the tag {name!r}. To the operator, that is "
        f"{seen(numbers)}, because {shows} decimals={there.places}. {limits} are "
        f"{seen((there.low, there.high))}. If you mean {seen(meant)}, pass {in_tag(meant)}.{more}",
        f"{NAME} uses {in_tag(numbers)} in the tag {name!r}, which the operator reads as {seen(numbers)}. Pass "
        f"{in_tag(meant)} for {seen(meant)}",
    )


def _whole(value: float) -> str:
    return shown(int(value) if value == int(value) else value)


def _seen(value: float, places: int | str | None) -> str:
    """Return the number *value* of a tag as an object with *places* digits after the point shows it.

    A `trend` can have a limit with a point, such as 50.5. It has more digits here, because no object rounds it.
    """
    places = places if isinstance(places, int) else 0
    number = Decimal(str(int(value) if value == int(value) else value)).scaleb(-places)
    return f"{number:.{max(places, places_of(number))}f}"
