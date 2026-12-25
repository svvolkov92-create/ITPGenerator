"""Удобство обслуживания: с какой стороны подойти к арматуре и агрегату и куда повернуть ручку, привод и шкалу.

Человек встаёт рядом с трубой там, где пол свободен; рукоятка и привод направляются к нему или вверх, шкала — к нему.
Рост и вылет руки — допущения.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

XYZ = tuple[float, float, float]
BODY = 0.25                    # полуширина места для человека, м
HEAD = 1.8                     # высота места для человека, м
ARM = (0.4, 0.55, 0.75)        # от трубы до середины человека, м
EASY = (0.3, 1.7)              # отметки, до которых удобно дотянуться с пола, м
OPEN = 1.6                     # дальше свободное место уже ничего не добавляет, м
SIDES: tuple[XYZ, ...] = ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0))
UP: XYZ = (0, 0, 1)


@dataclass
class Place:
    """Что занято в помещении: предметы с колоннами и трубы, по осям."""
    room: Any
    solid: np.ndarray
    tubes: np.ndarray
    owner: np.ndarray = field(default_factory=lambda: np.zeros(0, int))

    def _hit(self, lo: Any, hi: Any, boxes: np.ndarray) -> np.ndarray:
        return ((boxes[:, 0] < np.asarray(hi) - 1e-6) & (boxes[:, 1] > np.asarray(lo) + 1e-6)).all(1)

    def inside(self, lo: Any, hi: Any) -> bool:
        r = self.room
        return lo[0] >= -1e-6 and lo[1] >= -1e-6 and hi[0] <= r.l + 1e-6 and hi[1] <= r.b + 1e-6 and hi[2] <= r.h + 1e-6

    def stand(self, x: float, y: float) -> float | None:
        """Можно ли встать в точке: None — нет, иначе сколько труб мешает на уровне человека."""
        lo, hi = (x - BODY, y - BODY, 0.05), (x + BODY, y + BODY, HEAD)
        if not self.inside(lo, hi) or self._hit(lo, hi, self.solid).any():
            return None
        return float(np.unique(self.owner[self._hit(lo, hi, self.tubes)]).size)

    def clear(self, lo: Any, hi: Any, own: int) -> bool:
        return self.inside(lo, hi) and not self._hit(lo, hi, self.solid).any() \
            and not (self._hit(lo, hi, self.tubes) & (self.owner != own)).any()


def place(room: Any, solids: list[tuple[XYZ, XYZ]], tubes: list[tuple[int, list[XYZ], float]]) -> Place:
    boxes, owner = [], []
    for rid, way, r in tubes:
        for a, b in zip(way, way[1:], strict=False):
            boxes.append(([min(a[k], b[k]) - r for k in range(3)], [max(a[k], b[k]) + r for k in range(3)]))
            owner.append(rid)
    return Place(room, np.array(solids, float).reshape(-1, 2, 3), np.array(boxes, float).reshape(-1, 2, 3),
                 np.array(owner, int))


def side(at: XYZ, half: float, around: Place, sides: tuple[XYZ, ...] = SIDES) -> tuple[XYZ, bool]:
    """С какой стороны подойти к точке; half — от неё до поверхности. Второе — есть ли вообще место встать."""
    best: tuple[float, XYZ, bool] | None = None
    for d in sides:
        score, ok = 9.0, False
        for arm in ARM:
            busy = around.stand(at[0] + d[0] * (half + arm), at[1] + d[1] * (half + arm))
            if busy is not None:
                far = next((n * 0.2 for n in range(1, int(OPEN / 0.2) + 1) if around.stand(
                    at[0] + d[0] * (half + arm + n * 0.2), at[1] + d[1] * (half + arm + n * 0.2)) is None), OPEN)
                score, ok = min(score, arm + busy - far), True
        if best is None or score < best[0] - 1e-6:
            best = (score, d, ok)
    assert best is not None
    return best[1], best[2]


@dataclass
class Aim:
    up: XYZ                    # куда смотрит шток, привод или рукоятка
    look: XYZ                  # откуда обслуживают: туда обращена шкала
    reach: bool                # есть место встать
    high: bool                 # с пола не дотянуться


HEIGHT = {"valve": 0.3, "rdd": 0.4, "ITP_ZADVIZHKA": 0.35, "ITP_RASHODOMER": 0.25, "ITP_KRAN_SHAR": 0.12,
          "ITP_VODOSCHETCHIK": 0.12, "ITP_KLAPAN_EM": 0.12}       # вылет над трубой, м (допущение)
HANDLED = {"ITP_KRAN_SHAR", "ITP_ZADVIZHKA", "ITP_RASHODOMER", "ITP_VODOSCHETCHIK", "ITP_FILTR", "ITP_GRYAZEVIK",
           "ITP_KLAPAN_EM"}    # то, что крутят, чистят или читают


def aim(at: XYZ, axis: int, size: float, r: float, kind: str, around: Place, own: int) -> Aim:
    """Как повернуть элемент трубы: шток вверх, если над ним свободно и до него легко достать, иначе — к человеку."""
    look, ok = side(at, r, around, SIDES if axis == 2 else SIDES[2:] if axis == 0 else SIDES[:2])
    ways = [look, *(d for d in SIDES if d != look)] if axis == 2 else \
        [UP, look] if at[2] <= EASY[1] - 0.2 else [look, UP]
    ways += [] if axis == 2 else [(-look[0], -look[1], 0)]
    tall, wide = r + HEIGHT.get(kind, 0.1), max(0.04, min(size / 2, r + 0.03))

    def free(d: XYZ) -> bool:
        if axis < 2 and d[axis]:
            return False
        ends = [(at[k] + d[k] * r * 1.1, at[k] + d[k] * tall) for k in range(3)]
        lo = [min(e) - (0 if d[k] else wide) for k, e in enumerate(ends)]
        hi = [max(e) + (0 if d[k] else wide) for k, e in enumerate(ends)]
        return around.clear(lo, hi, own)
    up = next((d for d in ways if free(d)), ways[0])
    return Aim(up, look, ok, not EASY[0] - 0.25 <= at[2] <= EASY[1] + 0.15)


def height_loss(z: float) -> float:
    """Насколько отметка неудобна, м."""
    return max(0.0, z - EASY[1]) + max(0.0, EASY[0] - z)
