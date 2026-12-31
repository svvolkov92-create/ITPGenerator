"""Выноски позиций без пересечения с УГО, трубопроводами, линиями связи и другими выносками (ТЗ 7.3.9).

Оформление по ГОСТ 2.316 и ГОСТ Р 21.101: линия-выноска начинается точкой внутри контура элемента,
номер позиции — над полкой, шрифтом на размер больше основного (3,5 мм при основном 2,5 мм).
Приборы по ГОСТ 21.208 несут позицию внутри обозначения и выноску не получают.
Первый кандидат — геометрия блока ITP_VYNOSKA; если он не помещается, выноска строится полилинией
и текстом на слое ITP_VYNOSKA с другой высотой, наклоном или стороной.
"""
from __future__ import annotations

from dataclasses import dataclass

from . import fontmetrics
from .drawing import Drawing, InsertP, PolyP, TextP
from .geometry import Placement, Point, Rect, rnd
from .manifest import Manifest

TEXT_H = 3.5      # ГОСТ 2.316: номер позиции на размер больше основного шрифта (2,5)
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


def _proper_cross(a: Point, b: Point, c: Point, d: Point) -> bool:
    """Пересечение «крестом» вдали от концов обоих отрезков (не в узле и не в изломе трубы)."""
    def orient(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    o1, o2, o3, o4 = orient(a, b, c), orient(a, b, d), orient(c, d, a), orient(c, d, b)
    if not (o1 * o2 < 0 and o3 * o4 < 0):
        return False
    den = (b[0] - a[0]) * (d[1] - c[1]) - (b[1] - a[1]) * (d[0] - c[0])
    t = ((c[0] - a[0]) * (d[1] - c[1]) - (c[1] - a[1]) * (d[0] - c[0])) / den
    x, y = a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])
    return min(abs(x - p[0]) + abs(y - p[1]) for p in (a, b)) > 1.5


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

    def collides(self, rects: list[Rect], segs: list[tuple[Point, Point]], ignore_owner=None,
                 leg_may_cross: bool = False) -> bool:
        """leg_may_cross — первый отрезок (ножка выноски) может пересечь трубопровод или линию связи под углом,
        но не касаться его и не идти вдоль (ГОСТ 2.316: пересечений — по возможности избегать)."""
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
            for n, (c, d) in enumerate(segs):
                if not _seg_cross(a, b, c, d):
                    continue
                if leg_may_cross and n == 0 and owner in ("pipe", "line") and _proper_cross(a, b, c, d):
                    continue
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


def _candidates(r: Rect, pos: str, label_inside: bool = False, tip_at: Point | None = None):
    """Порядок: короткая вертикальная выноска вверх, геометрия блока ITP_VYNOSKA, затем выше,
    вниз, наклонные и боковые варианты. Остриё — в центре элемента, внутри контура."""
    w = max(8.0, fontmetrics.current().width(pos, TEXT_H) + 4.0)
    cx, cy = round((r.x0 + r.x1) / 2, 3), round((r.y0 + r.y1) / 2, 3)
    # Точка — внутри контура (ГОСТ 2.316); если в контуре надпись, точка уходит под неё.
    tip = (cx, round(r.y0 + min(1.0, (r.y1 - r.y0) * 0.2), 3)) if label_inside else (cx, cy)
    if tip_at is not None:
        tip = (round(tip_at[0], 3), round(tip_at[1], 3))
    for h in (4, 6):
        for side in (1, -1):
            yield _make(tip, (cx, r.y1 + h), side, w, False)
    if cy + 5 > r.y1 + 1:
        yield _make(tip, (cx + 5, cy + 5), 1, 10.0, True)
    for h in (8, 11, 14, 18, 22, 27, 32, 38):
        for ky, up in ((r.y1 + h, True), (r.y0 - h, False)):
            if not up and h < 6:
                continue
            reach = abs(ky - cy)
            for dx in (0, reach, -reach, 2 * reach, -2 * reach):
                for side in ((1, -1) if dx == 0 else (1 if dx > 0 else -1,)):
                    yield _make(tip, (cx + dx, ky), side, w, False)
    for h in (4, 8, 12):
        for x, side in ((r.x1, 1), (r.x0, -1)):
            yield _make(tip, (x + side * h, cy + max(h, (r.y1 - r.y0) / 2 + 2)), side, w, False)
    for h in (6, 10, 15, 20, 26, 33, 41, 50, 60):          # вплотную к соседям, добавленным вручную: круче и дальше
        for ky in (r.y1 + h, r.y0 - h):
            for k in (0.25, 0.5, 0.75, 1.5, 3):
                for side in (1, -1):
                    yield _make(tip, (cx + side * k * abs(ky - cy), ky), side, w, False)


def _make(tip: Point, knee: Point, side: int, w: float, is_block: bool) -> Candidate:
    shelf_end = (knee[0] + side * w, knee[1])
    mid = ((knee[0] + shelf_end[0]) / 2, knee[1] + 0.8)
    tw = fontmetrics.current().width("00", TEXT_H) if is_block else w - 2.0
    trect = Rect(mid[0] - tw / 2, knee[1] + 0.3, mid[0] + tw / 2, knee[1] + 0.8 + TEXT_H)
    return Candidate(rnd(tip), rnd(knee), rnd(shelf_end), rnd(mid), trect, is_block)


def place_leaders(d: Drawing, man: Manifest, obstacles: Obstacles, warnings: list[str],
                  manual: dict[str, tuple[float, float]] | None = None) -> Drawing:
    out = Drawing()
    # Одинаковые элементы резервных веток (второй насос, второй теплообменник, ответвления подпитки)
    # номер позиции не повторяют: он указан у первой ветки (повтор допускается, но не обязателен).
    counted = [i for i in d.inserts if man.block(i.block).counted and i.attrs.get("POS")
               and not man.block(i.block).pos_inside and not i.meta.get("in_strip")]     # там позиция — рядом
    targets = [i for i in counted
               if max(i.meta.get("parallel", 1), i.meta.get("unit", 1), i.meta.get("branch", 1)) == 1]
    named = {i.attrs["POS"] for i in targets}
    for i in counted:                      # а если у ветки свой DN, то и позиция своя — ей выноска нужна
        if i.attrs["POS"] not in named:
            named.add(i.attrs["POS"])
            targets.append(i)
    targets.sort(key=lambda i: (round(man.block(i.block).world_rect(i.pl).x0, 1), -i.pl.insert[1]))
    ids: dict[int, str] = {}
    seen: dict[str, int] = {}
    for ins in targets:                    # один ключ бывает у нескольких элементов (пара кранов) — с номером
        k = str(ins.meta.get("key"))
        seen[k] = seen.get(k, 0) + 1
        ids[id(ins)] = f"leader:{k}#{seen[k]}"
    manual = manual or {}
    # сначала выноски, поставленные вручную: автоматические обходят их
    targets.sort(key=lambda i: ids[id(i)] not in manual)
    for ins in targets:
        r = man.block(ins.block).world_rect(ins.pl)
        pos = ins.attrs["POS"]
        chosen = None
        own = r.grow(0.3)
        bd = man.block(ins.block)
        label = bd.label_inside
        tip_at = ins.pl.point(bd.leader_tip) if bd.leader_tip else None
        lid = ids[id(ins)]
        if lid in manual:
            dx, dy = manual[lid]
            tip = next(_candidates(r, pos, label, tip_at)).tip
            w = max(8.0, fontmetrics.current().width(pos, TEXT_H) + 4.0)
            chosen = _make(tip, (tip[0] + dx, tip[1] + dy), 1 if dx >= 0 else -1, w, False)
        for may_cross in (False, True) if chosen is None else ():
            for c in _candidates(r, pos, label, tip_at):
                if own.overlaps(c.text_rect, 0.0) or own.hits_segment(c.knee, c.shelf_end, 0.0):
                    continue      # полка и номер — вне своего элемента
                segs = [(_trim(c.tip, c.knee), c.knee), (c.knee, c.shelf_end)]
                if not obstacles.collides([c.text_rect], segs, ignore_owner=ins, leg_may_cross=may_cross):
                    chosen = c
                    break
            if chosen:
                break
        if chosen is None:
            chosen = next(_candidates(r, pos, label, tip_at))
            warnings.append(f"выноска поз. {pos} ({ins.meta.get('key')}) не нашла свободного места")
        _emit(out, chosen, pos, ins, lid)
        obstacles.add_rect(chosen.text_rect.grow(0.4), None)
        obstacles.add_seg(chosen.tip, chosen.knee, None)
        obstacles.add_seg(chosen.knee, chosen.shelf_end, None)
    return out


def _emit(out: Drawing, c: Candidate, pos: str, ins: InsertP, lid: str) -> None:
    meta = {"kind": "leader", "id": lid, "for": ins.meta.get("key"), "pos": pos}
    if c.is_block:
        out.inserts.append(InsertP("ITP_VYNOSKA", Placement(c.tip), {"POS": pos}, meta))
        return
    out.polys.append(PolyP([c.tip, c.knee, c.shelf_end], "ITP_VYNOSKA", "leader", None, meta))
    out.polys.append(PolyP([c.tip, c.tip], "ITP_VYNOSKA", "leader_dot", None, meta))
    out.texts.append(TextP(pos, c.text_pos, TEXT_H, "BC", "ITP_VYNOSKA", meta))
