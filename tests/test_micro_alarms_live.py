"""Live test that EA1-PGM 4.51 reads the alarms that pycmore put into a project of its own.

    PYCMORE_LIVE=1 uv run pytest tests/test_micro_alarms_live.py

EA1-PGM saves a project that pycmore wrote. pycmore replaces the alarms in that file, and EA1-PGM opens and saves each
result. All other parts must be those of a save without a replacement.
"""

from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import cmore_desktop as cd  # noqa: E402
import cmore_runner as cr  # noqa: E402
import micro_folder  # noqa: E402
import micro_state  # noqa: E402

from pycmore.ea9._alarm_file import read_alarm_file  # noqa: E402
from pycmore.ea9.micro import read_micro, write_micro  # noqa: E402
from pycmore.screens import MicroMessage  # noqa: E402

from . import micro_fields as fields  # noqa: E402
from .micro_candidates import differences  # noqa: E402

pytestmark = pytest.mark.cmore

ALARMS = fields.ALARMS["alarms"]


def test_ea1_pgm_shows_the_new_alarms_and_keeps_the_rest(tmp_path: Path) -> None:
    if not cd.MICRO.exe.is_file():
        pytest.fail(f"This test needs C-more Micro 4.51, and there is no {cd.MICRO.exe}.")
    screens, tags = fields.PROJECTS["controls"]
    written, base = tmp_path / "written.mgp", tmp_path / "base.mgp"
    write_micro(
        written,
        screens,
        [*tags, *(tag for tag in fields.ALARM_TAGS if tag not in tags)],
        messages=[MicroMessage(1, "Idle"), MicroMessage(7, "Tank is full", beep=True)],
        alarms=ALARMS[:3],
    )
    cases: dict[str, Any] = {
        "longer": (replace(ALARMS[0], text="Pump 1 in the cellar has a fault"), *ALARMS[1:3]),
        "longest": (replace(ALARMS[0], text="Pump fault. " * 10 + "Look now"), *ALARMS[1:3]),
        "more": ALARMS,
        "fewer": ALARMS[1:2],
        "none": (),
    }
    result: dict[str, Any] = {}
    owner = "live test of the alarms in a Micro file"
    with (
        cd.CmoreLock(cd.default_lock_path(), owner, micro=True) as lock,
        micro_state.guard(result),
        cd.cmore_session(owner, editor=cd.MICRO, held=lock) as (desktop, pid),
    ):
        session = cr.Session(desktop, pid, tmp_path, cr.Settings(), False, cd.MICRO)
        session.start()

        def saved(project: Path, target: Path) -> Path:
            micro_folder.check_folder(project.read_bytes(), tmp_path)
            session.open(project)
            session.save_as(target)
            session.close()
            return target

        saved(written, base)
        control = saved(base, tmp_path / "control.mgp")
        for name, alarms in cases.items():
            project = tmp_path / f"{name}.mgp"
            project.write_bytes(read_alarm_file(base).with_alarms(alarms)[0])
            saved(project, tmp_path / f"{name}_saved.mgp")
    assert result["changed_outside"]["files"] == []

    old = read_micro(control)
    assert old.alarms == ALARMS[:3] and len(old.messages) == 2 and old.losses == ()
    for name, alarms in cases.items():
        path = tmp_path / f"{name}_saved.mgp"
        new = read_micro(path)
        assert (new.alarms, new.losses) == (alarms, ()), name
        assert (new.messages, new.screens, new.tags) == (old.messages, old.screens, old.tags), name
        assert differences(control.read_bytes(), path.read_bytes()) == [], name
