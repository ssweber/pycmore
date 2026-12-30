"""Keep the alarms of a saved C-more Micro project in a workspace, for `pull`, `diff` and `push` with `--alarms`.

C-more Micro has the alarms only in the saved `.mgp` file, and not in the database of the open project. So these files
are apart from those of `_workspace.py`, and a workspace can have either set or both:

- `alarms.json`: the alarms in the order of their priority, one on each line.
- `.pycmore/alarms.json`: the whole path of the `.mgp` file, a hash of the alarms that it had at the last pull or push, a
  hash of `alarms.json` from then, the copy that the last push made of the file, and what each tag was at the pull.

`alarms.json` has only the names of the tags. So `push` compares the tags of its alarms with those of the pull, also for
an alarm that the user added. Another project can have the same path, or no alarm, and then the hash is the same.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from decimal import Decimal
from difflib import SequenceMatcher
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..ea9._calls import When, tag_name
from ..ea9._micro_alarms import MicroAlarm
from ._project import Change
from ._workspace import (
    ALARMS_FILE,
    FORMAT_VERSION,
    WorkspaceError,
    file_hashes,
    json_bytes,
    load_records,
    replace_file,
)

if TYPE_CHECKING:
    from ..ea9._alarm_file import AlarmFile

ALARM_BASE_FILE = Path(".pycmore") / "alarms.json"
_KEYS = ("text", "condition", "backlight", "beep", "led")


@dataclass(frozen=True)
class AlarmBase:
    """What `.pycmore/alarms.json` holds.

    `file` is the whole path of the `.mgp` file. `fingerprint` is that of its alarms at the last pull or push, and
    `written` the hash of `alarms.json` from then. `tags` is `AlarmFile.tag_texts` at the last pull. `copy` is the copy
    of the file that the last push made, or None.
    """

    file: str
    fingerprint: str
    written: str
    time: str
    tags: dict[str, str]
    copy: str | None = None


def _token(value: object) -> str:
    """Return *value* as JSON. A `Decimal` keeps its digits after the point."""
    if isinstance(value, Decimal):
        return f"{value:f}"
    if isinstance(value, list | tuple):
        return f"[{', '.join(map(_token, value))}]"
    return json.dumps(value, ensure_ascii=False, default=str)


def alarm_json(alarm: MicroAlarm) -> dict[str, str]:
    """Return the JSON of each field of *alarm*, without the fields that have their default."""
    condition = alarm.condition
    values = {
        "text": alarm.text,
        "condition": (tag_name(condition.tag), condition.comparison, condition.value),
        "backlight": alarm.backlight,
        "beep": alarm.beep,
        "led": alarm.led,
    }
    return {
        name: _token(value)
        for name, value in values.items()
        if name in ("text", "condition") or value not in (None, False)
    }


def format_alarms_json(alarms: Iterable[MicroAlarm]) -> bytes:
    """Return the bytes of an `alarms.json` that holds *alarms*, one on each line."""
    lines = [
        "    {" + ", ".join(f'"{name}": {value}' for name, value in alarm_json(alarm).items()) + "}"
        for alarm in alarms
    ]
    records = "[\n" + ",\n".join(lines) + "\n  ]" if lines else "[]"
    text = f'{{\n  "format": "pycmore.alarms",\n  "version": {FORMAT_VERSION},\n  "alarms": {records}\n}}\n'
    return text.encode("utf-8")


def _alarm_from_json(data: Any, index: int) -> MicroAlarm:
    """Return the alarm that the JSON object *data* holds. `alarm_problems` checks its values."""
    owner = f"alarms.json, alarm {index}"
    if not isinstance(data, dict):
        raise ValueError(f"{owner} is {type(data).__name__}, not a JSON object.")
    if unknown := sorted(set(data) - set(_KEYS)):
        raise ValueError(
            f"{owner} has the keys {unknown}, which an alarm does not have. It has {', '.join(_KEYS)}."
        )
    condition = data.get("condition")
    if not isinstance(condition, list) or len(condition) != 3:
        raise ValueError(
            f'{owner} needs a condition with a tag, a comparison and a number, such as ["TANK LEVEL", ">=", 90].'
        )
    light = data.get("backlight")
    return MicroAlarm(
        data.get("text", ""),
        When(*condition),
        tuple(light) if isinstance(light, list) else light,
        beep=data.get("beep", False),
        led=data.get("led"),
    )


def read_alarms_json(folder: Path) -> list[MicroAlarm]:
    """Return the alarms of `alarms.json` in *folder*.

    Raises:
        WorkspaceError: The file does not hold valid JSON for alarms. The error lists every problem.
        OSError: The file cannot be read.
    """
    # A number with a point means what the operator reads, as a `Decimal` does in Python.
    return load_records(folder / ALARMS_FILE, "alarms", _alarm_from_json, parse_float=Decimal)


def alarms_hash(folder: Path) -> str | None:
    """Return the hash of `alarms.json` in *folder*, or None if there is no such file."""
    return file_hashes(folder, [ALARMS_FILE]).get(ALARMS_FILE)


def read_alarm_base(folder: Path) -> AlarmBase | None:
    """Return what `.pycmore/alarms.json` in *folder* holds, or None if there is no such file.

    Raises:
        WorkspaceError: The file is not valid.
        OSError: The file cannot be read.
    """
    path = folder / ALARM_BASE_FILE
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_bytes())
        base = AlarmBase(**{name: value for name, value in data.items() if name != "version"})
        texts = [base.file, base.fingerprint, base.written, base.time, base.copy or ""]
        texts += base.tags.values()
        if not all(isinstance(each, str) for each in texts):
            raise TypeError("a value is not a text")
    except (AttributeError, TypeError, ValueError) as err:
        raise WorkspaceError(
            [f"{path} is not valid ({err}). Run pycmore pull {folder} --alarms FILE.mgp --force."]
        ) from err
    return base


def write_alarm_base(folder: Path, base: AlarmBase) -> None:
    """Write *base* to `.pycmore/alarms.json` in *folder*."""
    path = folder / ALARM_BASE_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    replace_file(path, json_bytes({"version": FORMAT_VERSION, **asdict(base)}))


def alarm_changes(file: AlarmFile, alarms: Sequence[MicroAlarm]) -> tuple[list[Change], int]:
    """Return what changes if *alarms* replace those of *file*, and how many alarms stay.

    The key of a change is the number of the alarm in *alarms*, and for one that goes its number in *file*. Two
    conditions that C-more Micro saves in one way are no change.
    """
    old, new = file.alarms, [*alarms]
    before, after = file.meanings(old), file.meanings(new)
    changes, same = [], 0
    for step, first, last, start, stop in SequenceMatcher(
        None, before, after, autojunk=False
    ).get_opcodes():
        if step == "equal":
            same += stop - start
            continue
        for place in range(max(last - first, stop - start)):
            here = first + place if first + place < last else None
            there = start + place if start + place < stop else None
            was = {} if here is None else alarm_json(old[here])
            becomes = {} if there is None else alarm_json(new[there])
            if here is not None and there is not None and before[here][1] == after[there][1]:
                becomes["condition"] = was["condition"]
            fields = [
                (name, was.get(name, "null"), becomes.get(name, "null"))
                for name in _KEYS
                if was.get(name) != becomes.get(name)
            ]
            action = "add" if here is None else "remove" if there is None else "update"
            number = there if there is not None else here
            assert number is not None
            changes.append(Change("alarms", str(number + 1), action, tuple(fields)))
    return changes, same
