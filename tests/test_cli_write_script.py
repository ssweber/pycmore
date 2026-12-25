"""Test `pycmore write-script`. It needs no C-more.

The tests write an `.mgp` file with tags, and that works only on Windows.
"""

from __future__ import annotations

import io
import json
import runpy
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from pycmore import Tag, TagDataType
from pycmore.cli import EXIT_OK, EXIT_REFUSED, EXIT_USAGE, Env, main
from pycmore.ea9 import _script, micro
from pycmore.screens import PANEL_EA3_4IN, button, panel, read_micro, screen, write_micro

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="write_micro needs Jet for tags")


@pytest.fixture(autouse=True)
def _folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    with panel(PANEL_EA3_4IN, tags=[Tag("PUMP", TagDataType.DISCRETE)]) as hmi:
        with screen(1, "Main", title_bar=False):
            button("Pump", tag="PUMP", settings={"off.back_color": 51})
    write_micro("line3.mgp", hmi, click="serial")


def run(*args: object) -> tuple[int, str]:
    out = io.StringIO()
    return main(["write-script", *map(str, args)], Env(out=out)), out.getvalue()


def test_the_script_makes_the_screens() -> None:
    assert run("line3.mgp", "line3.py") == (
        EXIT_OK,
        "Wrote line3.py with 1 screen of line3.mgp.\n"
        "Read the comment at the top of the script. It says what is different.\n"
        "Wrote AGENTS.pycmore.md for AI agents.\n",
    )
    runpy.run_path("line3.py")
    assert [s.title for s in read_micro("line3 new.mgp").screens] == ["Main"]


def test_exact() -> None:
    assert run("line3.mgp", "plain.py")[0] == run("line3.mgp", "old.py", "--exact")[0] == 0
    assert "Colors(" not in Path("plain.py").read_text("utf-8")
    assert "at=(" not in Path("plain.py").read_text("utf-8")
    old = Path("old.py").read_text("utf-8")
    assert "back=51" in old and "at=(" in old


def test_a_script_is_replaced_only_with_force() -> None:
    Path("line3.py").write_text("mine", "utf-8")
    code, out = run("line3.mgp", "line3.py")
    assert (code, Path("line3.py").read_text("utf-8")) == (EXIT_REFUSED, "mine")
    assert out.startswith("line3.py exists already, and it can have your changes.")
    assert run("line3.mgp", "line3.py", "--force")[0] == EXIT_OK
    assert Path("line3.py").read_text("utf-8") != "mine"


def test_json_counts_the_objects_that_are_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_script, "CALLS", {})
    code, out = run("line3.mgp", "line3.py", "--json")
    result = json.loads(out)
    assert (code, result["screens"], result["missing"]) == (EXIT_OK, 1, 1)
    assert result["problems"] == []
    code, out = run("line3.mgp", "line3.py", "--force")
    assert '1 object of the project is missing. Search the script for "Missing:".' in out


@pytest.mark.parametrize("reasons", [1, 3])
def test_a_project_that_write_micro_refuses(monkeypatch: pytest.MonkeyPatch, reasons: int) -> None:
    def refuse(*args: object, **options: object) -> None:
        raise ValueError("\n".join(["It is not a CLICK."] * reasons))

    monkeypatch.setattr(_script, "write_micro", refuse)
    out, err = io.StringIO(), io.StringIO()
    arguments = ["write-script", "line3.mgp", "line3.py"]
    assert main(arguments, Env(out=out, err=err)) == EXIT_OK
    more = " There are 2 more reasons." if reasons == 3 else ""
    assert err.getvalue() == (
        "write_micro refuses this project, so line3.py cannot write a new .mgp file yet. "
        f"It is not a CLICK.{more} The top of the script says what you can do.\n"
    )
    assert out.getvalue().startswith("Wrote line3.py with 1 screen of line3.mgp.\n")
    assert "It is not a CLICK." in Path("line3.py").read_text("utf-8").partition("import")[0]

    out, err = io.StringIO(), io.StringIO()
    assert main([*arguments, "--force", "--json"], Env(out=out, err=err)) == EXIT_OK
    assert json.loads(out.getvalue())["problems"] == ["It is not a CLICK."] * reasons
    assert err.getvalue() == ""


def test_a_project_without_screens(monkeypatch: pytest.MonkeyPatch) -> None:
    empty = replace(read_micro("line3.mgp"), screens=())
    monkeypatch.setattr(micro, "read_micro", lambda path: empty)
    code, out = run("line3.mgp", "line3.py")
    assert code == EXIT_REFUSED
    assert out == "The project has no screens, so there is no script to write.\n"
    assert not Path("line3.py").exists()


def test_any_text_can_be_written(monkeypatch: pytest.MonkeyPatch) -> None:
    """A file can have half of a character, which UTF-8 cannot hold."""
    project = read_micro("line3.mgp")
    page = replace(project.screens[0], title="a\ud800b", note="c\udfff\u2028d")
    monkeypatch.setattr(micro, "read_micro", lambda path: replace(project, screens=(page,)))
    assert run("line3.mgp", "line3.py")[0] == EXIT_OK
    script = Path("line3.py").read_text("utf-8")
    compile(script, "line3.py", "exec")
    assert r"\ud800" in script and r"\udfff\u2028" in script


def test_files_that_do_not_work() -> None:
    Path("other.mgp").write_bytes(b"other")
    for args, says in (
        (("missing.mgp", "a.py"), "pycmore could not read missing.mgp: "),
        (("other.mgp", "a.py"), "pycmore cannot read other.mgp"),
        (("line3.mgp", "a.txt"), "a.txt does not end in .py."),
        (("line3.mgp", "no/a.py"), f"pycmore could not write {Path('no/a.py')}: "),
    ):
        code, out = run(*args)
        assert (code, out[: len(says)]) == (EXIT_REFUSED, says)
    assert not Path("a.py").exists()
    assert run("line3.mgp")[0] == EXIT_USAGE


def test_the_project_stays_as_it_is() -> None:
    before = Path("line3.mgp").read_bytes()
    run("line3.mgp", "line3.py")
    assert Path("line3.mgp").read_bytes() == before
