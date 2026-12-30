"""Test what the runner does differently for EA1-PGM, the program of C-more Micro."""

from __future__ import annotations

import dataclasses
import gzip
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Generator
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import cmore_desktop as cd  # noqa: E402
import cmore_runner as cr  # noqa: E402
import micro_alarms  # noqa: E402
import micro_base  # noqa: E402
import micro_copy  # noqa: E402
import micro_folder  # noqa: E402
import micro_state  # noqa: E402

from pycmore.ea9._container import (  # noqa: E402
    MICRO,
    Container,
    format_container,
    parse_container,
)

from .test_cmore_desktop import FakeDesktop  # noqa: E402
from .test_cmore_roundtrip import FakeDatabases  # noqa: E402
from .test_cmore_runner import FAST, FakeCmore  # noqa: E402

VERSION = (4, 51, 0, 0)


@pytest.fixture
def desktop(tmp_path: Path) -> FakeDesktop:
    fake = FakeDesktop(version=VERSION)
    assert fake.launch(cd.MICRO.exe, tmp_path, cd.MICRO) == 4242
    return fake


@pytest.mark.parametrize("version", [(4, 50, 0, 0), (4, 35, 0, 0), (9, 3, 0, 111), None])
def test_launch_refuses_another_version(
    tmp_path: Path, version: tuple[int, int, int, int] | None
) -> None:
    fake = FakeDesktop(version=version)
    with pytest.raises(cd.VersionError, match="only EA1-PGM 4.51"):
        fake.launch(cd.MICRO.exe, tmp_path, cd.MICRO)
    assert fake.started == []


@pytest.mark.parametrize("command_id", sorted(cd.MICRO_COMMANDS))
def test_command_sends_the_commands_of_the_list(desktop: FakeDesktop, command_id: int) -> None:
    assert desktop.command(1, command_id) == cd.MICRO_COMMANDS[command_id]
    assert desktop.commands == [(1, command_id)]


@pytest.mark.parametrize("command_id", sorted(cd._MICRO_NEVER))
def test_command_refuses_a_panel_command_and_names_it(
    desktop: FakeDesktop, command_id: int
) -> None:
    with pytest.raises(cd.ForbiddenCommandError, match=cd._MICRO_NEVER[command_id]):
        desktop.command(1, command_id)
    assert desktop.commands == []


@pytest.mark.parametrize("command_id", sorted(set(cd.ALLOWED_COMMANDS) - set(cd.MICRO_COMMANDS)))
def test_command_refuses_the_other_commands_of_ea_pgm(
    desktop: FakeDesktop, command_id: int
) -> None:
    with pytest.raises(cd.ForbiddenCommandError, match="only the commands in MICRO_COMMANDS"):
        desktop.command(1, command_id)
    assert desktop.commands == []


def test_no_forbidden_command_is_allowed() -> None:
    assert not set(cd._MICRO_NEVER) & set(cd.MICRO_COMMANDS)


def test_a_session_waits_for_the_working_folder_of_ea1_pgm(tmp_path: Path) -> None:
    fake = FakeDesktop(version=VERSION, folder="C-more micro")
    with cd.cmore_session(
        "tester", lock_path=tmp_path / "lock", editor=cd.MICRO, desktop_factory=lambda: fake
    ):
        assert fake.started == [cd.MICRO.exe]


def test_the_runner_never_saves_changes_or_makes_a_copy() -> None:
    prompts = cr.prompts_for(cd.MICRO)
    assert [p.button for p in prompts["close"]] == ["&No"]
    assert cr.MICRO_OLDER_VERSION in prompts["open"]
    assert cr.MICRO_OLDER_VERSION.button == "&No"


def test_each_program_refuses_the_projects_of_the_other(tmp_path: Path) -> None:
    micro, cm5 = tmp_path / "a.mgp", tmp_path / "a.cmpv"
    micro.write_bytes(b"")
    cm5.write_bytes(b"")
    with pytest.raises(cr.RunnerError, match="opens only .mgp projects"):
        cr.open_project(cm5, tmp_path / "out", editor=cd.MICRO)
    with pytest.raises(cr.RunnerError, match="is not a C-more project"):
        cr.open_project(micro, tmp_path / "out")
    assert not (tmp_path / "out").exists()


TITLE = "C-more micro (Ver4.51.0.0)"


class FakeMicro(FakeCmore):
    """A model of the windows of EA1-PGM when it opens a project of an earlier version.

    The titles, the classes and the ids are those that a live run found. The file dialogs have
    the older layout of Windows. Their list of files has the id of the button.
    """

    def __init__(self) -> None:
        super().__init__()
        self.version = VERSION
        self.folder = "C-more micro"

    def set_main(self, title: str, enabled: bool = True) -> None:
        super().set_main(title.replace(cr.MAIN_TITLE, "C-more micro"), enabled)

    def show_start_dialog(self) -> None:
        self.set_main("C-more micro", enabled=False)
        self.show("Step 1", buttons={"Cancel": (2, lambda: self.set_main("C-more micro"))})

    def _file_dialog(self, title: str, button: str, opened: Callable[[Path], None]) -> None:
        dialog = self.show(
            title, edit_id=1152, buttons={button: (1, lambda: opened(Path(self.edit_text(dialog))))}
        )
        self.kids[dialog].insert(0, self._control(dialog, "SysListView32", 1, "FolderView"))

    def _open_dialog(self) -> None:
        def opened(path: Path) -> None:
            self.modified = True
            self.show("", cls="Internet Explorer_Hidden")
            self.show(
                TITLE,
                texts=(
                    "This project has been saved with an earlier version of C-more micro "
                    "software and \nneeds to be converted to the new project format.",
                ),
                buttons={
                    "&Yes": (6, None),
                    "&No": (7, lambda: self.set_main(f"{TITLE} - [{path.name} - #1 Main]")),
                },
            )

        self._file_dialog("Open", "&Open", opened)

    def _save_as_dialog(self) -> None:
        def saved(path: Path) -> None:
            path.write_bytes(self.saved)
            self.modified = False
            self.set_main(f"{TITLE} - [{path.name} - #1 Main]")

        self._file_dialog("Save As", "&Save", saved)


def _project(folder: str | None = None) -> bytes:
    """Return the blank base, with *folder* as its stored folder if it is given."""
    data = gzip.decompress(micro_base.BASE.read_bytes())
    if folder is None:
        return data
    container = parse_container(data, MICRO)
    first, *others = container.sections
    assert first is not None
    sections = (micro_folder.with_folder(first, folder), *others)
    return format_container(Container(sections, container.screens), MICRO)


@pytest.fixture
def user(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Return a folder that stands for all folders of the user. It holds one backup."""
    folder = tmp_path / "user"
    folder.mkdir()
    (folder / "own.bak").write_bytes(b"a backup")
    monkeypatch.setattr(micro_state, "user_folders", lambda: [folder])
    monkeypatch.setattr(micro_state, "REGISTRY_KEY", r"Software\pycmore test: no such key")
    return folder


def _open(tmp_path: Path, fake: FakeMicro, data: bytes | None = None) -> dict[str, Any]:
    project = tmp_path / "source.mgp"
    project.write_bytes(_project() if data is None else data)
    return cr.open_project(
        project,
        tmp_path / "out",
        save_as="saved.mgp",
        settings=FAST,
        lock_path=tmp_path / "cmore.lock",
        editor=cd.MICRO,
        desktop_factory=lambda: fake,
    )


def test_open_saves_a_copy_under_a_new_name(tmp_path: Path, user: Path) -> None:
    fake = FakeMicro()
    result = _open(tmp_path, fake)
    assert result["status"] == "ok", result["error"]
    assert [(a["prompt"], a["button"]) for a in result["answered"]] == [
        ("Start a Project", "Cancel"),
        ("Open dialog", "&Open"),
        ("Older version", "&No"),
        ("Save As dialog", "&Save"),
    ]
    assert result["changed_outside"] == {"files": [], "registry": []}
    assert (tmp_path / "out" / "saved.mgp").read_bytes() == fake.saved
    assert result["stored_folder"] == micro_folder.NEUTRAL
    assert (tmp_path / "source.mgp").read_bytes() == _project()


# ---------------------------------------------------------------- exports


class FakeTables(FakeDatabases, FakeMicro):  # ty: ignore[inconsistent-mro]
    """``FakeMicro`` with the dialogs of File > Export. It exports only *kind*."""

    def __init__(self, kind: cr.Kind) -> None:
        super().__init__()
        self.kind = kind
        self.tables[kind.name] = [["first", "second"], ["a", "b"]]

    def _post_command(self, hwnd: int, command_id: int) -> None:
        if command_id == self.kind.export_command:
            self.commands.append((hwnd, command_id))
            self._export_dialog(self.kind, None)
        else:
            super()._post_command(hwnd, command_id)


@pytest.mark.parametrize("name", sorted(cr.MICRO_KINDS))
def test_export_kind_exports_from_ea1_pgm(tmp_path: Path, name: str) -> None:
    kind = cr.MICRO_KINDS[name]
    fake = FakeTables(kind)
    project, out = tmp_path / "project.mgp", tmp_path / "out"
    project.write_bytes(_project())
    out.mkdir()
    with cd.cmore_session(
        "tester", lock_path=tmp_path / "lock", editor=cd.MICRO, desktop_factory=lambda: fake
    ) as (desktop, pid):
        session = cr.Session(desktop, pid, out, FAST, False, cd.MICRO)
        session.start()
        session.open(project)
        fake.modified = False  # An export does not change the project, so its close asks nothing.
        path = cr.export_kind(session, "export", kind, "exported")
        session.close()
    assert path.stem == "exported"
    assert path.suffix.lower() == kind.suffixes[0]
    # The notice about embedded tags comes before the files of messages and of alarm texts.
    notices = [a for a in session.answered if a["prompt"] == "Embedded tags"]
    assert len(notices) == (0 if name.startswith("tags") else 1)


def test_the_runner_imports_no_table_into_ea1_pgm() -> None:
    # The button Import of EA1-PGM changes a setting of the user in the registry.
    assert all(kind.import_dialog is None for kind in cr.MICRO_KINDS.values())
    imports = {cd.MICRO_IMPORT_TAGS, cd.MICRO_IMPORT_MESSAGES}
    assert not imports & set(cd.MICRO_COMMANDS)
    assert set(cd.MICRO_IMPORT_COMMANDS) - set(cd.MICRO_COMMANDS) == imports
    assert not cd.Win32Desktop.table_imports
    for command in imports:
        with pytest.raises(cd.ForbiddenCommandError):
            cd.check_command(command, cd.MICRO)
        # A desktop with `table_imports` sends them only to EA1-PGM.
        assert cd.check_command(command, cd.MICRO, table_imports=True).startswith("Import ")
        with pytest.raises(cd.ForbiddenCommandError):
            cd.check_command(command, cd.CM5, table_imports=True)


# ---------------------------------------------------------------- nothing of the user's changes


def _after_save(fake: FakeMicro, action: Callable[[], object]) -> None:
    """Run *action* when *fake* opens its Save As dialog."""
    show = fake._save_as_dialog

    def both() -> None:
        action()
        show()

    fake._save_as_dialog = both


def test_a_run_that_changes_a_file_of_the_user_fails_and_names_it(
    tmp_path: Path, user: Path
) -> None:
    fake = FakeMicro()
    _after_save(fake, lambda: (user / "own.bak").write_bytes(b"another backup"))
    result = _open(tmp_path, fake)
    assert result["status"] == "failed"
    assert "own.bak" in result["error"]
    assert [Path(name).name for name in result["changed_outside"]["files"]] == ["own.bak"]


def test_a_run_that_changes_a_setting_goes_on_and_names_it(
    tmp_path: Path, user: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    values = iter([{("Key", "Folder"): "1"}, {("Key", "Folder"): "2"}])
    monkeypatch.setattr(micro_state, "_registry", lambda key: next(values))
    result = _open(tmp_path, FakeMicro())
    assert result["status"] == "ok", result["error"]
    assert result["changed_outside"] == {"files": [], "registry": [r"Key\Folder"]}
    assert r"Key\Folder" in capsys.readouterr().err


def test_the_run_holds_its_slot_while_it_compares_the_files_of_the_user(
    tmp_path: Path, user: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    held: list[bool] = []
    take = micro_state.take

    def look() -> micro_state.State:
        held.append((tmp_path / "cmore2.lock").exists())
        return take()

    monkeypatch.setattr(micro_state, "take", look)
    result = _open(tmp_path, FakeMicro())
    assert result["status"] == "ok", result["error"]
    assert held == [True, True]


def test_a_run_that_fails_also_names_a_changed_file(tmp_path: Path, user: Path) -> None:
    fake = FakeMicro()

    def change() -> None:
        (user / "own.bak").unlink()
        fake.show("Something else")

    _after_save(fake, change)
    result = _open(tmp_path, fake)
    assert result["status"] == "failed"
    assert "Something else" in result["error"]
    assert "own.bak" in result["error"]


def test_the_command_ends_with_1_after_a_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cr, "open_project", lambda *_, **__: {"status": "failed"})
    argv = ["open", "a.mgp", "--editor", "micro", "--out", str(tmp_path)]
    assert cr.main(argv) == 1


@pytest.mark.parametrize("children", [{77: "VersionInfo.exe"}, {}])
def test_a_second_process_stops_the_run(
    tmp_path: Path, user: Path, children: dict[int, str]
) -> None:
    fake = FakeMicro()

    def start() -> None:
        fake.children, fake.children_started = children, 1

    _after_save(fake, start)
    result = _open(tmp_path, fake)
    assert result["status"] == "failed"
    assert "ExtraProcessError" in result["error"]
    assert ("VersionInfo.exe (pid 77)" in result["error"]) == bool(children)
    assert not (tmp_path / "out" / "saved.mgp").exists()


def test_a_process_after_the_last_poll_fails_the_session(tmp_path: Path) -> None:
    fake = FakeDesktop(version=VERSION, folder="C-more micro")
    with (
        pytest.raises(cd.ExtraProcessError, match="VersionInfo.exe"),
        cd.cmore_session(
            "tester", lock_path=tmp_path / "lock", editor=cd.MICRO, desktop_factory=lambda: fake
        ),
    ):
        fake.children = {77: "VersionInfo.exe"}
    assert fake.shutdowns


@pytest.fixture
def copy(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """The folder of a copy of C-more Micro in the temp folder."""
    monkeypatch.setattr(cd.tempfile, "gettempdir", lambda: str(tmp_path))
    return tmp_path / "C-more micro"


def _launched(exe: Path, temp: Path) -> FakeDesktop:
    fake = FakeDesktop(version=VERSION)
    fake.launch(exe, temp, cd.MICRO)
    return fake


def test_the_simulator_of_a_copy_may_run_and_end(copy: Path, tmp_path: Path) -> None:
    fake = _launched(copy / "EA1-PGM.exe", tmp_path)
    assert fake.command(1, cd.MICRO_SIMULATION) == "Simulation"
    fake.children, fake.children_started = {77: "EA3_T4CL.exe", 78: "Panel.exe"}, 2
    fake.programs = {pid: copy / "Simulator" / name for pid, name in fake.children.items()}
    fake.check_processes()
    fake.children = fake.programs = {}
    fake.check_processes()


@pytest.mark.parametrize("path", [cd.MICRO.exe.parent / "Simulator" / "Panel.exe", None])
def test_a_copy_may_not_start_the_installed_simulator(
    copy: Path, tmp_path: Path, path: Path | None
) -> None:
    fake = _launched(copy / "EA1-PGM.exe", tmp_path)
    fake.children = {77: "Panel.exe"}
    fake.programs = {} if path is None else {77: path}
    with pytest.raises(cd.ExtraProcessError, match="Panel.exe"):
        fake.check_processes()


def test_the_installed_program_may_not_start_a_simulator(copy: Path, tmp_path: Path) -> None:
    fake = _launched(cd.MICRO.exe, tmp_path)
    with pytest.raises(cd.ForbiddenCommandError, match="Simulation"):
        fake.command(1, cd.MICRO_SIMULATION)
    fake.children = {77: "Panel.exe"}
    fake.programs = {77: copy / "Simulator" / "Panel.exe"}
    with pytest.raises(cd.ExtraProcessError, match="Panel.exe"):
        fake.check_processes()


def _launched_ea9(exe: Path, temp: Path) -> FakeDesktop:
    fake = FakeDesktop(version=(6, 80, 0, 0))
    fake.launch(exe, temp, cd.EA9)
    return fake


def test_the_ea9_editor_simulates_only_from_a_copy(copy: Path, tmp_path: Path) -> None:
    folder = tmp_path / "C-more_EA9_V6"
    fake = _launched_ea9(folder / "EA-PGM.exe", tmp_path)
    assert fake.command(1, cd.SIMULATION) == "Simulation"
    fake.children = {77: "EA-Run.exe"}
    fake.programs = {77: folder / "EA-Run.exe"}
    fake.check_processes()
    (tmp_path / "other").mkdir()
    installed = _launched_ea9(cd.EA9.exe, tmp_path / "other")
    with pytest.raises(cd.ForbiddenCommandError, match="EA9_COMMANDS"):
        installed.command(1, cd.SIMULATION)
    installed.children = {77: "msedgewebview2.exe"}
    installed.check_processes()  # The editor itself may start processes, as before.


@pytest.mark.parametrize("name", ["EA-Run.exe", "EA9-Recovery.exe"])
def test_a_copy_of_the_ea9_editor_may_start_only_its_own_simulator(
    copy: Path, tmp_path: Path, name: str
) -> None:
    folder = tmp_path / "C-more_EA9_V6"
    fake = _launched_ea9(folder / "EA-PGM.exe", tmp_path)
    fake.children = {77: name}
    fake.programs = {77: (cd.EA9.exe.parent if name == "EA-Run.exe" else folder) / name}
    with pytest.raises(cd.ExtraProcessError, match=f"EA-PGM.exe started {name}"):
        fake.check_processes()


def test_a_copy_of_the_ea9_editor_goes_away(copy: Path, tmp_path: Path) -> None:
    program = tmp_path / "installed" / "C-more_EA9_V6"
    for name in ("EA-PGM.exe", "EA-Run.exe", "Project/Sample.eap9"):
        (program / name).parent.mkdir(parents=True, exist_ok=True)
        (program / name).write_bytes(b"x")
    old = tmp_path / "pycmore-ea9-0123456789abcdef"
    (old / "C-more_EA9_V6").mkdir(parents=True)
    (old / micro_copy._MARKER).write_bytes(micro_copy._COPIES["ea9"][1].encode())  # noqa: SLF001
    lock = cd.CmoreLock(tmp_path / "lock" / "cmore.lock", "test")
    with pytest.raises(ValueError, match="acquired"):
        with micro_copy.copied_program(lock, program, cd.EA9):
            pass
    with lock, micro_copy.copied_program(lock, program, cd.EA9) as exe:
        assert not old.exists()
        assert exe.name == "EA-PGM.exe" and cd.is_copy(exe, cd.EA9)
        assert (exe.parent / "EA-Run.exe").exists()
        assert not list((exe.parent / "Project").iterdir())
    assert not list(tmp_path.glob("pycmore-ea9-*"))
    assert (program / "Project" / "Sample.eap9").exists()


@pytest.fixture
def program(copy: Path, tmp_path: Path) -> Path:
    """A small program folder. `copied_program` puts its copies into *tmp_path*."""
    program = tmp_path / "installed" / "C-more micro"
    for name in ("EA1-PGM.exe", "Simulator/Panel.exe", "Project/Example.mgp", "Other/Project/a"):
        (program / name).parent.mkdir(parents=True, exist_ok=True)
        (program / name).write_bytes(b"x")
    return program


@pytest.fixture
def lock(tmp_path: Path) -> Generator[cd.CmoreLock]:
    with cd.CmoreLock(tmp_path / "lock" / "cmore.lock", "test", micro=True) as lock:
        yield lock


def test_a_copy_needs_the_lock_of_c_more_micro(program: Path, tmp_path: Path) -> None:
    lock = cd.CmoreLock(tmp_path / "lock" / "cmore.lock", "test")
    with pytest.raises(ValueError, match="micro=True"), micro_copy.copied_program(lock, program):
        pass
    with lock, pytest.raises(ValueError, match="micro=True"):
        with micro_copy.copied_program(lock, program):
            pass
    assert not list(tmp_path.glob("pycmore-micro-*"))


def _old_copy(tmp_path: Path, name: str = "pycmore-micro-0123456789abcdef") -> Path:
    folder = tmp_path / name
    (folder / "C-more micro" / "Simulator").mkdir(parents=True)
    (folder / "C-more micro" / "EA1-PGM.exe").write_bytes(b"x")
    (folder / micro_copy._MARKER).write_bytes(micro_copy._COPIES["micro"][1].encode())  # noqa: SLF001
    return folder


def test_a_new_copy_deletes_only_the_old_copies(
    lock: cd.CmoreLock, program: Path, tmp_path: Path
) -> None:
    old = _old_copy(tmp_path)
    others = [_old_copy(tmp_path, f"pycmore-micro-{end}") for end in ("mine", "0" * 15, "0" * 17)]
    for end, text in (("a", None), ("b", "another text")):  # Folders of somebody else.
        others.append(other := _old_copy(tmp_path, f"pycmore-micro-{end * 16}"))
        marker = other / micro_copy._MARKER  # noqa: SLF001
        marker.unlink() if text is None else marker.write_text(text)
    with micro_copy.copied_program(lock, program):
        assert not old.exists()
    assert all((other / "C-more micro" / "EA1-PGM.exe").exists() for other in others)


@pytest.mark.skipif(sys.platform != "win32", reason="Only Windows has junctions.")
def test_an_old_copy_is_never_deleted_through_a_link(
    lock: cd.CmoreLock, program: Path, tmp_path: Path
) -> None:
    import _winapi

    real = _old_copy(tmp_path / "user")
    link = tmp_path / "pycmore-micro-1111111111111111"
    _winapi.CreateJunction(str(real), str(link))
    old = _old_copy(tmp_path)
    _winapi.CreateJunction(str(real), str(old / "C-more micro" / "inside"))
    with micro_copy.copied_program(lock, program):
        pass
    assert link.exists() and not old.exists()
    assert (real / "C-more micro" / "EA1-PGM.exe").exists()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows keeps a running program from changes.")
def test_a_copy_stays_while_its_program_runs(
    lock: cd.CmoreLock, program: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(micro_copy, "_REMOVE_TIMEOUT", 0.5)
    ping = Path(os.environ["SYSTEMROOT"]) / "System32" / "PING.EXE"
    shutil.copyfile(ping, program / "Simulator" / "Panel.exe")
    running = []

    def start(exe: Path) -> None:
        command = [str(exe.parent / "Simulator" / "Panel.exe"), "-n", "60", "127.0.0.1"]
        running.append(subprocess.Popen(command, stdout=subprocess.DEVNULL, cwd=tmp_path))

    try:
        with pytest.raises(cd.DesktopError, match="pid 77") as caught:
            with micro_copy.copied_program(lock, program) as exe:
                start(exe)
                raise cd.DesktopError("pid 77 may still run")
        (note,) = caught.value.__notes__
        first = exe.parent.parent
        assert str(first) in note and exe.exists()
        with pytest.raises(cd.DesktopError, match="still runs, so the runner kept the copy"):
            with micro_copy.copied_program(lock, program) as exe:
                assert first.exists()
                start(exe)
        assert exe.exists()
    finally:
        for process in running:
            process.kill()
            process.wait()
    with micro_copy.copied_program(lock, program):
        assert len(list(tmp_path.glob("pycmore-micro-*"))) == 1


@pytest.mark.skipif(sys.platform != "win32", reason="Only Windows keeps an open file from others.")
def test_two_runs_have_a_copy_at_the_same_time(program: Path, tmp_path: Path) -> None:
    path = tmp_path / "lock" / "cmore.lock"
    first, second = (cd.CmoreLock(path, name, micro=True) for name in ("first", "second"))
    with first, second, micro_copy.copied_program(first, program) as exe:
        with micro_copy.copied_program(second, program) as other:
            assert exe.exists() and other.exists() and exe != other
        assert exe.exists() and not other.parent.parent.exists()
        # A run also spares a copy that is not complete, so that no program is there to run.
        exe.unlink()
        micro_copy.remove_old_copies()
        assert exe.parent.exists()
    assert not list(tmp_path.glob("pycmore-micro-*"))


def test_the_copy_leaves_out_the_projects_and_goes_away(
    copy: Path, lock: cd.CmoreLock, program: Path
) -> None:
    with pytest.raises(KeyError), micro_copy.copied_program(lock, program) as exe:
        folder = exe.parent
        assert cd.is_copy(exe, cd.MICRO)
        found = {
            path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file()
        }
        assert found == {"EA1-PGM.exe", "Simulator/Panel.exe", "Other/Project/a"}
        assert (folder / "Project").is_dir()
        raise KeyError
    assert not folder.parent.exists()
    assert (program / "Project" / "Example.mgp").exists()


def test_the_other_programs_may_start_processes(tmp_path: Path) -> None:
    fake = FakeDesktop()
    fake.launch(cd.CM5.exe, tmp_path)
    fake.children = {77: "msedgewebview2.exe"}
    fake.check_processes()


# ---------------------------------------------------------------- the stored folder


@pytest.mark.parametrize(
    "folder",
    [
        r"C:\Users\Somebody\Documents\\",
        r"\\server\share\Project\\",
        "C:\\Program Files (x86)\\AutomationDirect\\C-more micro\\..\\Other\\",
        "C:\\Program Files (x86)\\AutomationDirect\\C-more micro 2\\",
        "Project\\",
        "",
    ],
)
def test_a_project_with_another_folder_is_refused(tmp_path: Path, user: Path, folder: str) -> None:
    fake = FakeMicro()
    result = _open(tmp_path, fake, _project(folder))
    assert result["status"] == "failed"
    assert "FolderRefusedError" in result["error"]
    assert not fake.started
    assert not (tmp_path / "out" / "source.mgp").exists()


def test_a_folder_in_out_is_accepted(tmp_path: Path) -> None:
    folder = f"{tmp_path}\\Backup\\"
    assert micro_folder.check_folder(_project(folder), tmp_path) == folder


def test_the_session_checks_the_folder_too(tmp_path: Path) -> None:
    fake = FakeMicro()
    fake.launch(cd.MICRO.exe, tmp_path, cd.MICRO)
    project = tmp_path / "a.mgp"
    project.write_bytes(_project("D:\\"))
    session = cr.Session(fake, 4242, tmp_path, FAST, False, cd.MICRO)
    with pytest.raises(micro_folder.FolderRefusedError):
        session.open(project)
    assert fake.commands == []


def test_the_copy_of_a_sample_gets_a_folder_of_the_program(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    samples = tmp_path / "samples"
    samples.mkdir()
    sample, copy = samples / "Sample.mgp", tmp_path / "copy.mgp"
    sample.write_bytes(_project("\\\\server\\share\\"))
    monkeypatch.setattr(micro_folder, "SAMPLES", samples)
    assert micro_folder.copy_project(sample, copy, tmp_path / "out") == micro_folder.NEUTRAL
    assert copy.read_bytes() == _project()
    assert micro_folder.stored_folder(sample.read_bytes()) == "\\\\server\\share\\"


def test_a_file_without_a_readable_folder_is_refused(tmp_path: Path) -> None:
    for data in (b"", b"a project", _project()[:200]):
        with pytest.raises(micro_folder.FolderRefusedError, match="cannot read the folder"):
            micro_folder.check_folder(data, tmp_path)


# ---------------------------------------------------------------- the redirection of files


@pytest.mark.skipif(sys.platform != "win32", reason="Only Windows redirects files.")
def test_stop_redirection_changes_the_process() -> None:
    process = subprocess.Popen(
        [sys.executable, "-c", "input()"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL
    )
    try:
        handle = int(process._handle)  # ty: ignore[missing-attribute]
        # Windows leaves it off for Python, so the test turns it on first.
        assert cd._redirects(handle, on=True)
        cd._stop_redirection(handle)
        assert not cd._redirects(handle)
    finally:
        process.kill()
        process.communicate()


@pytest.mark.skipif(sys.platform != "win32", reason="Only Windows redirects files.")
def test_stop_redirection_raises_if_it_cannot() -> None:
    with pytest.raises(cd.DesktopError, match="OpenProcessToken"):
        cd._stop_redirection(0)


@pytest.mark.parametrize(
    ("editor", "stopped"), [(cd.MICRO, [5]), (cd.CM5, []), (cd.EA9, [])], ids=lambda e: str(e)[:20]
)
def test_only_ea1_pgm_loses_the_redirection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, editor: cd.Editor, stopped: list[int]
) -> None:
    handles: list[int] = []
    monkeypatch.setattr(cd, "_stop_redirection", handles.append)
    desktop = object.__new__(cd.Win32Desktop)
    desktop.editor, desktop.watch = editor, cd.cmore_network.Watch(tmp_path)
    desktop._prepare_process(5)
    assert handles == stopped
    # A hook with another name in the base class would never run.
    assert "_prepare_process" in vars(cd._hidden.Win32Desktop)


@pytest.mark.skipif(sys.platform != "win32", reason="Only Windows has a hidden desktop.")
def test_a_launch_stops_the_redirection_and_sees_a_child(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Start the command prompt as if it were EA1-PGM. It opens no window that a user sees."""
    exe = Path(r"C:\Windows\System32\cmd.exe")
    handles: list[int] = []
    stop = cd._stop_redirection
    monkeypatch.setattr(cd, "_stop_redirection", lambda h: (handles.append(h), stop(h)))
    desktop = cd.Win32Desktop()
    desktop.watch = cd.cmore_network.Watch(tmp_path)
    try:
        version = desktop.file_version(exe)
        assert version is not None
        editor = dataclasses.replace(cd.MICRO, exe=exe, version=version[:2])
        monkeypatch.setattr(cd, "MICRO", editor)
        desktop.launch(exe, tmp_path, editor)
        assert len(handles) == 1
        desktop.check_processes()
        listed = set(desktop._job_pids())
        child = subprocess.Popen(
            [sys.executable, "-c", "input()"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL
        )
        try:
            handle = int(child._handle)  # ty: ignore[missing-attribute]
            assert desktop._api.kernel32.AssignProcessToJobObject(desktop._job, handle)
            with pytest.raises(cd.ExtraProcessError, match=rf"\(pid {child.pid}\)"):
                desktop.check_processes()
        finally:
            child.kill()
            child.communicate()
        # The Python of a venv starts another Python, which ends with it. On a loaded PC, the
        # job can list both for a moment after they have ended.
        end = time.monotonic() + 10
        while set(desktop._job_pids()) - listed and time.monotonic() < end:
            time.sleep(0.01)
        # A process that has ended still counts.
        desktop._children = frozenset()
        with pytest.raises(cd.ExtraProcessError, match="that ended before"):
            desktop.check_processes()
    finally:
        desktop.shutdown()


# ---------------------------------------------------------------- the state of the user's files


def test_changes_lists_new_changed_and_deleted_files(tmp_path: Path) -> None:
    folder = tmp_path / "Project"
    folder.mkdir()
    for name in ("same.bak", "changed.bak", "deleted.bak"):
        (folder / name).write_text("1")
    before = micro_state.take([tmp_path], key=r"Software\pycmore test: no such key")
    (folder / "changed.bak").write_text("22")
    (folder / "deleted.bak").unlink()
    (folder / "new").mkdir()
    after = micro_state.take([tmp_path], key=r"Software\pycmore test: no such key")
    names = ["changed.bak", "deleted.bak", "new"]
    assert micro_state.changes(before, before) == {"files": [], "registry": []}
    assert micro_state.changes(before, after) == {
        "files": [str(folder / name) for name in names],
        "registry": [],
    }


def test_changes_names_a_registry_value_and_not_its_text() -> None:
    before = micro_state.State({}, {("K", "path"): "'C:/a'", ("K", "same"): "1"})
    after = micro_state.State({}, {("K", "path"): "'C:/b'", ("K", "same"): "1"})
    assert micro_state.changes(before, after) == {"files": [], "registry": [r"K\path"]}


class CellDesktop(micro_alarms.AlarmDesktop):
    """A desktop that posts nothing. The list 20 is in the window 10, and the list 21 is in the window 11.

    The session started the process 1, and the user started the process 2.
    """

    def __init__(self, disabled: int = 0, owners: dict[int, int] | None = None) -> None:
        self.disabled, self.owners = disabled, owners or {}
        self.posted: list[tuple[int, int]] = []

    def launched(self) -> set[int]:
        return {1}

    def window_pid(self, hwnd: int) -> int | None:
        return self.owners.get(hwnd, 1)

    def _cell(self, window: cd.Window, at: tuple[int, int]) -> tuple[int, int]:
        return window.hwnd + 10, at[0]

    def _takes_input(self, hwnd: int) -> bool:
        return hwnd != self.disabled

    def _post_click(self, hwnd: int, place: int) -> None:
        self.posted.append((hwnd, place))


LISTED = cd.Window(10, "#32770", micro_alarms.TITLE, 0, True, (0, 0, 9, 9))


def test_a_click_goes_to_the_list_of_alarms() -> None:
    desktop = CellDesktop()
    desktop.click_cell(LISTED, (5, 6))
    assert desktop.posted == [(20, 5)]


@pytest.mark.parametrize(
    "desktop",
    [
        CellDesktop(disabled=20),
        # A modal dialog disables the window of the list, and the list still counts as enabled.
        CellDesktop(disabled=10),
        CellDesktop(owners={10: 2}),
        CellDesktop(owners={20: 2}),
        CellDesktop(owners={20: 0}),
    ],
    ids=["list off", "window off", "window of the user", "list of the user", "no process"],
)
def test_no_click_goes_to_a_disabled_or_foreign_window(desktop: CellDesktop) -> None:
    with pytest.raises(cd.ForeignWindowError):
        desktop.click_cell(LISTED, (5, 6))
    assert desktop.posted == []
