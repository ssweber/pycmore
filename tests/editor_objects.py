"""The objects that `devtools/editor_objects.py` lets the EA9 editor 6.80 and C-more Micro 4.51 make.

Each entry is one object: its type and the tags that the script chooses in its dialog. The script changes nothing
else there.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path

from pycmore.screens import (
    PANEL_7IN,
    PANEL_EA3_4IN,
    Panel,
    Popup,
    Screen,
    button,
    recipe_table_button,
    text,
    write_ea9,
    write_micro,
)
from pycmore.tags import Tag, TagDataType

T = TagDataType
FIXTURES = Path(__file__).parent / "fixtures"
PROJECTS = ("numbers", "others", "recipes")
SHEET = "Doughs"

TAGS = [
    Tag("BIT_1", T.DISCRETE),
    Tag("BIT_2", T.DISCRETE),
    Tag("S16", T.SIGNED_INT_16),
    Tag("U16", T.UNSIGNED_INT_16),
    Tag("S32", T.SIGNED_INT_32),
    Tag("U32", T.UNSIGNED_INT_32),
    Tag("B16", T.BCD_INT_16),
    Tag("B32", T.BCD_INT_32),
    Tag("F32", T.FLOATING_PT_32),
    Tag("TEXT_1", T.ASCII_STRING, data_count=20),
]
BITS = ("BIT_1", "BIT_2")
BINARY = ("S16", "U16", "S32", "U32")
WHOLE = ("S16", "U16", "S32", "U32", "B16", "B32")
NUMBERS = (*WHOLE, "F32")
# The tags that the Tag Name Database of C-more Micro shows for a box, in its order.
# Two system tags are bits.
_BITS = ("SYS DISABLE SYSTEM", "SYS GO TO SETUP MENU", *BITS)
_ALL = (*_BITS, *NUMBERS, "TEXT_1")
_GROUPS = (_BITS, BINARY, WHOLE, NUMBERS, ("TEXT_1",), (*_BITS, *WHOLE), _ALL)

# The titles of the dialogs that are not the names in the Object List.
TITLES = {
    "IncDecValue": ("Increment / Decrement Value", "Increment/Decrement Value"),
    "ChangeScreen": ("Screen Change Push Button",),
    "RecipeButton": ("Recipe",),
    "AdjustContrast": ("Adjust Display", "Adjust Panel Contrast"),
}


@dataclass(frozen=True)
class Entry:
    """An object: its type, the tags to choose, and how many boxes for a tag its dialog has.

    *steps* are what else the editor asks for before it accepts the object. `Maker._do` in
    `devtools/editor_objects.py` does them.
    """

    type_name: str
    tags: tuple[str, ...] = ()
    boxes: int = 0
    steps: tuple[tuple[str, ...], ...] = ()


def _each(
    type_name: str,
    tags: tuple[str, ...],
    boxes: int = 1,
    steps: tuple[tuple[str, ...], ...] = (),
) -> list[Entry]:
    return [Entry(type_name, (tag,), boxes, steps) for tag in tags]


_PEN = (("tab", "Pen"), ("tag",))
_MESSAGE = (("tab", "Message"), ("press", "Add New"))
_IMAGE = (("tab", "Image"), ("add picture",))
_RECIPE = (
    *(("tab", "Recipe"), ("press", "Add"), ("dialog", "Add/Edit Recipe")),
    *(("tag",), ("press", "Add"), ("leave", "Close")),
)
# C-more Micro refuses a recipe without a value: "Error OBJ-106 : Value is not within range".
_RECIPE_WITH_VALUE = (*_RECIPE[:4], ("type", "0"), *_RECIPE[4:])


_EA9 = {
    "numbers": [
        *_each("NumericEntry", NUMBERS),
        *_each("NumericDisplay", NUMBERS),
        *(Entry("IncDecValue", (tag, tag), 2) for tag in NUMBERS),  # The tags to write and to read.
        *_each("Slider", NUMBERS),
        *_each("AnalogMeter", NUMBERS),
        *_each("BarMeter", NUMBERS),
        *_each("Thumbwheel", ("U16", "B16")),
        *_each("RadioButton", BINARY),
        *_each("LookupText", WHOLE),
        *_each("MultiStateIndicator", WHOLE, steps=_MESSAGE),
        *_each("MultiStateBitmap", WHOLE, steps=_IMAGE),
        *_each("LineTrendGraph", NUMBERS, 0, _PEN),
        *_each("Recipe", NUMBERS, 0, _RECIPE),
    ],
    "others": [
        Entry("PushButton", ("BIT_1",), 1),
        Entry("Switch", ("BIT_1",), 1),
        Entry("IndicatorButton", BITS, 2),
        Entry("TriStateSwitch", BITS, 2),
        Entry("IndicatorLight", ("BIT_1",), 1),
        Entry("ValveIndicator", BITS, 2),
        Entry("TextEntry", ("TEXT_1",), 1),
        Entry("DynamicText", ("BIT_1", "TEXT_1"), 2),
        Entry("Line"),
        Entry("Rectangle"),
        Entry("Circle"),
        Entry("StaticText"),
        Entry("AnalogClock"),
        Entry("DigitalClock"),
        Entry("ChangeScreen"),
        Entry("ScreenSelector"),
        Entry("AdjustContrast"),
        Entry("SetLanguage"),
        Entry("VolumeControl"),
        Entry("ActiveScreenSaver"),
        Entry("IncDecHour"),
        Entry("AlarmMessage2"),
        Entry("QR"),
        Entry("CallRecipe", steps=(("list", SHEET),)),
        Entry("ShowPopupWindow", ("BIT_1",), 1, (("list", "3"),)),
        Entry("StaticBitmap", steps=(("disk",),)),
        Entry("AnimationBitmap", steps=(("add picture",),)),
        Entry("DynamicBitmap", ("BIT_1",), 1, (("disk", "0"), ("disk", "1"))),
        Entry("BitmapButton", BITS, 2, (("disk", "0"), ("disk", "1"))),
    ],
}
_MICRO = {
    "numbers": [
        *_each("NumericEntry", NUMBERS),
        *_each("NumericDisplay", NUMBERS),
        *_each("IncDecValue", NUMBERS),
        *_each("AnalogMeter", NUMBERS),
        *_each("BarGraph", NUMBERS),
        *_each("RadioButton", BINARY),
        *_each("LookupText", WHOLE),
        *_each("MultiStateBitmap", WHOLE, steps=_IMAGE),
        *_each("LineGraph", NUMBERS, 0, _PEN),
    ],
    "others": [
        Entry("PushButton", ("BIT_1",), 1),
        Entry("IndicatorButton", BITS, 2),
        Entry("TriStateSwitch", BITS, 2),
        Entry("IndicatorLight", ("BIT_1",), 1),
        Entry("GraphicIndicatorLight", ("BIT_1",), 1),
        Entry("TextEntry", ("TEXT_1",), 1),
        Entry("DynamicText", ("BIT_1", "TEXT_1"), 2),
        Entry("Line"),
        Entry("Rectangle"),
        Entry("Circle"),
        Entry("StaticText"),
        Entry("ScreenChangePushButton"),
        Entry("ScreenSelector"),
        Entry("AdjustContrast"),
        Entry("RecipeButton"),
        Entry("StaticBitmap", steps=(("disk",),)),
        Entry("DynamicBitmap", ("BIT_1",), 1, (("disk", "0"), ("disk", "1"))),
        Entry("BitmapButton", BITS, 2, (("disk", "0"), ("disk", "1"))),
    ],
    "recipes": _each("RecipeButton", NUMBERS, 0, _RECIPE_WITH_VALUE),
}


def projects(micro: bool) -> tuple[str, ...]:
    """Return the names of the projects of one program. In the EA9 editor, the recipes are in "numbers"."""
    return tuple(_MICRO if micro else _EA9)


def entries(project: str, micro: bool) -> list[Entry]:
    return (_MICRO if micro else _EA9)[project]


def fixture(project: str, micro: bool) -> Path:
    if micro:
        return FIXTURES / "cmore-micro" / "v4.51" / f"editor_{project}.mgp"
    return FIXTURES / "ea9" / "v6.80" / f"editor_{project}.eap9"


def fitting(tag: str, count: int) -> tuple[str, ...]:
    """Return the tags in a list of *count* tags that has *tag*."""
    found = [group for group in _GROUPS if tag in group and len(group) == count]
    if len(found) != 1:
        raise ValueError(f"No group of tags has {tag} and {count} tags.")
    return found[0]


def picture() -> bytes:
    """Return a BMP file with 20 x 20 red pixels."""
    pixels = b"\x20\x20\xc0" * 20 * 20
    size = 54 + len(pixels)
    head = struct.pack("<2sIHHI", b"BM", size, 0, 0, 54)
    return (
        head + struct.pack("<IiiHHIIiiII", 40, 20, 20, 1, 24, 0, len(pixels), 0, 0, 0, 0) + pixels
    )


def write_blank(path: Path, micro: bool) -> None:
    """Write a project with `TAGS`, where screen 1 has only a short text.

    The one for the EA9 editor also has a recipe sheet and a popup window, because an object can need them.
    """
    with Panel(PANEL_EA3_4IN if micro else PANEL_7IN, tags=TAGS) as hmi:
        with Screen(1, "One", title_bar=False):
            text("x", at=(2, 2, 40, 30))
        if not micro:
            with Screen(2, "Two", title_bar=False):
                recipes = {"White": {"S16": 1}, "Rye": {"S16": 2}}
                recipe_table_button("Table", sheet=SHEET, recipes=recipes, at=(10, 10, 200, 80))
                button("Open", tag="BIT_2", action="set_on", at=(250, 10, 200, 80))
            with Popup(3, "Three", tag="BIT_2"):
                text("y", at=(2, 2, 40, 30))
    (write_micro if micro else write_ea9)(path, hmi)
