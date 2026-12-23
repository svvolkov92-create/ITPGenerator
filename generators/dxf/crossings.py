"""Пересечение трубопроводов без соединения: разрыв или обвод вертикальной трубы.

Меняется только рисунок: участки, расчёт и проверки работают с целыми трубами."""
from __future__ import annotations

import math
from collections import defaultdict

from .drawing import Drawing, PolyP
from .geometry import Point, rnd

GAP = 1.8                 # половина разрыва и радиус обвода, мм
MIN_GAP = 0.8             # ближе к концу трубы или соседнему пересечению разрыв не читается


def _crossed(d: Drawing) -> dict[int, list[Point]]:
    """Полилиния трубы (по номеру) → точки, где её вертикальные отрезки пересекают горизонтальные трубы."""
    level: list[tuple[float, float, float]] = []
    for p in d.polys:
        if p.kind == "pipe":
            level += [(a[1], min(a[0], b[0]), max(a[0], b[0])) for a, b in p.segments() if a[1] == b[1]]
    nodes = {i.pl.insert for i in d.inserts if i.block == "ITP_UZEL"}
    out: dict[int, list[Point]] = defaultdict(list)
    for n, p in enumerate(d.polys):
        if p.kind != "pipe":
            continue
        for a, b in p.segments():
            if a[0] != b[0]:
                continue
            lo, hi = sorted((a[1], b[1]))
            out[n] += [(a[0], y) for y in {y for y, x0, x1 in level if lo < y < hi and x0 < a[0] < x1}
                       if (a[0], y) not in nodes]
    return out


def redraw(d: Drawing, mode: str) -> Drawing:
    """mode: gap — разрыв, arc — обвод дугой, cross — линии пересекаются без изменений."""
    if mode == "cross":
        return d
    crossed = _crossed(d)
    polys: list[PolyP] = []
    for n, p in enumerate(d.polys):
        polys += _broken(p, crossed[n], mode) if crossed.get(n) else [p]
    return Drawing(d.inserts, polys, d.texts)


def _broken(p: PolyP, points: list[Point], mode: str) -> list[PolyP]:
    parts: list[list[Point]] = []
    cur = [p.points[0]]
    for a, b in p.segments():
        s = 1 if b[1] > a[1] else -1
        ys = sorted((y for x, y in points if a[0] == b[0] == x and min(a[1], b[1]) < y < max(a[1], b[1])),
                    key=lambda y: s * y)
        stops = [a[1], *ys, b[1]]
        for k, y in enumerate(ys, 1):
            near = [abs(y - stops[k - 1]) / (2 if k > 1 else 1), abs(stops[k + 1] - y) / (2 if k < len(ys) else 1)]
            g = min(GAP, *(v - 0.3 for v in near))
            if g < MIN_GAP:
                continue
            if mode == "gap":
                parts.append([*cur, rnd((a[0], y - s * g))])
                cur = [rnd((a[0], y + s * g))]
            else:
                cur += [rnd((a[0] + g * math.sin(t * math.pi / 12), y - s * g * math.cos(t * math.pi / 12)))
                        for t in range(13)]
        cur.append(b)
    parts.append(cur)
    return [PolyP(pts, p.layer, p.kind, p.code, p.meta) for pts in parts]
