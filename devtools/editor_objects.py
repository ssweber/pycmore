"""Let a hidden editor make its own objects, and save them in a project.

    uv run python devtools/editor_objects.py run --project numbers --editor ea9 --out DIR [TYPE ...]
    uv run python devtools/editor_objects.py store --project numbers --editor ea9 --out DIR
    uv run python devtools/editor_objects.py resave --project numbers --editor ea9 --out DIR

`run` needs Windows and the EA9 editor 6.80 or C-more Micro 4.51, and it takes the C-more lock. It writes a
project with tags and an almost empty screen, and opens it. For each entry of `tests/editor_objects.py`, it does what
a user does:

1. It double-clicks the type in the Object List. The editor shows the dialog of a new object.
2. It chooses the tags. If the editor asks for more, such as a picture, it gives that too. It changes nothing else.
3. It presses OK. The editor puts the object on the screen.

EA1-PGM loads no picture on the hidden desktop, not even one of its own folder. The dialog then shows a red cross, and
the saved project has the object without a picture. The EA9 editor loads the same file.

Then it saves the project as `saved.eap9` or `saved.mgp` in DIR with Save Project As. Name types, such as
``NumericEntry``, to make only their objects. `record` in DIR has a picture of each dialog before OK.

The Object List has no texts that another program can read. The script finds a type by its position, which it reads
from the list of the types in ``EA_.ini`` in the program folder. It stops if the title of the dialog is not that of
the type.

The double-click and the click on a tab are posted mouse messages. The script sends no other mouse message, and only the
menu commands of the runner. Any window that it does not expect stops the run.

`store` starts no program. It copies the saved project to the fixtures, and refuses one that names the user, the
computer or a folder of a user. `tests/test_editor_objects.py` compares the objects in it with those of pycmore.

`resave` is for a project that `store` refuses. The database in a project has unused places, and Windows leaves pieces of
memory there, such as a part of a name. `resave` lets the editor open the project and save it again, and checks that
the objects are the same. Then try `store` again.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, cast

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import cmore_desktop as cd
import cmore_runner as cr
import ea9_state
import micro_state
from ea9_base import private_texts
from ea9_sheet import SheetDesktop, _OnDesktop, _SessionSystem

from pycmore.ea9._container import EA9, MICRO
from pycmore.ea9._records import parse_project
from pycmore.live._session import RunnerError
from pycmore.live._win32 import System
from tests import editor_objects as wanted

EDITORS = {"ea9": cd.EA9, "micro": cd.MICRO}
CB_SHOWDROPDOWN = 0x014F
WM_LBUTTONDOWN, WM_LBUTTONUP, MK_LBUTTON = 0x0201, 0x0202, 1
# EA_.ini lists these two types, and the Object List of the EA9 editor 6.80 does not show them.
NOT_SHOWN = {"EACalender", "EAAlarmMessage"}
TAG_DATABASE = "Tag Name Database"


class ObjectDesktop(SheetDesktop):
    """The runner's desktop, which can also open the list of a combo box."""

    @cd._on_desktop_thread
    def show_list(self, hwnd: int, shown: bool) -> None:
        """Open or close the list of the combo box *hwnd*. The EA9 editor fills the list when it opens."""
        self._check_owner(hwnd, RunnerError, "open the list of")
        if self._send(hwnd, CB_SHOWDROPDOWN, int(shown)) is None:
            raise RunnerError("The box with the tags did not answer.")

    @cd._on_desktop_thread
    def click(self, hwnd: int, x: int, y: int) -> None:
        """Post a click on the point *x*, *y* of the client area of *hwnd*."""
        self._check_owner(hwnd, RunnerError, "click in")
        for message, buttons in ((WM_LBUTTONDOWN, MK_LBUTTON), (WM_LBUTTONUP, 0)):
            if not self._api.user32.PostMessageW(hwnd, message, buttons, y << 16 | x):
                raise self._api.error()


def object_list(folder: Path) -> list[tuple[str | None, str]]:
    """Return the rows of the Object List of the program in *folder*: the type and the name of each.

    The type is None for the heading of a group.
    """
    text = (folder / "EA_.ini").read_text("latin-1")
    groups = {m[1]: m[2].strip() for m in re.finditer(r"^(41\d\d)=(.*)$", text, re.MULTILINE)}
    rows: list[tuple[str | None, str]] = []
    listed = False
    last = None
    for line in text.splitlines():
        if line.startswith("["):
            listed = line.startswith("[CTRLTOOLBOX")
        if not listed or not (found := re.match(r"(EA\w+)\s*=(.*)", line)):
            continue
        if found[1] in NOT_SHOWN:
            continue
        fields = [field.strip() for field in found[2].split(",")]
        if fields[3] != last:
            last = fields[3]
            rows.append((None, groups[last]))
        rows.append((re.sub("^EA(Tx)?", "", found[1]), fields[6]))
    return rows


class Maker:
    """Makes objects on the open screen of *session*."""

    def __init__(self, session: cr.Session, desktop: ObjectDesktop, system: System) -> None:
        self.session = session
        self.desktop = desktop
        self.system = system
        self.rows = object_list(session.editor.exe.parent)
        assert session.main is not None
        lists = [
            c.hwnd
            for c in desktop.controls(session.main.hwnd)
            if c.visible
            and c.cls == "SysListView32"
            and desktop.list_view_count(c.hwnd) == len(self.rows)
        ]
        if len(lists) != 1:
            raise RunnerError(
                f"The program shows {len(lists)} lists with {len(self.rows)} rows, not one."
            )
        self.list = lists[0]

    def _dialog(self, step: str, title: Callable[[str], bool]) -> cd.Window:
        """Wait for the enabled dialog whose title matches, and return it."""
        main = self.session.main
        assert main is not None
        window = self.session.settle(
            step,
            (),
            target=lambda w: w.owner != 0 and w.enabled and title(w.title),
            background=self._behind,
        )
        time.sleep(0.7)  # The dialog fills its boxes after it has appeared.
        return window

    def _behind(self, window: cd.Window) -> bool:
        """Return whether *window* is a dialog that waits for another one."""
        return window.owner != 0 and not window.enabled

    def open(self, type_name: str) -> cd.Window:
        """Double-click *type_name* in the Object List, and return the dialog of the new object."""
        index, name = next((n, name) for n, (t, name) in enumerate(self.rows) if t == type_name)
        self.system.scroll_to_item(self.list, index)
        time.sleep(0.3)
        item = self.system.list_item(self.list, index)
        assert item is not None
        left, top, _, bottom = item.rect
        point = (left + 30, (top + bottom) // 2)
        if self.system.list_item_at(self.list, *point) != index:
            raise RunnerError(f"The Object List does not show row {index} at {point}.")
        self.system.post_double_click(self.list, *point)
        titles = wanted.TITLES.get(type_name, (name,))
        return self._dialog(type_name, lambda text: text in titles)

    def tag_boxes(self, dialog: cd.Window) -> list[tuple[cd.Control, cd.Control]]:
        """Return each box for a tag that the user can fill in, from top to bottom, and its button with dots."""
        controls = [c for c in self.desktop.controls(dialog.hwnd) if c.visible and c.enabled]
        dots = [c for c in controls if c.text == "..." and cd.is_class(c.cls, "button")]
        found = [
            (box, button)
            for box in controls
            if cd.is_class(box.cls, "combobox")
            for button in dots
            if abs(button.rect[0] - box.rect[2]) <= 4 and abs(button.rect[1] - box.rect[1]) <= 4
        ]
        return sorted(found, key=lambda pair: (pair[0].rect[1], pair[0].rect[0]))

    def choose(self, box: cd.Control, dots: cd.Control, tag: str) -> None:
        """Choose *tag* in *box*, and check that the box shows it."""
        if self.session.editor == cd.MICRO:
            self._choose_in_database(dots, tag)
        else:
            self.desktop.show_list(box.hwnd, True)
            time.sleep(0.3)
            self.desktop.select(box.hwnd, tag)
            self.desktop.show_list(box.hwnd, False)
        time.sleep(0.3)
        if (text := self.desktop.read_text(box.hwnd)) != tag:
            raise RunnerError(f"The box shows {text!r} and not the tag {tag!r}.")

    def _choose_in_database(self, dots: cd.Control, tag: str) -> None:
        """Choose *tag* in the Tag Name Database that the button *dots* opens.

        The list of a box in C-more Micro stays empty when another program opens it. The database shows only the
        tags that fit the box.
        """
        self.desktop.press(dots.hwnd)
        dialog = self._dialog("tag", lambda text: text == TAG_DATABASE)
        rows = next(c for c in self.desktop.controls(dialog.hwnd) if c.cls == "TListView")
        count = self.desktop.list_view_count(rows.hwnd)
        fitting = wanted.fitting(tag, count or 0)
        self.desktop.select_row(rows.hwnd, fitting.index(tag))
        self.close(dialog, "OK")

    def _button(self, dialog: cd.Window, text: str, number: int = 0) -> cd.Control:
        """Return the button *text* of *dialog*. *number* counts the ones with this text from the left."""
        found = [
            c
            for c in self.desktop.controls(dialog.hwnd)
            if c.visible
            and cd.is_class(c.cls, "button")
            and (c.text or "").replace("&", "") == text
        ]
        return sorted(found, key=lambda c: c.rect[0])[number]

    def press(self, dialog: cd.Window, text: str) -> None:
        """Press the button *text* of *dialog*."""
        self.desktop.press(self._button(dialog, text).hwnd)

    def close(self, dialog: cd.Window, text: str) -> None:
        """Press the button *text* of *dialog* and wait until it has closed."""
        self.press(dialog, text)
        end = time.monotonic() + self.session.settings.grace
        while any(w.hwnd == dialog.hwnd for w in self.desktop.windows(self.session.pid)):
            if time.monotonic() >= end:
                raise RunnerError(f"The dialog {dialog.title!r} stayed up after {text}.")
            time.sleep(0.1)

    def make(self, entry: wanted.Entry) -> str:
        """Make the object of *entry*. Return "", or why the program refused it."""
        dialog = self.open(entry.type_name)
        boxes = self.tag_boxes(dialog)
        if len(boxes) != entry.boxes:
            raise RunnerError(f"{entry}: the dialog has {len(boxes)} boxes for a tag.")
        if boxes:
            for (box, dots), tag in zip(boxes, entry.tags, strict=False):
                self.choose(box, dots, tag)
        self._do(dialog, entry)
        self.session.dump("_".join((entry.type_name, *entry.tags)))
        self.press(dialog, "OK")
        if problem := self._refused(dialog):
            self.close(dialog, "Cancel")
        main = self.session.main
        assert main is not None
        self.session.settle(entry.type_name, (), finished=lambda m: m.enabled)
        return problem

    def _do(self, dialog: cd.Window, entry: wanted.Entry) -> None:
        """Do the steps of *entry* in *dialog*, and in the dialogs that it opens."""
        dialogs = [dialog]
        for name, *values in entry.steps:
            here, value = dialogs[-1], values[0] if values else ""
            if name == "tab":
                self._open_tab(here, value)
            elif name == "tag":
                self.choose(*self.tag_boxes(here)[0], entry.tags[0])
            elif name == "type":
                self._type(here, value)
            elif name == "press":
                self.press(here, value)
            elif name == "add picture":
                self._choose_picture(here, self._add_picture(here))
            elif name == "disk":
                self._choose_picture(here, self._button(here, "Disk", int(value or 0)))
            elif name == "list":
                self._choose_item(here, value)
            elif name == "dialog":
                dialogs.append(self._dialog("dialog", lambda text, title=value: text == title))
            elif name == "leave":
                self.close(dialogs.pop(), value)
                self._dialog("leave", lambda text, title=dialogs[-1].title: text == title)
            else:
                raise ValueError(f"{entry.type_name}: no step has the name {name!r}.")
            time.sleep(0.7)

    def _type(self, dialog: cd.Window, text: str) -> None:
        """Type *text* into the only empty field of *dialog*."""
        found = [
            c
            for c in self.desktop.controls(dialog.hwnd)
            if c.visible and c.enabled and cd.is_class(c.cls, "edit") and not c.text
        ]
        if len(found) != 1:
            raise RunnerError(f"{dialog.title!r} has {len(found)} empty fields, not one.")
        self.desktop.set_text(found[0].hwnd, text)
        if (shown := self.desktop.read_text(found[0].hwnd)) != text:
            raise RunnerError(f"The field shows {shown!r} and not {text!r}.")

    def _open_tab(self, dialog: cd.Window, title: str) -> None:
        """Click the tab *title* of *dialog*, and check that its page shows.

        The tabs have no texts that another program can read. So the script tries one place after the other.
        """
        kinds = ("tpagecontrol", "systabcontrol32")

        def controls() -> list[cd.Control]:
            return [c for c in self.desktop.controls(dialog.hwnd) if c.visible]

        tabs = next(c for c in controls() if any(kind in c.cls.casefold() for kind in kinds))
        for x in range(20, tabs.rect[2] - tabs.rect[0], 15):
            self.desktop.click(tabs.hwnd, x, 12)
            time.sleep(0.3)
            pages = [c for c in controls() if c.text == title and c.rect[1] - tabs.rect[1] < 40]
            # A group on another page can have the same text, but no group is so wide.
            if any(c.rect[2] - c.rect[0] > 400 for c in pages):
                return
        raise RunnerError(f"The dialog {dialog.title!r} shows no tab {title!r}.")

    def _choose_picture(self, dialog: cd.Window, button: cd.Control) -> None:
        """Press *button* and choose the picture in the file dialog that it opens."""
        self.desktop.press(button.hwnd)
        picture = self.session.out / "picture.bmp"
        self.session.file_dialog("picture", "Open", picture, background=self._behind)
        self._dialog("picture", lambda text: text == dialog.title)

    def _add_picture(self, dialog: cd.Window) -> cd.Control:
        """Return the button "Add New". In the EA9 editor it has no text. It is left of "Delete"."""
        delete = self._button(dialog, "Delete")
        found = [
            c
            for c in self.desktop.controls(dialog.hwnd)
            if c.visible
            and cd.is_class(c.cls, "button")
            and c.rect[1] == delete.rect[1]
            and c.rect[2] < delete.rect[0]
        ]
        return found[0]

    def _choose_item(self, dialog: cd.Window, text: str) -> None:
        """Choose *text* in the only list of *dialog* that has it."""
        found = []
        for box in self.desktop.controls(dialog.hwnd):
            if box.visible and box.enabled and cd.is_class(box.cls, "combobox"):
                self.desktop.show_list(box.hwnd, True)
                time.sleep(0.3)
                items = self.desktop.combo_box(box.hwnd)
                if items is not None and text in items[0]:
                    found.append(box)
                    self.desktop.select(box.hwnd, text)
                self.desktop.show_list(box.hwnd, False)
        if len(found) != 1:
            raise RunnerError(f"{len(found)} lists of {dialog.title!r} have {text!r}, not one.")

    def _refused(self, dialog: cd.Window) -> str:
        """Wait until *dialog* has closed, and return "".

        If the program shows an error instead, press OK there and return its text. *dialog* stays up then.
        """
        end = time.monotonic() + self.session.settings.grace
        while True:
            windows = self.desktop.windows(self.session.pid)
            if all(w.hwnd != dialog.hwnd for w in windows):
                return ""
            for box in windows:
                texts = [c.text for c in self.desktop.controls(box.hwnd) if c.visible and c.text]
                errors = [text for text in texts if text.startswith("Error ")]
                if box.cls == "#32770" and box.owner == dialog.hwnd and errors and len(texts) == 2:
                    self.close(box, "OK")
                    return errors[0]
            if time.monotonic() >= end:
                raise RunnerError(f"The dialog {dialog.title!r} stayed up after OK.")
            time.sleep(0.1)


def run(project: str, editor: cd.Editor, out: Path, only: Sequence[str]) -> dict[str, Any]:
    """Make the objects of *project* in *editor*, save them in *out* and return what `result.json` holds."""
    out.mkdir(parents=True)
    micro = editor == cd.MICRO
    entries = [e for e in wanted.entries(project, micro) if not only or e.type_name in only]
    blank, saved = out / f"blank{editor.suffix}", out / f"saved{editor.suffix}"
    wanted.write_blank(blank, micro)
    (out / "picture.bmp").write_bytes(wanted.picture())
    result: dict[str, Any] = {
        "git": cr.git_state(),
        "editor": editor.name,
        "made": [],
        "refused": [],
        "status": "failed",
        "error": None,
    }
    owner = f"editor_objects {project}"
    session: cr.Session | None = None
    try:
        with (
            cd.CmoreLock(cd.default_lock_path(), owner, micro=micro) as lock,
            micro_state.guard(result, None if micro else ea9_state.take),
            cd.cmore_session(owner, editor=editor, held=lock, desktop_factory=ObjectDesktop) as (
                desktop,
                pid,
            ),
        ):
            assert isinstance(desktop, ObjectDesktop) and desktop.temp_folder is not None
            session = cr.Session(desktop, pid, out, cr.Settings(timeout=60), False, editor)
            session.start()
            session.open(blank)
            system = cast(System, _OnDesktop(desktop, _SessionSystem(desktop.temp_folder)))
            maker = Maker(session, desktop, system)
            try:
                for entry in entries:
                    problem = maker.make(entry)
                    result["refused" if problem else "made"].append(
                        [entry.type_name, *entry.tags, *([problem] if problem else [])]
                    )
            except Exception as exc:
                if getattr(exc, "dump", None) is None:
                    session.dump("stopped")
                raise
            session.save_as(saved)
            session.close()
        result["saved"] = {"file": saved.name, "sha256": cr.sha256(saved)}
        result["status"] = "refused" if result["refused"] else "ok"
    except Exception as exc:
        result["error"] = cr.scrub(cr.error_text(exc), out)
    finally:
        text = json.dumps(cr.scrub_all(result, out), indent=1)
        (out / "result.json").write_text(text + "\n", encoding="utf-8")
    return result


def store(project: str, editor: cd.Editor, out: Path) -> None:
    data = (out / f"saved{editor.suffix}").read_bytes()
    names = {os.environ.get(name, "") for name in ("USERNAME", "COMPUTERNAME", "USERDOMAIN")}
    if private := private_texts(data, sorted(names | {Path.home().name})):
        raise SystemExit(f"The fixture would hold these private texts: {private}")
    fixture = wanted.fixture(project, editor == cd.MICRO)
    fixture.write_bytes(data)
    print(f"Wrote {fixture.relative_to(ROOT)}: {len(data)} bytes.")


def resave(editor: cd.Editor, out: Path) -> None:
    """Let *editor* open the saved project in *out* and save it again."""
    saved, again = out / f"saved{editor.suffix}", out / "again"
    name = f"again{editor.suffix}"
    shutil.rmtree(again, ignore_errors=True)
    result = cr.open_project(saved, again, save_as=name, editor=editor)
    if result["status"] != "ok":
        raise SystemExit(f"The editor did not save the project again: {result['error']}")
    form = MICRO if editor == cd.MICRO else EA9
    old, new = (parse_project(path.read_bytes(), form).screens for path in (saved, again / name))
    if [screen.objects for screen in old] != [screen.objects for screen in new]:
        raise SystemExit("The editor changed an object when it saved the project again.")
    shutil.copyfile(again / name, saved)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("step", choices=("run", "store", "resave"))
    parser.add_argument("types", nargs="*")
    parser.add_argument("--project", choices=wanted.PROJECTS, required=True)
    parser.add_argument("--editor", choices=EDITORS, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.project not in wanted.projects(args.editor == "micro"):
        parser.error(f"There is no project {args.project} for {args.editor}.")
    out = args.out.resolve()
    if args.step == "store":
        store(args.project, EDITORS[args.editor], out)
        return 0
    if args.step == "resave":
        resave(EDITORS[args.editor], out)
        return 0
    result = run(args.project, EDITORS[args.editor], out, args.types)
    print(json.dumps({key: result[key] for key in ("status", "error", "refused")}, indent=1))
    return 0 if result["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
