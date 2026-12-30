"""Test the title bar: its title, Back and Next, the objects of `title_bar`, and `pages`."""

from __future__ import annotations

import inspect
from collections.abc import Callable
from dataclasses import replace
from itertools import combinations
from textwrap import dedent
from typing import Any

import pytest

from pycmore.ea9 import objects, project
from pycmore.ea9._rect import Rect
from pycmore.ea9.build import (
    CLASSIC,
    MATERIAL_DARK,
    MATERIAL_LIGHT,
    PANEL_4IN,
    PANEL_7IN,
    PANEL_EA3_4IN,
    PLANT_DARK,
    PLANT_LIGHT,
    LayoutError,
    Panel,
    PanelSize,
    Screen,
    box,
    button,
    clock,
    column,
    grid,
    lamp,
    pages,
    row,
    screen_button,
    spacer,
    text,
    title_bar,
)
from pycmore.ea9.objects import ChangeScreen, StaticText
from pycmore.ea9.svg import to_svg

from .ea9_reports import Report, cut_texts, report

PORTRAIT = PanelSize(272, 480, small=True)
PANELS = [PANEL_4IN, PANEL_7IN, PORTRAIT, PANEL_EA3_4IN]
IDS = ["4 inch", "7 inch", "portrait", "micro"]
PUMPS = [f"Pump{n}" for n in range(1, 11)]
LONG = "Raw water pumps of building 2, north side"


def tile(pump: str) -> None:
    with column():
        lamp(pump, tag=f"{pump}_Run")
        button("Start", tag=f"{pump}_Start", role="start")


def here(lines: int = 0) -> str:
    """Return ``file:line`` of the caller, moved down by *lines*."""
    frame = inspect.currentframe()
    assert frame is not None and frame.f_back is not None
    return f"{__file__}:{frame.f_back.f_lineno + lines}"


def bar_of(
    size: PanelSize = PANEL_4IN,
    title: str = "Pumps",
    fill: Any = None,
    theme=PLANT_LIGHT,
    **options,
) -> dict[str, Any]:
    """Return the objects of a screen by name. *fill* adds objects to the title bar."""
    with Panel(size, theme) as hmi, Screen(11, title, **options):
        if fill:
            with title_bar():
                fill()
    assert not hmi.warnings, hmi.warnings
    return {str(o.name): o for o in list[Any](hmi.screens[0].objects)}


def spans(objects: dict[str, Any]) -> dict[str, tuple[int, int]]:
    """Return where each object that is not the background starts and ends from left to right."""
    own = ("ST_Page", "ST_TitleBar")
    return {n: (o.rect.x, o.rect.right) for n, o in objects.items() if not n.startswith(own)}


def problems_of(fill: Callable[[], Any], size: PanelSize = PANEL_4IN) -> tuple[str, ...]:
    with pytest.raises(LayoutError) as caught, Panel(size):
        fill()
    return caught.value.problems


# Back and Next.


@pytest.mark.parametrize(
    ("size", "places"),
    [
        (PANEL_4IN, ((8, 344), (348, 412), (416, 480))),
        (PANEL_EA3_4IN, ((8, 344), (348, 412), (416, 480))),
        (PANEL_7IN, ((16, 616), (620, 708), (712, 800))),
        (PORTRAIT, ((8, 136), (140, 204), (208, 272))),
    ],
)
def test_back_and_next_stand_at_the_right_end(size: PanelSize, places: Any) -> None:
    objects = bar_of(size, back=10, next=12)

    assert spans(objects) == dict(zip(("ST_Title", "SB_Back", "SB_Next"), places, strict=True))
    assert (objects["SB_Back"].screen, objects["SB_Next"].screen) == (10, 12)
    assert {o.rect.height for name, o in objects.items() if name != "ST_Page"} == {60}


@pytest.mark.parametrize("size", PANELS, ids=IDS)
def test_no_button_moves_if_another_one_is_missing(size: PanelSize) -> None:
    both = spans(bar_of(size, back=10, next=12))
    with Panel(size) as hmi:
        with Screen(11, "Pumps", back=10):
            pass
        with Screen(12, "Pumps", next=10):
            pass
    back, after = (spans({str(o.name): o for o in each.objects}) for each in hmi.screens)

    assert back == {name: both[name] for name in ("ST_Title", "SB_Back")}
    assert after["SB_Next"] == both["SB_Next"]
    assert "SB_Back" not in after


@pytest.mark.parametrize("size", PANELS, ids=IDS)
def test_back_stands_at_the_edge_if_no_screen_has_next(size: PanelSize) -> None:
    after = spans(bar_of(size, next=12))
    with Panel(size) as hmi:
        for number in (11, 12):
            with Screen(number, "Pumps", back=10):
                lamp("Run", tag="Run")
        with Screen(10, "Menu"), row():
            screen_button("Pumps", to=11)
    for each in hmi.screens[:2]:
        found = spans({str(o.name): o for o in each.objects})
        assert found["SB_Back"] == after["SB_Next"]
        assert found["ST_Title"][1] + 4 == found["SB_Back"][0]
    assert [each.number for each in hmi.screens] == [11, 12, 10]
    assert list(hmi.tags) == [] and not hmi.warnings


def test_a_screen_keeps_its_problems_and_warnings_when_back_moves() -> None:
    def fill(back: Any = 10) -> None:
        with Panel(PANEL_4IN), Screen(11, "Pumps", back=back):
            text("Unconfirmed alarms", width=40, height=60)

    errors, warned = report(fill)
    assert errors == () and len(warned) == 1  # Not two times.
    errors, warned = report(lambda: fill("Nowhere"))
    assert len(errors) == 1 and "Nowhere" in errors[0]


@pytest.mark.parametrize("size", PANELS, ids=IDS)
def test_without_buttons_the_title_has_the_whole_width(size: PanelSize) -> None:
    start = 8 if size.small else 16
    assert spans(bar_of(size)) == {"ST_Title": (start, size.width)}
    assert spans(bar_of(size, title="" if not size.micro else "A", back=None, next=None)) == (
        {"ST_Title": (start, size.width)} if size.micro else {}
    )


@pytest.mark.parametrize(
    "theme",
    [PLANT_LIGHT, PLANT_DARK, CLASSIC, MATERIAL_LIGHT, MATERIAL_DARK],
    ids=["light", "dark", "classic", "material", "material dark"],
)
@pytest.mark.parametrize("size", PANELS, ids=IDS)
def test_back_is_a_plain_screen_button(size: PanelSize, theme: Any) -> None:
    own = bar_of(size, back=10, theme=theme)["SB_Back"]

    def fill() -> None:
        screen_button("Back", to=10)

    assert bar_of(size, fill=fill, theme=theme)["SB_Back"] == own
    assert isinstance(own, ChangeScreen)


@pytest.mark.parametrize("argument", ["back", "next"])
def test_a_wrong_number_of_a_screen(argument: str) -> None:
    for value in ("10", 0, 1000, True, 1.5):
        options: Any = {argument: value}

        def fill(options: Any = options) -> None:
            with Screen(11, "Pumps", **options):
                pass

        (problem,) = problems_of(fill)
        assert (
            f"test_ea9_title_bar.py:{fill.__code__.co_firstlineno + 1}: {argument} is " in problem
        )


def test_a_screen_that_the_project_does_not_have() -> None:
    with Panel(PANEL_4IN) as hmi:
        with Screen(11, "Pumps", next=12):
            pass
    where = here(-2)
    (problem,) = project._screen_problems(hmi.screens, {})  # noqa: SLF001

    assert f"from the next= button at {where}: screen is 12. There is no screen" in problem


def test_back_and_next_need_the_title_bar() -> None:
    def fill() -> None:
        with Screen(11, "Pumps", back=10, title_bar=False):
            with title_bar():
                screen_button("Menu", to=1)

    bar, buttons = problems_of(fill)
    assert "title_bar() at " in bar and "Remove title_bar=False" in bar
    assert "back= and next= need the title bar. Remove title_bar=False." in buttons


# The title.


@pytest.mark.parametrize(
    ("size", "title", "lines"),
    [
        # How C-more 9.03 showed these titles between the left edge and Back. In those with a number, it cut
        # off the end, because the title needs that many lines.
        (PANEL_4IN, LONG, None),
        (PANEL_4IN, "Raw water pumping station north, pumps", None),
        (PANEL_4IN, "One\nTwo\nThree", None),
        (PANEL_4IN, "One\nTwo\nThree\nFour", 4),
        (PORTRAIT, "Pumps of building 2, north", None),
        (PORTRAIT, LONG, 4),
        (PANEL_7IN, "Raw water pumping station north, all alarms and trends", None),
        (PANEL_7IN, "One\nTwo\nThree", 3),
    ],
)
def test_a_title_can_have_as_many_lines_as_c_more_showed(
    size: PanelSize, title: str, lines: int | None
) -> None:
    def fill() -> None:
        with Panel(size) as hmi, Screen(11, title, back=10, next=12):
            pass
        kept.append(hmi.screens[0])

    kept: list[objects.Screen] = []
    errors, found = report(fill)

    assert errors == ()
    assert len(found) == len(cut_texts(kept, size, found)) == (lines is not None)
    for warned in found:
        assert warned.startswith(f"{__file__}:{fill.__code__.co_firstlineno + 1}: ")
        assert f"pixels of height for {lines} lines and has 60." in warned
        # `Screen` has no argument for a larger title.
        assert warned.endswith(" Use a shorter title, or a theme with a smaller title_font.")
    # Back and Next stay on the panel.
    shown, back, after = list[Any](kept[0].objects[2:])
    each = 68 if size.small else 92
    assert (shown.rect.right, back.rect.right, after.rect.right) == (
        size.width - 2 * each,
        size.width - each,
        size.width,
    )


@pytest.mark.parametrize(
    "fill",
    [
        lambda: text("Line 3"),
        spacer,
        lambda: text("Line 3", grow=3),
        lambda: (spacer(), text("Line 3")),
    ],
    ids=["text", "spacer", "grow", "both"],
)
def test_the_title_gets_its_width_before_the_objects_that_grow(fill: Any) -> None:
    # `bar_of` accepts no warning, also none about the text.
    objects = bar_of(PANEL_4IN, "Raw water pumps north", fill, back=1)

    assert objects["ST_Title"].rect.width >= 199
    assert spans(objects)["SB_Back"] == (416, 480)


def test_a_title_that_is_too_long_takes_the_room_of_the_others() -> None:
    def fill() -> None:
        with Panel(PANEL_4IN) as hmi, Screen(11, LONG, back=10, next=12):
            with title_bar():
                text("Line 3")
        kept.append(hmi.screens[0])

    kept: list[objects.Screen] = []
    errors, (cut,) = report(fill)

    assert errors == ()
    # The text beside the title has almost no room left.
    assert 'text "Line 3"' in cut and "C-more breaks the word 'Line'" in cut
    title, words, back, after = list[Any](kept[0].objects[2:])
    assert title.rect.width > 300 and words.rect.right <= back.rect.x
    assert (back.rect.right, after.rect.right) == (412, 480)


def test_the_warning_and_the_preview_agree_about_a_long_title() -> None:
    def marked(count: int) -> tuple[bool, bool]:
        with Panel(PANEL_4IN) as hmi, Screen(11, "M" * count, back=10):
            pass
        return bool(hmi.warnings), "#ff0000" in to_svg(hmi.screens[0], PANEL_4IN)

    found: list[tuple[bool, bool]] = []
    report(lambda: found.extend(marked(count) for count in range(18, 35)))
    assert set(found) == {(False, False), (True, True)}


def test_the_title_and_the_rest_of_the_bar_are_reserved_names() -> None:
    for name, words in (("ST_Title", "the title"), ("ST_TitleBar", "the screen adds itself")):

        def fill(name: str = name) -> None:
            with Screen(11, "Pumps"):
                text("A", name=name)

        (problem,) = problems_of(fill)
        assert words in problem


def test_a_text_that_c_more_can_break_gets_no_warning() -> None:
    with Panel(PANEL_7IN) as hmi, Screen(11, "Pumps"):
        text("Unconfirmed alarms", width=120, height=60)
    assert hmi.warnings == ()


@pytest.mark.parametrize("size", PANELS, ids=IDS)
def test_no_other_object_gets_the_name_of_the_bar(size: PanelSize) -> None:
    with Panel(size) as hmi, Screen(11, "Pumps", back=10):
        text("TitleBar")
        lamp("A", tag="A", name="ST_TitleBar_2")
    objects = list[Any](hmi.screens[0].objects)
    names = [str(o.name) for o in objects]

    assert len(set(names)) == len(names)
    assert objects[names.index("ST_TitleBar")].rect.y == 0
    (own,) = (o for o in objects if isinstance(o, StaticText) and o.content.text == "TitleBar")
    assert own.name not in ("ST_TitleBar", "ST_TitleBar_2")


def test_a_number_of_the_screen_itself() -> None:
    def fill() -> None:
        with Panel(PANEL_4IN), Screen(11, "Pumps", back=11, next=11):
            screen_button("Pumps", to=11)

    errors, warned = report(fill)
    where = f"{__file__}:{fill.__code__.co_firstlineno + 1}: "
    assert errors == ()
    assert warned == tuple(
        f'{where}Screen 11 "Pumps": {argument}= is the screen itself. Pass another screen.'
        for argument in ("back", "next")
    )


# The objects of `title_bar`.


@pytest.mark.parametrize("size", [PANEL_4IN, PANEL_7IN, PANEL_EA3_4IN], ids=["4", "7", "micro"])
def test_own_objects_stand_between_the_title_and_back(size: PanelSize) -> None:
    def fill() -> None:
        screen_button("Menu", to=1)
        lamp("Fault", tag="Fault")

    width = 64 if size.small else 88
    found = spans(bar_of(size, fill=fill, back=10, next=12))

    assert list(found) == ["ST_Title", "SB_Menu", "IL_Fault", "SB_Back", "SB_Next"]
    starts = [size.width - n * width - (n - 1) * 4 for n in (4, 3, 2, 1)]
    assert [found[name] for name in list(found)[1:]] == [(x, x + width) for x in starts]


def test_without_back_and_next_own_buttons_have_the_right_end() -> None:
    assert spans(bar_of(fill=lambda: screen_button("Menu", to=1)))["SB_Menu"] == (416, 480)


def test_a_size_that_the_caller_gives_stays() -> None:
    def fill() -> None:
        screen_button("Main menu", to=1, width=120)

    assert spans(bar_of(fill=fill, back=10))["SB_Main_menu"] == (292, 412)


@pytest.mark.parametrize(("size", "width"), [(PANEL_4IN, 64), (PANEL_7IN, 88)], ids=["4", "7"])
def test_a_button_in_a_row_in_the_bar_has_the_size_for_the_bar(size: PanelSize, width: int) -> None:
    def fill() -> None:
        with row():
            screen_button("Menu", to=1)
            lamp("Fault", tag="Fault")

    objects = bar_of(size, fill=fill, back=10)
    assert {(objects[n].rect.width, objects[n].rect.height) for n in ("SB_Menu", "IL_Fault")} == {
        (width, 60)
    }


@pytest.mark.parametrize("size", [PANEL_4IN, PANEL_7IN], ids=["4 inch", "7 inch"])
def test_a_label_with_a_thick_frame_needs_more_than_the_bar(size: PanelSize) -> None:
    def fill(theme: Any, **options: Any) -> None:
        with Panel(size, theme), Screen(11, "Pumps", back=10):
            with title_bar():
                lamp("Fault", tag="Fault", **options)

    for theme, needs in ((CLASSIC, 92), (replace(PLANT_LIGHT, frame="default"), 76)):
        errors, (warned, *more) = report(lambda theme=theme: fill(theme))
        assert errors == ()
        assert f"needs {needs} pixels of height and the title bar at " in warned
        # On a 4 inch panel, this frame also takes the width of the text.
        assert ["breaks the word 'OFF'" in warning for warning in more] == (
            [True] if theme is CLASSIC and size.small else []
        )
        assert report(lambda theme=theme: fill(theme, settings={"frame": "simple"})) == ((), ())


@pytest.mark.parametrize("size", [PANEL_4IN, PANEL_7IN], ids=["4 inch", "7 inch"])
def test_a_button_with_a_label_keeps_the_size_that_it_needs(size: PanelSize) -> None:
    def fill() -> None:
        with Panel(size) as hmi, Screen(11, "Pumps"):
            with title_bar():
                label = {"label": "P1"}
                button("Start", tag="T", lamp="On", settings=label)
        kept.append(hmi.screens[0])

    kept: list[objects.Screen] = []
    errors, (warned,) = report(fill)
    assert errors == ()
    assert "needs 94 pixels of height and the title bar at " in warned
    (own,) = (o for o in list[Any](kept[0].objects) if o.name == "LB_T")
    assert (own.rect.width, own.rect.height) == (110, 94)


@pytest.mark.parametrize("on_top", [False, True])
@pytest.mark.parametrize("size", [PANEL_4IN, PANEL_EA3_4IN], ids=["cm5", "micro"])
@pytest.mark.parametrize("add", [lamp, box], ids=["lamp", "box"])
def test_a_position_in_the_bar_is_an_error(size: PanelSize, on_top: bool, add: Any) -> None:
    def fill() -> None:
        with Screen(11, "Pumps", back=10):
            with title_bar():
                options: Any = {} if add is box else {"tag": "T"}
                words = () if add is box else ("F",)
                add(*words, at=(200, 0, 60, 60), on_top=on_top, **options)

    (problem,) = problems_of(fill, size)
    assert problem.endswith(
        " has at=. The title bar places its objects from left to right. Remove at=."
    )


def test_the_objects_of_a_bar_that_is_not_there_are_checked() -> None:
    def fill() -> None:
        with Screen(11, "Pumps", title_bar=False):
            with title_bar():
                button("A", tag="T", role="no")

    found = problems_of(fill)
    assert len(found) == 2
    assert any("Remove title_bar=False" in line for line in found)
    assert any("role is 'no'" in line for line in found)


def test_several_blocks_and_objects_below_the_bar() -> None:
    with Panel(PANEL_4IN) as hmi, Screen(11, "Pumps"):
        with title_bar():
            screen_button("A", to=1)
        button("Start", tag="Start")
        with title_bar():
            screen_button("B", to=1)
    rects = {o.name: o.rect for o in list[Any](hmi.screens[0].objects)}

    assert (rects["SB_A"].x, rects["SB_B"].x) == (348, 416)
    assert rects["PB_Start"] == Rect(8, 68, 110, 60)


@pytest.mark.parametrize("size", [PANEL_4IN, PANEL_7IN], ids=["4 inch", "7 inch"])
def test_a_text_and_a_label_have_the_color_of_the_bar(size: PanelSize) -> None:
    def fill() -> None:
        text("Line 3", width=60)
        lamp("Fault", tag="Fault")
        clock("Time")

    objects = bar_of(size, title="A", fill=fill, theme=PLANT_LIGHT)

    back = PLANT_LIGHT.title.back
    assert objects["ST_Line_3"].content.back_color == back
    assert objects["IL_Fault"].label.back_color == back
    assert objects["CK_Time"].label.back_color == back
    assert objects["CK_Time"].rect.height == 60


@pytest.mark.parametrize("size", [PANEL_4IN, PANEL_EA3_4IN], ids=["cm5", "micro"])
def test_too_many_buttons(size: PanelSize) -> None:
    def fill() -> None:
        with Panel(size) as hmi, Screen(11, "Pumps", back=10, next=12):
            with title_bar():
                for n in range(6):
                    screen_button(f"S{n}", to=1)
        kept.append(hmi.screens[0])

    kept: list[objects.Screen] = []
    errors, (warned,) = report(fill)

    assert errors == ()
    assert warned.startswith(f"{__file__}:{fill.__code__.co_firstlineno + 1}: ")
    assert "the title bar needs " in warned and " pixels of width and has 480." in warned
    remove = int(warned.partition("Remove ")[2].partition(" ")[0])
    assert list[Any](kept[0].objects)[-1].rect.right == 480 + remove


def test_a_title_bar_in_a_row_is_an_error() -> None:
    def fill() -> None:
        with Screen(11, "Pumps"), row():
            with title_bar():
                pass

    (problem,) = problems_of(fill)
    assert "title_bar() at " in problem
    assert "must be called directly inside a Screen() block. It is inside row() at " in problem
    with pytest.raises(LayoutError, match="inside a Screen"):
        title_bar()


def test_a_block_that_is_not_opened() -> None:
    def fill() -> None:
        with Screen(11, "Pumps"):
            title_bar()

    (problem,) = problems_of(fill)
    assert problem.endswith('was never opened. Write "with title_bar():".')


# A C-more Micro.


def _micro_bars() -> list[tuple[Any, dict[str, Any]]]:
    def mixed() -> None:
        text("Line 3", width=60)
        lamp("Fault", tag="Fault", height=40)
        with column():
            text("A", width=30)
            text("B", width=30)

    def menu() -> None:
        screen_button("Menu", to=1)

    return [
        (fill, options)
        for fill in (None, menu, mixed)
        for options in ({}, {"back": 1}, {"next": 1}, {"back": 1, "next": 1})
    ]


@pytest.mark.parametrize(("fill", "options"), _micro_bars())
def test_the_pieces_of_a_micro_cover_the_bar_and_do_not_overlap(fill: Any, options: Any) -> None:
    rects = [o.rect for o in bar_of(PANEL_EA3_4IN, "A", fill, **options).values()]

    for a, b in combinations(rects, 2):
        assert a.right <= b.x or b.right <= a.x or a.bottom <= b.y or b.bottom <= a.y, (a, b)
    assert sum(rect.width * rect.height for rect in rects) == 480 * 60


# pages().


def with_pages(size: PanelSize, items: Any = PUMPS) -> tuple[objects.Screen, ...]:
    with Panel(size) as hmi:
        for part in pages("Pumps", items, per_screen=4, start=10, back=1, next=2):
            with title_bar():
                screen_button("Menu", to=1, width=60)
            with grid(4):
                for pump in part:
                    tile(pump)
    return hmi.screens


@pytest.mark.filterwarnings("ignore::pycmore.ea9.build.LayoutWarning")
@pytest.mark.parametrize("size", PANELS, ids=IDS)
@pytest.mark.parametrize("count", [10, 8, 4, 1, 0])
def test_pages_makes_the_same_screens_as_a_loop(size: PanelSize, count: int) -> None:
    pumps = PUMPS[:count]
    parts = [pumps[n : n + 4] for n in range(0, len(pumps), 4)]
    last = 9 + len(parts)
    with Panel(size) as hmi:
        for number, part in enumerate(parts, start=10):
            with Screen(
                number,
                f"Pumps {number - 9} of {len(parts)}" if len(parts) > 1 else "Pumps",
                back=number - 1 if number > 10 else 1,
                next=number + 1 if number < last else 2,
            ):
                with title_bar():
                    screen_button("Menu", to=1, width=60)
                with grid(4):
                    for pump in part:
                        tile(pump)

    assert with_pages(size, pumps) == hmi.screens
    assert len(hmi.screens) == len(parts)


def test_the_screens_of_ten_pumps() -> None:
    with Panel(PANEL_4IN) as hmi:
        for part in pages("Pumps", PUMPS, per_screen=4, start=10):
            with grid(4):
                for pump in part:
                    tile(pump)

    assert hmi.warnings == ()
    found = [
        (
            s.number,
            s.title,
            {str(o.name): o.screen for o in s.objects if isinstance(o, ChangeScreen)},
        )
        for s in hmi.screens
    ]
    assert found == [
        (10, "Pumps 1 of 3", {"SB_Next": 11}),
        (11, "Pumps 2 of 3", {"SB_Back": 10, "SB_Next": 12}),
        (12, "Pumps 3 of 3", {"SB_Back": 11}),
    ]


def test_a_generator_as_items() -> None:
    assert with_pages(PANEL_7IN, (pump for pump in PUMPS)) == with_pages(PANEL_7IN)


@pytest.mark.parametrize("leave", ["break", "return"])
def test_a_loop_that_ends_early(leave: str) -> None:
    def fill() -> None:
        for _ in pages("Pumps", PUMPS, per_screen=4, start=10):
            text("A")
            if leave == "break":
                break
            return

    (problem,) = problems_of(fill)
    assert problem == (
        f"pages() at {__file__}:{fill.__code__.co_firstlineno + 1}: the loop did not run to its end, "
        "so screens are missing. Do not leave it with break, return or an exception."
    )


def test_a_call_after_the_loop_does_not_hide_the_break() -> None:
    def fill() -> None:
        for _ in pages("Pumps", PUMPS, per_screen=4, start=10):
            break
        text("lost")

    loop, lost = problems_of(fill)
    assert "the loop did not run to its end" in loop
    assert "text() at " in lost and "must be called inside a Screen() block" in lost


def test_an_exception_that_the_caller_catches() -> None:
    def fill() -> None:
        try:
            for _ in pages("Pumps", PUMPS, per_screen=4, start=10):
                raise KeyError("mine")
        except KeyError:
            pass

    (problem,) = problems_of(fill)
    assert "Do not leave it with break, return or an exception." in problem


@pytest.mark.parametrize("title", ["", "  ", "Pumps"])
def test_the_titles(title: str) -> None:
    with Panel(PANEL_7IN) as hmi:
        for _ in pages(title, PUMPS[:5], per_screen=4, start=10):
            text("A")
        for _ in pages(title, PUMPS[:4], per_screen=4, start=20):
            text("A")
    titles = [f"{title} {n} of 2".strip() for n in (1, 2)]
    assert [page.title for page in hmi.screens] == [*titles, title.strip() or "1 of 1"]


def _said(body: Callable[[], None]) -> tuple[Report, str, str]:
    """Return what a loop with *body* says, and the lines of the loop and of the call of *body*."""

    def fill() -> None:
        with Panel(PANEL_4IN):
            for _ in pages("Pumps", PUMPS[:4], per_screen=4, start=10):
                body()

    first = fill.__code__.co_firstlineno
    return report(fill), f"{__file__}:{first + 2}", f"{__file__}:{first + 3}"


def test_a_mistake_in_the_body_names_the_lines_of_the_user() -> None:
    def body() -> None:
        button("A", tag="T", role="no")

    said, _, called = _said(body)
    (error,) = said.errors
    assert f"{__file__}:{body.__code__.co_firstlineno + 1} (called from {called}): role is" in error


def test_a_problem_of_a_whole_screen_names_the_loop() -> None:
    def body() -> None:
        for n in range(5):
            button(f"A{n}", tag="T")

    said, loop, _ = _said(body)
    (warned,) = said.warnings
    assert said.errors == ()
    assert warned.startswith(f'{loop}: Screen 10 "Pumps": the screen needs ')


def test_a_call_in_the_wrong_place_is_the_only_problem() -> None:
    def body() -> None:
        button("A", tag="T", role="no")
        with row():
            button("B", tag="T", role="no")
            with title_bar():
                pass

    said, _, _ = _said(body)
    # The problems of the buttons come in the next round. No message says that the loop ended early.
    (place,) = said.errors
    assert place.startswith("title_bar() at ")


def test_an_error_of_the_user_stays() -> None:
    def fill() -> None:
        for _ in pages("Pumps", PUMPS, per_screen=4, start=10):
            raise KeyError("mine")

    with pytest.raises(KeyError, match="mine"), Panel(PANEL_4IN):
        fill()


def test_pages_outside_a_panel() -> None:
    with pytest.raises(LayoutError) as caught:
        for _ in pages("Pumps", PUMPS, per_screen=4, start=10):
            pass
    (problem,) = caught.value.problems
    assert problem.startswith(f"pages() at {__file__}:")
    assert "must be called directly inside a Panel() block. No panel is open." in problem


def test_the_last_number_of_a_screen() -> None:
    def fill() -> None:
        for _ in pages("Pumps", PUMPS, per_screen=4, start=998):
            pass

    after, number = problems_of(fill)
    assert "next is 1000. It must be 1 to 999." in after
    assert "number is 1000. It must be 1 to 999." in number


def _example(function: Any) -> dict[str, Any]:
    """Return the names that the example in the docstring of *function* can use, and its code."""
    doc = inspect.getdoc(function)
    assert doc is not None
    lines = doc.partition(":\n\n    ")[2].split("\n\n")[0]
    names: dict[str, Any] = {"code": dedent("    " + lines)}
    exec("from pycmore.ea9.build import *", names)
    return names


def test_the_example_of_pages() -> None:
    names = _example(pages)
    with Panel(PANEL_7IN) as hmi:
        exec(names["code"], names)
    assert [page.title for page in hmi.screens] == [f"Pumps {n} of 3" for n in (1, 2, 3)]
    assert [page.number for page in hmi.screens] == [10, 11, 12]


def test_the_example_of_the_title_bar() -> None:
    names = _example(title_bar)
    with Panel(PANEL_7IN) as hmi:
        exec(names["code"], names)
        for number, title in ((1, "Menu"), (2, "Pumps")):
            with Screen(number, title):
                pass
    buttons = [o for o in hmi.screens[0].objects if isinstance(o, ChangeScreen)]
    assert [(o.name, o.screen) for o in buttons] == [("SB_Menu", 1), ("SB_Back", 2)]


def test_pages_without_a_loop() -> None:
    def fill() -> None:
        lamp("Run", tag="Run")

    def build() -> None:
        with Panel(PANEL_4IN):
            pages("Pumps", PUMPS, per_screen=4, start=10)
            with Screen(1, "Main"):
                fill()

    (problem,) = report(build).errors
    line = build.__code__.co_firstlineno + 2
    assert problem == (
        f"pages() at {__file__}:{line} is not in a loop, so it adds no screen. Write "
        '"for part in pages(...):".'
    )


def test_pages_of_no_items_adds_no_screen() -> None:
    with Panel(PANEL_4IN) as hmi:
        for _ in pages("Pumps", [], per_screen=4, start=10):
            text("A")
    assert hmi.screens == ()
