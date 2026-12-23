"""Test `pycmore.screens`, and how its writers and its preview read a panel."""

from __future__ import annotations

import importlib.util
import inspect
import sys
from enum import Enum
from pathlib import Path
from typing import Any, get_args

import pytest

from pycmore import Tag, TagDataType, screens
from pycmore.ea9 import build
from pycmore.ea9._calls import KINDS
from pycmore.ea9.micro import read_micro
from pycmore.ea9.project import panel_contents
from pycmore.screens import (
    PANEL_7IN,
    PANEL_EA3_4IN,
    LayoutError,
    PanelSize,
    button,
    lamp,
    panel,
    screen,
    text,
    write_ea9,
    write_micro,
)

RUN = Tag("Run", TagDataType.DISCRETE)
STOP = Tag("Stop", TagDataType.DISCRETE)

# An argument decides these settings, so no error about `settings=` names their enums.
ONLY_ARGUMENTS = {"AlarmView", "RecipeType", "TagOption"}
# A user writes a frame as one of the names in `FrameName`, so its enum is not public.
NOT_PUBLIC = ONLY_ARGUMENTS | {"Frame"}


def _panel(size: Any = PANEL_7IN, tags: Any = (RUN,)) -> Any:
    with panel(size, tags=tags) as hmi, screen(1, "Main"):
        lamp("Run", tag="Run")
    return hmi


def test_the_module_has_every_function_and_both_writers() -> None:
    assert set(build.__all__) | {"write_ea9", "write_micro"} <= set(screens.__all__)
    assert len(set(screens.__all__)) == len(screens.__all__)


def test_the_module_has_every_enum_that_a_setting_takes() -> None:
    enums = set()
    for kind in KINDS.values():
        for prop in kind.cls.SETTINGS:
            rule: Any = prop.rule
            while hasattr(rule, "rule"):
                rule = rule.rule
            if getattr(rule, "enum", None) is not None:
                enums.add(rule.enum.__name__)
    assert enums - set(screens.__all__) == NOT_PUBLIC
    extra = {name for name in screens.__all__ if name not in build.__all__} - enums
    assert extra == {"Colors", "write_ea9", "write_micro"}


@pytest.mark.parametrize("name", screens.__all__)
def test_every_name_has_a_docstring_without_private_modules(name: str) -> None:
    value = getattr(screens, name)
    if not callable(value) or name == "FrameName":
        return  # A constant and a `Literal` have their docstring in the source only.
    doc = value.__doc__
    assert doc, name
    if isinstance(value, type) and issubclass(value, Enum):
        assert doc != Enum.__doc__, name
    assert "pycmore.ea9" not in (inspect.getdoc(value) or ""), name


def test_a_writer_reads_the_screens_and_the_tags_of_a_panel() -> None:
    hmi = _panel()
    assert panel_contents(hmi, None, micro=False) == (hmi.screens, hmi.tags)
    assert list(hmi.tags.values()) == [RUN]


def test_tags_that_the_caller_passes_replace_those_of_the_panel() -> None:
    assert panel_contents(_panel(), [RUN, STOP], micro=False)[1] == [RUN, STOP]


def test_a_writer_accepts_screens_and_tags_on_their_own() -> None:
    hmi = _panel()
    assert tuple(panel_contents(hmi.screens, [RUN], micro=False)[0]) == hmi.screens


def test_write_ea9_writes_a_panel(tmp_path: Path) -> None:
    with panel(PANEL_7IN) as hmi, screen(1, "Main"):
        text("Hall 3")
    write_ea9(tmp_path / "panel.eap9", hmi)
    write_ea9(tmp_path / "screens.eap9", hmi.screens)
    assert (tmp_path / "panel.eap9").read_bytes() == (tmp_path / "screens.eap9").read_bytes()


@pytest.mark.skipif(sys.platform != "win32", reason="Reading the tags needs the Jet database.")
def test_write_micro_writes_a_panel(tmp_path: Path) -> None:
    with panel(PANEL_EA3_4IN) as hmi, screen(1, "Main"):
        text("Hall 3")
    write_micro(tmp_path / "panel.mgp", hmi, click="serial")
    assert read_micro(tmp_path / "panel.mgp")


def test_each_writer_refuses_the_panel_of_the_other(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="write_micro"):
        write_ea9(tmp_path / "a.eap9", _panel(PANEL_EA3_4IN))
    with pytest.raises(ValueError, match="write_ea9"):
        write_micro(tmp_path / "a.mgp", _panel(), click="serial")
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(("width", "height"), [(320, 240), (272, 480), (1024, 600)])
def test_write_micro_refuses_another_size_than_that_of_its_project(
    tmp_path: Path, width: int, height: int
) -> None:
    with panel(PanelSize(width, height, micro=True)) as hmi, screen(1, "Main"):
        text("Hall 3")
    with pytest.raises(ValueError, match=f"a C-more Micro of {width} x {height} pixels"):
        write_micro(tmp_path / "a.mgp", hmi, click="serial")
    assert not list(tmp_path.iterdir())


def test_an_open_panel_is_not_written(tmp_path: Path) -> None:
    with panel(PANEL_7IN, tags=[RUN]) as hmi:
        with screen(1, "Main"):
            lamp("Run", tag="Run")
        with pytest.raises(LayoutError, match="Call write_ea9"):
            write_ea9(tmp_path / "a.eap9", hmi)
        with pytest.raises(LayoutError, match="Call save_preview"):
            hmi.save_preview(tmp_path)
    assert not list(tmp_path.iterdir())


def test_a_panel_with_an_error_is_not_written(tmp_path: Path) -> None:
    with pytest.raises(LayoutError), panel(PANEL_7IN, tags=[RUN]) as hmi:
        with screen(1, "Main"):
            lamp("Run", tag="Run")
        with screen(2, "Wrong"):
            lamp("Run", tag="Rum")
    with pytest.raises(LayoutError, match="an error ended it"):
        write_ea9(tmp_path / "a.eap9", hmi)
    with pytest.raises(LayoutError, match="an error ended it"):
        hmi.save_preview(tmp_path / "preview")
    assert not list(tmp_path.iterdir())


def test_the_preview_has_a_file_for_each_screen(tmp_path: Path) -> None:
    with panel(PANEL_7IN, tags=[RUN]) as hmi:
        with screen(1, "Main"):
            lamp("Run", tag="Run", on="RUNNING", off="STOPPED")
        with screen(12, 'In/Out: "A"'):
            button("Run", tag="Run")
    paths = hmi.save_preview(tmp_path / "new" / "off")
    assert [path.name for path in paths] == ["1 - Main.svg", "12 - In_Out_ _A_.svg"]
    assert all(path.read_text(encoding="utf-8").startswith("<svg") for path in paths)
    assert "STOPPED" in paths[0].read_text(encoding="utf-8")
    on = hmi.save_preview(tmp_path / "on", state="on")[0].read_text(encoding="utf-8")
    assert "RUNNING" in on and "STOPPED" not in on


@pytest.mark.filterwarnings("ignore::pycmore.screens.LayoutWarning")
def test_the_preview_shortens_a_long_title(tmp_path: Path) -> None:
    with panel(PANEL_7IN) as hmi:
        for number in (1, 2):
            with screen(number, "x" * 260):
                text("Hall 3")
    paths = hmi.save_preview(tmp_path)
    assert [path.name for path in paths] == [f"{n} - {'x' * 60}.svg" for n in (1, 2)]
    assert all(path.is_file() for path in paths)


def test_the_settings_page_leaves_out_what_an_argument_always_decides() -> None:
    path = Path(__file__).parents[1] / "docs" / "gen_reference.py"
    spec = importlib.util.spec_from_file_location("gen_reference", path)
    assert spec is not None and spec.loader is not None
    generator = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = generator  # `dataclass` looks its module up there.
    spec.loader.exec_module(generator)
    assert generator._decided("button") == {"tag", "action", "on.text", "off.text"}
    # With a tag, `off_color` of a box is a setting. Without one, it is an error.
    assert generator._decided("box") == {"tag"}
    page = generator._settings_tables()
    assert not [name for name in ONLY_ARGUMENTS if name in page]
    assert page.count("<td") == 128
    # The page has the names of the frames, and no name of the private enum.
    assert all(f'`"{name}"`' in page for name in get_args(screens.FrameName))
    assert "| `frame` | [the name of a frame](#frames) |" in page
    assert "screens.Frame)" not in page
