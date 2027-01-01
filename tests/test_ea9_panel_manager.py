"""Tests of the settings of the Panel Manager that pycmore reads from an old project.

`docs/research/panel-manager-settings.md` has what the editors and the simulators showed for the same bytes. A project
here is one of pycmore with other bytes in the section ``EA-ATR``.
"""

from __future__ import annotations

import random
import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore import screens as sc
from pycmore.ea9._container import EA9, MICRO, format_container, parse_container
from pycmore.ea9._panel_manager import (
    _AFTER_LANGUAGES,
    _MICRO_STYLES,
    EA9_SETTINGS,
    EA9_STYLES,
    MICRO_SETTINGS,
    found_settings,
    without_settings,
)
from pycmore.ea9._records import _encode_text
from pycmore.ea9.micro import CLICK_PROTOCOL
from pycmore.ea9.micro import _base as micro_base
from pycmore.ea9.move import move_screens
from pycmore.ea9.project import PANEL_MANAGER, _base
from pycmore.tags import Tag, TagDataType

windows = pytest.mark.skipif(sys.platform != "win32", reason="Tags need the Jet database.")
TAGS = [Tag("N", TagDataType.SIGNED_INT_16)]
Change = Callable[[bytes], bytes]


def put(at: int, *values: int) -> Change:
    """Return the change that writes *values* from the byte *at* on."""
    return lambda section: section[:at] + bytes(values) + section[at + len(values) :]


def ea9_frame(name: str) -> Change:
    return lambda s: s[:76] + _encode_text(name) + s[77 + s[76] :]


def micro_frame(name: str) -> Change:
    standard = _encode_text("Classic2") + _MICRO_STYLES["Classic2"]

    def change(section: bytes) -> bytes:
        assert section.startswith(standard, 75)
        return (
            section[:75] + _encode_text(name) + _MICRO_STYLES[name] + section[75 + len(standard) :]
        )

    return change


def banner(size: int, languages: int = 9, *, which: int = 37) -> Change:
    """Return the change that writes *size* for some languages, as the last of the two sizes or as the first one."""

    def change(section: bytes) -> bytes:
        new, entry = (
            bytearray(section),
            39,
        )  # The bytes of "Language 1", a byte, Arial and the two sizes.
        start = section.index("Language 1".encode("utf-16-le")) - 1
        for n in range(languages):
            new[start + n * entry + which] = size
        return bytes(new)

    return change


CASES: list[tuple[bool, Change, str, Any]] = [
    (False, put(60, 2), "Start Screen Number", 2),
    (False, put(60, 0xE7, 0x03), "Start Screen Number", 999),
    (False, put(62, 12), "Alarm Display Time (sec)", 12),
    (False, put(66, 2), "Default Language Number", 3),
    (False, put(67, 0xC5), "Display Large Key Pad On Panel", True),
    (False, ea9_frame("Aqua"), "Default Frame Style", "Aqua"),
    (False, banner(14), "Alarm Banner Text Size", 14),
    (False, banner(18), "Alarm Banner Text Size", 18),
    (True, put(60, 2), "Start Screen Number", 2),
    (True, put(68, 0x21), "Numeric Entry and Text Entry Clear Option", True),
    (True, put(74, 2), "Enable Text Antialiasing", False),
    (True, put(67, 0), "Touch Screen / Function Key Beep", False),
    (True, micro_frame("Green"), "Frame Style", "Green"),
]
NAMES = [f"{'micro' if micro else 'ea9'} {name} {value}" for micro, _, name, value in CASES]
# Each leaves something that pycmore cannot read.
UNKNOWN: list[tuple[bool, Change]] = [
    (False, put(60, 0, 0)),
    (False, put(60, 0xE8, 0x03)),
    (False, put(60, 0xFF, 0xFF)),
    (False, put(62, 0)),
    (False, put(62, 61)),
    (False, put(62, 255)),
    (False, put(66, 9)),
    (False, put(67, 0xC3)),
    (False, put(68, 0x14)),
    (False, ea9_frame("Aqua 7")),
    (False, put(76, 8)),
    (False, banner(0)),
    (False, banner(20)),
    (False, banner(255)),
    (False, banner(18, 4)),
    (False, banner(18, which=35)),
    (True, put(60, 0, 0)),
    (True, put(60, 0xE8, 0x03)),
    (True, put(66, 2)),
    (True, put(67, 5)),
    (True, put(68, 0x12)),
    (True, put(68, 0x31)),
    (True, put(74, 3)),
    # The name of a style with the pictures of another one.
    (True, lambda s: s[:75] + _encode_text("Green") + s[75 + 1 + s[75] :]),
]


def blank(micro: bool) -> bytes:
    """Return the section of a new project."""
    section = (micro_base(CLICK_PROTOCOL) if micro else _base()).sections[PANEL_MANAGER]
    assert section is not None
    return section


@pytest.mark.parametrize("micro", [False, True])
def test_a_new_project_has_no_line(micro: bool) -> None:
    assert found_settings(blank(micro), micro=micro) == []
    assert without_settings(blank(micro), micro=micro) == blank(micro)


@pytest.mark.parametrize(("micro", "change", "name", "value"), CASES, ids=NAMES)
def test_each_setting_has_a_line_and_leaves_no_other_byte(
    micro: bool, change: Change, name: str, value: Any
) -> None:
    section = change(blank(micro))
    (found,) = found_settings(section, micro=micro)
    assert (found.name, found.value) == (name, value)
    assert without_settings(section, micro=micro) == blank(micro)


@pytest.mark.parametrize(("micro", "change"), UNKNOWN)
def test_a_byte_that_no_setting_explains_stays(micro: bool, change: Change) -> None:
    section = change(blank(micro))
    assert section != blank(micro)
    assert found_settings(section, micro=micro) == []
    assert without_settings(section, micro=micro) != blank(micro)


@pytest.mark.parametrize("micro", [False, True])
def test_all_settings_together(micro: bool) -> None:
    section, wanted = blank(micro), {}
    for program, change, name, value in CASES:
        if program == micro:
            section = change(section)
            wanted[name] = value
    found = found_settings(section, micro=micro)
    assert {each.name: each.value for each in found} == wanted
    assert {each.name for each in found} == {
        each.name for each in (MICRO_SETTINGS if micro else EA9_SETTINGS)
    }
    assert without_settings(section, micro=micro) == blank(micro)


@pytest.mark.parametrize("name", EA9_STYLES)
def test_each_frame_style_of_the_ea9_editor(name: str) -> None:
    section = ea9_frame(name)(blank(False))
    found = [each.value for each in found_settings(section, micro=False)]
    assert found == ([] if name == "3D5" else [name])
    assert without_settings(section, micro=False) == blank(False)


@pytest.mark.parametrize("name", _MICRO_STYLES)
def test_each_frame_style_of_a_c_more_micro(name: str) -> None:
    section = micro_frame(name)(blank(True))
    found = [each.value for each in found_settings(section, micro=True)]
    assert found == ([] if name == "Classic2" else [name])
    assert without_settings(section, micro=True) == blank(True)


def test_antialiasing_has_two_numbers_for_checked() -> None:
    section = put(74, 1)(blank(True))
    assert found_settings(section, micro=True) == []
    assert without_settings(section, micro=True) == blank(True)


def test_the_size_of_the_banner_does_not_depend_on_what_is_before_the_languages() -> None:
    section = blank(False)
    at = section.index("Language 1".encode("utf-16-le")) - 1
    longer = section[:at] + bytes(range(1, 60)) + section[at:]
    (found,) = found_settings(banner(14)(longer), micro=False)
    assert found.value == 14
    # One more byte at the end is a layout that pycmore does not know.
    assert found_settings(banner(14)(section) + b"\0", micro=False) == []
    assert _AFTER_LANGUAGES == len(section) - at - 9 * 39


@pytest.mark.parametrize("micro", [False, True])
def test_a_short_section_has_no_settings(micro: bool) -> None:
    for end in range(77):
        section = blank(micro)[:end]
        assert found_settings(section, micro=micro) == []
        assert without_settings(section, micro=micro) == section
    assert found_settings(None, micro=micro) == []


@pytest.mark.parametrize("micro", [False, True])
def test_random_bytes_raise_nothing_and_a_byte_has_a_name_or_stays(micro: bool) -> None:
    chance = random.Random(7)
    for _ in range(300):
        new = bytearray(blank(micro))
        for _ in range(chance.randint(1, 4)):
            # Most of the settings are in the first bytes.
            end = chance.choice([76, len(new)])
            new[chance.randrange(60, end)] = chance.choice([1, 2, 5, 0x21, chance.randrange(256)])
        section = bytes(new)
        rest = without_settings(section, micro=micro)
        if rest == blank(micro) and not found_settings(section, micro=micro):
            # Only this byte has two numbers with the same meaning.
            assert section == blank(micro) or micro and section == put(74, 1)(blank(micro))
        assert found_settings(rest, micro=micro) == []
        assert without_settings(rest, micro=micro) == rest


# The readers and the script


def old_project(folder: Path, micro: bool, change: Change, *, screen: int = 1) -> Path:
    """Write a project with *change* in the section ``EA-ATR``."""
    size, form = (sc.PANEL_EA3_4IN, MICRO) if micro else (sc.PANEL_EA9_7IN, EA9)
    with sc.Panel(size, tags=TAGS) as hmi, sc.Screen(screen, "Main"):
        sc.numeric_entry("N", tag="N")
    path = folder / f"old{form.suffix}"
    (sc.write_micro if micro else sc.write_ea9)(path, hmi)
    project = parse_container(path.read_bytes(), form)
    sections = list(project.sections)
    sections[PANEL_MANAGER] = change(sections[PANEL_MANAGER] or b"")
    path.write_bytes(format_container(replace(project, sections=tuple(sections)), form))
    return path


def read(path: Path) -> sc.ScreenProject:
    return (sc.read_micro if path.suffix == ".mgp" else sc.read_ea9)(path)


def said(project: sc.ScreenProject) -> list[str]:
    return [str(loss) for loss in project.losses if loss.kind in ("Panel Manager", "Section")]


@windows
@pytest.mark.parametrize("micro", [False, True])
def test_the_script_of_a_project_with_standard_settings_says_nothing(
    tmp_path: Path, micro: bool
) -> None:
    old = read(old_project(tmp_path, micro, lambda section: section))
    assert said(old) == []
    sc.write_script(tmp_path / "s.py", old)
    assert "Panel Manager" not in (tmp_path / "s.py").read_text(encoding="utf-8")


@windows
@pytest.mark.parametrize(("micro", "change", "name", "value"), CASES, ids=NAMES)
def test_the_readers_and_the_script_name_each_setting(
    tmp_path: Path, micro: bool, change: Change, name: str, value: Any
) -> None:
    old = read(old_project(tmp_path, micro, change))
    (line,) = said(old)
    assert line.startswith(f"Note: Panel Manager: {name} is {value!r}. A new project has ")
    sc.write_script(tmp_path / "s.py", old)
    text = (tmp_path / "s.py").read_text(encoding="utf-8")
    shown = {True: "on", False: "off"}[value] if isinstance(value, bool) else value
    if name == "Start Screen Number":
        shown = f"{value} (the old project has no such screen)"
    assert text.count(f"\n- {name}: {shown}\n") == 1
    assert (
        " ".join(text.split()).count("The old project has these settings in the Panel Manager") == 1
    )
    assert "EA-ATR" not in text


@windows
@pytest.mark.parametrize(("micro", "change"), UNKNOWN)
def test_the_general_line_covers_the_other_bytes(
    tmp_path: Path, micro: bool, change: Change
) -> None:
    (line,) = said(read(old_project(tmp_path, micro, change)))
    assert line.startswith("Section 'EA-ATR': It has bytes that pycmore does not decode")


@windows
@pytest.mark.parametrize(("byte", "lines"), [(0x05, 0), (0x04, 1)])
def test_a_blank_project_for_an_ea9_rhmi_has_another_byte(
    tmp_path: Path, byte: int, lines: int
) -> None:
    # A new project of the EA9 editor 6.80 for an EA9-RHMI has 0x05 there, and the other panels have 0x04.
    path = old_project(tmp_path, False, put(68, byte))
    project = parse_container(path.read_bytes(), EA9)
    first = put(60, 100)(project.sections[0] or b"")
    path.write_bytes(
        format_container(replace(project, sections=(first, *project.sections[1:])), EA9)
    )
    assert len(said(read(path))) == lines


@windows
@pytest.mark.parametrize(("micro", "line"), [(False, "9"), (True, "109 (9 in the old project)")])
def test_the_script_has_the_new_number_of_the_start_screen(
    tmp_path: Path, micro: bool, line: str
) -> None:
    old = read(old_project(tmp_path, micro, put(60, 9), screen=9))
    sc.write_script(tmp_path / "s.py", old)
    text = (tmp_path / "s.py").read_text(encoding="utf-8")
    assert text.count(f"\n- Start Screen Number: {line}\n") == 1
    assert ("Each screen number is 100 higher" in text) == micro
    assert f"Screen({109 if micro else 9}, " in text


@windows
@pytest.mark.parametrize("panel", [sc.PANEL_7IN, sc.PANEL_EA9_7IN])
@pytest.mark.parametrize(
    ("change", "name", "value", "reason"),
    [
        (put(60, 2), "Start Screen Number", 2, "Set it in the new one too."),
        (put(67, 0), "Enable Beep", False, "Set it in the new one too."),
        (micro_frame("Green"), "Default Frame Style", "Green", "Set it in the new one too."),
        (micro_frame("NewBlack"), "Default Frame Style", "NewBlack", "has no such style"),
        (put(68, 0x21), None, None, ""),
        (put(74, 2), None, None, ""),
    ],
)
def test_a_moved_project_names_what_its_program_has(
    tmp_path: Path, panel: Any, change: Change, name: str | None, value: Any, reason: str
) -> None:
    new = move_screens(read(old_project(tmp_path, True, change)), panel, tags=TAGS)
    found = [each for each in new.losses if each.kind == "Panel Manager"]
    assert [(each.setting, each.value, each.note) for each in found] == (
        [] if name is None else [(name, value, True)]
    )
    assert all(reason in each.reason for each in found)
