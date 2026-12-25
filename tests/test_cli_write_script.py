"""Test `pycmore write-script`. It needs no C-more.

The tests write an `.mgp` file or an `.eap9` file with tags, and that works only on Windows.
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
from pycmore.ea9 import _script, read
from pycmore.screens import (
    PANEL_7IN,
    PANEL_EA3_4IN,
    Font,
    Style,
    button,
    numeric_display,
    panel,
    read_ea9,
    read_micro,
    screen,
    write_ea9,
    write_micro,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "devtools"))

from tests.ea9_fields import with_new_section  # noqa: E402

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


def _write_ea9_project() -> None:
    with panel(PANEL_7IN, tags=[Tag("PUMP", TagDataType.DISCRETE)]) as hmi, screen(4, "Pump room"):
        button("Pump", tag="PUMP")
    write_ea9("line4.eap9", hmi)


def test_an_ea9_project() -> None:
    _write_ea9_project()
    code, out = run("line4.eap9", "line4.py")
    assert (code, out.splitlines()[0]) == (EXIT_OK, "Wrote line4.py with 1 screen of line4.eap9.")
    runpy.run_path("line4.py")
    new, old = read_ea9("line4 new.eap9"), read_ea9("line4.eap9")
    assert [(s.number, s.title) for s in new.screens] == [(4, "Pump room")]
    assert (new.tags, new.panel) == (old.tags, old.panel)


def test_the_contents_and_not_the_ending_choose_the_reader() -> None:
    _write_ea9_project()
    Path("line4.eap9").rename("odd.mgp")
    assert run("odd.mgp", "odd.py")[0] == EXIT_OK
    assert "read_ea9(" in Path("odd.py").read_text("utf-8")


def test_an_ea9_project_that_write_ea9_refuses(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*args: object, **options: object) -> None:
        raise ValueError("It is not a CLICK.")

    _write_ea9_project()
    monkeypatch.setattr(_script, "write_ea9", refuse)
    err = io.StringIO()
    assert main(["write-script", "line4.eap9", "line4.py"], Env(out=io.StringIO(), err=err)) == 0
    assert err.getvalue() == (
        "write_ea9 refuses this project, so line4.py cannot write a new .eap9 file yet. "
        "It is not a CLICK. The top of the script says what you can do.\n"
    )


def test_a_cmpv_file() -> None:
    Path("line3.cmpv").write_bytes(b"EA-PRJ")
    code, out = run("line3.cmpv", "a.py")
    assert code == EXIT_REFUSED
    assert out.startswith("pycmore cannot read line3.cmpv: C-more 9.03 encrypts the screens")
    assert not Path("a.py").exists()


def test_exact() -> None:
    assert run("line3.mgp", "plain.py")[0] == run("line3.mgp", "old.py", "--exact")[0] == 0
    assert "Colors(" not in Path("plain.py").read_text("utf-8")
    assert "at=(" not in Path("plain.py").read_text("utf-8")
    old = Path("old.py").read_text("utf-8")
    assert "back=51" in old and "at=(" in old


def test_exact_with_the_names_of_screens() -> None:
    with panel(PANEL_EA3_4IN, tags=[Tag("PUMP", TagDataType.DISCRETE)]) as hmi:
        for number, title in enumerate(("Main", "Pump room", "Tank", "4"), 1):
            with screen(number, title, title_bar=False):
                button("Pump", tag="PUMP", settings={"off.back_color": 51})
    write_micro("four.mgp", hmi, click="serial")
    assert run("four.mgp", "some.py", "--exact", "Pump room", "4", "--json")[0] == EXIT_OK
    script = Path("some.py").read_text("utf-8")
    assert (script.count("theme=old_theme"), script.count("at=(")) == (2, 2)
    runpy.run_path("some.py")
    code, out = run("four.mgp", "none.py", "--exact", "Tnak")
    assert code == EXIT_REFUSED
    assert out.startswith(
        'The old project has no screen "Tnak". Did you mean "Tank"? Its screens are: 1'
    )


@pytest.mark.parametrize(
    "arguments",
    [
        ("--exact", "line3.mgp", "a.py"),
        ("--exact", "Main", "line3.mgp", "a.py"),
        ("line3.mgp", "--exact", "a.py"),
    ],
)
def test_exact_before_the_files(
    arguments: tuple[str, ...], capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(*arguments)[0] == EXIT_USAGE
    said = "Put --exact after the two files, such as: pycmore write-script old.mgp new.py --exact Main 5"
    assert said in capsys.readouterr().err
    assert not Path("a.py").exists()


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


@pytest.mark.parametrize("exact", [(), ("--exact",), ("--exact", "4")], ids=" ".join)
def test_a_script_for_a_font_that_pycmore_cannot_write_runs(exact: tuple[str, ...]) -> None:
    with panel(PANEL_7IN, tags=[Tag("N", TagDataType.SIGNED_INT_16)]) as hmi:
        with screen(4, "Pump room"):
            numeric_display("Level", tag="N", style=Style(font=Font("Verdana", 11)))
        with screen(5, "Other"):
            numeric_display("Level", tag="N")
    write_ea9("verdana.eap9", hmi)
    old, new = (name.encode("utf-16-le") for name in ("Verdana", "Classic"))
    with_new_section(Path("verdana.eap9"), Path("line4.eap9"), old, new)
    assert run("line4.eap9", "line4.py", *exact)[0] == EXIT_OK
    assert "\n- Classic\n" in Path("line4.py").read_text("utf-8")
    runpy.run_path("line4.py")
    assert [s.number for s in read_ea9("line4 new.eap9").screens] == [4, 5]


def test_a_project_without_screens(monkeypatch: pytest.MonkeyPatch) -> None:
    empty = replace(read_micro("line3.mgp"), screens=())
    monkeypatch.setattr(read, "read_micro", lambda path: empty)
    code, out = run("line3.mgp", "line3.py")
    assert code == EXIT_REFUSED
    assert out == "The project has no screens, so there is no script to write.\n"
    assert not Path("line3.py").exists()


def test_any_text_can_be_written(monkeypatch: pytest.MonkeyPatch) -> None:
    """A file can have half of a character, which UTF-8 cannot hold."""
    project = read_micro("line3.mgp")
    page = replace(project.screens[0], title="a\ud800b", note="c\udfff\u2028d")
    monkeypatch.setattr(read, "read_micro", lambda path: replace(project, screens=(page,)))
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
