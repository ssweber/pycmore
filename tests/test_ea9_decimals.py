"""Check that the numbers of a call with `decimals=` are those that the operator sees.

A CM5 panel compares a limit with the number in the tag. On 2026-12-23, an entry with one decimal and the
limits 0 and 100 on a Signed_int_16 tag refused 50.0, because its tag gets 500.
"""

from __future__ import annotations

import re
import warnings
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import objects, project
from pycmore.ea9._calls import KINDS
from pycmore.ea9._devices import plan_file
from pycmore.ea9._object import ProjectContents, StyledObject, get_field, with_fields
from pycmore.ea9._panels import PANEL_7IN
from pycmore.ea9._schema import Number
from pycmore.ea9._warned import near
from pycmore.ea9.build import (
    PANEL_EA3_4IN,
    Panel,
    Screen,
    bar,
    gauge,
    numeric_display,
    numeric_entry,
    slider,
    when,
)
from pycmore.ea9.kinds import CLASSES
from pycmore.ea9.kinds.numbers import Pointed
from pycmore.ea9.objects import NumericEntry, Range
from pycmore.ea9.project import _base, write_ea9
from pycmore.ea9.svg import to_svg
from pycmore.tags import Tag, TagDataType
from tests.ea9_reports import report
from tests.test_ea9_digits import built, problems, refused

from .ea9_reports import warns, whole_texts

T = TagDataType
WORD, FLOAT = Tag("N", T.SIGNED_INT_16), Tag("N", T.FLOATING_PT_32)
LOW, HIGH = 0x5354, 0x5355
SCALES = [slider, bar, gauge]
LIMITED = [numeric_entry, *SCALES]


def in_file(obj: Any, tag: Tag, monkeypatch: pytest.MonkeyPatch) -> dict[int, Any]:
    """Return the settings that `write_ea9` writes for *obj*, by their IDs."""
    assert refused(obj, tag) == []
    records = []
    convert = project.screen_to_record

    def keep(*args: Any, **options: Any) -> Any:
        records.append(convert(*args, **options))
        return records[-1]

    monkeypatch.setattr(project, "screen_to_record", keep)
    # Jet, which writes the tags, runs only on Windows.
    monkeypatch.setattr(project, "_add_tags", lambda section, *_, **__: section)
    page = project._fitted(objects.Screen(1, "One", (obj,)), ProjectContents({"N": tag}, {1}))  # noqa: SLF001
    project._build(_base(), (page,), plan_file({"N": tag}, {}))  # noqa: SLF001
    (record,) = records
    return {item.id: item.value for item in record.objects[0].properties}


@pytest.mark.parametrize("add", LIMITED)
@pytest.mark.parametrize("known", [True, False])
@pytest.mark.parametrize(
    ("data_type", "limits", "decimals", "expected"),
    [
        (T.SIGNED_INT_16, (0, 100), 1, (0, 1000)),
        (T.SIGNED_INT_16, (0, 100), 2, (0, 10000)),
        (T.SIGNED_INT_16, (0, 100), 0, (0, 100)),
        (T.SIGNED_INT_16, (0, 100), None, (0, 100)),
        (T.SIGNED_INT_16, (-40.5, 60.5), 1, (-405, 605)),
        (T.SIGNED_INT_16, (-3276.8, 3276.7), 1, (-32768, 32767)),
        # 1.1 * 100 is 110.00000000000001 in floating point.
        (T.SIGNED_INT_16, (0.1, 1.1), 2, (10, 110)),
        (T.UNSIGNED_INT_16, (0, 6553.5), 1, (0, 65535)),
        (T.SIGNED_INT_32, (-50, 100000), 3, (-50000, 100000000)),
        (T.UNSIGNED_INT_32, (0, 4000000), 3, (0, 4000000000)),
        (T.BCD_INT_16, (0, 999.9), 1, (0, 9999)),
        (T.BCD_INT_32, (0, 999999.99), 2, (0, 99999999)),
        (T.FLOATING_PT_32, (0, 100), 1, (0, 100)),
        (T.FLOATING_PT_32, (-0.5, 0.5), 2, (-0.5, 0.5)),
    ],
)
def test_the_file_has_the_limits_as_the_tag_has_them(
    add: Any,
    known: bool,
    data_type: Any,
    limits: Any,
    decimals: Any,
    expected: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tag = Tag("N", data_type)

    def fill() -> None:
        add("N", tag=tag if known else "N", limits=limits, decimals=decimals, width=700)

    obj = built(fill)
    assert (obj.range.minimum, obj.range.maximum) == limits
    found = in_file(obj, tag, monkeypatch)

    assert (found[LOW], found[HIGH]) == expected
    assert found.get(0x2685, 0) == (decimals or 0)


def test_the_zones_and_the_start_of_a_bar_move_with_the_limits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    zones = {"warning": (60, 80.5), "danger": (80.5, 100)}
    options: dict[str, Any] = {"limits": (0, 100), "decimals": 1}
    for tag in (WORD, "N"):
        found = in_file(
            built(lambda: gauge("G", tag=tag, zones=zones, **options)),  # noqa: B023
            WORD,
            monkeypatch,
        )
        assert (found[0x5329], found[0x532C], found[HIGH]) == (600, 805, 1000)

        start = {"bipolar.enabled": True, "bipolar.value": 50.5}
        obj = built(lambda: bar("B", tag=tag, settings=start, **options))  # noqa: B023
        assert in_file(obj, WORD, monkeypatch)[0x535A] == 505


def test_the_numbers_of_settings_move_too(monkeypatch: pytest.MonkeyPatch) -> None:
    limits = {"range.enabled": True, "range.minimum": 5, "range.maximum": 100}
    obj = built(lambda: numeric_entry("N", tag=WORD, decimals=1, settings=limits))
    found = in_file(obj, WORD, monkeypatch)
    assert (found[LOW], found[HIGH]) == (50, 1000)

    places = {"display.fractional_digits": 1}
    obj = built(lambda: bar("B", tag=WORD, limits=(0, 100), settings=places))
    assert in_file(obj, WORD, monkeypatch)[HIGH] == 1000


@pytest.mark.parametrize("add", LIMITED)
def test_a_limit_with_too_many_decimals_is_an_error(add: Any) -> None:
    (problem,) = problems(lambda: add("N", tag=WORD, limits=(0, 50.25), decimals=1))

    assert "50.25, and decimals is 1. Raise decimals, or round the" in problem


def test_lower_decimals_is_no_advice_for_a_number_that_never_fits() -> None:
    tag = Tag("N", T.UNSIGNED_INT_16)
    (problem,) = problems(lambda: numeric_entry("N", tag=tag, limits=(-1, 5), decimals=1))

    assert "Pass a number from 0.0 to 6553.5, or change the tag." in problem


def test_an_object_without_limits_can_change_its_decimals_later() -> None:
    obj = built(lambda: numeric_entry("N", tag=WORD))

    assert refused(replace(obj, fractional_digits=2), WORD) == []


@pytest.mark.parametrize("other", [WORD, Tag("N", T.UNSIGNED_INT_32)])
def test_the_type_of_a_tag_must_be_that_of_the_call(other: Tag) -> None:
    unsigned = Tag("N", T.UNSIGNED_INT_16)
    obj = built(lambda: numeric_display("N", tag=unsigned))

    assert refused(obj, unsigned) == []
    (problem,) = refused(obj, other)
    assert f": tag is 'N', a tag of the type {other.data_type}. The call that added" in problem
    assert "got a tag of the type Unsigned_int_16. The digits, the size" in problem
    assert problem.endswith("Use the same type in both places.")


@pytest.mark.parametrize("add", LIMITED)
def test_a_limit_that_the_tag_cannot_hold_is_an_error_with_both_numbers(add: Any) -> None:
    (problem,) = problems(lambda: add("N", tag=WORD, limits=(0, 5000), decimals=1))

    assert "range.maximum is 5000, and decimals is 1. That is 50000 in the tag 'N'." in problem
    assert "Signed_int_16, which holds -32768 to 32767." in problem
    assert "Pass a number from -3276.8 to 3276.7, lower decimals, or change the tag." in problem
    assert problem.endswith("In pycmore.screens, that is limits=.")

    # Without the data type, `write_ea9` says the same.
    obj = built(lambda: add("N", tag="N", limits=(0, 5000), decimals=1))
    (late,) = refused(obj, WORD)
    assert late.partition("range.maximum")[2] == problem.partition("range.maximum")[2]


@pytest.mark.parametrize("add", LIMITED)
def test_the_advice_about_a_limit_works(add: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    obj = built(lambda: add("N", tag="N", limits=(0, 3276.7), decimals=1, width=700))
    assert in_file(obj, WORD, monkeypatch)[HIGH] == 32767


# A finished object that somebody changes


def _changes(add: Any) -> list[tuple[dict[str, Any], dict[str, Any], str]]:
    """Return arguments of a call, a change of its object, and the path that the error names."""
    point = "fractional_digits" if add is numeric_entry else "display.fractional_digits"
    limits = {"limits": (0, 100)}
    found = [
        (limits | {"decimals": 1}, {point: 2}, point),
        (limits | {"decimals": 1}, {point: 0}, point),
        (limits | {"decimals": 1}, {"range.maximum": 50}, "range.maximum"),
        (limits | {"decimals": 1}, {"range.maximum": 500}, "range.maximum"),
        (limits | {"decimals": 1}, {"scaling.enabled": True}, "scaling.enabled"),
        (limits, {point: 1}, point),
        (limits, {"range.maximum": 50}, "range.maximum"),
    ]
    if add is numeric_entry:
        range_of_file = {"range.enabled": True, "range.minimum": 0, "range.maximum": 1000}
        found.append(({"decimals": 1}, range_of_file, "range.maximum"))
    if add is gauge:
        zones = {"zones": {"danger": (80, 100)}}
        found.append((limits | {"decimals": 1} | zones, {"high.value": 90}, "high.value"))
    if add is bar:
        start = {"settings": {"bipolar.enabled": True, "bipolar.value": 50}}
        found.append((limits | {"decimals": 1} | start, {"bipolar.value": 60}, "bipolar.value"))
    return found


@pytest.mark.parametrize("tag", [WORD, FLOAT, "N"])
@pytest.mark.parametrize("add", LIMITED)
def test_a_change_of_the_numbers_of_a_finished_object_is_an_error(add: Any, tag: Any) -> None:
    for options, change, path in _changes(add):
        # The start of a bar is an error for a Floating_PT_32 tag.
        if "bipolar.value" in change and tag == FLOAT:
            continue
        obj = built(lambda: add("N", tag=tag, **options))  # noqa: B023
        written = FLOAT if tag == FLOAT else WORD
        assert refused(obj, written) == []
        (problem,) = refused(with_fields(obj, change), written)
        assert f": {path} changed after the call that added the object" in problem
        assert problem.endswith("Change the call instead, such as limits=(0, 50), decimals=2.")


@pytest.mark.parametrize("tag", [WORD, "N"])
@pytest.mark.parametrize("add", LIMITED)
def test_other_changes_of_a_finished_object_keep_its_numbers(
    add: Any, tag: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    obj = built(lambda: add("N", tag=tag, limits=(0, 100), decimals=1))
    moved = replace(obj, name="Other", rect=replace(obj.rect, x=40), frame="simple")

    assert in_file(moved, WORD, monkeypatch)[HIGH] == 1000


def test_no_decimals_and_0_decimals_are_the_same(monkeypatch: pytest.MonkeyPatch) -> None:
    obj = built(lambda: numeric_entry("N", tag=WORD, limits=(0, 100)))

    assert in_file(replace(obj, fractional_digits=0), WORD, monkeypatch)[HIGH] == 100


def test_every_type_with_a_point_moves_each_of_its_numbers() -> None:
    # These do not move. The conditions compare the number of another tag, and the angles are degrees.
    other = ("scaling.", "visibility.value", "focus.value", "start_angle", "sweep")
    for cls in CLASSES.values():
        points = [prop.path for prop in cls.SETTINGS if prop.path.endswith("fractional_digits")]
        if not points:
            continue
        assert issubclass(cls, Pointed) and points == [cls.POINT], cls
        numbers = {prop.path for prop in cls.SETTINGS if isinstance(prop.rule, Number)}
        assert {path for path in numbers if not path.startswith(other)} == set(cls.IN_TAG), cls
        # `in_file` finds the type of the tag under this name.
        assert "tag" in {prop.path for prop in cls.SETTINGS}, cls


def test_every_function_with_decimals_converts_its_numbers() -> None:
    found = {name: kind.cls for name, kind in KINDS.items() if "decimals" in kind.arguments}
    assert {"numeric_entry", "gauge"} < found.keys()
    # C-more puts no point into the numbers of a trend. So `decimals=` is an error there for a tag that holds
    # whole numbers, and `tests/test_ea9_trends.py` tests that.
    assert [name for name, cls in found.items() if not issubclass(cls, Pointed)] == ["trend"]


def test_a_zone_with_too_many_decimals_is_an_error() -> None:
    zones = {"danger": (80.25, 100)}
    (problem,) = problems(
        lambda: gauge("G", tag=WORD, limits=(0, 100), decimals=1, zones=zones, width=400)
    )

    assert "high.value is 80.25, and decimals is 1." in problem and "zones=." in problem


def test_a_dataclass_keeps_the_numbers_of_the_file(monkeypatch: pytest.MonkeyPatch) -> None:
    box = built(lambda: numeric_entry("N", tag=WORD)).rect
    obj = NumericEntry("N", box, tag="N", fractional_digits=1, range=Range(True, 0, 1000))

    assert in_file(obj, WORD, monkeypatch)[HIGH] == 1000


@pytest.mark.parametrize("add", SCALES)
@pytest.mark.parametrize("tag", [WORD, FLOAT, "N"])
def test_the_preview_has_the_same_scale_for_every_type(add: Any, tag: Any) -> None:
    obj = built(lambda: add("P", tag=tag, limits=(0, 100), decimals=1))
    picture = to_svg(objects.Screen(1, "One", (obj,)), PANEL_7IN)
    numbers = re.findall(r">(-?[\d.]+)</text>", picture)

    assert {"0.0", "20.0", "100.0"} <= set(numbers)
    # The number in the middle of the range is in the digits.
    assert re.search(r">\s*50\.0</text>", picture)
    assert "Floating_PT_32" not in picture


def test_an_error_about_a_scale_has_the_numbers_of_the_call() -> None:
    (digits,) = problems(lambda: bar("B", tag=WORD, limits=(0, 100), decimals=1, digits=3))
    assert "digits is 3. The numbers from 0.0 to 100.0 need 4 digits." in digits

    settings = {"divisions.major": 3}
    (major,) = problems(
        lambda: bar("B", tag=WORD, limits=(0, 100), decimals=1, settings=settings, width=600)
    )
    assert "With 3 large divisions from 0.0 to 100.0, the numbers next to them need more" in major


@pytest.mark.parametrize("add", SCALES)
def test_the_advice_about_a_scale_without_digits_leads_to_no_other_error(add: Any) -> None:
    def fill(limits: Any, **settings: Any) -> Any:
        shown = {"display.shown": False, **settings}
        return lambda: add("N", tag=WORD, limits=limits, decimals=1, settings=shown, width=700)

    # Without decimals, 0.5 is not a number of the tag.
    (problem,) = problems(fill((0.5, 99.5)))
    assert "Leave out decimals" not in problem
    assert "Set divisions.tick_numbers to False, or show the digits." in problem
    assert refused(built(fill((0.5, 99.5), **{"divisions.tick_numbers": False})), WORD) == []

    # With 8 divisions, 0 to 1000 has whole numbers next to them, and 0 to 100 does not.
    (problem,) = problems(fill((0, 100)))
    assert "Leave out decimals, set divisions.tick_numbers to False, or show" in problem
    (problem,) = problems(fill((0, 100), **{"divisions.major": 8}))
    assert "Leave out decimals" not in problem


SCALING = {
    "scaling.enabled": True,
    "scaling.plc1": 0,
    "scaling.plc2": 4000,
    "scaling.display1": 0,
    "scaling.display2": 100,
}


def report_of(add: Any, tag: Any, size: Any = PANEL_7IN, **options: Any) -> tuple[str, ...]:
    def fill() -> None:
        with Panel(size), Screen(1, "Test", title_bar=False):
            add("N", tag=tag, **options)

    found = report(fill)
    assert found.errors == ()
    return tuple(text for text in found.warnings if "decimals" in text)


def warned(add: Any, tag: Any, size: Any = PANEL_7IN, **options: Any) -> tuple[str, ...]:
    return report_of(add, tag, size, decimals=1, **options)


def test_a_call_that_pycmore_can_convert_has_no_warning() -> None:
    for tag in (WORD, FLOAT, "N"):
        for add in LIMITED:
            assert warned(add, tag, limits=(0, 100)) == ()
        assert warned(numeric_display, tag) == ()


HIDDEN = {"display.shown": False, "divisions.tick_numbers": False}
POINT = Tag("Point", T.UNSIGNED_INT_16)
SHOWN = Tag("Shown", T.FLOATING_PT_32)
BY_TAG = {"use_decimal_point_tag": True, "decimal_point_tag": POINT}
BY_DISPLAY = {"use_display_tag": True, "display_tag": SHOWN}


@pytest.mark.parametrize("known", [WORD, FLOAT, "N"])
@pytest.mark.parametrize("tag", [WORD, FLOAT])
@pytest.mark.parametrize(
    ("add", "options", "size", "says", "high"),
    [
        *((add, {"settings": SCALING | HIDDEN}, PANEL_7IN, "has scaling", 100) for add in SCALES),
        (numeric_entry, {"settings": SCALING}, PANEL_7IN, "has scaling", 100),
        (numeric_entry, {"settings": BY_TAG}, PANEL_7IN, "another tag sets the point", 100),
        (numeric_entry, {"settings": BY_DISPLAY}, PANEL_7IN, "for tag, not for display_tag", 1000),
        (numeric_display, {"settings": SCALING, "limits": None}, PANEL_7IN, "has scaling", None),
    ],
)
def test_a_number_that_no_one_has_tested_gets_one_message(
    add: Any, options: Any, size: Any, says: str, high: Any, tag: Tag, known: Any
) -> None:
    options = {"limits": (0, 100), "decimals": 1, "width": 300} | options
    if options["limits"] is None:
        del options["limits"]
    with warnings.catch_warnings(record=True) as in_call:
        warnings.simplefilter("always")
        obj = built(lambda: add("N", tag=known, **options), size)
    found = refused(obj, tag, POINT, SHOWN)
    if known != "N" and known != tag:
        (problem,) = found
        assert f"tag is 'N', a tag of the type {tag.data_type}." in problem
        assert f"got a tag of the type {known.data_type}." in problem
        return
    assert found == []
    contents = ProjectContents({"N": tag, "Point": POINT, "Shown": SHOWN}, {1})
    written = objects.Screen(1, "One", (obj,))
    page = project._fitted(written, contents)  # noqa: SLF001
    in_write = [each.text for each in project._object_warnings(written, contents)]  # noqa: SLF001

    texts = [[text for text in said if says in text] for said in (whole_texts(in_call), in_write)]
    # The call does not know the type of "N", and the write finds that only one of the two tags is a float.
    mixed = options["settings"] == BY_DISPLAY and known == "N" and tag == WORD
    assert (len(texts[0]), len(texts[1])) == (known != FLOAT, mixed)
    if high is not None:
        (obj,) = page.objects
        assert isinstance(obj, StyledObject)
        assert get_field(obj, "range.maximum") == (high if tag == WORD else 100)


def test_a_display_tag_of_another_type_in_the_file_is_an_error() -> None:
    whole = Tag("Shown", T.SIGNED_INT_32)
    settings = {"use_display_tag": True, "display_tag": whole}
    obj = built(
        lambda: numeric_entry("N", tag=WORD, limits=(0, 100), decimals=1, settings=settings)
    )

    assert refused(obj, WORD, whole) == []
    (problem,) = refused(obj, WORD, SHOWN)
    assert "display_tag is 'Shown', a tag of the type Floating_PT_32." in problem
    assert "got a tag of the type Signed_int_32." in problem


def test_write_ea9_warns_if_the_call_could_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(project, "_add_tags", lambda section, *_, **__: section)
    obj = built(lambda: numeric_display("N", tag=WORD, decimals=1))
    changed = with_fields(obj, SCALING)

    with warns("Screen 1 'One', NumericDisplay .* has scaling") as said:
        write_ea9(tmp_path / "a.eap9", (objects.Screen(1, "One", (changed,)),), [WORD])
    assert [each.filename for each in said] == [f"write_ea9() at {near(__file__)}"]


def test_numbers_with_scaling_stay_as_they_are_with_a_warning(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for tag in (WORD, "N"):
        (warning,) = warned(numeric_entry, tag, limits=(0, 100), settings=SCALING)
        assert "scaling.display2 and limits without the point, such as 1000 for 100.0." in warning
        (warning,) = warned(numeric_display, tag, settings=SCALING)
        assert "scaling.display2 without the point, such as 1000 for 100.0." in warning
    assert warned(numeric_entry, FLOAT, limits=(0, 100), settings=SCALING) == ()

    obj = built(lambda: numeric_entry("N", tag=WORD, limits=(0, 100), decimals=1, settings=SCALING))
    found = in_file(obj, WORD, monkeypatch)
    assert (found[HIGH], found[0x5389]) == (100, 100)


def test_a_tag_that_sets_the_point_leaves_the_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    point = Tag("Point", T.UNSIGNED_INT_16)
    settings = {"use_decimal_point_tag": True, "decimal_point_tag": point}
    calls: list[dict[str, Any]] = [{}, {"decimals": 1}]
    for places in calls:
        (warning,) = report_of(numeric_entry, WORD, limits=(0, 100), settings=settings, **places)
        assert "another tag sets the point. C-more then ignores decimals." in warning
        assert report_of(numeric_entry, FLOAT, limits=(0, 100), settings=settings, **places) == ()

        def fill() -> None:
            numeric_entry("N", tag=WORD, limits=(0, 100), settings=settings, **places)  # noqa: B023

        obj = built(fill)
        assert (obj.range.minimum, obj.range.maximum) == (0, 100)
        assert refused(obj, WORD, point) == []


def test_a_display_tag_of_another_type_has_a_warning() -> None:
    def said(tag: Any, other: Any, **options: Any) -> tuple[str, ...]:
        settings = {"use_display_tag": True, "display_tag": other}
        return report_of(numeric_entry, tag, limits=(0, 100), settings=settings, **options)

    whole, floating = Tag("Shown", T.SIGNED_INT_32), Tag("Shown", T.FLOATING_PT_32)
    for tag, other in ((WORD, floating), (FLOAT, whole), (WORD, "Shown"), ("N", floating)):
        (warning,) = said(tag, other, decimals=1)
        assert "pycmore writes the limits for tag, not for display_tag." in warning
        assert said(tag, other) == ()
    assert said(WORD, whole, decimals=1) == said(FLOAT, floating, decimals=1) == ()


def test_the_digits_of_the_limits_are_those_of_the_tag_and_not_of_its_display_tag() -> None:
    tag, other = Tag("N", T.SIGNED_INT_32), Tag("Shown", T.FLOATING_PT_32)
    settings = {"use_display_tag": True, "display_tag": other}

    def fill() -> None:
        numeric_entry("N", tag=tag, limits=(0, 10000), decimals=2, settings=settings)

    # 10000.00 has 7 digits, the most of a Floating_PT_32 tag.
    assert refused(built(fill), tag, other) == []


def test_a_wrong_order_of_the_limits_has_the_numbers_of_the_call() -> None:
    settings = {"range.enabled": True, "range.minimum": 100, "range.maximum": 5}
    (problem,) = problems(lambda: numeric_entry("N", tag=WORD, decimals=1, settings=settings))

    assert "range.minimum is 100.0. It must be less than range.maximum, 5.0." in problem


def test_the_error_about_the_start_of_a_bar_names_the_start(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fill(start: float, **options: Any) -> None:
        settings = {"bipolar.enabled": True, "bipolar.value": start}
        bar("B", tag="N", limits=(0, 100), settings=settings, **options)

    (problem,) = problems(lambda: fill(50.55, decimals=1))
    assert "bipolar.value is 50.55, and decimals is 1. Raise decimals, or round" in problem
    assert in_file(built(lambda: fill(50.55, decimals=2)), WORD, monkeypatch)[0x535A] == 5055
    (problem,) = problems(lambda: fill(50.5))
    assert "bipolar.value is 50.5. Pass a whole number." in problem
    assert in_file(built(lambda: fill(50)), WORD, monkeypatch)[0x535A] == 50


def test_a_fraction_in_a_dataclass_on_a_tag_with_whole_numbers_is_an_error() -> None:
    box = built(lambda: numeric_entry("N", tag=WORD)).rect
    obj = NumericEntry("N", box, tag="N", fractional_digits=1, range=Range(True, 0, 99.5))
    (problem,) = refused(obj, WORD)

    assert "range.maximum is 99.5." in problem and "which holds whole numbers" in problem


def test_a_display_tag_on_a_micro_gets_one_warning() -> None:
    for tag in (WORD, "N"):
        for other in (Tag("Shown", T.SIGNED_INT_32), SHOWN):
            settings = {"use_display_tag": True, "display_tag": other}
            (warning,) = warned(
                numeric_entry, tag, PANEL_EA3_4IN, limits=(0, 100), settings=settings
            )
            if tag == WORD and other == SHOWN:
                assert "The keypad also shows the limits wrong" in warning
            elif tag == "N":
                assert "If only one of its two tags holds whole numbers" in warning
            else:
                assert "which numbers a C-more Micro compares" in warning
                assert "pycmore writes 1000 for 100.0" in warning
    settings = {"use_display_tag": True, "display_tag": Tag("Shown", T.SIGNED_INT_32)}
    assert warned(numeric_entry, WORD, limits=(0, 100), settings=settings) == ()


def test_a_micro_gets_the_same_limits_without_a_warning() -> None:
    # The simulator of an EA3-T4CL compares the number in the tag too (tests/test_simulator_micro_live.py).
    for tag, high in ((WORD, 1000), (FLOAT, 100)):
        assert warned(numeric_entry, tag, PANEL_EA3_4IN, limits=(0, 100)) == ()
        obj = built(
            lambda tag=tag: numeric_entry("N", tag=tag, limits=(0, 100), decimals=1, width=300),
            PANEL_EA3_4IN,
        )
        page = project._fitted(  # noqa: SLF001
            objects.Screen(1, "One", (obj,)), ProjectContents({"N": tag}, {1}, True)
        )
        (fitted,) = page.objects
        assert isinstance(fitted, StyledObject)
        assert get_field(fitted, "range.maximum") == high


def test_the_type_can_come_from_another_argument() -> None:
    options: dict[str, Any] = {"limits": (0, 5000), "decimals": 1, "visible": when(WORD, ">", 3)}

    (problem,) = problems(lambda: bar("B", tag="N", **options))
    assert "That is 50000 in the tag 'N'." in problem
