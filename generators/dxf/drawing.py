"""Промежуточное представление схемы: вставки, полилинии, тексты.

Модули строятся в собственных координатах, затем сдвигаются на лист. В DXF всё пишется одним
проходом в конце (emit.py), поэтому сборку можно переставлять и проверять без файла.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from itertools import pairwise

from . import fontmetrics
from .geometry import Placement, Point, Rect, add, same
from .manifest import Manifest


@dataclass
class InsertP:
    block: str
    pl: Placement
    attrs: dict[str, str] = field(default_factory=dict)
    meta: dict = field(default_factory=dict)

    def shifted(self, dx: float, dy: float) -> InsertP:
        pl = Placement(add(self.pl.insert, (dx, dy)), self.pl.rotation, self.pl.mirror)
        return InsertP(self.block, pl, dict(self.attrs), dict(self.meta))


@dataclass
class PolyP:
    points: list[Point]
    layer: str
    kind: str                 # pipe | impulse | signal | leader | table
    code: str | None = None   # обозначение трубопровода для kind == pipe
    meta: dict = field(default_factory=dict)

    def shifted(self, dx: float, dy: float) -> PolyP:
        return PolyP([add(p, (dx, dy)) for p in self.points], self.layer, self.kind, self.code, dict(self.meta))

    def segments(self) -> list[tuple[Point, Point]]:
        return list(pairwise(self.points))


@dataclass
class TextP:
    text: str
    pos: Point
    height: float
    align: str               # ML, MR, MC, BC, TC, BL, BR
    layer: str = "ITP_TEXT"
    meta: dict = field(default_factory=dict)

    def shifted(self, dx: float, dy: float) -> TextP:
        return TextP(self.text, add(self.pos, (dx, dy)), self.height, self.align, self.layer, dict(self.meta))

    def rect(self) -> Rect:
        w = fontmetrics.current().width(self.text, self.height)
        h = self.height
        x, y = self.pos
        hx = {"L": (0, w), "R": (-w, 0), "C": (-w / 2, w / 2)}[self.align[1]]
        vy = {"M": (-h / 2, h / 2), "B": (0, h), "T": (-h, 0)}[self.align[0]]
        if self.meta.get("rotation") == 90:
            return Rect(x - vy[1], y + hx[0], x - vy[0], y + hx[1])
        return Rect(x + hx[0], y + vy[0], x + hx[1], y + vy[1])


def simplify(points: list[Point]) -> list[Point]:
    """Убирает повторы и промежуточные точки на прямой."""
    pts: list[Point] = []
    for p in points:
        if pts and same(p, pts[-1]):
            continue
        if len(pts) >= 2:
            a, b = pts[-2], pts[-1]
            cross = (b[0] - a[0]) * (p[1] - b[1]) - (b[1] - a[1]) * (p[0] - b[0])
            if abs(cross) < 1e-9 and ((b[0] - a[0]) * (p[0] - b[0]) + (b[1] - a[1]) * (p[1] - b[1])) >= 0:
                pts[-1] = p
                continue
        pts.append(p)
    return pts


@dataclass
class Drawing:
    inserts: list[InsertP] = field(default_factory=list)
    polys: list[PolyP] = field(default_factory=list)
    texts: list[TextP] = field(default_factory=list)

    def extend(self, other: Drawing) -> None:
        self.inserts += other.inserts
        self.polys += other.polys
        self.texts += other.texts

    def shifted(self, dx: float, dy: float) -> Drawing:
        return Drawing([i.shifted(dx, dy) for i in self.inserts],
                       [p.shifted(dx, dy) for p in self.polys],
                       [t.shifted(dx, dy) for t in self.texts])

    def bounds(self, man: Manifest) -> Rect:
        rects = [man.block(i.block).world_rect(i.pl) for i in self.inserts]
        rects += [Rect.around(p.points) for p in self.polys]
        rects += [t.rect() for t in self.texts]
        if not rects:
            return Rect(0, 0, 0, 0)
        r = rects[0]
        for o in rects[1:]:
            r = r.union(o)
        return r
