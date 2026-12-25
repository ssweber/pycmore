"""Tests of how pycmore finds the folder of an installed C-more program, with a fake registry."""

from __future__ import annotations

import dataclasses
import os
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

from pycmore.ea9 import _theme_file, cmpv
from pycmore.ea9._theme_file import read_theme
from pycmore.live import _programs
from pycmore.live._editors import EDITORS
from pycmore.live._programs import ProgramError, program_folder

VERSIONS = {"cm5": (9, 3, 0, 111), "ea9": (6, 80, 0, 0), "micro": (4, 51, 0, 0)}
TITLES = {
    "cm5": "C-more HMI Ver9.03",
    "ea9": "C-more Programming Software Ver6.80",
    "micro": "C-more micro Programming Software Version 4.51.0.0",
}


class Computer:
    """The installed programs of a test: folders with a program, and entries in Windows' list."""

    def __init__(self, root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.root = root
        self.listed: list[tuple[str, str]] = []
        self.versions: dict[Path, tuple[int, ...]] = {}
        for key, editor in EDITORS.items():
            usual = root / "usual" / key / editor.exe_name
            monkeypatch.setitem(EDITORS, key, dataclasses.replace(editor, exe=usual))
        self.project = root / "project"
        self.project.mkdir()
        (self.project / ".git").mkdir()
        monkeypatch.chdir(self.project)

    def install(
        self, key: str, folder: str, version: tuple[int, ...] | None = None, title: str = ""
    ) -> Path:
        """Put the program *key* into *folder*. Add it to Windows' list if *title* is not ""."""
        path = self.root / folder
        path.mkdir(parents=True, exist_ok=True)
        exe = path / EDITORS[key].exe_name
        exe.write_bytes(b"")
        self.versions[exe] = version or VERSIONS[key]
        if title:
            self.listed.append((title, f"{path}{os.sep}"))
        return path

    def usual(self, key: str) -> Path:
        return self.install(key, f"usual/{key}")

    def settings(self, text: str, name: str = "pycmore.toml") -> Path:
        path = self.project / name
        path.write_text(text, encoding="utf-8")
        return path

    def find(self, key: str) -> Path:
        return program_folder(
            key, installed=lambda: self.listed, file_version=lambda exe: self.versions.get(exe)
        )

    def refused(self, key: str) -> ProgramError:
        with pytest.raises(ProgramError) as caught:
            self.find(key)
        return caught.value


@pytest.fixture
def computer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Computer:
    return Computer(tmp_path, monkeypatch)


@pytest.mark.parametrize("key", ["cm5", "ea9", "micro"])
def test_windows_list_comes_before_the_usual_folder(computer: Computer, key: str) -> None:
    computer.usual(key)
    listed = computer.install(key, "listed", title=TITLES[key])
    assert computer.find(key) == listed


@pytest.mark.parametrize("key", ["cm5", "ea9", "micro"])
def test_the_usual_folder_without_a_list(computer: Computer, key: str) -> None:
    usual = computer.usual(key)
    assert computer.find(key) == usual


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows splits a path at a backslash")
def test_a_folder_of_the_list_in_quotes_with_a_backslash(computer: Computer) -> None:
    path = computer.install("cm5", "listed")
    computer.listed.append((TITLES["cm5"], f'"{path}\\"'))
    assert computer.find("cm5") == path


def test_a_folder_of_the_list_that_is_gone_is_skipped(computer: Computer) -> None:
    computer.listed.append((TITLES["cm5"], str(computer.root / "gone")))
    computer.listed.append((TITLES["cm5"], ""))
    usual = computer.usual("cm5")
    assert computer.find("cm5") == usual


def test_the_supported_version_of_several(computer: Computer) -> None:
    computer.install("cm5", "old", (9, 1, 0, 103), "C-more HMI Ver9.01")
    computer.install("cm5", "older", (8, 23, 0, 1), "C-more HMI Ver8.23")
    right = computer.install("cm5", "right", title=TITLES["cm5"])
    assert computer.find("cm5") == right


def test_only_other_versions(computer: Computer) -> None:
    old = computer.install("cm5", "old", (9, 1, 0, 103), "C-more HMI Ver9.01")
    computer.install("cm5", "older", (8, 23, 0, 1), "C-more HMI Ver8.23")
    error = computer.refused("cm5")
    assert error.code == "version"
    assert f"{old} (file version 9.1.0.103)" in str(error)
    assert "file version 8.23.0.1" in str(error)


def test_the_list_entries_of_other_products_do_not_count(computer: Computer) -> None:
    for title in ("C-more CM5 USB Driver Ver 1.0.0.5", TITLES["ea9"], TITLES["micro"]):
        computer.install("cm5", "other", title=title)
    assert computer.refused("cm5").code == "no_cmore"


def test_nothing_found(computer: Computer) -> None:
    gone = computer.root / "gone"
    computer.listed.append((TITLES["cm5"], str(gone)))
    error = computer.refused("cm5")
    assert error.code == "no_cmore"
    for part in (str(gone), str(computer.root / "usual" / "cm5"), "pycmore.toml", "cm5 ="):
        assert part in str(error)


@pytest.mark.parametrize(
    ("name", "header"), [("pycmore.toml", "programs"), ("pyproject.toml", "tool.pycmore.programs")]
)
def test_the_setting_comes_first(computer: Computer, name: str, header: str) -> None:
    computer.install("cm5", "listed", title=TITLES["cm5"])
    mine = computer.install("cm5", "mine")
    computer.settings(f"[{header}]\ncm5 = '{mine}'\n", name)
    assert computer.find("cm5") == mine


def test_a_relative_folder_counts_from_the_file(
    computer: Computer, monkeypatch: pytest.MonkeyPatch
) -> None:
    mine = computer.install("micro", "project/tools/micro")
    computer.settings("[programs]\nmicro = 'tools/micro'\n")
    below = computer.project / "screens"
    below.mkdir()
    monkeypatch.chdir(below)
    assert computer.find("micro") == mine


def test_a_file_without_the_table_does_not_end_the_search(
    computer: Computer, monkeypatch: pytest.MonkeyPatch
) -> None:
    mine = computer.install("cm5", "mine")
    computer.settings(f"[programs]\ncm5 = '{mine}'\n")
    below = computer.project / "screens"
    below.mkdir()
    (below / "pycmore.toml").write_text("border = 1\n", encoding="utf-8")
    monkeypatch.chdir(below)
    assert computer.find("cm5") == mine


def test_a_program_that_the_table_leaves_out(computer: Computer) -> None:
    computer.settings("[programs]\ncm5 = 'nowhere'\n")
    usual = computer.usual("ea9")
    assert computer.find("ea9") == usual


@pytest.mark.parametrize(
    ("version", "code", "problem"),
    [(None, "settings", "there is no"), ((9, 1, 0, 103), "settings", "file version 9.1.0.103")],
)
def test_a_set_folder_without_the_program_never_falls_back(
    computer: Computer, version: tuple[int, ...] | None, code: str, problem: str
) -> None:
    computer.usual("cm5")
    computer.install("cm5", "listed", title=TITLES["cm5"])
    if version:
        computer.install("cm5", "project/mine", version)
    path = computer.settings("[programs]\ncm5 = 'mine'\n")
    error = computer.refused("cm5")
    assert error.code == code
    assert str(error).startswith(f"cm5 in [programs] ({path}:2) names {path.parent / 'mine'}")
    assert problem in str(error)


@pytest.mark.parametrize(
    ("text", "line", "problem"),
    [
        ("[programs]\ncm6 = 'x'\n", 2, "Did you mean cm5?"),
        ("[programs]\ncm5 = 9\n", 2, "Write the folder in quotes"),
        ("programs = 'x'\n", 1, "Write [programs] and the keys below it."),
        ('[programs]\ncm5 = "C:\\Programs"\n', 2, "This is not valid TOML"),
    ],
)
def test_a_mistake_in_the_file(computer: Computer, text: str, line: int, problem: str) -> None:
    computer.usual("cm5")
    path = computer.settings(text)
    message = str(computer.refused("cm5"))
    assert message.startswith(f"{path}:{line}: ")
    assert problem in message


@pytest.mark.parametrize(
    ("name", "text", "line", "problem"),
    [
        ("pycmore.toml", "[program]\ncm5 = 'x'\n", 1, "Did you mean programs?"),
        ("pycmore.toml", "[Programs]\ncm5 = 'x'\n", 1, "Did you mean programs?"),
        ("pycmore.toml", "[paths]\ncm5 = 'x'\n", 1, "Did you mean programs?"),
        ("pycmore.toml", "cm5 = 'x'\n", 1, "Write cm5 below the header [programs]."),
        ("pycmore.toml", "[panel_4in]\ncm5 = 'x'\n", 2, "Write cm5 below the header [programs]."),
        ("pycmore.toml", "[panel_4in.programs]\n", 1, "[programs] is for every panel."),
        ("pycmore.toml", "[tool.pycmore.programs]\ncm5 = 'x'\n", 1, "Remove it."),
        ("pyproject.toml", "[tool.pycmore]\ncm5 = 'x'\n", 2, "[tool.pycmore.programs]."),
        ("pyproject.toml", "[tool.pycmore.program]\ncm5 = 'x'\n", 1, "Did you mean programs?"),
    ],
)
def test_a_misplaced_table_stops_the_search_and_the_panel(
    computer: Computer, name: str, text: str, line: int, problem: str
) -> None:
    computer.usual("cm5")
    path = computer.settings(text, name)
    error = computer.refused("cm5")
    assert error.code == "settings"
    assert str(error).startswith(f"{path}:{line}: ")
    assert problem in str(error)
    assert read_theme("", small=False).problems == (str(error),)


def test_a_mistake_in_the_theme_does_not_stop_the_search(computer: Computer) -> None:
    usual = computer.usual("cm5")
    computer.settings("fram = 'raised'\nborder = 'no'\n[panel_4in]\ntheme = 'classic'\n")
    assert computer.find("cm5") == usual


def test_the_theme_reads_past_a_file_with_only_the_table(computer: Computer) -> None:
    below = computer.project / "screens"
    below.mkdir()
    computer.settings("border = 3\n")
    (below / "pycmore.toml").write_text("[programs]\ncm5 = 'x'\n", encoding="utf-8")
    found = read_theme(str(below / "panel.py"), small=False)
    # `panel.py` is not there, so the search starts at the current folder.
    assert found.path == computer.project / "pycmore.toml"
    script = below / "panel.py"
    script.write_text("", encoding="utf-8")
    found = read_theme(str(script), small=False)
    assert (found.path, found.theme.border, found.problems) == (
        computer.project / "pycmore.toml",
        3,
        (),
    )


def test_the_theme_and_the_table_in_one_file(computer: Computer) -> None:
    path = computer.settings("border = 3\n[programs]\ncm5 = 'x'\n")
    found = read_theme("", small=False)
    assert (found.path, found.theme.border, found.problems) == (path, 3, ())


@pytest.mark.parametrize("before", ["", "border = 3\n"])
def test_the_theme_reports_a_mistake_in_the_table(computer: Computer, before: str) -> None:
    path = computer.settings(f"{before}[programs]\ntheme = 'classic'\n")
    line = before.count("\n") + 2
    (problem,) = read_theme("", small=False).problems
    assert problem.startswith(f"{path}:{line}: 'theme' is not a key of [programs].")


def test_the_keys_of_the_table_are_the_programs() -> None:
    assert _theme_file.PROGRAM_KEYS == tuple(EDITORS)


def test_the_conversion_looks_for_c_more_only_without_exe(
    computer: Computer, monkeypatch: pytest.MonkeyPatch
) -> None:
    looked: Callable[[], list[tuple[str, str]]] = lambda: computer.listed
    monkeypatch.setattr(_programs, "installed_programs", looked)
    monkeypatch.setattr(_programs, "_read_version", computer.versions.get)
    folder = computer.install("cm5", "listed", title=TITLES["cm5"])
    assert cmpv._installed_exe() == folder / "EA-PGM.exe"
    computer.listed.clear()
    with pytest.raises(cmpv.ConversionError) as caught:
        cmpv._installed_exe()
    assert caught.value.code == "no_cmore"
    assert "pycmore.toml" in str(caught.value)
    assert str(caught.value).endswith("or pass the path of its EA-PGM.exe as exe.")
