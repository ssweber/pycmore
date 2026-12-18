"""Spike: drive C-more 9.03 (EA-PGM.exe) on a hidden Win32 desktop.

Do not run this script while C-more is open. Its EA-PGM uses your own %TEMP%, so it could
delete the working folder of the project that you have open.

    python spike/cm.py launch [--visible]
    python spike/cm.py dump [LABEL]          # windows of EA-PGM on the desktop, + PNGs
    python spike/cm.py menu HWND             # menu bar items and command ids
    python spike/cm.py press HWND            # BM_CLICK
    python spike/cm.py settext HWND TEXT
    python spike/cm.py command HWND ID       # post WM_COMMAND
    python spike/cm.py key HWND VK           # post WM_KEYDOWN/UP
    python spike/cm.py close HWND            # post WM_CLOSE
    python spike/cm.py select HWND INDEX     # CB_SETCURSEL / LB_SETCURSEL + notify parent
    python spike/cm.py kill

Each call is its own process. The desktop lives as long as EA-PGM runs on it.
State (pid, desktop name) is in spike/out/state.json.
"""

from __future__ import annotations

import ctypes
import json
import struct
import subprocess
import sys
import time
import zlib
from ctypes import wintypes as W
from pathlib import Path

EXE = Path(r"C:\Program Files (x86)\AutomationDirect\C-more HMI Ver9.03\EA-PGM.exe")
DESKTOP = "pycmore"
OUT = Path(__file__).parent / "out"
STATE = OUT / "state.json"

u32 = ctypes.WinDLL("user32", use_last_error=True)
k32 = ctypes.WinDLL("kernel32", use_last_error=True)
gdi = ctypes.WinDLL("gdi32", use_last_error=True)

GENERIC_ALL = 0x10000000
WM_GETTEXT, WM_GETTEXTLENGTH, WM_SETTEXT = 0x000D, 0x000E, 0x000C
WM_COMMAND, WM_CLOSE, WM_KEYDOWN, WM_KEYUP = 0x0111, 0x0010, 0x0100, 0x0101
BM_CLICK, BM_GETCHECK = 0x00F5, 0x00F0
CB_GETCOUNT, CB_GETCURSEL, CB_GETLBTEXT, CB_GETLBTEXTLEN, CB_SETCURSEL = 0x146, 0x147, 0x148, 0x149, 0x14E
LB_GETCOUNT, LB_GETCURSEL, LB_GETTEXT, LB_GETTEXTLEN, LB_SETCURSEL = 0x18B, 0x188, 0x189, 0x18A, 0x186
SMTO_ABORTIFHUNG = 0x2
GWL_STYLE, GWL_ID = -16, -12
WS_VISIBLE, WS_DISABLED = 0x10000000, 0x08000000

WNDENUMPROC = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
u32.EnumDesktopWindows.argtypes = [W.HANDLE, WNDENUMPROC, W.LPARAM]
u32.EnumChildWindows.argtypes = [W.HWND, WNDENUMPROC, W.LPARAM]
u32.SendMessageTimeoutW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM, W.UINT, W.UINT, ctypes.POINTER(ctypes.c_size_t)]
u32.SendMessageTimeoutW.restype = W.LPARAM
u32.PostMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
u32.GetWindowLongW.argtypes = [W.HWND, ctypes.c_int]
u32.GetWindowThreadProcessId.argtypes = [W.HWND, ctypes.POINTER(W.DWORD)]
u32.GetClassNameW.argtypes = [W.HWND, W.LPWSTR, ctypes.c_int]
u32.GetParent.argtypes = [W.HWND]
u32.GetParent.restype = W.HWND
u32.GetWindow.argtypes = [W.HWND, W.UINT]
u32.GetWindow.restype = W.HWND
u32.GetMenu.argtypes = [W.HWND]
u32.GetMenu.restype = W.HMENU
u32.GetSubMenu.argtypes = [W.HMENU, ctypes.c_int]
u32.GetSubMenu.restype = W.HMENU
u32.GetMenuItemCount.argtypes = [W.HMENU]
u32.GetMenuItemID.argtypes = [W.HMENU, ctypes.c_int]
u32.GetMenuItemID.restype = W.UINT
u32.GetMenuStringW.argtypes = [W.HMENU, W.UINT, W.LPWSTR, ctypes.c_int, W.UINT]
u32.GetWindowRect.argtypes = [W.HWND, ctypes.POINTER(W.RECT)]
u32.PrintWindow.argtypes = [W.HWND, W.HDC, W.UINT]
u32.GetDC.argtypes = [W.HWND]
u32.GetDC.restype = W.HDC
u32.ReleaseDC.argtypes = [W.HWND, W.HDC]
u32.OpenDesktopW.restype = W.HANDLE
u32.CreateDesktopW.restype = W.HANDLE
u32.SetThreadDesktop.argtypes = [W.HANDLE]
gdi.CreateCompatibleDC.argtypes = [W.HDC]
gdi.CreateCompatibleDC.restype = W.HDC
gdi.CreateCompatibleBitmap.argtypes = [W.HDC, ctypes.c_int, ctypes.c_int]
gdi.CreateCompatibleBitmap.restype = W.HBITMAP
gdi.SelectObject.argtypes = [W.HDC, W.HGDIOBJ]
gdi.SelectObject.restype = W.HGDIOBJ
gdi.GetDIBits.argtypes = [W.HDC, W.HBITMAP, W.UINT, W.UINT, ctypes.c_void_p, ctypes.c_void_p, W.UINT]
gdi.DeleteObject.argtypes = [W.HGDIOBJ]
gdi.DeleteDC.argtypes = [W.HDC]


def load_state() -> dict:
    return json.loads(STATE.read_text()) if STATE.exists() else {}


def save_state(state: dict) -> None:
    OUT.mkdir(exist_ok=True)
    STATE.write_text(json.dumps(state, indent=2))


def attach() -> int:
    """Open the hidden desktop and move this thread onto it. Returns the desktop handle."""
    name = load_state().get("desktop", DESKTOP)
    if name == "Default":
        return 0
    h = u32.OpenDesktopW(name, 0, False, GENERIC_ALL)
    if not h:
        sys.exit(f"cannot open desktop {name!r} (is EA-PGM running?) err={ctypes.get_last_error()}")
    if not u32.SetThreadDesktop(h):
        sys.exit(f"SetThreadDesktop failed err={ctypes.get_last_error()}")
    return h


def send(hwnd: int, msg: int, wp: int = 0, lp=0, timeout_ms: int = 3000) -> int | None:
    result = ctypes.c_size_t()
    ok = u32.SendMessageTimeoutW(hwnd, msg, wp, lp, SMTO_ABORTIFHUNG, timeout_ms, ctypes.byref(result))
    return result.value if ok else None


def text(hwnd: int) -> str | None:
    n = send(hwnd, WM_GETTEXTLENGTH)
    if n is None:
        return None
    buf = ctypes.create_unicode_buffer(n + 1)
    if send(hwnd, WM_GETTEXT, n + 1, ctypes.addressof(buf)) is None:
        return None
    return buf.value


def cls(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    u32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def pid_of(hwnd: int) -> int:
    pid = W.DWORD()
    u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def rect(hwnd: int) -> list[int]:
    r = W.RECT()
    u32.GetWindowRect(hwnd, ctypes.byref(r))
    return [r.left, r.top, r.right - r.left, r.bottom - r.top]


def items(hwnd: int, kind: str) -> dict | None:
    count, cur, length, get = (
        (CB_GETCOUNT, CB_GETCURSEL, CB_GETLBTEXTLEN, CB_GETLBTEXT) if kind == "combo"
        else (LB_GETCOUNT, LB_GETCURSEL, LB_GETTEXTLEN, LB_GETTEXT)
    )
    n = send(hwnd, count)
    if n is None or n > 500:
        return None
    out = []
    for i in range(n):
        ln = send(hwnd, length, i)
        if ln is None or ln > 4096:
            out.append(None)
            continue
        buf = ctypes.create_unicode_buffer(ln + 1)
        send(hwnd, get, i, ctypes.addressof(buf))
        out.append(buf.value)
    sel = send(hwnd, cur)
    return {"items": out, "selected": ctypes.c_int(sel).value if sel is not None else None}


def describe(hwnd: int) -> dict:
    style = u32.GetWindowLongW(hwnd, GWL_STYLE) & 0xFFFFFFFF
    c = cls(hwnd)
    d = {
        "hwnd": hwnd,
        "class": c,
        "id": u32.GetWindowLongW(hwnd, GWL_ID),
        "text": text(hwnd),
        "visible": bool(style & WS_VISIBLE),
        "enabled": not style & WS_DISABLED,
        "rect": rect(hwnd),
    }
    lc = c.lower()
    if "button" in lc:
        d["checked"] = send(hwnd, BM_GETCHECK)
    if "combobox" in lc and "ex" not in lc:
        d["list"] = items(hwnd, "combo")
    elif "listbox" in lc:
        d["list"] = items(hwnd, "list")
    return d


def children(hwnd: int) -> list[dict]:
    found: list[dict] = []

    @WNDENUMPROC
    def cb(h, _):
        d = describe(h)
        d["parent"] = u32.GetParent(h)
        found.append(d)
        return True

    u32.EnumChildWindows(hwnd, cb, 0)
    return found


def top_windows(desk: int, pid: int | None) -> list[int]:
    hwnds: list[int] = []

    @WNDENUMPROC
    def cb(h, _):
        if pid is None or pid_of(h) == pid:
            hwnds.append(h)
        return True

    u32.EnumDesktopWindows(desk or None, cb, 0)
    return hwnds


def png(width: int, height: int, bgra: bytes) -> bytes:
    rows = b"".join(
        b"\x00" + bytes(
            b for i in range(0, width * 4, 4) for b in (row[i + 2], row[i + 1], row[i])
        )
        for row in (bgra[y * width * 4:(y + 1) * width * 4] for y in range(height))
    )

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 6)) + chunk(b"IEND", b""))


def shoot(hwnd: int, path: Path) -> bool:
    x, y, w, h = rect(hwnd)
    if w <= 0 or h <= 0 or w * h > 4000 * 3000:
        return False
    screen = u32.GetDC(None)
    mem = gdi.CreateCompatibleDC(screen)
    bmp = gdi.CreateCompatibleBitmap(screen, w, h)
    old = gdi.SelectObject(mem, bmp)
    ok = u32.PrintWindow(hwnd, mem, 2)  # PW_RENDERFULLCONTENT
    header = struct.pack("<IiiHHIIiiII", 40, w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    hdr = ctypes.create_string_buffer(header, 44)
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi.GetDIBits(mem, bmp, 0, h, buf, hdr, 0)
    gdi.SelectObject(mem, old)
    gdi.DeleteObject(bmp)
    gdi.DeleteDC(mem)
    u32.ReleaseDC(None, screen)
    if ok:
        path.write_bytes(png(w, h, buf.raw))
    return bool(ok)


# ---------------------------------------------------------------- commands


def cmd_launch(args: list[str]) -> None:
    state = load_state()
    if state.get("pid") and pid_alive(state["pid"]):
        sys.exit(f"already running: pid {state['pid']}")
    visible = "--visible" in args
    name = "Default" if visible else DESKTOP
    if not visible:
        h = u32.CreateDesktopW(name, None, None, 0, GENERIC_ALL, None)
        if not h:
            sys.exit(f"CreateDesktop failed err={ctypes.get_last_error()}")
    # subprocess has no lpDesktop field; use CreateProcessW directly.
    pid = create_process(str(EXE), str(EXE.parent), f"WinSta0\\{name}")
    save_state({"pid": pid, "desktop": name, "started": time.time()})
    # The desktop dies with its last handle. Hold ours until EA-PGM shows a window on it,
    # because then its GUI thread holds the desktop open.
    if not visible:
        for _ in range(120):
            if any(u32.IsWindowVisible(w) for w in top_windows(h, pid)):
                break
            time.sleep(0.5)
        else:
            sys.exit(f"pid {pid}: no window after 60 s")
    print(f"launched pid {pid} on desktop {name}")


class STARTUPINFOW(ctypes.Structure):
    _fields_ = [("cb", W.DWORD), ("lpReserved", W.LPWSTR), ("lpDesktop", W.LPWSTR), ("lpTitle", W.LPWSTR),
                ("dwX", W.DWORD), ("dwY", W.DWORD), ("dwXSize", W.DWORD), ("dwYSize", W.DWORD),
                ("dwXCountChars", W.DWORD), ("dwYCountChars", W.DWORD), ("dwFillAttribute", W.DWORD),
                ("dwFlags", W.DWORD), ("wShowWindow", W.WORD), ("cbReserved2", W.WORD),
                ("lpReserved2", ctypes.c_void_p), ("hStdInput", W.HANDLE), ("hStdOutput", W.HANDLE),
                ("hStdError", W.HANDLE)]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [("hProcess", W.HANDLE), ("hThread", W.HANDLE), ("dwProcessId", W.DWORD), ("dwThreadId", W.DWORD)]


def create_process(exe: str, cwd: str, desktop: str) -> int:
    si = STARTUPINFOW()
    si.cb = ctypes.sizeof(si)
    si.lpDesktop = desktop
    pi = PROCESS_INFORMATION()
    cmdline = ctypes.create_unicode_buffer(f'"{exe}"')
    k32.CreateProcessW.argtypes = [W.LPCWSTR, W.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, W.BOOL, W.DWORD,
                                   ctypes.c_void_p, W.LPCWSTR, ctypes.POINTER(STARTUPINFOW),
                                   ctypes.POINTER(PROCESS_INFORMATION)]
    if not k32.CreateProcessW(exe, cmdline, None, None, False, 0, None, cwd, ctypes.byref(si), ctypes.byref(pi)):
        sys.exit(f"CreateProcess failed err={ctypes.get_last_error()}")
    k32.CloseHandle(pi.hThread)
    k32.CloseHandle(pi.hProcess)
    return pi.dwProcessId


def pid_alive(pid: int) -> bool:
    h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    code = W.DWORD()
    k32.GetExitCodeProcess(h, ctypes.byref(code))
    k32.CloseHandle(h)
    return code.value == 259  # STILL_ACTIVE


def cmd_dump(args: list[str]) -> None:
    state = load_state()
    desk = attach()
    label = args[0] if args else "dump"
    folder = OUT / "dumps"
    folder.mkdir(parents=True, exist_ok=True)
    n = len(list(folder.glob("*.json"))) + 1
    stem = f"{n:03d}_{label}"
    pid = state.get("pid")
    print(f"pid {pid} alive={pid_alive(pid) if pid else None}")
    windows = []
    for h in top_windows(desk, pid):
        d = describe(h)
        if not d["visible"]:
            continue
        d["owner"] = u32.GetWindow(h, 4)  # GW_OWNER
        d["children"] = children(h)
        shot = folder / f"{stem}_{h}.png"
        d["png"] = shot.name if shoot(h, shot) else None
        windows.append(d)
        print(f"== {h} [{d['class']}] {d['text']!r} rect={d['rect']} owner={d['owner']} png={d['png']}")
        for c in d["children"]:
            if not c["visible"]:
                continue
            extra = ""
            if "checked" in c:
                extra += f" checked={c['checked']}"
            if c.get("list"):
                extra += f" list={c['list']}"
            if not c["enabled"]:
                extra += " DISABLED"
            t = (c["text"] or "")[:60]
            print(f"   {c['hwnd']:>9} id={c['id']:<6} {c['class'][:40]:<40} {t!r}{extra}")
    (folder / f"{stem}.json").write_text(json.dumps(windows, indent=1))
    print(f"-> {folder / stem}.json")


def walk_menu(menu: int, depth: int = 0) -> None:
    for i in range(u32.GetMenuItemCount(menu)):
        buf = ctypes.create_unicode_buffer(256)
        u32.GetMenuStringW(menu, i, buf, 256, 0x400)  # MF_BYPOSITION
        sub = u32.GetSubMenu(menu, i)
        mid = u32.GetMenuItemID(menu, i)
        print("  " * depth + (f"[{buf.value}]" if sub else f"{mid:>6} {buf.value}"))
        if sub:
            walk_menu(sub, depth + 1)


def cmd_menu(args: list[str]) -> None:
    attach()
    m = u32.GetMenu(int(args[0]))
    if not m:
        sys.exit("no Win32 menu on that window")
    walk_menu(m)


def cmd_press(args):
    attach()
    u32.PostMessageW(int(args[0]), BM_CLICK, 0, 0)


def cmd_settext(args):
    attach()
    buf = ctypes.create_unicode_buffer(args[1])
    print(send(int(args[0]), WM_SETTEXT, 0, ctypes.addressof(buf)))


def cmd_command(args):
    attach()
    print(u32.PostMessageW(int(args[0]), WM_COMMAND, int(args[1], 0), 0))


def cmd_key(args):
    attach()
    h, vk = int(args[0]), int(args[1], 0)
    u32.PostMessageW(h, WM_KEYDOWN, vk, 0)
    u32.PostMessageW(h, WM_KEYUP, vk, 0xC0000000)


def cmd_close(args):
    attach()
    u32.PostMessageW(int(args[0]), WM_CLOSE, 0, 0)


def cmd_select(args):
    attach()
    h, i = int(args[0]), int(args[1])
    c = cls(h).lower()
    msg, notify = (CB_SETCURSEL, 1) if "combo" in c else (LB_SETCURSEL, 1)  # CBN_SELCHANGE / LBN_SELCHANGE = 1
    send(h, msg, i)
    parent = u32.GetParent(h)
    cid = u32.GetWindowLongW(h, GWL_ID) & 0xFFFF
    u32.PostMessageW(parent, WM_COMMAND, (notify << 16) | cid, h)


def cmd_kill(args):
    state = load_state()
    pid = state.get("pid")
    if pid and pid_alive(pid):
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], check=False)
    save_state({})


COMMANDS = {k[4:]: v for k, v in globals().items() if k.startswith("cmd_")}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        sys.exit(__doc__)
    COMMANDS[sys.argv[1]](sys.argv[2:])
