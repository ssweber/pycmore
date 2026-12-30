"""Read and change the password groups of a project in a hidden C-more 9.03 or EA9 editor 6.80.

uv run python devtools/password_groups.py --out DIR

The run makes DIR/groups.eap9 in the EA9 editor. The file has a screen for each password group, and the title of the
screen is the name of the group. The run ticks that group in Screen > Screen Option. Another screen has all groups, and
a popup has the group Engineers. DIR/result.json names each file and each setting of the user that changed during the
run, and a changed file makes the run fail. It also says whether another EA-PGM ran, because that one can change them.

`tests/fixtures/ea9/v6.80/password_groups.eap9` is that file.

`tests/test_password_groups_live.py` uses the functions. Setup > Configure Password shows the names and the passwords of
the groups. `configure` does not read the passwords, and no dump of the runner has one. Even so, use it only on a project
that the run made, or on a copy of a blank fixture.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import cmore_desktop as cd
import cmore_runner as cr
import ea9_sheet
import micro_state
import screen_password
from renumber_screens import Screens
from screen_password import GROUPS, OPTION, PAGE, TITLE, PageDesktop, set_groups

from pycmore.screens import PANEL_7IN, Panel, Popup, Screen, screen_button, text, write_ea9
from pycmore.tags import Tag, TagDataType

CONFIGURE = "Configure Password"
ALL_GROUPS, POPUP = 9, 10  # The numbers of the last two screens.


class GroupDesktop(ea9_sheet.SheetDesktop, PageDesktop):
    """The desktop of the runner, which can also open a screen from the Screen List and show a page of a dialog."""


def read_groups(s: cr.Session) -> tuple[str, ...] | None:
    """Return the groups that are ticked in Screen Option of the open screen, or None if the option is off.

    The names are those that the dialog shows. Cancel closes the dialog.
    """
    assert isinstance(s.desktop, PageDesktop)
    step = "read_groups"
    s.command(cd.SCREEN_OPTION)
    window = s.settle(step, (), target=lambda w: w.title == TITLE and w.enabled)
    s.desktop.show_page(window.hwnd, PAGE)
    time.sleep(0.5)
    boxes = []
    for control in s.desktop.controls(window.hwnd):
        if control.visible and control.text and cd.is_class(control.cls, "button"):
            state = s.desktop.accessible(control.hwnd)
            if state is not None and state.role == cd.ROLE_CHECKBUTTON:
                boxes.append((control.text, state.checked))
    if len(boxes) != 1 + len(GROUPS) or boxes[0][0] != OPTION:
        raise cr.RunnerError(f"The dialog has other check boxes: {[name for name, _ in boxes]}.")
    s.click(step, window, "Cancel")
    s.settle(step, (), finished=lambda main: main.enabled)
    return tuple(name for name, on in boxes[1:] if on) if boxes[0][1] else None


def configure(
    s: cr.Session, *, names: dict[str, str] | None = None, passwords: dict[str, str] | None = None
) -> list[str]:
    """Return the names of the groups in Configure Password, in the order of the dialog.

    *names* has the new name of a group by its old one, and *passwords* a made-up password by the old name of the group.
    Without both, Cancel closes the dialog. The result has the names from before the change.
    """
    assert isinstance(s.desktop, GroupDesktop)
    step, names, passwords = "configure", names or {}, passwords or {}
    with s.desktop.without_boxes():
        s.command(cd.CONFIGURE_PASSWORD)
        window = s.settle(step, (), target=lambda w: w.title == CONFIGURE and w.enabled)
        boxes = _boxes(s, window)
    # The dialog is open, and its boxes can be read here. Read only the names, and call nothing that dumps.
    fields = {s.desktop.read_text(name) or "": (name, password) for name, password in boxes}
    if missing := {*names, *passwords} - fields.keys():
        raise cr.RunnerError(f"The project has no password group {sorted(missing)}.")
    with s.desktop.without_boxes():
        for changes, place in ((names, 0), (passwords, 1)):
            for group, value in changes.items():
                if not s.desktop.set_text(fields[group][place], value):
                    raise cr.RunnerError(
                        f"{CONFIGURE} did not accept a text for the group {group}."
                    )
        s.click(step, window, "OK" if names or passwords else "Cancel")
        s.settle(step, (), finished=lambda main: main.enabled)
    return [*fields]


def _boxes(s: cr.Session, window: cd.Window) -> list[tuple[int, int]]:
    """Return the handles of the fields for the name and for the password of each group.

    Each group has a box with the title `Password 1` to `Password 8`. The field for the name is in this box. The one for
    the password is in a panel in the box.
    """
    controls = {c.hwnd: c for c in s.desktop.controls(window.hwnd)}
    boxes = {hwnd: c.text for hwnd, c in controls.items() if (c.text or "").startswith("Password ")}
    names, passwords = {}, {}
    for control in controls.values():
        if not control.visible or ".EDIT." not in control.cls:
            continue
        if control.parent in boxes:
            names[boxes[control.parent]] = control.hwnd
        elif (panel := controls.get(control.parent)) and panel.parent in boxes:
            passwords[boxes[panel.parent]] = control.hwnd
    if len(names) != len(GROUPS) or names.keys() != passwords.keys():
        raise cr.RunnerError(f"{CONFIGURE} does not have {len(GROUPS)} names and passwords.")
    return [(names[box], passwords[box]) for box in sorted(names)]


def write_screens(path: Path) -> None:
    """Write the project in which `set_all` ticks the groups."""
    with Panel(PANEL_7IN, tags=[Tag("Show", TagDataType.DISCRETE)]) as hmi:
        for number, title in enumerate((*GROUPS, "All groups"), 1):
            with Screen(number, title):
                text(title)
                if number == 1:
                    screen_button("Popup", to=POPUP)
        with Popup(POPUP, "Popup", tag="Show"):
            text("Popup")
    write_ea9(path, hmi)


def set_all(s: cr.Session) -> None:
    """Tick the group of each screen of the open project in Screen Option."""
    screens = Screens(s)
    for number, group in enumerate(GROUPS, 1):
        screens.show(number)
        set_groups(s, f"group_{number}", (group,))
    for number, groups in ((ALL_GROUPS, GROUPS), (POPUP, GROUPS[1:2])):
        screens.show(number)
        set_groups(s, f"screen_{number}", groups)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("--out", type=Path, required=True)
    out = parser.parse_args().out.resolve()
    out.mkdir(parents=True)
    write_screens(project := out / "project.eap9")
    result: dict[str, object] = {
        "git": cr.git_state(),
        "project": {"file": project.name, "sha256": cr.sha256(project)},
        "error": None,
    }
    desktops: list[cd.Desktop] = []
    owner, session = "password groups", None
    try:
        with (
            cd.CmoreLock(cd.default_lock_path(), owner) as lock,
            micro_state.guard(result, screen_password.ea9_state),
            cd.cmore_session(owner, editor=cd.EA9, held=lock, desktop_factory=GroupDesktop) as (
                desktop,
                pid,
            ),
        ):
            desktops.append(desktop)
            result["program"] = [cd.EA9.name, desktop.file_version(cd.EA9.exe)]
            settings = cr.Settings(timeout=cr.STEP_TIMEOUT)
            session = cr.Session(desktop, pid, out, settings, False, cd.EA9)
            session.start()
            session.open(project)
            set_all(session)
            session.save_as(saved := out / "groups.eap9")
            session.close()
            result["saved"] = {"file": saved.name, "sha256": cr.sha256(saved)}
    except Exception as exc:
        result["error"] = cr.error_text(exc)
        raise
    finally:
        result["other_ea_pgm"] = cr.other_ea_pgm(desktops)
        result["answered"] = session.answered if session else []
        record = json.dumps(cr.scrub_all(result, out), indent=1)
        (out / "result.json").write_text(record + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
