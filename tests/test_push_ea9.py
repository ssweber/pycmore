"""Tests of `pycmore push` and `undo` on a project that is open in the EA9 editor.

They use the fakes of tests/live_fakes.py. tests/test_cli.py and tests/test_undo.py test the steps that all
programs share. tests/test_cli_ea9_live.py compares the rows with those of the editor's own import.
"""

from __future__ import annotations

import copy
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.cli import (
    COPY_FIRST,
    DO_NOT_SAVE,
    EXIT_CMORE,
    EXIT_OK,
    EXIT_PARTIAL,
    EXIT_REFUSED,
    SAVE_ASKS,
    SAVE_NOW,
)
from pycmore.colors import Color
from pycmore.events import AlarmAction, Event, TagTrigger
from pycmore.live._editors import EA9
from pycmore.live._workspace import format_events_json, format_messages_json
from pycmore.messages import Message
from pycmore.tags import Tag, TagDataType
from tests.test_cli_live import merge
from tests.test_push_micro import Micro, click, no_answer, no_read, stop, without_ref, wrong_row

T = TagDataType
BLACK, YELLOW, OTHER = EA9.color(0), EA9.color(24), Color(1, 2, 3)
PLACE = "File > Auto Save and Backup"
ASKS = SAVE_ASKS.format(product="C-more EA9", place=PLACE, backup="plant.bak9")
NOW = SAVE_NOW.format(product="C-more EA9", place=PLACE)


class Ea9(Micro):
    """Runs `pycmore` on the project plant.eap9, after a pull."""

    editor = EA9

    def edit(self, *records: Tag | Message | Event) -> None:
        """Add *records* to the workspace, or replace those with the same key."""
        self.add(*(r for r in records if not isinstance(r, Event)))
        events = [r for r in records if isinstance(r, Event)]
        merge(self.workspace / "events.json", format_events_json(events), "events")


@pytest.fixture
def ea9(tmp_path: Path) -> Ea9:
    program = Ea9(tmp_path)
    # The user tag SPEED has the number 2, so that the project has room for more tags.
    program.db.tables["Tag"][1]["TagID"] = 2
    assert program("pull", "DIR")[0] == EXIT_OK
    return program


def message(number: int, text: str = "a", **more: Any) -> Message:
    return replace(Message(number, (text,), text_color=BLACK, back_color=YELLOW), **more)


def alarm(**more: Any) -> tuple[AlarmAction]:
    return (replace(AlarmAction(("Hot",), text_color=YELLOW, back_color=BLACK), **more),)


def test_push_writes_all_three_kinds_and_undo_takes_them_out(ea9: Ea9) -> None:
    before = copy.deepcopy(ea9.db.tables)
    ea9.edit(
        click("Stop Cmd", T.DISCRETE, "C2"),
        message(9, "Nine"),
        Event(3, "Trip again", TagTrigger("RUN CMD"), alarm()),
        Event(4, "Stop", TagTrigger("Stop Cmd"), alarm()),
    )
    lines = ea9.lines("push", "DIR")
    assert lines[-1] == f"{ASKS} pycmore undo {ea9.workspace} takes the push back."
    assert lines[-2] == "C-more's Tag Name Database opened and closed with OK."
    assert ea9.system.posted == [40396]
    assert ea9.db.tables["Tag"][-1]["TagName"] == "Stop Cmd"
    nine = ea9.db.tables["Message"][-1]
    assert (nine["TextForeColor"], nine["TextBackColor"], nine["TextSize"]) == (0, 24, 12)
    changed, added = ea9.db.tables["AlarmActionAlarm"]
    for action in (changed, added):
        assert (action["AlarmTextColor"], action["AlarmBackColor"]) == (24, 0)
        assert (action["Text1"], action["Text9"], "Text10" in action) == ("Hot", "", False)
    assert ea9("diff", "DIR")[1]["changes"] == []

    assert ea9.lines("undo", "DIR")[-1] == ASKS
    assert without_ref(ea9.db.tables) == without_ref(before)


def test_the_json_output_says_what_auto_save_can_do(ea9: Ea9) -> None:
    ea9.edit(message(9))
    facts = {"asks_on_close": True, "auto_save_can_save": True, "auto_save_backup": "plant.bak9"}
    code, result, _ = ea9("push", "DIR")
    assert (code, result["save"]) == (
        EXIT_OK,
        {**facts, "undo": f"pycmore undo {ea9.workspace}"},
    )
    assert "project_option" not in result
    code, result, _ = ea9("push", "DIR")
    assert (code, result["written"]) == (EXIT_OK, False)
    assert result["reminder"] == "Save in C-more, if you have not saved since the last push."
    code, result, _ = ea9("undo", "DIR")
    assert (code, result["save"]) == (EXIT_OK, facts)


def test_push_names_each_color_and_each_message_that_it_refuses(ea9: Ea9) -> None:
    ea9.edit(
        message(7, text_size=0),
        message(8, text_color=OTHER),
        message(9, sound_repeat=11),
        Event(4, "Stop", TagTrigger("RUN CMD"), alarm(back_color=OTHER)),
    )
    why = "#010203 is not one of the 128 colors of C-more EA9. The closest one is #000000."
    assert ea9.problems() == [
        "Message 7: text_size is 0. C-more accepts 1 to 500.",
        f"Message 8: text_color {why}",
        "Message 9: sound_repeat is 11. C-more accepts 0 to 10.",
        f"Event 4: back_color {why}",
    ]


def test_push_names_each_event_past_a_limit(ea9: Ea9) -> None:
    ea9.edit(
        *(Event(n, "x" * 41, TagTrigger("RUN CMD"), alarm()) for n in (4, 6)),
        Event(7, "Fine", TagTrigger("RUN CMD"), alarm()),
    )
    assert ea9.problems() == [
        f"Event {n}: name has 41 characters. C-more refuses more than 40." for n in (4, 6)
    ]


def test_push_does_not_send_an_ea9_user_to_the_steps_for_a_taken_number(ea9: Ea9) -> None:
    ea9.db.tables["AlarmEventTag"][0]["EventID"] = 2
    ea9.db.tables["Alarm"][0]["EventID"] = 2
    assert ea9("pull", "DIR", "--force")[0] == EXIT_OK
    ea9.edit(Event(4, "Stop", TagTrigger("RUN CMD"), alarm()))
    (problem,) = ea9.problems()
    assert "EventID 2 is already in AlarmEventTag. Add the events in C-more EA9. See " in problem
    assert "Overwrite" not in problem


@pytest.mark.parametrize("command", ["push", "undo"])
@pytest.mark.parametrize("fault", [wrong_row, no_read, no_answer, stop])
def test_after_a_doubtful_write_the_text_says_first_not_to_save(
    ea9: Ea9, command: str, fault: Any
) -> None:
    ea9.edit(message(9))
    if command == "undo":
        assert ea9("push", "DIR")[0] == EXIT_OK
    fault(ea9)
    code, result, _ = ea9(command, "DIR")
    text = result["error"]["message"]
    assert code == EXIT_PARTIAL
    assert text.startswith(DO_NOT_SAVE)
    assert COPY_FIRST.format(product="C-more EA9", project="plant.eap9") in text


@pytest.mark.parametrize("command", ["push", "undo"])
def test_if_the_last_ok_fails_the_text_says_to_save(ea9: Ea9, command: str) -> None:
    ea9.edit(message(9))
    if command == "undo":
        assert ea9("push", "DIR")[0] == EXIT_OK
    ea9.system.dialog_opens = False
    code, result, _ = ea9(command, "DIR")
    assert (code, result["error"]["code"]) == (EXIT_PARTIAL, "tag_name_database")
    assert NOW in result["error"]["message"]
    assert "save" not in result


def test_ctrl_c_during_the_count_says_to_close_the_dialog(
    ea9: Ea9, monkeypatch: pytest.MonkeyPatch
) -> None:
    ea9.edit(Tag("Bit", T.DISCRETE))
    assert ea9("push", "DIR")[0] == EXIT_OK
    ea9.edit(Tag("Bit", T.SIGNED_INT_16))
    ea9.db.writes.clear()

    def press(*args: Any) -> bool:
        raise KeyboardInterrupt

    monkeypatch.setattr(ea9.system, "default_action", press)
    code, result, _ = ea9("push", "DIR")
    assert (code, result["written"], ea9.db.writes) == (EXIT_CMORE, False, [])
    assert result["error"]["message"].endswith("If C-more shows its Tag Name Database, close it.")


def test_push_refuses_a_workspace_of_a_c_more_9_03_project(ea9: Ea9) -> None:
    base = ea9.workspace / ".pycmore/base.json"
    base.write_text(base.read_text("utf-8").replace('"ea9"', '"cm5"'), encoding="utf-8")
    code, result, _ = ea9("push", "DIR")
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "other_program")
    assert ea9.db.writes == []


def test_a_message_in_the_files_gets_its_colors_back(ea9: Ea9) -> None:
    """The project has message 5 with the colors 0 and 24, which `pull` writes as `#RRGGBB`."""
    held = (ea9.workspace / "messages.json").read_bytes()
    assert format_messages_json([message(5, "Full", text_size=0)]) == held
