"""Live test that C-more 9.03 has each object and each text under the name that pycmore gave.

The test runs only with PYCMORE_LIVE=1, as tests/test_cli_live.py does. It converts a project with every
function that has a text, exports Language Edit, imports the screens into a blank project and exports
Language Edit again.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pytest

from pycmore._xls import read_text_xls
from pycmore.ea9._object import get_field
from pycmore.ea9.cmpv import convert_ea9
from pycmore.ea9.objects import Line
from pycmore.screens import (
    PANEL_7IN,
    alarm_list,
    bar,
    box,
    brightness,
    button,
    circle,
    clock,
    gauge,
    grid,
    group,
    lamp,
    language_button,
    line,
    numeric_display,
    numeric_entry,
    panel,
    picture,
    picture_button,
    popup,
    qr,
    recipe_button,
    recipe_table_button,
    row,
    screen,
    screen_button,
    screen_list,
    selector,
    slider,
    switch,
    system_button,
    text,
    text_display,
    text_entry,
    text_lookup,
    thumbwheel,
    trend,
    up_down,
    valve,
    volume,
    write_ea9,
)
from pycmore.tags import Tag, TagDataType
from tests.test_cmore_runner import FIXTURES, cd, cr
from tests.test_ea9_images import png
from tests.test_ea9_messages_live import import_screens

# The sizes do not matter here, so some objects are larger than their cells.
pytestmark = [
    pytest.mark.cmore,
    pytest.mark.filterwarnings("ignore::pycmore.ea9.build.LayoutWarning"),
]

LONG = "A_tag_with_a_name_that_is_longer_than_the_name_of_an_object"
BITS = f"Go Fed Mode Hand Auto Lit Open Closed Show_1 {LONG}_1 {LONG}_2"
NINE = tuple(f"Time {n}" for n in range(1, 10))
NUMBERS = "Level Speed Steps Word"
TAGS = [
    *(Tag(name, TagDataType.DISCRETE) for name in BITS.split()),
    Tag("Pump 1, run", TagDataType.DISCRETE),
    *(Tag(name, TagDataType.SIGNED_INT_16) for name in NUMBERS.split()),
    Tag("Wheel", TagDataType.UNSIGNED_INT_16),
    Tag("Batch", TagDataType.ASCII_STRING, data_count=20),
]


def build(folder: Path) -> Any:
    """Return a panel with every function that has a text."""
    image = folder / "image.png"
    image.write_bytes(png(40, 40, 8, 2, (b"\0" + bytes((250, 120, 10)) * 40) * 40))
    with panel(PANEL_7IN, tags=TAGS) as hmi:
        with screen(2, "Buttons", next=3):
            with grid(5):
                button("Go off", tag="Go", on="Go on", label="Go label")
                button("Fed off", tag="Go", on="Fed on", lamp="Fed", label="Fed label")
                button("Set", tag="Mode", action="set_on")
                button("Clear", tag="Mode", action="set_off")
                button("Long 1", tag=f"{LONG}_1")
                button("Long 2", tag=f"{LONG}_2")
                button("Own", tag="Go", name="Größe, 2: Start")
                switch("Switch", tag="Lit", on="Lit on", off="Lit off")
                picture_button(image, tag="Go", label="Picture")
                recipe_button("Tea", values={"Level": 5, "Steps": 2}, label="Tea label")
                recipe = {"One": {"Speed": 1, "Word": 2}}
                recipe_table_button("Table", sheet="Sheet", recipes=recipe, label="Table label")
                screen_button("To 3", to=3)
                language_button("Deutsch", language=2, label="Language label")
                system_button("Dark", action="screen_off", label="Dark label")
                system_button("Hour", action="hour_up", label="Hour label")
        with screen(3, "Choices", back=2):
            with grid(3):
                selector("Bits", tag="Steps", states={1: "One", 2: "Two", 4: "Four"})
                selector("Tags", tags={"Hand": "By hand", "Auto": "By itself"})
                selector("Three", tags={"Hand": "Hand 3", "Auto": "Auto 3"}, off="Off 3")
                screen_list(to=[2, 3], label="Screens", height=100)
                valve("Valve", opened="Open", closed="Closed")
                text_display("Bit", tag="Lit", on="Bit on", off="Bit off")
                text_display("Number", tag="Word", states={0: "Zero", 1: "First", 7: "Seventh"})
                text_display("Batch", tag="Batch")
                text_entry("New batch", tag="Batch")
        # Two screens with one title, and with objects of the same names.
        for number in (4, 5):
            with screen(number, "Pump", title_bar=False):
                with grid(4):
                    lamp("Lamp", tag="Pump 1, run", on=f"On {number}", off=f"Off {number}")
                    numeric_entry("Entry", tag="Speed", limits=(0, 9), suffix="rpm")
                    numeric_display("Display", tag="Speed")
                    up_down("Up", tag="Speed", step=1)
                    thumbwheel("Wheel", tag="Wheel", digits=4)
                    text_lookup("Message", tag="Word")
                    clock("Clock")
                    clock("Analog", look="analog")
                    brightness("Brightness")
                    volume("Volume")
                    qr("https://example.com", label="Code")
                    picture(image)
                    box(tag="Lit", height=40)
        with screen(6, "Scales"):
            with grid(3):
                gauge("Gauge", tag="Level", limits=(0, 100))
                bar("Bar", tag="Level", limits=(0, 100))
                slider("Slider", tag="Level", limits=(0, 100))
        with screen(7, "Trend"):
            axes = {"x_axis.title": NINE, "y_axis.title": "Level axis"}
            lines = {"Level": "Line 1", "Speed": "Line 2"}
            trend("Trend", tags=lines, limits=(0, 100), minutes=5, settings=axes, grow=1)
        with screen(8, "Plain texts"):
            text("Hello")
            text("Hello")
            text("PB: Größe!")
            with group("Group"):
                button("In a group", tag="Go")
            screen_button("Pump 1", to="Window")
        with screen(9, "Shapes"):
            with row():
                circle(tag="Lit", width=60, height=60)
                line(height=60)
                picture(tag="Lit", on=image, off=image)
                picture(tag="Word", states={0: image, 5: image})
                picture(image, visible="Lit")
            alarm_list(grow=1)
        with popup(101, "Window", tag="Show_1", close="Shut"):
            text("In the window")
    return hmi


# What Language Edit calls a text, and the field that has it.
TEXTS = {
    "OnText": "on.text",
    "OffText": "off.text",
    "Text": "content.text",
    "LabelText": "label.text",
}
# The texts of an array have one key in columns 1 to 3. Column 4 ends with the number of the text.
ARRAYS = {
    "OnTextArray": "on_texts",
    "OffTextArray": "off_texts",
    "TextArray": "texts",
    "EmbeddedDataArray": "texts",
    "LegendsArray": "line_names",
}


def exported(tmp_path: Path) -> tuple[Any, dict[str, list[list[str]]]]:
    """Return the panel, and the rows of Language Edit after the conversion and after an import."""
    hmi = build(tmp_path)
    source, converted = tmp_path / "screens.eap9", tmp_path / "screens.cmpv"
    write_ea9(source, hmi)
    out = tmp_path / "out"
    out.mkdir()
    target = out / "target.cmpv"
    shutil.copyfile(FIXTURES / "base" / "base_T7W.cmpv", target)
    kind, owner, files = cr.KINDS["language"], "live test of the names in Language Edit", {}
    with cd.CmoreLock(cd.default_lock_path(), owner) as lock:
        with cd.StartTurn(lock.path):
            convert_ea9(source, converted)
        shutil.copyfile(converted, out / "opened.cmpv")
        with cd.cmore_session(owner, held=lock) as (desktop, pid):
            s = cr.Session(desktop, pid, out, cr.Settings())
            s.start()
            s.open(out / "opened.cmpv")
            files["converted"] = cr.export_kind(s, "converted", kind, "converted")
            s.close()
            s.open(target)
            import_screens(s, converted)
            files["imported"] = cr.export_kind(s, "imported", kind, "imported")
            s.close()
    # `read_language_xls` refuses this file, because the texts of an array have the same key.
    return hmi, {name: read_text_xls(path)[1][2:] for name, path in files.items()}


def test_language_edit_has_the_names_of_pycmore(tmp_path: Path) -> None:
    hmi, exports = exported(tmp_path)

    titles = [page.title for page in hmi.screens]
    names: dict[tuple[str, str], Any] = {}
    for page in hmi.screens:
        shared = titles.count(page.title) > 1
        screen_name = f"{page.number}:{page.title}" if shared else page.title
        # A line has no text, and Language Edit has no row for it.
        shown = [obj for obj in page.objects if not isinstance(obj, Line)]
        names |= {(screen_name, obj.name): obj for obj in shown}
    assert {"4:Pump", "5:Pump"} <= {screen_name for screen_name, _ in names}
    for rows in exports.values():
        # C-more keeps the order of the screens and of their objects too.
        assert list(dict.fromkeys((row[0], row[1]) for row in rows)) == list(names)
        seen = set()
        for screen_name, name, prop, *texts, number in rows:
            obj = names[screen_name, name]
            path = TEXTS.get(prop) or ARRAYS.get(prop, "")
            value = get_field(obj, path) if path in {p.path for p in obj.SETTINGS} else None
            if prop in ARRAYS and value is not None:
                index = int(number.rpartition("|")[2])
                value = value[index] if index < len(value) else None
            if value is not None:
                assert texts == [value] * 9, (screen_name, name, prop)
                seen.add(prop)
        assert seen == {*TEXTS, *ARRAYS}
    assert exports["imported"] == exports["converted"]
