"""Live test of `pycmore.ea9._images` against EA-PGM 9.03 on a hidden desktop.

The test makes a PNG and a BMP of its own and puts them into a project with two screens. One
picture is on both screens. `convert_ea9` converts the project to a `.cmpv`, the runner opens that
file, and `pycmore screenshot` saves its screens. Each pixel of a screenshot must have the color of
the picture there, and the color of the page everywhere else.

The test runs only with PYCMORE_LIVE=1, as tests/test_cli_live.py does.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from pycmore.ea9._container import Container, format_container, parse_container
from pycmore.ea9._images import Color, Picture, add_pictures, color_number, read_picture
from pycmore.ea9._palette import PALETTE
from pycmore.ea9._records import ObjectRecord, Property, format_screen, parse_screen
from pycmore.ea9._rect import Rect
from pycmore.ea9.cmpv import convert_ea9
from pycmore.ea9.objects import Caption, Screen, StaticText
from pycmore.ea9.project import write_ea9
from pycmore.ea9.themes import PLANT_LIGHT
from tests.test_cli_live import cli
from tests.test_cmore_runner import cd, cr
from tests.test_ea9_images import bmp, header, png

pytestmark = pytest.mark.cmore

PAGE = Rect(0, 0, 800, 480)
IMAGES = 3  # The section with the pictures.


def _tile(x: int, y: int) -> Color:
    """Return the color of a pixel of the 41 x 30 picture. No two of its pixels are equal."""
    return x * 6, y * 8, 255 - x * 3


def _ring(x: int, y: int) -> tuple[int, int, int, int]:
    """Return a pixel of the 37 x 23 picture: a green ring, and nothing around and inside it."""
    distance = ((x - 18) / 18) ** 2 + ((y - 11) / 11) ** 2
    return (20, 90, 40, 255) if 0.35 < distance < 0.95 else (0, 0, 0, 0)


def write_pictures(folder: Path) -> tuple[Path, Path]:
    """Write the opaque picture as a BMP and the one with clear pixels as a PNG."""
    tile, ring = folder / "tile.bmp", folder / "ring.png"
    rows = [bytes(p for x in range(41) for p in reversed(_tile(x, y))) + b"\0" for y in range(30)]
    tile.write_bytes(bmp(header(41, 30, 24) + b"".join(reversed(rows)), 40))
    lines = [b"\0" + bytes(p for x in range(37) for p in _ring(x, y)) for y in range(23)]
    ring.write_bytes(png(37, 23, 8, 6, b"".join(lines)))
    return tile, ring


def static_bitmap(name: str, rect: Rect, picture: Picture, number: int) -> ObjectRecord:
    """Return a StaticBitmap that shows the picture *number* in its own size at *rect*."""
    properties = [
        Property(0x61F6, name),
        Property(0xE194, ((0, f"<{number}>"),)),  # BMPNAMEARRAY
        Property(0xB118, ((0, 255),)),  # BMPBACKCOLORARRAY, 255 is no color.
        Property(0x3458, picture.width),  # BITMAPSIZECX
        Property(0x3459, picture.height),  # BITMAPSIZECY
    ]
    if picture.transparent is not None:
        properties += [
            Property(0x92D9, ((0, True),)),  # BMPTRANSPARENTARRAY
            Property(0x473C, color_number(picture.transparent)),  # ONTRANSPARENTCOLOR
        ]
    edges = (rect.x, rect.y, rect.right, rect.bottom)
    return ObjectRecord("StaticBitmap", edges, tuple(properties))


def test_cmore_shows_our_pictures_where_we_put_them(tmp_path: Path) -> None:
    tile, ring = (read_picture(path) for path in write_pictures(tmp_path))
    assert ring.transparent is not None
    places = {
        1: [("Tile", tile, Rect(60, 50, 41, 30)), ("Ring", ring, Rect(200, 90, 37, 23))],
        2: [("Tile again", tile, Rect(133, 71, 41, 30))],
    }
    page = PLANT_LIGHT.style(StaticText("Page", PAGE, content=Caption(text=" ")), "page")
    assert isinstance(page, StaticText)
    source, converted = tmp_path / "pictures.eap9", tmp_path / "pictures.cmpv"
    write_ea9(source, [Screen(number, f"Pictures {number}", (page,)) for number in places], [])
    base = parse_container(source.read_bytes())
    images = base.sections[IMAGES]
    assert images is not None
    images, numbers = add_pictures(images, [tile, ring, tile])
    assert sorted(numbers.values()) == [2, 3]
    screens = []
    for data, objects in zip(base.screens, places.values(), strict=True):
        record = parse_screen(data)
        added = [static_bitmap(name, rect, p, numbers[p]) for name, p, rect in objects]
        screens.append(format_screen(replace(record, objects=(*record.objects, *added))))
    sections = (*base.sections[:IMAGES], images, *base.sections[IMAGES + 1 :])
    source.write_bytes(format_container(Container(sections, tuple(screens))))

    out = tmp_path / "reopened"
    out.mkdir()
    owner = "live test of the pictures of an .eap9"
    with cd.CmoreLock(cd.default_lock_path(), owner) as lock:
        assert convert_ea9(source, converted).screens == tuple(places)
        with cd.cmore_session(owner, held=lock) as (desktop, pid):
            s = cr.Session(desktop, pid, out, cr.Settings())
            s.start()
            s.open(converted)
            code, shots = cli(desktop, "screenshot", "--all", str(out / "shots"), "--pid", str(pid))
            s.close()

    assert code == 0, shots
    assert page.content.back_color is not None
    back = bytes.fromhex(PALETTE[page.content.back_color])
    for shot, objects in zip(shots["screens"], places.values(), strict=True):
        found = read_picture(shot["path"])
        expected = [bytearray(back * found.width) for _ in range(found.height)]
        for _, picture, rect in objects:
            assert (rect.right, rect.bottom) <= (found.width, found.height)
            for y in range(picture.height):
                for x in range(picture.width):
                    at = 3 * (y * picture.width + x)
                    color = picture.pixels[at : at + 3]
                    if picture.transparent is None or color != bytes(picture.transparent):
                        start = 3 * (rect.x + x)
                        expected[rect.y + y][start : start + 3] = color
        size = 3 * found.width
        rows = [found.pixels[n * size : (n + 1) * size] for n in range(found.height)]
        wrong = [
            (x, y, tuple(rows[y][3 * x : 3 * x + 3]), tuple(expected[y][3 * x : 3 * x + 3]))
            for y in range(found.height)
            if rows[y] != expected[y]
            for x in range(found.width)
            if rows[y][3 * x : 3 * x + 3] != expected[y][3 * x : 3 * x + 3]
        ]
        assert not wrong, f"Screen {shot['screen']}: {len(wrong)} pixels, such as {wrong[:5]}."
