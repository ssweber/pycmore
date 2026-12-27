"""Answer a request to the Jet database with less waiting, and change a cell of an answer.

`run_worker` starts a PowerShell for each request, and the start takes a second or more. The tests make many
requests, so `remembered` avoids most starts in two ways:

- A request for a database with the same bytes as before gets the same answer again.
- `_Worker` keeps one PowerShell open. It runs the text of `jet_worker.ps1` for each request, as `run_worker` does.

`tests/test_jet_worker.py` tests `run_worker` itself, and compares its answers with those of `_Worker`.
"""

from __future__ import annotations

import base64
import json
import subprocess
import sys
import zlib
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from threading import Timer
from typing import Any

import pytest

from pycmore.live import _jet

ASK = _jet.run_worker
"""The function that starts a PowerShell for each request."""

# The first line that this PowerShell reads is the worker script. Each other line is a request, and the answer
# to it is one line too. The collection closes the database, also if a reader or a command of it is still open.
_LOOP = """
$decode = { [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($args[0])) }
$worker = [scriptblock]::Create((& $decode ([Console]::In.ReadLine())))
while ($null -ne ($line = [Console]::In.ReadLine())) {
    $answer = & $worker (& $decode $line)
    [GC]::Collect()
    [GC]::WaitForPendingFinalizers()
    [Console]::Out.WriteLine($answer)
    [Console]::Out.Flush()
}
"""
# The lines of the worker script that read the request and write the answer, and what `_LOOP` needs there.
_CHANGES = (
    ("[Console]::InputEncoding = $utf8\n", ""),
    ("[Console]::OutputEncoding = $utf8\n", ""),
    ("[Console]::In.ReadToEnd()", "$args[0]"),
    ("[Console]::Out.Write($json)\n", "$json\n"),
    ("[Console]::Out.Flush()\n", ""),
)


def _script() -> str:
    """Return the text of `jet_worker.ps1` as a block that gets the request as its argument."""
    script = _jet._SCRIPT.read_text(encoding="utf-8")
    for old, new in _CHANGES:
        assert script.count(old) == 1, (
            f"jet_worker.ps1 no longer has {old!r} once. Change _CHANGES."
        )
        script = script.replace(old, new)
    return script


class _Worker:
    """A PowerShell that answers one request after another."""

    def __init__(self) -> None:
        command = base64.b64encode(_LOOP.encode("utf-16-le")).decode("ascii")
        options = ["-NoLogo", "-NoProfile", "-NonInteractive", "-EncodedCommand", command]
        self.process = subprocess.Popen(
            [str(_jet.powershell_path()), *options],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self._send(_script())

    def _send(self, text: str) -> None:
        assert self.process.stdin is not None
        self.process.stdin.write(base64.b64encode(text.encode("utf-8")) + b"\n")
        self.process.stdin.flush()

    def ask(self, request: dict[str, Any], **options: Any) -> dict[str, Any]:
        """Return what `run_worker` does. If the request fails, ask `run_worker`, which then raises the error.

        A request that fails leaves the database as it was, so it can be made twice. A request that takes longer
        than its time limit ends this PowerShell, and `run_worker` gets the request with the same limit.
        """
        assert self.process.stdout is not None
        limit = Timer(options.get("timeout", _jet.TIMEOUT), self.process.kill)
        limit.start()
        try:
            self._send(json.dumps(request, allow_nan=False))
            line = self.process.stdout.readline()
        except OSError:  # The PowerShell has ended.
            line = b""
        finally:
            limit.cancel()
        if not line:
            self.process.kill()
            return ASK(request, **options)
        response = json.loads(line)
        if not response["ok"]:
            assert response["nothing_written"], response
            return ASK(request, **options)
        assert not Path(request["path"]).with_suffix(".ldb").exists(), "The database is still open."
        return response["result"]

    def close(self) -> None:
        """End the PowerShell. It ends by itself when it can read no more lines."""
        try:
            self.process.communicate(timeout=60)
        except (OSError, subprocess.TimeoutExpired):
            self.process.kill()
            self.process.wait()


# The answer of Jet by the hash of the database and the request, and the packed bytes of the database after it. They
# are None if the request did not change the database.
_ANSWERS: dict[tuple[bytes, str], tuple[str, bytes | None]] = {}


@contextmanager
def remembered() -> Generator[None]:
    """Let `JetDatabase` ask Jet only once for each database and request. An error is asked again.

    A caller gets its own copy of an answer, so no test can change what another one gets.
    """
    workers: list[_Worker] = []

    def run_worker(request: dict[str, Any], **options: Any) -> dict[str, Any]:
        path = Path(request["path"])
        if sys.platform != "win32" or not _jet.powershell_path().is_file() or not path.is_file():
            return ASK(request, **options)
        before = path.read_bytes()
        key = sha256(before).digest(), json.dumps({**request, "path": ""}, sort_keys=True)
        if key not in _ANSWERS:
            if not workers or workers[-1].process.poll() is not None:
                workers.append(_Worker())
            answer = workers[-1].ask(request, **options)
            after = path.read_bytes()
            packed = None if after == before else zlib.compress(after, 1)
            _ANSWERS[key] = json.dumps(answer), packed
            return answer
        text, packed = _ANSWERS[key]
        if packed is not None:
            path.write_bytes(zlib.decompress(packed))
        return json.loads(text)

    try:
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(_jet, "run_worker", run_worker)
            yield
    finally:
        for worker in workers:
            worker.close()


@contextmanager
def changed_cell(table: str, row: dict[str, Any], column: str, value: object) -> Generator[None]:
    """Let each query of *table* have *value* in *column* of the row with the values of *row*.

    The rest of the answer is that of Jet.
    """
    ask = _jet.JetDatabase.query_many

    def change(found: _jet.Table) -> _jet.Table:
        at = found.columns.index(column)
        rows = [
            (*cells[:at], value, *cells[at + 1 :]) if row.items() <= named.items() else cells
            for cells, named in zip(found.rows, found.dicts(), strict=True)
        ]
        assert sum(new is not old for new, old in zip(rows, found.rows, strict=True)) == 1
        return replace(found, rows=tuple(rows))

    def query_many(self: _jet.JetDatabase, sqls: Sequence[str]) -> list[_jet.Table]:
        return [
            change(found) if f" FROM [{table}] ORDER" in sql else found
            for sql, found in zip(sqls, ask(self, sqls), strict=True)
        ]

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(_jet.JetDatabase, "query_many", query_many)
        yield
