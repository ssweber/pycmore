"""Tests of the round buttons and lamps: where the circle is, and which texts fit in it.

The numbers are from pictures of C-more 9.03 and of EA1-PGM 4.51, in steps of one pixel.
"""

from __future__ import annotations

import inspect
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import replace
from functools import partial
from typing import Any

import pytest

from pycmore.ea9 import build
from pycmore.ea9 import objects as ea9_objects
from pycmore.ea9._calls import KINDS
from pycmore.ea9._draw import Canvas, hex_color
from pycmore.ea9._fonts import Font
from pycmore.ea9._object import Label
from pycmore.ea9._panels import PANEL_4IN, PANEL_7IN, PANEL_EA3_4IN, PanelSize
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import Frame
from pycmore.ea9.build import (
    CLASSIC,
    MATERIAL_LIGHT,
    PLANT_DARK,
    PLANT_LIGHT,
    Panel,
    Screen,
    Theme,
    button,
    lamp,
    language_button,
    recipe_button,
    recipe_table_button,
    row,
    screen_list,
    selector,
    system_button,
    title_bar,
)
from pycmore.ea9.objects import IndicatorLight
from pycmore.ea9.svg import to_svg
from pycmore.tags import Tag, TagDataType
from tests.ea9_reports import report

NS = "{http://www.w3.org/2000/svg}"
BOLD = Font("Arial", 11, bold=True)
RED = 33
TAGS = [Tag(name, TagDataType.DISCRETE) for name in ("Bit", "Bit2")]
TAGS.append(Tag("Int", TagDataType.SIGNED_INT_16))

ON_OFF = ("on", "off")
BUTTON = partial(button, tag="Bit")
WITH_LAMP = partial(button, tag="Bit", lamp="Bit2")
LANGUAGE = partial(language_button, language=1)
RECIPE = partial(recipe_button, values={"Bit": True})
SYSTEM = partial(system_button, action="screen_off")
TABLE = partial(recipe_table_button, sheet="Drinks", recipes={"Cola": {"Bit": True}})


NO_LABEL = "No label"
"""The label of a lamp whose label `drawn` takes away. `lamp` always gives one."""


def LAMP(text: str, **options: Any) -> object:
    return lamp(NO_LABEL, tag="Bit", on=text, off=text, **options)


def POPUP(text: str, *, look: str, settings: dict[str, Any], **options: Any) -> object:
    popup = {"object_type": "popup", "popup_style": look, "content.text": text}
    return screen_list(to=(1,), settings={**settings, **popup}, **options)


EVERY = {
    "button": BUTTON,
    "button with a lamp": WITH_LAMP,
    "lamp": LAMP,
    "language_button": LANGUAGE,
    "recipe_button": RECIPE,
    "recipe_table_button": TABLE,
    "screen_list": POPUP,
    "system_button": SYSTEM,
}
STATES = {"button", "button with a lamp", "lamp"}
"""The functions whose objects have one text for on and one for off."""


def drawn(
    fill: Callable[[], object], size: PanelSize = PANEL_7IN, state: str = "off"
) -> tuple[ET.Element, str]:
    """Return the preview of the objects that *fill* adds, and the warnings about their texts."""
    screens: list[ea9_objects.Screen] = []

    def make() -> None:
        with Panel(replace(size, touch=1), tags=TAGS) as hmi, Screen(1, "Test", title_bar=False):
            fill()
        screens.extend(hmi.screens)

    errors, found = report(make)
    assert errors == ()
    page = screens[0]
    obj = page.objects[-1]
    if isinstance(obj, IndicatorLight) and obj.label.text == NO_LABEL:
        obj = replace(obj, label=Label())
        page, canvas = replace(page, objects=(obj,)), Canvas(micro=size.micro)
        obj.draw(canvas, state)
        found = tuple(canvas.flaws)
    return ET.fromstring(to_svg(page, size, state=state)), " ".join(found)


def looked(kind: str, text: str, frame: str, width: int, height: int, font: Font = BOLD) -> Any:
    """Return a call that adds a round object of *kind* at the top left corner."""
    groups = ON_OFF if kind in STATES else ("content",)
    settings: dict[str, Any] = {"frame": frame, **{f"{group}.font": font for group in groups}}
    return partial(EVERY[kind], text, look="round", at=(0, 0, width, height), settings=settings)


def circles(root: ET.Element, shape: str = "circle") -> list[tuple[float, ...]]:
    """Return x, y and the radius of each circle, or both radii of each ellipse."""
    keys = ("cx", "cy", "r") if shape == "circle" else ("cx", "cy", "rx", "ry")
    return [tuple(float(item.get(key, "")) for key in keys) for item in root.iter(NS + shape)]


def outlined(root: ET.Element) -> set[str]:
    """Return the colors of the dashed marks: magenta for a setting, and red for a text."""
    found = {item.get("stroke", "") for item in root.iter(f"{NS}rect")}
    return found & {"#ff00ff", "#ff0000"}


@pytest.mark.parametrize("frame", ["none", "simple", "raised", "double"])
@pytest.mark.parametrize("kind", EVERY)
def test_every_round_object_is_drawn_without_a_mark(kind: str, frame: str) -> None:
    for state in ON_OFF:
        root, found = drawn(looked(kind, "Go", frame, 120, 80), state=state)
        x, y, radius = circles(root)[0]
        # The circle is in the middle, and one pixel stays free above and below it.
        assert (x, y, radius) == (60, 40, 39)
        assert not outlined(root) and "round shape" not in found


@pytest.mark.parametrize(
    ("size", "place"), [((60, 140), (30, 70, 29)), ((90, 90), (45, 45, 44))], ids=["tall", "square"]
)
def test_the_smaller_side_decides_the_size_of_the_circle(
    size: tuple[int, int], place: tuple[int, int, int]
) -> None:
    for panel_size in (PANEL_4IN, PANEL_7IN):
        root, _ = drawn(looked("button", "Go", "raised", *size), panel_size)
        assert circles(root)[0] == place


@pytest.mark.parametrize("kind", ["button", "lamp"])
def test_the_ring_is_the_same_in_each_frame_but_none(kind: str) -> None:
    def radii(frame: str) -> list[float]:
        return [found[2] for found in circles(drawn(looked(kind, "Go", frame, 80, 80))[0])]

    assert radii("none") == [39]
    assert radii("simple") == radii("raised") == radii("double")
    # The ring of both is 6 pixels wide.
    assert radii("simple")[0] == 39 and radii("simple")[-1] == 33


@pytest.mark.parametrize("position", ["top", "bottom"])
@pytest.mark.parametrize(
    ("frame", "side"), [("none", 0), ("simple", 0), ("raised", 8), ("double", 4)]
)
def test_the_circle_is_beside_the_label_and_inside_the_frame(
    frame: str, side: int, position: str
) -> None:
    def add() -> None:
        settings = {"frame": frame, "label.position": position, "label.back_color": RED}
        button("Go", tag="Bit", look="round", label="Pump", at=(0, 0, 140, 120), settings=settings)

    root, _ = drawn(add)
    x, y, radius = circles(root)[0]
    assert x == 70
    (black,) = [
        item for item in root.iter(f"{NS}rect") if item.get("fill") == "#000000" and int(item.get("height", "0")) == 1
    ]  # fmt: skip
    line = int(black.get("y", ""))
    # C-more draws the frame once, around the label and the circle.
    if position == "top":
        assert line + 2 < y - radius and y + radius <= 120 - side
    else:
        assert side <= y - radius and y + radius < line


def test_the_area_around_the_circle_has_the_color_of_the_label_or_none() -> None:
    def fills(label: str | None) -> set[str]:
        more = {"label.back_color": RED} if label else {}
        settings = {"frame": "none", **more}
        add = partial(button, "Go", tag="Bit", look="round", at=(0, 0, 90, 90), settings=settings)
        root, _ = drawn(partial(add, label=label) if label else add)
        # The first <g> is the background of the page.
        return {item.get("fill", "") for item in root.findall(f"{NS}g")[-1].iter(f"{NS}rect")}

    assert fills(None) == set()
    assert hex_color(RED) in fills("Pump")


@pytest.mark.parametrize(
    ("kind", "frame", "least"),
    [
        # The first size, in steps of a pixel, at which C-more 9.03 showed "Unconfirmed" on one line.
        ("button", "none", 118),
        ("button", "simple", 118),
        ("button", "double", 126),
        ("button", "raised", 134),
        ("button with a lamp", "simple", 118),
        ("recipe_button", "simple", 118),
        ("recipe_button", "raised", 134),
        ("recipe_table_button", "simple", 118),
        ("screen_list", "simple", 118),
        ("screen_list", "raised", 134),
        ("language_button", "simple", 118),
        ("system_button", "simple", 118),
        ("language_button", "raised", 132),
        ("system_button", "raised", 132),
        ("lamp", "none", 110),
        ("lamp", "simple", 110),
        ("lamp", "double", 118),
        ("lamp", "raised", 126),
    ],
)
def test_a_word_needs_the_size_that_c_more_showed(kind: str, frame: str, least: int) -> None:
    def flaws(side: int) -> str:
        root, found = drawn(looked(kind, "Unconfirmed", frame, side, side))
        assert ("#ff0000" in outlined(root)) == ("round shape" in found)
        return found

    assert "round shape" not in flaws(least)
    assert "C-more breaks the word 'Unconfirmed'" in flaws(least - 1)
    # The same word has room in a rectangle of this size.
    call = looked(kind, "Unconfirmed", frame, least - 1, least - 1)
    square = partial(call.func, *call.args, **{**call.keywords, "look": "rectangle"})
    assert "breaks the word" not in drawn(square)[1]


@pytest.mark.parametrize("frame", ["none", "simple", "raised", "double"])
@pytest.mark.parametrize("label", [None, "Pump"])
@pytest.mark.parametrize("size", [(100, 60), (60, 100), (70, 70)])
@pytest.mark.parametrize("text", ["Unconfirmed", "A\nB\nC\nD\nE"])
@pytest.mark.parametrize("panel_size", [PANEL_7IN, PANEL_EA3_4IN], ids=["CM5", "Micro"])
def test_the_size_in_the_warning_is_enough_and_the_least(
    panel_size: PanelSize, text: str, size: tuple[int, int], label: str | None, frame: str
) -> None:
    def warned(width: int, height: int) -> str:
        settings = {"frame": frame, "on.font": BOLD, "off.font": BOLD}
        # `to_svg` needs no room on the panel, but `Panel` does.
        large = replace(panel_size, width=800, height=480)
        options = {"at": (0, 0, width, height), "settings": settings}
        add = partial(button, text, tag="Bit", look="round", label=label or "", **options)
        return drawn(add, large)[1]

    found = warned(*size)
    advice = re.search(r"Make it at least (?:(\d+) x (\d+) pixels|(\d+) pixels (wide|high))", found)
    assert advice, found
    both, high, one, way = advice[1], advice[2], advice[3], advice[4]
    if both:
        larger = int(both), int(high)
    else:
        larger = (int(one), size[1]) if way == "wide" else (size[0], int(one))
    assert "round shape" not in warned(*larger)
    # Four pixels less are not enough. A step of one can leave the room as it was.
    less = tuple(max(now - 4, was) for now, was in zip(larger, size, strict=True))
    assert "round shape" in warned(*less)


def test_the_warning_says_what_the_circle_leaves_for_the_text() -> None:
    _, found = drawn(looked("button", "Unconfirmed", "simple", 160, 100))
    assert (
        "is 160 x 100 pixels. C-more breaks the word 'Unconfirmed', which needs 80 pixels of width "
        "and has 68 inside the round shape. Make it at least 118 pixels high, or use a shorter word"
    ) in found


@pytest.mark.parametrize(
    ("kind", "height", "least"),
    [
        # The first width at which EA1-PGM 4.51 showed "Stop" on one line.
        ("button", 40, 50),
        ("button", 60, 58),
        ("button", 100, 70),
        ("lamp", 40, 54),
        ("lamp", 60, 62),
        ("lamp", 100, 74),
    ],
)
def test_the_ellipse_of_a_c_more_micro_leaves_less_width(
    kind: str, height: int, least: int
) -> None:
    def flaws(width: int) -> str:
        font = Font("Arial", 12, bold=True)
        return drawn(looked(kind, "Stop", "simple", width, height, font), PANEL_EA3_4IN)[1]

    assert "round shape" not in flaws(least)
    # A width that is one pixel short is not certain.
    assert "breaks the word 'Stop'" in flaws(least - 2)


def test_a_c_more_micro_draws_an_ellipse() -> None:
    root, _ = drawn(looked("button", "Go", "simple", 120, 60), PANEL_EA3_4IN)
    assert circles(root) == []
    assert circles(root, "ellipse") == [(60, 30, 59.5, 29.5)]
    root, _ = drawn(looked("lamp", "Go", "simple", 120, 60), PANEL_EA3_4IN)
    # A black, a white and a black line.
    assert [found[3] for found in circles(root, "ellipse")] == [29.5, 28.5, 27.5]


def test_the_layout_gives_a_round_button_the_height_for_its_lines() -> None:
    def radius(lines: int) -> float:
        root, found = drawn(lambda: button("\n".join("ABC"[:lines]), tag="Bit", look="round"))
        assert "cuts off" not in found and not outlined(root)
        return circles(root)[0][2]

    assert radius(3) > radius(1)


@pytest.mark.parametrize(("frame", "cut", "whole"), [("simple", 85, 87), ("double", 93, 95)])
def test_four_lines_need_the_height_that_c_more_showed(frame: str, cut: int, whole: int) -> None:
    across, down = {"simple": (2, 22), "double": (16, 36)}[frame]

    def flaws(cell: int) -> str:
        settings = {"frame": frame, "on.font": BOLD, "off.font": BOLD}
        at = (0, 0, 2 * cell + across, cell + down)
        states = {1: "Hz\nHz\nHz\nHz", 2: "Off"}
        add = partial(selector, "S", tag="Int", states=states, look="round_row")
        return drawn(partial(add, at=at, settings=settings))[1]

    assert "cuts off" in flaws(cut) and "cuts off" not in flaws(whole)


# The standard size

THEMES = {"light": PLANT_LIGHT, "dark": PLANT_DARK, "classic": CLASSIC, "material": MATERIAL_LIGHT}
WORDS = ("Go", "START", "Unconfirmed", "Stop\nnow", "Open the inlet valve", "Motorschutzschalter")


def SELECTOR(text: str, *, look: Any, **options: Any) -> object:
    states = {1: text, 2: "Off"}
    return selector("Mode", tag="Int", states=states, look=look, **options)


STANDARD: dict[str, Callable[..., object]] = {
    **{name: partial(add, look="round") for name, add in EVERY.items()},
    "screen_list": lambda text, **more: POPUP(text, look="round", settings={}, **more),
    "lamp": lambda text, **more: lamp(
        "Main pump 1", tag="Bit", on=text, off="OFF", look="round", **more
    ),
    "lamp that is off": lambda text, **more: lamp(
        "P1", tag="Bit", on="1", off=text, look="round", **more
    ),
    "labeled button": partial(BUTTON, look="round", label="Main pump number 1"),
    "round_row": partial(SELECTOR, look="round_row"),
    "round_column": partial(SELECTOR, look="round_column"),
}


ON_MICRO = ("button", "labeled button", "lamp", "lamp that is off")


def built(
    add: Callable[[], object], size: PanelSize = PANEL_7IN, theme: Theme | None = None
) -> tuple[Any, tuple[str, ...]]:
    """Return the object of the call *add*, and all warnings of a screen that has room for it."""
    screens: list[ea9_objects.Screen] = []

    def make() -> None:
        large = replace(size, width=1000, height=1000)
        with (
            Panel(large, theme or PLANT_LIGHT, tags=TAGS) as hmi,
            Screen(1, "Test", title_bar=False),
        ):
            add()
        screens.extend(hmi.screens)

    errors, found = report(make)
    assert errors == ()
    return screens[0].objects[-1], found


def test_each_function_with_a_round_look_is_in_the_table() -> None:
    def looks(function: str) -> str:
        made = inspect.unwrap(getattr(build, function))
        look = inspect.signature(made).parameters.get("look")
        # An annotation is a text here, and it can be the name of a type such as `LampWord`.
        return str(eval(look.annotation, made.__globals__)) if look else ""

    # `screen_list` has the round look in the setting `popup_style`.
    found = {name for name in KINDS if re.search("round['\"_]", looks(name))} | {"screen_list"}
    assert found == {name.split(" with ")[0] for name in EVERY} | {"selector"}


@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_4IN, PANEL_EA3_4IN], ids=["7", "4", "Micro"])
@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("name", STANDARD)
def test_the_standard_size_shows_each_text_in_every_frame(
    name: str, theme: str, size: PanelSize
) -> None:
    if size.micro and name not in ON_MICRO:
        pytest.skip("C-more Micro does not have it.")
    # The words have the same font in every theme. Every frame is a lot of calls, so one theme has them.
    drawn_frames = [Frame.SIMPLE, Frame.THREE_D_1, Frame.THREE_D_3]
    frames = tuple(Frame) if theme == "light" and not size.micro else drawn_frames
    for frame in frames:
        for text in WORDS if frame in drawn_frames else WORDS[2:4]:
            look = replace(THEMES[theme], frame=frame)
            obj, found = built(partial(STANDARD[name], text), size, look)
            assert found == (), (frame, text)
            assert obj.is_round()


@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_4IN], ids=["7", "4"])
@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("name", STANDARD)
def test_a_round_object_is_as_high_as_a_rectangle_or_higher(
    name: str, theme: str, size: PanelSize
) -> None:
    def height(add: Callable[..., object], text: str) -> int:
        return built(partial(add, text), size, THEMES[theme])[0].rect.height

    square = {"round_row": "row", "round_column": "column"}.get(name)
    if name == "screen_list":
        flat: Callable[..., object] = lambda text: POPUP(text, look="rectangle", settings={})
    elif square:
        flat = partial(SELECTOR, look=square)
    elif name.startswith("lamp"):
        flat = lambda text: lamp("P1", tag="Bit", off=text, look="rectangle")
    else:
        flat = partial(STANDARD[name], look="rectangle")
    # A short text needs no more, so a row of both looks even.
    # The lamp has the text "OFF". In a thick frame, the label leaves too little height for any text.
    if name != "lamp" and (name, theme, size) != ("lamp that is off", "classic", PANEL_7IN):
        assert height(STANDARD[name], "I") == height(flat, "I")
    assert height(STANDARD[name], "START") >= height(flat, "START")


def test_the_area_is_a_square_and_its_label() -> None:
    sizes = [built(partial(BUTTON, text, look="round"))[0].rect for text in ("Go", "START")]
    assert [(rect.width, rect.height) for rect in sizes] == [(80, 80), (95, 95)]
    # A long label makes it wider, and not higher.
    narrow, _ = built(partial(BUTTON, "Go", look="round", label="P1"))
    wide, _ = built(partial(BUTTON, "Go", look="round", label="Main pump number 14"))
    assert narrow.rect.height == wide.rect.height == 104
    assert narrow.rect.width < 104 < wide.rect.width


REAL = {"7": PANEL_7IN, "4": PANEL_4IN, "Micro": PANEL_EA3_4IN}


def on_panel(
    add: Callable[[], object], size: PanelSize = PANEL_7IN, theme: Theme = PLANT_LIGHT
) -> tuple[Any, tuple[str, ...]]:
    """Return the last object that *add* adds on a panel of the real *size*, and all warnings."""
    screens: list[ea9_objects.Screen] = []

    def make() -> None:
        with Panel(size, theme, tags=TAGS) as hmi, Screen(1, "Test", title_bar=False):
            add()
        screens.extend(hmi.screens)

    errors, found = report(make)
    assert errors == ()
    return screens[0].objects[-1], found


def shows(obj: Any, size: tuple[int, int], *, micro: bool = False) -> bool:
    """Return whether *obj* shows each text whole at *size*, also the lowest pixels of the last line."""
    placed = replace(obj, rect=Rect(0, 0, *size))
    return not any(
        canvas.flaws
        for state in placed.states()
        for canvas in (Canvas(micro=micro, strict=True), Canvas(micro=micro))
        if placed.draw(canvas, state) is None
    )


@pytest.mark.parametrize("text", ["Start", "Valve open", "Open the inlet valve"])
@pytest.mark.parametrize("size", REAL)
@pytest.mark.parametrize("name", STANDARD)
def test_the_standard_size_fits_on_the_panel(name: str, size: str, text: str) -> None:
    if size == "Micro" and name not in ON_MICRO:
        pytest.skip("C-more Micro does not have it.")
    _, found = on_panel(partial(STANDARD[name], text), REAL[size])
    assert found == ()


@pytest.mark.parametrize("frame", [Frame.NONE, Frame.SIMPLE, Frame.THREE_D_1, Frame.THREE_D_3])
@pytest.mark.parametrize("size", ["7", "4"])
@pytest.mark.parametrize("name", STANDARD)
def test_no_smaller_circle_shows_each_text(name: str, size: str, frame: Frame) -> None:
    theme = replace(PLANT_LIGHT, frame=frame)
    shortest, _ = built(partial(STANDARD[name], "I"), REAL[size], theme)
    for text in ("START", "Auto mode", "Open the gate", "Open the inlet valve", "A\nB\nC\nD\nE"):
        obj, _ = built(partial(STANDARD[name], text), REAL[size], theme)
        columns, rows = obj.round_parts()
        width, height = obj.rect.width, obj.rect.height
        assert shows(obj, (width, height))
        for less in range(1, (height - shortest.rect.height) // rows + 1):
            smaller = width - columns * less, height - rows * less
            assert not shows(obj, smaller), (text, less)
            # A warning is only for what C-more cannot show. So it can miss the last few pixels.
            if less > 5:
                rect = Rect(0, 0, *smaller)
                assert replace(obj, rect=rect).text_flaws(micro=False), (text, less)


@pytest.mark.parametrize(
    ("add", "size", "expected"),
    [
        (partial(BUTTON, "Valve open", look="round"), "7", (80, 80)),
        (partial(BUTTON, "Open the inlet valve", look="round"), "7", (113, 113)),
        (partial(BUTTON, "Open the inlet valve", look="round", width=400), "7", (400, 113)),
        (partial(BUTTON, "Open the inlet valve", look="round", height=200), "7", (113, 200)),
        # C-more breaks no word, so a long one needs a large circle.
        (partial(BUTTON, "Motorschutzschalter", look="round"), "7", (291, 291)),
        (partial(BUTTON, "Motorschutzschalter", look="round"), "4", (219, 219)),
        (partial(BUTTON, "Motor\xa0an", look="round"), "7", (124, 124)),
    ],
)
def test_the_circle_is_as_large_as_the_text_needs(
    add: Callable[[], object], size: str, expected: tuple[int, int]
) -> None:
    obj, found = on_panel(add, REAL[size])
    assert (obj.rect.width, obj.rect.height) == expected
    assert found == ()


@pytest.mark.parametrize(
    ("texts", "expected"),
    [(("Hand mode", "Off", "Auto mode"), 254), ([f"Step {n}" for n in range(6)], 440)],
)
def test_a_round_column_has_room_on_the_panel(texts: Any, expected: int) -> None:
    states = {2**n: text for n, text in enumerate(texts)}
    obj, found = on_panel(partial(selector, "Mode", tag="Int", states=states, look="round_column"))
    assert obj.rect.height == expected and found == ()


@pytest.mark.parametrize("size", ["7", "4"])
@pytest.mark.parametrize("name", STANDARD)
def test_the_side_that_the_caller_leaves_out_has_the_same_circle(name: str, size: str) -> None:
    for text in ("START", "Auto mode", "Open the inlet valve"):
        add = partial(STANDARD[name], text)
        usual, _ = on_panel(add, REAL[size])
        wide, found = on_panel(partial(add, width=300), REAL[size])
        assert (wide.rect.width, wide.rect.height) == (300, usual.rect.height) and found == ()
        high, found = on_panel(partial(add, height=250), REAL[size])
        assert (high.rect.width, high.rect.height) == (usual.rect.width, 250) and found == ()


def test_a_side_that_is_too_small_gets_a_warning() -> None:
    for side in ("width", "height"):
        call: Any = partial(BUTTON, "START", look="round", **{side: 70})
        obj, found = on_panel(call)
        assert sorted((obj.rect.width, obj.rect.height)) == [70, 95]
        (warning,) = found
        way = "wide" if side == "width" else "high"
        assert "breaks the word 'START'" in warning
        assert f"Make it at least 95 pixels {way}" in warning


@pytest.mark.parametrize("size", ["7", "Micro"])
@pytest.mark.parametrize("value", ["x", 99.5, 0, True])
@pytest.mark.parametrize("side", ["width", "height"])
def test_a_wrong_side_gets_the_error_of_a_rectangle(side: str, value: Any, size: str) -> None:
    def errors(look: Any) -> tuple[str, ...]:
        def make() -> None:
            with Panel(REAL[size], tags=TAGS), Screen(1, "Test"):
                BUTTON("Go", look=look, **{side: value})

        return report(make)[0]

    (error,) = errors("round")
    assert f"{side}={value!r}. Use a whole number of 1 or more." in error
    assert errors("rectangle") == (error,)


def test_three_lamps_fit_below_each_other() -> None:
    def fill() -> None:
        for n in range(3):
            lamp(f"Tank {n}", tag="Bit", on="Valve is open", off="Closed", look="round", width=300)

    obj, found = on_panel(fill)
    assert obj.rect.height == 118 and found == ()


def test_a_lamp_in_a_thick_frame_is_as_high_as_a_rectangle() -> None:
    theme = replace(PLANT_LIGHT, frame=Frame.CLASSIC)
    for size in ("7", "4"):
        for text in ("Stop\nnow", "I"):
            add = partial(lamp, "P1", tag="Bit", on=text, off="Off")
            high = [
                on_panel(partial(add, look=look), REAL[size], theme)[0].rect.height
                for look in ("round", "rectangle")
            ]
            assert high[0] >= high[1]


@pytest.mark.parametrize(
    ("add", "way"),
    [
        (partial(BUTTON, "Back", look="round"), 'look="rectangle"'),
        (
            partial(POPUP, "Back", look="round", settings={}),
            'settings={"popup_style": "rectangle"}',
        ),
        (partial(SELECTOR, "Unconfirmed", look="round_row"), 'look="row"'),
        (partial(SELECTOR, "Unconfirmed", look="round_column"), 'look="column"'),
    ],
)
def test_a_warning_in_the_title_bar_does_not_ask_for_more_height(
    add: Callable[[], object], way: str
) -> None:
    def make() -> None:
        with Panel(PANEL_7IN, tags=TAGS), Screen(1, "Test"), title_bar():
            add()

    errors, found = report(make)
    assert errors == ()
    (warning,) = [text for text in found if "breaks the word" in text]
    assert f"Use a shorter text or a smaller font, or pass {way}." in warning
    assert "Make it" not in warning


def in_bar(add: Callable[[], object], size: PanelSize = PANEL_7IN) -> tuple[Any, tuple[str, ...]]:
    """Return the object that *add* adds to a title bar, and all warnings."""
    screens: list[ea9_objects.Screen] = []

    def make() -> None:
        with Panel(size, tags=TAGS) as hmi, Screen(1, "Test"), title_bar():
            add()
        screens.extend(hmi.screens)

    errors, found = report(make)
    assert errors == ()
    objects: Any = screens[0].objects
    return next(obj for obj in objects if obj.is_round()), found


@pytest.mark.parametrize("size", ["7", "4"])
def test_a_circle_in_the_title_bar_is_as_high_as_the_bar(size: str) -> None:
    for text in ("Go", "Unconfirmed", "Open the inlet valve"):
        obj, _ = in_bar(partial(BUTTON, text, look="round"), REAL[size])
        assert (obj.rect.width, obj.rect.height) == (60, 60)


def test_a_label_in_the_title_bar_gets_the_advice_to_make_the_object_wider() -> None:
    def said(**options: Any) -> str:
        add: Any = partial(BUTTON, "Go", look="round", label="Main pump number 12", **options)
        return " ".join(in_bar(add)[1])

    found = re.search(
        r"leaves out a part of its label[^.]*\. Make it at least (\d+) pixels wide", said(width=80)
    )
    assert found
    for text in (said(width=int(found[1])), said()):
        assert "its label, which" not in text


def test_a_japanese_text_can_break_after_each_character() -> None:
    text = "\u30a4\u30f3\u30ec\u30c3\u30c8\u30d0\u30eb\u30d6\u3092\u958b\u304f\u30dc\u30bf\u30f3"
    obj, found = on_panel(partial(BUTTON, text, look="round"))
    # C-more 9.03 was observed to show it on three lines in a circle of 130 pixels. The estimate is a bit wider.
    assert (obj.rect.width, obj.rect.height) == (136, 136)
    assert len(found) == 1 and "C-more shows an empty box in place of" in found[0]


def test_a_c_more_micro_gets_the_smallest_change_of_a_rectangle() -> None:
    def rect(text: str, **options: Any) -> tuple[int, int]:
        obj, found = on_panel(partial(BUTTON, text, look="round", **options), PANEL_EA3_4IN)
        assert found == ()
        return obj.rect.width, obj.rect.height

    assert rect("Go") == rect("Open the inlet valve") == (110, 60)
    assert rect("Unconfirmed") == (121, 60)
    assert rect("Go", width=300) == (300, 60)
    for frame in (Frame.SIMPLE, Frame.THREE_D_3):
        for text in ("Press here to open inlet valve of tank 3", "A\nB\nC\nD"):
            add = partial(STANDARD["labeled button"], text)
            theme = replace(PLANT_LIGHT, frame=frame)
            obj, _ = built(add, PANEL_EA3_4IN, theme)
            start, _ = built(partial(STANDARD["labeled button"], "I"), PANEL_EA3_4IN, theme)
            size, least = (obj.rect.width, obj.rect.height), (start.rect.width, start.rect.height)
            added = sum(size) - sum(least)
            assert added and shows(obj, size, micro=True)
            for total in range(added):
                for wider in range(total + 1):
                    smaller = least[0] + wider, least[1] + total - wider
                    assert not shows(obj, smaller, micro=True), (text, smaller)


@pytest.mark.parametrize("look", ["round_row", "round_column", "row", "column"])
def test_the_line_below_the_label_is_there_without_a_frame(look: str) -> None:
    def black(size: PanelSize) -> list[ET.Element]:
        settings = {"frame": "none"}
        add = partial(SELECTOR, "Hand", look=look, at=(0, 0, 200, 300), settings=settings)
        root, _ = drawn(add, size)
        return [item for item in root.iter(f"{NS}rect") if item.get("fill") == "#000000"]

    for size in (PANEL_7IN, PANEL_4IN):
        (line,) = black(size)
        # C-more 9.03 has it in this row, for every type with a label in Arial 12.
        assert int(line.get("y", "")) == 20
        # The line of the preview is one pixel short on each side.
        assert (line.get("width"), line.get("height")) == ("198", "1")


def test_grow_and_at_decide_the_size() -> None:
    def fill() -> None:
        with row():
            button("START", tag="Bit", look="round", grow=1)
            button("START", tag="Bit", look="round", grow=1)
        button("Go", tag="Bit", look="round", at=(0, 300, 130, 90))

    objects: list[Any] = []

    def make() -> None:
        with Panel(PANEL_7IN, tags=TAGS) as hmi, Screen(1, "Test", title_bar=False):
            fill()
        objects.extend(hmi.screens[0].objects[1:])

    errors, _ = report(make)
    assert errors == ()
    assert [obj.rect.width for obj in objects] == [376, 376, 130]


def test_every_language_has_room() -> None:
    # The first language is short.
    texts: Any = ("Go", "Unconfirmed", *[""] * 7)
    obj, found = built(partial(POPUP, texts, look="round", settings={}))
    assert found == () and obj.rect.width > 80
