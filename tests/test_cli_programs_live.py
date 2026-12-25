"""Live tests of the commands that only read, in C-more 9.03, the EA9 editor 6.80 and C-more Micro 4.51.

    PYCMORE_LIVE=1 uv run pytest tests/test_cli_programs_live.py

Each test opens a project of this repository in one program on the runner's hidden desktop. An export from
the EA9 editor stores its folder in the user's registry. The user allowed that on December 24, 2026.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from pycmore._xls import read_xls
from pycmore.events import read_events_all_xls, read_events_xls
from pycmore.live._jet import JetDatabase
from pycmore.live._workspace import read_workspace
from pycmore.messages import read_messages_xls
from pycmore.tags import read_tags_csv
from tests import ea9_tables, micro_tables
from tests.test_cli_live import cli
from tests.test_cmore_runner import FIXTURES, cd, cr

import micro_state  # isort: skip  # `tests.test_cmore_runner` puts devtools on the path.

pytestmark = pytest.mark.cmore

EA9_KEY = r"Software\WinSystem\EA-PGM 6.80.0.0"
# The folders of the exports, and the size, the columns and the filter of the dialogs.
EA9_SETTINGS = (EA9_KEY + r"\Settings\Import/Export", EA9_KEY + r"\DialogInfo")
OTHER_FIXTURES = Path(__file__).parent / "fixtures"


def ea9_folders() -> list[Path]:
    """Return the folders of the user that the EA9 editor may write."""
    program = cd.EA9.exe.parent
    home = Path.home()
    return [
        home / "Documents" / "AutomationDirect" / "C-more",
        home / "AppData" / "Roaming" / "AutomationDirect" / "C-more",
        home / "AppData" / "Local" / "VirtualStore" / program.relative_to(program.anchor),
    ]


@contextmanager
def opened(editor: cd.Editor, project: Path, out: Path) -> Generator[cr.Session]:
    """Open *project* in *editor*, and check that the run changes nothing of the user."""
    if not editor.exe.is_file():
        pytest.fail(f"This test needs {editor.full_name}, and there is no {editor.exe}.")
    out.mkdir()

    @contextmanager
    def session() -> Generator[cr.Session]:
        owner = f"live test of pycmore pull in {editor.product}"
        with cd.cmore_session(owner, editor=editor) as (desktop, pid):
            s = cr.Session(desktop, pid, out, cr.Settings(), False, editor)
            s.start()
            s.open(project)
            yield s
            s.close()

    if editor == cd.MICRO:
        with micro_state.guard({}), session() as s:
            yield s
    elif editor == cd.EA9:
        before = micro_state.take(ea9_folders(), EA9_KEY)
        with session() as s:
            yield s
        changed = micro_state.changes(before, micro_state.take(ea9_folders(), EA9_KEY))
        assert changed["files"] == []
        other = [v for v in changed["registry"] if not v.startswith(EA9_SETTINGS)]
        assert other == [], changed
    else:
        with session() as s:
            yield s


def all_rows(folder: str) -> dict[str, list[str]]:
    """Return every row of every table in the database of the open project."""
    database = JetDatabase(Path(folder) / "EA_.mdb")
    names = sorted(database.table_names())
    results = database.query_many([f"SELECT * FROM [{name}]" for name in names])
    return {
        name: sorted(json.dumps(row, sort_keys=True, default=str) for row in table.dicts())
        for name, table in zip(names, results, strict=True)
    }


def read_everything(s: cr.Session, project: Path, workspace: Path) -> dict[str, Any]:
    """Run each command that only reads, and return the output of `pull`.

    Check that the database has the same rows after them, and that the commands that do not work
    in the program refuse it.
    """
    pid = ("--pid", str(s.pid))
    code, status = cli(s.desktop, "status", *pid)
    assert code == 0, status
    target = status["target"]
    assert (target["program"], target["project"]) == (s.editor.key, project.name)
    assert status["busy"] == []
    before = all_rows(target["folder"])

    code, pulled = cli(s.desktop, "pull", str(workspace), *pid)
    assert code == 0, pulled
    for kind in ("tags", "messages", "events"):
        code, listed = cli(s.desktop, "list", kind, *pid)
        assert (code, len(listed[kind])) == (0, pulled["counts"][kind]), listed
    code, diff = cli(s.desktop, "diff", str(workspace), *pid)
    assert (code, diff["changes"], diff["changed_in_cmore"]) == (0, [], []), diff
    for argv in (["push", str(workspace)], ["undo", str(workspace)], ["screenshot", "x.png"]):
        if argv[0] not in s.editor.commands:
            code, refused = cli(s.desktop, *argv, *pid)
            assert (code, refused["error"]["code"]) == (3, "program"), refused
    assert all_rows(target["folder"]) == before
    return pulled


def is_busy(s: cr.Session, command: int, title: str) -> None:
    """Check that `status` says that the program is busy while the dialog *title* is open."""
    s.command(command)
    dialog = s.settle("busy", (), target=lambda w: w.title == title and w.enabled)
    code, status = cli(s.desktop, "status", "--pid", str(s.pid))
    assert code == 0 and status["busy"], status
    s.click("busy", dialog, "Cancel")
    s.wait_closed("busy", dialog, "Cancel")
    s.settle("busy", (), finished=lambda main: main.enabled)
    code, status = cli(s.desktop, "status", "--pid", str(s.pid))
    assert (code, status["busy"]) == (0, []), status


def test_cm5(tmp_path: Path) -> None:
    project = tmp_path / "fixture.cmpv"
    shutil.copyfile(FIXTURES / "fixture.cmpv", project)
    with opened(cd.CM5, project, tmp_path / "out") as s:
        pulled = read_everything(s, project, tmp_path / "ws")
    assert pulled["notes"] == {}
    exported = read_tags_csv(FIXTURES / "fixture_tags.CSV")
    names = [tag.tag_name for tag in read_workspace(tmp_path / "ws").tags]
    assert set(names) <= set(exported)


def test_ea9(tmp_path: Path) -> None:
    project = tmp_path / "tables.eap9"
    ea9_tables.write_project(project)
    with opened(cd.EA9, project, tmp_path / "out") as s:
        pulled = read_everything(s, project, tmp_path / "ws")
        is_busy(s, cd.TAG_NAME_DATABASE, "Tag Name Database")
        files = {name: cr.export_kind(s, name, kind, name) for name, kind in cr.EA9_KINDS.items()}
    assert (pulled["left_out"], pulled["notes"]) == ({"tags": {}, "messages": {}, "events": {}}, {})
    records = read_workspace(tmp_path / "ws")
    assert records.tags == ea9_tables.TAGS
    assert records.events == [ea9_tables.EVENT]
    assert records.messages == [ea9_tables.MESSAGE_READ]
    # The exports of the editor hold the same records, and are the files of the fixture.
    assert list(read_events_xls(files["events-simple"]).values()) == records.events
    assert list(read_events_all_xls(files["events-all"]).values()) == records.events
    assert list(read_messages_xls(files["messages"]).values()) == records.messages
    assert read_tags_csv(files["tags"]) == {tag.tag_name: tag for tag in records.tags}
    fixtures = OTHER_FIXTURES / "cmore-ea9/v6.80"
    assert files["tags"].read_bytes() == (fixtures / "tags.CSV").read_bytes()
    for name in ("events-simple", "events-all", "messages"):
        assert read_xls(files[name]) == read_xls(fixtures / f"{name}.XLS")


def test_micro(tmp_path: Path) -> None:
    project = tmp_path / "tables.mgp"
    micro_tables.write_project(project)
    with opened(cd.MICRO, project, tmp_path / "out") as s:
        pulled = read_everything(s, project, tmp_path / "ws")
        is_busy(s, cd.MICRO_TAG_NAME_DATABASE, "Tag Name Database")
    assert pulled["notes"] == {"events": cd.MICRO.missing_kinds["events"]}
    # EA1-PGM exported tags.CSV from the same project.
    exported = read_tags_csv(OTHER_FIXTURES / "cmore-micro/v4.51/tables/tags.CSV")
    assert {t.tag_name: t for t in read_workspace(tmp_path / "ws").tags} == exported
    assert pulled["counts"] == {"tags": 15, "messages": 4, "events": 0}
