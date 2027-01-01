"""Test `pycmore.screens`, and how its writers and its preview read a panel."""

from __future__ import annotations

import importlib.util
import inspect
import pydoc
import re
import subprocess
import sys
from enum import Enum
from pathlib import Path
from typing import Any, get_args

import pytest

from pycmore import Tag, TagDataType, screens
from pycmore.ea9 import _fonts, _schema, build, kinds
from pycmore.ea9._calls import KINDS
from pycmore.ea9.micro import read_micro
from pycmore.ea9.project import panel_contents
from pycmore.screens import (
    PANEL_7IN,
    PANEL_EA3_4IN,
    LayoutError,
    Panel,
    PanelSize,
    Popup,
    Screen,
    button,
    lamp,
    text,
    write_ea9,
    write_micro,
)

DOCS = Path(__file__).parents[1] / "docs"
RUN = Tag("Run", TagDataType.DISCRETE)
STOP = Tag("Stop", TagDataType.DISCRETE)

ENUMS = {
    name
    for module in (_fonts, _schema, kinds)
    for name, value in vars(module).items()
    if isinstance(value, type) and issubclass(value, Enum)
} - {"Enum", "IntEnum", "StrEnum", "TagDataType"}


def _panel(size: Any = PANEL_7IN, tags: Any = (RUN,)) -> Any:
    with Panel(size, tags=tags) as hmi, Screen(1, "Main"):
        lamp("Run", tag="Run")
    return hmi


def test_the_module_has_every_function_and_both_writers() -> None:
    names = set(build.__all__) - ENUMS
    others = {"Colors", "LanguageProblem", "check_languages", "write_ea9", "write_micro"}
    others |= {"MicroAlarm", "MicroMessage", "ScreenProject"}
    others |= {"read_ea9", "read_micro", "write_micro_alarms", "write_script"}
    assert set(screens.__all__) == names | others
    assert len(set(screens.__all__)) == len(screens.__all__)


def test_the_module_and_its_docs_name_no_enum() -> None:
    """A user writes a word for each choice."""
    assert len(ENUMS) > 45
    assert not [name for name in vars(screens) if name in ENUMS]
    guides = sorted((DOCS / "guides").glob("screens*.md"))
    assert len(guides) == 8  # The seven pages about screens, and the one about pictures of them.
    pages = [guide.read_text(encoding="utf-8") for guide in guides]
    pages += [inspect.getdoc(getattr(screens, name)) or "" for name in screens.__all__]
    pages += [screens.__doc__ or "", build.__doc__ or "", _reference()._settings_tables()]
    any_enum = "|".join(ENUMS)
    pattern = re.compile(rf"\b(?:{any_enum})[.][A-Z]|`(?:{any_enum})`")
    assert not [found[0] for page in pages for found in pattern.finditer(page)]


@pytest.mark.parametrize("name", screens.__all__)
def test_every_name_has_a_docstring_without_private_modules(name: str) -> None:
    value = getattr(screens, name)
    if not callable(value) or name in ("ActionName", "FrameName", "PasswordGroup"):
        return  # A constant and a `Literal` have their docstring in the source only.
    doc = value.__doc__
    assert doc, name
    if isinstance(value, type) and issubclass(value, Enum):
        assert doc != Enum.__doc__, name
    assert "pycmore.ea9" not in (inspect.getdoc(value) or ""), name


def test_a_writer_reads_the_screens_and_the_tags_of_a_panel() -> None:
    hmi = _panel()
    assert panel_contents(hmi, None, micro=False) == ({1: hmi.screens[0]}, hmi.tags, None)
    assert len(hmi.screens) == 1
    assert list(hmi.tags.values()) == [RUN]


def test_the_type_of_a_panel_has_a_public_name() -> None:
    assert type(_panel()) is Panel


def test_a_panel_shows_only_what_a_user_may_use() -> None:
    hmi: Any = _panel()
    public = [name for name in dir(hmi) if not name.startswith("_")]
    assert public == ["save_preview", "screens", "size", "tags", "theme_file", "warnings"]
    for name in public[1:]:
        with pytest.raises(AttributeError):
            setattr(hmi, name, None)


@pytest.mark.parametrize(
    ("block", "arguments"),
    [
        (Panel, "size theme tags gap padding font exponents"),
        (Screen, "number title back next title_bar gap padding theme font password"),
        (Popup, "number title tag over modal close at width height gap padding font password"),
    ],
)
def test_the_help_of_a_block_shows_its_arguments(block: Any, arguments: str) -> None:
    assert list(inspect.signature(block).parameters) == arguments.split()
    assert pydoc.plain(pydoc.render_doc(block)).count(f"{block.__name__}(") > 0


@pytest.mark.parametrize("block", ["Panel", "Popup", "Screen"])
def test_an_import_of_an_old_name_says_what_to_write(block: str) -> None:
    old = block.lower()
    with pytest.raises(ImportError) as caught:
        exec(f"from pycmore.screens import {old}")
    assert str(caught.value) == (
        f"pycmore.screens has no {old}. Write {block} instead. Three blocks have a capital: "
        "Panel, Screen and Popup."
    )
    with pytest.raises(ImportError, match=f"Write {block} instead"):
        getattr(screens, old)
    assert old not in screens.__all__ and old not in dir(screens)


def test_another_wrong_name_has_the_error_of_python() -> None:
    with pytest.raises(ImportError, match="cannot import name 'paneel'"):
        exec("from pycmore.screens import paneel")
    assert not hasattr(screens, "paneel")


def test_a_type_checker_finds_a_wrong_name(tmp_path: Path) -> None:
    script = tmp_path / "script.py"
    script.write_text(
        "from pycmore.screens import PANEL_7IN, Panel, Screen\n"
        "from pycmore.screens import paneel\n"
        "from pycmore.screens import panel\n"
        "with Panel(PANEL_7IN), Screen(1, bak=2):\n"
        "    pass\n",
        encoding="utf-8",
    )
    command = ["check", "--python", sys.prefix, "--output-format", "concise", str(script)]
    ran = subprocess.run(
        [sys.executable, "-m", "ty", *command], capture_output=True, text=True, cwd=tmp_path
    )
    found = re.findall(
        r"script\.py:(\d+):[^`]*`(?:pycmore\.screens` has no member `)?(\w+)`", ran.stdout
    )
    assert found == [("2", "paneel"), ("3", "panel"), ("4", "bak")], ran.stdout + ran.stderr


def test_tags_that_the_caller_passes_replace_those_of_the_panel() -> None:
    tags = {"Run": RUN, "Stop": STOP}
    assert panel_contents(_panel(), [RUN, STOP], micro=False)[1] == tags


def test_a_writer_accepts_screens_and_tags_on_their_own() -> None:
    hmi = _panel()
    assert tuple(panel_contents(hmi.screens, [RUN], micro=False)[0].values()) == hmi.screens


def test_write_ea9_writes_a_panel(tmp_path: Path) -> None:
    with Panel(PANEL_7IN) as hmi, Screen(1, "Main"):
        text("Hall 3")
    write_ea9(tmp_path / "panel.eap9", hmi)
    write_ea9(tmp_path / "screens.eap9", hmi.screens)
    assert (tmp_path / "panel.eap9").read_bytes() == (tmp_path / "screens.eap9").read_bytes()


def test_write_micro_writes_a_panel(tmp_path: Path) -> None:
    with Panel(PANEL_EA3_4IN) as hmi, Screen(1, "Main"):
        text("Hall 3")
    write_micro(tmp_path / "panel.mgp", hmi)
    write_micro(tmp_path / "screens.mgp", hmi.screens)
    assert (tmp_path / "panel.mgp").read_bytes() == (tmp_path / "screens.mgp").read_bytes()


@pytest.mark.skipif(sys.platform != "win32", reason="Reading the tags needs the Jet database.")
def test_read_micro_reads_what_write_micro_wrote(tmp_path: Path) -> None:
    with Panel(PANEL_EA3_4IN) as hmi, Screen(1, "Main"):
        text("Hall 3")
    write_micro(tmp_path / "panel.mgp", hmi)
    assert [page.title for page in read_micro(tmp_path / "panel.mgp").screens] == ["Main"]


def test_each_writer_refuses_the_panel_of_the_other(tmp_path: Path) -> None:
    micro, cm5 = _panel(PANEL_EA3_4IN), _panel()
    for built in (micro, micro.screens):
        with pytest.raises(ValueError, match="write_micro"):
            write_ea9(tmp_path / "a.eap9", built, [RUN])
    for built in (cm5, cm5.screens):
        with pytest.raises(ValueError, match="PANEL_EA3_4IN or PANEL_EA3_6IN.* write_ea9"):
            write_micro(tmp_path / "a.mgp", built, [RUN])
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(("width", "height"), [(800, 600), (241, 320), (1024, 600)])
def test_write_micro_refuses_another_size_than_that_of_its_project(
    tmp_path: Path, width: int, height: int
) -> None:
    with Panel(PanelSize(width, height, micro=True)) as hmi, Screen(1, "Main"):
        text("Hall 3")
    for built in (hmi, hmi.screens):
        with pytest.raises(ValueError, match=f"a C-more Micro of {width} x {height} pixels"):
            write_micro(tmp_path / "a.mgp", built)
    assert not list(tmp_path.iterdir())


def test_an_open_panel_is_not_written(tmp_path: Path) -> None:
    with Panel(PANEL_7IN, tags=[RUN]) as hmi:
        with Screen(1, "Main"):
            lamp("Run", tag="Run")
        with pytest.raises(LayoutError, match="Call write_ea9"):
            write_ea9(tmp_path / "a.eap9", hmi)
        with pytest.raises(LayoutError, match="Call save_preview"):
            hmi.save_preview(tmp_path)
    assert not list(tmp_path.iterdir())


def test_a_panel_with_an_error_is_not_written(tmp_path: Path) -> None:
    with pytest.raises(LayoutError), Panel(PANEL_7IN, tags=[RUN]) as hmi:
        with Screen(1, "Main"):
            lamp("Run", tag="Run")
        with Screen(2, "Wrong"):
            lamp("Run", tag="Rum")
    with pytest.raises(LayoutError, match="an error ended it"):
        write_ea9(tmp_path / "a.eap9", hmi)
    with pytest.raises(LayoutError, match="an error ended it"):
        hmi.save_preview(tmp_path / "preview")
    assert not list(tmp_path.iterdir())


def test_the_preview_has_a_file_for_each_screen(tmp_path: Path) -> None:
    with Panel(PANEL_7IN, tags=[RUN]) as hmi:
        with Screen(1, "Main"):
            lamp("Run", tag="Run", on="RUNNING", off="STOPPED")
        with Screen(12, 'In/Out: "A"'):
            button("Run", tag="Run")
    paths = hmi.save_preview(tmp_path / "new" / "off")
    assert [path.name for path in paths] == ["1 - Main.svg", "12 - In_Out_ _A_.svg"]
    assert all(path.read_text(encoding="utf-8").startswith("<svg") for path in paths)
    assert "STOPPED" in paths[0].read_text(encoding="utf-8")
    on = hmi.save_preview(tmp_path / "on", state="on")[0].read_text(encoding="utf-8")
    assert "RUNNING" in on and "STOPPED" not in on


@pytest.mark.filterwarnings("ignore::pycmore.screens.LayoutWarning")
def test_the_preview_shortens_a_long_title(tmp_path: Path) -> None:
    with Panel(PANEL_7IN) as hmi:
        for number in (1, 2):
            with Screen(number, "x" * 260):
                text("Hall 3")
    paths = hmi.save_preview(tmp_path)
    assert [path.name for path in paths] == [f"{n} - {'x' * 60}.svg" for n in (1, 2)]
    assert all(path.is_file() for path in paths)


def _reference() -> Any:
    """Return the module `docs/gen_reference.py`."""
    spec = importlib.util.spec_from_file_location("gen_reference", DOCS / "gen_reference.py")
    assert spec is not None and spec.loader is not None
    generator = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = generator  # `dataclass` looks its module up there.
    spec.loader.exec_module(generator)
    return generator


def test_the_settings_page_leaves_out_what_an_argument_always_decides() -> None:
    generator = _reference()

    def refused(function: str) -> set[str]:
        return (
            KINDS[function].settings().keys() - generator.accepted(function).keys() - {"password"}
        )

    assert refused("button") == {"name", "tag", "action", "on.text", "off.text"}
    # With a tag, `off_color` of a box is a setting. Without one, it is an error.
    assert refused("box") == {"name", "tag"}
    pages = {"next_page", "previous_page", "rollover"}
    assert refused("screen_list") == {"name", "screens", "all_screens", *pages}
    page = generator._settings_tables()
    assert '"word_tag"' not in page
    assert page.count("<td") == 128
    # The page has the names of the frames, and no name of the private enum.
    assert all(f'`"{name}"`' in page for name in get_args(screens.FrameName))
    assert "| `frame` | Misc/Frame Type | [the name of a frame](#frames) |" in page
    # A table has the words of each choice. The fill effects and the fonts have their own section.
    assert '| `access` | General/Type | `"edit"`, `"look"`, `"load"` |' in page
    assert '| `column_order` |  | a tuple. Each value: `"row_number"`, ' in page
    assert "| `on.back_effect` | On Text/Back Color | [a fill effect](#fill-effects) |" in page
    assert '`"diagonal_down_4a"`' in page and '`"Verdana"`' in page and '`"KOYO8x64LO"`' in page
    assert "- `look`: The picture of a `switch`. C-more calls them Switch 1 to" in page
    assert '| `sound` | Option/Sound/Sound Type | `"beep"` |' in page
    assert "sound_library" not in page
    # The page has our name of a setting and of an object beside the name in C-more.
    assert set(generator.OBJECTS) == set(KINDS)
    assert "| `press_delay` | Option/Press Delay | " in page
    assert "| `look` | General/Object Style | " in page
    assert "The EA9 editor calls this object Lookup Text, and C-more 9.03 calls it Message" in page
    # Four functions have no `look`, because their style changes what a press does.
    assert page.count("| `object_style` |") == 4 and "_delay_seconds`" not in page
    assert "arguments too: `look`, `press_delay`, `label`." in page


def test_the_settings_page_does_not_need_an_import_before_it() -> None:
    """The functions of the tables are known only after an import of `pycmore.screens`."""
    code = (
        "import runpy; found = runpy.run_path('docs/gen_reference.py'); "
        "assert '## Settings of switch' in found['_settings_tables']()"
    )
    subprocess.run([sys.executable, "-c", code], check=True, cwd=DOCS.parent)


def test_an_error_about_the_panel_or_the_screens_names_what_to_write(tmp_path: Path) -> None:
    small, large = screens.PANEL_EA3_4IN, screens.PANEL_7IN
    for size, write, name, said in (
        (small, screens.write_ea9, "a.eap9", "another size to Panel, such as PANEL_4IN"),
        (large, screens.write_micro, "a.mgp", "Pass PANEL_EA3_4IN or PANEL_EA3_6IN to Panel"),
    ):
        with screens.Panel(size) as hmi, screens.Screen(1, "Main"):
            pass
        with pytest.raises(ValueError, match=said):
            write(tmp_path / name, hmi)
        with pytest.raises(TypeError, match="Expected one hmi, or a list of screens such as"):
            write(tmp_path / name, [hmi])  # ty: ignore[invalid-argument-type]


def test_a_writer_needs_a_screen(tmp_path: Path) -> None:
    for write, name in ((screens.write_ea9, "a.eap9"), (screens.write_micro, "a.mgp")):
        with pytest.raises(ValueError, match=r"^There are no screens\. Pass at least one\.$"):
            write(tmp_path / name, [])
        assert not (tmp_path / name).exists()


def test_an_error_names_the_block_that_a_call_is_inside() -> None:
    with pytest.raises(screens.LayoutError, match=r"It is inside Popup\(\) at"):
        with screens.Panel(screens.PANEL_7IN), screens.Popup(2, "Pump", tag="Show"):
            with screens.Screen(3):
                pass
    with pytest.raises(screens.LayoutError, match=r"It is inside pages\(\) at"):
        with screens.Panel(screens.PANEL_7IN):
            for _ in screens.pages("Pumps", [1], per_screen=1, start=5):
                with screens.Screen(3):
                    pass
