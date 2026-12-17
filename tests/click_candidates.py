"""Round-trip candidate for the CLICK preset."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pyclickplc import AddressRecord


def build_candidate_records() -> list[AddressRecord]:
    """Return CLICK records for the live round trip (#16), built in code.

    Write them with pyclickplc's `write_csv` and import the file through the CLICK preset.
    The records cover:

    - Every bank that a C-more-written file shows, at its first address and its last.
    - A nickname with a comma, a double quote, non-ASCII letters that cp1252 has, an inner
      double space, a leading digit and only digits.
    - A nickname of 24 characters, which is the longest that CLICK accepts.
    - An address comment with a comma and a double quote, a non-default Retentive flag and
      an initial value, none of which the preset imports.

    C-more's limits are not known: the longest tag name, which of these names it refuses,
    and the `DataCount` of a `TXT` tag other than 40. The round trip finds them out.
    """
    from pyclickplc import AddressRecord

    def rec(
        address: str,
        nickname: str,
        comment: str = "",
        initial_value: str = "",
        retentive: bool | None = None,
    ) -> AddressRecord:
        return AddressRecord.from_address(
            address,
            nickname=nickname,
            comment=comment,
            initial_value=initial_value,
            retentive=retentive,
        )

    return [
        rec("X001", "Cand X first"),
        rec("X816", "Cand X last"),
        rec("Y001", "Cand Y first"),
        rec("Y816", "Cand Y last"),
        rec("C1", "Cand C first"),
        rec("C2000", "Cand C last"),
        rec("T1", "Cand T first"),
        rec("T500", "Cand T last"),
        rec("DS1", "Cand DS first", initial_value="-32768", retentive=False),
        rec("DS4500", "Cand DS last", initial_value="32767"),
        rec("DD1", "Cand DD first", initial_value="-2147483648"),
        rec("DD1000", "Cand DD last", retentive=False),
        rec("DF1", "Cand DF first", initial_value="1.5"),
        rec("DF500", "Cand DF last"),
        rec("TXT1", "Cand TXT first", initial_value="A"),
        rec("TXT1000", "Cand TXT last"),
        rec("C10", "Cand, comma", comment='A comment, with "quotes"'),
        rec("C11", 'Cand "quote"'),
        rec("C12", "Cand Größe Ñandú"),
        rec("C13", "Cand  double  space"),
        rec("C14", "1Cand"),
        rec("C15", "007"),
        rec("C16", "N" * 24),
        rec("DS10", "Cand non-default retentive", retentive=False),
        rec("C18", "Cand retentive bit", retentive=True),
    ]
