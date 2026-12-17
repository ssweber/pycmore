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

The runs tested one object, `Lamp_Run`. In `../fixture.cmpv`, all four objects of screen 1 sit at the same place and overlap. No run tested an object that is alone on its screen, another kind of object or another screen.

## Comparing pycmore's file with C-more's

`offtext_all.xls`, which `tests/offtext_candidates.py` writes, was compared with `../fixture_language.XLS`, read with xlrd:

- Both are BIFF8 workbooks with code page 1200 (UTF-16).
- Both have one sheet, `Lang`, and a workbook-level defined name `Lang` over the used range: A1:M3 in pycmore's file, A1:M19 in C-more's.
- The header row and the marker row are the same, cell for cell. Every cell in both files is a text cell.
- Both files write no cell for an empty text.
- The `Lamp_Run` OffText row has the same key cells. The texts differ only where the file changes them. Key4 is `0000000001` in pycmore's file and `0000000015` in C-more's. go/no-go Q4 showed that C-more ignores Key4.
- C-more's file holds many workbook records that pycmore's does not, such as window, font and print settings. Jet writes them. pycmore writes the records that `_xls.write_xls` documents.

Because `cmore_written_offtext_l1` crashed with C-more's own file, none of these differences explains the crash.

## Report for AutomationDirect

This section is written for AutomationDirect's support. Sam sends it. Before he does, he should repeat the steps by hand, because every run above drove EA-PGM through window messages.

C-more Programming Software 9.03 (EA-PGM.exe 9.3.0.111) crashes after File, Import, Language Edit changes Language 1 of the OFF text of the indicator `Lamp_Run`, when you next export the Tag Name Database.

Files:

- `fixture.cmpv`: a CM5-T7W project made in C-more 9.03, with one screen and four objects.
- `offtext_l1/imported_language.XLS`: a Language Edit file that C-more 9.03 exported. It differs from the project's own Language Edit export only in the `Lamp_Run` OffText row, whose Language 1 is `Lamp off` instead of `Idle`.

Steps:

1. Copy `fixture.cmpv` to a new folder and open the copy in C-more 9.03.
2. File, Export, Language Edit. Press Export, then OK in the "Export Completed." box.
3. Open the Tag Name Database and press Export. Choose File Type CSV, all devices, With Internal Tags and With Unused Tags. Press Export, then OK in the "Export Completed." box, then OK in the Tag Name Database.
4. Open the Event Manager and press Export. Choose Simple (Alarm Only). Press Export, then OK in the box, then OK in the Event Manager.
5. Open the Message Database and press Export. Press Export, then OK in the box, then OK in the Message Database.
6. File, Import, Language Edit. Select `imported_language.XLS`. Leave "My file contains a Header Row" checked. Press Import.
7. Press OK in the "Import Completed." box.
8. File, Export, Language Edit, as in step 2.
9. Export the Tag Name Database, as in step 3.

Result in 6 runs out of 6, one with this file and five with a file that pycmore wrote holding only that row, with a changed Language 1: EA-PGM.exe ended during step 9, and the runner saw no error box from EA-PGM. The Application log recorded an access violation (`c0000005`) in `qwindows.dll` 5.15.19.0 at offset `0006a349`.

Every run made steps 2 to 5 and step 8. No run tested the steps without them.

In the automated runs, a file that changed only Language 2 to Language 9 of the same row led to no crash. In one run, the runner exported Language Edit after the import, saved the project and ended EA-PGM. In a second run, a new EA-PGM opened that saved project and exported every database, the Tag Name Database included, without a crash.
