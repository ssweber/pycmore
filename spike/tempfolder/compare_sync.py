"""Compare the exports and the EA_.mdb dumps of two sync_probe.py runs.

Usage, from the worktree:

    uv run python spike/tempfolder/compare_sync.py OUT_A SCRATCH_A OUT_B SCRATCH_B

For each stage and kind, it prints whether the two exports hold the same rows (after the
runner's ``normalize_rows``), and the rows that only one of them holds. For each table
dump of each step, it prints the lines that only one run holds.
"""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "devtools"))

import cmore_runner as cr  # noqa: E402

out_a, scratch_a, out_b, scratch_b = (Path(p) for p in sys.argv[1:5])
for stage in ("start", "after", "reopened"):
    for kind in ("tags", "messages", "events-simple", "language"):
        name = f"{stage}_{kind}"
        a = [p for p in out_a.iterdir() if p.stem == name]
        b = [p for p in out_b.iterdir() if p.stem == name]
        if len(a) != 1 or len(b) != 1:
            print(f"{name}: missing ({len(a)}, {len(b)})")
            continue
        ra = Counter(cr.normalize_rows(a[0], cr.KINDS[kind].row_number))
        rb = Counter(cr.normalize_rows(b[0], cr.KINDS[kind].row_number))
        print(f"{name}: {'same' if ra == rb else 'DIFFERENT'} ({sum(ra.values())} rows)")
        for row in ra - rb:
            print(f"  only A: {dict(row)}")
        for row in rb - ra:
            print(f"  only B: {dict(row)}")

for step in ("start", "written", "after", "reopened"):
    da, db = scratch_a / step, scratch_b / step
    if not da.is_dir() or not db.is_dir():
        continue
    for table in sorted(p.name for p in da.glob("*.tsv")):
        la = Counter((da / table).read_text("utf-8-sig").splitlines())
        lb = Counter((db / table).read_text("utf-8-sig").splitlines())
        if la != lb:
            print(f"{step}/{table}:")
            for line in la - lb:
                print(f"  only A: {line[:300]}")
            for line in lb - la:
                print(f"  only B: {line[:300]}")
