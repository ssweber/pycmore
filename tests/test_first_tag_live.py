"""Live test of the first tag in a blank project, in each of the three programs.

    PYCMORE_LIVE=1 uv run pytest tests/test_first_tag_live.py

A blank project has only system tags, or no tag at all. `push` must give the first tag of the user the number that
the import of the program gives it.
"""

from __future__ import annotations

import json
from contextlib import nullcontext
from pathlib import Path
from typing import Any

import pytest

from pycmore.tags import Device, Tag, TagDataType, write_tags_csv
from tests import test_cli_micro_live as micro_live
from tests.test_cli_ea9_live import run
from tests.test_cli_live import on_desktop, press_ok_in_tag_name_database
from tests.test_cmore_runner import cd, cr
from tests.test_plcs_live import import_tags
from tests.test_undo_push_live import close, open_project, read_tables, working_database

import micro_new_project  # isort: skip  # `tests.test_cmore_runner` puts devtools on the path.
import micro_state  # isort: skip
import new_project  # isort: skip

pytestmark = pytest.mark.cmore

TAGS = [
    Tag("FIRST", TagDataType.DISCRETE, "C1", Device("click")),
    Tag("SECOND", TagDataType.SIGNED_INT_16),
]


def tag_rows(s: cr.Session) -> dict[str, dict[str, Any]]:
    """Return the rows of the table Tag by name. C-more Micro imports null for an empty text."""
    on_desktop(s.desktop, lambda: press_ok_in_tag_name_database(s.desktop, s.pid))
    found = map(json.loads, read_tables(working_database(s.desktop, s.pid))["Tag"])
    return {
        row["TagName"]: {name: "" if value is None else value for name, value in row.items()}
        for row in found
    }


@pytest.mark.parametrize("program", ["cm5", "ea9", "micro"])
def test_push_numbers_the_first_tag_as_the_import_does(tmp_path: Path, program: str) -> None:
    editor = cd.EDITORS[program]
    if not editor.exe.is_file():
        pytest.fail(f"This test needs {editor.full_name}, and there is no {editor.exe}.")
    out, workspace, table = tmp_path / "out", tmp_path / "workspace", tmp_path / "tags.csv"
    out.mkdir()
    write_tags_csv(table, TAGS)
    blank = out / f"blank{editor.suffix}"
    micro = editor == cd.MICRO
    factory: dict[str, Any] = {"desktop_factory": micro_live.ImportDesktop} if micro else {}
    guard: dict[str, Any] = {}
    with (
        cd.CmoreLock(cd.default_lock_path(), "live test of the first tag", micro=micro) as lock,
        micro_state.guard(guard) if micro else nullcontext(),
        cd.cmore_session("the first tag", editor=editor, held=lock, **factory) as (desktop, pid),
    ):
        s = cr.Session(desktop, pid, out, cr.Settings(timeout=240), False, editor)
        if micro:
            micro_new_project.new_project(s, "EA3-T4CL", False, "AutomationDirect CLICK Ethernet")
        else:
            panel = "CM5-T7W" if editor == cd.CM5 else "EA9-T7CL"
            new_project.new_project(s, "new", panel, "Default", "CLICK Ethernet")
        s.save_as(blank)
        s.close()

        open_project(s, blank)
        before = tag_rows(s)
        assert not [row for row in before.values() if row["TagID"] in editor.user_tag_ids]
        import_tags(s, table)
        imported = tag_rows(s)
        assert [imported[tag.tag_name]["TagID"] for tag in TAGS] == [*editor.user_tag_ids[:2]]
        close(s)

        open_project(s, blank)
        run(s, "pull", str(workspace))
        write_tags_csv(workspace / "tags.csv", TAGS)
        run(s, "push", str(workspace))
        assert tag_rows(s) == imported
        close(s)
    if micro:
        assert guard["changed_outside"]["files"] == []
