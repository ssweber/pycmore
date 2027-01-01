"""The settings that the EA9 editor leaves out of a file, and those that it calculates.

The editor 6.80 leaves out each setting that has its default when it saves a project. On December 25, 2026, it
opened and saved projects with an object for each value of each setting. The values that it left out are in
`_DEFAULTS` and `_OWN_DEFAULTS`. It leaves out no font. An older version writes most defaults into the file.

These are the values that C-more uses for a missing setting. The dialog of the editor can store another value in a new
object, such as the keypad of an entry. Such a value is in the file, so it is not here. `with_defaults` puts a default
into its field where `write_ea9` would choose another value.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from ._micro import RECIPE_ZEROS, with_button_texts, with_zeros
from ._object import ProjectContents, StyledObject, get_field, with_fields
from ._records import ObjectRecord, Property
from ._schema import Alignment, Each, FillEffect, Frame, Justify, One
from .kinds.messages import ALARM_BUTTONS, RESET_COUNT, AlarmView, YearDate

# By the path of the field, or by the last part of the path.
_DEFAULTS: Mapping[str, Any] = {
    "frame": Frame.DEFAULT,
    **dict.fromkeys(("action", "object_style", "sound", "condition", "position", "source"), 0),
    **dict.fromkeys(("text_color", "line_style", "fractional_digits", "date_format"), 0),
    "alignment": Alignment.CENTER,
    "back_color": 12,
    "back_effect": FillEffect.SOLID,
    **dict.fromkeys(("press_delay_seconds", "release_delay_seconds"), 0.5),
    **dict.fromkeys(("visibility.value", "focus.value"), 1.0),
    "justify": Justify.LEADING_SPACES,
    "total_digits": 5,
    **dict.fromkeys(("range.minimum", "scaling.plc1", "scaling.display1"), 0.0),
    **dict.fromkeys(("range.maximum", "scaling.plc2", "scaling.display2"), 65535.0),
    **dict.fromkeys(("stretch", "keep_ratio", "transparent", "display.shown"), False),
    "line_width": 1,
    "fill": True,
    "on_color": 16,
    "off_color": 23,
    "transparent_color": (255, 255, 255),
}
_DIVISIONS = {
    "divisions.shown": True,
    "divisions.major": 5,
    "divisions.minor": 3,
    "divisions.color": 0,
    "divisions.tick_numbers": True,
    "divisions.decimals": 2,
}
_AXES = {
    f"{axis}.{path}": value
    for axis in ("x_axis", "y_axis")
    for path, value in {
        **dict.fromkeys(("shown", "grid", "tick_numbers", "title_shown"), True),
        "major": 4,
        "minor": 2,
        "title_color": 0,
    }.items()
}
_WHEEL_BUTTONS = {
    f"{button}.{path}": value
    for button in ("up", "down")
    for path, value in {"frame": 2, "frame_color": 15, "mark_color": 0}.items()
}
# What differs in one type, or has a meaning only there. None is for a setting whose default is not known.
_OWN_DEFAULTS: Mapping[str, Mapping[str, Any]] = {
    "AnalogClock": {
        **dict.fromkeys(("digit_color", "hand_color"), 0),
        "second_hand": True,
        "second_hand_color": 16,
    },
    "DigitalClock": {"content": 0, "hours_24": True, "seconds": True},
    "SetLanguage": {"language_index": 0},
    "AnalogMeter": {
        **_DIVISIONS,
        "back_color": None,
        **dict.fromkeys(("movement", "needle_style", "needle_color", "fill_effect"), 0),
        "normal_color": 15,
        **{f"{band}.enabled": True for band in ("low_low", "low", "high", "high_high")},
        "low_low.color": 50,
        "low.color": 24,
        "high.color": 33,
        "high_high.color": 16,
    },
    "BarMeter": {
        **_DIVISIONS,
        **dict.fromkeys(("back_color", "display.back_color"), None),
        "bar_color": 16,
        "bar_effect": FillEffect.SOLID,
        "bar_width": 60,
        "track_color": 32,
        "start_angle": 90,
        "sweep": 360,
        "bipolar.enabled": False,
        "bipolar.value": 0.0,
        **dict.fromkeys(("range.maximum", "scaling.plc2", "scaling.display2"), 9999.0),
    },
    "Slider": {
        **_DIVISIONS,
        "divisions.decimals": 0,
        "back_color": None,
        "display.back_color": 15,
        "input_type": 0,
        "track_color": 16,
        "range.maximum": 1000.0,
        **dict.fromkeys(("scaling.plc2", "scaling.display2"), 9999.0),
    },
    "CallRecipe": {
        "access": 1,
        "sheet_rows": 10,
        "sheet_columns": 2,
        "sheet_color": 15,
        "sheet_color_2": 14,
    },
    "ScreenSelector": {
        **dict.fromkeys(("all_screens", "next_page", "previous_page", "rollover"), True),
        **dict.fromkeys(("button_columns", "button_rows"), 5),
        **dict.fromkeys(("object_type", "button_order", "popup_style"), 0),
        "button_text": 2,
    },
    "RadioButton": {"button_count": 2, "tag_option": 1},
    "Circle": {"line_color": 0, "ellipse": False},
    "Line": {"line_color": 16, "ends": 0, "turn": 0},
    "MultiStateIndicator": {"number_type": 0, "other_number": 0},
    "MultiStateBitmap": {"other_value": 0},
    "QR": dict.fromkeys(("error_correction", "version", "mask"), 0),
    "IncDecHour": {"operation": 0},
    "IncDecValue": {
        **dict.fromkeys(("add_amount", "subtract_amount"), 1.0),
        **dict.fromkeys(("data_type", "operation"), 0),
        "rollover": True,
    },
    "LineTrendGraph": {
        **_AXES,
        **dict.fromkeys(("legend", "buttons.scroll", "buttons.stop", "buttons.clear"), True),
        **dict.fromkeys(("buttons.pause", "hide_lines", "record_by_tag", "clear_by_tag"), False),
        **dict.fromkeys(("axis_color", "sample_by", "interval_unit", "trigger_state"), 0),
        **dict.fromkeys(("grid_color", "number_color"), 50),
        "chart_color": 12,
        "chart_effect": FillEffect.SOLID,
        "decimals": 2,
        "interval": 60,
        "points": 10,
        "stored_points": 100,
        "time_format": 3,
        "times": False,
        "range.maximum": None,
    },
    "Thumbwheel": {
        **_WHEEL_BUTTONS,
        **dict.fromkeys(("number.frame", "number.frame_color", "mark"), 0),
        "object_style": 2,
        "data_type": 1,
        "wheels": 4,
        "rollover": True,
    },
    "ShowPopupWindow": {"screen": 1, "window_type": 0, "frame_color": 112},
    "ChangeScreen": {"screen": 1},
    "ValveIndicator": {"text_position": 4},
    # The editor adds these to an object of `write_ea9` that does not have them.
    "Rectangle": {"line_color": 0, "sides": 8, "corner": 0},
    "AlarmMessage2": {
        **dict.fromkeys(("view", "summary", "time_format", "sort.item", "sort.order"), 0),
        **dict.fromkeys(("header.shown", "header.title", "buttons.shown", "sort.enabled"), True),
        "sort.touch_header": True,
        "header.text_color": 15,
        "header.back_color": 3,
        "rows.back_color": 14,
        "rows.characters": 20,
        "rows.auto_expand": False,
        **dict.fromkeys(("rows.grid", "rows.touch"), True),
        "rows.grid_color": 8,
        "rows.selected": 0,
        "rows.selected_text_color": 15,
        "rows.selected_back_color": 113,
        **{f"{state}.text_blink": False for state in ("active", "active_confirmed", "inactive")},
        "active.text_color": 81,
        "active.back_color": 16,
        "active_confirmed.back_color": 31,
        **dict.fromkeys(("inactive.back_color", "count.back_color"), 15),
        "date_format": YearDate.YY_MM_DD,
        **{
            f"columns.{column}": True
            for column in (
                *("cursor_icon", "status_icon", "row_number", "alarm_number"),
                *("activated", "confirm_text", "deactivated", "confirmed"),
            )
        },
    },
}
# The default texts. The editor leaves out a text only if it is the default in all nine languages.
_LABELS = {
    "ActiveScreenSaver": "ACTIVATE SCREEN SAVER",
    "AdjustContrast": "ADJUST DISPLAY",
    "AnalogClock": "ANALOG CLOCK",
    "AnalogMeter": "ANALOG METER",
    "BarMeter": "BAR METER",
    "BitmapButton": "BITMAP BUTTON",
    "CallRecipe": "CALL RECIPE",
    "DigitalClock": "DIGITAL CLOCK",
    "DynamicText": "DYNAMIC TEXT",
    "IncDecHour": "INCDEC HOUR",
    "IncDecValue": "INCDEC VALUE",
    "IndicatorButton": "INDICATOR BUTTON",
    "IndicatorLight": "INDICATOR LIGHT",
    "LineTrendGraph": "LINE TREND GRAPH",
    "LookupText": "LOOK UP TEXT",
    "NumericDisplay": "NUMERIC DISPLAY",
    "NumericEntry": "NUMERIC ENTRY",
    "PushButton": "PUSHBUTTON",
    "QR": "QR",
    "RadioButton": "RADIO BUTTON",
    "Recipe": "Recipe",
    "ScreenSelector": "SCREEN SELECTOR",
    "SetLanguage": "SET LANGUAGE",
    "Slider": "SLIDER",
    "Switch": "SWITCH",
    "TextEntry": "TEXT ENTRY",
    "Thumbwheel": "THUMBWHEEL",
    "TriStateSwitch": "TRI STATE",
    "ValveIndicator": "VALVE INDICATOR",
    "VolumeControl": "VOLUME CONTROL",
}
_CONTENTS = {
    "ActiveScreenSaver": "Activate Screen Saver",
    "CallRecipe": "Call Recipe",
    "ChangeScreen": "Screen",
    "IncDecHour": "INCDEC HOUR",
    "Recipe": "RECIPE",
    "ScreenSelector": "Popup Button",
    "SetLanguage": "Language",
    "StaticText": "STATIC TEXT",
}
_TEXTS = {"on.text": "On", "off.text": "Off", "x_axis.title": "X Axis", "y_axis.title": "Y Axis"}
# The defaults in an array: one for each part, or a single one for all of them.
_ENTRIES: Mapping[str, Mapping[str, Any]] = {
    "ValveIndicator": {
        "texts": ("OPEN", "CLOSE", "IN TRAVEL"),
        "text_colors": (0, 0, 0),
        "back_colors": (32, 81, 16),
        **dict.fromkeys(("text_blink", "back_blink"), (False, False, False)),
    },
    "LineTrendGraph": {
        "line_colors": (*range(0, 128, 16), *range(14, 128, 16)),
        **dict.fromkeys(("line_styles", "point_styles"), 0),
    },
    "MultiStateIndicator": {
        **dict.fromkeys(("used", "text_blinks", "back_blinks"), False),
        **dict.fromkeys(("numbers", "text_colors", "back_effects"), 0),
        "back_colors": 12,
    },
    "Recipe": {"sources": 0},
    "MultiStateBitmap": {
        "values": 0,
        "back_colors": 12,
        **dict.fromkeys(("keep_ratio", "stretch", "transparent"), False),
        "transparent_colors": (255, 255, 255),
    },
}
# The array that has an entry for each part, if the number of parts can differ.
_PARTS = {
    **dict.fromkeys(("LineTrendGraph", "Recipe"), "tags"),
    "MultiStateIndicator": "texts",
    "MultiStateBitmap": "pictures",
}
# `write_ea9` needs these arrays, also where the editor leaves out every entry.
_NEEDED_ARRAYS = {
    *("texts", "numbers", "values", "text_colors", "back_colors", "line_colors", "keep_ratio"),
    *("stretch", "transparent_colors"),
}

# `write_ea9` refuses an object without these. One that has a `_switch`, such as `range.enabled`, is needed only if
# the switch is on.
_NEEDED = {
    *("transparent_color", "on.transparent_color", "off.transparent_color"),
    *("screen", "language_index", "button_count", "all_screens", "bipolar.value", "content"),
    *("range.minimum", "range.maximum"),
    *(f"scaling.{side}{end}" for side in ("plc", "display") for end in (1, 2)),
}
_TOTAL, _FRACTION = "total_digits", "fractional_digits"
# The arrays from which the editor leaves out this value, by the ID.
_ZEROS: Mapping[str, Mapping[int, float]] = {"Recipe": RECIPE_ZEROS}


def ea9_defaults(obj: StyledObject) -> dict[str, Any]:
    """Return the defaults of the EA9 editor for the fields of *obj* that are None and have an effect.

    A field stays None if `extra` has its setting, as for a setting that a file has with two values.
    """
    found: dict[str, Any] = {}
    unused, elsewhere = obj.ignored(), {item.id for item in obj.extra}
    paths = {prop.path for prop in obj.SETTINGS}
    for prop in obj.SETTINGS:
        if isinstance(prop.rule, Each) and not isinstance(prop.rule, One):
            continue  # `_with_entries` fills an array.
        if prop.path in unused or prop.id in elsewhere or get_field(obj, prop.path) is not None:
            continue
        if (value := _default(type(obj), prop.path)) is not None:
            found[prop.path] = prop.rule.decode(prop.rule.encode(value))

    def used(path: str) -> bool:
        """Return False for a part of a label that does not show, and of a condition that is off."""
        group = path.rpartition(".")[0]
        switches = {f"{group}.enabled", f"{group}.shown"} & paths if group else set()
        return path in switches or all(
            found.get(each, get_field(obj, each)) is not False for each in switches
        )

    return {path: value for path, value in found.items() if used(path)}


def _switch(path: str) -> str:
    """Return the path of the flag without which the setting at *path* has no effect. A type can lack the flag."""
    start, color, _ = path.partition("_color")
    return (
        start if color and start.endswith("transparent") else f"{path.rpartition('.')[0]}.enabled"
    )


def with_defaults(
    obj: StyledObject, project: ProjectContents
) -> tuple[StyledObject, list[tuple[str, object, str]]]:
    """Return *obj* with each default of the EA9 editor for which `write_ea9` would write another value, and notes.

    *obj* is an object of a file, without the settings that the editor left out. For a new object, `write_ea9`
    chooses some of them itself, such as as many digits as the tag can have. *obj* can have problems, so this uses only
    its `choices`, and never `fitted`.
    """
    unused, elsewhere = obj.ignored(), {item.id for item in obj.extra}
    ids = {prop.path: prop.id for prop in obj.SETTINGS}
    notes: dict[str, tuple[str, object, str]] = {}
    while True:
        found = {}
        for path, chosen in obj.choices(project).items():
            usual = _default(type(obj), path)
            left_out = get_field(obj, path) is None and ids[path] not in elsewhere
            if path in unused or not left_out or usual in (None, chosen):
                continue
            part = get_field(obj, _FRACTION.join(path.rsplit(_TOTAL, 1))) if _TOTAL in path else 0
            if part is not None and part > usual:
                why = f"The file does not name it. C-more uses {usual} then, which is less than the {part} decimals."
                notes[path] = (
                    path,
                    None,
                    f"{why} write_ea9 writes as many digits as the tag can have.",
                )
                continue
            found[path] = usual
        if not found:
            return obj, [*notes.values()]
        # The object can choose another setting by one of these. A gauge takes the decimals of its digits from its scale.
        obj = with_fields(obj, found)


def _default(cls: type[StyledObject], path: str) -> Any:
    """Return the default for the field at *path* of a *cls*, or None if it is not known."""
    if path in _TEXTS:
        return _TEXTS[path]
    if path in ("label.text", "content.text"):
        return (_LABELS if path == "label.text" else _CONTENTS).get(cls.__name__)
    usual = _DEFAULTS.get(path, _DEFAULTS.get(path.rpartition(".")[2]))
    return _OWN_DEFAULTS.get(cls.__name__, {}).get(path, usual)


_FRAME, _DISPLAY_FRAME = 0x21FB, 0x11F9
# The editor calculates these from the size of the object and of its picture: ASPECTLOCKCX, ASPECTLOCKCY and those
# for each state, and BMPSIZEARRAY, ONBMPSIZE and OFFBMPSIZE. C-more 9.03 ignores them. 0x4719 and 0x471A of a
# `BarMeter` change with its rectangle.
_SIZES = frozenset(
    {0x374A, 0x374B, 0x374E, 0x374F, 0x42C9, 0x42D0, 0xB74C, 0xB74D, 0xC2DD, 0x4719, 0x471A}
)


def without_calculated(
    record: ObjectRecord, cls: type[StyledObject]
) -> tuple[ObjectRecord, tuple[tuple[Property, str], ...]]:
    """Return *record*, an object of the type *cls* from an `.eap9` file, without what says nothing about it.

    That is what the editor calculates, and a flag that is off. The record has a default for each setting that
    `write_ea9` needs and that the editor left out. The second item of the result is that of
    `pycmore.ea9._micro.ea9_record`. Nothing is lost here, so it is empty.
    """
    properties = tuple(dict.fromkeys(record.properties))
    counts = Counter(item.id for item in properties)
    flags = {prop.id for prop in cls.SETTINGS if prop.rule.unset is False}
    frame = next((item.value for item in properties if item.id == _FRAME), Frame.DEFAULT)
    calculated = Property(_DISPLAY_FRAME, frame != Frame.NONE)
    kept = [
        item
        for item in properties
        if counts[item.id] > 1
        or not (
            item == calculated or item.id in _SIZES or (item.id in flags and item.value is False)
        )
    ]
    ids = {prop.path: prop.id for prop in cls.SETTINGS}
    # A `One` is an array with one entry.
    on = {item.id for item in kept if item.value is True or item.value == ((0, True),)}
    for prop in cls.SETTINGS:
        switch = ids.get(_switch(prop.path))
        if prop.path not in _NEEDED or counts[prop.id] or (switch and switch not in on):
            continue
        if (value := _default(cls, prop.path)) is not None:
            kept.append(Property(prop.id, prop.rule.encode(value)))
    kept = with_button_texts(with_zeros(kept, _ZEROS.get(cls.__name__, {})), cls.__name__)
    kept = _with_entries([item for item in kept if not _is_calculated(cls, item, properties)], cls)
    values: dict[int, Any] = {item.id: item.value for item in kept}
    key = ids.get("buttons.each")
    if key and counts[key] < 2 and values.get(ids["buttons.shown"]) is not False:
        # The editor leaves out each button that shows, and the first three, which it does not offer. It leaves
        # out Reset Count in each view, but only one view shows that button.
        in_count = values.get(ids["view"]) == AlarmView.ALARM_COUNT
        off = {0, 1, 2} if in_count else {0, 1, 2, RESET_COUNT}
        shown = dict(values.get(key, ()))
        each = tuple((n, shown.get(n, n not in off)) for n in range(len(ALARM_BUTTONS)))
        kept = [*(item for item in kept if item.id != key), Property(key, each)]
    return replace(record, properties=tuple(kept)), ()


_OPERATE, _QR_TEXTS = 0x267E, 0xE70A
# The alignment and a text for each picture of a `MultiStateBitmap`. The editor has no setting for them.
_OF_PICTURES = {0xA2D6: Alignment.CENTER, 0xE2DB: ""}
# Neither for this one, a background effect. It wrote 72 and 73 there, which are not effects.
_NO_EFFECTS = 0xB2D8


def _is_calculated(
    cls: type[StyledObject], item: Property, all_items: tuple[Property, ...]
) -> bool:
    """Return True if the editor added *item* to an object of *cls* that `write_ea9` wrote without it."""
    if cls.__name__ == "LineTrendGraph":
        # The editor has no setting for it. It wrote another number each time that it saved the same file.
        return item.id == _OPERATE
    if cls.__name__ == "QR" and item.id == _QR_TEXTS:
        text = next((prop.id for prop in cls.SETTINGS if prop.path == "text"), None)
        texts = [str(each.value).partition("\t")[0] for each in all_items if each.id == text]
        return isinstance(item.value, tuple) and texts == [
            str(value).partition("\t")[0] for _, value in item.value
        ]
    if cls.__name__ == "MultiStateBitmap" and item.id == _NO_EFFECTS:
        return True
    if cls.__name__ == "MultiStateBitmap" and item.id in _OF_PICTURES:
        usual = _OF_PICTURES[item.id]
        return isinstance(item.value, tuple) and all(value == usual for _, value in item.value)
    return False


def _with_entries(items: list[Property], cls: type[StyledObject]) -> list[Property]:
    """Return *items* with each entry of an array that the editor left out because it is the default."""
    counts = Counter(item.id for item in items)
    # An array that the file has twice stays as it is, because no field can hold it.
    arrays: dict[int, Any] = {item.id: item.value for item in items if counts[item.id] == 1}
    ids = {prop.path: prop.id for prop in cls.SETTINGS}
    parts = arrays.get(ids.get(_PARTS.get(cls.__name__, ""), 0), ())
    for prop in cls.SETTINGS:
        default = _ENTRIES.get(cls.__name__, {}).get(prop.path)
        if default is None or counts[prop.id] > 1 or not isinstance(prop.rule, Each):
            continue
        several = isinstance(default, tuple) and prop.path != "transparent_colors"
        count = (
            1 + max((n for n, _ in parts), default=-1) if cls.__name__ in _PARTS else len(default)
        )
        found = dict(arrays.get(prop.id, ()))
        if not count or not (found or prop.path in _NEEDED_ARRAYS):
            continue
        if (switch := ids.get(_switch(prop.path))) is not None and switch not in arrays:
            continue
        for n in range(min(count, len(default)) if several else count):
            found.setdefault(n, prop.rule.rule.encode(default[n] if several else default))
        items = [item for item in items if item.id != prop.id]
        items.append(Property(prop.id, tuple(sorted(found.items()))))
    return items
