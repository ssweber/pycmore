# pycmore Agent Guidance

`pycmore` reads and writes the files that AutomationDirect C-more Programming Software (CM5, v9.03) imports and exports: the tag name database, the Event Manager database, the message database and Language Edit. pyrung will consume it. GitHub issues track current work. See [docs/prd.md](docs/prd.md) for the original design.

## Commands

- **Install**: `uv sync --all-extras --dev`
- **All (install + lint + test)**: `make`
- **Test**: `make test` (`uv run pytest`). Tests marked `cmore` drive C-more. They run only with `PYCMORE_LIVE=1` set, on a machine with C-more 9.03 installed. `tests/test_micro_live.py`, `tests/test_micro_project_live.py`, `tests/test_micro_move_live.py`, `tests/test_micro_tables_live.py`, `tests/test_simulator_micro_live.py`, `tests/test_simulator_micro_overlaps_live.py`, `tests/test_simulator_micro_drawings_live.py` and `tests/test_simulator_micro_pictures_live.py` also need C-more Micro 4.51. The test marked `ea9` reads the DLLs of the installed EA9 editor 6.80 and takes about 40 seconds. It runs only with `PYCMORE_EA9=1` set. Run it after a change to `devtools/ea9_*`. Three of its helper processes crash each time, and Windows logs that.
- **Lint**: `make lint` (`ruff check --fix`, `ruff format`, `ty check`). It edits files.
- **Docs**: `make docs-check` builds the site in strict mode and checks it. `make docs-serve` shows it on your computer. `tests/test_docs.py` runs the commands and the Python examples of the docs.
- **Multi-branch work**: the bob plugin's `/bob` skill. This repo's settings for it are in `.claude/bob/`.

## Layout

- `src/pycmore/`: one module per C-more file format (`tags.py`, `events.py`, `messages.py`, `language.py`), plus shared helpers (`_xls.py`, `_common.py`, `colors.py`), the addresses and tag files of the CLICK (`_clicks.py`) and the Productivity (`_productivity.py`), the tag file of the Do-more (`_domore.py`), the addresses of the Do-more and of other PLCs (`_plcs.py`), and the choice between them (`_addresses.py`).
- `src/pycmore/cli.py` and `src/pycmore/live/`: the `pycmore` command, which reads and changes the project that is open in C-more. [docs/guides/command.md](docs/guides/command.md) describes it.
- `src/pycmore/ea9/`: a private package that reads and writes the project files (`.eap9`) of the C-more EA9 editor. It writes only the layout of version 6.52.
  - **Object types:** `kinds/` has one module for each family of object types, with everything that is special about a type: its dataclass, its settings, its look, its checks and its function, such as `button`. [docs/research/adding-an-object.md](docs/research/adding-an-object.md) has all the steps to add a type, and the docstring of `kinds/__init__.py` has those for the code. The other modules must not name a type to treat it in a special way.
  - **Settings and checks:** `_object.py` has the base class of the dataclasses, `_calls.py` what the functions share, and `_schema.py` the rules of the settings. `_checks.py` checks the tags of the objects of a panel, and `_tag_numbers.py` checks that they all show and compare a tag as the same number. `objects.py` has the dataclass of a screen, `themes.py` the themes and `Theme.style`, and `_convert.py` turns a screen into a record and back.
  - **Screens and layout:** `_layout.py` calculates the rectangles of a screen from rows, columns and grids. `_blocks.py` has the `with` blocks, `place`, `LayoutError` and `LayoutWarning`. `_panels.py` has `PanelSize` and the sizes of the panels. `_sizes.py` has the gaps, the smallest size for a finger and the fonts, for 4 inch panels and for larger ones. `build.py` has `panel`, `screen`, `pages` and `group`, and exports every function that builds a screen. `svg.py` draws a preview of a screen with the shapes of `_draw.py`. `tests/test_ea9_feel.py` checks that the functions of all types feel the same. Its table `WORDS` has the arguments that they may have.
  - **`.eap9` files:** `project.py` has `write_ea9`, which writes a project from screens and tags. It starts from `base_t7cl.eap9.gz`. It can write tags, and another PLC than the `DEV001` of the base, only on Windows.
  - **PLCs and projects:** `_devices.py` decides which PLCs the file has, their numbers, and the cells of each address. With `workspace=`, it reads them from `.pycmore/base.json`, where `pull` lists the `DeviceID` of each device as `device_ids`, or from a project file. Only `same_plc` in `src/pycmore/tags.py` decides whether two tags are of one PLC. A file has the parts of at most one old project: `one_project` in `_checks.py` refuses more. `machine_problems` there refuses an object whose tag is on another PLC in the file than in its panel. `tests/test_ea9_ways.py` tests each way to a file. A tag has its project in `_origin`, and a screen, an object and an alarm have it in `project`. If you add another part of a file, give it one too. `tests/test_ea9_click_live.py` imports such files into C-more.
  - **Pictures:** `_images.py` reads and writes the section with the pictures, and reads PNG and BMP files. It also mixes their partly clear pixels with a color and reduces large pictures. `tests/test_ea9_images_live.py` checks its pictures in C-more.
  - **Samples:** `tests/test_ea9_samples.py` checks the package against the samples of the installed editor. It skips if they are missing, and fails instead with `PYCMORE_EA9=1` set.
  - **C-more Micro:** `_container.py` and `_records.py` also read and write the project files (`.mgp`) of C-more Micro. Pass them `MICRO`, a `Format`. `micro.py` has `write_micro`, which writes the same screens as an `.mgp` project for an EA3-T4CL or an EA3-T6CL, and `read_micro`, which reads the screens and the tags of an `.mgp` project and lists what `write_micro` would not write again. `move.py` has `move_screens`, which moves these screens to a CM5 or an EA9 panel. `tests/test_micro_move_live.py` checks `move_screens` in EA1-PGM and in C-more 9.03.
  - **Scripts from an old project:** `_script.py` has `write_script`, and `_tag_code.py` writes the lines of a script that make its PLCs and tags.
  - **What differs on a C-more Micro:** `_micro.py` has the differences between C-more Micro and EA9, as data: the name, the settings and the values of each type, and the limits. Add a row there to write another type, and put no special case for C-more Micro into `kinds/`. The docstring of `_micro.py` says when a row is not enough. `_overlaps.py` has the warnings about objects that lie on each other there. [docs/research/micro-screens.md](docs/research/micro-screens.md) describes the design.
  - **Tools and tests for C-more Micro:** `devtools/micro_bindings.py` prints the settings of a type from the installed C-more Micro. `devtools/micro_base.py` makes the blank projects that `write_micro` starts from. Never edit one by hand. `tests/test_micro_settings.py` checks the table against the DLLs of C-more Micro and the names of the settings in EA1-PGM.exe, `tests/test_micro_project_live.py` checks the projects in EA1-PGM, and `devtools/micro_run_screens.py` runs those live tests. `tests/test_micro_samples.py` checks the format against the samples of C-more Micro, and fails without them if `PYCMORE_MICRO=1` is set. `tests/test_micro_fields.py` compares `read_micro` with a project that EA1-PGM saved, and `devtools/micro_field_fixture.py` makes that project. `tests/test_micro_sweep.py` gives `read_micro` each setting and each cell of the tables with a value that a file should not have.
- `src/pycmore/screens.py`: the public names for screens. It only imports them from `ea9/`. It has no enum, because a setting takes a word, such as `"toggle"`. `tests/test_screens.py` checks this. [docs/guides/screens.md](docs/guides/screens.md) describes it.
- `src/pycmore/ea9/themes.py`: `Theme`, `Style` and `Colors`. `src/pycmore/ea9/_theme_file.py` reads a theme from `pycmore.toml` or `[tool.pycmore]` in `pyproject.toml`. Only `panel` reads that file, and only if the caller passes no theme. The `pycmore` command never reads it.
- `docs/`: the documentation site. `docs/gen_reference.py` writes the API reference from the docstrings, and stops if its page list and `pycmore.__all__` differ. It also makes the two pages for `pycmore.screens` from its `__all__` and the settings of `ea9/kinds/`. `tests/test_docs.py` compares the pictures in `docs/guides/images/` with the previews that the examples save. To write them again, run it with `PYCMORE_WRITE_PICTURES=1`. The same tests give the `toml` example of the guide to `panel`. A page that you add goes into `mkdocs.yml`, `docs/gen_llms.py` and `devtools/check_docs_site.py`. The site leaves out `docs/prd.md` and `docs/research/`, which have plans and notes for agents.
- `devtools/`: the runner that drives C-more (`cmore_desktop.py`, `cmore_runner.py`). It is a development tool, Windows only, and not part of the package.
- `src/pycmore/live/_hidden.py`: starts EA-PGM on a hidden desktop, drives its windows and ends it. Only its `HiddenSession` ends the EA-PGM of a session and deletes the temp folder. Its docstring has the rules for errors and Ctrl+C. `devtools/cmore_desktop.py` extends its `Desktop` and `Win32Desktop` for the runner. The desktop in `_hidden.py` may send three commands: Open Project, Save Project As and Close Project. The runner's desktop may send those in `ALLOWED_COMMANDS` in `devtools/cmore_desktop.py`, or for EA1-PGM those in `MICRO_COMMANDS`. The rules in "The runner" about the hidden desktop, presses, the temp folder and ending processes hold for `_hidden.py` and `_session.py` too. Of the `pycmore` commands, only `convert-screens` uses `_hidden.py`.
- `src/pycmore/live/_session.py`: opens, saves and closes a project in the EA-PGM that `_hidden.py` started, and answers its dialogs. `devtools/cmore_runner.py` extends its `Session` for the runner. `convert_ea9` in `src/pycmore/ea9/cmpv.py` uses a subclass of `Session` to turn an `.eap9` file into a `.cmpv`. It is private, and `pycmore convert-screens` calls it. It does not take the C-more lock. Of the C-more that Sam has open, it reads only the window titles. If one of them has the file name of the `.cmpv`, it refuses. A test that calls it, or runs the command against C-more, takes the lock first. It calls `convert_ea9` inside `with StartTurn(lock.path)`, because only one run at a time may start C-more. A test that holds the lock with `alone=True` does not need that.
- `devtools/ea9_bindings.py`: reads the DLLs of the installed EA9 editor 6.80 and writes `devtools/ea9_settings.json`, the table of the settings of each EA9 object type. It starts no EA-PGM. Never edit that table by hand. `devtools/ea9_known_holes.json` is written by hand. It gives a reason for each gap in the table for PushButton, IndicatorLight and NumericEntry.
- `devtools/ea9_base.py`: makes `src/pycmore/ea9/base_t7cl.eap9.gz` from a blank project that the EA9 editor 6.80 saved. It starts no EA-PGM. Its module docstring has the two commands. Never edit the base by hand.
- `devtools/ea9_coverage.py`: prints how much of real EA9 projects pycmore can write, and which types to add next. It starts no EA-PGM.
- `devtools/ea9_sheet.py`: writes an `.eap9` test sheet for one or more EA9 object types, converts it in the runner's EA-PGM and says what C-more made of each setting. A type needs no dataclass. Its module docstring has the format of a sheet and of the results. It reads the converted project only through C-more's window and the `Tag` table, never from a `.kescr` file. It is the only code that scrolls the Property List, with `WM_MOUSEWHEEL`.
- `tests/fixtures/cmore/v9.03/`: files C-more wrote. Ground truth.
- `devtools/new_project.py` and `devtools/import_screens.py`: make a blank project in C-more 9.03 or the EA9 editor, and import the screens of one CM5 project into a copy of another. `devtools/micro_new_project.py` and `devtools/micro_import_screens.py` do the same in EA1-PGM. `devtools/micro_export_tables.py` exports the tags, the messages and the alarm texts of a C-more Micro project. Live tests use all five.
- `spike/`: the first experiments and `spike/FINDINGS.md`. Reference only; ruff and ty skip it. No code outside it imports its scripts. `tests/test_cmore_roundtrip.py` reads the files in `spike/captures/`, and `tests/test_cli.py` reads `spike/tempfolder/sync.sql`.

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
- Every `WM_COMMAND` goes through an allowlist in `devtools/cmore_desktop.py`: `ALLOWED_COMMANDS`, or `MICRO_COMMANDS` for EA1-PGM. `MICRO_COPY_COMMANDS` has the command Simulation too, for an EA1-PGM that runs from a temporary copy. `ALLOWED_COMMANDS` and the lists for EA1-PGM are apart because an id can mean another command in EA1-PGM. Add a command to `MICRO_COMMANDS` only after you have looked it up in the menus of EA1-PGM.
- It never presses a control that is disabled or hidden (MSAA state), and reads every press back. Win32 `BM_GETCHECK` is wrong for WinForms controls; use MSAA.
- It checks results by exporting and diffing files, not by reading the screen.
- Any dialog it does not expect stops the run and dumps every window (JSON + PNG).
- It runs three programs, each in one file version: EA-PGM 9.03 for CM5 projects, EA-PGM 6.80 for EA9 projects (`.eap9`), and EA1-PGM 4.51 for C-more Micro projects (`.mgp`). `EDITORS` in `devtools/cmore_desktop.py` lists them. It refuses any other version. Sam approved 6.80 on 2026-12-21 and EA1-PGM on 2026-12-22, on copies of the installed samples. The runner records the version, the git SHA, the import options and the hashes of the base project and the candidate in `result.json`.
- At most two runs of the runner at a time. Sam approved the second one on 2026-12-22. Each run takes a slot of the C-more lock, `cmore1.lock` or `cmore2.lock` in `../pycmore-wt/.bob/`. If no slot is free, work on something else; do not wait in a loop. These rules hold for the lock:
  - A run of EA1-PGM tries the last slot, `cmore2.lock`, first. Two runs of EA1-PGM may go on at the same time.
  - A run that opens two EA-PGMs, uses the clipboard, or fails if another EA-PGM starts takes both slots: `CmoreLock(..., alone=True)`.
  - `cmore.lock` exists while a slot is taken, because older branches know only that file. They refuse to start while it exists. If older code holds it, or a script made it by hand, no other run starts.
  - The empty files `cmore.start` and `cmore.slots` stay in the folder. They do not mean that C-more runs.
  - The trial of 2026-12-22 compared the pictures, the exported rows, the results and the screen files of runs in pairs with those of single runs, for EA-PGM 9.03 and EA1-PGM. All 75 paired runs were equal, but in an earlier round one of 23 stopped at a scroll without effect, whose cause is unknown. "What two EA-PGMs share" in [spike/tempfolder/NOTES.md](spike/tempfolder/NOTES.md) lists what the trial did not cover, such as EA-PGM 6.80, the clipboard, `push` and the import of screens. Both runs share the clipboard and C-more's settings in the registry. Of those settings, the trial saw a run change only the last folder of each import and export.
- It may run while Sam has C-more open. Sam ruled so on 2026-12-18. Nothing that the runner does may change, remove or lock a file of an EA-PGM that it did not start, and it ends only processes that it started. No message or document may tell a reader to end an EA-PGM without naming the pid of one that the runner started. `visible_probe.py` still refuses while another EA-PGM runs, because it uses Sam's screen. It takes both slots of the lock, so no other run starts beside it.
- Each session gives its EA-PGM a new temp folder (`TEMP` and `TMP`), so its working folder, `CMv9 (<hwnd>)` for 9.03, `EA9 (<hwnd>)` for 6.80 and `C-more micro (<hwnd>)` for EA1-PGM, is not next to the one that holds Sam's open project. The session sends no command until that folder has appeared there, and deletes the temp folder after EA-PGM has ended. Code that needs the working folder looks in `desktop.temp_folder`, never in `%TEMP%`. `tests/test_isolation_live.py` checks only the working folders. Two EA-PGMs still share other things, such as settings and the clipboard, and no test checks those. [spike/tempfolder/NOTES.md](spike/tempfolder/NOTES.md), "What two EA-PGMs share", lists them.
- The hidden desktops of the runner, the tests and the probes share one Desktop Window Manager (`dwm.exe`) with Sam's screen. On 2026-12-22, probes and test runs made thousands of hidden desktops. `dwm.exe` then used two cores and stopped answering for some minutes, and C-more hung at its start. Later that day, `dwm.exe` still answered slowly for up to a minute after each start of C-more. That the desktops caused it is likely, but nobody has proved it. So a test or a probe must not make a desktop for each case. Make one desktop and use it again, as `shared_desktop` in `tests/test_hidden.py` does. Each `cmore_session` makes one desktop, so do as many steps as you can in one session. Do not run tests that make desktops while the runner has C-more open.
- EA-PGM 9.03 can connect to a panel when it starts, before it opens a project. A run on 2026-12-23 saw a connection to the address that C-more had saved for the panel on the user's bench. The user allowed that connection for that panel only. The saved address can later be that of a panel on a real machine. So these rules hold, and `devtools/cmore_network.py` keeps them for every `cmore_session`:
  - The runner reads the saved addresses in the registry before it starts EA-PGM 9.03. If one is not in `../pycmore-wt/.bob/allowed-panels.txt`, nothing starts. Only the user decides which address goes into that file. The file is UTF-8 text. If the runner cannot read it, no program starts.
  - If a process of the session connects to another computer that is not in the file, the runner ends the session. It looks every 0.1 s and sees only TCP. A simulator (`EA-Run.exe`, `EA3_T4CL.exe`, `EA3_T6CL.exe` or `Panel.exe`) may not connect to any other computer, also not to one in the file.
  - No hidden C-more of the runner runs without this watch. If the watch fails, the runner ends the session. The runner does not notice while a call to Windows in the watch hangs. Nothing watches a C-more that the session could not end.
  - No address of a panel goes into the repository, a commit, a test, a picture or `result.json`. Tests use addresses from 192.0.2.0/24.
  - A C-more that `convert_ea9` starts without `cmore_session` has neither check.
- The runner may start the simulator of C-more 9.03. The user approved it on 2026-12-23, for an EA-PGM that the runner started, on a copy of the bench project or on a project that a test wrote. These rules hold:
  - The command is `SIMULATION`, 40325. In EA1-PGM, 40324 is Simulation, but in 9.03 that id saves the active screen. The simulator of 6.80 is not approved. The next item has the rules for that of C-more Micro.
  - In the Simulate window, press only Start. Never press "Delete Data in all Simulator virtual folders", because it can delete more than the folder `Default`. Change no setting, such as Enable Sound.
  - The simulator may write into `Documents\AutomationDirect\C-moreCM5\Simulation\Default`. The user allowed a run to delete the files in it. Keep its folders. Check the resolved path before each delete, follow no link out of it, and change nothing beside or above it.
  - Simulate only projects with internal tags. `simulate` exports the tags of the open project and checks them before it starts the simulator.
  - `simulate` in `devtools/cmore_simulator.py` does this for a test. `tests/test_simulator_live.py` runs many tests in one session, for a CM5-T4W only, on the project that `tests/simulator_project.py` writes. What the simulator shows is no proof for a panel, so say "in C-more's simulator" in a docstring.
  - `EA-Run.exe` is the simulator. It runs in the job of the session and on the hidden desktop. Send its windows only posted mouse messages. Check the effect of each press in the test.
- The runner may start the simulator of C-more Micro 4.51, but only from a temporary copy of the program folder. On 2026-12-23 the user answered "Sure" to this question: "May I make a temporary copy of the C-more Micro 4.51 program folder, and run its editor and simulator hidden from that copy, using only test projects that pycmore makes?" The installed simulator writes `EA_.csv` and window settings into the user's `VirtualStore` folder, next to the backups of their projects. From a copy, it writes into the copy. These rules hold, besides those for EA1-PGM below:
  - `copied_program` in `devtools/micro_copy.py` makes the copy in the temp folder and deletes it after the run. It leaves out the folder `Project`. If a program of the copy still runs, the copy stays, and a later run deletes it. It deletes only a folder with the name and the marker file of such a copy. Copy nothing from `VirtualStore`.
  - Never start the installed simulator. The runner sends the command `MICRO_SIMULATION`, 40324, only to an EA1-PGM that runs from a copy. Only such an EA1-PGM may start the programs in `MICRO_CHILDREN`, and only those of its copy.
  - Simulate only projects that pycmore made, with internal tags. `simulate` saves the open project and checks its tags before it starts the simulator.
  - Only `EA3_T4CL.exe` and `EA3_T6CL.exe` are approved. Test what pycmore decides, and not how C-more behaves by itself. Press only on the EA3-T4CL. On the EA3-T6CL, check only places, sizes and texts.
  - If `micro_state.guard` reports a changed file, stop. Restore nothing, and tell the user what changed.
  - `simulate(..., program=T4CL)` does this for a test. `tests/test_simulator_micro_live.py` runs the project of `tests/simulator_micro_project.py` in this simulator. Then it moves the project to a CM5-T4W and runs the same tests in the simulator of 9.03. `tests/test_simulator_micro_dials_live.py` does both for `bar` and `gauge`, and `tests/test_simulator_micro_overlaps_live.py` for objects that lie on each other.
- Take pictures only with `PrintWindow`, as `Desktop.screenshot` does. Never copy pixels from the screen or from the device context of a window. On 2026-12-23, such a copy of a hidden window held a part of the user's own screen.
- `other_ea_pgm` in `result.json` says whether another EA-PGM or EA1-PGM ran at the start or the end of a session. It can be Sam's or that of the second run. The value does not say which.

### EA1-PGM

A run of EA1-PGM never changes a file of the user. If a file was changed, added or removed, the run fails and names it. A run of EA1-PGM or EA9 may change a setting of the editor in the registry, such as the folder of the last import. Sam decided this on 2026-12-24. `micro_state.guard` reports each changed setting of EA1-PGM, and the run does not fail. These rules hold for the runner and for every script that starts EA1-PGM, in `devtools/` or in `spike/`:

- Windows redirects what EA1-PGM writes in its program folder to `VirtualStore` in the user's profile, where Sam's own EA1-PGM keeps backups of his projects. The runner turns this off for the EA1-PGM that it starts, so such a write fails.
- That does not hold for a process that EA1-PGM starts. Windows redirects its writes again. So the runner stops when the job holds a second process, unless it is a simulator of a temporary copy of the program folder. `MICRO_CHILDREN` in `devtools/cmore_desktop.py` lists the names of those programs. Add a name only after a run has shown that EA1-PGM needs that process. The runner looks at each poll and at the end of the session, so the process can write before the runner ends it.
- A project stores a folder, and EA1-PGM may write backups there. `copy_project` in `devtools/micro_folder.py` refuses a project whose folder is outside the program folder and outside `--out`. If the project is an installed sample, `copy_project` writes a folder of the program into the copy instead. Make every copy that EA1-PGM opens or imports with that function.
- `micro_state.guard` compares the files and the registry values of EA1-PGM before and after a run. It looks at the program folder, the program's folder in `VirtualStore`, and the folders of C-more Micro in Documents. `changed_outside` in `result.json` lists what changed. A changed registry value is only listed and printed. If a file changed, the run has the status `failed`. Sam's own EA1-PGM can also cause this if it runs at the same time. The runner changes nothing back. If a file changed, find out why before the next run.

## EA9 projects

`write_ea9` writes `.eap9` projects in Python, and C-more 9.03 converts them to CM5. [docs/research/ea9-architecture.md](docs/research/ea9-architecture.md) describes the design and what we measured.

- pycmore writes only the layout of EA9 6.52. A file that 6.80 saved ends with a signature. pycmore reads such a file but never makes or changes a signature.
- Decompiled code of C-more stays outside the repo. Never commit it or quote it. Facts such as a setting's ID and its allowed values may go into the repo.

## The pycmore command

The `pycmore` command is a product that Sam runs, not a development tool. On 2026-12-17 Sam approved two things that the runner never does. The command writes into the working `EA_.mdb` of a project that he has open in C-more. It also presses OK in his Tag Name Database. An agent may run every command, `push` included, and the command asks for no confirmation. There are two exceptions:

- `convert-screens`: Sam has not said yet whether an agent may run it without asking, so ask first. The live tests may run it on test files.
- Any command on a project that Sam opened in EA9 or C-more Micro: before an agent runs it, it asks Sam and names the command and the project.

The runner's rules above still hold for `devtools/`.

`status`, `list`, `get`, `pull` and `diff` also read a project that is open in EA9 6.80 or C-more Micro 4.51, and change nothing there. `push` and `undo` also work on a project that is open in C-more Micro 4.51, for tags and messages. Sam approved both on 2026-12-25. `push` and `undo` also work on a project that is open in EA9 6.80, for tags, messages and events. Sam approved this on 2026-12-26, knowing that Auto Save of EA9 can write a push into the project file without asking.

In EA9, the rules below hold, with these differences:

- A color is a number of the palette. `push` refuses a color that is not in it.
- An alarm has only the texts `Text1` to `Text9`.
- OK in the Tag Name Database makes EA9 ask to save. Auto Save of EA9 may then write the change into the `.eap9` without asking. The output says so. After a write that `push` or `undo` could not check, the output says first not to save, then to copy the `.eap9` file, and names the backup of `EA_.mdb` as the way back. No output says that closing without saving takes a write back.

In C-more Micro, the rules below hold, with these differences:

- The command for the Tag Name Database is 40397.
- `push` writes no events, and refuses a workspace that has some.
- The rows differ from those of EA1-PGM's import in four things. An empty text is not null. `push` writes the text size of a changed message and keeps its back color, and the import does the opposite. The import can leave out some TagIDs, and `push` does not.
- After the write and the comparison, `push` and `undo` open File > Project Option (40438) and press OK there. Without that OK, C-more Micro closes the project without asking to save. With it, C-more Micro asks. Sam approved this on 2026-12-25, after Sam read that Auto Save of C-more Micro may then write the change into the `.mgp` without asking. The output says so. Before that OK, they compare the settings that Project Option shows with those that it showed when it appeared. If one differs, or if another window of C-more appeared that is not a tooltip, they press nothing and exit with 4. After a write that they could not check, the output says first to copy the `.mgp` file, and names the backup of `EA_.mdb` as the way back. No output says that closing without saving takes a write back, because Auto Save may have saved it. If the write added or changed nothing, if a check failed, or after Ctrl+C before this step, they do not open the dialog. If the step fails, the exit code is 4 and the output says that C-more Micro may not ask. After a failed check, the output says first not to save.

`push` keeps these rules:

- It works on one EA-PGM 9.03, EA-PGM 6.80 or EA1-PGM 4.51 (file version) that shows its main window on the user's desktop. If several of these programs are open, it chooses the one that the workspace came from. If there is none, or more than one and neither `--hwnd` nor `--pid` picks one, it refuses and lists them. If only another program is open, it refuses too. A program with no main window there, such as the runner's, does not count. If an EA-PGM with a window there does not answer, `push` refuses, unless `--hwnd` or `--pid` picks another one.
- It refuses while C-more is busy: a window of EA-PGM other than the main window, a disabled main window, an `EA_.ldb` file, or a process that holds `EA_.mdb` open. An EA-PGM that does not answer counts as busy. It checks before it reads the project, again before the write, and again before the OK step.
- It refuses if the project changed since the pull. The write's transaction reads the tables again first, and rolls back if any row changed since `push` read them.
- It refuses if a `pull` replaced the files of the workspace since `push` read them. It checks this once, before the write. If a `pull` replaces them after that check, `push` leaves the files and `.pycmore/base.json` as the `pull` wrote them, and warns.
- It checks every record that it adds or changes before it writes. If one of them is not valid, it writes nothing.
- Before it changes a data type, it presses OK in the Tag Name Database, so that C-more counts the uses of the tags again. Then it reads the project again, and refuses if the project uses the tag. C-more does not count when the user imports a screen, so an older count can be too low.
- It copies `EA_.mdb` before the write, to the workspace or to `--backup-dir`. The backup never goes into C-more's working folder.
- It adds and updates records in one transaction, by key, with the rows that C-more's own import writes. It never deletes. Only `undo` does.
- It writes only events with a tag trigger and one Alarm action.
- It reads every changed record back and compares it with the input.
- Any failure after the write, or a write whose result it cannot tell, ends with exit 4 and names the backup. Any error before the write says that nothing was written, and leaves `.pycmore` as it was except for the backup.
- It sends one `WM_COMMAND`, the Tag Name Database (40396), and in C-more Micro also Project Option (40438). It presses only the OK button of a dialog that appeared after the command. It checks the button through MSAA first, presses it through MSAA's default action, and never sets the foreground window. Any window that it does not expect stops it.
- It never saves the project. Sam saves in C-more.

`undo` takes the last push back out of the open project. On 2026-12-18 Sam approved that it deletes records, and that an agent may run it without a confirmation, as with `push`. It keeps these rules:

- It deletes only records that the last push added, and never changes `tags.csv`, `messages.json` or `events.json`.
- It writes only if the backup of the push plus the rows in `.pycmore/last_push.json` gives every row of every table of the open project. Only `Tag.Ref`, C-more's count of the uses of a tag, may differ. A change on a screen does not count. Otherwise it refuses and changes no record.
- Before it deletes a tag or changes a data type back, it presses OK in the Tag Name Database, so that C-more counts the uses again. It refuses if the count shows a use besides those of the push.
- It keeps the other rules of `push`: a backup first, never while C-more is busy, one transaction, a comparison after the write, only the OK button of the dialogs that `push` opens, and never a save.

`pull` and `restore` never destroy a record that only the workspace files hold, also with `--force`. If a record would be lost, or a file cannot be read, they first copy the three files to `.pycmore/edits/<UTC time>`. They keep the last 20 of those copies. They never touch `.pycmore/backups`, the copies of `EA_.mdb`. `restore` does not need C-more.

`screenshot --screen` and `screenshot --all` switch between the screens of the open project. They keep these rules:

- While C-more does not answer messages, they send it nothing that changes it. They wait up to a time limit, then stop and say that C-more did not answer in time.
- A read has three results: a value, `WindowGone` if the window does not exist, and `NoAnswer` if C-more does not answer. Keep them apart. Never treat a silence as a closed window, an empty list or another screen, and never treat a closed window as a silence.
- Each step has a time limit of its own (`step_timeout` of `ScreenTimes` in `_screens.py`). A silence does not extend it, and the time that other steps took does not shorten it. Never report a limit of pycmore as something that C-more did not do. The docstring of `ScreenTimes` names how long a run can take. If you add a step or change the limit, change that docstring and the limit in `tests/test_cli_screens.py` too.
- They refuse while C-more is busy. They use the check that `push` uses, but a tooltip does not count. They also refuse while C-more's window, or a screen window inside it, is minimized. They check that C-more is not busy again before each message that they send.
- To change what C-more shows, they send EA-PGM only these messages:
  - `WM_MDIACTIVATE` to the `MDIClient`, for a screen window in it.
  - `LVM_ENSUREVISIBLE` to the Screen List.
  - A posted double-click to the Screen List.
  - `WM_CLOSE` to a screen window that appeared after pycmore double-clicked its item.
- They post the double-click only on an item that MSAA lists, only inside the client area of the Screen List, and only where the list's own hit test finds that item. They read the item's name again just before the post.
- After each step, the main window's title must name the expected screen within a time limit. If it does not, or if C-more shows a dialog, they stop, go back to the first screen and say which pictures they saved.
- C-more remembers the last 12 screens that it showed, also closed ones. To show another, it closes the window of the one that it showed longest ago. So if 12 screens are open (`MAX_WINDOWS`) and they must open one, they refuse and send nothing. Otherwise they switch to each open window before the first open, again before the memory is full, and at the end. If a window of the start is gone or shows another screen after an open, they stop and say so.
- Before each open, they compare the open windows with those of the start. If the user opened or closed one, they open nothing more, go back, leave the user's window open and exit with 3.
- A message that they sent counts as pending until they see its effect. On the way back, also after Ctrl+C, they wait for the effect up to the time limit. If the limit ends, or if the user presses Ctrl+C again, they say what C-more may still do and what stays open.
- They save a picture only if the canvas is in the window of the expected screen and has stopped changing.
- They leave C-more with the same active screen and the same screens open, in the same order. They never set the foreground window, move the mouse or change the project.

`add-screens` compares the tags of an `.eap9` or `.mgp` file with the project that is open in C-more 9.03, in the EA9 editor or in C-more Micro, before Sam imports its screens. It keeps these rules:

- It sends no message that changes C-more, writes nothing to the project and never saves. It reads `EA_.mdb`, and it takes a picture of the open screen to measure the panel.
- It writes only `tags.csv` and `messages.json`, and only records that neither the project nor these files have. `push` writes them into the project. If one record would go wrong, it lists every problem and writes nothing.
- It replaces both files or none, and only if they did not change since the command read them. `add-nicknames` does the same for `tags.csv`.
- What an import does in each program is data in `Editor` (`live/_editors.py`): `compares_counts`, `renames_sheets`, `keeps_links`.
- It refuses if the project changed since the pull.
- It says that the import can start only if a run of that program showed that such tags end up on the right tags of the project. It refuses what goes wrong and what no run covers, such as a name that the project has twice in different case.
- It compares the address by its cells (`Cells`), not by its text, because the import does so.
- It adds a tag only if `push` would write it, and asks `_check_tags` in `live/_project.py`, the check of `push`. If only such tags are in the way, it names two ways: add them in C-more and pull, or import the file without `add-screens`.
- `_find_plc` in `live/_add_screens.py` decides which PLC of the project a PLC of the file is. No other function does, and the rule is the same for every kind of PLC. The PLC of the project must have the name, the number and the driver that the file has. The name can differ if the file has only one PLC, the project has only one of the same `family` (`tags.py`), `Device` can make it, and no other PLC of the project has the name. A name in another case is refused.
- It compares each part of the address that both sides have: the IP address, the PLC port, the serial port of the panel and the station (`DeviceRow.address_parts`). It refuses if one differs. The file can have the PLC port 502, the serial port 1 and the station 1 also if nobody typed them (`NEW_ADDRESS`). If the project has another value there, or if only the file has an address, `add-screens` prints a note. But if another PLC of the project has the address of the file, it refuses and names both.
- `plan_file` in `ea9/_devices.py` puts the address that the code says into the file, also if the project of `workspace=` has another one. Otherwise `add-screens` could not compare it. The import keeps the address of the project.
- `tests/test_add_screens_plcs.py` compares the rule with a model of the import, for random projects and files. It also carries out each choice there. A choice must end with a right file or with another refusal.
- It offers only choices that the user can carry out in that case. A choice never leads back to the same conflict. The table `FIXES` in `live/_add_screens.py` has the text of each choice. Only the choice that keeps the project's tag copies values from that tag. `test_each_choice_can_be_carried_out` does what the text of each choice says, and checks which fields of the tag change. `docs/research/screen-import-tags.md` has the runs, and `spike/eap9/tag_conflicts.py` and `spike/eap9/import_values.py` make them.
- `read_source` in `ea9/_source.py` reads the file. For an `.eap9` file, it does not load the dataclasses of the object types.

`convert-screens` makes a `.cmpv` file from an `.eap9` file that pycmore wrote. Sam approved that it starts its own C-more 9.03 on a hidden desktop to convert. It keeps these rules:

- It never touches the C-more that Sam has open. It reads only the titles of its windows. If a title has the file name of the `.cmpv` file, it refuses.
- It ends only the C-more that it started, also after an error or Ctrl+C. If the command itself is killed, Windows ends that C-more.
- That C-more opens a copy of the `.eap9` file and saves only with Save Project As, into a temp folder. Any window that pycmore does not expect stops the conversion.
- Either the complete `.cmpv` file is at the target and the command exits with 0, or the target is as it was and the message says what to do. It replaces a file only with `--force`.
- `CONVERT_REFUSED` and `CONVERT_ADVICE` in `cli.py` give the exit code for each code of `ConversionError`, and the text that names an option where `convert_ea9` names a Python argument.

`check-languages` compares a Language Edit file with an `.eap9` file. `check_languages` in `ea9/translations.py` does the same for a panel. It keeps these rules:

- It reads the two files, writes nothing and uses no C-more and no database, so it works on every computer.
- `StyledObject.flaws_in` alone decides whether C-more shows a translation whole. It is also what the warnings of a panel use. The most characters that an import accepts come from `text_limit` in `language.py`, which the writers use too. A flaw that the object has without the file is no problem of the file.
- `_CHARACTERS` in `ea9/_fonts.py` says which characters each font has. `devtools/font_characters.py` compares it with the font files of C-more.
- `StyledObject.language_path` is the only place that says which field a Key3 of Language Edit names.
- `tests/test_ea9_translations_live.py` compares the messages with the picture of C-more's simulator.

`pycmore.live` reaches `EA_.mdb` through Jet 4.0 in the 32-bit Windows PowerShell, so the package needs no Python dependency for it. The `.xls` writers stay pure Python.

`tests/test_cli.py` tests the command with fakes of EA-PGM and of `EA_.mdb` (`tests/live_fakes.py`). `tests/test_jet_worker.py` tests the Jet worker on a scratch `.mdb` on Windows. `tests/test_win32_reads.py` tests the reads of `Win32System` on invisible windows of its own process, on Windows. `tests/test_cli_live.py` is marked `cmore`. It runs the command on the runner's hidden desktop against copies of `fixture.cmpv` and `base_T7W.cmpv`. Then it compares the rows of the device, tag, message and event tables of `EA_.mdb` after a push with those after C-more's own import of the same records. For `fixture.cmpv` it compares C-more's exports too. `tests/test_cli_ea9_live.py` makes the same comparison of rows in the EA9 editor 6.80, with a project that the test makes. `tests/test_cli_add_screens.py` tests `add-screens` with the fakes, and `tests/test_cli_add_screens_live.py` compares what it says with what C-more's import does. `tests/test_cli_convert.py` tests `convert-screens` with a fake of the hidden C-more, and `tests/test_ea9_cmpv_live.py` runs it with C-more.

## Round trips

- `devtools/cmore_runner.py roundtrip` runs one. Its module docstring lists the kinds, the verdicts and the exit codes. `normalize_rows` and `compare` hold the normalization rules.
- A round-trip candidate is built from dataclasses in code, with edge cases that no fixture holds. Never round-trip a fixture, or a file copied from one, as proof of a format.
- The diff compares the candidate with the rows that the import added or changed (export after minus export before). The normalization rules live in one place in the runner; a branch that changes them says so in its pull request, and the reviewer checks why.
- A round trip with any row in C-more's import log, even a warning, has not passed.

## Writing

Prose follows the `writing` skill in the bob plugin (`/bob:writing`). Read it before you write a commit message, docs, a docstring, a comment or a message.
