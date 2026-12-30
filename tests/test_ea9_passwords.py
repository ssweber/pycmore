"""Tests of ``password=``, the password groups that can open a screen.

No test has a password. The groups are byte 0 of the settings of a screen, and the passwords belong to the project.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, get_args

import pytest

from pycmore.ea9._container import EA9, MICRO
from pycmore.ea9._micro import page_settings
from pycmore.ea9._passwords import PasswordGroup, PasswordGroups
from pycmore.ea9._records import parse_project
from pycmore.ea9.micro import write_micro
from pycmore.ea9.project import write_ea9
from pycmore.screens import (
    PANEL_7IN,
    PANEL_EA3_4IN,
    LayoutError,
    Panel,
    Popup,
    Screen,
    pages,
    text,
)

EA9_FILE = Path(__file__).parent / "fixtures" / "ea9" / "v6.80" / "password_groups.eap9"
NAMES = get_args(PasswordGroup)
PANELS = [pytest.param(PANEL_EA3_4IN, id="micro"), pytest.param(PANEL_7IN, id="ea9")]


def built(size: Any, **options: Any) -> Any:
    """Return the screen of a panel with one `Screen` that gets *options*."""
    with Panel(size) as hmi, Screen(1, "Settings", **options):
        text("Here")
    return hmi.screens[0]


@pytest.mark.parametrize("size", PANELS)
@pytest.mark.parametrize(
    ("password", "byte"),
    [
        *((name, 1 << n) for n, name in enumerate(NAMES)),
        ("managers", 0x01),
        ("SHIFT 2 operators", 0x20),
        (["Managers", "general"], 0x81),
        (("Engineers", "Engineers"), 0x02),
        (list(NAMES), 0xFF),
    ],
)
def test_the_groups_are_byte_0(size: Any, password: Any, byte: int) -> None:
    settings = built(size, password=password).settings
    # Only byte 0 differs from a screen without a password.
    assert settings == bytes([byte]) + (built(size).settings or page_settings(15))[1:]


@pytest.mark.parametrize("size", PANELS)
def test_a_screen_without_the_argument_has_no_password(size: Any) -> None:
    assert not PasswordGroups.of(built(size).settings)
    assert built(size, password=None) == built(size)


@pytest.mark.parametrize("password", ["Manager", "", "4711", [], ["Managers", "4711"], 4711, [1]])
def test_a_wrong_name_lists_the_groups_and_does_not_show_the_value(password: Any) -> None:
    found = []
    for size in (PANEL_EA3_4IN, PANEL_7IN):
        with pytest.raises(LayoutError) as error:
            built(size, password=password)
        found += error.value.problems
        with pytest.raises(LayoutError) as error, Panel(size):
            for _ in pages("Pumps", [1, 2], per_screen=1, start=1, password=password):
                text("Here")
        found += error.value.problems
    for problem in found:
        assert "It is not the password itself" in problem
        assert all(f'"{name}"' in problem for name in NAMES)
        assert "4711" not in problem


@pytest.mark.parametrize("password", ["Managers", ["General"], "4711", ""])
def test_a_popup_refuses_a_password(password: Any) -> None:
    with pytest.raises(LayoutError) as error, Panel(PANEL_7IN):
        with Popup(2, "Setup", tag="Show", over=1, password=password):
            text("Here")
    (problem,) = error.value.problems
    assert "opens a window without a password" in problem
    assert "Pass password= to each Screen that opens the window." in problem
    assert "4711" not in problem


def test_each_screen_of_pages_has_the_groups() -> None:
    with Panel(PANEL_EA3_4IN) as hmi:
        for _ in pages("Pumps", [1, 2, 3], per_screen=1, start=1, password="General"):
            text("Here")
    assert [PasswordGroups.of(each.settings).names for each in hmi.screens] == [["General"]] * 3


@pytest.mark.parametrize("size", PANELS)
def test_the_preview_page_names_the_groups_of_a_screen(size: Any, tmp_path: Path) -> None:
    with Panel(size) as hmi:
        with Screen(1, "Main"):
            text("Here")
        with Screen(2, "Settings", password=["General", "Managers"]):
            text("Here")
    hmi.save_preview(tmp_path)
    page = (tmp_path / "index.html").read_text(encoding="utf-8")
    main, settings = page.partition("<h2>1 Main</h2>")[2].split("<h2>2 Settings</h2>")
    assert "Password groups" not in main
    # The order is that of the dialog in C-more.
    assert settings.strip().startswith("<p>Password groups: Managers, General</p>")


@pytest.mark.parametrize("size", PANELS)
def test_the_file_has_the_groups(size: Any, tmp_path: Path) -> None:
    with Panel(size) as hmi:
        with Screen(1, "Main"):
            text("Here")
        with Screen(2, "Settings", password=["Managers", "Shift 1 Operators"]):
            text("Here")
    write, form = (write_micro, MICRO) if size.micro else (write_ea9, EA9)
    write(file := tmp_path / f"new{form.suffix}", hmi)
    found = {each.title: each.settings for each in parse_project(file.read_bytes(), form).screens}
    assert PasswordGroups.of(found["Main"]).names == []
    assert PasswordGroups.of(found["Settings"]).names == ["Managers", "Shift 1 Operators"]


def test_the_groups_are_those_that_the_ea9_editor_set() -> None:
    """In the file of the editor, the title of a screen is the group that its dialog set for that screen."""
    screens = parse_project(EA9_FILE.read_bytes()).screens
    found = {each.title: PasswordGroups.of(each.settings).names for each in screens}
    one = {name: [name] for name in NAMES}
    assert found == {**one, "All groups": [*NAMES], "Popup": ["Engineers"]}


def test_the_names_are_those_of_the_groups() -> None:
    assert [group.name.replace("_", " ").title() for group in PasswordGroups] == [*NAMES]
