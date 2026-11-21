"""Status window (Dear PyGui, styled like stock Dear ImGui Dark)."""
from __future__ import annotations

import ctypes
import queue
import threading
import time
from ctypes import wintypes
from datetime import datetime

import dearpygui.dearpygui as dpg

from . import game, session
from .config import Config, resource_path
from .startup import trace
from .idler import Idler, State

GREEN = (90, 220, 120, 255)
AMBER = (240, 180, 60, 255)
RED = (240, 90, 90, 255)
BLUE = (66, 150, 250, 255)
PURPLE = (170, 130, 240, 255)
GREY = (128, 128, 128, 255)
WHITE = (255, 255, 255, 255)

STATE_COLORS = {
    State.STOPPED: GREY,
    State.STARTING: AMBER,
    State.LAUNCHING: AMBER,
    State.LOADING: AMBER,
    State.HIDEOUT: GREEN,
    State.CHECKING: BLUE,
    State.RESTARTING: RED,
    State.PAUSED: PURPLE,
    State.LOCKED: PURPLE,
    State.ERROR: RED,
}

VK_F8 = 0x77
WM_HOTKEY = 0x0312
MAX_LOG_LINES = 400
REFRESH_S = 0.2
VIEW_W, VIEW_H = 480, 620
TITLE_H = 20
MODES = ["Steam", "BSG Launcher"]


def fmt_duration(seconds: float | None) -> str:
    if seconds is None:
        return "-"
    seconds = max(0, int(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}h {minutes:02d}m {secs:02d}s"
    if minutes:
        return f"{minutes}m {secs:02d}s"
    return f"{secs}s"


def fmt_clock(epoch: float | None) -> str:
    return datetime.fromtimestamp(epoch).strftime("%H:%M:%S") if epoch else "-"


def _imgui_dark_theme() -> int:
    """The colours and metrics of Dear ImGui's default StyleColorsDark()."""
    accent = (66, 150, 250)
    colors = {
        dpg.mvThemeCol_Text: (255, 255, 255, 255),
        dpg.mvThemeCol_TextDisabled: (128, 128, 128, 255),
        dpg.mvThemeCol_WindowBg: (15, 15, 15, 255),
        dpg.mvThemeCol_ChildBg: (0, 0, 0, 0),
        dpg.mvThemeCol_PopupBg: (20, 20, 20, 240),
        dpg.mvThemeCol_Border: (110, 110, 128, 128),
        dpg.mvThemeCol_BorderShadow: (0, 0, 0, 0),
        dpg.mvThemeCol_FrameBg: (41, 74, 122, 138),
        dpg.mvThemeCol_FrameBgHovered: (*accent, 102),
        dpg.mvThemeCol_FrameBgActive: (*accent, 171),
        dpg.mvThemeCol_TitleBg: (10, 10, 10, 255),
        dpg.mvThemeCol_TitleBgActive: (41, 74, 122, 255),
        dpg.mvThemeCol_ScrollbarBg: (5, 5, 5, 135),
        dpg.mvThemeCol_ScrollbarGrab: (79, 79, 79, 255),
        dpg.mvThemeCol_ScrollbarGrabHovered: (105, 105, 105, 255),
        dpg.mvThemeCol_ScrollbarGrabActive: (130, 130, 130, 255),
        dpg.mvThemeCol_CheckMark: (*accent, 255),
        dpg.mvThemeCol_SliderGrab: (61, 133, 224, 255),
        dpg.mvThemeCol_SliderGrabActive: (*accent, 255),
        dpg.mvThemeCol_Button: (*accent, 102),
        dpg.mvThemeCol_ButtonHovered: (*accent, 255),
        dpg.mvThemeCol_ButtonActive: (15, 135, 250, 255),
        dpg.mvThemeCol_Header: (*accent, 79),
        dpg.mvThemeCol_HeaderHovered: (*accent, 204),
        dpg.mvThemeCol_HeaderActive: (*accent, 255),
        dpg.mvThemeCol_Separator: (110, 110, 128, 128),
        dpg.mvThemeCol_TableHeaderBg: (48, 48, 51, 255),
        dpg.mvThemeCol_TableBorderStrong: (79, 79, 89, 255),
        dpg.mvThemeCol_TableBorderLight: (59, 59, 64, 255),
        dpg.mvThemeCol_TableRowBg: (0, 0, 0, 0),
        dpg.mvThemeCol_TableRowBgAlt: (255, 255, 255, 15),
    }
    styles = {
        dpg.mvStyleVar_WindowPadding: (8, 8),
        dpg.mvStyleVar_FramePadding: (4, 3),
        dpg.mvStyleVar_ItemSpacing: (8, 4),
        dpg.mvStyleVar_ItemInnerSpacing: (4, 4),
        dpg.mvStyleVar_CellPadding: (4, 2),
        dpg.mvStyleVar_WindowRounding: (0,),
        dpg.mvStyleVar_ChildRounding: (0,),
        dpg.mvStyleVar_FrameRounding: (0,),
        dpg.mvStyleVar_GrabRounding: (0,),
        dpg.mvStyleVar_ScrollbarRounding: (9,),
        dpg.mvStyleVar_ScrollbarSize: (14,),
        dpg.mvStyleVar_WindowBorderSize: (1,),
        dpg.mvStyleVar_ChildBorderSize: (1,),
        dpg.mvStyleVar_FrameBorderSize: (0,),
    }
    with dpg.theme() as theme:
        with dpg.theme_component(dpg.mvAll):
            for key, value in colors.items():
                dpg.add_theme_color(key, value, category=dpg.mvThemeCat_Core)
            for key, value in styles.items():
                dpg.add_theme_style(key, *value, category=dpg.mvThemeCat_Core)
        with dpg.theme_component(dpg.mvButton, enabled_state=False):
            dpg.add_theme_color(dpg.mvThemeCol_Text, (128, 128, 128, 255), category=dpg.mvThemeCat_Core)
            dpg.add_theme_color(dpg.mvThemeCol_Button, (*accent, 40), category=dpg.mvThemeCat_Core)
            dpg.add_theme_color(dpg.mvThemeCol_ButtonHovered, (*accent, 40), category=dpg.mvThemeCat_Core)
            dpg.add_theme_color(dpg.mvThemeCol_ButtonActive, (*accent, 40), category=dpg.mvThemeCat_Core)
    return theme


def _directx11_problem() -> str | None:
    """Try to create a DirectX 11 device (what the window library needs). None if that works.

    If it fails, Dear PyGui would crash with no message at all, so we check first.
    """
    try:
        d3d11 = ctypes.WinDLL("d3d11")
    except OSError as exc:
        return f"d3d11.dll could not be loaded: {exc}"
    device, context = ctypes.c_void_p(), ctypes.c_void_p()
    level = ctypes.c_uint()
    for driver, name in ((1, "hardware"), (5, "software")):   # D3D_DRIVER_TYPE_HARDWARE / _WARP
        hr = d3d11.D3D11CreateDevice(None, driver, None, 0, None, 0, 7,   # 7 = D3D11_SDK_VERSION
                                     ctypes.byref(device), ctypes.byref(level), ctypes.byref(context))
        if hr >= 0:
            for obj in (context, device):  # IUnknown::Release is vtable slot 2
                if obj.value:
                    vtbl = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
                    ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtbl[2])(obj)
            trace(f"DirectX 11 OK ({name}, feature level {level.value:#x})")
            return None
    return f"D3D11CreateDevice failed with {hr & 0xFFFFFFFF:#010x}"


class App:
    ROWS = [
        ("game", "Game"),
        ("screen", "Screen seen"),
        ("next", "Next flea check"),
        ("last", "Last flea check"),
        ("checks", "Checks passed / failed"),
        ("restarts", "Game restarts"),
        ("reason", "Last restart reason"),
        ("uptime", "Running for"),
    ]

    def __init__(self, cfg: Config, autostart: bool = True):
        self.cfg = cfg
        self.idler = Idler(cfg)
        self._autostart = autostart and cfg.auto_start
        self._hotkey = threading.Event()
        self._game_info: tuple[int, float] | None = None
        self._last_proc_poll = 0.0
        self._last_refresh = 0.0
        self._log_items: list[int] = []
        self._admin = session.is_admin()
        self._power_dirty = True
        self._drag: tuple[int, int] | None = None

    # ------------------------------------------------------------------ layout

    def _build(self) -> None:
        with dpg.window(tag="main", label="EFT Idler", no_move=True, no_resize=True, no_collapse=True,
                        pos=(0, 0), width=VIEW_W, height=VIEW_H, on_close=lambda *_: dpg.stop_dearpygui()):
            dpg.add_text("Stopped", tag="state", color=GREY)
            dpg.add_text("Not running", tag="detail", color=GREY, wrap=0)
            dpg.add_separator()

            with dpg.table(header_row=False, borders_innerH=True, policy=dpg.mvTable_SizingFixedFit):
                dpg.add_table_column(width_fixed=True, init_width_or_weight=170)
                dpg.add_table_column(width_stretch=True)
                for key, label in self.ROWS:
                    with dpg.table_row():
                        dpg.add_text(label, color=GREY)
                        dpg.add_text("-", tag=f"v_{key}", wrap=0)

            dpg.add_spacer(height=2)
            with dpg.table(header_row=False, policy=dpg.mvTable_SizingStretchSame):
                for _ in range(4):
                    dpg.add_table_column()
                with dpg.table_row():
                    dpg.add_button(label="Start", tag="btn_start", width=-1, callback=self._toggle_run)
                    dpg.add_button(label="Pause (F8)", tag="btn_pause", width=-1,
                                   callback=lambda *_: self.idler.toggle_pause())
                    dpg.add_button(label="Check now", tag="btn_check", width=-1,
                                   callback=lambda *_: self.idler.request_check())
                    dpg.add_button(label="Restart game", tag="btn_restart", width=-1,
                                   callback=lambda *_: self.idler.request_restart())

            with dpg.collapsing_header(label="Settings", default_open=False):
                dpg.add_combo(MODES, label="Account type", tag="in_mode", width=160,
                              default_value=MODES[1] if self.cfg.launch_mode == "launcher" else MODES[0],
                              callback=self._apply_settings)
                dpg.add_input_text(label="BSG launcher path", tag="in_path", width=220,
                                   hint="auto-detect", default_value=self.cfg.launcher_path,
                                   callback=self._apply_settings)
                dpg.add_input_float(label="Interval (minutes)", tag="in_interval", width=110, step=1, step_fast=5,
                                    format="%.1f", min_value=0.1, min_clamped=True,
                                    default_value=self.cfg.cycle_interval_s / 60.0, callback=self._apply_settings)
                dpg.add_input_float(label="Flea timeout (seconds)", tag="in_timeout", width=110, step=1, step_fast=5,
                                    format="%.0f", min_value=1, min_clamped=True,
                                    default_value=self.cfg.flea_timeout_s, callback=self._apply_settings)
                dpg.add_checkbox(label="Keep PC awake", tag="cb_awake",
                                 default_value=self.cfg.prevent_sleep, callback=self._apply_settings)
                dpg.add_checkbox(label="Monitor off while idling", tag="cb_monitor",
                                 default_value=self.cfg.monitor_off_when_idle, callback=self._apply_settings)
                dpg.add_checkbox(label="Close game and launcher on Stop", tag="cb_closestop",
                                 default_value=self.cfg.close_on_stop, callback=self._apply_settings)
                dpg.add_checkbox(label="Always on top", tag="cb_top",
                                 default_value=self.cfg.always_on_top, callback=self._apply_settings)
                dpg.add_text("Administrator" if self._admin else "Standard user (cannot control an elevated game)",
                             color=GREY if self._admin else AMBER)

            dpg.add_separator()
            dpg.add_text("Log", color=GREY)
            dpg.add_child_window(tag="log", border=True, autosize_x=True, height=-1)

    # ------------------------------------------------------------------ actions

    def _toggle_run(self, *_args) -> None:
        if self.idler.running:
            self.idler.stop()
        else:
            self.idler.start()

    def _apply_settings(self, *_args) -> None:
        cfg = self.cfg
        cfg.cycle_interval_s = max(6.0, float(dpg.get_value("in_interval")) * 60.0)
        cfg.cycle_jitter_s = min(cfg.cycle_jitter_s, cfg.cycle_interval_s / 4)
        cfg.flea_timeout_s = max(1.0, float(dpg.get_value("in_timeout")))
        cfg.launch_mode = "launcher" if dpg.get_value("in_mode") == MODES[1] else "steam"
        cfg.launcher_path = str(dpg.get_value("in_path")).strip().strip('"')
        cfg.prevent_sleep = bool(dpg.get_value("cb_awake"))
        cfg.monitor_off_when_idle = bool(dpg.get_value("cb_monitor"))
        cfg.close_on_stop = bool(dpg.get_value("cb_closestop"))
        cfg.always_on_top = bool(dpg.get_value("cb_top"))
        self._power_dirty = True  # keep-awake must be (re)requested from the render thread
        if not cfg.monitor_off_when_idle:
            session.monitor_on()
        dpg.set_viewport_always_top(cfg.always_on_top)
        cfg.save()

    def _hotkey_loop(self) -> None:
        """Global F8 = pause / resume, so you can take the mouse back at any time."""
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        if not user32.RegisterHotKey(None, 1, 0, VK_F8):
            self.idler.log("F8 hotkey is in use by another program; use the Pause button instead")
            return
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY:
                self._hotkey.set()

    def _on_click(self, *_args) -> None:
        """Start dragging the window when the ImGui title bar is pressed (not its close button)."""
        x, y = dpg.get_mouse_pos(local=False)
        if 0 <= y <= TITLE_H and x < VIEW_W - 28:
            cursor = wintypes.POINT()
            ctypes.windll.user32.GetCursorPos(ctypes.byref(cursor))
            vx, vy = dpg.get_viewport_pos()
            self._drag = (cursor.x - vx, cursor.y - vy)

    def _drag_viewport(self) -> None:
        if self._drag is None:
            return
        if not dpg.is_mouse_button_down(0):
            self._drag = None
            return
        cursor = wintypes.POINT()
        ctypes.windll.user32.GetCursorPos(ctypes.byref(cursor))
        dpg.set_viewport_pos([cursor.x - self._drag[0], cursor.y - self._drag[1]])

    # ------------------------------------------------------------------ refresh

    def _append_log(self, line: str) -> None:
        self._log_items.append(dpg.add_text(line, parent="log", wrap=0))
        while len(self._log_items) > MAX_LOG_LINES:
            dpg.delete_item(self._log_items.pop(0))
        dpg.set_y_scroll("log", -1.0)

    def _set(self, key: str, text: str, color=WHITE) -> None:
        dpg.set_value(f"v_{key}", text)
        dpg.configure_item(f"v_{key}", color=color)

    def _refresh(self) -> None:
        if self._power_dirty:
            self._power_dirty = False
            if self.cfg.prevent_sleep:
                session.keep_awake(False)
            else:
                session.allow_sleep()

        if self._hotkey.is_set():
            self._hotkey.clear()
            self.idler.toggle_pause()

        try:
            while True:
                self._append_log(self.idler.log_queue.get_nowait())
        except queue.Empty:
            pass

        now = time.time()
        if now - self._last_proc_poll > 1.0:
            self._last_proc_poll = now
            self._game_info = game.started_at(self.cfg.game_process)

        status = self.idler.snapshot()
        running = self.idler.running
        dpg.set_value("state", status.state.value.upper())
        dpg.configure_item("state", color=STATE_COLORS[status.state])
        dpg.set_value("detail", status.detail)

        if self._game_info:
            pid, created = self._game_info
            self._set("game", f"Running - pid {pid}, up {fmt_duration(now - created)}", GREEN)
        else:
            self._set("game", "Not running", RED)
        self._set("screen", status.screen)
        if status.next_check_at:
            self._set("next", f"in {fmt_duration(status.next_check_at - now)}")
        else:
            self._set("next", "now" if status.state is State.CHECKING else "-")
        if status.last_check_ok is None:
            self._set("last", "-")
        else:
            self._set("last", f"{status.last_check_note}  (at {fmt_clock(status.last_check_at)})",
                      GREEN if status.last_check_ok else RED)
        self._set("checks", f"{status.checks_ok} / {status.checks_failed}")
        self._set("restarts", str(status.restarts))
        self._set("reason", status.last_restart_reason)
        self._set("uptime", fmt_duration(now - status.idler_started) if running and status.idler_started else "-")

        dpg.configure_item("btn_start", label="Stop" if running else "Start")
        dpg.configure_item("btn_pause", label="Resume (F8)" if self.idler.paused else "Pause (F8)", enabled=running)
        dpg.configure_item("btn_check", enabled=status.state is State.HIDEOUT)
        dpg.configure_item("btn_restart", enabled=running)

    # ------------------------------------------------------------------ run

    def run(self) -> None:
        self._power_dirty = True
        self._drag: tuple[int, int] | None = None
        trace("checking DirectX 11")
        problem = _directx11_problem()
        if problem:
            trace(f"DirectX 11 unavailable: {problem}")
            raise RuntimeError(
                "This PC could not create a DirectX 11 device, which the EFT Idler window needs.\n"
                f"({problem})\n\nUpdate the graphics driver, and run it on the PC itself rather "
                "than through a virtual machine.")
        trace("creating window")
        dpg.create_context()
        self._build()
        dpg.bind_theme(_imgui_dark_theme())
        # No Windows title bar: the ImGui window's own title bar is the top bar, and drags the window.
        icon_path = resource_path("assets/icon.ico")
        icon = str(icon_path) if icon_path.exists() else ""
        # Centre on the primary screen so it can never open off-screen on a different monitor layout.
        user32 = ctypes.windll.user32
        x = max(0, (user32.GetSystemMetrics(0) - VIEW_W) // 2)
        y = max(0, (user32.GetSystemMetrics(1) - VIEW_H) // 2)
        dpg.create_viewport(title="EFT Idler", width=VIEW_W, height=VIEW_H, x_pos=x, y_pos=y,
                            decorated=False, resizable=False, always_on_top=self.cfg.always_on_top,
                            small_icon=icon, large_icon=icon)
        with dpg.handler_registry():
            dpg.add_mouse_click_handler(button=0, callback=self._on_click)
        trace("setting up graphics (DirectX 11)")
        dpg.setup_dearpygui()
        dpg.show_viewport()
        trace(f"window shown at {x},{y}")
        first_frame = True

        threading.Thread(target=self._hotkey_loop, name="hotkey", daemon=True).start()
        start_at = time.monotonic() + 0.6 if self._autostart else None

        try:
            while dpg.is_dearpygui_running():
                now = time.monotonic()
                if start_at is not None and now >= start_at:
                    start_at = None
                    self.idler.start()
                self._drag_viewport()
                if now - self._last_refresh >= REFRESH_S:
                    self._last_refresh = now
                    self._refresh()
                dpg.render_dearpygui_frame()
                if first_frame:
                    first_frame = False
                    trace("first frame drawn - start-up complete")
        finally:
            self.idler.stop()
            session.allow_sleep()
            dpg.destroy_context()
