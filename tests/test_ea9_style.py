"""Tests of the names of the frames, in `settings=` and in a theme, on both families of panels."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import replace
from typing import Any, get_args

import pytest

from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import FRAMES, Frame, FrameName
from pycmore.ea9.build import (
    PANEL_7IN,
    PANEL_EA3_4IN,
    PanelSize,
    button,
    lamp,
    numeric_display,
    panel,
    screen,
    text,
)
from pycmore.ea9.objects import PushButton
from pycmore.ea9.themes import PLANT_LIGHT, Theme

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


def test_an_object_that_a_caller_builds_accepts_a_name() -> None:
    obj = PushButton("A", Rect(0, 0, 100, 50), frame="raised")
    assert obj.frame is obj.shown_frame() is Frame.THREE_D_1
