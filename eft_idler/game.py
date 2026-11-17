"""Start, find and kill the game processes."""
from __future__ import annotations

import os
import subprocess
import time

import psutil


def steam_installed() -> bool:
    """True if Windows knows how to open steam:// links (i.e. Steam is installed)."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"steam\shell\open\command"):
            return True
    except OSError:
        return False


_BSG_UNINSTALL_KEYS = (
    r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\{B0FDA062-7581-4D67-B085-C4E7C358037F}_is1",
    r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\{B0FDA062-7581-4D67-B085-C4E7C358037F}_is1",
)


def find_bsg_launcher(configured: str = "") -> str | None:
    """Path to BsgLauncher.exe: the configured one, else the standalone Battlestate Games install."""
    import winreg
    candidates: list[str] = []
    if configured:
        candidates.append(configured)
    for key in _BSG_UNINSTALL_KEYS:
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as handle:
                folder = winreg.QueryValueEx(handle, "InstallLocation")[0]
                candidates.append(os.path.join(folder, "BsgLauncher.exe"))
        except OSError:
            pass
    for drive in "CDEFG":
        candidates.append(rf"{drive}:\Battlestate Games\BsgLauncher\BsgLauncher.exe")
    for path in candidates:
        path = os.path.expandvars(path.strip().strip('"'))
        if os.path.isdir(path):
            path = os.path.join(path, "BsgLauncher.exe")
        if os.path.isfile(path):
            return path
    return None


def launch_bsg_launcher(path: str) -> None:
    """Start the Battlestate Games launcher directly (non-Steam accounts)."""
    subprocess.Popen([path], cwd=os.path.dirname(path), close_fds=True,
                     creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)


def procs(name: str) -> list[psutil.Process]:
    target = name.lower()
    found = []
    for proc in psutil.process_iter(["name"]):
        try:
            if (proc.info["name"] or "").lower() == target:
                found.append(proc)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return found


def pids(name: str) -> set[int]:
    return {p.pid for p in procs(name)}


def started_at(name: str) -> tuple[int, float] | None:
    """(pid, start time) of the oldest process with this name, or None."""
    best = None
    for proc in procs(name):
        try:
            created = proc.create_time()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
        if best is None or created < best[1]:
            best = (proc.pid, created)
    return best


def launch(steam_app_id: str) -> None:
    """Ask Steam to start the game (opens the BSG launcher)."""
    os.startfile(f"steam://rungameid/{steam_app_id}")


def kill(names: list[str], log=lambda msg: None, wait_s: float = 20.0) -> bool:
    """Force-close every process with one of these names. True if all are gone."""
    victims: list[psutil.Process] = []
    for name in names:
        victims.extend(procs(name))
    for proc in victims:
        try:
            label = f"{proc.name()} (pid {proc.pid})"
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            label = f"pid {proc.pid}"
        try:
            proc.kill()
            log(f"Closed {label}")
        except psutil.NoSuchProcess:
            pass
        except psutil.AccessDenied:
            result = subprocess.run(
                ["taskkill", "/F", "/PID", str(proc.pid)],
                capture_output=True, text=True, creationflags=subprocess.CREATE_NO_WINDOW,
            )
            if result.returncode == 0:
                log(f"Closed {label} with taskkill")
            else:
                log(f"Could not close {label}: {result.stderr.strip() or result.stdout.strip()}")

    deadline = time.monotonic() + wait_s
    while time.monotonic() < deadline:
        if not any(pids(name) for name in names):
            return True
        time.sleep(0.5)
    return not any(pids(name) for name in names)
