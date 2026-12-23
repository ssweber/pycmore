"""Check that a number has room inside its frame and its label, or that an error says why not.

The sizes are from pictures of C-more 9.03 and EA1-PGM 4.51 on 2026-12-23. The scripts put each object on a
screen at many sizes, one pixel apart.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Any

import pytest

from pycmore.ea9._draw import text_edges
from pycmore.ea9._fonts import Font
from pycmore.ea9._layout import PANEL_7IN, LayoutError, PanelSize
from pycmore.ea9._object import Label, ProjectContents
from pycmore.ea9._schema import Frame
from pycmore.ea9.build import (
    PANEL_EA3_4IN,
    PLANT_LIGHT,
    numeric_display,
    numeric_entry,
    panel,
    screen,
    thumbwheel,
)
from pycmore.ea9.kinds.steppers import ThumbwheelStyle
from pycmore.tags import Tag, TagDataType

WORD = Tag("Word", TagDataType.UNSIGNED_INT_16)
ARIAL_11, BOLD_14, BOLD_22 = Font("Arial", 11), Font("Arial", 14, True), Font("Arial", 22, True)
LABEL = Label(text="8", font=ARIAL_11)
# 123 in Arial 14 bold is 29 pixels wide in C-more 9.03, and its digits end 16 pixels below the top of the
# line. In EA1-PGM 4.51, it needs 33 and 22 pixels.
NUMBER, MICRO_NUMBER = (29, 16), (33, 22)
# The least widths at which C-more 9.03 showed 123 whole: a display with a label and one without, then an
# entry with a label and one without. With the label, the least height is 5 pixels more than the width.
# Without it, it is 13 pixels less. With one pixel less, C-more cut off the number.
WIDTHS = {
    Frame.NONE: (31, 29, 31, 29),
    Frame.DEFAULT: (50, 40, 47, 37),
    Frame.SIMPLE: (31, 29, 31, 29),
    Frame.THREE_D_1: (66, 48, 63, 45),
    Frame.THREE_D_2: (66, 48, 63, 45),
    Frame.THREE_D_3: (56, 46, 47, 37),
    Frame.THREE_D_4: (47, 37, 47, 37),
    Frame.THREE_D_5: (50, 40, 47, 37),
    Frame.THREE_D_6: (50, 40, 47, 37),
    Frame.AQUA: (58, 48, 47, 37),
    Frame.BLACK: (54, 44, 47, 37),
    Frame.CLASSIC: (58, 48, 47, 37),
    Frame.CLASSIC_2: (52, 44, 43, 35),
    Frame.GRAY_1: (50, 42, 43, 35),
    Frame.GRAY_2: (46, 40, 39, 33),
    Frame.GRAY_3: (54, 44, 47, 37),
    Frame.GRAY_4: (54, 44, 47, 37),
    Frame.GRAY_5: (54, 44, 47, 37),
    Frame.GREEN: (54, 44, 47, 37),
}
# The least widths at which EA1-PGM 4.51 showed 123 whole, for a display and for an entry. With a label, the
# least height is 6 pixels more than the width. Without one, it is 11 pixels less. With one pixel less, it
# showed no number. pycmore refuses the frame Button-3, whose room is that of an unknown frame.
MICRO_WIDTHS = {
    Frame.NONE: (33, 33),
    Frame.DEFAULT: (43, 39),
    Frame.SIMPLE: (39, 35),
    Frame.THREE_D_1: (42, 38),
    Frame.THREE_D_3: (45, 41),
}


def least_size(
    add: Callable[..., None],
    frame: int,
    font: Font = BOLD_14,
    size: PanelSize = PANEL_7IN,
    label: str = "8",
    **settings: Any,
) -> tuple[int, int]:
    """Return the smallest width and the smallest height that pycmore accepts for a number of 3 digits."""

    def fits(**side: int) -> bool:
        return not size_errors(
            add, frame, font, size, label, **{"width": 300, "height": 200} | side, **settings
        )

    width = next(n for n in range(10, 300) if fits(width=n))
    return width, next(n for n in range(10, 200) if fits(height=n))


def size_errors(
    add: Callable[..., None],
    frame: int,
    font: Font = BOLD_14,
    size: PanelSize = PANEL_7IN,
    label: str = "8",
    *,
    width: int = 300,
    height: int | None = 200,
    **settings: Any,
) -> tuple[str, ...]:
    """Return the errors about the size of a number of 3 digits."""
    theme = replace(PLANT_LIGHT, frame=frame, value_font=font, label_font=ARIAL_11)
    if add is thumbwheel:
        settings |= {"number.font": font}
    try:
        with panel(replace(size, touch=1), theme), screen(1, "Test", title_bar=False):
            add(
                label,
                tag=WORD,
                digits=3,
                width=width,
                height=height,
                settings={"frame": frame} | settings,
            )
    except LayoutError as error:
        assert "Make it at least" in str(error) or "Give its label one line" in str(error)
        return error.problems
    return ()


@pytest.mark.parametrize(("frame", "widths"), WIDTHS.items())
def test_a_number_needs_the_size_that_c_more_showed(
    frame: Frame, widths: tuple[int, int, int, int]
) -> None:
    display, display_alone, entry, entry_alone = widths

    assert least_size(numeric_display, frame) == (display, display + 5)
    assert least_size(numeric_entry, frame) == (entry, entry + 5)
    for groove, width in ((True, display_alone), (False, entry_alone)):
        edges = text_edges(frame, None, groove=groove)
        assert edges == (width - NUMBER[0], width - 13 - NUMBER[1])


@pytest.mark.parametrize(("frame", "widths"), MICRO_WIDTHS.items())
def test_a_number_needs_the_size_that_ea1_pgm_showed(frame: Frame, widths: tuple[int, int]) -> None:
    for add, groove, width in zip(
        (numeric_display, numeric_entry), (True, False), widths, strict=True
    ):
        side = width - MICRO_NUMBER[0]
        assert text_edges(frame, None, groove=groove, micro=True) == (side, side)
        assert text_edges(frame, LABEL, groove=groove, micro=True) == (side, side + 17)
        if frame != Frame.THREE_D_3:
            assert least_size(add, frame, size=PANEL_EA3_4IN) == (width, width + 6)


def test_every_frame_has_its_depth() -> None:
    assert set(WIDTHS) == set(Frame)


def test_a_number_that_the_frame_3d2_cuts_off_is_an_error() -> None:
    (problem,) = size_errors(numeric_display, Frame.THREE_D_2, BOLD_22, height=76)

    assert "leave 21 pixels of height for the number, which needs 26." in problem
    assert problem.endswith("Make it at least 81 pixels high.")


@pytest.mark.parametrize(
    ("frame", "label", "position", "height"),
    [
        (Frame.NONE, "8\n8", 0, 51),
        (Frame.THREE_D_2, "8\n8", 0, 86),
        (Frame.THREE_D_3, "8\n8", 0, 76),
        (Frame.NONE, "8", 1, 37),
        (Frame.SIMPLE, "8", 1, 37),
        (Frame.THREE_D_2, "8", 1, 71),
    ],
)
def test_the_label_takes_the_height_that_c_more_showed(
    frame: Frame, label: str, position: int, height: int
) -> None:
    found = least_size(numeric_display, frame, label=label, **{"label.position": position})

    assert found[1] == height


@pytest.mark.parametrize(
    ("font", "height"),
    [
        (Font("Verdana", 18), 44),
        (Font("Georgia", 18), 47),
        (Font("Impact", 18), 45),
        (Font("Comic Sans MS", 18), 48),
        (Font("Times New Roman", 22), 47),
        (Font("Arial", 48), 78),
    ],
)
def test_the_digits_of_a_font_need_the_height_that_c_more_showed(font: Font, height: int) -> None:
    assert least_size(numeric_display, Frame.SIMPLE, font)[1] == height


# What C-more 9.03 took from the height for a label of 1, 2 and 3 lines, in the frame None.
LABELS = [
    (Font("Arial", 6), (14, 23, 32)),
    (Font("Arial", 8), (16, 27, 38)),
    (Font("Arial", 8, bold=True), (16, 27, 38)),
    (ARIAL_11, (20, 35, 50)),
    (Font("Arial", 12), (23, 41, 59)),
    (Font("Arial", 16), (29, 53, 77)),
    (Font("Verdana", 12), (25, 45, 65)),
    (Font("Tahoma", 8), (18, 31, 44)),
    (Font("Tahoma", 12), (26, 47, 68)),
    (Font("Times New Roman", 12), (24, 43, 62)),
    (Font("Comic Sans MS", 18), (39, 73, 107)),
    (Font("Trebuchet MS", 10), (21, 37, 53)),
    (Font("Georgia", 18), (34, 63, 92)),
    (Font("Impact", 18), (36, 67, 98)),
]


@pytest.mark.parametrize(("font", "heights"), LABELS)
def test_a_label_takes_the_height_of_its_lines(font: Font, heights: tuple[int, ...]) -> None:
    def taken(lines: int) -> int:
        label = Label(text="\n".join("8" * lines), font=font)
        return text_edges(Frame.NONE, label, groove=True)[1]

    assert (taken(1), taken(2), taken(3)) == heights


# Thumbwheels


@pytest.mark.parametrize(
    ("frame", "size"),
    [
        (Frame.NONE, (42, 55)),
        (Frame.SIMPLE, (42, 55)),
        (Frame.DEFAULT, (58, 71)),
        (Frame.THREE_D_1, (74, 87)),
        (Frame.THREE_D_2, (74, 87)),
        (Frame.THREE_D_3, (58, 71)),
        (Frame.CLASSIC, (58, 71)),
        (Frame.CLASSIC_2, (54, 67)),
        (Frame.GRAY_2, (50, 63)),
    ],
)
def test_a_thumbwheel_needs_the_size_that_c_more_showed(
    frame: Frame, size: tuple[int, int]
) -> None:
    assert least_size(thumbwheel, frame) == size


@pytest.mark.parametrize(
    ("font", "style", "height"),
    [
        (BOLD_22, ThumbwheelStyle.POPUP, 69),
        (BOLD_22, ThumbwheelStyle.DIRECT, 69),
        (BOLD_22, ThumbwheelStyle.ENTER, 87),
        (Font("Arial", 48), ThumbwheelStyle.POPUP, 112),
    ],
)
def test_a_thumbwheel_gets_at_most_three_pixels_more_height(
    font: Font, style: ThumbwheelStyle, height: int
) -> None:
    found = least_size(thumbwheel, Frame.SIMPLE, font, object_style=style)

    assert 0 <= found[1] - height <= 3
    (problem,) = size_errors(thumbwheel, Frame.SIMPLE, font, height=40, object_style=style)
    assert f"C-more would cut off its digits. Make it at least {found[1]} pixels high." in problem


# A label of several lines in EA1-PGM. It takes more lines in a higher object.


@pytest.mark.parametrize(
    ("add", "font", "shown", "hidden"),
    [
        (numeric_display, BOLD_14, (62, 63, 64, 66, 70, 82), (61, 78)),
        (numeric_entry, BOLD_14, (58, 59, 60, 62, 66, 78), (57, 74)),
        (numeric_entry, BOLD_22, (70, 71), (69, 72, 74, 78, 86, 90)),
        (numeric_display, BOLD_22, (), (74, 75, 76, 78, 82, 90, 94)),
    ],
)
def test_ea1_pgm_shows_a_number_under_two_lines_only_at_some_heights(
    add: Any, font: Font, shown: tuple[int, ...], hidden: tuple[int, ...]
) -> None:
    def errors(height: int) -> tuple[str, ...]:
        return size_errors(add, Frame.SIMPLE, font, PANEL_EA3_4IN, "8\n8", height=height)

    assert [height for height in shown if errors(height)] == []
    for height in hidden:
        (problem,) = errors(height)
        assert problem.endswith("Give its label one line.")


@pytest.mark.parametrize(
    ("font", "lines", "height", "taken"),
    [
        (Font("Arial", 8), 2, 157, 9 * 14),
        (Font("Arial", 8), 2, 158, 10 * 14),
        (Font("Arial", 8), 2, 215, 10 * 14),
        (Font("Arial", 8), 3, 213, 13 * 14),
        (Font("Arial", 8), 3, 214, 14 * 14),
        (ARIAL_11, 1, 150, 17),
        (ARIAL_11, 2, 71, 2 * 17),
        (ARIAL_11, 2, 72, 3 * 17),
        (ARIAL_11, 2, 215, 10 * 17),
        (BOLD_14, 3, 200, 7 * 22),
        (Font("Arial", 18), 2, 150, 4 * 27),
        (Font("KOYO6x8LO", 6), 2, 28, 2 * 8),
        (Font("KOYO6x8LO", 6), 3, 215, 19 * 8),
    ],
)
def test_the_label_takes_the_height_that_ea1_pgm_showed(
    font: Font, lines: int, height: int, taken: int
) -> None:
    label = Label(text="\n".join("8" * lines), font=font)

    # The frame Line takes 2 pixels.
    edges = text_edges(Frame.SIMPLE, label, groove=False, micro=True, height=height)
    assert edges[1] == 2 + taken


def test_a_call_without_a_height_gets_one_at_which_ea1_pgm_shows_the_number() -> None:
    def errors(font: Font) -> tuple[str, ...]:
        return size_errors(numeric_display, Frame.SIMPLE, font, PANEL_EA3_4IN, "8\n8", height=None)

    assert errors(BOLD_14) == ()
    assert len(errors(BOLD_22)) == 1


# Digits


def test_scaling_can_give_a_number_more_digits_than_its_type() -> None:
    def digits(**options: Any) -> int | None:
        settings = {
            "scaling.enabled": True,
            "scaling.plc1": 0,
            "scaling.plc2": 65535,
            "scaling.display1": 0,
            "scaling.display2": 655350,
        }
        with panel(PANEL_7IN) as hmi, screen(1, "Test", title_bar=False):
            numeric_display("N", tag=WORD, settings=settings, **options)
        obj: Any = hmi.screens[0].objects[-1]
        contents = ProjectContents({"Word": WORD}, {1})
        assert list(obj.problems(contents)) == []
        return obj.fitted(contents).total_digits

    # C-more 9.03 showed 6 digits of such a number.
    assert digits() == 6
    assert digits(digits=6) == 6
    assert digits(digits=3) == 3
