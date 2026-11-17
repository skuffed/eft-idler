"""Start-up trace and crash capture.

The program has no console, so if it dies before its window appears there is nothing to see.
Each start writes the steps it reached to startup.log, and native crashes (which skip Python's
own error handling) are dumped to crash.log by faulthandler. Both live next to the exe.
"""
from __future__ import annotations

import faulthandler
import platform
import sys
from datetime import datetime

from .config import DATA_DIR

_STARTUP = DATA_DIR / "startup.log"
_crash_file = None


def begin() -> None:
    global _crash_file
    try:
        for log in (_STARTUP, DATA_DIR / "crash.log"):   # append, but keep them small
            if log.exists() and log.stat().st_size > 256_000:
                log.write_text("", encoding="utf-8")
        _crash_file = open(DATA_DIR / "crash.log", "a", encoding="utf-8")  # noqa: SIM115 (kept open)
        faulthandler.enable(file=_crash_file, all_threads=True)
    except OSError:
        pass
    trace("-" * 60)
    trace(f"EFT Idler starting - {'exe' if getattr(sys, 'frozen', False) else 'script'} {sys.executable}")
    trace(f"Windows {platform.version()} / Python {platform.python_version()} / data folder {DATA_DIR}")


def trace(step: str) -> None:
    try:
        with _STARTUP.open("a", encoding="utf-8") as fh:
            fh.write(f"{datetime.now():%H:%M:%S.%f}"[:-3] + f"  {step}\n")
    except OSError:
        pass
