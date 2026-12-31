"""The objects that `devtools/editor_objects.py` lets the EA9 editor 6.80 and C-more Micro 4.51 make.

Each entry is one object: its type and the tags that the script chooses in its dialog. The script changes nothing
else there.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from pycmore.ea9._panels import PANEL_7IN, PANEL_EA3_4IN
from pycmore.ea9.build import Panel, Screen
from pycmore.ea9.kinds.texts import text
from pycmore.ea9.micro import write_micro
from pycmore.ea9.project import write_ea9
from pycmore.tags import Tag, TagDataType

T = TagDataType
FIXTURES = Path(__file__).parent / "fixtures"
PROJECTS = ("numbers", "others")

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
_GROUPS = (_BITS, BINARY, WHOLE, NUMBERS, ("TEXT_1",), (*_BITS, *NUMBERS))

# The titles of the dialogs that are not the names in the Object List.
TITLES = {
    "IncDecValue": ("Increment / Decrement Value", "Increment/Decrement Value"),
    "ChangeScreen": ("Screen Change Push Button",),
    "RecipeButton": ("Recipe",),
    "AdjustContrast": ("Adjust Display", "Adjust Panel Contrast"),
}


@dataclass(frozen=True)
class Entry:
    """An object: its type, the tags to choose, and how many boxes for a tag its dialog has."""

    type_name: str
    tags: tuple[str, ...] = ()
    boxes: int = 0


def _each(type_name: str, tags: tuple[str, ...], boxes: int = 1) -> list[Entry]:
    return [Entry(type_name, (tag,), boxes) for tag in tags]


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
        *_each("MultiStateIndicator", WHOLE),
        *_each("LookupText", WHOLE),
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
        Entry("Recipe"),
        Entry("CallRecipe"),
        Entry("LineTrendGraph"),
        Entry("ShowPopupWindow", ("BIT_1",), 1),
        Entry("StaticBitmap"),
        Entry("AnimationBitmap"),
        Entry("DynamicBitmap", ("BIT_1",), 1),
        Entry("BitmapButton", BITS, 2),
        *_each("MultiStateBitmap", WHOLE),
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
        Entry("HistoricalGraph"),
        Entry("LineGraph"),
        Entry("StaticBitmap"),
        Entry("DynamicBitmap", ("BIT_1",), 1),
        Entry("BitmapButton", BITS, 2),
        *_each("MultiStateBitmap", WHOLE),
    ],
}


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


def write_blank(path: Path, micro: bool) -> None:
    """Write a project with `TAGS` and one screen that has only a short text."""
    with (
        Panel(PANEL_EA3_4IN if micro else PANEL_7IN, tags=TAGS) as hmi,
        Screen(1, "One", title_bar=False),
    ):
        text("x", at=(2, 2, 40, 30))
    (write_micro if micro else write_ea9)(path, hmi)
