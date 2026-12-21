"""Геометрия листа: преобразование блок → лист по соглашению ITP_UGO (ТЗ 7.2).

world = insert + R(rotation) · S(mirror) · local, где S — отражение относительно оси Y блока
(в DXF это xscale = −1). Углы — только кратные 90°, поэтому синус и косинус берутся точными
целыми, без накопления погрешности.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

Point = tuple[float, float]

_CS = {0: (1, 0), 90: (0, 1), 180: (-1, 0), 270: (0, -1)}

DIRS: dict[str, Point] = {"R": (1.0, 0.0), "L": (-1.0, 0.0), "U": (0.0, 1.0), "D": (0.0, -1.0)}


def _cs(rotation: int) -> tuple[int, int]:
    try:
        return _CS[rotation % 360]
    except KeyError as exc:
        raise ValueError(f"поворот {rotation}° не кратен 90°") from exc


def rotate(v: Point, rotation: int, mirror: bool = False) -> Point:
    x, y = v
    if mirror:
        x = -x
    c, s = _cs(rotation)
    return (x * c - y * s, x * s + y * c)


def add(a: Point, b: Point) -> Point:
    return (a[0] + b[0], a[1] + b[1])


def sub(a: Point, b: Point) -> Point:
    return (a[0] - b[0], a[1] - b[1])


def mul(v: Point, k: float) -> Point:
    return (v[0] * k, v[1] * k)


def dot(a: Point, b: Point) -> float:
    return a[0] * b[0] + a[1] * b[1]


def rnd(p: Point, nd: int = 6) -> Point:
    return (round(p[0], nd) + 0.0, round(p[1], nd) + 0.0)


def same(a: Point, b: Point, tol: float = 1e-3) -> bool:
    return abs(a[0] - b[0]) <= tol and abs(a[1] - b[1]) <= tol


def angle_of(d: Point) -> int:
    """Угол единичного орта (0/90/180/270)."""
    for name, v in DIRS.items():
        if same(v, d):
            return {"R": 0, "U": 90, "L": 180, "D": 270}[name]
    raise ValueError(f"направление {d} не ортогонально")


def snap_up(value: float, step: float) -> float:
    """Округление вверх до шага сетки (с допуском на погрешность)."""
    return math.ceil(value / step - 1e-9) * step


@dataclass(frozen=True)
class Rect:
    x0: float
    y0: float
    x1: float
    y1: float

    @staticmethod
    def around(points: list[Point]) -> Rect:
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        return Rect(min(xs), min(ys), max(xs), max(ys))

    def grow(self, d: float) -> Rect:
        return Rect(self.x0 - d, self.y0 - d, self.x1 + d, self.y1 + d)

    def shift(self, dx: float, dy: float) -> Rect:
        return Rect(self.x0 + dx, self.y0 + dy, self.x1 + dx, self.y1 + dy)

    def union(self, o: Rect) -> Rect:
        return Rect(min(self.x0, o.x0), min(self.y0, o.y0), max(self.x1, o.x1), max(self.y1, o.y1))

    def overlaps(self, o: Rect, tol: float = 0.05) -> bool:
        """Пересечение с положительной площадью (касание не считается)."""
        return (min(self.x1, o.x1) - max(self.x0, o.x0) > tol
                and min(self.y1, o.y1) - max(self.y0, o.y0) > tol)

    def hits_segment(self, a: Point, b: Point, tol: float = 0.05) -> bool:
        """Ортогональный или наклонный отрезок проходит через внутренность прямоугольника."""
        r = self.grow(-tol)
        if r.x0 >= r.x1 or r.y0 >= r.y1:
            return False
        # отсечение Лянга — Барски
        t0, t1 = 0.0, 1.0
        dx, dy = b[0] - a[0], b[1] - a[1]
        for p, q in ((-dx, a[0] - r.x0), (dx, r.x1 - a[0]), (-dy, a[1] - r.y0), (dy, r.y1 - a[1])):
            if abs(p) < 1e-12:
                if q < 0:
                    return False
                continue
            t = q / p
            if p < 0:
                t0 = max(t0, t)
            else:
                t1 = min(t1, t)
            if t0 > t1:
                return False
        return t1 - t0 > 1e-9


@dataclass(frozen=True)
class Placement:
    insert: Point
    rotation: int = 0
    mirror: bool = False

    def point(self, local: Point) -> Point:
        return rnd(add(self.insert, rotate(local, self.rotation, self.mirror)))

    def direction(self, local_dir: Point) -> Point:
        return rnd(rotate(local_dir, self.rotation, self.mirror))

    def rect(self, bbox: tuple[float, float, float, float]) -> Rect:
        x0, y0, x1, y1 = bbox
        return Rect.around([self.point((x, y)) for x in (x0, x1) for y in (y0, y1)])
