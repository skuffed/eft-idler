"""Tuning helper: capture the game (or launcher) window, OCR it and print what was read.

    python -m eft_idler.snap            game window
    python -m eft_idler.snap launcher   BSG launcher window
"""
from __future__ import annotations

import sys
import time
from datetime import datetime

from . import game, ocr, window
from .config import DEBUG_DIR, Config
from .screens import classify, flea_rows


def snapshot(target: str = "game", focus: bool = True) -> str:
    cfg = Config.load()
    process = cfg.launcher_process if target == "launcher" else cfg.game_process
    pids = game.pids(process)
    if not pids:
        return f"{process} is not running."
    hwnd = window.main_window(pids)
    if not hwnd:
        return f"{process} is running but has no visible window."
    if focus:
        window.focus(hwnd)
        time.sleep(0.3)
    if not window.is_on_top(hwnd, pids):
        return "The window is not on top (another program is drawn over it)."
    shot = window.capture(hwnd)
    if shot is None:
        return "Window is too small to capture."
    img, origin = shot

    started = time.perf_counter()
    res = ocr.recognize(img, cfg.ocr_scale)
    took = time.perf_counter() - started

    DEBUG_DIR.mkdir(exist_ok=True)
    stem = DEBUG_DIR / f"snap_{target}_{datetime.now():%H%M%S}"
    img.save(stem.with_suffix(".png"))

    out = [
        f"window '{window.title(hwnd)}' at {origin}, {img.width}x{img.height}, OCR {took:.2f}s",
        f"blank capture: {window.is_blank(img)}",
    ]
    if target == "game":
        out.append(f"screen: {classify(res, cfg.keywords, cfg.flea_min_rows).value}"
                   f"   flea rows: {flea_rows(res, cfg.keywords)}")
    out.append("--- text ---")
    for line in res.lines:
        if line.words:
            first = line.words[0]
            out.append(f"({first.x:5.0f},{first.y:5.0f})  {line.text}")
    report = "\n".join(out)
    stem.with_suffix(".txt").write_text(report, encoding="utf-8")
    return f"{report}\n--- saved {stem.with_suffix('.png')}"


if __name__ == "__main__":
    window.set_dpi_aware()
    print(snapshot(sys.argv[1] if len(sys.argv) > 1 else "game"))
