# pycmore Agent Guidance

`pycmore` reads and writes the files that AutomationDirect C-more Programming Software (CM5, v9.03) imports and exports: the tag name database, the Event Manager database, the message database and Language Edit. pyrung will consume it. The plan is [docs/prd.md](docs/prd.md) and the GitHub issues of milestone "Phase 1".

## Commands

- **Install**: `uv sync --all-extras --dev`
- **All (install + lint + test)**: `make`
- **Test**: `make test` (`uv run pytest`). Tests marked `cmore` drive C-more. They run only with `PYCMORE_LIVE=1` set, on a machine with C-more 9.03 installed.
- **Lint**: `make lint` (`ruff check --fix`, `ruff format`, `ty check`). It edits files.
- **Multi-branch work**: the bob plugin's `/bob` skill. This repo's settings for it are in `.claude/bob/`.

## Layout

- `src/pycmore/`: one module per C-more file format (`tags.py`, `events.py`, `messages.py`, `language.py`), plus shared helpers (`_xls.py`, `_common.py`, `colors.py`) and the CLICK preset (`click.py`).
- `devtools/`: the runner that drives C-more (`cmore_desktop.py`, `cmore_runner.py`). It is a development tool, Windows only, and not part of the package.
- `tests/fixtures/cmore/v9.03/`: files C-more wrote. Ground truth.
- `spike/`: the first experiments and `spike/FINDINGS.md`. Reference only; ruff and ty skip it.

## Conventions

- Follow pyclickplc's shape (`../pyclickplc`): `read_*`, `write_*` and `format_*` functions per format, frozen dataclasses for records, nested dataclasses where C-more nests options (an event's trigger and its actions).
- What pycmore writes must match what C-more writes: CSV byte for byte, `.xls` row for row (C-more writes `.xls` through the Jet driver; do not copy its byte layout). Test against a C-more-written fixture. A reader and its writer agree: a write followed by a read gives back what was written.
- Every format has a field-mapping test: a fixture built in C-more with a distinct value in every field, and a test that `read_*` puts each value in the right dataclass field. A round trip cannot catch a reader and writer that swap the same two columns.
- The `.xls` writer is pure Python. A Jet-based writer (32-bit Python) may live in `devtools/` as a reference, never in the package.
- Never edit a fixture to fit the code. `.gitattributes` keeps fixture bytes as C-more wrote them.
- A name in `__all__` is public.
- src layout; Python 3.11+; ruff line length 100.

## The runner

- It runs EA-PGM on a hidden desktop (`CreateDesktop`), never on Sam's screen, and kills its own process tree when done.
- `devtools/visible_probe.py` is the one exception. It runs a pipeline on Sam's screen, and only for a probe that Sam has allowed by name and that its `PROBES` lists. `PROBES` is empty when no probe is allowed, so each new probe needs a commit that Sam sees.
- It works only on copies of projects in its `--out` folder. It never opens, saves over or deletes Sam's projects, and never transfers to a panel.
- It saves only with Save Project As. A probe on 2026-12-17 found that Save Project also copies the project, as it was before the save, to `Documents\AutomationDirect\C-moreCM5\Backup\<name>.cmbk`, outside `--out`, so Save Project is not in the allowlist. Save Project As left no `.cmbk` there after the pipeline runs.
- Every `WM_COMMAND` goes through an allowlist.
- It never presses a control that is disabled or hidden (MSAA state), and reads every press back. Win32 `BM_GETCHECK` is wrong for WinForms controls; use MSAA.
- It checks results by exporting and diffing files, not by reading the screen.
- Any dialog it does not expect stops the run and dumps every window (JSON + PNG).
- It refuses to run any EA-PGM but 9.03 (file version), and records the version, the git SHA, the import options and the hashes of the base project and the candidate in `result.json`.
- Only one EA-PGM at a time, through the lock file the runner takes (`../pycmore-wt/.bob/cmore.lock`). If the lock is held, work on something else; do not wait in a loop.

## Round trips

- `devtools/cmore_runner.py roundtrip` runs one. Its module docstring lists the kinds, the verdicts and the exit codes. `normalize_rows` and `compare` hold the normalization rules.
- A round-trip candidate is built from dataclasses in code, with edge cases that no fixture holds. Never round-trip a fixture, or a file copied from one, as proof of a format.
- The diff compares the candidate with the rows that the import added or changed (export after minus export before). The normalization rules live in one place in the runner; a branch that changes them says so in its pull request, and the reviewer checks why.
- A round trip with any row in C-more's import log, even a warning, has not passed.

## Writing

Prose follows the `writing` skill in the bob plugin (`/bob:writing`). Read it before you write a commit message, docs, a docstring, a comment or a message.
