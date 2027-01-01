"""Live tests of `move_screens` with EA1-PGM 4.51 and C-more 9.03.

    PYCMORE_LIVE=1 uv run pytest tests/test_micro_move_live.py

The first test shows that EA1-PGM leaves out the values that `move_screens` takes for a missing setting. It
runs for one panel of each size.

In the second test, EA1-PGM opens and saves the project of `SCREENS`. The test reads the file, moves the
screens, writes them and imports them into a copy of fixture.cmpv. Then it compares the tags, their uses and the
objects in C-more with the project that `SCREENS` describes.

`micro_left.png` and `micro_right.png` show the two halves of the first screen in EA1-PGM, because a picture
shows only the left 240 pixels. `shots` has the pictures of C-more. The tests take about three minutes.
"""

from __future__ import annotations

import shutil
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9._container import MICRO, format_container, parse_container
from pycmore.ea9._fonts import Font
from pycmore.ea9._images import Picture
from pycmore.ea9._micro import (
    COLOR_PANELS,
    PANEL_TYPE,
    PANEL_TYPE_AT,
    TYPES,
    micro_defaults,
    page_settings,
)
from pycmore.ea9._object import ProjectContents, get_field, with_fields
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import Alignment, FillEffect, Frame, Justify
from pycmore.ea9.build import PANEL_7IN
from pycmore.ea9.cmpv import convert_ea9
from pycmore.ea9.kinds import CLASSES
from pycmore.ea9.kinds.meters import NeedleStyle
from pycmore.ea9.kinds.recipe_buttons import RecipeType
from pycmore.ea9.kinds.screen_buttons import ScreenListType
from pycmore.ea9.kinds.shapes import Line, Rectangle
from pycmore.ea9.micro import read_micro, write_micro
from pycmore.ea9.move import move_screens
from pycmore.ea9.objects import (
    Caption,
    ChangeScreen,
    IndicatorLight,
    Label,
    NumericDisplay,
    NumericEntry,
    PushButton,
    Range,
    Screen,
    StaticText,
    StyledObject,
    ValueStyle,
)
from pycmore.ea9.project import write_ea9
from pycmore.tags import Device, Tag, TagDataType
from tests.micro_candidates import micro_screen
from tests.test_cli_live import cli
from tests.test_cmore_runner import FIXTURES, cd, cr
from tests.test_ea9_project_live import object_problems, project_rows, read_screen, tag_row, uses_of

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

import import_screens  # noqa: E402

pytestmark = pytest.mark.cmore

# C-more 9.03 leaves out a setting that has one of these values, its defaults. `tests/test_ea9_project_live.py`
# shows that it keeps other values of these settings.
LEFT_OUT = {
    "frame": Frame.DEFAULT,
    "alignment": Alignment.CENTER,
    "back_effect": FillEffect.SOLID,
    "justify": Justify.LEADING_SPACES,
    "fractional_digits": 0,
    "sides": 8,
    "corner": 0,
    "line_style": 0,
    "turn": 0,
    "angle": 0,
}
ON_COLOR = 0xFFF & next(p.id for p in IndicatorLight.SETTINGS if p.path == "on.back_color")

T = TagDataType
TAGS = [
    Tag("MOVE PUMP RUN", T.DISCRETE, "C401", Device("click serial")),
    Tag("MOVE PUMP START", T.DISCRETE, "C402", Device("click serial")),
    Tag("MOVE PUMP STOP", T.DISCRETE, "C403", Device("click serial")),
    Tag("MOVE LEVEL", T.SIGNED_INT_16, "DS401", Device("click serial")),
    Tag("MOVE SETPOINT", T.SIGNED_INT_16, "DS402", Device("click serial")),
    Tag("MOVE LAMP TEST", T.DISCRETE),
]
# The types that need a Discrete tag.
BITS = {"PushButton", "IndicatorButton", "IndicatorLight"}
BITS |= {"GraphicIndicatorLight", "DynamicBitmap", "BitmapButton"}
PICTURE = Picture(8, 8, bytes((200, 40, 40)) * 64)
PLAIN, LARGE = Font("Arial", 12), Font("Arial", 16, bold=True)


def _caption(text: str, color: int, back: int, font: Font = LARGE) -> Caption:
    return Caption(text, text_color=color, back_color=back, font=font)


def _label(text: str) -> Label:
    return Label(shown=True, text=text, font=Font("Arial", 10))


# No object of the first screen crosses column 240, so that two pictures show all of it. The start button, the
# lamp and the display leave their frame to the default of EA1-PGM.
SCREENS = [
    micro_screen(
        401,
        "Pump",
        (
            StaticText("Title", Rect(0, 0, 240, 34), frame=0, content=_caption("Pump 3", 15, 53)),
            StaticText(
                "Line name", Rect(240, 0, 240, 34), frame=0, content=_caption("Tank line", 15, 53)
            ),
            IndicatorLight(
                "Running",
                Rect(12, 46, 104, 84),
                tag="MOVE PUMP RUN",
                on=_caption("RUNNING", 0, 32, PLAIN),
                off=_caption("STOPPED", 0, 12, PLAIN),
            ),
            NumericDisplay(
                "Level",
                Rect(124, 46, 104, 84),
                tag="MOVE LEVEL",
                value=ValueStyle(font=LARGE, back_color=15),
                total_digits=5,
                label=_label("Level"),
            ),
            Line("Rule", Rect(12, 142, 216, 1), line_width=2, line_color=53),
            PushButton(
                "Start",
                Rect(12, 156, 104, 100),
                tag="MOVE PUMP START",
                on=_caption("Start", 15, 34),
                off=_caption("Start", 15, 34),
            ),
            PushButton(
                "Stop",
                Rect(124, 156, 104, 100),
                tag="MOVE PUMP STOP",
                on=_caption("Stop", 15, 17),
                off=_caption("Stop", 15, 17),
            ),
            NumericEntry(
                "Setpoint",
                Rect(252, 46, 104, 84),
                tag="MOVE SETPOINT",
                value=ValueStyle(font=LARGE, back_color=83),
                total_digits=4,
                range=Range(enabled=True, minimum=10, maximum=1500),
                label=_label("Setpoint"),
            ),
            Rectangle("Box", Rect(364, 46, 104, 84), line_width=2, line_color=53, on_color=94),
            Line("Second rule", Rect(252, 142, 216, 1), line_width=2, line_color=53),
            PushButton(
                "Lamp test",
                Rect(252, 156, 104, 100),
                frame="simple",
                tag="MOVE LAMP TEST",
                on=_caption("Lamp\ntest", 0, 12, PLAIN),
                off=_caption("Lamp\ntest", 0, 12, PLAIN),
            ),
            ChangeScreen(
                "Go",
                Rect(364, 156, 104, 100),
                screen=402,
                content=_caption("Service", 0, 12, PLAIN),
            ),
        ),
        settings=page_settings(103),
    ),
    micro_screen(
        402,
        "Service",
        (
            ChangeScreen(
                "Back", Rect(12, 200, 104, 60), screen=401, content=_caption("Pump", 0, 12)
            ),
        ),
    ),
]


def _changed(obj: StyledObject, found: dict[str, Any], problems: list[str]) -> list[str]:
    """Return those of *problems* that are not a default that C-more left out."""
    kept = []
    for problem in problems:
        path = problem.removeprefix(f"{obj.name}: ").partition(" is ")[0]
        left_out = " is None, not " in problem
        if path == "on.back_color" and ON_COLOR not in found["values"]:
            left_out = get_field(obj, path) == 32
        elif left_out:
            left_out = get_field(obj, path) == LEFT_OUT.get(path.rpartition(".")[2], object())
        if not left_out:
            kept.append(problem)
    return kept


def _save_in_ea1_pgm(
    tmp_path: Path,
    screens: list[Screen],
    name: str,
    panel_type: int = PANEL_TYPE,
    more: tuple[Tag, ...] = (),
) -> Path:
    """Return the file that EA1-PGM saves, and put its picture at *name*.png."""
    project, out = tmp_path / f"{name}.mgp", tmp_path / name
    write_micro(project, screens, [*TAGS, *more])
    _for_panel(project, panel_type)
    result = cr.open_project(project, out, save_as="saved.mgp", record=True, editor=cd.MICRO)
    assert result["status"] == "ok", result["error"]
    assert result["changed_outside"]["files"] == []
    pictures = (out / "record").glob("04_open_done_*.png")
    window = max(pictures, key=lambda path: path.stat().st_size)
    shutil.copyfile(window, tmp_path / f"{name}.png")
    return out / "saved.mgp"


def _for_panel(path: Path, panel_type: int) -> None:
    """Change the project at *path* to the panel *panel_type*."""
    file = parse_container(path.read_bytes(), MICRO)
    first = bytearray(file.sections[0] or b"")
    first[PANEL_TYPE_AT : PANEL_TYPE_AT + 2] = panel_type.to_bytes(2, "little")
    file = replace(file, sections=(bytes(first), *file.sections[1:]))
    path.write_bytes(format_container(file, MICRO))


# One panel of each size: EA3-T4CL, EA3-T6CL and EA3-T10CL.
@pytest.mark.parametrize("panel_type", [20, 16, 14])
def test_ea1_pgm_leaves_out_the_defaults(tmp_path: Path, panel_type: int) -> None:
    written, objects = {}, []
    for n, name in enumerate(TYPES):
        obj = CLASSES[name](name, Rect(4 + 78 * (n % 6), 4 + 78 * (n // 6), 72, 72))
        # A label can be an object of its own, such as that of the brightness.
        settings = [prop for prop in obj.SETTINGS if prop.id not in TYPES[name].apart]
        accepted = {prop.path for prop in settings if TYPES[name].accepts(prop.id)}
        needs: dict[str, Any] = {p: True for p in accepted if p.endswith((".enabled", ".shown"))}
        bit = name in BITS
        text = name in ("TextEntry", "DynamicText")
        tags = {"tag": "MOVE PUMP RUN" if bit else "MOVE LEVEL", "visibility.tag": "MOVE LEVEL"}
        others: dict[str, Any] = {"screen": 402, "texts": ("Off", "Hand", "Auto")}
        others |= {"lamp": "MOVE PUMP RUN", "read_tag": "MOVE COUNT", "button_count": 2}
        others |= {"on_texts": ("1", "2"), "off_texts": ("1", "2")}
        others |= dict.fromkeys(("picture", "on.picture", "off.picture"), PICTURE)
        others["all_screens"] = True
        if name == "RadioButton":
            others["tags"] = ("MOVE LEVEL",)
        elif name == "MultiStateBitmap":
            others |= {"pictures": (PICTURE,) * 2, "values": (1, 2), "back_colors": (12, 12)}
            others |= dict.fromkeys(("keep_ratio", "stretch"), (False, False))
        elif name == "ScreenSelector":
            others |= {"object_type": ScreenListType.POPUP, "content.text": "Screens"}
        elif name == "LineTrendGraph":
            others |= {"tags": ("MOVE LEVEL",), "range.minimum": 0, "range.maximum": 100}
            # The class has the values of a CM5 for these four.
            needs |= {"points": 10, "stored_points": None, "times": False, "buttons.scroll": False}
        elif name == "Recipe":
            others |= {"tags": ("MOVE LEVEL",), "numbers": (5.0,), "texts": None}
            others["data_types"] = (RecipeType.SIGNED,)
        else:
            others["tags"] = (None, "MOVE PUMP START", "MOVE PUMP STOP")
        needs |= {path: value for path, value in {**tags, **others}.items() if path in accepted}
        if name == "IncDecValue":
            # C-more Micro uses only read_tag, and both must be equal.
            needs["write_tag"] = "MOVE COUNT"
        if name == "NumericEntry":
            needs["tag"] = "MOVE COUNT"  # It holds 65535, the default of the highest limit.
        if text:
            needs["tag"] = "MOVE NOTE"
        if name in ("BarMeter", "AnalogMeter"):
            # They show no digits on a C-more Micro. A gauge needs the edges of its bands, and a bar its target.
            needs["display.shown"] = False
            if name == "BarMeter":
                needs["target.value"] = 50
            if name == "AnalogMeter":
                needs["needle_style"] = NeedleStyle.THIN_LINE
            edges = {"low_low": 10, "low": 20, "high": 80, "high_high": 90}
            needs |= {
                f"{band}.value": edge for band, edge in edges.items() if f"{band}.value" in accepted
            }
        obj = with_fields(obj, needs)
        defaults = {
            path: value
            for path, value in micro_defaults(obj).items()
            if value is not None and path in accepted
        }
        written[name] = defaults
        # The text of a tag shows only in a KOYO font.
        koyo = text or name == "AdjustContrast"
        font = {"value.font": Font("KOYO8x16LO", 12)} if koyo else {}
        objects.append(with_fields(obj, defaults | font))
    screens = [micro_screen(401, "Plain", tuple(objects)), micro_screen(402, "Other")]
    count = Tag("MOVE COUNT", T.UNSIGNED_INT_16)  # It holds 65535, the default of the maximum.
    note = Tag("MOVE NOTE", T.ASCII_STRING, data_count=8)
    saved = read_micro(_save_in_ea1_pgm(tmp_path, screens, "defaults", panel_type, (count, note)))
    assert saved.model == COLOR_PANELS[panel_type]
    # EA1-PGM adds these two to an object that lacks them, and `read_micro` fills in the other two.
    added = ("font", "corner", "range.minimum", "total_digits")
    # EA1-PGM writes these for a bar and a gauge, also with their defaults.
    bands = ("low_low", "low", "high", "high_high")
    always = {
        ("BarMeter", "range.maximum"),
        ("BarMeter", "target.color"),
        ("AnalogMeter", "range.maximum"),
        ("AnalogMeter", "frame"),
    }
    always |= {("AnalogMeter", f"{band}.source") for band in bands}
    kept = []
    for obj in saved.screens[0].objects:
        assert isinstance(obj, StyledObject)
        # `read_micro` fills in these too, so the field does not say whether the file has the setting.
        defaults = {key & 0xFFF for key in TYPES[type(obj).__name__].defaults}
        filled = {prop.path for prop in obj.SETTINGS if prop.id & 0xFFF in defaults}
        for path in written[type(obj).__name__]:
            if path.endswith(added) or (type(obj).__name__, path) in always or path in filled:
                continue
            if (value := get_field(obj, path)) is not None:
                kept.append((obj.name, path, value))
    assert kept == []


def test_c_more_imports_the_moved_screens(tmp_path: Path) -> None:
    saved = _save_in_ea1_pgm(tmp_path, SCREENS, "micro_left")
    right = tuple(
        replace(obj, rect=replace(obj.rect, x=obj.rect.x - 240))
        for obj in SCREENS[0].objects
        if isinstance(obj, StyledObject) and obj.rect.x >= 240
    )
    _save_in_ea1_pgm(tmp_path, [replace(SCREENS[0], objects=right), SCREENS[1]], "micro_right")

    old = read_micro(saved)
    assert move_screens(old, PANEL_7IN).tags == {tag.tag_name: tag for tag in TAGS}
    # The CLICK of the CM5 project is on Ethernet.
    moved = [tag if tag.is_internal else replace(tag, device=Device("click")) for tag in TAGS]
    new = move_screens(old, PANEL_7IN, tags=moved)
    assert [loss.kind for loss in new.losses] == ["PLC", "Look"]
    screens, tags = list(new.screens), list(new.tags.values())
    assert new.tags == {tag.tag_name: tag for tag in moved}

    source, converted = tmp_path / "moved.eap9", tmp_path / "moved.cmpv"
    write_ea9(source, screens, tags)
    target = tmp_path / "target.cmpv"
    shutil.copyfile(FIXTURES / "fixture.cmpv", target)
    out = tmp_path / "out"
    out.mkdir()
    owner = "live test of move_screens"
    with cd.CmoreLock(cd.default_lock_path(), owner) as lock:
        with cd.StartTurn(lock.path):
            convert_ea9(source, converted, timeout=cr.STEP_TIMEOUT)
        with cd.cmore_session(owner, held=lock) as (desktop, pid):
            s = cr.Session(desktop, pid, out, cr.Settings())
            s.start()
            s.open(target)
            import_screens.import_screens(s, converted, True)
            rows, by_id = project_rows(desktop, pid, out / "tables.json")
            assert desktop.temp_folder is not None
            code, shots = cli(desktop, "screenshot", "--all", str(out / "shots"), "--pid", str(pid))
            # C-more writes the file of an imported screen when it saves the project.
            s.save_as(out / "imported.cmpv")
            files = {p.name: p.read_bytes() for p in desktop.temp_folder.rglob("Scr*.kescr")}
            s.close()

    names = {tag.tag_name for tag in TAGS}
    expected = [tag_row(tag, uses_of(screens, tag.tag_name)) for tag in tags]
    assert sorted(row for row in rows if row[0] in names) == sorted(expected)
    assert all(row[-1] == 1 for row in expected)
    assert code == 0, shots
    problems = []
    contents = ProjectContents(new.tags, {screen.number for screen in screens})
    for screen in screens:
        number, found = read_screen(files[f"Scr{screen.number}.kescr"])
        assert (number, len(found)) == (screen.number, len(screen.objects))
        for obj, item in zip(screen.objects, found, strict=True):
            assert isinstance(obj, StyledObject)
            fitted = obj.fitted(contents)
            problems += _changed(fitted, item, object_problems(fitted, item, by_id))
            # C-more keeps the color 12 for on, so 32 is the default that it leaves out.
            if obj.name in ("Running", "Lamp test"):
                assert (ON_COLOR in item["values"]) == (obj.name == "Lamp test")
    assert problems == []
