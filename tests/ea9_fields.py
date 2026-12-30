"""A project for the EA9 editor in which a swap of two settings shows.

`tests/test_ea9_read.py` compares it with the fixture that the EA9 editor 6.80 saved. `devtools/ea9_field_fixture.py`
makes the fixture.

There is a screen for each object type of pycmore. It has `VARIANTS` objects of the type, and each sets every field.
In one object, no two fields have the same number, text, tag, font or picture, unless their rule has too few values. A
switch has only two values, so each switch has its own pattern of on and off over the objects. No field has the default
of the editor in every object.

`write_ea9` refuses many of these objects, because no real screen has all these settings at once. So `write` does not
check them.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from functools import cache
from itertools import count
from pathlib import Path
from typing import Any

from pycmore.ea9 import objects
from pycmore.ea9._container import format_container, parse_container
from pycmore.ea9._devices import plan_file
from pycmore.ea9._ea9_defaults import ea9_defaults
from pycmore.ea9._fonts import Font
from pycmore.ea9._images import Picture
from pycmore.ea9._object import StyledObject, with_fields
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import (
    Choice,
    Each,
    Flag,
    FontRef,
    LanguageText,
    One,
    OnOff,
    PictureRef,
    Prop,
    Rule,
    TagRef,
    Text,
)
from pycmore.ea9.kinds import CLASSES
from pycmore.ea9.kinds.recipe_table_buttons import RecipeSheet
from pycmore.ea9.project import _base, _build
from pycmore.screens import (
    PANEL_4IN,
    Panel,
    Screen,
    circle,
    clock,
    grid,
    line,
    picture,
    system_button,
)
from pycmore.tags import Tag, TagDataType

from . import simulator_project

TYPES = {name: cls for name, cls in CLASSES.items() if name != "GraphicIndicatorLight"}
"""The object types that an `.eap9` file can have. Only a C-more Micro has the other one."""
VARIANTS = 5
"""How many objects each type has. So there are patterns for 31 switches."""
_PLAIN: list[Any] = [*range(1, 128), 0, 180, 270]
_FRACTIONS = [n + 0.5 for n in range(1, 60)]
_COLORS = [(n, 255 - n, 2 * n) for n in range(1, 60)]
_SECONDS = [0.25, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5]
# The parts of each array. In the file, the arrays of an object have the same number of parts.
_PARTS = 3


def _fixed(name: str, variant: int) -> dict[str, Any]:
    """Return the fields of an object of the type *name* whose values depend on another field."""
    if name in ("NumericDisplay", "NumericEntry"):
        return {"total_digits": 7 + variant, "fractional_digits": 1 + variant}
    if name == "AlarmMessage2":
        return {
            "column_order": (8, 7, 6, 5, 4, 3, 2, 1, 0),
            "rows.characters": 30 + variant,
            "buttons.each": tuple((n + variant) % 3 == 0 for n in range(10)),
        }
    if name == "MultiStateIndicator":
        return {"used": (True,) * _PARTS}
    if name == "ScreenSelector":  # The editor removes a screen that is not there.
        return {"screens": (1 + variant, 10 + variant, 20 + variant)}
    if name == "AnimationBitmap":
        return {"count": 1}
    if name in ("MultiStateBitmap", "RadioButton"):
        return {"count" if name == "MultiStateBitmap" else "button_count": _PARTS}
    return {}


def project() -> tuple[tuple[objects.Screen, ...], dict[str, Tag]]:
    """Return the screens and the tags. The dict is a new one for each caller, and nothing can change the screens."""
    screens, tags = _project()
    return screens, {**tags}


@cache
def _project() -> tuple[tuple[objects.Screen, ...], dict[str, Tag]]:
    tags: dict[str, Tag] = {}
    screens = tuple(
        objects.Screen(number, name, tuple(_objects(cls, tags)), note=f"About {name}")
        for number, (name, cls) in enumerate(TYPES.items(), 1)
    )
    return screens, tags


def every_type(folder: Path) -> tuple[tuple[objects.Screen, ...], dict[str, Tag]]:
    """Return screens with an object of each type, made by the functions of `pycmore.screens`, and their tags.

    They are those of `tests/simulator_project.py`, and one with the types that it lacks. *folder* gets the pictures.
    """
    pictures = simulator_project.write_pictures(folder)
    hmi = simulator_project.build_with(pictures)
    with Panel(PANEL_4IN, tags=[Tag("Other", TagDataType.DISCRETE)]) as more:
        with Screen(990, "Other types", title_bar=False), grid(3):
            clock("Time", settings={"seconds": False})
            circle(tag="Other", role="danger")
            line()
            picture(pictures["on"])
            picture(pictures["off"], visible="Other")
            system_button("Hour", action="hour_up")
    return (*hmi.screens, *more.screens), hmi.tags | more.tags


def write(path: Path) -> None:
    """Write the project to *path*. This needs Windows, because of the tags."""
    screens, tags = project()
    path.write_bytes(format_container(_build(_base(), screens, plan_file(tags, {}))))


def with_new_section(source: Path, target: Path, old: bytes, new: bytes) -> None:
    """Write *source* to *target* with *new* in place of *old*, which its first section has once."""
    container = parse_container(source.read_bytes())
    first, *others = container.sections
    assert first is not None and first.count(old) == 1
    changed = replace(container, sections=(first.replace(old, new), *others))
    target.write_bytes(format_container(changed))


def settings(cls: type[StyledObject]) -> list[Prop]:
    """Return the settings of *cls* that `write_ea9` accepts. Only a C-more Micro has a `StaticBitmap` with a condition."""
    without = "visibility." if cls.__name__ == "StaticBitmap" else "-"
    settings = (prop for prop in cls.SETTINGS if prop.id not in cls.MICRO_ONLY)
    return [prop for prop in settings if not prop.path.startswith(without)]


def _objects(cls: type[StyledObject], tags: dict[str, Tag]) -> Iterator[StyledObject]:
    for variant in range(VARIANTS):
        rect = Rect(10 + 150 * variant, 20 + variant, 130 + variant, 100 + 2 * variant)
        plain = cls(f"{cls.__name__} {variant}", rect)
        defaults = ea9_defaults(with_fields(plain, {prop.path: None for prop in _arrays(cls)}))
        values: dict[str, Any] = {}
        used: set[Any] = set()
        switches = count(1)
        for prop in settings(cls):
            if prop.path == "name":
                continue
            rule = prop.rule.rule if isinstance(prop.rule, Each) else prop.rule
            if isinstance(rule, Flag | OnOff) and not isinstance(prop.rule, Each):
                values[prop.path] = bool(next(switches) >> variant & 1)
                continue
            array = isinstance(prop.rule, Each) and not isinstance(prop.rule, One)
            parts = _PARTS if array else 1
            found = []
            for part in range(parts):
                name = f"{prop.path}[{part}]" if parts > 1 else prop.path
                value = _value(rule, f"{cls.__name__} {name}", variant + part, used, tags)
                if isinstance(rule, OnOff) and array:
                    value = (part + variant) % 2 == 0
                elif value == defaults.get(prop.path):
                    value = _value(rule, name, variant, {*used, value}, tags)
                used.add((type(value), value))
                found.append(value)
            values[prop.path] = tuple(found) if array else found[0]
        obj = with_fields(plain, values | _fixed(cls.__name__, variant))
        if cls.__name__ == "CallRecipe":
            names = tuple(tags)[:2]
            sheet = RecipeSheet(names, ((f"Recipe {variant}", (True, False)),))
            obj = replace(obj, recipes=sheet)
        yield obj


def _arrays(cls: type[StyledObject]) -> list[Any]:
    return [prop for prop in cls.SETTINGS if isinstance(prop.rule, Each)]


def _value(rule: Rule, name: str, variant: int, used: set[Any], tags: dict[str, Tag]) -> Any:
    """Return a value for the field *name* that is not in *used*, if *rule* has one."""
    if isinstance(rule, TagRef):
        kind = sorted(rule.types.types)[variant % len(rule.types.types)]
        tag = Tag(
            f"T{len(tags) + 1}", kind, data_count=10 if kind == TagDataType.ASCII_STRING else 1
        )
        return tags.setdefault(tag.tag_name, tag).tag_name
    if isinstance(rule, LanguageText):
        return tuple(f"{name.partition(' ')[2]} {variant}{n}"[: rule.limit] for n in range(9))
    if isinstance(rule, Text):
        return f"{name.partition(' ')[2]} {variant}"[: rule.limit]
    if isinstance(rule, FontRef):
        pool: list[Any] = [Font("Arial", size) for size in range(8, 60)]
    elif isinstance(rule, PictureRef):
        pool = [Picture(2, 1, bytes((n, 0, 0, 0, n, 0))) for n in range(1, 60)]
    elif isinstance(rule, Choice):
        pool = [value if rule.enum is None else rule.enum(value) for value in sorted(rule.values)]
    else:
        pool = [*_PLAIN, *_FRACTIONS, *_COLORS, *_SECONDS, True, False]
        pool = [value for value in pool if rule.check(value) is None]
    start = variant * (7 if len(pool) % 7 else 5) % len(pool)
    turned = [*pool[start:], *pool[:start]]
    if len(pool) < 3:
        return turned[0]
    return next((each for each in turned if (type(each), each) not in used), turned[0])
