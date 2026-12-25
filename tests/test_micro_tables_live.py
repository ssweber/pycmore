"""Live test that EA1-PGM 4.51 exports the files in `tests/fixtures/cmore-micro/v4.51/tables`.

    PYCMORE_LIVE=1 uv run pytest tests/test_micro_tables_live.py

Only one run at a time may use EA1-PGM. The test imports none of the files. The button Import of EA1-PGM
saves the folder of the file in the user's registry, and the runner may not change that.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "devtools"))

import cmore_desktop as cd  # noqa: E402

from pycmore._xls import read_xls  # noqa: E402

from .micro_tables import write_project, write_quoted_project  # noqa: E402

pytestmark = pytest.mark.cmore

TABLES = Path(__file__).parent / "fixtures" / "cmore-micro" / "v4.51" / "tables"


def export(project: Path, out: Path, *options: str) -> None:
    """Export *project* to *out*, and check that the run changed nothing of the user."""
    if not cd.MICRO.exe.is_file():
        pytest.fail(f"This test needs C-more Micro 4.51, and there is no {cd.MICRO.exe}.")
    script = ROOT / "devtools" / "micro_export_tables.py"
    command = [sys.executable, str(script), str(project), "--out", str(out), *options]
    done = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stderr
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    assert result["changed_outside"] == {"files": [], "registry": []}


def test_ea1_pgm_does_not_double_the_quotes_of_a_tag_name(tmp_path: Path) -> None:
    project, out = tmp_path / "quotes.mgp", tmp_path / "out"
    write_quoted_project(project)
    export(project, out, "--kind", "tags")
    assert (out / "tags.CSV").read_bytes() == (TABLES / "tags_quotes.CSV").read_bytes()


def test_ea1_pgm_exports_the_fixtures(tmp_path: Path) -> None:
    project, out = tmp_path / "tables.mgp", tmp_path / "out"
    write_project(project)
    export(project, out)
    assert (out / "tags.CSV").read_bytes() == (TABLES / "tags.CSV").read_bytes()
    for name, fixture in (("tags-xls", "tags"), ("messages", "messages"), ("alarms", "alarms")):
        assert read_xls(out / f"{name}.XLS") == read_xls(TABLES / f"{fixture}.XLS")
