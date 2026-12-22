"""Live tests that a session's EA-PGM leaves the working folder of another EA-PGM alone.

Run them only while no EA-PGM runs:

    PYCMORE_LIVE=1 uv run pytest tests/test_isolation_live.py

EA-PGM keeps the open project in `%TEMP%\\CMv9 (<main window handle>)`. After a new EA-PGM has
started, the folder of an earlier one is gone. The runner gives its EA-PGM a temp folder of its
own, and these tests check that this protects the other folders. Both tests fail, before
anything starts, if an EA-PGM already runs. They take every slot of the C-more lock, so no second
run of the runner starts beside them.

Each test also prints the WebView2 user data folders that the session's EA-PGM uses. Two
EA-PGMs that use one such folder may share a browser process. Nothing is asserted about it.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.test_cmore_runner import FIXTURES, _ea_pgm_pids, cd, cr

pytestmark = pytest.mark.cmore


class SoleDesktop(cd.Win32Desktop):
    """A hidden desktop whose session refuses to start while another EA-PGM runs."""

    refuses_other_ea_pgm = True


@pytest.fixture
def lock() -> Iterator[cd.CmoreLock]:
    """Hold every slot of the C-more lock for the whole test, and check that no EA-PGM runs."""
    owner = "live test of the runner's isolation"
    with cd.CmoreLock(cd.default_lock_path(), owner, alone=True) as held:
        assert _ea_pgm_pids() == set(), (
            "Another EA-PGM runs, and this test could harm its open project. Run the test when "
            "no EA-PGM runs."
        )
        yield held


def open_copy(desktop: cd.Desktop, pid: int, out: Path) -> cr.Session:
    """Open a copy of fixture.cmpv in the EA-PGM *pid* and return the runner's session."""
    out.mkdir()
    copy = out / "fixture.cmpv"
    shutil.copyfile(FIXTURES / "fixture.cmpv", copy)
    session = cr.Session(desktop, pid, out, cr.Settings())
    session.start()
    session.open(copy)
    return session


def working_files(desktop: cd.Desktop) -> dict[str, str]:
    """Return each path in the working folder of *desktop*'s EA-PGM, with the sha256 of a file
    and ``"folder"`` for a folder."""
    assert desktop.temp_folder is not None
    [folder] = desktop.temp_folder.glob("CMv9 (*)")
    return {
        p.relative_to(folder).as_posix(): "folder" if p.is_dir() else cr.sha256(p)
        for p in folder.rglob("*")
    }


def settled_files(desktop: cd.Desktop, timeout: float = 60.0) -> dict[str, str]:
    """Return ``working_files`` once two calls, one second apart, return the same.

    EA-PGM unpacks the project into the folder for a moment while it opens it. Raise
    TimeoutError if the folder still changes after *timeout* seconds.
    """
    end = time.monotonic() + timeout
    last: dict[str, str] | None = None
    while time.monotonic() < end:
        try:
            files = working_files(desktop)
        except OSError:  # A file disappeared or was in use while the folder was read.
            files = None
        if files is not None and files == last:
            return files
        last = files
        time.sleep(1.0)
    raise TimeoutError(f"The working folder still changed after {timeout} s.")


def print_webview_folders(desktop: cd.Desktop, capsys: pytest.CaptureFixture) -> None:
    """Print the ``--user-data-dir`` of each msedgewebview2.exe in *desktop*'s job.

    It never fails the test.
    """
    try:
        assert isinstance(desktop, cd.Win32Desktop)
        wanted = " or ".join(f"ProcessId={pid}" for pid in sorted(desktop._job_pids()))
        query = (
            f"@(Get-CimInstance Win32_Process -Filter '{wanted}' | "
            "Where-Object Name -eq 'msedgewebview2.exe' | "
            "ForEach-Object { [string]$_.CommandLine }) | ConvertTo-Json -Compress"
        )
        done = subprocess.run(
            ["powershell", "-NoProfile", "-Command", query],
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
        )
        lines = json.loads(done.stdout or "[]")
        lines = [lines] if isinstance(lines, str) else lines
        found = [re.search(r'--user-data-dir=("[^"]*"|\S+)', line) for line in lines]
        folders = sorted({m.group(1).strip('"') if m else "not given" for m in found})
        text = f"{len(lines)} msedgewebview2.exe in the job, user data folders: {folders}"
    except Exception as exc:
        text = f"could not read the WebView2 user data folders: {type(exc).__name__}: {exc}"
    with capsys.disabled():
        print(f"\n{text}")


def test_a_session_leaves_the_users_temp_folder_alone(
    tmp_path: Path, lock: cd.CmoreLock, capsys: pytest.CaptureFixture
) -> None:
    temp = Path(tempfile.gettempdir())

    def names() -> set[str]:
        return {p.name for p in temp.iterdir() if p.name.startswith("CMv9")}

    decoy = temp / "CMv9 (DEADBEEF)"
    decoy.mkdir()  # It raises if the folder exists, so the test deletes only its own folder.
    try:
        file = decoy / "EA_.mdb"
        file.write_bytes(b"decoy")
        written = file.stat().st_mtime_ns
        before = names()
        with cd.cmore_session("isolation", desktop_factory=SoleDesktop, held=lock) as (
            desktop,
            pid,
        ):
            session = open_copy(desktop, pid, tmp_path / "out")
            private = desktop.temp_folder
            assert private is not None
            print_webview_folders(desktop, capsys)
            assert "EA_.mdb" in settled_files(desktop)
            assert names() == before
            session.close()
        assert names() == before
        assert [p.name for p in decoy.iterdir()] == ["EA_.mdb"]
        assert file.read_bytes() == b"decoy"
        assert file.stat().st_mtime_ns == written
        assert not private.exists()
    finally:
        if decoy.exists():
            shutil.rmtree(decoy)


def test_a_second_ea_pgm_leaves_the_open_project_of_the_first_alone(
    tmp_path: Path, lock: cd.CmoreLock, capsys: pytest.CaptureFixture
) -> None:
    # The decoy stands only for a folder that EA-PGM finds by its name in %TEMP%. EA-PGM could
    # also find the folder of an earlier run in another way, such as a path that it stored.
    with cd.cmore_session("first", desktop_factory=SoleDesktop, held=lock) as (first, first_pid):
        session = open_copy(first, first_pid, tmp_path / "first")
        before = settled_files(first)
        assert "EA_.mdb" in before
        with cd.cmore_session("second", held=lock) as (second, second_pid):
            assert second.other_ea_pgm
            other = open_copy(second, second_pid, tmp_path / "second")
            print_webview_folders(second, capsys)
            assert working_files(first) == before
            other.close()
        assert first.alive(first_pid)
        assert working_files(first) == before
        session.close()
        session.check_alive("Close Project")
