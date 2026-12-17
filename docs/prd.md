# pycmore: phase 1 PRD

## Goal

Read and write the files that C-more Programming Software (CM5, v9.03) imports and exports, so that a C-more project can be set up from text. A runner that drives C-more on a hidden desktop proves each format: a generated file imports without errors, and exporting it back gives the same rows.

The wider idea (a slot-template project that pyrung fills through these imports and through PLC registers) is in [research/c-more-from-text.md](research/c-more-from-text.md). Phase 1 builds the formats and the runner, and first answers the questions that decide whether the wider idea works at all.

## Users

- pyrung, which will generate C-more files from a Click program. pycmore stands alone and does not depend on pyrung.
- Anyone setting up C-more projects in bulk from Python.

## In scope

| Format | C-more dialog | File |
|---|---|---|
| Tag Name Database | Database > Tag Name Database > Import/Export | CSV (C-more's own layout, and the CLICK preset) |
| Event Manager, Simple (Alarm) and All | Event Manager > Import/Export | `.xls` |
| Message Database | Message Database > Import/Export | `.xls` |
| Language Edit | Language > Import/Export | `.xls` |

Sam decided in issue #11 that phase 1 includes the Event Manager's All layout, with every trigger and action type.

Each format gets frozen dataclasses for its records (nested where C-more nests), and `read_*`, `write_*` and, where useful, `format_*` functions, as in pyclickplc.

The runner (`devtools/`) is a development tool, Windows only, not part of the package.

## Out of scope for phase 1

- The slot template, slot assigner, PLC config block and contract tests from the research doc.
- Decoding `.cmpv` / `.eap9` project files.
- Recipes, address book, libraries.
- C-more versions other than 9.03, and panels other than CM5-T4W and CM5-T7W.

## Order of work

1. **Go/no-go, by hand (Sam).** In C-more itself: does a tag import with Overwrite keep object bindings? Do slot names (`NUM_01`) get through the CLICK preset? Does a Language Edit row carry a screen/object id, or only its position? Sam also builds the base projects (T4W, T7W, CLICK Ethernet) and one fixture project, and exports every format from it.
2. **Readers and writers** against those exports. Pure code, in parallel.
3. **The runner** (desktop layer, lifecycle, `roundtrip`), on one C-more slot.
4. **Live round trips** for each format on both base projects, then the **pipeline**: tags, events, messages, language, Save, reopen, export all.

## Constraints

- **Ground truth is what C-more 9.03 writes.** Fixtures are C-more's own exports, kept as written. Never edit one to fit the code.
- **CSV output matches C-more byte for byte. `.xls` output matches by rows**, not bytes: C-more writes `.xls` through the Jet Excel driver, and copying that driver's file layout has no value. What matters is that C-more accepts the file and the rows are equal.
- **The `.xls` writer is pure Python.** C-more uses the 32-bit Jet 4.0 driver, which only 32-bit Python can load. A Jet-based writer may live in `devtools/` as a reference ("what C-more would write"), never in the package.
- **The runner never touches Sam's real projects.** It works on copies, on a hidden desktop (`CreateDesktop`), refuses any EA-PGM but 9.03, and kills its own EA-PGM when done.
- **The runner never presses a control that is disabled or hidden**, and reads every press back. Window messages can change disabled WinForms controls that no user could reach (seen in the spike).
- **Results are checked by exporting and diffing**, not by reading the screen.

## Done, per format

1. Fixtures: a C-more export of a project built in the GUI with a distinct value in every field, plus a short format note (columns, encodings, framing rows, what C-more never exports).
2. A field-mapping test: `read_*` puts each distinct fixture value in the right dataclass field. (A round trip cannot catch a reader and writer that swap the same two columns.)
3. `write_*` reproduces the fixture (bytes for CSV, rows for `.xls`), and a write followed by a read gives back what was written.
4. A live round trip on both base projects: a candidate **built from dataclasses** (never copied from a fixture), with edge cases no fixture holds (unicode, maximum lengths, commas and quotes, empty optionals, limits such as 255 messages), imports with no errors or warnings, and the rows that the import added or changed (export after minus export before) equal the candidate's rows.

## What a round trip cannot prove

- That the reader maps columns to the right fields (the field-mapping test does).
- Fields that C-more never exports (`UseExpr`, `ExprString`, `AlarmSaveTo` are commented out in `ExportEventManagerSimple.ini`).
- That object bindings survive a tag overwrite (go/no-go, by hand).
- That imports persist through Save and reopen (the pipeline issue).
- Runtime behaviour on a panel.

## Known facts

From the spike (`spike/FINDINGS.md`) and a read of C-more's DLLs:

- EA-PGM is MFC with WinForms database dialogs. It runs on a hidden desktop; Win32 messages drive it, MSAA reads checkbox and radio state, `PrintWindow` takes screenshots.
- `Manage_ImportExport.dll` exports with Jet (`SELECT * INTO [Excel 8.0; Database=…].[EventMgr]`) and imports with `SELECT * FROM [EventMgr]` over `Excel 8.0;HDR=No`. Without a `$`, Jet looks the table up as a defined name. C-more's export has one (`EventMgr` = `EventMgr!$A$1:$AE$10`). The name does not decide acceptance. C-more 9.03 imported a file from `_xls.write_xls` without the name and read its rows. An xlwt file with the same rows was refused (`GUI-185`, `OleDbException 0x80004005`), for a reason no one has found. CSV import goes through Jet's text driver, which guesses column types.
- Event Manager exports store every cell as a string, colors as signed ARGB ints, and frame the data with a `_DO NOT MODIFY THIS ROW_` row (256 `*` per text column, which likely makes Jet type the column as Memo) and an `End Of Record` row. Writers keep both.
- Event import needs its tags to exist, so a round trip of events (and of messages that embed tags) imports tags first.

## Tracking

The work is GitHub issues on `ssweber/pycmore`, milestone **Phase 1**. Labels: `sam` (needs Sam in C-more), `needs-cmore` (drives EA-PGM; one slot), `pure-code` (runs anywhere, in parallel), `runner`, `format`.
