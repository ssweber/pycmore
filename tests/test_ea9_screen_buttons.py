"""Tests of the screen list in `pycmore.ea9.kinds.screen_buttons`.

`tests/test_ea9_objects.py` tests the button that shows one screen.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import replace
from typing import Any

import pytest

from pycmore.ea9._blocks import LayoutError
from pycmore.ea9._fonts import Font
from pycmore.ea9._palette import PALETTE
from pycmore.ea9._panels import PANEL_7IN
from pycmore.ea9._schema import Alignment, Condition, ObjectStyle
from pycmore.ea9.build import column, panel, screen, screen_list
from pycmore.ea9.kinds import (
    ButtonOrder,
    ScreenListStyle,
    ScreenListText,
    ScreenListType,
    ScreenSelector,
)
from pycmore.ea9.objects import Caption, Screen, Visibility
from pycmore.ea9.project import write_ea9
from pycmore.ea9.svg import to_svg
from pycmore.ea9.themes import CLASSIC, PLANT_DARK, Theme

from .ea9_reports import report
from .ea9_types import (
    COMMON,
    FONT,
    LABEL,
    RECT,
    THEMES,
    caption_rows,
    check_field,
    check_fields_are_complete,
    check_round_trip,
    check_settings,
)

ACTIVE = "General/Button/Active Screen"
INACTIVE = "General/Button/Inactive Screen"
FIELDS = [
    *COMMON,
    *LABEL,
    *caption_rows("content", "Popup/Popup Button Text"),
    ("all_screens", False, "ALLSCREEN"),
    ("screens", (3, 1, 2), "SCREENNOARRAY"),
    ("object_type", ScreenListType.POPUP, "General/Object Type"),
    ("button_text", ScreenListText.SCREEN_NUMBER_AND_NAME, "General/Button Text"),
    ("object_style", ScreenListStyle.GRID, "Static/Object Style"),
    # The editor's label says "Number of Buttons per Column". C-more uses the number for a row.
    ("button_columns", 3, "Static/Number of Buttons per/Column"),
    ("button_rows", 4, "Static/Number of Buttons per/Row"),
    ("button_order", ButtonOrder.DOWN, "Static/Button Order"),
    ("next_page", False, "Static/Control Buttons/Next Screen List"),
    ("previous_page", False, "Static/Control Buttons/Previous Screen List"),
    ("rollover", True, "Static/Control Buttons/Rollover"),
    ("popup_style", ObjectStyle.STYLE_2, "Popup/Popup Button Style"),
    ("on.text_color", 101, f"{ACTIVE}/Text Color"),
    ("on.back_color", 102, f"{ACTIVE}/Back Color"),
    ("on.back_effect", 16, f"{ACTIVE}/Back Color effect"),
    ("on.font", FONT, "General/Button/Font"),
    ("on.alignment", Alignment.RIGHT, "General/Button/Alignment"),
    ("on.text_blink", True, f"{ACTIVE}/Text Blink"),
    ("on.back_blink", True, f"{ACTIVE}/Back Blink"),
    ("off.text_color", 103, f"{INACTIVE}/Text Color"),
    ("off.back_color", 104, f"{INACTIVE}/Back Color"),
    ("off.back_effect", 17, f"{INACTIVE}/Back Color effect"),
]


def added(fill: Callable[[], None], theme: Theme = CLASSIC) -> Any:
    """Return the object that *fill* adds to a screen."""
    with panel(PANEL_7IN, theme) as hmi, screen(1, "Test", title_bar=False):
        fill()
    (_, obj) = hmi.screens[0].objects
    return obj


def warning(fill: Callable[[], None]) -> str:
    errors, (found,) = report(lambda: added(fill))
    assert errors == ()
    return found


def problem(fill: Callable[[], None]) -> str:
    with pytest.raises(LayoutError) as caught:
        added(fill)
    (found,) = caught.value.problems
    return found


def test_every_field_has_a_row() -> None:
    check_fields_are_complete(ScreenSelector, FIELDS)


@pytest.mark.parametrize(("path", "value", "label"), FIELDS)
def test_a_field_writes_the_property_of_its_label(path: str, value: Any, label: str) -> None:
    check_field(ScreenSelector, path, value, label, {"button_text": None})


def test_the_settings_agree_with_the_table() -> None:
    check_settings(
        ScreenSelector,
        without_a_field={
            "DISPLAYFRAME", "HIDE", "INTERLOCK", "INTERLOCKCONDITION", "INTERLOCKTAGID",
            "INTERLOCKVALUE", "OFFTEXTFOREBLINK", "OFFTEXTBACKBLINK",
        },
    )  # fmt: skip


def test_a_list_reads_back_as_it_was_written() -> None:
    check_round_trip(ScreenSelector, FIELDS)


def test_screen_list_puts_each_argument_in_its_field() -> None:
    obj = added(
        lambda: screen_list(
            to=[4, 2, 9],
            name="SS_1",
            visible="Ready",
            at=(10, 20, 600, 90),
            settings={"locked": True, "button_text": ScreenListText.SCREEN_NUMBER},
        ),
        PLANT_DARK,
    )

    font = Font("Arial", 16, bold=True)
    assert obj == ScreenSelector(
        "SS_1",
        obj.rect,
        frame=16,
        all_screens=False,
        screens=(4, 2, 9),
        button_text=ScreenListText.SCREEN_NUMBER,
        button_columns=3,
        next_page=False,
        previous_page=False,
        on=Caption(text_color=0, back_color=13, font=font),
        off=Caption(text_color=11, back_color=4),
        content=Caption(text_color=11, back_color=4, font=font),
        visibility=Visibility(True, "Ready", Condition.EQUAL, 1),
        locked=True,
    )
    assert (obj.rect.x, obj.rect.y, obj.rect.width, obj.rect.height) == (10, 20, 600, 90)


@pytest.mark.parametrize(
    ("count", "settings", "grid", "size"),
    [
        (3, {}, (3, None), (768, 80)),
        (3, {"look": ScreenListStyle.COLUMN}, (None, 3), (160, 198)),
        (6, {"look": ScreenListStyle.GRID}, (4, 2), (768, 134)),
        (2, {"look": ScreenListStyle.GRID}, (2, 1), (768, 70)),
        (6, {"look": ScreenListStyle.GRID, "button_columns": 3}, (3, 2), (768, 134)),
        (
            2,
            {"look": ScreenListStyle.GRID, "button_columns": 1, "button_rows": 5},
            (1, 5),
            (768, 326),
        ),
    ],
)
def test_the_list_has_a_button_for_each_screen(
    count: int, settings: Any, grid: tuple[int, int], size: tuple[int, int]
) -> None:
    obj = added(lambda: screen_list(to=range(1, count + 1), settings=settings))

    assert (obj.button_columns, obj.button_rows) == grid
    assert (obj.rect.width, obj.rect.height) == size


def test_a_popup_has_the_size_of_one_button() -> None:
    settings = {"object_type": ScreenListType.POPUP, "content.text": "Screens"}
    obj = added(lambda: screen_list(to=range(1, 41), settings=settings))

    assert (obj.rect.width, obj.rect.height) == (160, 80)
    assert ">Screens<" in to_svg(Screen(1, "Test", (obj,)), PANEL_7IN)


@pytest.mark.parametrize(
    ("to", "settings", "reason"),
    [
        (range(1, 18), {}, "It has 17 screens. A row or a column has at most 16 buttons."),
        (
            range(1, 6),
            {"look": "grid", "button_columns": 2, "button_rows": 2},
            "It has 5 screens, and the grid has 2 x 2 buttons. Set button_rows to 3 or more.",
        ),
        ((1, 2, 1), {}, "It has a screen two times. Pass each screen one time."),
        ((1, 0), {}, "One of its screens is 0. It must be 1 to 999."),
        ((1, True), {}, "One of its screens is True. Pass the number or the title of a screen."),
        ((None, "A"), {}, "One of its screens is None. Pass the number or the title of a screen."),
        ("Pumps", {}, 'Pass the numbers or titles of the screens, as in (1, "Pumps").'),
        (3, {}, 'Pass the numbers or titles of the screens, as in (1, "Pumps").'),
        ((), {}, 'Pass the numbers or titles of the screens, as in (1, "Pumps").'),
    ],
)
def test_to_is_refused(to: Any, settings: Any, reason: str) -> None:
    found = problem(lambda: screen_list(to=to, settings=settings))

    assert "to is " in found and reason in found


def test_buttons_that_are_too_small_for_a_finger_are_a_warning() -> None:
    def fill() -> None:
        with column(width=300):
            screen_list(to=(1, 2, 3, 4, 5, 6))

    assert "Each of its 6 buttons is 49 x 74 pixels." in warning(fill)


@pytest.mark.parametrize(("path", "value"), [("next_page", True), ("all_screens", True)])
def test_settings_cannot_contradict_to(path: str, value: Any) -> None:
    found = problem(lambda: screen_list(to=(1, 2), settings={path: value}))

    assert f"settings['{path}'] sets a field that to= decides." in found


def test_a_wrong_size_of_the_grid_is_reported_one_time() -> None:
    settings = {"look": ScreenListStyle.GRID, "button_columns": 17}
    found = problem(lambda: screen_list(to=(1, 2), settings=settings))

    assert "settings['button_columns'] is 17. It must be 1 to 16." in found


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        (
            {"screens": (1, 7), "all_screens": False},
            "screens has 7. The project has no screen with this number.",
        ),
        ({"screens": (1,)}, "all_screens is None, so C-more ignores screens and shows every"),
        ({"screens": (1,), "all_screens": True}, "all_screens is True, so C-more ignores screens"),
        (
            {"screens": (7, 1, 8), "all_screens": False},
            "screens has 7, 8. The project has no screens with these numbers.",
        ),
        ({}, "screens is None. Pass the numbers of the screens, or set all_screens to True."),
    ],
)
def test_a_list_that_names_no_screen_of_the_project_is_refused(
    tmp_path: Any, fields: Any, expected: str
) -> None:
    obj = ScreenSelector("L", RECT, **fields)

    with pytest.raises(ValueError, match=re.escape(expected)):
        write_ea9(tmp_path / "a.eap9", [Screen(1, "Test", (obj,))], [])


def test_a_list_of_all_screens_needs_no_numbers(tmp_path: Any) -> None:
    obj = ScreenSelector("L", RECT, all_screens=True)

    write_ea9(tmp_path / "a.eap9", [Screen(1, "Test", (obj,))], [])


def _texts(**fields: Any) -> list[tuple[int, int, str]]:
    """Return each text of the preview with its line and its column on the screen."""
    obj = ScreenSelector("L", RECT, button_text=None, **fields)
    svg = to_svg(Screen(1, "Test", (obj,)), PANEL_7IN)
    found = re.findall(r'<text x="([\d.]+)" y="([\d.]+)"[^>]*>([^<]*)</text>', svg)
    xs = sorted({float(x) for x, _, _ in found})
    ys = sorted({float(y) for _, y, _ in found})
    return [(ys.index(float(y)), xs.index(float(x)), text) for x, y, text in found]


NO_PAGES = {"next_page": False, "previous_page": False}


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        # What C-more 9.03 showed for the same settings. It uses 5 for a number that is not set.
        (NO_PAGES, ["12345"]),
        ({"button_columns": 3, **NO_PAGES}, ["123"]),
        ({"button_rows": 3, **NO_PAGES}, ["12345"]),
        ({"button_columns": 4}, ["<1234>"]),
        ({"object_style": 1, "button_columns": 3, **NO_PAGES}, [*"12345"]),
        ({"object_style": 1, "button_rows": 3, **NO_PAGES}, [*"123"]),
        ({"object_style": 1, "button_rows": 4}, [*"1234", "<>"]),
        (
            {"object_style": 2, "button_columns": 2, "button_rows": 3, **NO_PAGES},
            ["12", "34", "56"],
        ),
        (
            {"object_style": 2, "button_columns": 2, "button_rows": 3, "button_order": 1}
            | NO_PAGES,
            ["14", "25", "36"],
        ),
        ({"object_style": 2, "button_columns": 2, "button_rows": 3}, ["12", "34", "56", "<>"]),
    ],
)
def test_the_preview_places_the_buttons_as_cmore_does(fields: Any, expected: list[str]) -> None:
    lines: dict[int, str] = {}
    for line, _, text in sorted(_texts(screens=(1, 2, 3, 4, 5, 6), **fields)):
        lines[line] = lines.get(line, "") + {"&lt;": "<", "&gt;": ">"}.get(text, text)

    assert [lines[n] for n in sorted(lines)] == expected


def test_the_edge_of_the_preview_has_the_back_color_of_the_content() -> None:
    obj = added(lambda: screen_list(to=(1, 2)), PLANT_DARK)
    svg = to_svg(Screen(1, "Test", (obj,)), PANEL_7IN)

    assert "#424142" in svg
    assert "#c6c3c6" not in svg and "#d6d3d6" not in svg


def test_the_back_color_of_the_content_is_behind_the_buttons(tmp_path: Any) -> None:
    settings = {"content.back_color": 16, "content.back_effect": "corner_2"}
    obj = added(lambda: screen_list(to=(1,), settings=settings))
    svg = to_svg(Screen(1, "Test", (obj,)), PANEL_7IN)

    assert f"#{PALETTE[16]}" in svg.lower()
    assert _written(tmp_path, obj, 1) == ""


def _written(tmp_path: Any, obj: Any, count: int) -> str:
    """Return the problems of a project with *count* screens, of which the first has *obj*."""
    screens = [Screen(n, f"S{n}", (obj,) if n == 1 else ()) for n in range(1, count + 1)]
    try:
        write_ea9(tmp_path / "a.eap9", screens, [])
    except ValueError as error:
        return str(error)
    return ""


PAGED: dict[str, Any] = {"next_page": False, "previous_page": False}


@pytest.mark.parametrize(
    ("count", "fields", "left"),
    [
        (3, {"button_columns": 2}, "3"),
        (7, {}, "6, 7"),
        (7, {"object_style": 1}, "6, 7"),
        (7, {"object_style": 1, "button_rows": 6}, "7"),
        (7, {"object_style": 2, "button_columns": 2, "button_rows": 3}, "7"),
        (18, {"object_style": 2, "button_columns": 3}, "16, 17, 18"),
        (7, {"button_columns": 7}, None),
        (5, {}, None),
        (18, {"object_style": 2, "button_columns": 3, "button_rows": 6}, None),
        (7, {"next_page": None}, None),
        (7, {"next_page": True}, None),
        # With rollover, the operator reaches the last page from the first one.
        (7, {"previous_page": True, "rollover": True}, None),
        (7, {"previous_page": None, "rollover": True}, None),
        (7, {"previous_page": True}, "6, 7"),
        (7, {"previous_page": True, "rollover": False}, "6, 7"),
        (7, {"object_type": 1, "content": Caption(text="S")} | dict.fromkeys(PAGED), None),
    ],
)
@pytest.mark.parametrize("every", [False, True])
def test_a_list_has_a_button_for_every_screen(
    tmp_path: Any, count: int, fields: Any, left: str | None, every: bool
) -> None:
    screens = None if every else tuple(range(1, count + 1))
    obj = ScreenSelector("L", RECT, all_screens=every, screens=screens, **(PAGED | fields))
    found = _written(tmp_path, obj, count)

    if left is None:
        assert found == ""
    else:
        assert f"The operator cannot reach these screens: {left}. Set" in found


def test_a_count_of_none_is_the_same_as_no_count(tmp_path: Any) -> None:
    settings = {"look": ScreenListStyle.GRID, "button_columns": 3, "button_rows": None}
    obj = added(lambda: screen_list(to=range(1, 19), settings=settings))

    assert (obj.button_columns, obj.button_rows) == (3, 6)
    assert _written(tmp_path, obj, 18) == ""

    settings = {"look": ScreenListStyle.GRID, "button_columns": None}
    obj = added(lambda: screen_list(to=range(1, 7), settings=settings))
    assert (obj.button_columns, obj.button_rows) == (4, 2)


@pytest.mark.parametrize(
    ("fields", "path"),
    [
        ({"rollover": True}, "rollover"),
        ({"popup_style": ObjectStyle.STYLE_1}, "popup_style"),
        ({"content": Caption(text="Screens")}, "content.text"),
        ({"button_order": ButtonOrder.DOWN}, "button_order"),
        ({"object_style": 1, "button_rows": 5, "button_order": 1}, "button_order"),
        ({"button_rows": 2}, "button_rows"),
        ({"object_style": 1, "button_columns": 2}, "button_columns"),
        ({"object_type": 1, "content": Caption(text="S"), "button_columns": 2}, "button_columns"),
        ({"object_type": 1, "content": Caption(text="S"), "object_style": 2}, "object_style"),
    ],
)
def test_a_setting_with_no_effect_is_refused(tmp_path: Any, fields: Any, path: str) -> None:
    pages: dict[str, Any] = {} if "object_type" in fields else PAGED
    obj = ScreenSelector("L", RECT, all_screens=False, screens=(1,), **pages, **fields)
    found = _written(tmp_path, obj, 1)

    assert len(found.splitlines()) == 1
    assert f"{path} is " in found and "It has no effect, because" in found


def test_a_setting_that_is_off_is_not_a_mistake(tmp_path: Any) -> None:
    # The editor writes such lists, for example in its sample project sample_alarms_events.eap9.
    off = dict.fromkeys(("next_page", "previous_page", "rollover"), False)
    popup: Any = {"object_type": ScreenListType.POPUP, "content": Caption(text="Screens")}
    obj = ScreenSelector("L", RECT, all_screens=True, **popup, **off)

    assert _written(tmp_path, obj, 1) == ""
    row = added(lambda: screen_list(to=(1,), settings={"rollover": False}))
    assert row.rollover is False


@pytest.mark.parametrize(
    ("settings", "reason"),
    [
        ({"rollover": True}, "settings['rollover'] has no effect, because next_page"),
        ({"content.text_color": 5}, "settings['content.text_color'] has no effect, because it is"),
        ({"content.text_blink": True}, "settings['content.text_blink'] has no effect, because it"),
        ({"button_order": ButtonOrder.DOWN}, "settings['button_order'] has no effect, because it"),
        ({"button_columns": 3}, "For a grid, pass look='grid'."),
        ({"look": "column", "button_rows": 3}, "For a grid, pass look='grid'."),
        (
            {"object_type": "popup", "content.text": "S", "button_columns": 3},
            "settings['button_columns'] has no effect, because object_type is 'popup'",
        ),
    ],
)
def test_the_call_names_a_setting_with_no_effect(settings: Any, reason: str) -> None:
    assert reason in problem(lambda: screen_list(to=(1, 2), settings=settings))


@pytest.mark.parametrize("text", [None, "", " "])
def test_a_popup_needs_a_text(tmp_path: Any, text: str | None) -> None:
    settings = {"object_type": ScreenListType.POPUP, "content.text": text}
    needs = "Pass the text of the button that opens the list."
    assert needs in problem(lambda: screen_list(to=(1, 2), settings=settings))

    popup = ScreenListType.POPUP
    obj = ScreenSelector("S", RECT, screens=(1, 2), all_screens=False, object_type=popup)
    assert needs in _written(tmp_path, replace(obj, content=Caption(text=text)), 2)


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("label", [False, True])
@pytest.mark.parametrize(
    ("style", "columns", "rows"),
    [
        (ScreenListStyle.ROW, 6, 1),
        (ScreenListStyle.COLUMN, 1, 6),
        (ScreenListStyle.GRID, 4, 2),
        (None, 1, 1),
    ],
)
def test_each_button_has_room_for_a_finger_in_every_theme(
    theme: Theme, label: bool, style: ScreenListStyle | None, columns: int, rows: int
) -> None:
    settings: dict[str, Any] = {"look": style}
    if style is None:
        settings = {"object_type": ScreenListType.POPUP, "content.text": "Screens"}
    if label:
        settings |= {"label": "Screens"}
    obj = added(lambda: screen_list(to=range(1, 7), settings=settings), theme)
    box = obj.pressed_box(obj.rect)

    assert min(box.width // columns, box.height // rows) >= PANEL_7IN.touch


def test_the_edge_of_the_list_is_not_part_of_a_button() -> None:
    found = warning(lambda: screen_list(to=(1, 2), height=60))

    assert "Each of its 2 buttons is 381 x 54 pixels." in found
