"""Set the password of a group in Setup > Configure Password of the hidden EA1-PGM 4.51.

Only a run that wants to see whether the simulator asks for a password needs this. It types `PASSWORD`, a made-up number,
into a project that the run made. Never use it on a project of a user, and never commit a project that it changed.

Nobody reads a password here. While the dialog is open, the desktop returns no text of a box and takes no picture. So a
log or a dump of the dialog has no password either.
"""

from __future__ import annotations

import cmore_desktop as cd
import cmore_runner as cr

TITLE = "Configure Password"
PASSWORD = "1234"
# The place of the first password, counted from the corner of the window, and the pixels between two groups.
FIRST, DISTANCE = (313, 65), 61


def set_password(s: cr.Session, group: int) -> None:
    """Give the group with the number *group*, from 1 to 8 in the order of the dialog, the password `PASSWORD`."""
    assert isinstance(s.desktop, cd.Win32Desktop)
    with s.desktop.without_boxes():
        s.command(cd.MICRO_CONFIGURE_PASSWORD)
        window = s.settle("passwords", (), target=lambda w: w.title == TITLE and w.enabled)
        if not s.desktop.set_text(_box(s.desktop, window, group), PASSWORD):
            raise cr.RunnerError(f"The box of the group {group} did not accept a password.")
        s.click("passwords", window, "OK")
        s.settle("passwords", (), finished=lambda main: main.enabled)


def _box(desktop: cd.Desktop, window: cd.Window, group: int) -> int:
    """Return the box for the password of the group with the number *group*."""
    place = (FIRST[0], FIRST[1] + DISTANCE * (group - 1))
    left, top = window.rect[:2]
    found = [
        control.hwnd
        for control in desktop.controls(window.hwnd)
        if control.cls == "TEdit"
        and control.visible
        and (control.rect[0] - left, control.rect[1] - top) == place
    ]
    if len(found) != 1:
        raise cr.RunnerError(f"The dialog has {len(found)} boxes at {place}, not one.")
    return found[0]
