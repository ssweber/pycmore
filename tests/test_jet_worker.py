"""Tests of the Jet worker (`pycmore.live.jet_worker.ps1`) against a real Jet database.

Each test makes a scratch `.mdb` with ADOX in the 32-bit Windows PowerShell. The tests run
only on Windows.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from pycmore.live._jet import (
    MAX_ENCODED,
    Guard,
    JetDatabase,
    JetError,
    Param,
    Statement,
    check_worker,
    encoded_script,
    powershell_path,
)

windows = pytest.mark.skipif(sys.platform != "win32", reason="Jet runs only on Windows")

CREATE = """
$cat = New-Object -ComObject ADOX.Catalog
[void]$cat.Create('Provider=Microsoft.Jet.OLEDB.4.0;Data Source=' + $args[0])
$cat.ActiveConnection.Close()
"""
SELECT = "SELECT [ID], [Name] FROM [T] ORDER BY [ID]"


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
    check_worker()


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
