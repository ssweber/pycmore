from __future__ import annotations

import itertools
import math
import struct

import pytest

from pycmore.ea9._records import (
    Kind,
    Property,
    format_properties,
    parse_properties,
    property_id,
)

# The bytes of each property, as the samples of the EA9 editor store them.
_LITERALS = [
    ("59 12", Property(0x1259, True)),
    ("8f 22 03", Property(0x228F, 3)),
    ("65 30 b5 75", Property(0x3065, 0x75B5)),
    ("3c 47 fe fe fe 00", Property(0x473C, 0x00FEFEFE)),
    ("87 53 00 00 00 00 c0 ff df 40", Property(0x5387, 32767.0)),
    ("e5 66 07 61 00 62 00 63 00 00", Property(0x66E5, "abc")),
    ("d5 92 00 ff", Property(0x92D5, ((0, True),))),
    ("18 b1 00 ff 00 ff", Property(0xB118, ((0, 0x00FF),))),
    ("94 e1 00 07 3c 00 38 00 3e 00 00 ff", Property(0xE194, ((0, "<8>"),))),
    ("31 b7 00 00 01 00 01 00 02 00 ff ff", Property(0xB731, ((0, 1), (1, 2)))),
]


@pytest.mark.parametrize(("literal", "expected"), _LITERALS)
def test_reader_matches_the_literal_bytes(literal: str, expected: Property) -> None:
    assert parse_properties(bytes.fromhex(literal + " 00 00")) == (expected,)


@pytest.mark.parametrize(("literal", "given"), _LITERALS)
def test_writer_matches_the_literal_bytes(literal: str, given: Property) -> None:
    assert format_properties([given]) == bytes.fromhex(literal + " 00 00")


def test_a_stream_keeps_its_order_and_repeated_keys_and_indexes() -> None:
    literal = "8f 22 03 59 12 8f 22 01 18 b1 05 01 00 05 02 00 00 03 00 ff 00 00"
    expected = (
        Property(0x228F, 3),
        Property(0x1259, True),
        Property(0x228F, 1),
        Property(0xB118, ((5, 1), (5, 2), (0, 3))),
    )
    assert parse_properties(bytes.fromhex(literal)) == expected
    assert format_properties(expected) == bytes.fromhex(literal)


def test_an_empty_stream_and_an_empty_array() -> None:
    assert format_properties(()) == b"\0\0"
    assert parse_properties(b"\0\0") == ()
    assert format_properties([Property(0xA001, ())]) == bytes.fromhex("01 a0 ff 00 00")
    assert parse_properties(bytes.fromhex("01 a0 ff 00 00")) == (Property(0xA001, ()),)


_VALUES = {
    Kind.FLAG: True,
    Kind.BYTE: 0xFF,
    Kind.WORD: 0xFFFF,
    Kind.DWORD: 0xFFFFFFFF,
    Kind.DOUBLE: -1.5,
    Kind.TEXT: "Ünï\U0001f600\ud800",
}


@pytest.mark.parametrize("kind", list(Kind))
@pytest.mark.parametrize("array", [False, True])
def test_every_kind_reads_back(kind: Kind, array: bool) -> None:
    value = _VALUES[kind]
    word = property_id(0x123, kind, array=array)
    given = Property(word, ((0, value), (254, value)) if array else value)
    assert (given.key, given.kind, given.is_array) == (0x123, kind, array)
    assert parse_properties(format_properties([given])) == (given,)


def test_the_array_of_key_0x731_has_16_bit_indexes() -> None:
    word = property_id(0x731, Kind.WORD, array=True)
    given = Property(word, ((0xFFFE, 1), (0xFF, 2)))
    data = format_properties([given])
    assert data == bytes.fromhex("31 b7 fe ff 01 00 ff 00 02 00 ff ff 00 00")
    assert parse_properties(data) == (given,)


_OTHER_WIDE = [
    property_id(0x731, kind, array=array)
    for kind in Kind
    for array in (False, True)
    if (kind, array) != (Kind.WORD, True)
]


@pytest.mark.parametrize("word", _OTHER_WIDE)
def test_the_other_ids_of_key_0x731_are_refused(word: int) -> None:
    message = f"cannot read or write property {word:#06x}, because it has no sample"
    stream = struct.pack("<H", word) + bytes(8)
    with pytest.raises(ValueError, match=f"byte 0: pycmore {message}"):
        parse_properties(stream)
    with pytest.raises(ValueError, match=message):
        Property(word, True)


def test_a_nan_keeps_its_bytes() -> None:
    data = bytes.fromhex("01 50 01 00 00 00 00 00 f8 7f 00 00")
    (item,) = parse_properties(data)
    assert isinstance(item.value, float) and math.isnan(item.value)
    assert format_properties([item]) == data


@pytest.mark.parametrize(
    ("characters", "head"),
    [(0, "00"), (1, "03"), (126, "fd"), (127, "ff ff 00"), (32766, "ff fd ff")],
)
def test_the_size_of_a_text(characters: int, head: str) -> None:
    given = Property(0x6001, "a" * characters)
    data = format_properties([given])
    end = b"\0\0\0" if characters else b"\0\0"
    assert data.startswith(bytes.fromhex("01 60 " + head))
    assert data.endswith(end)
    assert len(data) == 2 + len(bytes.fromhex(head)) + (characters * 2 + 1 if characters else 0) + 2
    assert parse_properties(data) == (given,)


@pytest.mark.parametrize(
    ("literal", "message"),
    [
        ("", "byte 0: 2 bytes are needed, and 0 are left"),
        ("59 12", "byte 2: 2 bytes are needed"),
        ("59 12 00 00 00", "byte 4: 1 bytes follow the zero word"),
        ("01 00 00 00", "byte 0: property 0x0001 has the unknown kind 0"),
        ("01 70 00 00", "unknown kind 7"),
        ("65 30 b5", "byte 2: 2 bytes are needed, and 1 are left"),
        ("d5 92 00", "bytes are needed"),
        ("e5 66 07 61 00", "byte 3: 7 bytes are needed"),
        ("e5 66 02 61 00 00 00", "byte 2: a text cannot have the size 2"),
        ("e5 66 ff 00 00 00 00", "cannot have the size 0"),
        ("e5 66 ff ff ff 00", "cannot have the size 65535"),
        ("e5 66 03 61 00 01 00 00", "byte 5: a text does not end with a zero byte"),
    ],
)
def test_reader_refuses(literal: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        parse_properties(bytes.fromhex(literal))


@pytest.mark.parametrize(
    ("word", "value", "error"),
    [
        (0x0001, 1, ValueError),
        (0x7001, 1, ValueError),
        (0x10000, True, ValueError),
        (True, True, TypeError),
        (0x1001, False, ValueError),
        (0x1001, 1, TypeError),
        (0x2001, 256, ValueError),
        (0x2001, -1, ValueError),
        (0x2001, True, TypeError),
        (0x3001, 0x10000, ValueError),
        (0x4001, 0x100000000, ValueError),
        (0x5001, 1, TypeError),
        (0x6001, b"a", TypeError),
        (0x6001, "a" * 32767, ValueError),
        (0x6001, "\ud83d\ude00", ValueError),
        (0x2001, ((0, 1),), TypeError),
        (0xA001, 1, TypeError),
        (0xA001, [(0, 1)], TypeError),
        (0xA001, ((0, 1, 2),), TypeError),
        (0xA001, ((255, 1),), ValueError),
        (0xA001, ((-1, 1),), ValueError),
        (0xA001, ((0, 256),), ValueError),
        (0xB731, ((0xFFFF, 1),), ValueError),
    ],
)
def test_a_property_refuses_a_value_that_does_not_fit(
    word: int, value: object, error: type[Exception]
) -> None:
    with pytest.raises(error):
        Property(word, value)  # ty: ignore[invalid-argument-type]


@pytest.mark.parametrize(("key", "kind"), [(0x1000, Kind.BYTE), (-1, Kind.BYTE), (1, 7)])
def test_property_id_refuses(key: int, kind: Kind) -> None:
    with pytest.raises(ValueError):
        property_id(key, kind)


def test_the_writer_wants_properties() -> None:
    with pytest.raises(TypeError, match="Expected a Property"):
        format_properties([(0x1001, True)])  # ty: ignore[invalid-argument-type]


def test_surrogates_in_any_order_read_back() -> None:
    units = (0x0041, 0xD800, 0xDBFF, 0xDC00, 0xDFFF)
    for length in range(1, 5):
        for text in itertools.product(units, repeat=length):
            raw = struct.pack(f"<{length}H", *text) + b"\0"
            data = b"\x01\x60" + bytes([len(raw)]) + raw + b"\0\0"
            assert format_properties(parse_properties(data)) == data


@pytest.mark.parametrize(
    ("literal", "pos"),
    [
        # An empty text written with a size of 1.
        ("e5 66 01 00 00 00", 2),
        # A short text written in the long form.
        ("e5 66 ff 03 00 61 00 00 00 00", 2),
    ],
)
def test_reader_refuses_a_form_that_the_writer_does_not_write(literal: str, pos: int) -> None:
    with pytest.raises(ValueError, match=f"byte {pos}: pycmore would not write these"):
        parse_properties(bytes.fromhex(literal))


@pytest.mark.parametrize("data", ["text", bytearray(2), memoryview(bytes(2)), None])
def test_reader_wants_bytes(data: object) -> None:
    with pytest.raises(TypeError, match="as bytes"):
        parse_properties(data)  # ty: ignore[invalid-argument-type]
