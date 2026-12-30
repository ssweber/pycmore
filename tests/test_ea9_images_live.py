"""Live test of `pycmore.ea9.build.picture` against EA-PGM 9.03 on a hidden desktop.

The test draws a BMP and two PNG files and puts them on screens with each form of `picture` and with
`picture_button`: one
file, a file for each state of a bit, and a file for each value of a number. `convert_ea9` converts
the project to a `.cmpv`, the runner opens that file, and `pycmore screenshot` saves its screens.

Then the test compares each picture with the preview of `to_svg`. A picture that C-more shows at its
own size must have the same pixels. C-more smooths a picture that it makes larger or smaller. Each
part of a color must then lie between the lowest and the highest one of the pixels around that place.
Next to a clear pixel it can be 2 of 255 outside. Probably C-more rounds when it mixes the picture with
what is behind it.

C-more's editor shows a `DynamicBitmap` for a bit that is off, and a `MultiStateBitmap` for the
value 0. So this test does not see the other states.

The test of C-more runs only with PYCMORE_LIVE=1, as tests/test_cli_live.py does. The other tests of
this file check the screens and the comparison, and need no C-more.
"""

from __future__ import annotations

import base64
import struct
import xml.etree.ElementTree as ElementTree
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import objects
from pycmore.ea9._draw import picture_room
from pycmore.ea9._images import Color, Picture, decode_picture
from pycmore.ea9._object import ProjectContents, StyledObject
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import Frame
from pycmore.ea9.build import (
    CLASSIC,
    PANEL_7IN,
    PLANT_DARK,
    PLANT_LIGHT,
    Panel,
    Screen,
    box,
    grid,
    group,
    picture,
    picture_button,
    row,
)
from pycmore.ea9.cmpv import convert_ea9
from pycmore.ea9.kinds import AnimationBitmap, DynamicBitmap, MultiStateBitmap, StaticBitmap
from pycmore.ea9.project import write_ea9
from pycmore.ea9.svg import to_svg
from pycmore.tags import Tag, TagDataType
from tests.test_cli_live import cli
from tests.test_cmore_runner import cd, cr
from tests.test_ea9_images import bmp, header, png
from tests.test_ea9_project_live import project_rows, tag_row, uses_of

BITMAPS = StaticBitmap | AnimationBitmap | DynamicBitmap | MultiStateBitmap
TAGS = [
    Tag("Run", TagDataType.DISCRETE),
    Tag("Ready", TagDataType.DISCRETE),
    Tag("Go", TagDataType.DISCRETE),
    Tag("Step", TagDataType.SIGNED_INT_16),
]
CONTENTS = ProjectContents({tag.tag_name: tag for tag in TAGS}, range(1, 7))

# ---------------------------------------------------------------- the pictures


def _tile(x: int, y: int) -> Color:
    """Return the color of a pixel of the 41 x 30 picture. No two of its pixels are equal."""
    return x * 6, y * 8, 255 - x * 3


def _valve(x: float, y: float) -> tuple[int, int, int, int]:
    """Return a pixel of the valve. *x* and *y* are 0 to 1.

    The valve is a ring, green on the left and blue on the right. It has a clear hole, nothing around
    it and partly clear edges.
    """
    distance = (2 * x - 1) ** 2 + (2 * y - 1) ** 2
    if not 0.12 < distance < 0.95:
        return 0, 0, 0, 0
    color = (20, 120, 40) if x < 0.5 else (30, 60, 200)
    return *color, 100 if distance < 0.2 or distance > 0.82 else 255


def _png(width: int, height: int) -> bytes:
    """Return the valve as a PNG with *width* x *height* pixels."""
    pixels = (
        [_valve((x + 0.5) / width, (y + 0.5) / height) for x in range(width)] for y in range(height)
    )
    lines = (b"\0" + b"".join(bytes(pixel) for pixel in line) for line in pixels)
    return png(width, height, 8, 6, b"".join(lines))


def write_files(folder: Path) -> tuple[Path, Path, Path]:
    """Write the opaque tile as a BMP, and the valve as a small and a large PNG."""
    tile, valve, large = folder / "tile.bmp", folder / "valve.png", folder / "large.png"
    rows = [bytes(p for x in range(41) for p in reversed(_tile(x, y))) + b"\0" for y in range(30)]
    tile.write_bytes(bmp(header(41, 30, 24) + b"".join(reversed(rows)), 40))
    valve.write_bytes(_png(64, 48))
    large.write_bytes(_png(600, 400))
    return tile, valve, large


# ---------------------------------------------------------------- the screens


def build_pictures(folder: Path) -> tuple[objects.Screen, ...]:
    """Return the screens of the project."""
    tile, valve, large = write_files(folder)
    with Panel(PANEL_7IN, PLANT_LIGHT) as light:
        with Screen(1, "One file"):
            with row():
                picture(tile)
                picture(valve)
                picture(valve, visible="Ready")
                picture(valve, width=30)
                picture(valve, width=160)
                picture(large, width=150)
            with row():
                with group("In a group"), row():
                    picture(valve)
                    picture(valve, width=30)
                    picture(valve, width=150, visible="Ready")
                    picture(large, width=100)
                picture(tile, width=100)
                picture(tile, width=21)
        with Screen(2, "States"):
            with row():
                picture(tag="Run", on=valve, off=tile)
                picture(tag="Run", on=tile, off=valve)
                picture(tag="Run", on=tile, off=valve, width=150)
                picture(tag="Run", on=tile, off=large, width=150)
                with group("In a group"):
                    picture(tag="Run", on=tile, off=valve, width=100)
            with row():
                picture(tag="Step", states={0: tile, 1: valve})
                picture(tag="Step", states={0: valve, 1: tile}, width=150)
                picture(tag="Step", states={3: tile, 0: large}, width=100)
                # The editor has the value 0, which is not in this list.
                picture(tag="Step", states={5: valve, 7: tile}, name="Nothing")
                with group("In a group"):
                    picture(tag="Step", states={0: valve, 1: tile}, width=30)
    with Panel(PANEL_7IN, PLANT_DARK) as dark, Screen(3, "On a box", title_bar=False):
        picture(valve, at=(20, 20, 64, 48))
        picture(valve, at=(100, 20, 200, 90))
        box(at=(20, 150, 500, 200), role="success")
        picture(valve, at=(40, 170, 64, 48))
        picture(valve, at=(120, 170, 200, 90))
        picture(large, at=(340, 170, 90, 60))
        picture(tag="Run", on=tile, off=valve, at=(40, 280, 32, 24))
    return (*light.screens, *dark.screens, *build_buttons(tile, valve, large))


def build_buttons(tile: Path, valve: Path, large: Path) -> tuple[objects.Screen, ...]:
    """Return a screen with buttons, one with each frame, and one with a picture in some frames."""
    with Panel(PANEL_7IN, PLANT_LIGHT) as light, Screen(4, "Buttons"):
        with row():
            picture_button(tile, tag="Go")
            picture_button(tag="Go", on=tile, off=valve, lamp="Run", label="Valve")
            picture_button(valve, tag="Go", width=150)
            picture_button(valve, tag="Go", settings={"frame": "none"})
            picture_button(
                tile, tag="Go", width=100, label="Below", settings={"label.position": "bottom"}
            )
            picture_button(tile, tag="Go", width=90, height=90)
        with row():
            for width in (30, 90, 91):
                options: dict[str, Any] = {"width": width, "settings": {"frame": "simple"}}
                picture(tag="Run", on=tile, off=tile, **options)
            picture_button(large, tag="Go", width=100, label="Large", role="stop")
    with Panel(PANEL_7IN, CLASSIC) as classic:
        with Screen(5, "Frames"), grid(7):
            for frame in Frame:
                picture_button(
                    tile, tag="Go", settings={"frame": frame}, width=90, height=90, name=frame.name
                )
        with Screen(6, "Raised"):
            with row():
                picture_button(valve, tag="Go")
                picture_button(large, tag="Go", width=100, label="Large")
                picture_button(tile, tag="Go", width=60, label="Two lines\nof text")
            with row():
                for frame in ("raised", "double", "3d4"):
                    picture(tag="Run", on=tile, off=tile, width=90, settings={"frame": frame})
    return (*light.screens, *classic.screens)


def pictures_of(page: objects.Screen) -> list[BITMAPS]:
    return [obj for obj in page.objects if isinstance(obj, BITMAPS)]


def is_empty(obj: object) -> bool:
    """Return True for an object that shows nothing in C-more's editor.

    The preview shows its first picture.
    """
    return isinstance(obj, MultiStateBitmap) and 0 not in (obj.values or ())


# ---------------------------------------------------------------- the comparison


class Expected:
    """The lowest and the highest value that each part of each pixel of a screen can have."""

    def __init__(self, svg: str) -> None:
        """Paint the areas and the pictures of the preview *svg*. This leaves the texts out."""
        root = ElementTree.fromstring(svg)
        self.width, self.height = int(root.attrib["width"]), int(root.attrib["height"])
        self.low = bytearray(3 * self.width * self.height)
        self.high = bytearray(self.low)
        for element in root.iter():
            kind = element.tag.rpartition("}")[2]
            if kind == "rect" and element.attrib.get("fill", "none") != "none":
                self.fill(_place(element), bytes.fromhex(element.attrib["fill"][1:]))
            elif kind == "svg" and element is not root:
                (image,) = element
                self.show(_picture_in(image), _place(image), _place(element))

    def fill(self, place: Rect, color: bytes) -> None:
        """Paint *place* with *color*."""
        start, end = max(0, place.x), min(self.width, place.right)
        for y in range(max(0, place.y), min(self.height, place.bottom)):
            at = 3 * (y * self.width + start)
            for plane in (self.low, self.high):
                plane[at : at + 3 * (end - start)] = color * (end - start)

    def show(self, shown: Picture, place: Rect, room: Rect) -> None:
        """Paint *shown* in the part of *room* that *place* names. C-more cuts off the rest."""
        clear = None if shown.transparent is None else bytes(shown.transparent)
        colors = [shown.pixels[at : at + 3] for at in range(0, len(shown.pixels), 3)]
        smoothed = (place.width, place.height) != (shown.width, shown.height)
        columns = [_near(x, place.width, shown.width) for x in range(place.width)]
        for down in range(place.height):
            rows = _near(down, place.height, shown.height)
            for across, near in enumerate(columns):
                x, y = place.x + across, place.y + down
                if not (0 <= x < room.width and 0 <= y < room.height):
                    continue
                at = 3 * ((room.y + y) * self.width + room.x + x)
                found = {colors[n * shown.width + m] for n in rows for m in near}
                # In a run, 136 pixels next to a clear one were 1 outside, and one was 2 outside. No
                # other pixel was.
                slack = 2 if smoothed and clear in found else 0
                if clear in found:
                    found.remove(clear)
                    found |= {bytes(self.low[at : at + 3]), bytes(self.high[at : at + 3])}
                for part, values in enumerate(zip(*found, strict=True)):
                    self.low[at + part] = max(0, min(values) - slack)
                    self.high[at + part] = min(255, max(values) + slack)

    def differences(self, found: Picture, place: Rect) -> list[tuple[int, int, bytes, bytes]]:
        """Return each pixel of *found* in *place* that is wrong.

        A pixel has its x, its y, its color and the lowest color that it can have.
        """
        result = []
        for y in range(place.y, place.bottom):
            for x in range(place.x, place.right):
                at, there = 3 * (y * self.width + x), 3 * (y * found.width + x)
                color = found.pixels[there : there + 3]
                low, high = self.low[at : at + 3], self.high[at : at + 3]
                if any(not a <= c <= b for a, c, b in zip(low, color, high, strict=True)):
                    result.append((x, y, color, bytes(low)))
        return result


def _place(element: ElementTree.Element) -> Rect:
    # A box with an edge starts at half a pixel.
    names = ("x", "y", "width", "height")
    x, y, width, height = (int(float(element.attrib[name])) for name in names)
    return Rect(x, y, width, height)


def _picture_in(image: ElementTree.Element) -> Picture:
    """Return the picture of an `image` element of the preview."""
    return decode_picture(base64.b64decode(image.attrib["href"].partition("base64,")[2]))


def _near(n: int, drawn: int, own: int) -> range:
    """Return the pixels of a side of *own* pixels that can color pixel *n* of the *drawn* ones."""
    if drawn == own:
        return range(n, n + 1)
    first, end = n * own // drawn, -(-(n + 1) * own // drawn)
    return range(max(0, first - 1), min(own, end + 1))


def expected_of(page: objects.Screen) -> Expected:
    """Return what C-more must show of *page*, from its preview."""
    seen = tuple(obj for obj in page.objects if not is_empty(obj))
    return Expected(to_svg(replace(page, objects=seen), PANEL_7IN))


def compared(page: objects.Screen, obj: BITMAPS) -> Rect:
    """Return the part of the screen that the test compares.

    If *obj* has a frame, that is the picture without what lies on the line of the frame.
    """
    if not obj.shown_frame():
        return obj.rect
    svg = ElementTree.fromstring(to_svg(replace(page, objects=(obj,)), PANEL_7IN))
    (room,) = (item for item in svg.iter() if item.tag.endswith("}svg") and item is not svg)
    (image,) = room
    (x, y), shown = (_place(room).x, _place(room).y), _place(image)
    assert min(shown.x, shown.y) >= 0
    left, top = max(x + shown.x, obj.rect.x + 1), max(y + shown.y, obj.rect.y + 1)
    right = min(x + shown.x + shown.width, obj.rect.right - 1)
    bottom = min(y + shown.y + shown.height, obj.rect.bottom - 1)
    return Rect(left, top, right - left, bottom - top)


def covered_lines(page: objects.Screen, found: Picture) -> list[str]:
    """Return a problem for each side of a frame Simple of *page* that has several colors in *found*.

    This leaves the corners out.
    """
    problems = []
    for obj in pictures_of(page):
        if obj.shown_frame() != Frame.SIMPLE:
            continue
        room = picture_room(obj.rect, Frame.SIMPLE, obj.shown_label(), sunken=obj.SUNKEN)
        across, down = range(room.x + 1, room.right - 1), range(room.y + 1, room.bottom - 1)
        sides = {
            "top": [(x, room.y) for x in across],
            "bottom": [(x, room.bottom - 1) for x in across],
            "left": [(room.x, y) for y in down],
            "right": [(room.right - 1, y) for y in down],
        }
        for side, line in sides.items():
            starts = (3 * (y * found.width + x) for x, y in line)
            colors = {found.pixels[start : start + 3].hex() for start in starts}
            if len(colors) != 1:
                some = sorted(colors)[:5]
                problems.append(f"Screen {page.number}: the {side} line of {obj.name} has {some}.")
    return problems


def wrong_pictures(page: objects.Screen, found: Picture) -> list[str]:
    """Return a problem for each picture of *page* that *found*, its screenshot, shows wrong."""
    expected, problems = expected_of(page), []
    assert (found.width, found.height) == (expected.width, expected.height)
    for obj in pictures_of(page):
        if pixels := expected.differences(found, compared(page, obj)):
            problems.append(
                f"Screen {page.number}, {type(obj).__name__} {obj.name}: {len(pixels)} of "
                f"{obj.rect.width * obj.rect.height} pixels are wrong, such as {pixels[:3]}."
            )
    return problems


# ---------------------------------------------------------------- the tests


def test_the_screens_have_each_case_of_a_picture(tmp_path: Path) -> None:
    pages = build_pictures(tmp_path)
    cases = set()
    for page in pages:
        for obj in page.objects:
            assert isinstance(obj, StyledObject)
            assert [*obj.problems(CONTENTS), *obj.ignored_problems()] == []
        for obj in pictures_of(page):
            if is_empty(obj):
                continue
            svg = ElementTree.fromstring(to_svg(replace(page, objects=(obj,)), PANEL_7IN))
            (image,) = [element for element in svg.iter() if element.tag.endswith("}image")]
            shown, drawn = _picture_in(image), _place(image).width
            assert obj.source is not None
            # The first file of a DynamicBitmap is the one for on.
            file = obj.source.files[1 if isinstance(obj, DynamicBitmap) else 0]
            size = "own" if drawn == file.width else "larger" if drawn > file.width else "smaller"
            if shown.width != file.width:
                size = "reduced by pycmore"
            cases.add((type(obj), size, shown.transparent is not None))
    for cls in (StaticBitmap, DynamicBitmap, MultiStateBitmap):
        assert cases >= {(cls, size, True) for size in ("larger", "smaller", "reduced by pycmore")}
        assert (cls, "own", False) in cases
    assert cases >= {(StaticBitmap, "larger", False), (StaticBitmap, "smaller", False)}
    assert cases >= {(cls, "own", True) for cls in (StaticBitmap, DynamicBitmap, AnimationBitmap)}
    assert (AnimationBitmap, "larger", True) in cases
    assert [obj.name for page in pages for obj in page.objects if is_empty(obj)] == ["Nothing"]


def test_the_comparison_finds_a_picture_that_is_missing_or_moved(tmp_path: Path) -> None:
    page = build_pictures(tmp_path)[2]
    expected = expected_of(page)

    def painted(objects: list[StyledObject]) -> Picture:
        """Return a picture of a screen with *objects* that has the lowest values."""
        found = expected_of(replace(page, objects=tuple(objects)))
        return Picture(found.width, found.height, bytes(found.low))

    objects = [obj for obj in page.objects if isinstance(obj, StyledObject)]
    whole = painted(objects)
    for obj in pictures_of(page):
        assert expected.differences(whole, obj.rect) == []
        without = painted([other for other in objects if other is not obj])
        assert len(expected.differences(without, obj.rect)) > 100
        aside = replace(obj, rect=replace(obj.rect, x=obj.rect.x + 3))
        moved = painted([aside if other is obj else other for other in objects])
        assert len(expected.differences(moved, obj.rect)) > 10


@pytest.mark.cmore
def test_cmore_shows_our_pictures_as_the_preview_does(tmp_path: Path) -> None:
    pages = build_pictures(tmp_path)
    source, converted = tmp_path / "pictures.eap9", tmp_path / "pictures.cmpv"
    write_ea9(source, pages, TAGS)
    out = tmp_path / "reopened"
    out.mkdir()
    owner = "live test of the pictures of an .eap9"
    with cd.CmoreLock(cd.default_lock_path(), owner) as lock:
        with cd.StartTurn(lock.path):
            assert convert_ea9(source, converted, timeout=cr.STEP_TIMEOUT).screens == tuple(
                page.number for page in pages
            )
        with cd.cmore_session(owner, held=lock) as (desktop, pid):
            s = cr.Session(desktop, pid, out, cr.Settings())
            s.start()
            s.open(converted)
            rows, _ = project_rows(desktop, pid, out / "tables.json")
            assert desktop.temp_folder is not None
            files = {p.name: p.read_bytes() for p in desktop.temp_folder.rglob("Scr*.kescr")}
            code, shots = cli(desktop, "screenshot", "--all", str(out / "shots"), "--pid", str(pid))
            s.close()

    assert code == 0, shots
    # C-more counts the uses of a tag, also that of `visible=`. The count does not show that the condition
    # is on. C-more also counted the tag of a text whose condition it had turned off.
    assert rows == [tag_row(tag, uses_of(list(pages), tag.tag_name)) for tag in TAGS]
    assert [shot["screen"]["number"] for shot in shots["screens"]] == [p.number for p in pages]
    problems = []
    for page, shot in zip(pages, shots["screens"], strict=True):
        found = decode_picture(Path(shot["path"]).read_bytes())
        problems += wrong_pictures(page, found) + covered_lines(page, found)
        for obj in pictures_of(page):
            rect = obj.rect
            stored = struct.pack("<4h", rect.x, rect.y, rect.right, rect.bottom)
            if stored not in files[f"Scr{page.number}.kescr"]:
                problems.append(f"Screen {page.number}: C-more moved {obj.name}.")
    assert not problems, "\n".join(problems)
