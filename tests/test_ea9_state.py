"""Tests of devtools/ea9_state.py: what a run of the EA9 simulator may leave and delete."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import ea9_state  # noqa: E402
import micro_state  # noqa: E402


@pytest.fixture
def default(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The folder of the simulator in a home folder that the test made, with one file of the user."""
    home = tmp_path.resolve() / "home"
    cmore = home / "Documents" / "AutomationDirect" / "C-more"
    folder = cmore / "Simulation" / "Default"
    (folder / "SD1").mkdir(parents=True)
    (folder / "SD1" / "own.csv").write_text("mine")
    (cmore / "Project").mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.setattr(ea9_state, "DEFAULT", folder)
    monkeypatch.setattr(ea9_state, "user_folders", lambda: [cmore])
    monkeypatch.setattr(ea9_state, "_KEYS", (r"Software\WinSystem\pycmore test",))
    return folder


def test_only_the_new_files_in_the_folder_of_the_simulator_are_deleted(default: Path) -> None:
    result: dict[str, Any] = {}
    made = default / "SD1" / "Log" / "log.csv"
    with ea9_state.guard(result):
        made.parent.mkdir()
        made.write_text("new")
    assert not made.exists()
    assert made.parent.is_dir()
    assert (default / "SD1" / "own.csv").read_text() == "mine"
    assert result["simulator_files"] == [str(made)]
    assert result["changed_outside"]["files"] == []


def test_the_new_files_are_deleted_after_an_error_too(default: Path) -> None:
    with pytest.raises(KeyError), ea9_state.guard({}):
        (default / "new.csv").write_text("new")
        raise KeyError
    assert not (default / "new.csv").exists()


@pytest.mark.parametrize("name", ["Simulation/Default/SD1/own.csv", "Project/new.eap9"])
def test_another_change_fails_the_run_and_stays(default: Path, name: str) -> None:
    file = default.parents[1] / name
    with pytest.raises(micro_state.ChangedOutsideError, match=file.name):
        with ea9_state.guard({}):
            file.write_text("changed by the run")
    assert file.read_text() == "changed by the run"


@pytest.mark.skipif(sys.platform != "win32", reason="Only Windows has junctions.")
def test_no_file_is_deleted_through_a_link(default: Path, tmp_path: Path) -> None:
    import _winapi

    other = tmp_path / "other"
    other.mkdir()
    (other / "file.csv").write_text("mine")
    with pytest.raises(micro_state.ChangedOutsideError), ea9_state.guard({}):
        _winapi.CreateJunction(str(other), str(default / "link"))
    assert (other / "file.csv").exists()


@pytest.mark.skipif(sys.platform != "win32", reason="Only Windows has junctions.")
def test_nothing_is_deleted_if_the_folder_itself_is_a_link(default: Path, tmp_path: Path) -> None:
    import _winapi

    real = tmp_path / "real"
    default.rename(real)
    _winapi.CreateJunction(str(real), str(default))
    with pytest.raises(micro_state.ChangedOutsideError, match="new.csv"), ea9_state.guard({}):
        (real / "new.csv").write_text("new")
    assert (real / "new.csv").exists()
