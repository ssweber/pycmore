"""An EA9 project with tags, a message and an event, which pycmore wrote.

`write_project` makes the project. pycmore has no function that writes a message or an event into an
`.eap9` file, so this module inserts the rows into the database of the file. `TAGS`, `MESSAGE_READ` and
`EVENT` are the records that pycmore must read from the project. The EA9 editor exported the files in
`tests/fixtures/cmore-ea9/v6.80` from it.
"""

from __future__ import annotations

import tempfile
from dataclasses import replace
from pathlib import Path
from typing import Any, TypeVar

from pycmore.colors import Color
from pycmore.ea9._records import format_project, parse_project
from pycmore.events import AlarmAction, Event, TagTrigger
from pycmore.live._editors import EA9
from pycmore.live._jet import JetDatabase, Param, Statement
from pycmore.messages import Message
from pycmore.screens import PANEL_7IN, Panel, Screen, button, row, write_ea9
from pycmore.tags import Device, Tag, TagDataType

DATABASE, DATABASE_HEAD = 6, 48  # The section with the Jet database, and the dates before it.
T = TagDataType
# In the order of the database: the internal tags come first.
TAGS = [
    Tag("Int Text", T.ASCII_STRING, data_count=12, retentive=True),
    Tag("DIRECT TAG", T.DISCRETE, "C50", Device("click")),
    Tag("Speed SP", T.SIGNED_INT_16, "DS7", Device("click")),
]
YELLOW, GREY = Color(247, 243, 0), Color(198, 195, 198)  # Numbers 24 and 12 of the palette.
EVENT = Event(
    1,
    "DIRECT EVENT",
    TagTrigger("DIRECT TAG", limit_min=0, limit_max=0),
    (AlarmAction(("Event row",), text_color=Color(0, 0, 0), back_color=YELLOW),),
)
MESSAGE_READ = Message(
    5,
    ("Tank low", "Füllstand niedrig"),
    text_color=YELLOW,
    back_color=GREY,
    back_blink=True,
    text_size=9,
    log=True,
)
# The columns of each row: the type, and the value.
MESSAGE: dict[str, tuple[str, Any]] = {
    "MsgID": ("SmallInt", 5),
    "TextForeColor": ("SmallInt", 24),
    "TextForeBlink": ("Boolean", False),
    "TextBackColor": ("SmallInt", 12),
    "TextBackBlink": ("Boolean", True),
    "TextFontID": ("SmallInt", 0),
    "TextSize": ("SmallInt", 9),
    "Log": ("Boolean", True),
    "LogWriteTo": ("UnsignedTinyInt", 0),
    "Sound": ("Boolean", False),
    "SoundRepeat": ("UnsignedTinyInt", 1),
    "String1": ("LongVarWChar", "Tank low"),
    "String2": ("LongVarWChar", "Füllstand niedrig"),
}
ALARM: dict[str, tuple[str, Any]] = {
    "AlarmID": ("SmallInt", 1),
    "Enable": ("Boolean", True),
    "EventType": ("UnsignedTinyInt", 0),
    "EventID": ("Integer", 1),
    "Action": ("VarWChar", "0 1 1"),
    "EventName": ("VarWChar", "DIRECT EVENT"),
}
ACTION: dict[str, tuple[str, Any]] = {
    "AlarmID": ("SmallInt", 1),
    "ActionID": ("Integer", 1),
    "Text1": ("VarWChar", "Event row"),
    **{f"Text{n}": ("VarWChar", "") for n in range(2, 10)},
    "Log": ("Boolean", True),
    "Confirmation": ("Boolean", False),
    "AlarmSave": ("Boolean", False),
    "AlarmSaveTo": ("UnsignedTinyInt", 0),
    "AlarmDisplay": ("Boolean", True),
    "AlarmTextColor": ("SmallInt", 0),
    "AlarmBackColor": ("SmallInt", 24),
    "AlarmTextBlink": ("Boolean", False),
    "AlarmBackBlink": ("Boolean", False),
}


def _trigger(tag_id: int) -> dict[str, tuple[str, Any]]:
    return {
        "AlarmID": ("SmallInt", 1),
        "Enable": ("Boolean", True),
        "EventID": ("Integer", 1),
        "TagID": ("SmallInt", tag_id),
        "AlarmState": ("Boolean", True),
        "UseExpr": ("Boolean", False),
        "LimitMin": ("Double", 0.0),
        "LimitMax": ("Double", 0.0),
        "ExprString": ("VarWChar", "0"),
    }


def _insert(table: str, row: dict[str, tuple[str, Any]]) -> Statement:
    columns = ", ".join(f"[{name}]" for name in row)
    marks = ", ".join("?" for _ in row)
    params = [Param(kind, value) for kind, value in row.values()]
    return Statement(f"INSERT INTO [{table}] ({columns}) VALUES ({marks})", params)


Colored = TypeVar("Colored", Message, AlarmAction)


def with_palette_numbers(record: Colored) -> Colored:
    """Return *record* with the numbers of its colors, as a file of the EA9 editor has them."""

    def number(color: Color) -> Color:
        return Color.from_cmore(EA9.color_number(color))

    return replace(
        record, text_color=number(record.text_color), back_color=number(record.back_color)
    )


def write_project(path: Path) -> None:
    """Write the project to *path*, an `.eap9` file. It needs Windows, because it writes a Jet database."""
    with Panel(PANEL_7IN, tags=TAGS) as hmi, Screen(1, "Main"), row():
        button("Run", tag="DIRECT TAG")
    write_ea9(path, hmi)
    project = parse_project(path.read_bytes())
    section = project.sections[DATABASE]
    assert section is not None
    with tempfile.TemporaryDirectory(prefix="pycmore-") as folder:
        mdb = Path(folder) / "tables.mdb"
        mdb.write_bytes(section[DATABASE_HEAD:])
        database = JetDatabase(mdb)
        found = database.query("SELECT [TagID], [TagName] FROM [Tag]").dicts()
        tag_id = next(int(r["TagID"]) for r in found if r["TagName"] == "DIRECT TAG")
        database.write(
            [
                _insert("Message", MESSAGE),
                _insert("Alarm", ALARM),
                _insert("AlarmEventTag", _trigger(tag_id)),
                _insert("AlarmActionAlarm", ACTION),
            ]
        )
        section = section[:DATABASE_HEAD] + mdb.read_bytes()
    sections = list(project.sections)
    sections[DATABASE] = section
    path.write_bytes(format_project(replace(project, sections=tuple(sections))))
