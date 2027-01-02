"""Test what is on the specimen sheets of `devtools/specimens.py`. No test needs C-more.

`tests/test_specimens_live.py` takes the pictures in C-more's simulators.
"""

from __future__ import annotations

import re
import sys
import warnings
from collections import Counter
from collections.abc import Callable, Generator, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "devtools"))

import cmore_simulator as cs
import specimen_page
import specimen_pictures
import specimens
from specimens import LEFT_OUT, PROGRAMS, Sheet, Variant

from pycmore import screens as sc
from pycmore.ea9 import _drawings
from pycmore.ea9._calls import KINDS
from pycmore.ea9._schema import offered
from pycmore.ea9.svg import _NO_LOOK

from . import value_matrix as vm
from .test_micro_drawings import bmp

SHEETS = pytest.mark.parametrize(
    "sheet", [specimens.sheet(name) for name in specimens.SHEETS], ids=lambda s: s.function
)
NO_PICTURE = b"no picture"


@pytest.fixture(scope="module")
def program_folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Write a folder like that of C-more Micro, with a plain picture for each state of each drawing."""
    folder = tmp_path_factory.mktemp("program")
    images = folder / "GraphicIndicatorLight" / "Image"
    images.mkdir(parents=True)
    lines = []
    for drawing in _drawings.Drawing:
        lines += [f"[{drawing.value}]", f"60 = {drawing.value}on.dat, {drawing.value}off.dat"]
        for state, green in (("on", 200), ("off", 100)):
            (images / f"{drawing.value}{state}.dat").write_bytes(
                bmp(60, 60, (drawing.value, green, 0))
            )
    (images.parent / "GraphicIndicatorLight.ini").write_text("\n".join(lines), encoding="cp1252")
    return folder


@pytest.fixture(autouse=True)
def installed(
    program_folder: Path, keep_drawings_of_the_computer_out: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Let pycmore find the drawings of `program_folder`, so that it can build each lamp on every computer."""
    monkeypatch.setattr(_drawings, "micro_folder", lambda script="": program_folder)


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
    accepted, arguments = (
        specimens.gen_reference.accepted(sheet.function),
        specimens.arguments(sheet.function),
    )
    # Each variant has a size and a text, which is the first argument.
    shown |= {"width", "height", arguments[0]}
    names = {*accepted, *arguments}
    assert names - shown - set(LEFT_OUT) - set(sheet.left_out) == set()


@SHEETS
def test_each_reason_is_about_a_setting_or_an_argument_of_the_object(sheet: Sheet) -> None:
    function = sheet.function
    names = {*specimens.gen_reference.accepted(function), *specimens.arguments(function)}
    assert set(sheet.left_out) - names == set()
    assert set(sheet.left_out) & set(LEFT_OUT) == set()


def test_a_reason_for_every_object_is_about_something_that_every_object_has() -> None:
    every = [
        {*specimens.gen_reference.accepted(name), *specimens.arguments(name)} for name in KINDS
    ]
    assert {name for name in LEFT_OUT if not all(name in names for names in every)} == set()


@SHEETS
def test_each_word_of_a_setting_is_on_the_sheet(sheet: Sheet) -> None:
    accepted = specimens.gen_reference.accepted(sheet.function)
    left_out = {*LEFT_OUT, *sheet.left_out}
    rules = [setting.rule for name, setting in accepted.items() if name not in left_out]
    enums: set[Any] = {rule.enum for rule in rules if hasattr(rule, "enum")}
    wanted = {(enum, word) for enum in enums for word in sheet.some.get(enum, offered(enum))}
    assert wanted - set(words_on(sheet)) == set()


@SHEETS
def test_a_setting_is_left_out_only_if_it_changes_no_picture(sheet: Sheet) -> None:
    accepted = specimens.gen_reference.accepted(sheet.function)
    same = _NO_LOOK.union(*(cls.NO_LOOK for cls in KINDS[sheet.function].classes))
    wrong = [
        prop.path
        for name in accepted.keys() & {*LEFT_OUT, *sheet.left_out}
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
    pictures = _pictures(sheet, "9.03") | {"off-text-blink": [b"plain"]}
    noted = replace(sheet, differs={"off-text-blink": {"9.03": specimens._STILL}})
    assert list(specimens.problems(noted, "9.03", pictures)) == []
    assert list(specimens.problems(replace(sheet, differs={}), "9.03", pictures)) == [
        "off-text-blink does not blink.",
        "off-text-blink looks the same as plain.",
    ]


def test_an_object_that_does_not_blink_against_its_note_is_a_problem() -> None:
    sheet = specimens.sheet("lamp")
    assert sheet.differs["off-back-blink"]["9.03"] == specimens._BLINKS
    pictures = _pictures(sheet, "9.03") | {"off-back-blink": [NO_PICTURE]}
    assert list(specimens.problems(sheet, "9.03", pictures)) == ["off-back-blink does not blink."]


def test_a_text_that_blinks_against_its_note_is_a_problem() -> None:
    sheet = replace(
        specimens.sheet("button"), differs={"off-text-blink": {"9.03": specimens._STILL}}
    )
    pictures = _pictures(sheet, "9.03")
    assert list(specimens.problems(sheet, "9.03", pictures)) == [
        "off-text-blink blinks, but its note says that it does not."
    ]


# ---------------------------------------------------------------- the presses of a run


class FakePanel:
    """A simulator that shows the numbers of the tags in the color of each pixel. It can lose one press.

    Like a real one, it has no marks for the tags `Number`, `Float` and `Places`, and the tags keep their numbers when
    another page opens.
    """

    def __init__(self, pages: Sequence[specimen_pictures.Page], lost: int | None) -> None:
        self.pages, self.page = {page.number: page for page in pages}, pages[0]
        self.lost, self.presses = lost, 0
        self.numbers: dict[str, float] = {tag.tag_name: 0 for tag in specimens.TAGS}
        self.numbers["State"] = 0

    def open(self, number: int) -> None:
        self.page = self.pages[number]

    def _counts(self) -> bool:
        self.presses += 1
        return self.presses != self.lost

    def press(self, text: str) -> None:
        if self._counts():
            n = int(text.removeprefix("S")) - 1
            self.numbers = {**self.page.states()[n], "State": self.page.first + n}

    @contextmanager
    def held(self, key: str) -> Generator[None]:
        before = self.numbers
        if self._counts():
            (finger,) = (v.finger for v, _ in self.page.placed if v.key == key)
            self.numbers = before | dict(finger or {})
        yield
        self.numbers = before

    def wait(self, what: str, true: Callable[[], bool]) -> None:
        if not true():
            raise cs.SimulatorError(what)

    def value(self, tag: str) -> float:
        assert tag in ("Bit", "Other", "State")
        return self.numbers[tag]

    def settle(self) -> FakePanel:
        return self

    picture = settle

    def row(self, _x: int, _y: int, width: int) -> bytes:
        shown = (number for tag, number in self.numbers.items() if tag != "State")
        return bytes(map(int, shown)) * width


State = tuple[Mapping[str, float], Mapping[str, float] | None]
"""The numbers of the tags, and those with a finger on the object."""


def _run_of(*pages: Sequence[State]) -> list[specimen_pictures.Page]:
    """Return the pages of a run, with an object for each state of *pages*.

    The first object of each page is large, so that it has no room on the page before.
    """
    plain, made = specimens.sheet("button").variant("plain"), []
    for states in pages:
        for n, (numbers, finger) in enumerate(states):
            size, key = (60, 30) if n else (440, 180), f"v{len(made)}"
            made.append(replace(plain, key=key, numbers=numbers, finger=finger, size=size))
    sheet = Sheet("button", {"Look": (specimens.Row("", tuple(made)),)})
    return list(specimen_pictures.pages(sheet, "9.03"))


# The last two pages have one state each. A lost press on the last one must not pass for the press on the page before.
PAGES = _run_of(
    [
        ({}, None),
        (specimens.ON, None),
        ({}, {"Other": 1}),
        ({"Number": 5}, None),
        ({"Number": 7}, None),
    ],
    [({"Number": 12}, None)],
    [({"Number": 9}, None)],
)


def _taken(lost: int | None, monkeypatch: pytest.MonkeyPatch) -> dict[str, list[bytes]]:
    monkeypatch.setattr(specimen_pictures, "SLOW", 0)
    sim: Any = FakePanel(PAGES, lost)
    return {key: pair for page in PAGES for key, pair in specimen_pictures._take(sim, page).items()}


def test_each_variant_has_a_picture_with_its_own_numbers(monkeypatch: pytest.MonkeyPatch) -> None:
    assert [len(page.placed) for page in PAGES] == [5, 1, 1]
    taken = _taken(None, monkeypatch)
    assert sorted(taken) == ["v0", "v1", "v2", "v3", "v4", "v5", "v6"]
    assert len({pictures[0] for pictures in taken.values()}) == 7


@SHEETS
@pytest.mark.parametrize("program", PROGRAMS)
def test_each_state_of_a_run_has_a_number_of_its_own(sheet: Sheet, program: str) -> None:
    pages = specimen_pictures.pages(sheet, program)
    found = [number for page in pages for number in page._marks()["State"]]
    assert found == list(range(1, len(found) + 1))


# The run presses a button for each state, and the object with a finger.
@pytest.mark.parametrize("lost", range(1, 8))
def test_a_lost_press_never_gives_a_picture_of_another_state(
    lost: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    right = _taken(None, monkeypatch)
    try:
        taken = _taken(lost, monkeypatch)
    except cs.SimulatorError as error:
        assert "did not get the numbers" in str(error)
    else:
        assert taken == right


@pytest.mark.parametrize("program", PROGRAMS)
def test_each_screen_of_the_run_has_a_mark_for_each_state(program: str) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        tags = (*specimens.TAGS, specimen_pictures.STATE)
        hmi = sc.Panel(PROGRAMS[program].panel, specimens.THEME, tags=tags)
        with hmi, sc.Screen(2, "Page 2", title_bar=False):
            replace(PAGES[0], first=5).add_controls()
    names = [getattr(obj, "name", "") for obj in hmi.screens[0].objects]
    wanted = {"Bit": (0, 1), "Other": (0, 1), "State": (5, 6, 7, 8)}
    marks = {f"{cs.MARK} {tag} {number}" for tag, numbers in wanted.items() for number in numbers}
    assert marks <= set(names)
    assert [name for name in names if name.startswith("RC_")] == [
        "RC_S1",
        "RC_S2",
        "RC_S3",
        "RC_S4",
    ]


# ---------------------------------------------------------------- two programs beside each other


def _painted(variant: Variant, color: int, text: int) -> bytes:
    """Return a picture of *variant* in one gray, with another gray where the preview has its text."""
    width, height = (side + 2 * specimens.MARGIN for side in variant.size)
    inside = specimen_pictures._text_pixels("button", variant, "9.03")
    rows = bytearray()
    for y in range(height):
        rows.append(0)
        for x in range(width):
            rows += bytes([text if (x, y) in inside else color]) * 3
    return specimen_pictures.png(width, height, 8, 2, bytes(rows))


def test_a_variant_that_two_programs_show_in_another_way_is_listed_once() -> None:
    sheet = specimens.sheet("button")
    # The letters differ everywhere. The Micro also draws every object darker.
    shades = {"9.03": (200, 0), "6.80": (200, 90), "4.51": (120, 90)}

    def pictures(variant: Variant, program: str) -> list[bytes]:
        color, text = shades[program]
        other = variant.key == "role-danger" and program == "6.80"
        return [_painted(variant, 100 if other else color, text)]

    def listed(one: str, two: str) -> list[str]:
        return [variant.key for variant, _ in specimen_pictures.unlike(sheet, one, two, pictures)]

    assert listed("9.03", "6.80") == ["role-danger"]
    # Only one of the objects with the size of the plain one is listed, and that is the plain one.
    found = listed("9.03", "4.51")
    assert "plain" in found
    assert "role-danger" not in found


def _with_number(sheet: Sheet, variant: Variant, moved: int | None) -> bytes:
    """Return a gray picture of *variant* with a bar in place of its number, *moved* pixels to the right.

    It also has a line beside the number, as some frames do. With None, it has neither of them.
    """
    width, height = (side + 2 * specimens.MARGIN for side in variant.size)
    (line, *_) = specimen_pictures._lines(specimens.preview(sheet.function, variant, "6.80"))
    left, right = map(round, line.edges())
    rows = bytearray()
    for y in range(height):
        rows.append(0)
        for x in range(width):
            bar = (
                left + (moved or 0) <= x < right + (moved or 0) and line.base - 10 <= y < line.base
            )
            black = moved is not None and (bar or x == right + 22)
            rows += bytes([0 if black else 200]) * 3
    return specimen_pictures.png(width, height, 8, 2, bytes(rows))


@pytest.mark.parametrize(
    ("moved", "said"),
    [
        (0, None),
        (4, None),
        (9, "is (9|10|8) pixels farther to the right than in the preview."),
        (-9, "is (9|10|8) pixels farther to the left than in the preview."),
        (None, "is not in the picture."),
    ],
)
def test_a_number_in_another_place_needs_a_note(moved: int | None, said: str | None) -> None:
    sheet = replace(specimens.sheet("numeric_display"), differs={})
    variant = sheet.variant("float-negative")

    def pictures(each: Variant, _program: str) -> list[bytes]:
        return [_with_number(sheet, each, moved)] if each is variant else []

    found = list(specimen_pictures.moved_numbers(sheet, "6.80", pictures))
    assert len(found) == (said is not None)
    for sentence in found:
        assert re.fullmatch(f"float-negative has no note, and the number -0.25 {said}", sentence)
    noted = replace(sheet, differs={variant.key: {"6.80": "It is farther to the right."}})
    assert list(specimen_pictures.moved_numbers(noted, "6.80", pictures)) == []


def test_the_command_returns_1_for_a_number_in_another_place(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """It also looks at the pictures of an older run."""
    sheet = replace(specimens.sheet("numeric_display"), differs={})
    monkeypatch.setattr(specimens, "sheet", lambda _: sheet)
    variant = sheet.variant("float-negative")
    folder = tmp_path / "pictures" / sheet.function / "6.80"
    command = [sheet.function, "--out", str(tmp_path)]
    for moved, result in ((0, 0), (9, 1)):
        picture = _with_number(sheet, variant, moved)
        specimen_pictures.save(sheet, "6.80", {variant.key: [picture]}, folder)
        assert specimen_page.main(command) == result
    assert capsys.readouterr().out.count("the EA9 editor 6.80: float-negative has no note") == 1


# ---------------------------------------------------------------- the page


def test_the_page_for_the_docs_has_only_previews_and_says_what_a_program_lacks() -> None:
    page = specimen_page.page(specimens.sheet("button"))
    assert "data:image/png" not in page
    assert "no picture yet" not in page
    figure = page.partition('<figure id="font-courier-new-16"')[2].partition("</figure>")[0]
    assert "<b>Micro:</b> It does not have this." in figure
    # The preview only marks these, so they have no picture there.
    assert 'id="off-back-blink"' not in page
    words = page.partition("<code>&quot;off.back_blink&quot;: True</code> (")[2].partition(
        ")</span>"
    )[0]
    assert words.startswith("CM5, EA9: It blinks between its color and ")
    assert words.endswith(", not on Micro")
    figure = page.partition('<figure id="frame-3d2"')[2].partition("</figure>")[0]
    assert "<b>Micro:</b> &quot;raised&quot; instead" in figure


def test_the_page_shows_a_picture_only_of_what_pycmore_builds_now(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sheet = specimens.sheet("button")
    plain = sheet.variant("plain")
    specimen_pictures.save(sheet, "9.03", {"plain": [NO_PICTURE]}, tmp_path / "9.03")
    pictures = specimen_page.Pictures(sheet, tmp_path)
    assert pictures.of(plain, "9.03") == [NO_PICTURE]
    assert pictures.of(plain, "6.80") == []
    assert pictures.of(replace(plain, text="Stop"), "9.03") == []
    assert pictures.of(replace(plain, numbers=specimens.ON), "9.03") == []
    monkeypatch.setattr(specimens, "THEME", sc.PLANT_DARK.with_fonts(small=True))
    assert pictures.of(plain, "9.03") == []


def test_a_run_with_a_problem_returns_1_and_keeps_its_pictures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    sheet, calls = specimens.sheet("button"), []
    taken = {"plain": [NO_PICTURE]}
    folder = tmp_path / "pictures" / "button" / "9.03"

    def rmtree(path: Path, *, ignore_errors: bool) -> None:
        # The pictures must be safe before anything can go wrong with the folder of the run.
        calls.append((ignore_errors, (folder / "plain.png").read_bytes()))

    monkeypatch.setattr(specimen_pictures, "photograph", lambda *_: taken)
    monkeypatch.setattr(specimen_page.shutil, "rmtree", rmtree)
    assert specimen_page.main([sheet.function, "--out", str(tmp_path), "--run", "9.03"]) == 1
    assert calls == [(True, NO_PICTURE)]
    assert "wide has no picture." in capsys.readouterr().out
    assert specimen_page.main([sheet.function, "--out", str(tmp_path)]) == 0


def test_the_captions_say_what_the_call_has() -> None:
    page = specimen_page.page(specimens.sheet("button"))
    figure = page.partition('<figure id="pressed"')[2].partition("</figure>")[0]
    assert "<code>on=&quot;Runs&quot;</code>" in figure
    assert '<span class="standard">a finger on it</span>' in figure
    figure = page.partition('<figure id="two-texts-on"')[2].partition("</figure>")[0]
    assert '<span class="standard">the bit is on</span>' in figure
    page = specimen_page.page(specimens.sheet("numeric_display"))
    assert "<code>&quot;total_digits&quot;: 4, &quot;fractional_digits&quot;: 1</code>" in page


def test_both_pictures_of_a_blinking_object_are_on_the_page(tmp_path: Path) -> None:
    sheet = specimens.sheet("button")
    taken = {"off-text-blink": [b"light", b"dark"]}
    specimen_pictures.save(sheet, "9.03", taken, tmp_path / "9.03")
    found = specimen_page.Pictures(sheet, tmp_path).of(sheet.variant("off-text-blink"), "9.03")
    assert found == [b"light", b"dark"]


@SHEETS
@pytest.mark.parametrize("program", PROGRAMS)
def test_pycmore_can_build_the_screens_of_the_run(sheet: Sheet, program: str) -> None:
    """A recipe loads the numbers of the tags, and it cannot load each number that a tag can have."""
    numbers = [page.number for page in specimen_pictures.pages(sheet, program)]
    assert [screen.number for screen in specimen_pictures.panel(sheet, program).screens] == numbers


@SHEETS
@pytest.mark.parametrize("program", PROGRAMS)
def test_no_object_touches_another_one_on_a_screen_of_the_run(sheet: Sheet, program: str) -> None:
    size, seen = PROGRAMS[program].panel, []
    for page in specimen_pictures.pages(sheet, program):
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
    assert len(seen) == len(specimens.available(sheet, program))


def test_the_page_says_which_program_lacks_the_object() -> None:
    page = specimen_page.page(specimens.sheet("switch"))
    assert "C-more Micro 4.51 has no switch." in page
    assert "not on Micro" not in page
    assert "<b>Micro:</b>" not in page


def test_the_page_with_pictures_says_which_differences_have_no_frame(tmp_path: Path) -> None:
    def page(function: str) -> str:
        sheet = specimens.sheet(function)
        return specimen_page.page(sheet, specimen_page.Pictures(sheet, tmp_path))

    assert "Only the first picture of each look has the yellow frame" in page("switch")
    assert "Only the first drawing of each row has the yellow frame" in page("lamp")
    assert "C-more Micro rounds each color." in page("button")
    assert "C-more Micro rounds each color." not in page("switch")
    assert "yellow frame" not in specimen_page.page(specimens.sheet("lamp"))


def test_the_page_says_which_number_a_tag_has() -> None:
    page = specimen_page.page(specimens.sheet("numeric_display"))
    assert (
        page.count("The tag Number has the number 1234, unless the picture says another one.") == 1
    )
    assert page.count("Number is 1234") == 0
    figure = page.partition('<figure id="number-minus-1234"')[2].partition("</figure>")[0]
    assert '<span class="standard">Number is -1234</span>' in figure


def test_the_page_says_that_it_has_only_some_words_of_a_setting() -> None:
    found = specimen_page.left_out(specimens.sheet("lamp"))
    words = "The sheet has only {} of its 55 words. The sheet of button has all of them."
    assert found["off.back_effect"] == words.format(4)
    # These have the words of `off.back_effect` too, so one picture of each is enough.
    assert found["label.back_effect"] == found["on.back_effect"] == words.format(1)
    assert "label.back_effect" not in specimen_page.left_out(specimens.sheet("button"))


@pytest.mark.parametrize("pictures", [False, True])
def test_the_page_says_that_pycmore_refuses_a_size(pictures: bool, tmp_path: Path) -> None:
    """Each program has the frame, but the number has no room in it on CM5 and EA9."""
    sheet = specimens.sheet("numeric_display")
    given = specimen_page.Pictures(sheet, tmp_path) if pictures else None
    page = specimen_page.page(sheet, given)
    figure = page.partition('<figure id="frame-low"')[2].partition("</figure>")[0]
    assert "<b>CM5, EA9:</b> pycmore refuses this size" in figure
    assert "does not have" not in figure
