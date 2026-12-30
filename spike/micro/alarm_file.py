"""Ask EA1-PGM 4.51 about an `.mgp` file whose alarms pycmore replaced, and about the file of an open project.

uv run --with psutil python spike/micro/alarm_file.py STEP --out DIR

STEP is one of these:

- `replace`: EA1-PGM saves a project that pycmore wrote. pycmore replaces the alarms of that file, and EA1-PGM opens
  each result, shows its alarms and saves it. The run compares it with a save without a replacement.
- `limits`: the same for long texts and for an empty row between two alarms.
- `delete`: whether EA1-PGM lets the user delete a tag that only a new alarm uses.
- `open`: what tells the path of the open project, and what tells that it has changes that are not saved.
- `change`: pycmore replaces the alarms in the file of an open project, and then EA1-PGM saves.

All files lie in DIR, which must not exist yet. The script prints offsets and lengths of what differs, and no bytes.
"""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import struct
import sys
import time
from collections import Counter
from collections.abc import Callable, Iterable
from ctypes import wintypes
from dataclasses import replace
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "devtools"), str(ROOT)]

import cmore_desktop as cd  # noqa: E402
import cmore_runner as cr  # noqa: E402
import micro_alarms  # noqa: E402
import micro_delete_screens  # noqa: E402
import micro_folder  # noqa: E402
import micro_state  # noqa: E402
import psutil  # noqa: E402

from pycmore.ea9 import _micro_alarms  # noqa: E402
from pycmore.ea9._alarm_file import read_alarm_file  # noqa: E402
from pycmore.ea9._container import MICRO, format_container, parse_container  # noqa: E402
from pycmore.ea9._micro_alarms import _HEAD  # noqa: E402
from pycmore.ea9._records import parse_project  # noqa: E402
from pycmore.ea9._source import tag_database  # noqa: E402
from pycmore.ea9.micro import _DATABASE, read_micro  # noqa: E402
from pycmore.live._jet import JetDatabase  # noqa: E402
from pycmore.screens import MicroAlarm, MicroMessage, when, write_micro  # noqa: E402
from tests import micro_fields as fields  # noqa: E402
from tests.micro_candidates import differences  # noqa: E402

ALARMS = fields.ALARMS["alarms"]
SECOND_TAG = (100, 174)  # A point in the second row of the Tag Name Database, from the corner of the window.
SAMPLE = micro_folder.SAMPLES / "Example1.mgp"
WM_USER = 0x400
TB_ISBUTTONENABLED, TB_COMMANDTOINDEX = WM_USER + 9, WM_USER + 25


def _with_new_alarms(path: Path, alarms: Any) -> bytes:
    """Return the bytes of the file at *path* with *alarms* instead of its own."""
    return read_alarm_file(path).with_alarms(alarms)[0]


class FileDesktop(micro_alarms.AlarmDesktop):
    @cd._on_desktop_thread
    def save_buttons(self, main: int) -> dict[str, Any]:
        """Return what the menu and each toolbar say about Save Project. It sends no command."""
        user32 = self._api.user32
        user32.GetMenu.restype = wintypes.HMENU
        user32.GetMenu.argtypes = [wintypes.HWND]
        user32.GetMenuState.argtypes = [wintypes.HMENU, wintypes.UINT, wintypes.UINT]
        found: dict[str, Any] = {"menu": user32.GetMenuState(user32.GetMenu(main), cd.SAVE_PROJECT, 0)}
        bars: list[tuple[int, str]] = []

        def each(hwnd: int, _: int) -> bool:
            name = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, name, 256)
            if "toolbar" in name.value.casefold():
                bars.append((hwnd, name.value))
            return True

        user32.EnumChildWindows(main, self._api.WNDENUMPROC(each), 0)
        found["toolbars"] = [
            {
                "class": name,
                "index": self._send(hwnd, TB_COMMANDTOINDEX, cd.SAVE_PROJECT),
                "enabled": self._send(hwnd, TB_ISBUTTONENABLED, cd.SAVE_PROJECT),
            }
            for hwnd, name in bars
        ]
        return found


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:12]


def offsets(first: bytes, second: bytes) -> list[int]:
    return [n for n, (a, b) in enumerate(zip(first, second, strict=False)) if a != b]


def parts(data: bytes) -> dict[str, bytes]:
    """Return the sections and the screens by number. EA1-PGM changes the order of the screens."""
    file = parse_container(data, MICRO)
    found = {f"section {n}": part or b"" for n, part in enumerate(file.sections)}
    numbers = [screen.number for screen in parse_project(data, MICRO).screens]
    return found | {f"screen {n}": part for n, part in zip(numbers, file.screens, strict=True)}


def rows(data: bytes) -> dict[str, list[str]]:
    """Return the rows of each table, and the uses of each tag apart from them."""
    with tag_database(parse_container(data, MICRO).sections[_DATABASE]) as database:
        names = sorted(database.table_names())
        tables = database.query_many([f"SELECT * FROM [{name}]" for name in names])
    return {
        name: sorted(
            json.dumps({k: v for k, v in row.items() if (name, k) != ("Tag", "Ref")}, default=str)
            for row in table.dicts()
        )
        for name, table in zip(names, tables, strict=True)
    }


def uses(data: bytes) -> dict[str, int]:
    with tag_database(parse_container(data, MICRO).sections[_DATABASE]) as database:
        table = database.query("SELECT [TagName], [Ref], [TagID] FROM [Tag] ORDER BY [TagID]")
    return {
        row["TagName"]: row["Ref"]
        for row in table.dicts()
        if row["TagID"] < 30001 and not row["TagName"].startswith("FILL")
    }


def compared(first: bytes, second: bytes) -> dict[str, Any]:
    one, two = parts(first), parts(second)
    found: dict[str, Any] = {
        name: f"{len(one[name])} -> {len(two[name])} bytes, differ at {offsets(one[name], two[name])[:20]}"
        for name in one
        if name in two and one[name] != two[name] and name != f"section {_DATABASE}"
    }
    if one.keys() != two.keys():
        found["parts"] = [sorted(one), sorted(two)]
    found["read differently"] = differences(first, second)
    old, new = rows(first), rows(second)
    found["tables that differ"] = [name for name in old if old[name] != new.get(name)]
    return found


class Run:
    def __init__(self, s: cr.Session, out: Path, log: list[dict[str, Any]]) -> None:
        self.s, self.out, self.log = s, out, log

    def note(self, **what: Any) -> None:
        self.log.append(what)
        print(json.dumps(what, ensure_ascii=False, default=str)[:4000], flush=True)

    @property
    def database(self) -> Path:
        """The `EA_.mdb` of the open project."""
        temp = self.s.desktop.temp_folder
        assert temp is not None
        return next(p for p in temp.iterdir() if p.name.startswith(f"{cd.MICRO.folder} (")) / "EA_.mdb"

    def others(self) -> list[cd.Window]:
        return [w for w in self.s._windows() if not cr.is_main(w, cd.MICRO) and w.title]

    def wait_for(self) -> cd.Window:
        """Return the dialog that comes up."""
        return self.s.settle("dialog", (), target=lambda w: w in self.others() and w.enabled)

    def open_dialog(self, command: int) -> cd.Window:
        self.s.command(command)
        window = self.wait_for()
        time.sleep(0.5)
        return window

    def finish(self, window: cd.Window, button: str) -> None:
        self.s.click("finish", window, button)
        self.s.wait_closed("finish", window, button)
        self.s.settle("finish", (), finished=lambda main: main.enabled)

    def dialog(self, command: int, button: str, label: str | None = None) -> None:
        window = self.open_dialog(command)
        if label:
            self.s.dump(label)
        self.finish(window, button)

    def write_base(self) -> Path:
        """Let EA1-PGM save a project with screens, tags, messages and three alarms."""
        screens, tags = fields.PROJECTS["controls"]
        tags = {tag.tag_name: tag for tag in [*tags, *fields.ALARM_TAGS]}
        messages = [MicroMessage(1, "Idle"), MicroMessage(7, "Tank is full", beep=True)]
        written = self.out / "written.mgp"
        write_micro(written, screens, tags, messages=messages, alarms=ALARMS[:3])
        return self.saved(written, "base")

    def saved(self, project: Path, name: str, before: Callable[[], None] = lambda: None) -> Path:
        micro_folder.check_folder(project.read_bytes(), self.out)
        self.s.open(project)
        before()
        target = self.out / f"{name}.mgp"
        self.s.save_as(target)
        self.s.close()
        return target


# ---------------------------------------------------------------- replace


def expected_uses(base: bytes, old: Iterable[MicroAlarm], new: Iterable[MicroAlarm]) -> dict[str, int]:
    """Return the uses of the tags after *new* alarms took the place of *old*, which the counts of *base* include."""
    count = Counter(uses(base))
    count.subtract(Counter(str(alarm.condition.tag) for alarm in old))
    count.update(Counter(str(alarm.condition.tag) for alarm in new))
    return dict(count)


def step_replace(run: Run) -> None:
    base = run.write_base()
    control = run.saved(base, "control").read_bytes()
    data = base.read_bytes()
    run.note(two_saves_differ=compared(data, control), uses_in_base=uses(data))
    old = read_micro(base).alarms
    cases = {
        "same count, one text longer": (replace(old[0], text="Pump 1 in the cellar has a fault"), *old[1:]),
        "sixteen": ALARMS,
        "one": old[1:2],
        "none": (),
    }
    for number, (case, alarms) in enumerate(cases.items()):
        project = run.out / f"case{number}.mgp"
        project.write_bytes(_with_new_alarms(base, alarms))
        label = f"case{number}_alarms"
        saved = run.saved(
            project, f"case{number}_saved", lambda label=label: run.dialog(cd.MICRO_ALARM_SETUP, "Cancel", label)
        ).read_bytes()
        read = read_micro(run.out / f"case{number}_saved.mgp")
        run.note(
            case=case,
            same_alarms=read.alarms == tuple(alarms),
            losses=len(read.losses),
            against_control=compared(control, saved),
            uses_changed=uses(saved) != uses(control),
        )
        if case in ("sixteen", "none"):
            counted = run.saved(
                project, f"case{number}_counted", lambda: run.dialog(cd.MICRO_TAG_NAME_DATABASE, "OK", f"case{number}_tags")
            ).read_bytes()
            run.note(
                case=f"{case}, after OK in the Tag Name Database",
                uses_right=uses(counted) == expected_uses(data, old, alarms),
                uses=uses(counted),
                others_changed={
                    name: (count, uses(counted)[name])
                    for name, count in uses(data).items()
                    if name not in {str(a.condition.tag) for a in ALARMS} and count != uses(counted)[name]
                },
            )
    no_tag(run, base)
    system_tags(run, base)
    old_version(run)


def no_tag(run: Run, base: Path) -> None:
    """Ask what EA1-PGM does with an alarm whose TagID no tag has."""
    file = parse_container(base.read_bytes(), MICRO)
    section = file.sections[1] or b""
    _, _, at = min(
        (section.find(alarm.text.encode()), alarm.text, section.find(alarm.text.encode()) - _HEAD.size)
        for alarm in read_micro(base).alarms
        if alarm.text
    )
    changed = section[:at] + struct.pack("<H", 4321) + section[at + 2 :]
    sections = (file.sections[0], changed, *file.sections[2:])
    project = run.out / "no_tag.mgp"
    project.write_bytes(format_container(replace(file, sections=sections), MICRO))
    try:
        saved = run.saved(
            project, "no_tag_saved", lambda: run.dialog(cd.MICRO_ALARM_SETUP, "Cancel", "no_tag_alarms")
        )
        read = read_micro(saved)
        run.note(case="no tag", read=[a.text for a in read.alarms], losses=[str(loss) for loss in read.losses])
        ok = run.saved(
            project, "no_tag_ok", lambda: run.dialog(cd.MICRO_ALARM_SETUP, "Ok", "no_tag_before_ok")
        )
        read = read_micro(ok)
        run.note(case="no tag, Ok", read=[a.text for a in read.alarms], losses=[str(loss) for loss in read.losses])
    except cr.RunnerError as error:
        run.note(case="no tag", error=str(error))
        raise


def system_tags(run: Run, base: Path) -> None:
    """Ask which tags the dialog of an alarm offers."""
    run.s.open(base)
    run.s.command(cd.MICRO_ALARM_SETUP)
    listed = run.s.settle("alarms", (), target=lambda w: w.title == micro_alarms.TITLE and w.enabled)
    assert isinstance(run.s.desktop, FileDesktop)
    for column in (micro_alarms.TAG_COLUMN, micro_alarms.BROWSE):
        run.s.desktop.click_cell(listed, (column, micro_alarms.FIRST_ROW))
        time.sleep(1)
    window = run.s.settle(
        "alarm",
        (),
        background=lambda w: w.hwnd == listed.hwnd,
        target=lambda w: w.title == micro_alarms.TITLE and w.enabled and w.hwnd != listed.hwnd,
    )
    box = micro_alarms._Dialog(run.s, window)._at(micro_alarms.TAG)
    items, _ = run.s.desktop.combo_box(box.hwnd) or ([], -1)
    run.s.dump("alarm_dialog")
    known = uses(base.read_bytes())
    run.note(offered=len(items), of_the_user=[i for i in items if i in known], others=[i for i in items if i not in known])
    run.s.click("alarm", window, "Cancel")
    run.s.wait_closed("alarm", window, "Cancel")
    run.finish(listed, "Cancel")
    run.s.close()


def old_version(run: Run) -> None:
    """Replace the alarm of an installed sample that version 4.40 saved."""
    sample = run.out / "sample.mgp"
    micro_folder.copy_project(SAMPLE, sample, run.out)
    old = read_micro(sample).alarms
    alarms = (replace(old[0], text="Changed by pycmore"), MicroAlarm("Second", when("ALARMWORD", ">", 5), "red"))
    project = run.out / "sample_changed.mgp"
    project.write_bytes(_with_new_alarms(sample, alarms))
    control = run.saved(sample, "sample_control").read_bytes()
    saved = run.saved(project, "sample_saved").read_bytes()
    run.note(
        case="version 4.40",
        same_alarms=read_micro(run.out / "sample_saved.mgp").alarms == alarms,
        against_control=compared(control, saved),
    )


# ---------------------------------------------------------------- limits


def step_limits(run: Run) -> None:
    _micro_alarms.MAX_TEXT = 255  # Because of what this step shows, pycmore refuses more than 128.
    base = run.write_base()
    old = read_micro(base).alarms
    text = "The pump in the cellar has a fault. " * 8
    for length in (53, 54, 127, 128, 129, 130, 200, 255):
        project = run.out / f"text{length}.mgp"
        # The next alarm shows whether EA1-PGM still reads the records after the long text.
        project.write_bytes(_with_new_alarms(base, (replace(old[0], text=text[:length]), *old[1:])))
        saved = read_micro(run.saved(project, f"text{length}_saved")).alarms
        kept = saved[0].text
        run.note(
            length=length,
            kept=len(kept),
            same=kept == text[:length],
            start_of_the_text=text.startswith(kept),
            codes_after=[ord(c) for c in kept[len(os.path.commonprefix([kept, text])) :]],
            others_same=saved[1:] == old[1:],
        )
    gap(run, base)


def step_delete(run: Run) -> None:
    delete(run, run.write_base())


def gap(run: Run, base: Path) -> None:
    """Move the second alarm to row 5."""
    file = parse_container(base.read_bytes(), MICRO)
    section = file.sections[1] or b""
    at = section.find(ALARMS[1].text.encode()) + len(ALARMS[1].text)  # The third record starts here.
    changed = section[:at] + bytes(2 * _HEAD.size) + section[at : -2 * _HEAD.size]
    project = run.out / "gap.mgp"
    project.write_bytes(
        format_container(replace(file, sections=(file.sections[0], changed, *file.sections[2:])), MICRO)
    )
    saved = run.saved(project, "gap_saved", lambda: run.dialog(cd.MICRO_ALARM_SETUP, "Cancel", "gap_alarms"))
    kept = parse_container(saved.read_bytes(), MICRO).sections[1] or b""
    run.note(case="empty rows", kept=kept[60:] == changed[60:], alarms=len(read_micro(saved).alarms))
    ok = run.saved(project, "gap_ok", lambda: run.dialog(cd.MICRO_ALARM_SETUP, "Ok"))
    kept = parse_container(ok.read_bytes(), MICRO).sections[1] or b""
    run.note(case="empty rows, Ok", kept=kept[60:] == changed[60:], alarms=len(read_micro(ok).alarms))


def delete(run: Run, base: Path) -> None:
    """Press Delete for a tag that only new alarms use, with a count of 0 in the file, and with the right one."""
    project = run.out / "used.mgp"
    project.write_bytes(_with_new_alarms(base, ALARMS))
    counted = run.saved(project, "used_counted", lambda: run.dialog(cd.MICRO_TAG_NAME_DATABASE, "OK"))
    for path in (project, counted):
        run.s.open(path)
        window = run.open_dialog(cd.MICRO_TAG_NAME_DATABASE)
        assert isinstance(run.s.desktop, FileDesktop)
        run.s.desktop.click_cell(window, SECOND_TAG)  # The list shows BCD WORD there.
        time.sleep(1)
        run.s.dump(f"delete_{path.stem}")
        run.s.click("delete", window, "Delete")
        time.sleep(2)
        said = [w for w in run.others() if w.hwnd != window.hwnd]
        run.note(
            case=f"delete BCD WORD, count {uses(path.read_bytes())['BCD WORD']}",
            said=[(w.title, run.s._texts(w.hwnd)()) for w in said],
        )
        run.s.click("delete", said[0], "&Yes")
        run.s.wait_closed("delete", said[0], "&Yes")
        time.sleep(2)
        said = [w for w in run.others() if w.hwnd != window.hwnd]
        run.s.dump(f"deleted_{path.stem}")
        run.note(after_yes=[(w.title, run.s._texts(w.hwnd)()) for w in said])
        for dialog in said:
            run.s.click("delete", dialog, "OK")
            run.s.wait_closed("delete", dialog, "OK")
        run.finish(window, "OK")
        run.dialog(cd.MICRO_ALARM_SETUP, "Cancel", f"alarms_{path.stem}")
        saved = run.out / f"{path.stem}_deleted.mgp"
        run.s.save_as(saved)
        run.s.close()
        read = read_micro(saved)
        run.note(
            tag_is_there="BCD WORD" in read.tags,
            alarms=len(read.alarms),
            losses=[str(loss) for loss in read.losses if loss.kind == "Alarm"],
        )


# ---------------------------------------------------------------- open


def free(path: Path) -> bool:
    """Return whether no program has *path* open. It opens the file alone for a moment."""
    import _winapi

    try:
        _winapi.CloseHandle(_winapi.CreateFile(str(path), 0x80000000, 0, 0, 3, 0, 0))
    except OSError:
        return False
    return True


def where(run: Run, project: Path, label: str) -> None:
    """Note each place that has the path of *project*, and what the window says about changes."""
    process = psutil.Process(run.s.pid)
    folder = run.database.parent
    full = str(project)
    forms = {
        "cp1252": full.encode("cp1252"),
        "utf-16": full.encode("utf-16-le"),
        "folder cp1252": str(project.parent).encode("cp1252"),
    }
    assert run.s.main is not None and isinstance(run.s.desktop, FileDesktop)
    main = next(w for w in run.s._windows() if cr.is_main(w, cd.MICRO))
    values = micro_state._registry(micro_state.REGISTRY_KEY)
    texts = [c.text for c in run.s.desktop.controls(main.hwnd) if c.text]
    working = {}
    for file in sorted(folder.rglob("*")):
        if file.is_file():
            info = file.stat()
            data = file.read_bytes()
            working[str(file.relative_to(folder))] = [
                len(data),
                f"{time.time() - info.st_mtime:.0f} s old",
                *(n for n, form in forms.items() if form in data),
            ]
    stored = parse_container(project.read_bytes(), MICRO).sections[_DATABASE] or b""
    run.note(
        at=label,
        title=main.title,
        command_line_has_it=any(project.name in word for word in process.cmdline()),
        current_folder_is_it=os.path.normcase(process.cwd().rstrip("\\")) == os.path.normcase(str(project.parent)),
        files_open=[Path(f.path).name for f in process.open_files() if str(run.out) in f.path],
        file_is_free=free(project),
        registry_values_with_the_path=[f"{k}\\{n}" for (k, n), v in values.items() if project.name in v],
        registry_values_with_the_folder=[
            f"{k}\\{n}" for (k, n), v in values.items() if project.parent.name in v
        ],
        texts_with_the_path=[t for t in texts if project.parent.name in t],
        texts_with_the_name=[t for t in texts if project.name in t],
        working_folder=working,
        database_is_that_of_the_file=stored[48:] == run.database.read_bytes(),
        tables_are_those_of_the_file=same_tables(run, project),
        screens_are_those_of_the_file=sorted(
            p.read_bytes() in parse_container(project.read_bytes(), MICRO).screens for p in folder.glob("Scr*.tmp")
        ),
        save_button=[b["enabled"] for b in run.s.desktop.save_buttons(main.hwnd)["toolbars"] if b["index"] < 1000],
    )


def same_tables(run: Run, project: Path) -> bool:
    """Return whether the database of the open project has the rows of the file *project*."""
    database = JetDatabase(run.database)
    names = sorted(database.table_names())
    tables = database.query_many([f"SELECT * FROM [{name}]" for name in names])
    now = {
        name: sorted(
            json.dumps({k: v for k, v in row.items() if (name, k) != ("Tag", "Ref")}, default=str)
            for row in table.dicts()
        )
        for name, table in zip(names, tables, strict=True)
    }
    return now == rows(project.read_bytes())


def step_open(run: Run) -> None:
    base = run.write_base()
    folder = run.out / "somewhere"
    folder.mkdir()
    project = folder / "line 3.mgp"
    project.write_bytes(base.read_bytes())
    run.s.open(project)
    where(run, project, "after the open")
    run.dialog(cd.MICRO_ALARM_SETUP, "Cancel")
    where(run, project, "after Cancel in the alarms")
    run.dialog(cd.MICRO_ALARM_SETUP, "Ok")
    time.sleep(2)
    where(run, project, "after Ok in the alarms")
    exports = run.out / "exports"
    exports.mkdir()
    here, run.s.out = run.s.out, exports
    cr.export_kind(run.s, "messages", cr.MICRO_KINDS["messages"], "messages")
    run.s.out = here
    where(run, project, "after an export into another folder")
    run.note(registry=sorted({f"{k}\\{n}" for k, n in micro_state._registry(micro_state.REGISTRY_KEY)}))
    second = folder / "line 4.mgp"
    run.s.save_as(second)
    time.sleep(2)
    where(run, second, "after Save Project As")
    before = len(run.s.answered)
    run.s.close()
    run.note(asked_to_save=[a["prompt"] for a in run.s.answered[before:]])


# ---------------------------------------------------------------- change


def step_change(run: Run) -> None:
    base = run.write_base()
    old = read_micro(base).alarms
    new = (replace(old[0], text="From outside"), *old[1:])
    whose = {old: "the alarms of the open project", new: "the alarms from outside", (): "no alarm"}

    def tell(path: Path) -> str:
        return f"{digest(path.read_bytes())} has {whose.get(read_micro(path).alarms, 'other alarms')}"

    def swap(path: Path) -> None:
        data = _with_new_alarms(path, new)
        partial = path.with_name("partial.tmp")
        partial.write_bytes(data)
        os.replace(partial, path)

    # The project has no change, and the user closes it.
    quiet = run.out / "quiet.mgp"
    quiet.write_bytes(base.read_bytes())
    run.s.open(quiet)
    swap(quiet)
    time.sleep(3)
    before = len(run.s.answered)
    run.s.close()
    run.note(case="no change in EA1-PGM, close", asked=len(run.s.answered) - before, file=tell(quiet))

    # Save Project As over the changed file.
    over = run.out / "over.mgp"
    over.write_bytes(base.read_bytes())
    run.s.open(over)
    swap(over)
    run.s.command(cd.SAVE_PROJECT_AS)
    dialog = run.s.settle("save_over", (), target=lambda w: w.title == "Save As" and w.enabled)
    controls = [c for c in run.s.desktop.controls(dialog.hwnd) if c.visible]
    name = next(c for c in controls if c.cls == "Edit" and c.id in (1148, 1001, 1152))
    run.s.desktop.set_text(name.hwnd, str(over))
    # The dialog stays up behind the question whether to replace the file.
    run.s.click("save_over", dialog, "&Save")
    question = run.s.settle(
        "save_over",
        (),
        target=lambda w: w.title == "Confirm Save As",
        background=lambda w: w.hwnd == dialog.hwnd,
    )
    run.s.dump("save_over")
    run.s.click("save_over", question, "&Yes")
    run.s.wait_closed("save_over", dialog, "&Yes")
    more = []
    end = time.monotonic() + 8
    while time.monotonic() < end:
        more += [(w.title, run.s._texts(w.hwnd)()) for w in run.others()]
        time.sleep(0.5)
    run.note(windows_after_yes=more[:3])
    run.note(case="Save Project As over the changed file", file=tell(over))
    run.s.close()

    # Auto Save is the only save under the same name that the runner may cause.
    backup = run.out / "backup"
    backup.mkdir()
    run.s.open(base)
    window = run.open_dialog(cd.MICRO_PROJECT_OPTION)
    shown = [c for c in run.s.desktop.controls(window.hwnd) if c.visible]
    box = next(c for c in shown if cd.is_class(c.cls, "tcombobox"))
    folder = next(c for c in shown if cd.is_class(c.cls, "tedit"))
    minutes = (run.s.desktop.combo_box(box.hwnd) or ([], -1))[0]
    shortest = min(range(len(minutes)), key=lambda n: int(minutes[n]))
    assert run.s.desktop._select(box.hwnd, shortest, cd.CBN_SELCHANGE)
    run.s.desktop.set_text(folder.hwnd, str(backup) + "\\")
    run.finish(window, "OK")
    auto = run.out / "auto.mgp"
    run.s.save_as(auto)
    run.s.close()
    run.s.open(auto)
    swap(auto)
    changed = auto.read_bytes()
    run.note(case="before Auto Save", file=tell(auto))
    run.dialog(cd.MICRO_PROJECT_OPTION, "OK")
    begin = time.monotonic()
    while time.monotonic() < begin + int(minutes[shortest]) * 60 + 45 and auto.read_bytes() == changed:
        time.sleep(5)
        if others := [w.title for w in run.others()]:
            run.note(windows=others)
    time.sleep(5)
    run.note(
        case="after Auto Save",
        seconds=round(time.monotonic() - begin),
        file=tell(auto),
        written=auto.read_bytes() != changed,
        backup={p.name: "the file from outside" if p.read_bytes() == changed else digest(p.read_bytes()) for p in backup.iterdir()},
    )
    before = len(run.s.answered)
    run.s.close()
    run.note(asked=len(run.s.answered) - before)


STEPS = {"replace": step_replace, "limits": step_limits, "delete": step_delete, "open": step_open, "change": step_change}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=STEPS)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True)
    owner = f"alarms of a Micro file, {args.step}"
    log: list[dict[str, Any]] = []
    result: dict[str, Any] = {"git": cr.git_state()}
    try:
        with (
            cd.CmoreLock(cd.default_lock_path(), owner, micro=True) as lock,
            micro_state.guard(result),
            cd.cmore_session(owner, editor=cd.MICRO, held=lock, desktop_factory=FileDesktop) as (desktop, pid),
        ):
            session = cr.Session(desktop, pid, out, cr.Settings(), False, cd.MICRO)
            session.start()
            STEPS[args.step](Run(session, out, log))
    finally:
        result["log"] = log
        print("outside:", result.get("changed_outside"))
        text = json.dumps(cr.scrub_all(result, out), indent=1, default=str)
        (out / "result.json").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
