"""Make the table of the settings of each EA9 object type from the installed editor.

    uv run python devtools/ea9_bindings.py dump     write devtools/ea9_settings.json
    uv run python devtools/ea9_bindings.py check    compare that file with the editor

``check`` exits with 1 if the file and the editor differ. Both commands exit with 2 if they could
not read the editor or the file. They need the EA9 editor 6.80 and refuse any other version. They
read the files in its folder, start no EA-PGM and change nothing there.

The table has these sources:

- ``EZCTL_FindProperty`` in ``EA<Kind>.dll`` lists the property IDs of an object type. This list
  says which settings exist.
- ``PPGLIB_Managed.dll`` names the constants of the IDs. An ID can have several names, or none.
  Its color picker and its Fill Effects picker have the numbers of the colors and the effects.
- ``Manage_PropertyList.dll`` builds the tree that the editor's Property List shows. Its nodes
  have the labels, choices and limits. Some settings have no node.
- ``image/Frame/frame.ini`` lists the choices of Frame Type.
- The sample projects of the editor show which IDs occur in a real file.

A setting has a row if any of these sources has its ID. ``in_dll`` and ``in_samples`` say whether
the DLL of the type and the samples have it. An object type whose DLL did not load is in
``not_loaded``, with the reason and a row for each ID that the samples have for it.

``value`` of a node says what kind of value the setting has:

- ``choice``: a number of the list in ``values``.
- ``on/off``: a bool.
- ``number``: a number from ``min`` to ``max``. ``range_type`` is the tag data type that has these
  limits. ``"limits": "tag"`` means that the editor sets the limits from the object's tag.
- ``text``: a text of at most ``max_length`` characters.
- ``tag``, ``picture``, ``sound``, ``recipe sheet`` and ``font``: the number or the name of such a
  thing. A user can add more of them.
- ``keypad``: the number of a keypad. ``keypad`` of the node says which of the editor's own keypads
  the setting accepts. It also accepts each user keypad of the project. The table does not have the
  numbers.
- ``color``: a color of the palette, from ``min`` to ``max``. If the node has ``no_fill``, the
  setting also accepts that number, and it means No Fill.
- ``fill effect``: a number of the list that ``list`` names. ``lists`` of the table has it.
- ``RGB color``: any Windows color.

A node has no ``value`` if the generator does not know its element class.

Nobody edits the table by hand. ``find_holes`` lists the gaps of one object type:

- a setting with no node, or one that the DLL does not name
- a value of an unknown kind
- a value with no choices and no limits, unless its kind is in ``FREE``
- a dialog whose settings the tree does not show
- a tree that stopped early

The tree belongs to an object that is not in a project and has no tag. The table has the choices
and limits that the tree starts with. The editor can change some of them later, such as the
largest number of buttons of a RadioButton. The same is true of ``index``:
a node such as a text of StepSwitch can move to another index when the user selects one.
"""

from __future__ import annotations

import argparse
import configparser
import contextlib
import ctypes
import json
import os
import subprocess
import sys
import traceback
from collections import defaultdict
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import cmore_desktop as cd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "spike" / "eap9"))

import eap9
from survey import flat

TABLE = HERE / "ea9_settings.json"
PROCESSES = 6  # The largest number of PowerShell processes at the same time.
TIME_LIMIT = 50.0  # Seconds for one PowerShell process.

# Bits 12 to 14 of a property ID are the type of its value, and bit 15 marks an array.
TYPES = {1: "bool", 2: "byte", 3: "int16", 4: "int32", 5: "double", 6: "string"}
PASSWORD = 5147  # The ID of the Password node.

# The kind of value that each element class of the Property List has. The docstring explains the
# kinds. A class that is not listed counts as unknown, also if it extends a listed one.
VALUES = {
    "Alignment": "choice",
    "Bitmap": "picture",
    "BitmapTextFontInfo": "font",
    "Bool": "on/off",
    "BoolCombo": "choice",
    "Color": "color",
    "DisplayFrameEx": "choice",
    "EmbeddedText": "text",
    "FontInfo": "font",
    "FontSize": "font",
    "IntCombo": "choice",
    "Keypad": "keypad",
    "LanguageText": "text",
    "MultiRecipeSheet": "recipe sheet",
    "Numeric": "number",
    "NumericSpin": "number",
    "ObjectStyle": "choice",
    "SoundFile": "sound",
    "Tag": "tag",
    "Text": "text",
    "TransparentColor": "RGB color",
}

# The kinds of value that need no choices and no limits. A user can add fonts, pictures, recipe
# sheets, sounds and tags, so the editor has no fixed list of them. A bool has two values, and an
# RGB color can be any Windows color. A value of any other kind is a gap until the table has its
# choices or limits.
FREE = {
    "font",
    "on/off",
    "picture",
    "recipe sheet",
    "RGB color",
    "sound",
    "tag",
}


def run_script(script: str, *args: str) -> tuple[list[str], str | None]:
    """Run a script of this folder in the 32-bit PowerShell.

    Return the lines that it printed, and why it failed, or None if it did not.
    """
    root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    shell = root / "SysWOW64" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    options = ["-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File"]
    try:
        done = subprocess.run(
            [str(shell), *options, str(HERE / script), *args],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=TIME_LIMIT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired:
        return [], f"no end after {TIME_LIMIT:.0f} s"
    lines = done.stdout.decode("utf-8").splitlines()
    if done.returncode:
        return lines, f"exit {done.returncode & 0xFFFFFFFF:#x}"
    return lines, None if lines else "no output"


@contextlib.contextmanager
def no_crash_dialogs() -> Generator[None]:
    """Keep Windows from showing a dialog when a child process crashes or cannot load a DLL."""
    kernel32 = ctypes.WinDLL("kernel32")
    # SEM_FAILCRITICALERRORS and SEM_NOGPFAULTERRORBOX. A child process inherits the mode.
    before = kernel32.SetErrorMode(0x1 | 0x2)
    kernel32.SetErrorMode(before | 0x1 | 0x2)
    try:
        yield
    finally:
        kernel32.SetErrorMode(before)


def read_ids(dll: Path) -> list[int] | str:
    """Return the property IDs that *dll* names, or why there are none."""
    lines, failure = run_script("ea9_native.ps1", str(dll))
    return failure or json.loads(lines[0]) or "an empty list"


def read_library(folder: Path) -> tuple[dict[int, list[str]], dict[str, Any]]:
    """Read PPGLIB_Managed.dll.

    Return the names of each property ID, without the prefix of the constants, and the palette. The
    palette has the first and the last color, the number for No Fill and the fill effects.
    """
    lines, failure = run_script("ea9_managed.ps1", str(folder))
    if failure:
        raise RuntimeError(f"Could not read PPGLIB_Managed.dll: {failure}")
    names = defaultdict(list)
    for name, number in json.loads(lines[0]):
        names[number].append(name.removeprefix("DISPID_").removeprefix("EZ_"))
    found = json.loads(lines[1])
    colors, no_fill, effects = found["colors"], found["no_fill"], found["effects"]
    if not colors or colors != list(range(colors[0], colors[-1] + 1)):
        raise RuntimeError(f"The colors of the editor are not one range: {colors}")
    # PowerShell reads a property that is missing as null, and null as the number 0.
    if not all(label for _, label in effects) or len(dict(effects)) != len(effects):
        raise RuntimeError(f"A fill effect has no label, or two have one number: {effects}")
    if len(no_fill) != 1 or not effects:
        raise RuntimeError(f"No number for No Fill, or no fill effects: {found}")
    palette = {
        "min": colors[0],
        "max": colors[-1],
        "no_fill": no_fill[0],
        "effects": {str(number): label for number, label in effects},
    }
    return {number: sorted(texts) for number, texts in names.items()}, palette


def read_tree(folder: Path, kind: str, *options: str) -> dict[str, Any]:
    """Return the class, the nodes and the stop of the Property List tree of *kind*.

    If the process fails, ``stopped`` says how, and the class is None unless the process printed
    it first.
    """
    lines, failure = run_script("ea9_managed.ps1", str(folder), kind, *options)
    tree = {"class": json.loads(lines[0]) if lines else None, "stopped": failure, "nodes": []}
    if failure is None:
        tree |= json.loads(lines[1])
    return tree


def read_trees(folder: Path, kind: str) -> list[dict[str, Any]]:
    """Return the tree of *kind*, and a second one if the first stopped at the password group.

    The names of the password groups come from the open project. With no project, the first tree
    stops just after its Password node. The second tree leaves that group out.
    """
    trees = [read_tree(folder, kind)]
    if stopped_at_password(trees[0]):
        trees.append(read_tree(folder, kind, "-NoPassword"))
    return trees


def stopped_at_password(tree: dict[str, Any]) -> bool:
    nodes = tree["nodes"]
    return bool(tree["stopped"] and nodes and nodes[-1]["id"] == PASSWORD)


def read_samples(folder: Path) -> dict[str, set[int]]:
    """Return the property IDs that the objects of each type have in the sample projects."""
    used = defaultdict(set)
    for path in sorted(folder.glob("*.eap9")):
        for record in eap9.split(path.read_bytes())[1]:
            for obj in flat(eap9.read_screen(record).objects):
                used[obj.kind].update(number for number, _ in eap9.read_properties(obj.props))
    if not used:
        raise RuntimeError(f"{folder} has no sample projects.")
    return dict(used)


def read_frames(ini: Path) -> dict[str, str]:
    """Return the number and the label of each choice of Frame Type, in the editor's order.

    A line of the section reads ``number=position,label,picture,group``. The result is empty if
    the file or the section is missing, and then Frame Type has no choices in the table.
    """
    parser = configparser.RawConfigParser(allow_no_value=True, strict=False)
    # Another section of the file has text in an unknown encoding.
    parser.read(ini, encoding="latin-1")
    if not parser.has_section("FrameDefine"):
        return {}
    found = []
    for number, text in parser.items("FrameDefine"):
        parts = (text or "").split(",")
        if number.isdigit() and len(parts) >= 4 and parts[0].isdigit():
            found.append((int(parts[0]), number, parts[1]))
    return {number: label for _, number, label in sorted(found)}


def make_row(
    number: int,
    names: dict[int, list[str]],
    nodes: list[dict[str, Any]],
    *,
    in_dll: bool,
    in_samples: bool,
) -> dict[str, Any]:
    return {
        "id": number,
        "names": names.get(number, []),
        "type": TYPES[number >> 12 & 7],
        "array": bool(number >> 15),
        "in_dll": in_dll,
        "in_samples": in_samples,
        "nodes": sorted(nodes, key=lambda n: (n["path"], n["index"], n["element"])),
    }


def find_value(number: int, element: str) -> str | None:
    """Return the kind of value of a setting with an *element* node, or None if it is unknown."""
    # The editor has check boxes for some int16 IDs. The tree does not say which numbers they write.
    if element == "Bool" and TYPES[number >> 12 & 7] != "bool":
        return None
    return VALUES.get(element)


def make_kind(
    ids: list[int],
    trees: list[dict[str, Any]],
    names: dict[int, list[str]],
    used: set[int],
    known: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Return the table entry of one object type.

    *ids* come from the type's DLL, *trees* from ``read_trees`` and *used* from the samples. The
    entry has a row for every ID that the DLL, a tree or a sample has. *known* maps an element
    class to the choices or limits that all its nodes have. Its key ``effect`` is for the effect
    of a color.
    """
    nodes: dict[int, list[dict[str, Any]]] = defaultdict(list)
    dialogs = set()
    for tree in trees:
        for found in tree["nodes"]:
            node = dict(found)
            number, effect = node.pop("id"), node.pop("effect", 0)
            if node.pop("dialog", False) and not number:
                dialogs.add(node["path"])
            if "values" in node:
                node["values"] = {str(value): text for value, text in node["values"]}
            no_fill = node.pop("no_fill", False)
            node |= known.get(node["element"], {})
            if not no_fill:
                node.pop("no_fill", None)
            if number and (value := find_value(number, node["element"])):
                node["value"] = value
            if number and node not in nodes[number]:
                nodes[number].append(node)
            if effect:
                node = {key: node[key] for key in ("path", "index", "element")}
                node |= {"role": "effect", "value": "fill effect", **known.get("effect", {})}
                if node not in nodes[effect]:
                    nodes[effect].append(node)
    settings = [
        make_row(
            number,
            names,
            nodes.get(number, []),
            in_dll=number in ids,
            in_samples=number in used,
        )
        for number in sorted({*ids, *used, *(n for n, found in nodes.items() if found)})
    ]
    return {
        "class": trees[0]["class"],
        # The second tree has everything but the password group, whose ID then has no node.
        "tree_stopped": trees[-1]["stopped"],
        "dialogs": sorted(dialogs),
        "settings": settings,
    }


def build_table(exe: Path = cd.EA9.exe) -> dict[str, Any]:
    """Read the installed editor and return the table.

    Raise VersionError unless *exe* is the EA-PGM.exe of version 6.80.
    """
    version = cd.read_file_version(exe)
    cd.check_version(exe, version, cd.EA9)
    assert version is not None
    folder = exe.parent
    kinds = sorted(path.stem.removeprefix("EA") for path in folder.glob("EA[A-Z]*.dll"))
    samples = read_samples(folder / "Project")
    frames = read_frames(folder / "image" / "Frame" / "frame.ini")
    with no_crash_dialogs(), ThreadPoolExecutor(PROCESSES) as pool:
        library = pool.submit(read_library, folder)
        lists: dict[str, list[int]] = {}
        not_loaded = {kind: "no DLL" for kind in samples if kind not in kinds}
        answers = pool.map(read_ids, [folder / f"EA{kind}.dll" for kind in kinds])
        for kind, answer in zip(kinds, answers, strict=True):
            if isinstance(answer, str):
                not_loaded[kind] = answer
            else:
                lists[kind] = answer
        trees = pool.map(lambda kind: read_trees(folder, kind), lists)
        names, palette = library.result()
        effects = palette.pop("effects")
        known = {
            "DisplayFrameEx": {"values": frames},
            "Color": palette,
            "effect": {"list": "fill effects"},
        }
        entries = {
            kind: make_kind(ids, found, names, samples.get(kind, set()), known)
            for (kind, ids), found in zip(lists.items(), trees, strict=True)
        }
    return {
        "editor": ".".join(map(str, version)),
        "lists": {"fill effects": effects},
        "kinds": entries,
        "not_loaded": {
            kind: {
                "reason": reason,
                "settings": [
                    make_row(number, names, [], in_dll=False, in_samples=True)
                    for number in sorted(samples.get(kind, ()))
                ],
            }
            for kind, reason in sorted(not_loaded.items())
        },
    }


def format_table(table: dict[str, Any]) -> str:
    """Return the JSON text of *table*, with each setting on a line of its own."""

    def dump(value: object) -> str:
        return json.dumps(value, ensure_ascii=False)

    kinds = []
    for kind, entry in table["kinds"].items():
        fields = [f"   {dump(k)}: {dump(v)}" for k, v in entry.items() if k != "settings"]
        rows = ",\n".join(f"    {dump(row)}" for row in entry["settings"])
        fields.append(f'   "settings": [\n{rows}\n   ]')
        kinds.append(f"  {dump(kind)}: {{\n" + ",\n".join(fields) + "\n  }")
    missing = ",\n".join(f"  {dump(k)}: {dump(v)}" for k, v in table["not_loaded"].items())
    return (
        f'{{\n "editor": {dump(table["editor"])},\n "lists": {dump(table["lists"])},\n'
        ' "kinds": {\n' + ",\n".join(kinds) + f'\n }},\n "not_loaded": {{\n{missing}\n }}\n}}\n'
    )


def find_holes(entry: dict[str, Any]) -> list[str]:
    """Return a text for each thing that the table entry of one object type does not know."""
    holes = [f"dialog: {path}" for path in entry["dialogs"]]
    if entry["tree_stopped"]:
        holes.append(f"tree stopped: {entry['tree_stopped']}")
    for row in entry["settings"]:
        if not row["in_dll"]:
            holes.append(f"not in the DLL: {row['id']}")
        if not row["nodes"]:
            holes.append(f"no node: {row['id']}")
        for node in row["nodes"]:
            value, where = node.get("value"), f"{row['id']} {node['path']}"
            if value is None:
                holes.append(f"unknown kind of value: {where} ({node['element']})")
            elif value not in FREE and not (
                node.get("values")
                or node.get("list")
                or node.get("max_length")
                or {"min", "max"} <= set(node)
            ):
                missing = "choices" if value in ("choice", "keypad") else "limits"
                holes.append(f"no {missing}: {where}")
    return holes


def compare_tables(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    """Return a line for each part that differs between two tables."""
    lines = [f"{key} differs" for key in ("editor", "lists", "not_loaded") if old[key] != new[key]]
    for kind in sorted({*old["kinds"], *new["kinds"]}):
        a, b = old["kinds"].get(kind), new["kinds"].get(kind)
        if a is None or b is None:
            lines.append(f"{kind} is only in the {'editor' if a is None else 'file'}")
            continue
        lines += [
            f"{kind}: {key} differs"
            for key in ("class", "tree_stopped", "dialogs")
            if a[key] != b[key]
        ]
        rows = [{row["id"]: row for row in entry["settings"]} for entry in (a, b)]
        changed = [n for n in sorted({*rows[0], *rows[1]}) if rows[0].get(n) != rows[1].get(n)]
        if changed:
            lines.append(f"{kind}: settings {', '.join(map(str, changed))} differ")
    return lines


def main(argv: list[str] | None = None) -> int:
    assert __doc__ is not None
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["dump", "check"])
    command = parser.parse_args(argv).command
    try:
        old = json.loads(TABLE.read_text(encoding="utf-8")) if command == "check" else None
        table = build_table()
    except cd.VersionError as error:
        print(error, file=sys.stderr)
        return 2
    except Exception:
        # Python would exit with 1, which means here that the table and the editor differ.
        traceback.print_exc()
        return 2
    if old is None:
        TABLE.write_text(format_table(table), encoding="utf-8", newline="\n")
        for kind, entry in table["kinds"].items():
            rows = entry["settings"]
            shown = sum(bool(row["nodes"]) for row in rows)
            stop = f", tree stopped: {entry['tree_stopped']}" if entry["tree_stopped"] else ""
            print(f"{kind}: {len(rows)} settings, {shown} with a node{stop}")
        for kind, entry in table["not_loaded"].items():
            print(f"{kind}: not loaded, {entry['reason']}, {len(entry['settings'])} sample IDs")
        return 0
    differences = compare_tables(old, table)
    print("\n".join(differences) or f"{TABLE.name} equals the installed editor.")
    return 1 if differences else 0


if __name__ == "__main__":
    sys.exit(main())
