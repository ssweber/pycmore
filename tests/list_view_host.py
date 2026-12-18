"""Show a list view on a desktop of its own, for tests/test_list_view.py. Windows only.

    python list_view_host.py DESKTOP VIEW ROWS

The process prints the handle of the list view. Then it prints the index of each item that the
list view reports in NM_DBLCLK, with -1 for none. It ends when the test ends it.
"""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes as w
from typing import Any

WM_NOTIFY = 0x004E
NM_DBLCLK = -3
LVM_FIRST = 0x1000
#: The list styles LVS_ICON, LVS_REPORT, LVS_SMALLICON and LVS_LIST.
STYLES = {"icon": 0, "report": 1, "small icon": 2, "list": 3}
WS_CHILD_VISIBLE = 0x50000000
LRESULT = ctypes.c_ssize_t


class NotifyHeader(ctypes.Structure):
    """NMHDR."""

    _fields_ = [("hwnd", w.HWND), ("id", ctypes.c_size_t), ("code", ctypes.c_int)]


class NotifyItem(ctypes.Structure):
    """The start of NMITEMACTIVATE."""

    _fields_ = [("header", NotifyHeader), ("item", ctypes.c_int)]


class Column(ctypes.Structure):
    """LVCOLUMNW, as far as iSubItem."""

    _fields_ = [
        ("mask", w.UINT),
        ("format", ctypes.c_int),
        ("width", ctypes.c_int),
        ("text", w.LPWSTR),
        ("text_max", ctypes.c_int),
        ("subitem", ctypes.c_int),
    ]


class Item(ctypes.Structure):
    """LVITEMW, as far as lParam."""

    _fields_ = [
        ("mask", w.UINT),
        ("item", ctypes.c_int),
        ("subitem", ctypes.c_int),
        ("state", w.UINT),
        ("state_mask", w.UINT),
        ("text", w.LPWSTR),
        ("text_max", ctypes.c_int),
        ("image", ctypes.c_int),
        ("param", w.LPARAM),
    ]


def main(desktop: str, view: str, rows: int) -> None:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    comctl32 = ctypes.WinDLL("comctl32")
    user32.OpenDesktopW.argtypes = [w.LPCWSTR, w.DWORD, w.BOOL, w.DWORD]
    user32.OpenDesktopW.restype = w.HANDLE
    user32.SetThreadDesktop.argtypes = [w.HANDLE]
    user32.CreateWindowExW.argtypes = [
        *(w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD),
        *(ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int),
        *(w.HWND, w.HANDLE, w.HANDLE, ctypes.c_void_p),
    ]
    user32.CreateWindowExW.restype = w.HWND
    user32.SendMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, ctypes.c_void_p]
    user32.SendMessageW.restype = LRESULT
    user32.CallWindowProcW.argtypes = [ctypes.c_void_p, w.HWND, w.UINT, w.WPARAM, w.LPARAM]
    user32.CallWindowProcW.restype = LRESULT
    user32.SetWindowLongPtrW.argtypes = [w.HWND, ctypes.c_int, ctypes.c_void_p]
    user32.SetWindowLongPtrW.restype = ctypes.c_void_p
    comctl32.ImageList_Create.restype = ctypes.c_void_p

    if not user32.SetThreadDesktop(user32.OpenDesktopW(desktop, 0, False, 0x10000000)):
        raise ctypes.WinError(ctypes.get_last_error())
    comctl32.InitCommonControls()
    parent = user32.CreateWindowExW(
        0, "Static", "host", 0x10000000, 10, 10, 400, 400, None, None, None, None
    )
    old: list[Any] = []

    @ctypes.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
    def window_proc(hwnd: int, message: int, wparam: int, lparam: int) -> int:
        if message == WM_NOTIFY:
            notice = NotifyItem.from_address(lparam)
            if notice.header.code == NM_DBLCLK:
                print(notice.item, flush=True)
        return user32.CallWindowProcW(old[0], hwnd, message, wparam, lparam)

    proc = ctypes.cast(window_proc, ctypes.c_void_p)
    old.append(user32.SetWindowLongPtrW(parent, -4, proc))
    style = WS_CHILD_VISIBLE | STYLES[view]
    listing = user32.CreateWindowExW(
        0, "SysListView32", "List1", style, 0, 0, 300, 200, parent, None, None, None
    )
    # Pictures of 96 x 64 pixels, as a thumbnail view has.
    images = comctl32.ImageList_Create(96, 64, 0x20, 1, 1)
    user32.SendMessageW(listing, LVM_FIRST + 3, 0, images)
    column = Column(mask=0x2 | 0x4, width=250, text="Screen")
    user32.SendMessageW(listing, LVM_FIRST + 97, 0, ctypes.addressof(column))
    for row in range(rows):
        item = Item(mask=0x1, item=row, text=f"{row + 1} - S{row + 1}")
        user32.SendMessageW(listing, LVM_FIRST + 77, 0, ctypes.addressof(item))
    print(listing, flush=True)
    message = w.MSG()
    while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
        user32.DispatchMessageW(ctypes.byref(message))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], int(sys.argv[3]))
