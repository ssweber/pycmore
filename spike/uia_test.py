"""Spike: can UIA and MSAA read WinForms checkbox/radio state on the hidden desktop?

Do not run this script while C-more is open. Its EA-PGM uses your own %TEMP%, so it could
delete the working folder of the project that you have open.

    uv run --with comtypes python spike/uia_test.py

Launches EA-PGM on the hidden desktop, opens a copy of the alarms sample, opens
Event Manager > Import with the earlier export, then reads the Overwrite checkbox and
the Simple/All/Select radios via Win32 (BM_GETCHECK), UIA and MSAA, before and after
pressing Overwrite. Kills EA-PGM at the end.
"""

from __future__ import annotations

import ctypes
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import cm  # noqa: E402

HERE = Path(__file__).parent
PROJECT = HERE / "work" / "sample_alarms_events.eap9"
IMPORT = HERE / "out" / "exports" / "EvtMgr_simple.XLS"


def wait_window(desk, pid, title_part: str, timeout: float = 60, cls: str = "") -> int:
    end = time.time() + timeout
    while time.time() < end:
        for h in cm.top_windows(desk, pid):
            if (cm.u32.IsWindowVisible(h) and title_part in (cm.text(h) or "")
                    and cls in cm.cls(h)):
                return h
        time.sleep(0.3)
    raise TimeoutError(f"no window titled ~{title_part!r}")


def child(hwnd: int, text: str, cls_part: str = "") -> int:
    for c in cm.children(hwnd):
        if c["visible"] and c["text"] == text and cls_part.lower() in c["class"].lower():
            return c["hwnd"]
    raise LookupError(f"no child {text!r} in {cm.text(hwnd)!r}")


def press(h: int) -> None:
    cm.u32.PostMessageW(h, cm.BM_CLICK, 0, 0)


def settext(h: int, s: str) -> None:
    buf = ctypes.create_unicode_buffer(s)
    cm.send(h, cm.WM_SETTEXT, 0, ctypes.addressof(buf))


def main() -> None:
    # Desktop first: SetThreadDesktop fails once this thread owns windows (COM may make one).
    h_desk = cm.u32.CreateDesktopW(cm.DESKTOP, None, None, 0, cm.GENERIC_ALL, None)
    if not cm.u32.SetThreadDesktop(h_desk):
        sys.exit(f"SetThreadDesktop failed {ctypes.get_last_error()}")
    pid = cm.create_process(str(cm.EXE), str(cm.EXE.parent), f"WinSta0\\{cm.DESKTOP}")
    cm.save_state({"pid": pid, "desktop": cm.DESKTOP})
    print("pid", pid)
    try:
        run(h_desk, pid)
    finally:
        import subprocess
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
        cm.save_state({})
        print("EA-PGM killed")


def run(desk, pid) -> None:
    import comtypes.client

    uia_mod = comtypes.client.GetModule("UIAutomationCore.dll")
    uia = comtypes.client.CreateObject(uia_mod.CUIAutomation, interface=uia_mod.IUIAutomation)
    acc_mod = comtypes.client.GetModule("oleacc.dll")
    oleacc = ctypes.oledll.oleacc

    def via_uia(h: int) -> str:
        try:
            el = uia.ElementFromHandle(h)
            out = [f"name={el.CurrentName!r}", f"type={el.CurrentControlType}"]
            try:
                p = el.GetCurrentPattern(10015).QueryInterface(uia_mod.IUIAutomationTogglePattern)
                out.append(f"toggle={p.CurrentToggleState}")
            except Exception as e:  # noqa: BLE001
                out.append(f"toggle=n/a({type(e).__name__})")
            try:
                p = el.GetCurrentPattern(10010).QueryInterface(uia_mod.IUIAutomationSelectionItemPattern)
                out.append(f"selected={p.CurrentIsSelected}")
            except Exception as e:  # noqa: BLE001
                out.append(f"selected=n/a({type(e).__name__})")
            return " ".join(out)
        except Exception as e:  # noqa: BLE001
            return f"UIA FAILED {e!r}"

    def via_msaa(h: int) -> str:
        try:
            ptr = ctypes.POINTER(acc_mod.IAccessible)()
            oleacc.AccessibleObjectFromWindow(h, -4, ctypes.byref(acc_mod.IAccessible._iid_), ctypes.byref(ptr))
            state = ptr.accState(0)
            role = ptr.accRole(0)
            return f"name={ptr.accName(0)!r} role={role} state={state:#x} checked={bool(state & 0x10)}"
        except Exception as e:  # noqa: BLE001
            return f"MSAA FAILED {e!r}"

    def report(dialog: int, label: str) -> None:
        print(f"--- {label}")
        for name in ["Overwrite Existing Event Manager", "Simple(Alarm)", "All", "Select"]:
            h = child(dialog, name, "button")
            print(f"  {name!r:38} win32={cm.send(h, cm.BM_GETCHECK)}")
            print(f"  {'':38} uia:  {via_uia(h)}")
            print(f"  {'':38} msaa: {via_msaa(h)}")

    main_w = wait_window(desk, pid, "C-more HMI (Ver9.03)")
    try:
        whats_new = wait_window(desk, pid, "What", 15)
        press(child(whats_new, "Close"))
    except TimeoutError:
        pass
    start = wait_window(desk, pid, "Start a Project")
    cm.u32.PostMessageW(main_w, cm.WM_COMMAND, 40362, 0)  # Open Project
    dlg = wait_window(desk, pid, "Open")
    edit = next(c["hwnd"] for c in cm.children(dlg) if c["class"] == "Edit" and c["id"] == 1148)
    settext(edit, str(PROJECT))
    press(child(dlg, "&Open"))
    for title, button in [("C-more HMI", "OK"), ("Project Conversion", "OK"),
                          ("Panel Resolution Difference", "OK"), ("Conversion Results", "OK")]:
        h = wait_window(desk, pid, title, cls="#32770")
        press(child(h, button))
        time.sleep(1)
    press(child(start, "Cancel"))
    time.sleep(1)
    cm.u32.PostMessageW(main_w, cm.WM_COMMAND, 40398, 0)  # Event Manager
    em = wait_window(desk, pid, "Event Manager")
    press(child(em, "Import", "button"))
    dlg = wait_window(desk, pid, "Open")
    edit = next(c["hwnd"] for c in cm.children(dlg) if c["class"] == "Edit" and c["id"] == 1148)
    settext(edit, str(IMPORT))
    press(child(dlg, "&Open"))
    imp = wait_window(desk, pid, "Import Event Manager Database")
    time.sleep(1)

    report(imp, "as opened")
    press(child(imp, "Overwrite Existing Event Manager", "button"))
    press(child(imp, "All", "button"))
    time.sleep(1)
    report(imp, "after pressing Overwrite and All")
    shot = HERE / "out" / "dumps" / "uia_after.png"
    cm.shoot(imp, shot)
    print("screenshot", shot)

    # Bonus: can UIA read the Event Manager's event list rows?
    print("--- Event Manager list via UIA")
    root = uia.ElementFromHandle(em)
    cond = uia.CreatePropertyCondition(30003, 50007)  # ControlType == ListItem
    items = root.FindAll(4, cond)  # TreeScope_Descendants
    print("  list items:", items.Length)
    for i in range(min(items.Length, 8)):
        print("   ", items.GetElement(i).CurrentName)


if __name__ == "__main__":
    main()
