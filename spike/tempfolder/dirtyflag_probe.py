"""Find a step that makes EA-PGM count an open project as changed.

Usage, from the worktree:

    uv run python spike/tempfolder/dirtyflag_probe.py OUT SCRATCH SQLFILE [VARIANT ...]

The run holds the C-more lock and starts one EA-PGM on the hidden desktop for each variant.
Each session opens a new copy of fixture.cmpv in OUT/<variant>, runs SQLFILE on the working
EA_.mdb if the variant says so, does the variant's step and closes the project. If EA-PGM asks
"Save changes?", ``Session.close`` answers No. The run never saves.

The variants:

- ``control``: SQLFILE, then nothing.
- ``tagdb_cancel``: SQLFILE, then the Tag Name Database, closed with its Cancel button.
- ``tagdb_import_cancel``: SQLFILE, then the Tag Name Database, its Import button, Cancel in
  the Open dialog, and Cancel in the Tag Name Database.
- ``nosql_import_cancel``: the same step as ``tagdb_import_cancel`` with no SQLFILE.
- ``tagdb_ok``: SQLFILE, then the Tag Name Database, closed with its OK button.
- ``nosql_ok``: the same step as ``tagdb_ok`` with no SQLFILE.

With no VARIANT, the run does all of them in this order. Before and after each step it reads
the main frame's title and every control text of the main frame that holds ``*`` or "modif".
SCRATCH/result.json records the titles, the buttons of the Tag Name Database, every press
and whether the close step answered the "Save changes" prompt. In the variants that press OK,
the run also copies the working folder's files to SCRATCH/<variant>/<step> before and after
the press, dumps the tables of EA_.mdb there (``mdb.ps1``) and records the SHA-256 of each
file.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from sync_probe import FIXTURES, cd, cr, ps  # noqa: E402

VARIANTS = (
    "control",
    "tagdb_cancel",
    "tagdb_import_cancel",
    "nosql_import_cancel",
    "tagdb_ok",
    "nosql_ok",
)
TAGDB = "Tag Name Database"


def main_state(s: cr.Session) -> dict:
    """Return the main frame's title and its control texts that may mark a change."""
    mains = [w for w in s.desktop.windows(s.pid) if cr.is_main(w)]
    if not mains:
        return {"title": None, "marks": []}
    main = mains[0]
    marks = [
        c.text
        for c in s.desktop.controls(main.hwnd)
        if c.text and ("*" in c.text or "modif" in c.text.lower())
    ]
    return {"title": main.title, "marks": marks}


def buttons(s: cr.Session, window: cd.Window) -> list[dict]:
    return [
        {"text": c.text, "id": c.id, "enabled": c.enabled}
        for c in s.desktop.controls(window.hwnd)
        if c.visible and cd.is_class(c.cls, "button")
    ]


def open_tagdb(s: cr.Session, step: str, record: dict) -> cd.Window:
    s.command(cd.TAG_NAME_DATABASE)
    database = s.settle(step, cr.STARTUP_PROMPTS, target=cr._titled(TAGDB))
    record["tagdb_class"] = database.cls
    record["tagdb_buttons"] = buttons(s, database)
    return database


def close_tagdb(s: cr.Session, step: str, database: cd.Window, button: str) -> None:
    # Session.answer presses the button only if it is visible, reads the press through MSAA
    # and waits for the window to close. Any other window that shows up stops the run.
    s.answer(step, database, cr.Prompt(TAGDB, TAGDB, button, cls=None, exact=True))
    s.settle(step, cr.STARTUP_PROMPTS, finished=lambda m: m.enabled)


def cancel_import(s: cr.Session, step: str, database: cd.Window, record: dict) -> None:
    """Press Import in the Tag Name Database, then Cancel (id 2) in the Open dialog."""
    s.click(step, database, "Import")
    dialog = s.settle(
        step,
        cr.STARTUP_PROMPTS,
        target=lambda w: w.cls == "#32770" and w.title == "Open",
        background=cr._one_of(database),
    )
    record["open_dialog_buttons"] = buttons(s, dialog)
    cancel = next(
        (
            c
            for c in s.desktop.controls(dialog.hwnd)
            if c.visible and c.enabled and c.id == 2 and cd.is_class(c.cls, "button")
        ),
        None,
    )
    if cancel is None:
        raise RuntimeError("The Open dialog has no visible, enabled Cancel button (id 2).")
    s.press(step, dialog, cancel, "Open dialog")
    # After the cancel, only the Tag Name Database may be up besides the main frame.
    s.settle(step, cr.STARTUP_PROMPTS, target=lambda w: w.hwnd == database.hwnd)


def run_variant(name: str, out: Path, scratch: Path, sql: Path, held: cd.CmoreLock) -> dict:
    folder = out / name
    folder.mkdir(parents=True, exist_ok=False)
    copy = folder / "probe.cmpv"
    shutil.copyfile(FIXTURES / "fixture.cmpv", copy)
    record: dict = {"variant": name, "states": [], "sql": None, "error": None}

    def state(label: str) -> None:
        record["states"].append({"at": label, **main_state(s)})

    def working() -> Path:
        assert s.main is not None
        return Path(os.environ["TEMP"]) / f"CMv9 ({s.main.hwnd:08X})"

    def snap(label: str) -> None:
        dest = scratch / name / label
        dest.mkdir(parents=True, exist_ok=True)
        hashes = {}
        for file in sorted(working().iterdir()):
            if file.is_file():
                shutil.copyfile(file, dest / file.name)
                hashes[file.name] = cr.sha256(dest / file.name)
        (dest / "tables").mkdir()
        ps("mdb.ps1", "-Path", str(dest / "EA_.mdb"), "-Dump", str(dest / "tables"))
        record.setdefault("files", {})[label] = hashes

    with cd.cmore_session("dirtyflag_probe", held=held) as (desktop, pid):
        s = cr.Session(desktop, pid, folder, cr.Settings(), record=False)
        try:
            s.start()
            s.open(copy)
            state("opened")
            if not name.startswith("nosql"):
                record["sql"] = ps(
                    "mdbexec.ps1", "-Path", str(working() / "EA_.mdb"), "-SqlFile", str(sql)
                ).splitlines()
                state("after_sql")
            ok = name.endswith("_ok")
            if name != "control":
                if ok:
                    snap("before_tagdb")
                database = open_tagdb(s, name, record)
                state("tagdb_open")
                if name.endswith("import_cancel"):
                    cancel_import(s, name, database, record)
                    state("import_cancelled")
                close_tagdb(s, name, database, "OK" if ok else "Cancel")
                state("tagdb_closed")
                if ok:
                    snap("after_tagdb")
            s.close()
            state("closed")
            s.check_alive("close")
        except Exception as exc:
            record["error"] = f"{type(exc).__name__}: {exc}"
            record["traceback"] = traceback.format_exc()
        finally:
            record["answered"] = s.answered
            record["dumps"] = s.dumps
    record["save_prompt"] = any(
        a.get("step") == "close" and a.get("prompt") == cr.SAVE_CHANGES.name
        for a in record["answered"]
    )
    (scratch / f"{name}.json").write_text(
        json.dumps(cr.scrub_all(record, out), indent=1, default=str), "utf-8"
    )
    return record


def main() -> None:
    out, scratch, sql = (Path(p).resolve() for p in sys.argv[1:4])
    names = sys.argv[4:] or list(VARIANTS)
    unknown = [n for n in names if n not in VARIANTS]
    if unknown:
        sys.exit(f"Unknown variants: {unknown}. Choose from {list(VARIANTS)}.")
    out.mkdir(parents=True, exist_ok=False)
    scratch.mkdir(parents=True, exist_ok=True)
    results: list[dict] = []
    held = cd.CmoreLock(cd.default_lock_path(), "dirtyflag_probe")
    with held:
        for name in names:
            results.append(run_variant(name, out, scratch, sql, held))
            if results[-1]["error"]:
                break
    summary = [
        {
            "variant": r["variant"],
            "save_prompt": r["save_prompt"],
            "titles": [(st["at"], st["title"], st["marks"]) for st in r["states"]],
            "error": r["error"],
        }
        for r in results
    ]
    (scratch / "result.json").write_text(
        json.dumps(cr.scrub_all(results, out), indent=1, default=str), "utf-8"
    )
    print(json.dumps(cr.scrub_all(summary, out), indent=1, default=str))
    if any(r["error"] for r in results):
        sys.exit(1)


if __name__ == "__main__":
    main()
