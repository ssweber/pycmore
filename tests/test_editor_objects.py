"""Compare the objects that the EA9 editor and C-more Micro make by themselves with those of pycmore.

An editor adds settings to an object that nobody asked for, such as the data type of a number. If pycmore leaves such a
setting out, a panel can show a wrong number. `devtools/editor_objects.py` made the projects, with one object for each
type and each type of tag. `tests/editor_reasons.py` has the reason for each difference.
"""

from __future__ import annotations

import re
import sys
import warnings
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path

import pytest

from pycmore.cli import main
from pycmore.ea9 import _micro
from pycmore.ea9.kinds import CLASSES
from pycmore.live._hidden import is_class
from pycmore.screens import read_ea9, read_micro, write_ea9, write_micro

from . import editor_differences as found
from . import editor_objects as made
from . import editor_reasons as table
from .editor_reasons import Kind, Reason

PROGRAMS = pytest.mark.parametrize("micro", [False, True], ids=["ea9", "micro"])
PROJECTS = pytest.mark.parametrize("project", made.PROJECTS)
WRITES_TAGS = pytest.mark.skipif(
    sys.platform != "win32", reason="Jet writes the tags of a project, and it runs only on Windows."
)
# Without these values, nobody would notice a wrong number that takes the place of the known one.
WITH_VALUES = {Kind.OPERATOR, Kind.NO_EFFECT, Kind.OFF}

REFUSED: Mapping[str, str] = {
    "RadioButton": "o(n|ff)_texts has 0 texts",
    "TriStateSwitch": "texts has 0 texts",
    "MultiStateIndicator": "texts is None|number_type is 0|No field can hold it",
    "Recipe": "tags is None",
    "LineTrendGraph": "C-more changes limits that this type cannot hold",
    "DynamicText": "The text shows only while this trigger is true",
    "AlarmMessage2": "is the button Reset Count",
    "QR": "It has a tab",
}
"""What pycmore cannot write again of an object that nobody finished, or of one that would show something wrong."""
PICTURES = {"MultiStateBitmap", "StaticBitmap", "AnimationBitmap", "DynamicBitmap", "BitmapButton"}
"""pycmore cannot write these again. In the EA9 editor, no transparent color is set. EA1-PGM loaded no picture on the
hidden desktop, so its projects have none."""
NO_PICTURE = "transparent color is not set|no picture"


@pytest.fixture(scope="module")
def differences(
    tmp_path_factory: pytest.TempPathFactory,
) -> dict[bool, list[found.Difference]]:
    """Return the differences in the two projects of the EA9 editor (False) and of C-more Micro (True)."""
    return {
        micro: [
            each
            for project in made.PROJECTS
            for each in found.differences(project, micro, tmp_path_factory.mktemp(project))
        ]
        for micro in (False, True)
    }


def _by_setting(
    differences: list[found.Difference],
) -> dict[tuple[str, str], dict[str, tuple[object, object]]]:
    """Return the values of each difference, for each type and setting and for each tag."""
    values: dict[tuple[str, str], dict[str, tuple[object, object]]] = defaultdict(dict)
    for each in differences:
        tag = each.tags[0] if each.tags else ""
        values[each.type_name, each.setting][tag] = each.editor, each.pycmore
    return values


def _wrong_values(row: Reason, values: Mapping[str, tuple[object, object]]) -> bool:
    if row.values is None:
        return False
    if isinstance(row.values, Mapping):
        return dict(row.values) != values
    return set(values.values()) != {row.values}


@WRITES_TAGS
@PROGRAMS
def test_each_difference_from_the_editor_has_a_reason(
    differences: dict[bool, list[found.Difference]], micro: bool
) -> None:
    problems = []
    for (name, setting), values in _by_setting(differences[micro]).items():
        row = table.reason(name, setting, micro)
        if row is None:
            problems.append(f"{name}, {setting}: no reason for {values}")
        elif _wrong_values(row, values):
            problems.append(f"{name}, {setting}: {values}, and the table has {row.values}")
    assert not problems, "\n".join(problems)


@WRITES_TAGS
def test_each_reason_has_a_difference(differences: dict[bool, list[found.Difference]]) -> None:
    there = {micro: {(d.type_name, d.setting) for d in each} for micro, each in differences.items()}
    assert not table.EA9.keys() - there[False]
    assert not table.MICRO.keys() - there[True]
    assert not table.BOTH.keys() - there[False] - there[True]
    settings = {setting for each in there.values() for _, setting in each}
    assert not table.EVERY_TYPE.keys() - settings
    assert not table.LOOKS - {setting.rpartition(".")[2] for setting in settings}


def test_a_row_has_values_if_the_operator_could_see_them() -> None:
    for rows in (table.EA9, table.MICRO, table.BOTH):
        for key, row in rows.items():
            assert row.values is not None or row.kind not in WITH_VALUES, key


@PROGRAMS
def test_the_editor_made_an_object_of_each_type(micro: bool) -> None:
    types = {
        found.type_of(entry)
        for project in made.PROJECTS
        for entry, _ in found.of_the_editor(project, micro)
    }
    known = _micro.TYPES if micro else CLASSES.keys() - {"GraphicIndicatorLight"}
    assert types == set(known)


@PROGRAMS
def test_each_number_object_has_each_type_of_tag(micro: bool) -> None:
    tags = defaultdict(set)
    for entry, _ in found.of_the_editor("numbers", micro):
        tags[found.type_of(entry)].add(entry.tags[0])
    for name in ("NumericEntry", "NumericDisplay", "IncDecValue", "AnalogMeter", "BarMeter"):
        assert tags[name] == set(made.NUMBERS), name


@WRITES_TAGS
@PROJECTS
@PROGRAMS
def test_pycmore_writes_what_the_editor_made(project: str, micro: bool, tmp_path: Path) -> None:
    """Only an unfinished object cannot be written again, and pycmore says why."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        read = (read_micro if micro else read_ea9)(made.fixture(project, micro))
    entries = made.entries(project, micro)
    names = [type(obj).__name__ for obj in read.screens[0].objects][-len(entries) :]
    assert names == [found.type_of(entry) for entry in entries]
    refused = defaultdict(set)
    for loss in read.losses:
        if not loss.note:
            refused[loss.kind].add(loss.reason)
    for name, reasons in refused.items():
        pattern = NO_PICTURE if name in PICTURES else REFUSED[name]
        assert any(re.search(pattern, reason) for reason in reasons), (name, reasons)
    kept = [obj for obj in read.screens[0].objects if type(obj).__name__ not in refused]
    assert len(kept) > 1
    target = tmp_path / made.fixture(project, micro).name
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        # write_ea9 refuses the head of a screen that the editor 6.80 saved.
        screens = [replace(screen, head=None) for screen in read.screens]
        screens[0] = replace(screens[0], objects=tuple(kept))
        (write_micro if micro else write_ea9)(target, screens, read.tags)
    again = found.objects(target, micro)[1]
    assert [obj.type_name for obj in again] == [
        obj.type_name
        for obj in found.objects(made.fixture(project, micro), micro)[1]
        if found.NAMES.get(obj.type_name, obj.type_name) not in refused
    ]


@PROGRAMS
def test_a_script_says_nothing_about_a_data_type_that_the_editor_left_out(
    micro: bool, tmp_path: Path
) -> None:
    """The up and down buttons of the editors count in the type of their tag, as those of pycmore do."""
    script = tmp_path / "old.py"
    assert main(["write-script", str(made.fixture("numbers", micro)), str(script)]) == 0
    code = script.read_text(encoding="utf-8")
    assert code.count("up_down(") == len(made.NUMBERS)
    assert "data_type" not in code


def test_a_list_of_c_more_micro_is_a_list() -> None:
    """`devtools/editor_objects.py` finds the Tag Name Database of C-more Micro by this class."""
    assert is_class("TListView", "syslistview32")
    assert not is_class("TEdit", "syslistview32")
