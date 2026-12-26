"""Live tests of `pycmore push` and `pycmore undo` in C-more Micro 4.51.

    PYCMORE_LIVE=1 uv run pytest tests/test_cli_micro_live.py

EA1-PGM runs on the runner's hidden desktop and opens projects that `write_micro` made. One test compares
every row after a push with the rows after EA1-PGM's own imports of the same records. The imports store the
folder of the file in the user's registry. The user allowed that on December 24, 2026.

The two ways differ in this, and the comparison allows for it:

- The import writes null for each empty text of a new record. `push` writes an empty text.
- The import keeps the size of a message that it overwrites, and stores the text color as the back color too.
  EA1-PGM shows no back color for a message.
- The import gives a new message with a size above 6 the size 2. So the messages here have smaller sizes.
"""

from __future__ import annotations

import json
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore._xls import write_xls
from pycmore.colors import Color
from pycmore.ea9._container import MICRO as MICRO_FILE
from pycmore.ea9._container import parse_container
from pycmore.ea9._rect import Rect
from pycmore.ea9.micro import read_micro, write_micro
from pycmore.ea9.objects import PushButton
from pycmore.ea9.project import read_devices
from pycmore.live._cmore import StepError, mark_changed, select_target
from pycmore.live._editors import MICRO
from pycmore.live._win32 import Control, Win32System
from pycmore.live._workspace import format_messages_json, read_workspace
from pycmore.messages import _HEADER, Message
from pycmore.screens import MicroAlarm, when
from pycmore.tags import Device, Tag, TagDataType, format_tags_csv, write_tags_csv
from tests.micro_candidates import micro_screen
from tests.test_cli_live import cli, live_system, on_desktop, press_ok_in_tag_name_database
from tests.test_cmore_runner import cd, cr
from tests.test_undo_push_live import close, open_project, read_tables, working_database

from micro_import_screens import import_screens  # isort: skip  # `tests.test_cmore_runner` puts devtools on the path.
import micro_state  # isort: skip

pytestmark = pytest.mark.cmore

T = TagDataType
YELLOW = Color(247, 243, 0)
Tables = dict[str, list[dict[str, Any]]]


def click(name: str, data_type: TagDataType, address: str, count: int = 1, **more: Any) -> Tag:
    return Tag(name, data_type, address, Device("click"), data_count=count, **more)


def message(number: int, text: str, size: int = 3, **more: Any) -> Message:
    return Message(number, (text,), text_size=size, **more)


HELD_TAGS = [
    click("RUN CMD", T.DISCRETE, "C1"),
    click("SPEED", T.SIGNED_INT_16, "DS1"),
    Tag("INT TEXT", T.ASCII_STRING, data_count=12),
]
HELD_MESSAGES = {1: "Idle", 2: "Running", 3: "Fault"}
NEW_TAGS = [
    click("PUSH X1", T.DISCRETE, "X001"),
    click("PUSH Y1", T.DISCRETE, "Y1"),
    click("PUSH DS", T.SIGNED_INT_16, "DS100"),
    click("PUSH DD", T.SIGNED_INT_32, "DD20"),
    click("PUSH DF", T.FLOATING_PT_32, "DF5"),
    click("PUSH TXT", T.ASCII_STRING, "TXT9", 40),
    click("TEMPÉRATURE ß", T.FLOATING_PT_32, "DF10"),
    click("N" * 40, T.UNSIGNED_INT_16, "DH3"),
    Tag("PUSH BIT", T.DISCRETE),
    Tag("PUSH INT", T.SIGNED_INT_32, retentive=True),
    Tag("PUSH NOTE", T.ASCII_STRING, data_count=20, retentive=True),
]
CHANGED_TAGS = [
    click("SPEED", T.SIGNED_INT_16, "DS22"),
    Tag("INT TEXT", T.ASCII_STRING, data_count=20, retentive=True),
]
NEW_MESSAGES = [
    message(4, "Next number", 0),
    message(9, "Color", 1, text_color=YELLOW),
    message(10, "Beeps", 2, sound=True, sound_repeat=10),
    message(200, " spaces ", 4),
    message(254, "007", 5),
    message(255, "x" * 128, 6),
]
CHANGED_MESSAGES = [
    message(2, "Changed text", text_color=YELLOW),
    message(3, "Fault", sound=True, sound_repeat=4),
]


class ImportDesktop(cd.Win32Desktop):
    """A desktop whose runs may import tags and messages from a file."""

    table_imports = True


@contextmanager
def ea1_pgm(out: Path) -> Generator[cr.Session]:
    """Yield a session of the hidden EA1-PGM, and check that it changes no file of the user."""
    if not cd.MICRO.exe.is_file():
        pytest.fail(f"This test needs {cd.MICRO.full_name}, and there is no {cd.MICRO.exe}.")
    out.mkdir()
    with (
        micro_state.guard({}),
        cd.cmore_session(
            "live test of pycmore push in C-more Micro",
            editor=cd.MICRO,
            desktop_factory=ImportDesktop,
        ) as (desktop, pid),
    ):
        s = cr.Session(desktop, pid, out, cr.Settings(timeout=60), False, cd.MICRO)
        s.start()
        yield s


def write_project(path: Path) -> None:
    write_micro(
        path,
        [micro_screen(1, "Main")],
        HELD_TAGS,
        messages=dict(HELD_MESSAGES),
        alarms=[MicroAlarm("Running", when("RUN CMD", "==", 1), backlight="yellow")],
    )


def edit(workspace: Path) -> None:
    """Write the new and the changed records into the files of *workspace*."""
    held = read_workspace(workspace)
    tags = {t.tag_name: t for t in [*held.tags, *NEW_TAGS, *CHANGED_TAGS]}
    messages = {m.number: m for m in [*held.messages, *NEW_MESSAGES, *CHANGED_MESSAGES]}
    (workspace / "tags.csv").write_bytes(format_tags_csv(tags).encode("cp1252"))
    (workspace / "messages.json").write_bytes(format_messages_json(messages.values()))


def rows(s: cr.Session) -> Tables:
    """Return the rows of every table of the open project."""
    tables = read_tables(working_database(s.desktop, s.pid))
    return {name: [json.loads(row) for row in found] for name, found in tables.items()}


def run(s: cr.Session, *argv: str, code: int = 0) -> dict[str, Any]:
    """Run `pycmore`, check its exit code and return its output."""
    found, result = cli(s.desktop, *argv, "--pid", str(s.pid))
    assert found == code, result
    return result


def in_order(found: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(found, key=lambda row: json.dumps(row, sort_keys=True))


def without_uses(tables: Tables) -> Tables:
    return {
        name: in_order([{k: v for k, v in row.items() if k != "Ref"} for row in found])
        for name, found in tables.items()
    }


def records(workspace: Path) -> tuple[dict[str, Tag], dict[int, Message]]:
    held = read_workspace(workspace)
    return {t.tag_name: t for t in held.tags}, {m.number: m for m in held.messages}


# ---------------------------------------------------------------------------- the import

TITLES = {
    "tags": "Import Tag name Database from Excel/CSV File",
    "messages": "Import Message Database",
}
OVERWRITE = {
    "tags": "Overwrite Existing Tags",
    "messages": "Import Message that have the same Message #. (Message Overwrite)",
}
COMMANDS = {"tags": cd.MICRO_IMPORT_TAGS, "messages": cd.MICRO_IMPORT_MESSAGES}


def import_table(s: cr.Session, kind: str, path: Path) -> None:
    """Import the records of *kind* in *path* with File > Import, and overwrite those that are there."""
    title = TITLES[kind]
    completed = cr.Prompt(
        "Import completed", cd.MICRO.open_title, "OK", exact=True, text="Import Completed."
    )
    s.command(COMMANDS[kind])
    s.file_dialog("import", "Open", path)
    dialog = s.settle("import", (), target=lambda w: w.title == title and w.enabled)
    s.set_check("import", dialog, "My file contains a Header Row", True)
    s.set_check("import", dialog, OVERWRITE[kind], True)
    s.click("import", dialog, "Import")
    # EA1-PGM shows its log if it refuses a row. That window is not in this list, so it stops the run.
    s.settle(
        "import",
        (cr.MICRO_EMBEDDED_TAGS, completed),
        background=lambda w: w.hwnd == dialog.hwnd or w.cls.startswith("TfrmStatus"),
        finished=lambda main: main.enabled,
    )
    assert s.answered[-1]["prompt"] == completed.name


def write_messages(path: Path, messages: list[Message]) -> Path:
    """Write *messages* in the layout of EA1-PGM: no marker row, and numbers of the palette."""
    lines: list[list[Any]] = [list(_HEADER)]
    for m in messages:
        color, back = (cd.MICRO.color_number(c) for c in (m.text_color, m.back_color))
        lines.append([m.number, color, False, back, False, m.text_size, False, m.sound, ""])
        lines[-1] += [m.sound_repeat, m.texts[0], *[""] * 8]
    write_xls(path, "Message", lines)
    return path


def comparable(tables: Tables) -> Tables:
    """Return *tables* without the differences that the docstring of this module names."""
    changed = {m.number for m in CHANGED_MESSAGES}
    result = {}
    for name, found in tables.items():
        result[name] = [{k: "" if v is None else v for k, v in row.items()} for row in found]
        if name == "Message":
            for row in result[name]:
                if row["MsgID"] in changed:
                    del row["TextBackColor"]
        result[name] = in_order(result[name])
    return result


# ---------------------------------------------------------------------------- the tests


def test_push_writes_the_rows_of_the_import_and_undo_takes_them_out(tmp_path: Path) -> None:
    out = tmp_path / "out"
    with ea1_pgm(out) as s:
        pushed, imported, saved = (out / f"{n}.mgp" for n in ("pushed", "imported", "saved"))
        write_project(pushed)
        write_project(imported)
        workspace = tmp_path / "ws"
        ws = str(workspace)

        open_project(s, pushed)
        before = rows(s)
        run(s, "pull", ws)
        edit(workspace)

        # `push` refuses while a dialog is open.
        s.command(cd.MICRO_MESSAGE_DATABASE)
        dialog = s.settle("busy", (), target=lambda w: w.title == "Message Database" and w.enabled)
        assert run(s, "push", ws, code=3)["error"]["code"] == "busy"
        s.click("busy", dialog, "Close")
        s.settle("busy", (), finished=lambda main: main.enabled)
        assert rows(s) == before

        result = run(s, "push", ws)
        assert result["save"]["asks_on_close"] is True
        assert result["save"]["auto_save_backup"] == "pushed.bak"
        added, changed = (
            {kind: n[action] for kind, n in result["counts"].items() if kind != "events"}
            for action in ("add", "update")
        )
        assert added == {"tags": len(NEW_TAGS), "messages": len(NEW_MESSAGES)}
        assert changed == {"tags": len(CHANGED_TAGS), "messages": len(CHANGED_MESSAGES)}
        after_push = rows(s)

        run(s, "undo", ws)
        assert rows(s) == before
        run(s, "push", ws)
        assert rows(s) == after_push

        # The OK of Project Option made EA1-PGM ask. The runner answers No, so the push is gone.
        assert close(s)
        open_project(s, pushed)
        assert rows(s) == before

        # docs/guides/command-details.md names this way back.
        run(s, "pull", ws, "--force")
        run(s, "restore", ws)
        run(s, "push", ws)
        s.save_as(saved)
        assert not close(s)
        open_project(s, saved)
        assert rows(s) == after_push
        again = tmp_path / "again"
        run(s, "pull", str(again))
        assert records(again) == records(workspace)
        s.close()
        # The OK of Project Option changes no alarm, screen, PLC or setting of the panel.
        old, new = read_micro(pushed), read_micro(saved)
        for field in ("panel", "screens", "alarms", "losses"):
            assert getattr(new, field) == getattr(old, field), field
        plcs = [
            read_devices(parse_container(each.read_bytes(), MICRO_FILE)) for each in (pushed, saved)
        ]
        assert plcs[0] == plcs[1]

        # A close asks to save after an undo too. The project is saved first, so only the undo can make
        # EA1-PGM ask. `undo` needs the file name of the push.
        kept = out / "kept" / pushed.name
        kept.parent.mkdir()
        second = str(tmp_path / "second")
        open_project(s, pushed)
        run(s, "pull", second)
        edit(Path(second))
        run(s, "push", second)
        s.save_as(kept)
        assert not close(s)
        open_project(s, kept)
        assert rows(s) == after_push
        run(s, "undo", second)
        assert rows(s) == before
        assert close(s)

        # The new records first. An import that also overwrites tags leaves out numbers.
        open_project(s, imported)
        assert rows(s) == before
        for step, (tags, messages) in enumerate(
            ((NEW_TAGS, NEW_MESSAGES), (CHANGED_TAGS, CHANGED_MESSAGES))
        ):
            csv = out / f"tags{step}.csv"
            write_tags_csv(csv, tags)
            import_table(s, "tags", csv)
            import_table(s, "messages", write_messages(out / f"messages{step}.xls", messages))
        on_desktop(s.desktop, lambda: press_ok_in_tag_name_database(s.desktop, s.pid))
        after_import = rows(s)
        s.close()
    assert comparable(after_push) == comparable(after_import)


def edit_type(workspace: Path, name: str) -> None:
    """Make the tag *name* in the files of *workspace* an internal Signed_int_16."""
    tags = [
        replace(t, data_type=T.SIGNED_INT_16) if t.tag_name == name else t
        for t in read_workspace(workspace).tags
    ]
    (workspace / "tags.csv").write_bytes(format_tags_csv(tags).encode("cp1252"))


def test_undo_and_a_new_data_type_are_refused_while_a_screen_uses_the_tag(tmp_path: Path) -> None:
    out = tmp_path / "out"
    with ea1_pgm(out) as s:
        project, source = out / "pushed.mgp", out / "source.mgp"
        write_project(project)
        tag = next(t for t in NEW_TAGS if t.tag_name == "PUSH BIT")
        button = PushButton("PB", Rect(10, 10, 120, 60), tag=tag.tag_name)
        write_micro(source, [micro_screen(7, "Uses", (button,))], [tag])
        workspace = tmp_path / "ws"
        open_project(s, project)
        run(s, "pull", str(workspace))
        edit(workspace)
        run(s, "push", str(workspace))
        import_screens(s, source, ["007 - Uses"], [])
        after = rows(s)
        refused = run(s, "undo", str(workspace), code=1)
        assert refused["error"]["code"] == "tag_in_use", refused
        assert "PUSH BIT" in str(refused["error"])
        assert without_uses(rows(s)) == without_uses(after)

        files = (workspace / "tags.csv").read_bytes()
        edit_type(workspace, "PUSH BIT")
        refused = run(s, "push", str(workspace), code=1)
        assert "Tag 'PUSH BIT': its data type changes" in str(refused["error"]["details"])
        assert without_uses(rows(s)) == without_uses(after)
        (workspace / "tags.csv").write_bytes(files)
        edit_type(workspace, "PUSH INT")  # Nothing uses it.
        run(s, "push", str(workspace))
        types = {row["TagName"]: row["DataType"] for row in rows(s)["Tag"]}
        assert (types["PUSH BIT"], types["PUSH INT"]) == (0, 1)
        s.close()


CB_SETCURSEL, CB_SHOWDROPDOWN = 0x14E, 0x14F


@pytest.mark.parametrize(
    ("message", "value", "problem"),
    [
        (CB_SETCURSEL, 0, "A setting changed while Project Option was open."),
        (CB_SHOWDROPDOWN, 1, "C-more showed another window while Project Option was open."),
    ],
    ids=["setting", "list"],
)
def test_pycmore_does_not_press_ok_if_somebody_uses_project_option(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, message: int, value: int, problem: str
) -> None:
    """The test changes the interval of Auto Save, or opens its list, after pycmore read the settings."""
    out = tmp_path / "out"
    with ea1_pgm(out) as s:
        project = out / "option.mgp"
        write_project(project)
        open_project(s, project)
        system = live_system(s.desktop)
        assert isinstance(system, Win32System)
        read = system.controls
        reads: list[int] = []

        def controls(hwnd: int) -> list[Control]:
            found = read(hwnd)
            reads.append(hwnd)
            if len(reads) == 2:
                (minutes,) = (c for c in found if c.cls == "TComboBox")
                system._send(minutes.hwnd, message, value)  # noqa: SLF001
            return found

        monkeypatch.setattr(system, "controls", controls)

        def step() -> None:
            target = select_target(system, pid=s.pid)
            mark_changed(system, target, dialog=MICRO.save_dialog)

        with pytest.raises(StepError, match=problem):
            on_desktop(s.desktop, step)
        dialog = next(w for w in s.desktop.windows(s.pid) if w.title == "Project Option")
        s.click("option", dialog, "Cancel")
        s.settle("option", (), finished=lambda main: main.enabled)
        assert not close(s)
