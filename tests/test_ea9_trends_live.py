"""Live test that C-more 9.03 imports each setting of a trend.

`convert_ea9` converts a project with trends on a hidden desktop, and C-more imports it into a copy of
base_T7W.cmpv, as a user does. Then the test saves the project under another name, opens it again and
compares each number, flag and tag of the trends with the dataclasses. In the file of a screen, C-more
scrambles the texts, so the test compares only how many names a trend has.

Together, the trends have another value than C-more's default in every field.

The test runs only with PYCMORE_LIVE=1, as tests/test_cli_live.py does.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import objects
from pycmore.ea9._object import ProjectContents, get_field
from pycmore.ea9._palette import PALETTE
from pycmore.ea9._schema import (
    COLOR,
    END,
    FRAME_TYPE,
    LABEL,
    NAME,
    VISIBILITY,
    Each,
    FontRef,
    LanguageText,
    Rule,
    TagRef,
    Text,
)
from pycmore.ea9.build import PANEL_7IN, Panel, Screen, grid
from pycmore.ea9.cmpv import convert_ea9
from pycmore.ea9.kinds.trends import LineTrendGraph, trend
from pycmore.ea9.project import write_ea9
from pycmore.tags import Tag, TagDataType
from tests.test_cli_live import cli, dump_tables
from tests.test_cmore_runner import FIXTURES, cd, cr
from tests.test_ea9_messages_live import import_screens
from tests.test_ea9_project_live import read_screen

T = TagDataType
TAGS = [
    *(Tag(f"Number{n}", T.SIGNED_INT_16) for n in range(1, 17)),
    *(Tag(f"Bit{n}", T.DISCRETE) for n in range(1, 5)),
    Tag("Flow", T.FLOATING_PT_32),
    Tag("Total", T.UNSIGNED_INT_32),
]
TITLE = "Trends"
NUMBER = 7  # The project of the import has a screen 1.


# Where C-more keeps a setting that it stores in another way than EA9: the key, the index in an array, and
# the value that C-more leaves out. Settings that are not here have the key of EA9.
PLACES: dict[str, tuple[int, int | None, Any]] = {
    "legend": (0x69C, None, True),
    "hide_lines": (0x867, None, True),
    "range.minimum": (0x845, 0, 0),
    "range.maximum": (0x843, 0, 100),
    "decimals": (0x864, 0, 0),
    "sample_by": (0x69D, None, 0),
    "interval_unit": (0x69F, None, 0),
    "times": (0x752, None, True),
    "x_axis.shown": (0x2F5, None, True),
    "x_axis.major": (0x2F6, None, 4),
    "x_axis.minor": (0x2F7, None, 2),
    "x_axis.grid": (0x821, None, True),
    "x_axis.tick_numbers": (0x2F9, None, True),
    "x_axis.title_shown": (0x2FA, None, True),
    "y_axis.shown": (0x831, 0, True),
    "y_axis.major": (0x861, 0, 4),
    "y_axis.minor": (0x862, 0, 2),
    "y_axis.grid": (0x83D, 0, True),
    "y_axis.tick_numbers": (0x837, 0, True),
    "y_axis.title_shown": (0x82A, 0, True),
    "y_axis.title_color": (0x82C, 0, None),
    "buttons.stop": (0x857, 0, True),
    "buttons.clear": (0x857, 1, True),
    "buttons.scroll": (0x857, 3, True),
    "buttons.pause": (0x857, 4, True),
    "record_by_tag": (0x858, 0, False),
    "clear_by_tag": (0x858, 1, False),
    "record_tag": (0xAF, 0, None),
    "clear_tag": (0xAF, 1, None),
    "back_color": (0xC9, None, None),
    "chart_color": (0x855, None, None),
    "chart_effect": (0x81B, 0, None),
    "grid_color": (0xA37, None, None),
    "visibility.value": (0x3EC, None, 1),
}
# C-more keeps the dashes and the width of a line apart.
DASHES, WIDTHS = 0x699, 0xA3A


def build() -> Any:
    """Return a screen with trends that have each setting."""
    parts: dict[str, Any] = {
        "legend": True,
        "hide_lines": True,
        "x_axis.major": 7,
        "x_axis.minor": 3,
        "x_axis.tick_numbers": True,
        "x_axis.title": "Points",
        "x_axis.title_color": 33,
        "y_axis.major": 5,
        "y_axis.minor": 3,
        "y_axis.title": "Bar",
        "y_axis.title_color": 34,
        "time_format": "hours_12_seconds",
        "date_format": "yy_mm_dd",
        "point_styles": ("circle", "triangle", "square"),
        "line_styles": ("thin_dashed", "thin_dotted", "thick_dotted"),
        "line_colors": (35, 36, 37),
        "buttons.pause": True,
    }
    names = ("back_color", "chart_color", "axis_color", "grid_color", "number_color")
    colors = dict(zip(names, range(40, 45), strict=True))
    by_tag = {"trigger_tag": "Bit1", "trigger_state": 0, "record_tag": "Bit2", "clear_tag": "Bit3"}
    with Panel(PANEL_7IN, tags=TAGS) as hmi, Screen(NUMBER, TITLE, title_bar=False), grid(3):
        trend("Level", tag="Number1", limits=(0, 100))
        trend("Three", tags=["Number1", "Flow", "Number3"], limits=(-1.5, 2.5), settings=parts)
        tags = {f"Number{n}": f"Line {n}" for n in range(1, 17)}
        settings = colors | {"chart_effect": "mixed_3", "buttons.stop": True}
        trend("Sixteen", tags=tags, limits=(0, 5000), minutes=1440, settings=settings)
        settings = by_tag | {"stored_points": 6000, "label.position": "bottom"}
        trend("Total", tag="Total", limits=(0, 4 * 10**9), settings=settings, visible="Bit4")
        settings = {"x_axis.shown": False, "y_axis.shown": False}
        trend("No axes", tag="Flow", limits=(0, 1), minutes=30_000, settings=settings)
        settings = {"x_axis.grid": False, "y_axis.tick_numbers": False}
        trend("No numbers", tag="Flow", limits=(0, 1), settings=settings)
        settings = {"y_axis.grid": False, "times": False}
        trend("No times", tag="Flow", limits=(0, 1), settings=settings)
        settings = {"buttons.scroll": False, "buttons.clear": True}
        trend("No scroll", tag="Number1", limits=(-(5 * 10**9), 5 * 10**9), settings=settings)
    return hmi


def trends_of(page: objects.Screen) -> list[LineTrendGraph]:
    """Return the trends of *page* as `write_ea9` writes them."""
    contents = ProjectContents({tag.tag_name: tag for tag in TAGS}, None)
    return [obj.fitted(contents) for obj in page.objects if isinstance(obj, LineTrendGraph)]


def problems(obj: LineTrendGraph, values: dict[int, Any], tags: dict[int, str]) -> list[str]:
    """Return each setting of a trend in C-more that differs from *obj*."""
    found = []

    def held(rule: Rule, value: Any) -> Any:
        if value is None:
            return None
        if rule is COLOR:
            return f"{value & 0xFFFFFF:06x}"
        return tags.get(value) if isinstance(rule, TagRef) else value

    def wanted(rule: Rule, value: Any) -> Any:
        return PALETTE[value] if rule is COLOR and value is not None else value

    def array(key: int, count: int, default: Any) -> tuple[Any, ...]:
        return tuple(values.get(key, {}).get(n, default) for n in range(count))

    for prop in LineTrendGraph.SETTINGS:
        path, rule, value = prop.path, prop.rule, get_field(obj, prop.path)
        if value is None or isinstance(rule, Text | LanguageText | FontRef):
            continue
        key, index, default = PLACES.get(path, (prop.id & 0xFFF, None, None))
        got: Any = values.get(key, default)
        if path == "line_names":
            got, value = len(got), len(value)
        elif path == "line_styles":
            got = tuple(
                zip(array(DASHES, len(value), 0), array(WIDTHS, len(value), 1), strict=True)
            )
            value = tuple(((style - 1) % 3, 1 if style < 4 else 2) for style in value)
        elif path == "point_styles":
            got, value = array(key, len(value), 0), tuple(style - 1 for style in value)
        elif isinstance(rule, Each):
            got = tuple(held(rule.rule, item) for item in array(key, len(value), None))
            value = tuple(wanted(rule.rule, item) for item in value)
        else:
            got = got.get(index, default) if isinstance(got, dict) else got
            got, value = held(rule, got), wanted(rule, value)
            if got is None and value in (False, 0):
                continue
        if got != value:
            found.append(f"{obj.name}: {path} is {got!r}, not {value!r}.")
    return found


@pytest.mark.cmore
def test_cmore_imports_each_setting_of_a_trend(tmp_path: Path) -> None:
    hmi = build()
    source, converted = tmp_path / "trends.eap9", tmp_path / "trends.cmpv"
    write_ea9(source, hmi)
    out = tmp_path / "out"
    out.mkdir()
    target, merged = out / "target.cmpv", out / "merged.cmpv"
    shutil.copyfile(FIXTURES / "base" / "base_T7W.cmpv", target)
    owner = "live test of trends"
    with cd.CmoreLock(cd.default_lock_path(), owner) as lock:
        with cd.StartTurn(lock.path):
            convert_ea9(source, converted, timeout=cr.STEP_TIMEOUT)
        with cd.cmore_session(owner, held=lock) as (desktop, pid):
            s = cr.Session(desktop, pid, out, cr.Settings())
            s.start()
            s.open(target)
            import_screens(s, converted)
            s.save_as(merged)
            s.close()
            s.open(merged)
            rows = [json.loads(r) for r in dump_tables(desktop, pid, out / "tables.json")["Tag"]]
            assert desktop.temp_folder is not None
            (path,) = desktop.temp_folder.rglob(f"Scr{NUMBER}.kescr")
            number, found = read_screen(path.read_bytes())
            code, shots = cli(desktop, "screenshot", "--all", str(out / "shots"), "--pid", str(pid))
            s.close()

    assert code == 0, shots
    trends = trends_of(hmi.screens[0])
    assert number == NUMBER
    # The screen also has the text with its number.
    found = [
        item
        for obj, item in zip(hmi.screens[0].objects, found, strict=True)
        if type(obj) is LineTrendGraph
    ]
    names = {row["TagID"]: row["TagName"] for row in rows}
    report = []
    for obj, item in zip(trends, found, strict=True):
        rect = obj.rect
        assert item["rect"] == (rect.x, rect.y, rect.right, rect.bottom)
        report += problems(obj, item["values"], names)
    assert not report, "\n".join(report)


def test_the_trends_have_another_value_in_every_field() -> None:
    trends = trends_of(build().screens[0])
    common = {prop.path for prop in (*NAME, *FRAME_TYPE, *LABEL, *VISIBILITY, *END)}
    same = []
    for prop in LineTrendGraph.SETTINGS:
        values = {get_field(obj, prop.path) for obj in trends}
        # The live test does not compare a font.
        if prop.path not in common and not isinstance(prop.rule, FontRef) and len(values) < 2:
            same.append(prop.path)
    assert not same, same
