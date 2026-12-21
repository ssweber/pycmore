"""Import every screen of a CM5 project into a copy of another one, on the hidden desktop.

uv run python spike/eap9/import_screens.py BASE.cmpv SOURCE.cmpv --out DIR [--no-tags]

The script uses File > Import > Project Data of C-more 9.03 and saves DIR/merged.cmpv. It prints
the user tags that the import added. It ticks Tag Name Database unless you give --no-tags.
"""

from __future__ import annotations

import argparse
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "devtools"))

import cmore_desktop as cd
import cmore_runner as cr

from pycmore.live._jet import JetDatabase

TITLE = "Import Project Data"
OK, SCREENS, SELECT_ALL = 1, 1308, 1225  # Control ids in the dialog.
COMPLETED = cr.Prompt(
    "Import completed", cr.MAIN_TITLE, "OK", exact=True, text="Import Completed."
)


def user_tags(s: cr.Session, label: str) -> set[tuple]:
    """Return the user tags in EA-PGM's working database. Read a copy of it."""
    source = next(s.desktop.temp_folder.glob("CMv9 (*)/**/EA_.mdb"))
    copy = s.out / f"{label}.mdb"
    shutil.copyfile(source, copy)
    query = (
        "SELECT [TagID], [DeviceID], [TagName], [DataType], [MemoryType], [Address] "
        "FROM [Tag] WHERE [TagID] >= 10001"
    )
    return set(JetDatabase(copy).query(query).rows)


def import_screens(s: cr.Session, source: Path, tags: bool) -> list[str]:
    s.command(cd.IMPORT_PROJECT_DATA)
    s.file_dialog("import", "Open", source)
    window = s.settle("import", (), target=lambda w: w.title == TITLE and w.enabled)
    s.click("import", window, "Screen Data")
    if tags:
        s.click("import", window, "Tag Name Database")
    time.sleep(0.5)

    def handles() -> dict[int, cd.Control]:
        return {c.id: c for c in s.desktop.controls(window.hwnd) if c.visible}

    screens = s.desktop.list_box(handles()[SCREENS].hwnd)
    s.desktop.press(handles()[SELECT_ALL].hwnd)
    time.sleep(0.5)
    if not screens or not handles()[OK].enabled:
        raise cr.RunnerError("The dialog did not select the screens.")
    s.desktop.press(handles()[OK].hwnd)
    # The dialog stays open behind the box that reports the end of the import.
    s.settle(
        "import",
        (COMPLETED,),
        finished=lambda m: m.enabled,
        background=lambda w: w.hwnd == window.hwnd,
    )
    return screens[0]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--no-tags", action="store_true")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True)
    base, source = out / "base.cmpv", out / "source.cmpv"
    shutil.copyfile(args.base, base)
    shutil.copyfile(args.source, source)
    with cd.cmore_session("import screens") as (desktop, pid):
        s = cr.Session(desktop, pid, out, cr.Settings(timeout=25))
        s.start()
        s.open(base)
        before = user_tags(s, "before")
        print("Imported:", ", ".join(import_screens(s, source, not args.no_tags)))
        after = user_tags(s, "after")
        s.save_as(out / "merged.cmpv")
        s.close()
    print("Tags that the import changed or removed:", sorted(before - after) or "none")
    for tag in sorted(after - before):
        print("Added tag:", tag)


if __name__ == "__main__":
    main()
