"""Поиск пути трубы в помещении: A* по прямоугольной сетке, занятое место — другие трубы и оборудование.

Путь есть всегда: занятая ячейка не запрещена, а дорога, поэтому в тесном месте труба пройдёт рядом с чужой.
"""
from __future__ import annotations

import heapq
from bisect import bisect_left
from collections.abc import Callable

import numpy as np

XYZ = tuple[float, float, float]
Box = tuple[XYZ, XYZ]
BEND = 0.35                    # поворот стоит как столько метров трубы
BUSY = 25.0                    # проход через занятую ячейку
SOFT = 6.0                     # через проход для людей: хуже свободного места, но лучше чужой трубы
BUSY_END = 0.6                 # то же у самых концов: к своей трубе и к своему аппарату подойти нужно
AROUND = 1.0                   # поиск — в границах концов и ещё столько метров вокруг, м


def _lines(lo: float, hi: float, step: float, own: tuple[float, float], frame: tuple[float, float]) -> list[float]:
    a, b = max(lo, min(own) - AROUND), min(hi, max(own) + AROUND)
    n0, n1 = int(np.ceil((a - frame[0]) / step - 1e-9)), int(np.floor((b - frame[0]) / step + 1e-9))
    pts = [frame[0] + k * step for k in range(n0, n1 + 1)]
    pts = [p for p in pts if min(abs(p - q) for q in own) > step * 0.45]          # без щелей рядом с концами
    return sorted({round(p, 3) for p in (*pts, *own)})


def find(a: XYZ, b: XYZ, lo: XYZ, hi: XYZ, step: float, busy: list[Box], weight: Callable[[float], float],
         zs: list[float], keep: float = 0.26, soft: list[Box] | None = None) -> list[XYZ]:
    """Ломаная от a до b вдоль осей. busy — занятые параллелепипеды, уже с зазором; weight(z) — цена метра
    горизонтальной трубы на отметке z; zs — отметки ярусов сетки; soft — нежелательные места."""
    if a == b:
        return [a, b]
    xs = _lines(lo[0], hi[0], step, (a[0], b[0]), (lo[0], hi[0]))
    ys = _lines(lo[1], hi[1], step, (a[1], b[1]), (lo[1], hi[1]))
    zz = sorted({round(z, 3) for z in zs if min(abs(z - a[2]), abs(z - b[2])) > 0.06} | {a[2], b[2]})
    nx, ny, nz = len(xs), len(ys), len(zz)
    gx, gy, gz = (np.array(v) for v in (xs, ys, zz))
    cost = np.zeros((nx, ny, nz))
    boxes = [*(soft or []), *busy]
    if boxes:
        at_lo, at_hi = (np.array([x[n] for x in boxes]) for n in (0, 1))
        cells = [np.searchsorted(g, e) for n, g in enumerate((gx, gy, gz))
                 for e in (at_lo[:, n] + 1e-6, at_hi[:, n] - 1e-6)]
        for m, (i0, i1, j0, j1, k0, k1) in enumerate(np.stack(cells, 1).tolist()):
            if i0 < i1 and j0 < j1 and k0 < k1:
                cost[i0:i1, j0:j1, k0:k1] = SOFT if m < len(boxes) - len(busy) else BUSY
    for e in (a, b):
        near = np.abs(gx - e[0])[:, None, None] + np.abs(gy - e[1])[None, :, None] + np.abs(gz - e[2])[None, None, :]
        cost[(near < keep) & (cost > 0)] = BUSY_END
    pay = cost.ravel().tolist()
    w = [weight(z) for z in zz]
    sx, sy = ny * nz, nz

    def at(p: XYZ) -> int:
        return bisect_left(xs, p[0]) * sx + bisect_left(ys, p[1]) * sy + bisect_left(zz, p[2])
    start, goal = at(a), at(b)
    low = min(w)
    # оценка остатка пути и длины шагов — сразу для всех узлов: в самом поиске остаются только сложения
    dx, dy, dz = np.abs(gx - b[0])[:, None, None], np.abs(gy - b[1])[None, :, None], np.abs(gz - b[2])[None, None, :]
    turns = (dx > 1e-6).astype(int) + (dy > 1e-6) + (dz > 1e-6)
    left = ((dx + dy) * low + dz + BEND * np.maximum(0, turns - 1)).ravel().tolist()
    far = float("inf")                                              # за край сетки хода нет
    price, step_x, step_y, step_z = np.array(w), np.diff(gx), np.diff(gy), np.diff(gz)
    ways = [np.full((nx, ny, nz), far) for _ in range(6)]
    ways[0][:-1] = price * step_x[:, None, None]
    ways[1][1:] = price * step_x[:, None, None]
    ways[2][:, :-1] = price * step_y[None, :, None]
    ways[3][:, 1:] = price * step_y[None, :, None]
    ways[4][:, :, :-1] = step_z
    ways[5][:, :, 1:] = step_z
    moves = [(way, m, ways[way].ravel().tolist()) for way, m in enumerate((sx, -sx, sy, -sy, 1, -1))]
    best = [1e18] * (nx * ny * nz * 7)
    back: dict[int, int] = {}
    s = start * 7 + 6                                               # 6 — направления ещё нет
    best[s] = 0.0
    heap: list[tuple[float, int, float]] = [(left[start], s, 0.0)]
    push, pop = heapq.heappush, heapq.heappop
    while heap:
        _, st, g = pop(heap)
        if g > best[st] + 1e-12:
            continue
        n, d = divmod(st, 7)
        if n == goal:
            return _restore(st, back, xs, ys, zz, sx, sy)
        for way, m, steps in moves:
            ln = steps[n]
            if ln == far or way == d ^ 1 and d != 6:
                continue
            m += n
            c = g + ln + pay[m] + (BEND if d != way and d != 6 else 0.0)
            t = m * 7 + way
            if c < best[t] - 1e-12:
                best[t], back[t] = c, st
                push(heap, (c + left[m], t, c))
    return [a, b]


def _ijk(n: int, sx: int, sy: int) -> tuple[int, int, int]:
    i, r = divmod(n, sx)
    j, k = divmod(r, sy)
    return i, j, k


def _restore(st: int, back: dict[int, int], xs: list[float], ys: list[float], zz: list[float], sx: int,
             sy: int) -> list[XYZ]:
    way = [st]
    while way[-1] in back:
        way.append(back[way[-1]])
    pts = [(xs[i], ys[j], zz[k]) for i, j, k in (_ijk(x // 7, sx, sy) for x in reversed(way))]
    return tidy(pts)


def tidy(pts: list[XYZ]) -> list[XYZ]:
    """Без нулевых отрезков и лишних точек на прямой."""
    out: list[XYZ] = []
    for p in pts:
        if out and out[-1] == p:
            continue
        if len(out) > 1 and any(all(out[-1][k] == out[-2][k] == p[k] for k in range(3) if k != axis)
                                for axis in range(3)):
            out[-1] = p
            continue
        out.append(p)
    return out
