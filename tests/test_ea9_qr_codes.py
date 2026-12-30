"""Tests of `QR` and `qr`."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import objects
from pycmore.ea9._object import Label, Visibility
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import Condition
from pycmore.ea9.build import (
    CLASSIC,
    MATERIAL_DARK,
    MATERIAL_LIGHT,
    PANEL_4IN,
    PANEL_7IN,
    PLANT_DARK,
    PLANT_LIGHT,
    LayoutError,
    Panel,
    Screen,
    Theme,
    qr,
)
from pycmore.ea9.kinds.qr_codes import QR, QrCorrection
from pycmore.ea9.project import write_ea9
from pycmore.ea9.svg import to_svg

from . import test_ea9_feel as feel
from .ea9_reports import report
from .ea9_types import (
    COMMON,
    LABEL,
    RECT,
    check_field,
    check_fields_are_complete,
    check_round_trip,
    check_settings,
    choices,
)

without_jet = feel.without_jet
URL = "https://example.com/manual"
FIELDS = [
    *COMMON,
    *LABEL,
    ("text", "Words", "General/Source"),
    ("back_color", 105, "General/Back Color"),
    ("back_effect", 18, "General/Back Color effect"),
    ("alignment", 5, "General/Alignment"),
    ("error_correction", 2, "General/Error Correction"),
    ("version", 7, "General/Version"),
    ("mask", 3, "General/Masking Pattern"),
]


def test_every_field_has_a_row() -> None:
    check_fields_are_complete(QR, FIELDS)


@pytest.mark.parametrize(("path", "value", "label"), FIELDS)
def test_a_field_writes_the_property_of_its_label(path: str, value: Any, label: str) -> None:
    check_field(QR, path, value, label)


def test_the_settings_agree_with_the_table() -> None:
    check_settings(QR, {"DISPLAYFRAME", "HIDE", "QR_VERSION_AUTOEXP", "EMBDATAARRAY"})


def test_an_object_reads_back_as_it_was_written() -> None:
    check_round_trip(QR, FIELDS)


def test_a_member_of_an_enum_has_the_number_of_its_label() -> None:
    texts = choices("QR", "General/Error Correction")
    assert {n: text.split()[0].upper() for n, text in texts.items()} == {
        member.value: member.name for member in QrCorrection
    }


def _add(text: Any = URL, theme: Theme = PLANT_LIGHT, size: Any = PANEL_7IN, **more: Any) -> QR:
    with Panel(size, theme) as hmi, Screen(1, "Test", title_bar=False):
        qr(text, **more)
    obj = hmi.screens[0].objects[-1]
    assert isinstance(obj, QR)
    return obj


def _problem(text: Any, **more: Any) -> str:
    with pytest.raises(LayoutError) as caught:
        _add(text, **more)
    (problem,) = caught.value.problems
    return problem


@pytest.mark.parametrize("theme", [PLANT_LIGHT, PLANT_DARK, CLASSIC, MATERIAL_LIGHT, MATERIAL_DARK])
def test_a_code_is_on_white_in_every_theme(theme: Theme) -> None:
    obj = _add(theme=theme, label="Manual", at=(10, 20, 200, 224), name="N", visible="Shown")
    label = theme.label
    assert obj == QR(
        "N",
        Rect(10, 20, 200, 224),
        frame=theme.frame,
        visibility=Visibility(True, "Shown", Condition.EQUAL, 1),
        text=URL,
        back_color=15,
        label=Label(True, "Manual", label.text, label.back, font=theme.with_fonts().label_font),
    )


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("", "Pass the text that the code holds, such as a web address."),
        ("  ", "Pass the text that the code holds, such as a web address."),
        ("https://example.com/ö-ß", "'ö' is not an ASCII character"),
        ("https://example.com/ö", "In a web address, write %C3%B6 for it."),
        ("20 °C", "Write it without this character. In a web address, write %C2%B0 for it."),
        ("a\tb", "It has a tab. C-more leaves out the tab and what comes after it. Use a space."),
        ("x" * 2954, "It has 2954 characters, and a QR code holds at most 2953. Pass a shorter"),
        (None, "text is None"),
        (5, "text is 5"),
    ],
)
def test_a_text_that_c_more_would_show_wrong_is_refused(text: Any, problem: str) -> None:
    assert problem in _problem(text)


def test_a_line_break_counts_as_two_characters() -> None:
    problem = _problem("x" * 2951 + "\ny")
    assert problem.endswith(
        "It has 2954 characters, and a QR code holds at most 2953. Pass a shorter text. A line break "
        "counts as two characters."
    )
    assert "line break" not in _problem("x" * 2954)


def test_half_of_a_surrogate_pair_has_no_code_for_a_web_address() -> None:
    assert _problem("a\ud800b").endswith("Write it without this character.")


def test_a_message_shows_only_the_start_of_a_long_text() -> None:
    problem = _problem("x" * 2954)
    assert f'qr "{"x" * 40}..." at ' in problem
    assert "x" * 41 not in problem


@pytest.mark.parametrize(
    ("settings", "most", "limits"),
    [
        ({"error_correction": "high"}, 1273, "error_correction 'high'"),
        ({"version": 1}, 17, "version 1"),
        (
            {"version": 2, "error_correction": "medium"},
            26,
            "error_correction 'medium' and version 2",
        ),
    ],
)
@pytest.mark.filterwarnings("ignore:.*a phone may not read that")
def test_a_setting_lowers_the_most_characters(settings: Any, most: int, limits: str) -> None:
    assert _add("x" * most, size=PANEL_7IN, settings=settings, at=(0, 0, 480, 480)).text
    problem = _problem("x" * (most + 1), settings=settings)
    assert f"a QR code holds at most {most} with {limits}. Pass a shorter text." in problem


def test_a_text_of_two_languages_is_refused() -> None:
    assert "text is ('A', 'B')" in _problem(("A", "B"))


@pytest.mark.parametrize("size", [PANEL_4IN, PANEL_7IN])
@pytest.mark.parametrize("label", [None, "Manual"])
def test_a_longer_text_gets_a_larger_object(size: Any, label: str | None) -> None:
    sides = []
    for length in (1, 17, 53, 250):
        obj = _add("x" * length, size=size, label=label)
        assert obj._pixels(obj.rect) >= 3
        sides.append(obj.rect.width)
    assert sides == sorted(sides) and sides[0] < sides[-1]


def test_an_object_that_is_too_small_names_the_size_that_it_needs() -> None:
    def fill(width: int, height: int) -> Any:
        return report(lambda: _add(width=width, height=height))

    (error,), _ = fill(30, 32)
    assert "C-more would show an error in place of the code. Make it at least " in error
    width, height = map(int, re.findall(r"at least (\d+) x (\d+) pixels", error)[0])
    assert fill(width - 1, height).errors and fill(width, height - 1).errors

    errors, (warned,) = fill(width, height)
    assert errors == ()
    assert "Each square of its code is 1 pixel wide, and a phone may not read that." in warned
    width, height = map(int, re.findall(r"at least (\d+) x (\d+) pixels", warned)[0])
    (warned,) = fill(width - 1, height).warnings
    assert "is 2 pixels wide" in warned
    assert fill(width, height) == ((), ())


def test_a_dark_color_around_the_code_is_a_warning() -> None:
    errors, (warned,) = report(lambda: _add(settings={"back_color": 0}))
    assert errors == ()
    assert re.search(
        r'qr "https://example.com/manual" has the back_color 0, which is dark\.', warned
    )
    assert report(lambda: _add(settings={"back_color": 12})) == ((), ())


def test_the_preview_is_no_real_code() -> None:
    obj = _add()
    picture = to_svg(objects.Screen(1, "Test", (obj,)), PANEL_7IN)
    # Three corners with three squares each, the page and the frame. A code has hundreds of squares.
    assert picture.count("<rect") < 30
    assert f">{URL}</text>" in picture


@pytest.mark.parametrize(
    ("obj", "problem"),
    [
        (QR("Q", RECT), "text is None. Pass the text that the code holds"),
        (QR("Q", RECT, text="ö"), "is not an ASCII character"),
        (
            QR("Q", Rect(0, 0, 28, 200), text="A"),
            "rect is 28 x 200 pixels. C-more would show an error in place of the code. Make it at least 29 x 29",
        ),
    ],
)
def test_an_object_that_shows_no_code_is_not_written(obj: QR, problem: str, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match=problem):
        write_ea9(tmp_path / "a.eap9", [objects.Screen(1, "One", (obj,))], [])


def test_an_object_that_has_just_enough_room_is_written(tmp_path: Path, without_jet: None) -> None:
    write_ea9(
        tmp_path / "a.eap9",
        [objects.Screen(1, "One", (QR("Q", Rect(0, 0, 29, 29), text="A"),))],
        [],
    )
