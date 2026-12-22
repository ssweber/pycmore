"""Test the `.mgp` format of C-more Micro on small files that the tests build themselves."""

from __future__ import annotations

import gzip
import struct
from pathlib import Path

import pytest

from pycmore.ea9 import _container
from pycmore.ea9._container import EA9, MICRO, Container, format_container, parse_container
from pycmore.ea9._records import (
    ObjectRecord,
    Property,
    ScreenRecord,
    format_project,
    format_properties,
    format_screen,
    parse_project,
    parse_properties,
    parse_screen,
)

from .ea9_bytes import V6_52, build, part, section0, sections_6_52

V4_31, V4_40, V4_51 = 0x041F, 0x0428, 0x0433
VERSIONS = (V4_31, V4_40, V4_51)
PACKAGE = Path(_container.__file__).parent


def _text(text: str) -> bytes:
    raw = text.encode("utf-16-le") + b"\0"
    return bytes([len(raw)]) + raw


def _screen(version: int, *objects: bytes) -> bytes:
    head = b"EA-SCR  \0\0" + struct.pack("<H", version) + bytes(288)
    start = head + struct.pack("<H", 1) + _text("Main") + b"\0" + bytes(11)
    return start + struct.pack("<H", len(objects)) + b"".join(objects)


def _object(name: str, at: int, stream: bytes, flags: bytes = b"") -> bytes:
    """Return an object that starts at byte *at* of its record."""
    head = _text(name) + struct.pack("<4h", 1, 2, 30, 40)
    end = at + len(head) + 4 + len(stream)
    return head + struct.pack("<I", end) + stream + struct.pack("<H", len(flags)) + flags


_FIRST = len(_screen(V4_40))  # The first object starts here.
# An array of words of key 0x085, a word of key 0x065, and an array of flags of key 0x010.
_STREAM = (
    b"\x85\x38" + b"\x00\x07\x00" + b"\x01\x08\x00" + b"\xff"
    b"\x65\x30" + b"\x09\x00" + b"\x10\x18" + b"\x00\x01\xff" + b"\0\0"
)
_PROPERTIES = (
    Property(0xB085, ((0, 7), (1, 8))),
    Property(0x3065, 9),
    Property(0x9010, ((0, True), (1, True))),
)


def _file(version: int, *screens: bytes) -> bytes:
    sections = [section0(version), part("ATR", version), b"\x01\x02\x03", *[None] * 6]
    return build(sections, list(screens))


@pytest.mark.parametrize("version", VERSIONS)
def test_a_file_of_each_version_rebuilds(version: int) -> None:
    data = _file(version, _screen(version, _object("TxPushButton", _FIRST, _STREAM, b"\x02")))
    container = parse_container(data, MICRO)
    assert container.version == version
    assert len(container.sections) == 9
    assert format_container(container, MICRO) == data
    project = parse_project(data, MICRO)
    assert project.screens[0].objects == (
        ObjectRecord(
            "PushButton",
            (1, 2, 30, 40),
            (*_PROPERTIES[:2], Property(0x9010, ((0, False), (1, True)))),
        ),
    )
    assert format_project(project, MICRO) == data


def test_the_checksum_of_a_file_is_checked() -> None:
    data = bytearray(_file(V4_51, _screen(V4_51)))
    data[len(data) - 1] ^= 1
    with pytest.raises(ValueError, match="checksum"):
        parse_container(bytes(data), MICRO)


def test_a_file_of_an_unknown_version_is_refused() -> None:
    data = _file(0x0423, _screen(V4_40))
    with pytest.raises(ValueError, match=r"version 4\.35 .* reads 4\.31, 4\.40 and 4\.51"):
        parse_container(data, MICRO)


def test_each_format_refuses_the_files_of_the_other() -> None:
    with pytest.raises(ValueError, match=r"version 4\.40 .* reads 6\.52 and 6\.80"):
        parse_container(_file(V4_40), EA9)
    with pytest.raises(ValueError, match=r"version 6\.52 .* reads 4\.31, 4\.40 and 4\.51"):
        parse_container(build(sections_6_52(), []), MICRO)
    with pytest.raises(ValueError, match=r"writes only 6\.52 files"):
        format_container(parse_container(_file(V4_40), MICRO))
    with pytest.raises(ValueError, match=r"writes only 4\.31, 4\.40 and 4\.51 files"):
        format_container(Container(tuple(sections_6_52()), ()), MICRO)
    with pytest.raises(ValueError, match=r"version 6\.52 saved the screen"):
        parse_screen(_screen(V6_52), MICRO)
    with pytest.raises(ValueError, match=r"version 4\.40 saved the screen"):
        parse_screen(_screen(V4_40))


def test_a_screen_of_the_other_format_is_not_written() -> None:
    screen = parse_screen(_screen(V4_40), MICRO)
    with pytest.raises(ValueError, match=r"version 4\.40 saved the screen"):
        format_screen(screen)


def test_a_part_from_a_newer_version_is_not_written() -> None:
    sections = (section0(V4_31), part("ATR", V4_51), *[None] * 7)
    with pytest.raises(ValueError, match=r"Section 1 was saved by version 4\.51.*a 4\.31 file"):
        format_container(Container(sections, ()), MICRO)


def test_bit_11_marks_an_array() -> None:
    assert parse_properties(_STREAM, MICRO) == _PROPERTIES
    assert format_properties(_PROPERTIES, MICRO) == _STREAM


def test_key_731_has_8_bit_indexes() -> None:
    data = b"\x31\x3f" + b"\x00\x05\x00" + b"\xfe\x06\x00" + b"\xff" + b"\0\0"
    properties = (Property(0xB731, ((0, 5), (254, 6))),)
    assert parse_properties(data, MICRO) == properties
    assert format_properties(properties, MICRO) == data
    with pytest.raises(ValueError, match="0 to 254"):
        format_properties((Property(0xB731, ((255, 5),)),), MICRO)


def test_a_property_that_the_format_cannot_hold_is_refused() -> None:
    with pytest.raises(ValueError, match="bit 15"):
        parse_properties(b"\x85\xb0\xff\0\0", MICRO)
    with pytest.raises(ValueError, match="cannot hold property 0x3885"):
        format_properties((Property(0x3885, 1),), MICRO)


@pytest.mark.parametrize("name", ["PushButton", "Tx", "TxGroup"])
def test_a_type_name_without_its_prefix_is_refused(name: str) -> None:
    with pytest.raises(ValueError, match=f"byte {_FIRST}: "):
        parse_screen(_screen(V4_40, _object(name, _FIRST, b"\0\0")), MICRO)


def test_a_group_has_no_prefix() -> None:
    head = b"EA-SCR  \0\0" + struct.pack("<H", V4_40) + bytes(288)
    child = ObjectRecord("Line", (0, 0, 5, 5), ())
    group = ObjectRecord("Group", (0, 0, 5, 5), (), (child,))
    screen = ScreenRecord(head, 1, "", "", bytes(11), (group,))
    data = format_screen(screen, MICRO)
    assert _text("Group") in data
    assert _text("TxLine") in data
    assert parse_screen(data, MICRO) == screen


def test_a_part_of_the_other_format_is_refused() -> None:
    ea9 = parse_container(gzip.decompress((PACKAGE / "base_t7cl.eap9.gz").read_bytes()))
    micro = parse_container(gzip.decompress((PACKAGE / "base_ea3_t4cl.mgp.gz").read_bytes()), MICRO)
    with pytest.raises(ValueError, match=r"Screen 1 is of version 4.51, .* an .mgp file"):
        format_container(Container(ea9.sections, micro.screens))
    mixed = (ea9.sections[0], *micro.sections[1:6], *ea9.sections[6:])
    with pytest.raises(ValueError, match=r"Section 1 is of version 4.51"):
        format_container(Container(mixed, ea9.screens))
    with pytest.raises(ValueError, match=r"Screen 1 is of version 6.52, .* an .eap9 file"):
        format_container(Container(micro.sections, ea9.screens), MICRO)
