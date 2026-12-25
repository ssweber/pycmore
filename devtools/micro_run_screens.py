"""Run the live tests of `write_micro` in the hidden EA1-PGM, and skip those that have passed.

    uv run python devtools/micro_run_screens.py --out DIR

First it makes the blank project for a CLICK on Ethernet, if the package does not have it. That adds the
file `src/pycmore/ea9/base_ea3_t4cl_ethernet.mgp.gz`. Then it runs each test of
`tests/test_micro_project_live.py` on its own. DIR/<step> holds the files, the pictures and the log of a
step. An empty file DIR/<step>.passed marks a step that passed. Delete it to run the step again.

`--only NAME` runs only the steps whose name has NAME in it. `--list` prints the names.

It goes on after a step that failed, and then ends with 1. It stops if a step did not end within
`TIME_LIMIT`, or if no slot of the C-more lock is free after a step. It then says which files the slots are
and what to do, because every later step would fail.

`tests/test_micro_project_live.py` writes a file such as `expected1.txt` for each picture. It says what
each object must look like. No test compares the two, so somebody has to.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import cmore_desktop as cd

ROOT = Path(__file__).resolve().parents[1]

TESTS = "tests/test_micro_project_live.py"
BASE = ROOT / "src" / "pycmore" / "ea9" / "base_ea3_t4cl_ethernet.mgp.gz"
PLC = "AutomationDirect CLICK Ethernet"
# Seconds for one step. A run of EA1-PGM takes less than a minute. The limit is longer than the one inside
# the import test, so that the test ends its own EA1-PGM first.
TIME_LIMIT = 900


class Stopped(Exception):
    """Raised when no other step can run."""


def check_lock(lock: Path) -> None:
    """Raise Stopped if no slot of the C-more lock is free, also if a run that ended has left its slot
    behind."""
    try:
        with cd.CmoreLock(lock, "micro_run_screens.py checks the lock", micro=True):
            pass
    except cd.LockHeldError as error:
        raise Stopped(str(error)) from None


def run(*command: str, log: Path) -> bool:
    """Run Python with *command*, and write what it prints to *log*. Return True if it succeeded.

    Raises:
        Stopped: the command did not end within `TIME_LIMIT`, or no slot of the lock is free after it.
    """
    environment = {**os.environ, "PYCMORE_LIVE": "1"}
    try:
        done = subprocess.run(
            [sys.executable, *command],
            cwd=ROOT,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=TIME_LIMIT,
        )
    except subprocess.TimeoutExpired as error:
        log.write_bytes(error.stdout or b"")
        lock = cd.default_lock_path()
        reason = (
            f"The step did not end within {TIME_LIMIT} s, so this script ended it. No check has looked for "
            "files and registry values of the user that it changed."
        )
        try:
            check_lock(lock)
        except Stopped as held:
            reason += f" {held}"
        raise Stopped(f"{reason} See {log}.") from None
    log.write_bytes(done.stdout)
    # A test can end its own EA1-PGM after a time limit, and its slot of the lock then stays taken. The
    # next step can use the other one.
    check_lock(cd.default_lock_path())
    return done.returncode == 0


def make_base(out: Path) -> bool:
    if BASE.is_file():
        return True
    folder = out / "base"
    shutil.rmtree(folder, ignore_errors=True)
    new = ("devtools/micro_new_project.py", "blank", "--out", str(folder), "--plc", PLC)
    pack = ("devtools/micro_base.py", str(folder / "blank.mgp"), "--click", "ethernet")
    return run(*new, log=out / "base_new.log") and run(*pack, log=out / "base_pack.log")


def tests() -> list[str]:
    """Return the name of each live test."""
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-m", "cmore", TESTS],
        cwd=ROOT,
        env={**os.environ, "PYCMORE_LIVE": "1"},
        capture_output=True,
        text=True,
        check=True,
    )
    return [line for line in done.stdout.splitlines() if line.startswith(TESTS)]


def step_name(test: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", test.partition("::")[2]).strip("_")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--list", action="store_true", help="only list the steps, and start nothing"
    )
    parser.add_argument(
        "--only", metavar="NAME", default="", help="run only the steps with NAME in it"
    )
    args = parser.parse_args()
    steps = {step_name(test): test for test in tests()}
    wanted = [name for name in ("base", *steps) if args.only in name]
    if not wanted:
        parser.error(f"No step has {args.only!r} in its name. --list prints the names.")
    if args.list:
        print("\n".join(wanted))
        return 0
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    try:
        return run_steps(out, wanted, steps)
    except Stopped as stopped:
        print(f"stopped. {stopped}", flush=True)
        return 1


def run_steps(out: Path, wanted: list[str], tests: dict[str, str]) -> int:
    """Run the steps *wanted*. *tests* has the test of each step but `base`. Return the exit code."""
    check_lock(cd.default_lock_path())
    failed = False
    for step in wanted:
        if step == "base":
            if not make_base(out):
                # The tests with the serial port do not need this base.
                failed = True
                print("failed base, see base_new.log and base_pack.log", flush=True)
            continue
        passed = out / f"{step}.passed"
        if passed.exists():
            print(f"skipped {step}, it has passed", flush=True)
            continue
        command = ("-m", "pytest", "-q", "-p", "no:cacheprovider", "--basetemp", str(out / step))
        if run(*command, tests[step], log=out / f"{step}.log"):
            passed.touch()
            print(f"passed {step}", flush=True)
        else:
            failed = True
            print(f"failed {step}, see {step}.log", flush=True)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
