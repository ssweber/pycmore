"""Let the hidden EA9 editor 6.80 save the project of `tests/ea9_fields.py`.

    uv run python devtools/ea9_field_fixture.py run --out DIR
    uv run python devtools/ea9_field_fixture.py store --out DIR

`run` needs Windows and the EA9 editor, and it takes the C-more lock. It writes `written.eap9` to DIR. The editor
opens it and saves it as `out/saved.eap9`.

`store` starts no program. It copies `out/saved.eap9` to `tests/fixtures/ea9/v6.80/fields.eap9`. It refuses a file
that names the user, the computer or the folder of a user. `tests/test_ea9_read.py` then reads the fixture.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ea9_base import private_texts

from tests import ea9_fields

FIXTURE = ROOT / "tests" / "fixtures" / "ea9" / "v6.80" / "fields.eap9"


def run(out: Path) -> None:
    # `store` works without Windows, and these modules do not.
    import cmore_desktop as cd
    import cmore_runner as cr

    out.mkdir(parents=True, exist_ok=True)
    written = out / "written.eap9"
    ea9_fields.write(written)
    result = cr.open_project(written, out / "out", save_as="saved.eap9", editor=cd.EA9)
    if result["status"] != "ok":
        raise SystemExit(f"The editor did not save {written.name}: {result['error']}")
    print(f"Saved {out / 'out' / 'saved.eap9'}.")


def store(out: Path) -> None:
    saved = (out / "out" / "saved.eap9").read_bytes()
    names = {os.environ.get(name, "") for name in ("USERNAME", "COMPUTERNAME", "USERDOMAIN")}
    if private := private_texts(saved, sorted(names | {Path.home().name})):
        raise SystemExit(f"The fixture would hold these private texts: {private}")
    FIXTURE.parent.mkdir(parents=True, exist_ok=True)
    FIXTURE.write_bytes(saved)
    print(f"Wrote {FIXTURE.relative_to(ROOT)}: {len(saved)} bytes.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("step", choices=("run", "store"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    {"run": run, "store": store}[args.step](args.out.resolve())


if __name__ == "__main__":
    main()
