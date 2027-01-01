"""Compare the settings and the numbers of `pycmore.ea9` with the installed C-more Micro 4.51.

The tests skip if the program is missing, and fail instead if `PYCMORE_MICRO=1`. They start no EA1-PGM.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

from micro_bindings import EXE, micro_dll, micro_ids, micro_names  # noqa: E402
from micro_state import PROGRAM  # noqa: E402

from pycmore.ea9 import _micro  # noqa: E402
from pycmore.ea9._micro import _FRAME, _VALUES, PANELS, TARGETS, TYPES  # noqa: E402
from pycmore.ea9._number_formats import FORMATS  # noqa: E402
from pycmore.ea9._schema import ButtonAction, Condition, Justify  # noqa: E402
from pycmore.ea9.kinds import CLASSES  # noqa: E402
from pycmore.ea9.kinds.up_downs import NumberFormat, StepOperation  # noqa: E402
from pycmore.tags import TagDataType  # noqa: E402

# The name that EA1-PGM has for the setting of each field.
NAMES = {
    "name": "Name",
    "description": "Description",
    "frame": "DisplayFrameEx",
    "tag": "Tag",
    "tags": "TagArray",
    "texts": "TextArray",
    "font": "TextFont",
    "alignment": "TextAlignment",
    "label.back_effect": "LabelBackEffect",
    "action": "ActuatorType",
    "object_style": "ObjectStyle",
    "screen": "ScreenNumber",
    "keypad": "KeyPad",
    "justify": "Justify",
    "total_digits": "TotalDigits",
    "fractional_digits": "FractionalDigits",
    "comma_separator": "Use1000Separator",
    "prefix": "FormatPrefix",
    "suffix": "FormatSurfix",
    "use_decimal_point_tag": "UseDecimalPointTag",
    "decimal_point_tag": "DecimalPointTag",
    "range.enabled": "Range",
    "range.minimum": "RangeMin",
    "range.maximum": "RangeMax",
    "scaling.enabled": "Scale",
    "scaling.plc1": "ScalePLC1",
    "scaling.plc2": "ScalePLC2",
    "scaling.display1": "ScaleDisplay1",
    "scaling.display2": "ScaleDisplay2",
    "visibility.tag": "VisibleTag",
    "visibility.condition": "VisibleCondition",
    "visibility.value": "VisibleValue",
    "label.shown": "Label",
    "label.text": "LabelText",
    "label.text_color": "LabelForeColor",
    "label.back_color": "LabelBackColor",
    "label.font": "LabelFont",
    "label.alignment": "LabelAlignment",
    "label.position": "LabelPosition",
    "line_color": "LineColor",
    "line_style": "LineStyle",
    "line_width": "LineWidth",
    "on_color": "OnFillColor",
    "fill": "Fill",
    "corner": "RatioOffset",
    "sides": "Polygon",
    "ellipse": "Ellipse",
    "ends": "ObjectStyle",
    "turn": "Turn",
    "lamp": "IndicatorTag",
    "read_tag": "ReadTag",
    "write_tag": "WriteTag",
    "data_type": "DataType",
    "operation": "Operate",
    "add_amount": "AddAmount",
    "subtract_amount": "SubtractAmount",
    "tag_option": "TagOption",
    "button_count": "ButtonNum",
    "back_color": "ObjectBackColor",
    "back_effect": "ObjectBackEffect",
    "on_texts": "OnTextArray",
    "off_texts": "OffTextArray",
    "angle": "Angle",
    "numbers": "SourceValuea",
    "data_types": "DataTypeArray",
    "sources": "SourceSelect",
    "source_tags": "SrcTagArray",
    "byte_swap": "ByteSwap",
    "divisions.major": "MajorDivision",
    "divisions.minor": "MinorDivision",
    "divisions.color": "DivisionColor",
    "divisions.tick_numbers": "TickNumber",
    "movement": "Movement",
    "needle_color": "NeedleColor",
    "normal_color": "NormalColor",
    "target.tag": "TargetTag",
    "target.color": "LineColor",
    "target.bar_color": "HighColor",
    "target.track_color": "High2Color",
}
for group, start in {"on": "On", "off": "Off", "content": "", "value": ""}.items():
    NAMES |= {
        f"{group}.text": f"{start}Text",
        f"{group}.text_color": f"{start}TextForeColor",
        f"{group}.back_color": f"{start}TextBackColor",
        f"{group}.back_effect": f"{start}TextBackEffect",
        f"{group}.font": f"{start}TextFont",
        f"{group}.alignment": f"{start}TextAlignment",
        f"{group}.text_blink": f"{start}TextForeBlink",
        f"{group}.back_blink": f"{start}TextBackBlink",
    }
# The names of a type with one or more pictures. `OWN_NAMES` has those that another type uses too.
NAMES |= {
    "picture": "BmpName",
    "pictures": "BmpName",
    "keep_ratio": "BmpMaintainRatio",
    "stretch": "BmpStretch",
    "back_colors": "BmpBackColorArray",
    "transparent": "BmpTransparent",
    "transparent_color": "OnTransparentColor",
    "transparent_colors": "BmpTransparentColor",
    "count": "NumberOfBmp",
    "values": "BmpNumber",
    "other_value": "DefaultAction",
    "all_screens": "AllScreen",
    "screens": "ScreenNoArray",
    "object_type": "ObjectType",
    "button_text": "DisplayContents",
    "popup_style": "CallPopupButtonStyle",
}
for group, start in (("on", "On"), ("off", "Off")):
    NAMES |= {
        f"{group}.picture": f"{start}BmpName",
        f"{group}.keep_ratio": f"{start}BmpMaintainRatio",
        f"{group}.stretch": f"{start}BmpStretch",
        f"{group}.transparent": f"{start}BmpTransparent",
        f"{group}.transparent_color": f"{start}TransparentColor",
    }
for band, start in (("low_low", "Low2"), ("low", "Low"), ("high", "High"), ("high_high", "High2")):
    NAMES |= {
        f"{band}.enabled": f"{start}Alarm",
        f"{band}.color": f"{start}Color",
        f"{band}.source": f"{start}Tag",
        f"{band}.value": f"{start}Value",
    }
# The names that differ in one type.
OWN_NAMES = {
    ("IndicatorButton", "tag"): "ButtonTag",
    ("BitmapButton", "tag"): "ButtonTag",
    ("StaticBitmap", "back_color"): "BmpBackColorArray",
    ("StaticBitmap", "back_effect"): "BmpBackEffect",
    ("StaticBitmap", "alignment"): "BmpAlignment",
    **{
        (name, f"{state.lower()}.back_color"): f"{state}BmpBackColor"
        for name in ("DynamicBitmap", "BitmapButton")
        for state in ("On", "Off")
    },
    ("Recipe", "tags"): "DestTagArray",
    ("TextEntry", "tag"): "StringTag",
    ("TextEntry", "password"): "Password",
    ("DynamicText", "tag"): "StringTag",
    ("Recipe", "texts"): None,
    # No picture shows what "Low2Color" is. In the simulator, it was the color of the track.
    ("BarMeter", "bar_color"): "LowColor",
    ("BarMeter", "track_color"): "Low2Color",
    ("BarMeter", "divisions.shown"): "ShowDivisions",
    ("BarMeter", "divisions.position"): "BarPosition",
    ("BarMeter", "divisions.major"): "DivisionNumOfMajor",
    ("BarMeter", "divisions.minor"): "DivisionNumOfMinor",
    ("BarMeter", "divisions.decimals"): "PrecisionForFloat",
    ("AnalogMeter", "divisions.shown"): "Division",
    ("AnalogMeter", "divisions.decimals"): "DecimalPoint",
    ("LineTrendGraph", "line_colors"): "PenColor",
    ("LineTrendGraph", "line_styles"): "PenStyle",
    ("LineTrendGraph", "point_styles"): "PointStyle",
    ("LineTrendGraph", "sample_by"): "SampleRateSetup",
    ("LineTrendGraph", "interval"): "SampleRate",
    ("LineTrendGraph", "interval_unit"): "TimeUnit",
    ("LineTrendGraph", "trigger_tag"): "SampleRateTag",
    ("LineTrendGraph", "trigger_state"): "TriggerEdge",
    ("LineTrendGraph", "stored_points"): "StoreSample",
    ("LineTrendGraph", "points"): "SamplePerChat",
    ("LineTrendGraph", "range.minimum"): "RangeMin",
    ("LineTrendGraph", "range.maximum"): "RangeMax",
    ("LineTrendGraph", "decimals"): "DecimalPoint",
    ("LineTrendGraph", "chart_color"): "ObjectBackColor",
    ("LineTrendGraph", "chart_effect"): "ObjectBackEffect",
    ("LineTrendGraph", "axis_color"): "AxisTickColor",
    ("LineTrendGraph", "buttons.stop"): "DisplayStop",
    ("LineTrendGraph", "buttons.clear"): "DisplayClear",
    **{
        ("LineTrendGraph", f"{axis.lower()}_axis.{path}"): f"{axis}-Axis{name}"
        for axis in "XY"
        for path, name in {
            "shown": "Division",
            "major": "MajorDivision",
            "minor": "MinorDivision",
            "grid": "Grid",
            "tick_numbers": "TickNumber",
            "title_shown": "Label",
            "title": "LabelText",
            "title_color": "LabelColor",
        }.items()
    },
}
# These names do not prove what the setting does, and no picture shows it. Somebody must check these fields in
# the dialogs of EA1-PGM.
UNCLEAR = {
    "use_display_tag": "SingleTag",  # The simulator of an EA3-T4CL does the same with True and with False.
    # The name sounds like the tag that the entry writes. In the dialog of EA9, it is the Data Display Tag.
    "display_tag": "EntryTag",
    "visibility.enabled": "Visible",  # It does not say that True turns the condition on.
    "fixed": "DrawFix",
}


def _installed(file: Path) -> Path:
    """Return *file*. If it is missing, skip the test, or fail it if `PYCMORE_MICRO=1`."""
    if not file.is_file():
        message = f"C-more Micro is not installed: there is no {file}."
        if os.environ.get("PYCMORE_MICRO") == "1":
            pytest.fail(message)
        pytest.skip(message)
    return file


def _printed(setting: str) -> dict[int, str]:
    """Return the name of each value of *setting*, by its number, as EA1-PGM prints a project."""
    lines = _installed(PROGRAM / "Print.ini").read_text(encoding="cp1252").splitlines()
    found = {}
    for line in lines[lines.index(f"[DISPID_EZ_{setting}]") + 1 :]:
        if line.startswith("["):
            break
        if "=" in line:
            number, _, name = line.partition("=")
            found[int(number)] = name.strip()
    return found


def _ids(name: str) -> set[int]:
    """Return the IDs that the DLL of the type *name* lists."""
    _installed(micro_dll(name))
    found = micro_ids(name)
    assert not isinstance(found, str), found
    return set(found)


@pytest.mark.parametrize("name", TYPES)
def test_the_settings_are_those_of_the_program(name: str) -> None:
    kind = TYPES[name]
    assert kind.settings == _ids(kind.name)


@pytest.mark.parametrize("name", TYPES)
def test_the_setting_of_a_field_has_the_name_of_ea1_pgm(name: str) -> None:
    # Two swapped IDs would show here, also for a setting that no picture shows.
    _installed(EXE)
    names, kind = micro_names(), TYPES[name]
    fields = {
        p.path: names.get(kind.renamed.get(p.id, p.id))
        for p in CLASSES[name].SETTINGS
        if kind.accepts(p.id) and p.id not in kind.apart
    }
    wanted = NAMES | UNCLEAR
    assert fields == {path: OWN_NAMES.get((name, path), wanted.get(path)) for path in fields}


def test_the_settings_without_a_field_have_the_names_of_ea1_pgm() -> None:
    _installed(EXE)
    names = micro_names()
    keys = (_micro._GOTOSCREEN, _micro._SCREENNAME, _micro._SCREENNUMBER)
    assert [names[key] for key in keys] == ["GoToScreen", "ScreenName", "ScreenNumber"]
    assert (names[_micro._ORDER], names[_micro._DATATYPE]) == ("TabIndex", "DataType")


def test_an_action_has_the_number_of_ea1_pgm() -> None:
    # A wrong number changes what a press does to a machine.
    names = {action.value: action.name.replace("_", " ").title() for action in ButtonAction}
    assert _printed("ACTUATORTYPE") == names


@pytest.mark.parametrize("name", TYPES)
def test_a_comparison_has_the_number_of_ea1_pgm(name: str) -> None:
    # The dialog of each type lists the comparisons and stores the position of the chosen one from 0. The
    # list is in the form of Delphi: a byte 6 and the length come before each text.
    signs = {
        Condition.EQUAL: "=",
        Condition.NOT_EQUAL: "<>",
        Condition.LESS: "<",
        Condition.GREATER: ">",
        Condition.LESS_OR_EQUAL: "<=",
        Condition.GREATER_OR_EQUAL: ">=",
    }
    texts = [signs[condition].encode() for condition in sorted(Condition)]
    listed = b"".join(bytes((6, len(text))) + text for text in texts)
    dialog = _installed(PROGRAM / f"OBJPPG_EATx{TYPES[name].name}.dll").read_bytes()
    at = dialog.index(b"cmbCondition\x04Left")
    assert dialog.index(b"Items.Strings\x01" + listed + b"\x00", at) - at < 400


def test_the_numbers_of_an_up_down_are_those_of_ea1_pgm() -> None:
    # A wrong number makes the button subtract in place of adding, or read the tag as another type.
    assert _printed("OPERATE") == {0: "Increment", 1: "Decrement"}
    assert (StepOperation.ADD, StepOperation.SUBTRACT) == (0, 1)
    names = {number: name.partition(" ")[0] for number, name in _printed("DATATYPE").items()}
    formats = {f.value: f.name for f in NumberFormat}
    assert formats == {
        0: "SIGNED",
        1: "UNSIGNED",
        2: "OCTAL",
        3: "HEX",
        4: "BCD",
        5: "FLOATING_POINT",
    }
    assert names == {0: "Signed", 1: "Dec", 2: "Oct", 3: "Hex", 4: "BCD", 5: "Float"}


def test_the_other_numbers_are_those_of_ea1_pgm() -> None:
    names = {number: name.partition(" ")[0] for number, name in _printed("DATATYPE").items()}
    assert (names[0], names[1], names[4], names[5]) == ("Signed", "Dec", "BCD", "Float")
    for data_type, number in FORMATS.items():
        assert TagDataType(data_type).value.startswith(names[number])
    assert _printed("JUSTIFY") == {j.value: j.name.replace("_", " ").title() for j in Justify}
    frames = _printed("DISPLAYFRAMEEX")
    named = {ea9: frames[number or 0] for ea9, number in _VALUES[_FRAME].items()}
    assert named == {0: "None", 1: "Theme", 16: "Line", 25: "Button-2", 18: "Button-3"}


def test_the_target_of_a_screen_button_has_the_number_of_ea1_pgm() -> None:
    # `read_micro` says in a loss what each number but 3 does. The button of 3 goes to `ChangeScreen.screen`.
    assert _printed("GOTOSCREEN") == {
        0: "Power Up Screen",
        1: "Forward Screen",
        2: "Previous Screen",
        3: "Other Screen",
    }
    assert TARGETS.keys() == {0, 1, 2}


def test_the_panels_have_the_sizes_of_ea1_pgm() -> None:
    lines = _installed(PROGRAM / "HMIType.ini").read_text(encoding="cp1252").splitlines()
    sizes, number = {}, -1
    for line in lines:
        if line.startswith("[HMIType"):
            number = int(line.strip("[]").removeprefix("HMIType"))
        elif line.startswith("Screen Pixeles="):
            width, _, height = line.partition("=")[2].partition("x")
            sizes[number] = (int(width), int(height))
    assert {n: sizes[n] for n in PANELS} == PANELS
    # Every panel that the program offers is in the table.
    offered = lines[lines.index("[ADC]") + 1 : lines.index("[HMIType0]")]
    assert {int(x.partition("=")[2]) for x in offered if "=" in x and x[0] != ";"} == set(PANELS)


@pytest.mark.parametrize(
    ("name", "arrays"),
    [("RadioButton", {0xB08D, 0xE2A3, 0xE2A8}), ("ScreenSelector", {0xB731})],
)
def test_an_array_has_the_id_of_pycmore(name: str, arrays: set[int]) -> None:
    # The DLL lists 0x388D, 0x6AA3, 0x6AA8 and 0x3F31. A dataclass of pycmore has the IDs of EA9.
    assert arrays <= {key for key in _ids(name) if key & 0x8000}
