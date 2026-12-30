"""Tests of `text_display` with ``on=`` and ``off=``, and with ``states=``."""

from __future__ import annotations

import re
import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import objects as ea9_objects
from pycmore.ea9 import project
from pycmore.ea9._fonts import Font
from pycmore.ea9._overlaps import pairs_of
from pycmore.ea9._schema import UNKNOWN, Alignment, Condition, LabelPosition
from pycmore.ea9.build import (
    PANEL_4IN,
    PANEL_7IN,
    PANEL_EA3_4IN,
    LayoutError,
    Panel,
    Screen,
    Style,
    stack,
    text,
    text_display,
    when,
)
from pycmore.ea9.kinds import IndicatorLight, MultiStateIndicator, OtherNumber
from pycmore.ea9.kinds.states import StateNumber
from pycmore.ea9.micro import read_micro, write_micro
from pycmore.ea9.objects import Caption, Label, Visibility
from pycmore.ea9.project import write_ea9
from pycmore.ea9.svg import to_svg
from pycmore.ea9.themes import CLASSIC, PLANT_LIGHT, STATES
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
    with Panel(size, theme, tags=TAGS) as hmi, Screen(1, "Test", title_bar=False):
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
    svg = to_svg(ea9_objects.Screen(1, "T", (obj,)), PANEL_7IN, state=state)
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
    svg = to_svg(ea9_objects.Screen(1, "T", (obj,)), PANEL_7IN)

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


def on_micro(label: str = "Step", **arguments: Any) -> list[Any]:
    """Return the objects that a call for `STEPS` with *arguments* adds on a C-more Micro."""
    with Panel(PANEL_EA3_4IN, tags=TAGS) as hmi, Screen(1, "Test", title_bar=False):
        given: dict[str, Any] = {"tag": "Step", "states": STEPS, **arguments}
        text_display(label, **given)
    assert hmi.warnings == ()
    return list(hmi.screens[0].objects)


def test_a_cmore_micro_has_a_text_for_each_number_and_one_for_the_label() -> None:
    objects = on_micro(roles={2: "danger"})

    found = [(obj.name, obj.content.text, obj.visibility.value) for obj in objects]
    assert found == [
        ("TD_Step", "Step", None),
        ("TD_Step_Text1", "Filling", 1),
        ("TD_Step_Text2", "Heating", 2),
        ("TD_Step_Text3", "Mixing", 3),
    ]
    label, *states = objects
    assert all(
        obj.visibility == Visibility(True, "Step", Condition.EQUAL, n)
        for n, obj in enumerate(states, 1)
    )
    # The label is above the others, which share one place and never show together.
    (rect,) = {obj.rect for obj in states}
    assert (label.rect.bottom, label.rect.width) == (rect.y, rect.width)
    apart = {n: replace(obj, whole=None) for n, obj in enumerate(objects)}
    assert not list(pairs_of(apart, micro=True))


@pytest.mark.skipif(sys.platform != "win32", reason="Tags need the Jet database.")
def test_a_project_for_a_cmore_micro_keeps_the_texts_in_their_order(tmp_path: Path) -> None:
    with Panel(PANEL_EA3_4IN, tags=TAGS) as hmi, Screen(1, "Test"):
        text_display("Step", tag="Step", states=STEPS, roles={2: "danger"})
    write_micro(tmp_path / "steps.mgp", hmi)
    names = [obj.name for obj in read_micro(tmp_path / "steps.mgp").screens[0].objects]
    texts = ["TD_Step", *(f"TD_Step_Text{n}" for n in STEPS)]
    assert names[-4:] == texts


def test_each_text_on_a_cmore_micro_has_the_look_that_a_cm5_shows() -> None:
    arguments: dict[str, Any] = {
        "roles": {1: "success", 3: "info"},
        "style": Style(font=Font("Arial", 14, bold=True)),
        "settings": {"alignment": "top_left", "frame": "raised"},
    }
    cm5, states = added(size=PANEL_4IN, **arguments), on_micro(**arguments)[1:]

    for n, obj in enumerate(states):
        look = obj.content
        assert (look.text, look.text_color, look.back_color, look.font, look.alignment) == (
            cm5.texts[n],
            cm5.text_colors[n],
            cm5.back_colors[n],
            cm5.fonts[n],
            cm5.alignment,
        )
        assert obj.frame == cm5.frame


def test_a_negative_number_and_a_long_name_give_good_names() -> None:
    assert on_micro(states={-2: "Jam"})[-1].name == "TD_Step_TextMinus2"
    names = [obj.name for obj in on_micro(name="N" * 40)]
    assert len(set(names)) == len(names) and max(map(len, names)) == 40
    assert names[1:] == [f"{'N' * 34}_Text{n}" for n in STEPS]


def test_visible_on_a_cmore_micro_leaves_only_the_numbers_that_count() -> None:
    objects = on_micro(visible=when("Step", ">", 1))

    assert [obj.content.text for obj in objects] == ["Step", "Heating", "Mixing"]
    assert objects[0].name == "TD_Step"
    assert objects[0].visibility == Visibility(True, "Step", Condition.GREATER, 1)


@pytest.mark.parametrize(
    ("arguments", "expected"),
    [
        (
            {"visible": "Bit"},
            "visible= uses the tag 'Bit'. On a C-more Micro, it can use only the tag of the text_display. "
            "Pass visible=when('Step', '!=', 0), and let your PLC write 0 while the operator must not see the text.",
        ),
        (
            {"visible": when("Step", ">", 9)},
            "Pass a condition that is true for at least one of these numbers, or leave visible= out.",
        ),
        (
            {"settings": {"other_number": "last_text"}},
            "For a number without a text, only the label can show. Leave it out, and add a text to states= for each number.",
        ),
        ({"settings": {"text_blinks": (True, False, False)}}, "A text cannot blink there. Leave it out."),
        ({"settings": {"back_blinks": (True, True, True)}}, "A text cannot blink there. Leave it out."),
        ({"settings": {"locked": True}}, "C-more Micro does not have that. Leave it out."),
        ({"settings": {"back_effects": ("solid", "mixed_1", "solid")}}, "it can be only one of 'solid', 'horizontal_1'"),
        ({"settings": {"fonts": (Font("Arial", 20),)}}, "fonts has 1 entry, and the number of texts is 3."),
        ({"states": {40000: "Go"}}, "There is a text for 40000."),
    ],
)  # fmt: skip
def test_the_error_names_what_cannot_work_on_a_cmore_micro(
    arguments: dict[str, Any], expected: str
) -> None:
    assert expected in problem(
        **{"size": PANEL_EA3_4IN, "tag": "Step", "states": STEPS, **arguments}
    )


def test_settings_that_a_cmore_micro_has_work() -> None:
    settings = {
        "text_blinks": (False,) * 3,
        "other_number": "nothing",
        "back_effects": ("horizontal_1",) * 3,
    }
    assert {obj.content.back_effect for obj in on_micro(settings=settings)[1:]} == {16}


def test_write_micro_refuses_the_object_of_a_cm5(tmp_path: Path) -> None:
    with Panel(PANEL_EA3_4IN, tags=TAGS) as hmi, Screen(1, "Test"):
        text("A")
    (page,) = hmi.screens
    screens = [replace(page, objects=(*page.objects, replace(added(), name="Other")))]
    with pytest.raises(ValueError, match="Add a StaticText for each number, with a `visibility`"):
        write_micro(tmp_path / "steps.mgp", screens)


def test_texts_that_do_not_fit_on_a_cmore_micro_give_one_warning() -> None:
    long = {number: f"{word} " * 12 for number, word in STEPS.items()}

    def fill(**place: Any) -> Any:
        with Panel(PANEL_EA3_4IN, tags=TAGS) as hmi, Screen(1, "Test", title_bar=False):
            text_display("Step", tag="Step", states=long, **place)
        return hmi

    errors, (warning,) = report(fill)
    assert errors == ()
    assert warning.count("C-more cuts off the text") == 3
    assert (
        match := re.search(r"Make it at least (\d+) pixels high, or use a shorter text", warning)
    )
    # That height is enough, and one pixel less is not.
    assert report(lambda: fill(height=int(match[1]))) == ((), ())
    _, (warning,) = report(lambda: fill(height=int(match[1]) - 1))
    assert "C-more cuts off the text" in warning


def test_the_layout_of_a_cmore_micro_sees_one_object() -> None:
    def displays(second: tuple[int, int, int, int]) -> None:
        with Panel(PANEL_EA3_4IN, tags=TAGS), Screen(1, "Test", title_bar=False):
            text_display("One", tag="Step", states=STEPS, at=(0, 0, 200, 80))
            text_display("Two", tag="Wide", states=STEPS, at=second)

    assert report(lambda: displays((210, 0, 200, 80))) == ((), ())
    _, (warning,) = report(lambda: displays((150, 0, 200, 80)))
    assert "lies above text_display" in warning


def test_a_stack_of_a_cmore_micro_knows_when_the_display_shows() -> None:
    def fill() -> None:
        with Panel(PANEL_EA3_4IN, tags=TAGS), Screen(1, "Test"), stack():
            text_display("Step", tag="Step", states=STEPS, visible=when("Step", ">=", 1))
            text("Off", role="light", visible=when("Step", "<", 1))

    assert report(fill) == ((), ())


@pytest.mark.parametrize(
    ("values", "expected"), [({}, "Filling"), ({"Step": 3}, "Mixing"), ({"Step": 7}, None)]
)
def test_the_preview_of_a_cmore_micro_shows_one_text(
    values: dict[str, Any], expected: str | None
) -> None:
    svg = to_svg(ea9_objects.Screen(1, "T", tuple(on_micro())), PANEL_EA3_4IN, values=values)
    found = [word for word in re.findall(r"<text[^>]*>([^<]*)</text>", svg) if word.strip()]
    assert found == ["Step", *([expected] if expected else [])]


@pytest.mark.parametrize("label", ["Step", ""])
@pytest.mark.parametrize("state", ["off", "on"])
@pytest.mark.parametrize("states", [STEPS, {4: "Only"}], ids=len)
@pytest.mark.parametrize("stacked", [False, True])
def test_the_preview_of_a_state_is_the_same_on_each_panel(
    label: str, state: Any, states: dict[int, str], stacked: bool
) -> None:
    def picture(size: Any) -> tuple[list[str], bool]:
        with Panel(size, tags=TAGS) as hmi, Screen(1, "Test", title_bar=False), stack():
            if stacked:
                text("Upper", visible="Bit")
            text_display(label, tag="Step", states=states)
        svg = to_svg(hmi.screens[0], size, state=state)
        return sorted(re.findall(r"<text[^>]*>([^<]*)</text>", svg)), "a stack of 2 objects" in svg

    assert picture(PANEL_EA3_4IN) == picture(PANEL_4IN)


def test_the_preview_keeps_two_displays_in_one_place_apart() -> None:
    def shown(size: Any, state: Any, values: dict[str, Any] | None, *wide: str) -> list[str]:
        with Panel(size, tags=TAGS) as hmi, Screen(1, "Test", title_bar=False), stack():
            text_display("", tag="Step", states={4: "Only"})
            text_display("", tag="Wide", states=dict(enumerate(wide, 5)))
        svg = to_svg(hmi.screens[0], size, state=state, values=values)
        return [word for word in re.findall(r"<text[^>]*>([^<]*)</text>", svg) if word.strip()]

    for state in ("off", "on"):
        for size in (PANEL_EA3_4IN, PANEL_4IN):
            assert shown(size, state, None, "Other") == ["Other"]
        assert shown(PANEL_EA3_4IN, state, {"Wide": 5}, "Other", "More") == ["Other"]


@pytest.mark.skipif(sys.platform != "win32", reason="Tags need the Jet database.")
@pytest.mark.parametrize(
    ("data_type", "expected"),
    [
        (TagDataType.FLOATING_PT_32, "tag is 'Later', a tag of the type Floating_PT_32."),
        (TagDataType.DISCRETE, "tag is 'Later', a tag of the type Discrete."),
        (TagDataType.UNSIGNED_INT_16, "There is a text for -1."),
    ],
)
def test_a_tag_that_arrives_late_has_one_message_about_the_display(
    tmp_path: Path, data_type: TagDataType, expected: str
) -> None:
    with Panel(PANEL_EA3_4IN) as hmi, Screen(1, "Test"):
        text_display("Step", tag="Later", states={-1: "Back", **STEPS})

    with pytest.raises(ValueError, match="Later") as caught:
        write_micro(tmp_path / "steps.mgp", hmi, [Tag("Later", data_type)])
    (line,) = str(caught.value).splitlines()
    assert "MultiStateIndicator 'TD_Later' from text_display \"Step\"" in line
    assert expected in line


@pytest.mark.skipif(sys.platform != "win32", reason="Tags need the Jet database.")
def test_too_many_numbers_name_the_displays_that_add_them(tmp_path: Path) -> None:
    with Panel(PANEL_EA3_4IN) as hmi, Screen(1, "Test", title_bar=False):
        for n, count in enumerate((60, 90, 70, 80)):
            place = 10 + 110 * n, 70, 100, 80
            text_display(f"D{n}", tag=f"T{n}", states=dict.fromkeys(range(count), "x"), at=place)

    tags = [Tag(f"T{n}", TagDataType.SIGNED_INT_16) for n in range(4)]
    with pytest.raises(ValueError, match="texts and shapes") as caught:
        write_micro(tmp_path / "steps.mgp", hmi, tags)
    (line,) = str(caught.value).splitlines()
    assert "it has 304 texts and shapes. The most in C-more Micro is 255." in line
    counts = [int(n) for n in re.findall(r"(\d+) by text_display", line)]
    assert len(counts) > 1 and counts == [91, 81, 71, 61][: len(counts)]
    assert line.endswith("Pass fewer numbers, or move objects to another screen.")


def test_the_preview_of_a_cmore_micro_counts_a_display_as_one_object() -> None:
    def left_out(size: Any, *, stacked: bool) -> list[str]:
        with Panel(size, tags=TAGS) as hmi, Screen(1, "Test", title_bar=False):
            text("First")
            with stack():
                if stacked:
                    text_display("Step", tag="Step", states=STEPS, visible=when("Step", ">", 1))
                text_display("Wide", tag="Wide", states=STEPS)
        svg = to_svg(hmi.screens[0], size, values={"Bit": 1})
        return re.findall(r"The picture leaves out \d+ of the objects", svg)

    for stacked in (False, True):
        micro, cm5 = (left_out(size, stacked=stacked) for size in (PANEL_EA3_4IN, PANEL_4IN))
        assert micro == cm5 and len(cm5) == stacked


@pytest.mark.parametrize("role", STATES)
def test_a_text_accepts_each_role_of_a_state(role: str) -> None:
    with Panel(PANEL_7IN) as hmi, Screen(1, "Test", title_bar=False):
        text("Held", role=role)
    obj: Any = hmi.screens[0].objects[-1]
    look, colors = obj.content, PLANT_LIGHT.colors(role)
    assert (look.text_color, look.back_color) == (colors.text, colors.back)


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
        write_ea9(tmp_path / "a.eap9", [ea9_objects.Screen(1, "Test", (make(),))], TAGS)


def test_an_empty_object_of_a_file_has_a_preview() -> None:
    assert texts(MultiStateIndicator("Empty", RECT)) == []


def test_the_project_accepts_the_object(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(project, "_system_tags", dict)
    monkeypatch.setattr(project, "_add_tags", lambda section, *_: section)
    objects = [replace(added(), name="A"), replace(shown(**BIT), name="B")]
    write_ea9(tmp_path / "a.eap9", [ea9_objects.Screen(1, "Test", tuple(objects))], TAGS)
