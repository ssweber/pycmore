"""The numbers of a C-more Micro project that pycmore 0.4.0 wrote with scaling or with a display tag.

C-more Micro uses neither, so `read_micro` leaves both out. 0.4.0 accepted digits and limits with them that it refused
without them. Such an object must still be written and moved, and the operator must see and enter the same numbers.
"""

from __future__ import annotations

import itertools
import sys
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import micro
from pycmore.ea9._checks import WHOLE_NUMBERS
from pycmore.ea9._object import ProjectContents, get_field, held
from pycmore.ea9._rect import Rect
from pycmore.ea9._script import write_script
from pycmore.ea9.kinds.numbers import TYPE_DIGITS
from pycmore.ea9.micro import ScreenProject, read_micro, write_micro
from pycmore.ea9.move import move_screens
from pycmore.ea9.objects import NumericDisplay, NumericEntry, Range, Scaling
from pycmore.screens import PANEL_7IN, PANEL_EA9_7IN, write_ea9
from pycmore.tags import Tag, TagDataType

from .micro_candidates import micro_screen

T = TagDataType
windows = pytest.mark.skipif(sys.platform != "win32", reason="Writing tags needs Jet.")
TYPES = tuple(TYPE_DIGITS)
TAGS = {tag.tag_name: tag for t in TYPES for tag in (Tag(t.name, t), Tag(f"SHOWN {t.name}", t))}
OLD = ProjectContents(TAGS, {1})
SCALES = (None, 100.0, 99999999.0, 99999999999.0)
LIMITS = (
    None,
    (0.0, 100.0),
    (0.5, 950.5),
    (-7.25, 12.75),
    (-100000.0, 100000.0),
    (0.0, 50000000000.0),
    # At most one whole number, or none that the tag can hold.
    (0.5, 1.5),
    (0.2, 0.8),
    (40000.0, 70000.0),
    (-9.5, -1.5),
)
DIGITS = ((None, None), (None, 1), (None, 3), (None, 6), (4, 1), (7, 0), (7, 6), (11, 0), (11, 3))


def _objects() -> Iterator[NumericEntry | NumericDisplay]:
    """Yield each number that 0.4.0 accepted. `problems` still has its checks for an object that is new."""
    numbers = itertools.count()
    for t, top, (total, places) in itertools.product(TYPES, SCALES, DIGITS):
        common: dict[str, Any] = {"tag": t.name, "total_digits": total, "fractional_digits": places}
        if top is not None:
            common["scaling"] = Scaling(True, 0.0, 4000.0, 0.0, top)
        found: list[NumericEntry | NumericDisplay] = [
            NumericDisplay("N", Rect(0, 0, 200, 60), **common)
        ]
        for limits, shown in itertools.product(LIMITS, (None, *TYPES)):
            if shown not in (None, T.SIGNED_INT_16, T.BCD_INT_32, T.FLOATING_PT_32):
                continue
            more: dict[str, Any] = {}
            if limits is not None:
                more["range"] = Range(True, *limits)
            if shown is not None:
                more |= {"use_display_tag": True, "display_tag": f"SHOWN {shown.name}"}
            found.append(NumericEntry("N", Rect(0, 0, 200, 60), **common, **more))
        for obj in found:
            if not [*obj.problems(OLD)]:
                yield replace(obj, name=f"N{next(numbers)}")


@pytest.fixture(scope="module")
def old(tmp_path_factory: pytest.TempPathFactory) -> tuple[dict[str, Any], ScreenProject]:
    """Return the objects by name, and what `read_micro` returns for a project with them."""
    path = tmp_path_factory.mktemp("old") / "old.mgp"
    objects = {str(obj.name): obj for obj in _objects()}
    values = tuple(objects.values())
    screens = [
        micro_screen(number, f"Screen {number}", values[start : start + 50])
        for number, start in enumerate(range(0, len(values), 50), 1)
    ]
    with pytest.MonkeyPatch.context() as patch:
        # 0.4.0 refused none of these settings.
        patch.setattr(micro, "refusals", lambda *_, **__: iter(()))
        write_micro(path, screens, TAGS.values())
    return objects, read_micro(path)


def _numbers(project: ScreenProject) -> dict[str, Any]:
    return {
        str(obj.name): obj
        for screen in project.screens
        for obj in screen.objects
        if isinstance(obj, NumericEntry | NumericDisplay)
    }


def _entered(limits: Range, tag: Tag) -> tuple[int, int] | None:
    """Return the lowest and the highest whole number of *tag* that an entry with *limits* takes, or None."""
    low, high = WHOLE_NUMBERS[T(tag.data_type)]
    assert limits.minimum is not None and limits.maximum is not None
    # As the simulator of an EA3-T4CL did with the limits of these tests.
    found = max(low, -int(-limits.minimum // 1)), min(high, int(limits.maximum // 1))
    return found if found[0] <= found[1] else None


@windows
def test_an_old_number_shows_and_takes_the_same_numbers(old: Any) -> None:
    objects, project = old
    assert [loss for loss in project.losses if not loss.note] == []
    found = _numbers(project)
    assert found.keys() == objects.keys() and len(found) > 1000
    changed = {(loss.name, loss.setting): loss.value for loss in project.losses}
    for name, was in objects.items():
        now = found[name]
        assert not now.scaling.enabled and now.tag == was.tag
        assert now.total_digits == (was.total_digits or was.fitted(OLD).total_digits)
        assert (now.fractional_digits or 0) == (was.fractional_digits or 0)
        if isinstance(was, NumericDisplay) or not was.range.enabled:
            continue
        assert now.range.enabled
        if TAGS[now.tag].data_type != T.FLOATING_PT_32:
            assert _entered(now.range, TAGS[now.tag]) == _entered(was.range, TAGS[now.tag])
        for path in ("range.minimum", "range.maximum"):
            if get_field(now, path) != get_field(was, path):
                assert changed.get((name, path)) == get_field(was, path)


@windows
def test_an_old_number_is_never_refused(
    old: Any, tmp_path: Path, recwarn: pytest.WarningsRecorder
) -> None:
    objects, project = old
    write_micro(tmp_path / "again.mgp", project.screens, project.tags)
    assert _numbers(read_micro(tmp_path / "again.mgp")).keys() == objects.keys()
    for panel in (PANEL_7IN, PANEL_EA9_7IN):
        # `move_screens` raises `MoveError` for each object that would be lost.
        moved = move_screens(project, panel)
        now = _numbers(moved)
        assert now.keys() == objects.keys()
        for name, obj in _numbers(project).items():
            for path in ("total_digits", "fractional_digits", "range"):
                assert (held(now[name], path) or 0) == (held(obj, path) or 0)
        write_ea9(tmp_path / "moved.eap9", moved.screens, moved.tags)


@windows
def test_an_old_entry_that_takes_hardly_any_number_gets_one_warning(old: Any) -> None:
    _, project = old
    contents = ProjectContents(project.tags, {1}, micro=True)
    narrow = 0
    for obj in _numbers(project).values():
        said = [text for text in obj.number_warnings(contents) if "Check its limits" in text]
        limits = getattr(obj, "range", Range())
        tag = project.tags[obj.tag]
        whole = tag.data_type != T.FLOATING_PT_32
        ends = _entered(limits, tag) if limits.enabled and whole else (0, 1)
        wanted = ends is None or ends[0] == ends[1]
        assert len(said) == wanted, obj
        if wanted and limits.minimum == 40000:
            assert "has the limits 40000 and 70000, so an operator can enter at most one" in said[0]
        narrow += wanted
    assert narrow > 10


@windows
def test_the_advice_about_an_old_float_names_no_argument(old: Any) -> None:
    _, project = old
    contents = ProjectContents(project.tags, {1}, micro=True)
    shows = {}
    for obj in _numbers(project).values():
        for flaw in obj.number_warnings(contents):
            if "first digits" in str(flaw):
                text = " ".join((str(flaw), *flaw.advice))
                assert "=" not in text and "lower fractional_digits for the object" in text
                shows[obj.total_digits, obj.fractional_digits] = str(flaw.short)
    # The simulator of an EA3-T4CL showed 1234567.000 with 11 digits, and 4567.000 with 7.
    assert "-9999.999 to 9999.999" in shows[7, 3]
    assert "-99999999.999 to 99999999.999" in shows[11, 3]


def test_an_entry_whose_minimum_is_above_its_maximum_is_refused_also_if_it_is_old() -> None:
    contents = ProjectContents(TAGS, {1}, micro=True)
    entry = NumericEntry("N", Rect(0, 0, 200, 60), tag=T.SIGNED_INT_16.name, project=OLD)
    wrong = replace(entry, range=Range(True, 9, 3))
    assert any("It must be less than range.maximum" in text for text in wrong.problems(contents))
    assert not [text for text in wrong.number_warnings(contents) if "Check its limits" in text]


@windows
@pytest.mark.parametrize(
    ("digits", "places", "sees"),
    [
        # The simulator of an EA3-T4CL showed these two numbers with 7 and with 11 digits.
        (11, 3, "the operator sees 4567.000 instead of 1234567.000"),
        (8, 2, "the operator sees 23456.00 instead of 123456.00"),
        (11, 0, None),
        (7, 3, None),
    ],
)
def test_a_script_says_what_the_operator_sees_with_fewer_digits(
    digits: int, places: int, sees: str | None, tmp_path: Path
) -> None:
    obj = NumericDisplay(
        "N",
        Rect(0, 0, 200, 60),
        tag=T.FLOATING_PT_32.name,
        total_digits=digits,
        fractional_digits=places,
        scaling=Scaling(True, 0.0, 4000.0, 0.0, 10.0 ** (digits - places) - 1),
    )
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(micro, "refusals", lambda *_, **__: iter(()))
        write_micro(tmp_path / "old.mgp", [micro_screen(1, "Main", (obj,))], TAGS.values())
    write_script(tmp_path / "old.py", read_micro(tmp_path / "old.mgp"))
    lines = (tmp_path / "old.py").read_text(encoding="utf-8").splitlines()
    said = " ".join(line.strip().removeprefix("# ") for line in lines)
    assert ("the operator sees" in said) == (sees is not None)
    assert sees is None or sees in said


@windows
def test_a_script_of_old_numbers_is_python(old: Any, tmp_path: Path) -> None:
    _, project = old
    # A script with all screens takes two minutes.
    some = replace(project, path=Path("old.mgp"), screens=project.screens[::10])
    write_script(tmp_path / "old.py", some)
    compile((tmp_path / "old.py").read_text(encoding="utf-8"), "old.py", "exec")
