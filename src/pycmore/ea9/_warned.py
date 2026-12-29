"""What pycmore says about a thing that does not fit, is hard to use or can be a mistake.

A check returns a `Flaw`. It is the whole text of a warning, and it also has the short line for the terminal. A
`Warned` says which call the flaw is about. Two functions turn a list of these into text:

- `warning_messages` returns the whole texts. `hmi.warnings` and the page of `save_preview` have them. The objects that
  have the same flaw share a message, and some flaws have a table.
- `short_text` returns the text of the one `LayoutWarning` that Python prints. It looks like the output of ruff: a
  line for each place, then the advice for each kind once, then the count.
"""

from __future__ import annotations

import sys
import warnings
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from textwrap import fill
from typing import TYPE_CHECKING, Any, NamedTuple, Self

from ._values import LISTED, cut, one_line, shown, word_list

if TYPE_CHECKING:
    from ._layout import Node

KINDS = (
    "access",  # An old screen or object had a password, an interlock or a press delay, and the new one has none.
    "tags",  # Two objects share a tag, two tags share an address, or two PLCs do.
    "numbers",  # A number is another one for the operator than for the PLC.
    "stop",  # The operator may not see or press a Stop.
    "window",  # The window of a popup does not open or close as the operator expects.
    "press",  # A press does something that the operator does not see.
    "overlap",  # Objects lie on each other.
    "check",  # A number of the script that can be right.
    "digits",  # A number can be longer than its object shows.
    "small",  # An object is small for a finger.
    "layout",  # Something is too large for its place, or lies outside it.
    "text",  # C-more does not show the whole text, or its font is small.
    "drawing",  # A drawing is hard to see, or leaves its rectangle.
    "look",  # An object gets another look than the script says.
    "unused",  # An argument has no effect.
    "file",  # What a writer leaves out of the file, or could not read.
)
"""The kinds of warnings, in the order of the short lines.

First comes what lets anyone at the panel use the machine, and then what can make it do the wrong thing.
"""

NAME = "\0"
"""What `Flaw.short` has in the place of the name of the object that it is about."""
OTHERS = "\1"
"""What `Flaw.short` has in the place of the list of `Flaw.others`. `one_line` escapes both in a text of the user."""

_MOST = 10
"""The most short lines of one kind, unless more of them name a Stop. The page has the others."""
_NEVER_CUT = ("access",)
"""The kinds that show each object in a line of its own. Only the writers give them, so no page has what is left out."""
_WIDTH = 110


@dataclass(frozen=True)
class Source:
    """The place of a call in the code of the caller."""

    file: str
    line: int
    caller: Source | None = None
    """The line in the body of the screen that led to the call, if the call is in a function of the user."""
    call: int = 1
    """Which call it is, if the screen reaches the line several times, as in a loop."""

    def __str__(self) -> str:
        return f"{self.file}:{self.line}{self.notes}"

    @property
    def notes(self) -> str:
        """The caller and the number of the call in parentheses, or "" if there is nothing to say."""
        said = self.said(caller=True)
        return f" ({said})" if said else ""

    def said(self, *, caller: bool) -> str:
        """Return the number of the call for a text, and before it the *caller* if that is True."""
        found = [f"called from {self.caller}"] if caller and self.caller else []
        return ", ".join([*found, *([f"call {self.call}"] if self.call > 1 else [])])

    @property
    def place(self) -> tuple[str, int, int]:
        """The file, the line and the number of the call, to sort by."""
        return self.file, self.line, self.call


NOWHERE = Source("?", 0)


class Site(NamedTuple):
    """An object that a short line names, and the line that added it."""

    #: Such as "Start" in quotes.
    name: str = ""
    source: Source = NOWHERE
    #: Whether the object is a Stop. No list leaves it out.
    stop: bool = False
    #: A number of its own for an object on a screen. On another screen, another object can have the same name and
    #: line, and the same number of the call.
    number: int = 0


class AddedBy(str):
    """The call that added an object and its line, as a text. `StyledObject.added_by` is one."""

    site: Site

    def __new__(cls, text: str, site: Site | None = None) -> Self:
        made = super().__new__(cls, text)
        made.site = site or Site(text)
        return made


def site_of(obj: Any, screen: object) -> Site:
    """Return the `Site` of the object *obj*. If no call added it, that has its name and its *screen*, and no line."""
    if isinstance(obj.added_by, AddedBy):
        return obj.added_by.site
    return Site(f"{type(obj).__name__} {obj.name!r} on screen {shown(screen)}")


class Row(NamedTuple):
    """What a table says about one object."""

    #: The sentence above the table, with {} for the number of objects.
    title: str
    columns: tuple[str, ...]
    cells: tuple[str, ...]
    #: The sentences below the table. Without them, the table has those of `Flaw.advice`.
    advice: tuple[str, ...] = ()


class Flaw(str):
    """The whole text of a warning about one call, or the end of it after the name of the object.

    *kind* is one of `KINDS`. *short* is the line for the terminal, with `NAME` where the object is named. The check
    writes it, and nothing takes it out of the text. A text that is one short line itself needs none. *advice* says what
    helps. It comes once after the short lines. A tuple of sentences joins those of the other flaws of the kind, and a
    string gets a line of its own.

    *others* are the objects that the short line names besides, with `OTHERS` where their list is. `_listed` writes
    their lines, so a check never does. *place* is the object that the short line is about, if that is not the one of
    the `Warned`. If the flaw is about several places, *parts* has a flaw for each short line.

    If several objects of a screen have the same *what*, one message names them. It says what is wrong with them, such
    as "objects are below 12 points". *detail* is what differs from object to object, such as "10 points". *note* is
    the `StyledObject.label_note` in the text. With a *row*, the objects of all screens share a table.
    """

    kind: str
    short: str
    others: tuple[Site, ...]
    advice: str | tuple[str, ...]
    place: Site | None
    parts: tuple[Flaw, ...]
    what: str
    detail: str
    note: str
    row: Row | None

    def __new__(
        cls,
        text: str,
        *,
        kind: str = "layout",
        short: str = "",
        others: tuple[Site, ...] = (),
        advice: str | tuple[str, ...] = (),
        place: Site | None = None,
        parts: tuple[Flaw, ...] = (),
        what: str = "",
        detail: str = "",
        note: str = "",
        row: Row | None = None,
    ) -> Self:
        made = super().__new__(cls, text)
        made.kind, made.short, made.others = kind, short, others
        made.advice, made.place = advice, place
        made.parts, made.what, made.detail, made.note, made.row = parts, what, detail, note, row
        return made

    def but(self, text: str, **changes: Any) -> Flaw:
        """Return the flaw with another *text*, and with *changes* of its other parts."""
        parts: dict[str, Any] = {**vars(self), **changes}
        return Flaw(text, **parts)

    def with_tip(self, tip: str) -> Flaw:
        """Return the flaw with *tip* at the end of the text and of the short line.

        *tip* says what helps here, as a sentence without its capital letter and its period.
        """
        short = f"{self.line(named=True)}. {tip[0].upper()}{tip[1:]}"
        return self.but(f"{self} Or {tip}.", short=short)

    def line(self, *, named: bool) -> str:
        """Return *short*, or the text without it. *named* says that the name of an object comes before the text."""
        return self.short or f"{NAME} " * named + one_line(self).removesuffix(".")

    @property
    def helps(self) -> str:
        """The advice as one text."""
        return self.advice if isinstance(self.advice, str) else " ".join(self.advice)


def flaw_of(text: str, kind: str = "layout") -> Flaw:
    """Return *text* itself if it is a `Flaw`, or a `Flaw` of the *kind* with that text."""
    return text if isinstance(text, Flaw) else Flaw(text, kind=kind)


class Warned(NamedTuple):
    """A warning: the call that it is about, and what is wrong."""

    source: Source
    text: str
    #: The object that `text` is about, which comes before it. `merged` leaves a warning without one alone.
    name: str = ""
    #: Whether the object is a Stop.
    stop: bool = False
    #: The container that is too full, or the object that is too large for its place.
    full: Node | None = None
    #: The number of the screen, and the start of each message about it.
    screen: object = None
    start: str = ""
    #: What `text` calls the screen, such as "the screen at main.py:7".
    whole: str = ""
    #: `name` without the tag.
    short: str = ""
    #: The object in a short line, such as "Start" in quotes.
    called: str = ""
    #: The title of the screen.
    title: str = ""

    @property
    def site(self) -> Site:
        """The object as a short line names it."""
        return Site(self.called or self.name, self.source, self.stop)


class Table(NamedTuple):
    """The objects of a message that has a table, in the order of the calls."""

    title: str
    #: Those after the line.
    columns: tuple[str, ...]
    rows: tuple[tuple[Source, tuple[str, ...]], ...]
    advice: tuple[str, ...]

    def places(self, name: Callable[[str], str]) -> list[str]:
        """Return the line of each row. If the rows are from several files, each has the *name* of its file too."""
        several = len({source.file for source, _ in self.rows}) > 1
        return [
            f"{name(source.file)}:{source.line}" if several else str(source.line)
            for source, _ in self.rows
        ]

    def text(self) -> str:
        """Return the table for a font whose characters have the same width."""
        lines = [("line", *self.columns)]
        lines += [
            (place, *cells) for place, (_, cells) in zip(self.places(near), self.rows, strict=True)
        ]
        wide = [max(map(len, column)) for column in zip(*lines, strict=True)]
        rows = [
            "  ".join(["", line[0].rjust(wide[0]), *map(str.ljust, line[1:], wide[1:])]).rstrip()
            for line in lines
        ]
        return "\n".join([self.title, *rows, *(f"  {each}" for each in self.advice)])


class Message(NamedTuple):
    """The message of one or more warnings. `start` names the screen and comes before `text`."""

    source: Source
    start: str
    text: str
    #: Whether `text` has the line of each object.
    has_lines: bool = False
    table: Table | None = None


_NAMED = 8
"""The most objects of one line of code that a warning names, unless more of them are Stops."""
_ALIKE = 3
"""How many objects of a screen share one warning, if they have the same `Flaw` in different lines of code.

Below that, each has its own, because that one says more about the object.
"""


def merged(warned: Iterable[Warned]) -> list[tuple[Source, str]]:
    """Return the place and the whole message of each of `warning_messages`."""
    return [(each.source, f"{each.start}{each.text}") for each in warning_messages(warned)]


def warning_messages(warned: Iterable[Warned]) -> list[Message]:
    """Return the messages for the warnings *warned*.

    Two objects or more with a `Flaw.row` of the same table share one message, also on several screens. Warnings about
    one line of code become one if they say the same. It names each object. So do those of a screen that have the same
    `Flaw.what`. That one names the line of each object too.
    """
    warned = list(warned)
    count = Counter(_table_key(each) for each in warned)
    found: dict[object, list[Warned]] = {}
    for number, each in enumerate(warned):
        key = _table_key(each)
        if key is None or count[key] < 2:
            text = each.text.replace(each.whole, "the screen") if each.whole else each.text
            key = (each.source.file, each.source.line, text) if each.name else number
        found.setdefault(key, []).append(each)
    alike: dict[object, list[Warned]] = {}
    for key, (first, *others) in found.items():
        if key not in count and flaw_of(first.text).what and first.name and not others:
            alike.setdefault(_kind_of(first), []).append(first)
    result = []
    for key, same in found.items():
        first = same[0]
        if key in count:
            table = _table_of(same)
            result.append(Message(first.source, "", table.text(), True, table))
            continue
        group = alike.get(_kind_of(first), [])
        if len(group) >= _ALIKE and any(each is first for each in group):
            if first is group[0]:
                result.append(Message(first.source, first.start, _of_several(group), True))
            continue
        text = f"{first.name}{first.source.notes} {first.text}" if first.name else first.text
        result.append(Message(first.source, first.start, text + _all_named(same)))
    return result


def _table_key(warned: Warned) -> object:
    """Return what the objects of one table have in common, or None for an object without a `Flaw.row`."""
    row = flaw_of(warned.text).row
    return (row.title, row.columns) if row and warned.name else None


def _table_of(group: Sequence[Warned]) -> Table:
    """Return the table for the objects of *group*, which have the same `_table_key`."""
    several = len({each.screen for each in group}) > 1
    labels = [each.called.removeprefix('"').removesuffix('"') for each in group]
    keys = [
        (each.source.file, each.source.line, each.screen, label)
        for each, label in zip(group, labels, strict=True)
    ]
    count = Counter(keys)
    # One caller of all the objects does not tell them apart.
    one_caller = len({each.source.caller for each in group}) == 1
    rows, advice = [], dict[str, None]()
    for each, label, key in zip(group, labels, keys, strict=True):
        flaw = flaw_of(each.text)
        assert flaw.row is not None
        caller = "" if one_caller else _caller(each.source)
        # The number of the call is only for two objects of a loop that have the same name.
        call = each.source.said(caller=False) if count[key] > 1 else ""
        notes = ", ".join(filter(None, (caller, call)))
        name = f"{label} ({notes})" if notes else label
        screen = [f"{shown(each.screen)} {cut(each.title)}".strip()] if several else []
        rows.append((each.source, (*screen, name, *flaw.row.cells)))
        advice |= dict.fromkeys(flaw.row.advice or flaw.advice)
    row = flaw_of(group[0].text).row
    assert row is not None
    columns = (*["screen"] * several, "object", *row.columns)
    return Table(row.title.format(len(group)), columns, tuple(rows), tuple(advice))


def _kind_of(warned: Warned) -> object:
    flaw = flaw_of(warned.text)
    return warned.start, warned.source.file, flaw.what, flaw.helps


def _of_several(group: Sequence[Warned]) -> str:
    """Return the message for the objects of *group*, which have the same `Flaw`. It has the line of each one."""
    # One caller of all the objects does not tell them apart.
    one_caller = len({each.source.caller for each in group}) == 1
    names = []
    for each in group:
        note = each.source.said(caller=not one_caller)
        detail = one_line(flaw_of(each.text).detail)
        said = [detail, beside(each.source, group[0].source.file), *([note] if note else [])]
        # An object without a text has its tag in its name, and the detail can be that tag.
        name = each.short.removesuffix(f" ({detail})")
        names.append(f"{name} ({', '.join(said)})")
    flaw = flaw_of(group[0].text)
    note = next(filter(None, (flaw_of(each.text).note for each in group)), "")
    return f"{len(group)} {flaw.what}: {word_list(names)}. {flaw.helps}{note}"


def _all_named(same: Sequence[Warned]) -> str:
    """Return a sentence that names the objects of the warnings *same*, or "" if there is only one."""
    several = len({each.screen for each in same}) > 1
    count = Counter((each.screen, each.name) for each in same)
    stops: dict[str, bool] = {}
    for each in same:
        # The notes tell two objects with the same name apart.
        name = each.name + each.source.notes * (count[each.screen, each.name] > 1)
        name = f"{name} on screen {shown(each.screen)}" if several else name
        stops[name] = each.stop or stops.get(name, False)
    if len(stops) == 1:
        return ""
    # A list that is too long must not leave out a Stop.
    kept = sorted(stops, key=lambda name: not stops[name])[: max(_NAMED, sum(stops.values()))]
    names = [name for name in stops if name in kept]
    if more := len(stops) - len(names):
        names.append(f"{more} more")
    return f" The same line of code does this {len(stops)} times: {word_list(names)}."


# The short lines.


def near(file: str) -> str:
    """Return the path *file* from the current folder if it is below it, or *file* itself."""
    try:
        return str(Path(file).relative_to(Path.cwd()))
    except (OSError, ValueError):
        return file


def beside(source: Source, file: str | None) -> str:
    """Return the line of *source* for a text about *file*, such as "line 12", or "tile.py:5" for another file."""
    name = "line " if source.file == file else f"{Path(source.file).name}:"
    return f"{name}{source.line}"


def _caller(source: Source) -> str:
    """Return the line that called the function of the user with the line *source*, or "" if there is none."""
    return f"called from {beside(source.caller, source.file)}" if source.caller else ""


def _listed(sites: Iterable[Site], source: Source) -> str:
    """Return the names of *sites* for a short line at *source*, each with its line if that is another one.

    Several objects with one name and one line, such as those of a loop, come once with their number. A list that is
    too long leaves out some of the objects and says how many, but it never leaves out a Stop.
    """
    named: dict[tuple[str, str], list[Site]] = {}
    for each in dict.fromkeys(sites):
        known = each.source != NOWHERE and each.source.place[:2] != source.place[:2]
        place = beside(each.source, source.file) if known else ""
        named.setdefault((each.name, place), []).append(each)
    names, left = [], 0
    for number, ((name, place), same) in enumerate(named.items()):
        if number >= LISTED and not any(each.stop for each in same):
            left += len(same)
            continue
        notes = [*filter(None, [place]), *([f"{len(same)} of them"] if len(same) > 1 else [])]
        names.append(name + f" ({', '.join(notes)})" * bool(notes))
    return word_list([*names, *([f"{left} more"] if left else [])]) if names else ""


class _Line(NamedTuple):
    """What a short line says about its objects."""

    kind: str
    file: str
    line: int
    #: The text, with `NAME` where the object is named.
    short: str
    #: The `_caller`.
    caller: str


class _About(NamedTuple):
    """One of the warnings that share a short line, and the object that the line is about."""

    warned: Warned
    flaw: Flaw
    site: Site

    @property
    def names_stop(self) -> bool:
        return self.flaw.kind == "stop" or any(each.stop for each in (self.site, *self.flaw.others))

    @property
    def about(self) -> object:
        """What tells the warning apart from another one with the same short line."""
        warned = self.warned
        # Without a name, the text names the object itself.
        sites = self.site, *self.flaw.others
        return warned.screen, sites, warned.source, warned.name or str(self.flaw)


def _short_lines(warned: Iterable[Warned], call: Source) -> dict[_Line, list[_About]]:
    """Return the warnings of each short line, in the order of the lines.

    A warning about an object that no call added gets the place *call*. That line does not lead to the object, so each
    of these objects has a short line of its own.
    """
    found: dict[_Line, list[_About]] = {}
    files: dict[str, int] = {}
    for each in warned:
        whole = flaw_of(each.text)
        for flaw in whole.parts or (whole,):
            site = flaw.place or each.site
            source = next((s for s in (site.source, each.source) if s != NOWHERE), call)
            short = flaw.line(named=bool(each.name)).replace(OTHERS, _listed(flaw.others, source))
            # Two objects of a loop would share a line that names only one of them.
            if site.name and (site.source == NOWHERE or flaw.kind in _NEVER_CUT):
                short = short.replace(NAME, site.name)
            files.setdefault(source.file, len(files))
            line = _Line(flaw.kind, source.file, source.line, short, _caller(source))
            found.setdefault(line, []).append(_About(each, flaw, site))
    order = sorted(
        found, key=lambda line: (KINDS.index(line.kind), files[line.file], line.line, line.caller)
    )
    return {line: found[line] for line in order}


def _shown_line(line: _Line, about: Sequence[_About], wide: int, *, one_caller: bool) -> str:
    """Return the text of *line*. *wide* is the length of the longest kind.

    *one_caller* says that all lines have the same caller. Then it tells nothing apart, and the line leaves it out.
    """
    # If the line names only one of several objects, that is a Stop.
    first = next((each.site for each in about if each.site.stop), about[0].site)
    text = line.short.replace(NAME, first.name)
    if more := len({each.about for each in about}) - 1:
        text += f" ({more} more like it)"
    if line.caller and not one_caller:
        text += f" ({line.caller})"
    return f"{near(line.file)}:{line.line}: {line.kind:<{wide}}  {text}"


def _advice(kind: str, flaws: Iterable[Flaw], left: int, wide: int) -> list[str]:
    """Return the lines with the advice of *flaws*, which are of one *kind*. *left* is the number of hidden lines."""
    joined, others = dict[str, None](), dict[str, None]()
    if left:
        joined[f"{left} more like these."] = None
    for flaw in flaws:
        if isinstance(flaw.advice, tuple):
            joined |= dict.fromkeys(flaw.advice)
        else:
            others[flaw.advice] = None
    result = []
    for each in filter(None, (" ".join(joined), *others)):
        start = f"{'' if result else kind:<{wide}}  "
        indent = " " * len(start)
        result.append(
            fill(
                each,
                _WIDTH,
                initial_indent=start,
                subsequent_indent=indent,
                break_long_words=False,
                break_on_hyphens=False,
            )
        )
    return result


def short_text(warned: Iterable[Warned], ends: tuple[str, str], call: Source = NOWHERE) -> str:
    """Return the text of the `LayoutWarning` for *warned*.

    One of *ends* follows the number of the warnings: the first for one warning, and the second for several. *call* is
    the place of a warning that is about no call.
    """
    lines = _short_lines(warned, call)
    kinds = list(dict.fromkeys(line.kind for line in lines))
    wide = max(map(len, kinds))
    one_caller = len(lines) > 1 and len({line.caller for line in lines}) == 1
    text, advice = ["Please check these lines:"], []
    for kind in kinds:
        own = [line for line in lines if line.kind == kind]
        # A list that is too long must not leave out a Stop.
        stops = [line for line in own if any(each.names_stop for each in lines[line])]
        others = [line for line in own if line not in stops]
        most = len(own) if kind in _NEVER_CUT else _MOST
        shown_ones = {*stops, *others[: max(0, most - len(stops))]}
        kept = [line for line in own if line in shown_ones]
        text += [_shown_line(line, lines[line], wide, one_caller=one_caller) for line in kept]
        flaws = (each.flaw for line in kept for each in lines[line])
        advice += _advice(kind, flaws, len(own) - len(kept), wide)
    one = len(lines) == 1
    count = f"Found {'1 warning' if one else f'{len(lines)} warnings'}. {ends[not one]}"
    return "\n\n".join(filter(None, ["\n".join(text), "\n".join(advice), count]))


class LayoutWarning(UserWarning):
    """Issued for the things that do not fit, are hard to use, have no effect or get another frame.

    pycmore builds the panel all the same. To get an error instead, call
    ``warnings.simplefilter("error", LayoutWarning)``.

    A `panel` block issues one for everything that it found, and so do `write_ea9` and `write_micro`. Its text has a
    short line for each place, and it says once what helps. The attribute `texts` has the whole text of each warning.
    """

    def __init__(self, text: str = "", found: Iterable[tuple[Source, str]] = ()) -> None:
        super().__init__(text)
        self._found = tuple(found)
        self.texts = tuple(each for _, each in self._found) or (text,)


def issue_at(
    warning: LayoutWarning,
    source: Source,
    function: str,
    module: str | None = None,
    registry: dict[Any, Any] | None = None,
) -> None:
    """Issue *warning* for the call of *function* at *source*."""
    # After a warning, Python prints the line of code if it finds the file. With the call before the name of the
    # file, it finds none.
    place = f"{function}() at {near(source.file)}"
    module = module or source.file.removesuffix(".py")
    warnings.warn_explicit(
        warning, LayoutWarning, place, source.line, module=module, registry=registry
    )


def issue(warned: Iterable[Warned], function: str, *, depth: int) -> None:
    """Issue one `LayoutWarning` for *warned*, what *function* found, if there is anything.

    It names the line that called *function*. *depth* is 1 if *function* calls this, and 2 with a function between.
    """
    if not (warned := list(warned)):
        return
    frame = sys._getframe(depth + 1)
    source = Source(frame.f_code.co_filename, frame.f_lineno)
    # What is about no call has the line that called *function*.
    placed = [each if each.source != NOWHERE else each._replace(source=source) for each in warned]
    ends = f"It does not stop {function}.", f"None of them stops {function}."
    issue_at(
        LayoutWarning(short_text(warned, ends, source), merged(placed)),
        source,
        function,
        frame.f_globals.get("__name__"),
        frame.f_globals.setdefault("__warningregistry__", {}),
    )
