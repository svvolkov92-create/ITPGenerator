"""Габариты оборудования по каталогам мастерской: теплообменники — рама по числу пластин, насосы — L×B×H, баки —
диаметр и высота. Не подобранное оборудование получает размеры подходящей модели каталога — оценкой.
"""
from __future__ import annotations

import json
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

TANKS = Path("library") / "tanks.json"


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
