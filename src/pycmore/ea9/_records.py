"""Read and write the records of an `.eap9` file, with no meaning.

A text is a size and that many bytes of UTF-16 and a zero byte. The size is one byte, or `ff`
and a 16-bit word. An empty text is the single byte `00`.

A property stream is a list of properties that ends with a zero word. Each property starts with
a 16-bit ID. Bit 15 of the ID marks an array, bits 12 to 14 are the kind of the value and bits
0 to 11 are the key. An array has an index before each value and ends with the index 255. The
array of key 0x731 has 16-bit indexes and ends with 0xFFFF.

All integers are little-endian and unsigned. Sizes and offsets that a record holds are bytes.
"""

from __future__ import annotations

import struct
from collections.abc import Sequence
from dataclasses import dataclass
from enum import IntEnum


class Kind(IntEnum):
    """The kind of a property's value. It sets how many bytes the value has."""

    FLAG = 1  # No bytes. The property is there, and its value is True.
    BYTE = 2
    WORD = 3
    DWORD = 4
    DOUBLE = 5
    TEXT = 6


Value = bool | int | float | str

_ARRAY = 0x8000
_KEY = 0x0FFF
_WIDE_KEY = 0x731  # The one key whose array has 16-bit indexes.
_INTEGERS = {Kind.BYTE: "<B", Kind.WORD: "<H", Kind.DWORD: "<I"}
_LONG = 0xFF  # The first byte of a text whose size is a 16-bit word.
_MAX_TEXT = 0xFFFD  # The largest odd size below 0xFFFF, which no sample shows.


def property_id(key: int, kind: Kind, *, array: bool = False) -> int:
    """Return the 16-bit ID of a property.

    Raises:
        TypeError: *key* is not an integer.
        ValueError: *key* does not fit in 12 bits, or *kind* is not a `Kind`.
    """
    _check_range("The key of a property", key, _KEY)
    return (_ARRAY if array else 0) | Kind(kind) << 12 | key


@dataclass(frozen=True)
class Property:
    """One property of an object, as the file holds it.

    `id` is the whole 16-bit word, such as 0x3065 or 0xB085. `value` is the value, or for an
    array a tuple of (index, value) pairs in the order of the file.
    """

    id: int
    value: Value | tuple[tuple[int, Value], ...]

    def __post_init__(self) -> None:
        _check_range("The ID of a property", self.id, 0xFFFF)
        kind = self.id >> 12 & 7
        if kind not in Kind._value2member_map_:
            raise ValueError(f"Property {self.id:#06x} has the kind {kind}. A kind is 1 to 6.")
        if not self.is_array:
            _check_value(self.id, self.value)
            return
        if not isinstance(self.value, tuple):
            raise TypeError(f"Property {self.id:#06x} is an array. Pass a tuple of pairs.")
        last = _end_index(self.id) - 1
        for pair in self.value:
            if not isinstance(pair, tuple) or len(pair) != 2:
                raise TypeError(f"Property {self.id:#06x}: pass each entry as (index, value).")
            index, value = pair
            _check_range(f"An index of property {self.id:#06x}", index, last)
            _check_value(self.id, value)

    @property
    def key(self) -> int:
        """Bits 0 to 11 of the ID."""
        return self.id & _KEY

    @property
    def kind(self) -> Kind:
        """The kind of each value."""
        return Kind(self.id >> 12 & 7)

    @property
    def is_array(self) -> bool:
        """True if bit 15 of the ID is set."""
        return bool(self.id & _ARRAY)


def _check_range(what: str, value: object, last: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{what} is {value!r}. Pass an integer.")
    if not 0 <= value <= last:
        raise ValueError(f"{what} is {value}. It must be 0 to {last}.")


def _end_index(word: int) -> int:
    """Return the index that ends the array of the property with the ID *word*."""
    return 0xFFFF if word & _KEY == _WIDE_KEY else 0xFF


def _check_value(word: int, value: object) -> None:
    what = f"The value of property {word:#06x}"
    kind = Kind(word >> 12 & 7)
    if kind is Kind.FLAG:
        if not isinstance(value, bool):
            raise TypeError(f"{what} is {value!r}. Pass True.")
        if not value:
            raise ValueError(f"{what} is False. A flag is True, or the property is left out.")
    elif kind in _INTEGERS:
        _check_range(what, value, 256 ** struct.calcsize(_INTEGERS[kind]) - 1)
    elif kind is Kind.DOUBLE:
        if not isinstance(value, float):
            raise TypeError(f"{what} is {value!r}. Pass a float.")
    else:
        if not isinstance(value, str):
            raise TypeError(f"{what} is {value!r}. Pass a string.")
        _encode_text(value)


def _encode_text(text: str) -> bytes:
    """Return *text* with its size before it and a zero byte after it."""
    if not isinstance(text, str):
        raise TypeError(f"Pass a string, not {text!r}.")
    if not text:
        return b"\0"
    raw = text.encode("utf-16-le", "surrogatepass")
    if raw.decode("utf-16-le", "surrogatepass") != text:
        raise ValueError(
            f"The text {text!r} has two surrogates that the file would give back as one character."
        )
    raw += b"\0"
    if len(raw) > _MAX_TEXT:
        raise ValueError(
            f"A text of {len(text)} characters needs {len(raw)} bytes. A record holds at most "
            f"{_MAX_TEXT}."
        )
    if len(raw) < _LONG:
        return bytes([len(raw)]) + raw
    return struct.pack("<BH", _LONG, len(raw)) + raw


class _Cursor:
    """A position in *data* that reads no further than *end*.

    Each method raises `ValueError` with the offset in *data* if the bytes are not there.
    """

    def __init__(self, data: bytes, pos: int = 0, end: int | None = None) -> None:
        self.data = data
        self.pos = pos
        self.end = len(data) if end is None else end

    def error(self, message: str, pos: int | None = None) -> ValueError:
        return ValueError(f"byte {self.pos if pos is None else pos}: {message}")

    def take(self, size: int) -> bytes:
        if size > self.end - self.pos:
            raise self.error(f"{size} bytes are needed, and {self.end - self.pos} are left.")
        result = self.data[self.pos : self.pos + size]
        self.pos += size
        return result

    def number(self, form: str) -> int:
        return struct.unpack(form, self.take(struct.calcsize(form)))[0]

    def text(self) -> str:
        start = self.pos
        size = self.number("<B")
        if not size:
            return ""
        if size == _LONG:
            size = self.number("<H")
        if size > _MAX_TEXT or not size % 2:
            raise self.error(f"a text cannot have the size {size}.", start)
        raw = self.take(size)
        if raw[-1]:
            raise self.error("a text does not end with a zero byte.", self.pos - 1)
        return raw[:-1].decode("utf-16-le", "surrogatepass")


def _value(cursor: _Cursor, kind: Kind) -> Value:
    if kind is Kind.FLAG:
        return True
    if kind is Kind.TEXT:
        return cursor.text()
    if kind is Kind.DOUBLE:
        return struct.unpack("<d", cursor.take(8))[0]
    return cursor.number(_INTEGERS[kind])


def _properties(cursor: _Cursor) -> tuple[Property, ...]:
    """Read properties up to and including the zero word."""
    result = []
    while True:
        start = cursor.pos
        word = cursor.number("<H")
        if not word:
            return tuple(result)
        number = word >> 12 & 7
        if number not in Kind._value2member_map_:
            raise cursor.error(f"property {word:#06x} has the unknown kind {number}.", start)
        kind = Kind(number)
        value: Value | tuple[tuple[int, Value], ...]
        if word & _ARRAY:
            last = _end_index(word)
            form = "<H" if last == 0xFFFF else "<B"
            entries = []
            while (index := cursor.number(form)) != last:
                entries.append((index, _value(cursor, kind)))
            value = tuple(entries)
        else:
            value = _value(cursor, kind)
        result.append(Property(word, value))


def parse_properties(data: bytes) -> tuple[Property, ...]:
    """Return the properties of the stream *data*, which ends with a zero word.

    Raises:
        ValueError: The stream is cut off, has an unknown kind or has bytes after its zero
            word. The message names the byte.
    """
    cursor = _Cursor(data)
    result = _properties(cursor)
    if cursor.pos != cursor.end:
        raise cursor.error(f"{cursor.end - cursor.pos} bytes follow the zero word of the stream.")
    return result


def _encode_value(kind: Kind, value: Value) -> bytes:
    if kind is Kind.FLAG:
        return b""
    if kind is Kind.TEXT:
        assert isinstance(value, str)  # Property checked it.
        return _encode_text(value)
    if kind is Kind.DOUBLE:
        return struct.pack("<d", value)
    return struct.pack(_INTEGERS[kind], value)


def format_properties(properties: Sequence[Property]) -> bytes:
    """Return the property stream of *properties* with its zero word.

    Raises:
        TypeError: An item is not a `Property`.
    """
    out = bytearray()
    for item in properties:
        if not isinstance(item, Property):
            raise TypeError(f"Expected a Property, got {item!r}.")
        out += struct.pack("<H", item.id)
        if item.is_array:
            assert isinstance(item.value, tuple)
            last = _end_index(item.id)
            form = "<H" if last == 0xFFFF else "<B"
            for index, value in item.value:
                out += struct.pack(form, index) + _encode_value(item.kind, value)
            out += struct.pack(form, last)
        else:
            assert not isinstance(item.value, tuple)
            out += _encode_value(item.kind, item.value)
    return bytes(out) + b"\0\0"
