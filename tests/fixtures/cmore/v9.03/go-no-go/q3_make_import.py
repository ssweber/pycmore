"""Build the Q3 Language Edit import file from the Language Edit export it started from.

Run from the repo root: uv run python tests/fixtures/cmore/v9.03/go-no-go/q3_make_import.py

The script reads q3_language_before.XLS with pycmore._xls.read_text_xls, changes three texts and
writes q3_language_import.xls beside this script with pycmore._xls.write_xls:
- Language1 of Screen 1 / PB_Pump / OnText: "Pump On" -> "Pump On (L1 import)"
- Language1 of <Message> 8: "Tank level low, check valve" -> "Tank low (L1 import)"
- Language2 of Screen 1 / PB_Fan / OnText: "On" -> "Läuft (L2 import)"
"""

from pathlib import Path

from pycmore._xls import read_text_xls, write_xls

HERE = Path(__file__).parent
CHANGES = {
    ("Screen 1", "PB_Pump", "OnText", "Language1"): "Pump On (L1 import)",
    ("<Message>", "8", "Text", "Language1"): "Tank low (L1 import)",
    ("Screen 1", "PB_Fan", "OnText", "Language2"): "Läuft (L2 import)",
}


def main() -> None:
    sheet, rows = read_text_xls(HERE / "q3_language_before.XLS")
    header = rows[0]
    done = set()
    for row in rows[1:]:
        for col, name in enumerate(header):
            key = (row[0], row[1], row[2], name)
            if key in CHANGES:
                row[col] = CHANGES[key]
                done.add(key)
    if done != set(CHANGES):
        raise SystemExit(f"rows not found: {set(CHANGES) - done}")
    write_xls(HERE / "q3_language_import.xls", sheet, rows)
    print(f"wrote sheet {sheet!r}, {len(rows)} rows, {len(done)} changes")


# pytest imports every .py file under tests/; write the file only when run as a script.
if __name__ == "__main__":
    main()
