"""The idler state machine. Runs on a background thread; the GUI reads snapshot()."""
from __future__ import annotations

import queue
import random
import threading
import time
import traceback
from dataclasses import dataclass, replace
from datetime import datetime
from enum import Enum

from PIL import Image

from . import deps, game, inputs, ocr, session, window
from .config import DEBUG_DIR, LOG_PATH, Config
from .ocr import Match, OcrResult
from .screens import Screen, classify, flea_rows, matched


class State(str, Enum):
    STOPPED = "Stopped"
    STARTING = "Starting"
    LAUNCHING = "Launching game"
    LOADING = "Loading"
    HIDEOUT = "Idling"
    CHECKING = "Checking flea market"
    RESTARTING = "Restarting game"
    PAUSED = "Paused"
    LOCKED = "PC locked - waiting"
    ERROR = "Error"


@dataclass
class Status:
    state: State = State.STOPPED
    detail: str = "Not running"
    screen: str = "-"
    idler_started: float | None = None
    next_check_at: float | None = None
    last_check_at: float | None = None
    last_check_ok: bool | None = None
    last_check_note: str = "-"
    checks_ok: int = 0
    checks_failed: int = 0
    restarts: int = 0
    last_restart_reason: str = "-"
    locked: bool = False


@dataclass
class View:
    hwnd: int
    img: Image.Image
    origin: tuple[int, int]
    res: OcrResult
    screen: Screen


class _Stop(Exception):
    pass


class _Restart(Exception):
    """soft=True closes only the game and reuses the launcher that reopens afterwards."""

    def __init__(self, reason: str, soft: bool = False):
        super().__init__(reason)
        self.reason = reason
        self.soft = soft


# Seconds to wait before relaunching, by number of failed attempts in a row.
BACKOFF = (5, 30, 60, 300)
MAX_DEBUG_FILES = 60
WINDOW_WARMUP_S = 12.0  # how long a new game window must exist before its pixels are trusted


class Idler:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.log_queue: "queue.Queue[str]" = queue.Queue()
        self._lock = threading.Lock()
        self._status = Status()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._paused = threading.Event()
        self._want_restart = threading.Event()
        self._want_check = threading.Event()
        self._paused_total = 0.0
        self._fail_streak = 0
        self._last_debug = 0.0
        self._last_blank_warning = 0.0
        self._window_seen: dict[int, float] = {}
        self._reuse_launcher = False

    # ------------------------------------------------------------------ public API

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def paused(self) -> bool:
        return self._paused.is_set()

    def start(self) -> None:
        if self.running:
            return
        self._stop.clear()
        self._paused.clear()
        self._want_restart.clear()
        self._want_check.clear()
        self._paused_total = 0.0
        self._fail_streak = 0
        self._reuse_launcher = False
        with self._lock:
            self._status = Status(state=State.STARTING, detail="Starting", idler_started=time.time())
        self._thread = threading.Thread(target=self._run, name="idler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def toggle_pause(self) -> None:
        if not self.running:
            return
        if self._paused.is_set():
            self._paused.clear()
            self.log("Resumed")
        else:
            self._paused.set()
            self.log("Paused")

    def request_restart(self) -> None:
        if self.running:
            self._want_restart.set()

    def request_check(self) -> None:
        if self.running:
            self._want_check.set()

    def snapshot(self) -> Status:
        with self._lock:
            status = replace(self._status)
        if self.running and status.locked:
            status.state = State.LOCKED
        elif self.running and self._paused.is_set():
            status.state = State.PAUSED
        return status

    def log(self, message: str) -> None:
        line = f"{datetime.now():%H:%M:%S}  {message}"
        self.log_queue.put(line)
        try:
            with LOG_PATH.open("a", encoding="utf-8") as fh:
                fh.write(f"{datetime.now():%Y-%m-%d} {line}\n")
        except OSError:
            pass

    # ------------------------------------------------------------------ plumbing

    def _set(self, state: State | None = None, detail: str | None = None, **fields) -> None:
        with self._lock:
            if state is not None:
                self._status.state = state
            if detail is not None:
                self._status.detail = detail
            for key, value in fields.items():
                setattr(self._status, key, value)

    def _bump(self, counter: str) -> None:
        with self._lock:
            setattr(self._status, counter, getattr(self._status, counter) + 1)

    def _clock(self) -> float:
        """Monotonic time that does not advance while paused, so timeouts stay fair."""
        return time.monotonic() - self._paused_total

    def _checkpoint(self, allow_restart: bool = True) -> None:
        if self._stop.is_set():
            raise _Stop()
        if self._paused.is_set():
            began = time.monotonic()
            while self._paused.is_set():
                if self._stop.is_set():
                    raise _Stop()
                time.sleep(0.1)
            self._paused_total += time.monotonic() - began
        self._wait_while_locked()
        if allow_restart and self._want_restart.is_set():
            self._want_restart.clear()
            raise _Restart("Restart requested from the GUI")

    def _wait_while_locked(self) -> None:
        """A locked PC shows the secure desktop, where nothing can see or click the game.

        Wait it out (timeouts do not run meanwhile) and carry on when it is unlocked.
        """
        if not session.is_locked():
            return
        began = time.monotonic()
        self._set(locked=True)
        self.log("PC is locked or the session is disconnected - Windows blocks all input to the game "
                 "while locked, so waiting until it is unlocked (turning the monitor off does not lock the PC)")
        while session.is_locked():
            if self._stop.is_set():
                self._set(locked=False)
                raise _Stop()
            time.sleep(0.5)
        self._paused_total += time.monotonic() - began
        self._set(locked=False)
        self.log("PC is available again - resuming")
        time.sleep(2.0)

    def _sleep(self, seconds: float, allow_restart: bool = True, wake_on_check: bool = False) -> None:
        end = self._clock() + seconds
        while self._clock() < end:
            self._checkpoint(allow_restart)
            if wake_on_check and self._want_check.is_set():
                return
            time.sleep(min(0.1, max(0.0, end - self._clock())))

    def _save_debug(self, img: Image.Image, res: OcrResult | None, tag: str, force: bool = False) -> None:
        if not self.cfg.save_debug_screens:
            return
        now = time.monotonic()
        if not force and now - self._last_debug < 20:
            return
        self._last_debug = now
        try:
            DEBUG_DIR.mkdir(exist_ok=True)
            stem = DEBUG_DIR / f"{datetime.now():%m%d_%H%M%S}_{tag}"
            img.save(stem.with_suffix(".png"))
            if res is not None:
                stem.with_suffix(".txt").write_text(res.text, encoding="utf-8")
            files = sorted(DEBUG_DIR.glob("[0-9]*_*.*"), key=lambda p: p.stat().st_mtime)
            for old in files[:-MAX_DEBUG_FILES]:
                old.unlink(missing_ok=True)
        except OSError:
            pass

    # ------------------------------------------------------------------ seeing and clicking

    def _look(self) -> View | None:
        """Focus the game, screenshot it and read it. None if it has no window yet."""
        self._checkpoint()
        pids = game.pids(self.cfg.game_process)
        if not pids:
            raise _Restart("Game process is not running")
        hwnd = window.main_window(pids)
        if not hwnd:
            return None
        # A brand-new Unity window reports as foreground for several seconds before it
        # draws anything, and capturing it just shows the desktop. Let it warm up first.
        first_seen = self._window_seen.setdefault(hwnd, self._clock())
        if self._clock() - first_seen < WINDOW_WARMUP_S:
            self._set(screen="game window starting")
            return None
        if not window.is_foreground(hwnd):
            window.focus(hwnd)
            time.sleep(0.25)
        if not window.is_foreground(hwnd) or not window.is_on_top(hwnd, pids):
            # Never read the screen unless the game is really drawn on top, or we'd OCR other programs.
            self._set(screen="game not in front")
            return None
        shot = window.capture(hwnd)
        if shot is None:
            return None
        img, origin = shot
        res = ocr.recognize(img, self.cfg.ocr_scale)
        screen = classify(res, self.cfg.keywords, self.cfg.flea_min_rows)
        self._set(screen=screen.value)
        if window.is_blank(img) and time.monotonic() - self._last_blank_warning > 60:
            self._last_blank_warning = time.monotonic()
            self.log("Screen capture is black. If this persists, set the game to Windowed or Borderless.")
        return View(hwnd, img, origin, res, screen)

    def _click(self, view: View, match: Match) -> None:
        if not window.is_foreground(view.hwnd):
            window.focus(view.hwnd)
            time.sleep(0.2)
        cx, cy = match.center
        inputs.click(view.origin[0] + cx, view.origin[1] + cy)

    def _click_phrase(self, view: View, phrases: list[str], prefer_bottom: bool = True) -> str | None:
        """Click the first phrase found on screen. Returns the text clicked, or None."""
        matches: list[Match] = []
        for phrase in phrases:
            matches.extend(view.res.find(phrase))
        if not matches:
            return None
        target = max(matches, key=lambda m: m.y) if prefer_bottom else matches[0]
        self._click(view, target)
        return target.text

    # ------------------------------------------------------------------ main loop

    def _run(self) -> None:
        self.log("Idler started")
        if session.is_admin():
            self.log("Running as administrator")
        else:
            self.log("Running as a standard user - if the game or launcher runs as administrator "
                     "it cannot be controlled; start with run.bat and accept the admin prompt")
        if self.cfg.launch_mode != "launcher" and not game.steam_installed():
            self.log("WARNING: Steam does not appear to be installed on this PC, so the game cannot be launched.")
        if not self._ensure_dependencies():
            return
        try:
            while True:
                try:
                    # main menu -> hideout -> flea market, then every interval: character -> flea market (wait for offers)
                    self._ensure_ready()
                    self._goto_hideout()
                    self._flea_check()            # click FLEA MARKET; offers must populate
                    while True:
                        self._idle()              # sit on the flea market page
                        self._open_character()    # click CHARACTER...
                        self._flea_check()        # ...then FLEA MARKET again and wait for offers
                except _Restart as restart:
                    self._restart(restart.reason, restart.soft)
        except _Stop:
            self._close_game_on_stop()
            self.log("Idler stopped")
            self._set(State.STOPPED, "Stopped", next_check_at=None)
        except Exception:
            self.log("Unexpected error:\n" + traceback.format_exc())
            self._set(State.ERROR, "Unexpected error - see the log", next_check_at=None)
        finally:
            if self.cfg.monitor_off_when_idle:
                session.monitor_on()

    def _close_game_on_stop(self) -> None:
        """Stop closes the game and the launcher, so the account can be started from another PC."""
        if not self.cfg.close_on_stop:
            return
        self._set(State.STOPPED, "Closing the game and launcher", next_check_at=None)
        self.log("Stopping: closing Escape from Tarkov and the launcher")
        if game.kill(self.cfg.kill_processes, self.log):
            self.log("Game and launcher closed")
        else:
            self.log("Some game processes are still running")

    def _ensure_dependencies(self) -> bool:
        """First launch on a new PC: make sure Windows can read English text (OCR); install it if not."""
        if deps.english_ocr_available():
            return True
        self.log("Windows English text recognition (OCR) is not installed on this PC - "
                 "the idler needs it to read the game's menus")
        if not session.is_admin():
            self.log("Installing it needs administrator rights: restart EFT Idler and accept the "
                     "administrator prompt, or add English under Settings > Time & Language > Language")
            self._set(State.ERROR, "English OCR missing - restart as administrator to install it")
            return False
        self._set(State.STARTING, "First launch: installing Windows English OCR (needs internet, a few minutes)")
        self.log("Installing Windows English OCR - this needs internet and can take a few minutes")
        ok, message = deps.install_english_ocr()
        self.log(f"English OCR install: {message}")
        ocr.reset_engine()
        if ok and deps.english_ocr_available():
            self.log("English OCR is ready")
            return True
        self._set(State.ERROR, "Could not install English OCR - see the log")
        self.log("Could not install English OCR. Add English under Settings > Time & Language > Language, "
                 "then start EFT Idler again")
        return False

    def _ensure_ready(self) -> None:
        if game.pids(self.cfg.game_process):
            self.log("Game is already running")
        else:
            reuse, self._reuse_launcher = self._reuse_launcher, False
            self._launch(reuse_launcher=reuse)
        self._wait_for_menus()

    def _wait_for_launcher(self) -> bool:
        """After the game closes, give the BSG launcher time to open again by itself."""
        cfg = self.cfg
        self._set(State.LAUNCHING, "Game closed - waiting for the launcher to open again")
        self.log("Waiting for the launcher to open again")
        end = self._clock() + cfg.launcher_reopen_timeout_s
        while self._clock() < end:
            self._checkpoint()
            pids = game.pids(cfg.launcher_process)
            if pids and window.main_window(pids):
                self.log("Launcher is open again")
                return True
            self._sleep(1.0)
        return False

    def _launch(self, reuse_launcher: bool = False) -> None:
        cfg = self.cfg
        if reuse_launcher and self._wait_for_launcher():
            pass  # the launcher is already up; go straight to clicking Play
        else:
            if reuse_launcher:
                self.log(f"Launcher did not reopen within {cfg.launcher_reopen_timeout_s:.0f} s - "
                         "starting it through Steam")
            if cfg.launch_mode == "launcher":
                path = game.find_bsg_launcher(cfg.launcher_path)
                if not path:
                    self.log("Battlestate Games launcher not found - set its path in Settings "
                             "(e.g. C:\\Battlestate Games\\BsgLauncher\\BsgLauncher.exe)")
                    self._set(State.LAUNCHING, "BSG launcher not found - set its path in Settings")
                    self._sleep(15.0)
                    raise _Restart("Battlestate Games launcher not found")
                if game.pids(cfg.launcher_process):
                    self.log("Battlestate Games launcher is already open")
                else:
                    self.log(f"Starting the Battlestate Games launcher: {path}")
                    game.launch_bsg_launcher(path)
                self._set(State.LAUNCHING, "Starting the game through the Battlestate Games launcher")
            else:
                self._set(State.LAUNCHING, "Starting the game through Steam")
                self.log(f"Launching Steam app {cfg.steam_app_id}")
                game.launch(cfg.steam_app_id)

        deadline = self._clock() + cfg.launcher_timeout_s
        last_click = -1e9
        seen_launcher = False
        while self._clock() < deadline:
            self._checkpoint()
            if game.pids(cfg.game_process):
                self.log("Game process started")
                return
            launcher_pids = game.pids(cfg.launcher_process)
            hwnd = window.main_window(launcher_pids) if launcher_pids else None
            if hwnd:
                if not seen_launcher:
                    seen_launcher = True
                    self.log("Launcher window is open")
                if self._clock() - last_click > 10:
                    window.focus(hwnd)
                    time.sleep(0.3)
                    on_top = window.is_foreground(hwnd) and window.is_on_top(hwnd, launcher_pids)
                    shot = window.capture(hwnd) if on_top else None
                    if shot is not None:
                        img, origin = shot
                        res = ocr.recognize(img, cfg.ocr_scale)
                        if self._dismiss_launcher_dialog(res, origin):
                            last_click = self._clock() - 8  # look again in ~2 s
                            self._sleep(1.5)
                            continue
                        matches: list[Match] = []
                        for phrase in cfg.keywords.get("launcher_play", []):
                            matches.extend(res.find(phrase))
                        if matches:
                            # The Play button is the largest piece of matching text.
                            target = max(matches, key=lambda m: m.h)
                            cx, cy = target.center
                            inputs.click(origin[0] + cx, origin[1] + cy)
                            last_click = self._clock()
                            self.log(f"Clicked '{target.text}' in the launcher")
                            self._set(detail="Clicked Play, waiting for the game to start")
                        else:
                            self._set(detail="Launcher is open, waiting for the Play button")
                            self._save_debug(img, res, "launcher")
            else:
                self._set(detail="Waiting for the launcher to open")
            self._sleep(1.0)
        raise _Restart(f"Game did not start within {cfg.launcher_timeout_s:.0f} s")

    def _dismiss_launcher_dialog(self, res: OcrResult, origin: tuple[int, int]) -> bool:
        """Click No on the launcher's 'User action required - report this error?' dialog."""
        kw = self.cfg.keywords
        titles = [m for p in kw.get("launcher_dialog", []) for m in res.find(p)]
        if not titles:
            return False
        title = min(titles, key=lambda m: m.y)
        buttons = [m for p in kw.get("launcher_dialog_dismiss", []) for m in res.find(p) if m.y > title.y]
        if not buttons:
            return False
        target = min(buttons, key=lambda m: m.x)  # No is the left-hand button
        cx, cy = target.center
        inputs.click(origin[0] + cx, origin[1] + cy)
        self.log(f"Dismissed the launcher's error dialog by clicking '{target.text}'")
        return True

    def _wait_for_menus(self) -> None:
        cfg = self.cfg
        self._set(State.LOADING, "Waiting for the main menu")
        deadline = self._clock() + cfg.launch_timeout_s
        missing_since: float | None = None
        menu_hits = 0
        last_profile_click = -1e9
        last_advance = -1e9
        while self._clock() < deadline:
            self._checkpoint()
            # The game process can blink out briefly while BattlEye hands over.
            if not game.pids(cfg.game_process):
                missing_since = missing_since or self._clock()
                if self._clock() - missing_since > 20:
                    raise _Restart("Game process exited while loading")
                self._sleep(1.0)
                continue
            missing_since = None

            view = self._look()
            if view is None:
                self._set(detail="Game started, waiting for its window")
            elif view.screen.in_menus:
                menu_hits += 1
                if menu_hits >= 2:
                    self.log(f"Menus reached ({view.screen.value}) - saw {matched(view.res, cfg.keywords)}")
                    self._save_debug(view.img, view.res, "menus", force=True)
                    return
                self._sleep(1.5)
                continue
            elif view.screen is Screen.ERROR:
                self._save_debug(view.img, view.res, "error", force=True)
                raise _Restart("Error message on screen while loading")
            elif self._on_profile_screen(view):
                menu_hits = 0
                if self._clock() - last_profile_click > 8:
                    if self._pick_profile(view):
                        last_profile_click = self._clock()
                    else:
                        self._save_debug(view.img, view.res, "profile_not_found", force=True)
                        self._set(detail="On the profile screen but could not find the card to select")
            else:
                menu_hits = 0
                self._set(detail="Game is loading")
                self._save_debug(view.img, view.res, "loading")
                if self._clock() - last_advance > 3:
                    clicked = self._click_phrase(view, cfg.keywords.get("advance_clicks", []))
                    if clicked:
                        last_advance = self._clock()
                        self.log(f"Clicked '{clicked}'")
            self._sleep(cfg.poll_interval_s)
        raise _Restart(f"Main menu did not appear within {cfg.launch_timeout_s:.0f} s")

    def _on_profile_screen(self, view: View) -> bool:
        return any(view.res.contains(p) for p in self.cfg.keywords.get("profile_screen", []))

    def _pick_profile(self, view: View) -> bool:
        """Click the SELECT button under the configured profile card."""
        kw = self.cfg.keywords
        titles = [m for p in kw.get("profile_card", []) for m in view.res.find(p)]
        buttons = [m for p in kw.get("profile_button", []) for m in view.res.find(p)]
        if not titles or not buttons:
            return False
        title = max(titles, key=lambda m: m.score)
        below = [b for b in buttons if b.y > title.y]
        if not below:
            return False
        # The button belonging to a card is the one horizontally closest to the card's title.
        target = min(below, key=lambda b: abs(b.center[0] - title.center[0]))
        self._click(view, target)
        self.log(f"Selected profile card '{title.text}'")
        self._set(detail="Selected the profile, waiting for the main menu")
        return True

    def _goto_hideout(self) -> None:
        cfg = self.cfg
        self._set(State.LOADING, "Going to the hideout", next_check_at=None)
        for _attempt in range(5):
            view = self._look()
            if view is None:
                self._sleep(1.0)
                continue
            if view.screen is Screen.HIDEOUT:
                return
            if view.screen is Screen.ERROR:
                self._save_debug(view.img, view.res, "error", force=True)
                raise _Restart("Error message on screen")

            clicked = self._click_phrase(view, cfg.keywords.get("nav_hideout", []))
            if not clicked:
                # No hideout button visible: back out one level and look again.
                inputs.press(inputs.VK_ESCAPE)
                self._sleep(1.5)
                continue

            deadline = self._clock() + cfg.hideout_timeout_s
            while self._clock() < deadline:
                self._sleep(cfg.poll_interval_s)
                view = self._look()
                if view is None:
                    continue
                if view.screen is Screen.HIDEOUT:
                    self.log("Hideout loaded")
                    return
                if view.screen is Screen.ERROR:
                    self._save_debug(view.img, view.res, "error", force=True)
                    raise _Restart("Error message on screen while opening the hideout")
            if view is not None:
                self._save_debug(view.img, view.res, "hideout_timeout", force=True)
            self.log("Hideout did not load in time, trying again")
        raise _Restart("Could not reach the hideout")

    def _idle(self) -> None:
        cfg = self.cfg
        jitter = random.uniform(-cfg.cycle_jitter_s, cfg.cycle_jitter_s) if cfg.cycle_jitter_s > 0 else 0.0
        wait = max(5.0, cfg.cycle_interval_s + jitter)
        self._set(State.HIDEOUT, "Sitting on the flea market", next_check_at=time.time() + wait)
        if cfg.monitor_off_when_idle:
            session.monitor_off()
        end = self._clock() + wait
        while self._clock() < end:
            paused_before = self._paused_total
            self._sleep(1.0, wake_on_check=True)
            if self._paused_total != paused_before:
                # Keep the countdown honest after a pause.
                self._set(next_check_at=time.time() + (end - self._clock()))
            if self._want_check.is_set():
                self.log("Flea market check requested from the GUI")
                break
            if not game.pids(cfg.game_process):
                raise _Restart("Game process exited")
        self._want_check.clear()
        self._set(next_check_at=None)

    def _open_character(self) -> None:
        """Click CHARACTER on the bottom bar (the screen we visit before reopening the flea market)."""
        cfg = self.cfg
        self._set(State.LOADING, "Opening the character screen", next_check_at=None)
        for _attempt in range(3):
            view = self._look()
            if view is not None:
                if view.screen is Screen.ERROR:
                    self._save_debug(view.img, view.res, "error", force=True)
                    raise _Restart("Error message on screen")
                if any(view.res.contains(p) for p in cfg.keywords.get("character_screen", [])):
                    self.log("Character screen open")
                    return
                self._click_phrase(view, cfg.keywords.get("nav_character", []))
            self._sleep(1.5)
        # Not fatal: the flea market check is what proves the connection.
        self.log("Could not confirm the character screen opened - continuing")

    def _flea_check(self) -> None:
        cfg = self.cfg
        self._want_check.clear()
        if cfg.monitor_off_when_idle:
            session.monitor_on()
        self._set(State.CHECKING, "Opening the flea market", next_check_at=None)

        clicked = None
        view = None
        for _attempt in range(4):
            view = self._look()
            if view is not None:
                if view.screen is Screen.ERROR:
                    self._save_debug(view.img, view.res, "error", force=True)
                    self._fail_check("error message on screen")
                clicked = self._click_phrase(view, cfg.keywords.get("nav_flea", []))
                if clicked:
                    break
                inputs.press(inputs.VK_ESCAPE)
            self._sleep(1.5)
        if not clicked:
            if view is not None:
                self._save_debug(view.img, view.res, "no_flea_button", force=True)
            self._fail_check("flea market button not found", soft=True)
        started = self._clock()

        self._set(detail=f"Waiting up to {cfg.flea_timeout_s:g} s for offers to load")
        view = None
        while True:
            view = self._look()
            elapsed = self._clock() - started
            if view is not None:
                if view.screen is Screen.FLEA_LOADED:
                    rows = flea_rows(view.res, cfg.keywords)
                    self._fail_streak = 0
                    self._bump("checks_ok")
                    self._set(last_check_at=time.time(), last_check_ok=True,
                              last_check_note=f"OK - {rows} offers in {elapsed:.1f} s")
                    self.log(f"Flea market loaded: {rows} offers in {elapsed:.1f} s")
                    return
                if view.screen is Screen.ERROR:
                    self._save_debug(view.img, view.res, "error", force=True)
                    self._fail_check("error message on screen")
            if elapsed >= cfg.flea_timeout_s:
                break
            self._sleep(0.2)

        if view is not None:
            self._save_debug(view.img, view.res, "flea_timeout", force=True)
        self._fail_check(f"offers did not load within {cfg.flea_timeout_s:g} s")

    def _fail_check(self, why: str, soft: bool = False) -> None:
        self._bump("checks_failed")
        self._set(last_check_at=time.time(), last_check_ok=False, last_check_note=f"FAILED - {why}")
        raise _Restart(f"Flea market check failed: {why}", soft=soft)

    def _restart(self, reason: str, soft: bool = False) -> None:
        cfg = self.cfg
        self._want_restart.clear()
        self._bump("restarts")
        self._set(State.RESTARTING, reason, last_restart_reason=reason, next_check_at=None, screen="-")
        self.log(f"Restarting the game: {reason}")
        names = cfg.kill_processes
        self._reuse_launcher = soft
        if soft:
            # Close only the game; the launcher stays up (or reopens) and we click Play in it.
            names = [n for n in names if n.lower() != cfg.launcher_process.lower()]
            self.log("Closing the game only; will wait for the launcher and click Play")
        if not game.kill(names, self.log):
            self.log("Some game processes are still running; continuing anyway")
        delay = BACKOFF[min(self._fail_streak, len(BACKOFF) - 1)]
        self._fail_streak += 1
        self._set(detail=f"{reason} - relaunching in {delay} s")
        self._sleep(delay, allow_restart=False)
