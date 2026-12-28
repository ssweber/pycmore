"""Test the lines of `write_script` that make the PLCs and the tags of an old project."""

from __future__ import annotations

import sys
import warnings
from collections.abc import Collection, Iterable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore import Device, Tag
from pycmore.ea9._code import broken
from pycmore.ea9._script import made_script
from pycmore.ea9._tag_code import MOST_LINES, TagCode, tag_code
from pycmore.ea9.micro import ScreenProject, read_micro, write_micro
from pycmore.ea9.read import read_ea9
from pycmore.screens import (
    PANEL_7IN,
    PANEL_EA3_6IN,
    LayoutWarning,
    lamp,
    numeric_display,
    panel,
    row,
    screen,
    write_ea9,
)

pytest.importorskip("pyclickplc")

PRESS = Device("click", "PRESS", ip="192.0.2.10")
OVEN = Device("click serial", "OVEN", station=3)
KOYO = Device(5, "KOYO")


def _code(
    tags: Iterable[Tag], used: Collection[str] | None = None, taken: Collection[str] = ()
) -> TagCode:
    known = {tag.tag_name: tag for tag in tags}
    made = tag_code(known, known if used is None else used, "OLD", taken)
    # `made_script` breaks the long lines like this.
    return replace(made, text="\n".join(map(broken, made.text.split("\n"))))


def _run(made: TagCode, tags: Iterable[Tag]) -> dict[str, Tag]:
    """Run the code as the script does. Return its tags by name, and compare them with `made.tags`."""
    names: dict[str, Any] = {
        "Device": Device,
        "Tag": Tag,
        "replace": replace,
        "OLD": {tag.tag_name: tag for tag in tags},
    }
    exec(made.text, names)
    found = names["tags"]
    found = found if isinstance(found, dict) else {tag.tag_name: tag for tag in found}
    assert found == made.tags
    return found


def test_one_plc() -> None:
    tags = [
        PRESS.tag("Run", "C1"),
        PRESS.tag("Speed", "DS1", "BCD_int_16"),
        PRESS.tag("Batch", "TXT1", data_count=8),
        Tag("Page", "Discrete"),
        Tag("Name", "Ascii_String", data_count=20),
    ]
    made = _code(tags)
    assert (
        made.text
        == """\
# The last line names your project with workspace=. An import keeps the
# address that each PLC has there.
plc = Device("click", "PRESS", ip="192.0.2.10")
tags = [
    plc.tag("Run", "C1"),
    plc.tag("Speed", "DS1", "BCD_int_16"),
    plc.tag("Batch", "TXT1", data_count=8),
    Tag("Page", "Discrete"),
    Tag("Name", "Ascii_String", data_count=20),
]"""
    )
    assert [*_run(made, tags).values()] == tags
    # DEV001 is the name of a Device without one.
    assert (
        'plc = Device("click", ip="192.0.2.10")'
        in _code([Device("click", ip="192.0.2.10").tag("Run", "C1")]).text
    )


def test_a_line_leaves_out_what_has_no_effect() -> None:
    """`write_micro` takes these values from the project of ``workspace=``."""
    tags = [
        replace(PRESS.tag("Run", "C1"), data_count=0, retentive=True),
        replace(PRESS.tag("Batch", "TXT1"), retentive=True),
        replace(PRESS.tag("Level", "DS1"), array_end=3),
        Tag("Page", "Discrete", data_count=0),
        Tag("Hours", "Signed_int_32", data_count=0, retentive=True),
    ]
    made = _code(tags)
    assert (
        made.text.partition("tags = ")[2]
        == """\
[
    plc.tag("Run", "C1"),
    plc.tag("Batch", "TXT1"),
    replace(plc.tag("Level", "DS1"), array_end=3),
    Tag("Page", "Discrete"),
    Tag("Hours", "Signed_int_32", retentive=True),
]"""
    )


@pytest.mark.skipif(sys.platform != "win32", reason="The writers need Jet for tags")
@pytest.mark.parametrize("micro", [True, False], ids=["micro", "ea9"])
def test_the_file_has_the_values_of_the_project(tmp_path: Path, micro: bool) -> None:
    """An import adds `RUN(1)` for a tag that differs from the project, also if the difference has no effect."""
    write, read, suffix = (
        (write_micro, read_micro, ".mgp") if micro else (write_ea9, read_ea9, ".eap9")
    )
    size = PANEL_EA3_6IN if micro else PANEL_7IN
    old, new = tmp_path / f"old{suffix}", tmp_path / f"new{suffix}"

    def written(path: Path, tags: list[Tag], **options: Any) -> dict[str, Tag]:
        with panel(size, tags=tags) as hmi, screen(1, "Main"), row():
            for tag in tags:
                lamp(tag.tag_name.title(), tag=tag.tag_name)
        write(path, hmi, **options)
        return dict(read(path).tags)

    plain = [PRESS.tag("RUN", "C1"), PRESS.tag("STOP", "C2"), Tag("PAGE", "Discrete")]
    page = Tag("PAGE", "Discrete", retentive=True)
    typed = [plain[0], PRESS.tag("STOP", "C3"), page]
    there = written(old, [replace(tag, data_count=0) for tag in plain])
    found = written(new, typed, workspace=old)
    assert found["RUN"] == there["RUN"] == replace(plain[0], data_count=0)
    # These two differ in something that has an effect, so they are other tags.
    assert (found["STOP"], found["PAGE"]) == (typed[1], page)
    # Without the project, a tag gets the values of a new project.
    assert written(new, typed)["RUN"] == plain[0]
    # The same tags in the code give the same file as the values of the project.
    written(new, plain, workspace=old)
    data = new.read_bytes()
    written(new, [there[tag.tag_name] for tag in plain], workspace=old)
    assert new.read_bytes() == data


def test_each_of_several_plcs_has_a_variable_of_its_own() -> None:
    names = ["PRESS", "2ND", "IF", "LIST", "MATCH", "Tags", "ROW", "press_2"]
    plcs = [Device("click", name) for name in names]
    tags = [plc.tag(f"T{n}", f"C{n}") for n, plc in enumerate(plcs, 1)]
    made = _code(tags, taken={"row", "press"})
    lines = [line.partition(" = ")[0] for line in made.text.split("\n") if " = Device(" in line]
    assert lines == [
        "press_plc", "plc_2nd", "if_plc", "list_plc", "match_plc", "tags_plc", "row_plc", "press_2"
    ]  # fmt: skip
    assert _run(made, tags) == {tag.tag_name: tag for tag in tags}


@pytest.mark.parametrize("plcs", [[PRESS], [PRESS, OVEN]], ids=["one", "two"])
def test_many_tags_share_a_table(plcs: list[Device]) -> None:
    tags = [plc.tag(f"{plc.name}_{n}", f"C{n}") for plc in plcs for n in range(1, MOST_LINES + 2)]
    tags += [Tag(f"In_{n}", "Discrete") for n in range(MOST_LINES + 1)]
    tags += [plcs[0].tag("Speed", "DS1", "BCD_int_16")]
    made = _code(tags)
    assert _run(made, tags) == {tag.tag_name: tag for tag in tags}
    # Only the tag with a type of its own has a call.
    assert made.text.count(".tag(") == len(plcs) + 1
    assert ("press_addresses = {" in made.text) == (len(plcs) == 2)
    assert max(map(len, made.text.split("\n"))) <= 100


@pytest.mark.parametrize("names", [["TAG", "OVEN"], ["ADDRESS", "Tag"]])
def test_a_plc_with_the_name_of_a_loop_variable(names: list[str]) -> None:
    tags = [
        Device("click", plc).tag(f"{plc}_{n}", f"C{n}")
        for plc in names
        for n in range(1, MOST_LINES + 2)
    ]
    made = _code(tags)
    assert made.text.count("for tag, address in") == 2
    assert _run(made, tags) == {tag.tag_name: tag for tag in tags}


def test_the_tags_of_another_plc_come_from_the_old_project() -> None:
    clock = Tag("Clock", "Signed_int_16", "SC5", PRESS)
    levels = [Tag(f"Level_{n}", "Signed_int_16", f"V{n}", KOYO) for n in range(MOST_LINES + 1)]
    for tags in ([PRESS.tag("Run", "C1"), clock], [PRESS.tag("Run", "C1"), clock, *levels]):
        made = _code(tags)
        assert "old = OLD" in made.text
        assert "because Device cannot make them." in _joined(made.text)
        assert all(tag.tag_name in made.text for tag in tags)
        assert _run(made, tags) == {tag.tag_name: tag for tag in tags}
    # Without a line for a PLC, the script reads all tags in one line.
    made = _code([*levels, Tag("Page", "Discrete")], used=["Level_1"])
    assert made.text.endswith("\ntags = OLD") and made.others == 0


def test_the_code_works_without_pyclickplc(monkeypatch: pytest.MonkeyPatch) -> None:
    def missing(*_: Any) -> None:
        raise ImportError("No module named pyclickplc.")

    tags = [PRESS.tag("Run", "C1"), Tag("Page", "Discrete")]
    monkeypatch.setattr(Device, "tag", missing)
    made = _code(tags)
    assert "install pycmore[click] and run pycmore write-script again" in _joined(made.text)
    assert _run(made, tags) == {tag.tag_name: tag for tag in tags}


def _joined(text: str) -> str:
    return " ".join(line.strip("# ") for line in text.split("\n"))


def test_it_leaves_out_the_tags_that_nothing_uses() -> None:
    tags = [PRESS.tag("Run", "C1"), PRESS.tag("Stop", "C2"), Tag("Page", "Discrete")]
    made = _code(tags, used=["Run"])
    assert ([*made.tags], made.others) == (["Run"], 2)
    assert "Stop" not in made.text and "Page" not in made.text
    assert _code([], used=[]).text == "tags = []"


@pytest.mark.skipif(sys.platform != "win32", reason="The writers need Jet for tags")
@pytest.mark.parametrize("micro", [True, False], ids=["micro", "ea9"])
def test_the_new_file_has_the_plcs_of_the_old_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, micro: bool
) -> None:
    """An import finds a PLC by its name and a tag by the number of its PLC, so all of them must stay."""
    monkeypatch.chdir(tmp_path)
    write, read, suffix = (
        (write_micro, read_micro, ".mgp") if micro else (write_ea9, read_ea9, ".eap9")
    )
    plcs = [PRESS, OVEN, Device("click", ip="192.0.2.12")]
    tags = [plc.tag(f"RUN_{n}", "C1") for n, plc in enumerate(plcs)]
    tags += [OVEN.tag("TEMP", "DS1"), PRESS.tag("SPARE", "C9")]
    with panel(PANEL_EA3_6IN if micro else PANEL_7IN, tags=tags) as hmi, screen(1, "Main"):
        with row():
            for n in range(3):
                lamp(f"Run {n}", tag=f"RUN_{n}")
            numeric_display("Temp", tag="TEMP")
    write(f"old{suffix}", hmi)
    old = read(f"old{suffix}")
    script = made_script(replace(old, path=Path(f"old{suffix}")))
    assert script.problems == ()
    assert "The old project has 1 more tag" in script.text
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", LayoutWarning)
        exec(script.text, {"__file__": "script.py"})
    new = read(f"old tidy{suffix}")
    assert new.tags == {name: tag for name, tag in old.tags.items() if name != "SPARE"}
    assert _numbers(new) == _numbers(old) and len(_numbers(old)) == 3
    assert {tag._origin.cells for tag in new.tags.values() if tag._origin} <= {
        tag._origin.cells for tag in old.tags.values() if tag._origin
    }
    # The line that the top of the script gives for another tag.
    line = f'read_{"micro" if micro else "ea9"}(HERE / "old{suffix}").tags["NAME"],'
    assert line in script.text
    line = line.replace("NAME", "SPARE")
    code = script.text.replace(
        "tags = [\n", f"from pycmore.screens import *\ntags = [\n    {line}\n"
    )
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", LayoutWarning)
        exec(code, {"__file__": "script.py"})
    assert read(f"old tidy{suffix}").tags == old.tags


def _numbers(project: ScreenProject) -> dict[str, int]:
    (origin, *_) = [tag._origin for tag in project.tags.values() if tag._origin]
    return {plc.name: plc.device_id for plc in origin.project.plcs}
