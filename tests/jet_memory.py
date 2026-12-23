"""Answer a request to the Jet database from memory, and change a cell of an answer.

Each request starts a PowerShell, which takes a second or more. The tests of `read_micro` write many
projects with the same tags, so most of their requests are the same.
"""

from __future__ import annotations

import json
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore.live import _jet

# The answer of Jet and the bytes of the database after it, by the bytes before and the request.
_ANSWERS: dict[tuple[bytes, str], tuple[str, bytes]] = {}


@contextmanager
def remembered() -> Generator[None]:
    """Let `JetDatabase` ask Jet only once for each database and request. An error is asked again."""
    ask = _jet.run_worker

    def run_worker(request: dict[str, Any], **options: Any) -> dict[str, Any]:
        path = Path(request["path"])
        before = path.read_bytes()
        key = before, json.dumps({**request, "path": ""}, sort_keys=True)
        if key not in _ANSWERS:
            answer = json.dumps(ask(request, **options))
            _ANSWERS[key] = answer, path.read_bytes()
        answer, after = _ANSWERS[key]
        if after != before:
            path.write_bytes(after)
        return json.loads(answer)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(_jet, "run_worker", run_worker)
        yield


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
