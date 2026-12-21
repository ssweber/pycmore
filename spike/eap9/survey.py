"""Check eap9.py against the sample projects of the installed EA9 editor, and count what they hold.

uv run python spike/eap9/survey.py [FOLDER]
"""

from __future__ import annotations

import sys
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

import eap9

SAMPLES = Path(r"C:\Program Files (x86)\AutomationDirect\C-more_EA9_V6\Project")


def flat(objects: tuple[eap9.Object, ...]) -> Iterator[eap9.Object]:
    for obj in objects:
        yield obj
        yield from flat(obj.children or ())


def main(folder: Path) -> None:
    kinds: Counter[str] = Counter()
    ids: Counter[int] = Counter()
    files = sorted(folder.glob("*.eap9"))
    for path in files:
        data = path.read_bytes()
        sections, records = eap9.split(data)
        screens = [eap9.read_screen(record) for record in records]
        if eap9.join(sections, [eap9.write_screen(screen) for screen in screens]) != data:
            raise SystemExit(f"{path.name} does not rebuild.")
        for screen in screens:
            for obj in flat(screen.objects):
                kinds[obj.kind] += 1
                ids.update(word for word, _ in eap9.read_properties(obj.props))
    print(f"{len(files)} files rebuild byte for byte.")
    print(f"{sum(kinds.values())} objects of {len(kinds)} types.")
    print(f"{len(ids)} property IDs with {len({i & 0xFFF for i in ids})} keys.")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else SAMPLES)
