"""Live tests that EA1-PGM 4.51 opens, saves and imports the projects of `write_micro`.

    PYCMORE_LIVE=1 uv run pytest tests/test_micro_project_live.py

`devtools/micro_run_screens.py` runs the tests that have not passed yet. Another run of EA1-PGM or of EA-PGM
9.03 may go on at the same time.

The projects are those of `tests/micro_candidates.py`. Each run saves a picture of EA1-PGM in its folder.
A picture shows only the left half of one screen. So `test_ea1_pgm_draws_the_screen` writes a project for
each part of a screen. It also writes `expected1.txt` and so on, which say what each object must look
like. Compare each picture with its file, because a setting whose number means something else in EA1-PGM
passes every other test.
"""

from __future__ import annotations

import ast
import json
import runpy
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "devtools"))

import cmore_desktop as cd  # noqa: E402
import cmore_runner as cr  # noqa: E402

from pycmore.ea9 import objects
from pycmore.ea9._container import MICRO  # noqa: E402
from pycmore.ea9._fonts import Font, _read_list  # noqa: E402
from pycmore.ea9._records import parse_project  # noqa: E402
from pycmore.ea9._rect import Rect  # noqa: E402
from pycmore.ea9._script import made_script  # noqa: E402
from pycmore.ea9.micro import read_micro, write_micro  # noqa: E402
from pycmore.ea9.objects import Caption, ChangeScreen, PushButton, StaticText  # noqa: E402
from pycmore.screens import (  # noqa: E402
    PANEL_EA3_4IN,
    MicroAlarm,
    MicroMessage,
    Panel,
    Screen,
    button,
    numeric_display,
    numeric_entry,
    recipe_button,
    row,
    screen_button,
    text_lookup,
    when,
)
from pycmore.tags import Device, DeviceKind, Tag, TagDataType  # noqa: E402

from . import micro_candidates as candidates  # noqa: E402
from .micro_candidates import micro_screen  # noqa: E402

pytestmark = pytest.mark.cmore

SCREENS = candidates.screens()
FONT = Font("Arial", 9)


@pytest.fixture(autouse=True)
def _program() -> None:
    if not cd.MICRO.exe.is_file():
        pytest.fail(f"These tests need C-more Micro 4.51, and there is no {cd.MICRO.exe}.")


def _saved(tmp_path: Path, project: Path, name: str = "out") -> bytes:
    """Return the file that EA1-PGM saves after it opened *project*. The folder *name* has the pictures."""
    out = tmp_path / name
    result = cr.open_project(project, out, save_as="saved.mgp", record=True, editor=cd.MICRO)
    assert result["status"] == "ok", result["error"]
    assert result["changed_outside"]["files"] == []
    return (out / "saved.mgp").read_bytes()


@pytest.mark.parametrize("kind", ["click", "click serial"])
def test_ea1_pgm_keeps_every_setting_and_tag(tmp_path: Path, kind: DeviceKind) -> None:
    project = tmp_path / "written.mgp"
    tags = [replace(tag, device=tag.device and Device(kind)) for tag in candidates.TAGS]
    write_micro(project, SCREENS, tags)
    saved = _saved(tmp_path, project)
    assert candidates.differences(project.read_bytes(), saved) == []


@pytest.mark.parametrize("screen", SCREENS, ids=lambda screen: screen.title)
def test_ea1_pgm_draws_the_screen(tmp_path: Path, screen: objects.Screen) -> None:
    # The other screens stay blank, because the screen buttons need them. The screen gets the number 1.
    others = [
        micro_screen(s.number, s.title) for s in SCREENS if s.number not in (1, screen.number)
    ]
    if screen.number != 1:
        others.append(micro_screen(screen.number, SCREENS[0].title))
    for number, page in enumerate(candidates.pages(screen), 1):
        project = tmp_path / f"page{number}.mgp"
        write_micro(project, [page, *others], candidates.TAGS)
        lines = "\n".join(candidates.expected(page))
        (tmp_path / f"expected{number}.txt").write_text(lines + "\n", encoding="utf-8")
        _saved(tmp_path, project, f"out{number}")
        assert list((tmp_path / f"out{number}" / "record").glob("*.png"))


def test_ea1_pgm_draws_and_keeps_each_font(tmp_path: Path) -> None:
    for number, page in enumerate(candidates.font_pages(), 1):
        project = tmp_path / f"page{number}.mgp"
        write_micro(project, [page], [])
        lines = "\n".join(candidates.expected(page))
        (tmp_path / f"expected{number}.txt").write_text(lines + "\n", encoding="utf-8")
        saved = _saved(tmp_path, project, f"out{number}")
        written, kept = (
            [(font.name, font.charset, font.size, font.flags) for font in _read_list(section)[0]]
            for file in (project.read_bytes(), saved)
            if (section := parse_project(file, MICRO).sections[0]) is not None
        )
        assert set(written) <= set(kept)


def _run(script: str, *arguments: object, out: Path) -> None:
    """Run *script* of devtools, and check that it changed no file of the user."""
    command = [sys.executable, str(ROOT / "devtools" / script), *map(str, arguments)]
    command += ["--out", str(out)]
    done = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=600)
    assert done.returncode == 0, done.stderr
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    assert result["changed_outside"]["files"] == []


def _imported(target: Path, source: Path, out: Path, *options: str) -> bytes:
    """Return a copy of *target* into which EA1-PGM imported all screens and tags of *source*."""
    _run("micro_import_screens.py", target, source, "--tags", *options, out=out)
    return (out / "imported.mgp").read_bytes()


def test_an_import_brings_the_screens_and_tags(tmp_path: Path) -> None:
    source, target = tmp_path / "source.mgp", tmp_path / "target.mgp"
    write_micro(source, SCREENS, candidates.TAGS)
    own = micro_screen(900, "Own", (StaticText("ST", Rect(4, 4, 90, 30), content=Caption("Own")),))
    write_micro(target, [own], [Tag("OWN TAG", TagDataType.DISCRETE)])
    imported = _imported(target, source, tmp_path / "out")
    # The target keeps its own screen and tag. Everything else is that of the source.
    found = candidates.differences(source.read_bytes(), imported)
    screens = [screen.number for screen in SCREENS]
    own_tag = "tag 'OWN TAG': only in the second file"
    assert sorted(found) == sorted([own_tag, f"screens {screens} -> {[*screens, 900]}"])


def test_an_import_leaves_the_alarms_behind(tmp_path: Path) -> None:
    tag = Tag("BIT", TagDataType.DISCRETE)
    old, new = (MicroAlarm(text, when("BIT", "==", 1)) for text in ("Old", "New"))
    source, target = tmp_path / "source.mgp", tmp_path / "target.mgp"
    write_micro(source, [micro_screen(2, "New")], [tag], alarms=[new])
    for number, alarms in enumerate(((), (old,))):
        write_micro(target, [micro_screen(1, "Own")], [tag], alarms=alarms)
        out = tmp_path / f"out{number}"
        _imported(target, source, out, "--messages")
        project = read_micro(out / "imported.mgp")
        assert [each.number for each in project.screens] == [1, 2]
        assert project.alarms == alarms


class _Edit(ast.NodeTransformer):
    """Change texts of a script, and take out the call for the object *gone*, wherever the lines of the script end."""

    def __init__(self, changes: dict[str, str], gone: str) -> None:
        self.changes, self.gone = changes, gone
        self.found: set[object] = set()

    def visit_Constant(self, node: ast.Constant) -> ast.Constant:
        if not isinstance(node.value, str) or node.value not in self.changes:
            return node
        self.found.add(node.value)
        return ast.Constant(self.changes[node.value])

    def visit_Expr(self, node: ast.Expr) -> ast.AST | None:
        match node.value:
            case ast.Call(args=[ast.Constant(value=self.gone), *_]):
                self.found.add(self.gone)
                return None
        return self.generic_visit(node)


def test_an_old_project_gets_its_screens_back_from_a_script(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Take the steps of "Start from an old project" in docs/guides/screens-old-project.md, also the last one."""
    monkeypatch.chdir(tmp_path)
    tags = [
        Tag("PUMP", TagDataType.DISCRETE, "C1", Device("click serial", "LINE3")),
        Tag("LEVEL", TagDataType.SIGNED_INT_16, "DS1", Device("click serial", "LINE3")),
        Tag("AUTO", TagDataType.DISCRETE),
        Tag("HORN", TagDataType.DISCRETE, "C2", Device("click serial", "LINE3")),
        Tag("STEP", TagDataType.UNSIGNED_INT_16),
    ]
    messages = {1: MicroMessage(1, "Filling"), 7: MicroMessage(7, "Tank is full", text_color=16)}
    with Panel(PANEL_EA3_4IN, tags=tags) as hmi:
        with Screen(1, "Main"), row():
            button("Start", tag="PUMP", visible="AUTO")
            numeric_display("Level", tag="LEVEL", digits=5)
            screen_button("Settings", to=2)
            button("Horn", tag="HORN")
        with Screen(2, "Settings"), row():
            numeric_entry("Level", tag="LEVEL", limits=(0, 100), digits=5)
            screen_button("Back", to=1)
        with Screen(3, "Batch"):
            text_lookup("Step", tag="STEP")
            recipe_button("Mix", values={"STEP": 7})
    write_micro("old.mgp", hmi, messages=messages)

    script = made_script(read_micro("old.mgp"))
    assert (script.missing, script.problems) == (0, ())
    # Somebody changes a text, takes out the button Horn, and writes the names of the tags in small letters.
    changes = {"Start": "Run", **{tag.tag_name: tag.tag_name.capitalize() for tag in tags}}
    edit = _Edit(changes, "Horn")
    code = ast.unparse(edit.visit(ast.parse(script.text)))
    assert edit.found == {*changes, "Horn"}
    Path("new.py").write_text(code, encoding="utf-8")
    runpy.run_path("new.py")

    old, new = tmp_path / "old.mgp", tmp_path / "old tidy.mgp"
    out = tmp_path / "out"
    imported = _imported(old, new, out)
    # The project gets only the screens. No tag has a second copy, such as LEVEL(1). EA1-PGM does not add the uses
    # on the imported screens to the count of a tag that the project has.
    found = candidates.differences(old.read_bytes(), imported)
    assert found == ["screens [1, 2, 3] -> [1, 2, 3, 101, 102, 103]"]
    found = candidates.differences(new.read_bytes(), imported)
    horn = "tag 'HORN': Ref 0 -> 1"  # Only an old screen uses it.
    assert found == [horn, "screens [101, 102, 103] -> [1, 2, 3, 101, 102, 103]"]
    # The import was without Message Database, so the project has its own messages.
    assert read_micro(out / "imported.mgp").messages == messages

    _run(
        "micro_delete_screens.py",
        out / "imported.mgp",
        "--first",
        3,
        "--count",
        out=tmp_path / "del",
    )
    deleted, counted = (
        (tmp_path / "del" / f"{n}.mgp").read_bytes() for n in ("deleted", "counted")
    )
    # The new screens and all tags stay. EA1-PGM counts the uses again only in the Tag Name Database.
    assert candidates.differences(new.read_bytes(), deleted) == [horn]
    assert candidates.differences(new.read_bytes(), counted) == []

    # Somebody changes a message. The guide says to delete the old messages before the import.
    changed = {**messages, 7: replace(messages[7], text="Empty the tank")}
    write_micro("changed.mgp", hmi, messages=changed)
    _imported(old, tmp_path / "changed.mgp", tmp_path / "msg", "--messages", "--delete-messages")
    assert read_micro(tmp_path / "msg" / "imported.mgp").messages == changed


def test_new_screens_get_the_numbers_of_the_old_ones(tmp_path: Path) -> None:
    """Take the steps of "Screen numbers" in docs/guides/screens-import.md. Every button must follow its screen."""

    def write(name: str, first: int) -> Path:
        with Panel(PANEL_EA3_4IN) as hmi:
            with Screen(first, f"{name} main", next=f"{name} more"), row():
                screen_button("Last", to=f"{name} last")
            with Screen(first + 1, f"{name} more", back=f"{name} main", next=f"{name} last"):
                screen_button("Home", to=f"{name} main")
            with Screen(first + 2, f"{name} last", back=f"{name} more"):
                screen_button("Home", to=f"{name} main")
        write_micro(tmp_path / f"{name}.mgp", hmi)
        return tmp_path / f"{name}.mgp"

    def links(path: Path) -> dict[tuple[int, str], dict[str, object]]:
        return {
            (page.number, page.title): {
                each.name: each.screen for each in page.objects if isinstance(each, ChangeScreen)
            }
            for page in read_micro(path).screens
        }

    _imported(write("Old", 1), write("New", 101), tmp_path / "import")
    steps = ["delete:1", "delete:2", "delete:3", "rename:101:1", "rename:102:2", "rename:103:3"]
    out = tmp_path / "out"
    _run("renumber_screens.py", tmp_path / "import" / "imported.mgp", *steps, out=out)
    # The script opened the saved file again and compared the Screen List.
    assert links(out / "renumbered.mgp") == {
        (1, "New main"): {"SB_Next": 2, "SB_Last": 3},
        (2, "New more"): {"SB_Back": 1, "SB_Next": 3, "SB_Home": 1},
        (3, "New last"): {"SB_Back": 2, "SB_Home": 1},
    }


def test_ea1_pgm_keeps_the_capitals_of_a_tag_name(tmp_path: Path) -> None:
    tag = Tag("Pumpe1_Kühlung", TagDataType.DISCRETE, "C1", Device("click"))
    button = PushButton("PB", Rect(10, 10, 100, 60), tag=tag.tag_name)
    button = replace(button, off=Caption(text="Start", font=FONT))
    project = tmp_path / "written.mgp"
    write_micro(project, [micro_screen(1, "Main", (button,))], [tag])
    saved = _saved(tmp_path, project)
    rows = candidates.tag_rows(parse_project(saved, MICRO))
    assert [row["TagName"] for n, row in rows.items() if n < 30001] == ["PUMPE1_KÜHLUNG"]
