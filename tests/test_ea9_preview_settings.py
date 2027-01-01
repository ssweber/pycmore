"""With a value for each tag, every setting of an object changes the picture, or gives a mark, or is listed here.

So a setting that pycmore does not draw cannot make a picture with values wrong without a word. The marks are the
magenta outlines of `to_svg`. `tests/test_ea9_preview_values.py` has the pictures that C-more's simulators showed.
"""

from __future__ import annotations

import contextlib
import re
import warnings
from collections.abc import Callable, Iterator
from dataclasses import replace
from enum import Enum
from functools import partial
from itertools import combinations, product
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import objects
from pycmore.ea9._checks import held_problem
from pycmore.ea9._images import Picture
from pycmore.ea9._micro import refusals
from pycmore.ea9._object import StyledObject, get_field, with_fields
from pycmore.ea9._schema import Choice, Each, Flag, OnOff, TagRef, single
from pycmore.ea9.kinds import CLASSES
from pycmore.ea9.kinds.meters import BarMeter
from pycmore.ea9.svg import to_svg
from pycmore.screens import (
    PANEL_7IN,
    PANEL_EA3_4IN,
    Font,
    LayoutWarning,
    Panel,
    Screen,
    bar,
    box,
    button,
    circle,
    gauge,
    lamp,
    line,
    numeric_display,
    numeric_entry,
    picture,
    picture_button,
    selector,
    slider,
    switch,
    text_display,
    text_entry,
    text_lookup,
    thumbwheel,
    trend,
    valve,
)
from pycmore.tags import Tag, TagDataType

from .test_ea9_images import png

BIT, WORD = TagDataType.DISCRETE, TagDataType.UNSIGNED_INT_16
SIGNED, FLOAT = TagDataType.SIGNED_INT_16, TagDataType.FLOATING_PT_32
STRING = TagDataType.ASCII_STRING
TAGS = {
    name: Tag(name, kind, data_count=20 if kind == STRING else 1)
    for name, kind in {
        **{"A": BIT, "B": BIT, "Word": WORD, "Int": SIGNED, "Real": FLOAT, "Name": STRING},
        **{"Bit": BIT, "Other": FLOAT, "Whole": WORD, "Text": STRING},
    }.items()
}
VALUES: list[dict[str, Any]] = [
    {"A": 0, "B": 0, "Word": 1, "Int": -7, "Real": 25, "Name": "Lemon"},
    {"A": 1, "B": 0, "Word": 2, "Int": 12345, "Real": 90, "Name": "Lemon"},
    {"A": 0, "B": 1, "Word": 12345, "Int": 72, "Real": 12345.5, "Name": "Lemon"},
]
# These are for the settings that name another tag.
for _each in VALUES:
    _each.update({"Bit": 1, "Other": 40, "Whole": 1, "Text": "Water"})

SCALED: Any = {
    "scaling.enabled": True,
    "scaling.plc1": 0,
    "scaling.plc2": 1000,
    "scaling.display1": 0,
    "scaling.display2": 500,
}
ZONES: Any = {
    f"{band}.{name}": value
    for n, band in enumerate(("low_low", "low", "high", "high_high"))
    for name, value in {"enabled": True, "color": 3 + n, "value": 20 + 20 * n}.items()
}


def _files(folder: Path) -> tuple[str, str]:
    """Return the paths of a red and a blue picture. The right half of each is white."""
    paths = []
    for name, color in (("red", (255, 0, 0)), ("blue", (0, 0, 255))):
        path = folder / f"{name}.png"
        path.write_bytes(png(8, 4, 8, 2, (b"\0" + bytes(color) * 4 + b"\xff" * 12) * 4))
        paths.append(str(path))
    return paths[0], paths[1]


def _objects(folder: Path, size: Any) -> dict[str, StyledObject]:
    """Return an object of each type that shows a value, by the function and the words of its call."""
    red, blue = _files(folder)
    micro = size is PANEL_EA3_4IN
    big: Any = {"width": 230, "height": 230}
    two: Any = {"on": "Yes", "off": "No"}
    bare = {**({} if micro else SCALED), "display.shown": False, "divisions.tick_numbers": False}
    calls: dict[str, Callable[[], Any]] = {
        "numeric_display": lambda: numeric_display(
            "L",
            tag="Real",
            digits=7,
            settings={"comma_separator": True, **({} if micro else SCALED)},
        ),
        "numeric_entry": lambda: numeric_entry(
            "L", tag="Int", digits=5, settings={} if micro else SCALED
        ),
        "entry with display_tag": lambda: numeric_entry(
            "L", tag="Int", settings={"use_display_tag": True, "display_tag": "Word"}
        ),
        "bar": lambda: bar("L", tag="Real", limits=(0, 100), decimals=1, **big),
        "gauge": lambda: gauge("L", tag="Real", limits=(0, 100), settings=ZONES, **big),
        "text_display": lambda: text_display("L", tag="Name", longest_text=8),
        "text_entry": lambda: text_entry("L", tag="Name", longest_text=8),
        "states": lambda: text_display("L", tag="Word", states={1: "One", 2: "Two"}),
        "lamp": lambda: lamp("L", tag="A", **two),
        "button": lambda: button("No", tag="A", on="Yes", label="L"),
        "plain button": lambda: button("Stop", tag="A"),
        "button lamp": lambda: button("No", tag="B", lamp="A", on="Yes", label="L"),
        "word selector": lambda: selector("L", tag="Word", states={1: "One", 2: "Two"}),
        "bit selector": lambda: selector("L", tags={"A": "One", "B": "Two"}, off="Off"),
        "circle": lambda: circle(tag="A", width=200, height=100),
        "box": lambda: box(tag="A", **big),
        "line": lambda: line(tag="A"),
        "picture button": lambda: picture_button(tag="A", on=red, off=blue, label="L", **big),
        "picture": lambda: picture(tag="A", on=red, off=blue, **big),
        "picture states": lambda: picture(tag="Word", states={1: red, 2: blue}, **big),
        "ring": lambda: bar("L", tag="Real", limits=(0, 100), look="circle_1", **big),
        "text_lookup": lambda: text_lookup("L", tag="Word"),
        "trend": lambda: trend("L", tag="Real", limits=(0, 100), minutes=10),
        "slider": lambda: slider("L", tag="Real", limits=(0, 100), **big),
        "scaled bar": lambda: bar("L", tag="Real", limits=(0, 100), settings=bare, **big),
        "scaled slider": lambda: slider("L", tag="Real", limits=(0, 100), settings=bare, **big),
        "scaled gauge": lambda: gauge("L", tag="Real", limits=(0, 100), settings=bare, **big),
        "switch": lambda: switch("L", tag="A", **two),
        "thumbwheel": lambda: thumbwheel("L", tag="Word"),
        "valve": lambda: valve("L", opened="A", closed="B", settings={"texts": ("O", "C", "M")}),
    }
    if micro:
        for name in ONLY_CM5:
            del calls[name]
        follows: Any = {"target.tag": "Other"}
        for name, more in (("bar with a target", TARGET), ("bar with a target tag", follows)):
            calls[name] = partial(bar, "L", tag="Real", limits=(0, 100), settings=more, **big)
    found = {}
    for name, call in calls.items():
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", LayoutWarning)
            with Panel(size, tags=TAGS.values()) as hmi, Screen(1, "Main", title_bar=False):
                call()
        (found[name],) = (
            o for o in hmi.screens[0].objects if isinstance(o, StyledObject) and any(o.used_tags())
        )
    return found


ONLY_CM5 = (
    "entry with display_tag",
    "states",
    "circle",
    "box",
    "line",
    "ring",
    "slider",
    "scaled slider",
    "switch",
    "thumbwheel",
    "valve",
)

# The name, the presses, who can press, and the condition that shows the object. `tests/test_ea9_preview_values.py`
# tests the condition.
NEVER = re.compile(
    "name|description|locked|action|sound|password|press_delay.*|release_delay.*|visibility.*|"
    "focus.*|notification.*|keypad"
)
_RANGE = {"range.enabled", "range.minimum", "range.maximum"}
_SCALING = {f"scaling.{name}" for name in ("plc1", "plc2", "display1", "display2")}
SAME = {
    # `use_decimal_point_tag` gives the mark. Without it, the tag has no effect.
    "NumericDisplay": {"decimal_point_tag"},
    # The simulators showed 150 in an entry for 0 to 100.
    "NumericEntry": {
        "decimal_point_tag",
        "object_style",
        *_RANGE,
    },
    "TextEntry": {"object_style"},
    # A source without its tag. With the tag, the object has the mark.
    "AnalogMeter": {f"{band}.source" for band in ("low_low", "low", "high", "high_high")},
    # C-more 9.03 showed the same texts with each of these.
    "MultiStateIndicator": {"number_type", "used"},
    # The lamp decides the look, and not the tag that a press writes.
    "IndicatorButton": {"tag"},
    "BitmapButton": {"tag", "on.transparent_color", "off.transparent_color"},
    # They have an effect only for a picture with a transparent color.
    "DynamicBitmap": {"on.transparent_color", "off.transparent_color"},
    # `write_ea9` sets the count.
    "MultiStateBitmap": {"count", "transparent_colors"},
    # `write_ea9` sets `advanced` for each shape with a tag.
    "Circle": {"advanced"},
    # With a tag, the line has `on_color` or `off_color`. This one is horizontal, so no turn shows.
    "Line": {"advanced", "line_color", "fill", "turn"},
    # Only a rounded one uses the corner, and only a polygon the sides.
    "Rectangle": {"advanced", "corner", "sides"},
    # A thumbwheel of the panel has no line around its buttons. A press decides what comes after 9.
    "Thumbwheel": {"up.frame_color", "down.frame_color", "rollover"},
}
TARGET: Any = {"target.value": 30, "target.colors_above": True}
SAME_ON_A_CM5 = {
    # The picture has its own size there, because `stretch` is off.
    "BitmapButton": {"on.keep_ratio", "off.keep_ratio"},
    # Only a C-more Micro has a target line.
    "BarMeter": {prop.path for prop in BarMeter.SETTINGS if prop.path.startswith("target.")},
}
SAME_ON_A_MICRO = {
    # In the simulator of C-more Micro, a line with this setting looked like any other. Nobody has tested a CM5 or an
    # EA9 panel, so the preview of those marks it.
    "Line": {"fixed"},
    # pycmore refuses the scaling and the switch of the display tag there. While both are off, the rest has no effect.
    "NumericDisplay": _SCALING,
    "NumericEntry": _SCALING | {"display_tag"},
    # C-more Micro shows no frame. The numbers of a scale always have the font KOYO6x8LO.
    "BarMeter": {"frame", "divisions.font"},
    "AnalogMeter": {"divisions.font"},
}


# In C-more's simulators, these frames look the same. 3D6 has a groove of its own in an object that shows something,
# and none in one that an operator presses.
_SAME_FRAMES = {frozenset(("DEFAULT", "THREE_D_5"))}
_SAME_FRAMES_TO_PRESS = {
    frozenset(pair) for pair in combinations(("DEFAULT", "THREE_D_5", "THREE_D_6"), 2)
}
_SHOWS = (
    *("AnalogMeter", "BarMeter", "DynamicText", "IndicatorLight", "MultiStateIndicator"),
    *("NumericDisplay", "ValveIndicator"),
)
_PRESSED = (
    *("BitmapButton", "IndicatorButton", "NumericEntry", "PushButton", "RadioButton", "Slider"),
    *("Switch", "TextEntry", "Thumbwheel", "TriStateSwitch"),
)
ALIKE = {
    **{(kind, "frame"): _SAME_FRAMES for kind in _SHOWS},
    **{(kind, "frame"): _SAME_FRAMES_TO_PRESS for kind in _PRESSED},
    # An `a` effect goes from the back color to white, and the entry is white.
    ("NumericEntry", "value.back_effect"): {
        frozenset((f"{name}_{number}A", f"{name}_{number + 1}A"))
        for name, number in (
            *product(("HORIZONTAL", "VERTICAL", "DIAGONAL_UP", "DIAGONAL_DOWN"), (1, 3)),
            ("CENTER", 1),
        )
    },
    # The docstring of `to_svg` says that a switch is a simple drawing. It points at the same text as in C-more.
    ("Switch", "object_style"): {
        frozenset(("SLIDE_ACROSS", "LEVER_ACROSS")),
        frozenset(("SLIDE_UP", "LEVER_UP")),
    },
    # In C-more's simulator, only the place of the center differed.
    ("AnalogMeter", "object_style"): {
        frozenset(("STYLE_1", "STYLE_5")),
        *(
            frozenset(pair)
            for pair in combinations([f"STYLE_{number}" for number in (2, 3, 4, 6, 7, 8)], 2)
        ),
    },
    # It says what a press does.
    ("Thumbwheel", "object_style"): {frozenset(("POPUP", "DIRECT"))},
    # The value is not below 0, so it has the same digits in each.
    ("Thumbwheel", "data_type"): {
        frozenset(pair) for pair in combinations(("SIGNED", "UNSIGNED", "FLOATING_POINT"), 2)
    },
}


_POOL: list[Any] = [
    *(1, 2, 3, 7, 40, 500, 0, 0.5, "Other", (1, 2, 3), Font("Arial", 9), Font("Arial", 33)),
    Font("KOYO6x8LO", 6),  # C-more Micro has it for the text of a tag.
    Picture(2, 1, bytes(6)),
]


MARK = "#ff00ff"


def _others(prop: Any, old: Any) -> Iterator[Any]:
    """Yield other values for the setting *prop*, which has the value *old*."""
    rule = single(prop.rule)
    if isinstance(rule, TagRef):
        found: list[Any] = [
            name
            for name in ("Bit", "Other", "Whole", "Text")
            if TAGS[name].data_type in rule.types.types
        ]
    elif isinstance(rule, Choice):
        found = [each if rule.enum is None else rule.enum(each) for each in sorted(rule.values)]
    elif isinstance(rule, Flag | OnOff):
        found = [True, False]
    else:
        found = [each for each in _POOL if rule.check(each) is None]
    if isinstance(prop.rule, Each):
        count = len(old) if isinstance(old, tuple) else 1
        found = [(each,) * count for each in found]
        if isinstance(old, tuple):
            found.append(old[::-1])
    yield from (each for each in found if each != old)


def _picture(obj: StyledObject, size: Any, values: dict[str, Any]) -> str:
    """Return the picture with its marks, and without the texts that say why."""
    svg = to_svg(objects.Screen(1, "S", (obj,)), size, values=values)
    return re.sub(r"<title>.*?</title>", "", svg, flags=re.DOTALL)


def _looks(obj: StyledObject, prop: Any, size: Any) -> list[tuple[Any, list[str]]]:
    """Return the values of the setting *prop* that the panel accepts, with a picture for each of `VALUES`.

    The first value is that of *obj*.
    """
    old, found = get_field(obj, prop.path), []
    for value in (old, *_others(prop, old)):
        with contextlib.suppress(ValueError):  # Such as 5 digits, 8 of them after the point.
            other = with_fields(obj, {prop.path: value})
            pictures = [_picture(other, size, values) for values in VALUES]
            if value == old or not (size.micro and any(refusals(other))):
                found.append((value, pictures))
    return found


def _changes(looks: list[tuple[Any, list[str]]]) -> bool:
    """Return whether one of the values changes a picture without a mark, or gives it one.

    Return True too if the panel accepts no other value, or if the object has a mark with each of `VALUES`.
    """
    usual, others = looks[0][1], [pictures for _, pictures in looks[1:]]
    unmarked = [n for n, picture in enumerate(usual) if MARK not in picture]
    return (
        not others or not unmarked or any(each[n] != usual[n] for each in others for n in unmarked)
    )


def _alike(looks: list[tuple[Any, list[str]]]) -> set[frozenset[str]]:
    """Return each two values that have the same pictures without a mark. None is the default, so it is not here."""
    named = [
        (value.name, pictures)
        for value, pictures in looks
        if isinstance(value, Enum) and not any(MARK in picture for picture in pictures)
    ]
    return {frozenset((a, b)) for (a, one), (b, two) in combinations(named, 2) if one == two}


@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_EA3_4IN], ids=["cm5", "micro"])
def test_most_settings_change_the_picture_or_give_a_mark(size: Any, tmp_path: Path) -> None:
    """A setting can be in several objects of a type. It counts if it changes one of them."""
    same: dict[str, set[str]] = {}
    alike: dict[tuple[str, str], set[frozenset[str]]] = {}
    for obj in _objects(tmp_path, size).values():
        kind = type(obj).__name__
        looks = {p.path: _looks(obj, p, size) for p in obj.SETTINGS if not NEVER.fullmatch(p.path)}
        same[kind] = same.get(kind, {*looks}) & {p for p in looks if not _changes(looks[p])}
        for path, each in looks.items():
            pairs = _alike(each)
            alike[kind, path] = alike.get((kind, path), pairs) & pairs
    for kind, paths in same.items():
        more = (SAME_ON_A_MICRO if size.micro else SAME_ON_A_CM5).get(kind, set())
        assert paths == SAME.get(kind, set()) | more, kind
    found = {key: pairs for key, pairs in alike.items() if pairs and key[1] not in same[key[0]]}
    assert found == ({} if size.micro else ALIKE)


def _named(svg: str) -> list[str]:
    """Return the tags that the texts of the mark of *svg* name."""
    said = "".join(re.findall(r"values= has no value for (.*?)\.", svg))
    return re.findall(r"'(\w+)'", said)


@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_EA3_4IN], ids=["cm5", "micro"])
@pytest.mark.parametrize("visible", [False, True])
def test_an_object_that_lacks_the_value_of_one_of_its_tags_has_a_mark(
    size: Any, visible: bool, tmp_path: Path
) -> None:
    """A tag decides the look if another value for it changes the picture. The test finds that out itself."""
    several = set()
    for call, usual in _objects(tmp_path, size).items():
        condition = {"visibility.enabled": True, "visibility.tag": "Bit"}
        obj = with_fields(usual, condition) if visible else usual
        names = {name for _, name, _ in obj.used_tags()}
        trials = {name: {0, 1, *(v[name] for v in VALUES)} for name in names}
        decide = {
            name
            for name in names
            for values in VALUES
            if TAGS[name].data_type != STRING
            and len({_picture(obj, size, {**values, name: each}) for each in trials[name]}) > 1
        }
        # The first two show no value. A text has only one tag.
        shown = call in ("text_lookup", "trend", "text_display", "text_entry")
        decide |= {name for name in names if shown and name != "Bit"}
        for name, values, state in product(names, VALUES, ("off", "on")):
            left = {key: value for key, value in values.items() if key != name}
            svg = to_svg(objects.Screen(1, "S", (obj,)), size, values=left, state=state)
            missing = [name] if name in decide and len(decide) > 1 else []
            assert _named(svg) == missing, (call, name)
            assert MARK in svg or not missing, (call, name)
        several |= {call} if len(decide) > 1 else set()
    if visible:
        # A press writes the tag of the plain button, which looks the same while it is on and off.
        assert several == {*_objects(tmp_path, size)} - {"plain button"}
    else:
        assert several == {"bit selector", "bar with a target tag" if size.micro else "valve"}


@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_EA3_4IN], ids=["cm5", "micro"])
def test_only_the_objects_whose_values_pycmore_does_not_know_have_a_mark(
    size: Any, tmp_path: Path
) -> None:
    objects = _objects(tmp_path, size)
    for values in VALUES:
        marked = {name for name, obj in objects.items() if MARK in _picture(obj, size, values)}
        assert marked == {"text_lookup", "trend"}


def test_the_objects_are_all_types_that_show_a_value(tmp_path: Path) -> None:
    shown = {type(obj).__name__ for obj in _objects(tmp_path, PANEL_7IN).values()}
    has_tag = {
        name
        for name, cls in CLASSES.items()
        if any(
            isinstance(single(p.rule), TagRef) and not p.path.startswith("visibility")
            for p in cls.SETTINGS
        )
    }
    # A popup has its own picture. The next two show only their text. The last one needs C-more Micro's drawings.
    assert has_tag - shown == {"ShowPopupWindow", "IncDecValue", "Recipe", "GraphicIndicatorLight"}


@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_EA3_4IN], ids=["cm5", "micro"])
def test_a_tag_that_nobody_knows_gives_the_picture_of_every_type_or_a_mark(
    size: Any, tmp_path: Path
) -> None:
    def picture_of(obj: StyledObject, values: dict[str, Any]) -> str:
        """Return the picture without the spaces before a number and without the box around them."""
        svg = re.sub(
            r'<g class="digits">(.*?)</g>',
            lambda digits: re.sub("<[^>]*>", "", digits[1]).strip(),
            _picture(obj, size, values),
            flags=re.DOTALL,
        )
        return re.sub(r' textLength="[^"]*"|(?<=>) +', "", svg)

    marked, clear = set(), set()
    for call, obj in _objects(tmp_path, size).items():
        for _, name, types in obj.used_tags():
            for value in ("Lemon", 0, 1, 2, 72, -7, 72.5, 12345):
                kinds = [kind for kind in types.types if held_problem(value, {kind}) is None]
                if not kinds:
                    continue
                values = {**VALUES[0], name: value}
                others = {key: tag for key, tag in TAGS.items() if key != name}
                pictures = {
                    picture_of(
                        replace(obj, known_tags={**others, name: Tag(name, kind, data_count=20)}),
                        values,
                    )
                    for kind in kinds
                }
                unknown = picture_of(replace(obj, known_tags=others), values)
                if len(pictures) > 1:
                    assert MARK in unknown, (call, value)
                    marked.add(call)
                else:
                    assert {unknown} == pictures, (call, value)
                    clear.add(call)
    assert "bar" in marked and "lamp" in clear - marked
