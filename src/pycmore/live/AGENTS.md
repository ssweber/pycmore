# The pycmore command: the rules of each command

The root `AGENTS.md` says what an agent may run, under "The pycmore command". This file has the rules that the code keeps.

## EA9 and C-more Micro

In EA9, the rules below hold, with these differences:

- A color is a number of the palette. `push` refuses a color that is not in it.
- An alarm has only the texts `Text1` to `Text9`.
- OK in the Tag Name Database makes EA9 ask to save. Auto Save of EA9 may then write the change into the `.eap9` without asking. The output says so. After a write that `push` or `undo` could not check, the output says first not to save, then to copy the `.eap9` file, and names the backup of `EA_.mdb` as the way back. No output says that closing without saving takes a write back.

In C-more Micro, the rules below hold, with these differences:

- The command for the Tag Name Database is 40397.
- `push` writes no events, and refuses a workspace that has some.
- The rows differ from those of EA1-PGM's import in four things. An empty text is not null. `push` writes the text size of a changed message and keeps its back color, and the import does the opposite. The import can leave out some TagIDs, and `push` does not.
- After the write and the comparison, `push` and `undo` open File > Project Option (40438) and press OK there. Without that OK, C-more Micro closes the project without asking to save. With it, C-more Micro asks. Sam approved this on 2026-12-25, after Sam read that Auto Save of C-more Micro may then write the change into the `.mgp` without asking. The output says so. Before that OK, they compare the settings that Project Option shows with those that it showed when it appeared. If one differs, or if another window of C-more appeared that is not a tooltip, they press nothing and exit with 4. After a write that they could not check, the output says first to copy the `.mgp` file, and names the backup of `EA_.mdb` as the way back. No output says that closing without saving takes a write back, because Auto Save may have saved it. If the write added or changed nothing, if a check failed, or after Ctrl+C before this step, they do not open the dialog. If the step fails, the exit code is 4 and the output says that C-more Micro may not ask. After a failed check, the output says first not to save.

## `push`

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

## `undo`

It keeps these rules:

- It deletes only records that the last push added, and never changes `tags.csv`, `messages.json` or `events.json`.
- It writes only if the backup of the push plus the rows in `.pycmore/last_push.json` gives every row of every table of the open project. Only `Tag.Ref`, C-more's count of the uses of a tag, may differ. A change on a screen does not count. Otherwise it refuses and changes no record.
- Before it deletes a tag or changes a data type back, it presses OK in the Tag Name Database, so that C-more counts the uses again. It refuses if the count shows a use besides those of the push.
- It keeps the other rules of `push`: a backup first, never while C-more is busy, one transaction, a comparison after the write, only the OK button of the dialogs that `push` opens, and never a save.

## `pull` and `restore`

`pull` and `restore` never destroy a record that only the workspace files hold, also with `--force`. If a record would be lost, or a file cannot be read, they first copy the three files to `.pycmore/edits/<UTC time>`. They keep the last 20 of those copies. They never touch `.pycmore/backups`, the copies of `EA_.mdb`. `restore` does not need C-more.

## `screenshot`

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

## `add-screens`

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

## `convert-screens`

- Either the complete `.cmpv` file is at the target and the command exits with 0, or the target is as it was and the message says what to do. It replaces a file only with `--force`.
- `CONVERT_REFUSED` and `CONVERT_ADVICE` in `cli.py` give the exit code for each code of `ConversionError`, and the text that names an option where `convert_ea9` names a Python argument.

## `check-languages`

`check-languages` compares a Language Edit file with an `.eap9` file. `check_languages` in `ea9/translations.py` does the same for a panel. It keeps these rules:

- It reads the two files, writes nothing and uses no C-more and no database, so it works on every computer.
- `StyledObject.flaws_in` alone decides whether C-more shows a translation whole. It is also what the warnings of a panel use. The most characters that an import accepts come from `text_limit` in `language.py`, which the writers use too. A flaw that the object has without the file is no problem of the file.
- `_CHARACTERS` in `ea9/_fonts.py` says which characters each font has. `devtools/font_characters.py` compares it with the font files of C-more.
- `StyledObject.language_path` is the only place that says which field a Key3 of Language Edit names.
- `tests/test_ea9_translations_live.py` compares the messages with the picture of C-more's simulator.

## The database and the tests

`pycmore.live` reaches `EA_.mdb` through Jet 4.0 in the 32-bit Windows PowerShell, so the package needs no Python dependency for it. The `.xls` writers stay pure Python.

`tests/test_cli.py` tests the command with fakes of EA-PGM and of `EA_.mdb` (`tests/live_fakes.py`). `tests/test_jet_worker.py` tests the Jet worker on a scratch `.mdb` on Windows. `tests/test_win32_reads.py` tests the reads of `Win32System` on invisible windows of its own process, on Windows. `tests/test_cli_live.py` is marked `cmore`. It runs the command on the runner's hidden desktop against copies of `fixture.cmpv` and `base_T7W.cmpv`. Then it compares the rows of the device, tag, message and event tables of `EA_.mdb` after a push with those after C-more's own import of the same records. For `fixture.cmpv` it compares C-more's exports too. `tests/test_cli_ea9_live.py` makes the same comparison of rows in the EA9 editor 6.80, with a project that the test makes. `tests/test_cli_add_screens.py` tests `add-screens` with the fakes, and `tests/test_cli_add_screens_live.py` compares what it says with what C-more's import does. `tests/test_cli_convert.py` tests `convert-screens` with a fake of the hidden C-more, and `tests/test_ea9_cmpv_live.py` runs it with C-more.
