"""Change a `Decimal`, the number that the operator reads, into the number in the tag.

If a tag holds whole numbers, C-more only puts a point into them, so ``Decimal("50.5")`` is 505. Only `number_in` moves
the point. `with_numbers_in_tags` finds the numbers in the arguments of a call, so no type does it.
`pycmore.ea9._tag_numbers` then compares the digits after the point with those of the objects that show the tag.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Any, NamedTuple

from ..tags import Tag, TagDataType
from ._schema import WHOLE_NUMBERS
from ._values import cut, shown

_MOST_PLACES = 10
"""The most digits after the point of a `Decimal`. ``Decimal(50.1)`` has 47, because a float is not exactly 50.1."""
_EXAMPLE = 'such as Decimal("50.5")'
_NUMBER = re.compile(r"-?[0-9]+\.[0-9]+")
"""A text that says a number with a point. Another text can be meant as a text, or as the name of a tag."""
PLACES: Mapping[str, tuple[str, ...]] = {
    "limits": ("range.minimum", "range.maximum"),
    "step": ("add_amount", "subtract_amount"),
    "values": ("numbers",),
    "recipes": ("recipes",),
    "visible": ("visibility.value",),
}
"""The arguments with numbers in a tag, and the paths of the fields that they set.

A pair has a path for each of its numbers. For a type with ``decimals=``, `limits` has the numbers that the operator
reads.
"""


class Meant(NamedTuple):
    """A `Decimal` in a call, and the number that the tag has for it."""

    argument: str
    tag: str
    value: Decimal
    number: float
    paths: tuple[str, ...]
    """The fields of the object with the number, as `StyledObject.tag_numbers` yields them."""
    where: str = ""
    """The recipe that has it, as in " in 'Rye'"."""

    @property
    def code(self) -> str:
        """The code that somebody wrote."""
        return code_of(self.value)

    @property
    def places(self) -> int:
        """The number of digits after the point."""
        return places_of(self.value)


@dataclass
class Numbers:
    """What `with_numbers_in_tags` found."""

    meant: list[Meant] = field(default_factory=list)
    given: dict[str, Any] = field(default_factory=dict)
    """Each argument that changed, as the caller passed it. A message about the argument has this value."""
    problems: list[str] = field(default_factory=list)


def places_of(value: Decimal) -> int:
    """Return the number of digits after the point that somebody wrote."""
    exponent = value.as_tuple().exponent
    return max(0, -exponent) if isinstance(exponent, int) else 0


def code_of(value: Decimal | float | str) -> str:
    """Return the code for *value* as a `Decimal`."""
    return f'Decimal("{Decimal(str(value)):f}")'


def number_in(value: Any, tag: Tag | None) -> tuple[Any, str | None]:
    """Return the number that *tag* has for *value*, and why there is none, or None.

    A `Decimal` changes. Another value stays as it is. If it has a point and the tag holds whole numbers, the problem
    names `Decimal`. With a problem, the number is one that causes no other problem. A Discrete tag is only on or off, so
    a point never moves there.
    """
    discrete = tag is not None and tag.data_type == TagDataType.DISCRETE
    whole = tag is not None and tag.data_type in WHOLE_NUMBERS and not discrete
    if not isinstance(value, Decimal):
        is_text = isinstance(value, str) and _NUMBER.fullmatch(value) is not None
        if not whole or not (is_text or isinstance(value, float) and value % 1):
            return value, None
        assert tag is not None
        if not math.isfinite(float(value)):
            return value, None
        low, high = WHOLE_NUMBERS[tag.data_type]
        advice = f"The tag is of the type {tag.data_type}, which holds whole numbers, {low} to {high}. Pass a whole number"
        advice += ", without quotes" * is_text
        few = places_of(Decimal(str(value))) <= _MOST_PLACES
        read = code_of(value) if few else _EXAMPLE
        return _near(value, tag), f"{advice}. Or pass what the operator reads, {read}."
    if not value.is_finite():
        return 1, "Pass a finite number."
    if places_of(value) > _MOST_PLACES:
        short = Decimal(str(float(value)))
        few = short.is_finite() and places_of(short) <= _MOST_PLACES
        return _near(value, tag), (
            f"It has {places_of(value)} digits after the point. Write the number in quotes, with only the digits that "
            f"the operator reads, {f'such as {code_of(short)}' if few else _EXAMPLE}."
        )
    if tag is None:
        return _near(value, tag), (
            "pycmore does not know the type of that tag, so it cannot tell which number the tag has. Pass the tag to "
            "panel(tags=...)."
        )
    if whole:
        sign, digits, exponent = value.as_tuple()
        assert isinstance(exponent, int)  # The value is finite.
        number = int("".join(map(str, digits))) * 10 ** max(0, exponent)
        return -number if sign else number, None
    if tag.data_type != TagDataType.FLOATING_PT_32 and not discrete:
        return _near(value, tag), f"The tag is of the type {tag.data_type}, which holds no number."
    return _plain(value), None


def _near(value: Any, tag: Tag | None) -> int:
    """Return a number that *tag* can have, for a call that has a problem already, so that it gets no other one."""
    number = float(value)
    low, high = WHOLE_NUMBERS.get(tag.data_type if tag else "", (-math.inf, math.inf))
    return int(min(max(number, low), high)) or 1 if math.isfinite(number) else 1


def _plain(value: Decimal) -> float:
    return int(value) if value == value.to_integral_value() else float(value)


def with_numbers_in_tags(
    options: dict[str, Any], known: Mapping[str, Tag], *, listed: bool, reads: bool
) -> tuple[dict[str, Any], Numbers]:
    """Return *options*, the arguments of a call, with the numbers that their tags have, and what this changed.

    *known* has the tags of the panel. If it is *listed*, another check reports a name that is not there. With *reads*,
    the operator reads the `limits` of the object, so they stay the same numbers.
    """
    found = Numbers()
    changed = dict(options)
    several = options.get("tags")
    owners = [options["tag"]] if options.get("tag") is not None else _items(several)
    for argument, paths in PLACES.items():
        value = options.get(argument)
        if value is None:
            continue
        if reads and argument != "visible":
            changed[argument] = _each(
                value, lambda each, _: _plain(each) if _is_finite(each) else each
            )
            continue

        if argument == "limits" and options.get("decimals") and not _has_decimal(value):
            continue  # A trend says which limits its tags need for these decimals.

        def number(each: Any, tags: Sequence[Any], paths: tuple[str, ...], where: str, argument: str = argument) -> Any:  # fmt: skip
            return _of_all(each, tags, argument, paths, where, known, listed, found)

        changed[argument] = _converted(value, owners, number, paths)
    found.given |= {
        name: options[name] for name in PLACES if changed.get(name) is not options.get(name)
    }
    found.problems[:] = dict.fromkeys(found.problems)
    return changed, found


def _items(tags: object) -> Sequence[Any]:
    return tuple(tags) if isinstance(tags, Mapping | list | tuple) else ()


def _is_finite(value: object) -> bool:
    return isinstance(value, Decimal) and value.is_finite()


def _has_decimal(value: object) -> bool:
    return any(isinstance(each, Decimal) for each in (_items(value) or (value,)))


def _converted(
    value: Any,
    tags: Sequence[Any],
    number: Callable[[Any, Sequence[Any], tuple[str, ...], str], Any],
    paths: tuple[str, ...],
    where: str = "",
) -> Any:
    """Return *value* with what *number* returns for each number in it.

    A key of a mapping is the tag of its number, and a comparison of `when` names its own tag. The other numbers are
    those of *tags*. *paths* are those of `PLACES`. *where* names the recipe of the mapping.
    """
    if isinstance(value, Mapping):
        items = {}
        for key, item in value.items():
            if isinstance(item, Mapping):  # A recipe.
                name = repr(str(key))  # The key can be a `StrEnum`.
                row = tuple(f"{path}[{name}]" for path in paths)
                items[key] = _converted(item, (), number, row, f" in {name}")
            else:
                items[key] = _converted(item, (key,), number, paths, where)
        return _same_or(items, value)
    if hasattr(value, "comparison"):
        compared = number(value.value, (value.tag,), paths, where)
        return value if compared is value.value else replace(value, value=compared)
    return _each(value, lambda each, n: number(each, tags, paths[n], where))


def _each(value: Any, change: Callable[[Any, slice], Any]) -> Any:
    """Return *value*, or each item of the pair *value*, after *change*. That also gets the paths of `PLACES` to use."""
    if isinstance(value, list | tuple):
        items = [change(each, slice(n, n + 1)) for n, each in enumerate(value)]
        return _same_or(items if isinstance(value, list) else tuple(items), value)
    return change(value, slice(None))


def _same_or(new: Any, old: Any) -> Any:
    """Return *old* if nothing in it changed, so that a call without a `Decimal` gets what the user passed."""
    pairs = (
        zip(new.values(), old.values(), strict=True)
        if isinstance(old, Mapping)
        else zip(new, old, strict=True)
    )
    return old if all(one is two for one, two in pairs) else new


def _of_all(
    value: Any,
    tags: Sequence[Any],
    argument: str,
    paths: tuple[str, ...],
    where: str,
    known: Mapping[str, Tag],
    listed: bool,
    found: Numbers,
) -> Any:
    """Return the number that each of *tags* has for *value*, and add to *found* what it is or what is wrong.

    One tag that holds *value* is enough for a number that is not a `Decimal`: a trend can have lines of both kinds.
    """
    if not isinstance(value, Decimal | float | str):
        return value
    numbers: dict[str, Any] = {}
    problems: list[str] = []
    for each in tags:
        tag = each if isinstance(each, Tag) else known.get(each) if isinstance(each, str) else None
        name = tag.tag_name if tag else each
        is_text = tag is not None and tag.data_type == TagDataType.ASCII_STRING
        if not isinstance(name, str) or is_text or (tag is None and listed):
            continue  # Another check reports the tag.
        number, problem = number_in(value, tag)
        if problem:
            code = code_of(value) if isinstance(value, Decimal) and value.is_finite() else value
            code = cut(
                code if isinstance(code, str) and code.startswith("Decimal") else shown(code)
            )
            problems.append(f"{argument} has {code} for {name!r}{where}. {problem}")
        elif isinstance(value, Decimal):
            found.meant.append(Meant(argument, name, value, number, paths, where))
        numbers[name] = number
    if not isinstance(value, Decimal) and len(problems) < len(numbers):
        return value
    found.problems += problems
    if not isinstance(value, Decimal) and not numbers:
        return value
    if len(set(numbers.values())) > 1:
        found.problems.append(
            f"{argument} has {code_of(value)}, and that is not the same number in each tag: "
            f"{', '.join(f'{number} in {name!r}' for name, number in numbers.items())}. Tags that hold whole numbers "
            "and tags of the type Floating_PT_32 need an object each."
        )
    return next(iter(numbers.values())) if numbers else _near(value, None)
