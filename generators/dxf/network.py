"""Участки трубопроводов: труба делится тройниками и аппаратами, а не модулями сборки.

По полилиниям и вставкам листа строится граф. Арматура, насосы и марка в разрыве трубу не прерывают;
теплообменник прерывает. Расходы — из баланса масс в узлах, температуры — из смешения по ходу воды,
каждый режим (Р1 и точка излома) считается по всей схеме целиком, поэтому цифры на стыке модулей
сходятся. Участок — труба с одним обозначением, расходом и температурой.

В баланс не входят три линии, они тройником магистраль не делят:
подпитка (работает периодически), циркуляция ГВС (при наибольшем водоразборе не добавляется к расходу —
так же посчитаны теплообменники) и резервная ветвь насоса или теплообменника.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from itertools import pairwise

from .calcparams import DT_CIRC, K_FLOW, Hydro
from .drawing import Drawing, InsertP
from .geometry import Point
from .manifest import Manifest

HX = "ITP_TO_PLAST"
NO_FLOW = {"ITP_UZEL", "ITP_STRELKA", "ITP_VYNOSKA"}
REGIMES = (("P1", "Р1"), ("P2", "излом графика"))
MAIN, SIDE, SPARE, STUB = range(4)      # в балансе; подпитка и циркуляция; резервная ветвь; отвод к прибору
EPS = 1e-6

Node = tuple[float, float]


@dataclass
class Edge:
    a: Node
    b: Node
    code: str
    module: str
    ins: InsertP | None = None          # арматура в разрыве трубы; None — отрезок трубы
    kind: int = MAIN
    makeup: bool = False                # линия подпитки
    flow: dict[str, float | None] = field(default_factory=dict)     # режим → т/ч, плюс — от a к b
    run: int = -1

    def other(self, n: Node) -> Node:
        return self.b if n == self.a else self.a


@dataclass
class Run:
    """Участок трубопровода между тройниками и аппаратами."""
    id: int
    code: str
    module: str
    modules: list[str]
    segs: list[list[float]]
    flow: dict[str, tuple[float | None, float | None]]     # режим → (G, т/ч; t, °C)
    start: str
    end: str
    note: str
    kind: int = MAIN
    a: Node = (0.0, 0.0)                # концы на схеме до сдвига на лист
    b: Node = (0.0, 0.0)
    twin: int | None = None             # для резервной ветви — участок рабочей
    inserts: list[InsertP] = field(default_factory=list)   # по ходу воды

    def design(self) -> tuple[float | None, float | None, str]:
        """Расход и температура в режиме с наибольшим расходом — по ним DN и скорость."""
        best: tuple[float | None, float | None, str] = (None, None, "")
        for rid, name in REGIMES:
            g, t = self.flow.get(rid, (None, None))
            if (g or 0) > (best[0] or 0) * (1 + EPS) or not best[2]:
                best = (g, t, name)
        return best

    @property
    def t_max(self) -> float | None:
        return max((t for _, t in self.flow.values() if t is not None), default=None)


@dataclass
class Source:
    """Вода, поступающая в узел (g > 0) или уходящая из него (g < 0)."""
    key: str                            # устойчивое имя конца: «C1.hx#1.p_out», «INLET.Т1»
    label: str
    g: dict[str, float | None]          # None — из баланса
    t: dict[str, float]
    after: Node | None = None           # I ступень ГВС: t выхода = t в узле after − cooling/G
    cooling: float = 0.0


class Network:
    def __init__(self, d: Drawing, man: Manifest, hydro: Hydro):
        self.d, self.man, self.h = d, man, hydro
        self.edges: list[Edge] = []
        self.at: dict[Node, list[Edge]] = defaultdict(list)
        self.sources: dict[Node, Source] = {}
        self.spare_ports: dict[Node, Node] = {}      # патрубок резервного аппарата → тот же у рабочего
        self.runs: list[Run] = []
        self.tap: Node | None = None                 # откуда берётся подпитка
        self.temp: dict[str, dict[Node, float]] = {}
        self._ports: list[tuple[InsertP, dict[str, Node]]] = [
            (i, {n: _node(i.pl.point(p.pos)) for n, p in man.block(i.block).ports.items() if p.kind == "pipe"
                 or p.kind == "process"}) for i in d.inserts if i.block not in NO_FLOW]
        self._graph()
        self._sources()
        self._classify()
        for rid, _ in REGIMES:
            self._balance(rid)
            self.temp[rid] = self._temperatures(rid)
        self._makeup()
        self._runs()

    def shift(self, dx: float, dy: float) -> None:
        for r in self.runs:
            r.segs = [[x0 + dx, y0 + dy, x1 + dx, y1 + dy] for x0, y0, x1, y1 in r.segs]

    # ------------------------------------------------------------------ граф
    def _graph(self) -> None:
        pipes = [p for p in self.d.polys if p.kind == "pipe" and p.code]
        points = {_node(q) for p in pipes for q in (p.points[0], p.points[-1])}
        points |= {n for _, ports in self._ports for n in ports.values()}
        by_x: dict[float, list[Node]] = defaultdict(list)
        by_y: dict[float, list[Node]] = defaultdict(list)
        for n in points:
            by_x[n[0]].append(n)
            by_y[n[1]].append(n)
        for p in pipes:
            for a, b in ((_node(a), _node(b)) for a, b in p.segments()):
                if a == b:
                    continue
                line = by_x[a[0]] if a[0] == b[0] else by_y[a[1]] if a[1] == b[1] else []
                mid = sorted((n for n in line if n not in (a, b) and _between(n, a, b)), key=lambda n: _dist(a, n))
                for u, v in pairwise([a, *mid, b]):
                    self._add(Edge(u, v, str(p.code), p.meta.get("module") or "MAINS"))
        for ins, ports in self._ports:
            if ins.block != HX and len(ports) == 2:
                u, v = ports.values()
                code = next((e.code for n in (u, v) for e in self.at[n]), ins.meta.get("pipe") or "")
                self._add(Edge(u, v, ins.meta.get("pipe") or code, ins.meta.get("module") or "MAINS", ins))

    def _add(self, e: Edge) -> None:
        self.edges.append(e)
        self.at[e.a].append(e)
        self.at[e.b].append(e)

    # ------------------------------------------------------------------ исходные расходы и температуры
    def _sources(self) -> None:
        units: dict[str, int] = defaultdict(int)
        for ins, _ in self._ports:
            if ins.block == HX:
                units[ins.meta.get("key") or ""] += 1
        first: dict[str, dict[str, Node]] = {}
        for ins, ports in self._ports:
            if ins.block != HX:
                continue
            key, unit = ins.meta.get("key") or "", ins.meta.get("unit", 1)
            n = units[key]
            half = n > 1 and self._redundancy(key.split(".")[0]) == "2x50"
            if unit == 1:
                first[key] = ports
            elif not half:
                self.spare_ports.update({ports[k]: first[key][k] for k in ports})
            self._hx(key, ports, 1 / n if half else 1.0, f" № {unit}" if n > 1 else "", unit)
        busy = {n for _, ports in self._ports for n in ports.values()}
        for p in self.d.polys:
            if p.kind != "pipe" or not p.code:
                continue
            for q in (_node(p.points[0]), _node(p.points[-1])):
                if len(self.at[q]) == 1 and q not in busy:
                    src = self._open_end(p.meta.get("module") or "", p.code, bool(p.meta.get("open_end")))
                    if src:
                        self.sources[q] = src

    def _redundancy(self, module: str) -> str:
        if module in self.h.circ:
            return self.h.circ[module].c.hx_redundancy
        return self.h.zones[module].hx_redundancy if module in self.h.zones else ""

    def _hx(self, key: str, ports: dict[str, Node], k: float, unit: str, num_: int) -> None:
        """Патрубки теплообменника: на входе вода уходит из сети труб, на выходе — приходит с новой t."""
        module, _, role = key.partition(".")
        h, hx = self.h, self.h.hx_of(key)
        if hx is None:
            return
        after, cooling = None, 0.0
        g1: dict[str, float] = {}
        g2: dict[str, float] = {}
        t1: dict[str, float] = {}
        t2: dict[str, float] = {}
        if module in h.circ:
            for rid, r in h.circ[module].regimes.items():
                g1[rid], t1[rid], g2[rid], t2[rid] = r.g_net, r.tau2, r.g_sec, r.t1
        else:
            z = h.zones[module]
            own = {"P1": z.g_net_p1, "P2": z.g_net_break}
            for rid, _ in REGIMES:
                g1[rid], t1[rid], g2[rid], t2[rid] = own[rid], z.tg2_net, z.g_hot, hx.th2
            if role == "hx_stage1":      # вся обратная вода отопления и II ступеней, по нагрузке зон
                g1 = {rid: h.stage1_flow(z.id, rid) for rid, _ in REGIMES}
                after, cooling = ports["p_in"], K_FLOW * hx.q
        label = f"теплообменник «{hx.title}»{unit}"
        for port, g, t in (("p_in", g1, {}), ("p_out", g1, t1), ("s_in", g2, {}), ("s_out", g2, t2)):
            sign = -1 if port.endswith("in") else 1
            out = Source(f"{key}#{num_}.{port}", label, {rid: sign * k * v for rid, v in g.items()}, dict(t))
            if port == "p_out":
                out.after, out.cooling = after, cooling
            self.sources[ports[port]] = out

    def _open_end(self, module: str, code: str, marked: bool) -> Source | None:
        h, g = self.h, self.h.m.gvs
        rids = [rid for rid, _ in REGIMES]
        end = f"{module}.{code}"
        if module == "INLET" and code in ("Т1", "Т2"):
            tau = {"P1": h.net_design()[0], "P2": h.net_break()[0]}
            return Source(end, "тепловая сеть", dict.fromkeys(rids), tau if code == "Т1" else {})
        if not marked:
            return None
        if module in h.circ:
            c, regs = h.circ[module].c, h.circ[module].regimes
            back = code == c.pipes[1]
            return Source(end, f"система «{c.name}»", {rid: (1 if back else -1) * r.g_sec for rid, r in regs.items()},
                          {rid: r.t2 for rid, r in regs.items()} if back else {})
        z = h.zones.get(module)
        if z and g:
            if code == z.pipes["cold"]:
                return Source(end, "насосная водоснабжения" if z.booster == "external" else "водопровод",
                              dict.fromkeys(rids, z.g_hot), dict.fromkeys(rids, g.t_cold_winter))
            if code == z.pipes["hot"]:
                return Source(end, f"система «{z.name}»", dict.fromkeys(rids, -z.g_hot), {})
            return Source(end, f"циркуляция «{z.name}»", dict.fromkeys(rids, 0.0), {})
        return None

    # ------------------------------------------------------------------ линии вне баланса
    def _live(self, n: Node) -> list[Edge]:
        return [e for e in self.at[n] if e.kind != STUB]

    def _classify(self) -> None:
        todo = [n for n in self.at if n not in self.sources]
        while todo:                      # отводы к приборам и бакам — тупики без расхода
            n = todo.pop()
            live = self._live(n)
            if len(live) == 1 and n not in self.sources:
                live[0].kind = STUB
                todo.append(live[0].other(n))
        circ = {(z.id, z.pipes["circ"]) for z in self.h.zones.values()}
        for e in self.edges:
            e.makeup = e.module == "MU"
            if e.kind == MAIN and (e.makeup or (e.module, e.code) in circ):
                e.kind = SIDE
        todo = [n for e in self.edges if e.makeup for n in (e.a, e.b)]
        while todo:                      # конец магистрали, от которого берётся только подпитка
            n = todo.pop()
            main = [e for e in self.at[n] if e.kind == MAIN]
            if len(main) == 1 and n not in self.sources:
                main[0].kind, main[0].makeup = SIDE, True
                todo.append(main[0].other(n))
        spare = [e for e in self.edges if e.ins and e.ins.meta.get("parallel", 1) > 1]
        spare += [e for n in self.spare_ports for e in self._live(n)]
        while spare:                     # резервная ветвь — от аппарата до тройников с обеих сторон
            e = spare.pop()
            if e.kind in (SPARE, STUB):
                continue
            e.kind = SPARE
            spare += [x for n in (e.a, e.b) if len(self._live(n)) == 2 for x in self._live(n)]

    # ------------------------------------------------------------------ баланс масс
    def _balance(self, rid: str) -> None:
        valves = {f"{cid}.reg_valve": cc.regimes[rid].g_net if rid in cc.regimes else 0.0
                  for cid, cc in self.h.circ.items() if not cc.c.independent}
        for e in self.edges:
            e.flow[rid] = None if e.kind == MAIN else 0.0
            if e.ins and e.ins.meta.get("key") in valves:      # подмес: расход из сети задан клапаном
                e.flow[rid] = valves[e.ins.meta["key"]]        # вставки ставятся по ходу воды: in → out
        self._solve(rid, MAIN, {n: s.g.get(rid, 0.0) for n, s in self.sources.items() if n not in self.spare_ports})

    def _solve(self, rid: str, kind: int, inflow: dict[Node, float | None]) -> None:
        """Узел с одним неизвестным расходом даёт этот расход; повторяем, пока есть такие узлы."""
        todo = list(self.at)
        while todo:
            n = todo.pop()
            q = inflow.get(n, 0.0)
            edges = [e for e in self.at[n] if e.kind == kind]
            unknown = [e for e in edges if e.flow[rid] is None]
            if q is None or len(unknown) != 1:
                continue
            total = q + sum(_into(e, n, rid) for e in edges if e.flow[rid] is not None)
            e = unknown[0]
            e.flow[rid] = total if e.a == n else -total
            todo.append(e.other(n))

    def _temperatures(self, rid: str) -> dict[Node, float]:
        """Температура в узлах: смесь всех потоков, пришедших в узел."""
        out: dict[Node, float] = {}
        nodes = [n for n in self.at if any(e.kind == MAIN for e in self.at[n])]
        changed = True
        while changed:
            changed = False
            for n in nodes:
                if n in out:
                    continue
                parts: list[tuple[float, float | None]] = [
                    (_into(e, n, rid), out.get(e.other(n))) for e in self.at[n]
                    if e.kind == MAIN and _into(e, n, rid) > EPS]
                src = self.sources.get(n)
                if src and n not in self.spare_ports and (src.g.get(rid) is None or (src.g.get(rid) or 0) > EPS):
                    t, g = src.t.get(rid), src.g.get(rid)
                    if src.after is not None:
                        before = out.get(src.after)
                        t = before - src.cooling / g if before is not None and g else None
                    if t is not None or src.t:
                        parts.append((g or 1.0, t))
                if parts and all(t is not None for _, t in parts):
                    out[n] = sum(g * (t or 0.0) for g, t in parts) / sum(g for g, _ in parts)
                    changed = True
        return out

    # ------------------------------------------------------------------ подпитка
    def _makeup(self) -> None:
        """Подпитка — отдельно от баланса: заполнение каждой системы за заданное время, магистраль несёт сумму."""
        need: dict[Node, float | None] = {}
        for n, edges in self.at.items():
            main = [e for e in edges if e.kind == MAIN]
            if not main or not any(e.kind == SIDE and e.makeup for e in edges):
                continue
            circ = self.h.circ.get(main[0].module)
            fed = circ is not None and main[0].code in circ.c.pipes
            need[n] = -(circ.c.volume_l or 0) / 1000 / self.h.s.fill_h if circ and fed else None
            if not fed:
                self.tap = n
        for rid, _ in REGIMES:
            for e in self.edges:
                if e.makeup and e.kind == SIDE:
                    e.flow[rid] = None
            self._solve(rid, SIDE, need)

    # ------------------------------------------------------------------ участки
    def _same(self, a: Edge, b: Edge, n: Node) -> bool:
        return a.code == b.code and all(abs((a.flow[r] or 0) * _sign(a, n) + (b.flow[r] or 0) * _sign(b, n)) < EPS
                                        for r, _ in REGIMES)

    def _runs(self) -> None:
        group = list(range(len(self.edges)))

        def root(i: int) -> int:
            while group[i] != i:
                i = group[i]
            return i
        idx = {id(e): i for i, e in enumerate(self.edges)}
        for n, edges in self.at.items():
            for kind in (MAIN, SIDE, SPARE):
                same = [e for e in edges if e.kind == kind]
                if len(same) == 2 and n not in self.sources and self._same(same[0], same[1], n):
                    group[root(idx[id(same[0])])] = root(idx[id(same[1])])
        changed = True
        while changed:                    # отвод к прибору — часть участка, на котором он стоит
            changed = False
            for e in self.edges:
                if e.kind != STUB or e.run >= 0:
                    continue
                near = [x for n in (e.a, e.b) for x in self.at[n] if x is not e and (x.kind != STUB or x.run >= 0)
                        and x.code == e.code]
                if near:
                    group[root(idx[id(e)])] = root(idx[id(near[0])])
                    e.run, changed = 0, True
        members: dict[int, list[Edge]] = defaultdict(list)
        for i, e in enumerate(self.edges):
            members[root(i)].append(e)
        for edges in members.values():
            for e in edges:
                e.run = len(self.runs)
            self.runs.append(self._run(len(self.runs), edges))
        self._names(list(members.values()))
        self._place_inserts()

    def _path(self, edges: list[Edge]) -> tuple[list[Edge], Node, Node]:
        """Отрезки участка по порядку, от начала к концу по ходу воды."""
        path = [e for e in edges if e.kind != STUB] or edges
        local: dict[Node, list[Edge]] = defaultdict(list)
        for e in path:
            local[e.a].append(e)
            local[e.b].append(e)
        ends = [n for n, es in local.items() if len(es) == 1] or [path[0].a]
        n = start = ends[0]
        seen: list[Edge] = []
        while True:
            nxt = next((e for e in local[n] if not any(e is s for s in seen)), None)
            if nxt is None:
                break
            seen.append(nxt)
            n = nxt.other(n)
        g = next((v for rid, _ in REGIMES for v in [seen[0].flow[rid]] if v), None)
        if g is None:                    # без расхода (резерв, циркуляция) — вставки стоят по ходу воды
            valve = next((e for e in seen if e.ins and e.ins.block in ("ITP_NASOS", "ITP_KLAPAN_OBR")), None)
            back = valve is not None and _dist(start, valve.a) > _dist(start, valve.b)
        else:
            back = (g > 0) != (seen[0].a == start)
        return (seen[::-1], n, start) if back else (seen, start, n)

    def _run(self, i: int, edges: list[Edge]) -> Run:
        path, start, _ = self._path(edges)
        kind, code = path[0].kind, path[0].code
        mods = list(dict.fromkeys(e.module for e in path))
        with_ins = [e.module for e in path if e.ins and e.ins.block != "ITP_MARKA_TRUB"]
        module = next((m for m in [*with_ins, *mods] if m != "MAINS"), "MAINS")
        flow: dict[str, tuple[float | None, float | None]] = {}
        note = ""
        z = self.h.zones.get(module)
        for rid, _ in REGIMES:
            g = path[0].flow[rid]
            flow[rid] = (abs(g) if g else None, self.temp[rid].get(start) if g else None)
        if kind == SIDE and path[0].makeup:
            note = "расход — заполнение систем; работает периодически, в балансе магистралей не учтена"
            if self.tap:
                flow = {rid: (g, self.temp[rid].get(self.tap)) for rid, (g, _) in flow.items()}
        elif kind == SIDE and z and self.h.m.gvs:
            note = "при наибольшем водоразборе циркуляция к расходу ГВС не добавляется"
            flow = {rid: (z.g_circ, self.h.m.gvs.t_hot - DT_CIRC) for rid, _ in REGIMES}
        elif any(e.ins and e.ins.meta.get("role") == "mix_pump" for e in path):
            note = "подмес: расход контура минус расход из сети"
        elif kind == MAIN and z and code == "Т1" and self.h.two_stage:
            note = "в Р1 нагрузка I ступени принята как в изломе, поэтому расход II ступени — с запасом"
        segs = [[*e.a, *e.b] for e in edges if e.ins is None]
        return Run(i, code, module, mods, segs, flow, "", "", note)

    def _names(self, members: list[list[Edge]]) -> None:
        """Откуда и куда идёт участок; резервной ветви — параметры рабочей."""
        for run, edges in zip(self.runs, members, strict=True):
            path, start, end = self._path(edges)
            run.start, run.end = self._end_name(run, start), self._end_name(run, end)
            run.kind, run.a, run.b = path[0].kind, start, end
            if path[0].kind != SPARE:
                continue
            twin = self._twin(path, start, end)
            if twin is not None:
                run.twin, run.flow = twin.id, dict(twin.flow)
            run.note = "резервная ветвь: параметры при её работе вместо основной"

    def _twin(self, path: list[Edge], start: Node, end: Node) -> Run | None:
        key = next((e.ins.meta.get("key") for e in path if e.ins and e.ins.meta.get("parallel", 1) > 1), None)
        if key:
            return next((self.runs[e.run] for e in self.edges if e.ins and e.ins.meta.get("key") == key
                         and e.ins.meta.get("parallel") == 1), None)
        port = self.spare_ports.get(start) or self.spare_ports.get(end)
        return self.runs[self.at[port][0].run] if port and self.at[port] else None

    def _end_name(self, run: Run, n: Node) -> str:
        if n in self.sources:
            return self.sources[n].label
        others = [self.runs[e.run] for e in self.at[n] if e.run != run.id and e.kind != STUB]
        if len({r.id for r in others}) == 1 and others[0].code != run.code:
            return f"переход в {others[0].code}"
        names = [self._module_name(r.module) for r in others if r.module not in (run.module, "MAINS", "INLET")]
        return "тройник" + (f" ({', '.join(dict.fromkeys(names))})" if names else "")

    def _module_name(self, module: str) -> str:
        if module in self.h.circ:
            return self.h.circ[module].c.name
        return self.h.zones[module].name if module in self.h.zones else "подпитка" if module == "MU" else module

    def _place_inserts(self) -> None:
        order: dict[tuple[int, Node], int] = {}
        for run in self.runs:
            path, start, _ = self._path([e for e in self.edges if e.run == run.id])
            n, k = start, 0
            for e in path:
                for x in (n, e.other(n)):
                    order.setdefault((run.id, x), k)
                    k += 1
                if e.ins is not None:                # каким патрубком арматура встречает воду
                    ports = next(ps for i, ps in self._ports if i is e.ins)
                    e.ins.meta["way"] = tuple(next((q for q, at in ports.items() if at == x), "")
                                              for x in (n, e.other(n)))
                n = e.other(n)
        found: list[tuple[int, int, InsertP]] = []
        for ins, ports in self._ports:
            if ins.block == HX or ins.block == "ITP_MARKA_TRUB" or not ports:
                continue
            edges = [e for n in ports.values() for e in self.at.get(n, []) if e.ins is ins] \
                or [e for n in ports.values() for e in self.at.get(n, [])]
            if not edges:
                continue
            e = edges[0]
            ins.meta["run"] = e.run
            k = min((order.get((e.run, n), 10 ** 6) for n in self._root(e)), default=10 ** 6)
            found.append((e.run, k, ins))
        for rid, _, ins in sorted(found, key=lambda x: (x[0], x[1])):
            self.runs[rid].inserts.append(ins)

    def _root(self, e: Edge) -> list[Node]:
        """Узлы трубы, на которой стоит элемент: у отвода — место врезки."""
        seen: set[int] = set()
        todo = [e]
        out: list[Node] = []
        while todo:
            x = todo.pop()
            if id(x) in seen:
                continue
            seen.add(id(x))
            out += [x.a, x.b]
            if x.kind == STUB:
                todo += [y for n in (x.a, x.b) for y in self.at[n] if y.kind == STUB and y.run == e.run]
        return out


def _node(p: Point) -> Node:
    return round(p[0], 2) + 0.0, round(p[1], 2) + 0.0


def _dist(a: Node, b: Node) -> float:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def _between(n: Node, a: Node, b: Node) -> bool:
    return min(a[0], b[0]) <= n[0] <= max(a[0], b[0]) and min(a[1], b[1]) <= n[1] <= max(a[1], b[1])


def _sign(e: Edge, n: Node) -> int:
    return 1 if e.b == n else -1


def _into(e: Edge, n: Node, rid: str) -> float:
    return (e.flow[rid] or 0.0) * _sign(e, n)
