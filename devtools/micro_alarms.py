"""Make alarms in the Alarm Control Setup of the hidden EA1-PGM 4.51.

`micro_field_fixture.py` uses it for the project `alarms`. `run` opens a copy of a project that has no alarm, fills a
row of the dialog for each `MicroAlarm`, and saves the project with Save Project As. The dialog gets the words of an
alarm, and this module writes no byte of the file. So the saved file shows what each word means.
"""

from __future__ import annotations

import ctypes
import json
import time
from collections.abc import Iterable
from ctypes import wintypes
from pathlib import Path

import cmore_desktop as cd
import cmore_runner as cr
import micro_folder
import micro_state

from pycmore.ea9._micro_alarms import _COLORS, MicroAlarm

TITLE = "Alarm Control Setup"
WM_LBUTTONDOWN, WM_LBUTTONUP, MK_LBUTTON = 0x0201, 0x0202, 0x0001
CWP_SKIPINVISIBLE = 1
_WORDS = {"==": "=", "!=": "<>"}
# The places in the list, counted from the corner of the window. A row is 18 pixels high.
TAG_COLUMN, BROWSE, FIRST_ROW, ROW_HEIGHT = 100, 180, 78, 18
# The left top corner of each box in the dialog of one alarm.
TAG, COMPARISON, NUMBER = (27, 60), (237, 89), (289, 89)
LED, COLOR, BLINK, TEXT = (131, 191), (131, 222), (283, 222), (131, 256)


class AlarmDesktop(cd.Win32Desktop):
    """The desktop of the runner, which can also click a cell of the list of alarms.

    The list is one control for Windows, so nothing but a click at a place opens a row. The mouse does not move.
    """

    def click_cell(self, window: cd.Window, at: tuple[int, int]) -> None:
        """Post a click to the visible control at *at*, a point of *window*.

        Raise ForeignWindowError, and send nothing, if this session did not start the program of *window* or of the
        control, or if one of them is disabled. A modal dialog disables only the window below it, not its controls.
        """
        found, place = self._cell(window, at)
        for hwnd in (window.hwnd, found):
            owner = self.window_pid(hwnd)
            if owner not in self.launched() or not self._takes_input(hwnd):
                raise cd.ForeignWindowError(f"Refused to click in {hwnd:#x} of process {owner}.")
        self._post_click(found, place)

    @cd._on_desktop_thread
    def _cell(self, window: cd.Window, at: tuple[int, int]) -> tuple[int, int]:
        """Return the innermost visible control at *at*, and the point in it as a message has it."""
        user32 = self._api.user32
        user32.ChildWindowFromPointEx.restype = wintypes.HWND
        user32.ChildWindowFromPointEx.argtypes = [wintypes.HWND, wintypes.POINT, wintypes.UINT]
        hwnd, found = window.hwnd, 0
        local = wintypes.POINT()
        while hwnd and hwnd != found:
            found = hwnd
            local = wintypes.POINT(window.rect[0] + at[0], window.rect[1] + at[1])
            user32.ScreenToClient(wintypes.HWND(found), ctypes.byref(local))
            hwnd = user32.ChildWindowFromPointEx(found, local, CWP_SKIPINVISIBLE)
        return found, (local.y & 0xFFFF) << 16 | local.x & 0xFFFF

    @cd._on_desktop_thread
    def _takes_input(self, hwnd: int) -> bool:
        return bool(self._api.user32.IsWindowEnabled(wintypes.HWND(hwnd)))

    @cd._on_desktop_thread
    def _post_click(self, hwnd: int, place: int) -> None:
        for message, buttons in ((WM_LBUTTONDOWN, MK_LBUTTON), (WM_LBUTTONUP, 0)):
            if not self._api.user32.PostMessageW(wintypes.HWND(hwnd), message, buttons, place):
                raise self._api.error()


class _Dialog:
    """The dialog of one alarm."""

    def __init__(self, s: cr.Session, window: cd.Window) -> None:
        self.s, self.window = s, window

    def _at(self, place: tuple[int, int]) -> cd.Control:
        """Return the innermost visible control whose left top corner is at *place*."""
        left, top = self.window.rect[:2]
        found = [
            control
            for control in self.s.desktop.controls(self.window.hwnd)
            if control.visible and (control.rect[0] - left, control.rect[1] - top) == place
        ]
        if not found or not found[-1].enabled:
            raise cr.RunnerError(f"The dialog has no control at {place} that a user can use.")
        return found[-1]

    def pick(self, place: tuple[int, int], item: str | int) -> None:
        """Select *item*, a text or a number, in the box at *place*."""
        box = self._at(place)
        items, _ = self.s.desktop.combo_box(box.hwnd) or ([], -1)
        text = item if isinstance(item, str) else items[item]
        done = self.s.desktop.select(box.hwnd, text)
        if done.after is None or done.after[0] != items.index(text):
            raise cr.RunnerError(f"The box at {place} does not show {text!r}.")

    def pick_color(self, place: tuple[int, int], color: str) -> None:
        """Select *color*. The box gives only the first letters of a color."""
        items, _ = self.s.desktop.combo_box(self._at(place).hwnd) or ([], -1)
        first = "current" if color == "normal" else color
        found = [text for text in items if text and first.startswith(text.lower())]
        if len(items) != len(_COLORS) or len(found) != 1:
            raise cr.RunnerError(f"The box has the colors {items}, and {color} is not one of them.")
        self.pick(place, found[0])

    def type(self, place: tuple[int, int], text: str) -> None:
        box = self._at(place)
        self.s.desktop.set_text(box.hwnd, text)
        if (shows := self.s.desktop.read_text(box.hwnd)) != text:
            raise cr.RunnerError(f"The box at {place} shows {shows!r}, not {text!r}.")

    def check(self, text: str) -> None:
        self.s.set_check("alarm", self.window, text, True)


def _fill(dialog: _Dialog, alarm: MicroAlarm) -> None:
    condition = alarm.condition
    dialog.pick(TAG, str(condition.tag))
    shown = {
        (control.text or "").casefold()
        for control in dialog.s.desktop.controls(dialog.window.hwnd)
        if control.visible
    }
    if "on" in shown:  # The dialog shows ON and OFF only for a Discrete tag.
        dialog.check("ON" if condition.value else "OFF")
    else:
        dialog.pick(COMPARISON, _WORDS.get(condition.comparison, condition.comparison))
        dialog.type(NUMBER, str(condition.value))
    if alarm.beep:
        dialog.check("Beep")
    if alarm.led is not None:
        dialog.check("LED Blink")
        dialog.pick(LED, alarm.led)
    if alarm.backlight is not None:
        light = alarm.backlight if isinstance(alarm.backlight, tuple) else (alarm.backlight,)
        dialog.check("Backlight")
        dialog.pick_color(COLOR, light[0])
        if len(light) > 1:
            dialog.check("Blink")
            dialog.pick_color(BLINK, light[1])
    if alarm.text:
        dialog.check("Banner Message")
        dialog.type(TEXT, alarm.text)


def make(s: cr.Session, alarms: Iterable[MicroAlarm]) -> None:
    """Fill the first rows of the Alarm Control Setup of the open project with *alarms*."""
    assert isinstance(s.desktop, AlarmDesktop)
    s.command(cd.MICRO_ALARM_SETUP)
    listed = s.settle("alarms", (), target=lambda w: w.title == TITLE and w.enabled)

    def is_list(window: cd.Window) -> bool:
        return window.hwnd == listed.hwnd

    for row, alarm in enumerate(alarms):
        for column in (TAG_COLUMN, BROWSE):  # The first click shows the button for the second one.
            place = column, FIRST_ROW + ROW_HEIGHT * row
            s.desktop.click_cell(listed, place)
            s.answered.append({"step": "alarms", "window": listed.title, "clicked": place})
            time.sleep(1)
        window = s.settle(
            "alarm",
            (),
            background=is_list,
            target=lambda w: w.title == TITLE and w.enabled and not is_list(w),
        )
        _fill(_Dialog(s, window), alarm)
        s.dump(f"alarm{row + 1}")
        s.click("alarm", window, "Ok")
        s.wait_closed("alarm", window, "Ok")
    s.dump("alarms")
    s.click("alarms", listed, "Ok")
    s.settle("alarms", (), finished=lambda m: m.enabled)


def run(project: Path, alarms: Iterable[MicroAlarm], out: Path) -> Path:
    """Make *alarms* in a copy of *project*, save it as `saved.mgp` in *out* and return that path."""
    out.mkdir(parents=True)
    copy, saved = out / "project.mgp", out / "saved.mgp"
    micro_folder.copy_project(project, copy, out)
    result: dict[str, object] = {"git": cr.git_state()}
    owner, session = "alarms of a Micro project", None
    try:
        with (
            cd.CmoreLock(cd.default_lock_path(), owner, micro=True) as lock,
            micro_state.guard(result),
            cd.cmore_session(owner, editor=cd.MICRO, held=lock, desktop_factory=AlarmDesktop) as (
                desktop,
                pid,
            ),
        ):
            result["ea1_pgm"] = desktop.file_version(cd.MICRO.exe)
            session = cr.Session(desktop, pid, out, cr.Settings(timeout=30), False, cd.MICRO)
            session.start()
            session.open(copy)
            make(session, alarms)
            session.save_as(saved)
            session.close()
    finally:
        result["answered"] = session.answered if session else []
        text = json.dumps(cr.scrub_all(result, out), indent=1)
        (out / "result.json").write_text(text + "\n", encoding="utf-8")
    return saved
