"""Build the Q6 Language Edit import files from the fixture project's own export.

Run from the repo root: uv run python tests/fixtures/cmore/v9.03/go-no-go/q6_make_imports.py

The script reads ../fixture_language.XLS, which C-more exported from ../fixture.cmpv, with
pycmore.read_language_xls. It writes one file per case beside this script with
pycmore.write_language_xls. Each file holds only the rows that its case names. Each row sets
Language2 to a text that names the case and the row, so the export after the import shows
which cells C-more changed. A blank cell is "".

- q6_partial.xls: three rows with all nine languages as exported, except Language2.
- q6_blank_others.xls: four rows with Language1 as exported, Language2 set and Language3 to
  Language9 blank.
- q6_blank_l1.xls: three rows with Language1 blank, Language2 set and Language3 to Language9
  blank.
- q6_space.xls: three rows with all nine languages as exported, except Language2 and the
  cells that `CELLS` sets. A cell holds a single space, or a text with a space at each end.
- q6_blank_l1_message.xls: message 8 only, with all nine languages as exported, except
  Language2 and a blank Language1.
- q6_only_l2_message.xls and q6_only_l2_others.xls: the rows of q6_blank_l1.xls, split into
  message 8 and the other two rows. Every language but Language2 is blank.
- q6_only_l2_alarm.xls and q6_only_l2_object.xls: the two rows of q6_only_l2_others.xls, one
  in each file.
- q6_blank_l1_object.xls: `Screen 1 / PB_Pump / OffText` only, with all nine languages as
  exported, except Language2 and a blank Language1.
"""

from pathlib import Path

from pycmore import LanguageKey, LanguageRow, read_language_xls, write_language_xls

HERE = Path(__file__).parent
SOURCE = HERE.parent / "fixture_language.XLS"

ALARM = "<AlarmActionAlarm>"
MESSAGE = "<Message>"
SCREEN = "Screen 1"

# case: (file name, what each row keeps, the rows)
CASES = {
    "partial": (
        "q6_partial.xls",
        "all",
        [
            LanguageKey(ALARM, "2", "Text"),
            LanguageKey(MESSAGE, "8", "Text"),
            LanguageKey(SCREEN, "PB_Fan", "OffText"),
        ],
    ),
    "blank_others": (
        "q6_blank_others.xls",
        "l1",
        [
            LanguageKey(ALARM, "1", "Text"),
            LanguageKey(ALARM, "3", "Text"),
            LanguageKey(MESSAGE, "8", "Text"),
            LanguageKey(SCREEN, "PB_Pump", "OnText"),
        ],
    ),
    "blank_l1": (
        "q6_blank_l1.xls",
        "none",
        [
            LanguageKey(ALARM, "4", "Text"),
            LanguageKey(MESSAGE, "8", "Text"),
            LanguageKey(SCREEN, "PB_Pump", "OffText"),
        ],
    ),
    "space": (
        "q6_space.xls",
        "all",
        [
            LanguageKey(MESSAGE, "8", "Text"),
            LanguageKey(SCREEN, "PB_Fan", "OnText"),
            LanguageKey(SCREEN, "Lamp_Run", "OnText"),
        ],
    ),
    "blank_l1_message": (
        "q6_blank_l1_message.xls",
        "all",
        [LanguageKey(MESSAGE, "8", "Text")],
    ),
    "only_l2_message": (
        "q6_only_l2_message.xls",
        "none",
        [LanguageKey(MESSAGE, "8", "Text")],
    ),
    "only_l2_others": (
        "q6_only_l2_others.xls",
        "none",
        [
            LanguageKey(ALARM, "4", "Text"),
            LanguageKey(SCREEN, "PB_Pump", "OffText"),
        ],
    ),
    "only_l2_alarm": (
        "q6_only_l2_alarm.xls",
        "none",
        [LanguageKey(ALARM, "4", "Text")],
    ),
    "only_l2_object": (
        "q6_only_l2_object.xls",
        "none",
        [LanguageKey(SCREEN, "PB_Pump", "OffText")],
    ),
    "blank_l1_object": (
        "q6_blank_l1_object.xls",
        "all",
        [LanguageKey(SCREEN, "PB_Pump", "OffText")],
    ),
}

# The cells that a case sets after Language2: case: {(Key2, language): text}.
CELLS = {
    "space": {
        ("8", 3): " ",
        ("PB_Fan", 1): " ",
        ("Lamp_Run", 2): " Q6 space Lamp_Run OnText ",
    },
    "blank_l1_message": {("8", 1): ""},
    "blank_l1_object": {("PB_Pump", 1): ""},
}


def build(rows: dict[LanguageKey, LanguageRow], case: str) -> list[LanguageRow]:
    """Return the rows of *case*, built from the exported *rows*."""
    _, keep, keys = CASES[case]
    out = []
    for key in keys:
        texts = list(rows[key].texts)
        if keep == "l1":
            texts[2:] = [""] * 7
        elif keep == "none":
            texts = [""] * 9
        texts[1] = f"Q6 {case} {key.name} {key.property}"
        for (name, language), text in CELLS.get(case, {}).items():
            if name == key.name:
                texts[language - 1] = text
        out.append(LanguageRow(key, texts))
    return out


def main() -> None:
    rows = read_language_xls(SOURCE)
    for case, (name, _, _) in CASES.items():
        # Some cases hold the empty object Language1 that Q6 tested, which the writer refuses
        # by default.
        count = write_language_xls(HERE / name, build(rows, case), allow_empty_object_text=True)
        print(f"wrote {name}: {count} rows")


# pytest imports every .py file under tests/; write the files only when run as a script.
if __name__ == "__main__":
    main()
