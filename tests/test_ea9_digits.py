"""Check that a number of `pycmore.ea9.build` has enough digits and enough width, or that an error says why not.

C-more's simulator shows #### for a whole number that has more digits than its object. If the object is too
narrow, C-more shows only a part of the number on the first line, which looks like another number.
"""

from __future__ import annotations

import re
import warnings
from collections.abc import Callable
from dataclasses import replace
from functools import partial
from typing import Any

import pytest

from pycmore.ea9 import objects, project
from pycmore.ea9._blocks import LayoutError, LayoutWarning
from pycmore.ea9._draw import Lines
from pycmore.ea9._fonts import Font
from pycmore.ea9._object import ProjectContents
from pycmore.ea9._panels import PANEL_4IN, PANEL_7IN, PANEL_EA9_6IN, PanelSize
from pycmore.ea9._schema import Frame
from pycmore.ea9.build import (
    CLASSIC,
    MATERIAL_LIGHT,
    PANEL_EA3_4IN,
    PLANT_DARK,
    PLANT_LIGHT,
    Panel,
    Screen,
    Style,
    bar,
    column,
    gauge,
    grid,
    group,
    numeric_display,
    numeric_entry,
    row,
    slider,
    text,
    thumbwheel,
    when,
)
from pycmore.ea9.kinds import NumberFormat
from pycmore.ea9.objects import NumericDisplay
from pycmore.ea9.svg import to_svg
from pycmore.tags import Tag, TagDataType
from tests.ea9_reports import report

T = TagDataType
WORD, LONG = Tag("Word", T.SIGNED_INT_16), Tag("Long", T.SIGNED_INT_32)
COUNT, FLOAT = Tag("Count", T.UNSIGNED_INT_16), Tag("Float", T.FLOATING_PT_32)
POINT = Tag("Point", T.UNSIGNED_INT_16)
NUMBERS = [display, entry] = [numeric_display, numeric_entry]
DIGITS = {
    T.SIGNED_INT_16: 5,
    T.SIGNED_INT_32: 10,
    T.UNSIGNED_INT_16: 5,
    T.UNSIGNED_INT_32: 10,
    T.BCD_INT_16: 4,
    T.BCD_INT_32: 8,
    T.FLOATING_PT_32: 7,
}


def built(fill: Callable[[], object], size: PanelSize = PANEL_7IN, theme: Any = PLANT_LIGHT) -> Any:
    """Return the last object that *fill* adds to a screen."""
    with Panel(size, theme) as hmi, Screen(1, "Test", title_bar=False):
        fill()
    return hmi.screens[0].objects[-1]


def problems(fill: Callable[[], object], **options: Any) -> tuple[str, ...]:
    """Return what the `Panel` block reports about the calls of *fill*."""
    with pytest.raises(LayoutError) as caught:
        built(fill, **options)
    return caught.value.problems


def refused(obj: Any, *tags: Tag, micro: bool = False) -> list[str]:
    """Return what `write_ea9` or `write_micro` reports about *obj*."""
    known = {tag.tag_name: tag for tag in tags}
    return [*project._screen_problems([objects.Screen(1, "One", (obj,))], known, micro=micro)]  # noqa: SLF001


# The digits


@pytest.mark.parametrize(("data_type", "most"), DIGITS.items())
@pytest.mark.parametrize("add", NUMBERS)
@pytest.mark.filterwarnings("ignore:.* shows 2 of the")
def test_the_type_of_the_tag_decides_the_digits(add: Any, data_type: Any, most: int) -> None:
    tag = Tag("N", data_type)
    contents = ProjectContents({"N": tag}, {1})

    for given in (tag, "N"):
        obj = built(lambda: add("N", tag=given))  # noqa: B023
        assert obj.fitted(contents).total_digits == most
    assert built(lambda: add("N", tag=tag, digits=2)).fitted(contents).total_digits == 2


def test_limits_do_not_reduce_the_digits() -> None:
    obj = built(lambda: numeric_entry("N", tag=WORD, limits=(0, 100)))

    assert obj.fitted(ProjectContents({"Word": WORD}, {1})).total_digits == 5


def test_limits_and_decimals_can_need_more_digits_than_the_type_has() -> None:
    (limits,) = problems(lambda: numeric_entry("N", tag=FLOAT, limits=(0, 10**7)))
    (decimals,) = problems(lambda: numeric_display("N", tag=FLOAT, decimals=7))
    (more,) = problems(lambda: numeric_display("N", tag=WORD, decimals=6))
    (digits,) = problems(lambda: numeric_display("N", tag=WORD, digits=6))

    assert "The limits need 8 digits." in limits
    assert "its number has at most 7 digits" in limits
    assert "so none is left before the point." in decimals
    assert decimals.endswith("In pycmore.screens, that is decimals=.")
    assert more.endswith("In pycmore.screens, that is decimals=.")
    assert digits.endswith("Pass total_digits of at most 5. In pycmore.screens, that is digits=.")


@pytest.mark.parametrize("add", NUMBERS)
def test_the_preview_shows_the_digits_of_a_known_type(add: Any) -> None:
    def preview(**options: Any) -> str:
        return to_svg(objects.Screen(1, "One", (built(lambda: add("N", **options)),)), PANEL_7IN)

    assert ">1234567890<" in preview(tag=LONG)
    assert ">12345<" in preview(tag=WORD)
    assert ">1234<" in preview(tag="Long")
    assert ">123<" in preview(tag=LONG, digits=3)
    assert "The picture has 4 digits." in preview(tag="Long")
    assert "The picture has" not in preview(tag=LONG)


# The width

ARIAL_14, ARIAL_18, ARIAL_28 = (Font("Arial", points) for points in (14, 18, 28))
BOLD_14, BOLD_18, BOLD_22, BOLD_28 = (Font("Arial", n, bold=True) for n in (14, 18, 22, 28))
# The least width at which C-more 9.03 showed -12345 on one line, on 2026-12-22, for a display and for an
# entry. It broke the number into two lines when the object had one pixel less.
WHOLE = [
    (16, ARIAL_14, 55, 55),
    (16, ARIAL_18, 74, 74),
    (25, ARIAL_14, 90, 87),
    (1, ARIAL_14, 74, 71),
    (0, ARIAL_14, 55, 55),
    (2, BOLD_14, 82, 71),
    (24, BOLD_14, 90, 87),
    (18, BOLD_14, 80, 71),
    (12, BOLD_14, 71, 71),
]
# The same for EA1-PGM 4.51. With one pixel less, it left out the 5 or put it on a second line.
WHOLE_MICRO = [
    (16, ARIAL_14, 67, 63),
    (16, ARIAL_18, 79, 75),
    (16, ARIAL_28, 123, 119),
    (16, BOLD_22, 96, 92),
    (16, BOLD_28, 123, 119),
    (25, BOLD_18, 82, 78),
    (1, BOLD_18, 83, 79),
    (0, BOLD_18, 73, 73),
    # For a bold font without a file, Windows makes each character one pixel wider. EA1-PGM showed all these
    # displays, and the entries in bold KOYO8x16LO and bold DSEG7 Classic. The other entries are calculated.
    (16, Font("KOYO8x16LO", 12), 54, 50),
    (16, Font("KOYO8x16LO", 12, bold=True), 60, 56),
    (16, Font("KOYO8x16LO", 12, bold=True, italic=True), 60, 56),
    (16, Font("KOYO16x32LO", 24, bold=True), 108, 104),
    (16, Font("DSEG7 Classic", 14), 102, 98),
    (16, Font("DSEG7 Classic", 14, bold=True), 108, 104),
    (16, Font("DSEG14 Modern", 20, bold=True), 144, 140),
]
# The least width at which C-more 9.03 showed -12345% on one line, in a display with the frame Simple.
OTHER_FONTS = [
    (Font("Arial Black", 14), 86),
    (Font("Comic Sans MS", 18, bold=True), 110),
    (Font("Tahoma", 18), 100),
    (Font("Tahoma", 18, bold=True), 116),
    (Font("Times New Roman", 18), 88),
    (Font("Times New Roman", 18, bold=True), 92),
    (Font("Trebuchet MS", 18, bold=True), 98),
    (Font("Verdana", 18), 110),
    (Font("Verdana", 18, bold=True), 124),
    (Font("Courier New", 18), 101),
    (Font("Courier New", 18, bold=True), 103),
]
# The widths of texts by the font files that C-more 9.03 ships, in pixels.
FILE_WIDTHS = [
    (Font("Verdana", 18, bold=True), "-88888 m³/h", 171),
    (Font("Comic Sans MS", 18, bold=True), "-88888 WWW", 174),
    (Font("Comic Sans MS", 18, bold=True), "-88888 €", 114),
    (Font("Arial", 22, bold=True), "-88888 ‰", 123),
    (Font("Arial", 22), "-88888 °C", 127),
    (Font("Arial", 22), "-88888 ÄÖÜ", 156),
    (Font("Kino MT", 18), "-88888 #", 81),
    (Font("Trebuchet MS", 18, bold=True, italic=True), "-88888%", 97),
    (Font("Tahoma", 18, bold=True), "-88888 l/s", 128),
    (Font("Georgia", 18, italic=True), "-88888 ½", 112),
]
# The widths that Windows (GDI) gives with the fonts of C-more Micro 4.51.
GDI_WIDTHS = [
    (ARIAL_14, "-88888 rpm", 99),
    (BOLD_14, "-88888 rpm", 103),
    (Font("Arial", 14, italic=True), "-88888 rpm", 100),
    (Font("Arial", 14, bold=True, italic=True), "-88888 rpm", 104),
    (ARIAL_18, "-88888 rpm", 122),
    (Font("Arial", 22), "-88888 rpm", 149),
    (ARIAL_28, "-88888 WWW", 241),
    (ARIAL_14, "-88888 ‰", 83),
    (Font("Arial", 80), "-88888", 336),
    (Font("KOYO8x16LO", 12, bold=True), "-88888 rpm", 90),
    (Font("KOYO16x32LO", 24, bold=True), "-8,888,888,888", 238),
    (Font("KOYO8x16LO", 12), "-88888 €", 72),
]


def least_width(
    add: Any, frame: int, font: Font, size: PanelSize = PANEL_7IN, tag: Tag = WORD, **options: Any
) -> int:
    """Return the smallest width that pycmore accepts for a number."""
    small = replace(size, touch=1)
    # C-more Micro does not have the font of the labels.
    theme = replace(
        PLANT_LIGHT,
        frame=Frame(frame),
        value_font=font,
        label_font=Font("Arial", 11),
        smallest_label=11,
    )

    def fits(width: int) -> bool:
        try:
            built(lambda: add("N", tag=tag, width=width, height=200, **options), small, theme)
        except LayoutError as error:
            assert f"at least {width} pixels wide" not in str(error)
            assert "pixels wide" in str(error)
            return False
        return True

    return next(width for width in range(20, 400) if fits(width))


@pytest.mark.parametrize(("frame", "font", "shown", "entered"), WHOLE)
def test_a_number_needs_the_width_that_c_more_showed(
    frame: int, font: Font, shown: int, entered: int
) -> None:
    assert least_width(numeric_display, frame, font) == shown
    assert least_width(numeric_entry, frame, font) == entered


@pytest.mark.parametrize(("frame", "font", "shown", "entered"), WHOLE_MICRO)
def test_a_number_needs_the_width_that_ea1_pgm_showed(
    frame: int, font: Font, shown: int, entered: int
) -> None:
    assert least_width(numeric_display, frame, font, PANEL_EA3_4IN) == shown
    assert least_width(numeric_entry, frame, font, PANEL_EA3_4IN) == entered


@pytest.mark.parametrize(("font", "least"), OTHER_FONTS)
def test_a_number_in_another_font_gets_at_most_three_pixels_more(font: Font, least: int) -> None:
    found = least_width(numeric_display, 16, font, suffix="%")

    assert 0 <= found - least <= 3


@pytest.mark.parametrize(
    ("font", "text", "real", "micro"),
    [(*row, False) for row in FILE_WIDTHS] + [(*row, True) for row in GDI_WIDTHS],
)
def test_the_calculated_width_is_never_too_small(
    font: Font, text: str, real: int, micro: bool
) -> None:
    assert Lines((text,), font).number_width(text, micro=micro) >= real


# The least width at which the simulator of the EA9 editor 6.80 showed these numbers whole. One pixel less, and the
# last digit was gone.
EA9_TEXTS = ("-8888.888", "-8.89e+09", "-8.89e+09 bar")
EA9_WIDTHS = [
    (Font("Arial", 12, bold=True), (72, 72, 101)),
    (Font("Arial", 14), (81, 82, 113)),
    (Font("Arial", 18, bold=True), (106, 107, 151)),
    (Font("Arial", 22, bold=True), (130, 131, 184)),
]


@pytest.mark.parametrize(("font", "widths"), EA9_WIDTHS)
def test_a_number_on_an_ea9_panel_keeps_its_last_digit(font: Font, widths: tuple[int, ...]) -> None:
    line = Lines(("0",), font)
    found = [line.number_width(text, micro=False, ea9=True) for text in EA9_TEXTS]
    # With a letter in the text, the result can be a pixel larger.
    assert found[0] == widths[0]
    assert all(0 <= got - least <= 1 for got, least in zip(found, widths, strict=True))


# Of the simulator of 6.80 too, for -8888.888. Windows makes the bold characters of the last two without a file.
@pytest.mark.parametrize(
    ("font", "least"),
    [
        (Font("Times New Roman", 14, bold=True), 74),
        (Font("Verdana", 11), 75),
        (Font("Verdana", 24, bold=True), 188),
        (Font("Arial Black", 18, bold=True), 137),
        (Font("Impact", 24, bold=True), 143),
    ],
)
def test_other_fonts_on_an_ea9_panel_have_room_for_the_last_digit(font: Font, least: int) -> None:
    assert Lines(("0",), font).number_width("-8888.888", micro=False, ea9=True) >= least


def test_the_width_counts_the_commas_the_point_and_the_suffix() -> None:
    commas = {"comma_separator": True}

    # C-more 9.03 and EA1-PGM 4.51 needed the first number of each line. The second number is what pycmore
    # adds, because it rounds up. For EA1-PGM, it adds some pixels for each character of the suffix.
    assert least_width(display, 16, BOLD_22, tag=FLOAT, decimals=3, suffix="%") == 153 + 1
    assert least_width(display, 16, BOLD_22, suffix=" rpm") == 150
    micro: dict[str, Any] = {"font": ARIAL_14, "size": PANEL_EA3_4IN}
    assert least_width(display, 16, tag=LONG, settings=commas, **micro) == 137
    assert least_width(entry, 16, tag=LONG, settings=commas, **micro) == 133
    assert least_width(display, 16, tag=FLOAT, decimals=3, suffix="%", **micro) == 111 + 2
    assert least_width(display, 16, suffix=" rpm", **micro) == 105 + 8


def test_a_point_from_a_tag_counts_once() -> None:
    settings = {"use_decimal_point_tag": True, "decimal_point_tag": POINT}

    found = least_width(display, 16, BOLD_22, settings=settings)
    assert found == least_width(display, 16, BOLD_22, decimals=1)
    assert found > least_width(display, 16, BOLD_22)


@pytest.mark.filterwarnings("ignore:.* shows 4 of the 5 digits")
def test_a_thumbwheel_needs_the_width_that_c_more_showed() -> None:
    settings = {"number.font": BOLD_22}
    found = least_width(thumbwheel, 16, BOLD_22, tag=COUNT, settings=settings)

    # The sides of the digits were cut off at 92 pixels and not at 94.
    assert 94 <= found <= 97


@pytest.mark.filterwarnings("ignore:.* shows 4 of the 5 digits")
def test_a_thumbwheel_in_hex_has_room_for_the_letters() -> None:
    settings = {"number.font": BOLD_22, "data_type": NumberFormat.HEX}
    found = least_width(thumbwheel, 16, BOLD_22, tag=COUNT, settings=settings)

    # Four digits C are 81 pixels wide by the font file, and four digits 0 are 63 pixels wide.
    digits = least_width(
        thumbwheel, 16, BOLD_22, tag=COUNT, digits=4, settings={"number.font": BOLD_22}
    )
    assert found - digits == 81 - 63


@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_4IN, PANEL_EA3_4IN], ids=["7", "4", "micro"])
@pytest.mark.parametrize(
    "theme",
    [PLANT_LIGHT, PLANT_DARK, CLASSIC, MATERIAL_LIGHT],
    ids=["light", "dark", "classic", "material"],
)
@pytest.mark.parametrize("add", NUMBERS)
@pytest.mark.filterwarnings("ignore:.* shows 3 of the .* digits")
def test_a_call_without_a_width_never_gets_an_error_about_it(
    add: Any, theme: Any, size: PanelSize
) -> None:
    for font in (theme.value_font, Font("Arial", 28, bold=True)):
        large = replace(theme, value_font=font)
        for options in ({}, {"decimals": 2}, {"suffix": " rpm"}, {"digits": 3}):
            for data_type in DIGITS:
                tag = Tag("N", data_type)
                for given in (tag, "N"):
                    obj = built(lambda: add("N", tag=given, **options), size, large)  # noqa: B023
                    assert refused(obj, tag, micro=size.micro) == []


@pytest.mark.parametrize("data_type", [None, NumberFormat.OCTAL, NumberFormat.HEX])
def test_a_thumbwheel_without_a_width_never_gets_an_error_about_it(data_type: Any) -> None:
    theme = replace(CLASSIC, value_font=Font("Arial", 48, bold=True))
    settings = {} if data_type is None else {"data_type": data_type}
    for given in (COUNT, "Count"):
        obj = built(lambda: thumbwheel("N", tag=given, settings=settings), theme=theme)  # noqa: B023
        assert refused(obj, COUNT) == []


def test_the_standard_width_grows_only_if_the_number_needs_it() -> None:
    def width(theme: Any, **options: Any) -> int:
        return built(lambda: numeric_display("N", **options), theme=theme).rect.width

    assert width(PLANT_LIGHT, tag="Long") == 200
    assert width(CLASSIC, tag=WORD) == 200
    assert width(CLASSIC, tag=LONG) == width(CLASSIC, tag="Word") == 203


def test_a_width_that_is_too_small_is_an_error() -> None:
    (known,) = problems(lambda: numeric_display("N", tag=LONG, width=100))
    named = built(lambda: numeric_display("N", tag="Long", width=100))
    (written,) = refused(named, LONG)
    wheels = built(lambda: thumbwheel("N", tag="Count", width=80))

    assert "is 100 x 96 pixels. Its frame leaves 98 pixels of width for the number" in known
    assert "it is 100 pixels wide, and its tag 'Long' is of the type Signed_int_32." in written
    for problem in (known, written):
        assert "which needs 166 for -8888888888." in problem
        assert problem.endswith(
            "Make it at least 168 pixels wide, or pass digits= if the number is always shorter."
        )
    assert refused(named, replace(LONG, data_type=T.BCD_INT_16)) == []
    assert "it is 80 pixels wide." in "".join(refused(wheels, COUNT))
    # An object that you build yourself can be narrow.
    own = NumericDisplay("X", replace(named.rect, width=30), tag="Long", value=named.value)
    assert refused(own, LONG) == []


# The exponent of a Floating_PT_32 number. In the simulator of C-more 9.03, a number with one needed its own width and
# a space for each digit. In that of the EA9 editor, it needed only its own width.


def exponent_warnings(fill: Callable[[], object], size: PanelSize = PANEL_4IN) -> list[str]:
    """Return the warnings that a number of *fill* is too narrow for its exponent."""

    def build() -> None:
        with Panel(size, PLANT_LIGHT), Screen(1, "Test", title_bar=False):
            fill()

    found = report(build)
    assert found.errors == ()
    return [text for text in found.warnings if "with an exponent, such as" in text]


@pytest.mark.parametrize("add", NUMBERS)
@pytest.mark.parametrize(
    ("size", "widths"),
    [
        (PANEL_4IN, [120, 139, 152, 165]),
        (PANEL_EA9_6IN, [110, 110, 110, 123]),
        (PANEL_7IN, [200, 200, 200, 200]),
        (PANEL_EA3_4IN, None),
    ],
    ids=["CM5 4 inch", "EA9 6 inch", "CM5 7 inch", "Micro"],
)
def test_the_standard_width_has_room_for_an_exponent(
    add: Any, size: PanelSize, widths: list[int] | None
) -> None:
    def fill(places: int, tag: Tag = FLOAT) -> None:
        add("N", tag=tag, decimals=places)

    found = [built(partial(fill, places), size).rect.width for places in range(4)]
    if widths is None:
        # A C-more Micro shows no exponent.
        widths = [built(partial(fill, places, LONG), size).rect.width for places in range(4)]
        assert max(found) <= max(widths)
        return
    assert found == widths
    assert [exponent_warnings(partial(fill, places), size) for places in range(4)] == [[]] * 4


def test_a_number_with_room_for_its_exponent_keeps_its_size() -> None:
    def width(**options: Any) -> int:
        return built(lambda: numeric_display("N", **options), PANEL_4IN).rect.width

    assert width(tag=FLOAT, digits=5) == width(tag=FLOAT, digits=3) == 110
    # No number shows with an exponent, because none is near 0 or too long.
    assert width(tag=FLOAT, decimals=2, limits=(0.01, 42)) == 110
    assert width(tag=FLOAT, decimals=2, limits=(-42, -0.01)) == 110
    # Without a number below 0, the minus sign needs no room.
    assert 110 < width(tag=FLOAT, decimals=2, limits=(0, 42)) < 146
    # Nobody knows the type of this tag here, so `write_ea9` gives the warning.
    named = built(lambda: numeric_display("N", tag="Float", digits=7, decimals=3), PANEL_4IN)
    assert named.rect.width == 110
    _, errors, (warning,) = named.in_file(ProjectContents({"Float": FLOAT}, {1}, panel=PANEL_4IN))
    assert errors == []
    assert "is 110 pixels wide. C-more shows a very small or a very large number with an" in warning


@pytest.mark.parametrize("add", NUMBERS)
def test_a_narrow_number_gives_one_warning_about_its_exponent(add: Any) -> None:
    def fill(decimals: int = 1, **options: Any) -> None:
        add("N", tag=FLOAT, decimals=decimals, width=112, **options)

    (large,) = exponent_warnings(fill)
    advice = "Make it at least 139 pixels wide, or use a smaller font."
    assert advice in " ".join(large.split())
    (warning,) = exponent_warnings(partial(fill, limits=(-9, 9)))
    assert (
        " is 112 pixels wide. C-more shows a very small or a very large number with an exponent, such as "
        "-0.004 as -4.0e-03. At this width, the operator sees almost nothing of it. Make it at least 133 pixels wide, "
        "or use a smaller font."
    ) in " ".join(warning.split())
    # The advice names no fewer decimals=, because the number does not fit without them either.
    for limits in (None, (-9, 9)):
        assert len(exponent_warnings(partial(fill, 0, limits=limits))) == 1
    assert exponent_warnings(partial(fill, limits=(1, 9))) == []
    assert exponent_warnings(partial(fill, limits=(1, 9)), PANEL_EA9_6IN) == []


@pytest.mark.parametrize("add", NUMBERS)
@pytest.mark.parametrize("part", ["prefix", "suffix"])
def test_a_prefix_or_a_suffix_adds_to_the_width_on_every_panel(add: Any, part: str) -> None:
    """In the simulator of C-more 9.03, a number for a 7 inch panel with " bar" was cut at its old width of 200."""

    def fill(tag: Tag) -> None:
        add("N", tag=tag, decimals=2, settings={part: " bar"})

    for size, least in ((PANEL_4IN, 165), (PANEL_7IN, 200)):
        assert built(partial(fill, FLOAT), size).rect.width > least
        assert exponent_warnings(partial(fill, FLOAT), size) == []
    assert built(partial(fill, WORD), PANEL_7IN).rect.width == 200


def test_a_large_number_below_0_needs_more_room_than_one_near_0() -> None:
    """In the simulator of C-more 9.03, the plus sign in -9.0e+09 made it wider than -4.0e-03."""

    def fill() -> None:
        numeric_display("N", tag=FLOAT, decimals=1, width=135)

    (warning,) = exponent_warnings(fill)
    assert "such as -1000000.0 as -1.0e+06. " in " ".join(warning.split())


def beside(count: int, **options: Any) -> Callable[[], None]:
    """Return a function that adds *count* displays of a Floating_PT_32 tag beside each other."""

    def fill() -> None:
        with row():
            for n in range(count):
                numeric_display(f"N{n}", tag=FLOAT, **options)

    return fill


def in_a_grid(**options: Any) -> None:
    with grid(columns=3):
        for n in range(3):
            numeric_display(f"N{n}", tag=FLOAT, **options)


def in_groups(**options: Any) -> None:
    with row():
        for n in range(3):
            with group(f"G{n}"):
                numeric_display(f"N{n}", tag=FLOAT, **options)


LIMITS = "limits= with the range of its tag, such as limits=(0, 100)"


@pytest.mark.parametrize(
    ("fill", "decimals", "said", "cures"),
    [
        (partial(beside, 4), 0, LIMITS, [{"limits": (0, 100)}]),
        (partial(beside, 3), 2, f"{LIMITS}, or pass decimals=1", [{"limits": (0, 100)}, {"decimals": 1}]),
        (
            partial(beside, 3),
            3,
            f"{LIMITS}, and decimals=2, or pass decimals=1",
            [{"limits": (0, 100), "decimals": 2}, {"decimals": 1}],
        ),
        (
            lambda **options: partial(in_a_grid, **options),
            3,
            f"{LIMITS}, and decimals=2, or pass decimals=1",
            [{"limits": (0, 100), "decimals": 2}, {"decimals": 1}],
        ),
        (
            lambda **options: partial(in_groups, **options),
            1,
            f"{LIMITS}, or pass decimals=0",
            [{"limits": (0, 100)}, {"decimals": 0}],
        ),
    ],
)  # fmt: skip
def test_the_cure_for_numbers_without_room_gives_no_other_warning(
    fill: Any, decimals: int, said: str, cures: list[dict[str, Any]]
) -> None:
    def warned(**options: Any) -> list[str]:
        with warnings.catch_warnings(record=True) as found:
            warnings.simplefilter("always")
            with Panel(PANEL_4IN) as hmi, Screen(1, "Test", title_bar=False):
                fill(**{"decimals": decimals, **options})()
        assert bool(found) == bool(hmi.warnings)
        return [*hmi.warnings]

    (warning,) = warned()
    assert f"narrower, pass {said}." in warning
    for cure in cures:
        assert warned(**cure) == []


@pytest.mark.parametrize("decimals", [1, 2])
def test_equal_numbers_in_a_grid_get_the_same_advice(decimals: int) -> None:
    """The columns of this grid are 246, 245 and 245 pixels wide, and a number with 1 decimal needs 246."""

    def warned(decimals: int) -> list[str]:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with Panel(PANEL_7IN) as hmi, Screen(1, "Test", title_bar=False), grid(columns=3):
                for name in "ABC":
                    numeric_display(name, tag=FLOAT, decimals=decimals, suffix=" MWh")
        return [*hmi.warnings]

    (warning,) = warned(decimals)
    names = ", ".join(f'numeric_display "{name}" ({FLOAT.tag_name})' for name in "AB")
    names += f' and numeric_display "C" ({FLOAT.tag_name})'
    assert f"To make {names} narrower, pass {LIMITS}, or pass decimals=0." in warning
    assert warned(0) == []


def test_the_width_in_an_error_is_enough_for_an_exponent_too() -> None:
    style = Style(font=Font("Arial", 18, bold=True))

    def fill(width: int) -> Callable[[], None]:
        return lambda: numeric_display("N", tag=FLOAT, decimals=3, width=width, style=style)

    (problem,) = problems(fill(105), size=PANEL_EA9_6IN)
    (least,) = map(int, re.findall(r"Make it at least (\d+) pixels wide", problem))
    assert exponent_warnings(fill(least), PANEL_EA9_6IN) == []
    assert exponent_warnings(fill(least - 1), PANEL_EA9_6IN) != []


def test_a_known_type_gets_no_advice_to_name_it() -> None:
    def fill() -> None:
        with row():
            for name in "ABCD":
                numeric_display(name, tag=FLOAT, decimals=3)

    found = report(lambda: built(fill, PANEL_4IN))
    said = " ".join([*found.errors, *found.warnings])
    assert "pixels of width" in said
    assert "pycmore does not know the type of a tag" not in said


# A number that grows. In the light theme, the longest number of 32 bits needs 168 pixels.


def widths(fill: Callable[[], object]) -> tuple[list[int], list[str]]:
    """Return the widths of the objects of *fill*, and the warnings without their file and line."""
    hmi = Panel(PANEL_7IN, PLANT_LIGHT)

    def build() -> None:
        with hmi, Screen(1, "Test", title_bar=False):
            fill()

    found = report(build)
    assert found.errors == ()
    # The first object is the page.
    objects: Any = hmi.screens[0].objects[1:]
    for obj in objects:
        assert refused(obj, WORD, LONG, COUNT) == []
    texts = [text.split("LayoutWarning: ")[-1] for text in found.warnings]
    return [obj.rect.width for obj in objects], texts


@pytest.mark.parametrize("tag", [LONG, "Long"])
def test_a_growing_number_gets_the_width_of_its_longest_value(tag: Any) -> None:
    def fill() -> None:
        with row():
            numeric_display("N", tag=tag, grow=1)
            for n in range(2):
                text(f"T{n}", grow=2)

    # The row has 768 pixels, and 736 without its gaps. An equal share would be 147.
    assert widths(fill) == ([168, 284, 284], [])


def test_a_row_of_growing_numbers_that_need_more_than_it_has_is_too_long() -> None:
    def fill() -> None:
        with row():
            text("A", width=600)
            numeric_display("N", tag=LONG, grow=1)

    found, (warning,) = widths(fill)

    assert found == [600, 200]
    assert "needs 816 pixels of width and has 768." in warning


@pytest.mark.parametrize("tag", [LONG, "Long"])
@pytest.mark.parametrize("add", [numeric_display, numeric_entry])
@pytest.mark.parametrize(
    "container",
    [
        lambda: column(width=100),
        lambda: column(at=(0, 0, 100, 200)),
        lambda: row(width=100),
        lambda: grid(["100px", 1]),
        lambda: group("G", width=100),
    ],
    ids=["column", "at", "row", "grid", "group"],
)
def test_a_growing_number_extends_past_a_narrow_container(
    container: Any, add: Any, tag: Any
) -> None:
    def fill() -> None:
        with container():
            add("N", tag=tag, grow=1)

    found, warned = widths(fill)

    assert found[-1] in (168, 200)
    assert any(re.search(r"needs \d+ pixels of width and (.* )?has \d+\.", text) for text in warned)


def test_a_growing_thumbwheel_gets_the_width_of_its_digits() -> None:
    def fill() -> None:
        with row():
            text("A", width=680)
            thumbwheel("B", tag=COUNT, grow=1)

    found, (warning,) = widths(fill)

    assert found[1] > 72, "the row has 72 pixels left"
    assert "The objects need" in warning


def test_a_row_of_numbers_with_their_own_width_is_only_too_long() -> None:
    def fill() -> None:
        with row():
            for name in "ABCDE":
                numeric_display(name, tag="Long")

    found, (warning,) = widths(fill)

    assert found == [200] * 5
    assert "needs 1064 pixels of width and has 768." in warning


ADVICE = "If you pass Panel(tags=...), the Tag or digits=, the number can be narrower."


@pytest.mark.parametrize(
    ("options", "advised"),
    [
        ({"tag": "Word"}, True),
        ({"tag": WORD}, False),
        ({"tag": "Word", "digits": 5}, False),
        ({"tag": "Word", "settings": {"total_digits": 5}}, False),
    ],
)
def test_a_row_that_is_too_long_says_that_the_tag_can_help(options: Any, advised: bool) -> None:
    def fill() -> None:
        with row():
            for n in range(4):
                text(f"T{n}", width=100)
            for n in range(2):
                numeric_display(f"N{n}", grow=1, **options)

    # The numbers have 288 pixels. Two of 32 bits need 336.
    _, warned = widths(fill)
    assert [ADVICE in text for text in warned] == [True] * advised


@pytest.mark.parametrize(
    ("before", "options"),
    [
        pytest.param(900, {"grow": 1}, id="other objects are too wide"),
        pytest.param(600, {"width": 168}, id="the caller gave the least width"),
    ],
)
def test_a_row_that_no_tag_would_shorten_does_not_name_the_tag(before: int, options: Any) -> None:
    def fill() -> None:
        with row():
            text("A", width=before)
            numeric_display("N", tag="Long", **options)

    _, (warning,) = widths(fill)
    assert "needs" in warning and ADVICE not in warning


def test_a_width_in_at_that_is_too_small_is_an_error() -> None:
    (problem,) = problems(lambda: numeric_display("N", tag=LONG, at=(0, 0, 100, 96)))

    assert "Make it at least 168 pixels wide" in problem


SCALES = [slider, bar, gauge]


def scale_of(add: Any, tag: Any, **options: Any) -> tuple[list[str], tuple[str, ...]]:
    """Return the numbers that the preview draws next to the scale, and the warnings of the panel."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", LayoutWarning)
        with Panel(PANEL_7IN) as hmi, Screen(1, "Test", title_bar=False):
            add("Pressure", tag=tag, **options)
    picture = to_svg(hmi.screens[0], PANEL_7IN)
    numbers = re.findall(r">(-?[\d.]+)</text>", picture)
    return sorted(set(numbers), key=float), hmi.warnings


@pytest.mark.parametrize("add", SCALES)
@pytest.mark.parametrize(
    ("tag", "options", "ends"),
    [
        # For one decimal and a range of 0 to 100 in the file, C-more 9.03 showed 0.0 to 10.0. For these
        # calls, the file has a range of 0 to 1000, or of 0 to 10000 for two decimals.
        (WORD, {}, ("0", "100")),
        (WORD, {"digits": 3}, ("0", "100")),
        (WORD, {"decimals": 1}, ("0.0", "100.0")),
        (WORD, {"digits": 5, "decimals": 2}, ("0.00", "100.00")),
        (FLOAT, {"decimals": 1}, ("0.0", "100.0")),
        (FLOAT, {"digits": 4, "decimals": 1}, ("0.0", "100.0")),
        (FLOAT, {"decimals": 1, "settings": {"display.shown": False}}, ("0.0", "100.0")),
    ],
)
def test_the_preview_shows_the_scale_that_c_more_showed(
    add: Any, tag: Tag, options: Any, ends: tuple[str, str]
) -> None:
    numbers, found = scale_of(add, tag, limits=(0, 100), **options)

    assert (numbers[0], numbers[-1]) == ends
    assert found == ()


@pytest.mark.parametrize("add", SCALES)
def test_a_scale_with_a_point_does_not_need_the_data_type_of_its_tag(add: Any) -> None:
    numbers, warned = scale_of(add, "Pressure", limits=(0, 10), decimals=1)

    assert (numbers[-1], warned) == ("10.0", ())
    by_setting = {"display.fractional_digits": 1}
    assert scale_of(add, "P", limits=(0, 10), settings=by_setting) == (numbers, ())
    assert scale_of(add, "Pressure", limits=(0, 1.5), decimals=1)[1] == ()
    assert scale_of(add, "Pressure", limits=(0, 10))[1] == ()
    # Another argument of the call can have the tag with its type.
    shown_by = when(Tag("Pressure", TagDataType.SIGNED_INT_16), ">", 3)
    numbers, warned = scale_of(add, "Pressure", limits=(0, 10), decimals=1, visible=shown_by)
    assert numbers[-1] == "10.0"
    (warning,) = warned
    assert "means 0.3" in warning


@pytest.mark.parametrize("add", SCALES)
@pytest.mark.parametrize(
    ("tag", "limits", "options", "message"),
    [
        (WORD, (0, 1000), {"digits": 3}, "digits is 3. The numbers from 0 to 1000 need 4 digits."),
        (FLOAT, (0, 100), {"digits": 4, "decimals": 2}, "need 5 digits. Leave out decimals"),
        (WORD, (1.5, 8), {}, "range.minimum is 1.5.*holds whole numbers"),
        (WORD, (1.25, 8), {"decimals": 1}, "range.minimum is 1.25, and decimals is 1. Raise"),
        (WORD, (0, 10), {"digits": 2, "decimals": 3}, "decimals is 3. It must be at most digits"),
        (WORD, (0, 10), {"decimals": 8}, "decimals is 8. The most is 7."),
        (WORD, (0, 10), {"digits": 6}, "digits is 6.*at most 5 digits. Leave out digits."),
        # C-more 9.03 showed 0 to 100 here, and not 0.0 to 10.0.
        (
            WORD,
            (0, 100),
            {"decimals": 1, "settings": {"display.shown": False}},
            "C-more shows its scale without a point. Leave out decimals",
        ),
    ],
)
def test_a_scale_that_would_show_wrong_numbers_is_an_error(
    add: Any, tag: Tag, limits: Any, options: Any, message: str
) -> None:
    (problem,) = problems(lambda: add("Pressure", tag=tag, limits=limits, **options))

    assert re.search(message, problem), problem


@pytest.mark.parametrize("add", SCALES)
@pytest.mark.parametrize(
    ("limits", "options", "message"),
    [
        ((0, 3000), {"digits": 3}, "The numbers from 0 to 3000 need 4 digits."),
        ((0, 1.5), {"decimals": 0}, "decimals is 0."),
    ],
)
def test_numbers_that_are_wrong_for_every_type_need_no_known_type(
    add: Any, limits: Any, options: Any, message: str
) -> None:
    (problem,) = problems(lambda: add("Pressure", tag="Pressure", limits=limits, **options))

    assert (
        "pycmore does not know the data type of 'Pressure', but the numbers are wrong for "
        in problem
    )
    assert "For Floating_PT_32: " in problem and message in problem
    # One type is enough to accept the call, such as Floating_PT_32 for a limit with a point.
    assert scale_of(add, "Pressure", limits=(0, 1.5))[1] == ()
    assert scale_of(add, "Pressure", limits=(0, 100000))[1] == ()


def test_limits_that_no_type_can_hold_are_an_error() -> None:
    (problem,) = problems(lambda: numeric_entry("N", tag="N", limits=(0, 5_000_000_000)))

    assert "the numbers are wrong for every type" in problem and "at most 7 digits" in problem


@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_EA3_4IN], ids=["CM5", "Micro"])
@pytest.mark.parametrize("part", ["prefix", "suffix"])
def test_a_line_break_or_a_tab_next_to_a_number_gives_a_warning(part: str, size: PanelSize) -> None:
    """In C-more's simulator, a line break put the number on two lines, and a tab was a space."""

    def fill(text: str, add: Any) -> None:
        with Panel(size, tags=[Tag("Speed", TagDataType.SIGNED_INT_16)]), Screen(1, "One"):
            add("N", tag="Speed", width=300, settings={part: text})

    for add in (numeric_display, numeric_entry):
        for ending, what in (
            ("a\nb", "a line break"),
            ("a\r\nb", "a line break"),
            ("a\tb", "a tab"),
        ):
            errors, (warning,) = report(partial(fill, ending, add))
            assert not errors
            assert f"has {what} in its {part}. " in warning
        assert report(partial(fill, "a b", add)) == ((), ())


def test_more_decimals_than_a_scale_can_have_is_an_error() -> None:
    def fill(places: int) -> None:
        with (
            Panel(PANEL_7IN, tags=[Tag("Level", TagDataType.FLOATING_PT_32)]),
            Screen(1, title_bar=False),
        ):
            for add in (gauge, bar, slider):
                add("L", tag="Level", limits=(0, 1), settings={"display.fractional_digits": places})

    found = report(lambda: fill(8)).errors
    assert len(found) == 3
    assert all("display.fractional_digits is 8. Pass at most 7." in each for each in found)


@pytest.mark.parametrize("char", ["1", "\u20ac"])
def test_a_bold_koyo_character_counts_its_extra_pixel_once(char: str) -> None:
    plain, bold = (Lines((char,), Font("KOYO16x16LO", 12, bold=bold)) for bold in (False, True))
    assert bold.number_width(char, micro=True) == plain.number_width(char, micro=True) + 1
