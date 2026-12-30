"""Test `check_languages`, which compares a Language Edit file with the screens."""

from __future__ import annotations

import itertools
import re
import sys
import warnings
from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from pycmore import LanguageKey, LanguageRow, read_language_xls, write_language_xls
from pycmore.ea9._object import LANGUAGE_EDIT
from pycmore.ea9._source import read_screens
from pycmore.ea9.translations import language_report
from pycmore.screens import (
    PANEL_7IN,
    PANEL_EA3_4IN,
    LanguageProblem,
    LayoutError,
    Panel,
    Popup,
    Screen,
    box,
    button,
    check_languages,
    circle,
    group,
    lamp,
    row,
    text,
    text_display,
    write_ea9,
)
from pycmore.tags import Tag, TagDataType
from tests.language_project import build_project

from .ea9_reports import whole_texts

EXPORT = Path(__file__).parent / "fixtures/cmore/v9.03/language-arrays/arrays_language.XLS"
RUN = Tag("Run", TagDataType.DISCRETE)
START = LanguageKey("Pumps", "PB_Start", "OffText")


def build(*, start: str = "Start", name: str = "PB_Start") -> Any:
    """Return a panel with one button of 120 x 60 pixels and a text."""
    with Panel(PANEL_7IN, tags=[RUN]) as hmi, Screen(1, "Pumps"), row():
        button(start, tag="Run", name=name, width=120, height=60)
        text("P1", name="ST_Pump")
    return hmi


def rows_of(hmi: Any) -> dict[LanguageKey, LanguageRow]:
    """Return the rows that C-more would export for the texts of *hmi*, without those of its editor."""
    names = {path: key3 for key3, path in LANGUAGE_EDIT.items() if path != "texts"}
    rows = {}
    for page in hmi.screens:
        for obj in page.objects:
            for path, _, value in obj.items():
                if path in names:
                    key = LanguageKey(page.title, obj.name, names[path])
                    rows[key] = LanguageRow(key, (value,) * 9 if isinstance(value, str) else value)
    return rows


def translated(rows: dict[LanguageKey, LanguageRow], key: LanguageKey, *texts: str) -> None:
    """Give the row of *key* the texts of the languages from 1 on. The others keep theirs."""
    old = rows[key].texts if key in rows else (texts[0],) * 9
    rows[key] = LanguageRow(key, (*texts, *old[len(texts) :]))


def in_german(**texts: str) -> dict[LanguageKey, LanguageRow]:
    """Return the rows of `build` with the translation of `PB_Start` into language 2."""
    rows = rows_of(build())
    for prop in ("OnText", "OffText"):
        translated(rows, LanguageKey("Pumps", "PB_Start", prop), "Start", texts["start"])
    return rows


def kinds(problems: Iterable[LanguageProblem]) -> list[str]:
    return [problem.kind for problem in problems]


def test_the_export_of_c_more_has_no_problem() -> None:
    screens, _ = build_project()
    assert check_languages(screens, EXPORT) == []
    assert check_languages(screens, read_language_xls(EXPORT)) == []
    assert check_languages(screens, read_language_xls(EXPORT).values()) == []


def test_a_file_without_a_translation_has_no_problem() -> None:
    assert check_languages(build(), rows_of(build())) == []


def test_a_translation_that_fits_has_no_problem_but_equal_texts_are_counted() -> None:
    (problem,) = check_languages(build(), in_german(start="Los"))
    assert problem == LanguageProblem(
        "Language 2: 2 texts are the same as in language 1: 'Pumps' and 'P1'. Check whether the "
        "translation is missing.",
        "same",
        language=2,
    )


def test_a_word_that_c_more_breaks_and_the_width_that_is_enough() -> None:
    problem, _ = check_languages(build(), in_german(start="Beschleunigungen"))
    assert (problem.kind, problem.screen, problem.object, problem.language) == (
        "fit",
        1,
        "PB_Start",
        2,
    )
    start, _, rest = str(problem).partition(" Make it at least ")
    assert start.startswith(
        "Screen 1 \"Pumps\", PB_Start, language 2: 'Beschleunigungen' for 'Start' does not fit. The object "
        "is 120 x 60 pixels. C-more breaks the word 'Beschleunigungen', which needs "
    )
    # The width of the message is enough. A few pixels less are not always a problem, but 20 are.
    width = int(rest.split()[0])
    rows = in_german(start="Beschleunigungen")
    for more, found in ((0, []), (-20, ["fit"])):
        with Panel(PANEL_7IN, tags=[RUN]) as hmi, Screen(1, "Pumps"), row():
            button("Start", tag="Run", name="PB_Start", width=width + more, height=60)
            text("P1", name="ST_Pump")
        assert kinds(check_languages(hmi, rows))[:-1] == found


def test_a_text_that_is_too_high() -> None:
    long = "Die Pumpe in der Halle zwei jetzt sofort von Hand starten"
    problem, _ = check_languages(build(), in_german(start=long))
    assert problem.kind == "fit"
    assert "C-more cuts off the text" in str(problem)
    assert "pixels high" in str(problem)


def test_a_translation_can_be_longer_than_the_ea9_editor_allows() -> None:
    """C-more accepts such a text, so only its size on the button counts."""
    long = "Pumpe an " * 6
    with Panel(PANEL_7IN, tags=[RUN]) as hmi, Screen(1, "Pumps"):
        button("Start", tag="Run", name="PB_Start", width=600, height=100)
    assert "fit" not in kinds(check_languages(hmi, in_german(start=long)))


@pytest.mark.parametrize(("prop", "limit"), [("LabelText", 40), ("OffText", 500)])
def test_a_translation_with_more_characters_than_c_more_imports(prop: str, limit: int) -> None:
    with Panel(PANEL_7IN, tags=[RUN]) as hmi, Screen(1, "Pumps"):
        button("On", tag="Run", label="Pump", name="PB_Start", width=600, height=300)
    rows, key = rows_of(hmi), LanguageKey("Pumps", "PB_Start", prop)
    first = rows[key].texts[0]
    translated(rows, key, first, "ein " * (limit // 4))
    assert kinds(check_languages(hmi, rows)) == ["same"]
    translated(rows, key, first, "ein " * (limit // 4) + "x")
    problem, _ = check_languages(hmi, rows)
    assert f"has {limit + 1} characters. C-more imports at most {limit}" in str(problem)
    assert (problem.kind, problem.object, problem.language) == ("fit", "PB_Start", 2)


def test_a_popup_without_a_title() -> None:
    """C-more writes its rows with an empty Key1, or with only its number if another screen has no title."""
    bits = [Tag("Run", TagDataType.DISCRETE), Tag("Open", TagDataType.DISCRETE)]
    with Panel(PANEL_7IN, tags=bits) as hmi:
        with Screen(1, "Pumps"):
            text("One", name="ST_One")
        with Popup(2, tag="Open", over=[1]):
            text("Two", name="ST_Two", width=60)
    for title in ("", "2:"):
        rows = rows_of(hmi)
        for key in [key for key in rows if not key.screen]:
            rows[replace(key, screen=title)] = replace(
                rows.pop(key), key=replace(key, screen=title)
            )
        translated(rows, LanguageKey(title, "ST_Two", "Text"), "Two", "Beschleunigungen")
        problem, _ = check_languages(hmi, rows)
        assert str(problem).startswith(
            "Screen 2, ST_Two, language 2: 'Beschleunigungen' for 'Two' "
        )


def test_what_the_panel_warns_about_already_is_no_problem_of_the_file() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        hmi = build(start="Beschleunigungen")
    rows = rows_of(hmi)
    translated(rows, LanguageKey("Pumps", "ST_Pump", "Text"), "P1", "Pumpe 1")
    assert kinds(check_languages(hmi, rows)) == ["same"]


def test_the_message_names_the_text_that_does_not_fit() -> None:
    """The label and the text of a button share the object."""
    with Panel(PANEL_7IN, tags=[RUN]) as hmi, Screen(1, "Pumps"):
        button("On", tag="Run", label="Pump", name="PB_Start", width=100, height=100)
    rows = rows_of(hmi)
    translated(rows, START, "On", "An")
    label = LanguageKey("Pumps", "PB_Start", "LabelText")
    translated(rows, label, "Pump", "Hauptkühlmittelpumpe im Keller")
    (problem, _) = check_languages(hmi, rows)
    assert "'Hauptkühlmittelpumpe im Keller' for 'Pump' does not fit" in str(problem)


def test_a_title_can_only_get_shorter() -> None:
    rows = rows_of(build())
    title = LanguageKey("Pumps", "ST_Title", "Text")
    translated(rows, title, "Pumps", "Sehr lange Überschrift " * 6)
    problem, *_ = check_languages(build(), rows)
    assert (problem.kind, problem.object) == ("fit", "ST_Title")
    assert str(problem).endswith("Use a shorter translation.")


def test_characters_that_the_font_of_the_object_lacks() -> None:
    problem, _ = check_languages(build(), in_german(start="始動"))
    assert (problem.kind, problem.object, problem.language) == ("font", "PB_Start", 2)
    assert str(problem).endswith(
        "'始動' for 'Start' has characters that its font does not have. C-more shows an empty box in place of "
        "'始' and '動', because Arial bold does not have these characters. No font of pycmore has all of this "
        "text. Use other characters."
    )
    # The standard font of a button is Arial bold, and that of a text is the regular Arial.
    vietnamese = "Bơm nước"
    assert kinds(check_languages(build(), in_german(start=vietnamese))) == ["same"]
    rows = in_german(start="Los")
    translated(rows, LanguageKey("Pumps", "ST_Pump", "Text"), "P1", vietnamese)
    problem, _ = check_languages(build(), rows)
    assert (problem.kind, problem.object) == ("font", "ST_Pump")
    assert "'ơ', 'ư' and 'ớ', because Arial does not have these characters. Use Verdana, or" in str(
        problem
    )


SPECIAL = {
    "a no-break space": "Arrêt\u00a0immédiat",
    "a narrow no-break space": "Arrêt\u202fimmédiat",
    "a soft hyphen": "Betriebs\u00adartenwahl",
    "a zero width space": "Betriebs\u200bartenwahl",
    "a hyphen that breaks no line": "Betriebs\u2011artenwahl",
    "a wide space": "Arrêt\u3000immédiat",
    "Japanese": "インレットバルブを開く",
    "a space": "Arrêt immédiat",
}


@pytest.mark.parametrize("words", SPECIAL.values(), ids=SPECIAL)
def test_a_text_has_the_same_flaws_in_language_1_and_2(words: str) -> None:
    def button_with(words: str) -> tuple[Any, list[str]]:
        with warnings.catch_warnings(record=True) as caught, Panel(PANEL_7IN, tags=[RUN]) as hmi:
            warnings.simplefilter("always")
            with Screen(1, "Pumps", title_bar=False):
                button(words, tag="Run", name="PB_Start", width=100, height=60)
        return hmi, whole_texts(caught)

    first = button_with(words)[1]
    hmi, nothing = button_with("Go")
    assert nothing == []
    rows = rows_of(hmi)
    for prop in ("OnText", "OffText"):
        translated(rows, LanguageKey("Pumps", "PB_Start", prop), "Go", words)
    second = [str(problem) for problem in check_languages(hmi, rows)]
    assert [each[each.index("C-more ") :] for each in second] == [
        flaw for each in first for flaw in re.split(r"(?<=[.]) (?=C-more )", each)[1:]
    ]
    assert bool(second) == (words not in (SPECIAL["a space"], SPECIAL["a wide space"]))


def test_an_object_with_another_name_loses_its_translation() -> None:
    """The name of an object without `name=` comes from its text, so a new text gives a new name."""
    problems = check_languages(build(name="PB_Go"), in_german(start="Los"))
    lost, new = problems  # No text of the screens has a translation in the file.
    assert (lost.kind, lost.screen, lost.object) == ("object", 1, "PB_Start")
    assert "add name='PB_Start'" in str(lost)
    assert new.kind == "row"
    assert "The file has no row for 1 text of your screens: 'Start'." in str(new)
    assert "An import does not change it. To translate it too, export" in str(new)


def test_a_file_with_only_the_changed_rows() -> None:
    """An import keeps the texts without a row, so a user can write only the rows that they changed."""
    screens, _ = build_project()
    rows = read_language_xls(EXPORT)
    key = LanguageKey("Choices", "SE_Mode", "OnTextArray", 2)
    row = LanguageRow(key, (rows[key].texts[0], "Neu", *rows[key].texts[2:]))
    (problem,) = check_languages(screens, [row])
    assert problem.kind == "row"
    assert "An import does not change them." in str(problem)


def test_a_state_that_the_code_no_longer_has() -> None:
    def rows_and_panel(states: dict[int, str]) -> tuple[Any, dict[LanguageKey, LanguageRow]]:
        with Panel(PANEL_7IN, tags=[Tag("Step", TagDataType.SIGNED_INT_16)]) as hmi:
            with Screen(1, "Pumps", title_bar=False):
                text_display("L", tag="Step", states=states, name="TD", width=200, height=80)
        rows: dict[LanguageKey, LanguageRow] = {}
        for index, first in enumerate(states.values()):
            key = LanguageKey("Pumps", "TD", "EmbeddedDataArray", index)
            translated(rows, key, first, f"{first} 2")
        return hmi, rows

    _, rows = rows_and_panel({0: "Zero", 1: "One", 7: "Seven", 8: "Eight"})
    hmi, _ = rows_and_panel({0: "Zero", 1: "One"})
    (problem, _) = check_languages(hmi, rows)  # The label has no row.
    assert (problem.kind, problem.screen, problem.object) == ("object", 1, "TD")
    assert "the file has a translation of 'Seven' and 'Eight', and the object in your code" in str(
        problem
    )
    # Nothing is lost if nobody translated the text.
    for index, first in ((2, "Seven"), (3, "Eight")):
        key = LanguageKey("Pumps", "TD", "EmbeddedDataArray", index)
        rows[key] = LanguageRow(key, (first,) * 9)
    assert kinds(check_languages(hmi, rows)) == ["row"]


def test_a_text_on_a_box() -> None:
    """pycmore writes none, but C-more can have one. An import that changes it can crash C-more."""
    with Panel(PANEL_7IN, tags=[RUN]) as hmi, Screen(1, "Pumps", title_bar=False):
        box(name="BX", at=(0, 0, 100, 100))
        circle(name="CI", at=(200, 0, 100, 100))
    rows: dict[LanguageKey, LanguageRow] = {}
    for name in ("BX", "CI"):
        key = LanguageKey("Pumps", name, "Text")
        rows[key] = LanguageRow(key, ("",) * 9)
    assert check_languages(hmi, rows) == []
    rows = {key: LanguageRow(key, ("A text",) * 9) for key in rows}
    on_box, on_circle = check_languages(hmi, rows)
    assert (on_box.kind, on_box.object, on_circle.kind, on_circle.object) == (
        *("changed", "BX"),
        *("changed", "CI"),
    )
    assert "the text is 'A text' in the file and empty in your code" in str(on_box)
    assert "crash" in str(on_box) and "crash" not in str(on_circle)


def test_the_label_of_a_group_gets_the_advice_of_the_panel() -> None:
    def grouped(label: str) -> tuple[Any, list[str]]:
        with warnings.catch_warnings(record=True) as caught, Panel(PANEL_7IN, tags=[RUN]) as hmi:
            warnings.simplefilter("always")
            with Screen(1, "Pumps"), row(), group(label, width=120):
                button("Go", tag="Run", width=80, height=60)
        return hmi, whole_texts(caught)

    words = "Kühlmittelpumpen im Keller"
    (warned,) = grouped(words)[1]
    hmi, _ = grouped("Pump")
    rows = rows_of(hmi)
    translated(rows, LanguageKey("Pumps", "ST_Pump", "Text"), "Pump", words)
    problem, _ = check_languages(hmi, rows)
    advice = warned[warned.index("C-more breaks") :]
    assert "Make the group" in advice
    assert str(problem).endswith(f"{words!r} for 'Pump' does not fit. {advice}")


def test_the_size_in_the_message_is_enough() -> None:
    """The width for the longest word can still leave too little height."""
    words = ("Betriebsartenwahl Hand oder Automatik", "Notaus sofort drücken bitte")
    for look, translation in itertools.product(("rectangle", "round"), words):
        size = (80, 60)
        for expected in (["fit"], []):
            with Panel(PANEL_7IN, tags=[RUN]) as hmi, Screen(1, "Pumps", title_bar=False):
                button("Go", tag="Run", name="PB_Start", look=look, at=(0, 0, *size))
            rows = rows_of(hmi)
            for prop in ("OnText", "OffText"):
                translated(rows, LanguageKey("Pumps", "PB_Start", prop), "Go", translation)
            problems = check_languages(hmi, rows)
            assert kinds(problems) == expected
            if problems:
                advice = str(problems[0]).partition(" Make it at least ")[2]
                numbers = [int(number) for number in re.findall("[0-9]+", advice)]
                size = (
                    (numbers[0], numbers[1] if " x " in advice else size[1])
                    if "high" not in advice
                    else (size[0], numbers[0])
                )


def test_the_characters_of_an_embedded_value_do_not_count() -> None:
    """`write_language_xls` counts in the same way."""
    with Panel(PANEL_7IN, tags=[RUN]) as hmi, Screen(1, "Pumps"):
        button("On", tag="Run", label="Pump", name="PB_Start", width=700, height=300)
    rows, key = rows_of(hmi), LanguageKey("Pumps", "PB_Start", "LabelText")
    translated(rows, key, "Pump", 'V <!<Numeric> (Tag Name="Speed", Total Digits=5)!>')
    assert kinds(check_languages(hmi, rows)) == ["same"]


def test_a_screen_that_the_file_does_not_have_gives_one_problem() -> None:
    with Panel(PANEL_7IN, tags=[RUN]) as hmi:
        with Screen(1, "Pumps"), row():
            button("Start", tag="Run", name="PB_Start", width=120, height=60)
            text("P1", name="ST_Pump")
        with Screen(2, "Tanks"):
            text("One")
            text("Two")
    assert check_languages(hmi, rows_of(build())) == [
        LanguageProblem(
            "The file has no row for 3 texts of your screens: 'Tanks', 'One' and 'Two'. An import does not "
            "change them. To translate them too, export Language Edit from C-more again.",
            "row",
        )
    ]


@pytest.mark.parametrize("found", ["Go", ""])
def test_another_language_1(found: str) -> None:
    rows = rows_of(build())
    rows[START] = LanguageRow(START, (found,) * 9)
    on = LanguageKey("Pumps", "PB_Start", "OnText")
    rows[on] = LanguageRow(on, (found,) * 9)
    (problem,) = check_languages(build(), rows)
    assert (problem.kind, problem.object, problem.language) == ("changed", "PB_Start", 1)
    assert ("the text is 'Go' in the file" if found else "the text is empty") in str(problem)
    assert "C-more 9.03 can crash after that." in str(problem)
    # C-more crashed after a change of the OffText, and not of the OnText.
    del rows[START]
    (problem, missing) = sorted(check_languages(build(), rows), key=lambda each: each.kind)
    assert (problem.kind, missing.kind) == ("changed", "row")
    assert "crash" not in str(problem)


def test_a_line_break_of_excel_is_no_change() -> None:
    hmi = build(start="Start\r\npump")
    rows = rows_of(hmi).values()
    excel = [LanguageRow(row.key, [t.replace("\r\n", "\n") for t in row.texts]) for row in rows]
    assert START in {row.key for row in excel}
    assert check_languages(hmi, excel) == []


def test_an_empty_translation_in_a_language_in_use() -> None:
    rows = in_german(start="Los")
    pump = LanguageKey("Pumps", "ST_Pump", "Text")
    # Language 3 has no translation, so its empty text does not count.
    translated(rows, pump, "P1", "", "")
    problem, _ = check_languages(build(), rows)
    assert str(problem) == (
        "Screen 1 \"Pumps\", ST_Pump, language 2: the text is empty. Write the translation of 'P1'."
    )
    assert (problem.kind, problem.object, problem.language) == ("empty", "ST_Pump", 2)


def test_equal_texts_without_a_letter_do_not_count() -> None:
    with Panel(PANEL_7IN, tags=[RUN]) as hmi, Screen(1, "Pumps", title_bar=False):
        button("Start", tag="Run", name="PB_Start", width=120, height=60)
        text("100 %", name="ST_Full")
    rows = rows_of(hmi)
    translated(rows, START, "Start", "Los")
    translated(rows, LanguageKey("Pumps", "PB_Start", "OnText"), "Start", "Los")
    assert check_languages(hmi, rows) == []


def test_two_screens_with_one_title() -> None:
    rows: dict[LanguageKey, LanguageRow] = {}
    with Panel(PANEL_7IN, tags=[RUN]) as hmi:
        for number in (4, 5):
            with Screen(number, "Pump", title_bar=False):
                lamp("Run", tag="Run", on="Runs", off="Runs", name="IL_Run", width=90, height=60)
            translated(rows, LanguageKey(f"{number}:Pump", "IL_Run", "LabelText"), "Run", "Lauf")
            for prop in ("OnText", "OffText"):
                translated(rows, LanguageKey(f"{number}:Pump", "IL_Run", prop), "Runs", "Läuft")
    assert check_languages(hmi, rows) == []
    translated(rows, LanguageKey("5:Pump", "IL_Run", "OnText"), "Runs", "Eingeschaltet")
    (problem,) = check_languages(hmi, rows)
    assert (problem.kind, problem.screen) == ("fit", 5)


def test_a_title_can_have_its_number_also_if_another_screen_of_the_project_shares_it() -> None:
    rows = {}
    for key, line in in_german(start="Los").items():
        for number in (1, 7):
            named = LanguageKey(f"{number}:Pumps", key.name, key.property)
            rows[named] = LanguageRow(named, line.texts)
    problems = check_languages(build(), rows)
    assert kinds(problems) == ["screen", "same"]
    assert "Not checked: 6 rows of screens that your code does not have: '7:Pumps'." in str(
        problems[0]
    )


def test_messages_and_other_screens_are_only_counted() -> None:
    rows = in_german(start="Los")
    for key in (
        LanguageKey("<Message>", "1", "Text"),
        LanguageKey("<AlarmActionAlarm>", "1", "Text"),
        LanguageKey("By hand", "PB_1", "OnText"),
    ):
        translated(rows, key, "Alarm", "", "Alarma")
    report = language_report(build().screens, rows)
    assert (report.messages, report.other_screens) == (2, {"By hand": 1})
    # The translation of an alarm shows that a language is in use.
    assert report.languages == (2, 3)
    note, *others = report.problems
    assert note == LanguageProblem(
        "Not checked: 1 row of screens that your code does not have: 'By hand'. If you changed the title of a "
        "screen in your code, change it in the file too, in the column Key1.",
        "screen",
    )
    assert kinds(others) == ["same", "same"]


def test_every_text_of_a_selector_a_valve_and_a_trend() -> None:
    screens, _ = build_project()
    rows = read_language_xls(EXPORT)
    long = "Donaudampfschiffahrtsgesellschaft"
    for key in (
        LanguageKey("Choices", "SE_Mode", "OnTextArray", 2),
        LanguageKey("Choices", "SE_Hand", "OnText"),  # The text of `off=`.
        LanguageKey("Choices", "SE_Hand", "OffTextArray", 0),
        LanguageKey("Choices", "VA_Inlet", "TextArray", 1),
        LanguageKey("Choices", "TD_Step", "EmbeddedDataArray", 3),
        LanguageKey("Shapes", "UD_Speed", "LabelText"),
    ):
        old = rows[key]
        rows[key] = LanguageRow(key, (*old.texts[:2], long * 3, *old.texts[3:]))
        problem, *_ = check_languages(screens, rows)
        assert (problem.kind, problem.object, problem.language) == ("fit", key.name, 3)
        assert f" for {old.texts[0]!r} does not fit" in str(problem)
        rows[key] = old


def test_a_text_that_no_operator_sees_does_not_count() -> None:
    rows = in_german(start="Los")
    hidden = LanguageKey("Pumps", "PB_Start", "LabelText")
    translated(rows, hidden, "PUSHBUTTON", "", "Knopf")
    assert kinds(check_languages(build(), rows)) == ["same"]


def test_the_screens_of_a_c_more_micro_have_no_file() -> None:
    with Panel(PANEL_EA3_4IN, tags=[RUN]) as hmi, Screen(1, "Pumps"):
        text("One")
    with pytest.raises(ValueError, match="C-more Micro has no Language Edit"):
        check_languages(hmi, {})


def test_a_file_that_is_not_an_xls_file(tmp_path: Path) -> None:
    path = tmp_path / "texts.xls"
    path.write_bytes(b"PK\x03\x04 a workbook of a later Excel")
    with pytest.raises(ValueError, match=r"^texts\.xls is not an \.xls file.* 97-2003"):
        check_languages(build(), path)


def test_an_open_panel() -> None:
    with Panel(PANEL_7IN, tags=[RUN]) as hmi:
        with Screen(1, "Pumps"):
            text("One")
        with pytest.raises(LayoutError, match="Call check_languages after the block"):
            check_languages(hmi, {})


def test_a_screen_block_is_not_a_finished_screen() -> None:
    with Panel(PANEL_7IN) as hmi:
        main = Screen(1, "Main")
        with main:
            text("One")
    for screens in ([main], [*hmi.screens, main], main, hmi.screens[0], "texts.xls", ""):
        with pytest.raises(TypeError, match="Expected one hmi, or a list of screens such as"):
            check_languages(screens, "languages.xls")  # ty: ignore[invalid-argument-type]


def test_the_error_about_a_screen_alone_is_short() -> None:
    with pytest.raises(TypeError, match=r"got Screen\(number=1.*\.\.\.\.$") as error:
        check_languages(build().screens[0], {})
    assert len(str(error.value)) < 200


def test_the_finished_screens_give_the_same_problems_as_the_panel() -> None:
    hmi, rows = build(), in_german(start="Los")
    assert check_languages(iter(hmi.screens), rows) == check_languages(hmi, rows)


def test_two_screens_with_the_same_number() -> None:
    with pytest.raises(ValueError, match="Two Screen records have the number 1"):
        check_languages([*build().screens, *build().screens], {})


def test_nothing_changes(tmp_path: Path) -> None:
    hmi, path = build(), tmp_path / "texts.xls"
    before = hmi.screens
    write_language_xls(path, in_german(start="Beschleunigungen"))
    data = path.read_bytes()
    assert kinds(check_languages(hmi, str(path))) == ["fit", "same"]
    assert hmi.screens == before
    assert path.read_bytes() == data


@pytest.mark.skipif(sys.platform != "win32", reason="Jet runs only on Windows")
def test_the_file_of_the_screens_gives_the_same_problems(tmp_path: Path) -> None:
    """The command reads the screens from the `.eap9` file."""
    screens, tags = build_project()
    write_ea9(tmp_path / "screens.eap9", screens, tags)
    rows = {
        key: LanguageRow(key, (*r.texts[:3], r.texts[3] * 9, *r.texts[4:]))
        for key, r in read_language_xls(EXPORT).items()
    }
    problems = check_languages(screens, rows)
    assert len(problems) > 20
    again = check_languages(read_screens(tmp_path / "screens.eap9"), rows)
    # The advice for the legend of a trend needs the size of the panel, which the file does not have.
    trends = [p for p in problems if p.object == "TR_Level"]
    assert [p for p in again if p.object != "TR_Level"] == [p for p in problems if p not in trends]
    assert kinds(p for p in again if p.object == "TR_Level") == kinds(trends) != []
