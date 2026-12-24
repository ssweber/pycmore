"""Test `pycmore check-languages`. It needs no C-more.

The tests write an `.eap9` file with a tag, and that works only on Windows.
"""

from __future__ import annotations

import io
import json
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore import LanguageKey, LanguageRow, read_language_xls, write_language_xls
from pycmore.cli import EXIT_OK, EXIT_REFUSED, Env, main
from pycmore.screens import PANEL_7IN, button, check_languages, panel, row, screen, text, write_ea9
from pycmore.tags import Tag, TagDataType
from tests.test_ea9_translations import EXPORT, rows_of, translated

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="write_ea9 needs Jet for tags")

MESSAGES = EXPORT.parents[1] / "fixture_messages.XLS"


def build() -> Any:
    with panel(PANEL_7IN, tags=[Tag("Run", TagDataType.DISCRETE)]) as hmi:
        with screen(1, "Pumps"):
            with row():
                button("Start", tag="Run", name="PB_Start", width=120, height=60)
                button("Stop", tag="Run", name="PB_Stop", width=120, height=60)
                button("Reset", tag="Run", name="PB_Reset", width=120, height=60)
            text("OK", name="ST_Ok")
            text("Ready", name="ST_Ready")
    return hmi


def run(*args: object) -> tuple[int, str]:
    out = io.StringIO()
    return main([str(arg) for arg in args], Env(out=out)), out.getvalue()


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    write_ea9("station.eap9", build())
    return tmp_path


def german() -> dict[LanguageKey, LanguageRow]:
    """Return a file with a German translation that has no problem."""
    rows = rows_of(build())
    for name, first, second in (
        ("PB_Start", "Start", "Los"),
        ("PB_Stop", "Stop", "Halt"),
        ("PB_Reset", "Reset", "Neu"),
    ):
        for prop in ("OnText", "OffText"):
            translated(rows, LanguageKey("Pumps", name, prop), first, second)
    translated(rows, LanguageKey("Pumps", "ST_Title", "Text"), "Pumps", "Pumpen")
    translated(rows, LanguageKey("Pumps", "ST_Ready", "Text"), "Ready", "Bereit")
    return rows


def with_every_problem() -> dict[LanguageKey, LanguageRow]:
    rows = german()
    for prop in ("OnText", "OffText"):
        translated(
            rows, LanguageKey("Pumps", "PB_Start", prop), "Start", "Beschleunigungen", "始動"
        )
        translated(rows, LanguageKey("Pumps", "PB_Stop", prop), "Halt", "Halt")
        old = rows.pop(LanguageKey("Pumps", "PB_Reset", prop))
        key = LanguageKey("Pumps", "PB_Clear", prop)
        rows[key] = replace(old, key=key)
    translated(rows, LanguageKey("Pumps", "ST_Ready", "Text"), "Ready", "")
    translated(rows, LanguageKey("<Message>", "1", "Text"), "Full", "Voll")
    translated(rows, LanguageKey("By hand", "PB_1", "OnText"), "Go")
    return rows


def test_a_file_without_a_problem(folder: Path) -> None:
    write_language_xls("texts.xls", german())
    assert run("check-languages", "station.eap9", "texts.xls") == (
        EXIT_OK,
        "Checked 9 texts of station.eap9. All translations fit (language 2).\n"
        "Language 2: 1 text is the same as in language 1: 'OK'. Check whether the translation is missing.\n"
        "Export Language Edit in C-more just before you import the file. C-more can stop the import "
        "without that.\n",
    )


def test_a_file_that_nobody_has_translated(folder: Path) -> None:
    write_language_xls("texts.xls", rows_of(build()))
    assert run("check-languages", "station.eap9", "texts.xls") == (
        EXIT_OK,
        "Checked 9 texts of station.eap9. texts.xls has no translation yet.\n",
    )


def test_a_file_with_every_kind_of_problem(folder: Path) -> None:
    write_language_xls("texts.xls", with_every_problem())
    before = {path.name: path.read_bytes() for path in folder.iterdir()}
    code, out = run("check-languages", "station.eap9", "texts.xls")
    assert code == EXIT_REFUSED
    first, *details = out.splitlines()
    assert first == (
        "texts.xls has 5 problems. Correct them before you import the file into C-more."
    )
    problems = [str(problem) for problem in check_languages(build(), "texts.xls")]
    assert details[:-1] == [f"  {problem}" for problem in problems]
    assert details[-1] == "  Not checked: 1 row of messages and alarms."
    assert {path.name: path.read_bytes() for path in folder.iterdir()} == before

    code, out = run("check-languages", "station.eap9", "texts.xls", "--json")
    result = json.loads(out)
    assert (code, result["exit_code"], result["ok"]) == (EXIT_REFUSED, EXIT_REFUSED, False)
    assert result["error"]["code"] == "problems"
    assert [problem["message"] for problem in result["problems"]] == problems
    assert [(p["kind"], p["screen"], p["object"], p["language"]) for p in result["problems"]] == [
        ("fit", 1, "PB_Start", 2),
        ("font", 1, "PB_Start", 3),
        ("object", 1, "PB_Clear", None),
        ("changed", 1, "PB_Stop", 1),
        ("empty", 1, "ST_Ready", 2),
        ("row", None, None, None),
        ("screen", None, None, None),
        ("same", None, None, 2),
        ("same", None, None, 3),
    ]
    assert result["languages"] == [2, 3]
    assert result["not_checked"] == {"messages": 1, "screens": {"By hand": 1}}


def test_a_file_with_only_the_changed_rows(folder: Path) -> None:
    rows = {key: row for key, row in german().items() if key.name == "PB_Start"}
    write_language_xls("texts.xls", rows)
    assert run("check-languages", "station.eap9", "texts.xls") == (
        EXIT_OK,
        "Checked 2 texts of station.eap9. All translations fit (language 2).\n"
        "The file has no row for 5 texts of your screens: 'Pumps', 'Stop', 'Reset' and 2 more. An import does "
        "not change them. To translate them too, export Language Edit from C-more again.\n"
        "Export Language Edit in C-more just before you import the file. C-more can stop the import "
        "without that.\n",
    )


def test_one_problem(folder: Path) -> None:
    rows = german()
    translated(rows, LanguageKey("Pumps", "ST_Ready", "Text"), "Ready", "")
    write_language_xls("texts.xls", rows)
    code, out = run("check-languages", "station.eap9", "texts.xls")
    assert code == EXIT_REFUSED
    assert out.startswith("texts.xls has 1 problem. Correct it before you import the file into")


def test_a_file_that_another_program_has_open(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def locked(path: Path) -> None:
        raise PermissionError(13, "Permission denied", str(path))

    write_language_xls("texts.xls", german())
    monkeypatch.setattr("pycmore.ea9.translations.read_language_xls", locked)
    assert run("check-languages", "station.eap9", "texts.xls") == (
        EXIT_REFUSED,
        "pycmore could not read texts.xls: Permission denied. If it is open in Excel, close it there.\n",
    )


def test_the_example_of_the_guide(folder: Path) -> None:
    rows = german()
    for prop in ("OnText", "OffText"):
        translated(rows, LanguageKey("Pumps", "PB_Start", prop), "Start", "Beschleunigungen")
    translated(rows, LanguageKey("Pumps", "ST_Ready", "Text"), "Ready", "")
    write_language_xls("texts.xls", rows)
    code, out = run("check-languages", "station.eap9", "texts.xls")
    assert code == EXIT_REFUSED
    guide = Path(__file__).parents[1] / "docs" / "guides" / "command.md"
    assert f"```text\n{out}```\n" in guide.read_text(encoding="utf-8")


def test_c_more_micro(folder: Path) -> None:
    code, out = run("check-languages", "station.mgp", "texts.xls")
    assert code == EXIT_REFUSED
    assert out.startswith("C-more Micro has no Language Edit")


def test_files_that_pycmore_cannot_read(folder: Path) -> None:
    write_language_xls("texts.xls", german())
    Path("other.xls").write_bytes(b"other")
    for args, says in (
        (("missing.eap9", "texts.xls"), "pycmore could not read missing.eap9: "),
        (("texts.xls", "texts.xls"), "texts.xls is not an .eap9 file that pycmore wrote: "),
        (("station.eap9", "missing.xls"), "pycmore could not read missing.xls: "),
        (("station.eap9", "other.xls"), "other.xls is not an .xls file, or it is damaged. "),
        (("station.eap9", MESSAGES), "fixture_messages.XLS is not a Language Edit file. "),
    ):
        code, out = run("check-languages", *args)
        assert (code, out[: len(says)]) == (EXIT_REFUSED, says)


def test_the_export_of_another_project(folder: Path) -> None:
    code, out = run("check-languages", "station.eap9", EXPORT)
    assert code == EXIT_REFUSED
    count = len(read_language_xls(EXPORT))
    assert out.startswith("arrays_language.XLS has no text of the screens in station.eap9. ")
    assert f"Not checked: {count} rows of screens that your code does not have: " in out
