"""Checks of the live OffText probe evidence in `tests/fixtures/cmore/v9.03/offtext/`.

Each run folder holds the `result.json` that `devtools/cmore_runner.py pipeline` wrote, or
that `devtools/visible_probe.py` wrote for a run on the visible desktop. The tests check that
every file a run imported or compared is one that `tests/offtext_candidates.py` writes today,
or a committed file that C-more wrote. They also check what each run recorded: the step where
EA-PGM crashed, and the crash in Windows' Application log.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest

from pycmore import read_language_xls
from pycmore.language import LanguageKey

from .offtext_candidates import CASES, FILES

V903 = Path(__file__).parent / "fixtures" / "cmore" / "v9.03"
OFFTEXT = V903 / "offtext"
RESULTS = sorted(OFFTEXT.glob("*/result.json"))

#: The C-more-written Language Edit export after the `offtext_l1` import, from that run's
#: --out folder.
CMORE_OFFTEXT = OFFTEXT / "offtext_l1" / "imported_language.XLS"
#: The project that the `offtext_l1_language_only` run saved after its import.
SAVED = OFFTEXT / "offtext_l1_language_only" / "pipeline.cmpv"

FAILED, ACCEPTED = "failed", "accepted"

#: Each run: its project, the file it imported, its case for the expected Language Edit rows,
#: the kinds it exported, the desktop, and its result.
ALL_KINDS = ("language", "tags", "events-simple", "messages")
RUNS: dict[str, tuple[Path, str, str, tuple[str, ...], str, str]] = {
    "offtext_all": (V903 / "fixture.cmpv", "offtext_all.xls", "offtext_all", ALL_KINDS, "hidden", FAILED),
    "offtext_l1": (V903 / "fixture.cmpv", "offtext_l1.xls", "offtext_l1", ALL_KINDS, "hidden", FAILED),
    "offtext_others": (V903 / "fixture.cmpv", "offtext_others.xls", "offtext_others", ALL_KINDS, "hidden", ACCEPTED),
    "offtext_empty": (V903 / "fixture.cmpv", "offtext_empty.xls", "offtext_empty", ALL_KINDS, "hidden", FAILED),
    "offtext_same": (V903 / "fixture.cmpv", "offtext_same.xls", "offtext_same", ALL_KINDS, "hidden", ACCEPTED),
    "labeltext_l1": (V903 / "fixture.cmpv", "labeltext_l1.xls", "labeltext_l1", ALL_KINDS, "hidden", ACCEPTED),
    "ontext_l1": (V903 / "fixture.cmpv", "ontext_l1.xls", "ontext_l1", ALL_KINDS, "hidden", ACCEPTED),
    "cmore_export": (V903 / "fixture.cmpv", "fixture_language.XLS", "none", ALL_KINDS, "hidden", ACCEPTED),
    "cmore_written_offtext_l1": (V903 / "fixture.cmpv", "imported_language.XLS", "offtext_l1", ALL_KINDS, "hidden", FAILED),
    "offtext_l1_language_only": (V903 / "fixture.cmpv", "offtext_l1.xls", "offtext_l1", ("language",), "hidden", ACCEPTED),
    "saved_offtext_l1": (SAVED, "offtext_l1.xls", "offtext_l1", ALL_KINDS, "hidden", ACCEPTED),
    "visible_offtext_l1_1": (V903 / "fixture.cmpv", "offtext_l1.xls", "offtext_l1", ALL_KINDS, "visible", FAILED),
    "visible_offtext_l1_2": (V903 / "fixture.cmpv", "offtext_l1.xls", "offtext_l1", ALL_KINDS, "visible", FAILED),
    "visible_ontext_l1": (V903 / "fixture.cmpv", "ontext_l1.xls", "ontext_l1", ALL_KINDS, "visible", ACCEPTED),
}  # fmt: skip

EXPECT_FILES = {
    "tags": "expect_tags.csv",
    "events-simple": "expect_events_simple.xls",
    "messages": "expect_messages.xls",
}


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _imported_sha(source: str) -> str:
    if source == "fixture_language.XLS":
        return _sha((V903 / source).read_bytes())
    if source == "imported_language.XLS":
        return _sha(CMORE_OFFTEXT.read_bytes())
    return _sha(FILES[source]())


def test_every_run_is_listed() -> None:
    assert {path.parent.name for path in RESULTS} == set(RUNS)


@pytest.mark.parametrize("path", RESULTS, ids=lambda path: path.parent.name)
def test_a_run_imported_and_compared_the_files_that_the_candidates_write(path: Path) -> None:
    result = _load(path)
    project, source, case, kinds, _, _ = RUNS[path.parent.name]
    assert result["project"]["file"] == project.name
    assert result["project"]["sha256"] == _sha(project.read_bytes())
    [entry] = result["imports"]
    assert (entry["kind"], entry["source"]) == ("language", source)
    assert entry["sha256"] == _imported_sha(source)
    assert [e["kind"] for e in result["expect"]] == list(kinds)
    for expect in result["expect"]:
        name = (
            f"expect_language_{case}.xls"
            if expect["kind"] == "language"
            else EXPECT_FILES[expect["kind"]]
        )
        assert expect["file"] == name
        assert expect["sha256"] == _sha(FILES[name]()), f"{name} has changed"


@pytest.mark.parametrize("path", RESULTS, ids=lambda path: path.parent.name)
def test_a_run_used_ea_pgm_9_03_from_a_clean_commit_and_its_desktop(path: Path) -> None:
    result = _load(path)
    *_, desktop, _ = RUNS[path.parent.name]
    assert result["ea_pgm"]["version"] == "9.3.0.111"
    assert result["git"]["dirty"] is False
    assert result.get("desktop", "hidden") == desktop
    if desktop == "visible":
        assert result["probe"] == "offtext-visible"


@pytest.mark.parametrize("path", RESULTS, ids=lambda path: path.parent.name)
def test_the_import_ended_with_import_completed_and_no_log(path: Path) -> None:
    [entry] = _load(path)["imports"]
    assert entry["boxes"] == [{"title": "C-more HMI", "text": "Import Completed."}]
    assert entry["log"] is None


@pytest.mark.parametrize("path", RESULTS, ids=lambda path: path.parent.name)
def test_each_run_crashed_in_the_tag_export_or_passed_with_no_crash(path: Path) -> None:
    """A failed run's EA-PGM crashed in qwindows.dll while the runner exported the Tag Name
    Database, after the Language Edit export. A passing run records no crash."""
    result = _load(path)
    *_, outcome = RUNS[path.parent.name]
    if outcome == ACCEPTED:
        assert result["status"] == "ok", result["error"]
        assert result["verdict"] == ACCEPTED
        assert result["crashes"] == []
        for kind, entry in result["exports"].items():
            assert entry["equal"], kind
        return
    assert result["status"] == FAILED
    [crash] = result["crashes"]
    assert (crash["app"], crash["app_version"]) == ("EA-PGM.exe", "9.3.0.111")
    assert (crash["module"], crash["module_version"]) == ("qwindows.dll", "5.15.19.0")
    assert (crash["exception_code"], crash["offset"]) == ("c0000005", "0006a349")
    steps = [a["step"] for a in result["answered"]]
    assert steps[-1] == "imported_tags"
    assert "imported_language" in steps


def test_c_more_applied_the_offtext_change() -> None:
    """In `offtext_l1_language_only`, the Language Edit export after the import and the one after
    the reopen compared equal to the expected file, and the import replaced the old OffText."""
    result = _load(OFFTEXT / "offtext_l1_language_only" / "result.json")
    language = result["exports"]["language"]
    assert language["equal"] is True
    for diff in (language["imported_diff"], language["reopened_diff"]):
        assert diff["equal"] is True
        assert [row[:4] for row in diff["removed"]] == [["Screen 1", "Lamp_Run", "OffText", "Idle"]]


def test_the_copied_export_of_offtext_l1_holds_the_new_text() -> None:
    """`offtext_l1/imported_language.XLS`, copied from the run's --out folder, holds `Lamp off`."""
    rows = read_language_xls(CMORE_OFFTEXT)
    row, _ = CASES["offtext_l1"]
    assert rows[LanguageKey("Screen 1", "Lamp_Run", "OffText")].texts == row.texts


@pytest.mark.parametrize(
    "path", sorted(p for p in OFFTEXT.rglob("*") if p.is_file()), ids=lambda p: p.name
)
def test_evidence_holds_no_home_folder(path: Path) -> None:
    text = path.read_bytes().decode("utf-8", errors="replace")
    assert not re.search(r"(?i)(?:[a-z]:|/[a-z])[\\/]+users[\\/]", text), path
