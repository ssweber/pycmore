"""Checks of the event number evidence in `tests/fixtures/cmore/v9.03/event-ids/`.

`event_ids.json` holds the ids that `tests/event_id_runs.py` read after each step of its
cases. The tests check that the file comes from those cases, and that C-more's numbers follow
the rule that `pycmore.live._project.added_ids` uses.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from pycmore import (
    AlarmAction,
    BacklightAction,
    MathAction,
    MessageBoxAction,
    ScreenCaptureAction,
    ScreenChangeAction,
    SoundAction,
    TagAction,
    TagCombinationTrigger,
    TagCopyAction,
    TagTrigger,
)
from pycmore.live._project import ACTION_KINDS, added_ids

from .event_id_runs import CASES, MIXED, Import, describe

FIXTURES = Path(__file__).parent / "fixtures" / "cmore" / "v9.03"
RESULT = json.loads((FIXTURES / "event-ids" / "event_ids.json").read_text(encoding="utf-8"))

ACTION_NAMES = {
    AlarmAction: "Alarm",
    TagAction: "Tag",
    TagCopyAction: "Tag Copy",
    SoundAction: "Sound",
    ScreenCaptureAction: "Screen Capture",
    BacklightAction: "Backlight",
    ScreenChangeAction: "Screen Change",
    MessageBoxAction: "Message Box",
    MathAction: "Math",
}


def imports() -> list[Any]:
    """Return each import step with the ids before it and after it."""
    params = []
    for name, (_, steps) in CASES.items():
        records = RESULT["cases"][name]["steps"]
        for index, step in enumerate(steps, 1):
            if isinstance(step, Import):
                before, after = records[index - 1]["ids"], records[index]["ids"]
                params.append(pytest.param(step, before, after, id=f"{name}-{index}"))
    return params


def imports_that_push_could_make() -> list[Any]:
    """Return the import steps that only add events with a tag trigger and one Alarm action."""
    params = []
    for param in imports():
        step, before, _ = param.values
        old = {row[0] for row in before.get("Alarm", [])}
        if all(
            e.number not in old
            and type(e.trigger) is TagTrigger
            and [type(a) for a in e.actions] == [AlarmAction]
            for e in step.events
        ):
            params.append(param)
    return params


def test_the_run_made_every_step_of_every_case_from_a_clean_commit() -> None:
    assert RESULT["git"]["dirty"] is False
    assert RESULT["ea_pgm"].startswith("9.3.")
    assert list(RESULT["cases"]) == list(CASES)
    for name, (project, steps) in CASES.items():
        case = RESULT["cases"][name]
        assert case["project"] == project
        sha = hashlib.sha256((FIXTURES / project).read_bytes()).hexdigest()
        assert case["project_sha256"] == sha
        made = [{k: v for k, v in s.items() if k != "ids"} for s in case["steps"]]
        assert made == [{"step": "start"}, *map(describe, steps)]


@pytest.mark.parametrize(("step", "before", "after"), imports())
def test_an_import_numbers_the_old_rows_from_1_and_then_the_added_ones(
    step: Import, before: dict[str, Any], after: dict[str, Any]
) -> None:
    numbers = [event.number for event in step.events]
    if step.layout == "all":
        numbers.sort()
    old_events = {row[0] for row in before.get("Alarm", [])}
    for table in set(after) - {"Alarm"}:
        rows = sorted(after[table], key=lambda row: row[1])
        assert [row[1] for row in rows] == list(range(1, len(rows) + 1)), table
        owners = list(dict.fromkeys(row[0] for row in rows))
        old = [n for n in owners if n in old_events]
        assert old == sorted(old), table
        assert owners == old + [n for n in numbers if n in owners and n not in old_events], table


@pytest.mark.parametrize(("step", "before", "after"), imports_that_push_could_make())
def test_added_ids_returns_the_ids_that_the_import_gave(
    step: Import, before: dict[str, Any], after: dict[str, Any]
) -> None:
    numbers = [event.number for event in step.events]
    if step.layout == "all":
        numbers.sort()
    for table in ("AlarmEventTag", "AlarmActionAlarm"):
        ids = dict(after[table])
        used = [row[1] for row in before.get(table, [])]
        assert [ids[n] for n in numbers] == added_ids(used, len(numbers)), table


def test_the_mixed_import_shows_the_number_of_each_trigger_and_action_type() -> None:
    rows = {row[0]: row for row in RESULT["cases"]["mixed"]["steps"][1]["ids"]["Alarm"]}
    trigger_types = {"TagTrigger": 0, "ScheduleTrigger": 1, "ScreenTrigger": 2}
    trigger_types[TagCombinationTrigger.__name__] = 3
    shown = set()
    for event in MIXED:
        _, event_type, _, action = rows[event.number]
        assert event_type == trigger_types[type(event.trigger).__name__]
        kinds = [int(part.split()[0]) for part in action.split(",")]
        assert [ACTION_KINDS[k] for k in kinds] == [ACTION_NAMES[type(a)] for a in event.actions]
        shown |= set(kinds)
    assert shown == set(ACTION_KINDS)
