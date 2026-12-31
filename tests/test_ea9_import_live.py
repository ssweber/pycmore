"""Live tests of an import into a project that has some of the screen numbers and the tags already.

    PYCMORE_LIVE=1 uv run pytest tests/test_ea9_import_live.py

One test imports the `.eap9` file of `write_ea9` into a project of the EA9 editor 6.80. The file has an object of each
type. `read_ea9` reads the project that the editor saved. The other test imports the converted file into a project of
C-more 9.03. The two programs treat a button to a screen with a taken number in different ways, and the guide says so.
"""

from __future__ import annotations

import sys
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import cmore_desktop as cd  # noqa: E402
import cmore_runner as cr  # noqa: E402
import import_screens as imports  # noqa: E402

from pycmore.ea9._ea9_defaults import _default  # noqa: E402
from pycmore.ea9._number_formats import DATATYPE  # noqa: E402
from pycmore.ea9._object import StyledObject, get_field  # noqa: E402
from pycmore.ea9._records import parse_project  # noqa: E402
from pycmore.screens import (  # noqa: E402
    PANEL_4IN,
    Panel,
    Popup,
    Screen,
    button,
    numeric_display,
    read_ea9,
    row,
    screen_button,
    screen_list,
    text,
    write_ea9,
)
from pycmore.tags import Device, Tag, TagDataType  # noqa: E402

from . import ea9_fields  # noqa: E402
from .test_ea9_project_live import LISTED_SCREENS, read_screen  # noqa: E402

pytestmark = [
    pytest.mark.cmore,
    pytest.mark.filterwarnings("ignore::pycmore.screens.LayoutWarning"),
]

BIT, WORD = TagDataType.DISCRETE, TagDataType.SIGNED_INT_16
FIRST, TAKEN, WINDOW = 300, 301, 302
# The key of the screen that a button or a window shows, in a screen file of C-more 9.03.
SHOWN_SCREEN = 0x6A5


def _speed(address: str) -> Tag:
    return Tag("Speed", WORD, address, Device("click"))


def _differences(old: Any, new: Any) -> Iterator[tuple[str, object, object]]:
    """Yield each setting that differs. A setting that the editor left out has its default."""
    assert (type(new), new.name, new.rect) == (type(old), old.name, old.rect)
    if not isinstance(old, StyledObject):  # The page of a screen, or a group.
        return
    for name in ("extra", "recipes"):
        if getattr(old, name, None) != getattr(new, name, None):
            yield name, getattr(old, name, None), getattr(new, name, None)
    for prop in old.SETTINGS:
        was, now = (
            _default(type(obj), prop.path)
            if (value := get_field(obj, prop.path)) is None
            else value
            for obj in (old, new)
        )
        if was != now:
            yield prop.path, was, now


def _data_types(path: Path) -> Counter[object]:
    """Count the values of Data Type of the entries and displays in a file. `read_ea9` does not show them."""
    screens = parse_project(path.read_bytes()).screens
    objects = [obj for screen in screens for obj in screen.objects]
    return Counter(
        {item.id: item.value for item in obj.properties}.get(DATATYPE)
        for obj in objects
        if obj.type_name in ("NumericEntry", "NumericDisplay")
    )


def test_an_import_into_an_ea9_project(tmp_path: Path) -> None:
    """Import a file with each type, two taken screen numbers and a tag that has another address."""
    if not cd.EA9.exe.is_file():
        pytest.fail(f"This test needs the EA9 editor 6.80, and there is no {cd.EA9.exe}.")
    screens, tags = ea9_fields.every_type(tmp_path)
    with Panel(PANEL_4IN, tags=[_speed("DS1"), tags["Other"]]) as more:
        with Screen(FIRST, "New first"), row():
            numeric_display("Speed", tag="Speed")
            screen_button("Next", to=TAKEN)
            screen_button("Window", to=WINDOW)
        with Screen(TAKEN, "New second"):
            text("New")
        with Popup(WINDOW, "New window", tag="Other"):
            text("New")
    write_ea9(tmp_path / "new.eap9", (*screens, *more.screens), tags | more.tags)
    with Panel(PANEL_4IN, tags=[_speed("DS2"), tags["Other"]]) as mine:
        with Screen(1, "My first"):
            numeric_display("Speed", tag="Speed")
        for number in (TAKEN, WINDOW):
            with Screen(number, f"Mine {number}"):
                text("Mine")
    write_ea9(tmp_path / "mine.eap9", mine)
    out = tmp_path / "out"
    out.mkdir()
    with cd.cmore_session("live test of an import into EA9", editor=cd.EA9) as (desktop, pid):
        s = cr.Session(desktop, pid, out, cr.Settings(), False, cd.EA9)
        s.start()
        s.open(tmp_path / "mine.eap9")
        imports.import_screens(s, tmp_path / "new.eap9", True)
        s.save_as(out / "imported.eap9")
        s.close()

    written, before = read_ea9(tmp_path / "new.eap9"), read_ea9(tmp_path / "mine.eap9")
    after = {page.number: page for page in read_ea9(out / "imported.eap9").screens}
    mine_too = {page.number for page in before.screens}
    kept = {page.number for page in written.screens} - {TAKEN, WINDOW}
    # A screen whose number is taken gets the lowest free one.
    free = [n for n in range(1, FIRST) if n not in mine_too | kept][:2]
    numbers = dict(zip((TAKEN, WINDOW), free, strict=True))
    assert after.keys() == mine_too | kept | {*free}

    changed = []
    pairs = [(page, after[numbers.get(page.number, page.number)]) for page in written.screens]
    pairs += [(page, after[page.number]) for page in before.screens]
    for page, found in pairs:
        assert (found.title, found.note) == (page.title, page.note)
        for old, new in zip(page.objects, found.objects, strict=True):
            changed += [(page.title, *each) for each in _differences(old, new)]
    files = [tmp_path / "new.eap9", tmp_path / "mine.eap9", out / "imported.eap9"]
    new, old, both = map(_data_types, files)
    assert both == new + old
    assert old == {0: 1}
    # The button and the window still have the numbers of the project's own screens.
    assert changed == [("New first", "tag", "Speed", "Speed(1)")]

    project = read_ea9(out / "imported.eap9")
    expected = tags | {"Speed": _speed("DS2"), "Speed(1)": _speed("DS1")}
    assert {name: (tag.address, tag.data_type) for name, tag in project.tags.items()} == {
        name: (tag.address, tag.data_type) for name, tag in expected.items()
    }
    assert [str(loss) for loss in project.losses if not loss.note] == []


def _numbered(shown: str) -> Any:
    """Return a screen that names every screen in its objects, one without a target and a window."""
    with Panel(PANEL_4IN, tags=[Tag("Show", BIT)]) as hmi:
        with Screen(1, "First"), row():
            screen_button("Next", to=2)
            screen_button("Window", to=101)
            screen_list(to=[1, 2], width=120, height=100)
        with Screen(2, "Second"):
            text(shown)
        with Popup(101, "Window", tag="Show"), row():
            for n in range(3):
                button(f"{shown} {n}", tag="Show", action="set_off")
    return hmi


def _targets(objects: list[dict[str, Any]]) -> list[int | list[int]]:
    """Return the number of the screen in each of *objects* that has one, or the numbers of a screen list."""
    found: list[int | list[int]] = []
    for item in objects:
        values = item["values"]
        if SHOWN_SCREEN in values:
            found.append(values[SHOWN_SCREEN])
        if LISTED_SCREENS in values:
            found.append(list(values[LISTED_SCREENS].values()))
    return found


def test_an_import_into_a_c_more_9_03_project_changes_the_buttons(tmp_path: Path) -> None:
    """Import the same screens twice into a project that has all their numbers."""
    for name in ("mine", "new"):
        write_ea9(tmp_path / f"{name}.eap9", _numbered(name))
    with cd.cmore_session("live test of taken screen numbers") as (desktop, pid):
        s = cr.Session(desktop, pid, tmp_path, cr.Settings())
        s.start()
        for name in ("new", "mine"):
            s.open(tmp_path / f"{name}.eap9")
            s.save_as(tmp_path / f"{name}.cmpv")
            s.close()
        s.open(tmp_path / "mine.cmpv")
        for _ in range(2):
            imports.import_screens(s, tmp_path / "new.cmpv", True)
        s.save_as(tmp_path / "imported.cmpv")
        s.close()
        s.open(tmp_path / "imported.cmpv")
        files = [path.read_bytes() for path in imports.working_files(s, "Scr*.kescr")]
        s.close()
    # The first import has the screens 3 to 5, and the second one 6 to 8. The project's own screens stay as they were.
    assert {number: _targets(objects) for number, objects in map(read_screen, files)} == {
        **{1: [2, [1, 2], 101], 2: [], 101: []},
        **{3: [4, [3, 4], 5], 4: [], 5: []},
        **{6: [7, [6, 7], 8], 7: [], 8: []},
    }
