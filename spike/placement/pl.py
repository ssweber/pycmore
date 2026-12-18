"""Probe: set an object's placement through C-more's Property List.

Do not run this script while C-more is open. Its EA-PGM uses your own %TEMP%, so it could
delete the working folder of the project that you have open.

    uv run --with comtypes python spike/placement/pl.py COMMAND ARGS

Builds on spike/cm.py (launch, dump, settext, command, key, select, kill). State and dumps
go to tmp/placement/, which git ignores. Each call is its own process.

Extra commands:
    find AUTOMATION_ID              hwnd of the first UIA element with that AutomationId
    msaa HWND [DEPTH]               MSAA tree of a window: path, role, name, value, state
    uia HWND [DEPTH]                UIA tree of a window
    acc HWND PATH ACTION [VALUE]    MSAA on the node at PATH (like 3.1): do, select, focus,
                                    setvalue
    click HWND X Y [dbl]            posted WM_LBUTTONDOWN/UP at client X, Y
    real X Y [dbl]                  SendInput click at screen X, Y. Visible desktop only,
                                    and only when EA-PGM owns the foreground window.
    realkeys TEXT                   SendInput typing (\\n = Enter). Same check.
    focus HWND                      SendMessage WM_SETFOCUS
    shot HWND NAME                  PrintWindow to tmp/placement/NAME.png
"""

from __future__ import annotations

import ctypes
import sys
import time
from ctypes import wintypes as W
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "spike"))
import cm  # noqa: E402

cm.OUT = ROOT / "tmp" / "placement"
cm.STATE = cm.OUT / "state.json"
# cm.save_state makes only the last folder, and a fresh checkout has no tmp/. Without this,
# launch starts EA-PGM, then fails before it records the pid, and kill cannot find it.
cm.OUT.mkdir(parents=True, exist_ok=True)

WM_LBUTTONDOWN, WM_LBUTTONUP, WM_LBUTTONDBLCLK, WM_MOUSEMOVE = 0x201, 0x202, 0x203, 0x200
WM_SETFOCUS = 0x0007
ROLE = {
    9: "window", 10: "client", 11: "popupmenu", 12: "menuitem", 15: "document", 18: "dialog",
    20: "grouping", 22: "toolbar", 24: "table", 25: "columnheader", 26: "rowheader",
    28: "row", 29: "cell", 30: "link", 33: "list", 34: "listitem", 35: "outline",
    36: "outlineitem", 41: "statictext", 42: "text", 43: "pushbutton", 44: "checkbutton",
    45: "radiobutton", 46: "combobox", 51: "scrollbar", 3: "scrollbar?",
}


def com():
    import comtypes.client

    acc_mod = comtypes.client.GetModule("oleacc.dll")
    return comtypes, acc_mod


def acc_root(hwnd: int):
    comtypes, acc_mod = com()
    ptr = ctypes.POINTER(acc_mod.IAccessible)()
    ctypes.oledll.oleacc.AccessibleObjectFromWindow(
        hwnd, -4, ctypes.byref(acc_mod.IAccessible._iid_), ctypes.byref(ptr)
    )
    return ptr


def acc_children(acc) -> list[tuple[object, int]]:
    from comtypes.automation import VARIANT

    _, acc_mod = com()
    n = acc.accChildCount
    if not n:
        return []
    arr = (VARIANT * n)()
    got = ctypes.c_long()
    f = ctypes.oledll.oleacc.AccessibleChildren
    f.argtypes = [ctypes.POINTER(acc_mod.IAccessible), ctypes.c_long, ctypes.c_long,
                  ctypes.POINTER(VARIANT), ctypes.POINTER(ctypes.c_long)]
    f(acc, 0, n, arr, ctypes.byref(got))
    out = []
    for v in arr[: got.value]:
        if v.vt == 9:
            out.append((v.value.QueryInterface(acc_mod.IAccessible), 0))
        else:
            out.append((acc, v.value))
    return out


def node_info(acc, cid: int) -> str:
    def get(fn):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001
            return f"<{type(e).__name__}>"

    role = get(lambda: acc.accRole(cid))
    state = get(lambda: acc.accState(cid))
    loc = get(lambda: acc.accLocation(cid))
    st = f"{state:#x}" if isinstance(state, int) else state
    return (
        f"{ROLE.get(role, role)} name={get(lambda: acc.accName(cid))!r} "
        f"value={get(lambda: acc.accValue(cid))!r} state={st} "
        f"def={get(lambda: acc.accDefaultAction(cid))!r} loc={loc}"
    )


def walk(acc, cid: int, path: str, depth: int, maxdepth: int) -> None:
    print(f"{'  ' * depth}[{path}] {node_info(acc, cid)}")
    if cid or depth >= maxdepth:
        return
    try:
        kids = acc_children(acc)
    except Exception as e:  # noqa: BLE001
        print(f"{'  ' * depth}  children failed {e!r}")
        return
    for i, (a, c) in enumerate(kids):
        walk(a, c, f"{path}.{i}" if path else str(i), depth + 1, maxdepth)


def resolve(hwnd: int, path: str):
    acc, cid = acc_root(hwnd), 0
    for part in [p for p in path.split(".") if p]:
        acc, cid = acc_children(acc)[int(part)]
    return acc, cid


def cmd_msaa(args):
    cm.attach()
    walk(acc_root(int(args[0])), 0, "", 0, int(args[1]) if len(args) > 1 else 3)


def cmd_acc(args):
    cm.attach()
    acc, cid = resolve(int(args[0]), args[1])
    print("before:", node_info(acc, cid))
    action = args[2]
    if action == "do":
        acc.accDoDefaultAction(cid)
    elif action == "select":
        acc.accSelect(int(args[3], 0) if len(args) > 3 else 3, cid)  # TAKEFOCUS|TAKESELECTION
    elif action == "focus":
        acc.accSelect(1, cid)
    elif action == "setvalue":
        acc._IAccessible__com__set_accValue(cid, args[3])
    time.sleep(0.5)
    print("after: ", node_info(acc, cid))


def uia():
    import comtypes.client

    mod = comtypes.client.GetModule("UIAutomationCore.dll")
    return mod, comtypes.client.CreateObject(mod.CUIAutomation, interface=mod.IUIAutomation)


def cmd_find(args):
    desk = cm.attach()
    mod, u = uia()
    st = cm.load_state()
    for h in cm.top_windows(desk, st.get("pid")):
        if not cm.u32.IsWindowVisible(h):
            continue
        el = u.ElementFromHandle(h).FindFirst(4, u.CreatePropertyCondition(30011, args[0]))
        if el:
            print(el.CurrentNativeWindowHandle, el.CurrentClassName, el.CurrentBoundingRectangle)
            return
    print("not found")


def cmd_uia(args):
    cm.attach()
    mod, u = uia()
    walker = u.RawViewWalker
    maxdepth = int(args[1]) if len(args) > 1 else 3
    pats = {10000: "Invoke", 10002: "Value", 10010: "SelItem", 10015: "Toggle",
            10013: "LegacyIA", 10006: "GridItem", 10012: "TableItem"}

    def show(el, depth):
        try:
            avail = [n for pid, n in pats.items()
                     if el.GetCurrentPropertyValue(30000 + {10000: 31, 10002: 43, 10010: 36,
                                                            10015: 41, 10013: 90, 10006: 29,
                                                            10012: 39}[pid])]
            val = ""
            if "Value" in avail:
                p = el.GetCurrentPattern(10002).QueryInterface(mod.IUIAutomationValuePattern)
                val = f" val={p.CurrentValue!r} ro={p.CurrentIsReadOnly}"
            r = el.CurrentBoundingRectangle
            print(f"{'  ' * depth}{el.CurrentControlType} {el.CurrentName!r} "
                  f"id={el.CurrentAutomationId!r} cls={el.CurrentClassName!r} "
                  f"hwnd={el.CurrentNativeWindowHandle} "
                  f"rect=({r.left},{r.top},{r.right},{r.bottom}) {avail}{val}")
        except Exception as e:  # noqa: BLE001
            print(f"{'  ' * depth}<{e!r}>")
        if depth >= maxdepth:
            return
        c = walker.GetFirstChildElement(el)
        while c:
            show(c, depth + 1)
            c = walker.GetNextSiblingElement(c)

    show(u.ElementFromHandle(int(args[0])), 0)


def lparam(x: int, y: int) -> int:
    return (y & 0xFFFF) << 16 | (x & 0xFFFF)


def cmd_click(args):
    cm.attach()
    h, x, y = int(args[0]), int(args[1]), int(args[2])
    lp = lparam(x, y)
    post = cm.u32.PostMessageW
    post(h, WM_MOUSEMOVE, 0, lp)
    post(h, WM_LBUTTONDOWN, 1, lp)
    post(h, WM_LBUTTONUP, 0, lp)
    if len(args) > 3:
        post(h, WM_LBUTTONDBLCLK, 1, lp)
        post(h, WM_LBUTTONUP, 0, lp)


def cmd_focus(args):
    cm.attach()
    print(cm.send(int(args[0]), WM_SETFOCUS))


def cmd_shot(args):
    cm.attach()
    cm.OUT.mkdir(parents=True, exist_ok=True)
    p = cm.OUT / f"{args[1]}.png"
    print(cm.shoot(int(args[0]), p), p)


# ------------------------------------------------ real input (visible desktop only)


def foreground_is_cmore() -> bool:
    st = cm.load_state()
    if st.get("desktop") != "Default":
        sys.exit("real input is for the visible desktop only")
    fg = cm.u32.GetForegroundWindow()
    return bool(fg) and cm.pid_of(fg) == st.get("pid")


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", W.LONG), ("dy", W.LONG), ("mouseData", W.DWORD), ("dwFlags", W.DWORD),
                ("time", W.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", W.WORD), ("wScan", W.WORD), ("dwFlags", W.DWORD), ("time", W.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class _U(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("pad", ctypes.c_byte * 32)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", W.DWORD), ("u", _U)]


def send_inputs(items: list[INPUT]) -> None:
    arr = (INPUT * len(items))(*items)
    cm.u32.SendInput(len(items), arr, ctypes.sizeof(INPUT))


def mouse(flags: int) -> INPUT:
    i = INPUT(type=0)
    i.u.mi = MOUSEINPUT(0, 0, 0, flags, 0, 0)
    return i


def cmd_real(args):
    if not foreground_is_cmore():
        sys.exit(f"foreground {cm.u32.GetForegroundWindow()} is not EA-PGM. No input sent.")
    x, y = int(args[0]), int(args[1])
    cm.u32.SetCursorPos(x, y)
    time.sleep(0.05)
    clicks = 2 if len(args) > 2 else 1
    for _ in range(clicks):
        send_inputs([mouse(0x2), mouse(0x4)])
        time.sleep(0.05)
    print("clicked", x, y, clicks)


def cmd_realkeys(args):
    if not foreground_is_cmore():
        sys.exit(f"foreground {cm.u32.GetForegroundWindow()} is not EA-PGM. No input sent.")
    out = []
    for ch in args[0].replace("\\n", "\n"):
        if ch == "\n":
            for f in (0, 2):
                i = INPUT(type=1)
                i.u.ki = KEYBDINPUT(0x0D, 0, f, 0, 0)
                out.append(i)
            continue
        for f in (4, 6):  # KEYEVENTF_UNICODE, | KEYUP
            i = INPUT(type=1)
            i.u.ki = KEYBDINPUT(0, ord(ch), f, 0, 0)
            out.append(i)
    send_inputs(out)
    print("typed", len(out) // 2)


def cmd_ls(args):
    """List visible top windows, or the children of HWND, by WM_GETTEXT only."""
    desk = cm.attach()
    st = cm.load_state()
    pat = args[1] if len(args) > 1 else ""
    if not args or args[0] == "-":
        for h in cm.top_windows(desk, st.get("pid")):
            if cm.u32.IsWindowVisible(h):
                print(h, cm.cls(h), repr(cm.text(h)), cm.rect(h))
        return
    found = []

    @cm.WNDENUMPROC
    def cb(h, _):
        found.append(h)
        return True

    cm.u32.EnumChildWindows(int(args[0]), cb, 0)
    for h in found:
        if not cm.u32.IsWindowVisible(h) and pat != "*":
            continue
        line = (f"{h:>10} id={cm.u32.GetWindowLongW(h, cm.GWL_ID):<6} {cm.cls(h)[:48]:<48} "
                f"{(cm.text(h) or '')[:50]!r} {cm.rect(h)}")
        if pat == "*" or pat.lower() in line.lower():
            print(line)


def child_windows(hwnd: int) -> list[int]:
    found: list[int] = []

    @cm.WNDENUMPROC
    def cb(h, _):
        found.append(h)
        return True

    cm.u32.EnumChildWindows(hwnd, cb, 0)
    return found


def popups(desk: int, pid: int) -> list[int]:
    """Return the visible WinForms drop-down windows that the Property List opens as editors."""
    return [h for h in cm.top_windows(desk, pid)
            if cm.u32.IsWindowVisible(h) and cm.cls(h).startswith("WindowsForms10.Window.20808.")]


def cmd_editmode(args):
    """Turn Edit Mode ON: move MAIN so that the ON cell of GRID lies on screen (0, 0), post a
    click there, and move MAIN back.

    On a hidden desktop GetCursorPos fails, so .NET reads the cursor at (0, 0). The Edit Mode
    cell decides ON or OFF from the cursor, not from the click's coordinates.
    """
    cm.attach()
    grid, main = int(args[0]), int(args[1])
    on_x, on_y = (int(args[2]), int(args[3])) if len(args) > 3 else (136, 10)
    swp = cm.u32.SetWindowPos
    swp.argtypes = [W.HWND, W.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                    W.UINT]
    mx, my, _, _ = cm.rect(main)
    gx, gy, _, _ = cm.rect(grid)
    flags = 0x1 | 0x4 | 0x10  # SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE
    swp(main, None, mx - (gx + on_x), my - (gy + on_y), 0, 0, flags)
    time.sleep(0.5)
    print("grid at", cm.rect(grid))
    lp = lparam(on_x, on_y)
    cm.u32.PostMessageW(grid, WM_LBUTTONDOWN, 1, lp)
    cm.u32.PostMessageW(grid, WM_LBUTTONUP, 0, lp)
    time.sleep(1.0)
    swp(main, None, mx, my, 0, 0, flags)
    print("main back at", cm.rect(main))


def cmd_setcell(args):
    """Post a click on the value cell at client Y of GRID, put TEXT in the editor, post Enter."""
    desk = cm.attach()
    pid = cm.load_state()["pid"]
    grid, y, value = int(args[0]), int(args[1]), args[2]
    x = int(args[3]) if len(args) > 3 else 148
    lp = lparam(x, y)
    cm.u32.PostMessageW(grid, WM_LBUTTONDOWN, 1, lp)
    cm.u32.PostMessageW(grid, WM_LBUTTONUP, 0, lp)
    for _ in range(20):
        time.sleep(0.2)
        pops = popups(desk, pid)
        if pops:
            break
    else:
        sys.exit("no editor opened")
    kids = child_windows(pops[0])
    edits = [h for h in kids if "EDIT" in cm.cls(h).upper()]
    print("editor", pops[0], [(h, cm.cls(h), cm.text(h)) for h in kids])
    edit = edits[0]
    buf = ctypes.create_unicode_buffer(value)
    cm.send(edit, cm.WM_SETTEXT, 0, ctypes.addressof(buf))
    cm.u32.PostMessageW(edit, cm.WM_KEYDOWN, 0x0D, 0)
    cm.u32.PostMessageW(edit, cm.WM_KEYUP, 0x0D, 0xC0000000)
    for _ in range(20):
        time.sleep(0.2)
        if not popups(desk, pid):
            print("editor closed")
            return
    print("editor still open")


def cmd_readcell(args):
    """Open the editor of the value cell at client Y of GRID, print its text, post Escape."""
    desk = cm.attach()
    pid = cm.load_state()["pid"]
    grid, y = int(args[0]), int(args[1])
    lp = lparam(148, y)
    cm.u32.PostMessageW(grid, WM_LBUTTONDOWN, 1, lp)
    cm.u32.PostMessageW(grid, WM_LBUTTONUP, 0, lp)
    for _ in range(20):
        time.sleep(0.2)
        pops = popups(desk, pid)
        if pops:
            break
    else:
        sys.exit("no editor opened")
    kids = child_windows(pops[0])
    print("read", [(cm.cls(h).split(".")[1] if "." in cm.cls(h) else cm.cls(h), cm.text(h))
                   for h in kids])
    target = [h for h in kids if "EDIT" in cm.cls(h).upper()][-1]
    cm.u32.PostMessageW(target, cm.WM_KEYDOWN, 0x1B, 0)
    cm.u32.PostMessageW(target, cm.WM_KEYUP, 0x1B, 0xC0000000)
    for _ in range(20):
        time.sleep(0.2)
        if not popups(desk, pid):
            print("editor closed")
            return
    print("editor still open")


def cmd_fg(args):
    cm.attach()
    fg = cm.u32.GetForegroundWindow()
    print(fg, cm.pid_of(fg), cm.text(fg), cm.load_state().get("pid"))


COMMANDS = dict(cm.COMMANDS)
COMMANDS.update({k[4:]: v for k, v in globals().items() if k.startswith("cmd_")})

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        sys.exit(__doc__)
    COMMANDS[sys.argv[1]](sys.argv[2:])
