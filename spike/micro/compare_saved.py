"""Compare the project that EA1-PGM saved after a step with two that it saved without one.

    uv run python spike/micro/compare_saved.py CONTROL.mgp CONTROL2.mgp AFTER.mgp...

It prints what `read_micro` reads differently, and for each section and then each screen of the file the offsets that differ
from CONTROL.mgp and do not differ between the two controls. It opens no program.
"""

from __future__ import annotations

import sys
from pathlib import Path

from pycmore.ea9._container import MICRO, parse_container
from pycmore.ea9.micro import read_micro

FIELDS = ("panel", "click", "screens", "tags", "messages", "alarms", "losses", "model")


def sections(path: Path) -> list[bytes]:
    held = parse_container(path.read_bytes(), MICRO)
    return [part or b"" for part in (*held.sections, *held.screens)]


def differing(first: bytes, second: bytes) -> set[int]:
    return {i for i, (a, b) in enumerate(zip(first, second, strict=False)) if a != b}


def main() -> None:
    control, second, *others = map(Path, sys.argv[1:])
    base, held = sections(control), read_micro(control)
    noise = [differing(a, b) for a, b in zip(base, sections(second), strict=True)]
    for path in others:
        read = read_micro(path)
        print(path.name, "read differently:", [f for f in FIELDS if getattr(read, f) != getattr(held, f)])
        print(f"  alarms: {len(read.alarms)}, messages: {len(read.messages)}, panel: {read.panel}")
        for number, (a, b) in enumerate(zip(base, sections(path), strict=True)):
            found = sorted(differing(a, b) - noise[number])
            if found or len(a) != len(b):
                print(f"  section {number}: {len(a)} -> {len(b)} bytes, {len(found)} differ: {found[:40]}")


if __name__ == "__main__":
    main()
