"""Find, focus and capture top-level windows (Win32 via ctypes)."""
from __future__ import annotations

import ctypes
import time
from ctypes import wintypes

from PIL import Image, ImageGrab

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

_EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

user32.EnumWindows.argtypes = [_EnumWindowsProc, wintypes.LPARAM]
user32.EnumWindows.restype = wintypes.BOOL
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsWindow.restype = wintypes.BOOL
user32.IsIconic.argtypes = [wintypes.HWND]
user32.IsIconic.restype = wintypes.BOOL
user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetClientRect.restype = wintypes.BOOL
user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
user32.ClientToScreen.restype = wintypes.BOOL
user32.GetForegroundWindow.restype = wintypes.HWND
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL
user32.BringWindowToTop.argtypes = [wintypes.HWND]
user32.BringWindowToTop.restype = wintypes.BOOL
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindow.restype = wintypes.BOOL
user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
user32.AttachThreadInput.restype = wintypes.BOOL
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
user32.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]
kernel32.GetCurrentThreadId.restype = wintypes.DWORD

SW_RESTORE = 9
VK_MENU = 0x12
KEYEVENTF_KEYUP = 0x0002


def set_dpi_aware() -> None:
    """Make window coordinates match real screen pixels."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (OSError, AttributeError):
        try:
            user32.SetProcessDPIAware()
        except (OSError, AttributeError):
            pass


def client_rect(hwnd: int) -> tuple[int, int, int, int]:
    """Client area as (left, top, right, bottom) in screen pixels."""
    rect = wintypes.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
        return (0, 0, 0, 0)
    origin = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(origin))
    return (origin.x, origin.y, origin.x + rect.right, origin.y + rect.bottom)


def title(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(hwnd, buf, 256)
    return buf.value


def windows_for_pids(pids: set[int]) -> list[int]:
    """Visible top-level windows owned by any of the given processes."""
    found: list[int] = []

    def _cb(hwnd, _lparam):
        if user32.IsWindowVisible(hwnd):
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value in pids:
                found.append(hwnd)
        return True

    user32.EnumWindows(_EnumWindowsProc(_cb), 0)
    return found


def main_window(pids: set[int], min_size: tuple[int, int] = (300, 200)) -> int | None:
    """The largest visible window of the given processes, or None."""
    best, best_area = None, 0
    for hwnd in windows_for_pids(pids):
        if user32.IsIconic(hwnd):
            # Minimised windows report a tiny client area; still a candidate.
            if best is None:
                best = hwnd
            continue
        left, top, right, bottom = client_rect(hwnd)
        w, h = right - left, bottom - top
        if w >= min_size[0] and h >= min_size[1] and w * h > best_area:
            best, best_area = hwnd, w * h
    return best


def is_foreground(hwnd: int) -> bool:
    return user32.GetForegroundWindow() == hwnd


def focus(hwnd: int) -> bool:
    """Restore and bring a window to the front. Returns True if it ended up in front."""
    if not user32.IsWindow(hwnd):
        return False
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
        time.sleep(0.4)
    if is_foreground(hwnd):
        return True

    # Windows only lets the foreground thread hand over focus, so borrow its input queue.
    fg = user32.GetForegroundWindow()
    this_thread = kernel32.GetCurrentThreadId()
    fg_thread = user32.GetWindowThreadProcessId(fg, None) if fg else 0
    attached = bool(fg_thread and fg_thread != this_thread
                    and user32.AttachThreadInput(this_thread, fg_thread, True))
    try:
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    finally:
        if attached:
            user32.AttachThreadInput(this_thread, fg_thread, False)
    time.sleep(0.15)
    if is_foreground(hwnd):
        return True

    # Fallback: a synthetic Alt press also unlocks SetForegroundWindow.
    user32.keybd_event(VK_MENU, 0, 0, 0)
    user32.SetForegroundWindow(hwnd)
    user32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
    time.sleep(0.15)
    return is_foreground(hwnd)


user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.WindowFromPoint.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetAncestor.restype = wintypes.HWND
GA_ROOT = 2


def is_on_top(hwnd: int, pids: set[int]) -> bool:
    """True if what is really visible over the window's centre and corners belongs to `pids`.

    Guards against capturing another program that is drawn over (or in place of) the game.
    """
    left, top, right, bottom = client_rect(hwnd)
    w, h = right - left, bottom - top
    if w < 50 or h < 50:
        return False
    points = [(left + w // 2, top + h // 2), (left + w // 4, top + h // 4), (left + 3 * w // 4, top + 3 * h // 4)]
    for x, y in points:
        top_hwnd = user32.WindowFromPoint(wintypes.POINT(x, y))
        if not top_hwnd:
            return False
        root = user32.GetAncestor(top_hwnd, GA_ROOT) or top_hwnd
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(root, ctypes.byref(pid))
        if pid.value not in pids:
            return False
    return True


def capture(hwnd: int) -> tuple[Image.Image, tuple[int, int]] | None:
    """Screenshot of a window's client area and its (left, top) on screen."""
    left, top, right, bottom = client_rect(hwnd)
    if right - left < 50 or bottom - top < 50:
        return None
    img = ImageGrab.grab(bbox=(left, top, right, bottom), all_screens=True)
    return img.convert("RGB"), (left, top)


def is_blank(img: Image.Image) -> bool:
    """True if the capture is essentially one flat dark colour (e.g. exclusive fullscreen)."""
    lo, hi = img.convert("L").getextrema()
    return hi < 12
