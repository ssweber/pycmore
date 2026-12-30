"""Unit tests of the backups that `pycmore pull` and `pycmore restore` make of the workspace
files, with the fakes of tests/live_fakes.py."""

from __future__ import annotations

import copy
import io
import json
import os
import random
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from pycmore import cli
from pycmore.cli import EXIT_DATABASE, EXIT_OK, EXIT_PARTIAL, EXIT_REFUSED, Env, main
from pycmore.live import _edits
from pycmore.live import _workspace as workspace
from pycmore.live._editors import CM5
from pycmore.messages import Message
from pycmore.tags import Tag, read_tags_csv

from .live_fakes import FakeDatabase, _tag
from .test_cli import FAST, SYNC_EVENT, SYNC_TAGS, Run, project

START = datetime(2026, 12, 17, 9, 30, 0, tzinfo=UTC)
FIRST = "20261217T093000Z"


def named(name: str) -> Tag:
    return replace(SYNC_TAGS[0], tag_name=name)


class Edits(Run):
    """Runs the command on a workspace that `pull` wrote, with a clock that a test can move."""

    def __init__(self, tmp_path: Path) -> None:
        super().__init__(tmp_path)
        self.now = START
        self.ws = str(self.workspace)
        assert self("pull", self.ws)[1]["edits_backup"] is None
        self.saved = copy.deepcopy(self.db.tables)

    def _run(self, *argv: str) -> tuple[int, str]:
        out = io.StringIO()
        env = Env(
            system=lambda: self.system,
            database=self.db,
            out=out,
            now=lambda: self.now,
            step_times=FAST,
        )
        return main(list(argv), env), out.getvalue()

    def __call__(self, *argv: str) -> tuple[int, dict[str, Any]]:
        code, out = self._run(*argv, "--json")
        return code, json.loads(out)

    def text(self, *argv: str) -> list[str]:
        code, out = self._run(*argv)
        assert code == EXIT_OK, out
        return out.splitlines()

    def tick(self) -> None:
        self.now += timedelta(minutes=1)

    def push(self) -> None:
        """Push, with a new backup folder because the clock may stand still."""
        folder = self.workspace.parent / f"mdb{len(self.db.writes)}"
        code, result = self("push", self.ws, "--backup-dir", str(folder))
        assert code == EXIT_OK, result

    def close_without_saving(self) -> None:
        """Put back the tables that C-more holds after it closes without saving."""
        self.db.tables = copy.deepcopy(self.saved)

    def files(self, folder: Path | None = None) -> dict[str, bytes]:
        folder = folder or self.workspace
        paths = [folder / name for name in workspace.FILES.values()]
        return {p.name: p.read_bytes() for p in paths if p.exists()}

    def names(self) -> list[str]:
        code, result = self("restore", self.ws, "list")
        assert code == EXIT_OK
        return [b["name"] for b in result["backups"]]

    def pull_keeps(self, records: dict[str, list[str]], *options: str) -> str:
        """Pull, check that the backup holds the replaced files and lists *records*, and
        return its name."""
        before = self.files()
        code, result = self("pull", self.ws, *options)
        assert code == EXIT_OK, result
        kept = result["edits_backup"]
        assert (kept["records"], kept["unreadable"]) == (records, [])
        assert self.files(Path(kept["folder"])) == before
        assert self.names()[0] == kept["name"]
        return kept["name"]

    def keep_tag(self, name: str) -> str:
        """Add the tag *name*, replace the files with a pull and return the backup's name."""
        self.edit(tags=[named(name)])
        return self.pull_keeps({"tags": [name]}, "--force")


@pytest.fixture
def run(tmp_path: Path) -> Edits:
    return Edits(tmp_path)


def everything(folder: Path) -> dict[Path, bytes]:
    return {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def block(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    """Refuse to replace the workspace file *name*, as Windows does if a program has it open."""
    real = os.replace

    def refuse(source: Any, target: Any) -> None:
        if Path(target).name == name:
            raise PermissionError(13, "Access is denied")
        real(source, target)

    monkeypatch.setattr(workspace.os, "replace", refuse)


# ---------------------------------------------------------------------------- pull


def test_pull_makes_no_backup_when_nothing_would_be_lost(run: Edits) -> None:
    run.edit(tags=SYNC_TAGS[:1])
    run.push()
    run.db.tables["Tag"].append(_tag(10040, 1, "Added In C-more", 0))
    assert run("pull", run.ws)[1]["edits_backup"] is None
    # Another layout of the same records.
    path = run.workspace / "messages.json"
    path.write_text(json.dumps(json.loads(path.read_text(encoding="utf-8"))), encoding="utf-8")
    assert run("pull", run.ws, "--force")[1]["edits_backup"] is None
    assert not (run.workspace / ".pycmore" / "edits").exists()


@pytest.mark.parametrize(
    ("protocol", "cells", "pulled", "typed"),
    [
        (2510, ("V", "10"), "V10/03", "V10/3"),
        # A project can have the output file of a MicroLogix with its number.
        (407, ("O", "0:0"), "O0:0/03", "O:0/03"),
    ],
)
def test_another_spelling_of_an_address_is_no_edit(
    tmp_path: Path, protocol: int, cells: tuple[str, str], pulled: str, typed: str
) -> None:
    run = Run(tmp_path)
    ws = str(run.workspace)
    run.db.tables["Device"].append(
        {**run.db.tables["Device"][1], "DeviceID": 9, "DeviceName": "OTHER", "Protocol": protocol}
    )
    run.db.tables["Tag"].append(_tag(10040, 9, "One bit", 0, *cells, Bit=3))
    assert run("pull", ws)[0] == EXIT_OK
    path = run.workspace / "tags.csv"
    before = path.read_bytes()
    path.write_bytes(before.replace(f'"{pulled}"'.encode(), f'"{typed}"'.encode()))
    assert path.read_bytes() != before
    assert workspace.edited_files(run.workspace) == []
    assert run("diff", ws)[1]["changes"] == []
    assert run("pull", ws)[1]["edits_backup"] is None
    assert path.read_bytes() == before


def test_a_tag_that_is_gone_or_changed_is_an_edit(run: Edits) -> None:
    path = run.workspace / "tags.csv"
    pulled = path.read_bytes()
    lines = pulled.splitlines(keepends=True)
    for edited in (b"".join(lines[:-1]), pulled.replace(b"DS9/03", b"DS9/04"), pulled + lines[-1]):
        path.write_bytes(edited)
        assert workspace.edited_files(run.workspace) == ["tags.csv"]


def test_pull_backs_up_the_pushed_records_that_the_project_lost(run: Edits) -> None:
    run.edit(tags=SYNC_TAGS[:1], messages=[Message(8, ("Edited",))], events=[SYNC_EVENT])
    run.push()
    assert run("pull", run.ws)[1]["edits_backup"] is None
    run.close_without_saving()
    name = run.pull_keeps({"tags": ["Sync Bit"], "messages": ["8"], "events": ["5"]})
    assert name == FIRST
    assert "Sync Bit" not in read_tags_csv(run.workspace / "tags.csv")
    assert run("restore", run.ws)[0] == EXIT_OK
    run.push()
    assert "Sync Bit" in project(run.db).tags


def test_pull_backs_up_a_lost_tag_when_a_message_is_as_before_the_pushes(run: Edits) -> None:
    original = project(run.db).messages[8]
    run.edit(messages=[Message(8, ("B",))])
    run.push()
    run.edit(messages=[original], tags=SYNC_TAGS[:1])
    run.push()
    run.close_without_saving()
    run.pull_keeps({"tags": ["Sync Bit"]})


def test_pull_backs_up_a_lost_tag_when_another_tag_of_the_push_is_back(run: Edits) -> None:
    run.edit(tags=SYNC_TAGS[:2])
    run.push()
    first, second = (t.tag_name for t in SYNC_TAGS[:2])
    again = [r for r in run.db.tables["Tag"] if r["TagName"] == first]
    run.close_without_saving()
    run.db.tables["Tag"] += again
    run.pull_keeps({"tags": [second]})


def test_pull_force_backs_up_lost_pushed_records_and_a_later_edit(run: Edits) -> None:
    run.edit(tags=SYNC_TAGS[:1])
    run.push()
    run.close_without_saving()
    run.edit(messages=[Message(8, ("Edited",))])
    before = run.files()
    folder = str(run.workspace / ".pycmore" / "edits")
    for command, error in (("pull", "edited"), ("push", "changed_since_pull")):
        code, result = run(command, run.ws)
        assert (code, result["error"]["code"]) == (EXIT_REFUSED, error)
        assert folder in result["error"]["message"]
    assert folder in run("diff", run.ws)[1]["push_refusal"]["message"]
    assert run.files() == before and run.names() == []
    run.pull_keeps({"tags": ["Sync Bit"], "messages": ["8"]}, "--force")


def test_pull_backs_up_a_record_that_changed_in_cmore(run: Edits) -> None:
    mine = run.keep_tag("Mine")
    for number in range(6):
        run.tick()
        run.db.tables["Message"][0]["String1"] = f"changed in C-more {number}"
        run.pull_keeps({"messages": ["8"]})
    assert len(run.names()) == 7 and run.names()[-1] == mine


def old_snapshot(run: Edits) -> Path:
    """Give the snapshot an old time, so that each new one differs, also one from the same second."""
    base = run.workspace / workspace.BASE_FILE
    data = {**json.loads(base.read_bytes()), "pulled_at": "2020-01-01T00:00:00+00:00"}
    base.write_text(json.dumps(data), encoding="utf-8")
    return base


def pull_during(run: Edits, project_name: str) -> Callable[[], None]:
    """Return a function that pulls the open project into the workspace, with the name *project_name*."""

    def pull() -> None:
        run.system.on_ok = run.db.before_write = run.db.on_write = None
        main = run.system.main
        run.system.main = replace(main, title=main.title.replace("plant.cmpv", project_name))
        try:
            assert run("pull", run.ws, "--force")[0] == EXIT_OK
        finally:
            run.system.main = main

    return pull


@pytest.mark.parametrize("project_name", ["plant.cmpv", "other.cmpv"])
@pytest.mark.parametrize("step", ["after the last check", "after the write"])
def test_a_push_leaves_the_snapshot_of_a_newer_pull(
    run: Edits, project_name: str, step: str
) -> None:
    """`base.json` must describe the project of the files beside it."""
    run.edit(messages=[Message(9, ("Edited",))])
    base = old_snapshot(run)
    pull, found = pull_during(run, project_name), []

    def pull_and_look() -> None:
        pull()
        found.append((base.read_bytes(), run.files()))

    if step == "after the last check":
        run.db.before_write = pull_and_look
    else:
        run.system.on_ok = pull_and_look
    code, result = run("push", run.ws)
    assert code == EXIT_OK, result
    assert (base.read_bytes(), run.files()) == found[0]
    (warning,) = result["warnings"]
    assert f"Run pycmore diff {run.ws} before you push again." in warning
    # A second push writes no old value over the first one.
    code, result = run("push", run.ws, "--backup-dir", str(run.workspace / "b"))
    if project_name == "other.cmpv":
        assert result["error"]["code"] == "other_project"
    elif step == "after the last check":
        assert result["error"]["code"] == "changed_since_pull"
    else:
        assert (code, result["changes"]) == (EXIT_OK, [])
    assert project(run.db).messages[9].texts[0] == "Edited"


def test_a_push_refuses_if_a_pull_replaced_its_files_before_the_write(
    run: Edits, monkeypatch: pytest.MonkeyPatch
) -> None:
    run.edit(messages=[Message(9, ("Edited",))])
    old_snapshot(run)
    backup, pull = cli._backup, pull_during(run, "plant.cmpv")  # noqa: SLF001

    def pull_then_backup(*args: Any) -> Path:
        pull()
        return backup(*args)

    monkeypatch.setattr(cli, "_backup", pull_then_backup)
    code, result = run("push", run.ws)
    assert (code, result["error"]["code"], result["written"]) == (
        EXIT_REFUSED,
        "file_changed",
        False,
    )
    assert run.db.writes == []
    assert not (run.workspace / ".pycmore" / "last_push.json").exists()
    assert result["target"]["project"] == "plant.cmpv" and Path(result["backup"]).is_file()
    # The way that the message names.
    assert f"run pycmore restore {run.ws}" in result["error"]["message"]
    monkeypatch.setattr(cli, "_backup", backup)
    assert run("diff", run.ws)[1]["changes"] == []
    assert run("restore", run.ws)[0] == EXIT_OK
    run.push()
    assert project(run.db).messages[9].texts[0] == "Edited"


def locked(folder: Path) -> workspace.Base:
    raise workspace.WorkspaceError([f"pycmore cannot read {folder}"]) from PermissionError("locked")


def test_a_push_stops_if_it_cannot_read_the_snapshot_again(
    run: Edits, monkeypatch: pytest.MonkeyPatch
) -> None:
    run.edit(messages=[Message(9, ("Edited",))])
    backup = cli._backup  # noqa: SLF001

    def lock_and_back_up(*args: Any) -> Path:
        monkeypatch.setattr(workspace, "read_base", locked)
        return backup(*args)

    monkeypatch.setattr(cli, "_backup", lock_and_back_up)
    code, result = run("push", run.ws)
    assert (code, result["error"]["code"], result["written"]) == (EXIT_REFUSED, "workspace", False)
    assert run.db.writes == []


def test_a_snapshot_that_push_cannot_read_after_the_write_is_not_that_of_another_command(
    run: Edits, monkeypatch: pytest.MonkeyPatch
) -> None:
    run.edit(messages=[Message(9, ("Edited",))])
    run.system.on_ok = lambda: monkeypatch.setattr(workspace, "read_base", locked)
    code, result = run("push", run.ws)
    assert (code, result["written"], result["warnings"]) == (EXIT_PARTIAL, True, [])
    assert "cannot read" in result["error"]["message"]


def test_the_text_of_exit_4_has_the_warning_about_a_newer_pull(run: Edits) -> None:
    run.edit(messages=[Message(9, ("Edited",))])
    old_snapshot(run)
    pull = pull_during(run, "plant.cmpv")

    def pull_and_fail() -> None:
        pull()
        raise RuntimeError("no answer")

    run.system.on_ok = pull_and_fail
    code, out = run._run("push", run.ws)  # noqa: SLF001
    assert code == EXIT_PARTIAL and "no answer" in out
    assert "Another command replaced the files" in out


def test_files_that_another_program_wrote_are_not_put_back(
    run: Edits, monkeypatch: pytest.MonkeyPatch
) -> None:
    rename, tags = os.replace, run.workspace / workspace.TAGS_FILE

    def fail_at_the_second(source: Path, target: Path) -> None:
        if target.name == workspace.MESSAGES_FILE:
            tags.write_bytes(b"an edit")
            raise OSError("full")
        rename(source, target)

    monkeypatch.setattr(os, "replace", fail_at_the_second)
    with pytest.raises(OSError, match="full"):
        workspace.replace_files(
            run.workspace, {workspace.TAGS_FILE: b"a", workspace.MESSAGES_FILE: b"b"}
        )
    assert tags.read_bytes() == b"an edit"


def test_a_snapshot_that_cannot_be_written_stays_as_it_was(
    run: Edits, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = run.workspace / workspace.BASE_FILE
    before, write = base.read_bytes(), Path.write_bytes

    def half(self: Path, data: bytes) -> int:
        write(self, data[:10])
        raise OSError("full")

    monkeypatch.setattr(Path, "write_bytes", half)
    with pytest.raises(OSError, match="full"):
        workspace.write_base(run.workspace, "plant.cmpv", project(run.db), {})
    assert base.read_bytes() == before
    assert [p.name for p in base.parent.iterdir() if "writing" in p.name] == []


def test_an_edit_during_a_push_stays_an_edit(run: Edits) -> None:
    run.edit(messages=[Message(9, ("Edited",))])

    def edit_again() -> None:
        run.system.on_ok = None
        run.edit(messages=[Message(9, ("Edited again",))])

    run.system.on_ok = edit_again
    assert run("push", run.ws)[0] == EXIT_OK
    assert workspace.edited_files(run.workspace) == ["messages.json"]
    assert run("pull", run.ws)[1]["error"]["code"] == "edited"
    code, result = run("push", run.ws, "--backup-dir", str(run.workspace / "b"))
    assert code == EXIT_OK, result
    assert project(run.db).messages[9].texts[0] == "Edited again"


def test_pull_backs_up_a_push_that_ended_with_write_unknown(run: Edits) -> None:
    run.edit(tags=SYNC_TAGS[:1])
    run.db.lost_answer = True
    code, result = run("push", run.ws)
    assert (code, result["error"]["code"]) == (EXIT_PARTIAL, "write_unknown")
    assert run("pull", run.ws, "--force")[1]["edits_backup"] is None
    run.close_without_saving()
    run.pull_keeps({"tags": ["Sync Bit"]})


def test_pull_backs_up_a_push_that_wrote_no_snapshot(
    run: Edits, monkeypatch: pytest.MonkeyPatch
) -> None:
    run.edit(tags=SYNC_TAGS[:1])

    def refuse(*args: Any) -> None:
        raise PermissionError(13, "Access is denied")

    with monkeypatch.context() as patch:
        patch.setattr(workspace, "write_base", refuse)
        code, result = run("push", run.ws)
    assert (code, result["error"]["code"]) == (EXIT_PARTIAL, "after_write")
    assert run("pull", run.ws, "--force")[1]["edits_backup"] is None
    run.close_without_saving()
    run.pull_keeps({"tags": ["Sync Bit"]})


def test_pull_backs_up_records_that_the_user_imported_in_cmore(run: Edits) -> None:
    run.edit(tags=SYNC_TAGS[:1])
    # The import writes the rows that push writes, and pycmore does not see it.
    base = run.workspace / ".pycmore" / "base.json"
    before = base.read_bytes()
    run.push()
    base.write_bytes(before)
    assert run("pull", run.ws)[1]["error"]["code"] == "edited"
    assert run("pull", run.ws, "--force")[1]["edits_backup"] is None
    run.close_without_saving()
    run.pull_keeps({"tags": ["Sync Bit"]})


def test_pull_names_the_lost_push_also_when_an_earlier_backup_holds_it(run: Edits) -> None:
    run.edit(tags=SYNC_TAGS[:1])
    run.push()
    run.db.tables["Message"][0]["String1"] = "changed in C-more"
    first = run.pull_keeps({"messages": ["8"]})
    run.tick()
    run.close_without_saving()
    second = run.pull_keeps({"tags": ["Sync Bit"], "messages": ["8"]})
    assert run.names() == [second, first]
    # The same files again: the backup exists, and pull still names the tag.
    assert run("restore", run.ws)[0] == EXIT_OK
    run.tick()
    lines = run.text("pull", run.ws, "--force")
    assert "  tag Sync Bit" in lines
    newest = run.names()[0]
    assert lines[-1] == f"To put the files back, run pycmore restore {run.ws} {newest}."
    # The backup of the restored files, the one that restore made, and the first.
    assert len(run.names()) == 3


def test_pull_backs_up_lost_pushed_records_directly_after_the_push(run: Edits) -> None:
    run.edit(tags=SYNC_TAGS[:1])
    run.push()
    run.close_without_saving()
    run.pull_keeps({"tags": ["Sync Bit"]})


def test_pulls_between_the_push_and_its_loss_do_not_hide_it(run: Edits) -> None:
    run.edit(tags=SYNC_TAGS[:1])
    run.push()
    run.db.tables["Tag"].append(_tag(10040, 1, "Added In C-more", 0))
    for _ in range(3):
        assert run("pull", run.ws)[1]["edits_backup"] is None
    run.close_without_saving()
    run.pull_keeps({"tags": ["Added In C-more", "Sync Bit"]})


def test_a_forced_pull_over_edits_does_not_hide_the_loss_of_a_push(run: Edits) -> None:
    pulled = (run.workspace / "tags.csv").read_bytes()
    run.edit(tags=SYNC_TAGS[:1])
    run.push()
    # The backup of these files does not hold the pushed tag.
    (run.workspace / "tags.csv").write_bytes(pulled)
    run.edit(messages=[Message(8, ("Edited",))])
    run.pull_keeps({"messages": ["8"]}, "--force")
    run.tick()
    run.close_without_saving()
    run.pull_keeps({"tags": ["Sync Bit"]})


def test_pull_backs_up_restored_files(run: Edits) -> None:
    name = run.keep_tag("A")
    assert run("restore", run.ws)[0] == EXIT_OK
    run.tick()
    assert run.pull_keeps({"tags": ["A"]}, "--force") == name


def test_pull_text_names_the_backup_and_its_records(run: Edits) -> None:
    run.edit(tags=SYNC_TAGS[:1], messages=[Message(8, ("Edited",))])
    folder = run.workspace / ".pycmore" / "edits" / FIRST
    assert run.text("pull", run.ws, "--force")[-5:] == [
        f"Backup of the files that pycmore replaced: {folder}",
        "The workspace no longer holds these records as they are in the backup:",
        "  tag Sync Bit",
        "  message 8",
        f"To put the files back, run pycmore restore {run.ws} {FIRST}.",
    ]


def test_pull_force_backs_up_a_file_that_it_cannot_read(run: Edits) -> None:
    (run.workspace / "events.json").write_bytes(b"{ not json")
    (run.workspace / "tags.csv").write_bytes(b"\x81")
    before = run.files()
    code, result = run("pull", run.ws, "--force")
    assert code == EXIT_OK, result
    assert result["edits_backup"]["unreadable"] == ["tags.csv", "events.json"]
    assert run.files(Path(result["edits_backup"]["folder"])) == before
    run.tick()
    (run.workspace / "events.json").write_bytes(b"[" * 100_000)
    assert "pycmore could not read events.json, so check it in the backup." in run.text(
        "pull", run.ws, "--force"
    )


@pytest.mark.parametrize("step", ["folder", "file"])
def test_pull_replaces_nothing_when_the_backup_fails(
    run: Edits, step: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    run.edit(tags=SYNC_TAGS[:1])
    edits = run.workspace / ".pycmore" / "edits"
    if step == "folder":
        edits.write_text("x", encoding="utf-8")
    else:
        copyfile = _edits.shutil.copyfile

        def full(source: Path, target: Path) -> Any:
            if target.name == "events.json" and edits in target.parents:
                raise OSError(28, "No space left on device")
            return copyfile(source, target)

        monkeypatch.setattr(_edits.shutil, "copyfile", full)
    before = everything(run.workspace)
    code, result = run("pull", run.ws, "--force")
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "edits_backup")
    assert everything(run.workspace) == before
    assert run.names() == [] and (step == "folder" or list(edits.iterdir()) == [])


def test_pull_replaces_every_file_or_none_and_names_the_backup(
    run: Edits, monkeypatch: pytest.MonkeyPatch
) -> None:
    for number in range(_edits.KEPT_BACKUPS):
        run.keep_tag(f"T{number}")
        run.tick()
    run.edit(tags=SYNC_TAGS[:1])
    before = run.files()
    block(monkeypatch, "events.json")
    code, result = run("pull", run.ws, "--force")
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "file")
    assert run.files() == before
    assert result["edits_backup"]["folder"] in result["error"]["message"]
    # pycmore deletes old backups only after the pull.
    assert len(run.names()) == _edits.KEPT_BACKUPS + 1


def test_pull_backs_up_files_without_a_snapshot(run: Edits) -> None:
    run.edit(tags=SYNC_TAGS[:1])
    (run.workspace / ".pycmore" / "base.json").unlink()
    assert run("pull", run.ws)[1]["error"]["code"] == "edited"
    run.pull_keeps({"tags": ["Sync Bit"]}, "--force")


@pytest.mark.parametrize(
    "change", [{"files": []}, {"files": None}, {"hashes": None}, {"project_tags": []}, []]
)
def test_a_damaged_snapshot_is_an_error_and_force_repairs_it(run: Edits, change: Any) -> None:
    run.edit(tags=SYNC_TAGS[:1])
    path = run.workspace / ".pycmore" / "base.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    damaged = {**data, **change} if isinstance(change, dict) else change
    path.write_text(json.dumps(damaged), encoding="utf-8")
    for command, error in (("pull", "edited"), ("diff", "workspace"), ("push", "workspace")):
        code, result = run(command, run.ws)
        assert (code, result["error"]["code"]) == (EXIT_REFUSED, error)
    assert "--force" in result["error"]["details"][0]
    run.pull_keeps({"tags": ["Sync Bit"]}, "--force")
    assert run("diff", run.ws)[0] == EXIT_OK


@pytest.mark.parametrize("name", ["tags.csv", "messages.json", "base.json"])
@pytest.mark.parametrize("snapshot", [True, False])
def test_a_file_that_cannot_be_read_is_an_error(
    run: Edits, name: str, snapshot: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    if not snapshot:
        (run.workspace / ".pycmore" / "base.json").unlink()
    before = everything(run.workspace)
    real = Path.read_bytes

    def refuse(path: Path) -> bytes:
        if path.name == name:
            raise PermissionError(13, "Access is denied")
        return real(path)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_bytes", refuse)
        results = [run("pull", run.ws), run("diff", run.ws)]
        if name != "base.json":
            results.append(run("pull", run.ws, "--force"))
    for code, result in results:
        assert code == EXIT_REFUSED, result
    if name != "base.json":
        assert "Access is denied" in results[-1][1]["error"]["message"]
    assert everything(run.workspace) == before


def test_pull_of_another_project_backs_up_the_records(run: Edits) -> None:
    run.edit(tags=SYNC_TAGS[:1])
    run.push()
    run.db.tables = FakeDatabase().tables
    path = run.workspace / ".pycmore" / "base.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps({**data, "project": "other.cmpv"}), encoding="utf-8")
    run.pull_keeps({"tags": ["Sync Bit"]}, "--force")


# ---------------------------------------------------------------------------- the backups


def test_two_backups_in_the_same_second_get_a_number(run: Edits) -> None:
    assert [run.keep_tag("A"), run.keep_tag("B")] == [FIRST, f"{FIRST}-2"]
    assert run.names() == [f"{FIRST}-2", FIRST]
    run.now -= timedelta(hours=1)  # Somebody set the clock back.
    assert run.keep_tag("C") == f"{FIRST}-3"


def test_the_same_files_get_no_second_backup_and_count_as_the_newest(run: Edits) -> None:
    run.keep_tag("A")
    run.tick()
    run.keep_tag("B")
    run.tick()
    assert run.keep_tag("A") == "20261217T093200Z"
    assert run.names() == ["20261217T093200Z", "20261217T093100Z"]


def test_twenty_backups_are_kept_and_only_pycmores_own_folders_deleted(run: Edits) -> None:
    edits = run.workspace / ".pycmore" / "edits"
    names = [run.keep_tag("A")]
    mdb = run.workspace / ".pycmore" / "backups"
    for folder in (mdb, edits / "mine", edits / "20200101"):
        folder.mkdir()
        (folder / "tags.csv").write_bytes(b"x")
    with_notes = edits / "20200101T000000Z"
    with_notes.mkdir()
    (with_notes / "notes.txt").write_bytes(b"x")
    for number in range(21):
        run.tick()
        names.append(run.keep_tag(f"T{number}"))
    assert run.names() == [*reversed(names[2:]), with_notes.name]
    assert {p.name for p in edits.iterdir()} == {*names[2:], with_notes.name, "mine", "20200101"}
    assert (mdb / "tags.csv").exists()


@pytest.mark.parametrize(
    "name", ["20261399T000000Z", "00010101T000000Z", "99991231T235959Z", "20261217T256199Z-2"]
)
def test_a_folder_with_an_impossible_time_is_no_backup(run: Edits, name: str) -> None:
    folder = run.workspace / ".pycmore" / "edits" / name
    folder.mkdir(parents=True)
    (folder / "tags.csv").write_bytes(b"x")
    if name[0] in "09":
        try:
            _edits._local_time(name)
        except (OSError, OverflowError):
            pass
        else:
            pytest.skip("This system can show the time.")
    assert run.names() == []
    assert run.keep_tag("A") == FIRST
    assert run.names() == [FIRST]
    assert run.text("restore", run.ws, "list")
    assert (folder / "tags.csv").exists()


@pytest.mark.parametrize("seed", range(6))
def test_no_order_of_steps_loses_a_record_of_the_workspace(
    run: Edits, seed: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """After each step, the workspace or a backup holds every record that the workspace ever
    held, except those that the user replaced there."""
    monkeypatch.setattr(_edits, "KEPT_BACKUPS", 1000)
    rng = random.Random(seed)

    def held(folder: Path) -> set[tuple[str, str]]:
        return {
            (kind, repr(record))
            for kind in workspace.FILES
            for record in workspace.read_file(folder, kind, CM5)
        }

    work = held(run.workspace)
    steps = []
    for number in range(60):
        run.now += timedelta(seconds=rng.choice([0, 1, 60]))
        step = rng.choice(
            [
                "pull",
                "force",
                "edit",
                "push",
                "unknown",
                "import",
                "save",
                "lose",
                "change",
                "restore",
            ]
        )
        steps.append(step)
        before = held(run.workspace)
        if step in ("pull", "force"):
            run("pull", run.ws, *(["--force"] if step == "force" else []))
        elif step == "edit":
            if rng.random() < 0.5:
                run.edit(tags=[named(f"T{rng.randrange(6)}")])
            else:
                run.edit(messages=[Message(rng.choice([8, 9]), (f"Edited {number}",))])
            work -= before - held(run.workspace)
        elif step in ("push", "unknown", "import"):
            base = run.workspace / ".pycmore" / "base.json"
            content = base.read_bytes()
            run.db.lost_answer = step == "unknown"
            run("push", run.ws, "--backup-dir", str(run.workspace.parent / f"mdb{number}"))
            run.db.lost_answer = False
            if step == "import":
                base.write_bytes(content)
            assert held(run.workspace) == before
        elif step == "save":
            run.saved = copy.deepcopy(run.db.tables)
        elif step == "lose":
            run.close_without_saving()
        elif step == "change":
            run.db.tables["Message"][0]["String1"] = f"changed in C-more {number}"
        elif names := run.names():
            assert run("restore", run.ws, rng.choice(names))[0] == EXIT_OK
        work |= held(run.workspace)
        saved = held(run.workspace).union(*(held(b.folder) for b in _edits.backups(run.workspace)))
        assert work <= saved, (steps, work - saved)


@pytest.mark.parametrize("answer", ["push", "push with a lost answer"])
@pytest.mark.parametrize(
    "pulled",
    [
        "nothing",
        "the project",
        "other rows, same name",
        "other rows, other name",
        "same rows, other name",
        "a change that is taken back",
    ],
)
def test_push_accepts_only_the_state_that_the_files_come_from(
    run: Edits, answer: str, pulled: str
) -> None:
    """Push, pull one state into the same folder, go back to the project, and undo. Then `push`
    must accept the workspace if, and only if, C-more shows the state that the files come from."""

    def state() -> tuple[str, dict[str, Any]]:
        tables = copy.deepcopy(run.db.tables)
        for row in tables["Tag"]:
            del row["Ref"]
        return run.system.main.title, tables

    def accepts() -> bool:
        return run("push", run.ws, "--dry-run")[0] == EXIT_OK

    before_push = copy.deepcopy(run.db.tables)
    source = state()
    run.edit(tags=[named("T1")], messages=[Message(9, ("Edited",))])
    run.db.lost_answer = answer != "push"
    code = run("push", run.ws)[0]
    run.db.lost_answer = False
    if code == EXIT_OK:
        source = state()
    run.tick()
    if pulled != "nothing":
        main, tables = run.system.main, run.db.tables
        run.db.tables = copy.deepcopy(before_push if "other rows" in pulled else tables)
        if "other rows" in pulled:
            run.db.tables["Message"][0]["String1"] = "of another project"
        if "change" in pulled:
            run.db.tables["Message"][1]["TextSize"] = 98
        if "other name" in pulled:
            title = "C-more HMI (Ver9.03) - [other.cmpv - #1 S]"
            run.system.main = replace(main, title=title)
        assert run("pull", run.ws, "--force")[0] == EXIT_OK
        source = state()
        run.system.main, run.db.tables = main, tables
    accepted = accepts()
    assert accepted == (source == state())
    assert run("undo", run.ws)[0] == EXIT_OK
    if accepted:
        # The files now hold edits of the state that the undo left.
        source = state()
    assert accepts() == (source == state())


def test_push_does_not_take_a_change_in_cmore_for_its_own(run: Edits) -> None:
    run.edit(messages=[Message(9, ("Edited",))])
    run.system.on_ok = lambda: run.db.tables["Message"][0].update(String1="typed in C-more")
    assert run("push", run.ws)[0] == EXIT_OK
    run.system.on_ok = None
    run.edit(messages=[Message(9, ("Edited again",))])
    code, result = run("push", run.ws)
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "changed_since_pull")


def test_a_refused_undo_keeps_the_snapshot_that_another_pull_wrote(run: Edits) -> None:
    run.edit(messages=[Message(9, ("Edited",))])
    assert run("push", run.ws)[0] == EXIT_OK
    run.tick()
    base = run.workspace / ".pycmore" / "base.json"
    of_another_pull = base.read_bytes().replace(b"plant.cmpv", b"other.cmpv")
    run.db.before_write = lambda: base.write_bytes(of_another_pull)
    run.db.fail_write = "Jet refused it"
    assert run("undo", run.ws)[0] == EXIT_DATABASE
    assert base.read_bytes() == of_another_pull


# ---------------------------------------------------------------------------- restore


def test_restore_puts_back_the_newest_backup_without_cmore(run: Edits) -> None:
    run.keep_tag("A")
    run.tick()
    newest = run.keep_tag("B")
    run.system = run.db = None  # type: ignore[assignment]
    base = (run.workspace / ".pycmore" / "base.json").read_bytes()
    code, result = run("restore", run.ws)
    assert (code, result["restored"]) == (EXIT_OK, newest)
    assert result["files"] == ["tags.csv", "messages.json", "events.json"]
    # The backup holds every record of the files that the pull wrote.
    assert result["edits_backup"] is None
    assert run.files() == run.files(Path(result["folder"]))
    assert (run.workspace / ".pycmore" / "base.json").read_bytes() == base
    assert run.text("restore", run.ws) == [
        f"{run.workspace} holds the files of the backup {newest} already."
    ]


def test_restore_of_an_older_backup_backs_up_the_edits_first(run: Edits) -> None:
    older = run.keep_tag("A")
    run.tick()
    run.keep_tag("B")
    run.tick()
    run.edit(tags=[named("C")])
    edited = run.files()
    lines = run.text("restore", run.ws, older)
    assert lines[0] == (
        f"Restored tags.csv, messages.json, events.json in {run.workspace} from the backup {older}."
    )
    assert "  tag C" in lines
    assert f"Run pycmore diff {run.workspace} before you push." in lines[-1]
    assert "A" in read_tags_csv(run.workspace / "tags.csv")
    # The edits are the newest backup, so a second restore puts them back.
    assert run("restore", run.ws)[0] == EXIT_OK
    assert run.files() == edited


def test_restore_keeps_the_chosen_backup_when_it_is_the_oldest(run: Edits) -> None:
    names = []
    for number in range(_edits.KEPT_BACKUPS):
        names.append(run.keep_tag(f"T{number}"))
        run.tick()
    run.edit(tags=[named("F")])
    assert run("restore", run.ws, names[0])[0] == EXIT_OK
    assert run.names() == ["20261217T095000Z", *reversed(names)]


def test_a_size_left_out_is_no_edit_in_c_more_9_03(run: Edits) -> None:
    """A message without a `text_size` has the size 12 there, so nothing would be lost."""
    path = run.workspace / "messages.json"

    def leave_out() -> None:
        document = json.loads(path.read_text(encoding="utf-8"))
        sizes = [record.pop("text_size") for record in document["messages"]]
        assert sizes == [12]
        path.write_text(json.dumps(document), encoding="utf-8")

    leave_out()
    assert run("diff", run.ws)[1]["changes"] == []
    assert run("pull", run.ws, "--force")[1]["edits_backup"] is None
    leave_out()
    run.keep_tag("Extra")
    assert run("restore", run.ws)[1]["edits_backup"] is None


def test_restore_list_shows_the_local_time(run: Edits) -> None:
    assert run.text("restore", run.ws, "list") == [
        f"{run.workspace} has no backup of its files yet."
    ]
    run.keep_tag("A")
    local = START.astimezone()
    assert run.text("restore", run.ws, "list") == [
        f"{FIRST}  (taken {local:%Y-%m-%d %H:%M:%S})  tags.csv, messages.json, events.json"
    ]
    [backup] = run("restore", run.ws, "list")[1]["backups"]
    assert datetime.fromisoformat(backup["time"]) == START


@pytest.mark.parametrize("name", [None, "20200101T000000Z", "..", "../backups"])
def test_restore_refuses_a_backup_that_does_not_exist(run: Edits, name: str | None) -> None:
    if name:
        run.keep_tag("A")
    before = everything(run.workspace)
    code, result = run("restore", run.ws, *([name] if name else []))
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "no_backup")
    assert everything(run.workspace) == before


def test_a_second_restore_puts_back_files_from_a_pull(run: Edits) -> None:
    older = run.keep_tag("A")
    run.tick()
    newest = run.keep_tag("B")
    run.db.tables["Message"][0]["String1"] = "changed in C-more"
    run.tick()
    middle = run.pull_keeps({"messages": ["8"]})
    run.tick()
    pulled = run.files()
    kept = run("restore", run.ws, older)[1]["edits_backup"]
    assert kept["records"] == {"messages": ["8"]}
    assert run.names() == [kept["name"], middle, newest, older]
    assert run("restore", run.ws)[0] == EXIT_OK
    assert run.files() == pulled


@pytest.mark.parametrize("name", ["tags.csv", "messages.json", "events.json"])
def test_restore_replaces_every_file_or_none(
    run: Edits, name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    run.edit(tags=SYNC_TAGS[:1], messages=[Message(8, ("Edited",))], events=[SYNC_EVENT])
    run.pull_keeps({"tags": ["Sync Bit"], "messages": ["8"], "events": ["5"]}, "--force")
    run.tick()
    before = everything(run.workspace)
    block(monkeypatch, name)
    code, result = run("restore", run.ws)
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "file")
    after = everything(run.workspace)
    # The old message 8 is in no other file, so restore has backed it up.
    added = set(after) - set(before)
    assert {p.parent.name for p in added} == {"20261217T093100Z"}
    assert {p: after[p] for p in before} == before
    # The backup made first is the newest, so the message names the one that the user chose.
    assert result["edits_backup"]["name"] == "20261217T093100Z"
    assert result["edits_backup"]["folder"] in result["error"]["message"]
    assert result["error"]["message"].endswith(f"run pycmore restore {run.ws} {FIRST}.")


def test_diff_shows_every_record_that_changed_in_cmore_since_the_backup(run: Edits) -> None:
    run.edit(tags=[named("A"), *SYNC_TAGS[:2]], events=[SYNC_EVENT])
    run.push()
    run.edit(tags=[named("Mine")])
    name = run.pull_keeps({"tags": ["Mine"]}, "--force")
    # Since the backup, somebody deletes a tag, changes a message and an event, and adds a tag.
    tables = run.db.tables
    tables["Tag"] = [r for r in tables["Tag"] if r["TagName"] != "A"]
    tables["Message"][0]["String1"] = "changed in C-more"
    next(r for r in tables["Alarm"] if r["AlarmID"] == 5)["EventName"] = "changed in C-more"
    tables["Tag"].append(_tag(10090, 1, "Added In C-more", 0))
    assert run("pull", run.ws)[0] == EXIT_OK
    assert run("restore", run.ws, name)[0] == EXIT_OK
    code, diff = run("diff", run.ws)
    assert (code, diff["push_refusal"]) == (EXIT_OK, None)
    assert {(c["kind"], c["key"], c["action"]) for c in diff["changes"]} == {
        ("tag", "A", "add"),
        ("tag", "Mine", "add"),
        ("message", "8", "update"),
        ("event", "5", "update"),
    }
    assert diff["not_deleted"]["tags"] == ["Added In C-more"]
