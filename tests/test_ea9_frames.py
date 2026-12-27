"""Check that a number has room inside its frame and its label, or that an error says why not.

The heights are from C-more 9.03 and EA1-PGM 4.51, which showed each object at heights one pixel apart. The
widths can be one pixel too large, if a comment does not say more.
"""

from __future__ import annotations

import re
import warnings
from collections.abc import Callable
from dataclasses import replace
from typing import Any

import pytest

from pycmore.ea9._blocks import LayoutError, LayoutWarning
from pycmore.ea9._draw import micro_text_edges, text_edges, text_room
from pycmore.ea9._fonts import Font
from pycmore.ea9._object import Label, ProjectContents
from pycmore.ea9._panels import PANEL_7IN, PanelSize
from pycmore.ea9._rect import Rect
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
from pycmore.ea9.kinds.meters import AnalogMeter
from pycmore.ea9.kinds.numbers import NumericDisplay, Scaling
from pycmore.ea9.kinds.up_downs import ThumbwheelStyle
from pycmore.tags import Tag, TagDataType

BOX = Rect(0, 0, 200, 96)
WORD = Tag("Word", TagDataType.UNSIGNED_INT_16)
ARIAL_11, BOLD_14, BOLD_22 = Font("Arial", 11), Font("Arial", 14, True), Font("Arial", 22, True)
LABEL = Label(text="8", font=ARIAL_11)
# pycmore gives 123 in Arial 14 bold 29 pixels of width in C-more 9.03. Its digits end 17 pixels below the
# top of the line. In EA1-PGM 4.51, it needs 33 and 22 pixels.
NUMBER, MICRO_NUMBER = (29, 17), (33, 22)
# Widths at which C-more 9.03 showed 123 whole: a display with a label and one without, then an entry with a
# label and one without. They can be one pixel too large, because the number is 28.4 pixels wide.
# `test_a_wider_font_needs_the_width_that_c_more_showed` has exact ones. With the label, the least height is
# 6 pixels more than the width. Without it, it is 12 pixels less. With one pixel less height, the 3 lost its
# lowest row.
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
# showed no number.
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
    # With *smallest_label*, the small font of the label gets no warning.
    fonts = {"value_font": font, "label_font": ARIAL_11, "smallest_label": 11}
    theme = replace(PLANT_LIGHT, frame=Frame(frame), **fonts)
    if add is thumbwheel:
        settings |= {"number.font": font}
    settings |= {"frame": settings.get("frame", frame)}
    try:
        with warnings.catch_warnings():
            # Three digits are enough here, and the tag can have more.
            warnings.filterwarnings("ignore", ".* shows 3 of the 5 digits", LayoutWarning)
            with panel(replace(size, touch=1), theme), screen(1, "Test", title_bar=False):
                add(label, tag=WORD, digits=3, width=width, height=height, settings=settings)
    except LayoutError as error:
        assert "Make it at least" in str(error) or "Give its label one line" in str(error)
        return error.problems
    return ()


@pytest.mark.parametrize(("frame", "widths"), WIDTHS.items())
def test_a_number_needs_the_size_that_c_more_showed(
    frame: Frame, widths: tuple[int, int, int, int]
) -> None:
    display, display_alone, entry, entry_alone = widths

    assert least_size(numeric_display, frame) == (display, display + 6)
    assert least_size(numeric_entry, frame) == (entry, entry + 6)
    for groove, width in ((True, display_alone), (False, entry_alone)):
        edges = text_edges(frame, None, groove=groove)
        assert edges == (width - NUMBER[0], width - 12 - NUMBER[1])


@pytest.mark.parametrize(
    ("frame", "display", "entry"),
    [
        (Frame.SIMPLE, 49, 49),
        (Frame.DEFAULT, 68, 65),
        (Frame.THREE_D_1, 84, 81),
        (Frame.CLASSIC, 76, 65),
        (Frame.GRAY_2, 64, 57),
    ],
)
def test_a_wider_font_needs_the_width_that_c_more_showed(
    frame: Frame, display: int, entry: int
) -> None:
    # With one pixel less, C-more 9.03 showed 12 instead of 123.
    assert least_size(numeric_display, frame, BOLD_22)[0] == display
    assert least_size(numeric_entry, frame, BOLD_22)[0] == entry


@pytest.mark.parametrize(("frame", "widths"), MICRO_WIDTHS.items())
@pytest.mark.filterwarnings("ignore:The frame of the theme is 'none'")
def test_a_number_needs_the_size_that_ea1_pgm_showed(frame: Frame, widths: tuple[int, int]) -> None:
    for add, groove, width in zip(
        (numeric_display, numeric_entry), (True, False), widths, strict=True
    ):
        side = width - MICRO_NUMBER[0]
        assert micro_text_edges(frame, None, groove=groove, height=0) == (side, side)
        assert micro_text_edges(frame, LABEL, groove=groove, height=0) == (side, side + 17)
        assert least_size(add, frame, size=PANEL_EA3_4IN) == (width, width + 6)


@pytest.mark.parametrize("groove", [False, True])
@pytest.mark.parametrize("label", [None, LABEL])
def test_an_object_without_a_frame_has_the_default_one_of_ea1_pgm(
    label: Label | None, groove: bool
) -> None:
    default, missing = (
        micro_text_edges(frame, label, groove=groove, height=0) for frame in (Frame.DEFAULT, None)
    )
    assert missing == default != micro_text_edges(Frame.NONE, label, groove=groove, height=0)

    def round_room(frame: Frame | None) -> tuple[int, int]:
        return text_room((100, 60), frame, label, groove=groove, circle=True, micro=True)

    assert round_room(None) == round_room(Frame.DEFAULT) != round_room(Frame.NONE)


@pytest.mark.parametrize("micro", [False, True])
def test_only_a_micro_object_without_a_frame_can_get_a_thinner_one(micro: bool) -> None:
    gauge = AnalogMeter("G", Rect(0, 0, 100, 100), micro=micro)
    assert gauge.frame is None
    assert bool(gauge.or_thinner_frame()) == micro


def test_every_frame_has_its_depth() -> None:
    assert set(WIDTHS) == set(Frame)


def test_a_number_that_the_frame_3d2_cuts_off_is_an_error() -> None:
    (problem,) = size_errors(numeric_display, Frame.THREE_D_2, BOLD_22, height=76)

    assert "leave 21 pixels of height for the number, which needs 27." in problem
    thinner = ", or choose a frame that takes less room, such as 'simple'"
    assert f"Make it at least 82 pixels high{thinner}, or use a smaller font." in problem

    (wide,) = size_errors(numeric_display, Frame.THREE_D_2, BOLD_22, height=90, width=60)
    assert wide.endswith(f" pixels wide{thinner}.")
    # The frame `simple` hardly takes any room.
    (problem,) = size_errors(numeric_display, Frame.SIMPLE, BOLD_22, height=40)
    assert re.search(r"Make it at least \d+ pixels high, or use a smaller font\.", problem)


@pytest.mark.parametrize(
    ("frame", "label", "position", "height"),
    [
        (Frame.NONE, "8\n8", "top", 52),
        (Frame.THREE_D_2, "8\n8", "top", 87),
        (Frame.THREE_D_3, "8\n8", "top", 77),
        (Frame.NONE, "8", "bottom", 38),
        (Frame.SIMPLE, "8", "bottom", 38),
        (Frame.THREE_D_2, "8", "bottom", 72),
    ],
)
def test_the_label_takes_the_height_that_c_more_showed(
    frame: Frame, label: str, position: str, height: int
) -> None:
    found = least_size(numeric_display, frame, label=label, **{"label.position": position})

    assert found[1] == height


@pytest.mark.parametrize(
    ("font", "height"),
    [
        (Font("Verdana", 18), 45),
        (Font("Impact", 18), 46),
        (Font("Trebuchet MS", 18), 44),
        (Font("Comic Sans MS", 10), 36),
        (Font("Comic Sans MS", 15), 44),
        (Font("Tahoma", 36), 70),
        (Font("Times New Roman", 41), 70),
        (Font("Georgia", 36), 74),
    ],
)
@pytest.mark.filterwarnings("ignore:.* below the smallest")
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

# What pycmore says about 3 digits, about buttons without room for a finger, and about Enter and Cancel.
WHEELS = ".*(shows 3 of the 5 digits|pixels to press|no room for the text 'Enter')"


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
@pytest.mark.filterwarnings(f"ignore:{WHEELS}")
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
@pytest.mark.filterwarnings(f"ignore:{WHEELS}")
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
    edges = micro_text_edges(Frame.SIMPLE, label, groove=False, height=height)
    assert edges[1] == 2 + taken


@pytest.mark.parametrize("groove", [False, True])
@pytest.mark.parametrize("frame", MICRO_WIDTHS)
@pytest.mark.parametrize(("lines", "last"), [(2, 71), (3, 88), (4, 105), (5, 122)])
def test_the_label_gets_one_more_line_at_the_same_height_in_every_frame(
    lines: int, last: int, frame: Frame, groove: bool
) -> None:
    def taken(height: int) -> int:
        label = Label(text="\n".join("8" * lines), font=ARIAL_11)
        return micro_text_edges(frame, label, groove=groove, height=height)[1]

    assert taken(last) == taken(0)
    assert taken(last + 1) == taken(0) + 17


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

    # C-more 9.03 accepted a number of this type with 6 digits.
    assert digits() == 6
    assert digits(digits=6) == 6
    assert digits(digits=3) == 3


@pytest.mark.parametrize(
    ("limit", "decimals", "digits"),
    [(99999.4, 0, 5), (99999.9, 0, 6), (99999.96, 1, 7), (-99999.9, 0, 6), (99999999, 3, 11)],
)
def test_the_digits_of_a_scaled_number_are_those_of_the_rounded_limit(
    limit: float, decimals: int, digits: int
) -> None:
    scaling = Scaling(enabled=True, display1=0, display2=limit)
    obj = NumericDisplay(
        "N", BOX, tag="Word", total_digits=None, fractional_digits=decimals, scaling=scaling
    )
    contents = ProjectContents({"Word": WORD}, {1})

    assert [*obj.problems(contents)] == []
    assert obj.fitted(contents).total_digits == digits


@pytest.mark.parametrize(
    ("limit", "decimals", "needed"),
    [
        (4294967295, 3, 13),
        (1e12, 0, 13),
        (99999999.9999, 3, 12),
        (-(10**11), 0, 12),
        (1e300, 0, 301),
    ],
)
@pytest.mark.parametrize("total", [None, 11])
def test_a_scaled_number_of_more_than_11_digits_is_an_error(
    limit: float, decimals: int, needed: int, total: int | None
) -> None:
    scaling = Scaling(enabled=True, display1=0, display2=limit)
    obj = NumericDisplay(
        "N", BOX, tag="Word", total_digits=total, fractional_digits=decimals, scaling=scaling
    )
    contents = ProjectContents({"Word": WORD}, {1})

    (problem,) = obj.problems(contents)
    assert problem.startswith("scaling.display1 is 0 and scaling.display2 is ")
    assert f"With decimals={decimals}, the number needs {needed} digits." in problem
    unscaled = replace(obj, total_digits=None, scaling=replace(scaling, enabled=False))
    assert [*unscaled.problems(contents)] == []


def test_the_call_reports_a_scaled_number_of_more_than_11_digits() -> None:
    settings = {"scaling.enabled": True, "scaling.display1": 0, "scaling.display2": 1e12}
    settings |= {"scaling.plc1": 0, "scaling.plc2": 65535}
    with (
        pytest.raises(LayoutError, match="the number needs 13 digits. The most is 11."),
        panel(PANEL_7IN),
        screen(1, "Test", title_bar=False),
    ):
        numeric_display("N", tag=WORD, settings=settings)
