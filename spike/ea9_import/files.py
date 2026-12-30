"""Write the projects that `probe.py` opens and imports in the EA9 editor.

`write_all` writes these files to a folder:

- fields.eap9: a screen for each type of `CLASSES`, with every field set. `write_ea9` would refuse many of these
  objects, because no real screen has all these settings at once. So nothing checks them.
- blank.eap9: a project with an empty screen 1 and no tag.
- has.eap9: the same with the tags of `fields`, in another order.
- sweep.eap9: `SWEEP` objects of each type. Together they have every choice of every setting except the fill effects,
  every font for text that pycmore allows and every keypad for numbers. There are 55 fill effects, and each setting
  gets 28 of them. Nothing checks these objects either.
- plc.eap9, moved.eap9: two projects with the same two tags of a CLICK. In `moved`, `Speed` has another address,
  and `Run` is missing. A button of `plc` opens a recipe sheet with `Speed`.
- red.eap9, blue.eap9: a picture and a recipe sheet with the same name and other contents.
"""

from __future__ import annotations

import sys
import warnings
from dataclasses import replace
from itertools import cycle
from pathlib import Path
from typing import Any
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
for folder in (ROOT, ROOT / "devtools"):
    sys.path.insert(0, str(folder))

from pycmore.ea9 import objects as ea9_objects
from pycmore.ea9._click import DEFAULT_CLICK
from pycmore.ea9._container import format_container
from pycmore.ea9._fonts import EA9_FONTS, Font
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import FontRef, TagRef
from pycmore.ea9.kinds import CLASSES
from pycmore.ea9.project import _base, _build
from pycmore.screens import (
    PANEL_7IN,
    LayoutWarning,
    Panel,
    Screen,
    button,
    numeric_display,
    picture,
    recipe_table_button,
    row,
    write_ea9,
)
from pycmore.tags import Tag, TagDataType
from tests import ea9_fields
from tests.test_ea9_images import png

FIRST_FIELDS = 301  # The numbers of the screens of `fields`. No other project here uses them.
SWEEP = 28
BIT, WORD = TagDataType.DISCRETE, TagDataType.SIGNED_INT_16


def fields() -> tuple[tuple[ea9_objects.Screen, ...], dict[str, Tag]]:
    """Return the screens of `tests/ea9_fields.py` with numbers from `FIRST_FIELDS` on, and their tags."""
    screens, tags = ea9_fields.project()
    return tuple(replace(s, number=s.number + FIRST_FIELDS - 1) for s in screens), tags


def sweep() -> tuple[tuple[ea9_objects.Screen, ...], dict[str, Tag]]:
    """Return `SWEEP` objects of each type on screens with numbers from 401 on, and their tags."""
    tags: dict[str, Tag] = {}
    fonts = cycle(EA9_FONTS.text)
    keypads = cycle((*range(11001, 11005), *range(11401, 11405)))
    value, fixed = ea9_fields._value, ea9_fields._fixed

    def shared(rule: Any, name: str, variant: int, used: set[Any], _: dict[str, Tag]) -> Any:
        if isinstance(rule, TagRef):  # A tag for each object would be more than a project can have.
            kinds = sorted(rule.types.types)
            kind = kinds[variant % len(kinds)]
            count = 10 if kind == TagDataType.ASCII_STRING else 1
            tag = Tag(f"{kind.name} {variant % 3}", kind, data_count=count)
            return tags.setdefault(tag.tag_name, tag).tag_name
        if isinstance(rule, FontRef):
            return Font(next(fonts), 8 + variant)
        if name.endswith("keypad"):
            return next(keypads)
        return value(rule, name, variant, used, tags)

    with (
        mock.patch.object(ea9_fields, "VARIANTS", SWEEP),
        mock.patch.object(ea9_fields, "_value", shared),
        mock.patch.object(ea9_fields, "_fixed", lambda name, variant: fixed(name, variant % 5)),
    ):
        screens = []
        for number, (name, cls) in enumerate(CLASSES.items(), 401):
            objects = [
                replace(obj, rect=Rect(110 * (n % 7), 100 * (n // 7), 105, 95))
                for n, obj in enumerate(ea9_fields._objects(cls, tags))
            ]
            screens.append(ea9_objects.Screen(number, name, tuple(objects)))
    return tuple(screens), tags


def _connected(moved: bool) -> object:
    tags = [Tag("Speed", WORD, "DS2" if moved else "DS1", device_name="DEV001", protocol_id=113)]
    if not moved:
        tags.append(Tag("Run", BIT, "C1", device_name="DEV001", protocol_id=113))
    with Panel(PANEL_7IN, tags=tags) as hmi:
        with Screen(1 if moved else 21, "Connected"), row():
            numeric_display("Speed", tag="Speed")
            if not moved:
                button("Run", tag="Run")
                recipe_table_button("Table", sheet="Speeds", recipes={"A": {"Speed": 1}})
    return hmi


def _pictured(folder: Path, number: int, name: str, color: tuple[int, int, int]) -> object:
    (folder / name).mkdir(exist_ok=True)
    file = folder / name / "logo.png"
    file.write_bytes(png(40, 40, 8, 2, (b"\0" + bytes(color) * 40) * 40))
    with Panel(PANEL_7IN, tags=[Tag("Level", WORD)]) as hmi, Screen(number, f"Logo {name}"), row():
        picture(file)
        rows = {f"{name} {n}": {"Level": color[0] + n} for n in (1, 2)}
        recipe_table_button("Table", sheet="Recipes", recipes=rows)
    return hmi


def write_all(folder: Path) -> None:
    folder.mkdir(parents=True)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", LayoutWarning)
        many, tags = fields()
        data = format_container(_build(_base(), many, tags, click=DEFAULT_CLICK))
        (folder / "fields.eap9").write_bytes(data)
        blank = [ea9_objects.Screen(1, "Blank", ())]
        write_ea9(folder / "blank.eap9", blank)
        first = {tag.tag_name: tag for tag in (Tag("First", BIT), Tag("Second", WORD))}
        every = first | dict(reversed(tags.items()))
        write_ea9(folder / "has.eap9", blank, every)
        many, tags = sweep()
        data = format_container(_build(_base(), many, tags, click=DEFAULT_CLICK))
        (folder / "sweep.eap9").write_bytes(data)
        write_ea9(folder / "plc.eap9", _connected(False))
        write_ea9(folder / "moved.eap9", _connected(True))
        write_ea9(folder / "red.eap9", _pictured(folder, 11, "Red", (250, 10, 10)))
        write_ea9(folder / "blue.eap9", _pictured(folder, 12, "Blue", (10, 10, 250)))
