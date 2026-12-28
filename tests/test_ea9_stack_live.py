"""Live tests that C-more 9.03 and C-more Micro 4.51 keep the objects of a `stack`.

The tests run only with PYCMORE_LIVE=1, as tests/test_cli_live.py does.

For C-more 9.03, the screen is imported into a copy of fixture.cmpv. Then the test compares the objects in
the screen file of that project: their places, their order, their tags and their conditions.

For C-more Micro, EA1-PGM opens the project and saves it under a new name, and nothing may differ.

Both tests leave pictures in their folder. C-more's editor draws every object, also one whose condition is
false, so it shows the highest object of a stack. No test shows what a panel does.
"""

from __future__ import annotations

import shutil
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9._checks import with_bit_values
from pycmore.ea9._object import ProjectContents, StyledObject, Visibility
from pycmore.ea9.build import (
    PANEL_7IN,
    PANEL_EA3_4IN,
    button,
    lamp,
    panel,
    picture,
    row,
    screen,
    stack,
    when,
)
from pycmore.ea9.cmpv import convert_ea9
from pycmore.ea9.kinds import AnimationBitmap
from pycmore.ea9.micro import write_micro
from pycmore.ea9.project import write_ea9
from pycmore.tags import Tag, TagDataType
from tests import micro_candidates
from tests.test_cli_live import cli
from tests.test_cmore_runner import FIXTURES, cd, cr
from tests.test_ea9_images import bmp, header
from tests.test_ea9_messages_live import import_screens
from tests.test_ea9_project_live import (
    object_problems,
    project_rows,
    read_screen,
)

pytestmark = pytest.mark.cmore

TAGS = [
    Tag(name, TagDataType.DISCRETE)
    for name in ("Stack Run", "Stack Manual", "Stack Fault", "Stack Start", "Stack Stop")
] + [Tag("Stack Step", TagDataType.SIGNED_INT_16)]


def pump(name: str) -> None:
    lamp(name, tag="Stack Fault", role="danger", off="FAULT", visible="Stack Fault")
    lamp(name, tag="Stack Manual", role="warning", off="MANUAL", visible="Stack Manual")
    lamp(name, tag="Stack Run", on="RUN", off="STOP")


def two_lamps() -> None:
    healthy = when("Stack Fault", "==", 0)
    lamp("Pump 2", tag="Stack Fault", role="danger", off="FAULT", visible="Stack Fault")
    lamp("Pump 2", tag="Stack Run", on="RUN", off="STOP", visible=healthy)


def start_or_stop() -> None:
    button("Stop", tag="Stack Stop", role="stop", visible="Stack Run")
    button("Start", tag="Stack Start", role="start", visible=when("Stack Run", "==", 0))


def build_stacks(logo: Path) -> Any:
    """Return the `hmi` with three lamps, two lamps, two buttons, the steps and a picture in one spot each."""
    with panel(PANEL_7IN, tags=TAGS) as hmi, screen(51, "Stacks"):
        with row():
            with stack():
                pump("Pump 1")
            with stack():
                two_lamps()
            with stack():
                start_or_stop()
        with row():
            for other, comparison in ((">=", "<"), ("<=", ">"), ("!=", "=="), ("<", ">=")):
                with stack():
                    lamp("Step", tag="Stack Run", off="LOWER", visible=when("Stack Step", other, 5))
                    lamp(
                        "Step",
                        tag="Stack Run",
                        off="UPPER",
                        visible=when("Stack Step", comparison, 5),
                    )
        with row():
            with stack():
                picture(logo, width=160, visible=when("Stack Fault", "==", 0))
                lamp("Picture", tag="Stack Fault", visible="Stack Fault")
            with stack():
                lamp("Hidden", tag="Stack Manual", visible="Stack Manual")
                lamp("Hidden", tag="Stack Fault", visible="Stack Fault")
    return hmi


def test_an_import_keeps_the_places_the_order_and_the_conditions(tmp_path: Path) -> None:
    logo = tmp_path / "logo.bmp"
    logo.write_bytes(bmp(header(2, 2, 24) + bytes((0, 0, 200) * 2 + (0, 0)) * 2, 40))
    hmi = build_stacks(logo)
    hmi.save_preview(tmp_path / "preview")
    (page,) = hmi.screens
    source, converted = tmp_path / "stacks.eap9", tmp_path / "stacks.cmpv"
    write_ea9(source, hmi)
    out = tmp_path / "out"
    out.mkdir()
    target, merged = out / "target.cmpv", out / "merged.cmpv"
    shutil.copyfile(FIXTURES / "fixture.cmpv", target)
    owner = "live test of the stacks"
    with cd.CmoreLock(cd.default_lock_path(), owner) as lock:
        with cd.StartTurn(lock.path):
            convert_ea9(source, converted, timeout=cr.STEP_TIMEOUT)
        with cd.cmore_session(owner, held=lock) as (desktop, pid):
            s = cr.Session(desktop, pid, out, cr.Settings())
            s.start()
            s.open(target)
            import_screens(s, converted)
            # C-more writes the files of an imported screen when it saves the project.
            s.save_as(merged)
            s.close()
            s.open(merged)
            _, tags = project_rows(desktop, pid, out / "tables.json")
            assert desktop.temp_folder is not None
            (file,) = desktop.temp_folder.rglob("Scr51.kescr")
            number, found = read_screen(file.read_bytes())
            code, shots = cli(desktop, "screenshot", "--all", str(out / "shots"), "--pid", str(pid))
            s.close()

    assert code == 0, shots
    assert (number, len(found)) == (51, len(page.objects))
    known = {tag.tag_name: tag for tag in TAGS}
    problems = []
    for obj, item in zip(page.objects, found, strict=True):
        assert isinstance(obj, StyledObject)
        rect, values = obj.rect, item["values"]
        assert item["rect"] == (rect.x, rect.y, rect.right, rect.bottom), obj.name
        shown = with_bit_values(obj, known).visibility
        if shown.enabled:
            # C-more leaves out the condition "equal" and the value 1, because they are its defaults.
            condition = (values.get(0x3EB, 0), values.get(0x3EC, 1))
            assert values[0x3E9] is True, obj.name
            assert (tags[values[0x7D]], *condition) == (shown.tag, shown.condition, shown.value)
        else:
            assert 0x3E9 not in values, obj.name
        if not isinstance(obj, AnimationBitmap):
            fitted = replace(obj, visibility=Visibility()).fitted(ProjectContents(known, {51}))
            differ = object_problems(fitted, item, tags)
            problems += [text for text in differ if ": visibility." not in text]
    assert problems == []


def test_ea1_pgm_keeps_a_stack_of_two_lamps(tmp_path: Path) -> None:
    with panel(PANEL_EA3_4IN, tags=TAGS) as hmi, screen(1, "Stacks"), row():
        with stack():
            two_lamps()
        with stack():
            start_or_stop()
        with stack():
            for value, words in enumerate(("FILL", "HEAT", "MIX")):
                lamp("Step", tag="Stack Run", off=words, visible=when("Stack Step", "==", value))
    hmi.save_preview(tmp_path / "preview")
    written = tmp_path / "written.mgp"
    write_micro(written, hmi)
    result = cr.open_project(
        written, tmp_path / "out", save_as="saved.mgp", record=True, editor=cd.MICRO
    )
    assert result["status"] == "ok", result["error"]
    saved = (tmp_path / "out" / "saved.mgp").read_bytes()
    assert micro_candidates.differences(written.read_bytes(), saved) == []
