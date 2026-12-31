"""Свои проверочные режимы: справится ли уже подобранное оборудование, если условия другие.

Режим задаёт инженер (model.CheckRegime): наружная температура, подача сети, давления на вводе, выключенные
контуры. Подбор от этих режимов не меняется: площади теплообменников, Kvs клапанов и уставка РДД — принятые.

Каждому включённому контуру и зоне ГВС ищется расход сети, при котором принятая площадь передаёт нужную теплоту
(не хватает площади — обратная вода горячее, расход больше), и проверяется, пройдёт ли он при этом напоре. Не
проходит — ищется доля нагрузки, которую узел даст; расходы и давления режима тогда — по ней.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial
from typing import Any

from .analysis import p_sat
from .calcparams import K_FLOW, MPA_PER_M, T_IN, CalcError, CircCalc, Hydro, ZoneCalc, f, lmtd, m3h, num
from .metering import meter_range
from .model import CheckRegime
from .piping import Piping
from .pressures import Point, module_title, net_flow

OK, CHECK, BAD = "ok", "check", "bad"
SPARE_KPA = 0.5                          # точность баланса напора, кПа
ROUNDS = 3                               # приближений по расходам ветвей
STEPS = 200                              # доли нагрузки I ступени ГВС, которые перебираются


@dataclass
class Heat:
    """Тепловая сторона контура или зоны: расход сети и температуры при заданной нагрузке."""
    q: float
    g: float
    tau2: float
    t1: float                            # подача и обратка системы; у ГВС — горячая и холодная вода
    t2: float
    margin: float | None                 # запас площади, %; None — теплообменника нет
    hot: bool = False                    # обратная вода горячее обычной: площади не хватает
    through: float = 0.0                 # вся вода через I ступень ГВС, т/ч: она и уходит в сеть с температурой tau2


@dataclass
class Branch:
    module: str
    title: str
    heat: Heat | None                    # None — режим невозможен
    rest: float = 0.0                    # потери без клапана и РДД, кПа
    open: float = 0.0                    # перепад на полностью открытом клапане
    have: float = 0.0                    # перепад, который клапану остаётся
    share: float = 1.0                   # доля нужной нагрузки, которую узел даст
    state: str = OK
    notes: list[str] = field(default_factory=list)
    points: list[Point] = field(default_factory=list)       # давления по ходу сетевой воды


@dataclass
class OwnRegime:
    name: str
    tn: float
    tau1: float
    p1: float | None
    p2: float | None
    summer: bool                         # отопление выключено: холодная вода и давления летние
    rdd: float
    off: list[str]                       # названия выключенных
    branches: list[Branch] = field(default_factory=list)
    checks: list[tuple[str, str]] = field(default_factory=list)       # состояние, текст — по узлу в целом

    @property
    def g(self) -> float:
        return sum(b.heat.g for b in self.branches if b.heat)

    @property
    def tau2(self) -> float | None:
        """Обратная вода на вводе, °C. У двухступенчатой схемы вся вода уходит в сеть через I ступени."""
        heats = [b.heat for b in self.branches if b.heat]
        parts = [(x.through, x.tau2) for x in heats if x.through] or [(x.g, x.tau2) for x in heats]
        g = sum(p for p, _ in parts)
        return sum(p * t for p, t in parts) / g if g else None

    @property
    def state(self) -> str:
        found = [b.state for b in self.branches] + [s for s, _ in self.checks]
        return BAD if BAD in found else CHECK if CHECK in found else OK


# ---------------------------------------------------------------------- теплота
def _flow_for(area: float | None, q: float, unit: float, k: float, tau1: float, t1: float, t2: float,
              least: float) -> tuple[float, float, float | None] | None:
    """Обратная вода сети, расход и запас площади. least — обычная обратная вода; если площади мало, она горячее."""
    def need(tau2: float) -> float:
        dt = lmtd(tau1 - t1, tau2 - t2)
        return q * unit * 1000 / (k * dt) if dt else float("inf")
    if tau1 <= max(t1, least):
        return None
    tau2 = least
    if area is not None and need(least) > area:
        hi = tau1 - 0.5
        if need(hi) > area:
            return None
        lo = least
        for _ in range(50):
            tau2 = (lo + hi) / 2
            lo, hi = (tau2, hi) if need(tau2) > area else (lo, tau2)
        tau2 = hi
    return tau2, K_FLOW * q / (tau1 - tau2), (area / need(tau2) - 1) * 100 if area else None


def _circuit(h: Hydro, cc: CircCalc, r: OwnRegime, area: float | None, share: float) -> Heat | None:
    """Контур отопления: меньшая доля нагрузки — то же, что потеплее на улице."""
    try:
        x = h.circuit_regime(cc.c, r.name, T_IN - (T_IN - r.tn) * share, r.tau1, None)
    except CalcError:
        return None
    if not cc.hx:
        if cc.c.connection == "direct" and r.tau1 < x.t1 - 0.5:
            return None
        return Heat(x.q, x.g_net, x.tau2, x.t1, x.t2, None)
    way = _flow_for(area, x.q, cc.c.hx_unit_q / cc.c.q_kw, h.s.hx_k, r.tau1, x.t1, x.t2, x.tau2)
    return Heat(x.q, way[1], way[0], x.t1, x.t2, way[2], way[0] > x.tau2 + 0.5) if way else None


def _zone(h: Hydro, z: ZoneCalc, r: OwnRegime, areas: dict[str, float | None], share: float,
          back: tuple[float, float]) -> Heat | None:
    """Зона ГВС. back — обратная вода отопления, которая приходится на её I ступень: т/ч и °C."""
    g = h.m.gvs
    assert g is not None
    th, tc = g.t_hot, g.t_cold_summer if r.summer else g.t_cold_winter
    q = z.q_hx * (th - tc) / (th - g.t_cold_winter) * share
    if "hx" in z.hx:
        least = max(h.s.t_gvs_return, tc + h.s.dt_min)
        way = _flow_for(areas.get("hx"), q, 0.5 if z.hx_redundancy == "2x50" else 1.0, h.s.hx_k, r.tau1, th, tc, least)
        return Heat(q, way[1], way[0], th, tc, way[2], way[0] > least + 0.5) if way else None
    return _two_stage(h, r, areas, q, th, tc, back, z.hx["hx_stage2"].tg2)


def _two_stage(h: Hydro, r: OwnRegime, areas: dict[str, float | None], q: float, th: float, tc: float,
               back: tuple[float, float], usual: float) -> Heat | None:
    """Две ступени: I берёт столько, сколько передаёт её площадь от обратной воды, остальное — II.
    Чем больше берёт I ступень, тем меньше расход из сети, поэтому подходит наибольшая из возможных долей.
    usual — вода после II ступени в расчётном режиме, °C."""
    f1, f2, k, dt = areas.get("hx_stage1"), areas.get("hx_stage2"), h.s.hx_k, h.s.dt_min
    g_o, t_o = back
    if not g_o:                          # обратной воды нет: ступени — один аппарат, как летом
        least = max(h.s.t_gvs_return, tc + dt)
        one = _flow_for(f1 + f2 if f1 and f2 else None, q, 1.0, k, r.tau1, th, tc, least)
        return Heat(q, one[1], one[0], th, tc, one[2], one[0] > least + 0.5) if one else None
    if f1:                               # запас площади I ступени — на загрязнение: в расход из сети не входит
        f1 /= 1 + h.s.hx_reserve_pct / 100
    for n in range(STEPS, -1, -1):
        q1 = q * n / STEPS
        t_mid = tc + (th - tc) * n / STEPS
        if n == STEPS:
            tau2, g2, spare = t_mid, 0.0, None
        else:
            way = _flow_for(f2, q - q1, 1.0, k, r.tau1, th, t_mid, t_mid + dt)
            if way is None:
                continue
            tau2, g2, spare = way
        total = g_o + g2
        if not total:
            continue
        mix = (g_o * t_o + g2 * tau2) / total
        out = mix - K_FLOW * q1 / total
        if q1:
            d = lmtd(mix - t_mid, out - tc)
            if out < tc + dt or not d or (f1 is not None and q1 * 1000 / (k * d) > f1):
                continue
        return Heat(q, g2, out, th, tc, spare, tau2 > max(t_mid + dt, usual) + 0.5, total)
    return None


# ---------------------------------------------------------------------- гидравлика
def _hydraulics(h: Hydro, pipes: Piping, r: OwnRegime, b: Branch, heat: Heat, flows: dict[str, float]) -> None:
    """Потери пути ветви при расходах режима и давления по элементам. Общие участки — с расходом всех ветвей."""
    m, cc = b.module, h.circ.get(b.module)
    valve = cc.valve if cc else h.zones[m].valve
    b.open = 100 * (m3h(heat.g, r.tau1) / valve.kvs) ** 2 if valve else 0.0
    top = max(h.zone_flow(h.zones[m], x) for x in ("P1", "P2", "S")) if not cc else cc.regimes["P1"].g_net
    own = (heat.g / top) ** 2 if top else 0.0
    own_dp = (cc.c.dp_system_kpa or 0.0) if cc and not cc.hx else h.s.dp_hx_kpa
    all_top = max((sum(x.regimes[k].g_net for x in h.circ.values() if k in x.regimes)
                   + sum(h.zone_flow(z, k) for z in h.zones.values()) for k in ("P1", "P2", "S")), default=0.0)
    stage1 = h.s.dp_hx_kpa * (sum(flows.values()) / all_top) ** 2 if all_top else 0.0
    b.points = []
    leg = pipes.legs.get(m, {}).get("net")
    if leg is None:                      # длин труб нет: обвязка — допуском из настроек
        b.rest = own_dp * own + h.s.dp_itp_kpa * own + (stage1 if h.two_stage and h.zones else 0.0)
    else:
        after = False
        for x in leg:
            if isinstance(x, str):
                first = x.endswith("hx_stage1")
                kind = "sys" if x.endswith(".sys") else "hx"
                b.points.append(Point("I ступень ГВС" if first else "Система отопления" if kind == "sys"
                                      else "Теплообменник", x, kind, None, None, stage1 if first else own_dp * own, 0.0,
                                      -1))
                after = True
                continue
            p = pipes.by_run(x)
            if p is None:
                continue
            g = _run_flow(h, pipes, p, flows)
            b.points += [Point(s.name, s.key, s.kind, s.dn, s.v, s.dp, 0.0, x)
                         for s in (p.at(g, heat.tau2 if after else r.tau1) if g > 0 else [])]
        b.rest = sum(q.dp for q in b.points)
    known = r.p1 is not None and r.p2 is not None
    b.have = ((r.p1 - r.p2) * 1000 - r.rdd if r.p1 is not None and r.p2 is not None else h.rdd_set) - b.rest
    if not known:
        b.points = []
        return
    press = (r.p1 or 0.0) * 1000
    for q in b.points:
        q.dp = {"valve": b.have, "rdd": r.rdd, "pump": 0.0}.get(q.kind, q.dp)
        press -= q.dp
        q.p = press


def _run_flow(h: Hydro, pipes: Piping, p: Any, flows: dict[str, float]) -> float:
    """Расход участка в своём режиме: сумма ветвей, чей путь по нему идёт. Участок, на котором только часть
    потока (два теплообменника по 50 %), узнаётся по расчётному режиму."""
    mine = [m for m, w in pipes.legs.items() if p.run.id in w.get("net", [])]
    g = sum(flows.get(m, 0.0) for m in mine)
    for rid in ("P1", "P2"):
        base = sum(net_flow(h, m, rid) for m in mine)
        if base and rid in p.flows:
            return g * p.flows[rid][0] / base
    return g


def _largest(works: Callable[[float], bool]) -> float:
    """Наибольшая доля нагрузки от 0 до 1, при которой условие выполняется."""
    lo, hi = 0.0, 1.0
    for _ in range(24):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if works(mid) else (lo, mid)
    return lo


# ---------------------------------------------------------------------- режим целиком
def _areas(sheet: Any, module: str, roles: dict[str, Any]) -> dict[str, float | None]:
    """Площади аппаратов, м²: принятая в подборе, а до него — расчётная (с запасом)."""
    eq = sheet.model.equipment
    return {role: num(eq.get(f"{module}.{role}", {}).get("F")) or hx.f_est for role, hx in roles.items()}


def _resolve(h: Hydro, c: CheckRegime) -> OwnRegime:
    tc, off = h.m.tech_conditions, set(c.off)
    names = {m: module_title(h, m) for m in (*h.circ, *h.zones)}
    summer = bool(h.zones) and all(k in off for k in h.circ)
    tn = c.tn if c.tn is not None else h.t_design
    tau1 = c.tau1 if c.tau1 is not None else h.summer()[0] if summer and c.tn is None else h.net_at(tn)[0]
    p1, p2 = (tc.p1_summer or h.p1, tc.p2_summer or h.p2) if summer else (h.p1, h.p2)
    p1, p2 = c.p1 if c.p1 is not None else p1, c.p2 if c.p2 is not None else p2
    return OwnRegime(c.name, tn, tau1, p1, p2, summer, h.rdd_drop(p1, p2) if p1 is not None and p2 is not None else 0.0,
                     [n for m, n in names.items() if m in off])


def _regime(sheet: Any, c: CheckRegime) -> OwnRegime:
    h, pipes = sheet.hydro, sheet.pipes
    r, off = _resolve(h, c), set(c.off)
    circ = {m: cc for m, cc in h.circ.items() if m not in off}
    zones = {m: z for m, z in h.zones.items() if m not in off}
    if not circ and not zones:
        r.checks.append((CHECK, "Выключены все контуры — считать нечего."))
        return r
    areas = {m: _areas(sheet, m, {"hx": cc.hx} if cc.hx else {}) for m, cc in circ.items()}
    areas |= {m: _areas(sheet, m, z.hx) for m, z in zones.items()}
    heats: dict[str, Heat] = {}

    def back(m: str) -> tuple[float, float]:
        mine = [heats[k] for k in circ if k in heats]
        g = sum(x.g for x in mine)
        k = zones[m].q_hx / sum(z.q_hx for z in zones.values())
        return g * k, sum(x.g * x.tau2 for x in mine) / g if g else 0.0

    def heat(m: str, share: float) -> Heat | None:
        return _circuit(h, circ[m], r, areas[m].get("hx"), share) if m in circ else \
            _zone(h, zones[m], r, areas[m], share, back(m))

    def short(b: Branch, x: Heat) -> float:
        """Сколько напора не хватает ветви с расходом x, кПа; давления остаются в ветви."""
        _hydraulics(h, pipes, r, b, x, {**{k: v.g for k, v in heats.items()}, b.module: x.g})
        return b.open - b.have

    def passes(b: Branch, share: float) -> bool:
        x = heat(b.module, share) if share > 0 else None
        return x is not None and short(b, x) <= SPARE_KPA
    r.branches = [Branch(m, module_title(h, m), None) for m in (*circ, *zones)]
    for _ in range(ROUNDS):                  # у ветвей общие участки, а обратная вода отопления греет I ступень ГВС
        for b in r.branches:
            b.share = 1.0 if passes(b, 1.0) else _largest(partial(passes, b))
            b.heat = heat(b.module, b.share) if b.share > 0.005 else None
            heats.pop(b.module, None)
            if b.heat:
                heats[b.module] = b.heat
    for b in r.branches:
        _verdict(b, heat(b.module, 1.0), short, r)
        b.points = b.points if b.heat else []
        if b.heat:
            short(b, b.heat)                 # давления — с расходом, который пройдёт
    r.checks += _whole(sheet, r)
    return r


def _verdict(b: Branch, full: Heat | None, short: Callable[[Branch, Heat], float], r: OwnRegime) -> None:
    """Вывод по ветви: справляется, впритык или сколько даст."""
    if b.share >= 1.0:
        if b.heat and b.heat.hot:
            b.state = CHECK
            b.notes.append(f"Площадь впритык: обратная вода {f(b.heat.tau2, 0)} °C горячее обычной, расход из сети "
                           "больше.")
        return
    b.state = BAD
    if full is None:
        b.notes.append(f"Вода сети {f(r.tau1, 0)} °C не нагреет до нужной температуры.")
    elif full.hot:
        b.notes.append(f"При воде сети {f(r.tau1, 0)} °C площади теплообменника не хватает, а нужный тогда расход "
                       f"{f(full.g, 1)} т/ч не пройдёт.")
    else:
        lack, need = short(b, full), b.rest + b.open
        b.notes.append(f"Напора не хватает на {f(lack, 0)} кПа: ветви нужно {f(need, 0)} кПа, есть "
                       f"{f(need - lack, 0)} кПа.")
    if b.share > 0.005:
        b.notes.append(f"Узел даст {f(b.share * 100, 0)} % нужной теплоты.")
    elif full is not None:
        b.notes.append("Нагрева не будет.")


def _whole(sheet: Any, r: OwnRegime) -> list[tuple[str, str]]:
    """Проверки узла в целом: расходомер, вскипание, зависимые системы."""
    h, out = sheet.hydro, []
    if r.g and sheet.analysis:
        lo, hi = meter_range(sheet)
        v = m3h(r.g, r.tau1)
        if hi:
            ok = lo <= v <= hi
            out.append((OK if ok else CHECK, f"Расходомер: {f(v, 2)} м³/ч, диапазон прибора {f(lo, 2)}–{f(hi, 1)} м³/ч"
                        + ("." if ok else " — расход вне диапазона.")))
    points = [p for b in r.branches for p in b.points[:next((i for i, p in enumerate(b.points)
                                                             if p.kind in ("hx", "sys")), len(b.points))]]
    if points and r.p1 is not None:
        low, boil = min(p.p for p in points), p_sat(r.tau1) - 101.3
        if low <= boil + 50:
            out.append((BAD, f"Вода может вскипеть: наименьшее давление {f(low / 1000, 2)} МПа, при {f(r.tau1, 0)} °C "
                             f"нужно не менее {f((boil + 50) / 1000, 2)} МПа."))
    for b in r.branches:
        cc = h.circ.get(b.module)
        if cc and not cc.c.independent and cc.p_static is not None and r.p2 is not None and r.p2 < cc.p_static:
            out.append((BAD, f"{b.title}: давление в обратном {f(r.p2, 2)} МПа ниже статики системы "
                             f"{f(cc.p_static, 2)} МПа — верхние приборы опорожнятся."))
    if r.p1 is None or r.p2 is None:
        out.append((CHECK, f"Нет давлений P1 и P2: напор ветвей принят расчётный, {f(h.rdd_set, 0)} кПа."))
    elif r.p1 <= r.p2:
        out.append((BAD, "Давление в подающем не выше обратного — циркуляции сетевой воды не будет."))
    if h.h_makeup is not None and r.p2 is not None:
        top = max(c.h_top_m for c in h.m.circuits if c.h_top_m is not None and c.independent) + 10
        need = max(0.0, top - r.p2 / MPA_PER_M)
        if need > h.h_makeup + 0.05:
            out.append((CHECK, f"Подпитке нужен напор {f(need, 1)} м, насосы подобраны на {f(h.h_makeup, 1)} м."))
    return out


def solve(sheet: Any) -> list[OwnRegime]:
    return [_regime(sheet, c) for c in sheet.model.check_regimes]


def as_dict(own: list[OwnRegime]) -> list[dict]:
    """Шаг «Режимы» программы."""
    def rnd(x: float | None, n: int) -> float | None:
        return round(x, n) if x is not None else None
    return [{"name": r.name, "tn": rnd(r.tn, 1), "tau1": rnd(r.tau1, 1), "tau2": rnd(r.tau2, 1), "p1": r.p1, "p2": r.p2,
             "g": rnd(r.g, 2), "rdd": rnd(r.rdd, 0), "off": r.off, "summer": r.summer, "state": r.state,
             "checks": [{"state": s, "text": t} for s, t in r.checks],
             "rows": [{"id": b.module, "title": b.title, "state": b.state, "share": round(b.share * 100),
                       "notes": b.notes, "need": rnd(b.rest + b.open, 0), "avail": rnd(b.rest + b.have, 0),
                       **({"q": rnd(b.heat.q, 0), "g": rnd(b.heat.g, 2), "tau2": rnd(b.heat.tau2, 1),
                           "t1": rnd(b.heat.t1, 1), "t2": rnd(b.heat.t2, 1), "margin": rnd(b.heat.margin, 0)}
                          if b.heat else {})} for b in r.branches]} for r in own]
