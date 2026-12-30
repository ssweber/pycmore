"""Tests of the object types that show messages and alarms: `LookupText` and `AlarmMessage2`."""

from __future__ import annotations

import re
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import objects, project
from pycmore.ea9._fonts import Font
from pycmore.ea9._object import Label, Visibility, reason_for, with_fields
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import FRAMES, Alignment, Condition, LabelPosition
from pycmore.ea9.build import (
    CLASSIC,
    PANEL_4IN,
    PANEL_7IN,
    PANEL_10IN,
    PLANT_LIGHT,
    LayoutError,
    Panel,
    PanelSize,
    Screen,
    Style,
    Theme,
    alarm_list,
    button,
    column,
    numeric_entry,
    row,
    text_lookup,
)
from pycmore.ea9.kinds.messages import (
    _ICON_LINES,
    _STATES,
    ALARM_BUTTONS,
    AlarmButtons,
    AlarmColors,
    AlarmColumns,
    AlarmFilter,
    AlarmHeader,
    AlarmMessage2,
    AlarmRows,
    AlarmSort,
    AlarmView,
    ClockTime,
    LookupText,
    SelectedRow,
    SortItem,
    SortOrder,
    YearDate,
)
from pycmore.ea9.project import write_ea9
from pycmore.ea9.svg import to_svg
from pycmore.tags import Tag, TagDataType

from .ea9_candidates import build_ea9_messages
from .ea9_reports import report
from .ea9_types import (
    COMMON,
    FONT,
    LABEL,
    RECT,
    TABLE,
    check_field,
    check_fields_are_complete,
    check_round_trip,
    check_settings,
    choices,
)

MESSAGE = [
    *COMMON,
    *LABEL,
    ("tag", "tag2", "General/Tag Name"),
    ("alignment", Alignment.RIGHT, "General/Align Message"),
]


def _colors(group: str, label: str, text: int) -> list[tuple[str, Any, str]]:
    return [
        (f"{group}.text_color", text, f"Alarm Message Format/{label} Text Color"),
        (f"{group}.back_color", text + 1, f"Alarm Message Format/{label} Back Color"),
        (f"{group}.text_blink", True, f"Alarm Message Format/{label} Text Blink"),
    ]


# A name in capital letters is the editor's name of a setting that has no label in the table.
ALARMS = [
    *COMMON,
    ("view", 3, "General/Display Default Alarm Screen"),
    ("summary", 4, "General/Summary Option"),
    ("header.shown", True, "Header Format/Display Header"),
    ("header.title", True, "Header Format/Display Title"),
    ("header.text_color", 20, "Header Format/Header Text Color"),
    ("header.back_color", 21, "Header Format/Header Back Color"),
    ("header.font", FONT, "Header Format/Text Size"),
    ("rows.back_color", 22, "List Format/List Back Color"),
    ("rows.font", FONT, "Alarm Message Format/Text Size"),
    ("rows.characters", 64, "Alarm Message Format/Characters"),
    ("rows.auto_expand", True, "Alarm Message Format/Auto-Expand Message Cell"),
    ("rows.grid", True, "List Format/Grid Line"),
    ("rows.grid_color", 23, "List Format/Grid Line Color"),
    ("rows.touch", True, "List Format/Enable List Touch Operation"),
    ("rows.selected", 2, "List Format/Selected Row Style"),
    ("rows.selected_text_color", 24, "List Format/Selected Row Style/Text Color"),
    ("rows.selected_back_color", 25, "List Format/Selected Row Style/Back Color"),
    *_colors("active", "Active", 30),
    *_colors("active_confirmed", "Active Confirmed", 40),
    *_colors("inactive", "Deactivated", 50),
    *_colors("count", "Alarm Count", 60)[:2],
    ("date_format", 7, "Date & Time Option/Activated/Use Date/Date"),
    ("time_format", 2, "Date & Time Option/Activated/Use Time/Time"),
    ("columns.cursor_icon", True, "AM2_SHOWCURSOLICON"),
    ("columns.status_icon", True, "AM2_SHOWSTATUSICON"),
    ("columns.row_number", True, "AM2_SHOWENTRYNUM"),
    ("columns.alarm_number", True, "AM2_SHOWALARMNUM"),
    ("columns.activated", True, "AM2_SHOWACTIVATEDTIME"),
    ("columns.confirm_text", True, "AM2_SHOWCONFIRMREQ"),
    ("columns.deactivated", True, "AM2_SHOWCLEAREDTIME"),
    ("columns.confirmed", True, "AM2_SHOWCONFIRMTIME"),
    ("column_order", (0, 1, 2, 5, 3, 4, 6, 7, 8), "AM2_DRAWORDERARRAY"),
    ("buttons.shown", True, "Operation Buttons"),
    ("buttons.each", (None, None, None, True, False), "Operation Buttons/Page Up/Down"),
    ("buttons.font", FONT, "Operation Buttons/Text Size"),
    ("sort.enabled", True, "Sort Option"),
    ("sort.item", 5, "Sort Option/Default Sort Item"),
    ("sort.order", 1, "Sort Option/Sort Order"),
    ("sort.touch_header", True, "Sort Option/Sort by Touching Column Header"),
]
# The settings of a new object. A test of one field starts without them.
BARE: dict[Any, dict[str, Any]] = {
    AlarmMessage2: {
        "header": AlarmHeader(None, None),
        "rows": AlarmRows(auto_expand=None),
        "date_format": None,
        "time_format": None,
        "columns": AlarmColumns(None, None, None, None, None, None),
        "buttons": AlarmButtons(None, None),
        "sort": AlarmSort(None, order=None),
    }
}
FIELDS = {LookupText: MESSAGE, AlarmMessage2: ALARMS}
WITHOUT_A_FIELD = {
    LookupText: {"DISPLAYFRAME", "HIDE", "TEXTBACKCOLOR"},
    AlarmMessage2: {
        "DISPLAYFRAME", "HIDE", "INTERLOCK", "INTERLOCKCONDITION", "INTERLOCKTAGID",
        "INTERLOCKVALUE", "DATE", "YEARDISP", "SECONDDISP", "ALARMNODISP", "AM2_ISCONFIRMONLIST",
        "AM2_SELECTEDTEXTBLINK", "AM2_USEFILTER", "AM2_FILTERSTRING", "AM2_USEWRITEALARMNUM",
        "AM2_WRITEALARMNUMTAG", "AM2_USEDATE_ACTIVATED", "AM2_USETIME_ACTIVATED",
        "AM2_USEDATE_CONFIRM", "AM2_USETIME_CONFIRM", "AM2_DATEFORMAT_CONFIRM",
        "AM2_TIMEFORMAT_CONFIRM", "AM2_USEDATE_CLEARED", "AM2_USETIME_CLEARED",
        "AM2_DATEFORMAT_CLEARED", "AM2_TIMEFORMAT_CLEARED",
    },
}  # fmt: skip


@pytest.mark.parametrize("cls", FIELDS)
def test_every_field_has_a_row(cls: Any) -> None:
    check_fields_are_complete(cls, FIELDS[cls])


@pytest.mark.parametrize(
    ("cls", "path", "value", "label"), [(cls, *row) for cls in FIELDS for row in FIELDS[cls]]
)
def test_a_field_writes_the_property_of_its_label(
    cls: Any, path: str, value: Any, label: str
) -> None:
    check_field(cls, path, value, label, BARE.get(cls))


@pytest.mark.parametrize("cls", FIELDS)
def test_the_settings_agree_with_the_table(cls: Any) -> None:
    check_settings(cls, WITHOUT_A_FIELD[cls])


@pytest.mark.parametrize("cls", FIELDS)
def test_an_object_reads_back_as_it_was_written(cls: Any) -> None:
    check_round_trip(cls, FIELDS[cls])


@pytest.mark.parametrize(
    ("enum", "path", "labels"),
    [
        (AlarmView, "General/Display Default Alarm Screen", None),
        (AlarmFilter, "General/Summary Option", None),
        (SelectedRow, "List Format/Selected Row Style", None),
        (SortOrder, "Sort Option/Sort Order", None),
        (
            SortItem,
            "Sort Option/Default Sort Item",
            {
                SortItem.ACTIVATED: "Activated Date/Time",
                SortItem.ALARM_NUMBER: "Alarm No",
                SortItem.MESSAGE: "Message",
                SortItem.CONFIRM_TEXT: "Confirm Status Text",
                SortItem.CONFIRMED: "Confirmed Date/Time",
                SortItem.DEACTIVATED: "Deactivated Date/Time",
            },
        ),
        (
            ClockTime,
            "Date & Time Option/Activated/Use Time/Time",
            {
                ClockTime.HOURS_24_SECONDS: "24H:MM:SS",
                ClockTime.HOURS_24: "24H:MM",
                ClockTime.HOURS_12_SECONDS: "12H:MM:SS",
                ClockTime.HOURS_12: "12H:MM",
            },
        ),
        (
            YearDate,
            "Date & Time Option/Activated/Use Date/Date",
            {
                YearDate.DD_MMM_YY: "dd-mmm-yy",
                YearDate.YYYY_MM_DD_DASHES: "yyyy-mm-dd",
                YearDate.YY_MM_DD_DASHES: "yy-mm-dd",
                YearDate.MM_DD_YY_DASHES: "mm-dd-yy",
                YearDate.DD_MM_YY_DASHES: "dd-mm-yy",
                YearDate.MM_DD_DASHES: "mm-dd",
                YearDate.YYYY_MM_DD: "yyyy/mm/dd",
                YearDate.YY_MM_DD: "yy/mm/dd",
                YearDate.MM_DD_YY: "mm/dd/yy",
                YearDate.DD_MM_YY: "dd/mm/yy",
                YearDate.MM_DD: "mm/dd",
            },
        ),
    ],
)
def test_a_member_of_an_enum_has_the_number_of_its_label(
    enum: Any, path: str, labels: dict[Any, str] | None
) -> None:
    labels = labels or {member: member.name.replace("_", " ").title() for member in enum}
    assert choices("AlarmMessage2", path) == {int(member): text for member, text in labels.items()}
    assert set(labels) == set(enum)


SHOWN = Visibility(True, "Shown", Condition.EQUAL, 1)


def test_a_message_has_every_argument() -> None:
    with Panel(PANEL_7IN) as hmi, Screen(1, "Test", title_bar=False):
        text_lookup(
            "Step",
            tag="Step number",
            at=(10, 20, 300, 100),
            name="Step text",
            visible="Shown",
            settings={"alignment": Alignment.LEFT},
        )
    colors = PLANT_LIGHT.label
    assert hmi.screens[0].objects[1] == LookupText(
        "Step text",
        Rect(10, 20, 300, 100),
        frame=PLANT_LIGHT.frame,
        visibility=SHOWN,
        tag="Step number",
        alignment=Alignment.LEFT,
        label=Label(
            shown=True,
            text="Step",
            text_color=colors.text,
            back_color=colors.back,
            font=PLANT_LIGHT.with_fonts().label_font,
            position=LabelPosition.TOP,
        ),
    )


@pytest.mark.parametrize(
    "kind", [TagDataType.DISCRETE, TagDataType.FLOATING_PT_32, TagDataType.ASCII_STRING]
)
def test_a_message_needs_a_whole_number(kind: TagDataType, tmp_path: Path) -> None:
    obj = LookupText("Text", RECT, tag="Step")
    tag = Tag("Step", kind, data_count=2 if kind == TagDataType.ASCII_STRING else 1)
    with pytest.raises(ValueError, match="Pass a tag that holds a whole number"):
        write_ea9(tmp_path / "a.eap9", [objects.Screen(1, "One", (obj,))], [tag])


def test_a_message_without_a_tag_is_refused(tmp_path: Path) -> None:
    obj = LookupText("Text", RECT)
    with pytest.raises(ValueError, match="tag is None. Pass a tag that holds a whole number"):
        write_ea9(tmp_path / "a.eap9", [objects.Screen(1, "One", (obj,))], [])


def _alarms(**changes: Any) -> AlarmMessage2:
    """Return the list that `_add` gets in the default theme, with *changes*."""
    theme, font = PLANT_LIGHT, PLANT_LIGHT.with_fonts().label_font

    def colors(role: str) -> AlarmColors:
        pair = theme.colors(role)
        return AlarmColors(pair.text, pair.back)

    fields: dict[str, Any] = {
        "name": "AL",
        "rect": Rect(10, 20, 700, 300),
        "frame": theme.frame,
        "header": AlarmHeader(True, True, theme.title.text, theme.title.back, font),
        "rows": AlarmRows(theme.reading.back, font, None, True, grid_color=theme.label.text),
        "active": colors("danger"),
        "active_confirmed": colors("warning"),
        "inactive": colors("reading"),
        "count": colors("reading"),
        # Page Up/Down, Line Up/Down, Details and Confirm.
        "buttons": AlarmButtons(True, (False,) * 3 + (True,) * 4 + (False,) * 3, font),
        "date_format": YearDate.DD_MMM_YY,
        "time_format": ClockTime.HOURS_24_SECONDS,
        "sort": AlarmSort(True, None, SortOrder.ASCENDING),
    }
    return AlarmMessage2(**(fields | changes))


_ACTIVE = AlarmColumns(True, True, False, False, True, False, False, False)
_PAST = AlarmColumns(True, True, False, False, True, False, True, True)


def _add(**arguments: Any) -> Any:
    with Panel(PANEL_7IN) as hmi, Screen(1, "Test", title_bar=False):
        alarm_list(at=(10, 20, 700, 300), **arguments)
    return hmi.screens[0].objects[1]


def test_an_alarm_list_shows_the_active_alarms() -> None:
    assert _add() == _alarms(
        view=AlarmView.ALARM_SUMMARY,
        summary=AlarmFilter.SHOW_ACTIVE_ALARMS_ONLY,
        columns=_ACTIVE,
    )


def test_an_alarm_list_with_every_argument() -> None:
    found = _add(
        history=True,
        name="Past",
        visible="Shown",
        settings={"rows.characters": 60, "columns.confirmed": False, "sort.order": "ascending"},
    )
    assert found == _alarms(
        name="Past",
        visibility=SHOWN,
        view=AlarmView.HISTORICAL_ALARM_VIEW,
        columns=replace(_PAST, confirmed=False),
        rows=replace(_alarms().rows, characters=60),
        sort=AlarmSort(True, None, SortOrder.ASCENDING),
    )


def test_the_button_that_clears_every_alarm_of_the_panel_is_off() -> None:
    clear = ALARM_BUTTONS.index("Clear All")
    for obj in (_add(), _add(history=True), AlarmMessage2("AL", RECT)):
        assert obj.buttons.each is not None and obj.buttons.each[clear] is False


def test_the_buttons_are_in_the_order_of_the_table() -> None:
    (row,) = [row for row in TABLE["kinds"]["AlarmMessage2"]["settings"] if row["id"] == 0x97A6]
    labels = {node["index"]: node["path"].partition("/")[2] for node in row["nodes"]}
    assert labels == dict(enumerate(ALARM_BUTTONS[3:], 3))


@pytest.mark.parametrize("history", [False, True])
def test_settings_cannot_contradict_history(history: bool) -> None:
    with pytest.raises(LayoutError, match=r"settings\['view'\] .* history= decides"):
        _add(history=history, settings={"view": 1})


@pytest.mark.parametrize("summary", AlarmFilter)
def test_settings_choose_which_alarms_the_list_shows(summary: AlarmFilter) -> None:
    only_active = summary == AlarmFilter.SHOW_ACTIVE_ALARMS_ONLY
    obj = _add(settings={"summary": summary})
    assert (obj.view, obj.summary) == (AlarmView.ALARM_SUMMARY, summary)
    assert obj.columns.deactivated is not only_active


ON = SelectedRow.FILL
SEVEN = (False,) * 3 + (True,) * 5 + (False,) * 2
IGNORED = [
    (True, {"summary": "show_all_alarms"}, "summary"),
    (True, {"sort.item": SortItem.MESSAGE}, "sort.item"),
    (False, {"count.text_color": 5}, "count.text_color"),
    (True, {"count.back_color": 5}, "count.back_color"),
    (False, {"inactive.text_color": 5}, "inactive.text_color"),
    (False, {"inactive.text_blink": True}, "inactive.text_blink"),
    (
        False,
        {"summary": "show_deactivated_alarms_only", "active.text_blink": True},
        "active.text_blink",
    ),
    (False, {"rows.grid": False, "rows.grid_color": 5}, "rows.grid_color"),
    (False, {"rows.selected_text_color": 5}, "rows.selected_text_color"),
    (False, {"rows.selected": "none", "rows.selected_back_color": 5}, "rows.selected_back_color"),
    (
        False,
        {"summary": "show_confirmed_alarms_only", "active.text_blink": True},
        "active.text_blink",
    ),
    (
        False,
        {"summary": "show_unconfirmed_alarms_only", "active_confirmed.text_color": 5},
        "active_confirmed.text_color",
    ),
    (False, {"columns.activated": False, "date_format": "yy_mm_dd_dashes"}, "date_format"),
    (False, {"columns.activated": False, "time_format": "hours_12_seconds"}, "time_format"),
    (False, {"header.shown": False, "header.text_color": 5}, "header.text_color"),
    (False, {"header.shown": False, "header.title": False}, "header.title"),
    (False, {"buttons.shown": False, "buttons.each": SEVEN}, "buttons.each"),
    (False, {"sort.enabled": False, "sort.order": "ascending"}, "sort.order"),
    (False, {"header.shown": False, "sort.touch_header": True}, "sort.touch_header"),
]


@pytest.mark.parametrize(("history", "settings", "path"), IGNORED)
def test_a_setting_without_effect_is_refused(
    history: bool, settings: dict[str, Any], path: str
) -> None:
    with pytest.raises(LayoutError) as caught:
        _add(history=history, settings=settings)
    (problem,) = caught.value.problems
    assert f"settings['{path}'] has no effect, because" in problem


@pytest.mark.parametrize(
    ("history", "settings"),
    [
        (False, {}),
        (True, {}),
        (True, {"inactive.text_color": 5}),
        (False, {"summary": "show_all_alarms", "inactive.text_blink": True}),
        (False, {"sort.item": SortItem.MESSAGE, "inactive.text_blink": False}),
        (False, {"rows.grid": False}),
        (False, {"rows.selected": ON, "rows.selected_text_color": 5}),
        (False, {"buttons.shown": False}),
        (False, {"sort.touch_header": True}),
        (False, {"header.shown": False, "sort.touch_header": False}),
    ],
)
def test_write_ea9_accepts_a_list_of_the_function(
    history: bool, settings: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(project, "_system_tags", dict)
    monkeypatch.setattr(project, "_add_tags", lambda section, *_: section)
    obj = _add(history=history, settings=settings)
    write_ea9(tmp_path / "a.eap9", [objects.Screen(1, "One", (obj,))], [])


# The lists that show different things: views, filters, columns, and parts that are off.
SHOWS: list[dict[str, Any]] = [
    *({"view": view} for view in AlarmView),
    *({"view": AlarmView.ALARM_SUMMARY, "summary": summary} for summary in AlarmFilter),
    {"columns": AlarmColumns(activated=False, deactivated=False, confirmed=False)},
    {"columns": AlarmColumns(activated=False, deactivated=False, confirmed=True)},
    {"header.shown": False},
    {"rows.grid": False},
    {"buttons.shown": False},
    {"sort.enabled": False},
]
DRAWN = {
    **{f"{state}.{color}": 5 for state in _STATES for color in ("text_color", "back_color")},
    **{f"columns.{name}": False for name in ("cursor_icon", "status_icon", "activated")},
    **{f"columns.{name}": True for name in ("row_number", "alarm_number", "confirm_text")},
    **{
        "date_format": YearDate.MM_DD_DASHES,
        "time_format": ClockTime.HOURS_12,
        "rows.grid_color": 5,
    },
    **{"header.title": False, "header.text_color": 5, "header.back_color": 5},
    **{"buttons.each": SEVEN, "sort.order": SortOrder.DESCENDING},
}


@pytest.mark.parametrize("shows", SHOWS, ids=str)
def test_a_setting_has_no_effect_if_the_preview_does_not_show_it(shows: dict[str, Any]) -> None:
    theme = _alarms()
    obj = with_fields(theme, {"sort.touch_header": None} | shows)
    screen_of = to_svg(objects.Screen(1, "Test", (obj,)), PANEL_7IN)
    rows = [text for text in _texts(obj) if text.startswith("Message-")]
    for path, value in DRAWN.items():
        changed = with_fields(obj, {path: value})
        if changed == obj:
            continue
        seen = to_svg(objects.Screen(1, "Test", (changed,)), PANEL_7IN) != screen_of
        # The example has no alarm that ended unconfirmed, and the order needs two rows.
        if path.startswith("inactive.") and obj.summary == 4:
            seen = True
        if path == "sort.order" and len(rows) == 1:
            continue
        ignored = reason_for(path, changed.ignored()) is not None
        assert seen is not ignored, path


@pytest.mark.parametrize(
    ("each", "problem"),
    [
        (None, "Pass 10 values"),
        ((False, False, False, True, True), "also Clear All"),
        ((False,) * 8 + (None, False), "Pass 10 values"),
        ((True, *SEVEN[1:]), "The first three must be False"),
        ((*SEVEN[:8], True, False), "is the button Reset Count"),
    ],
)
def test_buttons_that_the_list_would_not_show_are_refused(
    each: Any, problem: str, tmp_path: Path
) -> None:
    with pytest.raises(LayoutError, match=rf"settings\['buttons.each'\] is .*{problem}"):
        _add(settings={"buttons.each": each})
    obj = replace(_add(), buttons=AlarmButtons(True, each))
    with pytest.raises(ValueError, match=f"buttons.each is .*{problem}"):
        write_ea9(tmp_path / "a.eap9", [objects.Screen(1, "One", (obj,))], [])


def _place(theme: Theme = PLANT_LIGHT, **arguments: Any) -> AlarmMessage2:
    with Panel(PANEL_7IN, theme) as hmi, Screen(1, "Test", title_bar=False):
        alarm_list(**arguments)
    obj = hmi.screens[0].objects[-1]
    assert isinstance(obj, AlarmMessage2)
    return obj


def _warned(theme: Theme = PLANT_LIGHT, **arguments: Any) -> str:
    errors, found = report(lambda: _place(theme, **arguments))
    assert errors == ()
    # A list can also be too narrow for the texts of its buttons.
    (problem,) = (text for text in found if "only the icons" not in text)
    return problem


PAGES = (False,) * 3 + (True, False, False, True) + (False,) * 3


@pytest.mark.parametrize(
    ("theme", "settings", "least", "count"),
    [
        (PLANT_LIGHT, {}, 362, 6),
        # The 3D frame has 9 pixels on each side.
        (CLASSIC, {}, 378, 6),
        (PLANT_LIGHT, {"buttons.each": SEVEN}, 422, 7),
        (PLANT_LIGHT, {"buttons.each": PAGES}, 182, 3),
    ],
)
@pytest.mark.filterwarnings("ignore:(?s).* shows only the icons of its buttons")
def test_each_button_is_wide_enough_for_a_finger(
    theme: Theme, settings: dict[str, Any], least: int, count: int
) -> None:
    problem = _warned(theme, width=least - 1, settings=settings)
    assert f"Each of its {count} buttons is 59 pixels wide, and 60 is recommended" in problem
    assert f"at least {least} pixels wide" in problem
    assert _place(theme, width=least, settings=settings).rect.width == least


# The frames with sides of 5 pixels on a button.
FIVE = ("aqua", "black", "classic", "gray3", "gray4", "gray5", "green")


@pytest.mark.parametrize(
    ("width", "size", "frame", "shown"),
    [
        # C-more 9.03 showed the texts of all buttons or of none.
        *((464, size, "simple", True) for size in (8, 9, 10, 11)),
        *((464, 10, frame, False) for frame in ("raised", "3d2")),
        *((464, 9, frame, True) for frame in FRAMES),
        *((350, 10, "simple", False), (356, 10, "simple", True)),
        *((534, 10, "raised", False), (558, 10, "raised", True)),
        *((378, 8, "raised", False), (396, 8, "raised", True)),
        *((394, 10, "double", False), (406, 10, "double", True)),
        # Only one line of Arial 15 fits, so the widest text is Line Down.
        *((602, 15, "simple", False), (662, 15, "simple", True)),
        *((418, 12, "simple", False), (424, 12, "simple", True)),
        *((420, 12, "none", False), (422, 12, "none", True)),
        *((448, 12, "gray2", False), (454, 12, "gray2", True)),
        *((590, 13, "gray2", False), (602, 13, "gray2", True)),
        # The sides of a button in these frames leave no room for two lines of Arial 12.
        *((584, 12, frame, False) for frame in ("default", "double", "3d4", "3d5", "3d6")),
        *((590, 12, frame, True) for frame in ("default", "double", "3d4", "3d5", "3d6")),
        *((580, 12, frame, False) for frame in ("classic2", "gray1")),
        *((584, 12, frame, True) for frame in ("classic2", "gray1")),
        *((596, 12, frame, False) for frame in FIVE),
        *((602, 12, frame, True) for frame in FIVE),
        *((640, 12, frame, False) for frame in ("raised", "3d2")),
        *((643, 12, "3d2", True), (644, 12, "raised", True)),
        *((422, 11, frame, False) for frame in ("default", "double", "3d5", "3d6", *FIVE)),
        *((428, 11, frame, True) for frame in ("default", "double", "3d5", "3d6")),
        *((418, 11, "gray1", False), (422, 11, "gray1", True)),
        *((428, 11, frame, False) for frame in FIVE),
        *((436, 11, frame, True) for frame in FIVE),
        *((548, 10, "raised", False), (552, 10, "raised", True)),
        *((434, 9, frame, False) for frame in ("raised", "3d2")),
        *((440, 9, frame, True) for frame in ("raised", "3d2")),
        *((256, size, "simple", False) for size in (8, 9)),
    ],
)
@pytest.mark.filterwarnings("ignore:.* below the smallest")
def test_a_list_shows_the_texts_of_its_buttons_as_c_more_did(
    width: int, size: int, frame: str, shown: bool
) -> None:
    settings = {"frame": frame, "buttons.font": Font("Arial", size)}
    errors, found = report(lambda: _place(width=width, settings=settings))

    assert errors == ()
    warned = [text for text in found if "C-more shows only the icons of its buttons" in text]
    assert len(warned) == (not shown)
    obj = replace(_place(settings=settings), rect=Rect(0, 0, width, 240))
    picture = to_svg(objects.Screen(1, "Test", (obj,)), PANEL_7IN)
    assert (">Confirm</text>" in picture) is shown
    # `test_a_text_of_two_lines_that_c_more_cuts_off_is_a_warning` is about the second case.
    assert ("#ff0000" in picture) is (not shown or (width, size) in ((643, 12), (644, 12)))
    assert picture.count("<path") == 6  # The icons.


def _list(
    width: int, size: PanelSize = PANEL_7IN, theme: Theme = PLANT_LIGHT, **options: Any
) -> tuple[Font | None, str]:
    """Return the font of the buttons of a list with *width* pixels, and the warnings about its texts."""

    def fill() -> None:
        with Panel(size, theme) as hmi, Screen(1, "Test", title_bar=False):
            alarm_list(at=(0, 0, width, 180), **options)
        found.append(hmi.screens[0].objects[-1].buttons.font)  # ty: ignore[missing-attribute]

    found: list[Font | None] = []
    errors, said = report(fill)
    assert errors == ()
    return found[0], " ".join(text for text in said if "pixels wide, and 60 is" not in text)


SIZES = [
    PANEL_4IN,
    PANEL_4IN.portrait,
    PANEL_7IN,
    PANEL_7IN.portrait,
    PANEL_10IN,
    PANEL_10IN.portrait,
]


@pytest.mark.parametrize(
    ("frame", "width", "points"),
    [
        # C-more 9.03 showed the texts of each of these lists, and only icons where the points are None.
        *(("simple", 330, None), ("simple", 337, 9), ("simple", 346, 9), ("simple", 378, 10)),
        *(("simple", 392, 11), ("simple", 420, 11), ("simple", 421, 12)),
        *(("double", 374, None), ("double", 381, 9), ("double", 392, 9), ("double", 464, 11)),
        *(("double", 568, 11), ("double", 585, 11), ("double", 586, 12)),
        *(("raised", 392, None), ("raised", 430, None), ("raised", 437, 9), ("raised", 464, 9)),
        *(("raised", 568, 10), ("raised", 592, 11), ("raised", 641, 11), ("raised", 712, 12)),
        *(("aqua", 595, 11), ("aqua", 602, 12), ("gray2", 451, 12), ("3d2", 696, 11)),
    ],
)
@pytest.mark.filterwarnings("ignore:.* below the smallest")
def test_a_wider_list_gets_larger_letters_on_its_buttons(
    frame: Any, width: int, points: int | None
) -> None:
    for size in SIZES:
        if width > size.width:
            continue
        for theme, options in (
            (replace(PLANT_LIGHT, frame=frame), {}),
            (replace(CLASSIC.with_fonts(small=size.small), frame=frame), {}),
            (CLASSIC, {"settings": {"frame": frame}}),
            (CLASSIC, {"style": Style(frame=frame)}),
        ):
            font, said = _list(width, size, theme, **options)
            assert font == Font("Arial", points or 12)
            assert ("only the icons" in said) is (points is None)
            assert "points, below" not in said


def test_a_list_with_fewer_buttons_gets_larger_letters() -> None:
    settings = {"buttons.each": PAGES}
    assert _list(200, settings=settings) == (Font("Arial", 11), "")
    assert "only the icons" in _list(220, settings=settings | {"frame": "raised"})[1]


@pytest.mark.parametrize("frame", FRAMES)
def test_the_warning_about_the_icons_names_the_width_for_the_smallest_and_the_usual_font(
    frame: Any,
) -> None:
    theme = replace(PLANT_LIGHT, frame=frame)
    font, said = _list(300, theme=theme)
    found = re.search(
        r"C-more shows only the icons of its buttons, because their texts do not fit\. For texts of 9 "
        r"points, make the list at least (\d+) pixels wide, and for 12 points at least (\d+)\.",
        said,
    )
    assert found is not None
    nine, twelve = map(int, found.groups())
    assert font == Font("Arial", 12)
    assert _list(nine, theme=theme) == (Font("Arial", 9), "")
    assert "only the icons" in _list(nine - 1, theme=theme)[1]
    assert _list(twelve, theme=theme) == (Font("Arial", 12), "")
    assert _list(twelve - 1, theme=theme) == (Font("Arial", 11), "")


@pytest.mark.parametrize(
    ("size", "frame"),
    [
        (PANEL_4IN, "simple"),
        (PANEL_7IN, "double"),
        (PANEL_7IN, "raised"),
        (PANEL_10IN, "raised"),
        (PANEL_10IN.portrait, "simple"),
        (PANEL_10IN.portrait, "double"),
    ],
)
def test_a_list_beside_two_buttons_shows_the_texts_of_its_buttons(
    size: PanelSize, frame: Any
) -> None:
    def fill() -> None:
        with Panel(size, replace(PLANT_LIGHT, frame=frame)), Screen(1, "Test"), row(grow=1):
            alarm_list(grow=1)
            with column():
                button("Start", tag="Start")
                button("Stop", tag="Stop")

    errors, said = report(fill)
    assert errors == ()
    assert not [text for text in said if "only the icons" in text or "points" in text]


@pytest.mark.parametrize("frame", FRAMES)
def test_a_list_as_wide_as_the_panel_shows_the_texts_of_its_buttons(frame: Any) -> None:
    for size in SIZES:
        if size == PANEL_4IN.portrait:
            continue  # That panel is too narrow for the texts of six buttons.
        width = size.width - (16 if size.small else 32)
        assert _list(width, size, replace(PLANT_LIGHT, frame=frame))[1] == ""


def test_a_font_that_the_user_set_stays_on_the_buttons_of_the_list() -> None:
    twelve, large = Font("Arial", 12), Font("Arial", 14)
    for size in (PANEL_4IN, PANEL_7IN, PANEL_10IN):
        for theme, options in (
            (PLANT_LIGHT, {"settings": {"buttons.font": twelve}}),
            (PLANT_LIGHT, {"style": Style(font=twelve)}),
            (replace(PLANT_LIGHT, alarm_button_font=twelve), {}),
        ):
            font, said = _list(400, size, theme, **options)
            assert font == twelve
            assert "at least 421 pixels wide, or set buttons.font in settings to 11 points" in said
            assert "points, below" not in said
        # A larger label font of the theme stays too, because its author can want large texts.
        font, said = _list(400, size, replace(PLANT_LIGHT, label_font=large))
        assert font == large and "only the icons" in said
    ten = Font("Arial", 10)
    theme = replace(PLANT_LIGHT, label_font=ten, smallest_label=10)
    assert _list(464, PANEL_4IN, theme) == (ten, "")


def test_the_warning_about_a_font_of_the_user_names_what_helps() -> None:
    def warned(width: int, size: int) -> str:
        return _list(width, settings={"buttons.font": Font("Arial", size)})[1]

    text = warned(400, 14)
    points = re.search(r"or set buttons.font in settings to (\d+) points, if your operators", text)
    assert points is not None
    assert "only the icons" not in warned(400, int(points[1]))
    assert "only the icons" in warned(400, int(points[1]) + 1)
    least = re.search(r"For the texts, make the list at least (\d+) pixels", text)
    assert least is not None
    assert warned(int(least[1]), 14) == ""
    assert "only the icons" in warned(int(least[1]) - 1, 14)
    assert "For the texts, make the list at least 337 pixels wide." in warned(256, 9)


def test_a_font_of_the_user_below_the_limit_is_a_warning_in_every_frame() -> None:
    for frame in FRAMES:
        for points in (9, 11):
            settings = {"frame": frame, "buttons.font": Font("Arial", points)}
            for size in (PANEL_4IN, PANEL_7IN):
                _, said = _list(464, size, settings=settings)
                assert f"a font of {points} points, below the smallest_label of 12" in said
    nine = replace(PLANT_LIGHT, alarm_button_font=Font("Arial", 9))
    for size in (PANEL_4IN, PANEL_7IN):
        # The frame of one list does not matter for the warning about the theme.
        for theme in (nine, replace(nine, frame="raised")):
            _, said = _list(464, size, theme, style=Style(frame="simple"))
            assert "alarm_button_font of the theme has 9 points, below the smallest_label" in said


@pytest.mark.parametrize("frame", ["raised", "3d2"])
def test_a_text_of_two_lines_that_c_more_cuts_off_is_a_warning(frame: Any) -> None:
    def warned(width: int, points: int) -> str:
        settings = {"frame": frame, "buttons.font": Font("Arial", points)}
        return _list(width, settings=settings)[1]

    # C-more 9.03 cut off Page Down in lists of 642 to 704 pixels. With 712, the text had one line.
    for width in (644, 656, 680, 704):
        assert (
            "C-more cuts off the texts on its buttons that have two lines. For the texts, make "
            in (warned(width, 12))
        )
    assert warned(712, 12) == ""
    assert "cuts off" in warned(690, 13)
    assert "cuts off" not in warned(640, 11)


def test_each_button_of_the_list_has_its_own_icon() -> None:
    assert len(set(_ICON_LINES.values())) == len(_ICON_LINES) == 9


@pytest.mark.filterwarnings("ignore:.* below the smallest")
def test_the_preview_breaks_the_text_of_a_button_as_c_more_did() -> None:
    # Of these six, C-more 9.03 broke only Page Down in a list of 464 pixels.
    obj = replace(_add(settings={"buttons.font": Font("Arial", 9)}), rect=Rect(0, 0, 464, 240))
    assert _texts(obj)[:7] == [
        "Page Up", "Page", "Down", "Line Up", "Line Down", "Detail", "Confirm",
    ]  # fmt: skip


def test_a_list_without_buttons_can_be_narrow() -> None:
    assert _place(width=200, settings={"buttons.shown": False}).rect.width == 200


@pytest.mark.parametrize(
    ("theme", "settings", "least"),
    [
        (PLANT_LIGHT, {}, 146),
        (CLASSIC, {}, 162),
        (PLANT_LIGHT, {"header.title": False}, 125),
        (PLANT_LIGHT, {"buttons.shown": False}, 107),
    ],
)
def test_a_list_has_room_for_three_alarms(
    theme: Theme, settings: dict[str, Any], least: int
) -> None:
    problem = _warned(theme, height=least - 1, settings=settings)
    assert "no room for 3 alarms" in problem and f"at least {least} pixels high" in problem
    # The example has two active alarms. The preview shows the third row of all alarms too.
    obj = _place(theme, height=least, settings=settings | {"summary": "show_all_alarms"})
    assert [text for text in _texts(obj) if text.startswith("Message-")] == [
        f"Message-{number}" for number in "321"
    ]


def test_a_list_with_no_room_for_an_alarm_is_an_error() -> None:
    # A row of the list is 21 pixels high.
    assert "no room for 3 alarms" in _warned(height=146 - 2 * 21)
    for height in (10, 146 - 2 * 21 - 1):
        with pytest.raises(LayoutError) as caught:
            _place(height=height)
        (problem,) = caught.value.problems
        assert problem.endswith("no room for an alarm. Make the list at least 146 pixels high.")


def test_a_list_of_one_pixel_has_buttons_without_a_width() -> None:
    def fill() -> None:
        with Panel(PANEL_7IN), Screen(1, "Test"), row():
            button("Go", tag="Bit", width=768)
            alarm_list()

    errors, found = report(fill)
    assert errors == ()
    assert any("Each of its 6 buttons is 0 pixels wide" in text for text in found)


def test_a_list_that_other_objects_leave_no_room_for_is_a_warning() -> None:
    def fill() -> None:
        with Panel(PANEL_7IN), Screen(1, "Test"):
            for name in "ABC":
                numeric_entry(name, tag=name)
            alarm_list()

    errors, (problem,) = report(fill)
    assert errors == () and re.search("needs [0-9]+ pixels of height", problem)
    # Three entries of 96 pixels and three gaps leave 112 pixels, too few for a list that grows.
    assert _place().rect.height == 240
    assert _place(grow=1).rect.height == 448


@pytest.mark.parametrize("order", [(5,), (0, 1, 2, 3, 4, 5, 6, 7, 7)])
def test_an_order_without_each_column_is_refused(order: Any, tmp_path: Path) -> None:
    obj = AlarmMessage2("AL", RECT, column_order=order)
    with pytest.raises(
        ValueError, match="column_order is .* Pass each of these once: 'row_number', "
    ):
        write_ea9(tmp_path / "a.eap9", [objects.Screen(1, "One", (obj,))], [])


def _texts(obj: AlarmMessage2) -> list[str]:
    svg = to_svg(objects.Screen(1, "Test", (obj,)), PANEL_7IN)
    assert "Not shown" not in svg
    return re.findall(r"<text[^>]*>([^<]*)</text>", svg)


def test_the_preview_shows_the_columns_the_rows_and_the_buttons() -> None:
    buttons = ["Page Up", "Page Down", "Line Up", "Line Down", "Detail", "Confirm"]
    time = "22-Dec-26 14:05:36"
    active = _texts(_add())
    assert active == [
        *buttons, "Alarm Summary", "Message", "Activated",
        "Message-2", time, "Message-1", time,
    ]  # fmt: skip
    past = _texts(_add(history=True))
    assert past == [
        *buttons, "Historical Alarm View", "Message", "Activated", "Confirmed", "Deactivated",
        "Message-3", time, "Message-2", time, "Message-1", time,
    ]  # fmt: skip


def test_the_preview_shows_a_button_that_has_no_value() -> None:
    buttons = AlarmButtons(True, (False, False, False, True, False))
    assert _texts(_alarms(buttons=buttons))[:6] == [
        "Page Up", "Page Down", "Detail", "Clear All", "Confirm", "Confirm All",
    ]  # fmt: skip


def test_the_preview_marks_columns_that_are_out_of_view() -> None:
    def svg(width: int) -> str:
        return to_svg(objects.Screen(1, "Test", (_place(width=width, history=True),)), PANEL_7IN)

    mark = 'stroke="#808080" stroke-dasharray'
    assert mark not in svg(690)
    narrow = svg(430)
    assert mark in narrow and "#ff0000" not in narrow
    assert "Message-1" in narrow and "Deactivated" not in narrow


def test_the_preview_follows_the_settings() -> None:
    changed = _texts(
        _alarms(
            header=AlarmHeader(True, False),
            columns=replace(_ACTIVE, alarm_number=True),
            column_order=(0, 1, 2, 5, 4, 3, 6, 7, 8),
            date_format=YearDate.MM_DD_DASHES,
            time_format=ClockTime.HOURS_12,
            sort=AlarmSort(order=SortOrder.DESCENDING),
            summary=AlarmFilter.SHOW_ACTIVE_ALARMS_ONLY,
            buttons=AlarmButtons(False),
        )
    )
    time = "12-22 02:05 PM"
    assert changed == [
        "Message", "Event No", "Activated", "Message-1", "1", time, "Message-2", "2", time,
    ]  # fmt: skip
    assert _texts(_alarms(header=AlarmHeader(False), view=AlarmView.ALARM_COUNT))[-1] == "Message-1"


@pytest.mark.parametrize(
    ("summary", "numbers"),
    [(None, "321"), (0, "321"), (1, "21"), (2, "3"), (3, "32"), (4, "1")],
)
def test_the_preview_follows_the_filter(summary: int | None, numbers: str) -> None:
    kind = None if summary is None else AlarmFilter(summary)
    found = [text for text in _texts(_alarms(summary=kind)) if text.startswith("Message-")]
    assert found == [f"Message-{number}" for number in numbers]


@pytest.mark.parametrize(
    ("history", "settings", "numbers"),
    [
        (False, {}, "21"),
        (False, {"sort.order": SortOrder.ASCENDING}, "21"),
        (False, {"sort.order": SortOrder.DESCENDING}, "12"),
        (False, {"sort.enabled": False}, "12"),
        (True, {}, "321"),
        (True, {"sort.order": SortOrder.ASCENDING}, "123"),
        (True, {"sort.order": SortOrder.DESCENDING}, "321"),
        (True, {"sort.enabled": False}, "321"),
    ],
)
def test_the_preview_has_the_order_of_the_simulator(
    history: bool, settings: dict[str, Any], numbers: str
) -> None:
    # C-more's simulator showed each view in this order. Message-1 is the oldest alarm.
    found = _texts(_add(history=history, settings=settings))
    messages = [text for text in found if text.startswith("Message-")]
    assert messages == [f"Message-{number}" for number in numbers]


@pytest.mark.parametrize(
    ("order", "numbers"), [({}, "12"), ({"sort.order": SortOrder.DESCENDING}, "21")]
)
def test_a_list_by_alarm_number_starts_with_the_lowest(order: dict[str, Any], numbers: str) -> None:
    obj = _add(settings={"sort.item": SortItem.ALARM_NUMBER, **order})
    # The theme sets an order only for a list that is sorted by time.
    assert obj.sort.order == order.get("sort.order")
    svg = to_svg(objects.Screen(1, "Test", (obj,)), PANEL_7IN)
    assert re.findall(r">Message-(\d)<", svg) == list(numbers)


@pytest.mark.skipif(sys.platform != "win32", reason="Jet runs only on Windows")
def test_the_project_of_the_live_import_test_can_be_written(tmp_path: Path) -> None:
    screens, tags = build_ea9_messages()
    write_ea9(tmp_path / "a.eap9", screens, tags)
