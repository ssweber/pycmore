"""Live test that C-more 9.03 keeps every text of a `text_display` and both tags of a `selector` with `off=`.

The test runs only with PYCMORE_LIVE=1, as tests/test_cli_live.py does. It converts the screens with
`convert_ea9` and imports them into a copy of fixture.cmpv. Then it saves that project, opens it again and
reads its screen file.

C-more's editor shows only the text for the number 0, or the last one. So the numbers and the colors come from
the screen file. `tests/test_simulator_live.py` shows what an operator sees.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from pycmore.ea9._palette import PALETTE
from pycmore.ea9.cmpv import convert_ea9
from pycmore.ea9.kinds import MultiStateIndicator
from pycmore.ea9.kinds.selectors import TriStateSwitch
from pycmore.screens import (
    PANEL_7IN,
    LayoutWarning,
    grid,
    panel,
    screen,
    selector,
    text_display,
    write_ea9,
)
from pycmore.tags import Tag, TagDataType
from tests.test_cmore_runner import FIXTURES, cd, cr
from tests.test_ea9_messages_live import import_screens
from tests.test_ea9_project_live import project_rows, read_screen

pytestmark = pytest.mark.cmore

TAG, NUMBERS, TEXT_COLORS, BACK_COLORS, TAGS = 0x65, 0x548, 0x10E, 0x10F, 0x975
STEP = Tag("State Step", TagDataType.SIGNED_INT_16)
WIDE = Tag("State Wide", TagDataType.UNSIGNED_INT_32)
HAND, AUTO = (Tag(f"State {name}", TagDataType.DISCRETE) for name in ("Hand", "Auto"))


def build_states():
    """Return the `hmi` with the screen of the test."""
    # Only the text of 499 characters does not fit.
    warns = pytest.warns(LayoutWarning, match="cuts off the text 'MM MM")
    with warns, panel(PANEL_7IN) as hmi, screen(41, "States"), grid(3):
        for first, role in enumerate(("info", "warning", "danger")):
            states = {0: f"Zero {role}", -7: "Minus seven", 300 + first: "Many"}
            text_display(
                f"Step {first}", tag=STEP, states=states, roles={0: role, -7: "danger"}, width=244
            )
        text_display("Not 0", tag=STEP, states={1: "One", 2: "Two"}, width=244)
        text_display("Wide", tag=WIDE, states={0: "Zero", 4_000_000_000: "Most"}, width=244)
        text_display("All", tag=STEP, states={n: f"Text {n}" for n in range(255)}, width=244)
        selector("Pump", tags={HAND: "Hand", AUTO: "Auto"}, off="Off", width=244)
        text_display("Long", tag=STEP, states={1: "MM " * 166 + "M", 2: "Two"}, width=244)
    return hmi


def test_an_import_keeps_every_state_and_both_tags(tmp_path: Path) -> None:
    hmi = build_states()
    source, converted = tmp_path / "states.eap9", tmp_path / "states.cmpv"
    write_ea9(source, hmi)
    out = tmp_path / "out"
    out.mkdir()
    target = out / "target.cmpv"
    shutil.copyfile(FIXTURES / "fixture.cmpv", target)
    owner = "live test of the states of a text_display"
    with cd.CmoreLock(cd.default_lock_path(), owner) as lock:
        with cd.StartTurn(lock.path):
            convert_ea9(source, converted, timeout=cr.STEP_TIMEOUT)
        with cd.cmore_session(owner, held=lock) as (desktop, pid):
            s = cr.Session(desktop, pid, out, cr.Settings())
            s.start()
            s.open(target)
            import_screens(s, converted)
            # C-more writes the files of the imported screens when it saves the project.
            s.save_as(saved := out / "saved.cmpv")
            s.close()
            s.open(saved)
            _, names = project_rows(desktop, pid, out / "tables.json")
            assert desktop.temp_folder is not None
            files = {p.name: p.read_bytes() for p in desktop.temp_folder.rglob("Scr*.kescr")}
            s.close()

    (page,) = hmi.screens
    number, found = read_screen(files["Scr41.kescr"])
    assert (number, len(found)) == (41, len(page.objects))
    compared = set()
    for obj, item in zip(page.objects, found, strict=True):
        values = item["values"]
        if isinstance(obj, TriStateSwitch):
            # An `.eap9` file has them at 1 and 2.
            assert {n: names[tag] for n, tag in values[TAGS].items()} == {
                0: HAND.tag_name,
                1: AUTO.tag_name,
            }
        elif isinstance(obj, MultiStateIndicator):
            assert names[values[TAG]] == obj.tag
            assert obj.numbers is not None
            # The file has 32 bits without a sign for each number. It leaves out a 0, also for black.
            stored = values[NUMBERS]
            assert set(stored) <= set(range(len(obj.numbers)))
            numbers = [stored.get(n, 0) for n in range(len(obj.numbers))]
            if obj.tag == STEP.tag_name:
                numbers = [n - 2**32 if n >= 2**31 else n for n in numbers]
            assert tuple(numbers) == obj.numbers, obj.name
            for key, colors in ((TEXT_COLORS, obj.text_colors), (BACK_COLORS, obj.back_colors)):
                found_colors = values.get(key, {})  # It leaves out an array with only black.
                shown = [f"{found_colors.get(n, 0) & 0xFFFFFF:06x}" for n in range(len(numbers))]
                assert shown == [PALETTE[color] for color in colors or ()], obj.name
        else:
            continue
        compared.add(type(obj))
    assert compared == {TriStateSwitch, MultiStateIndicator}
