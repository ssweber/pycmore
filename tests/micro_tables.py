"""A C-more Micro project with tags, messages and alarm texts, and what EA1-PGM exports from it.

`write_project` makes the project. `tests/test_micro_tables_live.py` exports its tables in EA1-PGM 4.51 and
compares the files with those in `tests/fixtures/cmore-micro/v4.51/tables`.

pycmore writes the tags with `write_micro`. It has no function that writes a message or an alarm text into
an `.mgp` file, so this module inserts those rows into the database. The dialogs of EA1-PGM did not make them.
In each table, no two columns have the same values in all rows. So a test can see which column of the export
has which value. ArrayStart and ArrayEnd of the tags are the exception, because pycmore writes only 0 there.
"""

from __future__ import annotations

import tempfile
from dataclasses import replace
from pathlib import Path
from typing import Any

from pycmore.ea9._container import MICRO
from pycmore.ea9._records import format_project, parse_project
from pycmore.ea9.micro import write_micro
from pycmore.live._jet import JetDatabase, Param, Statement
from pycmore.tags import Tag, TagDataType

from .micro_candidates import micro_screen

T = TagDataType
DATABASE, DATABASE_HEAD = 6, 48  # The section with the Jet database, and the dates before it.
SERIAL = 107  # The protocol of a CLICK on the serial port.


def click(name: str, data_type: TagDataType, address: str, count: int = 1) -> Tag:
    return Tag(name, data_type, address, "DEV001", SERIAL, data_count=count)


# In the order of the export: by data type, and then in the order in which `write_project` adds them.
TAGS = [
    Tag("007", T.DISCRETE),
    Tag("INT BIT", T.DISCRETE, retentive=True),
    click("START PB", T.DISCRETE, "X001"),
    click("LONG " + "N" * 35, T.DISCRETE, "C2000"),
    Tag("INT SIGNED", T.SIGNED_INT_16, retentive=True),
    click("MIXER RPM", T.SIGNED_INT_16, "DS7"),
    click("TOTAL", T.SIGNED_INT_32, "DD9"),
    click("HEX WORD", T.UNSIGNED_INT_16, "DH11"),
    click("BATCH", T.UNSIGNED_INT_32, "DD12"),
    click("BCD WORD", T.BCD_INT_16, "DS13"),
    click("BCD LONG", T.BCD_INT_32, "DD14"),
    Tag("Run, Lamp", T.FLOATING_PT_32),
    click("Température", T.FLOATING_PT_32, "DF15"),
    Tag("INT TEXT", T.ASCII_STRING, data_count=12),
    click("BATCH NOTE", T.ASCII_STRING, "TXT16", 40),
]

# EA1-PGM does not double the quotes of the first name in the CSV.
QUOTED_TAGS = [
    Tag('Bit "Q"', T.DISCRETE, "X001", "DEV001", 113),
    Tag("'MIXER'", T.SIGNED_INT_16, "DS7", "DEV001", 113),
]

_NO_TEXTS: list[str | None] = [None] * 8
# The columns of the table Message. `messages.XLS` has all of them but TextFontID and LogWriteTo.
MESSAGE_TYPES = {
    "MsgID": "Integer",
    "TextForeColor": "Integer",
    "TextForeBlink": "Boolean",
    "TextBackColor": "Integer",
    "TextBackBlink": "Boolean",
    "TextFontID": "SmallInt",
    "TextSize": "SmallInt",
    "Log": "Boolean",
    "LogWriteTo": "UnsignedTinyInt",
    "Sound": "Boolean",
    "SoundFile": "VarWChar",
    "SoundRepeat": "UnsignedTinyInt",
    **{f"String{n}": "LongVarWChar" for n in range(1, 10)},
}
# The messages of the installed samples have the colors 0 and 12, and sizes such as 0 and 2.
MESSAGES: list[list[Any]] = [
    [7, 3, True, 5, False, 6, 2, False, 8, False, "a.wav", 4, *[f"Text {n}" for n in range(1, 10)]],
    [8, 0, False, 12, True, 0, 0, False, 0, False, None, 1, "Mixer 4 needs water", *_NO_TEXTS],
    [9, 0, False, 12, False, 0, 0, True, 0, False, None, 1, "N" * 128, *_NO_TEXTS],
    [255, 0, False, 12, False, 0, 0, False, 0, True, None, 1, 'Last, "one" é', *_NO_TEXTS],
]
# The columns of the table AlarmActionAlarm. `alarms.XLS` has all of them but ActionID.
ALARM_TYPES = {
    "AlarmID": "Integer",
    "ActionID": "Integer",
    **{f"Text{n}": "VarWChar" for n in range(1, 10)},
    "Log": "Boolean",
    "Confirmation": "Boolean",
    "AlarmSave": "Boolean",
    "AlarmSaveTo": "UnsignedTinyInt",
    "AlarmDisplay": "Boolean",
    "AlarmTextColor": "Integer",
    "AlarmBackColor": "Integer",
    "AlarmTextBlink": "Boolean",
    "AlarmBackBlink": "Boolean",
}
ALARMS: list[list[Any]] = [
    [
        number,
        1,
        *[f"Alarm {number} {n}" for n in range(1, 10)],
        *[
            log,
            confirmation,
            save,
            save_to,
            display,
            20 + number,
            30 + number,
            text_blink,
            back_blink,
        ],
    ]
    for number, log, confirmation, save, save_to, display, text_blink, back_blink in (
        (1, True, False, False, 2, True, True, False),
        (2, False, True, False, 0, True, False, True),
        (3, False, False, True, 1, False, True, True),
    )
]


def _insert(table: str, types: dict[str, str], values: list[Any]) -> Statement:
    columns = ", ".join(f"[{name}]" for name in types)
    marks = ", ".join("?" for _ in types)
    params = [Param(kind, value) for kind, value in zip(types.values(), values, strict=True)]
    return Statement(f"INSERT INTO [{table}] ({columns}) VALUES ({marks})", params)


def _names(tags: list[Tag]) -> list[Statement]:
    """Return what gives *tags* their own small letters. `write_micro` writes the names in capitals.

    The fixtures are from before that. Jet does not tell small letters from capitals in a comparison.
    """
    update = "UPDATE [Tag] SET [TagName] = ? WHERE [TagName] = ?"
    return [
        Statement(update, [Param("VarWChar", tag.tag_name), Param("VarWChar", tag.tag_name)])
        for tag in tags
    ]


def _write(path: Path, statements: list[Statement]) -> None:
    """Run *statements* on the database of the project *path*."""
    project = parse_project(path.read_bytes(), MICRO)
    section = project.sections[DATABASE]
    assert section is not None
    with tempfile.TemporaryDirectory(prefix="pycmore-") as folder:
        database = Path(folder) / "tables.mdb"
        database.write_bytes(section[DATABASE_HEAD:])
        JetDatabase(database).write(statements)
        section = section[:DATABASE_HEAD] + database.read_bytes()
    sections = list(project.sections)
    sections[DATABASE] = section
    path.write_bytes(format_project(replace(project, sections=tuple(sections)), MICRO))


def write_quoted_project(path: Path) -> None:
    """Write a project with `QUOTED_TAGS`, a CLICK on Ethernet, and no message or alarm text."""
    write_micro(path, [micro_screen(1, "Main")], QUOTED_TAGS, click="ethernet")
    _write(path, _names(QUOTED_TAGS))


def write_project(path: Path) -> None:
    """Write the project to *path*, an `.mgp` file. It needs Windows, because it writes a Jet database."""
    write_micro(path, [micro_screen(1, "Main")], TAGS, click="serial")
    rows = [_insert("Message", MESSAGE_TYPES, values) for values in MESSAGES]
    rows += [_insert("AlarmActionAlarm", ALARM_TYPES, values) for values in ALARMS]
    _write(path, [*_names(TAGS), *rows])
