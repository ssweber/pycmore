"""Screens and projects. `_screen` lays out a record without `pycmore.ea9`."""

from __future__ import annotations

import random
import struct
from dataclasses import replace

import pytest

from pycmore.ea9._container import Container, format_container, parse_container
from pycmore.ea9._records import (
    ObjectRecord,
    ProjectRecord,
    Property,
    ScreenRecord,
    format_project,
    format_screen,
    parse_project,
    parse_screen,
)

from .ea9_bytes import V6_80, build, part, section0, sections_6_52

_HEAD = b"EA-SCR  \x00\x00\x34\x06" + bytes(i % 251 for i in range(288))
_SETTINGS = bytes(range(101, 112))


def _text(value: str) -> bytes:
    if not value:
        return b"\0"
    raw = value.encode("utf-16-le") + b"\0"
    size = bytes([len(raw)]) if len(raw) < 255 else struct.pack("<BH", 255, len(raw))
    return size + raw


def _object(
    pos: int,
    type_name: str,
    rect: tuple[int, int, int, int],
    stream: bytes,
    flags: bytes,
    children: int | None = None,
) -> bytes:
    """Return the object that starts at byte *pos*, and the count of its *children*."""
    start = _text(type_name) + struct.pack("<4h", *rect)
    end = pos + len(start) + 4 + len(stream)
    result = start + struct.pack("<I", end) + stream + struct.pack("<H", len(flags)) + flags
    return result if children is None else result + struct.pack("<H", children)


def _screen(
    head: bytes = _HEAD, title: bytes = _text("Pumps"), note: bytes = _text("A note")
) -> bytes:
    """Return a screen with a button and a group of a lamp and a text.

    *title* and *note* are the bytes of the two texts.
    """
    out = head + struct.pack("<H", 513) + title + note + _SETTINGS
    out += struct.pack("<H", 2)
    button = bytes.fromhex("f6 61 05 50 00 42 00 00  65 30 b5 75  00 00")
    out += _object(len(out), "PushButton", (-2, 3, 400, 32767), button, b"")
    out += _object(len(out), "Group", (5, 6, 7, 8), b"\0\0", b"", children=2)
    out += _object(len(out), "IndicatorLight", (9, 10, 11, 12), b"\x59\x12\0\0", b"\x01")
    out += _object(
        len(out), "StaticText", (13, 14, 15, -32768), bytes.fromhex("8f 22 03 00 00"), b""
    )
    return out


_RECORD = ScreenRecord(
    head=_HEAD,
    number=513,
    title="Pumps",
    note="A note",
    settings=_SETTINGS,
    objects=(
        ObjectRecord(
            "PushButton",
            (-2, 3, 400, 32767),
            (Property(0x61F6, "PB"), Property(0x3065, 0x75B5)),
        ),
        ObjectRecord(
            "Group",
            (5, 6, 7, 8),
            (),
            (
                ObjectRecord("IndicatorLight", (9, 10, 11, 12), (Property(0x1259, True),)),
                ObjectRecord("StaticText", (13, 14, 15, -32768), (Property(0x228F, 3),)),
            ),
        ),
    ),
)


def test_each_field_of_a_screen_is_read_from_its_place() -> None:
    screen = parse_screen(_screen())
    assert screen.head == _HEAD
    assert screen.number == 513
    assert screen.title == "Pumps"
    assert screen.note == "A note"
    assert screen.settings == _SETTINGS
    button, group = screen.objects
    assert button.type_name == "PushButton"
    assert button.name == "PB"
    assert button.rect == (-2, 3, 400, 32767)
    assert button.properties == (Property(0x61F6, "PB"), Property(0x3065, 0x75B5))
    assert button.children is None
    assert (group.type_name, group.name, group.rect) == ("Group", None, (5, 6, 7, 8))
    assert group.children is not None
    lamp, text = group.children
    assert (lamp.type_name, lamp.rect) == ("IndicatorLight", (9, 10, 11, 12))
    assert lamp.properties == (Property(0x1259, True),)
    assert (text.type_name, text.rect) == ("StaticText", (13, 14, 15, -32768))
    assert text.properties == (Property(0x228F, 3),)
    assert screen == _RECORD


def test_the_writer_matches_the_hand_written_record() -> None:
    assert format_screen(_RECORD) == _screen()


def _one_object(stream: str, flags: str) -> bytes:
    """Return a screen with one object that has these properties and these flag bytes."""
    head = _HEAD + bytes(2) + b"\0\0" + bytes(11) + b"\x01\x00"
    data = bytes.fromhex(stream)
    return head + _object(len(head), "Line", (0, 0, 9, 9), data, bytes.fromhex(flags))


@pytest.mark.parametrize(
    ("stream", "flags", "values"),
    [
        ("f9 11 00 00", "00", [False]),
        ("f9 11 59 12 e9 16 00 00", "06", [False, True, True]),
        # A byte property between two flags has no bit.
        ("f9 11 84 26 01 e9 13 00 00", "02", [False, 1, True]),
        # An array has a bit for each entry.
        ("d5 92 00 04 ff 59 12 00 00", "05", [((0, True), (4, False)), True]),
        ("".join(f"{n:02x} 11 " for n in range(9)) + "00 00", "0101", [True, *[False] * 7, True]),
    ],
)
def test_each_flag_has_one_bit_after_the_stream(stream: str, flags: str, values: list) -> None:
    data = _one_object(stream, flags)
    record = parse_screen(data)
    assert [item.value for item in record.objects[0].properties] == values
    assert format_screen(record) == data


@pytest.mark.parametrize(
    ("stream", "flags"),
    [("00 00", "01"), ("f9 11 00 00", ""), ("f9 11 00 00", "02"), ("f9 11 00 00", "0100")],
)
def test_flag_bytes_that_do_not_fit_the_flags_are_refused(stream: str, flags: str) -> None:
    at = len(_one_object(stream, flags)) - len(bytes.fromhex(flags)) - 2
    with pytest.raises(ValueError, match=f"byte {at}: the Line has . flags, but the bytes"):
        parse_screen(_one_object(stream, flags))


def test_an_empty_screen() -> None:
    record = ScreenRecord(_HEAD, 0, "", "", bytes(11), ())
    data = _HEAD + bytes(2) + b"\0\0" + bytes(11) + bytes(2)
    assert format_screen(record) == data
    assert parse_screen(data) == record


def test_a_6_80_screen_is_read_and_written() -> None:
    head = _HEAD[:10] + struct.pack("<H", V6_80) + _HEAD[12:]
    data = _screen(head)
    assert format_screen(parse_screen(data)) == data


def test_a_project_reads_back() -> None:
    sections = tuple(sections_6_52())
    project = ProjectRecord(sections, (_RECORD, replace(_RECORD, number=2, title="")))
    data = format_project(project)
    assert parse_project(data) == project
    records = [format_screen(screen) for screen in project.screens]
    assert data == build(list(sections), records)


def test_a_6_80_project_is_read_and_not_written() -> None:
    head = _HEAD[:10] + struct.pack("<H", V6_80) + _HEAD[12:]
    sections = [section0(V6_80), *[None] * 15]
    project = parse_project(build(sections, [_screen(head)], signature=bytes(64), summed=False))
    with pytest.raises(ValueError, match="writes only 6.52"):
        format_project(project)


def test_a_project_message_names_the_screen() -> None:
    data = format_container(Container(tuple(sections_6_52()), (_screen(), _screen()[:-1])))
    with pytest.raises(ValueError, match="^screen 2 of 2: byte "):
        parse_project(data)


def _replaced(old: bytes, new: bytes) -> bytes:
    data = _screen()
    assert data.count(old) == 1
    return data.replace(old, new)


def _end_offset(change: int) -> bytes:
    """Return the screen with *change* added to the end offset of its button."""
    data = bytearray(_screen())
    at = data.index(_text("PushButton")) + len(_text("PushButton")) + 8
    struct.pack_into("<I", data, at, struct.unpack_from("<I", data, at)[0] + change)
    return bytes(data)


_OBJECTS = 300 + 2 + len(_text("Pumps")) + len(_text("A note")) + 11


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"", "byte 0: 300 bytes are needed"),
        (b"EA-SCX  " + _screen()[8:], "starts with 'EA-SCR  '"),
        (_screen(_HEAD[:10] + b"\x07\x04" + _HEAD[12:]), "byte 10: version 4.07"),
        (_screen() + b"\0", "1 bytes follow the last object"),
        (_screen()[:-1], "bytes are needed|end offset"),
        (_replaced(_text("StaticText"), _text("Grid")), "pycmore cannot read or write a Grid"),
        (_replaced(_text("StaticText"), _text("")), "'' is not the name of an object type"),
        (_replaced(_text("StaticText"), _text("Static Text")), "is not the name"),
        (_replaced(_text("StaticText"), _text("Stätic")), "is not the name"),
        (_end_offset(100000), "has the end offset"),
        (_end_offset(-100), "has the end offset"),
        (_end_offset(-2), "bytes are needed"),
        (_end_offset(2), "properties of the PushButton end here"),
        # The text would reach the next object, but the end offset stops it.
        (_replaced(b"\x05\x50\x00\x42\x00\x00", b"\x63\x50\x00\x42\x00\x00"), "99 bytes"),
        # An empty text written with a size of 1.
        (_screen(note=b"\x01\x00"), f"byte {300 + 2 + 12}: pycmore would not"),
        # A short text written in the long form.
        (_screen(title=b"\xff\x0b\x00" + _text("Pumps")[1:]), "would not write"),
    ],
)
def test_reader_refuses(data: bytes, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        parse_screen(data)


def _groups(levels: int) -> ObjectRecord:
    obj = ObjectRecord("Button", (0, 0, 1, 1), ())
    for _ in range(levels - 1):
        obj = ObjectRecord("Group", (0, 0, 1, 1), (), (obj,))
    return obj


def _nested(groups: int) -> bytes:
    """Return a screen with *groups* groups, one in the next, and a button in the last."""
    out = _HEAD + bytes(2) + b"\0\0" + bytes(11) + b"\x01\x00"
    for _ in range(groups):
        out += _object(len(out), "Group", (0, 0, 1, 1), b"\0\0", b"", children=1)
    return out + _object(len(out), "Button", (0, 0, 1, 1), b"\0\0", b"")


def test_32_levels_are_read_and_written() -> None:
    screen = parse_screen(_nested(31))
    assert screen.objects == (_groups(32),)
    assert format_screen(screen) == _nested(31)


@pytest.mark.parametrize("groups", [32, 5000])
def test_reader_refuses_33_levels(groups: int) -> None:
    with pytest.raises(ValueError, match="more than 32 levels"):
        parse_screen(_nested(groups))


def test_a_record_refuses_33_levels() -> None:
    with pytest.raises(ValueError, match="more than 32 levels"):
        _groups(33)


@pytest.mark.parametrize(
    ("changes", "error"),
    [
        ({"type_name": "Grid"}, ValueError),
        ({"type_name": ""}, ValueError),
        ({"type_name": 1}, TypeError),
        ({"type_name": "Group"}, ValueError),
        ({"children": ()}, ValueError),
        ({"rect": (0, 0, 0, 32768)}, ValueError),
        ({"rect": (0, 0, 0)}, TypeError),
        ({"rect": (0, 0, 0, 1.0)}, TypeError),
        ({"properties": []}, TypeError),
        ({"properties": (1,)}, TypeError),
    ],
)
def test_an_object_record_refuses(changes: dict, error: type[Exception]) -> None:
    with pytest.raises(error):
        replace(_RECORD.objects[0], **changes)


@pytest.mark.parametrize(
    ("changes", "error"),
    [
        ({"head": bytes(300)}, ValueError),
        ({"head": _HEAD[:-1]}, ValueError),
        ({"number": 0x10000}, ValueError),
        ({"title": None}, TypeError),
        ({"note": "a" * 40000}, ValueError),
        ({"settings": bytes(10)}, ValueError),
        ({"objects": [_RECORD.objects[0]]}, TypeError),
        ({"objects": _RECORD.objects[:1] * 0x10000}, ValueError),
    ],
)
def test_a_screen_record_refuses(changes: dict, error: type[Exception]) -> None:
    with pytest.raises(error):
        replace(_RECORD, **changes)


def test_every_cut_of_a_screen_is_refused() -> None:
    data = _screen()
    for size in range(len(data)):
        with pytest.raises(ValueError):
            parse_screen(data[:size])


def _damage(rng: random.Random, data: bytes, first: int) -> bytes:
    """Flip, cut or insert bytes at or after byte *first*."""
    out = bytearray(data)
    for _ in range(rng.randint(1, 4)):
        pos = rng.randrange(first, len(out))
        size = rng.choice((1, 1, 2, 4, 30))
        new = bytes(rng.choice((0, 1, 0xFF, rng.randrange(256))) for _ in range(size))
        change = rng.randrange(4)
        if change == 0:
            out[pos] ^= 1 << rng.randrange(8)
        elif change == 1:
            del out[pos : pos + size]
        elif change == 2:
            out[pos:pos] = new
        else:
            out[pos : pos + size] = new
        if len(out) <= first:
            break
    return bytes(out)


@pytest.mark.parametrize("first", [0, _OBJECTS])
def test_a_damaged_screen_is_refused_or_reads_back(first: int) -> None:
    rng = random.Random(9)
    data = _screen()
    accepted = 0
    for _ in range(20000):
        damaged = _damage(rng, data, first)
        try:
            screen = parse_screen(damaged)
        except ValueError:
            continue
        accepted += 1
        assert format_screen(screen) == damaged
    assert accepted  # The damage must reach the paths that accept a record.


def _written(project: ProjectRecord) -> bytes | None:
    """Return the file of *project*, or None if it holds a part that a newer editor saved.

    `parse_project` accepts such a part, and `format_project` refuses it.
    """
    try:
        return format_project(project)
    except ValueError as error:
        assert "was saved by version" in str(error)
        return None


def test_a_damaged_file_is_refused_or_reads_back() -> None:
    rng = random.Random(9)
    data = format_project(ProjectRecord(tuple(sections_6_52()), (_RECORD,)))
    accepted = 0
    for _ in range(20000):
        damaged = _damage(rng, data, 0)
        try:
            project = parse_project(damaged)
        except ValueError:
            continue
        written = _written(project)
        if written is not None:
            assert written == damaged
            accepted += damaged != data
    assert accepted  # Some file that differs from the undamaged one must be accepted.


def test_a_newer_part_is_read_and_not_written() -> None:
    sections = sections_6_52()
    sections[1] = part("ATR", V6_80)
    assert _written(parse_project(build(sections, [_screen()]))) is None


def test_a_damaged_file_with_a_right_checksum_is_refused_or_reads_back() -> None:
    """Damage a screen before `build` sets the checksum, which would refuse most damage."""
    rng = random.Random(10)
    good = parse_container(format_project(ProjectRecord(tuple(sections_6_52()), (_RECORD,))))
    accepted = 0
    for _ in range(3000):
        screen = _damage(rng, good.screens[0], 0)
        data = build(list(good.sections), [screen])
        try:
            project = parse_project(data)
        except ValueError:
            continue
        written = _written(project)
        if written is not None:
            assert written == data
            accepted += screen != good.screens[0]
    assert accepted


def test_readers_want_bytes() -> None:
    with pytest.raises(TypeError):
        parse_screen(bytearray(_screen()))  # ty: ignore[invalid-argument-type]
    with pytest.raises(TypeError):
        parse_project(None)  # ty: ignore[invalid-argument-type]


_LONG_NAME = "a" * 32766
_SPACED_NAME = "a " * 16383


@pytest.mark.parametrize(
    "data",
    [
        _replaced(_text("StaticText"), _text(_SPACED_NAME)),
        _HEAD + bytes(2) + b"\0\0" + bytes(11) + b"\x01\x00" + _text(_LONG_NAME) + bytes(12),
    ],
)
def test_a_message_cuts_a_long_type_name(data: bytes) -> None:
    with pytest.raises(ValueError) as caught:
        parse_screen(data)
    assert len(str(caught.value)) < 200


@pytest.mark.parametrize(
    "changes",
    [
        {"type_name": _SPACED_NAME},
        {"type_name": _LONG_NAME, "properties": "x"},
        {"rect": _SPACED_NAME},
        {"properties": (Property(0x6001, "a"),), "rect": (0, 0, 0, _SPACED_NAME)},
    ],
)
def test_a_record_message_cuts_a_long_value(changes: dict) -> None:
    with pytest.raises((TypeError, ValueError)) as caught:
        replace(_RECORD.objects[0], **changes)
    assert len(str(caught.value)) < 200


def test_a_property_message_cuts_a_long_value() -> None:
    with pytest.raises(TypeError) as caught:
        Property(0x2001, _SPACED_NAME)
    assert len(str(caught.value)) < 200
