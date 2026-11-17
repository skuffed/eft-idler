"""Read on-screen text with the OCR engine built into Windows."""
from __future__ import annotations

import asyncio
import re
import threading
from dataclasses import dataclass
from difflib import SequenceMatcher

from PIL import Image
from winrt.windows.globalization import Language
from winrt.windows.graphics.imaging import BitmapAlphaMode, BitmapPixelFormat, SoftwareBitmap
from winrt.windows.media.ocr import OcrEngine
from winrt.windows.storage.streams import DataWriter

_engine = None
_engine_lock = threading.Lock()


def norm(text: str) -> str:
    """Lower-case and drop everything except letters and digits."""
    return re.sub(r"[^a-z0-9]", "", text.lower())


@dataclass(frozen=True)
class Word:
    text: str
    x: float
    y: float
    w: float
    h: float


@dataclass(frozen=True)
class Line:
    text: str
    words: tuple[Word, ...]


@dataclass(frozen=True)
class Match:
    text: str
    x: float
    y: float
    w: float
    h: float
    score: float

    @property
    def center(self) -> tuple[int, int]:
        return int(self.x + self.w / 2), int(self.y + self.h / 2)

    def overlaps(self, other: "Match") -> bool:
        return not (self.x + self.w <= other.x or other.x + other.w <= self.x
                    or self.y + self.h <= other.y or other.y + other.h <= self.y)


class OcrResult:
    def __init__(self, lines: list[Line]):
        self.lines = lines
        self._norm_lines = [norm(line.text) for line in lines]

    @property
    def text(self) -> str:
        return "\n".join(line.text for line in self.lines)

    def contains(self, phrase: str) -> bool:
        p = norm(phrase)
        if not p:
            return False
        if any(p in line for line in self._norm_lines):
            return True
        return bool(self.find(phrase))

    def count(self, phrase: str) -> int:
        p = norm(phrase)
        return sum(line.count(p) for line in self._norm_lines) if p else 0

    def find(self, phrase: str, fuzzy: float = 0.84) -> list[Match]:
        """Locate a phrase. Returns non-overlapping matches, best first."""
        p = norm(phrase)
        if not p:
            return []
        max_words = len(phrase.split()) + 2
        candidates: list[Match] = []
        for line in self.lines:
            words = line.words
            for size in range(1, min(max_words, len(words)) + 1):
                for start in range(0, len(words) - size + 1):
                    chunk = words[start:start + size]
                    cand = norm("".join(w.text for w in chunk))
                    if not cand:
                        continue
                    if cand == p:
                        score = 1.0
                    elif p in cand and len(cand) <= len(p) + 3 and len(p) >= 4:
                        score = 0.95
                    elif len(p) >= 5:
                        score = SequenceMatcher(None, cand, p).ratio()
                        if score < fuzzy:
                            continue
                    else:
                        continue
                    x0 = min(w.x for w in chunk)
                    y0 = min(w.y for w in chunk)
                    x1 = max(w.x + w.w for w in chunk)
                    y1 = max(w.y + w.h for w in chunk)
                    candidates.append(Match(" ".join(w.text for w in chunk), x0, y0, x1 - x0, y1 - y0, score))
        # Prefer the best score, then the tightest box.
        candidates.sort(key=lambda m: (-m.score, m.w * m.h))
        kept: list[Match] = []
        for cand in candidates:
            if not any(cand.overlaps(k) for k in kept):
                kept.append(cand)
        return kept


def english_engine() -> OcrEngine | None:
    """An English OCR engine if Windows has an English OCR language installed, else None."""
    for lang in OcrEngine.available_recognizer_languages:
        if lang.language_tag.lower().startswith("en"):
            return OcrEngine.try_create_from_language(Language(lang.language_tag))
    return None


def reset_engine() -> None:
    """Forget the cached engine (after a language was installed)."""
    global _engine
    with _engine_lock:
        _engine = None


def _get_engine() -> OcrEngine:
    global _engine
    with _engine_lock:
        if _engine is None:
            # The game's menus are English, so prefer English OCR even on a non-English Windows.
            engine = english_engine() or OcrEngine.try_create_from_user_profile_languages()
            if engine is None:
                raise RuntimeError(
                    "Windows OCR has no language pack installed. Add English under "
                    "Settings > Time & Language > Language."
                )
            _engine = engine
        return _engine


async def _recognize(engine: OcrEngine, bitmap: SoftwareBitmap):
    return await engine.recognize_async(bitmap)


def recognize(img: Image.Image, scale: float = 2.0) -> OcrResult:
    """OCR an image. Coordinates in the result are in the original image's pixels."""
    engine = _get_engine()
    max_dim = int(OcrEngine.max_image_dimension)
    scale = max(0.25, min(scale, max_dim / max(img.width, img.height)))
    if abs(scale - 1.0) > 1e-3:
        work = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))), Image.LANCZOS)
    else:
        work = img

    data = work.convert("RGBA").tobytes("raw", "BGRA")
    writer = DataWriter()
    writer.write_bytes(data)
    bitmap = SoftwareBitmap.create_copy_from_buffer(
        writer.detach_buffer(), BitmapPixelFormat.BGRA8, work.width, work.height, BitmapAlphaMode.PREMULTIPLIED
    )
    result = asyncio.run(_recognize(engine, bitmap))

    lines: list[Line] = []
    for line in result.lines:
        words = []
        for word in line.words:
            r = word.bounding_rect
            words.append(Word(word.text, r.x / scale, r.y / scale, r.width / scale, r.height / scale))
        lines.append(Line(line.text, tuple(words)))
    return OcrResult(lines)
