"""Tests of the Jet worker (`pycmore.live.jet_worker.ps1`) against a real Jet database.

Each test makes a scratch `.mdb` with ADOX in the 32-bit Windows PowerShell. The tests run
only on Windows.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from pycmore.live import _jet
from pycmore.live._jet import (
    MAX_ENCODED,
    Guard,
    JetDatabase,
    JetError,
    Param,
    Statement,
    encoded_script,
    powershell_path,
    run_worker,
)
from pycmore.live._project import insert as insert_row
from pycmore.live._project import update as update_row
from pycmore.live._undo import undo_statements

from . import jet_memory
from .jet_memory import ASK, _Worker

windows = pytest.mark.skipif(sys.platform != "win32", reason="Jet runs only on Windows")

CREATE = """
$cat = New-Object -ComObject ADOX.Catalog
[void]$cat.Create('Provider=Microsoft.Jet.OLEDB.4.0;Data Source=' + $args[0])
$cat.ActiveConnection.Close()
"""
SELECT = "SELECT [ID], [Name] FROM [T] ORDER BY [ID]"


@pytest.fixture(scope="module", autouse=True)
def always_ask() -> Iterator[None]:
    """Let each request of this file start the worker, because the worker is what these tests check."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(_jet, "run_worker", ASK)
        yield


def insert(number: int, name: str) -> Statement:
    return Statement(
        "INSERT INTO [T] ([ID], [Name]) VALUES (?, ?)",
        (Param("Integer", number), Param("VarWChar", name)),
    )


@pytest.fixture(scope="module")
def scratch(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Return a scratch `.mdb` with table T and one row. Each test works on a copy."""
    if sys.platform != "win32":
        pytest.skip("Jet runs only on Windows")
    folder = tmp_path_factory.mktemp("jet")
    script = folder / "create.ps1"
    script.write_text(CREATE, encoding="utf-8")
    path = folder / "scratch.mdb"
    subprocess.run(
        [
            str(powershell_path()),
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script),
            str(path),
        ],
        check=True,
        capture_output=True,
        timeout=60,
    )
    database = JetDatabase(path)
    database.write(
        [Statement("CREATE TABLE [T] ([ID] INTEGER PRIMARY KEY, [Name] TEXT(50))", expect=None)]
    )
    database.write([insert(1, "one")])
    return path


@pytest.fixture
def db(scratch: Path, tmp_path: Path) -> JetDatabase:
    copy = tmp_path / "copy.mdb"
    shutil.copyfile(scratch, copy)
    return JetDatabase(copy)


def test_the_encoded_worker_fits_on_a_command_line() -> None:
    assert len(encoded_script()) <= MAX_ENCODED


@windows
def test_worker_starts_in_32_bit_powershell_with_the_jet_provider() -> None:
    assert run_worker({"op": "hello"}) == {"bits": 32, "version": 1}


@windows
def test_an_error_before_the_worker_starts_says_that_nothing_was_written(
    db: JetDatabase, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(JetError, match="not JSON compliant") as error:
        db.write([Statement("UPDATE [T] SET [N] = ?", (Param("Integer", float("nan")),))])
    assert error.value.nothing_written
    monkeypatch.setattr(_jet, "_SCRIPT", tmp_path / "missing.ps1")
    with pytest.raises(JetError, match="missing.ps1") as error:
        db.write([Statement("DELETE FROM [T]")])
    assert error.value.nothing_written


@windows
def test_worker_reports_a_missing_database(tmp_path: Path) -> None:
    with pytest.raises(JetError) as error:
        JetDatabase(tmp_path / "missing.mdb").query("SELECT 1")
    assert error.value.nothing_written


@windows
def test_write_commits_every_statement_and_the_hash_follows_the_rows(db: JetDatabase) -> None:
    before = db.query(SELECT)
    assert before.rows == ((1, "one"),)
    assert db.query(SELECT).hash == before.hash
    assert db.write([insert(2, "zwei ü"), insert(3, "three")], [Guard(SELECT, before.hash)]) == [
        1,
        1,
    ]
    after = db.query(SELECT)
    assert after.rows == ((1, "one"), (2, "zwei ü"), (3, "three"))
    assert after.hash != before.hash


@windows
def test_write_rolls_back_when_a_statement_changes_other_rows_than_expected(
    db: JetDatabase,
) -> None:
    missing = Statement(
        "UPDATE [T] SET [Name] = ? WHERE [ID] = ?",
        (Param("VarWChar", "x"), Param("Integer", 99)),
    )
    with pytest.raises(JetError, match="changed 0 rows, not 1") as error:
        db.write([insert(2, "two"), missing])
    assert error.value.nothing_written
    assert db.query(SELECT).rows == ((1, "one"),)


@windows
def test_write_rolls_back_when_a_statement_fails(db: JetDatabase) -> None:
    with pytest.raises(JetError) as error:
        db.write([insert(2, "two"), insert(1, "the same key")])
    assert error.value.nothing_written
    assert db.query(SELECT).rows == ((1, "one"),)


@windows
def test_write_refuses_when_a_guard_sees_a_change(db: JetDatabase) -> None:
    stale = db.query(SELECT).hash
    db.write([insert(5, "changed meanwhile")])
    with pytest.raises(JetError, match="changed since pycmore read it") as error:
        db.write([insert(6, "six")], [Guard(SELECT, stale)])
    assert (error.value.code, error.value.nothing_written) == ("guard", True)
    assert [row[0] for row in db.query(SELECT).rows] == [1, 5]


@windows
def test_write_stores_every_bit_of_a_double(db: JetDatabase) -> None:
    values = [975.9752197265625, 0.1, -1234.5678901234567, 3.4028234663852886e38, 5.0, 0.0]
    db.write([Statement("CREATE TABLE [D] ([ID] INTEGER, [Limit] DOUBLE)", expect=None)])
    db.write(
        [
            Statement(
                "INSERT INTO [D] ([ID], [Limit]) VALUES (?, ?)",
                (Param("Integer", number), Param("Double", value)),
            )
            for number, value in enumerate([*values, None])
        ]
    )
    rows = db.query("SELECT [Limit] FROM [D] ORDER BY [ID]").rows
    assert [row[0] for row in rows] == [*values, None]


@windows
def test_undo_deletes_and_reverts_only_the_rows_that_it_names(db: JetDatabase) -> None:
    """Run the statements of an undo on a table with the key columns of `Tag`."""
    columns = ("TagID", "TagName", "Ref", "Address")
    db.write(
        [
            Statement(
                "CREATE TABLE [Tag] ([TagID] INTEGER, [TagName] TEXT(50), [Ref] SMALLINT, "
                "[Address] TEXT(50))",
                expect=None,
            )
        ]
    )

    def row(number: int, name: str, address: str) -> dict[str, Param]:
        kinds = ("Integer", "VarWChar", "SmallInt", "VarWChar")
        values = (number, name, 0, address)
        return {c: Param(k, v) for c, k, v in zip(columns, kinds, values, strict=True)}

    kept, changed, added = row(1, "a", "C1"), row(2, "b", "C2"), row(3, "c", "C3")
    db.write([insert_row("Tag", r).statement() for r in (kept, changed)])
    select = "SELECT * FROM [Tag] ORDER BY [TagID]"
    before = db.query(select)
    writes = [
        update_row("Tag", {"Address": Param("VarWChar", "C20")}, {"TagID": changed["TagID"]}),
        insert_row("Tag", added),
    ]
    db.write([w.statement() for w in writes])
    after = db.query(select)
    undo = undo_statements(writes, {"Tag": before.dicts()}, {"Tag": after.dicts()})
    assert [s.sql.split()[0] for s in undo] == ["DELETE", "UPDATE"]
    stale = [Guard(select, before.hash)]
    with pytest.raises(JetError, match="changed since pycmore read it"):
        db.write(undo, stale)
    assert db.query(select).hash == after.hash
    db.write(undo, [Guard(select, after.hash)])
    assert db.query(select).hash == before.hash


@windows
def test_the_worker_of_the_other_tests_does_the_same(scratch: Path, tmp_path: Path) -> None:
    """The other tests ask one PowerShell again and again. Its answers and the database must be the same."""
    ours, theirs = tmp_path / "ours.mdb", tmp_path / "theirs.mdb"
    for path in (ours, theirs):
        shutil.copyfile(scratch, path)
    worker = _Worker()

    def result(ask: Callable[..., Any], path: Path, request: dict[str, Any]) -> object:
        try:
            return ask({**request, "path": str(path)})
        except JetError as error:
            return error.code, error.nothing_written

    wrong_guard = {"sql": SELECT, "hash": "0"}
    requests: list[dict[str, Any]] = [
        {"op": "tables"},
        {"op": "query", "sql": [SELECT, SELECT]},
        {"op": "write", "guards": [], "statements": [insert(2, "Größe").to_json()]},
        {"op": "query", "sql": [SELECT]},
        {"op": "write", "guards": [wrong_guard], "statements": [insert(3, "x").to_json()]},
        {"op": "query", "sql": ["SELECT nothing"]},
        {"op": "query", "sql": [SELECT]},
    ]
    try:
        for request in requests:
            assert result(worker.ask, ours, request) == result(ASK, theirs, request), request
            assert ours.read_bytes() == theirs.read_bytes(), request
    finally:
        worker.close()


@windows
def test_the_worker_of_the_other_tests_keeps_the_time_limit(
    scratch: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A request that hangs ends the PowerShell, and one to a PowerShell that has ended goes to `run_worker`."""
    monkeypatch.setattr(jet_memory, "_script", lambda: "Start-Sleep -Seconds 60")
    monkeypatch.setattr(jet_memory, "ASK", lambda request, **options: options)
    worker = _Worker()
    for limit in (1, 30):
        assert worker.ask({"path": str(scratch)}, timeout=limit) == {"timeout": limit}
        assert worker.process.wait(timeout=10) is not None
    worker.close()
