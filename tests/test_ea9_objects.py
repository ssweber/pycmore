"""Tests of the dataclasses of `pycmore.ea9`, its themes and the conversion to records.

`FIELDS` names, for each field, the label that the editor's Property List shows for it. The test
of the field mapping looks up the property that a field wrote in `devtools/ea9_settings.json`,
so it does not rest on the IDs of `SETTINGS`. The table has no labels for a
`ChangeScreen`, so `FIELDS` has the editor's names of its properties instead.
"""

from __future__ import annotations

import math
import struct
from dataclasses import fields, replace
from itertools import combinations
from typing import Any

import pytest

from pycmore.ea9._convert import screen_fonts, screen_to_record
from pycmore.ea9._fonts import Font, add_fonts
from pycmore.ea9._palette import PALETTE, contrast, hue
from pycmore.ea9._records import (
    ObjectRecord,
    Property,
    ScreenRecord,
)
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import (
    Alignment,
    ButtonAction,
    Condition,
    Frame,
    Justify,
    LabelAlignment,
    LabelPosition,
    ObjectStyle,
    SoundType,
)
from pycmore.ea9.objects import (
    Caption,
    ChangeScreen,
    Focus,
    IndicatorLight,
    Label,
    Notification,
    NumericDisplay,
    NumericEntry,
    PushButton,
    Range,
    RawObject,
    Scaling,
    Screen,
    StaticText,
    ValueStyle,
    Visibility,
)
from pycmore.ea9.themes import (
    CLASSIC,
    MATERIAL_DARK,
    MATERIAL_LIGHT,
    PLANT_DARK,
    PLANT_LIGHT,
    PLANT_LIGHT_PLAIN_BUTTONS,
    STATES,
    Colors,
    Theme,
)

from .ea9_types import (
    COMMON,
    FONT,
    FONTS,
    HEAD,
    LABEL,
    RECT,
    SETTINGS,
    TABLE,
    THEMES,
    caption_rows,
    check_field,
    check_fields_are_complete,
    check_round_trip,
    check_settings,
    full,
    properties,
    read,
    screen_of,
    write,
)

CLASSES = {
    cls.__name__: cls
    for cls in (PushButton, IndicatorLight, NumericEntry, NumericDisplay, ChangeScreen, StaticText)
}
SCHEMA = {name: cls.SETTINGS for name, cls in CLASSES.items()}
ROLES = [(cls, role) for cls in CLASSES.values() for role in cls.ROLES]
# The settings of a new numeric entry or display. A test of one field starts without them.
BARE: dict[str, dict[str, Any]] = {
    "NumericEntry": {"keypad": None, "total_digits": None, "scaling": Scaling()},
    "NumericDisplay": {"total_digits": None, "scaling": Scaling()},
}
_STYLE = [("object_style", 1, "General/Object Style")]
_NUMBER = [
    ("value.text_color", 105, "Font & Color/Text Color"),
    ("value.back_color", 106, "Font & Color/Back Color"),
    ("value.back_effect", 18, "Font & Color/Back Color effect"),
    ("value.font", FONT, "Font & Color/Font"),
    ("value.text_blink", True, "Font & Color/Text Blink"),
    ("value.back_blink", True, "Font & Color/Back Blink"),
    ("justify", 2, "Display Format/Justify"),
    ("total_digits", 6, "Display Format/Total Digits"),
    ("fractional_digits", 3, "Display Format/Fractional Digits"),
    ("comma_separator", True, "Display Format/Comma Separator"),
    ("prefix", "pre", "Display Format/Prefix"),
    ("suffix", "suf", "Display Format/Suffix"),
    ("use_decimal_point_tag", True, "General/Use Tag for Decimal Point"),
    ("decimal_point_tag", "tag4", "General/Use Tag for Decimal Point/Decimal Point Tag"),
    ("scaling.enabled", True, "Scaling"),
    ("scaling.plc1", 1.0, "Scaling/Scale PLC1"),
    ("scaling.plc2", 2.0, "Scaling/Scale PLC2"),
    ("scaling.display1", 3.0, "Scaling/Scale Display1"),
    ("scaling.display2", 4.0, "Scaling/Scale Display2"),
]
_LAMP = [*caption_rows("on", "On Text"), *caption_rows("off", "Off Text"), *LABEL, *_STYLE]
FIELDS: dict[str, list[tuple[str, Any, str]]] = {
    "PushButton": [
        *COMMON,
        *_LAMP,
        ("tag", "tag2", "General/Button Tag"),
        ("action", ButtonAction.SET_ON, "General/Object Type"),
        ("press_delay", True, "Option/Press Delay"),
        ("press_delay_seconds", 2.5, "Option/Press Delay/Value"),
        ("release_delay", True, "Option/Release Delay"),
        ("release_delay_seconds", 3.0, "Option/Release Delay/Value"),
        ("sound", 1, "Option/Sound/Sound Type"),
        ("password", True, "Password"),
    ],
    "IndicatorLight": [*COMMON, *_LAMP, ("tag", "tag2", "General/Indicator Tag")],
    "NumericEntry": [
        *COMMON,
        *_STYLE,
        *LABEL,
        *_NUMBER,
        ("tag", "tag2", "General/Data Entry Tag"),
        ("keypad", 11402, "General/Keypad"),
        ("use_display_tag", True, "General/Use Display Tag"),
        ("display_tag", "tag3", "General/Use Display Tag/Data Display Tag"),
        ("range.enabled", True, "Range"),
        ("range.minimum", -5.0, "Range/Min"),
        ("range.maximum", 1800.0, "Range/Max"),
        ("focus.enabled", True, "Object Focus Option"),
        ("focus.tag", "tag5", "Object Focus Option/Tag Name"),
        ("focus.condition", 3, "Object Focus Option/Condition"),
        ("focus.value", 8.0, "Object Focus Option/Value"),
        ("notification.enabled", True, "Notification & Handshake Option"),
        ("notification.tag", "tag6", "Notification & Handshake Option/Notification Tag"),
        ("notification.handshake_tag", "tag7", "Notification & Handshake Option/Handshake Tag"),
        ("notification.timeout", 600, "Notification & Handshake Option/Handshake Time out"),
        ("password", True, "Password"),
    ],
    "NumericDisplay": [*COMMON, *LABEL, *_NUMBER, ("tag", "tag2", "General/Data Display Tag")],
    "ChangeScreen": [
        ("name", "Other", "NAME"),
        ("frame", 25, "DISPLAYFRAME_EX"),
        ("locked", True, "LOCK"),
        ("description", "About", "DESCRIPTION"),
        ("visibility.enabled", True, "VISIBLE"),
        ("visibility.tag", "tag1", "VISIBLETAGID"),
        ("visibility.condition", 2, "VISIBLECONDITION"),
        ("visibility.value", 7.5, "VISIBLEVALUE"),
        ("screen", 12, "SCREENNUMBER"),
        ("content.text", "Words", "TEXT"),
        ("content.text_color", 101, "TEXTFORECOLOR"),
        ("content.back_color", 102, "TEXTBACKCOLOR"),
        ("content.back_effect", 16, "TEXTBACKEFFECT"),
        ("content.font", FONT, "TEXTFONTID"),
        ("content.alignment", Alignment.RIGHT, "TEXTALIGNMENT"),
        ("content.text_blink", True, "TEXTFOREBLINK"),
        ("content.back_blink", True, "TEXTBACKBLINK"),
    ],
    "StaticText": [
        *COMMON,
        *caption_rows("content", "Object Text"),
        ("advanced", True, "Misc/Advanced"),
        ("transparent", True, "TRANSPARENT"),
    ],
}
CASES = [(name, *case) for name, cases in FIELDS.items() for case in cases]


def _value(obj: Any, path: str) -> Any:
    for name in path.split("."):
        obj = getattr(obj, name)
    return obj


@pytest.mark.parametrize("name", FIELDS)
def test_every_field_has_a_case_in_the_field_mapping(name: str) -> None:
    check_fields_are_complete(CLASSES[name], FIELDS[name])


@pytest.mark.parametrize(("name", "path", "value", "label"), CASES)
def test_a_field_writes_the_property_of_its_label_and_no_other(
    name: str, path: str, value: Any, label: str
) -> None:
    check_field(CLASSES[name], path, value, label, BARE.get(name))


# The settings of the table that have no field. They survive in `extra`.
WITHOUT_A_FIELD = {
    "PushButton": {
        "DISPLAYFRAME", "HIDE", "INTERLOCK", "PASSWORDMASTER", "INTERLOCKCONDITION",
        "PASSWORDGROUP", "INTERLOCKTAGID", "INTERLOCKVALUE", "SOUNDNAME",
    },
    "IndicatorLight": {"DISPLAYFRAME", "HIDE"},
    "NumericEntry": {
        "DISPLAYFRAME", "HIDE", "ONDELAY", "OFFDELAY", "INTERLOCK", "PASSWORDMASTER",
        "AUTO_DECIMAL", "ONDELAYTIME", "OFFDELAYTIME", "SOUNDLIBRARY", "INTERLOCKCONDITION",
        "PASSWORDGROUP", "DATATYPE", "KEYPADPOSITION", "INTERLOCKTAGID", "SOUNDTAGID",
        "TABINDEX", "INTERLOCKVALUE",
    },
    "NumericDisplay": {
        "DISPLAYFRAME", "HIDE", "FORMAT", "CALCSTR", "VISIBLEEDGE", "DATATYPE", "FORMATTEXT",
        "EXPRSTRING",
    },
    "ChangeScreen": {
        "DISPLAYFRAME", "HIDE", "LABEL", "INTERLOCK", "PASSWORD", "PASSWORDMASTER",
        "LABELALIGNMENT", "LABELPOSITION", "INTERLOCKCONDITION", "PASSWORDGROUP", "OBJECTSTYLE",
        "GOTOSCREEN", "INTERLOCKTAGID", "LABELFORECOLOR", "LABELBACKCOLOR", "LABELFONTID",
        "LABELBACKEFFECT", "INTERLOCKVALUE", "LABELTEXT", "SCREENNAME",
    },
    "StaticText": {
        "DISPLAYFRAME", "HIDE", "SCROLL", "HORIZONTAL", "UPDATEINTERVAL", "UPDATETIME",
    },
}  # fmt: skip


# The editor allows 40 characters. C-more 9.03 keeps more than 500.
LONGER = {"IndicatorLight": {"on.text": 500, "off.text": 500}}


@pytest.mark.parametrize("name", SCHEMA)
def test_the_schema_agrees_with_the_table(name: str) -> None:
    check_settings(CLASSES[name], WITHOUT_A_FIELD[name], LONGER.get(name))


def test_the_rules_of_a_screen_button_are_those_of_the_same_ids_elsewhere() -> None:
    rules = {p.id: p.rule for name in SCHEMA if name != "ChangeScreen" for p in SCHEMA[name]}
    own = {
        prop.path for prop in SCHEMA["ChangeScreen"] if rules.get(prop.id, prop.rule) != prop.rule
    }
    # The editor allows 500 characters in a static text. Its limit for a screen button is not in
    # the table, so pycmore uses the 40 characters of a push button.
    assert own == {"content.text"}
    assert {p.path for p in SCHEMA["ChangeScreen"] if p.id not in rules} == {"screen"}


# Where the Property List shows the choices of each enum.
ENUMS = [
    (ButtonAction, "PushButton", "General/Object Type"),
    (Condition, "PushButton", "Visibility Option/Condition"),
    (Alignment, "PushButton", "On Text/Alignment"),
    (LabelAlignment, "PushButton", "Label/Alignment"),
    (LabelPosition, "PushButton", "Label/Position"),
    (ObjectStyle, "PushButton", "General/Object Style"),
    (Justify, "NumericEntry", "Display Format/Justify"),
    (SoundType, "PushButton", "Option/Sound/Sound Type"),
]
# The labels of the editor that are not the name of the member with other separators.
NAMES_OF_LABELS = {
    "=": "EQUAL",
    "<>": "NOT_EQUAL",
    "<": "LESS",
    ">": "GREATER",
    "<=": "LESS_OR_EQUAL",
    ">=": "GREATER_OR_EQUAL",
    "Sound(Sound Library)": "SOUND_LIBRARY",
    "Middle": "CENTER",  # The editor calls the other two in its column Top Center and Bottom Center.
    # Two labels that do not say what the style is. The members do.
    "Style 1": "RECTANGLE",
    "Style 2": "ROUND",
}


@pytest.mark.parametrize(("enum", "kind", "path"), ENUMS)
def test_each_member_of_an_enum_has_the_name_of_its_label(enum: Any, kind: str, path: str) -> None:
    (labels,) = [
        node["values"]
        for row in TABLE["kinds"][kind]["settings"]
        for node in row["nodes"]
        if node["path"] == path and "values" in node
    ]
    names = {
        int(number): NAMES_OF_LABELS.get(label, label.upper().replace(" ", "_").replace("-", "_"))
        for number, label in labels.items()
    }
    assert {member.value: member.name for member in enum} == names


@pytest.mark.parametrize(
    ("make", "words"),
    [
        (lambda: PushButton("PB", RECT, locked=None), "PushButton 'PB': locked"),  # ty: ignore
        (
            lambda: PushButton("PB", RECT, label=Label(shown=None)),  # ty: ignore
            "PushButton 'PB': label.shown",
        ),
        (
            lambda: PushButton("PB", RECT, on=Caption(([],) * 9)),  # ty: ignore
            "PushButton 'PB': on.text",
        ),
        (lambda: Screen(1, 5), "Screen 1: title"),  # ty: ignore
        (lambda: Screen(1, "x", note=5), "Screen 1: note"),  # ty: ignore
        (lambda: Screen(1, "x", head=b"abc"), "Screen 1: head"),
        (lambda: Screen(1, "x", settings=b"abc"), "Screen 1: settings"),
        (lambda: Screen(-1, "x"), "Screen -1: number"),
        (lambda: replace(PLANT_LIGHT, frame=True), "frame of a theme"),
        (lambda: replace(PLANT_LIGHT, frame=16.0), "frame of a theme"),
    ],
)
def test_a_wrong_value_is_named(make: Any, words: str) -> None:
    with pytest.raises((TypeError, ValueError), match=words):
        make()


@pytest.mark.parametrize(
    "make",
    [
        lambda text: PushButton(text, RECT),
        lambda text: PushButton("x", RECT, description=text),
        lambda text: PushButton("x", RECT, on=Caption(text=text)),
        lambda text: PushButton("x", RECT, off=Caption(text=(text, *"abcdefgh"))),
        lambda text: IndicatorLight("x", RECT, label=Label(text=text)),
        lambda text: NumericEntry("x", RECT, prefix=text),
        lambda text: NumericDisplay("x", RECT, suffix=text),
        lambda text: StaticText("x", RECT, content=Caption(text=text)),
        lambda text: ChangeScreen("x", RECT, content=Caption(text=text)),
        lambda text: PushButton("x", RECT, tag=text),
        lambda text: PushButton("x", RECT, visibility=Visibility(tag=text)),
        lambda text: Font(text, 9),
    ],
)
@pytest.mark.parametrize("text", ["\ud800", "a\udfffb"])
def test_half_of_a_surrogate_pair_is_refused(make: Any, text: str) -> None:
    with pytest.raises(ValueError, match="half of a surrogate pair"):
        make(text)


def test_a_record_with_half_of_a_surrogate_pair_is_read() -> None:
    record = ObjectRecord(
        "StaticText",
        (0, 0, 9, 9),
        (Property(0x61F6, "Old"), Property(0x61F7, "\ud800")),
    )
    (obj,) = read(ScreenRecord(HEAD, 1, "\ud800", "", SETTINGS, (record,))).objects
    assert isinstance(obj, StaticText) and obj.description is None
    assert Property(0x61F7, "\ud800") in obj.extra


@pytest.mark.parametrize("cls", [NumericEntry, NumericDisplay])
@pytest.mark.parametrize(
    ("field", "value", "words"),
    [
        ("total_digits", 0, "It must be 1 to 11."),
        ("total_digits", 12, "It must be 1 to 11."),
        ("total_digits", 200, "It must be 1 to 11."),
        ("fractional_digits", 12, "It must be 0 to 11."),
    ],
)
def test_a_number_has_at_most_11_digits(cls: Any, field: str, value: int, words: str) -> None:
    with pytest.raises(ValueError, match=f"'x': {field} is {value}. {words}"):
        cls("x", RECT, **{field: value})


@pytest.mark.parametrize(
    "make",
    [
        lambda: Rect([10**5000], 0, 1, 1),  # ty: ignore[invalid-argument-type]
        lambda: Rect(0, 0, -(10**5000), 1),
        lambda: PushButton(10**5000, RECT),  # ty: ignore[invalid-argument-type]
        lambda: PushButton("x", Rect(0, 0, 10**5000, 1)),
        lambda: PushButton("x", RECT, frame=10**5000),
        lambda: Screen(10**5000, ""),
        lambda: Property(0x3065, 10**5000),
        lambda: Font("Arial", 10**5000),
        lambda: Colors(10**5000, 0),
    ],
)
def test_a_number_that_python_cannot_show_is_named(make: Any) -> None:
    with pytest.raises(ValueError, match="with over 4300 digits"):
        make()


def test_a_subclass_of_a_screen_object_is_refused() -> None:
    class Mine(PushButton):
        pass

    with pytest.raises(TypeError, match="Mine 'PB': a subclass"):
        Mine("PB", RECT)


@pytest.mark.parametrize("name", CLASSES)
def test_a_styled_screen_reads_back_as_it_was_written(name: str) -> None:
    check_round_trip(CLASSES[name], FIELDS[name])


def test_a_screen_with_every_object_type_reads_back() -> None:
    group = ObjectRecord("Group", (0, 0, 9, 9), (), (ObjectRecord("Line", (1, 2, 3, 4), ()),))
    screen = screen_of(
        RawObject(group), *(cls(cls.__name__, RECT, tag="tag1") if hasattr(cls, "tag")
        else cls(cls.__name__, RECT) for cls in CLASSES.values())
    )  # fmt: skip
    assert read(write(screen)) == screen


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize(("cls", "role"), ROLES)
def test_a_style_keeps_what_the_caller_set(cls: type, role: str, theme: Theme) -> None:
    obj = full(cls, FIELDS[cls.__name__])
    assert theme.style(obj, role) == obj


@pytest.mark.parametrize(("cls", "role"), ROLES)
def test_a_style_sets_only_colors_fonts_and_the_frame(cls: type, role: str) -> None:
    plain = cls("Object", RECT)
    styled = PLANT_LIGHT.style(plain, role)
    changed = {
        path for path, _, _ in FIELDS[cls.__name__] if _value(styled, path) != _value(plain, path)
    }
    assert "frame" in changed
    assert all(path == "frame" or path.endswith(("color", "font")) for path in changed)
    assert not any(path.startswith("label.") for path in changed)
    assert PLANT_LIGHT.style(styled, role) == styled


@pytest.mark.parametrize(
    ("cls", "role", "roles"),
    [
        (PushButton, "current", "secondary .*, primary .*, start .*, stop .*, success .*, light"),
        (IndicatorLight, "start", "success .*, info .*, warning .*, danger .*, light .*, reading"),
        (NumericEntry, "success", "setpoint, reading"),
        (NumericDisplay, "setpoint", "reading"),
        (ChangeScreen, "start", "secondary .*, primary .*, current"),
        (StaticText, "secondary", "label, title, page"),
    ],
)
def test_a_role_that_does_not_fit_lists_the_roles_that_do(cls: type, role: str, roles: str) -> None:
    with pytest.raises(ValueError, match=f"{cls.__name__} 'X': role is '{role}'.*{roles}"):
        PLANT_LIGHT.style(cls("X", RECT), role)


def test_a_raw_object_has_no_role() -> None:
    record = ObjectRecord("Line", (0, 0, 9, 9), ())
    with pytest.raises(TypeError, match="RawObject"):
        PLANT_LIGHT.style(RawObject(record), "success")  # ty: ignore


def test_a_button_has_the_colors_of_its_role_in_both_states() -> None:
    for role in PushButton.ROLES:
        button = PLANT_LIGHT.style(PushButton("PB", RECT), role)
        colors = getattr(PLANT_LIGHT, role)
        for state in (button.on, button.off):
            assert (state.text_color, state.back_color) == (colors.text, colors.back)


# The title bar of these themes is as dark as the page, or has the color of `primary`.
OWN_CURRENT = (PLANT_DARK, MATERIAL_LIGHT, MATERIAL_DARK)


@pytest.mark.parametrize("theme", THEMES)
def test_the_button_of_the_open_screen_has_the_colors_of_its_theme(theme: Theme) -> None:
    own = theme in OWN_CURRENT
    current = theme.current if own else theme.title
    assert (theme.current is None) == (not own)
    assert current is not None
    for role, colors in (("secondary", theme.secondary), ("current", current)):
        content = theme.style(ChangeScreen("SB", RECT), role).content
        assert (content.text_color, content.back_color) == (colors.text, colors.back)


def test_a_screen_button_that_has_no_number_in_the_file_keeps_none() -> None:
    record = ObjectRecord("ChangeScreen", (0, 0, 9, 9), (Property(0x61F6, "Old"),))
    screen = read(ScreenRecord(HEAD, 1, "", "", SETTINGS, (record,)))
    assert screen.objects == (ChangeScreen("Old", Rect(0, 0, 9, 9), screen=None),)
    assert write(screen).objects == (record,)


def test_a_screen_button_writes_its_number_also_for_screen_1() -> None:
    assert properties(ChangeScreen("SB", RECT, screen=1)) == {0x61F6: "SB", 0x36A5: 1}


def test_the_on_state_of_a_button_has_the_pressed_color_of_the_theme() -> None:
    theme = replace(PLANT_LIGHT, pressed=Colors(15, 4))
    button = theme.style(PushButton("PB", RECT), "start")
    assert (button.on.text_color, button.on.back_color) == (15, 4)
    assert button.off.back_color == theme.start.back
    lamp = theme.style(IndicatorLight("L", RECT), "success")
    assert lamp.on.back_color == theme.success.back


def test_a_property_without_a_field_stays_in_extra() -> None:
    unknown = (Property(0x2FFF, 9), Property(0x13ED, True), Property(0xB085, ((0, 3),)))
    for cls in CLASSES.values():
        screen = screen_of(cls("Object", RECT, extra=unknown))
        assert read(write(screen)) == screen


@pytest.mark.parametrize(
    "item",
    [
        Property(0x21FB, 99),  # A frame type that the editor does not have.
        Property(0x3065, 500),  # A tag number that the tags do not have.
        Property(0x312E, 500),  # A font number that the fonts do not have.
        Property(0x6290, "one language"),
        Property(0x30DC, 999),
    ],
)
def test_a_value_that_no_field_can_hold_stays_as_it_is(item: Property) -> None:
    properties = (Property(0x61F6, "Old"), item)
    record = ObjectRecord("IndicatorLight", (0, 0, 9, 9), properties)
    screen = read(ScreenRecord(HEAD, 1, "", "", SETTINGS, (record,)))
    (obj,) = screen.objects
    assert isinstance(obj, IndicatorLight)
    assert obj.extra == (item,)
    assert write(screen).objects == (record,)


def test_a_flag_that_is_false_in_the_file_stays_false() -> None:
    """The field `label.shown` is False, and the file still has the property."""
    flags = (Property(0x1259, False), Property(0x13E9, True))
    record = ObjectRecord("IndicatorLight", (0, 0, 9, 9), (Property(0x61F6, "Old"), *flags))
    screen = read(ScreenRecord(HEAD, 1, "", "", SETTINGS, (record,)))
    (obj,) = screen.objects
    assert isinstance(obj, IndicatorLight)
    assert (obj.label.shown, obj.visibility.enabled, obj.extra) == (False, True, flags[:1])
    assert read(write(screen)) == screen
    with pytest.raises(ValueError, match="Remove the property from extra"):
        replace(obj, label=Label(shown=True))
    shown = replace(obj, label=Label(shown=True), extra=())
    assert Property(0x1259, True) in write(screen_of(shown)).objects[0].properties


def test_a_style_leaves_a_value_of_extra_alone() -> None:
    lamp = IndicatorLight("Lamp", RECT, extra=(Property(0x30DC, 999),))
    styled = PLANT_LIGHT.style(lamp, "success")
    assert styled.on.back_color is None
    assert properties(styled)[0x30DC] == 999


def test_an_object_that_was_read_holds_what_the_file_holds() -> None:
    record = ObjectRecord("PushButton", (0, 0, 9, 9), (Property(0x61F6, "Old"),))
    screen = read(ScreenRecord(HEAD, 1, "", "", SETTINGS, (record,)))
    assert screen.objects == (PushButton("Old", Rect(0, 0, 9, 9)),)
    assert write(screen).objects == (record,)


@pytest.mark.parametrize("text", ["", "[pycmore role=run]", "Two\nlines"])
def test_the_description_is_the_text_of_the_user(text: str) -> None:
    screen = screen_of(PLANT_LIGHT.style(PushButton("PB", RECT, description=text), "start"))
    assert read(write(screen)) == screen
    assert properties(screen.objects[0])[0x61F7] == text


def _template() -> ScreenRecord:
    head = HEAD[:-1] + b"\x07"
    return ScreenRecord(head, 99, "Template", "", bytes(range(11, 22)), ())


def test_a_screen_without_head_and_settings_takes_them_from_the_template() -> None:
    template = _template()
    screen = Screen(3, "Pump 3", (PushButton("PB", RECT),))
    record = write(screen, template)
    assert (record.head, record.settings) == (template.head, template.settings)
    assert (record.number, record.title, record.note) == (3, "Pump 3", "")
    assert read(record) == replace(screen, head=template.head, settings=template.settings)


def test_a_screen_keeps_its_own_bytes_over_the_template() -> None:
    record = write(screen_of(), _template())
    assert (record.head, record.settings) == (HEAD, SETTINGS)


@pytest.mark.parametrize("missing", ["head", "settings"])
def test_a_screen_that_needs_a_template_says_so(missing: str) -> None:
    screen = replace(screen_of(), **{missing: None})
    with pytest.raises(ValueError, match=f"Screen 7: {missing} is None. Pass template"):
        screen_to_record(screen)


@pytest.mark.parametrize(
    "record",
    [
        ObjectRecord("Triangle", (0, 0, 9, 9), (Property(0x61F6, "Triangle1"),)),
        ObjectRecord("PushButton", (5, 0, 5, 9), (Property(0x61F6, "Flat"),)),
        ObjectRecord("PushButton", (0, 0, 9, 9), ()),
        ObjectRecord(
            "NumericEntry",
            (0, 0, 9, 9),
            (Property(0x61F6, "N"), Property(0x2684, 2), Property(0x2685, 3)),
        ),
        ObjectRecord(
            "NumericDisplay",
            (0, 0, 9, 9),
            (Property(0x61F6, "N"), Property(0x2684, 2), Property(0x2685, 3)),
        ),
    ],
)
def test_an_object_that_no_dataclass_holds_is_a_raw_object(record: ObjectRecord) -> None:
    screen = read(ScreenRecord(HEAD, 1, "", "", SETTINGS, (record,)))
    assert screen.objects == (RawObject(record),)
    assert write(screen).objects == (record,)


def test_a_raw_object_cannot_hide_a_button() -> None:
    record = ObjectRecord("PushButton", (0, 0, 9, 9), (Property(0x61F6, "PB"),))
    with pytest.raises(ValueError, match="PushButton"):
        RawObject(record)


def test_a_text_for_each_language_reads_back() -> None:
    words = tuple("abcdefghi")
    screen = screen_of(StaticText("T", RECT, content=Caption(words)))
    assert read(write(screen)) == screen
    assert properties(screen.objects[0])[0x628B] == "\t".join(words)


def test_the_classic_start_button_writes_the_values_that_c_more_converted() -> None:
    button = PushButton("PB_Start", RECT, tag="tag1", on=Caption("Start"), off=Caption("Start"))
    number = FONTS[Font("Arial", 16, bold=True)]
    assert properties(CLASSIC.style(button, "start")) == {
        0x61F6: "PB_Start",
        0x21FB: 25,
        0x3065: 1,
        0x6290: "\t".join(["Start"] * 9),
        0x30DB: 0,
        0x30DC: 33,
        0x312E: number,
        0x6295: "\t".join(["Start"] * 9),
        0x30DD: 0,
        0x30DE: 33,
        0x312F: number,
    }


def test_a_lamp_that_is_off_is_gray_and_on_has_the_role() -> None:
    written = properties(PLANT_LIGHT.style(IndicatorLight("Lamp", RECT), "danger"))
    assert (written[0x30DB], written[0x30DC]) == (15, 17)
    assert (written[0x30DD], written[0x30DE]) == (4, 12)


def test_a_new_numeric_entry_has_the_values_that_c_more_converted() -> None:
    written = properties(NumericEntry("NE", RECT))
    assert written == {
        0x61F6: "NE",
        0x36C9: 11401,
        0x2684: 4,
        0x5387: 9999.0,
        0x5389: 9999.0,
    }


@pytest.mark.parametrize(
    ("make", "words"),
    [
        (lambda: PushButton("PB", RECT, frame=13), ("PushButton 'PB'", "frame")),
        (lambda: PushButton("PB", RECT, on=Caption(back_color=128)), ("PB", "on.back_color")),
        (lambda: PushButton("PB", RECT, action=5), ("PB", "action")),  # ty: ignore
        (lambda: PushButton("PB", RECT, label=Label(text="x" * 41)), ("PB", "label.text")),
        (lambda: PushButton("PB", RECT, off=Caption("a\tb")), ("PB", "off.text")),
        (lambda: PushButton("PB", RECT, off=Caption(("a",) * 9)), ("PB", "off.text")),
        (lambda: PushButton("x" * 41, RECT), ("name",)),
        (lambda: PushButton("PB", Rect(32000, 0, 1000, 9)), ("PB", "rect")),
        (lambda: PushButton("PB", RECT, tag=""), ("PB", "tag")),
        (lambda: PushButton("PB", RECT, locked=1), ("PB", "locked")),  # ty: ignore
        (lambda: PushButton("PB", RECT, description="d" * 401), ("PB", "description")),
        (lambda: PushButton("PB", RECT, extra=(Property(0x21FB, 1),)), ("PB", "frame")),
        (lambda: NumericEntry("N", RECT, range=Range(maximum=float("nan"))), ("range.maximum",)),
        (lambda: NumericEntry("N", RECT, fractional_digits=5), ("N", "fractional_digits")),
        (lambda: NumericEntry("N", RECT, prefix="123456789"), ("N", "prefix")),
        (
            lambda: NumericDisplay("N", RECT, fractional_digits=5),
            ("NumericDisplay 'N'", "fractional_digits"),
        ),
        (lambda: ChangeScreen("SB", RECT, screen=0), ("ChangeScreen 'SB'", "screen is 0")),
        (lambda: ChangeScreen("SB", RECT, screen=1000), ("screen is 1000. It must be 1 to 999",)),
        (
            lambda: ChangeScreen("SB", RECT, extra=(Property(0x36A5, 3),)),
            ("Set the field screen",),
        ),
        (lambda: StaticText("T", RECT, visibility=Visibility(condition=6)), ("T", "visibility")),  # ty: ignore
    ],
)
def test_a_value_that_is_not_allowed_names_the_object_and_the_field(
    make: Any, words: tuple[str, ...]
) -> None:
    with pytest.raises(ValueError) as error:
        make()
    assert all(word in str(error.value) for word in words), error.value


def test_a_group_of_the_wrong_class_is_refused() -> None:
    with pytest.raises(TypeError, match="PushButton 'PB': on"):
        PushButton("PB", RECT, on=ValueStyle())  # ty: ignore


@pytest.mark.parametrize(
    ("obj", "field"),
    [
        (PushButton("PB", RECT, tag="missing"), "PushButton 'PB': tag"),
        (
            NumericEntry("N", RECT, focus=Focus(tag="missing")),
            "NumericEntry 'N': focus.tag",
        ),
        (
            NumericEntry("N", RECT, notification=Notification(tag="missing")),
            "NumericEntry 'N': notification.tag",
        ),
        (StaticText("T", RECT, content=Caption(font=Font("Verdana", 9))), "T': content.font"),
        (PushButton("PB", RECT, extra=(Property(0x3065, 1),)), "Set the field tag"),
    ],
)
def test_the_writer_names_what_it_cannot_write(obj: Any, field: str) -> None:
    with pytest.raises(ValueError, match=field):
        write(screen_of(obj))


def test_two_tags_cannot_have_the_same_number() -> None:
    with pytest.raises(ValueError, match="same tag number 1"):
        screen_to_record(screen_of(), tags={"a": 1, "b": 1})


def test_the_screen_fonts_are_the_ones_that_the_writer_needs() -> None:
    screen = screen_of(
        PLANT_LIGHT.style(PushButton("PB", RECT, label=Label(shown=True)), "start"),
        PLANT_LIGHT.style(NumericEntry("N", RECT), "setpoint"),
        PLANT_LIGHT.style(StaticText("T", RECT, content=Caption(font=FONT)), "title"),
    )
    needed = screen_fonts(screen)
    assert needed == (
        Font("Arial", 16, bold=True),
        Font("Arial", 12),
        Font("Arial", 22, bold=True),
        FONT,
    )
    screen_to_record(screen, fonts={font: n for n, font in enumerate(needed)})


def test_the_label_is_styled_only_while_it_is_shown() -> None:
    hidden = properties(PLANT_LIGHT.style(IndicatorLight("L", RECT), "success"))
    lamp = IndicatorLight("L", RECT, label=Label(shown=True))
    shown = properties(PLANT_LIGHT.style(lamp, "success"))
    assert 0x30EE not in hidden and 0x3132 not in hidden
    assert (shown[0x30EE], shown[0x30EF]) == (2, 13)


def _section(*entries: tuple[int, str, int, int, int], rest: bytes = b"after") -> bytes:
    data = bytearray(b"EA-PRJ  " + bytes(62) + struct.pack("<H", len(entries)))
    for number, name, charset, size, flags in entries:
        raw = name.encode("utf-16-le") + b"\0"
        data += struct.pack("<HB", number, len(raw)) + raw
        data += struct.pack("<BHB", charset, size, flags)
    return bytes(data) + rest


def test_add_fonts_appends_only_the_fonts_that_the_list_does_not_have() -> None:
    section = _section((0, "Arial", 0, 9, 0x10), (4, "Arial", 0, 16, 0), (7, "Ms", 128, 9, 0))
    wanted = [Font("Arial", 16), Font("Arial", 20, bold=True), Font("Arial", 11)]
    result, numbers = add_fonts(section, [*wanted, *wanted])
    assert numbers == {
        Font("Arial", 9): 0,
        Font("Arial", 16): 4,
        Font("Arial", 20, bold=True): 8,
        Font("Arial", 11): 9,
    }
    assert result == _section(
        (0, "Arial", 0, 9, 0x10),
        (4, "Arial", 0, 16, 0),
        (7, "Ms", 128, 9, 0),
        (8, "Arial", 0, 20, 1),
        (9, "Arial", 0, 11, 0),
    )
    assert add_fonts(result, wanted) == (result, numbers)


def test_a_font_with_an_unknown_flag_is_not_in_the_map() -> None:
    section = _section((3, "Arial", 0, 9, 0x20))
    _, numbers = add_fonts(section, [Font("Arial", 9)])
    assert numbers == {Font("Arial", 9): 4}


def test_add_fonts_refuses_another_section() -> None:
    with pytest.raises(ValueError, match="EA-PRJ"):
        add_fonts(b"EA-SCR  " + bytes(80), [])


@pytest.mark.parametrize("theme", THEMES)
def test_each_pair_of_a_theme_has_contrast_to_read(theme: Theme) -> None:
    pairs = {
        item.name: getattr(theme, item.name)
        for item in fields(theme)
        if isinstance(getattr(theme, item.name), Colors)
    }
    # No theme has a pressed color. Some have one for the current screen.
    assert len(pairs) == (17 if theme in OWN_CURRENT else 16)
    low = {name: contrast(p.text, p.back) for name, p in pairs.items()}
    assert {name: value for name, value in low.items() if value < 4.5} == {}


def _rgb(number: int) -> tuple[int, int, int]:
    red, green, blue = bytes.fromhex(PALETTE[number])
    return red, green, blue


@pytest.mark.parametrize("theme", [PLANT_DARK, MATERIAL_DARK])
def test_the_current_button_of_a_dark_theme_stands_out(theme: Theme) -> None:
    assert theme.current is not None
    back = theme.current.back
    assert contrast(back, theme.page.back) >= 3
    assert contrast(back, theme.secondary.back) >= 3


@pytest.mark.parametrize("theme", [PLANT_LIGHT, PLANT_DARK, CLASSIC, MATERIAL_LIGHT, MATERIAL_DARK])
def test_start_is_green_and_stop_is_red(theme: Theme) -> None:
    red, green, blue = _rgb(theme.start.back)
    assert green > red and green > blue
    red, green, blue = _rgb(theme.stop.back)
    assert red > green and red > blue


@pytest.mark.parametrize("theme", [PLANT_DARK, MATERIAL_DARK])
def test_start_and_stop_stand_out_on_a_dark_page(theme: Theme) -> None:
    # 3 is the contrast that WCAG 2 asks of a control against what is around it.
    for colors in (theme.start, theme.stop):
        assert contrast(colors.back, theme.page.back) >= 3


@pytest.mark.parametrize("theme", [PLANT_LIGHT, PLANT_DARK])
def test_a_running_lamp_of_a_plant_theme_is_a_soft_green(theme: Theme) -> None:
    red, green, blue = _rgb(theme.success.back)
    assert green > red and green > blue and red > 100 and blue > 100


def _distance(first: Colors, second: Colors) -> float:
    return math.dist(_rgb(first.back), _rgb(second.back))


@pytest.mark.parametrize("theme", THEMES)
def test_each_state_looks_different_from_the_others_and_from_a_lamp_that_is_off(
    theme: Theme,
) -> None:
    # The soft green and the gray of PLANT_LIGHT are the two closest colors of a lamp.
    least = _distance(PLANT_LIGHT.success, PLANT_LIGHT.idle)
    colors = {role: theme.colors(role) for role in (*STATES, "idle", "page")}
    pairs = [pair for pair in combinations(colors, 2) if set(pair) != {"idle", "page"}]
    close = [pair for pair in pairs if _distance(*(colors[role] for role in pair)) < least]
    assert close == []


@pytest.mark.parametrize("theme", THEMES)
def test_an_empty_bar_shows_on_the_page(theme: Theme) -> None:
    # C-more draws no edge around the empty part of a bar.
    assert theme.reading.back != theme.page.back
    if theme.frame == Frame.NONE:
        assert theme.reading.back != theme.panel.back


@pytest.mark.parametrize("theme", THEMES)
def test_light_is_white_and_info_is_another_blue_than_primary(theme: Theme) -> None:
    assert _rgb(theme.light.back) == (255, 255, 255)
    # A `light` in a `text_display` is lighter than a state without a role.
    assert contrast(theme.light.back, theme.reading.back) >= 1.25
    assert hue(theme.info.back) == hue(theme.primary.back) == "blue"
    assert contrast(theme.info.back, theme.primary.back) >= 3


def test_the_palette_has_128_colors() -> None:
    assert len(PALETTE) == 128
    assert contrast(0, 15) == pytest.approx(21)


def test_the_plain_buttons_are_a_white_start_and_a_black_stop() -> None:
    changed = replace(PLANT_LIGHT, start=Colors(0, 15), stop=Colors(15, 2))
    assert changed == PLANT_LIGHT_PLAIN_BUTTONS
