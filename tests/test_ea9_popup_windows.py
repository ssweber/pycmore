"""Tests of `ShowPopupWindow` and `popup`.

The table of settings has no labels for a `ShowPopupWindow`, so `FIELDS` has the editor's names of its
properties instead.
"""

from __future__ import annotations

import re
import sys
import xml.etree.ElementTree as ElementTree
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import build
from pycmore.ea9._calls import KINDS
from pycmore.ea9._object import Caption
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import ButtonAction
from pycmore.ea9.build import (
    PANEL_4IN,
    PANEL_7IN,
    PANEL_EA3_4IN,
    PLANT_DARK,
    PLANT_LIGHT,
    alarm_list,
    box,
    button,
    lamp,
    numeric_display,
    numeric_entry,
    panel,
    picture_button,
    popup,
    recipe_button,
    row,
    screen,
    screen_button,
    screen_list,
    stack,
    switch,
    text,
    title_bar,
    when,
)
from pycmore.ea9.kinds import (
    ChangeScreen,
    NumericEntry,
    PushButton,
    ShowPopupWindow,
    StaticText,
    WindowType,
)
from pycmore.ea9.objects import Screen
from pycmore.ea9.project import write_ea9
from pycmore.tags import Tag, TagDataType

from .ea9_reports import report
from .ea9_types import (
    RECT,
    check_field,
    check_fields_are_complete,
    check_round_trip,
    check_settings,
)
from .test_ea9_decimals import HIGH, LOW, in_file
from .test_ea9_feel import PICTURES

FIELDS = [
    ("name", "Other", "NAME"),
    ("tag", "tag1", "TRIGGERTAGID"),
    ("screen", 7, "SCREENNUMBER"),
    ("window_type", 1, "WINDOWTYPE"),
    ("frame_color", 101, "FRAMECOLOR"),
    ("hidden", True, "HIDE"),
    ("locked", True, "LOCK"),
    ("description", "About", "DESCRIPTION"),
]
FILE = PICTURES[0]
STOP: dict[str, Any] = {"tag": "Stop", "role": "stop"}
SIZES = pytest.mark.parametrize("size", [PANEL_7IN, PANEL_4IN], ids=["7", "4"])


# ---------------------------------------------------------------- the dataclass


def test_every_field_has_a_row() -> None:
    check_fields_are_complete(ShowPopupWindow, FIELDS)


@pytest.mark.parametrize(("path", "value", "label"), FIELDS)
def test_a_field_writes_the_property_of_its_name(path: str, value: Any, label: str) -> None:
    check_field(ShowPopupWindow, path, value, label)


def test_the_settings_agree_with_the_table() -> None:
    without = {
        "DISPLAYFRAME", "EXTENSION", "SHOWTITLEBAR", "REMOTE", "INTERLOCKICON", "INTERLOCKDEFAULT",
        "SIZEICON", "MOVEENABLED", "SIZEORIGIN", "INTERLOCKTAGID", "TEXTCOLOR", "BACKGROUNDCOLOR",
        "TEXTBACKEFFECT", "REMOTEINTERVAL", "SCREENNAME", "TITLETEXT", "IPADDRESS",
    }  # fmt: skip
    check_settings(ShowPopupWindow, without)


def test_an_object_reads_back_as_it_was_written() -> None:
    check_round_trip(ShowPopupWindow, FIELDS)


@pytest.mark.parametrize(
    ("fields", "problem"),
    [
        ({"tag": "Show"}, "screen is None. Pass the number of the screen"),
        ({"tag": "Show", "screen": 5}, "screen is 5. There is no screen with that number"),
        ({"screen": 1}, "tag is None. Pass a Discrete tag."),
    ],
)
def test_write_ea9_refuses_a_window_that_cannot_open(
    fields: dict[str, Any], problem: str, tmp_path: Path
) -> None:
    window = ShowPopupWindow("W", RECT, **fields)
    with pytest.raises(ValueError, match=re.escape(problem)):
        write_ea9(tmp_path / "a.eap9", [Screen(1, "One", (window,))], [bit("Show")])


# ---------------------------------------------------------------- what popup() adds


def bit(name: str) -> Tag:
    return Tag(name, TagDataType.DISCRETE)


def windows(hmi: Any, number: int) -> dict[int, ShowPopupWindow]:
    """Return the windows on the screen *number*, by the number of the screen that they show."""
    (page,) = [page for page in hmi.screens if page.number == number]
    return {obj.screen: obj for obj in page.objects if isinstance(obj, ShowPopupWindow)}


def test_a_popup_has_every_argument() -> None:
    with panel(PANEL_7IN) as hmi:
        with screen(1, "Pumps"):
            pass
        with popup(
            101,
            "Pump 1",
            tag="Show",
            over="Pumps",
            modal=False,
            close="Done",
            at=(200, 50, 402, 302),
            gap=30,
            padding=20,
        ):
            box(name="First")
            box(name="Second")
    assert windows(hmi, 1) == {
        101: ShowPopupWindow(
            "PW_101",
            Rect(200, 110, 402, 302),  # `at` counts from the lower edge of the title bar.
            tag="Show",
            screen=101,
            window_type=WindowType.MODELESS,
            frame_color=PLANT_LIGHT.title.back,
            hidden=True,
        )
    }
    objects: Any = hmi.screens[1].objects
    page, bar, title, close, first, second = objects
    assert (hmi.screens[1].number, hmi.screens[1].title) == (101, "Pump 1")
    assert (page.rect, bar.rect) == (Rect(0, 0, 400, 300), Rect(0, 0, 400, 60))
    assert title.content.text == "Pump 1"
    secondary, font = PLANT_LIGHT.secondary, PLANT_LIGHT.with_fonts().button_font
    words = Caption("Done", secondary.text, secondary.back, font=font)
    assert close == PushButton(
        "PB_Close",
        Rect(312, 0, 88, 60),
        frame=PLANT_LIGHT.frame,
        tag="Show",
        action=ButtonAction.SET_OFF,
        on=words,
        off=words,
    )
    assert (first.rect.x, first.rect.y) == (20, 80)
    assert second.rect.y == first.rect.bottom + 30


@SIZES
def test_a_window_is_as_large_as_its_objects_need_and_in_the_middle(size: Any) -> None:
    with panel(size) as hmi:
        with screen(1, "Pumps"):
            screen_button("Pump 1", to="Pump 1")
        with popup(101, "Pump 1", tag="Show"):
            with row():
                numeric_display("Speed", tag="Speed", width=200, height=100)
                numeric_display("Hours", tag="Hours", width=200, height=100)
    assert hmi.warnings == ()
    pad = 8 if size.small else 16
    # The two numbers with the gap and the padding, the title bar and the line around the window.
    width, height = 400 + 3 * pad + 2, 60 + 100 + 2 * pad + 2
    room = size.height - 60
    x, y = (size.width - width) // 2, 60 + (room - height) // 2
    assert windows(hmi, 1)[101].rect == Rect(x, y, width, height)


def window_of(fill: Callable[[], Any], size: Any = PANEL_7IN, **options: Any) -> Rect:
    with panel(size) as hmi:
        with screen(1, "Pumps"):
            pass
        with popup(101, "W", tag="Show", over=1, **options):
            fill()
    assert hmi.warnings == ()
    return windows(hmi, 1)[101].rect


@SIZES
def test_a_list_needs_a_width_of_its_own_or_of_the_window(size: Any) -> None:
    def fill(options: dict[str, Any], width: int | None = None) -> None:
        with screen(1, "Pumps"):
            pass
        with popup(101, "W", tag="Show", over=1, **options):
            alarm_list(height=180, width=width)

    errors, warnings = said(lambda: fill({}), size)
    assert not errors
    assert any("Make the list at least" in warning for warning in warnings)
    assert said(lambda: fill({"width": size.width}), size) == ([], [])
    assert said(lambda: fill({}, size.width - 40), size) == ([], [])


def test_an_object_with_at_has_room_in_the_window() -> None:
    rect = window_of(lambda: box(at=(100, 50, 200, 100)))
    assert (rect.width, rect.height) == (302, 60 + 150 + 2)


def test_a_long_title_and_a_long_word_on_the_button_make_the_window_wider() -> None:
    narrow = window_of(box).width
    assert window_of(box, close="Close the window").width > narrow
    with panel(PANEL_7IN) as hmi:
        with screen(1, "Pumps"):
            pass
        with popup(101, "The first pump of the north line", tag="Show", over=1):
            box()
    assert hmi.warnings == ()
    assert windows(hmi, 1)[101].rect.width > narrow


def test_width_and_height_are_those_of_the_window() -> None:
    rect = window_of(box, width=500, height=300)
    assert (rect.width, rect.height) == (500, 300)


def test_the_theme_sets_the_color_of_the_line() -> None:
    with panel(PANEL_7IN, PLANT_DARK) as hmi:
        with screen(1, "Pumps"):
            pass
        with popup(101, "W", tag="Show", over=1):
            box()
    assert windows(hmi, 1)[101].frame_color == PLANT_DARK.title.back


def test_a_title_bar_block_adds_to_the_bar_of_the_window() -> None:
    with panel(PANEL_7IN) as hmi:
        with screen(1, "Pumps"):
            pass
        with popup(101, "W", tag="Show", over=1):
            with title_bar():
                lamp("Runs", tag="Run")
            box()
    objects: Any = hmi.screens[1].objects
    lamp_at, close_at = (obj.rect for obj in objects if obj.name in ("IL_Run", "PB_Close"))
    assert lamp_at.right < close_at.x and lamp_at.bottom <= 60


# ---------------------------------------------------------------- the screens that it opens over


@pytest.mark.parametrize("to", ["Pump 1", 101])
def test_a_screen_button_to_a_popup_turns_its_bit_on(to: Any) -> None:
    def plain(target: Any) -> Any:
        with panel(PANEL_7IN) as hmi:
            with screen(1, "Pumps"):
                screen_button("Pump 1", to=target, visible="Shown", name="Open")
            with popup(101, "Pump 1", tag="Show", over=1):
                box()
            with screen(2, "Other"):
                pass
        (found,) = [obj for obj in hmi.screens[0].objects if obj.name == "Open"]
        return found

    opens, changes = plain(to), plain(2)
    assert isinstance(opens, PushButton) and isinstance(changes, ChangeScreen)
    assert (opens.tag, opens.action) == ("Show", ButtonAction.SET_ON)
    assert opens.on == opens.off == changes.content
    for name in ("rect", "frame", "visibility"):
        assert getattr(opens, name) == getattr(changes, name)


@pytest.mark.parametrize(
    "opener",
    [
        lambda: button("W", tag="Show", action="set_on"),
        lambda: button("W", tag="Show", action="toggle"),
        lambda: switch("W", tag="Show"),
        lambda: recipe_button("W", values={"Show": True, "Speed": 5}),
        lambda: screen_button("W", to=101),
    ],
    ids=["set_on", "toggle", "switch", "recipe_button", "screen_button"],
)
def test_a_window_opens_over_each_screen_with_a_button_for_its_bit(opener: Any) -> None:
    with panel(PANEL_7IN) as hmi:
        with popup(101, "W", tag="Show"):
            box()
        with screen(1, "One"):
            opener()
        with screen(2, "Two"):
            # None of these turns the bit on.
            button("Off", tag="Show", action="set_off")
            recipe_button("Zero", values={"Show": False})
            lamp("Open", tag="Show")
            button("Other", tag="Other", visible="Show")
        with screen(3, "Three"):
            opener()
    assert [bool(windows(hmi, number)) for number in (1, 2, 3)] == [True, False, True]
    assert hmi.warnings == ()


def test_over_names_the_screens() -> None:
    with panel(PANEL_7IN) as hmi:
        with popup(101, "W", tag="Show", over=["Two", 1]):
            box()
        for number, title in enumerate(("One", "Two", "Three"), 1):
            with screen(number, title):
                pass
    assert [bool(windows(hmi, number)) for number in (1, 2, 3)] == [True, True, False]


def test_a_popup_from_a_popup_lies_over_the_screen_and_after_the_first() -> None:
    with panel(PANEL_7IN) as hmi:
        with popup(102, "Second", tag="Show_2"):
            box()
        with popup(103, "Third", tag="Show_3", over="Second"):
            box()
        with popup(101, "First", tag="Show_1"):
            screen_button("Second", to="Second")
        with screen(1, "Pumps"):
            screen_button("First", to="First")
    # The window that opened last must be on top when the operator comes back to the screen.
    assert list(windows(hmi, 1)) == [101, 102, 103]
    assert [windows(hmi, number) for number in (101, 102, 103)] == [{}, {}, {}]


# ---------------------------------------------------------------- errors


def said(fill: Callable[[], Any], size: Any = PANEL_7IN) -> tuple[list[str], list[str]]:
    """Return the errors and the warnings of a panel, each without the start that names the popup."""

    def build_panel() -> None:
        with panel(size, tags=[*map(bit, BITS), Tag("Speed", TagDataType.SIGNED_INT_16)]):
            fill()

    found = report(build_panel)
    start = re.compile(r'^.*?Screen \d+ "[^"]*": (popup\(\) at \S+py:\d+: )?', re.DOTALL)
    clean = [[start.sub("", each) for each in part] for part in found]
    return clean[0], clean[1]


BITS = "Show Show_2 Stop Stop_2 Reset Other Run Run_2".split()


def one_popup(*args: Any, **options: Any) -> Callable[[], None]:
    def fill() -> None:
        with screen(1, "Pumps"):
            pass
        with popup(*args, **options):
            box()

    return fill


@pytest.mark.parametrize(
    ("options", "problem"),
    [
        ({"tag": 5}, "tag is 5. Pass a Tag, or the name of a tag."),
        ({"tag": ""}, "tag is ''. Pass the name of a tag."),
        ({"tag": "Speed"}, "tag is 'Speed', a tag of the type Signed_int_16. Pass a Discrete tag."),
        ({"tag": "Nothing"}, "tag is 'Nothing'. There is no tag with that name in tags."),
        (
            {"tag": Tag("Show", TagDataType.ASCII_STRING, data_count=4)},
            "Two different tags have the name 'Show'.",
        ),
        ({"modal": 1}, "modal is 1. Pass True or False."),
        ({"close": 5}, "close is 5. Pass a string."),
        ({"close": " "}, "Pass a text, or None for a window without this button."),
        ({"over": True}, "over is True. Pass the number or the title of a screen."),
        ({"over": []}, "over is []. Pass the numbers or titles of the screens"),
        ({"over": "pumps"}, "There is no screen with that title. Did you mean 'Pumps'?"),
        ({"over": [1, 9]}, "over is 9. Pass the title or the number of a screen of this panel."),
        ({"over": 101}, "over is 101. That is the popup itself."),
        (
            {"over": None},
            "The window could never open, because no button on a screen turns 'Show' on.",
        ),
        ({"at": (0, 0)}, "at is (0, 0). Pass (x, y, width, height) in whole pixels."),
        ({"at": (0, -5, 200, 200)}, "Pass (x, y, width, height) in whole pixels."),
        ({"at": (0, 0, 200, 200), "width": 90}, "Remove width= and height=."),
        ({"at": (0, 0, 62, 200)}, "Use a width and a height of 63 or more."),
        ({"at": (40000, 0, 200, 200)}, "The window can end at 32707 at most."),
        ({"at": (0, 32600, 200, 200)}, "The window can end at 32707 at most."),
        ({"width": 40000}, "width is 40000. Use a whole number of 63 to 32707."),
        ({"width": "wide"}, "width is 'wide'. Use a whole number of 63 to 32707."),
        ({"height": 62}, "height is 62. Use a whole number of 63 to 32707."),
        ({"gap": -1}, "gap"),
        ({"title": "W\0"}, "title is"),
    ],
)
def test_a_wrong_argument_is_an_error(options: dict[str, Any], problem: str) -> None:
    given = {"title": "W", "tag": "Show", "over": 1} | options
    errors, _ = said(one_popup(101, given.pop("title"), **given))
    assert any(problem in error for error in errors), errors


@pytest.mark.parametrize("options", [{"at": (32000, 0, 707, 200)}, {"height": 32707}])
def test_a_window_at_the_last_position_of_a_project_is_no_error(options: dict[str, Any]) -> None:
    errors, warnings = said(one_popup(101, "W", tag="Show", over=1, **options))
    assert not errors
    assert "Make the window smaller, or move it with at=." in warnings[-1]


@pytest.mark.parametrize("error", [ValueError, KeyboardInterrupt])
def test_the_next_panel_works_after_any_error(
    error: type[BaseException], monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: object) -> None:
        raise error("broken")

    with monkeypatch.context() as patch:
        patch.setattr(build, "add_windows", broken)
        with pytest.raises(error, match="broken"), panel(PANEL_7IN) as hmi:
            one_popup(101, "W", tag="Show", over=1)()
    with pytest.raises(build.LayoutError, match="an error ended it"):
        hmi.save_preview("unused")
    assert said(one_popup(101, "W", tag="Show", over=1)) == ([], [])


def test_two_windows_over_a_screen_need_two_bits() -> None:
    def fill() -> None:
        with screen(1, "Pumps"):
            screen_button("One", to="One")
        for number, title in ((101, "One"), (102, "Two")):
            with popup(number, title, tag="Show"):
                box()

    errors, _ = said(fill)
    assert errors == [
        "tag is 'Show', and the popup 101 opens over screen 1 with the same bit. Give each window its own "
        "bit."
    ]


def test_two_windows_that_open_only_from_each_other_never_open() -> None:
    def fill() -> None:
        with popup(101, "One", tag="Show"):
            screen_button("Two", to="Two")
        with popup(102, "Two", tag="Show_2"):
            screen_button("One", to="One")

    errors, _ = said(fill)
    assert len(errors) == 2 and all("could never open" in error for error in errors)


def test_a_screen_list_cannot_open_a_popup() -> None:
    def fill() -> None:
        with screen(1, "Pumps"):
            screen_list(to=["Pumps", "Pump 1"])
        with popup(101, "Pump 1", tag="Show", over=1):
            box()

    (error,), _ = said(fill)
    assert "to has the popup 101, and a screen_list cannot open a window." in error
    assert "add a screen_button with to=101." in error


def test_a_popup_needs_a_with_statement_and_a_panel() -> None:
    def forgotten() -> None:
        with screen(1, "Pumps"):
            pass
        popup(101, "W", tag="Show", over=1)

    (error,), _ = said(forgotten)
    assert "was never opened" in error and "popup()" in error
    with pytest.raises(build.LayoutError, match="must be called directly inside a panel"):
        with popup(101, "W", tag="Show"):
            pass


def test_a_micro_has_no_window() -> None:
    errors, _ = said(one_popup(101, "W", tag="Nothing"), PANEL_EA3_4IN)
    assert len(errors) == 1
    assert "for C-more Micro. Use a screen with back= instead." in errors[0]


# ---------------------------------------------------------------- warnings


def test_a_window_that_a_momentary_button_opens_closes_at_the_release() -> None:
    def fill(**options: Any) -> None:
        with screen(1, "Pumps"):
            button("Pump 1", tag="Show", **options)
        with popup(101, "W", tag="Show"):
            box()

    errors, (warning,) = said(fill)
    assert not errors
    assert "the window closes when the operator lets go of button " in warning
    assert 'Pass action="set_on" to it.' in warning
    assert said(lambda: fill(action="set_on")) == ([], [])


def test_a_button_on_a_screen_without_the_window_gets_a_warning() -> None:
    def fill(over: Any) -> None:
        with screen(1, "One"):
            pass
        with screen(2, "Two"):
            screen_button("W", to="W")
        with popup(101, "W", tag="Show", over=over):
            box()

    errors, (warning,) = said(lambda: fill(1))
    assert not errors
    assert "is on screen 2, and the window does not open there. Add 2 to over=." in warning
    assert said(lambda: fill([1, 2])) == ([], [])


@pytest.mark.parametrize("modal", [True, False])
@pytest.mark.parametrize(
    ("closer", "closes"),
    [
        (box, False),
        (lambda: button("On", tag="Show", action="set_on"), False),
        (lambda: button("Off", tag="Show", action="momentary_off"), False),
        (lambda: button("Off", tag="Show", action="set_off"), True),
        (lambda: button("Off", tag="Show"), True),
        (lambda: button("Off", tag="Show", action="toggle"), True),
        (lambda: button("Off", tag="Show", action="set_off", visible="Other"), False),
        (lambda: button("Off", tag="Other", action="set_off"), False),
        (lambda: button("Off", tag="Other", lamp="Show", action="set_off"), False),
        (lambda: recipe_button("Yes", values={"Show": False, "Speed": 5}), True),
        (lambda: recipe_button("Yes", values={"Show": True, "Speed": 5}), False),
    ],
)
def test_a_window_that_nothing_closes_gets_a_warning(
    closer: Any, closes: bool, modal: bool
) -> None:
    def fill(**options: Any) -> None:
        with screen(1, "Pumps"):
            screen_button("W", to="W")
        with popup(101, "W", tag="Show", modal=modal, **options):
            closer()

    errors, warnings = said(lambda: fill(close=None))
    assert not errors
    advice = "Leave out close=None, or add a button with tag='Show' and action=\"set_off\""
    assert [advice in each for each in warnings] == [True] * (not closes)
    assert said(fill) == ([], [])


@pytest.mark.parametrize(
    ("at", "modal", "closes"),
    [
        ((16, 0, 160, 80), False, True),  # Beside the window, at the left.
        ((16, 0, 160, 80), True, False),
        ((300, 150, 160, 80), False, False),  # Below the window.
        ((60, 100, 160, 80), False, False),  # The window covers a part of it.
    ],
)
def test_a_button_beside_a_modeless_window_closes_it(at: Any, modal: bool, closes: bool) -> None:
    def fill(**options: Any) -> None:
        with screen(1, "Pumps"):
            button("W", tag="Show", action="toggle", at=at, **options)
        with popup(101, "W", tag="Show", modal=modal, close=None, at=(200, 0, 400, 300)):
            box()

    errors, warnings = said(fill)
    assert not errors
    assert ["over screen 1, there is no button" in each for each in warnings] == [True] * (
        not closes
    )
    # The operator does not always see this one.
    assert len(said(lambda: fill(visible="Other"))[1]) == 1


def test_the_warning_names_each_screen_without_a_button_that_closes_the_window() -> None:
    def fill() -> None:
        for number, action in ((1, "set_on"), (2, "toggle"), (3, "set_on")):
            with screen(number, f"S{number}"):
                button("W", tag="Show", action=action, at=(0, 0, 160, 80))
        with popup(101, "W", tag="Show", modal=False, close=None, at=(200, 0, 400, 300)):
            box()

    errors, (warning,) = said(fill)
    assert not errors
    assert "while the window is open over screen 1 or 3, there is no button" in warning


def test_a_momentary_button_closes_the_window_that_it_opens() -> None:
    def fill() -> None:
        with screen(1, "Pumps"):
            button("W", tag="Show")
        with popup(101, "W", tag="Show", close=None):
            box()

    errors, (warning,) = said(fill)
    assert not errors
    assert "the window closes when the operator lets go" in warning


def test_a_window_past_the_edge_of_the_panel_gets_a_warning() -> None:
    fill = one_popup(101, "W", tag="Show", over=1, at=(700, 0, 300, 200))
    errors, (warning,) = said(fill)
    assert not errors
    assert "the window ends at x = 1000 and y = 260 on screen 1" in warning


def test_objects_that_are_larger_than_the_panel_get_the_usual_warning() -> None:
    def fill() -> None:
        with screen(1, "Pumps"):
            pass
        with popup(101, "W", tag="Show", over=1):
            for n in range(6):
                button(f"B {n}", tag="Other")

    errors, warnings = said(fill)
    assert not errors
    assert any("pixels of height" in warning for warning in warnings)


# ---------------------------------------------------------------- the Stop


def plant(inside: Callable[[], Any] = box, stop: Any = None, **options: Any) -> Any:
    """Return what adds a screen with a Stop at the left edge, and a popup with *inside* over it."""

    def fill() -> None:
        with screen(1, "Pumps"):
            (stop or (lambda: button("Stop", at=(10, 100, 160, 80), **STOP)))()
        with popup(101, "W", tag="Show", over=1, **options):
            inside()

    return fill


def test_a_modal_window_over_a_stop_gets_a_warning() -> None:
    errors, (warning,) = said(plant())
    assert not errors
    assert "while the window is open over screen 1, the operator cannot press button " in warning
    assert (
        'Put a button that does the same into the window, with role="stop" and the same tag, action, values, '
        "press_delay= and visible=. Or pass modal=False." in warning
    )


@pytest.mark.parametrize(
    "fill",
    [
        plant(lambda: button("Stop", **STOP)),
        plant(lambda: picture_button(FILE, **STOP)),
        plant(modal=False),
        plant(stop=lambda: button("Reset", tag="Reset", role="primary")),
        plant(
            lambda: button("Stop", tag="Run", action="set_off", role="stop"),
            stop=lambda: recipe_button("Stop", values={"Run": False}, role="stop"),
        ),
        plant(
            # It also closes the window.
            lambda: recipe_button("Stop", values={"Run": False, "Show": False}, role="stop"),
            stop=lambda: button("Stop", tag="Run", action="set_off", role="stop"),
        ),
        plant(
            lambda: recipe_button("Stop", values={"Run": False, "Show": False}, role="stop"),
            stop=lambda: recipe_button("Stop", values={"Run": False, "Show": False}, role="stop"),
        ),
        plant(
            lambda: recipe_button("All off", values={"Speed": 0, "Run": False}, role="stop"),
            stop=lambda: recipe_button("Stop", values={"Run": False, "Speed": 0}, role="stop"),
        ),
        plant(
            lambda: button("Stop", visible="Run", **STOP),
            stop=lambda: button("Stop", visible="Run", **STOP),
        ),
    ],
    ids=[
        "the same Stop",
        "another look",
        "modeless",
        "no Stop",
        "a recipe",
        "for a recipe",
        "both close the window",
        "two recipes",
        "both hidden",
    ],
)
def test_the_advice_about_a_stop_works(fill: Any) -> None:
    with panel(PANEL_7IN) as hmi:
        fill()
    assert hmi.warnings == ()


STOPS: dict[str, Callable[..., Any]] = {
    "button": lambda **more: button("Stop", **STOP, **more),
    "picture_button": lambda **more: picture_button(FILE, **STOP, **more),
    "button with a lamp": lambda **more: button("Stop", lamp="Run", on="Runs", **STOP, **more),
    "switch": lambda **more: switch("Stop", **STOP, **more),
    "recipe_button": lambda **more: recipe_button("Stop", values={"Stop": 1}, role="stop", **more),
}


@pytest.mark.parametrize("function", STOPS)
def test_a_window_over_a_stop_of_each_function_gets_a_warning(function: str) -> None:
    stop = STOPS[function]
    errors, (warning,) = said(plant(stop=stop))
    assert not errors
    assert f"the operator cannot press {function.partition(' ')[0]} " in warning
    # The same Stop in the window ends the warning.
    assert said(plant(stop, stop)) == ([], [])


def test_the_test_of_the_stops_has_each_function_that_can_be_one() -> None:
    types = set()
    for stop in STOPS.values():
        with panel(PANEL_7IN) as hmi, screen(1, "S"):
            stop()
        types.add(type(hmi.screens[0].objects[-1]))
    assert types == {cls for kind in KINDS.values() for cls in kind.classes if "stop" in cls.ROLES}


def in_a_stack(*fills: Callable[[], Any]) -> Callable[[], None]:
    def fill() -> None:
        with stack():
            for each in fills:
                each()

    return fill


def over_the_stop(cover: Callable[..., Any], **options: Any) -> Callable[[], None]:
    """Return what adds a Stop, and *cover* above it with ``at=``."""

    def fill() -> None:
        button("Stop", at=(100, 0, 160, 80), **STOP)
        cover(on_top=True, **{"at": (100, 0, 160, 80), **options})

    return fill


HIDDEN_STOP: Any = partial(button, "Stop", visible="Run", **STOP)


@pytest.mark.parametrize("modal", [True, False])
@pytest.mark.parametrize(
    ("inside", "stop", "reachable"),
    [
        (in_a_stack(partial(button, "Start", tag="Run", visible="Run"), STOPS["button"]), None, False),
        # A touch goes through a lamp, but the operator does not see the Stop.
        (in_a_stack(partial(lamp, "Run", tag="Run", visible="Run"), STOPS["button"]), None, False),
        (in_a_stack(HIDDEN_STOP, partial(button, "Start", tag="Run")), HIDDEN_STOP, True),
        # The two never show together.
        (
            in_a_stack(partial(lamp, "Off", tag="Run", visible=when("Run", "==", 0)), HIDDEN_STOP),
            HIDDEN_STOP,
            True,
        ),
        # The Stop below the window does not show while the lamp covers this one.
        (
            in_a_stack(partial(lamp, "Off", tag="Run", visible=when("Run", "==", 0)), STOPS["button"]),
            HIDDEN_STOP,
            True,
        ),
        (over_the_stop(partial(box, visible="Run")), None, False),
        (over_the_stop(partial(box, visible="Run"), at=(250, 0, 160, 80)), None, False),
        (over_the_stop(partial(box, visible="Run"), at=(260, 0, 160, 80)), None, True),
        (over_the_stop(partial(box, settings={"fill": False})), None, True),
    ],
    ids=[
        "below a button",
        "below a lamp",
        "on top",
        "in turns",
        "covered while the other hides",
        "below a box",
        "partly below a box",
        "beside a box",
        "in a frame",
    ],
)  # fmt: skip
def test_a_stop_that_another_object_can_cover_does_not_count(
    inside: Any, stop: Any, reachable: bool, modal: bool
) -> None:
    # The window covers the Stop also without `modal`.
    place = {} if modal else {"modal": False, "at": (0, 0, 700, 300)}
    errors, warnings = said(plant(inside, stop or partial(button, "Stop", **STOP), **place))
    assert not errors
    found = [each for each in warnings if "cannot press" in each]
    assert len(found) == (not reachable), warnings
    for each in found:
        assert re.search(r'The window has button "Stop".*, but \w+ .* can lie above it\. ', each)
        assert "Place the Stop where nothing can lie above it" in each
        # The author did that.
        assert "Put a button" not in each
        # One mistake gets one warning.
        assert not any("may then not see or press" in other for other in warnings)


def test_a_button_that_another_object_can_cover_does_not_close_the_window() -> None:
    closer = partial(button, "Off", tag="Show", action="set_off")
    hides = partial(lamp, "Run", tag="Run", visible="Run")
    for inside, count in ((in_a_stack(hides, closer), 1), (closer, 0)):
        with panel(PANEL_7IN) as hmi:
            with screen(1, "Pumps"):
                screen_button("W", to="W")
            with popup(101, "W", tag="Show", close=None):
                inside()
        found = [
            each for each in hmi.warnings if "there is no button that the operator can" in each
        ]
        assert len(found) == count
        for each in found:
            assert re.search(
                r'The window has button "Off".*, but lamp "Run".* can lie above it', each
            )
            assert (
                "Place the button where nothing can lie above it." in each
                and "close=None" not in each
            )


def test_a_cover_that_closes_the_window_too_is_no_problem() -> None:
    def fill() -> None:
        with screen(1, "Pumps"):
            screen_button("W", to="W")
        with popup(101, "W", tag="Show", close=None), stack():
            recipe_button("Done", values={"Show": False, "Reset": True}, visible="Run")
            button("Off", tag="Show", action="set_off")

    assert said(fill) == ([], [])


RUN_OFF: dict[str, Any] = {"tag": "Run", "action": "set_off", "role": "stop"}


def set_on_and_set_off() -> None:
    for action in ("set_on", "set_off"):
        button(action, tag="Stop", action=action)


@pytest.mark.parametrize(
    ("inside", "stop"),
    [
        (lambda: button("Stop 2", tag="Stop_2", role="stop"), None),
        # It only turns the bit on, and the Stop turns it on and off again.
        (lambda: button("Stop", tag="Stop", action="set_on"), None),
        (lambda: button("Stop", tag="Stop", action="toggle", on="Stopped"), None),
        (set_on_and_set_off, None),
        (lambda: lamp("Stop", tag="Stop"), None),
        (lambda: button("Other", tag="Other", visible="Stop"), None),
        # The operator sees this Stop only while the bit is on, and the other one always.
        (lambda: button("Stop", visible="Other", **STOP), None),
        # This one stops the pump later.
        (lambda: button("Stop", press_delay=2, **STOP), None),
        # These two start the pump.
        (lambda: button("Jog", tag="Run"), lambda: button("Stop", **RUN_OFF)),
        (
            lambda: button("Start", tag="Run", lamp="Other"),
            lambda: button("Stop", **RUN_OFF),
        ),
        # This one starts another pump.
        (
            lambda: recipe_button("Batch", values={"Run": False, "Other": True}),
            lambda: button("Stop", **RUN_OFF),
        ),
        (
            lambda: numeric_entry("Speed", tag="Speed", limits=(0, 1800)),
            lambda: recipe_button("Stop", values={"Speed": 0}, role="stop"),
        ),
        (box, lambda: picture_button(FILE, **STOP)),
    ],
)
def test_another_button_in_the_window_is_not_the_stop(inside: Any, stop: Any) -> None:
    _, (warning,) = said(plant(inside, stop))
    assert "the operator cannot press" in warning


def test_a_copy_of_the_stop_without_the_role_does_not_count() -> None:
    # A second window could cover the copy, and pycmore would not know that it is a Stop.
    _, (warning,) = said(plant(lambda: button("Halt", tag="Stop")))
    assert 'with role="stop"' in warning


@pytest.mark.parametrize("together", [True, False])
def test_two_windows_that_one_press_opens_block_each_other(together: bool) -> None:
    def fill() -> None:
        with screen(1, "Pumps"), row():
            if together:
                recipe_button("Both", values={"Show": True, "Show_2": True})
            else:
                screen_button("Pump 1", to=101)
                screen_button("Pump 2", to=102)
        with popup(101, "Pump 1", tag="Show"):
            button("Stop 1", tag="Run", action="set_off", role="stop")
        with popup(102, "Pump 2", tag="Show_2"):
            button("Stop 2", tag="Run_2", action="set_off", role="stop")

    errors, warnings = said(fill)
    assert not errors
    blocked = [text for text in warnings if "the operator cannot press" in text]
    assert len(blocked) == (2 if together else 0)


def test_a_modeless_window_that_covers_a_stop_gets_a_warning() -> None:
    covers: dict[str, Any] = {"modal": False, "at": (150, 0, 300, 300)}
    errors, (warning,) = said(plant(**covers))
    assert not errors
    assert "the window covers button " in warning and "Move the window with at=" in warning
    covers["at"] = (170, 0, 300, 300)
    assert said(plant(**covers)) == ([], [])


def two_popups(
    first_modal: bool, second_from: str, **second: Any
) -> Callable[[], tuple[list[str], list[str]]]:
    """Return what makes a popup with a Stop in it, and a second popup that opens from *second_from*.

    That is a button on the screen, one in the first popup, the PLC, or both of the first and the last.
    """

    def fill() -> None:
        def opener() -> None:
            screen_button("Second", to="Second")

        with screen(1, "Pumps"):
            screen_button("First", to="First")
            if second_from in ("screen", "both"):
                opener()
        with popup(101, "First", tag="Show", modal=first_modal):
            button("Stop", **STOP)
            if second_from == "popup":
                opener()
        over: dict[str, Any] = {"over": 1} if second_from in ("PLC", "both") else {}
        with popup(102, "Second", tag="Show_2", **over, **second):
            box()

    return lambda: said(fill)


@pytest.mark.parametrize(
    ("first_modal", "second_from", "warns"),
    [
        (True, "screen", False),  # The operator cannot open the second one while the first is open.
        (False, "screen", True),
        (True, "popup", True),
        (True, "PLC", True),
        (True, "both", True),
    ],
)
@pytest.mark.parametrize("modal", [True, False])
def test_a_stop_in_another_window_counts(
    first_modal: bool, second_from: str, warns: bool, modal: bool
) -> None:
    errors, warnings = two_popups(first_modal, second_from, modal=modal)()
    assert not errors
    assert len(warnings) == warns, warnings


def test_a_stop_below_two_other_windows_counts() -> None:
    """The second window leaves the Stop of the first one free, and the third one is modal."""

    def fill(third: Callable[[], Any] = box) -> None:
        with screen(1, "Pumps"):
            screen_button("One", to="One")
        with popup(101, "One", tag="Show", at=(0, 0, 200, 300)):
            button("Stop", **STOP)
            screen_button("Two", to="Two")
        with popup(102, "Two", tag="Show_2", modal=False, at=(250, 0, 200, 300)):
            screen_button("Three", to="Three")
        with popup(103, "Three", tag="Reset", at=(500, 0, 250, 300)):
            third()

    errors, (warning,) = said(fill)
    assert not errors
    assert "the operator cannot press button " in warning
    assert said(lambda: fill(lambda: button("Stop", **STOP))) == ([], [])


# ---------------------------------------------------------------- the preview


def test_the_preview_shows_the_window_in_its_place(tmp_path: Path) -> None:
    def pictures(folder: str, with_popup: bool) -> list[str]:
        with panel(PANEL_7IN) as hmi:
            with screen(1, "Pumps"):
                button("Pump 1", tag="Show", action="set_on")
            if with_popup:
                with popup(101, "Pump 1", tag="Show", at=(300, 40, 302, 202)):
                    text("In the window")
        paths = hmi.save_preview(tmp_path / folder)
        assert [path.name for path in paths] == ["1 - Pumps.svg", "101 - Pump 1.svg"][: len(paths)]
        return [path.read_text("utf-8") for path in paths]

    below, window = pictures("with", True)
    (alone,) = pictures("without", False)
    # The picture of the screen has no window. Only the names of the objects say that there is one.
    assert re.sub("<g><title>ShowPopupWindow.*?</g>\n?", "", below, flags=re.DOTALL) == alone
    root = ElementTree.fromstring(window)
    inside = root.find("{http://www.w3.org/2000/svg}svg")
    assert inside is not None
    assert [inside.get(name) for name in ("x", "y", "width", "height")] == [
        "301",
        "101",
        "300",
        "200",
    ]
    assert "In the window" in "".join(inside.itertext())
    assert "Pump 1" in "".join(root.itertext())


@pytest.mark.skipif(sys.platform != "win32", reason="Jet runs only on Windows")
@SIZES
def test_the_file_has_the_window(size: Any, tmp_path: Path) -> None:
    tags = [bit("Show")]
    with panel(size, tags=tags) as hmi:
        with screen(1, "Pumps"):
            screen_button("Pump 1", to="Pump 1")
        with popup(101, "Pump 1", tag="Show"):
            text("Words")
    write_ea9(tmp_path / "a.eap9", hmi)
    assert all(isinstance(page.objects[0], StaticText) for page in hmi.screens)
    # The contents of the window belong to the same panel as the screen.
    assert {page.panel for page in hmi.screens} == {size}


def test_the_file_has_the_limits_of_a_window_as_the_tag_has_them(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    number = Tag("N", TagDataType.SIGNED_INT_16)
    with panel(PANEL_7IN, tags=[bit("Show"), number]) as hmi:
        with screen(1, "Pumps"):
            screen_button("Pump 1", to="Pump 1")
        with popup(101, "Pump 1", tag="Show"):
            numeric_entry("Speed, %", tag="N", limits=(0, 100), decimals=1)
    (entry,) = [obj for obj in hmi.screens[1].objects if isinstance(obj, NumericEntry)]
    assert (entry.range.minimum, entry.range.maximum) == (0, 100)
    found = in_file(entry, number, monkeypatch)
    assert (found[LOW], found[HIGH]) == (0, 1000)


@pytest.mark.parametrize(
    ("add", "path"),
    [(lambda: screen_button("W", to=101), "screen"), (lambda: screen_list(to=[1, 101]), "screens")],
)
def test_a_button_to_a_popup_of_another_panel_block_is_an_error(
    add: Any, path: str, tmp_path: Path
) -> None:
    with panel(PANEL_7IN) as one, screen(1, "Pumps"):
        add()
    with panel(PANEL_7IN) as other:
        with screen(2, "Tanks"):
            screen_button("W", to="W")
        with popup(101, "W", tag="Show"):
            box()
    message = f"{path} (is|has) 101. That is the contents of a popup window.* in one panel block"
    with pytest.raises(ValueError, match=message):
        write_ea9(tmp_path / "a.eap9", [*one.screens, *other.screens], [bit("Show")])
    assert not (tmp_path / "a.eap9").exists()
