"""Live tests of `pycmore undo` against EA-PGM 9.03 on the runner's hidden desktop.

The tests open copies of fixture.cmpv, push records to them and run `pycmore undo`. Then they
compare every table of `EA_.mdb`, and C-more's exports, with those of a copy that was never
pushed to. They also check what `undo` relies on: C-more counts the uses of every tag again when
its Tag Name Database closes with OK.

These tests run only with PYCMORE_LIVE=1, and they may run while the user has C-more open.
"""

from __future__ import annotations

import json
import shutil
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from pycmore.events import AlarmAction, Event, TagTrigger
from pycmore.live._jet import JetDatabase, Param, Statement
from pycmore.live._workspace import format_events_json, format_messages_json
from pycmore.tags import Device, Tag, TagDataType, format_tags_csv, read_tags_csv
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
from tests.test_cli_screens_live import duplicate_screen
from tests.test_cmore_runner import cd, cr
from tests.test_undo_push_live import (
    FIXTURE,
    PUSHED_TABLES,
    State,
    Tables,
    before,  # noqa: F401  A fixture.
    changed_tables,
    close,
    open_project,
    read_state,
    read_tables,
    session,
    working_database,
)

pytestmark = pytest.mark.cmore

# A second event on a tag that the push adds, so C-more counts two uses of the tag.
SECOND_EVENT = Event(23, "X1 again", TagTrigger("Cli X1"), (AlarmAction(("X1 again",)),))
USER_TAGS = "[TagID] > 10000"


def edit(
    workspace: Path, tags: Sequence[Tag], messages: Sequence[Any] = (), events: Sequence[Event] = ()
) -> None:
    """Add records to the workspace, or replace them there, as a user would."""
    merged = read_tags_csv(workspace / "tags.csv")
    merged.update({t.tag_name: t for t in tags})
    (workspace / "tags.csv").write_bytes(format_tags_csv(merged).encode("cp1252"))
    merge(workspace / "messages.json", format_messages_json(messages), "messages")
    merge(workspace / "events.json", format_events_json(events), "events")


def pycmore(s: cr.Session, command: str, workspace: Path, *argv: str) -> dict[str, Any]:
    """Run the command on the project of *s*, and check that it succeeds."""
    code, result = cli(s.desktop, command, str(workspace), "--pid", str(s.pid), *argv)
    assert code == 0, result
    return result


def tables(s: cr.Session) -> Tables:
    return read_tables(working_database(s.desktop, s.pid))


def push_all(s: cr.Session, workspace: Path) -> Tables:
    """Pull, push the candidates, and return the tables from before the push."""
    first = tables(s)
    pycmore(s, "pull", workspace)
    edit(workspace, CANDIDATE_TAGS, CANDIDATE_MESSAGES, [*CANDIDATE_EVENTS, SECOND_EVENT])
    pycmore(s, "push", workspace)
    assert changed_tables(first, tables(s)) == PUSHED_TABLES
    return first


def without_ref(rows: Tables) -> Tables:
    """Return *rows* without `Tag.Ref`."""
    tags = [json.loads(row) for row in rows["Tag"]]
    for row in tags:
        del row["Ref"]
    return {**rows, "Tag": sorted(json.dumps(row, sort_keys=True) for row in tags)}


def refs(s: cr.Session) -> dict[str, int]:
    """Return `Tag.Ref` of each tag that a user can add."""
    database = JetDatabase(working_database(s.desktop, s.pid))
    return {
        row["TagName"]: row["Ref"]
        for row in database.query(f"SELECT [TagName], [Ref] FROM [Tag] WHERE {USER_TAGS}").dicts()
    }


def set_refs(s: cr.Session, value: int) -> None:
    JetDatabase(working_database(s.desktop, s.pid)).write(
        [
            Statement(
                f"UPDATE [Tag] SET [Ref] = ? WHERE {USER_TAGS}", (Param("SmallInt", value),), None
            )
        ]
    )


def screens(s: cr.Session) -> list[int]:
    """Return the numbers of the screens in C-more's Screen List."""
    from pycmore.live import _screens
    from pycmore.live._cmore import select_target

    def run() -> list[int]:
        system = live_system(s.desktop)
        target = select_target(system, pid=s.pid)
        camera = _screens._start(system, target, None, time.monotonic, time.sleep)  # noqa: SLF001
        listed = camera.screen_list()
        assert listed is not None
        return sorted(screen.number for screen in listed.index)

    return on_desktop(s.desktop, run)


def press_ok(s: cr.Session) -> None:
    on_desktop(s.desktop, lambda: press_ok_in_tag_name_database(s.desktop, s.pid))


def test_undo_gives_the_project_from_before_the_push(
    tmp_path: Path,
    before: State,  # noqa: F811
) -> None:
    """Undo a push before a save, push again, and undo again after a save and a new session."""
    project, workspace = tmp_path / "project.cmpv", tmp_path / "workspace"
    shutil.copyfile(FIXTURE, project)
    later = tmp_path / "later"
    later.mkdir()
    with cd.cmore_session("undo: before a save") as (desktop, pid):
        s = session(desktop, pid, tmp_path)
        open_project(s, project)
        push_all(s, workspace)
        pushed = tables(s)
        would = pycmore(s, "undo", workspace, "--dry-run")
        assert tables(s) == pushed
        result = pycmore(s, "undo", workspace)
        assert result["changes"] == would["changes"]
        assert result["counts"] == {
            "tags": {"remove": 3, "revert": 1},
            "messages": {"remove": 1, "revert": 1},
            "events": {"remove": 3, "revert": 2},
        }
        assert read_state(s, "undone") == before
        code, second = cli(desktop, "undo", str(workspace), "--pid", str(pid))
        assert (code, second["error"]["code"]) == (1, "no_push")

        # The workspace still holds the edits, so a push writes them again.
        diff = pycmore(s, "diff", workspace)
        assert diff["changed_in_cmore"] == [] and len(diff["changes"]) == 11
        # Name the backups of the next push apart from those of the first one.
        pycmore(s, "push", workspace, "--backup-dir", str(tmp_path / "backups"))
        assert without_ref(tables(s)) == without_ref(pushed)
        # The same file name in another folder, because the runner does not save over a project.
        s.save_as(later / "project.cmpv")
        s.close()

    with cd.cmore_session("undo: after a save, in another session") as (desktop, pid):
        s = session(desktop, pid, tmp_path)
        open_project(s, later / "project.cmpv")
        result = pycmore(s, "undo", workspace)
        # The push takes the sound off message 8, the only message that plays it.
        assert any("plays the sound" in warning for warning in result["warnings"])
        assert read_state(s, "undone_later") == before
        s.save_as(tmp_path / "undone.cmpv")
        assert not close(s), "C-more asked to save a project that it had just saved."
        open_project(s, tmp_path / "undone.cmpv")
        assert read_state(s, "reopened") == before


def test_undo_keeps_a_screen_that_was_added_after_the_push(tmp_path: Path) -> None:
    project, workspace = tmp_path / "project.cmpv", tmp_path / "workspace"
    shutil.copyfile(FIXTURE, project)
    with cd.cmore_session("undo: a screen added after the push") as (desktop, pid):
        s = session(desktop, pid, tmp_path)
        open_project(s, project)
        old = screens(s)
        first = push_all(s, workspace)
        duplicate_screen(s, 1)
        both = screens(s)
        assert len(both) == len(old) + 1
        pycmore(s, "undo", workspace)
        assert screens(s) == both
        # The copy uses tags too, so their counts differ from those before the push.
        assert without_ref(tables(s)) == without_ref(first)
        s.save_as(tmp_path / "undone.cmpv")
        s.close()
        open_project(s, tmp_path / "undone.cmpv")
        assert screens(s) == both
        assert without_ref(tables(s)) == without_ref(first)


def test_undo_refuses_if_an_object_uses_an_added_tag(tmp_path: Path) -> None:
    """The fixture's fan button uses the tag with the TagID 10016.

    The runner cannot edit an object. So the test deletes the tags from 10016 up in its own copy.
    Then C-more finds the tag that the push adds with the TagID 10016 on the button.
    """
    project, workspace = tmp_path / "project.cmpv", tmp_path / "workspace"
    shutil.copyfile(FIXTURE, project)
    with cd.cmore_session("undo: an object uses an added tag") as (desktop, pid):
        s = session(desktop, pid, tmp_path)
        open_project(s, project)
        database = JetDatabase(working_database(desktop, pid))
        database.write([Statement("DELETE FROM [Tag] WHERE [TagID] >= 10016", (), None)])
        pycmore(s, "pull", workspace)
        edit(workspace, [Tag("On the fan", TagDataType.DISCRETE, "C77", Device("click"))])
        pycmore(s, "push", workspace)
        assert refs(s)["On the fan"] == 1
        pushed = tables(s)

        def refused(uses: str) -> None:
            code, result = cli(desktop, "undo", str(workspace), "--pid", str(pid))
            assert (code, result["error"]["code"]) == (1, "tag_in_use"), result
            assert result["error"]["details"] == [uses]
            assert tables(s) == pushed

        refused("tag On the fan: C-more counts 1 uses, the push made 0")
        # A count that is out of date does not hide the use: undo has C-more count again.
        set_refs(s, 0)
        refused("tag On the fan: C-more counts 1 uses, the push made 0")


def test_cmore_counts_the_uses_again_with_screens_that_are_closed_and_not_saved(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project.cmpv"
    shutil.copyfile(FIXTURE, project)
    with cd.cmore_session("undo: C-more counts the uses of a tag") as (desktop, pid):
        s = session(desktop, pid, tmp_path)
        open_project(s, project)
        press_ok(s)
        first = refs(s)
        # `Int Bit` is on a button only, `Timer Done` in an event only, and `Recipe Name` in an
        # embedded value of a message only.
        names = ("Int Bit", "Timer Done", "Recipe Name")
        assert [first[name] for name in names] == [1, 1, 1]
        duplicate_screen(s, 1)
        # C-more writes the new counts at once, before anybody presses OK.
        assert [refs(s)[name] for name in names] == [2, 1, 1]
        for wrong in (0, 77):
            set_refs(s, wrong)
            press_ok(s)
            assert [refs(s)[name] for name in names] == [2, 1, 1]
        s.save_as(tmp_path / "two.cmpv")
        s.close()
        open_project(s, tmp_path / "two.cmpv")
        set_refs(s, 0)
        press_ok(s)
        assert [refs(s)[name] for name in names] == [2, 1, 1]
