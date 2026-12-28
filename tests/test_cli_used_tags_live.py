"""Live test of `pycmore push` for the data type of a tag that an imported screen uses.

C-more does not count the uses of the project's tags when it imports a screen. The test runs EA-PGM
9.03 on the runner's hidden desktop, only with PYCMORE_LIVE=1. It works on a copy of fixture.cmpv.
"""

from __future__ import annotations

import json
import shutil
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9._rect import Rect
from pycmore.ea9.cmpv import convert_ea9
from pycmore.ea9.objects import PushButton, Screen
from pycmore.ea9.project import write_ea9
from pycmore.tags import Tag, TagDataType, format_tags_csv, read_tags_csv
from tests.test_cli_live import cli
from tests.test_cmore_runner import cd, cr
from tests.test_undo_push_live import FIXTURE, open_project, read_tables, session, working_database

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import import_screens  # noqa: E402

pytestmark = pytest.mark.cmore

USED, UNUSED = Tag("Used Bit", TagDataType.DISCRETE), Tag("Unused Bit", TagDataType.DISCRETE)


def types_and_refs(s: cr.Session) -> dict[str, tuple[int, int]]:
    """Return the `DataType` and the `Ref` of the two tags in the open project."""
    rows = map(json.loads, read_tables(working_database(s.desktop, s.pid))["Tag"])
    found = {row["TagName"]: (row["DataType"], row["Ref"]) for row in rows}
    return {tag.tag_name: found[tag.tag_name] for tag in (USED, UNUSED)}


def write_tags(workspace: Path, *tags: Tag) -> None:
    """Add or replace *tags* in the tags.csv of *workspace*."""
    held = read_tags_csv(workspace / "tags.csv")
    held.update({tag.tag_name: tag for tag in tags})
    (workspace / "tags.csv").write_bytes(format_tags_csv(held).encode("cp1252"))


def test_push_does_not_change_the_type_of_a_tag_that_an_imported_screen_uses(
    tmp_path: Path,
) -> None:
    out, workspace = tmp_path / "out", tmp_path / "workspace"
    out.mkdir()
    project, source = out / "used_tags.cmpv", out / "source.eap9"
    shutil.copyfile(FIXTURE, project)
    button = PushButton("PB", Rect(20, 30, 120, 90), tag=USED.tag_name)
    write_ea9(source, [Screen(101, "Uses", (button,))], [USED])
    with cd.CmoreLock(cd.default_lock_path(), "live test of a used tag") as lock:
        with cd.StartTurn(lock.path):
            convert_ea9(source, source.with_suffix(".cmpv"), timeout=cr.STEP_TIMEOUT)
        with cd.cmore_session("used tag", held=lock) as (desktop, pid):
            s = session(desktop, pid, out)

            def run(*argv: str) -> tuple[int, dict[str, Any]]:
                return cli(desktop, *argv, str(workspace), "--pid", str(pid))

            open_project(s, project)
            assert run("pull")[0] == 0
            write_tags(workspace, USED, UNUSED)
            assert run("push")[0] == 0
            import_screens.import_screens(s, source.with_suffix(".cmpv"), True)
            # The button uses the tag, and C-more has not counted it.
            assert types_and_refs(s) == {"Used Bit": (0, 0), "Unused Bit": (0, 0)}

            write_tags(workspace, replace(USED, data_type=TagDataType.SIGNED_INT_16))
            code, result = run("push")
            assert (code, result["error"]["code"]) == (1, "invalid"), result
            assert "Tag 'Used Bit': its data type changes" in result["error"]["details"][0]
            assert types_and_refs(s) == {"Used Bit": (0, 1), "Unused Bit": (0, 0)}

            write_tags(workspace, USED, replace(UNUSED, data_type=TagDataType.SIGNED_INT_16))
            code, result = run("push")
            assert code == 0, result
            assert types_and_refs(s) == {"Used Bit": (0, 1), "Unused Bit": (1, 0)}
            s.close()
