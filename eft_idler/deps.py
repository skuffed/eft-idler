"""First-launch dependency check.

Every Python library is already bundled with the program. The one thing a PC can be missing is
Windows' English text recognition (OCR) language, which the idler needs to read the game's
English menus. English Windows has it; a PC set to another language may not. If it is missing,
install it through Windows (needs administrator rights and internet, takes a few minutes).
"""
from __future__ import annotations

import subprocess

OCR_CAPABILITY = "Language.OCR~~~en-US~0.0.1.0"
INSTALL_TIMEOUT_S = 20 * 60


def english_ocr_available() -> bool:
    from . import ocr
    try:
        return ocr.english_engine() is not None
    except Exception:  # noqa: BLE001 - treat a broken OCR stack as "missing"
        return False


def install_english_ocr() -> tuple[bool, str]:
    """Ask Windows to add the English OCR component. Returns (success, message)."""
    command = (
        "$ErrorActionPreference='Stop'; "
        f"$r = Add-WindowsCapability -Online -Name '{OCR_CAPABILITY}'; "
        "if ($r.RestartNeeded) { 'restart' } else { 'ok' }"
    )
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", command],
            capture_output=True, text=True, timeout=INSTALL_TIMEOUT_S,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except subprocess.TimeoutExpired:
        return False, f"timed out after {INSTALL_TIMEOUT_S // 60} minutes"
    except OSError as exc:
        return False, str(exc)
    output = (result.stdout + result.stderr).strip()
    if result.returncode != 0:
        return False, output.splitlines()[-1] if output else f"exit code {result.returncode}"
    if "restart" in output:
        return True, "installed; Windows says a restart is needed before it can be used"
    return True, "installed"
