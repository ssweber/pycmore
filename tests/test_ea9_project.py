"""Tests of `pycmore.ea9.project` and of its base project.

The Jet database of an `.eap9` file can be written only on Windows. The tests that write tags run
there. The others run on every system.
"""

from __future__ import annotations

import gzip
import json
import os
import re
import struct
import sys
import warnings
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore import screens
from pycmore.ea9 import project
from pycmore.ea9._container import V6_52, V6_80, Container, parse_container, version_text
from pycmore.ea9._convert import screen_from_record, screen_to_record
from pycmore.ea9._devices import FilePlan, plan_file
from pycmore.ea9._fonts import Font, _font_map, _read_list, add_fonts
from pycmore.ea9._object import ProjectContents
from pycmore.ea9._panels import PANEL_4IN, PANEL_7IN, PANEL_12IN, PANEL_EA9_15IN, PanelSize
from pycmore.ea9._records import (
    Kind,
    ObjectRecord,
    ProjectRecord,
    Property,
    ScreenRecord,
    _encode_text,
    format_properties,
    parse_project,
    parse_screen,
)
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import (
    UNKNOWN,
    Choice,
    Flag,
    FontRef,
    Int,
    LanguageText,
    Number,
    Prop,
    Seconds,
    SoundType,
    TagRef,
    Text,
)
from pycmore.ea9._warned import near
from pycmore.ea9.kinds import CLASSES
from pycmore.ea9.objects import (
    Caption,
    ChangeScreen,
    EntryStyle,
    Focus,
    IndicatorLight,
    Notification,
    NumericDisplay,
    NumericEntry,
    PushButton,
    Range,
    RawObject,
    Scaling,
    Screen,
    StaticText,
    Visibility,
)
from pycmore.ea9.project import write_ea9
from pycmore.live._jet import JetDatabase, JetError
from pycmore.live._project import CLICK_PROTOCOL, DATA_TYPES
from pycmore.screens import panel, write_micro
from pycmore.tags import INTERNAL_DEVICE, Cells, Device, Tag, TagDataType

from .ea9_bytes import build
from .ea9_candidates import build_ea9_project
from .ea9_reports import warns

DEVTOOLS = Path(__file__).resolve().parents[1] / "devtools"
sys.path.insert(0, str(DEVTOOLS))

import ea9_base  # noqa: E402

windows = pytest.mark.skipif(sys.platform != "win32", reason="Jet runs only on Windows")

BASE = gzip.decompress(ea9_base.BASE.read_bytes())
RECT = Rect(10, 20, 100, 50)
HEAD = b"EA-SCR  \0\0\x34\x06".ljust(300, b"\0")
BASE_SCREEN = parse_container(BASE).screens[0]
RUN = Tag("Run", TagDataType.DISCRETE, "C1", Device("click"))
NOTE = StaticText("Note", RECT, content=Caption(text="Hello", font=Font("Arial", 30)))
BUTTON = PushButton("PB", RECT, tag="Run")


def _list_after_fonts(section: bytes | None) -> list[int]:
    assert section is not None
    _, at = _read_list(section)
    (count,) = struct.unpack_from("<H", section, at)
    return list(struct.unpack_from(f"<{count}H", section, at + 2))


def _read(path: Path, tags: list[Tag]) -> list[Screen]:
    """Return the screens of the file, without the bytes that pycmore does not decode."""
    file = parse_project(path.read_bytes())
    assert file.sections[0] is not None
    fonts = _font_map(_read_list(file.sections[0])[0])
    numbers = {tag.tag_name: n for n, tag in enumerate(tags, 1)}
    return [
        replace(screen_from_record(record, tags=numbers, fonts=fonts), head=None, settings=None)
        for record in file.screens
    ]


# The base project


def test_the_base_is_a_blank_6_52_project_for_the_panel_of_write_ea9() -> None:
    base = parse_container(BASE)
    assert version_text(base.version) == "6.52"
    (screen,) = base.screens
    assert parse_screen(screen).objects == ()
    first = base.sections[0]
    assert first is not None
    assert _list_after_fonts(first) == [1]
    entries, at = _read_list(first)
    assert entries == []
    assert struct.unpack_from("<II", first, at + 6 + 18) == (
        project.PANEL_WIDTH,
        project.PANEL_HEIGHT,
    )


def test_the_base_names_no_user_and_no_computer() -> None:
    assert ea9_base.private_texts(BASE, []) == []
    assert ea9_base.BACKUP_FOLDER.encode("utf-16le") in BASE


def test_the_private_texts_are_found_in_both_encodings() -> None:
    folder = "x C:\\Users\\Alice\\Documents"
    for data in (folder.encode(), folder.encode("utf-16le"), b"\1" + folder.encode("utf-16le")):
        assert ea9_base.private_texts(data, []) == ["\\users\\alice"]
        assert ea9_base.private_texts(data, ["ALICE", "", "bob"]) == ["ALICE", "\\users\\alice"]


def _blank_6_80(**changes: Any) -> bytes:
    """Return a file with the parts that a blank project of 6.80 has.

    It is the base with the changes of `make_base` undone. *changes* replaces the bytes at an
    offset of a section, such as `s2=(384, b"x")`, or a whole section above 10.
    """
    base = parse_container(BASE)

    def newer(part: bytes) -> bytes:
        if not part.startswith(b"EA-"):
            return part
        return part[:10] + struct.pack("<H", V6_80) + part[12:]

    sections: list[Any] = [newer(part) for part in base.sections if part is not None]
    public = _encode_text(ea9_base.BACKUP_FOLDER)
    assert sections[0].count(public) == 1
    folder = _encode_text("C:\\Users\\Alice\\Documents\\AutomationDirect\\")
    sections[0] = sections[0].replace(public, folder)
    network = sections[2]
    web = b"\x15" + "Web Server".encode("utf-16le") + bytes(5)
    sections[2] = network[:384] + web + network[384:] + (b"\x01" + bytes(10)) * 3
    sections += [None, None, None, b"\0", b"\x01\0\x0d" + "SM.txt".encode("utf-16le") + bytes(5)]
    for name, change in changes.items():
        number = int(name[1:])
        if isinstance(change, tuple):
            at, data = change
            part = sections[number]
            sections[number] = part[:at] + data + part[at + len(data) :]
        else:
            sections[number] = change
    return build(
        sections, [newer(part) for part in base.screens], signature=bytes(64), summed=False
    )


def test_make_base_turns_a_blank_6_80_project_into_the_base() -> None:
    assert ea9_base.make_base(_blank_6_80(), ["Alice"]) == BASE


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"s0": (72, b"\2")}, "does not have one screen"),
        ({"s0": (80, b"\x72")}, "not a CLICK on Ethernet"),
        ({"s0": (96, b"\x40\x01")}, "800 x 480"),
        ({"s0": (171, b"x")}, "backup folder is not where"),
        ({"s2": (61, b"\1")}, "names a panel or a computer"),
        ({"s2": (385, b"w")}, "web server is not at byte 384"),
        ({"s2": (598, b"\1")}, "ends in another way"),
        ({"s2": b"EA-NET  \0\0\x50\6" + bytes(588)}, "has another size"),
        ({"s3": (10, struct.pack("<H", V6_52))}, "not of version 6.80"),
        ({"s11": b"x"}, "section of 6.80 is not blank"),
        ({"s15": b"x"}, "section of 6.80 is not blank"),
        ({"s6": (100, b"\\Users\\Alice\\")}, "private texts"),
    ],
)
def test_make_base_refuses_another_project(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        ea9_base.make_base(_blank_6_80(**changes))


def test_make_base_refuses_a_6_52_project() -> None:
    with pytest.raises(ValueError, match="6.80 did not save it"):
        ea9_base.make_base(BASE)


# Projects without tags. They need no Jet.


def test_a_project_without_tags_reads_back(tmp_path: Path) -> None:
    path = tmp_path / "a.eap9"
    other = replace(NOTE, name="Other", content=Caption(text="Bye", font=Font("Arial", 12, True)))
    screens = [
        Screen(7, "Second", (NOTE, other), note="A note"),
        Screen(2, "First", (other,)),
    ]
    write_ea9(path, screens, [])
    assert _read(path, []) == screens
    file = parse_container(path.read_bytes())
    assert _list_after_fonts(file.sections[0]) == [7, 2]
    base = parse_container(BASE)
    assert file.sections[1:] == base.sections[1:]
    assert os.listdir(tmp_path) == ["a.eap9"]


def many_fonts(name: Any, most: int, screens: int, panel: PanelSize | None) -> list[Screen]:
    fonts = [Font(name, size, bold, italic) for size in range(8, 60) for bold in (False, True)
             for italic in (False, True)][:most]  # fmt: skip
    notes = [
        replace(
            NOTE,
            name=f"T{n}",
            rect=Rect(40 * (n % 20), 40 * (n // 20), 36, 36),
            content=Caption(text="a", font=font),
        )
        for n, font in enumerate(fonts)
    ]
    return [
        Screen(n, "S", tuple(notes) if n == 1 else (NOTE,), panel=panel)
        for n in range(1, screens + 1)
    ]


@pytest.mark.parametrize(("name", "most"), [("Arial", 190), ("Times New Roman", 88)])
def test_a_project_with_the_most_fonts_gives_no_message(
    name: Any, most: int, tmp_path: Path
) -> None:
    """C-more 9.03 opened a project with 3894 bytes in the first section."""
    path = tmp_path / "a.eap9"
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        write_ea9(path, many_fonts(name, most, 1, PANEL_12IN), [])
    section = parse_container(path.read_bytes()).sections[0]
    assert section is not None and 3600 < len(section) <= 3894


TOO_MANY = [("Times New Roman", 100, 1), ("Arial", 190, 150)]


@pytest.mark.parametrize(("name", "most", "screens"), TOO_MANY)
@pytest.mark.parametrize("panel", [PANEL_4IN, PANEL_12IN, PANEL_12IN.portrait])
def test_too_many_fonts_are_an_error_for_a_cm5_panel(
    panel: PanelSize, name: Any, most: int, screens: int, tmp_path: Path
) -> None:
    """C-more 9.03 refused projects with 3912 bytes and more in the first section."""
    path = tmp_path / "a.eap9"
    with pytest.raises(
        ValueError, match=rf"\d+ fonts and {screens} screens, and C-more 9.03 cannot"
    ):
        write_ea9(path, many_fonts(name, most, screens, panel), [])
    assert not path.exists()


@pytest.mark.parametrize(("name", "most", "screens"), TOO_MANY)
@pytest.mark.parametrize("panel", [None, PANEL_EA9_15IN, PANEL_EA9_15IN.portrait, PANEL_7IN])
def test_too_many_fonts_are_a_warning_if_the_panel_can_be_an_ea9(
    panel: PanelSize | None, name: Any, most: int, screens: int, tmp_path: Path
) -> None:
    """The EA9 editor 6.80 opened a project that C-more 9.03 refused. A CM5 panel of 7 inches has the size of an EA9."""
    path = tmp_path / "a.eap9"
    text = rf"\d+ fonts and {screens} screens, and C-more 9.03 cannot"
    with warns(text) as given:
        write_ea9(path, many_fonts(name, most, screens, panel), [])
    assert [each.filename for each in given] == [f"write_ea9() at {near(__file__)}"]
    assert path.exists()


def test_the_first_section_changes_only_in_its_two_lists(tmp_path: Path) -> None:
    write_ea9(tmp_path / "a.eap9", [Screen(n, "S", (NOTE,)) for n in (1, 2, 3)], {})
    written = parse_container((tmp_path / "a.eap9").read_bytes()).sections[0]
    base = parse_container(BASE).sections[0]
    assert written is not None and base is not None
    _, at = _read_list(written)
    _, base_at = _read_list(base)
    assert written[:70] == base[:70]
    assert written[at + 2 + 2 * 3 :] == base[base_at + 2 + 2 :]


def test_a_screen_without_its_own_bytes_gets_those_of_the_base(tmp_path: Path) -> None:
    head = parse_screen(parse_container(BASE).screens[0]).head
    own = head[:200] + b"\x09" + head[201:]
    screens = [Screen(1, "A"), Screen(2, "B", head=own, settings=bytes(range(11)))]
    write_ea9(tmp_path / "a.eap9", screens, [])
    a, b = parse_project((tmp_path / "a.eap9").read_bytes()).screens
    assert (a.head, a.settings) == (head, parse_screen(parse_container(BASE).screens[0]).settings)
    assert (b.head, b.settings) == (own, bytes(range(11)))


def test_the_same_input_gives_the_same_file(tmp_path: Path) -> None:
    for name in ("a.eap9", "b.eap9"):
        write_ea9(tmp_path / name, [Screen(1, "A", (NOTE,))], [])
    assert (tmp_path / "a.eap9").read_bytes() == (tmp_path / "b.eap9").read_bytes()


def test_the_numbers_of_the_tags_follow_their_order(monkeypatch: pytest.MonkeyPatch) -> None:
    """The screens and the database get the same numbers. This runs on every system."""
    seen = {}

    def add_tags(section: bytes, plan: FilePlan, uses: dict, *_: object) -> bytes:
        seen.update(tags=list(plan.tags), uses=dict(uses))
        return section

    monkeypatch.setattr(project, "_add_tags", add_tags)
    other = Tag("Other", TagDataType.DISCRETE)
    button = replace(BUTTON, visibility=Visibility(True, "Other"))
    entry = NumericEntry("NE", RECT, tag="Other")
    tags = {"Unused": Tag("Unused", TagDataType.DISCRETE), "Other": other, "Run": RUN}
    built = project._build(  # noqa: SLF001
        parse_container(BASE), (Screen(1, "A", (button, entry)),), plan_file(tags, {})
    )
    record = ProjectRecord(built.sections, tuple(map(parse_screen, built.screens)))
    values = [{p.id: p.value for p in obj.properties} for obj in record.screens[0].objects]
    assert (values[0][0x3065], values[0][0x307D], values[1][0x3065]) == (3, 2, 2)
    assert seen == {"tags": ["Unused", "Other", "Run"], "uses": {"Run": 1, "Other": 2}}


# What write_ea9 refuses


WORD = Tag("Word", TagDataType.SIGNED_INT_16)
ENTRY = NumericEntry("NE", RECT, tag="Word")
SCALED = Scaling(True, 0, 4095, -40, 200)


def _screens(*objects: Any, number: int = 4) -> list[Screen]:
    return [Screen(number, "Pumps", objects)]


def _problems(screens: list[Screen], tags: list[Tag]) -> list[str]:
    """Return the problems of the project without its tags, so that no Jet is needed."""
    pages = {screen.number: screen for screen in screens}
    records = {tag.tag_name: tag for tag in tags}
    return list(project._screen_problems(pages.values(), records))


@pytest.mark.parametrize(
    ("data_type", "low", "high", "fields", "message"),
    [
        (TagDataType.SIGNED_INT_16, -32768, 32767, {}, None),
        (TagDataType.SIGNED_INT_16, 0, 40000, {}, "range.maximum is 40000.*holds -32768 to 32767"),
        (TagDataType.UNSIGNED_INT_16, -1, 5, {}, "range.minimum is -1.*holds 0 to 65535"),
        (TagDataType.BCD_INT_16, 0, 10000, {}, "range.maximum is 10000.*holds 0 to 9999"),
        (TagDataType.SIGNED_INT_16, 0, 2.5, {}, "range.maximum is 2.5.*Pass a whole number"),
        # A panel compares the number in the tag, which has no fraction.
        (TagDataType.SIGNED_INT_16, 0, 2.5, {"fractional_digits": 1}, "holds whole numbers"),
        (TagDataType.SIGNED_INT_16, 0, 40000, {"fractional_digits": 1}, "holds -32768 to 32767"),
        (TagDataType.FLOATING_PT_32, 0, 2.5, {"keypad": 11404}, None),
        (TagDataType.SIGNED_INT_16, 5, 5, {}, "range.minimum is 5. It must be less than"),
        (TagDataType.SIGNED_INT_16, 5, None, {}, "range.maximum is None"),
        # With scaling, the operator enters the scaled number. The tag then has another one.
        (TagDataType.UNSIGNED_INT_16, -40, 200, {"scaling": SCALED}, None),
        (TagDataType.SIGNED_INT_16, 0, 40000.5, {"scaling": SCALED}, None),
        (TagDataType.SIGNED_INT_16, 5, 5, {"scaling": SCALED}, "range.minimum is 5. It must be"),
        (TagDataType.SIGNED_INT_16, 5, None, {"scaling": SCALED}, "range.maximum is None"),
        (
            TagDataType.UNSIGNED_INT_16,
            -40,
            200,
            {"scaling": replace(SCALED, enabled=False)},
            "range.minimum is -40",
        ),
    ],
)
def test_the_limits_of_an_entry_must_fit_its_tag(
    data_type: TagDataType, low: Any, high: Any, fields: dict[str, Any], message: str | None
) -> None:
    entry = replace(ENTRY, range=Range(True, low, high), **fields)
    found = _problems(_screens(entry), [Tag("Word", data_type)])

    if message is None:
        assert found == []
    else:
        (problem,) = found
        assert re.search(message, problem)
        assert problem.endswith("In pycmore.screens, that is limits=.")
    off = replace(entry, range=replace(entry.range, enabled=False))
    assert _problems(_screens(off), [Tag("Word", data_type)]) == []


FLOAT = Tag("Level", TagDataType.FLOATING_PT_32)
GO = ChangeScreen("Go", RECT, screen=4)


def _bit(name: str) -> Tag:
    return Tag(name, TagDataType.DISCRETE)


SIX_TYPES = (PushButton, IndicatorLight, NumericEntry, NumericDisplay, ChangeScreen, StaticText)
SCHEMA = {cls.__name__: cls.SETTINGS for cls in SIX_TYPES}
SETTINGS = json.loads((DEVTOOLS / "ea9_settings.json").read_text(encoding="utf-8"))["kinds"]
# The colors and the fill effects, by the editor's table. A type whose tree the editor could not
# build, such as ChangeScreen, has no nodes, so the nodes of every type count.
PLAIN_NUMBERS = {
    setting["id"]
    for kind in SETTINGS.values()
    for setting in kind["settings"]
    if any(node.get("value") in ("color", "fill effect") for node in setting["nodes"])
}
_VALUES = {"bool": True, "byte": 1, "int16": 1, "int32": 1, "double": 1.0, "string": "x"}


def _bare(cls: type, name: str, extra: tuple[Property, ...]) -> Any:
    """Return an object of *cls* with no setting in a field, except the screen of a button."""
    arguments: dict[str, Any] = {}
    if cls in (NumericEntry, NumericDisplay):
        arguments = {"total_digits": None, "scaling": Scaling()}
    if cls is NumericEntry:
        arguments["keypad"] = None
    if cls is ChangeScreen and all(item.id != 0x36A5 for item in extra):
        arguments["screen"] = 4
    return cls(name, RECT, extra=extra, **arguments)


def _refused(tmp_path: Path, cls: type, extras: dict[int, Any]) -> set[int]:
    """Return the IDs of *extras* that `write_ea9` refuses in the `extra` of a *cls*."""
    objects = []
    for key, value in extras.items():
        # Two times, so that a field cannot hold the value and the object accepts it in extra.
        objects.append(_bare(cls, f"{key:#06x}", (Property(key, value),) * 2))
    try:
        write_ea9(tmp_path / "p.eap9", _screens(*objects), [])
    except ValueError as error:
        found = set()
        for line in str(error).splitlines():
            if match := re.search(r"'(0x\w+)': extra has the property (0x\w+)", line):
                assert match[1] == match[2]
                assert line.startswith(f"Screen 4 'Pumps', {cls.__name__} ")
                assert line.endswith("Remove it from extra.")
                found.add(int(match[2], 16))
        return found
    return set()


@pytest.mark.parametrize("cls", SIX_TYPES)
def test_extra_cannot_have_a_number_of_another_project(tmp_path: Path, cls: type) -> None:
    settings = {s["id"]: _VALUES[s["type"]] for s in SETTINGS[cls.__name__]["settings"]}
    del settings[0x61F6]  # NAME. Every object sets its field, so `extra` cannot have it too.
    expected = {key for key in settings if key >> 12 == 3 and key not in PLAIN_NUMBERS}
    # A setting with a field belongs in the field.
    expected |= settings.keys() & {prop.id for prop in SCHEMA[cls.__name__]}
    # EXPRSTRING, CALCSTR, SOUNDNAME and PASSWORDGROUP name things of a project.
    expected |= settings.keys() & {0x6747, 0x1748, 0x63BE, 0x241D}
    # PASSWORD and PASSWORDMASTER protect nothing for sure without a password group.
    expected |= settings.keys() & {0x141B, 0x141C}
    # SOUNDLIBRARY with the value 1 is a sound from the library.
    expected |= settings.keys() & {0x23BD}
    if cls is ChangeScreen:
        expected |= {0x26A4, 0x66A6}
    if cls in (ChangeScreen, PushButton):
        # C-more drops the interlock of these types.
        expected |= {0x13ED, 0x23EF, 0x307B, 0x53F0}
    assert _refused(tmp_path, cls, settings) == expected


@pytest.mark.parametrize("cls", SIX_TYPES)
def test_extra_cannot_have_an_unknown_number(tmp_path: Path, cls: type) -> None:
    unknown = {0x3999: 1, 0xB999: ((0, 1),)}
    assert _refused(tmp_path, cls, unknown) == set(unknown)


def _values_of(prop: Prop) -> tuple[Any, Any]:
    """Return a property value that the field of *prop* can hold, and one that it cannot.

    The second is None if every value of the property's kind fits.
    """
    rule, kind = prop.rule, Kind(prop.id >> 12 & 7)
    if isinstance(rule, TagRef | FontRef):
        return 1, None
    if isinstance(rule, Flag):
        return True, False
    if isinstance(rule, Choice):
        return min(rule.values), next(n for n in range(256) if n not in rule.values)
    if isinstance(rule, Int):
        largest = {Kind.BYTE: 0xFF, Kind.WORD: 0xFFFF, Kind.DWORD: 0xFFFFFFFF}[kind]
        return rule.low, largest if largest > rule.high else None
    if isinstance(rule, Number):
        return 1.0, float("nan")
    if isinstance(rule, Seconds):
        return 0, 20
    if isinstance(rule, LanguageText):
        return "\t".join(["x"] * 9), "x"
    assert isinstance(rule, Text)
    return "x", "x" * (rule.limit + 1)


def test_only_the_keypad_holds_every_value_of_its_property() -> None:
    every = {
        prop.path
        for props in SCHEMA.values()
        for prop in props
        if not isinstance(prop.rule, TagRef | FontRef) and _values_of(prop)[1] is None
    }
    assert every == {"keypad"}


@pytest.mark.parametrize("cls", SIX_TYPES)
def test_extra_cannot_have_the_property_of_a_field(tmp_path: Path, cls: type) -> None:
    for prop in SCHEMA[cls.__name__]:
        if prop.path == "name":  # Every object sets it, so `extra` cannot have it too.
            continue
        fits, cannot = _values_of(prop)
        cases = []
        # Two copies of a value that fits, because the dataclass refuses one. The names of
        # tags and fonts depend on the project, so one number is enough for them.
        copies = 1 if isinstance(prop.rule, TagRef | FontRef) else 2
        cases.append(((Property(prop.id, fits),) * copies, f"Set the field {prop.path} instead."))
        if cannot is not None:
            assert prop.rule.decode(cannot) is UNKNOWN, prop
            words = f"The field {prop.path} cannot hold "
            if isinstance(prop.rule, Flag):
                words = f"The field {prop.path} is False without it."
            elif isinstance(prop.rule, LanguageText):
                # The field takes one string. Only the property needs nine texts.
                words = f"Set the field {prop.path} instead."
            cases.append(((Property(prop.id, cannot),), words))
        for extra, words in cases:
            obj = _bare(cls, "x", extra)
            with pytest.raises(ValueError) as caught:
                write_ea9(tmp_path / "p.eap9", _screens(obj), [])
            start = f"Screen 4 'Pumps', {cls.__name__} 'x': extra has the property {prop.id:#06x}"
            lines = [line for line in str(caught.value).splitlines() if line.startswith(start)]
            assert lines, (prop.path, str(caught.value))
            assert all(words in line for line in lines), lines
            assert lines[0].endswith("Remove it from extra.")
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    ("obj", "words"),
    [
        (
            NumericDisplay(
                "x", RECT, tag="Word", total_digits=None, extra=(Property(0x2684, 200),)
            ),
            "The field total_digits cannot hold 200. It takes 1 to 11.",
        ),
        (
            replace(NOTE, name="x", extra=(Property(0x61F7, "d" * 600),)),
            "It takes a string of at most 400 characters.",
        ),
        (
            replace(NOTE, name="x", extra=(Property(0x61F7, "a\0b"),)),
            "It has a control character (U+0000). Remove it.",
        ),
    ],
)
def test_the_message_says_what_the_field_accepts(obj: Any, words: str) -> None:
    (problem,) = _problems(_screens(obj), [WORD])
    assert words in problem


def test_extra_cannot_have_the_key_of_a_field_with_another_kind() -> None:
    extra = (Property(0x4684, 200),)
    obj = NumericDisplay("x", RECT, tag="Word", total_digits=None, extra=extra)
    (problem,) = _problems(_screens(obj), [WORD])
    assert "It has the key of the field total_digits. Set that field instead." in problem


def test_a_sound_from_the_library_is_refused() -> None:
    button = replace(BUTTON, sound=SoundType.SOUND_LIBRARY)
    (problem,) = _problems(_screens(button), [RUN])
    assert "PushButton 'PB': sound is 'sound_library'. " in problem
    assert _problems(_screens(replace(BUTTON, sound=SoundType.BEEP)), [RUN]) == []
    (problem,) = _problems(_screens(replace(GO, extra=(Property(0x23BD, 1),))), [])
    assert "0x23bd, SOUNDLIBRARY. A sound from the library" in problem


@pytest.mark.parametrize(
    ("key", "value", "name"),
    [
        (0x63BE, "x", "sound"),
        (0x241D, 1, "password group"),
        (0xE194, ((0, "<4>"),), "picture"),
        (0x6192, "<4>", "picture"),
        (0x6193, "<4>", "picture"),
    ],
)
def test_a_name_from_another_project_is_refused(key: int, value: Any, name: str) -> None:
    (problem,) = _problems(_screens(replace(GO, extra=(Property(key, value),))), [])
    assert f"It can name a {name} of another project." in problem


@pytest.mark.parametrize("cls", [NumericEntry, NumericDisplay])
def test_the_fraction_alone_is_checked_against_the_tag(cls: type) -> None:
    tags = [Tag("N", TagDataType.BCD_INT_16)]
    obj = cls("x", RECT, tag="N", total_digits=None, fractional_digits=4)
    assert _problems(_screens(obj), tags) == []
    (problem,) = _problems(_screens(replace(obj, fractional_digits=11)), tags)
    assert problem.endswith(
        "has at most 4 digits. Pass fractional_digits of at most 4. In pycmore.screens, that is decimals=."
    )


@pytest.mark.parametrize("bad", ["\0", "\x08", "\x0b", "\x0c", "\x1b", "\x7f"])
def test_a_control_character_is_not_written(tmp_path: Path, bad: str) -> None:
    text = f"a{bad}b"
    words = f"It has a control character (U+{ord(bad):04X}). Remove it."
    for screen in (Screen(1, text), Screen(1, "", note=text)):
        with pytest.raises(ValueError, match=re.escape(words)):
            write_ea9(tmp_path / "p.eap9", [screen], [])
    for make in (
        lambda: StaticText(text, RECT),
        lambda: StaticText("x", RECT, description=text),
        lambda: StaticText("x", RECT, content=Caption(text=text)),
        lambda: Font(text, 12),
    ):
        with pytest.raises(ValueError, match=re.escape(words)):
            make()
    assert not list(tmp_path.iterdir())


def test_the_name_of_a_tag_with_no_use_cannot_have_a_control_character(tmp_path: Path) -> None:
    words = r"Tag 'a\\x00b': its name is not valid. It has a control character"
    with pytest.raises(ValueError, match=words):
        write_ea9(tmp_path / "p.eap9", _screens(NOTE), [_bit("a\0b")])


def test_a_tab_and_a_line_break_are_written(tmp_path: Path) -> None:
    note = replace(NOTE, content=Caption(text="a\r\nb"), description="a\tb")
    screens = [Screen(1, "a\tb", (note,), note="a\r\nb")]
    write_ea9(tmp_path / "a.eap9", screens, [])
    assert _read(tmp_path / "a.eap9", []) == screens


def test_a_control_character_of_a_file_is_still_read() -> None:
    properties = (Property(0x61F6, "Note"), Property(0x61F7, "a\0b"))
    record = ObjectRecord("StaticText", (0, 0, 9, 9), properties)
    screen = screen_from_record(ScreenRecord(HEAD, 1, "a\0b", "", bytes(11), (record,)))
    (note,) = screen.objects
    assert isinstance(note, StaticText)
    assert note.extra == properties[1:]


@pytest.mark.parametrize(
    "make",
    [
        lambda n: Property(0x1259, n),
        lambda n: Property(0x53EC, n),
        lambda n: Property(0x61F6, n),
        lambda n: Property(0xE999, ((0, n),)),
        lambda n: Screen(1, "", note=n),
        lambda n: Screen(1, n),
        lambda n: ObjectRecord("Line", n, ()),
        lambda n: ObjectRecord("Line", (0, 0, 9, n), ()),
        lambda n: ObjectRecord(n, (0, 0, 9, 9), ()),
        lambda n: format_properties([n]),
        lambda n: add_fonts(parse_container(BASE).sections[0] or b"", [n]),
        lambda n: screen_to_record(
            Screen(1, ""), tags={"a": n}, template=parse_screen(BASE_SCREEN)
        ),
    ],
)
def test_a_number_too_long_to_print_is_named_in_words(make: Any) -> None:
    with pytest.raises((TypeError, ValueError)) as caught:
        make(10**5000)
    assert "Exceeds the limit" not in str(caught.value)


@pytest.mark.parametrize("field", ["data_count", "array_start", "array_end"])
def test_a_tag_number_too_long_to_print_is_named_in_words(tmp_path: Path, field: str) -> None:
    for tag in (_bit("a"), Tag("a", TagDataType.ASCII_STRING, data_count=2)):
        with pytest.raises(ValueError) as caught:
            write_ea9(tmp_path / "p.eap9", _screens(NOTE), [replace(tag, **{field: 10**5000})])
        for line in str(caught.value).splitlines():
            assert line.startswith("Tag 'a': ")
            assert "<a number with over 4300 digits>" in line


def test_the_plain_numbers_hold_no_tag_or_font() -> None:
    references = {
        prop.id
        for cls in CLASSES.values()
        for prop in cls.SETTINGS
        if isinstance(prop.rule, TagRef | FontRef)
    }
    assert project._PLAIN_NUMBERS <= PLAIN_NUMBERS
    assert not project._PLAIN_NUMBERS & references


@pytest.mark.parametrize(
    ("key", "value", "name"), [(0x26A4, 5, "GOTOSCREEN"), (0x66A6, "Other", "SCREENNAME")]
)
def test_a_read_button_cannot_go_to_another_target(
    tmp_path: Path, key: int, value: int | str, name: str
) -> None:
    record = ObjectRecord(
        "ChangeScreen",
        (0, 0, 100, 50),
        (Property(0x61F6, "Go"), Property(0x36A5, 4), Property(key, value)),
    )
    button = screen_from_record(ScreenRecord(HEAD, 4, "Pumps", "", bytes(11), (record,)))
    message = (
        f"Screen 4 'Pumps', ChangeScreen 'Go': extra has the property {key:#06x}, {name}. "
        "With it, the button can show another screen than `screen`. Remove it from extra."
    )
    with pytest.raises(ValueError, match=f"^{re.escape(message)}$"):
        write_ea9(tmp_path / "p.eap9", [button], [])


@pytest.mark.parametrize(
    ("screens", "tags", "message"),
    [
        ([], [], "no screens"),
        (_screens(number=0), [], "Screen 0 'Pumps': number must be 1 to 999"),
        (_screens(number=1000), [], "Screen 1000 'Pumps': number must be 1 to 999"),
        (_screens() * 2, [], "Screen.*4"),
        (_screens(BUTTON), [], "Screen 4 'Pumps', PushButton 'PB': tag is 'Run'"),
        (
            _screens(replace(BUTTON, visibility=Visibility(tag="Gone"))),
            [RUN],
            "Screen 4 'Pumps', PushButton 'PB': visibility.tag is 'Gone'",
        ),
        (
            _screens(replace(NOTE, rect=Rect(-1, 0, 9, 9))),
            [],
            r"StaticText 'Note': its rectangle starts at \(-1, 0\)",
        ),
        (_screens(replace(NOTE, rect=Rect(0, -1, 9, 9))), [], r"starts at \(0, -1\)"),
        (
            _screens(RawObject(ObjectRecord("Triangle", (0, 0, 9, 9), (Property(0x61F6, "T"),)))),
            [],
            "Screen 4 'Pumps': Triangle 'T' is a RawObject. Its tags, fonts and pictures are",
        ),
        (
            _screens(replace(BUTTON, tag=None, extra=(Property(0x3065, 9),))),
            [RUN],
            "PushButton 'PB': extra has the property 0x3065. Set the field tag instead.",
        ),
        (_screens(replace(NOTE, extra=(Property(0x307D, 9),))), [], "extra has the property"),
        (_screens(replace(BUTTON, extra=(Property(0x312E, 9),))), [RUN], "extra has the property"),
        (_screens(replace(BUTTON, extra=(Property(0x307B, 9),))), [RUN], "extra has the property"),
        (_screens(NOTE), [RUN, RUN], "'Run'"),
        (_screens(NOTE), [RUN, replace(RUN, tag_name="RUN")], "differs from the tag 'Run' only"),
        (_screens(NOTE), [replace(RUN, tag_name="")], "Tag '': its name is empty"),
        (_screens(NOTE), [replace(RUN, tag_name="n" * 129)], "has 129 characters"),
        (_screens(NOTE), [replace(RUN, address="")], "Tag 'Run': the address '' is not a CLICK"),
        (_screens(NOTE), [replace(RUN, address="C2001")], "C2001 is outside CLICK's C addresses"),
        (_screens(NOTE), [replace(RUN, address="DS1")], "a DS address holds"),
        (_screens(NOTE), [replace(RUN, device=Device(100))], "Tag 'Run' is of .* not a CLICK"),
        (
            _screens(NOTE),
            [Tag("Text", TagDataType.ASCII_STRING, data_count=3)],
            r"Tag 'Text': data_count is 3\..* for an Ascii_String tag\.$",
        ),
        (_screens(NOTE), [_bit("\ud800")], r"Tag '\\ud800' has the character '\\ud800'"),
        (_screens(NOTE), [_bit("Насос")], "Tag 'Насос' has the character 'Н'"),
        (_screens(NOTE), [_bit("a\u200b")], r"Tag 'a\\u200b' has the character"),
        (_screens(NOTE), [_bit("a\nb")], r"Tag 'a\\nb' has a line break"),
        (_screens(NOTE), [replace(_bit("a"), data_count=40000)], "Tag 'a': data_count is 40000"),
        (_screens(NOTE), [replace(_bit("a"), data_count=-1)], "Tag 'a': data_count is -1"),
        (_screens(NOTE), [replace(_bit("a"), array_start=99999)], "Tag 'a': array_start is 99999"),
        (_screens(NOTE), [replace(_bit("a"), array_end=99999)], "Tag 'a': array_end is 99999"),
        (_screens(NOTE), [replace(RUN, address="C1\n")], r"Tag 'Run': the address 'C1\\n' is not"),
        (
            _screens(ENTRY, replace(NOTE, name="ne")),
            [WORD],
            "Screen 4 'Pumps', StaticText 'ne': it has the same name as the NumericEntry 'NE'",
        ),
        (_screens(BUTTON, BUTTON), [RUN], "PushButton 'PB': it has the same name as the PushB"),
        (
            _screens(replace(BUTTON, tag="Word")),
            [WORD],
            "PushButton 'PB': tag is 'Word', a tag of the type Signed_int_16. Pass a Discrete tag",
        ),
        (
            _screens(IndicatorLight("Lamp", RECT, tag="Text")),
            [Tag("Text", TagDataType.ASCII_STRING, data_count=2)],
            "IndicatorLight 'Lamp': tag is 'Text', a tag of the type Ascii_String",
        ),
        (
            _screens(replace(ENTRY, tag="Run")),
            [RUN],
            "NumericEntry 'NE': tag is 'Run', a tag of the type Discrete. Pass a tag that holds a n",
        ),
        (
            _screens(replace(ENTRY, tag="Text")),
            [Tag("Text", TagDataType.ASCII_STRING, data_count=2)],
            "NumericEntry 'NE': tag is 'Text', a tag of the type Ascii_String",
        ),
        (
            _screens(NumericDisplay("ND", RECT, tag="Run")),
            [RUN],
            "NumericDisplay 'ND': tag is 'Run', a tag of the type Discrete. Pass a tag that holds a n",
        ),
        (
            _screens(GO, replace(GO, name="Away", screen=5)),
            [],
            "^Screen 4 'Pumps', ChangeScreen 'Away': screen is 5. There is no screen with that "
            "number in screens. In pycmore.screens, that is to=, back= or next=.$",
        ),
        (
            _screens(replace(GO, screen=None)),
            [],
            "ChangeScreen 'Go': screen is None. Pass the number of a screen",
        ),
        (
            _screens(replace(GO, screen=None, extra=(Property(0x36A5, 4),) * 2)),
            [],
            "ChangeScreen 'Go': screen is None",
        ),
        *(
            (
                _screens(replace(ENTRY, tag="Level", keypad=n)),
                [FLOAT],
                f"^Screen 4 'Pumps', NumericEntry 'NE': keypad is {n}. The tag 'Level' is of the "
                "type Floating_PT_32. Pass one of 11004, 11404.$",
            )
            for n in (11001, 11002, 11003, 11402, 11403)
        ),
        *(
            (_screens(replace(ENTRY, keypad=n)), [WORD], f"NumericEntry 'NE': keypad is {n}")
            for n in (0, 1, 11000, 11005, 11006, 11400, 11405)
        ),
        (
            _screens(replace(ENTRY, keypad=None, extra=(Property(0x36C9, 1),) * 2)),
            [WORD],
            "NumericEntry 'NE': extra has the property 0x36c9",
        ),
    ],
)
def test_a_wrong_project_is_refused_and_no_file_changes(
    tmp_path: Path, screens: list[Screen], tags: list[Tag], message: str
) -> None:
    old, absent = tmp_path / "old.eap9", tmp_path / "new.eap9"
    old.write_bytes(b"as it was")
    for path in (old, absent):
        with pytest.raises(ValueError, match=message):
            write_ea9(path, screens, tags)
    assert old.read_bytes() == b"as it was"
    assert os.listdir(tmp_path) == ["old.eap9"]


_TYPE_OF = {
    t: Tag(t.name, t, data_count=2 if t == TagDataType.ASCII_STRING else 1) for t in TagDataType
}
_NUMBERS = [t for t in TagDataType if t not in (TagDataType.DISCRETE, TagDataType.ASCII_STRING)]
_WHOLE_OR_BIT = [
    t for t in TagDataType if t not in (TagDataType.FLOATING_PT_32, TagDataType.ASCII_STRING)
]


@pytest.mark.parametrize(
    ("obj", "path", "accepted"),
    [
        (
            lambda name: replace(ENTRY, display_tag=name),
            "display_tag",
            _NUMBERS,
        ),
        (
            lambda name: replace(ENTRY, decimal_point_tag=name),
            "decimal_point_tag",
            [TagDataType.UNSIGNED_INT_16, TagDataType.BCD_INT_16],
        ),
        (
            lambda name: NumericDisplay("ND", RECT, tag="Word", decimal_point_tag=name),
            "decimal_point_tag",
            [TagDataType.UNSIGNED_INT_16, TagDataType.BCD_INT_16],
        ),
        (
            lambda name: replace(NOTE, visibility=Visibility(tag=name)),
            "visibility.tag",
            _WHOLE_OR_BIT,
        ),
        (
            lambda name: replace(GO, visibility=Visibility(tag=name)),
            "visibility.tag",
            _WHOLE_OR_BIT,
        ),
        (
            lambda name: replace(ENTRY, object_style=EntryStyle.NO_KEYPAD, focus=Focus(tag=name)),
            "focus.tag",
            _WHOLE_OR_BIT,
        ),
        (
            lambda name: replace(ENTRY, notification=Notification(tag=name)),
            "notification.tag",
            [TagDataType.DISCRETE],
        ),
        (
            lambda name: replace(ENTRY, notification=Notification(handshake_tag=name)),
            "notification.handshake_tag",
            [TagDataType.DISCRETE],
        ),
    ],
)
def test_each_field_accepts_only_the_tags_that_the_editor_offers(
    tmp_path: Path, obj: Any, path: str, accepted: list[TagDataType]
) -> None:
    for data_type, tag in _TYPE_OF.items():
        found = _problems(_screens(obj(tag.tag_name)), [tag, WORD])
        if data_type in accepted:
            assert found == [], data_type
        else:
            (problem,) = found
            assert f"': {path} is '{tag.tag_name}', a tag of the type {data_type}." in problem


@pytest.mark.parametrize(
    ("data_type", "datatype", "most"),
    [
        (TagDataType.BCD_INT_16, None, 4),
        (TagDataType.SIGNED_INT_16, None, 5),
        (TagDataType.UNSIGNED_INT_16, None, 5),
        (TagDataType.UNSIGNED_INT_16, 1, 5),
        (TagDataType.UNSIGNED_INT_16, 2, 6),
        (TagDataType.UNSIGNED_INT_16, 3, 4),
        (TagDataType.FLOATING_PT_32, None, 7),
        (TagDataType.BCD_INT_32, None, 8),
        (TagDataType.SIGNED_INT_32, None, 10),
        (TagDataType.UNSIGNED_INT_32, None, 10),
        (TagDataType.UNSIGNED_INT_32, 2, 11),
        (TagDataType.UNSIGNED_INT_32, 3, 8),
    ],
)
def test_a_number_has_at_most_the_digits_of_its_tag(
    tmp_path: Path, data_type: TagDataType, datatype: int | None, most: int
) -> None:
    tag = Tag("N", data_type)
    extra = () if datatype is None else (Property(0x267D, datatype),)
    for cls in (NumericEntry, NumericDisplay):
        fits = cls("x", RECT, tag="N", total_digits=most, extra=extra)
        assert _problems(_screens(fits), [tag]) == []
        if most == 11:
            continue
        (problem,) = _problems(_screens(replace(fits, total_digits=most + 1)), [tag])
        assert problem == (
            f"Screen 4 'Pumps', {cls.__name__} 'x': total_digits is {most + 1}. The tag 'N' is "
            f"of the type {data_type}, and its number has at most {most} digits. Pass "
            f"total_digits of at most {most}. In pycmore.screens, that is digits=."
        )


def test_the_display_tag_sets_the_digits_of_an_entry(tmp_path: Path) -> None:
    tags = [Tag("Long", TagDataType.SIGNED_INT_32), WORD]
    entry = replace(ENTRY, total_digits=9, display_tag="Long")
    assert len(_problems(_screens(entry), tags)) == 1
    used = replace(entry, use_display_tag=True)
    assert _problems(_screens(used), tags) == []


@pytest.mark.parametrize(
    ("screen", "words"),
    [
        (Screen(1, "\ud800"), "Screen 1 '\\ud800': title is not valid."),
        (Screen(1, "", note="a\udfff"), "Screen 1 '': note is not valid."),
        (
            Screen(1, "", (replace(NOTE, extra=(Property(0x625A, "\ud800"),)),)),
            "StaticText 'Note': extra has the property 0x625a, LABELTEXT. It has half",
        ),
        (
            Screen(1, "", (replace(NOTE, extra=(Property(0xE999, ((0, "\udc00"),)),)),)),
            "extra has the property 0xe999. It has half of a surrogate pair (U+DC00)",
        ),
    ],
)
def test_half_of_a_surrogate_pair_is_not_written(
    tmp_path: Path, screen: Screen, words: str
) -> None:
    with pytest.raises(ValueError, match=re.escape(words)):
        write_ea9(tmp_path / "p.eap9", [screen], [])
    assert not list(tmp_path.iterdir())


def test_the_message_lists_every_problem(tmp_path: Path) -> None:
    screens = [Screen(1, "A", (BUTTON,)), Screen(2, "B", (replace(BUTTON, tag="Gone"),))]
    with pytest.raises(ValueError) as caught:
        write_ea9(tmp_path / "a.eap9", screens, [replace(RUN, address="C0")])
    assert str(caught.value).splitlines() == [
        "Tag 'Run': C0 is outside CLICK's C addresses.",
        "Screen 2 'B', PushButton 'PB': tag is 'Gone'. There is no tag with that name in tags.",
    ]


@pytest.mark.parametrize(
    ("screens", "tags"), [([BUTTON], []), (_screens(NOTE), ["Run"]), ([_screens(NOTE)], [])]
)
def test_an_item_of_another_type_is_refused(tmp_path: Path, screens: Any, tags: Any) -> None:
    with pytest.raises(TypeError):
        write_ea9(tmp_path / "a.eap9", screens, tags)
    assert os.listdir(tmp_path) == []


def test_another_file_name_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="does not end in .eap9"):
        write_ea9(tmp_path / "a.cmpv", _screens(NOTE), [])


@pytest.mark.parametrize(("write", "suffix"), [(write_ea9, "eap9"), (write_micro, "mgp")])
def test_the_screens_before_the_path_say_the_right_order(write: Any, suffix: str) -> None:
    with panel(PANEL_7IN) as hmi, screens.screen(1, "Main"):
        pass
    for second in (f"drinks.{suffix}", Path(f"drinks.{suffix}")):
        with pytest.raises(TypeError) as caught:
            write(hmi, second)
        assert str(caught.value) == (
            f"The first argument of {write.__name__} is not a path. Pass the path of the file first and then the "
            f'screens, as in {write.__name__}("drinks.{suffix}", hmi).'
        )
    with pytest.raises(TypeError, match=rf'as in {write.__name__}\("line\.{suffix}", hmi\)\.$'):
        write(hmi.screens, [])


def test_a_tag_with_too_many_uses_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(project, "MAX_SMALL_INT", 1)
    buttons = [replace(BUTTON, name=name) for name in ("A", "B")]
    with pytest.raises(ValueError, match="^Tag 'Run': 2 fields name it. The most is 1.$"):
        write_ea9(tmp_path / "a.eap9", _screens(*buttons), [RUN])


def test_an_object_name_may_be_on_two_screens(tmp_path: Path) -> None:
    screens = [Screen(1, "A", (NOTE,)), Screen(2, "B", (NOTE,))]
    write_ea9(tmp_path / "a.eap9", screens, [])
    assert _read(tmp_path / "a.eap9", []) == screens


def test_the_buttons_between_screens_keep_their_targets(tmp_path: Path) -> None:
    screens = [
        Screen(n, f"Screen {n}", tuple(replace(GO, name=f"To {to}", screen=to) for to in (1, 2, 5)))
        for n in (1, 2, 5)
    ]
    write_ea9(tmp_path / "a.eap9", screens, [])
    assert _read(tmp_path / "a.eap9", []) == screens
    for record in parse_project((tmp_path / "a.eap9").read_bytes()).screens:
        targets = [{p.id: p.value for p in obj.properties}[0x36A5] for obj in record.objects]
        assert targets == [1, 2, 5]


@windows
def test_an_entry_on_a_float_tag_gets_the_keypad_for_it(tmp_path: Path) -> None:
    given = {"A": 11401, "B": None, "C": 11404, "D": 11004}
    entries = [replace(ENTRY, name=n, tag="Level", keypad=k) for n, k in given.items()]
    other = [replace(ENTRY, name="E"), replace(ENTRY, name="F", keypad=None)]
    write_ea9(tmp_path / "a.eap9", _screens(*entries, *other), [WORD, FLOAT])
    (screen,) = _read(tmp_path / "a.eap9", [WORD, FLOAT])
    keypads = {obj.name: obj.keypad for obj in screen.objects if isinstance(obj, NumericEntry)}
    assert keypads == {"A": 11404, "B": 11404, "C": 11404, "D": 11004, "E": 11401, "F": None}


def test_the_corners_of_the_panel_are_inside_it(tmp_path: Path) -> None:
    write_ea9(tmp_path / "a.eap9", _screens(replace(NOTE, rect=Rect(0, 0, 800, 480))), [])


def test_tags_need_windows(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "a.eap9"
    path.write_bytes(b"as it was")
    monkeypatch.setattr(project.sys, "platform", "linux")
    with pytest.raises(JetError, match="only on Windows"):
        write_ea9(path, _screens(BUTTON), [RUN])
    assert path.read_bytes() == b"as it was"
    assert os.listdir(tmp_path) == ["a.eap9"]


def test_a_failed_write_leaves_the_old_file_and_no_other(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "a.eap9"
    path.write_bytes(b"as it was")

    def refuse(*_: object) -> None:
        raise PermissionError("in use")

    monkeypatch.setattr(project.os, "replace", refuse)
    with pytest.raises(PermissionError):
        write_ea9(path, _screens(NOTE), [])
    assert path.read_bytes() == b"as it was"
    assert os.listdir(tmp_path) == ["a.eap9"]


# The Jet database


def _tables(container: Container, folder: Path) -> tuple[list[dict], list[dict]]:
    """Return the rows of the tables Device and Tag."""
    section = container.sections[6]
    assert section is not None
    mdb = folder / "read.mdb"
    mdb.write_bytes(section[48:])
    devices, tags = JetDatabase(mdb).query_many(
        ["SELECT * FROM [Device] ORDER BY [DeviceID]", "SELECT * FROM [Tag] ORDER BY [TagID]"]
    )
    return devices.dicts(), tags.dicts()


@windows
def test_every_tag_of_the_project_is_in_the_database(tmp_path: Path) -> None:
    screens, tags = build_ea9_project()
    path = tmp_path / "a.eap9"
    write_ea9(path, screens, tags)
    file = parse_container(path.read_bytes())
    base = parse_container(BASE)
    base_devices, system = _tables(base, tmp_path)
    devices, rows = _tables(file, tmp_path)
    assert devices == base_devices
    assert [(d["DeviceID"], d["DeviceName"], d["Protocol"]) for d in devices] == [
        (1, INTERNAL_DEVICE, 0),
        (2, "DEV001", CLICK_PROTOCOL),
    ]
    added = rows[: len(tags)]
    assert rows[len(tags) :] == system
    # The tags of a user count from 1, so no number is there twice.
    assert min(row["TagID"] for row in system) == 30001
    for number, (tag, row) in enumerate(zip(tags, added, strict=True), 1):
        address = f"{row['MemoryType']}{row['Address']}"
        assert row["TagID"] == number
        assert (row["TagName"], address) == (tag.tag_name, tag.address)
        assert DATA_TYPES[row["DataType"]] == tag.data_type
        assert row["DeviceID"] == (1 if tag.is_internal else 2)
        assert (row["DataCount"], row["Retentive"]) == (tag.data_count, tag.retentive)
        assert (row["Bit"], row["Flag"], row["ArrayStart"], row["ArrayEnd"]) == (255, 255, 0, 0)
    uses = {row["TagName"]: row["Ref"] for row in added}
    assert (uses["X bit"], uses["C bit"], uses["TXT text"]) == (1, 13, 0)
    section, base_section = file.sections[6], base.sections[6]
    assert section is not None and base_section is not None
    assert section[:48] == base_section[:48]


@windows
def test_the_screens_of_a_project_with_tags_read_back(tmp_path: Path) -> None:
    screens, tags = build_ea9_project()
    for name in ("a.eap9", "b.eap9"):
        write_ea9(tmp_path / name, screens, tags)
    contents = ProjectContents({tag.tag_name: tag for tag in tags}, {s.number for s in screens})
    fitted = [project._fitted(screen, contents) for screen in screens]
    assert _read(tmp_path / "a.eap9", tags) == fitted
    a, b = (parse_container((tmp_path / name).read_bytes()) for name in ("a.eap9", "b.eap9"))
    assert a.screens == b.screens
    assert a.sections[:6] + a.sections[7:] == b.sections[:6] + b.sections[7:]
    assert sorted(os.listdir(tmp_path)) == ["a.eap9", "b.eap9"]


@windows
def test_the_name_of_a_system_tag_is_refused_with_the_other_problems(tmp_path: Path) -> None:
    tags = [RUN, _bit("sys bit on"), _bit("a\nb")]
    with pytest.raises(ValueError) as caught:
        write_ea9(tmp_path / "a.eap9", _screens(BUTTON), tags)
    line_break, system = str(caught.value).splitlines()
    assert system == "Tag 'sys bit on': 'SYS Bit On' is a system tag. Rename the tag."
    assert line_break.startswith("Tag 'a\\nb' has a line break")
    assert os.listdir(tmp_path) == []


@windows
@pytest.mark.parametrize("change", [{"tag_name": "Rum"}, {"address": "C2"}, {"retentive": True}])
def test_a_tag_that_the_database_changed_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: dict[str, Any]
) -> None:
    insert = project.insert_tag

    def changed(tag_id: int, device_id: int, tag: Tag, ref: int, cells: Cells | None) -> Any:
        return insert(tag_id, device_id, replace(tag, **change), ref, cells)

    monkeypatch.setattr(project, "insert_tag", changed)
    with pytest.raises(JetError, match="^Tag 'Run': the database holds .* after the write, not"):
        write_ea9(tmp_path / "a.eap9", _screens(BUTTON), [RUN])
    assert os.listdir(tmp_path) == []


@windows
def test_a_use_count_that_the_database_changed_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    insert = project.insert_tag
    monkeypatch.setattr(project, "insert_tag", lambda n, device, tag, *_: insert(n, device, tag))
    with pytest.raises(JetError, match="^Tag 'Run': the database holds"):
        write_ea9(tmp_path / "a.eap9", _screens(BUTTON), [RUN])
    assert os.listdir(tmp_path) == []


def test_the_command_writes_the_same_base(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in ("USERNAME", "COMPUTERNAME", "USERDOMAIN"):
        monkeypatch.setenv(name, "nobody-here")
    monkeypatch.setattr(ea9_base.Path, "home", lambda: Path("nobody-here"))
    (tmp_path / "blank.eap9").write_bytes(_blank_6_80())
    out = tmp_path / "base.gz"
    assert ea9_base.main([str(tmp_path / "blank.eap9"), "--out", str(out)]) == 0
    assert out.read_bytes()[4:8] == bytes(4)  # The time in the gzip header.
    assert gzip.decompress(out.read_bytes()) == BASE
    assert "base.gz" in capsys.readouterr().out
