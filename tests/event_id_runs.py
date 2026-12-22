"""Record the EventID and ActionID that C-more's Event Manager writes for an event (issue #55).

    uv run python -m tests.event_id_runs OUT [CASE ...]

Each case opens a copy of a committed project on the runner's hidden desktop and runs the
steps of `CASES` on it. Most steps import events that this module builds from dataclasses.
`Delete` and `Renumber` change the working `EA_.mdb` of that copy directly, to make gaps and
an order that C-more did not write in these runs. After each step, the run reads the ids of
every event table. It writes them all to `OUT/event_ids.json`.

The case `event_manager` presses Copy and Paste in the Event Manager. The hidden desktop shares
the clipboard with the user's desktop, so this case may replace what the user copied.

`tests/fixtures/cmore/v9.03/event-ids/` holds the file of a committed run, and its README
gives the rule that the numbers follow.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pycmore import (
    AlarmAction,
    BacklightAction,
    Event,
    MathAction,
    MessageBoxAction,
    ScheduleTrigger,
    ScreenCaptureAction,
    ScreenChangeAction,
    ScreenTrigger,
    SoundAction,
    Tag,
    TagAction,
    TagCombinationTrigger,
    TagCopyAction,
    TagTrigger,
    format_events_all_xls,
    format_events_xls,
    format_tags_csv,
)
from pycmore.live._jet import JetDatabase, Statement

BIT = TagTrigger("Id Bit")
WORD = TagTrigger("Id Word", "S16", "Outside", -5, 5)
TAGS = [Tag("Id Bit", "Discrete"), Tag("Id Word", "Signed_int_16")]


def alarm(number: int) -> Event:
    """Return an event with a tag trigger and one Alarm action: the kind that push adds."""
    return Event(number, f"Alarm {number}", BIT, (AlarmAction((f"Text {number}",)),))


def box(number: int) -> Event:
    """Return an event with a tag trigger and one Message Box action."""
    return Event(number, f"Box {number}", BIT, (MessageBoxAction(),))


def combination(number: int) -> Event:
    """Return an event with a tag combination trigger and one Sound action."""
    return Event(
        number, f"Combination {number}", TagCombinationTrigger(1, [BIT, WORD]), (SoundAction(),)
    )


# Every trigger type, and every action type but Mail and FTP. Event 103 comes before 102, so
# that the order of the file differs from the order of the event numbers.
MIXED = [
    Event(101, "Tag, two actions", BIT, (AlarmAction(("One",)), SoundAction())),
    Event(103, "Combination", TagCombinationTrigger(1, [BIT, WORD]), (MessageBoxAction(),)),
    Event(
        102,
        "Tag, all actions",
        WORD,
        (
            SoundAction(),
            ScreenCaptureAction(),
            TagAction("Id Bit"),
            TagCopyAction("Id Word", "S16", "Id Word", "S16"),
            BacklightAction(),
            ScreenChangeAction(1),
            MathAction("Id Word", "1 + 2"),
            MessageBoxAction(),
            MessageBoxAction("ERROR"),
            AlarmAction(("Last",)),
        ),
    ),
    Event(104, "Date", ScheduleTrigger(["MON"]), (SoundAction(), TagAction("Id Bit"))),
    Event(105, "Screen", ScreenTrigger(1), (MessageBoxAction(),)),
    Event(106, "Screen again", ScreenTrigger(1, "Closed"), (MessageBoxAction(),)),
    Event(107, "Combination again", TagCombinationTrigger(2, [BIT, WORD]), (SoundAction(),)),
]


@dataclass(frozen=True)
class Import:
    """One Event Manager import, with Overwrite Existing Event Manager on."""

    events: tuple[Event, ...]
    layout: str = "simple"


@dataclass(frozen=True)
class Delete:
    """Delete the rows of one event with an Alarm action from the working `EA_.mdb`."""

    number: int


@dataclass(frozen=True)
class Renumber:
    """Write other ids into the rows of one event with one action in the working `EA_.mdb`."""

    number: int
    event_id: int
    action_id: int


@dataclass(frozen=True)
class EventManager:
    """Open the Event Manager, press *buttons* and close it with OK.

    The Event Manager selects its first event when it opens, so Delete deletes the event with
    the lowest number, and Copy and Paste add a copy of it.
    """

    buttons: tuple[str, ...] = ()


Step = Import | Delete | Renumber | EventManager


def new(*numbers: int) -> Import:
    """Return a Simple import of one `alarm` event for each of *numbers*, in that order."""
    return Import(tuple(alarm(n) for n in numbers))


#: Each case: the project, and the steps that run on one copy of it.
CASES: dict[str, tuple[str, list[Step]]] = {
    # A project with no event, then one with every trigger type.
    "mixed": ("base/base_T7W.cmpv", [Import(tuple(MIXED), "all"), new(20, 21), new(1)]),
    # The fixture's event 4 has an Alarm and a Sound action.
    "fixture": ("fixture.cmpv", [Import(tuple(MIXED), "all"), new(20), new(22)]),
    # Events that own no row in the two tables that an alarm event uses.
    "others_only": (
        "base/base_T7W.cmpv",
        [Import((combination(1), combination(2), combination(3)), "all"), new(20), new(21)],
    ),
    # A tag trigger in every event, and an Alarm action in none.
    "boxes_only": ("base/base_T7W.cmpv", [Import((box(1), box(2)), "all"), new(20)]),
    # A gap in the middle, then the highest number gone.
    "gaps": (
        "base/base_T7W.cmpv",
        [
            new(1, 2, 3, 4, 5),
            Delete(2),
            EventManager(),
            new(6),
            Delete(6),
            new(7, 8),
        ],
    ),
    # The largest numbers are in other tables than AlarmEventTag and AlarmActionAlarm.
    "larger_elsewhere": (
        "base/base_T7W.cmpv",
        [
            Import((alarm(1), alarm(2), combination(3)), "all"),
            Renumber(3, 40, 60),
            EventManager(),
            new(20),
            new(21),
        ],
    ),
    # The largest numbers belong to the lowest event number.
    "larger_first": (
        "base/base_T7W.cmpv",
        [
            new(1, 2, 3),
            Renumber(1, 30, 50),
            new(20),
        ],
    ),
    # The numbers of issue #55: a Message Box action on each of the last three events.
    "issue_55": (
        "base/base_T7W.cmpv",
        [
            Import((alarm(1), alarm(2), combination(3), box(4), box(5)), "all"),
            Renumber(3, 5, 5),
            Renumber(4, 3, 3),
            Renumber(5, 4, 4),
            new(20),
            new(21),
        ],
    ),
    # A file that does not list the events in the order of their numbers, then a lower number.
    "file_order": (
        "base/base_T7W.cmpv",
        [new(30, 10, 20), EventManager(), new(5), EventManager(), new(40, 3)],
    ),
    "file_order_all": (
        "base/base_T7W.cmpv",
        [Import((alarm(30), alarm(10), alarm(20)), "all")],
    ),
    # Deletes and adds an event in the Event Manager.
    "event_manager": (
        "fixture.cmpv",
        [EventManager(("Delete",)), EventManager(("Copy", "Paste"))],
    ),
    # An import that gives an event another trigger and other actions.
    "overwrite": (
        "base/base_T7W.cmpv",
        [
            Import((alarm(1), alarm(2), alarm(3), box(4)), "all"),
            Import((combination(2),), "all"),
            new(20),
            Import((alarm(4),)),
            new(21),
        ],
    ),
}


def _id_tables(db: JetDatabase) -> dict[str, str]:
    """Return the id column of each event table that has one, by table name."""
    names = sorted(n for n in db.table_names() if n.startswith(("AlarmEvent", "AlarmAction")))
    results = db.query_many([f"SELECT * FROM [{n}]" for n in names])
    columns = {}
    for name, table in zip(names, results, strict=True):
        for column in ("EventID", "ActionID"):
            if column in table.columns:
                columns[name] = column
    return columns


def read_ids(db: JetDatabase) -> dict[str, list[list[Any]]]:
    """Return the number columns of `Alarm` and `[AlarmID, id]` of each row of the others.

    A table with no row is left out."""
    columns = _id_tables(db)
    alarm_rows, *others = db.query_many(
        [
            "SELECT [AlarmID], [EventType], [EventID], [Action] FROM [Alarm] ORDER BY [AlarmID]",
            *(
                f"SELECT [AlarmID], [{c}] FROM [{t}] ORDER BY [AlarmID], [{c}]"
                for t, c in columns.items()
            ),
        ]
    )
    ids = {"Alarm": [list(r) for r in alarm_rows.rows]}
    ids.update({t: [list(r) for r in rows.rows] for t, rows in zip(columns, others, strict=True)})
    return {t: rows for t, rows in ids.items() if rows}


TRIGGER_TABLES = {
    0: "AlarmEventTag",
    1: "AlarmEventDate",
    2: "AlarmEventScr",
    3: "AlarmEventTagComb",
}
ACTION_TABLES = {0: "AlarmActionAlarm", 3: "AlarmActionSound", 9: "AlarmActionMsgBox"}


def statements(db: JetDatabase, step: Delete | Renumber) -> list[Statement]:
    """Return the statements that make the change of *step*.

    Jet does not update an AutoNumber column. A renumbered row is a copy of the old row with
    the other id, and the old row is deleted.
    """
    where = f"[AlarmID] = {step.number}"
    if isinstance(step, Delete):
        tables = ("Alarm", "AlarmEventTag", "AlarmActionAlarm")
        return [Statement(f"DELETE FROM [{t}] WHERE {where}") for t in tables]
    row = db.query(f"SELECT [EventType], [Action] FROM [Alarm] WHERE {where}").dicts()[0]
    action_type, _, checked = (int(n) for n in row["Action"].split())
    result = [
        Statement(
            f"UPDATE [Alarm] SET [EventID] = {step.event_id}, "
            f"[Action] = '{action_type} {step.action_id} {checked}' WHERE {where}"
        )
    ]
    for table, column, value in (
        (TRIGGER_TABLES[row["EventType"]], "EventID", step.event_id),
        (ACTION_TABLES[action_type], "ActionID", step.action_id),
    ):
        old = db.query(f"SELECT * FROM [{table}] WHERE {where}").dicts()[0]
        if old[column] == value:
            continue
        names = list(old)
        into = ", ".join(f"[{n}]" for n in names)
        values = ", ".join(str(value) if n == column else f"[{n}]" for n in names)
        result += [
            Statement(
                f"INSERT INTO [{table}] ({into}) SELECT {values} FROM [{table}] WHERE {where}"
            ),
            Statement(f"DELETE FROM [{table}] WHERE {where} AND [{column}] <> {value}"),
        ]
    return result


def import_bytes(step: Import) -> bytes:
    """Return the file that *step* imports."""
    events = list(step.events)
    return format_events_all_xls(events) if step.layout == "all" else format_events_xls(events)


def describe(step: Step) -> dict[str, Any]:
    """Return what the result file says about *step*."""
    if isinstance(step, Import):
        return {
            "step": f"import {step.layout}",
            "events": [e.number for e in step.events],
            "sha256": hashlib.sha256(import_bytes(step)).hexdigest(),
        }
    return {"step": repr(step)}


def use_event_manager(s: Any, label: str, step: EventManager) -> None:
    """Run *step* in the session *s*. Confirm only the question that Delete asks."""
    from .test_cmore_runner import cr

    window = cr._open_database(s, label, cr.KINDS["events-simple"])  # noqa: SLF001
    for button in step.buttons:
        s.click(label, window, button)
        if button == "Delete":
            box = s.settle(
                label,
                cr.STARTUP_PROMPTS,
                target=cr._is_box,  # noqa: SLF001
                background=cr._one_of(window),  # noqa: SLF001
            )
            cr._check_texts(s, label, box, ("Do you want to delete selected Event(s)?",))  # noqa: SLF001
            s.answer(label, box, cr.Prompt("Delete", cr.BOX_TITLE, "OK", exact=True))
    cr._close_database(s, label, window)  # noqa: SLF001


def run_case(s: Any, db: JetDatabase, name: str, record: list[dict[str, Any]]) -> None:
    """Run the steps of the case *name* on the open project, and add each to *record*."""
    from .test_cmore_runner import cr

    def import_file(label: str, kind: str, path: Path) -> None:
        outcome = cr.import_file(s, label, cr.KINDS[kind], path, True, s.out / f"{label}_log.csv")
        if outcome["log"] is not None or cr.import_errors(outcome):
            raise RuntimeError(f"C-more did not accept {path.name}: {outcome}")

    tags = s.out / "tags.csv"
    tags.write_bytes(format_tags_csv(TAGS).encode("cp1252"))
    import_file(f"{name}_tags", "tags", tags)
    record.append({"step": "start", "ids": read_ids(db)})
    for index, step in enumerate(CASES[name][1], 1):
        label = f"{name}_{index}"
        if isinstance(step, Import):
            path = s.out / f"{label}.xls"
            path.write_bytes(import_bytes(step))
            import_file(label, f"events-{step.layout}", path)
        elif isinstance(step, EventManager):
            use_event_manager(s, label, step)
        else:
            db.write(statements(db, step))
        record.append({**describe(step), "ids": read_ids(db)})


def run(out: Path, names: list[str]) -> None:
    """Run the cases *names* in one session and write the ids after each step to *out*."""
    from pycmore.live._cmore import select_target

    from .test_cli_live import live_system, on_desktop
    from .test_cmore_runner import FIXTURES, cd, cr

    cases: dict[str, Any] = {}
    result: dict[str, Any] = {"git": cr.git_state(), "cases": cases}
    owner = "event id runs (issue #55)"
    # The case `event_manager` uses the clipboard, which all runs share.
    lock = cd.CmoreLock(cd.default_lock_path(), owner, alone=True)
    with lock, cd.cmore_session(owner, held=lock) as (desktop, pid):
        version = desktop.file_version(cd.EA_PGM)
        result["ea_pgm"] = ".".join(map(str, version)) if version else None
        s = cr.Session(desktop, pid, out, cr.Settings())
        s.start()
        for name in names:
            project = CASES[name][0]
            copy = out / f"{name}.cmpv"
            shutil.copyfile(FIXTURES / project, copy)
            sha = hashlib.sha256(copy.read_bytes()).hexdigest()
            s.open(copy)
            system = live_system(desktop)
            database = on_desktop(
                desktop, lambda system=system: select_target(system, pid=pid).database
            )
            cases[name] = {"project": project, "project_sha256": sha, "steps": []}
            run_case(s, JetDatabase(database), name, cases[name]["steps"])
            s.close()
            # Written after each case, so that a run that is cut off leaves what it read.
            (out / "event_ids.json").write_text(to_text(result), encoding="utf-8", newline="\n")


def to_text(result: dict[str, Any]) -> str:
    """Return *result* as JSON with one line for each table of ids."""
    text = json.dumps(result, indent=1, ensure_ascii=False)
    # A table's ids are lists of rows, which hold only numbers and strings.
    inner = re.compile(r"\[[^\[\]{}]*\]|\[(?:\s*\[[^\[\]{}]*\],?)*\s*\]")
    return inner.sub(lambda m: json.dumps(json.loads(m[0]), ensure_ascii=False), text) + "\n"


def main(argv: list[str]) -> int:
    out = Path(argv[0]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    run(out, argv[1:] or list(CASES))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
