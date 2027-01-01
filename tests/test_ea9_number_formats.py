"""Check the setting Data Type of an entry and a display, and what pycmore says about numbers on an EA9 panel.

Without the setting, the simulator of the EA9 editor 6.80 shows 12.5 as 1.3 and writes 125 for 12.5.
"""

from __future__ import annotations

import sys
import warnings
from collections.abc import Callable, Iterable
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9._container import format_container, parse_container
from pycmore.ea9._number_formats import DATATYPE
from pycmore.ea9._records import ObjectRecord, Property, format_screen, parse_project, parse_screen
from pycmore.ea9._script import made_script
from pycmore.ea9.kinds.numbers import number_text
from pycmore.screens import (
    PANEL_7IN,
    PANEL_EA9_6IN,
    PANEL_EA9_7IN,
    PANEL_EA9_8IN,
    PANEL_EA9_10IN,
    PANEL_EA9_12IN,
    PANEL_EA9_15IN,
    Panel,
    Screen,
    numeric_display,
    numeric_entry,
    read_ea9,
    text_display,
    trend,
    write_ea9,
)
from pycmore.tags import Tag, TagDataType

from .ea9_reports import report, whole_texts

T = TagDataType
FORMATS = {
    T.SIGNED_INT_16: 0,
    T.SIGNED_INT_32: 0,
    T.UNSIGNED_INT_16: None,
    T.UNSIGNED_INT_32: None,
    T.BCD_INT_16: 4,
    T.BCD_INT_32: 4,
    T.FLOATING_PT_32: 5,
}
WHOLE, FLOAT, OTHER = (
    Tag("Whole", T.SIGNED_INT_16),
    Tag("Float", T.FLOATING_PT_32),
    Tag("Other", T.FLOATING_PT_32),
)
writes_tags = pytest.mark.skipif(sys.platform != "win32", reason="write_ea9 needs Jet for tags")


def written(path: Path, fill: Callable[[], object], tags: Iterable[Tag]) -> Any:
    """Write a project with the objects of *fill*, and return its last record."""
    with Panel(PANEL_EA9_7IN, tags=tags) as hmi, Screen(1, "Main", title_bar=False):
        fill()
    write_ea9(path, hmi)
    return parse_project(path.read_bytes()).screens[0].objects[-1]


def data_types(record: Any) -> list[object]:
    return [item.value for item in record.properties if item.id == DATATYPE]


@writes_tags
@pytest.mark.parametrize("add", [numeric_display, numeric_entry])
@pytest.mark.parametrize(("data_type", "expected"), FORMATS.items())
def test_the_file_has_the_data_type_of_the_tag(
    tmp_path: Path, add: Any, data_type: T, expected: int | None
) -> None:
    path, tag = tmp_path / "a.eap9", Tag("N", data_type)
    record = written(path, lambda: add("N", tag=tag), [tag])

    assert data_types(record) == ([] if expected is None else [expected])
    # A user does not see the setting that pycmore adds.
    project: Any = read_ea9(path)
    assert project.losses == ()
    assert project.screens[0].objects[-1].extra == ()
    assert "extra" not in made_script(project, exact=False).text


@writes_tags
def test_the_reader_says_that_the_writer_adds_a_missing_data_type(tmp_path: Path) -> None:
    """pycmore 0.3.0 wrote files without the setting."""
    path = tmp_path / "a.eap9"
    written(path, lambda: numeric_display("N", tag=FLOAT), [FLOAT])
    container = parse_container(path.read_bytes())
    screen = parse_screen(container.screens[0])
    *others, last = screen.objects
    assert isinstance(last, ObjectRecord)
    kept = tuple(item for item in last.properties if item.id != DATATYPE)
    old = replace(screen, objects=(*others, replace(last, properties=kept)))
    path.write_bytes(format_container(replace(container, screens=(format_screen(old),))))

    project: Any = read_ea9(path)
    (loss,) = project.losses
    assert (loss.kind, loss.setting, loss.value, loss.note) == (
        "NumericDisplay",
        "DATATYPE",
        None,
        True,
    )
    assert loss.reason == "write_ea9 writes 5, the number for the data type of the tag."
    write_ea9(path, project.screens, project.tags)
    assert data_types(parse_project(path.read_bytes()).screens[0].objects[-1]) == [5]
    assert read_ea9(path).losses == ()


@writes_tags
def test_the_reader_says_what_c_more_shows_or_writes_wrong(tmp_path: Path) -> None:
    path, bcd = tmp_path / "a.eap9", Tag("Mode", TagDataType.BCD_INT_16)

    def fill() -> None:
        text_display("Mode", tag=bcd, states={1: "a", 60: "b", 96: "c"})
        settings: Any = {"use_display_tag": True, "display_tag": WHOLE}
        numeric_entry("N", tag=FLOAT, decimals=1, settings=settings)
        numeric_display("Right", tag=WHOLE)

    written(path, fill, [bcd, FLOAT, WHOLE])
    states, entry = read_ea9(path).losses
    assert (states.kind, entry.kind) == ("MultiStateIndicator", "NumericEntry")
    assert states.note and "it shows the state 96 for 60." in states.reason
    assert entry.note and "only one of its two tags is of the type Floating_PT_32" in entry.reason


@writes_tags
def test_a_display_tag_decides_the_data_type(tmp_path: Path) -> None:
    settings: Any = {"use_display_tag": True, "display_tag": "Other"}
    tags = [FLOAT, OTHER]
    record = written(
        tmp_path / "a.eap9", lambda: numeric_entry("N", tag="Float", settings=settings), tags
    )
    assert data_types(record) == [5]
    whole = [Tag("Other", T.SIGNED_INT_16), Tag("Count", T.UNSIGNED_INT_16)]
    record = written(
        tmp_path / "b.eap9", lambda: numeric_entry("N", tag="Count", settings=settings), whole
    )
    assert data_types(record) == [0]


@writes_tags
def test_the_data_type_of_the_caller_stays(tmp_path: Path) -> None:
    tag = Tag("N", T.UNSIGNED_INT_16)
    with Panel(PANEL_EA9_7IN, tags=[tag]) as hmi, Screen(1, "Main", title_bar=False):
        numeric_display("N", tag=tag)
    (screen,) = hmi.screens
    obj = replace(screen.objects[-1], extra=(Property(DATATYPE, 3),))
    write_ea9(tmp_path / "a.eap9", [replace(screen, objects=(obj,))], hmi.tags)
    (record,) = parse_project((tmp_path / "a.eap9").read_bytes()).screens[0].objects
    assert data_types(record) == [3]


# What pycmore says about a number on an EA9 panel


def test_the_ea9_panels_and_no_others_are_marked() -> None:
    sizes = (
        PANEL_EA9_6IN,
        PANEL_EA9_7IN,
        PANEL_EA9_8IN,
        PANEL_EA9_10IN,
        PANEL_EA9_12IN,
        PANEL_EA9_15IN,
    )
    assert all(size.ea9 and size.portrait.ea9 for size in sizes)
    assert not PANEL_7IN.ea9
    assert PANEL_7IN == PANEL_EA9_7IN


@pytest.mark.parametrize(
    ("value", "data_type", "places", "cm5", "ea9"),
    [
        (12345, T.UNSIGNED_INT_16, 0, "####", "2345"),
        (-12345, T.SIGNED_INT_16, 0, "####", "-2345"),
        (12345, T.UNSIGNED_INT_16, 1, "####", "234.5"),
        (1234, T.UNSIGNED_INT_16, 0, "1234", "1234"),
        (12345, T.FLOATING_PT_32, 0, "1e+04", "1e+04"),
    ],
)
def test_a_number_that_is_too_long_shows_as_the_simulators_showed_it(
    value: int, data_type: T, places: int, cm5: str, ea9: str
) -> None:
    for is_ea9, expected in ((False, cm5), (True, ea9)):
        shown = number_text(Fraction(value), data_type, 4, places, None, micro=False, ea9=is_ea9)
        assert shown.strip() == expected


@pytest.mark.parametrize(
    ("value", "digits", "places", "expected"),
    [
        # As the simulator of an EA3-T4CL showed a Signed_int_16 tag.
        (32767, 5, 5, ".32767"),
        (-32768, 5, 5, "-.32768"),
        (5, 5, 5, ".00005"),
        (32767, 7, 6, "0.032767"),
        # Nobody has measured this one.
        (5, 5, 3, "0.005"),
    ],
)
def test_a_c_more_micro_shows_no_zero_that_it_has_no_digit_for(
    value: int, digits: int, places: int, expected: str
) -> None:
    shown = number_text(Fraction(value), T.SIGNED_INT_16, digits, places, None, micro=True)
    assert shown == expected


@pytest.mark.parametrize(
    ("size", "sees", "long"),
    [
        (PANEL_7IN, "sees ##", "as #### or"),
        (PANEL_EA9_7IN, "sees only the last 2 digits", "without its first digits or"),
    ],
    ids=["cm5", "ea9"],
)
def test_the_warning_about_digits_says_what_the_panel_shows(
    size: Any, sees: str, long: str
) -> None:
    with warnings.catch_warnings(record=True) as found:
        warnings.simplefilter("always")
        with Panel(size, tags=[WHOLE]), Screen(1, "Main"):
            numeric_display("N", tag="Whole", digits=2)
    assert sees in " ".join(whole_texts(found))
    with warnings.catch_warnings(), Panel(size, tags=[WHOLE]) as hmi:
        warnings.simplefilter("ignore")
        with Screen(1, "Main"):
            for name in "AB":  # Two of them have a table.
                numeric_display(name, tag="Whole", digits=2)
    assert long in hmi.warnings[0]


def test_a_trend_without_scroll_buttons_stays_in_the_past_only_after_pause_on_an_ea9_panel() -> (
    None
):
    def said(**buttons: bool) -> str:
        settings: Any = {f"buttons.{name}": value for name, value in buttons.items()}

        def fill() -> None:
            with Panel(PANEL_EA9_7IN), Screen(1, "Main"):
                trend("L", tag="Level", limits=(0, 100), settings=settings)

        return " ".join(report(fill).warnings)

    assert "brings back the present" not in said(scroll=False)
    assert "stay in the past after Pause" in said(scroll=False, pause=True)
