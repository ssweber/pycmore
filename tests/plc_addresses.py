"""Addresses of the PLCs in `pycmore._plcs`, as C-more 9.03, the EA9 editor 6.80 and C-more Micro 4.51 store them.

`tests/test_plcs.py` checks pycmore against this table, and `tests/test_plcs_live.py` checks the programs against it.
"""

from __future__ import annotations

from typing import NamedTuple

from pycmore.tags import Cells, Device, Tag, TagDataType

T = TagDataType
BIT, S16, U16, S32 = T.DISCRETE, T.SIGNED_INT_16, T.UNSIGNED_INT_16, T.SIGNED_INT_32
ECOM, K_SEQUENCE, DO_MORE, MODBUS, MICROLOGIX, S7 = 111, 100, 2510, 211, 407, 903


class Row(NamedTuple):
    """A tag, and the cells that C-more stores for it."""

    data_type: TagDataType
    #: The text that `pycmore pull` writes.
    text: str
    cells: Cells
    #: The text in C-more's export and Tag Name Database, if it differs from `text`.
    export: str = ""


_DIRECT_LOGIC = [
    Row(BIT, "X17", Cells("X", "17")),
    Row(BIT, "C0010", Cells("C", "0010")),
    Row(BIT, "GX3777", Cells("GX", "3777")),
    Row(BIT, "T5", Cells("T", "5")),
    Row(BIT, "CT377", Cells("CT", "377")),
    Row(BIT, "V2010/03(03)", Cells("V", "2010", 3)),
    Row(BIT, "V2010/08(10)", Cells("V", "2010", 8)),
    Row(BIT, "V02010/13(15)", Cells("V", "02010", 13)),
    Row(BIT, "V41200/15(17)", Cells("V", "41200", 15)),
    Row(T.BCD_INT_16, "V2000", Cells("V", "2000")),
    Row(T.FLOATING_PT_32, "V2006", Cells("V", "2006")),
    Row(T.ASCII_STRING, "V2100", Cells("V", "2100")),
]

#: At least one tag for each form of an address, by the protocol.
ADDRESSES: dict[int, list[Row]] = {
    ECOM: _DIRECT_LOGIC,
    K_SEQUENCE: _DIRECT_LOGIC,
    DO_MORE: [
        Row(BIT, "X0", Cells("X", "0")),
        Row(BIT, "DLC377", Cells("DLC", "377")),
        Row(BIT, "V10/03", Cells("V", "10", 3)),
        Row(BIT, "V010/15", Cells("V", "010", 15)),
        Row(BIT, "D5/31", Cells("D", "5", 31)),
        Row(BIT, "DLV2000/08(10)", Cells("DLV", "2000", 8)),
        Row(BIT, "T0.Done", Cells("T.Done", "0")),
        Row(BIT, "CT1.DnDone", Cells("CT.DnDone", "1")),
        Row(S32, "T0.Acc", Cells("T.Acc", "0")),
        Row(S32, "SDT0.Date", Cells("SDT.Date", "0")),
        Row(U16, "UDT2.DayOfWeek", Cells("UDT.DayOfWeek", "2")),
        Row(S16, "V11", Cells("V", "11")),
        Row(T.FLOATING_PT_32, "R2", Cells("R", "2")),
        Row(T.ASCII_STRING, "SS2", Cells("SS", "2")),
    ],
    MODBUS: [
        Row(BIT, "00001", Cells("0", "0001")),
        Row(BIT, "10002", Cells("1", "0002")),
        Row(BIT, "40001/03", Cells("4", "0001", 3)),
        Row(BIT, "30001/15", Cells("3", "0001", 15)),
        Row(BIT, "465536/09", Cells("4", "65536", 9)),
        Row(S16, "40002", Cells("4", "0002")),
        Row(T.FLOATING_PT_32, "40014", Cells("4", "0014")),
        Row(T.ASCII_STRING, "40020", Cells("4", "0020")),
    ],
    MICROLOGIX: [
        Row(BIT, "N7:0/03", Cells("N", "7:0", 3)),
        Row(BIT, "B3:0/12", Cells("B", "3:0", 12)),
        Row(BIT, "L9:0/31", Cells("L", "9:0", 31)),
        Row(BIT, "I1:0.0/02", Cells("I", "1:0.0", 2)),
        Row(BIT, "O:0.1/15", Cells("O", ":0.1", 15)),
        Row(BIT, "S:1/03", Cells("S", ":1", 3)),
        Row(BIT, "T4:0.DN", Cells("T", "4:0", flag=2)),
        Row(BIT, "C5:0.CU", Cells("C", "5:0", flag=3)),
        Row(BIT, "R6:0.FD", Cells("R", "6:0", flag=12)),
        Row(S16, "T4:0.ACC", Cells("T", "4:0", flag=13)),
        Row(S16, "R6:0.LEN", Cells("R", "6:0", flag=15)),
        Row(BIT, "T4:0.ACC/03", Cells("T", "4:0", 3, 13), "T4:0/03.ACC"),
        Row(BIT, "C5:0.PRE/15", Cells("C", "5:0", 15, 14), "C5:0/15.PRE"),
        Row(S16, "N7:001", Cells("N", "7:001")),
        Row(T.FLOATING_PT_32, "F8:0", Cells("F", "8:0")),
        Row(T.ASCII_STRING, "ST9:0", Cells("ST", "9:0")),
    ],
    S7: [
        Row(BIT, "DB.DBX1.0/03", Cells("DB.DBX", "1.0", 3)),
        Row(BIT, "M10/07", Cells("M", "10", 7)),
        Row(BIT, "I0/01", Cells("I", "0", 1)),
        Row(S16, "DB.DBW1.2", Cells("DB.DBW", "1.2")),
        Row(S16, "MW10", Cells("MW", "10")),
        Row(S16, "T1", Cells("T", "1")),
        Row(S32, "DB.DBD1.4", Cells("DB.DBD", "1.4")),
        Row(T.ASCII_STRING, "DB.DBB.String1.20", Cells("DB.DBB.String", "1.20")),
    ],
}


def tags_of(protocol: int, name: str, prefix: str) -> list[Tag]:
    """Return a tag for each row of the PLC *protocol*. The PLC has the name *name*."""
    return [
        Tag(
            f"{prefix}{number:02}",
            row.data_type,
            row.text,
            Device(protocol, name),
            data_count=20 if row.data_type == T.ASCII_STRING else 1,
        )
        for number, row in enumerate(ADDRESSES[protocol], 1)
    ]
