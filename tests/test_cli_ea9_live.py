"""Live tests of `pycmore push` and `undo` on a project that is open in the EA9 editor 6.80.

    PYCMORE_LIVE=1 uv run pytest tests/test_cli_ea9_live.py

The tests make their projects and open them on the runner's hidden desktop. They compare the rows of a
push with those of the editor's own import of the same records.
"""

from __future__ import annotations

import json
import shutil
import sys
import time
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.colors import Color
from pycmore.events import AlarmAction, Event, TagTrigger, format_events_xls
from pycmore.live._editors import EA9
from pycmore.live._workspace import format_events_json, format_messages_json
from pycmore.messages import Message, format_messages_xls
from pycmore.screens import PANEL_EA9_7IN, button, panel, row, screen, write_ea9
from pycmore.tags import Device, Tag, TagDataType, format_tags_csv
from tests import ea9_tables
from tests.message_candidates import build_range_messages
from tests.test_cli_live import cli, merge, on_desktop, press_ok_in_tag_name_database
from tests.test_cli_programs_live import opened
from tests.test_cli_used_tags_live import UNUSED, USED, types_and_refs, write_tags
from tests.test_cmore_runner import cd, cr
from tests.test_undo_push_live import close, open_project, read_tables, working_database

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import import_screens  # noqa: E402

pytestmark = pytest.mark.cmore

T = TagDataType
BLUE, WHITE, RED = (EA9.color(n) for n in (50, 15, 16))
CLICK = Device("click")
TAGS = [
    Tag("Push X1", T.DISCRETE, "X001", CLICK),
    Tag("Push Y1", T.DISCRETE, "Y1", CLICK),
    Tag("Push DF ü", T.FLOATING_PT_32, "DF20", CLICK, retentive=True),
    Tag("Push Text", T.ASCII_STRING, "TXT9", CLICK, data_count=40),
    Tag("Push Bit", T.DISCRETE),
    Tag("Push Word", T.SIGNED_INT_16),
    # An update: the project has Speed SP at DS7.
    Tag("Speed SP", T.SIGNED_INT_16, "DS70", CLICK),
]
NINE = tuple(f"Text {n} ü" for n in range(1, 10))
MESSAGES = [
    Message(1, ("Plain",), text_color=WHITE, back_color=BLUE),
    Message(7, NINE, text_color=RED, back_color=WHITE, sound=True, sound_repeat=3, text_size=14),
    Message(999, ("x" * 200,), text_color=WHITE, back_color=BLUE),
    # An update: the project has message 5.
    Message(5, ("Changed",), text_color=BLUE, back_color=WHITE, text_blink=True, text_size=18),
]
ALARM = AlarmAction(
    NINE, require_confirmation=True, save_to_sd=True, text_color=WHITE, back_color=RED
)
EVENTS = [
    # An update: the project has event 1.
    Event(1, "Changed event", TagTrigger("Speed SP", "S16", "Outside", -5, 50), (ALARM,)),
    Event(20, "Float in range", TagTrigger("Push DF ü", "F32", "Range", 0.5, 2.25), (ALARM,)),
    Event(
        999,
        "X1 off",
        TagTrigger("Push X1", "D", "OFF"),
        (AlarmAction(("Off",), text_color=BLUE, back_color=WHITE, show_banner=False),),
    ),
]
OVERWRITE = {
    "tags": cr.KINDS["tags"].overwrite,
    "messages": "Import Message that have the same Message #. (Message Overwrite)",
    "events-simple": cr.KINDS["events-simple"].overwrite,
}
Tables = dict[str, list[str]]


def palette_file(message: Message) -> Message:
    """Return *message* with the numbers of its colors, as a file of the EA9 editor has them."""

    def number(color: Color) -> Color:
        return Color.from_cmore(EA9.color_number(color))

    return replace(
        message, text_color=number(message.text_color), back_color=number(message.back_color)
    )


def write_files(folder: Path) -> dict[str, Path]:
    """Write the candidates as files that the EA9 editor imports."""
    folder.mkdir()
    events = []
    for event in EVENTS:
        (alarm,) = event.actions
        assert isinstance(alarm, AlarmAction)
        colors = palette_file(Message(1, text_color=alarm.text_color, back_color=alarm.back_color))
        alarm = replace(alarm, text_color=colors.text_color, back_color=colors.back_color)
        events.append(replace(event, actions=(alarm,)))
    messages = [palette_file(message) for message in MESSAGES]
    contents = {
        "tags": ("tags.csv", format_tags_csv(TAGS).encode("cp1252")),
        "messages": ("messages.xls", format_messages_xls(messages, check_limits=False)),
        "events-simple": ("events.xls", format_events_xls(events, check_limits=False)),
    }
    for name, data in contents.values():
        (folder / name).write_bytes(data)
    return {kind: folder / name for kind, (name, _) in contents.items()}


def import_table(s: cr.Session, kind: str, path: Path) -> str:
    """Import *path* in the EA9 editor with Overwrite on.

    Return the text of the box or of the log at the end. The log has no button Export, as that of C-more 9.03
    has.
    """
    spec, step = cr.KINDS[kind], f"import_{kind}"
    assert spec.open_command is not None
    s.command(spec.open_command)
    database = s.settle(step, (), target=lambda w: w.title == spec.database and w.enabled)
    s.click(step, database, "Import")
    same = cr._one_of(database)  # noqa: SLF001
    s.file_dialog(step, "Open", path, background=same)
    dialog = s.settle(step, (), target=lambda w: w.title == spec.import_dialog, background=same)
    for choice in spec.choices:
        s.choose(step, dialog, choice)
    for option, want in (*spec.options, (OVERWRITE[kind], True)):
        assert option is not None
        s.set_check(step, dialog, option, want)
    s.click(step, dialog, "Import")

    def is_end(window: cd.Window) -> bool:
        return cr._is_box(window, cr.EA9_BOX_TITLE) or window.title.endswith("Log View")  # noqa: SLF001

    end = s.settle(
        step,
        (),
        target=lambda w: is_end(w) and w.enabled,
        background=lambda w: w.hwnd in (database.hwnd, dialog.hwnd),
    )
    texts = [c.text for c in s.desktop.controls(end.hwnd) if c.visible and c.text not in ("", "OK")]
    s.click(step, end, "OK")
    s.wait_closed(step, end, "OK")
    time.sleep(1)
    if any(w.hwnd == dialog.hwnd for w in s._windows()):  # noqa: SLF001
        s.click(step, dialog, "Cancel")
        s.wait_closed(step, dialog, "Cancel")
    s.click(step, database, "OK")
    s.wait_closed(step, database, "OK")
    s.settle(step, (), finished=lambda main: main.enabled)
    return "\n".join(texts)


def rows(s: cr.Session) -> Tables:
    return read_tables(working_database(s.desktop, s.pid))


def without_uses(tables: Tables) -> Tables:
    """Return *tables* without `Tag.Ref`."""
    tags = [{k: v for k, v in json.loads(tag).items() if k != "Ref"} for tag in tables["Tag"]]
    return tables | {"Tag": [json.dumps(tag) for tag in tags]}


def run(s: cr.Session, *argv: str, code: int = 0) -> dict[str, Any]:
    found, result = cli(s.desktop, *argv, "--pid", str(s.pid))
    assert found == code, result
    return result


def test_push_writes_the_rows_of_the_import_and_undo_takes_them_out(tmp_path: Path) -> None:
    out, workspace = tmp_path / "out", tmp_path / "workspace"
    pushed, imported = tmp_path / "pushed.eap9", tmp_path / "imported.eap9"
    ea9_tables.write_project(pushed)
    shutil.copyfile(pushed, imported)
    files = write_files(tmp_path / "files")
    with opened(cd.EA9, pushed, out) as s:
        before = rows(s)
        run(s, "pull", str(workspace))
        write_tags(workspace, *TAGS)
        merge(workspace / "messages.json", format_messages_json(MESSAGES), "messages")
        merge(workspace / "events.json", format_events_json(EVENTS), "events")
        result = run(s, "push", str(workspace))
        assert result["save"]["auto_save_backup"] == "pushed.bak9"
        by_push = rows(s)
        assert run(s, "diff", str(workspace))["changes"] == []
        s.save_as(out / "pushed.eap9")
        s.close()

        open_project(s, imported)
        assert rows(s) == before
        for kind, path in files.items():
            assert "Import Completed." in import_table(s, kind, path)
        # The push closes the Tag Name Database with OK, which sets Tag.Ref. Do the same here.
        on_desktop(s.desktop, lambda: press_ok_in_tag_name_database(s.desktop, s.pid))
        assert rows(s) == by_push
        s.close()

        open_project(s, out / "pushed.eap9")
        assert rows(s) == by_push
        run(s, "undo", str(workspace))
        assert without_uses(rows(s)) == without_uses(before)
        assert close(s)  # The editor asked to save.
        open_project(s, out / "pushed.eap9")  # `opened` closes a project at the end.


def test_a_tag_that_an_imported_screen_uses_keeps_its_type(tmp_path: Path) -> None:
    project, source, workspace = (tmp_path / n for n in ("used.eap9", "source.eap9", "workspace"))
    ea9_tables.write_project(project)
    with panel(PANEL_EA9_7IN, tags=[USED]) as hmi, screen(101, "Uses"), row():
        button("Bit", tag=USED.tag_name)
    write_ea9(source, hmi)
    with opened(cd.EA9, project, tmp_path / "out") as s:
        run(s, "pull", str(workspace))
        write_tags(workspace, USED, UNUSED)
        run(s, "push", str(workspace))
        import_screens.import_screens(s, source, True)
        # The button uses the tag, and the editor has not counted it.
        assert types_and_refs(s) == {"Used Bit": (0, 0), "Unused Bit": (0, 0)}
        result = run(s, "undo", str(workspace), code=1)
        assert result["error"]["code"] == "tag_in_use"

        write_tags(workspace, replace(USED, data_type=T.SIGNED_INT_16))
        on_file = rows(s)
        result = run(s, "push", str(workspace), code=1)
        assert "Tag 'Used Bit': its data type changes" in result["error"]["details"][0]
        assert rows(s) == on_file

        write_tags(workspace, USED, replace(UNUSED, data_type=T.SIGNED_INT_16))
        run(s, "push", str(workspace))
        assert types_and_refs(s) == {"Used Bit": (0, 1), "Unused Bit": (1, 0)}


def test_the_editor_has_the_message_limits_of_c_more_9_03(tmp_path: Path) -> None:
    project, source = tmp_path / "limits.eap9", tmp_path / "limits.xls"
    ea9_tables.write_project(project)
    accepted, refused = build_range_messages()
    messages = [palette_file(replace(m, back_color=BLUE)) for m in (*accepted, *refused)]
    source.write_bytes(format_messages_xls(messages, check_limits=False))
    with opened(cd.EA9, project, tmp_path / "out") as s:
        log = import_table(s, "messages", source)
        held = [json.loads(message) for message in rows(s)["Message"]]
    values = sorted((m["MsgID"], m["TextSize"], m["SoundRepeat"]) for m in held if m["MsgID"] != 5)
    assert values == [(m.number, m.text_size, m.sound_repeat) for m in accepted]
    for message in refused:
        assert f"Message with MsgID {message.number} -- Unable to add" in log
