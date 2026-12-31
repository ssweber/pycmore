"""Let the hidden EA1-PGM 4.51 save a project of `tests/micro_fields.py`, and picture its screens.

    uv run python devtools/micro_field_fixture.py run --project selectors --out DIR
    uv run python devtools/micro_field_fixture.py store --project selectors --out DIR

The projects are `fields`, `selectors`, `controls`, `words`, `texts`, `alarms`, `dials`, `targets`, `drawings`,
`pictures`, `panel` and `trends`. EA1-PGM saved `fields.mgp` with the frame Button-1. pycmore writes
Button-2 for it, so do not store `fields` again, or the tests lose the only file with Button-1. pycmore
0.4.0 or older wrote that file, with scaling on four numbers and a display tag on two entries. `write_micro`
refuses both. `OLDER` in `tests/micro_fields.py` lists what the file has and the project of `run` does not.

`run` needs Windows and C-more Micro 4.51, and it takes the C-more lock. It writes these files to DIR:

- `out/saved.mgp`: the project after EA1-PGM opened and saved it. This is the fixture.
- `screen<n>/record/*.png`: the picture of screen n in EA1-PGM.
- `screen<n>.txt`: what each object of screen n must look like, and the settings that no picture shows.
- `screen<n>_2`, `screen<n>_3`: the same for the objects that the first picture cuts off at the right.

Compare each picture with its text file, because `write_micro` and `read_micro` would agree on a wrong place
for a setting. For the settings that no picture shows, `tests/test_micro_settings.py` compares the names in
EA1-PGM.exe. Its table `UNCLEAR` has the fields that neither proves. To check those, open a copy of
`out/saved.mgp` in EA1-PGM and look in the dialogs of the objects.

`run` for `alarms` opens a project without alarms, makes those of `tests/micro_fields.py` in the Alarm Control Setup
of EA1-PGM (`micro_alarms.py`), and saves it. It makes no other picture than those of the dialog.

`store` starts no program. It copies `out/saved.mgp` to `<project>.mgp` in `tests/fixtures/cmore-micro/v4.51`. It
refuses a file that differs from the project that `run` wrote, or that names the user, the computer or a
user's folder. `tests/test_micro_fields.py` then reads the fixture.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ea9_base import private_texts

from pycmore.ea9._object import StyledObject
from pycmore.ea9.micro import write_micro
from pycmore.ea9.objects import Screen
from tests import micro_candidates as candidates
from tests import micro_fields as fields
from tests.micro_candidates import micro_screen

FIXTURES = ROOT / "tests" / "fixtures" / "cmore-micro" / "v4.51"


def unseen(screen: Screen) -> list[str]:
    """Return a line for each object of *screen* with the settings that its picture cannot show."""
    lines = []
    for obj in screen.objects:
        assert isinstance(obj, StyledObject)
        found = [
            f"{path} {value!r}"
            for path, _, value in obj.items()
            if candidates._UNSEEN & {path.rpartition(".")[2], path.partition(".")[0]}
            and path not in ("name", "frame")
        ]
        lines.append(f"{type(obj).__name__} {obj.name!r}: {', '.join(found)}")
    return lines


def open_in_ea1(project: Path, out: Path) -> None:
    """Let EA1-PGM open *project*, picture it and save it as `saved.mgp` in *out*."""
    # `store` works without Windows, and these modules do not.
    import cmore_desktop as cd
    import cmore_runner as cr

    result = cr.open_project(project, out, save_as="saved.mgp", record=True, editor=cd.MICRO)
    if result["status"] != "ok":
        raise SystemExit(f"EA1-PGM did not save {project.name}: {result['error']}")
    if result["changed_outside"]["files"]:
        raise SystemExit(f"The run changed something outside: {result['changed_outside']}")


def make_alarms(name: str, out: Path) -> None:
    """Let EA1-PGM make the alarms of the project *name* in its dialog, and save it as `out/saved.mgp`."""
    import micro_alarms

    screens, tags = fields.PROJECTS[name]
    without = out / "without_alarms.mgp"
    write_micro(without, screens, tags)
    micro_alarms.run(without, fields.ALARMS[name], out / "out")


def run(name: str, out: Path) -> None:
    screens, tags = fields.PROJECTS[name]
    alarms = fields.ALARMS.get(name)
    out.mkdir(parents=True, exist_ok=True)
    written = out / "written.mgp"
    messages = fields.MESSAGES.get(name)
    write_micro(written, screens, tags, messages=messages, alarms=alarms)
    if alarms:
        make_alarms(name, out)
        return
    open_in_ea1(written, out / "out")
    for screen in screens:
        # EA1-PGM shows the screen with the lowest number. The other screens stay blank, because the screen
        # buttons need them.
        others = [micro_screen(s.number, s.title) for s in screens if s.number != 1]
        for n, page in enumerate(candidates.pages(screen), 1):
            name = f"screen{screen.number}" + (f"_{n}" if n > 1 else "")
            project = out / f"{name}.mgp"
            write_micro(project, [page, *others], tags)
            lines = [*candidates.expected(page), "", "Not in the picture:", *unseen(page)]
            (out / f"{name}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
            open_in_ea1(project, out / name)
            print(f"Screen {screen.number} {screen.title}: compare the picture with {name}.txt.")


def store(name: str, out: Path) -> None:
    saved = (out / "out" / "saved.mgp").read_bytes()
    found = candidates.differences((out / "written.mgp").read_bytes(), saved)
    if name in fields.ALARMS:
        # EA1-PGM counts the uses in alarms only after OK in its Tag Name Database.
        found = [line for line in found if ": Ref " not in line]
    if found:
        raise SystemExit("EA1-PGM changed the project:\n" + "\n".join(found))
    names = {os.environ.get(name, "") for name in ("USERNAME", "COMPUTERNAME", "USERDOMAIN")}
    if private := private_texts(saved, sorted(names | {Path.home().name})):
        raise SystemExit(f"The fixture would hold these private texts: {private}")
    fixture = FIXTURES / f"{name}.mgp"
    fixture.write_bytes(saved)
    print(f"Wrote {fixture.relative_to(ROOT)}: {len(saved)} bytes.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("step", choices=("run", "store"))
    parser.add_argument("--project", choices=fields.PROJECTS, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    {"run": run, "store": store}[args.step](args.project, args.out.resolve())


if __name__ == "__main__":
    main()
