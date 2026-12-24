"""Checks of the live round-trip evidence in `tests/fixtures/cmore/v9.03/roundtrip/`.

Each run folder holds the `result.json` that `devtools/cmore_runner.py roundtrip` wrote. The
tests check that every file the run imported or compared is one that
`tests/roundtrip_candidates.py` writes today, so a change to a candidate shows up as a stale
run here.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest

from pycmore._xls import read_text_xls

from .roundtrip_candidates import FILES

ROUNDTRIP = Path(__file__).parent / "fixtures" / "cmore" / "v9.03" / "roundtrip"
RESULTS = sorted(ROUNDTRIP.glob("*/result.json"))
BASES = {
    path.name: hashlib.sha256(path.read_bytes()).hexdigest()
    for path in [
        ROUNDTRIP.parent / "base" / "base_T4W.cmpv",
        ROUNDTRIP.parent / "base" / "base_T7W.cmpv",
        ROUNDTRIP.parent / "fixture.cmpv",
    ]
}
# The repository does not have this project. The README in `language-arrays/` says how to make it.
BASES["arrays.cmpv"] = "9d34a866631917189fe2dc53ff537e853ca233c861b64ca43900cad878552492"


#: The verdict of each case, as the README of the evidence folder explains it. A case that
#: probes a limit or a question of issue #10 holds rows that C-more refuses.
VERDICTS = {
    "tags": "accepted",
    "jet_tags": "accepted",
    "click": "accepted",
    "events": "accepted",
    "events_overwrite_on": "accepted",
    "messages": "accepted",
    "messages_255": "accepted",
    "jet_messages": "accepted",
    "tags_limits": "refused",
    "events_limits": "refused",
    "events_missing_tag": "refused",
    "events_duplicate": "refused",
    "events_overwrite_off": "refused",
    "events_all": "accepted",
    "events_all_limits": "refused",
    "events_all_refusals": "refused",
    "messages_limits": "refused",
    "language_text": "accepted",
    "language_long": "accepted",
    "language_jet": "accepted",
    "language_line_breaks": "accepted",
    "language_markup": "mismatch",
    "language_limits": "refused",
    "language_arrays": "accepted",
}
PROJECTS = {
    "T4W": "base_T4W.cmpv",
    "T7W": "base_T7W.cmpv",
    "fixture": "fixture.cmpv",
    "arrays": "arrays.cmpv",
}

#: The rows that C-more left out of a refused case without a row in its import log. The README
#: of the evidence folder explains each one.
SILENT_DROPS = {
    "events_limits": {"1000"},
    "events_all_limits": {"601-17", "602-02", "603-02", "604-02", "605-02", "606-02"},
}


def _missing_identity(case: str, row: list, logged: set[str]) -> str:
    """Return the key of a missing candidate row, in the form the import log writes it.

    An All-layout row is `<event>-<step>`. The log names a refused event as `<event>-0`,
    `<event>-1` or `<event>`. For a missing row of an event that the log names, the function
    returns the event number. For any other missing row, it returns the row's own key.
    """
    if case.startswith("events_all"):
        event = row[0].split("-")[0]
        return event if event in logged else row[0]
    if case.startswith("language"):
        return ", ".join(row[:3])
    if case.startswith("tags"):
        return row[2]
    return str(row[0])


def _log_identity(entry: dict[str, str]) -> str:
    """Return the key of the row that an import log entry names."""
    for column in ("Event No.", "Message ID", "Tag Name", "Key1, Key2, Key3"):
        if column in entry:
            return entry[column]
    raise AssertionError(f"The log entry {entry} names no row.")


def _hashes() -> dict[str, str]:
    return {name: hashlib.sha256(build()).hexdigest() for name, build in FILES.items()}


def _run_files(result: dict) -> list[tuple[str, str]]:
    """Return the name and sha256 of each file the run took: candidate, pre files, expect."""
    files = [(result["candidate"]["file"], result["candidate"]["sha256"])]
    files += [(pre["source"], pre["sha256"]) for pre in result["pre"]]
    if result.get("expect"):
        files.append((result["expect"]["file"], result["expect"]["sha256"]))
    return files


def test_every_case_ran_on_its_projects() -> None:
    runs = {path.parent.name for path in RESULTS}
    bases = {
        f"{base}_{case}" for base in ("T4W", "T7W") for case in VERDICTS if "language" not in case
    }
    language = {
        f"arrays_{case}" if case == "language_arrays" else f"fixture_{case}"
        for case in VERDICTS
        if "language" in case
    }
    assert runs == bases | language


@pytest.mark.parametrize("path", RESULTS, ids=lambda path: path.parent.name)
def test_a_run_has_the_verdict_of_its_case(path: Path) -> None:
    result = json.loads(path.read_text(encoding="utf-8"))
    project, case = path.parent.name.split("_", 1)
    assert result["project"]["file"] == PROJECTS[project]
    assert result["verdict"] == VERDICTS[case]


@pytest.mark.parametrize("path", RESULTS, ids=lambda path: path.parent.name)
def test_a_run_changed_only_the_rows_of_its_candidate(path: Path) -> None:
    result = json.loads(path.read_text(encoding="utf-8"))
    _, case = path.parent.name.split("_", 1)
    diff = result["diff"]
    assert diff["deleted"] == []
    if case == "language_markup":
        # C-more rewrote the one row's value, as the README says. The row it exported has the
        # keys of the row it was given.
        assert [row[:3] for row in diff["unexpected"]] == [row[:3] for row in diff["missing"]]
        assert len(diff["missing"]) == 1
    else:
        assert diff["unexpected"] == []


@pytest.mark.parametrize("path", RESULTS, ids=lambda path: path.parent.name)
def test_a_run_lost_only_the_rows_that_c_more_refused(path: Path, tmp_path: Path) -> None:
    """Every candidate row missing from the export has a row in the import log, or is a
    listed silent drop. An accepted run misses no row and has no log. In the All layout,
    every row of an event that the log names is missing."""
    result = json.loads(path.read_text(encoding="utf-8"))
    _, case = path.parent.name.split("_", 1)
    if VERDICTS[case] != "refused":
        assert not result["import"]["log"]
        if VERDICTS[case] == "accepted":
            assert result["diff"]["missing"] == []
        return
    logged = [_log_identity(entry) for entry in result["import"]["log"]]
    if case.startswith("events_all"):
        logged = [key.split("-")[0] for key in logged]
    missing = [_missing_identity(case, row, set(logged)) for row in result["diff"]["missing"]]
    if not case.startswith("events_all"):
        assert len(missing) == len(set(missing))
    assert set(missing) == set(logged) | SILENT_DROPS.get(case, set())
    assert not set(logged) & SILENT_DROPS.get(case, set())
    if case.startswith("events_all"):
        candidate = tmp_path / "candidate.xls"
        candidate.write_bytes(FILES[result["candidate"]["file"]]())
        keys = [row[0] for row in read_text_xls(candidate)[1] if "-" in row[0]]
        missing_keys = {row[0] for row in result["diff"]["missing"]}
        assert {key for key in keys if key.split("-")[0] in logged} <= missing_keys


@pytest.mark.parametrize("path", RESULTS, ids=lambda path: path.parent.name)
def test_a_run_imported_the_files_that_the_candidates_write(path: Path) -> None:
    result = json.loads(path.read_text(encoding="utf-8"))
    hashes = _hashes()
    for name, sha256 in _run_files(result):
        assert name in hashes, f"{name} is not a file of FILES"
        assert sha256 == hashes[name], f"{name} has changed since the run"


@pytest.mark.parametrize("path", RESULTS, ids=lambda path: path.parent.name)
def test_a_run_opened_a_committed_project(path: Path) -> None:
    result = json.loads(path.read_text(encoding="utf-8"))
    assert BASES[result["project"]["file"]] == result["project"]["sha256"]
    assert result["ea_pgm"]["version"] == "9.3.0.111"
    assert result["status"] == "ok"


@pytest.mark.parametrize(
    "path", sorted(p for p in ROUNDTRIP.rglob("*") if p.is_file()), ids=lambda p: p.name
)
def test_evidence_holds_no_home_folder(path: Path) -> None:
    text = path.read_bytes().decode("utf-8", errors="replace")
    assert not re.search(r"[A-Za-z]:\\\\?Users\\\\?", text), path
