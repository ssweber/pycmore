"""Tests of devtools/visible_probe.py: it starts nothing unless a known probe is named."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import cmore_desktop as cd  # noqa: E402
import cmore_runner as cr  # noqa: E402
import visible_probe as vp  # noqa: E402

ARGS = ["--project", "p.cmpv", "--out", "o", "--import", "language", "l.xls"]
ARGS += ["--expect", "language", "e.xls"]


def test_an_unknown_probe_starts_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    calls = []
    monkeypatch.setattr(cr, "pipeline", lambda *a, **k: calls.append((a, k)))
    assert vp.main(["--probe", "something", *ARGS]) == 2
    assert calls == []
    assert "is not one of" in capsys.readouterr().err


def test_the_probe_needs_a_probe_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cr, "pipeline", lambda *a, **k: pytest.fail("pipeline ran"))
    with pytest.raises(SystemExit):
        vp.main(ARGS)


def test_the_probe_runs_pipeline_on_the_visible_desktop_and_says_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    calls = []

    def pipeline(project, out, imports, expect, **kwargs):
        calls.append((kwargs["desktop_factory"], kwargs["alone"]))
        out.mkdir()
        result = {"status": "ok", "verdict": cr.ACCEPTED, "error": None, "crashes": []}
        (out / "result.json").write_text(json.dumps(result), encoding="utf-8")
        return result

    monkeypatch.setattr(cr, "pipeline", pipeline)
    monkeypatch.setitem(vp.PROBES, "test-probe", "A probe that only this test allows.")
    args = [a if a != "o" else str(tmp_path / "o") for a in ARGS]
    assert vp.main(["--probe", "test-probe", *args]) == 0
    assert calls == [(vp.VisibleDesktop, True)]
    saved = json.loads((tmp_path / "o" / "result.json").read_text(encoding="utf-8"))
    assert saved["desktop"] == "visible"
    assert saved["probe"] == "test-probe"
    capsys.readouterr()


def test_no_probe_is_allowed_until_a_commit_adds_one() -> None:
    assert vp.PROBES == {}


def test_only_the_probe_refuses_to_run_beside_another_ea_pgm() -> None:
    assert vp.VisibleDesktop.refuses_other_ea_pgm
    assert not cd.Win32Desktop.refuses_other_ea_pgm


def test_only_the_probe_replaces_the_hidden_desktop() -> None:
    assert issubclass(vp.VisibleDesktop, cd.Win32Desktop)
    assert "Default" not in cd.Win32Desktop._make_desktop.__code__.co_consts
