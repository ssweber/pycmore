"""Tests of the pipeline command of devtools/cmore_runner.py.

The unit tests run it against two ``FakeDatabases``, one for each EA-PGM session, that share
their tables as a saved project would. The test marked ``cmore`` drives EA-PGM 9.03 and runs
only with PYCMORE_LIVE=1.
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Callable
from pathlib import Path

import pytest

from tests.test_cmore_roundtrip import HEADER, MARKER, UNABLE_TO_ADD, FakeDatabases, make_xls
from tests.test_cmore_runner import CRASH, FAST, FIXTURES, cd, cr


def two_sessions(
    first: FakeDatabases | None = None, second: FakeDatabases | None = None
) -> tuple[list[FakeDatabases], Callable[[], FakeDatabases]]:
    """Return two fakes that share their tables, and a factory that returns them in turn."""
    fakes = [first or FakeDatabases(), second or FakeDatabases()]
    fakes[1].tables = fakes[0].tables
    made = iter(fakes)
    return fakes, lambda: next(made)


def files(tmp_path: Path) -> tuple[list[tuple[str, Path]], list[tuple[str, Path]]]:
    """Return two imports, events and messages, and the files of the rows they must add."""
    source = tmp_path / "source"
    source.mkdir(exist_ok=True)
    imports = [
        ("events-simple", make_xls(source / "events.xls", [HEADER, MARKER, ["ev", 2]])),
        ("messages", make_xls(source / "messages.xls", [HEADER, MARKER, ["msg", 3]])),
    ]
    expect = [
        ("events-simple", make_xls(source / "expect_events.xls", [HEADER, MARKER, ["ev", 2]])),
        ("messages", make_xls(source / "expect_messages.xls", [HEADER, MARKER, ["msg", 3]])),
    ]
    return imports, expect


def run(
    tmp_path: Path,
    factory: Callable[[], FakeDatabases],
    imports: list[tuple[str, Path]] | None = None,
    expect: list[tuple[str, Path]] | None = None,
    **kwargs,
) -> tuple[dict, Path]:
    default_imports, default_expect = files(tmp_path)
    project = tmp_path / "source" / "fixture.cmpv"
    project.write_bytes(b"the fixture project")
    out = tmp_path / "out"
    result = cr.pipeline(
        project,
        out,
        default_imports if imports is None else imports,
        default_expect if expect is None else expect,
        settings=FAST,
        lock_path=tmp_path / "cmore.lock",
        exe=Path("EA-PGM.exe"),
        desktop_factory=factory,
        **kwargs,
    )
    return result, out


def test_pipeline_imports_saves_reopens_exports_and_accepts(tmp_path: Path) -> None:
    fakes, factory = two_sessions()
    result, out = run(tmp_path, factory)
    assert result["status"] == "ok", result["error"]
    assert result["verdict"] == cr.ACCEPTED
    exports = [
        "command Event Manager",
        "export start_events-simple.XLS",
        "command Message Database",
        "export start_messages.XLS",
    ]
    first = [e for e in fakes[0].events if e.startswith(("command", "export", "open", "save"))]
    assert first == [
        "command Open Project",
        "open fixture.cmpv",
        *exports,
        "command Event Manager",
        "command Message Database",
        *[e.replace("start_", "imported_") for e in exports],
        "command Save Project As",
        "save as pipeline.cmpv",
        "command Close Project",
    ]
    second = [e for e in fakes[1].events if e.startswith(("command", "export", "open", "save"))]
    assert second == [
        "command Open Project",
        "open pipeline.cmpv",
        *[e.replace("start_", "reopened_") for e in exports],
        "command Close Project",
    ]
    assert [(kind, name) for kind, name, _ in fakes[0].imported] == [
        ("events-simple", "import1_events-simple.xls"),
        ("messages", "import2_messages.xls"),
    ]
    assert all(
        not on for *_, options in fakes[0].imported for t, on in options.items() if "verwrite" in t
    )
    assert [fake.shutdowns for fake in fakes] == [1, 1]
    assert result["other_ea_pgm"] is False
    assert not (tmp_path / "cmore.lock").exists()
    for name in ("events-simple", "messages"):
        entry = result["exports"][name]
        assert entry["equal"]
        assert [entry[stage]["rows"] for stage in cr.STAGES] == [3, 4, 4]
        assert entry["reopen"] == {"equal": True, "lost": [], "gained": []}
    assert result["saved_as"]["file"] == "pipeline.cmpv"
    assert result["saved_as"]["sha256"] == result["saved_as"]["sha256_after"]
    assert result["copy"]["sha256"] == result["copy"]["sha256_after"]
    assert [i["file"] for i in result["imports"]] == [
        "import1_events-simple.xls",
        "import2_messages.xls",
    ]
    assert [e["kind"] for e in result["expect"]] == ["events-simple", "messages"]
    assert json.loads((out / "result.json").read_text(encoding="utf-8"))["verdict"] == "accepted"


def test_pipeline_holds_the_lock_between_the_sessions(tmp_path: Path) -> None:
    lock = tmp_path / "cmore.lock"
    seen: list[bool] = []
    fakes, sessions = two_sessions()

    def factory() -> FakeDatabases:
        seen.append(lock.exists())
        return sessions()

    result, _ = run(tmp_path, factory)
    assert result["status"] == "ok", result["error"]
    assert seen == [True, True]
    assert not lock.exists()


@pytest.mark.parametrize("alone", [False, True])
def test_pipeline_takes_every_slot_only_if_it_must_be_alone(tmp_path: Path, alone: bool) -> None:
    lock = tmp_path / "cmore.lock"
    free: list[bool] = []
    _, sessions = two_sessions()

    def factory() -> FakeDatabases:
        try:
            with cd.CmoreLock(lock, "second run"):
                free.append(True)
        except cd.LockHeldError:
            free.append(False)
        return sessions()

    result, _ = run(tmp_path, factory, alone=alone)
    assert result["status"] == "ok", result["error"]
    assert free == [not alone] * 2


def test_a_row_that_the_reopen_loses_gives_mismatch(tmp_path: Path) -> None:
    def lose(fake: FakeDatabases) -> None:
        table = fake.tables["messages"]
        table[:] = [row for row in table if row != ["msg", 3]]

    fakes, factory = two_sessions(second=FakeDatabases(hooks={"opened": lose}))
    result, _ = run(tmp_path, factory)
    assert result["status"] == "ok", result["error"]
    assert result["verdict"] == cr.MISMATCH
    messages = result["exports"]["messages"]
    assert messages["imported_diff"]["equal"]
    assert messages["reopen"] == {"equal": False, "lost": [["msg", 3]], "gained": []}
    assert messages["reopened_diff"]["missing"] == [["msg", 3]]
    assert not messages["equal"]
    assert result["exports"]["events-simple"]["equal"]


def test_a_row_that_differs_from_the_expect_file_gives_mismatch(tmp_path: Path) -> None:
    imports, expect = files(tmp_path)
    expect[1] = ("messages", make_xls(tmp_path / "source" / "other.xls", [HEADER, MARKER, ["x"]]))
    _, factory = two_sessions()
    result, _ = run(tmp_path, factory, imports, expect)
    assert result["verdict"] == cr.MISMATCH
    assert result["exports"]["messages"]["reopened_diff"]["missing"] == [["x"]]
    assert result["exports"]["messages"]["reopen"]["equal"]


def test_an_import_log_gives_refused_and_the_run_goes_on(tmp_path: Path) -> None:
    fakes, factory = two_sessions(first=FakeDatabases(pre_outcome="error-row"))
    result, out = run(tmp_path, factory)
    assert result["status"] == "ok", result["error"]
    assert result["verdict"] == cr.REFUSED
    assert result["refusal"] == [f"Error | 1 | {UNABLE_TO_ADD}"] * 2
    assert [i["log_file"] for i in result["imports"]] == ["import1_log.csv", "import2_log.csv"]
    assert (out / "pipeline.cmpv").is_file()
    assert result["exports"]["messages"]["reopen"]["equal"]


def test_pipeline_continues_the_dump_numbers_in_the_second_session(tmp_path: Path) -> None:
    _, factory = two_sessions()
    result, out = run(tmp_path, factory, record=True)
    assert result["status"] == "ok", result["error"]
    numbers = [Path(d).name.split("_")[0] for d in result["dumps"]]
    assert numbers == [f"{n:02d}" for n in range(1, len(numbers) + 1)]
    assert any("reopened" in d for d in result["dumps"])


def test_pipeline_result_json_names_no_user_folder(tmp_path: Path) -> None:
    _, factory = two_sessions()
    _, out = run(tmp_path, factory)
    text = (out / "result.json").read_text(encoding="utf-8")
    assert str(out) not in text and out.as_posix() not in text
    assert str(Path.home()) not in text


def test_a_failed_session_gives_status_failed_and_frees_the_lock(tmp_path: Path) -> None:
    def die(fake: FakeDatabases) -> None:
        fake.dead = True

    fakes, factory = two_sessions(second=FakeDatabases(hooks={"opened": die}))
    result, _ = run(tmp_path, factory)
    assert result["status"] == "failed"
    assert result["verdict"] is None
    assert "has ended" in result["error"]
    assert [fake.shutdowns for fake in fakes] == [1, 1]
    assert not (tmp_path / "cmore.lock").exists()


def test_pipeline_records_the_crash_of_either_session(tmp_path: Path) -> None:
    def die(fake: FakeDatabases) -> None:
        fake.dead = True

    fakes, factory = two_sessions(second=FakeDatabases(hooks={"opened": die}))
    fakes[1].crash_log = (CRASH,)
    result, _ = run(tmp_path, factory)
    assert result["status"] == "failed"
    assert result["crashes"] == [dataclasses.asdict(CRASH)]
    # Both sessions' EA-PGM have the fake's pid. The first fake's log is empty.
    assert [fake.crash_reads for fake in fakes] == [1, 1]


@pytest.mark.parametrize(("session", "step"), [(0, "the first"), (1, "the second")])
def test_ea_pgm_that_ends_after_close_project_fails_the_run(
    tmp_path: Path, session: int, step: str
) -> None:
    class EndsAfterClose(FakeDatabases):
        """A fake whose EA-PGM ends once the runner has seen that the project is closed."""

        closed_at: int | None = None

        def alive(self, pid: int) -> bool:
            if self.closed_at is not None and self.windows_calls > self.closed_at:
                return False
            return super().alive(pid)

    def closed(fake: FakeDatabases) -> None:
        fake.closed_at = fake.windows_calls

    dying = EndsAfterClose(hooks={"closed": closed})
    fakes, factory = two_sessions(**{("first", "second")[session]: dying})
    result, _ = run(tmp_path, factory)
    assert result["status"] == "failed"
    assert result["verdict"] is None
    assert result["error"].endswith(f"ended after {step} Close Project.")
    assert fakes[session].events[-1] == "closed"
    # A crash in the first session stops the run before the second one starts.
    assert [fake.shutdowns for fake in fakes] == [1, session]
    assert not (tmp_path / "cmore.lock").exists()


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda i, e: ([], e), "at least one --import"),
        (lambda i, e: (i, []), "at least one --expect"),
        (lambda i, e: ([("nope", i[0][1])], e), "--import takes one of"),
        (lambda i, e: (i, [("nope", e[0][1])]), "--expect takes one of"),
        (lambda i, e: ([("tags", i[0][1])], e), r"\['.csv'\] files"),
        (lambda i, e: (i, [e[0], e[0]]), "more than once"),
        (lambda i, e: ([("messages", i[0][1].with_name("gone.xls"))], e), "is not a file"),
    ],
)
def test_check_pipeline_refuses_bad_arguments(tmp_path: Path, change, message: str) -> None:
    imports, expect = files(tmp_path)
    imports, expect = change(imports, expect)
    project = tmp_path / "source" / "fixture.cmpv"
    project.write_bytes(b"x")
    with pytest.raises(cr.RunnerError, match=message):
        cr.check_pipeline(project, tmp_path / "out", imports, expect, "pipeline.cmpv")
    assert not (tmp_path / "out").exists()


def test_check_pipeline_refuses_a_save_as_path(tmp_path: Path) -> None:
    imports, expect = files(tmp_path)
    project = tmp_path / "source" / "fixture.cmpv"
    project.write_bytes(b"x")
    with pytest.raises(cr.RunnerError, match="file name, not a path"):
        cr.check_pipeline(project, tmp_path / "out", imports, expect, "../x.cmpv")


def test_main_runs_pipeline_and_exits_1_unless_accepted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    calls: list[tuple] = []

    def fake_pipeline(project, out, imports, expect, **kwargs) -> dict:
        calls.append((project, out, imports, expect, kwargs["save_as"]))
        return {"status": "ok", "verdict": cr.MISMATCH}

    monkeypatch.setattr(cr, "pipeline", fake_pipeline)
    argv = ["pipeline", "--project", "p.cmpv", "--out", "o"]
    argv += ["--import", "tags", "t.csv", "--import", "language", "l.xls"]
    argv += ["--expect", "tags", "et.csv"]
    assert cr.main(argv) == 1
    assert calls == [
        (
            Path("p.cmpv"),
            Path("o"),
            [("tags", Path("t.csv")), ("language", Path("l.xls"))],
            [("tags", Path("et.csv"))],
            "pipeline.cmpv",
        )
    ]
    capsys.readouterr()


# ---------------------------------------------------------------- live


@pytest.mark.cmore
def test_live_pipeline_on_the_fixture_project(tmp_path: Path) -> None:
    """Run the pipeline of `tests/pipeline_candidates.py` on a copy of `fixture.cmpv`.

    The exports after the reopen must hold the rows of the `expect_*` files: the imported
    rows, with the texts that the Language Edit import changed. That module's docstring says
    why.
    """
    from tests.pipeline_candidates import EXPECT, IMPORTS, write_files

    folder = tmp_path / "files"
    write_files(folder)
    result = cr.pipeline(
        FIXTURES / "fixture.cmpv",
        tmp_path / "out",
        [(kind, folder / name) for kind, name in IMPORTS],
        [(kind, folder / name) for kind, name in EXPECT],
        settings=cr.Settings(timeout=300.0),
    )
    assert result["status"] == "ok", result["error"]
    assert result["verdict"] == cr.ACCEPTED, json.dumps(result["exports"], indent=1)
