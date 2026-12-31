"""Test that `read_micro` puts each setting of a project that EA1-PGM 4.51 saved in the right field.

`devtools/micro_field_fixture.py` makes the fixture from `tests/micro_fields.py`. Only `fields.mgp` is older,
and has the settings in `OLDER` there too. A reader and a writer that
swap the same two settings agree with each other, so the fixture alone does not prove that a setting is in
the right field. This is the proof for each setting:

- **A picture:** the texts, colors, fonts, effects and alignments of a caption, a value and a label; the
  position of a label and whether it shows; the frame and the style; the digits, the comma, the prefix and
  the suffix of a number; the target line of a bar but its tag; and every setting of a shape but `fixed`,
  `visibility` and `description`. We compared the pictures of EA1-PGM with the list of these settings.
- **The name of the setting in EA1-PGM.exe:** all of these, and also the tags, the action, the screen, the
  limits, the scaling, the condition, the text that blinks, the description, and the look of a button or a lamp
  while its bit is off. `tests/test_micro_settings.py` compares the names. It also compares the numbers of an
  action and a comparison with those of EA1-PGM.
- **Neither:** `visibility.enabled` and `fixed`. Their names in EA1-PGM do not
  say clearly what they do. `UNCLEAR` in `tests/test_micro_settings.py` has the names. Only a check in the
  dialogs of EA1-PGM can prove these fields.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, get_args

import pytest

from pycmore.ea9 import _micro
from pycmore.ea9._container import parse_container
from pycmore.ea9._fonts import Font
from pycmore.ea9._micro_alarms import Backlight, Led
from pycmore.ea9._object import StyledObject, get_field
from pycmore.ea9._records import parse_project
from pycmore.ea9._schema import LabelPosition
from pycmore.ea9.kinds import CLASSES
from pycmore.ea9.kinds.meters import AnalogMeter, BarMeter
from pycmore.ea9.kinds.pictures import _Bitmap
from pycmore.ea9.kinds.screen_buttons import ScreenSelector
from pycmore.ea9.kinds.system_controls import AdjustContrast
from pycmore.ea9.kinds.trends import LineTrendGraph
from pycmore.ea9.micro import MICRO, ScreenProject, read_micro, write_micro

from . import micro_candidates as candidates
from . import micro_fields as fields

FIXTURES = Path(__file__).parent / "fixtures" / "cmore-micro" / "v4.51"
windows = pytest.mark.skipif(sys.platform != "win32", reason="Tags need the Jet database.")
# EA1-PGM adds these to an object that does not have them.
ADDED = (Font("Arial", 9), 0.25)


def _set(obj: StyledObject) -> dict[str, Any]:
    return {
        prop.path: value
        for prop in obj.SETTINGS
        if prop.rule.is_set(value := get_field(obj, prop.path))
    }


def _accepted(name: str) -> Iterator[str]:
    kind = _micro.TYPES[name]
    # C-more Micro has one keypad, and one style of a numeric entry. A shape has a solid line only.
    only_one = {("NumericEntry", "keypad"), ("NumericEntry", "object_style")}
    only_one |= {("TextEntry", "keypad"), ("TextEntry", "object_style"), ("TextEntry", "password")}
    only_one |= {
        ("RadioButton", "tag_option"),
        ("Rectangle", "line_style"),
        ("Circle", "line_style"),
    }
    for prop in CLASSES[name].SETTINGS:
        if (
            kind.accepts(prop.id)
            and prop.id not in kind.apart
            and (name, prop.path) not in only_one
        ):
            yield prop.path


# The objects


@pytest.mark.parametrize("name", _micro.TYPES)
def test_the_objects_set_each_field(name: str) -> None:
    objects = [obj for obj in fields.objects() if type(obj).__name__ == name]
    used = {path for obj in objects for path in _set(obj)}
    assert set(_accepted(name)) <= used


FULL = [obj for obj in fields.objects() if str(obj.name).endswith("Full")]


# The fields that have the same number, although they are of different kinds. A swap of two of them would not
# show in the first object of the type.
_STYLE = frozenset({"object_style", "label.position"})
_LABEL = frozenset({"label.alignment", "visibility.condition"})
_DIGITS = _LABEL | {"total_digits"}
_EFFECT = frozenset({"frame", "label.back_effect"})
_VALUE = frozenset({"alignment", "visibility.value"})
SAME_NUMBER: dict[str, set[frozenset[str]]] = {
    "PB Full": {_STYLE, _LABEL},
    "IL Full": {_STYLE, _LABEL},
    "NE Full": {_DIGITS},
    "ND Full": {_DIGITS},
    "LN Full": {frozenset({"line_width", "ends"})},
    "TS Full": {_STYLE, _LABEL, _EFFECT},
    "LB Full": {_STYLE, _LABEL},
    "UD Full": {frozenset({"data_type", "operation", "label.position"}), _LABEL},
    "SE Full": {_LABEL, _EFFECT, frozenset({"back_effect", "on.text_color"})},
    "MD Full": {_LABEL, _VALUE},
    "RC Full": {_STYLE, _LABEL},
    "TE Full": {_LABEL, _VALUE},
    "TD Full": {_LABEL},
    # Other objects of this type have each of the 40 styles, so a swap shows in them.
    "GL Full": {_LABEL | {"object_style"}},
    "BB Full": {_LABEL},
    # Another object has only the round button, and `object_type` can have only one value.
    "SS Full": {
        frozenset({"object_type", "popup_style", "label.position"}),
        _LABEL,
        frozenset({"content.alignment", "visibility.value"}),
    },
    # "LT Off" has a trigger tag too, and its `trigger_state` is 0.
    "LT Full": {frozenset({"sample_by", "trigger_state", "label.position"}), _LABEL},
}


@pytest.mark.parametrize("obj", FULL, ids=lambda obj: obj.name)
def test_no_two_fields_of_a_full_object_have_the_same_value(obj: StyledObject) -> None:
    kind, ids = _micro.TYPES[type(obj).__name__], {prop.path: prop.id for prop in obj.SETTINGS}
    paths: dict[Any, set[str]] = {}
    for path, value in _set(obj).items():
        # The tag to write must be that of `read_tag`. A band has only the source STATIC.
        if isinstance(value, bool) or path == "write_tag" or path.endswith(".source"):
            continue
        # The file has no such setting, such as the needle, which is always thin.
        if kind.accepts(ids[path]):
            # 1, 1.0 and an enum with the value 1 are equal, and so are their hashes.
            paths.setdefault(value, set()).add(path)
    same = {frozenset(found) for found in paths.values() if len(found) > 1}
    assert same == SAME_NUMBER.get(str(obj.name), set())


@pytest.mark.parametrize("name", _micro.TYPES)
def test_each_flag_is_set_alone(name: str) -> None:
    # Two flags that are always on together could be swapped without a difference.
    objects = [obj for obj in fields.objects() if type(obj).__name__ == name]
    flags = [{path: v for path, v in _set(obj).items() if isinstance(v, bool)} for obj in objects]
    patterns: dict[tuple[Any, ...], str] = {}
    for path in {path for found in flags for path in found} - {"keypad", "advanced"}:
        pattern = tuple(found.get(path) for found in flags)
        assert pattern not in patterns, f"{path} and {patterns[pattern]}"
        patterns[pattern] = path


# EA1-PGM

# A list needs its type, and either all screens or some of them. "SS Full" and "SS Some" have some, and "SS Full"
# and "SS Name" have another text on the buttons.
_LISTS = [str(obj.name) for obj in fields.objects() if type(obj).__name__ == "ScreenSelector"]
PANEL_DEFAULTS = [
    (name, key)
    for name in _LISTS
    for key in ("0x1730", "0x2733", "0x2734")
    if key == "0x2733"
    or (key == "0x1730" and name not in ("SS Full", "SS Some"))
    or (key == "0x2734" and name not in ("SS Full", "SS Name"))
]


# "LT Full" has the other value of both settings: it samples by a tag, when the bit turns on.
TREND_DEFAULTS = [
    (str(obj.name), "0x26a0" if obj.name == "LT Off" else "0x269d")
    for obj in fields.objects()
    if isinstance(obj, LineTrendGraph) and obj.name != "LT Full"
]


def _written(folder: Path, name: str) -> Path:
    path = folder / "written.mgp"
    screens, tags = fields.PROJECTS[name]
    messages, alarms = fields.MESSAGES.get(name), fields.ALARMS.get(name)
    write_micro(path, screens, tags, messages=messages, alarms=alarms)
    return path


@windows
@pytest.mark.parametrize(
    ("name", "defaults"),
    [
        ("fields", [("NE Comma", "0x2684"), ("ND Comma", "0x2684")]),
        ("selectors", []),
        ("controls", []),
        ("words", []),
        ("texts", []),
        ("alarms", []),
        ("dials", [("BM Full", "0x225d"), ("AM Full", "0x225d"), ("BM Up", "0x2674")]),
        # Another bar has the other value of each.
        (
            "targets",
            [("BM Target", "0x2791"), ("BM Follow", "0x2674"), ("BM Follow", "0x1783")],
        ),
        ("pictures", []),
        ("drawings", [("GL Label", "0x21fb"), ("GL POWER", "0x2674")]),
        ("panel", PANEL_DEFAULTS),
        ("trends", TREND_DEFAULTS),
    ],
    ids=[
        "fields",
        "selectors",
        "controls",
        "words",
        "texts",
        "alarms",
        "dials",
        "targets",
        "pictures",
        "drawings",
        "panel",
        "trends",
    ],
)
def test_no_value_is_a_default_of_ea1_pgm(
    tmp_path: Path, name: str, defaults: list[tuple[str, str]]
) -> None:
    project = candidates._by_name(parse_project(_written(tmp_path, name).read_bytes(), MICRO))
    # EA1-PGM leaves out the 3 digits of "NE Comma" and "ND Comma". They show that `read_micro` reads 3 then. It
    # leaves out the place of a label at the top, and "BM Up" and "AM Band 1" have one at the bottom. It also leaves
    # out some flags of a bar and of a gauge that are on, and another object has False for each of them. The source of a band
    # can be only 0.
    sources = {"0x2322", "0x2325", "0x2328", "0x232b"}
    # The same holds for the flags of the axes of a trend.
    with_flags = BarMeter | AnalogMeter | LineTrendGraph
    dials = {obj.name for obj in fields.objects() if isinstance(obj, with_flags)}
    if name == "pictures":
        # Each of these defaults has another value in another object. So a flag that `read_micro` puts in the
        # field of another flag shows there.
        found = [
            (settings["type"], key, settings)
            for objects in project.values()
            for name, settings in objects.items()
            if name
            for key in settings
        ]
        values: dict[tuple[str, str], set[str]] = {}
        for kind, key, settings in found:
            values.setdefault((kind, key), set()).add(str(settings[key]))
        usual = {(kind, key) for kind, key, each in found if candidates._is_default(key, each)}
        assert usual and all(len(values[each]) > 1 for each in usual)
        return
    assert [
        (name, key)
        for objects in project.values()
        for name, settings in objects.items()
        if name
        for key in settings
        if candidates._is_default(key, settings)
        and not (name in dials and settings[key] is True)
        and key not in sources
    ] == defaults


@windows
def test_ea1_pgm_left_out_the_digits_that_are_its_default() -> None:
    project = candidates._by_name(parse_project((FIXTURES / "fields.mgp").read_bytes(), MICRO))
    digits = {
        name: settings.get("0x2684")
        for objects in project.values()
        for name, settings in objects.items()
        if name in ("NE Full", "NE Comma", "ND Full", "ND Comma")
    }
    assert digits == {"NE Full": 5, "NE Comma": None, "ND Full": 5, "ND Comma": None}


def _fixture(folder: Path, name: str) -> Path:
    return FIXTURES / f"{name}.mgp"


def _is_older(path: str | None) -> bool:
    """Return whether *path* is a setting that `write_micro` refuses and that older versions wrote."""
    return (path or "").startswith(("scaling.", "use_display_tag", "display_tag"))


def _older_notes(project: ScreenProject) -> dict[str, dict[str, Any]]:
    """Return the scaling and the display tag that `read_micro` took out of each object, with the path of each field."""
    found: dict[str, dict[str, Any]] = {}
    for loss in project.losses:
        if _is_older(loss.setting):
            assert loss.note and loss.reason.startswith(_micro.NOT_USED)
            found.setdefault(str(loss.name), {})[str(loss.setting)] = loss.value
    return found


@windows
def test_the_note_about_scaling_speaks_of_the_limits_of_an_entry() -> None:
    losses = read_micro(FIXTURES / "fields.mgp").losses
    notes = {loss.name: loss.reason for loss in losses if loss.setting == "scaling.enabled"}
    assert notes.keys() == fields.OLDER.keys() - {"NE Display"}
    # Only "NE Full" has limits.
    assert {
        name
        for name, reason in notes.items()
        if "If they were meant for the scaled number" in reason
    } == {"NE Full"}


@windows
@pytest.mark.parametrize("source", [_written, _fixture], ids=["pycmore", "EA1-PGM"])
@pytest.mark.parametrize("name", fields.PROJECTS)
def test_each_setting_is_in_its_field(tmp_path: Path, name: str, source: Any) -> None:
    screens, tags = fields.PROJECTS[name]
    project = read_micro(source(tmp_path, name))
    # EA1-PGM saved `fields.mgp` with Button-1. pycmore reads that as `raised` and writes Button-2.
    button_1 = [
        (screen.number, obj.name, "frame")
        for screen in screens
        for obj in screen.objects
        if (name, source) == ("fields", _fixture)
        and isinstance(obj, StyledObject)
        and obj.frame == 25
    ]
    # EA1-PGM also saves the numbers for a list of all screens. They have no effect.
    all_screens = [
        (screen.number, obj.name, "screens")
        for screen in screens
        for obj in screen.objects
        if source is _fixture and isinstance(obj, ScreenSelector) and obj.all_screens
    ]
    # Nobody can choose these in EA1-PGM, but an older pycmore wrote them into `fields.mgp`, and EA1-PGM kept them.
    older = fields.OLDER if (name, source) == ("fields", _fixture) else {}
    assert _older_notes(project) == {
        name: {path: value for path, value in values.items() if _is_older(path)}
        for name, values in older.items()
    }
    lost = [
        (loss.screen, loss.name, loss.setting)
        for loss in project.losses
        if not _is_older(loss.setting)
    ]
    # Without the scaling, a tag that holds whole numbers cannot have the limit 950.5.
    refused = [(3, "NE Full", None)] if older else []
    assert sorted(lost, key=str) == sorted(button_1 + all_screens + refused, key=str)
    assert project.tags == {tag.tag_name: tag for tag in tags}
    assert [screen.title for screen in project.screens] == [s.title for s in screens]
    for wanted, screen in zip(screens, project.screens, strict=True):
        for own, obj in zip(wanted.objects, screen.objects, strict=True):
            assert isinstance(own, StyledObject) and isinstance(obj, StyledObject)
            assert (type(obj), obj.name, obj.rect) == (type(own), own.name, own.rect)
            assert obj.extra == ()
            for prop in own.SETTINGS:
                expected, found = get_field(own, prop.path), get_field(obj, prop.path)
                if prop.path in (others := older.get(str(own.name), {})):
                    # The notes have the scaling and the display tag, and the object is without them.
                    expected = (
                        others[prop.path] if prop.path == "range.maximum" else prop.rule.unset
                    )
                if expected is None and found in ADDED:
                    continue
                if (
                    expected is None
                    and found is False
                    and isinstance(own, _Bitmap | LineTrendGraph)
                ):
                    continue  # `write_micro` writes these flags also if they are off.
                if isinstance(own, AdjustContrast) and (prop.path, expected) == (
                    "value.font",
                    None,
                ):
                    # EA1-PGM leaves out this font, so `read_micro` fills it in.
                    expected = Font("KOYO6x8LO", 6)
                if source is _fixture and expected is LabelPosition.TOP:
                    # EA1-PGM leaves out this default.
                    expected = None
                assert found == expected, f"{own.name}: {prop.path}"


@windows
@pytest.mark.parametrize("source", [_fixture, _written], ids=["EA1-PGM", "pycmore"])
def test_each_value_of_a_message_is_in_its_own_field(
    tmp_path: Path, source: Callable[[Path, str], Path]
) -> None:
    project = read_micro(source(tmp_path, "words"))
    assert project.losses == ()
    assert project.messages == {message.number: message for message in fields.MESSAGES["words"]}


@windows
def test_each_value_of_an_alarm_is_in_its_own_field(tmp_path: Path) -> None:
    # EA1-PGM made these alarms in its dialog, from the same words.
    project = read_micro(_fixture(tmp_path, "alarms"))
    assert project.losses == ()
    assert project.alarms == fields.ALARMS["alarms"]


@windows
def test_write_micro_writes_the_records_that_ea1_pgm_wrote(tmp_path: Path) -> None:
    own, saved = (
        parse_container(source(tmp_path, "alarms").read_bytes(), MICRO).sections[1] or b""
        for source in (_written, _fixture)
    )
    # The start of the section has the version and the date.
    assert own[60:] == saved[60:]


def test_the_alarms_use_each_value() -> None:
    alarms = fields.ALARMS["alarms"]
    lights = [a.backlight for a in alarms if a.backlight is not None]
    pairs = [each for each in lights if isinstance(each, tuple)]
    first = {each[0] if isinstance(each, tuple) else each for each in lights}
    assert first == {second for _, second in pairs} == set(get_args(Backlight))
    assert {a.led for a in alarms} == {None, *get_args(Led)}
    assert {a.condition.comparison for a in alarms} == {"==", "!=", "<", ">", "<=", ">="}
    actions = [(bool(a.text), a.backlight is not None, a.beep, a.led is not None) for a in alarms]
    # Each action is alone in one alarm, and all of them are together in another one.
    alone = {tuple(n == m for m in range(4)) for n in range(4)}
    assert alone | {(True,) * 4} <= set(actions)
