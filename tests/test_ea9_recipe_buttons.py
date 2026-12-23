"""Tests of `Recipe` and `recipe_button`.

The table of settings has labels for only a few settings of a `Recipe`. `FIELDS` has the editor's
names of the others. The data types and the limits are what the dialog of a recipe showed in C-more
9.03. `tests/test_ea9_recipe_live.py` reads that dialog.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9._object import Caption, Label, ProjectContents, Visibility
from pycmore.ea9._records import Property
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import Alignment, Condition, ObjectStyle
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
from pycmore.ea9.kinds.recipe_buttons import Recipe, RecipeType
from pycmore.ea9.objects import Screen
from pycmore.ea9.project import write_ea9
from pycmore.ea9.svg import to_svg
from pycmore.tags import Tag, TagDataType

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


def recipe(values: Any, theme: Theme = PLANT_LIGHT, **arguments: Any) -> Recipe:
    with panel(PANEL_7IN, theme) as hmi, screen(1, "Test", title_bar=False):
        recipe_button("Cola", values=values, **arguments)
    obj = hmi.screens[0].objects[-1]
    assert isinstance(obj, Recipe)
    return obj


def problem(values: Any, **arguments: Any) -> str:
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
        "SOURCESELECTARRAY", "SOURCETAGIDARRAY",
    }  # fmt: skip
    check_settings(Recipe, without)


def test_the_rules_are_those_of_the_same_ids_elsewhere() -> None:
    names = ("ChangeScreen", "PushButton", "NumericEntry")
    rules = {p.id: p.rule for name in names for p in CLASSES[name].SETTINGS}
    own = {p.path for p in Recipe.SETTINGS if rules.get(p.id) != p.rule}
    assert own == {"tags", "numbers", "texts", "data_types", "use_load_tag", "load_tag"}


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
            "object_style": 1,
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
        content=Caption("Cola", colors.text, colors.back, font=PLANT_LIGHT.button_font),
        object_style=ObjectStyle.STYLE_2,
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
    for wrong in (low - 1, high + 1, 1.5):
        assert problem({tag: wrong}) == f"values has {wrong} for 'N'. {said}"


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
        (
            Tag("Input", T.DISCRETE, "X001", "DEV001", 113),
            True,
            "The address X001 is read-only in C-more. Pass another tag.",
        ),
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
    assert said == f"values has {tag.tag_name!r}, a tag of the type {tag.data_type}. {reason}"


@pytest.mark.parametrize("text", ["é", "a\nb", "a\tb"])
def test_a_text_has_only_printable_characters(text: str) -> None:
    assert "Pass only printable ASCII characters." in problem({"Any": text})


@pytest.mark.parametrize("value", [None, float("nan"), float("inf"), 2**60 + 1, (1,), BIT])
def test_another_value_is_refused(value: Any) -> None:
    assert "for 'Any'. Pass True, False, a text, or a finite number" in problem({"Any": value})


@pytest.mark.parametrize("values", [{}, {f"T{n}": n for n in range(100)}, ["Speed"], "Speed"])
def test_values_is_a_mapping_of_1_to_99_tags(values: Any) -> None:
    said = problem(values)
    assert said.startswith("values is ")
    assert said.endswith("Pass a mapping from each tag to its value, with 1 to 99 tags.")


def test_99_values_are_accepted() -> None:
    values = {f"T{n}": n for n in range(99)}
    obj = recipe(values)
    assert (obj.tags, obj.numbers) == (tuple(values), tuple(values.values()))


def test_a_key_that_is_no_tag_is_refused() -> None:
    assert problem({5: 1}) == "values has 5, which is not a Tag or the name of a tag."


def test_a_tag_has_one_value() -> None:
    said = problem({WORD: 1, "Speed": 2})
    assert (
        said == "values has 2 for 'Speed'. The tag has another value too. Pass each tag one time."
    )


def test_settings_cannot_change_the_values() -> None:
    for path, value in {
        "tags": ("A",),
        "numbers": (5,),
        "texts": ("a",),
        "data_types": (1,),
    }.items():
        assert "Use values= instead." in problem({"Speed": 1}, settings={path: value})


@pytest.mark.parametrize(
    ("values", "tag", "message"),
    [
        ({"Speed": 40000}, WORD, "values has 40000 for 'Speed'."),
        ({"Speed": True}, WORD, "The value True is only for a Discrete tag."),
        ({"Product": "123456789"}, NAME, "values has '123456789' for 'Product'."),
        ({"Lost": 1}, WORD, "tags[0] is 'Lost'. There is no tag with that name"),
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
        ({"numbers": None}, "values has None for 'Speed'. Pass a number or a text."),
        ({"numbers": (1, 2)}, "numbers has more values than tags has tags."),
        (
            {"texts": ("1",)},
            "tags[0] is 'Speed', a tag of the type Signed_int_16. The value '1' is",
        ),
    ],
)
def test_write_ea9_refuses_an_object_that_is_not_complete(
    tmp_path: Path, fields: Mapping[str, Any], message: str
) -> None:
    obj = replace(Recipe("R", RECT, tags=("Speed",), numbers=(1,)), **fields)
    assert message in found_by_write(tmp_path, obj, WORD)


@pytest.mark.parametrize("item", [Property(0x2678, 1), Property(0xA57B, ((0, 1),))])
def test_write_ea9_refuses_another_source_of_the_values(tmp_path: Path, item: Property) -> None:
    obj = Recipe("R", RECT, tags=("Speed",), numbers=(1,), extra=(item,))
    assert "C-more would then not write the values" in found_by_write(tmp_path, obj, WORD)


def test_the_preview_says_what_a_press_writes() -> None:
    page = Screen(1, "Test", (recipe({WORD: 100, BIT: True, NAME: "A&B"}),))
    assert "A press writes 100 to Speed, True to Heat, 'A&amp;B' to Product." in to_svg(
        page, PANEL_7IN
    )


@pytest.mark.parametrize("theme", [PLANT_LIGHT, CLASSIC])
def test_a_button_with_a_label_has_room_for_a_finger(theme: Theme) -> None:
    obj = recipe({"Speed": 1}, theme, settings={"label.shown": True, "label.text": "Recipe"})
    assert obj.label == replace(obj.label, shown=True, text="Recipe") != Label()
    assert obj.pressed_box(obj.rect).height >= PANEL_7IN.touch


def test_cmore_micro_has_no_recipe_yet() -> None:
    with pytest.raises(LayoutError, match="pycmore cannot write a Recipe for C-more Micro"):
        with panel(PANEL_EA3_4IN), screen(1, "Test"):
            recipe_button("Cola", values={"Speed": 1})
