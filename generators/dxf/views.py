"""Разрезы помещения ИТП и схема трубопроводов в аксонометрии — из той же сцены, что 3D-вид.

Разрез — прямоугольная проекция: предметы закрывают то, что за ними; где трубы пересекаются на виде, дальняя
прерывается. Аксонометрия — фронтальная изометрия (ГОСТ 2.317): X и Z без искажения, Y под 45°, тоже без искажения.
Трубы — одной линией с обозначением, DN и отметкой оси (ГОСТ 21.606-2016, пп. 7.6, 8.4).
"""
from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from itertools import pairwise
from typing import Any

from . import fontmetrics
from .drawing import Drawing, PolyP, TextP
from .geometry import Rect

XYZ = tuple[float, float, float]
XY = tuple[float, float]
MAIN, THIN, TXT = "ITP_FORMAT", "ITP_FORMAT_THIN", "ITP_TEXT"
BREAK = 1.2                    # полуразрыв дальней трубы, мм листа
MIN_SEG = 0.6                  # короче на листе не рисуем, мм
FRAMES = ("inlet", "makeup", "upd")   # рамы: сквозь них видно
SHELF = 26.0                   # полка отметки, мм
OFF = 2.1                      # ось надписи от оси трубы, мм
C45 = math.sqrt(0.5)


def level(z: float) -> str:
    """Отметка, м: «+2,400», «0,000»."""
    s = f"{abs(z):.3f}".replace(".", ",")
    return s if abs(z) < 5e-4 else ("+" if z > 0 else "−") + s


@dataclass
class Seg:
    """Отрезок трубы на виде: точки листа и глубина (больше — дальше от зрителя)."""
    a: XY
    b: XY
    da: float
    db: float
    tube: dict[str, Any]
    z: float | None            # отметка оси горизонтальной трубы
    cuts: list[tuple[float, float]] = field(default_factory=list)       # невидимые доли, 0…1

    @property
    def size(self) -> float:
        return math.dist(self.a, self.b)

    def at(self, t: float) -> XY:
        return self.a[0] + (self.b[0] - self.a[0]) * t, self.a[1] + (self.b[1] - self.a[1]) * t

    def shown(self) -> list[tuple[float, float]]:
        out, pos = [], 0.0
        for lo, hi in sorted(self.cuts):
            if lo > pos:
                out.append((pos, lo))
            pos = max(pos, hi)
        if pos < 1:
            out.append((pos, 1.0))
        return [(s, e) for s, e in out if (e - s) * self.size >= MIN_SEG]


@dataclass
class View:
    d: Drawing
    busy: list[Rect] = field(default_factory=list)

    def line(self, pts: list[XY], layer: str = THIN) -> None:
        self.d.polys.append(PolyP([(round(x, 3), round(y, 3)) for x, y in pts], layer, "plan"))

    def text(self, s: str, x: float, y: float, h: float = 2.5, align: str = "MC", rot: int = 0) -> TextP:
        t = TextP(s, (round(x, 3), round(y, 3)), h, align, TXT, {"kind": "plan", "rotation": rot})
        self.d.texts.append(t)
        return t

    def free(self, s: str, spots: list[tuple[float, float, int]], h: float = 2.5) -> bool:
        """Надпись на первом свободном месте; нет места — не ставится."""
        for x, y, rot in spots:
            t = TextP(s, (x, y), h, "MC", TXT, {"rotation": rot})
            r = t.rect().grow(0.4)
            if not any(r.overlaps(q, 0.0) for q in self.busy):
                self.busy.append(r)
                self.text(s, x, y, h, "MC", rot)
                return True
        return False


# ---------------------------------------------------------------------- трубы на виде
def _hide_crossed(segs: list[Seg]) -> None:
    """Где две трубы пересекаются на виде, дальняя прерывается."""
    for i, p in enumerate(segs):
        for q in segs[i + 1:]:
            if p.tube is q.tube:
                continue
            hit = _meet(p, q)
            if hit is None:
                continue
            t, u = hit
            near, far = p.da + (p.db - p.da) * t, q.da + (q.db - q.da) * u
            if abs(near - far) < 0.03:                      # тройник, а не пересечение
                continue
            s, k = (q, u) if far > near else (p, t)
            w = BREAK / s.size
            s.cuts.append((max(0.0, k - w), min(1.0, k + w)))


def _meet(p: Seg, q: Seg) -> tuple[float, float] | None:
    ax, ay = p.b[0] - p.a[0], p.b[1] - p.a[1]
    bx, by = q.b[0] - q.a[0], q.b[1] - q.a[1]
    det = ax * by - ay * bx
    if abs(det) < 1e-9 or p.size < MIN_SEG or q.size < MIN_SEG:
        return None
    cx, cy = q.a[0] - p.a[0], q.a[1] - p.a[1]
    t, u = (cx * by - cy * bx) / det, (cx * ay - cy * ax) / det
    e1, e2 = 0.3 / p.size, 0.3 / q.size
    return (t, u) if e1 < t < 1 - e1 and e2 < u < 1 - e2 else None


def _pipes(v: View, segs: list[Seg], layer: Callable[[str], str]) -> None:
    for s in segs:
        for lo, hi in s.shown():
            v.d.polys.append(PolyP([tuple(round(c, 3) for c in s.at(t)) for t in (lo, hi)],    # type: ignore[misc]
                                   layer(s.tube["code"]), "plan"))


def _occupied(segs: list[Seg]) -> list[Rect]:
    """Места, занятые трубами: наклонная — цепочкой коротких прямоугольников."""
    out = []
    for s in segs:
        straight = abs(s.a[1] - s.b[1]) < 1e-6 or abs(s.a[0] - s.b[0]) < 1e-6
        for lo, hi in s.shown():
            n = 1 if straight else max(1, math.ceil((hi - lo) * s.size / 3))
            for i in range(n):
                p, q = (s.at(lo + (hi - lo) * j / n) for j in (i, i + 1))
                out.append(Rect.around([p, q]).grow(0.3))
    return out


def _labels(v: View, segs: list[Seg], levels: bool) -> None:
    """Обозначение и DN — вдоль самого длинного видимого отрезка каждой трубы одного DN."""
    best: dict[tuple, list[tuple[float, Seg, float, float]]] = {}
    for s in segs:
        if s.tube["spare"]:
            continue
        for lo, hi in s.shown():
            key = (s.tube["code"], s.tube["dn"], s.z if levels else None)
            best.setdefault(key, []).append(((hi - lo) * s.size, s, lo, hi))
    fm = fontmetrics.current()
    for (code, dn, z), found in sorted(best.items(), key=lambda x: -max(y[0] for y in x[1])):
        if levels and z is None:
            continue
        name = f"{code} DN {dn}" + (f"; {level(z)}" if levels and z is not None else "")
        w = fm.width(name, 2.5)
        for size, s, lo, hi in sorted(found, key=lambda x: -x[0])[:6]:
            flat, up = abs(s.a[1] - s.b[1]) < 1e-6, abs(s.a[0] - s.b[0]) < 1e-6
            if not (flat or up) or size < w + 1:
                continue
            places = []
            for share in (0.5, 0.25, 0.75):
                run = (hi - lo) * s.size - w
                t = lo + (w / 2 + run * share) / s.size
                x, y = s.at(t)
                places += [(x, y + OFF, 0), (x, y - OFF, 0)] if flat else [(x - OFF, y, 90), (x + OFF, y, 90)]
            if v.free(name, places):
                break


def _symbol(v: View, f: dict[str, Any], c: XY, u: XY, k: float) -> None:
    """Арматура условным знаком: запорная и клапаны — «бантик», фильтр — ромб, остальное — прямоугольник."""
    half = max(f["len"] * k / 2, 1.2)
    side = max(f["od"] / 1000 * k * 0.75, 0.9)
    n = (-u[1], u[0])
    dx, dy = (abs(u[0]) * half + abs(n[0]) * side, abs(u[1]) * half + abs(n[1]) * side)
    v.busy.append(Rect(c[0] - dx, c[1] - dy, c[0] + dx, c[1] + dy).grow(0.3))

    def p(a: float, b: float) -> XY:
        return c[0] + u[0] * a + n[0] * b, c[1] + u[1] * a + n[1] * b
    if f["block"] in ("ITP_KRAN_SHAR", "ITP_ZADVIZHKA", "ITP_KLAPAN_OBR", "ITP_KLAPAN_REG_M", "ITP_KLAPAN_3H_M",
                      "ITP_KLAPAN_EM", "ITP_RDD"):
        v.line([p(-half, -side), p(half, side), p(half, -side), p(-half, side), p(-half, -side)], MAIN)
    elif f["block"] == "ITP_FILTR":
        v.line([p(-half, 0), p(0, side), p(half, 0), p(0, -side), p(-half, 0)], MAIN)
    else:
        v.line([p(-half, -side), p(half, -side), p(half, side), p(-half, side), p(-half, -side)], MAIN)


# ---------------------------------------------------------------------- разрезы
@dataclass
class Cut:
    """Секущая плоскость: axis 1 — вдоль X (y = at), axis 0 — вдоль Y (x = at); sign — куда смотрим."""
    name: str
    axis: int
    at: float
    sign: int

    def width(self, room: Any) -> float:
        return room.l if self.axis else room.b

    def flat(self, p: XYZ, room: Any) -> tuple[float, float, float]:
        """Точка → (вправо, вверх, глубина), м."""
        across, wide = (p[0], room.l) if self.axis else (p[1], room.b)
        # лицом к северу запад слева; к югу — справа; лицом к западу юг слева; к востоку — справа
        right = across if (self.sign > 0) == bool(self.axis) else wide - across
        return right, p[2], (p[self.axis] - self.at) * self.sign


def cuts(plan: Any) -> list[Cut]:
    """Плоскости — по проходам: чтобы не резать оборудование, ближе к середине."""
    room, rects = plan.room, [i.rect for i in plan.items if i.x is not None]

    def best(axis: int) -> float:
        size = room.b if axis else room.l
        n = max(1, int(size / 0.05) - 1)
        grid = [size * (k + 1) / (n + 1) for k in range(n)]
        return round(min(grid, key=lambda c: (sum(r[axis] - 0.05 < c < r[axis + 2] + 0.05 for r in rects),
                                              abs(c - size / 2))), 2)
    def seen(c: Cut) -> bool:
        """За плоскостью есть что показать, кроме щита на стене."""
        return any((r[c.axis + (2 if c.sign > 0 else 0)] - c.at) * c.sign > 0.05 for r in shown)
    shown = [i.rect for i in plan.items if i.x is not None and i.kind != "panel"]
    y, x = best(1), best(0)
    side = 1 if room.inlet.wall == "E" else -1
    made = [Cut("", 1, y, 1), Cut("", 1, y, -1), Cut("", 0, x, side)]
    if not seen(made[2]):
        made[2] = Cut("", 0, x, -side)
    return [Cut(str(n), c.axis, c.at, c.sign) for n, c in enumerate((c for c in made if seen(c)), 1)]


def _clip(p: XYZ, q: XYZ, cut: Cut) -> tuple[XYZ, XYZ] | None:
    """Часть отрезка за секущей плоскостью."""
    a, b = (p[cut.axis] - cut.at) * cut.sign, (q[cut.axis] - cut.at) * cut.sign
    if a < 0 and b < 0:
        return None
    if a >= 0 and b >= 0:
        return p, q
    t = a / (a - b)
    m: XYZ = tuple(p[k] + (q[k] - p[k]) * t for k in range(3))       # type: ignore[assignment]
    return (p, m) if a >= 0 else (m, q)


def _covered(a: XY, b: XY, r: Rect) -> tuple[float, float] | None:
    """Доля отрезка внутри прямоугольника."""
    lo, hi = 0.0, 1.0
    for k, (r0, r1) in enumerate(((r.x0, r.x1), (r.y0, r.y1))):
        d = b[k] - a[k]
        if abs(d) < 1e-9:
            if not r0 < a[k] < r1:
                return None
            continue
        t0, t1 = sorted(((r0 - a[k]) / d, (r1 - a[k]) / d))
        lo, hi = max(lo, t0), min(hi, t1)
    return (lo, hi) if hi - lo > 1e-6 else None


def section(plan: Any, scene: dict[str, Any], cut: Cut, scale: int, layer: Callable[[str], str]) -> Drawing:
    """Разрез; начало координат — пол у левой стены вида."""
    k, room = 1000 / scale, plan.room
    v = View(Drawing())
    W, H = cut.width(room) * k, room.h * k

    def P(p: XYZ) -> tuple[XY, float]:
        x, y, d = cut.flat(p, room)
        return (x * k, y * k), d
    wall = 0.25 * k
    v.line([(-wall, 0), (W + wall, 0)], MAIN)
    v.line([(-wall, H), (W + wall, H)], MAIN)
    for x in (0.0, W):
        v.line([(x, 0), (x, H)], MAIN)
        v.line([(x + (wall if x else -wall), 0), (x + (wall if x else -wall), H)])
    # предметы за плоскостью: ближние закрывают дальние
    boxes: list[tuple[float, Rect, dict[str, Any], str]] = []
    for num, it in enumerate(scene["items"], 1):
        w, b = (it["b"], it["l"]) if it["rot"] else (it["l"], it["b"])
        z0 = it["z"] if it["kind"] == "panel" else 0.0
        z1 = it["z"] + it["h"]
        (p0, d0), (p1, d1) = P((it["x"], it["y"], z0)), P((it["x"] + w, it["y"] + b, z1))
        if max(d0, d1) <= 0.01:
            continue
        r = Rect(min(p0[0], p1[0]), min(p0[1], p1[1]), max(p0[0], p1[0]), max(p0[1], p1[1]))
        boxes.append((max(0.0, min(d0, d1)), r, it, str(num)))
    boxes.sort(key=lambda x: x[0])
    solid = [(d, r) for d, r, it, _ in boxes if it["kind"] not in FRAMES]
    for d, r, it, n in boxes:
        front = [q for e, q in solid if e < d - 1e-6]
        edges = [((r.x0, r.y0), (r.x1, r.y0)), ((r.x1, r.y0), (r.x1, r.y1)), ((r.x1, r.y1), (r.x0, r.y1)),
                 ((r.x0, r.y1), (r.x0, r.y0))]
        for a, b in edges:
            s = Seg(a, b, d, d, {}, None, [c for q in front for c in [_covered(a, b, q)] if c])
            for lo, hi in s.shown():
                v.line([s.at(lo), s.at(hi)], THIN if it["kind"] in FRAMES else MAIN)
        cx, cy = (r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2
        if not any(q.x0 < cx < q.x1 and q.y0 < cy < q.y1 for q in front):
            v.free(n, [(cx, r.y0 + (r.y1 - r.y0) * t, 0) for t in (0.5, 0.3, 0.7, 0.15, 0.85)], 3.5)
    # трубы
    segs: list[Seg] = []
    for t in scene["tubes"]:
        for a, b in pairwise(t["pts"]):
            part = _clip(tuple(a), tuple(b), cut)
            if part is None:
                continue
            (pa, da), (pb, db) = P(part[0]), P(part[1])
            hidden = [q for d, q in solid if d < (da + db) / 2 - 0.02]
            if math.dist(pa, pb) < MIN_SEG:                      # труба идёт от зрителя — кружок
                if abs(da - db) > 0.05 and not any(q.x0 < pa[0] < q.x1 and q.y0 < pa[1] < q.y1 for q in hidden):
                    R = max(0.8, t["od"] / 2000 * k)
                    v.d.polys.append(PolyP([(round(pa[0] + R * math.cos(j * math.pi / 8), 3),
                                             round(pa[1] + R * math.sin(j * math.pi / 8), 3)) for j in range(17)],
                                           layer(t["code"]), "plan"))
                continue
            segs.append(Seg(pa, pb, da, db, t, a[2] if a[2] == b[2] else None,
                            [c for q in hidden for c in [_covered(pa, pb, q)] if c]))
    _hide_crossed(segs)
    _pipes(v, segs, layer)
    for t in scene["tubes"]:
        for f in t["fit"]:
            c, d = P(tuple(f["at"]))
            if d < 0 or any(e < d - 0.02 and q.x0 < c[0] < q.x1 and q.y0 < c[1] < q.y1 for e, q in solid):
                continue
            tip = list(f["at"])
            tip[f["axis"]] += 0.1
            e, _ = P((tip[0], tip[1], tip[2]))
            long = math.dist(c, e)
            if long > 1e-6:
                _symbol(v, f, c, ((e[0] - c[0]) / long, (e[1] - c[1]) / long), k)
    v.busy += _occupied(segs)
    _labels(v, segs, False)
    _levels(v, segs, W + wall, H, room.h)
    # габариты
    y = -11.0
    v.line([(-2, y), (W + 2, y)])
    for x in (0.0, W):
        v.line([(x, -1), (x, y - 2)])
        v.line([(x - 1.2, y - 1.2), (x + 1.2, y + 1.2)], MAIN)
    v.text(f"{cut.width(room) * 1000:.0f}", W / 2, y + 2.4)
    v.text(f"{cut.name}-{cut.name}", W / 2, H + 7, 5.0)
    return v.d


def _levels(v: View, segs: list[Seg], x0: float, H: float, h: float) -> None:
    """Отметки осей труб, пола и потолка — справа, полки не ближе 5 мм друг к другу."""
    rows: dict[float, list[str]] = {0.0: ["пол"], round(h, 3): ["потолок"]}
    for s in segs:
        if s.z is not None and sum(hi - lo for lo, hi in s.shown()) * s.size > 4:
            names = rows.setdefault(round(s.z, 3), [])
            if s.tube["code"] not in names:
                names.append(s.tube["code"])
    k = H / h
    zs = sorted(rows)
    ys = [z * k for z in zs]
    for i in range(1, len(ys)):
        ys[i] = max(ys[i], ys[i - 1] + 6.5)
    over = ys[-1] - max(H, 0) - 14
    if over > 0:                                            # много отметок: сдвинуть вниз, не ближе шага
        ys[-1] -= over
        for i in range(len(ys) - 2, -1, -1):
            ys[i] = min(ys[i], ys[i + 1] - 6.5)
    a, b = x0 + 3, x0 + 12
    for z, y in zip(zs, ys, strict=True):
        v.line([(x0 + 0.5, z * k), (a, z * k), (b, y), (b + SHELF, y)])
        v.line([(b + 1, y + 1.8), (b + 2.8, y), (b + 4.6, y + 1.8)], MAIN)
        v.text(level(z), b + 6, y + 1.9, 2.5, "ML")
        names = sorted(rows[z])
        text = ", ".join(names[:4]) + (" …" if len(names) > 4 else "")
        v.text(text, b + SHELF + 1.5, y, 2.5, "ML")


# ---------------------------------------------------------------------- аксонометрия
def axonometry(plan: Any, scene: dict[str, Any], scale: int, layer: Callable[[str], str]) -> Drawing:
    k = 1000 / scale
    v = View(Drawing())

    def P(p: XYZ) -> tuple[XY, float]:
        # зритель спереди, справа и сверху: дальше — больше Y, левее, ниже
        return ((p[0] + p[1] * C45) * k, (p[2] + p[1] * C45) * k), p[1] - (p[0] + p[2]) * C45
    room = plan.room
    v.line([P((x, y, 0.0))[0] for x, y in ((0, 0), (room.l, 0), (room.l, room.b), (0, room.b), (0, 0))])
    for n, it in enumerate(scene["items"], 1):
        w, b = (it["b"], it["l"]) if it["rot"] else (it["l"], it["b"])
        x0, y0, x1, y1 = it["x"], it["y"], it["x"] + w, it["y"] + b
        z0, z1 = it["z"] if it["kind"] == "panel" else 0.0, it["z"] + it["h"]
        f = [P(q)[0] for q in ((x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1))]
        g = [P(q)[0] for q in ((x1, y1, z0), (x1, y1, z1), (x0, y1, z1))]
        v.line([*f, f[0]])                                   # передняя, правая и верхняя грани
        v.line([f[1], g[0], g[1], f[2]])
        v.line([g[1], g[2], f[3]])
        cx, cy = (f[0][0] + f[2][0]) / 2, (f[0][1] + f[2][1]) / 2
        v.free(str(n), [(cx, cy, 0), (cx, f[0][1] + 2.5, 0), (cx, f[2][1] - 2.5, 0)], 3.5)
    segs = []
    for t in scene["tubes"]:
        for a, b in pairwise(t["pts"]):
            (pa, da), (pb, db) = P(tuple(a)), P(tuple(b))
            if math.dist(pa, pb) >= MIN_SEG:
                segs.append(Seg(pa, pb, da, db, t, a[2] if a[2] == b[2] else None))
    _hide_crossed(segs)
    _pipes(v, segs, layer)
    dirs = ((1.0, 0.0), (C45, C45), (0.0, 1.0))
    for t in scene["tubes"]:
        for f in t["fit"]:
            _symbol(v, f, P(tuple(f["at"]))[0], dirs[f["axis"]], k)
    v.busy += _occupied(segs)
    _labels(v, segs, True)
    return v.d


def bounds(d: Drawing) -> Rect:
    """Габарит вида без блоков библиотеки."""
    rects = [Rect.around(p.points) for p in d.polys] + [t.rect() for t in d.texts]
    r = rects[0]
    for q in rects[1:]:
        r = r.union(q)
    return r


def cut_marks(plan: Any, x0: float, y0: float, scale: int) -> Drawing:
    """Знаки разрезов на плане: штрихи за стенами у концов плоскости и стрелки в сторону взгляда."""
    k = 1000 / scale
    v = View(Drawing())
    room = plan.room
    done = cuts(plan)
    for c in done:
        L = (room.l if c.axis else room.b) * k
        pair = sum(o.axis == c.axis for o in done) > 1       # два вида из одного прохода — штрихи рядом
        at = c.at * k + (1.2 * c.sign if pair else 0.0)
        for end, out in ((-0.25 * k, -1), (L + 0.25 * k, 1)):
            s = end + out * 2
            e, tip = s + out * 6, at + c.sign * 6

            def P(u: float, w: float, along: int = c.axis) -> XY:
                return (x0 + u, y0 + w) if along else (x0 + w, y0 + u)
            v.line([P(s, at), P(e, at)], MAIN)
            m = (s + e) / 2
            v.line([P(m, at), P(m, tip)])
            v.line([P(m - 0.8, tip - c.sign * 2), P(m, tip), P(m + 0.8, tip - c.sign * 2)], MAIN)
            q = P(m + 2.6, at + c.sign * 3.6)
            v.text(c.name, *q, 3.5)
    return v.d
