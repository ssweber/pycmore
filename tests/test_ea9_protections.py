"""Tests of the warnings about the passwords, interlocks and press delays that the new screens do not have.

`write_ea9` and `write_micro` give them if the file of ``workspace=`` has such a screen or object. The top of a script from
`write_script` lists the same ones.
"""

from __future__ import annotations

import re
import runpy
import sys
import warnings
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from shutil import copyfile
from typing import Any

import pytest

from pycmore import Device
from pycmore.ea9 import objects
from pycmore.ea9._container import MICRO, format_container, parse_container
from pycmore.ea9._devices import ProjectDevices
from pycmore.ea9._micro import page_settings
from pycmore.ea9._object import get_field
from pycmore.ea9._passwords import PasswordGroups
from pycmore.ea9._protections import protecting, protection_of, protection_warnings, protections
from pycmore.ea9._records import ObjectRecord, Property
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import ButtonAction
from pycmore.ea9._script import made_script
from pycmore.ea9._values import first_text
from pycmore.ea9._warned import flaw_of, short_text
from pycmore.ea9.kinds.popup_windows import ShowPopupWindow
from pycmore.ea9.micro import ScreenProject, read_micro, write_micro
from pycmore.ea9.objects import (
    ActiveScreenSaver,
    Caption,
    ChangeScreen,
    IncDecHour,
    PushButton,
    RawObject,
    SetLanguage,
)
from pycmore.ea9.project import write_ea9
from pycmore.ea9.read import read_ea9
from pycmore.live._project import project_from_tables, read_tables
from pycmore.live._workspace import pull
from pycmore.screens import (
    PANEL_7IN,
    PANEL_EA3_4IN,
    LayoutWarning,
    Panel,
    Popup,
    Screen,
    button,
    grid,
    screen_button,
    text,
)

from . import old_micro_project
from .ea9_reports import whole_texts
from .live_fakes import FakeDatabase, project_tables

windows = pytest.mark.skipif(sys.platform != "win32", reason="Jet runs only on Windows")

FIELDS = Path(__file__).parent / "fixtures" / "ea9" / "v6.80" / "fields.eap9"
EA9_PASSWORD = FIELDS.with_name("password.eap9")
MICRO_PASSWORD = Path(__file__).parent / "fixtures" / "cmore-micro" / "v4.51" / "password.mgp"
PLC = Device("click")
TAGS = [PLC.tag(name, f"C{n}") for n, name in enumerate(("A", "B", "SPARE"), 1)]
INTERLOCK = Property(0x13ED, True)
PASSWORD = Property(0x141B, True)  # The setting of a type that has no field for it.


def locked(settings: bytes | None = None, *, at: int = 0) -> bytes:
    """Return *settings*, or those of a blank screen, with a bit in the byte *at*.

    Byte 0 says that the screen has a password. pycmore does not know what byte 10 means.
    """
    changed = bytearray(settings or page_settings(15))
    changed[at] |= 1
    return bytes(changed)


def pressed(name: str, tag: str = "A", **fields: Any) -> PushButton:
    return PushButton(name, Rect(10, 10, 90, 50), tag=tag, **fields)


def said(
    old: list[objects.Screen],
    new: list[objects.Screen],
    *,
    micro: bool = False,
    file: Path | None = Path("old.eap9"),
) -> list[str]:
    """Return the first two sentences of each warning about the screens *new*, whose project has *old*."""
    target = ProjectDevices("old", micro, {}, file=file, screens=tuple(old))
    found = protection_warnings(new, target, micro=micro)
    return [flaw_of(each.text).short.replace("\0", each.called) for each in found]


# A screen

LOCKED = '"Settings" has a password in old.eap9. The new screen has none.'
SETTINGS = objects.Screen(5, "Settings", settings=locked())


@pytest.mark.parametrize(
    ("new", "expected"),
    [
        ([objects.Screen(105, "Settings")], [LOCKED]),
        ([objects.Screen(105, " settings ")], [LOCKED]),
        ([objects.Screen(105, "SET TINGS")], [LOCKED]),
        ([objects.Screen(5, "Settings")], [LOCKED]),
        ([objects.Screen(5, "Setup")], [LOCKED.replace(" has", ' (now "Setup") has', 1)]),
        ([objects.Screen(105, "Setup")], []),
        ([objects.Screen(5, "Setup"), objects.Screen(6, "Settings")], [LOCKED]),
        ([SETTINGS], []),
        ([replace(SETTINGS, number=6), objects.Screen(5, "Setup")], []),
        ([replace(SETTINGS, settings=locked(page_settings(80)))], []),
        ([replace(SETTINGS, settings=page_settings(15))], [LOCKED]),
    ],
)
def test_a_screen_that_takes_the_place_of_an_old_one(
    new: list[objects.Screen], expected: list[str]
) -> None:
    assert said([objects.Screen(1, "Main"), SETTINGS], new) == expected


RENAMED = '"Settings" (now "Setup") has a password in old.eap9. The new screen has none.'


@pytest.mark.parametrize(
    ("new", "expected"),
    [
        ([objects.Screen(105, "Setup")], [RENAMED]),
        ([objects.Screen(105, "")], [RENAMED.replace('"Setup"', "Screen 105")]),
        ([objects.Screen(105, "Setup", settings=locked())], []),
        ([objects.Screen(104, "Setup")], []),
        # The title or the number of the old screen counts more.
        ([objects.Screen(105, "Setup"), objects.Screen(7, "Settings", settings=locked())], []),
        ([objects.Screen(105, "Setup"), objects.Screen(5, "Service", settings=locked())], []),
        # The new screen takes the place of another old one.
        ([objects.Screen(105, "main")], []),
        ([objects.Screen(105, "Setup"), objects.Screen(101, "Main")], [RENAMED]),
    ],
)
def test_a_micro_screen_with_the_number_that_write_script_gives_it(
    new: list[objects.Screen], expected: list[str]
) -> None:
    assert said([objects.Screen(1, "Main"), SETTINGS], new, micro=True) == expected


def test_an_old_screen_with_the_higher_number_goes_first() -> None:
    old = [SETTINGS, objects.Screen(105, "Trends")]
    assert said(old, [objects.Screen(105, "Setup")], micro=True) == []
    # Two screens without a title are not the same one.
    old = [objects.Screen(5, "", settings=locked()), objects.Screen(6, "")]
    assert said(old, [objects.Screen(105, "")], micro=True) == [
        "Screen 5 has a password in old.eap9. The new screen has none."
    ]


def test_a_screen_that_moved_to_the_number_of_another_one_is_not_named() -> None:
    """The user put Overview before the other screens. Main now has the number of Settings, which is Setup."""
    old = [
        objects.Screen(1, "Main"),
        objects.Screen(2, "Settings", settings=locked()),
        objects.Screen(3, "Trends"),
    ]
    new = [
        objects.Screen(n, title)
        for n, title in enumerate(("Overview", "Main", "Setup", "Trends"), 1)
    ]
    assert said(old, new) == [LOCKED]


def test_one_line_names_every_screen() -> None:
    names = ("Settings", "Machine Mode", "Recipes", "Service", "Drives")
    old = [objects.Screen(n, name, settings=locked()) for n, name in enumerate(names, 1)]
    new = [objects.Screen(n + 100, name) for n, name in enumerate(names, 1)]
    assert said(old, new, micro=True, file=Path("old.mgp")) == [
        '"Settings", "Machine Mode", "Recipes", "Service" and "Drives" have a password in old.mgp. The new '
        "screens have none."
    ]


@pytest.mark.parametrize("micro", [True, False])
def test_has_for_a_password_and_may_for_an_unknown_byte(micro: bool) -> None:
    settings = [locked(), locked(at=10), locked(locked(), at=10), page_settings(15)]
    old = [objects.Screen(n, f"S{n}", settings=each) for n, each in enumerate(settings, 1)]
    new = [objects.Screen(n, f"S{n}") for n in range(1, 5)]
    assert said(old, new, micro=micro) == [
        '"S1" and "S3" have a password in old.eap9. The new screens have none.',
        '"S2" may have a password in old.eap9. The new screen has none.',
    ]
    # Another group can open the new screen, so it has a password too.
    other = bytes([0x80, *page_settings(15)[1:]])
    assert said(old[:1], [objects.Screen(1, "S1", settings=other)], micro=micro) == []


def test_popup_windows_without_a_title_are_not_the_same_screen() -> None:
    old = [objects.Screen(7, "", settings=locked())]
    assert said(old, [objects.Screen(8, "")]) == []
    assert said(old, [objects.Screen(7, "")]) == [LOCKED.replace('"Settings"', "Screen 7")]


@pytest.mark.parametrize("micro", [True, False])
def test_a_setting_that_pycmore_reads_is_no_password(micro: bool) -> None:
    known = bytes((0, 80, 3, 0, 5, 4, 0, 0, 0, 0, 0))
    # A background screen in a file of the EA9 editor, with a button for a popup window and a trend.
    known = known if micro else bytes((0, 15, 3, 0, 7, 4, 0, 2, 0, 1, 0))
    assert (
        said([objects.Screen(1, "Main", settings=known)], [objects.Screen(1, "Main")], micro=micro)
        == []
    )


def test_a_folder_of_pull_says_nothing() -> None:
    assert said([SETTINGS], [objects.Screen(5, "Settings")], file=None) == []


# An object

HAS = "{} has {} in old.eap9. The new one does not."
NEW = "PushButton 'New' on screen 1"


@pytest.mark.parametrize(
    ("old", "expected"),
    [
        (pressed("Old", password=True), "a password"),
        (pressed("Old", extra=(INTERLOCK,)), "an interlock"),
        (pressed("Old", press_delay=True, press_delay_seconds=2.0), "a press delay"),
        (
            pressed("Old", password=True, extra=(INTERLOCK,), press_delay=True),
            "a password, an interlock and a press delay",
        ),
        (pressed("Old", "a", password=True), "a password"),
        # The switch is off, so the other settings do nothing.
        (pressed("Old", press_delay_seconds=2.0), None),
        (pressed("Old", extra=(Property(0x13ED, False),)), None),
        (pressed("Old", release_delay=True, release_delay_seconds=2.0), None),
        # The master password does nothing without a password.
        (pressed("Old", extra=(Property(0x141C, True),)), None),
        # Another tag, and another kind.
        (pressed("Old", "B", password=True), None),
        (replace(ChangeScreen("Old", Rect(0, 0, 9, 9), screen=2), extra=(PASSWORD,)), None),
    ],
)
def test_an_object_with_the_same_tag_and_the_same_kind(old: Any, expected: str | None) -> None:
    found = said(
        [objects.Screen(1, "Main", (old,))], [objects.Screen(1, "Main", (pressed("New"),))]
    )
    assert found == ([HAS.format(NEW, expected)] if expected else [])


@pytest.mark.parametrize("on_screen", [objects.Screen(2, "Other"), objects.Screen(101, "Main 2")])
def test_an_object_on_another_screen_says_nothing(on_screen: objects.Screen) -> None:
    old = objects.Screen(1, "Main", (pressed("Old", password=True),))
    assert said([old], [replace(on_screen, objects=(pressed("New"),))]) == []


def test_an_object_that_has_the_protection_too_says_nothing() -> None:
    old = pressed("Old", press_delay=True, press_delay_seconds=2.0, extra=(INTERLOCK,))
    new = [objects.Screen(1, "Main", (pressed("New", press_delay=True, press_delay_seconds=1.0),))]
    assert said([objects.Screen(1, "Main", (old,))], new) == [HAS.format(NEW, "an interlock")]
    assert said([objects.Screen(1, "Main", (old,))], [objects.Screen(1, "Main", (old,))]) == []


def test_two_buttons_with_one_tag() -> None:
    """The one that looks like the old one counts. If it is gone, the other one does not take its place."""
    on = pressed("On", action=ButtonAction.SET_ON, press_delay=True, press_delay_seconds=2.0)
    off = pressed("Off", action=ButtonAction.SET_OFF)
    plain = replace(on, press_delay=False, press_delay_seconds=None)
    old = [objects.Screen(1, "Main", (on, off))]
    assert said(old, [objects.Screen(1, "Main", (off, on))]) == []
    assert said(old, [objects.Screen(1, "Main", (off,))]) == []
    who = "PushButton 'On' on screen 1"
    assert said(old, [objects.Screen(1, "Main", (off, plain))]) == [
        HAS.format(who, "a press delay")
    ]


def test_one_button_that_replaces_two() -> None:
    on = pressed("On", action=ButtonAction.SET_ON, press_delay=True, press_delay_seconds=2.0)
    off = pressed("Off", action=ButtonAction.SET_OFF, password=True)
    old = [objects.Screen(1, "Main", (on, off))]
    toggle = pressed("New", action=ButtonAction.TOGGLE)
    assert said(old, [objects.Screen(1, "Main", (toggle,))]) == [
        HAS.format(NEW, "a password and a press delay")
    ]
    # One of the two is gone, and the other one does what it did.
    assert said(old, [objects.Screen(1, "Main", (off,))]) == []
    small = replace(off, name="New", rect=Rect(0, 0, 60, 60), password=False)
    assert said(old, [objects.Screen(1, "Main", (small,))]) == [HAS.format(NEW, "a password")]


def test_an_object_that_did_the_same_without_a_password() -> None:
    """The old screen already had the plain button, so the new one gives nobody more than before."""
    secret, plain = pressed("Secret", password=True), pressed("Plain", on=Caption("Go"))
    looks_like_plain, looks_like_both = replace(plain, name="New"), pressed("New")
    for old in ((secret, plain), (plain, secret)):
        assert (
            said([objects.Screen(1, "Main", old)], [objects.Screen(1, "Main", (looks_like_plain,))])
            == []
        )
    twin = replace(secret, name="Twin", password=False)
    for old in ((secret, twin), (twin, secret)):
        # Nothing tells which of the two is gone.
        assert said(
            [objects.Screen(1, "Main", old)], [objects.Screen(1, "Main", (looks_like_both,))]
        ) == [HAS.format(NEW, "a password")]


def test_objects_without_a_tag_must_do_the_same() -> None:
    rect = Rect(10, 10, 90, 50)
    saver = ActiveScreenSaver("Old", rect, password=True)
    german = SetLanguage("Old", rect, language_index=1, password=True)
    old = [objects.Screen(1, "Main", (saver, german))]
    others = (IncDecHour("Hour", rect), SetLanguage("English", rect, language_index=0))
    assert said(old, [objects.Screen(1, "Main", others)]) == []
    same = (ActiveScreenSaver("Saver", rect), SetLanguage("German", rect, language_index=1))
    assert said(old, [objects.Screen(1, "Main", same)]) == [
        HAS.format("ActiveScreenSaver 'Saver' on screen 1", "a password"),
        HAS.format("SetLanguage 'German' on screen 1", "a password"),
    ]


@pytest.mark.parametrize(("target", "warned"), [(105, True), (5, True), (6, False)])
def test_a_button_for_another_screen(target: int, warned: bool) -> None:
    """The screens of a C-more Micro get other numbers in a script, and the button still opens the same screen."""
    rect = Rect(10, 10, 90, 50)
    old = ChangeScreen("Old", rect, screen=5, extra=(PASSWORD,))
    new = [
        objects.Screen(1, "Main", (ChangeScreen("New", rect, screen=target),)),
        objects.Screen(105, "Settings"),
    ]
    found = said([objects.Screen(1, "Main", (old,)), objects.Screen(5, "Settings")], new)
    assert found == [HAS.format("ChangeScreen 'New' on screen 1", "a password")] * warned


def test_the_settings_that_protect() -> None:
    names = {
        path
        for cls in _classes()
        for path in (prop.path for prop in cls.SETTINGS)
        if protection_of(path)
    }
    assert names == {"password", "press_delay", "press_delay_seconds"}


def _classes() -> list[Any]:
    from pycmore.ea9.kinds import CLASSES

    return [*CLASSES.values()]


# The text


@pytest.mark.parametrize("micro", [True, False])
def test_the_text_says_what_helps(micro: bool) -> None:
    old = pressed("Old", password=True, press_delay=True, extra=(INTERLOCK,))
    target = ProjectDevices(
        "old",
        micro,
        {},
        file=Path("old.x"),
        screens=(objects.Screen(1, "Main", (old,), settings=locked()),),
    )
    found = [
        *protection_warnings([objects.Screen(1, "Main", (pressed("New"),))], target, micro=micro)
    ]
    lines = short_text(found, ("", "")).split("\n")
    assert [line.split(": ", 1)[1] for line in lines if ": access  " in line] == [
        'access  "Main" has a password in old.x. The new screen has none.',
        f"access  {NEW} has a password, an interlock and a press delay in old.x. The new one does not.",
    ]
    advice = " ".join(" ".join(lines).split())
    program = "C-more Micro" if micro else "C-more"
    assert advice.count(f"Set each password again in {program} after the import.") == 1
    assert 'Pass password="Managers" to Screen to keep it.' in advice
    assert "pycmore writes no interlock." in advice
    assert ("pass press_delay=" in advice) == (not micro)


@pytest.mark.parametrize(
    ("groups", "advice"),
    [
        ((1, 1), 'Pass password="Managers" to each Screen to keep them.'),
        ((3, 3), 'Pass password=["Managers", "Engineers"] to each Screen to keep them.'),
        ((1, 128), "Pass password= with its old groups to each Screen to keep them."),
    ],
)
def test_the_advice_for_several_screens(groups: tuple[int, int], advice: str) -> None:
    new = [objects.Screen(1, "One"), objects.Screen(2, "Two")]
    old = [
        replace(each, settings=page_settings(15, PasswordGroups(n)))
        for each, n in zip(new, groups, strict=True)
    ]
    target = ProjectDevices("old", True, {}, file=Path("old.mgp"), screens=tuple(old))
    (found,) = protection_warnings(new, target, micro=True)
    assert flaw_of(found.text).advice[0] == advice


def _with_windows(**main: Any) -> tuple[objects.Screen, ...]:
    """Return a screen, a window over it, and a window over that window. *main* is for the screen."""
    with Panel(PANEL_7IN) as hmi:
        with Screen(1, "Main", **main):
            screen_button("Setup", to="Setup")
        with Popup(2, "Setup", tag="Show_Setup"):
            screen_button("More", to="More")
        with Popup(3, "More", tag="Show_More"):
            text("Here")
    return hmi.screens


@pytest.mark.filterwarnings("ignore::pycmore.screens.LayoutWarning")
@pytest.mark.parametrize("number", [2, 3])
def test_a_window_needs_the_password_on_the_screens_that_open_it(number: int) -> None:
    """In C-more 9.03, a window opens without a password, also if its screen has a group."""
    new = _with_windows()
    settings = page_settings(15, PasswordGroups.MANAGERS)
    old = tuple(replace(each, settings=settings) if each.number == number else each for each in new)
    target = ProjectDevices("old", True, {}, file=Path("old.eap9"), screens=old)
    (found,) = protection_warnings(new, target, micro=False)
    assert flaw_of(found.text).kind == "access"
    assert flaw_of(found.text).advice == (
        "C-more 9.03 opens a window without a password.",
        'Pass password="Managers" to each Screen that opens the window.',
        "The start screen opens without one too, so open the window from another screen.",
    )
    kept = _with_windows(password="Managers")
    assert [*protection_warnings(kept, target, micro=False)] == []
    # Another screen without a password opens the window too.
    window = ShowPopupWindow("PW", Rect(0, 0, 90, 90), tag="A", screen=number)
    other = objects.Screen(9, "Other", (window,), panel=PANEL_7IN)
    assert len([*protection_warnings((*kept, other), target, micro=False)]) == 1


def test_two_windows_that_open_each_other_have_no_password() -> None:
    new = [
        objects.Screen(
            n, title, (ShowPopupWindow("PW", Rect(0, 0, 90, 90), tag="A", screen=3 - n),)
        )
        for n, title in ((1, "One"), (2, "Two"))
    ]
    old = [replace(new[0], settings=page_settings(15, PasswordGroups.GENERAL)), new[1]]
    target = ProjectDevices("old", True, {}, file=Path("old.eap9"), screens=tuple(old))
    assert len([*protection_warnings(new, target, micro=False)]) == 1
    # Each screen that opens them has a password.
    new = [replace(each, settings=page_settings(15, PasswordGroups.GENERAL)) for each in new]
    assert not [*protection_warnings(new, target, micro=False)]


@pytest.mark.parametrize("same_label", [False, True])
def test_no_object_is_left_out_of_the_text(same_label: bool) -> None:
    """The buttons are from one line of a loop, and there are more than the 10 lines of another kind."""
    with Panel(PANEL_7IN, tags=[PLC.tag(f"T{n}", f"C{n}") for n in range(1, 13)]) as hmi:
        for page in (1, 2):
            with Screen(page, f"Page {page}"), grid(columns=3):
                for n in range(6 * page - 5, 6 * page + 1):
                    button("Go" if same_label else f"Go {n}", tag=f"T{n}", action="set_on")
    old = [
        replace(each, objects=tuple(replace(obj, password=True) for obj in _buttons(each)))
        for each in hmi.screens
    ]
    target = ProjectDevices("old", False, {}, file=Path("old.eap9"), screens=tuple(old))
    text = short_text(protection_warnings(hmi.screens, target, micro=False), ("", ""))
    assert "more like these" not in text
    if same_label:
        assert text.count(
            'access  "Go" has a password in old.eap9. The new one does not. (11 more like it)'
        )
    else:
        assert text.count(": access  ") == 12
        assert all(f'access  "Go {n}" has a password' in text for n in range(1, 13))


def _buttons(page: objects.Screen) -> list[Any]:
    return [obj for obj in page.objects if isinstance(obj, PushButton)]


# The files


def _old_micro(path: Path) -> Path:
    """Write a project with a screen that has a password."""
    with Panel(PANEL_EA3_4IN, tags=TAGS) as hmi:
        with Screen(1, "Main"):
            screen_button("Settings", to=2)
        with Screen(2, "Settings"):
            button("Go", tag="A", action="set_on")
    main, settings = hmi.screens
    write_micro(path, [main, replace(settings, settings=locked(settings.settings))], TAGS)
    return path


def _caught(call: Callable[[], Any]) -> list[str]:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        call()
    return [each for each in whole_texts(caught) if " in old." in each]


@windows
def test_write_micro_warns_and_writes_the_same_file(tmp_path: Path) -> None:
    old = _old_micro(tmp_path / "old.mgp")
    with Panel(PANEL_EA3_4IN, tags=TAGS) as hmi, Screen(102, "Settings"):
        button("Go", tag="A", action="set_on")
    found = _caught(lambda: write_micro(tmp_path / "new.mgp", hmi, workspace=old))
    assert found == [
        '"Settings" has a password in old.mgp. The new screen has none. Pass password="Managers" to Screen to '
        "keep it. Without a password, anyone at the panel can open the screen."
    ]
    # The script can choose other groups.
    with (
        Panel(PANEL_EA3_4IN, tags=TAGS) as hmi,
        Screen(102, "Settings", password=["Engineers", "General"]),
    ):
        button("Go", tag="A", action="set_on")
    assert _caught(lambda: write_micro(tmp_path / "kept.mgp", hmi, workspace=old)) == []
    with Panel(PANEL_EA3_4IN, tags=TAGS) as hmi, Screen(103, "Service"):
        button("Go", tag="A", action="set_on")
    assert _caught(lambda: write_micro(tmp_path / "other.mgp", hmi, workspace=old)) == []


@windows
@pytest.mark.parametrize(
    ("file", "read", "write", "size"),
    [
        (EA9_PASSWORD, read_ea9, write_ea9, PANEL_7IN),
        (MICRO_PASSWORD, read_micro, write_micro, PANEL_EA3_4IN),
    ],
    ids=["ea9", "micro"],
)
def test_a_password_that_the_editor_saved(
    tmp_path: Path, file: Path, read: Any, write: Any, size: Any
) -> None:
    """In the fixtures, the group Managers can open the screen Settings, and Main has no password."""
    old = tmp_path / f"old{file.suffix}"
    copyfile(file, old)
    blank = page_settings(15)
    assert {s.title: s.settings for s in read(old).screens} == {
        "Settings": bytes([1, *blank[1:]]),
        "Main": blank,
    }
    with Panel(size) as hmi:
        for number, title in ((108, "Settings"), (104, "Main")):
            with Screen(number, title):
                text("Hello")
    found = _caught(lambda: write(tmp_path / f"new{file.suffix}", hmi, workspace=old))
    assert [each.partition(" Pass ")[0] for each in found] == [
        f'"Settings" has a password in {old.name}. The new screen has none.'
    ]


@windows
def test_a_screen_from_the_old_project_keeps_its_settings(tmp_path: Path) -> None:
    old = _old_micro(tmp_path / "old.mgp")
    project = read_micro(old)
    new = tmp_path / "new.mgp"
    assert _caught(lambda: write_micro(new, project.screens, project.tags, workspace=old)) == []
    assert read_micro(new).screens[1].settings == project.screens[1].settings


@windows
def test_the_filters_of_the_user_work(tmp_path: Path) -> None:
    old, new = _old_micro(tmp_path / "old.mgp"), tmp_path / "new.mgp"
    with Panel(PANEL_EA3_4IN, tags=TAGS) as hmi, Screen(102, "Settings"):
        button("Go", tag="A", action="set_on")
    with warnings.catch_warnings():
        warnings.simplefilter("error", LayoutWarning)
        with pytest.raises(LayoutWarning, match=r"access  \"Settings\" has a password"):
            write_micro(new, hmi, workspace=old)
    assert not new.exists()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        warnings.simplefilter("ignore", LayoutWarning)
        write_micro(new, hmi, workspace=old)
    assert new.exists() and not caught


@windows
@pytest.mark.filterwarnings("ignore::pycmore.screens.LayoutWarning")
def test_write_ea9_says_that_an_object_has_a_password(tmp_path: Path) -> None:
    """In the project that the EA9 editor saved, two buttons of screen 2 have a password and two a press delay."""
    old = tmp_path / "old.eap9"
    copyfile(FIELDS, old)
    project = read_ea9(old)
    buttons = [obj for obj in project.screens[1].objects if isinstance(obj, PushButton)]
    tags = [obj.tag for obj in buttons]
    with Panel(PANEL_7IN, tags=project.tags) as hmi, Screen(2, "Buttons"):
        for tag in tags:
            button(str(tag), tag=tag, press_delay=2 if tag == tags[1] else None)
    found = _caught(lambda: write_ea9(tmp_path / "new.eap9", hmi, workspace=old))
    has = [protections(obj) for obj in buttons]
    assert has[1] == {"a press delay"}
    assert len(found) == sum(map(bool, has)) - 1
    for tag, each in zip(tags, has, strict=True):
        lines = [line for line in found if f"({tag})" in line]
        assert len(lines) == (bool(each) and tag != tags[1])
        assert all(f"has {kind} in old.eap9" in line for line in lines for kind in each)
    assert _caught(lambda: write_ea9(tmp_path / "new.eap9", hmi)) == []


@windows
def test_a_project_whose_screens_pycmore_cannot_read(tmp_path: Path) -> None:
    """The writer needs only the tags of the project, so it says so and writes the file."""
    old = _old_micro(tmp_path / "old.mgp")
    project = parse_container(old.read_bytes(), MICRO)
    # The type of the first object is no name of C-more Micro.
    names = "Tx".encode("utf-16-le"), "Qx".encode("utf-16-le")
    first, *others = project.screens
    broken = replace(project, screens=(first.replace(*names, 1), *others))
    old.write_bytes(format_container(broken, MICRO))
    with Panel(PANEL_EA3_4IN, tags=TAGS) as hmi, Screen(102, "Settings"):
        text("Hello")
    new = tmp_path / "new.mgp"
    with pytest.warns(LayoutWarning) as caught:
        write_micro(new, hmi, workspace=old)
    (found,) = [each for each in whole_texts(caught) if "cannot read the screens" in each]
    assert found.startswith(
        "pycmore cannot read the screens of old.mgp, so it does not know whether"
    )
    assert new.exists()


@windows
def test_a_folder_of_pull_gives_no_warning(tmp_path: Path) -> None:
    folder = tmp_path / "plant"
    pull(folder, "plant.cmpv", project_from_tables(read_tables(FakeDatabase(project_tables()))))
    with Panel(PANEL_7IN) as hmi, Screen(1, "Main"):
        text("Hello")
    assert _caught(lambda: write_ea9(tmp_path / "new.eap9", hmi, workspace=folder)) == []


# The note at the top of a script


NOT_MADE = ", which this script does not make"


def _noted(script: str) -> list[str]:
    """Return the items of the note about the protections, without the type and the name of the screen."""
    note = script.partition("The old project had these.")[2].partition("\n\nSet the passwords")[0]
    return [" ".join(each.split()) for each in note.split("\n- ")[1:]]


@windows
@pytest.mark.parametrize("name", ["old.mgp", "old.eap9"])
def test_the_new_file_of_a_script_has_the_password_groups(tmp_path: Path, name: str) -> None:
    """An editor saved the old project. Neither the script nor its run names a loss."""
    old, micro = tmp_path / name, name.endswith("mgp")
    copyfile(MICRO_PASSWORD if micro else EA9_PASSWORD, old)
    read = read_micro if micro else read_ea9
    assert _run(read(old), tmp_path / "new.py") == ([], 0)
    (new,) = [each for each in tmp_path.glob(f"*{old.suffix}") if each != old]
    found = {each.title: PasswordGroups.of(each.settings).names for each in read(new).screens}
    assert found == {"Settings": ["Managers"], "Main": []}


@windows
@pytest.mark.filterwarnings("ignore::pycmore.screens.LayoutWarning")
def test_a_run_of_the_script_names_the_screens_that_got_another_title(tmp_path: Path) -> None:
    made, old = old_micro_project.project(), tmp_path / "old.mgp"
    # Byte 10 is one that pycmore does not know, so the note says "maybe" for the last two screens.
    pages = [
        replace(each, settings=locked(each.settings, at=0 if each.number < 4 else 10))
        for each in made.screens
    ]
    write_micro(old, pages, made.tags.values())
    path = tmp_path / "new.py"
    script = _script(read_micro(old), path)
    assert _noted(script) == [
        'screen 104 "RECIPE": maybe a password of the screen',
        'screen 105 "NOTES": maybe a password of the screen',
    ]
    assert script.count('password="Managers"') == 3
    # A user can take the argument out, and the run then names the three screens too.
    path.write_text(re.sub(r',\s+password="Managers"', "", script), encoding="utf-8")
    # The run says what the comment about workspace= promises.
    said_of_run = " ".join(script.partition("# workspace= names")[2].replace("#", " ").split())
    assert "Only with the old project file does a run name the protections" in said_of_run
    sure, unsure = _caught(lambda: runpy.run_path(str(path)))
    assert sure.startswith(
        '"SCR1" (now "MIXER 3"), "HEATER" and "SERVICE" have a password in old.mgp. '
    )
    assert unsure.startswith('"RECIPE" and "NOTES" may have a password in old.mgp. ')


@windows
def test_a_run_of_the_script_names_the_objects_of_its_note(tmp_path: Path) -> None:
    """The fixture has a password on objects of each type that can have one."""
    old = tmp_path / "old.eap9"
    copyfile(FIELDS, old)
    noted, count = _run(read_ea9(old), tmp_path / "new.py")
    assert len(noted) > 20 and count == len([each for each in noted if NOT_MADE not in each])


@windows
def test_the_note_names_each_object_that_loses_a_protection(tmp_path: Path) -> None:
    """The script cannot make some of them, such as the three buttons on the screen Recipe."""
    old = read_ea9(FIELDS)
    noted = _noted(_script(old, tmp_path / "new.py"))
    found = [re.match(r'screen (\d+) "\w+", (\w+) "([^"]+)"(.*?): (.+)', each) for each in noted]
    named = {(int(m[1]), m[3]): (m[4], m[5]) for m in found if m}
    assert len(named) == len(noted)
    left = dict(named)
    for page in old.screens:
        for obj in page.objects:
            # The note has the text of an object, or its name if it has none.
            fields = (prop.path for prop in getattr(obj, "SETTINGS", ()))
            texts = {first_text(get_field(obj, path)) for path in fields if path.endswith("text")}
            keys = [(page.number, each) for each in {obj.name, *texts}]
            note = next((left.pop(key) for key in keys if key in left), None)
            # The script writes a press delay, so only an object that it does not make loses one.
            if "a password" in protections(obj) or (note and NOT_MADE in note[0]):
                assert note, obj.name
                assert set(note[1].split(", ")) >= {
                    f"{each} was True" for each in protecting(obj)
                } - (set() if note[0] else {"press_delay was True"})
            else:
                assert note is None, obj.name
    assert left == {}
    recipes = {name: why for (number, name), (why, _) in named.items() if number == 21}
    assert len(recipes) == 3 and set(recipes.values()) == {NOT_MADE}
    delays = {key for key, (_, had) in named.items() if "press_delay was True" in had}
    assert delays == {(3, "Switch 2"), (25, "label.text 20"), (26, "label.text 20")}


@pytest.mark.parametrize("micro", [True, False])
def test_the_note_names_an_object_whose_type_pycmore_does_not_know(micro: bool) -> None:
    def raw(x: int, setting: Property) -> RawObject:
        name, kind = Property(0x61F6, f"K{x}"), "TxKeyButton" if micro else "KeyButton"
        return RawObject(ObjectRecord(kind, (x, 10, x + 80, 60), (name, setting)))

    settings = PASSWORD, Property(0x13B9, True), Property(0x141B, False)
    keys = tuple(raw(100 * n, setting) for n, setting in enumerate(settings))
    size = PANEL_EA3_4IN if micro else PANEL_7IN
    pages = (objects.Screen(1, "Main", keys, panel=size),)
    old = ScreenProject(size, pages, {}, (), path=Path("old.mgp" if micro else "old.eap9"))
    where = f'screen {101 if micro else 1} "Main"'
    assert _noted(made_script(old).text) == [
        f'{where}, KeyButton "K0"{NOT_MADE}: it had a password',
        f'{where}, KeyButton "K100"{NOT_MADE}: it had a press delay',
    ]


@windows
def test_a_run_names_an_object_that_the_user_made_by_hand() -> None:
    (page,) = [each for each in read_ea9(FIELDS).screens if each.title == "Recipe"]
    by_hand = [replace(obj, name="New", password=False) for obj in page.objects[:1]]
    assert said([page], [replace(page, objects=())]) == []
    (found,) = said([page], [replace(page, objects=tuple(by_hand))])
    assert found.endswith(" has a password in old.eap9. The new one does not.")


@windows
def test_the_printed_text_names_each_object_of_the_note(tmp_path: Path) -> None:
    old = tmp_path / "old.eap9"
    copyfile(FIELDS, old)
    noted = _noted(_script(read_ea9(old), tmp_path / "new.py"))
    noted = [each for each in noted if NOT_MADE not in each]
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        runpy.run_path(str(tmp_path / "new.py"))
    whole = re.compile(
        r"Screen (\d+) .*? from (\w+)(.*?) at .*new\.py:(\d+): The old one has a password"
    )
    calls = [found.groups() for each in whole_texts(caught) if (found := whole.match(each))]
    in_note = [re.match(r'screen (\d+) "\w+", (\w+)', each) for each in noted]
    assert Counter(call[:2] for call in calls) == Counter(
        each and each.groups() for each in in_note
    )
    # A button is shown by its text, and an object without one by its function and its tag.
    shown = re.findall(r"new\.py:(\d+): access +(.+?) has a password", printed(caught))
    names = {line: name for line, name in shown}
    assert len(calls) == len(noted) == 24
    for _, function, name, line in calls:
        assert names.get(line, "missing") in f"{function}{name}"


def printed(caught: list[warnings.WarningMessage]) -> str:
    """Return what Python prints for *caught*."""
    return "\n".join(str(each.message) for each in caught)


def _run(project: ScreenProject, path: Path) -> tuple[list[str], int]:
    """Write the script of *project* to *path* and run it. Return its note, and how many warnings the run gives."""
    text = _script(project, path)
    return _noted(text), len(_caught(lambda: runpy.run_path(str(path))))


def _script(project: ScreenProject, path: Path) -> str:
    """Write the script of *project* to *path* with its pictures, and return its text."""
    script = made_script(project, target=path)
    path.write_text(script.text, encoding="utf-8")
    script.save_pictures()
    return script.text


def test_the_note_leaves_out_an_interlock_that_is_off() -> None:
    rect = Rect(10, 100, 90, 50)
    off = PushButton("Go", rect, tag="A", extra=(Property(0x13ED, False),))
    on = replace(off, extra=(INTERLOCK,))
    for obj, expected in ((off, 0), (on, 1)):
        pages = (objects.Screen(1, "Main", (obj,), panel=PANEL_7IN),)
        project = ScreenProject(PANEL_7IN, pages, {"A": TAGS[0]}, (), path=Path("old.eap9"))
        assert made_script(project).text.count("INTERLOCK was True") >= expected
        assert ("The old project had these." in made_script(project).text) == bool(expected)
