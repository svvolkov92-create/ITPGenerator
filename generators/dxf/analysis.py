"""Проверки режимов ИТП поверх предварительного расчёта (calcparams.Hydro).

    насосы        — характеристика Q–H из каталога и характеристика сети, рабочая точка;
    ГВС           — три режима теплообменника (излом, лето, Р1);
    пьезометр     — давление по элементам от ввода до выхода, по контурам и режимам;
    расходомеры   — диапазон режимов узла учёта против диапазонов приборов;
    кавитация     — допустимый перепад на регулирующих клапанах и РДД.

Всё, чего нет в паспортах (коэффициент кавитации, диапазоны расходомеров), — допущения из настроек
расчёта, помеченные в результате; паспортные значения их заменяют.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from .calcparams import DN_SERIES, DT_CIRC, K_FLOW, MIX_HEAD, PIPE_ID, Hydro, ZoneCalc, dn_for, f, m3h, num
from .elementcalc import ElementCalc, Row

RUN_OUT = 1.3                   # рабочая подача больше расчётной во столько раз — нужно регулирование
P_ATM = 0.1013                  # МПа
METER_DN = tuple(d for d in DN_SERIES if d <= 200)
# доля потерь ИТП до модулей (грязевик и узел учёта на подающем) и после них — поровну
INLET_SHARE = 0.5


def p_sat(t: float) -> float:
    """Давление насыщения воды, кПа абс. (уравнение Антуана; 40…180 °C, погрешность до 0,5 %)."""
    if t <= 100:
        a, b, c = 8.07131, 1730.63, 233.426
    else:
        a, b, c = 8.14019, 1810.94, 244.485
    return 10 ** (a - b / (c + t)) * 0.1333224


# ---------------------------------------------------------------------- насосы
def parse_curve(text: str | None) -> list[tuple[float, float]]:
    """Точки характеристики «Q:H; Q:H …» (м³/ч и м). Запятая — десятичная."""
    if not text or not str(text).strip():
        return []
    pts = []
    for part in re.split(r"[;\n]+", str(text)):
        if not part.strip():
            continue
        m = re.fullmatch(r"\s*(\d+(?:[.,]\d+)?)\s*[:/ ]\s*(\d+(?:[.,]\d+)?)\s*", part)
        if not m:
            raise ValueError(f"точка характеристики «{part.strip()}»: нужен вид Q:H, например 10:12,5")
        pts.append((float(m[1].replace(",", ".")), float(m[2].replace(",", "."))))
    pts.sort()
    if len(pts) < 2:
        raise ValueError("нужно не меньше двух точек характеристики")
    if any(a[0] == b[0] for a, b in zip(pts, pts[1:], strict=False)):
        raise ValueError("две точки характеристики с одной подачей")
    return pts


def curve_at(pts: list[tuple[float, float]], q: float) -> float | None:
    """Напор по точкам (линейно между ними). За пределами заданных точек — нет данных."""
    if q < pts[0][0] - 1e-9 or q > pts[-1][0] + 1e-9:
        return None
    for (q0, h0), (q1, h1) in zip(pts, pts[1:], strict=False):
        if q <= q1 + 1e-9:
            return h0 + (h1 - h0) * (q - q0) / (q1 - q0)
    return pts[-1][1]


@dataclass
class PumpCheck:
    key: str
    title: str
    q0: float | None                   # требуемая подача, м³/ч
    h0: float | None                   # требуемый напор с запасом, м
    h_net: float | None                # потери сети при q0 (без запаса), м
    h_stat: float = 0.0                # статическая часть (подъём), м
    curve: list[tuple[float, float]] = field(default_factory=list)
    nominal: tuple[float, float] | None = None      # номинальная точка, если характеристики нет
    qw: float | None = None            # рабочая точка
    hw: float | None = None
    reserve: float | None = None       # запас напора при q0 к потребному, %
    status: str = "none"               # ok | warn | bad | none
    text: str = ""

    def net(self, q: float) -> float | None:
        if not self.q0 or self.h_net is None:
            return None
        return self.h_stat + (self.h_net - self.h_stat) * (q / self.q0) ** 2


def pump_check(key: str, title: str, q0: float | None, h0: float | None, h_net: float | None, h_stat: float,
               curve_text: str | None, nominal: str | None = None) -> PumpCheck:
    c = PumpCheck(key, title, q0, h0, h_net, h_stat)
    try:
        c.curve = parse_curve(curve_text)
    except ValueError as exc:
        c.status, c.text = "bad", f"Характеристика не читается: {exc}."
        return c
    if not q0 or h_net is None or h0 is None:
        c.text = "Нет требуемых подачи или напора — рабочую точку не найти."
        return c
    nom = re.fullmatch(r"\s*(\d+(?:[.,]\d+)?):(\d+(?:[.,]\d+)?)\s*", nominal or "")
    if not c.curve and nom:
        qn, hn = c.nominal = (float(nom[1].replace(",", ".")), float(nom[2].replace(",", ".")))
        ok = q0 <= qn + 1e-6 and h0 <= hn + 1e-6
        c.status = "ok" if ok else "warn" if q0 <= qn * 1.2 and h0 <= hn * 1.2 else "bad"
        c.text = (f"Номинал {f(qn, 1)} м³/ч, {f(hn, 1)} м "
                  + ("не меньше требуемых " if ok else "меньше требуемых ") + f"{f(q0, 2)} м³/ч, {f(h0, 1)} м. "
                  + ("Рабочая точка — по графику изготовителя." if c.status != "bad" else "Насос не подходит."))
        return c
    if not c.curve:
        c.text = "Характеристика насоса не введена: показана только характеристика сети."
        return c
    hp = curve_at(c.curve, q0)
    if hp is None:
        c.status = "bad"
        c.text = (f"Требуемая подача {f(q0, 2)} м³/ч вне заданной характеристики "
                  f"({f(c.curve[0][0], 1)}–{f(c.curve[-1][0], 1)} м³/ч) — насос не подходит или точек мало.")
    else:
        c.reserve = (hp / h_net - 1) * 100 if h_net > 0 else None
        if hp >= h0 - 1e-6:
            c.status = "ok"
            c.text = f"Напор при расчётной подаче {f(hp, 1)} м ≥ требуемых {f(h0, 1)} м."
        elif hp >= h_net - 1e-6:
            c.status = "warn"
            c.text = (f"Напор при расчётной подаче {f(hp, 1)} м покрывает потери {f(h_net, 1)} м, но меньше требуемых "
                      f"с запасом {f(h0, 1)} м.")
        else:
            c.status = "bad"
            c.text = f"Напора не хватает: {f(hp, 1)} м при расчётной подаче, нужно {f(h_net, 1)} м."
    # рабочая точка: пересечение характеристик насоса и сети (разность монотонно убывает)
    lo, hi = c.curve[0][0], c.curve[-1][0]

    def diff(q: float) -> float:
        return (curve_at(c.curve, q) or 0) - (c.net(q) or 0)
    if diff(lo) >= 0 >= diff(hi):
        for _ in range(60):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if diff(mid) > 0 else (lo, mid)
        c.qw, c.hw = lo, c.net(lo)
        c.text += f" Рабочая точка: {f(c.qw, 2)} м³/ч, {f(c.hw, 1)} м."
        if c.status == "ok" and c.qw > q0 * RUN_OUT:
            c.status = "warn"
            c.text += " Подача больше расчётной более чем на 30 % — нужны частотное регулирование или меньший насос."
    elif c.status == "ok":
        c.status = "warn"
        c.text += (" Без регулирования рабочая точка — правее конца характеристики: нужны частотное регулирование "
                   "или балансировка.")
    return c


def pump_checks(h: Hydro) -> list[PumpCheck]:
    s = h.s
    out: list[PumpCheck] = []
    k = 1 + s.pump_margin_pct / 100

    def eq(key: str, code: str) -> str | None:
        return h.m.equipment.get(key, {}).get(code)

    def add(key: str, title: str, q0: float | None, h0: float | None, h_net: float | None, stat: float) -> None:
        out.append(pump_check(key, title, q0, h0, h_net, stat, eq(key, "QH"), eq(key, "NOM")))
    for cid, cc in h.circ.items():
        if cc.c.connection == "direct":
            continue
        dep = not cc.c.independent
        key = f"{cid}.{'mix_pump' if dep else 'pump'}"
        g = cc.g_mix if dep else cc.g_sec
        q0 = m3h(g, cc.c.t_return) if g else None
        what = "насос смешения" if dep else "циркуляционный насос"
        h_net = None if cc.head is None else cc.head - MIX_HEAD if dep else cc.head / k
        add(key, f"{cid} · {cc.c.name}: {what}", q0, cc.head, h_net, 0.0)
    for z in h.zones.values():
        if z.booster == "itp":
            key = f"{z.id}.bst_pump"
            h_net = z.bst_h / k if z.bst_h else None
            stat = max(0.0, h_net - z.losses_m) if h_net else 0.0
            add(key, f"{z.name}: повысительный насос", z.bst_g, z.bst_h, h_net, stat)
    # циркуляция ГВС: без потерь в системе от ВК подачу и напор задаёт инженер в подборе позиции
    for z in h.zones.values():
        key = f"{z.id}.circ_pump"
        if z.circ_h and z.g_circ and h.m.gvs:
            add(key, f"{z.name}: насос циркуляции", m3h(z.g_circ, h.m.gvs.t_hot - DT_CIRC), z.circ_h, z.circ_h / k, 0.0)
            continue
        q0, h0 = num(eq(key, "G")), num(eq(key, "H"))
        if q0 and h0:
            add(key, f"{z.name}: насос циркуляции", q0, h0, h0, 0.0)
    key = "MU.mu_pump"
    q0, h0 = h.g_fill, h.h_makeup
    if q0 and h0:
        add(key, "Насос подпитки", q0, h0, h0, h0)                    # напор почти весь — подъём
    return out


# ---------------------------------------------------------------------- пьезометр
@dataclass
class PiezoPoint:
    name: str
    p: float                   # давление после элемента, МПа
    dp: float                  # потери на элементе, кПа


@dataclass
class Piezo:
    id: str                    # модуль: C1, GVS …
    title: str
    regime: str                # id режима
    regime_name: str
    p1: float
    p2: float
    g: float                   # расход из сети через модуль, т/ч
    points: list[PiezoPoint]
    valve_dp: float            # фактический перепад на клапане, кПа
    valve_p: float             # давление перед клапаном, МПа
    t1: float
    rdd_dp: float
    rdd_p: float | None        # давление перед РДД, МПа
    rdd_t: float
    warnings: list[str] = field(default_factory=list)


def _module_piezo(h: Hydro, mid: str, title: str, reg: str, reg_name: str, p1: float, p2: float, g: float,
                  g_design: float, t1: float, t2: float, parts: list[tuple[str, float]]) -> Piezo:
    """Давление по элементам. parts — потери аппаратов после клапана в этом режиме, кПа.
    Перепад модуля держит РДД (или весь напор ввода без него), излишек гасит клапан."""
    tc = h.m.tech_conditions
    k = (g / g_design) ** 2 if g_design else 0.0
    avail = (p1 - p2) * 1000
    rdd = h.rdd_drop(p1, p2)
    inlet = (h.itp(mid, reg) if reg in h.losses.get(mid, {}) else h.itp(mid) * k) * INLET_SHARE
    rest = parts
    valve = avail - rdd - 2 * inlet - sum(dp for _, dp in rest)
    pts, p = [PiezoPoint("Ввод", p1, 0.0)], p1

    def step(name: str, dp: float) -> float:
        nonlocal p
        before = p
        p -= dp / 1000
        pts.append(PiezoPoint(name, p, dp))
        return before
    step("Грязевик, учёт Т1", inlet)
    rdd_p = None
    if tc.rdd and tc.rdd_place == "supply":
        rdd_p = step("РДД", rdd)
    valve_p = step("Регулирующий клапан", valve)
    for n, dp in rest:
        step(n, dp)
    if tc.rdd and tc.rdd_place == "return":
        rdd_p = step("РДД", rdd)
    step("Учёт, грязевик Т2", inlet)
    z = Piezo(mid, title, reg, reg_name, p1, p2, g, pts, valve, valve_p, t1, rdd, rdd_p,
              t1 if tc.rdd_place == "supply" else t2)
    if valve < 0:
        z.warnings.append(f"{title}, {reg_name.lower()}: располагаемого напора {f(avail, 0)} кПа не хватает — "
                          f"на регулирующий клапан остаётся {f(valve, 0)} кПа.")
    return z


def piezo(h: Hydro) -> list[Piezo]:
    s, tc = h.s, h.m.tech_conditions
    if h.p1 is None or h.p2 is None:
        return []
    ps1, ps2 = tc.p1_summer or h.p1, tc.p2_summer or h.p2
    out = []
    for cid, cc in h.circ.items():
        r1 = cc.regimes["P1"]
        parts = [("Теплообменник", s.dp_hx_kpa)] if cc.hx else [("Система отопления", cc.c.dp_system_kpa or 0.0)]
        for rid, rname in (("P1", "Р1 (срезка)"), ("P2", "Точка излома")):
            r = cc.regimes.get(rid)
            if r:
                k = (r.g_net / r1.g_net) ** 2 if r1.g_net else 0.0
                now = [(n, dp * k) for n, dp in parts]
                if h.two_stage and h.zones:
                    now.append(("ГВС, I ступень", h.stage1_dp(rid)))
                out.append(_module_piezo(h, cid, f"{cid} · {cc.c.name}", rid, rname, h.p1, h.p2, r.g_net, r1.g_net,
                                         r.tau1, r.tau2, now))
    names = {"break": "P2", "summer": "S", "p1": "P1"}
    for z in h.zones.values():
        for gr in z.regimes:
            p1, p2 = (ps1, ps2) if gr.id == "summer" else (h.p1, h.p2)
            rid = names[gr.id]
            parts = [("Теплообменник ГВС", h.zone_hx_dp(z, rid))] if "hx" in z.hx else \
                [("ГВС, II ступень", h.zone_hx_dp(z, rid)), ("ГВС, I ступень", h.stage1_dp(rid))]
            out.append(_module_piezo(h, z.id, z.name, rid, gr.name, p1, p2, gr.g_net, z.g_net_break,
                                     gr.tau1, gr.tau2, parts))
    return out


# ---------------------------------------------------------------------- кавитация
@dataclass
class CavCheck:
    key: str
    title: str
    regime: str
    t: float
    p1: float                  # перед клапаном, МПа изб.
    ps: float                  # давление насыщения, кПа абс.
    z: float
    z_src: str                 # pick — паспорт, cfg — допущение
    dp: float                  # перепад в режиме, кПа
    dp_allow: float

    @property
    def ok(self) -> bool:
        return self.dp <= self.dp_allow + 1e-9

    @property
    def reserve(self) -> float:
        return self.dp_allow - self.dp


def dp_allow(p1_mpa: float, t: float, z: float) -> float:
    """Δp доп = z·(P1 − Pнас), абсолютные давления, кПа."""
    return max(0.0, z * ((p1_mpa + P_ATM) * 1000 - p_sat(t)))


def cavitation(h: Hydro, pz: list[Piezo]) -> list[CavCheck]:
    """Худший режим каждого клапана: перепад — фактический в этом режиме (клапан гасит излишек напора).
    РДД — при наибольшем располагаемом напоре по ТУ."""
    best: dict[str, CavCheck] = {}

    def add(key: str, title: str, regime: str, t: float, p1: float, dp: float) -> None:
        zp = num(h.m.equipment.get(key, {}).get("Z"))
        z = zp or h.s.cav_z
        c = CavCheck(key, title, regime, t, p1, p_sat(t), z, "pick" if zp else "cfg", dp, dp_allow(p1, t, z))
        if key not in best or c.reserve < best[key].reserve:
            best[key] = c
    for p in pz:
        if p.valve_dp > 0:
            add(f"{p.id}.reg_valve", f"{p.title}: регулирующий клапан", p.regime_name, p.t1, p.valve_p, p.valve_dp)
    if h.m.tech_conditions.rdd and None not in (h.p1_max, h.p2_min) and pz:
        assert h.p1_max is not None and h.p2_min is not None
        drop = h.rdd_drop(h.p1_max, h.p2_min)
        on_sup = h.m.tech_conditions.rdd_place == "supply"
        inlet = max(h.itp(p.id) for p in pz) * INLET_SHARE
        tau1, tau2 = h.net_design()
        before = h.p1_max - inlet / 1000 if on_sup else h.p2_min + (drop + inlet) / 1000
        add("INLET.rdd", "Ввод: регулятор перепада", "наибольший напор по ТУ", tau1 if on_sup else (tau2 or 70.0),
            before, drop)
    return list(best.values())


# ---------------------------------------------------------------------- расходомеры
@dataclass
class MeterDn:
    dn: int
    gmin: float                # м³/ч
    gmax: float
    v: float                   # скорость при наибольшем расходе режимов, м/с
    src: str                   # pick — паспорт, cfg — допущение
    ok: bool
    name: str = ""


@dataclass
class MeterCheck:
    flows: list[tuple[str, float]]         # режим, м³/ч
    meters: list[MeterDn]
    pick: int | None                       # DN, рекомендуемый по диапазону
    dn_speed: int | None                   # DN по скорости ≤ 2 м/с (прежняя оценка)
    text: str
    ok: bool
    notes: list[str] = field(default_factory=list)


def _night(z: ZoneCalc, t_hot: float, tau1: float, dt: float) -> float | None:
    """Ночью летом — только потери циркуляции: греющая остывает до t циркуляции + δmin."""
    t2 = t_hot - DT_CIRC + dt
    return K_FLOW * z.q_circ / (tau1 - t2) if z.q_circ and tau1 > t2 else None


def meter_check(h: Hydro) -> MeterCheck:
    tau1 = h.net_design()[0]
    tb = h.net_break()[0]
    flows = [("Зима, Р1", m3h(h.g_net_p1, tau1)), ("Точка излома", m3h(h.g_net_p2, tb))]
    notes: list[str] = []
    if h.zones and h.m.gvs:
        ts, given = h.summer()
        g_s = sum(r.g_net for z in h.zones.values() for r in z.regimes if r.id == "summer")
        if g_s:
            flows.append(("Лето, наибольший", m3h(g_s, ts)))
        night = [_night(z, h.m.gvs.t_hot, ts, h.s.dt_min) for z in h.zones.values()]
        if all(x is not None for x in night):
            flows.append(("Лето, ночь (циркуляция)", m3h(sum(x or 0 for x in night), ts)))
        else:
            notes.append("Ночной летний расход не посчитан: нет теплопотерь циркуляции ГВС или τ1 летом мала.")
        if not given:
            notes.append("τ1 летом в ТУ не задана — принята точка излома.")
    flows = [(n, x) for n, x in flows if x > 0]
    lo, hi = min(x for _, x in flows), max(x for _, x in flows)
    own = {m.dn: m for m in h.m.meters}
    meters = []
    for dn in sorted(set(METER_DN) | set(own)):
        area = math.pi * (PIPE_ID.get(dn, dn) / 1000) ** 2 / 4 * 3600
        # диапазон прибора — по условному проходу: у расходомеров внутренний диаметр равен DN
        gmax = math.pi * (dn / 1000) ** 2 / 4 * 3600 * h.s.meter_v_max
        gmin, src, name = gmax / h.s.meter_range, "cfg", ""
        if dn in own:
            gmin, gmax, src, name = own[dn].gmin, own[dn].gmax, "pick", own[dn].name
        meters.append(MeterDn(dn, gmin, gmax, hi / area, src, gmin <= lo + 1e-9 and hi <= gmax + 1e-9, name))
    dn_speed = dn_for(h.g_net, 2.0, tau1)
    good = [m for m in meters if m.ok]
    calm = [m for m in good if m.v <= 3.0]                    # потери в расходомере невелики
    pick = calm[0].dn if calm else good[-1].dn if good else None
    if pick:
        text = f"DN {pick} покрывает все режимы: от {f(lo, 2)} до {f(hi, 2)} м³/ч."
        if dn_speed and dn_speed != pick:
            sp = next((m for m in meters if m.dn == dn_speed), None)
            if sp and not sp.ok:
                text += f" DN {dn_speed}, выбранный только по скорости, режимы не покрывает."
    else:
        text = (f"Ни один DN не покрывает режимы от {f(lo, 2)} до {f(hi, 2)} м³/ч: нужен прибор с большим "
                "диапазоном или отдельный летний расходомер.")
    return MeterCheck(flows, meters, pick, dn_speed, text, bool(pick), notes)


# ---------------------------------------------------------------------- всё вместе
@dataclass
class Analysis:
    pumps: list[PumpCheck]
    piezo: list[Piezo]
    cavitation: list[CavCheck]
    meter: MeterCheck

    def annotate(self, key: str | None, e: ElementCalc) -> None:
        """Карточка элемента: рабочая точка насоса, допустимый перепад клапана, диапазон расходомера."""
        for p in self.pumps:
            if p.key == key and p.nominal:
                e.groups.append(("Проверка по номиналу", [
                    Row("Номинальная точка", f"{f(p.nominal[0], 1)} м³/ч, {f(p.nominal[1], 1)} м", "ref", p.text,
                        p.status != "ok")]))
                if p.status != "ok":
                    e.warnings.append(p.text)
            if p.key == key and p.curve:
                bad = p.status in ("bad", "warn")
                rows = [Row("Рабочая точка", f"{f(p.qw, 2)} м³/ч, {f(p.hw, 1)} м" if p.qw is not None else "—",
                            "calc", "пересечение характеристик насоса и сети H = Hст + (H0 − Hст)·(Q/Q0)²", bad)]
                if p.reserve is not None:
                    rows.append(Row("Запас напора при расчётной подаче", f"{f(p.reserve, 0)} %", "calc",
                                    "к потерям сети без запаса", p.reserve < 0))
                e.groups.append(("Характеристика Q–H", rows))
                if bad:
                    e.warnings.append(p.text)
        for c in self.cavitation:
            if c.key == key:
                e.groups.append((f"Кавитация: {c.regime}", [
                    Row("Перепад на клапане", f"{f(c.dp, 0)} кПа", "calc", "гасит излишек напора в этом режиме"),
                    Row("Допустимый перепад", f"{f(c.dp_allow, 0)} кПа", "calc", dp_allow_text(c), not c.ok),
                    Row("Коэффициент z", f(c.z, 2), c.z_src,
                        "" if c.z_src == "pick" else "допущение до подбора — уточните по паспорту")]))
                if not c.ok:
                    e.warnings.append(f"Возможна кавитация: перепад {f(c.dp, 0)} кПа больше допустимого "
                                      f"{f(c.dp_allow, 0)} кПа.")
        if key in ("INLET.fe1", "INLET.fe2"):
            dn = num(next((r.value for r in e.rows() if r.name == "Условный проход DN"), None))
            m = next((x for x in self.meter.meters if x.dn == dn), None)
            if m:
                lo, hi = min(q for _, q in self.meter.flows), max(q for _, q in self.meter.flows)
                e.groups.append(("Диапазон", [
                    Row("Расходы по режимам", f"{f(lo, 2)}…{f(hi, 2)} м³/ч", "calc",
                        "от летнего до зимнего" if any(n.startswith("Лето") for n, _ in self.meter.flows)
                        else "от точки излома до зимнего"),
                    Row(f"Диапазон прибора DN {m.dn}", f"{f(m.gmin, 2)}…{f(m.gmax, 1)} м³/ч", m.src,
                        m.name if m.src == "pick" else "допущение до выбора прибора — введите паспорт", not m.ok)]))
                if not m.ok:
                    e.warnings.append(self.meter.text)

    def checks(self) -> list[dict]:
        """В том же виде, что проверки схемы (checks.Protocol)."""
        def row(name: str, errors: list[str], warnings: list[str]) -> dict:
            return {"check": name, "ok": not errors, "errors": errors, "warnings": warnings}
        out = [row("Насосы: рабочая точка по характеристике Q–H",
                   [f"{p.title}. {p.text}" for p in self.pumps if p.status == "bad"],
                   [f"{p.title}. {p.text}" for p in self.pumps if p.status == "warn"])]
        if self.piezo:
            out.append(row("Располагаемый напор по режимам", [w for p in self.piezo for w in p.warnings], []))
        bad = [f"{c.title}, {c.regime}: перепад {f(c.dp, 0)} кПа больше допустимого {f(c.dp_allow, 0)} кПа"
               + ("" if c.z_src == "pick" else f" при z = {f(c.z, 2)} (допущение — уточните по паспорту)")
               for c in self.cavitation if not c.ok]
        sure = [c.z_src == "pick" for c in self.cavitation if not c.ok]
        errs = [b for b, s in zip(bad, sure, strict=True) if s]
        out.append(row("Кавитация регулирующих клапанов и РДД", errs, [b for b in bad if b not in errs]))
        out.append(row("Расходомер узла учёта по диапазону режимов", [],
                       ([] if self.meter.ok else [self.meter.text])))
        return out


def analyse(h: Hydro, exact: list[Piezo] | None = None) -> Analysis:
    """exact — давления по элементам из pressures.py; без длин труб потери обвязки берутся из настроек."""
    pz = exact or piezo(h)
    return Analysis(pump_checks(h), pz, cavitation(h, pz), meter_check(h))


def dp_allow_text(c: CavCheck) -> str:
    """Подстановка в формулу допустимого перепада."""
    return (f"Δpдоп = z·(P1 − Pнас) = {f(c.z, 2)}·({f((c.p1 + P_ATM) * 1000, 0)} − {f(c.ps, 1)}) = "
            f"{f(c.dp_allow, 0)} кПа (абсолютные давления)")

