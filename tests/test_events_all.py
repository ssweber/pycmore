"""Tests for the All layout of `pycmore.events`, and the limits of both event writers."""

from __future__ import annotations

from dataclasses import replace
from datetime import time
from pathlib import Path

import pytest

from pycmore import (
    LANGUAGE_COUNT,
    AlarmAction,
    BacklightAction,
    Color,
    Event,
    FTPAction,
    MailAction,
    MathAction,
    MessageBoxAction,
    MessageBoxIcon,
    ScheduleTrigger,
    ScreenCaptureAction,
    ScreenChangeAction,
    ScreenTrigger,
    SoundAction,
    SpecialScreen,
    TagAction,
    TagCombinationTrigger,
    TagCopyAction,
    TagTrigger,
    ValueFormat,
    Weekday,
    format_events_all_xls,
    format_events_xls,
    read_events_all_xls,
    read_events_xls,
    write_events_all_xls,
    write_events_xls,
)
from pycmore._xls import Cell, read_xls, write_xls
from pycmore.events import ALL_COLUMNS, Action, Trigger, _all_rows

from . import event_all_candidates
from .event_all_candidates import build_candidate_events_all
from .test_events import FIXTURE_EVENTS

FIXTURES = Path(__file__).parent / "fixtures" / "cmore" / "v9.03"
ALL = FIXTURES / "fixture_events_all.XLS"
SAMPLE_ALL = FIXTURES / "EvtMgr_all.XLS"
MAIL = FIXTURES / "events-all" / "mail_import_export.XLS"


def _languages(*texts: str) -> tuple[str, ...]:
    return texts + ("",) * (LANGUAGE_COUNT - len(texts))


def _sample_alarm(text: str, colors: tuple[int, int], **flags: bool) -> AlarmAction:
    """Return an Alarm action of the sample project, which shows it in the list and banner."""
    return AlarmAction(
        texts=_languages(text),
        show_in_list=True,
        show_banner=True,
        text_color=Color.from_cmore(colors[0]),
        back_color=Color.from_cmore(colors[1]),
        **flags,
    )


def _c(number: int) -> TagTrigger:
    return TagTrigger(f"C{number}", "D", "ON", 0, 0)


# The events of the Event Manager sample project, as its dialogs show them.
SAMPLE_EVENTS = [
    Event(
        1,
        "First Alarm Events",
        _c(1),
        [
            _sample_alarm(
                "alarm #1 occured at <!<12H:MM:SS>!> on <!<dd-mmm-yy>!>",
                (-16777216, -527616),
                require_confirmation=True,
                text_blink=True,
                back_blink=True,
            )
        ],
    ),
    Event(
        2,
        "Second Alarm Events",
        _c(2),
        [
            _sample_alarm("Alarm #2", (-16777216, -3750970)),
            SoundAction("beep_ADC002.wav<1>", 2),
            MessageBoxAction(
                MessageBoxIcon.ERROR,
                _languages("Example of a Pop-up Message Box"),
                _languages(
                    "Tag data can be included in the message box; like this: <!<Numeric> "
                    '(Tag Name="SYS TIME MM", Display Data Type=Unsigned Decimal, '
                    'Justify=Leading Zeros, Use 1000 Separator=FALSE, Left Format="", '
                    'Right Format="", Auto Check=FALSE, Total Digits=2, Fractional Digits=0)!>'
                ),
            ),
        ],
    ),
    Event(
        3,
        "Thrid Alarm",
        _c(3),
        [
            ScreenCaptureAction(0, "current screen.jpg", 60),
            TagAction("EXAMPLE DATA TAG", "U16", True, "42", ValueFormat.UNSIGNED_DECIMAL),
            _sample_alarm('Alarm #3, "Example Data Tag" is now set to "42"', (-1, -7077888)),
        ],
    ),
    Event(
        4,
        "Fourth",
        _c(4),
        [_sample_alarm("Alarm #4", (-16777216, -539706), back_blink=True), ScreenChangeAction(2)],
    ),
    Event(
        5,
        "Event Only #5",
        _c(5),
        [
            TagCopyAction("EXAMPLE DATA TAG", "U16", "EXAMPLE DATA TAG2", "U16"),
            SoundAction("LIB/Default Items/SpeakerTest.wav<2>", 1),
        ],
    ),
    Event(
        6,
        "Entering Screen 4",
        ScreenTrigger(4, "Opened"),
        [TagAction("EXAMPLE DATA TAG", "U16", True, "95", "Unsigned Decimal")],
    ),
    Event(
        7,
        "Event #6",
        _c(6),
        [
            MessageBoxAction(
                "EXCLAMATION",
                _languages("Non-Alarm Message Box"),
                _languages("Pop-up boxes to prompt operators at anytime"),
            )
        ],
    ),
    Event(
        8,
        "Every Minute",
        ScheduleTrigger(tuple(Weekday), time(0, 0), time(23, 59), True, 0, 1),
        [SoundAction("LIB/Default Items/beep_ADC0005.wav<3>", 1)],
    ),
    Event(9, "Event #8", _c(8), [ScreenChangeAction(3)]),
]


# ---------------------------------------------------------------------------- field mapping


def test_field_mapping_of_the_fixture() -> None:
    """The fixture's events are those of the Simple fixture. Event 4 adds a Sound action."""
    events = read_events_all_xls(ALL)

    expected = [
        *FIXTURE_EVENTS[:3],
        replace(FIXTURE_EVENTS[3], actions=[*FIXTURE_EVENTS[3].actions, SoundAction("", 1)]),
    ]
    assert list(events.values()) == expected


def test_field_mapping_of_the_sample_project() -> None:
    assert list(read_events_all_xls(SAMPLE_ALL).values()) == SAMPLE_EVENTS


def test_mail_action_after_an_import_and_export() -> None:
    """C-more exported these after it imported them into a project with an address book."""
    events = read_events_all_xls(MAIL)

    assert [e.actions for e in events.values()] == [
        (MailAction(address, _languages("Mail title"), _languages("Mail body")),)
        for address in ("No.1", "No.2", "No.1,No.2")
    ]


@pytest.mark.parametrize("fixture", [ALL, SAMPLE_ALL, MAIL], ids=lambda p: p.name)
def test_write_reproduces_the_rows_cmore_wrote(fixture: Path, tmp_path: Path) -> None:
    out = tmp_path / "out.xls"

    write_events_all_xls(out, read_events_all_xls(fixture))

    assert read_xls(out) == read_xls(fixture)


def test_the_all_layout_keeps_the_events_of_a_simple_file(tmp_path: Path) -> None:
    simple = read_events_xls(FIXTURES / "fixture_events_simple.XLS")
    out = tmp_path / "all.xls"

    # Event 4 of the Simple file shows only its unchecked Alarm action. C-more refuses an
    # event with no checked action, so the writer needs check_limits off.
    write_events_all_xls(out, simple, check_limits=False)

    assert read_events_all_xls(out) == simple


# ---------------------------------------------------------------------------- round trips


def test_candidate_round_trip(tmp_path: Path) -> None:
    candidate = build_candidate_events_all()
    out = tmp_path / "candidate.xls"

    write_events_all_xls(out, candidate)

    assert list(read_events_all_xls(out).values()) == candidate


def test_candidate_holds_every_type_but_mail_and_ftp() -> None:
    candidate = build_candidate_events_all()
    types = {type(e.trigger) for e in candidate} | {type(a) for e in candidate for a in e.actions}
    assert types == {
        TagTrigger,
        ScheduleTrigger,
        ScreenTrigger,
        TagCombinationTrigger,
        AlarmAction,
        TagAction,
        TagCopyAction,
        SoundAction,
        ScreenCaptureAction,
        BacklightAction,
        ScreenChangeAction,
        MessageBoxAction,
        MathAction,
    }
    assert any(len(e.actions) > 9 for e in candidate)
    assert any(not a.enabled for e in candidate for a in e.actions)


def test_mail_and_ftp_actions_round_trip_with_check_limits_off(tmp_path: Path) -> None:
    actions = [
        MailAction("No.1,No.2", _languages("T"), _languages("M", "", "M3"), "file.csv", False),
        FTPAction("No.2", "Log Message of Message Database"),
    ]
    events = [Event(1, "Mail and FTP", TagTrigger("T"), actions)]
    out = tmp_path / "out.xls"

    # The writer refuses an FTP action unless check_limits is off.
    write_events_all_xls(out, events, check_limits=False)

    assert list(read_events_all_xls(out).values()) == events


def test_no_events_round_trip(tmp_path: Path) -> None:
    out = tmp_path / "none.xls"

    assert write_events_all_xls(out, []) == 0
    assert read_events_all_xls(out) == {}


# ---------------------------------------------------------------------------- the rows


def test_rows_match_the_fixture_schema() -> None:
    fixture = read_xls(ALL)[1]
    rows = _all_rows([])

    assert rows[0] == list(ALL_COLUMNS)
    assert rows[:17] == [[str(c) for c in row] for row in fixture[:17]]


def test_times_are_padded_to_eight_characters() -> None:
    event = Event(1, "t", ScheduleTrigger(["MON"], time(8, 5), time(17, 45)), [SoundAction()])
    row = _all_rows([event])[17]

    assert row[3:12] == ["", "", "", "", "", "MON", "8:05    ", "17:45   ", "False"]


def test_combination_row_numbers_its_tags() -> None:
    trigger = TagCombinationTrigger(3, [TagTrigger("A"), TagTrigger("B"), TagTrigger("C")])
    row = _all_rows([Event(1, "c", trigger, [SoundAction()])])[17]

    assert row[3:5] == ["3", "3"]
    assert row[5:10] == ["A", "D", "ON", "0", "4294967295"]
    assert row[20:] == [""] * 6


def _write(path: Path, rows: list[list[Cell]]) -> Path:
    write_xls(path, "EventMgr", rows)
    return path


def _candidate_rows() -> list[list[Cell]]:
    return [list(row) for row in _all_rows(build_candidate_events_all())]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda rows: rows[17].__setitem__(0, "101"), "not <event>-<step>"),
        (lambda rows: rows[18].__setitem__(0, "101-02"), "out of order"),
        (lambda rows: rows[17].__setitem__(1, "Alarm"), "step 00 is the trigger"),
        (lambda rows: rows[18].__setitem__(1, "EventTag"), "is a trigger"),
        (lambda rows: rows[18].__setitem__(1, "Fax"), "not a type"),
        (lambda rows: rows[18].__setitem__(2, "Yes"), "not True or False"),
        (lambda rows: rows[4].__setitem__(1, "Nope"), "schema row"),
        (lambda rows: rows[17].__setitem__(25, "x"), "Field23"),
    ],
)
def test_reader_names_what_is_wrong(tmp_path: Path, change, message: str) -> None:  # noqa: ANN001
    rows = _candidate_rows()
    change(rows)

    with pytest.raises(ValueError, match=message):
        read_events_all_xls(_write(tmp_path / "bad.xls", rows))


def test_reader_rejects_an_event_on_earlier_rows(tmp_path: Path) -> None:
    rows = _candidate_rows()
    rows.insert(-4, list(rows[17]))

    with pytest.raises(ValueError, match="event 101 is on earlier rows"):
        read_events_all_xls(_write(tmp_path / "bad.xls", rows))


def test_reader_rejects_the_simple_layout() -> None:
    with pytest.raises(ValueError, match="All layout"):
        read_events_all_xls(FIXTURES / "fixture_events_simple.XLS")


# ---------------------------------------------------------------------------- dataclasses


def test_event_holds_actions_that_the_all_writer_refuses() -> None:
    first = AlarmAction(_languages("first"))
    event = Event(1, "n", TagTrigger("T"), [first, SoundAction(), AlarmAction()])

    assert event.alarm is first
    assert Event(2, "n", TagTrigger("T"), []).actions == ()


def test_event_refuses_100_actions() -> None:
    with pytest.raises(ValueError, match="100 actions"):
        Event(1, "n", TagTrigger("T"), [TagAction("T")] * 100)


def test_event_refuses_a_trigger_or_action_of_another_type() -> None:
    with pytest.raises(TypeError, match="Pass a TagTrigger"):
        Event(1, "n", SoundAction())  # ty: ignore[invalid-argument-type]
    with pytest.raises(TypeError, match="is not an action"):
        Event(1, "n", TagTrigger("T"), [TagTrigger("T")])  # ty: ignore[invalid-argument-type]


@pytest.mark.parametrize(
    ("build", "message"),
    [
        (lambda: Event(-1, "n", TagTrigger("T")), "Event: number is -1"),
        (lambda: ScreenTrigger(-1), "ScreenTrigger: screen_number is -1"),
        (lambda: ScreenChangeAction(-1), "ScreenChangeAction: screen is -1"),
        (lambda: ScreenCaptureAction(-1), "ScreenCaptureAction: screen_number is -1"),
    ],
)
def test_constructors_refuse_a_negative_number(build, message: str) -> None:  # noqa: ANN001
    with pytest.raises(ValueError, match=message):
        build()


def test_schedule_sorts_its_days() -> None:
    assert ScheduleTrigger(["SAT", Weekday.MONDAY, "SAT"]).days == (
        Weekday.MONDAY,
        Weekday.SATURDAY,
    )
    assert ScheduleTrigger([]).days == ()
    with pytest.raises(ValueError, match="hours and minutes"):
        ScheduleTrigger(start_time=time(1, 2, 3))


def test_combination_holds_one_to_four_tags() -> None:
    assert TagCombinationTrigger(12, [TagTrigger("T")]).combination == 12
    for count in (0, 5):
        with pytest.raises(ValueError, match="Pass 1 to 4"):
            TagCombinationTrigger(1, [TagTrigger("T")] * count)


@pytest.mark.parametrize(
    "build",
    [
        lambda: TagAction("T", value_format="Floating PT"),
        lambda: MathAction("T", "1", "F32"),
        lambda: ScreenChangeAction("Next Screen"),
        lambda: MessageBoxAction("WARNING"),
    ],
)
def test_actions_refuse_a_text_that_is_not_a_member(build) -> None:  # noqa: ANN001
    with pytest.raises(ValueError, match="pycmore knows only the values"):
        build()


@pytest.mark.parametrize(
    "build",
    [
        lambda: TagAction("T", on="ON"),  # ty: ignore[invalid-argument-type]
        lambda: ScreenCaptureAction(quality="60"),  # ty: ignore[invalid-argument-type]
        lambda: ScreenChangeAction(True),
        lambda: BacklightAction(on=1),  # ty: ignore[invalid-argument-type]
        lambda: MailAction(address=1),  # ty: ignore[invalid-argument-type]
        lambda: ScheduleTrigger(start_time="8:00"),  # ty: ignore[invalid-argument-type]
    ],
)
def test_actions_check_types(build) -> None:  # noqa: ANN001
    with pytest.raises((TypeError, ValueError)):
        build()


def test_screen_change_keeps_a_number_or_a_special_screen() -> None:
    assert ScreenChangeAction(5).screen == 5
    assert ScreenChangeAction("Previous Screen").screen is SpecialScreen.PREVIOUS


# ---------------------------------------------------------------------------- limits


def _event(number: int = 1, name: str = "n", text: str = "t") -> Event:
    return Event(number, name, TagTrigger("T"), [AlarmAction(_languages("x", text))])


def _actions(*actions: Action, number: int = 1) -> Event:
    return Event(number, "n", TagTrigger("T"), actions)


def _triggered(trigger: Trigger) -> Event:
    return Event(1, "n", trigger, [SoundAction()])


_TEXT_65 = (
    _event(text="b" * 65),
    "Event 1: Text2 has 65 characters. C-more refuses more than 64",
)
_SIMPLE_LIMITS = [
    (_event(number=1000), "Event 1000: the number is above 999"),
    (_event(name="a" * 41), "Event 1: name has 41 characters. C-more refuses more than 40"),
    _TEXT_65,
]
_ALL_LIMITS = [
    _TEXT_65,
    (
        _actions(*[TagAction("T")] * 17),
        "Event 1: it has 17 actions. C-more imports the first 16 and drops the rest",
    ),
    *[
        (
            _actions(action, TagAction("T"), action),
            f"Event 1: it has 2 actions of type {type(action).__name__}. C-more imports the first",
        )
        for action in (
            AlarmAction(),
            SoundAction(),
            ScreenCaptureAction(),
            BacklightAction(),
            ScreenChangeAction(),
        )
    ],
    (_actions(), "Event 1: it has no checked action"),
    (_actions(SoundAction(enabled=False)), "Event 1: it has no checked action"),
    (_actions(SoundAction(repeat=11)), "a SoundAction repeats 11 times. C-more accepts 0 to 10"),
    (_actions(SoundAction(repeat=-1)), "a SoundAction repeats -1 times"),
    (_actions(FTPAction()), "Event 1: it has an FTPAction"),
    (_triggered(ScheduleTrigger([])), "Event 1: the trigger has no day"),
    (
        _triggered(TagCombinationTrigger(1, [TagTrigger("T")])),
        "the trigger combines 1 tag. C-more refuses fewer than 2",
    ),
    *[
        (
            _triggered(TagCombinationTrigger(combination, [TagTrigger("T")] * count)),
            f"combination is {combination}. For {count} tags C-more accepts",
        )
        for count, combination in ((2, 0), (2, 3), (3, 2), (3, 7), (4, 6), (4, 12))
    ],
]


@pytest.mark.parametrize(
    ("writer", "event", "message"),
    [(write_events_xls, *case) for case in _SIMPLE_LIMITS]
    + [(write_events_all_xls, *case) for case in _ALL_LIMITS],
)
def test_writers_refuse_a_value_past_a_limit(
    tmp_path: Path,
    writer,  # noqa: ANN001
    event: Event,
    message: str,
) -> None:
    out = tmp_path / "out.xls"

    with pytest.raises(ValueError, match=message):
        writer(out, [event])
    assert not out.exists()
    assert writer(out, [event], check_limits=False) == 1


@pytest.mark.parametrize("formatter", [format_events_xls, format_events_all_xls])
def test_formatters_count_an_alarm_text_outside_its_embedded_values(formatter) -> None:  # noqa: ANN001
    text = "a" * 60 + '<!<Numeric> (Tag Name="Speed SP")!>'

    assert formatter([_event(text=text)])
    with pytest.raises(ValueError, match="Text2 has 65 characters outside its embedded values"):
        formatter([_event(text=text + "bbbbb")])


def test_simple_formatter_accepts_the_limits() -> None:
    assert format_events_xls([_event(number=999, name="a" * 40, text="b" * 64)])


def test_all_formatter_accepts_what_the_all_import_accepted() -> None:
    events = [
        _event(number=0),
        _event(number=1000, name="a" * 60, text="b" * 64),
        _actions(*[TagAction("T")] * 15, AlarmAction(), number=2),
        _actions(
            *[TagAction("T"), MessageBoxAction(), TagCopyAction("T", "D", "U", "D")] * 2, number=3
        ),
    ]

    assert format_events_all_xls(events, check_limits=True)


def test_limit_candidates_need_check_limits_off() -> None:
    with pytest.raises(ValueError, match="17 actions"):
        format_events_all_xls(event_all_candidates.build_limit_events_all())
