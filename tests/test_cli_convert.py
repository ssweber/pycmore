"""Tests of `pycmore convert-screens` against a fake of C-more's windows.

tests/test_ea9_cmpv.py tests `convert_ea9` itself. tests/test_ea9_cmpv_live.py runs the command
with C-more.
"""

from __future__ import annotations

import dataclasses
import functools
import io
import json
import sys
from pathlib import Path
from typing import Any

import pytest

from pycmore import cli
from pycmore.cli import EXIT_CMORE, EXIT_OK, EXIT_REFUSED, EXIT_USAGE, Env, main
from pycmore.ea9 import cmpv, project
from pycmore.ea9.cmpv import ConversionError
from pycmore.live import _hidden, _programs
from pycmore.live._editors import EDITORS
from tests.test_ea9_cmpv import (
    GOOD,
    OLD,
    SCREENS,
    Bench,
    FakeConverter,
    add_dialog,
    archive,
    make_bench,
)
from tests.test_hidden import CtrlC

PYTHON_NAMES = ("overwrite", "as exe", "convert_ea9", "write_ea9", "timeout=")


@pytest.fixture
def bench(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Bench:
    return make_bench(tmp_path, monkeypatch)


def run(
    bench: Bench, *argv: str | Path, fake: FakeConverter | None = None, **env: Any
) -> tuple[int, str]:
    """Run `pycmore convert-screens` with *argv*. Return its exit code and its output."""
    out = io.StringIO()
    env.setdefault("convert", functools.partial(bench.run, fake=fake))
    code = main(["convert-screens", *map(str, argv)], Env(out=out, **env))
    return code, out.getvalue()


def refused(
    bench: Bench, *argv: str | Path, fake: FakeConverter | None = None, **env: Any
) -> tuple[int, dict[str, Any]]:
    """Run the command with --json and check that it changed nothing. Return the exit code and
    the JSON object."""
    code, out = run(bench, *argv, "--json", fake=fake, **env)
    result = json.loads(out)
    assert code != EXIT_OK
    assert (result["ok"], result["command"]) == (False, "convert-screens")
    assert result["exit_code"] == code
    assert "picture" in result
    text = " ".join([result["error"]["message"], *result["error"]["details"]])
    assert not [name for name in PYTHON_NAMES if name in text], text
    bench.check_untouched()
    return code, result


# ---------------------------------------------------------------- a conversion


def test_it_writes_the_result_next_to_the_source(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(bench.source.parent)
    code, out = run(bench, "station.eap9")
    assert code == EXIT_OK, out
    lines = out.splitlines()
    assert lines[:3] == [
        "Converted station.eap9 with C-more 9.3.0.111.",
        "screens: 1, 7, 30",
        "Wrote station.cmpv.",
    ]
    assert "File > Import > Project Data" in out
    assert "Import station.cmpv with Tag Name Database ticked." in out
    assert "another free number" in out
    assert "adds a second tag" in out
    assert Path("station.cmpv").read_bytes() == GOOD
    assert sorted(p.name for p in Path().iterdir()) == ["station.cmpv", "station.eap9"]
    assert bench.target.read_bytes() == OLD
    bench.check_ended()


def test_json_has_the_path_the_screens_and_the_version(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(bench.target.parent)
    code, out = run(bench, bench.source, "new.cmpv", "--json")
    result = json.loads(out)
    assert result.pop("seconds") >= 0
    assert result == {
        "ok": True,
        "command": "convert-screens",
        "path": str(Path("new.cmpv").resolve()),
        "screens": list(SCREENS),
        "version": "9.3.0.111",
        "exit_code": code,
    }
    assert Path("new.cmpv").read_bytes() == GOOD


def test_force_replaces_the_file(bench: Bench) -> None:
    code, _ = run(bench, bench.source, bench.target, "--force")
    assert (code, bench.target.read_bytes()) == (EXIT_OK, GOOD)


def test_the_options_reach_convert_ea9(bench: Bench) -> None:
    calls: list[dict[str, Any]] = []

    def convert(source: Path, target: Path, **options: Any) -> cmpv.Conversion:
        options.pop("before_write")
        calls.append(options)
        return cmpv.Conversion(target, (1,), "9.3.0.111", 1.0)

    run(bench, bench.source, bench.target, convert=convert)
    run(bench, bench.source, "--force", "--exe", "x.exe", "--timeout", "7.5", convert=convert)
    assert calls == [
        {"overwrite": False, "exe": None, "timeout": 120.0},
        {"overwrite": True, "exe": "x.exe", "timeout": 7.5},
    ]


# ---------------------------------------------------------------- refusals before the start


def test_an_existing_file_needs_force(bench: Bench) -> None:
    code, result = refused(bench, bench.source, bench.target)
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "target_exists")
    assert "Use --force to replace it" in result["error"]["message"]
    assert bench.started == []


def test_without_json_a_refusal_is_one_line_of_text(bench: Bench) -> None:
    code, out = run(bench, bench.source, bench.target)
    assert code == EXIT_REFUSED
    assert out == f"{bench.target} exists. Use --force to replace it, or name another file.\n"


@pytest.mark.parametrize("name", ["station.cmpv", "station", "station.eap9.bak", "", "."])
def test_a_source_must_end_in_eap9(bench: Bench, name: str) -> None:
    """A user who names the .cmpv file by mistake must not lose it."""
    source = bench.target.with_name(name) if name == "station.cmpv" else name
    code, result = refused(bench, source, "--force")
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "source")
    assert "is not the name of an .eap9 file" in result["error"]["message"]
    assert bench.started == []


def test_the_suffix_of_the_source_can_be_upper_case(bench: Bench) -> None:
    source = bench.source.rename(bench.source.with_name("STATION.EAP9"))
    assert run(bench, source)[0] == EXIT_OK
    assert source.with_name("STATION.cmpv").read_bytes() == GOOD


def test_the_source_cannot_be_the_target(bench: Bench) -> None:
    before = bench.source.read_bytes()
    code, result = refused(bench, bench.source, bench.source, "--force")
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "target")
    assert bench.source.read_bytes() == before


@pytest.mark.parametrize("force", [[], ["--force"]])
def test_out_cannot_be_a_folder(bench: Bench, force: list[str]) -> None:
    code, result = refused(bench, bench.source, bench.target.parent, *force)
    assert (code, result["error"]["code"]) == (EXIT_REFUSED, "target")
    assert "is a folder" in result["error"]["message"]


@pytest.mark.parametrize(
    ("break_it", "exit_code", "error"),
    [
        (lambda b: b.source.unlink(), EXIT_REFUSED, "source"),
        (lambda b: b.source.write_bytes(b"PK"), EXIT_REFUSED, "source"),
        (lambda b: b.exe.unlink(), EXIT_CMORE, "no_cmore"),
        (lambda b: b.user.show(" - [station.cmpv - #1 A]"), EXIT_CMORE, "target_open"),
    ],
)
def test_what_is_wrong_before_the_start(
    bench: Bench, break_it: Any, exit_code: int, error: str
) -> None:
    break_it(bench)
    code, result = refused(bench, bench.source, bench.target, "--force")
    assert (code, result["error"]["code"]) == (exit_code, error)
    assert bench.started == []
    if error == "no_cmore":
        assert "name its EA-PGM.exe with --exe" in result["error"]["message"]


@pytest.mark.parametrize(
    ("text", "exit_code", "error", "words"),
    [
        ("[programs]\ncm6 = 'x'\n", EXIT_REFUSED, "settings", "pycmore.toml:2: 'cm6' is not a key"),
        ("[program]\ncm5 = 'x'\n", EXIT_REFUSED, "settings", "Did you mean programs?"),
        ("[programs]\ncm5 = 'x'\n", EXIT_REFUSED, "settings", "cm5 in [programs] ("),
        ("", EXIT_CMORE, "no_cmore", "name its EA-PGM.exe with --exe"),
    ],
)
def test_without_exe_a_mistake_in_the_settings_is_not_a_missing_c_more(
    bench: Bench,
    monkeypatch: pytest.MonkeyPatch,
    text: str,
    exit_code: int,
    error: str,
    words: str,
) -> None:
    folder = bench.source.parent
    (folder / ".git").mkdir()
    (folder / "pycmore.toml").write_text(text, encoding="utf-8")
    monkeypatch.chdir(folder)
    monkeypatch.setattr(_programs, "installed_programs", list)
    nowhere = dataclasses.replace(EDITORS["cm5"], exe=folder / "nowhere" / "EA-PGM.exe")
    monkeypatch.setitem(EDITORS, "cm5", nowhere)

    def convert(source: Path, target: Path, **options: Any) -> cmpv.Conversion:
        return cmpv._convert(
            source.resolve(),
            target.resolve(),
            overwrite=options["overwrite"],
            exe=None,
            settings=cmpv.Settings(),
            desktop_factory=FakeConverter,
            system=bench.user,
        )

    code, result = refused(bench, bench.source, bench.target, "--force", convert=convert)
    assert (code, result["error"]["code"]) == (exit_code, error)
    assert words in result["error"]["message"]
    if error == "settings":
        assert "Install C-more" not in result["error"]["message"]


def test_another_system_is_refused(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(sys, "platform", "linux")
        code, out = run(bench, bench.source, bench.target, "--force", "--json", convert=None)
    error = json.loads(out)["error"]
    assert (code, error["code"]) == (EXIT_CMORE, "platform")
    assert "only on Windows" in error["message"]
    bench.check_untouched()


@pytest.mark.parametrize("value", ["0", "-1", "nan", "inf", "1e999", "soon", ""])
def test_a_timeout_that_is_no_number_of_seconds(
    bench: Bench, capsys: pytest.CaptureFixture[str], value: str
) -> None:
    code, out = run(bench, bench.source, bench.target, "--force", f"--timeout={value}")
    assert (code, out, bench.started) == (EXIT_USAGE, "", [])
    assert f"{value!r} is not a number of seconds above 0" in capsys.readouterr().err
    bench.check_untouched()


# ---------------------------------------------------------------- failures in C-more


def failing(kind: str) -> FakeConverter:
    """Return a C-more whose conversion fails with the code *kind*."""
    fake = FakeConverter()
    dialogs: dict[str, tuple[Any, ...]] = {
        "objects_changed": ("EA9 to CM5 Ver9 Conversion Results", ("A list",), {"OK": 1}),
        "panel": ("Panel Resolution Difference", (), {"OK": 1}),
        "cmore_error": ("C-more HMI (Ver9.03)", ("Error GUI-125 : Bad.",), {"OK": 2}),
        "unknown_window": ("License", ("Expired",), {"OK": 1}),
    }
    if kind in dialogs:
        add_dialog(fake, 1, *dialogs[kind])
    elif kind == "version":
        fake.version = (6, 80, 0, 0)
    elif kind == "cmore_ended":
        fake.hooks["opened"] = lambda fake: setattr(fake, "dead", True)
    elif kind == "timeout":
        fake.hooks["opened"] = lambda fake: fake.show("Project Reading") and None
    elif kind == "not_reported":
        fake.conversion = fake.conversion[:1]
    elif kind == "screens_missing":
        fake.saved = archive("Scr1.kescr")
    else:
        assert kind == "failed"

        def fail(fake: Any) -> None:
            raise _hidden.DesktopError("C-more did not answer.")

        fake.hooks["opened"] = fail
    return fake


@pytest.mark.parametrize(
    ("kind", "exit_code"),
    [
        ("objects_changed", EXIT_REFUSED),
        ("panel", EXIT_REFUSED),
        ("cmore_error", EXIT_REFUSED),
        ("not_reported", EXIT_REFUSED),
        ("screens_missing", EXIT_REFUSED),
        ("unknown_window", EXIT_CMORE),
        ("timeout", EXIT_CMORE),
        ("cmore_ended", EXIT_CMORE),
        ("version", EXIT_CMORE),
        ("failed", EXIT_CMORE),
    ],
)
def test_a_failure_in_c_more(bench: Bench, kind: str, exit_code: int) -> None:
    code, result = refused(
        bench, bench.source, bench.target, "--force", "--timeout", "0.3", fake=failing(kind)
    )
    message = result["error"]["message"]
    assert (code, result["error"]["code"]) == (exit_code, kind), message
    assert "station.cmpv is as it was." in message
    if kind in ("objects_changed", "panel", "cmore_error", "unknown_window", "timeout"):
        assert Path(result["picture"]).read_bytes() == b"png"
        assert result["picture"] in message
    if kind == "timeout":
        assert "higher --timeout" in message
    if kind == "version":
        assert "with --exe" in message


def test_every_code_has_an_exit_code_and_no_python_argument() -> None:
    """The docstring of ConversionError lists the codes. A code that is added there needs a
    decision here."""
    doc = ConversionError.__doc__ or ""
    codes = {line.split("`")[1] for line in doc.splitlines() if line.strip().startswith("- `")}
    others = {
        "target_open",
        "platform",
        "no_cmore",
        "version",
        "unknown_window",
        "timeout",
        "cmore_ended",
        "failed",
    }
    assert codes == cli.CONVERT_REFUSED | others
    assert not cli.CONVERT_REFUSED & others
    for code, advice in cmpv._ADVICE.items():
        text = cli.CONVERT_ADVICE.get(code, advice)
        assert not [name for name in ("exe.", *PYTHON_NAMES) if f" {name}" in text], text


def test_a_path_that_looks_like_an_argument_stays_as_it_is(bench: Bench) -> None:
    folder = bench.temp.parent / "as exe. overwrite=True"
    folder.mkdir()
    target = folder / "convert_ea9.cmpv"
    target.write_bytes(OLD)
    _, out = run(bench, bench.source, target)
    assert out.startswith(f"{target} exists. Use --force")


@pytest.mark.parametrize("error", [PermissionError(13, "Access is denied"), KeyError("x")])
def test_an_error_without_a_code(bench: Bench, error: Exception) -> None:
    def convert(*args: Any, **options: Any) -> cmpv.Conversion:
        error.add_note("pid 11 may still run.")
        raise error

    code, result = refused(bench, bench.source, bench.target, "--force", convert=convert)
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "failed")
    assert type(error).__name__ in result["error"]["message"]
    assert result["error"]["details"] == ["pid 11 may still run."]


# ---------------------------------------------------------------- Ctrl+C


def test_ctrl_c_during_the_conversion(bench: Bench) -> None:
    def interrupt(fake: Any) -> None:
        raise KeyboardInterrupt

    fake = FakeConverter(hooks={"opened": interrupt})
    code, result = refused(bench, bench.source, bench.target, "--force", fake=fake)
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "interrupted")
    assert f"It did not write {bench.target}." in result["error"]["message"]


def test_ctrl_c_names_a_c_more_that_still_runs(bench: Bench) -> None:
    fake = failing("unknown_window")
    fake.shutdown_faults = [KeyboardInterrupt(), _hidden.DesktopError("still ran")]
    fake.shutdown_error = _hidden.DesktopError("still ran")
    code, out = run(bench, bench.source, bench.target, "--force", fake=fake)
    assert code == EXIT_CMORE
    assert "with Ctrl+C" in out
    assert "License" in out
    assert "pid 4242" in out
    assert str(fake.temp_folder) in out
    assert bench.target.read_bytes() == OLD


def test_ctrl_c_shows_an_error_that_came_just_before(bench: Bench) -> None:
    def convert(*args: Any, **options: Any) -> cmpv.Conversion:
        try:
            raise ConversionError(
                "timeout",
                "The pid 11 may still run.",
                Path("window.png"),
                advice="Try again with a longer timeout.",
            )
        except ConversionError:
            raise KeyboardInterrupt from None

    code, result = refused(bench, bench.source, bench.target, "--force", convert=convert)
    assert (code, result["error"]["code"]) == (EXIT_CMORE, "interrupted")
    assert result["error"]["details"] == [
        "The pid 11 may still run. Try again with a higher --timeout."
    ]
    assert result["picture"] == "window.png"


@pytest.mark.parametrize("exists", [False, True])
def test_ctrl_c_after_the_last_step_is_a_success(bench: Bench, exists: bool) -> None:
    if not exists:
        bench.target.unlink()

    def convert(source: Path, target: Path, **options: Any) -> cmpv.Conversion:
        bench.run(source, target, **options)
        raise KeyboardInterrupt

    code, out = run(bench, bench.source, bench.target, "--force", convert=convert)
    assert (code, bench.target.read_bytes()) == (EXIT_OK, GOOD)
    assert "screens: 1, 7, 30" in out


def test_ctrl_c_at_any_line_agrees_with_the_file(bench: Bench) -> None:
    """The command reports a success if and only if the new file is at the target."""
    options = argparse_options(bench)
    at = 0
    outcomes = {"interrupted": 0, "success": 0}  # Of the runs with a Ctrl+C
    while True:
        at += 1
        bench.target.write_bytes(OLD)
        fake = FakeConverter()
        env = Env(convert=functools.partial(bench.run, fake=fake))
        failures: list[cli.Failure] = []

        def command(env: Env = env, failures: list[cli.Failure] = failures) -> None:
            try:
                cli.cmd_convert_screens(env, options)
            except cli.Failure as failure:
                failures.append(failure)

        ctrl_c = CtrlC(at, {cli.__file__, cmpv.__file__, project.__file__}, lines=True)
        raised = ctrl_c.run(command)
        assert not fake.process_runs, at
        if raised is not None:
            # Python was not in the `try` of the command yet, or had left it.
            assert isinstance(raised, KeyboardInterrupt), (at, raised)
            assert not bench.started or bench.started[-1] is not fake, at
            assert bench.target.read_bytes() == OLD
            continue
        assert bench.target.read_bytes() == (OLD if failures else GOOD), at
        assert [f.code for f in failures] in ([], ["interrupted"]), at
        if ctrl_c.count < at:
            assert not failures
            break
        outcomes["interrupted" if failures else "success"] += 1
    # A Ctrl+C can come before the last step and after it.
    assert min(outcomes.values()) > 1, outcomes


def argparse_options(bench: Bench) -> Any:
    argv = ["convert-screens", str(bench.source), str(bench.target), "--force"]
    return cli._parser().parse_args(argv)
