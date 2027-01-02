"""`write_script` writes a script that makes the screens of a C-more Micro project or an EA9 project."""

import ast
import contextlib
import os
import re
import runpy
import sys
import warnings
from collections import Counter
from collections.abc import Iterator, Mapping
from dataclasses import fields, replace
from functools import cache
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pytest

from pycmore import Tag, TagDataType, screens
from pycmore.ea9 import _images, _script, micro
from pycmore.ea9 import objects as ea9_objects
from pycmore.ea9._ea9_defaults import ea9_defaults
from pycmore.ea9._fonts import EA9_FONTS, stored_font
from pycmore.ea9._images import Picture, PictureFile, decode_file, held_files
from pycmore.ea9._micro import NOT_USED, TYPES, page_settings
from pycmore.ea9._object import (
    Caption,
    Label,
    ProjectContents,
    StyledObject,
    Unread,
    ValueStyle,
    Visibility,
    get_field,
    with_fields,
)
from pycmore.ea9._palette import hue
from pycmore.ea9._passwords import NO_PASSWORD, PasswordGroups
from pycmore.ea9._records import ObjectRecord, Property
from pycmore.ea9._rect import Rect
from pycmore.ea9._schema import Alignment, Condition, Frame, Justify, LabelPosition
from pycmore.ea9._script import CALLS, Script, made_script, meaning, write_script
from pycmore.ea9.kinds import CLASSES
from pycmore.ea9.kinds.buttons import ButtonAction, IndicatorButton
from pycmore.ea9.kinds.messages import LookupText
from pycmore.ea9.kinds.meters import AnalogMeter, Band, BandSource, BarMeter, BarStyle
from pycmore.ea9.kinds.numbers import NumericEntry, Range, Scaling
from pycmore.ea9.kinds.pictures import (
    AnimationBitmap,
    BitmapButton,
    DynamicBitmap,
    Image,
    MultiStateBitmap,
    StaticBitmap,
    _Bitmap,
)
from pycmore.ea9.kinds.qr_codes import QR
from pycmore.ea9.kinds.recipe_buttons import Recipe, RecipeSource, RecipeType
from pycmore.ea9.kinds.screen_buttons import ScreenSelector
from pycmore.ea9.kinds.selectors import RadioButton, TagOption
from pycmore.ea9.kinds.shapes import Circle, Line, Rectangle, RectangleStyle
from pycmore.ea9.kinds.sliders import Slider
from pycmore.ea9.kinds.states import MultiStateIndicator
from pycmore.ea9.kinds.strings import DynamicText, TextEntry
from pycmore.ea9.kinds.up_downs import IncDecValue, StepOperation, UpDownStyle
from pycmore.ea9.micro import Loss, ScreenProject, _base, read_micro
from pycmore.ea9.objects import (
    ChangeScreen,
    IndicatorLight,
    NumericDisplay,
    PushButton,
    RawObject,
    StaticText,
)
from pycmore.ea9.project import _fitted
from pycmore.ea9.svg import to_svg
from pycmore.screens import (
    CLASSIC,
    PANEL_4IN,
    PANEL_7IN,
    PANEL_EA3_4IN,
    PANEL_EA9_7IN,
    PLANT_LIGHT,
    Colors,
    Font,
    LayoutWarning,
    MicroAlarm,
    MicroMessage,
    Panel,
    Popup,
    Screen,
    Style,
    bar,
    button,
    lamp,
    numeric_display,
    read_ea9,
    recipe_button,
    screen_button,
    slider,
    stack,
    text,
    text_lookup,
    title_bar,
    when,
    write_ea9,
    write_micro,
)
from pycmore.tags import CLICK_PROTOCOL, INTERNAL_DEVICE, Device, device_name

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

from tests import (  # noqa: E402
    ea9_fields,
    micro_candidates,
    micro_fields,
    simulator_micro_project,
    test_micro_sweep,
)

from .ea9_reports import warns, whole_texts  # noqa: E402

NAME = 0x61F6
GREEN, YELLOW = 34, 19

windows = pytest.mark.skipif(sys.platform != "win32", reason="write_micro needs Jet for tags")


@pytest.fixture
def _writes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Let `made_script` call `write_micro`, as it does for a user. Each call takes about two seconds."""
    monkeypatch.setattr(_script, "write_micro", write_micro)


@pytest.fixture(autouse=True)
def _does_not_write(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_script, "write_micro", lambda *args, **options: None)
    monkeypatch.setattr(_script, "write_ea9", lambda *args, **options: None)


def format_script(project: ScreenProject, *, exact: Any = False) -> str:
    return made_script(project, exact=exact).text


@pytest.fixture(scope="module")
def old(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("old") / "old.mgp"
    write_micro(path, simulator_micro_project.build())
    return path


def run(code: str, folder: Path) -> ScreenProject:
    """Run the script *code* in *folder* and return the project that it writes."""
    (folder / "made.py").write_text(code, encoding="utf-8")
    before = os.getcwd()  # The script reads the old project of its own folder.
    os.chdir(folder)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", LayoutWarning)
            runpy.run_path("made.py")
    finally:
        os.chdir(before)
    kind, name = re.findall(r'write_(micro|ea9)\(\s*HERE / "([^"]+)"', code)[-1]
    return {"micro": read_micro, "ea9": read_ea9}[kind](folder / name)


def look(obj: StyledObject) -> dict:
    """Return what *obj* is, where it is and what it does. Its name can differ."""
    return {"type": type(obj), "rect": obj.rect, **meaning(obj)}


@windows
def test_exact_script_gives_the_same_objects(old: Path, tmp_path: Path) -> None:
    before = replace(read_micro(old), path=Path(old.name))
    after = run(format_script(before, exact=True), _with_copy(old, tmp_path))
    assert [(s.number, s.title) for s in after.screens] == [
        (s.number + 100, s.title) for s in before.screens
    ]
    for one, other in zip(before.screens, after.screens, strict=True):
        moved = [
            replace(o, screen=o.screen - 100)
            if isinstance(o, ChangeScreen) and o.screen is not None
            else o
            for o in other.objects
        ]
        assert _sorted(one.objects) == _sorted(moved)
    # The project of an import has the other tags already.
    used = {name for page in before.screens for name in _tags(page.objects)}
    assert after.tags == {name: tag for name, tag in before.tags.items() if name in used}


@windows
def test_script_has_rows_and_other_numbers(old: Path, tmp_path: Path) -> None:
    before = replace(read_micro(old), path=Path(old.name))
    code = format_script(before)
    assert "with row(" in code
    assert OLD_PLACES not in comments(code)
    after = run(code, _with_copy(old, tmp_path))
    assert [s.number for s in after.screens] == [s.number + 100 for s in before.screens]
    for one, other in zip(before.screens, after.screens, strict=True):
        assert _tags(one.objects) == _tags(other.objects)
    # A button that opens a screen follows the new numbers.
    targets = [o.screen for s in after.screens for o in s.objects if isinstance(o, ChangeScreen)]
    assert targets
    assert set(targets) <= {s.number for s in after.screens}


# The script for `small`.
SMALL = '''\
"""The screens of small.mgp.

Each screen number is 100 higher than in the old project.

The places and the sizes of the objects differ from the old ones, because rows and columns place
them. The colors, the fonts, the frames, the alignments and the places of the labels are those of
the standard theme of pycmore. For the old ones, pass --exact to pycmore write-script.

pycmore guessed these roles from the texts, the tags, the colors and the places:

- button "Start": start
- button "Stop": stop

These objects had a color that the theme leaves out:

- button "Start": another color when on
- button "Reset": yellow
"""

from pathlib import Path

from pycmore import Device, Tag
from pycmore.screens import (
    PANEL_EA3_4IN, Font, Panel, Screen, button, numeric_display, row, write_micro,
)

# The pictures and the new project go into the folder of this script.
HERE = Path(__file__).parent

# The last line names your project with workspace=. An import keeps the
# address that each PLC has there.
plc = Device("click serial", "PLC")
tags = [
    plc.tag("A", "C1"),
    plc.tag("B", "C1"),
    plc.tag("C", "C1"),
    Tag("N", "Signed_int_16"),
    Tag("M", "Signed_int_16"),
]

with Panel(PANEL_EA3_4IN, tags=tags) as hmi:
    with Screen(102, "Main", title_bar=False):
        with row():
            button("Start", tag="A", role="start", grow=1)
            button("Stop", tag="B", role="stop", grow=1)
            button("Reset", tag="C", grow=1)
        with row():
            numeric_display("Low", tag="N", digits=2, grow=1)
            numeric_display("Level", tag="M", digits=2, font=Font("Arial", 40), grow=1)

    with Screen(103, "Empty", title_bar=False):
        # The old screen has no objects.
        pass

hmi.save_preview(HERE / "preview tidy")

# workspace= names the project that you import the screens into. For
# another one, pass its .mgp file or the folder that pycmore pull wrote.
# If you change this script for a CM5, use write_ea9 and pass the folder
# of pycmore pull for the CM5 project.
write_micro(HERE / "small tidy.mgp", hmi, workspace=HERE / "small.mgp")
'''


@cache
def _small() -> tuple[bytes, ScreenProject]:
    tags = [
        Tag(name, TagDataType.DISCRETE, "C1", Device("click serial", "PLC"))
        for name in ("A", "B", "C")
    ]
    tags += [Tag(name, TagDataType.SIGNED_INT_16) for name in ("N", "M")]
    with Panel(PANEL_EA3_4IN, tags=tags) as hmi:
        with Screen(2, "Main", title_bar=False):
            button("Start", tag="A", settings={"off.back_color": GREEN}, at=(8, 8, 100, 100))
            button("Stop", tag="B", role="stop", at=(120, 8, 100, 100))
            button("Reset", tag="C", settings={"off.back_color": YELLOW}, at=(230, 8, 100, 100))
            numeric_display("Low", tag="N", digits=2, at=(8, 120, 200, 140))
            numeric_display(
                "Level",
                tag="M",
                digits=2,
                at=(230, 120, 200, 140),
                style=Style(font=Font("Arial", 40)),
            )
        with Screen(3, "Empty", title_bar=False):
            pass
    with TemporaryDirectory() as folder:
        path = Path(folder) / "small.mgp"
        write_micro(path, hmi)
        # A script has the path that `read_micro` got.
        return path.read_bytes(), replace(read_micro(path), path=Path(path.name))


def small(folder: Path) -> ScreenProject:
    """Write a project to *folder* and return it. It has a green, a red and a yellow button, and two numbers."""
    data, project = _small()
    (folder / "small.mgp").write_bytes(data)
    return project


def with_objects(project: ScreenProject, *objects) -> ScreenProject:
    first, *others = project.screens
    return replace(project, screens=(replace(first, objects=objects), *others))


@windows
def test_script_reads_as_code_that_a_person_wrote(tmp_path: Path) -> None:
    code = format_script(small(tmp_path))
    assert code == SMALL
    after = run(code, tmp_path)
    assert {device_name(tag) for tag in after.tags.values()} == {"PLC", INTERNAL_DEVICE}


@windows
def test_object_that_pycmore_cannot_read_is_a_comment(tmp_path: Path) -> None:
    project = small(tmp_path)
    record = ObjectRecord("TxScrollText", (320, 8, 440, 108), (Property(NAME, "Level"),))
    project = with_objects(project, project.screens[0].objects[0], RawObject(record))
    for exact in (False, True):
        code = format_script(project, exact=exact)
        assert (
            "Missing: pycmore has no call for ScrollText 'Level', 120 x 100 at 320, 8."
            in comments(code)
        )
        assert run(code, tmp_path).screens[0].objects


@windows
@pytest.mark.parametrize("exact", [True, False])
def test_objects_that_overlap_stay_in_their_places(tmp_path: Path, exact: bool) -> None:
    project = small(tmp_path)
    one, two, *_ = project.screens[0].objects
    assert isinstance(two, PushButton) and isinstance(one, PushButton)
    back = Rectangle("Back", Rect(0, 0, 300, 200))
    one = replace(one, rect=Rect(10, 10, 100, 80))
    two = replace(two, rect=Rect(60, 40, 100, 80))
    project = with_objects(project, back, one, two)
    code = format_script(project, exact=exact)
    assert "Missing:" not in code
    top = " ".join(code.split('"""')[1].split())
    assert "objects lie on each other. The one on top is on top here too." in top
    assert '- screen 102 "Main"' in top  # Screen 2 of the old project.
    after = [obj for obj in run(code, tmp_path).screens[0].objects if isinstance(obj, StyledObject)]
    assert [obj.rect for obj in after] == [back.rect, one.rect, two.rect]
    # A box that lies behind the others is no such place.
    code = format_script(with_objects(project, back, one), exact=exact)
    assert "Missing:" not in code and "lie on each other" not in code


@windows
def test_objects_that_take_turns_are_a_stack(tmp_path: Path) -> None:
    tags = [Tag(name, TagDataType.DISCRETE) for name in ("A", "B", "SHOW_A", "SHOW_B")]
    with warns("More than one"), Panel(PANEL_EA3_4IN, tags=tags) as hmi:
        with Screen(1, "Main", title_bar=False):
            with stack():
                button("One", tag="A", visible="SHOW_A")
                button("Two", tag="B", visible="SHOW_B")
    write_micro(tmp_path / "old.mgp", hmi)
    project = replace(read_micro(tmp_path / "old.mgp"), path=Path("old.mgp"))
    code = format_script(project)
    # The first object of a stack lies on top, as in the old project.
    assert code.index("with stack(") < code.index('button("One"') < code.index('button("Two"')
    [after] = run(code, tmp_path).screens
    assert _tags(after.objects) == ["A", "B", "SHOW_A", "SHOW_B"]


@windows
@pytest.mark.parametrize("exact", [False, True])
def test_a_number_that_was_much_larger_stays_larger(tmp_path: Path, exact: bool) -> None:
    code = format_script(small(tmp_path), exact=exact)
    sizes = {
        obj.tag: obj.value.font.size
        for obj in run(code, tmp_path).screens[0].objects
        if isinstance(obj, NumericDisplay) and obj.value.font is not None
    }
    assert sizes["M"] >= 1.5 * sizes["N"]


@windows
def test_an_exact_script_guesses_no_role(tmp_path: Path) -> None:
    project = small(tmp_path)
    code = format_script(project, exact=True)
    assert "role=" not in code
    colors = [
        [o.off.back_color for o in screen.objects if isinstance(o, PushButton)]
        for screen in (project.screens[0], run(code, tmp_path).screens[0])
    ]
    assert colors[0] == colors[1]


@windows
def test_script_of_a_windows_path_is_python(tmp_path: Path) -> None:
    project = replace(small(tmp_path), path=Path("C:\\Users\\new\\small.mgp"))
    code = format_script(project)
    assert code.startswith('"""The screens of small.mgp.')
    assert 'workspace="C:/Users/new/small.mgp")' in code
    compile(code, "made.py", "exec")


@windows
def test_write_script_writes_utf_8(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = replace(small(tmp_path), path=Path("Füller.mgp"))
    monkeypatch.chdir(tmp_path)
    write_script("made.py", project)
    assert (tmp_path / "made.py").read_bytes().decode("utf-8") == format_script(project)


@windows
def test_an_upright_bar_that_fits_only_upright_is_in_the_script(tmp_path: Path) -> None:
    tags = [Tag("F", TagDataType.FLOATING_PT_32)]
    style = Style(font=Font("Arial", 28))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with Panel(PANEL_4IN.portrait, CLASSIC, tags=tags) as hmi, Screen(1, "A", title_bar=False):
            # A bar that lies there is not wide enough for these numbers.
            bar("N", tag="F", limits=(0, 100), decimals=3, look="up", width=212, style=style)
        path = tmp_path / "old.eap9"
        write_ea9(path, hmi)
    code = made_script(read_ea9(path), target=tmp_path / "made.py").text
    assert "Missing:" not in code and "spacer(" not in code
    (made,) = (o for o in run(code, tmp_path).screens[0].objects if isinstance(o, BarMeter))
    assert made.object_style == BarStyle.UP and made.display.font == Font("Arial", 28)


@windows
def test_a_slider_whose_digits_are_too_few_is_in_the_script(tmp_path: Path) -> None:
    tags = [Tag("N", TagDataType.SIGNED_INT_32)]
    with Panel(PANEL_7IN, CLASSIC, tags=tags) as hmi, Screen(1, "A", title_bar=False):
        slider("N", tag="N", limits=(0, 100000))
    path = tmp_path / "old.eap9"
    write_ea9(path, hmi)
    old = read_ea9(path)
    (screen,) = old.screens
    few = {"display.total_digits": 5}
    found = [with_fields(o, few) if isinstance(o, Slider) else o for o in screen.objects]
    old = replace(old, screens=(replace(screen, objects=tuple(found)),))
    code = made_script(old, target=tmp_path / "made.py").text
    assert "Missing:" not in code
    assert "Different in the old project: display.total_digits was 5." in comments(code)
    (made,) = (o for o in run(code, tmp_path).screens[0].objects if isinstance(o, Slider))
    assert made.display.total_digits != 5


@windows
def test_an_old_slider_gets_the_digits_that_its_limits_need(tmp_path: Path) -> None:
    """All 10 digits of its type need more room than the panel has."""
    tags = [Tag("N", TagDataType.SIGNED_INT_32)]
    style = Style(font=Font("Arial", 20))
    with Panel(PANEL_7IN, CLASSIC, tags=tags) as hmi, Screen(1, "A", title_bar=False):
        slider(
            "N", tag="N", limits=(0, 100000), digits=6, look="up", at=(8, 8, 170, 400), style=style
        )
    path = tmp_path / "old.eap9"
    write_ea9(path, hmi)
    old = read_ea9(path)
    (screen,) = old.screens
    few = {"display.total_digits": 5}
    found = [with_fields(o, few) if isinstance(o, Slider) else o for o in screen.objects]
    old = replace(old, screens=(replace(screen, objects=tuple(found)),))
    code = made_script(old, target=tmp_path / "made.py", exact=True).text
    assert "Missing:" not in code
    assert "Different in the old project: display.total_digits was 5." in comments(code)
    (made,) = (o for o in run(code, tmp_path).screens[0].objects if isinstance(o, Slider))
    assert made.display.total_digits == 6


@windows
@pytest.mark.parametrize(
    ("data_type", "digits", "size", "font"),
    [
        (TagDataType.SIGNED_INT_16, 7, (84, 300), 12),
        (TagDataType.FLOATING_PT_32, 9, (110, 300), 16),
    ],
)
@pytest.mark.parametrize("exact", [False, True])
def test_an_old_slider_does_not_get_fewer_digits(
    tmp_path: Path,
    data_type: TagDataType,
    digits: int,
    size: tuple[int, int],
    font: int,
    exact: bool,
) -> None:
    """It can have more digits than its type, which a call refuses. Its limits need only 3, but the PLC can send more."""
    tags = [Tag("N", data_type)]
    with Panel(PANEL_7IN, CLASSIC, tags=tags) as hmi, Screen(1, "A", title_bar=False):
        slider("N", tag="N", limits=(0, 100), look="up", at=(8, 8, 200, 300))
    path = tmp_path / "old.eap9"
    write_ea9(path, hmi)
    old = read_ea9(path)
    (screen,) = old.screens
    fields = {"display.total_digits": digits, "display.font": Font("Arial", font)}
    found = [
        replace(with_fields(o, fields), rect=Rect(8, 8, *size)) if isinstance(o, Slider) else o
        for o in screen.objects
    ]
    old = replace(old, screens=(replace(screen, objects=tuple(found)),))
    code = made_script(old, target=tmp_path / "made.py", exact=exact).text
    assert "digits=3" not in code
    # With `exact`, the script names the slider as missing, because all digits of the type have no room.
    assert ("Missing:" in code) == exact


@windows
def test_a_number_with_too_many_decimals_gets_no_advice_that_changes_it(tmp_path: Path) -> None:
    number = NumericDisplay("N", Rect(0, 0, 200, 60), tag="W", total_digits=7, fractional_digits=6)
    project = with_objects(small(tmp_path), number)
    tags = {**project.tags, "W": Tag("W", TagDataType.SIGNED_INT_16)}
    said = comments(made_script(replace(project, tags=tags), target=tmp_path / "made.py").text)
    assert (
        "its number has 6 decimals, and one of the type Signed_int_16 has at most 5 digits." in said
    )
    assert "the operator sees 10 times the number" in said
    assert "Pass fractional_digits" not in said


@windows
def test_project_without_a_path_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="has no path"):
        write_script(tmp_path / "made.py", replace(small(tmp_path), path=None))


# What the script keeps of an old project, or names

OLD_PLACES = "Rows and columns do not work for this screen, so each object has its old place."
ADVICE = "Set the passwords again in C-more Micro after the import."


def shown_if(tag: str) -> Visibility:
    return Visibility(True, tag, Condition.EQUAL, 1.0)


def push(text: str, rect: tuple[int, int, int, int], **options) -> PushButton:
    face = Caption(text=text, font=Font("Arial", 9))
    values: dict[str, Any] = {"on": face, "off": face, "tag": "A", **options}
    return PushButton(text[:40], Rect(*rect), **values)


def project_of(
    *screens: ea9_objects.Screen | tuple[StyledObject | RawObject, ...],
) -> ScreenProject:
    """Return a project with *screens*. A tuple has the objects of a screen."""
    tags = [Tag(name, TagDataType.DISCRETE) for name in ("A", "B", "C")]
    tags += [Tag("W", TagDataType.SIGNED_INT_16)]
    made = [
        screen_of(number, each) if isinstance(each, tuple) else each
        for number, each in enumerate(screens, 1)
    ]
    known = {tag.tag_name: tag for tag in tags}
    return ScreenProject(PANEL_EA3_4IN, tuple(made), known, (), path=Path("old.mgp"))


def screen_of(
    number: int, objects: tuple = (), title: str | None = None, **options
) -> ea9_objects.Screen:
    title = f"Page {number}" if title is None else title
    return ea9_objects.Screen(number, title, objects, panel=PANEL_EA3_4IN, **options)


def screens_of(script: str | Script, project: ScreenProject) -> list[ea9_objects.Screen]:
    """Run *script* without its last lines, which read and write files, and return its screens.

    The pictures of a `Script` need no files.
    """
    code, pictures = (script, {}) if isinstance(script, str) else (script.text, script.pictures)
    found: dict[str, Any] = {}
    held = held_files.set({str(path): decode_file(data) for path, data in pictures.items()})
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", LayoutWarning)
            execute(code.partition("\nhmi.save_preview")[0], project, found)
    finally:
        held_files.reset(held)
    return found["hmi"].screens


def execute(code: str, project: ScreenProject, names: dict[str, Any]) -> None:
    """Run *code* with *names*. If it reads the old project, it gets *project*."""
    with pytest.MonkeyPatch.context() as patch:
        for reader in ("read_micro", "read_ea9"):
            patch.setattr(screens, reader, lambda _: project)
        names["__file__"] = "script.py"
        exec(code, names)


def comments(code: str) -> str:
    """Return the comments of *code* as one line."""
    lines = (line.strip() for line in code.splitlines())
    return " ".join(line.strip("# ") for line in lines if line.startswith("#"))


def test_each_type_that_pycmore_writes_has_a_call() -> None:
    assert CALLS.keys() >= TYPES.keys()
    assert CALLS.keys() | _script._OTHER_WAYS.keys() == CLASSES.keys()
    assert not CALLS.keys() & _script._OTHER_WAYS.keys()


def _taking_turns(*others: StyledObject, moved: int = 1) -> ScreenProject:
    """Return a project with four buttons that take turns, each *moved* pixels off its place or not at all."""
    turns = [
        push(f"Step {n}", (10 + n % 2 * moved, 10, 110 + n // 2 * moved, 60), visibility=when)
        for n, when in enumerate(map(shown_if, "ABCD"))
    ]
    # Four buttons around a gap. No line goes between them, so rows and columns do not work.
    places = (10, 155, 150, 45), (170, 155, 60, 70), (80, 235, 150, 33), (10, 210, 60, 58)
    odd = [
        push(name, rect) for name, rect in zip(("Go", "Halt", "Up", "Down"), places, strict=True)
    ]
    project = project_of((*turns, *others, *odd))
    bits = {name: Tag(name, TagDataType.DISCRETE) for name in "ABCDE"}
    return replace(project, tags=project.tags | bits)


@pytest.mark.parametrize("exact", [False, True])
def test_objects_that_take_turns_in_nearly_one_place_are_one_stack(exact: bool) -> None:
    project = _taking_turns()
    code = format_script(project, exact=exact)
    stack = code[code.index("with stack(at=(10, 10, 110, 60)):") :].partition('button("Go"')[0]
    # The first one of a stack lies on top, and the last one of an old screen did.
    assert re.findall(r'button\("(Step \d)"', stack) == ["Step 3", "Step 2", "Step 1", "Step 0"]
    assert stack.count("at=(") == 1
    # Nothing says that only one of the four bits is on.
    assert (
        "Objects that lie in one place are in a stack() with one at=. Each has a condition of its own, and more than "
        "one of them can show at a time. Their old places and sizes differed by at most 2 pixels."
    ) in " ".join(code.split())
    assert "rect was" not in code
    (page,) = screens_of(code, project)
    shown = [o for o in page.objects if isinstance(o, PushButton)]
    assert [o.off.text for o in shown[:4]] == ["Step 0", "Step 1", "Step 2", "Step 3"]
    assert {o.rect for o in shown[:4]} == {Rect(10, 10, 110, 60)}


def test_the_script_says_that_objects_take_turns_if_their_conditions_exclude_each_other() -> None:
    project = _taking_turns()
    screen = project.screens[0]
    turns = [
        replace(obj, visibility=Visibility(True, "W", Condition.EQUAL, float(n)))
        for n, obj in enumerate(screen.objects[:4])
    ]
    project = replace(project, screens=(replace(screen, objects=(*turns, *screen.objects[4:])),))
    code = " ".join(format_script(project).split())
    assert "Objects that take turns in one place are in a stack() with one at=. Their old" in code
    assert "a condition of its own" not in code


@pytest.mark.parametrize("why", ["too far", "one between", "same condition", "no condition"])
def test_objects_that_do_not_share_one_place_keep_their_own(why: str) -> None:
    project = _taking_turns(moved=3 if why == "too far" else 1)
    objects = list(project.screens[0].objects)
    if why == "one between":
        mark = push("Mark", (30, 20, 60, 60), visibility=shown_if("E"))
        objects = [objects[0], mark, *objects[2:3], *objects[4:]]
    if why == "no condition":
        objects[1:4] = [replace(objects[1], visibility=Visibility())]
    if why == "same condition":
        objects = [objects[0], replace(objects[2], visibility=shown_if("A")), *objects[4:]]
    page = replace(project.screens[0], objects=tuple(objects))
    code = format_script(replace(project, screens=(page,)), exact=True)
    assert "stack" not in code and code.count("at=(") == len(objects)


def test_the_top_of_the_script_names_a_screen_only_if_objects_outside_a_stack_lie_on_each_other() -> (
    None
):
    def top(*others: StyledObject) -> str:
        code = format_script(_taking_turns(*others), exact=True)
        return " ".join(code.split('"""')[1].split())

    alone, more = top(), top(push("Above", (60, 40, 110, 60), visibility=shown_if("E")))
    assert "in a stack() with one at=." in alone and "lie on each other" not in alone
    assert "in a stack() with one at=." in more and "lie on each other" in more


def test_two_stacks_in_one_place_do_not_take_turns() -> None:
    def at(shown: int) -> Visibility:
        return Visibility(True, "W", Condition.EQUAL, float(shown))

    project = _taking_turns()
    page = project.screens[0]
    names = ("Frame 0", 0), ("Frame 1", 1), ("Value 0", 0), ("Value 1", 1)
    found = [push(name, (10, 10, 110, 60), visibility=at(shown)) for name, shown in names]
    page = replace(page, objects=(*found, *page.objects[4:]))
    code = format_script(replace(project, screens=(page,)), exact=True)
    top = " ".join(code.split('"""')[1].split())
    assert code.count("with stack(at=") == 2
    assert "take turns" not in top and "objects lie on each other" in top
    assert '- screen 101 "Page 1"' in top


@pytest.mark.parametrize("beside", [False, True], ids=["one place", "beside a stack"])
@pytest.mark.parametrize("exact", [False, True])
@pytest.mark.parametrize("micro", [False, True])
def test_no_stack_hides_that_a_press_works_only_the_upper_object(
    micro: bool, exact: bool, beside: bool
) -> None:
    first = push("E-STOP", (10, 10, 110, 60), visibility=shown_if("A"), tag="B")
    second = push("Reset", (11, 10, 110, 60), visibility=shown_if("D"), tag="C")
    objects = [first, second]
    if beside:
        # The two buttons take turns, and the third one lies above both.
        shown = [Visibility(True, "W", Condition.EQUAL, value) for value in (1.0, 2.0)]
        objects = [replace(o, visibility=v) for o, v in zip(objects, shown, strict=True)]
        objects.append(push("Over", (60, 40, 110, 60), tag="A"))
    size = PANEL_EA3_4IN if micro else PANEL_7IN
    project = _taking_turns()
    page = replace(
        project.screens[0], objects=(*objects, *project.screens[0].objects[4:]), panel=size
    )
    code = format_script(replace(project, panel=size, screens=(page,)), exact=exact)
    assert ("with stack(" in code) == micro
    if not micro:
        assert code.count("at=(") == len(page.objects)


def test_buttons_that_can_show_at_the_same_time_are_no_stack_in_rows_either() -> None:
    def script(*shown: Visibility) -> str:
        buttons = [
            push(name, (10, 10, 110, 60), visibility=each)
            for name, each in zip(("E-STOP", "Reset"), shown, strict=True)
        ]
        project = project_of(replace(screen_of(1, tuple(buttons)), panel=PANEL_7IN))
        return format_script(replace(project, panel=PANEL_7IN))

    code = script(shown_if("A"), shown_if("B"))
    assert "stack(" not in code and code.count("at=(") == 2
    code = script(*(Visibility(True, "W", Condition.EQUAL, value) for value in (1.0, 2.0)))
    assert "with stack(" in code and "at=(" not in code


@pytest.mark.parametrize("position", [LabelPosition.TOP, LabelPosition.BOTTOM])
def test_the_new_labels_decide_whether_a_press_can_work_two_buttons(
    position: LabelPosition,
) -> None:
    # The large label of the old lower button leaves only 11 pixels to press, and the upper one does not cover them.
    label = Label(True, "E-STOP", font=Font("Arial", 20), position=position)
    lower, upper = (212, 200) if position == LabelPosition.TOP else (200, 212)
    objects = (
        push("E-STOP", (300, lower, 120, 44), visibility=shown_if("A"), tag="B", label=label),
        push("Reset", (300, upper, 120, 44), visibility=shown_if("C"), tag="C"),
    )
    old = replace(screen_of(1, objects), panel=PANEL_7IN)
    code = format_script(replace(project_of(old), panel=PANEL_7IN))
    assert "stack(" not in code and code.count("at=(") == 2


def test_a_text_above_a_button_is_with_it_in_a_stack_in_rows() -> None:
    objects = (
        push("Fill", (300, 200, 120, 60), tag="B"),
        StaticText(
            "LOCKED",
            Rect(300, 200, 120, 60),
            content=Caption(text="LOCKED", font=Font("Arial", 9)),
            visibility=shown_if("A"),
        ),
        push("Up", (300, 300, 120, 60), tag="C"),
    )
    project = project_of(replace(screen_of(1, objects), panel=PANEL_7IN))
    project = replace(project, panel=PANEL_7IN)
    code = format_script(project)
    assert "with stack(" in code and "at=(" not in code
    names: dict[str, Any] = {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", LayoutWarning)
        execute(code.partition("\nhmi.save_preview")[0], project, names)
    assert any("A touch goes through it" in each for each in names["hmi"].warnings)


def test_each_two_objects_of_a_stack_are_at_most_2_pixels_apart() -> None:
    project = _taking_turns()
    page = project.screens[0]
    # The third one is 2 pixels off the first one and 4 off the second one.
    places = [Rect(x, 10, 110, 60) for x in (12, 10, 14)]
    moved = [replace(obj, rect=rect) for obj, rect in zip(page.objects[:3], places, strict=True)]
    page = replace(page, objects=(*moved, *page.objects[4:]))
    code = format_script(replace(project, screens=(page,)), exact=True)
    stack = code[code.index("with stack(at=") :]
    assert stack.index("Step 1") < stack.index("Step 0") < stack.index("Step 2")
    assert "at=(14, 10, 110, 60)" in stack


@pytest.mark.parametrize("exact", [False, True])
@pytest.mark.parametrize("micro", [False, True])
def test_a_stop_that_another_object_can_cover_gets_a_warning_from_the_script(
    micro: bool, exact: bool
) -> None:
    project = _taking_turns()
    momentary = {"action": ButtonAction.MOMENTARY_ON, "tag": "B"}
    stop = replace(push("Stop", (10, 10, 110, 60), visibility=shown_if("A")), **momentary)
    cover = push("Start", (11, 10, 110, 60), visibility=shown_if("D"), tag="C")
    objects = (
        stop,
        replace(cover, action=ButtonAction.MOMENTARY_ON),
        *project.screens[0].objects[4:],
    )
    size = PANEL_EA3_4IN if micro else PANEL_7IN
    page = replace(project.screens[0], objects=objects, panel=size)
    code = format_script(replace(project, panel=size, screens=(page,)), exact=exact)
    names: dict[str, Any] = {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", LayoutWarning)
        execute(code.partition("\nhmi.save_preview")[0], project, names)
    said = [each for each in names["hmi"].warnings if "Start" in each]
    assert any('button "Stop"' in each for each in said), said


@pytest.mark.parametrize("top", [7, 25], ids=["stack", "spot"])
def test_the_object_on_top_stays_on_top(top: int) -> None:
    # The upper button starts above the lower one, and the third one makes a column of them.
    project = project_of(
        (
            push("Lower", (10, 30, 110, 60), visibility=shown_if("B")),
            push("Upper", (10, top, 110, 60), visibility=shown_if("C")),
            push("Third", (10, 170, 110, 60)),
        )
    )
    code = format_script(project)
    assert ("with stack(" in code) == (top == 25)
    names = [obj.name for obj in screens_of(code, project)[0].objects]
    assert names.index("Lower") < names.index("Upper")


@pytest.mark.parametrize("exact", [False, True])
def test_a_scale_stays(exact: bool) -> None:
    scaling = Scaling(True, 0.0, 4095.0, 0.0, 150.0)
    entry = NumericEntry("Speed", Rect(10, 10, 200, 90), tag="W", total_digits=4, scaling=scaling)
    # A number on a C-more Micro has no scaling.
    page = ea9_objects.Screen(1, "Main", (entry,))
    project = ea9_project(page, tags={"W": Tag("W", TagDataType.SIGNED_INT_16)})
    code = format_script(project, exact=exact)
    [new] = [o for o in screens_of(code, project)[0].objects if isinstance(o, NumericEntry)]
    assert (new.scaling, new.total_digits) == (scaling, 4)


@pytest.mark.parametrize("exact", [False, True])
def test_the_scale_and_the_zones_of_a_meter_stay(exact: bool) -> None:
    limits = Range(minimum=0.0, maximum=150.0)
    high = Band(True, 16, BandSource.STATIC, 120.0)
    level = BarMeter("Level", Rect(10, 10, 110, 200), tag="W", range=limits)
    speed = AnalogMeter("Speed", Rect(150, 10, 220, 200), tag="W", range=limits, high=high)
    # `read_micro` returns each of them without digits.
    objects = (
        with_fields(level, {"object_style": BarStyle.UP, "display.shown": False}),
        with_fields(speed, {"start_angle": 180, "display.shown": False}),
    )
    project = project_of(objects)
    code = format_script(project, exact=exact)
    assert code.count("limits=(0, 150)") == 2
    new: dict[type, Any] = {type(obj): obj for obj in screens_of(code, project)[0].objects}
    assert new[BarMeter].object_style == BarStyle.UP
    assert (new[AnalogMeter].high, new[AnalogMeter].low.enabled) == (high, False)
    assert (new[AnalogMeter].start_angle, new[AnalogMeter].sweep) == (180, 180)


@pytest.mark.parametrize("exact", [False, True])
@pytest.mark.parametrize("ticks", [True, False])
def test_an_old_bar_beside_a_number_with_decimals(exact: bool, ticks: bool) -> None:
    """The limits of the old bar are the numbers in the tag, and the display puts a point into them."""
    limits, fields = Range(minimum=0.0, maximum=1000.0), {"display.shown": False}
    level = BarMeter("Level", Rect(10, 10, 228, 100), tag="W", range=limits)
    level = with_fields(level, fields | {"divisions.tick_numbers": ticks})
    display = NumericDisplay("N", Rect(10, 130, 200, 80), tag="W", fractional_digits=1)
    project = project_of((level, display))
    script = made_script(project, exact=exact)
    assert (script.missing, script.problems) == (0, ())
    with warnings.catch_warnings(record=True) as found:
        warnings.simplefilter("always")
        names: dict[str, Any] = {}
        execute(script.text.partition("\nhmi.save_preview")[0], project, names)
    (new,) = [obj for obj in names["hmi"].screens[0].objects if isinstance(obj, BarMeter)]
    assert (new.range.minimum, new.range.maximum) == (0, 1000)
    # At 1000 in the tag, the bar is full, and the display shows 100.0.
    (warning,) = [text for text in whole_texts(found) if "'W'" in text]
    if ticks:
        assert "505 in the tag stands for 505 here and for 50.5 there." in warning
    else:
        assert "the numbers in the tag 'W', 0 to 1000." in warning
        assert "that is 0.0 to 100.0. Pass limits=(0, 100), decimals=1 for that range." in warning


def test_a_label_and_the_font_of_one_state_stay() -> None:
    large = Caption(text="Run", font=Font("Arial", 20))
    project = project_of((push("Run", (10, 10, 200, 90), label=Label(True, "Motor"), on=large),))
    code = format_script(project, exact=True)
    [new] = screens_of(code, project)[0].objects
    assert isinstance(new, PushButton)
    assert (new.label.shown, new.label.text) == (True, "Motor")
    assert (new.off.font, new.on.font) == (Font("Arial", 9), Font("Arial", 20))
    assert "Different" not in code


def test_settings_that_no_call_accepts_are_named() -> None:
    texts = ("Run", *["Marcha"] * 8)
    other = push("Run", (10, 10, 200, 90), off=Caption(text=texts), on=Caption(text=texts))
    label = (Property(0x1259, True), Property(0x625A, "\t".join(["Go to"] * 9)))
    link = ChangeScreen(
        "Go", Rect(10, 150, 200, 90), content=Caption(text="Go"), screen=1, extra=label
    )
    said = comments(format_script(project_of((other, link))))
    assert 'off.text was ("Run", "Marcha",' in said
    assert 'LABEL was True, LABELTEXT was "Go to".' in said


@pytest.mark.parametrize("exact", [False, True])
def test_zeros_and_shapes_are_no_look_and_a_blink_is_left_out(exact: bool) -> None:
    lamp = IndicatorLight(
        "Alarm",
        Rect(10, 10, 100, 60),
        tag="A",
        on=Caption(text="ON", back_color=16, text_blink=True),
        off=Caption(text="OFF"),
    )
    number = NumericDisplay("Count", Rect(150, 10, 120, 60), tag="W", justify=Justify.LEADING_ZEROS)
    ring = Circle("Ring", Rect(300, 100, 80, 80), ellipse=False)
    mark = Rectangle("Mark", Rect(10, 150, 80, 80), object_style=RectangleStyle.POLYGON, sides=5)
    project = project_of((lamp, number, ring, mark))
    code = format_script(project, exact=exact)
    new: dict[type, Any] = {type(obj): obj for obj in screens_of(code, project)[0].objects}
    assert not new[IndicatorLight].on.text_blink
    said = "C-more Micro did not use this setting, so it is missing here: on.text_blink was True."
    assert said in comments(code)
    assert new[NumericDisplay].justify == Justify.LEADING_ZEROS
    assert new[Circle].ellipse is False
    assert (new[Rectangle].object_style, new[Rectangle].sides) == (RectangleStyle.POLYGON, 5)


@pytest.mark.parametrize("exact", [False, True])
def test_a_lamp_of_an_ea9_project_keeps_its_blink(exact: bool) -> None:
    on = Caption(text="ON", back_color=16, text_blink=True)
    old = IndicatorLight("Alarm", Rect(10, 10, 100, 60), tag="T1", on=on, off=Caption(text="OFF"))
    project = ea9_project(screen_of(1, (old,)))
    (new,) = _objects_of(made_script(project, exact=exact), project)
    assert new.on.text_blink


@pytest.mark.parametrize("exact", [False, True])
@pytest.mark.parametrize("cls", [Rectangle, Circle, Line])
def test_an_ea9_shape_with_a_tag_and_no_fill_stays_a_frame(cls: Any, exact: bool) -> None:
    looks: dict[str, Any] = {"line_width": 3, "on_color": GREEN, "off_color": YELLOW}
    old = cls("BX", Rect(20, 20, 120, 80), tag="T1", fill=False, advanced=True, **looks)
    project = ea9_project(screen_of(1, (old,)))
    script = made_script(project, exact=exact)

    (new,) = _objects_of(script, project)
    assert (type(new), new.tag, new.line_width) == (cls, None, 3)
    assert cls is Line or new.fill is False  # A line without a tag has no such setting.
    assert "Different" not in script.text and "strong color" not in script.text


@pytest.mark.parametrize("exact", [False, True])
@pytest.mark.parametrize("fill", [None, True, False])
@pytest.mark.parametrize("cls", [Rectangle, Circle, Line])
def test_an_ea9_shape_that_is_not_advanced_loses_its_tag_and_its_condition(
    cls: Any, fill: bool | None, exact: bool
) -> None:
    looks: dict[str, Any] = {"line_color": 8, "on_color": GREEN, "off_color": YELLOW}
    old = cls("BX", Rect(20, 20, 120, 80), tag="T1", fill=fill, visibility=shown_if("T1"), **looks)
    project = ea9_project(screen_of(1, (old,)))
    script = made_script(project, exact=exact)

    (new,) = _objects_of(script, project)
    assert (type(new), new.tag, new.visibility.enabled) == (cls, None, False)
    assert cls is Line or (new.fill is False) == (fill is False)
    if exact:
        assert cls is Line or fill is False or new.on_color == GREEN
        assert new.line_color == 8
    assert "its option Advanced was off" in comments(script.text) and "Different" not in script.text


@pytest.mark.parametrize("advanced", [False, True])
def test_an_ea9_text_that_is_not_advanced_loses_its_condition(advanced: bool) -> None:
    old = StaticText(
        "TX",
        Rect(20, 20, 120, 40),
        content=Caption("Hot"),
        visibility=shown_if("T1"),
        advanced=advanced,
    )
    project = ea9_project(screen_of(1, (old,)))
    script = made_script(project, exact=False)

    (new,) = _objects_of(script, project)
    assert new.visibility.enabled is advanced
    assert ("its option Advanced was off" in comments(script.text)) is not advanced


def test_shapes_whose_conditions_have_no_effect_take_no_turns() -> None:
    shapes = [
        Rectangle(
            name, Rect(20, 20, 120, 80), visibility=Visibility(True, "T1", Condition.EQUAL, value)
        )
        for value, name in enumerate(("Off", "On"))
    ]
    assert "stack(" not in made_script(ea9_project(screen_of(1, tuple(shapes))), exact=True).text
    shown = tuple(replace(each, advanced=True) for each in shapes)
    assert "stack(" in made_script(ea9_project(screen_of(1, shown)), exact=True).text


@pytest.mark.parametrize("exact", [False, True])
@pytest.mark.parametrize("cls", [Rectangle, Circle, Line])
def test_an_ea9_shape_with_a_tag_and_a_fill_keeps_both(cls: Any, exact: bool) -> None:
    old = cls("BX", Rect(20, 20, 120, 80), tag="T1", fill=True, advanced=True, on_color=GREEN)
    project = ea9_project(screen_of(1, (old,)))

    (new,) = _objects_of(made_script(project, exact=exact), project)
    assert (new.tag, new.fill) == ("T1", True)


def test_a_button_without_a_screen_is_missing() -> None:
    """The numbers of the script are 101 and 105, so a link to 105 would open the wrong screen."""
    dead = ChangeScreen("Go", Rect(10, 10, 90, 60), content=Caption(text="Go"), screen=105)
    back = replace(dead, name="Back", rect=Rect(150, 10, 90, 60), screen=None)
    back = replace(back, extra=(Property(0x26A4, 2),))
    project = project_of(screen_of(1, (dead, back)), screen_of(5))
    code = format_script(project)
    said = comments(code)
    assert "Missing: It opens screen 105, and the old project has no such screen." in said
    assert "Missing: The button goes back to the previous screen." in said
    assert "to=" not in code
    assert "Objects that this script cannot make: 2." in code
    assert screens_of(code, project)[0].objects == ()


def test_what_a_screen_loses_is_said_at_the_screen() -> None:
    settings = bytearray(page_settings(15))
    settings[2] = 1
    loss = Loss(2, "Group", "G1", "Its objects are on the screen without it.")
    second = screen_of(2, settings=bytes(settings), note="For the night shift")
    code = format_script(replace(project_of((), second), losses=(loss,)))
    said = comments(code.partition("Screen(102")[2])
    assert "Screen 1 was the background of the old screen." in said
    assert 'The description of the old screen was "For the night shift".' in said
    assert "Group 'G1': Its objects are on the screen without it." in said


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ((1, 899), (101, 999)),
        ((1, 101), (2, 3)),
        ((1, 2, 950), (3, 4, 5)),
        ((1, 999), (2, 3)),
        ((950,), (1,)),
    ],
)
def test_new_numbers_are_free_and_valid(old: tuple[int, ...], new: tuple[int, ...]) -> None:
    project = project_of(*(screen_of(n, (push("Go", (10, 10, 90, 60)),)) for n in old))
    code = format_script(project)
    found = screens_of(code, project)
    assert tuple(screen.number for screen in found) == new
    assert all(screen.objects for screen in found)
    assert "than in the old project" in " ".join(code.partition("\nfrom ")[0].split())


@pytest.mark.parametrize("exact", [False, True])
def test_a_screen_without_a_title_leaves_the_others_alone(exact: bool) -> None:
    objects = (push("Go", (10, 10, 90, 60)),)
    project = project_of(screen_of(1, objects, ""), screen_of(999, objects))
    code = format_script(project, exact=exact)
    assert [len(screen.objects) for screen in screens_of(code, project)] == [1, 1]
    assert 'The title of the old screen was "".' in comments(code)


@pytest.mark.parametrize("exact", [False, True])
def test_two_objects_with_one_name(exact: bool) -> None:
    pair = (push("Go", (10, 10, 90, 60)), push("Go", (150, 10, 90, 60)))
    code = format_script(project_of(pair), exact=exact)
    assert len(screens_of(code, project_of(pair))[0].objects) == 2
    assert 'Different in the old project: name was "Go".' in comments(code)


def test_only_the_title_bar_of_pycmore_is_a_title_bar() -> None:
    with Panel(PANEL_EA3_4IN, tags=[Tag("A", TagDataType.DISCRETE)]) as hmi, Screen(1, "Recipes"):
        text("Title of the recipe")
        button("Go", tag="A")
    first = hmi.screens[0]
    code = format_script(project_of(first))
    assert "title_bar=False" not in code
    assert 'text("Title of the recipe"' in code
    # Somebody changed the text of the title in EA1-PGM.
    changed = [
        replace(o, content=replace(get_field(o, "content"), text="Recipes of line 3"))
        if o.name == "ST_Title"
        else o
        for o in first.objects
        if isinstance(o, StyledObject)
    ]
    code = format_script(project_of(replace(first, objects=tuple(changed))))
    assert '"Recipes of line 3"' in code


@pytest.mark.parametrize("exact", [False, True])
def test_a_protection_is_said_at_the_top_and_at_the_object(exact: bool) -> None:
    locked = push("Open", (10, 10, 100, 60), password=True)
    joined = push("Fill", (150, 10, 100, 60), extra=(Property(0x13ED, True),))
    delayed = push("Drain", (290, 10, 100, 60), press_delay=True)
    code = format_script(project_of((locked, joined, delayed)), exact=exact)
    top, _, rest = code.partition("\nfrom ")
    for line, what in (
        ('button "Open": password was True', "password was True"),
        ('button "Fill": INTERLOCK was True', "INTERLOCK was True"),
        ('button "Drain": press_delay was True', "press_delay was True"),
    ):
        assert f'- screen 101 "Page 1", {line}' in top
        assert f"Different in the old project: {what}." in comments(rest)
    assert ADVICE in " ".join(top.split())
    # A password of the screen replaces no interlock and no delay.
    code = format_script(project_of((joined, delayed)), exact=exact)
    assert "INTERLOCK was True" in code.partition("\nfrom ")[0]
    assert ADVICE not in " ".join(code.split())


def test_a_screen_with_an_unknown_setting_is_listed() -> None:
    settings = bytearray(page_settings(15))
    settings[4] = 1
    code = format_script(project_of((), screen_of(2, settings=bytes(settings))))
    top, _, rest = code.partition("\nfrom ")
    assert '- screen 102 "Page 2": maybe a password of the screen\n' in top
    assert ADVICE in " ".join(top.split())
    assert "It may be a password. The new one has none." in comments(
        rest.partition("Screen(102")[2]
    )


@pytest.mark.parametrize("exact", [False, True])
@pytest.mark.parametrize(
    ("groups", "argument"),
    [
        (PasswordGroups.MANAGERS, 'password="Managers"'),
        (
            PasswordGroups.ENGINEERS | PasswordGroups.SHIFT_3_OPERATORS,
            'password=["Engineers", "Shift 3 Operators"]',
        ),
        (~NO_PASSWORD, "password=["),
    ],
)
def test_a_screen_keeps_its_password_groups(
    groups: PasswordGroups, argument: str, exact: bool
) -> None:
    old = project_of((), screen_of(2, settings=page_settings(15, groups)))
    code = format_script(old, exact=exact)
    top, _, rest = code.partition("\nfrom ")
    assert argument in " ".join(rest.split())
    first, second = screens_of(code, old)
    assert not PasswordGroups.of(first.settings)
    assert PasswordGroups.of(second.settings) == groups
    # Nothing is lost, so the script lists nothing.
    assert "The old project had these." not in top
    assert "The passwords are not in this script" in " ".join(top.split())
    assert "password" not in format_script(project_of(()), exact=exact)


def test_lines_are_short() -> None:
    long = "A long text on this button of the line"
    scaling = Scaling(True, 0.0, 4095.0, 0.0, 150.0)
    entry = NumericEntry("Speed", Rect(10, 150, 200, 90), tag="W", scaling=scaling)
    project = project_of((push(long, (10, 10, 400, 60), visibility=shown_if("B")), entry))
    code = format_script(project, exact=True)
    assert max(map(len, code.splitlines())) <= 100
    assert len(screens_of(code, project)[0].objects) == 2


# Texts of an old project, which are never code

SEPARATORS = ["\n", "\r", "\x00", "\x01", "\x0b", "\x0c", "\x1c", "\x85", "\u2028", "\u2029"]
SEPARATORS += ["\ud800", "\u202e", '"', "'", "\\", '\\"', '"""\n', "'''\n", '")\n', "\t"]


def calls_of(code: str) -> set[str]:
    """Return the name of each function that *code* calls."""
    called = (node.func for node in ast.walk(ast.parse(code)) if isinstance(node, ast.Call))
    return {f.id if isinstance(f, ast.Name) else ast.unparse(f) for f in called}


@pytest.mark.parametrize("exact", [False, True])
@pytest.mark.parametrize("separator", SEPARATORS, ids=ascii)
def test_no_text_of_the_project_becomes_code(separator: str, exact: bool) -> None:
    bad = f"é{separator}INJECTED()#{separator}INJECTED()"
    tag = Tag("A", TagDataType.DISCRETE, "C1", Device("click"))
    known = {bad: replace(tag, tag_name=bad, device=Device("click", bad), address=bad)}
    known["W"] = Tag("W", TagDataType.SIGNED_INT_16)
    rect, texts, extra = Rect(10, 10, 90, 60), (bad, *["x" + bad] * 8), (Property(0x625A, bad),)
    objects: list[StyledObject | RawObject] = []

    def add(cls: type, name: str = "Name", **options: Any) -> None:
        """Add an object, unless its dataclass refuses the text. `read_micro` returns no such object."""
        try:
            objects.append(cls(name, replace(rect, x=10 + 100 * (len(objects) % 4)), **options))
        except ValueError:
            pass

    face, shows = Caption(text="Go"), Visibility(True, bad, Condition.EQUAL, 1.0)
    for said in (bad, texts):
        caption = Caption(text=said)
        add(PushButton, on=caption, off=caption, label=Label(True, said), tag="W")
        add(IndicatorLight, on=caption, off=caption, label=Label(True, said), tag="W")
        add(StaticText, content=caption)
        add(ChangeScreen, content=caption, screen=1)
        add(ChangeScreen, content=caption, screen=77)
        add(NumericDisplay, label=Label(True, said), tag="W", suffix=said)
    add(PushButton, bad, on=face, off=face, tag=bad, visibility=shows, description=bad, extra=extra)
    add(StaticText, bad, content=Caption(text=" "), extra=extra)
    objects.append(RawObject(ObjectRecord("TxRecipe", (1, 1, 9, 9), (Property(NAME, bad),))))
    pages = [
        ea9_objects.Screen(number, title, tuple(objects), note=bad, panel=PANEL_EA3_4IN)
        for number, title in ((1, bad), (2, "Two"))
    ]
    losses = (
        Loss(1, bad, bad, bad, bad, bad),
        Loss(None, bad, bad, bad, bad, bad),
        Loss(None, "Tag", bad, bad),
    )
    path = Path(f"{bad}.mgp".replace("\\", "/"))
    project = ScreenProject(PANEL_EA3_4IN, tuple(pages), known, losses, path=path)
    script = made_script(project, exact=exact)
    assert script.missing
    assert "INJECTED" in script.text
    assert "é" in script.text
    assert calls_of(script.text) <= {*screens.__all__, "replace", "Path", "hmi.save_preview"}
    assert all(each.isprintable() for each in script.text.split("\n"))
    names = {node.id for node in ast.walk(ast.parse(script.text)) if isinstance(node, ast.Name)}
    assert "INJECTED" not in names
    assert len(screens_of(script.text, project)) == 2


@windows
@pytest.mark.usefixtures("_writes")
def test_no_text_of_an_error_becomes_code() -> None:
    project = project_of((push("Go", (10, 10, 90, 60)),))
    for bad in ('A"""\nINJECTED()\n"""', "A\u2028INJECTED()"):
        tags = {**project.tags, bad: Tag(bad, TagDataType.DISCRETE, "C1", Device(100, bad))}
        # The script copies only a tag that an object uses.
        project = project_of((push("Go", (10, 10, 90, 60), tag=bad),))
        script = made_script(replace(project, tags=tags))
        assert any("INJECTED" in each for each in script.problems)
        assert calls_of(script.text) <= {*screens.__all__, "Path", "hmi.save_preview"}


def _finished() -> dict[str, StyledObject]:
    """Return an object of each type of C-more Micro, with as many settings as the candidates have."""
    found: dict[str, StyledObject] = {}
    objects = [*micro_fields.objects()]  # The candidates do not have every type.
    objects += [o for s in micro_candidates.screens() for o in _styled(s)]
    for obj in sorted(objects, key=lambda o: len([*o.items()])):
        found[type(obj).__name__] = obj
    return found


@pytest.mark.parametrize("exact", [False, True])
@pytest.mark.parametrize("kind", TYPES)
def test_an_unfinished_object_leaves_the_others_alone(kind: str, exact: bool) -> None:
    """Take each setting out of the object, one at a time."""
    whole = replace(_finished()[kind], rect=Rect(10, 10, 300, 200), name="Whole", extra=())
    broken = _broken(whole)
    other = push("Other", (330, 10, 100, 60), tag="C BIT")
    pages = [screen_of(n, (obj, other)) for n, obj in enumerate(broken, 1)]
    known = test_micro_sweep.TAGS | {tag.tag_name: tag for tag in micro_candidates.TAGS}
    known = {
        n: t if t.is_internal else replace(t, device=Device("click")) for n, t in known.items()
    }
    project = ScreenProject(PANEL_EA3_4IN, tuple(pages), known, (), path=Path("old.mgp"))
    script = made_script(project, exact=exact)
    new = screens_of(script, project)
    assert len(new[0].objects) == 2
    assert all("Other" in [o.name for o in screen.objects] for screen in new)
    assert sum(len(screen.objects) for screen in new) + script.missing == 2 * len(broken)
    assert script.missing < len(broken)


def _broken(whole: StyledObject) -> list[StyledObject]:
    """Return *whole*, and a copy without each of its settings."""
    broken: list[StyledObject] = [whole]
    for prop in whole.SETTINGS:
        value = get_field(whole, prop.path)
        if value == prop.rule.unset or prop.path == "name":
            continue
        broken.append(with_fields(whole, {prop.path: prop.rule.unset}))
        if isinstance(value, tuple) and len(value) > 1:
            # Such as a selector with one tag that the project lacks.
            for some in (value[:-1], (value[0], None, *value[2:])):
                with contextlib.suppress(ValueError):  # `read_micro` returns no such object.
                    broken.append(with_fields(whole, {prop.path: some}))
    return broken


# EA9 projects


def ea9_project(*pages: ea9_objects.Screen, **options: Any) -> ScreenProject:
    values: dict[str, Any] = {"path": Path("old.eap9"), "tags": ea9_fields.project()[1], **options}
    pages = tuple(replace(page, panel=PANEL_7IN) for page in pages)
    return ScreenProject(PANEL_7IN, pages, losses=(), **values)


@cache
def _objects_of_each_type() -> tuple[dict[str, StyledObject], dict[str, Tag]]:
    """Return an object of each type in `ea9_fields.TYPES`, the one with the most settings, and the tags."""
    with TemporaryDirectory() as folder, warnings.catch_warnings():
        warnings.simplefilter("ignore", LayoutWarning)
        pages, tags = ea9_fields.every_type(Path(folder))
    contents = ProjectContents(tags, {page.number for page in pages})
    objects = [obj for page in pages for obj in _styled(_fitted(page, contents))]
    return {type(o).__name__: o for o in sorted(objects, key=lambda o: len([*o.items()]))}, tags


@pytest.mark.parametrize("exact", [False, True])
@pytest.mark.parametrize("kind", ea9_fields.TYPES)
def test_an_unfinished_ea9_object_leaves_the_others_alone(kind: str, exact: bool) -> None:
    objects, tags = _objects_of_each_type()
    broken = _broken(replace(objects[kind], rect=Rect(10, 10, 300, 200), name="Whole"))
    other = push("Other", (330, 10, 100, 60), tag="Bit")
    pages = [ea9_objects.Screen(n, f"Page {n}", (obj, other)) for n, obj in enumerate(broken, 1)]
    project = replace(ea9_project(*pages), tags=tags | {"Bit": Tag("Bit", TagDataType.DISCRETE)})
    script = made_script(project, exact=exact)
    new = screens_of(script, project)
    names = [[o.name for o in page.objects if o.name != "ST_Page"] for page in new]
    assert all("Other" in found for found in names)
    assert sum(map(len, names)) + script.missing == 2 * len(broken)
    assert script.text.count("Missing:") >= script.missing


@pytest.mark.parametrize("exact", [False, True])
@pytest.mark.parametrize("separator", SEPARATORS, ids=ascii)
def test_no_text_of_an_ea9_project_becomes_code(separator: str, exact: bool) -> None:
    bad = f"é{separator}INJECTED()#{separator}INJECTED()"
    known = {
        name: replace(tag, tag_name=bad + name) for name, tag in ea9_fields.project()[1].items()
    }
    tags = {tag.tag_name: tag for tag in known.values()}

    def with_bad(value: Any) -> Any:
        if isinstance(value, str) and value:
            return bad + value if value in known else (bad + value)[:40]
        if type(value) is tuple:
            return tuple(map(with_bad, value))
        return value

    pages = []
    for page in ea9_fields.project()[0]:
        made: list[StyledObject | RawObject] = []
        for obj in _styled(page)[:1]:
            for prop in obj.SETTINGS:
                if (new := with_bad(old := get_field(obj, prop.path))) == old:
                    continue
                with contextlib.suppress(ValueError):  # `read_ea9` returns no such object.
                    obj = with_fields(obj, {prop.path: new})
            made.append(obj)
        made.append(RawObject(ObjectRecord("KeyButton", (1, 1, 9, 9), (Property(NAME, bad),))))
        pages.append(replace(page, title=bad + page.title, objects=tuple(made), note=bad))
    losses = (Loss(1, bad, bad, bad, bad, bad), Loss(None, bad, bad, bad))
    project = replace(ea9_project(*pages), tags=tags, losses=losses, path=Path("old.eap9"))
    script = made_script(project, exact=exact)
    assert script.missing
    assert "INJECTED" in script.text
    assert all(each.isprintable() for each in script.text.split("\n"))
    names = {node.id for node in ast.walk(ast.parse(script.text)) if isinstance(node, ast.Name)}
    assert "INJECTED" not in names
    assert len(screens_of(script, project)) == len(pages)


def test_an_ea9_script_keeps_the_numbers_and_the_page_color() -> None:
    page = StaticText(
        "ST_Page",
        Rect(0, 0, 800, 480),
        content=Caption(text="", back_color=GREEN, font=Font("Arial", 9)),
    )
    go = ChangeScreen("Go", Rect(10, 10, 90, 60), screen=7, content=Caption(text="Go"))
    project = ea9_project(
        ea9_objects.Screen(3, "Main", (page, go)), ea9_objects.Screen(7, "Other", ())
    )
    new = screens_of(format_script(project, exact=True), project)
    assert [s.number for s in new] == [3, 7]
    (button,) = (o for o in new[0].objects if isinstance(o, ChangeScreen))
    assert button.screen == 7
    pages = [o for o in new[0].objects if o.name == "ST_Page"]
    assert [get_field(o, "content.back_color") for o in pages] == [GREEN]


@pytest.mark.parametrize("exact", [False, True])
@pytest.mark.parametrize("cls", [AnalogMeter, BarMeter, Slider])
def test_an_ea9_scale_has_its_digits_or_its_scaling(cls: Any, exact: bool) -> None:
    """The bar and the gauge of a C-more Micro have neither. pycmore refuses digits with scaling."""
    scaling = Scaling(True, 0.0, 4095.0, 0.0, 150.0)
    raw = cls("Raw", Rect(10, 10, 300, 300), tag="W", range=Range(minimum=0.0, maximum=1500.0))
    scaled = cls("Scaled", Rect(400, 10, 300, 300), tag="W", scaling=scaling)
    digits = {"display.shown": True, "display.total_digits": 5, "display.fractional_digits": 1}
    bare = {"display.shown": False, "divisions.tick_numbers": False}
    limits = {"range.minimum": 0.0, "range.maximum": 150.0}
    page = ea9_objects.Screen(
        1, "Main", (with_fields(raw, digits), with_fields(scaled, bare | limits))
    )
    project = ea9_project(page, tags={"W": Tag("W", TagDataType.SIGNED_INT_16)})
    script = made_script(project, exact=exact)
    assert script.missing == 0
    calls = " ".join(script.text.split())
    # The operator reads 150.0 for the 1500 in the file of the first object.
    assert calls.count("limits=(0, 150)") == 2
    assert calls.count("digits=5, decimals=1") == 1
    contents = ProjectContents(project.tags, {1})
    made: Any = [o.fitted(contents) for o in _styled(screens_of(script.text, project)[0])[-2:]]
    first, second = sorted(made, key=lambda obj: obj.name)
    assert (first.range.maximum, second.range.maximum) == (1500, 150)
    assert (first.display.total_digits, first.display.fractional_digits) == (5, 1)
    assert (first.scaling.enabled, second.scaling) == (False, scaling)
    assert (second.display.shown, second.divisions.tick_numbers) == (False, False)


@pytest.mark.parametrize("exact", [False, True])
@pytest.mark.parametrize(("width", "size"), [(98, 16), (105, 17), (107, 18)])
def test_a_number_that_is_too_narrow_on_an_ea9_panel_gets_a_smaller_font(
    width: int, size: int, exact: bool
) -> None:
    """At 105 pixels, the EA9 editor leaves out the last digit of -8888.888 in this font. At 107, it shows them all."""
    font = Font("Arial", 18, bold=True)
    tags = [Tag("Flow", TagDataType.FLOATING_PT_32)]
    with Panel(PANEL_EA9_7IN, PLANT_LIGHT, tags=tags) as hmi, Screen(1, "Main", title_bar=False):
        numeric_display("", tag="Flow", decimals=3, at=(20, 60, 300, 40), style=Style(font=font))
    page = _fitted(hmi.screens[0], ProjectContents(hmi.tags, {1}))
    narrow = [replace(o, rect=replace(o.rect, width=width)) for o in _styled(page)]
    page = replace(page, objects=tuple(narrow))
    project = replace(ea9_project(page, tags=hmi.tags), panel=PANEL_EA9_7IN, screens=(page,))
    script = made_script(project, exact=exact)
    assert script.missing == 0
    # Without the smaller font, the script would stop here with an error.
    (made,) = [o for o in _styled(screens_of(script.text, project)[0]) if o.name != "ST_Page"]
    assert isinstance(made, NumericDisplay)
    # Without *exact*, the only object of a row gets the whole width of the row, so it needs no smaller font.
    assert not exact or (made.rect.width, made.value.font) == (width, replace(font, size=size))


def _mixed_project(micro: bool) -> ScreenProject:
    """Return a project with three screens that do not look like the standard theme."""
    size = PANEL_EA3_4IN if micro else PANEL_7IN
    look = replace(PLANT_LIGHT, page=Colors(text=0, back=33), frame="double")
    with Panel(size, look, tags=[Tag("A", TagDataType.DISCRETE)]) as hmi:
        with Screen(3, "Main", next="5"):
            button("Start", tag="A", settings={"off.back_color": 51})
        with Screen(4, "Pumps", theme=replace(look, page=Colors(text=0, back=40)), title_bar=False):
            lamp("Run", tag="A", at=(20, 30, 90, 60))
        with Screen(5, "5", title_bar=False):
            button("Stop", tag="A", at=(33, 40, 100, 70))
    contents = ProjectContents(hmi.tags, {3, 4, 5}, size.micro, size)
    pages = tuple(_fitted(page, contents) for page in hmi.screens)
    path = Path("old.mgp" if micro else "old.eap9")
    return ScreenProject(size, pages, hmi.tags, (), path=path)


@pytest.mark.parametrize("exact", [["Main", 4], ["4", "5"], (3, 4, 5), []], ids=str)
@pytest.mark.parametrize("micro", [False, True], ids=["ea9", "micro"])
def test_exact_keeps_only_the_screens_that_it_names(micro: bool, exact: Any) -> None:
    project = _mixed_project(micro)
    kept = {"Main": 3, "4": 4, "5": 5}
    numbers = {kept.get(str(each), each) for each in exact}
    old, tidy, mixed = (
        screens_of(format_script(project, exact=each), project) for each in (True, False, exact)
    )
    for page, whole, free, found in zip(project.screens, old, tidy, mixed, strict=True):
        assert found == (whole if page.number in numbers else free)
        assert whole.objects != free.objects
        if page.number in numbers:
            assert [o.rect for o in _styled(found)] == [o.rect for o in _styled(page)]
            assert found.settings == page.settings
            if not micro:
                (new, was) = (s.objects[0] for s in (found, page))
                assert get_field(new, "content.back_color") == get_field(was, "content.back_color")
    top = format_script(project, exact=exact).split('"""')[1]
    assert ("These screens look as they were" in top) == (0 < len(numbers) < 3)
    assert ("have another look" in top) == (0 < len(numbers) < 3)
    assert ("rows and columns place them" in " ".join(top.split())) == (len(numbers) < 3)
    assert ("Start" in top) == (3 not in numbers)  # Its color and its role.
    for page, number in zip(project.screens, (3, 4, 5), strict=True):
        new = number + 100 * micro
        listed = f'- screen {new} "{page.title}"' in top.splitlines()
        assert listed == (number in numbers and len(numbers) < 3)


@pytest.mark.parametrize(
    ("exact", "says"),
    [
        (["main"], 'The old project has no screen "main". Did you mean "Main"?'),
        ([103], 'The old project has no screen 103. Its screens are: 3 "Main", 4 "Pumps", 5 "5".'),
        (["6"], 'The old project has no screen "6". Its'),
        (["Two"], 'The screens 7, 8 have the title "Two". Pass the number.'),
        ("Main", "exact is 'Main'. Pass True, or a list"),
        (4, "exact is 4. Pass True, or a list"),
        ([True], "exact has True. Pass the title or the number of a screen."),
        ([4, "x\u2028"], r'has no screen "x\u2028".'),
    ],
)
def test_exact_with_a_screen_that_is_not_there(exact: Any, says: str) -> None:
    project = _mixed_project(micro=False)
    if exact == ["Two"]:
        more = (ea9_objects.Screen(7, "Two", ()), ea9_objects.Screen(8, "Two", ()))
        project = replace(project, screens=(*project.screens, *more))
    with pytest.raises(ValueError, match=re.escape(says)):
        made_script(project, exact=exact)


def test_the_number_comes_before_a_title_with_only_digits() -> None:
    pages = (
        ea9_objects.Screen(1, "2", ()),
        ea9_objects.Screen(2, "Two", ()),
        ea9_objects.Screen(3, "9", ()),
    )
    project = replace(ea9_project(*pages), tags={})
    assert '- screen 2 "Two"' in format_script(project, exact=["2"])
    assert '- screen 3 "9"' in format_script(project, exact=["9"])


def _objects_of(script: Script, project: ScreenProject) -> list[Any]:
    """Return the objects of the first screen that the finished *script* makes, without the page and the title bar."""
    assert not script.problems
    made = screens_of(script.text, project)[0].objects
    return [o for o in made if not (o.name or "").startswith("ST_")]


@pytest.mark.parametrize("exact", [False, True, ["Main"]], ids=str)
@pytest.mark.parametrize("name", [*(n for n in EA9_FONTS.other if n != "Classic"), "Comic Neue"])
def test_a_font_that_pycmore_cannot_write_becomes_arial(name: str, exact: Any) -> None:
    """If most objects have the font, the theme of the script has it too, and no trial of a call shows that."""
    small, large = stored_font(name, 11), stored_font(name, 40, bold=True)
    low = NumericDisplay("Low", Rect(10, 10, 200, 90), tag="W", value=ValueStyle(font=small))
    also = replace(low, name="Also", rect=Rect(10, 110, 200, 90))
    big = replace(low, name="Big", rect=Rect(250, 10, 400, 190), value=ValueStyle(font=large))
    project = ea9_project(
        ea9_objects.Screen(1, "Main", (low, also, big)), ea9_objects.Screen(2, "Two", ())
    )
    project = replace(project, tags={"W": Tag("W", TagDataType.SIGNED_INT_16)})
    script = made_script(project, exact=exact)
    fonts = {o.name: o.value.font for o in _objects_of(script, project)}
    assert fonts["Big"] == Font("Arial", 40, bold=True)
    assert (fonts["Low"] == fonts["Also"] == Font("Arial", 11)) == (exact is not False)
    assert f"\n- {name}\n" in script.text.split('"""')[1]
    said = comments(script.text)
    assert f'value.font was Font("{name}", 40, bold=True)' in said
    assert (f'value.font was Font("{name}", 11)' in said) == (exact is not False)


@pytest.mark.parametrize("exact", [True, ["Main"]], ids=str)
def test_classic_becomes_a_size_that_the_user_can_read(exact: Any) -> None:
    """The file has a number from 0 to 9 for the size of Classic, and Arial with that size would be too small."""
    small = ValueStyle(font=stored_font("Classic", 1))
    low = NumericDisplay("Low", Rect(10, 10, 200, 90), tag="W", value=small)
    project = ea9_project(ea9_objects.Screen(1, "Main", (low,)), ea9_objects.Screen(2, "Two", ()))
    project = replace(project, tags={"W": Tag("W", TagDataType.SIGNED_INT_16)})
    script = made_script(project, exact=exact)
    (made,) = _objects_of(script, project)
    assert made.value.font == Font("Arial", 12)
    assert 'Font("Classic", 1)' in comments(script.text)


def test_the_size_of_classic_does_not_make_the_others_large() -> None:
    small, usual = stored_font("Classic", 1), Font("Arial", 12)
    objects = [
        NumericDisplay(
            f"N{n}",
            Rect(10, 100 * n, 200, 90),
            tag="W",
            value=ValueStyle(font=usual if n == 3 else small),
        )
        for n in range(4)
    ]
    project = ea9_project(ea9_objects.Screen(1, "Main", tuple(objects)))
    project = replace(project, tags={"W": Tag("W", TagDataType.SIGNED_INT_16)})
    script = made_script(project)
    assert len({o.value.font for o in _objects_of(script, project)}) == 1


@pytest.mark.parametrize("exact", [False, True, ["Main"]], ids=str)
def test_a_font_that_is_too_large_gets_the_largest_size(exact: Any) -> None:
    sign = StaticText(
        "Sign", Rect(0, 0, 800, 480), content=Caption(text="I", font=stored_font("Arial", 501))
    )
    project = ea9_project(ea9_objects.Screen(1, "Main", (sign,)), ea9_objects.Screen(2, "Two", ()))
    script = made_script(project, exact=exact)
    assert screens_of(script.text, project)
    assert ('Font("Arial", 501)' in comments(script.text)) == (exact is not False)
    if exact:
        assert Font("Arial", 500) in [
            get_field(o, "content.font") for o in _styled(screens_of(script.text, project)[0])
        ]


def test_the_theme_is_what_its_line_in_the_script_makes() -> None:
    project = _mixed_project(micro=False)
    for exact in (True, ["Main", 4]):
        script = made_script(project, exact=exact)
        (line,) = re.findall(r"^(?:old_)?theme = (replace\(.*?^\))", script.text, re.M | re.S)
        numbers = {3, 4, 5} if exact is True else {3, 4}
        writer = _script._Writer(project, numbers, Path("screens.py"))
        assert eval(line, {**vars(screens), "replace": replace}) == writer.old


def _old_theme(*objects: StyledObject) -> screens.Theme:
    return _script._Writer(project_of(objects), {1}, Path("screens.py")).old


def test_a_color_that_no_theme_changes_decides_no_color_of_the_old_theme() -> None:
    entry = NumericEntry("N", Rect(10, 10, 100, 40), tag="W", value=ValueStyle(9, 10))
    # With every theme, a new gauge has the same color of its scale, and a new QR code is white.
    gauges = [AnalogMeter(f"G{n}", Rect(120 * n, 60, 110, 110), normal_color=19) for n in range(3)]
    codes = [QR(f"Q{n}", Rect(120 * n, 180, 90, 90), back_color=20) for n in range(3)]
    old = _old_theme(entry, *gauges, *codes)

    assert old.setpoint == Colors(9, 10)
    used = [getattr(old, f.name) for f in fields(old)]
    assert not {19, 20} & {n for c in used if isinstance(c, Colors) for n in (c.text, c.back)}


def test_the_two_marked_themes_have_no_color_and_no_font_in_common() -> None:
    writer = _script._Writer(project_of((push("Go", (10, 10, 100, 40)),)), {1}, Path("screens.py"))
    (one, marks), (two, others) = writer.marked_theme(0), writer.marked_theme(1)

    assert not marks.keys() & others.keys()
    # Each field with a color or a font has a mark for each of its parts, and `roles` has none.
    values = [getattr(one, f.name) for f in fields(one)]
    assert (
        len(marks)
        == len(others)
        == 1 + sum(2 if isinstance(value, Colors) else isinstance(value, Font) for value in values)
    )
    assert one.roles == two.roles == {}


def test_a_text_without_a_frame_does_not_decide_the_frame_of_the_old_theme() -> None:
    texts = [StaticText(f"T{n}", Rect(120 * n, 60, 90, 30), frame=Frame.NONE) for n in range(3)]
    old = _old_theme(push("Go", (10, 10, 100, 40), frame=Frame.THREE_D_1), *texts)

    assert old.frame == Frame.THREE_D_1


@pytest.mark.parametrize("exact", [False, True])
@pytest.mark.parametrize("seconds", [0.5, 1.5])
def test_a_button_of_an_ea9_project_keeps_its_delays(seconds: float, exact: bool) -> None:
    """The EA9 editor leaves out 0.5 seconds, because that is its default."""
    has = None if seconds == 0.5 else seconds
    options = {"action": ButtonAction.MOMENTARY_ON, "tag": "Bit"}
    both = {"release_delay": True, "release_delay_seconds": has}
    both |= {"press_delay": True, "press_delay_seconds": has}
    # The seconds of a delay that is off have no effect.
    off = {"press_delay_seconds": 3.0, "release_delay_seconds": 3.0}
    page = (
        push("Both", (10, 10, 100, 60), **options, **both),
        push("Off", (150, 10, 100, 60), **options, **off),
    )
    project = ea9_project(
        ea9_objects.Screen(1, "Main", page), tags={"Bit": Tag("Bit", TagDataType.DISCRETE)}
    )
    script = made_script(project, exact=exact)
    found = {o.name: o for o in _objects_of(script, project)}
    values = {n: [get_field(o, path) for path in both] for n, o in found.items()}
    assert values["Both"] == [True, seconds, True, seconds]
    assert not values["Off"][0] and not values["Off"][2]
    assert "delay" not in comments(script.text) + script.text.split('"""')[1]


def test_a_release_delay_is_no_protection() -> None:
    """C-more Micro has none. The operator can press the button at once, with it and without it."""
    late = push("Late", (10, 10, 100, 60), release_delay=True, action=ButtonAction.MOMENTARY_ON)
    code = format_script(project_of((late,)))
    assert "release_delay was True" in comments(code)
    assert "anyone at the panel" not in " ".join(code.split())


@pytest.mark.parametrize("exact", [False, True])
def test_the_empty_text_that_colors_the_page_gets_no_comment(exact: bool) -> None:
    look = replace(PLANT_LIGHT, page=Colors(text=5, back=33), label_font=Font("Verdana", 14))
    with Panel(PANEL_7IN, look, tags=[]) as hmi, Screen(1, "Main"):
        text("Hello")
    project = ea9_project(
        *(_fitted(p, ProjectContents({}, {1})) for p in hmi.screens), tags={}, model="EA9-T7CL"
    )
    said = comments(format_script(project, exact=exact)).partition("workspace= names")[0]
    said = said.removeprefix("The pictures and the new project go into the folder of this script. ")
    assert said == ("The look that most objects of the old project have " if exact else "")


@pytest.mark.parametrize("exact", [False, True])
def test_a_list_of_every_screen_says_what_is_lost(exact: bool) -> None:
    pages = ScreenSelector("Go", Rect(10, 10, 400, 200), all_screens=True)
    project = ea9_project(
        ea9_objects.Screen(1, "Main", (pages,)), ea9_objects.Screen(2, "Two", ()), tags={}
    )
    code = format_script(project, exact=exact)
    assert "The old list showed every screen, also one that you add later." in comments(code)
    assert "all_screens" not in code
    assert 'to=["Main", "Two"]' in code


def test_an_ea9_script_names_what_it_cannot_make() -> None:
    (page,) = (s for s in ea9_fields.project()[0] if s.title == "ShowPopupWindow")
    script = made_script(ea9_project(page))
    assert script.missing == len(page.objects)
    said = comments(script.text)
    assert said.count("Missing:") >= len(page.objects)
    assert "Popup()" in said


def test_the_note_names_a_window_that_had_a_password() -> None:
    """In C-more 9.03, a window opens without a password, also if its screen has a group."""
    with Panel(PANEL_7IN) as hmi:
        with Screen(1, "Main"):
            screen_button("Setup", to="Setup")
        with Popup(2, "Setup", tag="Show_Setup"):
            text("Here")
    main, window = hmi.screens
    locked = replace(window, settings=page_settings(15, PasswordGroups.MANAGERS))
    code = format_script(ea9_project(main, locked, tags=hmi.tags))
    top = " ".join(code.partition("\nfrom ")[0].split())
    assert (
        "So pass password= to each Screen that opens such a window. The start screen opens" in top
    )
    assert '- screen 2 "Setup": password="Managers"' in top
    plain = format_script(ea9_project(main, window, tags=hmi.tags))
    assert "without a password" not in plain


def _with_pictures(*pictures: Picture | None, **options: Any) -> ScreenProject:
    """Return a project with a picture of 60 x 40 pixels for each of *pictures*."""
    objects = [
        StaticBitmap(f"P{n}", Rect(10 + 70 * n, 10, 60, 40), picture=each, **options)
        for n, each in enumerate(pictures)
    ]
    return project_of(tuple(objects))


BLUE = Picture(30, 20, bytes((0, 0, 200)) * 600)


def _shown(script: Script) -> list[PictureFile]:
    return [decode_file(data) for data in script.pictures.values()]


def test_the_name_in_the_project_is_not_in_the_name_of_a_file(tmp_path: Path) -> None:
    # An old project can name a picture as somebody likes. A file of that name could be anywhere.
    names = ("../../up", "C:\\Windows\\x", "a:b?*", "NUL", "", "\0", "x" * 40)
    objects = [
        StaticBitmap(
            "A", Rect(10, 10 + 30 * n, 30, 20), picture=replace(BLUE, pixels=bytes((n, 0, 0)) * 600)
        )
        for n in range(len(names))
    ]
    renamed = [
        replace(obj, name=name) if name.strip() and "\0" not in name else obj
        for obj, name in zip(objects, names, strict=True)
    ]
    script = made_script(project_of(tuple(renamed)), target=tmp_path / "line 3.py")
    assert [*script.pictures] == [
        tmp_path / f"line 3_picture_{n}.png" for n in range(1, len(names) + 1)
    ]


def test_equal_pictures_have_one_file(tmp_path: Path) -> None:
    script = made_script(_with_pictures(BLUE, BLUE), target=tmp_path / "s.py")
    assert [*script.pictures] == [tmp_path / "s_picture_1.png"]
    assert script.text.count("s_picture_1.png") == 2


def test_a_file_shows_what_the_micro_shows(tmp_path: Path) -> None:
    """`picture` fills the room of the object in the shape of the file, so the file has what else the object does."""

    def file(**options: Any) -> PictureFile:
        (found,) = _shown(made_script(_with_pictures(BLUE, **options), target=tmp_path / "s.py"))
        return found

    assert (file(stretch=True, keep_ratio=True).width, file(stretch=True).width) == (30, 60)
    own = file()
    assert (own.width, own.height) == (60, 40)
    assert own.alpha is not None
    # The picture is in the middle, at (15, 10), and the rest is clear.
    solid = [(n % 60, n // 60) for n, part in enumerate(own.alpha) if part]
    assert (solid[0], solid[-1], len(solid)) == ((15, 10), (44, 29), 600)
    corner = file(alignment=Alignment.TOP_LEFT).alpha
    assert corner is not None and corner[0] == 255 and corner[-1] == 0


def test_a_picture_that_pycmore_cannot_read_is_missing() -> None:
    script = made_script(_with_pictures(BLUE, None))
    assert (script.missing, len(script.pictures)) == (1, 1)
    assert "StaticBitmap 'P1'. pycmore cannot read its picture." in script.text


def _files(obj: StyledObject) -> tuple[PictureFile, ...]:
    found = obj.picture_files()
    assert found
    return found


def _ea9_pictures(*objects: StyledObject) -> ScreenProject:
    tags = {name: Tag(name, TagDataType.DISCRETE) for name in ("Bit", "Lit")}
    tags["W"] = Tag("W", TagDataType.UNSIGNED_INT_16)
    return ea9_project(ea9_objects.Screen(1, "Main", objects), tags=tags)


# Four colors, one of them white, in a shape that no object here has.
_COLORS = bytes((200, 0, 0)) * 15 + bytes((0, 0, 200)) * 15 + bytes((0, 90, 0)) * 15
MIXED = Picture(30, 20, (_COLORS + bytes((255,) * 45)) * 10)
_CLEAR: dict[str, Any] = {"transparent": True, "transparent_color": (200, 0, 0)}
_ON, _OFF = Image(MIXED, 12, **_CLEAR), Image(BLUE, 12, True, True)
_STATES: dict[str, Any] = {
    "values": (0, 3),
    "pictures": (BLUE, MIXED),
    "stretch": (True, False),
    "keep_ratio": (False, False),
    "back_colors": (255, 33),
    "transparent": (False, True),
    "transparent_colors": ((255, 255, 255), (200, 0, 0)),
}
EA9_PICTURES: dict[str, StyledObject] = {
    "own size": StaticBitmap("P", Rect(10, 10, 60, 40), picture=MIXED),
    "corner": StaticBitmap(
        "P", Rect(10, 10, 60, 40), picture=MIXED, alignment=Alignment.BOTTOM_RIGHT, **_CLEAR
    ),
    "white": StaticBitmap("P", Rect(10, 10, 60, 40), picture=MIXED, transparent=True),
    "stretched": StaticBitmap("P", Rect(10, 10, 20, 50), picture=MIXED, stretch=True),
    "in its shape": StaticBitmap(
        "P", Rect(10, 10, 60, 90), picture=MIXED, stretch=True, keep_ratio=True, angle=180
    ),
    "condition": AnimationBitmap(
        "P", Rect(10, 10, 60, 40), picture=MIXED, visibility=shown_if("Bit"), **_CLEAR
    ),
    "animation without a condition": AnimationBitmap("P", Rect(10, 10, 60, 40), picture=MIXED),
    # The editor leaves out the frame if it is the default one.
    "bit": DynamicBitmap("P", Rect(10, 10, 90, 80), tag="Bit", on=_ON, off=_OFF),
    "one state": DynamicBitmap("P", Rect(10, 10, 90, 80), tag="Bit", on=_ON, frame=0),
    "numbers": MultiStateBitmap("P", Rect(10, 10, 90, 80), tag="W", frame=0, **_STATES),
    "button": BitmapButton(
        "P",
        Rect(10, 10, 140, 120),
        tag="Bit",
        lamp="Lit",
        action=ButtonAction.TOGGLE,
        on=_ON,
        off=_OFF,
        label=Label(True, "Pump", font=Font("Arial", 12)),
    ),
}


@pytest.mark.parametrize("exact", [False, True])
@pytest.mark.parametrize("old", EA9_PICTURES.values(), ids=[*EA9_PICTURES])
def test_a_picture_of_an_ea9_project_looks_the_same(old: Any, exact: bool) -> None:
    project = _ea9_pictures(old)
    script = made_script(project, exact=exact)
    assert script.missing == 0
    assert "Different" not in script.text
    (new,) = (o for o in _styled(screens_of(script, project)[0]) if o.name != "ST_Page")
    assert isinstance(new, _Bitmap)
    if exact:
        usual = {path: value for path, value in ea9_defaults(old).items() if path == "frame"}
        old = with_fields(old, usual)
        assert (new.rect, new.shown_frame()) == (old.rect, old.shown_frame())
        # The new object shows each file as it is, and `picture_files` gives it back.
        names = re.findall(r"screens_picture_\d+\.png", script.text)
        saved = tuple(decode_file(script.pictures[Path(name)]) for name in names)
        assert _files(new) == saved
        assert saved == _files(old)


def test_a_picture_that_c_more_reduces_has_mixed_colors() -> None:
    """C-more 9.03 mixes the pixels. C-more Micro leaves some of them out."""
    stripes = Picture(60, 40, (bytes((255, 0, 0)) + bytes((0, 0, 255))) * 1200)
    small = StaticBitmap("P", Rect(10, 10, 30, 40), picture=stripes, stretch=True)
    (mixed,) = _files(small)
    (left_out,) = _files(replace(small, micro=True))
    assert (mixed.width, mixed.height, mixed.pixels[:3]) == (30, 40, bytes((128, 0, 128)))
    assert left_out.pixels[:3] == bytes((255, 0, 0))


def test_an_object_larger_than_every_panel_has_a_file() -> None:
    huge = StaticBitmap("P", Rect(0, 0, 9000, 20), picture=BLUE)
    assert [file.width for file in _shown(made_script(_ea9_pictures(huge)))] == [2048]


def test_an_ea9_script_says_what_a_picture_cannot_do() -> None:
    turned = StaticBitmap("Turned", Rect(10, 10, 60, 40), picture=BLUE, angle=90)
    places = Property(0xA2D6, ((0, 0), (1, 4)))
    placed = MultiStateBitmap("Placed", Rect(100, 10, 60, 40), tag="W", extra=(places,), **_STATES)
    said = comments(format_script(_ea9_pictures(turned, placed), exact=True))
    assert "Different in the old project: angle was 90." in said
    assert "BMPALIGNMENTARRAY was" in said


def _made(obj: StyledObject, micro: bool, exact: bool) -> tuple[Any, Script]:
    """Return the object that the script for a project with only *obj* makes, and the script."""
    project = _ea9_pictures(obj)
    if micro:
        project = replace(project_of((obj,)), tags=project.tags)
    script = made_script(project, exact=exact)
    assert script.missing == 0
    kind = type(obj)
    (new,) = (o for o in _styled(screens_of(script, project)[0]) if isinstance(o, kind))
    return new, script


def _of_each_state(obj: Any) -> dict[int, tuple[Any, ...]]:
    """Return the back color and the first pixel of each state by its number."""
    pixels = [file.pixels[:3] for file in _files(obj)]
    return dict(zip(obj.values, zip(obj.back_colors, pixels, strict=True), strict=True))


# A picture for each number, with another first pixel in each.
_PURPLE = Picture(30, 20, bytes((90, 0, 90)) * 600)
_STRETCHED: dict[str, Any] = {"stretch": (True,) * 3, "keep_ratio": (True,) * 3}


@pytest.mark.parametrize("micro", [False, True])
@pytest.mark.parametrize("exact", [False, True])
def test_the_states_of_a_picture_can_have_any_order(micro: bool, exact: bool) -> None:
    old = MultiStateBitmap(
        "P",
        Rect(10, 10, 90, 60),
        tag="W",
        frame=0,
        values=(9, 2, 5),
        pictures=(BLUE, MIXED, _PURPLE),
        back_colors=(255, 33, 44),
        **_STRETCHED,
    )
    new, script = _made(old, micro, exact)
    assert new.values == (2, 5, 9)
    assert "Different" not in script.text
    seen, was = _of_each_state(new), _of_each_state(old)
    assert {n: pixel for n, (_, pixel) in seen.items()} == {n: p for n, (_, p) in was.items()}
    if exact:
        assert seen == was


@pytest.mark.parametrize("micro", [False, True])
def test_the_first_picture_of_a_number_is_the_one_in_the_script(micro: bool) -> None:
    """The simulators of an EA3-T4CL and of a CM5-T4W showed the first one."""
    old = MultiStateBitmap(
        "P",
        Rect(10, 10, 90, 60),
        tag="W",
        frame=0,
        values=(5, 2, 5),
        pictures=(BLUE, MIXED, _PURPLE),
        back_colors=(255, 33, 44),
        **_STRETCHED,
    )
    new, script = _made(old, micro, exact=True)
    assert _of_each_state(new) == {2: (33, MIXED.pixels[:3]), 5: (255, BLUE.pixels[:3])}
    assert len(script.pictures) == 2
    said = comments(script.text)
    assert "The old object had more than one picture for 5. C-more shows the first one" in said
    assert "Different" not in script.text


@pytest.mark.parametrize(
    ("numbers", "colors", "result"),
    [
        ((5, 2, 5), (11, 22), None),
        ((5, 2, 7), (11,), None),
        ((5, 2, 7), (11, 22, 33, 44), (22, 11, 33, 44)),
        ((2, 5, 7), (11,), (11,)),
    ],
)
def test_each_color_of_a_damaged_picture_stays_at_its_number(
    numbers: tuple[int, ...], colors: tuple[int, ...], result: tuple[int, ...] | None
) -> None:
    old = MultiStateBitmap(
        "P", Rect(10, 10, 90, 60), values=numbers, pictures=(BLUE,) * 3, back_colors=colors
    )
    new, said = _script._one_state_each(old)
    assert get_field(new, "back_colors") == result
    gone = "The old file has too few values for back_colors, so they are not here."
    assert (gone in said) == (result is None)


def test_the_first_text_of_a_number_is_the_one_in_the_script() -> None:
    fonts = tuple(Font("Arial", size) for size in (12, 14, 16))
    old = MultiStateIndicator(
        "T",
        Rect(10, 10, 200, 60),
        tag="W",
        number_type=1,
        numbers=(5, 5, 2),
        used=(True,) * 3,
        texts=("Fill", "Never", "Empty"),
        text_colors=(1, 2, 3),
        back_colors=(11, 12, 13),
        fonts=fonts,
    )
    new, script = _made(old, micro=False, exact=True)
    found = (new.numbers, new.texts, new.text_colors, new.back_colors, new.fonts)
    # A text that is too large gets a smaller font, and none of these is.
    assert found == ((5, 2), ("Fill", "Empty"), (1, 3), (11, 13), (fonts[0], fonts[2]))
    assert "had more than one text for 5. C-more shows the first one" in comments(script.text)


def test_a_large_picture_changes_its_size_only_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """It takes about a second, and the script writer runs each call several times."""
    sizes: list[tuple[int, int]] = []
    resized = _images._resized

    def counted(file: PictureFile, width: int, height: int) -> Any:
        sizes.append((file.width, file.height))
        return resized(file, width, height)

    monkeypatch.setattr(_images, "_resized", counted)
    big = Picture(700, 90, bytes((1, 99, 7)) * 63000)
    old = StaticBitmap("P", Rect(10, 10, 350, 45), picture=big, stretch=True, keep_ratio=True)
    _made(old, micro=True, exact=True)
    # The test runs the script again, and the new picture is remembered.
    assert sizes == [(700, 90)]


@pytest.mark.parametrize("flag", [0x15AB, 0x15DD, 0x160F], ids=["moves", "grows", "turns"])
def test_an_animation_that_no_call_can_make_is_a_comment(flag: int) -> None:
    rect, still = Rect(10, 10, 60, 40), Property(flag, False)
    objects = (
        AnimationBitmap("Moves", rect, picture=BLUE, extra=(Property(flag, True),)),
        AnimationBitmap("Many", replace(rect, x=100), count=3),
        AnimationBitmap("Still", replace(rect, x=200), picture=MIXED, extra=(still,)),
    )
    project = _ea9_pictures(*objects)
    script = made_script(project, exact=True)
    assert script.missing == 2
    said = comments(script.text)
    assert "Missing: A tag moves the old picture, turns it or changes its size" in said
    # The picture is a file too, for the case that the user wants it without the animation.
    assert '# picture(HERE / "screens_picture_1.png", name="Moves"' in script.text
    assert "AnimationBitmap 'Many'. It shows several pictures in turn" in said
    assert len(script.pictures) == 2
    assert [o.name for o in _styled(screens_of(script, project)[0])] == ["ST_Page", "Still"]


def test_read_ea9_changes_no_setting_of_a_picture() -> None:
    """C-more 9.03 ignores `keep_ratio` without `stretch`. C-more Micro stretches the picture then."""
    obj = DynamicBitmap("P", Rect(10, 10, 60, 40), tag="Bit", on=Image(BLUE, keep_ratio=True))
    read, notes = obj.as_read(ProjectContents({}, {1}))
    assert (read, notes) == (obj, [])
    on, _ = _files(read)
    assert (on.width, on.height) == (60, 40)


def test_write_script_saves_no_picture_twice(tmp_path: Path) -> None:
    project, path = _with_pictures(BLUE), tmp_path / "s.py"
    write_script(path, project)
    write_script(path, project)
    assert sorted(each.name for each in tmp_path.iterdir()) == ["s.py", "s_picture_1.png"]
    # Another program can make a file between the choice of the name and the write.
    script = made_script(project, target=path)
    (file,) = script.pictures
    file.write_text("mine", "utf-8")
    with pytest.raises(FileExistsError):
        script.save_pictures()
    assert file.read_text("utf-8") == "mine"


def test_a_call_has_the_numbers_and_the_lamp_of_its_object() -> None:
    def up_down(name: str, x: int, adds: float, subtracts: float) -> IncDecValue:
        rect = Rect(x, 10, 90, 60)
        numbers = {"add_amount": adds, "subtract_amount": subtracts, "data_type": "unsigned"}
        return with_fields(IncDecValue(name, rect, read_tag="N", write_tag="N"), numbers)

    face, texts = Caption(text="Go"), ("Hand", "Off", "Auto")
    subtracts = replace(
        up_down("UD 3", 310, 5, 2),
        object_style=UpDownStyle.ONE_BUTTON,
        operation=StepOperation.SUBTRACT,
        content=face,
        range=Range(enabled=True, minimum=4, maximum=90),
    )
    selector = RadioButton(
        "Mode", Rect(10, 110, 390, 60), tag_option=TagOption.WORD_TAG, tags=("C",)
    )
    objects = (
        IndicatorButton("LB", Rect(10, 10, 90, 60), tag="RUN", lamp="LIT", on=face, off=face),
        up_down("UD 1", 110, 5, 5),
        up_down("UD 2", 210, 5, 2),
        subtracts,
        replace(selector, button_count=3, on_texts=texts, off_texts=texts),
    )
    tags = {name: Tag(name, TagDataType.DISCRETE) for name in ("RUN", "LIT")}
    tags |= {name: Tag(name, TagDataType.UNSIGNED_INT_16) for name in ("N", "C")}
    code = format_script(replace(project_of(objects), tags=tags), exact=True)
    calls = " ".join(code.split()).replace("( ", "(")
    assert 'button("Go", tag="RUN", lamp="LIT", action="toggle", name="LB"' in calls
    assert 'up_down("", tag="N", step=5, name="UD 1", ' in calls
    assert 'up_down("", tag="N", step=5, name="UD 2", ' in calls
    # One step cannot hold two numbers, but a button that only subtracts has one.
    assert calls.count("subtract_amount was") == calls.count("subtract_amount was 2.") == 1
    assert 'tag="N", step=2, limits=(4, 90), name="UD 3"' in calls
    assert '"operation": "subtract"' in calls
    assert 'tag="C", states={1: "Hand", 2: "Off", 4: "Auto"}, name="Mode"' in calls


@pytest.mark.parametrize("exact", [False, True])
def test_a_setting_with_two_values_refuses_only_its_object(exact: bool) -> None:
    """`read_micro` then leaves the field empty and keeps both values in `extra`."""
    ids = {prop.path: prop.id for prop in PushButton.SETTINGS}
    both = tuple(Property(ids["off.alignment"], number) for number in (3, 5))
    odd = with_fields(push("Odd", (10, 10, 100, 60), extra=both), {"off.alignment": None})
    project = project_of((odd, push("Go", (150, 10, 100, 60))))
    assert "Odd" in to_svg(project.screens[0], PANEL_EA3_4IN)
    script = made_script(project, exact=exact)
    assert script.missing == 0
    said = "Different in the old project: off.alignment was 3, off.alignment (again) was 5."
    assert (said in comments(script.text)) == exact


# What write_micro refuses


@windows
@pytest.mark.usefixtures("_writes")
@pytest.mark.parametrize(
    ("tags", "says"),
    [
        (
            [Tag("X", TagDataType.DISCRETE, "V1", Device(100, "PLC1"))],
            'Device(100, "PLC1"), a PLC that is not a CLICK',
        ),
        ([Tag("CLOCK", TagDataType.DISCRETE, "SC5", Device("click serial"))], "Tag 'CLOCK':"),
    ],
    ids=["another PLC", "another bank"],
)
def test_the_script_says_first_that_write_micro_refuses_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, tags: list[Tag], says: str
) -> None:
    monkeypatch.chdir(tmp_path)
    project = project_of(tuple(push("Go", (10, 10, 90, 60), tag=tag.tag_name) for tag in tags))
    project = replace(project, tags=project.tags | {tag.tag_name: tag for tag in tags})
    script = made_script(project)
    top = " ".join(script.text.partition("\nfrom ")[0].split())
    assert top.startswith(
        '"""The screens of old.mgp. write_micro refuses this project, so the last'
    )
    assert says in top
    (problem,) = script.problems
    # There is no old.mgp here.
    code = script.text.replace(', workspace=HERE / "old.mgp"', "")
    with pytest.raises(ValueError, match=re.escape(problem)):
        execute(code, project, {})
    assert (tmp_path / "preview tidy" / "101 - Page 1.svg").exists()


@windows
@pytest.mark.usefixtures("_writes")
def test_a_script_that_works_has_no_problems() -> None:
    script = made_script(project_of((push("Go", (10, 10, 90, 60)),)))
    assert (script.missing, script.problems) == (0, ())
    assert "refuses" not in script.text


# Shapes, title bars and screens


@pytest.mark.parametrize("case", ["fits", "gets another size", "no rows"])
def test_a_frame_has_the_same_objects_inside_it(case: str) -> None:
    fits = case == "fits"
    lit = Caption(text="ON", font=Font("Arial", 9))

    def light(name: str, x: int) -> IndicatorLight:
        return IndicatorLight(name, Rect(x, 40 if fits else 90, 90, 60), tag="A", on=lit, off=lit)

    frame = Rect(0, 0, 480, 140) if fits else Rect(130, 60, 210, 90)
    inside = (light("L1", 140), light("L2", 240))
    below = [push(n, (x, 190, 100, 70)) for n, x in (("Start", 10), ("Stop", 120))]
    if case == "no rows":  # Four buttons around a gap. No line goes between them.
        places = (10, 155, 150, 45), (170, 155, 60, 70), (80, 235, 150, 33), (10, 210, 60, 58)
        names = ("Start", "Stop", "Up", "Down")
        below = [push(n, rect) for n, rect in zip(names, places, strict=True)]
    frame = Rectangle("Frame", frame, fill=False)
    code = format_script(project := project_of((frame, *inside, *below)))
    [new] = screens_of(code, project)
    rects = {o.name: o.rect for o in _styled(new)}
    frame_now = next(o.rect for o in new.objects if isinstance(o, Rectangle))
    lamps = [o.rect for o in new.objects if isinstance(o, IndicatorLight)]
    assert len(lamps) == 2
    for lamp_now in lamps:
        assert frame_now.x <= lamp_now.x and lamp_now.right <= frame_now.right
        assert frame_now.y <= lamp_now.y and lamp_now.bottom <= frame_now.bottom
    assert not any(rects[name].y < frame_now.bottom for name in ("Start", "Stop"))
    assert (OLD_PLACES in comments(code)) == (case == "no rows")
    # The top does not speak of other places if no screen has them.
    assert ("The places and the sizes of the objects differ" in code) == (case != "no rows")


def test_two_frames_beside_each_other_have_rows() -> None:
    def station(name: str, x: int) -> tuple[StyledObject, ...]:
        lit = Caption(text="ON", font=Font("Arial", 9))
        return (
            Rectangle(f"Frame {name}", Rect(x, 64, 232, 200), fill=False),
            push(f"Start {name}", (x + 8, 72, 100, 60)),
            push(f"Stop {name}", (x + 120, 72, 100, 60)),
            IndicatorLight(f"Runs {name}", Rect(x + 8, 150, 100, 60), tag="B", on=lit, off=lit),
            NumericDisplay(f"Speed {name}", Rect(x + 120, 150, 100, 60), tag="W", total_digits=3),
        )

    with Panel(PANEL_EA3_4IN) as hmi, Screen(1, "Pumps"):
        pass
    page = hmi.screens[0]
    page = replace(page, objects=(*page.objects, *station("1", 4), *station("2", 244)))
    code = format_script(project := project_of(page))
    assert "with row(" in code and OLD_PLACES not in comments(code)
    assert 'Screen(101, "Pumps"):' in code
    rects = {o.name: o.rect for o in _styled(screens_of(code, project)[0])}
    for number, other in (("1", "2"), ("2", "1")):
        frame = rects[f"Frame {number}"]
        for name in ("Start", "Stop", "Runs", "Speed"):
            inside, outside = rects[f"{name} {number}"], rects[f"{name} {other}"]
            assert frame.x < inside.x and inside.right < frame.right
            assert frame.y < inside.y and inside.bottom < frame.bottom
            assert outside.right <= frame.x or outside.x >= frame.right
    assert rects["Frame 1"].right <= rects["Frame 2"].x


@pytest.mark.parametrize("exact", [False, True])
@pytest.mark.parametrize("links", [{"back": 2}, {"next": 2}, {"back": 2, "next": 3}], ids=str)
def test_back_and_next_stay_in_the_title_bar(links: dict[str, Any], exact: bool) -> None:
    with Panel(PANEL_EA3_4IN, tags=[Tag("A", TagDataType.DISCRETE)]) as hmi:
        with Screen(1, "Main", **links):
            button("Go", tag="A")
        for number in (2, 3):
            with Screen(number, f"Page {number}"):
                button("Go", tag="A")
    project = project_of(*hmi.screens)
    code = format_script(project, exact=exact)
    titles = "".join(f', {name}="Page {to}"' for name, to in links.items())
    assert f'with Screen(101, "Main"{titles}):' in code
    assert "single objects" not in code
    new = screens_of(code, project)[0]
    assert [o.name for o in new.objects] == [o.name for o in hmi.screens[0].objects]
    targets = [o.screen for o in new.objects if isinstance(o, ChangeScreen)]
    assert targets == [100 + to for to in links.values()]


def test_another_title_bar_is_named() -> None:
    with Panel(PANEL_EA3_4IN, tags=[Tag("A", TagDataType.DISCRETE)]) as hmi:
        with Screen(1, "Main"):
            with title_bar():
                lamp("", tag="A")
            button("Go", tag="A")
    code = format_script(project := project_of(*hmi.screens), exact=True)
    assert "The parts of the old title bar are single objects here" in comments(code)
    assert len(screens_of(code, project)[0].objects) == len(hmi.screens[0].objects)


def test_a_project_without_screens_is_refused() -> None:
    with pytest.raises(ValueError, match="has no screens"):
        made_script(project_of())


def test_only_a_missing_object_counts_as_missing() -> None:
    project = project_of((push("# Missing: ", (10, 10, 200, 60)),))
    script = made_script(project)
    assert isinstance(script, Script)
    assert (script.missing, "cannot make" in script.text) == (0, False)


def test_unknown_bytes_of_a_screen_are_named() -> None:
    head = bytearray(_base(CLICK_PROTOCOL).screens[0][:300])
    known = screen_of(1, head=bytes(head))
    head[100] = 1
    unknown = screen_of(2, head=bytes(head))
    code = format_script(project_of(known, unknown))
    before, _, after = code.partition("Screen(102")
    assert "bytes that pycmore cannot read" not in before
    assert "bytes that pycmore cannot read" in comments(after)


def test_a_reason_reads_as_a_sentence() -> None:
    lamp_without_tag = IndicatorLight("Lamp", Rect(10, 10, 90, 60), on=Caption(text="ON"))
    assert "pycmore refuses this call: tag= is missing." in comments(
        format_script(project_of((lamp_without_tag,)))
    )


# What the file has and pycmore cannot hold


def odd_projects(kind: str) -> Iterator[tuple[str, ScreenProject]]:
    """Yield a project for each setting of *kind*, with an object whose file has an odd value there."""
    other = StaticText("Other", Rect(330, 200, 100, 40), content=Caption(text="Other"))
    done = set()
    for _, key, obj, losses in test_micro_sweep.readings(kind):
        if key in done or not isinstance(obj, StyledObject):
            continue
        if all(each.no_effect for each in obj.unread):
            continue
        done.add(key)
        page = screen_of(1, (replace(obj, rect=Rect(10, 10, 300, 150)), other))
        losses = tuple(replace(loss, screen=1) for loss in losses)
        project = replace(project_of(page, screen_of(2)), tags=test_micro_sweep.TAGS, losses=losses)
        yield next(each.setting for each in obj.unread if not each.no_effect), project


@pytest.mark.parametrize("kind", TYPES)
def test_a_value_that_no_field_holds_is_a_comment_at_its_object(kind: str) -> None:
    count = 0
    for setting, project in odd_projects(kind):
        for exact in (False, True):
            script = made_script(project, exact=exact)
            count += 1
            new = _styled(screens_of(script, project)[0])
            texts = [o.content.text for o in new if isinstance(o, StaticText)]
            assert "Other" in texts, setting
            # The number of a setting without a name says nothing to the reader.
            said = "does not know a setting of" if setting.startswith("0x") else setting
            assert script.missing or said in comments(script.text), setting
            assert script.missing <= 1, setting
    assert count
    assert kind != "StaticText" or count > 10


@pytest.mark.parametrize("exact", [False, True])
def test_a_text_in_a_symbol_font(exact: bool) -> None:
    """The font list of the file says that the font has the character set 2, as Wingdings does."""
    why = "The font is 'Wingdings' with the character set 2, and pycmore cannot write it."
    odd = StaticText(
        "Arrow",
        Rect(10, 10, 100, 60),
        content=Caption(text="à"),
        unread=(Unread("content.font", 2, why, None),),
    )
    small = replace(odd, name="Small", rect=Rect(150, 10, 100, 60), unread=())
    small = replace(small, content=Caption(text="Small", font=Font("Arial", 9)))
    code = format_script(project := project_of((odd, small)), exact=exact)
    said = f"Different in the old project: content.font was 2. About content.font: {why}"
    assert said in comments(code)
    assert len(screens_of(code, project)[0].objects) == 2


@pytest.mark.parametrize("exact", [False, True])
@pytest.mark.parametrize("first", [False, True])
@pytest.mark.parametrize("name", ["ST_Title", "ST_TitleBar", "SB_Back"])
def test_an_object_with_the_name_of_a_part_of_the_title_bar(
    name: str, first: bool, exact: bool
) -> None:
    with Panel(PANEL_EA3_4IN, tags=[Tag("A", TagDataType.DISCRETE)]) as hmi:
        for number in (1, 2):
            with Screen(number, f"Page {number}", back=3 - number):
                button("Go", tag="A")
    page = hmi.screens[0]
    part = next(o for o in _styled(page) if o.name == name)
    raw = RawObject(ObjectRecord("TxScrollText", (10, 200, 90, 260), (Property(NAME, name),)))
    twins = (replace(part, rect=Rect(300, 180, 100, 60)), raw)
    objects = (*twins, *page.objects) if first else (*page.objects, *twins)
    project = project_of(replace(page, objects=objects), hmi.screens[1])
    script = made_script(project, exact=exact)
    assert 'with Screen(101, "Page 1", back="Page 2"):' in script.text
    assert script.missing == 1
    assert len(screens_of(script.text, project)[0].objects) + script.missing == len(objects)


def test_a_broken_object_of_a_known_type_has_the_reason_of_read_micro() -> None:
    raw = RawObject(ObjectRecord("TxIndicatorButton", (10, 10, 11, 11), (Property(NAME, "LB"),)))
    why = "It has no valid name, size or number of digits, so it is a RawObject."
    project = replace(project_of((raw,)), losses=(Loss(1, "IndicatorButton", "LB", why),))
    said = comments(format_script(project))
    assert f"Missing: IndicatorButton 'LB', 1 x 1 at 10, 10. {why}" in said
    assert "has no call" not in said


def test_a_setting_that_the_file_lacks() -> None:
    face = Caption(text="On", font=Font("Arial", 9))
    lit = push("Pump", (10, 10, 100, 60), on=face, off=Caption())
    # The new button has an empty text there, which looks the same.
    assert "off.text" not in comments(format_script(project_of((lit,))))
    assert _script._difference({"off.text": None}) == "The old file has no off.text."  # noqa: SLF001


# The look


def test_exact_keeps_the_colors_of_a_button_that_opens_its_own_screen() -> None:
    face = Caption(text="Go", text_color=0, back_color=12, font=Font("Arial", 9))
    menu = [
        ChangeScreen(f"Menu {n}", Rect(150 * n - 140, 10, 100, 60), content=face, screen=n)
        for n in (1, 2, 3)
    ]
    project = project_of(tuple(menu), tuple(menu), tuple(menu))
    code = format_script(project, exact=True)
    assert "Different" not in code
    for new in screens_of(code, project):
        buttons = [o for o in new.objects if isinstance(o, ChangeScreen)]
        assert [(o.content.text_color, o.content.back_color) for o in buttons] == [(0, 12)] * 3


def test_the_top_lists_each_strong_color_that_is_gone() -> None:
    red, blue = 16, next(n for n in range(128) if hue(n) == "blue")

    def light(name: str, x: int, on: int | None, off: int | None) -> IndicatorLight:
        faces = [Caption(text=name, font=Font("Arial", 9), back_color=color) for color in (on, off)]
        return IndicatorLight(name, Rect(x, 10, 90, 60), tag="A", on=faces[0], off=faces[1])

    danger = Caption(text="DANGER", text_color=red, font=Font("Arial", 9))
    objects = (
        light("Valve", 10, blue, None),
        light("Door", 110, GREEN, red),
        light("Plain", 210, GREEN, None),
        light("White", 310, 15, None),
        StaticText("Danger", Rect(10, 100, 200, 40), content=danger),
    )
    top = format_script(project := project_of(objects)).partition("\nfrom ")[0]
    listed = top.partition("These objects had a color that the theme leaves out:")[2]
    assert listed.strip().split("\n")[:-1] == [
        '- lamp "Valve": blue when on',
        '- lamp "Door": red when off',
        '- text "DANGER": red text',
    ]
    # Blue and white can have many meanings, so pycmore guesses no role from them.
    assert "role=" not in format_script(project)
    assert "These objects had a color" not in format_script(project, exact=True)


@pytest.mark.parametrize(
    ("name", "stays"),
    [
        ("PB_Main feed pump", True),
        ("PB_Feed_pump", True),
        ("PB_A", False),
        ("PB_a_12", False),
        ("PB_Go", False),
        ("PB", False),
        ("PushButton 7", False),
        ("Feed pump", True),
    ],
)
def test_a_name_that_a_person_chose_stays(name: str, stays: bool) -> None:
    pump = replace(push("Go", (10, 10, 90, 60)), name=name)
    code = format_script(project := project_of((pump,)))
    [new] = _styled(screens_of(code, project)[0])
    assert (new.name == name) == (stays or name == "PB_A")
    assert (f'name="{name}"' in code) == stays


# Recipe buttons and messages


def test_a_recipe_button_has_its_values() -> None:
    texts = Tag("NAME", TagDataType.ASCII_STRING, data_count=20)
    recipe = Recipe(
        "Cola",
        Rect(10, 10, 100, 60),
        tags=("A", "W", "NAME", "B"),
        numbers=(1.0, -5.0, None, 0.0),
        texts=(None, None, "Cola"),
        data_types=(RecipeType.DISCRETE, RecipeType.SIGNED, RecipeType.TEXT, RecipeType.DISCRETE),
        content=Caption(text="Cola"),
    )
    project = project_of((recipe,))
    project = replace(project, tags=project.tags | {"NAME": texts})
    code = format_script(project)
    values = 'values={"A": True, "W": -5, "NAME": "Cola", "B": False}'
    assert f'recipe_button("Cola", {values}, name="Cola"' in " ".join(code.split()).replace(
        "( ", "("
    )
    assert "Different" not in code


def copying(**fields: Any) -> tuple[StyledObject, ScreenProject]:
    """Return a recipe button with *fields*, and a project that has it and the tags N and M."""
    recipe = Recipe("Load", Rect(10, 10, 100, 60), content=Caption(text="Load"), **fields)
    project = project_of((recipe,))
    more = {name: Tag(name, TagDataType.SIGNED_INT_16) for name in ("N", "M")}
    more["U"] = Tag("U", TagDataType.UNSIGNED_INT_16)
    return recipe, replace(project, tags=project.tags | more)


@pytest.mark.parametrize("exact", [False, True])
def test_a_recipe_button_that_only_copies_other_tags(exact: bool) -> None:
    copy = RecipeSource.TAG
    recipe, project = copying(tags=("W", "A"), sources=(copy, copy), source_tags=("N", "B"))
    script = made_script(project, exact=exact)
    assert 'values_from={"W": "N", "A": "B"}' in " ".join(script.text.split())
    assert "values=" not in script.text
    assert (script.missing, "Different" in script.text) == (0, False)
    [new] = _styled(screens_of(script.text, project)[0])
    assert isinstance(new, Recipe)
    assert [*new.tag_copies()] == [*recipe.tag_copies()] == [("N", "W"), ("B", "A")]


def test_a_recipe_button_with_fixed_values_and_copies() -> None:
    """`recipe_button` writes the fixed values first. The other order in the old file is no difference."""
    recipe, project = copying(
        tags=("W", "A", "M"),
        numbers=(None, 1.0, 7.0),
        data_types=(RecipeType.SIGNED, RecipeType.DISCRETE, RecipeType.SIGNED),
        sources=(RecipeSource.TAG, RecipeSource.VALUE),
        source_tags=("N",),
    )
    script = made_script(project)
    code = " ".join(script.text.split())
    assert 'values={"A": True, "M": 7}, values_from={"W": "N"}' in code
    assert (script.missing, "Different" in code) == (0, False)
    [new] = _styled(screens_of(script.text, project)[0])
    assert new.press_effect() == recipe.press_effect()
    assert isinstance(new, Recipe) and [*new.tag_copies()] == [("N", "W")]


ODD_SOURCE = Unread("sources", (3,), "No field can hold it.", None)


@pytest.mark.parametrize(
    ("fields", "why"),
    [
        ({"extra": (Property(0x2678, 3),)}, "It writes the values of a recipe sheet"),
        ({"unread": (ODD_SOURCE,)}, "pycmore cannot read which values come from other tags."),
        ({"numbers": None, "sources": (RecipeSource.TAG,)}, "values_from has None"),
        (
            {"numbers": None, "sources": (RecipeSource.TAG,), "source_tags": ("U",)},
            "values_from has 'U' for 'W'. It is a tag of the type Unsigned_int_16",
        ),
    ],
)
def test_a_recipe_button_without_a_call_is_missing(fields: dict[str, Any], why: str) -> None:
    """Its own numbers can mean nothing, so a call with them would write wrong values."""
    _, project = copying(**{"tags": ("W",), "numbers": (7.0,)} | fields)
    script = made_script(project)
    assert script.missing == 1
    assert "Missing: " in comments(script.text) and why in comments(script.text)
    assert screens_of(script.text, project)[0].objects == ()


# The text of a tag


KOYO = Font("KOYO8x16LO", 12)


def texts_of(*objects: StyledObject, count: int = 8) -> ScreenProject:
    """Return a project with *objects* and the tag NAME, which holds *count* characters."""
    project = project_of(objects)
    name = Tag("NAME", TagDataType.ASCII_STRING, data_count=count)
    return replace(project, tags=project.tags | {"NAME": name})


@windows
def test_the_bars_and_gauges_that_are_too_small_are_comments(tmp_path: Path) -> None:
    """In pictures of EA1-PGM, the numbers of two of them touch or overlap. The other two have a radius of 8 and 14."""
    old = Path(__file__).parent / "fixtures/cmore-micro/v4.51/dials.mgp"
    project = replace(read_micro(old), path=Path(old.name))
    for exact in (False, True):
        script = made_script(project, exact=exact)
        assert script.problems == ()
        refused = re.findall(r'name="([\w ]+)"', comments(script.text))
        assert script.missing == 4
        assert {*refused} >= {"BM Left", "AM Band 1", "AM Band 2", "AM Band 3"}


def triggered(*settings: tuple[int, int | float], tag: object, **fields: Any) -> DynamicText:
    """Return a text display as `read_micro` returns it, with the *settings* of its trigger."""
    items = tuple(Property(*each) for each in settings)
    unread = [Unread(DynamicText.EXTRA_NAMES[i.id], i.value, "Way out.", i) for i in items]
    unread[0] = unread[0]._replace(value=tag)
    text = DynamicText("Batch", Rect(10, 10, 200, 60), tag="NAME", value=ValueStyle(font=KOYO))
    return replace(text, extra=items, unread=tuple(unread), **fields)


@windows
@pytest.mark.usefixtures("_writes")
@pytest.mark.parametrize("exact", [False, True])
def test_the_texts_that_ea1_pgm_saved(exact: bool, tmp_path: Path) -> None:
    old = Path(__file__).parent / "fixtures/cmore-micro/v4.51/texts.mgp"
    project = replace(read_micro(old), path=Path(old.name))
    # With this height, the object is too low for its font.
    low = [
        replace(o, rect=replace(o.rect, height=40)) if o.name == "TD Label" else o
        for o in _styled(project.screens[0])
    ]
    project = with_objects(project, *low)
    script = made_script(project, exact=exact)
    assert (script.missing, script.problems) == (0, ())
    different = ["value.font was Font"] if exact else []
    said = comments(script.text.partition("with Panel")[2])
    assert re.findall(r"Different in the old project: ([\w.]+ was \w+)", said) == different
    new = run(script.text, _with_copy(old, tmp_path))
    objects = _styled(new.screens[0])
    assert Counter(map(type, objects)) == {TextEntry: 4, DynamicText: 4}
    assert _tags(objects) == _tags(_styled(project.screens[0]))
    assert new.losses == ()


@pytest.mark.parametrize("exact", [False, True])
@pytest.mark.parametrize(
    ("tag", "settings", "visible"),
    [
        ("A", [(0x3074, 1)], 'when("A", "==", 1)'),
        ("A", [(0x3074, 1), (0x26A0, 0)], 'when("A", "==", 0)'),
        ("W", [(0x3074, 1), (0x26AA, 5), (0x56AB, 3.0)], 'when("W", ">=", 3)'),
    ],
)
def test_a_trigger_becomes_the_condition_of_the_object(
    tag: str, settings: list[tuple[int, int | float]], visible: str, exact: bool
) -> None:
    script = made_script(texts := texts_of(triggered(*settings, tag=tag)), exact=exact)
    assert f'tag="NAME", visible={visible}' in script.text
    said = comments(script.text)
    assert (
        "disappeared when this condition was false. visible= hides the frame and the label" in said
    )
    assert (script.missing, "Different" in said, "TRIGGER" in said) == (0, False, False)
    [new] = _styled(screens_of(script.text, texts)[0])
    assert isinstance(new, DynamicText)
    assert (new.visibility.enabled, new.visibility.tag) == (True, tag)


@pytest.mark.parametrize(
    ("old", "why", "call"),
    [
        (
            triggered((0x3074, 1), tag="A", visibility=Visibility(True, "B", Condition.EQUAL, 1)),
            "Let your PLC write one bit for both, and use that bit in visible=.",
            'visible="B"',
        ),
        (
            triggered((0x3074, 30001), tag=30001),
            "pycmore cannot tell which condition that is. With this call, the text always shows.",
            'tag="NAME"',
        ),
        (
            triggered((0x3074, 1), (0x26AA, 5), (0x56AB, 1.5), tag="W"),
            "visible has 1.5 for 'W'. The tag is of the type Signed_int_16, which holds whole numbers,",
            'visible=when("W", ">=", 1.5)',
        ),
    ],
)
def test_a_trigger_without_a_call_is_missing(old: DynamicText, why: str, call: str) -> None:
    script = made_script(project := texts_of(old))
    said = comments(script.text)
    assert script.missing == 1
    assert "Missing: " in said and why in said and call in said
    assert screens_of(script.text, project)[0].objects == ()


@pytest.mark.parametrize("cls", [DynamicText, TextEntry])
@pytest.mark.parametrize("exact", [False, True])
def test_longest_text_is_there_only_for_a_tag_that_holds_more(cls: Any, exact: bool) -> None:
    old = cls("Name", Rect(10, 10, 200, 60), tag="NAME", value=ValueStyle(font=KOYO))
    assert "longest_text" not in format_script(texts_of(old), exact=exact)
    script = made_script(texts := texts_of(old, count=500), exact=exact)
    [new] = _styled(screens_of(script.text, texts)[0])
    assert script.missing == 0 and isinstance(new, cls)
    assert new.longest_text and 20 < new.longest_text < 500
    assert f"longest_text={new.longest_text}" in script.text


@pytest.mark.parametrize(
    ("font", "count", "size", "longest", "said"),
    [
        # In the font of the theme, KOYO16x32LO, only about 23 characters fit.
        (Font("KOYO6x8LO", 6), 40, (1, 30), None, ""),
        # A row is not higher than before, and the frame of the theme takes room.
        (
            KOYO,
            90,
            (3, 80),
            34,
            "The old object had room for about 41 characters. This one has room for",
        ),
    ],
)
def test_a_text_gets_a_smaller_font_before_it_loses_characters(
    font: Font, count: int, size: tuple[int, int], longest: int | None, said: str
) -> None:
    rows, height = size
    texts = [
        TextEntry(
            f"N{row}{n}",
            Rect(10 + 116 * n, 4 + (height + 6) * row, 110, height),
            frame="none",
            tag="NAME",
            value=ValueStyle(font=font),
        )
        for row in range(rows)
        for n in range(4)
    ]
    script = made_script(project := texts_of(*texts, count=count))
    assert "with row(" in script.text and OLD_PLACES not in comments(script.text)
    for new in _styled(screens_of(script.text, project)[0]):
        assert isinstance(new, TextEntry)
        assert (new.value.font, new.longest_text) == (KOYO, longest)
    assert said in comments(script.text) and ("had room" in script.text) == bool(said)


@pytest.mark.parametrize(
    ("rules", "left_out", "most"),
    [
        ({}, set(), 1),
        ({"settings['s4'] is 3.": {"s4"}}, {"s4"}, 2),
        # The one that pycmore reports later is the reason for both.
        ({"s4 needs s9, not s8.": {"s4", "s8"}, "s8 is 3.": {"s8"}}, {"s8"}, 5),
        # These problems name no setting.
        ({"It is too small.": {"s20"}}, {"s20"}, 7),
        ({"It is too small.": {"s7", "s20"}}, {"s20"}, 7),
        ({"It is too small.": {"s20"}, "No room.": {"s3"}}, {"s3", "s20"}, 15),
    ],
)
def test_a_call_keeps_each_setting_that_pycmore_accepts(
    rules: dict[str, set[str]], left_out: set[str], most: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each of *rules* is a problem, with the settings that a call must have for it."""
    trials = []

    def trial(_: Any, item: Any, more: Mapping[str, Any]) -> tuple[StyledObject | None, list[str]]:
        given = item.settings.keys() | more.keys()
        trials.append(given)
        problems = [
            f'button "s1" at <script>:3: {p}' for p, paths in rules.items() if paths <= given
        ]
        return None if problems else old, problems

    monkeypatch.setattr(_script._Writer, "trial", trial)
    project = project_of((old := push("Go", (10, 10, 90, 60)),))
    writer = _script._Writer(project, (), Path("screens.py"))
    item = _script.Item(old, old.rect, writer.pages[0], function="button")
    settings = {f"s{n}": 3 for n in range(32)}
    assert writer.add(item, settings) is old
    assert item.settings.keys() == settings.keys() - left_out
    assert {item.left_out[path] for path in left_out} <= rules.keys()
    assert len(trials) <= most


@pytest.mark.parametrize("exact", [False, True])
def test_a_wrong_band_of_a_gauge_does_not_take_the_next_one_with_it(exact: bool) -> None:
    """pycmore also refuses 90, but only because it is less than the wrong 650."""
    gauge = AnalogMeter(
        "Gauge1",
        Rect(10, 10, 300, 300),
        tag="W",
        range=Range(minimum=0.0, maximum=100.0),
        high=Band(True, 19, value=650.0),
        high_high=Band(True, 24, value=90.0),
    )
    tags = {"W": Tag("W", TagDataType.SIGNED_INT_16)}
    text = format_script(
        ea9_project(ea9_objects.Screen(1, "Main", (gauge,)), tags=tags), exact=exact
    )
    said = comments(text)
    assert "'high_high.value': 90" in text.replace('"', "'")
    assert said.count("About high") == 1
    assert "About high.value: high.value is 650. It must be in the range, 0 to 100." in said


TEXTS = {
    message.number: message
    for message in (
        MicroMessage(1, 'Say "go"\u2028INJECTED()'),
        MicroMessage(2, "Mixing"),
        MicroMessage(3, "Full", 20, Font("KOYO16x32LO", 24), beep=True, repeat=4),
        MicroMessage(300, "Never seen"),
    )
}
LOSSES = (
    Loss(None, "Message", "2", "write_micro does not write it.", "TextForeBlink", True),
    Loss(None, "Message", "300", "write_micro refuses this message: a C-more Micro shows only"),
)


def test_the_script_has_the_messages_that_a_text_lookup_can_show() -> None:
    lookup = LookupText("Step", Rect(10, 10, 200, 60), tag="W")
    project = replace(project_of((lookup,)), messages=TEXTS, losses=LOSSES)
    script = made_script(project)
    top, _, code = script.text.partition("\nfrom ")
    assert script.missing == 0
    assert "Messages that write_micro refuses: 2." in top
    assert "only in the old file" not in top
    said = comments(code)
    assert "Different in the old project: TextForeBlink was True." in said
    assert "Message 300: a C-more Micro shows only the messages 1 to 255." in said
    assert '"Say \\"go\\"\\u2028INJECTED()" is not here' in said
    assert "Do not tick Message Database when you import the screens into it." in said
    assert "run pycmore add-screens and pycmore push before the import" in said
    assert "hmi, messages=messages," in code
    names: dict[str, Any] = {"MicroMessage": MicroMessage, "Font": Font}
    exec(code[code.index("messages = [") : code.index("hmi.save_preview")], names)
    assert names["messages"] == [TEXTS[2], TEXTS[3]]
    assert "font =" not in code


def test_messages_with_one_font_share_its_name() -> None:
    font = Font("KOYO16x32LO", 24)
    texts = [MicroMessage(n, f"Text {n}", 16, font) for n in (1, 2)]
    # write_micro refuses this one, so its font does not count.
    texts.append(MicroMessage(300, "Never seen"))
    lookup = LookupText("Step", Rect(10, 10, 200, 60), tag="W")
    project = replace(project_of((lookup,)), messages={m.number: m for m in texts})
    code = format_script(project)
    assert 'MicroMessage(1, "Text 1", text_color=16, font=font),' in code
    names: dict[str, Any] = {"MicroMessage": MicroMessage, "Font": Font}
    exec(code[code.index("font = ") : code.index("hmi.save_preview")], names)
    assert names["messages"] == texts[:2]


@pytest.mark.parametrize("tag", ["A", None])
def test_messages_that_no_object_shows_are_only_counted(tag: str | None) -> None:
    """The second project has a text_lookup that pycmore refuses."""
    objects = (push("Go", (10, 10, 90, 60)),)
    if tag is None:
        objects = (*objects, LookupText("Step", Rect(10, 100, 200, 60)))
    project = replace(project_of(objects), messages=TEXTS, losses=LOSSES)
    script = made_script(project)
    assert "The number of messages in the old project is 4." in script.text
    assert "messages=" not in script.text and "Never seen" not in script.text


@windows
@pytest.mark.usefixtures("_writes")
def test_the_new_project_has_the_messages(tmp_path: Path) -> None:
    tag = Tag("STEP", TagDataType.UNSIGNED_INT_16)
    with Panel(PANEL_EA3_4IN, tags=[tag]) as hmi, Screen(1, "Batch"):
        text_lookup("Step", tag="STEP")
        recipe_button("Mix", values={"STEP": 2})
    good = {number: message for number, message in TEXTS.items() if number in (2, 3)}
    write_micro(tmp_path / "old.mgp", hmi, messages=good)
    project = replace(read_micro(tmp_path / "old.mgp"), path=Path("old.mgp"))
    script = made_script(project)
    assert (script.missing, script.problems) == (0, ())
    new = run(script.text, tmp_path)
    assert new.messages == good
    assert [type(o) for o in new.screens[0].objects] == [type(o) for o in hmi.screens[0].objects]


def _styled(screen: ea9_objects.Screen) -> list[StyledObject]:
    return [obj for obj in screen.objects if isinstance(obj, StyledObject)]


def _with_copy(old: Path, folder: Path) -> Path:
    (folder / old.name).write_bytes(old.read_bytes())
    return folder


def _sorted(objects) -> list[dict]:
    return sorted((look(obj) for obj in objects), key=repr)


def _tags(objects) -> list[str]:
    return sorted(name for obj in objects for _, name, _ in obj.used_tags())


# Settings that pycmore has no field for

INNER_LINE, OUTLINE, NOBODY_KNOWS = 0x11FC, 0x1784, 0x1FFE


def _displays(*extra: tuple[int, Any]) -> ScreenProject:
    """Return a project with two objects that show a number. Each of them has the settings *extra*."""
    with Panel(PANEL_EA3_4IN, tags=[Tag("W", TagDataType.SIGNED_INT_16)]) as hmi:
        with Screen(1, "Main", title_bar=False):
            numeric_display("Level", tag="W")
            numeric_display("Speed", tag="W")
    more = tuple(Property(*each) for each in extra)
    objects = tuple(replace(obj, extra=more) for obj in _styled(hmi.screens[0]))
    return project_of(objects)


@pytest.mark.parametrize("exact", [False, True])
def test_a_setting_that_nobody_knows_gets_one_sentence_on_its_screen(exact: bool) -> None:
    said = comments(format_script(_displays((NOBODY_KNOWS, True)), exact=exact))
    sentence = (
        'pycmore does not know a setting of numeric_display "Level" and numeric_display "Speed". Compare them with '
        "the old screen."
    )
    assert said.count(sentence) == 1
    assert "0x" not in said


@pytest.mark.parametrize(
    ("exact", "value", "words"), [(True, False, True), (True, True, False), (False, False, False)]
)
def test_only_an_exact_script_says_that_the_inner_line_is_missing(
    exact: bool, value: bool, words: bool
) -> None:
    said = comments(format_script(_displays((INNER_LINE, value)), exact=exact))
    sentence = (
        'In the old project, numeric_display "Level" and numeric_display "Speed" had no line around the value inside '
        "the frame."
    )
    assert (sentence in said, "INNERLINE" in said, "0x" in said) == (words, False, False)


def _target(**more: Any) -> tuple[ScreenProject, Any]:
    """Return a project with a bar that has a target line with the settings *more*, and the bar."""
    tags = [Tag(name, TagDataType.SIGNED_INT_16) for name in ("W", "GOAL")]
    settings: Any = {"target.tag": "GOAL", "target.color": 24, "target.colors_above": True, **more}
    with Panel(PANEL_EA3_4IN, tags=tags) as hmi, Screen(1, "Main", title_bar=False):
        bar("Level", tag="W", limits=(0, 100), settings=settings)
    (obj,) = (o for o in _styled(hmi.screens[0]) if isinstance(o, BarMeter))
    return replace(project_of((obj,)), tags={tag.tag_name: tag for tag in tags}), obj


@pytest.mark.parametrize("exact", [False, True])
def test_the_script_keeps_the_target_line_of_a_bar(exact: bool) -> None:
    project, old = _target()
    script = made_script(project, exact=exact)
    assert '"target.tag": "GOAL"' in script.text
    # `bar` sets these itself.
    assert "target.enabled" not in script.text and "target.source" not in script.text
    assert "Different in the old project" not in comments(script.text)
    (new,) = (o for o in _styled(screens_of(script, project)[0]) if isinstance(o, BarMeter))
    assert new.target == old.target


def test_the_script_does_not_say_that_the_colors_above_the_target_are_off() -> None:
    project, old = _target(**{"target.colors_above": False})
    script = made_script(project, exact=True)
    assert "colors_above" not in script.text
    (new,) = (o for o in _styled(screens_of(script, project)[0]) if isinstance(o, BarMeter))
    assert (new.target.tag, new.target.color) == ("GOAL", 24)


def test_a_target_that_pycmore_refuses_has_one_reason() -> None:
    project, old = _target()
    wrong = Tag("GOAL", TagDataType.BCD_INT_16)
    said = comments(format_script(replace(project, tags={**project.tags, "GOAL": wrong})))
    assert said.count("Different in the old project:") == 1
    assert said.count("About target.") == 1 and "About target.tag: " in said


def test_a_tidy_script_leaves_out_that_a_line_was_drawn_straight() -> None:
    old = project_of((Line("L", Rect(10, 100, 200, 1), line_width=2, line_color=0, fixed=True),))
    assert "fixed" not in format_script(old)
    assert '"fixed": True' in format_script(old, exact=True)


# Alarms

BAD_TEXT = 'A longer "text"\u2028INJECTED()'
OLD_ALARMS = (
    MicroAlarm("Fault", when("A", "==", 1), ("red", "normal"), beep=True, led="F2"),
    MicroAlarm(BAD_TEXT, when("A", "==", 0), "blue"),
    MicroAlarm("", when("W", ">", 5), led="F1"),
    MicroAlarm("Door", when("B", "==", 0)),
)
ALARM_LOSSES = (
    Loss(None, "Alarm", "2", "write_micro refuses this alarm: its text has '\u2028'."),
    Loss(None, "Alarm", "3", "It has no effect.", "text", "Pump 3 stopped", True),
    Loss(None, "Alarm", "4", "It has no effect, because LED Blink is off.", "led", "F4", True),
    Loss(None, "Alarm", "7", "Row 7 of the Alarm Control Setup is not in alarms.", "TagID", 99),
)


def test_the_script_has_the_alarms_and_a_comment_for_each_refused_one() -> None:
    old = project_of((push("Go", (10, 10, 90, 60)),))
    script = made_script(replace(old, alarms=OLD_ALARMS, losses=ALARM_LOSSES))
    top, _, code = script.text.partition("\nfrom ")
    assert script.missing == 0
    assert "Alarms that write_micro refuses: 2." in top
    # Only the alarm without its tag is not in the script.
    assert "only in the old file" in top and "Row 7 of the Alarm Control Setup" in top
    assert "LED Blink" not in top and "2028" not in top
    said = comments(code)
    assert 'MicroAlarm("A longer \\"text\\"\\u2028INJECTED()", when("A", "==", 0)' in said
    assert "is not here, because write_micro refuses it. Its text has '\\u2028'." in said
    assert "Its tag 'W' is of the type Signed_int_16." in said
    assert 'In the old project, text was "Pump 3 stopped". It has no effect.' in said
    assert 'In the old project, led was "F4". It has no effect, because LED Blink is off.' in said
    assert "An import of the screens leaves the alarms of this script behind" in said
    assert "hmi, alarms=alarms," in code and "INJECTED" not in calls_of(script.text)
    names: dict[str, Any] = {"MicroAlarm": MicroAlarm, "when": when}
    exec(code[code.index("alarms = [") : code.index("hmi.save_preview")], names)
    assert names["alarms"] == [OLD_ALARMS[0], OLD_ALARMS[3]]


def test_a_project_without_alarms_has_no_code_for_them() -> None:
    assert "alarms" not in format_script(project_of((push("Go", (10, 10, 90, 60)),)))


@windows
@pytest.mark.usefixtures("_writes")
def test_the_new_project_has_the_alarms(tmp_path: Path) -> None:
    tags = [Tag("A", TagDataType.DISCRETE), Tag("LEVEL", TagDataType.UNSIGNED_INT_16)]
    with Panel(PANEL_EA3_4IN, tags=tags) as hmi, Screen(1, "Main"):
        lamp("Pump", tag="A")
    good = (OLD_ALARMS[0], MicroAlarm("Full", when("LEVEL", ">=", 90), "yellow"))
    write_micro(tmp_path / "old.mgp", hmi, alarms=good)
    old = replace(read_micro(tmp_path / "old.mgp"), path=Path("old.mgp"))
    # An alarm that `write_micro` refuses does not stop the others.
    script = made_script(replace(old, alarms=(OLD_ALARMS[1], *old.alarms)))
    assert (script.missing, script.problems) == (0, ())
    assert run(script.text, tmp_path).alarms == good


def _places(screen: ea9_objects.Screen, exact: bool) -> list[tuple[str, Rect | tuple[int, int]]]:
    """Return the name and the place of each object. Without *exact*, one below the title bar has no size.

    The script gives those objects ``grow=1``, so they become larger.
    """
    objects = _styled(screen)
    bar = next(obj.rect for obj in objects if obj.name == "ST_TitleBar")
    whole = [exact or obj.rect.y < bar.bottom for obj in objects]
    return [
        (o.name, o.rect if w else (o.rect.x, o.rect.y)) for o, w in zip(objects, whole, strict=True)
    ]


@pytest.mark.parametrize("exact", [False, True])
@pytest.mark.parametrize("next_too", [False, True])
def test_back_keeps_its_place_in_a_project_with_and_without_next(
    next_too: bool, exact: bool
) -> None:
    with Panel(PANEL_EA3_4IN, tags=[Tag("A", TagDataType.DISCRETE)]) as hmi:
        with Screen(1, "Main", next=2 if next_too else None):
            button("Go", tag="A")
        with Screen(2, "Page 2", back=1):
            button("Go", tag="A")
    project = project_of(*hmi.screens)
    code = format_script(project, exact=exact)
    assert 'with Screen(102, "Page 2", back="Main"):' in code
    for new, old in zip(screens_of(code, project), hmi.screens, strict=True):
        assert _places(new, exact) == _places(old, exact)


@pytest.mark.parametrize("exact", [False, True])
@pytest.mark.parametrize(
    "pages",
    [
        # A button of the user has the name of Next.
        [(1, "Main", {}), (2, "Page 2", {"back": 1})],
        # A screen has the title Next.
        [(1, "Main", {"next": 2}), (2, "Next", {}), (3, "Page 3", {"back": 2})],
        # Back comes before the first Next, and a screen has the title 999.
        [(1, "Main", {"back": 3}), (2, "999", {}), (3, "Page 3", {"next": 2})],
    ],
    ids=["button", "title", "back first"],
)
def test_the_title_bars_stay_what_they_are(
    pages: list[tuple[int, str, dict[str, Any]]], exact: bool
) -> None:
    with Panel(PANEL_EA3_4IN, tags=[Tag("A", TagDataType.DISCRETE)]) as hmi:
        for number, title, options in pages:
            with Screen(number, title, **options):
                button("Go", tag="A")
                if len(pages) == 2 and number == 1:
                    screen_button("Next", to=2)
    project = project_of(*hmi.screens)
    script = made_script(project, exact=exact)
    assert script.missing == 0
    for number, _, options in pages:
        (line,) = [
            each for each in script.text.splitlines() if f"with Screen({number + 100}," in each
        ]
        assert [name for name in ("back", "next") if f"{name}=" in line] == [*options]
    for new, old in zip(screens_of(script.text, project), hmi.screens, strict=True):
        assert _places(new, exact) == _places(old, exact)


@windows
@pytest.mark.parametrize("exact", [False, True])
def test_a_comment_names_each_setting_that_a_c_more_micro_did_not_use(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, exact: bool
) -> None:
    scaling = Scaling(True, 0.0, 4095.0, 0.0, 150.0)
    objects = (
        NumericEntry(
            "Limited",
            Rect(10, 10, 110, 60),
            tag="W",
            scaling=scaling,
            range=Range(True, 0.0, 100.0),
        ),
        NumericEntry(
            "Other", Rect(130, 10, 110, 60), tag="W", use_display_tag=True, display_tag="Shown"
        ),
        NumericDisplay("Read", Rect(250, 10, 110, 60), tag="W", scaling=scaling),
        with_fields(
            BarMeter("Level", Rect(10, 80, 200, 80), tag="W", scaling=scaling),
            {
                "range.minimum": 0.0,
                "range.maximum": 100.0,
                "display.shown": False,
                "divisions.tick_numbers": False,
                "bipolar.enabled": True,
                "bipolar.value": 50.0,
                "bar_blink": True,
            },
        ),
        with_fields(
            AnalogMeter("Speed", Rect(230, 80, 150, 150), tag="W"),
            {"range.minimum": 0.0, "range.maximum": 100.0, "display.shown": False},
        ),
    )
    tags = [Tag("W", TagDataType.UNSIGNED_INT_16), Tag("Shown", TagDataType.UNSIGNED_INT_16)]
    with monkeypatch.context() as patch:
        # pycmore 0.4.0 wrote such objects.
        patch.setattr(micro, "refusals", lambda *_, **__: iter(()))
        write_micro(tmp_path / "old.mgp", [micro_candidates.micro_screen(1, "Main", objects)], tags)
    old = replace(read_micro(tmp_path / "old.mgp"), path=Path("old.mgp"))
    # Only EA1-PGM writes the tag of a band, so add what `read_micro` says about it.
    screen, tag = old.screens[0], Unread("low.tag", "Shown", NOT_USED, None, True)
    old = replace(
        old,
        screens=(
            replace(
                screen,
                objects=tuple(
                    replace(obj, unread=(tag,)) if isinstance(obj, AnalogMeter) else obj
                    for obj in screen.objects
                ),
            ),
        ),
    )
    scaled = (
        "scaling.enabled was True, scaling.plc1 was 0, scaling.plc2 was 4095, scaling.display1 was 0, "
        "scaling.display2 was 150."
    )
    several = "C-more Micro did not use these settings, so they are missing here: "
    said = {
        "Limited": f"{several}{scaled} The limits of the entry count for the number in the tag. If they were meant for the scaled number, change them.",
        "Other": f'{several}use_display_tag was True, display_tag was "SHOWN".',
        "Read": several + scaled,
        "Level": f"{several}bar_blink was True, bipolar.enabled was True, bipolar.value was 50, {scaled}",
        "Speed": 'C-more Micro did not use this setting, so it is missing here: low.tag was "Shown".',
    }
    code = format_script(old, exact=exact)
    # Each comment stands directly above the call of its object.
    above = re.findall(r'((?: +# .*\n)+) +\w+\([^#]*?name="(\w+)"', code)
    assert {name: re.sub(r"\s+(?:# )?", " ", text).strip(" #") for text, name in above} == said
