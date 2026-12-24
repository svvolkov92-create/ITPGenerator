"""Арматура и опоры в помещении: что где стоит, помещается ли и не мешает ли проходам.

Длина арматуры — из каталогов library/fittings.json: принятая модель, а без неё — типичная того же DN. У клапанов
и РДД каталог длины не даёт: берётся ряд строительных длин фланцевой арматуры. По ходу воды элементы стоят в том же
порядке, что на схеме: у насоса — вплотную с его сторон, на остальных участках — на прямых отрезках трассы.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import pairwise
from pathlib import Path
from typing import Any

from .calcparams import PIPE_ID, f
from .fitselect import GROUPS
from .piping import El, Pipe

XYZ = tuple[float, float, float]
GAP = 0.05                     # между соседними элементами: сварной шов и гайки фланцев, м (допущение)
END = 0.04                     # от поворота до первого элемента, м (допущение)
FLANGED = {15: 130, 20: 150, 25: 160, 32: 180, 40: 200, 50: 230, 65: 290, 80: 310, 100: 350, 125: 400, 150: 480,
           200: 600}           # строительные длины фланцевых клапанов, мм (EN 558, ряд 1) — до паспорта
FLEX = {32: 95, 40: 95, 50: 105, 65: 115, 80: 130, 100: 135, 125: 170, 150: 180}     # резиновые вставки (допущение)
# наибольший шаг опор на горизонтальных участках, м: неизолированные, изолированные (СП 73.13330.2016, табл. 2)
SPAN = {15: (2.5, 1.5), 20: (3.0, 2.0), 25: (3.5, 2.0), 32: (4.0, 2.5), 40: (4.5, 3.0), 50: (5.0, 3.0), 65: (6.0, 4.0),
        80: (6.0, 4.0), 100: (6.0, 4.5), 125: (7.0, 5.0), 150: (8.0, 6.0)}
HANG_Z = 2.0                   # выше — подвес к перекрытию, ниже — стойка или кронштейн
WALL_NEAR = 0.45               # ближе к стене — кронштейн, м
MIN_LEG = 0.4                  # на отрезке короче опора не нужна
RHO_ISO = 100.0                # минеральная вата, кг/м³ (допущение)
PASS_H = 2.0                   # высота прохода, м (СП 510.1325800.2022, п. 7.10)


@dataclass
class Fit:
    el: El
    at: XYZ
    axis: int                  # 0 — X, 1 — Y, 2 — Z
    len: float                 # м
    cat: bool                  # длина — принятой модели
    tight: bool = False        # не поместилась: место условное


@dataclass
class Support:
    at: XYZ
    axis: int
    kind: str                  # hang — подвес, wall — кронштейн, floor — стойка
    od: float                  # с изоляцией, мм
    load: float                # кг


@dataclass
class Placed:
    fits: list[Fit] = field(default_factory=list)
    need: float = 0.0          # длина элементов, которым не хватило места, м


@lru_cache(maxsize=4)
def _sizes(root: Path) -> tuple[dict[str, float], dict[tuple[str, int], float]]:
    data = json.loads((root / "library" / "fittings.json").read_text(encoding="utf-8"))
    by_model: dict[str, float] = {}
    typical: dict[tuple[str, int], float] = {}
    for s in data["series"]:
        for m in s["models"]:
            if m.get("len"):
                by_model[m["model"]] = m["len"]
                typical.setdefault((s["group"], m["dn"]), m["len"])
    return by_model, typical


def length(root: Path, el: El, marka: str) -> tuple[float, bool]:
    """Строительная длина элемента, м, и точная ли она."""
    by_model, typical = _sizes(root)
    if marka in by_model:
        return by_model[marka] / 1000, True
    dn, group = el.dn, GROUPS.get(el.block, "")
    if el.kind in ("valve", "rdd"):
        mm = FLANGED.get(dn, 2.5 * dn + 100)
    elif group == "flex":
        mm = FLEX.get(dn, 90)
    else:
        near = min((d for g, d in typical if g == group), key=lambda d: (abs(d - dn), d), default=None)
        mm = typical[group, near] if near is not None else max(100.0, 2.5 * dn)
    return mm / 1000, False


# ---------------------------------------------------------------------- расстановка
def _legs(way: list[XYZ]) -> list[tuple[XYZ, XYZ, float]]:
    return [(a, b, math.dist(a, b)) for a, b in pairwise(way) if math.dist(a, b) > 1e-6]


def _axis(a: XYZ, b: XYZ) -> int:
    return max(range(3), key=lambda k: abs(a[k] - b[k]))


def _at(a: XYZ, b: XYZ, s: float) -> XYZ:
    t = s / math.dist(a, b)
    return tuple(round(a[k] + (b[k] - a[k]) * t, 3) for k in range(3))       # type: ignore[return-value]


Sized = tuple[El, float, bool]


def fill(way: list[XYZ], els: list[Sized], anchor: str = "") -> Placed:
    """Элементы по ходу воды на прямых отрезках. anchor: start — вплотную от начала, end — вплотную к концу."""
    out = Placed()
    if not els or len(way) < 2:
        return out
    if anchor == "end":
        back = fill(way[::-1], els[::-1], "start")
        return Placed(back.fits[::-1], back.need)
    legs = _legs(way)
    if not legs:
        return out
    a, b, size = max(legs, key=lambda x: x[2])
    total = sum(x[1] for x in els)
    if not anchor and total + GAP * (len(els) - 1) + 2 * END <= size:       # всё на самом длинном отрезке, поровну
        free, s = (size - total) / (len(els) + 1), 0.0
        for el, ln, cat in els:
            s += free + ln / 2
            out.fits.append(Fit(el, _at(a, b, s), _axis(a, b), ln, cat))
            s += ln / 2
        return out
    k, s = 0, END
    left: list[Sized] = []
    for n, (el, ln, cat) in enumerate(els):
        while k < len(legs) and s + ln > legs[k][2] - END + 1e-9:
            k, s = k + 1, END
        if k == len(legs):
            left = els[n:]
            break
        p, q, _ = legs[k]
        out.fits.append(Fit(el, _at(p, q, s + ln / 2), _axis(p, q), ln, cat))
        s += ln + GAP
    out.need = sum(x[1] + GAP for x in left)
    for n, (el, ln, cat) in enumerate(left, 1):               # места нет: показываем условно, с пометкой
        out.fits.append(Fit(el, _at(a, b, size * n / (len(left) + 1)), _axis(a, b), ln, cat, True))
    return out


def inside(way: list[XYZ], rect: tuple[float, float, float, float]) -> int | None:
    """Номер самого длинного горизонтального отрезка внутри предмета."""
    x0, y0, x1, y1 = rect
    best, out = 0.0, None
    for n, (a, b) in enumerate(pairwise(way)):
        mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        if a[2] == b[2] and x0 - 0.01 <= mid[0] <= x1 + 0.01 and y0 - 0.01 <= mid[1] <= y1 + 0.01 \
                and math.dist(a, b) > best:
            best, out = math.dist(a, b), n
    return out


def _cut(a: XYZ, b: XYZ, size: float) -> tuple[XYZ, XYZ]:
    """Фланцы насоса длиной size посередине отрезка a–b."""
    full = math.dist(a, b)
    half = min(size, full) / 2
    return _at(a, b, full / 2 - half), _at(a, b, full / 2 + half)


def place(root: Path, p: Pipe, way: list[XYZ], plan: Any, equipment: dict[str, dict[str, str]]) -> Placed:
    """Арматура участка: в узле ввода и подпитки — внутри рамы, у насоса — с двух его сторон."""
    def sized(els: list[El]) -> list[Sized]:
        return [(e, *length(root, e, equipment.get(e.key or "", {}).get("MARKA", ""))) for e in els]
    show = [e for e in p.els if e.kind in ("el", "valve", "rdd", "pump")]
    items = {i.key: i for i in plan.items if i.x is not None}
    out = Placed()

    def add(x: Placed) -> None:
        out.fits += x.fits
        out.need += x.need
    for unit in ("INLET", "MU"):
        mine = [e for e in show if (e.key or "").startswith(f"{unit}.") and e.kind != "pump"]
        n = inside(way, items[unit].rect) if unit in items and mine else None
        if n is not None:
            add(fill(way[n:n + 2], sized(mine)))
            show = [e for e in show if e not in mine]
    n = next((i for i, e in enumerate(show) if e.kind == "pump" and e.key in items), None)
    cut = inside(way, items[show[n].key or ""].rect) if n is not None else None
    if n is not None and cut is not None:
        a, b = _cut(way[cut], way[cut + 1], items[show[n].key or ""].l)
        add(fill([*way[:cut + 1], a], sized(show[:n]), "end"))
        add(fill([b, *way[cut + 1:]], sized(show[n + 1:]), "start"))
    else:
        add(fill(way, sized([e for e in show if e.kind != "pump"])))
    return out


# ---------------------------------------------------------------------- опоры
def supports(p: Pipe, way: list[XYZ], room: Any, skip: list[tuple[float, float, float, float]]) -> list[Support]:
    """Опоры горизонтальных отрезков с шагом не больше нормы; skip — рамы, в которых труба уже закреплена."""
    if not p.dn:
        return []
    iso = p.iso or 0
    span = SPAN.get(p.dn, SPAN[150])[1 if iso else 0]
    od = p.od + 2 * iso
    water = 1000 * math.pi * (PIPE_ID[p.dn] / 1000) ** 2 / 4
    wool = RHO_ISO * math.pi * ((od / 1000) ** 2 - (p.od / 1000) ** 2) / 4
    out = []
    for a, b, size in _legs(way):
        if a[2] != b[2] or size < MIN_LEG:
            continue
        n = math.ceil(size / span - 1e-9)
        for k in range(n):
            at = _at(a, b, size * (k + 0.5) / n)
            if any(x0 <= at[0] <= x1 and y0 <= at[1] <= y1 for x0, y0, x1, y1 in skip):
                continue
            near = min(at[0], at[1], room.l - at[0], room.b - at[1])
            kind = "hang" if at[2] >= HANG_Z else "wall" if near <= WALL_NEAR else "floor"
            out.append(Support(at, _axis(a, b), kind, od, (p.mass + water + wool) * size / n))
    return out


# ---------------------------------------------------------------------- трубы в проходах
def crossing(plan: Any, tubes: list[tuple[Pipe, list[XYZ]]]) -> list[dict]:
    """Чужие трубы в проходе ниже двух метров: мешают обслуживать предмет."""
    rects = {i.key: i.rect for i in plan.items if i.x is not None}
    out: dict[tuple[str, str], dict] = {}
    for z in plan.zones:
        ox0, oy0, ox1, oy1 = rects[z.key]
        x0, y0, x1, y1 = z.rect
        for p, way in tubes:
            if any(ox0 - 0.05 <= q[0] <= ox1 + 0.05 and oy0 - 0.05 <= q[1] <= oy1 + 0.05 for q in way):
                continue                                     # труба самого предмета
            r = (p.od / 2 + (p.iso or 0)) / 1000
            for a, b in pairwise(way):
                low = min(a[2], b[2]) - r
                if low >= PASS_H or max(a[0], b[0]) + r <= x0 or min(a[0], b[0]) - r >= x1 or \
                        max(a[1], b[1]) + r <= y0 or min(a[1], b[1]) - r >= y1:
                    continue
                k = (z.key, p.run.code)
                if k not in out or low < out[k]["z"]:
                    out[k] = {"key": z.key, "run": p.run.id, "z": round(low, 2),
                              "text": f"{p.run.code} DN {p.dn} в проходе у «{z.name}»: низ {f(low, 2)} м, нужно "
                                      f"не ниже {f(PASS_H, 1)} м (СП 510.1325800.2022, п. 7.10)"}
    return list(out.values())
