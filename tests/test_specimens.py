"""Test what is on the specimen sheets of `devtools/specimens.py`. No test needs C-more.

`tests/test_specimens_live.py` takes the pictures in C-more's simulators.
"""

from __future__ import annotations

import sys
from collections import Counter
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "devtools"))

import specimen_page
import specimens
from specimens import LEFT_OUT, PROGRAMS, Sheet, Variant

from pycmore.ea9._calls import KINDS
from pycmore.ea9._schema import offered
from pycmore.ea9.svg import _NO_LOOK

from . import value_matrix as vm

SHEETS = pytest.mark.parametrize(
    "sheet", [specimens.sheet(name) for name in specimens.SHEETS], ids=lambda s: s.function
)
NO_PICTURE = b"no picture"


def settings_of(variant: Variant) -> dict[str, Any]:
    return dict(variant.options.get("settings", {}))


def words_on(sheet: Sheet) -> Iterator[tuple[Any, Any]]:
    """Yield the enum of each setting or argument on *sheet* that has words, and each word that is there."""
    accepted = specimens.gen_reference.accepted(sheet.function)
    for variant in sheet.variants():
        for name, value in {**variant.options, **settings_of(variant)}.items():
            if name in accepted and (enum := getattr(accepted[name].rule, "enum", None)):
                yield enum, value


@SHEETS
def test_each_setting_and_each_argument_is_on_the_sheet_or_has_a_reason(sheet: Sheet) -> None:
    variants = list(sheet.variants())
    shown = {name for v in variants for name in (*v.options, *settings_of(v))}
    # Each variant has a size and a text.
    shown |= {"width", "height", "text"} - set(LEFT_OUT)
    accepted = specimens.gen_reference.accepted(sheet.function)
    names = {*accepted, *specimens.arguments(sheet.function)}
    assert names - shown - set(LEFT_OUT) == set()


@SHEETS
def test_each_word_of_a_setting_is_on_the_sheet(sheet: Sheet) -> None:
    accepted = specimens.gen_reference.accepted(sheet.function)
    rules = [setting.rule for name, setting in accepted.items() if name not in LEFT_OUT]
    enums: set[Any] = {rule.enum for rule in rules if hasattr(rule, "enum")}
    wanted = {(enum, word) for enum in enums for word in offered(enum)}
    assert wanted - set(words_on(sheet)) == set()


@SHEETS
def test_a_setting_is_left_out_only_if_it_changes_no_picture(sheet: Sheet) -> None:
    accepted = specimens.gen_reference.accepted(sheet.function)
    same = _NO_LOOK.union(*(cls.NO_LOOK for cls in KINDS[sheet.function].classes))
    wrong = [
        prop.path
        for name in accepted.keys() & LEFT_OUT.keys()
        for prop in accepted[name].props
        if prop.path not in same and prop.path != "visibility.enabled"
    ]
    assert wrong == []


@SHEETS
def test_the_keys_are_good_names(sheet: Sheet) -> None:
    keys = Counter(variant.key for variant in sheet.variants())
    assert [key for key, count in keys.items() if count > 1] == []
    assert {v.plain for v in sheet.variants()} - {None} <= keys.keys()
    assert sheet.differs.keys() <= keys.keys()
    assert sheet.everywhere.keys() <= PROGRAMS.keys()


@SHEETS
def test_the_note_of_a_row_is_about_one_of_its_variants(sheet: Sheet) -> None:
    for row in (row for rows in sheet.groups.values() for row in rows if row.note):
        about = {text for v in row.variants for text in sheet.differs.get(v.key, {}).values()}
        assert row.note in about, row.title


@SHEETS
def test_pycmore_can_build_each_variant_for_a_program(sheet: Sheet) -> None:
    found = {v.key for program in PROGRAMS for v in specimens.available(sheet, program)}
    assert {variant.key for variant in sheet.variants()} - found == set()


@SHEETS
@pytest.mark.parametrize("program", PROGRAMS)
def test_a_note_is_about_a_program_that_has_the_variant(sheet: Sheet, program: str) -> None:
    has = {variant.key for variant in specimens.available(sheet, program)}
    assert {key for key, notes in sheet.differs.items() if program in notes} <= has


@SHEETS
@pytest.mark.parametrize("program", PROGRAMS)
def test_each_setting_changes_the_preview_or_gets_a_mark(sheet: Sheet, program: str) -> None:
    same = []
    for variant in specimens.available(sheet, program):
        if variant.plain is None or specimens.is_standard(sheet, variant):
            continue
        if specimens.build(sheet.function, variant, program).instead:
            continue
        picture = specimens.preview(sheet.function, variant, program)
        plain = specimens.preview(sheet.function, sheet.variant(variant.plain), program)
        if specimens.drawn(picture) == specimens.drawn(plain):
            same.append(variant.key)
    assert same == []


def test_the_programs_are_those_of_the_simulators() -> None:
    assert {version: program.panel for version, program in PROGRAMS.items()} == vm.PANELS


# ---------------------------------------------------------------- the pictures of a run


def _pictures(sheet: Sheet, program: str) -> dict[str, list[bytes]]:
    """Return another picture for each variant. One that blinks has two."""
    return {
        variant.key: [variant.key.encode(), *[b"dark"] * variant.blinks]
        for variant in specimens.available(sheet, program)
    }


def test_a_setting_without_an_effect_in_a_simulator_is_a_problem() -> None:
    sheet = specimens.sheet("button")
    pictures = _pictures(sheet, "9.03")
    assert list(specimens.problems(sheet, "9.03", pictures)) == []
    pictures |= {"role-stop": pictures["plain"], "off-back-blink": [NO_PICTURE]}
    # The theme has this frame too, so it must look the same.
    pictures["frame-simple"] = pictures["plain"]
    del pictures["wide"]
    assert list(specimens.problems(sheet, "9.03", pictures)) == [
        "wide has no picture.",
        "role-stop looks the same as plain.",
        "off-back-blink does not blink.",
    ]


def test_a_known_difference_is_no_problem() -> None:
    sheet = specimens.sheet("button")
    pictures = _pictures(sheet, "4.51")
    pictures["off-text-blink"] = pictures["plain"]
    assert list(specimens.problems(sheet, "4.51", pictures)) == []
    assert list(specimens.problems(replace(sheet, differs={}), "4.51", pictures)) == [
        "off-text-blink does not blink.",
        "off-text-blink looks the same as plain.",
    ]


# ---------------------------------------------------------------- the page


def test_the_page_for_the_docs_has_only_previews_and_says_what_a_program_lacks() -> None:
    page = specimen_page.page(specimens.sheet("button"))
    assert "data:image/png" not in page
    assert "no picture yet" not in page
    figure = page.partition('<figure id="font-courier-new-16"')[2].partition("</figure>")[0]
    assert "<b>Micro:</b> It does not have this." in figure
    # The preview only marks these, so they have no picture there.
    assert 'id="off-back-blink"' not in page
    assert "<code>&quot;off.back_blink&quot;: True</code> (not on Micro)" in page
    assert "<code>&quot;3d2&quot;</code> (Micro: &quot;raised&quot; instead)" in page


def test_the_page_shows_a_picture_only_for_the_call_that_it_was_taken_of(tmp_path: Path) -> None:
    import specimen_pictures

    sheet = specimens.sheet("button")
    plain = sheet.variant("plain")
    specimen_pictures.save(sheet, "9.03", {"plain": [NO_PICTURE]}, tmp_path / "9.03")
    pictures = specimen_page.Pictures(sheet, tmp_path)
    assert pictures.of(plain, "9.03") == [NO_PICTURE]
    assert pictures.of(plain, "6.80") == []
    assert pictures.of(replace(plain, text="Stop"), "9.03") == []


def test_both_pictures_of_a_blinking_object_are_on_the_page(tmp_path: Path) -> None:
    import specimen_pictures

    sheet = specimens.sheet("button")
    taken = {"off-text-blink": [b"light", b"dark"]}
    specimen_pictures.save(sheet, "9.03", taken, tmp_path / "9.03")
    found = specimen_page.Pictures(sheet, tmp_path).of(sheet.variant("off-text-blink"), "9.03")
    assert found == [b"light", b"dark"]


@pytest.mark.parametrize("program", PROGRAMS)
def test_no_object_touches_another_one_on_a_screen_of_the_run(program: str) -> None:
    import specimen_pictures

    size, seen = PROGRAMS[program].panel, []
    for page in specimen_pictures.pages(specimens.sheet("button"), program):
        taken: set[tuple[int, int]] = set()
        for variant, (left, top) in page.placed:
            edge = specimens.MARGIN
            assert top - edge >= specimen_pictures.TOP - 2 * edge
            assert left - edge >= 0 and left + variant.size[0] + edge <= size.width
            assert top + variant.size[1] + edge <= size.height
            points = {
                (x, y)
                for x in range(left - edge, left + variant.size[0] + edge)
                for y in range(top - edge, top + variant.size[1] + edge)
            }
            assert not points & taken, variant.key
            taken |= points
            seen.append(variant)
    assert len(seen) == len(specimens.available(specimens.sheet("button"), program))
