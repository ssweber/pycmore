"""Tests of the messages of a C-more Micro project."""

from __future__ import annotations

import re
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore import Tag, TagDataType
from pycmore.ea9._container import MICRO, format_container, parse_container
from pycmore.ea9._micro import ea9_record
from pycmore.ea9._micro_messages import MESSAGE_FONTS, _row, message_problems, read_messages
from pycmore.ea9._records import ObjectRecord, Property
from pycmore.ea9._source import _DATABASE_HEAD
from pycmore.ea9.kinds.recipe_buttons import Recipe
from pycmore.ea9.micro import _DATABASE, read_micro
from pycmore.ea9.move import MoveError, move_screens
from pycmore.live._jet import JetDatabase
from pycmore.live._project import insert
from pycmore.screens import (
    PANEL_7IN,
    PANEL_EA3_4IN,
    Font,
    MicroMessage,
    panel,
    screen,
    text,
    text_lookup,
    write_micro,
)

DOCS = Path(__file__).parents[1] / "docs"
windows = pytest.mark.skipif(sys.platform != "win32", reason="The messages need Jet.")
ROW: dict[str, Any] = {
    "MsgID": 4,
    "TextForeColor": 20,
    "TextForeBlink": False,
    "TextBackColor": 12,
    "TextBackBlink": False,
    "TextSize": 4,
    "Log": False,
    "Sound": True,
    "SoundFile": None,
    "SoundRepeat": 3,
    "String1": "Ready",
    **{f"String{n}": None for n in range(2, 10)},
}
MESSAGE = MicroMessage(4, "Ready", 20, Font("KOYO16x16LO", 12), beep=True, repeat=3)


def _project(path: Path, messages: Any) -> Path:
    with panel(PANEL_EA3_4IN) as hmi, screen(1, "Main"):
        text("Pump")
    write_micro(path, hmi, click="serial", messages=messages)
    return path


def test_a_row_becomes_a_message() -> None:
    assert read_messages([ROW]) == ({4: MESSAGE}, [])


@pytest.mark.parametrize(
    ("column", "value"),
    [("TextForeBlink", True), ("TextBackBlink", True), ("Log", True), ("SoundFile", "a.wav")]
    + [(f"String{n}", "Hallo") for n in (2, 9)],
)
def test_a_value_that_write_micro_does_not_write_is_a_loss(column: str, value: object) -> None:
    messages, losses = read_messages([ROW | {column: value}])
    assert messages == {4: MESSAGE}
    assert losses == [("4", column, value, "write_micro does not write it.")]


def test_an_unknown_size_is_a_loss() -> None:
    messages, ((_, column, value, reason),) = read_messages([ROW | {"TextSize": 13}])
    assert messages[4].font == Font("KOYO8x16LO", 12)
    assert (column, value, reason) == ("TextSize", 13, "The message has KOYO8x16LO instead.")


@pytest.mark.parametrize(
    "changed", [{"MsgID": 256}, {"String1": "90 °C"}, {"String1": "x" * 129}, {"SoundRepeat": 0}]
)
def test_a_message_that_write_micro_refuses_is_a_message_and_a_loss(
    changed: dict[str, Any],
) -> None:
    row = ROW | changed
    messages, ((name, column, _, reason),) = read_messages([row])
    ((number, message),) = messages.items()
    assert (number, message.text, message.repeat) == tuple(
        row[key] for key in ("MsgID", "String1", "SoundRepeat")
    )
    assert name == str(number) and column is None
    assert reason.startswith("write_micro refuses this message: ")


def test_the_text_of_a_message_without_a_number_of_its_own_is_in_the_loss() -> None:
    messages, losses = read_messages([ROW, ROW | {"String1": "Other"}, ROW | {"MsgID": None}])
    assert messages == {4: MESSAGE}
    assert [loss[:3] for loss in losses] == [("4", "String1", "Other"), (None, "String1", "Ready")]


# What an old project can have, and a C-more Micro does not show in full.
OLD = [
    MicroMessage(3, "Too hot: 90 °C"),
    MicroMessage(4, "x" * 130),
    MicroMessage(5, "Idle"),
    MicroMessage(300, "Never seen"),
]


def _old_project(path: Path, messages: list[MicroMessage]) -> Path:
    """Write a project with *messages*, also with those that `write_micro` refuses."""
    file = parse_container(_project(path, None).read_bytes(), MICRO)
    sections = list(file.sections)
    section = sections[_DATABASE] or b""
    mdb = path.with_suffix(".mdb")
    mdb.write_bytes(section[_DATABASE_HEAD:])
    JetDatabase(mdb).write([insert("Message", _row(message)).statement() for message in messages])
    sections[_DATABASE] = section[:_DATABASE_HEAD] + mdb.read_bytes()
    path.write_bytes(format_container(replace(file, sections=tuple(sections)), MICRO))
    return path


@windows
def test_the_snippet_of_the_guide_prints_each_number_that_both_have(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _old_project(tmp_path / "line3.mgp", OLD)
    guide = (DOCS / "guides" / "screens.md").read_text(encoding="utf-8")
    (snippet,) = (
        block for block in re.findall("```python\n(.*?)```", guide, re.S) if "old.messages" in block
    )
    monkeypatch.chdir(tmp_path)
    exec(snippet, {"messages": dict.fromkeys((2, 3, 4, 5, 300), "New")})
    assert capsys.readouterr().out == "[3, 4, 5, 300]\n"


@windows
def test_move_screens_loses_only_a_message_that_a_cm5_refuses(tmp_path: Path) -> None:
    old = read_micro(_old_project(tmp_path / "p.mgp", OLD))
    assert [loss.name for loss in old.losses] == ["3", "4", "300"]
    moved = move_screens(old, PANEL_7IN)
    assert moved.messages == old.messages == {message.number: message for message in OLD}
    assert "Message" not in [loss.kind for loss in moved.losses]

    # C-more counts the text after it puts in the value of the tag.
    value = '<!<String> (Tag Name="A", ByteSwap=False)!>'
    fine = [MicroMessage(999, "x" * 200), MicroMessage(998, "x" * 170 + value)]
    move_screens(read_micro(_old_project(tmp_path / "q.mgp", fine)), PANEL_7IN)
    bad = [MicroMessage(1000, "x"), MicroMessage(7, "x" * 201)]
    with pytest.raises(MoveError) as caught:
        move_screens(read_micro(_old_project(tmp_path / "r.mgp", bad)), PANEL_7IN)
    assert [loss.name for loss in caught.value.losses] == ["7", "1000"]


GOOD = [
    *(MicroMessage(number, "x") for number in (1, 255)),
    MicroMessage(1, "x" * 128),
    MicroMessage(1, "".join(map(chr, range(32, 127)))),
    MicroMessage(1, ""),
    *(MicroMessage(1, "x", color) for color in (0, 127)),
    *(MicroMessage(1, "x", font=font) for font in MESSAGE_FONTS),
    *(MicroMessage(1, "x", beep=True, repeat=repeat) for repeat in (1, 10)),
]
NONE: Any = None
ONE: Any = 1
BAD: list[tuple[Any, str]] = [
    (MicroMessage(0, "x"), "shows only the messages 1 to 255"),
    (MicroMessage(256, "x"), "shows only the messages 1 to 255"),
    (MicroMessage(1, "x" * 129), "has 129 characters"),
    (MicroMessage(1, "21 °C"), "printable ASCII"),
    (MicroMessage(1, "a\nb"), "printable ASCII"),
    (MicroMessage(1, '<!<String> (Tag Name="A", ByteSwap=False)!>'), "a value of a tag"),
    (MicroMessage(1, NONE), "Pass a string"),
    (MicroMessage(1, "x", 128), "text_color is 128"),
    (MicroMessage(1, "x", font=Font("Arial", 12)), "Pass a KOYO font"),
    (MicroMessage(1, "x", beep=ONE), "Pass True or False"),
    (MicroMessage(1, "x", repeat=0), "Pass 1 to 10"),
    (MicroMessage(1, "x", repeat=11), "Pass 1 to 10"),
    (MicroMessage(1, "x", repeat=3), "repeat is 3 without beep"),
]


@pytest.mark.parametrize("message", GOOD, ids=repr)
def test_a_good_message(message: MicroMessage) -> None:
    assert not [*message_problems([message])]


@pytest.mark.parametrize(("message", "problem"), BAD, ids=[problem for _, problem in BAD])
def test_a_bad_message_is_named(tmp_path: Path, message: Any, problem: str) -> None:
    (found,) = message_problems([message])
    assert problem in found and found.startswith(f"Message {message.number}: ")


@windows
def test_a_bad_message_writes_no_file(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="printable ASCII"):
        _project(tmp_path / "p.mgp", {1: "21 °C"})
    assert not [*tmp_path.iterdir()]


@pytest.mark.parametrize(
    ("messages", "error"),
    [
        ("Idle", TypeError),
        ({1: 5}, TypeError),
        (["Idle"], TypeError),
        ({2: MESSAGE}, ValueError),
        ([MESSAGE, MESSAGE], ValueError),
    ],
)
def test_messages_of_a_wrong_kind(tmp_path: Path, messages: Any, error: type[Exception]) -> None:
    with pytest.raises(error):
        _project(tmp_path / "p.mgp", messages)


@windows
def test_a_plain_text_is_a_message_with_the_default_look(tmp_path: Path) -> None:
    project = read_micro(_project(tmp_path / "p.mgp", {9: "Idle", 4: MESSAGE}))
    assert project.messages == {4: MESSAGE, 9: MicroMessage(9, "Idle")}
    assert project.losses == ()


@windows
def test_move_screens_says_that_the_messages_need_another_step(tmp_path: Path) -> None:
    moved = move_screens(read_micro(_project(tmp_path / "p.mgp", {4: MESSAGE})), PANEL_7IN)
    assert moved.messages == {4: MESSAGE}
    (loss,) = (loss for loss in moved.losses if loss.kind == "Messages")
    assert loss.note and "write_ea9 writes no messages. The old project has 1" in loss.reason


def test_a_text_that_the_file_lacks_gets_no_number() -> None:
    properties = (
        Property(0xB085, ((0, 1), (1, 2), (2, 3))),
        Property(0xA57D, ((0, 7), (1, 2))),
    )
    record, lost = ea9_record(ObjectRecord("RecipeButton", (0, 0, 90, 60), properties), Recipe)
    arrays = {item.id: item.value for item in record.properties}
    assert arrays[0xD57C] == ((1, 0.0), (2, 0.0)) and lost == ()


@windows
def test_a_text_lookup_comes_back(tmp_path: Path) -> None:
    with panel(PANEL_EA3_4IN, tags=[Tag("State", TagDataType.UNSIGNED_INT_16)]) as hmi:
        with screen(1, "Main"):
            text_lookup("Pump", tag="State")
    write_micro(tmp_path / "p.mgp", hmi, click="serial", messages={1: "Idle"})
    project = read_micro(tmp_path / "p.mgp")
    assert project.losses == ()
    assert "MD_State" in [getattr(obj, "name", None) for obj in project.screens[0].objects]
