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

from .network import MAIN, SPARE, STUB, Network, Node, Run
from .pathfind import Box, find, tidy

XY = tuple[float, float]
XYZ = tuple[float, float, float]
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
REFINE = 3                     # проходов исправления трасс
WALL_OUT = 0.3                 # от стены до первого поворота трубы, м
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


def front_end(it: Any, room: Any) -> int:
    """Торец теплообменника с патрубками: 0 — у начала координат, 1 — у другого конца; где больше места."""
    x0, y0, x1, y1 = it.rect
    lo, hi = (y0, room.b - y1) if y1 - y0 > x1 - x0 else (x0, room.l - x1)
    return 0 if lo > hi else 1


class _Tracer:
    def __init__(self, net: Network, plan: Any, radius: dict[int, float] | None = None,
                 keys: dict[int, str] | None = None):
        self.keys = keys or {}                            # участок → устойчивое имя
        self.radius = radius or {}                        # участок → радиус с изоляцией, м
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
        self.laid: list[tuple[XYZ, XYZ, float, int]] = []  # отрезок, радиус с изоляцией, участок
        self.asked: dict[int, tuple[Run, XYZ, XYZ]] = {}   # участок → между чем его вели
        boxes = [(i.rect, i.h) for i in self.items.values() if i.kind not in ("panel", "inlet")]
        self.solid: list[Box] = [((r[0] - 0.05, r[1] - 0.05, 0.0), (r[2] + 0.05, r[3] + 0.05, h + 0.1))
                                 for r, h in boxes]
        self.solid += [((o.x - 0.1, o.y - 0.1, 0.0), (o.x + o.l + 0.1, o.y + o.b + 0.1, self.room.h))
                       for o in self.room.obstacles if not o.pit]
        # проходы у оборудования: ниже двух метров труба занимает их только в крайнем случае
        self.passes: list[Box] = [((z.rect[0], z.rect[1], 0.0), (z.rect[2], z.rect[3], HEAD_ROOM))
                                  for z in plan.zones]
        self.exits: list[XY] = []
        self.out: dict[int, Route] = {}
        self.names = self._tee_names()
        # места сдвинутых труб заняты заранее: проложенные раньше них обойдут
        self.laid = [(self._inside(p), self._inside(q), self.radius.get(rid, 0.0), rid)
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
        kx, ky = (across, share) if y1 - y0 > x1 - x0 else (share, across)
        return x0 + (x1 - x0) * kx, y0 + (y1 - y0) * ky

    def _hx_port(self, it: Any, port: str) -> tuple[XYZ, XY]:
        """Патрубок на плите и точка поворота: плита — с того торца, где свободнее."""
        across, up, out = PORTS[port]
        x0, y0, x1, y1 = it.rect
        wide, end = y1 - y0 > x1 - x0, front_end(it, self.room)
        sign = 1 if end else -1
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
                        self.exits.append(at)
                        self._through(n, at, z)
                        continue
                    near = self._ways(run)
                    start = self._along(near[-1], 0.5) if near else self._other(run, n)
                    if start is not None:
                        self._through(n, self._exit(start), self._tier(run.code))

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

    def _exit(self, p: XY) -> XY:
        r = self.room
        walls = sorted(((p[0], "W"), (r.l - p[0], "E"), (p[1], "S"), (r.b - p[1], "N")))
        for _, w in walls:
            size = r.b if w in "WE" else r.l
            at = p[1] if w in "WE" else p[0]
            for k in range(1, 60):
                a = at + (k // 2) * PITCH * (1 if k % 2 else -1)
                q = {"W": (0.0, a), "E": (r.l, a), "S": (a, 0.0), "N": (a, r.b)}[w]
                busy = any(abs(q[0] - e[0]) + abs(q[1] - e[1]) < PITCH - 0.01
                           for e in [*self.exits, *(f[:2] for f in self.face.values())])
                door = any(d.wall == w and d.at - 0.1 < a < d.at + d.width + 0.1 for d in r.doors)
                if WALL_GAP <= a <= size - WALL_GAP and not busy and not door:
                    self.exits.append((round(q[0], 2), round(q[1], 2)))
                    return self.exits[-1]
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
        taken: list[XY] = []
        for n, p in pos.items():                                    # тройники разных труб — не в одной точке
            q, k = self._clamp(p), 0
            while any(abs(q[0] - t[0]) + abs(q[1] - t[1]) < PITCH - 0.01 for t in taken) and k < 40:
                k += 1
                step = ((k + 3) // 4) * PITCH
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

    def _go(self, run: Run, a: XYZ, b: XYZ) -> list[XYZ]:
        r, own = self.room, self._tier(run.code)
        stubs = [(f, (*self.fixed[n], f[2]), 0.0, -1) for n, f in self.face.items() if n not in (run.a, run.b)]
        me, w = self.radius.get(run.id, 0.0), self.wall
        busy = [*self.solid, *(((min(p[0], q[0]) - c, min(p[1], q[1]) - c, min(p[2], q[2]) - c),
                                (max(p[0], q[0]) + c, max(p[1], q[1]) + c, max(p[2], q[2]) + c))
                               for p, q, other, _ in (*self.laid, *stubs)
                               for c in (max(CLEAR, me + other + PIPE_GAP) if other else CLEAR,))]
        soft: list[Box] = [((p[0] - me, p[1] - me, 0.0), (q[0] + me, q[1] + me, q[2] + me)) for p, q in self.passes]
        low = self.tiers[-1]
        return find(a, b, (w, w, 0.1), (r.l - w, r.b - w, self.level), GRID, busy,
                    lambda z: 1.0 if abs(z - own) < 0.01 else 1.3 if z > low - 0.01 else 4.0,
                    [*self.tiers, *(k * GRID for k in range(1, int(low / GRID)))], soft=soft)

    def _section(self, run: Run, key: str, n: int, a: XYZ, b: XYZ) -> Section:
        own = self.room.pipes.get(key, {}).get(str(n))
        way = [self._inside(p) for p in own] if own else []
        fixed = len(tidy(way)) > 1
        return Section(n, refit(way, a, b) if fixed else self._go(run, a, b), fixed, End(), End())

    def _lay(self, run: Run, a: XYZ, b: XYZ) -> None:
        code, key = run.code, self.keys.get(run.id, "")
        secs: list[Section] = []
        self.laid = [x for x in self.laid if x[3] != run.id]
        way: list[XYZ] = [self.face[run.a], a] if run.a in self.face else [a]
        for it in self._ways(run):                                  # опуск к оборудованию, проход через него, подъём
            p, q = self._pass(it, code)
            here = way[-1]
            ends = (p, q) if math.dist(here, p) + math.dist(q, b) <= math.dist(here, q) + math.dist(p, b) else (q, p)
            secs.append(self._section(run, key, len(secs), way[-1], ends[0]))
            way += [*secs[-1].points[1:], ends[1]]
        secs.append(self._section(run, key, len(secs), way[-1], b))
        way += secs[-1].points[1:]
        if run.b in self.face:
            way.append(self.face[run.b])
        way = tidy(way)
        self.laid += [(p, q, self.radius.get(run.id, 0.0), run.id) for p, q in pairwise(way)]
        self.asked[run.id] = (run, a, b)
        secs[0].a, secs[-1].b = self._end(run, run.a, "a"), self._end(run, run.b, "b")
        flat = _tidy([(x, y) for x, y, _ in way])
        length = sum(math.dist(p, q) for p, q in pairwise(way))
        self.out[run.id] = Route(flat, round(max(MIN_LEN, length), 2), max(0, len(way) - 2), way, key, secs)

    def _pass(self, it: Any, code: str) -> tuple[XYZ, XYZ]:
        """Концы трубы, проходящей через предмет вдоль него; у насоса — с выносом на фланцы и арматуру."""
        if it.kind == "pump":                                       # у пары насосов — ось первого, у стены
            z = PLINTH + (it.gab.axis if it.gab and it.gab.axis else it.h / 4)
            side, out = it.one / 2 / it.b, PUMP_OUT / it.l
        elif it.kind == "inlet":
            z, side, out = min(INLET_Z.get(code, 1.0), self.level), ACROSS.get(code, 0.5), -0.05
        else:
            z, side, out = it.h / 2, 0.5, -0.1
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
        if own:
            return None if rid is None else self._on(rid, own[:2], own[2])
        return None if rid is None or to is None else self._on(rid, to, self._tier(run.code))

    def _on(self, rid: int, to: XY, tier: float) -> XYZ | None:
        """Точка на проложенном участке rid, ближайшая к to."""
        best: tuple[float, XYZ] | None = None
        for a, b in pairwise(self.out[rid].xyz):
            if a[2] != b[2]:
                continue
            cut = min(CLEAR, math.dist(a, b) / 2)
            q = [min(max(to[k], min(a[k], b[k]) + (cut if a[k] != b[k] else 0)),
                     max(a[k], b[k]) - (cut if a[k] != b[k] else 0)) for k in (0, 1)]
            d = abs(q[0] - to[0]) + abs(q[1] - to[1]) + abs(a[2] - tier) / 2
            if best is None or d < best[0]:
                best = (d, (round(q[0], 2), round(q[1], 2), a[2]))
        return best[1] if best else None

    def trace(self) -> dict[int, Route]:
        self._ends()
        runs = [r for r in self.net.runs if r.segs]
        main = [r for r in runs if r.kind == MAIN]
        pos = {**self._tees(main), **self.fixed}
        gone = {n for n in self.net.sources if n not in self.fixed}      # оборудование не поместилось — трассы нет
        for run in sorted(main, key=lambda r: not any(self._is_inlet(n) for n in (r.a, r.b))):
            if run.a not in gone and run.b not in gone:
                self._lay(run, *((*pos[n], self._z(n, run.code)) for n in (run.a, run.b)))
        self._refine([r.id for r in main if r.id in self.out])
        side = [r for r in runs if r.kind not in (MAIN, SPARE)]
        for run in [*side, *(r for r in runs if r.kind == SPARE)]:
            if run.kind == SPARE and not any(n in self.fixed for n in (run.a, run.b)):
                continue                                            # ветвь резервного насоса — внутри его группы
            if run.a in gone or run.b in gone:
                continue
            ways = self._ways(run)
            hint = {run.a: self._along(ways[0], 0.5) if ways else None,
                    run.b: self._along(ways[-1], 0.5) if ways else None}
            ends: dict[Node, XYZ | None] = {
                n: (*self.fixed[n], self._z(n, run.code)) if n in self.fixed else None for n in (run.a, run.b)}
            for n, m in ((run.a, run.b), (run.b, run.a)):
                if ends[n] is None:
                    other = ends[m]
                    rough = self._rough(n)
                    ends[n] = self._attach(n, hint[n] or (other[:2] if other else None) or self._rough(m), run) \
                        or ((*rough, self._z(n, run.code)) if rough else None)
            a, b = ends[run.a], ends[run.b]
            if a is not None and b is not None:
                self._lay(run, a, b)
        self._refine([r.id for r in runs if r.kind != MAIN and r.id in self.out])
        self._tanks()
        self.plan.routes = self.out
        return self.out

    def _clashes(self, rid: int) -> int:
        """Сколько раз участок задевает чужие трубы, кроме мест у его концов."""
        way, me = self.out[rid].xyz, self.radius.get(rid, 0.0)
        others = [x for x in self.laid if x[3] != rid]
        if not others:
            return 0
        ends = np.array([x[:2] for x in others])                    # трубы × 2 конца × 3 координаты
        lo, hi = ends.min(1), ends.max(1)
        need = np.maximum(me + np.array([x[2] for x in others]), 0.05) - 1e-6
        out = 0
        for a, b in pairwise(way):
            gap = np.maximum(np.maximum(lo - np.maximum(a, b), np.minimum(a, b) - hi), 0.0)
            for n in np.flatnonzero(np.sqrt((gap * gap).sum(1)) < need):
                c, d = others[n][:2]
                at = [min(max(min(a[k], b[k]), min(c[k], d[k])), max(a[k], b[k])) for k in range(3)]
                out += min(math.dist(at, e) for e in (way[0], way[-1])) > 0.4
        return out

    def _refine(self, ids: list[int]) -> None:
        """Участок, задевший соседей, прокладывается заново, когда места остальных уже известны."""
        for _ in range(REFINE):
            bad = [i for i in ids if self._clashes(i)]
            if not bad:
                return
            for i in bad:
                was, laid, n = self.out[i], self.laid, self._clashes(i)
                self.laid = [x for x in laid if x[3] != i]
                self._lay(*self.asked[i])
                if self._clashes(i) >= n:
                    self.out[i], self.laid = was, laid

    def _tanks(self) -> None:
        """Подводка к расширительным бакам: от обратного трубопровода контура к штуцеру сверху бака."""
        ports = {ins.meta.get("key"): node["in"] for ins, node in self.net._ports if ins.block == "ITP_BAK_RASSH"}
        for key, it in self.items.items():
            rid = self.net.at[ports[key]][0].run if it.kind == "tank" and key in ports else -1
            top = round(it.h + TANK_UP, 2)
            if rid not in self.out or top > self.level:
                continue
            run = self.net.runs[rid]
            x, y = self._along(it, 0.5)
            end = (round(x, 2), round(y, 2), top)
            name = f"tank|{key}"
            own = self._moved(f"{name}|a")
            a = self._on(rid, own[:2], own[2]) if own else self._on(rid, end[:2], self._tier(run.code))
            if a is None:
                continue
            sec = self._section(run, name, 0, a, end)
            leg = next((q for q in pairwise(self.out[rid].xyz) if _on_leg(a, *q)), None)
            if leg:
                sec.a = End("tap", f"{name}|a", max(range(3), key=lambda k: abs(leg[0][k] - leg[1][k])))
            way = tidy([*sec.points, (end[0], end[1], round(it.h, 2))])
            self.laid += [(p, q, 0.02, -1) for p, q in pairwise(way)]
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


def trace(net: Network, plan: Any, radius: dict[int, float] | None = None,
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
        _TRACED[sig] = routes, plan.taps
    plan.routes, plan.taps = _TRACED[sig]
    return plan.routes


_TRACED: dict[str, tuple[dict[int, Route], dict[str, Route]]] = {}
