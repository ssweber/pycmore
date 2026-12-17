# pycmore: phase 1 PRD

## Goal

Read and write the files that C-more Programming Software (CM5, v9.03) imports and exports, exactly as C-more writes them, so that a C-more project can be set up from text. A runner that drives C-more on a hidden desktop proves each format: a generated file must import without errors, and exporting it back must give the same rows.

The wider idea (a slot-template project that pyrung fills through these imports and through PLC registers) is in [research/c-more-from-text.md](research/c-more-from-text.md). Phase 1 builds the formats and the runner it depends on.

## Users

- pyrung, which will generate C-more files from a Click program. pycmore stands alone and does not depend on pyrung.
- Anyone setting up C-more projects in bulk from Python.

## In scope

| Format | C-more dialog | File |
|---|---|---|
| Tag Name Database | Database > Tag Name Database > Import/Export | CSV (CLICK preset and C-more's own layout) |
| Event Manager, Simple (Alarm) | Event Manager > Import/Export | `.xls` |
| Event Manager, All | Event Manager > Import/Export | `.xls` |
| Message Database | Message Database > Import/Export | `.xls` |
| Language Edit | Language > Import/Export | `.xls` |

Each format gets frozen dataclasses for its records (nested where C-more nests, for example an event's trigger and actions), `read_*`, `write_*` and, where useful, `format_*` functions, as in pyclickplc.

The runner (`devtools/`) is a development tool, not part of the package.

## Out of scope for phase 1

- The slot template, slot assigner, PLC config block and contract tests from the research doc.
- Decoding `.cmpv` / `.eap9` project files.
- Recipes, address book, libraries.
- C-more versions other than 9.03, and panels other than CM5-T4W and CM5-T7W.

## Constraints

- **Ground truth is what C-more 9.03 writes.** Fixtures are C-more's own exports, kept byte for byte. Never edit one to fit the code.
- **The runner never touches Sam's real projects.** It works on copies, on a hidden desktop (`CreateDesktop`), and kills its own EA-PGM when done.
- **The runner never presses a control that is disabled or hidden**, and reads every press back. Window messages can change disabled WinForms controls that no user could reach (seen in the spike).
- **Results are checked by exporting and diffing**, not by reading the screen.
- **Base projects:** CM5-T4W and CM5-T7W, CLICK Ethernet, created by the runner so they can be rebuilt.

## Done, per format

1. A C-more export of the format is committed as a fixture, with a short format note.
2. `read_*` parses the fixture; `write_*` reproduces it (byte for byte where C-more's own writer is deterministic, otherwise row for row, and the note says which).
3. The runner's `roundtrip` imports a generated file into a base project with no errors, and the export that follows matches the generated rows.

## Known facts (from the spike, see `spike/FINDINGS.md`)

- EA-PGM is MFC with WinForms database dialogs. It runs on a hidden desktop; Win32 messages drive it, MSAA/UIA read checkbox and radio state, `PrintWindow` takes screenshots.
- C-more reads and writes `.xls` through the Jet/ACE OLE DB driver. Its exports carry a defined name (`EventMgr` = `EventMgr!$A$1:$AE$10`); an xlwt file without one was refused (`GUI-185`, `OleDbException 0x80004005`).
- Event Manager exports store every cell as a string, colors as signed ARGB ints, and frame the data with a `_DO NOT MODIFY THIS ROW_` row and an `End Of Record` row.

## Tracking

The work is GitHub issues on `ssweber/pycmore`, milestone **Phase 1**. Labels: `needs-cmore` (drives EA-PGM, one machine) and `pure-code` (runs anywhere, parallel).
