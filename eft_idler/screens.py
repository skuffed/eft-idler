"""Work out which game screen is showing from the text on it."""
from __future__ import annotations

from enum import Enum

from .ocr import OcrResult


class Screen(str, Enum):
    UNKNOWN = "unknown"            # loading screens, splash, anything unrecognised
    ERROR = "error"                # a connection / backend error is showing
    MAIN_MENU = "main menu"
    HIDEOUT = "hideout"
    FLEA_LOADING = "flea market (loading)"
    FLEA_LOADED = "flea market (offers loaded)"
    MENU = "menu"                  # some other screen that has the bottom bar

    @property
    def in_menus(self) -> bool:
        return self in (Screen.MAIN_MENU, Screen.HIDEOUT, Screen.FLEA_LOADING, Screen.FLEA_LOADED, Screen.MENU)


def _any(res: OcrResult, phrases: list[str]) -> bool:
    return any(res.contains(p) for p in phrases)


def _all(res: OcrResult, phrases: list[str]) -> bool:
    return bool(phrases) and all(res.contains(p) for p in phrases)


def matched(res: OcrResult, kw: dict[str, list[str]]) -> str:
    """Which configured phrases are visible, for the log (helps tune keywords)."""
    parts = []
    for group in ("error", "flea_screen", "main_menu", "menu_bar", "hideout"):
        hits = [p for p in kw.get(group, []) if res.contains(p)]
        if hits:
            parts.append(f"{group}: {', '.join(hits)}")
    return "; ".join(parts) or "nothing recognised"


def flea_rows(res: OcrResult, kw: dict[str, list[str]]) -> int:
    return max((res.count(p) for p in kw.get("flea_loaded", [])), default=0)


def classify(res: OcrResult, kw: dict[str, list[str]], flea_min_rows: int = 1) -> Screen:
    if _any(res, kw.get("error", [])):
        return Screen.ERROR
    if _any(res, kw.get("flea_screen", [])):
        return Screen.FLEA_LOADED if flea_rows(res, kw) >= flea_min_rows else Screen.FLEA_LOADING
    if _all(res, kw.get("main_menu", [])):
        return Screen.MAIN_MENU
    if _any(res, kw.get("hideout", [])):
        return Screen.HIDEOUT
    if _any(res, kw.get("menu_bar", [])):
        return Screen.MENU
    return Screen.UNKNOWN
