"""Трассы трубопроводов на плане ИТП: какой участок схемы где проходит и сколько в нём метров.

Концы участка — патрубки оборудования, ввод и выходы к системам; тройник ставится там, где сумма расстояний до
соседей наименьшая. Между концами труба идёт под потолком параллельно стенам, к оборудованию опускается.
Это предварительная трассировка для длин и плана, а не монтажный чертёж: перепады высот, опоры и уклоны не
прорабатываются. Выходы к системам — у ближайшей стены (допущение: стояки программе не известны).
"""
from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise
from typing import Any

from .network import MAIN, SPARE, STUB, Network, Node, Run

XY = tuple[float, float]
TOP_GAP = 0.4                  # ось труб ниже потолка, м
LEVEL_MAX = 2.5                # но не выше этой отметки
WALL_GAP = 0.2                 # ось трубы от стены, м
PITCH = 0.2                    # между осями параллельных труб, м
MIN_LEN = 0.3
# патрубки ТО: доля длины и доля глубины аппарата
PORTS = {"p_in": (0.2, 0.3), "p_out": (0.4, 0.7), "s_out": (0.6, 0.3), "s_in": (0.8, 0.7)}
ACROSS = {"Т1": 0.25, "Т2": 0.75}       # подающий и обратный через узел ввода — рядом, а не друг на друге


@dataclass
class Route:
    points: list[XY]
    length: float
    bends: int


class _Tracer:
    def __init__(self, net: Network, plan: Any):
        self.net, self.plan, self.room = net, plan, plan.room
        self.items = {i.key: i for i in plan.items if i.x is not None}
        self.level = max(0.5, min(LEVEL_MAX, self.room.h - TOP_GAP))
        self.fixed: dict[Node, XY] = {}
        self.drop: dict[Node, float] = {}
        self.segs: list[tuple[XY, XY]] = []
        self.exits: list[XY] = []
        self.out: dict[int, Route] = {}

    # ------------------------------------------------------------------ концы и точки прохода
    def _clamp(self, p: XY) -> XY:
        r = self.room
        return (round(min(max(p[0], WALL_GAP), r.l - WALL_GAP), 2), round(min(max(p[1], WALL_GAP), r.b - WALL_GAP), 2))

    def _along(self, item: Any, share: float, across: float = 0.5) -> XY:
        x0, y0, x1, y1 = item.rect
        kx, ky = (across, share) if y1 - y0 > x1 - x0 else (share, across)
        return x0 + (x1 - x0) * kx, y0 + (y1 - y0) * ky

    def _down(self, item: Any) -> float:
        return max(0.0, self.level - item.h / 2)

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
                    self.fixed[n], self.drop[n] = self._along(it, *PORTS[port]), self._down(it)
            elif name == "INLET":
                a = i.at + i.width * (0.25 if port == "Т1" else 0.75)
                self.fixed[n] = {"W": (0.0, a), "E": (r.l, a), "S": (a, 0.0), "N": (a, r.b)}[i.wall]
        for run in self.net.runs:                                   # выходы к системам — у ближайшей стены
            if run.kind == SPARE:
                continue
            for n in (run.a, run.b):
                if n in self.net.sources and n not in self.fixed and "#" not in self.net.sources[n].key:
                    near = self._ways(run)
                    start = self._along(near[-1], 0.5) if near else self._other(run, n)
                    if start is not None:
                        self.fixed[n] = self._exit(start)

    def _other(self, run: Run, n: Node) -> XY | None:
        """Куда идёт участок от выхода: другой конец, а если там тройник — ближайшее оборудование модуля."""
        m = run.b if n == run.a else run.a
        if m in self.fixed:
            return self.fixed[m]
        it = next((x for k, x in self.items.items() if k.split(".")[0] == run.module), None)
        return self._along(it, 0.5) if it is not None else None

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
                           for e in [*self.exits, *self.fixed.values()])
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
        return pos

    # ------------------------------------------------------------------ прокладка
    def _cost(self, pts: list[XY]) -> float:
        cost = 0.0
        hard = [(o.x, o.y, o.x + o.l, o.y + o.b) for o in self.room.obstacles if not o.pit]
        for a, b in pairwise(pts):
            cost += abs(a[0] - b[0]) + abs(a[1] - b[1])
            x0, x1, y0, y1 = min(a[0], b[0]), max(a[0], b[0]), min(a[1], b[1]), max(a[1], b[1])
            cost += 50 * sum(x0 < r[2] and x1 > r[0] and y0 < r[3] and y1 > r[1] for r in hard)
            vert = a[0] == b[0]
            wall, size = (a[0], self.room.l) if vert else (a[1], self.room.b)
            if not WALL_GAP - 0.01 <= wall <= size - WALL_GAP + 0.01:     # вдоль самой стены трубы не ведём
                cost += 10 * (x1 - x0 + y1 - y0)
            for c, d in self.segs:                                  # рядом с другой трубой — только через PITCH
                if (c[0] == d[0]) != vert or c == d:
                    continue
                k = 0 if vert else 1
                if abs(a[k] - c[k]) < PITCH - 0.01:
                    lo = max(min(a[1 - k], b[1 - k]), min(c[1 - k], d[1 - k]))
                    hi = min(max(a[1 - k], b[1 - k]), max(c[1 - k], d[1 - k]))
                    cost += 4 * max(0.0, hi - lo)
        return cost + 0.3 * max(0, len(pts) - 2)

    def _path(self, a: XY, b: XY) -> list[XY]:
        """Самая дешёвая из ломаных с одним или двумя поворотами."""
        r = self.room
        ways = [[a, (b[0], a[1]), b], [a, (a[0], b[1]), b]]
        n = int((r.l - 2 * WALL_GAP) / PITCH)
        ways += [[a, (x, a[1]), (x, b[1]), b] for x in (round(WALL_GAP + k * PITCH, 2) for k in range(n + 1))]
        n = int((r.b - 2 * WALL_GAP) / PITCH)
        ways += [[a, (a[0], y), (b[0], y), b] for y in (round(WALL_GAP + k * PITCH, 2) for k in range(n + 1))]
        return min((_tidy(w) for w in ways), key=self._cost)

    def _lay(self, run: Run, a: XY, b: XY) -> None:
        pts, length = [a], self.drop.get(run.a, 0.0) + self.drop.get(run.b, 0.0)
        bends = 2 * sum(n in self.drop for n in (run.a, run.b))
        for it in self._ways(run):                                  # опуск к оборудованию, проход через него, подъём
            side = ACROSS.get(run.code, 0.5)
            ends = sorted((self._along(it, 0.1, side), self._along(it, 0.9, side)),
                          key=lambda p: abs(p[0] - pts[-1][0]) + abs(p[1] - pts[-1][1]))
            pts += self._path(pts[-1], ends[0])[1:] + [ends[1]]
            if it.kind != "inlet":
                length, bends = length + 2 * self._down(it), bends + 4
        pts = _tidy(pts + self._path(pts[-1], b)[1:])
        self.segs += list(pairwise(pts))
        length += sum(abs(p[0] - q[0]) + abs(p[1] - q[1]) for p, q in pairwise(pts))
        self.out[run.id] = Route(pts, round(max(MIN_LEN, length), 2), bends + max(0, len(pts) - 2))

    def _attach(self, n: Node, to: XY | None) -> XY | None:
        """Точка врезки в уже проложенную трубу, на которой стоит узел n, — ближайшая к to."""
        rid = next((e.run for e in self.net.at[n] if e.kind != STUB and e.run in self.out), None)
        if rid is None or to is None:
            return None
        best: tuple[float, XY] | None = None
        for a, b in pairwise(self.out[rid].points):
            q = (min(max(to[0], min(a[0], b[0])), max(a[0], b[0])), min(max(to[1], min(a[1], b[1])), max(a[1], b[1])))
            d = abs(q[0] - to[0]) + abs(q[1] - to[1])
            if best is None or d < best[0]:
                best = (d, q)
        return best[1] if best else None

    def trace(self) -> dict[int, Route]:
        self._ends()
        runs = [r for r in self.net.runs if r.segs]
        main = [r for r in runs if r.kind == MAIN]
        pos = {**self._tees(main), **self.fixed}
        gone = {n for n in self.net.sources if n not in self.fixed}      # оборудование не поместилось — трассы нет
        for run in main:
            if run.a not in gone and run.b not in gone:
                self._lay(run, pos[run.a], pos[run.b])
        side = [r for r in runs if r.kind not in (MAIN, SPARE)]
        for run in [*side, *(r for r in runs if r.kind == SPARE)]:
            if run.kind == SPARE and not any(n in self.fixed for n in (run.a, run.b)):
                continue                                            # ветвь резервного насоса — внутри его группы
            if run.a in gone or run.b in gone:
                continue
            ways = self._ways(run)
            hint = {run.a: self._along(ways[0], 0.5) if ways else None,
                    run.b: self._along(ways[-1], 0.5) if ways else None}
            ends: dict[Node, XY | None] = {n: self.fixed.get(n) for n in (run.a, run.b)}
            for n, m in ((run.a, run.b), (run.b, run.a)):
                if ends[n] is None:
                    ends[n] = self._attach(n, hint[n] or ends[m] or self._rough(m)) or self._rough(n)
            a, b = ends[run.a], ends[run.b]
            if a is not None and b is not None:
                self._lay(run, a, b)
        return self.out

    def _rough(self, n: Node) -> XY | None:
        """Примерное место узла, пока его труба не проложена: оборудование модуля рядом."""
        for e in self.net.at[n]:
            it = next((x for k, x in self.items.items() if k.split(".")[0] == e.module), None)
            if it is not None:
                return self._clamp(self._along(it, 0.5))
        return None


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


def trace(net: Network, plan: Any) -> dict[int, Route]:
    return _Tracer(net, plan).trace()
