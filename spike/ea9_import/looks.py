"""Save a picture of what the EA9 editor 6.80 or C-more 9.03 draws for three screens of pycmore.

    uv run python spike/ea9_import/looks.py {cm5,ea9} --out DIR

The screens have every frame, every font for text, and an object of most functions. The script writes a project for
each one, opens it, and saves the main window as DIR/NAME.png. It also saves the preview of pycmore as DIR/NAME.svg.
"""

from __future__ import annotations

import argparse
import sys
import time
import warnings
from pathlib import Path
from typing import Any

import files  # It sets the paths for the other imports.

import cmore_desktop as cd
import cmore_runner as cr

from pycmore.ea9._fonts import EA9_FONTS
from pycmore.ea9._schema import FRAMES
from pycmore.ea9.svg import to_svg
from pycmore.screens import (
    PANEL_7IN,
    Font,
    LayoutWarning,
    Style,
    alarm_list,
    bar,
    button,
    clock,
    gauge,
    lamp,
    numeric_display,
    numeric_entry,
    panel,
    qr,
    screen,
    selector,
    slider,
    switch,
    text,
    thumbwheel,
    trend,
    up_down,
    valve,
    write_ea9,
)
from pycmore.tags import Tag, TagDataType


def frames() -> None:
    for n, frame in enumerate(FRAMES):
        at = (8 + 155 * (n % 5), 8 + 115 * (n // 5), 145, 105)
        lamp(str(frame), tag="Bit", at=at, style=Style(frame=frame), name=f"Lamp {n}")


def fonts() -> None:
    for n, name in enumerate(EA9_FONTS.text):
        at = (8 + 395 * (n % 2), 8 + 75 * (n // 2), 385, 65)
        text(f"{name} 0123", at=at, name=f"Text {n}", font=Font(name, 20))


def controls() -> None:
    bits: Any = {"opened": "Bit", "closed": "Other"}
    makers = (
        lambda at: gauge("Gauge", tag="Word", digits=3, limits=(0, 100), at=at),
        lambda at: bar("Bar", tag="Word", digits=3, limits=(0, 100), at=at),
        lambda at: slider("Slider", tag="Word", digits=3, limits=(0, 100), at=at),
        lambda at: trend("Trend", tag="Word", limits=(0, 100), minutes=1, at=at),
        lambda at: button("Button", tag="Bit", at=at),
        lambda at: switch("Switch", tag="Bit", at=at),
        lambda at: selector("Selector", tag="Word", states={1: "A", 2: "B"}, at=at),
        lambda at: valve("Valve", **bits, at=at),
        lambda at: numeric_display("Display", tag="Word", at=at),
        lambda at: numeric_entry("Entry", tag="Word", limits=(0, 100), at=at),
        lambda at: up_down("Up", tag="Word", step=1, at=at),
        lambda at: thumbwheel("Wheel", tag="Wheel", digits=4, at=at),
    )
    for n, make in enumerate(makers):
        make((4 + 199 * (n % 4), 4 + 158 * (n // 4), 195, 154))


def lists() -> None:
    alarm_list(at=(4, 4, 620, 470))
    clock("Clock", at=(630, 4, 160, 100))
    qr("https://example.com", at=(630, 110, 160, 160))


SCREENS = {"frames": frames, "fonts": fonts, "controls": controls, "lists": lists}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("editor", choices=("cm5", "ea9"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True)
    tags = [Tag("Bit", files.BIT), Tag("Other", files.BIT), Tag("Word", files.WORD)]
    tags.append(Tag("Wheel", TagDataType.UNSIGNED_INT_16))
    for name, build in SCREENS.items():
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", LayoutWarning)
            with panel(PANEL_7IN, tags=tags) as hmi, screen(1, name.title(), title_bar=False):
                build()
            write_ea9(out / f"{name}.eap9", hmi)
        (out / f"{name}.svg").write_text(to_svg(hmi.screens[0], hmi.size), encoding="utf-8")
    editor = cd.EDITORS[args.editor]
    with cd.cmore_session("looks of screens", editor=editor) as (desktop, pid):
        s = cr.Session(desktop, pid, out, cr.Settings(timeout=60), False, editor)
        s.start()
        for name in SCREENS:
            s.open(out / f"{name}.eap9")
            time.sleep(3)
            desktop.screenshot(s.main.hwnd, out / f"{name}.png")
            s.close()
            print(name, "done", flush=True)


if __name__ == "__main__":
    sys.exit(main())
