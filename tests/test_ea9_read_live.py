"""Live test that a script of `pycmore write-script` makes a project that the EA9 editor and C-more 9.03 open.

    PYCMORE_LIVE=1 uv run pytest tests/test_ea9_read_live.py

The old project is `tests/fixtures/ea9/v6.80/fields.eap9`, which the EA9 editor saved. The test also saves the project of
`tests/ea9_fields.py` in the editor again and compares it with the fixture.
"""

from __future__ import annotations

import runpy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import cmore_desktop as cd  # noqa: E402
import cmore_runner as cr  # noqa: E402

from pycmore.cli import EXIT_OK, main  # noqa: E402
from pycmore.screens import read_ea9  # noqa: E402

from . import ea9_fields, simulator_project  # noqa: E402
from .test_ea9_read import FIXTURE  # noqa: E402

pytestmark = pytest.mark.cmore


@pytest.fixture(autouse=True)
def _program() -> None:
    if not cd.EA9.exe.is_file():
        pytest.fail(f"These tests need the EA9 editor 6.80, and there is no {cd.EA9.exe}.")


def test_the_editor_saves_the_fixture_again(tmp_path: Path) -> None:
    ea9_fields.write(tmp_path / "written.eap9")
    result = cr.open_project(
        tmp_path / "written.eap9", tmp_path / "out", save_as="saved.eap9", editor=cd.EA9
    )
    assert result["status"] == "ok", result["error"]
    new, old = read_ea9(tmp_path / "out" / "saved.eap9"), read_ea9(FIXTURE)
    assert (new.screens, new.tags) == (old.screens, old.tags)


@pytest.mark.filterwarnings("ignore::pycmore.screens.LayoutWarning")
def test_the_editor_and_c_more_open_the_project_of_a_script(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    old, _ = simulator_project.write(tmp_path)
    assert main(["write-script", old.name, "old.py"]) == EXIT_OK
    runpy.run_path("old.py")
    new = tmp_path / f"{old.stem} tidy.eap9"
    result = cr.open_project(new, tmp_path / "ea9", save_as="saved.eap9", editor=cd.EA9)
    assert result["status"] == "ok", result["error"]
    screens = {(s.number, s.title): len(s.objects) for s in read_ea9(new).screens}
    saved = read_ea9(tmp_path / "ea9" / "saved.eap9")
    assert {(s.number, s.title): len(s.objects) for s in saved.screens} == screens
    # The command takes no lock by itself.
    with cd.CmoreLock(cd.default_lock_path(), "live test of a script of an .eap9 file"):
        assert main(["convert-screens", new.name]) == EXIT_OK
    assert new.with_suffix(".cmpv").is_file()
