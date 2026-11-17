"""Windows session helpers: admin check, keep-awake, lock detection, monitor power."""
from __future__ import annotations

import ctypes
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ES_DISPLAY_REQUIRED = 0x00000002

HWND_BROADCAST = 0xFFFF
WM_SYSCOMMAND = 0x0112
SC_MONITORPOWER = 0xF170
SMTO_ABORTIFHUNG = 0x0002
DESKTOP_SWITCHDESKTOP = 0x0100

kernel32.SetThreadExecutionState.argtypes = [wintypes.DWORD]
kernel32.SetThreadExecutionState.restype = wintypes.DWORD
user32.OpenInputDesktop.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
user32.OpenInputDesktop.restype = wintypes.HANDLE
user32.CloseDesktop.argtypes = [wintypes.HANDLE]
user32.CloseDesktop.restype = wintypes.BOOL
user32.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
                                       wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t)]
user32.SendMessageTimeoutW.restype = ctypes.c_ssize_t
user32.mouse_event.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t]


def is_admin() -> bool:
    try:
        return bool(shell32.IsUserAnAdmin())
    except OSError:
        return False


def keep_awake(display: bool = False) -> None:
    """Stop Windows sleeping while this thread lives. display=True also keeps the monitor on.

    Call from a long-lived thread (the GUI thread); the request ends when that thread exits.
    """
    flags = ES_CONTINUOUS | ES_SYSTEM_REQUIRED | (ES_DISPLAY_REQUIRED if display else 0)
    kernel32.SetThreadExecutionState(flags)


def allow_sleep() -> None:
    kernel32.SetThreadExecutionState(ES_CONTINUOUS)


def is_locked() -> bool:
    """True when the PC is locked, at the sign-in screen, or the session is disconnected.

    On the secure desktop nothing can read the screen or send clicks to the game.
    """
    desk = user32.OpenInputDesktop(0, False, DESKTOP_SWITCHDESKTOP)
    if not desk:
        return True
    user32.CloseDesktop(desk)
    return False


def _monitor_power(state: int) -> None:
    result = ctypes.c_size_t(0)
    user32.SendMessageTimeoutW(HWND_BROADCAST, WM_SYSCOMMAND, SC_MONITORPOWER, state,
                               SMTO_ABORTIFHUNG, 1000, ctypes.byref(result))


def monitor_off() -> None:
    """Switch the monitor's power off. The session keeps running; any mouse move wakes it."""
    _monitor_power(2)


def monitor_on() -> None:
    _monitor_power(-1)
    user32.mouse_event(0x0001, 0, 0, 0, 0)  # zero-distance move counts as activity
