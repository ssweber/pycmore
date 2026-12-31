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
from pycmore.ea9._object import StyledObject, get_field
from pycmore.ea9._records import parse_project
from pycmore.ea9.kinds import CLASSES
from pycmore.ea9.micro import _head_to_write
from pycmore.live._hidden import is_class
from pycmore.screens import read_ea9, read_micro, write_ea9, write_micro

from . import editor_differences as found
from . import editor_objects as made
from . import editor_pairs as pairs
from . import editor_reasons as table
from .ea9_reports import whole_texts
from .editor_differences import Both
from .editor_reasons import Kind

PROGRAMS = pytest.mark.parametrize("micro", [False, True], ids=["ea9", "micro"])
WRITES_TAGS = pytest.mark.skipif(
    sys.platform != "win32", reason="Jet writes the tags of a project, and it runs only on Windows."
)
# Without these values, nobody would notice a wrong number that takes the place of the known one.
WITH_VALUES = {Kind.OPERATOR, Kind.NO_EFFECT, Kind.OFF}

_NOT_READ = "The project has no picture with this number"
_TWO_PICTURES = (
    rf"^on\.picture: {_NOT_READ}",
    rf"^off\.picture: {_NOT_READ}",
    r"on\.picture and off\.picture are None",
    "It has no effect, because there is no picture",
)
# While the trigger is off, C-more hides the text and leaves the frame. A condition of pycmore hides both.
_TRIGGER = "^TRIGGERTAGID: The text shows only while this trigger is true"
REFUSED: Mapping[bool, Mapping[str, Sequence[str]]] = {
    False: {"DynamicText": (_TRIGGER,)},
    # EA1-PGM loaded no picture on the hidden desktop, so its projects have none.
    True: {
        # Nobody chose a tag, so a press does nothing.
        "Recipe": ("tags is None",),
        "DynamicText": (_TRIGGER,),
        "MultiStateBitmap": (f"^pictures: {_NOT_READ}", "pictures is None"),
        "StaticBitmap": (f"^picture: {_NOT_READ}", "picture is None"),
        **dict.fromkeys(("DynamicBitmap", "BitmapButton"), _TWO_PICTURES),
    },
}
"""All that pycmore refuses in the projects of the editors: an object that nobody finished, or that would show something
wrong. The settings and the reasons of the losses match these patterns."""
NOTES: Mapping[bool, Mapping[tuple[str, str], str]] = {
    False: {
        ("LineTrendGraph", "DATATYPE"): "pycmore writes 2, for floating point.",
        ("ScreenSelector", "screens"): "It has no effect",
    },
    True: {
        ("LineTrendGraph", "DATATYPE"): "Only numbers below 0 look different",
        ("BarMeter", "OUTLINE"): "It has no effect",
        ("IncDecValue", "content.text"): "It has no effect",
        ("ScreenSelector", "screens"): "It has no effect",
        ("TextEntry", "longest_text"): "The panel cuts off the rest",
        ("DynamicText", "longest_text"): "The panel cuts off the rest",
    },
}
"""What a reader says about an object that pycmore writes again, by the type and the setting."""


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
@PROGRAMS
def test_a_reader_says_only_what_is_known(micro: bool) -> None:
    said = {
        (loss.kind, loss.setting): loss.reason
        for project in made.projects(micro)
        for loss in _read(project, micro)[0].losses
        if loss.note and loss.screen is not None
    }
    assert said.keys() == NOTES[micro].keys()
    for key, part in NOTES[micro].items():
        assert part in said[key]


@WRITES_TAGS
@PROGRAMS
def test_an_object_of_the_editor_stays_as_it_is(micro: bool, tmp_path: Path) -> None:
    """`table.REWRITTEN` has the reason for each setting that differs after a read and a write.

    A setting that the editor left out counts as its default. So the test also fails if a writer chooses another value
    for it, such as more digits.
    """
    rows, wrong, there = table.REWRITTEN[micro], [], set()
    for project in made.projects(micro):
        read, refused = _read(project, micro)
        entries = made.entries(project, micro)
        names = [type(obj).__name__ for obj in read.screens[0].objects][-len(entries) :]
        assert names == [found.type_of(entry) for entry in entries]
        old, target = made.fixture(project, micro), tmp_path / made.fixture(project, micro).name
        screens = [
            replace(
                screen,
                objects=tuple(o for o in screen.objects if type(o).__name__ not in refused),
            )
            for screen in read.screens
        ]
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            (write_micro if micro else write_ea9)(target, screens, read.tags)
            again = (read_micro if micro else read_ea9)(target)
        for screen, new in zip(screens, again.screens, strict=True):
            for obj, written in zip(screen.objects, new.objects, strict=True):
                assert isinstance(obj, StyledObject) and isinstance(written, StyledObject)
                assert written.rect == obj.rect and written.extra == obj.extra
                for prop in obj.SETTINGS:
                    value = get_field(obj, prop.path)
                    # None is a setting that the reader leaves to the writer. The values of the file follow below.
                    assert value is None or get_field(written, prop.path) == value, prop.path
        for number, records in found.objects(target, micro).items():
            by_name = {record.name: record for record in found.objects(old, micro)[number]}
            for record in records:
                name = found.NAMES.get(record.type_name, record.type_name)
                before = found.values_of(by_name[record.name], micro)
                after = found.values_of(record, micro)
                for setting in before.keys() | after.keys():
                    if before.get(setting) == after.get(setting):
                        continue
                    row = next((k for k in ((name, setting), ("", setting)) if k in rows), None)
                    if row is None:
                        wrong.append((name, setting, before.get(setting), after.get(setting)))
                    else:
                        there.add(row)
    assert not wrong, "\n".join(map(str, wrong))
    assert not rows.keys() - there


@WRITES_TAGS
@pytest.mark.parametrize("name", ["AnalogMeter", "BarMeter"])
def test_the_digits_and_the_scale_keep_their_own_decimals(name: str) -> None:
    """In the simulator of the EA9 editor, such an object showed 12.5 as 13 beside a scale with 20.00."""
    pair = pairs.variant(name, name, "F32", {"display.shown": True})
    assert not pair.losses
    paths = ("divisions.decimals", "display.fractional_digits", "display.total_digits")
    assert [get_field(pair.obj, path) for path in paths] == [2, 0, 5]


@WRITES_TAGS
def test_each_of_sixteen_buttons_has_a_text() -> None:
    selector: Any = pairs.variant("16", "RadioButton", "U16", {"button_count": 16}).obj
    assert selector.on_texts == tuple(f"On #{n}" for n in range(1, 17))
    assert selector.off_texts == tuple(f"Off #{n}" for n in range(1, 17))


@WRITES_TAGS
def test_a_qr_code_with_another_text_for_each_language_is_refused() -> None:
    """In the simulator of the EA9 editor, the code changed with the language."""
    texts = "\t".join(f"https://192.0.2.1/{n}" for n in range(9))
    (loss,) = pairs.variant("QR", "QR", None, {0x628B: texts, 0xE70A: None}).losses
    assert not loss.note and "It has a tab" in loss.reason


@WRITES_TAGS
@PROGRAMS
def test_a_script_shows_the_same_texts(micro: bool, tmp_path: Path) -> None:
    script = tmp_path / "old.py"
    assert main(["write-script", str(made.fixture("numbers", micro)), str(script)]) == 0
    code = script.read_text(encoding="utf-8")
    assert (
        code.count("""settings={"on_texts": ("On #1", "On #2\"""") == code.count("selector(") == 4
    )
    # C-more shows no name for a line of a trend without one.
    assert code.count(': ""}, limits=') == code.count("trend(") == len(made.NUMBERS)
    assert "Different in the old project: on_texts" not in code
    assert "Different in the old project: line_names" not in code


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


@WRITES_TAGS
def test_a_saved_project_can_be_written_again_and_warns_about_few_digits(tmp_path: Path) -> None:
    """The EA9 editor 6.80 saved the project, and the screens go back as `read_ea9` returned them."""
    old = read_ea9(made.fixture("numbers", False))
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        write_ea9(tmp_path / "again.eap9", old.screens, old.tags)
    said = whole_texts(caught)
    few = [text for text in said if " digits that its tag can have" in text]
    entry = next(text for text in few if "NumericEntry 'NumericEntry3'" in text)
    assert (
        "shows 5 of the 10 digits that its tag can have. Above 99999 or below -99999, the operator sees only the "
        "last 5 digits on an EA9 panel, and ##### on a CM5 panel. Pass total_digits=10 for the object, or make sure "
        "that the PLC never has a number above 99999 or below -99999."
    ) in entry
    wheel = next(text for text in few if "Thumbwheel 'Thumbwheel1'" in text)
    assert "Pass wheels=5 for the object" in wheel
    # An S16 and a U16 tag have no more than five digits.
    assert not [text for text in few if "NumericEntry1'" in text or "NumericEntry2'" in text]


def test_a_head_that_says_more_than_its_version_stays() -> None:
    """Nobody knows what such bytes mean, so the writer refuses the screen."""
    head = parse_project(made.fixture("numbers", False).read_bytes()).screens[0].head
    assert _head_to_write(head, micro=False) is None
    strange = head[:20] + b"\1" + head[21:]
    assert _head_to_write(strange, micro=False) == strange
    ours = head[:10] + b"\x34\x06" + head[12:]
    assert _head_to_write(ours, micro=False) == ours
