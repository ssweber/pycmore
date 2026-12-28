"""Projects for the live tests of `pycmore.ea9.project.write_ea9`.

`build_ea9_project` builds its screens from dataclasses. They use the four themes. Together they use:

- each `ButtonAction`, also TOGGLE, whose value is 0, and a button with no `action`
- each role of each object type
- a label at each position and with each alignment, a prefix and a suffix
- each field that can name a tag
- each keypad that `write_ea9` accepts, each on a tag of a type that it fits
- a screen button to each screen, and one that sets every field of `ChangeScreen`
- a numeric display on each tag that holds a number, and one that sets every field of
  `NumericDisplay`
- a rectangle, a circle and a line for each role, and one of each that sets every field
- each CLICK bank and data type that `check_address` accepts, and each internal data type

A `TXT` tag and the internal string tag are in no object, because none of the object types shows a
string.
"""

from __future__ import annotations

from typing import Any

from pycmore.ea9 import build as ui
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import (
    Alignment,
    ButtonAction,
    Condition,
    Justify,
    LabelAlignment,
    LabelPosition,
    ObjectStyle,
)
from pycmore.ea9.kinds.messages import AlarmFilter
from pycmore.ea9.objects import (
    Caption,
    ChangeScreen,
    Circle,
    EntryStyle,
    Focus,
    IndicatorLight,
    Label,
    Line,
    LineEnds,
    LineStart,
    LineStyle,
    Notification,
    NumericDisplay,
    NumericEntry,
    PushButton,
    Range,
    Rectangle,
    RectangleStyle,
    Scaling,
    Screen,
    ScreenObject,
    StaticText,
    ValueStyle,
    Visibility,
)
from pycmore.ea9.themes import (
    CLASSIC,
    PLANT_DARK,
    PLANT_LIGHT,
    PLANT_LIGHT_PLAIN_BUTTONS,
    Theme,
)
from pycmore.tags import Device, Tag, TagDataType

T = TagDataType
LONG_NAME = "Long " + "n" * 123  # 128 characters, the most that C-more accepts.


def click(name: str, data_type: TagDataType, address: str, count: int = 1) -> Tag:
    return Tag(name, data_type, address, Device("click"), data_count=count)


BITS = [
    click("X bit", T.DISCRETE, "X001"),
    click("X slot bit", T.DISCRETE, "X101"),
    click("Y bit", T.DISCRETE, "Y002"),
    click("C bit", T.DISCRETE, "C2000"),
    click("T bit", T.DISCRETE, "T3"),
    click("CT bit", T.DISCRETE, "CT250"),
    Tag("Internal bit", T.DISCRETE),
    click(LONG_NAME, T.DISCRETE, "C7"),
]
NUMBERS = [
    click("DS signed", T.SIGNED_INT_16, "DS4500"),
    click("DS bcd", T.BCD_INT_16, "DS11"),
    click("DD signed", T.SIGNED_INT_32, "DD1000"),
    click("DD unsigned", T.UNSIGNED_INT_32, "DD12"),
    click("DD bcd", T.BCD_INT_32, "DD13"),
    click("DH word", T.UNSIGNED_INT_16, "DH500"),
    click("DF float", T.FLOATING_PT_32, "DF499"),
    click("TD time", T.SIGNED_INT_16, "TD4"),
    click("CTD count", T.SIGNED_INT_32, "CTD5"),
    *(
        Tag(f"Internal {t.value}", t, retentive=t == T.SIGNED_INT_16)
        for t in TagDataType
        if t not in (T.DISCRETE, T.ASCII_STRING)
    ),
]
STRINGS = [
    click("TXT text", T.ASCII_STRING, "TXT1000", 128),
    Tag("Internal text", T.ASCII_STRING, data_count=2),
]
TAGS = [*BITS, *NUMBERS, *STRINGS]
NAVIGATION = 13
SCREENS = (1, 2, 3, 12, NAVIGATION, 20, 21)
WHEN = Visibility(enabled=True, tag="DS signed", condition=Condition.LESS, value=5.0)


def _frame(theme: Theme, title: str) -> list[ScreenObject]:
    page = StaticText("Page", Rect(0, 0, 800, 480), content=Caption(text=" "))
    bar = StaticText("Title", Rect(0, 0, 800, 48), content=Caption(text=title))
    return [theme.style(page, "page"), theme.style(bar, "title")]


def _cell(number: int, height: int = 90) -> Rect:
    """Return the rectangle of cell *number* of a grid with four columns under the title."""
    row, column = divmod(number, 4)
    return Rect(10 + 196 * column, 60 + (height + 10) * row, 186, height)


def _buttons() -> Screen:
    theme, objects = PLANT_LIGHT, _frame(PLANT_LIGHT, "Buttons, plant light")
    actions = [*ButtonAction, None]
    pressed = BITS[2:]  # C-more cannot write to an input, X.
    for n, action in enumerate(actions):
        name = "No action" if action is None else action.name
        button = PushButton(
            f"PB {name}",
            _cell(n),
            tag=pressed[n].tag_name,
            action=action,
            object_style=ObjectStyle(n % 2),
            on=Caption(text=f"{name} on"),
            off=Caption(text=name),
        )
        objects.append(theme.style(button, PushButton.ROLES[n % len(PushButton.ROLES)]))
    labels = [(p, a) for p in LabelPosition for a in LabelAlignment]
    for n, (position, alignment) in enumerate(labels, len(actions)):
        name = f"{position.name} {alignment.name}"
        label = Label(shown=True, text=name, position=position, alignment=alignment)
        button = PushButton(f"PB {name}", _cell(n), tag=LONG_NAME, label=label)
        objects.append(theme.style(button, "secondary"))
    delayed = PushButton(
        "PB Delay",
        _cell(12),
        tag="C bit",
        action=ButtonAction.MOMENTARY_ON,
        press_delay=True,
        press_delay_seconds=2.0,
        release_delay=True,
        release_delay_seconds=2.5,
    )
    objects.append(theme.style(delayed, "stop"))
    return Screen(1, "Buttons", tuple(objects))


def _lamps() -> Screen:
    theme, objects = PLANT_DARK, _frame(PLANT_DARK, "Lamps, plant dark")
    for n, tag in enumerate(BITS):
        role = IndicatorLight.ROLES[n % len(IndicatorLight.ROLES)]
        lamp = IndicatorLight(
            f"Lamp {n + 1}",
            _cell(n),
            tag=tag.tag_name,
            on=Caption(text="ON"),
            off=Caption(text=role),
            label=Label(shown=True, text=tag.address or "Internal", position=LabelPosition(n % 2)),
        )
        objects.append(theme.style(lamp, role))
    return Screen(2, "Lamps", tuple(objects))


def _numbers() -> Screen:
    theme, objects = CLASSIC, _frame(CLASSIC, "Numbers, classic")
    for n, tag in enumerate(NUMBERS):
        is_float = tag.data_type == T.FLOATING_PT_32
        keypads = (11404, 11004) if is_float else (11001, 11002, 11003, 11004, 11401, 11402, 11403)
        entry = NumericEntry(
            f"NE {tag.tag_name}",
            _cell(n, 90),
            tag=tag.tag_name,
            keypad=keypads[(n // 8 if is_float else n) % len(keypads)],
            total_digits=6 if is_float else 4,
            fractional_digits=2 if is_float else None,
            label=Label(shown=True, text=tag.tag_name),
        )
        objects.append(theme.style(entry, NumericEntry.ROLES[n % 2]))
    return Screen(3, "Numbers", tuple(objects))


def _options() -> Screen:
    theme = PLANT_LIGHT_PLAIN_BUTTONS
    objects = _frame(theme, "Options, plain buttons")
    objects += [
        theme.style(PushButton("PB Start", _cell(0), tag="C bit", visibility=WHEN), "start"),
        theme.style(PushButton("PB Stop", _cell(1), tag="C bit"), "stop"),
        theme.style(
            StaticText("Note", _cell(2), content=Caption(text=("Note", *"BCDEFGHI"))), "label"
        ),
        theme.style(
            NumericEntry(
                "NE Prefix",
                _cell(4),
                tag="DD signed",
                total_digits=5,
                comma_separator=True,
                prefix="Max ",
                suffix=" rpm",
                range=Range(enabled=True, minimum=-5.0, maximum=1800.0),
                scaling=Scaling(True, 10.0, 4095.0, 5.0, 100.0),
            ),
            "setpoint",
        ),
        theme.style(
            NumericEntry(
                "NE Tags",
                _cell(5),
                tag="DS signed",
                justify=Justify.LEADING_ZEROS,
                use_display_tag=True,
                display_tag="TD time",
                use_decimal_point_tag=True,
                decimal_point_tag="DH word",
                # C-more has a focus only for this style.
                object_style=EntryStyle.NO_KEYPAD,
                focus=Focus(True, "CTD count", Condition.GREATER, 3.0),
                notification=Notification(True, "C bit", "Y bit", 5),
            ),
            "reading",
        ),
    ]
    return Screen(12, "Options", tuple(objects))


def _navigation() -> Screen:
    theme, objects = PLANT_DARK, _frame(PLANT_DARK, "Navigation, plant dark")
    for n, number in enumerate(SCREENS):
        button = ChangeScreen(
            f"SB {number}", _cell(n), screen=number, content=Caption(text=f"Screen {number}")
        )
        objects.append(theme.style(button, "current" if number == NAVIGATION else "secondary"))
    full = ChangeScreen(
        "SB Full",
        _cell(8),
        screen=3,
        frame=24,
        content=Caption(
            text=("Full", *"BCDEFGHI"),
            back_effect=17,
            alignment=Alignment.BOTTOM_RIGHT,
            text_blink=True,
            back_blink=True,
        ),
        visibility=WHEN,
        locked=True,
        description="Each field",
    )
    display = NumericDisplay(
        "ND Full",
        _cell(9),
        tag="DD signed",
        frame=24,
        value=ValueStyle(back_effect=18, text_blink=True, back_blink=True),
        justify=Justify.TRAILING_SPACES,
        total_digits=7,
        fractional_digits=2,
        comma_separator=True,
        prefix="Now ",
        suffix=" rpm",
        use_decimal_point_tag=True,
        decimal_point_tag="DH word",
        label=Label(
            shown=True,
            text="Full",
            back_effect=19,
            alignment=LabelAlignment.RIGHT,
            position=LabelPosition.BOTTOM,
        ),
        scaling=Scaling(True, 10.0, 4095.0, 5.0, 100.0),
        visibility=WHEN,
        locked=True,
        description="Each field",
    )
    objects += [theme.style(full, "secondary"), theme.style(display, "reading")]
    return Screen(NAVIGATION, "Navigation", tuple(objects))


def _displays() -> Screen:
    theme, objects = PLANT_LIGHT, _frame(PLANT_LIGHT, "Displays, plant light")
    for n, tag in enumerate(NUMBERS):
        is_float = tag.data_type == T.FLOATING_PT_32
        display = NumericDisplay(
            f"ND {tag.tag_name}",
            _cell(n),
            tag=tag.tag_name,
            total_digits=6 if is_float else 4,
            fractional_digits=2 if is_float else None,
            label=Label(shown=True, text=tag.tag_name),
        )
        objects.append(theme.style(display, "reading"))
    return Screen(20, "Displays", tuple(objects))


def _shapes() -> Screen:
    theme, objects = PLANT_DARK, _frame(PLANT_DARK, "Shapes, plant dark")
    kinds = (Rectangle, Circle, Line)
    for column, cls in enumerate(kinds):
        for row, role in enumerate(cls.ROLES):
            rect = _cell(4 * row + column, 46)
            if cls is Line:
                rect = Rect(rect.x, rect.y, rect.width, 1)
            tag = None if role == "panel" else BITS[row].tag_name
            objects.append(theme.style(cls(f"{cls.__name__} {role}", rect, tag=tag), role))
    full: Any = {
        "line_width": 3,
        "line_color": 33,
        "angle": 30,
        "fill": True,
        "tag": "C bit",
        "on_color": 34,
        "off_color": 35,
        "visibility": WHEN,
        "locked": True,
        "description": "Each field",
    }
    # C-more keeps a dashed edge of an advanced shape only if it is 1 pixel wide.
    area: Any = {**full, "line_width": 1}
    # It keeps no angle of a fixed line.
    fixed: Any = {**full, "angle": None}
    objects += [
        Rectangle(
            "Rectangle Full",
            Rect(620, 80, 100, 50),
            object_style=RectangleStyle.TRAPEZOID,
            corner=0.4,
            line_style=LineStyle.DASH,
            **area,
        ),
        Rectangle(
            "Polygon",
            Rect(620, 170, 100, 50),
            object_style=RectangleStyle.POLYGON,
            sides=5,
            line_color=36,
            line_width=3,
            line_style=LineStyle.DASH,
            fill=False,
        ),
        Circle(
            "Circle Full", Rect(620, 260, 100, 50), ellipse=True, line_style=LineStyle.DOT, **area
        ),
        Line(
            "Line Full",
            Rect(620, 350, 100, 50),
            ends=LineEnds.BOTH,
            turn=LineStart.BOTTOM_LEFT,
            fixed=True,
            line_style=LineStyle.DASH,
            **fixed,
        ),
        Line("Line Turned", Rect(620, 430, 100, 1), **full),
        # A shape with a condition and no tag.
        theme.style(Rectangle("Shown", Rect(10, 410, 186, 60), visibility=WHEN), "panel"),
        theme.style(Line("Shown line", Rect(206, 410, 186, 1), visibility=WHEN), "danger"),
        theme.style(
            StaticText(
                "Shown text", Rect(206, 440, 186, 30), content=Caption(text="Low"), visibility=WHEN
            ),
            "label",
        ),
    ]
    return Screen(21, "Shapes", tuple(objects))


def build_ea9_project() -> tuple[list[Screen], list[Tag]]:
    """Return the screens and the tags of the project."""
    screens = [_buttons(), _lamps(), _numbers(), _options(), _navigation(), _displays()]
    screens.append(_shapes())
    assert tuple(screen.number for screen in screens) == SCREENS
    return screens, list(TAGS)


def build_ea9_messages() -> tuple[list[Screen], list[Tag]]:
    """Return screens with each type that shows or changes data of the project they are imported in.

    The tags are in fixture.cmpv too, with the same addresses.
    """
    with ui.panel(ui.PANEL_7IN) as hmi:
        with ui.screen(20, "Alarms"):
            ui.text_lookup("Message", tag="Speed SP")
            ui.alarm_list()
        with ui.screen(21, "Past alarms"):
            ui.alarm_list(history=True, grow=1)
            ui.alarm_list(settings={"summary": AlarmFilter.SHOW_ALL_ALARMS}, height=150)
        with ui.screen(22, "Texts"):
            with ui.row():
                ui.text_display("Shown", tag="Int Text")
                ui.text_entry("Entered", tag="Int Text")
            with ui.row():
                ui.clock("Clock")
                ui.language_button("Deutsch", language=2)
    tags = [
        Tag("Speed SP", T.SIGNED_INT_16, "DS7", Device("click")),
        Tag("Int Text", T.ASCII_STRING, data_count=12),
    ]
    return list(hmi.screens), tags
