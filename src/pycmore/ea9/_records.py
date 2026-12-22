"""Read and write the screens of an `.eap9` or `.mgp` file.

This module does not interpret the properties.

A text is a size, then UTF-16 characters, then one zero byte. The size counts the characters'
bytes and the zero byte. It is one byte, or `ff` and a 16-bit word. An empty text is the single
byte `00`.

A property stream is a list of properties that ends with a zero word. Each property starts with
a 16-bit ID. Bit 15 of the ID marks an array, bits 12 to 14 are the kind of the value and bits
0 to 11 are the key. An array has an index before each value and ends with the index 255.

Key 0x731 is different. No sample has it in any form but 0xB731, an array of words with 16-bit
indexes that ends with 0xFFFF. pycmore refuses the other IDs of that key, because it does not
know the size of their indexes.

An `.mgp` file differs in three points. Bit 11 of an ID marks an array, and the key is bits 0 to
10. The indexes of key 0x731 are 8-bit. The name of each object type but `Group` starts with
`Tx`. The records in memory have the IDs and the type names of an `.eap9` file for both formats,
so 0x3885 in an `.mgp` file is 0xB085 in a `Property`, and `TxPushButton` is `PushButton`.

A screen record starts with 300 bytes that pycmore does not decode. They start with
`EA-SCR  `, and the 16-bit word at byte 10 is the version of the editor. Then come the screen
number, the title, the note, 11 bytes that pycmore does not decode and the objects.

A list of objects is a 16-bit count and the objects. An object is its type name as a text, four
signed 16-bit edges, a 32-bit end offset, its property stream and the values of its flags. The
end offset counts from the start of the record and points just past the zero word of the stream.
A `Group` has its list of children last.

A flag has no value in the property stream. After the stream come a 16-bit size and that many
bytes. They have one bit for each flag of the object, in the order of the stream. The first flag
is bit 0 of the first byte. An array has one flag for each of its entries.

All integers are little-endian. They are unsigned except the edges of a rectangle.
"""

from __future__ import annotations

import struct
from collections.abc import Sequence
from dataclasses import dataclass
from enum import IntEnum

from ._container import (
    EA9,
    MICRO,
    Container,
    Format,
    first_difference,
    format_container,
    parse_container,
    version_text,
)
from ._values import shown


class Kind(IntEnum):
    """The kind of a property's value. It sets how many bytes the value has."""

    FLAG = 1  # No bytes in the stream. The value is a bit after the stream.
    BYTE = 2
    WORD = 3
    DWORD = 4
    DOUBLE = 5
    TEXT = 6


Value = bool | int | float | str

_ARRAY = 0x8000
_KEY = 0x0FFF
_WIDE_KEY = 0x731
_WIDE_ID = 0xB731  # The one ID of that key that a sample has. Its indexes are 16-bit.
_INTEGERS = {Kind.BYTE: "<B", Kind.WORD: "<H", Kind.DWORD: "<I"}
_LONG = 0xFF  # The first byte of a text whose size is a 16-bit word.
# The largest odd size below 0xFFFF. No sample has a text of size 0xFFFF, so its meaning is
# unknown.
_MAX_TEXT = 0xFFFD
_SCREEN = b"EA-SCR  "
_HEAD = 300  # The bytes of a screen record before its number.
_SETTINGS = 11  # The bytes between the note and the objects.
_NAME = 0x61F6  # The ID of the property that holds an object's name.
_GROUP = "Group"
_MAX_LEVELS = 32
_TOO_DEEP = f"Objects are nested more than {_MAX_LEVELS} levels deep."
_NO_GRID = "pycmore cannot read or write a Grid, because it has no sample of one."
_SHOWN = 40  # The most characters of a value that an error message repeats.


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
        _check_wide_key(self.id)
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


def _cut(text: str) -> str:
    """Return *text*, cut short if it is too long to show in an error message."""
    return text if len(text) <= _SHOWN else text[:_SHOWN] + "..."


def _check_range(what: str, value: object, last: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{what} is {_cut(shown(value))}. Pass an integer.")
    if not 0 <= value <= last:
        raise ValueError(f"{what} is {_cut(shown(value))}. It must be 0 to {last}.")


def _check_wide_key(word: int) -> None:
    """Raise `ValueError` for an ID of key 0x731 that no sample has."""
    if word & _KEY == _WIDE_KEY and word != _WIDE_ID:
        raise ValueError(
            f"pycmore cannot read or write property {word:#06x}, because it has no sample of "
            f"one. It knows key {_WIDE_KEY:#05x} only as {_WIDE_ID:#06x}."
        )


def _end_index(word: int, form: Format = EA9) -> int:
    """Return the index that ends the array of the property with the ID *word*."""
    return 0xFFFF if word == _WIDE_ID and form.wide_index else 0xFF


def _from_file(word: int, form: Format) -> int:
    """Return the ID of a `Property` whose ID in a file of the format *form* is *word*.

    Raise `ValueError` if the file uses bit 15 and arrays do not have that bit there.
    """
    if form.array_bit == _ARRAY:
        return word
    if word & _ARRAY:
        raise ValueError(f"property {word:#06x} has bit 15, which no {form.suffix} sample has.")
    return word ^ (form.array_bit | _ARRAY) if word & form.array_bit else word


def _to_file(word: int, form: Format) -> int:
    """Return the ID that the property *word* has in a file of the format *form*."""
    if form.array_bit == _ARRAY:
        return word
    if word & form.array_bit:
        raise ValueError(f"An {form.suffix} file cannot hold property {word:#06x}.")
    return word ^ (form.array_bit | _ARRAY) if word & _ARRAY else word


def _check_value(word: int, value: object) -> None:
    what = f"The value of property {word:#06x}"
    kind = Kind(word >> 12 & 7)
    if kind is Kind.FLAG:
        if not isinstance(value, bool):
            raise TypeError(f"{what} is {_cut(shown(value))}. Pass True or False.")
    elif kind in _INTEGERS:
        _check_range(what, value, 256 ** struct.calcsize(_INTEGERS[kind]) - 1)
    elif kind is Kind.DOUBLE:
        if not isinstance(value, float):
            raise TypeError(f"{what} is {_cut(shown(value))}. Pass a float.")
    else:
        if not isinstance(value, str):
            raise TypeError(f"{what} is {_cut(shown(value))}. Pass a string.")
        _encode_text(value)


def _encode_text(text: str) -> bytes:
    """Return *text* with its size before it and a zero byte after it."""
    if not isinstance(text, str):
        raise TypeError(f"Pass a string, not {_cut(shown(text))}.")
    if not text:
        return b"\0"
    raw = text.encode("utf-16-le", "surrogatepass")
    if raw.decode("utf-16-le", "surrogatepass") != text:
        raise ValueError(
            f"The text {_cut(repr(text))} has two surrogates that the file would give back as "
            "one character."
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


def _properties(cursor: _Cursor, form: Format) -> tuple[Property, ...]:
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
        # Refuse before the value, because the size of an index would be a guess.
        try:
            word = _from_file(word, form)
            _check_wide_key(word)
        except ValueError as error:
            raise cursor.error(str(error), start) from None
        kind = Kind(number)
        value: Value | tuple[tuple[int, Value], ...]
        if word & _ARRAY:
            last = _end_index(word, form)
            size = "<H" if last == 0xFFFF else "<B"
            entries = []
            while (index := cursor.number(size)) != last:
                entries.append((index, _value(cursor, kind)))
            value = tuple(entries)
        else:
            value = _value(cursor, kind)
        result.append(Property(word, value))


def parse_properties(data: bytes, form: Format = EA9) -> tuple[Property, ...]:
    """Return the properties of the stream *data*, which ends with a zero word.

    A stream does not hold the values of its flags, so each flag is True.

    Raises:
        TypeError: *data* is not bytes.
        ValueError: The stream is cut off, has an unknown kind, has bytes after its zero word
            or has a form that `format_properties` would write differently. The message names
            the byte.
    """
    if not isinstance(data, bytes):
        raise TypeError(f"Pass the property stream as bytes, not as {type(data).__name__}.")
    cursor = _Cursor(data)
    result = _properties(cursor, form)
    if cursor.pos != cursor.end:
        raise cursor.error(f"{cursor.end - cursor.pos} bytes follow the zero word of the stream.")
    written = format_properties(result, form)
    if written != data:
        raise cursor.error(
            "pycmore would not write these properties back as they are.",
            first_difference(written, data),
        )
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


def format_properties(properties: Sequence[Property], form: Format = EA9) -> bytes:
    """Return the property stream of *properties* with its zero word.

    The stream does not hold the values of the flags.

    Raises:
        TypeError: An item is not a `Property`.
        ValueError: A file of the format *form* cannot hold a property or an index.
    """
    out = bytearray()
    for item in properties:
        if not isinstance(item, Property):
            raise TypeError(f"Expected a Property, got {_cut(shown(item))}.")
        out += struct.pack("<H", _to_file(item.id, form))
        if item.is_array:
            assert isinstance(item.value, tuple)
            last = _end_index(item.id, form)
            size = "<H" if last == 0xFFFF else "<B"
            for index, value in item.value:
                _check_range(f"An index of property {item.id:#06x}", index, last - 1)
                out += struct.pack(size, index) + _encode_value(item.kind, value)
            out += struct.pack(size, last)
        else:
            assert not isinstance(item.value, tuple)
            out += _encode_value(item.kind, item.value)
    return bytes(out) + b"\0\0"


def _flags(properties: Sequence[Property]) -> list[bool]:
    """Return the value of each flag, in the order of the stream."""
    result = []
    for item in properties:
        if item.kind is Kind.FLAG:
            entries = item.value if isinstance(item.value, tuple) else ((0, item.value),)
            result += [value is True for _, value in entries]
    return result


def _pack_flags(flags: Sequence[bool]) -> bytes:
    """Return one bit for each of *flags*. The first one is bit 0 of the first byte."""
    bits = sum(1 << number for number, value in enumerate(flags) if value)
    return bits.to_bytes((len(flags) + 7) // 8, "little")


def _with_flags(properties: Sequence[Property], data: bytes) -> tuple[Property, ...]:
    """Return *properties* with the values of the flags that `_pack_flags` put into *data*."""
    bits = int.from_bytes(data, "little")
    result = []
    for item in properties:
        if item.kind is Kind.FLAG:
            if isinstance(item.value, tuple):
                value: Value | tuple[tuple[int, Value], ...] = tuple(
                    (index, bool(bits >> n & 1)) for n, (index, _) in enumerate(item.value)
                )
                bits >>= len(item.value)
            else:
                value = bool(bits & 1)
                bits >>= 1
            item = Property(item.id, value)
        result.append(item)
    return tuple(result)


@dataclass(frozen=True)
class ObjectRecord:
    """One object of a screen.

    `rect` is (left, top, right, bottom). `children` is a tuple for a `Group` and None for
    every other type.
    """

    type_name: str
    rect: tuple[int, int, int, int]
    properties: tuple[Property, ...]
    children: tuple[ObjectRecord, ...] | None = None

    def __post_init__(self) -> None:
        _check_type_name(self.type_name)
        owner = f"A {_cut(self.type_name)}"
        if not isinstance(self.rect, tuple) or len(self.rect) != 4:
            raise TypeError(
                f"{owner} has the rect {_cut(shown(self.rect))}. Pass a tuple of four integers."
            )
        for edge in self.rect:
            if isinstance(edge, bool) or not isinstance(edge, int):
                raise TypeError(f"{owner} has the edge {_cut(shown(edge))}. Pass an integer.")
            if not -0x8000 <= edge <= 0x7FFF:
                raise ValueError(
                    f"{owner} has the edge {_cut(shown(edge))}. It must be -32768 to 32767."
                )
        _check_items(owner, "properties", self.properties, Property)
        if len(_flags(self.properties)) > 8 * 0xFFFF:
            raise ValueError(f"{owner} has more flags than the file can hold.")
        if (self.children is None) == (self.type_name == _GROUP):
            raise ValueError(f"{owner}: a Group, and only a Group, has a tuple of children.")
        if self.children is not None:
            _check_items(owner, "children", self.children, ObjectRecord)
            _check_count(owner, "children", self.children)
            if _levels(self) > _MAX_LEVELS:
                raise ValueError(_TOO_DEEP)

    @property
    def name(self) -> str | None:
        """The value of property 0x61F6, or None if the object does not have it."""
        for item in self.properties:
            if item.id == _NAME:
                assert isinstance(item.value, str)  # The ID says that it is one text.
                return item.value
        return None


def _levels(obj: ObjectRecord) -> int:
    """Return 1 for an object with no children, and 1 more for each level under it."""
    return 1 + max((_levels(child) for child in obj.children or ()), default=0)


def _check_type_name(type_name: object) -> None:
    if not isinstance(type_name, str):
        raise TypeError(f"The type of an object is {_cut(shown(type_name))}. Pass a string.")
    if not (type_name.isascii() and type_name.isidentifier()):
        raise ValueError(f"{_cut(repr(type_name))} is not the name of an object type.")
    if type_name == "Grid":
        raise ValueError(_NO_GRID)


def _check_items(owner: str, name: str, items: object, kind: type) -> None:
    if not isinstance(items, tuple) or not all(isinstance(item, kind) for item in items):
        raise TypeError(f"{owner}: pass {name} as a tuple of {kind.__name__}.")


def _check_count(owner: str, name: str, items: Sequence[object]) -> None:
    if len(items) > 0xFFFF:
        raise ValueError(f"{owner} has {len(items)} {name}. The most is 65535.")


def _check_bytes(owner: str, name: str, value: object, size: int | None = None) -> None:
    if not isinstance(value, bytes):
        raise TypeError(f"{owner}: {name} is {type(value).__name__}. Pass bytes.")
    if size is not None and len(value) != size:
        raise ValueError(f"{owner}: {name} has {len(value)} bytes. It must have {size}.")


@dataclass(frozen=True)
class ScreenRecord:
    """One screen. `head` and `settings` are the bytes that pycmore does not decode."""

    head: bytes
    number: int
    title: str
    note: str
    settings: bytes
    objects: tuple[ObjectRecord, ...]

    def __post_init__(self) -> None:
        owner = "A screen"
        _check_bytes(owner, "head", self.head, _HEAD)
        _check_head(self.head)
        _check_range("The number of a screen", self.number, 0xFFFF)
        _encode_text(self.title)
        _encode_text(self.note)
        _check_bytes(owner, "settings", self.settings, _SETTINGS)
        _check_items(owner, "objects", self.objects, ObjectRecord)
        _check_count(owner, "objects", self.objects)


def _check_head(head: bytes, form: Format | None = None) -> None:
    """Raise `ValueError` unless *head* starts a screen of the format *form*, or of any if None."""
    if not head.startswith(_SCREEN):
        raise ValueError("byte 0: a screen record starts with 'EA-SCR  '.")
    version = struct.unpack_from("<H", head, 10)[0]
    forms = (EA9, MICRO) if form is None else (form,)
    if not any(version in item.slots for item in forms):
        raise ValueError(
            f"byte 10: version {version_text(version)} saved the screen. pycmore reads "
            f"{' and '.join(item.versions() for item in forms)}."
        )


@dataclass(frozen=True)
class ProjectRecord:
    """The sections and the screens of a project. pycmore does not decode the sections."""

    sections: tuple[bytes | None, ...]
    screens: tuple[ScreenRecord, ...]

    def __post_init__(self) -> None:
        _check_items("A project", "screens", self.screens, ScreenRecord)


def _type_in_file(type_name: str, form: Format) -> str:
    """Return the name that the object type *type_name* has in a file of the format *form*."""
    return type_name if type_name == _GROUP else form.prefix + type_name


def _type_from_file(name: str, form: Format) -> str:
    """Return the object type whose name in a file of the format *form* is *name*."""
    if name != _GROUP and not name.startswith(form.prefix):
        raise ValueError(
            f"{_cut(repr(name))} is not an object type of an {form.suffix} file. Each of them "
            f"starts with {form.prefix!r}."
        )
    type_name = name if name == _GROUP else name.removeprefix(form.prefix)
    _check_type_name(type_name)
    if _type_in_file(type_name, form) != name:
        raise ValueError(f"{_cut(repr(name))} is not the name of an object type.")
    return type_name


def _objects(cursor: _Cursor, level: int, form: Format) -> tuple[ObjectRecord, ...]:
    """Read a list of objects at *level*. The objects of a screen are at level 1."""
    start = cursor.pos
    count = cursor.number("<H")
    if count and level > _MAX_LEVELS:
        raise cursor.error(_TOO_DEEP, start)
    return tuple(_object(cursor, level, form) for _ in range(count))


def _object(cursor: _Cursor, level: int, form: Format) -> ObjectRecord:
    start = cursor.pos
    type_name = cursor.text()
    try:
        type_name = _type_from_file(type_name, form)
    except ValueError as error:
        raise cursor.error(str(error), start) from None
    left, top, right, bottom = struct.unpack("<4h", cursor.take(8))
    at = cursor.pos
    end = cursor.number("<I")
    if not cursor.pos <= end <= cursor.end:
        raise cursor.error(
            f"the {_cut(type_name)} has the end offset {end}. It must be {cursor.pos} to "
            f"{cursor.end}.",
            at,
        )
    # The properties end at the end offset, so no text in them can reach the next object.
    stream = _Cursor(cursor.data, cursor.pos, end)
    properties = _properties(stream, form)
    if stream.pos != end:
        raise stream.error(
            f"the properties of the {_cut(type_name)} end here, but its end offset is {end}."
        )
    cursor.pos = end
    at = cursor.pos
    data = cursor.take(cursor.number("<H"))
    properties = _with_flags(properties, data)
    count = len(_flags(properties))
    if data != _pack_flags(_flags(properties)):
        raise cursor.error(
            f"the {_cut(type_name)} has {count} flags, but the bytes with their values do not "
            "have one bit for each.",
            at,
        )
    children = _objects(cursor, level + 1, form) if type_name == _GROUP else None
    return ObjectRecord(type_name, (left, top, right, bottom), properties, children)


def parse_screen(data: bytes, form: Format = EA9) -> ScreenRecord:
    """Return the screen of the record *data*, which is from a file of the format *form*.

    Raises:
        TypeError: *data* is not bytes.
        ValueError: The record is not one that pycmore understands. The message names the
            byte of the record.
    """
    if not isinstance(data, bytes):
        raise TypeError(f"Pass the screen record as bytes, not as {type(data).__name__}.")
    cursor = _Cursor(data)
    head = cursor.take(_HEAD)
    _check_head(head, form)
    number = cursor.number("<H")
    title = cursor.text()
    note = cursor.text()
    settings = cursor.take(_SETTINGS)
    objects = _objects(cursor, 1, form)
    if cursor.pos != cursor.end:
        raise cursor.error(f"{cursor.end - cursor.pos} bytes follow the last object.")
    screen = ScreenRecord(head, number, title, note, settings, objects)
    written = format_screen(screen, form)
    if written != data:
        raise cursor.error(
            "pycmore would not write this screen back as it is.", first_difference(written, data)
        )
    return screen


def _add_objects(out: bytearray, objects: tuple[ObjectRecord, ...], form: Format) -> None:
    out += struct.pack("<H", len(objects))
    for obj in objects:
        out += _encode_text(_type_in_file(obj.type_name, form)) + struct.pack("<4h", *obj.rect)
        at = len(out)
        out += bytes(4) + format_properties(obj.properties, form)
        struct.pack_into("<I", out, at, len(out))
        flags = _pack_flags(_flags(obj.properties))
        out += struct.pack("<H", len(flags)) + flags
        if obj.children is not None:
            _add_objects(out, obj.children, form)


def format_screen(screen: ScreenRecord, form: Format = EA9) -> bytes:
    """Return the record of *screen* for a file of the format *form*.

    Raises:
        ValueError: The screen is not from an editor of that format, or a file of the format
            cannot hold one of its properties.
    """
    _check_head(screen.head, form)
    out = bytearray(screen.head)
    out += struct.pack("<H", screen.number)
    out += _encode_text(screen.title) + _encode_text(screen.note)
    out += screen.settings
    _add_objects(out, screen.objects, form)
    return bytes(out)


def parse_project(data: bytes, form: Format = EA9) -> ProjectRecord:
    """Return the project in the file *data*, which has the format *form*.

    Raises:
        TypeError: *data* is not bytes.
        ValueError: The file is not one that pycmore understands. The message names the byte
            of the file, or the screen and the byte of its record.
    """
    container = parse_container(data, form)
    screens = []
    for number, record in enumerate(container.screens, 1):
        try:
            screens.append(parse_screen(record, form))
        except ValueError as error:
            raise ValueError(f"screen {number} of {len(container.screens)}: {error}") from None
    return ProjectRecord(container.sections, tuple(screens))


def format_project(project: ProjectRecord, form: Format = EA9) -> bytes:
    """Return the file of *project* in the format *form*.

    Raises:
        ValueError: pycmore cannot write a file of the project's version, a screen is from a
            newer editor or from an editor of another format, or the project is too large.
    """
    screens = tuple(format_screen(screen, form) for screen in project.screens)
    return format_container(Container(project.sections, screens), form)
