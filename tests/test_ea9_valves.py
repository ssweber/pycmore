"""Tests of `ValveIndicator` and `valve`. tests/test_simulator_live.py tests what the valve shows."""

from __future__ import annotations

import re
from typing import Any

import pytest

from pycmore.ea9 import objects
from pycmore.ea9._draw import Canvas, hex_color
from pycmore.ea9._fonts import Font
from pycmore.ea9._object import Label, ProjectContents, Visibility
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import Condition, Frame, LabelPosition
from pycmore.ea9.build import (
    CLASSIC,
    MATERIAL_LIGHT,
    PANEL_4IN,
    PANEL_7IN,
    PLANT_DARK,
    PLANT_LIGHT,
    Panel,
    PanelSize,
    Screen,
    Theme,
    valve,
)
from pycmore.ea9.kinds.valves import TextPosition, ValveIndicator, ValveStyle
from pycmore.ea9.project import write_ea9
from pycmore.tags import Tag, TagDataType

from .ea9_reports import report
from .ea9_types import (
    COMMON,
    FONT,
    LABEL,
    RECT,
    check_field,
    check_fields_are_complete,
    check_round_trip,
    check_settings,
    choices,
)

FIELDS = [
    *COMMON,
    *LABEL,
    ("opened", "tag2", "General/Open Tag"),
    ("closed", "tag3", "General/Close Tag"),
    ("object_style", 1, "General/Object Style"),
    ("text_position", 2, "Indicator Text Setting/Position"),
    ("texts", ("One", "Two", "Three"), "Open Text/Text"),
    ("text_colors", (5, 6, 7), "Open Text/Text Color"),
    ("back_colors", (5, 6, 7), "Open Text/Back Color"),
    ("text_font", FONT, "Indicator Text Setting/Font"),
    ("text_blink", (True, False, True), "Open Text/Text Blink"),
    ("back_blink", (True, False, True), "Open Text/Back Blink"),
    ("transparent", True, "Misc/Transparent"),
]
BOTH: Any = {"opened": "Opened", "closed": "Closed"}
TAGS = [Tag(name, TagDataType.DISCRETE) for name in BOTH.values()]


def test_every_field_has_a_row() -> None:
    check_fields_are_complete(ValveIndicator, FIELDS)


@pytest.mark.parametrize(("path", "value", "label"), FIELDS)
def test_a_field_writes_the_property_of_its_label(path: str, value: Any, label: str) -> None:
    check_field(ValveIndicator, path, value, label)


def test_the_settings_agree_with_the_table() -> None:
    check_settings(ValveIndicator, {"DISPLAYFRAME", "HIDE", "TEXTBACKEFFECTARRAY"})
    positions = choices("ValveIndicator", "Indicator Text Setting/Position")
    assert {p.value: p.name.replace("_", " ").title() for p in TextPosition} == positions


def test_an_object_reads_back_as_it_was_written() -> None:
    check_round_trip(ValveIndicator, FIELDS)


def test_a_valve_has_every_argument() -> None:
    with Panel(PANEL_7IN) as hmi, Screen(1, "Test", title_bar=False):
        valve(
            "V1",
            **BOTH,
            look="left",
            at=(10, 20, 300, 200),
            name="Inlet",
            visible="Shown",
        )
    theme = PLANT_LIGHT.with_fonts()
    label = theme.label
    assert hmi.screens[0].objects[1] == ValveIndicator(
        "Inlet",
        Rect(10, 20, 300, 200),
        frame=theme.frame,
        visibility=Visibility(True, "Shown", Condition.EQUAL, 1),
        label=Label(
            True, "V1", label.text, label.back, font=theme.label_font, position=LabelPosition.TOP
        ),
        opened="Opened",
        closed="Closed",
        object_style=ValveStyle.LEFT,
        text_position=TextPosition.TOP,
        texts=("OPEN", "CLOSED", "MOVING"),
        text_colors=(label.text,) * 3,
        back_colors=(15, theme.border, theme.warning.back),
        text_font=theme.button_font,
        transparent=True,
    )


@pytest.mark.parametrize(
    ("tags", "words"),
    [
        ({"opened": "Opened"}, 'closed is None. .*a lamp with on="OPEN" and off="NOT OPEN"'),
        ({"closed": "Closed"}, 'opened is None. .*a lamp with on="CLOSED" and off="NOT CLOSED"'),
        ({"opened": "Opened", "closed": "Opened"}, "opened and closed are both 'Opened'"),
        ({}, "Pass a tag for each limit switch"),
    ],
)
def test_a_valve_without_two_switches_is_refused(tags: Any, words: str) -> None:
    def fill() -> None:
        with Panel(PANEL_7IN), Screen(1, "Test"):
            valve("V1", **tags)

    (error,) = report(fill).errors
    assert re.search(words, error), error


@pytest.mark.parametrize("name", ["texts", "text_colors", "back_colors", "text_blink"])
def test_a_tuple_without_three_entries_is_refused(name: str, tmp_path: Any) -> None:
    value = {"texts": ("A", "B"), "text_blink": (True, False)}.get(name, (1, 2))
    obj = ValveIndicator("V", RECT, **BOTH, **{name: value})
    with pytest.raises(ValueError, match=f"{name} has {len(value)} entries. Pass three"):
        write_ea9(tmp_path / "a.eap9", [objects.Screen(1, "One", (obj,))], TAGS)


def test_an_object_with_one_tag_is_refused(tmp_path: Any) -> None:
    obj = ValveIndicator("V", RECT, opened="Opened")
    with pytest.raises(ValueError, match="closed"):
        write_ea9(tmp_path / "a.eap9", [objects.Screen(1, "One", (obj,))], TAGS)


def flaws(obj: ValveIndicator) -> list[str]:
    return ["".join(flaw) for flaw in obj.text_flaws(micro=False)]


# In C-more's simulator, a part of the text was missing at the first size, and nothing at the second one.
SMALL, LARGE = Font("Arial", 12), Font("Arial", 16, bold=True)
CUTS: list[tuple[dict[str, Any], str, tuple[int, int], tuple[int, int]]] = [
    ({"text_font": SMALL}, "OPEN", (74, 44), (74, 46)),
    ({"text_font": LARGE}, "OPEN", (80, 60), (80, 62)),
    ({"text_font": SMALL, "text_position": TextPosition.LEFT}, "OPEN", (43, 60), (46, 60)),
    ({"text_font": SMALL, "text_position": TextPosition.ON_OBJECT}, "MOVING", (90, 90), (98, 98)),
    ({"text_font": SMALL}, "NOT\nOPEN", (60, 104), (60, 112)),
]


@pytest.mark.parametrize(("settings", "words", "cut", "whole"), CUTS)
def test_a_text_that_cmore_cuts_off_has_a_warning(
    settings: dict[str, Any], words: str, cut: tuple[int, int], whole: tuple[int, int]
) -> None:
    def shown(size: tuple[int, int]) -> list[str]:
        settings.setdefault("text_position", TextPosition.BOTTOM)
        return flaws(
            ValveIndicator("V", Rect(0, 0, *size), frame=0, texts=(words,) * 3, **settings)
        )

    assert shown(whole) == []
    assert shown(cut) != []


@pytest.mark.parametrize(
    ("frame", "label", "none", "shown"),
    # In C-more's simulator, there was no valve at the first height, and one at the second height.
    [
        (Frame.THREE_D_1, False, 40, 52),
        (Frame.THREE_D_1, True, 76, 88),
        (Frame.THREE_D_3, True, 70, 82),
        (Frame.SIMPLE, True, 46, 52),
    ],
)
def test_a_height_without_a_valve_is_refused(
    frame: Frame, label: bool, none: int, shown: int
) -> None:
    text = Label(True, "V1", font=SMALL) if label else Label()
    obj = ValveIndicator("V", RECT, frame=frame, label=text, text_position=TextPosition.BOTTOM)

    def problem(height: int) -> str | None:
        rect = Rect(0, 0, 90, height)
        return obj.size_problem(rect, touch=1, project=ProjectContents({}, (1,)))

    assert "no room for the valve" in str(problem(none))
    assert problem(shown) is None


@pytest.mark.parametrize("size", [PANEL_4IN, PANEL_4IN.portrait, PANEL_7IN], ids=str)
@pytest.mark.parametrize(
    "theme",
    [PLANT_LIGHT, PLANT_DARK, CLASSIC, MATERIAL_LIGHT],
    ids=["light", "dark", "classic", "material"],
)
@pytest.mark.parametrize("position", TextPosition)
@pytest.mark.parametrize("look", ["up", "left"])
def test_the_standard_size_shows_every_text(
    size: PanelSize, theme: Theme, position: TextPosition, look: Any
) -> None:
    def fill() -> None:
        with Panel(size, theme), Screen(1, "Test", title_bar=False):
            valve("V1", **BOTH, look=look, settings={"text_position": position})

    assert report(fill) == ((), ())


def drawn(state: str, **settings: Any) -> str:
    """Return the preview of a valve with the colors 32, 18 and 24 in *state*."""
    looks: dict[str, Any] = {"back_colors": (32, 18, 24), "texts": ("OPEN", "CLOSED", "MOVING")}
    settings = {"frame": 0, **looks, **settings}
    canvas = Canvas(micro=False)
    ValveIndicator("V", Rect(0, 0, 200, 200), **settings).draw(canvas, state)
    return "".join(canvas.out)


@pytest.mark.parametrize("frame", [Frame.SIMPLE, Frame.THREE_D_1, Frame.THREE_D_3])
def test_a_valve_without_a_label_has_its_frame_around_the_page(frame: Frame) -> None:
    # C-more 9.03 draws the same frame as with `transparent` off. Inside it, the page shows.
    page = drawn("on", frame=frame, transparent=True)
    gray = drawn("on", frame=frame, transparent=False)
    fill = '<rect x="0" y="0" width="200" height="200" fill="#c6c3c6"/>'
    assert gray.count(fill) == 1 and page == gray.replace(fill, "")


@pytest.mark.parametrize(
    ("state", "number", "word"), [("on", 0, "OPEN"), ("off", 1, "CLOSED"), ("between", 2, "MOVING")]
)
def test_the_preview_shows_the_text_and_the_color_of_each_state(
    state: str, number: int, word: str
) -> None:
    assert list(ValveIndicator("V", RECT).states()) == ["off", "on", "between"]
    picture = drawn(state)
    assert re.findall("OPEN|CLOSED|MOVING", picture) == [word]
    fills = set(re.findall('<polygon points="[^"]*" fill="([^"]*)"', picture))
    assert fills == {hex_color((32, 18, 24)[number])}


def test_the_preview_draws_the_actuator_and_the_text_at_their_sides() -> None:
    def middle(points: str) -> tuple[float, float]:
        pairs = [tuple(map(float, pair.split(","))) for pair in points.split()]
        across, down = zip(*pairs, strict=True)
        return sum(across) / len(pairs), sum(down) / len(pairs)

    found = {}
    for style in ValveStyle:
        shapes = re.findall('<polygon points="([^"]*)"', drawn("on", object_style=style))
        (_, y), (left, top) = middle(shapes[1]), middle(shapes[-1])
        found[style.name] = (round(left - 100, -1), round(top - y, -1))
    assert found["UP"][0] == found["DOWN"][0] == 0
    assert found["UP"][1] < 0 < found["DOWN"][1]
    assert found["LEFT"][0] < 0 < found["RIGHT"][0]
    turned = {
        position.name: re.findall(r"rotate\((-?\d+)", drawn("on", text_position=position))
        for position in TextPosition
    }
    assert turned == {"TOP": [], "BOTTOM": [], "LEFT": ["90"], "RIGHT": ["-90"], "ON_OBJECT": []}
