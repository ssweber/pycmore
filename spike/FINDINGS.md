# Spike findings (C-more 9.03, Dec 2026)

Throwaway code that proved C-more can be driven on a hidden desktop. The real runner replaces it (issues #2-#5); keep this folder as reference until then.

## Files

- `cm.py`: one-shot commands against EA-PGM on the hidden desktop `pycmore` (`launch`, `dump`, `press`, `settext`, `command`, `kill`, ...). State in `spike/out/state.json`.
- `uia_test.py`: the whole flow in one process (launch, open, convert, Event Manager > Import) and a read of the Overwrite checkbox and radios through Win32, UIA and MSAA.
- `strings.py`: dumps a PE's string table (`uv run --with pefile python -I spike/strings.py EXE`).
- `gen_events.py`: rewrote an Event Manager export with xlwt. C-more refused the result.
- `captures/EvtMgr_simple_cmore903.XLS`: Event Manager export (Simple), written by C-more 9.03 from `sample_alarms_events.eap9` converted to CM5-T10W.
- `captures/EvtMgr_gen_xlwt_refused.xls`: the xlwt file that C-more refused.
- `placement/`: the probe that set an object's position, size, name and tag through the Property List on the hidden desktop. `NOTES.md` is the recipe. `pl.py` has the commands. Issue #30 builds it into the runner.

## Hidden desktop

- `CreateDesktop` + `CreateProcess` with `lpDesktop = "WinSta0\\pycmore"`. The launcher must hold its desktop handle until EA-PGM shows a window, or the desktop is destroyed first.
- The client thread calls `SetThreadDesktop` before it creates any window or COM apartment.
- `PrintWindow(PW_RENDERFULLCONTENT)` screenshots work, including the WebView2 "What's New" dialog.
- `taskkill /T` is needed: EA-PGM starts WebView2 child processes.

## EA-PGM

- MFC main frame with a ribbon (no Win32 menu). Commands by `WM_COMMAND` id, from EA-PGM's string table: Open Project 40362, Close Project 40363, Save Project 40364, Save As 40365, Tag Name Database 40396, Message Database 40397, Event Manager 40398, Language 40407.
- Language Edit Import 40369 and Export 40376 are on the File menu only. UIA and MSAA cannot see the File menu, but the `WM_COMMAND` ids work. Import opens the standard Open dialog, then a WinForms dialog with a "My file contains a Header Row" check box.
- Screens: New Screen 40173 opens a `#32770` dialog (number `Edit` 1311, name 1312, description 1314, OK 1). Duplicate Screen 40340 opens no dialog. In the Rename Screen `#32770` dialog, 1317 and 1319 hold the old number and name, 1320 and 1322 the new ones, and Rename is id 1. `WM_MDIACTIVATE` to the MDI client switches screens.
- Select an object with `CB_SETCURSEL` in the Property List's combo box, then post Copy 57634 and Paste 57637 to the main frame. A pasted object is always named `BtnInd1`.
- Startup shows "What's New" (WebView2) and "Start a Project" (`#32770`). Cancel the start dialog before Open Project. Open Project also works with the dialog still up, but then the Property List stays empty for the whole session (see `placement/NOTES.md`).
- The version prompt for older projects is titled `C-more HMI (Ver9.03)`, the same as the main window, so match on the class (`#32770`) too.
- Opening an EA9 `.eap9` goes through: version prompt > Project Conversion > Panel Resolution Difference > Conversion Results.
- Database dialogs (Event Manager, its Import/Export) are WinForms. File pickers are the standard Open dialog (filename `Edit` id 1148, `&Open` id 1).
- Completion and errors: `#32770` box "C-more HMI" with a Static text ("Export Completed.", "Import Completed."). Import errors go to a WinForms "Event Manager Log View" whose list is a `SysListView32`.

## Reading state

- `BM_GETCHECK` always reads 0 for WinForms checkboxes and radios.
- MSAA (`AccessibleObjectFromWindow`, `accState`) and UIA (Toggle / SelectionItem patterns) both read them correctly on the hidden desktop.
- `BM_CLICK` changed a radio that C-more had disabled ("All", when importing a Simple file). MSAA's state bit `0x1` (unavailable) shows it. The runner must check enabled and visible before every press.

## Event Manager .xls (Simple)

- BIFF8, one sheet `EventMgr`, a defined name `EventMgr` over the used range, author "A satisfied Microsoft Office9 User" (Jet's Excel ISAM writer).
- Row 1 header (31 columns): EventNo, EventName, TagName, TagDataType, AlarmState, LimitMin, LimitMax, Week, StartTime, EndTime, AllDayEvent, EveryHour, EveryMin, Valid, Text1-Text9, Log, Confirmation, AlarmSave, AlarmDisplay, AlarmTextColor, AlarmBackColor, AlarmTextBlink, AlarmBackBlink.
- Row 2 `_DO NOT MODIFY THIS ROW_`, with 256 `*` in each text column (likely sets the OLE DB column type).
- Every cell is a string, including numbers and booleans (`True`/`False`).
- Colors are signed ARGB ints (`-16777216` = black). `ExportEventManager.ini` in the install folder says palette 0-127; the export disagrees, so trust exports.
- Three blank rows, then `End Of Record (DO NOT MODIFY THIS ROW)`.
- Importing C-more's own export back: "Import Completed." Importing the xlwt rewrite: `GUI-185`, `EVT#110:OleDbException:0x80004005`. The missing defined name is not the cause. C-more imported a file from `pycmore._xls.write_xls` with the same rows and no defined name, and the Event Manager list showed the new rows. C-more also refused xlwt's `Workbook` stream inside `_xls`'s compound file, both as xlwt wrote it and with its BLANK and MULBLANK records removed. The cause is unknown.
