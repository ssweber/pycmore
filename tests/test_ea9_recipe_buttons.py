"""Tests of `Recipe` and `recipe_button`.

The table of settings has labels for only a few settings of a `Recipe`. `FIELDS` has the editor's
names of the others. The data types are those that the dialog of a recipe showed in C-more 9.03.
`tests/test_ea9_recipe_live.py` reads that dialog. The limits of the whole numbers are those of the
data types.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9._blocks import LayoutWarning
from pycmore.ea9._object import Caption, Label, ProjectContents, Visibility
from pycmore.ea9._records import Property
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import Alignment, Condition, ObjectStyle, Press
from pycmore.ea9.build import (
    CLASSIC,
    PANEL_7IN,
    PANEL_EA3_4IN,
    PLANT_LIGHT,
    LayoutError,
    Theme,
    panel,
    recipe_button,
    screen,
)
from pycmore.ea9.kinds import CLASSES
from pycmore.ea9.kinds.numbers import Notification
from pycmore.ea9.kinds.recipe_buttons import TWICE, Recipe, RecipeSource, RecipeType
from pycmore.ea9.objects import Screen
from pycmore.ea9.project import _screen_problems, write_ea9
from pycmore.ea9.svg import to_svg
from pycmore.tags import Device, Tag, TagDataType

from .ea9_reports import report
from .ea9_types import (
    FONT,
    RECT,
    check_field,
    check_fields_are_complete,
    check_round_trip,
    check_settings,
)

T = TagDataType
FIELDS = [
    ("name", "Other", "NAME"),
    ("frame", 25, "DISPLAYFRAME_EX"),
    ("locked", True, "LOCK"),
    ("description", "About", "DESCRIPTION"),
    ("visibility.enabled", True, "VISIBLE"),
    ("visibility.tag", "tag1", "VISIBLETAGID"),
    ("visibility.condition", 2, "VISIBLECONDITION"),
    ("visibility.value", 7.5, "VISIBLEVALUE"),
    ("tags", ("tag2", "tag3", "tag4"), "DESTTAGIDARRAY"),
    ("numbers", (5.5, None, 1), "SOURCEVALUEARRAY"),
    ("texts", (None, "Cola "), "SOURCESTRVALUEARRAY"),
    ("data_types", (6, 7, 0), "DATATYPEARRAY"),
    ("sources", (0, None, 1), "SOURCESELECTARRAY"),
    ("source_tags", ("tag8", None, "tag9"), "SOURCETAGIDARRAY"),
    ("use_load_tag", True, "WRITEEVENT"),
    ("load_tag", "tag5", "WRITEEVENTTAGID"),
    ("content.text", "Words", "TEXT"),
    ("content.text_color", 101, "TEXTFORECOLOR"),
    ("content.back_color", 102, "TEXTBACKCOLOR"),
    ("content.back_effect", 16, "TEXTBACKEFFECT"),
    ("content.font", FONT, "TEXTFONTID"),
    ("content.alignment", Alignment.RIGHT, "TEXTALIGNMENT"),
    ("content.text_blink", True, "TEXTFOREBLINK"),
    ("content.back_blink", True, "TEXTBACKBLINK"),
    ("password", True, "PASSWORD"),
    ("object_style", 1, "General/Object Style"),
    ("label.shown", True, "LABEL"),
    ("label.text", "Words", "LABELTEXT"),
    ("label.text_color", 103, "LABELFORECOLOR"),
    ("label.back_color", 104, "LABELBACKCOLOR"),
    ("label.back_effect", 17, "LABELBACKEFFECT"),
    ("label.font", FONT, "LABELFONTID"),
    ("label.alignment", 5, "LABELALIGNMENT"),
    ("label.position", 1, "LABELPOSITION"),
    ("notification.enabled", True, "NOTIFY"),
    ("notification.tag", "tag6", "NOTIFYTAGID"),
    ("notification.handshake_tag", "tag7", "HANDSHAKETAGID"),
    ("notification.timeout", 600, "HANDSHAKETIMEOUT"),
]
# These have labels in the table.
LABELS = {
    "name": "Name",
    "frame": "Misc/Frame Type",
    "locked": "Lock",
    "description": "Misc/Description",
    "use_load_tag": "General/Use Write Event Tag",
    "load_tag": "General/Use Write Event Tag/Write Event Tag",
}
BIT = Tag("Heat", T.DISCRETE)
WORD = Tag("Speed", T.SIGNED_INT_16)
REAL = Tag("Level", T.FLOATING_PT_32)
NAME = Tag("Product", T.ASCII_STRING, data_count=8)


OTHER = " To write the value of another tag, use values_from=."


def recipe(values: Any = None, theme: Theme = PLANT_LIGHT, **arguments: Any) -> Recipe:
    with panel(PANEL_7IN, theme) as hmi, screen(1, "Test", title_bar=False):
        recipe_button("Cola", values=values, **arguments)
    obj = hmi.screens[0].objects[-1]
    assert isinstance(obj, Recipe)
    return obj


def problem(values: Any = None, **arguments: Any) -> str:
    """Return the only problem of the call, without the call and its line."""
    with pytest.raises(LayoutError) as caught:
        recipe(values, **arguments)
    (found,) = caught.value.problems
    call, _, said = found.partition(f"{Path(__file__).name}:")
    assert 'recipe_button "Cola"' in call
    return said.partition(": ")[2]


def found_by_write(tmp_path: Path, obj: Recipe, *tags: Tag) -> str:
    with pytest.raises(ValueError) as caught:
        write_ea9(tmp_path / "a.eap9", [Screen(1, "One", (obj,))], tags)
    return str(caught.value)


def test_every_field_has_a_row() -> None:
    check_fields_are_complete(Recipe, FIELDS)


@pytest.mark.parametrize(("path", "value", "label"), FIELDS)
def test_a_field_writes_the_property_of_its_name(path: str, value: Any, label: str) -> None:
    check_field(Recipe, path, value, LABELS.get(path, label))


def test_the_settings_agree_with_the_table() -> None:
    without = {
        "DISPLAYFRAME", "HIDE", "INTERLOCK", "INTERLOCKCONDITION", "INTERLOCKTAGID",
        "INTERLOCKVALUE", "PASSWORDMASTER", "PASSWORDGROUP", "TAGNAME", "CHKPROGRESS", "RECIPE",
        "SOURCETYPE", "READTAGID", "SOURCETAGID", "SOURCEINDEX", "RECIPESHEET",
    }  # fmt: skip
    check_settings(Recipe, without)


def test_the_rules_are_those_of_the_same_ids_elsewhere() -> None:
    # The last one counts. The style of a number entry has the same ID and an enum of its own.
    names = ("NumericEntry", "ChangeScreen", "PushButton")
    rules = {p.id: p.rule for name in names for p in CLASSES[name].SETTINGS}
    own = {p.path for p in Recipe.SETTINGS if rules.get(p.id) != p.rule}
    values = {"tags", "numbers", "texts", "data_types", "sources", "source_tags"}
    assert own == values | {"use_load_tag", "load_tag"}


def test_an_object_reads_back_as_it_was_written() -> None:
    check_round_trip(Recipe, FIELDS)


def test_a_recipe_button_has_every_argument() -> None:
    values = {"Speed": 100, BIT: True, NAME: "Cola", "Level": 82.5, "Door": False}
    obj = recipe(
        values,
        role="start",
        at=(10, 20, 300, 100),
        name="Load",
        visible="Shown",
        settings={
            "look": "round",
            "use_load_tag": True,
            "load_tag": "Remote",
            "notification.enabled": True,
            "notification.tag": "Loaded",
            "notification.handshake_tag": "Seen",
        },
    )
    colors = PLANT_LIGHT.start
    assert obj == Recipe(
        "Load",
        Rect(10, 20, 300, 100),
        frame=PLANT_LIGHT.frame,
        visibility=Visibility(True, "Shown", Condition.EQUAL, 1),
        tags=("Speed", "Heat", "Product", "Level", "Door"),
        numbers=(100, 1, None, 82.5, 0),
        texts=(None, None, "Cola"),
        data_types=(None, RecipeType.DISCRETE, None, None, RecipeType.DISCRETE),
        use_load_tag=True,
        load_tag="Remote",
        content=Caption(
            "Cola", colors.text, colors.back, font=PLANT_LIGHT.with_fonts().button_font
        ),
        object_style=ObjectStyle.ROUND,
        notification=Notification(True, "Loaded", "Seen"),
    )


# The number of each data type in the file. C-more's dialog showed the name of each.
NUMBERS = {
    T.DISCRETE: 0,
    T.SIGNED_INT_16: 1,
    T.SIGNED_INT_32: 1,
    T.UNSIGNED_INT_16: 2,
    T.UNSIGNED_INT_32: 2,
    T.BCD_INT_16: 5,
    T.BCD_INT_32: 5,
    T.FLOATING_PT_32: 6,
    T.ASCII_STRING: 7,
}


def test_the_object_gets_the_data_type_of_each_tag() -> None:
    tags = {kind.name: Tag(kind.name, kind, data_count=4) for kind in T}
    values = {name: "A" if tag.data_type == T.ASCII_STRING else 1 for name, tag in tags.items()}

    obj = recipe(values).fitted(ProjectContents(tags, {1}))

    assert obj.data_types == tuple(NUMBERS[TagDataType(tag.data_type)] for tag in tags.values())


@pytest.mark.parametrize(
    ("kind", "low", "high"),
    [
        (T.SIGNED_INT_16, -32768, 32767),
        (T.SIGNED_INT_32, -2147483648, 2147483647),
        (T.UNSIGNED_INT_16, 0, 65535),
        (T.UNSIGNED_INT_32, 0, 4294967295),
        (T.BCD_INT_16, 0, 9999),
        (T.BCD_INT_32, 0, 99999999),
    ],
)
def test_a_whole_number_must_fit_its_tag(kind: TagDataType, low: int, high: int) -> None:
    tag = Tag("N", kind)
    assert recipe({tag: low}).numbers == (low,)
    assert recipe({tag: float(high)}).numbers == (high,)
    said = f"The tag is of the type {kind}. Pass a whole number, {low} to {high}."
    for wrong in (low - 1, high + 1):
        assert problem({tag: wrong}) == f"values has {wrong} for 'N'. {said}"
    assert problem({tag: 1.5}) == (
        f"values has 1.5 for 'N'. The tag is of the type {kind}, which holds whole numbers, {low} to {high}. "
        'Pass a whole number. Or pass what the operator reads, Decimal("1.5").'
    )


@pytest.mark.parametrize(
    "value",
    [
        0,
        100,
        82.5,
        0.1,
        -0.1,
        0.001,
        0.000001,
        1234567,
        123.4567,
        16777216,
        1e15,
        1e20,
        -1e10,
        1e28,
    ],
)
def test_a_float_tag_takes_a_number_that_it_holds(value: float) -> None:
    assert recipe({REAL: value}).numbers == (value,)


@pytest.mark.parametrize(
    ("value", "instead"),
    [
        (1 / 3, "0.333333"),
        (3.14159265, "3.141593"),
        (0.1234567, "0.123457"),
        (1e-10, "0.0"),
        (16777217, "16777220.0"),
        (1234567.891, "1234568.0"),
        (123456.789012, "123456.8"),
    ],
)
def test_a_float_tag_refuses_a_number_that_would_change(value: float, instead: str) -> None:
    assert problem({REAL: value}).endswith(f"Pass {instead}.")
    recipe({REAL: float(instead)})


@pytest.mark.parametrize(
    ("tag", "value", "reason"),
    [
        (BIT, 2, "The tag is of the type Discrete. Pass a whole number, 0 to 1."),
        (NAME, "123456789", "The text has 9 characters, and the tag holds 8."),
        (REAL, 8e28, "The dialog of a recipe fails on a number beyond 7.9e+28."),
        ("Any", "", "C-more shows no value for an empty text. Pass a space."),
    ],
)
def test_a_value_that_its_tag_cannot_get_is_refused(tag: Any, value: Any, reason: str) -> None:
    name = tag.tag_name if isinstance(tag, Tag) else tag
    assert problem({tag: value}) == f"values has {value!r} for {name!r}. {reason}"


@pytest.mark.parametrize(
    ("tag", "value", "reason"),
    [
        (WORD, True, "The value True is only for a Discrete tag."),
        (REAL, False, "The value False is only for a Discrete tag."),
        (NAME, True, "The value True is only for a Discrete tag."),
        (WORD, "100", "The value '100' is a text, and only an Ascii_String tag holds one."),
        (BIT, "on", "The value 'on' is a text, and only an Ascii_String tag holds one."),
        (NAME, 5, "The value 5 is a number, and an Ascii_String tag holds a text."),
    ],
)
def test_a_tag_of_another_type_is_refused(tag: Tag, value: Any, reason: str) -> None:
    said = problem({tag: value})
    hint = OTHER if isinstance(value, str) else ""
    assert said == f"values has {tag.tag_name!r}, a tag of the type {tag.data_type}. {reason}{hint}"


@pytest.mark.parametrize("text", ["é", "a\nb", "a\tb"])
def test_a_text_has_only_printable_characters(text: str) -> None:
    assert "Pass only printable ASCII characters." in problem({"Any": text})


@pytest.mark.parametrize(
    ("tag", "text", "reason"),
    [
        ("Product", "x" * 129, "It has 129 characters. The most is 128."),
        (NAME, "x" * 129, "The text has 129 characters, and the tag holds 8."),
        (WORD, "x" * 129, "It has 129 characters. The most is 128."),
        ("Product", "\x07", "Pass only printable ASCII characters."),
        (NAME, "\ud800", "Pass only printable ASCII characters."),
    ],
)
def test_a_text_that_no_recipe_can_hold_is_named_by_its_tag(
    tag: Any, text: str, reason: str
) -> None:
    said = problem({"Any": 1, tag: text})
    name = tag.tag_name if isinstance(tag, Tag) else tag
    assert re.fullmatch(rf"values has '[^']*'?\.* for '{name}'\. {re.escape(reason)}.*", said)


@pytest.mark.parametrize("value", [None, float("nan"), float("inf"), 2**60 + 1, (1,), BIT])
def test_another_value_is_refused(value: Any) -> None:
    assert "for 'Any'. Pass True, False, a text, or a finite number" in problem({"Any": value})


@pytest.mark.parametrize("values", [{}, {f"T{n}": n for n in range(100)}, ["Speed"], "Speed"])
def test_values_is_a_mapping_of_1_to_99_tags(values: Any) -> None:
    said = problem(values)
    assert said.startswith("values is ")
    assert said.endswith("Pass a mapping from each tag to its value, with 1 to 99 tags.")


def test_a_problem_of_another_argument_adds_no_problem_of_a_value() -> None:
    with pytest.raises(LayoutError) as caught:
        recipe({NAME: "Cola"}, role="unknown", settings={"locked": 5})
    assert len(caught.value.problems) == 2


def test_99_values_are_accepted() -> None:
    values = {f"T{n}": n for n in range(99)}
    obj = recipe(values)
    assert (obj.tags, obj.numbers) == (tuple(values), tuple(values.values()))


def test_a_key_that_is_no_tag_is_refused() -> None:
    assert problem({5: 1}) == "values has 5, which is not a Tag or the name of a tag."


def test_a_tag_has_one_value() -> None:
    said = problem({WORD: 1, "Speed": 2})
    assert said == "values has 2 for 'Speed'. The tag is there twice. Pass each tag one time."


def click(name: str, kind: TagDataType, address: str, count: int = 1, device: str = "A") -> Tag:
    return Tag(name, kind, address, Device("click", device), data_count=count)


@pytest.mark.parametrize(
    ("first", "second", "value", "where"),
    [
        (click("P", T.SIGNED_INT_16, "DS1"), click("Q", T.SIGNED_INT_16, "DS1"), 1, "DS1"),
        (click("P", T.SIGNED_INT_16, "DS1"), click("Q", T.BCD_INT_16, "DS1"), 1, "DS1"),
        (click("P", T.DISCRETE, "Y1"), click("Q", T.DISCRETE, "Y001"), True, "Y1"),
        (click("P", T.ASCII_STRING, "TXT1", 8), click("Q", T.ASCII_STRING, "TXT5", 8), "a", "TXT5"),
        (click("P", T.ASCII_STRING, "TXT8"), click("Q", T.ASCII_STRING, "TXT1", 8), "a", "TXT8"),
    ],
)
def test_two_tags_cannot_have_the_same_address(
    tmp_path: Path, first: Tag, second: Tag, value: Any, where: str
) -> None:
    said = f"values has 'P' and 'Q', which both write to {where} of A. Pass only one of them."
    assert problem({first: value, second: value}) == said
    assert said in found_by_write(tmp_path, recipe({"P": value, "Q": value}), first, second)


@pytest.mark.parametrize(
    ("first", "second", "value"),
    [
        (click("P", T.SIGNED_INT_16, "DS1"), click("Q", T.SIGNED_INT_16, "DS2"), 1),
        (click("P", T.SIGNED_INT_16, "DS1"), click("Q", T.SIGNED_INT_16, "TD1"), 1),
        (click("P", T.DISCRETE, "C1"), click("Q", T.DISCRETE, "C1", device="B"), True),
        (click("P", T.ASCII_STRING, "TXT1", 8), click("Q", T.ASCII_STRING, "TXT9", 8), "a"),
        (Tag("P", T.SIGNED_INT_16), Tag("Q", T.SIGNED_INT_16), 1),
    ],
)
def test_tags_with_different_addresses_are_accepted(first: Tag, second: Tag, value: Any) -> None:
    assert recipe({first: value, second: value}).tags == ("P", "Q")


@pytest.mark.parametrize(
    "arguments",
    [
        {"visible": "GoAlias"},
        {"settings": {"use_load_tag": True, "load_tag": "GoAlias"}},
        {
            "settings": {
                "notification.enabled": True,
                "notification.tag": "GoAlias",
                "notification.handshake_tag": "Seen",
            }
        },
        {
            "settings": {
                "notification.enabled": True,
                "notification.tag": "Seen",
                "notification.handshake_tag": "GoAlias",
            }
        },
    ],
    ids=["visible", "load", "notification", "handshake"],
)
def test_a_tag_that_a_press_does_not_write_can_have_an_address_of_the_values(
    tmp_path: Path, arguments: dict[str, Any]
) -> None:
    tags = [click(name, T.DISCRETE, "C1") for name in ("Go", "GoAlias")]
    tags.append(click("Seen", T.DISCRETE, "C2"))
    with pytest.warns(LayoutWarning, match="'Go' and 'GoAlias' have the same address, C1 of A"):
        with panel(PANEL_7IN, tags=tags) as hmi, screen(1, "Test", title_bar=False):
            recipe_button("Cola", values={"Go": False}, **arguments)

    obj = hmi.screens[0].objects[-1]
    assert isinstance(obj, Recipe) and obj.tags == ("Go",)
    assert "GoAlias" in [name for _, name, _ in obj.used_tags()]
    assert list(_screen_problems(hmi.screens, {tag.tag_name: tag for tag in tags})) == []


def test_settings_cannot_change_the_values() -> None:
    for path, value in {
        "tags": ("A",),
        "numbers": (5,),
        "texts": ("a",),
        "data_types": (1,),
    }.items():
        assert "Use values= instead." in problem({"Speed": 1}, settings={path: value})
    for path, value in {"sources": ("tag",), "source_tags": ("A",)}.items():
        assert "Use values_from= instead." in problem({"Speed": 1}, settings={path: value})
    # Without values=, the advice must not name it.
    for path, value in {"tags": ("A",), "numbers": (5,), "sources": ("tag",)}.items():
        said = problem(values_from={"Speed": "Cola_Speed"}, settings={path: value})
        assert "Use values_from= instead." in said
    both = problem({"Heat": 1}, values_from={"Speed": "Cola_Speed"}, settings={"tags": ("A",)})
    assert "Use values= instead." in both


@pytest.mark.parametrize(
    ("values", "tag", "message"),
    [
        ({"Speed": 40000}, WORD, "values has 40000 for 'Speed'."),
        (
            {"Speed": True},
            WORD,
            "values has 'Speed', a tag of the type Signed_int_16. The value True is only for",
        ),
        ({"Product": "123456789"}, NAME, "values has '123456789' for 'Product'."),
        ({"Lost": 1}, WORD, "values has 'Lost'. There is no tag with that name"),
    ],
)
def test_write_ea9_checks_a_tag_that_the_caller_named(
    tmp_path: Path, values: Mapping[str, Any], tag: Tag, message: str
) -> None:
    said = found_by_write(tmp_path, recipe(values), tag)
    assert message in said
    assert f"{Path(__file__).name}:" in said


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"tags": None}, "tags is None. Pass a tag for each value."),
        (
            {"data_types": (RecipeType.TEXT,), "numbers": None},
            "values has 'Speed', a tag of the type Signed_int_16. The value '' is a text",
        ),
        ({"numbers": (1, 2)}, "numbers has more values than tags has tags."),
        (
            {"texts": ("1",)},
            "values has 'Speed', a tag of the type Signed_int_16. The value '1' is",
        ),
    ],
)
def test_write_ea9_refuses_an_object_that_is_not_complete(
    tmp_path: Path, fields: Mapping[str, Any], message: str
) -> None:
    obj = replace(Recipe("R", RECT, tags=("Speed",), numbers=(1,)), **fields)
    assert message in found_by_write(tmp_path, obj, WORD)


def test_a_discrete_tag_without_a_number_is_off() -> None:
    """The samples of the EA9 editor have such rows."""
    kinds = (RecipeType.SIGNED, None, RecipeType.DISCRETE)
    obj = Recipe("R", RECT, tags=("Speed", "Heat", "Door"), numbers=(350,), data_types=kinds)
    tags = {tag.tag_name: tag for tag in (WORD, BIT, Tag("Door", T.DISCRETE))}

    page = Screen(1, "Test", (obj,))
    said = "A press writes 350 to Speed, False to Heat, False to Door."
    assert said in to_svg(page, PANEL_7IN)
    assert list(_screen_problems([page], tags)) == []
    written = obj.fitted(ProjectContents(tags, {1}))
    assert (written.numbers, written.data_types) == ((350, 0, 0), (1, 0, 0))


@pytest.mark.parametrize("kinds", [(), (RecipeType.SIGNED,), (RecipeType.TEXT,)])
@pytest.mark.parametrize("data_type", [T.SIGNED_INT_16, T.FLOATING_PT_32, T.ASCII_STRING])
def test_another_tag_without_a_value_is_an_error(
    kinds: tuple[RecipeType, ...], data_type: T
) -> None:
    kinds = (RecipeType.SIGNED, *kinds)
    obj = Recipe("R", RECT, tags=("Speed", "Rate"), numbers=(350,), data_types=kinds)
    rate = Tag("Rate", data_type, data_count=8 if data_type == T.ASCII_STRING else 1)

    problems = list(_screen_problems([Screen(1, "Test", (obj,))], {"Speed": WORD, "Rate": rate}))
    assert problems and all("'Rate'" in problem for problem in problems)


@pytest.mark.parametrize("item", [Property(0x2678, 0), Property(0x2678, 1)])
def test_write_ea9_refuses_another_source_of_the_values(tmp_path: Path, item: Property) -> None:
    obj = Recipe("R", RECT, tags=("Speed",), numbers=(1,), extra=(item,))
    assert "It says where the values come from." in found_by_write(tmp_path, obj, WORD)


def test_the_preview_says_what_a_press_writes() -> None:
    page = Screen(1, "Test", (recipe({WORD: 100, BIT: True, NAME: "A&B"}),))
    assert "A press writes 100 to Speed, True to Heat, 'A&amp;B' to Product." in to_svg(
        page, PANEL_7IN
    )


@pytest.mark.parametrize("theme", [PLANT_LIGHT, CLASSIC])
def test_a_button_with_a_label_has_room_for_a_finger(theme: Theme) -> None:
    obj = recipe({"Speed": 1}, theme, settings={"label": "Recipe"})
    assert obj.label == replace(obj.label, shown=True, text="Recipe") != Label()
    assert obj.pressed_box(obj.rect).height >= PANEL_7IN.touch


def test_a_button_that_is_too_small_for_a_finger_is_a_warning() -> None:
    errors, (found,) = report(lambda: recipe({"Speed": 1}, height=40))
    assert errors == ()
    assert 'recipe_button "Cola"' in found
    assert "An object that an operator presses should be at least 60 x 60" in found


def test_a_value_type_that_is_not_that_of_the_tag_is_refused() -> None:
    types = TagDataType
    whole = (RecipeType.SIGNED, RecipeType.UNSIGNED, RecipeType.HEX, RecipeType.OCTAL)

    def problems(kind: RecipeType, data_type: TagDataType = types.UNSIGNED_INT_16) -> list[str]:
        word = Tag("Word", data_type)
        obj = Recipe("R", Rect(0, 0, 100, 80), tags=("Word",), numbers=(31,), data_types=(kind,))
        return [*obj.problems(ProjectContents({"Word": word}, None))]

    for data_type in (types.SIGNED_INT_16, types.UNSIGNED_INT_16, types.UNSIGNED_INT_32):
        assert not [kind for kind in whole if problems(kind, data_type)]
        for kind in (RecipeType.BCD, RecipeType.FLOAT, RecipeType.DISCRETE):
            assert "The type does not fit the tag." in problems(kind, data_type)[0]
    assert problems(RecipeType.UNSIGNED, types.BCD_INT_16)


# --------------------------------------------------------- values_from=

COLA = Tag("Cola_Speed", T.SIGNED_INT_16)


def test_a_button_copies_the_value_of_another_tag() -> None:
    obj = recipe({BIT: True, NAME: "Cola"}, values_from={WORD: COLA, "Level": "Cola_Level"})

    assert obj.tags == ("Heat", "Product", "Speed", "Level")
    assert obj.sources == (None, None, RecipeSource.TAG, RecipeSource.TAG)
    assert obj.source_tags == (None, None, "Cola_Speed", "Cola_Level")
    assert (obj.numbers, obj.texts) == ((1,), (None, "Cola"))
    assert obj.press_effect() == {
        "Heat": True,
        "Product": "Cola",
        "Speed": Press.ANY,
        "Level": Press.ANY,
    }
    assert not obj.writes("source_tags[2]")
    assert obj.seen_tags() == set()

    level = replace(REAL, tag_name="Cola_Level")
    tags = {tag.tag_name: tag for tag in (BIT, NAME, WORD, REAL, COLA, level)}
    written = obj.fitted(ProjectContents(tags, {1}))
    assert (written.numbers, written.texts) == ((1,), (None, "Cola"))
    assert written.data_types == (0, 7, 1, 6)
    assert (written.sources, written.source_tags) == (obj.sources, obj.source_tags)


def test_a_button_can_only_copy(tmp_path: Path) -> None:
    obj = recipe(values_from={WORD: COLA})
    assert (obj.tags, obj.numbers, obj.source_tags) == (("Speed",), None, ("Cola_Speed",))
    said = "A press writes the value of Cola_Speed to Speed."
    assert said in to_svg(Screen(1, "Test", (obj,)), PANEL_7IN)
    assert "There is no tag with that name" in found_by_write(tmp_path, obj, WORD)


@pytest.mark.parametrize(
    ("source", "tag"),
    [
        *((kind, kind) for kind in T),
        (T.SIGNED_INT_16, T.SIGNED_INT_32),
        (T.UNSIGNED_INT_16, T.UNSIGNED_INT_32),
        (T.BCD_INT_16, T.BCD_INT_32),
    ],
)
def test_a_tag_can_get_the_value_of_a_tag_of_its_type(
    source: TagDataType, tag: TagDataType
) -> None:
    recipe(values_from={Tag("To", tag, data_count=8): Tag("From", source, data_count=8)})


def test_a_text_can_go_to_a_tag_for_a_longer_one() -> None:
    recipe(values_from={NAME: Tag("Short", T.ASCII_STRING, data_count=6)})
    said = problem(values_from={NAME: Tag("Long", T.ASCII_STRING, data_count=10)})
    assert said.startswith(
        "values_from has 'Long' for 'Product'. It holds 10 characters, and 'Product' holds 8."
    )


@pytest.mark.parametrize(
    ("source", "tag", "reason"),
    [
        (T.SIGNED_INT_32, T.SIGNED_INT_16, "It holds numbers up to 2147483647, and 'To' holds"),
        (T.UNSIGNED_INT_32, T.UNSIGNED_INT_16, "It holds numbers up to 4294967295, and 'To' holds"),
        (T.BCD_INT_32, T.BCD_INT_16, "It holds numbers up to 99999999, and 'To' holds 0 to 9999."),
        (T.UNSIGNED_INT_16, T.SIGNED_INT_16, "It is a tag of the type Unsigned_int_16, and 'To'"),
        (T.BCD_INT_16, T.UNSIGNED_INT_16, "It is a tag of the type BCD_int_16, and 'To' is of"),
        (T.SIGNED_INT_16, T.FLOATING_PT_32, "It is a tag of the type Signed_int_16, and 'To' is"),
        (T.DISCRETE, T.SIGNED_INT_16, "It is a tag of the type Discrete, and 'To' is of the type"),
        (T.ASCII_STRING, T.SIGNED_INT_16, "It is a tag of the type Ascii_String, and 'To' is of"),
    ],
)
def test_a_tag_whose_value_does_not_fit_is_refused(
    source: TagDataType, tag: TagDataType, reason: str
) -> None:
    said = problem(values_from={Tag("To", tag): Tag("From", source)})
    assert said.startswith(f"values_from has 'From' for 'To'. {reason}")


def test_a_micro_copies_no_signed_number_to_a_larger_tag() -> None:
    pair = {Tag("To", T.SIGNED_INT_32): Tag("From", T.SIGNED_INT_16)}
    with pytest.raises(LayoutError, match="a C-more Micro wrote 65531 for -5 then"):
        with panel(PANEL_EA3_4IN), screen(1, "Test", title_bar=False):
            recipe_button("Cola", values_from=pair)


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (
            {},
            "Pass values= with a value for each tag, such as {'Speed': 100}, or values_from= with the",
        ),
        (
            {"values": {}, "values_from": {"A": "B"}},
            "values is {}. Pass a mapping from each tag to its value",
        ),
        (
            {"values": {"A": 1}, "values_from": {}},
            "values_from is {}. Pass a mapping from each tag to the tag that has",
        ),
        (
            {"values_from": ["A"]},
            "values_from is ['A']. Pass a mapping from each tag to the tag that has its value,",
        ),
        ({"values_from": {"A": 5}}, "values_from has 5, which is not a Tag or the name of a tag."),
        ({"values_from": {5: "A"}}, "values_from has 5, which is not a Tag or the name of a tag."),
        ({"values_from": {"A": "A"}}, "values_from has 'A' for 'A'. It is the same tag."),
        (
            {"values_from": {"A": "B", "B": "C"}},
            "values_from has 'B' for 'A'. The button also writes to 'B'.",
        ),
        (
            {"values": {"B": 1}, "values_from": {"A": "B"}},
            "values_from has 'B' for 'A'. The button also writes to 'B'. Nobody has tested which",
        ),
        (
            {"values": {"A": 1}, "values_from": {"A": "B"}},
            "values_from has 'B' for 'A'. values has a value for this tag too. Pass each tag in only one",
        ),
        ({"values_from": {WORD: "B", "Speed": "C"}}, f"values_from has 'C' for 'Speed'. {TWICE}"),
        (
            {
                "values": dict.fromkeys("ABCDEFGHIJ", 1),
                "values_from": {f"T{n}": "Z" for n in range(90)},
            },
            "with 1 to 99 tags in values and values_from together.",
        ),
    ],
)
def test_a_wrong_copy_is_refused(arguments: Any, message: str) -> None:
    assert message in problem(**arguments)


FIXED = " To write a fixed value, use values=."


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (
            {"values_from": {"Speed": 100}},
            f"values_from has 100, which is not a Tag or the name of a tag.{FIXED}",
        ),
        (
            {"values_from": {"Speed": True, "Level": "Cola_Speed"}},
            f"values_from has True, which is not a Tag or the name of a tag.{FIXED}",
        ),
        (
            {"values": {"Heat": True}, "values_from": {"Speed": 100}},
            f"values_from has 100, which is not a Tag or the name of a tag.{FIXED}",
        ),
        ({"values": {"Speed": "Cola_Speed"}}, f"only an Ascii_String tag holds one.{OTHER}"),
        ({"values": {"Speed": COLA}}, OTHER),
    ],
)
def test_a_mix_up_of_the_two_arguments_has_one_error_that_names_the_other(
    arguments: Any, message: str
) -> None:
    # The panel knows the tags, so a row without its tag would get a second error.
    with pytest.raises(LayoutError) as caught:
        with panel(PANEL_7IN, tags=[BIT, WORD, REAL, COLA]), screen(1, "Test", title_bar=False):
            recipe_button("Cola", **arguments)
    (found,) = caught.value.problems
    assert found.endswith(message)


def test_the_two_tags_of_a_copy_need_two_addresses() -> None:
    first, second = (click(name, T.SIGNED_INT_16, "DS1") for name in "PQ")
    said = problem(values_from={first: second})
    assert said.startswith(
        "values_from has 'Q' for 'P'. The button also writes to 'Q', because 'P' has the same"
    )
    to, source = click("P", T.ASCII_STRING, "TXT1", 8), click("Q", T.ASCII_STRING, "TXT8", 8)
    assert "'P' has the same address" in problem(values_from={to: source})
    recipe(values_from={to: replace(source, address="TXT9")})


def test_a_copy_and_a_value_cannot_write_to_one_address() -> None:
    first, second, source = (
        click(name, T.SIGNED_INT_16, address)
        for name, address in (("P", "DS1"), ("Q", "DS1"), ("R", "DS2"))
    )
    said = "values has 'P', and values_from has 'Q'. Both write to DS1 of A. Pass only one of them."
    assert problem({first: 1}, values_from={second: source}) == said


def test_a_button_can_copy_from_a_read_only_tag_and_not_to_one() -> None:
    word, read_only = click("Out", T.DISCRETE, "C1"), click("In", T.DISCRETE, "X001")
    recipe(values_from={word: read_only})
    said = "values_from has 'In'. The address X001 is read-only in C-more. Pass another tag."
    assert problem(values_from={read_only: word}) == said


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"source_tags": ("Cola_Speed",)}, "sources does not say that the button copies from it."),
        ({"sources": (RecipeSource.TAG,), "numbers": None}, "source_tags has no tag."),
        (
            {"sources": (RecipeSource.TAG,), "source_tags": ("Cola_Speed",)},
            "values_from has 'Cola_Speed' for 'Speed'. values has a value for this tag too.",
        ),
        ({"source_tags": (None, "Cola_Speed")}, "source_tags has more values than tags has tags."),
    ],
)
def test_write_ea9_refuses_a_copy_that_is_not_complete(
    tmp_path: Path, fields: Mapping[str, Any], message: str
) -> None:
    obj = replace(Recipe("R", RECT, tags=("Speed",), numbers=(1,)), **fields)
    assert message in found_by_write(tmp_path, obj, WORD, COLA)
