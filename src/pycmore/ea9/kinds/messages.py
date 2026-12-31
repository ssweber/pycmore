"""The messages and the alarms of the project."""

from __future__ import annotations

import math
from collections.abc import Iterator, Mapping
from dataclasses import KW_ONLY, dataclass, field, replace
from enum import IntEnum
from typing import TYPE_CHECKING, Any, ClassVar, Self, Unpack

from ...tags import TagDataType
from .._calls import Call, Common, adds
from .._draw import (
    DEFAULT_FONT,
    LIGHT_GRAY,
    PAD,
    WHITE,
    Box,
    Canvas,
    Face,
    Lines,
    TextFlaw,
    add_text,
    hex_color,
    rect_element,
    side_of,
    stroke_element,
)
from .._fonts import Font
from .._object import Label, ProjectContents, StyledObject, ValueStyle, with_fields
from .._schema import (
    COLOR,
    END,
    FONT,
    FRAME_TYPE,
    LABEL,
    NAME,
    NO_INTERLOCK,
    ON_OFF,
    VISIBILITY,
    WHOLE_NUMBERS,
    Alignment,
    Each,
    Frame,
    Int,
    Prop,
    TagTypes,
    choice,
    group,
    listed,
    rows,
    tag_row,
)
from .._sizes import FONTS, TOUCH
from .._values import shown
from .._warned import NAME as OBJECT
from .._warned import Flaw

if TYPE_CHECKING:
    from .._rect import Rect
    from .._settings import AlarmListSettings, TextLookupSettings
    from ..themes import Theme

__all__ = [
    "ALARM_BUTTONS",
    "RESET_COUNT",
    "AlarmButtons",
    "AlarmColors",
    "AlarmColumn",
    "AlarmColumns",
    "AlarmFilter",
    "AlarmHeader",
    "AlarmMessage2",
    "AlarmRows",
    "AlarmSort",
    "AlarmView",
    "ClockTime",
    "LookupText",
    "SelectedRow",
    "SortItem",
    "SortOrder",
    "YearDate",
    "alarm_list",
    "text_lookup",
]

WHOLE = TagTypes(
    frozenset(map(TagDataType, WHOLE_NUMBERS)) - {TagDataType.DISCRETE},
    "Pass a tag that holds a whole number.",
)


@dataclass(frozen=True)
class LookupText(StyledObject):
    """Shows the message with the number that is in the tag.

    The messages are those of the message database of the project that you import the screen into.
    Each message has its own colors and font there. `write_ea9` writes no messages. The preview
    shows the word Message instead.
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *tag_row(WHOLE, writes=False),
        *rows(("alignment", 0x228F, choice(Alignment))),
        *LABEL,
        *VISIBILITY,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = ("reading",)
    DRAWN: ClassVar[frozenset[str]] = frozenset({"alignment"})

    _: KW_ONLY
    tag: str | None = None
    alignment: Alignment | None = None
    label: Label = field(default_factory=Label)

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        return {"frame": theme.frame}

    def guess(self) -> str | None:
        value = self.seen.get(self.tag)
        return None if value is None else f"The picture does not show the message {value}."

    def face(self, state: str) -> Face:
        lines = Lines(("Message",), DEFAULT_FONT)
        # C-more offers no font with less than 8 points for a message.
        least = Font("Arial", 8)
        return Face(lines, ValueStyle(), self.alignment, sunken=True, example=least)


@adds(LookupText, size=(None, 96), small=(None, TOUCH), prefix="MD")
def text_lookup(label: str, *, tag: object, **common: Unpack[Common[TextLookupSettings]]) -> None:
    """Add the text of the message with the number in *tag*, with *label* above it.

    The messages are those of the message database of the project that you import the screen into.
    Each message has its own colors and font there. `write_ea9` writes no messages. `pycmore push`
    can add them to that project. *tag* must hold a whole number.

    For a C-more Micro, pass the messages to `write_micro`. A message has no background of its own there. If the
    object is too low or too narrow for a character of the message, it is empty, and `write_micro` warns you.

    If the project has no message with the number in *tag*, the operator sees an error text, such as
    "MESSAGE 3 NOT PROGRAMMED" in C-more's simulator. For 0, the simulator shows nothing. The simulator of
    C-more Micro shows nothing for any number without a message. So add a message for each number that the tag
    can have.
    """
    call = Call("text_lookup", label, common)
    call.label(label)
    call.tag(tag)
    call.place("reading")


class AlarmView(IntEnum):
    """What an alarm list shows."""

    ALARM_SUMMARY = 0
    ALARM_COUNT = 1
    HISTORICAL_ALARM_VIEW = 3


class AlarmFilter(IntEnum):
    """Which alarms the Alarm Summary shows.

    In C-more's simulator, an alarm that ended before anybody confirmed it is not active.
    `"show_all_alarms"`, `"show_deactivated_alarms_only"` and `"show_unconfirmed_alarms_only"` show it.
    The last of them also shows the active alarms without a confirmation. All alarms of that test
    needed one.

    In the simulator, a confirmation in a list with `"show_active_alarms_only"` does not show in a
    list with another filter, and the other way around. In that of the EA9 editor, it shows in every list.
    `alarm_list` says which filter to use where operators confirm.
    """

    SHOW_ALL_ALARMS = 0
    SHOW_ACTIVE_ALARMS_ONLY = 1
    SHOW_DEACTIVATED_ALARMS_ONLY = 2
    SHOW_CONFIRMED_ALARMS_ONLY = 3
    SHOW_UNCONFIRMED_ALARMS_ONLY = 4


class SelectedRow(IntEnum):
    """The mark of the selected row. Only `"fill"` uses the setting `selected_text_color`."""

    RECTANGLE = 0
    UNDERLINE = 1
    FILL = 2
    NONE = 3


class YearDate(IntEnum):
    """How an alarm list writes a date, as 22-Dec-26, 22/12/26, or 22-12-26 with `_dashes`."""

    DD_MMM_YY = 0
    YYYY_MM_DD_DASHES = 1
    YY_MM_DD_DASHES = 2
    MM_DD_YY_DASHES = 3
    DD_MM_YY_DASHES = 4
    MM_DD_DASHES = 5
    YYYY_MM_DD = 6
    YY_MM_DD = 7
    MM_DD_YY = 8
    DD_MM_YY = 9
    MM_DD = 10


class ClockTime(IntEnum):
    """How an alarm list writes a time: 14:05:36, 14:05, 02:05:36 PM or 02:05 PM, in this order."""

    HOURS_24_SECONDS = 0
    HOURS_24 = 1
    HOURS_12_SECONDS = 2
    HOURS_12 = 3


class SortItem(IntEnum):
    """The column that an Alarm Summary is sorted by."""

    ACTIVATED = 0
    ALARM_NUMBER = 1
    MESSAGE = 2
    CONFIRM_TEXT = 3
    CONFIRMED = 5
    DEACTIVATED = 6


class SortOrder(IntEnum):
    """The order of an alarm list, by the name that the editor gives it.

    In C-more's simulator, `"ascending"` puts the newest alarm at the top of an Alarm Summary that is
    sorted by `"activated"`. In the Historical Alarm View, `"descending"` does that. In an
    Alarm Summary that is sorted by `"alarm_number"`, `"ascending"` puts the lowest number at the top.
    Nobody has tried the other columns.
    """

    ASCENDING = 0
    DESCENDING = 1


class AlarmColumn(IntEnum):
    """The columns of an alarm list, from left to right. Name each one once.

    `"cursor_icon"` marks the selected row, and `"status_icon"` says whether an alarm is confirmed.
    """

    ROW_NUMBER = 0
    CURSOR_ICON = 1
    STATUS_ICON = 2
    ACTIVATED = 3
    ALARM_NUMBER = 4
    MESSAGE = 5
    CONFIRM_TEXT = 6
    DEACTIVATED = 7
    CONFIRMED = 8


@dataclass(frozen=True)
class AlarmHeader:
    """The title and the row with the names of the columns."""

    shown: bool | None = True
    title: bool | None = True
    text_color: int | None = None
    back_color: int | None = None
    font: Font | None = None


@dataclass(frozen=True)
class AlarmRows:
    """The rows of the list.

    `characters` is the width of the column with the messages. With `auto_expand`, a message with
    more characters covers the columns next to it. `selected_text_color` has an
    effect only if `selected` is `"fill"`.
    """

    back_color: int | None = None
    font: Font | None = None
    characters: int | None = None
    auto_expand: bool | None = True
    grid: bool | None = None
    grid_color: int | None = None
    touch: bool | None = None
    selected: SelectedRow | None = None
    selected_text_color: int | None = None
    selected_back_color: int | None = None


@dataclass(frozen=True)
class AlarmColors:
    """The colors of the alarms in one state."""

    text_color: int | None = None
    back_color: int | None = None
    text_blink: bool | None = None


@dataclass(frozen=True)
class AlarmColumns:
    """The columns of the list. The column with the message always shows.

    `cursor_icon` marks the selected row, and `status_icon` says whether an alarm is confirmed.
    `Theme.style` sets `confirmed` and `deactivated` if they are None.
    """

    cursor_icon: bool | None = True
    status_icon: bool | None = True
    row_number: bool | None = False
    alarm_number: bool | None = False
    activated: bool | None = True
    confirm_text: bool | None = False
    deactivated: bool | None = None
    confirmed: bool | None = None


@dataclass(frozen=True)
class AlarmButtons:
    """The buttons of the list.

    `each` has True or False for each of the ten `ALARM_BUTTONS`. C-more shows a button that has no
    value, so `write_ea9` refuses fewer values. The first three must be False, because the editor
    does not offer these buttons. Reset Count is only for `"alarm_count"`. Clear All is off
    by default, because it clears every alarm of the panel, also those that the list does not show.
    """

    shown: bool | None = True
    each: tuple[bool | None, ...] | None = (False,) * 3 + (True,) * 4 + (False,) * 3
    font: Font | None = None


@dataclass(frozen=True)
class AlarmSort:
    """The order of the alarms when the screen opens.

    If `order` is None and the list is sorted by `"activated"`, the default of `item`,
    `Theme.style` sets `order` so that the newest alarm is at the top. For another `item`, the
    default is C-more's own, `"ascending"`. With `touch_header`, the operator can press the name of a
    column to turn the order. It is on if it is None.
    """

    enabled: bool | None = True
    item: SortItem | None = None
    order: SortOrder | None = None
    touch_header: bool | None = None


def _colors(name: str, text: int, back: int, *blink: int) -> tuple[Prop, ...]:
    blinks = [("text_blink", key, ON_OFF) for key in blink]
    return group(name, ("text_color", text, COLOR), ("back_color", back, COLOR), *blinks)


ALARM_BUTTONS = (
    "Alarm Summary",
    "Alarm Count",
    "Alarm History",
    "Page Up/Down",
    "Line Up/Down",
    "Details",
    "Confirm",
    "Confirm All",
    "Reset Count",
    "Clear All",
)
"""The buttons of an alarm list, in the order of `AlarmButtons.each`."""
RESET_COUNT, _CLEAR_ALL = 8, 9
# The order on the screen. Clear All is next to Details.
_BUTTON_ORDER = (3, 4, 5, _CLEAR_ALL, 6, 7, RESET_COUNT)
# A list with room for fewer alarms gets a warning. One with room for none is refused.
_ROWS = 3
# The fields of `AlarmColumns` by the number of each `AlarmColumn`. The message has no field.
_COLUMNS = tuple(column.name.lower() for column in AlarmColumn)
# The order that C-more 9.03 shows for a list without `column_order`.
_DEFAULT_ORDER = (1, 0, 2, 4, 5, 6, 3, 8, 7)
# What the preview shows. C-more 9.03 draws the buttons 39 pixels high, whatever the size of the
# list and of the font. The widths of the columns are those of a list with the font Arial 11.
_BUTTON_HEIGHT = 39
_LEAST_FONT = 9  # The smallest size in points that pycmore chooses for the texts of the buttons.
_BESIDE = 22  # What the icon of a button takes from the width of its text.
# How wide each side of the frame is on a button, as measured in C-more 9.03. In the other frames, it is 4 pixels.
_BUTTON_SIDES = {
    **dict.fromkeys((Frame.NONE, Frame.SIMPLE), 1),
    Frame.GRAY_2: 3,
    **dict.fromkeys(
        (
            Frame.AQUA,
            Frame.BLACK,
            Frame.CLASSIC,
            Frame.GRAY_3,
            Frame.GRAY_4,
            Frame.GRAY_5,
            Frame.GREEN,
        ),
        5,
    ),
    **dict.fromkeys((Frame.THREE_D_1, Frame.THREE_D_2), 8),
}
# The width of the column with the messages if `AlarmRows.characters` is None, for each pixel of the
# font size. In a wide list, the column fills the space that the others leave.
_MESSAGE_WIDTH = 160 / 11
_HEADINGS = {
    "row_number": ("No", 48),
    "cursor_icon": ("", 12),
    "status_icon": ("", 20),
    "alarm_number": ("Event No", 78),
    "message": ("Message", 0),
    "confirm_text": ("Confirm", 70),
    "activated": ("Activated", 0),
    "confirmed": ("Confirmed", 0),
    "deactivated": ("Deactivated", 0),
}
_DATES = (
    "22-Dec-26",
    "2026-12-22",
    "26-12-22",
    "12-22-26",
    "22-12-26",
    "12-22",
    "2026/12/22",
    "26/12/22",
    "12/22/26",
    "22/12/26",
    "12/22",
)
_TIMES = ("14:05:36", "14:05", "02:05:36 PM", "02:05 PM")
_VIEWS = {
    AlarmView.ALARM_COUNT: "Alarm Count",
    AlarmView.HISTORICAL_ALARM_VIEW: "Historical Alarm View",
}
_STATES = ("active", "active_confirmed", "inactive", "count")
# The states that a row can have with each filter of the Alarm Summary. An alarm that ended can be
# confirmed or not, and it has the same colors.
_FILTERS: dict[AlarmFilter | None, tuple[str, ...]] = {
    AlarmFilter.SHOW_ACTIVE_ALARMS_ONLY: ("active", "active_confirmed"),
    AlarmFilter.SHOW_DEACTIVATED_ALARMS_ONLY: ("inactive",),
    AlarmFilter.SHOW_CONFIRMED_ALARMS_ONLY: ("active_confirmed", "inactive"),
    AlarmFilter.SHOW_UNCONFIRMED_ALARMS_ONLY: ("active", "inactive"),
}
# The columns that the editor offers for the view ALARM_COUNT, and those that sort it.
_COUNT_COLUMNS = ("cursor_icon", "alarm_number", "message")
_COUNT_SORT = (None, SortItem.ACTIVATED, SortItem.ALARM_NUMBER, SortItem.MESSAGE)
_TIMED = ("activated", "confirmed", "deactivated")
_HIDDEN = 16  # The width of the mark for columns that are out of view.
# The icon of each button, as lines around its middle.
_ICON = 16
_ICON_LINES = {
    "Page Up": "M-7 0L0 -7L7 0M-7 7L0 0L7 7",
    "Page Down": "M-7 -7L0 0L7 -7M-7 0L0 7L7 0",
    "Line Up": "M-7 3L0 -4L7 3",
    "Line Down": "M-7 -3L0 4L7 -3",
    "Confirm": "M-7 0L-2 5L7 -5",
    "Confirm All": "M-7 -3L-2 2L7 -8M-7 2L-2 7L7 -3",
    "Clear All": "M-7 -5H7M-3 -5V-7H3V-5M-5 -5L-4 7H4L5 -5M0 -2V4",
    "Reset Count": "M5 -5A7 7 0 1 0 7 0M6 -9V-4H1M-2 -2V3M2 -2V3",
    "Detail": "M-7 0a7 7 0 1 0 14 0a7 7 0 1 0 -14 0M0 -1V4M0 -4V-3",
}
_SELECTED = 50  # C-more draws a blue rectangle around the selected row.


@dataclass(frozen=True)
class AlarmMessage2(StyledObject):
    """A list of alarms. The editor calls it Alarm List.

    The object names no alarm. It shows those of the project that it is in, if their Alarm action
    has `show_in_list` on. C-more calls that Show in Alarm Objects. `write_ea9` writes no alarms. The
    preview shows alarms that it makes up.

    `column_order` has the `AlarmColumn` at each place from the left. It names every column, also one
    that the list does not show. Every column with a time uses `date_format` and `time_format`.

    `write_ea9` refuses a setting of something that the list does not show, such as the colors of a
    state that `summary` leaves out, or `date_format` if no column has a time. It also refuses an
    interlock in `extra`, because C-more drops it.
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *rows(("view", 0x26A7, choice(AlarmView)), ("summary", 0x27CD, choice(AlarmFilter))),
        *group(
            "header",
            ("shown", 0x17AF, ON_OFF),
            ("title", 0x17AE, ON_OFF),
            ("text_color", 0x3105, COLOR),
            ("back_color", 0x3106, COLOR),
            ("font", 0x312D, FONT),
        ),
        *group(
            "rows",
            ("back_color", 0x3107, COLOR),
            ("font", 0x3133, FONT),
            ("characters", 0x37B5, Int(1, 128)),
            ("auto_expand", 0x17A4, ON_OFF),
            ("grid", 0x17AC, ON_OFF),
            ("grid_color", 0x3108, COLOR),
            ("touch", 0x17C9, ON_OFF),
            ("selected", 0x27BB, choice(SelectedRow)),
            ("selected_text_color", 0x30FD, COLOR),
            ("selected_back_color", 0x30FE, COLOR),
        ),
        *_colors("active", 0x30FF, 0x3100, 0x17A9),
        *_colors("active_confirmed", 0x3101, 0x3102, 0x17AA),
        *_colors("inactive", 0x3103, 0x3104, 0x17AB),
        *_colors("count", 0x3128, 0x3129),
        # C-more 9.03 has one format for the dates and one for the times of every column. It takes
        # those of the column Activated, and drops the formats of the other two. It also drops
        # AM2_USEDATE_* and AM2_USETIME_*, which turn the date or the time of a column off.
        *rows(
            ("date_format", 0x27BF, choice(YearDate)),
            ("time_format", 0x27C0, choice(ClockTime)),
        ),
        *group(
            "columns",
            ("cursor_icon", 0x17CE, ON_OFF),
            ("status_icon", 0x17CF, ON_OFF),
            ("row_number", 0x17B9, ON_OFF),
            ("alarm_number", 0x17B0, ON_OFF),
            ("activated", 0x17B2, ON_OFF),
            ("confirm_text", 0x17B1, ON_OFF),
            ("deactivated", 0x17B4, ON_OFF),
            ("confirmed", 0x17B3, ON_OFF),
        ),
        *rows(("column_order", 0xB7BA, Each(choice(AlarmColumn), 9, gaps=False))),
        *group(
            "buttons",
            ("shown", 0x17A5, ON_OFF),
            ("each", 0x97A6, Each(ON_OFF, len(ALARM_BUTTONS))),
            ("font", 0x3137, FONT),
        ),
        *group(
            "sort",
            ("enabled", 0x17B8, ON_OFF),
            ("item", 0x27CC, choice(SortItem)),
            ("order", 0x27CA, choice(SortOrder)),
            ("touch_header", 0x17D0, ON_OFF),
        ),
        *VISIBILITY,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = ("reading",)
    PRESSABLE: ClassVar[bool] = True
    REFUSED_EXTRA: ClassVar[Mapping[int, str]] = NO_INTERLOCK
    DRAWN: ClassVar[frozenset[str]] = frozenset(
        {"view", "summary", "date_format", "time_format", "column_order"}
        | {"sort.enabled", "sort.order"}
        | {f"header.{name}" for name in ("shown", "title", "text_color", "back_color", "font")}
        | {f"rows.{name}" for name in ("back_color", "font", "grid", "grid_color")}
        | {f"{state}.{name}" for state in _STATES for name in ("text_color", "back_color")}
        | {f"columns.{name}" for name in _COLUMNS if name != "message"}
        | {"buttons.shown", "buttons.each", "buttons.font"}
    )
    # The preview has no message that is too long for its column.
    NO_LOOK: ClassVar[frozenset[str | int]] = frozenset({"rows.auto_expand"})

    _: KW_ONLY
    view: AlarmView | None = None
    summary: AlarmFilter | None = None
    header: AlarmHeader = field(default_factory=AlarmHeader)
    rows: AlarmRows = field(default_factory=AlarmRows)
    active: AlarmColors = field(default_factory=AlarmColors)
    active_confirmed: AlarmColors = field(default_factory=AlarmColors)
    inactive: AlarmColors = field(default_factory=AlarmColors)
    count: AlarmColors = field(default_factory=AlarmColors)
    date_format: YearDate | None = YearDate.DD_MMM_YY
    time_format: ClockTime | None = ClockTime.HOURS_24_SECONDS
    columns: AlarmColumns = field(default_factory=AlarmColumns)
    column_order: tuple[AlarmColumn, ...] | None = None
    buttons: AlarmButtons = field(default_factory=AlarmButtons)
    sort: AlarmSort = field(default_factory=AlarmSort)

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        colors = {
            "header": theme.title,
            "active": theme.danger,
            "active_confirmed": theme.warning,
            "inactive": theme.reading,
            "count": theme.reading,
        }
        found: dict[str, Any] = {"frame": theme.frame}
        if self.rows.grid is not False:
            found["rows.grid_color"] = theme.label.text
        if self.sort.enabled is not False and not self.sort.item:
            # The newest alarm is at the top. `SortOrder` describes how the two views differ.
            past_view = self._view() == AlarmView.HISTORICAL_ALARM_VIEW
            found["sort.order"] = SortOrder.DESCENDING if past_view else SortOrder.ASCENDING
        past = self._view() != AlarmView.ALARM_COUNT and not self._shows_only_active()
        for name, pair in colors.items():
            found |= {f"{name}.text_color": pair.text, f"{name}.back_color": pair.back}
        return found | {
            "header.font": theme.label_font,
            "rows.font": theme.label_font,
            "buttons.font": self._button_font(theme),
            "rows.back_color": theme.reading.back,
            # An active alarm has no time in the column Deactivated, and an icon shows whether it is
            # confirmed. A row of the past alarms has a time only in the column of its own event.
            "columns.confirmed": past,
            "columns.deactivated": past,
        }

    def as_read(self, project: ProjectContents) -> tuple[Self, list[tuple[str, object, str]]]:
        obj, notes = super().as_read(project)
        each = obj.buttons.each or ()
        if (
            len(each) <= RESET_COUNT
            or not each[RESET_COUNT]
            or obj._view() == AlarmView.ALARM_COUNT
        ):
            return obj, notes
        without = (*each[:RESET_COUNT], False, *each[RESET_COUNT + 1 :])
        why = f"[{RESET_COUNT}], the button Reset Count, has no effect. Only the view 'alarm_count' has it."
        return with_fields(obj, {"buttons.each": without}), [*notes, ("buttons.each", each, why)]

    def problems(self, project: ProjectContents) -> Iterator[str]:
        order = self.column_order
        if order is not None and sorted(order) != list(range(len(_COLUMNS))):
            yield (
                f"column_order is {shown(order)}. Pass each of these once: {listed(AlarmColumn)}."
            )
        each = self.buttons.each
        if self.buttons.shown is not False and (problem := _button_problem(each, self._view())):
            yield f"buttons.each is {shown(each)}. {problem}"

    def ignored(self) -> dict[str, str]:
        view, found = self._view(), {}
        in_count = view == AlarmView.ALARM_COUNT
        if view != AlarmView.ALARM_SUMMARY:
            found["summary"] = (
                "it is only for the Alarm Summary, which alarm_list() shows without history=True."
            )
        # The colors of a state that no row of the list has.
        if view == AlarmView.ALARM_SUMMARY and self.summary is not None:
            why = f"summary is {shown(self.summary)}. Pass another summary with it."
        else:
            why = f"view is {shown(view)}."
        found |= {state: why for state in _STATES if state not in self._shown_states()}
        if not in_count:
            found["count"] = (
                "it is only for the view 'alarm_count'. alarm_list() does not show that."
            )
        # The columns that the view does not have, and the format of a time that no column shows.
        for name in _COLUMNS:
            if name != "message" and in_count and name not in _COUNT_COLUMNS:
                found[f"columns.{name}"] = "the view 'alarm_count' does not have this column."
        if not set(_TIMED) & set(self._shown_columns()):
            why = "the list has no column with a time. Leave it out."
            found |= dict.fromkeys(("date_format", "time_format"), why)
        # The parts that are off.
        for switch, on, paths in (
            ("header.shown", self.header.shown, ("title", "text_color", "back_color", "font")),
            ("rows.grid", self.rows.grid, ("grid_color",)),
            ("buttons.shown", self.buttons.shown, ("each", "font")),
            ("sort.enabled", self.sort.enabled, ("item", "order", "touch_header")),
        ):
            if on is False:
                group = switch.partition(".")[0]
                why = f"{switch} is False. Leave one of them out."
                found |= {f"{group}.{path}": why for path in paths}
        if self.header.shown is False:
            why = "header.shown is False, and the list then has no header to touch."
            found.setdefault("sort.touch_header", f"{why} Leave one of them out.")
        if view == AlarmView.HISTORICAL_ALARM_VIEW:
            found["sort.item"] = "C-more always sorts past alarms by time. Leave it out."
        elif in_count and self.sort.item not in _COUNT_SORT:
            found["sort.item"] = "the view 'alarm_count' does not have this column."
        if self.rows.selected != SelectedRow.FILL:
            found["rows.selected_text_color"] = (
                "it is only for a selected row that is filled. Set rows.selected to 'fill'."
            )
        if self.rows.selected == SelectedRow.NONE:
            found["rows.selected_back_color"] = "rows.selected is 'none'. Leave one of them out."
        return found

    def keeps_font(self, project: ProjectContents) -> str | None:
        return "With larger letters, the list has room for fewer alarms."

    def _height_for(self, alarms: int) -> int:
        """Return the height of the list that shows *alarms* alarms."""
        height = 2 * self._edge() + alarms * _line_height(self.rows.font)
        if self._button_texts():
            height += _BUTTON_HEIGHT
        if self.header.shown is not False:
            height += (1 if self.header.title is False else 2) * _line_height(self.header.font)
        return height

    def size_problem(self, rect: Rect, *, touch: int, project: ProjectContents) -> str | None:
        if rect.height >= self._height_for(1):
            return None
        least = max(self._height_for(_ROWS), touch)
        needed = f"Make the list at least {least} pixels high{self.or_thinner_frame()}."
        return f"It has no room for an alarm. {needed}"

    def size_warning(self, rect: Rect, *, touch: int) -> str | None:
        edge = 2 * self._edge()
        # What is wrong, and what helps.
        found, least = list[tuple[str, str]](), rect.width < touch or rect.height < touch
        if count := len(self._button_texts()):
            width = max(0, rect.width - edge) // count
            if width < touch:
                each = f"Each of its {count} buttons" if count > 1 else "Its button"
                least = True
                helps = (
                    f" Make the list at least {count * touch + edge} pixels wide, or turn buttons off with "
                    "buttons.each in settings."
                )
                wrong = f"{each} is {width} pixels wide, and {touch} is recommended for a finger"
                found.append((wrong, helps))
        elif rect.width < touch:
            found.append((f"A width of {touch} pixels is recommended for a finger", ""))
        needed = self._height_for(_ROWS)
        if self._height_for(1) <= rect.height < needed:
            helps = f" Make the list at least {max(needed, touch)} pixels high."
            found.append((f"It has no room for {_ROWS} alarms", helps))
        elif self._height_for(1) <= rect.height < touch:
            found.append((f"A height of {touch} pixels is recommended for a finger", ""))
        if not found:
            return None
        text = " ".join(f"{wrong}.{helps}" for wrong, helps in found)
        short = ". ".join([f"{OBJECT} is {rect.width} x {rect.height}", *(w for w, _ in found)])
        kind = "small" if least else "text"
        return Flaw(text, kind=kind, short=short, advice=("Make it larger.",))

    def face(self, state: str) -> Face:
        # The frame and the background. `draw` adds the columns and the rows.
        font = self.rows.font or DEFAULT_FONT
        return Face(Lines(("",), font), ValueStyle(back_color=self.rows.back_color), empty=WHITE)

    def draw(self, canvas: Canvas, state: str) -> None:
        super().draw(canvas, state)
        rect = self.rect
        edge = self._edge()
        inside = Box(rect.x, rect.y, rect.width, rect.height).inset(edge, edge, edge, edge)
        buttons = self._button_texts()
        if buttons and inside.height >= _BUTTON_HEIGHT:
            strip = Box(inside.x, inside.bottom - _BUTTON_HEIGHT, inside.width, _BUTTON_HEIGHT)
            inside = inside.inset(0, 0, 0, _BUTTON_HEIGHT)
            self._draw_buttons(canvas, strip, buttons)
        columns = self._columns(inside.width)
        header, font = self.header, self.rows.font or DEFAULT_FONT
        lines: list[tuple[AlarmColors | AlarmHeader, Font, dict[str, str]]] = []
        if header.shown is not False:
            names = {name: _HEADINGS[name][0] for name in columns}
            lines.append((header, header.font or DEFAULT_FONT, names))
        lines += [(colors, font, texts) for colors, texts in self._alarms()]
        y = inside.y
        if header.shown is not False and header.title is not False:
            y += self._draw_line(
                canvas,
                inside,
                y,
                (
                    header,
                    header.font or DEFAULT_FONT,
                    {"": _VIEWS.get(self._view(), "Alarm Summary")},
                ),
                {"": inside.width},
            )
        selected: Box | None = None
        for line in lines:
            height = self._draw_line(canvas, inside, y, line, columns)
            if not height:
                break
            if line[0] is not header and selected is None:
                selected = Box(inside.x, y, inside.width, height)
            y += height
        if selected is not None:
            canvas.out.append(stroke_element(selected, hex_color(_SELECTED)))
        if sum(columns.values()) > inside.width:
            # The operator can scroll sideways to the other columns, so this is not a red mark.
            canvas.marks.append(
                stroke_element(
                    Box(inside.right - _HIDDEN, inside.y, _HIDDEN, max(y - inside.y, 0)),
                    "#808080",
                    ' stroke-dasharray="3 2"',
                )
            )

    def _edge(self) -> int:
        """Return the width of the frame on each side."""
        return max(1, side_of(self.shown_frame()))

    def _view(self) -> AlarmView:
        return AlarmView.ALARM_SUMMARY if self.view is None else self.view

    def _shows_only_active(self) -> bool:
        only_active = self.summary == AlarmFilter.SHOW_ACTIVE_ALARMS_ONLY
        return only_active and self._view() == AlarmView.ALARM_SUMMARY

    def _shown_states(self) -> tuple[str, ...]:
        """Return the states that a row of the list can have."""
        view = self._view()
        if view == AlarmView.ALARM_COUNT:
            return ("count",)
        if view == AlarmView.HISTORICAL_ALARM_VIEW:
            return _STATES[:3]
        return _FILTERS.get(self.summary, _STATES[:3])

    def _shown_columns(self) -> list[str]:
        """Return the columns that the list shows, from left to right."""
        # C-more puts the cursor icon first, whatever the order.
        order = [1, *(n for n in self.column_order or _DEFAULT_ORDER if n != 1)]
        return [
            name
            for name in (_COLUMNS[number] for number in order)
            if (name == "message" or getattr(self.columns, name) is not False)
            and (name in _COUNT_COLUMNS or self._view() != AlarmView.ALARM_COUNT)
        ]

    def _button_texts(self) -> list[str]:
        """Return the texts of the buttons that the list shows."""
        if self.buttons.shown is False:
            return []
        each = dict(enumerate(self.buttons.each or ()))
        texts: list[str] = []
        for number in _BUTTON_ORDER:
            # C-more shows a button that has no value.
            if each.get(number) is False:
                continue
            if number == RESET_COUNT and self._view() != AlarmView.ALARM_COUNT:
                continue
            name = ALARM_BUTTONS[number]
            up = name.removesuffix("/Down")
            texts += [name] if up == name else [up, f"{up.removesuffix('Up')}Down"]
        # The setting has the name Details. C-more writes Detail on the button.
        return ["Detail" if text == "Details" else text for text in texts]

    def _button_side(self) -> int:
        """Return how wide each side of the frame is on a button. It can differ from that of the list."""
        return _BUTTON_SIDES.get(self.shown_frame() or Frame.NONE, 4)

    def _two_lines(self, font: Font) -> bool:
        """Return True if two lines in *font* fit on a button."""
        return 2 * Lines(("",), font).label_height <= 42 - 2 * self._button_side()

    def _width_for_texts(self, font: Font) -> int:
        """Return the width of a list that shows the texts of its buttons in *font*.

        C-more 9.03 shows the texts of all buttons or of none. It breaks a text such as Page Down if
        two lines fit. A list without the button Confirm has the same limit.
        """
        text, gap = ("Confirm", 15.5) if self._two_lines(font) else ("Line Down", 17.27)
        if font.size % 3 == 1:
            gap -= 0.8  # Measured for Arial 10 and 13, which C-more draws a little narrower.
        needed = Lines((text,), font).width(text)[0] + gap + 2 * self._button_side()
        return math.ceil(len(self._button_texts()) * needed + 2 * (self._edge() - 1) + 1)

    def _width_for_whole_texts(self, font: Font) -> int:
        """Return the width of a list that shows the texts of its buttons in *font*, and all of each text."""
        needed, edges = self._width_for_texts(font), 2 * self._button_side()
        # C-more also breaks a text if two lines are too high, and then cuts them off. It did so with Arial 12
        # and 13 in the frame raised, but not with Arial 11 there, or with Arial 12 in the thinner frames.
        if 2 * Lines(("",), font).label_height > 50 - edges:
            texts = self._button_texts()
            widest = max((Lines((text,), font).width(text)[0] for text in texts), default=0)
            each = int(widest) + _BESIDE + edges
            needed = max(needed, len(texts) * each + 2 * self._edge())
        return needed

    def _fitting(self, font: Font) -> Font | None:
        """Return the largest font up to *font* in which C-more shows the texts of the buttons, or None."""
        sizes = range(font.size, _LEAST_FONT - 1, -1)
        fonts = (replace(font, size=size) for size in sizes)
        return next((f for f in fonts if self._width_for_whole_texts(f) <= self.rect.width), None)

    def _button_font(self, theme: Theme) -> Font | None:
        """Return the font that *theme* gives the buttons.

        A font that the author of the theme chose stays as it is. The standard font gets smaller in a narrow
        list. If C-more would show only icons in every size, it stays too, and the list gets a warning.
        """
        font = theme.alarm_button_font or theme.label_font
        if font is None or theme.alarm_button_font or font != FONTS["label_font"]:
            return font
        framed = self if self.shown_frame() is not None else replace(self, frame=theme.frame)
        return framed._fitting(font) or font

    def _draw_buttons(self, canvas: Canvas, strip: Box, texts: list[str]) -> None:
        font = self.buttons.font or DEFAULT_FONT
        width = strip.width // len(texts)
        room = width - _BESIDE - 2 * self._button_side()
        needed = self._width_for_whole_texts(font)
        with_texts = self._width_for_texts(font) <= self.rect.width
        if needed > self.rect.width:
            advice = f"For the texts, make the list at least {needed} pixels wide"
            if smaller := self._fitting(font):
                advice += (
                    f", or set buttons.font in settings to {smaller.size} points, if your operators can read "
                    "that"
                )
            elif font.size > _LEAST_FONT:
                least = self._width_for_texts(replace(font, size=_LEAST_FONT))
                advice = (
                    f"For texts of {_LEAST_FONT} points, make the list at least {least} pixels wide, and "
                    f"for {font.size} points at least {needed}"
                )
            what = "shows only the icons of its buttons, because their texts do not fit"
            if with_texts:
                what = "cuts off the texts on its buttons that have two lines"
            canvas.flag(
                TextFlaw.of(f"C-more {what}", f"{advice}."),
                *(strip.x, strip.y, strip.width, strip.height),
            )
        for n, text in enumerate(texts):
            button = Box(strip.x + n * width, strip.y, width, strip.height)
            canvas.out.append(rect_element(button, hex_color(12)))
            canvas.out.append(stroke_element(button, "#808080"))
            broken = Lines((text,), font).text_width(text, micro=False)[0] > room
            lines = Lines(tuple(text.split()) if broken else (text,), font)
            wide = math.ceil(max(lines.width(line)[0] for line in lines.lines))
            left = button.x + (width - _ICON - (5 + wide if with_texts else 0)) // 2
            x, y = left + _ICON // 2, button.y + button.height // 2
            canvas.out.append(
                f'<path d="{_ICON_LINES[text]}" transform="translate({x} {y})" '
                'fill="none" stroke="#000000" stroke-width="2"/>'
            )
            if with_texts:
                beside = Box(left + _ICON + 5, button.y, wide, button.height)
                add_text(canvas, lines, beside, 0, checked=True)

    def _columns(self, width: int) -> dict[str, int]:
        """Return the width of each column that the list shows, from left to right.

        Together they can be wider than the list, which has *width* pixels.
        """
        font = self.rows.font or DEFAULT_FONT
        found = {}
        for name in self._shown_columns():
            found[name] = _HEADINGS[name][1]
            if name in _TIMED:
                text = self._time()
                found[name] = int(Lines((text,), font).width(text)[0]) + 4 * PAD
        least = int(_MESSAGE_WIDTH * Lines(("",), font).size)
        found["message"] = max(width - sum(found.values()), least)
        return found

    def _time(self) -> str:
        """Return a date and a time as the list writes them."""
        return f"{_DATES[self.date_format or 0]} {_TIMES[self.time_format or 0]}"

    def _alarms(self) -> list[tuple[AlarmColors, dict[str, str]]]:
        """Return the colors and the texts of the rows, from top to bottom."""
        view = self._view()
        if view == AlarmView.ALARM_COUNT:
            return [(self.count, {"alarm_number": "1", "message": "Message-1"})]
        past = view == AlarmView.HISTORICAL_ALARM_VIEW
        shown_states = self._shown_states()
        if not past and self.summary == AlarmFilter.SHOW_UNCONFIRMED_ALARMS_ONLY:
            shown_states = ("active",)  # The example that ended is confirmed.
        found = []
        for n, state in enumerate(_STATES[:3]):
            if state not in shown_states:
                continue
            colors = getattr(self, state)
            times = _TIMED[n : n + 1] if past else _TIMED[: n + 1]
            texts = dict.fromkeys(times, self._time())
            number = str(n + 1)
            texts |= {"message": f"Message-{number}", "row_number": number, "alarm_number": number}
            found.append((colors, texts))
        descending = self.sort.order == SortOrder.DESCENDING
        if self.sort.enabled is False:
            newest_first = past
        else:
            by_number = self.sort.item == SortItem.ALARM_NUMBER
            newest_first = descending if past or by_number else not descending
        return found[::-1] if newest_first else found

    def _draw_line(
        self,
        canvas: Canvas,
        inside: Box,
        y: int,
        line: tuple[AlarmColors | AlarmHeader, Font, dict[str, str]],
        columns: dict[str, int],
    ) -> int:
        """Draw a line of the list at *y* and return its height, or 0 if it does not fit."""
        colors, font, texts = line
        height = _line_height(font)
        if y + height > inside.bottom:
            return 0
        back = LIGHT_GRAY if colors.back_color is None else colors.back_color
        canvas.out.append(rect_element(Box(inside.x, y, inside.width, height), hex_color(back)))
        grid = hex_color(self.rows.grid_color or 0)
        x = inside.x
        for name, wide in columns.items():
            if x >= inside.right:
                break
            cell = Box(x, y, min(wide, inside.right - x), height)
            if self.rows.grid is not False:
                canvas.out.append(stroke_element(cell, grid))
            text = texts.get(name)
            if text and (cell.width == wide or Lines((text,), font).width(text)[0] < cell.width):
                left = name == "message" and colors is not self.header
                side = Alignment.LEFT if left else Alignment.CENTER
                add_text(canvas, Lines((text,), font), cell, colors.text_color or 0, side)
            x += wide
        return height


def _line_height(font: Font | None) -> int:
    """Return the height of a line of the list with *font*."""
    return Lines(("",), font or DEFAULT_FONT).line_height + 4


def _button_problem(each: tuple[bool | None, ...] | None, view: AlarmView) -> str | None:
    """Return why C-more would not show the buttons that *each* asks for, or None."""
    count = len(ALARM_BUTTONS)
    if each is None or len(each) != count or None in each:
        return (
            f"Pass {count} values, each True or False. C-more shows a button that has no value, also "
            "Clear All."
        )
    if any(each[:3]):
        return "The first three must be False, because the editor does not offer these buttons."
    if each[RESET_COUNT] and view != AlarmView.ALARM_COUNT:
        return (
            f"[{RESET_COUNT}] is the button Reset Count. It is only for the view 'alarm_count', "
            "which alarm_list() does not show. Pass False for it."
        )
    return None


@adds(AlarmMessage2, size=(None, 240), small=(None, 196), prefix="AL")
def alarm_list(*, history: bool = False, **common: Unpack[Common[AlarmListSettings]]) -> None:
    """Add a list of the active alarms, or of the past ones with ``history=True``.

    The alarms are those of the project that you import the screen into, if their Alarm action has
    `show_in_list` on. C-more calls that Show in Alarm Objects. `write_ea9` writes no alarms.
    `pycmore push` can add them to that project.

    An alarm that ends leaves the list of active alarms, also if nobody has confirmed it. No filter
    of C-more shows the active alarms together with those that ended unconfirmed, and nothing else.
    If the operator must not miss such an alarm, add a list with ``history=True``, or show every
    alarm with ``settings={"summary": "show_all_alarms"}``.

    In the simulator of the EA9 editor, the lists of a project shared every confirmation. A CM5 does not share
    all of them:

    - An alarm that is confirmed in a list of active alarms stays unconfirmed in every list with
      another filter. C-more's simulator and a CM5-T4W showed this. In the simulator, the lists of
      active alarms on different screens shared their confirmations.
    - The lists with another filter and those with ``history=True`` share their confirmations. A list
      of active alarms does not show them. C-more's simulator showed this.

    So if the project has several lists, let the operators confirm in one with
    ``settings={"summary": "show_unconfirmed_alarms_only"}``. It has every alarm that waits
    for a confirmation, also one that has ended. Tell the operators not to confirm in a list of
    active alarms, or leave out its buttons with ``settings={"buttons.shown": False}``.

    In C-more's simulator, the newest alarm is at the top. A small arrow marks the column that sorts
    the list. If the operator presses the name of that column, the order turns around until the screen
    opens again. In the simulator of the EA9 editor, it stays that way.

    The operator can scroll, read the details of an alarm and confirm it. The button Clear All is
    off, because it clears every alarm of the panel.

    The list fills the width of its container. It is 240 pixels high, or 196 on a 4 inch panel. Pass
    ``grow=1`` to fill the height too, or if there is less room. With the standard fonts, a list
    with past alarms needs about 690 pixels of width. In a narrower list, the operator must scroll
    sideways to see every time. A list with no room for three alarms gets a warning, and one with no
    room for any alarm is an error.

    C-more draws the buttons 39 pixels high, whatever the size of the list. Every other object that
    an operator presses has at least 60 pixels. So the buttons are hard to press with gloves. The
    layout checks only their width.

    A wider list gets larger letters on its buttons. They have 12 points if the list has room for
    that, and 9 to 11 in a narrower one. C-more shows the texts of all buttons or of none. If 9
    points do not fit either, it shows only the icons, and the list gets a warning. That is so on a
    4 inch panel in portrait, unless you turn some buttons off.
    `Theme.alarm_button_font` sets the font of every list, and
    ``settings={"buttons.font": Font("Arial", 9)}`` that of one list. Such a font stays as it is. If
    your theme has another `label_font` than Arial 12, the buttons have that font in every list.
    """
    call = Call("alarm_list", None, common)
    if type(history) is not bool:
        call.wrong("history", history, "Pass True or False.")
    elif history:
        call.set("history", history, {"view": AlarmView.HISTORICAL_ALARM_VIEW})
    else:
        call.set("history", history, {"view": AlarmView.ALARM_SUMMARY})
        call.default("summary", AlarmFilter.SHOW_ACTIVE_ALARMS_ONLY)
    settings = common.get("settings")
    if isinstance(settings, Mapping) and "buttons.each" in settings:
        each = settings["buttons.each"]
        # `place` reports a value of another type.
        if each is None or isinstance(each, tuple):
            view = AlarmView.HISTORICAL_ALARM_VIEW if history else AlarmView.ALARM_SUMMARY
            if problem := _button_problem(each, view):
                call.wrong("settings['buttons.each']", each, problem)
    call.place("reading", parts=None)
