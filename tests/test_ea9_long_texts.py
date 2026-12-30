"""Check that a text that does not fit gets a warning, and that one that C-more shows whole gets none.

The sizes are from pictures of C-more 9.03 and of EA1-PGM 4.51, in steps of one pixel.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import replace
from functools import partial
from typing import Any

import pytest

from pycmore.ea9 import objects
from pycmore.ea9._draw import Canvas, Face, Lines, draw_control
from pycmore.ea9._fonts import Font
from pycmore.ea9._object import Caption, Label
from pycmore.ea9._panels import PANEL_4IN, PANEL_7IN, PANEL_EA3_4IN, PanelSize
from pycmore.ea9._rect import Rect
from pycmore.ea9.build import (
    PLANT_LIGHT,
    Panel,
    Screen,
    Style,
    Theme,
    alarm_list,
    button,
    clock,
    gauge,
    group,
    lamp,
    language_button,
    numeric_display,
    pages,
    recipe_button,
    screen_button,
    screen_list,
    selector,
    stack,
    switch,
    system_button,
    text,
    text_display,
    text_lookup,
    thumbwheel,
    up_down,
    when,
)
from pycmore.ea9.kinds import SelectorStyle
from pycmore.ea9.kinds.buttons import SwitchStyle
from pycmore.ea9.kinds.screen_buttons import ScreenListType
from pycmore.ea9.kinds.texts import StaticText
from pycmore.ea9.kinds.up_downs import ThumbwheelStyle, UpDownStyle
from pycmore.ea9.svg import to_svg
from pycmore.tags import Tag, TagDataType
from tests.ea9_reports import CUT, cut_texts, report, report_each

BOLD = Font("Arial", 11, bold=True)
SIMPLE, RAISED, DOUBLE = 16, 25, 18
WITH_ENTER = {"object_style": ThumbwheelStyle.ENTER}


def flaws_of(fill: Callable[[], object], size: PanelSize = PANEL_7IN) -> str:
    """Return the warnings about the texts of the objects that *fill* adds. Check that the preview agrees."""
    screens: list[Any] = []

    def make() -> None:
        with Panel(size) as hmi, Screen(1, "Test", title_bar=False):
            fill()
        screens.extend(hmi.screens)

    errors, found = report(make)
    assert errors == ()
    return " ".join(cut_texts(screens, size, found).values())


@pytest.mark.parametrize(
    ("words", "font", "cm5", "ea1"),
    [
        ("Unconfirmed", BOLD, 80, 91),
        ("Overview", Font("Arial", 16, bold=True), 89, 94),
        ("Overview", Font("Arial", 10), 50, 50),
        ("Overview", Font("Arial", 8), 37, 48),
        ("Overview", Font("Arial", 14), 71, 78),
        ("Overview", Font("Arial", 22, bold=True), 124, 130),
        ("Overview", Font("Arial", 12, italic=True), 63, None),
        ("Overview", Font("Verdana", 11), 61, None),
        ("Overview", Font("Times New Roman", 12), 62, None),
        ("Overview", Font("Courier New", 10), 62, None),
        ("Motor room", BOLD, 72, 82),
        ("To a T", BOLD, 37, 45),
        # C-more moves the letters of "To" closer together, so the estimate is 2 pixels too large.
        ("Total Water Volume", BOLD, 119, 137),
    ],
)
def test_a_text_that_c_more_showed_on_one_line_stays_on_one_line(
    words: str, font: Font, cm5: int, ea1: int | None
) -> None:
    line = Lines((words,), font)
    for least, micro in ((cm5, False), (ea1, True)):
        if least is None:
            continue
        for room in (least, least + 1, least + 50):
            assert line.wrapped(room, micro=micro) == (line, None)
        # The estimate can be too small too, so a text can be a little too long without a warning.
        lines, broken = line.wrapped(int(least * 0.75), micro=micro)
        assert len(lines.lines) == 2
        assert (broken is None) == (" " in words)


@pytest.mark.parametrize(
    ("words", "room", "expected", "broken"),
    [
        # How C-more 9.03 broke these texts in Arial 11 bold.
        ("Unconfirmed alarms", 96, ["Unconfirmed", "alarms"], None),
        ("Semi-automatic", 110, ["Semi-automatic"], None),
        ("Pump 1 (reserve)", 84, ["Pump 1", "(reserve)"], None),
        ("Set-point 1.5 bar", 70, ["Set-point", "1.5 bar"], None),
        ("Auto/Manual", 56, ["Auto/Ma", "nual"], "Auto/Manual"),
        ("One two\nthree", 200, ["One two", "three"], None),
        # Spaces at the end of a line never start another line. Those at the start can.
        ("Level: ", 40, ["Level: "], None),
        ("Level:   ", 42, ["Level:   "], None),
        ("   Level:", 42, ["  ", "Level:"], None),
        (" " * 12 + "Level:", 46, [" " * 11, "Level:"], None),
        ("Go  on", 70, ["Go  on"], None),
        # C-more 9.03 broke "Motor schutz" with a no-break space in the middle of the second word.
        ("Set\xa0point", 40, ["Set\xa0po", "int"], "Set\xa0point"),
    ],
)
def test_a_text_breaks_where_c_more_broke_it(
    words: str, room: int, expected: list[str], broken: str | None
) -> None:
    lines, word = Lines(tuple(words.split("\n")), BOLD).wrapped(room, micro=False)

    assert ([*lines.lines], word) == (expected, broken)


@pytest.mark.parametrize("words", ["", " ", "  " * 40, " Go", "W", "泵站主泵运行状态"])
@pytest.mark.parametrize("room", [-5, 0, 1, 30])
def test_every_text_can_be_broken(words: str, room: int) -> None:
    lines, word = Lines((words,), BOLD).wrapped(room, micro=False)

    assert "".join(lines.lines).replace(" ", "") == words.replace(" ", "")
    # C-more 9.03 breaks an East Asian text after any character, so there is no warning about it.
    assert word is None or word == "Go"


@pytest.mark.parametrize(
    ("count", "font", "cm5", "ea1"),
    [
        # The least height of the room in which the pictures show each line. A descent can be cut.
        (1, BOLD, 12, 14),
        (2, BOLD, 27, 36),
        (3, BOLD, 42, 54),
        (2, Font("Arial", 10), 25, 32),
        (1, Font("Arial", 22, bold=True), None, 27),
    ],
)
def test_a_text_needs_the_height_that_the_programs_showed(
    count: int, font: Font, cm5: int | None, ea1: int
) -> None:
    lines = Lines(("Hz",) * count, font)
    assert cm5 is None or lines.text_height(micro=False) == cm5
    assert lines.text_height(micro=True) == ea1


@pytest.mark.parametrize(
    ("words", "frame", "micro", "cut", "whole"),
    [
        # Each width at which the program left out a letter or a word, and the next one, which was enough.
        ("Unconfirmed", SIMPLE, False, 76, 80),
        ("Unconfirmed", RAISED, False, 92, 96),
        ("Unconfirmed", DOUBLE, False, 84, 88),
        ("Motor room", SIMPLE, False, 66, 74),
        ("Unconfirmed", SIMPLE, True, 85, 94),
        ("Unconfirmed", RAISED, True, 88, 96),
        ("Unconfirmed", DOUBLE, True, 90, 100),
        ("Motor room", SIMPLE, True, 73, 85),
    ],
)
def test_a_label_does_not_break(words: str, frame: int, micro: bool, cut: int, whole: int) -> None:
    def flaw(width: int) -> str | None:
        label = Label(True, words, font=BOLD)
        face = Face(Lines(("1",), BOLD), Caption())
        canvas = Canvas(micro=micro)
        draw_control(canvas, Rect(0, 0, width, 100), frame, label, face)
        return next(iter(canvas.flaws), None)

    assert flaw(whole) is None
    assert "leaves out a part of its label" in (flaw(cut) or "")


@pytest.mark.parametrize(
    ("frame", "count", "cut", "whole"),
    [
        # Heights at which C-more 9.03 cut off the last line of a label in Arial 11, and at which it did not.
        ("simple", 2, 26, 32),
        ("raised", 2, 42, 46),
        ("double", 2, 34, 38),
        ("default", 2, 34, 38),
        ("classic", 2, 34, 40),
        ("raised", 1, 26, 31),
    ],
)
def test_a_label_needs_the_height_that_c_more_showed(
    frame: str, count: int, cut: int, whole: int
) -> None:
    def flaws(height: int) -> str:
        words = "\n".join(["Hy"] * count)
        look = {"frame": frame, "label.font": Font("Arial", 11)}
        return flaws_of(
            lambda: lamp(words, tag="Bit", on=" ", off=" ", width=60, height=height, settings=look)
        )

    assert flaws(whole) == ""
    warned = flaws(cut)
    advice = "give the label fewer lines" if count > 1 else "use a smaller font for it"
    assert "C-more leaves out a part of its label" in warned and advice in warned
    assert flaws(int(re.findall(r"at least (\d+) pixels high", warned)[0])) == ""


PARTS = {
    "button": lambda words, **size: button(words, tag="Bit", **size),
    "lamp": lambda words, **size: lamp(words, tag="Bit", on="1", off="0", **size),
    "text": text,
}


@pytest.mark.parametrize("add", PARTS.values(), ids=PARTS)
@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_EA3_4IN], ids=["7", "Micro"])
@pytest.mark.parametrize(
    "words",
    [
        "Supply temperature, °C",
        "Flow of raw water, m³/h",
        "Überlastschutzschalter",
        "Druckpumpe Nord 12\nDruckpumpe Süd 123",
        "Łódź\nжелезо",
        "Unconfirmed alarms",
    ],
)
def test_a_text_gets_a_warning_if_a_part_of_it_gets_one(
    words: str, size: PanelSize, add: Any
) -> None:
    """Leave out characters. The mark and the warning have the same source, so they cannot show this fault."""
    height = 100

    def fill(part: str, width: int) -> None:
        with Panel(size), Screen(1, "Test", title_bar=False):
            add(part, width=width, height=height)

    def warned(part: str, width: int) -> bool:
        errors, found = report(lambda: fill(part, width))
        assert errors == ()
        return any(CUT.search(text) for text in found)

    found = set()
    # The longest word needs 220 pixels on the button.
    for width in range(24, 264, 24):
        whole = warned(words, width)
        # The preview must agree. The marks do not depend on which part of the text is left out.
        assert bool(flaws_of(lambda: add(words, width=width, height=height), size)) == whole  # noqa: B023
        found.add(whole)
        # Each part leaves out one character. A part of two words without the space can be one long word.
        parts = [
            words[:n] + words[n + 1 :]
            for n, char in enumerate(words)
            if char.isalnum() or char == "°"
        ]
        # Each of these leaves out all characters that are not in ASCII, or a line.
        parts += [re.sub(r"[^\n -~]", "", words), *words.split("\n")]
        for part in parts if not whole else ():
            assert not warned(part, width), (part, width)
    assert found == {True, False}


@pytest.mark.parametrize("words", ["Supply temperature, °C", "Flow of raw water, m³/h"])
def test_a_degree_sign_does_not_hide_a_cut(words: str) -> None:
    number = Tag("Number", TagDataType.SIGNED_INT_16)
    for add in (partial(lamp, tag="Bit"), partial(numeric_display, tag=number)):
        assert "leaves out a part of its label" in flaws_of(partial(add, words), PANEL_4IN)


@pytest.mark.parametrize(
    ("word", "small", "large"),
    [
        # The least width at which C-more 9.03 did not break the word, in Arial 11 and in Arial 16 bold.
        ("Überlastschutz", 86, 143),
        ("Süßöläpfel", 62, 102),
        ("25,5°C±0,3°C", 80, 122),
        ("12m³/h²·µm", 67, 106),
        ("Łódź–Žižkov", 73, 120),
        ("≤40€≥20Ω", 60, 94),
        ("Protection", 58, 99),
    ],
)
def test_a_word_with_other_characters_needs_the_width_that_c_more_showed(
    word: str, small: int, large: int
) -> None:
    for font, whole in ((Font("Arial", 11), small), (Font("Arial", 16, bold=True), large)):
        look = {"frame": "simple", "on.font": font, "off.font": font}

        def warned(width: int, look: Any = look) -> bool:
            return bool(
                flaws_of(lambda: button(word, tag="Bit", width=width, height=60, settings=look))
            )

        assert not warned(whole)
        assert warned(whole - 1)


def test_only_a_character_of_unknown_width_gets_a_wide_tolerance() -> None:
    def least(line: str, font: Font = BOLD) -> float:
        return Lines((line,), font).text_width(line, micro=False)[1]

    # The table has no width for a Hebrew letter. Only its own part is a guess.
    known, _ = Lines(("Motor room",), BOLD).width("Motor room")
    assert least("Motor room" + "ש") == int(known + 0.6 * 13 / 1.25 + 0.5)
    assert Lines(("Łódź °C",), BOLD).width("Łódź °C")[1] == 0
    # An accent does not make a letter wider, also as a character of its own.
    assert least("e\u0301") == least("é") == least("ě") == least("e")


@pytest.mark.parametrize(
    ("add", "advice"),
    [
        (
            partial(numeric_display, "L", tag="X", width=60),
            "pass a smaller digits= or a smaller font",
        ),
        (partial(clock, "C", width=40), "use a smaller font"),
        (partial(alarm_list, width=60, height=300), "use a smaller font"),
        (
            partial(thumbwheel, "S", tag="X", width=300, height=94, settings=WITH_ENTER),
            "set object_style to 'popup', which has no Enter and Cancel here",
        ),
        (
            partial(button, "Unconfirmed", tag="Bit", width=60),
            "use a shorter word or a smaller font",
        ),
        (partial(lamp, "Motor room", tag="Bit", width=60), "break the label into lines"),
        (partial(lamp, "Unconfirmed", tag="Bit", width=60), "use a shorter text or a smaller font"),
        (partial(lamp, "A\nB", tag="Bit", height=24), "give the label fewer lines"),
        (partial(lamp, "A", tag="Bit", height=8), "use a smaller font for it"),
    ],
)
def test_the_advice_is_something_that_the_user_can_do(add: Any, advice: str) -> None:
    assert re.search(rf"Make it [^.]*, or {re.escape(advice)}\.", flaws_of(add))


ADDS = {
    "button": lambda words, **more: button(words, tag="Bit", **more),
    "lamp": lambda words, **more: lamp("L", tag="Bit", on=words, off=words, **more),
    "lamp on": lambda words, **more: lamp("L", tag="Bit", on=words, off="1", **more),
    "button with a lamp": lambda words, **more: button(words, tag="Bit", lamp="Run", **more),
    "screen_button": lambda words, **more: screen_button(words, to=1, **more),
    "language_button": lambda words, **more: language_button(words, language=2, **more),
    "system_button": lambda words, **more: system_button(words, action="screen_off", **more),
    "recipe_button": lambda words, **more: recipe_button(words, values={"Speed": 1}, **more),
    "text": lambda words, **more: text(words, **more),
}

NOT_ON_MICRO = ("button with a lamp", "language_button", "recipe_button", "system_button")


@pytest.mark.parametrize("add", ADDS.values(), ids=ADDS)
@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_EA3_4IN], ids=["7 inch", "Micro"])
def test_the_warning_names_a_size_that_helps(add: Any, size: PanelSize) -> None:
    if size.micro and add in [ADDS[name] for name in NOT_ON_MICRO]:
        pytest.skip("pycmore cannot write this button for C-more Micro.")
    warned = flaws_of(lambda: add("Unconfirmed", width=60, height=100), size)
    assert "C-more breaks the word 'Unconfirmed', which needs " in warned
    wide = int(re.findall(r"at least (\d+) pixels wide", warned)[0])
    assert flaws_of(lambda: add("Unconfirmed", width=wide, height=100), size) == ""

    words = "one two three four five six seven eight"
    warned = flaws_of(lambda: add(words, width=90, height=40), size)
    assert f"C-more cuts off the text {words!r}, which needs " in warned
    # The text of the other state can be too high as well.
    high = max(map(int, re.findall(r"at least (\d+) pixels high", warned)))
    assert flaws_of(lambda: add(words, width=90, height=high), size) == ""


def test_the_warning_about_a_label_names_a_size_that_helps() -> None:
    def warned(add: Any, words: str, width: int) -> str:
        return flaws_of(lambda: add(words, width=width))

    for add in (
        lambda words, **more: numeric_display(words, tag="Speed", digits=2, **more),
        lambda words, **more: gauge(words, tag="Speed", limits=(0, 100), **more),
        lambda words, **more: lamp(words, tag="Bit", on="1", off="0", **more),
    ):
        found = warned(add, "Raw water pump of the north station, 3", 200)
        assert found.count("C-more leaves out a part of its label") == 1
        least = int(re.findall(r"at least (\d+) pixels wide", found)[0])
        assert warned(add, "Raw water pump of the north station, 3", least) == ""
        assert warned(add, "Raw water pump\nof the north station, 3", 200) == ""


def test_a_label_and_a_text_of_both_states_are_named_once() -> None:
    warned = flaws_of(lambda: lamp("Unconfirmed", tag="Bit", on="RUNNING", off="STOPPED", width=66))

    assert warned.count("its label") == 1
    assert warned.count("'RUNNING'") == warned.count("'STOPPED'") == 1


LARGE = Font("Arial", 20, bold=True)
SMALL = {"on.font": LARGE, "off.font": Font("Arial", 9)}
ROW = partial(selector, "S", tag="Int", width=200)
LONG = ("Go", *("Unconfirmed alarms of the station",) * 8)
WORD = ("Go",) * 4 + ("Unconfirmed",) + ("Go",) * 4


@pytest.mark.parametrize(
    ("add", "settings", "start"),
    [
        (partial(button, "Unconfirmed", tag="Bit", width=100), SMALL, "While it is on, "),
        (partial(lamp, "L", tag="Bit", on="Unconfirmed", width=100), SMALL, "While it is on, "),
        (partial(ROW, states={1: "Unconfirmed", 2: "A"}), SMALL, "While button 1 is on, "),
        (partial(ROW, states={1: "A", 2: "Unconfirmed"}), SMALL, "While button 2 is on, "),
        (
            partial(selector, "S", width=300, tags={"A": "A", "B": "B", "C": "Unconfirmed"}),
            SMALL,
            "While button 3 is on, ",
        ),
        (
            partial(button, "A", tag="Bit"),
            {"label": LONG},
            "In language 2, ",
        ),
        (
            partial(screen_list, to=(1,), width=80, height=60),
            {"object_type": ScreenListType.POPUP, "content.text": LONG},
            "In language 2, ",
        ),
        (
            partial(up_down, "S", tag="Int", step=1, width=80),
            {"object_style": UpDownStyle.ONE_BUTTON, "content.text": WORD},
            "In language 5, ",
        ),
    ],
)
def test_the_warning_names_the_state_or_the_language_that_the_preview_does_not_show(
    add: Any, settings: Any, start: str
) -> None:
    screens: list[Any] = []

    def fill() -> None:
        with Panel(PANEL_7IN) as hmi, Screen(1, "Test", title_bar=False):
            add(settings=settings)
        screens.extend(hmi.screens)

    (flaw,) = cut_texts(screens, PANEL_7IN, report(fill).warnings).values()
    assert f" pixels. {start}C-more " in flaw
    # The object has the red mark, and its title says why. No text of the picture is wrong.
    rect, picture = screens[0].objects[-1].rect, to_svg(screens[0], PANEL_7IN)
    place = f'x="{rect.x + 0.5:g}" y="{rect.y + 0.5:g}" width="{rect.width - 1}"'
    assert [place in line for line in picture.splitlines() if "#ff0000" in line] == [True]
    assert f"{start}C-more " in picture


def test_the_state_that_the_preview_shows_has_the_mark_at_the_text() -> None:
    with Panel(PANEL_7IN) as hmi, Screen(1, "Test", title_bar=False):
        lamp("L", tag="Bit", on="1", off="Unconfirmed", width=60)
    off, on = (to_svg(hmi.screens[0], PANEL_7IN, state=state) for state in ("off", "on"))
    assert "While it is off, C-more breaks the word" in on and "C-more breaks" not in off
    assert off.count("#ff0000") == on.count("#ff0000") == 1


def test_a_cut_text_of_each_object_of_a_stack_has_a_mark() -> None:
    """The preview draws only the last object of a stack."""

    def fill() -> None:
        with Panel(PANEL_7IN) as hmi, Screen(1, "Test", title_bar=False):
            with stack(width=100):
                for word, value in (("Unconfirmed", 1), ("Run", 2), ("Maintenance", 3)):
                    shown = when("State", "==", value)
                    lamp(f"P{value}", tag="Bit", on=word, off="-", visible=shown)
        screens.extend(hmi.screens)

    screens: list[Any] = []
    found = cut_texts(screens, PANEL_7IN, report_each(fill).warnings).values()
    assert [re.findall("breaks the word '([A-Za-z]+)'", text) for text in found] == [
        ["Maintenance"],
        ["Unconfirmed"],
    ]
    picture = to_svg(screens[0], PANEL_7IN)
    assert picture.count("#ff0000") == 2 and "Unconfirmed" in picture


def test_a_placeholder_of_the_editor_is_not_a_text_of_the_user() -> None:
    # The editor puts "STATIC TEXT" in each language that the user did not write.
    shown = {"content.text": ("Go", *("STATIC TEXT",) * 8)}
    obj = StaticText("T", Rect(0, 0, 30, 20), frame=0, content=Caption(text=shown["content.text"]))
    assert "#ff0000" not in to_svg(objects.Screen(1, "Test", (obj,)), PANEL_7IN)


@pytest.mark.parametrize("word", ["VOLUME", "SWITCH", "RECIPE"])
def test_a_placeholder_of_another_type_is_a_text_of_the_user(word: str) -> None:
    settings = {"label": ("TON", word, *["TON"] * 7)}
    add = partial(
        button, "GO", tag="A", settings=settings, style=Style(label_font=Font("Arial", 14))
    )

    def warned(width: int) -> str:
        return flaws_of(lambda: add(width=width, height=100))

    assert "In language 2, C-more leaves out a part of its label" in warned(60)
    assert warned(200) == ""


def test_a_button_without_any_room_still_gets_a_warning() -> None:
    label = "S\nT\nU\nV"
    add = partial(selector, label, tag="Int", states={1: "Hand", 2: "Off"})
    warned = flaws_of(lambda: add(width=200, height=70))
    assert "'Hand'" in warned and "'Off'" in warned
    assert "its label" not in warned
    assert "no room for one line" in flaws_of(
        lambda: screen_list(to=(1, 2, 3), width=200, height=2)
    )


@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_4IN, PANEL_EA3_4IN], ids=["7", "4", "Micro"])
def test_the_marks_and_the_warnings_of_titles_and_groups_agree(size: PanelSize) -> None:
    titles = ["Pumps", "Raw water pumping station north", "Unconfirmed" * 4, "A\nB\nC\nD"]
    titles.append("Raw water pumping station north, all alarms and trends of both lines")
    cut = whole = 0
    for theme in (PLANT_LIGHT, replace(PLANT_LIGHT, frame="raised", button_font=LARGE)):
        for title in titles:
            screens: list[Any] = []

            def fill(title: str = title, theme: Theme = theme, screens: Any = screens) -> None:
                with Panel(size, theme) as hmi:
                    for n, width in enumerate((80, 130, 200)):
                        with Screen(n + 1, title, back=9, next=9):
                            with group(title, width=width, padding=0):
                                text("A", width=20)
                    for part in pages(title, [1, 2], per_screen=1, start=10):
                        text(str(part[0]))
                screens.extend(hmi.screens)

            errors, found = report_each(fill)
            if size.micro and errors:
                # A C-more Micro does not have some titles.
                continue
            assert errors == ()
            marked = len(cut_texts(screens, size, found))
            cut, whole = cut + marked, whole + (marked == 0)
    assert cut and whole


def test_a_long_text_that_c_more_breaks_at_a_space_gets_no_warning() -> None:
    # The report that led to the check had "Unconfirmed alarms" on a button of 160 x 80 pixels.
    assert flaws_of(lambda: button("Unconfirmed alarms", tag="Bit")) == ""
    assert flaws_of(lambda: button("Start pump 1 now", tag="Bit", width=100)) == ""


def fits(add: Callable[..., object], width: int, height: int, **settings: Any) -> bool:
    """Return whether an object of *width* x *height* gets no warning about a text."""
    options = {"width": width, "height": height, "settings": settings}
    return flaws_of(lambda: add(**options)) == ""


@pytest.mark.parametrize(
    ("frame", "sides", "high", "wide"),
    [
        ("raised", 16, 19, 53),
        ("default", 8, 19, 53),
        ("double", 8, 25, 59),
        ("aqua", 8, 27, 61),
        ("classic", 8, 27, 61),
    ],
)
def test_the_groove_around_a_static_text_takes_room(
    frame: str, sides: int, high: int, wide: int
) -> None:
    # The least room inside the sides of the frame in which C-more 9.03 showed "C8" and "Overview" whole.
    def tall(room: int) -> bool:
        font = Font("Arial", 14)
        return fits(partial(text, "C8", font=font), 80, room + sides, frame=frame)

    def long(room: int) -> bool:
        font = Font("Arial", 10)
        return fits(partial(text, "Overview", font=font), room + sides, 80, frame=frame)

    assert tall(high) and not tall(high - 1)
    assert long(wide) and not long(wide - 1)


@pytest.mark.parametrize(("frame", "sides"), [("simple", 2), ("default", 6), ("double", 8)])
def test_the_groove_on_a_c_more_micro_takes_room(frame: str, sides: int) -> None:
    def flaws(room: int) -> str:
        look = {"frame": frame, "content.font": Font("Arial", 10)}
        return flaws_of(
            lambda: text("Overview", width=room + sides, height=42, settings=look), PANEL_EA3_4IN
        )

    # EA1-PGM left out the last letter at 52, and showed the text whole at 54.
    assert flaws(54) == "" and "breaks the word 'Overview'" in flaws(52)


FONTS = {"on.font": BOLD, "off.font": BOLD}
CELLS = partial(selector, "S", tag="Int", states={1: "Unconfirmed", 2: "Off", 4: "On"})
BESIDE = partial(switch, "S", tag="Bit", on="STOP", off="STOP")


@pytest.mark.parametrize(
    ("add", "settings", "height", "cut", "whole"),
    [
        # Each width at which C-more 9.03 broke a word, and the next one, which was enough.
        (CELLS, {"look": SelectorStyle.ROW}, 100, 230, 242),
        (CELLS, {"look": SelectorStyle.ROW, "frame": "raised"}, 100, 308, 316),
        (CELLS, {"look": SelectorStyle.COLUMN}, 200, 76, 83),
        (BESIDE, {"look": SwitchStyle.SLIDE_ACROSS}, 144, 160, 195),
        (BESIDE, {"look": SwitchStyle.SLIDE_ACROSS, "frame": "raised"}, 144, 190, 222),
    ],
)
def test_the_texts_of_a_selector_and_a_switch_need_the_width_that_c_more_showed(
    add: Any, settings: Any, height: int, cut: int, whole: int
) -> None:
    assert fits(add, whole, height, **FONTS, **settings)
    assert not fits(add, cut, height, **FONTS, **settings)


def test_only_a_sideways_switch_breaks_a_text_at_a_space() -> None:
    def shown(style: SwitchStyle, width: int, height: int) -> bool:
        add = partial(switch, "S", tag="Bit", on="Hand mode", off="Hand mode")
        return fits(add, width, height, look=style, **FONTS)

    # C-more 9.03 showed "Hand" above "mode" here. It cut off both ends beside the upright switch.
    assert shown(SwitchStyle.SLIDE_ACROSS, 240, 88)
    assert not shown(SwitchStyle.LEVER_UP, 60, 144)
    # It drew the two texts of a rotary switch over each other.
    assert shown(SwitchStyle.ROTARY, 170, 88) and not shown(SwitchStyle.ROTARY, 130, 88)


def test_a_round_button_has_the_square_in_its_circle_for_the_text() -> None:
    def shown(words: str, cell: int) -> bool:
        add = partial(selector, "S", tag="Int", states={1: words, 2: "Off"})
        look = {"look": SelectorStyle.ROUND_ROW, "frame": "simple"}
        return fits(add, 2 * cell + 2, cell + 22, **FONTS, **look)

    assert shown("Unconfirmed", 120) and not shown("Unconfirmed", 114)
    assert shown("Hz\nHz\nHz\nHz", 87) and not shown("Hz\nHz\nHz\nHz", 84)


def test_a_pop_up_list_and_an_up_down_with_one_button_break_a_word() -> None:
    words = {"content.text": "Unconfirmed", "content.font": BOLD}
    popup = {"object_type": ScreenListType.POPUP}
    single = {"object_style": UpDownStyle.ONE_BUTTON}
    # Both sides of the frame. The up_down has a label, so C-more draws the thick frame two times.
    for add, look, sides in (
        (partial(screen_list, to=(1,)), popup, {"simple": 2, "raised": 16, "aqua": 8}),
        (partial(up_down, "S", tag="Int", step=1), single, {"simple": 2, "raised": 34}),
    ):
        for frame, both in sides.items():
            assert fits(add, 80 + both, 100, frame=frame, **words, **look)
            assert not fits(add, 74 + both, 100, frame=frame, **words, **look)


def test_the_title_bar_warns_about_its_buttons_and_the_lines_of_the_title() -> None:
    def warned(title: str, theme: Theme) -> str:
        def fill() -> None:
            with Panel(PANEL_4IN, theme) as hmi, Screen(2, title, back=1, next=3):
                pass
            shown.append(to_svg(hmi.screens[0], PANEL_4IN))

        shown: list[str] = []
        flaws = " ".join(report(fill).warnings)
        assert ("#ff0000" in shown[0]) == ("C-more " in flaws)
        return flaws

    assert warned("One\nTwo", PLANT_LIGHT) == ""
    found = warned("A\nB\nC\nD", PLANT_LIGHT)
    assert "C-more cuts off the text 'A B C D'" in found and "Make it" not in found
    large = replace(PLANT_LIGHT, frame="raised", button_font=Font("Arial", 18, bold=True))
    found = warned("One", large)
    assert "the back= button" in found and "C-more breaks the word 'Back'" in found
    # `Screen` has no argument for the size or the word of this button.
    assert "Use a theme with a smaller button_font." in found and "Make it" not in found


def test_no_message_says_that_an_example_does_not_fit() -> None:
    # C-more shows the names of the screens, a message or a text from the PLC there.
    assert fits(partial(screen_list, to=(1, 2, 3)), 70, 60)
    assert fits(partial(text_lookup, "M", tag="Int"), 40, 60)
    assert fits(partial(text_display, "T", tag="Words"), 30, 60)


@pytest.mark.parametrize(
    "add",
    [
        partial(text_lookup, "Step", tag="Int"),
        partial(text_display, "Step", tag="Words"),
        partial(screen_list, to=(1, 2, 3)),
    ],
)
def test_an_example_without_room_for_one_line_gets_a_warning(add: Any) -> None:
    warned = flaws_of(lambda: add(width=100, height=8 if "to" in add.keywords else 20))
    assert "C-more has no room for one line of its text." in warned
