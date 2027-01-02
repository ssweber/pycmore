"""Give `read_ea9` each setting of each object type with a value that a file should not have.

Whatever stands there, the reader returns, and `losses` has what is not in the objects. `tests/test_micro_sweep.py` does
the same for C-more Micro.
"""

from __future__ import annotations

import itertools
import sys
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import micro
from pycmore.ea9._convert import _all_names, _object_record, screen_pictures
from pycmore.ea9._ea9_defaults import _default
from pycmore.ea9._fonts import Font
from pycmore.ea9._object import ProjectContents, StyledObject, get_field, with_fields
from pycmore.ea9._records import ObjectRecord, Property
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import Maps, TagRef, single
from pycmore.ea9._warned import flaw_of
from pycmore.ea9.kinds import CLASSES
from pycmore.ea9.kinds.numbers import Range
from pycmore.ea9.micro import Loss
from pycmore.ea9.objects import CallRecipe, NumericEntry, RawObject
from pycmore.ea9.project import _fitted, _object_problems
from pycmore.screens import PANEL_7IN
from pycmore.tags import Tag, TagDataType

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

from tests.ea9_fields import TYPES, every_type  # noqa: E402

SYSTEM = 30001
"""The number of a tag that `read_ea9` names, and that is not among the tags of the project."""
MISSING = 25000
"""The number of a tag that the project does not have."""
_VALUES: tuple[Any, ...] = (True, False, -1, 0, 1, 2, 5, 9, 255, 70000, 2**31 - 1)
_VALUES += (-1.0, 0.0, 1.5, float("inf"), float("nan"), "", "x", "a\tb", "y" * 300)
_VALUES += ((), ((0, 0),), ((0, 1), (1, 1)), ((20, 1),), ((0, "x"),), ((0, SYSTEM),))
NUMBERS = {
    kind: Tag(f"N {kind}", kind)
    for kind in (
        *(TagDataType.SIGNED_INT_16, TagDataType.UNSIGNED_INT_16),
        *(TagDataType.SIGNED_INT_32, TagDataType.UNSIGNED_INT_32),
        *(TagDataType.BCD_INT_16, TagDataType.BCD_INT_32, TagDataType.FLOATING_PT_32),
    )
}
# The types that show or change a number, with it in `tag`.
SHOWS_NUMBER = ("NumericEntry", "NumericDisplay", "Slider", "AnalogMeter", "BarMeter", "Thumbwheel")

_CALCULATED = "The editor and pycmore calculate it from the picture and the object."
_ONE_TYPE = "In a file that has it twice, pycmore keeps the one for the type of the tag."
_ONE_LINE = "The trend has one line, and the second style is for none."
CHANGED = {
    ("AnimationBitmap", "drawn_width"): _CALCULATED,
    ("AnimationBitmap", "drawn_height"): _CALCULATED,
    ("StaticBitmap", "drawn_width"): _CALCULATED,
    ("StaticBitmap", "drawn_height"): _CALCULATED,
    ("NumericDisplay", "DATATYPE"): _ONE_TYPE,
    ("NumericEntry", "DATATYPE"): _ONE_TYPE,
    ("Rectangle", "off_color"): "The box has no tag, so it never shows this color.",
    ("LineTrendGraph", "line_styles"): _ONE_LINE,
    ("LineTrendGraph", "point_styles"): _ONE_LINE,
}
"""Why `write_ea9` writes another value of a setting without a note, by the type and the path."""
WORKS_THE_SAME = {
    ("IncDecValue", "data_type"): "In both simulators, the buttons wrote the same without it.",
}
"""Why `write_ea9` writes another value than the default without a note, by the type and the path."""


@pytest.fixture(scope="module")
def project(
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[dict[str, StyledObject], ProjectContents, Maps]:
    """Return a valid object of each type, and what their project has."""
    screens, tags = every_type(tmp_path_factory.mktemp("sweep"))
    tags |= {tag.tag_name: tag for tag in NUMBERS.values()}
    contents = ProjectContents(tags, {screen.number for screen in screens}, panel=PANEL_7IN)
    found: dict[str, StyledObject] = {}
    fonts: dict[Font, int] = {Font("Arial", 9): 1}
    pictures: dict[Any, int] = {}
    for screen in screens:
        for picture in screen_pictures(screen):
            pictures.setdefault(picture, len(pictures) + 1)
        for obj in _fitted(screen, contents).objects:
            assert isinstance(obj, StyledObject)
            found.setdefault(type(obj).__name__, obj)
            for prop in obj.SETTINGS:
                if isinstance(font := get_field(obj, prop.path), Font):
                    fonts.setdefault(font, len(fonts) + 1)
    assert found.keys() == TYPES.keys()
    maps = Maps({name: n for n, name in enumerate(tags, 1)}, fonts, pictures)
    return found, contents, maps


def _record(obj: StyledObject, maps: Maps) -> ObjectRecord:
    return _object_record(obj, maps, _all_names(maps))


def _read(
    record: ObjectRecord, contents: ProjectContents, maps: Maps, recipes: Any = None
) -> tuple[Any, Sequence[Loss]]:
    names = _all_names(maps)
    names = {**names, "tags": {**names["tags"], SYSTEM: "SYS Hour"}}
    return micro._read_object(
        record, names=names, contents=contents, unread_fonts={99: "a font"}, sheets=recipes
    )


def _properties(key: int) -> Iterator[Property]:
    for value in _VALUES:
        try:
            yield Property(key, value)
        except (TypeError, ValueError):
            continue


def _changed(record: ObjectRecord) -> Iterator[tuple[ObjectRecord, int]]:
    """Yield *record* without each setting, with an odd value in it, and with the setting twice."""
    cls = CLASSES[record.type_name]
    refs = {prop.id for prop in cls.SETTINGS if isinstance(single(prop.rule), TagRef)}
    ids = {prop.id for prop in cls.SETTINGS} | {item.id for item in record.properties}
    for key in sorted(ids):
        others = tuple(item for item in record.properties if item.id != key)
        own = tuple(item for item in record.properties if item.id == key)
        odd = [*_properties(key)]
        if key in refs and not key & 0x8000:
            odd += [Property(key, SYSTEM), Property(key, MISSING)]
        for items in ((), (*own, *own), *((item,) for item in odd), *((*own, i) for i in odd[:3])):
            yield replace(record, properties=(*others, *items)), key


def _said(record: ObjectRecord, key: int) -> str:
    return f"{key:#06x} {[item.value for item in record.properties if item.id == key]}"


def _is_kept(item: Property, written: Counter[Property]) -> bool:
    """Return whether *written* has *item*, or each entry of it that is not 0 if it is an array."""
    if written[item] or not isinstance(item.value, tuple):
        return bool(written[item])
    # The reader fills in the default of an entry that the array lacks.
    arrays = [each.value for each in written if each.id == item.id]
    whole = {entry for value in arrays if isinstance(value, tuple) for entry in value}
    return {entry for entry in item.value if entry[1]} <= whole


@pytest.mark.parametrize("name", TYPES)
def test_each_setting_is_in_the_object_or_a_loss(name: str, project: Any) -> None:
    objects, contents, maps = project
    record, sheets = _record(objects[name], maps), None
    if isinstance(call := objects[name], CallRecipe):
        sheets = {call.sheet: call.recipes}
    assert [loss for loss in _read(record, contents, maps, sheets)[1] if not loss.note] == []
    wrong = []
    for changed, key in _changed(record):
        obj, losses = _read(changed, contents, maps, sheets)
        what = _said(changed, key)
        if isinstance(obj, RawObject):
            assert obj.record.properties == changed.properties, what
            assert [loss.setting for loss in losses] == [None], what
            continue
        problems = [*_object_problems(replace(obj, project=contents), contents)]
        if any(not loss.note for loss in losses):
            continue
        assert problems == [], what
        # `write_ea9` writes the setting again, or a note names it.
        settings = {prop.id: prop for prop in obj.SETTINGS}
        own = settings.get(key)
        path = own.path if own else obj.setting_name(key) or f"{key:#06x}"
        off = own is not None and own.rule.unset is False
        written = Counter(_record(obj.fitted(contents), maps).properties)
        here = [i for i in changed.properties if i.id == key and not (off and i.value is False)]
        lost = [item for item in here if not _is_kept(item, written)]
        noted = {loss.setting for loss in losses}
        if lost and path not in noted and (name, path) not in CHANGED:
            wrong.append((what, path))
    assert not wrong, "\n".join(map(str, wrong))


@pytest.mark.parametrize("name", TYPES)
def test_an_object_without_each_setting_shows_the_same(name: str, project: Any) -> None:
    """`write_ea9` writes no other value than the default for a setting that the editor left out.

    So the `choices` of a type name each setting for which `fitted` chooses a value.
    """
    objects, contents, maps = project
    kinds = [{"tag": tag.tag_name} for tag in NUMBERS.values()] if name in SHOWS_NUMBER else [{}]
    for changes in kinds:
        whole = _record(replace(objects[name], unread=(), **changes), maps)
        paths = {prop.id: prop.path for prop in CLASSES[name].SETTINGS}
        for key, path in paths.items():
            left = tuple(item for item in whole.properties if item.id != key)
            obj, losses = _read(replace(whole, properties=left), contents, maps)
            if any(not loss.note for loss in losses):
                continue
            written = obj.fitted(contents)
            for each in paths.values():
                usual = _default(type(obj), each)
                chosen = get_field(written, each)
                if get_field(obj, each) is None and None not in (usual, chosen):
                    noted = each in {loss.setting for loss in losses}
                    same = chosen == usual or noted or (name, each) in CHANGED | WORKS_THE_SAME
                    assert same, (changes, path, each, chosen, usual)


@pytest.mark.parametrize("name", ["NumericEntry", "NumericDisplay"])
def test_an_object_with_more_decimals_than_the_default_digits_is_read(
    name: str, project: Any
) -> None:
    objects, contents, maps = project
    for tag, places in itertools.product(NUMBERS.values(), (1, 5, 6, 9)):
        obj = replace(objects[name], tag=tag.tag_name, total_digits=None, fractional_digits=places)
        read, losses = _read(_record(obj, maps), contents, maps)
        assert read.fractional_digits == places
        noted = any(loss.note and loss.setting == "total_digits" for loss in losses)
        most = read._most_digits(tag)
        assert noted == (places > 5 != most), (tag.tag_name, places)
        assert read.total_digits == (None if noted or most == 5 else 5)


# An old object keeps its look


def _written(obj: StyledObject, contents: ProjectContents) -> tuple[list[str], list[str]]:
    """Return why `write_ea9` refuses *obj*, and its warnings about the object."""
    return [*_object_problems(obj, contents)], obj.in_file(contents)[2]


def _old(
    project: Any, name: str, kind: TagDataType, lowest: float, highest: float, **changes: Any
) -> StyledObject:
    """Return what `read_ea9` makes of a scale for a tag of the type *kind* without its digits and decimals."""
    objects, contents, maps = project
    left_out = dict.fromkeys(_DIGITS)
    limits = {"tag": NUMBERS[kind].tag_name, "range.minimum": lowest, "range.maximum": highest}
    whole = with_fields(objects[name], left_out | limits | changes)
    whole = replace(whole, rect=Rect(0, 0, 400, 300), unread=())
    read, losses = _read(_record(whole, maps), contents, maps)
    assert [loss for loss in losses if not loss.note] == []
    return replace(read, project=contents)


_DIGITS = (
    *("display.total_digits", "display.fractional_digits"),
    *("divisions.decimals", "divisions.major"),
)
_FLOAT, _DOUBLE = TagDataType.FLOATING_PT_32, TagDataType.SIGNED_INT_32
_LONG = "has numbers of 6 digits on its scale, and a CM5 panel shows"
# A file without the decimals of the scale has 2 of them, and 0 for the digits.
_OTHER = "with 2 decimals, and an EA9 panel with 0"


@pytest.mark.parametrize(
    ("name", "kind", "lowest", "highest", "shown", "said"),
    [
        ("AnalogMeter", _FLOAT, 0, 1000, False, [_LONG]),
        ("AnalogMeter", _FLOAT, 0, 1000, True, [_LONG, _OTHER, "-999.99 to 999.99"]),
        ("AnalogMeter", _FLOAT, 0, 65535, False, ["has numbers of 7 digits on its scale"]),
        ("BarMeter", _FLOAT, 0, 9999, False, [_LONG]),
        ("BarMeter", _DOUBLE, 0, 100000, False, [_LONG]),
        ("BarMeter", _FLOAT, 0, 1, True, [_OTHER, "-999.99 to 999.99"]),
        ("Slider", _DOUBLE, 0, 100000, True, [_LONG, "99999"]),
        ("Slider", _FLOAT, 0, 5, True, ["with 0 decimals", "99999"]),
        ("Slider", _DOUBLE, 0, 100, True, ["99999"]),
        ("Slider", _DOUBLE, 0, 100, False, []),
    ],
)
def test_an_old_scale_gets_a_warning_and_no_refusal(
    name: str,
    kind: TagDataType,
    lowest: float,
    highest: float,
    shown: bool,
    said: list[str],
    project: Any,
) -> None:
    contents = project[1]
    obj = _old(project, name, kind, lowest, highest, **{"display.shown": shown})
    problems, warned = _written(obj, contents)
    assert problems == []
    shorts = [flaw_of(text).line(named=True) for text in warned]
    assert len(shorts) == len(said), shorts
    assert all(part in line for part, line in zip(said, shorts, strict=True)), shorts


@pytest.mark.parametrize("name", ["AnalogMeter", "BarMeter"])
@pytest.mark.parametrize("exponents", [True, False])
@pytest.mark.parametrize("ea9", [True, False])
def test_an_old_scale_says_what_a_cm5_shows_without_exponents(
    name: str, exponents: bool, ea9: bool, project: Any
) -> None:
    """A project on an EA9 panel can be on its way to a CM5."""
    size = replace(project[1].panel, ea9=ea9, exponents=exponents)
    obj = _old(project, name, _FLOAT, 0, 9999, **{"display.shown": False})
    problems, warned = _written(obj, replace(project[1], panel=size))
    assert problems == []
    (said,) = (flaw_of(text).line(named=True) for text in warned)
    shows = "with an exponent" if exponents else "as #####"
    assert said.endswith(f"{_LONG} them {shows}")


def test_a_call_with_the_same_numbers_is_refused(project: Any) -> None:
    contents = project[1]
    old = _old(project, "BarMeter", _DOUBLE, 0, 100000)
    problems, _ = _written(replace(old, project=None), contents)
    assert any("need 6 digits" in each for each in problems)


@pytest.mark.parametrize("name", ["NumericEntry", "NumericDisplay"])
def test_an_old_number_with_more_digits_than_its_tag_is_written_without_a_warning(
    name: str, project: Any
) -> None:
    objects, contents, maps = project
    tag = NUMBERS[TagDataType.BCD_INT_16].tag_name
    plain = replace(objects[name], tag=tag, total_digits=5, unread=())
    if isinstance(plain, NumericEntry):
        plain = replace(plain, range=Range())
    read, losses = _read(_record(plain, maps), contents, maps)
    assert [loss for loss in losses if not loss.note] == []
    assert _written(replace(read, project=contents), contents) == ([], [])
    problems, _ = _written(replace(read, project=None), contents)
    assert any("at most 4 digits" in each for each in problems)


@pytest.mark.parametrize("name", ["BarMeter", "AnalogMeter", "Slider"])
@pytest.mark.parametrize(
    ("total", "places", "highest", "said"),
    [
        (7, 5, 1000, "shows 7 digits, and its limits need 9"),
        (8, 5, 1000, "shows 8 digits, and its limits need 9"),
        (8, 0, 5, "shows its number with 0 decimals"),
        (8, 1, 1000, None),
    ],
)
def test_enough_digits_for_the_tag_can_be_too_few_for_the_limits(
    name: str, total: int, places: int, highest: float, said: str | None, project: Any
) -> None:
    if name == "AnalogMeter" and highest < 200:
        pytest.skip("the bands of this gauge go up to 200")
    digits = {"display.total_digits": total, "display.fractional_digits": places}
    digits["divisions.decimals"] = places
    obj = _old(project, name, _FLOAT, 0, highest, **digits, **{"display.shown": True})
    problems, warned = _written(obj, project[1])
    assert problems == []
    shorts = [flaw_of(text).line(named=True) for text in warned]
    about = [
        line for line in shorts if "digits, and its limits" in line or "shows its number" in line
    ]
    assert len(about) == (said is not None), shorts
    assert said is None or said in about[0]


@pytest.mark.parametrize("total", [7, 8])
def test_an_old_entry_can_have_too_few_digits_for_its_limits(total: int, project: Any) -> None:
    objects, contents, maps = project
    entry = replace(
        objects["NumericEntry"],
        tag=NUMBERS[_FLOAT].tag_name,
        total_digits=total,
        fractional_digits=5,
        range=Range(enabled=True, minimum=0, maximum=1000),
        unread=(),
    )
    read, _ = _read(_record(entry, maps), contents, maps)
    problems, warned = _written(replace(read, project=contents), contents)
    assert problems == []
    assert [f"shows {total} digits, and its limits need 9" in str(text) for text in warned] == [
        True
    ]


def test_an_old_list_without_a_button_for_some_screens_gets_a_warning(project: Any) -> None:
    objects, contents, maps = project
    whole = with_fields(objects["ScreenSelector"], {"next_page": False, "previous_page": False})
    whole = with_fields(whole, {"all_screens": True, "screens": None, "rollover": False})
    whole = with_fields(whole, {"button_columns": 2, "button_rows": None, "object_type": 0})
    old = replace(_read(_record(whole, maps), contents, maps)[0], project=contents)
    many = replace(contents, screens=set(range(1, 7)))
    problems, warned = _written(old, many)
    assert problems == []
    assert ["leaves out screens" in str(text) for text in warned] == [True]
    # With as many screens as buttons, the list has them all.
    assert _written(old, replace(contents, screens={1, 2})) == ([], [])


def test_a_note_says_what_write_ea9_chooses_for_the_type_of_the_tag(project: Any) -> None:
    objects, contents, maps = project
    wheel = replace(
        objects["Thumbwheel"],
        tag=NUMBERS[TagDataType.BCD_INT_16].tag_name,
        data_type=None,
        wheels=4,
    )
    entry = replace(objects["NumericEntry"], tag=NUMBERS[_FLOAT].tag_name, keypad=None)
    for obj, path in ((wheel, "data_type"), (entry, "keypad")):
        losses = _read(_record(replace(obj, unread=()), maps), contents, maps)[1]
        assert path in [loss.setting for loss in losses if loss.note]
