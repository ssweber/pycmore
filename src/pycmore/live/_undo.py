"""Record what a push writes, and take the last push back.

Before it writes, `push` saves `.pycmore/last_push.json` in the workspace. The file names the
backup of `EA_.mdb` with its SHA-256, and lists each row that the push inserts or updates.

The file does not say whether the push reached the project, and `undo` does not rely on it for
that. `undo` compares the backup with the open project. It goes on only if the backup, plus the
rows of the file, gives every row of every table of the open project. So a push that failed, or
whose result nobody knows, is taken back only if all of it is in the project. The comparison
leaves out `Tag.Ref`, the number of times that the project uses a tag. C-more writes that column.

`Tag.Ref` also tells whether an object on a screen uses a tag. C-more 9.03 counts uses
by objects, by event triggers and by embedded values in messages. It counts again when its Tag
Name Database closes with OK. tests/test_undo_live.py checks that the count includes a screen
that was never saved and a screen whose window is closed, and that a wrong `Ref` is corrected. So
`undo` has C-more count again just before it deletes a tag. It refuses if the count is not the
number of events of the push that use the tag. The write's transaction reads `Ref` again.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ._editors import CM5, Editor
from ._jet import Guard, JetDatabase, Param, Statement
from ._project import (
    KEY_COLUMNS,
    Change,
    Project,
    RowWrite,
    field_changes,
    project_from_tables,
    queries,
    update,
    with_every_table,
)
from ._workspace import BASE_FILE, json_bytes, pulled_hashes, replace_file

RECORD_FILE = Path(".pycmore") / "last_push.json"
FORMAT_VERSION = 1

#: The name of `Param.kind` and the Python types of each parameter that a push writes.
_KINDS: dict[str, tuple[type, ...]] = {
    "Integer": (int,),
    "SmallInt": (int,),
    "UnsignedTinyInt": (int,),
    "Boolean": (bool,),
    "Double": (int, float),
    "VarWChar": (str,),
    "LongVarWChar": (str,),
}

Row = dict[str, Any]
Rows = dict[str, list[Row]]


class UndoError(ValueError):
    """Raised when `undo` cannot prove that it would take back exactly the last push.

    `code` names the reason. `details` lists more lines for the user.
    """

    def __init__(self, code: str, message: str, details: Iterable[str] = ()) -> None:
        super().__init__(message)
        self.code = code
        self.details = list(details)


# ---------------------------------------------------------------------------- the record


@dataclass(frozen=True)
class PushRecord:
    """What `.pycmore/last_push.json` holds."""

    project: str
    pushed_at: str
    backup: Path
    sha256: str
    rows: tuple[RowWrite, ...]


def _params_json(params: dict[str, Param]) -> dict[str, list[Any]]:
    return {column: [p.kind, p.value] for column, p in params.items()}


def _params(data: Any) -> dict[str, Param]:
    params = {}
    for column, (kind, value) in data.items():
        types = _KINDS.get(kind)
        if types is None or not isinstance(value, types):
            raise ValueError(f"{column} is {value!r} of the type {kind!r}")
        if isinstance(value, bool) != (kind == "Boolean"):
            raise ValueError(f"{column} is {value!r} of the type {kind!r}")
        params[column] = Param(kind, value)
    if not params:
        raise ValueError("a row has no columns")
    return params


def _row_write(data: Any) -> RowWrite:
    row = RowWrite(data["table"], data["action"], _params(data["key"]), _params(data["values"]))
    if row.action not in ("insert", "update") or tuple(row.key) != KEY_COLUMNS.get(row.table):
        raise ValueError(f"the row {row.action} {row.table} {list(row.key)} is not one of a push")
    if row.action == "insert" and any(row.values.get(c) != p for c, p in row.key.items()):
        raise ValueError(f"the values of a row of {row.table} do not hold its key")
    return row


def save_record(
    folder: Path, project: str, pushed_at: str, backup: Path, rows: Iterable[RowWrite]
) -> Callable[[], None]:
    """Write the record of a push that is about to start to the workspace *folder*.

    Return a function that puts back the record from before, unless another push has written its own
    since. The caller calls it if the push wrote nothing, so that the push before it can still be undone.
    """
    path = folder / RECORD_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    earlier = path.read_bytes() if path.is_file() else None
    full, root = Path(os.path.abspath(backup)), Path(os.path.abspath(folder))
    inside = full.is_relative_to(root)
    data = {
        "version": FORMAT_VERSION,
        "project": project,
        "pushed_at": pushed_at,
        "backup": {
            # A path inside the workspace stays right if the user moves the workspace.
            "path": full.relative_to(root).as_posix() if inside else str(full),
            "sha256": hashlib.sha256(backup.read_bytes()).hexdigest(),
        },
        "rows": [
            {
                "table": row.table,
                "action": row.action,
                "key": _params_json(row.key),
                "values": _params_json(row.values),
            }
            for row in rows
        ],
    }
    return _swap(path, json_bytes(data), earlier)


def _swap(path: Path, new: bytes, earlier: bytes | None) -> Callable[[], None]:
    """Write *new* to *path*, and return a function that puts *earlier* back, or no file for None.

    That function leaves the file alone if another command has written it since.
    """
    replace_file(path, new)

    def put_back() -> None:
        if path.read_bytes() != new:
            return
        if earlier is None:
            path.unlink()
        else:
            replace_file(path, earlier)

    return put_back


def read_record(folder: Path) -> PushRecord:
    """Read the record of the last push from the workspace *folder*.

    Raises:
        UndoError: The workspace has no record ("no_push"), or the record is not valid
            ("push_record").
    """
    path = folder / RECORD_FILE
    if not path.is_file():
        raise UndoError(
            "no_push",
            f"{folder} holds no push that pycmore can undo. There was no push from this folder, or "
            "the last one is undone already.",
        )
    try:
        data = json.loads(path.read_bytes().decode("utf-8"))
        if data["version"] != FORMAT_VERSION:
            raise ValueError(f"its version is {data['version']!r}, not {FORMAT_VERSION}")
        texts = (data["project"], data["pushed_at"], data["backup"]["path"])
        sha256 = data["backup"]["sha256"]
        if not all(isinstance(text, str) for text in (*texts, sha256)):
            raise TypeError("a text is missing")
        rows = tuple(_row_write(row) for row in data["rows"])
        if not rows:
            raise ValueError("it lists no rows")
    except (AttributeError, KeyError, OSError, RecursionError, TypeError, ValueError) as err:
        raise UndoError(
            "push_record", f"pycmore cannot use {path}, its record of the last push: {err}."
        ) from err
    return PushRecord(texts[0], texts[1], folder / texts[2], sha256, rows)


def count_files_as_edited(folder: Path, project: Project) -> Callable[[], None]:
    """Make the snapshot of *folder* name the files that a pull of *project* would write.

    *project* is the project from before the push. Then each workspace file that holds a change
    of the push counts as edited, and `pull` does not replace it without `--force`. Call this
    only if the snapshot matches the open project (`base_matches`).

    Return a function that puts the snapshot back, unless another command has replaced it since.
    """
    path = folder / BASE_FILE
    earlier = path.read_bytes()
    data = json.loads(earlier.decode("utf-8"))
    data["files"] = pulled_hashes(project)
    return _swap(path, json_bytes(data), earlier)


def delete_record(folder: Path, record: PushRecord) -> None:
    """Delete *record*, so that a second undo refuses. Leave the record of a push that came after it."""
    try:
        last = read_record(folder)
    except UndoError:
        return
    if last == record:
        (folder / RECORD_FILE).unlink(missing_ok=True)


# ---------------------------------------------------------------------------- the state


@dataclass(frozen=True)
class State:
    """Every row of every table of an `EA_.mdb`, and the records that `read_project` finds.

    `columns` holds the column names of each table, and `guards` the query behind each table.
    The queries include `Tag.Ref`.
    """

    rows: Rows
    columns: dict[str, tuple[str, ...]]
    project: Project
    guards: list[Guard]


def read_state(db: JetDatabase, editor: Editor = CM5) -> State:
    """Read every table of *db*, a database of *editor*."""
    every = {}
    for name in sorted(db.table_names()):
        order = ", ".join(f"[{c}]" for c in KEY_COLUMNS.get(name, ()))
        every[name] = f"SELECT * FROM [{name}]" + (f" ORDER BY {order}" if order else "")
    wanted = queries(editor)
    results = db.query_many([*every.values(), *wanted.values()])
    tables = dict(zip(every, results[: len(every)], strict=True))
    shown = with_every_table(dict(zip(wanted, results[len(every) :], strict=True)))
    return State(
        {name: table.dicts() for name, table in tables.items()},
        {name: table.columns for name, table in tables.items()},
        project_from_tables(shown, editor),
        [Guard(every[name], table.hash) for name, table in tables.items()],
    )


def read_backup(
    record: PushRecord, open_database: Callable[[Path], JetDatabase], editor: Editor = CM5
) -> State:
    """Read the backup of `EA_.mdb` that the push of *record* made to a project of *editor*.

    pycmore checks and reads a copy, so that Jet changes nothing beside the backup.

    Raises:
        UndoError: The backup is missing ("no_backup"), or is not the file that the push wrote
            ("backup_changed").
    """
    try:
        data = record.backup.read_bytes()
    except OSError as err:
        raise UndoError(
            "no_backup",
            f"pycmore cannot read {record.backup}, the backup that the last push made: "
            f"{err.strerror or err}.",
        ) from err
    if hashlib.sha256(data).hexdigest() != record.sha256:
        raise UndoError(
            "backup_changed", f"{record.backup} is not the backup that the last push made."
        )
    with tempfile.TemporaryDirectory(prefix="pycmore-undo-") as folder:
        copy = Path(folder) / "backup.mdb"
        copy.write_bytes(data)
        return read_state(open_database(copy), editor)


# ---------------------------------------------------------------------------- the proof


def _canonical(table: str, row: Row) -> str:
    """Return the columns of *row* as text that is equal for equal rows. `Tag.Ref` is left out."""
    return json.dumps(
        {
            column: int(value) if isinstance(value, float) and value.is_integer() else value
            for column, value in row.items()
            if (table, column) != ("Tag", "Ref")
        },
        ensure_ascii=False,
        sort_keys=True,
    )


def _find(rows: list[Row], write: RowWrite) -> list[Row]:
    """Return the rows of *rows* with the key of *write*."""
    return [r for r in rows if all(r[c] == p.value for c, p in write.key.items())]


def _name(table: str, row: Row) -> str:
    """Return what the user calls the record that *row* of *table* belongs to."""
    if table == "Tag":
        return f"tag {row['TagName']}"
    if table == "Message":
        return f"message {row['MsgID']}"
    if "AlarmID" in row:
        return f"event {row['AlarmID']}"
    if table == "Device":
        return f"device {row['DeviceName']}"
    return f"the table {table}"


def differences(want: Rows, got: Rows) -> list[str]:
    """Return the name of each record whose rows differ between *want* and *got*."""
    names: dict[str, None] = {}
    for table in sorted(want.keys() | got.keys()):
        if table not in want or table not in got:
            names[f"the table {table}"] = None
            continue
        sides = [Counter(_canonical(table, r) for r in side[table]) for side in (want, got)]
        for changed in (sides[0] - sides[1], sides[1] - sides[0]):
            names.update(dict.fromkeys(_name(table, json.loads(text)) for text in changed))
    return list(names)


def _after_push(before: State, writes: Iterable[RowWrite]) -> Rows:
    """Return the rows that *before* holds after a push of *writes*."""
    after = {table: [dict(row) for row in rows] for table, rows in before.rows.items()}
    for write in writes:
        columns = before.columns.get(write.table, ())
        unknown = (write.key.keys() | write.values.keys()) - set(columns)
        if unknown:
            raise UndoError(
                "push_record",
                f"The backup has no column {min(unknown)} in the table {write.table}.",
            )
        rows = after[write.table]
        values = {column: p.value for column, p in write.values.items()}
        if write.action == "insert":
            # Jet stores null in a column that an INSERT does not name.
            rows.append({**dict.fromkeys(columns), **values})
            continue
        found = _find(rows, write)
        if len(found) != 1:
            raise UndoError(
                "push_record",
                f"The backup has {len(found)} rows of {write.table} for a row that the last push "
                "updated.",
            )
        found[0].update(values)
    return after


@dataclass(frozen=True)
class TagUse:
    """How often the project uses a tag that the undo deletes, or whose data type it changes.

    `ref` is C-more's count, and `by_push` the number of events of the push that use the tag.
    """

    name: str
    ref: int
    by_push: int


@dataclass(frozen=True)
class Undo:
    """What an undo writes and what it tells the user.

    `tags` holds each tag that the undo may write only if nothing else uses the tag.
    """

    statements: list[Statement]
    changes: list[Change]
    tags: list[TagUse]
    warnings: list[str]


def prove(record: PushRecord, before: State, now: State) -> Undo:
    """Return the undo of the push of *record*, after the proof that it is in *now*.

    *before* is the state in the backup, and *now* the open project.

    Raises:
        UndoError: The project does not hold the push ("not_in_project"), or is not exactly as
            the push left it ("changed_since_push").
    """
    if not differences(before.rows, now.rows):
        raise UndoError(
            "not_in_project",
            "The project holds nothing of the last push: its tags, messages and events are as they "
            "were just before it. An earlier push may still be in the project, but undo takes back "
            "only the last one.",
        )
    changed = differences(_after_push(before, record.rows), now.rows)
    if changed:
        raise UndoError(
            "changed_since_push",
            "The project is not exactly as the last push left it, so pycmore cannot tell the "
            "push from the other changes. The list below names the records that differ.",
            changed,
        )
    changes = _changes(before.project, now.project)
    return Undo(
        undo_statements(record.rows, before.rows, now.rows),
        changes,
        _tag_uses(record, before, now),
        [
            *_tag_warnings(changes, now.project.editor),
            *_message_warnings(changes),
            *_sound_warnings(before.project, now.project),
        ],
    )


def undo_statements(writes: Sequence[RowWrite], before: Rows, now: Rows) -> list[Statement]:
    """Return the statements that take *writes* back.

    They delete the rows that the push inserted, and write the values of *before* to the columns
    that it changed. The last row of the push comes first.
    """
    statements = []
    for write in reversed(writes):
        old, new = (_find(rows[write.table], write) for rows in (before, now))
        if len(new) != 1 or len(old) != (write.action == "update"):
            raise UndoError(
                "push_record", f"A row of {write.table} is not one that the push wrote."
            )
        if write.action == "insert":
            where = dict(write.key)
            if write.table == "Tag":
                where["TagName"] = write.values["TagName"]
            keys = " AND ".join(f"[{c}] = ?" for c in where)
            sql = f"DELETE FROM [{write.table}] WHERE {keys}"
            statements.append(Statement(sql, tuple(where.values())))
            continue
        values = {
            column: Param(p.kind, old[0][column])
            for column, p in write.values.items()
            if old[0][column] != new[0][column]
        }
        if values:
            statements.append(update(write.table, values, write.key).statement())
    return statements


def _changes(before: Project, now: Project) -> list[Change]:
    """Return each record that differs between *before* and *now*, as the undo changes it."""
    changes = []
    for kind in ("tags", "messages", "events"):
        old_records: dict[Any, Any] = getattr(before, kind)
        for key, record in getattr(now, kind).items():
            old = old_records.get(key)
            if old is None:
                changes.append(Change(kind, str(key), "remove"))
                continue
            notes = ()
            if kind == "events" and now.event_rows[key].enabled != before.event_rows[key].enabled:
                notes = ("The push enabled this event. The undo disables it again.",)
            if old != record or notes:
                fields = field_changes(record, old)
                changes.append(Change(kind, str(key), "revert", fields, notes))
    return changes


def _tag_uses(record: PushRecord, before: State, now: State) -> list[TagUse]:
    """Return the use of each tag that the push added, or whose data type it changed."""
    old = {row["TagID"]: row for row in before.rows["Tag"]}
    by_push = Counter(
        row["TagID"]
        for write in record.rows
        if write.table == "AlarmEventTag"
        for row in _find(now.rows["AlarmEventTag"], write)
    )
    return [
        TagUse(str(row["TagName"]), int(row["Ref"] or 0), by_push[row["TagID"]])
        for row in now.rows["Tag"]
        if row["TagID"] not in old or old[row["TagID"]]["DataType"] != row["DataType"]
    ]


def _tag_warnings(changes: Iterable[Change], editor: Editor) -> list[str]:
    """Return a warning if the undo removes tags."""
    if not any((c.kind, c.action) == ("tags", "remove") for c in changes):
        return []
    return [
        "pycmore relies on C-more's own count of the uses of a tag. Nobody has tested whether it "
        f"counts uses outside {editor.counted_uses}."
    ]


def _message_warnings(changes: Iterable[Change]) -> list[str]:
    """Return a warning if the undo removes messages. C-more keeps no count of their uses."""
    removed = [c.key for c in changes if (c.kind, c.action) == ("messages", "remove")]
    if not removed:
        return []
    return [
        f"pycmore cannot tell whether an object on a screen shows message {', '.join(removed)}. "
        "If you have set one to show it since the push, change that object in C-more."
    ]


def check_uses(tags: Iterable[TagUse], *, counted: bool) -> None:
    """Check that nothing but the push uses any tag of *tags*.

    With *counted*, C-more has just counted the uses again, and each count must be exact.
    Without it, a count can be out of date, so only a count that is too high is refused.

    Raises:
        UndoError: Something else uses a tag ("tag_in_use").
    """
    used = [t for t in tags if t.ref > t.by_push or (counted and t.ref != t.by_push)]
    if used:
        raise UndoError(
            "tag_in_use",
            "An object on a screen, or something else that the push did not write, uses a tag "
            "that the undo would delete or whose data type it would change. Take the tag off in "
            "C-more. Then open the Tag Name Database and close it with OK, so that C-more counts "
            "the uses again.",
            (f"tag {t.name}: C-more counts {t.ref} uses, the push made {t.by_push}" for t in used),
        )


def _sound_warnings(before: Project, now: Project) -> list[str]:
    """Return a warning for each sound file that a message plays again after the undo, if no
    message plays it now. C-more leaves such a file out of the project when it saves."""

    def played(project: Project) -> dict[str, int]:
        return {m.sound_file: n for n, m in project.messages.items() if m.sound and m.sound_file}

    return [
        f"Message {number} plays the sound {sound} again. If C-more has saved the project since "
        "the push, the project may no longer hold the sound file. Check the message in the "
        "Message Database, and choose the file again if it is missing."
        for sound, number in played(before).items()
        if sound not in played(now)
    ]
