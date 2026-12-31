"""Трассы трубопроводов на плане ИТП: какой участок схемы где проходит и сколько в нём метров.

Концы участка — патрубки оборудования, ввод и выходы к системам; тройник ставится там, где сумма расстояний до
соседей наименьшая. Между концами труба идёт под потолком параллельно стенам, к оборудованию опускается;
где трубы сошлись бы, следующая ложится ярусом ниже. Это предварительная трассировка для длин, плана и 3D, а не
монтажный чертёж: уклоны не прорабатываются. Выходы к системам — у ближайшей стены (допущение: стояки программе
не известны).

Инженер может сдвинуть трубу: Room.pipes хранит точки отрезка между аппаратами, Room.nodes — тройники, врезки и
выходы. Такая трасса не ищется заново, только подтягивается к концам; остальные трубы её обходят.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from itertools import pairwise
from typing import Any

import numpy as np

from . import clash
from .network import MAIN, SIDE, SPARE, STUB, Network, Node, Run
from .pathfind import CLOSE, HARD, SLIT, SOFT, TIGHT, Box, Priced, find, tidy

XY = tuple[float, float]
XYZ = tuple[float, float, float]
TAP_GATE = 0.25                # от врезки подпитки до ввода, м, и ещё два диаметра: место под задвижку (допущение)
PLINTH = 0.1                   # фундамент под насосами, м (допущение)
PAIR_GAP = 0.2                 # между двумя насосами группы, м (допущение)
TOP_GAP = 0.25                 # ось труб ниже потолка, м; толстых — с зазором до изоляции
LEVEL_MAX = 2.5                # но не выше этой отметки
WALL_GAP = 0.2                 # ось трубы от стены, м
PITCH = 0.2                    # между осями параллельных труб, м
MIN_LEN = 0.3
TIER, TIERS, HEAD_ROOM = 0.25, 3, 2.0   # шаг ярусов, их число и нижний предел отметки труб над проходом, м (п. 7.10)
CLEAR = 0.17                   # между осями труб, м — не меньше; толстым — по диаметру и изоляции
PIPE_GAP, WALL_FREE = 0.05, 0.1     # в свету между изоляцией труб и до стены, м (СП 510.1325800, п. 7.23, табл. Е.1)
GRID = 0.25                    # шаг сетки поиска пути, м
STEPS = (GRID, GRID / 2)       # проходы исправления пересечений: сначала грубо, затем мельче
REACH = (0.5, (1 + SLIT) / 2)  # полуширина запретной зоны в шагах сетки: на мелкой сетке трубу не перескочить никак
TRIES = 60                     # перекладок всего — дальше только предупреждение
LANE, LANE_Z = 0.25, 0.4       # трубы узла подпитки — друг над другом: шаг и нижняя отметка, м (допущение)
WALL_OUT = 0.3                 # от стены до первого поворота трубы, м
TAP_R = 0.017                  # радиус подводки к баку, DN 25, м
TANK_UP = 0.2                  # подъём подводки над баком, м (допущение)
PUMP_OUT = 0.15                # от фланца насоса до поворота трубы, м (допущение)
INLET_Z = {"Т1": 1.3, "Т2": 0.8}        # отметки труб в узле ввода — на высоте обслуживания (допущение)
# патрубки ТО на неподвижной плите: доля ширины, доля высоты, вынос до поворота, м. Противоток
PORTS = {"p_in": (0.25, 0.85, 0.2), "p_out": (0.25, 0.15, 0.4), "s_out": (0.75, 0.85, 0.3), "s_in": (0.75, 0.15, 0.5)}
ACROSS = {"Т1": 0.25, "Т2": 0.75}       # подающий и обратный через узел ввода — рядом, а не друг на друге


@dataclass
class End:
    """Конец отрезка: port — патрубок или насос, tee — тройник, tap — врезка в трубу вдоль axis, exit — сквозь стену."""
    kind: str = "port"
    key: str = ""                  # имя в Room.nodes
    axis: int | None = None


@dataclass
class Section:
    """Отрезок трассы между аппаратами — его можно сдвинуть."""
    n: int
    points: list[XYZ]
    manual: bool
    a: End
    b: End


@dataclass
class Route:
    points: list[XY]
    length: float
    bends: int
    xyz: list[XYZ] = field(default_factory=list)
    key: str = ""                  # имя в Room.pipes
    sections: list[Section] = field(default_factory=list)

    @property
    def manual(self) -> bool:
        return any(s.manual for s in self.sections)


def _drag(pts: list[XYZ], to: XYZ) -> list[XYZ]:
    """Начало ломаной — в точке to. Отрезки остаются вдоль своих осей; сдвиг гасит первый, вдоль которого он идёт."""
    out = [to]
    for a, b in pairwise(pts):
        k = max(range(3), key=lambda i: abs(a[i] - b[i]))
        p = out[-1]
        q = (b[0] if k == 0 else p[0], b[1] if k == 1 else p[1], b[2] if k == 2 else p[2])
        out.append(q)
        if q == b:
            return out + pts[len(out):]
    return out


def _jog(a: XYZ, b: XYZ) -> list[XYZ]:
    return [a, (b[0], a[1], a[2]), (b[0], b[1], a[2]), b]


def refit(pts: list[XYZ], a: XYZ, b: XYZ) -> list[XYZ]:
    """Сдвинутая инженером ломаная, подтянутая к новым концам: оборудование могли переставить."""
    square = [pts[0], *(q for p, r in pairwise(pts) for q in _jog(p, r)[1:])]      # косых отрезков не бывает
    way = _drag(tidy(square), a)
    back = _drag(way[::-1], b)[::-1]
    return tidy([*_jog(a, back[0]), *back[1:]] if back[0] != a else back)


def ahead(it: Any, sign: int, items: list[Any], room: Any) -> float:
    """Сколько места перед торцом предмета до ближайшего соседа или стены, м."""
    r = it.rect
    k = 1 if r[3] - r[1] > r[2] - r[0] else 0
    edge = r[k + 2] if sign > 0 else r[k]
    best = ((room.b if k else room.l) - edge) if sign > 0 else edge
    for x in items:
        if x is it or x.x is None:
            continue
        s = x.rect
        free = (s[k] - edge) if sign > 0 else (edge - s[k + 2])
        if s[1 - k] < r[3 - k] and s[3 - k] > r[1 - k] and free > -1e-6:
            best = min(best, free)
    return best


def front_end(it: Any, items: list[Any], room: Any) -> int:
    """Торец теплообменника с патрубками: 0 — у начала координат, 1 — у другого конца; где больше места."""
    return 0 if ahead(it, -1, items, room) > ahead(it, 1, items, room) else 1


class _Tracer:
    def __init__(self, net: Network, plan: Any, radius: dict[int, tuple[float, float]] | None = None,
                 keys: dict[int, str] | None = None):
        self.keys = keys or {}                            # участок → устойчивое имя
        self.bare = {i: x[0] for i, x in (radius or {}).items()}       # участок → радиус трубы, м
        self.radius = {i: x[1] for i, x in (radius or {}).items()}     # и вместе с изоляцией
        self.wall = max(WALL_GAP, math.ceil(100 * (max(self.radius.values(), default=0.0) + WALL_FREE)) / 100)
        self.net, self.plan, self.room = net, plan, plan.room
        self.items = {i.key: i for i in plan.items if i.x is not None}
        thick = max(self.radius.values(), default=0.0)
        self.level = max(0.5, min(LEVEL_MAX, round(self.room.h - max(TOP_GAP, thick + WALL_FREE), 2)))
        self.fixed: dict[Node, XY] = {}
        self.face: dict[Node, XYZ] = {}                   # патрубок на плите аппарата; fixed — где труба повернёт
        self.height: dict[Node, float] = {}               # отметка тройника — ярус первой трубы
        low = min(self.level, HEAD_ROOM + thick)          # низ изоляции — над проходом
        self.tiers = [z for z in (round(self.level - k * TIER, 2) for k in range(TIERS)) if z >= low - 1e-9]
        self.laid: list[tuple[XYZ, XYZ, float, int, float]] = []  # отрезок, радиус с изоляцией, участок, радиус трубы
        self.pitch = max(PITCH, round(2 * thick + PIPE_GAP, 2))
        self.node_r: dict[Node, float] = {}                # узел → наибольший радиус его труб
        for run in net.runs:
            for n in (run.a, run.b):
                self.node_r[n] = max(self.node_r.get(n, 0.0), self.radius.get(run.id, 0.0))
        self.lane = {run.id: k for k, run in enumerate(x for x in net.runs if x.segs and any(
            i.meta.get("module") == "MU" for i in x.inserts))}
        self.hosts: dict[int, set[int]] = {}               # участок → трубы, в которые он врезан
        self.heat: list[Priced] = []                       # где трубы уже сталкивались
        self.step = GRID
        self.pos: dict[Node, XY] = {}
        self.tap_host: dict[str, set[int]] = {}
        self.loops: dict[int, list[list[XYZ]]] = {}        # перемычки ко вторым насосам: участок → ломаные
        self.loop_of: dict[int, int] = {}
        self.asked: dict[int, tuple[Run, XYZ, XYZ]] = {}   # участок → между чем его вели
        self.solids = [clash.Solid(i.key, i.name, ((i.rect[0], i.rect[1], 0.8 if i.kind == "panel" else 0.0),
                                                   (i.rect[2], i.rect[3], i.h + (0.8 if i.kind == "panel" else 0.0))))
                       for i in self.items.values()]
        self.solids += [clash.Solid(f"obstacle{n}", o.name, ((o.x, o.y, 0.0), (o.x + o.l, o.y + o.b, self.room.h)))
                        for n, o in enumerate(self.room.obstacles) if not o.pit]
        # проходы у оборудования: ниже двух метров труба занимает их только в крайнем случае
        self.passes: list[Box] = [((z.rect[0], z.rect[1], 0.0), (z.rect[2], z.rect[3], HEAD_ROOM))
                                  for z in plan.zones]
        self.exits: list[tuple[XY, float]] = []            # место на стене и радиус трубы
        self.out: dict[int, Route] = {}
        self.names = self._tee_names()
        # места сдвинутых труб заняты заранее: проложенные раньше них обойдут
        self.laid = [(self._inside(p), self._inside(q), self.radius.get(rid, 0.0), rid, self.bare.get(rid, 0.0))
                     for rid, key in self.keys.items() for way in self.room.pipes.get(key, {}).values()
                     for p, q in pairwise(way)]

    def _inside(self, p: XYZ) -> XYZ:
        r, w = self.room, 0.05
        return (round(min(max(p[0], w), r.l - w), 2), round(min(max(p[1], w), r.b - w), 2),
                round(min(max(p[2], w), r.h - w), 2))

    def _tee_names(self) -> dict[Node, str]:
        """Устойчивые имена тройников — по трубам, которые в них сходятся."""
        at: dict[Node, set[str]] = {}
        for r in self.net.runs:
            if r.kind == MAIN and r.segs:
                for n in (r.a, r.b):
                    if n not in self.net.sources:
                        at.setdefault(n, set()).add(self.keys.get(r.id, ""))
        return {n: "tee|" + "+".join(sorted(k)) for n, k in at.items()}

    def _moved(self, key: str) -> XYZ | None:
        p = self.room.nodes.get(key)
        return self._inside(p) if p else None

    def _end(self, run: Run, n: Node, side: str) -> End:
        if n in self.net.sources:
            key = self.net.sources[n].key
            return End() if "#" in key or key.startswith("INLET.") else End("exit", key)
        if run.kind == MAIN:
            return End("tee", self.names[n])
        rid = self._host(n, run.id)
        _, first, last = self.asked[run.id]
        at = first if side == "a" else last
        leg = next((q for q in pairwise(self.out[rid].xyz) if _on_leg(at, *q)), None) if rid is not None else None
        return End("tap", f"{self.keys.get(run.id, '')}|{side}",
                   max(range(3), key=lambda k: abs(leg[0][k] - leg[1][k]))) if leg else End()

    # ------------------------------------------------------------------ концы и точки прохода
    def _clamp(self, p: XY) -> XY:
        r, w = self.room, self.wall
        return round(min(max(p[0], w), r.l - w), 2), round(min(max(p[1], w), r.b - w), 2)

    def _along(self, item: Any, share: float, across: float = 0.5) -> XY:
        x0, y0, x1, y1 = item.rect
        # у группы насосов ось — поперёк длинной стороны
        tall = item.rot if item.kind == "pump" else y1 - y0 > x1 - x0
        kx, ky = (across, share) if tall else (share, across)
        return x0 + (x1 - x0) * kx, y0 + (y1 - y0) * ky

    def _hx_port(self, it: Any, port: str) -> tuple[XYZ, XY]:
        """Патрубок на плите и точка поворота: плита — с того торца, где свободнее."""
        across, up, out = PORTS[port]
        x0, y0, x1, y1 = it.rect
        wide, end = y1 - y0 > x1 - x0, front_end(it, list(self.items.values()), self.room)
        sign = 1 if end else -1
        free = ahead(it, sign, list(self.items.values()), self.room)
        out *= min(1.0, max(0.3, (free / 2 - 0.05) / 0.5))         # навстречу стоит другой аппарат
        x, y = self._along(it, end, across)
        x, y = round(x, 2), round(y, 2)
        turn = self._clamp((x, y + sign * out) if wide else (x + sign * out, y))
        return (x, y, round(it.h * up, 2)), (x, turn[1]) if wide else (turn[0], y)

    def _ways(self, run: Run) -> list[Any]:
        """Оборудование плана, через которое проходит участок: узел ввода, насосы, подпитка — по ходу воды."""
        out: list[Any] = []
        for ins in run.inserts:
            key = "INLET" if ins.meta.get("module") == "INLET" else "MU" if ins.meta.get("module") == "MU" else \
                (ins.meta.get("key") or "") if ins.block == "ITP_NASOS" else ""
            it = self.items.get(key)
            if it is not None and it not in out:
                out.append(it)
        return out

    def _own(self, run: Run) -> set[str]:
        """Предметы, сквозь которые участку можно: свои и узел ввода — для врезки подпитки в нём."""
        return {i.key for i in self._ways(run)} | ({"INLET"} if self.net.tap in (run.a, run.b) else set())

    def _ends(self) -> None:
        r, i = self.room, self.room.inlet
        for n, src in self.net.sources.items():
            name, _, port = src.key.rpartition(".")
            if "#" in name:                                         # патрубок теплообменника
                key, unit = name.split("#")
                it = self.items.get(key if unit == "1" else f"{key}#{unit}")
                if it is not None:
                    self.face[n], self.fixed[n] = self._hx_port(it, port)
            elif name == "INLET":
                a = i.at + i.width * (0.25 if port == "Т1" else 0.75)
                at = {"W": (0.0, a), "E": (r.l, a), "S": (a, 0.0), "N": (a, r.b)}[i.wall]
                self._through(n, at, min(INLET_Z.get(port, 1.0), self.level))
        for run in self.net.runs:                                   # выходы к системам — у ближайшей стены
            if run.kind == SPARE:
                continue
            for n in (run.a, run.b):
                if n in self.net.sources and n not in self.fixed and "#" not in self.net.sources[n].key:
                    own = self.room.nodes.get(self.net.sources[n].key)
                    if own:                                         # выход, который перенёс инженер
                        at, z = self._to_wall(own)
                        self.exits.append((at, self.node_r[n]))
                        self._through(n, at, z)
                        continue
                    near = self._ways(run)
                    start = self._along(near[-1], 0.5) if near else self._other(run, n)
                    if start is not None:
                        self._through(n, self._exit(start, self.node_r[n]), self._tier(run.code))

    def _to_wall(self, p: XYZ) -> tuple[XY, float]:
        r = self.room
        x, y, z = self._inside(p)
        wall = min(((p[0], "W"), (r.l - p[0], "E"), (p[1], "S"), (r.b - p[1], "N")))[1]
        return {"W": (0.0, y), "E": (r.l, y), "S": (x, 0.0), "N": (x, r.b)}[wall], z

    def _through(self, n: Node, at: XY, z: float) -> None:
        """Труба сквозь стену: поворот — не ближе вылета от неё."""
        r, k = self.room, WALL_OUT
        self.face[n] = (*at, z)
        self.fixed[n] = (k, at[1]) if at[0] == 0 else (r.l - k, at[1]) if at[0] == r.l else \
            (at[0], k) if at[1] == 0 else (at[0], r.b - k)

    def _other(self, run: Run, n: Node) -> XY | None:
        """Куда идёт участок от выхода: другой конец, а если там тройник — ближайшее оборудование модуля."""
        m = run.b if n == run.a else run.a
        if m in self.fixed:
            return self.fixed[m]
        it = next((x for k, x in self.items.items() if k.split(".")[0] == run.module), None)
        return self._along(it, 0.5) if it is not None else None

    def _is_inlet(self, n: Node) -> bool:
        return n in self.net.sources and self.net.sources[n].key.startswith("INLET.")

    def _z(self, n: Node, code: str) -> float:
        """Отметка узла: патрубка и прохода стены — по месту, тройника — ярус трубы, встретившейся первой."""
        return self.face[n][2] if n in self.face else self.height.setdefault(n, self._tier(code))

    def _exit(self, p: XY, me: float) -> XY:
        r = self.room
        taken = [*self.exits, *((f[:2], self.node_r.get(n, 0.0)) for n, f in self.face.items())]
        walls = sorted(((p[0], "W"), (r.l - p[0], "E"), (p[1], "S"), (r.b - p[1], "N")))
        for _, w in walls:
            size = r.b if w in "WE" else r.l
            at = p[1] if w in "WE" else p[0]
            for k in range(1, 60):
                a = at + (k // 2) * PITCH * (1 if k % 2 else -1)
                q = {"W": (0.0, a), "E": (r.l, a), "S": (a, 0.0), "N": (a, r.b)}[w]
                busy = any(abs(q[0] - e[0]) + abs(q[1] - e[1]) < max(PITCH, me + o + PIPE_GAP) - 0.01 for e, o in taken)
                door = any(d.wall == w and d.at - 0.1 < a < d.at + d.width + 0.1 for d in r.doors)
                if WALL_GAP <= a <= size - WALL_GAP and not busy and not door:
                    self.exits.append(((round(q[0], 2), round(q[1], 2)), me))
                    return self.exits[-1][0]
        return p

    def _tees(self, runs: list[Run]) -> dict[Node, XY]:
        """Тройники: каждая координата — медиана соседей, несколько проходов до устойчивого положения."""
        near: dict[Node, list[tuple[Node, XY | None]]] = {}
        for run in runs:
            ways = self._ways(run)
            for n, m, w in ((run.a, run.b, ways[:1]), (run.b, run.a, ways[-1:])):
                if n not in self.fixed:
                    near.setdefault(n, []).append((m, self._along(w[0], 0.5) if w else None))
        mid = (self.room.l / 2, self.room.b / 2)
        pos = dict.fromkeys(near, mid)
        for _ in range(30):
            for n, links in near.items():
                pts = [w if w is not None else self.fixed.get(m, pos.get(m, mid)) for m, w in links]
                xs, ys = sorted(p[0] for p in pts), sorted(p[1] for p in pts)
                pos[n] = (xs[len(xs) // 2], ys[len(ys) // 2])
        taken: list[XY] = list(self.fixed.values())
        for n, p in pos.items():                                    # тройники разных труб — не в одной точке
            q, k = self._clamp(p), 0
            while any(abs(q[0] - t[0]) + abs(q[1] - t[1]) < self.pitch - 0.01 for t in taken) and k < 60:
                k += 1
                step = ((k + 3) // 4) * self.pitch
                dx, dy = ((step, 0), (0, step), (-step, 0), (0, -step))[k % 4]
                q = self._clamp((p[0] + dx, p[1] + dy))
            taken.append(q)
            pos[n] = q
            own = self._moved(self.names.get(n, ""))
            if own:
                pos[n], self.height[n] = own[:2], own[2]
        return pos

    # ------------------------------------------------------------------ прокладка
    def _tier(self, code: str) -> float:
        """Свой ярус у каждой группы труб: подающие выше, обратные ниже."""
        return self.tiers[min({"Т1": 0, "Т2": 1}.get(code, 2 if code.startswith(("Т3", "Т4", "В")) else
                                                     0 if code.endswith("1") else 1), len(self.tiers) - 1)]

    def _kin(self, run: Run) -> set[int]:
        """Трубы, с которыми участок соединён: к ним в месте соединения подойти можно и нужно."""
        nodes = {run.a, run.b} - set(self.net.sources)
        near = {e.run for n in nodes for e in self.net.at[n]} | self.hosts.get(run.id, set())
        return near | {i for i, h in self.hosts.items() if run.id in h}

    def _boxes(self, run: Run, kin: set[int], extra: list[tuple[XYZ, XYZ, float, int, float]]) -> list[Priced]:
        """Занятые места с ценой: касание, сошлась изоляция, мал зазор. Зона не уже шага
        сетки — чтобы путь не перескочил тонкую трубу между узлами."""
        me, full = self.bare.get(run.id, 0.0), self.radius.get(run.id, 0.0)
        out: list[Priced] = [*self.heat]
        for (p, q), price in ((x, SOFT) for x in self.passes):
            out.append((((p[0] - full, p[1] - full, 0.0), (q[0] + full, q[1] + full, q[2] + full)), price, False))
        # свой насос — тоже препятствие: сквозь него проходит только отрезок по его оси
        mine = self._own(run) - {i.key for i in self.items.values() if i.kind == "pump"}
        for x in self.solids:
            if x.key not in mine:
                p, q = x.box
                for c, price in ((me + 0.02, HARD), (full + PIPE_GAP, TIGHT)):
                    out.append((((p[0] - c, p[1] - c, p[2] - c), (q[0] + c, q[1] + c, q[2] + c)), price, False))
        stubs = [(f, (*self.fixed[n], f[2]), self.node_r.get(n, 0.0), -1000, self.node_r.get(n, 0.0) * 0.6)
                 for n, f in self.face.items() if n not in (run.a, run.b)]
        for p, q, other, rid, bare in (*self.laid, *stubs, *extra):
            own = rid in kin or rid == run.id
            for c, price in ((max(me + bare + 0.01, self.step * REACH[self.step < GRID] + 0.002), HARD),
                             (full + other, CLOSE),
                             (max(CLEAR, full + other + PIPE_GAP), TIGHT)):
                out.append((((min(p[0], q[0]) - c, min(p[1], q[1]) - c, min(p[2], q[2]) - c),
                             (max(p[0], q[0]) + c, max(p[1], q[1]) + c, max(p[2], q[2]) + c)), price, own))
        return out

    def _go(self, run: Run, a: XYZ, b: XYZ, done: list[XYZ] | None = None,
            loops: list[list[XYZ]] | None = None) -> list[XYZ]:
        r, own, w = self.room, self._tier(run.code), self.wall
        kin, full, me = self._kin(run), self.radius.get(run.id, 0.0), self.bare.get(run.id, 0.0)
        before = [(p, q, full, run.id, me) for p, q in pairwise(done or [])]
        before += [(p, q, me, -2000, me) for w_ in loops or [] for p, q in pairwise(w_)]
        wide = max((x[4] for x in self.laid if x[3] in kin), default=0.0)
        low, k = self.tiers[-1], self.step
        relief = max(k * REACH[k < GRID] + 0.01, clash.JOINT * (me + wide))
        return find(a, b, (w, w, 0.1), (r.l - w, r.b - w, self.level), k, self._boxes(run, kin, before),
                    lambda z: 1.0 if abs(z - own) < 0.01 else 1.3 if z > low - 0.01 else 4.0,
                    [*self.tiers, *(n * GRID for n in range(1, int(low / GRID)))], relief)

    def _section(self, run: Run, key: str, n: int, a: XYZ, b: XYZ, done: list[XYZ] | None = None,
                 loops: list[list[XYZ]] | None = None) -> Section:
        own = self.room.pipes.get(key, {}).get(str(n))
        way = [self._inside(p) for p in own] if own else []
        fixed = len(tidy(way)) > 1
        return Section(n, refit(way, a, b) if fixed else self._go(run, a, b, done, loops), fixed, End(), End())

    def _lay(self, run: Run, a: XYZ, b: XYZ) -> None:
        key = self.keys.get(run.id, "")
        secs: list[Section] = []
        loops: list[list[XYZ]] = []                               # перемычки вторых насосов — тоже занято
        self.laid = [x for x in self.laid if x[3] != run.id]
        way: list[XYZ] = [self.face[run.a], a] if run.a in self.face else [a]
        for it in self._ways(run):                                  # опуск к оборудованию, проход через него, подъём
            p, q = self._pass(it, run)
            here = way[-1]
            ends = (p, q) if math.dist(here, p) + math.dist(q, b) <= math.dist(here, q) + math.dist(p, b) else (q, p)
            loops += [spare_loop(it, *ends)] if it.kind == "pump" and it.count == 2 else []
            secs.append(self._section(run, key, len(secs), way[-1], ends[0], way, loops))
            way += [*secs[-1].points[1:], ends[1]]
        secs.append(self._section(run, key, len(secs), way[-1], b, way, loops))
        way += secs[-1].points[1:]
        if run.b in self.face:
            way.append(self.face[run.b])
        way = tidy(way)
        self.laid += [(p, q, self.radius.get(run.id, 0.0), run.id, self.bare.get(run.id, 0.0))
                      for w in (way, *loops) for p, q in pairwise(w)]
        self.loops[run.id] = loops
        self.asked[run.id] = (run, a, b)
        secs[0].a, secs[-1].b = self._end(run, run.a, "a"), self._end(run, run.b, "b")
        flat = _tidy([(x, y) for x, y, _ in way])
        length = sum(math.dist(p, q) for p, q in pairwise(way))
        self.out[run.id] = Route(flat, round(max(MIN_LEN, length), 2), max(0, len(way) - 2), way, key, secs)

    def _pass(self, it: Any, run: Run) -> tuple[XYZ, XYZ]:
        """Концы трубы, проходящей через предмет вдоль него; у насоса — с выносом на фланцы и арматуру."""
        if it.kind == "pump":                                       # у пары насосов — ось первого, у стены
            z = PLINTH + (it.gab.axis if it.gab and it.gab.axis else it.h / 4)
            side, out = it.one / 2 / it.b, PUMP_OUT / it.l
        elif it.kind == "inlet":
            z, side, out = min(INLET_Z.get(run.code, 1.0), self.level), ACROSS.get(run.code, 0.5), -0.05
        else:
            z, side, out = min(LANE_Z + LANE * self.lane.get(run.id, 0), self.level), 0.5, -0.1
        p, q = self._along(it, -out, side), self._along(it, 1 + out, side)
        return (*self._clamp(p), round(z, 2)), (*self._clamp(q), round(z, 2))

    def _host(self, n: Node, but: int = -1) -> int | None:
        """Уже проложенный участок, на котором стоит узел n."""
        return next((e.run for e in self.net.at[n] if e.kind != STUB and e.run in self.out and e.run != but), None)

    def _attach(self, n: Node, to: XY | None, run: Run) -> XYZ | None:
        """Точка врезки в уже проложенную трубу, на которой стоит узел n: ближе к to и к своему ярусу, не у поворота.
        У сдвинутой инженером трубы — там, где она врезалась."""
        key, first = self.keys.get(run.id, ""), n == run.a
        rid, own = self._host(n), self._moved(f"{key}|{'a' if first else 'b'}")
        way = self.room.pipes.get(key, {}).get("0" if first else str(len(self._ways(run))))
        if way and not own:
            own = self._inside(way[0 if first else -1])
        if rid is None or not (own or to):
            return None
        self.hosts.setdefault(run.id, set()).add(rid)
        inlet = self.items.get("INLET")
        if not own and inlet and n == self.net.tap:
            at = makeup_tap(self.out[rid].xyz, inlet.rect, 2 * self.bare.get(rid, 0.0))
            if at:
                return at
        return self._on(rid, own[:2], own[2]) if own else self._on(rid, to, self._tier(run.code), run.id)

    def _on(self, rid: int, to: XY | None, tier: float, me: int | None = None) -> XYZ | None:
        """Точка на проложенном участке rid, ближайшая к to. me — участок, который врезается: ему нужно место."""
        if to is None:
            return None
        spots: list[tuple[float, XYZ]] = []
        thick, host = self.bare.get(me, 0.0) if me is not None else 0.0, self.bare.get(rid, 0.0)
        for a, b in pairwise(self.out[rid].xyz):
            size = math.dist(a, b)
            cut = min(max(CLEAR, thick + host + 0.05), size / 2)
            k = max(range(3), key=lambda i: abs(a[i] - b[i]))
            if k == 2 and me is None:
                continue
            lo, hi = min(a[k], b[k]) + cut, max(a[k], b[k]) - cut
            best = min(max((*to, tier)[k], lo), hi)
            more = () if me is None else (round(lo + n * 0.1, 2) for n in range(int((hi - lo) / 0.1 + 1e-6) + 1))
            for v in sorted({best, *more}):
                q = (round(v if k == 0 else a[0], 2), round(v if k == 1 else a[1], 2), round(v if k == 2 else a[2], 2))
                spots.append((abs(q[0] - to[0]) + abs(q[1] - to[1]) + abs(q[2] - tier) / 2 + (k == 2), q))
        if not spots:
            return None
        if me is not None:
            others = [x for x in self.laid if x[3] not in (rid, me)]
            if others:
                ends = np.array([x[:2] for x in others])
                lo_, hi_ = ends.min(1), ends.max(1)
                need = np.array([x[4] for x in others]) + thick + 0.03
                at = np.array([q for _, q in spots])
                gap = np.maximum(np.maximum(lo_[None] - at[:, None], at[:, None] - hi_[None]), 0.0)
                crowd = (np.sqrt((gap * gap).sum(2)) < need[None]).any(1)
                spots = [(d + 4.0 * bool(c), q) for (d, q), c in zip(spots, crowd, strict=True)]
            hot = [x[0] for x in self.heat]                       # здесь трубы уже сталкивались
            spots = [(d + 2.0 * any(all(p[k] - 0.2 < v < q_[k] + 0.2 for k, v in enumerate(q)) for p, q_ in hot), q)
                     for d, q in spots]
        return min(spots)[1]

    def trace(self) -> dict[int, Route]:
        self._ends()
        runs = [r for r in self.net.runs if r.segs]
        main = [r for r in runs if r.kind == MAIN]
        self.pos = {**self._tees(main), **self.fixed}
        gone = {n for n in self.net.sources if n not in self.fixed}      # оборудование не поместилось — трассы нет
        runs = [r for r in runs if r.a not in gone and r.b not in gone]
        for run in sorted((r for r in runs if r.kind == MAIN),
                          key=lambda r: not any(self._is_inlet(n) for n in (r.a, r.b))):
            self._put(run)
        for kind in (SIDE, SPARE):
            for run in runs:                                        # ветвь резервного насоса — внутри его группы
                if run.kind == kind and (kind == SIDE or run.a in self.fixed or run.b in self.fixed):
                    self._put(run)
        self._tanks()
        self._repair()
        self.plan.routes = self.out
        self.plan.clashes = [(self.loop_of.get(h.a, h.a) if isinstance(h.a, int) else h.a,
                              self.loop_of.get(h.b, h.b) if isinstance(h.b, int) else h.b, h.at) for h in self._hits()]
        self.plan.loops = {i: x for i, x in self.loops.items() if i in self.out and x}
        return self.out

    def _put(self, run: Run) -> None:
        """Проложить участок: магистраль — между тройниками, остальные — от врезки в готовую трубу."""
        if run.kind == MAIN:
            self._lay(run, *((*self.pos[n], self._z(n, run.code)) for n in (run.a, run.b)))
            return
        self.hosts.pop(run.id, None)
        ways = self._ways(run)
        hint = {run.a: self._along(ways[0], 0.5) if ways else None,
                run.b: self._along(ways[-1], 0.5) if ways else None}
        ends: dict[Node, XYZ | None] = {
            n: (*self.fixed[n], self._z(n, run.code)) if n in self.fixed else None for n in (run.a, run.b)}
        for n, m in ((run.a, run.b), (run.b, run.a)):
            if ends[n] is None:
                other = ends[m]
                ends[n] = self._attach(n, hint[n] or (other[:2] if other else None) or self._rough(m), run) \
                    or self._loose(n, run, other)
        a, b = ends[run.a], ends[run.b]
        if a is not None and b is not None:
            self._lay(run, a, b)

    def _loose(self, n: Node, run: Run, other: XYZ | None) -> XYZ | None:
        """Конец, к которому ещё ничего не подведено: сразу за узлом подпитки или над оборудованием модуля."""
        it = next((x for x in self._ways(run) if x.kind == "makeup"), None)
        if it is not None:
            p, q = self._pass(it, run)
            if other is not None and math.dist(p, other) > math.dist(q, other):
                p, q = q, p
            k = 0 if p[1] == q[1] else 1
            out = [*q]
            out[k] += math.copysign(LANE, q[k] - p[k])
            return (*self._clamp((out[0], out[1])), q[2])
        rough = self._rough(n)
        return (*rough, self._z(n, run.code)) if rough else None

    # ------------------------------------------------------------------ исправление пересечений
    def _tubes(self) -> list[clash.Tube]:
        """Проложенные трубы для строгой проверки: с местами соединений и своим оборудованием."""
        out: dict[int, clash.Tube] = {}
        at: dict[Node, list[tuple[int, XYZ]]] = {}
        for rid, way in self.out.items():
            run, a, b = self.asked[rid]
            names = [self.net.sources[n].key.rpartition(".")[0] for n in (run.a, run.b) if n in self.net.sources]
            ports = {x.removesuffix("#1") for x in names if "#" in x}
            out[rid] = clash.Tube(rid, way.xyz, self.bare.get(rid, 0.01), {}, frozenset(self._own(run)),
                                  frozenset(ports))
            for n, p in ((run.a, a), (run.b, b)):
                if n not in self.net.sources:
                    at.setdefault(n, []).append((rid, p))
        for ends in at.values():                                   # тройник или общая врезка
            for i, p in ends:
                for j, q in ends:
                    if i != j and math.dist(p, q) < 0.05:
                        out[i].joints.setdefault(j, []).append(p)
        for rid, hosts in self.hosts.items():
            if rid in self.asked and rid in out:
                _, a, b = self.asked[rid]
                for h in hosts & set(out):
                    for p in (a, b):
                        if any(_on_leg(p, *leg) for leg in pairwise(self.out[h].xyz)):
                            out[rid].joints.setdefault(h, []).append(p)
                            out[h].joints.setdefault(rid, []).append(p)
        for m, (key, tap) in enumerate(self.plan.taps.items(), 1):
            t = clash.Tube(-m, tap.xyz, TAP_R, {}, frozenset(), frozenset({key}))
            for h in self.tap_host.get(key, ()):
                t.joints[h] = [tap.xyz[0]]
                out[h].joints[-m] = [tap.xyz[0]]
            out[-m] = t
        k = 10_000
        for rid in list(self.out):                                 # перемычки резервных насосов
            run = self.asked[rid][0]
            for loop in self.loops[rid]:
                k += 1
                out[k] = clash.Tube(k, loop, self.bare.get(rid, 0.01), {rid: [loop[0], loop[-1]]},
                                    frozenset(i.key for i in self._ways(run)))
                out[rid].joints[k] = [loop[0], loop[-1]]
        self.loop_of = {t: next(iter(out[t].joints)) for t in out if t > 10_000}
        return list(out.values())

    def _hits(self) -> list[clash.Hit]:
        return clash.hits(self._tubes(), self.solids)

    def _again(self, rids: list[int]) -> None:
        """Переложить участки и всё, что в них врезано."""
        todo, seen = list(rids), set()
        self.laid = [x for x in self.laid if x[3] not in rids]          # вместе — значит, без оглядки на прежние места
        while todo:
            rid = todo.pop(0)
            if rid in seen or rid not in self.asked:
                continue
            seen.add(rid)
            self.laid = [x for x in self.laid if x[3] != rid]
            self._put(self.asked[rid][0])
            todo += [i for i, h in self.hosts.items() if rid in h]
        self._tanks()

    def _try(self, rids: list[int], n: int) -> int | None:
        """Перекладка с проверкой: если пересечений не стало меньше, всё остаётся как было."""
        was = (dict(self.out), list(self.laid), {k: set(v) for k, v in self.hosts.items()}, dict(self.asked),
               dict(self.plan.taps), dict(self.height), dict(self.pos), dict(self.loops))
        self._again(rids)
        now = len(self._hits())
        if now < n:
            return now
        self.out, self.laid, self.hosts, self.asked, self.plan.taps, self.height, self.pos, self.loops = was
        return None

    def _repair(self) -> None:
        """Пересечения убираются по одному: перекладывается одна из двух труб, затем другая, затем обе; если не
        помогло — сдвигается тройник. Места столкновений дорожают, чтобы следующая попытка пошла иначе."""
        left = TRIES
        fixed = {i for i, k in self.keys.items() if k in self.room.pipes}
        for step in STEPS:
            self.step = step
            found = self._hits()
            if not found:
                return
            for h in found:
                now = self._hits()
                if not any({x.a, x.b} == {h.a, h.b} for x in now):
                    continue
                n = len(now)
                pair = [self.loop_of.get(x, x) if isinstance(x, int) else x for x in (h.a, h.b)]
                own = [i for i in pair if isinstance(i, int) and i in self.asked and i not in fixed]
                own.sort(key=lambda i: (self.asked[i][0].kind == MAIN, self.bare.get(i, 0.0)))
                box = tuple(v - 0.12 for v in h.at), tuple(v + 0.12 for v in h.at)
                self.heat.append((box, TIGHT * 4, False))          # type: ignore[arg-type]
                tap: list[list[int]] = [[]] if any(isinstance(i, int) and i < 0 for i in pair) else []
                for rids in (*tap, *([i] for i in own), *((own, own[::-1]) if len(own) > 1 else ())):
                    left -= 1
                    if self._try(rids, n) is not None:
                        break
                else:
                    left = self._shift_tees(own, n, left)
                if left <= 0:
                    return

    def _shift_tees(self, rids: list[int], n: int, left: int) -> int:
        """Тройники столкнувшихся магистралей — на шаг в сторону или на другой ярус."""
        for rid in rids:
            run = self.asked[rid][0]
            if run.kind != MAIN:
                continue
            for node in (run.a, run.b):
                if node in self.fixed or self.names.get(node, "") in self.room.nodes:
                    continue
                x, y = self.pos[node]
                z = self.height.get(node, self.level)
                near = sorted({e.run for e in self.net.at[node] if e.run in self.asked
                               and self.asked[e.run][0].kind == MAIN})
                k = self.pitch
                for dx, dy, dz in ((k, 0, 0), (-k, 0, 0), (0, k, 0), (0, -k, 0), (0, 0, TIER), (0, 0, -TIER)):
                    to = round(z + dz, 2)
                    if dz and to not in self.tiers:
                        continue
                    was = self.pos[node], self.height.get(node)
                    self.pos[node], self.height[node] = self._clamp((x + dx, y + dy)), to
                    left -= 1
                    if self._try(near, n) is not None:
                        return left
                    self.pos[node] = was[0]
                    if was[1] is not None:
                        self.height[node] = was[1]
                    if left <= 0:
                        return left
        return left

    def _tanks(self) -> None:
        """Подводка к расширительным бакам: от обратного трубопровода контура к штуцеру сверху бака."""
        ports = {ins.meta.get("key"): node["in"] for ins, node in self.net._ports
                 if ins.block in ("ITP_BAK_RASSH", "ITP_UPD")}
        self.laid = [x for x in self.laid if x[3] >= 0 or x[3] <= -1000]
        self.plan.taps, self.tap_host = {}, {}
        for key, it in self.items.items():
            rid = self.net.at[ports[key]][0].run if it.kind in ("tank", "upd") and key in ports else -1
            top = round(it.h + TANK_UP, 2)
            if rid not in self.out or top > self.level:
                continue
            run = self.net.runs[rid]
            x, y = self._along(it, 0.5)
            end = (round(x, 2), round(y, 2), top)
            name = f"tank|{key}"
            own = self._moved(f"{name}|a")
            a = self._on(rid, own[:2], own[2]) if own else self._on(rid, end[:2], self._tier(run.code), -1)
            self.tap_host[key] = {rid}
            if a is None:
                continue
            sec = self._section(run, name, 0, a, end)               # цена касания — по трубе контура, с запасом
            leg = next((q for q in pairwise(self.out[rid].xyz) if _on_leg(a, *q)), None)
            if leg:
                sec.a = End("tap", f"{name}|a", max(range(3), key=lambda k: abs(leg[0][k] - leg[1][k])))
            way = tidy([*sec.points, (end[0], end[1], round(it.h, 2))])
            self.laid += [(p, q, TAP_R, -1 - len(self.plan.taps), TAP_R) for p, q in pairwise(way)]
            length = sum(math.dist(p, q) for p, q in pairwise(way))
            self.plan.taps[key] = Route(_tidy([(p[0], p[1]) for p in way]), round(length, 2), max(0, len(way) - 2), way,
                                        name, [sec])

    def _rough(self, n: Node) -> XY | None:
        """Примерное место узла, пока его труба не проложена: оборудование модуля рядом."""
        for e in self.net.at[n]:
            it = next((x for k, x in self.items.items() if k.split(".")[0] == e.module), None)
            if it is not None:
                return self._clamp(self._along(it, 0.5))
        return None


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


def makeup_tap(way: list[XYZ], rect: tuple[float, float, float, float], od: float) -> XYZ | None:
    """Врезка подпитки в обратный трубопровод узла ввода: после расходомера по ходу воды, до вводной задвижки
    (п. 21 Правил № 1034). way — по ходу воды, od — наружный диаметр трубы, м."""
    n = inside(way, rect)
    if n is None:
        return None
    a, b = way[n], way[n + 1]
    size, back = math.dist(a, b), TAP_GATE + 2 * od
    if size < 2 * back:
        return None
    return tuple(round(b[k] + (a[k] - b[k]) * back / size, 2) for k in range(3))       # type: ignore[return-value]


def spare_loop(it: Any, a: XYZ, b: XYZ) -> list[XYZ]:
    """Перемычка ко второму насосу группы — от концов отрезка a–b, на котором стоит первый."""
    far = round(it.rect[2 if it.rot else 3] - it.one / 2, 2)
    return [a, (far, a[1], a[2]), (far, b[1], b[2]), b] if it.rot else [a, (a[0], far, a[2]), (b[0], far, b[2]), b]


def _on_leg(p: XYZ, a: XYZ, b: XYZ) -> bool:
    return all(min(a[k], b[k]) - 0.011 <= p[k] <= max(a[k], b[k]) + 0.011 for k in range(3))


def _tidy(pts: list[XY]) -> list[XY]:
    """Без нулевых отрезков и лишних точек на прямой."""
    out: list[XY] = []
    for x, y in pts:
        p = (round(x, 2), round(y, 2))
        if out and out[-1] == p:
            continue
        if len(out) > 1 and ((out[-1][0] == out[-2][0] == p[0]) or (out[-1][1] == out[-2][1] == p[1])):
            out[-1] = p
            continue
        out.append(p)
    return out


def trace(net: Network, plan: Any, radius: dict[int, tuple[float, float]] | None = None,
          keys: dict[int, str] | None = None) -> dict[int, Route]:
    """Трассы участков. Если ни помещение, ни сеть труб не изменились, берутся прежние: поиск пути — самая долгая
    часть сборки, а правка чисел трассы обычно не меняет."""
    sig = repr((plan.room, [(i.key, i.kind, i.x, i.y, i.rot, i.l, i.b, i.h, i.count, i.src, i.gab) for i in plan.items],
                [(r.id, r.kind, r.code, r.module, r.a, r.b, bool(r.segs),
                  [(i.block, i.meta.get("module"), i.meta.get("key")) for i in r.inserts]) for r in net.runs],
                [(n, s.key) for n, s in net.sources.items()],
                [(n, [(e.run, e.kind, e.module) for e in es]) for n, es in net.at.items()],
                [(i.block, i.meta.get("key"), p) for i, p in net._ports], sorted((radius or {}).items()),
                sorted((keys or {}).items())))
    if sig not in _TRACED:
        routes = _Tracer(net, plan, radius, keys).trace()
        if len(_TRACED) >= 8:
            del _TRACED[next(iter(_TRACED))]
        _TRACED[sig] = routes, plan.taps, plan.loops, plan.clashes
    plan.routes, plan.taps, plan.loops, plan.clashes = _TRACED[sig]
    return plan.routes


_TRACED: dict[str, tuple[dict[int, Route], dict[str, Route], dict[int, list[list[XYZ]]], list[Any]]] = {}
