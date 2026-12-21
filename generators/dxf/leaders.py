"""Выноски позиций без пересечения с УГО, трубопроводами, линиями связи и другими выносками (ТЗ 7.3.9).

Первый кандидат — геометрия блока ITP_VYNOSKA (наклон 45°, полка 8 мм); если он не помещается,
выноска строится полилинией и текстом на слое ITP_VYNOSKA с другой высотой, наклоном или стороной.
"""
from __future__ import annotations

from dataclasses import dataclass

from .drawing import TEXT_W, Drawing, InsertP, PolyP, TextP
from .geometry import Placement, Point, Rect, rnd
from .manifest import Manifest

TEXT_H = 2.5
BUCKET = 20.0


def _seg_cross(a: Point, b: Point, c: Point, d: Point) -> bool:
    """Отрезки пересекаются или касаются (конец одного лежит на другом)."""
    def orient(p, q, r):
        v = (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
        return 0 if abs(v) < 1e-9 else (1 if v > 0 else -1)

    def on(p, q, r):  # r на отрезке pq (при коллинеарности)
        return (min(p[0], q[0]) - 1e-9 <= r[0] <= max(p[0], q[0]) + 1e-9
                and min(p[1], q[1]) - 1e-9 <= r[1] <= max(p[1], q[1]) + 1e-9)

    o1, o2, o3, o4 = orient(a, b, c), orient(a, b, d), orient(c, d, a), orient(c, d, b)
    if o1 * o2 < 0 and o3 * o4 < 0:
        return True
    return ((o1 == 0 and on(a, b, c)) or (o2 == 0 and on(a, b, d))
            or (o3 == 0 and on(c, d, a)) or (o4 == 0 and on(c, d, b)))


def _trim(a: Point, b: Point, t: float = 0.3) -> Point:
    """Отступ от острия выноски: оно лежит на габарите своего элемента."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = (dx * dx + dy * dy) ** 0.5 or 1.0
    return (a[0] + dx / n * t, a[1] + dy / n * t)


class Obstacles:
    """Прямоугольники и отрезки с корзинами по сетке BUCKET мм для быстрого поиска."""

    def __init__(self):
        self.rects: list[tuple[Rect, object]] = []
        self.segs: list[tuple[Point, Point, object]] = []
        self.rb: dict[tuple[int, int], list[int]] = {}
        self.sb: dict[tuple[int, int], list[int]] = {}

    @staticmethod
    def _cells(r: Rect):
        for i in range(int(r.x0 // BUCKET), int(r.x1 // BUCKET) + 1):
            for j in range(int(r.y0 // BUCKET), int(r.y1 // BUCKET) + 1):
                yield (i, j)

    def add_rect(self, r: Rect, owner=None) -> None:
        self.rects.append((r, owner))
        for c in self._cells(r):
            self.rb.setdefault(c, []).append(len(self.rects) - 1)

    def add_seg(self, a: Point, b: Point, owner=None) -> None:
        self.segs.append((a, b, owner))
        for c in self._cells(Rect.around([a, b])):
            self.sb.setdefault(c, []).append(len(self.segs) - 1)

    def collides(self, rects: list[Rect], segs: list[tuple[Point, Point]], ignore_owner=None) -> bool:
        area = rects[0]
        for r in rects[1:]:
            area = area.union(r)
        for a, b in segs:
            area = area.union(Rect.around([a, b]))
        ri: set[int] = set()
        si: set[int] = set()
        for c in self._cells(area):
            ri.update(self.rb.get(c, ()))
            si.update(self.sb.get(c, ()))
        for k in ri:
            r, owner = self.rects[k]
            if owner is not None and owner is ignore_owner:
                continue
            if any(r.overlaps(q, 0.05) for q in rects):
                return True
            if any(r.hits_segment(a, b, 0.05) for a, b in segs):
                return True
        for k in si:
            a, b, owner = self.segs[k]
            if owner is not None and owner is ignore_owner:
                continue
            if any(q.hits_segment(a, b, 0.05) for q in rects):
                return True
            if any(_seg_cross(a, b, c, d) for c, d in segs):
                return True
        return False


@dataclass
class Candidate:
    tip: Point
    knee: Point
    shelf_end: Point
    text_pos: Point
    text_rect: Rect
    is_block: bool


def _candidates(r: Rect, pos: str):
    """Порядок предпочтения: короткая вертикальная выноска над элементом, геометрия блока
    ITP_VYNOSKA, затем выше, под элементом, наклонные и боковые варианты."""
    w = max(8.0, len(pos) * TEXT_H * TEXT_W + 3.0)
    cx = round((r.x0 + r.x1) / 2, 3)
    top, bottom = ((cx, r.y1), 1), ((cx, r.y0), -1)
    for h in (4, 6):
        for side in (1, -1):
            yield _make(top[0], (cx, r.y1 + h), side, w, False)
    yield _make((cx, r.y1), (cx + 5, r.y1 + 5), 1, 8.0, True)
    for h in (8, 11, 14, 18, 22, 27, 32, 38):
        for tip, sgn in (top, bottom):
            for dx in (0, h, -h, 2 * h, -2 * h):
                for side in ((1, -1) if dx == 0 else (1 if dx > 0 else -1,)):
                    yield _make(tip, (tip[0] + dx, tip[1] + sgn * h), side, w, False)
    for h in (4, 8, 12):
        for x, side in ((r.x1, 1), (r.x0, -1)):
            tip = (x, round((r.y0 + r.y1) / 2, 3))
            yield _make(tip, (x + side * h, tip[1] + h), side, w, False)


def _make(tip: Point, knee: Point, side: int, w: float, is_block: bool) -> Candidate:
    shelf_end = (knee[0] + side * w, knee[1])
    mid = ((knee[0] + shelf_end[0]) / 2, knee[1] + 0.8)
    tw = (w - 2.0) if not is_block else 6.0
    trect = Rect(mid[0] - tw / 2, knee[1] + 0.3, mid[0] + tw / 2, knee[1] + 0.8 + TEXT_H)
    return Candidate(rnd(tip), rnd(knee), rnd(shelf_end), rnd(mid), trect, is_block)


def place_leaders(d: Drawing, man: Manifest, obstacles: Obstacles, warnings: list[str]) -> Drawing:
    out = Drawing()
    targets = [i for i in d.inserts if man.block(i.block).counted and i.attrs.get("POS")]
    targets.sort(key=lambda i: (round(man.block(i.block).world_rect(i.pl).x0, 1), -i.pl.insert[1]))
    for ins in targets:
        r = man.block(ins.block).world_rect(ins.pl)
        pos = ins.attrs["POS"]
        chosen = None
        for c in _candidates(r, pos):
            rects = [c.text_rect]
            segs = [(_trim(c.tip, c.knee), c.knee), (c.knee, c.shelf_end)]
            if not obstacles.collides(rects, segs, ignore_owner=ins):
                chosen = c
                break
        if chosen is None:
            chosen = next(c for c in _candidates(r, pos) if c.is_block)
            warnings.append(f"выноска поз. {pos} ({ins.meta.get('key')}) не нашла свободного места")
        _emit(out, chosen, pos, ins)
        obstacles.add_rect(chosen.text_rect.grow(0.4), None)
        obstacles.add_seg(chosen.tip, chosen.knee, None)
        obstacles.add_seg(chosen.knee, chosen.shelf_end, None)
    return out


def _emit(out: Drawing, c: Candidate, pos: str, ins: InsertP) -> None:
    meta = {"kind": "leader", "for": ins.meta.get("key"), "pos": pos}
    if c.is_block:
        out.inserts.append(InsertP("ITP_VYNOSKA", Placement(c.tip), {"POS": pos}, meta))
        return
    out.polys.append(PolyP([c.tip, c.knee, c.shelf_end], "ITP_VYNOSKA", "leader", None, meta))
    out.polys.append(PolyP([c.tip, c.tip], "ITP_VYNOSKA", "leader_dot", None, meta))
    out.texts.append(TextP(pos, c.text_pos, TEXT_H, "BC", "ITP_VYNOSKA", meta))
