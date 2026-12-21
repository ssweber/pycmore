"""Write DIR/pumps.eap9: three pump screens for a CLICK PLC on a 7 inch panel (800 x 480).

uv run python spike/eap9/pumps.py DIR

The base is AutomationDirect's sample_USER_LED.eap9 from the installed EA9 editor. The script
replaces its panel, its PLC, its tags and its screens. The values for the panel and the PLC come
from a blank project that the EA9 editor 6.80 made.
"""

from __future__ import annotations

import json
import struct
import sys
from pathlib import Path

import eap9

from pycmore.live._jet import JetDatabase, Param, Statement

SAMPLE = Path(r"C:\Program Files (x86)\AutomationDirect\C-more_EA9_V6\Project\sample_USER_LED.eap9")
T7CL, WIDTH, HEIGHT = 113, 800, 480
FONT = 2  # Arial 16 in the font list of the sample.
# Property IDs: 4 bits of type (1 true, 2 byte, 3 word, 5 double, 6 text) and 12 bits of key.
NAME, TAG, ACTION, KEYPAD, DIGITS = 0x61F6, 0x3065, 0x2673, 0x36C9, 0x2684
ON_TEXT, ON_BACK, ON_FONT = 0x6290, 0x30DC, 0x312E
OFF_TEXT, OFF_BACK, OFF_FONT = 0x6295, 0x30DE, 0x312F
LABEL, LABEL_TEXT, LABEL_FONT, TEXT_FONT = 0x1259, 0x625A, 0x3132, 0x312D
DATA_TYPE, RANGE_MAX, SCALE_PLC2, SCALE_DISPLAY2 = 0x267D, 0x5355, 0x5387, 0x5389
TOGGLE = None  # The editor leaves out Toggle, which is value 0.
GREEN, GRAY = 32, 16  # Color numbers that the samples use.


def props(*pairs) -> bytes:
    out = b""
    for key, value in pairs:
        if value is None:
            continue
        kind = key >> 12
        out += struct.pack("<H", key)
        if kind == 6:
            out += (
                eap9.put_string("\t".join([value] * 9)) if key != NAME else eap9.put_string(value)
            )
        elif kind in (2, 3, 5):
            out += struct.pack({2: "<B", 3: "<H", 5: "<d"}[kind], value)
    return out + b"\0\0"


def rect(x, y, w, h):
    return (x, y, x + w, y + h)


def button(name, where, tag, label, on, off):
    data = props(
        (NAME, name), (TAG, tag), (ACTION, TOGGLE), (ON_TEXT, on), (ON_BACK, GREEN),
        (ON_FONT, FONT), (OFF_TEXT, off), (OFF_FONT, FONT), (LABEL, True), (LABEL_TEXT, label),
        (LABEL_FONT, FONT),
    )  # fmt: skip
    return eap9.Object("PushButton", where, data, b"\1")


def lamp(name, where, tag, label, on, off):
    data = props(
        (NAME, name), (TAG, tag), (ON_TEXT, on), (ON_BACK, GREEN), (ON_FONT, FONT),
        (OFF_TEXT, off), (OFF_FONT, FONT), (LABEL, True), (LABEL_TEXT, label), (LABEL_FONT, FONT),
    )  # fmt: skip
    return eap9.Object("IndicatorLight", where, data, b"\1")


def entry(name, where, tag, label, maximum, data_type):
    data = props(
        (NAME, name), (TAG, tag), (KEYPAD, 11401), (DATA_TYPE, data_type), (TEXT_FONT, FONT),
        (DIGITS, 4), (LABEL, True), (LABEL_TEXT, label), (LABEL_FONT, FONT),
        (RANGE_MAX, float(maximum)), (SCALE_PLC2, 9999.0), (SCALE_DISPLAY2, 9999.0),
    )  # fmt: skip
    return eap9.Object("NumericEntry", where, data, b"\1")


def main(out: Path) -> None:
    out.mkdir(parents=True)
    sections, (old,) = eap9.split(SAMPLE.read_bytes())
    # The panel: its code twice, then its width and height.
    project = bytearray(sections[0])
    at = project.index(bytes.fromhex("78580200e903"))
    struct.pack_into("<H", project, 65, T7CL)
    struct.pack_into("<H", project, at - 2, T7CL)
    assert struct.unpack_from("<II", project, at + 14) == (320, 240)
    struct.pack_into("<II", project, at + 14, WIDTH, HEIGHT)
    sections[0] = bytes(project)

    tags, screens = [], []
    _, name_end = eap9.get_string(old, 302)
    after_name = eap9.read_screen(old).head[name_end:]
    for n in (1, 2, 3):
        base = 100 * n
        ids = []
        for name, kind, memory, address in (
            (f"Pump{n}_Cmd", 0, "C", base + 1),
            (f"Pump{n}_Run", 0, "C", base + 2),
            (f"Pump{n}_Speed", 1, "DS", base + 1),
        ):
            tags.append((len(tags) + 1, name, kind, memory, str(address)))
            ids.append(len(tags))
        cmd, run, speed = ids
        head = old[:300] + struct.pack("<H", n) + eap9.put_string(f"Pump {n}") + after_name
        objects = (
            button("PB_Pump", rect(40, 60, 220, 140), cmd, f"Pump {n}", "Running", "Start"),
            lamp("Lamp_Run", rect(290, 60, 220, 140), run, "Status", "On", "Off"),
            entry("NE_Speed", rect(540, 60, 220, 140), speed, "Speed rpm", 1800, None),
        )
        screens.append(eap9.write_screen(eap9.Screen(head, objects)))

    raw = sections[eap9.DATABASE]
    mdb = out / "work.mdb"
    mdb.write_bytes(raw[48:])
    db = JetDatabase(mdb)
    device = {
        "Protocol": 113, "Port": 5, "Addr": 0, "Baudrate": 0, "DataBit": 0, "Parity": 0,
        "StopBit": 0, "DataTimeout": 1, "PLCProtocol": 1, "RegistersPerMessage": 64,
        "CoilsPerMessage": 64, "StationNumber": 1, "AddressMode": 2, "Retries": 3,
    }  # fmt: skip
    sets = ", ".join(f"[{c}] = {v}" for c, v in device.items())
    statements = [Statement(f"UPDATE [Device] SET {sets}, [PLCPort] = '502' WHERE [DeviceID] = 2")]
    for tag_id, name, kind, memory, address in tags:
        statements.append(
            Statement(
                "INSERT INTO [Tag] ([TagID], [DeviceID], [TagName], [Ref], [DataType], "
                "[DataCount], [Retentive], [MemoryType], [Address], [Bit], [Flag], [ArrayStart], "
                f"[ArrayEnd]) VALUES ({tag_id}, 2, ?, 1, {kind}, 1, False, ?, ?, 255, 255, 0, 0)",
                [Param("VarWChar", v) for v in (name, memory, address)],
            )
        )
    db.write(statements)
    sections[eap9.DATABASE] = raw[:48] + mdb.read_bytes()
    (out / "pumps.eap9").write_bytes(eap9.join(sections, screens))
    (out / "tags.json").write_text(json.dumps(tags))
    print(f"Wrote {out / 'pumps.eap9'} with {len(screens)} screens and {len(tags)} tags.")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
