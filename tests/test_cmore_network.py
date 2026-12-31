"""Tests of devtools/cmore_network.py: which addresses a hidden C-more may contact.

Every address is from 192.0.2.0/24 or 2001:db8::/32, which are reserved for examples.
"""

from __future__ import annotations

import socket
import struct
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from tests.test_cmore_desktop import EXE, FakeDesktop, cd

import cmore_network as net  # isort: skip  # test_cmore_desktop adds devtools to the path.

PANEL, OTHER = "192.0.2.7", "192.0.2.8"
SAVED = f"33633,1,{PANEL},,9999,1"


class Networked(FakeDesktop):
    """A fake that has saved *saved* and is connected to *remotes* once it runs."""

    def __init__(self, saved: str = SAVED, remotes: set[str] | None = None) -> None:
        super().__init__()
        self._saved, self._remotes = saved, remotes or set()
        self.program = "EA-PGM.exe"
        self.table: dict[str, str] = {}

    def neighbors(self) -> dict[str, str]:
        return self.table

    def saved_panels(self, exe: Path) -> dict[str, str]:
        return {"Info_1": self._saved}

    def connections(self) -> set[net.Connection]:
        if not self.process_runs:
            return set()
        return {(self.program, address) for address in self._remotes}


def allow(folder: Path, *lines: str) -> Path:
    """Write the allow file, and return the path of a lock in the same folder."""
    (folder / net.ALLOWED_FILE).write_text("\n".join(lines), encoding="utf-8")
    return folder / "cmore.lock"


def run(desktop: FakeDesktop, lock: Path, editor: cd.Editor = cd.CM5) -> None:
    with cd.cmore_session(
        "test", lock_path=lock, exe=EXE, editor=editor, desktop_factory=lambda: desktop
    ) as (_, pid):
        end = time.monotonic() + 5 * net._POLL
        while time.monotonic() < end:
            if not desktop.alive(pid):
                raise RuntimeError("EA-PGM has ended.")
            time.sleep(0.01)


def test_the_allow_file_has_one_address_on_each_line(tmp_path: Path) -> None:
    assert net.allowed_addresses(tmp_path) == frozenset()
    allow(tmp_path, "# The panel on the bench", f"  {PANEL} ", "", OTHER)
    assert net.allowed_addresses(tmp_path) == {PANEL, OTHER}


def test_the_allow_file_can_have_a_byte_order_mark(tmp_path: Path) -> None:
    (tmp_path / net.ALLOWED_FILE).write_text(f"{PANEL}\n::ffff:{OTHER}", encoding="utf-8-sig")
    assert net.allowed_addresses(tmp_path) == {PANEL, OTHER}


PROGRAMS = {"9.03": (cd.CM5, (9, 3, 0, 111)), "6.80": (cd.EA9, (6, 80, 0, 0))}
PROGRAMS["Micro"] = (cd.MICRO, (*cd.MICRO.version, 0, 0))


@pytest.fixture(params=PROGRAMS)
def editor(request: pytest.FixtureRequest) -> cd.Editor:
    return PROGRAMS[request.param][0]


def ready(desktop: Networked, editor: cd.Editor) -> Networked:
    """Return *desktop* as one that starts *editor*."""
    desktop.version = next(version for known, version in PROGRAMS.values() if known == editor)
    desktop.folder = editor.folder
    return desktop


@pytest.mark.parametrize("encoding", ["utf-16", "utf-16-le", "cp1252"])
def test_a_list_that_is_not_utf_8_starts_nothing(
    tmp_path: Path, editor: cd.Editor, encoding: str
) -> None:
    text = f"# Pr\u00fcfstand\n{PANEL}"
    (tmp_path / net.ALLOWED_FILE).write_text(text, encoding=encoding)
    desktop = ready(Networked(), editor)
    with pytest.raises(net.AllowFileError, match="Write it again as UTF-8") as caught:
        run(desktop, tmp_path / "cmore.lock", editor)
    assert desktop.started == []
    assert net.ALLOWED_FILE in str(caught.value) and PANEL not in str(caught.value)


def test_a_list_that_cannot_be_read_starts_nothing(tmp_path: Path, editor: cd.Editor) -> None:
    (tmp_path / net.ALLOWED_FILE).mkdir()
    desktop = ready(Networked(), editor)
    with pytest.raises(net.AllowFileError, match="could not read"):
        run(desktop, tmp_path / "cmore.lock", editor)
    assert desktop.started == []


class Failing(Networked):
    """A fake whose connections cannot be read after *looks* looks."""

    def __init__(self, error: BaseException, looks: int) -> None:
        super().__init__()
        self._error, self._looks = error, looks

    def connections(self) -> set[net.Connection]:
        if self._looks == 0:
            raise self._error
        self._looks -= 1
        return set()


# SystemExit ends a thread without a message.
@pytest.mark.parametrize("error", [OSError("no table"), ValueError(PANEL), SystemExit()])
def test_a_watch_that_fails_ends_the_session(
    tmp_path: Path, editor: cd.Editor, error: BaseException
) -> None:
    desktop = ready(Failing(error, looks=2), editor)
    with pytest.raises(net.PanelNotAllowedError, match="The runner ended C-more") as caught:
        run(desktop, allow(tmp_path, PANEL), editor)
    assert desktop.started and not desktop.process_runs
    assert PANEL not in str(caught.value)


def test_a_watch_that_cannot_look_at_the_start_starts_nothing(
    tmp_path: Path, editor: cd.Editor
) -> None:
    desktop = ready(Failing(OSError("no table"), looks=0), editor)
    with pytest.raises(net.PanelNotAllowedError, match=r"\(no table\)\. Nothing started"):
        run(desktop, allow(tmp_path, PANEL), editor)
    assert desktop.started == []


def test_the_watch_tries_again_if_c_more_does_not_end(tmp_path: Path) -> None:
    desktop = Networked(remotes={OTHER})
    desktop.shutdown_faults = [OSError("busy"), OSError("busy")]
    with pytest.raises(net.PanelNotAllowedError, match="The runner ended C-more"):
        run(desktop, allow(tmp_path, PANEL))
    assert not desktop.process_runs and desktop.shutdowns >= 3


@pytest.mark.parametrize("remotes", [set(), {OTHER}])
def test_the_error_does_not_say_that_c_more_ended_if_it_did_not(
    tmp_path: Path, remotes: set[str]
) -> None:
    desktop = Networked(remotes=remotes)
    desktop.shutdown_error = cd.DesktopError("pid 4242 (EA-PGM.exe) still ran")
    with pytest.raises(cd.DesktopError if not remotes else net.PanelNotAllowedError) as caught:
        run(desktop, allow(tmp_path, PANEL))
    assert desktop.process_runs
    text = str(caught.value)
    assert "4242" in text and "The runner ended" not in text
    assert ("C-more may still run." in text) == bool(remotes)


def test_the_error_names_the_pid_if_the_session_stopped_at_a_command(tmp_path: Path) -> None:
    desktop = Networked(remotes={OTHER})
    desktop.shutdown_error = cd.DesktopError("pid 4242 (EA-PGM.exe) still ran")
    lock = allow(tmp_path, PANEL)
    with pytest.raises(net.PanelNotAllowedError, match="4242") as caught:
        with cd.cmore_session("test", lock_path=lock, exe=EXE, desktop_factory=lambda: desktop) as (
            _,
            pid,
        ):
            while True:
                desktop.command(1, cd.CLOSE_PROJECT)
                time.sleep(0.01)
    assert str(caught.value).count("C-more may still run.") == 1


def test_the_watch_tries_again_after_a_system_exit(tmp_path: Path) -> None:
    desktop = Networked(remotes={OTHER})
    desktop.shutdown_faults = [SystemExit()]
    with pytest.raises(net.PanelNotAllowedError, match="The runner ended C-more"):
        run(desktop, allow(tmp_path, PANEL))
    assert not desktop.process_runs


def test_c_more_ends_before_the_address_is_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    desktop, ran = Networked(remotes={OTHER}), []
    write = net.Watch._write_refused

    def written(watch: net.Watch) -> None:
        if watch._refused:
            ran.append(desktop.process_runs)
        write(watch)

    monkeypatch.setattr(net.Watch, "_write_refused", written)
    with pytest.raises(net.PanelNotAllowedError):
        run(desktop, allow(tmp_path, PANEL))
    assert ran == [False]


def test_an_address_that_cannot_be_written_is_part_of_the_error(tmp_path: Path) -> None:
    (tmp_path / net.REFUSED_FILE).mkdir()
    with pytest.raises(net.PanelNotAllowedError, match="could not write that file") as caught:
        run(Networked(remotes={OTHER}), allow(tmp_path, PANEL))
    assert OTHER not in str(caught.value)


def test_a_watch_that_hangs_does_not_hold_the_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(net, "_STOP_TIMEOUT", 0.05)
    release, looks = threading.Event(), []

    def connections() -> set[net.Connection]:
        looks.append(True)
        if len(looks) > 1:
            release.wait(5)
        return set()

    watch = net.Watch(tmp_path)
    watch.start(frozenset(), connections, lambda: True)
    try:
        while len(looks) < 2:
            time.sleep(0.01)
        watch.stop()
        with pytest.raises(net.PanelNotAllowedError, match="hangs in a call to Windows"):
            watch.check()
    finally:
        release.set()


def test_the_program_of_a_process_that_ends_during_a_look_is_known(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connections: Any = cd.Win32Desktop.connections
    names = {7: "EA-PGM.exe", 8: "other.exe"}
    desktop = SimpleNamespace(
        _programs={}, _closed=False, _job_pids=lambda: {7}, _process_names=lambda: dict(names)
    )

    def table(pids: set[int]) -> set[tuple[int, str]]:
        names.pop(7, None)  # The process ends, and Windows still lists its connection.
        return {(7, PANEL)}

    monkeypatch.setattr(net, "remote_addresses", table)
    assert connections(desktop) == {("EA-PGM.exe", PANEL)}
    assert connections(desktop) == {("EA-PGM.exe", PANEL)}
    desktop._job_pids = set
    connections(desktop)
    assert desktop._programs == {}  # Windows can give the pid to another program.


def test_no_command_goes_to_c_more_after_a_problem(tmp_path: Path) -> None:
    desktop = Networked()
    desktop.watch = net.Watch(tmp_path)
    desktop.command(1, cd.CLOSE_PROJECT)
    desktop.watch.problem = "It stopped."
    with pytest.raises(net.PanelNotAllowedError, match="It stopped"):
        desktop.command(1, cd.CLOSE_PROJECT)
    assert len(desktop.commands) == 1


def test_a_process_does_not_run_without_a_watch(tmp_path: Path) -> None:
    prepare: Any = cd.Win32Desktop._prepare_process
    desktop = SimpleNamespace(watch=None, editor=cd.CM5)
    with pytest.raises(cd.DesktopError, match="only with a watch"):
        prepare(desktop, 0)
    desktop.watch = net.Watch(tmp_path)
    prepare(desktop, 0)
    desktop.watch.problem = "It stopped."
    with pytest.raises(net.PanelNotAllowedError, match="It stopped"):
        prepare(desktop, 0)


@pytest.mark.parametrize("saved", [SAVED, "33633,1,press-7.example,,9999,1", f"{PANEL}"])
def test_a_saved_panel_that_is_not_allowed_starts_nothing(tmp_path: Path, saved: str) -> None:
    desktop = Networked(saved)
    lock = allow(tmp_path, OTHER)
    with pytest.raises(net.PanelNotAllowedError) as caught:
        run(desktop, lock)
    assert desktop.started == []
    assert not lock.exists()
    text = str(caught.value)
    assert "Info_1" in text and net.ALLOWED_FILE in text
    # The text goes into result.json.
    assert PANEL not in text and "press-7" not in text


@pytest.mark.parametrize("saved", [SAVED, "33633,2,,,9999,1"])
def test_an_allowed_panel_or_none_starts(tmp_path: Path, saved: str) -> None:
    desktop = Networked(saved, {PANEL})
    run(desktop, allow(tmp_path, PANEL))
    assert desktop.started == [EXE]


def test_the_ea9_editor_looks_at_the_saved_panels_too(tmp_path: Path) -> None:
    refused, allowed = ready(Networked(f"{PANEL}\t"), cd.EA9), ready(Networked(PANEL), cd.EA9)
    with pytest.raises(net.PanelNotAllowedError, match="nothing started"):
        run(refused, allow(tmp_path, OTHER), cd.EA9)
    assert refused.started == []
    run(allowed, allow(tmp_path, PANEL), cd.EA9)
    assert allowed.started == [EXE]


def test_the_ea9_editor_does_not_start_if_another_device_has_the_saved_address(
    tmp_path: Path,
) -> None:
    lock = allow(tmp_path, PANEL, OTHER)
    desktop = ready(Networked(PANEL), cd.EA9)
    desktop.table = {PANEL: "00D07C000002", OTHER: "00D07C000001"}
    with pytest.raises(net.PanelNotAllowedError, match="Nothing started") as caught:
        run(desktop, lock, cd.EA9)
    assert desktop.started == [] and PANEL not in str(caught.value)
    desktop.table[PANEL] = desktop.table[OTHER]  # It is the panel, which had both addresses.
    run(desktop, lock, cd.EA9)
    assert desktop.started == [EXE]


@pytest.mark.skipif(sys.platform != "win32", reason="Only Windows has a registry.")
def test_saved_panels_reads_the_values_of_both_editors(monkeypatch: pytest.MonkeyPatch) -> None:
    import winreg

    program = "EA-PGM 0.0.0.0"
    root = rf"Software\pycmore-test\{threading.get_ident()}"
    values = {
        "ConnectionInfo": {"Info_1": SAVED, "_EthernetCount": "1"},
        "Connection": {"Ethernet IPAddress 1": f"{OTHER}\t", "SelectNetwork": "192.0.2.1"},
    }
    real = winreg.OpenKey

    def open_key(key: Any, name: str, *rest: Any) -> Any:
        return real(key, name.replace(r"Software\WinSystem", root), *rest)

    try:
        for folder, found in values.items():
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{root}\{program}\{folder}") as key:
                for name, value in found.items():
                    winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
        monkeypatch.setattr(winreg, "OpenKey", open_key)
        assert net.saved_panels((0, 0, 0, 0)) == {
            "Info_1": SAVED,
            "Ethernet IPAddress 1": f"{OTHER}\t",
        }
    finally:
        monkeypatch.undo()
        for path in (*(rf"{program}\{folder}" for folder in values), program, ""):
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, rf"{root}\{path}".rstrip("\\"))
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, r"Software\pycmore-test")


def test_a_connection_that_is_not_allowed_ends_the_session(tmp_path: Path) -> None:
    desktop = Networked(remotes={PANEL, OTHER})
    lock = allow(tmp_path, PANEL)
    with pytest.raises(net.PanelNotAllowedError, match="The runner ended C-more") as caught:
        run(desktop, lock)
    assert not desktop.process_runs
    assert PANEL not in str(caught.value) and OTHER not in str(caught.value)
    found = (tmp_path / net.REFUSED_FILE).read_text(encoding="utf-8")
    assert OTHER in found and PANEL not in found


@pytest.mark.parametrize("program", ["EA-Run.exe", "EA3_T4CL.exe", "EA3_T6CL.exe", "Panel.exe", ""])
def test_the_simulator_may_not_contact_an_allowed_panel(tmp_path: Path, program: str) -> None:
    desktop = Networked(remotes={PANEL})
    desktop.program = program
    with pytest.raises(net.PanelNotAllowedError, match=program or "A process") as caught:
        run(desktop, allow(tmp_path, PANEL))
    assert not desktop.process_runs
    assert PANEL not in str(caught.value)
    assert PANEL in (tmp_path / net.REFUSED_FILE).read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("local", "remote", "elsewhere"),
    [
        ("192.0.2.1", PANEL, True),
        ("192.0.2.1", "192.0.2.1", False),
        ("127.0.0.1", "127.0.0.1", False),
        ("192.0.2.1", "0.0.0.0", False),
        ("::1", "::1", False),
        ("::", "::", False),
        ("::ffff:127.0.0.1", "::ffff:127.0.0.1", False),
        ("2001:db8::1", "2001:db8::2", True),
    ],
)
def test_is_elsewhere(local: str, remote: str, elsewhere: bool) -> None:
    assert net.is_elsewhere(local, remote) is elsewhere


def test_remote_addresses_reads_both_tables(monkeypatch: pytest.MonkeyPatch) -> None:
    def four(remote: str, pid: int) -> bytes:
        ends = socket.inet_aton("192.0.2.1"), socket.inet_aton(remote)
        return struct.pack("=I4sI4sII", 5, ends[0], 1, ends[1], 2, pid)

    def six(remote: str, pid: int) -> bytes:
        ends = (socket.inet_pton(socket.AF_INET6, a) for a in ("2001:db8::1", remote))
        return struct.pack("=16sII16sIIII", next(ends), 0, 1, next(ends), 0, 2, 5, pid)

    tables = {
        net._AF_INET: [four(PANEL, 10), four(OTHER, 11)],
        net._AF_INET6: [six("2001:db8::2", 10), six(f"::ffff:{OTHER}", 10)],
    }
    monkeypatch.setattr(
        net, "_table", lambda family: struct.pack("=I", 2) + b"".join(tables[family])
    )
    assert net.remote_addresses([10]) == {(10, PANEL), (10, "2001:db8::2"), (10, OTHER)}


@pytest.mark.skipif(sys.platform != "win32", reason="reads the TCP table of Windows")
def test_a_connection_inside_this_computer_does_not_count() -> None:
    import os

    with socket.create_server(("127.0.0.1", 0)) as server:
        with socket.create_connection(server.getsockname()):
            assert net._table(net._AF_INET)
            assert net.remote_addresses([os.getpid()]) == set()


def test_win32_desktop_reads_the_connections_and_the_saved_panels() -> None:
    for name in ("saved_panels", "connections", "neighbors", "_prepare_process"):
        assert name in vars(cd.Win32Desktop)
