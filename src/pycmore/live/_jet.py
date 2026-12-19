"""Read and write a Jet 4.0 `.mdb` through the 32-bit Windows PowerShell.

C-more keeps an open project's tags, messages and events in a Jet 4.0 database, `EA_.mdb`.
64-bit Python cannot load the Jet provider, and the Access ODBC driver is often not
installed. Every 64-bit Windows has `SysWOW64\\WindowsPowerShell`, a 32-bit PowerShell that
can load Jet without admin rights. Each call starts that PowerShell with `jet_worker.ps1`,
sends it one JSON request and reads one JSON response. The worker opens the database for
the request and closes it again, so no connection stays open between calls.
"""

from __future__ import annotations

import base64
import json
import os
import struct
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

#: How long one request may take, in seconds.
TIMEOUT = 60.0

_SCRIPT = Path(__file__).with_name("jet_worker.ps1")


class JetError(RuntimeError):
    """Raised when the Jet worker cannot start, or a database request fails.

    `nothing_written` is True when the worker reported that the database is as it was
    before the request. It is False when the worker failed during a commit, or did not
    answer, or sent a response that is not valid. Then nobody can tell what a write did.
    `code` is "guard" when a guard of a write found that the database changed.
    """

    def __init__(self, message: str, *, nothing_written: bool = False, code: str = "") -> None:
        super().__init__(message)
        self.nothing_written = nothing_written
        self.code = code


def powershell_path() -> Path:
    """Return the path of the 32-bit Windows PowerShell."""
    root = os.environ.get("SystemRoot", r"C:\Windows")
    return Path(root) / "SysWOW64" / "WindowsPowerShell" / "v1.0" / "powershell.exe"


@dataclass(frozen=True)
class Param:
    """One parameter of a statement: its OLE DB type name and its value.

    `kind` is the name of a `System.Data.OleDb.OleDbType` member, such as `Integer`,
    `VarWChar`, `Boolean` or `Double`. A value of None writes a null.
    """

    kind: str
    value: Any


def _wire_value(param: Param) -> Any:
    """Return the value of *param* as the worker expects it.

    The worker takes a Double as the 64 bits of the number, so that no conversion changes it.
    """
    if param.kind != "Double" or param.value is None:
        return param.value
    return struct.unpack("<q", struct.pack("<d", param.value))[0]


@dataclass(frozen=True)
class Statement:
    """One SQL statement with `?` placeholders, and the rows that it must change.

    If `expect` is not None and the statement changes another number of rows, the worker
    rolls the whole write back.
    """

    sql: str
    params: Sequence[Param] = ()
    expect: int | None = 1

    def to_json(self) -> dict[str, Any]:
        return {
            "sql": self.sql,
            "params": [[p.kind, _wire_value(p)] for p in self.params],
            "expect": self.expect,
        }


@dataclass(frozen=True)
class Table:
    """The result of a query: the column names, their .NET types and the rows.

    `hash` is the hash that the worker computed of the result. A write's guard compares it
    with the same query, run inside the write's transaction.
    """

    columns: tuple[str, ...]
    types: tuple[str, ...]
    rows: tuple[tuple[Any, ...], ...] = field(default=())
    hash: str = ""

    def dicts(self) -> list[dict[str, Any]]:
        """Return each row as a dict keyed by column name."""
        return [dict(zip(self.columns, row, strict=True)) for row in self.rows]


@dataclass(frozen=True)
class Guard:
    """A SELECT and the hash of its result. A write refuses to run if the hash differs."""

    sql: str
    hash: str


class JetDatabase:
    """A Jet `.mdb` file that the worker opens for each request.

    Every method raises `JetError` if the worker fails or the database refuses the request.
    """

    def __init__(self, path: str | Path, *, timeout: float = TIMEOUT) -> None:
        self.path = Path(path)
        self.timeout = timeout

    def _request(self, op: str, **payload: Any) -> dict[str, Any]:
        return run_worker({"op": op, "path": str(self.path), **payload}, timeout=self.timeout)

    def table_names(self) -> list[str]:
        """Return the names of the database's tables."""
        return list(self._request("tables")["tables"])

    def query(self, sql: str) -> Table:
        """Run the SELECT statement *sql* and return its result. The database is opened
        read-only."""
        return self.query_many([sql])[0]

    def query_many(self, sqls: Sequence[str]) -> list[Table]:
        """Run each SELECT statement of *sqls* in one read-only connection, and return the
        results in the same order."""
        results = self._request("query", sql=list(sqls))["results"]
        if not isinstance(results, list) or len(results) != len(sqls):
            raise JetError("The Jet worker sent a different number of results than queries.")
        return [_table(result) for result in results]

    def write(self, statements: Sequence[Statement], guards: Sequence[Guard] = ()) -> list[int]:
        """Run *statements* in one transaction and return the rows that each one changed.

        The transaction first runs each guard's SELECT. If a hash differs, any statement
        fails, or a statement changes a number of rows other than its `expect`, the worker
        rolls the transaction back and raises `JetError` with `nothing_written` True.
        """
        if not statements:
            return []
        result = self._request(
            "write",
            guards=[{"sql": g.sql, "hash": g.hash} for g in guards],
            statements=[s.to_json() for s in statements],
        )
        counts = result.get("counts")
        if not isinstance(counts, list):
            raise JetError("The Jet worker answered the write with no row counts.")
        return [int(c) for c in counts]


def _table(result: dict[str, Any]) -> Table:
    columns = result["columns"] or []
    return Table(
        columns=tuple(c["name"] for c in columns),
        types=tuple(c["type"] for c in columns),
        rows=tuple(tuple(row) for row in result["rows"] or ()),
        hash=str(result.get("hash", "")),
    )


#: The longest command line that Windows accepts is 32767 characters. The encoded script
#: must leave room for the rest of the command line.
MAX_ENCODED = 30000


def encoded_script() -> str:
    """Return the worker script, encoded for `-EncodedCommand`.

    Raises:
        JetError: The encoded script is longer than `MAX_ENCODED` characters.
    """
    script = _SCRIPT.read_text(encoding="utf-8")
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    if len(encoded) > MAX_ENCODED:
        raise JetError(
            f"The encoded Jet worker has {len(encoded)} characters. Windows accepts a "
            f"command line of at most 32767, so pycmore allows {MAX_ENCODED}.",
            nothing_written=True,
        )
    return encoded


def run_worker(request: dict[str, Any], *, timeout: float = TIMEOUT) -> dict[str, Any]:
    """Start a Jet worker, send it *request* and return the `result` of its response.

    Raises:
        JetError: The worker cannot start, does not answer within *timeout* seconds, sends
            a response that is not valid, or reports an error.
    """
    if sys.platform != "win32":
        raise JetError("The Jet worker runs only on Windows.", nothing_written=True)
    shell = powershell_path()
    if not shell.is_file():
        raise JetError(f"32-bit Windows PowerShell is not at {shell}.", nothing_written=True)
    argv = [
        str(shell),
        "-NoLogo",
        "-NoProfile",
        "-NonInteractive",
        "-EncodedCommand",
        encoded_script(),
    ]
    # Each error below leaves `nothing_written` False, except when the worker never started:
    # once the worker runs, only its own response can say what it wrote.
    data = json.dumps(request, ensure_ascii=True, allow_nan=False).encode("ascii")
    try:
        run = subprocess.run(
            argv,
            input=data,
            capture_output=True,
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired:
        raise JetError(f"The Jet worker did not answer within {timeout} s.") from None
    except OSError as exc:
        raise JetError(f"Could not start the Jet worker: {exc}", nothing_written=True) from exc
    text = run.stdout.decode("utf-8", errors="replace").strip()
    try:
        response = json.loads(text)
    except ValueError:
        detail = (text + run.stderr.decode("utf-8", errors="replace")).strip()[-2000:]
        raise JetError(f"The Jet worker sent no valid response. It said: {detail}") from None
    if not isinstance(response, dict) or not isinstance(response.get("ok"), bool):
        raise JetError("The Jet worker sent a response that is not valid.")
    if not response["ok"]:
        raise JetError(
            str(response.get("error", "The Jet request failed.")),
            nothing_written=response.get("nothing_written") is True,
            code=str(response.get("code") or ""),
        )
    result = response.get("result")
    if not isinstance(result, dict):
        raise JetError("The Jet worker sent a response with no result.")
    return result


def check_worker() -> None:
    """Raise `JetError` unless the 32-bit PowerShell starts and has the Jet provider."""
    result = run_worker({"op": "hello"})
    if result != {"bits": 32, "version": 1}:
        raise JetError(f"The Jet worker answered {result!r}. Expected 32 bits, version 1.")
