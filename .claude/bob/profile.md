# BOB profile: pycmore

This file holds the repo-specific settings that the bob plugin's skill and agents use.

## Paths and branches

- Main checkout `C:/Users/Sam/Documents/GitHub/pycmore`, base `main`. There is no merge queue.
  Each READY branch becomes its own pull request (the skill's section 3a).
- Worktrees `../pycmore-wt/<name>` on `bob/<name>` (`run.py worktree new <name>`).
- Job notes (`<jobs>`, `jobs_dir` in config.toml): `../pycmore-wt/.bob/jobs/<name>/`
  (`BRIEF.md`, `HANDOFF.md`, `REVIEW.md`, `PR.md`) and `../pycmore-wt/.bob/jobs/<arc>/LEDGER.md`.
- The plan of record is the GitHub issues of milestone "Phase 1" and `docs/prd.md`. A branch
  that closes an issue says `Closes #N` in its pull request.

## Environment (put in every builder and reviewer brief)

- `make lint` edits files (ruff fix and format, ty). `make test` runs the suite. Targeted pytest
  is fine.
- Do not put multi-line content inline in a shell command (heredocs, `python -c`). Write a file
  with Write, then run it.
- C-more 9.03 is installed at `C:/Program Files (x86)/AutomationDirect/C-more HMI Ver9.03`.
  Read `spike/FINDINGS.md` before any work that drives it.

## Gate

The local gate is `make lint && make test`. Run it on the branch's last commit. Afterwards the
worktree must be clean, which means lint rewrote nothing. Read the gate's exit code directly,
never through a pipe without `pipefail`.

GitHub CI reruns lint and tests on Python 3.11-3.14 on ubuntu. Tests that need Windows or C-more
are skipped there; a branch that changes the runner says in its pull request which live runs it
made and what they returned.

## Correctness contract (put in every builder and reviewer brief)

- AGENTS.md is the contract, including its runner rules.
- What pycmore writes must match what C-more writes. Test it against a C-more-written fixture.
  A reader and its writer agree, so a write followed by a read gives back what was written.
- A format is done only when the runner's `roundtrip` imports a generated file into a base
  project with no errors and the export that follows matches (docs/prd.md, "Done, per format").
  The pull request quotes the `result.json` of that run.
- A bug fix comes with a regression test that fails on the base and passes on the branch.
- Prose follows the Writing section of AGENTS.md. Do not tell the history of a change in docs
  or comments, and do not use marketing words.

## Ground truth

Ground truth is the files that C-more 9.03 wrote (`tests/fixtures/cmore/v9.03/`) and what
C-more answered when the runner imported a file. Never edit a fixture to fit the code. Agents
never touch Sam's real C-more projects (`Documents/AutomationDirect/`) except to copy a sample
into a run's `--out` folder, never open C-more on the visible desktop, and never transfer to a
panel. Questions that only Sam can answer go in the issue, batched, and the branch waits.

## C-more runs

Until issue "Can two EA-PGMs run at once" is answered, only one agent at a time may run EA-PGM.
Take the `needs-cmore` slot: check `run.py ps --all` for `EA-PGM.exe` first, and leave none
running when you finish.

## Models

- Builders: Opus at `effort: medium` for the desktop layer and runner lifecycle (`devtools/`);
  Sonnet for format capture, format notes, dataclasses, readers and writers, tests and docs.
  The runner's round trip checks format work, so a Sonnet builder cannot pass a wrong format.
- Reviewers: Opus at `effort: low` for everything; Opus at `effort: medium` for `devtools/`.
- Read-only code questions: `bob:bob-investigator`, Sonnet.

## Machine budget

Run up to ~4 builders in parallel, at most one of them on a `needs-cmore` issue (see C-more
runs), and up to `targeted_slots` (3) bounded runs at once.

## Releases

The release is Sam's. Never tag or publish.

## Gotcha

Agent `isolation: worktree` may fail here, because the cwd says `documents` and git says
`Documents`. Always use `run.py worktree new`, and give the builder the path in its brief.
