"""Live test that `check_languages` says what C-more 9.03 then shows, in C-more's simulator.

The test runs only with PYCMORE_LIVE=1, as tests/test_cli_live.py does. One project has a translation that
fits, one that is too high and one with a word that C-more breaks. The test exports Language Edit,
translates, checks, imports and looks at the picture of language 2. Four more screens show one character of
each group of `pycmore.ea9._fonts` in every font and style.
"""

from __future__ import annotations

import itertools
import re
from collections.abc import Generator
from typing import Any

import pytest

from pycmore import LanguageKey, LanguageRow, read_language_xls, write_language_xls
from pycmore.ea9 import objects
from pycmore.ea9._fonts import EA9_FONTS, missing_characters
from pycmore.screens import (
    PANEL_4IN,
    Font,
    Panel,
    Popup,
    Screen,
    button,
    check_languages,
    language_button,
    text,
    write_ea9,
)
from pycmore.tags import Tag, TagDataType
from tests.test_cmore_runner import cr

cs = pytest.importorskip("cmore_simulator")

from tests.test_ea9_translations import translated  # noqa: E402
from tests.test_simulator_live import import_project  # noqa: E402

# Some translations do not fit on purpose, so ignore the warnings about sizes.
pytestmark = [
    pytest.mark.cmore,
    pytest.mark.filterwarnings("ignore::pycmore.screens.LayoutWarning"),
]

KIND = cr.KINDS["language"]
TAGS = [Tag("Run", TagDataType.DISCRETE), Tag("Open", TagDataType.DISCRETE)]
#: The text and the translation of each button. The buttons of the second row have those of the first.
TEXTS = {
    "PB_Fits": ("Start", "Los"),
    "PB_Break": ("Go", "Beschleunigungen"),
    "PB_High": ("Stop", "Pumpe zwei von Hand sofort halten"),
    "PB_Boxes": ("Reset", "始動"),
}
SMALL = (78, 60)
PLACES = {name: (70 + 80 * n, 0, *SMALL) for n, name in enumerate(TEXTS)}
BOXES = {"PB_Break_2": (70, 70), "PB_High_2": (290, 70)}
#: The font and the translation of some texts. The text in language 1 is A.
LETTERS = {
    "ST_Japanese": (Font("Arial", 14), "始"),
    "ST_Vietnamese": (Font("Arial", 14), "ơ"),
    "ST_Thai": (Font("Arial", 14), "ไ"),
    "ST_Verdana": (Font("Verdana", 14), "ơ"),
    "ST_Tahoma": (Font("Tahoma", 14, bold=True), "ไ"),
}
SPOTS = {name: (70 + 50 * n, 235, 40, 30) for n, name in enumerate(LETTERS)}
#: No font has the first character, so C-more draws it as an empty box.
CHARACTERS = "始éЖ€Ωơ→■אعไș₨\u2011✓ﾎ\u2009"
STYLES = [
    Font(name, 10, bold=bold, italic=italic)
    for name, bold, italic in itertools.product(EA9_FONTS.text, (False, True), (False, True))
]
ROWS, CELL = 11, (28, 24)  # The rows of a screen, and the size of the text for each character.
FIRST = 10  # The number of the first screen with characters.


def cell(row: int, column: int) -> tuple[int, int, int, int]:
    """Return the place of a character. *row* is the index in `STYLES`."""
    return column * CELL[0], row % ROWS * CELL[1], *CELL


def build(sizes: dict[str, tuple[int, int]]) -> Any:
    """Return a panel. *sizes* has the size of each button of the second row."""
    with Panel(PANEL_4IN, tags=TAGS) as hmi:
        with Screen(2, "Texts", title_bar=False):
            language_button("DE", language=2, name="PB_German", at=(0, 0, 60, 60))
            for name, place in PLACES.items():
                button(TEXTS[name][0], tag="Run", name=name, at=place)
            for name, corner in BOXES.items():
                first, _ = TEXTS[name.removesuffix("_2")]
                button(first, tag="Run", name=name, at=(*corner, *sizes[name]))
            for name, (font, _) in LETTERS.items():
                text("A", name=name, font=font, at=SPOTS[name])
        for start in range(0, len(STYLES), ROWS):
            number = start // ROWS
            with Screen(FIRST + number, f"Characters {number}", title_bar=False):
                for n, font in enumerate(STYLES[start : start + ROWS], start):
                    for column, char in enumerate(CHARACTERS):
                        text(char, name=f"ST_{n}_{column}", font=font, at=cell(n, column))
        with Popup(3, tag="Open", over=[2]):  # C-more exports its rows with an empty Key1.
            text("Window", name="ST_Window")
    return hmi


def german(rows: dict[LanguageKey, LanguageRow]) -> dict[LanguageKey, LanguageRow]:
    rows = dict(rows)
    for name in (*PLACES, *BOXES):
        for prop in ("OnText", "OffText"):
            translated(rows, LanguageKey("Texts", name, prop), *TEXTS[name.removesuffix("_2")])
    for name, (_, letter) in LETTERS.items():
        translated(rows, LanguageKey("Texts", name, "Text"), "A", letter)
    translated(rows, LanguageKey("", "ST_Window", "Text"), "Window", "Fenster")
    return rows


def sizes_that_are_enough() -> dict[str, tuple[int, int]]:
    """Return the size that the message of each problem names."""
    hmi = build(dict.fromkeys(BOXES, SMALL))
    sizes = {}
    for problem in check_languages(hmi, german({})):
        if problem.kind == "fit" and problem.object in BOXES:
            found = re.search(r"at least ([0-9]+) pixels (wide|high)", str(problem))
            assert found
            size = int(found[1])
            sizes[problem.object] = (size, 60) if found[2] == "wide" else (78, size)
    return sizes


def text_rows(picture: Any, place: tuple[int, int, int, int]) -> list[int]:
    """Return the number of dark points in each row of the button at *place*, without its frame."""
    x, y, width, height = place
    return [
        sum(max(picture.at(column, row)) < 100 for column in range(x + 3, x + width - 3))
        for row in range(y + 3, y + height - 12)
    ]


def lines(rows: list[int]) -> int:
    return sum(1 for above, row in zip([0, *rows], rows, strict=False) if row and not above)


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> Generator[dict[str, Any]]:
    """Translate the project in C-more, and return what the check, the imports and the simulator said."""
    out = tmp_path_factory.mktemp("translations")
    sizes = sizes_that_are_enough()
    hmi = build(sizes)
    found: dict[str, Any] = {"sizes": sizes}
    write_ea9(out / "texts.eap9", hmi)

    def opened(session: Any) -> None:
        import_project(session, out / "texts.eap9")
        # C-more can stop an import without this export.
        rows = read_language_xls(cr.export_kind(session, "first", KIND, "first"))
        found["first"] = check_languages(hmi, rows)
        rows = german(rows)
        found["problems"] = check_languages(hmi, rows)

        def import_rows(name: str, *changed: LanguageRow) -> list[str] | None:
            path = out / f"{name}.xls"
            write_language_xls(path, changed, check_limits=False)
            log = cr.import_file(session, name, KIND, path, False, out / f"{name}.csv")["log"]
            return log and [line["Message"] for line in log]

        found["import"] = import_rows("german", *rows.values())
        start = rows[LanguageKey("Texts", "PB_Fits", "OnText")]
        label = LanguageKey("Texts", "PB_Fits", "LabelText")
        first = rows[label].texts[0]
        found["long label"] = import_rows("label", LanguageRow(label, (first, "x" * 41)))
        nobody = LanguageRow(LanguageKey("Texts", "PB_Nobody", "OnText"), start.texts)
        found["no object"] = import_rows("nobody", nobody)
        found["after"] = read_language_xls(cr.export_kind(session, "after", KIND, "after"))
        found["rows"] = rows

    with cs.simulate(opened, (objects.Screen(1, "Screen 1"), *hmi.screens), TAGS, out) as sim:
        sim.open(2)
        sim.press("DE")
        sim.settle()
        found["picture"] = sim.picture("german")
        found["characters"] = []
        for number in range(FIRST, FIRST + len(STYLES) // ROWS):
            sim.open(number)
            sim.settle()
            found["characters"].append(sim.picture(f"characters{number}"))
        yield found


def pixels(picture: Any, place: tuple[int, int, int, int]) -> list[bytes]:
    x, y, width, height = place
    return [picture.row(x, row, width) for row in range(y, y + height)]


def test_the_export_of_c_more_gives_no_problem(run: dict[str, Any]) -> None:
    assert run["first"] == []


def test_c_more_imports_the_translations(run: dict[str, Any]) -> None:
    assert run["import"] is None
    assert run["after"] == run["rows"]


def test_c_more_shows_what_the_check_said(run: dict[str, Any]) -> None:
    picture, sizes = run["picture"], run["sizes"]
    problems = {problem.object: problem for problem in run["problems"] if problem.object}
    assert {name: problem.kind for name, problem in problems.items()} == {
        "PB_Break": "fit",
        "PB_High": "fit",
        "PB_Boxes": "font",
        "ST_Japanese": "font",
        "ST_Vietnamese": "font",
        "ST_Thai": "font",
    }
    assert "Use Verdana" in str(problems["ST_Vietnamese"])
    assert "Use Tahoma with bold=True" in str(problems["ST_Thai"])
    assert "breaks the word" in str(problems["PB_Break"])
    assert "cuts off the text" in str(problems["PB_High"])
    rows = {name: text_rows(picture, place) for name, place in PLACES.items()}
    rows |= {name: text_rows(picture, (*BOXES[name], *sizes[name])) for name in BOXES}
    assert lines(rows["PB_Fits"]) == 1
    # C-more breaks the word on the small button, and shows it in one line with the size of the message.
    assert lines(rows["PB_Break"]) > 1
    assert lines(rows["PB_Break_2"]) == 1
    # A part of the text is missing on the small button.
    assert sum(rows["PB_High"]) < 0.8 * sum(rows["PB_High_2"])
    # The empty boxes are thin and lighter than a text.
    assert sum(rows["PB_Boxes"]) == 0


def test_the_translations_with_and_without_a_character_in_the_font(run: dict[str, Any]) -> None:
    japanese, vietnamese, thai, verdana, tahoma = (
        pixels(run["picture"], place) for place in SPOTS.values()
    )
    assert japanese == vietnamese == thai  # The empty box.
    assert japanese not in (verdana, tahoma)


def test_every_font_has_the_characters_of_its_table(run: dict[str, Any]) -> None:
    """C-more draws an empty box for exactly the characters that `missing_characters` returns."""
    wrong = []
    for n, font in enumerate(STYLES):
        picture = run["characters"][n // ROWS]
        empty_box = pixels(picture, cell(n, 0))
        for column, char in enumerate(CHARACTERS):
            boxed = pixels(picture, cell(n, column)) == empty_box
            if boxed != bool(missing_characters(font, char)):
                wrong.append((font, char, boxed))
    assert wrong == []


def test_the_rows_that_c_more_refuses(run: dict[str, Any]) -> None:
    assert run["long label"] == ["The maximum number Language2 characters was exceeded."]
    assert run["no object"] == ["Data couldn't be found in this project."]
