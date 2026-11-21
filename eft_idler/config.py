"""Settings, stored in config.json next to run.bat."""
from __future__ import annotations

import json
import sys
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

if getattr(sys, "frozen", False):
    ROOT = Path(sys.executable).resolve().parent   # built exe: keep files next to the exe
else:
    ROOT = Path(__file__).resolve().parent.parent


def resource_path(relative: str) -> Path:
    """A read-only file shipped with the program (inside the exe's folder when frozen)."""
    base = Path(getattr(sys, "_MEIPASS", ROOT))
    return base / relative


def _writable_data_dir() -> Path:
    """Settings and logs go next to the program; if that folder is read-only, use %LOCALAPPDATA%."""
    probe = ROOT / ".write_test"
    try:
        probe.write_text("", encoding="utf-8")
        probe.unlink()
        return ROOT
    except OSError:
        import os
        fallback = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "EFT Idler"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


DATA_DIR = _writable_data_dir()
CONFIG_PATH = DATA_DIR / "config.json"
LOG_PATH = DATA_DIR / "idler.log"
DEBUG_DIR = DATA_DIR / "debug"


def default_keywords() -> dict[str, list[str]]:
    """Text the idler looks for on screen. Matching ignores case, spaces and punctuation."""
    return {
        # BSG launcher: the button that starts the game.
        "launcher_play": ["Play"],
        # Dialog the launcher shows after the game is closed ("report this error?"); we click No.
        "launcher_dialog": ["User action required", "game has terminated with an error"],
        "launcher_dialog_dismiss": ["No"],
        # Any of these on screen means the game lost its connection.
        "error": [
            "Connection lost",
            "Lost connection",
            "Backend error",
            "Server connection lost",
            "Connection to the server",
        ],
        # ALL of these visible = main menu.
        "main_menu": ["Escape from Tarkov", "Exit"],
        # ANY of these visible = some in-game menu screen with the bottom bar.
        "menu_bar": ["Flea market"],
        # ANY of these visible = hideout.
        "hideout": [
            "Air Filtering Unit", "Bitcoin Farm", "Booze Generator", "Scav Case", "Solar Power",
            "Weapon Rack", "Water Collector", "Generator", "Workbench", "Medstation",
        ],
        # ANY of these visible = flea market screen is open.
        "flea_screen": ["Wish list", "My offers", "Add offer"],
        # Text that appears once per loaded flea market offer.
        "flea_loaded": ["Purchase"],
        # What to click to go to each screen (lowest match on screen wins).
        "nav_hideout": ["Hideout"],
        "nav_flea": ["Flea market"],
        "nav_character": ["Character"],
        # ANY of these visible = the character (gear) screen is open.
        "character_screen": ["Quick use", "Tactical rig", "Special slots"],
        # Clicked whenever seen while waiting for the main menu.
        "advance_clicks": [],
        # The "Select profile and mode" screen shown after the game loads.
        "profile_screen": ["Select profile and mode"],
        # Title of the card to pick (PvE Zone / PvP Zone / PvP Season) and its button.
        "profile_card": ["PvP Zone"],
        "profile_button": ["SELECT"],
    }


@dataclass
class Config:
    launch_mode: str = "steam"        # "steam" = Steam account, "launcher" = Battlestate Games launcher account
    launcher_path: str = ""           # BsgLauncher.exe for "launcher" mode; empty = find it automatically
    steam_app_id: str = "3932890"
    game_process: str = "EscapeFromTarkov.exe"
    launcher_process: str = "BsgLauncher.exe"
    kill_processes: list[str] = field(
        default_factory=lambda: ["EscapeFromTarkov.exe", "EscapeFromTarkov_BE.exe", "BsgLauncher.exe"]
    )

    cycle_interval_s: float = 600.0   # time between flea market checks (10 minutes)
    cycle_jitter_s: float = 0.0       # optional +/- random variation on the interval
    flea_timeout_s: float = 10.0      # offers must load within this long
    flea_min_rows: int = 1            # how many offers count as "loaded"
    launcher_reopen_timeout_s: float = 60.0  # after closing the game, how long to wait for the launcher
    launcher_timeout_s: float = 180.0  # launcher -> game process
    launch_timeout_s: float = 420.0    # game process -> main menu
    hideout_timeout_s: float = 90.0    # click hideout -> hideout loaded
    poll_interval_s: float = 1.0
    ocr_scale: float = 2.0            # upscale before OCR; small menu text needs it

    prevent_sleep: bool = True          # stop Windows sleeping while the idler runs
    monitor_off_when_idle: bool = False  # switch the monitor off between flea checks
    close_on_stop: bool = True          # Stop also closes the game and launcher (frees the account for another PC)

    auto_start: bool = True
    always_on_top: bool = False
    save_debug_screens: bool = True

    keywords: dict[str, list[str]] = field(default_factory=default_keywords)

    @classmethod
    def load(cls) -> "Config":
        cfg = cls()
        if CONFIG_PATH.exists():
            try:
                data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return cfg
            known = {f.name for f in fields(cls)}
            for key, value in data.items():
                if key == "keywords" and isinstance(value, dict):
                    cfg.keywords.update({k: list(v) for k, v in value.items() if isinstance(v, list)})
                elif key in known:
                    setattr(cfg, key, value)
        return cfg

    def save(self) -> None:
        data = asdict(self)
        # Only store keyword groups that differ from the built-in defaults, so improved
        # defaults in a newer version are not hidden by an old saved copy.
        defaults = default_keywords()
        data["keywords"] = {k: v for k, v in self.keywords.items() if defaults.get(k) != v}
        CONFIG_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")
