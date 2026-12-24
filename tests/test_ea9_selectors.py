"""Tests of the selector in `pycmore.ea9.kinds.selectors`."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pytest

from pycmore.ea9._blocks import LayoutError
from pycmore.ea9._fonts import Font
from pycmore.ea9._panels import PANEL_7IN
from pycmore.ea9._schema import Condition, LabelPosition, SoundType
from pycmore.ea9.build import panel, screen, selector
from pycmore.ea9.kinds import RadioButton, SelectorStyle, TagOption
from pycmore.ea9.objects import Caption, Label, Screen, Visibility
from pycmore.ea9.project import write_ea9
from pycmore.ea9.svg import to_svg
from pycmore.ea9.themes import CLASSIC, Theme
from pycmore.tags import Tag, TagDataType

from .ea9_reports import report
from .ea9_types import (
    COMMON,
    LABEL,
    RECT,
    THEMES,
    caption_rows,
    check_field,
    check_fields_are_complete,
    check_round_trip,
    check_settings,
)

FIELDS = [
    *COMMON,
    *LABEL,
    *(row for row in caption_rows("on", "On Text") if row[0] != "on.text"),
    *(row for row in caption_rows("off", "Off Text") if row[0] != "off.text"),
    ("tag_option", TagOption.WORD_TAG, "Tag Setting/Tag Assignment"),
    ("button_count", 5, "Tag Setting/Number of Buttons"),
    ("tags", ("tag2", "tag3"), "Tag Setting/Button Tag1"),
    ("object_style", SelectorStyle.COLUMN, "General/Object Style"),
    ("back_color", 77, "General/Back Color"),
    ("back_effect", 18, "General/Back Color effect"),
    ("on_texts", ("Hand on", "Auto on"), "Text Setting/On Text"),
    ("off_texts", ("Hand", "Auto"), "Text Setting/Off Text"),
    ("press_delay", True, "Option/Press Delay"),
    ("press_delay_seconds", 2.5, "Option/Press Delay/Value"),
    ("sound", 1, "Option/Sound/Sound Type"),
    ("password", True, "Password"),
]
STATES = {1: "Hand", 2: "Off", 4: "Auto"}


@dataclass(frozen=True)
class Named:
    name: str


def added(fill: Callable[[], None], theme: Theme = CLASSIC) -> Any:
    """Return the object that *fill* adds to a screen."""
    with panel(PANEL_7IN, theme) as hmi, screen(1, "Test", title_bar=False):
        fill()
    (_, obj) = hmi.screens[0].objects
    return obj


def warning(fill: Callable[[], None]) -> str:
    errors, (found,) = report(lambda: added(fill))
    assert errors == ()
    return found


def problem(fill: Callable[[], None]) -> str:
    with pytest.raises(LayoutError) as caught:
        added(fill)
    (found,) = caught.value.problems
    return found


def test_every_field_has_a_row() -> None:
    check_fields_are_complete(RadioButton, FIELDS)


@pytest.mark.parametrize(("path", "value", "label"), FIELDS)
def test_a_field_writes_the_property_of_its_label(path: str, value: Any, label: str) -> None:
    check_field(RadioButton, path, value, label)


def test_the_settings_agree_with_the_table() -> None:
    check_settings(
        RadioButton,
        without_a_field={
            "DISPLAYFRAME", "HIDE", "INTERLOCK", "INTERLOCKCONDITION", "INTERLOCKTAGID",
            "INTERLOCKVALUE", "OFFDELAY", "OFFDELAYTIME", "PASSWORDMASTER", "PASSWORDGROUP",
            "SOUNDNAME",
        },
    )  # fmt: skip


def test_a_selector_reads_back_as_it_was_written() -> None:
    check_round_trip(RadioButton, FIELDS)


FONT_16 = Font("Arial", 16, bold=True)


def expected(**fields: Any) -> RadioButton:
    """Return the selector that both tests of the arguments expect, with *fields*."""
    return RadioButton(
        name="SE_1",
        frame=25,
        back_color=12,
        on=Caption(text_color=15, back_color=52, font=FONT_16),
        off=Caption(text_color=15, back_color=5, font=FONT_16),
        label=Label(
            shown=True,
            text="Mode",
            text_color=0,
            back_color=12,
            font=Font("Arial", 12),
            position=LabelPosition.TOP,
        ),
        visibility=Visibility(True, "Ready", Condition.EQUAL, 1),
        locked=True,
        **fields,
    )


COMMON_ARGUMENTS: dict[str, Any] = {
    "name": "SE_1",
    "visible": "Ready",
    "at": (10, 20, 300, 130),
    "settings": {"locked": True},
}


def test_selector_puts_a_tag_and_its_states_in_their_fields() -> None:
    obj = added(lambda: selector("Mode", tag="Mode_No", states=STATES, **COMMON_ARGUMENTS))

    assert obj == expected(
        rect=obj.rect,
        tag_option=TagOption.WORD_TAG,
        button_count=3,
        tags=("Mode_No",),
        on_texts=("Hand", "Off", "Auto"),
        off_texts=("Hand", "Off", "Auto"),
    )
    assert (obj.rect.x, obj.rect.y, obj.rect.width, obj.rect.height) == (10, 20, 300, 130)


def test_selector_puts_tags_and_their_texts_in_their_fields() -> None:
    tags = {"M_Hand": "Hand", "M_Auto": "Auto"}
    obj = added(lambda: selector("Mode", tags=tags, **COMMON_ARGUMENTS))

    assert obj == expected(
        rect=obj.rect,
        tag_option=TagOption.DISCRETE_TAGS,
        button_count=2,
        tags=("M_Hand", "M_Auto"),
        on_texts=("Hand", "Auto"),
        off_texts=("Hand", "Auto"),
    )


@pytest.mark.parametrize(
    ("states", "reason"),
    [
        ({1: "Hand", 2: "Off", 3: "Auto"}, "must be 1, 2, 4, in this order."),
        ({0: "Hand", 1: "Off"}, "C-more gives each button one bit of the number."),
        ({2: "Off", 1: "Hand"}, "must be 1, 2, in this order."),
        ({True: "Hand", 2: "Off"}, "must be 1, 2, in this order."),
        ({1: "Hand"}, "It has 1 states. Pass 2 to 16."),
        ({2**n: "x" for n in range(17)}, "It has 17 states. Pass 2 to 16."),
        (["Hand", "Off"], "Pass a mapping from 1, 2, 4 and so on to a text"),
    ],
)
def test_states_are_refused(states: Any, reason: str) -> None:
    found = problem(lambda: selector("Mode", tag="N", states=states))

    assert "states is " in found and reason in found


@pytest.mark.parametrize(
    ("arguments", "reason"),
    [
        ({"tag": "N"}, "Pass tag= and states=, or tags=. This call has tag=."),
        ({}, "Pass tag= and states=, or tags=. This call has none of them."),
        (
            {"tag": "N", "states": STATES, "tags": {"A": "a", "B": "b"}},
            "This call has tag=, states= and tags=.",
        ),
        ({"tags": {"A": "a"}}, "It has 1 tags. Pass 2 to 8."),
        ({"tags": {f"T{n}": "x" for n in range(9)}}, "It has 9 tags. Pass 2 to 8."),
        (
            {"tags": {"A": "a", Named("A"): "b"}},
            "It has a tag two times. Pass another tag for each button.",
        ),
    ],
)
def test_the_arguments_are_refused(arguments: Any, reason: str) -> None:
    assert reason in problem(lambda: selector("Mode", **arguments))


@pytest.mark.parametrize(
    ("count", "style", "size"),
    [
        (2, SelectorStyle.ROW, (240, 116)),
        (6, SelectorStyle.ROW, (720, 116)),
        (7, SelectorStyle.ROW, (768, 116)),
        (12, SelectorStyle.ROW, (768, 116)),
        (3, SelectorStyle.COLUMN, (160, 248)),
        (6, SelectorStyle.ROUND_COLUMN, (160, 440)),
    ],
)
def test_the_size_follows_the_number_of_buttons(
    count: int, style: SelectorStyle, size: tuple[int, int]
) -> None:
    states = {2**n: str(n) for n in range(count)}
    obj = added(lambda: selector("Mode", tag="N", states=states, settings={"look": style}))

    assert (obj.rect.width, obj.rect.height) == size


def test_buttons_that_are_too_small_for_a_finger_are_a_warning() -> None:
    states = {2**n: str(n) for n in range(16)}

    assert "Each of its 16 buttons is 45 x 61 pixels." in warning(
        lambda: selector("Mode", tag="N", states=states)
    )


def _refused(tmp_path: Any, project_tags: list[Tag], **fields: Any) -> str:
    obj = RadioButton("S", RECT, **fields)
    with pytest.raises(ValueError) as caught:
        write_ea9(tmp_path / "a.eap9", [Screen(1, "Test", (obj,))], project_tags)
    return str(caught.value)


WORD: dict[str, Any] = {"tag_option": TagOption.WORD_TAG}
BITS: dict[str, Any] = {"tag_option": TagOption.DISCRETE_TAGS}


@pytest.mark.parametrize(
    ("fields", "reason"),
    [
        ({"tags": ("A", "B")} | BITS, "button_count is None. Pass the number of buttons."),
        (
            {"tags": ("A", "B"), "button_count": 3} | BITS,
            "tags has 2 tags, and button_count is 3. Pass a tag for each button.",
        ),
        ({"tags": ("A", None, "B"), "button_count": 3} | BITS, "tags has 2 tags"),
        ({"tags": ("A", "A"), "button_count": 2} | BITS, "tags has a tag two times."),
        ({"tags": ("A",) * 9, "button_count": 9} | BITS, "the most is 8."),
        (
            {"tags": ("A", "N"), "button_count": 2} | BITS,
            "tags[1] is 'N', a tag of the type Signed_int_16.",
        ),
        (
            {"tags": ("A",), "button_count": 2} | WORD,
            "Pass a tag that holds a signed or an unsigned",
        ),
        ({"tags": ("BCD",), "button_count": 2} | WORD, "tags[0] is 'BCD', a tag of the type BCD"),
        ({"tags": ("F",), "button_count": 2} | WORD, "tags[0] is 'F', a tag of the type Floating"),
        ({"tags": ("N", "U"), "button_count": 2} | WORD, "tags has 2 entries."),
        (
            {"tags": ("A", "B"), "button_count": 2, "on_texts": ("a", "b")} | BITS,
            "off_texts has 0 texts, and button_count is 2. Pass a text for each button.",
        ),
        (
            {"tags": ("A", "B"), "button_count": 2, "on_texts": (None, "b")} | BITS,
            "on_texts has 1 texts, and button_count is 2. Pass a text for each button.",
        ),
        (
            {"tags": ("A", "B"), "button_count": 2, "off_texts": ("a", "b", "c")} | BITS,
            "off_texts has 3 texts, and button_count is 2. Remove the texts that have no button.",
        ),
        (
            {"tags": ("A", "B"), "button_count": 2, "press_delay": True, "password": True} | BITS,
            "password is True. It has no effect, because press_delay is on",
        ),
        (
            {"tags": ("A", "B"), "button_count": 2, "press_delay_seconds": 3} | BITS,
            "press_delay_seconds is 3. It has no effect, because press_delay is not on.",
        ),
        ({"button_count": 2} | WORD, "tags has 0 entries."),
        # C-more uses WORD_TAG for a list without a tag_option.
        ({"tags": ("A", "B"), "button_count": 2}, "tags has 2 entries. Pass one tag that holds"),
        (
            {"tags": ("N",), "button_count": 16} | WORD,
            "The last button writes 32768, and the tag 'N' is of the type Signed_int_16",
        ),
        (
            {"tags": ("U",), "button_count": 2, "sound": SoundType.SOUND_LIBRARY} | WORD,
            "sound is 'sound_library'",
        ),
    ],
)
def test_write_ea9_refuses_a_selector_that_does_not_fit(
    tmp_path: Any, fields: Any, reason: str
) -> None:
    tags = [
        Tag("A", TagDataType.DISCRETE),
        Tag("B", TagDataType.DISCRETE),
        Tag("N", TagDataType.SIGNED_INT_16),
        Tag("U", TagDataType.UNSIGNED_INT_16),
        Tag("BCD", TagDataType.BCD_INT_16),
        Tag("F", TagDataType.FLOATING_PT_32),
    ]

    assert reason in _refused(tmp_path, tags, **fields)


@pytest.mark.parametrize("style", SelectorStyle)
@pytest.mark.filterwarnings("ignore:.* below the smallest")
def test_the_preview_shows_the_buttons_in_their_direction(style: SelectorStyle) -> None:
    # A round button in the frame "raised" has no room for "Hand" in the standard font.
    small = Font("Arial", 11)
    settings = {"look": style, "on.font": small, "off.font": small}
    obj = added(lambda: selector("Mode", tag="N", states=STATES, settings=settings))
    svg = to_svg(Screen(1, "Test", (obj,)), PANEL_7IN)
    places = []
    for text in STATES.values():
        (found,) = re.findall(rf'<text x="([\d.]+)" y="([\d.]+)"[^>]*>{text}</text>', svg)
        places.append((float(found[0]), float(found[1])))

    across, down = zip(*places, strict=True)
    if style in (SelectorStyle.COLUMN, SelectorStyle.ROUND_COLUMN):
        assert len(set(across)) == 1 and sorted(set(down)) == list(down)
    else:
        assert len(set(down)) == 1 and sorted(set(across)) == list(across)


@pytest.mark.filterwarnings("ignore:.* below the smallest")
def test_the_preview_puts_the_text_of_a_round_button_at_the_top_left() -> None:
    def text_at(alignment: str) -> tuple[float, float]:
        # In the standard font, C-more breaks "Hand" on a round button in the frame "raised".
        side = {"alignment": alignment, "font": Font("Arial", 11)}
        settings = {f"{state}.{name}": side[name] for state in ("on", "off") for name in side}
        settings["look"] = "round_row"
        obj = added(lambda: selector("Mode", tag="N", states=STATES, settings=settings))
        svg = to_svg(Screen(1, "Test", (obj,)), PANEL_7IN)
        text = next(iter(STATES.values()))
        (found,) = re.findall(rf'<text x="([\d.]+)" y="([\d.]+)"[^>]*>{text}</text>', svg)
        return float(found[0]), float(found[1])

    left, top = text_at("top_left")
    across, down = text_at("center")
    assert left < across and top < down


def test_the_preview_has_one_button_on_while_the_bits_are_on() -> None:
    obj = added(lambda: selector("Mode", tag="N", states=STATES))
    screen_ = Screen(1, "Test", (obj,))

    assert "#000094" not in to_svg(screen_, PANEL_7IN)
    assert to_svg(screen_, PANEL_7IN, state="on").count('fill="#000094"') == 1


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("style", SelectorStyle)
@pytest.mark.parametrize("count", [2, 3, 6])
def test_each_button_has_room_for_a_finger_in_every_theme(
    theme: Theme, style: SelectorStyle, count: int
) -> None:
    states = {2**n: str(n) for n in range(count)}
    settings = {"look": style}
    obj = added(lambda: selector("Mode", tag="N", states=states, settings=settings), theme)
    box = obj.pressed_box(obj.rect)
    across = style in (SelectorStyle.ROW, SelectorStyle.ROUND_ROW)

    assert box.width // (count if across else 1) >= PANEL_7IN.touch
    assert box.height // (1 if across else count) >= PANEL_7IN.touch


def test_the_call_names_a_password_that_cmore_ignores() -> None:
    settings = {"password": True, "press_delay": 2}
    found = problem(lambda: selector("Mode", tag="N", states=STATES, settings=settings))

    assert "settings['password'] has no effect, because press_delay is on" in found


@pytest.mark.parametrize("theme", THEMES)
def test_a_label_with_two_lines_makes_the_selector_higher(theme: Theme) -> None:
    obj = added(lambda: selector("Pump\nmode", tag="N", states=STATES), theme)

    assert obj.rect.height > 116
    assert obj.pressed_box(obj.rect).height >= PANEL_7IN.touch
