"""Write the code that makes the PLCs and the tags of an old project, for `pycmore.ea9._script`.

`tag_code` gives each tag a line with `Device.tag` or `Tag`. A tag for which such a line makes another row, or none,
comes from the old project. A line leaves out what `as_stored` takes from the project of ``workspace=``.
"""

from __future__ import annotations

import builtins
import re
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, fields, replace
from itertools import product
from keyword import iskeyword, issoftkeyword
from textwrap import indent
from typing import Any

from .._addresses import address_cells
from ..tags import (
    CLICK_KINDS,
    FIRST_DEVICE,
    KINDS,
    Device,
    Tag,
    TagDataType,
    as_stored,
    same_row,
)
from ._code import WIDTH, call, code, comment, named

MOST_LINES = 12
"""The most tags of one PLC, or internal tags of one type, that get a line each. More of them share a table."""


@dataclass(frozen=True)
class TagCode:
    """The code that makes the variable `tags`, and what the top of the script says about it."""

    text: str
    #: The tags that `text` makes, by name.
    tags: Mapping[str, Tag]
    #: How many tags of the old project `text` leaves out.
    others: int


def tag_code(
    tags: Mapping[str, Tag], used: Collection[str], source: str, taken: Iterable[str]
) -> TagCode:
    """Return the code for the *used* ones of *tags*.

    *source* is the code that reads the tags of the old project. *taken* are the names that the script uses already.
    """
    need = {name: tag for name, tag in tags.items() if name in used}
    made: dict[str, _Made] = {}
    missing = False
    for name, tag in need.items():
        try:
            if (line := _made(tag)) is not None:
                made[name] = line
        except ImportError:
            missing = True
    copied = [name for name in need if name not in made]
    why = "pycmore copies these tags from the old project, because Device cannot make them."
    if missing:
        why = (
            "pycmore copies these tags from the old project. To get a line for each tag of a CLICK, install "
            "pycmore[click] and run pycmore write-script again."
        )
    if copied and all(tags[name].is_internal for name in made):
        return TagCode(f"{comment(why)}\ntags = {source}", tags, 0)

    # `tag` and `address` are the variables of the loops over a table.
    taken = {*taken, "tags", "old", "tag", "address"}
    devices = [*dict.fromkeys(tag.device for tag in need.values() if tag.tag_name in made)]
    plcs = {plc: _variable(plc, devices, taken) for plc in devices if plc is not None}
    before, items = [], []
    if plcs:
        said = "The last line names your project with workspace=. An import keeps the address that each PLC has there."
        before.append(comment(said))
    before += [f"{name} = {_device(plc)}" for plc, name in plcs.items()]
    for plc, name in plcs.items():
        lines = [made[n] for n, tag in need.items() if n in made and tag.device == plc]
        table = [line for line in lines if line.plain]
        if len(table) > MOST_LINES:
            title = "addresses" if len(plcs) == 1 else f"{name}_addresses"
            variable = _free(title, taken)
            before.append(_addresses(variable, [line.tag for line in table]))
            items.append(f"*({name}.tag(tag, address) for tag, address in {variable}.items()),")
            lines = [line for line in lines if not line.plain]
        items += [f"{line.code(name)}," for line in lines]
    internal = [made[n] for n, tag in need.items() if n in made and tag.is_internal]
    for data_type in dict.fromkeys(line.tag.data_type for line in internal):
        lines = [line for line in internal if line.tag.data_type == data_type]
        table = [line for line in lines if line.plain]
        if len(table) > MOST_LINES:
            variable = _free(f"{str(data_type).lower()}_tags", taken)
            names = _filled([f"{code(line.tag.tag_name)}," for line in table])
            before.append(f"{variable} = [\n{names}\n]")
            items.append(f"*(Tag(tag, {code(str(data_type))}) for tag in {variable}),")
            lines = [line for line in lines if not line.plain]
        items += [f"{line.code('')}," for line in lines]
    if copied:
        before += [comment(why), f"old = {source}"]
        if len(copied) > MOST_LINES:
            variable = _free("old_tags", taken)
            names = _filled([f"{code(name)}," for name in copied])
            before.append(f"{variable} = [\n{names}\n]")
            items.append(f"*(old[tag] for tag in {variable}),")
        else:
            items += [f"old[{code(name)}]," for name in copied]
    listed = f"[\n{indent(chr(10).join(items), '    ')}\n]" if items else "[]"
    text = "\n".join([*before, f"tags = {listed}"])
    return TagCode(text, need, len(tags) - len(need))


@dataclass(frozen=True)
class _Made:
    """A tag that a line of the script can make."""

    tag: Tag
    #: The arguments after the name.
    arguments: tuple[str, ...]
    #: The other fields. `Device.tag` has no argument for them, so `replace` sets them.
    others: Mapping[str, Any]

    @property
    def plain(self) -> bool:
        """Whether the name and the address, or the name and the type of an internal tag, are enough."""
        return len(self.arguments) == 1 and not self.others

    def code(self, plc: str) -> str:
        """Return the call. *plc* is the variable of the PLC."""
        arguments = [code(self.tag.tag_name), *self.arguments]
        if self.tag.is_internal:
            return call("Tag", [*arguments, *named(self.others)])
        made = call(f"{plc}.tag", arguments)
        return call("replace", [made, *named(self.others)]) if self.others else made


def _made(tag: Tag) -> _Made | None:
    """Return the line for *tag*, or None if there is none that gives the same row.

    Raises:
        ImportError: pyclickplc is not installed.
    """
    data_type = str(tag.data_type)
    if (plc := tag.device) is None:
        tries = [(Tag(tag.tag_name, data_type), (code(data_type),))]
    elif plc.kind not in KINDS:
        return None
    else:
        counts: list[dict[str, int]] = [{}]
        if tag.data_type == TagDataType.ASCII_STRING:
            counts.append({"data_count": tag.data_count})
            if plc.kind not in CLICK_KINDS:
                # The address of a string in a Productivity or a Do-more does not say how long it is.
                counts.reverse()
        tries = []
        for count, more in product(counts, ((), (data_type,))):
            try:
                new = plc.tag(tag.tag_name, tag.address, *more, **count)
            except ValueError:
                continue
            tries.append((new, (*map(code, (tag.address, *more)), *named(count))))
    found = []
    for new, arguments in tries:
        new = as_stored(new, tag)
        names = [f.name for f in fields(Tag) if f.name not in ("tag_name", "data_type", "address")]
        others = {n: getattr(tag, n) for n in names if getattr(tag, n) != getattr(new, n)}
        if same_row(replace(new, **others), tag):
            found.append(_Made(tag, arguments, others))
    # A line without `replace` is the shorter one.
    return min(found, key=lambda made: bool(made.others), default=None)


def _device(plc: Device) -> str:
    """Return the call for *plc*, without the name `DEV001`, which is the default."""
    return (
        repr(plc).replace(f", {code(FIRST_DEVICE)}", "", 1)
        if plc.name == FIRST_DEVICE
        else repr(plc)
    )


def _variable(plc: Device, plcs: Collection[Device | None], taken: set[str]) -> str:
    """Return the variable for *plc*, and add it to *taken*."""
    if len([each for each in plcs if each is not None]) == 1:
        return _free("plc", taken)
    name = re.sub(r"\W", "_", plc.name.lower())
    if not name.isidentifier():
        name = f"plc_{name}"
    if name in taken or iskeyword(name) or issoftkeyword(name) or hasattr(builtins, name):
        name = f"{name}_plc"
    return _free(name, taken)


def _free(name: str, taken: set[str]) -> str:
    """Return *name*, with a number if *taken* has it, and add it to *taken*."""
    found, number = name, 2
    while found in taken:
        found, number = f"{name}_{number}", number + 1
    taken.add(found)
    return found


def _addresses(variable: str, tags: Iterable[Tag]) -> str:
    """Return a dict with the address of each tag. Each memory type starts on a new line."""
    banks: dict[str, list[str]] = {}
    for tag in tags:
        entry = f"{code(tag.tag_name)}: {code(tag.address)},"
        banks.setdefault(address_cells(tag).memory, []).append(entry)
    rows = map(_filled, banks.values())
    return "\n".join([f"{variable} = {{", *rows, "}"])


def _filled(items: Iterable[str], start: int = 4) -> str:
    """Return *items* in lines of `WIDTH` that begin with *start* spaces."""
    lines = [""]
    for item in items:
        if lines[-1] and start + len(f"{lines[-1]} {item}") > WIDTH:
            lines.append("")
        lines[-1] = f"{lines[-1]} {item}".strip(" ")
    return indent("\n".join(lines), " " * start)
