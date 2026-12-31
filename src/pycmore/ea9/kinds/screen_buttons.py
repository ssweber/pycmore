"""The buttons that show another screen."""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import KW_ONLY, dataclass, field, replace
from enum import IntEnum
from typing import TYPE_CHECKING, Any, ClassVar, Literal, Self, Unpack

from .. import _blocks
from .._arguments import in_build
from .._calls import Call, Common, adds, finds
from .._draw import Box, Canvas, Face, draw_control, text_lines
from .._object import (
    Caption,
    Label,
    ProjectContents,
    StyledObject,
    ValueStyle,
    colored,
    is_from_ea9,
)
from .._rect import Rect
from .._schema import (
    COLOR,
    EFFECT,
    END,
    FLAG,
    FONT,
    FRAME_TYPE,
    LABEL,
    LAST_SCREEN,
    NAME,
    NO_INTERLOCK,
    ON_OFF,
    VISIBILITY,
    Alignment,
    Each,
    Int,
    ObjectStyle,
    Prop,
    choice,
    content_rows,
    group,
    rows,
)
from .._sizes import BUTTON, SMALL_BUTTON, TOUCH
from .._values import shown
from .._warned import NAME as OBJECT
from .._warned import Flaw
from ..themes import BUTTONS

if TYPE_CHECKING:
    from .._settings import ScreenButtonSettings, ScreenListSettings
    from ..themes import Theme

__all__ = [
    "ButtonOrder",
    "ChangeScreen",
    "ScreenListStyle",
    "ScreenListText",
    "ScreenListType",
    "ScreenSelector",
    "screen_button",
    "screen_list",
]

# A press writes no tag. So the button cannot stop anything, and no check could compare it with a Stop.
_ROLES = tuple(role for role in BUTTONS if role not in ("start", "stop"))
_GOTOSCREEN, _SCREENNAME = 0x26A4, 0x66A6
_OTHER_TARGET = "With it, the button can show another screen than `screen`."
_WINDOW = (
    "That is the contents of a popup window, and a press would show them on the whole panel. Build the popup and "
    "the screen with a screen_button to it in one Panel block. The button then opens the window."
)
_OPEN = "If you passed a title, read hmi.screens after the Panel block closed without an error."


@dataclass(frozen=True)
class ChangeScreen(StyledObject):
    """A button that shows another screen.

    `screen` is the number of that screen. It is None for an object that was read from a file
    without the number. The editor leaves out the number 1. So such a button shows screen 1,
    unless its `extra` has GOTOSCREEN or SCREENNAME. With one of them, the button can go to
    another target, such as the previous screen or a screen by its name. `write_ea9` refuses
    both settings. It also refuses a `screen` that is not in the project, and an interlock in `extra`,
    because C-more drops it.
    """

    # The table has only the IDs of this type. Each rule is that of the same ID in PushButton,
    # NumericEntry or StaticText, with two exceptions. SCREENNUMBER is in none of them. The limit of
    # the text is not known, so pycmore uses the 40 characters of a push button.
    # The EA9 editor 6.80 opened and saved a button with all of these settings, and it changed none.
    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *rows(("screen", 0x36A5, Int(1, LAST_SCREEN))),
        *content_rows(40),
        *VISIBILITY,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = (*_ROLES, "current")
    PRESSABLE: ClassVar[bool] = True
    REFUSED_EXTRA: ClassVar[Mapping[int, str]] = {
        **NO_INTERLOCK,
        _GOTOSCREEN: _OTHER_TARGET,
        _SCREENNAME: _OTHER_TARGET,
    }
    # Which screen a press shows, and PASSWORD, PASSWORDMASTER and PASSWORDGROUP.
    NO_LOOK: ClassVar[frozenset[str | int]] = frozenset(
        {"screen", _GOTOSCREEN, _SCREENNAME, 0x141B, 0x141C, 0x241D}
    )
    PLACEHOLDERS: ClassVar[frozenset[str]] = frozenset({"Screen"})

    _: KW_ONLY
    screen: int | None = None
    content: Caption = field(default_factory=Caption)

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        return {
            "frame": theme.frame,
            **colored("content", theme.colors(role), theme.button_font),
        }

    def problems(self, project: ProjectContents) -> Iterator[str]:
        if self.screen is None:
            yield f"screen is None. Pass the number of a screen. {_OPEN}"
        elif project.screens is not None and self.screen not in project.screens:
            yield (
                f"screen is {self.screen}. There is no screen with that number in screens."
                f"{in_build('to=, back= or next')}"
            )
        elif self.screen in project.windows:
            yield f"screen is {self.screen}. {_WINDOW}"

    def face(self, state: str) -> Face:
        content = self.content
        return Face(text_lines(content.text, content.font), content, content.alignment)


@adds(ChangeScreen, size=BUTTON, small=SMALL_BUTTON, prefix="SB")
def screen_button(
    text: str,
    *,
    to: int | str,
    role: str | None = None,
    **common: Unpack[Common[ScreenButtonSettings]],
) -> None:
    """Add a push button that shows the screen with the number or the title *to*.

    A title that no screen has is an error when the `Panel` block closes. `Screen` has the rules for titles.
    `write_ea9` refuses the project if it has no screen with the number *to*.

    If *to* is a `Popup`, the button opens its window: it turns the bit of the popup on.

    *role* is ``current`` or a role of a `button`, except ``start`` and ``stop``. Without *role*, a button
    whose *to* is its own screen gets ``current``. Any other button gets ``secondary``. ``current`` has the
    colors of the title bar, unless the theme sets its own.
    If each screen has the same row of buttons, the row therefore shows which screen is open.
    """
    call = Call("screen_button", text, common)
    call.text("text", text, "content.text")
    call.screen("to", to, "screen")
    if role is None:
        role = "current" if finds(to, _blocks.open_screen()) else "secondary"
    call.place(role)


class ScreenListType(IntEnum):
    """A button for each screen (`"static"`), or one button that opens the list (`"popup"`)."""

    STATIC = 0
    POPUP = 1


class ScreenListText(IntEnum):
    """What stands on the buttons of a `screen_list`."""

    SCREEN_NUMBER = 0
    SCREEN_NAME = 1
    SCREEN_NUMBER_AND_NAME = 2


class ScreenListStyle(IntEnum):
    """How a `screen_list` places its buttons."""

    ROW = 0
    COLUMN = 1
    GRID = 2


class ButtonOrder(IntEnum):
    """How C-more fills a grid: row by row (`"across"`), or column by column (`"down"`)."""

    ACROSS = 0
    DOWN = 1


_MOST = 16
"""The most buttons in a row or a column of a `ScreenSelector`."""
_COLUMNS = 4  # The columns of a grid if nobody says how many.
_BUTTON = (160, 64)  # The standard size of a button in a column or a grid.
_EDGE = 3  # The pixels between the edge of the list and its buttons.
_SMALL_HEIGHT = TOUCH + 2 * _EDGE  # The standard height of a row on a 4 inch panel.
# What a label and its frame take of the height in the 3D frame. That is the most of all themes.
_LABEL = 36
# The same for the simple frame. `Call.place` adds the room for another frame on a 4 inch panel.
_SMALL_LABEL = 20


@dataclass(frozen=True)
class ScreenSelector(StyledObject):
    """A list with a button for each of several screens.

    The button of the screen that is shown has the look of `on`. The other buttons have the look of
    `off`, with the font and the alignment of `on`. `content` is the text of the one button that a
    `"popup"` list shows. In a `"static"` list, only its `back_color` and its `back_effect` have an
    effect. C-more shows them behind the buttons. With `back_blink`, that area
    blinks in the simulator of C-more 9.03, but not in that of the EA9 editor. The buttons do not.

    C-more reads `button_columns` for a `"row"`, `button_rows` for a `"column"`, and both for a
    `"grid"`. It uses 5 for one that is None. It leaves out the screens that have no button.

    `next_page` and `previous_page` add a button with an arrow for the rest of the list. C-more
    shows these buttons unless the field is False.

    Unless `all_screens` is False, C-more shows every screen and ignores `screens`.

    `write_ea9` refuses these:

    - a number in `screens` that is not a screen of the project
    - `screens` if `all_screens` is not False, and a list with neither of the two
    - a list with fewer buttons than screens, if `next_page` is False. If the list has the button for
      the previous page and `rollover` is True, the operator can reach every screen, so it is accepted.
    - a `"popup"` list with no text in `content`
    - a setting that C-more ignores for this type or style, such as `button_order` for a row
    - an interlock in `extra`, because C-more drops it
    """

    SETTINGS: ClassVar[tuple[Prop, ...]] = (
        *NAME,
        *FRAME_TYPE,
        *rows(
            ("all_screens", 0x1730, ON_OFF),
            ("screens", 0xB731, Each(Int(1, LAST_SCREEN), LAST_SCREEN, gaps=False)),
            ("object_type", 0x2733, choice(ScreenListType)),
            ("button_text", 0x2734, choice(ScreenListText)),
            ("object_style", 0x2674, choice(ScreenListStyle)),
            # The editor's names of these two are LISTROW and LISTCOLUMN. LISTROW is the number of
            # buttons in a row, so it counts the columns.
            ("button_columns", 0x2735, Int(1, _MOST)),
            ("button_rows", 0x2736, Int(1, _MOST)),
            ("button_order", 0x2737, choice(ButtonOrder)),
            ("next_page", 0x1739, ON_OFF),
            ("previous_page", 0x173A, ON_OFF),
            ("rollover", 0x1749, ON_OFF),
        ),
        *group(
            "on",
            ("text_color", 0x30DB, COLOR),
            ("back_color", 0x30DC, COLOR),
            ("back_effect", 0x3292, EFFECT),
            ("font", 0x312E, FONT),
            ("alignment", 0x2294, choice(Alignment)),
            ("text_blink", 0x1291, FLAG),
            ("back_blink", 0x1293, FLAG),
        ),
        *group(
            "off",
            ("text_color", 0x30DD, COLOR),
            ("back_color", 0x30DE, COLOR),
            ("back_effect", 0x3297, EFFECT),
        ),
        # The help of C-more 8.23 shows a square for Style 1 of this button, and a circle for Style 2.
        *rows(("popup_style", 0x2738, choice(ObjectStyle))),
        *content_rows(40),
        *LABEL,
        *VISIBILITY,
        *END,
    )
    ROLES: ClassVar[tuple[str, ...]] = ("secondary",)
    PRESSABLE: ClassVar[bool] = True
    REFUSED_EXTRA: ClassVar[Mapping[int, str]] = NO_INTERLOCK
    DRAWN: ClassVar[frozenset[str]] = frozenset(
        {"object_type", "button_text", "object_style", "button_columns", "button_rows"}
        | {"button_order", "all_screens", "screens", "next_page", "previous_page", "popup_style"}
    )
    NO_LOOK: ClassVar[frozenset[str | int]] = frozenset({"rollover"})
    PLACEHOLDERS: ClassVar[frozenset[str]] = frozenset({"SCREEN SELECTOR"})

    _: KW_ONLY
    all_screens: bool | None = None
    screens: tuple[int, ...] | None = None
    object_type: ScreenListType | None = None
    button_text: ScreenListText | None = ScreenListText.SCREEN_NAME
    object_style: ScreenListStyle | None = None
    button_columns: int | None = None
    button_rows: int | None = None
    button_order: ButtonOrder | None = None
    next_page: bool | None = None
    previous_page: bool | None = None
    rollover: bool | None = None
    on: Caption = field(default_factory=Caption)
    off: Caption = field(default_factory=Caption)
    popup_style: ObjectStyle | None = None
    content: Caption = field(default_factory=Caption)
    label: Label = field(default_factory=Label)

    def look(self, theme: Theme, role: str) -> dict[str, Any]:
        colors = theme.colors(role)
        return {
            "frame": theme.frame,
            **colored("on", theme.colors("current"), theme.button_font),
            "off.text_color": colors.text,
            "off.back_color": colors.back,
            **colored("content", colors, theme.button_font),
        }

    def problems(self, project: ProjectContents) -> Iterator[str]:
        there = self.screens or () if project.screens is None else project.screens
        missing = [str(n) for n in self.screens or () if n not in there]
        if missing:
            if len(missing) == 1:
                what = "screen with this number"
            else:
                what = "screens with these numbers"
            yield f"screens has {', '.join(missing)}. The project has no {what}.{in_build('to')}"
        if inside := [str(n) for n in self.screens or () if n in project.windows]:
            yield f"screens has {', '.join(inside)}. {_WINDOW}"
        if self.screens and self.all_screens is not False:
            yield (
                f"all_screens is {self.all_screens}, so C-more ignores screens and shows every "
                "screen. Set all_screens to False."
            )
        if not self.screens and self.all_screens is not True:
            advice = "Pass the numbers of the screens, or set all_screens to True."
            yield f"screens is None. {advice} {_OPEN}"

        if self.object_type == ScreenListType.POPUP:
            text = self.content.text
            if not (text if isinstance(text, str) else "".join(text or ())).strip():
                yield (
                    f"content.text is {shown(text)}. Pass the text of the button that opens the "
                    "list."
                )
            return
        if not is_from_ea9(self):
            yield from self._out_of_reach(project)

    def _out_of_reach(self, project: ProjectContents) -> Iterator[str]:
        """Yield that the list has no button for some screens, if it has no button for the next page either."""
        there = self.screens or () if project.screens is None else project.screens
        listed = sorted(there) if self.all_screens is not False else self.screens or ()
        columns, lines = self._shape()
        # With rollover, the button for the previous page goes from the first page to the last one.
        # This is what the help of C-more 9.03 says.
        backwards = self.previous_page is not False and self.rollover is True
        if self.next_page is False and not backwards and len(listed) > columns * lines:
            left = ", ".join(map(str, listed[columns * lines :]))
            yield (
                f"The list has {columns * lines} buttons for {len(listed)} screens, and next_page "
                f"is False. The operator cannot reach these screens: {left}. Set "
                f"{self._count_paths()} to a larger number, or next_page to True."
            )

    def old_warnings(self, project: ProjectContents) -> Iterator[Flaw]:
        yield from super().old_warnings(project)
        if self.object_type != ScreenListType.POPUP and is_from_ea9(self):
            for why in self._out_of_reach(project):
                says = "leaves out screens"
                yield Flaw(f"{says}. {why}", kind="press", short=f"{OBJECT} {says}", advice=(why,))

    def ignored(self) -> dict[str, str]:
        if self.object_type == ScreenListType.POPUP:
            paths = ("object_style", "button_order", "button_columns", "button_rows")
            pages = ("next_page", "previous_page", "rollover")
            return dict.fromkeys(
                (*paths, *pages), "object_type is 'popup', and it is only for a 'static' list."
            )
        # C-more shows the back color, its effect and its blinking behind the buttons.
        texts = ("text", "text_color", "font", "alignment", "text_blink")
        found = dict.fromkeys(
            (*(f"content.{name}" for name in texts), "popup_style"),
            "it is only for the button of a 'popup' list. Set object_type to 'popup', or leave it out.",
        )
        if self.object_style != ScreenListStyle.GRID:
            grid_only = "it is only for a grid. Set look to 'grid', or leave "
            unused = "button_columns" if self.object_style else "button_rows"
            found |= dict.fromkeys(("button_order", unused), f"{grid_only}it out.")
        if self.next_page is False and self.previous_page is False:
            found["rollover"] = "next_page and previous_page are False. Leave it out."
        return found

    def keeps_font(self, project: ProjectContents) -> str | None:
        numbers = self.button_text == ScreenListText.SCREEN_NUMBER
        if numbers or self.object_type == ScreenListType.POPUP:
            return None
        return "pycmore does not check whether the titles of the screens fit."

    def pressed_box(self, rect: Rect) -> Box:
        box = super().pressed_box(rect)
        return box if self.object_type == ScreenListType.POPUP else box.inset(*(_EDGE,) * 4)

    def is_round(self) -> bool:
        return self.object_type == ScreenListType.POPUP and self.popup_style is ObjectStyle.ROUND

    def flat_look(self) -> str:
        return 'settings={"popup_style": "rectangle"}'

    def round_faces(self, state: str) -> list[Face]:
        return [self._popup_face()]

    def _popup_face(self) -> Face:
        """Return what the button of a popup list shows."""
        text = self.content
        return Face(text_lines(text.text, text.font), text, text.alignment)

    def as_read(self, project: ProjectContents) -> tuple[Self, list[tuple[str, object, str]]]:
        obj, notes = super().as_read(project)
        if not self.screens or self.all_screens is not True:
            return obj, notes
        reason = "It has no effect, because all_screens is True. C-more then shows every screen."
        return replace(obj, screens=None), [*notes, ("screens", self.screens, reason)]

    def moved_to_cm5(self, project: ProjectContents) -> tuple[Self, list[tuple[str, object, str]]]:
        # EA1-PGM lists the screens in the order of their numbers, and C-more in the order of `screens`.
        return replace(self, screens=self.screens and tuple(sorted(self.screens))), []

    def _shape(self) -> tuple[int, int]:
        """Return the number of columns and of rows that C-more has room for."""
        columns, lines = self.button_columns or 5, self.button_rows or 5
        if self.object_style == ScreenListStyle.COLUMN:
            return 1, lines
        return columns, lines if self.object_style == ScreenListStyle.GRID else 1

    def _count_paths(self) -> str:
        if self.object_style == ScreenListStyle.GRID:
            return "button_columns or button_rows"
        return "button_rows" if self.object_style else "button_columns"

    def _button_text(self, number: int) -> str:
        """Return what the preview shows for the screen *number*, whose name it does not know."""
        if self.button_text == ScreenListText.SCREEN_NAME:
            return f"Screen {number}"
        if self.button_text == ScreenListText.SCREEN_NUMBER_AND_NAME:
            return f"{number} - Screen {number}"
        return str(number)

    def _lines(self) -> list[list[str]]:
        """Return the texts of the buttons that the preview draws, line by line."""
        columns, lines = self._shape()
        texts = [self._button_text(n) for n in (self.screens or (1, 2, 3))[: columns * lines]]
        texts += [""] * (columns * lines - len(texts))
        if self.button_order == ButtonOrder.DOWN and self.object_style == ScreenListStyle.GRID:
            found = [texts[line::lines] for line in range(lines)]
        else:
            found = [texts[n : n + columns] for n in range(0, len(texts), columns)]
        before = [] if self.previous_page is False else ["<"]
        after = [] if self.next_page is False else [">"]
        if self.object_style in (None, ScreenListStyle.ROW):
            return [[*before, *found[0], *after]]
        return [*found, *filter(None, [[*before, *after]])]

    def draw(self, canvas: Canvas, state: str) -> None:
        frame, label = self.shown_frame(), self.shown_label()
        if self.object_type == ScreenListType.POPUP:
            face = replace(self._popup_face(), circle=self.is_round())
            draw_control(canvas, self.rect, frame, label, face)
            return
        area = self.content
        blank = Face(
            text_lines("", None),
            ValueStyle(back_color=area.back_color, back_effect=area.back_effect),
        )
        draw_control(canvas, self.rect, frame, label, blank)
        box = self.pressed_box(self.rect)
        lines = self._lines()
        for line, texts in enumerate(lines):
            top, bottom = (box.y + box.height * n // len(lines) for n in (line, line + 1))
            for column, text in enumerate(texts):
                left, right = (box.x + box.width * n // len(texts) for n in (column, column + 1))
                if not text:
                    continue
                # A button without any room still has its text, which then gets a mark.
                rect = Rect(left, top, max(right - left, 1), max(bottom - top, 1))
                name = text_lines(text, self.on.font)
                face = Face(name, self.off, self.on.alignment, example=name.font)
                draw_control(canvas, rect, frame, None, face)


def _count(settings: Mapping[str, object], path: str, default: int) -> int:
    """Return the number of buttons in `settings`. `Call.place` reports a wrong one."""
    value = settings.get(path)
    return value if type(value) is int and 1 <= value <= _MOST else default


def _without_counts(call: Call, settings: Mapping[str, object]) -> dict[str, object]:
    """Return *settings* without the counts that have no meaning for the list, and report those.

    A count of None is the same as no count.
    """
    kept = dict(settings)
    look, kind = call.setting("look"), call.setting("object_type")
    for path in ("button_columns", "button_rows"):
        if path not in kept:
            continue
        if kept[path] is None:
            del kept[path]
        elif look != ScreenListStyle.GRID and kind != ScreenListType.POPUP:
            del kept[path]
            # With a wrong word, nobody knows if the list is a grid. `place` reports the word.
            if isinstance(look, IntEnum | None) and isinstance(kind, IntEnum | None):
                call.problems.append(
                    f"settings[{path!r}] is only for a grid. A row or a column has a button for each "
                    "screen of to=. For a grid, pass look='grid'."
                )
    return kept


@adds(ScreenSelector, size=(None, 80), small=(None, _SMALL_HEIGHT), prefix="SS")
def screen_list(
    *,
    to: Sequence[int | str],
    label: str | None = None,
    look: Literal["row", "column", "grid"] | None = None,
    **common: Unpack[Common[ScreenListSettings]],
) -> None:
    """Add a row with a button for each screen of *to*. A press shows that screen.

    *to* has numbers or titles, as in ``to=["Overview", "Pumps"]``. `Screen` has the rules for titles.

    Each button shows the name of its screen. The button of the screen that is open has the look of
    the role ``current``. So you can put the same list on every screen. `write_ea9` refuses the
    project if it does not have all these screens. If you import the screens into a project where C-more
    gives them other numbers, C-more changes the list too.

    Pass ``look="column"`` for a column of buttons, or ``look="grid"`` for a grid with 4 columns.
    ``button_columns`` and ``button_rows`` in `settings` change the grid. A row and a column have at
    most 16 buttons.

    Pass ``settings={"object_type": "popup", "content.text": "Screens"}`` for one button
    that opens the list. `write_ea9` refuses such a button without a text.

    A C-more Micro has only the list that such a button opens, so without these settings the call is an
    error there. The list covers the whole panel and sorts the screens by number. The top row is marked. A
    tap on a marked row shows its screen, and a tap on another row marks that row.
    """
    call = Call("screen_list", None, common, label=label, look=look)
    given = common.get("settings")
    settings: dict[str, object] = {}
    if isinstance(given, Mapping):
        settings = _without_counts(call, given)
        common["settings"] = settings  # `call` reads them from here.
    is_small = _blocks.is_small()
    button = SMALL_BUTTON if is_small else _BUTTON
    width: int | None = None
    height, parts = _SMALL_HEIGHT if is_small else 80, (1, 1)
    screens = call.screen("to", to, "screens", several=True)
    if screens is not None:
        style, count = call.setting("look"), len(screens)
        if not isinstance(style, ScreenListStyle | None):
            count = 1  # The look is wrong, so the limits of a row do not matter.
        fields: dict[str, Any] = {"all_screens": False}
        columns, lines = count, 1
        if style == ScreenListStyle.GRID:
            columns = _count(settings, "button_columns", min(count, _COLUMNS))
            lines = _count(settings, "button_rows", -(-count // columns))
            height = lines * button[1] + 2 * _EDGE
        elif style == ScreenListStyle.COLUMN:
            columns, lines = 1, count
            width, height = button[0], lines * button[1] + 2 * _EDGE
        if call.setting("object_type") == ScreenListType.POPUP:
            # The list opens over the screen, and C-more places it.
            width, height = SMALL_BUTTON if is_small else BUTTON
        else:
            # Every screen of the list has a button, so the buttons that turn the page do nothing.
            fields |= {"next_page": False, "previous_page": False}
            needed = -(-count // columns)
            if max(columns, lines) > _MOST:
                more = " Set button_columns to a larger number." if columns < _MOST else ""
                if style != ScreenListStyle.GRID:
                    more = " Set look to 'grid'."
                reason = f"A row or a column has at most {_MOST} buttons.{more}"
                call.wrong("to", to, f"It has {count} screens. {reason}")
            elif columns * lines < count:
                reason = f"It has {count} screens, and the grid has {columns} x {lines} buttons."
                more = (
                    f"Set button_rows to {needed} or more."
                    if needed <= _MOST
                    else "Set button_columns to a larger number."
                )
                call.wrong("to", to, f"{reason} {more}")
            else:
                counts = {"button_columns": columns, "button_rows": lines}
                if style == ScreenListStyle.GRID:
                    counts = {path: n for path, n in counts.items() if path not in settings}
                else:
                    del counts[
                        "button_columns" if style == ScreenListStyle.COLUMN else "button_rows"
                    ]
                fields |= counts
                parts = (columns, lines)
        call.set("to", to, fields)
    if call.shows_label:
        height += _SMALL_LABEL if is_small else _LABEL
    call.place("secondary", size=(width, height), parts=parts)
