"""Compare the widths of texts in the simulator of the EA9 editor 6.80 with those that pycmore calculates.

    uv run python spike/ea9_simulator/text_widths.py --out FOLDER

pycmore calculates the widths of C-more 9.03. Each screen has one font, with a text in each size. The script prints how
many percent wider the simulator draws each text, and writes the numbers to ``widths.json``. The result can be wrong by
about two pixels, because the first and the last letter do not fill their whole width.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "devtools"), str(ROOT)]

import cmore_simulator as cs  # noqa: E402
from simulator_programs import EA9  # noqa: E402

from pycmore.ea9._draw import text_lines  # noqa: E402
from pycmore.screens import PANEL_EA9_7IN, Font, Panel, Screen, column, text, write_ea9  # noqa: E402

TEXT = "Operator Login Operator Login"
FONTS = ("Arial", "Verdana", "Tahoma", "Times New Roman", "Courier New")
SIZES = (9, 10, 11, 12, 14, 18, 26)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    out = parser.parse_args().out.resolve()
    out.mkdir(parents=True)
    with Panel(PANEL_EA9_7IN) as hmi:
        for number, name in enumerate(FONTS, 1):
            with Screen(number, name), column(gap=4):
                for size in SIZES:
                    font = Font(name, size)
                    text(TEXT, name=f"{size}", font=font, width=780, height=48, horizontal="left")
    write_ea9(path := out / "widths.eap9", hmi)
    found: dict[str, dict[int, tuple[int, float, float]]] = {}
    with cs.simulate(lambda s: s.open(path), hmi.screens, (), out, program=EA9) as sim:
        for screen in hmi.screens:
            sim.open(screen.number)
            picture = sim.picture(screen.title)
            for obj in screen.objects:
                if not obj.name.isdigit():
                    continue
                rect, size = obj.rect, int(obj.name)
                rows = [picture.row(rect.x, y, rect.width) for y in range(rect.y, rect.bottom)]
                back = rows[0][:3]
                inks = [x for r in rows for x in range(rect.width) if r[3 * x : 3 * x + 3] != back]
                drawn = max(inks) - min(inks) + 1
                wanted = text_lines(TEXT, Font(screen.title, size)).text_width(TEXT, micro=False)[0]
                percent = round(100 * (drawn / wanted - 1), 1)
                found.setdefault(screen.title, {})[size] = drawn, round(wanted, 1), percent
                print(
                    f"{screen.title:16} {size:3} pt {drawn:4} px, pycmore {wanted:6.1f}, {percent:+5.1f}%"
                )
    (out / "widths.json").write_text(json.dumps(found, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
