"""Tests of the selector in `pycmore.ea9.kinds.selectors`."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9._fonts import Font
from pycmore.ea9._panels import PANEL_7IN
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import Alignment, Condition, LabelPosition, Press, SoundType
from pycmore.ea9.build import selector
from pycmore.ea9.kinds import RadioButton, SelectorStyle, TagOption, TriStateSwitch
from pycmore.ea9.objects import Caption, Label, Screen, ValueStyle, Visibility
from pycmore.ea9.project import write_ea9
from pycmore.ea9.svg import to_svg
from pycmore.ea9.themes import Theme
from pycmore.tags import Tag, TagDataType

from .ea9_one_call import added, problem, warning
from .ea9_types import (
    COMMON,
    FONT,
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
OFF_FIELDS = [
    *COMMON,
    *LABEL,
    ("tags", (None, "tag2", "tag3"), "General/Button #2 Tag"),
    ("object_style", SelectorStyle.COLUMN, "General/Object Style"),
    ("texts", ("Off", "Hand", "Auto"), "Object Text/Button #1 Text"),
    ("font", FONT, "Object Text/Font"),
    ("alignment", Alignment.RIGHT, "Object Text/Alignment"),
    ("on.text_color", 101, "Object Color/On Color/Text Color"),
    ("on.back_color", 102, "Object Color/On Color/Back Color"),
    ("on.back_effect", 16, "Object Color/On Color/Back Color effect"),
    ("on.text_blink", True, "Object Color/On Color/Text Blink"),
    ("on.back_blink", True, "Object Color/On Color/Back Blink"),
    ("off.text_color", 103, "Object Color/Off Color/Text Color"),
    ("off.back_color", 104, "Object Color/Off Color/Back Color"),
    ("off.back_effect", 17, "Object Color/Off Color/Back Color effect"),
    ("off.text_blink", True, "Object Color/Off Color/Text Blink"),
    ("off.back_blink", True, "Object Color/Off Color/Back Blink"),
    ("press_delay", True, "Option/Press Delay"),
    ("press_delay_seconds", 2.5, "Option/Press Delay/Value"),
    ("sound", 1, "Option/Sound/Sound Type"),
    ("password", True, "Password"),
]
PUMP = {"P1_Hand": "Hand", "P1_Auto": "Auto"}


@dataclass(frozen=True)
class Named:
    name: str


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
        ({"tag": "N"}, "Pass tag= and states=, or tags=, or tags= and off=. This call has tag=."),
        ({}, "or tags=, or tags= and off=. This call has none of them."),
        (
            {"tag": "N", "states": STATES, "tags": {"A": "a", "B": "b"}},
            "This call has tag=, states= and tags=.",
        ),
        ({"tags": {"A": "a"}}, "It has 1 tags. Pass 2 to 8."),
        ({"tags": {"A": "a", "B": None}}, "tags has None for 'B'. Pass a string."),
        ({"tag": "N", "states": {1: "a", 2: 5}}, "states has 5 for 2. Pass a string."),
        (
            {"tag": "N", "states": {1: "a", 2: "x" * 41}},
            "for 2. It has 41 characters. The most is 40.",
        ),
        ({"tags": {f"T{n}": "x" for n in range(9)}}, "It has 9 tags. Pass 2 to 8."),
        (
            {"tags": {"A": "a", Named("A"): "b"}},
            "It has a tag two times. Pass another tag for each button.",
        ),
        (
            {"tag": "N", "states": STATES, "settings": {"alignment": "left"}},
            "Only a selector with off= has it.",
        ),
    ],
)
def test_the_arguments_are_refused(arguments: Any, reason: str) -> None:
    assert reason in problem(lambda: selector("Mode", **arguments))


ON = {"on_texts": ("Hand on", "Off on", "Auto on")}


@pytest.mark.parametrize(
    "arguments",
    [{"tag": "N", "states": STATES}, {"tags": dict(zip("ABC", STATES.values(), strict=True))}],
)
def test_a_pressed_button_can_have_another_text(arguments: dict[str, Any]) -> None:
    obj = added(lambda: selector("Mode", **arguments, settings=ON))
    plain = added(lambda: selector("Mode", **arguments))

    assert obj == replace(plain, on_texts=ON["on_texts"])
    assert plain.on_texts == plain.off_texts == tuple(STATES.values())
    pressed, usual = ([face.lines for face in each.faces("on 2")] for each in (obj, plain))
    # Only button 2 is on, so only it shows its other text.
    assert [n for n in range(3) if pressed[n] != usual[n]] == [1]


@pytest.mark.parametrize(
    ("settings", "reason"),
    [
        ({"on_texts": ("a", "b")}, "on_texts has 2 texts, and button_count is 3."),
        ({"on_texts": ("a", "b", "c", "d")}, "on_texts has 4 texts, and button_count is 3."),
        ({"on_texts": ("a", "b", "x" * 41)}, "It has 41 characters. The most is 40."),
        (
            {"off_texts": ("a", "b", "c")},
            "settings['off_texts'] sets a field that states= decides.",
        ),
    ],
)
def test_the_texts_of_pressed_buttons_are_refused(settings: Any, reason: str) -> None:
    assert reason in problem(lambda: selector("Mode", tag="N", states=STATES, settings=settings))


def test_a_long_text_on_a_pressed_button_is_a_warning() -> None:
    settings: Any = {"on_texts": ("Hand", "Off", "Automatic operation is on")}
    said = warning(lambda: selector("Mode", tag="N", states=STATES, settings=settings))
    assert "which needs 98 pixels of width and has 94" in said


@pytest.mark.parametrize(
    ("count", "style", "size"),
    [
        (2, SelectorStyle.ROW, (240, 116)),
        (6, SelectorStyle.ROW, (720, 116)),
        (7, SelectorStyle.ROW, (768, 116)),
        (12, SelectorStyle.ROW, (768, 116)),
        (3, SelectorStyle.COLUMN, (160, 248)),
        # A round button is only as wide as it is high.
        (6, SelectorStyle.ROUND_COLUMN, (98, 440)),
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


# With off=


def test_every_field_of_a_selector_with_off_has_a_row() -> None:
    check_fields_are_complete(TriStateSwitch, OFF_FIELDS)


@pytest.mark.parametrize(("path", "value", "label"), OFF_FIELDS)
def test_a_field_of_a_selector_with_off_writes_its_property(
    path: str, value: Any, label: str
) -> None:
    check_field(TriStateSwitch, path, value, label)


def test_the_settings_of_a_selector_with_off_agree_with_the_table() -> None:
    check_settings(
        TriStateSwitch,
        without_a_field={
            "DISPLAYFRAME", "HIDE", "INTERLOCK", "INTERLOCKCONDITION", "INTERLOCKTAGID",
            "INTERLOCKVALUE", "OFFDELAY", "OFFDELAYTIME", "PASSWORDMASTER", "PASSWORDGROUP",
            "SOUNDNAME",
        },
    )  # fmt: skip


def test_a_selector_with_off_reads_back_as_it_was_written() -> None:
    check_round_trip(TriStateSwitch, OFF_FIELDS)


def test_a_selector_with_off_puts_the_arguments_in_their_fields() -> None:
    obj = added(
        lambda: selector(
            "Mode", tags=PUMP, off="Off", look="column", press_delay=2, **COMMON_ARGUMENTS
        )
    )
    same = expected(rect=obj.rect)

    assert replace(obj, added_by=None) == TriStateSwitch(
        name="SE_1",
        rect=obj.rect,
        frame=25,
        tags=(None, "P1_Hand", "P1_Auto"),
        object_style=SelectorStyle.COLUMN,
        texts=("Off", "Hand", "Auto"),
        font=FONT_16,
        on=ValueStyle(text_color=15, back_color=52),
        off=ValueStyle(text_color=15, back_color=5),
        label=same.label,
        visibility=same.visibility,
        locked=True,
        press_delay=True,
        press_delay_seconds=2,
    )


@pytest.mark.parametrize("look", ["row", "column"])
def test_off_does_not_change_the_look_of_a_selector(look: Any) -> None:
    three = {"Off": "Off", **PUMP}
    with_off = added(lambda: selector("Mode", tags=PUMP, off="Off", look=look))
    without = added(lambda: selector("Mode", tags=three, look=look))
    svg = [to_svg(Screen(1, "T", (obj,)), PANEL_7IN, state="on") for obj in (with_off, without)]
    shapes = [re.findall(r"<(?:rect|polygon|text)[^>]*>", each) for each in svg]

    assert with_off.rect == without.rect
    # The second button of one and the first of the other is on.
    assert len(shapes[0]) == len(shapes[1])
    assert with_off.states().keys() == {"off", "on", "on 2"}


def test_the_first_button_is_on_while_both_tags_are_off() -> None:
    obj = added(lambda: selector("Mode", tags=PUMP, off="Off"))

    lit = [
        [face.lines.lines[0] for face in obj.faces(state) if face.style is obj.on]
        for state in obj.states()
    ]
    assert lit == [["Off"], ["Hand"], ["Auto"]]


def test_a_press_can_change_both_tags() -> None:
    obj = added(lambda: selector("Mode", tags=PUMP, off="Off"))

    assert obj.press_effect() == {"P1_Hand": Press.ANY, "P1_Auto": Press.ANY}


@pytest.mark.parametrize(
    ("arguments", "reason"),
    [
        ({"tags": {"A": "Hand"}}, "It has 1 tag, and off= needs two. Give Off a tag of its own"),
        (
            {"tags": {"A": "Hand", "B": "Auto", "C": "Test"}},
            "It has 3 tags, and off= needs two. Give Off a tag of its own in tags, and leave out off=.",
        ),
        ({"tags": {}}, "Pass a mapping from each tag to its text"),
        ({"tags": ["A", "B"]}, "Pass a mapping from each tag to its text"),
        ({"tags": {5: "Hand", "B": "Auto"}}, "tags has 5, which is not a Tag or the name of a"),
        (
            {"tags": {Tag("A", TagDataType.DISCRETE): "Hand", "A": "Auto"}},
            "It has a tag two times.",
        ),
        (
            {"tags": {"A": "Hand", "B": "x" * 41}},
            "... for 'B'. It has 41 characters. The most is 40.",
        ),
        ({"tags": {"A": 5, "B": "Auto"}}, "tags has 5 for 'A'. Pass a string."),
        ({"off": "x" * 41}, "off is 'xxx"),
        ({"off": 5}, "off is 5. Pass a string."),
        ({"off": ""}, "off is ''. Pass the text of the button that turns both tags off"),
        ({"off": " \n"}, 'Pass the text of the button that turns both tags off, such as "Off".'),
        ({"look": "round_row"}, "With off=, C-more has no round buttons. Pass one of 'row', 'col"),
        ({"look": "round"}, "Pass one of 'row', 'column'."),
        ({"tags": None}, "This call has off=."),
        ({"tags": None, "tag": "Mode", "states": STATES}, "This call has tag=, states= and off=."),
        ({"settings": {"tags": ("A",)}}, "sets a field that tags= decides"),
        ({"settings": {"on.font": FONT_16}}, "A selector with off= does not have it."),
        ({"settings": {"sound": "sound_library"}}, "Pass 'beep', or leave sound out."),
        (
            {"press_delay": 2, "settings": {"password": True}},
            "set the password in C-more after the import.",
        ),
    ],
)
def test_what_a_selector_with_off_refuses(arguments: dict[str, Any], reason: str) -> None:
    given: dict[str, Any] = {"tags": PUMP, "off": "Off", **arguments}
    assert reason in problem(lambda: selector("Mode", **given))


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"tags": None}, "tags must be None and two tags"),
        ({"tags": ("X", "P1_Hand", "P1_Auto")}, "tags must be None and two tags"),
        ({"tags": (None, "P1_Hand")}, "tags must be None and two tags"),
        ({"tags": (None, "P1_Hand", "P1_Hand")}, "tags has a tag two times."),
        ({"texts": ("Off", "Hand")}, "texts has 2 texts, and there are 3 buttons."),
        ({"tags": (None, "P1_Hand", "Level")}, "Pass a Discrete tag."),
    ],
)
def test_write_ea9_refuses_a_selector_with_off_that_is_not_complete(
    changes: dict[str, Any], reason: str, tmp_path: Path
) -> None:
    obj = added(lambda: selector("Mode", tags=PUMP, off="Off"))
    tags = [Tag(name, TagDataType.DISCRETE) for name in ("P1_Hand", "P1_Auto", "X")]
    tags.append(Tag("Level", TagDataType.SIGNED_INT_16))

    with pytest.raises(ValueError, match=re.escape(reason)):
        write_ea9(tmp_path / "a.eap9", [Screen(1, "Test", (replace(obj, **changes),))], tags)


def test_a_word_selector_without_a_value_for_its_first_tag() -> None:
    """`write_ea9` refuses the second tag, but a preview has no error."""
    obj = RadioButton(
        "R", Rect(0, 0, 90, 90), tags=("N", "M"), button_count=2, tag_option=TagOption.WORD_TAG
    )
    assert replace(obj, seen={"M": 2}).lit("on") == {1}
    assert replace(obj, seen={"N": 2}).lit("on") == {2}
