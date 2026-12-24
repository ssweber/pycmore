"""Test the words that a caller writes for the members of the enums."""

from __future__ import annotations

from enum import IntEnum
from types import UnionType
from typing import Any, Literal, Union, get_args, get_origin

import pytest

from pycmore.ea9._calls import KINDS, Call
from pycmore.ea9._object import get_field, with_fields
from pycmore.ea9._schema import (
    FRAME,
    UNKNOWN,
    ActionName,
    Alignment,
    ButtonAction,
    Choice,
    Each,
    FillEffect,
    LabelAlignment,
    Prop,
    Setting,
    SoundType,
    choice,
    listed,
    words,
)
from pycmore.ea9.build import (
    PANEL_7IN,
    LayoutError,
    alarm_list,
    button,
    panel,
    screen,
    screen_list,
    switch,
    thumbwheel,
)
from pycmore.ea9.kinds import (
    CLASSES,
    AlarmColumn,
    BarStyle,
    ClockDate,
    ClockStyle,
    NumberFormat,
    SortItem,
    SortOrder,
    SwitchStyle,
    ThumbwheelStyle,
    YearDate,
    clocks,
    messages,
)

from .test_ea9_dials import RECT
from .test_ea9_feel import _good, _hints


def _enum(prop: Prop | Setting) -> type[IntEnum] | None:
    rule = prop.rule.rule if isinstance(prop.rule, Each) else prop.rule
    return rule.enum if isinstance(rule, Choice) else None


CHOICES = [
    pytest.param(cls, prop, _enum(prop), id=f"{name}-{prop.path}")
    for name, cls in CLASSES.items()
    for prop in cls.SETTINGS
    if _enum(prop) is not None
]


def _outcome(function: str, settings: dict[str, Any], **arguments: Any) -> Any:
    """Return the only object that *function* adds, or the problems of the call."""
    values = {**_good(function), **arguments}
    first = [values.pop(name) for name in ("text", "label", "file") if name in values]
    try:
        with panel(PANEL_7IN) as hmi, screen(1, "Test", title_bar=False):
            KINDS[function].function(*first, settings=settings, **values)
    except LayoutError as error:
        return error.problems
    return hmi.screens[0].objects[-1]


def _problem(settings: dict[str, Any]) -> str:
    (problem,) = _outcome("switch", settings)
    return problem[problem.index("settings[") :]


@pytest.mark.parametrize(("cls", "prop", "enum"), CHOICES)
def test_each_word_becomes_the_member(cls: Any, prop: Prop, enum: type[IntEnum]) -> None:
    each = prop.rule.rule if isinstance(prop.rule, Each) else prop.rule
    assert isinstance(each, Choice)
    for word, member in words(enum).items():
        if member not in each.values:
            continue
        value: Any = word
        if type(prop.rule) is Each:
            value = (word,) * (1 if prop.rule.gaps else prop.rule.most)
        held = get_field(with_fields(cls("X", RECT), {prop.path: value}), prop.path)
        assert (held[0] if isinstance(held, tuple) else held) is member


def test_a_word_is_the_name_of_the_member_in_small_letters() -> None:
    enums: set[Any] = {param.values[2] for param in CHOICES}
    assert len(enums) > 40
    for enum in enums - {FRAME.enum}:
        assert list(words(enum)) == [name.lower() for name in enum.__members__]


@pytest.mark.parametrize("function", KINDS)
def test_a_word_in_settings_does_the_same_as_its_member(function: str) -> None:
    """The standard size and other values of the call can depend on a setting too."""
    for name, setting in KINDS[function].settings().items():
        enum = _enum(setting)
        if enum is None or enum is FillEffect:
            continue
        for word, member in words(enum).items():
            as_tuple = type(setting.rule) is Each
            word_, member_ = ((word,), (member,)) if as_tuple else (word, member)
            found = _outcome(function, {name: word_})
            assert found == _outcome(function, {name: member_}), (name, word)


@pytest.mark.parametrize(
    ("function", "arguments", "settings"),
    [
        ("screen_list", {"to": (1, 2, 3)}, {"look": "grid", "button_columns": 2}),
        ("screen_list", {"to": (1, 2)}, {"object_type": "popup", "content.text": "Screens"}),
        ("selector", {}, {"look": "round_column"}),
        ("slider", {}, {"look": "up", "input_type": "on_demand"}),
        ("thumbwheel", {}, {"object_style": "enter", "data_type": "octal"}),
    ],
)
def test_several_words_do_the_same_as_their_members(
    function: str, arguments: dict[str, Any], settings: dict[str, Any]
) -> None:
    known = KINDS[function].settings()
    enums = {name: _enum(setting) for name, setting in known.items()}
    members = {
        path: words(enum)[value] if (enum := enums[path]) else value
        for path, value in settings.items()
    }
    found = _outcome(function, settings, **arguments)
    assert not isinstance(found, tuple | list), found
    assert found == _outcome(function, members, **arguments)


@pytest.mark.parametrize("word", get_args(_hints("button")["action"]))
def test_action_accepts_a_word(word: Any) -> None:
    assert _outcome("button", {}, action=word).action is ButtonAction[word.upper()]


def _literals(annotation: object) -> list[tuple[str, ...]]:
    """Return the words of each `Literal` in *annotation*."""
    if get_origin(annotation) is Literal:
        return [get_args(annotation)]
    items = get_args(annotation) if get_origin(annotation) in (Union, UnionType) else ()
    return [found for item in items for found in _literals(item)]


def _enums(annotation: object) -> list[object]:
    """Return each enum of numbers in *annotation*, also inside a union, a tuple or a mapping."""
    if isinstance(annotation, type) and issubclass(annotation, IntEnum):
        return [annotation]
    return [found for item in get_args(annotation) for found in _enums(item)]


def test_an_enum_inside_an_annotation_is_found() -> None:
    assert _enums(BarStyle) == _enums(BarStyle | None) == _enums(dict[str, BarStyle]) == [BarStyle]
    assert _enums(ActionName | None) == []


@pytest.mark.parametrize("function", KINDS)
def test_the_literal_of_an_argument_has_the_words_of_its_enum(function: str) -> None:
    known = KINDS[function].settings()
    enums = {name: _enum(setting) for name, setting in known.items()}
    for name, annotation in _hints(function).items():
        expected = [tuple(words(enum))] if (enum := enums.get(name)) else []
        if (function, name) == ("system_button", "action"):
            # These words are of two types of C-more, so no enum has them.
            expected = [("screen_off", "hour_up", "hour_down")]
        assert _literals(annotation) == expected, name
        assert not _enums(annotation), name


@pytest.mark.parametrize(
    ("settings", "problem"),
    [
        (
            {"look": "lever-up"},
            "settings['look'] is 'lever-up'. Did you mean 'lever_up'? Pass one of 'rotary', "
            "'slide_across', 'slide_up', 'lever_across', 'lever_up', 'rocker_across', 'rocker_up'.",
        ),
        (
            {"label.alignment": "RIGHT"},
            "settings['label.alignment'] is 'RIGHT'. Did you mean 'right'? Pass one of 'left', "
            "'center', 'right'.",
        ),
        (
            # `write_ea9` refuses the other word, `sound_library`.
            {"sound": "?"},
            "settings['sound'] is '?'. Pass 'beep'.",
        ),
        (
            {"label.position": 7},
            "settings['label.position'] is 7. Pass one of 'top', 'bottom'.",
        ),
        (
            # Without the name of the class, the word would look right.
            {"label.alignment": BarStyle.RIGHT},
            "settings['label.alignment'] is 'right'. It is a member of BarStyle. Pass one of "
            "'left', 'center', 'right'.",
        ),
    ],
)
def test_a_wrong_word_names_the_setting_the_words_and_the_nearest(
    settings: dict[str, Any], problem: str
) -> None:
    assert _problem(settings) == problem


@pytest.mark.parametrize(
    ("enum", "text", "names"),
    [
        (Alignment, "centre", "'center'"),
        (Alignment, "Middle", "'center'"),
        (Alignment, "top-centre", "'top_center'"),
        (Alignment, " LEFT", "'left'"),
        (Alignment, "middle_left", "'left'"),
        (Alignment, "right-center", "'right'"),
        (Alignment, "middle_center", "'center'"),
        (Alignment, "centre_top", "'top_center'"),
        (Alignment, "lower_right", "'bottom_right'"),
        (LabelAlignment, "middle", "'center'"),
        (ClockStyle, "date_time", "'time_and_date'"),
        (SwitchStyle, "slide", "'slide_across' or 'slide_up'"),
        (SwitchStyle, "slide_upp", "'slide_up'"),
        (BarStyle, "circle", "'circle_1', 'circle_2', 'circle_3' or 'circle_4'"),
        (BarStyle, "circle_5", "'circle_1', 'circle_2', 'circle_3' or 'circle_4'"),
        (ButtonAction, "momentary", "'momentary_on' or 'momentary_off'"),
        (ButtonAction, "momentry", "'momentary_on' or 'momentary_off'"),
        (SortOrder, "acending", "'ascending'"),
        (YearDate, "dd/mm/yy", "'dd_mm_yy'"),
        (YearDate, "dd_mm_yy_slashes", "'dd_mm_yy'"),
        (YearDate, "dd-mm-yy", "'dd_mm_yy_dashes' or 'dd_mm_yy'"),
        (YearDate, "mm-dd", "'mm_dd_dashes' or 'mm_dd'"),
        (SortItem, "confirm", "'confirm_text' or 'confirmed'"),
        (SoundType, "sound", None),
        (SwitchStyle, "purple", None),
        (SwitchStyle, "", None),
        (FRAME.enum, "gray", "'gray1', 'gray2', 'gray3', 'gray4' or 'gray5'"),
        (FRAME.enum, "Grey", "'gray1', 'gray2', 'gray3', 'gray4' or 'gray5'"),
        (FRAME.enum, "simpel", "'simple'"),
    ],
)
def test_a_wrong_word_gets_every_word_that_is_as_close(
    enum: Any, text: str, names: str | None
) -> None:
    problem = (FRAME if enum is FRAME.enum else choice(enum)).check(text) or ""
    if names is None:
        assert problem.startswith("Pass ")
    else:
        assert problem.startswith(f"Did you mean {names}?")


def test_the_same_word_means_the_same_everywhere() -> None:
    """A clock and an alarm list write a date alike, and both settings name a column alike."""
    for word, member in words(ClockDate).items():
        shown = clocks._DATES[member]  # noqa: SLF001
        assert messages._DATES[words(YearDate)[word]].upper() == shown  # noqa: SLF001
    for word, member in words(YearDate).items():
        example = messages._DATES[member]  # noqa: SLF001
        assert ("-" in example) == (word.endswith("_dashes") or word == "dd_mmm_yy")
    assert set(words(SortItem)) < set(words(AlarmColumn))


def test_a_wrong_word_in_a_tuple_has_its_index() -> None:
    order = [*words(AlarmColumn)]
    order[5] = "mesage"
    (problem,) = _outcome("alarm_list", {"column_order": tuple(order)})
    assert "[5] is 'mesage'. Did you mean 'message'? Pass one of 'row_number', " in problem


@pytest.mark.parametrize(
    "settings",
    [
        {"look": "gird", "button_columns": 2},
        {"object_type": "popop", "button_columns": 2},
    ],
)
def test_a_wrong_word_of_a_screen_list_is_the_only_problem(settings: dict[str, Any]) -> None:
    for to in ((1,), tuple(range(1, 18))) if "look" in settings else ((1,),):
        (problem,) = _outcome("screen_list", settings, to=to)
        assert "Did you mean" in problem


def test_a_wrong_action_is_refused() -> None:
    (near,) = _outcome("button", {}, action="toggel")
    assert "action is 'toggel'. Did you mean 'toggle'? Pass one of 'toggle', " in near
    (number,) = _outcome("button", {}, action=0)
    assert number.endswith("action is 0. Pass the word 'toggle'. 0 is its number in C-more's file.")
    (missing,) = _outcome("button", {}, action=None)
    assert missing.endswith(f"action is None. Pass one of {listed(ButtonAction)}.")


def test_a_word_in_a_file_is_not_a_value() -> None:
    assert choice(Alignment).decode("left") is UNKNOWN
    assert FRAME.decode("raised") is UNKNOWN
    assert Each(choice(Alignment), 3).decode(((0, "left"),)) is UNKNOWN


def test_a_function_reads_the_member_for_a_word() -> None:
    call = Call("thumbwheel", "Count", {"settings": {"object_style": "enter", "data_type": "hx"}})
    assert call.setting("object_style") is ThumbwheelStyle.ENTER
    assert call.setting("data_type", NumberFormat.HEX) == "hx"  # `place` reports it.
    assert call.setting("wheels", 3) == 3


def test_an_example_with_words_of_each_kind() -> None:
    with panel(PANEL_7IN) as hmi:
        with screen(1, "One"):
            button(
                "Lamp test", tag="Test", action="toggle", settings={"on.back_effect": "center_1"}
            )
            switch("Mode", tag="Auto", look="lever_up")
        with screen(2, "Two"):
            screen_list(to=(1, 2), look="column")
            thumbwheel("Count", tag="N", settings={"object_style": "direct"})
        with screen(3, "Three"):
            alarm_list(
                settings={"column_order": tuple(words(AlarmColumn)), "sort.order": "ascending"}
            )
    one = hmi.screens[0].objects
    assert any(getattr(obj, "action", None) is ButtonAction.TOGGLE for obj in one)
