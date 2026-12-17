"""Tests for `pycmore.events` and `pycmore.colors`."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from pycmore import (
    AlarmAction,
    Color,
    Event,
    TagTrigger,
    read_events_xls,
    write_events_xls,
)
from pycmore._xls import Cell, read_xls, write_xls
from pycmore.events import COLUMNS, format_events_rows

from .event_candidates import build_candidate_events

FIXTURES = Path(__file__).parent / "fixtures" / "cmore" / "v9.03"
SIMPLE = FIXTURES / "fixture_events_simple.XLS"
SAMPLE = FIXTURES / "EvtMgr_simple.XLS"

# The values come from the fixture README ("Events"), not from the file.
FIXTURE_EVENTS = [
    Event(
        number=1,
        name='Pump fault, "A"',
        trigger=TagTrigger('Bit "Q"', "D", "ON", 0, 4294967295),
        alarm=AlarmAction(
            texts=("Pump fault", "Pumpenstörung") + ("",) * 7,
            enabled=True,
            show_in_list=True,
            require_confirmation=True,
            save_to_sd=False,
            show_banner=True,
            text_color=Color(255, 0, 0),
            back_color=Color(255, 255, 0),
            text_blink=True,
            back_blink=False,
        ),
    ),
    Event(
        number=2,
        name="Überdrehzahl",
        trigger=TagTrigger("Speed SP", "S16", "Outside", -120, 1500),
        alarm=AlarmAction(
            texts=("Speed out of range", "Drehzahl außerhalb") + ("",) * 7,
            enabled=True,
            show_in_list=False,
            require_confirmation=False,
            save_to_sd=False,
            show_banner=True,
            text_color=Color(0, 127, 255),
            back_color=Color(0, 255, 0),
            text_blink=False,
            back_blink=True,
        ),
    ),
    Event(
        number=3,
        name="Timer done; idle",
        trigger=TagTrigger("Timer Done", "D", "OFF", 0, 4294967295),
        alarm=AlarmAction(
            texts=("Timer done, no German text",) + ("",) * 8,
            enabled=True,
            show_in_list=True,
            require_confirmation=False,
            save_to_sd=True,
            show_banner=False,
            text_color=Color(0, 0, 0),
            back_color=Color.from_cmore(-3750970),
            text_blink=False,
            back_blink=False,
        ),
    ),
    Event(
        number=4,
        name="Zähler im Fenster",
        trigger=TagTrigger("Total Count", "S32", "Range", -7000, 65000),
        alarm=AlarmAction(
            texts=(
                "Count inside window",
                "Zählerstand im Fenster",
                "Compteur dans la fenêtre",
                "Contador dentro de la ventana",
                "Conteggio nella finestra",
                "Teller binnen venster",
                "Contagem dentro da janela",
                "Räknare inom fönstret",
                "Licznik w oknie",
            ),
            enabled=False,
            show_in_list=False,
            require_confirmation=True,
            save_to_sd=False,
            show_banner=True,
            text_color=Color(0, 0, 0),
            back_color=Color.from_cmore(-3750970),
            text_blink=False,
            back_blink=False,
        ),
    ),
]


def test_field_mapping() -> None:
    assert read_events_xls(SIMPLE) == FIXTURE_EVENTS


def test_sample_project_export_reads() -> None:
    events = read_events_xls(SAMPLE)

    assert [e.name for e in events] == [
        "First Alarm Events",
        "Second Alarm Events",
        "Thrid Alarm",
        "Fourth",
    ]
    assert events[0].alarm.texts[0] == "alarm #1 occured at <!<12H:MM:SS>!> on <!<dd-mmm-yy>!>"
    assert events[0].alarm.back_color == Color.from_cmore(-527616)
    assert events[2].alarm.text_color == Color(255, 255, 255)
    assert events[2].trigger.limit_max == 0


@pytest.mark.parametrize("fixture", [SIMPLE, SAMPLE])
def test_write_reproduces_the_rows_cmore_wrote(fixture: Path, tmp_path: Path) -> None:
    out = tmp_path / "out.xls"

    write_events_xls(out, read_events_xls(fixture))

    assert read_xls(out) == read_xls(fixture)


def test_header_is_the_fixture_header() -> None:
    assert list(COLUMNS) == read_xls(SIMPLE)[1][0]


def test_candidate_round_trip(tmp_path: Path) -> None:
    candidate = build_candidate_events()
    out = tmp_path / "candidate.xls"

    write_events_xls(out, candidate)

    assert read_events_xls(out) == candidate


def test_candidate_holds_cases_that_no_fixture_holds() -> None:
    candidate = build_candidate_events()

    assert any(len(t) == 256 for e in candidate for t in e.alarm.texts)
    assert any(t == "" for e in candidate for t in e.alarm.texts)
    assert any("," in e.name and '"' in e.name for e in candidate)
    assert any(not e.name.isascii() for e in candidate)
    assert all(e not in FIXTURE_EVENTS for e in candidate)


def test_no_events_round_trip(tmp_path: Path) -> None:
    out = tmp_path / "none.xls"

    write_events_xls(out, [])

    assert read_events_xls(out) == []
    assert len(read_xls(out)[1]) == 2 + 3 + 1


def test_rows_have_framing() -> None:
    rows = format_events_rows(FIXTURE_EVENTS[:1])

    assert rows[1][0] == "_DO NOT MODIFY THIS ROW_"
    assert rows[1][14:] == ["*" * 256] * 17
    assert rows[3:6] == [[""] * 31] * 3
    assert rows[6] == ["End Of Record (DO NOT MODIFY THIS ROW)"] + [""] * 30


def test_reader_rejects_a_non_events_sheet(tmp_path: Path) -> None:
    out = tmp_path / "x.xls"
    write_xls(out, "Other", format_events_rows([]))

    with pytest.raises(ValueError, match="sheet"):
        read_events_xls(out)


def test_reader_names_the_row_and_column_of_a_bad_cell(tmp_path: Path) -> None:
    rows = format_events_rows(FIXTURE_EVENTS[:1])
    rows[2][COLUMNS.index("Log")] = "Yes"
    out = tmp_path / "bad.xls"
    write_xls(out, "EventMgr", rows)

    with pytest.raises(ValueError, match=r"row 3: column Log holds 'Yes'"):
        read_events_xls(out)


def test_reader_rejects_a_number_cell(tmp_path: Path) -> None:
    rows: list[list[Cell]] = [list(row) for row in format_events_rows(FIXTURE_EVENTS[:1])]
    rows[2][COLUMNS.index("EventNo")] = 1
    out = tmp_path / "bad.xls"
    write_xls(out, "EventMgr", rows)

    with pytest.raises(ValueError, match="Cell A3 of sheet 'EventMgr'.*holds 1, not text"):
        read_events_xls(out)


def test_reader_rejects_a_date_time_cell(tmp_path: Path) -> None:
    rows = format_events_rows(FIXTURE_EVENTS[:1])
    rows[2][COLUMNS.index("StartTime")] = "08:00"
    out = tmp_path / "bad.xls"
    write_xls(out, "EventMgr", rows)

    with pytest.raises(ValueError, match="StartTime"):
        read_events_xls(out)


def test_alarm_action_needs_nine_texts() -> None:
    with pytest.raises(ValueError, match="9 languages"):
        AlarmAction(texts=("a",))


def test_events_are_frozen() -> None:
    with pytest.raises(AttributeError):
        FIXTURE_EVENTS[0].number = 9  # ty: ignore[invalid-assignment]
    assert replace(FIXTURE_EVENTS[0], number=9).number == 9


# ---------------------------------------------------------------------------- Color


@pytest.mark.parametrize(
    ("value", "argb"),
    [
        (-16777216, (255, 0, 0, 0)),
        (-1, (255, 255, 255, 255)),
        (-65536, (255, 255, 0, 0)),
        (-256, (255, 255, 255, 0)),
        (-16744449, (255, 0, 127, 255)),
        (0, (0, 0, 0, 0)),
        (2**31 - 1, (127, 255, 255, 255)),
        (-(2**31), (128, 0, 0, 0)),
    ],
)
def test_color_converts_both_ways(value: int, argb: tuple[int, int, int, int]) -> None:
    color = Color.from_cmore(value)

    assert (color.alpha, color.red, color.green, color.blue) == argb
    assert color.to_cmore() == value


def test_color_rgb() -> None:
    assert Color.from_cmore(-16744449).rgb == (0, 127, 255)


@pytest.mark.parametrize("value", [2**31, -(2**31) - 1, True, 1.5])
def test_color_rejects_a_value_that_is_not_int32(value: object) -> None:
    with pytest.raises(ValueError, match="C-more color"):
        Color.from_cmore(value)  # ty: ignore[invalid-argument-type]


def test_color_rejects_a_channel_out_of_range() -> None:
    with pytest.raises(ValueError, match="red"):
        Color(256, 0, 0)


def test_trigger_defaults_are_a_discrete_tag_going_on() -> None:
    assert TagTrigger("T") == TagTrigger("T", "D", "ON", 0, 4294967295)


def test_reader_says_a_decimal_limit_is_not_a_whole_number(tmp_path: Path) -> None:
    rows = format_events_rows(FIXTURE_EVENTS[:1])
    rows[2][COLUMNS.index("LimitMin")] = "1.5"
    out = tmp_path / "bad.xls"
    write_xls(out, "EventMgr", rows)

    with pytest.raises(ValueError, match="LimitMin holds '1.5', not a whole number"):
        read_events_xls(out)


def test_reader_rejects_a_row_after_the_first_empty_row(tmp_path: Path) -> None:
    rows = format_events_rows(FIXTURE_EVENTS[:1])
    rows[4][0] = "stray"
    out = tmp_path / "bad.xls"
    write_xls(out, "EventMgr", rows)

    with pytest.raises(ValueError, match="row 5: this row follows an empty row"):
        read_events_xls(out)
