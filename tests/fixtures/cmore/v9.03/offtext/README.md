# Live OffText probe (issue #39)

Each folder holds the `result.json` of one run of `devtools/cmore_runner.py pipeline` with C-more 9.03 (EA-PGM file version 9.3.0.111), made on December 17, 2026. Three runs used `devtools/visible_probe.py`, which runs the same pipeline with EA-PGM on the visible desktop. Sam allowed this probe by name. Their `result.json` holds `"desktop": "visible"`. Every other run used the hidden desktop.

Each run imported one Language Edit file. `tests/offtext_candidates.py` writes every file that the runs imported or compared, except two files that C-more wrote: `../fixture_language.XLS` and `offtext_l1/imported_language.XLS`.

Two files in this folder were written by C-more during a run:

- `offtext_l1/imported_language.XLS` was copied from the `--out` folder of the `offtext_l1` run. It is the Language Edit export that the runner made after the import and before the crash. `result.json` records no export of a run that failed, so no hash in `offtext_l1/result.json` names this file. `cmore_written_offtext_l1` imported it, and its `result.json` holds its sha256.
- `offtext_l1_language_only/pipeline.cmpv` is the project that the `offtext_l1_language_only` run saved after its import. It is committed because `saved_offtext_l1` opened a copy of it, and its `result.json` holds its sha256.

```text
uv run python -m tests.offtext_candidates OUT
```

`test_offtext_evidence.py` checks that every run imported and compared these files, and that each `result.json` records what the tables below say.

## What a run does

In one EA-PGM session, the runner opens a copy of `../fixture.cmpv` and exports Language Edit, the Tag Name Database (CSV), the Event Manager (Simple layout) and the Message Database, in that order. It imports the Language Edit file with "My file contains a Header Row" on. Then it exports the four kinds again in the same order, saves the project, ends EA-PGM, opens the saved project in a new EA-PGM and exports the four kinds a third time.

`crashes` in `result.json` holds the crash that Windows' Application log recorded for the run's EA-PGM.

## The files

Each file holds one row of `Lamp_Run`, the indicator lamp on screen 1 of the fixture. In the fixture, `Lamp_Run`'s OffText is `Idle` in Language1 and `Off` in Language2 to Language9. Its OnText is `Running` and then `On`, and its LabelText is `BUTTON/IND` in all nine languages.

| Case | Row | What changes |
| --- | --- | --- |
| `offtext_all` | OffText | All nine texts: `Lamp off`, `Lampe aus`, `Sprache 3` to `Sprache 9`. This is the OffText row of the pipeline run of issue #17. |
| `offtext_l1` | OffText | Language1 becomes `Lamp off`. |
| `offtext_others` | OffText | Language2 to Language9 change, as in `offtext_all`. Language1 stays `Idle`. |
| `offtext_empty` | OffText | All nine texts become empty. |
| `offtext_same` | OffText | Nothing. The row holds the fixture's texts. |
| `labeltext_l1` | LabelText | Language1 becomes `Lamp label`. |
| `ontext_l1` | OnText | Language1 becomes `Lamp on`. |
| `cmore_export` | every row | Nothing. The file is `../fixture_language.XLS`, which C-more exported from `../fixture.cmpv`. |
| `cmore_written_offtext_l1` | every row | The same change as `offtext_l1`. The file is `offtext_l1/imported_language.XLS`, which C-more exported in the `offtext_l1` run right after the import. |

## Runs

| Run | Desktop | Result |
| --- | --- | --- |
| `offtext_all` | hidden | crashed |
| `offtext_l1` | hidden | crashed |
| `offtext_empty` | hidden | crashed |
| `cmore_written_offtext_l1` | hidden | crashed |
| `visible_offtext_l1_1` | visible | crashed |
| `visible_offtext_l1_2` | visible | crashed |
| `offtext_others` | hidden | accepted |
| `offtext_same` | hidden | accepted |
| `labeltext_l1` | hidden | accepted |
| `ontext_l1` | hidden | accepted |
| `visible_ontext_l1` | visible | accepted |
| `cmore_export` | hidden | accepted |
| `offtext_l1_language_only` | hidden | accepted. The file of `offtext_l1`, with Language Edit as the only export. |
| `saved_offtext_l1` | hidden | accepted. The project that `offtext_l1_language_only` saved, with the file of `offtext_l1` imported again and all four exports. |

In every run, the import ended with "Import Completed." and C-more showed no import log.

In every run that crashed, the Application log recorded the same crash:

| Field | Value |
| --- | --- |
| Application | `EA-PGM.exe` 9.3.0.111 |
| Faulting module | `qwindows.dll` 5.15.19.0 |
| Exception code | `c0000005` (access violation) |
| Offset | `0006a349` |

Every run that crashed did so at the same step. The runner had exported Language Edit after the import. Then it opened the Tag Name Database and exported it. EA-PGM crashed after the runner pressed Export in the export dialog, or after it pressed OK in the "Export Completed." box or in the Tag Name Database window. The window records of the runs do not say which window EA-PGM was painting at the time. `result.json` records no export of a run that failed.

C-more applies the change. In `offtext_l1_language_only`, the Language Edit export after the import compared equal to the expected file: its `Lamp_Run` OffText row holds `Lamp off` in Language1. `offtext_l1/imported_language.XLS`, from the `offtext_l1` run, holds the same row.

## What the runs show

- A change to Language1 of `Lamp_Run`'s OffText was followed by the crash in every run: a new text, an empty text, from pycmore's file or from C-more's own export, on the hidden desktop and on the visible one.
- A row that changed only Language2 to Language9 of the OffText did not lead to a crash. Nor did a row that held the OffText unchanged, a changed Language1 of the OnText or of the LabelText, or C-more's own export imported back unchanged.
- The crash happened on the visible desktop too. So it does not come from the runner's hidden desktop.
- A file that C-more wrote led to the same crash as pycmore's file. So the crash does not come from how pycmore writes the file.
- With Language Edit as the only export, `offtext_l1_language_only` saved the project, ended EA-PGM, opened the project again and exported Language Edit without a crash. In a second run, `saved_offtext_l1`, a new EA-PGM opened that saved project, which holds `Lamp off`, and exported all four kinds without a crash.

These runs tested one object, `Lamp_Run`. In `../fixture.cmpv`, all four objects of screen 1 sit at the same place and overlap. No run tested an object that is alone on its screen, another kind of object or another screen.

## Comparing pycmore's file with C-more's

`offtext_all.xls`, which `tests/offtext_candidates.py` writes, was compared with `../fixture_language.XLS`, read with xlrd:

- Both are BIFF8 workbooks with code page 1200 (UTF-16).
- Both have one sheet, `Lang`, and a workbook-level defined name `Lang` over the used range: A1:M3 in pycmore's file, A1:M19 in C-more's.
- The header row and the marker row are the same, cell for cell. Every cell in both files is a text cell.
- Both files write no cell for an empty text.
- The `Lamp_Run` OffText row has the same key cells. The texts differ only where the file changes them. Key4 is `0000000001` in pycmore's file and `0000000015` in C-more's. go/no-go Q4 showed that C-more ignores Key4.
- C-more's file holds many workbook records that pycmore's does not, such as window, font and print settings. Jet writes them. pycmore writes the records that `_xls.write_xls` documents.

Because `cmore_written_offtext_l1` crashed with C-more's own file, none of these differences explains the crash.

## By hand, from a new project

On December 18, 2026, Sam reproduced the crash by hand in C-more 9.03, without the runner and without a file that pycmore wrote. Sam reports that these steps crashed C-more every time:

1. Create a CM5-T7W project with the CLICK Ethernet protocol.
2. Add a Discrete tag `Lamp` at address `Y002` on DEV001.
3. Add one Button/Indicator object, set to indicator, with that tag. Set Language 1 of its OFF text to `Idle` and of its ON text to `Running`.
4. Save the project with Save Project As. Close C-more.
5. Start C-more again and open the project.
6. Export Language Edit. In Excel, change Language1 of the object's `OffText` row to `Lamp off`, and save the file as `.xls`.
7. Import the file with File, Import, Language Edit.
8. Export Language Edit again. Then open the Tag Name Database and export it.

Sam did not say at which step C-more crashed, and this folder holds no file from these runs.

The new project had one object, one user tag, and no events or messages. So the crash does not need the overlapping objects or the other contents of `../fixture.cmpv`. The crash does not come from the way the runner drives EA-PGM either.

Earlier that day, Sam tried an import in two new projects, one with a button and one with an indicator. Neither crashed. It is not known whether Sam saved and reopened them first, as steps 4 and 5 do. No one has tested whether the crash needs those two steps.

Windows' Application log recorded crashes of 20 EA-PGM processes between 08:38 and 09:25 that morning, and of one more at 09:30. This count leaves out a run of the runner at 08:32. Sam was also testing copies of `../fixture.cmpv` that morning. The log does not show which project was open in each crash, or which crashes came from the steps above. The crash at 09:30 had the module, exception code and offset of the table in "Runs", and so did most of the others. Two had the exception code `c0000374` in `ntdll.dll`, which means heap corruption.

This is a guess that no one has tested: the import damages EA-PGM's memory, and EA-PGM crashes when it next uses the damaged part.

Sam reports posting the steps to AutomationDirect's community forum on December 18, 2026, and gave this link: <https://community.automationdirect.com/s/question/0D5RQ0000185cIx0AI/cmore-ver-901-crashes>. When an agent fetched the page that day, it showed only another user's post about random crashes of C-more 9.01.
