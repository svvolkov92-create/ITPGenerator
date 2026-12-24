"""Переходы диаметров: где труба и арматура на ней разного DN, их сопротивление, строка спецификации и значок.

Переход нужен с двух сторон суженного места; у соседней арматуры одного DN он общий. Ответвления — тройниками,
сюда не входят. Значок рисуется поверх готовой схемы: участки, расчёт и проверки работают с целыми трубами.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from .calcparams import PIPE_ID
from .drawing import Drawing, PolyP
from .geometry import Point, rnd
from .manifest import Manifest

SIZE, MIN_SIZE, HALF = 3.0, 1.4, (1.5, 0.8)     # длина значка, меньше — не читается; полувысота широкого и узкого конца


@dataclass
class Reducer:
    big: int
    small: int
    narrowing: bool                    # сужение по ходу воды
    zinc: bool = False
    run: int = -1
    key: str | None = None             # элемент, у которого стоит переход
    port: str = ""                     # его патрубок
    meta: dict = field(default_factory=dict)

    @property
    def zeta(self) -> float:
        """К скорости в меньшем сечении: плавный переход с углом 45° — верхняя оценка (Crane TP-410):
        сужение 0,8·sin(θ/2)·(1 − n), расширение 2,6·sin(θ/2)·(1 − n)², n = (d/D)²."""
        n = (PIPE_ID[self.small] / PIPE_ID[self.big]) ** 2
        return 0.306 * (1 - n) if self.narrowing else 0.995 * (1 - n) ** 2

    @property
    def name(self) -> str:
        return f"{self.big}×{self.small}"


def chain(big: int, small: int) -> list[tuple[int, int]]:
    """Из каких изделий набрать переход: сразу бывает не всякий перепад. До DN 50 — любой до DN 20, дальше —
    не больше чем вдвое (ГОСТ 17378-2001, табл. 2: DN 65 — до 32, DN 80 — до 40, DN 100 — до 50)."""
    out = []
    while True:
        low = 20 if 32 <= big <= 50 else big // 2
        to = small if small >= low else min(d for d in PIPE_ID if low <= d < big)
        out.append((big, to))
        if to == small:
            return out
        big = to


def spec_count(items: list[Reducer]) -> dict[tuple[bool, int, int], int]:
    """Изделия для спецификации: (оцинковка, DN, DN меньший) → штук, от больших к малым."""
    out: dict[tuple[bool, int, int], int] = defaultdict(int)
    for r in items:
        for a, b in chain(r.big, r.small):
            out[(r.zinc, a, b)] += 1
    return dict(sorted(out.items(), key=lambda x: (x[0][0], -x[0][1], -x[0][2])))


def spec_name(big: int, small: int, zinc: bool, od: dict[int, tuple[float, float]]) -> str:
    """Оцинкованные трубы и DN до 25 — муфты на резьбе (ГОСТ 8957-75: до 175 °C, 1,6 МПа до DN 40 и 1 МПа до DN 100),
    остальные — приварные (ГОСТ 17378-2001, таблицы начинаются с DN 32)."""
    if zinc and big <= 100:
        return f"Муфта переходная Ц-{big}×{small} ГОСТ 8957-75"
    if big <= 25:
        return f"Муфта переходная {big}×{small} ГОСТ 8957-75"
    if small >= 50:
        a, b = (f"{d:g}×{w:g}".replace(".", ",") for d, w in (od[big], od[small]))
        return f"Переход К-{a}–{b} ГОСТ 17378-2001"
    return f"Переход концентрический DN {big}×{small} ГОСТ 17378-2001"


# ---------------------------------------------------------------------- рисунок
def mark(items: list[Reducer], inserts: list[Any]) -> None:
    """Привязать переходы к патрубкам арматуры: сдвиги модулей и листа значки переживают."""
    by: dict[int, list[tuple[str, bool, Reducer]]] = defaultdict(list)
    for r in items:
        ins = r.meta.get("ins")
        if ins is not None and r.port:
            by[id(ins)].append((r.port, r.meta["wide_out"], r))
    for ins in inserts:
        ins.meta["reducers"] = by.get(id(ins), [])


def places(d: Drawing, man: Manifest) -> list[tuple[Reducer, Point]]:
    """Переходы и их места на листе."""
    return [(r, i.pl.point(man.block(i.block).ports[port].pos))
            for i in d.inserts for port, _, r in i.meta.get("reducers", [])]


def _free(d: Drawing, man: Manifest, at: Point, way: Point) -> float:
    """Сколько прямой трубы свободно от точки в сторону way: до поворота, тройника, отвода или арматуры."""
    k = 0 if way[0] else 1
    s = way[k]
    line, stops = 0.0, []

    def ahead(p: Point) -> float | None:
        if abs(p[1 - k] - at[1 - k]) > 1e-6:
            return None
        v = (p[k] - at[k]) * s
        return v if v > 1e-6 else None
    for p in d.polys:
        if p.kind != "pipe":
            continue
        for a, b in p.segments():
            if a[1 - k] == b[1 - k] and abs(a[1 - k] - at[1 - k]) < 1e-6:
                lo, hi = sorted(((a[k] - at[k]) * s, (b[k] - at[k]) * s))
                if lo < 1e-6 < hi:
                    line = max(line, hi)
            elif a[k] == b[k]:                   # поперечная труба или отвод
                lo, hi = sorted((a[1 - k], b[1 - k]))
                if lo - 1e-6 <= at[1 - k] <= hi + 1e-6 and (a[k] - at[k]) * s > 1e-6:
                    stops.append((a[k] - at[k]) * s)
    for i in d.inserts:
        for q in man.block(i.block).ports.values():
            v = ahead(i.pl.point(q.pos))
            if v is not None:
                stops.append(v)
    return min([line, *stops]) if line else 0.0


def draw(d: Drawing, man: Manifest) -> tuple[Drawing, int]:
    """Значки переходов вместо кусочков трубы; второе число — скольким не хватило места."""
    cuts: list[tuple[Point, Point]] = []
    marks: list[PolyP] = []
    lost = 0
    for ins in d.inserts:
        ports = man.block(ins.block).ports
        for port, wide_out, _ in ins.meta.get("reducers", []):
            at, way = ins.pl.point(ports[port].pos), ins.pl.direction(ports[port].dir)
            size = min(SIZE, _free(d, man, at, way) - 0.4)
            if size < MIN_SIZE:
                lost += 1
                continue
            to = rnd((at[0] + way[0] * size, at[1] + way[1] * size))
            near, far = (HALF[1], HALF[0]) if wide_out else HALF
            nx, ny = way[1], way[0]
            pts = [rnd((at[0] + nx * near, at[1] + ny * near)), rnd((to[0] + nx * far, to[1] + ny * far)),
                   rnd((to[0] - nx * far, to[1] - ny * far)), rnd((at[0] - nx * near, at[1] - ny * near))]
            marks.append(PolyP([*pts, pts[0]], "ITP_UGO", "reducer"))
            cuts.append((at, to))
    if not cuts:
        return d, lost
    polys: list[PolyP] = []
    for p in d.polys:
        polys += _cut(p, cuts) if p.kind == "pipe" else [p]
    return Drawing(d.inserts, polys + marks, d.texts), lost


def _cut(p: PolyP, cuts: list[tuple[Point, Point]]) -> list[PolyP]:
    parts: list[list[Point]] = []
    cur = [p.points[0]]
    for a, b in p.segments():
        k = 0 if a[1] == b[1] else 1 if a[0] == b[0] else -1
        if k >= 0:
            s = 1 if b[k] > a[k] else -1
            here = []
            for u, v in cuts:
                if u[1 - k] == v[1 - k] == a[1 - k] and u[k] != v[k]:
                    lo, hi = sorted(((u[k] - a[k]) * s, (v[k] - a[k]) * s))
                    if lo >= -1e-6 and hi <= (b[k] - a[k]) * s + 1e-6:
                        here.append((lo, hi))
            for lo, hi in sorted(here):
                x, y = [a[0], a[1]], [a[0], a[1]]
                x[k], y[k] = a[k] + s * lo, a[k] + s * hi
                parts.append([*cur, rnd((x[0], x[1]))])
                cur = [rnd((y[0], y[1]))]
        cur.append(b)
    parts.append(cur)
    out = []
    for pts in parts:
        clean = [q for n, q in enumerate(pts) if n == 0 or q != pts[n - 1]]
        if len(clean) > 1:
            out.append(PolyP(clean, p.layer, p.kind, p.code, p.meta))
    return out
