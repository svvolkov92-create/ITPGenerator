"""Габариты оборудования по каталогам мастерской: теплообменники — рама по числу пластин, насосы — L×B×H, баки —
диаметр и высота. Не подобранное оборудование получает размеры подходящей модели каталога — оценкой.
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .analysis import pump_checks
from .calcparams import Hydro, num
from .hxselect import MARK
from .hxselect import load as load_hx
from .hxselect import select as select_hx
from .pumpselect import _medium
from .pumpselect import load as load_pumps
from .pumpselect import select as select_pumps

TANKS, FITTINGS = Path("library") / "tanks.json", Path("library") / "fittings.json"


@lru_cache(maxsize=4)
def load_units(root: Path) -> list[dict]:
    """Установки поддержания давления."""
    return [s for s in json.loads((root / FITTINGS).read_text(encoding="utf-8"))["series"] if s["group"] == "upd"]


@dataclass(frozen=True)
class Gab:
    l: float                   # noqa: E741 — м: у насоса между фланцами, у теплообменника вдоль рамы
    b: float
    h: float
    model: str
    source: str
    exact: bool                # модель принята в подборе; иначе — подходящая по расчёту
    axis: float | None = None  # насос: ось патрубков от опоры, м
    mass: float | None = None


@lru_cache(maxsize=4)
def load_tanks(root: Path) -> list[dict]:
    return json.loads((root / TANKS).read_text(encoding="utf-8"))["series"]


@lru_cache(maxsize=4)
def _pump_models(root: Path) -> dict[str, tuple[dict, str]]:
    return {m["model"]: (m, f"{s['vendor']} {s['series']}: {s['dims']}")
            for s in load_pumps(root)["series"] for m in s["models"] if "dim" in m}


class Catalog:
    def __init__(self, root: Path, h: Hydro):
        self.root, self.h = root, h
        self.checks = {c.key: c for c in pump_checks(h)}

    def exchanger(self, key: str, eq: dict[str, str]) -> Gab | None:
        """Длина рамы — по числу пластин; рабочих пластин на две меньше, чем в пакете (концевые)."""
        cat, hx = load_hx(self.root), self.h.hx_of(key)
        found = {m["model"]: m for m in cat["models"]}
        name, n, area = eq.get("MARKA", ""), num(eq.get(MARK)), num(eq.get("F"))
        m = found.get(name)
        if m and not n and area:
            n = area / m["f"]
        if not name and hx:
            best = next((x for x in select_hx(hx, self.h.s, cat) if x["best"]), None)
            if best:
                m, n = found[best["model"]], best["n"]
        frame = next((r for r in (m or {}).get("frames", []) if n and n + 2 <= r[0]), None)
        if m is None or n is None or frame is None:
            return None
        return Gab(frame[1] / 1000, m["w"] / 1000, m["h"] / 1000, f"{m['model']}, пластин {n + 2:.0f}", cat["dims"],
                   bool(name), None, frame[2])

    def pump(self, key: str, eq: dict[str, str]) -> Gab | None:
        models, name = _pump_models(self.root), eq.get("MARKA", "")
        c = self.checks.get(key)
        if not name and c and c.q0 and c.h0 and c.h_net is not None:
            best = [x for x in select_pumps(c, load_pumps(self.root), *_medium(self.h, key)) if x["best"]]
            fit = min(best, key=lambda x: (x["n"], x["model"]), default=None)
            m, src = models.get(fit["model"], (None, "")) if fit else (None, "")
        else:
            m, src = models.get(name, (None, ""))
        if m is None:
            return None
        ln, b, hh = (x / 1000 for x in m["dim"])
        return Gab(ln, b, hh, m["model"], src, bool(name), m["axis"] / 1000, m.get("mass"))

    def tank(self, volume: float | None, marka: str, p: float | None = None) -> Gab | None:
        """p — давление настройки контура, МПа: без принятой марки берётся первый подходящий бак."""
        found = [(m, s) for s in load_tanks(self.root) for m in s["models"]]
        m, s = next(((m, s) for m, s in found if m["model"] == marka), (None, None))
        if m is None and volume and not marka:
            fit = [(m, s) for m, s in found if m["v"] >= volume - 1e-9 and m["pn"] >= (p or 0) - 1e-9]
            m, s = min(fit, key=lambda x: x[0]["v"], default=(None, None))
        if m is None or s is None:
            return None
        d = m["d"] / 1000
        return Gab(d, d, m["h"] / 1000, m["model"], s["source"], bool(marka), None, m.get("mass"))

    def unit(self, volume: float | None, hold: float | None, marka: str) -> tuple[Gab, Gab | None, int] | None:
        """Установка поддержания давления: блок, бак и число баков. Без марки — первая подходящая из каталога."""
        found = [(m, s) for s in load_units(self.root) for m in s["models"]]
        m, s = next(((m, s) for m, s in found if marka.startswith(m["model"])), (None, None))
        if m is None and not marka and hold is not None:
            m, s = next(((m, s) for m, s in found if m["hold"] >= hold), (None, None))
        if m is None or s is None:
            return None
        ln, b, hh = (x / 1000 for x in m.get("gab") or s["gab"])
        block = Gab(ln, b, hh, m["model"], s["source"], bool(marka), None, m.get("mass"))
        row = s.get("tanks")
        named = re.search(r"(\d+) × \S+ (\d+)$", marka)
        if not row or not (named or volume):
            return block, None, 0
        size = float(named.group(2)) if named else volume or 0.0
        one = next((t for t in row if t["v"] >= size - 0.5), row[-1])
        k = int(named.group(1)) if named else max(1, math.ceil(size / one["v"] - 1e-3))
        d = one["d"] / 1000
        tank = Gab(d, d, one["h"] / 1000, f"{s['tank']} {one['v']}", s["source"], bool(marka), None, one["mass"])
        return block, tank, k
