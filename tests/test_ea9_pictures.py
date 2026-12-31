"""Tests of the pictures in `pycmore.ea9.kinds.pictures`. Each picture is drawn by a test."""

from __future__ import annotations

import base64
import random
import re
import warnings
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from enum import IntEnum
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import objects, project
from pycmore.ea9._blocks import LayoutError, LayoutWarning
from pycmore.ea9._draw import picture_room
from pycmore.ea9._images import Picture, PictureFile, decode_file, decode_picture, parse_images
from pycmore.ea9._object import Label
from pycmore.ea9._palette import PALETTE
from pycmore.ea9._panels import PANEL_4IN, PANEL_7IN
from pycmore.ea9._records import Property, parse_project
from pycmore.ea9._schema import (
    Alignment,
    ButtonAction,
    Condition,
    Frame,
    LabelAlignment,
    LabelPosition,
    SoundType,
)
from pycmore.ea9.build import (
    Panel,
    Screen,
    box,
    button,
    circle,
    column,
    grid,
    group,
    line,
    numeric_display,
    picture,
    picture_button,
    row,
    stack,
    text,
    when,
)
from pycmore.ea9.kinds import (
    AnimationBitmap,
    BitmapButton,
    DynamicBitmap,
    Image,
    MultiStateBitmap,
    OtherValue,
    StaticBitmap,
)
from pycmore.ea9.objects import Rect, Visibility
from pycmore.ea9.project import write_ea9
from pycmore.ea9.svg import to_svg
from pycmore.ea9.themes import BUTTONS, CLASSIC, PLANT_LIGHT, Colors, Theme
from pycmore.tags import Tag, TagDataType

from .ea9_reports import report
from .ea9_types import (
    COMMON,
    FONT,
    PICTURES,
    RECT,
    THEMES,
    check_field,
    check_fields_are_complete,
    check_round_trip,
    check_settings,
    screen_of,
)
from .test_ea9_images import png

RED, GREEN, BLUE = (200, 0, 0), (0, 128, 0), (0, 0, 200)
HALF = (200, 0, 0, 128)
CLEAR = (9, 9, 9, 0)
NO_COLOR = 255
ONE, TWO, THREE, FOUR = PICTURES
ALWAYS = [item for item in COMMON if item[0] in ("name", "locked", "description")]
SHOWN = [item for item in COMMON if item[0].startswith("visibility")]
FRAME = [item for item in COMMON if item[0] == "frame"]
# The dialog of a StaticBitmap does not have them.
VISIBLE = {
    "visibility.enabled": "VISIBLE",
    "visibility.tag": "VISIBLETAGID",
    "visibility.condition": "VISIBLECONDITION",
    "visibility.value": "VISIBLEVALUE",
}


def one_picture(group: str) -> list[Any]:
    return [
        ("picture", ONE, f"{group}/Image"),
        ("back_color", 7, f"{group}/Back Color"),
        ("back_effect", 18, f"{group}/Back Color effect"),
        ("stretch", True, f"{group}/Image Stretching/Stretch to Fit"),
        ("keep_ratio", True, f"{group}/Image Stretching/Lock Aspect Ratio"),
        ("alignment", Alignment.RIGHT, f"{group}/Alignment"),
        ("transparent", True, f"{group}/Transparent"),
        ("transparent_color", (1, 2, 3), f"{group}/Transparent/Transparent Color"),
        ("angle", -90, "General/Angle"),
        ("drawn_width", 31, "BITMAPSIZECX"),
        ("drawn_height", 32, "BITMAPSIZECY"),
    ]


def image_rows(field: str, shown: Picture, first: int) -> list[Any]:
    """Return the rows of the `Image` in *field*, whose values start with *first*."""
    group = f"{field.upper()} Bitmap"
    return [
        (f"{field}.picture", shown, f"{group}/Image"),
        (f"{field}.back_color", first, f"{group}/Back Color"),
        (f"{field}.stretch", True, f"{group}/Image Stretching/Stretch to Fit"),
        (f"{field}.keep_ratio", True, f"{group}/Image Stretching/Lock Aspect Ratio"),
        (f"{field}.transparent", True, f"{group}/Transparent"),
        (f"{field}.transparent_color", (first, 2, 3), f"{group}/Transparent/Transparent Color"),
    ]


ROWS: dict[type, list[Any]] = {
    StaticBitmap: [
        *[(p, v, "DESCRIPTION" if p == "description" else label) for p, v, label in ALWAYS],
        *((path, value, VISIBLE[path]) for path, value, _ in SHOWN),
        *one_picture("General"),
    ],
    AnimationBitmap: [
        *ALWAYS,
        *SHOWN,
        ("count", 1, "DYNARR_LENGTH"),
        *one_picture("General/Bitmap"),
    ],
    DynamicBitmap: [
        *COMMON,
        ("tag", "tag2", "General/Indicator Tag"),
        *image_rows("on", ONE, 5),
        *image_rows("off", TWO, 6),
    ],
    BitmapButton: [
        *COMMON,
        ("tag", "tag1", "General/Button Tag"),
        ("lamp", "tag2", "General/Indicator Tag"),
        ("action", ButtonAction.SET_OFF, "General/Object Type"),
        *image_rows("on", ONE, 5),
        *image_rows("off", TWO, 6),
        ("label.shown", True, "Label"),
        ("label.text", "Above", "Label/Text"),
        ("label.position", LabelPosition.BOTTOM, "Label/Position"),
        ("label.alignment", LabelAlignment.RIGHT, "Label/Alignment"),
        ("label.text_color", 103, "Label/Text Color"),
        ("label.back_color", 104, "Label/Back Color"),
        ("label.back_effect", 17, "Label/Back Color effect"),
        ("label.font", FONT, "Label/Font"),
        ("press_delay", True, "Option/Press Delay"),
        ("press_delay_seconds", 1.5, "Option/Press Delay/Value"),
        ("release_delay", True, "Option/Release Delay"),
        ("release_delay_seconds", 10, "Option/Release Delay/Value"),
        ("sound", SoundType.SOUND_LIBRARY, "Option/Sound/Sound Type"),
        ("password", True, "Password"),
    ],
    MultiStateBitmap: [
        *COMMON,
        ("tag", "tag2", "General/Tag Name"),
        ("count", 2, "DYNARR_LENGTH"),
        ("values", (3, 2**31 - 1), "BMPNUMBERARRAY"),
        ("pictures", (ONE, TWO), "BMPNAMEARRAY"),
        ("keep_ratio", (True, False), "BMPMAINTAINRATIOARRAY"),
        ("stretch", (False, True), "BMPSTRETCHARRAY"),
        ("back_colors", (5, 6), "BMPBACKCOLORARRAY"),
        ("transparent", (True, False), "BMPTRANSPARENTARRAY"),
        ("transparent_colors", ((1, 2, 3), (4, 5, 6)), "BMPTRANSPARENTCOLORARRAY"),
        ("other_value", OtherValue.LAST_PICTURE, "General/Non-programmed Bitmap Action"),
    ],
}
FIELDS = [
    pytest.param(cls, *item, id=f"{cls.__name__}-{item[0]}")
    for cls, rows in ROWS.items()
    for item in rows
]
_MOVES = """
    HIDE BITMAP MOVE DIRECTIONTYPE MOVETYPE SIZE SIZEXTAG SIZEYTAG ROTATION ROTATIONTYPE TURN
    ANIMESTYLE SIZEBASEPOINT ROTATIONBASEPOINT MOVEXTAGID MOVEYTAGID POINTTAGID SIZEXTAGID
    SIZEYTAGID ROTATIONTAGID MOVESCALEPLC1 MOVESCALEPLC2 SCALEXSIZEPLC1 SCALEXSIZEPLC2
    SCALEXSIZEDISPLAY1 SCALEXSIZEDISPLAY2 SCALEYSIZEPLC1 SCALEYSIZEPLC2 SCALEYSIZEDISPLAY1
    SCALEYSIZEDISPLAY2 SCALEROTATIONPLC1 SCALEROTATIONPLC2 SCALEROTATIONDISPLAY1
    SCALEROTATIONDISPLAY2 MOVEPOINT BMPSIZEARRAY
"""
_LABEL = """
    DISPLAYFRAME HIDE LABEL LABELALIGNMENT LABELPOSITION LABELFORECOLOR LABELBACKCOLOR LABELFONTID
    LABELBACKEFFECT LABELTEXT
"""
WITHOUT_A_FIELD: dict[type, str] = {
    StaticBitmap: _MOVES + "VISIBLEEDGE ASPECTLOCKCX ASPECTLOCKCY",
    AnimationBitmap: _MOVES
    + "EXTENSION BITMAPTAGID ASPECTLOCKCXARRAY ASPECTLOCKCYARRAY BMPNUMBERARRAY BMPNOTEARRAY",
    DynamicBitmap: _LABEL
    + "ONBMPALIGNMENT OFFBMPALIGNMENT ONBMPBACKEFFECT OFFBMPBACKEFFECT ASPECTLOCKCX ASPECTLOCKCY ASPECTLOCKCXON ASPECTLOCKCYON "
    "ONBMPSIZE OFFBMPSIZE",
    BitmapButton: """
        DISPLAYFRAME HIDE ONBMPALIGNMENT OFFBMPALIGNMENT ONBMPBACKEFFECT OFFBMPBACKEFFECT ASPECTLOCKCX ASPECTLOCKCY
        ASPECTLOCKCXON ASPECTLOCKCYON ONBMPSIZE OFFBMPSIZE INTERLOCK INTERLOCKCONDITION INTERLOCKTAGID
        INTERLOCKVALUE PASSWORDMASTER PASSWORDGROUP SOUNDNAME
    """,
    MultiStateBitmap: _LABEL
    + "NUMBERTYPE BITDATATYPE BMPALLOWSTRETCHARRAY BMPALIGNMENTARRAY BMPBACKEFFECTARRAY "
    "ASPECTLOCKCXARRAY ASPECTLOCKCYARRAY BMPSIZEARRAY BMPNOTEARRAY",
}


@pytest.mark.parametrize("cls", ROWS)
def test_every_field_has_a_row(cls: type) -> None:
    check_fields_are_complete(cls, ROWS[cls])


@pytest.mark.parametrize(("cls", "path", "value", "label"), FIELDS)
def test_a_field_writes_the_property_of_its_label(
    cls: type, path: str, value: Any, label: str
) -> None:
    check_field(cls, path, value, label)


@pytest.mark.parametrize("cls", ROWS)
def test_the_settings_agree_with_the_table(cls: type) -> None:
    check_settings(cls, set(WITHOUT_A_FIELD[cls].split()))


@pytest.mark.parametrize("cls", ROWS)
def test_an_object_reads_back_as_it_was_written(cls: type) -> None:
    check_round_trip(cls, ROWS[cls])


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"picture": "pump.png"}, "picture is 'pump.png'. Pass a Picture."),
        ({"picture": Picture(1, 1, bytes(3), (0, 0, 0))}, "Set transparent_color there."),
        ({"back_color": 128}, "back_color is 128. It must be 0 to 127, or 255 for no color."),
        ({"transparent_color": 0xFF00FF}, "Pass the red, green and blue of a color"),
        ({"transparent_color": (0, 0, 256)}, "Pass the red, green and blue of a color"),
    ],
)
def test_a_wrong_value_is_refused(fields: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=re.escape(message)):
        StaticBitmap("P", RECT, **fields)


# ---------------------------------------------------------------- the function


Draw = Callable[..., str]


@pytest.fixture
def draw(tmp_path: Path) -> Draw:
    """Return a function that draws a PNG and returns its path."""

    def write(name: str, width: int, height: int, *pixels: tuple[int, ...]) -> str:
        """Write the *pixels* row by row. The last one fills the rest."""
        wide = [pixel if len(pixel) == 4 else (*pixel, 255) for pixel in pixels]
        wide += [wide[-1]] * (width * height - len(wide))
        parts = [bytes(part for pixel in wide[at : at + width] for part in pixel)
                 for at in range(0, len(wide), width)]  # fmt: skip
        path = tmp_path / name
        path.write_bytes(png(width, height, 8, 6, b"".join(b"\0" + part for part in parts)))
        return str(path)

    return write


def added(fill: Callable[[], None], theme: Theme = PLANT_LIGHT) -> Any:
    """Return the last object that *fill* adds to a screen."""
    with Panel(PANEL_7IN, theme) as hmi, Screen(1, "Test", title_bar=False):
        fill()
    return hmi.screens[0].objects[-1]


def problems(fill: Callable[[], None]) -> tuple[str, ...]:
    with pytest.raises(LayoutError) as caught:
        added(fill)
    return caught.value.problems


def solid(width: int, height: int, color: tuple[int, int, int]) -> Picture:
    return Picture(width, height, bytes(color) * (width * height))


def test_a_file_gets_every_argument(draw: Draw) -> None:
    file = draw("pump 1.png", 30, 20, RED)
    settings = {"locked": True, "angle": 180, "alignment": Alignment.TOP_CENTER, "back_color": 7}

    obj = added(lambda: picture(file, grow=1, settings=settings))

    assert obj == StaticBitmap(
        "PI_pump_1",
        Rect(16, 16, 768, 448),
        picture=solid(30, 20, RED),
        back_color=7,
        alignment=Alignment.TOP_CENTER,
        angle=180,
        locked=True,
    )


def test_a_condition_makes_an_animation_bitmap(draw: Draw) -> None:
    file = draw("pump.png", 30, 20, RED)

    obj = added(lambda: picture(file, visible=when("Step", ">", 3), name="Pump"))

    # C-more drops the condition of a StaticBitmap.
    assert obj == AnimationBitmap(
        "Pump",
        obj.rect,
        picture=solid(30, 20, RED),
        back_color=NO_COLOR,
        visibility=Visibility(True, "Step", Condition.GREATER, 3),
    )
    assert (obj.rect.width, obj.rect.height) == (30, 20)


def test_a_tag_shows_a_picture_for_each_state(draw: Draw) -> None:
    on, off = draw("on.png", 30, 20, RED), draw("off.png", 40, 10, BLUE)

    obj = added(lambda: picture(tag="Run", on=on, off=off, visible="Ready"))

    assert obj == DynamicBitmap(
        "PI_Run",
        obj.rect,
        frame=0,
        tag="Run",
        on=Image(solid(30, 20, RED), NO_COLOR),
        off=Image(solid(40, 10, BLUE), NO_COLOR),
        visibility=Visibility(True, "Ready", Condition.EQUAL, 1),
    )
    # Both pictures fit.
    assert (obj.rect.width, obj.rect.height) == (40, 20)


def test_states_go_from_low_to_high_with_an_entry_for_each(draw: Draw) -> None:
    red, blue = draw("red.png", 30, 20, RED), draw("blue.png", 60, 20, CLEAR, BLUE)

    obj = added(lambda: picture(tag="Step", states={7: Path(blue), 0: red}, width=30))

    held = Picture(60, 20, bytes((255, 0, 255)) + bytes(BLUE) * 1199)
    assert obj == MultiStateBitmap(
        "PI_Step",
        obj.rect,
        frame=0,
        tag="Step",
        values=(0, 7),
        pictures=(solid(30, 20, RED), held),
        keep_ratio=(False, True),
        stretch=(False, True),
        back_colors=(NO_COLOR, NO_COLOR),
        transparent=(False, True),
        transparent_colors=((255, 255, 255), (255, 0, 255)),
        other_value=OtherValue.NOTHING,
    )
    assert (obj.rect.width, obj.rect.height) == (30, 20)


@pytest.mark.parametrize(
    ("options", "size", "stretch"),
    [
        ({}, (40, 20), None),
        ({"width": 20}, (20, 10), True),
        ({"height": 60}, (120, 60), True),
        ({"width": 40}, (40, 20), None),
        ({"width": 100, "height": 100}, (100, 100), True),
        ({"at": (0, 0, 80, 80)}, (80, 80), True),
        ({"at": (0, 0, 40, 80)}, (40, 80), None),
        # Only a size in the call makes a picture larger than its file.
        ({"grow": 1}, (768, 448), None),
    ],
)
def test_the_size_of_a_picture(
    draw: Draw, options: dict[str, Any], size: tuple[int, int], stretch: bool | None
) -> None:
    file = draw("pump.png", 40, 20, RED)

    obj = added(lambda: picture(file, **options))

    assert (obj.rect.width, obj.rect.height) == size
    assert (obj.stretch, obj.keep_ratio) == (stretch, stretch)
    assert obj.picture == solid(40, 20, RED)


def test_a_growing_picture_gets_smaller_in_a_small_space(draw: Draw) -> None:
    file = draw("pump.png", 40, 20, RED)

    def fill() -> None:
        with column(width=30, height=30):
            picture(file, grow=1)

    obj = added(fill)

    assert (obj.rect.width, obj.rect.height, obj.stretch, obj.keep_ratio) == (30, 30, True, True)


def test_a_picture_fits_inside_a_frame(draw: Draw) -> None:
    file = draw("pump.png", 40, 40, RED)

    obj = added(lambda: picture(tag="Run", on=file, off=file, settings={"frame": "raised"}))

    # C-more keeps a picture 10 pixels away from the edge in this frame.
    assert (obj.rect.width, obj.on.stretch, obj.on.keep_ratio) == (40, True, True)
    svg = to_svg(screen_of(obj), PANEL_7IN)
    assert '<image x="0" y="0" width="20" height="20"' in svg


def test_an_alignment_works_only_for_a_picture_with_its_own_size(draw: Draw) -> None:
    file = draw("pump.png", 40, 20, RED)
    settings = {"alignment": Alignment.TOP_LEFT}

    def in_a_small_space() -> None:
        with column(width=30, height=30):
            picture(file, grow=1, settings=settings)

    for fill in (
        lambda: picture(file, width=20, height=30, settings=settings),
        lambda: picture(file, width=80, visible="Run", settings=settings),
        in_a_small_space,
    ):
        errors, (problem,) = report(lambda: added(fill))  # noqa: B023
        assert errors == () and f"{__file__}:" in problem
        assert "settings['alignment'] has no effect there" in problem
        assert "pass grow=1 and no size, in a space of at least 40 x 20 pixels." in problem
    # The advice works.
    assert added(lambda: picture(file, grow=1, settings=settings)).alignment == Alignment.TOP_LEFT


def test_write_ea9_accepts_an_alignment_that_has_no_effect(
    draw: Draw, tmp_path: Path, without_jet: None
) -> None:
    """The panel has given a warning."""
    file = draw("pump.png", 40, 20, RED)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", LayoutWarning)
        with Panel(PANEL_4IN) as hmi, Screen(1, "Main", title_bar=False):
            picture(file, width=90, height=90, settings={"alignment": "top_left"})
    write_ea9(tmp_path / "p.eap9", hmi.screens, [])
    (written,) = parse_project((tmp_path / "p.eap9").read_bytes()).screens
    (record,) = [obj for obj in written.objects if obj.type_name == "StaticBitmap"]
    ids = {prop.path: prop.id for prop in StaticBitmap.SETTINGS}
    values = {item.id: item.value for item in record.properties}
    assert values[ids["stretch"]] and ids["alignment"] in values


@pytest.mark.parametrize("arguments", [("on", "off"), ("states",)])
def test_a_frame_needs_room_for_the_picture(draw: Draw, arguments: tuple[str, ...]) -> None:
    small, large = draw("small.png", 20, 40, RED), draw("large.png", 21, 40, RED)

    def fill(file: str) -> None:
        given: dict[str, Any] = {"states": {0: file}} if "states" in arguments else {}
        given = given or {"on": file, "off": file}
        picture(tag="Run", settings={"frame": "raised"}, **given)

    (problem,) = problems(lambda: fill(small))

    assert f"{__file__}:" in problem
    assert "is 20 x 40 pixels. Each side of the frame is 10 pixels wide" in problem
    assert "Make the object larger than 20 x 20 pixels, or remove the frame." in problem
    assert added(lambda: fill(large)).frame == 25


FILES = [
    png(width, height, 8, 2, (b"\0" + bytes(RED) * width) * height)
    for width, height in [
        (20, 20),
        (40, 250),
        (90, 60),
        (150, 40),
        (200, 280),
        (350, 120),
        (480, 260),
    ]
]
"""Pictures from small to more than half of the screen."""


@dataclass
class Item:
    """A picture of a random screen, or a block with such pictures."""

    add: Callable[..., Any]
    options: dict[str, Any]
    number: int = 0
    items: list[Item] = field(default_factory=list)

    def fill(self, growing: frozenset[int] = frozenset()) -> None:
        """Add the item to the open block. The pictures with the numbers *growing* have grow=1."""
        if not self.items:
            self.add(**self.options, **({"grow": 1} if self.number in growing else {}))
            return
        with self.add(**self.options):
            for item in self.items:
                item.fill(growing)


def random_picture(rng: random.Random, folder: Path, number: int) -> Item:
    """Return a picture that is often too large for its place. *number* is in each message."""
    files = [folder / f"p{number}.png", folder / f"p{number} 2.png"]
    for file in files:
        file.write_bytes(rng.choice(FILES))
    options: dict[str, Any] = {}
    if rng.random() < 0.2:
        options["grow"] = rng.randrange(1, 3)
    elif rng.random() < 0.25:
        options[rng.choice(["width", "height"])] = rng.randrange(20, 300)
    elif rng.random() < 0.1:
        options["at"] = (rng.randrange(300), rng.randrange(200), 50, 40)
    form = rng.choice(["file", "visible", "bit", "number"])
    if form in ("bit", "number"):
        states = {"on": files[0], "off": files[1]} if form == "bit" else {}
        options |= {"tag": f"p{number}", **(states or {"states": dict(enumerate(files))})}
        if rng.random() < 0.5:
            options["settings"] = {"frame": "raised"}
    else:
        options |= {"file": files[0]} | ({"visible": "Run"} if form == "visible" else {})
        if rng.random() < 0.3:
            options["settings"] = {"alignment": Alignment.TOP_LEFT}
    return Item(picture, options, number)


def random_items(
    rng: random.Random, folder: Path, numbers: Iterator[int], depth: int
) -> list[Item]:
    items = []
    for _ in range(rng.randrange(1, 4)):
        if depth == 3 or rng.random() > 0.4:
            items.append(random_picture(rng, folder, next(numbers)))
            continue
        block = rng.choice([row, column, grid, group])
        options: dict[str, Any] = {"columns": 2} if block is grid else {}
        options |= {"label": "Tank"} if block is group else {}
        if rng.random() < 0.4:
            options["width"] = rng.randrange(60, 600)
        if rng.random() < 0.4:
            options["height"] = rng.randrange(60, 300)
        items.append(Item(block, options, items=random_items(rng, folder, numbers, depth + 1)))
    return items


def test_an_object_gets_another_size_from_its_files(draw: Draw) -> None:
    file = draw("large.png", 600, 300, HALF, CLEAR, RED)
    decided = ("picture", "stretch", "keep_ratio", "transparent", "transparent_color")
    rect = Rect(5, 5, 300, 150)
    small = added(lambda: picture(file, width=100))

    changed = replace(small, rect=rect, **dict.fromkeys(decided))
    changed = PLANT_LIGHT.style(changed, "page")

    expected = added(lambda: picture(file, at=(5, 5, 300, 150)))
    assert small.picture != changed.picture
    assert changed == expected


def test_pycmore_reduces_a_large_picture(draw: Draw) -> None:
    file = draw("large.png", 600, 300, RED)

    small = added(lambda: picture(file, width=100))
    whole = added(lambda: picture(file))

    assert (small.picture, small.stretch) == (solid(100, 50, RED), None)
    assert (whole.picture, whole.stretch) == (solid(600, 300, RED), None)
    # The object still has the picture of the caller.
    assert small.source.files == (PictureFile(600, 300, bytes(RED) * 180_000),)


@pytest.mark.parametrize("theme", THEMES)
def test_a_partly_clear_pixel_gets_the_color_of_the_area_below(draw: Draw, theme: Theme) -> None:
    file = draw("pump.png", 2, 1, HALF, CLEAR)

    def mixed(back: int | None) -> tuple[int, ...]:
        assert back is not None
        behind = bytes.fromhex(PALETTE[back])
        return tuple((c * 128 + b * 127 + 127) // 255 for c, b in zip(RED, behind, strict=True))

    def in_a_group() -> None:
        with group("Tank"):
            picture(file)

    def on_a_box() -> None:
        box(at=(0, 0, 90, 90), role="success")
        picture(file, at=(10, 10, 2, 1))

    page = added(lambda: picture(file), theme)
    grouped = added(in_a_group, theme)
    boxed = added(on_a_box, theme)
    own = added(lambda: picture(file, settings={"back_color": 24}), theme)

    assert tuple(page.picture.pixels[:3]) == mixed(theme.label.back)
    assert tuple(grouped.picture.pixels[:3]) == mixed(theme.colors("panel").back)
    assert tuple(boxed.picture.pixels[:3]) == mixed(theme.colors("success").back)
    assert tuple(own.picture.pixels[:3]) == mixed(24)
    for obj in (page, grouped, boxed, own):
        assert obj.transparent is True
        assert obj.transparent_color == tuple(obj.picture.pixels[3:])


def test_a_picture_may_lie_behind_objects_but_not_over_a_control(draw: Draw) -> None:
    file = draw("pump.png", 200, 200, RED)

    def behind() -> None:
        picture(file, at=(0, 0, 200, 200))
        text("Tank", at=(20, 20, 100, 40))

    def over() -> None:
        button("Start", tag="Start", at=(20, 20, 100, 100))
        picture(file, at=(0, 0, 200, 200))

    assert added(behind).content.text == "Tank"
    errors, (found,) = report(lambda: added(over))
    assert errors == () and "place the picture" not in found
    assert "call picture() first, so that the picture lies behind" in found


# ---------------------------------------------------------------- wrong arguments


def test_a_wrong_file_is_named_with_what_to_do(tmp_path: Path, draw: Draw) -> None:
    (tmp_path / "pump.gif").write_bytes(b"GIF89a")
    (tmp_path / "cut.png").write_bytes(Path(draw("pump.png", 9, 9, RED)).read_bytes()[:50])

    def fill() -> None:
        picture(tmp_path / "none.png")
        picture(tmp_path)
        picture(tmp_path / "pump.gif")
        picture(tmp_path / "cut.png")
        picture("a\0b")
        picture(tag="Run", on=5, off=tmp_path / "off.png")  # ty: ignore[invalid-argument-type]
        picture(tag="Step", states={1: tmp_path / "one.png"})
        picture(tag="Run", on=tmp_path / "pump.gif", off=tmp_path / "cut.png")
        picture(tag="Step", states={7: tmp_path / "pump.gif"})

    found = problems(fill)

    path = repr(str(tmp_path))[1:-1]
    # `repr` doubles each backslash of a path on Windows.
    bad = rf"pycmore cannot use the file '{re.escape(path)}[\\/]+"
    expected = [
        rf"file is '.*\. There is no file '{re.escape(path)}.*none\.png'\. Pass the path of a PNG",
        r"file is '.* is a folder\. Pass the path of a PNG or BMP file\.",
        rf"file is '.*{bad}pump\.gif'\. The file is not a PNG and not a BMP\. Save the picture as",
        rf"file is '.*{bad}cut\.png'\. The PNG is cut off\.",
        r"file is 'a\\x00b'\. Pass the path of a PNG or BMP file\.",
        r"on is 5\. Pass the path of a PNG or BMP file\.",
        r"off is '.*There is no file '.*off\.png'",
        r"states\[1\] is '.*There is no file '.*one\.png'",
        rf"on is '.*{bad}pump\.gif'\. The file is not",
        rf"off is '.*{bad}cut\.png'\. The PNG is cut off",
        rf"states\[7\] is '.*{bad}pump\.gif'\. The file is not",
    ]
    assert len(found) == len(expected)
    for problem, pattern in zip(found, expected, strict=True):
        assert re.search(pattern, problem), problem
        assert f"{__file__}:" in problem


def test_a_file_that_cannot_be_read_is_named_in_full(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, draw: Draw
) -> None:
    file = draw("a picture with a long name.png", 2, 2, RED)

    def refuse(path: Path) -> bytes:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(Path, "read_bytes", refuse)
    (problem,) = problems(lambda: picture(file))

    assert f"The file {file!r} cannot be read: Permission denied. Pass the path of" in problem


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (
            {
                "tag": "Step",
                "states": {0: "FILE", 1: "FILE"},
                "settings": {"back_colors": (3,)},
            },
            "settings['back_colors'] is (3,). It has 1 color, and states= has 2 values. Pass a color",
        ),
        (
            {"tag": "Run"},
            "Pass file=, or tag=, on= and off=, or tag= and states=. This call has tag=",
        ),
        ({"tag": "Run", "on": "FILE"}, "This call has tag= and on=."),
        ({"tag": "Step", "states": {-1: "FILE"}}, "It has the value -1. Pass whole numbers from 0"),
        ({"tag": "Step", "states": {True: "FILE"}}, "It has the value True."),
        (
            {"file": "FILE", "settings": {"angle": 90}},
            "settings['angle'] is 90. The turned picture",
        ),
        ({"file": "FILE", "settings": {"stretch": True}}, "width= decides. Use width= instead."),
        ({"file": "FILE", "settings": {"transparent": True}}, "file= decides. Use file= instead."),
        (
            {"file": "FILE", "settings": {"visibility.enabled": True}},
            "Leave it out, and pass visible= instead.",
        ),
    ],
)
def test_wrong_arguments(draw: Draw, arguments: dict[str, Any], message: str) -> None:
    file = draw("pump.png", 9, 9, RED)

    def real(value: Any) -> Any:
        if isinstance(value, dict):
            return {key: real(item) for key, item in value.items()}
        return file if value == "FILE" else value

    (problem,) = problems(lambda: picture(**real(arguments)))

    assert message in problem


def test_a_value_of_states_can_be_a_member_of_an_int_enum(draw: Draw) -> None:
    class Step(IntEnum):
        FILL = 0
        HEAT = 1

    files = [draw("fill.png", 9, 9, RED), draw("heat.png", 9, 9, RED)]
    obj = added(lambda: picture(tag="Step", states=dict(zip(Step, files, strict=True))))

    assert [type(value) for value in obj.values] == [int, int]
    assert obj.values == (0, 1)


# ---------------------------------------------------------------- the project

BIT, NUMBER = Tag("Run", TagDataType.DISCRETE), Tag("Step", TagDataType.SIGNED_INT_16)
STATIC = StaticBitmap("P", RECT, picture=ONE, back_color=NO_COLOR)
MULTI = MultiStateBitmap(
    "P",
    RECT,
    tag="Step",
    values=(0, 1),
    pictures=(ONE, TWO),
    keep_ratio=(False, False),
    stretch=(False, False),
    back_colors=(NO_COLOR, NO_COLOR),
)


@pytest.fixture
def without_jet(monkeypatch: pytest.MonkeyPatch) -> None:
    """Let `write_ea9` leave the tags out of the database, so that it needs no Windows."""
    monkeypatch.setattr(project, "_system_tags", dict)
    monkeypatch.setattr(project, "_add_tags", lambda section, *_: section)


def stored(path: Path) -> dict[Picture, int]:
    images = parse_project(path.read_bytes()).sections[3]
    assert images is not None
    return {item.picture(): item.number for item in parse_images(images).pictures}


def test_the_project_has_each_picture_one_time(tmp_path: Path, draw: Draw) -> None:
    file, same = draw("pump.png", 30, 20, RED), draw("copy.png", 30, 20, RED)
    other = draw("tank.png", 20, 30, BLUE)
    with Panel(PANEL_7IN) as hmi:
        with Screen(1, "One"), row():
            picture(file)
            picture(same)
        with Screen(2, "Two"), row():
            picture(file, width=90)
            picture(other)

    write_ea9(tmp_path / "p.eap9", hmi.screens, [])

    assert stored(tmp_path / "p.eap9") == {solid(30, 20, RED): 2, solid(20, 30, BLUE): 3}
    records = [obj for s in parse_project((tmp_path / "p.eap9").read_bytes()).screens
               for obj in s.objects if obj.type_name == "StaticBitmap"]  # fmt: skip
    values = [{item.id: item.value for item in obj.properties} for obj in records]
    assert [v[0xE194] for v in values] == [((0, f"<{n}>"),) for n in (2, 2, 2, 3)]
    # The size that C-more draws.
    assert [(v[0x3458], v[0x3459]) for v in values] == [(30, 20), (30, 20), (90, 60), (20, 30)]


def test_a_screen_without_pictures_changes_no_picture_of_the_base(tmp_path: Path) -> None:
    write_ea9(tmp_path / "p.eap9", [objects.Screen(1, "Empty")], [])

    written = parse_project((tmp_path / "p.eap9").read_bytes())
    assert written.sections[3] == project._base().sections[3]


def problem_of(tmp_path: Path, obj: Any, *tags: Tag) -> str:
    with pytest.raises(ValueError) as caught:
        write_ea9(tmp_path / "p.eap9", [objects.Screen(1, "Test", (obj,))], tags or [BIT, NUMBER])
    return str(caught.value)


@pytest.mark.parametrize(
    ("obj", "message"),
    [
        (replace(STATIC, picture=None), "picture is None. Pass a Picture."),
        (
            replace(STATIC, keep_ratio=True),
            "keep_ratio is True. It has no effect, because the picture is not stretched. Set stretch",
        ),
        (
            replace(STATIC, transparent_color=(1, 2, 3)),
            "transparent_color is (1, 2, 3). It has no effect, because transparent is not True.",
        ),
        (
            replace(STATIC, visibility=Visibility(True, BIT.tag_name, Condition.EQUAL, 1.0)),
            "C-more drops the condition of this type, so the picture would always show.",
        ),
        (replace(STATIC, extra=(Property(0x2452, 1),)), "0x2452, TURN. C-more does not turn"),
        (replace(STATIC, extra=(Property(0x21FB, 16),)), "0x21fb, FRAME. C-more draws no frame"),
        (
            AnimationBitmap("P", RECT, picture=ONE, transparent=True),
            "transparent is True, and the transparent color is not set. The EA9 editor leaves out white",
        ),
        (
            AnimationBitmap("P", RECT, picture=ONE, count=3),
            "count is 3, and there is 1 picture. Remove count.",
        ),
        (DynamicBitmap("P", RECT, on=Image(ONE)), "tag is None. Pass a Discrete tag."),
        (
            DynamicBitmap("P", RECT, tag="Run"),
            "on.picture and off.picture are None. Pass a Picture for at least one",
        ),
        (
            DynamicBitmap("P", RECT, tag="Run", on=Image(ONE, keep_ratio=True)),
            "on.keep_ratio is True. It has no effect, because the picture is not stretched.",
        ),
        (
            DynamicBitmap("P", RECT, tag="Run", on=Image(ONE), off=Image(transparent=True)),
            "off.transparent is True. It has no effect, because there is no picture. Set the picture",
        ),
        (
            DynamicBitmap("P", RECT, tag="Run", on=Image(ONE), off=Image(stretch=True)),
            "off.stretch is True. It has no effect, because there is no picture. Set the picture",
        ),
        (
            DynamicBitmap("P", Rect(0, 0, 60, 18), frame=25, tag="Run", on=Image(ONE)),
            "frame is 'raised'. Each side of the frame is 10 pixels wide, so there is no room",
        ),
        (
            DynamicBitmap("P", RECT, tag="Run", on=Image(ONE, transparent_color=(1, 2, 3))),
            "on.transparent_color is (1, 2, 3). It has no effect",
        ),
        (replace(MULTI, tag=None), "tag is None. Pass a tag that holds a whole number."),
        (replace(MULTI, pictures=None), "pictures is None. Pass a Picture for each value."),
        (
            replace(MULTI, keep_ratio=(False, True)),
            "keep_ratio[1] is True. It has no effect, because the picture is not stretched.",
        ),
        (
            replace(MULTI, transparent=(True, False)),
            "transparent[0] is True, and the transparent color is not set.",
        ),
        (
            replace(MULTI, rect=Rect(0, 0, 18, 60), frame=25),
            "frame is 'raised'. Each side of the frame",
        ),
        (replace(MULTI, values=(1, 0)), "values is (1, 0). Sort the values from low to high"),
        (replace(MULTI, values=(1, 1)), "values is (1, 1). Sort the values from low to high"),
        (replace(MULTI, values=(1,)), "values has 1 entries, and there are 2 pictures."),
        (replace(MULTI, stretch=None), "stretch has 0 entries, and there are 2 pictures."),
        (replace(MULTI, transparent=(True,)), "transparent has 1 entries, and there are 2"),
        (replace(MULTI, count=1), "count is 1, and there are 2 pictures. Remove count."),
        (replace(MULTI, values=(0, 32768)), "values has 32768. The tag 'Step' is of the type"),
        (
            replace(MULTI, transparent_colors=((1, 2, 3), (1, 2, 3))),
            "It has no effect, because transparent is None.",
        ),
        (replace(MULTI, tag="Run"), "For a Discrete tag, pass on= and off= to picture"),
    ],
)
def test_the_project_refuses_what_does_not_work(
    tmp_path: Path, without_jet: None, obj: Any, message: str
) -> None:
    found = problem_of(tmp_path, obj)

    assert "\n" not in found
    assert message in found


@pytest.mark.parametrize(
    "obj",
    [
        # C-more leaves out white in a StaticBitmap that names no color.
        replace(STATIC, transparent=True),
        # C-more reduced a picture of 2048 x 2048 pixels.
        replace(STATIC, picture=solid(513, 10, RED), stretch=True, keep_ratio=True),
    ],
)
def test_the_project_accepts_what_works(tmp_path: Path, without_jet: None, obj: Any) -> None:
    write_ea9(tmp_path / "p.eap9", [objects.Screen(1, "Test", (obj,))], [])
    assert list(stored(tmp_path / "p.eap9")) == [obj.picture]


def test_a_state_may_have_no_picture(tmp_path: Path, without_jet: None) -> None:
    obj = DynamicBitmap("P", RECT, frame=0, tag="Run", on=Image(ONE, NO_COLOR))
    write_ea9(tmp_path / "p.eap9", [objects.Screen(1, "Test", (obj,))], [BIT])
    assert list(stored(tmp_path / "p.eap9")) == [ONE]


# ---------------------------------------------------------------- the preview


def images(obj: Any, state: str = "off") -> list[Picture]:
    """Return the pictures of the preview, which has nothing else from outside."""
    svg = to_svg(screen_of(obj), PANEL_7IN, state=state)
    addresses = re.findall(r'href="([^"]*)"', svg)
    assert svg.count("href") == svg.count("<image ") == len(addresses)
    start = "data:image/png;base64,"
    assert all(address.startswith(start) for address in addresses)
    files = [base64.b64decode(a.removeprefix(start), validate=True) for a in addresses]
    return [decode_picture(file) for file in files]


def test_the_preview_shows_the_picture_of_the_state() -> None:
    both = DynamicBitmap("P", RECT, frame=0, tag="tag1", on=Image(ONE), off=Image(TWO))

    assert images(both, "on") == [ONE]
    assert images(both, "off") == [TWO]
    # The preview shows the lowest value in both states.
    assert images(MULTI, "on") == images(MULTI, "off") == [ONE]


def test_the_preview_leaves_the_clear_pixels_out() -> None:
    red, blue = bytes(RED), bytes(BLUE)
    shown = replace(STATIC, picture=Picture(2, 1, red + blue))

    (whole,) = images(shown)
    (clear,) = images(replace(shown, transparent=True, transparent_color=BLUE))

    assert whole == Picture(2, 1, red + blue)
    assert clear.transparent == tuple(clear.pixels[3:])
    assert clear.pixels[:3] == red


@pytest.mark.parametrize(
    ("fields", "place"),
    [
        ({}, 'x="85" y="35" width="30" height="20"'),
        ({"alignment": Alignment.TOP_LEFT}, 'x="0" y="0" width="30" height="20"'),
        ({"stretch": True}, 'x="0" y="0" width="200" height="90"'),
        ({"stretch": True, "keep_ratio": True}, 'x="32" y="0" width="135" height="90"'),
        # It would be 200 x 133.3 pixels. C-more cuts the part of a pixel off.
        (
            {"rect": Rect(10, 20, 200, 134), "stretch": True, "keep_ratio": True},
            'x="0" y="0" width="200" height="133"',
        ),
        # The picture is 25 and 15 pixels too large.
        ({"rect": Rect(10, 20, 5, 5)}, 'x="-12" y="-7" width="30" height="20"'),
        ({"angle": 90}, 'x="85" y="35" width="30" height="20"'),
    ],
)
def test_the_place_of_a_picture_in_the_preview(fields: dict[str, Any], place: str) -> None:
    obj = replace(STATIC, picture=solid(30, 20, RED), **fields)

    svg = to_svg(screen_of(obj), PANEL_7IN)

    size = f'width="{obj.rect.width}" height="{obj.rect.height}"'
    assert f'<svg x="10" y="20" {size}><image {place} ' in svg
    assert ('transform="rotate(90 110 65)"' in svg) == ("angle" in fields)
    assert "Not shown" not in svg


def test_a_state_without_a_picture_has_a_mark_in_the_preview() -> None:
    obj = DynamicBitmap("P", RECT, frame=0, tag="tag1", on=Image(ONE, 255), off=Image(None, 255))

    assert "Nothing to show" in to_svg(screen_of(obj), PANEL_7IN, state="off")
    assert "Nothing to show" not in to_svg(screen_of(obj), PANEL_7IN, state="on")


def test_a_picture_of_a_file_is_a_picture_file(draw: Draw) -> None:
    file = Path(draw("pump.png", 2, 1, HALF, CLEAR))
    assert decode_file(file.read_bytes()).alpha == bytes((128, 0))


# ---------------------------------------------------------------- the button


def buttons(fill: Callable[[], None], theme: Theme = PLANT_LIGHT, size: Any = PANEL_7IN) -> Any:
    """Return the last object that *fill* adds to a screen, and check that there is no warning."""
    with Panel(size, theme) as hmi, Screen(1, "Test", title_bar=False):
        fill()
    assert hmi.warnings == ()
    return hmi.screens[0].objects[-1]


def test_a_button_gets_every_argument(draw: Draw) -> None:
    on, off = draw("on.png", 70, 60, RED), draw("off.png", 60, 80, BLUE)
    settings = {
        "locked": True,
        "release_delay": 3,
        "sound": "beep",
        "label.position": "bottom",
        "on.back_color": 7,
    }

    obj = buttons(
        lambda: picture_button(
            tag="Start",
            lamp="Run",
            on=on,
            off=off,
            action="momentary_off",
            label="Pump",
            press_delay=2,
            settings=settings,
        )
    )

    assert obj == BitmapButton(
        "BB_Start",
        # The larger picture of both, a free pixel on each side, and the label with its frame.
        Rect(16, 16, 70 + 2 + 2, 80 + 2 + 23),
        frame=Frame.SIMPLE,
        tag="Start",
        lamp="Run",
        action=ButtonAction.MOMENTARY_OFF,
        on=Image(solid(70, 60, RED), 7),
        off=Image(solid(60, 80, BLUE), PLANT_LIGHT.secondary.back),
        label=Label(
            True,
            "Pump",
            position=LabelPosition.BOTTOM,
            text_color=PLANT_LIGHT.label.text,
            back_color=PLANT_LIGHT.label.back,
            font=PLANT_LIGHT.with_fonts().label_font,
        ),
        press_delay=True,
        press_delay_seconds=2,
        release_delay=True,
        release_delay_seconds=3,
        sound=SoundType.BEEP,
        locked=True,
    )


def test_a_button_with_one_file_shows_it_in_both_states(draw: Draw) -> None:
    obj = buttons(lambda: picture_button(draw("gear.png", 80, 70, RED), tag="Setup"))

    assert (obj.name, obj.tag, obj.lamp) == ("BB_Setup", "Setup", "Setup")
    assert obj.action == ButtonAction.MOMENTARY_ON
    assert obj.on.picture == obj.off.picture == solid(80, 70, RED)
    assert (obj.rect.width, obj.rect.height) == (82, 72)


def test_a_button_changes_its_color_as_a_plain_button_does(draw: Draw) -> None:
    file = draw("valve.png", 80, 70, HALF, CLEAR)
    pressed = Colors(15, 4)
    theme = replace(PLANT_LIGHT, pressed=pressed)

    own = buttons(lambda: picture_button(file, tag="Go"), theme)
    # This one gives a warning, because nothing on it changes.
    other = added(lambda: picture_button(file, tag="Go", lamp="Run"), theme)

    # The color says that the bit is on. With another bit, only its pictures say that.
    assert (own.on.back_color, own.off.back_color) == (pressed.back, theme.secondary.back)
    assert other.on.back_color == other.off.back_color == theme.secondary.back
    # A partly clear pixel is mixed with the color of its state.
    assert own.on.picture != own.off.picture
    assert other.on.picture == other.off.picture


@pytest.mark.parametrize("role", BUTTONS)
def test_a_button_has_the_color_of_its_role(draw: Draw, role: str) -> None:
    on, off = draw("on.png", 70, 60, RED), draw("off.png", 70, 60, HALF)
    obj = buttons(lambda: picture_button(tag="Go", lamp="Run", role=role, on=on, off=off))
    plain = buttons(lambda: button("Go", tag="Go", role=role))

    assert obj.on.back_color == obj.off.back_color == plain.off.back_color


def test_a_button_without_a_frame_is_the_bare_picture(draw: Draw) -> None:
    file = draw("gear.png", 70, 60, RED)
    obj = buttons(lambda: picture_button(file, tag="Go", settings={"frame": "none"}))

    assert (obj.rect.width, obj.rect.height) == (70, 60)
    assert obj.on.back_color == obj.off.back_color == NO_COLOR
    svg = to_svg(screen_of(obj), PANEL_7IN)
    assert svg.count("<rect") == to_svg(screen_of(), PANEL_7IN).count("<rect")

    # A theme without frames still gives the button the color of a button.
    plain = buttons(lambda: picture_button(file, tag="Go"), replace(PLANT_LIGHT, frame="none"))
    assert plain.on.back_color == PLANT_LIGHT.secondary.back


@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_4IN], ids=["7", "4"])
@pytest.mark.parametrize("theme", [PLANT_LIGHT, CLASSIC], ids=["simple", "raised"])
@pytest.mark.parametrize("label", [None, "Go", "Open the inlet valve"])
def test_a_button_has_room_for_its_picture_a_finger_and_its_label(
    draw: Draw, size: Any, theme: Theme, label: str | None
) -> None:
    for side in (20, 64, 150):
        file = draw(f"{side}.png", side, side, RED)
        obj = buttons(lambda: picture_button(file, tag="Go", label=label), theme, size)  # noqa: B023
        box = obj.pressed_box(obj.rect)
        assert min(box.width, box.height) >= 60
        assert not obj.off.stretch, "The picture does not have its own size."
        if side == 20 and label != "Open the inlet valve":
            assert (box.width, box.height) == (60, 60)


@pytest.mark.parametrize("label", [None, "Go"])
@pytest.mark.parametrize(("wide", "high"), [(20, 10), (70, 60), (300, 200), (600, 599)])
@pytest.mark.parametrize("side", [90, 91, 160])
def test_a_picture_leaves_the_line_of_a_thin_frame_free(
    draw: Draw, wide: int, high: int, side: int, label: str | None
) -> None:
    """C-more draws a picture over the line, also one that it stretches."""
    file = draw("gear.png", wide, high, RED)
    size: dict[str, Any] = {"width": side, "height": side}

    lamp = buttons(
        lambda: picture(tag="Run", on=file, off=file, settings={"frame": "simple"}, **size)
    )
    for obj in (lamp, buttons(lambda: picture_button(file, tag="Go", label=label, **size))):
        room = picture_room(obj.rect, obj.shown_frame(), obj.shown_label(), sunken=obj.SUNKEN)
        shown = obj.off.picture
        assert not obj.off.stretch
        assert max(room.width - shown.width, room.height - shown.height) >= 2
        assert min(room.width - shown.width, room.height - shown.height) == 2
        assert abs(shown.width / shown.height - wide / high) < 0.05


def test_a_wide_button_reduces_the_picture_to_what_its_frame_and_label_leave(draw: Draw) -> None:
    file = draw("large.png", 600, 600, RED)

    obj = buttons(lambda: picture_button(file, tag="Go", width=140, label="Go"), CLASSIC)

    # The raised frame is around the label, and around the button in it.
    left = obj.pressed_box(obj.rect)
    side = min(left.width - 2 * 8, left.height - 2 * 8 - 1)
    assert (obj.off.picture.width, obj.off.picture.height) == (side, side)


@pytest.mark.parametrize("height", [44, 59])
def test_a_small_button_gets_a_warning(draw: Draw, height: int) -> None:
    file = draw("gear.png", 32, 32, RED)
    errors, (warning,) = report(
        lambda: added(lambda: picture_button(file, tag="Go", height=height))
    )

    assert not errors
    assert f" x {height} pixels." in warning and "60 x 60 is recommended" in warning


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({}, "Pass file=, or on= and off=. This call has none of them."),
        ({"on": "A"}, "This call has on=."),
        ({"file": "A", "on": "A"}, "This call has"),
        ({"file": "no.png"}, "There is no file"),
        ({"file": "A", "tag": 5}, "tag is 5. Pass a Tag, or the name of a tag."),
        ({"file": "A", "lamp": ""}, "lamp is ''."),
        ({"file": "A", "action": "press"}, "action is 'press'."),
        ({"file": "A", "settings": {"password": True}}, "settings['password'] has no effect"),
        (
            {"file": "A", "action": "toggle", "settings": {"password": True}},
            "pycmore cannot set the password group of an object yet",
        ),
        (
            {"file": "A", "action": "toggle", "settings": {"release_delay": 2}},
            "settings['release_delay'] has no effect",
        ),
        ({"file": "A", "settings": {"sound": "sound_library"}}, "sound_library"),
        ({"file": "A", "settings": {"lamp": "Run"}}, "lamp"),
        ({"file": "A", "settings": {"on.stretch": True}}, "on.stretch"),
    ],
)
def test_wrong_arguments_of_a_button(draw: Draw, arguments: dict[str, Any], message: str) -> None:
    file = draw("a.png", 64, 64, RED)
    given: dict[str, Any] = {"tag": "Go"} | {
        k: file if v == "A" else v for k, v in arguments.items()
    }

    found = problems(lambda: picture_button(**given))

    assert any(message in problem for problem in found), found


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"lamp": None}, "lamp is None. Pass a Discrete tag."),
        ({"tag": None}, "tag is None. Pass a Discrete tag."),
        ({"release_delay": True}, "release_delay is True. It has no effect"),
        ({"on": Image(ONE, keep_ratio=True)}, "on.keep_ratio is True. It has no effect"),
        ({"extra": (Property(0x307B, 1),)}, "C-more drops the interlock of this object"),
    ],
)
def test_the_project_refuses_a_button_that_does_not_work(
    tmp_path: Path, without_jet: None, fields: dict[str, Any], message: str
) -> None:
    good: dict[str, Any] = {"tag": "Run", "lamp": "Run", "on": Image(ONE), "off": Image(TWO)}
    obj = BitmapButton("B", RECT, **(good | fields))

    assert message in problem_of(tmp_path, obj, Tag("Run", TagDataType.DISCRETE))


def test_an_object_over_a_button_gets_a_warning(draw: Draw) -> None:
    file = draw("gear.png", 64, 64, RED)

    def fill() -> None:
        picture_button(file, tag="Go", at=(0, 0, 100, 100))
        text("Go", at=(10, 10, 50, 24))

    errors, (warning,) = report(lambda: added(fill))
    assert not errors
    assert "overlaps picture_button" in warning


HERE, HALF_OF_IT, LESS = (0, 0, 100, 100), (50, 0, 100, 100), (51, 0, 100, 100)
QUIET = ((), ())


@pytest.fixture
def tank(draw: Draw) -> Any:
    """Return a function that adds a picture that shows a tag, unless the test passes other arguments."""
    file = draw("tank.png", 64, 64, RED)

    def add(tag: str = "Run", **options: Any) -> None:
        forms: dict[str, Any] = {
            "Run": {"on": file, "off": file},
            "Step": {"states": {0: file, 1: file}},
        }
        given: Any = {"at": HERE, **forms[tag], **options}
        picture(tag=tag, **given)

    return add


@pytest.mark.parametrize("lower", ["Run", "Step"])
@pytest.mark.parametrize("upper", ["Run", "Step"])
def test_a_picture_that_hides_the_state_of_another_one_gets_a_warning(
    tank: Any, lower: str, upper: str
) -> None:
    def fill(at: Any = HALF_OF_IT, **options: Any) -> None:
        tank(lower)
        tank(upper, at=at, **options)

    errors, (warning,) = report(lambda: added(fill))
    assert not errors
    assert re.search(rf"picture \({upper}\) .*overlaps picture \({lower}\) at ", warning)
    assert warning.endswith(
        " by 50 x 100 pixels. Both show a state, and this picture covers half of the other one or more. "
        "Move one of them. If both must stay there, set on_top=True on this picture and on each object that "
        "lies on it."
    )
    assert report(lambda: added(lambda: fill(on_top=True))) == QUIET
    assert report(lambda: added(lambda: fill(LESS))) == QUIET
    assert len(report(lambda: added(lambda: fill(HERE))).warnings) == 1


def test_pictures_that_never_show_together_hide_no_state(tank: Any) -> None:
    def bits(other: Any) -> None:
        tank(visible="Go")
        tank(visible=other)

    def steps() -> None:
        for step in range(3):
            tank(visible=when("Number", "==", step))

    assert report(lambda: added(lambda: bits(when("Go", "==", 0)))) == QUIET
    assert report(lambda: added(steps)) == QUIET
    assert len(report(lambda: added(lambda: bits("Go"))).warnings) == 1


def test_a_picture_in_one_stack_with_another_hides_no_state(tank: Any) -> None:
    def fill() -> None:
        with stack(at=HERE):
            tank(at=None, visible="Go")
            tank("Step", at=None)

    assert report(lambda: added(fill)) == QUIET


@pytest.mark.parametrize("block", [stack, row, column, partial(group, "")])
def test_the_advice_about_a_hidden_state_works_in_a_block(tank: Any, block: Any) -> None:
    stacked = block is stack
    size: Any = {"at": None} | ({} if stacked else {"width": 180, "height": 180})

    def upper(outer: bool = False, inner: bool = False, button_on_top: bool = False) -> None:
        tank("Step", at=(0, 0, 200, 200))
        with block(at=(0, 0, 200, 200), on_top=outer):
            tank(**size, on_top=inner)
        button("Go", tag="Go", at=(50, 50, 100, 80), on_top=button_on_top)

    def lower(**options: Any) -> None:
        with block(at=(0, 0, 200, 200)):
            tank(**size)
        tank("Step", at=(0, 0, 200, 200), **options)

    found = [each for each in report(lambda: added(upper)).warnings if "show a state" in each]
    (warning,) = found
    where = "the stack of this picture" if stacked else "this picture"
    assert f"set on_top=True on {where} and on each object that lies on it." in warning
    # The button lies on the picture, so it needs `on_top` too.
    after = report(lambda: added(lambda: upper(stacked, not stacked, True)))
    assert not after.errors
    assert not [each for each in after.warnings if "picture" in each and "overlaps" in each]

    if stacked:
        (warning,) = report(lambda: added(lower)).warnings
        # The stack could also hold a button, and `on_top` may not cover one.
        assert warning.endswith("or more. Move one of them.")
    if block in (row, column):
        (warning,) = report(lambda: added(lower)).warnings
        assert warning.endswith(
            "set on_top=True on this picture and on each object that lies on it."
        )
        assert report(lambda: added(lambda: lower(on_top=True))) == QUIET


def test_only_pictures_with_a_tag_get_the_warning_about_a_state(draw: Draw, tank: Any) -> None:
    file = draw("other.png", 64, 64, BLUE)
    clear: Any = {"fill": False}
    lowers: list[Callable[[], None]] = [
        lambda: picture(file, at=HERE),
        lambda: picture(file, visible="Go", at=HERE),
        lambda: box(tag="Go", at=HERE),
        lambda: box(settings=clear, visible="Go", at=HERE),
        lambda: line(tag="Go", at=HERE),
    ]
    uppers: list[Callable[[], None]] = [
        lambda: picture(file, visible="Fault", at=HERE),
        lambda: text("Pump", settings={"transparent": True}, at=HERE),
        lambda: box(settings=clear, at=HERE),
        lambda: circle(tag="Fault", at=HERE),
        lambda: button("Go", tag="Fault", at=HERE),
        lambda: numeric_display("", tag="Level", at=HERE),
    ]
    pairs = [(lower, upper) for lower in lowers for upper in [*uppers, tank]]
    pairs += [(tank, upper) for upper in uppers]
    for lower, upper in pairs:

        def fill(lower: Any = lower, upper: Any = upper) -> None:
            lower()
            upper()

        assert report(lambda fill=fill: added(fill)) == QUIET


def test_a_box_that_must_lie_behind_a_button_still_gets_that_advice() -> None:
    def fill() -> None:
        button("Go", tag="Go", at=(5, 5, 190, 110))
        box(settings={"fill": False}, visible="Fault", at=(0, 0, 200, 120))

    (warning,) = report(lambda: added(fill)).warnings
    assert warning.endswith("Or call box() first, so that the box lies behind.")
