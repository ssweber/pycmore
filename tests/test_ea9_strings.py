"""Tests of the object types that show and change a text in a tag."""

from __future__ import annotations

import re
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import objects
from pycmore.ea9._draw import Lines, between_sides
from pycmore.ea9._fonts import Font
from pycmore.ea9._object import Label, ProjectContents, ValueStyle, Visibility
from pycmore.ea9._records import Property
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import Alignment, Condition, LabelPosition
from pycmore.ea9.build import (
    CLASSIC,
    PANEL_7IN,
    PLANT_LIGHT,
    LayoutError,
    Panel,
    Screen,
    Theme,
    text_display,
    text_entry,
)
from pycmore.ea9.kinds.numbers import Focus
from pycmore.ea9.kinds.strings import DynamicText, TextEntry
from pycmore.ea9.project import _DATABASE, _DATABASE_HEAD, _base, write_ea9
from pycmore.ea9.svg import to_svg
from pycmore.live._jet import JetDatabase
from pycmore.tags import Tag, TagDataType

from .ea9_types import (
    COMMON,
    FONT,
    LABEL,
    RECT,
    check_field,
    check_fields_are_complete,
    check_round_trip,
    check_settings,
    screen_of,
    write,
)

STRING = [
    *COMMON,
    *LABEL,
    ("tag", "tag2", "General/String Tag/Tag Name"),
    ("byte_swap", True, "General/String Tag/Byte Swap"),
    ("value.text_color", 105, "Text/Text Color"),
    ("value.back_color", 106, "Text/Back Color"),
    ("value.back_effect", 18, "Text/Back Color effect"),
    ("value.font", FONT, "Text/Font"),
    ("value.text_blink", True, "Text/Text Blink"),
    ("value.back_blink", True, "Text/Back Blink"),
    ("alignment", Alignment.RIGHT, "Text/Alignment"),
]
FIELDS = {
    DynamicText: STRING,
    TextEntry: [
        *STRING,
        ("object_style", 1, "General/Object Style"),
        ("keypad", 11005, "General/Keypad"),
        ("focus.enabled", True, "Object Focus Option"),
        ("focus.tag", "tag5", "Object Focus Option/Tag Name"),
        ("focus.condition", 3, "Object Focus Option/Condition"),
        ("focus.value", 8.0, "Object Focus Option/Value"),
        ("password", True, "Password"),
    ],
}
BARE: dict[Any, dict[str, Any]] = {
    TextEntry: {"keypad": None},
}
WITHOUT_A_FIELD = {
    DynamicText: {
        "DISPLAYFRAME", "HIDE", "TRIGGERTAGID", "TRIGGEREDGE", "TRIGGERCONDITION", "TRIGGERVALUE",
        "PASSWORDCHAR",
    },
    TextEntry: {
        "DISPLAYFRAME", "HIDE", "INTERLOCK", "INTERLOCKCONDITION", "INTERLOCKTAGID",
        "INTERLOCKVALUE", "PASSWORDMASTER", "PASSWORDGROUP", "PASSWORDCHAR", "KEYPADPOSITION",
        "TABINDEX",
    },
}  # fmt: skip


@pytest.mark.parametrize("cls", FIELDS)
def test_every_field_has_a_row(cls: Any) -> None:
    check_fields_are_complete(cls, FIELDS[cls])


@pytest.mark.parametrize(
    ("cls", "path", "value", "label"), [(cls, *row) for cls in FIELDS for row in FIELDS[cls]]
)
def test_a_field_writes_the_property_of_its_label(
    cls: Any, path: str, value: Any, label: str
) -> None:
    check_field(cls, path, value, label, BARE.get(cls))


@pytest.mark.parametrize("cls", FIELDS)
def test_the_settings_agree_with_the_table(cls: Any) -> None:
    check_settings(cls, WITHOUT_A_FIELD[cls])


@pytest.mark.parametrize("cls", FIELDS)
def test_an_object_reads_back_as_it_was_written(cls: Any) -> None:
    check_round_trip(cls, FIELDS[cls])


COLORS = PLANT_LIGHT.label
LOOK: dict[str, Any] = {
    "frame": PLANT_LIGHT.frame,
    "tag": "Name",
    "visibility": Visibility(True, "Shown", Condition.EQUAL, 1),
    "label": Label(
        shown=True,
        text="Recipe",
        text_color=COLORS.text,
        back_color=COLORS.back,
        font=PLANT_LIGHT.with_fonts().label_font,
        position=LabelPosition.TOP,
    ),
}


def test_a_text_display_has_every_argument() -> None:
    with Panel(PANEL_7IN) as hmi, Screen(1, "Test", title_bar=False):
        text_display(
            "Recipe",
            tag="Name",
            at=(10, 20, 300, 100),
            name="Shown name",
            visible="Shown",
            settings={"byte_swap": True, "alignment": Alignment.LEFT},
        )
    colors = PLANT_LIGHT.reading
    assert hmi.screens[0].objects[1] == DynamicText(
        "Shown name",
        Rect(10, 20, 300, 100),
        value=ValueStyle(colors.text, colors.back, font=PLANT_LIGHT.with_fonts().value_font),
        byte_swap=True,
        alignment=Alignment.LEFT,
        **LOOK,
    )


def test_a_text_entry_has_every_argument() -> None:
    with Panel(PANEL_7IN) as hmi, Screen(1, "Test", title_bar=False):
        text_entry(
            "Recipe",
            tag="Name",
            at=(10, 20, 300, 100),
            name="Entered name",
            visible="Shown",
            settings={"keypad": 11005, "byte_swap": True},
        )
    colors = PLANT_LIGHT.setpoint
    assert hmi.screens[0].objects[1] == TextEntry(
        "Entered name",
        Rect(10, 20, 300, 100),
        value=ValueStyle(colors.text, colors.back, font=PLANT_LIGHT.with_fonts().value_font),
        keypad=11005,
        byte_swap=True,
        **LOOK,
    )


def test_an_entry_for_an_input_device_can_have_a_focus() -> None:
    focus = {"focus.enabled": True, "focus.tag": "Scan"}
    with Panel(PANEL_7IN) as hmi, Screen(1, "Test", title_bar=False):
        text_entry("Recipe", tag="Name", settings={"object_style": "no_keypad", **focus})
    obj: Any = hmi.screens[0].objects[1]
    assert (obj.object_style, obj.focus) == (1, Focus(True, "Scan"))
    assert not list(obj.ignored_problems())
    with pytest.raises(LayoutError, match="'keypad'.* has no effect, because object_style is"):
        with Panel(PANEL_7IN), Screen(1, "Test"):
            text_entry(
                "Recipe", tag="Name", settings={"object_style": "no_keypad", "keypad": 11005}
            )


@pytest.mark.parametrize("cls", FIELDS)
@pytest.mark.parametrize("kind", [TagDataType.DISCRETE, TagDataType.SIGNED_INT_16])
def test_a_tag_that_holds_no_text_is_refused(cls: Any, kind: TagDataType, tmp_path: Any) -> None:
    obj = cls("Text", RECT, tag="Name")
    with pytest.raises(ValueError, match="Pass a tag of the type Ascii_String"):
        write_ea9(tmp_path / "a.eap9", [objects.Screen(1, "One", (obj,))], [Tag("Name", kind)])


@pytest.mark.parametrize("keypad", [11001, 11401, 5, None])
def test_a_keypad_without_letters_is_refused(keypad: int | None, tmp_path: Any) -> None:
    entry = TextEntry("Text", RECT, tag="Name", keypad=keypad)
    tags = [Tag("Name", TagDataType.ASCII_STRING, data_count=10)]
    with pytest.raises(ValueError, match=f"keypad is {keypad}.*Pass one of 11005, 11405"):
        write_ea9(tmp_path / "a.eap9", [objects.Screen(1, "One", (entry,))], tags)
    contents = ProjectContents({tag.tag_name: tag for tag in tags}, {1})
    assert list(replace(entry, keypad=11005).problems(contents)) == []


@pytest.mark.parametrize("cls", FIELDS)
def test_an_object_without_a_tag_is_refused(cls: Any, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="tag is None. Pass a tag of the type Ascii"):
        write_ea9(tmp_path / "a.eap9", [objects.Screen(1, "One", (cls("Text", RECT),))], [])


@pytest.mark.parametrize("add", [text_display, text_entry])
@pytest.mark.parametrize("theme", [PLANT_LIGHT, CLASSIC])
@pytest.mark.filterwarnings("ignore:.* no room for one line")
def test_a_tag_with_more_characters_than_fit_is_refused(add: Any, theme: Theme) -> None:
    def problem(count: int, **arguments: int) -> str:
        with Panel(PANEL_7IN, theme) as hmi, Screen(1, "Test"):
            add("Recipe", tag="Name", **arguments)
        tags = {"Name": Tag("Name", TagDataType.ASCII_STRING, data_count=count)}
        obj = hmi.screens[0].objects[-1]
        assert isinstance(obj, DynamicText | TextEntry)
        return " ".join(obj.problems(ProjectContents(tags, {1})))

    # In the Classic theme, only one line fits.
    assert not problem(16)
    long = problem(60)
    assert "it holds up to 60 characters" in long and "cuts off the rest" in long
    assert "as longest_text" in long
    needed = re.search(r"about (\d+) pixels high", long)
    assert needed is not None
    assert not problem(60, height=int(needed[1]))
    assert problem(60, height=int(needed[1]) - 1)
    # The same height, although an object that is too low has no box to measure.
    assert f"about {needed[1]} pixels high" in problem(60, height=60)

    # The longest text that the caller expects replaces the size of the tag.
    assert not problem(128, longest_text=16)
    assert problem(128, longest_text=128).startswith("longest_text is 128. About ")
    assert problem(20, longest_text=21) == (
        "longest_text is 21, but the tag 'Name' holds only 20 characters. "
        "Pass at most 20, or leave longest_text out."
    )
    # The data_count must stay that of the tag in the target project.
    assert "data_count" not in long + problem(128, longest_text=128) + problem(20, longest_text=21)


# The heights here are for a label in this font.
ARIAL_11: dict[str, Any] = {"label_font": Font("Arial", 11), "smallest_label": 11}


@pytest.mark.parametrize(
    ("add", "theme", "heights", "least"),
    [
        (text_display, PLANT_LIGHT, (20, 30, 50, 53), 54),
        # A display also has a groove around its text.
        (text_display, CLASSIC, (50, 86), 87),
        # The layout warns about an entry that is less than 60 pixels high.
        (text_entry, CLASSIC, (60, 85), 86),
    ],
)
@pytest.mark.filterwarnings("ignore:.* no room for one line")
def test_a_text_object_with_no_room_for_a_line_is_refused(
    add: Any, theme: Theme, heights: tuple[int, ...], least: int
) -> None:
    theme = replace(theme, **ARIAL_11)

    def problem(height: int) -> str:
        with Panel(PANEL_7IN, theme) as hmi, Screen(1, "Test"):
            add("Recipe", tag="Name", height=height)
        tags = {"Name": Tag("Name", TagDataType.ASCII_STRING, data_count=1)}
        obj = hmi.screens[0].objects[-1]
        assert isinstance(obj, DynamicText | TextEntry)
        return " ".join(obj.problems(ProjectContents(tags, {1})))

    for height in heights:
        found = problem(height)
        assert f"No characters fit in 360 x {height} pixels" in found
        assert f"Make the object about {least} pixels high" in found
        # One character is the shortest text, and more width gives no line.
        assert "wider" not in found and "longest_text" not in found
    assert not problem(least)


@pytest.mark.parametrize(
    ("width", "height", "count", "advice"),
    [
        # One line is 32 pixels high. The label and the frame take 22 pixels of the height.
        (360, 40, 1, "Make the object about 54 pixels high, or set value.font to a smaller font."),
        (360, 20, 1, "Make the object about 54 pixels high."),
        (60, 40, 60, "Make it higher and wider, or set value.font to a smaller font."),
        (10, 96, 1, "Make it wider, or set value.font to a smaller font."),
        (10, 20, 1, "Make it higher and wider."),
    ],
)
def test_the_advice_for_an_object_with_no_room_names_only_what_helps(
    width: int, height: int, count: int, advice: str
) -> None:
    with Panel(PANEL_7IN, replace(PLANT_LIGHT, **ARIAL_11)) as hmi, Screen(1, "Test"):
        text_display("Recipe", tag="Name")
    obj = replace(hmi.screens[0].objects[-1], rect=Rect(0, 0, width, height))
    assert isinstance(obj, DynamicText)
    tags = {"Name": Tag("Name", TagDataType.ASCII_STRING, data_count=count)}
    (problem,) = obj.problems(ProjectContents(tags, {1}))
    assert f"No characters fit in {width} x {height} pixels" in problem
    assert problem.endswith(f"without a sign. {advice}")


def test_a_text_that_fits_only_in_digits_is_refused() -> None:
    """In the Classic theme, a line of the standard size is 324 pixels wide."""
    capitals, digits = "MIXED WARM MARMALADE", "0" * 20

    def standard(theme: Theme) -> tuple[Lines, int, list[str]]:
        with Panel(PANEL_7IN, theme) as hmi, Screen(1, "Test"):
            text_display("Recipe", tag="Name")
        obj = hmi.screens[0].objects[-1]
        assert isinstance(obj, DynamicText) and obj.value.font is not None
        tags = {"Name": Tag("Name", TagDataType.ASCII_STRING, data_count=len(capitals))}
        box = between_sides(obj.pressed_box(obj.rect), obj.shown_frame())
        found = list(obj.problems(ProjectContents(tags, {1})))
        return Lines(("",), obj.value.font), box.width, found

    lines, width, found = standard(CLASSIC)
    assert lines.width(digits)[0] < width == 324 < lines.width(capitals)[0]
    assert len(found) == 1 and "About 16 characters fit" in found[0]

    # The light theme has room for a second line.
    lines, width, found = standard(PLANT_LIGHT)
    assert all(lines.width(line)[0] < width for line in ("MIXED WARM", "MARMALADE"))
    assert not found


def test_a_text_that_cmore_cut_off_is_refused() -> None:
    """In this object, C-more 9.03 showed only MIXED WARM of MIXED WARM MARMALAD."""
    with Panel(PANEL_7IN, replace(PLANT_LIGHT, **ARIAL_11)) as hmi, Screen(1, "Test"):
        text_display("Recipe", tag="Name", height=54)
    obj = hmi.screens[0].objects[-1]
    assert isinstance(obj, DynamicText)
    text = "MIXED WARM MARMALAD"
    tags = {"Name": Tag("Name", TagDataType.ASCII_STRING, data_count=len(text))}
    (problem,) = obj.problems(ProjectContents(tags, {1}))
    assert "About 18 characters fit in 360 x 54 pixels" in problem


def test_the_error_names_no_height_that_the_panel_does_not_have() -> None:
    tags = {"Name": Tag("Name", TagDataType.ASCII_STRING, data_count=40)}
    contents = ProjectContents(tags, {1})
    (problem,) = DynamicText("Text", Rect(0, 0, 30, 96), tag="Name").problems(contents)
    assert "pixels high" not in problem and "Make it wider" in problem


def test_the_longest_text_changes_nothing_in_the_file(tmp_path: Path) -> None:
    tags = {"tag1": Tag("tag1", TagDataType.ASCII_STRING, data_count=20)}
    files = []
    for longest in (None, 10):
        obj = DynamicText("Text", RECT, tag="tag1", longest_text=longest)
        files.append(write(screen_of(obj)))
        assert not list(obj.problems(ProjectContents(tags, {1})))
    assert files[0] == files[1]


@pytest.mark.parametrize("value", [0, -1, True, 2.5, "20"])
def test_a_longest_text_that_is_no_length_is_refused(value: Any) -> None:
    with pytest.raises(ValueError, match="longest_text is .*It must be 1 to 32767"):
        DynamicText("Text", RECT, tag="Name", longest_text=value)


@pytest.mark.skipif(sys.platform != "win32", reason="Jet runs only on Windows.")
def test_the_trigger_of_a_text_display_is_the_system_tag_that_is_always_on(tmp_path: Path) -> None:
    section = _base().sections[_DATABASE]
    assert section is not None
    mdb = tmp_path / "tags.mdb"
    mdb.write_bytes(section[_DATABASE_HEAD:])
    rows = JetDatabase(mdb).query("SELECT TagName FROM Tag WHERE TagID = 30001").rows
    assert [row[0] for row in rows] == ["SYS Bit On"]


def test_every_text_display_gets_the_trigger_and_no_other() -> None:
    """With the state 1, C-more 9.03 shows ON. With the editor's own -1 or none, it shows nothing."""
    trigger = (Property(0x3074, 30001), Property(0x26A0, 1))
    contents = ProjectContents({}, {1})
    obj = DynamicText("Text", RECT, tag="Name")
    fitted = obj.fitted(contents)

    assert fitted.extra == trigger
    assert fitted.fitted(contents) == fitted
    assert "Not shown" not in to_svg(objects.Screen(1, "One", (fitted,)), PANEL_7IN)


@pytest.mark.parametrize("item", [Property(0x3074, 30003), Property(0x26A0, 0)])
def test_another_trigger_is_refused(item: Property, tmp_path: Path) -> None:
    obj = DynamicText("Text", RECT, tag="Name", extra=(item,))
    tags = [Tag("Name", TagDataType.ASCII_STRING, data_count=10)]
    with pytest.raises(ValueError, match="pycmore sets the trigger itself"):
        write_ea9(tmp_path / "a.eap9", [objects.Screen(1, "One", (obj,))], tags)
