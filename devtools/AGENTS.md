# The runner: details

The root [AGENTS.md](../AGENTS.md) has what the runner may and may not do, under "The runner". This file has the rest.

## Steps and results

- It checks results by exporting and diffing files, not by reading the screen.
- One step may take `STEP_TIMEOUT` seconds, which `devtools/cmore_runner.py` sets and explains. `cmore_runner.Settings()` has this limit. A live test that calls `convert_ea9` passes `timeout=cr.STEP_TIMEOUT`.
- `other_ea_pgm` in `result.json` says whether another EA-PGM or EA1-PGM ran at the start or the end of a session. It can be Sam's or that of the second run. The value does not say which.

## The C-more lock

These rules hold for the lock:

- A run of EA1-PGM tries the last slot, `cmore2.lock`, first. Two runs of EA1-PGM may go on at the same time.
- `cmore.lock` exists while a slot is taken, because older branches know only that file. They refuse to start while it exists. If older code holds it, or a script made it by hand, no other run starts.
- If a run was killed, its slot file stays. A later run that needs the slot deletes the file, takes the slot and prints a line about it. It does so only if the file names a pid, no process with that pid runs, and no process that the run started still runs. `devtools/ended_runs.py` checks this. It cannot see a process if the one that started it has ended too.
- The empty files `cmore.start` and `cmore.slots` stay in the folder. They do not mean that C-more runs.
- The trial of 2026-12-22 compared the pictures, the exported rows, the results and the screen files of runs in pairs with those of single runs, for EA-PGM 9.03 and EA1-PGM. All 75 paired runs were equal, but in an earlier round one of 23 stopped at a scroll without effect, whose cause is unknown. "What two EA-PGMs share" in [spike/tempfolder/NOTES.md](../spike/tempfolder/NOTES.md) lists what the trial did not cover, such as EA-PGM 6.80, the clipboard, `push` and the import of screens. Both runs share the clipboard and C-more's settings in the registry. Of those settings, the trial saw a run change only the last folder of each import and export.

## A simulator in a test

- `simulate` in `devtools/cmore_simulator.py` runs the simulator of C-more 9.03 for a test. `tests/test_simulator_live.py` runs many tests in one session, for a CM5-T4W only, on the project that `tests/simulator_project.py` writes.
- `simulate(..., program=EA9)` runs the simulator of the EA9 editor 6.80 for a test. `tests/test_simulator_live.py` runs the same tests there, in a second session, for an EA9-T7CL. `tests/test_password_groups_live.py` enters passwords in both simulators.
- `simulate(..., program=T4CL)` runs the simulator of C-more Micro 4.51 for a test. `tests/test_simulator_micro_live.py` runs the project of `tests/simulator_micro_project.py` in the simulator of C-more Micro 4.51. Then it moves the project to a CM5-T4W and runs the same tests in the simulator of 9.03. `tests/test_simulator_micro_dials_live.py` does both for `bar` and `gauge`, and `tests/test_simulator_micro_overlaps_live.py` for objects that lie on each other.
