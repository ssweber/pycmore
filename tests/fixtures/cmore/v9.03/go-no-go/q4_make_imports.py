"""Build the Q4 Language Edit import files from the Language Edit export they start from.

Run from the repo root: uv run python tests/fixtures/cmore/v9.03/go-no-go/q4_make_imports.py

The script reads q4_07_paste_empty_screen.XLS with pycmore._xls.read_text_xls and writes three
files beside this script with pycmore._xls.write_xls. Each changes Language1 of two rows, so that the
export after the import shows which rows C-more matched:
- q4_import_a_reordered.xls: the data rows in reverse order, Key4 as exported.
- q4_import_b_renumbered.xls: rows in order, Key4 reversed (the first data row gets the last
  number).
- q4_import_c_blank_key4.xls: rows in order, Key4 blank in the two changed rows.
"""

from pathlib import Path

from pycmore._xls import read_text_xls, write_xls

HERE = Path(__file__).parent
KEY4 = 12
TARGETS = (("Main Panel", "PB_Pump", "OnText"), ("Screen 2", "PB_Pump", "OnText"))


def _change(rows: list[list[str]], tag: str, blank_key4: bool = False) -> None:
    done = set()
    for row in rows:
        key = (row[0], row[1], row[2])
        if key in TARGETS:
            row[3] = f"{tag} {key[0]} {key[1]}"
            if blank_key4:
                row[KEY4] = ""
            done.add(key)
    if done != set(TARGETS):
        raise SystemExit(f"rows not found: {set(TARGETS) - done}")


def main() -> None:
    sheet, rows = read_text_xls(HERE / "q4_07_paste_empty_screen.XLS")
    head, data = rows[:2], rows[2:]

    a = [list(r) for r in reversed(data)]
    _change(a, "A")
    write_xls(HERE / "q4_import_a_reordered.xls", sheet, head + a)

    b = [list(r) for r in data]
    numbers = [r[KEY4] for r in data]
    for row, number in zip(b, reversed(numbers), strict=True):
        row[KEY4] = number
    _change(b, "B")
    write_xls(HERE / "q4_import_b_renumbered.xls", sheet, head + b)

    c = [list(r) for r in data]
    _change(c, "C", blank_key4=True)
    write_xls(HERE / "q4_import_c_blank_key4.xls", sheet, head + c)
    print(f"wrote sheet {sheet!r}, {len(data)} data rows in each of 3 files")


# pytest imports every .py file under tests/; write the files only when run as a script.
if __name__ == "__main__":
    main()
