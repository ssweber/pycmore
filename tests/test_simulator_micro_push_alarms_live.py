"""Live test of `pycmore push --alarms`, from an edit of `alarms.json` to the simulator of C-more Micro 4.51.

    PYCMORE_LIVE=1 uv run pytest tests/test_simulator_micro_push_alarms_live.py

EA1-PGM saves a project that pycmore wrote. The commands pull its alarms, compare them and push the edited ones. Then the
same EA1-PGM opens the file and starts its simulator, where buttons set the tags of the alarms.

`tests/test_simulator_micro_alarms_live.py` says how a picture shows an alarm. No panel has shown these results.
"""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import cmore_simulator as cs  # noqa: E402
from simulator_programs import T4CL  # noqa: E402

from pycmore import Tag, TagDataType  # noqa: E402
from pycmore.cli import EXIT_OK, Env, main  # noqa: E402
from pycmore.ea9.micro import read_micro  # noqa: E402
from pycmore.screens import (  # noqa: E402
    PANEL_EA3_4IN,
    PLANT_LIGHT,
    MicroAlarm,
    Panel,
    Screen,
    column,
    grid,
    recipe_button,
    row,
    text,
    when,
    write_micro,
)
from tests.simulator_micro_project import _BANNER, STATES_OF_ALARMS  # noqa: E402
from tests.test_micro_alarms_live import NoPrograms  # noqa: E402
from tests.test_simulator_micro_alarms_live import NOTHING, _press, _same, _seen  # noqa: E402

pytestmark = pytest.mark.cmore

TAGS = [
    *(Tag(name, TagDataType.DISCRETE) for name in ("PUMP", "DOOR", "FILTER", "COOLER")),
    Tag("LEVEL", TagDataType.UNSIGNED_INT_16),
]
OLD = (
    MicroAlarm("Pump fault", when("PUMP", "==", 1)),
    MicroAlarm("Door open", when("DOOR", "==", 1), ("red", "normal")),
    MicroAlarm("Tank level", when("LEVEL", ">=", 90), "yellow"),
    MicroAlarm("Filter old", when("FILTER", "==", 1), "purple"),
)
# The screen shows each text of the pushed alarms, to compare it with the text at the top.
TEXTS = ("Door open", "Cooler off", "Pump 1 stopped", "Tank level")
SILENT = {"PUMP": 0, "DOOR": 0, "FILTER": 0, "COOLER": 0, "LEVEL": 50}
BUTTONS: dict[str, dict[str, int]] = {
    "Silent": {},
    "Pump": {"PUMP": 1},
    "Door, pump": {"DOOR": 1, "PUMP": 1},
    "Filter": {"FILTER": 1},
    "Cooler": {"COOLER": 1},
    "Level 95": {"LEVEL": 95},
    "Level 5": {"LEVEL": 5},
}


def _panel() -> Any:
    with (
        Panel(PANEL_EA3_4IN, PLANT_LIGHT, tags=TAGS) as hmi,
        Screen(1, STATES_OF_ALARMS, title_bar=False),
        column(gap=4),
    ):
        with grid(2, gap=4):
            for words in TEXTS:
                text(words, name=f"Same {words}", font=_BANNER, width=230, height=36)
        with grid(4, gap=4):
            for label, values in BUTTONS.items():
                recipe_button(label, values=SILENT | values, width=112, height=60)
            with row(gap=4):
                cs.marks("FILTER", 1)
                cs.marks("LEVEL", 95)
    return hmi


def _edit(file: Path) -> None:
    """Edit `alarms.json` as a user does.

    Change a text and its color, change a condition, remove an alarm, add one and change the order.
    """
    content = json.loads(file.read_text(encoding="utf-8"))
    pump, door, tank, _filter = content["alarms"]
    pump |= {"text": "Pump 1 stopped", "backlight": "green"}
    tank["condition"] = ["LEVEL", "<=", 10]
    cooler = {"text": "Cooler off", "condition": ["COOLER", "==", 1], "backlight": "blue"}
    content["alarms"] = [door, cooler, pump, tank]
    file.write_text(json.dumps(content, indent=2), encoding="utf-8")


def _pycmore(folder: Path, *argv: str) -> dict[str, Any]:
    """Run a command that must succeed, and return its JSON output.

    The user can have C-more Micro open, and the command would then refuse. So the command gets `NoPrograms`, a fake
    that reports no program. `tests/test_micro_alarms_guard_live.py` tests the refusal.
    """
    out = io.StringIO()
    code = main([*argv, "--json"], Env(system=lambda: NoPrograms(folder), out=out))
    assert code == EXIT_OK, out.getvalue()
    return json.loads(out.getvalue())


def _push_edited_alarms(folder: Path, project: Path) -> None:
    workspace = str(folder / "workspace")
    _pycmore(folder, "pull", workspace, "--alarms", str(project))
    _edit(folder / "workspace" / "alarms.json")
    before = project.read_bytes()
    diff = _pycmore(folder, "diff", workspace, "--alarms")
    assert diff["changes"] and project.read_bytes() == before
    push = _pycmore(folder, "push", workspace, "--alarms")
    assert push["written"] and push["changes"] == diff["changes"]
    assert Path(push["backup"]).read_bytes() == before
    assert _pycmore(folder, "diff", workspace, "--alarms")["changes"] == []


def test_the_simulator_shows_the_pushed_alarms_and_not_the_old_ones(tmp_path: Path) -> None:
    hmi = _panel()
    written, project = tmp_path / "written.mgp", tmp_path / "line3.mgp"
    write_micro(written, hmi, alarms=OLD)

    def open_pushed(session: Any) -> None:
        session.open(written)
        session.save_as(project)
        session.close()
        assert read_micro(project).alarms == OLD
        _push_edited_alarms(tmp_path, project)
        session.open(project)

    with cs.simulate(open_pushed, hmi.screens, TAGS, tmp_path, program=T4CL) as sim:
        _press(sim, "Silent")
        words = {each: _same(sim, each) for each in TEXTS}
        assert len({NOTHING, *words.values()}) == len(TEXTS) + 1
        seen = {}
        for button in BUTTONS:
            _press(sim, button)
            seen[button] = _seen(sim, 4)
            # No alarm shows for these two, so the marks prove that the press set the tag.
            if button == "Filter":
                assert sim.value("FILTER") == 1
            if button == "Level 95":
                assert sim.value("LEVEL") == 95
    assert seen == {
        "Silent": ({"normal"}, {NOTHING}),
        # The text and the color are the pushed ones.
        "Pump": ({"green"}, {NOTHING, words["Pump 1 stopped"]}),
        # The pump was the first alarm before the push.
        "Door, pump": ({"red", "normal"}, {NOTHING, words["Door open"]}),
        "Filter": ({"normal"}, {NOTHING}),
        "Cooler": ({"blue"}, {NOTHING, words["Cooler off"]}),
        # The old condition was >= 90.
        "Level 95": ({"normal"}, {NOTHING}),
        "Level 5": ({"yellow"}, {NOTHING, words["Tank level"]}),
    }
