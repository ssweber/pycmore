"""Live test of the text sizes and the sound repeat counts that C-more 9.03 imports.

`write_messages_xls` and `pycmore push` refuse the other values. The test runs only with
PYCMORE_LIVE=1, as tests/test_cli_live.py does.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from pycmore.live._jet import JetDatabase
from pycmore.messages import write_messages_xls
from tests.message_candidates import build_range_messages
from tests.test_cmore_runner import cd, cr
from tests.test_undo_push_live import FIXTURE, open_project, session, working_database

pytestmark = pytest.mark.cmore


def test_cmore_imports_the_values_that_pycmore_accepts_and_refuses_the_others(
    tmp_path: Path,
) -> None:
    out = tmp_path / "out"
    out.mkdir()
    project, source = out / "message_limits.cmpv", out / "messages.xls"
    shutil.copyfile(FIXTURE, project)
    accepted, refused = build_range_messages()
    write_messages_xls(source, [*accepted, *refused], check_limits=False)
    with cd.cmore_session("live test of the message limits") as (desktop, pid):
        s = session(desktop, pid, out)
        open_project(s, project)
        outcome = cr.import_file(
            s, "import", cr.KINDS["messages"], source, False, out / "import_log.csv"
        )
        held = JetDatabase(working_database(desktop, pid)).query(
            "SELECT [MsgID], [TextSize], [SoundRepeat] FROM [Message] WHERE [MsgID] >= 100"
        )
        s.close()
    assert sorted(held.rows) == [(m.number, m.text_size, m.sound_repeat) for m in accepted]
    assert [(row["Message ID"], row["Message"]) for row in outcome["log"]] == [
        (str(m.number), f"{column} Data Range Error.")
        for m, column in zip(refused, ["TextSize"] * 2 + ["SoundRepeat"] * 4, strict=True)
    ]
