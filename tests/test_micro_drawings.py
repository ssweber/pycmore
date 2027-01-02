"""Tests of a `lamp` with a drawing of C-more Micro, and of the drawings that the preview finds.

No drawing here is one of AutomationDirect. `installed` writes a program folder with plain colored pictures.
"""

from __future__ import annotations

import re
import struct
import sys
import warnings
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any, get_args

import pytest

from pycmore.ea9 import _drawings, objects
from pycmore.ea9._drawings import Drawing, chosen_size, drawing_files, installed_drawing
from pycmore.ea9._fonts import Font
from pycmore.ea9._images import PictureFile, data_address, enlarged
from pycmore.ea9._object import Label
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import Frame, LabelPosition, ObjectStyle
from pycmore.ea9.kinds.lamps import GraphicIndicatorLight, IndicatorLight, LampLook, LampWord
from pycmore.ea9.kinds.pictures import DynamicBitmap
from pycmore.ea9.move import MoveError, move_screens
from pycmore.ea9.objects import StaticText
from pycmore.ea9.project import write_ea9
from pycmore.ea9.svg import to_svg
from pycmore.live._editors import EDITORS
from pycmore.live._programs import program_folder
from pycmore.screens import (
    PANEL_4IN,
    PANEL_7IN,
    PANEL_EA3_4IN,
    LayoutError,
    LayoutWarning,
    Panel,
    Popup,
    Screen,
    button,
    lamp,
    numeric_entry,
    picture,
    read_micro,
    row,
    screen_button,
    stack,
    when,
    write_micro,
    write_script,
)
from pycmore.tags import Tag, TagDataType

from .ea9_reports import warns, whole_texts
from .micro_candidates import micro_screen

# `conftest.py` replaces this function in each test.
MICRO_FOLDER = _drawings.micro_folder
BIT = Tag("CLAMP", TagDataType.DISCRETE)
windows = pytest.mark.skipif(sys.platform != "win32", reason="Tags need the Jet database.")
RED, BLUE, MAGENTA = (200, 0, 0), (0, 0, 200), (255, 0, 255)


def bmp(width: int, height: int, color: tuple[int, int, int], corner: Any = None) -> bytes:
    """Return a BMP file with 24 bits. *corner* is the color of its first pixel."""
    rows = [[color] * width for _ in range(height)]
    rows[0][0] = corner or color
    pad = b"\0" * (-3 * width % 4)
    pixels = b"".join(
        b"".join(bytes(reversed(c)) for c in row) + pad
        for row in reversed(rows)  # From the bottom.
    )
    head = struct.pack("<IiiHHIIiiII", 40, width, height, 1, 24, 0, len(pixels), 0, 0, 0, 0)
    return struct.pack("<2sIHHI", b"BM", 54 + len(pixels), 0, 0, 54) + head + pixels


INI = """[5]
Image = Any.dat
16 = Shut16.dat, Open16.dat
32=Shut32.dat,Open32.dat
[101]
30 = Lit.dat, Dark.dat
[110]
0 = Lit.dat, Dark.dat
[6]
16 = Missing.dat, ..\\..\\Open16.dat
32 = Broken.dat, Open32.dat
"""


@pytest.fixture
def installed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Write a program folder and let pycmore find it."""
    folder = tmp_path / "program"
    images = folder / "GraphicIndicatorLight" / "Image"
    images.mkdir(parents=True)
    (images.parent / "GraphicIndicatorLight.ini").write_text(INI, encoding="cp1252")
    for size in (16, 32):
        (images / f"Shut{size}.dat").write_bytes(bmp(size, size, RED))
        (images / f"Open{size}.dat").write_bytes(bmp(size, size, BLUE))
    (images / "Lit.dat").write_bytes(bmp(30, 30, RED, MAGENTA))
    (images / "Dark.dat").write_bytes(bmp(30, 30, BLUE, MAGENTA))
    (images / "Broken.dat").write_bytes(b"BM and nothing else")
    monkeypatch.setattr(_drawings, "micro_folder", lambda script="": folder)
    return folder


def drawn(size: Any = PANEL_EA3_4IN, **options: Any) -> Any:
    """Return the object of a call of `lamp`."""
    with Panel(size, tags=[BIT]) as hmi, Screen(1, "Fill", title_bar=False):
        add: Any = lamp
        add(**{"label": "Clamp", "tag": "CLAMP", "look": "lock", **options})
    return hmi.screens[0].objects[-1]


def test_each_word_of_look_has_its_style() -> None:
    assert get_args(LampWord) == tuple(look.name.lower() for look in LampLook)
    for look in LampLook:
        kind = ObjectStyle if look.name in ObjectStyle.__members__ else Drawing
        assert drawn(look=look.name.lower()).object_style is kind[look.name]


def test_a_call_with_every_argument_makes_this_object() -> None:
    made = drawn(
        name="Clamp lock",
        at=(8, 16, 156, 125),
        visible=when("CLAMP", "==", 0),
        settings={"frame": "double", "label.position": "bottom", "description": "Laser"},
    )
    assert isinstance(made, GraphicIndicatorLight)
    assert (made.name, made.tag, made.object_style) == ("Clamp lock", "CLAMP", 5)
    assert (made.rect, made.frame) == (Rect(8, 16, 156, 125), Frame.THREE_D_3)
    assert made.description == "Laser"
    assert (made.label.shown, made.label.text) == (True, "Clamp")
    assert made.label.position is LabelPosition.BOTTOM
    shows = made.visibility
    assert (shows.enabled, shows.tag, int(shows.condition), shows.value) == (True, "CLAMP", 0, 0)


@pytest.mark.parametrize(
    ("options", "said"),
    [
        ({"on": "Shut"}, "on is 'Shut'. look='lock' is a drawing without it. Leave it out."),
        ({"off": "Open"}, "off is 'Open'. look='lock' is a drawing without it. Leave it out."),
        (
            {"role": "danger"},
            "role is 'danger'. look='lock' is a drawing without it. Leave it out.",
        ),
        ({"settings": {"on.text_blink": True}}, "look='lock' does not have it. Leave it out."),
        ({"look": "locked"}, "Did you mean 'lock'?"),
        ({"look": 5}, "look is 5."),
    ],
)
def test_an_argument_without_an_effect_is_an_error(options: dict[str, Any], said: str) -> None:
    with pytest.raises(LayoutError) as error:
        drawn(**options)
    assert said in str(error.value)
    assert len(error.value.problems) == 1


@windows
def test_a_file_has_the_style_and_reads_back_the_same(tmp_path: Path) -> None:
    objects = tuple(
        GraphicIndicatorLight(
            f"Lamp {style}",
            Rect(4 + 58 * (n % 8), 4 + 40 * (n // 8), 54, 36),
            tag="CLAMP",
            object_style=style,
            frame=0,
        )
        for n, style in enumerate(Drawing)
    )
    path = tmp_path / "drawings.mgp"
    write_micro(path, [micro_screen(1, "Drawings", objects)], [BIT])
    project = read_micro(path)
    assert project.losses == ()
    assert project.screens[0].objects == objects


# What the simulator of an EA3-T4CL drew. Each row has the sizes of the files, the shorter side of the space, the
# size that it used, and whether it scaled the drawing.
LOCK, LAMP, FACE = (16, 20, 26, 32), (*range(30, 101, 10), 120, 240), (11, 15, 19, 22, 27, 32, 51)
CONTACT, CHICKEN = (10, 15, 30), (22, 25, 32)
SEEN = [
    *((LOCK, side, 16, False) for side in (12, 14, 16, 19)),
    *((LOCK, side, 32, False) for side in (32, 34, 38, 39)),
    *((LOCK, side, 32, True) for side in (40, 45, 60, 125)),
    *((LOCK, 8, 16, True), (LOCK, 25, 20, False), (LOCK, 31, 26, False)),
    *((LAMP, 16, 30, True), (LAMP, 29, 30, False), (LAMP, 39, 30, False), (LAMP, 40, 40, False)),
    *((LAMP, 59, 50, False), (LAMP, 95, 90, False), (LAMP, 101, 100, False)),
    *((LAMP, 119, 100, True), (LAMP, 121, 120, False), (LAMP, 139, 120, True)),
    *((LAMP, 241, 240, False), (LAMP, 250, 240, True)),
    *((FACE, 45, 32, False), (FACE, 50, 32, False), (FACE, 55, 51, False), (FACE, 60, 51, True)),
    *((CONTACT, 5, 10, False), (CONTACT, 14, 10, False), (CONTACT, 36, 30, False)),
    *((CONTACT, 39, 30, True), (CHICKEN, 19, 22, False), (CHICKEN, 39, 32, False)),
    *(((0,), 20, 0, True), ((0,), 54, 0, True)),
]


@pytest.mark.parametrize(("sizes", "side", "size", "scaled"), SEEN)
def test_c_more_takes_this_size(sizes: tuple[int, ...], side: int, size: int, scaled: bool) -> None:
    assert chosen_size(sizes, side) == (size, scaled)


def test_the_first_file_of_a_size_is_the_one_for_on(installed: Path) -> None:
    images = installed / "GraphicIndicatorLight" / "Image"
    assert drawing_files(Drawing.LOCK) == {
        16: (images / "Shut16.dat", images / "Open16.dat"),
        32: (images / "Shut32.dat", images / "Open32.dat"),
    }
    # A line cannot lead out of the folder.
    assert drawing_files(Drawing.CONTACT)[16][1] == images / "Open16.dat"
    assert drawing_files(Drawing.CHICKEN) == {}
    for on, color in ((True, RED), (False, BLUE)):
        found = installed_drawing(Drawing.LOCK, 32, on=on)
        assert found is not None
        assert found[0].pixels[:3] == bytes(color)


def test_the_preview_shows_the_installed_drawing(installed: Path) -> None:
    shape = GraphicIndicatorLight(
        "L", Rect(10, 20, 101, 60), tag="CLAMP", object_style=Drawing.LOCK, frame=0, micro=True
    )
    for state in ("on", "off"):
        svg = to_svg(micro_screen(1, "S", (shape,)), PANEL_EA3_4IN, state=state)
        found = installed_drawing(Drawing.LOCK, 60, on=state == "on")
        assert found is not None
        assert f'href="{data_address(found[0])}"' in svg
        # The largest size is 32, so C-more scales it to the height and centers it.
        assert '<svg x="10" y="20" width="101" height="60"><image x="20" y="0" width="60"' in svg
        assert ">lock</text>" not in svg


@pytest.mark.parametrize(("side", "sharp"), [(60, True), (32, False)])
def test_a_drawing_that_c_more_scales_has_no_mixed_colors(
    side: int, sharp: bool, installed: Path
) -> None:
    """In the simulator of an EA3-T4CL, each pixel of a scaled drawing had a color of the file."""
    shape = GraphicIndicatorLight(
        "L", Rect(0, 0, side, side), tag="CLAMP", object_style=Drawing.LOCK, frame=0, micro=True
    )
    svg = to_svg(micro_screen(1, "S", (shape,)), PANEL_EA3_4IN)
    assert ('image-rendering="pixelated"' in svg) is sharp


@pytest.mark.parametrize("style", [Drawing.LOCK, Drawing.CONTACT, Drawing.CHICKEN])
def test_the_preview_without_the_drawing_shows_the_word(
    style: Drawing, request: pytest.FixtureRequest
) -> None:
    if style is not Drawing.LOCK:
        # The file of the contact is broken or missing, and the program does not know the chicken.
        request.getfixturevalue("installed")
    for side in (40, 90):
        shape = GraphicIndicatorLight(
            "L", Rect(9, 9, side, side), tag="CLAMP", object_style=style, micro=True
        )
        svg = to_svg(micro_screen(1, "S", (shape,)), PANEL_EA3_4IN, state="on")
        assert f">{style.name.lower()}</text>" in svg
        assert "<image" not in svg
        assert not shape.text_flaws(micro=True)


def test_the_screen_shows_around_a_drawing_with_colors(installed: Path) -> None:
    def svg(**fields: Any) -> str:
        shape = GraphicIndicatorLight(
            "L", Rect(9, 9, 30, 30), tag="CLAMP", object_style=Drawing.GREEN_LAMP, micro=True
        )
        return to_svg(micro_screen(1, "S", (replace(shape, **fields),)), PANEL_EA3_4IN, state="on")

    white = '<rect x="9" y="9" width="30" height="30" fill="#ffffff"/>'
    assert white not in svg(frame=0)
    assert white in svg(frame=0, object_style=Drawing.LOCK)
    assert 'fill="#ffffff"' in svg(frame=16)
    assert 'fill="#ffffff"' in svg(frame=0, label=Label(shown=True, text="L"))


def test_a_lamp_that_is_too_small_gets_a_warning() -> None:
    shape = GraphicIndicatorLight(
        "L", Rect(0, 0, 40, 40), object_style=Drawing.LOCK, frame=0, micro=True
    )
    assert shape.size_warning(Rect(0, 0, 16, 40), touch=60) is None
    said = shape.size_warning(Rect(0, 0, 15, 40), touch=60)
    assert said is not None
    assert "Make it at least 16 x 40 pixels" in said


# Another panel gets a picture for each state


def built(size: Any = PANEL_4IN, **options: Any) -> list[Any]:
    """Return the objects of a call of `lamp`, without the page."""
    with Panel(size, tags=[BIT]) as hmi, Screen(1, "Fill", title_bar=False):
        add: Any = lamp
        add(**{"label": "Clamp", "tag": "CLAMP", "look": "lock", "name": "L", **options})
    return list(hmi.screens[0].objects[1:])


@windows
def test_a_cm5_gets_a_picture_and_a_text(installed: Path, tmp_path: Path) -> None:
    shows = when("CLAMP", "==", 0)
    shape, text = built(at=(8, 16, 160, 125), visible=shows, settings={"description": "Laser"})
    assert (type(shape), type(text)) == (DynamicBitmap, StaticText)
    assert (shape.name, shape.tag, shape.frame, shape.description) == ("L", "CLAMP", 0, "Laser")
    assert (text.name, text.content.text, text.frame) == ("L_Label", "Clamp", 0)
    # The two share the rectangle of the call, and hide together.
    assert (text.rect.x, text.rect.y, text.rect.width) == (8, 16, 160)
    assert shape.rect == Rect(8, text.rect.bottom, 160, 125 - text.rect.height)
    assert shape.visibility == text.visibility
    assert shape.visibility.enabled
    # The program folder has 32 pixels. pycmore makes each a square, so that C-more only reduces the picture.
    for image, color in ((shape.on, RED), (shape.off, BLUE)):
        assert (image.picture.width, image.picture.height) == (256, 256)
        assert set(zip(*[iter(image.picture.pixels)] * 3, strict=True)) == {color}
        assert (image.stretch, image.keep_ratio, image.transparent) == (True, True, None)
        assert image.back_color == 15
    write_ea9(tmp_path / "x.eap9", [objects.Screen(1, "S", (shape, text))], [BIT])


def test_a_label_can_be_below_the_picture_or_missing(installed: Path) -> None:
    shape, text = built(at=(8, 16, 160, 125), settings={"label.position": "bottom"})
    assert (shape.rect.y, shape.rect.bottom, text.rect.bottom) == (16, text.rect.y, 141)
    (alone,) = built(label="", at=(8, 16, 160, 125))
    assert alone.rect == Rect(8, 16, 160, 125)


def test_magenta_is_clear_in_the_picture(installed: Path) -> None:
    (shape,) = built(label="", look="green_lamp")
    assert shape.on.transparent is True
    assert shape.on.picture.pixels[:3] == bytes(shape.on.transparent_color)
    assert shape.on.picture.pixels[3:6] == bytes(RED)
    assert shape.on.back_color == 255


def test_two_lamps_of_one_tag_have_labels_with_different_names(installed: Path) -> None:
    with Panel(PANEL_7IN, tags=[BIT]) as hmi, Screen(1, "Fill"):
        lamp("Clamp", tag="CLAMP", look="lock")
        lamp("Clamp", tag="CLAMP", look="lock")
        lamp("Label", tag="CLAMP", name="IL_CLAMP_Label")
    names = [obj.name for obj in hmi.screens[0].objects]
    assert len(names) == len(set(names))
    assert "IL_CLAMP_Label" in names


def test_the_preview_of_a_stack_shows_only_the_last_lamp(installed: Path) -> None:
    with Panel(PANEL_4IN, tags=[BIT]) as hmi, Screen(1, "Fill", title_bar=False), stack():
        lamp("Upper", tag="CLAMP", look="lock", visible="CLAMP")
        lamp("Lower", tag="CLAMP", look="lock")
    svg = to_svg(hmi.screens[0], PANEL_4IN)
    assert ">Lower</text>" in svg
    assert ">Upper</text>" not in svg
    assert svg.count("<image") == 1
    assert "This is a stack of 2 objects." in svg


def test_a_cm5_needs_the_installed_drawings(installed: Path) -> None:
    ways = "Or pass two files of your own to picture(tag=, on=, off=)"
    with pytest.raises(LayoutError) as error:
        built(look="contact")
    (problem,) = error.value.problems
    assert f"pycmore cannot read the files of this drawing in {installed}" in problem
    assert ways in problem


def test_a_cm5_needs_c_more_micro() -> None:
    with pytest.raises(LayoutError) as error:
        built()
    (problem,) = error.value.problems
    said = "look is 'lock'. pycmore takes this drawing from the installed C-more Micro. pycmore did not find"
    assert said in problem
    assert "Or pass two files of your own to picture(tag=, on=, off=)" in problem


def test_write_ea9_refuses_the_type_itself(installed: Path, tmp_path: Path) -> None:
    shape = GraphicIndicatorLight("L", Rect(0, 0, 40, 40), tag="CLAMP", object_style=Drawing.LOCK)
    with pytest.raises(ValueError, match="only a C-more Micro has this type"):
        write_ea9(tmp_path / "x.eap9", [objects.Screen(1, "S", (shape,), panel=PANEL_4IN)], [BIT])


def moved(tmp_path: Path) -> Any:
    shape = GraphicIndicatorLight(
        "L",
        Rect(8, 16, 156, 125),
        frame=0,
        tag="CLAMP",
        object_style=Drawing.LOCK,
        label=Label(shown=True, text="Clamp", font=Font("Arial", 10)),
    )
    alone = replace(shape, name="Alone", rect=Rect(200, 16, 90, 60), label=Label())
    path = tmp_path / "old.mgp"
    write_micro(path, [micro_screen(1, "S", (shape, alone))], [BIT])
    return move_screens(read_micro(path), PANEL_4IN)


@windows
def test_a_move_makes_the_same_objects(installed: Path, tmp_path: Path) -> None:
    project = moved(tmp_path)
    _, shape, text, alone = project.screens[0].objects
    assert [type(obj) for obj in (shape, text, alone)] == [DynamicBitmap, StaticText, DynamicBitmap]
    assert (text.name, text.content.text, text.rect.y) == ("L_Label", "Clamp", 16)
    assert (text.rect.bottom, shape.rect.bottom) == (shape.rect.y, 141)
    said = {
        loss.name: loss.reason for loss in project.losses if loss.kind == "GraphicIndicatorLight"
    }
    assert said == {
        "L": "A CM5 has no such object. A picture takes its place, and a text for its label.",
        "Alone": "A CM5 has no such object. A picture takes its place.",
    }
    assert all(loss.note for loss in project.losses)
    write_ea9(tmp_path / "new.eap9", project.screens, project.tags)


@windows
def test_a_move_without_c_more_micro_loses_the_lamp(tmp_path: Path) -> None:
    with pytest.raises(MoveError, match="pycmore did not find C-more Micro") as error:
        moved(tmp_path)
    assert [loss.name for loss in error.value.losses] == ["L", "Alone"]


@windows
def test_a_move_names_what_the_old_lamp_had(installed: Path, tmp_path: Path) -> None:
    shape = GraphicIndicatorLight(
        "L" * 40,
        Rect(0, 0, 60, 12),
        frame=0,
        tag="CLAMP",
        object_style=Drawing.LOCK,
        label=Label(shown=True, text="Clamp", font=Font("Arial", 8)),
    )
    other = replace(shape, name="M", rect=Rect(100, 0, 90, 90))
    path = tmp_path / "old.mgp"
    # The old project has the name that the text for the label of M would get.
    shapes = (shape, other, replace(other, name="M_Label", rect=Rect(200, 0, 90, 90)))
    write_micro(path, [micro_screen(1, "S", shapes)], [BIT])
    project = move_screens(read_micro(path), PANEL_4IN)
    names = [str(obj.name) for obj in project.screens[0].objects]
    assert len({name.casefold() for name in names}) == len(names)
    assert names[1::2] == ["L" * 40, "M", "M_Label"]
    reasons = [loss.reason for loss in project.losses]
    assert not [each for each in reasons if "the same name" in each]
    (small,) = [each for each in reasons if "hardly see" in each]
    assert "Its label leaves" in small
    write_ea9(tmp_path / "new.eap9", project.screens, project.tags)


# The checks see the picture and the text that the panel gets

STOP = Tag("STOPB", TagDataType.DISCRETE)
STEP = Tag("STEP", TagDataType.UNSIGNED_INT_16)
PLACE = (10, 10, 120, 80)


@pytest.fixture
def said(installed: Path, tmp_path: Path) -> Callable[..., list[str]]:
    """Return a function that builds a screen and writes it. It returns the errors and the warnings.

    *fill* gets a function that adds a lamp with a drawing, or a picture with the same two files. The result has
    the word "it" for the name of the function.
    """
    if sys.platform != "win32":
        pytest.skip("Tags need the Jet database.")
    images = installed / "GraphicIndicatorLight" / "Image"
    on, off = tmp_path / "on.bmp", tmp_path / "off.bmp"
    on.write_bytes((images / "Shut32.dat").read_bytes())
    off.write_bytes((images / "Open32.dat").read_bytes())

    def run(fill: Callable[[Any], None], way: str = "lamp", label: str = "") -> list[str]:
        def add(**options: Any) -> None:
            options = {"tag": BIT, **options}
            if way == "lamp":
                lamp(label, look="lock", **options)
            else:
                picture(on=on, off=off, **options)

        found: list[str] = []
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            try:
                with Panel(PANEL_4IN) as hmi, Screen(1, "S", title_bar=False):
                    fill(add)
                write_ea9(tmp_path / "x.eap9", hmi)
            except ValueError as error:
                found += getattr(error, "problems", None) or str(error).split("\n")
        found += whole_texts(caught)
        found = [re.sub(r"\S+test_micro_drawings\.py:\d+", "HERE", each) for each in found]
        return [re.sub(rf"\b{way}(?= \"| \(|\(\)| lies)|IL_|PI_", "it", each) for each in found]

    return run


def stop(at: Any = PLACE) -> None:
    button("Stop", tag=STOP, role="stop", action="momentary_on", at=at)


def over_a_stop(add: Any) -> None:
    stop()
    add(at=PLACE, on_top=True)


def under_a_stop(add: Any) -> None:
    add(at=PLACE)
    stop()


def after_a_stop(add: Any) -> None:
    stop()
    add(at=PLACE)


def in_a_stack_over_a_stop(add: Any) -> None:
    with stack():
        add(visible=BIT)
        stop(at=None)


def with_a_comparison(value: float) -> Callable[[Any], None]:
    return lambda add: add(at=PLACE, visible=when(STEP, "==", value))


def beside_a_number_with_decimals(add: Any) -> None:
    # The entry shows 80 as 8.0.
    add(at=PLACE, visible=when(STEP, ">", 80))
    numeric_entry("Step", tag=STEP, limits=(0, 100), decimals=1, at=(200, 10, 160, 100))


@pytest.mark.parametrize(
    ("fill", "faults"),
    [
        (over_a_stop, 2),  # One is about the Stop, and one about the place.
        (after_a_stop, 2),
        (under_a_stop, 0),
        (in_a_stack_over_a_stop, 1),
        (with_a_comparison(1.5), 1),
        (with_a_comparison(70000), 1),
        (beside_a_number_with_decimals, 1),
        (lambda add: add(at=PLACE, visible=when("UNKNOWN", "==", 3)), 1),
        (lambda add: add(at=PLACE, tag=STEP), 1),
        (lambda add: add(at=(400, 10, 120, 80)), 1),
        (lambda add: add(at=(10, 10, 12, 12), settings={"frame": "double"}), 1),
        (lambda add: add(at=PLACE, name="x" * 41), 1),
    ],
)
def test_a_lamp_gets_each_check_of_a_picture(
    said: Any, fill: Callable[[Any], None], faults: int
) -> None:
    lamp_says = said(fill)
    assert lamp_says == said(fill, "picture")
    assert len(lamp_says) == faults


@pytest.mark.parametrize(
    "fill",
    [
        over_a_stop,
        in_a_stack_over_a_stop,
        with_a_comparison(70000),
        beside_a_number_with_decimals,
        lambda add: add(at=PLACE, visible=when("UNKNOWN", "==", 3)),
    ],
)
def test_a_fault_of_a_lamp_with_a_label_is_reported_once(said: Any, fill: Any) -> None:
    one, *others = said(fill, label="Clamp")
    assert len(others) == (fill is over_a_stop)
    assert "2 times" not in one
    assert one.count('it "Clamp"') == 1


def test_a_warning_about_a_window_names_the_lamp_once(installed: Path) -> None:
    with pytest.warns(LayoutWarning) as caught, Panel(PANEL_7IN):
        with Screen(1, "Fill"):
            screen_button("Pump", to=101)
        with Popup(101, "Pump", tag="Show", close=None), stack():
            lamp("Clamp", tag=BIT, look="lock", visible=BIT)
            button("Off", tag="Show", action="set_off")
    (found,) = [text for text in whole_texts(caught) if "The window has" in text]
    assert found.count('lamp "Clamp"') == 1
    assert "can lie above it" in found


def test_the_label_is_a_text_for_the_checks(said: Any) -> None:
    # Only the label reaches the Stop.
    (warning,) = said(lambda add: (stop(), add(at=(10, 80, 120, 90), on_top=True)), label="Clamp")
    assert 'it "Clamp" (CLAMP)' in warning and 'can lie above button "Stop"' in warning
    # A button may lie on the picture, and not on the label.
    (warning,) = said(under_a_stop, label="Clamp")
    assert 'button "Stop"' in warning and "by 120 x 21 pixels" in warning
    assert said(lambda add: (add(at=PLACE), stop(at=(10, 31, 120, 60))), label="Clamp") == []
    # Without the advice to put the whole lamp behind the Stop.
    (warning, about_stop) = said(over_a_stop, label="Clamp")
    assert warning.endswith("Move one of them.") and "can lie above" in about_stop


@pytest.mark.parametrize("way", ["lamp", "picture"])
def test_a_drawing_that_hides_the_state_of_another_one_gets_a_warning(said: Any, way: str) -> None:
    def twice(add: Any, **options: Any) -> None:
        add(at=PLACE)
        lamp("", tag=STOP, look="lock", at=PLACE, **options)

    (warning,) = said(twice, way)
    assert "Both show a state, and this lamp covers half of the other one or more." in warning
    assert said(lambda add: twice(add, on_top=True), way) == []
    # A lamp without a drawing is no picture.
    assert said(lambda add: (add(at=PLACE), lamp("", tag=STOP, at=PLACE)), way) == []


def test_the_advice_about_a_hidden_state_never_covers_a_label(said: Any) -> None:
    def fill(add: Any, **options: Any) -> None:
        lamp("Clamp", tag=STOP, look="lock", at=PLACE)
        add(at=PLACE, **options)

    (warning,) = said(fill, "picture")
    assert warning.endswith("Move one of them.")
    # With `on_top`, the picture would still cover the label.
    assert len(said(lambda add: fill(add, on_top=True), "picture")) == 1


@windows
@pytest.mark.parametrize("name", ["x" * 40, None])
def test_the_label_of_a_lamp_with_a_long_name_has_another_name(
    installed: Path, tmp_path: Path, name: str | None
) -> None:
    tag = Tag("Very_Long_Tag_Name_For_A_Clamp_On_Line_3", TagDataType.DISCRETE)
    shape, text = built(tag=tag, name=name)
    assert len(shape.name) == 40
    assert name in (None, shape.name)
    assert text.name.casefold() != shape.name.casefold()
    assert len(text.name) <= 40
    write_ea9(tmp_path / "x.eap9", [objects.Screen(1, "S", (shape, text))], [tag])


@pytest.mark.parametrize(
    ("label", "size", "words"),
    [
        ("Clamp", (100, 20), "Its label leaves 100 x 1 pixels for the drawing"),
        ("", (12, 60), "The drawing has 12 x 60 pixels"),
    ],
)
def test_a_drawing_that_nobody_sees_gets_a_warning(
    installed: Path, label: str, size: tuple[int, int], words: str
) -> None:
    with warns("hardly see") as caught:
        built(label=label, at=(10, 10, *size))
    (warning,) = whole_texts(caught)
    assert words in warning
    width, height = map(int, re.findall(r"at least (\d+) x (\d+)", warning)[0])
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        built(label=label, at=(10, 10, width, height))
    with warns("hardly see"):
        built(label=label, at=(10, 10, width - (not label), height - bool(label)))


def test_a_drawing_hides_what_is_below_it_in_a_stack(installed: Path) -> None:
    with Panel(PANEL_4IN, tags=[BIT]) as hmi, Screen(1, "S", title_bar=False):
        with stack():
            lamp("", tag=BIT, look="green_lamp", visible=BIT)
            lamp("", tag=BIT, look="green_lamp")
        lamp("", tag=BIT, look="green_lamp")
        with stack():
            lamp("", tag=BIT, look="green_lamp")
    shapes: Any = hmi.screens[0].objects[1:]
    backs = [(obj.on.back_color, obj.off.back_color) for obj in shapes]
    # 255 is clear, and 15 is white.
    assert backs == [(15, 15), (15, 15), (255, 255), (255, 255)]


def test_pycmore_decodes_each_drawing_once(installed: Path, monkeypatch: Any) -> None:
    calls: list[bytes] = []
    decode = _drawings.decode_file
    monkeypatch.setattr(_drawings, "decode_file", lambda data: calls.append(data) or decode(data))
    with Panel(PANEL_7IN, tags=[BIT]), Screen(1, "S"), row():
        for _ in range(3):
            lamp("", tag=BIT, look="lock")
    assert len(calls) == 2


# The folder in pycmore.toml


class Job:
    """A folder with a Python file and a ``pycmore.toml``, on a computer without C-more Micro."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.looked = 0

    def set(self, folder: Path) -> None:
        text = f"[programs]\nmicro = '{folder}'\n"
        (self.folder / "pycmore.toml").write_text(text, encoding="utf-8")

    def run(self, call: str, size: str = "PANEL_4IN") -> Any:
        """Run a Python file with one call on screen 1, and return the panel."""
        code = f"""from pycmore.screens import *
with Panel({size}) as hmi, Screen(1, "S", title_bar=False):
    {call}
"""
        names: dict[str, Any] = {}
        path = self.folder / "screens.py"
        path.write_text(code, encoding="utf-8")
        exec(compile(code, str(path), "exec"), names)
        return names["hmi"]


CLAMP_CALL = 'lamp("", tag="CLAMP", look="lock")'


@pytest.fixture
def job(installed: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Job]:
    exe = EDITORS["micro"].exe_name
    (installed / exe).write_bytes(b"")
    monkeypatch.setitem(EDITORS, "micro", replace(EDITORS["micro"], exe=tmp_path / "usual" / exe))
    made = Job(tmp_path / "job")
    made.folder.mkdir()

    def look(key: str, **options: Any) -> Path:
        made.looked += 1
        version = EDITORS["micro"].version
        return program_folder(
            key, script=options["script"], installed=lambda: [], file_version=lambda exe: version
        )

    monkeypatch.setattr(_drawings, "program_folder", look)
    monkeypatch.setattr(_drawings, "micro_folder", MICRO_FOLDER)
    _drawings.look_again()
    yield made
    _drawings.look_again()


def test_the_folder_in_pycmore_toml_has_the_drawings(job: Job, installed: Path) -> None:
    with pytest.raises(LayoutError, match="pycmore did not find C-more Micro"):
        job.run(CLAMP_CALL)
    job.set(installed)
    (shape,) = job.run(CLAMP_CALL).screens[0].objects[1:]
    assert shape.on.picture.pixels[:3] == bytes(RED)
    hmi = job.run(CLAMP_CALL, "PANEL_EA3_4IN")
    assert "<image" in to_svg(hmi.screens[0], PANEL_EA3_4IN)
    hmi.save_preview(job.folder / "preview")
    assert "<image" in next((job.folder / "preview").glob("*.svg")).read_text(encoding="utf-8")


def test_a_folder_in_pycmore_toml_without_the_program_is_an_error(job: Job, tmp_path: Path) -> None:
    job.set(tmp_path)
    for size in ("PANEL_4IN", "PANEL_EA3_4IN"):
        with pytest.raises(LayoutError) as error:
            job.run(CLAMP_CALL, size)
        (problem,) = error.value.problems
        assert f"{job.folder / 'pycmore.toml'}:2" in problem
        assert "there is no EA1-PGM.exe in it" in problem
        assert (
            "picture(tag=" not in problem
        )  # The mistake is in the file, so another call does not help.


@windows
def test_such_a_folder_is_an_error_for_an_old_project(
    job: Job, installed: Path, tmp_path: Path, monkeypatch: Any
) -> None:
    path = tmp_path / "old.mgp"
    write_micro(path, job.run(CLAMP_CALL, "PANEL_EA3_4IN"), [BIT])
    old = read_micro(path)
    job.set(tmp_path)
    # Without a script, the search starts at the current folder.
    monkeypatch.chdir(job.folder)
    for work in (
        lambda: to_svg(old.screens[0], PANEL_EA3_4IN),
        lambda: move_screens(old, PANEL_4IN),
        lambda: write_script(tmp_path / "new.py", old),
    ):
        with pytest.raises(ValueError, match=r"there is no EA1-PGM\.exe in it"):
            work()


def test_pycmore_looks_for_the_program_only_for_a_drawing(job: Job, tmp_path: Path) -> None:
    job.set(tmp_path)  # The folder has no program, and that is no error here.
    for size in ("PANEL_4IN", "PANEL_EA3_4IN"):
        hmi = job.run('lamp("Clamp", tag="CLAMP")', size)
        to_svg(hmi.screens[0], hmi.size)
    assert job.looked == 0


def test_pycmore_looks_once_for_all_lamps(job: Job, installed: Path) -> None:
    job.set(installed)
    job.run("\n    ".join([CLAMP_CALL] * 3))
    assert job.looked == 1


@pytest.mark.skipif(sys.platform == "win32", reason="Windows can read the file version")
def test_another_system_trusts_the_folder(
    installed: Path, job: Job, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_drawings, "program_folder", program_folder)
    job.set(installed)
    (shape,) = job.run(CLAMP_CALL).screens[0].objects[1:]
    assert shape.on.picture is not None


def test_each_pixel_becomes_a_square() -> None:
    file = PictureFile(2, 2, bytes(range(12)), bytes([255, 0, 0, 255]))
    big = enlarged(file, 2)
    assert (big.width, big.height) == (4, 4)
    first, second = bytes([0, 1, 2] * 2 + [3, 4, 5] * 2), bytes([6, 7, 8] * 2 + [9, 10, 11] * 2)
    assert big.pixels == first * 2 + second * 2
    assert big.alpha == bytes([255, 255, 0, 0] * 2 + [0, 0, 255, 255] * 2)


def test_a_lamp_with_a_text_is_still_one() -> None:
    made = drawn(look=None, on="Shut", role="warning")
    assert isinstance(made, IndicatorLight)
    assert made.on.text == "Shut"
