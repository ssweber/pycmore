"""Export the tags, the messages and the alarm texts of a C-more Micro project, in the hidden EA1-PGM.

uv run python devtools/micro_export_tables.py PROJECT.mgp --out DIR [--kind KIND]...

The run works on a copy of PROJECT in DIR and closes it without saving. It uses File > Export.
`MICRO_KINDS` in `devtools/cmore_runner.py` lists the kinds. Without --kind, the script exports all of them.
DIR has a file for each kind, and result.json, which records the run. The run stops at any dialog that
it does not know.

It imports nothing.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import cmore_desktop as cd
import cmore_runner as cr
import micro_folder
import micro_state


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--kind", action="append", choices=sorted(cr.MICRO_KINDS))
    parser.add_argument("--record", action="store_true", help="dump the windows at every step")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True)
    copy = out / "project.mgp"
    micro_folder.copy_project(args.project, copy, out)
    owner = "export from C-more Micro"
    exports: dict[str, object] = {}
    result: dict[str, object] = {"git": cr.git_state(), "exports": exports, "error": None}
    session = None
    try:
        with (
            cd.CmoreLock(cd.default_lock_path(), owner, micro=True) as lock,
            micro_state.guard(result),
            cd.cmore_session(owner, editor=cd.MICRO, held=lock) as (desktop, pid),
        ):
            result["ea1_pgm"] = desktop.file_version(cd.MICRO.exe)
            settings = cr.Settings(timeout=40)
            session = cr.Session(desktop, pid, out, settings, args.record, cd.MICRO)
            session.start()
            session.open(copy)
            for name in args.kind or cr.MICRO_KINDS:
                path = cr.export_kind(session, name, cr.MICRO_KINDS[name], name)
                exports[name] = {"file": path.name, "sha256": cr.sha256(path)}
            session.close()
    except Exception as exc:
        result["error"] = cr.error_text(exc)
        raise
    finally:
        result["answered"] = session.answered if session else []
        text = json.dumps(cr.scrub_all(result, out), indent=1)
        (out / "result.json").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
