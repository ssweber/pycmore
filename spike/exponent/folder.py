"""Compare the plain files in the working folder of an open project with and without "Disable Exponent Notation".

    python spike/exponent/folder.py 9.03|6.80 OUT

The script opens a file without the box and one with it, and reads each `.ini` and `.atr` file after the project is open
and again after Save Project As. It prints the files that differ.
"""

from __future__ import annotations

import sys
import warnings
from pathlib import Path
from typing import Any
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "devtools"), str(Path(__file__).parent)]

import cmore_runner as cr  # noqa: E402
import cmore_simulator as cs  # noqa: E402
from box import set_box  # noqa: E402
from imported import TAGS, build  # noqa: E402

from pycmore import screens as sc  # noqa: E402
from tests import value_matrix as vm  # noqa: E402


def files(session: Any) -> dict[str, bytes]:
    found = session.desktop.temp_folder.glob("*/**/*")
    return {p.name: p.read_bytes() for p in found if p.suffix.lower() in (".ini", ".atr")}


def main() -> None:
    program, out = sys.argv[1], Path(sys.argv[2]).resolve()
    out.mkdir(parents=True)
    editor, seen = vm.PROGRAMS[program], {}
    with patch.dict("os.environ", editor.environment), cs.started_editor(editor, {}) as (desk, pid):
        session = cr.Session(desk, pid, out, cr.Settings(), False, editor.editor)
        session.start()
        for box in (False, True):
            path = out / f"{'on' if box else 'off'}.eap9"
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                sc.write_ea9(path, build(program, own=True), TAGS)
            set_box(path, box)
            session.open(path)
            opened = files(session)
            session.save_as(out / f"saved {path.stem}{'.cmpv' if program == vm.CM5 else '.eap9'}")
            seen[box] = opened, files(session)
            session.close()
    for when, off, on in zip(("opened", "saved"), seen[False], seen[True], strict=True):
        print(when, sorted(off), sorted(on))
        for name in sorted(off.keys() & on.keys()):
            if off[name] != on[name]:
                if off[name].startswith(b"EA-"):
                    pairs = enumerate(zip(off[name], on[name], strict=True))
                    print(" ", name, [(n, a, b) for n, (a, b) in pairs if a != b])
                    continue
                print(
                    " ",
                    name,
                    [
                        (a, b)
                        for a, b in zip(off[name].splitlines(), on[name].splitlines(), strict=False)
                        if a != b
                    ],
                )


if __name__ == "__main__":
    main()
