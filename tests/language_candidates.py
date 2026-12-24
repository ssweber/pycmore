"""Round-trip candidates for Language Edit, built from dataclasses.

The candidates change the texts of rows that `tests/fixtures/cmore/v9.03/fixture.cmpv` holds,
so C-more can match them by their keys. The keys come from the project, the texts are
made here. The live round trip (#16) imports each candidate into a copy of that project.
`candidate_arrays` is for `arrays.cmpv`, which `language-arrays/README.md` describes.
"""

from __future__ import annotations

from pycmore.language import ALARM_SCREEN, MESSAGE_SCREEN, LanguageKey, LanguageRow

#: A Numeric value of `Speed SP` with every key that C-more exports.
NUMERIC = (
    '<!<Numeric> (Tag Name="Speed SP", Display Data Type=Signed Decimal, '
    'Justify=Leading Spaces, Use 1000 Separator=TRUE, Left Format="", Right Format="", '
    "Auto Check=FALSE, Total Digits=5, Fractional Digits=0)!>"
)


def _row(screen: str, name: str, prop: str, *texts: str) -> LanguageRow:
    return LanguageRow(LanguageKey(screen, name, prop), (*texts, *[""] * (9 - len(texts))))


def candidate_text() -> list[LanguageRow]:
    """Return rows with unicode, commas, quotes, embedded-value markup and empty optionals."""
    cjk = "\u6e29\u5ea6 \u30dd\u30f3\u30d7"
    return [
        _row(ALARM_SCREEN, "1", "Text", 'Fault, "A"', "St\u00f6rung \u00fcberm\u00e4\u00dfig"),
        _row(ALARM_SCREEN, "3", "Text", "Only Language 1"),
        _row(ALARM_SCREEN, "4", "Text", "", "Nur Sprache 2"),
        _row(MESSAGE_SCREEN, "5", "Text", f"Speed: {NUMERIC} rpm", "Dreh"),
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


def candidate_markup() -> list[LanguageRow]:
    """Return message 5 with a Numeric value that names only its tag.

    C-more accepted the row and exported the value with all nine keys, set as message 5 had
    them before the import (`Use 1000 Separator=FALSE`). The round trip of this candidate
    shows that rewrite.
    """
    return [
        _row(MESSAGE_SCREEN, "5", "Text", 'Speed: <!<Numeric> (Tag Name="Speed SP")!> rpm', "Dreh")
    ]


def candidate_long() -> list[LanguageRow]:
    """Return rows with text of 255 and 256 characters, ASCII and not."""
    return [
        _row("Screen 1", "PB_Pump", "OnText", "a" * 255, "b" * 256),
        _row("Screen 1", "PB_Fan", "OnText", "\u00e9" * 255, "\u6e29" * 256),
    ]


def candidate_limits() -> list[LanguageRow]:
    """Return rows at and one past the longest Language1 text that C-more took in live runs.

    The limits are 500 characters for an OnText or OffText, 40 for a LabelText, 200 for a
    message and 64 for an alarm. Each limit has a row at it and a row one past it.
    """
    cases = [
        ("PB_Pump", "OnText", 500),
        ("PB_Pump", "OffText", 501),
        ("PB_Pump", "LabelText", 40),
        ("PB_Fan", "LabelText", 41),
    ]
    rows = [
        _row("Screen 1", name, prop, chr(ord("a") + i) * length)
        for i, (name, prop, length) in enumerate(cases)
    ]
    rows += [
        _row(MESSAGE_SCREEN, "5", "Text", "m" * 200),
        _row(MESSAGE_SCREEN, "8", "Text", "n" * 201),
    ]
    rows += [_row(ALARM_SCREEN, "1", "Text", "o" * 64), _row(ALARM_SCREEN, "2", "Text", "p" * 65)]
    return rows


def candidate_line_breaks() -> list[LanguageRow]:
    """Return one row whose cells hold a line feed and a carriage return plus line feed.

    C-more imported both cells and exported them unchanged.
    """
    return [_row("Screen 1", "PB_Pump", "OnText", "line one\nline two", "a\r\nb")]


def candidate_arrays() -> list[LanguageRow]:
    """Return one text of each array that C-more exports, never the first, and two plain texts.

    C-more 9.03 can end after an import that changes Language1 of an `OffTextArray` or a
    `TextArray`, so those rows have the Language1 of the project.
    """

    def row(screen: str, name: str, prop: str, index: int, *texts: str) -> LanguageRow:
        return LanguageRow(LanguageKey(screen, name, prop, index), texts)

    cjk = "\u6e29\u5ea6"
    return [
        # In another order than the export, so that the row numbers in Key4 differ too.
        row("5:Tank", "SE_Tank", "OnTextArray", 2, 'Fill, "fast"', "F\u00fcllen", cjk),
        row("Choices", "SE_Mode", "OnTextArray", 1, "Halfway", "Mittel", "Moyen", "Medio"),
        row("Choices", "SE_Mode", "OffTextArray", 1, "Medium", "Mittel", "Moyen", "Medio"),
        row("Choices", "SE_Mode", "OnTextArray", 31, "The last one", "Letzter"),
        row("Choices", "SE_Hand", "OnTextArray", 1, "Automatic", "Automatik"),
        row("Choices", "TD_Step", "EmbeddedDataArray", 2, "Now filling", "F\u00fcllt"),
        row("Choices", "VA_Inlet", "TextArray", 2, "Is moving", "F\u00e4hrt"),
        row("Curves", "TR_Level", "LegendsArray", 1, "Pump, rpm", "Pumpe"),
        row("Curves", "TR_Level", "YAxis_Label_TextArray", 1, "Second axis", "Achse 2"),
        _row("Curves", "TR_Level", "X-AxisLabelText", "Clock", "Uhrzeit"),
        _row("Window", "ST_Window", "Text", "A new text", "Ein neuer Text"),
    ]


def candidates() -> dict[str, list[LanguageRow]]:
    """Return every candidate by name. Import each one on its own."""
    return {
        "text": candidate_text(),
        "markup": candidate_markup(),
        "long": candidate_long(),
        "limits": candidate_limits(),
        "line_breaks": candidate_line_breaks(),
        "jet": candidate_jet(),
        "arrays": candidate_arrays(),
    }


def candidate_jet() -> list[LanguageRow]:
    """Return 14 rows whose texts look like numbers, for Jet's type guessing.

    The first 9 rows hold a number-like Language1, such as `007` and `1E3`, and ordinary text
    in Language2. The last 5 rows hold ordinary text in Language1 and a number-like Language2.
    So a number-like text sits in the first 8 rows of one column and after them in another.
    """
    from tests.tag_candidates import NUMBER_LIKE

    keys = (
        [(ALARM_SCREEN, str(number), "Text") for number in (1, 2, 3, 4)]
        + [
            ("Screen 1", name, prop)
            for name in ("PB_Pump", "PB_Fan", "Lamp_Run")
            for prop in ("OnText", "OffText", "LabelText")
        ]
        + [("Screen 1", "NE_Speed", "LabelText")]
    )
    texts = [(value, f"Text {i}") for i, value in enumerate(NUMBER_LIKE[:9])]
    texts += [(f"Text {9 + i}", value) for i, value in enumerate(NUMBER_LIKE[5:])]
    return [_row(*key, *pair) for key, pair in zip(keys, texts, strict=True)]
