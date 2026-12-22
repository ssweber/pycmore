"""Make the base project for C-more Micro projects that Python writes.

    uv run python spike/micro/new_project.py blank --out tmp/micro
    uv run python devtools/micro_base.py tmp/micro/blank.mgp

The first command makes a blank project for an EA3-T4CL (landscape) and a CLICK on the serial port
in the hidden EA1-PGM 4.51. The second one compresses that file as
`src/pycmore/ea9/base_ea3_t4cl.mgp.gz`. It changes no byte of it, and it starts no program.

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

BASE = Path(__file__).resolve().parents[1] / "src" / "pycmore" / "ea9" / "base_ea3_t4cl.mgp.gz"
VERSION = "4.51"
PANEL_AT, PANEL = 60, 20  # The EA3-T4CL in landscape, from HMIType.ini of EA1-PGM.
CLICK_SERIAL = 107
# After the fonts: one screen with the number 1, and one protocol.
LISTS = struct.pack("<4H", 1, 1, 1, CLICK_SERIAL)


def check_base(data: bytes, names: Iterable[str] = ()) -> None:
    """Raise `ValueError` unless *data* is a blank project that names nobody.

    *names* are names that the file must not hold, such as those of the user and the computer.
    """
    project = parse_project(data, MICRO)
    first = project.sections[0]
    assert first is not None  # parse_project checked it.
    fonts, at = _read_list(first)
    version = version_text(struct.unpack_from("<H", first, 10)[0])
    numbers = [screen.number for screen in project.screens]
    for what, found, wanted in (
        ("version", version, VERSION),
        ("panel type", struct.unpack_from("<H", first, PANEL_AT)[0], PANEL),
        ("lists of screens and protocols", first[at : at + len(LISTS)], LISTS),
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
    parser.add_argument("--out", type=Path, default=BASE, help="the file to write")
    args = parser.parse_args(argv)
    names = {os.environ.get(name, "") for name in ("USERNAME", "COMPUTERNAME", "USERDOMAIN")}
    data = args.blank.read_bytes()
    check_base(data, sorted(names | {Path.home().name}))
    # The time in the gzip header is 0, so the same project gives the same file.
    args.out.write_bytes(gzip.compress(data, 9, mtime=0))
    print(f"Wrote {args.out.name}: {len(data)} bytes, {args.out.stat().st_size} compressed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
