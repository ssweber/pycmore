"""Tests of `CallRecipe`, `recipe_table_button` and the recipe sheets of an `.eap9` file.

`FIELDS` has the editor's name of each setting. The marks of the data types, such as ``:S16``, are
those of the help of C-more 9.03, "Edit Recipe Sheets with Excel". `tests/test_ea9_recipe_table_button_live.py`
opens a sheet in C-more.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import objects as ea9_objects
from pycmore.ea9 import project
from pycmore.ea9._container import parse_container
from pycmore.ea9._devices import plan_file
from pycmore.ea9._schema import Alignment
from pycmore.ea9._sheets import SHEETS, format_sheets, parse_sheets
from pycmore.ea9.build import (
    PANEL_7IN,
    PANEL_EA3_4IN,
    PLANT_LIGHT,
    LayoutError,
    Panel,
    Screen,
    recipe_button,
    recipe_table_button,
)
from pycmore.ea9.kinds.recipe_table_buttons import CallRecipe, RecipeAccess, RecipeSheet
from pycmore.ea9.project import _check, write_ea9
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
    ("name", "Other", "Name"),
    ("frame", 25, "Misc/Frame Type"),
    ("locked", True, "Lock"),
    ("description", "About", "Misc/Description"),
    ("sheet", "Drinks", "General/Select Recipe Sheet"),
    ("access", 2, "General/Type"),
    ("title_bar", True, "General/Show Title Bar"),
    ("insert_buttons", True, "General/Show Insert/Delete Row Buttons"),
    ("read_button", True, "General/Show Read PLC Button"),
    ("sheet_rows", 7, "Recipe Sheet/Row Count"),
    ("sheet_columns", 6, "Recipe Sheet/Col Count"),
    ("sheet_color", 105, "Recipe Sheet/Back Color1"),
    ("sheet_color_2", 106, "Recipe Sheet/Back Color2"),
    ("sheet_font", FONT, "Recipe Sheet/Font"),
    ("object_style", 1, "General/Object Style"),
    ("content.text", "Words", "Object Text/Text"),
    ("content.text_color", 101, "Object Text/Text Color"),
    ("content.back_color", 102, "Object Text/Back Color"),
    ("content.back_effect", 16, "Object Text/Back Color effect"),
    ("content.font", FONT, "Object Text/Font"),
    ("content.alignment", Alignment.RIGHT, "Object Text/Alignment"),
    ("content.text_blink", True, "Object Text/Text Blink"),
    ("content.back_blink", True, "Object Text/Back Blink"),
    ("label.shown", True, "Label"),
    ("label.text", "Words", "Label/Text"),
    ("label.text_color", 103, "Label/Text Color"),
    ("label.back_color", 104, "Label/Back Color"),
    ("label.back_effect", 17, "Label/Back Color effect"),
    ("label.font", FONT, "Label/Font"),
    ("label.alignment", 5, "Label/Alignment"),
    ("label.position", 1, "Label/Position"),
    ("visibility.enabled", True, "Visibility Option"),
    ("visibility.tag", "tag1", "Visibility Option/Tag Name"),
    ("visibility.condition", 2, "Visibility Option/Condition"),
    ("visibility.value", 7.5, "Visibility Option/Value"),
    ("password", True, "Password"),
]
# A tag of each data type, the end of its cell in the first row, and its value in two recipes with
# the cells. Each cell has another value.
CELLS: list[tuple[Tag, str, Any, str, Any, str]] = [
    (Tag("Heat", T.DISCRETE), "D", True, "1", False, "0"),
    (Tag("Speed", T.SIGNED_INT_16), "S16", -32768, "-32768", 32767, "32767"),
    (Tag("Count", T.SIGNED_INT_32), "S32", -70000, "-70000", 2147483647, "2147483647"),
    (Tag("Flow", T.UNSIGNED_INT_16), "U16", 65535, "65535", 40000, "40000"),
    (Tag("Total", T.UNSIGNED_INT_32), "U32", 4294967295, "4294967295", 5, "5"),
    (Tag("Code", T.BCD_INT_16), "B16", 9999, "9999", 6, "6"),
    (Tag("Batch", T.BCD_INT_32), "B32", 99999999, "99999999", 7, "7"),
    (Tag("Temp", T.FLOATING_PT_32), "F32.2", 82.5, "82.5", -0.25, "-0.25"),
    (Tag("Small", T.FLOATING_PT_32), "F32.6", 0.000001, "0.000001", 8, "8"),
    (Tag("Whole", T.FLOATING_PT_32), "F32.1", 1e10, "10000000000", 9.0, "9"),
    (Tag("Product", T.ASCII_STRING, data_count=8), "A", "Cola ", "'Cola ", "12", "'12"),
    (Tag('A:B "C"', T.ASCII_STRING, data_count=8), "A", "!Speed", "'!Speed", "a,b'\"", "'a,b'\""),
]
TAGS = [tag for tag, *_ in CELLS]
RECIPES = {
    "Cola": {tag: first for tag, _, first, _, _, _ in CELLS},
    # The order of the tags does not count.
    "12 Water, big": {tag.tag_name: second for tag, _, _, _, second, _ in reversed(CELLS)},
}
DRINKS = {
    "Cola": {"Speed": 100, "Heat": True, "Temp": 82.5},
    "Water": {"Speed": 140, "Heat": False, "Temp": 4.0},
}


def add(
    recipes: Any = DRINKS, tags: Any = None, sheet: Any = "Drinks", **arguments: Any
) -> ea9_objects.Screen:
    with Panel(PANEL_7IN, tags=tags) as hmi, Screen(1, "Test", title_bar=False):
        recipe_table_button("Recipes", sheet=sheet, recipes=recipes, **arguments)
    return hmi.screens[0]


def button(recipes: Any = DRINKS, **arguments: Any) -> CallRecipe:
    obj = add(recipes, **arguments).objects[-1]
    assert isinstance(obj, CallRecipe)
    return obj


def problems(recipes: Any = DRINKS, **arguments: Any) -> list[str]:
    """Return the problems of the call, each without the call and its line."""
    with pytest.raises(LayoutError) as caught:
        add(recipes, **arguments)
    found = []
    for text in caught.value.problems:
        call, _, said = text.partition(f"{Path(__file__).name}:")
        assert 'recipe_table_button "Recipes"' in call
        found.append(said.partition(": ")[2])
    return found


def problem(recipes: Any = DRINKS, **arguments: Any) -> str:
    (found,) = problems(recipes, **arguments)
    return found


def test_every_field_has_a_row() -> None:
    check_fields_are_complete(CallRecipe, FIELDS)


@pytest.mark.parametrize(("path", "value", "label"), FIELDS)
def test_a_field_writes_the_property_of_its_name(path: str, value: Any, label: str) -> None:
    check_field(CallRecipe, path, value, label)


def test_the_settings_agree_with_the_table() -> None:
    without = {
        "DISPLAYFRAME", "HIDE", "INTERLOCK", "INTERLOCKCONDITION", "INTERLOCKTAGID",
        "INTERLOCKVALUE", "PASSWORDMASTER", "PASSWORDGROUP", "NAME_EDIT",
    }  # fmt: skip
    check_settings(CallRecipe, without)


def test_an_object_reads_back_as_it_was_written() -> None:
    check_round_trip(CallRecipe, FIELDS)


def test_each_cell_of_the_sheet_has_the_value_of_its_tag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Without the tags in the database, the test needs no Windows. The live test has them.
    monkeypatch.setattr(project, "_system_tags", dict)
    monkeypatch.setattr(project, "_add_tags", lambda section, *_: section)
    path = tmp_path / "line.eap9"
    write_ea9(path, [add(RECIPES, TAGS, settings={"sheet_columns": len(TAGS)})], TAGS)

    sheets = parse_sheets(parse_container(path.read_bytes()).sections[SHEETS] or b"")
    head = [f"!{tag.tag_name}:{mark}" for tag, mark, *_ in CELLS]
    assert sheets == {
        "Drinks": "\t".join(["", *head])
        + "\r\n"
        + "\t".join(["'Cola", *(cell for _, _, _, cell, _, _ in CELLS)])
        + "\r\n"
        + "\t".join(["'12 Water, big", *(cell for *_, cell in CELLS)])
        + "\r\n"
    }


def test_the_section_holds_each_sheet() -> None:
    """The layout is that of the sheets in the samples of the EA9 editor."""
    section = (
        b"\x02\x00"
        b"\x0bA\0.\0c\0s\0v\0\0\x06\0\0\0\xff\xfe\t\0x\0"
        b"\x0dB\0\xe9\0.\0c\0s\0v\0\0\x04\0\0\0\xff\xfey\0"
    )
    sheets = {"A": "\tx", "B\xe9": "y"}
    assert format_sheets(sheets) == section
    assert parse_sheets(section) == sheets
    assert parse_sheets(b"\0\0") == {}
    for wrong in (section[:-1], section + b"\0", section[:10]):
        with pytest.raises(ValueError):
            parse_sheets(wrong)


def test_the_operator_loads_a_recipe_unless_the_call_allows_more() -> None:
    assert button().access == RecipeAccess.LOAD
    assert button(edit=True).access == RecipeAccess.EDIT
    assert button(settings={"access": RecipeAccess.LOOK}).access == RecipeAccess.LOOK
    assert "edit" in problem(edit=True, settings={"access": RecipeAccess.LOOK})
    assert problem(edit=1) == "edit is 1. Pass True or False."


def test_the_table_opens_with_the_columns_and_rows_of_the_sheet() -> None:
    obj = button()
    assert (obj.sheet_rows, obj.sheet_columns) == (2, 3)
    obj = button(settings={"sheet_rows": 20, "sheet_columns": 8})
    assert (obj.sheet_rows, obj.sheet_columns) == (20, 8)
    obj = button(recipes=table(14, 8))
    assert (obj.sheet_rows, obj.sheet_columns) == (10, 5)


def table(recipes: int, tags: int) -> dict[str, dict[str, int]]:
    return {f"R{n}": {f"T{i}": i for i in range(tags)} for n in range(recipes)}


@pytest.mark.parametrize(
    ("recipes", "tags", "settings", "shown"),
    [
        (10, 5, {}, (10, 5)),
        (14, 5, {"sheet_rows": 14}, (14, 5)),
        (10, 20, {"sheet_columns": 20}, (10, 20)),
        (10, 2, {"sheet_rows": None, "sheet_columns": None}, (None, None)),
    ],
)
def test_a_table_that_shows_everything_has_no_warning(
    recipes: int, tags: int, settings: dict[str, Any], shown: tuple[int | None, int | None]
) -> None:
    found: list[CallRecipe] = []
    assert report(lambda: found.append(button(table(recipes, tags), settings=settings))) == ((), ())
    assert (found[0].sheet_rows, found[0].sheet_columns) == shown


@pytest.mark.parametrize(
    ("recipes", "tags", "settings", "seen", "advice"),
    [
        (14, 1, {}, "10 of 14 recipes", 'Pass settings={"sheet_rows": 14}.'),
        (20, 1, {"sheet_rows": 19}, "19 of 20 recipes", 'Pass settings={"sheet_rows": 20}.'),
        (11, 1, {"sheet_rows": None}, "10 of 11 recipes", 'Pass settings={"sheet_rows": 11}.'),
        (21, 1, {"sheet_rows": 20}, "20 of 21 recipes", "Split the recipes over several sheets."),
        (40, 1, {}, "10 of 40 recipes", "Split the recipes over several sheets."),
        (1, 6, {}, "5 of 6 tags", 'Pass settings={"sheet_columns": 6}.'),
        (1, 3, {"sheet_columns": None}, "2 of 3 tags", 'Pass settings={"sheet_columns": 3}.'),
        (1, 21, {}, "5 of 21 tags", "which can write 99 tags."),
    ],
)
def test_a_recipe_or_a_tag_that_is_out_of_view_is_a_warning(
    recipes: int, tags: int, settings: dict[str, Any], seen: str, advice: str
) -> None:
    errors, (said,) = report(lambda: button(table(recipes, tags), settings=settings))
    assert errors == ()
    assert 'recipe_table_button "Recipes"' in said
    assert f"shows {seen}. The operator must drag the table to see the others. " in said
    assert said.endswith(advice)
    assert ("It can show at most 20." in said) == (max(recipes, tags) > 20)


def test_recipes_and_tags_out_of_view_are_two_warnings() -> None:
    _, said = report(lambda: button(table(11, 6)))
    assert len(said) == 2


WORDS = {
    "Speed": Tag("Speed", T.SIGNED_INT_16),
    "Heat": Tag("Heat", T.DISCRETE),
    "Temp": Tag("Temp", T.FLOATING_PT_32),
    "Name": Tag("Name", T.ASCII_STRING, data_count=4),
}


@pytest.mark.parametrize(
    ("tag", "value"),
    [
        ("Speed", 40000),
        ("Speed", 1.5),
        ("Heat", 2),
        ("Temp", 0.1234567891),
        ("Temp", 1e30),
        ("Temp", float("nan")),
        ("Name", "12345"),
        ("Name", ""),
        ("Name", "\xe9"),
        ("Name", "a\tb"),
        ("Name", None),
        ("Speed", "100"),
        ("Speed", True),
        ("Name", 5),
    ],
)
def test_a_value_has_the_rules_of_a_recipe_button(tag: str, value: Any) -> None:
    """The reason is that of `recipe_button`, and the text names the recipe too."""
    with pytest.raises(LayoutError) as caught:
        with Panel(PANEL_7IN, tags=WORDS.values()), Screen(1, "Test"):
            recipe_button("Cola", values={tag: value})
    (expected,) = caught.value.problems
    good = {"Speed": 1, "Heat": True, "Temp": 1.5, "Name": "A"}[tag]

    said = problem({"Water": {tag: good}, "Cola": {tag: value}}, tags=WORDS.values())

    assert "'Cola'" in said and f"{tag!r}" in said
    # The table button has no `values_from=`, so its text does not name it.
    hint = " To write the value of another tag, use values_from=."
    reason = expected.rpartition("values has ")[2].partition(". ")[2].removesuffix(hint)
    assert reason and reason in said


def test_a_number_beyond_the_limit_of_a_sheet_is_refused() -> None:
    said = problem({"Cola": {"Temp": -1.1e10}}, tags=WORDS.values())
    assert said == (
        "recipes has -11000000000.0 for 'Temp' in 'Cola'. "
        "C-more allows at most 10000000000 in a recipe sheet."
    )


def test_each_recipe_has_the_same_tags() -> None:
    recipes = {"Cola": {"Speed": 1, "Heat": True}, "Water": {"Speed": 2, "Temp": 4.0}}
    assert problems(recipes) == [
        "recipes has 'Heat' in 'Cola' and not in 'Water'. Each recipe needs the same tags.",
        "recipes has 'Temp' in 'Water' and not in 'Cola'. Each recipe needs the same tags.",
    ]


@pytest.mark.parametrize(
    "recipes",
    [None, {}, "Cola", ["Cola"], {f"R{n}": {"Speed": n} for n in range(1001)}],
)
def test_recipes_is_a_mapping_of_1_to_1000_recipes(recipes: Any) -> None:
    assert "Pass a mapping from the name of each recipe to its values, 1 to 1000" in problem(
        recipes
    )


@pytest.mark.parametrize("values", [None, {}, 5, {f"T{n}": n for n in range(256)}])
def test_a_recipe_has_1_to_255_tags(values: Any) -> None:
    said = problem({"Cola": values})
    assert "for 'Cola'. Pass a mapping from each tag to its value, with 1 to 255 tags." in said


@pytest.mark.parametrize("name", ["", " ", "Gr\xf6\xdfe", "\u6c34", "a\tb", "a\nb", 5, None])
def test_the_name_of_a_recipe_is_printable_ascii(name: Any) -> None:
    assert "C-more accepts no others." in problem({name: {"Speed": 1}})


def test_a_tag_is_a_name_or_a_tag_and_is_there_once() -> None:
    assert "is not a Tag" in problem({"Cola": {5: 1}})
    assert "The tag is there twice." in problem({"Cola": {"Speed": 1, WORDS["Speed"]: 2}})


def test_two_tags_cannot_have_the_same_address() -> None:
    def click(name: str) -> Tag:
        return Tag(name, T.SIGNED_INT_16, "DS1", device=Device("click serial", "CLICK"))

    said = problem(
        {"Cola": {"A": 1, "B": 2}, "Water": {"A": 1, "B": 2}}, tags=[click("A"), click("B")]
    )
    assert "recipes has 'A' and 'B', which both write to DS1 of CLICK." in said


def test_a_tag_that_the_panel_lacks_is_named_at_the_call() -> None:
    said = problem({"Cola": {"Sped": 1}, "Water": {"Sped": 2}}, tags=WORDS.values())
    assert said.startswith("recipes has 'Sped'. There is no tag with that name")


@pytest.mark.parametrize(
    "name",
    [
        "",
        " Drinks",
        "Drinks ",
        "a/b",
        "a\\b",
        "a.b",
        'a"b',
        "a|b",
        "a:b",
        "a?",
        "CON",
        "lpt1",
        "a\nb",
    ],
)
def test_the_name_of_a_sheet_is_the_name_of_a_file(name: str) -> None:
    assert "Pass a name that Windows allows for a file" in problems(sheet=name)[0]


@pytest.mark.parametrize("name", [None, 5, "x" * 41])
def test_the_name_of_a_sheet_is_a_text(name: Any) -> None:
    assert problems(sheet=name)[0].startswith("sheet is ")


def _said(*objects: CallRecipe) -> str:
    tags = {tag.tag_name: tag for tag in WORDS.values()}
    pages = [ea9_objects.Screen(n, f"Page {n}", (obj,)) for n, obj in enumerate(objects, 1)]
    try:
        _check(tuple(pages), plan_file(tags, {}), {})
    except ValueError as error:
        return str(error)
    return ""


def test_two_lists_can_show_the_same_sheet() -> None:
    assert _said(button(), button(edit=True)) == ""


OTHER = {"Cola": {"Speed": 101, "Heat": True, "Temp": 82.5}}
REORDERED = {name: dict(reversed(values.items())) for name, values in DRINKS.items()}


@pytest.mark.parametrize(
    ("recipes", "name", "advice"),
    [
        (OTHER, "Drinks", "Pass the same recipes in the same order, or another name."),
        (REORDERED, "Drinks", "Pass the same recipes in the same order, or another name."),
        (DRINKS, "DRINKS", "The names differ only in upper and lower case, and Windows treats"),
        (OTHER, "DRINKS", "The names differ only in upper and lower case, and Windows treats"),
    ],
)
def test_two_sheets_with_one_name_must_be_equal(recipes: Any, name: str, advice: str) -> None:
    said = _said(button(), button(recipes, sheet=name))
    assert said.startswith("Screen 2 'Page 2'")
    assert f"the sheet {name!r} is not the same as the sheet 'Drinks' of Screen 1 'Page 1'" in said
    assert advice in said


def test_a_project_has_at_most_99_sheets() -> None:
    lists = [button(sheet=f"S{n}") for n in range(100)]
    assert _said(*lists[:99]) == ""
    assert "There are 100 recipe sheets. A project holds at most 99." in _said(*lists)


def test_write_ea9_refuses_a_list_without_recipes() -> None:
    fields: dict[str, Any] = {"sheet": "Drinks", "content": button().content}
    assert "recipes is None. Pass the recipes of the sheet." in _said(
        CallRecipe("R", RECT, **fields)
    )
    assert "sheet is None." in _said(replace(button(), sheet=None))


NAMES = "Pass a name of printable ASCII characters. C-more accepts no others."
SAME = "Each recipe needs the same tags."


@pytest.mark.parametrize(
    ("tags", "recipes", "expected"),
    [
        (("Speed",), {"Cola": (40000,)}, "recipes has 40000 for 'Speed' in 'Cola'."),
        (("Temp",), {"Cola": (float("nan"),)}, "recipes has nan for 'Temp' in 'Cola'."),
        (("Temp",), {"Cola": (1.1e10,)}, "C-more allows at most 10000000000 in a recipe sheet."),
        (("Speed",), {"A\tB": (1,)}, f"recipes has the recipe 'A\\tB'. {NAMES}"),
        (("Speed",), {"\u6c34": (1,)}, f"recipes has the recipe '\u6c34'. {NAMES}"),
        (("Speed",), {" ": (1,)}, f"recipes has the recipe ' '. {NAMES}"),
        (
            ("Speed", "Speed"),
            {"Cola": (1, 2)},
            "recipes has 'Speed'. The tag is there twice. Pass each tag one time.",
        ),
        (("Speed", "Temp"), {"Cola": (1,)}, f"recipes has 1 values for 2 tags in 'Cola'. {SAME}"),
        (("Speed",), {"Cola": (1, 2)}, f"recipes has 2 values for 1 tags in 'Cola'. {SAME}"),
        (("Speed",), {}, "recipes has 0 recipes and 1 tags. Pass 1 to 1000 recipes"),
        ((), {"Cola": ()}, "recipes has 1 recipes and 0 tags. Pass 1 to 1000 recipes"),
        (("Speed",), {f"R{n}": (n,) for n in range(1001)}, "recipes has 1001 recipes"),
        (("Lost",), {"Cola": (1,)}, "recipes has 'Lost'. There is no tag with that name"),
    ],
)
def test_an_object_that_was_built_by_hand_has_the_same_rules(
    tags: tuple[str, ...], recipes: dict[str, tuple[Any, ...]], expected: str
) -> None:
    said = _said(replace(button(), recipes=RecipeSheet(tags, tuple(recipes.items()))))
    assert expected in said
    assert len(said.splitlines()) == 1


def test_a_sheet_that_was_built_by_hand_has_each_recipe_one_time() -> None:
    sheet = RecipeSheet(("Speed",), (("Cola", (1,)), ("Cola", (2,))))
    said = _said(replace(button(), recipes=sheet))
    assert said.endswith("recipes has the recipe 'Cola' twice. Give each recipe its own name.")


@pytest.mark.parametrize("setting", ["insert_buttons", "read_button"])
def test_a_button_of_the_editor_needs_edit(setting: str) -> None:
    assert "an operator cannot edit the recipes" in problem(settings={setting: True})
    assert getattr(button(edit=True, settings={setting: True}), setting) is True


def test_the_button_has_the_look_of_the_theme() -> None:
    obj = button()
    assert obj.frame == PLANT_LIGHT.frame
    assert (obj.content.text, obj.content.text_color) == ("Recipes", PLANT_LIGHT.secondary.text)


def test_cmore_micro_has_no_recipe_table_button() -> None:
    with pytest.raises(LayoutError) as caught:
        with Panel(PANEL_EA3_4IN), Screen(1, "Test"):
            recipe_table_button("Recipes", sheet="Drinks", recipes=DRINKS)
    (said,) = caught.value.problems
    assert (
        "pycmore cannot write a CallRecipe for C-more Micro. Use a recipe_button for each recipe"
        in said
    )


def test_a_screen_of_other_objects_adds_no_sheet(tmp_path: Path) -> None:
    path = tmp_path / "line.eap9"
    write_ea9(path, [ea9_objects.Screen(1, "One")], [])
    assert parse_container(path.read_bytes()).sections[SHEETS] == b"\0\0"


def test_the_recipes_can_change_after_the_call() -> None:
    recipes: dict[str, dict[str, Any]] = {"Cola": {"Speed": 1}}
    obj = button(recipes)
    recipes["Cola"]["Speed"] = 2
    assert obj.recipes == RecipeSheet(("Speed",), (("Cola", (1,)),))
    assert isinstance(recipes, Mapping)
