"""Import every screen of a CM5 project into a copy of another one, on the hidden desktop.

uv run python devtools/import_screens.py BASE.cmpv SOURCE.cmpv --out DIR [--no-tags]

The script uses File > Import > Project Data of C-more 9.03. It ticks Tag Name Database unless you
give --no-tags. It saves DIR/merged.cmpv and then checks that the project gained one screen file for
each screen of SOURCE. If it did not, the script stops with an error and writes no result.json.
DIR/result.json lists the screens, the user tags that the import added, and the user tags that it
changed or removed.
"""

from __future__ import annotations

import argparse
import json
import shutil
import time
from pathlib import Path

import cmore_desktop as cd
import cmore_runner as cr

from pycmore.live._jet import JetDatabase

TITLE = "Import Project Data"
OK, SCREENS, SELECT_ALL = 1, 1308, 1225  # Control ids in the dialog.
# The progress window of the import. On a busy computer it stays up for longer than the grace time.
IMPORTING = cr.Prompt("Import progress", "Project Import...", None, exact=True)


def working_files(s: cr.Session, name: str) -> list[Path]:
    """Return the files with the pattern *name* in EA-PGM's working folder."""
    assert s.desktop.temp_folder is not None  # `cmore_session` made it.
    return list(s.desktop.temp_folder.glob(f"CMv9 (*)/**/{name}"))


def user_tags(s: cr.Session, label: str) -> set[tuple]:
    """Return the user tags in EA-PGM's working database. Read a copy of it."""
    source = working_files(s, "EA_.mdb")[0]
    copy = s.out / f"{label}.mdb"
    shutil.copyfile(source, copy)
    query = (
        "SELECT [TagID], [DeviceID], [TagName], [DataType], [MemoryType], [Address] "
        "FROM [Tag] WHERE [TagID] >= 10001"
    )
    return set(JetDatabase(copy).query(query).rows)


def screen_files(s: cr.Session) -> set[str]:
    """Return the names of the screen files in EA-PGM's working folder.

    EA-PGM writes the file of an imported screen when it saves the project.
    """
    return {path.name for path in working_files(s, "Scr*.kescr")}


def import_screens(
    s: cr.Session, source: Path, tags: bool, *, leave_out: str | None = None
) -> list[str]:
    """Import every screen of *source* but *leave_out*, and return their names as the dialog lists them.

    *leave_out* is such a name, for example ``"0001 - Main"``.
    This also works in the EA9 editor, with an `.eap9` file.
    """
    s.command(cd.IMPORT_PROJECT_DATA)
    s.file_dialog("import", "Open", source)
    window = s.settle("import", (), target=lambda w: w.title == TITLE and w.enabled)
    # C-more reports a completed import also when it loses the addresses of the tags. So read
    # both options back.
    s.set_check("import", window, "Screen Data", True)
    s.set_check("import", window, "Tag Name Database", tags)
    time.sleep(0.5)

    def handles() -> dict[int, cd.Control]:
        return {c.id: c for c in s.desktop.controls(window.hwnd) if c.visible}

    listed = s.desktop.list_box(handles()[SCREENS].hwnd)
    if listed is None or not listed[0]:
        raise cr.RunnerError("The dialog lists no screens.")
    names = [name for name in listed[0] if name != leave_out]
    if leave_out is None:
        s.desktop.press(handles()[SELECT_ALL].hwnd)
    elif names == listed[0]:
        raise cr.RunnerError(f"The dialog does not list {leave_out!r}. It lists {names}.")
    elif not all(s.desktop.select_in_list(handles()[SCREENS].hwnd, name) for name in names):
        raise cr.RunnerError("The dialog did not select every screen.")
    time.sleep(0.5)
    if not handles()[OK].enabled:
        raise cr.RunnerError("OK stays disabled after the script selected the screens.")
    s.desktop.press(handles()[OK].hwnd)
    # The dialog stays open behind the box that reports the end of the import. That box has the title of
    # the program.
    title = s.editor.open_title
    completed = cr.Prompt("Import completed", title, "OK", exact=True, text="Import Completed.")
    s.settle(
        "import",
        (completed, IMPORTING),
        finished=lambda m: m.enabled,
        background=lambda w: w.hwnd == window.hwnd,
    )
    return names


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--no-tags", action="store_true")
    args = parser.parse_args()
    for project in (args.base, args.source):
        if project.suffix.lower() != ".cmpv" or not project.is_file():
            parser.error(f"{project} is not a .cmpv file.")
    out = args.out.resolve()
    out.mkdir(parents=True)
    base, source = out / "base.cmpv", out / "source.cmpv"
    shutil.copyfile(args.base, base)
    shutil.copyfile(args.source, source)
    result = {
        "git": cr.git_state(),
        "tag_name_database": not args.no_tags,
        "base": cr.sha256(base),
        "source": cr.sha256(source),
    }
    with cd.cmore_session("import screens") as (desktop, pid):
        result["ea_pgm"] = desktop.file_version(cd.CM5.exe)
        s = cr.Session(desktop, pid, out, cr.Settings())
        s.start()
        s.open(base)
        files = screen_files(s)
        before = user_tags(s, "before")
        result["screens"] = import_screens(s, source, not args.no_tags)
        after = user_tags(s, "after")
        s.save_as(out / "merged.cmpv")
        added = screen_files(s) - files
        if len(added) != len(result["screens"]):
            raise cr.RunnerError(
                f"SOURCE has {len(result['screens'])} screens. The project gained {len(added)}."
            )
        s.close()
    result["tags_added"] = sorted(after - before)
    result["tags_changed_or_removed"] = sorted(before - after)
    text = json.dumps(result, indent=1)
    (out / "result.json").write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
