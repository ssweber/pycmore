"""Compare the objects that the EA9 editor and C-more Micro make by themselves with those of pycmore.

An editor adds settings to an object that nobody asked for, such as the data type of a number. If pycmore leaves such a
setting out, a panel can show a wrong number. `devtools/editor_objects.py` made the projects, with one object for each
type and each type of tag. `tests/editor_reasons.py` has the reason for each difference.

The plain project of pycmore has tags, so most of these tests run only on Windows.
"""

from __future__ import annotations

import re
import sys
import warnings
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.cli import main
from pycmore.ea9 import _micro
from pycmore.ea9.kinds import CLASSES
from pycmore.live._hidden import is_class
from pycmore.screens import read_ea9, read_micro, write_ea9, write_micro

from . import editor_differences as found
from . import editor_objects as made
from . import editor_reasons as table
from .editor_differences import Both
from .editor_reasons import Kind

PROGRAMS = pytest.mark.parametrize("micro", [False, True], ids=["ea9", "micro"])
PROJECTS = pytest.mark.parametrize(
    ("project", "micro"),
    [(project, micro) for micro in (False, True) for project in made.projects(micro)],
)
WRITES_TAGS = pytest.mark.skipif(
    sys.platform != "win32", reason="Jet writes the tags of a project, and it runs only on Windows."
)
# Without these values, nobody would notice a wrong number that takes the place of the known one.
WITH_VALUES = {Kind.OPERATOR, Kind.NO_EFFECT, Kind.OFF}

_NO_COLOR = r"transparent(\[0\])? is True, and the transparent color is not set"
_NOT_READ = "The project has no picture with this number"
_TWO_PICTURES = (
    rf"^on\.picture: {_NOT_READ}",
    rf"^off\.picture: {_NOT_READ}",
    r"on\.picture and off\.picture are None",
    "It has no effect, because there is no picture",
)
_BUTTON_TEXTS = ("on_texts has 0 texts", "off_texts has 0 texts")
_TRIGGER = "^TRIGGERTAGID: The text shows only while this trigger is true"
REFUSED: Mapping[bool, Mapping[str, Sequence[str]]] = {
    False: {
        "RadioButton": _BUTTON_TEXTS,
        "MultiStateIndicator": (
            "^texts: No field can hold it",
            "texts is None",
            "number_type is 0. Pass 1",
        ),
        "LineTrendGraph": ("^DATATYPE: C-more changes limits that this type cannot hold",),
        "DynamicText": (_TRIGGER,),
        "AlarmMessage2": (r"\[8\] is the button Reset Count",),
        "QR": ("text is .* It has a tab",),
        **dict.fromkeys(("MultiStateBitmap", "AnimationBitmap"), (_NO_COLOR,)),
        **dict.fromkeys(
            ("DynamicBitmap", "BitmapButton"), (rf"on\.{_NO_COLOR}", rf"off\.{_NO_COLOR}")
        ),
    },
    # EA1-PGM loaded no picture on the hidden desktop, so its projects have none.
    True: {
        "RadioButton": _BUTTON_TEXTS,
        "TriStateSwitch": (r"\btexts has 0 texts",),
        "Recipe": ("tags is None",),
        "DynamicText": (_TRIGGER,),
        "MultiStateBitmap": (f"^pictures: {_NOT_READ}", "pictures is None"),
        "StaticBitmap": (f"^picture: {_NOT_READ}", "picture is None"),
        **dict.fromkeys(("DynamicBitmap", "BitmapButton"), _TWO_PICTURES),
    },
}
"""All that pycmore refuses in the projects of the editors: an object that nobody finished, or that would show something
wrong. The settings and the reasons of the losses match these patterns."""


@pytest.fixture(scope="module")
def objects(tmp_path_factory: pytest.TempPathFactory) -> dict[bool, list[Both]]:
    """Return the objects of the EA9 editor (False) and of C-more Micro (True), each with that of pycmore."""
    return {
        micro: [
            obj
            for project in made.projects(micro)
            for obj in found.both(project, micro, tmp_path_factory.mktemp(project))
        ]
        for micro in (False, True)
    }


@WRITES_TAGS
@PROGRAMS
def test_each_difference_from_the_editor_has_a_reason(
    objects: dict[bool, list[Both]], micro: bool
) -> None:
    assert not table.problems(objects[micro], micro)


def _changed(objects: list[Both], change: str, value: object, tag: str | None) -> list[Both]:
    """Return *objects* as if pycmore wrote *value* for the type and setting *change*, for *tag* or for all tags."""
    name, _, setting = change.partition(" ")
    result = []
    for obj in objects:
        if obj.type_name == name and tag in (None, obj.tag):
            assert obj.pycmore[setting] != value
            obj = replace(obj, pycmore={**obj.pycmore, setting: value})
        result.append(obj)
    assert result != objects
    return result


@WRITES_TAGS
@pytest.mark.parametrize("tag", [None, "S16", "F32"])
@pytest.mark.parametrize(
    ("change", "value", "micro"),
    [
        *[("LineTrendGraph DATATYPE", 1, micro) for micro in (False, True)],
        *[("Recipe data_types", ((0, 3),), micro) for micro in (False, True)],
        ("IncDecValue rollover", True, False),
        ("LineTrendGraph points", 10, False),
        ("LineTrendGraph stored_points", 11, True),
        ("LineTrendGraph interval", 60, True),
        ("LineTrendGraph decimals", 2, False),
    ],
)
def test_a_wrong_value_for_one_type_of_tag_is_a_problem(
    objects: dict[bool, list[Both]], change: str, value: object, micro: bool, tag: str | None
) -> None:
    """In most cases, pycmore then writes what the editor writes. So a difference is missing."""
    (problem, *others) = table.problems(_changed(objects[micro], change, value, tag), micro)
    assert problem.startswith(change.split()[0]) and change.split()[1] in problem
    assert not others or tag is None


@WRITES_TAGS
@pytest.mark.parametrize(
    ("change", "value", "micro"),
    [
        # A toggle, which can leave a motor on.
        *[("PushButton action", 0, micro) for micro in (False, True)],
        # A white lamp, and a lamp with the same color for both states.
        *[("IndicatorLight on.back_color", color, m) for color in (15, 12) for m in (False, True)],
        ("IndicatorLight off.back_color", 90, False),
        ("IndicatorButton on.back_color", 12, True),
        ("TriStateSwitch on.back_color", 12, True),
        ("RadioButton off.back_color", 4, False),
        ("ValveIndicator back_colors", ((0, 15), (1, 15), (2, 15)), False),
        ("AlarmMessage2 active.back_color", 14, False),
        ("AlarmMessage2 inactive.text_color", 14, False),
        ("AlarmMessage2 buttons.each", None, False),
        # A lamp and a switch that say OFF while they are on, and a valve that says CLOSED while it is open.
        *[("IndicatorLight on.text", "\t".join(["OFF"] * 9), micro) for micro in (False, True)],
        ("Switch on.text", "\t".join(["OFF"] * 9), False),
        (
            "ValveIndicator texts",
            tuple((n, "\t".join([t] * 9)) for n, t in enumerate(("CLOSED", "OPEN", "MOVING"))),
            False,
        ),
    ],
)
def test_a_wrong_value_that_an_operator_sees_is_a_problem(
    objects: dict[bool, list[Both]], change: str, value: object, micro: bool
) -> None:
    assert table.problems(_changed(objects[micro], change, value, None), micro)


@WRITES_TAGS
def test_two_states_with_the_same_color_are_a_problem(objects: dict[bool, list[Both]]) -> None:
    """The colors must differ also after somebody has written the new ones into the table."""
    for name, settings in table.DIFFERENT_COLORS.items():
        for micro in (False, True):
            for obj in (obj for obj in objects[micro] if obj.type_name == name):
                first = obj.pycmore[settings[0]]
                same: Any = tuple((n, 4) for n, _ in first) if isinstance(first, tuple) else first
                changed = replace(obj, pycmore={**obj.pycmore, **dict.fromkeys(settings, same)})
                found_ = table.problems([changed], micro)
                assert any("two states have the same color" in each for each in found_), name


@WRITES_TAGS
def test_each_reason_has_a_difference(objects: dict[bool, list[Both]]) -> None:
    """`problems` checks the rows of one type. These are the rows for every type."""
    settings = {
        setting
        for micro, each in objects.items()
        for obj in each
        for setting in obj.differences()
        if (obj.type_name, setting) not in {**table.BOTH, **(table.MICRO if micro else table.EA9)}
    }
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
        for project in made.projects(micro)
        for entry, _ in found.of_the_editor(project, micro)
    }
    known = _micro.TYPES if micro else CLASSES.keys() - {"GraphicIndicatorLight"}
    assert types == set(known)


@PROGRAMS
def test_each_number_object_has_each_type_of_tag(micro: bool) -> None:
    tags = defaultdict(set)
    for project in {"numbers", "recipes"} & set(made.projects(micro)):
        for entry, _ in found.of_the_editor(project, micro):
            tags[found.type_of(entry)].add(entry.tags[0])
    entries = ("NumericEntry", "NumericDisplay", "IncDecValue")
    for name in (*entries, "AnalogMeter", "BarMeter", "LineTrendGraph", "Recipe"):
        assert tags[name] == set(made.NUMBERS), name


def _read(project: str, micro: bool) -> tuple[Any, dict[str, list[str]]]:
    """Return the project of the editor, and the setting and the reason of each loss for each type."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        read = (read_micro if micro else read_ea9)(made.fixture(project, micro))
    refused = defaultdict(list)
    for loss in read.losses:
        if not loss.note:
            refused[loss.kind].append(f"{loss.setting or ''}: {loss.reason}")
    return read, refused


@WRITES_TAGS
@PROGRAMS
def test_pycmore_refuses_only_what_is_known(micro: bool) -> None:
    refused = defaultdict(list)
    for project in made.projects(micro):
        for name, reasons in _read(project, micro)[1].items():
            refused[name] += reasons
    assert refused.keys() == REFUSED[micro].keys()
    for name, patterns in REFUSED[micro].items():
        for reason in refused[name]:
            assert any(re.search(pattern, reason) for pattern in patterns), (name, reason)
        for pattern in patterns:
            assert any(re.search(pattern, reason) for reason in refused[name]), (name, pattern)


@WRITES_TAGS
@PROJECTS
def test_pycmore_writes_what_the_editor_made(project: str, micro: bool, tmp_path: Path) -> None:
    """`REFUSED` has the types that pycmore cannot write again."""
    read, refused = _read(project, micro)
    entries = made.entries(project, micro)
    names = [type(obj).__name__ for obj in read.screens[0].objects][-len(entries) :]
    assert names == [found.type_of(entry) for entry in entries]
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


@WRITES_TAGS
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
