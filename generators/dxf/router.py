"""Ортогональная трассировка импульсных и сигнальных линий (ТЗ 7.3.6) по сетке 1 мм.

A* по состояниям (клетка, направление) со штрафом за поворот. Запрещено: заходить в габариты
УГО и текстов, идти вдоль трубопровода, пересекать трубопровод в узле или изломе.
Пересечение трубопровода под прямым углом разрешено со штрафом. Сигнальные линии могут
сливаться в общий жгут к контроллеру — так их и рисуют на схемах.
"""
from __future__ import annotations

import heapq
import math
from itertools import pairwise

import numpy as np

from .geometry import Point, Rect, rnd

BLOCK, PH, PV, PEND, SH, SV, NEAR = 1, 2, 4, 8, 16, 32, 64
DIRV = ((1, 0), (0, 1), (-1, 0), (0, -1))


class RouteError(Exception):
    pass


class Grid:
    def __init__(self, area: Rect, step: float = 1.0):
        self.step = step
        self.x0 = math.floor(area.x0) - 4
        self.y0 = math.floor(area.y0) - 4
        self.nx = int(math.ceil((area.x1 - self.x0) / step)) + 8
        self.ny = int(math.ceil((area.y1 - self.y0) / step)) + 8
        self.f = np.zeros((self.nx, self.ny), dtype=np.uint8)
        self.code_cells: dict[str, set[tuple[int, int]]] = {}

    def ij(self, p: Point) -> tuple[int, int]:
        return (int(round((p[0] - self.x0) / self.step)), int(round((p[1] - self.y0) / self.step)))

    def xy(self, i: int, j: int) -> Point:
        return rnd((self.x0 + i * self.step, self.y0 + j * self.step))

    def inside(self, i: int, j: int) -> bool:
        return 0 <= i < self.nx and 0 <= j < self.ny

    def block_rect(self, r: Rect, grow: float = 0.6) -> None:
        r = r.grow(grow)
        i0 = max(int(math.ceil((r.x0 - self.x0) / self.step)), 0)
        i1 = min(int(math.floor((r.x1 - self.x0) / self.step)), self.nx - 1)
        j0 = max(int(math.ceil((r.y0 - self.y0) / self.step)), 0)
        j1 = min(int(math.floor((r.y1 - self.y0) / self.step)), self.ny - 1)
        if i0 <= i1 and j0 <= j1:
            self.f[i0:i1 + 1, j0:j1 + 1] |= BLOCK

    def mark_line(self, pts: list[Point], kind: str, code: str | None = None) -> None:
        hflag, vflag = (PH, PV) if kind == "pipe" else (SH, SV)
        cells = self.code_cells.setdefault(code, set()) if code else None
        for a, b in pairwise(pts):
            (ia, ja), (ib, jb) = self.ij(a), self.ij(b)
            if ja == jb:
                for i in range(min(ia, ib), max(ia, ib) + 1):
                    if self.inside(i, ja):
                        self.f[i, ja] |= hflag
                        if cells is not None:
                            cells.add((i, ja))
            elif ia == ib:
                for j in range(min(ja, jb), max(ja, jb) + 1):
                    if self.inside(ia, j):
                        self.f[ia, j] |= vflag
                        if cells is not None:
                            cells.add((ia, j))
            else:  # наклонные отрезки (выноски) — грубо блокируем рамкой
                self.block_rect(Rect.around([a, b]), 0.0)
        if kind == "pipe":
            for p in (pts[0], pts[-1], *pts[1:-1]):
                self.mark_point(p)
            self._halo(pts)

    def _halo(self, pts: list[Point], width: int = 3) -> None:
        """Полоса вдоль трубопровода: идти по ней параллельно трубе дорого (линии не липнут к трубам)."""
        for a, b in pairwise(pts):
            (ia, ja), (ib, jb) = self.ij(a), self.ij(b)
            if ja == jb:
                i0, i1 = sorted((ia, ib))
                j0, j1 = ja - width, ja + width
            elif ia == ib:
                j0, j1 = sorted((ja, jb))
                i0, i1 = ia - width, ia + width
            else:
                continue
            i0, j0 = max(i0, 0), max(j0, 0)
            i1, j1 = min(i1, self.nx - 1), min(j1, self.ny - 1)
            if i0 <= i1 and j0 <= j1:
                self.f[i0:i1 + 1, j0:j1 + 1] |= NEAR

    def mark_point(self, p: Point) -> None:
        i, j = self.ij(p)
        if self.inside(i, j):
            self.f[i, j] |= PEND

    # ------------------------------------------------------------------ поиск
    def route(self, start: Point, start_dir: Point, goal, window: Rect, heuristic=None,
              bend: float = 10.0, cross: float = 4.0, weight: float = 1.4,
              near: float = 1.5) -> list[Point]:
        """start — первая клетка вне устройства; goal(i, j, d) → True для целевой клетки.

        Взвешенный A*: weight = 1,4 ускоряет поиск в 7 раз при той же длине трасс и числе изломов
        (замер на примере из 2 контуров: 0,2 с против 1,5 с при weight = 1,2).
        Флаги окна копируются в списки Python: индексация numpy в цикле в разы медленнее.
        """
        si, sj = self.ij(start)
        d0 = DIRV.index((int(start_dir[0]), int(start_dir[1])))
        wi0, wj0 = self.ij((window.x0, window.y0))
        wi1, wj1 = self.ij((window.x1, window.y1))
        wi0, wj0 = max(min(wi0, si), 0), max(min(wj0, sj), 0)
        wi1, wj1 = min(max(wi1, si), self.nx - 1), min(max(wj1, sj), self.ny - 1)
        W, H = wi1 - wi0 + 1, wj1 - wj0 + 1
        fw = self.f[wi0:wi1 + 1, wj0:wj1 + 1].tolist()
        h = heuristic or (lambda i, j: 0.0)
        inf = math.inf
        best = [inf] * (W * H * 4)
        prev: dict[int, int] = {}

        def key(i, j, d):
            return ((i - wi0) * H + (j - wj0)) * 4 + d

        k0 = key(si, sj, d0)
        best[k0] = 0.0
        heap = [(weight * h(si, sj), 0.0, si, sj, d0)]
        while heap:
            _, g, i, j, d = heapq.heappop(heap)
            k = key(i, j, d)
            if g > best[k]:
                continue
            if goal(i, j, d):
                path = []
                while True:
                    path.append(self.xy(i, j))
                    if k == k0:
                        break
                    k = prev[k]
                    d = k % 4
                    cell = k // 4
                    i, j = cell // H + wi0, cell % H + wj0
                return list(reversed(path))
            back = (d + 2) % 4
            for nd in range(4):
                if nd == back:
                    continue
                di, dj = DIRV[nd]
                ni, nj = i + di, j + dj
                if not (wi0 <= ni <= wi1 and wj0 <= nj <= wj1):
                    continue
                c = fw[ni - wi0][nj - wj0]
                cost = 1.0 if nd == d else 1.0 + bend
                if c and not goal(ni, nj, nd):
                    if c & (BLOCK | PEND):
                        continue
                    if dj == 0:
                        if c & PH:
                            continue
                        if c & PV:
                            cost += cross
                        elif c & NEAR:
                            cost += near
                        if c & SV:
                            cost += 1.0
                    else:
                        if c & PV:
                            continue
                        if c & PH:
                            cost += cross
                        elif c & NEAR:
                            cost += near
                        if c & SH:
                            cost += 1.0
                ng = g + cost
                nk = key(ni, nj, nd)
                if ng < best[nk]:
                    best[nk] = ng
                    prev[nk] = k
                    heapq.heappush(heap, (ng + weight * h(ni, nj), ng, ni, nj, nd))
        raise RouteError("трасса не найдена")


def stub_out(p: Point, d: Point, min_len: float = 1.0) -> Point:
    """Ближайшая точка сетки 1 мм по направлению порта не ближе min_len."""
    x, y = p
    if d[0]:
        x = math.floor(x + min_len) if d[0] > 0 else math.ceil(x - min_len)
        x = x if (x - p[0]) * d[0] >= min_len - 1e-9 else x + d[0]
    if d[1]:
        y = math.floor(y + min_len) if d[1] > 0 else math.ceil(y - min_len)
        y = y if (y - p[1]) * d[1] >= min_len - 1e-9 else y + d[1]
    return (float(x), float(y))
