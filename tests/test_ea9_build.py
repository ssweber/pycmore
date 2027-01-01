"""Test the functions of `pycmore.ea9.build`."""

from __future__ import annotations

import contextlib
import inspect
import random
import re
from dataclasses import dataclass, replace
from functools import partial
from typing import Any, get_args

import pytest

from pycmore.ea9 import build
from pycmore.ea9 import objects as ea9_objects
from pycmore.ea9._calls import Common
from pycmore.ea9._convert import screen_fonts, screen_from_record, screen_to_record
from pycmore.ea9._fonts import Font
from pycmore.ea9._records import ScreenRecord
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import Alignment
from pycmore.ea9.build import (
    CLASSIC,
    MATERIAL_LIGHT,
    PANEL_4IN,
    PANEL_7IN,
    PANEL_EA3_4IN,
    PLANT_DARK,
    PLANT_LIGHT,
    PLANT_LIGHT_PLAIN_BUTTONS,
    ActionName,
    ButtonAction,
    LayoutError,
    Panel,
    PanelSize,
    Popup,
    Screen,
    box,
    button,
    circle,
    column,
    gauge,
    grid,
    group,
    lamp,
    numeric_display,
    numeric_entry,
    pages,
    row,
    screen_button,
    spacer,
    stack,
    text,
    text_display,
)
from pycmore.ea9.kinds import FUNCTIONS
from pycmore.ea9.objects import (
    Caption,
    ChangeScreen,
    IndicatorLight,
    Label,
    LabelPosition,
    NumericDisplay,
    NumericEntry,
    PushButton,
    Range,
    StaticText,
)
from pycmore.ea9.svg import to_svg
from pycmore.ea9.themes import MEANINGS, STATES
from pycmore.tags import Tag, TagDataType

from .ea9_reports import report

# Many screens here are wrong on purpose, so their warnings are expected. `report` still collects them.
pytestmark = pytest.mark.filterwarnings("ignore::pycmore.ea9.build.LayoutWarning")

HERE = __file__


def line() -> str:
    """Return ``file:line`` of the caller."""
    frame = inspect.currentframe()
    assert frame is not None and frame.f_back is not None
    return f"{HERE}:{frame.f_back.f_lineno}"


def after(where: str, lines: int = 1) -> str:
    """Return the result of `line` moved down by *lines*."""
    path, number = where.rsplit(":", 1)
    return f"{path}:{int(number) + lines}"


def one_screen(fill, *, size=PANEL_7IN, theme=PLANT_LIGHT, **options) -> Any:
    """Return the screen that *fill* fills."""
    with Panel(size, theme) as hmi:
        with Screen(1, "Test", **options):
            fill()
    (result,) = hmi.screens
    return result


def added(fill, **options) -> list[Any]:
    """Return the objects of *fill*, without the page and the title bar."""
    own = ("ST_Page", "ST_TitleBar", "ST_Title")
    return [o for o in one_screen(fill, **options).objects if o.name not in own]


def added_quietly(fill) -> list[Any]:
    """Return the objects of *fill*, and ignore its warnings."""
    found: list[Any] = []
    report(lambda: found.extend(added(fill)))
    return found


def problems_of(fill, **options) -> list[str]:
    """Return the problems of a screen, without the screen name and the lines of this file."""
    with pytest.raises(LayoutError) as caught:
        one_screen(fill, **options)
    return [
        re.sub(rf" at {re.escape(HERE)}:\d+( \([^)]*\))?", "", p.removeprefix('Screen 1 "Test": '))
        for p in caught.value.problems
    ]


# The example of the module.


def pumps() -> tuple[ea9_objects.Screen, ...]:
    with Panel(PANEL_7IN) as hmi:
        for n in range(1, 4):
            with Screen(n, f"Pump {n}"):
                with row():
                    button("Start", tag=f"Pump{n}_Start", role="start")
                    button("Stop", tag=f"Pump{n}_Stop", role="stop")
                    lamp("Running", tag=f"Pump{n}_Run", role="success")
                numeric_entry("Speed, rpm", tag=f"Pump{n}_Speed", limits=(0, 1800))
    return hmi.screens


def _button(name, x, tag, label, color):
    text_color, back_color = color
    caption = Caption(
        text=label,
        text_color=text_color,
        back_color=back_color,
        font=PLANT_LIGHT.with_fonts().button_font,
    )
    return PushButton(
        name,
        Rect(x, 76, 160, 80),
        tag=tag,
        action=ButtonAction.MOMENTARY_ON,
        on=caption,
        off=caption,
        frame=16,
    )


def _label(value):
    return Label(
        shown=True,
        text=value,
        position=LabelPosition.TOP,
        text_color=2,
        back_color=13,
        font=PLANT_LIGHT.with_fonts().label_font,
    )


def test_the_example_has_these_objects():
    screens = pumps()

    assert [(s.number, s.title) for s in screens] == [(1, "Pump 1"), (2, "Pump 2"), (3, "Pump 3")]
    page = StaticText(
        "ST_Page",
        Rect(0, 0, 800, 480),
        content=Caption(
            text=" ", text_color=2, back_color=13, font=PLANT_LIGHT.with_fonts().label_font
        ),
        frame=0,
    )
    bar = StaticText(
        "ST_TitleBar",
        Rect(0, 0, 800, 60),
        content=Caption(
            text=" ", text_color=15, back_color=4, font=PLANT_LIGHT.with_fonts().title_font
        ),
        frame=0,
    )
    title = StaticText(
        "ST_Title",
        Rect(16, 0, 784, 60),
        content=replace(bar.content, text="Pump 1", alignment=Alignment.LEFT),
        frame=0,
    )
    button_font = PLANT_LIGHT.with_fonts().button_font
    running = IndicatorLight(
        "IL_Pump1_Run",
        Rect(368, 76, 160, 80),
        tag="Pump1_Run",
        label=_label("Running"),
        on=Caption(text="ON", text_color=0, back_color=90, font=button_font),
        off=Caption(text="OFF", text_color=4, back_color=12, font=button_font),
        frame=16,
    )
    speed = NumericEntry(
        "NE_Pump1_Speed",
        Rect(16, 172, 200, 96),
        tag="Pump1_Speed",
        label=_label("Speed, rpm"),
        value=replace(
            NumericEntry("x", Rect(0, 0, 1, 1)).value,
            text_color=0,
            back_color=15,
            font=PLANT_LIGHT.with_fonts().value_font,
        ),
        range=Range(enabled=True, minimum=0, maximum=1800),
        total_digits=None,
        frame=16,
    )
    assert screens[0].objects == (
        page,
        bar,
        title,
        _button("PB_Pump1_Start", 16, "Pump1_Start", "Start", (0, 33)),
        _button("PB_Pump1_Stop", 192, "Pump1_Stop", "Stop", (15, 18)),
        running,
        speed,
    )


def _template() -> ScreenRecord:
    head = b"EA-SCR  \0\0\x34\x06".ljust(300, b"\0")
    return ScreenRecord(head, 99, "Template", "", bytes(11), ())


def _round_trip(result: ea9_objects.Screen) -> None:
    objects: list[Any] = list(result.objects)
    used = sorted({o.tag for o in objects if getattr(o, "tag", None)})
    tags = {name: number for number, name in enumerate(used, 1)}
    fonts = {font: number for number, font in enumerate(screen_fonts(result))}
    record = screen_to_record(result, tags=tags, fonts=fonts, template=_template())
    back = screen_from_record(record, tags=tags, fonts=fonts)
    assert replace(back, head=None, settings=None) == result


def test_the_example_goes_to_a_record_and_back():
    for result in pumps():
        _round_trip(result)


def _random_object(rng: random.Random, n: int) -> None:
    options: dict = {}
    if rng.random() < 0.5:
        options["grow"] = 1
    if rng.random() < 0.2:
        options["on_top"] = True
    if rng.random() < 0.2:
        options["name"] = f"Mine_{n}"
    words = rng.choice(["Run", "Speed, rpm", "", "Ü", "A" * 40, "two\nlines", "Pump 1 - on"])
    kind = rng.choice([button, lamp, numeric_display, numeric_entry, screen_button, text])
    if kind is button:
        kind(
            words,
            on=rng.choice([None, "Running"]),
            tag=f"T{rng.randrange(5)}",
            role=rng.choice(PushButton.ROLES),
            action=rng.choice(get_args(ActionName)),
            **options,
        )
    elif kind is lamp:
        kind(words, tag="Run", on="Yes", role=rng.choice(STATES), **options)
    elif kind is numeric_display:
        kind(words, tag="Speed", decimals=rng.randrange(6), suffix="rpm", **options)
    elif kind is screen_button:
        role = rng.choice([None, *ChangeScreen.ROLES])
        kind(words, to=rng.randrange(1, 1000), role=role, **options)
    elif kind is numeric_entry:
        decimals = rng.randrange(3)
        high = rng.choice([1, 99, 1800, 123456])
        kind(
            words,
            tag="Speed",
            limits=rng.choice([None, (0, high), (-high, high)]),
            decimals=decimals,
            suffix=rng.choice([None, "rpm"]),
            **options,
        )
    else:
        kind(words, role=rng.choice(StaticText.ROLES), **options)


def test_random_screens_go_to_a_record_and_back():
    rng = random.Random(20261221)
    for _ in range(100):
        theme = rng.choice(
            [PLANT_LIGHT, PLANT_DARK, CLASSIC, PLANT_LIGHT_PLAIN_BUTTONS, MATERIAL_LIGHT]
        )
        with Panel(PanelSize(1600, 1000), theme) as hmi:
            with Screen(
                rng.randrange(1, 100), rng.choice(["", "Pumps"]), title_bar=rng.random() < 0.8
            ):
                with grid(4, rows=5):
                    for n in range(rng.randrange(0, 20)):
                        _random_object(rng, n)
        (result,) = hmi.screens
        names = [str(o.name) for o in result.objects]
        assert len({name.casefold() for name in names}) == len(names)
        assert all(re.fullmatch(r"[A-Za-z0-9_]{1,40}", name) for name in names)
        _round_trip(result)


# What the functions put on an object.


@pytest.mark.parametrize("action", list(ButtonAction))
def test_the_texts_of_a_button_follow_the_tag_with_every_action(action):
    (result,) = added(lambda: button("Start", on="Running", tag="Run", action=action))

    assert (result.off.text, result.on.text) == ("Start", "Running")


def test_a_button_with_one_text_shows_it_in_both_states():
    (result,) = added(lambda: button("Start", tag="Run", action="momentary_off"))

    assert (result.off.text, result.on.text) == ("Start", "Start")


def test_a_line_break_is_written_as_the_editor_writes_it():
    def fill():
        button("a\nb", on="c\r\nd", tag="T")
        lamp("e\nf", tag="T", on="g\nh", off="i\rj")
        numeric_entry("k\nl", tag="T", suffix="m\nn")
        text("o\np")

    with Panel(PANEL_7IN) as hmi:
        with Screen(1, "q\nr"):
            fill()

    (result,) = hmi.screens
    _, _, title, pushed, shown, entry, static = list[Any](result.objects)
    assert result.title == title.content.text == "q\r\nr"
    assert (pushed.off.text, pushed.on.text) == ("a\r\nb", "c\r\nd")
    assert (shown.label.text, shown.on.text, shown.off.text) == ("e\r\nf", "g\r\nh", "i\r\nj")
    assert (entry.label.text, entry.suffix) == ("k\r\nl", "m\r\nn")
    assert (static.content.text, static.name) == ("o\r\np", "ST_o_p")
    _round_trip(result)


def test_a_line_break_counts_as_two_characters():
    (result,) = added(lambda: lamp("x" * 37 + "\ny", tag="T"))
    assert len(result.label.text) == 40

    (problem,) = problems_of(lambda: lamp("x" * 38 + "\ny", tag="T"))

    assert "label is " in problem
    assert problem.endswith("The most is 40. A line break counts as two characters.")


@pytest.mark.parametrize(
    ("arguments", "total"),
    [
        ({"digits": 11}, 11),
        ({"limits": (0, 10**11 - 1)}, None),
        ({"limits": (0, 1.5), "decimals": 10}, None),
    ],
)
def test_an_entry_can_have_11_digits(arguments, total):
    # No number of a tag has 11 digits, so only a scaled number can.
    ends = {"plc1": 0, "plc2": 100, "display1": 0, "display2": 10**10}
    if "decimals" in arguments:
        ends["display2"] = 1
    scaling = {"scaling.enabled": True, **{f"scaling.{key}": end for key, end in ends.items()}}
    (result,) = added(lambda: numeric_entry("S", tag="T", settings=scaling, **arguments))

    assert result.total_digits == total

    (problem,) = problems_of(lambda: numeric_entry("S", tag="T", **arguments))
    assert (
        "does not know the data type of 'T', but the numbers are wrong for every type." in problem
    )


@pytest.mark.parametrize(
    ("arguments", "problem"),
    [
        ({"digits": 12}, "digits is 12. The most is 11."),
        ({"decimals": 12}, "decimals is 12. The most is 11."),
        ({"decimals": 11}, "decimals is 11. The number then needs 12 digits."),
        ({"limits": (0, 10**11)}, "limits is (0, 100000000000). These limits need more digits"),
        (
            {"limits": (0, 10**400)},
            "These limits need more digits than an entry can have. The most is 11.",
        ),
        ({"limits": (0, 10**5000)}, "limits is <a number with over 4300 digits>."),
        ({"limits": (0, 1.5), "decimals": 11}, "With decimals=11, the number needs 12 digits."),
    ],
)
def test_an_entry_cannot_have_more_than_11_digits(arguments, problem):
    (found,) = problems_of(lambda: numeric_entry("S", tag="T", **arguments))

    assert problem in found


def test_without_a_title_bar_its_name_is_free():
    def fill():
        text("Title")
        text("x", name="ST_Title_2")

    names = [o.name for o in one_screen(fill, title_bar=False).objects]
    assert names == ["ST_Page", "ST_Title", "ST_Title_2"]

    (result,) = one_screen(lambda: text("x", name="ST_Title"), title_bar=False).objects[1:]
    assert result.name == "ST_Title"


def test_a_call_number_counts_the_calls_of_one_kind():
    def fill():
        with row(): button("A", tag="T", role="bad")  # fmt: skip  # noqa: E701

    with pytest.raises(LayoutError) as caught:
        one_screen(fill)

    (problem,) = caught.value.problems
    assert "call 2" not in problem


def test_another_action():
    (result,) = added(lambda: button("Run", tag="Run", action="toggle"))

    assert result.action is ButtonAction.TOGGLE


def test_a_tag_can_be_an_object_with_a_name():
    @dataclass
    class Tag:
        name: str

    (result,) = added(lambda: lamp("Run", tag=Tag("Pump1_Run")))

    assert result.tag == "Pump1_Run"


def test_the_texts_and_the_role_of_a_lamp():
    (result,) = added(lambda: lamp("Level", tag="L", on="HIGH", off="OK", role="danger"))

    assert (result.on.text, result.off.text, result.label.text) == ("HIGH", "OK", "Level")
    assert (result.on.back_color, result.off.back_color) == (PLANT_LIGHT.danger.back, 12)


@pytest.mark.parametrize(
    ("arguments", "total", "fractional", "limits"),
    [
        ({}, None, None, None),
        ({"decimals": 1}, None, 1, None),
        ({"decimals": 4}, None, 4, None),
        ({"digits": 6}, 6, None, None),
        # The PLC can write a number outside the limits, so they do not decide the digits.
        ({"limits": (0, 9)}, None, None, (0, 9)),
        ({"limits": (-500, 20)}, None, None, (-500, 20)),
        ({"limits": (0, 0.5), "decimals": 2}, None, 2, (0, 0.5)),
        ({"limits": (0.0, 100.0), "digits": 6}, 6, None, (0.0, 100.0)),
    ],
)
def test_the_digits_and_limits_of_an_entry(arguments, total, fractional, limits):
    (result,) = added(lambda: numeric_entry("Speed", tag="S", **arguments))

    assert (result.total_digits, result.fractional_digits) == (total, fractional)
    if limits is None:
        assert result.range == Range()
    else:
        assert result.range == Range(enabled=True, minimum=limits[0], maximum=limits[1])


def test_a_suffix_and_the_setpoint_role():
    (result,) = added(lambda: numeric_entry("Speed", tag="S", suffix="rpm"))

    assert result.suffix == "rpm"
    assert result.value.back_color == PLANT_LIGHT.setpoint.back


def test_a_numeric_display_is_a_reading():
    (result,) = added(lambda: numeric_display("Speed, rpm", tag="S"))

    assert result == PLANT_LIGHT.style(
        NumericDisplay(
            "ND_S",
            Rect(16, 76, 200, 96),
            tag="S",
            label=_label("Speed, rpm"),
            total_digits=None,
        ),
        "reading",
    )
    assert (result.value.text_color, result.value.back_color) == (0, 14)


@pytest.mark.parametrize(
    ("arguments", "total", "fractional"),
    [
        ({}, None, None),
        ({"decimals": 1}, None, 1),
        ({"decimals": 4}, None, 4),
        ({"digits": 6, "decimals": 2}, 6, 2),
    ],
)
def test_the_digits_of_a_display(arguments, total, fractional):
    (result,) = added(lambda: numeric_display("Speed", tag="S", suffix=" l", **arguments))

    assert (result.total_digits, result.fractional_digits) == (total, fractional)
    assert result.suffix == " l"


def test_a_screen_button_goes_to_its_screen():
    (result,) = added(lambda: screen_button("Pump 2\nDetails", to=2))

    assert result == PLANT_LIGHT.style(
        ChangeScreen(
            "SB_Pump_2_Details",
            Rect(16, 76, 160, 80),
            screen=2,
            content=Caption(text="Pump 2\r\nDetails"),
        ),
        "secondary",
    )
    assert result.content.back_color == PLANT_LIGHT.secondary.back
    assert (result.content.font, result.frame) == (PLANT_LIGHT.with_fonts().button_font, 16)


def test_a_bar_of_screen_buttons_shows_the_open_screen():
    with Panel(PANEL_7IN) as hmi:
        for number in (1, 2, 5):
            with Screen(number), row():
                for to in (1, 2, 5):
                    screen_button(f"Screen {to}", to=to)

    for page in hmi.screens:
        buttons = [o for o in page.objects if isinstance(o, ChangeScreen)]
        assert [b.screen for b in buttons] == [1, 2, 5]
        for item in buttons:
            colors = PLANT_LIGHT.title if item.screen == page.number else PLANT_LIGHT.secondary
            assert (item.content.text_color, item.content.back_color) == (colors.text, colors.back)


def test_the_role_of_a_screen_button_can_be_given():
    def fill():
        with row():
            screen_button("This", to=1, role="secondary")
            screen_button("Other", to=2, role="current")

    this, other = added(fill)

    assert this.content.back_color == PLANT_LIGHT.secondary.back
    assert other.content.back_color == PLANT_LIGHT.title.back


def test_a_screen_button_that_is_hard_to_press_is_a_warning():
    errors, (problem,) = report(lambda: one_screen(lambda: screen_button("Go", to=2, height=50)))

    assert errors == ()
    assert "is 160 x 50 pixels. 60 x 60 is recommended for a finger" in problem


def test_a_text_in_a_row_is_level_with_the_middle_of_its_neighbors():
    def fill():
        with row(grow=1):
            text("Pump 1")
            lamp("Status", tag="T")
            numeric_entry("Speed", tag="S")

    middles = {o.rect.y + o.rect.height / 2 for o in added(fill)}

    assert middles == {76 + 388 / 2}


def test_a_text_is_32_high_and_as_wide_as_its_container():
    (result,) = added(lambda: text("Pumps", role="title"))

    assert result.rect == Rect(16, 76, 768, 32)
    assert (result.name, result.content.text) == ("ST_Pumps", "Pumps")
    assert result.content.font == PLANT_LIGHT.with_fonts().title_font


def test_the_standard_sizes():
    def fill():
        with row():
            button("B", tag="T")
            lamp("L", tag="T")
            text("S", width=50)
        with row():
            numeric_entry("N", tag="T")
            numeric_display("N", tag="T")
            screen_button("S", to=1)

    assert [(o.rect.width, o.rect.height) for o in added(fill)] == [
        (160, 80),
        (160, 80),
        (50, 32),
        (200, 96),
        (200, 96),
        (160, 80),
    ]


@pytest.mark.parametrize(
    "theme", [PLANT_LIGHT, PLANT_DARK, CLASSIC, PLANT_LIGHT_PLAIN_BUTTONS, MATERIAL_LIGHT]
)
def test_a_label_with_more_lines_makes_a_lamp_only_as_high_as_it_needs(theme: Any) -> None:
    def height(label: str) -> int:
        (obj,) = added(lambda: lamp(label, tag="T"), theme=theme)
        assert obj.rect.width == 160
        return obj.rect.height

    # C-more 9.03 cut off the text OFF of a raised lamp with a height of 94 pixels and two lines, or 112 and
    # three. It showed the whole text at 97 and at 115, and in the frame simple at 80 with three lines. The
    # heights here are up to 3 pixels larger, because pycmore counts whole lines.
    raised = theme is CLASSIC
    assert height("Pump") == 80
    assert height("Pump\nmotor") == (100 if raised else 80)
    assert height("Pump\nmotor\ntwo") == (118 if raised else 83)


@pytest.mark.parametrize(
    "theme", [PLANT_LIGHT, PLANT_DARK, CLASSIC, PLANT_LIGHT_PLAIN_BUTTONS, MATERIAL_LIGHT]
)
@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_4IN], ids=["7 inch", "4 inch"])
@pytest.mark.parametrize("label", ["Pump", "Pump\nmotor", "Pump\nmotor\ntwo"])
def test_a_button_with_a_label_has_the_size_of_one_with_a_lamp(theme: Any, size: Any, label: str):
    def fill():
        with row():
            button("B", tag="T", label=label)
            button("B", tag="T", lamp="F", label=label)

    one, two = added(fill, size=size, theme=theme)
    assert (one.rect.width, one.rect.height) == (two.rect.width, two.rect.height)
    # The label does not make the part that the operator presses too small for a finger.
    assert one.pressed_box(one.rect).height >= size.touch


@pytest.mark.parametrize(
    "theme", [PLANT_LIGHT, PLANT_DARK, CLASSIC, PLANT_LIGHT_PLAIN_BUTTONS, MATERIAL_LIGHT]
)
@pytest.mark.parametrize("add", [numeric_entry, numeric_display])
def test_a_number_has_room_under_a_label_of_any_height(theme: Any, add: Any):
    labels = ["\n".join(["Pump"] * lines) for lines in range(1, 6)]
    objects = [added(lambda label=label: add(label, tag="T"), theme=theme)[0] for label in labels]

    # A label of one line does not change the standard height, and a higher one adds what it needs.
    assert objects[0].rect.height == 96
    assert objects[-1].rect.height > 96
    for obj in objects:
        # The preview puts a red dashed rectangle around a text that has no room.
        assert 'stroke="#ff0000"' not in to_svg(ea9_objects.Screen(1, "Test", (obj,)), PANEL_7IN)


@pytest.mark.parametrize("add", [numeric_entry, numeric_display])
def test_a_number_with_no_room_is_refused(add: Any):
    (found,) = problems_of(lambda: add("Pump\nmotor\nspeed", tag="T", height=60))
    assert "pixels of height for the number, which needs" in found
    least = int(re.search(r"at least (\d+) pixels high", found)[1])  # ty: ignore[not-subscriptable]
    one_screen(lambda: add("Pump\nmotor\nspeed", tag="T", height=least))
    with pytest.raises(LayoutError):
        one_screen(lambda: add("Pump\nmotor\nspeed", tag="T", height=least - 1))


def test_without_a_title_bar_the_screen_starts_at_the_top():
    result = one_screen(lambda: lamp("L", tag="T"), title_bar=False)

    assert [o.name for o in result.objects] == ["ST_Page", "IL_T"]
    assert result.objects[1].rect == Rect(16, 16, 160, 80)


def test_a_screen_without_a_title_has_an_empty_bar():
    with Panel(PANEL_7IN) as hmi:
        with Screen(1):
            pass

    empty: list[Any] = list(hmi.screens[0].objects)
    assert [o.content.text for o in empty] == [" ", " "]


def test_the_theme_of_the_panel():
    result = one_screen(lambda: button("Go", tag="T", role="start"), theme=PLANT_DARK)

    assert result.objects[0].content.back_color == PLANT_DARK.page.back
    assert result.objects[1].content.back_color == PLANT_DARK.title.back
    assert result.objects[3].off.back_color == PLANT_DARK.start.back


def test_at_counts_from_the_area_below_the_title_bar():
    (result,) = added(lambda: lamp("L", tag="T", at=(10, 0, 100, 40)))

    assert result.rect == Rect(10, 60, 100, 40)


def test_objects_on_top_follow_the_others_and_keep_their_names():
    def fill():
        lamp("One", tag="T", on_top=True)
        lamp("Two", tag="T")

    assert [(o.name, o.label.text) for o in added(fill)] == [("IL_T_2", "Two"), ("IL_T", "One")]


def test_names():
    def fill():
        with grid(3, rows=4):
            button("A", tag="Start!")
            button("B", tag="start")
            button("C", tag="Start", name="PB_Start_3")
            button("D", tag="Start")
            text("Speed, rpm", width=100)
            text("!", width=100)
            text("A" * 60, width=100)
            text("A" * 60, width=100)

    names = [o.name for o in added(fill, size=PanelSize(1600, 800))]

    assert names == [
        "PB_Start",
        "PB_start_2",
        "PB_Start_3",
        "PB_Start_4",
        "ST_Speed_rpm",
        "ST",
        "ST_" + "A" * 37,
        "ST_" + "A" * 35 + "_2",
    ]


def test_the_same_code_gives_the_same_names():
    assert pumps() == pumps()


def test_a_screen_that_a_helper_opens():
    @contextlib.contextmanager
    def page(number):
        with Screen(number, f"Page {number}"):
            with column():
                yield

    with Panel(PANEL_7IN) as hmi:
        with page(1):
            lamp("L", tag="T")

    names = [o.name for o in hmi.screens[0].objects]
    assert names == ["ST_Page", "ST_TitleBar", "ST_Title", "IL_T"]


def test_the_layout_functions_are_those_of_the_layout_module():
    assert (build.row, build.column, build.grid, build.spacer) == (row, column, grid, spacer)


# Errors.


def test_an_error_names_the_screen_the_object_its_tag_and_the_line():
    with pytest.raises(LayoutError) as caught:
        with Panel(PANEL_7IN):
            with Screen(2, "Pump"):
                where = line()
                button("Run", tag="Pump1_Cmd", role="go")

    assert caught.value.problems == (
        f'Screen 2 "Pump": button "Run" (Pump1_Cmd) at {after(where)}: role is \'go\'. '
        "Pass one of secondary (any other button), primary (the main button of a screen), "
        "start (a button that starts something, such as a pump), stop (a button that stops something, such as a pump), "
        "success (running or OK), info (the operator has to do something), "
        "warning (suspended or close to a limit), danger (fault or aborted), "
        "light (on, and nothing to do).",
    )


# The same functions for a type checker, which would reject the values of these tests.
any_button: Any = button
any_lamp: Any = lamp
any_numeric_entry: Any = numeric_entry
any_screen_button: Any = screen_button
any_text: Any = text


@pytest.mark.parametrize(
    ("fill", "problem"),
    [
        (
            lambda: any_button("Run", tag=5),
            'button "Run": tag is 5. Pass a Tag, or the name of a tag.',
        ),
        (
            lambda: any_button("Run", tag=""),
            "button \"Run\": tag is ''. Pass the name of a tag.",
        ),
        (
            lambda: any_button(("a", "b"), tag="T"),
            "button (T): text is ('a', 'b'). Pass a string.",
        ),
        (
            lambda: any_button("Run", tag="T", action=None),
            "button \"Run\" (T): action is None. Pass one of 'toggle', ",
        ),
        (lambda: any_lamp("L", tag="T", on=None), 'lamp "L" (T): on is None. Pass a string.'),
        (
            lambda: any_lamp(None, tag="T"),
            'lamp (T): label is None. Pass a text, or "" for an object without a label.',
        ),
        (
            lambda: any_numeric_entry(None, tag="T"),
            'numeric_entry (T): label is None. Pass a text, or "" for an object without a label.',
        ),
        (lambda: any_text(7), "text: text is 7. Pass a string."),
        (
            lambda: any_lamp("L", tag="T", role="stop"),
            "lamp \"L\" (T): role is 'stop'. Pass one of success (running or OK), "
            "info (the operator has to do something), warning (suspended or close to a limit), "
            "danger (fault or aborted), light (on, and nothing to do).",
        ),
        (
            lambda: any_lamp("L", tag="T", on="x" * 501),
            "It has 501 characters. The most is 500.",
        ),
        (
            lambda: any_numeric_entry("S", tag="T", suffix="revolutions"),
            "It has 11 characters. The most is 8.",
        ),
        (
            lambda: any_numeric_entry("S", tag="T", suffix=""),
            'numeric_entry "S" (T): suffix is "", which shows nothing. Leave suffix out.',
        ),
        (
            lambda: any_numeric_entry("S", tag="T", limits=(5, 5)),
            "limits is (5, 5). Pass (lowest, highest), two numbers with the lowest first.",
        ),
        (
            lambda: any_numeric_entry("S", tag="T", limits=(0, float("inf"))),
            "Pass (lowest, highest)",
        ),
        (lambda: any_numeric_entry("S", tag="T", limits=1800), "limits is 1800. Pass (lowest,"),
        (
            lambda: any_numeric_entry("S", tag="T", limits=(0, 1.25), decimals=1),
            "limits has 1.25, and decimals is 1. Raise decimals, or round the limit.",
        ),
        (
            lambda: any_numeric_entry("S", tag="T", limits=(0, 1800), digits=3),
            "digits is 3. The limits need 4 digits.",
        ),
        (
            lambda: any_numeric_entry("S", tag="T", decimals=-1),
            "decimals is -1. Use a whole number of 0 or more.",
        ),
        (
            lambda: any_numeric_entry("S", tag="T", digits=0),
            "digits is 0. Use a whole number of 1 or more.",
        ),
        (
            lambda: any_numeric_entry("S", tag="T", digits=2, decimals=3),
            "decimals is 3. It must be at most digits, which is 2.",
        ),
        (
            lambda: any_numeric_entry("S", tag="T", digits=300),
            "digits is 300. The most is 11.",
        ),
        (
            lambda: any_screen_button("Go", to=None),
            'screen_button "Go": to is None. Pass the number or the title of a screen.',
        ),
        (
            lambda: any_screen_button("Go", to=True),
            'screen_button "Go": to is True. Pass the number or the title of a screen.',
        ),
        (lambda: any_lamp("L", tag="T", name=""), "name is ''. Pass a name."),
        (lambda: any_lamp("L", tag="T", name="n" * 41), "It has 41 characters. The most is 40."),
        (
            lambda: any_lamp("L", tag="T", name="st_title"),
            "has name='st_title'. That is the name of the title.",
        ),
        (
            lambda: any_lamp("L", tag="T", name="st_titlebar"),
            "has name='st_titlebar'. That is the name of an object that the screen adds itself.",
        ),
    ],
)
def test_an_argument_that_is_not_allowed(fill, problem):
    (found,) = problems_of(fill)

    assert problem in found


# Each call that shows a state of the machine, with a role as its argument.
WITH_A_STATE: dict[str, Any] = {
    "lamp": lambda role: lamp("L", tag="T", role=role),
    "button": lambda role: button("B", tag="T", lamp="Run", role=role),
    "box": lambda role: box(tag="T", role=role),
    "circle": lambda role: circle(tag="T", role=role),
    "line": lambda role: build.line(tag="T", role=role),
    "text_display": lambda role: text_display("D", tag="N", states={2: "Done"}, roles={2: role}),
    "gauge": lambda role: gauge("G", tag="N", limits=(0, 100), zones={role: (0, 100)}),
}


@pytest.mark.parametrize("function", WITH_A_STATE)
def test_each_object_that_shows_a_state_accepts_every_role_for_one(function: str) -> None:
    # The test of the themes checks that each role has another color.
    looks = {repr(added(partial(WITH_A_STATE[function], role))) for role in STATES}
    assert len(looks) == len(STATES)


@pytest.mark.parametrize("wrong", ["stopped", "current", "", ["success"]])
@pytest.mark.parametrize("function", WITH_A_STATE)
def test_a_role_that_is_no_state_lists_each_state_with_its_meaning(
    function: str, wrong: Any
) -> None:
    if function == "gauge" and isinstance(wrong, list):
        pytest.skip("A list cannot be the key of a zone.")
    (problem,) = problems_of(lambda: WITH_A_STATE[function](wrong))
    assert repr(wrong) in problem
    assert "Did you mean" not in problem
    assert all(f"{role} ({MEANINGS[role]})" in problem for role in STATES)


# Words that somebody may try, with the role that each one means.
OTHER_WORDS = {
    **dict.fromkeys(("error", "fault", "alarm", "critical"), "danger"),
    **dict.fromkeys(("run", "running", "ok"), "success"),
    **dict.fromkeys(("operator", "action"), "info"),
    **dict.fromkeys(("white", "done"), "light"),
    **dict.fromkeys(("neutral", "default"), "secondary"),
    "reset": "primary",
}


@pytest.mark.parametrize("word", [*OTHER_WORDS, "Fault", " OK"])
@pytest.mark.parametrize("function", WITH_A_STATE)
def test_another_common_word_is_an_error_that_names_the_role(function: str, word: str) -> None:
    (problem,) = problems_of(lambda: WITH_A_STATE[function](word))
    meant = OTHER_WORDS[word.strip().lower()]
    # Only a button is `primary` or `secondary`.
    known = meant in STATES or function == "button"
    assert (f"Did you mean '{meant}'? Pass one of" in problem) == known
    assert ("Did you mean" in problem) == known


def test_two_objects_with_one_name():
    def fill():
        lamp("A", tag="T", name="Same")
        lamp("B", tag="T", name="same")

    (problem,) = problems_of(fill)

    assert problem == 'lamp "B" (T) has name=\'same\'. That is the name of lamp "A" (T).'


def test_one_error_lists_the_problems_of_arguments_and_of_the_layout():
    def fill():
        lamp("L", tag="T", role="no")
        button("B", tag="T", width=0)
        button("C", tag="T", width=10)

    (first, second), (small,) = report(lambda: one_screen(fill))

    assert "role is 'no'" in first
    assert "width=0" in second
    assert "is 10 x 80 pixels" in small


@pytest.mark.parametrize(
    ("fill", "words"),
    [
        (lambda: any_button("a\ud800", tag="T"), "text is 'a\\ud800'. It has half"),
        (lambda: any_button("a", tag="T", on="\udc00"), "on is '\\udc00'. It has half"),
        (lambda: lamp("\ud800", tag="T"), "label is '\\ud800'. It has half"),
        (lambda: any_button("a\0b", tag="T"), 'button "a\\x00b" (T) at '),
        (lambda: any_button("a\0b", tag="T"), "text is 'a\\x00b'. It has a control character"),
        (lambda: any_button("a", tag="T", on="\f"), "It has a control character (U+000C)."),
        (lambda: any_button("a", tag="\ud800"), "tag is '\\ud800'. It has half"),
        (lambda: any_button("a", tag="T", name="\ud800"), "name is '\\ud800'. It has"),
        (
            lambda: numeric_entry("a", tag="T", suffix="\ud800"),
            "suffix is '\\ud800'. It has half",
        ),
        (lambda: any_button("a", tag="T", width=10**5000), "with over 4300 digits"),
        (lambda: any_button("a", tag="T", height=-(10**5000)), "with over 4300 digits"),
        (lambda: any_button("a", tag="T", at=(0, 0, 10**5000, 80)), "with over 4300 digits"),
        (lambda: screen_button("a", to=10**5000), "to is <a number with over 4300 digits>"),
        (lambda: screen_button("a", to=1000), "to is 1000. It must be 1 to 999."),
    ],
)
def test_a_value_that_cannot_be_written_or_shown_is_named_with_its_line(fill, words):
    with pytest.raises(LayoutError) as raised:
        one_screen(fill)

    found = raised.value.problems
    assert any(words in problem for problem in found), found
    assert all(__file__ in problem for problem in found)
    "\n".join(found).encode("utf-8")  # The message can be printed.


@pytest.mark.parametrize(
    ("number", "title", "options", "words"),
    [
        (10**5000, "", {}, "number is <a number with over 4300 digits>."),
        (1000, "", {}, "number is 1000. It must be 1 to 999."),
        (1, "\ud800", {}, "title is '\\ud800'. It has half"),
        (1, "\ud800", {"title_bar": False}, "title is '\\ud800'. It has half"),
        (1, "", {"gap": 10**5000}, None),
        (1, "", {"padding": 10**5000}, None),
    ],
    # pytest cannot turn a number of this length into an ID.
    ids=["huge number", "1000", "title", "title without bar", "huge gap", "huge padding"],
)
def test_a_screen_value_that_cannot_be_written_or_shown(number, title, options, words):
    with pytest.raises(LayoutError) as raised:
        with Panel(PANEL_7IN):
            with Screen(number, title, **options):
                any_button("a", tag="T")
                any_button("b", tag="T")

    message = str(raised.value)
    message.encode("utf-8")
    assert __file__ in message
    assert words is None or words in message, message


def test_screen_999_is_the_last():
    with Panel(PANEL_7IN) as hmi:
        with Screen(999):
            pass

    assert hmi.screens[0].number == 999


def test_an_unknown_argument():
    with pytest.raises(LayoutError, match="colour= is not an argument of lamp. Pass role=."):
        one_screen(lambda: lamp("L", tag="T", colour=1))


def test_an_object_outside_a_screen():
    with pytest.raises(LayoutError, match="must be called inside a Screen"):
        lamp("L", tag="T")


def test_a_theme_that_is_not_a_theme():
    where = line()
    with pytest.raises(LayoutError) as caught:
        Panel(PANEL_7IN, "dark")  # ty: ignore[invalid-argument-type]

    assert caught.value.problems == (
        f"Panel() at {after(where, 2)} has theme='dark'. Pass a Theme.",
    )


@pytest.mark.parametrize(
    ("number", "title", "options", "problem"),
    [
        (1, "x" * 600, {}, "It has 600 characters."),
        (1, 5, {}, "title is 5. Pass a string."),
        (70000, "Test", {}, "number is 70000."),
        (0, "Test", {}, "has number=0. Use a whole number of 1 or more."),
        (1, "Test", {"title_bar": 1}, "title_bar is 1. Pass True or False."),
    ],
)
def test_a_screen_that_a_project_cannot_hold(number, title, options, problem):
    with pytest.raises(LayoutError) as caught:
        with Panel(PANEL_7IN) as hmi:
            with Screen(number, title, **options):
                pass

    assert any(problem in found for found in caught.value.problems), caught.value.problems
    assert hmi.screens == ()


def test_a_panel_that_is_too_low_for_the_title_bar():
    (problem,) = problems_of(lambda: None, size=PanelSize(800, 60))

    assert "has a title bar of 60 pixels, and the panel is 60 pixels high" in problem


def test_outside_the_area_below_the_title_bar():
    fill = lambda: lamp("L", tag="T", at=(0, 380, 100, 60))  # noqa: E731
    errors, (problem,) = report(lambda: one_screen(fill))

    assert errors == ()
    assert problem.endswith("ends at y = 440. The area below the title bar is 420 pixels high.")


def test_the_panel_has_the_texts_of_its_warnings():
    def fill():
        with Panel(PANEL_7IN) as hmi:
            for number in (1, 2):
                with Screen(number, "Pumps"):
                    with row(gap=16 * number):
                        for name in "ABCDE":
                            button(name, tag=name, width=160)
            with Screen(3, "Tanks"), row():
                lamp("Full", tag="Full", width=900)
        kept.append(hmi)

    kept: list[Any] = []
    errors, found = report(fill)
    (hmi,) = kept

    assert errors == () and len(hmi.screens) == 3
    assert [text.partition(": ")[2] for text in found] == list(hmi.warnings)
    first, second, tanks = hmi.warnings
    assert first.startswith('Screen 1 "Pumps": the row')
    assert "needs 864 pixels of width and has 768." in first
    assert second.startswith('Screen 2 "Pumps": the row')
    assert "needs 928 pixels of width and has 768." in second
    assert tanks.startswith('Screen 3 "Tanks": the row')
    assert [o.rect.x for o in hmi.screens[0].objects if o.name.startswith("PB_")] == [
        16 + 176 * n for n in range(5)
    ]


@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_EA3_4IN], ids=["cm5", "micro"])
@pytest.mark.parametrize(
    ("side", "at", "covered"),
    [
        ({"width": 100}, (130, 30, 160, 80), "One"),
        ({"height": 100}, (16, 170, 160, 80), "Three"),
    ],
    ids=["right", "below"],
)
def test_an_object_that_extends_past_its_group_can_overlap_another_one(size, side, at, covered):
    def fill():
        with group("A", **side):
            button("One", tag="Bit", width=160, height=80)
            button("Three", tag="Bit", width=160, height=80)
        lamp("Two", tag="Bit", at=at)

    errors, warned = report(lambda: one_screen(fill, size=size, title_bar=False))

    # The lamp does not touch the panel of the group.
    (found,) = [text for text in warned if "overlaps" in text or "lies above" in text]
    assert errors == ()
    assert 'lamp "Two" (Bit)' in found
    assert f'{"lies above" if size.micro else "overlaps"} button "{covered}"' in found


def test_a_text_in_a_row_that_is_too_long_has_the_width_of_its_text():
    def fill(width):
        with row():
            for n in range(4):
                text(f"Pump {n}")
                button("Go", tag="Bit", width=width)

    tight = added_quietly(lambda: fill(200))
    wide = {o.rect.width for o in tight if isinstance(o, StaticText)}
    (label,) = {o.rect.width for o in added(lambda: fill(20 + 60)) if isinstance(o, StaticText)}

    assert len(wide) == 1 and min(wide) > 50
    # Where the row fits, the texts divide what is left.
    assert label == (768 - 7 * 16 - 4 * 80) // 4


def test_the_advice_of_a_row_with_texts_leaves_room_for_them():
    def fill(width):
        with row():
            for n in range(4):
                text(f"Pump {n}")
                button("Go", tag="Bit", width=width)

    _, (warned,) = report(lambda: one_screen(lambda: fill(200)))
    remove = int(warned.partition("Remove ")[2].partition(" ")[0])
    widths = {
        o.rect.width
        for o in added(lambda: fill(200 - -(-remove // 4)))
        if isinstance(o, StaticText)
    }
    assert min(widths) > 50


def test_a_group_that_is_too_narrow_is_built_with_its_label():
    def fill():
        with group("A label that is much too long", width=1):
            lamp("L", tag="T")

    errors, found = report(lambda: one_screen(fill))
    assert errors == () and found
    assert all(min(o.rect.width, o.rect.height) > 0 for o in added_quietly(fill))


def test_a_screen_call_without_with_names_the_line_of_the_caller():
    with pytest.raises(LayoutError) as caught:
        with Panel(PANEL_7IN):
            where = line()
            Screen(1)

    (problem,) = caught.value.problems
    assert problem.startswith(f"Screen() at {after(where)} was never opened.")


# Every argument of every function, with a value of the wrong type and a wrong value. Each
# problem must name the argument and the line of the call.


def _given(kw: dict[str, Any], defaults: dict[str, Any]) -> dict[str, Any]:
    """Return the arguments of a call: *defaults*, with those of *kw* over them."""
    return {**defaults, **kw}


def _call_panel(**kw):
    with Panel(**_given(kw, {"size": PANEL_7IN})):
        pass


def _call_screen(**kw):
    with Panel(PANEL_7IN):
        with Screen(**_given(kw, {"number": 1})):
            pass


def _call_pages(**kw):
    with Panel(PANEL_7IN):
        for _ in pages(**_given(kw, {"title": "P", "items": [1], "per_screen": 1, "start": 1})):
            pass


def _call_popup(**kw):
    with Panel(PANEL_7IN):
        with Screen(1):
            pass
        with Popup(**_given(kw, {"number": 101, "title": "W", "tag": "T", "over": 1})):
            pass


def _call_button(**kw):
    one_screen(lambda: button(**_given(kw, {"text": "B", "tag": "T"})))


def _call_lamp(**kw):
    one_screen(lambda: lamp(**_given(kw, {"label": "L", "tag": "T"})))


def _call_numeric_entry(**kw):
    one_screen(lambda: numeric_entry(**_given(kw, {"label": "N", "tag": "T"})))


def _call_numeric_display(**kw):
    one_screen(lambda: numeric_display(**_given(kw, {"label": "N", "tag": "T"})))


def _call_screen_button(**kw):
    one_screen(lambda: screen_button(**_given(kw, {"text": "S", "to": 1})))


def _call_text(**kw):
    one_screen(lambda: text(**_given(kw, {"text": "S"})))


def _call_row(**kw):
    def fill():
        with row(**kw):
            lamp("L", tag="T")

    one_screen(fill)


def _call_column(**kw):
    def fill():
        with column(**kw):
            lamp("L", tag="T")

    one_screen(fill)


def _call_stack(**kw):
    def fill():
        with stack(**kw):
            lamp("L", tag="T")

    one_screen(fill)


def _call_group(**kw):
    def fill():
        with group(**_given(kw, {"label": "G"})):
            lamp("L", tag="T")

    one_screen(fill)


def _call_grid(**kw):
    def fill():
        with grid(**_given(kw, {"columns": 2})):
            lamp("L", tag="T")

    one_screen(fill)


def _call_spacer(**kw):
    one_screen(lambda: spacer(**kw))


# A value of the wrong type, then a wrong value.
_OPTIONS = {
    "width": ("a", 0),
    "height": ("a", 0),
    "grow": ("a", -1),
    "at": (5, (0, 0, 0, 0)),
    "horizontal": (5, "middle"),
    "vertical": (5, "middle"),
    "on_top": (None, 2),
}


@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_EA3_4IN], ids=str)
def test_a_screen_can_have_another_theme(size: PanelSize) -> None:
    def add(number: int, **options: Any) -> None:
        with Screen(number, "Main", next=3, **options):
            button("Go", tag="Go")
            with group("Values"):
                numeric_display("Speed", tag="Speed")

    tags = [Tag("Go", TagDataType.DISCRETE), Tag("Speed", TagDataType.SIGNED_INT_16)]
    with Panel(size, tags=tags) as mixed:
        add(1, theme=PLANT_DARK)
        add(2)
        with Screen(3, "Last"):
            pass
    with Panel(size, PLANT_DARK, tags=tags) as dark:
        add(1)
        with Screen(3, "Last"):
            pass
    with Panel(size, tags=tags) as light:
        add(2)
        with Screen(3, "Last"):
            pass
    assert mixed.screens == (dark.screens[0], *light.screens)
    assert dark.screens[1] != light.screens[1]


def test_a_theme_of_a_screen_with_a_font_that_the_panel_lacks() -> None:
    theme = replace(PLANT_LIGHT, value_font=Font("KOYO6x8LO", 6))
    with pytest.raises(LayoutError, match="value_font of the theme is not valid"):
        with Panel(PANEL_7IN), Screen(1, "Main", theme=theme):
            pass


# Both values of `settings` have a wrong type. `test_ea9_calls.py` tests its paths and values.
_COMMON = {**_OPTIONS, "visible": (5, ""), "settings": ("a", 5), "style": (5, "simple")}
_FONT = {"font": ("Arial", Font("DSEG7 Classic", 24))}
_COMMON = {**_COMMON, **_FONT}
_BLOCK = {**_OPTIONS, **_FONT}
_SPACE = {"gap": ("a", -1), "padding": ("a", -1)}
_LONG = "x" * 501
_ARGUMENTS = {
    "Panel": {
        "size": ((800, 480), PanelSize(40000, 480)),
        "theme": (5, "dark"),
        "tags": (5, [*[Tag("Bit", TagDataType.DISCRETE)] * 2]),
        "exponents": ("no", 0),
        **_SPACE,
        **_FONT,
    },
    "Screen": {
        "number": ("1", 70000),
        "title": (None, "a\tb"),
        "back": ("2", 1000),
        "next": (True, 0),
        "title_bar": (None, 1),
        "theme": (5, "dark"),
        "password": (5, "Boss"),
        **_SPACE,
        **_FONT,
    },
    "pages": {
        "title": (None, "a\tb"),
        "items": (5, "Pump 1"),
        "per_screen": ("4", 0),
        "start": ("1", 0),
        "back": ("2", 1000),
        "next": (True, 0),
        "password": (5, ["Managers", "Boss"]),
        **_SPACE,
        **_FONT,
    },
    "Popup": {
        "number": ("1", 70000),
        "title": (None, "a\tb"),
        "tag": (5, ""),
        "over": (5.5, 1000),
        "modal": (None, 1),
        "close": (5, " "),
        "at": (5, (0, 0, 0, 0)),
        "width": ("a", 0),
        "height": ("a", 0),
        "password": (5, "Managers"),
        **_SPACE,
        **_FONT,
    },
    "title_bar": {},
    "button": {
        "text": (None, _LONG),
        "tag": (5, ""),
        "lamp": (5, ""),
        "on": (5, _LONG),
        "role": ([], "go"),
        "action": (0, "TOGGLE"),
        "label": (5, _LONG),
        "look": (5, "lever_up"),
        "press_delay": ("2", 11),
        "name": (5, ""),
        **_COMMON,
    },
    "lamp": {
        "label": (None, _LONG),
        "tag": (None, ""),
        "on": (None, _LONG),
        "off": (5, "a\tb"),
        "role": (None, "stop"),
        "look": (5, "oval"),
        "name": (5, "n" * 41),
        **_COMMON,
    },
    "numeric_entry": {
        "label": (None, _LONG),
        "tag": (5, ""),
        "limits": (5, (5, 5)),
        "digits": (1.5, 12),
        "decimals": ("1", -1),
        "suffix": (5, "x" * 9),
        "name": (5, ""),
        **_COMMON,
    },
    "numeric_display": {
        "label": (None, _LONG),
        "tag": (5, ""),
        "limits": (5, (5, 5)),
        "digits": (1.5, 12),
        "decimals": ("1", -1),
        "suffix": (5, "x" * 9),
        "name": (5, ""),
        **_COMMON,
    },
    "screen_button": {
        "text": (None, _LONG),
        "to": ("2", 1000),
        "role": (5, "start"),
        "name": (5, ""),
        **_COMMON,
    },
    "text": {
        "text": (None, _LONG),
        "role": (None, "start"),
        "name": (5, ""),
        **_COMMON,
    },
    "row": {**_SPACE, **_BLOCK},
    "column": {**_SPACE, **_BLOCK},
    "stack": _BLOCK,
    "group": {"label": (None, _LONG), **_SPACE, **_BLOCK},
    "grid": {"columns": ("x", 0), "rows": (1.5, 0), **_SPACE, **_BLOCK},
    "spacer": {key: _OPTIONS[key] for key in ("width", "height", "grow")},
}
_CALLS = {
    "Panel": (_call_panel, 1),
    "Screen": (_call_screen, 2),
    "pages": (_call_pages, 2),
    "Popup": (_call_popup, 4),
    "title_bar": (build.title_bar, 0),
    "button": (_call_button, 1),
    "lamp": (_call_lamp, 1),
    "numeric_entry": (_call_numeric_entry, 1),
    "numeric_display": (_call_numeric_display, 1),
    "screen_button": (_call_screen_button, 1),
    "text": (_call_text, 1),
    "row": (_call_row, 2),
    "column": (_call_column, 2),
    "stack": (_call_stack, 2),
    "group": (_call_group, 2),
    "grid": (_call_grid, 2),
    "spacer": (_call_spacer, 1),
}


@pytest.mark.parametrize("function", _ARGUMENTS)
def test_the_table_of_arguments_is_complete(function):
    parameters = inspect.signature(getattr(build, function)).parameters.values()
    names = {p.name for p in parameters if p.kind is not p.VAR_KEYWORD}
    if any(p.kind is p.VAR_KEYWORD for p in parameters):
        names |= set(Common.__annotations__)

    assert set(_ARGUMENTS[function]) == names
    assert set(_ARGUMENTS) == set(_CALLS)
    # `test_ea9_feel.py` tests the arguments of every function that adds an object. `when` reports
    # nothing itself.
    functions = {n for n in build.__all__ if n.islower()} - {*FUNCTIONS, "when"}
    assert set(_ARGUMENTS) >= {"Panel", "Popup", "Screen", *functions}


@pytest.mark.parametrize(
    ("function", "argument", "value"),
    [
        pytest.param(function, argument, value, id=f"{function}-{argument}-{kind}")
        for function, arguments in _ARGUMENTS.items()
        for argument, values in arguments.items()
        for kind, value in zip(("type", "value"), values, strict=True)
    ],
)
def test_a_bad_argument_is_named_with_the_line_of_the_call(function, argument, value):
    call, offset = _CALLS[function]
    # The line with the call of the function under test.
    where = f"{HERE}:{call.__code__.co_firstlineno + offset}"

    with pytest.raises(LayoutError) as caught:
        call(**{argument: value})

    named = re.compile(rf"\b{argument}(\.\w+)?( is |=)")
    assert any(named.search(p) and where in p for p in caught.value.problems), (
        where,
        caught.value.problems,
    )
