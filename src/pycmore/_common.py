"""Constants and checks that more than one format uses."""

from __future__ import annotations

import codecs
import re
from collections.abc import Callable, Hashable, Iterable, Mapping, Sequence
from enum import StrEnum
from typing import Any, TypeVar

from .colors import Color
from .ea9._palette import PALETTE

LANGUAGE_COUNT = 9
"""The number of languages that C-more holds for each text."""

#: The bytes at the start of a file that an editor saved in UTF-8 or UTF-16 with a byte-order
#: mark.
BYTE_ORDER_MARKS = (codecs.BOM_UTF8, codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)

#: The first cell of the row under the header in the Event Manager, Message Database and
#: Language Edit files.
MARKER = "_DO NOT MODIFY THIS ROW_"

#: The width that C-more fills the marker row's text cells to with asterisks.
FILL_WIDTH = 256
FILL = "*" * FILL_WIDTH

#: The colors that C-more gives a new message and a new alarm: black text on grey.
BLACK = Color.from_cmore(-16777216)
GREY = Color.from_cmore(-3750970)

C = TypeVar("C")
R = TypeVar("R")
K = TypeVar("K", bound=Hashable)

# The key of an item that came from an iterable, not from a mapping.
_NO_KEY = object()


def texts(value: object, owner: str) -> tuple[str, ...]:
    """Return *value* as a tuple of `LANGUAGE_COUNT` strings, padded with "" at the end.

    *owner* names the record in the error messages.

    Raises:
        TypeError: *value* is a single string, is not a sequence, or holds something other
            than a string.
        ValueError: *value* holds more than `LANGUAGE_COUNT` texts.
    """
    if isinstance(value, str) or not isinstance(value, Sequence):
        raise TypeError(f"{owner} has texts {value!r}. Pass a sequence of up to nine strings.")
    result = tuple(value)
    if len(result) > LANGUAGE_COUNT:
        raise ValueError(
            f"{owner} has {len(result)} texts. C-more holds {LANGUAGE_COUNT} languages."
        )
    for number, text in enumerate(result, 1):
        if not isinstance(text, str):
            raise TypeError(f"{owner}, language {number} is {text!r}. Pass a string.")
    return result + ("",) * (LANGUAGE_COUNT - len(result))


#: The end of each limit error. It tells the caller how to write the value anyway.
OPT_OUT = "Pass check_limits=False to write it anyway."

#: A complete embedded value in a message or Language Edit text.
_EMBEDDED = re.compile(r"<!<.*?!>", re.DOTALL)


def without_embedded(text: str) -> str:
    """Return *text* without its complete embedded values (`<!<` to `!>`).

    C-more counts the text after it expands an embedded value, so nobody can know the full length. An unclosed
    `<!<` is plain text and stays.
    """
    return _EMBEDDED.sub("", text)


def check_length(owner: str, name: str, text: str, limit: int, *, markup: bool = False) -> None:
    """Raise `ValueError` if *text* has more than *limit* characters.

    The message names *owner*, the field *name*, the length of *text* and *limit*.

    If *markup* is true, the count is that of `without_embedded`.
    """
    counted = without_embedded(text) if markup else text
    if len(counted) > limit:
        where = " outside its embedded values" if counted != text else ""
        raise ValueError(
            f"{owner}: {name} has {len(counted)} characters{where}. C-more refuses more than "
            f"{limit}. " + OPT_OUT
        )


#: A character that Windows refuses in a file name.
NOT_IN_FILE_NAMES = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def screen_file_name(number: int, name: str, suffix: str) -> str:
    """Return the file name of the picture of a screen: ``<number> - <name><suffix>``.

    Each character that Windows refuses in a file name becomes ``_``.
    """
    return f"{number} - {NOT_IN_FILE_NAMES.sub('_', name)}{suffix}"


# The ASCII control characters and halves of surrogate pairs. A tab, a line feed and a carriage
# return are allowed.
_UNWRITABLE = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]")


def character_problem(text: str) -> str | None:
    """Return why *text* cannot be written because of one of its characters, or None."""
    found = _UNWRITABLE.search(text)
    if found is None:
        return None
    code = ord(found[0])
    if code >= 0xD800:
        return f"It has half of a surrogate pair (U+{code:04X}), which is not a character."
    return f"It has a control character (U+{code:04X}). Remove it."


def check_characters(owner: str, cells: Iterable[tuple[str, object]]) -> None:
    """Raise `ValueError` if a text in *cells* has a character that no text of a project may have.

    *cells* has the name of each cell, for the message, and its value.
    """
    for name, value in cells:
        if isinstance(value, str) and (problem := character_problem(value)):
            raise ValueError(f"{owner}: {name} is not valid. {problem}")


def shown(value: object) -> str:
    """Return `repr` of *value*, or words for a number too long for Python to turn into text."""
    try:
        return repr(value)
    except ValueError:
        return "<a number with over 4300 digits>"


def cut(text: str, most: int = 40) -> str:
    """Return *text*, or only its first *most* characters if it would fill an error message."""
    return text if len(text) <= most else text[:most] + "..."


#: No address of a PLC has more characters. Python cannot read a number of more than 4300 digits.
_LONGEST_ADDRESS = 64


def too_long(address: str) -> str | None:
    """Return why *address* is too long for an address of a PLC, or None."""
    if len(address) <= _LONGEST_ADDRESS:
        return None
    return f"the address has {len(address)} characters, and the longest address of a PLC has fewer than {_LONGEST_ADDRESS}"


def check_int(owner: str, name: str, value: object) -> None:
    """Raise `TypeError` if *value* is not an `int`. A `bool` is not one."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{owner}: {name} is {value!r}. Pass an integer.")


def check_bool(owner: str, name: str, value: object) -> None:
    """Raise `TypeError` if *value* is not True or False."""
    if not isinstance(value, bool):
        raise TypeError(f"{owner}: {name} is {value!r}. Pass True or False.")


def check_str(owner: str, name: str, value: object) -> None:
    """Raise `TypeError` if *value* is not a `str`."""
    if not isinstance(value, str):
        raise TypeError(f"{owner}: {name} is {value!r}. Pass a string.")


def check_type(owner: str, name: str, value: object, kind: type) -> None:
    """Raise `TypeError` if *value* is not a *kind*."""
    if not isinstance(value, kind):
        raise TypeError(f"{owner}: {name} is {value!r}. Pass a {kind.__name__}.")


E = TypeVar("E", bound=StrEnum)


def to_enum(owner: str, name: str, value: object, kind: type[E]) -> E:
    """Return the member of *kind* whose text is *value*.

    Raises:
        TypeError: *value* is not a `str`.
        ValueError: No member of *kind* has the text *value*. The message lists the members.
    """
    check_str(owner, name, value)
    try:
        return kind(value)
    except ValueError:
        known = ", ".join(member.value for member in kind)
        raise ValueError(
            f"{owner}: {name} is {shown(value)}. pycmore knows only the values that a C-more file "
            f"has shown: {known}."
        ) from None


def collection(records: C, kind: type, *, expected: str = "") -> C:
    """Return *records*, or raise `TypeError` if it is a single thing, such as one *kind* or a path.

    *expected* says in the error what to pass. Without it, the error names *kind*.
    """
    try:
        # A class with only `__getitem__` is not an `Iterable`, but Python can loop over it.
        iter(records)  # ty: ignore[no-matching-overload]
        single = isinstance(records, str | bytes)
    except TypeError:
        single = True
    if single:
        wanted = expected or f"a list of {kind.__name__} records"
        raise TypeError(f"Expected {wanted}, got {cut(shown(records), 80)}.")
    return records


def unique_records(
    records: Mapping[Any, R] | Iterable[R],
    kind: type[R],
    identity: Callable[[R], K],
    noun: str,
    *,
    expected: str = "",
) -> dict[K, R]:
    """Return *records* keyed by *identity*, in the order given.

    *records* is a mapping or any iterable of *kind* records. A mapping's key must be the
    identity of its record. *noun* names the identity in the error messages, for example
    "number". *expected* says in them what to pass. Without it, they name *kind*.

    Raises:
        TypeError: *records* is a single record, a path or another value that is not a collection. Or an item is
            not a *kind*.
        ValueError: Two records share an identity, or a mapping's key is not its record's
            identity.
    """
    pairs: list[tuple[object, object]]
    records = collection(records, kind, expected=expected)
    if isinstance(records, Mapping):
        pairs = list(records.items())
    else:
        pairs = [(_NO_KEY, record) for record in records]
    result: dict[K, R] = {}
    for given, record in pairs:
        if not isinstance(record, kind):
            article = "an" if kind.__name__[0] in "AEIOU" else "a"
            wanted = expected or f"{article} {kind.__name__}"
            raise TypeError(f"Expected {wanted}, got {cut(shown(record), 80)}.")
        key = identity(record)
        if given is not _NO_KEY and given != key:
            raise ValueError(
                f"The mapping holds {kind.__name__} {key!r} under the key {given!r}. "
                f"Use each record's {noun} as its key."
            )
        if key in result:
            raise ValueError(f"Two {kind.__name__} records have the {noun} {key!r}.")
        result[key] = record
    return result


def has_palette_numbers(colors: Iterable[Color]) -> bool:
    """Return whether *colors*, every color of a file, are numbers of the EA9 palette.

    An export of the EA9 editor has the header and the marker row of C-more 9.03. Only the values of
    the color cells differ. An ARGB number from 0 to 127 is an invisible color, because its alpha is
    0. So a file in which every color is such a number is from the EA9 editor.
    """
    numbers = [color.to_cmore() for color in colors]
    return bool(numbers) and all(0 <= number < len(PALETTE) for number in numbers)


def palette_color(color: Color) -> Color:
    """Return the EA9 palette color whose number is `color.to_cmore()`."""
    return Color(*bytes.fromhex(PALETTE[color.to_cmore()]))


def refuse_palette_numbers(kind: str, colors: Iterable[Color]) -> None:
    """Raise `ValueError` if pycmore would read *colors*, all those of a file, as palette numbers.

    *kind* names the records in the message, such as "messages".
    """
    if has_palette_numbers(colors):
        raise ValueError(
            f"Every color of these {kind} is invisible (alpha 0) and has an ARGB number from 0 to "
            f"{len(PALETTE) - 1}. pycmore would read the numbers as colors of the EA9 palette. Give a "
            f"color the alpha 255. {OPT_OUT}"
        )


def word_list(words: Iterable[str], last: str = " and ") -> str:
    """Return *words* with commas, and with *last* before the last one, such as "a, b and c"."""
    *others, end = words
    return f"{', '.join(others)}{last}{end}" if others else end


def first_five(names: Sequence[str]) -> str:
    """Return the first five of *names* in one text, with "..." if there are more."""
    return ", ".join([*names[:5], "..."] if len(names) > 5 else names)
