"""Show whose box "Disable Exponent Notation" holds after an import of screens: that of the file or of the project.

    python spike/exponent/imported.py 9.03|6.80 OUT

The script makes a project with one screen and a file with another one, each with and without the box. For each of the
four pairs, it imports the file into the project, saves the result and reads the display of the file in the simulator.
OUT gets `result.json` and the pictures. In C-more 9.03, C-more first converts both to `.cmpv`, as `convert-screens` does.
"""

from __future__ import annotations

import json
import sys
import warnings
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "devtools"), str(Path(__file__).parent)]

import cmore_simulator as cs  # noqa: E402
from box import BIT, BYTE, is_set, set_box  # noqa: E402
from import_screens import import_screens  # noqa: E402

from pycmore import screens as sc  # noqa: E402
from pycmore.tags import Tag, TagDataType  # noqa: E402
from tests import value_matrix as vm  # noqa: E402

VALUES = {"A": 0.02, "B": -0.004, "C": 1e20, "D": 12.7}
TAGS = [Tag("F", TagDataType.FLOATING_PT_32)]


def build(program: str, *, own: bool) -> tuple[Any, ...]:
    """Return the screen of the project (*own*), or those of the file."""
    plain: Any = {"title_bar": False, "padding": 0, "gap": 0}
    size, style = vm.PANELS[program], sc.Style(frame="simple", font=vm.FONTS[program])
    with warnings.catch_warnings(), sc.Panel(size, sc.PLANT_LIGHT, tags=TAGS) as hmi:
        warnings.simplefilter("ignore")
        if not own:
            with sc.Screen(2, vm.CALIBRATION, **plain):
                vm.calibration(program)
        with sc.Screen(1 if own else 3, "Own" if own else "File", **plain):
            for n, (name, value) in enumerate(VALUES.items()):
                sc.recipe_button(name, values={"F": value}, at=(2 + 60 * n, 2, 50, 26))
            sc.numeric_display("", tag="F", name="d", decimals=1, style=style, at=(2, 40, 230, 28))
    return hmi.screens


def folder_box(session: Any) -> dict[str, Any]:
    """Return what the `.atr` file in the working folder of the editor says, if C-more did not encrypt it."""
    names = {p.name for p in session.desktop.temp_folder.glob("*/**/*") if p.is_file()}
    found: dict[str, Any] = {"files": sorted(names)}
    for path in session.desktop.temp_folder.glob("*/**/*.atr"):
        data = path.read_bytes()
        plain = data.startswith(b"EA-ATR")
        said = bool(data[BYTE] & BIT) if plain else f"not plain: {data[:8]!r}"
        found[path.name] = said
    return found


def run(program: str, out: Path, *, project_box: bool, file_box: bool) -> dict[str, Any]:
    out.mkdir(parents=True)
    result: dict[str, Any] = {"project": project_box, "file": file_box}
    paths = {}
    for name, box in (("project", project_box), ("file", file_box)):
        paths[name] = out / f"{name}.eap9"
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            sc.write_ea9(paths[name], build(program, own=name == "project"), TAGS)
        set_box(paths[name], box)

    def opened(session: Any) -> None:
        check = session.set_check

        def logged(step: str, window: Any, text: str, on: bool) -> Any:
            if step == "import":
                controls = session.desktop.controls(window.hwnd)
                result["dialog"] = [c.text for c in controls if c.visible and c.text]
            return check(step, window, text, on)

        session.set_check = logged
        ready = dict(paths)
        if program == vm.CM5:
            for name, path in paths.items():
                session.open(path)
                result[f"{name} opened"] = folder_box(session)
                ready[name] = out / f"{name}.cmpv"
                session.save_as(ready[name])
                session.close()
        session.open(ready["project"])
        result["before"] = folder_box(session)
        import_screens(session, ready["file"], True)
        result["after"] = folder_box(session)
        saved = out / f"merged{ready['project'].suffix}"
        session.save_as(saved)
        result["saved"] = is_set(saved) if program == vm.EA9 else folder_box(session)

    screens = (*build(program, own=True), *build(program, own=False))
    with cs.simulate(opened, screens, TAGS, out, program=vm.PROGRAMS[program]) as sim:
        sim.open(2)
        reader = vm.Reader(sim.settle())
        for screen in (1, 3):
            sim.open(screen)
            (obj,) = [o for o in sim.screens[screen].objects if getattr(o, "name", "") == "d"]
            for letter, value in VALUES.items():
                sim.press(letter)
                sim.settle()
                picture = sim.picture(f"{screen}_{letter}")
                shown = reader.read(picture, vm.inside(obj, program))
                result.setdefault(f"screen {screen}", {})[f"{value:g}"] = shown
    return result


def main() -> None:
    program, out = sys.argv[1], Path(sys.argv[2]).resolve()
    results = []
    for project_box in (False, True):
        for file_box in (False, True):
            folder = out / f"project_{project_box}_file_{file_box}".lower()
            results.append(run(program, folder, project_box=project_box, file_box=file_box))
            print(json.dumps(results[-1]), flush=True)
            (out / "result.json").write_text(json.dumps(results, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
