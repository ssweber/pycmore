"""Tests of `pycmore.toml` and of `[tool.pycmore]`, which set the theme of a project."""

from __future__ import annotations

import subprocess
import sys
import zipfile
from dataclasses import fields, replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.ea9 import _theme_file
from pycmore.ea9.build import (
    CLASSIC,
    PANEL_4IN,
    PANEL_7IN,
    PANEL_EA3_4IN,
    PLANT_DARK,
    PLANT_LIGHT,
    Font,
    PanelSize,
    Style,
    Theme,
)
from pycmore.ea9.themes import Colors

from .ea9_reports import report

SCRIPT = """
from pycmore.ea9.build import *
with Panel(size, *themes) as hmi:
    with Screen(1, "Test"):
        button("Start", tag="Start", style=style)
"""
WHOLE = """\
# The look of the shop.
theme = "plant_dark"
frame = "raised"
smallest_label = 10
smallest_text = 14
button_font = { name = "Verdana", size = 15, bold = true }
success = { text = 0, back = 91 }

[panel_4in]
smallest_text = 11
button_font = { name = "Verdana", size = 11 }
"""


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    """Return the folder of a script in a repository."""
    (tmp_path / ".git").mkdir()
    (tmp_path / "hmi.py").write_text(SCRIPT, encoding="utf-8")
    return tmp_path


def run(
    script: Path | str, size: PanelSize = PANEL_7IN, *themes: object, style: Style | None = None
) -> Any:
    """Run `SCRIPT` as the file *script*, and return its panel."""
    values: dict[str, Any] = {"size": size, "themes": themes, "style": style}
    exec(compile(SCRIPT, str(script), "exec"), values)
    return values["hmi"]


def theme_of(hmi: Any) -> Theme:
    return hmi._context.theme


def mistakes(folder: Path, text: str, name: str = "pycmore.toml") -> list[str]:
    """Return the problems of a file with *text*, without its path."""
    path = folder / name
    path.write_text(text, encoding="utf-8")
    problems, warnings = report(lambda: run(folder / "hmi.py"))
    assert warnings == ()
    assert all(problem.startswith(str(path)) for problem in problems)
    return [problem.removeprefix(str(path)).removeprefix(":") for problem in problems]


# What the file sets


def test_the_file_sets_the_theme_of_the_panel(folder: Path) -> None:
    (folder / "pycmore.toml").write_text(WHOLE, encoding="utf-8")
    hmi = run(folder / "hmi.py")
    assert (
        theme_of(hmi)
        == replace(
            PLANT_DARK,
            frame="raised",
            smallest_label=10,
            smallest_text=14,
            button_font=Font("Verdana", 15, bold=True),
            success=Colors(0, 91),
        ).with_fonts()
    )
    assert hmi.theme_file == folder / "pycmore.toml"
    assert hmi.warnings == ()


def test_a_4_inch_panel_gets_its_own_table_after_the_other_keys(folder: Path) -> None:
    (folder / "pycmore.toml").write_text(WHOLE, encoding="utf-8")
    # Two panels of one script can have different sizes.
    large, small = (theme_of(run(folder / "hmi.py", size)) for size in (PANEL_7IN, PANEL_4IN))
    assert (large.smallest_text, small.smallest_text) == (14, 11)
    assert (large.button_font, small.button_font) == (
        Font("Verdana", 15, bold=True),
        Font("Verdana", 11),
    )
    assert small.frame is large.frame and small.success == large.success


@pytest.mark.parametrize("name", [item.name for item in fields(Theme)])
def test_each_field_of_a_theme_is_a_key(name: str, folder: Path) -> None:
    value, text = {
        "Colors": (Colors(1, 2), "{ text = 1, back = 2 }"),
        "Font": (Font("Georgia", 40, italic=True), '{name="Georgia",size=40,italic=true}'),
        "FrameName": (replace(PLANT_LIGHT, frame="aqua").frame, "'aqua'"),
        "int": (9, "9"),
        "Mapping[str,": ({"cip": Colors(1, 2)}, "{ cip = { text = 1, back = 2 } }"),
    }[_theme_file._TYPES[name]]
    (folder / "pycmore.toml").write_text(f"{name} = {text}", encoding="utf-8")
    hmi = run(folder / "hmi.py")
    assert getattr(theme_of(hmi), name) == value != getattr(PLANT_LIGHT, name)


@pytest.mark.parametrize(
    "text",
    [
        "success = { text = 5, back = 6 }",
        "[success]\ntext = 5\nback = 6",
        "success.text = 5\nsuccess.back = 6",
        '"success" = { text = 5, back = 6 }',
    ],
)
def test_the_file_can_use_all_of_toml(text: str, folder: Path) -> None:
    (folder / "pycmore.toml").write_text(text, encoding="utf-8")
    assert theme_of(run(folder / "hmi.py")).success == Colors(5, 6)


@pytest.mark.parametrize("ends", ["\n", "\r\n"])
@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig"])
def test_a_file_of_windows(ends: str, encoding: str, folder: Path) -> None:
    text = "# Größe\nframe = 'aqua'\nsmallest_text = 17\n"
    (folder / "pycmore.toml").write_bytes(text.replace("\n", ends).encode(encoding))
    hmi = run(folder / "hmi.py")
    assert hmi.warnings == (
        "The button_font of the theme has 16 points, below the smallest_text of 17 (pycmore.toml:3). "
        "Set button_font to a larger font, or smallest_text to 16.",
    )


# Which file


def test_a_theme_in_python_replaces_the_file(folder: Path) -> None:
    (folder / "pycmore.toml").write_text("broken", encoding="utf-8")
    hmi = run(folder / "hmi.py", PANEL_7IN, CLASSIC)
    assert theme_of(hmi) == CLASSIC.with_fonts()
    assert hmi.theme_file is None


def test_without_a_file_the_theme_is_the_default(folder: Path) -> None:
    hmi = run(folder / "hmi.py")
    assert (theme_of(hmi), hmi.theme_file) == (PLANT_LIGHT.with_fonts(), None)


def test_the_nearest_file_counts(folder: Path) -> None:
    inner = folder / "line 3" / "hmi"
    inner.mkdir(parents=True)
    script = inner / "hmi.py"
    script.touch()
    pyproject = '[project]\nname = "x"\n'
    files = [
        (folder.parent / "pycmore.toml", "border = 1"),  # Above the repository.
        (folder / "pyproject.toml", f"{pyproject}[tool.pycmore]\nborder = 2"),
        (folder / "pycmore.toml", "border = 3"),
        (inner.parent / "pyproject.toml", f"{pyproject}[tool.pycmore]\nborder = 4"),
        (inner / "pyproject.toml", f"{pyproject}# Not for pycmore.\n[tool.other]\nborder = 5"),
    ]
    try:
        found = []
        for path, text in files:
            path.write_text(text, encoding="utf-8")
            hmi = run(script)
            found.append((hmi.theme_file, theme_of(hmi).border))
    finally:
        files[0][0].unlink()
    assert found == [
        (None, PLANT_LIGHT.border),
        (files[1][0], 2),
        (files[2][0], 3),
        (files[3][0], 4),
        (files[3][0], 4),
    ]


def test_the_search_ends_at_the_home_folder(tmp_path: Path, monkeypatch: Any) -> None:
    home = tmp_path / "home"
    (home / "work").mkdir(parents=True)
    script = home / "work" / "hmi.py"
    script.touch()
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(home))
    (tmp_path / "pycmore.toml").write_text("border = 1", encoding="utf-8")
    assert run(script).theme_file is None
    (home / "pycmore.toml").write_text("border = 2", encoding="utf-8")
    assert run(script).theme_file == home / "pycmore.toml"


def test_outside_a_repository_and_the_home_folder_only_the_folder_of_the_script_counts(
    tmp_path: Path, monkeypatch: Any
) -> None:
    monkeypatch.setattr(_theme_file, "_is_last", lambda folder: False)
    script = tmp_path / "line3" / "hmi.py"
    script.parent.mkdir()
    script.touch()
    (tmp_path / "pycmore.toml").write_text("border = 1", encoding="utf-8")
    assert run(script).theme_file is None
    (script.parent / "pycmore.toml").write_text("border = 2", encoding="utf-8")
    assert run(script).theme_file == script.parent / "pycmore.toml"


@pytest.mark.parametrize("name", ["<string>", "<stdin>", "gone/ipykernel_7/1234.py", "gone.py"])
def test_code_without_a_file_starts_in_the_current_folder(
    name: str, folder: Path, monkeypatch: Any
) -> None:
    (folder / "pycmore.toml").write_text("border = 3", encoding="utf-8")
    monkeypatch.chdir(folder)
    assert run(name).theme_file == Path.cwd() / "pycmore.toml"


def test_the_current_folder_does_not_count_for_a_script(folder: Path, monkeypatch: Any) -> None:
    (folder / "other").mkdir()
    (folder / "other" / "pycmore.toml").write_text("broken", encoding="utf-8")
    monkeypatch.chdir(folder / "other")
    assert run(folder / "hmi.py").theme_file is None


def test_a_script_in_a_zip_file_has_the_folder_of_that_file(folder: Path) -> None:
    (folder / "pycmore.toml").write_text("border = 3", encoding="utf-8")
    code = "import runpy; print(runpy.run_path('hmi.zip')['hmi'].theme_file)"
    script = "size, themes, style = __import__('pycmore.ea9.build').ea9.build.PANEL_7IN, (), None"
    with zipfile.ZipFile(folder / "hmi.zip", "w") as file:
        file.writestr("__main__.py", script + SCRIPT)
    done = subprocess.run(
        [sys.executable, "-c", code], cwd=folder, capture_output=True, text=True, check=False
    )
    assert (done.stdout.strip(), done.stderr) == (str(folder / "pycmore.toml"), "")


# Mistakes


def test_all_mistakes_of_the_file_come_at_once(folder: Path) -> None:
    text = """\
theme = "dark"
frame = "rised"
smalest_text = 6
success = { text = 0, back = 200 }
border = 8

[panel_4in]
smallest_text = "11"
theme = "classic"
"""
    assert mistakes(folder, text) == [
        "1: theme is 'dark'. Use one of 'plant_light', 'plant_light_plain_buttons', 'plant_dark', "
        "'classic', 'material_light', 'material_dark'.",
        "2: frame is not valid. The frame of a theme is 'rised'. Did you mean 'raised'?",
        "3: 'smalest_text' is not a key of this file. Did you mean smallest_text?",
        "4: success is not valid. A color number is 200. It must be 0 to 127.",
        "8: smallest_text is not valid. The smallest_text of a theme is '11'. Use a whole number of 1 "
        "to 500, or 0 for no warning.",
        "9: theme is for every panel. Write it above [panel_4in].",
    ]


# The roles of your own


def test_the_file_adds_roles_and_a_4_inch_panel_can_change_them(folder: Path) -> None:
    text = """\
theme = "plant_dark"

[roles]
cleaning = { text = 15, back = 60 }
rinsing = { text = 0, back = 61 }

[panel_4in.roles]
rinsing = { text = 0, back = 62 }
draining = { text = 0, back = 63 }
"""
    (folder / "pycmore.toml").write_text(text, encoding="utf-8")
    large, small = (theme_of(run(folder / "hmi.py", size)) for size in (PANEL_7IN, PANEL_4IN))
    cleaning = Colors(15, 60)
    assert large.roles == {"cleaning": cleaning, "rinsing": Colors(0, 61)}
    assert small.roles == {
        "cleaning": cleaning,
        "rinsing": Colors(0, 62),
        "draining": Colors(0, 63),
    }
    assert large == replace(PLANT_DARK, roles=large.roles).with_fonts()


def test_a_pyproject_toml_has_roles_too(folder: Path) -> None:
    text = "[tool.pycmore.roles.cleaning]\ntext = 15\nback = 60\n"
    (folder / "pyproject.toml").write_text(text, encoding="utf-8")
    assert theme_of(run(folder / "hmi.py")).roles == {"cleaning": Colors(15, 60)}


def test_each_mistake_in_a_role_has_its_line(folder: Path) -> None:
    text = """\
[roles]
cleaning = { text = 15, back = 60 }
"clean up" = { text = 15, back = 60 }
rinsing = { text = 15 }
draining = { text = 15, back = 200 }
success = { text = 15, back = 60 }
frame = "raised"
theme = "classic"

[panel_4in.roles]
border = 8
theme = "classic"
"""
    help = "is a key of the theme, and cannot be a role of your own. To change it, write it"
    assert mistakes(folder, text) == [
        "3: The role clean up is not valid. 'clean up' cannot be the name of a role. Use only the letters "
        "A to Z, digits and _.",
        "4: The role rinsing is not valid. Write it as { text = 0, back = 90 }.",
        "5: The role draining is not valid. A color number is 200. It must be 0 to 127.",
        f"6: success {help} above the first header, not below [roles].",
        f"7: frame {help} above the first header, not below [roles].",
        f"8: theme {help} above the first header, not below [roles].",
        f"11: border {help} directly below [panel_4in], not below [panel_4in.roles].",
        f"12: theme {help} above the first header, not below [panel_4in.roles].",
    ]
    (folder / "pycmore.toml").unlink()
    assert mistakes(folder, "[tool.pycmore.roles]\nborder = 8", "pyproject.toml") == [
        f"2: border {help} directly below [tool.pycmore], not below [tool.pycmore.roles]."
    ]


@pytest.mark.parametrize(
    "name",
    [
        "cleaning",
        "rinsing",
        "stopped",
        "changeover",
        "manual",
        "step",
        "progress",
        "panel_red",
    ],
)
@pytest.mark.parametrize(
    ("file", "header", "roles"),
    [
        ("pycmore.toml", "", "[roles]"),
        ("pycmore.toml", "[panel_4in]", "[panel_4in.roles]"),
        ("pyproject.toml", "[tool.pycmore]", "[tool.pycmore.roles]"),
        ("pyproject.toml", "[tool.pycmore.panel_4in]", "[tool.pycmore.panel_4in.roles]"),
    ],
)
def test_a_role_in_the_wrong_place_says_where_to_write_it(
    name: str, file: str, header: str, roles: str, folder: Path
) -> None:
    help = f"{name!r} is not a key of this file. Write a role of your own below the header {roles}."
    assert mistakes(folder, f"{header}\n{name} = {{ text = 15, back = 60 }}", file) == [
        f"2: {help}"
    ]
    assert mistakes(folder, f"{header}\n{name} = {{ back = 60 }}", file) == [f"2: {help}"]
    # The role as a header of its own.
    table = f"[{header[1:-1]}.{name}]" if header else f"[{name}]"
    assert mistakes(folder, f"\n{table}\ntext = 15\nback = 60", file) == [f"2: {help}"]


@pytest.mark.parametrize(
    ("name", "meant"),
    [
        ("sucess", "success"),
        ("Waring", "warning"),
        ("Success", "success"),
        ("run", "success"),
        ("fault", "danger"),
    ],
)
def test_a_typo_in_the_name_of_a_color_gets_a_hint_too(name: str, meant: str, folder: Path) -> None:
    assert mistakes(folder, f"{name} = {{ text = 15, back = 60 }}") == [
        f"1: {name!r} is not a key of this file. Did you mean {meant}? "
        "If not, write a role of your own below the header [roles]."
    ]


@pytest.mark.parametrize("value", ["60", "[15, 60]", "{}", "{ Text = 15, Back = 60 }"])
def test_a_role_with_a_wrong_value_gets_no_hint_of_another_role(value: str, folder: Path) -> None:
    (mistake,) = mistakes(folder, f"cleaning = {value}")
    assert "Did you mean" not in mistake and "roles" in mistake


def test_a_role_in_the_wrong_place_is_no_mistake_in_the_program_folders(folder: Path) -> None:
    text = "progress = { text = 15, back = 60 }"
    (folder / "pycmore.toml").write_text(text, encoding="utf-8")
    assert _theme_file.read_programs(str(folder / "hmi.py")).problems == ()


FONT = '{ name = "Verdana", size = 16, bold = true }'


@pytest.mark.parametrize(
    ("text", "words"),
    [
        ("frame = ['raised']", "Pass one of 'none', 'simple', 'raised', "),
        ("frame = '3d1'", "C-more's 3D1 is 'raised' here."),
        ("success = 90", "success is not valid. Write it as { text = 0, back = 90 }."),
        ("success = { text = 0 }", "success is not valid. Write it as { text = 0, back = 90 }."),
        ("success = { text = 0, back = 9.5 }", "A color number is 9.5. It must be 0 to 127."),
        ("border = true", "A color number is True. It must be 0 to 127."),
        ("button_font = 'Verdana'", f"button_font is not valid. Write it as {FONT}."),
        ("button_font = {name = 'Arial'}", f"button_font is not valid. Write it as {FONT}."),
        ("button_font = {name = 'Arial', sise = 9}", f"It cannot have 'sise'. Write it as {FONT}."),
        (
            "[success]\ntext = 0\nback = 90\nsmallest_text = 14",
            "success is not valid. It cannot have 'smallest_text'. Write it as { text = 0, back = 90 }.",
        ),
        ("button_font = {name = 'Calibri', size = 9}", "'Calibri' is not a font of C-more. For "),
        (
            "button_font = {name = 'Verdana Bold', size = 9}",
            f'Write Font("Verdana", 9, bold=True). In this file, write it as in {FONT}.',
        ),
        (
            "button_font = {name = 'Arial', size = 9, bold = 'yes'}",
            f"Pass bold and italic of a font as True or False. In this file, write it as in {FONT}.",
        ),
        (
            "smallest_label = 1.5",
            "The smallest_label of a theme is 1.5. Use a whole number of 1 to",
        ),
        ("theme = ['classic']", "theme is ['classic']. Use one of 'plant_light', "),
        ("xyz = 1", "'xyz' is not a key of this file. Use one of theme, panel_4in, page, title, "),
        ("run = 1", "'run' is not a key of this file. Did you mean success?"),
        ("Fault = 1", "'Fault' is not a key of this file. Did you mean danger?"),
        (
            "[panel_4in]\nneutral = 1",
            "'neutral' is not a key of this file. Did you mean secondary?",
        ),
        ("panel_4in = 1", "Write [panel_4in] and the keys below it."),
        ("roles = 1", "Write [roles] and the keys below it."),
        ("[panel_4in]\nroles = 1", "Write [panel_4in.roles] and the keys below it."),
        ("[role]\ncip = 1", "'role' is not a key of this file. Did you mean roles?"),
        ("[panel_7in]\nborder = 1", "[panel_7in] is not a table of this file. Only 4 inch panels"),
        ("[tool.pycmore]\nborder = 1", "have no header such as [tool.pycmore]. Remove it."),
        ("[pycmore]\nborder = 1", "have no header such as [tool.pycmore]. Remove it."),
        (
            "font = 1",
            "'font' is not a key of this file. Use one of title_font, value_font, button_font, "
            "label_font, note_font, alarm_button_font.",
        ),
        (
            "[panel_4in]\npanel_4in = 1",
            "'panel_4in' is not a key of this file. Use one of page, title, ",
        ),
    ],
)
def test_a_mistake_says_what_to_write(text: str, words: str, folder: Path) -> None:
    (problem,) = mistakes(folder, f"\n{text}\n")
    line = 3 if text.startswith("[panel_4in]") else 2
    assert problem.startswith(f"{line}: ")
    assert words in problem


@pytest.mark.parametrize(
    ("text", "words"),
    [
        ("border = 1\nframe = raised", "2: This is not valid TOML: Invalid value (at line 2, "),
        ("border = 1\nborder = 2", "2: This is not valid TOML: Cannot overwrite a value"),
        ("frame", "1: This is not valid TOML: Expected '=' after a key"),
        (
            "[panel_4in]\n[panel_4in]",
            "2: This is not valid TOML: Cannot declare ('panel_4in',) twice",
        ),
        ("success = { text = 0,\nback = 90 }", "1: This is not valid TOML: "),
        ("success = { text = 0, back = 90, }", "1: This is not valid TOML: "),
    ],
)
def test_a_file_that_is_not_toml(text: str, words: str, folder: Path) -> None:
    (problem,) = mistakes(folder, text)
    assert words in problem
    assert problem.endswith(f"). {_theme_file._FORM}")


def test_the_line_of_a_key_in_a_long_file(folder: Path) -> None:
    text = '''\
[tool.other]
frame = "x"
note = """
frame = "y"
[tool.pycmore]
"""

[tool.pycmore]
frame = [
  "frame",

  "aqua",
]
border = 999
'''
    problems = mistakes(folder, text, "pyproject.toml")
    assert [problem.partition(":")[0] for problem in problems] == ["9", "14"]


def test_a_pyproject_toml_counts_only_if_it_is_for_pycmore(folder: Path) -> None:
    assert mistakes(folder, "broken", "pyproject.toml") == []
    assert mistakes(folder, 'tool = 5\nname = "pycmore"', "pyproject.toml") == []
    assert mistakes(folder, 'pycmore = 5\n[tool.uv]\nx = "pycmore"', "pyproject.toml") == []
    # A file without the word can have every fault.
    (folder / "pyproject.toml").write_bytes("[project]\nname = 'é'".encode("latin-1"))
    assert run(folder / "hmi.py").theme_file is None
    assert mistakes(folder, "x = 1\n[pycmore]\nborder = 1", "pyproject.toml") == [
        "2: Write [tool.pycmore]."
    ]
    assert mistakes(folder, "[tool]\npycmore = 5", "pyproject.toml") == [
        "2: Write [tool.pycmore] and the keys below it."
    ]


def test_the_table_for_4_inch_panels_in_a_pyproject_toml(folder: Path) -> None:
    text = "[tool.pycmore]\nborder = 1\n[tool.pycmore.panel_4in]\n"
    assert mistakes(folder, f"{text}theme = 'classic'", "pyproject.toml") == [
        "4: theme is for every panel. Write it above [tool.pycmore.panel_4in]."
    ]
    (folder / "pyproject.toml").write_text(f"{text}border = 2", encoding="utf-8")
    found = [theme_of(run(folder / "hmi.py", size)).border for size in (PANEL_7IN, PANEL_4IN)]
    assert found == [1, 2]


def test_a_file_that_pycmore_cannot_read(folder: Path, monkeypatch: Any) -> None:
    path = folder / "pycmore.toml"
    path.write_bytes("frame = 'raised'".encode("utf-16"))
    problems, _ = report(lambda: run(folder / "hmi.py"))
    assert problems == (f"{path}: This file is not in UTF-8. Save it with that encoding.",)

    def refuse(path: Path) -> bytes:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(Path, "read_bytes", refuse)
    problems, _ = report(lambda: run(folder / "hmi.py"))
    words = "pycmore cannot read this file: Permission denied. Check its permissions."
    assert problems == (f"{path}: {words}",)


def test_the_mistakes_of_the_call_and_of_the_file_come_together(folder: Path) -> None:
    text = "frame = 'x'\nlabel_font = { name = 'KOYO6x8LO', size = 6 }"
    (folder / "pycmore.toml").write_text(text, encoding="utf-8")
    values: dict[str, Any] = {}
    code = "from pycmore.ea9.build import *\nPanel(PANEL_7IN, gap=-1, tags=5)"
    problems, _ = report(lambda: exec(compile(code, str(folder / "hmi.py"), "exec"), values))
    gap, tags, frame, font = problems
    assert "has gap=-1" in gap and "tags is not valid" in tags
    assert "pycmore.toml:1: frame is not valid." in frame
    assert ": label_font of the theme (pycmore.toml:2) is not valid. 'KOYO6x8LO' is not" in font


# Warnings


def test_a_warning_names_the_line_of_a_value(folder: Path) -> None:
    text = (
        "smallest_text = 12\nframe = 'aqua'\n[panel_4in]\n"
        "button_font = { name = 'Arial', size = 11 }\nsmallest_text = 13\n"
    )
    (folder / "pycmore.toml").write_text(text, encoding="utf-8")
    hmi = run(folder / "hmi.py", PANEL_EA3_4IN, style=Style(font=Font("Arial", 9)))
    frame, font, call = hmi.warnings
    assert frame.startswith("The frame of the theme is 'aqua' (pycmore.toml:2). A C-more Micro ")
    assert font == (
        "The button_font of the theme has 11 points (pycmore.toml:4), below the smallest_text of 13 "
        "(pycmore.toml:5). Set button_font to a larger font, or smallest_text to 11."
    )
    assert call.endswith(
        " has a font of 9 points, below the smallest_text of 13 (pycmore.toml:5). Use a larger font, or "
        "set smallest_text to 9 in the theme."
    )


# The rest of pycmore


def test_the_command_never_reads_the_file(folder: Path) -> None:
    (folder / "pycmore.toml").write_text("broken", encoding="utf-8")
    code = (
        "import pkgutil, sys, pycmore.live, pycmore.cli, pycmore.ea9.cmpv, pycmore.ea9._source\n"
        "for module in pkgutil.iter_modules(pycmore.live.__path__, 'pycmore.live.'):\n"
        "    __import__(module.name)\n"
        "print('pycmore.ea9.project' in sys.modules, 'pycmore.ea9.build' in sys.modules)"
    )
    done = subprocess.run(
        [sys.executable, "-c", code], cwd=folder, capture_output=True, text=True, check=False
    )
    # Only `Panel` reads the file, and it is in `pycmore.ea9.build`.
    assert (done.stdout.strip(), done.stderr) == ("True False", "")


def test_the_tests_find_no_file_of_the_computer(
    tmp_path: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    script = tmp_path / "hmi.py"
    script.touch()
    *_, repository = _theme_file._folders(__file__)
    *_, temporary = _theme_file._folders(str(script))
    assert repository == Path(__file__).resolve().parents[1]
    assert temporary == tmp_path_factory.getbasetemp().resolve()
