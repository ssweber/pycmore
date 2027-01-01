"""Compare what the simulator of 9.03 or 6.80 shows for `.eap9` files that differ in one setting.

    python spike/settings/ea9_simulator.py 9.03|6.80 OUT [CASE ...]

OUT must not exist. Each file is a project of pycmore with one change in the section ``EA-ATR``. For each file, the
script starts the simulator, goes through the same steps and takes a picture after each one. Then it prints in which
rectangle each picture differs from that of the file without a change.
"""

from __future__ import annotations

import sys
import time
import warnings
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "devtools"), str(Path(__file__).parent)]

import cmore_runner as cr  # noqa: E402
import cmore_simulator as cs  # noqa: E402
import simulator_programs as programs  # noqa: E402
from section import changed, ea9_frame  # noqa: E402

from pycmore import screens as sc  # noqa: E402
from pycmore.events import AlarmAction, Event, TagTrigger, format_events_all_xls  # noqa: E402
from pycmore.messages import Message, format_messages_xls  # noqa: E402
from pycmore.tags import Tag, TagDataType  # noqa: E402
from tests.simulator_project import with_palette_numbers  # noqa: E402

TAGS = [
    Tag("N", TagDataType.SIGNED_INT_16),
    Tag("Message_No", TagDataType.SIGNED_INT_16),
    Tag("Alarm", TagDataType.DISCRETE),
]


def banner_sizes(error: int, alarm: int) -> Any:
    """Return the change that gives each language two other text sizes for the banners."""

    def change(section: bytes) -> bytes:
        new, size = bytearray(section), 39  # The bytes of an entry with the name "Language 1" and the font Arial.
        at = section.index("Language 1".encode("utf-16-le")) - 1
        for n in range(9):
            new[at + n * size + 35] = error
            new[at + n * size + 37] = alarm
        return bytes(new)

    return change


CASES: dict[str, Any] = {
    "plain": {},
    "start screen 2": {60: 2},
    "alarm time 12": {62: 12},
    "language 3": {66: 2},
    "no beep": {67: 0xC0},
    "large keypad": {67: 0xC5},
    "less memory": {67: 0xD1},
    "no header": {67: 0x81},
    "mouse cursor": {68: 0x05},
    "anti-aliasing": {68: 0x06},
    "classic alarms": {68: 0x00},
    "frame Aqua": ea9_frame("Aqua"),
    "size 1 is 20": banner_sizes(20, 9),
    "size 2 is 14": banner_sizes(9, 14),
    "size 2 is 18": banner_sizes(9, 18),
}


def write(program: programs.Program, out: Path) -> tuple[Path, Any, dict[str, Path]]:
    """Write the project without a change and the files to import. Return the project, its panel and the files."""
    size = sc.PANEL_4IN if program == programs.CM5 else sc.PANEL_EA9_7IN
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with sc.Panel(size, sc.PLANT_LIGHT, tags=TAGS) as hmi:
            with sc.Screen(1, "One", title_bar=False):
                sc.numeric_entry("", tag="N", name="Entry", at=(10, 2, 100, 46), style=sc.Style(frame="default"))
                sc.text_lookup("", tag="Message_No", name="Text", at=(120, 10, 200, 30))
                sc.recipe_button("Load", values={"Message_No": 1}, at=(10, 50, 100, 40))
                sc.button("Alarm", tag="Alarm", action="toggle", at=(120, 50, 100, 40))
                sc.line(at=(240, 50, 60, 31))
                sc.circle(at=(330, 50, 40, 40))
                sc.text("Words", name="Words", at=(10, 100, 200, 40), style=sc.Style(font=sc.Font("Arial", 20)))
            with sc.Screen(2, "Two", title_bar=False):
                sc.alarm_list(at=(0, 30, size.width, size.height - 40))
    project = out / "plain.eap9"
    sc.write_ea9(project, hmi)
    message = Message(1, ["M" * n for n in range(1, 10)])
    alarm = AlarmAction(["W" * n for n in range(1, 10)])
    if program == programs.EA9:
        message, alarm = with_palette_numbers(message), with_palette_numbers(alarm)
    other = AlarmAction(["V" * (n + 9) for n in range(1, 10)], back_color=alarm.back_color, text_color=alarm.text_color)
    events = [
        Event(number=n, name=f"Alarm {n}", trigger=TagTrigger.for_tag(TAGS[2]), actions=[action])
        for n, action in ((1, alarm), (2, other))
    ]
    files = {"messages": out / "messages.xls", "events-all": out / "events.xls"}
    files["messages"].write_bytes(format_messages_xls([message], check_limits=False))
    files["events-all"].write_bytes(format_events_all_xls(events, check_limits=False))
    return project, hmi, files


def steps(sim: cs.Simulator, name: str) -> dict[str, Any]:
    """Go through the steps, and return the start screen, how long the banner shows an alarm, and the pictures."""
    seen: dict[str, Any] = {"start": sim.shown}
    sim.open(1)
    seen["screen"] = sim.settle()
    sim.press("Load")
    seen["message"] = sim.settle()
    sim.picture(f"{name}_message")
    sim.press("Entry")
    time.sleep(0.5)
    seen["keypad"] = sim.settle()
    sim.picture(f"{name}_keypad")
    # C-more 9.03 makes the project one for a panel of 7 inches too, so the keypad is at the same place.
    sim.tap(programs.EA9.keys["Cancel"])
    time.sleep(0.5)
    before = sim.settle().rows
    if before != seen["message"].rows:
        seen["cancel"] = "missed"  # The keys are at other places.
        return seen
    sim._touch(sim.place("Alarm"), 0.15)
    time.sleep(1)
    seen["banner"] = sim.picture(f"{name}_banner")
    # The banner shows one alarm after the other. Each one shows for the Alarm Display Time.
    shown, changes, started = seen["banner"].rows, [], time.monotonic()
    while len(changes) < 2 and time.monotonic() - started < 50:
        time.sleep(0.2)
        if (rows := sim.picture().rows) != shown:
            shown, changes = rows, [*changes, time.monotonic()]
    seen["seconds"] = round(changes[1] - changes[0]) if len(changes) == 2 else None
    sim.open(2)
    seen["alarms"] = sim.picture(f"{name}_alarms")
    return seen


def difference(one: cs.Picture, two: cs.Picture, width: int, height: int) -> tuple[int, int, int, int] | None:
    """Return the left, top, right and bottom edge of the points that differ."""
    points = [
        (x, y)
        for y in range(height)
        if one.row(0, y, width) != two.row(0, y, width)
        for x in range(width)
        if one.at(x, y) != two.at(x, y)
    ]
    if not points:
        return None
    xs, ys = zip(*points, strict=True)
    return min(xs), min(ys), max(xs), max(ys)


def main() -> None:
    program = {"9.03": programs.CM5, "6.80": programs.EA9}[sys.argv[1]]
    out = Path(sys.argv[2]).resolve()
    out.mkdir(parents=True)
    names = ["plain", *(sys.argv[3:] or [name for name in CASES if name != "plain"])]
    project, hmi, files = write(program, out)
    kinds = cr.EA9_KINDS if program == programs.EA9 else cr.KINDS
    plain: dict[str, Any] = {}
    for name in names:
        folder = out / name.replace(" ", "_")
        folder.mkdir()
        file = changed(project, folder / "project.eap9", CASES[name])

        def opened(session: cr.Session, file: Path = file) -> None:
            session.open(file)
            for kind, source in files.items():
                log = session.out / f"{kind}-log.csv"
                outcome = cr.import_file(session, kind, kinds[kind], source, False, log)
                assert not outcome["log"], outcome

        try:
            with cs.simulate(opened, hmi.screens, TAGS, folder, program=program) as sim:
                seen = steps(sim, name.replace(" ", "_"))
        except (cr.RunnerError, cs.SimulatorError) as exc:
            print(name, "stopped:", type(exc).__name__, str(exc).replace(str(out), "OUT")[:400], flush=True)
            continue
        plain = plain or seen
        found = {}
        for key in plain | seen:
            a, b = plain.get(key), seen.get(key)
            if isinstance(a, cs.Picture) and isinstance(b, cs.Picture):
                if rect := difference(a, b, 800, 480):
                    found[key] = rect
            elif a != b or name == "plain":
                found[key] = b
        print(name, found, flush=True)


if __name__ == "__main__":
    main()
