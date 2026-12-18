"""Write the Language Edit files of the OffText probe (issue #39) from dataclasses.

    uv run python -m tests.offtext_candidates OUT

Each case imports one Language Edit file into a copy of
`tests/fixtures/cmore/v9.03/fixture.cmpv` with `devtools/cmore_runner.py pipeline`. The file
holds one row of `Lamp_Run`, an indicator lamp on screen 1 of the fixture. In the fixture,
`Lamp_Run` has these texts:

- OnText: `Running` in Language1, `On` in Language2 to Language9.
- OffText: `Idle` in Language1, `Off` in Language2 to Language9.
- LabelText: `BUTTON/IND` in all nine languages.

`CASES` maps each case to its row. The run exports Language Edit first, then the Tag Name
Database, the Event Manager in the Simple layout and the Message Database. The expected rows
of the other kinds are none, because the run imports nothing into them (`EXPECT`).
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path

from pycmore import (
    LANGUAGE_COUNT,
    format_events_xls,
    format_language_xls,
    format_messages_xls,
    format_tags_csv,
)
from pycmore.language import LanguageKey, LanguageRow

SCREEN = "Screen 1"
LAMP = "Lamp_Run"

#: Language2 to Language9 of `pipeline_language_offtext`'s OffText row.
_OTHERS = ("Lampe aus", *(f"Sprache {n}" for n in range(3, LANGUAGE_COUNT + 1)))


def _row(prop: str, *texts: str) -> LanguageRow:
    return LanguageRow(LanguageKey(SCREEN, LAMP, prop), texts)


#: Each case's row and whether its Language1 is empty.
CASES: dict[str, tuple[LanguageRow, bool]] = {
    # The OffText row of `pipeline_language_offtext`: all nine texts change.
    "offtext_all": (_row("OffText", "Lamp off", *_OTHERS), False),
    # Language1 changes, and Language2 to Language9 keep the fixture's texts.
    "offtext_l1": (_row("OffText", "Lamp off", *["Off"] * 8), False),
    # Language1 keeps the fixture's text, and Language2 to Language9 change.
    "offtext_others": (_row("OffText", "Idle", *_OTHERS), False),
    # Every text is empty.
    "offtext_empty": (_row("OffText", *[""] * LANGUAGE_COUNT), True),
    # The fixture's texts, unchanged.
    "offtext_same": (_row("OffText", "Idle", *["Off"] * 8), False),
    # The LabelText's Language1 changes.
    "labeltext_l1": (_row("LabelText", "Lamp label", *["BUTTON/IND"] * 8), False),
    # The OnText's Language1 changes. The control: the pipeline run of issue #17 changed
    # OnText rows and ran to the end.
    "ontext_l1": (_row("OnText", "Lamp on", *["On"] * 8), False),
}


def case_file(case: str) -> bytes:
    """Return the Language Edit file of *case*."""
    row, empty = CASES[case]
    return format_language_xls([row], allow_empty_object_text=empty)


#: The exports that each run checks, in the order that the runner makes them, and the file of
#: expected rows. ``language`` is filled in per case.
EXPECT: list[tuple[str, str]] = [
    ("language", "expect_language_{case}.xls"),
    ("tags", "expect_tags.csv"),
    ("events-simple", "expect_events_simple.xls"),
    ("messages", "expect_messages.xls"),
]

FILES: dict[str, Callable[[], bytes]] = {
    "expect_tags.csv": lambda: format_tags_csv([]).encode("cp1252"),
    "expect_events_simple.xls": lambda: format_events_xls([]),
    "expect_messages.xls": lambda: format_messages_xls([]),
    # For the case that imports C-more's own export, `fixture_language.XLS`, unchanged.
    "expect_language_none.xls": lambda: format_language_xls([]),
}
for _case in CASES:
    FILES[f"{_case}.xls"] = lambda case=_case: case_file(case)
    # The export after the import must hold the case's row. It is the same file.
    FILES[f"expect_language_{_case}.xls"] = lambda case=_case: case_file(case)


def write_files(out: Path) -> list[Path]:
    """Write every file of `FILES` to the folder *out* and return their paths."""
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, build in FILES.items():
        path = out / name
        path.write_bytes(build())
        paths.append(path)
    return paths


if __name__ == "__main__":
    for written in write_files(Path(sys.argv[1])):
        print(written)
