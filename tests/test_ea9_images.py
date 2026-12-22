"""Tests of the section with the pictures, and of the PNG and BMP files that pycmore reads.

The tests build each section, PNG and BMP from their own bytes, without `pycmore.ea9._images`.
"""

from __future__ import annotations

import struct
import zlib
from dataclasses import replace
from pathlib import Path

import pytest

from pycmore.ea9 import _images
from pycmore.ea9._images import (
    MAX_SIDE,
    ImageSection,
    Picture,
    StoredPicture,
    add_pictures,
    color_number,
    decode_picture,
    drawn_size,
    format_images,
    parse_images,
    read_picture,
)

HEAD = b"EA-IMG  \0\0\x34\x06" + bytes(4) + b"\x09" + bytes(36) + bytes(range(1, 8))
RED, GREEN, BLUE, WHITE = (255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255)
# 3 x 2 pixels, each with another color.
COLORS = ((1, 2, 3), (4, 5, 6), (7, 8, 9), (10, 11, 12), (13, 14, 15), (16, 17, 18))
SMALL = Picture(3, 2, bytes(part for color in COLORS for part in color))


def header(
    width: int, height: int, bits: int, *, compression: int = 0, size: int = 0, colors: int = 0
) -> bytes:
    fields = (40, width, height, 1, bits, compression, size, 0, 0, colors, colors)
    return struct.pack("<IiiHHIIiiII", *fields)


def section(*pictures: tuple[int, bytes], head: bytes = HEAD, end: bytes = bytes(4)) -> bytes:
    parts = [struct.pack("<HI", number, len(dib)) + dib for number, dib in pictures]
    return head + struct.pack("<H", len(pictures)) + b"".join(parts) + end


# The rows of SMALL from the bottom, as blue, green, red, each filled up to 12 bytes.
SMALL_ROWS = bytes(
    (12, 11, 10, 15, 14, 13, 18, 17, 16, 0, 0, 0, 3, 2, 1, 6, 5, 4, 9, 8, 7, 0, 0, 0)
)
DIB_24 = header(3, 2, 24, size=24) + bytes(12) + SMALL_ROWS
MASKS = bytes.fromhex("0000ff00 00ff0000 ff000000")
DIB_32 = (
    header(2, 1, 32, compression=3, size=8) + MASKS + bytes((3, 2, 1, 255)) + bytes((6, 5, 4, 255))
)
PALETTE = b"".join(bytes((n, 2 * n % 256, 255 - n, 0)) for n in range(256))
DIB_8 = header(3, 2, 8, size=8, colors=256) + PALETTE + bytes((0, 1, 2, 0, 3, 4, 255, 0))
DIB_4 = header(3, 1, 4, size=4, colors=16) + PALETTE[:64] + b"\x1f\x20\0\0"


# ---------------------------------------------------------------- the section


def test_each_part_of_a_section_goes_to_its_field() -> None:
    data = section((4, DIB_24), (2, DIB_32), (9, DIB_8), (7, DIB_4))
    parsed = parse_images(data)
    assert parsed == ImageSection(
        HEAD,
        (
            StoredPicture(4, DIB_24),
            StoredPicture(2, DIB_32),
            StoredPicture(9, DIB_8),
            StoredPicture(7, DIB_4),
        ),
    )
    assert [item.name for item in parsed.pictures] == ["<4>", "<2>", "<9>", "<7>"]
    assert format_images(parsed) == data


def test_the_pixels_of_each_form() -> None:
    pictures = [StoredPicture(1, dib).picture() for dib in (DIB_24, DIB_32, DIB_8, DIB_4)]
    assert pictures[0] == SMALL
    assert pictures[1] == Picture(2, 1, bytes((1, 2, 3, 4, 5, 6)))
    indexes = [(3, 4, 255, 0, 1, 2), (1, 15, 2)]  # The last row of a DIB is the top one.
    for picture, height, row in zip(pictures[2:], (2, 1), indexes, strict=True):
        expected = bytes(part for n in row for part in (255 - n, 2 * n % 256, n))
        assert picture == Picture(3, height, expected)


def test_a_section_with_no_pictures() -> None:
    data = section()
    assert len(data) == 66
    assert format_images(parse_images(data)) == data


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"EA-PRJ  " + section()[8:], "starts with 'EA-IMG  '"),
        (section()[:61], "byte 61: the section with the pictures is cut off"),
        (section((4, DIB_24))[:66], "byte 66: the section with the pictures is cut off"),
        (section((4, DIB_24))[:-30], "picture 4 ends past the end"),
        (section((4, DIB_24), end=bytes(5)), "5 bytes follow the last picture"),
        (section((4, DIB_24), end=b"\0\0\0\x01"), "4 bytes follow the last picture"),
        (section((4, DIB_24), (4, DIB_8)), "Two pictures have the number 4"),
        (section((4, DIB_24 + b"\0")), "Picture 4 has 77 bytes. Its header says 76"),
        (section((4, DIB_24[:30])), "ends inside its header"),
        (
            section((4, header(3, 2, 24, size=24) + b"\x01" + bytes(11) + SMALL_ROWS)),
            "masks that pycmore does not know",
        ),
        (section((4, header(3, 2, 8, compression=1, size=8, colors=256))), "the compression 1"),
        (section((4, header(3, 2, 16, size=16))), "16 bits for a pixel"),
        (section((4, header(0, 2, 24))), "0 x 2 pixels"),
    ],
)
def test_a_section_of_another_form_is_refused(data: bytes, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        parse_images(data)


def test_a_stored_picture_can_be_larger_than_the_limit() -> None:
    row = bytes((MAX_SIDE + 1) * 3 + 1)
    data = section((4, header(MAX_SIDE + 1, 1, 24, size=len(row)) + bytes(12) + row))
    assert format_images(parse_images(data)) == data
    with pytest.raises(ValueError, match="A side must have 1 to 2048"):
        parse_images(data).pictures[0].picture()


def test_a_section_must_be_bytes() -> None:
    with pytest.raises(TypeError, match="as bytes, not as bytearray"):
        parse_images(bytearray(section()))  # ty: ignore[invalid-argument-type]


def test_a_picture_is_added_as_24_bits() -> None:
    data, numbers = add_pictures(section(), [SMALL])
    assert data == section((2, DIB_24))
    assert numbers == {SMALL: 2}


def test_a_picture_never_gets_the_number_1() -> None:
    """C-more 9.03 shows nothing for the picture `<1>`, so the equal picture 1 is not used."""
    data, numbers = add_pictures(section((1, DIB_24)), [SMALL])
    assert numbers == {SMALL: 2}
    assert data == section((1, DIB_24), (2, DIB_24))


def test_equal_pictures_share_a_number() -> None:
    other = Picture(1, 1, bytes(RED))
    # Its pixels are those of SMALL, and only its objects know the transparent color.
    clear = replace(SMALL, transparent=COLORS[0])
    data, numbers = add_pictures(section((7, DIB_24), (3, DIB_8)), [other, SMALL, clear, other])
    assert numbers == {other: 8, SMALL: 7, clear: 7}
    stored = parse_images(data).pictures
    assert [item.number for item in stored] == [7, 3, 8]
    assert stored[2].picture() == other


def test_the_same_pixels_in_another_size_are_another_picture() -> None:
    wide, high = Picture(2, 1, bytes(6)), Picture(1, 2, bytes(6))
    assert add_pictures(section(), [wide, high])[1] == {wide: 2, high: 3}


def test_no_free_number_is_an_error() -> None:
    with pytest.raises(ValueError, match="65536. It must be 0 to 65535"):
        add_pictures(section((0xFFFF, DIB_8)), [SMALL])
    with pytest.raises(TypeError, match="Expected a Picture"):
        add_pictures(section(), ["pump.png"])  # ty: ignore[invalid-argument-type]


def test_the_number_of_a_color() -> None:
    assert color_number((1, 2, 3)) == 0x030201
    with pytest.raises(ValueError, match="each 0 to 255"):
        color_number((1, 2, 256))


@pytest.mark.parametrize(
    ("stretch", "keep_ratio", "size"),
    [
        (False, False, (3, 2)),
        (False, True, (3, 2)),
        (True, False, (50, 20)),
        (True, True, (30, 20)),
    ],
)
def test_the_drawn_size(stretch: bool, keep_ratio: bool, size: tuple[int, int]) -> None:
    assert drawn_size(SMALL, 50, 20, stretch=stretch, keep_ratio=keep_ratio) == size


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ((0, 1, b""), "0 x 1 pixels"),
        ((MAX_SIDE + 1, 1, b""), "A side must have 1 to 2048"),
        ((2, 1, bytes(5)), "has 6 bytes, not 5"),
        ((1, 1, bytes(3), (1, 2)), "The transparent color is"),
    ],
)
def test_a_picture_must_be_whole(arguments: tuple, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        Picture(*arguments)


# ---------------------------------------------------------------- PNG


def chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def png(
    width: int,
    height: int,
    bits: int,
    kind: int,
    rows: bytes,
    *more: tuple[bytes, bytes],
    interlaced: int = 0,
) -> bytes:
    """Return a PNG whose *rows* have their filter bytes already."""
    head = struct.pack(">IIBBBBB", width, height, bits, kind, 0, 0, interlaced)
    body = zlib.compress(rows)
    return b"".join(
        [
            b"\x89PNG\r\n\x1a\n",
            chunk(b"IHDR", head),
            *(chunk(*item) for item in more),
            # Two parts, as many programs write them.
            chunk(b"IDAT", body[:5]),
            chunk(b"IDAT", body[5:]),
            chunk(b"IEND", b""),
        ]
    )


def flat(*colors: tuple[int, ...]) -> bytes:
    return bytes(part for color in colors for part in color)


def test_a_png_with_24_bits() -> None:
    rows = b"\0" + flat(*COLORS[:3]) + b"\0" + flat(*COLORS[3:])
    assert decode_picture(png(3, 2, 8, 2, rows)) == SMALL


def _filtered(rows: list[bytes], step: int) -> bytes:
    """Return *rows* with the filters 0 to 4 in turn. This follows the text of the PNG standard."""
    out = bytearray()
    for n, row in enumerate(rows):
        above = rows[n - 1] if n else bytes(len(row))
        kind = n % 5
        out.append(kind)
        for i, value in enumerate(row):
            a = row[i - step] if i >= step else 0
            b = above[i]
            c = above[i - step] if i >= step else 0
            p = a + b - c
            # Python returns the first of the smallest, which is the order of the standard.
            paeth = min((a, b, c), key=lambda near, p=p: abs(p - near))
            out.append((value - (0, a, b, (a + b) // 2, paeth)[kind]) % 256)
    return bytes(out)


@pytest.mark.parametrize("kind", [2, 6])
def test_each_filter_of_a_png(kind: int) -> None:
    width, height, step = 9, 11, 3 if kind == 2 else 4
    colors = [((n * 37) % 256, (n * n) % 256, (255 - n * 11) % 256) for n in range(width * height)]
    pixels = [color if step == 3 else (*color, 255) for color in colors]
    rows = [flat(*pixels[n * width : (n + 1) * width]) for n in range(height)]
    found = decode_picture(png(width, height, 8, kind, _filtered(rows, step)))
    assert found == Picture(width, height, flat(*colors))


@pytest.mark.parametrize(
    ("bits", "row", "levels"),
    [
        (1, b"\0\xa0", (255, 0, 255)),
        (2, b"\0\x6c", (85, 170, 255)),
        (4, b"\0\x1f\x70", (17, 255, 119)),
        (8, b"\0\x05\x80\xff", (5, 128, 255)),
    ],
)
def test_a_gray_png(bits: int, row: bytes, levels: tuple[int, ...]) -> None:
    assert decode_picture(png(3, 1, bits, 0, row)) == Picture(
        3, 1, flat(*((n, n, n) for n in levels))
    )


@pytest.mark.parametrize(
    ("bits", "row"), [(1, b"\0\x40"), (2, b"\0\x10"), (4, b"\0\x01\x00"), (8, b"\0\0\x01\0")]
)
def test_a_png_with_a_palette(bits: int, row: bytes) -> None:
    data = png(3, 1, bits, 3, row, (b"PLTE", flat(RED, BLUE)))
    assert decode_picture(data) == Picture(3, 1, flat(RED, BLUE, RED))


@pytest.mark.parametrize(
    ("kind", "bits", "row", "more"),
    [
        (6, 8, flat((*RED, 255), (9, 9, 9, 0)), ()),
        (3, 8, b"\x01\0", ((b"PLTE", flat(GREEN, RED)), (b"tRNS", b"\0"))),
        (2, 8, flat(RED, GREEN), ((b"tRNS", bytes((0, 0, 0, 255, 0, 0))),)),
    ],
)
def test_clear_pixels_get_a_color_that_no_pixel_has(
    kind: int, bits: int, row: bytes, more: tuple[tuple[bytes, bytes], ...]
) -> None:
    pink = (255, 0, 255)
    found = decode_picture(png(2, 1, bits, kind, b"\0" + row, *more))
    assert found == Picture(2, 1, flat(RED, pink), pink)


def test_a_gray_png_with_clear_pixels() -> None:
    pink = (255, 0, 255)
    clear = (b"tRNS", b"\0\x01")
    found = decode_picture(png(3, 1, 2, 0, b"\0\x6c", clear))
    assert found == Picture(3, 1, flat(pink, (170,) * 3, WHITE), pink)
    found = decode_picture(png(2, 1, 8, 4, b"\0\x07\xff\x08\0"))
    assert found == Picture(2, 1, flat((7, 7, 7), pink), pink)


def test_the_transparent_color_is_never_the_color_of_a_pixel() -> None:
    row = b"\0" + flat((255, 0, 255, 255), (9, 9, 9, 0))
    found = decode_picture(png(2, 1, 8, 6, row))
    assert found == Picture(2, 1, flat((255, 0, 255), (255, 0, 254)), (255, 0, 254))


def test_a_partly_transparent_png_needs_a_background() -> None:
    data = png(3, 1, 8, 6, b"\0" + flat((200, 0, 0, 128), (9, 9, 9, 0), (1, 2, 3, 255)))
    with pytest.raises(ValueError, match="Pass background="):
        decode_picture(data)
    found = decode_picture(data, background=(0, 100, 255))
    assert found == Picture(3, 1, flat((100, 50, 127), (0, 100, 255), (1, 2, 3)))
    with pytest.raises(ValueError, match="background is"):
        decode_picture(data, background="white")  # ty: ignore[invalid-argument-type]


GOOD = png(1, 1, 8, 2, b"\0\x01\x02\x03")


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"GIF89a", "not a PNG and not a BMP"),
        (GOOD[:-1], "cut off"),
        (GOOD[:20], "cut off"),
        (GOOD[:30] + b"\xff" + GOOD[31:], "The checksum at byte 29 is wrong"),
        (png(1, 1, 16, 2, bytes(7)), "16 bits for each color"),
        (png(1, 1, 8, 2, bytes(4), interlaced=1), "interlaced"),
        (png(1, 1, 8, 5, bytes(4)), "color type 5"),
        (png(1, 1, 4, 2, bytes(4)), "color type 2 with 4 bits"),
        (png(1, 2, 8, 2, bytes(4)), "ends inside its pixels"),
        (png(1, 1, 8, 2, b"\x09\x01\x02\x03"), "Row 1 has the filter 9"),
        (png(1, 1, 8, 3, b"\0\x02", (b"PLTE", flat(RED, BLUE))), "not in the palette"),
        (png(1, 1, 8, 2, bytes(4), (b"acTL", bytes(8))), "has a acTL part"),
        (png(0, 1, 8, 2, bytes(4)), "0 x 1 pixels"),
        (png(MAX_SIDE + 1, 1, 8, 2, bytes(4)), "2049 x 1 pixels"),
        (png(1, 1, 8, 2, bytes(4), (b"tRNS", b"\0")), "transparent color is not valid"),
    ],
)
def test_a_png_that_pycmore_does_not_read(data: bytes, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        decode_picture(data)


# ---------------------------------------------------------------- BMP


def bmp(dib: bytes, gap: int) -> bytes:
    """Return a BMP file whose pixels start *gap* bytes after the start of *dib*."""
    return b"BM" + struct.pack("<IHHI", 14 + len(dib), 0, 0, 14 + gap) + dib


def test_a_bmp_with_24_bits() -> None:
    assert decode_picture(bmp(header(3, 2, 24) + SMALL_ROWS, 40)) == SMALL


def test_a_bmp_whose_first_row_is_the_top_one() -> None:
    rows = SMALL_ROWS[12:] + SMALL_ROWS[:12]
    assert decode_picture(bmp(header(3, -2, 24) + rows, 40)) == SMALL


@pytest.mark.parametrize(
    ("bits", "row"), [(1, b"\x40\0\0\0"), (4, b"\x01\0\0\0"), (8, b"\0\x01\0\0")]
)
def test_a_bmp_with_a_palette(bits: int, row: bytes) -> None:
    colors = bytes((0, 0, 255, 0)) + bytes((255, 0, 0, 0))
    data = bmp(header(3, 1, bits, colors=2) + colors + row, 48)
    assert decode_picture(data) == Picture(3, 1, flat(RED, BLUE, RED))


@pytest.mark.parametrize("fourth", [0, 255])
def test_a_bmp_with_32_bits(fourth: int) -> None:
    row = bytes((3, 2, 1, fourth, 6, 5, 4, fourth))
    assert decode_picture(bmp(header(2, 1, 32) + row, 40)) == Picture(2, 1, bytes(range(1, 7)))


def test_a_bmp_that_may_be_transparent_is_refused() -> None:
    row = bytes((3, 2, 1, 0, 6, 5, 4, 255))
    with pytest.raises(ValueError, match="Save it as a PNG"):
        decode_picture(bmp(header(2, 1, 32) + row, 40))


def test_a_bmp_with_alpha() -> None:
    # The header of version 4 has 108 bytes, with the four masks at byte 40.
    head = struct.pack("<I", 108) + header(2, 1, 32, compression=3)[4:] + MASKS
    head += struct.pack("<I", 0xFF000000)
    row = bytes((0, 0, 255, 255, 6, 5, 4, 0))
    data = bmp(head.ljust(108, b"\0") + row, 108)
    pink = (255, 0, 255)
    assert decode_picture(data) == Picture(2, 1, flat(RED, pink), pink)


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"BM\0", "cut off"),
        (bmp(header(3, 2, 24) + SMALL_ROWS[:-1], 40), "ends inside its pixels"),
        (bmp(header(3, 2, 24) + SMALL_ROWS, 10), "start inside its header"),
        (bmp(header(MAX_SIDE + 1, 1, 24) + SMALL_ROWS, 40), "2049 x 1 pixels"),
        (bmp(header(3, 2, 16) + SMALL_ROWS, 40), "16 bits for a pixel"),
        (bmp(header(3, 2, 8, compression=1, colors=2) + SMALL_ROWS, 40), "the compression 1"),
        (bmp(header(3, 1, 8, colors=1) + bytes(4) + b"\0\x01\0\0", 44), "not in the palette"),
        (bmp(header(3, 2, 8, colors=257) + SMALL_ROWS, 40), "257 colors"),
        (bmp(struct.pack("<I", 12) + bytes(40), 12), "header of 12 bytes"),
    ],
)
def test_a_bmp_that_pycmore_does_not_read(data: bytes, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        decode_picture(data)


# ---------------------------------------------------------------- files


def test_read_picture_names_the_file(tmp_path: Path) -> None:
    good, bad = tmp_path / "pump.png", tmp_path / "pump.gif"
    good.write_bytes(GOOD)
    bad.write_bytes(b"GIF89a")
    assert read_picture(good) == Picture(1, 1, b"\x01\x02\x03")
    with pytest.raises(ValueError, match=r"^'pump\.gif': The file is not a PNG"):
        read_picture(bad)
    with pytest.raises(FileNotFoundError):
        read_picture(tmp_path / "none.png")


def test_a_file_that_expands_too_far_is_cut_short() -> None:
    data = png(1, 1, 8, 2, bytes(50_000_000))
    assert decode_picture(data) == Picture(1, 1, bytes(3))


def test_the_limit_of_a_side_leaves_a_free_color() -> None:
    assert _images.MAX_SIDE**2 < 256**3
