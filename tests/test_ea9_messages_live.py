"""Live test that a message and an alarm list show the data of the project that they are imported in.

The test runs only with PYCMORE_LIVE=1, as tests/test_cli_live.py does. It writes a screen with
`write_ea9`, converts it with `convert_ea9`, and imports it into a copy of fixture.cmpv. That project
has messages and alarms. In the dialog of the import, only Screen Data and Tag Name Database are on.
Then the test compares every row of the tags, messages and events with those from before the import.
"""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import pytest

from pycmore.ea9.cmpv import convert_ea9
from pycmore.ea9.kinds.strings import DynamicText
from pycmore.ea9.project import write_ea9
from pycmore.live._session import Prompt
from tests.ea9_candidates import build_ea9_messages
from tests.test_cli_live import TABLES, cli, dump_tables
from tests.test_cmore_runner import FIXTURES, cd, cr
from tests.test_ea9_project_live import read_screen

pytestmark = pytest.mark.cmore

TITLE = "Import Project Data"
# The keys of the trigger tag and its value in a screen file.
TRIGGER_TAG, TRIGGER_STATE = 0x74, 0x6A0
OK, SCREENS, SELECT_ALL = 1, 1308, 1225  # Control ids in the dialog.
COMPLETED = Prompt("Import completed", cr.MAIN_TITLE, "OK", exact=True, text="Import Completed.")
# The progress window of the import. On a busy computer it stays up for longer than the grace time.
IMPORTING = Prompt("Import progress", "Project Import...", None, exact=True)
ON = {"Screen Data", "Tag Name Database"}
OFF = {
    "User Define Keypad",
    "Message Database",
    "Event Database",
    "Address Book",
    "Recipe Database",
    "Log Manager",
}


def import_screens(s: cr.Session, source: Path) -> list[str]:
    """Import every screen of *source* with only the options `ON`, and return their names."""
    s.command(cd.IMPORT_PROJECT_DATA)
    s.file_dialog("import", "Open", source)
    window = s.settle("import", (), target=lambda w: w.title == TITLE and w.enabled)
    for text in ON | OFF:
        s.set_check("import", window, text, text in ON)
    time.sleep(0.5)

    def control(number: int) -> cd.Control:
        (found,) = [c for c in s.desktop.controls(window.hwnd) if c.visible and c.id == number]
        return found

    names, _ = s.desktop.list_box(control(SCREENS).hwnd) or ([], 0)
    s.desktop.press(control(SELECT_ALL).hwnd)
    time.sleep(0.5)
    assert control(OK).enabled, "The dialog did not select the screens."
    s.desktop.press(control(OK).hwnd)
    # The dialog stays open behind the box that reports the end of the import.
    s.settle(
        "import",
        (COMPLETED, IMPORTING),
        finished=lambda m: m.enabled,
        background=lambda w: w.hwnd == window.hwnd,
    )
    return names


def test_an_import_keeps_the_messages_and_alarms_of_the_target(tmp_path: Path) -> None:
    screens, tags = build_ea9_messages()
    source, converted = tmp_path / "screens.eap9", tmp_path / "screens.cmpv"
    write_ea9(source, screens, tags)
    out = tmp_path / "out"
    out.mkdir()
    target, merged = out / "target.cmpv", out / "merged.cmpv"
    shutil.copyfile(FIXTURES / "fixture.cmpv", target)
    owner = "live test of the import of messages and alarms"
    with cd.CmoreLock(cd.default_lock_path(), owner) as lock:
        with cd.StartTurn(lock.path):
            convert_ea9(source, converted, timeout=cr.STEP_TIMEOUT)
        with cd.cmore_session(owner, held=lock) as (desktop, pid):
            s = cr.Session(desktop, pid, out, cr.Settings())
            s.start()
            s.open(target)
            before = dump_tables(desktop, pid, out / "before.json")
            names = import_screens(s, converted)
            after = dump_tables(desktop, pid, out / "after.json")
            s.save_as(merged)
            s.close()
            s.open(merged)
            reopened = dump_tables(desktop, pid, out / "reopened.json")
            assert desktop.temp_folder is not None
            (texts,) = desktop.temp_folder.rglob("Scr22.kescr")
            number, found = read_screen(texts.read_bytes())
            code, shots = cli(desktop, "screenshot", "--all", str(out / "shots"), "--pid", str(pid))
            s.close()

    assert len(names) == len(screens)
    assert before["Message"] and before["Alarm"] and before["AlarmActionAlarm"]
    for table in TABLES:
        assert after[table] == before[table], table
        assert reopened[table] == before[table], table
    # The text display uses the target's own system tag. An import that adds a tag with a name that
    # the target has gives it a name such as "SYS Bit On(1)".
    names_by_id = {row["TagID"]: row["TagName"] for row in map(json.loads, reopened["Tag"])}
    assert not [name for name in names_by_id.values() if name.endswith("(1)")]
    assert (number, len(found)) == (22, len(screens[2].objects))
    triggers = [
        (names_by_id.get(item["values"].get(TRIGGER_TAG)), item["values"].get(TRIGGER_STATE))
        for obj, item in zip(screens[2].objects, found, strict=True)
        if isinstance(obj, DynamicText)
    ]
    assert triggers == [("SYS Bit On", 1)]
    assert code == 0, shots
    assert {screen.title for screen in screens} < {e["screen"]["name"] for e in shots["screens"]}
