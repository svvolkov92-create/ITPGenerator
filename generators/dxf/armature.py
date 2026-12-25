"""Арматура и опоры в помещении: что где стоит, помещается ли и не мешает ли проходам.

Длина арматуры — из каталогов library/fittings.json: принятая модель, а без неё — типичная того же DN. У клапанов
и РДД каталог длины не даёт: берётся ряд строительных длин фланцевой арматуры. По ходу воды элементы стоят в том же
порядке, что на схеме: у насоса — вплотную с его сторон, на остальных участках — на прямых отрезках трассы.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import pairwise
from pathlib import Path
from typing import Any

from . import service
from .calcparams import PIPE_ID, f
from .fitselect import GROUPS
from .piping import El, Pipe

XYZ = tuple[float, float, float]
GAP = 0.05                     # между соседними элементами: сварной шов и гайки фланцев, м (допущение)
END = 0.04                     # от поворота до первого элемента, м (допущение)
FLANGED = {15: 130, 20: 150, 25: 160, 32: 180, 40: 200, 50: 230, 65: 290, 80: 310, 100: 350, 125: 400, 150: 480,
           200: 600}           # строительные длины фланцевых клапанов, мм (EN 558, ряд 1) — до паспорта
FLEX = {32: 95, 40: 95, 50: 105, 65: 115, 80: 130, 100: 135, 125: 170, 150: 180}     # резиновые вставки (допущение)
# наибольший шаг опор на горизонтальных участках, м: неизолированные, изолированные (СП 73.13330.2016, табл. 2)
SPAN = {15: (2.5, 1.5), 20: (3.0, 2.0), 25: (3.5, 2.0), 32: (4.0, 2.5), 40: (4.5, 3.0), 50: (5.0, 3.0), 65: (6.0, 4.0),
        80: (6.0, 4.0), 100: (6.0, 4.5), 125: (7.0, 5.0), 150: (8.0, 6.0)}
HANG_Z = 2.0                   # выше — подвес к перекрытию, ниже — кронштейн, подвес или стойка
POST_Z = 1.2                   # выше вместо стойки — подвес: высокая стойка мешает проходу, м (допущение)
WALL_NEAR = 0.45               # ближе к стене — кронштейн, м
MIN_LEG = 0.4                  # на отрезке короче опора не нужна
RHO_ISO = 100.0                # минеральная вата, кг/м³ (допущение)
STRAIGHT = (5, 3)              # прямые участки расходомера до и после, DN, пока паспорт не подтвердил своих (с запасом)
SENSORS = 0.2                  # место под гильзу и отбор давления рядом с расходомером, м (допущение)
REDUCER = 0.1                  # длина перехода к расходомеру меньшего DN, м (допущение)
PASS_H = 2.0                   # высота прохода, м (СП 510.1325800.2022, п. 7.10)


@dataclass
class Fit:
    el: El
    at: XYZ
    axis: int                  # 0 — X, 1 — Y, 2 — Z
    len: float                 # м
    cat: bool                  # длина — принятой модели
    tight: bool = False        # не поместилась: место условное
    span: float = 0.0          # длина прямого отрезка, на котором стоит, м


@dataclass
class Support:
    at: XYZ
    axis: int
    kind: str                  # hang — подвес, yoke — подвес с траверсой, wall — кронштейн, floor — стойка
    od: float                  # с изоляцией, мм
    load: float                # кг
    tight: bool = False        # свободного места не нашлось: показана условно


@dataclass
class Placed:
    fits: list[Fit] = field(default_factory=list)
    need: float = 0.0          # длина элементов, которым не хватило места, м


@lru_cache(maxsize=4)
def _sizes(root: Path) -> tuple[dict[str, float], dict[tuple[str, int], float]]:
    data = json.loads((root / "library" / "fittings.json").read_text(encoding="utf-8"))
    by_model: dict[str, float] = {}
    typical: dict[tuple[str, int], float] = {}
    for s in data["series"]:
        for m in s["models"]:
            if m.get("len"):
                by_model[m["model"]] = m["len"]
                typical.setdefault((s["group"], m["dn"]), m["len"])
    return by_model, typical


@lru_cache(maxsize=4)
def _masses(root: Path) -> tuple[dict[str, float], dict[tuple[str, int], float]]:
    data = json.loads((root / "library" / "fittings.json").read_text(encoding="utf-8"))
    own = json.loads((root / "library" / "valves.json").read_text(encoding="utf-8"))
    ms = [(s["group"], m) for s in data["series"] for m in s["models"] if m.get("mass") and m.get("dn")]
    ms += [(g, m) for g in ("valve", "rdd") for m in own[g]["models"] if m.get("mass")]
    typical: dict[tuple[str, int], float] = {}
    for g, m in ms:                                          # до подбора — самая тяжёлая из каталога того же DN
        typical[g, m["dn"]] = max(typical.get((g, m["dn"]), 0.0), m["mass"])
    return {m["model"]: m["mass"] for _, m in ms}, typical


def weight(root: Path, el: El, marka: str) -> float:
    """Масса элемента на трубе, кг: по модели, а без неё — того же вида и DN; чего в каталогах нет — как обратный
    клапан (допущение)."""
    by_model, typical = _masses(root)
    if marka in by_model:
        return by_model[marka]
    group = el.kind if el.kind in ("valve", "rdd") else GROUPS.get(el.block, "")
    if group not in {g for g, _ in typical}:
        group = "check"
    near = min((d for g, d in typical if g == group), key=lambda d: (abs(d - el.dn), -d))
    return typical[group, near] * min(1.0, (el.dn / near) ** 2)


def length(root: Path, el: El, marka: str) -> tuple[float, bool]:
    """Строительная длина элемента, м, и точная ли она."""
    by_model, typical = _sizes(root)
    if marka in by_model:
        return by_model[marka] / 1000, True
    dn, group = el.dn, GROUPS.get(el.block, "")
    if el.kind in ("valve", "rdd"):
        mm = FLANGED.get(dn, 2.5 * dn + 100)
    elif group == "flex":
        mm = FLEX.get(dn, 90)
    else:
        near = min((d for g, d in typical if g == group), key=lambda d: (abs(d - dn), d), default=None)
        mm = typical[group, near] if near is not None else max(100.0, 2.5 * dn)
    return mm / 1000, False


# ---------------------------------------------------------------------- расстановка
def _legs(way: list[XYZ]) -> list[tuple[XYZ, XYZ, float]]:
    return [(a, b, math.dist(a, b)) for a, b in pairwise(way) if math.dist(a, b) > 1e-6]


def _axis(a: XYZ, b: XYZ) -> int:
    return max(range(3), key=lambda k: abs(a[k] - b[k]))


def _at(a: XYZ, b: XYZ, s: float) -> XYZ:
    t = s / math.dist(a, b)
    return tuple(round(a[k] + (b[k] - a[k]) * t, 3) for k in range(3))       # type: ignore[return-value]


Sized = tuple[El, float, bool]
Clear = tuple[float, float]    # сколько прямой трубы нужно до и после элемента, м


def straight(root: Path, marka: str) -> tuple[tuple[int, int], bool]:
    """Прямые участки расходомера до и после, в его DN, и подтверждены ли они руководством изготовителя."""
    for s in json.loads((root / "library" / "fittings.json").read_text(encoding="utf-8"))["series"]:
        if s.get("straight") and any(m["model"] == marka for m in s["models"]):
            return (s["straight"][0], s["straight"][1]), True
    return STRAIGHT, False


def _clear(root: Path, p: Pipe, e: El, marka: str) -> Clear:
    """Место у расходомера: прямые участки, переход и датчики — по ходу воды; у остальной арматуры — ничего."""
    if e.block != "ITP_RASHODOMER":
        return 0.0, 0.0
    (a, b), _ = straight(root, marka)
    red = REDUCER if p.dn and e.dn < p.dn else 0.0
    before, after = a * e.dn / 1000 + red, b * e.dn / 1000 + red
    return (before + SENSORS, after) if str(e.key).endswith("fe2") else (before, after + SENSORS)


def _gaps(els: list[Sized], clear: dict[int, Clear]) -> list[float]:
    """Наименьшие просветы: до первого элемента, между соседними, после последнего."""
    c = [clear.get(id(e[0]), (0.0, 0.0)) for e in els]
    return [max(END, c[0][0]), *(max(GAP, x[1], y[0]) for x, y in pairwise(c)), max(END, c[-1][1])]


def _share(gaps: list[float], free: float) -> list[float]:
    """Свободная длина поровну, но не меньше нужного каждому просвету."""
    wide: set[int] = set()
    while True:
        rest = [i for i in range(len(gaps)) if i not in wide]
        each = (free - sum(gaps[i] for i in wide)) / len(rest) if rest else 0.0
        more = {i for i in rest if gaps[i] > each + 1e-9}
        if not more:
            return [gaps[i] if i in wide else each for i in range(len(gaps))]
        wide |= more


def _row(a: XYZ, b: XYZ, size: float, els: list[Sized], total: float, gaps: list[float]) -> list[Fit]:
    """Элементы на прямом отрезке поровну (у расходомера — с прямыми участками), на стояке — в пределах удобной
    высоты, если они там помещаются."""
    lo, hi = 0.0, size
    if a[2] != b[2]:
        z0, z1 = max(min(a[2], b[2]), service.EASY[0]), min(max(a[2], b[2]), service.EASY[1])
        need = max(total + sum(gaps), z1 - z0)
        z0 = max(min(a[2], b[2]), min(z0, max(a[2], b[2]) - need))
        lo = z0 - a[2] if b[2] > a[2] else a[2] - z0 - need
        lo, hi = max(0.0, lo), min(size, max(0.0, lo) + need)
    s, out = lo, []
    for (el, ln, cat), free in zip(els, _share(gaps, hi - lo - total), strict=False):
        s += free + ln / 2
        out.append(Fit(el, _at(a, b, s), _axis(a, b), ln, cat, span=size))
        s += ln / 2
    return out


def fill(way: list[XYZ], els: list[Sized], anchor: str = "", clear: dict[int, Clear] | None = None) -> Placed:
    """Элементы по ходу воды на прямых отрезках. anchor: start — вплотную от начала, end — вплотную к концу.
    clear — сколько прямой трубы нужно элементу; не хватает — стоит без неё, об этом скажет meters()."""
    out = Placed()
    if not els or len(way) < 2:
        return out
    if anchor == "end":
        back = fill(way[::-1], els[::-1], "start")
        return Placed(back.fits[::-1], back.need)
    legs = _legs(way)
    if not legs:
        return out
    a, b, size = max(legs, key=lambda x: x[2])
    total = sum(x[1] for x in els)
    gaps = _gaps(els, clear or {})
    if total + sum(gaps) > size:
        gaps = _gaps(els, {})
    pack = total + sum(gaps)
    if not anchor and pack <= size:                                         # всё на одном отрезке — где удобнее достать
        rows = [_row(p, q, ln, els, total, gaps) for p, q, ln in legs if pack <= ln]
        out.fits = min(rows, key=lambda r: (round(sum(service.height_loss(x.at[2]) for x in r) / len(r), 1),
                                            -r[0].span))
        return out
    k, s = 0, END
    left: list[Sized] = []
    for n, (el, ln, cat) in enumerate(els):
        while k < len(legs) and s + ln > legs[k][2] - END + 1e-9:
            k, s = k + 1, END
        if k == len(legs):
            left = els[n:]
            break
        p, q, _ = legs[k]
        out.fits.append(Fit(el, _at(p, q, s + ln / 2), _axis(p, q), ln, cat))
        s += ln + GAP
    out.need = sum(x[1] + GAP for x in left)
    for n, (el, ln, cat) in enumerate(left, 1):               # места нет: показываем условно, с пометкой
        out.fits.append(Fit(el, _at(a, b, size * n / (len(left) + 1)), _axis(a, b), ln, cat, True))
    return out


def inside(way: list[XYZ], rect: tuple[float, float, float, float]) -> int | None:
    """Номер самого длинного горизонтального отрезка внутри предмета."""
    x0, y0, x1, y1 = rect
    best, out = 0.0, None
    for n, (a, b) in enumerate(pairwise(way)):
        mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        if a[2] == b[2] and x0 - 0.01 <= mid[0] <= x1 + 0.01 and y0 - 0.01 <= mid[1] <= y1 + 0.01 \
                and math.dist(a, b) > best:
            best, out = math.dist(a, b), n
    return out


def _cut(a: XYZ, b: XYZ, size: float) -> tuple[XYZ, XYZ]:
    """Фланцы насоса длиной size посередине отрезка a–b."""
    full = math.dist(a, b)
    half = min(size, full) / 2
    return _at(a, b, full / 2 - half), _at(a, b, full / 2 + half)


def place(root: Path, p: Pipe, way: list[XYZ], plan: Any, equipment: dict[str, dict[str, str]]) -> Placed:
    """Арматура участка: в узле ввода и подпитки — внутри рамы, у насоса — с двух его сторон."""
    def sized(els: list[El]) -> list[Sized]:
        return [(e, *length(root, e, equipment.get(e.key or "", {}).get("MARKA", ""))) for e in els]
    show = [e for e in p.els if e.kind in ("el", "valve", "rdd", "pump")]
    clear = {id(e): _clear(root, p, e, equipment.get(e.key or "", {}).get("MARKA", "")) for e in show}
    items = {i.key: i for i in plan.items if i.x is not None}
    out = Placed()

    def add(x: Placed) -> None:
        out.fits += x.fits
        out.need += x.need
    for unit in ("INLET", "MU"):
        mine = [e for e in show if (e.key or "").startswith(f"{unit}.") and e.kind != "pump"]
        n = inside(way, items[unit].rect) if unit in items and mine else None
        if n is not None:
            add(fill(way[n:n + 2], sized(mine), clear=clear))
            show = [e for e in show if e not in mine]
    n = next((i for i, e in enumerate(show) if e.kind == "pump" and e.key in items), None)
    cut = inside(way, items[show[n].key or ""].rect) if n is not None else None
    if n is not None and cut is not None:
        a, b = _cut(way[cut], way[cut + 1], items[show[n].key or ""].l)
        add(fill([*way[:cut + 1], a], sized(show[:n]), "end"))
        add(fill([b, *way[cut + 1:]], sized(show[n + 1:]), "start"))
    else:
        add(fill(way, sized([e for e in show if e.kind != "pump"]), clear=clear))
    return out


def _along(way: list[XYZ], x: Fit) -> tuple[XYZ, XYZ, float] | None:
    """Отрезок трассы, на котором стоит элемент, и расстояние от его начала."""
    for a, b, ln in _legs(way):
        s = math.dist(a, x.at)
        if abs(s + math.dist(x.at, b) - ln) < 2e-3:
            return a, b, s
    return None


def meters(root: Path, p: Pipe, way: list[XYZ], done: Placed, equipment: dict[str, dict[str, str]]) -> list[dict]:
    """Расходомеры участка: сколько прямой трубы есть и сколько нужно, где гильза термометра и отбор давления."""
    out = []
    for x in done.fits:
        if x.el.block != "ITP_RASHODOMER":
            continue
        marka = equipment.get(x.el.key or "", {}).get("MARKA", "")
        (a, b), sure = straight(root, marka)
        leg = _along(way, x)
        if leg is None:
            continue
        p0, p1, at = leg
        size, red = math.dist(p0, p1), REDUCER if p.dn and x.el.dn < p.dn else 0.0
        lo, hi = 0.0, size
        for y in done.fits:
            if y is not x and (o := _along([p0, p1], y)):
                if o[2] < at:
                    lo = max(lo, o[2] + y.len / 2)
                else:
                    hi = min(hi, o[2] - y.len / 2)
        ret = str(x.el.key).endswith("fe2")                                # на обратной датчики — перед расходомером
        have = [round(at - x.len / 2 - lo - red, 3), round(hi - at - x.len / 2 - red, 3)]
        need = [a * x.el.dn / 1000, b * x.el.dn / 1000]
        far = max(need[0] if ret else need[1], 0.0) + red + x.len / 2
        low, top = (lo + 0.03, at - x.len / 2 - 0.03) if ret else (at + x.len / 2 + 0.03, hi - 0.03)
        spots = [max(low, min(at + (-1 if ret else 1) * (far + d), top)) for d in (0.06, 0.14)]       # не на арматуре
        taps = [_at(p0, p1, s) for s in spots]
        sensors = [SENSORS if ret else 0.0, 0.0 if ret else SENSORS]
        out.append({"run": p.run.id, "key": x.el.key, "code": p.run.code, "dn": x.el.dn, "pipe": p.dn,
                    "at": x.at, "axis": x.axis,
                    "len": x.len, "od": p.od, "need": [round(v, 3) for v in need], "times": [a, b],
                    "have": [max(0.0, v) for v in have], "sure": sure, "marka": marka, "te": taps[0], "pe": taps[1],
                    "ok": not x.tight and all(h + 1e-3 >= n + s for h, n, s in zip(have, need, sensors, strict=True)),
                    "short": round(max(0.0, *(n + s - h for h, n, s in zip(have, need, sensors, strict=True))), 2)})
    return out


# ---------------------------------------------------------------------- опоры
Box = tuple[XYZ, XYZ]
ROD, POST, ARM = 0.012, 0.03, 0.02       # полуразмеры тяги, стойки и кронштейна с зазором, м (допущение)
YOKE = 0.04                    # от изоляции до тяги траверсы, м (допущение)
SHIFT = 0.05                   # шаг, которым опора ищет свободное место вдоль трубы, м


@dataclass
class Site:
    """Что в помещении мешает опорам: предметы, проходы, двери и трубы (с номером участка)."""
    room: Any
    items: list[Box] = field(default_factory=list)
    keep: list[Box] = field(default_factory=list)          # проходы и место у двери: стойку сюда не ставим
    tubes: list[tuple[Box, int]] = field(default_factory=list)

    def free(self, box: Box, own: int, at: XYZ, floor: bool = False) -> bool:
        """Свободно ли место под деталь опоры. Не мешает только тот отрезок трубы own, который здесь закрепляют."""
        return not any(_meet(box, b) for b in (*self.items, *(self.keep if floor else ()), *(
            b for b, i in self.tubes if i != own or not all(b[0][k] <= at[k] <= b[1][k] for k in range(3)))))


def _meet(a: Box, b: Box) -> bool:
    return all(a[0][k] < b[1][k] - 1e-6 and b[0][k] < a[1][k] - 1e-6 for k in range(3))


def _box(a: XYZ, b: XYZ, r: float) -> Box:
    return ((min(a[0], b[0]) - r, min(a[1], b[1]) - r, min(a[2], b[2]) - r),
            (max(a[0], b[0]) + r, max(a[1], b[1]) + r, max(a[2], b[2]) + r))


def site(plan: Any, tubes: list[tuple[int, list[XYZ], float]], doors: list[tuple[float, float, float, float]]) -> Site:
    """tubes — участок, точки, радиус с изоляцией в метрах."""
    r = plan.room
    out = Site(r)
    for i in plan.items:
        if i.x is not None:
            z = 0.8 if i.kind == "panel" else 0.0
            out.items.append(((i.rect[0], i.rect[1], z), (i.rect[2], i.rect[3], z + i.h)))
    for o in r.obstacles:
        out.items.append(((o.x, o.y, 0.0), (o.x + o.l, o.y + o.b, 0.05 if o.pit else r.h)))
    out.keep = [((z[0], z[1], 0.0), (z[2], z[3], PASS_H)) for z in (*(z.rect for z in plan.zones), *doors)]
    for rid, way, rad in tubes:
        out.tubes += [(_box(a, b, rad), rid) for a, b in pairwise(way)]
    return out


# порядок выбора: под потолком — подвес, если и сдвиг не помог — кронштейн, стойка; ниже — сначала кронштейн у стены
HIGH = ("hang", "wall", "floor", "pass")
MID = ("wall", "hang", "floor", "pass")
LOW = ("wall", "floor", "pass", "hang")


def _stand(at: XYZ, axis: int, r: float, st: Site, own: int, want: str) -> str | None:
    """Можно ли закрепить трубу в точке способом want; подвес — на одной тяге или на траверсе с двумя.
    floor — стойка вне проходов, pass — где придётся."""
    x, y, z = at
    room = st.room
    gaps = {"W": x, "S": y, "E": room.l - x, "N": room.b - y}
    wall = min(gaps, key=lambda k: gaps[k])

    def rod(px: float, py: float, low: float) -> bool:
        return 0 < px < room.l and 0 < py < room.b and st.free(
            ((px - ROD, py - ROD, low), (px + ROD, py + ROD, room.h)), own, at)

    def hang() -> str | None:
        if rod(x, y, z + r):
            return "hang"
        k = r + YOKE
        dx, dy = (0.0, k) if axis == 0 else (k, 0.0)
        return "yoke" if rod(x - dx, y - dy, z - r) and rod(x + dx, y + dy, z - r) else None

    def arm() -> str | None:
        end = {"W": (0.0, y), "S": (x, 0.0), "E": (room.l, y), "N": (x, room.b)}[wall]
        low = z - r - ARM
        beam = _box((x, y, low), (*end, low), ARM * 0.9)
        return "wall" if gaps[wall] <= WALL_NEAR and st.free(beam, own, at) else None

    def post() -> str | None:
        leg = ((x - POST, y - POST, 0.0), (x + POST, y + POST, z - r))
        return "floor" if st.free(leg, own, at, want == "floor") else None
    return hang() if want == "hang" else arm() if want == "wall" else post()


def _spots(size: float, n: int, span: float) -> list[tuple[float, list[float]]]:
    """Середины n равных пролётов и сдвиги от них, при которых шаг не больше нормы."""
    slot = size / n
    room = max(0.0, min((span - slot) / 2, slot / 2 - 0.03))
    k = int(room / SHIFT + 1e-9)
    moves = [0.0] + [s * i * SHIFT for i in range(1, k + 1) for s in (1, -1)]
    return [(slot * (j + 0.5), moves) for j in range(n)]


def metre(p: Pipe) -> float:
    """Масса метра трубы с водой и изоляцией, кг."""
    assert p.dn is not None
    od = p.od + 2 * (p.iso or 0)
    water = 1000 * math.pi * (PIPE_ID[p.dn] / 1000) ** 2 / 4
    return p.mass + water + RHO_ISO * math.pi * ((od / 1000) ** 2 - (p.od / 1000) ** 2) / 4


def _held(a: XYZ, b: XYZ, size: float) -> bool:
    return a[2] == b[2] and size >= MIN_LEG


def lumps(p: Pipe, way: list[XYZ], skip: list[tuple[float, float, float, float]], fits: list[Fit], root: Path,
          equipment: dict[str, dict[str, str]]) -> list[tuple[XYZ, float]]:
    """Что висит на соседних опорах: стояки, короткие отрезки без своих опор, арматура. Точка и масса, кг."""
    def framed(q: XYZ) -> bool:
        return any(x0 <= q[0] <= x1 and y0 <= q[1] <= y1 for x0, y0, x1, y1 in skip)
    per_m = metre(p)
    out = [(_at(a, b, size / 2), per_m * size) for a, b, size in _legs(way) if not _held(a, b, size)]
    out += [(x.at, weight(root, x.el, equipment.get(x.el.key or "", {}).get("MARKA", ""))) for x in fits]
    return [(q, kg) for q, kg in out if not framed(q)]


def supports(p: Pipe, way: list[XYZ], room: Any, skip: list[tuple[float, float, float, float]],
             st: Site | None = None, fits: list[Fit] | None = None, own: int | None = None) -> list[Support]:
    """Опоры горизонтальных отрезков с шагом не больше нормы; skip — рамы, в которых труба уже закреплена.
    st — что мешает: опора сдвигается вдоль трубы, меняет вид, а если не помогло — их ставится больше."""
    if not p.dn:
        return []
    st = st or Site(room)
    iso = p.iso or 0
    span = SPAN.get(p.dn, SPAN[150])[1 if iso else 0]
    od = p.od + 2 * iso
    per_m = metre(p)
    out: list[Support] = []
    for a, b, size in _legs(way):
        if not _held(a, b, size):
            continue
        axis, best = _axis(a, b), None
        order = HIGH if a[2] >= HANG_Z else MID if a[2] >= POST_Z else LOW
        near = [(math.dist(a, x.at), x.len / 2 + 0.03) for x in fits or [] if x.axis == axis
                and sum(abs(x.at[k] - a[k]) for k in range(3) if k != axis) < 0.02]
        least = math.ceil(size / span - 1e-9)
        for n in range(least, least + 3):
            got: list[Support] = []
            lost = 0                       # опор без места и не на подвесе
            for mid, moves in _spots(size, n, span):
                at, kind = _at(a, b, mid), None
                if any(x0 <= at[0] <= x1 and y0 <= at[1] <= y1 for x0, y0, x1, y1 in skip):
                    continue
                for want in order:
                    for d in moves:
                        if any(abs(mid + d - s) < half for s, half in near):
                            continue                         # здесь арматура
                        q = _at(a, b, mid + d)
                        kind = _stand(q, axis, od / 2000, st, p.run.id if own is None else own, want)
                        if kind:
                            at = q
                            break
                    if kind:
                        break
                lost += 10 if kind is None else order is HIGH and kind not in ("hang", "yoke")
                got.append(Support(at, axis, kind or ("hang" if at[2] >= HANG_Z else "floor"), od,
                                   per_m * size / n, kind is None))
            if best is None or lost < best[0]:
                best = (lost, got)
            if not lost:
                break
        out += best[1] if best else []
    return out


# ---------------------------------------------------------------------- трубы в проходах
def crossing(plan: Any, tubes: list[tuple[Pipe, list[XYZ]]]) -> list[dict]:
    """Чужие трубы в проходе ниже двух метров: мешают обслуживать предмет."""
    rects = {i.key: i.rect for i in plan.items if i.x is not None}
    out: dict[tuple[str, str], dict] = {}
    for z in plan.zones:
        ox0, oy0, ox1, oy1 = rects[z.key]
        x0, y0, x1, y1 = z.rect
        for p, way in tubes:
            if any(ox0 - 0.05 <= q[0] <= ox1 + 0.05 and oy0 - 0.05 <= q[1] <= oy1 + 0.05 for q in way):
                continue                                     # труба самого предмета
            r = (p.od / 2 + (p.iso or 0)) / 1000
            for a, b in pairwise(way):
                low = min(a[2], b[2]) - r
                if low >= PASS_H or max(a[0], b[0]) + r <= x0 or min(a[0], b[0]) - r >= x1 or \
                        max(a[1], b[1]) + r <= y0 or min(a[1], b[1]) - r >= y1:
                    continue
                k = (z.key, p.run.code)
                if k not in out or low < out[k]["z"]:
                    out[k] = {"key": z.key, "run": p.run.id, "z": round(low, 2),
                              "text": f"{p.run.code} DN {p.dn} в проходе у «{z.name}»: низ {f(low, 2)} м, нужно "
                                      f"не ниже {f(PASS_H, 1)} м (СП 510.1325800.2022, п. 7.10)"}
    return list(out.values())
