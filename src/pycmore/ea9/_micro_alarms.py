"""The alarms of a C-more Micro project, and the records that hold them.

The second section of the file ends with 16 records in the order of the priority. A record has 12 bytes and a
text. It is empty if all 12 bytes are 0. EA1-PGM 4.51 made the records in `tests/fixtures/cmore-micro/v4.51/alarms.mgp`,
and the simulator of an EA3-T4CL showed what each value does.
"""

from __future__ import annotations

import re
import struct
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Literal, NamedTuple, get_args

from .._common import collection
from ..tags import Tag, TagDataType
from ._calls import COMPARISONS, When, tag_name
from ._checks import _bit_value, _similar, better, is_old, range_problem, two_tags
from ._decimals import Meant, number_in
from ._object import Visibility
from ._panels import PanelSize
from ._schema import NUMBER, Condition
from ._values import cut, shown
from ._warned import Flaw

Backlight = Literal["normal", "blue", "red", "purple", "green", "cyan", "yellow", "off"]
"""What the backlight does during an alarm, in the order of the numbers in the file."""
Led = Literal["F1", "F2", "F3", "F4", "F5"]
"""The function key whose LED blinks, in the order of the numbers in the file."""

MAX_ALARMS = 16
MAX_TEXT = 255
"""The most characters of a text in the file, which has one byte for the length."""
_SAVED = 129
"""How many characters of a text with 200 EA1-PGM 4.51 kept when it saved the project."""
_ROOM = {(480, 272): 53, (272, 480): 34, (320, 240): 53, (240, 320): 40}
"""How many characters of a text the simulator of EA1-PGM 4.51 shows, by the width and the height of the panel."""
TYPES = (TagDataType.DISCRETE, TagDataType.UNSIGNED_INT_16, TagDataType.BCD_INT_16)
"""The only data types that the Alarm Control Setup of EA1-PGM offers."""

_COLORS: tuple[Backlight, ...] = get_args(Backlight)
_LEDS: tuple[Led, ...] = get_args(Led)
_WORDS = {condition: word for word, condition in COMPARISONS.items()}
_PRINTABLE = re.compile("[ -~]*")
# The TagID, the kind, the state, the comparison, the actions, the number, the LED, the two colors and the length of
# the text.
_HEAD = struct.Struct("<HBBBBHBBBB")
_NUMBER = _ON = 0xFF
_BEEP, _LED, _BACKLIGHT, _BANNER = 1, 2, 4, 8
_BLINK = 0x80


@dataclass(frozen=True)
class MicroAlarm:
    """An alarm of a C-more Micro. The panel does the actions of the alarm while *condition* is true.

    A panel has up to 16 alarms. If several conditions are true, it does only the actions of the first of these alarms
    in the list. When that condition ends, the next alarm takes its place.

    `text` blinks at the top of every screen, and covers what is there. It has only printable ASCII characters. In
    the simulator, a panel in landscape shows the first 53 of them, an EA3-T4CL in portrait 34, and an EA3-T6CL in
    portrait 40. `write_micro` warns you if the operator sees only a part. It writes up to 255 characters, but a
    save in EA1-PGM keeps only the first 129. No panel shows the rest, so only the text in the file is lost. On an
    EA3-T4CL in landscape, a text of more than 30 characters has small letters. The help of EA1-PGM names a limit of
    21 characters, and nobody has tested a longer text on a panel. With ``""``, the alarm shows no text.

    `condition` is a comparison of `when`, such as ``when("Tank_Level", ">=", 90)``. For a Discrete tag, write
    ``when("Pump_Fault", "==", 1)`` for on and ``when("Door_Closed", "==", 0)`` for off. The tag is of the
    type Discrete, Unsigned_int_16 or BCD_int_16. The number is the one in the tag, so pass 900 for a tag that shows
    90.0, or ``Decimal("90.0")``.

    `backlight` is a color for the screen: ``"blue"``, ``"red"``, ``"purple"``, ``"green"``, ``"cyan"``,
    ``"yellow"``, ``"off"`` for a black screen, or ``"normal"`` for the usual color. With two of them, such as
    ``("red", "normal")``, the screen blinks between both.

    `led` is the function key whose LED blinks, ``"F1"`` to ``"F5"``. The simulator of an EA3-T6CL showed it. The
    one of an EA3-T4CL has no function keys, and nobody has tested `led` for that panel. With `beep`, the panel
    beeps. The help of EA1-PGM says so, and nobody has listened for the beep.
    """

    text: str
    condition: When
    backlight: Backlight | tuple[Backlight, Backlight] | None = None
    beep: bool = False
    led: Led | None = None
    #: The old project that pycmore read the alarm from, a `ProjectDevices`, or None. `replace` keeps it.
    project: Any = field(default=None, compare=False, repr=False)
    #: The tags of that project, by name. The file does not hold them.
    known_tags: Mapping[str, Tag] = field(default_factory=dict, compare=False, repr=False)


class LostAlarm(NamedTuple):
    """What `write_micro` would not write again of an alarm in a file."""

    #: The place of the alarm in `ReadAlarms.alarms`, from 1. For an alarm without its tag, the row in the file.
    number: int
    setting: str | None
    value: object
    reason: str
    note: bool = False


class ReadAlarms(NamedTuple):
    """The alarms of a file, and the place in the section where their records start."""

    alarms: tuple[MicroAlarm, ...]
    losses: list[LostAlarm]
    start: int


def all_alarms(alarms: Iterable[MicroAlarm] | None) -> tuple[MicroAlarm, ...]:
    """Return *alarms*, the argument of `write_micro`, as a tuple."""
    if alarms is None:
        return ()
    if isinstance(alarms, Mapping):
        raise TypeError(f"alarms is {cut(shown(alarms), 80)}. Pass a list of MicroAlarm records.")
    found = tuple(collection(alarms, MicroAlarm))
    for number, alarm in enumerate(found, 1):
        if not isinstance(alarm, MicroAlarm):
            raise TypeError(
                f"Item {number} of alarms is {cut(shown(alarm), 80)}. Pass a MicroAlarm."
            )
    return found


def alarm_tags(alarms: Iterable[MicroAlarm]) -> Iterator[str]:
    """Yield the name of the tag of each alarm that has one."""
    for alarm in alarms:
        if isinstance(alarm.condition, When) and (name := tag_name(alarm.condition.tag)):
            yield name


def tags_with(tags: Mapping[str, Tag], alarms: Iterable[MicroAlarm]) -> dict[str, Tag]:
    """Return *tags* and each `Tag` that a condition of *alarms* has.

    Raises:
        ValueError: A tag of an alarm differs from the one with the same name.
    """
    found = dict(tags)
    for number, alarm in enumerate(alarms, 1):
        tag = getattr(alarm.condition, "tag", None)
        if not isinstance(tag, Tag):
            continue
        other = found.get(tag.tag_name, tag)
        if problem := two_tags(tag, other, "this alarm", "the others"):
            raise ValueError(f"{_called(number, alarm)}: {problem}")
        found[tag.tag_name] = better(other, tag)
    return found


def alarm_uses(alarms: Iterable[MicroAlarm]) -> Iterator[tuple[MicroAlarm, str, str]]:
    """Yield each of *alarms* that has a tag, the words for it and the name of the tag."""
    for number, alarm in enumerate(alarms, 1):
        for name in alarm_tags([alarm]):
            yield alarm, _called(number, alarm), name


def _called(number: int, alarm: MicroAlarm) -> str:
    return f"Alarm {number} {shown(alarm.text)}"


class _Compared(NamedTuple):
    """What the file has for a condition: the name of the tag, the comparison and the number."""

    tag: str
    condition: Condition
    value: int
    meant: Meant | None = None
    """The `Decimal` of the condition."""
    old: bool = False
    """Whether `read_micro` returned the alarm."""


def comparisons(
    alarms: Iterable[MicroAlarm], tags: Mapping[str, Tag]
) -> Iterator[tuple[str, _Compared]]:
    """Yield the words for each of *alarms* that has no problem in its condition, and the comparison."""
    for number, alarm in enumerate(alarms, 1):
        if not isinstance(found := _compared(alarm.condition, tags), str):
            yield (
                f"Alarm {shown(alarm.text) if alarm.text else number}",
                found._replace(old=is_old(alarm)),
            )


def _compared(condition: object, tags: Mapping[str, Tag]) -> _Compared | str:
    """Return the comparison of *condition*, or what is wrong with it."""
    example = "such as when('Pump_Fault', '==', 1) for a tag that is on, or when('Level', '>=', 90)"
    if not isinstance(condition, When):
        return f"its condition is {shown(condition)}. Pass a comparison, {example}."
    name, word, value = tag_name(condition.tag), condition.comparison, condition.value
    if name is None:
        return f"its condition is {condition!r}. The first argument of when must be a tag."
    if not isinstance(word, str) or word not in COMPARISONS:
        known = ", ".join(COMPARISONS)
        return f"its condition is {condition!r}. The comparison must be one of {known}."
    if (tag := tags.get(name)) is None:
        return f"its tag is {name!r}. There is no tag with that name in tags.{_similar(name, tags, TYPES)}"
    if tag.data_type not in TYPES:
        return (
            f"its tag {name!r} is of the type {tag.data_type}. An alarm of a C-more Micro accepts only a tag of the "
            f"type {', '.join(TYPES[:-1])} or {TYPES[-1]}. Let the PLC compare the number, and pass the "
            "Discrete tag with the result."
        )
    value, problem = number_in(given := value, tag)
    if problem:
        return f"its number is {shown(given)}. {problem}"
    meant = None
    if isinstance(given, Decimal):
        meant = Meant("condition", name, given, value, ("condition",))
    if isinstance(value, bool) and tag.data_type == TagDataType.DISCRETE:
        value = int(value)
    if problem := NUMBER.check(value):
        return f"its number is {shown(value)}. {problem}"
    compared = Visibility(True, name, COMPARISONS[word], value)
    if problem := range_problem(f"its number is {shown(value)}", compared, tag):
        return problem
    if tag.data_type == TagDataType.DISCRETE:
        bit = _bit_value(compared)
        # `range_problem` refused a comparison that is true for both states or for none.
        assert bit is not None
        return _Compared(name, Condition.EQUAL, bit)
    return _Compared(name, COMPARISONS[word], int(value), meant)


def alarm_problems(alarms: Sequence[MicroAlarm], tags: Mapping[str, Tag]) -> Iterator[str]:
    """Yield a problem for each value that an alarm of C-more Micro cannot have. *tags* are those of the project."""
    if len(alarms) > MAX_ALARMS:
        yield (
            f"There are {len(alarms)} alarms. A C-more Micro has at most {MAX_ALARMS}. Remove "
            f"{len(alarms) - MAX_ALARMS}, or let the PLC combine some."
        )
    for number, alarm in enumerate(alarms, 1):
        for problem in problems_of(alarm, tags):
            yield f"{_called(number, alarm)}: {problem}"


def cut_texts(alarms: Sequence[MicroAlarm], panel: PanelSize | None) -> Iterator[str]:
    """Yield a warning for each of *alarms* whose text is longer than *panel* shows."""
    room = None if panel is None else _ROOM.get((panel.width, panel.height))
    for number, alarm in enumerate(alarms, 1):
        if room is not None and isinstance(alarm.text, str) and len(alarm.text) > room:
            saved = (
                f"A save in C-more Micro keeps only the first {_SAVED}. "
                if len(alarm.text) > _SAVED
                else ""
            )
            text = (
                f"{_called(number, alarm)}: its text has {len(alarm.text)} characters. The operator sees only the "
                f"first {room}: {shown(alarm.text[:room])}. {saved}Shorten it."
            )
            short = f"{_called(number, alarm)}: the operator sees {room} of the {len(alarm.text)} characters of its text"
            yield Flaw(text, kind="text", short=short, advice=("Shorten the text.",))


def problems_of(alarm: MicroAlarm, tags: Mapping[str, Tag]) -> Iterator[str]:
    """Yield each problem of *alarm*, without its number."""
    text, light = alarm.text, alarm.backlight
    if not isinstance(text, str):
        yield f'its text is {shown(text)}. Pass a string, or "" for an alarm without a text.'
    elif len(text) > MAX_TEXT:
        yield f"its text has {len(text)} characters. The file has room for {MAX_TEXT}."
    elif found := _PRINTABLE.sub("", text):
        yield f"its text has {shown(found[0])}. An alarm can have only the printable ASCII characters."
    if isinstance(found := _compared(alarm.condition, tags), str):
        yield found
    colors = light if isinstance(light, tuple) else (light,)
    if isinstance(light, list):
        yield f"backlight is {shown(light)}. Pass a tuple, such as ('red', 'normal')."
    elif light is not None and not all(
        isinstance(each, str) and each in _COLORS for each in colors
    ):
        yield f"backlight is {shown(light)}. Pass one of {', '.join(_COLORS)}, or two of them to blink."
    elif isinstance(light, tuple) and (len(light) != 2 or light[0] == light[1]):
        yield f"backlight is {shown(light)}. Pass two different colors to blink, or one color."
    if not isinstance(alarm.beep, bool):
        yield f"beep is {shown(alarm.beep)}. Pass True or False."
    if alarm.led is not None and alarm.led not in _LEDS:
        yield f"led is {shown(alarm.led)}. Pass one of {', '.join(_LEDS)}."
    if text == "" and light is None and alarm.beep is False and alarm.led is None:
        yield "it does nothing. Give it a text, or pass backlight=, beep=True or led=."


def with_alarms(
    section: bytes,
    alarms: Sequence[MicroAlarm],
    tags: Mapping[str, Tag],
    numbers: Mapping[str, int],
) -> bytes:
    """Return *section*, the second one of the blank project, with *alarms*.

    *numbers* has the TagID of each of *tags*. The caller has checked the alarms with `alarm_problems`.
    """
    empty = bytes(_HEAD.size)
    assert section.endswith(empty * MAX_ALARMS)  # The base has no alarm.
    records = [_record(alarm, tags, numbers) for alarm in alarms]
    records += [empty] * (MAX_ALARMS - len(alarms))
    return section[: -len(empty) * MAX_ALARMS] + b"".join(records)


def _record(alarm: MicroAlarm, tags: Mapping[str, Tag], numbers: Mapping[str, int]) -> bytes:
    compared = _compared(alarm.condition, tags)
    assert not isinstance(compared, str)  # `alarm_problems` checked it.
    name, condition, value, *_ = compared
    if tags[name].data_type == TagDataType.DISCRETE:
        event = (0, _ON * value, 0)
        value = 0
    else:
        event = (_NUMBER, 0, condition)
    light = alarm.backlight
    first, second = light if isinstance(light, tuple) else (light or "normal", None)
    actions = _BEEP * alarm.beep | _LED * (alarm.led is not None)
    actions |= _BACKLIGHT * (light is not None) | _BANNER * bool(alarm.text)
    text = alarm.text.encode("ascii")
    return (
        _HEAD.pack(
            numbers[name],
            *event,
            actions,
            value,
            0 if alarm.led is None else _LEDS.index(alarm.led),
            _COLORS.index(first),
            0 if second is None else _BLINK | _COLORS.index(second),
            len(text),
        )
        + text
    )


# Reading


class _Record(NamedTuple):
    """The values of a record in a file."""

    tag: int
    kind: int
    state: int
    condition: int
    actions: int
    value: int
    led: int
    color: int
    blink: int
    text: str


def _parse(section: bytes, at: int) -> list[_Record | None] | None:
    """Return the 16 records of *section* from *at*, with None for an empty one.

    Return None if they do not end with the section, or if one of them has a value that pycmore does not know.
    """
    found: list[_Record | None] = []
    for _ in range(MAX_ALARMS):
        if at + _HEAD.size > len(section):
            return None
        *head, size = _HEAD.unpack_from(section, at)
        at += _HEAD.size
        text = section[at : at + size].decode("cp1252", "replace")
        at += size
        if not (any(head) or size):
            found.append(None)
            continue
        record = _Record(*head, text)
        if (
            record.kind not in (0, _NUMBER)
            or record.state not in (0, _ON)
            or record.condition not in _WORDS
            or record.actions > _BEEP | _LED | _BACKLIGHT | _BANNER
            or record.led >= len(_LEDS)
            or record.color >= len(_COLORS)
            or record.blink & ~_BLINK >= len(_COLORS)
        ):
            return None
        found.append(record)
    return found if at == len(section) else None


def read_alarms(
    section: bytes, blank: bytes, names: Mapping[int, str], tags: Mapping[str, Tag]
) -> ReadAlarms | None:
    """Return the alarms in *section*, the second one of a file, or None if pycmore cannot read them.

    *blank* is that section of a blank project. *names* has the name of each tag by its TagID, and *tags* those
    that pycmore can hold.

    What is before the alarms can have another length than in a blank project, such as after the user gave
    a language another name. So this function looks for each place from which 16 records end exactly with the
    section. It prefers a place where the project has the tag of each alarm, and then the usual place. If more
    than one is left, it cannot tell which is right.
    """
    least = _HEAD.size * MAX_ALARMS
    usual = len(blank) - least
    last = len(section) - least
    places = {
        at: records
        for at in range(max(0, last - 255 * MAX_ALARMS), last + 1)
        if (records := _parse(section, at)) is not None
    }
    starts = [
        at for at, records in places.items() if all(r is None or r.tag in names for r in records)
    ] or [*places]
    if usual in starts:
        starts = [usual]
    if len(starts) != 1:
        return None
    alarms, losses = [], []
    for row, record in enumerate(places[starts[0]], 1):
        if record is None:
            continue
        if (name := names.get(record.tag)) is None:
            reason = (
                f"Row {row} of the Alarm Control Setup is not in alarms, because the project has no tag with "
                "this number."
            )
            losses.append(LostAlarm(row, "TagID", record.tag, reason))
            continue
        alarms.append(alarm := _alarm(record, name))
        tag = tags.get(name)
        if tag is not None and (tag.data_type == TagDataType.DISCRETE) != (record.kind == 0):
            what = "a number" if record.kind else "the state of a bit"
            reason = f"The alarm compares {what}, and the tag is of the type {tag.data_type}."
            losses.append(LostAlarm(len(alarms), "condition", alarm.condition, reason))
        for setting, value, reason in _unused(record):
            losses.append(LostAlarm(len(alarms), setting, value, reason, note=True))
        for problem in problems_of(alarm, tags):
            reason = f"write_micro refuses this alarm: {problem}"
            losses.append(LostAlarm(len(alarms), None, None, reason))
    return ReadAlarms(tuple(alarms), losses, starts[0])


def _unused(record: _Record) -> Iterator[tuple[str, object, str]]:
    """Yield the setting, the value and the reason for each part of *record* that has no effect."""
    off = "It has no effect, because {} is off."
    if record.actions & _BANNER:
        if not record.text:
            yield "text", "", "Banner Message is on, but it has no text. write_micro turns it off."
    elif record.text:
        yield "text", record.text, off.format("Banner Message")
    if record.led and not record.actions & _LED:
        yield "led", _LEDS[record.led], off.format("LED Blink")
    second = _COLORS[record.blink & ~_BLINK]
    if record.actions & _BACKLIGHT:
        if record.blink and not record.blink & _BLINK:
            yield "backlight", second, off.format("Blink")
    elif record.color or record.blink:
        pair = (_COLORS[record.color], second) if record.blink else _COLORS[record.color]
        yield "backlight", pair, off.format("Backlight")


def _alarm(record: _Record, name: str) -> MicroAlarm:
    """Return the alarm of *record*, whose tag has the *name*. A value of an action that is off is left out."""
    if record.kind:
        condition = When(name, _WORDS[Condition(record.condition)], record.value)
    else:
        condition = When(name, "==", int(record.state == _ON))
    light: Any = None
    if record.actions & _BACKLIGHT:
        light = _COLORS[record.color]
        if record.blink & _BLINK:
            light = (light, _COLORS[record.blink & ~_BLINK])
    return MicroAlarm(
        record.text if record.actions & _BANNER else "",
        condition,
        light,
        beep=bool(record.actions & _BEEP),
        led=_LEDS[record.led] if record.actions & _LED else None,
    )
