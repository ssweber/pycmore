"""Tests of `text_display` with ``on=`` and ``off=``, and with ``states=``."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import project
from pycmore.ea9._fonts import Font
from pycmore.ea9._schema import UNKNOWN, Alignment, Condition, LabelPosition
from pycmore.ea9.build import (
    PANEL_4IN,
    PANEL_7IN,
    PANEL_EA3_4IN,
    LayoutError,
    Style,
    panel,
    screen,
    stack,
    text,
    text_display,
    when,
)
from pycmore.ea9.kinds import IndicatorLight, MultiStateIndicator, OtherNumber
from pycmore.ea9.kinds.states import StateNumber
from pycmore.ea9.objects import Caption, Label, Screen, Visibility
from pycmore.ea9.project import write_ea9
from pycmore.ea9.svg import to_svg
from pycmore.ea9.themes import CLASSIC, PLANT_LIGHT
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
)

FIELDS = [
    *COMMON,
    *LABEL,
    ("tag", "tag2", "General/Tag Name"),
    ("number_type", 1, "NUMBERTYPE"),
    ("other_number", OtherNumber.LAST_TEXT, "General/Non-programmed Message Action"),
    ("alignment", Alignment.BOTTOM_LEFT, "General/Alignment"),
    ("used", (True, False), "SETTEXTARRAY"),
    ("numbers", (3, -70000), "MESSAGENUMBERARRAY"),
    ("texts", ("Filling", "Heating"), "EMBDATAARRAY"),
    ("text_colors", (101, 102), "TEXTFORECOLORARRAY"),
    ("back_colors", (103, 104), "TEXTBACKCOLORARRAY"),
    ("back_effects", (16, 17), "TEXTBACKEFFECTARRAY"),
    ("fonts", (FONT, FONT), "TEXTFONTIDARRAY"),
    ("text_blinks", (True, False), "TEXTFOREBLINKARRAY"),
    ("back_blinks", (False, True), "TEXTBACKBLINKARRAY"),
]
STEPS = {1: "Filling", 2: "Heating", 3: "Mixing"}
TAGS = [
    Tag("Step", TagDataType.SIGNED_INT_16),
    Tag("Wide", TagDataType.UNSIGNED_INT_32),
    Tag("Level", TagDataType.FLOATING_PT_32),
    Tag("Bit", TagDataType.DISCRETE),
    Tag("Name", TagDataType.ASCII_STRING, data_count=8),
]
BIT = {"tag": "Bit", "on": "Guard open", "off": "Guard closed"}


def shown(size: Any = PANEL_7IN, theme: Any = PLANT_LIGHT, **arguments: Any) -> Any:
    """Return the object of a call with *arguments*."""
    with panel(size, theme, tags=TAGS) as hmi, screen(1, "Test", title_bar=False):
        text_display("Step", **arguments)
    return hmi.screens[0].objects[-1]


def added(**arguments: Any) -> Any:
    """Return the object of a call for `STEPS`, with *arguments*."""
    return shown(**{"tag": "Step", "states": STEPS, **arguments})


def problem(**arguments: Any) -> str:
    with pytest.raises(LayoutError) as caught:
        shown(**arguments)
    (found,) = caught.value.problems
    return found


def texts(obj: Any, state: str = "off") -> list[str]:
    svg = to_svg(Screen(1, "T", (obj,)), PANEL_7IN, state=state)
    return re.findall(r"<text[^>]*>([^<]*)</text>", svg)


def test_every_field_has_a_row() -> None:
    check_fields_are_complete(MultiStateIndicator, FIELDS)


@pytest.mark.parametrize(("path", "value", "label"), FIELDS)
def test_a_field_writes_the_property_of_its_label(path: str, value: Any, label: str) -> None:
    check_field(MultiStateIndicator, path, value, label)


def test_the_settings_agree_with_the_table() -> None:
    left_out = {"DISPLAYFRAME", "HIDE", "BITDATATYPE", "TEXTBACKEFFECT", "FILESAVEARRAY"}
    check_settings(MultiStateIndicator, without_a_field=left_out)


def test_an_object_reads_back_as_it_was_written() -> None:
    check_round_trip(MultiStateIndicator, FIELDS)


def test_every_argument_of_a_number_goes_into_its_own_field() -> None:
    font, small = Font("Arial", 20), Font("Arial", 12)
    obj = added(
        theme=CLASSIC,
        states={7: "Seven", -1: "Minus", 300: "Many"},
        roles={-1: "warning", 300: "danger"},
        name="Steps",
        at=(10, 20, 300, 100),
        visible=when("Step", ">", 2),
        style=Style(frame="double", font=font, label_font=small),
        settings={"alignment": Alignment.LEFT, "text_blinks": (False, False, True)},
    )

    assert replace(obj, added_by=None, known_tags=None) == MultiStateIndicator(
        "Steps",
        obj.rect,
        frame="double",
        tag="Step",
        number_type=1,
        other_number=OtherNumber.NOTHING,
        alignment=Alignment.LEFT,
        used=(True, True, True),
        numbers=(7, -1, 300),
        texts=("Seven", "Minus", "Many"),
        text_colors=(CLASSIC.reading.text, CLASSIC.warning.text, CLASSIC.danger.text),
        back_colors=(CLASSIC.reading.back, CLASSIC.warning.back, CLASSIC.danger.back),
        fonts=(font, font, font),
        text_blinks=(False, False, True),
        label=Label(True, "Step", 0, 12, font=small, position=LabelPosition.TOP),
        visibility=Visibility(True, "Step", Condition.GREATER, 2),
    )


def test_a_bit_has_two_texts_with_the_look_of_a_text() -> None:
    obj, text_of_a_tag = shown(**BIT), shown(tag="Name")
    colors, font = PLANT_LIGHT.reading, PLANT_LIGHT.with_fonts().value_font

    assert isinstance(obj, IndicatorLight)
    assert obj.tag == "Bit"
    assert obj.on == Caption("Guard open", colors.text, colors.back, font=font)
    assert obj.off == Caption("Guard closed", colors.text, colors.back, font=font)
    assert (obj.frame, obj.label) == (text_of_a_tag.frame, text_of_a_tag.label)
    assert obj.rect == text_of_a_tag.rect == added().rect
    assert (texts(obj), texts(obj, "on")) == (["Guard closed", "Step"], ["Guard open", "Step"])


def test_a_number_without_a_role_has_the_same_look_as_the_others() -> None:
    obj = added(roles={2: "danger"})

    reading, danger = PLANT_LIGHT.reading, PLANT_LIGHT.danger
    assert obj.back_colors == (reading.back, danger.back, reading.back)
    assert obj.text_colors == (reading.text, danger.text, reading.text)
    assert added().back_colors == added(roles={}).back_colors == (reading.back,) * 3


def test_settings_replace_the_colors_of_a_role() -> None:
    obj = added(roles={2: "danger"}, settings={"back_colors": (1, 2, 3)})

    assert obj.back_colors == (1, 2, 3)
    assert obj.text_colors[1] == PLANT_LIGHT.danger.text


@pytest.mark.parametrize(
    ("word", "action"),
    [(None, OtherNumber.NOTHING), *((action.name.lower(), action) for action in OtherNumber)],
)
def test_what_shows_for_a_number_without_a_text(word: str | None, action: OtherNumber) -> None:
    settings = {} if word is None else {"other_number": word}

    assert added(settings=settings).other_number is action


def test_the_preview_shows_each_text_and_names_the_numbers() -> None:
    obj = added(states={5: "Five", 2: "Two"}, roles={2: "warning"})
    svg = to_svg(Screen(1, "T", (obj,)), PANEL_7IN)

    assert (texts(obj), texts(obj, "on")) == (["Five", "Step"], ["Two", "Step"])
    assert "It has a text for each of these numbers: 5, 2." in svg
    assert obj.states() == {"off": "while the number is 5", "on": "while the number is 2"}
    one = added(states={5: "Five"})
    assert texts(one) == texts(one, "on") == ["Five", "Step"]


@pytest.mark.parametrize(
    ("arguments", "expected"),
    [
        ({}, "Pass tag=, or tag=, on= and off=, or tag= and states=. This call has none of them."),
        ({"on": "A", "off": "B"}, "This call has on= and off=."),
        ({"tag": "Bit", "on": "A"}, "This call has tag= and on=."),
        ({**BIT, "states": STEPS}, "This call has tag=, on=, off= and states=."),
        ({**BIT, "off": "Guard open"}, "It looks the same as on, so nothing would show the state"),
        ({**BIT, "off": " Guard open\n"}, "It looks the same as on, so nothing would show"),
        ({**BIT, "on": "", "off": " "}, "It looks the same as on, so nothing would show"),
        ({"tag": "Bit"}, "For a bit, pass on= and off= too. For a number, pass states= too."),
        ({"tag": "Step", "on": "A", "off": "B"}, "Pass a Discrete tag."),
        ({"tag": "Bit", "states": STEPS}, "For a bit, pass on= and off= in place of states=."),
        ({"tag": "Level", "states": STEPS}, "Pass a tag that holds a whole number."),
        ({"tag": "Name", "roles": {1: "success"}}, "It is only for states=. Leave it out."),
        ({**BIT, "roles": {1: "success"}}, "It is only for states=. Leave it out."),
        ({**BIT, "longest_text": 5}, "It is only for a tag that holds the text. Leave it out."),
        ({**BIT, "on": "A" * 501}, "It has 501 characters. The most is 500."),
        ({**BIT, "settings": {"object_style": "round"}}, "A text_display is always a rectangle."),
        ({**BIT, "settings": {"look": "round"}}, "For a round lamp, use lamp()."),
        (
            {"tag": "Name", "settings": {"other_number": "nothing"}},
            "Only a text_display with on= and off=, or with states=, has it.",
        ),
        (
            {**BIT, "settings": {"text_colors": (1, 2)}},
            "A text_display with on= and off= does not have it.",
        ),
        (
            {"tag": "Step", "states": STEPS, "settings": {"on.text_color": 5}},
            "A text_display with states= does not have it.",
        ),
    ],
)
def test_the_forms_do_not_mix(arguments: dict[str, Any], expected: str) -> None:
    assert expected in problem(**arguments)


@pytest.mark.parametrize(
    ("arguments", "expected"),
    [
        ({"states": {}}, "Pass a mapping from each number to a text"),
        ({"states": ["Filling"]}, "Pass a mapping from each number to a text"),
        ({"states": {True: "A"}}, "It has the number True"),
        ({"states": {1.5: "A"}}, "It has the number 1.5"),
        ({"states": {2**32: "A"}}, "It has the number 4294967296"),
        ({"states": dict.fromkeys(range(256), "A")}, "It has 256 numbers. The most is 255."),
        ({"states": {5: "ok", 7: None}}, "states has None for 7. Pass a string."),
        ({"states": {5: "ok", 7: "A" * 501}}, "... for 7. It has 501 characters. The most is 500."),
        ({"states": {7: "\n" * 251}}, "The most is 500. A line break counts as two characters."),
        ({"states": {1: "A", 40000: "B"}}, "There is a text for 40000. The tag 'Step' is of the"),
        ({"tag": "Wide", "states": {-1: "A"}}, "There is a text for -1. The tag 'Wide' is of the"),
        ({"roles": "danger"}, "Pass a mapping from a number of states to a role"),
        ({"roles": {4: "danger"}}, "It has 4, which is not a number of states."),
        ({"roles": {True: "danger"}}, "It has True, which is not a number of states."),
        ({"roles": {1: "stop"}}, "It has the role 'stop'. Pass one of success (running"),
        ({"longest_text": 5}, "It is only for a tag that holds the text. Leave it out."),
        (
            {"settings": {"fonts": (Font("Arial", 20),)}},
            "fonts has 1 entry, and the number of texts",
        ),
        ({"settings": {"numbers": (1, 2, 3)}}, "sets a field that states= decides"),
    ],
)
def test_what_cannot_be_right_is_a_problem(arguments: dict[str, Any], expected: str) -> None:
    assert expected in problem(**{"tag": "Step", "states": STEPS, **arguments})


def test_each_wrong_text_has_its_own_error() -> None:
    with pytest.raises(LayoutError) as caught:
        added(states={-1: None, 2: "A", 3: 5})

    first, second = caught.value.problems
    assert first.endswith("states has None for -1. Pass a string.")
    assert second.endswith("states has 5 for 3. Pass a string.")


def test_one_text_of_a_bit_can_be_empty() -> None:
    obj = shown(**BIT | {"off": ""})

    assert (obj.on.text, obj.off.text) == ("Guard open", "")


def test_255_numbers_and_500_characters_are_allowed() -> None:
    assert len(added(states=dict.fromkeys(range(255), "A")).texts) == 255
    assert len(shown(**BIT | {"on": "A " * 250}, width=700, height=400).on.text) == 500


@pytest.mark.parametrize(
    ("number", "stored"),
    [(0, 0), (-1, 2**32 - 1), (-(2**31), 2**31), (2**31 - 1, 2**31 - 1)],
)
def test_a_negative_number_has_the_bits_of_the_tag(number: int, stored: int) -> None:
    rule = StateNumber()

    assert (rule.check(number), rule.encode(number), rule.decode(stored)) == (None, stored, number)


def test_a_number_of_an_unsigned_tag_fills_32_bits() -> None:
    assert StateNumber().encode(2**32 - 1) == 2**32 - 1
    assert StateNumber().decode(2**32) is UNKNOWN


def test_a_font_of_each_text_must_be_large_enough() -> None:
    theme = replace(PLANT_LIGHT, smallest_text=14)
    fonts = (Font("Arial", 16), Font("Arial", 9), Font("Arial", 16))

    def warned(**arguments: Any) -> tuple[str, ...]:
        errors, warnings = report(lambda: added(theme=theme, **arguments))
        assert errors == ()
        return warnings

    assert warned() == ()
    for arguments in ({"settings": {"fonts": fonts}}, {"style": Style(font=fonts[1])}):
        (warning,) = warned(**arguments)
        assert "has a font of 9 points, below the smallest_text of 14" in warning


def test_a_font_that_the_panel_does_not_have_is_an_error() -> None:
    fonts = (Font("Arial", 16), Font("DSEG7 Classic", 24), Font("Arial", 16))

    assert "settings['fonts'] is not valid." in problem(
        tag="Step", states=STEPS, settings={"fonts": fonts}
    )


@pytest.mark.parametrize("size", [PANEL_4IN, PANEL_7IN], ids=str)
@pytest.mark.parametrize(
    "long", [{**BIT, "off": "Word " * 40}, {"states": {1: "Go", 2: "W " * 99}}]
)
def test_a_text_that_does_not_fit_gives_a_warning(size: Any, long: dict[str, Any]) -> None:
    errors, warnings = report(lambda: shown(size, **{"tag": "Step", **long}))

    assert errors == ()
    (warning,) = warnings
    assert "C-more cuts off the text" in warning


def test_a_cmore_micro_has_a_text_for_a_bit() -> None:
    assert isinstance(shown(PANEL_EA3_4IN, **BIT), IndicatorLight)
    assert "on is " in (found := problem(size=PANEL_EA3_4IN, **BIT | {"on": "A" * 41}))
    assert "It has 41 characters. The most is 40 on a C-more Micro." in found


def test_the_advice_for_a_number_on_a_cmore_micro_works() -> None:
    found = problem(size=PANEL_EA3_4IN, tag="Step", states=STEPS)

    assert 'such as text("Filling", visible=when("Step", "==", 1)).' in found
    with panel(PANEL_EA3_4IN, tags=TAGS) as hmi, screen(1, "Test"), stack():
        for number, words in STEPS.items():
            text(words, visible=when("Step", "==", number))
    assert len(hmi.screens[0].objects) >= 3


def _without(**changes: Any) -> Callable[[], Any]:
    return lambda: replace(added(), **changes)


@pytest.mark.parametrize(
    ("make", "expected"),
    [
        (_without(texts=None), "texts is None. Pass a text for each number."),
        (_without(tag=None), "tag is None. Pass a tag that holds a whole number."),
        (_without(number_type=0), "number_type is 0. Pass 1."),
        (_without(numbers=(1, 1, 2)), "numbers has a number two times."),
        (_without(numbers=(1, 2)), "numbers has 2 entries, and the number of texts is 3."),
        (_without(back_effects=(16,)), "back_effects has 1 entry, and the number of texts is 3."),
    ],
)
def test_the_project_refuses_an_object_that_is_not_complete(
    make: Callable[[], Any], expected: str, tmp_path: Path
) -> None:
    with pytest.raises(ValueError, match=re.escape(expected)):
        write_ea9(tmp_path / "a.eap9", [Screen(1, "Test", (make(),))], TAGS)


def test_an_empty_object_of_a_file_has_a_preview() -> None:
    assert texts(MultiStateIndicator("Empty", RECT)) == []


def test_the_project_accepts_the_object(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(project, "_system_tags", dict)
    monkeypatch.setattr(project, "_add_tags", lambda section, *_: section)
    objects = [replace(added(), name="A"), replace(shown(**BIT), name="B")]
    write_ea9(tmp_path / "a.eap9", [Screen(1, "Test", tuple(objects))], TAGS)
