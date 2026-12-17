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
    - A tag name of 32 characters, and `Ascii_String` tags of 128 and 2 characters.
    - Retentive on an internal tag.

    C-more accepted every tag. It refused an `Ascii_String` tag of 255 characters ("No. of
    characters must be between 2 and 128.") and one of 1 character ("No. of characters must
    be an even number."). `build_limit_tags` holds the cases at and past those limits.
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
        plc("Cand Text", "Ascii_String", "TXT107", 128),
        Tag("Cand Int Bit", "Discrete", retentive=True),
        Tag("Cand Int S16", "Signed_int_16"),
        Tag("Cand Int U32", "Unsigned_int_32", retentive=True),
        Tag("Cand Int Float", "Floating_PT_32"),
        Tag("Cand Int Text", "Ascii_String", data_count=2),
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


def build_limit_tags() -> list[Tag]:
    """Return tags at and one past the limits that C-more showed in live runs, and one more.

    A tag name holds up to 128 characters. An `Ascii_String` tag holds an even number of
    characters from 2 to 128. The last tag is a PLC tag with Retentive on.
    """
    names = [Tag("a" * 128, "Signed_int_16"), Tag("b" * 129, "Signed_int_16")]
    texts = [
        Tag(f"Limit text {count}", "Ascii_String", data_count=count) for count in (0, 1, 3, 129)
    ]
    retentive = Tag("Limit PLC retentive", "Discrete", "C400", "DEV001", 113, retentive=True)
    return names + texts + [retentive]


def build_project_tags() -> list[Tag]:
    """Return the tags that the event and message candidates name.

    They have the names, data types and addresses of tags in `fixture.cmpv`. A round trip on
    a base project imports them first with ``--pre``, because an event or an embedded value
    needs its tag to exist.
    """
    return [
        Tag('Bit "Q"', "Discrete", "C3", "DEV001", 113),
        Tag("Timer Done", "Discrete", "T4", "DEV001", 113),
        Tag("Speed SP", "Signed_int_16", "DS7", "DEV001", 113),
        Tag("Total Count", "Signed_int_32", "DD9", "DEV001", 113),
        Tag("Int Text", "Ascii_String", data_count=12),
    ]


#: Tag names that a reader which guesses column types could take for numbers.
NUMBER_LIKE = ("007", "12345", "1E3", "0x1F", "00042", "2E5", "-5", "1.50", "98765", "0E0")


def build_jet_tags() -> list[Tag]:
    """Return tags that test how C-more's CSV import types the columns.

    Jet's text driver types a column from its first rows, 8 by default. Without IMEX it can
    read a cell of another type as empty. The first nine tags are internal tags, so the
    `Address` column is empty in those rows, and their names look like numbers. Then come
    PLC tags with text names, and at the end PLC tags whose names look like numbers again.
    """
    early = [Tag(name, "Signed_int_16") for name in NUMBER_LIKE[:9]]
    middle = [Tag(f"Jet text {i}", "Discrete", f"C{300 + i}", "DEV001", 113) for i in range(1, 11)]
    late = [
        Tag(f"{name}9", "Signed_int_16", f"DS{400 + i}", "DEV001", 113)
        for i, name in enumerate(NUMBER_LIKE)
    ]
    return early + middle + late
