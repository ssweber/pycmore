# Probe: object placement through the Property List (C-more 9.03, December 2026)

C-more was observed to keep an object's Left, Top, Width, Height, Name and Data Entry Tag
after a save and a reopen, when they were set on the hidden desktop with window messages only.
`pl.py` has the commands that set them.

## Recipe

All coordinates are client coordinates of the grid. They are for a Numeric Entry/Display, as
EA-PGM laid out the grid on a 1920x1080 screen. Each row is 19 pixels high.

1. Launch EA-PGM (`pl.py launch`). Press Cancel in "Start a Project" (`pl.py press HWND`)
   **before** you open the project. Then post `WM_COMMAND` 40362 (Open Project) to the main
   frame (`pl.py command MAIN 40362`).
   - If the project is opened while "Start a Project" is still up, the Property List stays
     empty for the whole session. EA-PGM never loads `Manage_PropertyList.dll`, on the hidden
     desktop and on the visible one. Closing the project (40363) and opening it again fixes it.
2. Select the object. A posted `WM_LBUTTONDOWN`/`WM_LBUTTONUP` on the canvas works. The canvas
   window has class `Qt51519QWindowIcon`. The Property List then shows these windows:
   - `Form_PropertyList`: the WinForms form in the pane `Afx:ControlBar...` with text
     `Property List` (id 661).
   - `comboBox_ObjectList`: its text is `Name|Type` of the selected object.
   - `dataGridView_Grid` inside `uiPropertyGrid`. This is the grid that the next steps use.
     UIA `FindFirst` from the main frame did not always find it. `EnumChildWindows` on the pane
     always did.
3. Turn Edit Mode ON (`pl.py editmode GRID MAIN`):
   1. Move the main frame with `SetWindowPos` (`SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE`)
      so that the grid's point (136, 10) lies on screen point (0, 0). That point is in the ON
      half of the Edit Mode cell. `pl.py` measures it from the grid's window rectangle
      (`GetWindowRect`), not its client area. A grid border would shift the point by the border's
      width. The shifted point is still in the ON half. A runner should use `ClientToScreen`.
   2. Post `WM_LBUTTONDOWN` and `WM_LBUTTONUP` with lParam (136, 10) to the grid.
   3. Move the main frame back.

   Edit Mode stays ON while EA-PGM runs, also after you close and open a project. It is OFF
   again after a restart.
4. Set a value (`pl.py setcell GRID Y TEXT`):
   1. Post a click at (148, Y) to the grid. EA-PGM opens a top-level WinForms drop-down window
      (class `WindowsForms10.Window.20808.app...`) over the cell. For a number or a name, the
      drop-down holds one `WindowsForms10.EDIT` control.
   2. Send `WM_SETTEXT` to that edit control.
   3. Post `WM_KEYDOWN`/`WM_KEYUP` `VK_RETURN` to the edit control. EA-PGM applies the value,
      and the drop-down closes.
5. Read a value back (`pl.py readcell GRID Y`): open the editor in the same way, read the edit
   control with `WM_GETTEXT`, and post `VK_ESCAPE`. The value does not change.

| Row | Y |
| --- | --- |
| Edit Mode (ON half at x 136, OFF half at x 197) | 10 |
| Name | 29 |
| Left | 105 |
| Top | 124 |
| Width | 143 |
| Height | 162 |
| Data Entry Tag (Numeric Entry/Display) | 257 |

### Tag binding row

The Data Entry Tag editor is a drop-down that holds a `UITagControl_OnList` control. That
control holds `comboBox_TagSelect` (a WinForms combo box), its inner `Edit` (id 1001) and the
`...` button `button_CallTagDB`. `WM_SETTEXT` "Timer Acc" into the inner `Edit`, followed by a
posted `VK_RETURN` to that edit, bound the tag. The Screen Tag List showed `Timer Acc` in place
of `Speed SP`, and the binding was still there after a save and a reopen. The drop-down stayed
open after the Enter. A posted click on a Name-column cell of the grid (x 50) closed it.

The commands: `pl.py setcell GRID 257 "Timer Acc"` (it reports that the editor is still open),
then `pl.py click GRID 50 257`. `setcell` writes to the first edit control in the drop-down and
`readcell` reads the last. In the tag drop-down that is the same control only if it holds one
edit control. A runner should pick the edit by class and id (`Edit`, id 1001).

## What did not work

- A posted click on the Edit Mode cell, with the coordinates in lParam, selects the row but
  does not switch the mode. The cell reads the cursor position (.NET `Cursor.Position` or
  `Control.MousePosition`). On the visible desktop, a posted click switched the mode after
  `SetCursorPos` had moved the cursor over ON or OFF. On the hidden desktop `GetCursorPos`
  fails with error 5, and .NET then reads the cursor at (0, 0). The move in step 3 uses that.
- With Edit Mode OFF, a click on a value cell opens no editor.
- MSAA `accDoDefaultAction` on a grid cell selects the cell. It opens no editor and does not
  switch Edit Mode. MSAA and UIA report every cell's value as its .NET class name, for example
  `Manage_PropertyList.PropertyGridCell_NumText`. They cannot read the value, and they cannot
  name the row.
- A posted F2 to the grid opened no editor.
- The Object Layer List (`SysListView32`, id 40464) shows Width, Height, Top and Left but
  cannot edit them. A double-click on a row opens the object's dialog.
- The object's dialog (Numeric Entry/Display) has no fields for the object's position or size.

## Open points

- Row positions depend on the object type and on which groups are expanded. A runner needs a
  table of rows per object type, or a way to read the row labels. MSAA gives only class names.
- The Edit Mode trick depends on how .NET reads the cursor on a hidden desktop. That .NET reads
  (0, 0) is the probe author's guess. It rests on Edit Mode switching ON after the move.
- The Font row at the bottom of the pane (a `Font` button and two combo boxes) was not tried.
- `ON/OFF` was read from screenshots only. The OFF half is red when the mode is OFF.
