from __future__ import annotations

import gzip
import struct
from pathlib import Path

import pytest

from pycmore.ea9._container import (
    SLOTS,
    V6_52,
    V6_80,
    Container,
    checksum,
    format_container,
    parse_container,
)

from .ea9_bytes import HEADER_6_52, build, part, section0, sections_6_52


def _container() -> Container:
    return Container(tuple(sections_6_52()), (part("SCR"), b"odd"))


def _file() -> bytes:
    return build(sections_6_52(), [part("SCR"), b"odd"])


def _patched(data: bytes, pos: int, new: bytes) -> bytes:
    return data[:pos] + new + data[pos + len(new) :]


def test_checksum_is_the_xor_of_little_endian_words() -> None:
    assert checksum(b"") == 0
    assert checksum(b"\x01\x02\x04\x08") == 0x0A05
    assert checksum(b"\x01\x02\x04") == 0x0205


def _word_by_word(data: bytes) -> int:
    result = 0
    for (word,) in struct.iter_unpack("<H", data + b"\0" * (len(data) % 2)):
        result ^= word
    return result


def test_checksum_matches_a_loop_over_the_words() -> None:
    folder = Path(__file__).parent
    packed = sorted((folder.parent / "src" / "pycmore" / "ea9").glob("base_*.gz"))
    real = [gzip.decompress(path.read_bytes()) for path in packed]
    real.append((folder / "fixtures" / "cmore-micro" / "v4.51" / "fields.mgp").read_bytes())
    assert len(real) == 4
    # Every length up to 40, with bytes that have their high bits set, and words of all ones.
    made = [bytes((0xFF - 7 * i) % 256 for i in range(size)) for size in range(41)]
    made += [b"\xff" * size for size in (63, 64, 65, 4097)]
    for data in [*made, *real, *(each[:-1] for each in real)]:
        assert checksum(data) == checksum(bytearray(data)) == _word_by_word(data)


def test_reader_and_writer_match_the_built_file() -> None:
    assert parse_container(_file()) == _container()
    assert format_container(_container()) == _file()
    assert _container().version == V6_52
    assert SLOTS == {V6_52: 11, V6_80: 16}


def test_an_edited_container_reads_back() -> None:
    edited = Container(tuple(sections_6_52(section0(size=51))), (part("SCR"),) * 3)
    assert parse_container(format_container(edited)) == edited


def test_the_checksum_bytes_that_a_caller_passes_are_replaced() -> None:
    first = _patched(section0(), 30, b"\xaa\xbb")
    given = Container(tuple(sections_6_52(first)), ())
    assert format_container(given) == build(sections_6_52(), [])


def test_bytes_32_and_33_are_not_in_the_checksum() -> None:
    data = _file()
    at = 8 * 11 + 2 + 8 * 2 + 32
    changed = _patched(data, at, b"\x09\x50")
    assert parse_container(changed).sections[0] != parse_container(data).sections[0]


def test_a_6_80_file_is_read_and_not_written() -> None:
    sections: list[bytes | None] = [section0(V6_80), *[None] * 15]
    data = build(sections, [part("SCR", V6_80)], signature=bytes(64), summed=False)
    container = parse_container(data)
    assert container == Container(tuple(sections), (part("SCR", V6_80),))
    with pytest.raises(ValueError, match="writes only 6.52"):
        format_container(container)


@pytest.mark.parametrize("size", [0, 63, 65])
def test_a_6_80_file_has_64_bytes_after_its_last_part(size: int) -> None:
    data = build([section0(V6_80), *[None] * 15], [], signature=bytes(size), summed=False)
    with pytest.raises(ValueError, match=f"{size} bytes follow the last part"):
        parse_container(data)


def _empty_screen() -> bytes:
    data = build(sections_6_52(), [b""])
    return _patched(data, 8 * 11 + 2, bytes(8))


_FIRST = 8 * 11 + 2 + 16  # Where the first section of `_file()` starts.


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"", "byte 0: the file ends inside its header"),
        (b"\x00" * 7, "ends inside its header"),
        (b"\x00" * 200, "no section that starts with 'EA-PRJ  '"),
        (_patched(_file(), 0, struct.pack("<I", 0xFFFFFFFF)), "no section that starts"),
        (_patched(_file(), _FIRST + 10, b"\x00\x07"), "version 7.00 saved the file"),
        (_patched(_file(), 88, b"\x03\x00"), "a 6.52 header with 3 screens has 114 bytes"),
        (_patched(_file(), 4, struct.pack("<I", 33)), "byte 4: the first section has 33 bytes"),
        (_patched(_file(), 8, struct.pack("<I", 9)), "byte 8: a part should start at byte 146"),
        (_patched(_file(), 16, struct.pack("<I", 1000)), "byte 16: a part should start"),
        (_patched(_file(), 12, struct.pack("<I", 0xFFFFFFFF)), "ends past the end of the file"),
        (_empty_screen(), "screen slot 1 is empty"),
        (_file()[:-1], "ends past the end of the file"),
        (_file() + b"\0", "1 bytes follow the last part"),
        (_patched(_file(), len(_file()) - 1, b"e"), "the checksum is"),
        (_patched(_file(), _FIRST + 30, b"\xff\xff"), f"byte {_FIRST + 30}: the checksum is"),
    ],
)
def test_reader_refuses(data: bytes, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        parse_container(data)


def test_every_cut_of_a_file_is_refused() -> None:
    data = _file()
    for size in range(len(data)):
        with pytest.raises(ValueError):
            parse_container(data[:size])


def test_reader_wants_bytes() -> None:
    with pytest.raises(TypeError, match="Pass the file as bytes"):
        parse_container("text")  # ty: ignore[invalid-argument-type]


@pytest.mark.parametrize("sections", [[], [None] * 11, [b"EA-PRJ  "], [b"EA-ATR  " + bytes(40)]])
def test_a_container_needs_its_first_section(sections: list[bytes | None]) -> None:
    with pytest.raises(ValueError, match="The first section"):
        Container(tuple(sections), ())


def test_writer_wants_11_slots() -> None:
    with pytest.raises(ValueError, match="has 12"):
        format_container(Container((*sections_6_52(), None), ()))


@pytest.mark.parametrize("where", ["section", "screen"])
def test_writer_refuses_a_part_of_a_newer_editor(where: str) -> None:
    sections = sections_6_52()
    screens: tuple[bytes, ...] = ()
    if where == "section":
        sections[1] = part("ATR", V6_80)
    else:
        screens = (part("SCR", V6_80),)
    name = "Section 1" if where == "section" else "Screen 1"
    with pytest.raises(ValueError, match=f"^{name} was saved by version 6.80"):
        format_container(Container(tuple(sections), screens))
    # The reader does not check the parts.
    assert parse_container(build(sections, list(screens))).screens == screens


def test_writer_refuses_more_screens_than_the_count_holds() -> None:
    with pytest.raises(ValueError, match="at most 65535"):
        format_container(Container(tuple(sections_6_52()), (b"",) * 0x10000))


def test_the_header_of_the_helper_has_the_size_that_the_module_describes() -> None:
    assert struct.unpack_from("<I", build(sections_6_52(), []))[0] == HEADER_6_52
