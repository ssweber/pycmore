"""Round-trip candidates for tags."""

from __future__ import annotations

from pycmore.tags import Tag


def build_candidate_tags() -> list[Tag]:
    """Return tags for the live round trip (#16), built in code with cases no fixture holds.

    The tags cover:

    - Every data type, on DEV001 and as an internal tag, with an empty `address` on the
      internal ones.
    - Tag names with a comma, a double quote, a leading digit, only digits, a number in
      exponent form, leading zeros, a hexadecimal form, an inner space and non-ASCII letters
      that cp1252 has. Jet's text driver could read a column of such names as numbers.
    - A tag name of 32 characters and an `Ascii_String` tag with 255 characters.
    - Retentive on an internal tag.

    The limits of C-more are not known: the longest tag name, the largest `Ascii_String`
    length and which of these names C-more refuses. The round trip finds them out. Names
    that C-more may refuse sit in the last tags so that a refusal is easy to trace.
    """

    def plc(name: str, data_type: str, address: str, data_count: int = 1) -> Tag:
        return Tag(
            name, data_type, address, device_name="DEV001", protocol_id=113, data_count=data_count
        )

    return [
        plc("Cand Bit", "Discrete", "X001"),
        plc("Cand S16", "Signed_int_16", "DS100"),
        plc("Cand S32", "Signed_int_32", "DD101"),
        plc("Cand U16", "Unsigned_int_16", "DH102"),
        plc("Cand U32", "Unsigned_int_32", "DD103"),
        plc("Cand BCD16", "BCD_int_16", "DS104"),
        plc("Cand BCD32", "BCD_int_32", "DD105"),
        plc("Cand Float", "Floating_PT_32", "DF106"),
        plc("Cand Text", "Ascii_String", "TXT107", 255),
        Tag("Cand Int Bit", "Discrete", retentive=True),
        Tag("Cand Int S16", "Signed_int_16"),
        Tag("Cand Int U32", "Unsigned_int_32", retentive=True),
        Tag("Cand Int Float", "Floating_PT_32"),
        Tag("Cand Int Text", "Ascii_String", data_count=1),
        plc("Cand, comma", "Discrete", "C200"),
        plc('Cand "quote"', "Discrete", "C201"),
        plc('Cand ", both', "Discrete", "C202"),
        plc("Cand Größe Ñandú €", "Signed_int_16", "DS203"),
        plc("Cand  double  space", "Signed_int_16", "DS204"),
        plc("1Cand", "Signed_int_16", "DS205"),
        plc("007", "Signed_int_16", "DS206"),
        plc("1E5", "Signed_int_16", "DS207"),
        plc("0x1F", "Signed_int_16", "DS208"),
        plc("12345", "Signed_int_16", "DS209"),
        plc("X" * 32, "Signed_int_16", "DS210"),
    ]
