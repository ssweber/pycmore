"""Compare the screens that the EA9 editor imported with those that pycmore wrote.

    uv run python spike/ea9_import/compare.py WRITTEN.eap9 SAVED.eap9 [--before EARLIER.eap9] [--charsets] [--numbers]

It starts no program, but needs Windows for the tags. It pairs the screens by their titles and the objects by their
place in the list. With --before it leaves out the screens whose numbers EARLIER has already, so that it finds those of
the last import. A field that the editor left out counts as its default. It prints a line for each kind of
difference, and how many objects of each type arrived the same. With --numbers it prints the number of each screen.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter, defaultdict
from collections.abc import Iterator
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from pycmore.ea9 import _fonts
from pycmore.ea9._ea9_defaults import _default
from pycmore.ea9._object import get_field
from pycmore.screens import read_ea9


def differences(old: Any, new: Any) -> Iterator[tuple[str, object, object]]:
    if type(old) is not type(new):
        yield "type", type(old).__name__, type(new).__name__
        return
    for name in ("name", "rect", "extra", "recipes", "kind", "properties"):
        if getattr(old, name, None) != getattr(new, name, None):
            yield name, getattr(old, name, None), getattr(new, name, None)
    for prop in getattr(old, "SETTINGS", ()):
        was, now = (
            _default(type(o), prop.path) if v is None else v
            for o, v in ((old, get_field(old, prop.path)), (new, get_field(new, prop.path)))
        )
        if was != now:
            yield prop.path, was, now
    lost = [u for u in new.unread if u not in old.unread and not u.no_effect]
    if lost:
        yield "unread", None, lost


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("written", type=Path)
    parser.add_argument("saved", type=Path)
    parser.add_argument("--before", type=Path)
    parser.add_argument("--charsets", action="store_true")
    parser.add_argument("--numbers", action="store_true")
    args = parser.parse_args()
    if args.charsets:
        entry = _fonts._Entry
        _fonts._Entry = lambda *a: entry(*a[:2], 0 if a[2] == 1 else a[2], *a[3:])
    old, new = read_ea9(args.written), read_ea9(args.saved)
    print("panel", old.panel, "->", new.panel)
    titles = defaultdict(list)
    earlier = {page.number for page in read_ea9(args.before).screens} if args.before else set()
    for page in new.screens:
        if page.number not in earlier:
            titles[page.title].append(page)
    if args.numbers:
        print("numbers", [(p.number, p.title, len(p.objects)) for p in new.screens])
    same: Counter[str] = Counter()
    changed: dict[tuple[str, str], list[tuple[str, object, object]]] = defaultdict(list)
    for page in old.screens:
        if not titles[page.title]:
            print("SCREEN", page.number, page.title, "is missing")
            continue
        # Two screens can have one title. The editor keeps their order.
        for found in [titles[page.title].pop(0)]:
            for name in ("number", "note", "head", "settings"):
                was, now = getattr(page, name), getattr(found, name)
                if isinstance(was, bytes) and isinstance(now, bytes) and len(was) == len(now):
                    pairs = enumerate(zip(was, now, strict=True))
                    was, now = None, [(at, a, b) for at, (a, b) in pairs if a != b] or None
                if was != now:
                    changed["(screen)", name].append((page.title, was, now))
            if len(page.objects) != len(found.objects):
                print("OBJECTS", page.title, len(page.objects), "->", len(found.objects))
            for a, b in zip(page.objects, found.objects, strict=False):
                kind = type(a).__name__
                bad = list(differences(a, b))
                same[kind] += not bad
                same[f"{kind} changed"] += bool(bad)
                for path, was, now in bad:
                    changed[kind, path].append((a.name, was, now))
    for (kind, path), each in sorted(changed.items()):
        print(f"{kind}.{path}: {len(each)} times, such as {str(each[0])[:300]}")
    print("SAME", {k: n for k, n in sorted(same.items()) if n})
    lost = [t for t in old.tags if old.tags[t] != new.tags.get(t)]
    print("tags", len(old.tags), "->", len(new.tags), "missing or changed", lost[:20])
    print("tags more", [t for t in new.tags if t not in old.tags][:20])
    seen = {str(loss) for loss in old.losses}
    print("LOSSES", [str(x) for x in new.losses if str(x) not in seen and not x.note][:12])


if __name__ == "__main__":
    main()
