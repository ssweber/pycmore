"""Build the Q2 CLICK nickname CSV with pyclickplc.

Run: uv run --no-project --with pyclickplc python q2_make_click_csv.py

The script writes q2_click_nicknames.csv beside itself: eight slot-name nicknames, and an
address comment on two of them.
"""

from pathlib import Path

ROWS = [
    ("X001", "X001_LBL", "Start button, NO"),
    ("Y001", "Y001_LBL", ""),
    ("C1", "BIT_01", ""),
    ("DS1", "NUM_01", 'Speed "set" value'),
    ("DD1", "NUM_02", ""),
    ("DF1", "REAL_01", ""),
    ("TXT1", "TEXT_01", ""),
    ("T1", "TMR_01", ""),
]


def main() -> None:
    # pytest imports every .py file under tests/, and pycmore does not depend on pyclickplc.
    from pyclickplc import AddressRecord, write_csv

    records = [AddressRecord.from_address(a, nickname=n, comment=c) for a, n, c in ROWS]
    out = Path(__file__).with_name("q2_click_nicknames.csv")
    print("rows written:", write_csv(out, records))


if __name__ == "__main__":
    main()
