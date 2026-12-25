"""Import screens of pycmore into projects of our own in the hidden EA9 editor 6.80.

    uv run python spike/ea9_import/probe.py CASE... --out DIR

`CASES` has the cases. Each one opens a project, imports one or more files and saves the project after each import as
DIR/CASE_N.eap9. The case `open` imports nothing. It saves the files as the editor stores them, so that
`compare.py` can tell what the import changes and what the editor changes anyway.

`tests/test_ea9_import_live.py` tests the screens of the functions, a taken screen number and a tag with another address.

DIR/result.json has the options of the import dialog, the screens that it listed and the boxes that appeared.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

import files  # It sets the paths for the other imports.

import cmore_desktop as cd
import cmore_runner as cr
import import_screens as imports

CASES: dict[str, tuple[str, list[str], bool]] = {
    # The project, the files, and whether to import the tags.
    "open_fields": ("fields", [], True),
    "has_fields": ("has", ["fields"], True),
    "none_fields": ("blank", ["fields"], True),
    "open_sweep": ("sweep", [], True),
    "none_sweep": ("blank", ["sweep"], True),
    "plc_none": ("blank", ["plc", "plc"], True),
    "plc_off": ("blank", ["plc"], False),
    "plc_moved": ("moved", ["plc", "plc"], True),
    "plc_moved_off": ("moved", ["plc"], False),
    "names": ("blank", ["red", "blue"], True),
}


class Session(cr.Session):
    """A session that writes the import dialog to DIR/record once, with all its options."""

    def set_check(self, step: str, window: cd.Window, text: str, want: bool) -> None:
        super().set_check(step, window, text, want)
        if text == "Tag Name Database" and not self.dumps:
            self.dump("import_dialog")


def run(cases: list[str], sources: Path, out: Path, result: dict[str, Any]) -> None:
    with cd.cmore_session("import into EA9", editor=cd.EA9) as (desktop, pid):
        result["editor"] = desktop.file_version(cd.EA9.exe)
        s = Session(desktop, pid, out, cr.Settings(timeout=90), False, cd.EA9)
        try:
            s.start()
            for case in cases:
                project, names, tags = CASES[case]
                s.open(sources / f"{project}.eap9")
                if not names:
                    s.save_as(out / f"{case}.eap9")
                for n, name in enumerate(names, 1):
                    began = time.monotonic()
                    listed = imports.import_screens(s, sources / f"{name}.eap9", tags)
                    step = {"case": case, "file": name, "tags": tags, "listed": listed}
                    result["imports"].append(step | {"seconds": round(time.monotonic() - began, 1)})
                    s.save_as(out / f"{case}_{n}.eap9")
                s.close()
                print(case, "done", flush=True)
        finally:
            result["answered"] = s.answered
            result["dumps"] = s.dumps


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", nargs="+", choices=list(CASES))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True)
    files.write_all(out / "sources")
    result: dict[str, Any] = {"git": cr.git_state(), "imports": []}
    try:
        run(args.cases, out / "sources", out, result)
    finally:
        text = json.dumps(cr.scrub_all(result, out), indent=1, default=str)
        (out / "result.json").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
