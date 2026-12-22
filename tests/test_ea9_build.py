"""Test the functions of `pycmore.ea9.build`."""

from __future__ import annotations

import contextlib
import inspect
import random
import re
from dataclasses import dataclass, replace
from typing import Any

import pytest

from pycmore.ea9 import build
from pycmore.ea9._convert import screen_fonts, screen_from_record, screen_to_record
from pycmore.ea9._records import ScreenRecord
from pycmore.ea9._rect import Rect
from pycmore.ea9.build import (
    CLASSIC,
    PANEL_7IN,
    PLANT_DARK,
    PLANT_LIGHT,
    PLANT_LIGHT_PLAIN_BUTTONS,
    ButtonAction,
    LayoutError,
    PanelSize,
    button,
    column,
    grid,
    lamp,
    numeric_entry,
    panel,
    row,
    screen,
    spacer,
    text,
)
from pycmore.ea9.objects import (
    Caption,
    IndicatorLight,
    Label,
    LabelPosition,
    NumericEntry,
    PushButton,
    Range,
    Screen,
    StaticText,
)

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
    with panel(size, theme) as hmi:
        with screen(1, "Test", **options):
            fill()
    (result,) = hmi.screens
    return result


def added(fill, **options) -> list[Any]:
    """Return the objects of *fill*, without the page and the title bar."""
    return [o for o in one_screen(fill, **options).objects if o.name not in ("ST_Page", "ST_Title")]


def problems_of(fill, **options) -> list[str]:
    """Return the problems of a screen, without the screen name and the lines of this file."""
    with pytest.raises(LayoutError) as caught:
        one_screen(fill, **options)
    return [
        re.sub(rf" at {re.escape(HERE)}:\d+( \([^)]*\))?", "", p.removeprefix('Screen 1 "Test": '))
        for p in caught.value.problems
    ]


# The example of the module.


def pumps() -> tuple[Screen, ...]:
    with panel(PANEL_7IN) as hmi:
        for n in range(1, 4):
            with screen(n, f"Pump {n}"):
                with row():
                    button("Start", tag=f"Pump{n}_Start", role="start")
                    button("Stop", tag=f"Pump{n}_Stop", role="stop")
                    lamp("Running", tag=f"Pump{n}_Run", role="run")
                numeric_entry("Speed, rpm", tag=f"Pump{n}_Speed", limits=(0, 1800))
    return hmi.screens


def _button(name, x, tag, label, color):
    text_color, back_color = color
    caption = Caption(
        text=label, text_color=text_color, back_color=back_color, font=PLANT_LIGHT.button_font
    )
    return PushButton(
        name,
        Rect(x, 68, 160, 80),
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
        font=PLANT_LIGHT.label_font,
    )


def test_the_example_has_these_objects():
    screens = pumps()

    assert [(s.number, s.title) for s in screens] == [(1, "Pump 1"), (2, "Pump 2"), (3, "Pump 3")]
    page = StaticText(
        "ST_Page",
        Rect(0, 0, 800, 480),
        content=Caption(text=" ", text_color=2, back_color=13, font=PLANT_LIGHT.note_font),
        frame=0,
    )
    title = StaticText(
        "ST_Title",
        Rect(0, 0, 800, 52),
        content=Caption(text="Pump 1", text_color=15, back_color=4, font=PLANT_LIGHT.title_font),
        frame=0,
    )
    button_font = PLANT_LIGHT.button_font
    running = IndicatorLight(
        "IL_Running",
        Rect(368, 68, 160, 80),
        tag="Pump1_Run",
        label=_label("Running"),
        on=Caption(text="ON", text_color=0, back_color=90, font=button_font),
        off=Caption(text="OFF", text_color=4, back_color=12, font=button_font),
        frame=16,
    )
    speed = NumericEntry(
        "NE_Speed_rpm",
        Rect(16, 368, 200, 96),
        tag="Pump1_Speed",
        label=_label("Speed, rpm"),
        value=replace(
            NumericEntry("x", Rect(0, 0, 1, 1)).value,
            text_color=0,
            back_color=15,
            font=PLANT_LIGHT.value_font,
        ),
        range=Range(enabled=True, minimum=0, maximum=1800),
        total_digits=4,
        frame=16,
    )
    assert screens[0].objects == (
        page,
        title,
        _button("PB_Start", 16, "Pump1_Start", "Start", (0, 33)),
        _button("PB_Stop", 192, "Pump1_Stop", "Stop", (15, 18)),
        running,
        speed,
    )


def _template() -> ScreenRecord:
    head = b"EA-SCR  \0\0\x34\x06".ljust(300, b"\0")
    return ScreenRecord(head, 99, "Template", "", bytes(11), ())


def _round_trip(result: Screen) -> None:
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
    kind = rng.choice([button, lamp, numeric_entry, text])
    if kind is button:
        kind(
            rng.choice([words, (words, "Released")]),
            tag=f"T{rng.randrange(5)}",
            role=rng.choice(PushButton.ROLES),
            action=rng.choice(list(ButtonAction)),
            **options,
        )
    elif kind is lamp:
        kind(words, tag="Run", on="Yes", role=rng.choice(IndicatorLight.ROLES), **options)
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
    for _ in range(300):
        theme = rng.choice([PLANT_LIGHT, PLANT_DARK, CLASSIC, PLANT_LIGHT_PLAIN_BUTTONS])
        with panel(PanelSize(1600, 1000), theme) as hmi:
            with screen(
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


def test_a_pair_of_texts_of_a_button():
    (result,) = added(lambda: button(("Running", "Start"), tag="Run"))

    assert (result.on.text, result.off.text) == ("Running", "Start")
    assert result.name == "PB_Start"


def test_another_action():
    (result,) = added(lambda: button("Run", tag="Run", action=ButtonAction.TOGGLE))

    assert result.action is ButtonAction.TOGGLE


def test_a_tag_can_be_an_object_with_a_name():
    @dataclass
    class Tag:
        name: str

    (result,) = added(lambda: lamp("Run", tag=Tag("Pump1_Run")))

    assert result.tag == "Pump1_Run"


def test_the_texts_and_the_role_of_a_lamp():
    (result,) = added(lambda: lamp("Level", tag="L", on="HIGH", off="OK", role="fault"))

    assert (result.on.text, result.off.text, result.label.text) == ("HIGH", "OK", "Level")
    assert (result.on.back_color, result.off.back_color) == (PLANT_LIGHT.fault.back, 12)


@pytest.mark.parametrize(
    ("arguments", "total", "fractional", "limits"),
    [
        ({}, 4, None, None),
        ({"decimals": 1}, 4, 1, None),
        ({"decimals": 4}, 5, 4, None),
        ({"digits": 6}, 6, None, None),
        ({"limits": (0, 9)}, 1, None, (0, 9)),
        ({"limits": (-500, 20)}, 3, None, (-500, 20)),
        ({"limits": (0, 0.5), "decimals": 2}, 3, 2, (0, 0.5)),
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


def test_a_text_is_32_high_and_as_wide_as_its_container():
    (result,) = added(lambda: text("Pumps", role="title"))

    assert result.rect == Rect(16, 68, 768, 32)
    assert (result.name, result.content.text) == ("ST_Pumps", "Pumps")
    assert result.content.font == PLANT_LIGHT.title_font


def test_the_standard_sizes():
    def fill():
        with row():
            button("B", tag="T")
            lamp("L", tag="T")
            numeric_entry("N", tag="T")
            text("S", width=50)

    assert [(o.rect.width, o.rect.height) for o in added(fill)] == [
        (160, 80),
        (160, 80),
        (200, 96),
        (50, 32),
    ]


def test_without_a_title_bar_the_screen_starts_at_the_top():
    result = one_screen(lambda: lamp("L", tag="T"), title_bar=False)

    assert [o.name for o in result.objects] == ["ST_Page", "IL_L"]
    assert result.objects[1].rect == Rect(16, 16, 160, 80)


def test_a_screen_without_a_title_has_an_empty_bar():
    with panel(PANEL_7IN) as hmi:
        with screen(1):
            pass

    empty: list[Any] = list(hmi.screens[0].objects)
    assert [o.content.text for o in empty] == [" ", " "]


def test_the_theme_of_the_panel():
    result = one_screen(lambda: button("Go", tag="T", role="start"), theme=PLANT_DARK)

    assert result.objects[0].content.back_color == PLANT_DARK.page.back
    assert result.objects[2].off.back_color == PLANT_DARK.start.back


def test_at_counts_from_the_area_below_the_title_bar():
    (result,) = added(lambda: lamp("L", tag="T", at=(10, 0, 100, 40)))

    assert result.rect == Rect(10, 52, 100, 40)


def test_objects_on_top_follow_the_others_and_keep_their_names():
    def fill():
        lamp("Run", tag="T", on_top=True)
        lamp("Run", tag="T")

    assert [o.name for o in added(fill)] == ["IL_Run_2", "IL_Run"]


def test_names():
    def fill():
        with grid(3, rows=4):
            button("Start!", tag="T")
            button("start", tag="T")
            button("Start", tag="T", name="PB_Start_3")
            button("Start", tag="T")
            numeric_entry("Speed, rpm", tag="T")
            button("", tag="T")
            text("A" * 60, width=100)
            text("A" * 60, width=100)

    names = [o.name for o in added(fill, size=PanelSize(1600, 800))]

    assert names == [
        "PB_Start",
        "PB_start_2",
        "PB_Start_3",
        "PB_Start_4",
        "NE_Speed_rpm",
        "PB",
        "ST_" + "A" * 37,
        "ST_" + "A" * 35 + "_2",
    ]


def test_the_same_code_gives_the_same_names():
    assert pumps() == pumps()


def test_a_screen_that_a_helper_opens():
    @contextlib.contextmanager
    def page(number):
        with screen(number, f"Page {number}"):
            with column():
                yield

    with panel(PANEL_7IN) as hmi:
        with page(1):
            lamp("L", tag="T")

    assert [o.name for o in hmi.screens[0].objects] == ["ST_Page", "ST_Title", "IL_L"]


def test_the_layout_functions_are_those_of_the_layout_module():
    assert (build.row, build.column, build.grid, build.spacer) == (row, column, grid, spacer)


# Errors.


def test_an_error_names_the_screen_the_object_its_tag_and_the_line():
    with pytest.raises(LayoutError) as caught:
        with panel(PANEL_7IN):
            with screen(2, "Pump"):
                where = line()
                button("Run", tag="Pump1_Cmd", role="go")

    assert caught.value.problems == (
        f'Screen 2 "Pump": button "Run" (Pump1_Cmd) at {after(where)}: role is \'go\'. '
        "Pass one of neutral, start, stop, reset, run.",
    )


# The same functions for a type checker, which would reject the values of these tests.
any_button: Any = button
any_lamp: Any = lamp
any_numeric_entry: Any = numeric_entry
any_text: Any = text


@pytest.mark.parametrize(
    ("fill", "problem"),
    [
        (
            lambda: any_button("Run", tag=5),
            'button "Run": tag is 5. Pass the name of a tag, or an object with a name.',
        ),
        (
            lambda: any_button("Run", tag=""),
            "button \"Run\" (): tag is ''. Pass the name of a tag.",
        ),
        (
            lambda: any_button(("a", "b", "c"), tag="T"),
            "button (T): text is ('a', 'b', 'c'). Pass a string, or a pair (pressed, released).",
        ),
        (
            lambda: any_button("Run", tag="T", action=None),
            'button "Run" (T): action is None. Pass a ButtonAction.',
        ),
        (lambda: any_lamp("L", tag="T", on=None), 'lamp "L" (T): on is None. Pass a string.'),
        (lambda: any_lamp(None, tag="T"), "lamp (T): label is None. Pass a string."),
        (
            lambda: any_numeric_entry(None, tag="T"),
            "numeric_entry (T): label is None. Pass a string.",
        ),
        (lambda: any_text(7), "text: text is 7. Pass a string."),
        (
            lambda: any_lamp("L", tag="T", role="stop"),
            "lamp \"L\" (T): role is 'stop'. Pass one of run, warning, fault.",
        ),
        (
            lambda: any_lamp("L", tag="T", on="x" * 41),
            "It has 41 characters. The most is 40.",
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
            "limits has 1.25, and the entry has 1 decimals. Raise decimals, or round the limit.",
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
            "fractional_digits is 3. It must be at most total_digits, which is 2.",
        ),
        (
            lambda: any_numeric_entry("S", tag="T", digits=300),
            "total_digits is 300. It must be 0 to 255.",
        ),
        (lambda: any_lamp("L", tag="T", name=""), "name is ''. Pass a name."),
        (lambda: any_lamp("L", tag="T", name="n" * 41), "It has 41 characters. The most is 40."),
        (
            lambda: any_lamp("L", tag="T", name="st_title"),
            "has name='st_title'. That is the name of an object that the screen adds itself.",
        ),
    ],
)
def test_an_argument_that_is_not_allowed(fill, problem):
    (found,) = problems_of(fill)

    assert problem in found


def test_two_objects_with_one_name():
    def fill():
        lamp("A", tag="T", name="Same")
        lamp("B", tag="T", name="same")

    (problem,) = problems_of(fill)

    assert problem == 'lamp "B" (T) has name=\'same\'. That is the name of lamp "A" (T).'


def test_one_error_lists_the_problems_of_arguments_and_of_the_layout():
    def fill():
        lamp("L", tag="T", role="no")
        button("B", tag="T", width=10)

    first, second = problems_of(fill)

    assert "role is 'no'" in first
    assert "is 10 x 80 pixels" in second


def test_an_unknown_argument():
    with pytest.raises(TypeError, match="lamp\\(\\) got an unexpected keyword argument 'colour'"):
        one_screen(lambda: lamp("L", tag="T", colour=1))


def test_an_object_outside_a_screen():
    with pytest.raises(LayoutError, match="must be called inside a screen"):
        lamp("L", tag="T")


def test_a_theme_that_is_not_a_theme():
    where = line()
    with pytest.raises(LayoutError) as caught:
        panel(PANEL_7IN, "dark")  # ty: ignore[invalid-argument-type]

    assert caught.value.problems == (
        f"panel() at {after(where, 2)} has theme='dark'. Pass a Theme.",
    )


@pytest.mark.parametrize(
    ("number", "title", "options", "problem"),
    [
        (1, "x" * 600, {}, "It has 600 characters."),
        (1, 5, {}, "title is not valid."),
        (70000, "Test", {}, "number is not valid."),
        (0, "Test", {}, "has number=0. Use a whole number of 1 or more."),
        (1, "Test", {"title_bar": 1}, "title_bar is 1. Pass True or False."),
    ],
)
def test_a_screen_that_a_project_cannot_hold(number, title, options, problem):
    with pytest.raises(LayoutError) as caught:
        with panel(PANEL_7IN) as hmi:
            with screen(number, title, **options):
                pass

    assert any(problem in found for found in caught.value.problems), caught.value.problems
    assert hmi.screens == ()


def test_a_panel_that_is_too_low_for_the_title_bar():
    (problem,) = problems_of(lambda: None, size=PanelSize(800, 52))

    assert "has a title bar of 52 pixels, and the panel is 52 pixels high" in problem


def test_outside_the_area_below_the_title_bar():
    (problem,) = problems_of(lambda: lamp("L", tag="T", at=(0, 400, 100, 40)))

    assert problem.endswith("ends at y = 440. The area below the title bar is 428 pixels high.")


def test_a_screen_call_without_with_names_the_line_of_the_caller():
    with pytest.raises(LayoutError) as caught:
        with panel(PANEL_7IN):
            where = line()
            screen(1)

    (problem,) = caught.value.problems
    assert problem.startswith(f"screen() at {after(where)} was never opened.")
