"""Tests of the alarms of a C-more Micro project. `tests/test_micro_fields.py` compares them with those of EA1-PGM."""

from __future__ import annotations

import sys
import warnings
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore import Tag, TagDataType
from pycmore.ea9._alarm_file import read_alarm_file
from pycmore.ea9._container import MICRO, format_container, parse_container
from pycmore.ea9._micro_alarms import (
    _HEAD,
    TYPES,
    alarm_problems,
    all_alarms,
    read_alarms,
    tags_with,
)
from pycmore.ea9._source import tag_database
from pycmore.ea9._warned import near
from pycmore.ea9.micro import _DATABASE, _base, read_micro
from pycmore.ea9.move import move_screens
from pycmore.live._project import _QUERIES
from pycmore.screens import (
    PANEL_7IN,
    PANEL_EA3_4IN,
    PANEL_EA3_6IN,
    LayoutWarning,
    MicroAlarm,
    Panel,
    PanelSize,
    Screen,
    numeric_display,
    numeric_entry,
    text,
    when,
    write_micro,
)
from pycmore.tags import CLICK_PROTOCOL, Device

from . import micro_fields as fields
from .ea9_reports import whole_texts

FIXTURES = Path(__file__).parent / "fixtures" / "cmore-micro" / "v4.51"
SAVED = FIXTURES / "alarms.mgp"  # EA1-PGM made its 16 alarms.
windows = pytest.mark.skipif(sys.platform != "win32", reason="The tags need Jet.")
T = TagDataType
TAGS = {
    tag.tag_name: tag
    for tag in (
        *(Tag(kind.value.upper(), kind) for kind in T if kind != T.ASCII_STRING),
        Tag("ASCII_STRING", T.ASCII_STRING, data_count=10),
    )
}
BIT, WORD, BCD = "DISCRETE", "UNSIGNED_INT_16", "BCD_INT_16"
ON = when(BIT, "==", 1)
FULL = MicroAlarm("Pump fault", ON, ("red", "normal"), beep=True, led="F3")


def _write(path: Path, alarms: Any, tags: Any = TAGS) -> Path:
    with Panel(PANEL_EA3_4IN, tags=tags) as hmi, Screen(1, "Main"):
        text("Pump")
    write_micro(path, hmi, alarms=alarms)
    return path


# Writing


@windows
def test_the_alarms_come_back_in_their_order(tmp_path: Path) -> None:
    alarms = (
        FULL,
        MicroAlarm("", when(WORD, "!=", 0), led="F1"),
        MicroAlarm("Low", when(BCD, "<", 5)),
    )
    project = read_micro(_write(tmp_path / "p.mgp", alarms))
    assert project.alarms == alarms
    assert project.losses == ()


@windows
def test_a_project_without_alarms_is_that_of_the_blank_project(tmp_path: Path) -> None:
    files = [
        _write(tmp_path / f"{n}.mgp", alarms).read_bytes() for n, alarms in ((1, None), (2, []))
    ]
    for data in files:
        assert parse_container(data, MICRO).sections[1] == _base(CLICK_PROTOCOL).sections[1]
    assert read_micro(tmp_path / "1.mgp").alarms == ()


@windows
def test_a_tag_that_only_an_alarm_uses_is_in_the_project(tmp_path: Path) -> None:
    fault = Tag("Fault", T.DISCRETE, "C5", Device("click"))
    alarms = [MicroAlarm("A", when(fault, "==", 1)), MicroAlarm("B", when(fault, "==", 0), "red")]
    path = _write(tmp_path / "p.mgp", alarms)
    project = read_micro(path)
    # The project has the name in capitals.
    assert project.tags["FAULT"] == replace(fault, tag_name="FAULT")
    assert [alarm.condition.tag for alarm in project.alarms] == ["FAULT", "FAULT"]
    with tag_database(parse_container(path.read_bytes(), MICRO).sections[_DATABASE]) as database:
        rows = database.query(_QUERIES["Tag"]).dicts()
    uses = {row["TagName"]: row["Ref"] for row in rows if row["TagName"] in ("FAULT", BIT)}
    assert uses == {"FAULT": 2, BIT: 0}


@pytest.mark.parametrize(
    ("condition", "same"),
    [
        (when(BIT, "==", True), when(BIT, "==", 1)),
        (when(BIT, "!=", 1), when(BIT, "==", 0)),
        (when(BIT, ">", 0), when(BIT, "==", 1)),
        (when(BIT), when(BIT, "==", 1)),
        (when(WORD, ">=", 90.0), when(WORD, ">=", 90)),
    ],
    ids=repr,
)
@windows
def test_a_condition_can_be_written_in_another_way(
    tmp_path: Path, condition: Any, same: Any
) -> None:
    project = read_micro(_write(tmp_path / "p.mgp", [MicroAlarm("A", condition)]))
    assert project.alarms == (MicroAlarm("A", same),)


@windows
def test_a_number_of_a_tag_with_decimals_gets_a_warning(tmp_path: Path) -> None:
    def write(number: int) -> list[str]:
        with Panel(PANEL_EA3_4IN, tags=TAGS) as hmi, Screen(1, "Main"):
            numeric_entry("Level", tag=WORD, decimals=1, limits=(0, 100))
        with warnings.catch_warnings(record=True) as given:
            warnings.simplefilter("always")
            alarm = MicroAlarm("Tank full", when(WORD, ">=", number))
            write_micro(tmp_path / "p.mgp", hmi, alarms=[alarm])
        assert all(each.category is LayoutWarning for each in given)
        assert all(each.filename.endswith(f"at {near(__file__)}") for each in given)
        return whole_texts(given)

    (warning,) = write(90)
    assert warning.startswith("Alarm 'Tank full' uses 90 as a number in the tag 'UNSIGNED_INT_16'.")
    assert "To the operator, that is 9.0" in warning
    assert "If you mean 90.0, pass 900." in warning
    # This one can be right, so the user has to check it.
    (warning,) = write(900)
    assert warning.startswith(
        "1 place uses the number in a tag that the operator reads with decimals."
    )
    assert "Alarm 'Tank full': when('UNSIGNED_INT_16', '>=', 900) means 90.0" in warning


@windows
@pytest.mark.parametrize(
    ("size", "room"),
    [
        (PANEL_EA3_4IN, 53),
        (PANEL_EA3_4IN.portrait, 34),
        (PANEL_EA3_6IN, 53),
        (PANEL_EA3_6IN.portrait, 40),
    ],
)
def test_a_text_that_the_panel_cuts_off_gets_a_warning(
    size: PanelSize, room: int, tmp_path: Path
) -> None:
    with Panel(size, tags=TAGS) as hmi, Screen(1, "Main"):
        numeric_display("Level", tag=WORD)
    for length in (22, room, room + 1, 128):
        whole = ("The pump in the cellar has a fault. " * 8)[:length]
        with warnings.catch_warnings(record=True) as given:
            warnings.simplefilter("always")
            write_micro(tmp_path / "p.mgp", hmi, alarms=[MicroAlarm(whole, when(BIT, "==", 1))])
        assert [alarm.text for alarm in read_micro(tmp_path / "p.mgp").alarms] == [whole]
        said = whole_texts(given)
        assert len(said) == (length > room), said
        if said:
            assert f"The operator sees only the first {room}: {whole[:room]!r}." in said[0]


# What is wrong

NONE: Any = None
BAD: list[tuple[Callable[[], Any], str]] = [
    (lambda: replace(FULL, text="x" * 129), "its text has 129 characters"),
    (lambda: replace(FULL, text="90 °C"), "printable ASCII"),
    (lambda: replace(FULL, text="a\nb"), "printable ASCII"),
    (lambda: replace(FULL, text=NONE), "Pass a string"),
    (lambda: replace(FULL, condition=NONE), "Pass a comparison"),
    (lambda: replace(FULL, condition=BIT), "such as when('Pump_Fault', '==', 1)"),
    (lambda: replace(FULL, condition=when(5)), "must be a tag"),
    (lambda: replace(FULL, condition=when(BIT, "=", 1)), "The comparison must be one of ==, !="),
    (lambda: replace(FULL, condition=when(WORD, "==", True)), "its number is True"),
    (lambda: replace(FULL, condition=when(WORD, "==", NONE)), "its number is None"),
    (lambda: replace(FULL, condition=when("discrete", "==", 1)), "Did you mean 'DISCRETE'?"),
    (lambda: replace(FULL, condition=when(WORD, ">", 65535)), "never true"),
    (lambda: replace(FULL, condition=when(WORD, ">=", 0)), "always true"),
    (lambda: replace(FULL, condition=when(WORD, "==", -5)), "never true"),
    (lambda: replace(FULL, condition=when(BCD, "==", 10000)), "holds 0 to 9999"),
    (lambda: replace(FULL, condition=when(BIT, "==", 2)), "never true"),
    (lambda: replace(FULL, condition=when(BIT, "<=", 1)), "always true"),
    (lambda: replace(FULL, condition=when(WORD, "==", 0.5)), "Pass a whole number"),
    (lambda: replace(FULL, backlight="white"), "Pass one of normal, blue, red"),
    (lambda: replace(FULL, backlight=16), "Pass one of normal, blue, red"),
    (lambda: replace(FULL, backlight=("red", "white")), "Pass one of normal, blue, red"),
    (lambda: replace(FULL, backlight=["red", "normal"]), "Pass a tuple, such as ('red', 'normal')"),
    (lambda: replace(FULL, backlight=("red",)), "Pass two different colors"),
    (lambda: replace(FULL, backlight=("red", "red")), "Pass two different colors"),
    (lambda: replace(FULL, backlight=("red", "blue", "off")), "Pass two different colors"),
    (lambda: replace(FULL, beep=1), "Pass True or False"),
    (lambda: replace(FULL, led="F6"), "Pass one of F1, F2, F3, F4, F5"),
    (lambda: replace(FULL, led=1), "Pass one of F1, F2, F3, F4, F5"),
    (lambda: MicroAlarm("", ON), "it does nothing"),
]


@pytest.mark.parametrize(("make", "problem"), BAD, ids=[f"{n} {p}" for n, (_, p) in enumerate(BAD)])
def test_a_bad_alarm_is_named(make: Callable[[], Any], problem: str) -> None:
    alarm = make()
    (found,) = alarm_problems([FULL, alarm], TAGS)
    assert problem in found and found.startswith("Alarm 2 ")


@pytest.mark.parametrize("kind", T)
def test_only_the_types_that_ea1_pgm_offers_are_accepted(kind: TagDataType) -> None:
    problems = [*alarm_problems([MicroAlarm("A", when(kind.value.upper(), "==", 1))], TAGS)]
    if kind in TYPES:
        assert problems == []
    else:
        (problem,) = problems
        assert f"is of the type {kind}." in problem
        assert "Let the PLC compare the number" in problem


def test_an_alarm_of_another_machine_is_refused() -> None:
    bare, one, two = (
        Tag(BIT, T.DISCRETE, "C5", Device("click", ip=ip))
        for ip in (None, "192.0.2.10", "192.0.2.20")
    )
    first, second = (replace(FULL, condition=when(tag, "==", 1)) for tag in (one, two))
    assert tags_with({BIT: bare}, [first])[BIT].device == one.device
    for tags, alarms in (({BIT: one}, [second]), ({BIT: bare}, [first, second])):
        with pytest.raises(ValueError, match=r"has device .*192\.0\.2\.20.* has device .*2\.10"):
            tags_with(tags, alarms)


@windows
def test_a_bad_alarm_writes_no_file(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Alarm 1 .*: its text has 256 characters"):
        _write(tmp_path / "p.mgp", [replace(FULL, text="x" * 256)])
    with pytest.raises(ValueError, match="at most 16. Remove 1, or let the PLC combine some."):
        _write(tmp_path / "p.mgp", [FULL] * 17)
    other = Tag(BIT, T.DISCRETE, "C5", Device("click"))
    with pytest.raises(ValueError, match="Alarm 1 .*: Two different tags have the name"):
        _write(tmp_path / "p.mgp", [replace(FULL, condition=when(other, "==", 1))])
    assert not [*tmp_path.iterdir()]


@pytest.mark.parametrize("alarms", [FULL, "Fault", ["Fault"], {1: FULL}, [FULL, None]], ids=repr)
def test_alarms_of_a_wrong_kind(alarms: Any) -> None:
    with pytest.raises(TypeError, match="Pass a |Expected a list of MicroAlarm records, got "):
        all_alarms(alarms)


# Reading

BLANK = _base(CLICK_PROTOCOL).sections[1] or b""
HEAD = BLANK[: -16 * _HEAD.size]
NAMES = {n: name for n, name in enumerate(TAGS, 1)}
NUMBERS = {name: n for n, name in NAMES.items()}


def _record(tag: str = BIT, text: bytes = b"", **values: int) -> bytes:
    """Return a record. A bit that is on is its default, with the text."""
    usual = {"kind": 0, "state": 0xFF, "condition": 0, "actions": 8, "value": 0, "led": 0}
    usual |= {"color": 0, "blink": 0}
    size = values.pop("size", len(text))
    return _HEAD.pack(values.pop("number", NUMBERS[tag]), *(usual | values).values(), size) + text


def _read(*records: bytes, head: bytes = HEAD, blank: bytes = BLANK) -> Any:
    section = head + b"".join(records) + bytes(_HEAD.size) * (16 - len(records))
    return read_alarms(section, blank, NAMES, TAGS)


def test_an_empty_row_between_two_alarms_is_left_out() -> None:
    found = _read(_record(text=b"A"), bytes(_HEAD.size), _record(text=b"B"))
    assert [alarm.text for alarm in found.alarms] == ["A", "B"]
    assert found.losses == [] and found.start == len(HEAD)


@pytest.mark.parametrize(
    ("record", "setting", "value", "reason"),
    [
        (_record(text=b"Old", actions=1), "text", "Old", "Banner Message is off"),
        (_record(actions=1, led=3), "led", "F4", "LED Blink is off"),
        (_record(actions=1, color=2), "backlight", "red", "Backlight is off"),
        (_record(actions=1, color=2, blink=0x81), "backlight", ("red", "blue"), "Backlight is off"),
        (_record(actions=5, color=0, blink=2), "backlight", "red", "Blink is off"),
        (_record(actions=9), "text", "", "Banner Message is on, but it has no text"),
    ],
)
def test_a_value_without_an_effect_is_a_note(
    record: bytes, setting: str, value: Any, reason: str
) -> None:
    found = _read(_record(text=b"First"), record)
    light = "normal" if record[5] & 4 else None
    assert found.alarms[1] == MicroAlarm("", ON, light, beep=True)
    (loss,) = found.losses
    assert loss[:3] == (2, setting, value) and loss.note
    assert reason in loss.reason


@pytest.mark.parametrize(
    ("record", "reason"),
    [
        (_record(text="°C".encode("cp1252")), "printable ASCII"),
        (_record(actions=0), "it does nothing"),
        (_record(text=b"A", actions=12, color=2, blink=0x82), "Pass two different colors"),
        (_record(WORD, b"A", kind=0xFF, condition=5), "always true"),
        (_record("SIGNED_INT_16", b"A", kind=0xFF, value=5), "is of the type Signed_int_16"),
        # The type of the tag changed after the user made the alarm.
        (_record(WORD, b"A"), "compares the state of a bit, and the tag is of the type"),
        (_record(BIT, b"A", kind=0xFF, value=1), "compares a number, and the tag is of the type"),
    ],
)
def test_what_write_micro_would_not_write_again_is_a_loss(record: bytes, reason: str) -> None:
    found = _read(_record(text=b"First"), record)
    assert len(found.alarms) == 2
    (loss,) = found.losses
    assert reason in loss.reason and loss.number == 2 and not loss.note


def test_an_alarm_without_its_tag_is_a_loss() -> None:
    found = _read(_record(text=b"A", number=99), _record(text=b"B"))
    assert [alarm.text for alarm in found.alarms] == ["B"]
    (loss,) = found.losses
    assert loss[:3] == (1, "TagID", 99)
    assert "Row 1 of the Alarm Control Setup is not in alarms" in loss.reason


def test_a_loss_has_the_place_of_the_alarm_in_alarms() -> None:
    found = _read(_record(number=99), bytes(_HEAD.size), _record(text=b"A"), _record(actions=0))
    assert [(loss.number, loss.setting) for loss in found.losses] == [(1, "TagID"), (2, None)]
    assert len(found.alarms) == 2


@pytest.mark.parametrize(
    "record",
    [
        _record(kind=1),
        _record(state=1),
        _record(condition=6),
        _record(actions=16),
        _record(led=5),
        _record(color=8),
        _record(blink=0x88),
        _record(text=b"A", size=2),
    ],
)
def test_pycmore_reads_no_alarm_if_one_has_an_unknown_value(record: bytes) -> None:
    assert _read(_record(text=b"First"), record) is None


def test_the_alarms_are_found_after_a_part_of_another_length() -> None:
    records = [_record(text=b"A"), _record(WORD, b"Long text", kind=0xFF, condition=3, value=258)]
    for head in (HEAD + b"\x05\x00abc", HEAD[:-40], HEAD + bytes(24)):
        found = _read(*records, head=head)
        assert found.start == len(head)
        assert [alarm.text for alarm in found.alarms] == ["A", "Long text"]


def _with_section(path: Path, section: bytes) -> Path:
    file = parse_container(path.read_bytes(), MICRO)
    sections = (file.sections[0], section, *file.sections[2:])
    path.write_bytes(format_container(replace(file, sections=sections), MICRO))
    return path


@windows
def test_the_losses_name_the_row_of_the_alarm(tmp_path: Path) -> None:
    path = _write(tmp_path / "p.mgp", [])
    records = _record(text=b"A") + _record(text=b"\xb0" * 26)
    _with_section(path, HEAD + records + bytes(14 * _HEAD.size))
    project = read_micro(path)
    assert [alarm.text for alarm in project.alarms] == ["A", "°" * 26]
    (loss,) = project.losses
    assert (loss.kind, loss.name, loss.setting) == ("Alarm", "2", None)
    assert "write_micro refuses this alarm: " in loss.reason and "printable ASCII" in loss.reason


@windows
def test_a_change_before_the_alarms_is_a_loss_and_the_alarms_are_read(tmp_path: Path) -> None:
    path = _write(tmp_path / "p.mgp", [FULL])
    section = parse_container(path.read_bytes(), MICRO).sections[1] or b""
    _with_section(path, section[:500] + b"abc" + section[500:])
    project = read_micro(path)
    assert project.alarms == (FULL,)
    assert [loss.kind for loss in project.losses] == ["Section"]


@windows
def test_alarms_that_pycmore_cannot_read_are_a_loss(tmp_path: Path) -> None:
    path = _write(tmp_path / "p.mgp", [])
    _with_section(path, HEAD + _record(actions=16) + bytes(15 * _HEAD.size))
    project = read_micro(path)
    assert project.alarms == ()
    assert "Alarms" in [loss.kind for loss in project.losses]
    moved = move_screens(project, PANEL_7IN)
    assert "Alarms" in [loss.kind for loss in moved.losses]


@windows
def test_move_screens_says_that_the_alarms_need_another_step(tmp_path: Path) -> None:
    alarms = (FULL,)
    moved = move_screens(read_micro(_write(tmp_path / "p.mgp", alarms)), PANEL_7IN)
    assert moved.alarms == alarms
    (loss,) = (loss for loss in moved.losses if loss.kind == "Alarms")
    assert loss.note and "write_events_xls" in loss.reason and "has 1." in loss.reason
    assert "write_events_all_xls, and add a SoundAction()" in loss.reason
    none = move_screens(read_micro(_write(tmp_path / "q.mgp", [])), PANEL_7IN)
    assert "Alarms" not in [loss.kind for loss in none.losses]


# Replacing the alarms of a file


def _with_new_alarms(path: Path, alarms: Any) -> bytes:
    """Return the bytes of the file at *path* with *alarms* instead of its own."""
    return read_alarm_file(path).with_alarms(alarms)[0]


def _replaced(source: Path, target: Path, alarms: Any) -> Path:
    target.write_bytes(_with_new_alarms(source, alarms))
    return target


@windows
@pytest.mark.parametrize("path", sorted(FIXTURES.glob("*.mgp")), ids=lambda path: path.stem)
def test_the_same_alarms_give_the_same_file(path: Path) -> None:
    assert _with_new_alarms(path, read_micro(path).alarms) == path.read_bytes()


@windows
def test_new_alarms_give_the_bytes_that_ea1_pgm_wrote(tmp_path: Path) -> None:
    none = _replaced(SAVED, tmp_path / "none.mgp", [])
    assert read_micro(none).alarms == ()
    assert _with_new_alarms(none, fields.ALARMS["alarms"]) == SAVED.read_bytes()


OLD = fields.ALARMS["alarms"]
SETS = {
    "a longer text": (replace(OLD[0], text="Pump 1 has a fault. " * 6), *OLD[1:]),
    "a shorter text": (*OLD[:7], replace(OLD[7], text="F"), *OLD[8:]),
    "fewer": OLD[3:9],
    "another order": OLD[::-1],
    "one": (MicroAlarm("Late", when("LATE WORD", ">", 7), "blue"),),
    "none": (),
}


@windows
@pytest.mark.parametrize("alarms", SETS.values(), ids=SETS)
def test_only_the_alarms_of_the_file_change(tmp_path: Path, alarms: Any) -> None:
    path = _replaced(SAVED, tmp_path / "p.mgp", alarms)
    old, new = (parse_container(each.read_bytes(), MICRO) for each in (SAVED, path))
    assert new.screens == old.screens
    assert [
        n for n, (a, b) in enumerate(zip(old.sections, new.sections, strict=True)) if a != b
    ] == [1]
    size = len(HEAD)
    assert (new.sections[1] or b"")[:size] == (old.sections[1] or b"")[:size]
    before, after = read_micro(SAVED), read_micro(path)
    assert after.alarms == alarms and after.losses == ()
    assert after.tags == before.tags


@windows
def test_an_alarm_that_did_not_change_keeps_its_bytes_and_its_row(tmp_path: Path) -> None:
    empty = bytes(_HEAD.size)
    # write_micro refuses the first one and would leave out the LED of the third one.
    records = [_record(text=b"90 \xb0C"), empty, _record(text=b"Old", led=3), empty]
    path = _with_section(_write(tmp_path / "p.mgp", []), HEAD + b"".join(records) + empty * 12)
    first, second = read_micro(path).alarms

    def section(alarms: Any) -> bytes:
        return parse_container(_with_new_alarms(path, alarms), MICRO).sections[1] or b""

    changed = [_record(text=b"New"), empty, records[2], empty]
    assert section([MicroAlarm("New", ON), second]) == HEAD + b"".join(changed) + empty * 12
    added = [records[0], records[2], _record(text=b"New")]
    assert section([first, second, MicroAlarm("New", ON)]) == HEAD + b"".join(added) + empty * 13
    with pytest.raises(ValueError, match="Alarm 1 .* printable ASCII"):
        section([replace(first, text="95 \xb0C"), second])


@windows
def test_a_replacement_that_is_not_right_is_refused() -> None:
    alarm = MicroAlarm("A", when("FAULT BIT", "==", 1))
    assert _with_new_alarms(SAVED, [replace(alarm, text="x" * 128)])
    for alarms, problem in (
        ([replace(alarm, text="x" * 129)], "Alarm 1 .* has 129 characters. .* only 128"),
        ([alarm] * 17, "at most 16. Remove 1"),
        ([replace(alarm, condition=when("FAULT", "==", 1))], "There is no tag with that name"),
        ([alarm, replace(alarm, led="F6")], "Alarm 2 'A': led is 'F6'"),
    ):
        with pytest.raises(ValueError, match=problem):
            _with_new_alarms(SAVED, alarms)


@windows
@pytest.mark.parametrize(
    ("record", "problem"),
    [
        (_record(text=b"Lost", number=99), "cannot find the tag of the alarm 'Lost'"),
        (_record(actions=16), "cannot read the alarms of this project"),
    ],
)
def test_an_alarm_of_the_file_is_never_lost(tmp_path: Path, record: bytes, problem: str) -> None:
    path = _write(tmp_path / "p.mgp", [])
    _with_section(path, HEAD + record + bytes(15 * _HEAD.size))
    with pytest.raises(ValueError, match=problem):
        _with_new_alarms(path, [])
