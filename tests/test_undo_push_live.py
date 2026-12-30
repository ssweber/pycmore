"""Live tests of the ways back to the project from before a push.

docs/guides/recovery.md describes these ways to a user. The tests open copies of
fixture.cmpv in EA-PGM 9.03 on the runner's hidden desktop, and push the candidates of
`test_cli_live.py`, which add and update tags, messages and events. Then they go back and
compare every table of `EA_.mdb` and C-more's exports with those of a copy that was never
pushed to. The last test pushes nothing. It checks that C-more's own import drops a sound that
no message plays any more.

The runner refuses C-more's Save Project, so every save here is a Save Project As.

These tests run only with PYCMORE_LIVE=1, and they may run while the user has C-more open.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from pycmore.live._jet import JetDatabase, Statement
from pycmore.live._workspace import format_events_json, format_messages_json
from pycmore.messages import format_messages_xls
from pycmore.tags import format_tags_csv, read_tags_csv
from tests.test_cli_live import (
    CANDIDATE_EVENTS,
    CANDIDATE_MESSAGES,
    CANDIDATE_TAGS,
    cli,
    live_system,
    merge,
    on_desktop,
    press_ok_in_tag_name_database,
)
from tests.test_cmore_runner import FIXTURES, cd, cr

pytestmark = pytest.mark.cmore

FIXTURE = FIXTURES / "fixture.cmpv"
# The tables that a push of the candidates changes.
PUSHED_TABLES = ["Alarm", "AlarmActionAlarm", "AlarmEventTag", "Message", "Tag"]
EXPORTS = ("tags", "messages", "events-simple", "events-all", "language")

Tables = dict[str, list[str]]


@dataclass(frozen=True)
class State:
    """The rows of every table of `EA_.mdb`, and then the rows of C-more's exports."""

    tables: Tables
    exports: dict[str, list[Any]]


def working_database(desktop: cd.Desktop, pid: int) -> Path:
    """Return the working `EA_.mdb` of the EA-PGM *pid*, after a check that the session of
    *desktop* owns the folder."""
    from pycmore.live._cmore import busy_reasons, select_target

    system = live_system(desktop)
    target = on_desktop(desktop, lambda: select_target(system, pid=pid))
    assert desktop.temp_folder is not None
    assert target.database.resolve().is_relative_to(desktop.temp_folder)
    assert on_desktop(desktop, lambda: busy_reasons(system, target)) == []
    return target.database


def read_tables(path: Path) -> Tables:
    """Return every row of every table of the `.mdb` at *path*, one JSON text per row, sorted."""
    database = JetDatabase(path)
    names = sorted(database.table_names())
    results = database.query_many([f"SELECT * FROM [{name}]" for name in names])
    return {
        name: sorted(
            json.dumps(row, ensure_ascii=False, sort_keys=True, default=str)
            for row in result.dicts()
        )
        for name, result in zip(names, results, strict=True)
    }


def changed_tables(a: Tables, b: Tables) -> list[str]:
    """Return the names of the tables whose rows differ between *a* and *b*."""
    assert a.keys() == b.keys()
    return [name for name in a if a[name] != b[name]]


def read_state(s: cr.Session, name: str) -> State:
    """Read the tables of the open project, and then export every kind to files named *name*."""
    tables = read_tables(working_database(s.desktop, s.pid))
    exports = {}
    for kind in EXPORTS:
        path = cr.export_kind(s, f"{name}_{kind}", cr.KINDS[kind], f"{name}_{kind}")
        exports[kind] = cr.normalize_rows(path)
    return State(tables, exports)


def session(desktop: cd.Desktop, pid: int, out: Path) -> cr.Session:
    s = cr.Session(desktop, pid, out, cr.Settings())
    s.start()
    return s


def open_project(s: cr.Session, project: Path) -> None:
    """Open *project*, and wait until C-more is idle.

    C-more can show a window of its own for a moment after it has opened a project. pycmore
    refuses while the window is there.
    """
    from pycmore.live._cmore import busy_reasons, select_target

    s.open(project)
    system = live_system(s.desktop)
    end = time.monotonic() + 30
    while reasons := on_desktop(
        s.desktop, lambda: busy_reasons(system, select_target(system, pid=s.pid))
    ):
        assert time.monotonic() < end, reasons
        time.sleep(0.5)


def push_candidates(s: cr.Session, workspace: Path) -> Path:
    """Pull the open project to *workspace*, push the candidates, and return the backup."""
    before = read_tables(working_database(s.desktop, s.pid))
    code, result = cli(s.desktop, "pull", str(workspace), "--pid", str(s.pid))
    assert code == 0, result
    tags = read_tags_csv(workspace / "tags.csv")
    tags.update({t.tag_name: t for t in CANDIDATE_TAGS})
    (workspace / "tags.csv").write_bytes(format_tags_csv(tags).encode("cp1252"))
    merge(workspace / "messages.json", format_messages_json(CANDIDATE_MESSAGES), "messages")
    merge(workspace / "events.json", format_events_json(CANDIDATE_EVENTS), "events")
    code, push = cli(s.desktop, "push", str(workspace), "--pid", str(s.pid))
    assert code == 0, push
    after = read_tables(working_database(s.desktop, s.pid))
    assert changed_tables(before, after) == PUSHED_TABLES
    backup = Path(push["backup"])
    assert read_tables(backup) == before
    return backup


def close(s: cr.Session) -> bool:
    """Close the project, and return whether C-more asked to save it. The answer is No."""
    count = len(s.answered)
    s.close()
    return any(a["prompt"] == "Save changes" for a in s.answered[count:])


def prompts(s: cr.Session, step: str) -> set[str]:
    """Return the name of each dialog that C-more showed, and the runner answered, in *step*."""
    return {a["prompt"] for a in s.answered if a["step"] == step}


def replace_file(database: Path, backup: Path) -> None:
    """Copy *backup* over *database* with the PowerShell cmdlet that docs/guides/recovery.md names."""
    subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            "Copy-Item -LiteralPath $env:PYCMORE_BACKUP -Destination $env:PYCMORE_DATABASE "
            "-ErrorAction Stop",
        ],
        env={**os.environ, "PYCMORE_BACKUP": str(backup), "PYCMORE_DATABASE": str(database)},
        check=True,
        timeout=60,
    )


def replace_rows(database: Path, backup: Path) -> None:
    """Replace the rows of each table of *database* that a push can change with those of
    *backup*, in one transaction."""
    assert "'" not in str(backup)
    statements = [Statement(f"DELETE FROM [{t}]", expect=None) for t in PUSHED_TABLES]
    statements += [
        Statement(f"INSERT INTO [{t}] SELECT * FROM [{t}] IN '{backup}'", expect=None)
        for t in PUSHED_TABLES
    ]
    JetDatabase(database).write(statements)


def holds_sound(project: Path) -> bool:
    """Return whether the saved *project* holds the entry `CMRun_Sud.kecpf`.

    C-more left the entry out when no message of fixture.cmpv played a sound file any more.
    The check reads only the names in the `.cmpv`, not the contents.
    """
    with zipfile.ZipFile(project) as archive:
        return "CMRun_Sud.kecpf" in archive.namelist()


@pytest.fixture(scope="module")
def before(tmp_path_factory: pytest.TempPathFactory) -> State:
    """The state of a copy of the fixture that was never pushed to."""
    out = tmp_path_factory.mktemp("before")
    project = out / "before.cmpv"
    shutil.copyfile(FIXTURE, project)
    with cd.cmore_session("undo of a push: the project before") as (desktop, pid):
        s = session(desktop, pid, out)
        open_project(s, project)
        return read_state(s, "before")


def test_closing_without_saving_undoes_a_push(tmp_path: Path, before: State) -> None:
    project = tmp_path / "project.cmpv"
    shutil.copyfile(FIXTURE, project)
    with cd.cmore_session("undo of a push: close without saving") as (desktop, pid):
        s = session(desktop, pid, tmp_path)
        open_project(s, project)
        push_candidates(s, tmp_path / "workspace")
        assert close(s), "C-more did not ask to save the pushed changes."
        assert project.read_bytes() == FIXTURE.read_bytes()
        open_project(s, project)
        assert read_state(s, "reopened") == before


def test_a_copy_from_before_the_push_undoes_it_after_a_save(tmp_path: Path, before: State) -> None:
    project, copy = tmp_path / "project.cmpv", tmp_path / "copy.cmpv"
    shutil.copyfile(FIXTURE, project)
    with cd.cmore_session("undo of a push: open a copy") as (desktop, pid):
        s = session(desktop, pid, tmp_path)
        open_project(s, project)
        # The user copies the file in File Explorer while the project is open.
        shutil.copyfile(project, copy)
        push_candidates(s, tmp_path / "workspace")
        pushed = read_tables(working_database(desktop, pid))
        s.save_as(tmp_path / "saved.cmpv")
        s.close()
        open_project(s, tmp_path / "saved.cmpv")
        saved = read_state(s, "saved")
        assert saved.tables == pushed
        # The exports show the push, so a way back that did nothing would fail the tests.
        for kind in ("tags", "messages", "events-simple", "events-all"):
            assert saved.exports[kind] != before.exports[kind], kind
        s.close()
        open_project(s, copy)
        assert read_state(s, "copy") == before


def test_the_backup_of_the_database_undoes_a_push(tmp_path: Path, before: State) -> None:
    """Put the backup back before a save, after a save, and after a save and a reopen."""
    project, saved = tmp_path / "project.cmpv", tmp_path / "saved.cmpv"
    shutil.copyfile(FIXTURE, project)
    states: dict[str, State] = {}

    def restore(s: cr.Session, how: Callable[[Path, Path], None], backup: Path, name: str) -> None:
        """Put *backup* back into the open project and save it as *name*."""
        database = working_database(s.desktop, s.pid)
        how(database, backup)
        assert read_tables(database) == before.tables
        on_desktop(s.desktop, lambda: press_ok_in_tag_name_database(s.desktop, s.pid))
        s.save_as(tmp_path / f"{name}.cmpv")
        s.close()

    with cd.cmore_session("undo of a push: put the backup back") as (desktop, pid):
        s = session(desktop, pid, tmp_path)
        open_project(s, project)
        restore(s, replace_file, push_candidates(s, tmp_path / "workspace_1"), "before_save")
        open_project(s, project)
        backup = push_candidates(s, tmp_path / "workspace_2")
        pushed = read_tables(working_database(desktop, pid))
        s.save_as(saved)
        restore(s, replace_file, backup, "after_save")
        for name, how in (("reopened_file", replace_file), ("reopened_rows", replace_rows)):
            open_project(s, saved)
            assert read_tables(working_database(desktop, pid)) == pushed
            restore(s, how, backup, name)
        assert prompts(s, "save_as") == {"Save As dialog"}

    names = ("before_save", "after_save", "reopened_file", "reopened_rows")
    with cd.cmore_session("undo of a push: open the restored projects") as (desktop, pid):
        s = session(desktop, pid, tmp_path)
        for name in names:
            open_project(s, tmp_path / f"{name}.cmpv")
            states[name] = read_state(s, name)
            s.close()
        # C-more showed no message about the restored database.
        assert prompts(s, "open") == {"Open dialog"}

    for name, state in states.items():
        assert changed_tables(state.tables, before.tables) == [], name
        assert state.exports == before.exports, name
    # The push takes the sound file off message 8, the only message that plays one. The save
    # then leaves the sound out of the project, and the backup does not bring it back.
    assert holds_sound(project)
    assert not holds_sound(saved)
    assert {name: holds_sound(tmp_path / f"{name}.cmpv") for name in names} == {
        "before_save": True,
        "after_save": False,
        "reopened_file": False,
        "reopened_rows": False,
    }


def test_cmores_own_import_also_drops_an_unused_sound(tmp_path: Path) -> None:
    project, saved = tmp_path / "project.cmpv", tmp_path / "saved.cmpv"
    shutil.copyfile(FIXTURE, project)
    # Message 8 is the only one that plays a sound file. The candidate takes it off.
    messages = tmp_path / "message_8.xls"
    messages.write_bytes(format_messages_xls([m for m in CANDIDATE_MESSAGES if m.number == 8]))
    with cd.cmore_session("undo of a push: C-more's own import") as (desktop, pid):
        s = session(desktop, pid, tmp_path)
        open_project(s, project)
        outcome = cr.import_file(
            s, "import", cr.KINDS["messages"], messages, True, tmp_path / "log.csv"
        )
        assert outcome["log"] is None and cr.import_errors(outcome) == [], outcome
        s.save_as(saved)
        s.close()
    assert holds_sound(project)
    assert not holds_sound(saved)
