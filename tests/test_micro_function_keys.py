"""Test what the script from an old project of C-more Micro says about its function keys.

pycmore does not write function keys, so the user has to add them in C-more Micro. A key that the script does not
name is lost when the user deletes the old screens.
"""

from __future__ import annotations

import re
import sys
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore import Tag
from pycmore.ea9._container import MICRO
from pycmore.ea9._records import ObjectRecord, Property, format_project, parse_project
from pycmore.ea9._script import _Writer, made_script
from pycmore.ea9.micro import read_micro, write_micro
from pycmore.ea9.objects import RawObject
from pycmore.screens import (
    PANEL_EA3_4IN,
    PLANT_LIGHT,
    brightness,
    panel,
    screen,
    screen_button,
    screen_list,
    selector,
    text,
    up_down,
)

from . import micro_fields as fields

FIXTURES = Path(__file__).parent / "fixtures" / "cmore-micro" / "v4.51"
pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Tags need the Jet database.")

KEY = 0x276D  # The function key of an object with one button.
TAGS = [Tag("Speed", "Signed_int_16"), Tag("Hand", "Discrete"), Tag("Auto", "Discrete")]


@pytest.fixture(autouse=True)
def _without_the_check_of_the_script(monkeypatch: pytest.MonkeyPatch) -> None:
    """Skip the test write of each script. It takes seconds, and no test here looks at its result."""
    monkeypatch.setattr(_Writer, "write_problems", lambda *args: [])


def _written(path: Path, add: Callable[[], None]) -> Path:
    """Write a project with what *add* adds to screen 2, and return *path*."""
    with panel(PANEL_EA3_4IN, PLANT_LIGHT, tags=TAGS) as hmi:
        with screen(2, "Main", title_bar=False):
            add()
        with screen(3, "Pumps"):
            text("Pumps")
    write_micro(path, hmi)
    return path


def _change(
    path: Path, change: Callable[[ObjectRecord], ObjectRecord], more: Iterable[ObjectRecord] = ()
) -> None:
    """Change each object of the project at *path*, and add *more* to its first screen."""
    project = parse_project(path.read_bytes(), MICRO)
    first = min(page.number for page in project.screens)
    screens = tuple(
        replace(
            page,
            objects=tuple(map(change, (*page.objects, *(more if page.number == first else ())))),
        )
        for page in project.screens
    )
    path.write_bytes(format_project(replace(project, screens=screens), MICRO))


def _with(record: ObjectRecord, *properties: Property) -> ObjectRecord:
    ids = {item.id for item in properties}
    kept = tuple(item for item in record.properties if item.id not in ids)
    return replace(record, properties=(*kept, *properties))


def _record(kind: str, name: str, *properties: Property) -> ObjectRecord:
    return ObjectRecord(kind, (300, 200, 360, 240), (Property(0x61F6, name), *properties))


def _comments(path: Path) -> str:
    lines = (line.strip() for line in made_script(read_micro(path)).text.splitlines())
    return " ".join(line.strip("# ") for line in lines if line.startswith("#"))


# Objects that the script does not make, each for another reason.
NOT_MADE = [
    _record("KeyButton", "KB"),
    _record("ScrollText", "ST"),
    _record("Function", "FN"),
    _record("ScreenChangePushButton", "Back", Property(0x26A4, 2)),
    _record("ScreenChangePushButton", "Nowhere", Property(0x36A5, 99)),
    _record("ScreenSelector", "Open", Property(0x2733, 0)),
    # The names are too long for the dataclass, and both objects have the same one.
    _record("PushButton", "x" * 60),
    _record("PushButton", "x" * 60),
]


@pytest.mark.parametrize("name", fields.PROJECTS)
def test_the_script_names_the_key_of_every_object_once(tmp_path: Path, name: str) -> None:
    path = tmp_path / "keys.mgp"
    path.write_bytes((FIXTURES / f"{name}.mgp").read_bytes())
    wanted: list[int] = []

    def keyed(record: ObjectRecord) -> ObjectRecord:
        # Each object gets its own number, so the number shows which object a comment is about.
        wanted.append(100 + len(wanted))
        return _with(record, Property(KEY, wanted[-1]))

    _change(path, keyed, NOT_MADE)
    objects = [obj for page in read_micro(path).screens for obj in page.objects]
    assert len(objects) == len(wanted) and any(isinstance(obj, RawObject) for obj in objects)
    said = Counter(map(int, re.findall(r"Function key F(\d+)", _comments(path))))
    assert said == Counter(wanted)


def test_the_key_of_a_text_in_the_title_bar_is_named_once(tmp_path: Path) -> None:
    path = _written(tmp_path / "keys.mgp", lambda: text("Here"))
    title = next(obj.name for obj in read_micro(path).screens[1].objects if obj.name == "ST_Title")

    def keyed(record: ObjectRecord) -> ObjectRecord:
        return _with(record, Property(KEY, 4)) if record.name == title else record

    _change(path, keyed)
    said = _comments(path)
    assert said.count("Function key F4 of screen 3") == 1
    assert "did the same as a press of the old 'ST_Title'." in said


def _list() -> None:
    settings: Any = {"object_type": "popup", "content.text": "Screens"}
    screen_list(to=[3], settings=settings)


ARROWS = (0x276D, 0x2771), ("the up arrow of ", "the down arrow of ")
THREE = (0x276D, 0x2771, 0x2793), ("button 1 of ", "button 2 of ", "button 3 of ")


@pytest.mark.parametrize(
    ("add", "keys", "parts"),
    [
        (lambda: up_down("", tag="Speed", step=1), *ARROWS),
        (lambda: brightness(""), *ARROWS),
        (lambda: selector("", tag="Speed", states={1: "One", 2: "Two", 4: "Three"}), *THREE),
        (lambda: selector("", tags={"Hand": "Hand", "Auto": "Auto"}, off="Off"), *THREE),
        (_list, (KEY,), ("",)),
        (lambda: screen_button("Go", to="Pumps"), (KEY,), ("",)),
    ],
    ids=["up_down", "brightness", "states", "tags", "screen_list", "screen_button"],
)
def test_each_key_names_the_part_that_it_pressed(
    tmp_path: Path, add: Callable[[], None], keys: tuple[int, ...], parts: tuple[str, ...]
) -> None:
    path = _written(tmp_path / "keys.mgp", add)
    added = {obj.name for obj in read_micro(path).screens[0].objects}
    items = [Property(key, n) for n, key in enumerate(keys, 1)]
    _change(path, lambda record: _with(record, *items) if record.name in added else record)
    assert read_micro(path).losses == ()  # `write_micro` writes the keys again, but a call cannot.
    said = _comments(path)
    for n, part in enumerate(parts, 1):
        assert (
            f"Function key F{n} of screen 2 did the same as a press of {part}this object." in said
        )
    assert "0x27" not in said


def test_the_keys_of_a_function_object_are_in_the_loss_and_in_the_script(tmp_path: Path) -> None:
    path = _written(tmp_path / "keys.mgp", lambda: text("Here"))
    # Print.ini has the numbers of the actions: 1 is Shift, and 2 is Screen Change.
    keys = _record("Function", "FN", Property(0xA76E, ((0, 2), (1, 0), (2, 1))))
    _change(path, lambda record: record, [keys])
    (loss,) = read_micro(path).losses
    assert (loss.screen, loss.kind) == (2, "Function")
    assert "Function key F1 showed another screen. Function key F3 was a shift key." in loss.reason
    said = _comments(path)
    for sentence in ("F1 of screen 2 showed another screen.", "F3 of screen 2 was a shift key."):
        assert said.count(f"Function key {sentence}") == 1
