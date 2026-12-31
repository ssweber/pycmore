"""The button that opens a table of recipes on the panel."""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from dataclasses import KW_ONLY, dataclass, field, replace
from decimal import Decimal
from enum import IntEnum
from typing import TYPE_CHECKING, Any, ClassVar, Literal, Unpack

from ...tags import Tag, TagDataType
from .. import _blocks
from .._calls import Call, Common, _cut, adds
from .._draw import Face, text_lines
from .._fonts import Font
from .._object import Caption, Label, ProjectContents, StyledObject, colored
from .._schema import (
    COLOR,
    END,
    FLAG,
    FONT,
    FRAME_TYPE,
    LABEL,
    NAME,
    NO_INTERLOCK,
    PASSWORD,
    STYLE,
    VISIBILITY,
    Int,
    ObjectStyle,
    Prop,
    TagTypes,
    Text,
    choice,
    content_rows,
    rows,
)
from .._sizes import BUTTON, LABELED_BUTTON, SMALL_BUTTON
from .._values import plain, shown
from .._warned import NAME as OBJECT
from .._warned import Flaw
from .numbers import _FLOAT_LIMIT
from .recipe_buttons import (
    TWICE,
    plain_problem,
    types_for,
    value_problem,
)

if TYPE_CHECKING:
    from .._settings import RecipeTableButtonSettings
    from ..themes import Theme

__all__ = ["CallRecipe", "RecipeAccess", "RecipeSheet", "recipe_table_button"]

# The help of C-more 9.03 gives these limits. The first of its 256 columns has the names.
_MOST_RECIPES, _MOST_TAGS = 1000, 255
# C-more makes a file with the name of the sheet. Its message OBJ-091 lists the characters.
_SHEET_NAME = re.compile(r'[^\\/:*?<>|."\x00-\x1f]+')
_DEVICE = re.compile(r"CON|PRN|AUX|NUL|(COM|LPT)[0-9]", re.IGNORECASE)
_SHEET_NAMES = (
    "Pass a name that Windows allows for a file, without a period, and without a space at the start "
    "or end."
)
_RECIPE_NAME = re.compile(" *[!-~][ -~]*")
_RECIPE_NAMES = "Pass a name of printable ASCII characters. C-more accepts no others."
_SAME = "Each recipe needs the same tags."
_NUMBER = re.compile(r"-?[0-9]+(\.[0-9]+)?")
# The most rows and columns that the panel shows when the table opens.
_MOST_SHOWN = 20
# The end of a tag in the first row of a sheet, from the help of C-more 9.03.
_MARKS: dict[str, str] = {
    TagDataType.DISCRETE: "D",
    TagDataType.SIGNED_INT_16: "S16",
    TagDataType.SIGNED_INT_32: "S32",
    TagDataType.UNSIGNED_INT_16: "U16",
    TagDataType.UNSIGNED_INT_32: "U32",
    TagDataType.BCD_INT_16: "B16",
    TagDataType.BCD_INT_32: "B32",
    TagDataType.FLOATING_PT_32: "F32",
    TagDataType.ASCII_STRING: "A",
}


class RecipeAccess(IntEnum):
    """See the recipes (`"look"`), or also write one to its tags (`"load"`). For `"edit"`, pass `edit=True`."""

    EDIT = 0
    LOOK = 1
    LOAD = 2


@dataclass(frozen=True)
class RecipeSheet:
    """The recipes of a sheet: its tags, and the name of each recipe with a value for each tag."""

    tags: tuple[str, ...]
    recipes: tuple[tuple[str, tuple[bool | float | str, ...]], ...]

    def problems(self) -> Iterator[str]:
        """Yield what is wrong with the names and the lengths."""
        recipes, tags = len(self.recipes), len(self.tags)
        if not (1 <= recipes <= _MOST_RECIPES and 1 <= tags <= _MOST_TAGS):
            most = f"Pass 1 to {_MOST_RECIPES} recipes and 1 to {_MOST_TAGS} tags."
            yield f"recipes has {recipes} recipes and {tags} tags. {most}"
        for name in sorted({name for name in self.tags if self.tags.count(name) > 1}):
            yield f"recipes has {name!r}. {TWICE}"
        names = [recipe for recipe, _ in self.recipes]
        for n, (recipe, values) in enumerate(self.recipes):
            if not _RECIPE_NAME.fullmatch(recipe):
                yield f"recipes has the recipe {_cut(recipe)}. {_RECIPE_NAMES}"
            if recipe in names[:n]:
                yield f"recipes has the recipe {_cut(recipe)} twice. Give each recipe its own name."
            if len(values) != tags:
                yield f"recipes has {len(values)} values for {tags} tags in {_cut(recipe)}. {_SAME}"

    def text(self, tags: Mapping[str, Tag]) -> str:
        """Return the sheet as C-more keeps it. *tags* has the tags of the project."""
        rows = [(f"'{name}", *map(_cell, values)) for name, values in self.recipes]
        head = [""]  # This cell can name a tag that gets the name of the recipe.
        for n, name in enumerate(self.tags, 1):
            mark = _MARKS[tags[name].data_type]
            if mark == "F32":
                # Without a number of decimals, C-more shows 82.5 as 82.
                mark += f".{max(1, *(len(row[n].partition('.')[2]) for row in rows))}"
            head.append(f"!{name}:{mark}")
        return "".join("\t".join(row) + "\r\n" for row in (head, *rows))

    @classmethod
    def read(cls, text: str) -> RecipeSheet:
        """Return the recipes of *text*, the reverse of `text`.

        Raises:
            ValueError: *text* has something that `text` cannot write.
        """
        head, *rows = (line.split("\t") for line in text.removesuffix("\r\n").split("\r\n"))
        if head[0]:
            raise ValueError(
                f"Its first cell is {shown(head[0])}, and pycmore writes no text there."
            )
        tags, bits = [], []
        for cell in head[1:]:
            name, _, mark = cell.removeprefix("!").rpartition(":")
            if not cell.startswith("!") or not name:
                raise ValueError(f"Its first row has {shown(cell)}, which names no tag.")
            tags.append(name)
            bits.append(mark == _MARKS[TagDataType.DISCRETE])
        recipes = []
        for name, *cells in rows:
            if len(cells) != len(tags):
                raise ValueError(
                    f"The recipe {shown(name)} has {len(cells)} values for {len(tags)} tags."
                )
            values = tuple(_value(cell, bit) for cell, bit in zip(cells, bits, strict=True))
            recipes.append((name.removeprefix("'"), values))
        return cls(tuple(tags), tuple(recipes))


def _cell(value: bool | float | str) -> str:
    """Return *value* as a cell of a sheet has it. A number has no exponent, and a bit is 0 or 1."""
    if isinstance(value, str):
        return f"'{value}"
    return str(int(value)) if value == int(value) else f"{Decimal(repr(value)):f}"


def _value(cell: str, bit: bool) -> bool | float | str:
    """Return the value in *cell*, the reverse of `_cell`. *bit* says that it is for a Discrete tag."""
    if cell.startswith("'"):
        return cell[1:]
    if not _NUMBER.fullmatch(cell):
        raise ValueError(f"It has {shown(cell)}, which is not a number.")
    if bit and cell in ("0", "1"):
        return cell == "1"
    return float(cell) if "." in cell else int(cell)


@dataclass(frozen=True)
class CallRecipe(StyledObject):
    """A button that opens the recipe sheet `sheet`, a table with a recipe in each row.

    `recipes` has the contents of the sheet, and `write_ea9` writes them into the project. It refuses
    an object without them, and two sheets that differ and have the same name.

    `access` says what an operator can do with the table. Without it, C-more only shows the table.

    `write_ea9` refuses every `password`, because pycmore cannot set the password group of an object yet. It also
    refuses an interlock in `extra`, because C-more drops it.
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *rows(
            ("sheet", 0x6679, Text(40)),
            ("access", 0x26C8, choice(RecipeAccess)),
            ("title_bar", 0x173B, FLAG),
            ("insert_buttons", 0x180A, FLAG),
            ("read_button", 0x180B, FLAG),
            ("sheet_rows", 0x3763, Int(1, _MOST_SHOWN)),
            ("sheet_columns", 0x3764, Int(1, _MOST_SHOWN)),
            ("sheet_color", 0x3122, COLOR),
            ("sheet_color_2", 0x3123, COLOR),
            ("sheet_font", 0x3136, FONT),
        ),
        *STYLE,
        *content_rows(40),
        *LABEL,
        *VISIBILITY,
        *PASSWORD,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = ("secondary",)
    PRESSABLE: ClassVar[bool] = True
    REFUSED_EXTRA: ClassVar[Mapping[int, str]] = NO_INTERLOCK
    ARGUMENTS: ClassVar[Mapping[str, str]] = {"recipes": "recipes"}
    # What the table shows, PASSWORDMASTER and PASSWORDGROUP.
    NO_LOOK: ClassVar[frozenset[str | int]] = frozenset(
        {
            *("sheet", "access", "title_bar", "insert_buttons", "read_button"),
            *("sheet_rows", "sheet_columns", "sheet_color", "sheet_color_2", "sheet_font"),
            *(0x141C, 0x241D),
        }
    )
    PLACEHOLDERS: ClassVar[frozenset[str]] = frozenset({"CALL RECIPE"})
    MICRO_ADVICE: ClassVar[str] = "Use a recipe_button for each recipe."

    _: KW_ONLY
    sheet: str | None = None
    # Another part of the project has it, and not the object.
    recipes: RecipeSheet | None = field(default=None, compare=False, repr=False)
    access: RecipeAccess | None = None
    title_bar: bool = False
    insert_buttons: bool = False
    read_button: bool = False
    sheet_rows: int | None = None
    sheet_columns: int | None = None
    sheet_color: int | None = None
    sheet_color_2: int | None = None
    sheet_font: Font | None = None
    object_style: ObjectStyle | None = None
    content: Caption = field(default_factory=Caption)
    label: Label = field(default_factory=Label)
    password: bool = False

    def used_tags(self) -> Iterator[tuple[str, str, TagTypes]]:
        yield from super().used_tags()
        for n, name in enumerate(self.recipes.tags if self.recipes else ()):
            # The first recipe of each kind of value is enough for the message.
            kinds: dict[frozenset[TagDataType], TagTypes] = {}
            for recipe, values in self.recipes.recipes if self.recipes else ():
                if n >= len(values):
                    continue  # `RecipeSheet.problems` reports it.
                types = types_for(values[n])
                choose = f"In the recipe {recipe!r}: {types.choose}"
                kinds.setdefault(types.types, replace(types, choose=choose))
            for types in kinds.values():
                yield "recipes", name, types

    def writes(self, path: str) -> bool:
        if path == "recipes":
            return self.access in (RecipeAccess.LOAD, RecipeAccess.EDIT)
        return super().writes(path)

    def tag_numbers(self) -> Iterator[tuple[str, tuple[str, ...], tuple[float, ...]]]:
        # `recipes` has no setting in the object, so `IN_TAG` cannot name it.
        for recipe, values in self.recipes.recipes if self.recipes else ():
            for name, value in zip(self.recipes.tags if self.recipes else (), values, strict=False):
                if not isinstance(value, str):
                    yield name, (f"recipes[{str(recipe)!r}]",), (value,)

    def problems(self, project: ProjectContents) -> Iterator[str]:
        name = self.sheet or ""
        if name != name.strip() or not _SHEET_NAME.fullmatch(name) or _DEVICE.fullmatch(name):
            yield f"sheet is {shown(self.sheet)}. {_SHEET_NAMES}"
        if self.recipes is None:
            yield "recipes is None. Pass the recipes of the sheet."
            return
        yield from self.recipes.problems()
        tags = [project.tags.get(name) for name in self.recipes.tags]
        for recipe, values in self.recipes.recipes:
            for name, tag, value in zip(self.recipes.tags, tags, values, strict=False):
                # `tag_problems` reports a tag of another type.
                fits = tag is not None and tag.data_type in types_for(value).types
                reason = plain_problem(value, name) or value_problem(value, tag if fits else None)
                if reason is None and not isinstance(value, str) and abs(value) > _FLOAT_LIMIT:
                    reason = f"C-more allows at most {_FLOAT_LIMIT:.0f} in a recipe sheet."
                if reason:
                    yield f"recipes has {_cut(value)} for {name!r} in {recipe!r}. {reason}"

    def ignored(self) -> dict[str, str]:
        reason = "an operator cannot edit the recipes. To allow it, pass edit=True."
        paths = () if self.access == RecipeAccess.EDIT else ("insert_buttons", "read_button")
        return dict.fromkeys(paths, reason)

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        colors = colored("content", theme.colors(role), theme.button_font)
        return {"frame": theme.frame, **colors}

    def face(self, state: str) -> Face:
        content = self.content
        return Face(text_lines(content.text, content.font), content, content.alignment)


def _sheet(call: Call, recipes: object) -> RecipeSheet | None:
    """Return the sheet of *recipes*, an argument of *call*, or None after a problem."""
    if not isinstance(recipes, Mapping) or not 1 <= len(recipes) <= _MOST_RECIPES:
        reason = f"Pass a mapping from the name of each recipe to its values, 1 to {_MOST_RECIPES}."
        call.wrong("recipes", recipes, reason)
        return None
    before = len(call.problems)
    rows: dict[str, dict[str, Any]] = {}
    for recipe, values in recipes.items():
        if not isinstance(recipe, str) or not _RECIPE_NAME.fullmatch(recipe):
            call.problems.append(f"recipes has the recipe {_cut(recipe)}. {_RECIPE_NAMES}")
        elif not isinstance(values, Mapping) or not 1 <= len(values) <= _MOST_TAGS:
            reason = f"Pass a mapping from each tag to its value, with 1 to {_MOST_TAGS} tags."
            call.problems.append(f"recipes has {_cut(values)} for {recipe!r}. {reason}")
        else:
            row = rows[recipe] = {}
            for tag, value in values.items():
                value = plain(value)
                name = call._name_of(tag)
                reason = plain_problem(value, tag)
                if not name:
                    reason = "The key is not a Tag or the name of a tag."
                elif name in row:
                    reason = TWICE
                if reason:
                    where = f"{shown(tag)} in {recipe!r}"
                    call.problems.append(f"recipes has {_cut(value)} for {where}. {reason}")
                row[name or ""] = value
    if len(call.problems) > before:
        return None
    first, tags = next(iter(rows.items()))
    for recipe, row in rows.items():
        for name in [
            *(tag for tag in tags if tag not in row),
            *(tag for tag in row if tag not in tags),
        ]:
            has, lacks = (recipe, first) if name in row else (first, recipe)
            call.problems.append(f"recipes has {name!r} in {has!r} and not in {lacks!r}. {_SAME}")
    if len(call.problems) > before:
        return None
    # The caller may give the tags of each recipe in another order.
    found = tuple((recipe, tuple(row[tag] for tag in tags)) for recipe, row in rows.items())
    return RecipeSheet(tuple(tags), found)


def _check_shown(call: Call, held: RecipeSheet) -> None:
    """Set how many rows and columns the table shows, and warn if that leaves some of *held* out."""
    # C-more shows 10 rows and only 2 columns if the project does not say how many.
    for path, what, count, most, own in (
        ("sheet_rows", "recipes", len(held.recipes), 10, 10),
        ("sheet_columns", "tags", len(held.tags), 5, 2),
    ):
        call.default(path, min(count, most))
        seen = call.setting(path, min(count, most)) or own
        if isinstance(seen, int) and seen < count:
            advice = f'Pass settings={{"{path}": {count}}}.'
            if count > _MOST_SHOWN:
                advice = f"It can show at most {_MOST_SHOWN}. " + (
                    "Split the recipes over several sheets."
                    if what == "recipes"
                    else "Use a recipe_button for each recipe, which can write 99 tags."
                )
            drag = "The operator must drag the table to see the others."
            if _blocks.open_size().ea9:
                drag = "The operator sees the others only with the page buttons in the menu of the table."
            text = f"shows {seen} of {count} {what}. {drag} {advice}"
            short = f"{OBJECT} shows {seen} of {count} {what}. {advice.removesuffix('.')}"
            call.warnings.append(Flaw(text, kind="text", short=short, advice=(drag,)))


@adds(CallRecipe, size=BUTTON, small=SMALL_BUTTON, labeled=LABELED_BUTTON, prefix="RL")
def recipe_table_button(
    text: str,
    *,
    sheet: str,
    recipes: Mapping[str, Mapping[Any, float | Decimal | bool | str]],
    edit: bool = False,
    label: str | None = None,
    look: Literal["rectangle", "round"] | None = None,
    **common: Unpack[Common[RecipeTableButtonSettings]],
) -> None:
    """Add a push button that opens a table of recipes, from which the operator loads one.

    *recipes* maps the name of each recipe to its values, such as
    ``{"Cola": {"Speed": 100, "Heat": True}, "Water": {"Speed": 140, "Heat": False}}``. Each recipe
    needs the same tags. The rules for a value are those of `recipe_button`, and a number can be at
    most 10000000000. *sheet* is the name of the table in C-more. Two buttons can open the same sheet
    if their recipes are the same, in the same order.

    To load a recipe, the operator presses the number of its row, opens the menu with the three-line button,
    and presses Write and then OK. A press on a value selects only that value, and Write stays gray. In the
    simulator of the EA9 editor, the button is Load instead of Write.

    With *edit*, the operator can also change the values and save them on the panel.
    Anyone who can open the screen can do so. ``password=`` of `Screen` limits who that is. The saved values are
    then not in your code, and the next transfer of the project overwrites them.

    The table opens with up to 10 recipes and 5 tags in view. For more, pass ``sheet_rows`` and
    ``sheet_columns`` in *settings*, 20 at most. pycmore warns if some recipes or tags are not in
    view. The operator drags the table to see them. In the simulator of the EA9 editor, the menu has buttons for
    the pages instead.

    An import into C-more 9.03 does not replace a sheet that the project has already. The EA9 editor
    adds yours under another name. ``pycmore add-screens`` compares the sheets.
    """
    call = Call("recipe_table_button", text, common, label=label, look=look)
    call.text("text", text, "content.text")
    call.set("sheet", sheet, {"sheet": sheet})
    if held := _sheet(call, recipes):
        call.set("recipes", recipes, {"recipes": held})
        _check_shown(call, held)
    if type(edit) is not bool:
        call.wrong("edit", edit, "Pass True or False.")
    elif edit:
        call.set("edit", edit, {"access": RecipeAccess.EDIT})
    elif call.setting("access") == RecipeAccess.EDIT:
        call.refuse("access", "edit= is False. Pass edit=True instead.")
    call.default("access", RecipeAccess.LOAD)
    call.place("secondary")
