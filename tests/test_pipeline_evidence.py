"""Checks of the live pipeline evidence in `tests/fixtures/cmore/v9.03/pipeline/`.

Each run folder holds the `result.json` that `devtools/cmore_runner.py pipeline` wrote. The
tests check that every file the run imported or compared is one that
`tests/pipeline_candidates.py` writes today, so a change to a candidate shows up as a stale
run here.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest

from pycmore import read_language_xls
from pycmore.language import ALARM_SCREEN, LanguageKey

from .pipeline_candidates import EXPECT, FILES, IMPORTS, alarm_numbers, final_events

PIPELINE = Path(__file__).parent / "fixtures" / "cmore" / "v9.03" / "pipeline"
FIXTURE = PIPELINE.parent / "fixture.cmpv"
RESULTS = sorted(PIPELINE.glob("*/result.json"))

#: The Language Edit file of each case, and whether the run finished.
CASES = {
    "T7W_fixture": ("language.xls", "ok"),
    "T7W_fixture_offtext": ("language_offtext.xls", "failed"),
}


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_every_case_has_a_run() -> None:
    assert {path.parent.name for path in RESULTS} == set(CASES)


@pytest.mark.parametrize("path", RESULTS, ids=lambda path: path.parent.name)
def test_a_run_imported_and_compared_the_files_that_the_candidates_write(path: Path) -> None:
    result = _load(path)
    language, _ = CASES[path.parent.name]
    hashes = {name: hashlib.sha256(build()).hexdigest() for name, build in FILES.items()}
    imports = [(kind, name if kind != "language" else language) for kind, name in IMPORTS]
    assert [(i["kind"], i["source"]) for i in result["imports"]] == imports
    for entry in result["imports"]:
        assert entry["sha256"] == hashes[entry["source"]], f"{entry['source']} has changed"
    assert [(e["kind"], e["file"]) for e in result["expect"]] == EXPECT
    for entry in result["expect"]:
        assert entry["sha256"] == hashes[entry["file"]], f"{entry['file']} has changed"


@pytest.mark.parametrize("path", RESULTS, ids=lambda path: path.parent.name)
def test_a_run_opened_the_committed_fixture_from_a_clean_commit(path: Path) -> None:
    result = _load(path)
    assert result["project"]["file"] == "fixture.cmpv"
    assert result["project"]["sha256"] == hashlib.sha256(FIXTURE.read_bytes()).hexdigest()
    assert result["ea_pgm"]["version"] == "9.3.0.111"
    assert result["git"]["dirty"] is False


@pytest.mark.parametrize("path", RESULTS, ids=lambda path: path.parent.name)
def test_every_import_ended_with_import_completed_and_no_log(path: Path) -> None:
    result = _load(path)
    assert len(result["imports"]) == len(IMPORTS)
    for entry in result["imports"]:
        assert entry["boxes"] == [{"title": "C-more HMI", "text": "Import Completed."}]
        assert entry["log"] is None


def test_the_pipeline_run_matched_every_export_before_and_after_the_reopen() -> None:
    result = _load(PIPELINE / "T7W_fixture" / "result.json")
    assert result["status"] == "ok"
    assert result["verdict"] == "accepted"
    assert sorted(result["exports"]) == sorted(kind for kind, _ in EXPECT)
    for kind, entry in result["exports"].items():
        assert entry["equal"], kind
        assert entry["reopen"] == {"equal": True, "lost": [], "gained": []}, kind
        for diff in ("imported_diff", "reopened_diff"):
            assert entry[diff]["missing"] == entry[diff]["unexpected"] == [], (kind, diff)
            assert entry[diff]["deleted"] == [], (kind, diff)
    assert result["saved_as"]["sha256"] == result["saved_as"]["sha256_after"]


def test_the_offtext_run_stopped_after_the_language_import() -> None:
    result = _load(PIPELINE / "T7W_fixture_offtext" / "result.json")
    assert result["status"] == "failed"
    assert result["verdict"] is None
    assert result["saved_as"] is None
    assert result["exports"] == {}


def test_the_reopened_language_export_numbers_the_alarms_by_action() -> None:
    """Key2 of an alarm row is the Alarm action's number, not the event number.

    The fixture's alarms are 1 to 4, and the imported ones go on from 5 in import order.
    """
    folder = PIPELINE / "T7W_fixture"
    export = folder / "reopened_language.XLS"
    result = _load(folder / "result.json")
    sha256 = hashlib.sha256(export.read_bytes()).hexdigest()
    assert result["exports"]["language"]["reopened"]["sha256"] == sha256
    rows = read_language_xls(export)
    alarms = [key.name for key in rows if key.screen == ALARM_SCREEN]
    assert alarms == [str(n) for n in range(1, 12)]
    numbers = alarm_numbers()
    for event in final_events():
        if event.alarm is not None:
            key = LanguageKey(ALARM_SCREEN, numbers[event.number], "Text")
            assert rows[key].texts == event.alarm.texts, event.number


@pytest.mark.parametrize(
    "path", sorted(p for p in PIPELINE.rglob("*") if p.is_file()), ids=lambda p: p.name
)
def test_evidence_holds_no_home_folder(path: Path) -> None:
    text = path.read_bytes().decode("utf-8", errors="replace")
    # C:\Users\, C:\\Users\\ in JSON, C:/Users/ and /c/Users/.
    assert not re.search(r"(?i)(?:[a-z]:|/[a-z])[\\/]+users[\\/]", text), path
