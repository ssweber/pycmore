"""Check the warning about an object on an EA9 panel whose middle can be gray instead of its color.

`fixtures/ea9_gray_middle.json` has the sizes at which the simulator of the EA9 editor 6.80 showed a gray middle, and those
at which it showed the color. We read them from its pictures on 2027-01-01. Each entry has the call, with the font sizes of
Arial in place of the fonts.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore import Tag
from pycmore import TagDataType as T
from pycmore import screens as sc
from pycmore.ea9._object import ProjectContents, StyledObject, with_fields
from pycmore.ea9.svg import to_svg

from .test_ea9_feel import PICTURES

MEASURED: list[dict[str, Any]] = json.loads(
    (Path(__file__).parent / "fixtures" / "ea9_gray_middle.json").read_text("utf-8")
)
TAGS = (Tag("Bit", T.DISCRETE), Tag("Number", T.SIGNED_INT_16))
GRAY = "the middle of such an object can be gray"
EA9 = [getattr(sc, name) for name in sc.__all__ if name.startswith("PANEL_EA9_")]
THEMES = ("CLASSIC", "MATERIAL_DARK", "MATERIAL_LIGHT", "PLANT_DARK", "PLANT_LIGHT")
LABELS = ("Run", "Run\nfeed", "Run\nthe\nfeed")
# `text_lookup` gets its text from a message that pycmore does not know.
NO_TEXT: dict[str, Callable[..., object]] = {
    "text_lookup": lambda label, **more: sc.text_lookup(label, tag="Number", **more),
    "lamp": lambda label, **more: sc.lamp(label, tag="Bit", on="", off="", **more),
    "text_display": lambda label, **more: sc.text_display(
        label, tag="Number", states={0: "", 1: ""}, **more
    ),
}
WITH_TEXT: dict[str, Callable[..., object]] = {
    "lamp": lambda label, **more: sc.lamp(label, tag="Bit", **more),
    "text_display": lambda label, **more: sc.text_display(
        label, tag="Number", states={0: "Closed", 1: "Open"}, **more
    ),
    "button": lambda label, **more: sc.button("Go", label=label, tag="Bit", **more),
    "button without text": lambda label, **more: sc.button("", label=label, tag="Bit", **more),
    "switch": lambda label, **more: sc.switch(label, tag="Bit", **more),
    "numeric_display": lambda label, **more: sc.numeric_display(label, tag="Number", **more),
    "numeric_entry": lambda label, **more: sc.numeric_entry(label, tag="Number", **more),
    "clock": lambda label, **more: sc.clock(label=label, **more),
}


def built(
    add: Callable[[], object], size: sc.PanelSize = sc.PANEL_EA9_7IN, theme: Any = sc.CLASSIC
) -> tuple[StyledObject, list[str]]:
    """Return the object that *add* adds to a screen, and the warnings of the panel."""
    with sc.Panel(size, theme, tags=TAGS) as hmi, sc.Screen(1, "Main", title_bar=False):
        add()
    obj = hmi.screens[0].objects[-1]
    assert isinstance(obj, StyledObject)
    return obj, [str(each) for each in hmi.warnings]


def call_of(entry: dict[str, Any], width: int, height: int) -> Callable[[], object]:
    def arial(size: int) -> sc.Font:
        return sc.Font("Arial", size)

    options = dict(entry["arguments"])
    if "states" in options:
        options["states"] = {0: options["states"]}
    if entry["font"]:
        options["font"] = arial(entry["font"])
    settings: dict[str, Any] = {
        path: arial(value) if path.endswith("font") else value
        for path, value in entry["settings"].items()
    }
    if "back_colors" in settings:
        settings["back_colors"] = tuple(settings["back_colors"])
    call, at = getattr(sc, entry["function"]), (0, 0, width, height)
    return lambda: call(entry["text"], at=at, settings=settings, **options)


def name_of(entry: dict[str, Any]) -> str:
    settings = entry["settings"]
    label = "label" if "label.font" in settings else "no label"
    return f"{entry['function']}-{settings['frame']}-{entry['font']}-{label}"


@pytest.mark.parametrize("entry", MEASURED, ids=name_of)
def test_an_object_gets_the_warning_at_the_sizes_at_which_it_was_gray(
    entry: dict[str, Any],
) -> None:
    for gray in (True, False):
        for width, height in entry["gray" if gray else "color"]:
            _, warnings = built(call_of(entry, width, height))
            assert any(GRAY in each for each in warnings) == gray, (width, height, warnings)


def test_gray_was_seen_with_each_frame_that_can_cause_it() -> None:
    gray = {entry["settings"]["frame"] for entry in MEASURED if entry["gray"]}
    colored = {"aqua", "black", "classic", "classic2", "green", *(f"gray{n}" for n in range(1, 6))}
    assert gray == {"raised", "3d2", "3d4"} | colored


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("name", [*WITH_TEXT, *(f"{name} without texts" for name in NO_TEXT)])
def test_no_object_of_the_standard_size_gets_the_warning(
    name: str, theme: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only an object of `NO_TEXT` is higher because of the rule, and only as much as the rule needs."""
    short = name.removesuffix(" without texts")
    add = WITH_TEXT[name] if name in WITH_TEXT else NO_TEXT[short]
    for size in (*EA9, sc.PANEL_7IN, sc.PANEL_4IN):
        for look in (getattr(sc, theme), getattr(sc, theme).with_fonts(small=True)):
            for label in LABELS:
                for frame in (None, "raised", "aqua", "gray1") if size in EA9[:2] else (None,):
                    settings: Any = {"settings": {"frame": frame}} if frame else {}

                    def call(label: str = label, settings: Any = settings) -> object:
                        return add(label, **settings)

                    obj, warnings = built(call, size, look)
                    assert not [each for each in warnings if GRAY in each]
                    with monkeypatch.context() as patch:
                        patch.setattr(StyledObject, "least_colored", lambda _: None)
                        usual, _ = built(call, size, look)
                    assert obj.rect.width == usual.rect.width
                    if obj.rect == usual.rect:
                        continue
                    assert size.ea9 and name not in WITH_TEXT
                    lower = replace(obj, rect=replace(obj.rect, height=obj.rect.height - 1))
                    assert lower.can_be_gray() and not obj.can_be_gray()


def test_a_lamp_without_texts_is_higher_only_on_an_ea9_panel() -> None:
    sizes = {}
    for size in (sc.PANEL_EA9_7IN, sc.PANEL_EA9_6IN, sc.PANEL_7IN):
        for label in ("Run", "Run\nfeed"):
            obj, _ = built(lambda label=label: NO_TEXT["lamp"](label), size)
            sizes[size, label] = obj.rect.width, obj.rect.height
    assert sizes == {
        (sc.PANEL_EA9_7IN, "Run"): (160, 80),
        (sc.PANEL_EA9_7IN, "Run\nfeed"): (160, 94),
        (sc.PANEL_EA9_6IN, "Run"): (110, 92),
        (sc.PANEL_EA9_6IN, "Run\nfeed"): (110, 94),
        (sc.PANEL_7IN, "Run"): (160, 80),
        (sc.PANEL_7IN, "Run\nfeed"): (160, 80),
    }


@pytest.mark.parametrize(
    ("name", "color"),
    [
        ("lamp", "the color of its state"),
        ("switch", "its own color"),
        ("button", "its own color"),
        ("text_display", "its own color"),
    ],
)
def test_such_an_object_gets_one_warning_with_a_size_that_helps(name: str, color: str) -> None:
    def add(width: int, height: int) -> Callable[[], object]:
        return lambda: WITH_TEXT[name]("Run", width=width, height=height)

    _, warnings = built(add(160, 66))
    found = [each for each in warnings if "60 x 60" not in each and "to press" not in each]
    (text,) = found
    assert (
        f"is 160 x 66 pixels. In the simulator of the EA9 editor, {GRAY} instead of {color}."
        in text
    )
    assert "or choose a frame that takes less room, such as 'simple'" in text
    width, height = map(int, text.split("at least ")[1].split(" pixels")[0].split(" x "))
    for low in (height, height + 20):
        _, warnings = built(add(width, low))
        assert not [each for each in warnings if GRAY in each or "show nothing" in each]


def test_the_warning_in_the_terminal_is_one_line() -> None:
    with pytest.warns(sc.LayoutWarning) as caught:
        built(lambda: sc.lamp("Run", tag="Bit", width=160, height=70))
    (text,) = [str(each.message) for each in caught]
    short = (
        '"Run" is 160 x 70, too small for its frame, so its middle can be gray instead of the color of '
        "its state"
    )
    assert short in text
    assert "Make it larger, or use a thinner frame, such as 'simple'." in text


@pytest.mark.parametrize(
    "call",
    [
        lambda: sc.lamp("Run", tag="Bit", width=160, height=70, settings={"frame": "simple"}),
        lambda: sc.lamp("", tag="Bit", width=160, height=40),
        lambda: sc.lamp("Run", tag="Bit", width=120, height=90, look="round"),
        lambda: sc.screen_button("Main", to=1, width=160, height=60),
        lambda: sc.picture_button(PICTURES[0], label="Run", tag="Bit", width=160, height=62),
    ],
    ids=["thin frame", "no label", "round", "screen button", "picture button"],
)
def test_an_object_that_keeps_its_color_gets_no_such_warning(call: Callable[[], object]) -> None:
    _, warnings = built(call)
    assert not [each for each in warnings if GRAY in each]


def test_only_an_ea9_panel_gives_the_warning() -> None:
    def add() -> object:
        return sc.lamp("Run", tag="Bit", width=160, height=70)

    assert [GRAY in each for each in built(add)[1]] == [True]
    for size in (sc.PANEL_7IN, sc.PANEL_EA3_4IN):
        assert not [each for each in built(add, size)[1] if GRAY in each]


def test_a_refused_object_does_not_get_the_warning_too() -> None:
    with pytest.raises(sc.LayoutError) as refused:
        built(lambda: sc.numeric_display("Speed", tag="Number", width=160, height=70))
    assert "leave 12 pixels of height for the number" in str(refused.value)
    assert GRAY not in str(refused.value)


def test_the_preview_marks_such_an_object() -> None:
    def add() -> object:
        return sc.lamp("Run", tag="Bit", width=160, height=70)

    for size, marked in ((sc.PANEL_EA9_7IN, True), (sc.PANEL_7IN, False)):
        with sc.Panel(size, sc.CLASSIC, tags=TAGS) as hmi, sc.Screen(1, "Main", title_bar=False):
            add()
        picture = to_svg(hmi.screens[0], size)
        assert ("Its middle can be gray on the panel" in picture) == marked


def test_an_old_object_gets_one_note() -> None:
    """`read_ea9` and `move_screens` make a note of each of `wrong_shows`."""
    obj, _ = built(lambda: sc.lamp("Run", tag="Bit", width=160, height=66))
    old = replace(obj, ea9=False)
    for size, count in ((sc.PANEL_EA9_7IN, 1), (sc.PANEL_7IN, 0)):
        contents = ProjectContents({tag.tag_name: tag for tag in TAGS}, {}, panel=size)
        found = list(old.wrong_shows(contents))
        assert len(found) == count
        assert all(each.startswith("is 160 x 66 pixels.") and GRAY in each for each in found)


def test_a_label_with_more_lines_in_another_language_counts() -> None:
    obj, _ = built(lambda: sc.lamp("Run", tag="Bit", width=160, height=86))
    assert not obj.can_be_gray()
    for language in (0, 1, 8):
        texts = tuple("Run\nfeed" if n == language else "Run" for n in range(9))
        assert with_fields(obj, {"label.text": texts}).can_be_gray()
