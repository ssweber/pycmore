"""Tests of the section with the pictures, and of the PNG and BMP files that pycmore reads.

The tests build each section, PNG and BMP from their own bytes, without `pycmore.ea9._images`.
"""

from __future__ import annotations

import base64
import struct
import tracemalloc
import zlib
from dataclasses import replace

import pytest

from pycmore.ea9 import _images
from pycmore.ea9._container import MICRO
from pycmore.ea9._images import (
    MAX_SIDE,
    ImageSection,
    Picture,
    PictureFile,
    StoredPicture,
    add_pictures,
    color_number,
    data_address,
    decode_file,
    decode_picture,
    drawn_size,
    format_images,
    parse_images,
    placed,
    png_of,
    resampled,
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


def _long(dib: bytes, size: int) -> bytes:
    """Return *dib* with a header of *size* bytes that starts with the same fields."""
    return struct.pack("<I", size) + dib[4:40] + bytes(size - 40) + dib[40:]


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


def test_the_fourth_byte_of_a_stored_pixel_is_ignored() -> None:
    """C-more 9.03 draws such a pixel opaque, whatever its fourth byte is."""
    row = bytes((3, 2, 1, 0, 6, 5, 4, 128))
    for head in (header(2, 1, 32, compression=3) + MASKS, header(2, 1, 32) + bytes(12)):
        assert StoredPicture(4, head + row).picture() == Picture(2, 1, bytes(range(1, 7)))


def test_a_stored_pixel_must_be_in_the_palette() -> None:
    dib = header(1, 1, 8, colors=2) + PALETTE[:8] + b"\x02\0\0\0"
    with pytest.raises(ValueError, match="not in the palette"):
        StoredPicture(4, dib).picture()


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
        (section((4, _long(DIB_8, 44))), "header of 44 bytes"),
        (section((4, _long(DIB_8, 52))), "Picture 4 has a header of 52 bytes. It must have 40"),
        (
            section((4, header(3, 2, 24, size=24, colors=3) + bytes(12) + SMALL_ROWS)),
            "Picture 4 has 24 bits and a palette",
        ),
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


def test_the_section_of_a_micro_ends_after_the_last_picture() -> None:
    data = section((4, DIB_24), end=b"")
    stored = parse_images(data, MICRO)
    assert [item.number for item in stored.pictures] == [4]
    assert format_images(stored, MICRO) == data
    with pytest.raises(ValueError):
        parse_images(data)
    with pytest.raises(ValueError):
        parse_images(section((4, DIB_24)), MICRO)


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


def test_a_picture_that_the_editor_wrote_in_another_way_is_added_again() -> None:
    data = section((5, header(3, 2, 24) + bytes(12) + SMALL_ROWS))
    assert parse_images(data).pictures[0].picture() == SMALL
    assert add_pictures(data, [SMALL])[1] == {SMALL: 6}


def test_lower_numbers_are_used_when_the_highest_is_taken() -> None:
    more = [Picture(1, 1, bytes((n, 0, 0))) for n in range(3)]
    data = section((0xFFFE, DIB_8), (3, DIB_4))
    numbers = add_pictures(data, [SMALL, *more])[1]
    assert numbers == {SMALL: 0xFFFF, more[0]: 2, more[1]: 4, more[2]: 5}


def test_no_free_number_is_an_error() -> None:
    dib = header(1, 1, 24) + bytes(12) + bytes(4)
    data = section(*((n, dib) for n in range(2, 0x10000)))
    with pytest.raises(ValueError, match="no free number for another picture"):
        add_pictures(data, [SMALL])


def test_only_a_picture_can_be_added() -> None:
    with pytest.raises(TypeError, match="Expected a Picture"):
        add_pictures(section(), ["pump.png"])  # ty: ignore[invalid-argument-type]


def test_the_number_of_a_color() -> None:
    assert color_number((1, 2, 3)) == 0x030201
    with pytest.raises(ValueError, match="each 0 to 255"):
        color_number((1, 2, 256))


@pytest.mark.parametrize(
    ("own", "room", "rounded", "cut"),
    [
        # C-more 9.03 drew these two with the size in the last column.
        ((160, 120), (101, 90), (101, 76), (101, 75)),
        ((60, 40), (100, 80), (100, 67), (100, 66)),
        ((40, 60), (80, 100), (67, 100), (66, 100)),
        ((2000, 1), (50, 50), (50, 1), (50, 1)),
    ],
)
def test_cmore_cuts_a_part_of_a_pixel_and_the_editor_rounds_it(
    own: tuple[int, int], room: tuple[int, int], rounded: tuple[int, int], cut: tuple[int, int]
) -> None:
    picture = Picture(*own, bytes(3 * own[0] * own[1]))
    assert drawn_size(picture, *room, stretch=True, keep_ratio=True) == rounded
    assert drawn_size(picture, *room, stretch=True, keep_ratio=True, cut=True) == cut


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
    methods: tuple[int, int] = (0, 0),
    interlaced: int = 0,
) -> bytes:
    """Return a PNG whose *rows* have their filter bytes already."""
    head = struct.pack(">IIBBBBB", width, height, bits, kind, *methods, interlaced)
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
        (png(1, 1, 8, 2, bytes(4), (b"acTL", bytes(8))), "The PNG is animated"),
        (png(1, 1, 8, 2, bytes(4), (b"ABCD", b"")), "chunk 'ABCD' that pycmore does not know"),
        (png(1, 1, 8, 2, bytes(4), methods=(9, 0)), "compression method 9"),
        (png(1, 1, 8, 2, bytes(4), methods=(0, 64)), "filter method 64"),
        (png(0, 1, 8, 2, bytes(4)), "0 x 1 pixels"),
        (png(MAX_SIDE + 1, 1, 8, 2, bytes(4)), "2049 x 1 pixels"),
        (png(1, 1, 8, 2, bytes(4), (b"tRNS", b"\0")), "transparent color is not valid"),
    ],
)
def test_a_png_that_pycmore_does_not_read(data: bytes, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        decode_picture(data)


def chunks(*items: tuple[bytes, bytes]) -> bytes:
    return b"\x89PNG\r\n\x1a\n" + b"".join(chunk(*item) for item in items)


def head_of(kind: int, bits: int = 8) -> tuple[bytes, bytes]:
    return b"IHDR", struct.pack(">IIBBBBB", 1, 1, bits, kind, 0, 0, 0)


TWO = (b"PLTE", flat(RED, BLUE))
INDEX, COLOR, END = (
    (b"IDAT", zlib.compress(b"\0\x01")),
    (b"IDAT", zlib.compress(bytes(4))),
    (b"IEND", b""),
)


def test_other_chunks_between_the_known_ones() -> None:
    note = (b"tEXt", b"a\0b")
    data = chunks(head_of(3), note, TWO, note, (b"tRNS", b"\xff"), note, INDEX, note, END)
    assert decode_picture(data) == Picture(1, 1, flat(BLUE))
    # A PNG with 24 bits can suggest a palette, which changes no pixel.
    assert decode_picture(chunks(head_of(2), TWO, COLOR, END)) == Picture(1, 1, bytes(3))


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (chunks(head_of(3), TWO, TWO, INDEX, END), "PLTE chunk at byte 51 is repeated"),
        (chunks(head_of(3), head_of(3), TWO, INDEX, END), "IHDR chunk at byte 33 is repeated"),
        (chunks(TWO, head_of(3), INDEX, END), "PLTE chunk at byte 8 .* the wrong place"),
        (chunks(head_of(3), INDEX, TWO, END), "PLTE chunk .* the wrong place"),
        (chunks(head_of(3), (b"tRNS", b"\0"), TWO, INDEX, END), "PLTE chunk .* wrong place"),
        (chunks(head_of(3), TWO, INDEX, (b"tRNS", b"\0"), END), "tRNS chunk .* wrong place"),
        (chunks(head_of(2), COLOR, (b"tEXt", b"a\0b"), COLOR, END), "IDAT chunk .* wrong place"),
        (chunks(head_of(3), INDEX, END), "It has no palette"),
        (chunks(head_of(3), (b"PLTE", bytes(5)), INDEX, END), "Its palette has 5 bytes"),
        (chunks(head_of(3), (b"PLTE", b""), INDEX, END), "Its palette has 0 bytes"),
        (chunks(head_of(3, 1), (b"PLTE", bytes(9)), INDEX, END), "3 for each color, and 1 to 2"),
        (chunks(head_of(0), TWO, INDEX, END), "a palette, but its colors are gray"),
        (chunks(head_of(3), TWO, (b"tRNS", bytes(3)), INDEX, END), "transparent color is not"),
        (chunks(head_of(0), (b"tRNS", b"\x01\0"), INDEX, END), "transparent color is not valid"),
        (
            chunks(head_of(6), (b"tRNS", bytes(6)), (b"IDAT", zlib.compress(bytes(5))), END),
            "transparent color is not valid",
        ),
        (
            chunks(head_of(2), (b"IDAT", zlib.compress(bytes(8))), END),
            "do not end after 1 x 1 pixels",
        ),
        (
            chunks(head_of(2), (b"IDAT", zlib.compress(bytes(4))[:-4]), END),
            "do not end after 1 x 1 pixels",
        ),
    ],
)
def test_a_png_whose_parts_do_not_fit_together(data: bytes, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        decode_picture(data)


def test_a_picture_with_many_colors_needs_little_memory() -> None:
    width, height = 1024, 512
    pixels = b"".join(n.to_bytes(3, "big") for n in range(width * height))
    tracemalloc.start()
    try:
        assert _images._unused_color(pixels) == (255, 0, 255)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 24 * 2**20  # One byte for each of 2 ** 24 colors, and the pixels.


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


@pytest.mark.parametrize("size", [52, 56, 108, 124])
def test_a_bmp_with_a_longer_header(size: int) -> None:
    head = struct.pack("<I", size) + header(2, 1, 32, compression=3)[4:] + MASKS
    row = bytes((3, 2, 1, 255, 6, 5, 4, 255))
    data = bmp(head.ljust(size, b"\0") + row, size)
    assert decode_picture(data) == Picture(2, 1, bytes(range(1, 7)))


def test_a_gap_before_the_pixels_of_a_bmp() -> None:
    row = bytes((9, 8, 7, 255, 9, 8, 7, 255))
    masked = header(2, 1, 32, compression=3) + MASKS
    assert decode_picture(bmp(masked + row, 52)) == Picture(2, 1, bytes((7, 8, 9, 7, 8, 9)))
    assert decode_picture(bmp(masked + bytes(5) + row, 57)) == decode_picture(bmp(masked + row, 52))


@pytest.mark.parametrize("size", [6, 26])
def test_a_wrong_size_of_the_pixels_of_a_bmp_changes_nothing(size: int) -> None:
    """Some programs write the number of pixels there, and others count bytes at the end."""
    data = bmp(header(3, 2, 24, size=size) + SMALL_ROWS + bytes(2), 40)
    assert decode_picture(data) == SMALL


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


def _masked(*masks: int, size: int = 108) -> bytes:
    """Return a 32-bit BMP of 1 x 1 pixels with *masks* in a header of *size* bytes."""
    head = struct.pack("<I", size) + header(1, 1, 32, compression=3)[4:]
    head += struct.pack(f"<{len(masks)}I", *masks)
    return bmp(head.ljust(size, b"\0") + bytes(4), size)


MASKED = header(2, 1, 32, compression=3) + MASKS + bytes((9, 8, 7, 255, 9, 8, 7, 255))
INSIDE = "pixels start inside its header, its masks or its palette"


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (bmp(MASKED, 40), INSIDE),
        (bmp(MASKED, 44), INSIDE),
        (bmp(MASKED, 51), INSIDE),
        (bmp(header(1, 1, 8, colors=2) + bytes(12), 44), INSIDE),
        # Without a number of colors, a palette of 8 bits has 256.
        (bmp(header(1, 1, 8) + bytes(12), 48), INSIDE),
        (bmp(header(1, 1, 1) + bytes(12), 44), INSIDE),
        (bmp(header(1, 1, 24, colors=2) + bytes(12), 40), INSIDE),
        (bmp(_long(header(3, 2, 24), 64) + SMALL_ROWS, 64), "header of 64 bytes"),
        (bmp(header(3, 2, 24)[:12] + b"\x02" + header(3, 2, 24)[13:], 40), "2 color planes"),
        (_masked(0xFF, 0xFF00, 0xFF0000), "unusual masks"),
        (_masked(0xFF0000, 0xFF00, 0xFF, 0x7F000000), "unusual masks"),
        (b"BM\0", "cut off"),
        (bmp(header(3, 2, 24) + SMALL_ROWS[:-1], 40), "ends inside its pixels"),
        (bmp(header(3, 2, 24) + SMALL_ROWS, 10), "start inside its header"),
        (bmp(header(MAX_SIDE + 1, 1, 24) + SMALL_ROWS, 40), "2049 x 1 pixels"),
        (bmp(header(3, 2, 16) + SMALL_ROWS, 40), "16 bits for a pixel"),
        (bmp(header(3, 2, 8, compression=1, colors=2) + SMALL_ROWS, 40), "the compression 1"),
        (bmp(header(3, 1, 8, colors=1) + bytes(4) + b"\0\x01\0\0", 44), "not in the palette"),
        (
            bmp(header(3, 2, 8, colors=257) + SMALL_ROWS, 40),
            "257 colors. With 8 bits it can have at most 256",
        ),
        (bmp(struct.pack("<I", 12) + bytes(40), 12), "header of 12 bytes"),
    ],
)
def test_a_bmp_that_pycmore_does_not_read(data: bytes, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        decode_picture(data)


# ---------------------------------------------------------------- the file on an area


def _file(width: int, height: int, *pixels: tuple[int, int, int, int]) -> PictureFile:
    return decode_file(png(width, height, 8, 6, b"".join(
        b"\0" + flat(*pixels[at : at + width]) for at in range(0, len(pixels), width)
    )))  # fmt: skip


def test_a_file_keeps_how_opaque_each_pixel_is() -> None:
    file = _file(2, 1, (1, 2, 3, 255), (4, 5, 6, 77))
    assert file == PictureFile(2, 1, bytes(range(1, 7)), bytes((255, 77)))
    assert _file(1, 1, (1, 2, 3, 255)).alpha is None


def test_a_partly_clear_pixel_is_mixed_and_a_clear_one_stays_clear() -> None:
    file = _file(3, 1, (200, 100, 0, 128), (9, 9, 9, 0), (1, 2, 3, 255))
    # (200 * 128 + 50 * 127) / 255 is 125.3, and so on.
    assert file.on((50, 100, 255)) == Picture(
        3, 1, flat((125, 100, 127), (255, 0, 255), (1, 2, 3)), (255, 0, 255)
    )


def test_a_reduced_picture_has_the_mean_of_each_area() -> None:
    file = PictureFile(4, 2, flat(*((10 * n, n, 0) for n in range(8))))
    # The pixel at the left has the mean of 0, 1, 4 and 5.
    assert file.on((0, 0, 0), (2, 1)) == Picture(2, 1, flat((25, 3, 0), (45, 5, 0)))
    # Each pixel of the result covers one and a third pixels.
    row = PictureFile(4, 1, flat((90, 0, 0), (60, 0, 0), (30, 0, 0), (0, 0, 0)))
    assert row.on((0, 0, 0), (3, 1)).pixels[::3] == bytes((83, 45, 8))
    # In an enlarged picture, a pixel covers a part of one.
    assert row.on((0, 0, 0), (8, 1)).pixels[::3] == bytes((90, 90, 60, 60, 30, 30, 0, 0))


def test_a_clear_pixel_gives_no_color_to_a_reduced_picture() -> None:
    file = _file(4, 1, (200, 0, 0, 255), (0, 255, 0, 0), (7, 7, 7, 0), (8, 8, 8, 0))
    # Half of the first area is clear, so its color is half red and half the area below.
    assert file.on((0, 0, 100), (2, 1)) == Picture(
        2, 1, flat((100, 0, 50), (255, 0, 255)), (255, 0, 255)
    )


def test_a_resampled_picture_copies_whole_pixels() -> None:
    assert resampled(SMALL, 3, 2) == SMALL
    rows = [[COLORS[3 * y + x] for x in (0, 0, 1, 1, 2, 2)] for y in (0, 0, 1, 1)]
    assert resampled(SMALL, 6, 4).pixels == bytes(p for row in rows for color in row for p in color)


def test_a_placed_picture_is_cut_or_gets_clear_pixels() -> None:
    clear = replace(SMALL, transparent=COLORS[4])
    larger = placed(clear, 5, 3, (1, 1))
    assert (larger.width, larger.height) == (5, 3)
    # The pixel in the middle of the second row of SMALL has the transparent color.
    assert larger.alpha == bytes((0, 0, 0, 0, 0, 0, 255, 255, 255, 0, 0, 255, 0, 255, 0))
    assert larger.pixels[3 * 6 : 3 * 9] == SMALL.pixels[:9]
    cut = placed(SMALL, 2, 1, (-1, -1))
    assert cut.pixels == bytes((*COLORS[4], *COLORS[5]))


@pytest.mark.parametrize("alpha", [None, bytes((0, 255, 255, 0, 255, 255))])
def test_a_png_of_a_file_has_its_pixels(alpha: bytes | None) -> None:
    file = PictureFile(3, 2, SMALL.pixels, alpha)
    found = decode_file(png_of(file))
    assert (found.width, found.height, found.alpha) == (3, 2, alpha)
    assert found.pixels == file.pixels


def test_the_data_address_holds_the_picture() -> None:
    clear = replace(SMALL, transparent=COLORS[4])
    for picture in (SMALL, clear):
        start, _, data = data_address(picture).partition(",")
        assert start == "data:image/png;base64"
        file = decode_file(base64.b64decode(data, validate=True))
        assert (file.width, file.height, file.pixels) == (3, 2, SMALL.pixels)
        assert file.alpha == (None if picture is SMALL else b"\xff\xff\xff\xff\0\xff")


# ---------------------------------------------------------------- files


def test_a_file_that_expands_too_far_is_not_expanded() -> None:
    data = png(1, 1, 8, 2, bytes(50_000_000))
    tracemalloc.start()
    try:
        with pytest.raises(ValueError, match="do not end after 1 x 1 pixels"):
            decode_picture(data)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 2**20


def test_the_limit_of_a_side_leaves_a_free_color() -> None:
    assert _images.MAX_SIDE**2 < 256**3
