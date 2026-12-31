"""Test `move_screens`, which moves the screens of a C-more Micro project to a CM5 or an EA9 panel.

`tests/test_micro_move_live.py` opens a moved project in C-more 9.03.
"""

from __future__ import annotations

import pickle
import sys
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import micro
from pycmore.ea9._container import MICRO, format_container, parse_container
from pycmore.ea9._draw import text_edges, text_lines, text_room
from pycmore.ea9._fonts import Font, stored_font
from pycmore.ea9._images import Picture, parse_images
from pycmore.ea9._micro import (
    _DATATYPE,
    _GOTOSCREEN,
    COLOR_PANELS,
    PANEL_TYPE_AT,
    PANELS,
    TARGETS,
    TYPES,
    micro_defaults,
    page_settings,
)
from pycmore.ea9._micro_messages import MicroMessage
from pycmore.ea9._object import ProjectContents, StyledObject, Unread, get_field, with_fields
from pycmore.ea9._panels import (
    EA9_PANELS,
    PANEL_4IN,
    PANEL_7IN,
    PANEL_EA3_4IN,
    PANEL_EA3_6IN,
    PANEL_EA9_6IN,
    PANEL_EA9_10IN,
    PanelSize,
)
from pycmore.ea9._passwords import PasswordGroups
from pycmore.ea9._records import ObjectRecord, Property, format_project, parse_project
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import (
    Alignment,
    ButtonAction,
    Condition,
    FillEffect,
    Frame,
    Justify,
    ObjectStyle,
)
from pycmore.ea9.kinds import CLASSES
from pycmore.ea9.kinds.pictures import (
    NO_COLOR,
    AnimationBitmap,
    MultiStateBitmap,
    StaticBitmap,
)
from pycmore.ea9.kinds.selectors import TriStateSwitch
from pycmore.ea9.kinds.shapes import Circle, Line, Rectangle, RectangleStyle
from pycmore.ea9.micro import Loss, ScreenProject, read_micro, write_micro
from pycmore.ea9.move import MoveError, move_screens
from pycmore.ea9.objects import (
    Caption,
    ChangeScreen,
    EntryStyle,
    Label,
    NumericDisplay,
    NumericEntry,
    PushButton,
    Range,
    RawObject,
    Screen,
    StaticText,
    ValueStyle,
    Visibility,
)
from pycmore.ea9.project import write_ea9
from pycmore.ea9.read import read_ea9
from pycmore.tags import Device, Tag, TagDataType

from .micro_candidates import micro_screen

FIXTURE = Path(__file__).parent / "fixtures" / "cmore-micro" / "v4.51" / "fields.mgp"
windows = pytest.mark.skipif(sys.platform != "win32", reason="Tags need the Jet database.")
T = TagDataType
ACTION = next(prop.id for prop in PushButton.SETTINGS if prop.path == "action")
BIT = Tag("BIT", T.DISCRETE, "C1", Device("click serial"))
WORD = Tag("WORD", T.SIGNED_INT_16, "DS1", Device("click serial"))
BARE = Tag("BARE", T.UNSIGNED_INT_16, "DH1", Device("click serial"))
INSIDE = Tag("INSIDE", T.DISCRETE)


def _project(
    *objects: Any,
    tags: tuple[Tag, ...] = (BIT, WORD, BARE, INSIDE),
    losses: tuple[Loss, ...] = (),
    settings: bytes | None = None,
    panel: PanelSize = PANEL_EA3_4IN,
    model: str | None = "EA3-T4CL",
) -> ScreenProject:
    screens = (Screen(1, "One", objects, settings=settings), Screen(2, "Two"))
    return ScreenProject(panel, screens, {t.tag_name: t for t in tags}, losses, model)


def _moved(
    *objects: Any, to: PanelSize = PANEL_7IN, **more: Any
) -> tuple[list[Any], tuple[Loss, ...]]:
    """Return the objects of the first screen without the page, and the losses without the PLC."""
    new = move_screens(_project(*objects, **more), to, allow_loss=True)
    losses = tuple(loss for loss in new.losses if loss.kind not in ("PLC", "Look"))
    return list(new.screens[0].objects[1:]), losses


PLACE = Rect(30, 30, 90, 60)


def _button(
    name: str = "PB", rect: Rect = PLACE, tag: str | None = "BIT", **more: Any
) -> PushButton:
    return PushButton(name, rect, tag=tag, **more)


def _with_a_whole_limit(old: ScreenProject) -> ScreenProject:
    """Return *old* with a whole number as the limit of "NE Full" in `fields.mgp`, as a user would correct it."""
    screens = []
    for screen in old.screens:
        objects = [
            with_fields(obj, {"range.maximum": 950.0})
            if isinstance(obj, NumericEntry) and obj.name == "NE Full"
            else obj
            for obj in screen.objects
        ]
        screens.append(replace(screen, objects=tuple(objects)))
    return replace(old, screens=tuple(screens))


def _rounded(obj: Any) -> bool:
    return obj.object_style is RectangleStyle.ROUNDED


# Every field


@windows
@pytest.mark.parametrize(
    ("name", "least"),
    [("fields", 500), ("selectors", 100), ("controls", 200), ("words", 60), ("texts", 60)],
)
def test_every_setting_of_the_fixture_moves_to_the_same_field(
    tmp_path: Path, name: str, least: int
) -> None:
    old = _with_a_whole_limit(read_micro(FIXTURE.with_name(f"{name}.mgp")))
    new = move_screens(old, PANEL_7IN, allow_loss=True)
    assert [(s.number, s.title) for s in new.screens] == [(s.number, s.title) for s in old.screens]
    factor = 800 / 480
    compared = 0
    for before, after in zip(old.screens, new.screens, strict=True):
        assert len(after.objects) == len(before.objects) + 1
        for obj, moved in zip(before.objects, after.objects[1:], strict=True):
            assert isinstance(obj, StyledObject) and type(moved) is type(obj)
            assert (moved.name, moved.extra) == (obj.name, ())
            for prop in obj.SETTINGS:
                was, now = get_field(obj, prop.path), get_field(moved, prop.path)
                if was is None or prop.path == "frame":
                    continue
                if isinstance(was, Font):
                    # C-more 9.03 has no KOYO font.
                    font = "Arial" if was.name.startswith("KOYO") else was.name
                    assert (now.name, now.bold, now.italic) == (font, was.bold, was.italic)
                    assert now.size <= int(was.size * factor)
                elif prop.path == "line_width":
                    assert now == min(4, int(was * factor))
                elif prop.path == "corner" and _rounded(obj):
                    assert now == pytest.approx(was * factor)
                else:
                    assert now == was, (obj.name, prop.path)
                compared += 1
    assert compared > least
    # `fields.mgp` has one frame that pycmore cannot read, on four types.
    # In `selectors.mgp` and `words.mgp`, some objects are only as high as one line, so a font gets smaller.
    settings = {
        "fields": ["frame"],
        "selectors": ["font", "label.font"],
        "controls": [],
        "words": ["content.font", "label.font"],
        "texts": ["value.font", "label.font"],
    }
    if name == "fields":
        settings[name] += [
            *(f"scaling.{each}" for each in ("enabled", "plc1", "plc2", "display1", "display2")),
            *("use_display_tag", "display_tag"),
        ]
    lost = {(None, True)} | {(setting, True) for setting in settings[name]}
    assert {(loss.setting, loss.note) for loss in new.losses} == lost
    write_ea9(tmp_path / "new.eap9", new.screens, new.tags)


@windows
def test_an_entry_whose_limit_was_for_the_scaled_number_is_a_loss() -> None:
    # A Signed_int_16 tag cannot hold the limit 950.5. C-more Micro did not use the scaling of this entry.
    with pytest.raises(MoveError) as caught:
        move_screens(read_micro(FIXTURE), PANEL_7IN)
    lost = [loss for loss in caught.value.losses if not loss.note]
    assert [(loss.name, "range.maximum is 950.5." in loss.reason) for loss in lost] == [
        ("NE Full", True)
    ]


@windows
def test_no_number_of_an_old_project_starts_to_scale() -> None:
    new = move_screens(_with_a_whole_limit(read_micro(FIXTURE)), PANEL_7IN)
    numbers = [
        o for s in new.screens for o in s.objects if isinstance(o, NumericDisplay | NumericEntry)
    ]
    assert {"NE Full", "NE Scale", "ND Full", "ND Scale"} <= {obj.name for obj in numbers}
    assert not any(obj.scaling.enabled for obj in numbers)


@windows
def test_the_tags_of_the_fixture_stay() -> None:
    old = _with_a_whole_limit(read_micro(FIXTURE))
    new = move_screens(old, PANEL_7IN)
    assert new.tags == old.tags and any(not tag.is_internal for tag in new.tags.values())
    assert new.panel == PANEL_7IN


# EA1-PGM 4.51 leaves out these values when it saves an object that has them.
SOLID, CENTER = FillEffect.SOLID, Alignment.CENTER
ON = {"text_color": 0, "back_color": 32, "back_effect": SOLID, "alignment": CENTER}
OFF = ON | {"back_color": 12}


def _fields_of(group: str, values: dict[str, Any]) -> dict[str, Any]:
    return {f"{group}.{name}": value for name, value in values.items()}


@pytest.mark.parametrize(
    ("obj", "expected"),
    [
        (_button(), {"frame": Frame.DEFAULT, "action": 0} | _fields_of("on", ON)),
        (_button(), {"object_style": 0} | _fields_of("off", OFF)),
        (
            _button(label=Label(shown=True, text="L")),
            _fields_of("label", {"text_color": 0, "back_color": 15, "alignment": 4, "position": 0}),
        ),
        (StaticText("ST", Rect(0, 0, 90, 30)), {"frame": 1} | _fields_of("content", OFF)),
        (ChangeScreen("CS", Rect(0, 0, 90, 30), screen=2), _fields_of("content", OFF)),
        (
            NumericEntry("NE", Rect(0, 0, 90, 40), tag="BARE", range=Range(enabled=True)),
            {"justify": Justify.LEADING_SPACES, "fractional_digits": 0}
            | {"range.minimum": 0, "range.maximum": 65535, "value.back_color": 12},
        ),
        (
            NumericDisplay("ND", Rect(0, 0, 90, 40), tag="WORD"),
            {"justify": Justify.LEADING_SPACES, "fractional_digits": 0},
        ),
        (
            StaticText("ST", Rect(0, 0, 90, 30), visibility=Visibility(enabled=True, tag="WORD")),
            {"visibility.condition": 0, "visibility.value": 1},
        ),
        (
            Rectangle("BX", Rect(0, 0, 90, 30)),
            {"object_style": 0, "on_color": 16, "fill": True, "line_width": 1, "line_color": 0},
        ),
        (Circle("CI", Rect(0, 0, 90, 30)), {"ellipse": False, "on_color": 16, "fill": True}),
        (Line("LN", Rect(0, 0, 90, 30)), {"ends": 0, "turn": 0, "line_width": 1, "line_style": 0}),
    ],
    ids=lambda value: value.name if isinstance(value, StyledObject) else "",
)
def test_a_setting_that_the_file_lacks_gets_the_default_of_ea1_pgm(
    obj: StyledObject, expected: dict[str, Any]
) -> None:
    [moved], losses = _moved(obj)
    assert {path: get_field(moved, path) for path in expected} == expected
    assert losses == ()


@pytest.mark.parametrize("name", TYPES)
def test_only_tags_and_texts_have_no_default(name: str) -> None:
    obj = CLASSES[name]("X", Rect(9, 9, 200, 90))
    accepted = [prop.path for prop in obj.SETTINGS if TYPES[name].accepts(prop.id)]
    parts_on = {path: True for path in accepted if path.endswith((".enabled", ".shown"))}
    filled = micro_defaults(with_fields(obj, parts_on))
    empty = {path.rpartition(".")[2] for path, value in filled.items() if value is None}
    texts = {
        "text",
        "texts",
        "numbers",
        "data_types",
        "sources",
        "on_texts",
        "off_texts",
        "prefix",
        "suffix",
        "description",
    }
    tags = {
        "tag",
        "tags",
        "display_tag",
        "decimal_point_tag",
        "lamp",
        "read_tag",
        "write_tag",
        "source_tags",
    }
    # `read_micro` sets these, also if the file does not have them.
    read = {"screen", "button_count", "add_amount", "subtract_amount", "data_type"}
    read |= {"major", "minor", "decimals", "value", "colors_above"}
    # An object without its picture is an error, and these belong to the picture.
    read |= {"picture", "pictures", "count", "values", "back_colors", "transparent_colors"}
    read |= {"stretch", "keep_ratio", "transparent", "transparent_color", "other_value"}
    if name == "LineTrendGraph":
        # `read_micro` sets the first two. The others belong to the names of the lines, which are texts of their own.
        read |= {"title", "line_colors", "line_names", "number_font"}
        tags = tags | {"trigger_tag"}
    if name == "StaticBitmap":
        # Solid is the default of C-more 9.03 too.
        read.add("back_effect")
    if name == "ScreenSelector":
        # A list of all screens has no `screens`.
        read |= {"all_screens", "object_type", "screens"}
    assert empty <= texts | tags | read


def test_a_font_that_the_file_lacks_is_arial_9() -> None:
    [moved], _ = _moved(_button(rect=Rect(0, 0, 200, 90)))
    assert moved.on.font == moved.off.font == Font("Arial", 15)


# The pictures


def _picture(width: int = 30, height: int = 20) -> Picture:
    return Picture(width, height, bytes((0, 0, 200)) * width * height)


def test_a_picture_has_the_same_place_in_its_object_after_the_move() -> None:
    [own, wide], losses = _moved(
        StaticBitmap("Own", Rect(0, 0, 60, 40), picture=_picture(), back_color=NO_COLOR),
        StaticBitmap("Wide", Rect(90, 0, 60, 40), picture=_picture(), stretch=True),
    )
    # CM5 pixels are 5/3 of those of the EA3-T4CL. A picture that C-more stretches grows with its object.
    assert (type(own), own.rect.width, own.picture.width) == (StaticBitmap, 100, 50)
    assert (wide.picture.width, wide.stretch) == (30, True)
    assert losses == ()


def test_a_picture_with_a_condition_becomes_a_type_that_obeys_it() -> None:
    seen = Visibility(enabled=True, tag="BIT", condition=Condition.EQUAL, value=1.0)
    [moved], losses = _moved(StaticBitmap("P", PLACE, picture=_picture(), visibility=seen))
    assert (type(moved), moved.visibility, losses) == (AnimationBitmap, seen, ())


@windows
def test_the_pictures_of_the_fixture_move(tmp_path: Path) -> None:
    old = read_micro(FIXTURE.with_name("pictures.mgp"))
    new = move_screens(old, PANEL_7IN)
    before, after = old.screens[0].objects, new.screens[0].objects[1:]
    assert [obj.name for obj in after] == [obj.name for obj in before]
    path = tmp_path / "new.eap9"
    write_ea9(path, new.screens, new.tags)
    assert len(parse_images(parse_project(path.read_bytes()).sections[3] or b"").pictures) > 1


# The place and the size


def test_the_screen_is_in_the_middle_and_the_page_color_fills_the_panel() -> None:
    settings = page_settings(80)
    new = move_screens(_project(_button(rect=Rect(0, 0, 480, 272)), settings=settings), PANEL_7IN)
    page, button = new.screens[0].objects
    assert isinstance(page, StaticText) and page.rect == Rect(0, 0, 800, 480)
    assert (page.content.back_color, page.frame, page.content.text) == (80, Frame.NONE, " ")
    # 272 * 800 / 480 is 453.3, so 13 rows stay free above and below.
    assert isinstance(button, PushButton) and button.rect == Rect(0, 13, 800, 453)
    other: Any = new.screens[1].objects[0]
    assert other.content.back_color == 15
    assert (new.screens[0].head, new.screens[0].settings) == (None, None)


def test_stretch_fills_the_panel() -> None:
    old = _project(_button(rect=Rect(0, 0, 480, 272), on=Caption("On", font=Font("Arial", 10))))
    button: Any = move_screens(old, PANEL_7IN, fit="stretch").screens[0].objects[1]
    assert button.rect == Rect(0, 0, 800, 480)
    assert button.on.font.size == 16


def test_objects_that_touch_still_touch() -> None:
    row = [_button(f"PB{n}", Rect(7 + 31 * n, 11, 31, 31)) for n in range(14)]
    moved, _ = _moved(*row)
    for left, right in zip(moved, moved[1:], strict=False):
        assert left.rect.right == right.rect.x


@pytest.mark.parametrize("rect", [Rect(4, 100, 200, 1), Rect(100, 4, 1, 200)])
def test_a_level_line_stays_level(rect: Rect) -> None:
    [moved], _ = _moved(Line("LN", rect, line_width=2))
    assert (moved.rect.height == 1) == (rect.height == 1)
    assert (moved.rect.width == 1) == (rect.width == 1)
    assert moved.line_width == 3


def test_an_object_past_the_edge_ends_at_the_edge() -> None:
    [moved], losses = _moved(_button(rect=Rect(-2, -1, 100, 50)))
    assert moved.rect == Rect(0, 13, 163, 82)
    assert [(loss.name, loss.note) for loss in losses] == [("PB", True)]
    assert "past the edge" in losses[0].reason


def test_an_object_that_nobody_sees_stays_out_with_a_note() -> None:
    moved, losses = _moved(_button(rect=Rect(480, 10, 50, 50)))
    assert moved == []
    assert losses[0].note and "outside the old panel" in losses[0].reason


# Fonts


def test_a_missing_font_becomes_arial_with_one_note() -> None:
    font = stored_font("Calibri", 10, bold=True)
    texts = [
        StaticText(f"ST{n}", Rect(0, 60 * n, 200, 50), content=Caption("A", font=font))
        for n in (0, 1)
    ]
    moved, losses = _moved(*texts)
    assert [text.content.font for text in moved] == [Font("Arial", 16, bold=True)] * 2
    assert [(loss.kind, loss.name, loss.note) for loss in losses] == [("Font", "Calibri", True)]


def test_fonts_chooses_the_font() -> None:
    font = stored_font("Calibri", 10)
    old = _project(StaticText("ST", Rect(0, 0, 200, 50), content=Caption("A", font=font)))
    new = move_screens(old, PANEL_7IN, fonts={"Calibri": "Tahoma"})
    text: Any = new.screens[0].objects[1]
    assert text.content.font == Font("Tahoma", 16)
    assert [loss.kind for loss in new.losses] == ["PLC", "Look"]


def test_fonts_refuses_a_font_that_c_more_does_not_ship() -> None:
    with pytest.raises(ValueError, match="fonts has 'Calibri'. Use one of Arial"):
        move_screens(_project(), PANEL_7IN, fonts={"KOYO": "Calibri"})


@pytest.mark.parametrize(
    "label", [Label(), Label(shown=True, text="Level", font=Font("Arial", 10))]
)
def test_the_digits_of_a_number_all_show(label: Label) -> None:
    value = ValueStyle(font=Font("Arial", 26))
    old = NumericDisplay(
        "ND", Rect(9, 9, 108, 60), tag="WORD", total_digits=5, value=value, label=label
    )
    [moved], losses = _moved(old)
    contents = ProjectContents({"WORD": WORD}, {1})
    assert moved.size_problem(moved.rect, touch=0, project=contents) is None
    assert moved.value.font.size < int(26 * 5 / 3)
    # The label gets smaller with the number.
    fonts = [("value.font", True), ("label.font", True)][: 1 + label.shown]
    assert [(loss.setting, loss.note) for loss in losses] == fonts


def test_one_note_says_that_c_more_draws_in_its_own_way() -> None:
    # EA1-PGM 4.51 draws a number at the right, or at the left with Justify.TRAILING_SPACES.
    numbers = [NumericDisplay(f"ND{n}", Rect(9, 60 * n, 200, 50), tag="WORD") for n in (0, 1)]
    new = move_screens(_project(*numbers), PANEL_7IN)
    assert [(loss.kind, loss.note) for loss in new.losses] == [("PLC", True), ("Look", True)]


def test_a_number_with_no_room_for_its_digits_is_lost() -> None:
    moved, losses = _moved(NumericDisplay("ND", Rect(9, 9, 4, 4), tag="WORD", total_digits=5))
    assert moved == []
    assert [loss.note for loss in losses] == [False]
    assert "digits do not fit" in losses[0].reason


# Texts


TEXT_TYPES = ("PushButton", "IndicatorLight", "ChangeScreen", "StaticText")
MICRO_FRAMES = (None, Frame.SIMPLE, Frame.THREE_D_1, Frame.THREE_D_3)


def _with_text(name: str, rect: Rect, text: Any, font: Font, label: Label, frame: Any) -> Any:
    caption = Caption(text, font=font)
    more: dict[str, Any] = {"content": caption}
    if _group(name) == "on":
        more = {"tag": "BIT", "on": caption, "off": caption, "label": label}
    if name == "ChangeScreen":
        more["screen"] = 2
    return CLASSES[name]("X", rect, frame=frame, **more)


def _group(name: str) -> str:
    return "on" if name in ("PushButton", "IndicatorLight") else "content"


def _shows_all(obj: Any, text: str, font: Font) -> bool:
    """Return True if the frame and the label of *obj* leave room for *text* on one line in C-more 9.03."""
    wide, high = text_edges(obj.shown_frame(), obj.shown_label(), groove=not obj.PRESSABLE)
    lines = text_lines(text, font)
    fits = lines.text_width(text, micro=False)[0] <= obj.rect.width - wide
    return fits and lines.line_height <= obj.rect.height - high


@pytest.mark.parametrize("frame", MICRO_FRAMES)
@pytest.mark.parametrize("name", TEXT_TYPES)
def test_every_text_fits_after_the_move_or_a_note_says_that_it_is_cut(
    name: str, frame: Any
) -> None:
    labels = [Label()]
    if name in ("PushButton", "IndicatorLight"):
        labels += [Label(shown=True, text="Pump 1", font=Font("Arial", size)) for size in (8, 12)]
    smaller = 0
    for label in labels:
        for width, height in ((100, 60), (100, 44), (84, 48), (100, 28), (60, 30), (30, 14)):
            for size in (8, 14, 20):
                old = _with_text(
                    name, Rect(9, 9, width, height), "START", Font("Arial", size), label, frame
                )
                [moved], losses = _moved(old)
                caption = getattr(moved, _group(name))
                settings = {loss.setting: loss.note for loss in losses}
                case = (width, height, size, label)
                if f"{_group(name)}.text" not in settings:
                    assert _shows_all(moved, "START", caption.font), case
                if f"{_group(name)}.font" in settings:
                    smaller += 1
                    assert caption.font.size < int(size * 5 / 3), case
                elif f"{_group(name)}.text" not in settings:
                    assert caption.font.size == int(size * 5 / 3), case
                assert all(settings.values())
    assert smaller


def test_a_text_and_its_label_keep_their_proportions() -> None:
    label = Label(shown=True, text="Pump 1", font=Font("Arial", 8))
    old = _with_text("PushButton", Rect(9, 9, 100, 44), "START", Font("Arial", 14), label, "raised")
    [moved], losses = _moved(old)
    assert moved.on.font.size > moved.label.font.size
    assert _shows_all(moved, "START", moved.on.font)
    assert {loss.setting for loss in losses} == {"on.font", "off.font", "label.font"}


def _selector(
    rect: Rect,
    size: int,
    label: Label | None = None,
    texts: tuple[str, str, str] = ("OFF", "HAND", "AUTO"),
    **more: Any,
) -> TriStateSwitch:
    return TriStateSwitch(
        "TS",
        rect,
        frame=Frame.SIMPLE,
        tags=(None, "BIT", "INSIDE"),
        texts=texts,
        font=Font("Arial", size),
        label=label or Label(),
        **more,
    )


@pytest.mark.parametrize(
    "label", [None, Label(shown=True, text="Pump 1", font=Font("Arial", 8))], ids=["none", "label"]
)
def test_the_texts_of_a_selector_fit_after_the_move(label: Label | None) -> None:
    [moved], losses = _moved(_selector(Rect(9, 9, 180, 60), 9, label))
    assert (moved.font, losses) == (Font("Arial", 15), ())
    # Its tags and its texts stay in their places.
    assert (moved.tags, moved.texts) == ((None, "BIT", "INSIDE"), ("OFF", "HAND", "AUTO"))
    [moved], losses = _moved(_selector(Rect(9, 9, 130, 60), 14, label))
    assert moved.font.size < 23 and moved.text_flaws(micro=False) == []
    assert [(loss.setting, loss.note) for loss in losses if loss.setting == "font"] == [
        ("font", True)
    ]


@pytest.mark.parametrize(
    ("rect", "text", "size"),
    [
        (Rect(10, 10, 150, 40), "Auffahren schnell \u2192", 15),
        (Rect(10, 10, 240, 60), "Up \u2192", 16),
    ],
    ids=["narrow", "wide"],
)
def test_a_character_that_the_font_lacks_does_not_change_the_size(
    rect: Rect, text: str, size: int
) -> None:
    """Arial has no arrow in C-more 9.03, and a smaller font does not help."""
    old = _selector(rect, 10, texts=("Off", text, "Zu"))
    [moved], losses = _moved(old)
    assert moved.font == Font("Arial", size)
    assert not [loss for loss in losses if "C-more cuts it" in loss.reason]


def test_a_selector_without_room_for_its_texts_gets_a_note() -> None:
    [moved], losses = _moved(_selector(Rect(9, 9, 24, 60), 9))
    assert moved.font.size == 15  # No size fits, so it keeps its own.
    assert [(loss.setting, loss.value) for loss in losses] == [("texts", ("OFF", "HAND", "AUTO"))]


@pytest.mark.parametrize("frame", MICRO_FRAMES)
@pytest.mark.parametrize("name", ["PushButton", "IndicatorLight"])
def test_a_text_in_a_round_object_gets_a_font_that_fits_the_circle(name: str, frame: Any) -> None:
    square = _with_text(name, PLACE, "START", Font("Arial", 12), Label(), frame)
    [kept], _ = _moved(square)
    [moved], losses = _moved(replace(square, object_style=ObjectStyle.ROUND))
    size, groove = (moved.rect.width, moved.rect.height), name == "IndicatorLight"
    room, _ = text_room(size, frame, None, groove=groove, circle=True, micro=False)
    assert text_lines("START", moved.on.font).width("START")[0] <= room
    # The ellipse of the Micro is wider than the circle of C-more 9.03.
    assert moved.on.font.size < kept.on.font.size
    assert {loss.setting for loss in losses} == {"on.font", "off.font"}


def test_a_text_that_no_font_can_show_gets_a_note() -> None:
    old = _with_text("StaticText", Rect(9, 9, 100, 4), "90", Font("Arial", 9), Label(), None)
    [moved], [loss] = _moved(old)
    assert (loss.setting, loss.value, loss.note) == ("content.text", "90", True)
    assert "C-more cuts it" in loss.reason
    assert moved.content.font == Font("Arial", 15)


def test_the_longest_language_decides() -> None:
    texts = ("Ein", "Emergency", *("Ein",) * 7)
    sizes = []
    for text in ("Ein", "Emergency", texts):
        old = _with_text(
            "StaticText", Rect(9, 9, 84, 40), text, Font("Arial", 12), Label(), "raised"
        )
        [moved], _ = _moved(old)
        assert moved.content.text == text
        sizes.append(moved.content.font.size)
    assert sizes[0] > sizes[1] == sizes[2]


def test_the_longest_language_of_a_label_decides() -> None:
    label = Label(shown=True, text=("L", "A long label", *("L",) * 7), font=Font("Arial", 10))
    [moved], losses = _moved(_button(rect=Rect(9, 9, 60, 60), frame="raised", label=label))
    assert moved.label.font.size < 16
    # In C-more 9.03, a label has the whole width between the sides of the frame.
    wide, _ = text_edges(moved.shown_frame(), None, groove=False)
    width = text_lines("A long label", moved.label.font).width("A long label")[0]
    assert width <= moved.rect.width - wide
    assert "label.font" in {loss.setting for loss in losses}


def test_a_long_text_keeps_the_lines_that_the_micro_gives_it() -> None:
    # EA1-PGM 4.51 and C-more 9.03 both draw this text on three lines.
    old = _with_text(
        "StaticText", Rect(9, 9, 74, 80), "Pump running now", Font("Arial", 12), Label(), "simple"
    )
    [moved], losses = _moved(old)
    assert moved.content.font == Font("Arial", 20) and losses == ()


@pytest.mark.parametrize(
    ("text", "lines"),
    [("Pump running now", 3), ("Pumpenstation", None), ("Tank 12", 1), ("A\n\nB", 3)],
)
def test_wrapped_counts_the_lines_that_c_more_draws(text: str, lines: int | None) -> None:
    # The first three are from pictures of C-more 9.03, with 70 pixels between the sides of the frame. It
    # breaks the word "Pumpenstation".
    for strict in (False, True):
        found, broken = text_lines(text, Font("Arial", 12)).wrapped(70, micro=False, strict=strict)
        assert (None if broken else len(found.lines)) == lines


def test_a_hidden_label_with_a_font_does_not_matter() -> None:
    [moved], losses = _moved(_button(label=Label(text="Hidden", font=Font("Arial", 40))))
    assert not moved.label.shown and losses == ()


# Tags


def test_each_tag_keeps_its_plc() -> None:
    line = Device("click", "LINE3", ip="192.0.2.13")
    plcs = (line, Device("click", "PRESS"), Device("click serial", "OLD", station=3), Device(100))
    tags = [Tag(f"T{n}", T.DISCRETE, "C1", plc) for n, plc in enumerate(plcs)]
    new = move_screens(_project(_button(tag="T0"), tags=(*tags, INSIDE)), PANEL_7IN)
    assert list(new.tags.values()) == [*tags, INSIDE]
    said = {loss.name: loss.reason for loss in new.losses if loss.kind == "PLC"}
    settings = "Check its other settings in C-more."
    assert said == {
        "LINE3": f"It is {line} in the new file. {settings}",
        "PRESS": f'It is Device("click", "PRESS") in the new file. It has no IP address. {settings}',
        "OLD": f'It is Device("click serial", "OLD", station=3) in the new file. {settings}',
        "DEV001": "pycmore copies the tags of this PLC only from a CM5 project that has them. Make them there in "
        "C-more, run pycmore pull, and pass its folder as workspace to write_ea9.",
    }


def test_tags_replaces_the_tags_of_all_plcs() -> None:
    old = _project(_button(), tags=(replace(BIT, device=Device(100, "OLD")), WORD, INSIDE))
    given = Tag("BIT", T.DISCRETE, "C77", Device("click"))
    new = move_screens(old, PANEL_7IN, tags=[given])
    assert new.tags == {"INSIDE": INSIDE, "BIT": given}
    assert [loss.reason for loss in new.losses if loss.kind == "Tags"] == [
        "tags= lacks tags that no moved object uses: WORD."
    ]


@windows
def test_write_ea9_writes_the_plcs_of_the_old_project(tmp_path: Path) -> None:
    plcs = (Device("click", "PRESS", ip="192.0.2.10"), Device("click serial", "OLD", station=3))
    tags = [plc.tag(f"{plc.name}_RUN", "C5") for plc in plcs]
    objects = [
        _button(t.tag_name, Rect(9, 40 + 90 * n, 90, 60), t.tag_name) for n, t in enumerate(tags)
    ]
    write_micro(tmp_path / "old.mgp", [Screen(1, "One", tuple(objects), panel=PANEL_EA3_4IN)], tags)
    new = move_screens(read_micro(tmp_path / "old.mgp"), PANEL_7IN)
    write_ea9(tmp_path / "new.eap9", new.screens, new.tags)
    assert read_ea9(tmp_path / "new.eap9").tags == {tag.tag_name: tag for tag in tags}


def test_tags_must_have_every_name_that_a_screen_uses() -> None:
    old = _project(_button(), NumericDisplay("ND", Rect(200, 9, 90, 60), tag="WORD"))
    small = {"bit": Tag("bit", T.DISCRETE, "C1", Device("click"))}
    with pytest.raises(
        ValueError, match="The screens use BIT, WORD, and tags= lacks them. Case counts."
    ):
        move_screens(old, PANEL_7IN, tags=small, allow_loss=True)


def _given(tag: Tag, data_type: TagDataType | None) -> Tag:
    if data_type is None:
        return Tag(tag.tag_name, tag.data_type)
    addresses = {"Float": "DF7", "Signe": "DS7", "BCD_i": "DS7", "Unsig": "DH7"}
    return Tag(tag.tag_name, data_type, addresses[data_type[:5]], Device("click"))


NUMBERS = [T.SIGNED_INT_16, T.UNSIGNED_INT_16, T.BCD_INT_16, T.FLOATING_PT_32]


@pytest.mark.parametrize("now", [*NUMBERS, None])
@pytest.mark.parametrize("was", NUMBERS)
def test_another_kind_of_number_in_tags_is_a_loss(was: Any, now: Any) -> None:
    old = replace(WORD, data_type=was)
    entry = NumericEntry("NE", Rect(9, 9, 200, 60), tag="WORD")
    project = _project(entry, _button(), tags=(old, BIT))
    given = [replace(BIT, device=Device("click")), _given(old, now)]
    if was == now:
        assert not [x for x in move_screens(project, PANEL_7IN, tags=given).losses if not x.note]
        return
    with pytest.raises(MoveError, match="NumericEntry 'NE': Tag 'WORD' was PLC, "):
        move_screens(project, PANEL_7IN, tags=given)
    new = move_screens(project, PANEL_7IN, tags=given, allow_loss=True)
    assert [obj.name for obj in new.screens[0].objects] == ["ST_Page", "PB"]


def test_a_larger_integer_in_tags_is_a_note() -> None:
    given = Tag("WORD", T.SIGNED_INT_32, "DD7", Device("click"))
    moved, [loss] = _moved_with(NumericEntry("NE", Rect(9, 9, 200, 60), tag="WORD"), given)
    assert len(moved) == 1
    assert (loss.kind, loss.name, loss.note) == ("Tag", "WORD", True)
    assert "Signed_int_16. In tags=, it is PLC, Signed_int_32" in loss.reason


SHOWN = Visibility(enabled=True, tag="WORD")


@pytest.mark.parametrize(
    "obj",
    [
        NumericEntry("NE", Rect(9, 9, 200, 60), tag="WORD", total_digits=5),
        NumericDisplay("ND", Rect(9, 9, 200, 60), tag="WORD"),
        StaticText("ST", Rect(9, 9, 90, 30), visibility=SHOWN),
    ],
    ids=lambda obj: obj.name,
)
@pytest.mark.parametrize(
    ("was", "now", "address"),
    [
        (T.SIGNED_INT_32, T.SIGNED_INT_16, "DS7"),
        (T.UNSIGNED_INT_32, T.UNSIGNED_INT_16, "DH7"),
        (T.BCD_INT_32, T.BCD_INT_16, "DS7"),
    ],
)
def test_a_smaller_integer_in_tags_is_a_loss(obj: Any, was: Any, now: Any, address: str) -> None:
    old = _project(obj, tags=(Tag("WORD", was, "DD7", Device("click serial")),))
    given = [Tag("WORD", now, address, Device("click"))]
    with pytest.raises(MoveError, match=f"Tag 'WORD' was PLC, {was}. In tags=, it is PLC, {now}"):
        move_screens(old, PANEL_7IN, tags=given)


def _moved_with(obj: Any, given: Tag) -> tuple[list[Any], list[Loss]]:
    """Return what `_moved` returns, for *obj* alone and with *given* in the argument `tags`."""
    tags = {"WORD": replace(WORD, device=Device("click")), given.tag_name: given}
    old = _project(obj, tags=(WORD, INSIDE))
    new = move_screens(old, PANEL_7IN, tags=tags, allow_loss=True)
    losses = [loss for loss in new.losses if loss.kind not in ("PLC", "Look")]
    return list(new.screens[0].objects[1:]), losses


def test_an_internal_tag_that_tags_makes_a_plc_tag_is_a_loss() -> None:
    given = Tag("INSIDE", T.DISCRETE, "C77", Device("click"))
    moved, [loss] = _moved_with(_button(tag="INSIDE"), given)
    assert moved == [] and not loss.note
    assert "Tag 'INSIDE' was internal, Discrete. In tags=, it is PLC, Discrete." in loss.reason


def test_an_unused_internal_name_in_tags_is_no_loss() -> None:
    given = Tag("INSIDE", T.DISCRETE, "C77", Device("click"))
    moved, losses = _moved_with(StaticText("ST", Rect(9, 9, 90, 30)), given)
    assert len(moved) == 1 and losses == []


def test_a_tag_of_a_condition_counts_too() -> None:
    given = Tag("WORD", T.FLOATING_PT_32, "DF7", Device("click"))
    text = StaticText("ST", Rect(9, 9, 90, 30), visibility=Visibility(enabled=True, tag="WORD"))
    moved, [loss] = _moved_with(text, given)
    assert moved == [] and not loss.note


def test_tags_with_another_data_type_is_a_loss() -> None:
    given = Tag("BIT", T.SIGNED_INT_16, "DS1", Device("click"))
    with pytest.raises(MoveError, match="PushButton 'PB'"):
        move_screens(_project(_button(), tags=(BIT,)), PANEL_7IN, tags=[given])


# Losses


RAW = RawObject(ObjectRecord("TxBarGraph", (5, 5, 50, 50), (Property(0x61F6, "BG"),)))


def test_an_object_that_cannot_move_is_an_error_and_allow_loss_moves_the_rest(
    tmp_path: Path,
) -> None:
    old = _project(RAW, _button())
    with pytest.raises(MoveError, match="allow_loss=True") as error:
        move_screens(old, PANEL_7IN)
    assert [(loss.kind, loss.name) for loss in error.value.losses] == [("BarGraph", "BG")]
    assert "Screen 1, BarGraph 'BG': pycmore cannot move this object." in str(error.value)
    new = move_screens(old, PANEL_7IN, allow_loss=True)
    assert [obj.name for obj in new.screens[0].objects] == ["ST_Page", "PB"]
    # The worst comes first, and a note says that it is one.
    assert [loss.note for loss in new.losses] == [False, True, True]
    assert str(new.losses[1]).startswith("Note: ")
    if sys.platform == "win32":
        write_ea9(tmp_path / "new.eap9", new.screens, new.tags)


@pytest.mark.parametrize(
    ("panel", "other"), [(PANEL_EA3_4IN, PANEL_EA3_6IN), (PANEL_EA3_6IN, PANEL_EA3_4IN)]
)
def test_a_screen_for_another_panel_than_the_project_is_refused(
    panel: PanelSize, other: PanelSize
) -> None:
    project = _project(_button(), panel=panel)
    one, two = project.screens
    assert move_screens(replace(project, screens=(replace(one, panel=panel), two)), PANEL_7IN)
    mixed = replace(project, screens=(one, replace(two, panel=other)))
    with pytest.raises(
        ValueError, match=f"Screen 2 is for a panel of {other.width} x {other.height}"
    ):
        move_screens(mixed, PANEL_7IN)


@pytest.mark.parametrize(
    ("position", "text"),
    [
        (2, "Screen 2 is its background screen"),
        (4, "It may be a password"),
        (9, "It may be a password"),
    ],
)
def test_a_setting_of_the_screen_that_cannot_move_is_a_loss(position: int, text: str) -> None:
    settings = bytearray(page_settings(15))
    settings[position] = 2
    _, [loss] = _moved(settings=bytes(settings))
    assert (loss.kind, loss.name, loss.note) == ("Screen", "One", False)
    assert text in loss.reason


@pytest.mark.skipif(sys.platform != "win32", reason="Jet runs only on Windows")
def test_a_screen_keeps_its_password_groups(tmp_path: Path) -> None:
    old = _project(_button())
    groups = PasswordGroups.MANAGERS | PasswordGroups.GENERAL
    first, second = old.screens
    # The page color goes into a text of the new screen, and not into its settings.
    locked = replace(first, settings=page_settings(80, groups))
    new = move_screens(replace(old, screens=(locked, second)), PANEL_7IN)
    assert not [loss for loss in new.losses if not loss.note]
    write_ea9(tmp_path / "new.eap9", new.screens, new.tags)
    saved = read_ea9(tmp_path / "new.eap9").screens
    assert [each.settings for each in saved] == [page_settings(15, groups), page_settings(15)]


def test_the_count_of_entries_is_no_loss() -> None:
    settings = bytearray(page_settings(15))
    settings[5] = 3
    assert _moved(settings=bytes(settings)) == ([], ())


def test_a_function_that_only_the_file_knows_is_a_loss() -> None:
    # The function key of a panel with keys.
    button = ChangeScreen("CS", Rect(0, 0, 90, 60), screen=2, extra=(Property(0x276D, 1),))
    moved, losses = _moved(button)
    assert moved == []
    assert [(loss.setting, loss.value, loss.note) for loss in losses] == [("0x276d", 1, False)]


@pytest.mark.parametrize("target", TARGETS)
def test_a_button_that_does_not_go_to_a_number_is_a_loss(target: Any) -> None:
    button = ChangeScreen("CS", Rect(0, 0, 90, 60), extra=(Property(_GOTOSCREEN, target),))
    moved, [loss] = _moved(button)
    assert moved == [] and not loss.note
    assert loss.reason == f"{TARGETS[target]} pycmore cannot move such a button."


def test_a_delay_is_a_loss() -> None:
    moved, [loss] = _moved(_button(press_delay_seconds=2.0))
    assert moved == []
    assert (loss.setting, loss.note) == ("press_delay_seconds", False)


@pytest.mark.parametrize(("number", "kept"), [(0, True), (2, False), (3, False)])
def test_a_number_in_octal_or_hexadecimal_is_a_loss(number: int, kept: bool) -> None:
    entry = NumericDisplay(
        "ND", Rect(0, 0, 200, 60), tag="WORD", extra=(Property(_DATATYPE, number),)
    )
    moved, losses = _moved(entry)
    assert bool(moved) == kept == (not losses)


def test_the_number_of_an_unsigned_tag_is_no_loss() -> None:
    item = Property(_DATATYPE, 1)
    entry = NumericDisplay("ND", Rect(0, 0, 200, 60), tag="BARE", extra=(item,))
    moved, losses = _moved(entry)
    assert len(moved) == 1 and losses == ()


def _lacks(obj: Any, setting: str, value: object, reason: str = "No field can hold it.") -> Any:
    """Return *obj* as `read_micro` returns it if the file has a *value* of *setting* that no field holds."""
    return replace(obj, unread=(Unread(setting, value, reason, get_field(obj, setting)),))


def test_a_look_that_cannot_move_is_a_note() -> None:
    [moved], [loss] = _moved(_lacks(_button(), "frame", 5))
    assert moved.frame is Frame.THREE_D_1
    assert (loss.setting, loss.value, loss.note) == ("frame", 5, True)


def test_an_unread_font_gets_a_note_with_its_name_and_the_font_that_the_object_has() -> None:
    reason = "The font is 'Arial Narrow' with the character set 128, and pycmore cannot write it."
    (font,) = (prop.id for prop in StaticText.SETTINGS if prop.path == "content.font")
    text = StaticText("ST", Rect(9, 9, 200, 60), extra=(Property(font, 2),))
    [moved], [loss] = _moved(_lacks(text, "content.font", 2, reason))
    assert moved.content.font == Font("Arial", 15)
    assert (loss.reason, loss.note) == (f"{reason} The object has Arial 15.", True)


@pytest.mark.parametrize("order", [(0, 1, 2), (1, 0, 2), (2, 1, 0), (1, 2), (0, 1), (0,), (2, 2)])
def test_a_loss_belongs_to_its_object_and_not_to_its_name(order: tuple[int, ...]) -> None:
    buttons = [_button(rect=Rect(9 + 100 * n, 9, 90, 60), frame="simple") for n in range(3)]
    buttons[1] = _lacks(buttons[1], "frame", 5)
    buttons[2] = _lacks(buttons[2], "action", 9)
    moved, losses = _moved(*(buttons[n] for n in order))
    # The third button is lost, the second one gets another frame, and the first one keeps its own.
    frames = {0: Frame.SIMPLE, 1: Frame.THREE_D_1}
    assert [obj.frame for obj in moved] == [frames[n] for n in order if n != 2]
    settings = ["action"] * order.count(2) + ["frame"] * order.count(1)
    assert [loss.setting for loss in losses if loss.setting] == settings


@pytest.mark.parametrize("extra", [(), (Property(ACTION, 9),)])
def test_a_setting_that_the_user_gives_a_value_is_no_loss(extra: tuple[Property, ...]) -> None:
    button = replace(_lacks(_button(), "action", 9), extra=extra)
    assert _moved(button)[0] == []
    # Without the value from the file, nobody says what the button does.
    assert _moved(replace(button, extra=()))[0] == []
    [moved], losses = _moved(replace(button, action=ButtonAction.TOGGLE, extra=()))
    assert (moved.action, losses) == (ButtonAction.TOGGLE, ())


def _with_function_keys(obj: ObjectRecord) -> ObjectRecord:
    """Return *obj*, with the style that uses the function keys of the panel if it is `NE Blink`."""
    if obj.name != "NE Blink":
        return obj
    kept = (item for item in obj.properties if item.id != 0x2674)
    return replace(obj, properties=(*kept, Property(0x2674, 1)))


@pytest.fixture(scope="module")
def with_function_keys(tmp_path_factory: pytest.TempPathFactory) -> ScreenProject:
    """The fixture, in which the entry `NE Blink` has a style that no field can hold."""
    project = parse_project(FIXTURE.read_bytes(), MICRO)
    found = tuple(
        replace(screen, objects=tuple(map(_with_function_keys, screen.objects)))
        for screen in project.screens
    )
    path = tmp_path_factory.mktemp("keys") / "keys.mgp"
    path.write_bytes(format_project(replace(project, screens=found), MICRO))
    return read_micro(path)


def _screens_with_the_entry(screen: Screen) -> Iterator[tuple[str, int, tuple[Screen, ...]]]:
    """Yield what a user can do with *screen*, how many entries `NE Blink` it then has, and the screens."""
    objects = screen.objects
    at = next(n for n, obj in enumerate(objects) if obj.name == "NE Blink")
    entry = objects[at]
    assert at > 0 and isinstance(entry, NumericEntry)
    others = (*objects[:at], *objects[at + 1 :])
    lower = replace(entry, rect=replace(entry.rect, y=entry.rect.y + 9))

    def on(*changed: Any) -> tuple[Screen]:
        return (replace(screen, objects=changed),)

    yield "as it was", 1, (screen,)
    yield "one before it removed", 1, on(*objects[1:])
    yield "swapped", 1, on(entry, *objects[1:at], objects[0], *objects[at + 1 :])
    yield "changed", 1, on(*others, lower)
    yield "removed", 0, on(*others)
    yield "a copy on the screen", 2, on(*objects, lower)
    yield "a copy of the screen", 2, (screen, replace(screen, number=90))
    yield "another number of the screen", 1, (replace(screen, number=90),)
    yield "another number and changed", 1, (replace(on(*others, lower)[0], number=90),)
    yield "on another screen", 1, (*on(*others), Screen(90, "Other", (lower,)))
    yield "another name", 1, on(*others, replace(entry, name="Other"))
    yield "pickled", 1, pickle.loads(pickle.dumps((screen,)))
    yield "the style chosen", 0, on(*others, replace(entry, object_style=EntryStyle.KEYPAD))
    built = NumericEntry(entry.name, entry.rect, tag=entry.tag, range=entry.range)
    yield "built from scratch", 0, on(*others, built)


@windows
def test_an_object_keeps_its_loss_whatever_the_user_does(with_function_keys: ScreenProject) -> None:
    old = with_function_keys
    (screen,) = (s for s in old.screens if "NE Blink" in [obj.name for obj in s.objects])
    rest = tuple(s for s in old.screens if s is not screen)
    for case, count, screens in _screens_with_the_entry(screen):
        project = replace(old, screens=(*rest, *screens))
        new = move_screens(project, PANEL_7IN, allow_loss=True)
        lost = [loss for loss in new.losses if not loss.note]
        # A button for a screen whose number changed is lost too.
        assert [loss.setting for loss in lost if loss.setting] == ["object_style"] * count, case
        name = "Other" if case == "another name" else "NE Blink"
        assert [loss.name for loss in lost if loss.setting] == [name] * count, case
        before, after = (sum(len(s.objects) for s in p.screens) for p in (project, new))
        assert after == before - len(lost) + len(new.screens), case  # Each screen has a page.
        if count:
            with pytest.raises(MoveError, match="object_style is 1"):
                move_screens(project, PANEL_7IN)


@windows
def test_a_screen_with_another_number_keeps_its_losses(with_function_keys: ScreenProject) -> None:
    """The losses of the project name the old number, or the user removed them."""
    old = with_function_keys
    (screen,) = (s for s in old.screens if "NE Blink" in [obj.name for obj in s.objects])
    changed = replace(old, screens=(replace(screen, number=90),), losses=())
    with pytest.raises(MoveError, match="Screen 90, NumericEntry 'NE Blink': object_style is 1"):
        move_screens(changed, PANEL_7IN)


def test_a_field_that_cannot_move_and_is_no_look_is_a_loss() -> None:
    moved, [loss] = _moved(_lacks(_button(), "action", 9))
    assert moved == []
    assert (loss.setting, loss.value, loss.note) == ("action", 9, False)


@pytest.mark.parametrize(
    ("number", "text", "reason"),
    [
        (0, "Filling", "C-more numbers messages from 1."),
        (1000, "Filling", "C-more refuses a MsgID above 999."),
        (2, "a" * 201, "String1 has 201 characters."),
    ],
)
def test_move_reports_the_message_check(number: int, text: str, reason: str) -> None:
    one = MicroMessage(1, "Full")
    old = replace(_project(tags=()), messages={number: MicroMessage(number, text), 1: one})
    with pytest.raises(MoveError) as caught:
        move_screens(old, PANEL_7IN)
    [loss] = caught.value.losses
    assert (loss.kind, loss.name) == ("Message", str(number))
    assert reason in loss.reason
    moved = move_screens(old, PANEL_7IN, allow_loss=True)
    assert moved.messages == {1: one}
    assert caught.value.losses[0] in moved.losses


def test_a_message_with_the_stored_value_of_a_tag_moves() -> None:
    # C-more stores a value in a text with the control characters U+0007, U+000B and U+001B.
    stored = MicroMessage(12, "Level \x073208<Int>0\x1b\x0b2\x0b10015\x0b0\x0b0\x0b")
    old = replace(_project(tags=()), messages={12: stored})
    assert move_screens(old, PANEL_7IN).messages == {12: stored}


def test_the_losses_of_the_project() -> None:
    def lost(kind: str, name: str) -> Loss:
        return Loss(None, kind, name, "Reason.")

    names = [("Panel", "EA3"), ("PLC", "x"), ("Section", "7"), ("Table", "Message"), ("Tag", "W.1")]
    _, losses = _moved(losses=tuple(lost(*pair) for pair in names))
    assert [(loss.kind, loss.note) for loss in losses] == [
        ("Table", False),
        ("Tag", False),
        ("Section", True),
    ]
    assert "A function may be missing." in losses[2].reason


def test_a_tag_that_read_micro_could_not_read_can_come_from_tags() -> None:
    lost = (
        Loss(None, "Tag", "WORD.1", "A bit."),
        Loss(None, "Tag", "BIT", "The name is there twice."),
    )
    old = _project(losses=lost)
    given = [BIT, WORD, BARE, Tag("WORD.1", T.DISCRETE, "C9", Device("click serial"))]
    new = move_screens(old, PANEL_7IN, tags=given, allow_loss=True)
    # Nobody knows which of the two tags with one name an object used.
    assert [loss.name for loss in new.losses if not loss.note] == ["BIT"]


def test_a_group_and_the_tab_index_are_notes() -> None:
    lost = (Loss(1, "Group", "G", "Its objects stay."), Loss(1, "Controls", None, "Reason."))
    [_], losses = _moved(_button(), losses=lost)
    assert [(loss.kind, loss.note) for loss in losses] == [("Group", True), ("Screen", True)]


def test_two_objects_with_one_name_get_two_names(tmp_path: Path) -> None:
    objects = [_button("ST_Page"), _button("pb"), _button("PB")]
    new = move_screens(_project(*objects), PANEL_7IN)
    names = [str(obj.name) for obj in new.screens[0].objects]
    assert len({name.casefold() for name in names}) == 4
    assert names[1:3] == ["ST_Page", "pb"]
    assert [loss.name for loss in new.losses if loss.kind == "PushButton"] == ["PB"]
    if sys.platform == "win32":
        write_ea9(tmp_path / "new.eap9", new.screens, new.tags)


def test_a_tag_that_the_project_lacks_is_a_loss() -> None:
    moved, [loss] = _moved(_button(tag="NOBODY"))
    assert moved == [] and "NOBODY" in loss.reason and not loss.note


@pytest.mark.parametrize("obj", [_button(tag=None), ChangeScreen("CS", Rect(0, 0, 90, 60))])
def test_a_button_without_its_tag_or_screen_is_a_loss(obj: StyledObject) -> None:
    moved, [loss] = _moved(obj)
    assert moved == [] and not loss.note


# What it refuses


def test_portrait_screens_are_refused() -> None:
    portrait = PanelSize(272, 480, micro=True, small=True)
    with pytest.raises(ValueError, match="portrait, and the panel is landscape"):
        move_screens(_project(panel=portrait), PANEL_7IN, fit="stretch", allow_loss=True)
    with pytest.raises(ValueError, match="landscape, and the panel is portrait"):
        move_screens(_project(), PANEL_7IN.portrait, fit="stretch", allow_loss=True)


def test_portrait_screens_move_to_a_panel_in_portrait() -> None:
    obj = StaticText("ST", Rect(162, 420, 110, 60), content=Caption("Text", font=Font("Arial", 9)))
    old = replace(_project(obj), panel=PANEL_EA3_4IN.portrait)
    new = move_screens(old, PANEL_7IN.portrait)
    page, moved = (o.rect for o in new.screens[0].objects if isinstance(o, StyledObject))
    assert page == Rect(0, 0, 480, 800)
    # 480 / 272 is more than 800 / 480, so the height decides, and the rest is on both sides.
    left = (480 - 272 * 800 / 480) / 2
    edges = [left + 162 * 800 / 480, 700, left + 272 * 800 / 480, 800]
    assert [moved.x, moved.y, moved.right, moved.bottom] == pytest.approx(edges, abs=1)
    assert {screen.panel for screen in new.screens} == {PANEL_7IN.portrait}


@pytest.mark.parametrize("size", [(1280, 720), (640, 480)])
def test_a_converted_rhmi_project_can_have_another_size(size: tuple[int, int]) -> None:
    assert move_screens(_project(), PanelSize(*size)).panel == PanelSize(*size)


@pytest.mark.parametrize(
    "panel", [PANEL_EA3_4IN, PanelSize(1000, 600), "PANEL_7IN", (800, 480), None]
)
def test_a_panel_that_is_no_cm5_or_ea9_panel_is_refused(panel: Any) -> None:
    with pytest.raises(ValueError, match="Pass a CM5 or an EA9 panel, such as PANEL_7IN"):
        move_screens(_project(), panel)


def test_a_screen_for_a_panel_of_the_same_size_keeps_its_places() -> None:
    old = _project()
    new = move_screens(old, PANEL_4IN)
    assert new.panel == PANEL_4IN
    (page, *places), before = (
        [obj.rect for obj in project.screens[0].objects if isinstance(obj, StyledObject)]
        for project in (new, old)
    )
    assert (page.width, page.height) == (480, 272)
    assert len(before) == len(old.screens[0].objects)
    assert places == before


@pytest.mark.parametrize("size", [(800, 480), (128, 64), (320, 240)])
def test_only_a_color_panel_of_the_ea3_series_moves(size: tuple[int, int]) -> None:
    old = _project(panel=PanelSize(*size, micro=True), model=None)
    with pytest.raises(
        ValueError, match=f"for an EA3-T4CL,.* another panel, {size[0]} x {size[1]}"
    ):
        move_screens(old, PANEL_7IN, allow_loss=True)


def test_the_color_panels_are_those_of_the_ea3_series() -> None:
    sizes = {name: PANELS[number] for number, name in COLOR_PANELS.items() if not number % 2}
    large = (800, 600)
    expected = {
        "EA3-T4CL": (480, 272),
        "EA3-T6CL": (320, 240),
        "EA3-T8CL": large,
        "EA3-T10CL": large,
    }
    assert sizes == expected
    assert all(COLOR_PANELS[number + 1] == COLOR_PANELS[number] for number in (12, 14, 16, 20))


# The types 16, 8 and 4 are an EA3-T6CL, an EA1-T6CL and the monochrome EA1-S6ML. All have 320 x 240 pixels.
@windows
@pytest.mark.parametrize(("panel_type", "model"), [(16, "EA3-T6CL"), (8, None), (4, None)])
def test_read_micro_says_which_color_panel_it_is(
    tmp_path: Path, panel_type: int, model: str | None
) -> None:
    file = parse_container(FIXTURE.read_bytes(), MICRO)
    first = bytearray(file.sections[0] or b"")
    first[PANEL_TYPE_AT : PANEL_TYPE_AT + 2] = panel_type.to_bytes(2, "little")
    path = tmp_path / "other.mgp"
    path.write_bytes(
        format_container(replace(file, sections=(bytes(first), *file.sections[1:])), MICRO)
    )
    assert read_micro(path).model == model


def test_another_fit_is_refused() -> None:
    wrong: Any = "fill"
    with pytest.raises(ValueError, match="fit is 'fill'. Pass 'keep' or 'stretch'"):
        move_screens(_project(), PANEL_7IN, fit=wrong)


def test_a_larger_old_panel_gets_a_note() -> None:
    new = move_screens(_project(panel=PanelSize(800, 600, micro=True)), PANEL_7IN)
    assert [loss.reason for loss in new.losses if loss.kind == "Panel"] == [
        "Everything gets smaller, to 80% of its size."
    ]


# The EA9 panels


@pytest.mark.parametrize("name", EA9_PANELS)
def test_every_ea9_panel_is_accepted_in_both_directions(name: str) -> None:
    size = EA9_PANELS[name]
    assert move_screens(_project(), size).panel == size
    old = _project(panel=PANEL_EA3_4IN.portrait)
    assert move_screens(old, size.portrait).panel == size.portrait
    with pytest.raises(ValueError, match="portrait, and the panel is landscape"):
        move_screens(old, size)


@windows
def test_moved_screens_keep_a_size_that_no_cm5_has_in_the_file(tmp_path: Path) -> None:
    text = StaticText("ST", Rect(0, 0, 480, 272), content=Caption("Text", font=Font("Arial", 14)))
    new = move_screens(_project(_button(), text), PANEL_EA9_10IN)
    write_ea9(tmp_path / "new.eap9", new.screens, new.tags)
    read = read_ea9(tmp_path / "new.eap9")
    assert read.panel == new.panel == PANEL_EA9_10IN
    page, button, moved = (o for o in read.screens[0].objects if isinstance(o, StyledObject))
    # The factor is 800 / 480. The screen is 453 pixels high, and the rest is above and below it.
    assert page.rect == Rect(0, 0, 800, 600)
    assert (moved.rect.x, moved.rect.width) == (0, 800)
    assert (moved.rect.y, moved.rect.bottom) == pytest.approx((73, 527), abs=1)
    assert (button.rect.width, button.rect.height) == (150, 100)
    assert get_field(moved, "content.font").size == 23


SMALL_TEXTS = (
    _button(
        on=Caption("START", font=Font("Arial", 12)), off=Caption("STOP", font=Font("Arial", 12))
    ),
    StaticText("Low", Rect(200, 100, 120, 40), content=Caption("Low", font=Font("Arial", 9))),
    StaticText("High", Rect(200, 150, 200, 60), content=Caption("High", font=Font("Arial", 24))),
    # Nobody sees the small font of these two.
    StaticText("Blank", Rect(200, 220, 120, 40), content=Caption(" ", font=Font("Arial", 9))),
    _button(
        "Hidden",
        Rect(10, 200, 90, 60),
        on=Caption("ON", font=Font("Arial", 24)),
        off=Caption("OFF", font=Font("Arial", 24)),
        label=Label(shown=False, text="L", font=Font("Arial", 6)),
    ),
)


def test_a_note_names_the_texts_that_a_smaller_panel_makes_too_small() -> None:
    new = move_screens(_project(*SMALL_TEXTS), PANEL_EA9_6IN)
    [found] = [loss for loss in new.losses if loss.kind == "Screen"]
    assert (found.screen, found.name, found.note) == (1, "One", True)
    assert found.reason.startswith(
        "2 of its objects have a text below 12 points. The smallest is that of 'Low', with 6 points."
    )


@pytest.mark.parametrize(
    ("old", "model"), [(PANEL_EA3_6IN, "EA3-T6CL"), (PanelSize(240, 160, micro=True), "EA3-T4CL")]
)
def test_a_small_text_gets_no_note_if_the_panel_does_not_shrink_it(
    old: PanelSize, model: str
) -> None:
    low = StaticText("Low", Rect(10, 10, 120, 40), content=Caption("Low", font=Font("Arial", 7)))
    new = move_screens(_project(low, panel=old, model=model), PANEL_EA9_6IN)
    assert [loss for loss in new.losses if loss.kind == "Screen"] == []


@pytest.mark.parametrize("name", ["GraphicIndicatorLight", "MultiStateBitmap", "ScreenSelector"])
def test_types_that_have_no_frame_if_the_file_names_none(name: str) -> None:
    """For these types, EA1-PGM leaves out a frame that is "none". For the others, it leaves out "default"."""
    assert micro_defaults(CLASSES[name](name, PLACE))["frame"] == Frame.NONE


@windows
def test_a_picture_from_the_dialog_reads_writes_and_moves(tmp_path: Path) -> None:
    """The dialog of EA1-PGM made the second object, with Bit Number and with sizes that EA1-PGM changes later."""
    old = read_micro(FIXTURE.with_name("states.mgp"))
    ours, dialog = (each for each in old.screens[0].objects if isinstance(each, MultiStateBitmap))
    assert old.losses == ()
    assert (ours.values, dialog.values) == ((0, 1, 2, 3), (0, 1, 2, 4))
    write_micro(tmp_path / "new.mgp", old.screens, old.tags)
    project = parse_project((tmp_path / "new.mgp").read_bytes(), MICRO)
    pictures = [r for r in project.screens[0].objects if r.type_name == "MultiStateBitmap"]
    assert len(pictures) == 2
    for record in pictures:
        has = {item.id: item.value for item in record.properties}
        assert (has[0x26A2], has[0xB2D8]) == (1, ((0, 0), (1, 0), (2, 0), (3, 0)))
    new = move_screens(old, PANEL_7IN)
    assert [loss for loss in new.losses if not loss.note] == []
    moved = [each for each in new.screens[0].objects if isinstance(each, MultiStateBitmap)]
    assert [each.values for each in moved] == [(0, 1, 2, 3), (0, 1, 2, 4)]


@windows
def test_an_old_entry_with_a_display_tag_moves_without_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    whole, floating = Tag("N", T.UNSIGNED_INT_16), Tag("Shown", T.FLOATING_PT_32)
    entry = NumericEntry(
        "N", Rect(10, 10, 120, 60), tag="N", use_display_tag=True, display_tag="Shown"
    )
    with monkeypatch.context() as patch:
        # pycmore 0.4.0 wrote such an entry, with the data type of the display tag.
        patch.setattr(micro, "refusals", lambda *_, **__: iter(()))
        write_micro(tmp_path / "old.mgp", [micro_screen(1, "Main", (entry,))], [whole, floating])
    old = read_micro(tmp_path / "old.mgp")
    assert {loss.setting for loss in old.losses} == {"use_display_tag", "display_tag", "DATATYPE"}
    assert all(loss.note for loss in old.losses)
    new = move_screens(old, PANEL_7IN)
    (moved,) = [o for o in new.screens[0].objects if isinstance(o, NumericEntry)]
    assert (moved.tag, moved.use_display_tag, moved.display_tag, moved.extra) == (
        "N",
        False,
        None,
        (),
    )
    # The entry that `read_micro` returns is right for a C-more Micro too.
    write_micro(tmp_path / "again.mgp", old.screens, old.tags.values())
    assert read_micro(tmp_path / "again.mgp").losses == ()


def test_a_state_that_a_bcd_tag_does_not_show_after_the_move_is_a_note() -> None:
    pictures = (_picture(), _picture(), _picture())
    states = MultiStateBitmap(
        "MSB",
        Rect(10, 10, 60, 60),
        tag="N",
        pictures=pictures,
        values=(1, 60, 96),
        keep_ratio=(True,) * 3,
        stretch=(True,) * 3,
        back_colors=(NO_COLOR,) * 3,
        micro=True,
    )
    for data_type, noted in ((T.BCD_INT_16, True), (T.UNSIGNED_INT_16, False)):
        _, losses = _moved(states, tags=(Tag("N", data_type),))
        found = [loss for loss in losses if "BCD" in loss.reason]
        assert len(found) == noted
        assert all(loss.note and "shows the state 96 for 60" in loss.reason for loss in found)


def test_an_object_that_is_too_low_for_an_ea9_panel_after_the_move_is_a_note() -> None:
    low = StaticText("ST", Rect(10, 10, 200, 17), content=Caption("Pump", font=Font("Arial", 10)))
    empty = "In the simulator of the EA9 editor, such an object can be empty."
    for panel, noted in ((PANEL_EA9_6IN, True), (PANEL_4IN, False)):
        _, losses = _moved(low, to=panel, tags=())
        found = [loss for loss in losses if empty in loss.reason]
        assert len(found) == noted, losses
        assert all(loss.note and loss.reason.startswith("It is ") for loss in found)
