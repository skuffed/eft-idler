"""EFT Idler entry point. Start it with "EFT Idler.exe" (built) or run.bat (from source).

Options:  --no-autostart   open the window without starting the idler
          --no-admin       do not ask for administrator rights (also: set EFT_NO_ADMIN=1)
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import traceback
from datetime import datetime
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)   # True when running as the built EFT Idler.exe
ROOT = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent
MB_ICONERROR, MB_ICONINFORMATION = 0x10, 0x40
ERROR_ALREADY_EXISTS = 183


def _message(text: str, icon: int = MB_ICONERROR) -> None:
    ctypes.windll.user32.MessageBoxW(None, text, "EFT Idler", icon)


def _relaunch_elevated() -> bool:
    """Ask Windows for administrator rights. True if an elevated copy was started."""
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    shell32.ShellExecuteW.restype = ctypes.c_void_p
    script = [] if FROZEN else ["-E", "-s", str(ROOT / "main.py")]
    params = subprocess.list2cmdline([*script, *sys.argv[1:]])
    result = shell32.ShellExecuteW(None, "runas", sys.executable, params, str(ROOT), 1)
    return (result or 0) > 32  # 32 or less = declined or failed


def main() -> int:
    from eft_idler import startup
    startup.begin()
    trace = startup.trace

    from eft_idler import session, window
    window.set_dpi_aware()
    trace("core modules loaded")

    want_admin = "--no-admin" not in sys.argv and os.environ.get("EFT_NO_ADMIN") != "1"
    if want_admin and not session.is_admin():
        if _relaunch_elevated():
            trace("relaunched with administrator rights - this copy exits")
            return 0
        trace("administrator prompt declined or failed - continuing as a standard user")
    trace(f"administrator: {session.is_admin()}")

    # Only one idler at a time: two would fight over the mouse.
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    mutex = kernel32.CreateMutexW(None, False, "EFTIdler_SingleInstance")
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        trace("another copy is already running - exiting")
        _message("EFT Idler is already running.", MB_ICONINFORMATION)
        return 0

    from eft_idler.config import CONFIG_PATH, Config
    cfg = Config.load()
    if not CONFIG_PATH.exists():
        cfg.save()
    trace(f"settings loaded from {CONFIG_PATH}")

    from eft_idler.gui import App
    trace("window library loaded")
    App(cfg, autostart="--no-autostart" not in sys.argv).run()
    trace("window closed - exiting normally")
    del mutex
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except BaseException:  # no console to print to, so record it and tell the user
        details = traceback.format_exc()
        try:
            from eft_idler.config import DATA_DIR
            log_dir = DATA_DIR
        except Exception:  # noqa: BLE001
            log_dir = ROOT
        try:
            with (log_dir / "idler.log").open("a", encoding="utf-8") as fh:
                fh.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  Start-up error:\n{details}\n")
            with (log_dir / "startup.log").open("a", encoding="utf-8") as fh:
                fh.write(f"FAILED:\n{details}\n")
        except OSError:
            pass
        _message(f"EFT Idler could not start.\n\n{details[-900:]}\n\nDetails were saved to startup.log.")
        sys.exit(1)
