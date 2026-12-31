"""Tests of the labels with several lines and of the low `text_lookup` objects of a C-more Micro.

The heights come from pictures of the simulator of an EA3-T4CL. `tests/test_simulator_micro_labels_live.py` measures
some of them again.
"""

from __future__ import annotations

import re
import sys
import warnings
from collections.abc import Callable, Iterator
from dataclasses import replace
from functools import cache, partial
from itertools import product
from pathlib import Path
from typing import Any, get_args

import pytest

from pycmore import Tag, TagDataType
from pycmore.ea9._blocks import LayoutError
from pycmore.ea9._calls import KINDS
from pycmore.ea9._devices import workspace_devices
from pycmore.ea9._draw import MICRO_LABEL_REST, box_inside, micro_label_lines
from pycmore.ea9._micro_messages import all_messages
from pycmore.ea9._object import Label, ProjectContents, StyledObject, with_fields
from pycmore.ea9._rect import Rect
from pycmore.ea9.kinds.numbers import NumericDisplay
from pycmore.ea9.kinds.pictures import BitmapButton
from pycmore.ea9.micro import _message_warnings
from pycmore.ea9.svg import to_svg
from pycmore.live._editors import MICRO as EDITOR
from pycmore.live._workspace import format_messages_json
from pycmore.messages import Message
from pycmore.screens import (
    PANEL_4IN,
    PANEL_EA3_4IN,
    PANEL_EA3_6IN,
    PANEL_EA9_6IN,
    PLANT_LIGHT,
    Font,
    MicroMessage,
    Panel,
    Screen,
    bar,
    grid,
    numeric_display,
    numeric_entry,
    text_display,
    text_lookup,
    up_down,
    write_micro,
)
from tests.test_cli_programs import Program
from tests.test_ea9_feel import EACH_FORM, NEEDED_ON_MICRO, _accepted, _annotation, _good

from .ea9_reports import whole_texts

windows = pytest.mark.skipif(sys.platform != "win32", reason="The tags and the messages need Jet.")
TAGS = [
    Tag("N", TagDataType.UNSIGNED_INT_16),
    Tag("B", TagDataType.DISCRETE),
    Tag("S", TagDataType.ASCII_STRING, data_count=4),
]
ARIAL_12 = Font("Arial", 12)
PLAIN = Font("KOYO8x16LO", 12)
BIG = Font("KOYO16x32LO", 24)


def _hmi(
    call: Callable[[], object], size: Any = PANEL_EA3_4IN, tags: Any = TAGS
) -> tuple[Any, list[str]]:
    """Return the `hmi` with the object that *call* adds, and the warnings."""
    with warnings.catch_warnings(record=True) as found:
        warnings.simplefilter("always")
        with Panel(size, PLANT_LIGHT, tags=tags) as hmi, Screen(1, "Main", title_bar=False):
            call()
    return hmi, whole_texts(found)


def _made(
    call: Callable[[], object], size: Any = PANEL_EA3_4IN, tags: Any = TAGS
) -> tuple[StyledObject, list[str]]:
    hmi, said = _hmi(call, size, tags)
    # A CM5 screen has a background below the objects.
    obj = hmi.screens[0].objects[-1]
    assert isinstance(obj, StyledObject)
    return obj, said


def _entry(label: str, height: int, font: Font = ARIAL_12, width: int = 228) -> Callable[[], None]:
    settings = {"label.font": font, "value.font": Font("Arial", 9), "frame": "simple"}
    more: Any = {"width": width, "height": height, "settings": settings}
    return partial(numeric_entry, label, tag="N", limits=(0, 9), digits=1, **more)


# ---------------------------------------------------------------- the rule


@pytest.mark.parametrize(
    ("text", "font", "rest", "heights"),
    [
        # Each height, and for how many lines the label had room there.
        ("8\n8", ARIAL_12, 4, {57: 1, 58: 2, 75: 2, 76: 3, 112: 5}),
        ("8\n8\n8", ARIAL_12, 4, {75: 2, 76: 3}),
        ("8\n8", Font("Arial", 16, bold=True), 4, {84: 2}),
        # A bar leaves less.
        ("8\n8", ARIAL_12, 0, {30: 0, 38: 1, 55: 2, 73: 3}),
        ("8\n8", Font("Arial", 14), 0, {65: 1, 66: 2}),
        ("8\n8\n8", ARIAL_12, 0, {120: 5, 180: 9}),
        # A label of one line has its line at each height.
        ("8", ARIAL_12, 4, {60: 1, 200: 1}),
    ],
)
def test_a_label_of_several_lines_takes_more_lines_in_a_higher_object(
    text: str, font: Font, rest: int, heights: dict[int, int]
) -> None:
    label = Label(text=text, font=font)
    assert {height: micro_label_lines(label, height, rest) for height in heights} == heights


@pytest.mark.parametrize(
    ("width", "height", "font", "taken"),
    [
        # The three objects of the first report: two entries and a lamp.
        (228, 80, ARIAL_12, 54),
        (183, 84, Font("Arial", 16, bold=True), 48),
        (91, 118, Font("Arial", 12, bold=True), 95),
    ],
)
def test_the_preview_draws_a_label_as_high_as_ea1_pgm(
    width: int, height: int, font: Font, taken: int
) -> None:
    obj, _ = _made(_entry("One\nTwo", height, font, width))
    assert obj.micro
    below = box_inside(obj.rect, obj.shown_frame(), obj.shown_label(), micro=True)
    # The frame has a pixel at the top and one at the bottom.
    assert height - below.height == taken + 2


# ---------------------------------------------------------------- the errors and warnings


WITH_LABEL = [
    pytest.param(function, form, id=name)
    for name, (function, form) in EACH_FORM.items()
    if "label" in {p.name for p in _accepted(function, form)}
]
"""Each function that accepts a label, with the number of the form of its arguments."""


@cache
def _calls(function: str, form: int) -> list[partial[None]]:
    """Return a call of *function* without its label for each look that a C-more Micro has."""
    looks = [_annotation(function, p) for p in _accepted(function, form) if p.name == "look"]
    options = _good(function, form) | {"settings": NEEDED_ON_MICRO.get(function, {})}
    call, found = partial(KINDS[function].function, **options), []
    for each in (call, *(partial(call, look=word) for look in looks for word in get_args(look))):
        try:
            _made(partial(each, label="One"), tags=None)
        except LayoutError as error:
            assert re.search("C-more Micro|no round buttons", str(error)), error
        else:
            found.append(each)
    return found


NOTE = "Each line of its label takes room from the object."
NAMES_A_HEIGHT = re.compile(
    r"pixels high|at least \d+ x \d+ pixels|(?:[Mm]ake|[Pp]ass) [^.]*\d x \d"
)


def _grows(hmi: Any) -> bool:
    """Return whether C-more gives the label of one of the objects more lines in a higher object."""
    return any(obj.label_grows() for obj in hmi.screens[0].objects)


@pytest.mark.parametrize(("function", "form"), WITH_LABEL)
def test_no_message_names_a_height_under_a_label_that_grows(function: str, form: int) -> None:
    # Some messages need the type of the tag.
    text = Tag("The tag", TagDataType.ASCII_STRING, data_count=40)
    known = None, [text], [Tag("The tag", TagDataType.SIGNED_INT_16)]

    def said(call: partial[None], label: str, size: Any = PANEL_EA3_4IN) -> Iterator[str]:
        """Yield each message about objects that are too small, and the pictures of the preview."""
        for tags, (width, height) in product(known, [(130, 50), (60, 60), (300, 76)]):
            try:
                hmi, found = _hmi(
                    partial(call, label=label, width=width, height=height), size, tags
                )
                yield from (to_svg(hmi.screens[0], size), *found)
            except ValueError as error:
                yield from str(error).splitlines()

    for call in _calls(function, form):
        found = [*said(call, "One\nTwo")]
        others = [*said(call, "One"), *said(call, "One\nTwo", PANEL_4IN)]
        if _grows(_hmi(partial(call, label="One\nTwo"), tags=None)[0]):
            assert [each for each in found if NAMES_A_HEIGHT.search(each)] == []
            assert any(each.endswith(NOTE) for each in found)
        else:
            others += found
        assert not [each for each in others if NOTE in each]


def _in_language_2(first: str, second: str) -> tuple[str, ...]:
    return (first, second, *(first,) * 7)


@pytest.mark.parametrize(("function", "form"), WITH_LABEL)
def test_a_label_can_have_its_lines_in_a_later_language(function: str, form: int) -> None:
    """The object has the size of one with several lines in the first language, and its messages name no height."""
    for call in _calls(function, form):
        same, _ = _made(partial(call, label="One\nTwo"), tags=None)
        # Most calls accept only a text of one language, so this changes the object.
        obj, _ = _made(partial(call, label="One"), tags=None)
        words = _in_language_2("One", "One\nTwo")
        obj = with_fields(obj, {"label.text": words}) if obj.shown_label() else obj
        assert obj.label_grows() == same.label_grows()
        if not obj.label_grows():
            continue
        low = replace(obj, rect=replace(obj.rect, height=30))
        texts = [flaw for _, flaw in low.text_flaws(micro=True)]
        assert texts
        assert not [each for each in texts if NAMES_A_HEIGHT.search(each)]
        assert NOTE in low.about_room("is 30 pixels high.")


@pytest.mark.parametrize("words", [("One", "One\nTwo"), ("One\nTwo", "One")])
def test_the_size_counts_the_lines_of_each_language(words: tuple[str, str]) -> None:
    accepted = []
    for function, form in (case.values for case in WITH_LABEL):
        for call in _calls(str(function), form):
            two, said = _made(partial(call, label="One\nTwo"), tags=None)
            try:
                both, found = _made(partial(call, label=_in_language_2(*words)), tags=None)
            except LayoutError as error:
                assert "Pass a string." in str(error)
                continue
            accepted.append(function)
            assert both.rect == two.rect
            assert len(found) == len(said)
            if both.label_grows():
                low = partial(call, label=_in_language_2(*words), width=120, height=62)
                _, found = _made(low, tags=None)
                assert any(each.endswith(NOTE) for each in found)
                assert not [each for each in found if NAMES_A_HEIGHT.search(each)]
    assert "button" in accepted


@pytest.mark.parametrize("size", [PANEL_4IN, PANEL_EA9_6IN, PANEL_EA3_4IN], ids=str)
@pytest.mark.parametrize("labels", [("A", "B", "C"), ("A\nX", "B\nX", "C\nX"), ("A", "B\nX", "C")])
def test_objects_in_different_lines_share_a_message(size: Any, labels: tuple[str, ...]) -> None:
    def digits() -> None:
        with grid(2):
            numeric_display(labels[0], tag="N", digits=2)
            numeric_display(labels[1], tag="N", digits=2)
            numeric_display(labels[2], tag="N", digits=2)

    def low() -> None:
        with grid(2):
            up_down(labels[0], tag="N", step=1, width=140, height=60)
            up_down(labels[1], tag="N", step=1, width=140, height=60)
            up_down(labels[2], tag="N", step=1, width=140, height=60)

    _, (warning,) = _hmi(digits, size)
    assert warning.startswith("3 numbers can be longer than their display shows.\n")
    assert NOTE not in warning
    _, found = _hmi(low, size)
    (warning,) = (each for each in found if "3 objects are small for a finger." in each)
    # The shared message says about the label what that of one object says.
    grows = size.micro and any("\n" in each for each in labels)
    assert warning.endswith(NOTE) == grows
    assert not NAMES_A_HEIGHT.search(warning)


def test_a_choice_without_a_height_stays_in_the_advice() -> None:
    label = Label(shown=True, text="One\nTwo")
    obj = NumericDisplay("N", Rect(0, 0, 90, 60), label=label, micro=True)
    for text, left in {
        "Make it 90 x 80 pixels, and use shorter names, or use a larger panel.": (
            "Use shorter names, or use a larger panel."
        ),
        "Make it 80 pixels high, and make room for that on the screen, or use a shorter label.": (
            "Use a shorter label."
        ),
        "Use shorter names, or make it 80 pixels high.": "Use shorter names.",
        "Make it 90 pixels wide, or use a shorter text.": (
            "Make it 90 pixels wide, or use a shorter text."
        ),
    }.items():
        assert obj.without_height(text) == left


@pytest.mark.parametrize("frame", ["none", "simple", "double"])
@pytest.mark.parametrize("label", ["One\nTwo", "One\nTwo\nSix", _in_language_2("One", "One\nTwo")])
def test_the_height_for_a_text_for_each_number_is_enough(frame: Any, label: Any) -> None:
    """The text for the label is an object of its own on a C-more Micro, and it has the same height in each object."""

    def added(size: tuple[int, int] | None, text: Any = label) -> tuple[Any, list[str]]:
        settings, states = {"frame": frame}, {1: "Filling", 2: "Emptying"}
        first, _ = _made(partial(text_display, "One", tag="N", states=states, settings=settings))
        assert first.whole and first.whole.placed
        # The call accepts only a text of one language.
        obj = with_fields(first.whole.placed, {"label.text": text})
        project = ProjectContents({}, None, micro=True)
        high = size[1] if size else obj.text_height(60, obj.rect.width, project)
        wide = size[0] if size else obj.rect.width
        parts = replace(obj, rect=Rect(0, 0, wide, high)).parts()
        flaws = [str(flaw) for part in parts for _, flaw in part.text_flaws(micro=True)]
        return parts, flaws

    one, _ = added(None, "One")
    more, flaws = added(None)
    assert flaws == []
    assert [each.rect.height for each in more[1:]] == [each.rect.height for each in one[1:]]
    assert more[0].rect.height > one[0].rect.height
    for height in (10, 30, 45, 60):
        _, flaws = added((160, height))
        assert flaws
        assert not [each for each in flaws if NOTE in each]
        (enough,) = {
            int(n) for each in flaws for n in re.findall(r"at least (\d+) pixels high", each)
        }
        assert added((160, enough))[1] == []


def test_a_text_display_with_a_label_of_three_lines() -> None:
    call = partial(
        text_display, "One\nTwo\nSix", tag="N", states={1: "Filling", 2: "Emptying"}, width=228
    )
    assert _hmi(call)[1] == []
    _, (warning,) = _hmi(partial(call, height=40))
    assert (height := re.search(r"Make it at least (\d+) pixels high", warning))
    assert _hmi(partial(call, height=int(height[1])))[1] == []


def test_a_message_about_limits_says_nothing_about_the_label() -> None:
    settings: Any = {"divisions.tick_numbers": False, "display.shown": False}
    call = partial(bar, tag="Other", limits=(0, 1e12), width=228, height=216, settings=settings)
    with pytest.raises(ValueError, match="limits=") as raised:
        with Panel(PANEL_EA3_4IN, PLANT_LIGHT), Screen(1, "Main", title_bar=False):
            call("One\nTwo")
    assert NOTE not in str(raised.value)


@pytest.mark.parametrize("size", [PANEL_EA3_4IN, PANEL_EA3_6IN], ids=str)
def test_a_bar_under_a_label_that_takes_its_room_gets_a_warning(size: Any) -> None:
    def add(height: int) -> tuple[StyledObject, list[str]]:
        return _made(
            lambda: bar("One\nTwo", tag="N", limits=(0, 100), width=228, height=height), size
        )

    # The label has two lines, but the object of 90 pixels gives it four of them.
    obj, (warning,) = add(90)
    assert "C-more gives its label more height than its lines need." in warning
    assert "leave 208 x 2 pixels for the bar" in warning
    assert obj.rect.height == 90
    for height in range(70, 240, 10):
        add(height)
    _, said = add(220)
    assert said == []
    # The lines that the label has leave too little too.
    with pytest.raises(ValueError, match="for the bar"):
        add(60)


@pytest.mark.parametrize(("function", "form"), WITH_LABEL)
def test_a_warning_says_when_a_line_of_the_label_does_not_show(function: str, form: int) -> None:
    small = {"value.font": Font("Arial", 9)} if function.startswith("numeric") else {}

    def said(call: partial[None], height: int) -> list[str]:
        settings = {**call.keywords["settings"], "label.font": ARIAL_12, **small}
        low = partial(call, label="One\nTwo", width=180, height=height, settings=settings)
        return [
            each for each in _made(low, tags=None)[1] if "leaves out a part of its label" in each
        ]

    for call in _calls(function, form):
        obj, _ = _made(partial(call, label="One\nTwo"), tags=None)
        if not obj.label_grows() or obj.MICRO_REST != MICRO_LABEL_REST:
            continue
        (warning,) = said(call, 57)
        assert "needs 36 pixels of height for 2 lines and has 18" in warning
        assert said(call, 58) == []


NO_ROOM = {
    "bar": "The numbers at its divisions leave 19 pixels for the bar, and pycmore asks for 20.",
    "selector": "A label of several lines leaves at most 39 pixels in 12 points, and a finger needs 60.",
    "screen_list": "It has 59 pixels for a finger, also under one line.",
}
"""The functions whose standard size is too low under several lines, and why."""


@pytest.mark.parametrize("label", ["One\nTwo", "One\nTwo\nSix"])
@pytest.mark.parametrize(("function", "form"), WITH_LABEL)
def test_the_standard_size_has_room_under_several_lines(
    function: str, form: int, label: str
) -> None:
    for call in _calls(function, form):
        one, _ = _made(partial(call, label="One"), tags=None)
        more, said = _made(partial(call, label=label), tags=None)
        assert any(NOTE in each for each in said) == (function in NO_ROOM), said
        if isinstance(one, BitmapButton) and isinstance(more, BitmapButton):
            # Its picture keeps its size, so the object can be higher than the screen.
            assert one.on.picture and more.on.picture
            assert one.on.picture.height == more.on.picture.height
        else:
            assert 0 <= more.rect.height - one.rect.height <= 40


def test_a_cm5_gives_a_label_only_its_own_lines() -> None:
    # In the simulator of C-more 9.03, a label of two lines of Arial 12 took 37 pixels at this height too.
    obj, said = _made(_entry("One\nTwo", 117), PANEL_4IN)
    assert not [each for each in said if "its label" in each]
    assert 117 - obj.pressed_box(obj.rect).height < 50


# ---------------------------------------------------------------- the messages


def _lookup(label: str = "", **size: Any) -> Callable[[], None]:
    settings: Any = {"frame": "simple"}
    if label:
        settings["label.font"] = ARIAL_12
    return lambda: text_lookup(label, tag="N", settings=settings, **size)


def _said(call: Callable[[], None], messages: Any) -> list[str]:
    """Return the warnings of `write_micro` about *messages*, without a file."""
    hmi, _ = _hmi(call)
    return [*_message_warnings(hmi.screens, [*all_messages(messages).values()])]


def _written(
    folder: Path, call: Callable[[], None], messages: Any, workspace: Path | None = None
) -> list[str]:
    hmi, _ = _hmi(call)
    more: Any = {} if workspace is None else {"workspace": workspace}
    with warnings.catch_warnings(record=True) as found:
        warnings.simplefilter("always")
        write_micro(folder / "written.mgp", hmi, messages=messages, **more)
    return [text for text in whole_texts(found) if "of its tag" in text]


def test_a_lookup_that_is_too_low_for_a_message_has_a_warning() -> None:
    messages = {1: MicroMessage(1, "Idle", font=BIG), 2: "Runs", 3: MicroMessage(3, " ", font=BIG)}
    (warning,) = _said(_lookup(width=200, height=34), messages)
    assert "LookupText 'MD_N'" in warning
    assert "is 200 x 34 pixels, and C-more shows nothing for the value 1 of its tag." in warning
    assert "a character of KOYO16x32LO has 16 x 32" in warning
    assert "Make it 38 pixels high." in warning
    assert _said(_lookup(width=200, height=37), messages)
    assert _said(_lookup(width=200, height=38), messages) == []


@pytest.mark.parametrize(
    ("frame", "height"),
    [("none", 32), ("simple", 38), ("raised", 41), ("default", 42), ("double", 44)],
)
def test_each_frame_leaves_its_own_room_for_a_message(frame: Any, height: int) -> None:
    def said(high: int) -> list[str]:
        settings: Any = {"frame": frame}
        call = lambda: text_lookup("", tag="N", width=60, height=high, settings=settings)  # noqa: E731
        return _said(call, {1: MicroMessage(1, "8", font=BIG)})

    assert said(height) == []
    assert "shows nothing for the value 1 of its tag" in said(height - 1)[0]


def test_a_lookup_that_is_too_narrow_has_a_warning() -> None:
    messages = {1: MicroMessage(1, "8", font=BIG)}
    (warning,) = _said(_lookup(width=21, height=60), messages)
    assert "shows nothing for the value 1 of its tag" in warning
    assert "leaves 15 x 54 pixels for the text" in warning
    assert _said(_lookup(width=22, height=60), messages) == []


def test_a_long_message_needs_room_for_each_of_its_lines() -> None:
    plain = Font("KOYO8x16LO", 12)
    # A line has eight characters. C-more breaks it at the space, so the second word is on the second line.
    messages = {
        1: MicroMessage(1, "888 88888", font=plain),
        2: MicroMessage(2, "8" * 12, font=plain),
    }
    (warning,) = _said(_lookup(width=70, height=37), messages)
    assert "shows only a part of the message for the values 1 and 2 of its tag" in warning
    assert "Make it 38 pixels high." in warning
    assert _said(_lookup(width=70, height=38), messages) == []


def test_the_lines_of_the_label_count_for_a_message() -> None:
    messages = {1: MicroMessage(1, "88", font=BIG)}
    shows = {
        height: not _said(_lookup("L\nL", width=60, height=height), messages)
        for height in (73, 74, 75, 76)
    }
    assert shows == {73: False, 74: True, 75: True, 76: False}
    (warning,) = _said(_lookup("L\nL", width=60, height=60), messages)
    assert "pixels high" not in warning
    assert warning.endswith(NOTE)


@windows
def test_write_micro_warns_about_a_message(tmp_path: Path) -> None:
    messages = {1: MicroMessage(1, "Idle", font=BIG)}
    low, high = _lookup(width=200, height=34), _lookup(width=200, height=38)
    assert _written(tmp_path, low, messages) == _said(low, messages) != []
    assert _written(tmp_path, high, messages) == []


@windows
def test_the_messages_of_the_workspace_count_too(tmp_path: Path) -> None:
    hmi, _ = _hmi(_lookup(width=200, height=34))
    source = tmp_path / "source.mgp"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        write_micro(source, hmi, messages={5: MicroMessage(5, "Idle", font=BIG)})
    low = _lookup(width=200, height=34)
    (warning,) = _written(tmp_path, low, {4: "Mine"}, source)
    assert "shows nothing for the value 5 of its tag" in warning
    # The one of `messages=` replaces it.
    assert _written(tmp_path, low, {5: "Mine"}, source) == []


def _pulled(tmp_path: Path) -> Path:
    """Return the folder that `pycmore pull` wrote for a project of C-more Micro."""
    program = Program(tmp_path, EDITOR)
    assert program("pull", "DIR")[0] == 0
    return program.workspace


def test_the_messages_of_a_pulled_folder_have_their_fonts(tmp_path: Path) -> None:
    folder = _pulled(tmp_path)
    # C-more Micro stores the place of the font in its list. This one is KOYO16x32LO.
    records = [Message(4, ["Idle"], text_size=10), Message(5, ["Runs"], text_size=99)]
    (folder / "messages.json").write_bytes(format_messages_json(records))
    there = workspace_devices(folder)
    assert there.notes == ()
    assert there.messages == {4: MicroMessage(4, "Idle", font=BIG)}


def test_a_messages_file_that_is_wrong_gives_a_note(tmp_path: Path) -> None:
    folder = _pulled(tmp_path)
    (folder / "messages.json").write_text("{", encoding="utf-8")
    there = workspace_devices(folder)
    assert there.messages == {}
    (note,) = there.notes
    assert "does not check whether a text_lookup shows its messages whole" in note
    assert str(folder / "messages.json") in note
