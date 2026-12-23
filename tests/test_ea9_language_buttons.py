"""Tests of `SetLanguage` and `language_button`.

The table of settings has no labels for a `SetLanguage`, so `FIELDS` has the editor's names of its
properties instead.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9._object import Caption, Visibility
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import Alignment, Condition, ObjectStyle
from pycmore.ea9.build import (
    CLASSIC,
    PANEL_7IN,
    PLANT_LIGHT,
    LayoutError,
    Theme,
    language_button,
    panel,
    screen,
)
from pycmore.ea9.kinds import CLASSES
from pycmore.ea9.kinds.language_buttons import SetLanguage
from pycmore.ea9.objects import Screen
from pycmore.ea9.project import write_ea9

from .ea9_types import (
    FONT,
    RECT,
    check_field,
    check_fields_are_complete,
    check_round_trip,
    check_settings,
)

FIELDS = [
    ("name", "Other", "NAME"),
    ("frame", 25, "DISPLAYFRAME_EX"),
    ("locked", True, "LOCK"),
    ("description", "About", "DESCRIPTION"),
    ("visibility.enabled", True, "VISIBLE"),
    ("visibility.tag", "tag1", "VISIBLETAGID"),
    ("visibility.condition", 2, "VISIBLECONDITION"),
    ("visibility.value", 7.5, "VISIBLEVALUE"),
    ("language_index", 5, "SETLANGUAGE"),
    ("content.text", "Words", "TEXT"),
    ("content.text_color", 101, "TEXTFORECOLOR"),
    ("content.back_color", 102, "TEXTBACKCOLOR"),
    ("content.back_effect", 16, "TEXTBACKEFFECT"),
    ("content.font", FONT, "TEXTFONTID"),
    ("content.alignment", Alignment.RIGHT, "TEXTALIGNMENT"),
    ("content.text_blink", True, "TEXTFOREBLINK"),
    ("content.back_blink", True, "TEXTBACKBLINK"),
    ("password", True, "PASSWORD"),
    ("object_style", 1, "General/Object Style"),
    ("label.shown", True, "LABEL"),
    ("label.text", "Words", "LABELTEXT"),
    ("label.text_color", 103, "LABELFORECOLOR"),
    ("label.back_color", 104, "LABELBACKCOLOR"),
    ("label.back_effect", 17, "LABELBACKEFFECT"),
    ("label.font", FONT, "LABELFONTID"),
    ("label.alignment", 5, "LABELALIGNMENT"),
    ("label.position", 1, "LABELPOSITION"),
]
# These have labels in the table.
LABELS = {
    "name": "Name",
    "frame": "Misc/Frame Type",
    "locked": "Lock",
    "description": "Misc/Description",
}


def test_every_field_has_a_row() -> None:
    check_fields_are_complete(SetLanguage, FIELDS)


@pytest.mark.parametrize(("path", "value", "label"), FIELDS)
def test_a_field_writes_the_property_of_its_name(path: str, value: Any, label: str) -> None:
    check_field(SetLanguage, path, value, LABELS.get(path, label))


def test_the_settings_agree_with_the_table() -> None:
    without = {
        "DISPLAYFRAME", "HIDE", "INTERLOCK", "INTERLOCKCONDITION", "INTERLOCKTAGID",
        "INTERLOCKVALUE", "PASSWORDMASTER", "PASSWORDGROUP",
    }  # fmt: skip
    check_settings(SetLanguage, without)


def test_the_rules_are_those_of_the_same_ids_elsewhere() -> None:
    rules = {
        p.id: p.rule for name in ("ChangeScreen", "PushButton") for p in CLASSES[name].SETTINGS
    }
    own = {p.path for p in SetLanguage.SETTINGS if rules.get(p.id) != p.rule}
    assert own == {"language_index"}


def test_an_object_reads_back_as_it_was_written() -> None:
    check_round_trip(SetLanguage, FIELDS)


def test_a_language_button_has_every_argument() -> None:
    with panel(PANEL_7IN) as hmi, screen(1, "Test", title_bar=False):
        language_button(
            "Deutsch",
            language=3,
            at=(10, 20, 300, 100),
            name="German",
            visible="Shown",
            settings={"object_style": 1},
        )
    colors = PLANT_LIGHT.neutral
    assert hmi.screens[0].objects[1] == SetLanguage(
        "German",
        Rect(10, 20, 300, 100),
        frame=PLANT_LIGHT.frame,
        visibility=Visibility(True, "Shown", Condition.EQUAL, 1),
        language_index=2,
        content=Caption(
            "Deutsch", colors.text, colors.back, font=PLANT_LIGHT.with_fonts().button_font
        ),
        object_style=ObjectStyle.STYLE_2,
    )


@pytest.mark.parametrize("language", [0, 10, True, 1.0, "2", None])
def test_a_number_that_is_no_language_is_refused(language: Any) -> None:
    with pytest.raises(LayoutError, match="Pass the number of a language, 1 to 9"):
        with panel(PANEL_7IN), screen(1, "Test"):
            language_button("Deutsch", language=language)


@pytest.mark.parametrize("theme", [PLANT_LIGHT, CLASSIC])
def test_a_button_with_a_label_has_room_for_a_finger(theme: Theme) -> None:
    settings = {"label.shown": True, "label.text": "Language"}
    with panel(PANEL_7IN, theme) as hmi, screen(1, "Test"):
        language_button("English", language=1, settings=settings)
    obj = hmi.screens[0].objects[-1]
    assert isinstance(obj, SetLanguage)
    assert obj.pressed_box(obj.rect).height >= PANEL_7IN.touch


def test_a_button_without_a_language_is_refused(tmp_path: Path) -> None:
    obj = SetLanguage("Deutsch", RECT)
    with pytest.raises(ValueError, match="language_index is None. Pass 0 to 8"):
        write_ea9(tmp_path / "a.eap9", [Screen(1, "One", (obj,))], [])
