# BOB profile: pycmore

This file holds the repo-specific settings that the bob plugin's skill and agents use.

## Paths and branches

- Main checkout `C:/Users/Sam/Documents/GitHub/pycmore`, base `main`. There is no merge queue.
  Each READY branch becomes its own pull request (the skill's section 3a).
- Worktrees `../pycmore-wt/<name>` on `bob/<name>` (`run.py worktree new <name>`).
- Job notes (`<jobs>`, `jobs_dir` in config.toml): `../pycmore-wt/.bob/jobs/<name>/`
  (`BRIEF.md`, `HANDOFF.md`, `REVIEW.md`, `PR.md`) and `../pycmore-wt/.bob/jobs/<arc>/LEDGER.md`.
- GitHub issues track open work across all milestones, including issues without a milestone.
  Read the issue before starting. Check for duplicates before opening one. The pull request
  that finishes the work says `Closes #N`. See `docs/prd.md` for the original design.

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

- AGENTS.md is the contract, including its runner rules. `src/pycmore/live/AGENTS.md` and
  `devtools/AGENTS.md` are part of it.
- What pycmore writes must match what C-more writes. Test it against a C-more-written fixture.
  A reader and its writer agree, so a write followed by a read gives back what was written.
- A format is done only when it meets docs/prd.md, "Done, per format": a field-mapping test
  against a fixture with distinct values, and a live round trip of a candidate built from
  dataclasses (never from a fixture). The pull request quotes the `result.json` of that run.
- A passing round trip proves only that C-more accepted the file and gave the same rows back.
  It does not prove the reader maps columns to the right fields. Reviewers check the
  field-mapping test, and check that `result.json`'s candidate hash matches a file the branch's
  code generates.
- A bug fix comes with a regression test that fails on the base and passes on the branch.
- A value is checked once, where it becomes typed, in the right layer. A review asks whether a
  check is in the right layer, not only whether it works.
- Never merge an outside pull request without Sam's OK.
- Prose follows the Writing section of AGENTS.md. Do not tell the history of a change in docs
  or comments, and do not use marketing words.

## Ground truth

Ground truth is the files that C-more 9.03 wrote (`tests/fixtures/cmore/v9.03/`) and what
C-more answered when the runner imported a file. Never edit a fixture to fit the code. Agents
never touch Sam's real C-more projects (`Documents/AutomationDirect/`) except to copy a sample
into a run's `--out` folder, and never transfer to a panel. They open C-more on the visible
desktop only for a probe that Sam has allowed by name, and only for that probe. The runner
never does: it always uses the hidden desktop. Questions that only Sam can answer go in the
issue, batched, and the branch waits.

## C-more runs

At most two agents at a time may run EA-PGM, each with its own `--out` folder. Only one of them may
run EA1-PGM. `devtools/cmore_desktop.py` (`cmore_session`) takes a slot of the lock,
`../pycmore-wt/.bob/cmore1.lock` or `cmore2.lock`, before it launches EA-PGM and frees it when it
ends. It also makes the hidden desktop. A script that does not use `cmore_session` takes the whole
lock by hand: it creates `cmore.lock` with its name in it, fails if the file exists, and deletes it
after. No other run starts meanwhile. If no slot is free, the builder hands back or works on its
pure-code part; it does not wait in a loop. A branch without these two slots needs C-more alone, so
rebase it before you run it next to another.
Leave no EA-PGM running that you started, and never end one that you did not start: it can be
Sam's.

Agents do the C-more work in every issue, the ones labelled `sam` too. An issue that says only
Sam can answer it waits for Sam.

## Ask C-more before you build

Only C-more can show what a file does. Ask it before the build. Only two agents at a time
can run C-more, and each wrong guess needs another run.

- Before a builder writes a new object type, Bob has C-more draw a sheet of samples of that type:
  the default object, each style, a small and a large size, and the settings that the function
  will offer. Bob can give the run to a separate agent. The brief for the build names the pictures.
- `devtools/ea9_sheet.py` makes the sheets for the EA9 objects. Print the rows with
  `--type TYPE --values 8 --rows`, add rows for the sizes, and run the edited file. Put the
  largest size in a sheet of its own.
- A sheet does not show whether pycmore refuses a valid call, or whether an error message helps
  the user. The reviewer checks both. No sheet shows what a panel does.

## Models

| Work | Builder | Reviewer |
|---|---|---|
| Code that works on the project that Sam has open, such as `push`, `undo`, `screenshot` and `add-screens`: `src/pycmore/cli.py`, `src/pycmore/ea9/_source.py` and `src/pycmore/live/`, without `_hidden.py` and `_session.py` | Opus, `effort: high` | Opus, `effort: high` |
| Code that every EA9 object uses: all of `src/pycmore/ea9/`, without `cmpv.py`, `_source.py`, `_images.py` and `kinds/` | Opus, `effort: high` | Opus, `effort: high` |
| A small job that has a file from C-more to match exactly | Sonnet | Opus, `effort: medium` |
| Everything else, such as new object types, file formats, the runner and C-more probes | Opus, `effort: medium` | Opus, `effort: medium` |

- If a branch fits several rows, the first of them applies.
- Read-only code questions go to `bob:bob-investigator`, Sonnet.

## Machine budget

Run up to ~4 builders in parallel, at most two of them on a `needs-cmore` issue (see C-more
runs), and up to `targeted_slots` (3) bounded runs at once.

## Releases

The release is Sam's. Never tag or publish.

## Gotcha

Agent `isolation: worktree` may fail here, because the cwd says `documents` and git says
`Documents`. Always use `run.py worktree new`, and give the builder the path in its brief.
