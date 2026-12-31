"""Давление воды по элементам: от ввода до выхода по каждому модулю и после теплообменников.

Потери труб, арматуры и переходов — из piping.py, аппаратов — допуск из настроек (calcparams.Hydro). Излишек
напора ввода сверх уставки гасит РДД, остаток — регулирующий клапан модуля; поэтому путь всегда приходит к P2.
Всё в кПа избыточных. Режимы: P1 — расчётная зима, P2 — излом, S — лето. Давление сети: nom — расчётное,
min — худшее по ТУ (P1 мин., P2 макс.).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

from . import fixes, norms
from .analysis import Piezo, PiezoPoint, p_sat
from .calcparams import G_ACC, Hydro, Valve, f, m3h, num
from .fixes import Check
from .piping import PIPE_OD, Piping, friction
from .reducers import Reducer, chain, spec_name

REGIMES = {"P1": "Р1", "P2": "излом", "S": "лето"}


@dataclass
class Point:
    name: str
    key: str | None
    kind: str                  # pipe, el, tr, valve, rdd, pump, hx, sys, src
    dn: int | None
    v: float | None
    dp: float                  # потери, кПа; насос — отрицательные
    p: float                   # давление после элемента
    run: int                   # участок; −1 — аппарат


@dataclass
class Way:
    module: str
    title: str
    points: list[Point]
    rest: float = 0.0          # потери без клапана и РДД
    valve: float = 0.0         # фактический перепад на клапане
    open: float = 0.0          # перепад на полностью открытом клапане
    g: float = 0.0
    t1: float = 0.0


@dataclass
class State:
    """Сеть в одном режиме при одном давлении на вводе."""
    regime: str
    net: str
    p1: float
    p2: float
    rdd: float
    g: float
    ways: dict[str, Way] = field(default_factory=dict)


@dataclass
class Pressures:
    states: dict[str, State] = field(default_factory=dict)       # «P1_nom»
    second: dict[str, Way] = field(default_factory=dict)         # после теплообменников: модуль → путь
    checks: list[Check] = field(default_factory=list)     # уровень e|w|o, заголовок, пояснение

    def ends(self, state: str, run: int) -> tuple[float, float] | None:
        """Давление в начале и конце участка."""
        ways = [*(self.states[state].ways.values() if state in self.states else ()), *self.second.values()]
        for w in ways:
            pts = [p for p in w.points if p.run == run and p.kind != "src"]
            if pts:
                return pts[0].p + pts[0].dp, pts[-1].p
        return None


def _apparatus(h: Hydro, key: str, regime: str) -> tuple[str, str, float]:
    """Аппарат на пути сетевой воды: название, вид, потери в режиме."""
    module, role = key.split(".")
    if module in h.circ:
        cc = h.circ[module]
        k = (cc.regimes[regime].g_net / cc.regimes["P1"].g_net) ** 2 if regime in cc.regimes else 0.0
        if role == "sys":
            return "Система отопления", "sys", (cc.c.dp_system_kpa or 0.0) * k
        return f"Теплообменник {module}", "hx", h.s.dp_hx_kpa * k
    z = h.zones[module]
    if role == "hx_stage1":
        return "Теплообменник ГВС, I ступень", "hx", h.stage1_dp(regime)
    return "Теплообменник ГВС" + (", II ступень" if role == "hx_stage2" else ""), "hx", h.zone_hx_dp(z, regime)


def net_flow(h: Hydro, module: str, regime: str) -> float:
    if module in h.circ:
        r = h.circ[module].regimes.get(regime)
        return r.g_net if r else 0.0
    return h.zone_flow(h.zones[module], regime)


def _tau1(h: Hydro, regime: str) -> float:
    return h.summer()[0] if regime == "S" else (h.net_design() if regime == "P1" else h.net_break())[0]


def module_title(h: Hydro, module: str) -> str:
    return f"{module} · {h.circ[module].c.name}" if module in h.circ else h.zones[module].name


def _state(pipes: Piping, h: Hydro, regime: str, net: str, p1: float, p2: float) -> State | None:
    avail, t1 = (p1 - p2) * 1000, _tau1(h, regime)
    st = State(regime, net, p1, p2, h.rdd_drop(p1, p2), 0.0)
    modules = [m for m, x in pipes.legs.items() if "net" in x and regime in pipes.losses.get(m, {})
               and net_flow(h, m, regime) > 0]
    st.g = sum(net_flow(h, m, regime) for m in modules)
    for m in modules:
        v: Valve | None = h.circ[m].valve if m in h.circ else h.zones[m].valve
        g = net_flow(h, m, regime)
        w = Way(m, module_title(h, m), [], g=g, t1=t1, open=100 * (m3h(g, t1) / v.kvs) ** 2 if v else 0.0)
        leg = pipes.legs[m]["net"]
        steps: list[Point] = []
        for x in leg:
            if isinstance(x, str):
                name, kind, dp = _apparatus(h, x, regime)
                steps.append(Point(name, x, kind, None, None, dp, 0.0, -1))
                continue
            p = pipes.by_run(x)
            steps += [Point(s.name, s.key, s.kind, s.dn, s.v, s.dp, 0.0, x) for s in (p.steps(regime) if p else [])]
        w.rest = sum(s.dp for s in steps)
        w.valve = avail - st.rdd - w.rest
        press = p1 * 1000
        for s in steps:
            s.dp = {"valve": w.valve, "rdd": st.rdd, "pump": 0.0}.get(s.kind, s.dp)
            press -= s.dp
            s.p = press
        w.points = steps
        st.ways[m] = w
    return st if st.ways else None


def _second(pipes: Piping, h: Hydro, module: str) -> Way | None:
    """После теплообменника: контур отопления от системы до системы, ГВС — от водопровода до выхода."""
    leg = pipes.legs.get(module, {}).get("sec")
    if not leg or "sec" not in pipes.losses.get(module, {}):
        return None
    cc, z = h.circ.get(module), h.zones.get(module)
    regime, gain, start = "P1", 0.0, 0.0
    if cc:
        if cc.head is None or cc.p_static is None:
            return None
        gain = cc.head * G_ACC
    elif z:
        if z.p_cold is None:
            return None
        regime, gain, start = "P2", (z.bst_h or 0.0) * G_ACC, (z.p_cold - (z.bst_h or 0.0)) * G_ACC
    pts: list[Point] = []
    for x in leg:
        if isinstance(x, str):
            stage = {"hx_stage1": ", I ступень", "hx_stage2": ", II ступень"}.get(x.split(".")[1], "")
            pts.append(Point(f"Теплообменник {'ГВС' if z else module}{stage}", x, "hx", None, None, h.s.dp_hx_kpa, 0.0,
                             -1))
            continue
        p = pipes.by_run(x)
        pts += [Point(s.name, s.key, s.kind, s.dn, s.v, -gain if s.kind == "pump" else s.dp, 0.0, x)
                for s in (p.steps(regime) if p else [])]
    if cc:                                   # постоянное давление держит бак перед насосом: там — статика
        before = 0.0
        for q in pts:
            if q.kind == "pump":
                break
            before += q.dp
        # установка держит давление там, где подключена, — на входе обратной воды системы
        start = (cc.p_static or 0.0) * 1000 + (0.0 if cc.c.hold_unit else before)
        pts.append(Point("Система отопления", f"{module}.sys", "sys", None, None, cc.c.dp_system_kpa or 0.0, 0.0, -1))
    first = next((q.run for q in pts if q.run >= 0), -1)
    press = start
    for q in pts:
        press -= q.dp
        q.p = press
    src = Point("Из системы" if cc else "Водопровод", None, "src", None, None, 0.0, start, first)
    return Way(module, module_title(h, module), [src, *pts], g=cc.g_sec if cc else z.g_hot if z else 0.0)


def solve(pipes: Piping, h: Hydro) -> Pressures:
    out = Pressures()
    tc = h.m.tech_conditions
    if h.p1 is not None and h.p2 is not None and h.p1 > h.p2:
        nets = {"nom": (h.p1, h.p2), "min": (h.p1_min or h.p1, h.p2_max or h.p2)}
        for r in REGIMES:
            for net, (p1, p2) in nets.items():
                if r == "S":
                    if net == "min":
                        continue
                    p1, p2 = tc.p1_summer or h.p1, tc.p2_summer or h.p2
                st = _state(pipes, h, r, net, p1, p2)
                if st:
                    out.states[f"{r}_{net}"] = st
    for m in (*h.circ, *h.zones):
        w = _second(pipes, h, m)
        if w:
            out.second[m] = w
    out.checks = _checks(pipes, h, out)
    return out


# ---------------------------------------------------------------------- проверки
def _checks(pipes: Piping, h: Hydro, pr: Pressures) -> list[Check]:
    out = _shortage(pipes, h, pr)
    if pr.states and not out:
        need = max(w.rest + w.open for st in pr.states.values() for w in st.ways.values())
        low = min((st.p1 - st.p2) * 1000 for st in pr.states.values())
        out.append(Check("o", "Напора на вводе хватает во всех режимах",
                         f"Наибольшая потребность {f(need, 0)} кПа, наименьший напор на вводе {f(low, 0)} кПа.",
                         "head"))
    fast = []
    for p in pipes.pipes:
        g, r = max(((g, r) for r, (g, _) in p.flows.items()), default=(0.0, ""))
        if g and p.dn and p.run.kind != 2:
            v = p.steps(r)[0].v if p.length is not None else p.v or 0.0
            if v > h.s.v_max * 1.05:
                fast.append((v, p, r))
    if fast:
        fast.sort(key=lambda x: -x[0])
        text = "; ".join(f"{p.run.code} DN {p.dn}, {p.run.start} → {p.run.end}: {f(v, 2)} м/с ({REGIMES[r]})"
                         for v, p, r in fast[:4])
        out.append(Check("w", f"Скорость выше {f(h.s.v_max, 1)} м/с на участках: {len(fast)}",
                         text + ". DN задан подобранной арматурой или считался по другому режиму.", "speed",
                         fixes.speed(h, fast)))
    hot = pr.states.get("P1_min") or pr.states.get("P1_nom")
    if hot:
        t1 = _tau1(h, "P1")
        low = min(q.p for w in hot.ways.values() for q in _until_hx(w.points))
        boil = p_sat(t1) - 101.3
        ok = low > boil + 50
        out.append(Check("o" if ok else "e", "Вода не вскипает" if ok else "Вода может вскипеть",
                         f"Наименьшее давление сетевой воды до теплообменников {f(low / 1000, 2)} МПа; при "
                         f"{f(t1, 0)} °C вода кипит при {f(boil / 1000, 2)} МПа, нужен запас 0,05 МПа.", "boil",
                         [] if ok else fixes.boiling(h, low, boil + 50)))
    top = max((x for x in (h.p1_max, h.p1) if x), default=None)
    if top:
        pn = [n for p in pipes.pipes if p.run.code in ("Т1", "Т2") for i in p.run.inserts
              for n in [num(i.attrs.get("PN"))] if n]
        if pn:
            ok = top * 10 <= min(pn) + 1e-6
            out.append(Check("o" if ok else "e",
                             f"Давление сети {'не выше' if ok else 'выше'} PN {f(min(pn), 0)} арматуры",
                             f"Наибольшее по ТУ {f(top, 2)} МПа.", "pn",
                             [] if ok else fixes.pressure_class(pipes, h, top)))
    for c, cc in h.circ.items():
        w2 = pr.second.get(c)
        if w2 and cc.pset:
            n = next((i for i, q in enumerate(w2.points) if q.kind == "pump"), len(w2.points))
            hi = max((q.p for q in w2.points[:n]), default=0.0) / 1000        # клапан — на обратном, до насоса
            ok = hi <= cc.pset - 0.05 + 1e-6
            out.append(Check("o" if ok else "w", f"Контур {c}: предохранительный клапан "
                             f"{'не сработает' if ok else 'может сработать'}",
                             f"Давление перед насосом {f(hi, 2)} МПа, настройка {f(cc.pset, 2)} МПа, нужен запас "
                             "0,05 МПа.",
                             f"relief:{c}", [] if ok else fixes.relief(h, c, hi)))
    for k, z in h.zones.items():
        w2 = pr.second.get(k)
        if w2 and z.h_required is not None:
            m = w2.points[-1].p / G_ACC
            ok = m >= z.h_required - 0.05
            out.append(Check("o" if ok else "e", f"{z.name}: напора холодной воды {'хватает' if ok else 'не хватает'}",
                             f"После ИТП {f(m, 1)} м, требуется {f(z.h_required, 1)} м.", f"cold:{k}",
                             [] if ok else fixes.cold_water(pipes, h, k, w2, m)))
        if z.g_circ and z.dp_circ is None:
            out.append(Check("w", f"{z.name}: нет потерь циркуляции в системе",
                             "Нужны от раздела ВК — тогда программа посчитает напор насоса циркуляции.", f"circ:{k}",
                             [fixes.Fix("Внести потери циркуляции", "Запросите у раздела ВК потери давления в кольце "
                                        "циркуляции при расчётном расходе.",
                                        go="gvs.z2.dpCirc" if k == "GVS2" else "gvs.dpCirc")]))
    if h.circ or h.zones:
        out.append(Check("w", "Потери теплообменников — допуск из настроек",
                         f"{f(h.s.dp_hx_kpa, 0)} кПа на аппарат, пока нет ответа изготовителя.", "hx",
                         [fixes.Fix("Отправить опросные листы", "Ответ с потерями давления загрузите на шаге «Подбор»: "
                                    "программа сверит его с допуском.", go="pick")]))
    return sorted([*out, *norms.checks(h)], key=lambda x: "ewo".index(x.level))


def _shortage(pipes: Piping, h: Hydro, pr: Pressures) -> list[Check]:
    """Каждой ветви — одно замечание, по режиму и давлению сети, где не хватает больше всего."""
    worst: dict[str, tuple[float, State, Way]] = {}
    for st in pr.states.values():
        for w in st.ways.values():
            lack = w.open - w.valve
            if lack > 0.5 and lack > worst.get(w.module, (0.0,))[0]:
                worst[w.module] = (lack, st, w)
    out = []
    for m, (lack, st, w) in worst.items():
        net = ", худшее давление по ТУ" if st.net == "min" else ""
        out.append(Check("e", f"{w.title}: напора не хватает, {REGIMES[st.regime]}{net}",
                         f"При P1 {f(st.p1, 2)} и P2 {f(st.p2, 2)} МПа ветви нужно {f(w.rest + w.open, 0)} кПа, есть "
                         f"{f(w.rest + w.valve, 0)} кПа — не хватает {f(lack, 0)} кПа.", f"head:{m}",
                         fixes.shortage(pipes, h, st, w)))
    return out


def _until_hx(points: list[Point]) -> list[Point]:
    n = next((i for i, p in enumerate(points) if p.kind in ("hx", "sys")), len(points))
    return points[:n]


# ---------------------------------------------------------------------- график для «Режимов» и записки
def piezo(pr: Pressures, h: Hydro) -> list[Piezo]:
    """Давления расчётной сети в виде Piezo: мелкие потери соседних элементов сложены."""
    names = {"P1": "Р1 (срезка)", "P2": "Точка излома", "S": "Лето"}
    out: list[Piezo] = []
    for m in (*h.circ, *h.zones):
        for r in REGIMES:
            st = pr.states.get(f"{r}_nom")
            w = st.ways.get(m) if st else None
            if not st or not w:
                continue
            pts, small = [PiezoPoint("Ввод", st.p1, 0.0)], 0.0
            before: dict[str, float] = {}
            prev = st.p1 * 1000
            for q in w.points:
                if q.kind in ("valve", "rdd", "hx", "sys"):
                    if small > 0.005:
                        pts.append(PiezoPoint("Трубы и арматура", prev / 1000, small))
                    before[q.kind] = prev
                    pts.append(PiezoPoint("РДД" if q.kind == "rdd" else q.name, q.p / 1000, q.dp))
                    small = 0.0
                else:
                    small += q.dp
                prev = q.p
            if small > 0.005:
                pts.append(PiezoPoint("Трубы и арматура", prev / 1000, small))
            supply = h.m.tech_conditions.rdd_place == "supply"
            z = Piezo(m, w.title, r, names[r], st.p1, st.p2, w.g, pts, w.valve, before.get("valve", prev) / 1000, w.t1,
                      st.rdd, before["rdd"] / 1000 if "rdd" in before else None, w.t1 if supply else _tau2(h, m, r))
            if w.valve < 0:
                z.warnings.append(f"{w.title}, {names[r].lower()}: располагаемого напора "
                                  f"{f((st.p1 - st.p2) * 1000, 0)} кПа не хватает — "
                                  f"на регулирующий клапан остаётся {f(w.valve, 0)} кПа.")
            out.append(z)
    return out


def _tau2(h: Hydro, module: str, regime: str) -> float:
    if module in h.circ:
        return h.circ[module].regimes[regime].tau2
    rid = {"P1": "p1", "P2": "break", "S": "summer"}[regime]
    return next((r.tau2 for r in h.zones[module].regimes if r.id == rid), 0.0)


def as_dict(pr: Pressures, pipes: Piping, h: Hydro, places: list[tuple[Reducer, tuple[float, float]]]) -> dict:
    """Шаг «Гидравлика» программы. Точки пути — массивами: их много. places — места переходов на листе."""
    def way(w: Way) -> dict:
        return {"id": w.module, "title": w.title, "rest": round(w.rest, 2), "valve": round(w.valve, 2),
                "open": round(w.open, 2), "g": round(w.g, 3),
                "pts": [[p.name, p.key, p.kind, p.dn, round(p.v, 2) if p.v is not None else None, round(p.dp, 3),
                         round(p.p, 2), p.run] for p in w.points]}
    rows = {}
    for p in pipes.pipes:
        reg = {}
        for r in p.flows:
            g, t = p.flows[r]
            st = p.steps(r)
            per = friction(g, p.dn, t, p.ke)[0] if p.dn else 0.0
            reg[r] = [round(g, 3), round(t, 1), round(st[0].v, 2) if st else None, round(per),
                      round(sum(x.dp for x in st), 3) if st else None]
        rows[p.run.id] = {"reg": reg, "els": [[e.name, e.key, e.dn, e.kind] for e in p.els]}
    names: dict[tuple, dict] = {}
    for rd, at in places:
        x = names.setdefault((rd.zinc, rd.big, rd.small), {
            "big": rd.big, "small": rd.small,
            "name": " + ".join(spec_name(a, b, rd.zinc, PIPE_OD) for a, b in chain(rd.big, rd.small)),
            "down": 0, "up": 0, "at": []})
        x["down" if rd.narrowing else "up"] += 1
        x["at"].append([rd.key, *at])
    zones = [{"id": z.id, "name": z.name, "g": round(z.g_circ, 2), "own": round(z.circ_own or 0, 1),
              "h": round(z.circ_h, 2) if z.circ_h else None} for z in h.zones.values() if z.g_circ]
    return {"states": {k: {"regime": s.regime, "net": s.net, "p1": s.p1, "p2": s.p2, "rdd": round(s.rdd, 1),
                           "g": round(s.g, 2), "ways": {m: way(w) for m, w in s.ways.items()}}
                       for k, s in pr.states.items()},
            "second": {m: way(w) for m, w in pr.second.items()}, "rows": rows,
            "reducers": [names[k] for k in sorted(names, key=lambda k: (k[0], -k[1], -k[2]))],
            "checks": [asdict(c) for c in pr.checks], "circ": zones,
            "set": h.rdd_set if h.m.tech_conditions.rdd else None}

