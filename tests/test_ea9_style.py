"""Tests of the names of the frames and of `Style`, on both families of panels."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import replace
from typing import Any, get_args

import pytest

from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import FRAMES, Frame, FrameName
from pycmore.ea9.build import (
    PANEL_4IN,
    PANEL_7IN,
    PANEL_EA3_4IN,
    Font,
    FontName,
    PanelSize,
    Style,
    alarm_list,
    box,
    button,
    gauge,
    group,
    lamp,
    numeric_display,
    panel,
    screen,
    text,
    text_display,
    text_lookup,
    up_down,
)
from pycmore.ea9.objects import PushButton
from pycmore.ea9.themes import CLASSIC, PLANT_DARK, PLANT_LIGHT, Theme
from pycmore.tags import Tag, TagDataType

from .ea9_reports import report

NAMES: tuple[Any, ...] = get_args(FrameName)
RAISED = ["3d2", "3d4", "3d5", "3d6", "classic", "classic2", "gray1", "gray2", "gray5"]
DOUBLE = ["aqua", "black", "gray3", "gray4", "green"]


def built(
    fill: Callable[[], object], size: PanelSize = PANEL_7IN, theme: Theme = PLANT_LIGHT
) -> tuple[list[Any], list[str]]:
    """Return the objects that *fill* adds to a screen, and the warnings without the file and the lines."""
    hmis = []

    def build() -> None:
        with panel(size, theme) as hmi, screen(1, "Test", title_bar=False):
            fill()
        hmis.append(hmi)

    errors, warnings = report(build)
    assert errors == ()
    objects = [obj for obj in hmis[0].screens[0].objects if obj.name != "ST_Page"]
    return objects, [re.sub(r"^.*?:\d+: | \(called from .*?:\d+\)", "", each) for each in warnings]


# The names of the frames


def test_each_frame_has_one_name() -> None:
    assert tuple(FRAMES) == NAMES
    assert sorted(FRAMES.values()) == sorted(Frame)
    assert NAMES[:4] == ("none", "simple", "raised", "double")
    assert (FRAMES["raised"], FRAMES["double"]) == (Frame.THREE_D_1, Frame.THREE_D_3)


@pytest.mark.parametrize("name", NAMES)
def test_a_name_works_in_settings_and_in_a_theme(name: FrameName) -> None:
    theme = replace(PLANT_LIGHT, frame=name)
    (one,), no_warnings = built(lambda: button("A", tag="Bit", settings={"frame": name}))
    (two,), _ = built(lambda: button("A", tag="Bit"), theme=theme)
    assert one.frame is two.frame is theme.frame is FRAMES[name]
    assert no_warnings == []
    # An object shows its frame as a caller writes it.
    assert f"frame={name!r}" in repr(one)


@pytest.mark.parametrize(
    ("frame", "words"),
    [
        ("rised", "Did you mean 'raised'?"),
        ("Aqua", "Did you mean 'aqua'?"),
        ("3d1", "C-more's 3D1 is 'raised' here."),
        ("3D3", "C-more's 3D3 is 'double' here."),
        ("thick", "Pass one of 'none', 'simple', 'raised', 'double', 'default', '3d2', "),
        (99, "Pass one of 'none', 'simple', "),
        (True, "Pass one of 'none', 'simple', "),
        (None, "Pass one of 'none', 'simple', "),
    ],
)
def test_a_wrong_name_is_an_error_that_helps(frame: Any, words: str) -> None:
    with pytest.raises(ValueError) as caught:
        replace(PLANT_LIGHT, frame=frame)
    assert str(caught.value).startswith(f"The frame of a theme is {frame!r}. {words}")
    if frame is None:  # In `settings`, None means that the caller sets nothing.
        return

    def fill() -> None:
        with panel(PANEL_7IN), screen(1, "Test"):
            button("A", tag="Bit", settings={"frame": frame})

    (problem,), _ = report(fill)
    assert f"settings['frame'] is {frame!r}. {words}" in problem


# C-more Micro, which has only some of the frames


@pytest.mark.parametrize("name", NAMES)
def test_a_micro_gets_the_nearest_frame_with_one_warning(name: FrameName) -> None:
    near = "raised" if name in RAISED else "double" if name in DOUBLE else name
    (light, number), warnings = built(
        lambda: [
            lamp("A", tag="Bit", settings={"frame": name}),
            numeric_display("B", tag="Word"),
        ],
        PANEL_EA3_4IN,
    )
    assert (light.frame, number.frame) == (FRAMES[near], Frame.SIMPLE)
    said = (
        f'Screen 1 "Test": lamp "A" (Bit) has the frame {name!r}. On a C-more Micro, a lamp cannot have '
        f"that frame, so it gets the nearest one, {near!r}."
    )
    assert warnings == ([] if name == near else [said])


@pytest.mark.parametrize("name", NAMES)
def test_the_frame_of_a_theme_gives_one_warning_for_a_micro(name: FrameName) -> None:
    near = "raised" if name in RAISED else "double" if name in DOUBLE else name
    (press, light), warnings = built(
        lambda: [button("A", tag="Bit"), lamp("B", tag="Bit")],
        PANEL_EA3_4IN,
        replace(PLANT_LIGHT, frame=name),
    )
    assert light.frame is FRAMES[near]
    assert press.frame is FRAMES["simple" if name == "none" else near]
    said = f"The frame of the theme is {name!r}. "
    if name == "none":
        said += "On a C-more Micro, a button cannot have that frame, so it gets 'simple'."
    else:
        said += f"A C-more Micro does not have it, so the objects get the nearest one, {near!r}."
    assert warnings == ([] if name == near != "none" else [said])


def test_a_button_of_a_micro_cannot_be_without_a_frame() -> None:
    (press, words), warnings = built(
        lambda: [
            button("A", tag="Bit", settings={"frame": "none"}),
            text("B", settings={"frame": "none"}),
        ],
        PANEL_EA3_4IN,
    )
    assert (press.frame, words.frame) == (Frame.SIMPLE, Frame.NONE)
    (warning,) = warnings
    assert "button \"A\" (Bit) has the frame 'none'. " in warning
    assert warning.endswith("so it gets the nearest one, 'simple'.")


def test_an_error_about_the_room_of_a_micro_comes_with_the_frame_that_it_shows() -> None:
    def fill() -> None:
        with panel(PANEL_EA3_4IN), screen(1, "Test"):
            numeric_display("A", tag="Word", height=40, width=100, settings={"frame": "aqua"})

    (problem,), (warning,) = report(fill)
    assert "leave" in problem and problem.endswith("takes less room, such as 'simple'.")
    assert "it gets the nearest one, 'double'." in warning


@pytest.mark.parametrize(
    "add",
    [
        lambda s: gauge("A", tag="Word", limits=(0, 100), width=90, height=90, style=s),
        lambda s: text_display("A", tag="Name", width=60, height=60, style=s),
        lambda s: alarm_list(height=60, style=s),
    ],
    ids=["gauge", "text_display", "alarm_list"],
)
def test_an_error_about_the_size_names_the_frame(add: Any) -> None:
    def problem(frame: FrameName) -> str:
        def fill() -> None:
            with panel(PANEL_7IN, tags=TAGS), screen(1, "Test"):
                add(Style(frame=frame))

        return " ".join(report(fill).errors)

    words = ", or choose a frame that takes less room, such as 'simple'."
    assert words in problem("raised")
    assert problem("simple") and words not in problem("simple")


# Style

TAGS = [
    Tag("Word", TagDataType.SIGNED_INT_16),
    Tag("Name", TagDataType.ASCII_STRING, data_count=40),
]
VERDANA, ARIAL = Font(FontName.VERDANA, 14), Font("Arial", 13)
FULL = Style(frame="raised", font=VERDANA, label_font=ARIAL)


def test_a_style_sets_the_frame_and_the_fonts_of_an_object() -> None:
    (press, light, words, plain), warnings = built(
        lambda: [
            button("A", tag="Bit", style=FULL),
            lamp("B", tag="Bit", style=FULL),
            # In the standard height, C-more 9.03 cuts off the lower part of this font in this frame.
            text("C", style=FULL, height=40),
            button("D", tag="Bit"),
        ]
    )
    assert (press.frame, press.on.font, press.off.font) == (Frame.THREE_D_1, VERDANA, VERDANA)
    assert (light.frame, light.on.font, light.off.font) == (Frame.THREE_D_1, VERDANA, VERDANA)
    assert light.label.font == ARIAL
    assert (words.frame, words.content.font) == (Frame.THREE_D_1, VERDANA)
    assert plain.frame is Frame.SIMPLE and plain.on.font not in (VERDANA, None)
    # `press` has no label, so one style fits every object without a warning.
    assert press.label.font is None
    assert warnings == []


def test_settings_go_before_the_style_and_the_style_before_the_theme() -> None:
    theme = replace(PLANT_LIGHT, frame="double", button_font=ARIAL)
    look = {"frame": "none", "on.font": ARIAL}
    (one, two), warnings = built(
        lambda: [
            button("A", tag="Bit", style=FULL, settings=look),
            button("B", tag="Bit", style=Style(font=VERDANA)),
        ],
        theme=theme,
    )
    assert (one.frame, one.on.font, one.off.font) == (Frame.NONE, ARIAL, VERDANA)
    # What a style leaves out comes from the theme.
    assert (two.frame, two.on.font) == (Frame.THREE_D_3, VERDANA)
    assert warnings == []


def test_a_style_keeps_the_colors_of_the_role() -> None:
    (one, two), _ = built(
        lambda: [button(t, tag="Bit", role="stop", style=s) for t, s in (("A", FULL), ("B", None))]
    )
    assert (one.off.text_color, one.off.back_color) == (two.off.text_color, two.off.back_color)


def test_the_numbers_of_a_scale_keep_the_font_of_the_theme() -> None:
    (meter,), _ = built(lambda: gauge("A", tag="Word", limits=(0, 100), style=FULL))
    assert (meter.display.font, meter.label.font) == (VERDANA, ARIAL)
    assert meter.divisions.font not in (VERDANA, ARIAL)


def test_an_object_gets_the_size_that_its_style_needs() -> None:
    (thin, thick), warnings = built(
        lambda: [
            up_down("A", tag="Word", step=1),
            up_down("B", tag="Word", step=1, style=Style(frame="classic")),
        ],
        PanelSize(480, 272, small=True),
    )
    assert thick.rect.height > thin.rect.height
    assert warnings == []


@pytest.mark.parametrize(
    ("add", "style", "words"),
    [
        (lambda s: box(style=s), Style(frame="simple"), "frame"),
        (lambda s: box(style=s), FULL, "frame, no setting for a font and no label"),
        (lambda s: button("A", tag="Bit", style=s), Style(label_font=ARIAL), "label"),
        (
            lambda s: text_lookup("A", tag="Word", style=s),
            Style(font=VERDANA),
            "setting for a font",
        ),
    ],
)
def test_a_style_that_does_nothing_is_a_warning(add: Any, style: Style, words: str) -> None:
    _, (warning,) = built(lambda: add(style))
    assert warning.endswith(f" has style=, which changes nothing. It has no {words}.")


@pytest.mark.parametrize("size", [PANEL_7IN, PANEL_EA3_4IN], ids=["7", "EA3-T4CL"])
def test_font_is_short_for_a_style_with_a_font(size: PanelSize) -> None:
    def adds(**look: Any) -> Any:
        return lambda: [
            text("A", height=60, **look),
            button("A", tag="Bit", height=60, **look),
            numeric_display("A", tag="Word", height=60, **look),
        ]

    font = Font("Arial", 18)
    assert built(adds(font=font), size) == built(adds(style=Style(font=font)), size)
    # It replaces the font of the style, and keeps the rest.
    full = Style(font=Font("Arial", 14), label_font=ARIAL, frame="simple")
    expected = built(adds(style=replace(full, font=font)), size)
    assert built(adds(font=font, style=full), size) == expected
    # `settings=` replaces both.
    small = {"content.font": ARIAL}
    (found,), _ = built(lambda: text("A", height=60, font=font, settings=small), size)
    assert found.content.font == ARIAL


def test_a_font_that_does_nothing_is_a_warning() -> None:
    _, (warning,) = built(lambda: box(font=ARIAL))
    assert warning.endswith(" has font=, which changes nothing. It has no setting for a font.")


def test_an_empty_style_is_like_no_style() -> None:
    assert Style() == Style(frame=None, font=None, label_font=None)
    _, warnings = built(lambda: [box(style=Style()), button("A", tag="Bit", style=Style())])
    assert warnings == []


def test_a_style_names_what_is_wrong() -> None:
    with pytest.raises(ValueError) as caught:
        Style(frame="rised")  # ty: ignore[invalid-argument-type]
    assert str(caught.value) == "The frame of a style is 'rised'. Did you mean 'raised'?"
    with pytest.raises(TypeError, match="Pass label_font of a style as a Font."):
        Style(label_font=9)  # ty: ignore[invalid-argument-type]
    number: Any = 25
    for make in (lambda: Style(frame=number), lambda: replace(PLANT_LIGHT, frame=number)):
        with pytest.raises(ValueError, match="is 25. Pass the word 'raised'. 25 is its number"):
            make()
    assert replace(FULL, frame="none").frame is Frame.NONE

    def fill() -> None:
        with panel(PANEL_EA3_4IN), screen(1, "Test"):
            button("A", tag="Bit", style="simple")  # ty: ignore[invalid-argument-type]
            button("B", tag="Bit", style=Style(font=Font(FontName.VERDANA, 14)))

    (first, second), _ = report(fill)
    assert "style is 'simple'. Pass a Style, such as Style(frame=\"simple\")." in first
    assert "style.font is not valid. " in second


def test_the_frame_of_a_style_gives_a_warning_for_each_call_on_a_micro() -> None:
    aqua = Style(frame="aqua")
    objects, warnings = built(
        lambda: [
            button("A", tag="Bit", style=aqua),
            lamp("B", tag="Bit", style=aqua),
            # The frame of the style is not used here, so there is nothing to say.
            lamp("C", tag="Bit", style=aqua, settings={"frame": "raised"}),
        ],
        PANEL_EA3_4IN,
    )
    assert [obj.frame for obj in objects] == [Frame.THREE_D_3, Frame.THREE_D_3, Frame.THREE_D_1]
    assert len(warnings) == 2
    assert all("so it gets the nearest one, 'double'." in warning for warning in warnings)


# The smallest sizes of a text

LIMITED = replace(PLANT_LIGHT, smallest_label=10, smallest_text=16)


def small(size: int) -> Font:
    return Font("Arial", size)


@pytest.mark.parametrize(
    ("add", "limit"),
    [
        (lambda s: button("A", tag="Bit", style=s), "smallest_text of 16"),
        (lambda s: numeric_display("A", tag="Word", style=s), "smallest_text of 16"),
        (lambda s: text("A", role="title", style=s), "smallest_text of 16"),
        (lambda s: text("A", style=s), "smallest_label of 10"),
        (lambda s: text("A", role="page", style=s), "smallest_label of 10"),
        (lambda s: alarm_list(style=s), "smallest_label of 10"),
    ],
)
def test_a_small_font_of_a_call_is_a_warning(add: Any, limit: str) -> None:
    least = int(limit.split()[-1])
    _, (warning,) = built(lambda: add(Style(font=small(least - 1))), theme=LIMITED)
    assert warning.startswith('Screen 1 "Test": ')
    name = limit.split()[0]
    assert warning.endswith(
        f" has a font of {least - 1} points, below the {limit}. Use a larger font, or set {name} to "
        f"{least - 1} in the theme."
    )
    assert built(lambda: add(Style(font=small(least))), theme=LIMITED)[1] == []
    # With a limit of 0, every size is fine.
    unlimited = replace(PLANT_LIGHT, smallest_label=0, smallest_text=0)
    assert built(lambda: add(Style(font=small(1))), theme=unlimited)[1] == []


@pytest.mark.parametrize("size", [PANEL_4IN, PANEL_7IN, PANEL_EA3_4IN])
def test_the_limit_is_12_points_if_the_theme_sets_none(size: PanelSize) -> None:
    def warned(points: int, theme: Theme = PLANT_LIGHT) -> list[str]:
        style = Style(font=small(points))
        fill = lambda: [button("A", tag="Bit", style=style), text("A", style=style)]  # noqa: E731
        objects, warnings = built(fill, size, theme)
        # The object has the font all the same.
        assert (objects[0].off.font, objects[1].content.font) == (small(points), small(points))
        return warnings

    assert warned(12) == []
    on_button, on_text = warned(11)
    assert "a font of 11 points, below the smallest_text of 12." in on_button
    assert "a font of 11 points, below the smallest_label of 12." in on_text
    # A project that wants smaller texts says so once.
    ten = replace(PLANT_LIGHT, label_font=small(10), smallest_label=10, smallest_text=10)
    assert warned(10, ten) == []


@pytest.mark.parametrize("size", [PANEL_4IN, PANEL_7IN, PANEL_EA3_4IN])
@pytest.mark.parametrize("frame", ["none", "simple", "raised", "double", "aqua"])
def test_a_theme_of_pycmore_has_no_small_font(size: PanelSize, frame: FrameName) -> None:
    for theme in (PLANT_LIGHT, PLANT_DARK, CLASSIC):
        # With the limits of the user, or with the fonts of `with_fonts`, it is the same theme.
        for limits in ({}, {"smallest_label": 12, "smallest_text": 12}):
            themed = replace(theme, frame=frame, **limits)
            for each in (themed, themed.with_fonts(small=size.small)):
                _, warnings = built(lambda: text("A"), size, each)
                assert [each for each in warnings if "points" in each] == []


def test_only_the_small_standard_fonts_get_no_warning() -> None:
    def warned(size: PanelSize, **values: Any) -> list[str]:
        _, warnings = built(lambda: text("A"), size, replace(PLANT_LIGHT, **values))
        return warnings

    # The end of a slider has no room for a number of four digits in a larger font than Arial 10.
    for size in (PANEL_4IN, PANEL_7IN):
        # A font that is larger than the standard one is no reason for a warning.
        assert warned(size, note_font=small(10)) == warned(size, note_font=small(11)) == []
        assert warned(size, note_font=small(9)) == [
            "The note_font of the theme has 9 points, below the smallest_label of 12. Set note_font to a "
            "larger font, or smallest_label to 9."
        ]
    # The exception is only for a limit of 12 or less.
    large = {"smallest_label": 14, "label_font": small(14)}
    for values, points in (({}, 10), ({"note_font": small(13)}, 13)):
        assert warned(size, **large, **values) == [
            f"The note_font of the theme has {points} points, below the smallest_label of 14. Set "
            f"note_font to a larger font, or smallest_label to {points}."
        ]
    # pycmore makes the font of the buttons of an alarm list smaller, but the user hears about one of theirs.
    for points in (9, 11):
        for frame in ("simple", "raised"):
            (warning,) = warned(size, alarm_button_font=small(points), frame=frame)
            assert f"The alarm_button_font of the theme has {points} points" in warning


def test_the_numbers_of_one_scale_have_the_limit_of_their_standard_font() -> None:
    def warned(points: int, theme: Theme = PLANT_LIGHT) -> bool:
        settings = {"divisions.font": small(points)}
        fill = lambda: gauge("B", tag="Word", limits=(0, 9), settings=settings)  # noqa: E731
        return any("a font of" in warning for warning in built(fill, theme=theme)[1])

    assert [points for points in range(8, 13) if warned(points)] == [8, 9]
    large = replace(PLANT_LIGHT, smallest_label=14, label_font=small(14))
    assert [points for points in range(9, 15) if warned(points, large)] == [*range(9, 14)]


def test_a_call_gets_one_warning_for_all_its_small_fonts() -> None:
    fonts = {"on.font": small(15), "off.font": small(14), "label.font": small(9)}
    objects, warnings = built(
        lambda: [
            lamp("A", tag="Bit", settings=fonts),
            gauge("B", tag="Word", limits=(0, 9), settings={"divisions.font": small(8)}),
            lamp("C", tag="Bit", settings=fonts, style=Style(font=small(8))),
        ],
        theme=LIMITED,
    )
    two = (
        "a font of 9 points, below the smallest_label of 10, and a font of 14 points, below the "
        "smallest_text of 16. Use a larger font, or set smallest_label to 9 and smallest_text to 14 in "
        "the theme."
    )
    assert [re.sub(r"^.*? has ", "", warning) for warning in warnings] == [
        two,
        "a font of 8 points, below the smallest_label of 10. Use a larger font, or set smallest_label to "
        "8 in the theme.",
        two,
    ]
    assert objects[0].off.font == small(14)


@pytest.mark.parametrize(
    ("size", "fonts"),
    [
        (PANEL_7IN, [("label_font", 12, "label"), ("note_font", 10, "label")]),
        (
            PANEL_EA3_4IN,
            [
                ("title_font", 14, "text"),
                ("button_font", 12, "text"),
                ("label_font", 12, "label"),
                ("note_font", 10, "label"),
            ],
        ),
    ],
)
def test_a_small_font_of_the_theme_is_one_warning_for_the_panel(size: Any, fonts: Any) -> None:
    def fill() -> None:
        with group("Pump"):
            for word in "ABC":
                lamp(word, tag="Bit")

    _, warnings = built(fill, size, replace(PLANT_LIGHT, smallest_label=13, smallest_text=15))
    assert warnings == [
        f"The {name} of the theme has {points} points, below the smallest_{kind} of "
        f"{13 if kind == 'label' else 15}. Set {name} to a larger font, or smallest_{kind} to {points}."
        for name, points, kind in fonts
    ]


@pytest.mark.parametrize("value", [-1, 501, 12.0, "12", True, None])
def test_a_smallest_size_is_a_whole_number(value: Any) -> None:
    with pytest.raises(ValueError) as caught:
        replace(PLANT_LIGHT, smallest_text=value)
    words = (
        f"The smallest_text of a theme is {value!r}. Use a whole number of 1 to 500, or 0 for no "
    )
    words += "warning."
    assert str(caught.value) == words


def test_an_object_that_a_caller_builds_accepts_a_name() -> None:
    obj = PushButton("A", Rect(0, 0, 100, 50), frame="raised")
    assert obj.frame is obj.shown_frame() is Frame.THREE_D_1


def test_objects_with_a_small_font_share_a_warning() -> None:
    def build() -> None:
        with panel(PANEL_7IN), screen(1, "Main", title_bar=False):
            for n, size in enumerate((9, 10, 8)):
                button(f"B{n}", tag="M1", font=Font("Arial", size), at=(0, 100 * n, 90, 90))
            text("Note", font=Font("Arial", 9), at=(200, 0, 90, 90))

    errors, warnings = report(build)
    assert errors == ()
    buttons, note = warnings
    assert "3 objects have a font below the smallest_text of 12: " in buttons
    for n, size in enumerate((9, 10, 8)):
        assert re.search(rf'button "B{n}" \({size} points, line \d+', buttons), n
    assert buttons.endswith("Use a larger font, or a lower smallest_text in the theme.")
    assert "a font of 9 points, below the smallest_label of 12" in note
