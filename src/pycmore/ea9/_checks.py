"""Check the tags that an object names, before C-more sees the file.

`write_ea9` calls these for every object. A function that adds an object calls them for the tags that
the panel knows, `PanelTags`. So the caller gets the problem together with the problems of the layout.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import fields, replace
from functools import partial
from typing import TYPE_CHECKING, Any, NamedTuple

from .._addresses import is_read_only, place
from ..tags import (
    Tag,
    TagDataType,
    device_name,
    origin_of,
    plc_of,
    projects_of,
    same_plc,
    two_projects,
)
from ._arguments import written
from ._layout import warning
from ._object import COMPARE, Caption, StyledObject, get_field
from ._schema import WHOLE_NUMBERS, Condition, Press
from ._values import cut, first_text, one_line, shown, some_of, word_list
from ._warned import NAME, OTHERS, Flaw, Site, Warned, site_of

if TYPE_CHECKING:
    from ._calls import PanelContext
    from ._micro_alarms import MicroAlarm
    from .objects import Screen

LARGEST_FLOAT = 3.4028234663852886e38  # Of 32 bits.
# `same_plc` compares the devices.
_FIELDS = tuple(item.name for item in fields(Tag) if item.name != "device")


def _address(tag: Tag) -> tuple[str, str, int, bool] | None:
    """Return the device, the bank and the number of *tag* in its PLC, and whether it is no bit of a word.

    Return None for an internal tag and for an address that pycmore cannot read.
    """
    found = place(tag)
    return found and (found.device, found.bank, found.number, found.whole)


def held_problem(value: Any, types: Collection[str], length: int | None = None) -> str | None:
    """Return why no tag of *types* can have *value*, or None. A tag for a text holds *length* characters."""
    if isinstance(value, str):
        if TagDataType.ASCII_STRING not in types:
            return "It is a text, and only an Ascii_String tag holds one."
        long = length is not None and len(value) > length
        return f"It has {len(value)} characters, and the tag holds {length}." if long else None
    if not isinstance(value, bool | int | float) or value != value:
        return "Pass True, False, a number or a text."
    if isinstance(value, bool) and TagDataType.DISCRETE not in types:
        return f"{value} is only for a Discrete tag. Pass a number or a text that fits the tag."
    ranges = [WHOLE_NUMBERS[each] for each in types if each in WHOLE_NUMBERS]
    if any(value % 1 == 0 and low <= value <= high for low, high in ranges):
        return None
    if TagDataType.FLOATING_PT_32 in types:
        return None if abs(value) <= LARGEST_FLOAT else "The number is too large for the tag."
    if not ranges:
        return "The tag holds a text. Pass a text."
    low, high = min(each[0] for each in ranges), max(each[1] for each in ranges)
    return f"Pass a whole number, {low} to {high}."


def same_address(one: Tag | None, two: Tag | None) -> bool:
    """Return whether both tags are there and have the same address in a PLC."""
    return bool(one and two and (first := _address(one)) and first == _address(two))


def shares_address(one: Tag | None, two: Tag | None) -> bool:
    """Return whether both tags are there and have an address of a PLC in common, or a bit of one."""
    if one is None or two is None or not (first := place(one)) or not (second := place(two)):
        return False
    near = (
        first.number < second.number + second.count and second.number < first.number + first.count
    )
    return first[:2] == second[:2] and near


def _differences(one: Tag, two: Tag) -> tuple[str, str] | None:
    """Return the fields in which the tags differ, with the values of each tag, or None."""
    if one is two:
        return None
    pair = [{name: getattr(tag, name) for name in _FIELDS} for tag in (one, two)]
    differ = [name for name, value in pair[0].items() if value != pair[1][name]]
    if same_address(one, two):
        differ = [name for name in differ if name != "address"]
    if not same_plc(one, two):
        differ.append("device")
    if not differ:
        return None
    this, that = (
        " and ".join(
            f"device {plc_of(tag)}" if name == "device" else f"{name} {_word(getattr(tag, name))}"
            for name in differ
        )
        for tag in (one, two)
    )
    return this, that


def _word(value: object) -> str:
    return repr(str(value) if isinstance(value, TagDataType) else value)


def two_tags(one: Tag, two: Tag, this: str, there: str) -> str | None:
    """Return why *one*, of *this*, and *two*, of *there*, cannot both have their name, or None."""
    if (differ := _differences(one, two)) is None:
        return None
    return (
        f"Two different tags have the name {one.tag_name!r}. The one of {this} has {differ[0]}. The one of {there} "
        f"has {differ[1]}. Pass the same Tag, or give one of them another name."
    )


def better(one: Tag, two: Tag) -> Tag:
    """Return the one of two equal tags that says more about its PLC. An old project has its number too."""

    def known(tag: Tag) -> tuple[bool, int]:
        plc = plc_of(tag)
        address = plc.address if plc else ()
        return origin_of(tag) is not None, sum(part is not None for part in address)

    return max(one, two, key=known)


def one_project(
    screens: Iterable[Screen],
    tags: Iterable[Tag],
    alarms: Collection[MicroAlarm] = (),
    target: Any = None,
) -> Any:
    """Return the old project that parts of a file are from, or None if the user made all of them.

    *target* is the project of ``workspace=``. Its tags do not count, because the file goes into it. On the screens
    of an old project, their names then mean the tags of the target.

    Raises:
        ValueError: The parts are from two old projects.
    """
    parts: list[Any] = [part for screen in screens for part in (screen, *screen.objects)]
    projects = [getattr(part, "project", None) for part in (*parts, *alarms)]
    conditions = (getattr(alarm.condition, "tag", None) for alarm in alarms)
    of_tags = [
        (project, plc)
        for project, plc in projects_of(
            [*tags, *(tag for tag in conditions if isinstance(tag, Tag))]
        )
        if target is None or project.key != target.key
    ]
    if problem := two_projects(of_tags, projects):
        raise ValueError(problem)
    return next((each for each in (*projects, *(project for project, _ in of_tags)) if each), None)


class PanelTags:
    """The tags that a panel knows: those of ``panel(tags=...)``, and each `Tag` that a call passed."""

    def __init__(self, listed: Mapping[str, Tag] | None = None) -> None:
        #: The tags of ``panel(tags=...)``, or None if the caller did not pass any.
        self.listed = listed
        #: All tags by name. `add` replaces this mapping, so whoever has it sees no later tag.
        self.known: Mapping[str, Tag] = dict(listed or {})
        #: Each `Tag` that somebody passed, with the place, by its name.
        self.passed = {name: [(tag, "panel(tags=...)")] for name, tag in self.known.items()}

    def add(self, tag: Tag, place: str) -> str | None:
        """Add *tag*, which the call at *place* passed. Return why that is wrong, or None."""
        name = tag.tag_name
        passed = self.passed.setdefault(name, [])
        if any(tag is other for other, _ in passed):
            return None
        for other, there in passed:
            if problem := two_tags(tag, other, "this call", there):
                return problem
        if problem := two_projects(projects_of([*self.known.values(), tag])):
            return problem
        passed.append((tag, place))
        self.known = {**self.known, name: better(self.known.get(name, tag), tag)}
        return None


def names_tag(field: str, tag: str) -> str:
    """Return the start of the problem that *field*, in the words of the caller, names *tag*."""
    return f"{field} {'has' if field in ('tags', 'values', 'values_from', 'recipes') else 'is'} {tag!r}"


def needed_tag_problems(obj: StyledObject) -> Iterator[str]:
    """Yield a problem for each tag that *obj* needs and does not have."""
    for path, switch, types in obj.missing_tags():
        why = "" if switch is None else f"{switch} is {shown(get_field(obj, switch))}, and "
        yield f"{why}{path} is None. {types.choose}"


def tag_problems(
    obj: StyledObject,
    tags: Mapping[str, Tag],
    said: Callable[[str], str] | None = None,
    *,
    whole: bool = True,
) -> Iterator[str]:
    """Yield a problem for each field of *obj* that cannot have its tag.

    *tags* are those of the project. With *whole* False, more of them can follow, so a name that is not
    in *tags* is no problem. *said* returns the words of the caller for the path of a field. Without it,
    `written` does.
    """
    said = said or partial(written, obj)
    # The addresses that the object writes for each field, with the name of the tag.
    owners: dict[tuple[str, str, str, int], tuple[str, str]] = {}
    found: dict[str, None] = {}  # A field of a recipe can name a tag several times.
    for path, name, types in obj.used_tags():
        what, tag = names_tag(said(path), name), tags.get(name)
        if tag is None:
            if whole and name.casefold().startswith("sys "):
                why = "The names of the system tags of C-more start with SYS. pycmore cannot use them."
                found[f"{what}. {why}"] = None
            elif whole:
                similar = _similar(name, tags, types.types)
                found[f"{what}. There is no tag with that name in tags.{similar}"] = None
        elif tag.data_type not in types.types:
            found[f"{what}, a tag of the type {tag.data_type}. {types.choose}"] = None
        elif obj.writes(path) and (address := place(tag)):
            if is_read_only(tag):
                found[
                    f"{what}. The address {tag.address} is read-only in C-more. Pass another tag."
                ] = None
            for number in range(address.number, address.number + address.count):
                field = path.partition("[")[0]
                there = said(path), name
                key = field, address.device, address.bank, number
                before, other = owners.setdefault(key, there)
                if other != name:
                    has = f"{before} has {other!r}, and {said(path)} has {name!r}. Both"
                    if before == said(path):
                        has = f"{before} has {other!r} and {name!r}, which both"
                    both = f"write to {address.at(number)} of {address.device}"
                    found[f"{has} {both}. Pass only one of them."] = None
                    break
    yield from found


def _similar(name: str, tags: Mapping[str, Tag], types: Collection[TagDataType]) -> str:
    """Return the question whether *name* is a mistake for one of *tags* that has one of *types*, or ""."""
    found = nearest(name, (each for each, tag in tags.items() if tag.data_type in types))
    return f" Did you mean {word_list(map(repr, found[:3]), ' or ')}?" if found else ""


def _parts(name: str) -> list[str]:
    """Return the words, the numbers and the signs of *name*. ``Pump1_Run`` and ``pump 1 run`` have the same."""
    spaced = re.sub(
        r"(\w)(?=(\w))", lambda m: m[1] + " " * (m[1].islower() and m[2].isupper()), name
    )
    return re.findall(r"\d+|[^\W\d_]+|[^\w\s]", spaced.casefold())


def _letters(name: str) -> str:
    """Return *name* without the spaces between its parts. Two numbers stay apart."""
    return re.sub(r"(?<=\D) | (?=\D)", "", " ".join(_parts(name)))


def nearest(name: str, others: Iterable[str]) -> list[str]:
    """Return those of *others* that *name* can be a mistake for.

    A wrong suggestion can start another machine or turn an action around, and one other letter is often
    another word: Fill and Full, PUMPA and PUMPB. So the letters, numbers and signs must be the same. Only
    capitals, spaces, ``_`` and two swapped neighbors in a word can differ.
    """
    others = list(others)
    # The same order comes first. Pump_Run is Pump Run, also if there is a Pupm Run.
    same = [each for each in others if _letters(each) == _letters(name)]
    return same or [each for each in others if _swapped(_parts(name), _parts(each))]


def _swapped(parts: list[str], others: list[str]) -> bool:
    """Return whether *parts* are *others* with two neighbors swapped in some words of 4 or more letters."""
    return len(parts) == len(others) and all(
        word == other or (len(word) >= 4 and word.isalpha() and other in _with_a_swap(word))
        for word, other in zip(parts, others, strict=True)
    )


def _with_a_swap(word: str) -> Iterator[str]:
    """Yield *word* with each two neighbors swapped."""
    for at in range(len(word) - 1):
        yield word[:at] + word[at + 1] + word[at] + word[at + 2 :]


def changed_type_problems(obj: StyledObject, tags: Mapping[str, Tag]) -> Iterator[str]:
    """Yield a problem for each tag of *obj* with another type in *tags* than its call knew.

    The digits, the width and the conditions of the object come from the type that the call knew. If
    somebody gave a field another name after the call, the type counts too.
    """
    if obj.from_call is None:
        return
    call, known = obj.from_call
    before: dict[str, dict[str, Tag | None]] = {}  # A `CallRecipe` has all its tags at one path.
    for path, name, _ in call.used_tags():
        before.setdefault(path, {})[name] = known.tags.get(name)
    for path, name, _ in {item[:2]: item for item in obj.used_tags()}.values():
        there = before.get(path, {})
        only = next(iter(there.values())) if len(there) == 1 else None
        old, new = there.get(name, only), tags.get(name)
        if old and new and _kind(old) != _kind(new):
            yield (
                f"{names_tag(written(obj, path), name)}, a tag of the type {_kind(new)}. The call that added "
                f"the object got a tag of the type {_kind(old)}. The digits, the size and the conditions "
                "of the object are for that type. Use the same type in both places."
            )


def _kind(tag: Tag) -> str:
    """Return the data type of *tag*, and the length of a text."""
    if tag.data_type != TagDataType.ASCII_STRING:
        return str(tag.data_type)
    return f"{tag.data_type} with data_count {tag.data_count}"


def address_warnings(screens: Iterable[Screen], tags: Mapping[str, Tag]) -> Iterator[Flaw]:
    """Yield a warning for each two names on *screens* that *tags* gives the same address in a PLC.

    Two texts that only share some of their characters get none, because a part of a text can be meant.
    """
    first: dict[tuple[str, str, int, bool], tuple[str, str]] = {}
    seen = set()
    for obj, call, name in _uses(screens):
        tag = tags.get(name)
        if name in seen or tag is None or (address := _address(tag)) is None:
            continue
        seen.add(name)
        other, owner = first.setdefault(address, (name, call))
        if other != name:
            yield Flaw(
                f"The tags {other!r} and {name!r} have the same address, {tag.address} of "
                f"{device_name(tag)}. So they are one tag in the PLC. {owner} uses {other!r}, and "
                f"{call} uses {name!r}. Correct one address, or use one name for both.",
                kind="tags",
                short=f"{other!r} and {name!r} have the same address, {tag.address} of {device_name(tag)}, so they are "
                "one tag in the PLC",
                advice="Correct one address, or use one name for both.",
                place=site_of(obj, None),
            )


def is_old(part: Any) -> bool:
    """Return whether a reader made *part*, an object or an alarm, and not a call in a `panel` block."""
    return getattr(part, "project", None) is not None and not getattr(part, "added_by", "")


def machine_problems(
    screens: Iterable[Screen],
    tags: Mapping[str, Tag],
    alarms: Iterable[tuple[MicroAlarm, str, str]] = (),
    target: Any = None,
) -> Iterator[str]:
    """Yield a problem for each name on *screens* that is a tag of another PLC in *tags*, those of the file.

    `a.tags | b.tags` and a list can put the tag of another panel in the place of the one that the object got.
    *alarms* are those of `alarm_uses`. On an old screen, a name can mean a tag of *target*, the project of
    ``workspace=``.
    """
    found = set()
    for part, call, name in (*_uses(screens), *alarms):
        drawn, written, old = part.known_tags.get(name), tags.get(name), is_old(part)
        if drawn is None or written is None or (old, name) in found or same_plc(drawn, written):
            continue
        if old and target and any(each.key == target.key for each, _ in projects_of([written])):
            continue
        found.add((old, name))
        advice = (
            "To give the old screens your tags, change the project first: old = dataclasses.replace(old, tags=tags). "
            "Then pass its screens and alarms."
            if old
            else "To write the same screens for another PLC, pass the hmi of the panel block and not its screens."
        )
        where = written.device.name if written.device else "the panel"
        yield (
            f"{call} got the tag {name!r} of {plc_of(drawn) or 'the panel'}, and tags= has {name!r} of "
            f"{plc_of(written) or 'the panel'}. In the file, the object would use the tag of {where}. If they are "
            f"two tags, give one of them another name, or write a file for each. {advice}"
        )


def panel_problems(screens: Iterable[Screen]) -> Iterator[str]:
    """Yield a problem for each name on *screens* that two panels know as different tags."""
    best: dict[str, tuple[Tag, str]] = {}
    found = set()
    for obj, call, name in _uses(screens):
        tag = obj.known_tags.get(name)
        if tag is None or name in found:
            continue
        other, owner = best.setdefault(name, (tag, call))
        if problem := two_tags(tag, other, call, owner):
            found.add(name)
            yield problem
        elif better(other, tag) is tag:
            # A tag without the address of its PLC is equal to the tags of two machines, so it must not stay here.
            best[name] = tag, call


def _uses(screens: Iterable[Screen]) -> Iterator[tuple[StyledObject, str, str]]:
    """Yield each object of *screens*, its call and its screen as a text, and the name of each of its tags."""
    for screen in screens:
        for obj in screen.objects:
            if isinstance(obj, StyledObject):
                call = f"{call_of(obj)} on screen {screen.number}"
                yield from ((obj, call, name) for _, name, _ in obj.used_tags())


def press_warnings(screens: Iterable[Screen], context: PanelContext) -> Iterator[Warned]:
    """Yield a warning for each button on *screens* that misleads the operator about its bit."""
    screens = list(screens)
    found = [
        (screen.number, obj)
        for screen in screens
        for obj in screen.objects
        if isinstance(obj, StyledObject)
    ]
    starts, stops = (
        [obj for number, obj in found if context.roles.get((number, obj.name)) == role]
        for role in ("start", "stop")
    )
    screens_by = {each.number: each.title for each in screens}
    titles = {each.number: f' "{one_line(each.title)}"' if each.title else "" for each in screens}

    def warned(
        number: int, obj: StyledObject, text: str, short: str, advice: str, **parts: Any
    ) -> Warned:
        """Return the warning that the call of *obj* and *text* say. The others are parts of its `Flaw`."""
        start = f"Screen {number}{titles[number]}: "
        flaw = Flaw(text, kind="press", short=short, advice=advice, **parts)
        found = warning(context.leaves[number, obj.name], flaw)
        return found._replace(screen=number, start=start, title=one_line(screens_by[number]))

    for start, stop, text, short in _same_press_warnings(starts, stops):
        number = next(number for number, obj in found if obj is start)
        advice = "Give one of them another tag, action or value."
        yield warned(number, start, text, short, advice, others=(site_of(stop, None),))
    # A popup shows its own bit, because it is there only while the bit is on.
    windows = {window.number: {window.frame.tag} for window in context.windows}
    seen = dict(windows)
    for number, obj in found:
        seen[number] = seen.get(number, set()) | obj.seen_tags()
    # A popup can open over an object that shows the tag, so there each object of the panel counts.
    anywhere = set().union(*seen.values())
    seen |= dict.fromkeys(windows, anywhere)
    for number, obj in found:
        lamp = getattr(obj, "lamp", None)
        # A `picture_button` without lamp= has its own tag in the field `lamp`.
        if lamp is not None and lamp not in obj.press_effect() and obj.looks_same():
            advice = f"Pass on= with what the button shows while {lamp!r} is on"
            if not isinstance(getattr(obj, "on", None), Caption):
                advice = "Pass two pictures, one as on= and the other as off="
            yield warned(
                number,
                obj,
                f"has lamp={lamp!r}, and it looks the same while {lamp!r} is on and off. So the "
                f"operator cannot see the state of {lamp!r}. {advice}, or leave lamp= out.",
                f"{NAME} looks the same while its lamp {lamp!r} is on and off",
                "Pass on= with what the button shows while its lamp is on, or leave lamp= out.",
            )
        for tag, effect in obj.press_effect().items():
            if effect is Press.TOGGLE and obj.looks_same() and tag not in seen[number]:
                advice = f"Pass on= with what the button shows while {tag!r} is on, or add"
                if lamp not in (None, tag):
                    advice = "Add"  # There, on= shows the state of the other tag.
                advice += f" a lamp with tag={tag!r} to the {'window' if number in windows else 'screen'}."
                yield warned(
                    number,
                    obj,
                    f"toggles {tag!r}, and it looks the same while {tag!r} is on and off. So the operator cannot "
                    f"see what the next press does. {advice}",
                    f"{NAME} toggles {tag!r}, and looks the same while it is on and off",
                    "So the operator cannot see what the next press does. Pass on= with what the button "
                    "shows while its bit is on, or add a lamp with its tag.",
                    what="buttons toggle a bit, and they look the same while it is on and off",
                    detail=tag,
                )


def _same_press_warnings(
    starts: Iterable[StyledObject], stops: Iterable[StyledObject]
) -> Iterator[tuple[StyledObject, StyledObject, str, str]]:
    """Yield the first Start that writes the same to the same tags as a Stop.

    With it come that Stop, what is wrong, and the short line.
    """
    # A large panel has hundreds of each. So compare a Start only with the Stops that write one of its tags.
    by_tag: dict[str, list[tuple[StyledObject, dict[str, object]]]] = {}
    for stop in stops:
        other = stop.press_effect()
        for tag in other:
            by_tag.setdefault(tag, []).append((stop, other))
    seen: set[str] = set()
    for start in starts:
        effect = start.press_effect()
        for stop, other in (each for tag in effect for each in by_tag.get(tag, ())):
            same = [tag for tag in effect if tag in other and effect[tag] == other[tag]]
            if not same or len(same) < min(len(effect), len(other)):
                continue  # A recipe can clear the same bit at the start and at the stop.
            # Two buttons that take turns can toggle the same bit. With a momentary one, the PLC can do that.
            turns = all(effect[tag] in _IN_TURNS for tag in same)
            if seen.issuperset(same) or (turns and start.visibility.never_with(stop.visibility)):
                continue
            seen.update(same)
            text = (
                f"and {call_of(stop)} do the same to {' and '.join(map(repr, same))}. So the Stop does not undo "
                "what the Start does. Give one of them another tag, action or value."
            )
            short = f"{NAME} and the Stop {OTHERS} do the same to {word_list([*map(repr, same)])}"
            yield start, stop, text, short


# In lower case, as `str.casefold` writes them. It writes both signs for micro as the Greek letter.
_UNITS = frozenset(
    "hz khz rpm rps % s sec secs seconds ms msec us μs min mins minutes h hr hrs hour hours d day days psi bar mbar "
    "kpa mpa pa torr mmhg in inch inches ft yd mm cm m km um μm nm n·m n-m ft-lb ft-lbs lb-ft in-lb in-lbs n kn f c k "
    "°f °c degf degc deg degrees ° v mv kv va kva a ma amps ohm ohms w kw mw kwh wh hp gal l ml cl hl m3 m³ m2 m² ft3 "
    "ft³ cfm gpm gph lpm lb lbs lbf oz g mg kg t ton tons ppm db pcs units".split()
)
_BARE_UNITS = frozenset(unit for unit in _UNITS if len(unit) > 1 or unit in "%°") - {
    "in",
    "day",
    "days",
    "units",
}
"""The units that count without parentheses or a comma. Zone C and Zone F are two zones."""

Label = tuple[str, str]
"""A label without its case, its spaces and its unit, and that unit or ""."""


def _is_unit(text: str) -> bool:
    """Return whether *text* is a unit, such as "m/min" or "0.1 s"."""
    unit = re.sub(r"^\d+([.,]\d+)?\s*", "", text)
    return all(part.strip() in _UNITS for part in unit.split("/"))


def _label(text: str) -> Label:
    """Return the `Label` of *text*."""
    text = " ".join(text.casefold().split()).rstrip(" :.")
    # A unit is in parentheses, or after a comma.
    for pattern in (r"(.*\S)\s*[(\[](.*)[)\]]", r"(.*\S),\s*(.*)"):
        found = re.fullmatch(pattern, text)
        if found and _is_unit(unit := found[2].strip().rstrip(".")):
            return found[1].rstrip(" :,"), unit
    start, _, last = text.rpartition(" ")
    is_unit = last == "m/s" or (_is_unit(last) and not _BARE_UNITS.isdisjoint(last.split("/")))
    return (start.rstrip(" :,"), last) if start and is_unit else (text, "")


def _same_label(one: Label, two: Label) -> bool:
    """Return whether two labels are the same. They are if only one of them has a unit."""
    return one[0] == two[0] and (one[1] == two[1] or not (one[1] and two[1]))


class _Labeled(NamedTuple):
    """An object that writes a tag, and what the operator reads on it."""

    label: Label
    #: The text of a button that has a `label=` too, or None.
    text: Label | None
    obj: StyledObject
    site: Site
    #: The call in the whole text, with the number of its screen.
    call: str


def _labeled(obj: StyledObject, node: object, screen: object) -> _Labeled | None:
    """Return *obj*, which the call of *node* added, with its text and its `label=`. It is None if it has neither."""
    text = " ".join((getattr(node, "text", None) or "").split())
    # The text of a picture is the name of its file. A placeholder is the text that the editor puts there.
    if obj.FROM_FILES or text in obj.placeholders():
        text = ""
    shown_one = obj.shown_label()
    label = " ".join(first_text(shown_one.text).split()) if shown_one else ""
    if label in obj.placeholders():
        label = ""
    if not (text or label):
        return None
    call, site = call_of(obj), site_of(obj, screen)
    own = None
    # The text of an entry is its label. A button can have both.
    if label and label != text:
        own = _label(text) if text else None
        said = f' with the label "{cut(one_line(label))}"'
        call, site = call + said, site._replace(name=site.name + said)
        text = f"{label} {text}"
    return _Labeled(_label(text), own, obj, site, f"{call} on screen {shown(screen)}")


def _reads_alike(one: _Labeled, two: _Labeled) -> bool:
    """Return whether the two have the same label. A button without `label=` can be one that has it elsewhere."""
    return (
        _same_label(one.label, two.label)
        or (one.text is not None and two.text is None and _same_label(one.text, two.label))
        or (two.text is not None and one.text is None and _same_label(two.text, one.label))
    )


def _by_label(objects: Iterable[_Labeled]) -> list[_Labeled]:
    """Return the first of *objects* in the script for each label."""
    found: list[_Labeled] = []
    # One without a `label=` or a unit can be like two others that differ, so it comes after them.
    for each in sorted(
        objects, key=lambda each: (each.text is None, not each.label[1], each.site.source.place)
    ):
        if not any(_reads_alike(each, other) for other in found):
            found.append(each)
    return sorted(found, key=lambda each: each.site.source.place)


def _show_together(objects: Sequence[_Labeled]) -> list[_Labeled]:
    """Return those of *objects* that can show at the same time as another one with another label."""
    return [
        one
        for one in objects
        if any(
            not _reads_alike(one, two) and not one.obj.visibility.never_with(two.obj.visibility)
            for two in objects
        )
    ]


def _limits(obj: StyledObject) -> tuple[object, ...]:
    """Return the limits of what the operator can set with *obj*. Without a field for them, it is empty."""
    limits = tuple(
        get_field(obj, path) for path in ("range.minimum", "range.maximum") if path in obj.IN_TAG
    )
    return limits


def same_tag_warnings(screens: Iterable[Screen], context: PanelContext) -> Iterator[Flaw]:
    """Yield a warning for the objects of *screens* with different labels that write one tag in the same way.

    Those are the objects with which the operator sets the value of the tag, and the buttons that do the same. The
    warning is only a question, because the user can want that. These are usual, so they get none:

    - Two buttons that open the same window. The operator sees what each one does.
    - Buttons that take turns with `visible=`. The operator sees only one of them. But two entries that take turns are
      still two labels for one value.
    - A Start and a Stop. `press_warnings` has a warning about them.
    """
    windows = {window.frame.tag for window in context.windows}
    values: dict[str, list[_Labeled]] = {}
    presses: dict[frozenset[tuple[str, object]], list[_Labeled]] = {}
    roles = {}
    for screen in screens:
        for obj in screen.objects:
            if not isinstance(obj, StyledObject):
                continue
            key = screen.number, obj.name
            each = _labeled(obj, context.leaves.get(key), screen.number)
            if each is None:
                continue
            roles[id(obj)] = context.roles.get(key)
            effect = obj.press_effect()
            if obj.SETS_VALUE:
                own = {
                    name
                    for path, name, _ in obj.used_tags()
                    if path.partition("[")[0] in ("tag", "tags")
                }
                for name in effect.keys() & own:
                    values.setdefault(name, []).append(each)
            elif effect and Press.ANY not in effect.values() and windows.isdisjoint(effect):
                # A press can write one bit as True and as 1. The two are equal.
                presses.setdefault(frozenset(effect.items()), []).append(each)

    def flaw(objects: list[_Labeled], does: str, both: str = "", then: str = "") -> Flaw:
        """Return the warning about *objects*. *both* is the word before *does* if there are two of them."""
        calls = [each.call for each in objects]
        stops = [each.call for each in objects if each.site.stop]
        both *= len(objects) == 2
        advice = "Fine if you want that. Otherwise correct the tag of one."
        return Flaw(
            f"{some_of(calls, stops)} {both}{does}. {then}{advice}",
            kind="tags",
            short=f"{OTHERS} {both}{does}",
            others=tuple(each.site for each in objects),
            advice=(advice,),
            place=objects[0].site,
        )

    for names, found in _together(values):
        objects = _by_label(found)
        if len(objects) < 2:
            continue
        tags = word_list([*map(repr, names)])
        does = f"set the same tag{'s' * (len(names) > 1)}, {tags}"
        limits = {limit for each in objects if (limit := _limits(each.obj))}
        does += ", with different limits" * (len(limits) > 1)
        yield flaw(objects, does, then="A change of one changes the other. ")
    for effect, found in presses.items():
        if any(roles[id(each.obj)] == "stop" for each in found):
            found = [each for each in found if roles[id(each.obj)] != "start"]
        objects = _by_label(_show_together(found))
        if len(objects) > 1:
            yield flaw(objects, _does(dict(effect)), "both ")


def _together(values: Mapping[str, list[_Labeled]]) -> list[tuple[list[str], list[_Labeled]]]:
    """Return the objects of each tag in *values*. The tags that have the same objects come together."""
    found: dict[object, tuple[list[str], list[_Labeled]]] = {}
    for name in sorted(values):
        key = tuple(id(each.obj) for each in values[name])
        found.setdefault(key, ([], values[name]))[0].append(name)
    return [*found.values()]


def _does(effect: Mapping[str, object]) -> str:
    """Return what a press with *effect* does, for a sentence about several buttons."""
    names = word_list([*map(repr, sorted(effect))])
    if len(effect) > 1:
        return f"write the same to {names}"
    ((tag, value),) = effect.items()
    if value is Press.MOMENTARY_ON:
        return f"turn {tag!r} on while they are pressed"
    if value is Press.MOMENTARY_OFF:
        return f"turn {tag!r} off while they are pressed"
    if value is Press.TOGGLE:
        return f"toggle {tag!r}"
    if isinstance(value, bool):
        return f"turn {'on' if value else 'off'} {tag!r}"
    return f"write {shown(value)} to {tag!r}"


_IN_TURNS = (Press.TOGGLE, Press.MOMENTARY_ON, Press.MOMENTARY_OFF)


def _delay(obj: StyledObject) -> float:
    """Return for how many seconds an operator must press *obj* before it does something."""
    return getattr(obj, "press_delay", False) and getattr(obj, "press_delay_seconds", None) or 0


def does_the_same(obj: StyledObject, stop: StyledObject, closes: str | None = None) -> bool:
    """Return whether a press of *obj* does what a press of *stop* does, as fast.

    *closes* is the bit of the window that has *obj*. The press may also turn that bit off.
    """
    effect, wanted = obj.press_effect(), stop.press_effect()
    but_close = {tag: value for tag, value in effect.items() if (tag, value) != (closes, False)}
    return wanted in (effect, but_close) and _delay(obj) <= _delay(stop)


def hides_stop(
    cover: StyledObject, role: str | None, stop: StyledObject, closes: str | None = None
) -> bool:
    """Return whether *cover*, which has the role *role*, takes *stop* away while it lies above it.

    A Start above a Stop is a usual way to use one place for both. The Stop shows as soon as the Start is
    hidden. So a Start does not count if it has a condition that is not the one of the Stop. *closes* is that
    of `does_the_same`.
    """
    shows = cover.visibility
    gives_way = role == "start" and shows.enabled and shows != stop.visibility
    return not gives_way and not does_the_same(cover, stop, closes)


def call_of(obj: StyledObject) -> str:
    """Return the call that added *obj* and its line, or its type and its name."""
    return obj.added_by or obj.described()


def _comparisons(obj: StyledObject, tags: Mapping[str, Tag]) -> Iterator[tuple[str, Any, Tag]]:
    """Yield the name, the group and the tag of each comparison of *obj* that is on.

    A comparison is a group with `tag`, `condition` and `value`, such as `visibility`.
    """
    for name in obj.groups():
        group = getattr(obj, name)
        if not all(hasattr(group, item) for item in ("enabled", "tag", "condition", "value")):
            continue
        tag = tags.get(group.tag or "")
        if group.enabled and tag is not None:
            yield name, group, tag


def _bit_value(group: Any) -> int | None:
    """Return the one value of a bit, 0 or 1, for which the comparison of *group* is true, or None."""
    compare = COMPARE[Condition.EQUAL if group.condition is None else group.condition]
    value = 1 if group.value is None else group.value
    found = [bit for bit in (0, 1) if compare(bit, value)]
    return found[0] if len(found) == 1 else None


def comparison_problems(
    obj: StyledObject, tags: Mapping[str, Tag], said: Callable[[str], str] | None = None
) -> Iterator[str]:
    """Yield a problem for each comparison of *obj* that its tag does not allow.

    Such a comparison is the same for every value of the tag, or C-more ignores it. *said* is that of
    `tag_problems`.
    """
    said = said or partial(written, obj)
    for name, group, tag in _comparisons(obj, tags):
        if (
            tag.data_type == TagDataType.DISCRETE
            and group.condition not in (None, Condition.EQUAL)
            and not getattr(group, "from_when", False)
            and (bit := _bit_value(group)) is not None
        ):
            yield (
                f"{said(f'{name}.condition')} is {shown(Condition(group.condition))}. The tag "
                f"{group.tag!r} is of the type {tag.data_type}, and C-more compares such a tag only "
                f"with ON or OFF. Set {said(f'{name}.condition')} to 'equal' and "
                f"{said(f'{name}.value')} to {bit}."
            )
            continue
        known = shown(group.value)
        if group.value is None and tag.data_type == TagDataType.DISCRETE:
            known = "None, and C-more then uses 1"
        if problem := range_problem(f"{said(f'{name}.value')} is {known}", group, tag):
            yield problem


def range_problem(start: str, group: Any, tag: Tag) -> str | None:
    """Return why the comparison of *group* with *tag* is the same for every number of the tag, or None.

    *start* are the words with which the problem starts, such as "visible.value is 5".
    """
    value = group.value
    if value is None and tag.data_type == TagDataType.DISCRETE:
        value = 1
    if value is None or tag.data_type not in WHOLE_NUMBERS:
        return None
    what = f"{start}. The tag {group.tag!r} is of the type {tag.data_type}, which holds"
    if value != int(value):
        return f"{what} whole numbers. Pass a whole number."
    low, high = WHOLE_NUMBERS[tag.data_type]
    sometimes, always = {
        Condition.EQUAL: (low <= value <= high, False),
        Condition.NOT_EQUAL: (True, not low <= value <= high),
        Condition.LESS: (value > low, value > high),
        Condition.GREATER: (value < high, value < low),
        Condition.LESS_OR_EQUAL: (value >= low, value >= high),
        Condition.GREATER_OR_EQUAL: (value <= high, value <= low),
    }[Condition.EQUAL if group.condition is None else group.condition]
    if not always and sometimes:
        return None
    return (
        f"{what} {low} to {high}. So the comparison is {'always' if always else 'never'} true. Change the "
        "value or the comparison."
    )


def with_bit_values(obj: StyledObject, tags: Mapping[str, Tag]) -> StyledObject:
    """Return *obj* with each comparison of `when` with a Discrete tag as equal to 0 or 1."""
    changes = {}
    for name, group, tag in _comparisons(obj, tags):
        if (
            tag.data_type == TagDataType.DISCRETE
            and getattr(group, "from_when", False)
            and (bit := _bit_value(group)) is not None
        ):
            changes[name] = replace(group, condition=Condition.EQUAL, value=bit)
    return replace(obj, **changes)
