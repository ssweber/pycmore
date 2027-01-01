"""Find a step that makes EA1-PGM ask to save after a direct write of one tag, and that changes no data.

uv run python spike/micro/save_question.py --out DIR CASE...

Each CASE opens the project again, writes the tag (unless the name starts with ``nowrite:``), does one
step, closes the project and logs whether EA1-PGM asked to save it, and which rows the step changed. A
CASE that starts with ``save:`` also saves the project as STEP.mgp before it closes it.
``look`` as a CASE dumps the windows of the dialogs that the steps use. The project is made by pycmore,
and every file lies in --out. DIR must not exist yet.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "devtools"), str(ROOT)]

import cmore_desktop as cd  # noqa: E402
import cmore_runner as cr  # noqa: E402
import micro_state  # noqa: E402

from pycmore.live._jet import JetDatabase, Param, Statement  # noqa: E402
from pycmore.screens import (  # noqa: E402
    PANEL_EA3_4IN,
    MicroAlarm,
    Panel,
    Screen,
    button,
    row,
    when,
    write_micro,
)
from pycmore.tags import Device, Tag, TagDataType, write_tags_csv  # noqa: E402

CLICK = Device("click")
TAGS = [
    Tag("RUN CMD", TagDataType.DISCRETE, "C1", CLICK),
    Tag("SPEED", TagDataType.SIGNED_INT_16, "DS1", CLICK),
    Tag("WORD", TagDataType.UNSIGNED_INT_16, "DH1", CLICK),
    Tag("INT BIT", TagDataType.DISCRETE),
]
TAG_DB, MESSAGE_DB = "Tag Name Database", "Message Database"
IMPORT_TITLES = {
    cd.MICRO_IMPORT_TAGS: "Import Tag name Database from Excel/CSV File",
    cd.MICRO_IMPORT_MESSAGES: "Import Message Database",
}


class ImportDesktop(cd.Win32Desktop):
    table_imports = True


class Probe:
    def __init__(self, s: cr.Session, out: Path, project: Path, log: list[dict[str, Any]]) -> None:
        self.s, self.d, self.out, self.project, self.log = s, s.desktop, out, project, log

    def note(self, **what: Any) -> None:
        self.log.append(what)
        print(json.dumps(what, ensure_ascii=False, default=str)[:2500], flush=True)

    @property
    def database(self) -> Path:
        temp = self.d.temp_folder
        assert temp is not None
        folder = next(p for p in temp.iterdir() if p.name.startswith(cd.MICRO.folder + " ("))
        return folder / "EA_.mdb"

    def tables(self) -> dict[str, list[str]]:
        """Return the rows of every table, without ``Tag.Ref``."""
        db = JetDatabase(self.database)
        names = sorted(db.table_names())
        results = db.query_many([f"SELECT * FROM [{n}]" for n in names])
        return {
            name: sorted(
                json.dumps(
                    {k: v for k, v in r.items() if name != "Tag" or k != "Ref"},
                    ensure_ascii=False,
                    sort_keys=True,
                )
                for r in t.dicts()
            )
            for name, t in zip(names, results, strict=True)
        }

    def write_tag(self) -> None:
        values: list[tuple[str, str, Any]] = [
            ("TagID", "SmallInt", 20),
            ("DeviceID", "UnsignedTinyInt", 2),
            ("TagName", "VarWChar", "DIRECT TAG"),
            ("Ref", "SmallInt", 0),
            ("DataType", "UnsignedTinyInt", 0),
            ("DataCount", "SmallInt", 1),
            ("Retentive", "Boolean", False),
            ("MemoryType", "VarWChar", "C"),
            ("Address", "VarWChar", "50"),
            ("Bit", "UnsignedTinyInt", 255),
            ("Flag", "UnsignedTinyInt", 255),
            ("ArrayStart", "SmallInt", 0),
            ("ArrayEnd", "SmallInt", 0),
        ]
        columns = ", ".join(f"[{name}]" for name, _, _ in values)
        marks = ", ".join("?" for _ in values)
        sql = f"INSERT INTO [Tag] ({columns}) VALUES ({marks})"
        JetDatabase(self.database).write([Statement(sql, [Param(k, v) for _, k, v in values])])

    # ------------------------------------------------------------ windows

    def others(self, *background: cd.Window) -> list[cd.Window]:
        known = {w.hwnd for w in background}
        return [
            w
            for w in self.s._windows()
            if not cr.is_main(w, cd.MICRO) and w.hwnd not in known and w.title
        ]

    def wait_for(self, *background: cd.Window) -> cd.Window:
        end = time.monotonic() + 15
        while time.monotonic() < end:
            for w in self.others(*background):
                if w.enabled and w.title != "Internet Explorer_Hidden":
                    return w
            time.sleep(0.25)
        raise self.s._fail(cr.StepTimeoutError, "No dialog came up.", "wait_for")

    def open_dialog(self, command: int) -> cd.Window:
        self.s.command(command)
        window = self.wait_for()
        time.sleep(0.5)
        return window

    def closed(self) -> None:
        """Wait until the main window is the only one and is enabled."""
        self.s.settle("closed", cr.STARTUP_PROMPTS, finished=lambda m: m.enabled)

    def press(self, window: cd.Window, text: str) -> None:
        self.s.click("press", window, text)

    def finish(self, window: cd.Window, text: str) -> None:
        self.press(window, text)
        self.s.wait_closed("finish", window, text)
        self.closed()

    def show(self, label: str, window: cd.Window) -> None:
        self.s.dump(label)
        buttons = [
            (c.cls, c.text, c.enabled)
            for c in self.d.controls(window.hwnd)
            if c.visible and c.cls.casefold().endswith(("button", "bitbtn", "btn", "checkbox"))
        ]
        self.note(dialog=window.title, cls=window.cls, buttons=buttons)

    def row_click(self, window: cd.Window, x: int, y: int) -> None:
        """Post a click at *x*, *y* of the picture of *window*, to select a row of a list."""
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32")
        user32.ChildWindowFromPointEx.restype = wintypes.HWND
        user32.ChildWindowFromPointEx.argtypes = [wintypes.HWND, wintypes.POINT, wintypes.UINT]

        def post() -> None:
            ctypes.WinDLL("user32").SetThreadDesktop(ctypes.c_void_p(self.d._desktop))
            point = wintypes.POINT(window.rect[0] + x, window.rect[1] + y)
            hwnd = window.hwnd
            while True:
                local = wintypes.POINT(point.x, point.y)
                user32.ScreenToClient(wintypes.HWND(hwnd), ctypes.byref(local))
                child = user32.ChildWindowFromPointEx(hwnd, local, 1)
                if not child or child == hwnd:
                    break
                hwnd = child
            owner = wintypes.DWORD()
            user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(owner))
            assert owner.value in self.d.launched() and user32.IsWindowEnabled(wintypes.HWND(hwnd))
            where = (local.y & 0xFFFF) << 16 | local.x & 0xFFFF
            user32.PostMessageW(wintypes.HWND(hwnd), 0x201, 1, where)
            user32.PostMessageW(wintypes.HWND(hwnd), 0x202, 0, where)

        import threading

        thread = threading.Thread(target=post)
        thread.start()
        thread.join()
        time.sleep(1)

    # ------------------------------------------------------------ steps

    def nothing(self) -> None:
        pass

    def cancel_file_dialog(self, command: int) -> None:
        self.s.command(command)
        dialog = self.wait_for()
        self.note(file_dialog=dialog.title, cls=dialog.cls)
        time.sleep(0.5)
        self.finish(dialog, "Cancel")

    def import_tags_cancel(self) -> None:
        self.cancel_file_dialog(cd.MICRO_IMPORT_TAGS)

    def import_messages_cancel(self) -> None:
        self.cancel_file_dialog(cd.MICRO_IMPORT_MESSAGES)

    def import_tags_options_cancel(self) -> None:
        """Choose a file, then close the dialog of the import options without an import."""
        self.s.command(cd.MICRO_IMPORT_TAGS)
        self.s.file_dialog("import", "Open", self.same_tag_csv())
        title = IMPORT_TITLES[cd.MICRO_IMPORT_TAGS]
        dialog = self.s.settle("import", (), target=lambda w: w.title == title and w.enabled)
        self.show("import_options", dialog)
        self.finish(dialog, "Cancel")

    def same_tag_csv(self) -> Path:
        path = self.out / "same.csv"
        write_tags_csv(path, [TAGS[0]])
        return path

    def import_same_tag(self) -> None:
        completed = cr.Prompt(
            "Import completed", cd.MICRO.open_title, "OK", exact=True, text="Import Completed."
        )
        self.s.command(cd.MICRO_IMPORT_TAGS)
        self.s.file_dialog("import", "Open", self.same_tag_csv())
        title = IMPORT_TITLES[cd.MICRO_IMPORT_TAGS]
        dialog = self.s.settle("import", (), target=lambda w: w.title == title and w.enabled)
        self.s.set_check("import", dialog, "My file contains a Header Row", True)
        self.s.set_check("import", dialog, "Overwrite Existing Tags", True)
        self.press(dialog, "Import")
        self.s.settle(
            "import",
            (cr.MICRO_EMBEDDED_TAGS, completed),
            background=lambda w: w.hwnd == dialog.hwnd or w.cls.startswith("TfrmStatus"),
            finished=lambda main: main.enabled,
        )

    def tag_db_ok(self) -> None:
        self.finish(self.open_dialog(cd.MICRO_TAG_NAME_DATABASE), "OK")

    def tag_db_cancel(self) -> None:
        self.finish(self.open_dialog(cd.MICRO_TAG_NAME_DATABASE), "Cancel")

    def tag_edit_close(self) -> None:
        """Open the first tag with Edit and close it without Apply, then OK."""
        outer = self.open_dialog(cd.MICRO_TAG_NAME_DATABASE)
        self.row_click(outer, 100, 210)
        self.press(outer, "Edit...")
        inner = self.wait_for(outer)
        self.press(inner, "Close")
        self.s.wait_closed("edit", inner, "Close")
        self.finish(outer, "OK")

    def message_db_close(self) -> None:
        self.finish(self.open_dialog(cd.MICRO_MESSAGE_DATABASE), "Close")

    def alarm_setup_ok(self) -> None:
        self.finish(self.open_dialog(cd.MICRO_ALARM_SETUP), "Ok")

    def again(self) -> None:
        """Do nothing, so that a second control run saves a file of its own."""

    def alarm_setup_cancel(self) -> None:
        self.finish(self.open_dialog(cd.MICRO_ALARM_SETUP), "Cancel")

    def project_option_cancel(self) -> None:
        self.finish(self.open_dialog(cd.MICRO_PROJECT_OPTION), "Cancel")

    def panel_manager_ok(self) -> None:
        self.finish(self.open_dialog(cd.MICRO_PANEL_MANAGER), "OK")

    def project_option_ok(self) -> None:
        window = self.open_dialog(cd.MICRO_PROJECT_OPTION)
        self.show("project_option", window)
        self.finish(window, "OK")

    def look(self) -> None:
        """Dump the dialogs that the steps use, and close each without a change."""
        self.s.open(self.project)
        for command in (
            cd.MICRO_TAG_NAME_DATABASE,
            cd.MICRO_MESSAGE_DATABASE,
            cd.MICRO_ALARM_SETUP,
        ):
            window = self.open_dialog(command)
            self.show(f"look_{command}", window)
            texts = [
                c.text
                for c in self.d.controls(window.hwnd)
                if c.visible and c.enabled and c.text in ("Cancel", "Close", "OK", "Ok")
            ]
            self.finish(window, next(t for t in ("Cancel", "Close", "OK", "Ok") if t in texts))

    # ------------------------------------------------------------ one case

    def case(self, name: str) -> None:
        write = not name.startswith("nowrite:")
        save = name.startswith("save:")
        step: Callable[[], None] = getattr(self, name.split(":")[-1])
        self.s.open(self.project)
        started = self.tables()
        if write:
            self.write_tag()
        before = self.tables()
        step()
        after = self.tables()
        changed = {
            table: [f"- {r}" for r in before[table] if r not in after[table]]
            + [f"+ {r}" for r in after[table] if r not in before[table]]
            for table in before
            if before[table] != after[table]
        }
        if save:
            self.s.save_as(self.out / f"{name.split(':')[-1]}.mgp")
        answered = len(self.s.answered)
        self.s.close()
        asked = any(a["prompt"] == "Save changes" for a in self.s.answered[answered:])
        self.note(
            case=name,
            asks=asked,
            tag_written=write and before["Tag"] != started["Tag"],
            rows_changed=changed,
        )
        if save:
            self.s.open(self.out / f"{name.split(':')[-1]}.mgp")
            reopened = self.tables()
            self.s.close()
            self.note(
                reopened=name,
                tables_that_differ=[t for t in after if after[t] != reopened.get(t)],
            )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--full", action="store_true", help="two messages and three alarms")
    parser.add_argument("cases", nargs="+")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True)
    project = out / "start.mgp"
    with Panel(PANEL_EA3_4IN, tags=TAGS) as hmi:
        with Screen(1, "Main"), row():
            button("Run", tag="RUN CMD")
    more: dict[str, Any] = {}
    if args.full:
        more["messages"] = {1: "Idle", 2: "Running"}
        more["alarms"] = [
            MicroAlarm("Tank full", when("WORD", ">=", 90), backlight="yellow", beep=True),
            MicroAlarm("Running", when("RUN CMD", "==", 1), backlight=("red", "normal")),
            MicroAlarm("", when("INT BIT", "==", 0), led="F2"),
        ]
    write_micro(project, hmi, click="ethernet", **more)
    log: list[dict[str, Any]] = []
    outside: dict[str, Any] = {}
    try:
        with (
            micro_state.guard(outside),
            cd.cmore_session(
                "micro-save probe", editor=cd.MICRO, desktop_factory=ImportDesktop
            ) as (desktop, pid),
        ):
            s = cr.Session(desktop, pid, out, cr.Settings(timeout=45), False, cd.MICRO)
            s.start()
            probe = Probe(s, out, project, log)
            for name in args.cases:
                if name == "look":
                    probe.look()
                    s.close()
                else:
                    probe.case(name)
    finally:
        print("outside:", json.dumps(outside, default=str)[:3000])
        (out / "result.json").write_text(
            json.dumps(cr.scrub_all({"log": log, "outside": outside}, out), indent=1, default=str),
            encoding="utf-8",
        )


if __name__ == "__main__":
    main()
