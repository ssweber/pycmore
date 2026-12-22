"""Run one ``pipeline`` on the user's own desktop, as a probe that Sam has allowed by name.

    uv run python devtools/visible_probe.py --probe NAME --project PROJECT
        --out DIR --import KIND FILE [--import KIND FILE]... --expect KIND FILE
        [--expect KIND FILE]... [--timeout SECONDS]

The runner always starts EA-PGM on a hidden desktop. This script is the one exception. It
runs ``cmore_runner.pipeline`` with every rule of the runner, but EA-PGM opens on the user's
screen (``WinSta0\\Default``). Use it only to check whether a fault that a run on the hidden
desktop showed also happens on a visible one.

The script refuses to start unless ``--probe`` names a probe in ``PROBES``. No option of
``cmore_runner`` starts EA-PGM on a visible desktop. The script adds ``"desktop": "visible"``
and ``"probe"`` to the run's result.json. The run fails before EA-PGM starts if another EA-PGM
runs. It takes every slot of the C-more lock, so no other run of the runner can start one
later.

Do not touch the mouse or the keyboard while EA-PGM is on the screen. A click could change
what the run does.
"""

from __future__ import annotations

import argparse
import json
import sys
from ctypes import wintypes
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import cmore_desktop as cd  # noqa: E402
import cmore_runner as cr  # noqa: E402

#: The probes that Sam has allowed, and the question that each one answers. It is empty when
#: no probe is allowed, so that each new probe needs a commit that Sam sees. Issue #39 ran the
#: probe "offtext-visible": "Does EA-PGM crash after a Language Edit import of an OffText row
#: on a visible desktop too?"
PROBES: dict[str, str] = {}


class VisibleDesktop(cd.Win32Desktop):
    """``Win32Desktop`` on the user's desktop, ``WinSta0\\Default``, instead of a hidden one.

    Its EA-PGM opens on the user's screen, so the probe refuses to start while another EA-PGM
    runs.
    """

    refuses_other_ea_pgm = True

    def _make_desktop(self) -> int:
        self._name = "Default"
        open_desktop = self._api.user32.OpenDesktopW
        open_desktop.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        open_desktop.restype = wintypes.HANDLE
        return open_desktop("Default", 0, False, cd.GENERIC_ALL) or 0


def parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--probe", required=True, help=f"one of {sorted(PROBES)}")
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--import", dest="imports", nargs=2, action="append", required=True)
    parser.add_argument("--expect", nargs=2, action="append", required=True)
    parser.add_argument("--timeout", type=float, default=cr.Settings.timeout)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse(argv)
    if args.probe not in PROBES:
        print(f"visible_probe: {args.probe!r} is not one of {sorted(PROBES)}.", file=sys.stderr)
        return 2
    try:
        result = cr.pipeline(
            args.project,
            args.out,
            [(kind, Path(path)) for kind, path in args.imports],
            [(kind, Path(path)) for kind, path in args.expect],
            settings=cr.Settings(timeout=args.timeout),
            alone=True,
            desktop_factory=VisibleDesktop,
        )
    except cr.RunnerError as exc:
        print(f"visible_probe: {exc}", file=sys.stderr)
        return 2
    path = args.out.resolve() / "result.json"
    result = json.loads(path.read_text(encoding="utf-8"))
    result["desktop"] = "visible"
    result["probe"] = args.probe
    path.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("status", "verdict", "error", "crashes")}, indent=1))
    return 0 if result["status"] == "ok" and result["verdict"] == cr.ACCEPTED else 1


if __name__ == "__main__":
    sys.exit(main())
