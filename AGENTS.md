# pycmore Agent Guidance

`pycmore` reads and writes the files that AutomationDirect C-more Programming Software (CM5, v9.03) imports and exports: the tag name database, the Event Manager database, the message database and Language Edit. pyrung will consume it. The plan is [docs/prd.md](docs/prd.md) and the GitHub issues of milestone "Phase 1".

## Commands

- **Install**: `uv sync --all-extras --dev`
- **All (install + lint + test)**: `make`
- **Test**: `make test` (`uv run pytest`)
- **Lint**: `make lint` (`ruff check --fix`, `ruff format`, `ty check`). It edits files.
- **Multi-branch work**: the bob plugin's `/bob` skill. This repo's settings for it are in `.claude/bob/`.

## Layout

- `src/pycmore/`: one module per C-more file format (`tags.py`, `events.py`, `messages.py`, `language.py`), plus shared helpers (`_xls.py`, `colors.py`).
- `devtools/`: the runner that drives C-more (`cmore_desktop.py`, `cmore_runner.py`). It is a development tool, Windows only, and not part of the package.
- `tests/fixtures/cmore/v9.03/`: files C-more wrote. Ground truth.
- `spike/`: the first experiments and `spike/FINDINGS.md`. Reference only; ruff and ty skip it.

## Conventions

- Follow pyclickplc's shape (`../pyclickplc`): `read_*`, `write_*` and `format_*` functions per format, frozen dataclasses for records, nested dataclasses where C-more nests options (an event's trigger and its actions).
- What pycmore writes must match what C-more writes. Test it against a C-more-written fixture, byte for byte where C-more's writer is deterministic. A reader and its writer agree: a write followed by a read gives back what was written.
- Never edit a fixture to fit the code. `.gitattributes` keeps fixture bytes as C-more wrote them.
- A name in `__all__` is public.
- src layout; Python 3.11+; ruff line length 100.

## The runner

- It runs EA-PGM on a hidden desktop (`CreateDesktop`), never on Sam's screen, and kills its own process tree when done.
- It works only on copies of projects in its `--out` folder. It never opens, saves over or deletes Sam's projects, and never transfers to a panel.
- Every `WM_COMMAND` goes through an allowlist.
- It never presses a control that is disabled or hidden (MSAA state), and reads every press back. Win32 `BM_GETCHECK` is wrong for WinForms controls; use MSAA.
- It checks results by exporting and diffing files, not by reading the screen.
- Any dialog it does not expect stops the run and dumps every window (JSON + PNG).

## Writing

Prose follows the `writing` skill in the bob plugin (`/bob:writing`). Read it before you write a commit message, docs, a docstring, a comment or a message.
