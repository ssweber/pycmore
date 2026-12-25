"""Tests for `pycmore.events` and `pycmore.colors`."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from pycmore import (
    AlarmAction,
    Color,
    Event,
    Tag,
    TagTrigger,
    TriggerDataType,
    TriggerState,
    format_events_all_xls,
    format_events_xls,
    read_events_all_xls,
    read_events_xls,
    write_events_xls,
)
from pycmore._xls import Cell, read_text_xls, read_xls, write_xls
from pycmore.events import COLUMNS, _rows

from . import ea9_tables
from .event_candidates import build_candidate_events

FIXTURES = Path(__file__).parent / "fixtures" / "cmore" / "v9.03"
SIMPLE = FIXTURES / "fixture_events_simple.XLS"
SAMPLE = FIXTURES / "EvtMgr_simple.XLS"
EA9 = FIXTURES.parents[1] / "cmore-ea9" / "v6.80"


def _tag(event: Event) -> TagTrigger:
    """Return the trigger of a Simple-layout event, which is always a `TagTrigger`."""
    assert isinstance(event.trigger, TagTrigger)
    return event.trigger


def _alarm(event: Event) -> AlarmAction:
    """Return the Alarm action of a Simple-layout event."""
    assert event.alarm is not None
    return event.alarm


# The values come from the fixture README ("Events"), not from the file.
FIXTURE_EVENTS = [
    Event(
        number=1,
        name='Pump fault, "A"',
        trigger=TagTrigger('Bit "Q"', "D", "ON", 0, 4294967295),
        actions=[
            AlarmAction(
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
            )
        ],
    ),
    Event(
        number=2,
        name="Überdrehzahl",
        trigger=TagTrigger("Speed SP", "S16", "Outside", -120, 1500),
        actions=[
            AlarmAction(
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
            )
        ],
    ),
    Event(
        number=3,
        name="Timer done; idle",
        trigger=TagTrigger("Timer Done", "D", "OFF", 0, 4294967295),
        actions=[
            AlarmAction(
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
            )
        ],
    ),
    Event(
        number=4,
        name="Zähler im Fenster",
        trigger=TagTrigger("Total Count", "S32", "Range", -7000, 65000),
        actions=[
            AlarmAction(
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
            )
        ],
    ),
]


def test_field_mapping() -> None:
    events = read_events_xls(SIMPLE)

    assert list(events.values()) == FIXTURE_EVENTS
    assert list(events) == [e.number for e in FIXTURE_EVENTS]
    assert _tag(events[2]).data_type is TriggerDataType.SIGNED_INT_16
    assert _tag(events[2]).state is TriggerState.OUTSIDE_RANGE


def test_sample_project_export_reads() -> None:
    events = list(read_events_xls(SAMPLE).values())

    assert [e.name for e in events] == [
        "First Alarm Events",
        "Second Alarm Events",
        "Thrid Alarm",
        "Fourth",
    ]
    assert _alarm(events[0]).texts[0] == "alarm #1 occured at <!<12H:MM:SS>!> on <!<dd-mmm-yy>!>"
    assert _alarm(events[0]).back_color == Color.from_cmore(-527616)
    assert _alarm(events[2]).text_color == Color(255, 255, 255)
    assert _tag(events[2]).limit_max == 0


@pytest.mark.parametrize("fixture", [SIMPLE, SAMPLE])
def test_write_reproduces_the_rows_cmore_wrote(fixture: Path, tmp_path: Path) -> None:
    out = tmp_path / "out.xls"

    events = read_events_xls(fixture)

    assert write_events_xls(str(out), events) == len(events)

    assert read_xls(out) == read_xls(fixture)
    assert format_events_xls(events) == out.read_bytes()


def test_header_is_the_fixture_header() -> None:
    assert list(COLUMNS) == read_xls(SIMPLE)[1][0]


def test_candidate_round_trip(tmp_path: Path) -> None:
    candidate = build_candidate_events()
    out = tmp_path / "candidate.xls"

    write_events_xls(out, candidate)

    assert list(read_events_xls(out).values()) == candidate


def test_candidate_holds_cases_that_no_fixture_holds() -> None:
    candidate = build_candidate_events()

    assert any(len(t) == 64 for e in candidate for t in _alarm(e).texts)  # C-more's limit
    assert any(t == "" for e in candidate for t in _alarm(e).texts)
    assert any("," in e.name and '"' in e.name for e in candidate)
    assert any(not e.name.isascii() for e in candidate)
    assert all(e not in FIXTURE_EVENTS for e in candidate)


def test_no_events_round_trip(tmp_path: Path) -> None:
    out = tmp_path / "none.xls"

    assert write_events_xls(out, []) == 0

    assert read_events_xls(out) == {}
    assert len(read_xls(out)[1]) == 2 + 3 + 1


def test_rows_have_framing() -> None:
    rows = _rows(FIXTURE_EVENTS[:1])

    assert rows[1][0] == "_DO NOT MODIFY THIS ROW_"
    assert rows[1][14:] == ["*" * 256] * 17
    assert rows[3:6] == [[""] * 31] * 3
    assert rows[6] == ["End Of Record (DO NOT MODIFY THIS ROW)"] + [""] * 30


def test_reader_rejects_a_non_events_sheet(tmp_path: Path) -> None:
    out = tmp_path / "x.xls"
    write_xls(out, "Other", _rows([]))

    with pytest.raises(ValueError, match="sheet"):
        read_events_xls(out)


def test_reader_names_the_row_and_column_of_a_bad_cell(tmp_path: Path) -> None:
    rows = _rows(FIXTURE_EVENTS[:1])
    rows[2][COLUMNS.index("Log")] = "Yes"
    out = tmp_path / "bad.xls"
    write_xls(out, "EventMgr", rows)

    with pytest.raises(ValueError, match=r"row 3: column Log holds 'Yes'"):
        read_events_xls(out)


def test_reader_rejects_a_number_cell(tmp_path: Path) -> None:
    rows: list[list[Cell]] = [list(row) for row in _rows(FIXTURE_EVENTS[:1])]
    rows[2][COLUMNS.index("EventNo")] = 1
    out = tmp_path / "bad.xls"
    write_xls(out, "EventMgr", rows)

    with pytest.raises(ValueError, match="Cell A3 of sheet 'EventMgr'.*holds 1, not text"):
        read_events_xls(out)


def test_reader_rejects_a_date_time_cell(tmp_path: Path) -> None:
    rows = _rows(FIXTURE_EVENTS[:1])
    rows[2][COLUMNS.index("StartTime")] = "08:00"
    out = tmp_path / "bad.xls"
    write_xls(out, "EventMgr", rows)

    with pytest.raises(ValueError, match="StartTime"):
        read_events_xls(out)


def test_alarm_action_pads_short_texts() -> None:
    action = AlarmAction(texts=["a"])

    assert action.texts == ("a",) + ("",) * 8
    assert action == AlarmAction(texts=("a",) + ("",) * 8)
    hash(action)


def test_alarm_action_rejects_ten_texts_and_a_single_string() -> None:
    with pytest.raises(ValueError, match="9 languages"):
        AlarmAction(texts=("a",) * 10)
    with pytest.raises(TypeError, match="nine strings"):
        AlarmAction(texts="abc")
    with pytest.raises(TypeError, match="language 2"):
        AlarmAction(texts=("a", 2))  # ty: ignore[invalid-argument-type]


def test_writers_reject_a_repeated_event_number(tmp_path: Path) -> None:
    events = [FIXTURE_EVENTS[0], replace(FIXTURE_EVENTS[1], number=1)]

    with pytest.raises(ValueError, match="Two Event records have the number 1"):
        format_events_xls(events)
    with pytest.raises(ValueError, match="the number 1"):
        write_events_xls(tmp_path / "dup.xls", events)
    assert not (tmp_path / "dup.xls").exists()


def test_reader_rejects_a_repeated_event_number(tmp_path: Path) -> None:
    rows = _rows(FIXTURE_EVENTS[:1])
    rows.insert(3, list(rows[2]))
    out = tmp_path / "dup.xls"
    write_xls(out, "EventMgr", rows)

    with pytest.raises(ValueError, match=r"dup\.xls row 4: EventNo 1 is on an earlier row"):
        read_events_xls(out)


@pytest.mark.parametrize(("column", "value"), [("TagDataType", "F64"), ("AlarmState", "Equal")])
def test_reader_rejects_an_unknown_trigger_value(tmp_path: Path, column: str, value: str) -> None:
    rows = _rows(FIXTURE_EVENTS[:1])
    rows[2][COLUMNS.index(column)] = value
    out = tmp_path / "bad.xls"
    write_xls(out, "EventMgr", rows)

    with pytest.raises(ValueError, match=rf"bad\.xls row 3: .*'{value}'.*pycmore knows only"):
        read_events_xls(out)


def test_trigger_accepts_the_enums_or_their_text() -> None:
    trigger = TagTrigger("T", "S16", "Range", 1, 2)

    assert trigger == TagTrigger(
        "T", TriggerDataType.SIGNED_INT_16, TriggerState.INSIDE_RANGE, 1, 2
    )
    assert trigger.state is TriggerState.INSIDE_RANGE


@pytest.mark.parametrize(
    ("data_type", "expected"),
    [
        ("Discrete", TriggerDataType.DISCRETE),
        ("Signed_int_16", TriggerDataType.SIGNED_INT_16),
        ("Signed_int_32", TriggerDataType.SIGNED_INT_32),
        ("Unsigned_int_16", TriggerDataType.UNSIGNED_INT_16),
        ("Unsigned_int_32", TriggerDataType.UNSIGNED_INT_32),
        ("BCD_int_16", TriggerDataType.BCD_INT_16),
        ("BCD_int_32", TriggerDataType.BCD_INT_32),
        ("Floating_PT_32", TriggerDataType.FLOATING_PT_32),
        ("Ascii_String", TriggerDataType.ASCII_STRING),
    ],
)
def test_trigger_for_tag_derives_the_data_type(data_type: str, expected: TriggerDataType) -> None:
    trigger = TagTrigger.for_tag(Tag("Speed", data_type), "Outside", -5, 5)

    assert trigger == TagTrigger("Speed", expected, TriggerState.OUTSIDE_RANGE, -5, 5)


def test_trigger_for_tag_matches_the_fixture_triggers() -> None:
    tags = {
        'Bit "Q"': Tag('Bit "Q"', "Discrete"),
        "Speed SP": Tag("Speed SP", "Signed_int_16"),
        "Timer Done": Tag("Timer Done", "Discrete"),
        "Total Count": Tag("Total Count", "Signed_int_32"),
    }
    for event in FIXTURE_EVENTS:
        t = _tag(event)
        tag = tags[t.tag_name]
        assert TagTrigger.for_tag(tag, t.state, t.limit_min, t.limit_max) == t


def test_trigger_for_tag_rejects_what_is_not_a_tag() -> None:
    with pytest.raises(TypeError, match="Pass a Tag"):
        TagTrigger.for_tag("Level")  # ty: ignore[invalid-argument-type]


@pytest.mark.parametrize(
    ("limit", "cell"), [(1e-05, "0.00001"), (2.0, "2.0"), (1e20, "100000000000000000000.0")]
)
def test_writer_writes_a_float_limit_in_decimal_digits(
    tmp_path: Path, limit: float, cell: str
) -> None:
    event = Event(1, "n", TagTrigger("Level", "F32", "Range", limit, 3e20))
    out = tmp_path / "out.xls"

    write_events_xls(out, [event])

    assert read_events_xls(out)[1] == event
    assert type(_tag(read_events_xls(out)[1]).limit_min) is float
    assert read_text_xls(out)[1][2][5] == cell


def test_trigger_holds_a_float_limit_and_refuses_an_infinite_one() -> None:
    assert TagTrigger("Level", "F32", "Range", -1.5, 2.5).limit_min == -1.5
    with pytest.raises(ValueError, match="finite"):
        TagTrigger("Level", "F32", "Range", float("inf"))


@pytest.mark.parametrize(
    "build",
    [
        lambda: Event("1", "n", TagTrigger("T")),  # ty: ignore[invalid-argument-type]
        lambda: Event(1, "n", "T"),  # ty: ignore[invalid-argument-type]
        lambda: TagTrigger("T", limit_min="1"),  # ty: ignore[invalid-argument-type]
        lambda: TagTrigger("T", limit_max=True),
        lambda: AlarmAction(enabled=1),  # ty: ignore[invalid-argument-type]
        lambda: AlarmAction(text_color=-1),  # ty: ignore[invalid-argument-type]
    ],
)
def test_dataclasses_check_types(build) -> None:  # noqa: ANN001
    with pytest.raises(TypeError):
        build()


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


def test_reader_reads_a_decimal_limit_as_a_float(tmp_path: Path) -> None:
    rows = _rows(FIXTURE_EVENTS[:1])
    rows[2][COLUMNS.index("LimitMin")] = "-1.5"
    out = tmp_path / "float.xls"
    write_xls(out, "EventMgr", rows)

    assert _tag(next(iter(read_events_xls(out).values()))).limit_min == -1.5


@pytest.mark.parametrize("text", ["1,5", "nan", ""])
def test_reader_says_a_limit_is_not_a_number(tmp_path: Path, text: str) -> None:
    rows = _rows(FIXTURE_EVENTS[:1])
    rows[2][COLUMNS.index("LimitMin")] = text
    out = tmp_path / "bad.xls"
    write_xls(out, "EventMgr", rows)

    with pytest.raises(ValueError, match=f"LimitMin holds '{text}', not a number"):
        read_events_xls(out)


def test_reader_rejects_a_row_after_the_first_empty_row(tmp_path: Path) -> None:
    rows = _rows(FIXTURE_EVENTS[:1])
    rows[4][0] = "stray"
    out = tmp_path / "bad.xls"
    write_xls(out, "EventMgr", rows)

    with pytest.raises(ValueError, match="row 5: this row follows an empty row"):
        read_events_xls(out)


# ---------------------------------------------------------------------------- colors of the EA9 palette


def test_reader_returns_the_palette_colors_of_a_file_from_the_ea9_editor() -> None:
    _, rows = read_text_xls(EA9 / "events-simple.XLS")
    columns = [COLUMNS.index(c) for c in ("AlarmTextColor", "AlarmBackColor")]
    assert [rows[2][column] for column in columns] == ["0", "24"]
    assert read_events_xls(EA9 / "events-simple.XLS") == {1: ea9_tables.EVENT}
    assert read_events_all_xls(EA9 / "events-all.XLS") == {1: ea9_tables.EVENT}


def _with_colors(*pairs: tuple[int, int]) -> list[Event]:
    """Return an event for each pair, with the text color and the back color that it names."""
    return [
        replace(
            FIXTURE_EVENTS[0],
            number=number,
            actions=(AlarmAction(("Text",), text_color=text, back_color=back),),
        )
        for number, pair in enumerate(pairs, start=1)
        for text, back in [map(Color.from_cmore, pair)]
    ]


@pytest.mark.parametrize(
    ("write", "read"),
    [(format_events_xls, read_events_xls), (format_events_all_xls, read_events_all_xls)],
)
def test_one_argb_color_makes_every_color_argb(tmp_path: Path, write, read) -> None:
    out = tmp_path / "events.xls"
    for pairs in ([(0, 24), (0, -1)], [(0, 128)], [(-16777216, 127)]):
        events = _with_colors(*pairs)
        out.write_bytes(write(events))
        assert list(read(out).values()) == events


@pytest.mark.parametrize(
    ("write", "read"),
    [(format_events_xls, read_events_xls), (format_events_all_xls, read_events_all_xls)],
)
def test_writer_refuses_events_that_the_reader_would_take_for_ea9(
    tmp_path: Path, write, read
) -> None:
    events = _with_colors((0, 24), (127, 15))
    with pytest.raises(ValueError, match="colors of the EA9 palette"):
        write(events)
    out = tmp_path / "events.xls"
    out.write_bytes(write(events, check_limits=False))
    alarms = [event.alarm for event in read(out).values()]
    assert [a.back_color for a in alarms] == [ea9_tables.YELLOW, Color(255, 255, 255)]
