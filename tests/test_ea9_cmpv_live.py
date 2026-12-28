"""Live tests of `convert_ea9` and `pycmore convert-screens`: what they leave alone and behind.

Run them only while C-more is closed, with PYCMORE_LIVE=1. Each test takes less than a minute.
tests/test_ea9_project_live.py checks what the converted project contains.

`convert_ea9` takes no lock, so each test takes the runner's lock for it. The tests only read the
registry key of C-more.
"""

from __future__ import annotations

import _thread
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from pycmore.cli import EXIT_CMORE, EXIT_OK, Env, main
from pycmore.ea9 import cmpv
from pycmore.ea9.cmpv import ConversionError, convert_ea9
from pycmore.ea9.project import write_ea9
from pycmore.live import _hidden
from pycmore.live._win32 import Win32System
from tests.ea9_candidates import build_ea9_project
from tests.test_cmore_runner import EA9_SAMPLE, _ea_pgm_pids, cd, cr
from tests.test_isolation_live import open_copy, settled_files, working_files

pytestmark = pytest.mark.cmore

SETTINGS = r"Software\WinSystem\EA-PGM 9.3.0.111"
"""The registry key where C-more 9.03 keeps its settings."""


def read_settings() -> dict[str, tuple[int, Any]]:
    """Return the type and the data of each value under `SETTINGS`, by its path."""
    assert sys.platform == "win32"
    import winreg

    found: dict[str, tuple[int, Any]] = {}

    def read(path: str) -> None:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_READ) as key:
            keys, values, _ = winreg.QueryInfoKey(key)
            for n in range(values):
                name, data, kind = winreg.EnumValue(key, n)
                found[f"{path}\\{name}"] = (kind, data)
            names = [winreg.EnumKey(key, n) for n in range(keys)]
        for name in names:
            read(f"{path}\\{name}")

    read(SETTINGS)
    return found


def temp_names() -> set[str]:
    """Return the names in %TEMP% that belong to C-more or to `convert_ea9`."""
    starts = ("CMv9", "pycmore-ea-", "pycmore-convert-")
    return {p.name for p in Path(tempfile.gettempdir()).iterdir() if p.name.startswith(starts)}


@pytest.fixture
def lock() -> Iterator[cd.CmoreLock]:
    """Hold every slot of the C-more lock, and check that the test leaves no EA-PGM and no folder
    behind."""
    with cd.CmoreLock(cd.default_lock_path(), "live test of convert_ea9", alone=True) as held:
        assert _ea_pgm_pids() == set(), "These tests run only while no C-more runs."
        before = temp_names()
        yield held
        assert _ea_pgm_pids() == set()
        # A session of the test may have deleted folders of runs that have ended.
        assert temp_names() <= before


@pytest.fixture
def source(tmp_path: Path) -> Path:
    path = tmp_path / "station.eap9"
    write_ea9(path, *build_ea9_project())
    return path


def test_a_conversion_leaves_another_c_more_and_the_settings_alone(
    tmp_path: Path, lock: cd.CmoreLock, source: Path
) -> None:
    target = tmp_path / "station.cmpv"
    with cd.cmore_session("convert_ea9 next to another C-more", held=lock) as (first, first_pid):
        session = open_copy(first, first_pid, tmp_path / "first")
        files = settled_files(first)
        assert "EA_.mdb" in files
        settings, names, windows = read_settings(), temp_names(), first.windows(first_pid)
        assert settings

        result = convert_ea9(source, target, timeout=cr.STEP_TIMEOUT)

        assert _ea_pgm_pids() == {first_pid}
        assert working_files(first) == files
        assert first.windows(first_pid) == windows
        assert read_settings() == settings
        assert temp_names() == names
        session.close()
        session.check_alive("Close Project")
    numbers = [screen.number for screen in build_ea9_project()[0]]
    assert (result.path, list(result.screens)) == (target.resolve(), numbers)
    assert result.version.startswith("9.3.")
    with zipfile.ZipFile(target) as archive:
        assert {f"Scr{number}.kescr" for number in numbers} <= set(archive.namelist())


def test_a_target_that_is_open_in_another_c_more_is_refused(
    tmp_path: Path, lock: cd.CmoreLock, source: Path
) -> None:
    target = tmp_path / "Fixture.cmpv"  # The project that `open_copy` opens is fixture.cmpv.
    target.write_bytes(b"old")
    with cd.cmore_session("convert_ea9 to an open project", held=lock) as (first, first_pid):
        assert isinstance(first, cd.Win32Desktop)

        class OnHiddenDesktop(Win32System):
            """Reads the titles on the hidden desktop, where the other C-more is."""

            def titles(self, pid: int) -> list[tuple[str, str]]:
                return first._thread.submit(super().titles, pid).result(timeout=30)

        def convert() -> None:
            cmpv._convert(
                source,
                target,
                overwrite=True,
                exe=_hidden.EA_PGM,
                settings=cr.Settings(),
                desktop_factory=_hidden.Win32Desktop,
                system=OnHiddenDesktop(),
            )

        session = open_copy(first, first_pid, tmp_path / "first")
        with pytest.raises(ConversionError) as caught:
            convert()
        assert caught.value.code == "target_open"
        assert f"(pid {first_pid})" in str(caught.value)
        assert _ea_pgm_pids() == {first_pid}
        assert target.read_bytes() == b"old"
        session.close()
        session.check_alive("Close Project")
        convert()  # That C-more shows no project any more.
    assert zipfile.is_zipfile(target)


def test_ctrl_c_ends_the_c_more_of_the_conversion(
    tmp_path: Path, lock: cd.CmoreLock, source: Path
) -> None:
    target = tmp_path / "station.cmpv"
    target.write_bytes(b"old")
    seen: list[set[int]] = []

    def interrupt() -> None:
        seen.append(_ea_pgm_pids())
        _thread.interrupt_main()

    timer = threading.Timer(8.0, interrupt)  # C-more converts the file at that time.
    timer.start()
    try:
        with pytest.raises(KeyboardInterrupt):
            convert_ea9(source, target, overwrite=True)
    finally:
        timer.cancel()
    assert [len(pids) for pids in seen] == [1]
    assert target.read_bytes() == b"old"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["station.cmpv", "station.eap9"]


def test_a_project_for_another_panel_is_refused_with_a_picture(
    tmp_path: Path, lock: cd.CmoreLock
) -> None:
    if not EA9_SAMPLE.is_file():
        pytest.skip(f"{EA9_SAMPLE} is not installed")
    target = tmp_path / "sample.cmpv"
    target.write_bytes(b"old")
    with pytest.raises(ConversionError) as caught:
        convert_ea9(EA9_SAMPLE, target, overwrite=True, timeout=cr.STEP_TIMEOUT)
    picture = caught.value.picture
    assert picture is not None
    try:
        assert caught.value.code == "panel"
        assert picture.read_bytes().startswith(b"\x89PNG")
    finally:
        picture.unlink()
    assert target.read_bytes() == b"old"
    assert [p.name for p in tmp_path.iterdir()] == ["sample.cmpv"]


# ---------------------------------------------------------------- the command


def start_command(temp: Path, *argv: str | Path) -> subprocess.Popen[str]:
    """Start `pycmore convert-screens` in a process of its own, with *temp* as its %TEMP%."""
    temp.mkdir()
    return subprocess.Popen(
        [sys.executable, "-m", "pycmore.cli", "convert-screens", *map(str, argv)],
        env=os.environ | {"TEMP": str(temp), "TMP": str(temp)},
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )


def test_the_command_converts_a_file(tmp_path: Path, lock: cd.CmoreLock, source: Path) -> None:
    settings = read_settings()
    process = start_command(tmp_path / "temp", source, "--json")
    try:
        out, _ = process.communicate(timeout=4 * cr.STEP_TIMEOUT)
    finally:
        process.kill()  # Its C-more ends with it. Without this, both would outlive a failed test.
    assert process.returncode == EXIT_OK, out
    result = json.loads(out)
    target = tmp_path / "station.cmpv"
    assert result["path"] == str(target.resolve())
    assert result["screens"] == [screen.number for screen in build_ea9_project()[0]]
    assert result["version"].startswith("9.3.")
    with zipfile.ZipFile(target) as archive:
        names = archive.namelist()
    assert {f"Scr{number}.kescr" for number in result["screens"]} <= set(names)
    assert list((tmp_path / "temp").iterdir()) == []
    assert read_settings() == settings


def test_ctrl_c_ends_the_c_more_of_the_command(
    tmp_path: Path, lock: cd.CmoreLock, source: Path
) -> None:
    target = tmp_path / "station.cmpv"
    target.write_bytes(b"old")
    timer = threading.Timer(8.0, _thread.interrupt_main)
    out = io.StringIO()
    timer.start()
    try:
        code = main(["convert-screens", str(source), "--force", "--json"], Env(out=out))
    finally:
        timer.cancel()
    assert (code, json.loads(out.getvalue())["error"]["code"]) == (EXIT_CMORE, "interrupted")
    assert _ea_pgm_pids() == set()
    assert target.read_bytes() == b"old"


def test_the_c_more_of_a_killed_command_ends(
    tmp_path: Path, lock: cd.CmoreLock, source: Path
) -> None:
    target = tmp_path / "station.cmpv"
    target.write_bytes(b"old")
    temp = tmp_path / "temp"
    process = start_command(temp, source, "--force")
    try:
        end = time.monotonic() + 60
        # The working folder of C-more is there once C-more has started.
        while not list(temp.glob("pycmore-ea-*/CMv9 (*)")):
            assert process.poll() is None, process.communicate()[0]
            assert time.monotonic() < end
            time.sleep(0.1)
        assert len(_ea_pgm_pids()) == 1
    finally:
        process.kill()
        process.communicate(timeout=30)
    end = time.monotonic() + 30
    while (pids := _ea_pgm_pids()) and time.monotonic() < end:
        time.sleep(0.2)
    assert pids == set()
    assert target.read_bytes() == b"old"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["station.cmpv", "station.eap9", "temp"]
