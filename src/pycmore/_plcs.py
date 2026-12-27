"""The addresses of five more kinds of PLC: DirectLOGIC, Do-more, Modbus, MicroLogix and Siemens S7.

A project stores an address in four cells, and the driver of the PLC decides how C-more splits the text. `parse` returns
the cells of a text, and `address_text` the text of the cells. The table in `docs/formats/tags.md` has an example of
each form, from the imports and exports of C-more 9.03, the EA9 editor 6.80 and C-more Micro 4.51.

An import of C-more accepts more than its dialog "Tag Name - Add" offers. For example, it accepts the bit 16 of a word.
`parse` and `check_address` accept only what the dialog offers. The one exception is a bit of the word in a timer, a
counter or a control block of a MicroLogix, such as `T4:0.ACC/03`.

They also accept only a spelling that C-more was seen to read. `tests/fixtures/cmore/v9.03/plcs/plcs_spellings.json` has
those spellings with their cells. For any other one, the message says what to write.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from types import MappingProxyType

from ._common import shown, too_long
from .tags import DO_MORE_PROTOCOL, MODBUS_TCP, Cells, Place, Tag, TagDataType

T = TagDataType

#: What a project stores in `Bit` or `Flag` if the address has none.
NONE = 255
K_SEQUENCE, ECOM = 100, 111
MICROLOGIX = 407
S7_ETHERNET = 903

_BIT = (T.DISCRETE,)
_TEXT = (T.ASCII_STRING,)
_WORD = (T.SIGNED_INT_16, T.UNSIGNED_INT_16, T.BCD_INT_16)
_UNSIGNED_WORD = (T.UNSIGNED_INT_16, T.SIGNED_INT_16, T.BCD_INT_16)
_DOUBLE = (T.SIGNED_INT_32, T.UNSIGNED_INT_32, T.BCD_INT_32)
_NUMBERS = (*_WORD, *_DOUBLE)
_ALL = (*_NUMBERS, T.FLOATING_PT_32, *_TEXT)


@dataclass(frozen=True)
class Memory:
    """What the dialog "Tag Name - Add" of C-more offers for a memory type."""

    #: The data types of a whole address. For a Do-more, the first one is that of its own export.
    types: tuple[TagDataType, ...]
    #: The lowest and the highest number of an address, for each range.
    ranges: tuple[tuple[int, int], ...]
    #: How many bits a `Discrete` tag can choose from.
    bits: int = 0
    #: Whether the numbers of the addresses and of the bits are octal.
    octal: bool = False
    #: For a Do-more, how many characters C-more gives a string of this type.
    characters: int = 0
    #: For a Do-more, whether a panel cannot write the address. This is what the help of C-more says.
    read_only: bool = False


@dataclass(frozen=True)
class Plc:
    """A kind of PLC. `split` returns the memory type and the address in a text without a bit, and the flag."""

    name: str
    examples: str
    memories: Mapping[str, Memory]
    split: Callable[[Plc, str], tuple[str, str, int] | None]


def _octal(*ranges: tuple[str, str]) -> tuple[tuple[int, int], ...]:
    return tuple((int(low, 8), int(high, 8)) for low, high in ranges)


def _memory(plc: Plc, name: str) -> str | None:
    """Return the memory type *name* of *plc* in the letters that C-more stores, or None."""
    return next((each for each in plc.memories if each.casefold() == name.casefold()), None)


# -------------------------------------------------------------------------- the forms of an address

_LETTERS_NUMBER = re.compile(r"([A-Za-z]+)([0-9]+)(?:\.([A-Za-z]+))?")


def _split_number(plc: Plc, text: str) -> tuple[str, str, int] | None:
    """Split `V2010`, and `T0.Done` of a Do-more, which C-more stores as the address 0 of the type `T.Done`."""
    if (match := _LETTERS_NUMBER.fullmatch(text)) is None:
        return None
    name, number, part = match.groups()
    if part and plc is not _DO_MORE:
        return None
    memory = _memory(plc, name if part is None else f"{name}.{part}")
    if memory is not None:
        return memory, number, NONE
    # A nickname of a Do-more can be for a whole timer, and a tag cannot.
    known = [each.partition(".") for each in plc.memories]
    parts = [
        f"{start}{number}{dot}{end}" for start, dot, end in known if dot and start == name.upper()
    ]
    if parts:
        raise ValueError(
            f"{text} is not an address that C-more has. Write one part of {name}{number}: {', '.join(parts)}"
        )
    if plc is _DO_MORE:
        raise ValueError(
            f"{text!r} is not an address of the built-in memory of a Do-more. Examples are {plc.examples}. The C-more "
            "driver that pycmore uses cannot reach a block that you added in Do-more Designer"
        )
    return None


def _split_modbus(plc: Plc, text: str) -> tuple[str, str, int] | None:
    """Split `40001` into the type 4 and the address 0001. C-more keeps the zeros."""
    # C-more Micro writes the character ' before the address in its export.
    text = text.removeprefix("'")
    if not re.fullmatch("[0-9]{2,}", text) or text[0] not in plc.memories:
        return None
    return text[0], text[1:], NONE


# A spreadsheet removes the zeros at the start of a Modbus address, and the result can be another address. So `push`
# writes one with 5 or 6 digits. An import of C-more 9.03 also reads 0001 and 4000003, and a project can have them.
_MODBUS_NUMBER = re.compile(r"'?([0-9]+)(/.*)?")
_DIGITS = (5, 6)


def _length_problem(text: str) -> str | None:
    """Return why the Modbus address *text* has the wrong number of digits, or None."""
    match = _MODBUS_NUMBER.fullmatch(text)
    if match is None or len(match[1]) in _DIGITS:
        return None
    many = "1 digit" if len(match[1]) == 1 else f"{len(match[1])} digits"
    why = (
        f"{match[1]} has {many}, and pycmore writes a Modbus address with 5 or 6, such as 00001 and "
        "40010"
    )
    if len(match[1]) < min(_DIGITS):
        # The first digit is the type. So 12 can be 00012 or 10002, and only the user knows.
        why += (
            ". A spreadsheet removes the zeros at the start of an address. Look the address up in C-more, and write "
            "all its digits"
        )
    return why


def _number(address: str) -> str:
    """Return the Modbus address *address* without its bit."""
    return address.partition("/")[0]


def modbus_by_number(tags: Iterable[Tag]) -> dict[str, list[Tag]]:
    """Return the Modbus tags in *tags* by their numbers without the zeros at the start."""
    found: dict[str, list[Tag]] = {}
    for tag in tags:
        if tag.device is not None and tag.device.protocol == MODBUS_TCP:
            found.setdefault(_number(tag.address).lstrip("0"), []).append(tag)
    return found


def _usual(tag: Tag) -> Tag | None:
    """Return *tag* with 5 or 6 digits in its Modbus address, or None if it has them. `0001` becomes `00001`."""
    number = _number(tag.address)
    if too_long(number) or not re.fullmatch("[0-9]{2,}", number) or len(number) in _DIGITS:
        return None
    return replace(
        tag, address=f"{number[0]}{int(number[1:]):04}{tag.address.removeprefix(number)}"
    )


def _has(held: Iterable[Tag], tag: Tag) -> bool:
    return any((each.device, each.address) == (tag.device, tag.address) for each in held)


def digits_problem(old: Tag | None, tag: Tag, by_number: Mapping[str, list[Tag]]) -> str | None:
    """Return what the tags of the project say against the digits of *tag*, which a push adds or changes, or None.

    `012345` and `12345` are both Modbus addresses, of a coil and of a discrete input. The text alone does not show
    that a spreadsheet removed the zero. *old* is the tag of the project with the same name. *by_number* comes from
    `modbus_by_number`.
    """
    if tag.device is None or tag.device.protocol != MODBUS_TCP or too_long(tag.address):
        return None
    if old is not None and _has([old], tag):
        return None
    held = by_number.get(_number(tag.address).lstrip("0"), [])
    longer = {
        each.address
        for each in held
        if each.address != tag.address and each.address.lstrip("0") == tag.address
    }
    if old is not None and old.address in longer:
        longer = {old.address}
    # A coil is always Discrete, so a tag with another data type did not lose a zero.
    if longer and tag.data_type == TagDataType.DISCRETE:
        right = " or ".join(sorted(longer))
        why = (
            f"the project has the address {right}, and {tag.address} is the same without the zeros at the start. A "
            f"spreadsheet probably removed them. Write {right}"
        )
        if len(_number(tag.address)) in _DIGITS:
            why += f". If you want {tag.address}, add or change the tag in C-more, then pull again"
        return why
    usual = _usual(tag)
    number = _number(tag.address)
    if usual is None or _has(held, tag) or all(_number(each.address) != number for each in held):
        return None
    # The project has this number, so its meaning is known.
    return check_address(usual) or (
        f"{number} has {len(number)} digits, and pycmore writes a Modbus address with 5 or 6. Write {usual.address}"
    )


def to_check(tag: Tag, by_number: Mapping[str, list[Tag]]) -> Tag:
    """Return *tag*. If the project has its Modbus address with another number of digits, return it with 5 or 6.

    C-more stored `0001`, so its tag keeps it, and another tag can have it too. The other checks still hold.
    """
    usual = _usual(tag) if tag.device and tag.device.protocol == MODBUS_TCP else None
    held = by_number.get(_number(tag.address).lstrip("0"), [])
    return usual if usual is not None and _has(held, tag) else tag


#: The parts of a timer, a counter and a control block of a MicroLogix. The number is what C-more stores in `Flag`.
_FLAGS: Mapping[str, int] = MappingProxyType(
    {
        name: number
        for number, name in enumerate(
            "EN TT DN CU CD OV UN EU EM ER UL IN FD ACC PRE LEN POS".split()
        )
    }
)
_FLAG_NAMES = {number: name for name, number in _FLAGS.items()}
#: The bits and the words that the dialog offers for each of them. The dialog offers no part of another file.
_PARTS = MappingProxyType(
    {
        "T": (("EN", "TT", "DN"), ("ACC", "PRE")),
        "C": (("DN", "CU", "CD", "OV", "UN"), ("ACC", "PRE")),
        "R": (("EN", "DN", "EU", "EM", "ER", "UL", "IN", "FD"), ("LEN", "POS")),
    }
)
#: The numbers of the files.
_FILES = MappingProxyType(
    {
        "B": ((3, 3), (9, 255)),
        "N": ((7, 7), (9, 255)),
        "T": ((4, 4), (9, 255)),
        "C": ((5, 5), (9, 255)),
        "R": ((6, 6), (9, 255)),
        "F": ((8, 255),),
        "L": ((9, 255),),
        "ST": ((9, 255),),
    }
)
#: The files that exist once: how C-more writes the start of the address, and the numbers that people write for the
#: file. An `I` or an `O` has the slot after the colon, and its word after the period.
_ONLY_FILES = MappingProxyType({"O": ("", (0,)), "I": ("1", (1,)), "S": ("", (0, 2))})
_FILE = re.compile(r"([A-Za-z]+)([0-9]*):([0-9]+)(?:\.([0-9]+))?(?:\.([A-Za-z]+))?")
_MOST_SLOT = 30
#: C-more 9.03 and EA9 refuse an `ST` address with 84 characters, though their message says 128.
_MOST_ST = 82


def _split_file(plc: Plc, text: str) -> tuple[str, str, int] | None:
    """Split `N7:0`, `I1:0.0` and `T4:0.DN`."""
    match = _FILE.fullmatch(text)
    if match is None or (memory := _memory(plc, match[1])) is None:
        return None
    _, file, element, word, part = match.groups()
    start = f"{memory}{file}:{element}"
    if memory in _ONLY_FILES:
        written, known = _ONLY_FILES[memory]
        if file and int(file) not in known:
            raise ValueError(
                f"C-more has one file for {memory} and writes it as {memory}{written}, so {text} is not an address"
            )
        file = written
    elif not file:
        return None
    elif not _inside(int(file), _FILES[memory]):
        raise ValueError(
            f"{memory}{file} is not a file that C-more has for {memory}. Its number must be "
            f"{_ranges(_FILES[memory])}"
        )
    else:
        file = str(int(file))
    if memory in ("I", "O"):
        if int(element) > _MOST_SLOT:
            raise ValueError(f"{text} has the slot {element}. It must be 0 to {_MOST_SLOT}")
        _check_digits(text, element, str(_MOST_SLOT))
    elif word is not None:
        return None
    if part is None:
        flag = NONE
    elif memory not in _PARTS:
        raise ValueError(
            f"C-more offers no part of {start}, such as {part}. Only {', '.join(_PARTS)} have parts"
        )
    elif part.upper() not in (*_PARTS[memory][0], *_PARTS[memory][1]):
        raise ValueError(
            f"C-more offers no part {part} of {start}. The parts are {_part_names(memory)}"
        )
    else:
        flag = _FLAGS[part.upper()]
    return memory, f"{file}:{element}" + ("" if word is None else f".{word}"), flag


def _part_names(memory: str) -> str:
    return ", ".join((*_PARTS[memory][0], *_PARTS[memory][1]))


_BLOCK = re.compile(r"(DB\.DB[A-Z]+(?:\.[A-Z]+)?)([0-9]+\.[0-9]+)", re.IGNORECASE)
_MOST_BLOCK = 65535


def _split_s7(plc: Plc, text: str) -> tuple[str, str, int] | None:
    """Split `DB.DBW1.2`, the word at 2 in the data block 1, and `MW10`."""
    if (match := _BLOCK.fullmatch(text)) is None:
        return _split_number(plc, text)
    if (memory := _memory(plc, match[1])) is None:
        return None
    block = int(match[2].partition(".")[0])
    if not 1 <= block <= _MOST_BLOCK:
        raise ValueError(f"{text} has the data block {block}. It must be 1 to {_MOST_BLOCK}")
    _check_digits(text, match[2].partition(".")[0], str(_MOST_BLOCK))
    return memory, match[2], NONE


# -------------------------------------------------------------------------- the tables of the drivers

_DL_V = _octal(("0", "41117"), ("41140", "41157"), ("41200", "41237"))
_DIRECT_LOGIC = Plc(
    "a DirectLOGIC",
    "X0, V2000 and V2010/03(03)",
    MappingProxyType(
        {
            **{
                name: Memory(_BIT, _octal(("0", high)), octal=True)
                for name, high in (
                    *(("X", "1777"), ("Y", "1777"), ("C", "3777"), ("S", "1777"), ("T", "377")),
                    *(("CT", "377"), ("GX", "3777"), ("GY", "3777"), ("SP", "777")),
                )
            },
            "V": Memory(_ALL, _DL_V, 16, True),
        }
    ),
    _split_number,
)

_16 = ((0, 65535),)
_FROM_1 = ((1, 65535),)
_CLOCK_WORDS = "Year Month Day DayOfWeek Hour Minutes Second".split()
_DO_MORE = Plc(
    "a Do-more",
    "X0, V10, V10/03 and T0.Done",
    MappingProxyType(
        {
            **dict.fromkeys(("X", "Y", "C", "ST"), Memory(_BIT, _16)),
            **dict.fromkeys(("DLX", "DLY", "DLC"), Memory(_BIT, _16, octal=True)),
            **dict.fromkeys(("MI", "MC"), Memory(_BIT, _FROM_1)),
            "V": Memory(_UNSIGNED_WORD, _16, 16),
            "N": Memory(_WORD, _16, 16),
            "DLV": Memory(_UNSIGNED_WORD, _16, 16, True),
            **dict.fromkeys(("MIR", "MHR"), Memory(_WORD, _FROM_1, 16)),
            "PL": Memory((T.UNSIGNED_INT_16,), _16, 16),
            **dict.fromkeys(("WX", "WY"), Memory(_WORD, _16)),
            "D": Memory(_DOUBLE, _16, 32),
            "DST": Memory((T.SIGNED_INT_32,), _16),
            "R": Memory((T.FLOATING_PT_32,), _16),
            "SS": Memory(_TEXT, _16, characters=64),
            "SL": Memory(_TEXT, _16, characters=128),
            **dict.fromkeys(
                ("LastMSG", "LastERR"), Memory(_TEXT, _16, characters=128, read_only=True)
            ),
            **{
                f"{name}.{part}": Memory(_BIT, _16, read_only=True)
                for name, parts in (
                    ("T", "Done Zero Timing Reset"),
                    ("CT", "Done Zero Reset DnDone"),
                )
                for part in parts.split()
            },
            **dict.fromkeys(("T.Acc", "CT.Acc"), Memory((T.SIGNED_INT_32,), _16)),
            **{
                f"{clock}.{part}": Memory((data,), _16, read_only=clock == "SDT")
                for clock in ("SDT", "UDT")
                for data, parts in (
                    (T.SIGNED_INT_32, ("Date", "Time")),
                    (T.UNSIGNED_INT_16, _CLOCK_WORDS),
                )
                for part in parts
            },
        }
    ),
    _split_number,
)

_MODBUS = Plc(
    "a Modbus device",
    "00001, 40001 and 40001/03",
    MappingProxyType(
        {
            **dict.fromkeys("01", Memory(_BIT, ((1, 65536),))),
            **dict.fromkeys("34", Memory(_ALL, ((1, 65536),), 16)),
        }
    ),
    _split_modbus,
)

_8 = ((0, 255),)
_MICROLOGIX = Plc(
    "a MicroLogix",
    "N7:0, B3:0/01 and T4:0.DN",
    MappingProxyType(
        {
            **dict.fromkeys(("B", "N", "S"), Memory((*_NUMBERS, *_TEXT), _8, 16)),
            **dict.fromkeys(("I", "O"), Memory((*_NUMBERS, *_TEXT), _8, 128)),
            "L": Memory((*_NUMBERS, *_TEXT), _8, 32),
            "F": Memory(_ALL, _8, 32),
            "ST": Memory(_TEXT, _8),
            # These bits are those of one word, such as ACC.
            **dict.fromkeys(_PARTS, Memory((*_NUMBERS, *_TEXT), _8, 16)),
        }
    ),
    _split_file,
)

_S7 = Plc(
    "a Siemens S7",
    "MW10, M10/03, DB.DBW1.2 and DB.DBX1.0/03",
    MappingProxyType(
        {
            **dict.fromkeys(("I", "Q", "M", "DB.DBX"), Memory((), _16, 8)),
            **dict.fromkeys(("IB", "QB", "MB"), Memory(_ALL, _16)),
            **dict.fromkeys(("IW", "QW", "MW", "DB.DBW"), Memory(_ALL, ((0, 65534),))),
            **dict.fromkeys(("ID", "QD", "MD", "DB.DBD"), Memory(_ALL, ((0, 65532),))),
            **dict.fromkeys(("T", "C"), Memory(_ALL, _8)),
            **dict.fromkeys(("DB.DBB", "DB.DBB.Char", "DB.DBB.String"), Memory(_ALL, _16)),
        }
    ),
    _split_s7,
)

#: The PLCs by the numbers of their drivers.
PLCS: Mapping[int, Plc] = MappingProxyType(
    {
        ECOM: _DIRECT_LOGIC,
        K_SEQUENCE: _DIRECT_LOGIC,
        DO_MORE_PROTOCOL: _DO_MORE,
        MODBUS_TCP: _MODBUS,
        MICROLOGIX: _MICROLOGIX,
        S7_ETHERNET: _S7,
    }
)


# -------------------------------------------------------------------------- from cells to text and back


def _inside(number: int, ranges: tuple[tuple[int, int], ...]) -> bool:
    return any(low <= number <= high for low, high in ranges)


def _ranges(ranges: tuple[tuple[int, int], ...], octal: bool = False) -> str:
    """Return *ranges* for a message."""
    form = "o" if octal else "d"
    texts = [f"{a:{form}}" if a == b else f"{a:{form}} to {b:{form}}" for a, b in ranges]
    return " or ".join(filter(None, (", ".join(texts[:-1]), texts[-1])))


def _check_digits(text: str, number: str, most: str) -> None:
    """Raise ValueError if *number*, a part of the address *text*, has more digits than *most*, the highest number."""
    if len(number) > len(most):
        raise ValueError(
            f"{text} has too many zeros. {number} must have at most {len(most)} digits"
        )


def address_text(protocol: int, cells: Cells) -> str:
    """Return the address of *cells* as C-more exports it for a PLC with the driver *protocol*.

    There is one difference. C-more exports the bit 3 of `T4:0.ACC` as `T4:0/03.ACC`, and its import then reads the bit
    3 of `T4:0`. This function writes `T4:0.ACC/03`, which the import reads as the right address.
    """
    plc = PLCS[protocol]
    memory, address, bit, flag = cells.memory, cells.address, cells.bit, cells.flag
    name, dot, part = memory.partition(".")
    text = f"{name}{address}.{part}" if dot and plc is _DO_MORE else f"{memory}{address}"
    if flag != NONE:
        text += f".{_FLAG_NAMES.get(flag, flag) if plc is _MICROLOGIX else flag}"
    if bit != NONE:
        text += f"/{_bit_text(bit, _counts_in_octal(plc, memory))}"
    return text


def _counts_in_octal(plc: Plc, memory: str) -> bool:
    """Return whether C-more shows the bits of *memory* in octal too."""
    found = plc.memories.get(memory)
    return found is not None and found.octal and found.bits > 0


def _bit_text(bit: int, octal: bool) -> str:
    return f"{bit:02}({bit:02o})" if octal else f"{bit:02}"


_BIT_AT_END = re.compile(r"(.*?)(?:/([0-9]+)(?:\(([0-7]+)\))?)?")


def parse(protocol: int, text: str) -> Cells:
    """Return how C-more stores the address *text* of a PLC with the driver *protocol*.

    Raises:
        ValueError: C-more does not have the address, its import would read another address than the text says, or no one
            has seen C-more read this spelling. The message says why and does not end in a period.
    """
    is_do_more = PLCS[protocol] is _DO_MORE
    cells = do_more_cells(text) if is_do_more and ":" in text else _read(protocol, text)
    right = address_text(protocol, cells)
    # C-more's import reads O0: as O:, and its export has O:.
    is_output = PLCS[protocol] is _MICROLOGIX and text.startswith("O0:")
    said = f"O:{text[3:]}" if is_output else text
    if said != right:
        whole = address_text(protocol, replace(cells, bit=NONE))
        octal = _counts_in_octal(PLCS[protocol], cells.memory)
        short = [f"{whole}/{cells.bit}", *([f"{whole}/{cells.bit:02}"] if octal else [])]
        # `_read` has refused a single number above 7 for a bit that C-more reads as octal.
        if cells.bit > 9 or said not in short:
            raise ValueError(f"C-more writes {text} in another way. Write {right}")
    return cells


def _read(protocol: int, text: str) -> Cells:
    """Return what *text* means, also for a spelling that `parse` refuses."""
    plc = PLCS[protocol]
    match = _BIT_AT_END.fullmatch(text)
    found = plc.split(plc, match[1]) if match else None
    if match is None or found is None:
        raise ValueError(
            f"{text!r} is not an address of {plc.name} that pycmore can read. Examples are {plc.examples}"
        )
    memory, address, flag = found
    about = plc.memories[memory]
    number = re.findall("[0-9]+", address)[-1]
    if about.octal and re.search("[89]", number):
        raise ValueError(f"{text} has the digit 8 or 9, and the addresses of {memory} are octal")
    if not _inside(int(number, 8 if about.octal else 10), about.ranges):
        raise ValueError(
            f"{text} is out of range. The number must be {_ranges(about.ranges, about.octal)}"
        )
    highest = about.ranges[-1][1]
    if protocol != MODBUS_TCP:  # `_length_problem` has its rule.
        _check_digits(text, number, f"{highest:o}" if about.octal else str(highest))
    whole = address_text(protocol, Cells(memory, address, flag=flag))
    if match[2] is None:
        return Cells(memory, address, flag=flag)
    if plc is _MICROLOGIX and memory in _PARTS and _FLAG_NAMES.get(flag) not in _PARTS[memory][1]:
        raise ValueError(f"C-more offers no bit of {whole}. {_part_advice(memory, whole)}")
    if not about.bits:
        raise ValueError(f"C-more offers no bit of {whole}")
    return Cells(memory, address, _bit(whole, match[2], match[3], about), flag)


def _part_advice(memory: str, whole: str) -> str:
    """Return how to write a part of *whole*, a timer, a counter or a control block."""
    start = whole.partition(".")[0]
    return f"Write a part of it, such as {start}.{_PARTS[memory][0][-1]}. The parts are {_part_names(memory)}"


def _bit(whole: str, digits: str, octal: str | None, about: Memory) -> int:
    """Return the bit of *whole* that *digits* and *octal*, the number in brackets, stand for."""
    bit = int(digits)
    in_octal = int(octal or digits, 8) if octal or not re.search("[89]", digits) else None
    # What the text can mean, without a bit that *whole* does not have.
    readings = [each for each in (bit, in_octal) if each is not None and each < about.bits]
    if not readings or (not about.octal and bit not in readings):
        raise ValueError(f"{whole} has the bits 0 to {about.bits - 1}, not {bit}")
    if not about.octal:
        if octal is None:
            return bit
        raise ValueError(f"C-more writes no brackets for a bit of {whole}. Write {whole}/{bit:02}")
    advice = " or ".join(f"{whole}/{_bit_text(each, True)}" for each in dict.fromkeys(readings))
    if octal is not None:
        if in_octal == bit:
            return bit
        raise ValueError(
            f"{whole}/{digits}({octal}) has two different bits, because the number in brackets is octal. Write {advice}"
        )
    if bit < 8:
        return bit
    raise ValueError(
        f"C-more reads the bit in {whole}/{digits} as an octal number. Write {advice}, with the octal number in "
        "brackets"
    )


def spelled(tag: Tag) -> str:
    """Return the address of *tag* as `address_text` writes it, or as it is if `parse` refuses it."""
    assert tag.device is not None
    try:
        return address_text(tag.device.protocol, parse(tag.device.protocol, tag.address))
    except ValueError:
        return tag.address


def check_address(tag: Tag) -> str | None:
    """Return why C-more would not take the address of *tag*, or why its dialog does not offer it, or None."""
    assert tag.device is not None
    protocol = tag.device.protocol
    if protocol == MODBUS_TCP and (why := _length_problem(tag.address)):
        return why
    try:
        cells = parse(protocol, tag.address)
    except ValueError as err:
        return str(err)
    plc, memory = PLCS[protocol], cells.memory
    about = plc.memories[memory]
    whole = address_text(protocol, Cells(memory, cells.address, flag=cells.flag))
    types = about.types
    if plc is _MICROLOGIX and memory in _PARTS:
        if cells.flag != NONE and _FLAG_NAMES[cells.flag] in _PARTS[memory][0]:
            types = _BIT
        elif cells.flag == NONE:
            return f"C-more needs a part of {whole}. {_part_advice(memory, whole)}"
    if cells.bit != NONE:
        types = _BIT
    elif not types or (about.bits and tag.data_type == T.DISCRETE and types != _BIT):
        bit = _bit_text(3, about.octal)
        return f"{whole} is not a bit. Write its bit too, as in {whole}/{bit}"
    if tag.data_type not in types:
        return f"{tag.address} is {' or '.join(types)}, not {TagDataType(tag.data_type).value}"
    if plc is _MICROLOGIX and memory == "ST" and tag.data_count > _MOST_ST:
        return (
            f"{whole} holds up to {_MOST_ST} characters. The data_count is {shown(tag.data_count)}"
        )
    return None


def address_cells(tag: Tag) -> Cells:
    """Return how a project stores the address of *tag*, which `check_address` accepts."""
    assert tag.device is not None
    return parse(tag.device.protocol, tag.address)


def micro_problem(tag: Tag) -> str | None:
    """Return why C-more Micro would store another address for *tag*, which `check_address` accepts, or None.

    It stores the number of a Modbus address with four digits, or with five if it is above 9999.
    """
    if tag.device is None or tag.device.protocol != MODBUS_TCP:
        return None
    cells = address_cells(tag)
    if cells.address == (stored := f"{int(cells.address):04}"):
        return None
    text = address_text(MODBUS_TCP, Cells(cells.memory, stored, cells.bit))
    return f"C-more Micro writes {tag.address} as {text}. Write {text}"


def do_more_cells(text: str) -> Cells:
    """Return the cells of *text*, an address as a user or Do-more Designer writes it.

    `V11:3` is the bit `V11/03`. Designer counts the bits of each word in decimal, so `DLV2000:10` is the bit
    `DLV2000/10(12)`. C-more's own import of Designer's file reads that number as octal and takes the bit 8. The case of
    the letters and zeros before the number do not count.

    Raises:
        ValueError: As `parse`, but not for the spelling.
    """
    text = text.strip()
    if match := re.fullmatch("(.+):([0-9]+)", text):
        octal = _counts_in_octal(_DO_MORE, _read(DO_MORE_PROTOCOL, match[1]).memory)
        text = f"{match[1]}/{_bit_text(int(match[2]), octal)}"
    return _without_zeros(_read(DO_MORE_PROTOCOL, text))


def _without_zeros(cells: Cells) -> Cells:
    return replace(cells, address=cells.address.lstrip("0") or "0")


def _in_do_more(tag: Tag) -> tuple[Memory, Cells] | None:
    """Return the memory type and the cells of *tag*, or None if it has no valid address of a Do-more."""
    if tag.device is None or tag.device.protocol != DO_MORE_PROTOCOL:
        return None
    try:
        cells = parse(DO_MORE_PROTOCOL, tag.address)
    except ValueError:
        return None
    return _DO_MORE.memories[cells.memory], _without_zeros(cells)


def place(tag: Tag) -> Place | None:
    """Return where *tag* is in a Do-more, or None if its address is not valid. A bit is in the place of its word.

    Return None for the other PLCs too, because the checks of the screens do not compare their addresses.
    """
    if tag.device is None or (found := _in_do_more(tag)) is None:
        return None
    about, cells = found
    whole = address_text(DO_MORE_PROTOCOL, replace(cells, bit=NONE))
    text = address_text(DO_MORE_PROTOCOL, cells)
    if cells.bit != NONE:
        return Place(tag.device.name, whole, cells.bit, False, text=text)
    return Place(tag.device.name, whole, 0, True, max(1, about.bits), text)


def is_read_only(tag: Tag) -> bool:
    """Return whether the help of C-more says that a panel cannot write the address of *tag*, one of a Do-more.

    Return False for the other PLCs, because no one has compared the help with their drivers.
    """
    found = _in_do_more(tag)
    return found is not None and found[0].read_only
