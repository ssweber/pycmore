"""Tests of devtools/ea9_state.py: a run of the EA9 simulator deletes no file and names each new or changed one."""

from __future__ import annotations

import os
import sys
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import ea9_state  # noqa: E402
import micro_state  # noqa: E402


@pytest.fixture
def default(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The folder of the simulator, with one file of the user, among C-more folders that the test made."""
    cmore = tmp_path / "Documents" / "AutomationDirect" / "C-more"
    folder = cmore / "Simulation" / "Default"
    (folder / "SD1").mkdir(parents=True)
    (folder / "SD1" / "own.csv").write_text("mine")
    (cmore / "Project").mkdir()
    monkeypatch.setattr(ea9_state, "user_folders", lambda: [cmore])
    monkeypatch.setattr(ea9_state, "_KEYS", (r"Software\WinSystem\pycmore test",))
    return folder


@contextmanager
def run_that_fails(name: str) -> Generator[None]:
    """A run during which the file *name* appears or changes."""
    with pytest.raises(micro_state.ChangedOutsideError, match=name):
        with micro_state.guard({}, ea9_state.take):
            yield


def test_a_new_file_stays_and_the_run_names_it(default: Path) -> None:
    """The run, the user's own simulator or Explorer can have made it."""
    made = default / "SD1" / "Log" / "log.csv"
    with run_that_fails("log.csv"):
        made.parent.mkdir()
        made.write_text("new")
    assert made.read_text() == "new"


def test_a_new_file_stays_after_an_error_too(default: Path) -> None:
    with pytest.raises(KeyError) as caught, micro_state.guard({}, ea9_state.take):
        (default / "new.csv").write_text("new")
        raise KeyError
    assert (default / "new.csv").exists()
    assert "new.csv" in caught.value.__notes__[0]


def test_two_runs_side_by_side_delete_no_file_of_each_other(default: Path) -> None:
    with run_that_fails("second.csv"):
        with run_that_fails("second.csv"):
            (default / "second.csv").write_text("of the second run")
        assert (default / "second.csv").exists()
    assert (default / "second.csv").exists()


@pytest.mark.parametrize("name", ["Simulation/Default/SD1/own.csv", "Project/new.eap9"])
def test_another_change_fails_the_run_and_stays(default: Path, name: str) -> None:
    file = default.parents[1] / name
    with run_that_fails(file.name):
        file.write_text("changed by the run")
    assert file.read_text() == "changed by the run"


def test_a_file_from_before_stays_if_its_folder_gets_another_case(default: Path) -> None:
    lower = default.with_name("default")
    with run_that_fails("own.csv"):
        os.rename(default, lower)
    assert (lower / "SD1" / "own.csv").read_text() == "mine"


@pytest.mark.skipif(sys.platform != "win32", reason="Only Windows has junctions.")
def test_a_file_behind_a_new_link_stays(default: Path, tmp_path: Path) -> None:
    import _winapi

    other = tmp_path / "other"
    other.mkdir()
    (other / "file.csv").write_text("mine")
    with run_that_fails("link"):
        _winapi.CreateJunction(str(other), str(default / "link"))
    assert (other / "file.csv").exists()
