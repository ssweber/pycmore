"""Test `read_micro` on projects of `write_micro` and on changed copies of them.

`tests/test_micro_samples.py` reads the samples of AutomationDirect, and `tests/test_micro_fields.py` reads
a project that EA1-PGM saved.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import _micro, micro
from pycmore.ea9._container import MICRO, Container, format_container, parse_container
from pycmore.ea9._fonts import Font, _read_list
from pycmore.ea9._micro import micro_defaults
from pycmore.ea9._object import with_fields
from pycmore.ea9._panels import PANEL_4IN, PANEL_7IN, PANEL_EA3_4IN
from pycmore.ea9._records import (
    ObjectRecord,
    Property,
    format_project,
    parse_project,
)
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import ButtonAction, Condition, Frame
from pycmore.ea9.kinds import CLASSES
from pycmore.ea9.micro import Loss, ScreenProject, read_micro, write_micro
from pycmore.ea9.move import move_screens
from pycmore.ea9.objects import (
    Caption,
    ChangeScreen,
    IndicatorLight,
    NumericDisplay,
    NumericEntry,
    PushButton,
    Range,
    RawObject,
    Screen,
    StaticText,
    StyledObject,
)
from pycmore.ea9.svg import to_svg
from pycmore.live._jet import JetError
from pycmore.tags import Tag, TagDataType

from . import micro_candidates as candidates
from .jet_memory import changed_cell
from .micro_candidates import micro_screen

windows = pytest.mark.skipif(sys.platform != "win32", reason="Tags need the Jet database.")
RECT = Rect(10, 20, 100, 60)
FONT = Font("Arial", 9)
WORD = Tag("WORD", TagDataType.SIGNED_INT_16, "DS1", "DEV001", 107)
BIT = Tag("BIT", TagDataType.DISCRETE, "C1", "DEV001", 107)
TEXT = StaticText("ST", RECT, content=Caption("Text", font=FONT))
ENTRY = NumericEntry("NE", RECT, tag="WORD")

# The most digits of a number of each type
DIGITS = {
    TagDataType.SIGNED_INT_16: 5,
    TagDataType.SIGNED_INT_32: 10,
    TagDataType.UNSIGNED_INT_16: 5,
    TagDataType.UNSIGNED_INT_32: 10,
    TagDataType.BCD_INT_16: 4,
    TagDataType.BCD_INT_32: 8,
    TagDataType.FLOATING_PT_32: 7,
}

LIMITS, HIGHEST, DATATYPE, TARGET = 0x1353, 0x5355, 0x267D, 0x26A4

pytestmark = pytest.mark.usefixtures("jet_memory")


def _write(path: Path, *objects: Any) -> Path:
    """Write a project with *objects* and the tags that they use."""
    used = {getattr(obj, "tag", None) for obj in objects}
    tags = [tag for tag in (WORD, BIT) if tag.tag_name in used]
    write_micro(path / "p.mgp", [micro_screen(1, "Main", objects)], tags, click="serial")
    return path / "p.mgp"


def _change(path: Path, change: Callable[[ObjectRecord], ObjectRecord]) -> ScreenProject:
    """Return what `read_micro` reads after *change* of each object in the file at *path*."""
    project = parse_project(path.read_bytes(), MICRO)
    screens = tuple(
        replace(screen, objects=tuple(change(obj) for obj in screen.objects))
        for screen in project.screens
    )
    path.write_bytes(format_project(replace(project, screens=screens), MICRO))
    return read_micro(path)


def _with(**changes: Any) -> Callable[[ObjectRecord], ObjectRecord]:
    """Return a change that sets the properties of *changes*, such as ``x1353=True``. None removes one."""
    ids = {int(key[1:], 16): value for key, value in changes.items()}

    def change(obj: ObjectRecord) -> ObjectRecord:
        kept = [item for item in obj.properties if item.id not in ids]
        added = [Property(key, value) for key, value in ids.items() if value is not None]
        return replace(obj, properties=(*kept, *added))

    return change


def _only(project: ScreenProject) -> Any:
    ((obj,),) = [screen.objects for screen in project.screens]
    return obj


def _only_named(project: ScreenProject, name: str) -> Any:
    (obj,) = [obj for screen in project.screens for obj in screen.objects if obj.name == name]
    return obj


# What a user gets


def _as_read(obj: Any) -> Any:
    """Return *obj* as `read_micro` returns it.

    `write_micro` changes three settings: `advanced` of a text, `total_digits` of None, and a condition that
    is not equal.
    """
    if isinstance(obj, StaticText):
        # EA1-PGM has no EXTENSION. `StaticText.fitted` sets it again for a text with a condition.
        obj = replace(obj, advanced=False)
    if isinstance(obj, NumericEntry | NumericDisplay) and obj.total_digits is None:
        [tag] = [tag for tag in candidates.TAGS if tag.tag_name == obj.tag]
        obj = replace(obj, total_digits=DIGITS[tag.data_type])
    visibility = obj.visibility
    if visibility.tag in ("C BIT", "X BIT") and visibility.condition is Condition.NOT_EQUAL:
        visibility = replace(visibility, condition=Condition.EQUAL, value=1 - visibility.value)
        obj = replace(obj, visibility=visibility)
    return obj


@pytest.fixture(scope="module")
def candidate(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("candidate") / "p.mgp"
    write_micro(path, candidates.screens(), candidates.TAGS, click="serial")
    return path


@windows
def test_each_object_comes_back_as_it_was_written(candidate: Path) -> None:
    project = read_micro(candidate)
    assert project.losses == ()
    assert (project.panel, project.click) == (PANEL_EA3_4IN, "serial")
    for written, found in zip(candidates.screens(), project.screens, strict=True):
        assert (found.number, found.title) == (written.number, written.title)
        for obj, own in zip(found.objects, written.objects, strict=True):
            assert obj == _as_read(own)


@windows
def test_the_tags_have_the_protocol_of_the_file(candidate: Path) -> None:
    wanted = {
        tag.tag_name: replace(tag, protocol_id=107) if tag.device_name == "DEV001" else tag
        for tag in candidates.TAGS
    }
    assert read_micro(candidate).tags == wanted


@windows
def test_a_second_write_gives_an_equal_project(candidate: Path, tmp_path: Path) -> None:
    first = read_micro(candidate)
    assert first.click is not None
    again = tmp_path / "again.mgp"
    write_micro(again, first.screens, first.tags, click=first.click)
    assert candidates.differences(candidate.read_bytes(), again.read_bytes()) == []
    assert candidates.differences(again.read_bytes(), candidate.read_bytes()) == []
    assert read_micro(again) == first


@windows
def test_the_ethernet_click_is_read(tmp_path: Path) -> None:
    path = tmp_path / "p.mgp"
    write_micro(path, [micro_screen(1, "Main")], [BIT], click="ethernet")
    project = read_micro(path)
    assert (project.click, project.losses) == ("ethernet", ())
    assert project.tags["BIT"].protocol_id == 113


@windows
def test_the_preview_draws_what_was_read(candidate: Path) -> None:
    for screen in read_micro(candidate).screens:
        assert to_svg(screen, PANEL_EA3_4IN).startswith("<svg")


@windows
def test_the_screens_are_in_the_order_of_their_numbers(tmp_path: Path) -> None:
    path = tmp_path / "p.mgp"
    write_micro(path, [micro_screen(1, "One"), micro_screen(7, "Seven")], [], click="serial")
    project = parse_project(path.read_bytes(), MICRO)
    # EA1-PGM reverses the order in the file each time that it saves.
    turned = replace(project, screens=project.screens[::-1])
    path.write_bytes(format_project(turned, MICRO))
    assert [screen.number for screen in read_micro(path).screens] == [1, 7]


# The limits of an entry


@windows
def test_an_entry_without_the_flag_has_no_limits(tmp_path: Path) -> None:
    # EA1-PGM saves this for an entry whose box Range is empty: no flag, no minimum, a maximum of 9999.
    path = _write(tmp_path, ENTRY)
    project = _change(path, _with(x5355=9999.0))
    assert _only(project).range == Range(enabled=False, minimum=None, maximum=9999.0)
    assert project.losses == ()
    # The second write must not turn the limits on.
    write_micro(path, project.screens, project.tags, click="serial")
    ((obj,),) = [s.objects for s in parse_project(path.read_bytes(), MICRO).screens]
    ids = {item.id: item.value for item in obj.properties}
    assert not ids.get(LIMITS)
    assert ids[HIGHEST] == 9999.0


@windows
def test_an_entry_with_the_flag_has_limits(tmp_path: Path) -> None:
    # EA1-PGM leaves out a minimum of 0, because that is its default.
    path = _write(tmp_path, ENTRY)
    project = _change(path, _with(x1353=True, x5355=1800.0))
    assert _only(project).range == Range(enabled=True, minimum=0.0, maximum=1800.0)
    assert project.losses == ()
    write_micro(path, project.screens, project.tags, click="serial")
    assert _only(read_micro(path)).range == Range(enabled=True, minimum=0.0, maximum=1800.0)


@windows
def test_a_missing_maximum_is_not_invented(tmp_path: Path) -> None:
    # Nobody knows which maximum EA1-PGM means here, so `write_micro` must ask for one.
    path = _write(tmp_path, ENTRY)
    project = _change(path, _with(x1353=True))
    assert _only(project).range == Range(enabled=True, minimum=0.0, maximum=None)
    with pytest.raises(ValueError, match="maximum"):
        write_micro(path, project.screens, project.tags, click="serial")


@windows
def test_an_entry_without_its_digits_has_three(tmp_path: Path) -> None:
    # EA1-PGM leaves out a 3, because that is its default.
    path = _write(tmp_path, replace(ENTRY, total_digits=5))
    project = _change(path, _with(x2684=None))
    assert (_only(project).total_digits, project.losses) == (3, ())


@windows
def test_a_setting_with_two_values_is_in_no_field(tmp_path: Path) -> None:
    path = _write(tmp_path, replace(ENTRY, range=Range(True, minimum=5.0, maximum=9.0)))

    def twice(second: float) -> ScreenProject:
        def change(obj: ObjectRecord) -> ObjectRecord:
            others = [item for item in obj.properties if item.id != 0x5354]
            both = Property(0x5354, 5.0), Property(0x5354, second)
            return replace(obj, properties=(*others, *both))

        return _change(path, change)

    same = twice(5.0)
    assert (_only(same).range.minimum, same.losses) == (5.0, ())

    project = twice(6.0)
    # The minimum must not become 0, the default.
    assert _only(project).range.minimum is None
    found = [loss.value for loss in project.losses if "more than one value" in loss.reason]
    assert found == [5.0, 6.0]
    with pytest.raises(ValueError, match="minimum"):
        write_micro(tmp_path / "again.mgp", project.screens, project.tags, click="serial")


@windows
@pytest.mark.parametrize("same_tag", [True, False])
def test_what_an_up_down_does_not_use_is_a_note(tmp_path: Path, same_tag: bool) -> None:
    source = Path(__file__).parent / "fixtures" / "cmore-micro" / "v4.51" / "controls.mgp"
    path = tmp_path / "old.mgp"
    path.write_bytes(source.read_bytes())
    old = read_micro(source)
    write_tag, text, blink, alignment = 0x306B, 0x628B, 0x128C, 0x228F

    def change(obj: ObjectRecord) -> ObjectRecord:
        if obj.name != "UD Both":
            return obj
        ids = {item.id: item.value for item in obj.properties}
        assert not {write_tag, text} & ids.keys()
        tag = ids[0x306A] if same_tag else next(n for n in range(1, 9) if n != ids[0x306A])
        more = (write_tag, tag), (text, "\t".join(["Up"] * 9)), (blink, True), (alignment, 0)
        kept = [item for item in obj.properties if item.id not in (blink, alignment)]
        return replace(obj, properties=(*kept, *(Property(*each) for each in more)))

    new = _change(path, change)
    unused = ["content.alignment", "content.text", "content.text_blink", "write_tag"]
    assert {(loss.name, loss.note) for loss in new.losses} == {("UD Both", True)}
    assert sorted(loss.setting or "" for loss in new.losses) == unused
    assert isinstance(new.losses[0].value, str)  # The name of the tag, and not its number.
    assert new.screens == old.screens

    write_micro(tmp_path / "again.mgp", new.screens, new.tags, click="serial")
    again = read_micro(tmp_path / "again.mgp")
    assert (again.screens, again.losses) == (old.screens, ())

    moved = move_screens(new, PANEL_7IN)
    assert moved.screens == move_screens(old, PANEL_7IN).screens
    assert sorted(loss.setting for loss in moved.losses if loss.setting) == unused


@windows
def test_what_a_recipe_does_not_use_is_a_note(tmp_path: Path) -> None:
    source = Path(__file__).parent / "fixtures" / "cmore-micro" / "v4.51" / "words.mgp"
    path = tmp_path / "old.mgp"
    path.write_bytes(source.read_bytes())
    old = read_micro(source)

    def change(obj: ObjectRecord) -> ObjectRecord:
        if obj.name != "RC Copy":
            return obj
        ids: dict[int, Any] = {item.id: item.value for item in obj.properties}
        (_, word), (_, text) = ids[0xB095]
        ids[0xB095] = (0, word), (1, word), (2, text)  # The first value is a fixed one.
        ids[0xA57B] = (0, 0), *(pair for pair in ids[0xA57B] if pair[0])
        ids[0xD57C] = (0, 1.0), (1, 5.0)  # The second one is a copy.
        ids[0xE57E] = ((2, "Old"),)
        return replace(obj, properties=tuple(Property(*each) for each in ids.items()))

    new = _change(path, change)
    unused = ["numbers", "source_tags", "texts"]
    assert {(loss.name, loss.note) for loss in new.losses} == {("RC Copy", True)}
    assert sorted(loss.setting or "" for loss in new.losses) == unused
    written = [_only_named(project, "RC Copy") for project in (old, new)]
    assert written[0].press_effect() == written[1].press_effect()

    write_micro(
        tmp_path / "again.mgp", new.screens, new.tags, click="serial", messages=new.messages
    )
    again = read_micro(tmp_path / "again.mgp")
    assert (again.screens, again.losses) == (old.screens, ())
    moved = move_screens(new, PANEL_7IN)
    copy = _only_named(moved, "RC Copy")
    assert list(copy.tag_copies()) == [("OTHER WORD", "SET WORD"), ("OTHER TEXT", "NAME TEXT")]
    assert copy.numbers == (1.0,)


@windows
def test_a_flag_that_is_off_is_no_loss(tmp_path: Path) -> None:
    path = _write(tmp_path, ENTRY)
    project = _change(path, _with(x1353=False, x1385=False))
    assert (_only(project).extra, project.losses) == ((), ())


# What the screens cannot say


def _reasons(project: ScreenProject) -> list[str]:
    return [str(loss) for loss in project.losses]


@windows
def test_a_frame_without_a_counterpart_is_a_loss(tmp_path: Path) -> None:
    button = PushButton("PB", RECT, tag="BIT", action=ButtonAction.TOGGLE, frame=25)
    project = _change(_write(tmp_path, button), _with(x21FB=5))
    assert _only(project).frame is None
    assert _reasons(project) == [
        "Screen 1, PushButton 'PB': frame is 5. pycmore has no such value for C-more Micro. The object "
        "does not have it."
    ]


@windows
@pytest.mark.parametrize(
    ("cls", "number"), [(PushButton, 2), (IndicatorLight, 3)], ids=["button", "lamp"]
)
def test_button_1_becomes_raised_and_is_a_loss(tmp_path: Path, cls: Any, number: int) -> None:
    project = _change(
        _write(tmp_path, cls("PB", RECT, tag="BIT", frame="raised")), _with(x21FB=number)
    )
    assert _only(project).frame is Frame.THREE_D_1
    assert _reasons(project) == [
        f"Screen 1, {cls.__name__} 'PB': frame is {number}. This is Button-1 of EA1-PGM. The object has "
        "'raised', and write_micro writes Button-2."
    ]


@windows
def test_a_button_for_another_target_gets_no_screen(tmp_path: Path) -> None:
    names = {0: "power-up", 1: "forward", 2: "previous", 9: "does not know"}
    for target, name in names.items():
        for number in (None, 1):  # With and without a number in the file.
            path = _write(tmp_path, ChangeScreen("SB", RECT, screen=1))
            project = _change(path, _with(x26A4=target, x36A5=number))
            button = _only(project)
            assert button.screen is None
            assert button.extra == (Property(TARGET, target),)
            first = project.losses[-1]
            assert (first.screen, first.name, first.setting) == (1, "SB", "GOTOSCREEN")
            assert first.value == target
            assert name in first.reason
            assert [loss.setting for loss in project.losses[:-1]] == ["screen"] * (
                number is not None
            )
            with pytest.raises(ValueError, match=r"Remove it\."):
                write_micro(path, project.screens, [], click="serial")
            # Without the property, the button must not go to screen 1.
            bare = replace(button, extra=())
            with pytest.raises(ValueError, match="screen"):
                write_micro(path, [micro_screen(1, "Main", (bare,))], [], click="serial")


@windows
def test_a_button_that_names_its_screen_gets_no_screen(tmp_path: Path) -> None:
    path = _write(tmp_path, ChangeScreen("SB", RECT, screen=1))
    project = _change(path, _with(x66A6="Main"))
    assert _only(project).screen is None
    assert {loss.setting for loss in project.losses} == {"screen", "SCREENNAME"}


@windows
def test_a_button_for_a_screen_by_its_number_is_no_loss(tmp_path: Path) -> None:
    path = _write(tmp_path, ChangeScreen("SB", RECT, screen=1))
    project = _change(path, _with(x26A4=3))
    assert (_only(project).screen, _only(project).extra, project.losses) == (1, (), ())


@windows
def test_a_screen_button_without_a_number_goes_to_screen_1(tmp_path: Path) -> None:
    project = _change(_write(tmp_path, ChangeScreen("SB", RECT, screen=1)), _with(x36A5=None))
    assert (_only(project).screen, project.losses) == (1, ())


@windows
def test_a_field_that_the_writer_refuses_is_a_loss(tmp_path: Path) -> None:
    button = PushButton("PB", RECT, tag="BIT", action=ButtonAction.TOGGLE)
    path = _write(tmp_path, button)
    project = _change(path, _with(x23BA=5))
    assert _only(project).press_delay_seconds == 3.0
    (loss,) = project.losses
    assert (loss.setting, loss.value) == ("press_delay_seconds", 3.0)
    assert loss.reason.startswith("write_micro refuses it. ")
    with pytest.raises(ValueError, match="press_delay_seconds"):
        write_micro(path, project.screens, project.tags, click="serial")


@windows
def test_a_font_that_micro_does_not_ship_is_a_loss(tmp_path: Path) -> None:
    path = _write(tmp_path, TEXT)
    data = path.read_bytes()
    first = parse_container(data, MICRO).sections[0]
    assert first is not None
    # The name has the same length, so nothing else moves.
    arial, candy = "Arial".encode("utf-16-le"), "Candy".encode("utf-16-le")
    path.write_bytes(_with_section(data, 0, first.replace(arial, candy)))
    project = read_micro(path)
    assert _only(project).content.font.name == "Candy"
    assert [(loss.setting, loss.name) for loss in project.losses] == [("content.font", "ST")]
    with pytest.raises(ValueError, match="Candy"):
        write_micro(path, project.screens, project.tags, click="serial")


@windows
def test_the_label_of_a_screen_button(tmp_path: Path) -> None:
    # `ChangeScreen` has no field for a label. EA1-PGM saves the text and the font of a hidden one too.
    path = _write(tmp_path, ChangeScreen("SB", RECT, screen=1, content=Caption("Go", font=FONT)))
    hidden = _change(path, _with(x625A="Label", x3132=1))
    assert (_only(hidden).extra, hidden.losses) == ((), ())
    shown = _change(path, _with(x1259=True, x625A="Label", x3132=1))
    assert {item.id for item in _only(shown).extra} == {0x1259, 0x625A, 0x3132}
    # `write_micro` writes the text again, but it cannot know the font of the number.
    assert [loss.value for loss in shown.losses] == [1]


@windows
def test_a_setting_that_can_be_written_again_is_no_loss(tmp_path: Path) -> None:
    path = _write(tmp_path, ChangeScreen("SB", RECT, screen=1))
    project = _change(path, _with(x276D=3))  # The function key of the button.
    assert _only(project).extra == (Property(0x276D, 3),)
    assert project.losses == ()
    write_micro(path, project.screens, project.tags, click="serial")
    assert read_micro(path) == project


@windows
def test_the_number_of_the_data_type(tmp_path: Path) -> None:
    path = _write(tmp_path, ENTRY)
    assert _only(read_micro(path)).extra == ()
    # The user chose another one in EA1-PGM. The entry keeps it.
    project = _change(path, _with(x267D=4))
    assert _only(project).extra == (Property(DATATYPE, 4),)
    assert project.losses == ()
    # The file has none, and `write_micro` would add one.
    project = _change(path, _with(x267D=None))
    assert _only(project).extra == ()
    assert [(loss.setting, loss.value) for loss in project.losses] == [("DATATYPE", None)]


@windows
def test_another_order_of_the_controls_is_a_loss(tmp_path: Path) -> None:
    buttons = [ChangeScreen(f"SB {n}", Rect(4 + 110 * n, 4, 100, 60), screen=1) for n in range(3)]
    path = _write(tmp_path, *buttons)

    def order(*numbers: int) -> ScreenProject:
        places = {f"SB {n}": number for n, number in enumerate(numbers)}
        return _change(path, lambda obj: _with(x2778=places[str(obj.name)])(obj))

    # Only the order counts, not the numbers.
    assert order(2, 7, 40).losses == ()
    (loss,) = order(3, 1, 2).losses
    assert (loss.screen, loss.kind) == (1, "Controls")


@windows
def test_the_objects_of_a_group_are_on_the_screen(tmp_path: Path) -> None:
    other = replace(TEXT, name="ST 2", rect=Rect(200, 20, 100, 60))
    path = _write(tmp_path, TEXT, other)
    project = parse_project(path.read_bytes(), MICRO)
    (screen,) = project.screens
    group = ObjectRecord("Group", (10, 20, 300, 80), (Property(0x61F6, "Group1"),), screen.objects)
    path.write_bytes(
        format_project(replace(project, screens=(replace(screen, objects=(group,)),)), MICRO)
    )
    found = read_micro(path)
    assert found.screens[0].objects == (TEXT, other)
    assert _reasons(found) == [
        "Screen 1, Group 'Group1': Its objects are on the screen without it."
    ]


@windows
def test_another_type_is_a_raw_object(tmp_path: Path) -> None:
    path = _write(tmp_path, TEXT)
    # EA9 has a type with this name too. `write_ea9` must not take the object for one of those.
    project = _change(path, lambda obj: replace(obj, type_name="Switch"))
    raw = _only(project)
    assert isinstance(raw, RawObject)
    assert raw.record.type_name == "TxSwitch"
    assert [(loss.kind, loss.name) for loss in project.losses] == [("Switch", "ST")]
    with pytest.raises(ValueError):
        write_micro(path, project.screens, [], click="serial")


@windows
def test_a_font_that_a_font_cannot_hold_is_named(tmp_path: Path) -> None:
    path = _write(tmp_path, TEXT)
    data = path.read_bytes()
    project = parse_project(data, MICRO)
    first = project.sections[0]
    assert first is not None
    (entry,), end = _read_list(first)
    # The last four bytes of an entry are its character set, its size and its flags.
    changed = first[: end - 4] + b"\x02" + first[end - 3 :]
    assert _read_list(changed)[0] == [replace(entry, charset=2)]
    path.write_bytes(_with_section(data, 0, changed))
    found = read_micro(path)
    assert _only(found).content.font is None
    (loss,) = found.losses
    assert loss.setting == "content.font"
    assert "'Arial' with the character set 2" in loss.reason


@windows
def test_a_tag_of_a_bit_in_a_word_names_its_objects(tmp_path: Path) -> None:
    path = _write(tmp_path, PushButton("PB", RECT, tag="BIT", action=ButtonAction.TOGGLE))
    with changed_cell("Tag", {"TagName": "BIT"}, "Bit", 3):
        project = read_micro(path)
    assert "BIT" not in project.tags
    assert _only(project).tag == "BIT"
    tag, button = project.losses
    assert (tag.kind, tag.name) == ("Tag", "BIT")
    assert "it uses a bit of a word" in tag.reason
    assert str(button).startswith(
        "Screen 1, PushButton 'PB': write_micro refuses it: tag is 'BIT'."
    )


@windows
def test_an_object_that_the_writer_refuses_is_a_loss(tmp_path: Path) -> None:
    path = _write(tmp_path, TEXT)
    project = _change(path, lambda obj: replace(obj, rect=(-20, 20, 80, 80)))
    (loss,) = project.losses
    assert (loss.kind, loss.name, loss.setting) == ("StaticText", "ST", None)
    assert "its rectangle starts at (-20, 20)." in loss.reason
    with pytest.raises(ValueError, match="starts at"):
        write_micro(path, project.screens, project.tags, click="serial")


@windows
@pytest.mark.parametrize(
    "rect",
    [(400, 20, 500, 80), (10, 250, 110, 310), (600, 400, 700, 460), (0, 0, 32767, 32767)],
    ids=["right", "bottom", "outside", "largest"],
)
def test_an_object_past_the_edge_is_kept(tmp_path: Path, rect: tuple[int, ...]) -> None:
    path = _write(tmp_path, ENTRY)
    project = _change(path, lambda obj: replace(obj, rect=rect))
    found = _only(project).rect
    assert (found.x, found.y, found.right, found.bottom) == rect
    assert project.losses == ()
    # The gray area of the preview is 16 pixels larger than what it has to show.
    width, height = max(480, rect[2]) + 16, max(272, rect[3]) + 16
    assert f'width="{width}" height="{height}"' in to_svg(project.screens[0], project.panel)

    write_micro(path, project.screens, project.tags, click="serial")
    assert read_micro(path) == project


@windows
def test_another_setting_of_the_plc_is_a_loss(tmp_path: Path) -> None:
    path = _write(tmp_path, TEXT)
    micro._base_plc("serial")  # It reads the table Device of the base, which must not change.
    with changed_cell("Device", {"DeviceName": "DEV001"}, "Addr", 9):
        project = read_micro(path)
    assert project.click == "serial"
    assert [(loss.kind, loss.setting, loss.value) for loss in project.losses] == [
        ("PLC", "Addr", 9)
    ]


@windows
def test_another_plc_is_a_loss(tmp_path: Path) -> None:
    path = _write(tmp_path, TEXT)
    with changed_cell("Device", {"DeviceID": 2}, "Protocol", 100):
        project = read_micro(path)
    assert project.click is None
    assert [(loss.kind, loss.value) for loss in project.losses] == [("PLC", 100)]


@windows
@pytest.mark.parametrize(
    ("panel_type", "size", "reason"),
    [
        (13, (600, 800), "write_micro does not write for this panel."),
        (9, (240, 320), "write_micro writes for an EA3-T6CL instead."),
    ],
)
def test_another_panel_is_a_loss(
    tmp_path: Path, panel_type: int, size: tuple[int, int], reason: str
) -> None:
    path = _write(tmp_path, TEXT)
    data = path.read_bytes()
    first = bytearray(parse_container(data, MICRO).sections[0] or b"")
    first[_micro.PANEL_TYPE_AT] = panel_type
    path.write_bytes(_with_section(data, 0, bytes(first)))
    project = read_micro(path)
    assert (project.panel.width, project.panel.height, project.panel.micro) == (*size, True)
    assert project.screens[0].panel == project.panel
    assert _reasons(project) == [f"Panel '{size[0]} x {size[1]}': {reason}"]


@windows
@pytest.mark.parametrize("number", [1, 2, 3, 4, 5, 7, 8])
def test_a_change_in_another_section_is_a_loss(tmp_path: Path, number: int) -> None:
    path = _write(tmp_path, TEXT)
    data = path.read_bytes()
    section = parse_container(data, MICRO).sections[number]
    if section is None:
        pytest.skip("A blank project has no such section.")
    path.write_bytes(_with_section(data, number, section + b"\x01"))
    # The second section must end with the alarms.
    alarms = ["Alarms"] if number == 1 else []
    assert [loss.kind for loss in read_micro(path).losses] == [*alarms, "Section"]


# Errors


def test_a_file_that_is_no_project_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "p.mgp"
    path.write_bytes(b"This is not a project.")
    with pytest.raises(ValueError, match=r"pycmore cannot read .*p\.mgp"):
        read_micro(path)


@windows
def test_a_damaged_database_names_the_file(tmp_path: Path) -> None:
    path = tmp_path / "damaged.mgp"
    data = format_container(micro._base("serial"), MICRO)
    section = parse_container(data, MICRO).sections[6]
    assert section is not None
    path.write_bytes(_with_section(data, 6, section[:48] + b"\xff" * (len(section) - 48)))
    with pytest.raises(JetError, match=r"damaged\.mgp") as caught:
        read_micro(path)
    assert caught.value.nothing_written


@windows
def test_an_error_in_the_blank_project_names_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "p.mgp"
    path.write_bytes(format_container(micro._base("serial"), MICRO))

    def fail(click: object) -> None:
        raise JetError("The Jet worker did not answer.", nothing_written=True)

    monkeypatch.setattr(micro, "_base_plc", fail)
    with pytest.raises(JetError, match=r"p\.mgp.*did not answer"):
        read_micro(path)


def test_an_unknown_panel_is_refused(tmp_path: Path) -> None:
    data = format_container(micro._base("serial"), MICRO)
    first = bytearray(parse_container(data, MICRO).sections[0] or b"")
    first[_micro.PANEL_TYPE_AT] = 99
    path = tmp_path / "p.mgp"
    path.write_bytes(_with_section(data, 0, bytes(first)))
    with pytest.raises(ValueError, match="which has the type 99"):
        read_micro(path)


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has the Jet database.")
def test_without_windows_the_error_says_why(tmp_path: Path) -> None:
    path = tmp_path / "p.mgp"
    path.write_bytes(format_container(micro._base("serial"), MICRO))
    with pytest.raises(JetError, match="only on Windows"):
        read_micro(path)


def test_a_loss_without_a_setting_has_a_short_text() -> None:
    assert str(Loss(None, "Table", "Message", "Why.")) == "Table 'Message': Why."


# The table


@pytest.mark.parametrize("name", _micro.TYPES)
def test_no_two_values_of_ea9_have_one_number_in_micro(name: str) -> None:
    # Otherwise the reader could not tell which of the two an object had.
    kind = _micro.TYPES[name]
    for key in kind.settings:
        numbers = [n for n in (_micro._values(kind, key) or {}).values() if n is not None]
        assert len(numbers) == len(set(numbers)), f"{key:#06x}"


def test_a_required_default_belongs_to_a_field() -> None:
    for name, kind in _micro.TYPES.items():
        cls: type[StyledObject] = CLASSES[name]
        assert set(kind.defaults) <= {prop.id for prop in cls.SETTINGS}


def _with_section(data: bytes, number: int, section: bytes) -> bytes:
    container: Container = parse_container(data, MICRO)
    sections = list(container.sections)
    sections[number] = section
    return format_container(replace(container, sections=tuple(sections)), MICRO)


def test_the_preview_of_a_micro_has_the_defaults_of_ea1_pgm() -> None:
    entry = NumericEntry("NE", Rect(10, 10, 100, 60), tag="WORD", total_digits=3)
    defaults = {path: value for path, value in micro_defaults(entry).items() if value is not None}
    assert defaults["value.back_color"] == 12
    screens = [Screen(1, "Main", (obj,)) for obj in (entry, with_fields(entry, defaults))]
    pictures = [to_svg(screen, PANEL_EA3_4IN) for screen in screens]
    assert pictures[0] == pictures[1]
    # C-more 9.03 has other defaults, and nobody has read them.
    assert to_svg(screens[0], PANEL_4IN) != to_svg(screens[1], PANEL_4IN)
