"""Live test that C-more 9.03 breaks a text at the width that `tests/test_ea9_text_width.py` has.

The test runs only with PYCMORE_LIVE=1, as tests/test_cli_live.py does. It shows each text two times: in an object
that leaves just enough room, and in one that is a pixel narrower. It then counts the lines in the pictures.
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from collections.abc import Iterable, Sequence
from dataclasses import replace
from pathlib import Path

import pytest

from pycmore.ea9 import objects as ea9_objects
from pycmore.ea9._fonts import Font
from pycmore.ea9._images import Picture, decode_picture
from pycmore.ea9._rect import Rect
from pycmore.ea9.build import (
    PANEL_4IN,
    PANEL_7IN,
    PLANT_LIGHT,
    Panel,
    PanelSize,
    Screen,
    button,
    group,
    text,
)
from pycmore.ea9.cmpv import convert_ea9
from pycmore.ea9.objects import StaticText
from pycmore.ea9.project import write_ea9
from pycmore.ea9.svg import to_svg
from pycmore.tags import Tag, TagDataType
from tests.test_cli_live import cli
from tests.test_cmore_runner import cd, cr
from tests.test_ea9_text_width import CASES, MEASURED, ROOMS, STOP, WORD, add

pytestmark = pytest.mark.cmore

OWNER = "live test of the widths of texts"
TAGS = [
    Tag("Bit", TagDataType.DISCRETE),
    Tag("Bit2", TagDataType.DISCRETE),
    Tag("Int", TagDataType.SIGNED_INT_16),
]
GAP = 8


def places(sizes: Iterable[tuple[int, int]]) -> list[tuple[int, Rect]]:
    """Return the number of a screen and a rectangle for each of *sizes*, in rows from the top left corner."""
    found, number = [], 1
    x = y = high = GAP
    for width, height in sizes:
        if x + width + GAP > PANEL_7IN.width:
            x, y, high = GAP, y + high + GAP, 0
        if y + height + GAP > PANEL_7IN.height:
            x, y, high, number = GAP, GAP, 0, number + 1
        found.append((number, Rect(x, y, width, height)))
        x, high = x + width + GAP, max(high, height)
    return found


def pictures(folder: Path, pages: Sequence[ea9_objects.Screen]) -> dict[int, Picture]:
    """Return the picture that C-more 9.03 shows of each of *pages*, by the number of the screen."""
    write_ea9(folder / "texts.eap9", pages, TAGS)
    with cd.CmoreLock(cd.default_lock_path(), OWNER) as lock:
        with cd.StartTurn(lock.path):
            convert_ea9(folder / "texts.eap9", folder / "texts.cmpv", timeout=cr.STEP_TIMEOUT)
        with cd.cmore_session(OWNER, held=lock) as (desktop, pid):
            session = cr.Session(desktop, pid, folder, cr.Settings())
            session.start()
            session.open(folder / "texts.cmpv")
            shots_in = str(folder / "shots")
            code, shots = cli(desktop, "screenshot", "--all", shots_in, "--pid", str(pid))
            session.close()
    assert code == 0, json.dumps(shots)
    files = [Path(shot["path"]) for shot in shots["screens"]]
    return {
        page.number: decode_picture(file.read_bytes())
        for page, file in zip(pages, files, strict=True)
    }


def ink_height(picture: Picture, box: Rect) -> int:
    """Return how many rows the dark pixels in *box* reach from the first to the last."""
    dark = [
        y
        for y in range(box.y, box.bottom)
        for at in [3 * (y * picture.width + box.x)]
        if any(sum(picture.pixels[n : n + 3]) < 330 for n in range(at, at + 3 * box.width, 3))
    ]
    return max(dark) - min(dark) + 1 if dark else 0


@pytest.mark.parametrize("kerned", [False, True], ids=["static text", "button"])
def test_c_more_breaks_a_text_that_is_one_pixel_too_wide(tmp_path: Path, kerned: bool) -> None:
    rows = [row for row in MEASURED if row[4] == kerned]
    # A project with more than about 140 fonts does not open within the time limit.
    items = [(row, less) for row in sorted(rows, key=lambda row: -row[1]) for less in (1, 0)]
    spots = places((row[6] - less, 4 * row[1] + 4) for row, less in items)
    with Panel(PANEL_7IN) as hmi:
        for number in range(1, spots[-1][0] + 1):
            with Screen(number, f"Texts {number}", title_bar=False):
                for (row, _), (page, rect) in zip(items, spots, strict=True):
                    if page != number:
                        continue
                    name, size, bold, italic, _, line, _ = row
                    font, at = (
                        Font(name, size, bold, italic),
                        (rect.x, rect.y, rect.width, rect.height),
                    )
                    if kerned:
                        look = {"frame": "simple", "on.font": font, "off.font": font}
                        button(line, tag="Bit", at=at, settings=look)
                    else:
                        text(line, font=font, at=at, settings={"frame": "none"})
    shown = pictures(tmp_path, list(hmi.screens))
    wrong = []
    for (row, less), (page, rect) in zip(items, spots, strict=True):
        # The lower edge of a button is dark.
        inside = Rect(rect.x + 1, rect.y + 1, rect.width - 2, rect.height * 4 // 5)
        # A point is 4/3 pixels. The second line can have only a "²", which is not high.
        two_lines = ink_height(shown[page], inside) > 1.25 * 4 / 3 * row[1]
        if two_lines != bool(less):
            wrong.append((row, less))
    assert wrong == []


@pytest.mark.parametrize(
    ("size", "points", "least"),
    [(PANEL_7IN, 16, 199), (PANEL_4IN, 11, 130)],
    ids=["7 inch", "4 inch"],
)
def test_a_group_shows_its_label_from_the_width_that_pycmore_says(
    tmp_path: Path, size: PanelSize, points: int, least: int
) -> None:
    """`tests/test_ea9_shapes.py` has these widths."""
    font = Font("Arial", points, bold=True)
    theme = replace(PLANT_LIGHT, button_font=font, smallest_text=11)
    with Panel(size, theme) as hmi, Screen(1, "Test", title_bar=False):
        for n, width in enumerate((least - 1, least)):
            with group("Pump number one", at=(8, 8 + 68 * n, width, 60)):
                pass
    shown = pictures(tmp_path, list(hmi.screens))[1]
    texts = [obj for obj in hmi.screens[0].objects if isinstance(obj, StaticText)]
    labels = [obj.rect for obj in texts if obj.content.text == "Pump number one"]
    # The last word is at the right end of the label. If C-more breaks the line, that place is empty.
    ends = [Rect(rect.right - 2 * points, rect.y, 2 * points, rect.height) for rect in labels]
    assert [ink_height(shown, end) > 0 for end in ends] == [False, True]


def test_each_object_leaves_the_room_that_the_table_has(tmp_path: Path) -> None:
    # In these two frames, the picture of the valve is so close to the text that it counts as a second line.
    cases = [case for case in CASES if case[:2] not in (("valve", "aqua"), ("valve", "raised"))]
    items = [(name, frame, least - less) for name, frame, least in cases for less in (1, 0)]
    items.sort(key=lambda item: -(ROOMS[item[0]][2] or item[2]))
    spots = places((width, ROOMS[name][2] or width) for name, _, width in items)
    with Panel(PANEL_7IN, tags=TAGS) as hmi:
        for number in range(1, spots[-1][0] + 1):
            with Screen(number, f"Rooms {number}", title_bar=False):
                for (name, frame, width), (page, rect) in zip(items, spots, strict=True):
                    if page == number:
                        add(name, frame, width, (rect.x, rect.y))
    shown = pictures(tmp_path, list(hmi.screens))
    least = {(name, frame): width for name, frame, width in CASES}
    wrong = []
    for number, page in enumerate(hmi.screens, 1):
        found = [item for item, spot in zip(items, spots, strict=True) if spot[0] == number]
        objects = [obj for obj in page.objects if obj.name != "ST_Page"]
        for (name, frame, width), obj in zip(found, objects, strict=True):
            # The preview knows the place of the first line. C-more shows the second one below it.
            preview = ET.fromstring(to_svg(ea9_objects.Screen(1, "", (obj,)), PANEL_7IN))
            first = next(
                t for t in preview.iter() if re.match(f"{WORD[:3]}|{STOP[:2]}", t.text or "")
            )
            x, y = (round(float(first.get(key, ""))) for key in ("x", "y"))
            points = 16 if "system" in name or "language" in name else 11
            part = Rect(x - 14, y - points * 6 // 5, 28, points * 11 // 5)
            if (ink_height(shown[number], part) > 1.3 * points) != (width < least[name, frame]):
                wrong.append((name, frame, width))
    assert wrong == []
