"""Test `write_micro`, and the screens of `pycmore.ea9.build` for a C-more Micro."""

from __future__ import annotations

import re
import sys
import warnings
from collections.abc import Callable
from dataclasses import replace
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Literal, get_args

import pytest

from pycmore.ea9 import _micro, build, micro
from pycmore.ea9._calls import KINDS
from pycmore.ea9._container import MICRO, parse_container
from pycmore.ea9._convert import _all_names, _object_record
from pycmore.ea9._draw import hex_color
from pycmore.ea9._fonts import MICRO_FONTS, Font, _read_list
from pycmore.ea9._images import Picture
from pycmore.ea9._object import ProjectContents, StyledObject, Visibility
from pycmore.ea9._records import (
    ObjectRecord,
    ProjectRecord,
    Property,
    format_project,
    parse_project,
)
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import Alignment, ButtonAction, Condition, FrameName, Maps, SoundType
from pycmore.ea9.build import (
    PANEL_4IN,
    PANEL_7IN,
    PANEL_EA3_4IN,
    LayoutError,
    LayoutWarning,
    box,
    button,
    circle,
    grid,
    group,
    lamp,
    line,
    numeric_display,
    numeric_entry,
    panel,
    row,
    screen,
    screen_button,
    screen_list,
    selector,
    switch,
    text,
)
from pycmore.ea9.kinds import CLASSES
from pycmore.ea9.kinds.pictures import AnimationBitmap, StaticBitmap
from pycmore.ea9.kinds.shapes import Circle, Line, LineStyle, Rectangle
from pycmore.ea9.kinds.up_downs import IncDecValue
from pycmore.ea9.micro import read_micro, write_micro
from pycmore.ea9.objects import (
    Caption,
    ChangeScreen,
    EntryStyle,
    IndicatorLight,
    Label,
    NumericEntry,
    PushButton,
    Screen,
    StaticText,
)
from pycmore.ea9.project import write_ea9
from pycmore.ea9.svg import to_svg
from pycmore.ea9.themes import CLASSIC, PLANT_DARK, PLANT_LIGHT
from pycmore.live._jet import JetDatabase, JetError
from pycmore.tags import INTERNAL_DEVICE, Tag, TagDataType

from . import micro_candidates as candidates
from .ea9_reports import report
from .micro_candidates import micro_screen
from .test_ea9_feel import PICTURES as FILES

T = TagDataType
RECT = Rect(10, 20, 100, 60)
PAGE = Path(__file__).resolve().parents[1] / "docs" / "research" / "micro-screens.md"
BIT = Tag("BIT", T.DISCRETE, "C1", "DEV001", 113)
CHANGE = ChangeScreen("Go", RECT, screen=1)
windows = pytest.mark.skipif(sys.platform != "win32", reason="Tags need the Jet database.")


def _project(path: Path, *screens: Screen, tags: Any = (), click: Any = "serial") -> ProjectRecord:
    write_micro(path / "p.mgp", screens, tags, click=click)
    return parse_project((path / "p.mgp").read_bytes(), MICRO)


def _properties(obj: ObjectRecord) -> dict[int, Any]:
    return {item.id: item.value for item in obj.properties}


def _refused(*objects: Any, tags: Any = (), number: int = 1) -> list[str]:
    screens = (micro_screen(number, "Main", objects),)
    with TemporaryDirectory() as folder, pytest.raises(ValueError) as caught:
        if tags and sys.platform != "win32":
            # `write_micro` needs the Jet database for tags, but its checks do not.
            micro._check(screens, {tag.tag_name: tag for tag in tags}, {})
        write_micro(Path(folder) / "p.mgp", screens, tags, click="serial")
    return str(caught.value).splitlines()


# The project


@windows
def test_a_project_has_every_setting_and_tag(tmp_path: Path) -> None:
    path = tmp_path / "p.mgp"
    write_micro(path, candidates.screens(), candidates.TAGS, click="serial")
    project = parse_project(path.read_bytes(), MICRO)
    assert [s.number for s in project.screens] == list(range(1, 12))
    for written, record in zip(candidates.screens(), project.screens, strict=True):
        assert [o.name for o in record.objects] == [
            getattr(o, "name", None) for o in written.objects
        ]
        for obj, item in zip(written.objects, record.objects, strict=True):
            assert item.type_name == _micro.TYPES[type(obj).__name__].name
            # Nothing is lost: each setting has a property, except those that C-more Micro does not need.
            wanted = {
                p.id
                for p in getattr(obj, "SETTINGS", ())
                if p.path not in ("keypad", "advanced", "write_tag", "rollover")
                and p.rule.is_set(candidates.get_field(obj, p.path))
            }
            assert wanted <= _properties(item).keys()
    rows = {row["TagName"]: row for n, row in candidates.tag_rows(project).items() if n < 30001}
    assert list(rows) == [tag.tag_name for tag in candidates.TAGS]
    assert (rows["C BIT"]["MemoryType"], rows["C BIT"]["Address"]) == ("C", "0123")
    assert rows["TXT TEXT"]["DataCount"] == 40


def test_the_candidate_uses_each_setting() -> None:
    assert not any(candidates.unused_settings().values()), candidates.unused_settings()


@windows
@pytest.mark.parametrize("click", micro._CLICKS)
def test_the_click_is_the_one_of_the_base(
    tmp_path: Path, click: Literal["serial", "ethernet"]
) -> None:
    # `write_ea9` has numbers of EA9 for a CLICK on the serial port. They must not get into an .mgp.
    write_micro(tmp_path / "p.mgp", [micro_screen(1, "Main", (CHANGE,))], [BIT], click=click)
    projects = [
        micro._base(click),
        parse_container((tmp_path / "p.mgp").read_bytes(), MICRO),
    ]
    rows = []
    for number, project in enumerate(projects):
        section = project.sections[6]
        assert section is not None
        database = tmp_path / f"{number}.mdb"
        database.write_bytes(section[48:])
        rows.append(JetDatabase(database).query("SELECT * FROM [Device] ORDER BY [DeviceID]"))
    assert rows[0] == rows[1]


def test_a_tag_of_another_plc_is_refused_without_advice_for_ea9() -> None:
    # `write_ea9` advises to pass workspace=, which `write_micro` does not have.
    (found,) = _refused(CHANGE, tags=[replace(BIT, device_name="PLC1", protocol_id=100)])
    assert "the PLC 'PLC1' with the protocol 100, which is not a CLICK." in found
    assert "workspace" not in found


@windows
@pytest.mark.parametrize("click", ["serial", "ethernet"])
def test_the_click_has_the_device_name_of_its_tags(tmp_path: Path, click: Any) -> None:
    tags = [replace(BIT, device_name="PLC"), Tag("INSIDE", T.DISCRETE)]
    _project(tmp_path, micro_screen(1, "Main", (CHANGE,)), tags=tags, click=click)
    project = read_micro(tmp_path / "p.mgp")
    assert (project.click, project.losses) == (click, ())
    assert {name: tag.device_name for name, tag in project.tags.items()} == {
        "BIT": "PLC",
        "INSIDE": INTERNAL_DEVICE,
    }


@windows
def test_a_tag_name_is_written_in_capitals(tmp_path: Path) -> None:
    # EA1-PGM made LOWER TEMPÉRATURE of Lower Température in an import of a tag CSV. The project cannot have a
    # letter whose capital is not in cp1252.
    names = {"Lower Température": "LOWER TEMPÉRATURE", "Maß µÿ_1": "MAß µŸ_1"}
    objects = [
        PushButton(f"PB{n}", replace(RECT, y=80 * n), tag=name) for n, name in enumerate(names)
    ]
    tags = [Tag(name, T.DISCRETE) for name in names]
    _project(tmp_path, micro_screen(1, "Main", tuple(objects)), tags=tags)
    project = read_micro(tmp_path / "p.mgp")
    assert set(project.tags) == set(names.values())
    assert [obj.tag for obj in project.screens[0].objects if isinstance(obj, PushButton)] == [
        *names.values()
    ]


def test_two_tags_that_differ_only_in_capitals_are_refused() -> None:
    (found,) = _refused(CHANGE, tags=[BIT, replace(BIT, tag_name="Bit")])
    assert "Tag 'Bit': its name differs from the tag 'BIT' only in case." in found


def test_tags_of_two_clicks_are_refused() -> None:
    other = replace(BIT, tag_name="OTHER", device_name="PLC")
    (found,) = _refused(CHANGE, tags=[BIT, other])
    assert "The tags belong to the CLICKs 'DEV001', 'PLC'." in found


@windows
def test_the_comparison_notices_each_lost_setting(tmp_path: Path) -> None:
    # EA1-PGM leaves a default out, so each setting also needs another value in the candidate.
    write_micro(tmp_path / "p.mgp", candidates.screens(), candidates.TAGS, click="serial")
    assert candidates.unnoticed_losses((tmp_path / "p.mgp").read_bytes()) == []


@windows
def test_the_comparison_notices_another_order(tmp_path: Path) -> None:
    objects = (Rectangle("BX", RECT, fill=False), CHANGE)
    project = _project(tmp_path, micro_screen(1, "Main", objects))
    written = (tmp_path / "p.mgp").read_bytes()
    assert candidates.differences(written, format_project(project, MICRO)) == []
    (page,) = project.screens
    other = replace(project, screens=(replace(page, objects=page.objects[::-1]),))
    (found,) = candidates.differences(written, format_project(other, MICRO))
    assert found == "screen 1 '': order ['BX', 'Go'] -> ['Go', 'BX']"


@windows
@pytest.mark.parametrize("protocol", [107, 113])
def test_a_tag_can_have_the_protocol_of_either_connection(tmp_path: Path, protocol: int) -> None:
    lit = PushButton("PB", RECT, tag="BIT")
    tags = [replace(BIT, protocol_id=protocol)]
    project = _project(tmp_path, micro_screen(1, "Main", (lit,)), tags=tags)
    assert candidates.tag_rows(project)[1]["DeviceID"] == 2


def test_another_protocol_is_refused() -> None:
    (problem,) = _refused(StaticText("ST", RECT), tags=[replace(BIT, protocol_id=5)])
    assert "the PLC 'DEV001' with the protocol 5, which is not a CLICK." in problem


def test_the_type_of_a_screen_button_has_another_name(tmp_path: Path) -> None:
    go = ChangeScreen("SB", RECT, screen=1)
    project = _project(tmp_path, micro_screen(1, "Main", (go,)))
    assert project.screens[0].objects[0].type_name == "ScreenChangePushButton"


@windows
@pytest.mark.parametrize(
    ("theme", "frames"),
    [(PLANT_LIGHT, (1, 2)), (CLASSIC, (3, 4)), (replace(PLANT_LIGHT, frame="double"), (4, 5))],
    ids=["simple", "raised", "double"],
)
def test_a_frame_has_the_number_of_c_more_micro(
    tmp_path: Path, theme: Any, frames: tuple[int, int]
) -> None:
    with panel(PANEL_EA3_4IN, theme) as hmi, screen(1, "A", title_bar=False), build.grid(2):
        screen_button("Go", to=1, grow=1)
        button("Go", tag="BIT", grow=1)
        lamp("On", tag="BIT", grow=1)
    project = _project(tmp_path, *hmi.screens, tags=[BIT])
    found = [_properties(obj)[0x21FB] for obj in project.screens[0].objects]
    # The frames of a button have other numbers, because a button cannot have the frame None.
    assert found == [frames[0], frames[0], frames[1]]


def test_a_regular_font_has_no_flags(tmp_path: Path) -> None:
    obj = StaticText("ST", RECT, content=Caption(text="A", font=Font("Arial", 11)))
    section = _project(tmp_path, micro_screen(1, "Main", (obj,))).sections[0]
    assert section is not None
    assert [(font.name, font.size, font.flags) for font in _read_list(section)[0]] == [
        ("Arial", 11, 0)
    ]


@windows
def test_only_what_an_operator_presses_has_an_order(tmp_path: Path) -> None:
    with panel(PANEL_EA3_4IN) as hmi:
        for number in (1, 2):
            with screen(number, "A"), build.grid(3):
                text("A")
                button("B", tag="BIT", grow=1)
                lamp("C", tag="BIT", grow=1)
                screen_button("D", to=1, grow=1)
                numeric_display("E", tag="WORD", grow=1)
                numeric_entry("F", tag="WORD", grow=1)
    word = Tag("WORD", T.UNSIGNED_INT_16)
    project = _project(tmp_path, *hmi.screens, tags=[BIT, word])
    for record in project.screens:
        orders = {o.type_name: _properties(o).get(0x2778) for o in record.objects}
        assert orders == {
            "StaticText": None,
            "PushButton": 1,
            "IndicatorLight": None,
            "ScreenChangePushButton": 2,
            "NumericDisplay": None,
            "NumericEntry": 3,
        }


@windows
def test_a_number_has_the_data_type_of_its_tag(tmp_path: Path) -> None:
    wanted = {
        T.SIGNED_INT_16: 0,
        T.SIGNED_INT_32: 0,
        T.UNSIGNED_INT_16: None,
        T.UNSIGNED_INT_32: None,
        T.BCD_INT_16: 4,
        T.BCD_INT_32: 4,
        T.FLOATING_PT_32: 5,
    }
    tags = [Tag(t.name, t) for t in wanted]
    entries = [
        NumericEntry(f"NE {t.name}", Rect(10, 30 * n, 90, 20), tag=t.name)
        for n, t in enumerate(wanted)
    ]
    project = _project(tmp_path, micro_screen(1, "Main", tuple(entries)), tags=tags)
    found = [_properties(obj) for obj in project.screens[0].objects]
    assert [each.get(0x267D) for each in found] == list(wanted.values())
    assert not any(0x36C9 in each for each in found)  # The keypad is that of the system.


@windows
def test_the_data_type_is_that_of_the_number_on_the_object(tmp_path: Path) -> None:
    tags = [Tag("WRITTEN", T.UNSIGNED_INT_16), Tag("SHOWN", T.FLOATING_PT_32)]
    obj = NumericEntry("NE", RECT, tag="WRITTEN", use_display_tag=True, display_tag="SHOWN")
    unused = replace(obj, name="NE2", rect=Rect(10, 90, 90, 20), use_display_tag=False)
    project = _project(tmp_path, micro_screen(1, "Main", (obj, unused)), tags=tags)
    assert [_properties(o).get(0x267D) for o in project.screens[0].objects] == [5, None]


@windows
def test_extra_can_choose_the_data_type(tmp_path: Path) -> None:
    obj = NumericEntry("NE", RECT, tag="N", extra=(Property(0x267D, 3),))
    project = _project(
        tmp_path, micro_screen(1, "Main", (obj,)), tags=[Tag("N", T.UNSIGNED_INT_16)]
    )
    values = [p.value for p in project.screens[0].objects[0].properties if p.id == 0x267D]
    assert values == [3]


# What C-more Micro does not have


@pytest.mark.parametrize(
    ("obj", "problem"),
    [
        (
            PushButton("X", RECT, tag="BIT", locked=True),
            "locked is True. A PushButton does not have",
        ),
        (
            PushButton("X", RECT, tag="BIT", password=True),
            "password is True. A PushButton does not have",
        ),
        (PushButton("X", RECT, tag="BIT", sound=SoundType.BEEP), "sound is "),
        (
            PushButton("X", RECT, tag="BIT", on=Caption(back_blink=True)),
            "on.back_blink is True. A PushButton does not have",
        ),
        (
            PushButton("X", RECT, tag="BIT", frame=4),
            "frame is 'classic'. In C-more Micro, it can be only one of 'simple', 'raised', 'double', "
            "'default'.",
        ),
        (
            NumericEntry("X", RECT, tag="W", keypad=11402),
            "keypad is 11402. In C-more Micro, it can be",
        ),
        (
            NumericEntry("X", RECT, tag="W", object_style=EntryStyle.NO_KEYPAD),
            "it can be only 'keypad'.",
        ),
        (
            PushButton("X", RECT, tag="BIT", extra=(Property(0x141C, True),)),
            "It has the property 0x141c, PASSWORDMASTER. A PushButton does not have it",
        ),
        (
            PushButton("X", RECT, tag="BIT", extra=(Property(0x2778, 1),)),
            "It has the property 0x2778. pycmore calculates it.",
        ),
        (
            IndicatorLight("X", RECT, tag="BIT", extra=(Property(0x3773, 1),)),
            "It has the property 0x3773. EA1-PGM calculates it.",
        ),
        (
            ChangeScreen("X", RECT, screen=1, extra=(Property(0x13ED, True),)),
            "It has the property 0x13ed, INTERLOCK. A ChangeScreen does not have it",
        ),
        (
            IndicatorLight("X", RECT, tag="BIT", extra=(Property(0x141C, True),)),
            "It has the property 0x141c, PASSWORDMASTER. An IndicatorLight does not have it",
        ),
        (
            NumericEntry("X", RECT, tag="W", password=True),
            "password is True. A NumericEntry does not have",
        ),
        (
            PushButton("X", RECT, tag="BIT", frame=0),
            "frame is 'none'. In C-more Micro, it can be only one of 'simple', 'raised', ",
        ),
        (
            PushButton("X", RECT, tag="BIT", press_delay=True),
            "press_delay is True. EA1-PGM does not show this delay in its dialog",
        ),
        (
            PushButton("X", RECT, tag="BIT", release_delay=True),
            "release_delay is True. EA1-PGM does not show this delay in its dialog",
        ),
        (
            PushButton("X", RECT, tag="BIT", action=ButtonAction.MOMENTARY_ON, release_delay=True),
            "nobody knows what a C-more Micro does with it. Leave it out.",
        ),
        (
            PushButton("X", RECT, tag="BIT", release_delay_seconds=4),
            "release_delay_seconds is 4. EA1-PGM does not show this delay in its dialog",
        ),
        (
            NumericEntry("X", RECT, tag="W", extra=(Property(0x13B9, True),)),
            "It has the property 0x13b9, ONDELAY. EA1-PGM does not show this delay",
        ),
        (
            Rectangle("X", RECT, on_color=50, off_color=24),
            "off_color is 24. A Rectangle does not have this setting in C-more Micro.",
        ),
        (Circle("X", RECT, off_color=24), "off_color is 24. A Circle does not have this setting"),
        (Rectangle("X", RECT, tag="BIT"), "tag is 'BIT'. A Rectangle does not have this setting"),
        (Rectangle("X", RECT, angle=180), "angle is 180. A Rectangle does not have this setting"),
        (
            Circle("X", RECT, line_style=LineStyle.DOT),
            "In C-more Micro, it can be only 'solid'.",
        ),
        (
            NumericEntry("X", RECT, tag="W", label=Label(back_effect=16)),
            "label.back_effect is 'horizontal_1'. A NumericEntry does not have this setting",
        ),
        (
            StaticText("X", RECT, content=Caption(back_effect=112)),
            "content.back_effect is 'mixed_1'. In C-more Micro, it can be only one of "
            "'solid', 'horizontal_1', ",
        ),
        (Circle("X", RECT, tag="BIT"), "tag is 'BIT'. A Circle does not have this setting"),
        (Line("X", RECT, on_color=3), "on_color is 3. A Line does not have this setting"),
        (Line("X", RECT, fill=True), "fill is True. A Line does not have this setting"),
    ],
)
def test_a_setting_or_value_that_is_missing_is_refused(obj: Any, problem: str) -> None:
    (found,) = _refused(obj, tags=[BIT, Tag("W", T.UNSIGNED_INT_16)])
    assert found.startswith(f"Screen 1 'Main', {type(obj).__name__} 'X': ")
    assert problem in found


@pytest.mark.parametrize(
    ("function", "tag"), [(button, "BIT"), (numeric_entry, "N")], ids=["button", "numeric_entry"]
)
def test_the_builder_does_not_say_how_to_set_a_password(function: Any, tag: str) -> None:
    # C-more Micro has no password, so the advice of the other panels is wrong here.
    (found,) = _problems(lambda: function("Go", tag=tag, settings={"password": True}))
    assert "does not have this setting in C-more Micro. Leave it out." in found


@pytest.mark.parametrize("role", ["warning", "fault"])
def test_a_button_with_a_lamp_has_the_roles_of_a_lamp(role: Any) -> None:
    (error,) = _problems(lambda: button("Go", tag="BIT", role=role))
    assert "Only a button with a lamp has this role. Pass lamp= with the bit" in error
    _screen(lambda: button("Go", tag="BIT", lamp="B", role=role))


@pytest.mark.parametrize("path", ["read_tag", "write_tag"])
def test_an_up_down_writes_only_the_tag_that_c_more_micro_uses(path: str) -> None:
    tags = [Tag("W", T.SIGNED_INT_16), Tag("V", T.SIGNED_INT_16)]
    both = IncDecValue("X", RECT, read_tag="W", write_tag="W")
    contents = ProjectContents({tag.tag_name: tag for tag in tags}, set(), micro=True)
    fitted = replace(both, read_tag=None).fitted(contents)
    maps = Maps({"W": 1, "V": 2}, {}, {})
    record = _object_record(fitted, maps, _all_names(maps))
    written = {
        i.id: i.value for i in _micro.micro_record(fitted, record, contents.tags, 1).properties
    }
    assert (written[0x306A], 0x306B in written, 0x1749 in written) == (1, False, False)

    (error,) = _refused(replace(both, **{path: "V"}), tags=tags)
    assert "C-more Micro has one tag for this and for write_tag, which is" in error
    assert error.endswith("Leave read_tag out.")
    alone = replace(both, read_tag=None)
    micro._check((micro_screen(1, "Main", (alone,)),), contents.tags, {})


def test_the_number_of_an_up_down_cannot_start_again_at_its_other_end() -> None:
    (error,) = _problems(lambda: build.up_down("S", tag="W", step=1, settings={"rollover": True}))
    assert "The number stops at its lowest and at its highest value. Leave it out." in error
    # In C-more 9.03, None also means that it starts again.
    (error,) = _problems(lambda: build.up_down("S", tag="W", step=1, settings={"rollover": None}))
    assert "rollover is None." in error and error.endswith("Pass False.")


def test_one_button_without_a_text_says_what_ea1_pgm_draws() -> None:
    def add(**settings: Any) -> Callable[[], None]:
        one: Any = {"object_style": "one_button", "operation": "subtract", **settings}
        return lambda: build.up_down("S", tag="W", step=1, settings=one)

    no_errors, warnings = report(lambda: _screen(add()))
    assert no_errors == () and ["'Up Button'" in warning for warning in warnings] == [True]
    text: Any = {"content.text": "Less"}
    assert report(lambda: _screen(add(**text))) == ((), ())
    assert report(lambda: _screen(add(), PANEL_4IN)) == ((), ())


def test_a_selector_without_off_needs_a_tag_with_a_number() -> None:
    (error,) = _problems(lambda: selector("S", tags={"BIT": "Hand", "B": "Auto"}))
    advice = "Pass one tag that holds an integer, or two Discrete tags and off=."
    assert advice in error
    _screen(lambda: selector("S", tag="W", states={1: "Hand", 2: "Auto"}))
    _screen(lambda: selector("S", tags={"BIT": "Hand", "B": "Auto"}, off="Off"))
    # A panel that knows the types of the tags says the same, and nothing about each tag.
    tags = [Tag(name, "Discrete") for name in ("BIT", "B")]
    with pytest.raises(LayoutError) as caught, build.panel(PANEL_EA3_4IN, tags=tags):
        with build.screen(1, "Main"):
            selector("S", tags={"BIT": "Hand", "B": "Auto"})
    assert [advice in problem for problem in caught.value.problems] == [True]


def _add_switch(**common: Any) -> None:
    switch("S", tag="BIT", **common)


def _add_screen_list(**common: Any) -> None:
    screen_list(to=[1], **common)


# A call of each function for each of its types that has no row in `_micro.TYPES`. A key starts with
# the name of the function.
WITHOUT_A_ROW: dict[str, Callable[..., None]] = {
    "switch": _add_switch,
    "screen_list": _add_screen_list,
    "slider": partial(build.slider, "S", tag="W", limits=(0, 9)),
    "thumbwheel": partial(build.thumbwheel, "S", tag="W"),
    "alarm_list": build.alarm_list,
    "trend": partial(build.trend, "S", tag="W", limits=(0, 9)),
    "text_display for a number": partial(build.text_display, "S", tag="W", states={1: "Go"}),
    "clock": partial(build.clock, "S"),
    "clock with hands": partial(build.clock, "S", look="analog"),
    "qr": partial(build.qr, "S"),
    "system_button": partial(build.system_button, "S", action="screen_off"),
    "system_button for the hour": partial(build.system_button, "S", action="hour_up"),
    "brightness": partial(build.brightness, "S"),
    "volume": partial(build.volume, "S"),
    "language_button": partial(build.language_button, "S", language=2),
    "recipe_table_button": partial(
        build.recipe_table_button, "S", sheet="S", recipes={"R": {"W": 1}}
    ),
    "valve": partial(build.valve, "S", opened="BIT", closed="B"),
}


def _on_another_panel(add: Callable[[], None]) -> Any:
    """Return the object that *add* adds to a panel that is not a C-more Micro."""
    with panel(PANEL_4IN) as hmi, screen(1, "Main", title_bar=False):
        add()
    return hmi.screens[0].objects[-1]


def test_each_function_and_type_without_a_row_is_tested() -> None:
    missing = {
        name
        for name, kind in KINDS.items()
        if not {cls.__name__ for cls in kind.classes} <= {*_micro.TYPES, "AnimationBitmap"}
    }
    assert missing == {name.partition(" ")[0] for name in WITHOUT_A_ROW}
    types = {type(_on_another_panel(add)).__name__ for add in WITHOUT_A_ROW.values()}
    # tests/test_ea9_popup_windows.py has the test of `popup`, which is a block. The next test has the picture.
    others = {"ShowPopupWindow", "AnimationBitmap"}
    assert types | others == CLASSES.keys() - _micro.TYPES.keys()


def test_a_picture_with_a_condition_has_another_type_than_on_a_cm5() -> None:
    def add() -> None:
        build.picture(FILES[0], visible="BIT")

    with panel(PANEL_EA3_4IN) as hmi, screen(1, "Main"):
        add()
    assert isinstance(hmi.screens[0].objects[-1], StaticBitmap)
    obj = _on_another_panel(add)
    assert isinstance(obj, AnimationBitmap)
    (problem,) = _refused(replace(obj, rect=RECT), tags=[BIT])
    assert "pycmore cannot write a" in problem
    assert problem.endswith("AnimationBitmap for C-more Micro. Use a StaticBitmap instead.")


@pytest.mark.parametrize("name", WITHOUT_A_ROW)
def test_a_type_without_a_row_is_named(name: str) -> None:
    add = WITHOUT_A_ROW[name]
    obj = replace(_on_another_panel(add), rect=RECT)
    tags = [
        *(BIT, Tag("B", T.DISCRETE), Tag("W", T.UNSIGNED_INT_16)),
        Tag("A", T.ASCII_STRING, data_count=4),
    ]
    errors = [_problems(add), _refused(obj, tags=tags)]
    if any(prop.path == "password" for prop in obj.SETTINGS):
        # The advice for a password on the other panels is wrong here.
        errors.append(_problems(lambda: add(settings={"password": True})))
        errors.append(_refused(replace(obj, password=True), tags=tags))
    # The caller has to remove the object, so nothing else about it is a problem.
    errors.append(_problems(lambda: add(settings={"none": 1})))
    errors.append(_refused(obj))
    errors.append(_refused(obj, CHANGE, tags=tags))
    others = {
        "recipe_table_button": "Use a recipe_button for each recipe",
        "valve": "Use two lamps instead",
        "switch": 'Use button(action="toggle") instead.',
        "brightness": "Add the object Adjust Contrast in C-more Micro.",
        "text_display for a number": "In a stack, add a text for each number instead",
    }
    advice = others.get(name, "Remove it.")
    for number, (each,) in enumerate(errors):
        assert "pycmore cannot write a" in each, number
        assert f" {type(obj).__name__} for C-more Micro. {advice}" in each
    assert f": {name.partition(' ')[0]} " in errors[0][0]


def _big_switch() -> None:
    switch("S", tag="BIT", width=9999, horizontal="left", name="N")


def _full_row() -> None:
    with row():
        button("A", tag="BIT", width=400, name="N")
        _big_switch()


def _only_in_a_row() -> None:
    with row():
        _big_switch()


def _only_in_a_grid() -> None:
    with grid(columns=2):
        _big_switch()


def _in_a_group() -> None:
    with group("G"), row():
        lamp("L", tag="BIT")
        _big_switch()


def _behind() -> None:
    button("A", tag="BIT", at=(0, 0, 100, 60))
    switch("S", tag="BIT", at=(50, 0, 9999, -1))


@pytest.mark.parametrize(
    "add", [_big_switch, _full_row, _only_in_a_row, _only_in_a_grid, _in_a_group, _behind]
)
def test_a_refused_type_does_not_count_in_the_layout(add: Callable[[], None]) -> None:
    (found,) = _problems(add)
    assert found.endswith(
        'pycmore cannot write a Switch for C-more Micro. Use button(action="toggle") instead.'
    )


def test_the_layout_warnings_are_those_after_the_removal() -> None:
    def add() -> None:
        _full_row()
        button("Wide", tag="BIT", width=500)

    (refused,), (wide,) = report(lambda: _screen(add))
    assert "cannot write a Switch" in refused
    assert 'button "Wide"' in wide and "needs 500 pixels of width" in wide


@pytest.mark.parametrize(
    "settings",
    [
        {"object_style": EntryStyle.NO_KEYPAD, "keypad": 11401},
        {"focus.enabled": True},
    ],
)
def test_the_builder_gives_no_advice_for_a_style_that_is_missing(settings: Any) -> None:
    # On the other panels, a keypad needs one style and a focus the other.
    (found,) = _problems(lambda: numeric_entry("N", tag="N", settings=settings))
    assert "in C-more Micro" in found or "In C-more Micro" in found
    assert "Set object_style" not in found and "no effect" not in found


@pytest.mark.parametrize("function", [box, circle])
def test_the_builder_does_not_send_the_second_color_to_tag(function: Any) -> None:
    # On the other panels, the advice is to pass tag=, and C-more Micro does not have that either.
    (found,) = _problems(lambda: function(settings={"off_color": 24}))
    assert "settings['off_color'] is 24. A " in found
    assert "does not have this setting in C-more Micro. Leave it out." in found
    assert "tag=" not in found


@pytest.mark.parametrize("name", ["press_delay", "release_delay"])
def test_the_builder_refuses_a_delay(name: str) -> None:
    (found,) = _problems(lambda: button("B", tag="BIT", settings={name: 3}))
    assert f"settings['{name}'] is 3. " in found
    assert "EA1-PGM does not show this delay in its dialog" in found


def test_the_builder_refuses_a_press_delay_by_its_argument() -> None:
    (found,) = _problems(lambda: button("B", tag="BIT", press_delay=3))
    assert ": press_delay is 3. EA1-PGM does not show this delay in its dialog" in found


def test_the_builder_accepts_what_c_more_micro_does_not_need() -> None:
    with panel(PANEL_EA3_4IN) as hmi, screen(1, "Main"):
        box(settings={"advanced": True, "angle": 0, "locked": False})
    assert [type(obj) for obj in hmi.screens[0].objects] == [StaticText, StaticText, Rectangle]


def test_the_research_page_lists_the_missing_settings() -> None:
    row = re.compile(r"^\| `(\w+)` \| (.*) \|$", re.M)
    listed: dict[str, set[str]] = {}
    for name, cell in row.findall(PAGE.read_text(encoding="utf-8")):
        paths = {prop.path for prop in CLASSES[name].SETTINGS}
        found = listed[name] = set()
        for whole, path in re.findall(r"(all of )?`([\w.]+)`", cell):
            some = {each for each in paths if each.startswith(f"{path}.")} if whole else {path}
            assert some and some <= paths, (name, path)
            found |= some
    assert listed == {
        name: {p.path for p in CLASSES[name].SETTINGS if not kind.accepts(p.id)}
        for name, kind in _micro.TYPES.items()
    }


def test_a_type_that_is_missing_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_micro, "TYPES", {})
    (problem,) = _refused(StaticText("X", RECT))
    assert "pycmore cannot write a StaticText for C-more Micro." in problem


def _screen(add: Callable[[], None], size: build.PanelSize = PANEL_EA3_4IN) -> None:
    with panel(size), screen(1, "Main"):
        add()


def _problems(add: Callable[[], None], size: build.PanelSize = PANEL_EA3_4IN) -> tuple[str, ...]:
    with pytest.raises(LayoutError) as caught:
        _screen(add, size)
    return caught.value.problems


def test_an_overlap_is_an_error_only_on_a_c_more_micro() -> None:
    def add() -> None:
        button("A", tag="BIT", at=(0, 0, 100, 80))
        button("B", tag="BIT", at=(50, 0, 100, 80))

    (problem,), no_warnings = report(lambda: _screen(add))
    assert "overlaps" in problem and no_warnings == ()
    no_errors, (warning,) = report(lambda: _screen(add, PANEL_4IN))
    assert "overlaps" in warning and no_errors == ()


@pytest.mark.parametrize(
    ("add", "problem"),
    [
        (
            lambda: button("Go", tag="BIT", settings={"locked": True}),
            "settings['locked'] is True. A PushButton does not have this setting in C-more Micro.",
        ),
        (
            lambda: numeric_entry("N", tag="N", settings={"keypad": 11001}),
            "settings['keypad'] is 11001. In C-more Micro, it can be only one of 11401, 11404.",
        ),
    ],
)
def test_the_builder_names_the_call(add: Callable[[], None], problem: str) -> None:
    (found,) = _problems(add)
    assert problem in found
    assert "test_micro_project.py:" in found
    # The same code is right for the other panel.
    with panel(PANEL_4IN), screen(1):
        add()


def test_the_builder_names_a_type_that_is_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    # The title bar is a StaticText.
    monkeypatch.setattr(_micro, "TYPES", {"StaticText": _micro.TYPES["StaticText"]})
    (found,) = _problems(lambda: button("Go", tag="BIT"))
    assert "pycmore cannot write a PushButton for C-more Micro." in found
    assert 'button "Go" (BIT) at ' in found


# Objects that overlap


def _named(objects: Any, tags: Any = ()) -> list[str]:
    where = "Screen 1 'Main', "
    return [each.removeprefix(where) for each in _refused(*objects, tags=tags)]


def test_two_objects_that_overlap_are_refused() -> None:
    lower, upper = StaticText("Under", RECT), ChangeScreen("Go", RECT, screen=1)
    (problem,) = _named([lower, upper])
    assert problem == (
        "StaticText 'Under': it lies behind ChangeScreen 'Go'. On a C-more Micro, an object may cover "
        "another one only if it has a visible= that the other one does not have, or if the other one has no "
        "visible= and is a shape without a fill or a picture that does not change. Move one of them."
    )
    # A shape may not hide a control.
    (problem,) = _named([upper, Rectangle("BX", RECT)])
    assert problem.startswith("ChangeScreen 'Go': it lies behind Rectangle 'BX'.")


@windows
def test_two_objects_that_never_show_together_may_overlap(tmp_path: Path) -> None:
    later = replace(candidates.WHEN, condition=Condition.GREATER)
    first = replace(CHANGE, name="First", visibility=candidates.WHEN)
    second = replace(CHANGE, name="Second", visibility=later)
    tags = [Tag("DS SIGNED", T.SIGNED_INT_16)]
    _project(tmp_path, micro_screen(1, "Main", (first, second)), tags=tags)
    (problem,) = _named([first, replace(second, visibility=candidates.WHEN)], tags)
    assert problem.startswith("ChangeScreen 'First': it lies behind ChangeScreen 'Second'.")


@windows
def test_objects_with_conditions_of_their_own_give_one_warning(tmp_path: Path) -> None:
    tags = [Tag(name, T.DISCRETE) for name in "ABCDE"]
    shows = [Visibility(enabled=True, tag=tag.tag_name) for tag in tags]
    objects = [replace(CHANGE, name=f"Go {v.tag}", visibility=v) for v in shows]
    objects.insert(0, replace(CHANGE, name="Always"))
    path = tmp_path / "project.mgp"
    with pytest.warns(LayoutWarning) as caught:
        write_micro(path, [micro_screen(1, "Main", tuple(objects))], tags, click="serial")
    (text,) = [str(each.message) for each in caught]
    assert text == (
        "Screen 1 'Main', ChangeScreen 'Go E' lies above ChangeScreen 'Go D', ChangeScreen 'Go C', "
        "ChangeScreen 'Go B' and 2 more. More than one of them can show at a time. EA1-PGM warns that "
        "overlapping objects may not work on the panel as expected, so try them on the panel."
    )
    assert [obj.name for obj in read_micro(path).screens[0].objects] == [o.name for o in objects]


def test_objects_that_touch_do_not_overlap(tmp_path: Path) -> None:
    right, below = replace(RECT, x=RECT.right), replace(RECT, y=RECT.bottom)
    objects = [StaticText(f"ST{n}", rect) for n, rect in enumerate((RECT, right, below))]
    _project(tmp_path, micro_screen(1, "Main", tuple(objects)))


def test_the_page_text_of_another_panel_is_refused() -> None:
    with panel(PANEL_4IN) as hmi, screen(1, "Main"), build.grid(3):
        for number in range(5):
            screen_button(str(number), to=1, grow=1)
    problem, strip = _named(hmi.screens[0].objects)
    behind = (
        "StaticText 'ST_Page': it lies behind StaticText 'ST_TitleBar', StaticText 'ST_Title' from "
        "the title at "
    )
    assert behind in problem
    assert "and 4 more." in problem
    assert problem.endswith("build the screen with panel(PANEL_EA3_4IN).")
    assert strip.startswith("StaticText 'ST_TitleBar': it lies behind StaticText 'ST_Title' from ")


def test_two_objects_that_overlap_past_the_edge_are_refused() -> None:
    page = Rect(300, 0, 480, 272)
    (problem,) = _named([StaticText("Under", page), StaticText("Over", replace(RECT, x=600))])
    assert problem.startswith("StaticText 'Under': it lies behind StaticText 'Over'.")
    # The text does not start at the corner, so it is not the page of another panel.
    assert problem.endswith("Move one of them.")


@pytest.mark.parametrize("shape", [Rectangle, Circle, Line])
def test_a_shape_may_lie_behind_other_objects(tmp_path: Path, shape: Any) -> None:
    fill = {} if shape is Line else {"fill": False}
    objects = (shape("X", RECT, **fill), Circle("CI", RECT, fill=False), CHANGE)
    _project(tmp_path, micro_screen(1, "Main", objects))


@pytest.mark.parametrize(
    ("shape", "advice"),
    [
        (Rectangle("BX", RECT, fill=False, visibility=candidates.WHEN), "Move one of them."),
        (Line("BX", RECT, visibility=candidates.WHEN), "Move one of them."),
        (Rectangle("BX", RECT), "Move one of them, or set its fill to False."),
        (Circle("BX", RECT, fill=True), "Move one of them, or set its fill to False."),
    ],
    ids=["condition", "line", "fill not set", "fill"],
)
def test_a_shape_with_a_condition_or_a_fill_may_not_lie_behind(shape: Any, advice: str) -> None:
    (problem,) = _named([shape, CHANGE], [Tag("DS SIGNED", T.SIGNED_INT_16)])
    assert problem.startswith(f"{type(shape).__name__} 'BX': it lies behind ChangeScreen 'Go'.")
    assert problem.endswith(
        f"is a shape without a fill or a picture that does not change. {advice}"
    )


def _picture_at_the_button(**options: Any) -> None:
    build.picture(at=(10, 10, 100, 100), **options)
    build.button("Go", tag="BIT", at=(20, 20, 60, 60))


def test_only_a_picture_that_does_not_change_may_lie_behind() -> None:
    _screen(lambda: _picture_at_the_button(file=FILES[0]))
    for options in (
        {"file": FILES[0], "visible": "BIT"},
        {"tag": "BIT", "on": FILES[0], "off": FILES[1]},
        {"tag": "W", "states": {0: FILES[0]}},
    ):
        (problem,) = _problems(lambda options=options: _picture_at_the_button(**options))
        assert "a picture that does not change" in problem


def test_a_micro_shows_at_most_16_pictures_in_one_object() -> None:
    def add(count: int) -> None:
        build.picture(tag="W", states=dict.fromkeys(range(count), FILES[0]))

    _screen(lambda: add(16))
    (problem,) = _problems(lambda: add(17))
    assert "C-more Micro shows at most 16 pictures in one object. Use a second object" in problem


@pytest.mark.parametrize(
    ("old", "changed", "note"),
    [
        (
            {"keep_ratio": True, "stretch": False},
            {"stretch": True},
            ("stretch", False, "C-more Micro then stretches the picture too."),
        ),
        (
            {"stretch": True, "alignment": Alignment.TOP_LEFT},
            {"alignment": None},
            ("alignment", Alignment.TOP_LEFT, "It has no effect, because C-more puts a picture"),
        ),
        (
            {"transparent": False, "transparent_color": (1, 2, 3)},
            {"transparent_color": None},
            ("transparent_color", (1, 2, 3), "It has no effect, because transparent is not True."),
        ),
        # `MicroType.defaults` has the white, not the file.
        (
            {"transparent": False, "transparent_color": (255, 255, 255)},
            {"transparent_color": None},
            None,
        ),
    ],
)
def test_a_setting_of_a_picture_that_changes_nothing_is_a_note(
    old: dict[str, Any], changed: dict[str, Any], note: Any
) -> None:
    obj = StaticBitmap("P", RECT, picture=Picture(1, 1, bytes(3)), micro=True, **old)
    new, notes = obj.as_read(ProjectContents({}, {1}, micro=True))
    assert new == replace(obj, **changed)
    assert [(path, value) for path, value, _ in notes] == ([note[:2]] if note else [])
    assert not note or notes[0][2].startswith(note[2])


def test_a_picture_cannot_be_turned() -> None:
    (problem,) = _problems(lambda: build.picture(FILES[0], settings={"angle": 180}))
    assert "Turn the picture in its file." in problem


@windows
def test_a_condition_that_is_off_does_not_count(tmp_path: Path) -> None:
    unused = replace(candidates.WHEN, enabled=False)
    shape = Rectangle("BX", RECT, fill=False, visibility=unused)
    tags = [Tag("DS SIGNED", T.SIGNED_INT_16)]
    _project(tmp_path, micro_screen(1, "Main", (shape, CHANGE)), tags=tags)


@pytest.mark.parametrize(
    ("angle", "covers"), [(None, False), (180, False), (90, True), (-90, True), (45, True)]
)
def test_a_turned_line_covers_another_area(tmp_path: Path, angle: int | None, covers: bool) -> None:
    go = ChangeScreen("Go", Rect(150, 30, 40, 60), screen=1)
    # Turned by 90 degrees around its middle, it is 20 pixels wide and lies on the button.
    bar = Line("LN", Rect(10, 100, 300, 20), angle=angle)
    if covers:
        (problem,) = _named([go, bar])
        assert problem.startswith("ChangeScreen 'Go': it lies behind Line 'LN'.")
    else:
        _project(tmp_path, micro_screen(1, "Main", (go, bar)))


def test_a_turned_line_leaves_its_old_area(tmp_path: Path) -> None:
    go = ChangeScreen("Go", Rect(20, 90, 60, 40), screen=1)
    bar = Line("LN", Rect(10, 100, 300, 20), angle=90)
    # The bar covers x 150 to 170. A button that touches it there does not overlap.
    beside = ChangeScreen("Beside", Rect(170, 90, 60, 40), screen=1)
    _project(tmp_path, micro_screen(1, "Main", (go, beside, bar)))


AT = (0, 0, 200, 100)


def _in_a_group() -> None:
    with group("Pump 1", at=(0, 0, 220, 150)):
        button("Start", tag="BIT")
    button("Go", tag="BIT", at=(0, 60, 200, 80), on_top=True)


@pytest.mark.parametrize(
    "add",
    [
        lambda: (text("Under", at=AT), button("Go", tag="BIT", at=AT, on_top=True)),
        lambda: (box(at=AT), button("Go", tag="BIT", at=AT)),
        lambda: (box(visible="BIT", at=AT), button("Go", tag="BIT", at=AT, on_top=True)),
        _in_a_group,
    ],
    ids=["on_top", "fill", "condition", "group"],
)
def test_the_builder_refuses_what_overlaps(add: Callable[[], None]) -> None:
    found = _problems(add)
    assert found
    for problem in found:
        assert " overlaps " in problem
        assert (
            "On a C-more Micro, an object may cover another one only if it has a visible="
            in problem
        )
        assert "on_top" not in problem
    # The same code is right for the other panel.
    with panel(PANEL_4IN), screen(1, "Main"):
        add()


def test_the_error_says_how_to_remove_the_fill() -> None:
    def add(**settings: Any) -> None:
        box(at=AT, settings=settings)
        button("Go", tag="BIT", at=AT)

    (problem,) = _problems(add)
    assert problem.endswith('To remove the fill of the box, pass settings={"fill": False}.')
    with panel(PANEL_EA3_4IN), screen(1, "Main"):
        add(fill=False)

    def add_condition() -> None:
        box(visible="BIT", at=AT)
        button("Go", tag="BIT", at=AT)

    # Also without its fill, a box with a condition may not lie behind.
    (problem,) = _problems(add_condition)
    assert "To remove the fill" not in problem


@pytest.mark.parametrize("theme", [PLANT_LIGHT, PLANT_DARK, CLASSIC])
def test_a_group_is_a_frame_with_the_colors_of_the_page(theme: Any) -> None:
    with panel(PANEL_EA3_4IN, theme) as hmi, screen(1, "Main", title_bar=False), group("Pump 1"):
        lamp("Running", tag="BIT")
    frame, title, lit = hmi.screens[0].objects
    assert isinstance(frame, Rectangle) and isinstance(title, StaticText)
    assert isinstance(lit, IndicatorLight)
    assert frame.fill is False
    assert title.content.back_color == lit.label.back_color == theme.page.back
    # On another panel, a group has a fill.
    with panel(PANEL_4IN, theme) as other, screen(1, "Main", title_bar=False), group("Pump 1"):
        lamp("Running", tag="BIT")
    _, filled, title, _ = other.screens[0].objects
    assert isinstance(filled, Rectangle) and isinstance(title, StaticText)
    assert filled.fill is True
    assert title.content.back_color == theme.panel.back


def test_a_group_and_a_box_may_lie_behind(tmp_path: Path) -> None:
    with panel(PANEL_EA3_4IN) as hmi, screen(1, "Main"):
        box(at=(0, 0, 480, 212), settings={"fill": False})
        with build.row():
            with group("Pump 1"):
                screen_button("Go", to=1)
            with group("Pump 2", on_top=True):
                screen_button("Go", to=1)
    project = _project(tmp_path, *hmi.screens)
    kinds = [obj.type_name for obj in project.screens[0].objects]
    assert kinds.count("Rectangle") == 3


# The list for the pictures


def test_the_pages_have_each_object_once_and_at_the_left() -> None:
    for each in candidates.screens():
        pages = candidates.pages(each)
        found = [obj for page in pages for obj in page.objects]
        assert sorted(obj.name for obj in found) == sorted(obj.name for obj in each.objects)
        assert all(obj.rect.right <= 240 + 4 or obj.rect.width > 240 for obj in found)
        assert {page.number for page in pages} == {1}


def test_the_font_pages_have_each_font_once(tmp_path: Path) -> None:
    pages = candidates.font_pages()
    found = [obj for page in pages for obj in page.objects]
    assert [obj.name for obj in found] == list(MICRO_FONTS.text)
    assert all(obj.rect.right <= 240 and obj.rect.bottom <= 260 for obj in found)
    for page in pages:
        write_micro(tmp_path / "p.mgp", [page], [], click="serial")


def test_the_list_has_only_what_a_picture_can_show() -> None:
    lines = {
        line.partition(" at ")[0]: line
        for each in candidates.screens()
        for line in candidates.expected(each)
    }
    assert not any(" off." in line for line in lines.values())
    entry = lines["NumericEntry 'NE Full'"]
    assert "total_digits 5" in entry
    for word in ("keypad", "display_tag", "decimal_point_tag", "justify"):
        assert word not in entry
    assert "the number at the right" in entry
    assert "the number at the left" in lines["NumericDisplay 'ND 2'"]
    assert "color #" in lines["Rectangle 'BX Empty'"]
    assert "on_color" not in lines["Rectangle 'BX Empty'"]
    assert "off_color" not in lines["Circle 'CI Full'"]


# The shapes


@windows
def test_a_shape_and_a_text_need_no_extension(tmp_path: Path) -> None:
    with panel(PANEL_EA3_4IN) as hmi, screen(1, "Main"), build.row():
        box(visible="BIT", width=60)
        text("A", visible="BIT", width=60)
        circle(visible="BIT", width=60)
        line(visible="BIT")
    project = _project(tmp_path, *hmi.screens, tags=[BIT])
    _, _, shown, words, round_, bar = [_properties(obj) for obj in project.screens[0].objects]
    for found in (shown, words, round_, bar):
        assert 0x11FA not in found
    assert all(each[0x13E9] is True for each in (shown, words, round_, bar))
    assert 0x36BA not in bar
    # pycmore writes the second color itself. It is the color that the shape has without a bit.
    assert shown[0x30D8] == shown[0x30D7] and round_[0x30D8] == round_[0x30D7]


def test_a_shape_has_no_bit() -> None:
    (found,) = _problems(lambda: box(tag="BIT"))
    assert "tag is 'BIT'. A Rectangle does not have this setting in C-more Micro." in found
    (found,) = _problems(lambda: circle(tag="BIT"))
    assert "tag is 'BIT'. A Circle does not have this setting in C-more Micro." in found
    # The colors of the theme are not further problems.
    found = _problems(lambda: line(tag="BIT"))
    assert len(found) == 1
    assert "tag is 'BIT'. A Line does not have this setting in C-more Micro." in found[0]


@pytest.mark.parametrize("name", get_args(FrameName))
def test_no_theme_gives_an_object_that_write_micro_refuses(name: FrameName) -> None:
    theme = replace(PLANT_LIGHT, frame=name)
    with warnings.catch_warnings(action="ignore"), panel(PANEL_EA3_4IN, theme) as hmi:
        with screen(1, "Main", back=2, next=3), build.group("Pump"), build.grid(2):
            screen_button("Go", to=2, grow=1)
            button("Start", tag="BIT", grow=1)
            lamp("On", tag="BIT", grow=1)
            text("Note", grow=1)
    objects = [obj for obj in hmi.screens[0].objects if isinstance(obj, StyledObject)]
    assert len(objects) > 6
    assert [str(refusal) for obj in objects for refusal in _micro.refusals(obj)] == []


# The limits


def _tiny(number: int) -> Rect:
    return Rect(20 * (number % 24), 20 * (number // 24), 20, 20)


@pytest.mark.parametrize("title", ["", "  ", "N" * 33])
def test_a_title_has_1_to_32_characters(tmp_path: Path, title: str) -> None:
    reason = "In C-more Micro, a screen needs a title of 1 to 32 characters."
    with pytest.raises(ValueError, match=reason):
        write_micro(tmp_path / "p.mgp", [micro_screen(1, title)], [], click="serial")
    with pytest.raises(LayoutError, match=reason), panel(PANEL_EA3_4IN), screen(1, title):
        text("A")
    _project(tmp_path, micro_screen(1, "N" * 32))


def test_an_object_cannot_start_outside_the_panel() -> None:
    (problem,) = _refused(StaticText("ST", Rect(400, -1, 100, 20)))
    assert "its rectangle starts at (400, -1). Each number must be 0 or more" in problem


@windows
def test_a_tag_name_and_a_string_have_at_most_40_characters(tmp_path: Path) -> None:
    def tags(length: int) -> list[Tag]:
        return [
            Tag("N" * length, T.DISCRETE),
            Tag("TEXT", T.ASCII_STRING, data_count=2 * (length // 2)),
        ]

    _project(tmp_path, micro_screen(1, "Main"), tags=tags(40))
    name, count = _refused(tags=tags(42))
    assert "its name has 42 characters. The most in C-more Micro is 40." in name
    assert "data_count is 42. A string has at most 40 characters" in count


@pytest.mark.parametrize(
    ("make", "most", "what"),
    [
        (lambda n: StaticText(f"ST{n}", _tiny(n)), 255, "texts and shapes"),
        (lambda n: Rectangle(f"BX{n}", _tiny(n)), 255, "texts and shapes"),
        (
            lambda n: ChangeScreen(f"SB{n}", _tiny(n), screen=1),
            64,
            "objects that are not texts or shapes",
        ),
    ],
)
def test_a_screen_has_a_limit_of_objects(
    tmp_path: Path, make: Callable[[int], Any], most: int, what: str
) -> None:
    _project(tmp_path, micro_screen(1, "Main", tuple(make(n) for n in range(most))))
    (problem,) = _refused(*(make(n) for n in range(most + 1)))
    assert f"it has {most + 1} {what}. The most in C-more Micro is {most}." in problem


def test_a_project_has_a_limit_of_used_tags() -> None:
    uses = {f"T{n}": 1 for n in range(2047)}
    (problem,) = micro._limit_problems({}, uses)
    assert "The screens and alarms use 2047 tags." in problem
    del uses["T0"]
    assert not list(micro._limit_problems({}, uses))


def test_what_is_refused_does_not_count_as_a_use(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(micro, "MAX_USED_TAGS", 1)
    with panel(PANEL_4IN) as hmi, screen(1, "Main", title_bar=False):
        switch("S", tag="B")
    refused: Any = replace(hmi.screens[0].objects[-1], rect=RECT)
    used = PushButton("PB", Rect(300, 20, 100, 60), tag="BIT")
    tagged = Rectangle("BX", Rect(300, 100, 100, 60), tag="W")
    tags = [BIT, Tag("B", T.DISCRETE), Tag("W", T.DISCRETE)]
    type_, setting = _refused(used, refused, tagged, tags=tags)
    assert "pycmore cannot write a Switch" in type_
    assert "A Rectangle does not have this setting" in setting


# The arguments


def test_another_suffix_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match=r"does not end in \.mgp"):
        write_micro(tmp_path / "p.eap9", [micro_screen(1, "Main")], [], click="serial")


@pytest.mark.parametrize("click", ["Serial", "usb", None, 107])
def test_another_connection_is_refused(tmp_path: Path, click: Any) -> None:
    with pytest.raises(ValueError, match="Pass 'serial' or 'ethernet'"):
        write_micro(tmp_path / "p.mgp", [micro_screen(1, "Main")], [], click=click)


@pytest.mark.parametrize("click", micro._CLICKS)
def test_each_base_has_its_connection(click: str) -> None:
    section = micro._base(click).sections[0]
    assert section is not None
    assert section[65] == micro._CLICKS[click][0]


def test_tags_need_windows(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    with pytest.raises(JetError, match="write_micro can write tags and messages only on Windows"):
        write_micro(tmp_path / "p.mgp", [micro_screen(1, "Main")], [BIT], click="serial")
    assert not list(tmp_path.iterdir())


# The builder


def test_the_same_code_gives_the_same_objects() -> None:
    def screens(size: build.PanelSize) -> tuple[Screen, ...]:
        with panel(size) as hmi, screen(1, "Main"):
            candidates.fill()
        return hmi.screens

    (ea9,), (small,) = screens(PANEL_4IN), screens(PANEL_EA3_4IN)
    page, bar, *rest = ea9.objects
    strip, *others = small.objects
    assert (page.name, bar.name, strip.name) == ("ST_Page", "ST_TitleBar", "ST_TitleBar")
    # On a C-more Micro the bar is only where no other object is.
    assert strip == replace(bar, rect=Rect(0, 0, 8, 60))
    assert others == rest
    assert ea9.settings is None


def test_the_page_color_is_the_background(tmp_path: Path) -> None:
    with panel(PANEL_EA3_4IN) as hmi, screen(1, "Main"):
        text("A")
    project = _project(tmp_path, *hmi.screens)
    color = PLANT_LIGHT.page.back
    # Every other byte is that of the blank screen.
    blank = _project(tmp_path, micro_screen(1, "Main")).screens[0].settings
    assert project.screens[0].settings == blank[:1] + bytes((color,)) + blank[2:]
    filled = f'height="272" fill="{hex_color(color)}"'
    assert filled in to_svg(hmi.screens[0], PANEL_EA3_4IN)
    assert 'height="272" fill="#ffffff"' in to_svg(hmi.screens[0], PANEL_4IN)


def test_the_name_of_the_page_stays_reserved() -> None:
    (problem,) = _problems(lambda: text("A", name="ST_Page"))
    assert "ST_Page" in problem


def test_screens_of_a_micro_panel_fit_an_ea9_project_for_the_named_panel(tmp_path: Path) -> None:
    with panel(PANEL_EA3_4IN) as hmi, screen(1, "Main"):
        text("A")
    with pytest.raises(ValueError, match="cannot write the screens of a C-more Micro"):
        write_ea9(tmp_path / "p.eap9", hmi.screens, [])
    write_ea9(tmp_path / "p.eap9", [replace(hmi.screens[0], panel=PANEL_4IN)], [])


def test_the_other_panels_are_not_micro() -> None:
    assert not PANEL_4IN.micro
    assert not PANEL_7IN.micro
