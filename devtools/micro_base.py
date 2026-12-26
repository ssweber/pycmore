"""Make the base project for C-more Micro projects that Python writes.

    uv run python devtools/micro_new_project.py blank --out tmp/micro
    uv run python devtools/micro_base.py tmp/micro/blank.mgp

The first command makes a blank project for an EA3-T4CL (landscape) and a CLICK on the serial port
in the hidden EA1-PGM 4.51. The second one compresses that file as
`src/pycmore/ea9/base_ea3_t4cl.mgp.gz`. It changes no byte of it, and it starts no program.

For a CLICK on Ethernet, pass `--plc "AutomationDirect CLICK Ethernet"` to the first command and
`--click ethernet` to the second. The file is then `base_ea3_t4cl_ethernet.mgp.gz`.

It refuses a file that is not such a blank project. It also refuses a file that names the user,
the computer or a user's folder. The base for `.eap9` files needs more work in
`devtools/ea9_base.py`, because pycmore cannot write the version that the EA9 editor saves, and
because that editor stores a folder of the user.
"""

from __future__ import annotations

import argparse
import gzip
import os
import struct
import sys
from collections.abc import Iterable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ea9_base import private_texts  # noqa: E402

from pycmore.ea9._container import MICRO, version_text  # noqa: E402
from pycmore.ea9._fonts import _read_list  # noqa: E402
from pycmore.ea9._records import format_project, parse_project  # noqa: E402
from pycmore.ea9.micro import _BASES  # noqa: E402
from pycmore.tags import KINDS  # noqa: E402

FOLDER = Path(__file__).resolve().parents[1] / "src" / "pycmore" / "ea9"
BASE = FOLDER / _BASES[KINDS["click serial"]]
VERSION = "4.51"
PANEL_AT, PANEL = 60, 20  # The EA3-T4CL in landscape, from HMIType.ini of EA1-PGM.


def check_base(data: bytes, names: Iterable[str] = (), click: str = "click serial") -> None:
    """Raise `ValueError` unless *data* is a blank project that names nobody.

    *names* are names that the file must not hold, such as those of the user and the computer. *click*
    is the kind of its CLICK, as `pycmore.Device` accepts it.
    """
    # After the fonts: one screen with the number 1, and one protocol.
    lists = struct.pack("<4H", 1, 1, 1, KINDS[click])
    project = parse_project(data, MICRO)
    first = project.sections[0]
    assert first is not None  # parse_project checked it.
    fonts, at = _read_list(first)
    version = version_text(struct.unpack_from("<H", first, 10)[0])
    numbers = [screen.number for screen in project.screens]
    for what, found, wanted in (
        ("version", version, VERSION),
        ("panel type", struct.unpack_from("<H", first, PANEL_AT)[0], PANEL),
        ("lists of screens and protocols", first[at : at + len(lists)], lists),
        ("screen numbers", numbers, [1]),
        ("objects", [obj.name for screen in project.screens for obj in screen.objects], []),
        ("fonts", fonts, []),
    ):
        if found != wanted:
            raise ValueError(
                f"This is not the blank project that is expected: {what} {found!r}, not {wanted!r}."
            )
    if private := private_texts(data, names):
        raise ValueError(f"The base project would hold these private texts: {private}.")
    assert format_project(project, MICRO) == data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Make the base for C-more Micro projects.")
    parser.add_argument("blank", type=Path, help="a blank project that EA1-PGM 4.51 saved")
    parser.add_argument("--click", choices=KINDS, default="click serial", help="its PLC")
    parser.add_argument("--out", type=Path, help="the file to write, if not the one of the package")
    args = parser.parse_args(argv)
    names = {os.environ.get(name, "") for name in ("USERNAME", "COMPUTERNAME", "USERDOMAIN")}
    data = args.blank.read_bytes()
    check_base(data, sorted(names | {Path.home().name}), args.click)
    out = args.out or FOLDER / _BASES[KINDS[args.click]]
    # The time in the gzip header is 0, so the same project gives the same file.
    out.write_bytes(gzip.compress(data, 9, mtime=0))
    print(f"Wrote {out.name}: {len(data)} bytes, {out.stat().st_size} compressed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
