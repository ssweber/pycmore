"""Round-trip candidates for Language Edit, built from dataclasses.

The candidates change the texts of rows that `tests/fixtures/cmore/v9.03/fixture.cmpv` holds,
so C-more can match them by Key1 to Key3. The keys come from the project, the texts are
made here. The live round trip (#16) imports each candidate into a copy of that project.
"""

from __future__ import annotations

from pycmore.language import ALARM_SCREEN, MESSAGE_SCREEN, LanguageKey, LanguageRow


def _row(screen: str, name: str, prop: str, *texts: str) -> LanguageRow:
    return LanguageRow(LanguageKey(screen, name, prop), (*texts, *[""] * (9 - len(texts))))


def candidate_text() -> list[LanguageRow]:
    """Return rows with unicode, commas, quotes, embedded-value markup and empty optionals."""
    cjk = "\u6e29\u5ea6 \u30dd\u30f3\u30d7"
    return [
        _row(ALARM_SCREEN, "1", "Text", 'Fault, "A"', "St\u00f6rung \u00fcberm\u00e4\u00dfig"),
        _row(ALARM_SCREEN, "3", "Text", "Only Language 1"),
        _row(ALARM_SCREEN, "4", "Text", "", "Nur Sprache 2"),
        _row(MESSAGE_SCREEN, "5", "Text", 'Speed: <!<Numeric> (Tag Name="Speed SP")!> rpm', "Dreh"),
        _row(
            MESSAGE_SCREEN,
            "8",
            "Text",
            "caf\u00e9, \"b\", 'c'",
            cjk,
            "\u0416\u0430\u0440",
            "\u05e9\u05dc\u05d5\u05dd",
        ),
        _row("Screen 1", "PB_Pump", "OnText", 'On, "quoted"', "Ein", "Marche", "Encendido", cjk),
        # Language1 is set: an empty object Language1 made EA-PGM end (go/no-go Q6).
        _row("Screen 1", "PB_Pump", "OffText", "Off", "Aus"),
        _row(
            "Screen 1", "PB_Pump", "LabelText", "  padded  ", "x", "y", "z", "w", "v", "u", "t", "s"
        ),
        _row(
            "Screen 1",
            "Lamp_Run",
            "OnText",
            "=1+1",
            "'single",
            "-2",
            "+3",
            "@sum",
            "0007",
            "1E3",
            "TRUE",
            "NULL",
        ),
    ]


def candidate_long() -> list[LanguageRow]:
    """Return rows with text of 255, 256 and 1,000 characters.

    C-more's limit on a text is not known. Its marker row holds 256 characters per language.
    """
    return [
        _row("Screen 1", "PB_Pump", "OnText", "a" * 255, "b" * 256, "c" * 1000),
        _row("Screen 1", "PB_Fan", "OnText", "\u00e9" * 255, "\u6e29" * 256),
    ]


def candidate_line_breaks() -> list[LanguageRow]:
    """Return one row whose cells hold a line feed and a carriage return plus line feed.

    Whether C-more accepts a line break in a cell is not known.
    """
    return [_row("Screen 1", "PB_Pump", "OnText", "line one\nline two", "a\r\nb")]


def candidates() -> dict[str, list[LanguageRow]]:
    """Return every candidate by name. Import each one on its own."""
    return {
        "text": candidate_text(),
        "long": candidate_long(),
        "line_breaks": candidate_line_breaks(),
    }
