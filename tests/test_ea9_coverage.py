"""Tests of devtools/ea9_coverage.py with projects that the tests build. They need no editor."""

from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path

import pytest

from pycmore.ea9._records import (
    ObjectRecord,
    ProjectRecord,
    Property,
    format_project,
    parse_project,
)
from pycmore.ea9.project import _BASE

DEVTOOLS = Path(__file__).resolve().parents[1] / "devtools"
sys.path.insert(0, str(DEVTOOLS))

import ea9_coverage as ec  # noqa: E402

NAME = 0x61F6
HIDE = 0x11FF  # A setting that no dataclass has a field for.
DISPLAYFRAME = 0x11F9
VISIBLE = 0x13E9
KEYPAD = 0x36C9
TAG = 0x3065
FRAME = 0x21FB


def obj(type_name: str, *properties: Property, children: tuple | None = None) -> ObjectRecord:
    name = Property(NAME, "Secret name")
    return ObjectRecord(type_name, (0, 0, 10, 10), (name, *properties), children)


def project(*screens: tuple[ObjectRecord, ...]) -> ProjectRecord:
    base = parse_project(gzip.decompress(_BASE.read_bytes()))
    blank = base.screens[0]
    pages = tuple(
        type(blank)(blank.head, n, "Secret title", "", blank.settings, objects)
        for n, objects in enumerate(screens, 1)
    )
    return ProjectRecord(base.sections, pages)


def counted(name: str, **types: int) -> ec.Project:
    return ec.read_counts(name, json.dumps({"p": types}), set(types))[0]


def test_an_object_with_a_field_for_each_property_is_complete() -> None:
    record = obj("PushButton", Property(TAG, 60000), Property(FRAME, 1))
    read = ec.read_project("p", project((record,)))
    assert read.objects == (ec.ObjectUse("PushButton"),)


def test_a_gap_is_a_property_with_no_field_or_with_a_value_that_the_field_cannot_hold() -> None:
    record = obj("PushButton", Property(HIDE, True), Property(FRAME, 200))
    read = ec.read_project("p", project((record,)))
    assert read.objects[0].gaps == (
        ("PushButton", HIDE, False),
        ("PushButton", FRAME, True),
    )


def test_a_field_that_is_false_covers_a_property_that_is_false() -> None:
    read = ec.read_project("p", project((obj("PushButton", Property(VISIBLE, False)),)))
    assert read.objects[0].gaps == ()


def test_displayframe_is_no_gap() -> None:
    read = ec.read_project("p", project((obj("PushButton", Property(DISPLAYFRAME, True)),)))
    assert read.objects[0].gaps == ()


def test_an_object_that_no_dataclass_holds_is_not_complete() -> None:
    no_name = ObjectRecord("PushButton", (0, 0, 10, 10), (), None)
    properties = (Property(NAME, "Secret name"), Property(FRAME, 1))
    reversed_rect = ObjectRecord("PushButton", (10, 10, 0, 0), properties, None)
    read = ec.read_project(
        "p", project((no_name, reversed_rect, obj("PushButton"), obj("Triangle")))
    )
    raw = ec.ObjectUse("PushButton", raw=True)
    assert read.objects == (raw, raw, ec.ObjectUse("PushButton"), ec.ObjectUse("Triangle"))
    lines = ec.report([read], {}).splitlines()
    (complete,) = [line for line in lines if line.startswith("Every property has a field")]
    assert complete.split()[5] == "25.0%"
    assert not [line for line in lines if line.startswith("Settings to add next")]
    at = lines.index("Objects with a name, a rectangle or a number of digits that no field holds")
    assert lines[at + 1].split() == ["PushButton", "50.0%"]


def test_the_objects_in_a_group_count() -> None:
    group = obj("Group", children=(obj("PushButton"), obj("Group", children=(obj("Triangle"),))))
    read = ec.read_project("p", project((group,)))
    assert [use.type_name for use in read.objects] == ["Group", "PushButton", "Group", "Triangle"]


def test_each_project_counts_the_same() -> None:
    large, small = counted("a", PushButton=99, Triangle=1), counted("b", Triangle=1)
    text = ec.report([large, small], {})
    assert "The type is supported           49.5%" in text
    assert "Every property has a field" not in text


def test_a_screen_is_complete_if_all_its_objects_are() -> None:
    good, bad = obj("PushButton"), obj("Triangle")
    read = ec.read_project("p", project((good,), (good, bad), (good, good), (bad,)))
    lines = ec.report([read], {}).splitlines()
    (line,) = [line for line in lines if line.startswith("The type is supported")]
    assert line.split()[-5:] == ["66.7%", "50.0%", "0", "of", "1"]


def test_the_next_types_are_in_the_order_of_what_they_add() -> None:
    projects = [counted("a", PushButton=1, Triangle=3), counted("b", Triangle=1, Cube=1, Frame=2)]
    steps = ec.next_types(projects, {"PushButton"})
    assert [(s.type_name, round(s.share, 3), s.whole) for s in steps] == [
        ("Triangle", 0.625, 1),
        ("Frame", 0.875, 1),
        ("Cube", 1.0, 2),
    ]


def test_the_report_marks_each_goal_once() -> None:
    projects = [counted("a", PushButton=70, Triangle=26, Cube=3, Frame=1)]
    lines = ec.report(projects, {}).splitlines()
    assert [line.split("%", 1)[1].split()[1:] for line in lines if "reached" in line] == [
        ["80%,", "95%", "reached"],
        ["99%", "reached"],
    ]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("{", "is not valid JSON"),
        ("[]", "pass {"),
        ('{"Secret": 3}', "project 1: pass the number"),
        ('{"Secret": {}}', "project 1: pass the number"),
        ('{"Secret": {"Triangle": 1, "Hidden": 1}}', "entry 2 is not the name"),
        ('{"Secret": {"Triangle": true}}', "entry 1 must be 1 or more"),
        ('{"Secret": {"Triangle": 0}}', "entry 1 must be 1 or more"),
    ],
)
def test_a_wrong_file_of_counts_is_refused_without_its_names(text: str, message: str) -> None:
    with pytest.raises(ValueError, match="counts.json") as error:
        ec.read_counts("counts.json", text, {"Triangle"})
    assert message in str(error.value)
    assert "Secret" not in str(error.value) and "Hidden" not in str(error.value)


def test_the_output_names_files_as_given_and_has_no_text_of_a_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    folder = tmp_path / "folder"
    folder.mkdir()
    data = format_project(project((obj("PushButton", Property(HIDE, True)),)))
    (folder / "Private.eap9").write_bytes(data)
    (folder / "notes.txt").write_text("no project")
    (tmp_path / "given.eap9").write_bytes(data)
    (tmp_path / "broken.eap9").write_bytes(b"Secret")
    (tmp_path / "counts.json").write_text('{"Private": {"Switch": 2}}')

    code = ec.main(["folder", "given.eap9", "broken.eap9", "gone.eap9", "--counts", "counts.json"])
    done = capsys.readouterr()

    assert code == 1
    assert "PushButton 0x11ff HIDE" in done.out
    projects = done.out.split("  project\n")[1].splitlines()
    assert [line.split("%")[-1].split("-")[-1].strip() for line in projects] == [
        "folder, file 1",
        "given.eap9",
        "counts.json, project 1",
    ]
    assert "broken.eap9 is not an .eap9 file" in done.err
    assert "Could not read gone.eap9" in done.err
    for private in ("Secret", "Private", str(tmp_path)):
        assert private not in done.out + done.err


def test_no_project_is_an_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert ec.main([str(tmp_path)]) == 2
    assert "no project to measure" in capsys.readouterr().err


@pytest.mark.skipif(not ec.SAMPLES.is_dir(), reason="needs the samples of the EA9 editor")
def test_the_samples_are_the_default(capsys: pytest.CaptureFixture[str]) -> None:
    assert ec.main([]) == 0
    assert capsys.readouterr().out.startswith("9 projects with 342 objects.")
