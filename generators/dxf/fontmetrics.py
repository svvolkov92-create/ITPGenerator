"""Метрики чертёжного шрифта (library/fonts): ширина надписей и знаки, которых в шрифте нет.

Высота текста в CAD для TrueType-шрифта соответствует высоте прописной буквы, поэтому ширина
знака считается в долях высоты прописной «Н».
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

FALLBACK_W = 0.72
# Чего нет в GOST type B (АСКОН): если файла шрифта на машине нет, считаем по нему.
KNOWN_MISSING = frozenset("°–—−‑×…τΔθ")
# Знаки, на месте которых в GOST type B стоят буквы из кодировки cp1251 (× → «Ч», ° → «є»): заменяются всегда.
FORCE = {"×": "x"}
# в таблице шрифта мастерской на этих местах стоят буквы кириллицы (кодировка 1251): «³» печатается как «і»
WRONG_GLYPH = {"³", "²", "¹"}
REPLACE = {"–": "-", "—": "-", "−": "-", "‑": "-", "×": "x", "…": "..."}


class FontMetrics:
    def __init__(self, path: Path | None):
        self.path = path
        self.cmap: dict[int, str] = {}
        self.adv: dict[int, float] = {}
        if path and path.exists():
            from fontTools.ttLib import TTFont
            f = TTFont(str(path), lazy=True)
            self.cmap = f.getBestCmap()
            hmtx = f["hmtx"]
            glyf = f["glyf"] if "glyf" in f else None
            cap = None
            if glyf is not None and 0x41D in self.cmap:          # «Н»
                g = glyf[self.cmap[0x41D]]
                cap = getattr(g, "yMax", None)
            cap = cap or f["hhea"].ascent * 0.72
            self.adv = {c: hmtx[g][0] / cap for c, g in self.cmap.items()}

    def has(self, ch: str) -> bool:
        if ch in WRONG_GLYPH:
            return False
        return ord(ch) in self.cmap if self.cmap else ch not in KNOWN_MISSING

    def width(self, text: str, height: float) -> float:
        if not self.adv:
            return max(len(text), 1) * height * FALLBACK_W
        avg = sum(self.adv.values()) / len(self.adv)
        return sum(self.adv.get(ord(c), avg) for c in text) * height

    def clean(self, text: str) -> str:
        """Замена знаков, которых нет в шрифте, на равнозначные из шрифта (тире → дефис)."""
        return "".join(FORCE.get(c) or (REPLACE.get(c, c) if not self.has(c) else c) for c in text)

    def missing(self, text: str) -> set[str]:
        return {c for c in text if not self.has(c) and not c.isspace()}


@lru_cache(maxsize=4)
def metrics(path: str | None) -> FontMetrics:
    return FontMetrics(Path(path) if path else None)


_current: FontMetrics = FontMetrics(None)


def use(path: Path | None) -> FontMetrics:
    global _current
    _current = metrics(str(path) if path else None)
    return _current


def current() -> FontMetrics:
    return _current
