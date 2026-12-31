"""Test that `read_ea9` puts each setting of an `.eap9` file in the right field.

`devtools/ea9_field_fixture.py` makes `fields.eap9`: the EA9 editor 6.80 opened the project of `tests/ea9_fields.py` and
saved it. The editor leaves out each setting that has its default, so the tests also check the table of the defaults.
"""

from __future__ import annotations

import re
import struct
import sys
import warnings
from collections.abc import Iterator, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore import Tag, TagDataType
from pycmore.ea9 import objects as ea9_objects
from pycmore.ea9._code import code
from pycmore.ea9._container import EA9, MICRO, format_container, parse_container
from pycmore.ea9._convert import screen_pictures
from pycmore.ea9._ea9_defaults import (
    _DEFAULTS,
    _ENTRIES,
    _OPERATE,
    _OWN_DEFAULTS,
    _default,
    ea9_defaults,
    without_calculated,
)
from pycmore.ea9._fonts import Font
from pycmore.ea9._images import Picture, read_images
from pycmore.ea9._number_formats import number_format
from pycmore.ea9._object import StyledObject, get_field, with_fields
from pycmore.ea9._records import ObjectRecord, Property, format_project, parse_project
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import Alignment, Each, Flag, One, OnOff
from pycmore.ea9._script import _TARGETS, made_script, panel_code
from pycmore.ea9.kinds import (
    CLASSES,
    AnalogMeter,
    Circle,
    DigitalDisplay,
    Divisions,
    Line,
    NumericDisplay,
    NumericEntry,
    Range,
    Rectangle,
    StaticBitmap,
)
from pycmore.ea9.kinds.recipe_table_buttons import RecipeSheet
from pycmore.ea9.move import move_screens
from pycmore.ea9.project import ProjectContents, _fitted, protocol_list
from pycmore.ea9.read import read_project
from pycmore.screens import (
    PANEL_7IN,
    PANEL_10IN,
    PANEL_EA3_4IN,
    PANEL_EA9_7IN,
    PANEL_EA9_12IN,
    PANEL_EA9_15IN,
    LayoutWarning,
    Panel,
    PanelSize,
    Popup,
    Screen,
    ScreenProject,
    button,
    read_ea9,
    text,
    write_ea9,
    write_micro,
)

from .ea9_reports import warns, whole_texts

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

from tests import ea9_fields  # noqa: E402
from tests.ea9_fields import with_new_section  # noqa: E402

FIXTURE = Path(__file__).parent / "fixtures" / "ea9" / "v6.80" / "fields.eap9"
windows = pytest.mark.skipif(sys.platform != "win32", reason="Tags need the Jet database.")
# The editor changed these on purpose. A shape without a condition loses the tag, and the angle of a shape that
# cannot turn is lost.
UNUSED = {
    "visibility.tag": ("Circle", "Line", "Rectangle"),
    "visibility.condition": ("Line", "Rectangle"),
    "visibility.value": ("Line", "Rectangle"),
    "angle": ("Circle", "Line", "Rectangle"),
}


# The project of the tests


@pytest.mark.parametrize("name", ea9_fields.TYPES)
def test_the_objects_set_each_field_to_a_value_of_its_own(name: str) -> None:
    (page,) = (s for s in ea9_fields.project()[0] if s.title == name)
    objects = [obj for obj in page.objects if isinstance(obj, StyledObject)]
    assert len(objects) == ea9_fields.VARIANTS
    patterns = []
    for prop in ea9_fields.settings(CLASSES[name]):
        values = [get_field(obj, prop.path) for obj in objects]
        assert None not in values, prop.path
        if isinstance(prop.rule, Flag | OnOff):
            patterns.append(tuple(values))
        elif prop.path not in ("count", "button_count", "column_order", "used"):
            assert len(set(values)) > 1, prop.path
    assert len(patterns) == len(set(patterns))
    assert (True,) * len(objects) not in patterns or len(patterns) == 31


# The fixture


@pytest.fixture(scope="module")
def saved() -> ScreenProject:
    return read_ea9(FIXTURE)


def _differences(new: ScreenProject) -> Iterator[tuple[str, str, object, object]]:
    screens, tags = ea9_fields.project()
    assert new.tags == tags
    assert [(s.number, s.title, s.note) for s in new.screens] == [
        (s.number, s.title, s.note) for s in screens
    ]
    for page, found in zip(screens, new.screens, strict=True):
        for obj, read in zip(page.objects, found.objects, strict=True):
            assert isinstance(obj, StyledObject)
            assert isinstance(read, StyledObject)
            assert type(read) is type(obj)
            assert (read.name, read.rect, read.extra) == (obj.name, obj.rect, ())
            assert getattr(read, "recipes", None) == getattr(obj, "recipes", None)
            for prop in ea9_fields.settings(type(obj)):
                value = get_field(read, prop.path)
                value = _default(type(read), prop.path) if value is None else value
                # The editor or the reader drops some values that have no effect. `losses` then has a note.
                noted = any(u.setting == prop.path and u.no_effect for u in read.unread)
                if value != get_field(obj, prop.path) and not noted:
                    yield page.title, prop.path, get_field(obj, prop.path), value


@windows
def test_each_setting_of_the_fixture_is_in_its_field(saved: ScreenProject) -> None:
    found = [each for each in _differences(saved) if each[0] not in UNUSED.get(each[1], ())]
    # A button of the alarm list without a value is off if it is one of the first three, and on otherwise.
    lists = [each for each in found if each[1] == "buttons.each"]
    for _, _, old, new in lists:
        assert isinstance(old, tuple) and isinstance(new, tuple)
        whole = (*new, *[None] * (len(old) - len(new)))
        assert old == tuple(n > 2 if one is None else one for n, one in enumerate(whole))
    # C-more shows the same texts with each type of number, so the reader always returns the one of pycmore.
    kinds = [each for each in found if each[1] == "number_type"]
    assert {new for _, _, _, new in kinds} == {1}
    assert [each for each in found if each not in lists + kinds] == []


@windows
def test_the_fixture_has_no_loss(saved: ScreenProject) -> None:
    # No screen can have all these settings at once, so `write_ea9` refuses the objects.
    losses = [str(loss) for loss in saved.losses if not loss.note]
    assert [loss for loss in losses if "write_ea9 refuses it: " not in loss] == []
    unread = [u for s in saved.screens for o in s.objects for u in getattr(o, "unread", ())]
    assert [u for u in unread if not u.no_effect] == []


@windows
def test_a_script_of_the_fixture_names_each_object(saved: ScreenProject) -> None:
    from pycmore.ea9._script import made_script

    script = made_script(saved)
    count = sum(len(page.objects) for page in saved.screens)
    assert 0 < script.missing < count
    compile(script.text, "fields.py", "exec")


@windows
def test_a_script_needs_few_trials_to_keep_the_valid_settings(
    saved: ScreenProject, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pycmore.ea9._script import _Writer

    trial, trials = _Writer.trial, []

    def counted(self: Any, *args: Any) -> Any:
        trials.append(args)
        return trial(self, *args)

    monkeypatch.setattr(_Writer, "trial", counted)
    writer = _Writer(saved, {page.number for page in saved.screens}, Path("screens.py"))
    script = writer.script()
    assert script.problems == ()  # `write_ea9` accepts the new project.
    items = [item for page in writer.pages for item in page.items]
    assert len(trials) < 5 * len(items)
    # pycmore refuses the limits of two bands of this gauge, one after the other.
    (gauge,) = (i for i in items if i.function == "gauge" and i.arguments.get("tag") == "T88")
    assert {
        "needle_color",
        "scaling.enabled",
        "scaling.plc1",
        "description",
    } <= gauge.settings.keys()
    assert "low.value" in gauge.left_out
    said = " ".join(line.strip("# ") for line in script.text.splitlines())
    assert "About low.value: low.value is 34. It must be in the range, 24 to 25." in said


# What `write_ea9` wrote


def _as_written(read: Any, written: Any, tags: Mapping[str, Tag]) -> Any:
    """Return the object *read* with what `write_ea9` does not take from *written* or does not write.

    It adds the settings in `FIXED` and the Data Type of an entry or a display by itself. The file has no
    `longest_text`, and the reader calculates one.
    """
    changes = {"longest_text": written.longest_text} if hasattr(read, "longest_text") else {}
    added = read.FIXED
    if isinstance(read, NumericEntry | NumericDisplay) and (
        tag := tags.get(read.shown_tag() or "")
    ):
        added += tuple(item for item in (number_format(tag),) if item)
    return replace(read, extra=(*read.extra, *added), **changes)


@windows
def test_read_ea9_reads_what_write_ea9_wrote(tmp_path: Path) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", LayoutWarning)
        screens, tags = ea9_fields.every_type(tmp_path)
        write_ea9(tmp_path / "every.eap9", screens, tags)
        new = read_ea9(tmp_path / "every.eap9")
        contents = ProjectContents(new.tags, {page.number for page in screens})
        old = [_fitted(page, contents) for page in sorted(screens, key=lambda s: s.number)]
    assert [str(loss) for loss in new.losses if not loss.note] == []
    assert new.tags == tags
    kinds = set()
    for page, read in zip(old, new.screens, strict=True):
        assert (read.number, read.title, read.note) == (page.number, page.title, page.note)
        for obj, found in zip(page.objects, read.objects, strict=True):
            kinds.add(type(obj).__name__)
            assert _as_written(found, obj, tags) == obj
    assert kinds == ea9_fields.TYPES.keys()


@windows
def test_write_ea9_accepts_what_read_ea9_read(tmp_path: Path) -> None:
    """An old project can have what C-more shows wrong, and pycmore writes it again as it is."""
    file = Picture(2, 1, bytes(6))
    objects = (
        Rectangle("Turned", Rect(20, 20, 100, 100), angle=45),
        Rectangle("Out", Rect(0, 200, 100, 100), angle=45),
        Line("Up", Rect(0, 0, 400, 1), angle=90),
        Circle("Ring", Rect(0, 0, 400, 10), ellipse=True, angle=90),
        NumericDisplay(
            "Break", Rect(200, 100, 200, 80), tag="Level", suffix="a\r\nb", prefix="c\td"
        ),
        StaticBitmap(
            "Pump", Rect(400, 100, 80, 80), picture=file, stretch=True, alignment=Alignment.TOP_LEFT
        ),
        AnalogMeter(
            "Dial",
            Rect(400, 200, 300, 200),
            tag="Level",
            range=Range(minimum=0, maximum=1),
            divisions=Divisions(shown=False),
            display=DigitalDisplay(shown=False, fractional_digits=8),
        ),
    )
    first, again = tmp_path / "a.eap9", tmp_path / "b.eap9"
    tags = [Tag("Level", TagDataType.FLOATING_PT_32)]
    with warns("The panel does not show the part past its edge"):
        write_ea9(first, [ea9_objects.Screen(1, "Old", objects)], tags)
    old = read_ea9(first)
    with pytest.warns(LayoutWarning) as caught:
        write_ea9(again, old.screens, old.tags)
    found = "\n".join(whole_texts(caught))
    assert re.findall(r"'(\w+)' has the angle", found) == ["Out", "Up", "Ring"]
    assert read_ea9(again).screens == old.screens


@windows
@pytest.mark.parametrize(
    "size",
    [
        PANEL_7IN,
        PANEL_10IN,
        PANEL_7IN.portrait,
        # No constant has these pixels.
        PanelSize(720, 480),
        PanelSize(720, 480).portrait,
    ],
    ids=str,
)
def test_the_panel_is_that_of_the_screens(tmp_path: Path, size: Any) -> None:
    with Panel(size, tags=[Tag("PUMP", TagDataType.DISCRETE)]) as hmi, Screen(1, "Main"):
        button("Pump", tag="PUMP")
    write_ea9(tmp_path / "a.eap9", hmi)
    new = read_ea9(tmp_path / "a.eap9")
    assert new.panel == size
    assert new.model is None
    with pytest.raises(ValueError, match="Pass what read_micro returned. A project from read_ea9"):
        move_screens(new, PANEL_10IN)


@windows
def test_a_panel_that_can_be_a_cm5_or_an_ea9_panel_is_a_cm5(tmp_path: Path) -> None:
    """The script says to pass the other constant for an EA9 panel."""
    with Panel(PANEL_EA9_7IN, tags=[Tag("PUMP", TagDataType.DISCRETE)]) as hmi, Screen(1, "Main"):
        button("Pump", tag="PUMP")
    write_ea9(tmp_path / "a.eap9", hmi)
    assert read_ea9(tmp_path / "a.eap9").panel is PANEL_7IN


@windows
@pytest.mark.parametrize(
    ("number", "size", "model", "constant"),
    [
        (103, (800, 600), "EA9-T8CL", "PANEL_EA9_8IN"),
        (105, (800, 600), "EA9-T12CL", "PANEL_EA9_12IN"),
        (108, (480, 800), "EA9-T7CL", "PANEL_EA9_7IN.portrait"),
        (109, (1024, 600), "EA9-T10WCL", "PANEL_EA9_10IN_WIDE"),
        (100, (640, 480), "EA9-RHMI", code(PanelSize(640, 480))),
    ],
)
def test_a_project_of_the_editor_names_its_panel(
    tmp_path: Path, number: int, size: tuple[int, int], model: str, constant: str
) -> None:
    """The numbers are those that the EA9 editor 6.80 writes for a blank project of each panel."""
    data = bytearray(FIXTURE.read_bytes())
    at = struct.unpack_from("<I", data)[0]
    data[at + 60] = number
    first = parse_project(FIXTURE.read_bytes()).sections[0]
    assert first is not None
    struct.pack_into("<II", data, at + protocol_list(first, EA9)[1] + 14, *size)
    (tmp_path / "a.eap9").write_bytes(data)
    project = read_ea9(tmp_path / "a.eap9")
    assert (project.model, (project.panel.width, project.panel.height)) == (model, size)
    assert project.panel.ea9
    assert panel_code(project, _TARGETS[False].panels) == (constant, "")


@windows
@pytest.mark.parametrize(
    ("size", "constant", "others"),
    [
        (PANEL_7IN, "PANEL_7IN", "PANEL_EA9_7IN has"),
        (PANEL_EA9_12IN, "PANEL_EA9_8IN", "PANEL_EA9_10IN and PANEL_EA9_12IN have"),
        (PANEL_EA9_15IN.portrait, "PANEL_EA9_15IN.portrait", None),
        (PanelSize(720, 480), code(PanelSize(720, 480)), None),
    ],
    ids=str,
)
def test_a_script_names_the_other_panels_of_the_same_size(
    tmp_path: Path, size: Any, constant: str, others: str | None
) -> None:
    """A file of `write_ea9` does not say which panel it is for."""
    with Panel(size, tags=[Tag("PUMP", TagDataType.DISCRETE)]) as hmi, Screen(1, "Main"):
        button("Pump", tag="PUMP")
    write_ea9(tmp_path / "a.eap9", hmi)
    script = made_script(read_ea9(tmp_path / "a.eap9"), exact=False).text
    head = f"with Panel({constant}, tags=tags) as hmi:"
    assert head in script
    choose = ""
    if constant == "PANEL_7IN":
        choose = (
            "For an EA9 panel, pass that one, because pycmore then warns about what an EA9 panel shows "
            "differently. "
        )
    note = (
        f"The old file does not say which panel it is for. {others} the same size. {choose}{head}"
    )
    # A long comment has two lines.
    said = " ".join(script.replace("\n# ", " ").split())
    assert (note in said) == (others is not None)
    assert ("does not say which panel" in script) == (others is not None)


def _choose_panel(path: Path, number: int, size: tuple[int, int] | None = None) -> None:
    """Change the number of the panel in a file of `write_ea9`, and its size, as the editor does."""
    container = parse_container(path.read_bytes())
    first, *others = container.sections
    assert first is not None
    changed = bytearray(first)
    changed[60] = number
    if size:
        struct.pack_into("<II", changed, protocol_list(first, EA9)[1] + 14, *size)
    path.write_bytes(format_container(replace(container, sections=(bytes(changed), *others))))


@windows
@pytest.mark.parametrize("number", [108, 106])
@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_10IN], ids=str)
def test_a_window_does_not_decide_the_panel(tmp_path: Path, size: Any, number: int) -> None:
    """The file has only a popup window. `write_ea9` writes 108, and 106 is the number of an EA9-T15CL."""
    with Panel(size, tags=[Tag("SHOW", TagDataType.DISCRETE)]) as hmi:
        with Screen(1, "Main"):
            button("Show", tag="SHOW")
        with Popup(101, "Pump", tag="SHOW"):
            button("Stop", tag="SHOW")
    (window,) = (s for s in hmi.screens if s.number == 101)
    write_ea9(tmp_path / "a.eap9", [window], hmi.tags)
    _choose_panel(tmp_path / "a.eap9", number)
    project = read_ea9(tmp_path / "a.eap9")
    assert project.panel == PANEL_7IN  # The size of each file of `write_ea9`.
    assert project.model == (None if number == 108 else "EA9-T15CL")


@windows
def test_a_file_of_write_ea9_never_names_a_panel(tmp_path: Path) -> None:
    write_ea9(tmp_path / "a.eap9", [ea9_objects.Screen(1, "Blank", ())])
    assert read_ea9(tmp_path / "a.eap9").model is None


@windows
def test_the_editor_names_the_panel_also_for_screens_of_another_size(tmp_path: Path) -> None:
    with Panel(PANEL_10IN, tags=[Tag("PUMP", TagDataType.DISCRETE)]) as hmi, Screen(1, "Main"):
        button("Pump", tag="PUMP")
    write_ea9(tmp_path / "a.eap9", hmi)
    _choose_panel(tmp_path / "a.eap9", 106, (1024, 768))
    project = read_ea9(tmp_path / "a.eap9")
    assert (project.model, project.panel) == ("EA9-T15CL", PANEL_EA9_15IN)


# The defaults of the editor

_NONE = "Without it, the object has none."
_SAME = "Nobody has measured the default. write_ea9 leaves the setting out too, so C-more uses the same one."
_KEYPAD = "Nobody has measured it. For a Floating_PT_32 tag, write_ea9 writes 11404 and read_ea9 notes it."
_NEEDED = "write_ea9 refuses an object without it."
_CALCULATED = "The editor and write_ea9 calculate it."
_ELSEWHERE = "Another table has it: _BUTTON_TEXTS, _ZEROS or RESET_COUNT."
_BANDS = tuple(f"{band}.value" for band in ("low_low", "low", "high", "high_high"))
_TARGET = ("enabled", "value", "color", "colors_above", "bar_color", "track_color")
_NO_DEFAULT: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...] = (
    # Each type has a description.
    (_NONE, tuple(CLASSES), ("description",)),
    (_NONE, ("NumericDisplay", "NumericEntry"), ("prefix", "suffix")),
    (_NONE, ("GraphicIndicatorLight", "MultiStateIndicator"), ("label.text",)),
    (_NONE, ("IncDecValue",), ("content.text",)),
    (_NONE, ("Recipe",), ("texts", "data_types")),
    (_NONE, ("CallRecipe",), ("sheet",)),
    (_NONE, ("ScreenSelector",), ("screens",)),
    (_NONE, ("LineTrendGraph",), ("line_names",)),
    (_SAME, ("AnimationBitmap", "StaticBitmap", "Circle", "Line", "Rectangle"), ("angle",)),
    (_SAME, ("AnalogMeter", "BarMeter", "Slider"), ("back_color",)),
    (_SAME, ("AnalogMeter",), ("start_angle", "sweep", *_BANDS)),
    (_SAME, ("BarMeter",), ("display.back_color", *(f"target.{name}" for name in _TARGET))),
    (_SAME, ("AlarmMessage2",), ("column_order",)),
    (_SAME, ("TextEntry",), ("keypad",)),
    (_SAME, ("NumericEntry", "Recipe"), ("notification.timeout",)),
    (_KEYPAD, ("NumericEntry",), ("keypad",)),
    (_NEEDED, ("LineTrendGraph",), ("range.maximum",)),
    (_NEEDED, ("QR",), ("text",)),
    (_NEEDED, ("MultiStateIndicator",), ("texts",)),
    (_CALCULATED, ("AnimationBitmap", "MultiStateBitmap"), ("count",)),
    (_CALCULATED, ("AnimationBitmap", "StaticBitmap"), ("drawn_width", "drawn_height")),
    (_ELSEWHERE, ("RadioButton",), ("on_texts", "off_texts")),
    (_ELSEWHERE, ("TriStateSwitch",), ("texts",)),
    (_ELSEWHERE, ("Recipe",), ("numbers",)),
    (_ELSEWHERE, ("AlarmMessage2",), ("buttons.each",)),
)
NO_DEFAULT = {
    (name, path): why for why, names, paths in _NO_DEFAULT for name in names for path in paths
}
"""Why `_ea9_defaults.py` has no default for a setting, by its type and its path."""


def test_a_setting_has_a_default_or_a_reason() -> None:
    """The editor leaves out a setting with its default, so a reader must know what a missing one means.

    If this test names a setting, save an object with the default in the editor and see what the file lacks. Add the value
    to `_ea9_defaults.py`.
    """
    unknown = {
        (name, prop.path)
        for name, cls in CLASSES.items()
        for prop in cls.SETTINGS
        # The editor always writes a font. A missing tag or picture is none.
        if prop.path != "name" and prop.rule.unset is not False and not prop.rule.refers
        if not isinstance(prop.rule, Each) or isinstance(prop.rule, One)
        if _default(cls, prop.path) is None
    } | {
        (name, prop.path)
        for name, cls in CLASSES.items()
        for prop in cls.SETTINGS
        if isinstance(prop.rule, Each) and not isinstance(prop.rule, One) and not prop.rule.refers
        if prop.path not in _ENTRIES.get(name, {})
    }
    assert unknown - NO_DEFAULT.keys() == set()
    assert NO_DEFAULT.keys() - unknown == set()


def test_a_default_by_the_last_part_of_a_path_is_known() -> None:
    """A setting such as `label.back_color` has the default of `back_color`. Check a group in the editor before you add it."""
    groups = {
        prop.path.rpartition(".")[0]
        for name, cls in CLASSES.items()
        for prop in cls.SETTINGS
        if "." in prop.path and prop.path not in {**_DEFAULTS, **_OWN_DEFAULTS.get(name, {})}
        if prop.path.rpartition(".")[2] in _DEFAULTS
    }
    states = {"on", "off", "active_confirmed", "inactive"}
    bands = {"low_low", "low", "high", "high_high", "target"}
    parts = {"label", "value", "content", "count", "up", "down", "number"}
    others = {"visibility", "focus", "display", "divisions"}
    assert groups == states | bands | parts | others


@pytest.mark.parametrize("name", ea9_fields.TYPES)
def test_each_default_is_a_value_of_its_field(name: str) -> None:
    (page,) = (s for s in ea9_fields.project()[0] if s.title == name)
    obj = page.objects[0]
    assert isinstance(obj, StyledObject)
    rules = {prop.path: prop.rule for prop in obj.SETTINGS}
    empty = with_fields(
        obj, {p.path: p.rule.unset for p in obj.SETTINGS if p.path != "name"} | {"name": "A"}
    )
    for path, value in ea9_defaults(empty).items():
        rule = rules[path]
        assert not isinstance(rule, Each) or isinstance(rule, One)
        assert rule.check(value) is None, path
        assert rule.decode(rule.encode(value)) == value, path


@pytest.mark.parametrize("value", [0, 101, 184, 255])
def test_a_number_that_the_editor_never_sets_is_ignored(value: int) -> None:
    trend = CLASSES["LineTrendGraph"]
    record = ObjectRecord("LineTrendGraph", (0, 0, 99, 99), ())
    noisy = replace(record, properties=(Property(_OPERATE, value),))
    assert without_calculated(noisy, trend) == without_calculated(record, trend)


# The sheets and the errors


@pytest.mark.parametrize(
    "sheet",
    [
        RecipeSheet(("A", "B"), (("One", (True, 2)), ("Two", (False, -3.5)))),
        RecipeSheet(("A",), (("'quoted", ("text",)),)),
        RecipeSheet(("A:B",), (("One", (1,)),)),
    ],
)
def test_a_recipe_sheet_reads_its_own_text(sheet: RecipeSheet) -> None:
    kinds = {name: TagDataType.SIGNED_INT_16 for name in sheet.tags}
    kinds |= {
        name: TagDataType.DISCRETE if isinstance(value, bool) else kinds[name]
        for name, value in zip(sheet.tags, sheet.recipes[0][1], strict=True)
    }
    kinds |= {
        name: TagDataType.ASCII_STRING
        for name, value in zip(sheet.tags, sheet.recipes[0][1], strict=True)
        if isinstance(value, str)
    }
    tags = {name: Tag(name, kind) for name, kind in kinds.items()}
    assert RecipeSheet.read(sheet.text(tags)) == sheet


def test_read_project_names_what_it_cannot_read(tmp_path: Path) -> None:
    for name, data, says in (
        ("a.cmpv", b"EA-PRJ", "encrypts the screens of a .cmpv file"),
        ("a.eap9", b"other", "It is not a project of the EA9 editor or of C-more Micro."),
        ("b.eap9", b"", "It is not a project of the EA9 editor or of C-more Micro."),
    ):
        (tmp_path / name).write_bytes(data)
        with pytest.raises(ValueError, match=says) as error:
            read_project(tmp_path / name)
        assert str(tmp_path / name) in str(error.value)
    data = bytearray(FIXTURE.read_bytes())
    at = struct.unpack_from("<I", data)[0]
    data[at + 10 : at + 12] = (0x999).to_bytes(2, "little")
    (tmp_path / "c.eap9").write_bytes(data)
    with pytest.raises(ValueError, match="pycmore reads the versions 6.52 and 6.80"):
        read_project(tmp_path / "c.eap9")


@windows
def test_read_project_goes_by_the_contents(tmp_path: Path) -> None:
    with Panel(PANEL_EA3_4IN, tags=[]) as hmi, Screen(1, "Main", title_bar=False):
        pass
    write_micro(tmp_path / "a.mgp", hmi)
    (tmp_path / "a.mgp").rename(tmp_path / "a.eap9")
    assert read_project(tmp_path / "a.eap9").model == "EA3-T4CL"
    (tmp_path / "b.mgp").write_bytes(FIXTURE.read_bytes())
    assert read_project(tmp_path / "b.mgp").model == "EA9-T7CL"


@windows
@pytest.mark.parametrize("name", ["many.mgp", "many.eap9"])
def test_read_project_reads_a_project_with_many_screens(tmp_path: Path, name: str) -> None:
    # The header has an entry for each screen, so the first section starts later.
    micro = name.endswith(".mgp")
    size = PANEL_EA3_4IN if micro else PANEL_7IN
    screens = [ea9_objects.Screen(number, f"Page {number}", panel=size) for number in range(1, 301)]
    write: Any = write_micro if micro else write_ea9
    write(tmp_path / name, screens)
    assert len(read_project(tmp_path / name).screens) == 300


@windows
@pytest.mark.parametrize("name", ["Arial", "Verdana", "Kino MT"])
def test_the_character_set_that_an_import_gives_a_font_is_no_loss(
    tmp_path: Path, name: str
) -> None:
    """The EA9 editor 6.80 gives seven of its fonts the character set 1 when it imports screens."""
    font = Font(name, 33)
    with Panel(PANEL_7IN, tags=[]) as hmi, Screen(1, "Main"):
        text("Hello", font=font, height=100)
    write_ea9(tmp_path / "a.eap9", hmi)
    old = read_ea9(tmp_path / "a.eap9")
    entry = name.encode("utf-16-le") + b"\0%c" + struct.pack("<H", 33)
    with_new_section(tmp_path / "a.eap9", tmp_path / "b.eap9", entry % 0, entry % 1)
    new = read_ea9(tmp_path / "b.eap9")
    assert (new.screens, new.losses) == (old.screens, old.losses)
    assert [get_field(o, "content.font") for o in new.screens[0].objects[-1:]] == [font]
    write_ea9(tmp_path / "c.eap9", new.screens, new.tags)


@windows
@pytest.mark.filterwarnings("ignore::pycmore.screens.LayoutWarning")
@pytest.mark.parametrize("form", [EA9, MICRO], ids=["eap9", "mgp"])
def test_a_picture_that_pycmore_cannot_read_leaves_the_others_alone(
    tmp_path: Path, form: Any
) -> None:
    source = FIXTURE.parents[2] / "cmore-micro" / "v4.51" / "pictures.mgp"
    if form == EA9:
        source = tmp_path / "every.eap9"
        write_ea9(source, *ea9_fields.every_type(tmp_path))
    container = parse_container(source.read_bytes(), form)
    section = container.sections[3]
    assert section is not None
    head, old, unread = read_images(section, form)
    first = next(iter(old))
    # Byte 16 of the header of a picture is its compression. The first header follows a number and a size.
    at = len(head) + 2 + 6 + 16
    damaged = section[:at] + b"\x01" + section[at + 1 :]
    assert unread == {} and read_images(damaged, form)[1] == {
        n: picture for n, picture in old.items() if n != first
    }
    sections = (*container.sections[:3], damaged, *container.sections[4:])
    path = tmp_path / f"damaged{source.suffix}"
    path.write_bytes(format_container(replace(container, sections=sections), form))
    new, before = read_project(path), read_project(source)
    (loss,) = (loss for loss in new.losses if loss.kind == "Picture" and not loss.note)
    assert (loss.name, loss.screen) == (f"<{first}>", None)
    assert loss.reason.startswith("pycmore cannot read it. The picture has the compression 1.")
    lost = {picture for s in before.screens for picture in screen_pictures(s)}
    lost -= {picture for s in new.screens for picture in screen_pictures(s)}
    assert lost <= {old[first]}


@windows
def test_an_unreadable_value_is_a_loss(tmp_path: Path) -> None:
    with Panel(PANEL_7IN, tags=[Tag("PUMP", TagDataType.DISCRETE)]) as hmi, Screen(1, "Main"):
        button("Pump", tag="PUMP")
    write_ea9(tmp_path / "a.eap9", hmi)
    project = parse_project((tmp_path / "a.eap9").read_bytes())
    (page,) = project.screens
    objects = []
    for obj in page.objects:
        ids = {p.id: p.path for p in CLASSES[obj.type_name].SETTINGS}
        items = tuple(
            replace(item, value=99) if ids.get(item.id) == "tag" else item
            for item in obj.properties
        )
        objects.append(replace(obj, properties=items))
    page = replace(page, objects=tuple(objects))
    (tmp_path / "b.eap9").write_bytes(format_project(replace(project, screens=(page,))))
    losses = [loss for loss in read_ea9(tmp_path / "b.eap9").losses if loss.screen == 1]
    assert [loss.setting for loss in losses if loss.setting] == ["tag"]
    assert not any(loss.note for loss in losses)
