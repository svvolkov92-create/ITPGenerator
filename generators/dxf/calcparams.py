"""Предварительный расчёт ИТП и расчётные параметры каждого элемента схемы.

Это не расчётное ядро (ТЗ 5): формулы упрощённые, свойства воды — константы. Назначение — чтобы у
каждого элемента схемы были параметры с источником и формулой, спецификация была заполнена, а то,
что может дать только производитель, попало в опросные листы. Результаты расчётного ядра
(model.results) и подобранное оборудование (model.equipment) важнее всего, что считается здесь.

Источник каждой строки параметров:
    in    — исходные данные (ввод), tu — технические условия, cfg — настройка расчёта,
    calc  — расчёт по исходным данным, pre — предварительная оценка (уточняется),
    pick  — подобранное оборудование, none — нет данных (опросный лист производителю).
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from .model import Circuit, ProjectModel

CP = 4.19                       # кДж/(кг·К)
K_FLOW = 3.6 / CP               # т/ч на 1 кВт при Δt = 1 К
G_ACC = 9.81
MPA_PER_M = 0.00981             # 1 м вод. ст.
DN_SERIES = (15, 20, 25, 32, 40, 50, 65, 80, 100, 125, 150, 200, 250, 300, 350, 400)   # ГОСТ 28338
KVS_SERIES = (0.4, 0.63, 1.0, 1.6, 2.5, 4.0, 6.3, 10.0, 16.0, 25.0, 40.0, 63.0, 100.0, 160.0, 250.0)
KVS_DN = ((4.0, 15), (6.3, 20), (10.0, 25), (16.0, 32), (25.0, 40), (40.0, 50), (63.0, 65), (100.0, 80),
          (160.0, 100), (250.0, 125))          # типичный ряд двухходовых клапанов: наибольший Kvs при DN
TANK_SERIES = (8, 12, 18, 24, 35, 50, 80, 100, 140, 200, 250, 300, 400, 500, 600, 800, 1000, 1500, 2000, 3000)
SCALES_MPA = (0.6, 1.0, 1.6, 2.5, 4.0)
# относительное расширение воды при нагреве от 10 °C (по плотности воды)
EXPANSION = ((10, 0.0), (40, 0.0076), (50, 0.0118), (60, 0.0168), (70, 0.0224), (80, 0.0287), (90, 0.0356),
             (95, 0.0393), (100, 0.0432), (110, 0.0512))
MAKEUP_SHARE = 0.0075           # подпитка закрытой системы, доля объёма в час (СП 124.13330)
DRAIN_DN = ((65, 25), (125, 40), (150, 50), (250, 80), (400, 100))   # спускник по DN трубы (оценка)
DESIGN_T_MAX = 150              # расчётная температура для опросных листов, °C
SRC_NAMES = {"in": "ввод", "tu": "ТУ", "cfg": "настройка", "calc": "расчёт", "pre": "предв.",
             "pick": "подбор", "none": "нет данных", "ref": "справочник"}


# ---------------------------------------------------------------------- форматирование
def f(x: float | None, d: int = 1) -> str:
    """Число по-русски: запятая, без лишних нулей после округления до d знаков."""
    if x is None or not math.isfinite(x):
        return "—"
    s = f"{x:.{d}f}".rstrip("0").rstrip(".") if d else f"{x:.0f}"
    return s.replace(".", ",").replace("-", "−")


def num(s: str | None) -> float | None:
    """Число из атрибута или поля оборудования: «0,6 МПа» → 0.6, «19,4» → 19.4."""
    if not s:
        return None
    m = re.search(r"-?\d+(?:[.,]\d+)?", str(s))
    return float(m.group(0).replace(",", ".")) if m else None


def range_max(s: str | None) -> float | None:
    """Верхний предел диапазона «0–1,6 МПа» → 1.6."""
    if not s:
        return None
    vals = re.findall(r"\d+(?:[.,]\d+)?", str(s))
    return float(vals[-1].replace(",", ".")) if vals else None


def dn_for(g_t_h: float | None, v_max: float) -> int | None:
    if not g_t_h or g_t_h <= 0:
        return None
    d_mm = math.sqrt(4 * g_t_h / 3600 / (math.pi * v_max)) * 1000
    return next((dn for dn in DN_SERIES if dn >= d_mm), DN_SERIES[-1])


def velocity(g_t_h: float, dn: float) -> float:
    return g_t_h / 3600 / (math.pi * (dn / 1000) ** 2 / 4)


def lmtd(a: float, b: float) -> float | None:
    if a <= 0 or b <= 0:
        return None
    return a if abs(a - b) < 1e-6 else (a - b) / math.log(a / b)


def interp(table: tuple, x: float) -> float:
    pts = sorted(table)
    if x <= pts[0][0]:
        return pts[0][1]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:], strict=False):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return pts[-1][1]


def kvs_pick(kv: float) -> float:
    return next((k for k in KVS_SERIES if k >= kv), KVS_SERIES[-1])


def kvs_for_authority(g: float, dp_min: float, dp_rest: float, auth_min: float) -> tuple[float, float, float]:
    """Kvs регулирующего клапана: наибольший из ряда, при котором потери на клапане не меньше
    заданных и авторитет не ниже минимального. Возвращает (Kv предельный, Kvs, Δp требуемое)."""
    dp_req = max(dp_min, auth_min / (1 - auth_min) * dp_rest) if auth_min < 1 else dp_min
    kv_max = g / math.sqrt(dp_req / 100) if g > 0 else 0.0
    below = [k for k in KVS_SERIES if k <= kv_max + 1e-9]
    return kv_max, (below[-1] if below else KVS_SERIES[0]), dp_req


def dn_for_kvs(kvs: float) -> int:
    return next((dn for k, dn in KVS_DN if kvs <= k), KVS_DN[-1][1])


def round_up(x: float, step: float) -> float:
    return math.ceil(x / step - 1e-9) * step


# ---------------------------------------------------------------------- расчёт ИТП
@dataclass
class HxCalc:
    """Один теплообменник (или ступень ГВС) в расчётном режиме."""
    title: str                 # «Отопление жилой части», «ГВС, II ступень»
    regime: str                # «зимний расчётный», «точка излома графика»
    q: float                   # нагрузка на один аппарат, кВт
    q_total: float             # нагрузка контура (ступени)
    tg1: float                 # греющая вода, вход/выход
    tg2: float
    th1: float                 # нагреваемая вода, вход/выход
    th2: float
    g_heat: float              # расход греющей через один аппарат, т/ч
    g_cold: float              # расход нагреваемой, т/ч
    count: int = 1
    note: str = ""
    lmtd: float | None = None
    f_est: float | None = None
    formulas: dict = field(default_factory=dict)


@dataclass
class CircCalc:
    c: Circuit
    hx: HxCalc
    g_net: float               # расход греющей воды на контур, т/ч
    g_sec: float               # расход в контуре, т/ч
    dn_net: int | None
    dn_sec: int | None
    kv: float
    kvs: float
    kvs_src: str
    dp_valve: float            # фактические потери на клапане при принятом Kvs, кПа
    auth: float
    head: float | None         # напор насоса, м
    p_static: float | None     # МПа
    v_l: float | None
    tank_v: float | None
    pset: float | None


class Hydro:
    """Предварительный расчёт по модели: контуры, ГВС, ввод. Всё в т/ч, °C, кПа, МПа, м."""

    def __init__(self, m: ProjectModel):
        self.m = m
        self.s = m.calc
        tc = m.tech_conditions
        self.nc = tc.network_curve or {}
        self.p1, self.p2, self.pst = tc.p1, tc.p2, tc.pst
        self.circ: dict[str, CircCalc] = {c.id: self._circuit(c) for c in m.circuits}
        self.gvs_hx: dict[str, HxCalc] = self._gvs() if m.gvs else {}
        g = m.gvs
        self.g_hot = K_FLOW * g.q_max_kw / (g.t_hot - g.t_cold_winter) if g and g.t_hot > g.t_cold_winter else None
        self.g_circ = K_FLOW * g.q_circ_kw / 10 if g and g.q_circ_kw else None
        # из сети ГВС берёт только II ступень (одноступенчатая — весь ТО): I ступень греет обратная вода отопления
        main = self.gvs_hx.get("hx_stage2") or self.gvs_hx.get("hx")
        self.g_gvs_net = main.g_heat if main else 0.0
        self.g_net = sum(cc.g_net for cc in self.circ.values()) + self.g_gvs_net
        vols = [c.volume_l for c in m.circuits if c.volume_l]
        self.v_total = sum(vols) if vols else None
        self.g_makeup = self.v_total / 1000 * MAKEUP_SHARE if self.v_total else None
        heights = [c.h_top_m for c in m.circuits if c.h_top_m is not None]
        self.h_makeup = None
        if heights and self.p2 is not None:
            self.h_makeup = max(5.0, max(heights) + 5 - self.p2 / MPA_PER_M)

    # --- график сети
    def net_at(self, tn: float) -> tuple[float, float | None]:
        table = self.nc.get("table") or []
        if table:
            rows = sorted(table, key=lambda r: r[0])
            t1 = interp(tuple((r[0], r[1]) for r in rows), tn)
            t2 = interp(tuple((r[0], r[2]) for r in rows), tn)
            return t1, t2
        t1 = float(self.nc.get("tau1") or 0)
        cut = self.nc.get("cutoff")
        return (min(t1, float(cut)) if cut else t1), float(self.nc.get("tau2") or 0) or None

    def net_design(self) -> tuple[float, float | None]:
        return self.net_at(float(self.nc.get("t_out_design", -30)))

    def net_break(self) -> tuple[float, float | None]:
        """Точка излома: τ1 = break_point, τ2 — по таблице графика при том же τ1."""
        brk = float(self.nc.get("break_point") or 70)
        table = self.nc.get("table") or []
        if table:
            t2 = interp(tuple(sorted((r[1], r[2]) for r in table)), brk)
            return brk, t2
        return brk, None

    # --- контур отопления/вентиляции (независимое присоединение)
    def _circuit(self, c: Circuit) -> CircCalc:
        s = self.s
        tau1, _ = self.net_design()
        tau2 = c.t_return + s.dt_min
        q = c.q_kw
        g_sec = K_FLOW * q / (c.t_supply - c.t_return) if c.t_supply > c.t_return else 0.0
        g_net = K_FLOW * q / (tau1 - tau2) if tau1 > tau2 else 0.0
        n_units = c.hx_count
        qu = c.hx_unit_q
        share = qu / q if q else 1.0
        L = lmtd(tau1 - c.t_supply, tau2 - c.t_return)
        f_est = qu * 1000 / (s.hx_k * L) * (1 + s.hx_reserve_pct / 100) if L else None
        hx = HxCalc(c.name, "зимний расчётный", qu, q, tau1, tau2, c.t_return, c.t_supply, g_net * share,
                    g_sec * share, n_units, "", L, f_est)
        hx.formulas = {
            "g_heat": f"G = 3,6·Q / (c·(τ1 − τ2)) = 3,6·{f(qu)} / (4,19·({f(tau1)} − {f(tau2)}))",
            "g_cold": f"G = 3,6·Q / (c·(t1 − t2)) = 3,6·{f(qu)} / (4,19·({f(c.t_supply)} − {f(c.t_return)}))",
            "tau2": f"τ2 = t2 + δmin = {f(c.t_return)} + {f(s.dt_min)}",
            "lmtd": f"Δtср = (Δtб − Δtм) / ln(Δtб/Δtм), Δtб = {f(tau1 - c.t_supply)}, Δtм = {f(tau2 - c.t_return)}",
            "f": f"F = Q / (k·Δtср)·(1 + z) = {f(qu * 1000, 0)} / ({f(s.hx_k, 0)}·{f(L, 2)})"
                 f"·{f(1 + s.hx_reserve_pct / 100, 2)}",
        }
        eq = self.m.equipment.get(f"{c.id}.reg_valve", {})
        kv, kvs_calc, _ = kvs_for_authority(g_net, s.dp_valve_kpa, s.dp_hx_kpa + s.dp_itp_kpa, s.auth_min)
        kvs_eq = num(eq.get("KVS"))
        kvs = kvs_eq or kvs_calc
        dpv = 100 * (g_net / kvs) ** 2
        auth = dpv / (dpv + s.dp_hx_kpa + s.dp_itp_kpa)
        head = None
        if c.dp_system_kpa is not None:
            head = (c.dp_system_kpa + s.dp_hx_kpa + s.dp_itp_kpa) / G_ACC * (1 + s.pump_margin_pct / 100)
        p_st = (c.h_top_m + 5) * MPA_PER_M if c.h_top_m is not None else None
        pset_eq = num(self.m.equipment.get(f"{c.id}.safety_valve", {}).get("PSET"))
        pset = pset_eq or (round_up(p_st + (head or 0) * MPA_PER_M + 0.05, 0.05) if p_st is not None else None)
        tank = None
        if c.volume_l and p_st is not None and pset:
            p_max = pset - 0.05
            e = interp(EXPANSION, c.t_supply)
            denom = 1 - (p_st + 0.1) / (p_max + 0.1)
            tank = c.volume_l * e / denom if denom > 0.05 else None
        return CircCalc(c, hx, g_net, g_sec, dn_for(g_net, s.v_max), dn_for(g_sec, s.v_max), kv, kvs,
                        "pick" if kvs_eq else "calc", dpv, auth, head, p_st, c.volume_l, tank, pset)

    # --- ГВС
    def _gvs(self) -> dict[str, HxCalc]:
        g, s = self.m.gvs, self.s
        assert g is not None
        tb1, tb2 = self.net_break()
        q = g.q_max_kw
        out: dict[str, HxCalc] = {}
        two_stage = self.m.scheme.template == "IND_GVS2M"
        if not two_stage:
            tg2 = s.t_gvs_return
            n = 2 if g.hx_redundancy.startswith("2") else 1
            qu = q / 2 if g.hx_redundancy == "2x50" else q
            hx = HxCalc("Горячее водоснабжение", "точка излома графика", qu, q, tb1, tg2, g.t_cold_winter, g.t_hot,
                        K_FLOW * qu / (tb1 - tg2), K_FLOW * qu / (g.t_hot - g.t_cold_winter), n)
            hx.formulas = {"tg2": f"τ2 после ТО ГВС — из настроек расчёта ({f(tg2)} °C)"}
            out["hx"] = self._hx_area(hx)
            return out
        res = self.m.results.get("GVS", {})
        t_ret_heat = tb2 if tb2 is not None else 40.0
        t_mid = min(g.t_hot - 5, t_ret_heat - s.dt_min)
        q1 = float(res.get("q_stage1_kw") or q * (t_mid - g.t_cold_winter) / (g.t_hot - g.t_cold_winter))
        q2 = float(res.get("q_stage2_kw") or q - q1)
        t_mid = g.t_cold_winter + (g.t_hot - g.t_cold_winter) * q1 / q if q else t_mid
        g_w = K_FLOW * q / (g.t_hot - g.t_cold_winter)
        st2 = HxCalc("ГВС, II ступень", "точка излома графика", q2, q2, tb1, t_ret_heat, t_mid, g.t_hot,
                     K_FLOW * q2 / (tb1 - t_ret_heat), g_w)
        st2.formulas = {"tg2": f"τ2 II ступени = τ2 графика в точке излома ({f(t_ret_heat)} °C)",
                        "t_mid": f"t после I ступени = tх + (tг − tх)·Q1/Q = {f(t_mid)} °C"}
        tg2_1 = s.t_gvs_return
        st1 = HxCalc("ГВС, I ступень", "точка излома графика", q1, q1, t_ret_heat, tg2_1, g.t_cold_winter, t_mid,
                     K_FLOW * q1 / (t_ret_heat - tg2_1) if t_ret_heat > tg2_1 else 0.0, g_w)
        st1.formulas = {"tg2": f"Греющая — обратная вода отопления {f(t_ret_heat)} °C, на выходе "
                               f"{f(tg2_1)} °C (настройка расчёта)",
                        "q1": f"Q1 = Q·(t − tх)/(tг − tх), t = τ2 − δmin = {f(t_ret_heat)} − {f(s.dt_min)}"}
        out["hx_stage2"] = self._hx_area(st2)
        out["hx_stage1"] = self._hx_area(st1)
        return out

    def _hx_area(self, hx: HxCalc) -> HxCalc:
        s = self.s
        hx.lmtd = lmtd(hx.tg1 - hx.th2, hx.tg2 - hx.th1)
        if hx.lmtd:
            hx.f_est = hx.q * 1000 / (s.hx_k * hx.lmtd) * (1 + s.hx_reserve_pct / 100)
        hx.formulas.update({
            "g_heat": f"G = 3,6·Q / (c·(τ1 − τ2)) = 3,6·{f(hx.q)} / (4,19·({f(hx.tg1)} − {f(hx.tg2)}))",
            "g_cold": "G = 3,6·Q / (c·(tг − tх)) по полной нагрузке ГВС",
            "lmtd": f"Δtср по противотоку, Δtб = {f(hx.tg1 - hx.th2)}, Δtм = {f(hx.tg2 - hx.th1)}",
            "f": f"F = Q / (k·Δtср)·(1 + z) = {f(hx.q * 1000, 0)} / ({f(s.hx_k, 0)}·{f(hx.lmtd, 2)})"
                 f"·{f(1 + s.hx_reserve_pct / 100, 2)}"})
        return hx

    # --- трубопроводы
    def flow(self, module: str, code: str) -> tuple[float | None, float | None, str]:
        """Расход, температура и пояснение для трубопровода code внутри модуля module."""
        m = self.m
        tau1, tau2 = self.net_design()
        if module in self.circ:
            cc = self.circ[module]
            c = cc.c
            if code == c.pipes[0]:
                return cc.g_sec, c.t_supply, f"расход контура {c.id}"
            if code == c.pipes[1]:
                return cc.g_sec, c.t_return, f"расход контура {c.id}"
            if code in ("Т1", "Т2"):
                return cc.g_net, cc.hx.tg1 if code == "Т1" else cc.hx.tg2, f"греющая вода контура {c.id}"
        g = m.gvs
        if g and module == "GVS":
            if code == g.pipes["hot"]:
                return self.g_hot, g.t_hot, "расход ГВС максимальный"
            if code == g.pipes["cold"]:
                return self.g_hot, g.t_cold_winter, "расход ГВС максимальный"
            if code == g.pipes["circ"]:
                return self.g_circ, g.t_hot - 10, "циркуляция: Qц / (c·10 °C)"
            if code in ("Т1", "Т2"):
                hx = self.gvs_hx.get("hx_stage2") or self.gvs_hx.get("hx")
                if code == "Т2" and "hx_stage1" in self.gvs_hx:
                    hx = max(self.gvs_hx.values(), key=lambda h: h.g_heat)
                return (hx.g_heat, hx.tg1 if code == "Т1" else hx.tg2, "греющая вода ГВС") if hx else (None, None, "")
        if module == "MU":
            return self.g_makeup, 70.0, "подпитка: 0,75 % объёма систем в час"
        if code == "Т1":
            return self.g_net, tau1, "сумма расходов греющей воды"
        if code == "Т2":
            return self.g_net, tau2, "сумма расходов греющей воды"
        for cid, cc in self.circ.items():
            if code in cc.c.pipes:
                return self.flow(cid, code)
        if g and code in g.pipes.values():
            return self.flow("GVS", code)
        return None, None, ""

    def pressure(self, module: str, code: str) -> tuple[float | None, str, str]:
        """Рабочее давление в трубопроводе, МПа: значение, источник, пояснение."""
        if module in self.circ and code in self.circ[module].c.pipes:
            cc = self.circ[module]
            if cc.p_static is None:
                return None, "none", "нет отметки верхней точки системы"
            p = cc.p_static + (cc.head or 0) * MPA_PER_M
            return p, "pre", f"Pст + H = ({f(cc.c.h_top_m)} + 5) м + {f(cc.head)} м"
        g = self.m.gvs
        if g and code in g.pipes.values():
            if g.h_cold_m is None:
                return None, "none", "нет напора ХВС на вводе"
            return g.h_cold_m * MPA_PER_M, "pre", f"гарантированный напор ХВС {f(g.h_cold_m)} м"
        if code == "Т1" and self.p1 is not None:
            return self.p1, "tu", "давление в подающем по ТУ"
        if code == "Т2" and self.p2 is not None:
            return self.p2, "tu", "давление в обратном по ТУ"
        return None, "none", ""

    def dns(self) -> dict[str, int]:
        """DN магистралей и трубопроводов контуров (подписи на схеме)."""
        out: dict[str, int] = {}
        v = self.s.v_max
        for code in ("Т1", "Т2"):
            dn = dn_for(self.g_net, v)
            if dn:
                out[code] = dn
        for cc in self.circ.values():
            if cc.dn_sec:
                for code in cc.c.pipes:
                    out[code] = cc.dn_sec
        g = self.m.gvs
        if g:
            for role, flow in (("hot", self.g_hot), ("cold", self.g_hot), ("circ", self.g_circ)):
                dn = dn_for(flow, v)
                if dn:
                    out[g.pipes[role]] = dn
        return out

    def module_dns(self, module: str) -> dict[str, int]:
        """DN трубопроводов внутри модуля: ответвления на теплообменник — по расходу контура."""
        out: dict[str, int] = {}
        for code in ("Т1", "Т2"):
            g, _, _ = self.flow(module, code)
            dn = dn_for(g, self.s.v_max)
            if dn:
                out[code] = dn
        return out


# ---------------------------------------------------------------------- параметры элемента
@dataclass
class Row:
    name: str
    value: str
    src: str = "in"
    formula: str = ""
    bad: bool = False

    def as_dict(self) -> dict:
        return {"name": self.name, "value": self.value, "src": self.src, "formula": self.formula, "bad": self.bad}


@dataclass
class ElementCalc:
    groups: list[tuple[str, list[Row]]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    fill: dict[str, str] = field(default_factory=dict)       # атрибуты, которые расчёт заполняет, если пусто
    spec_extra: str = ""                                      # техническая характеристика сверх атрибутов
    ask: list[str] = field(default_factory=list)              # что заполняет производитель (опросный лист)
    kind: str = "generic"                                     # шаблон опросного листа
    required: list[str] = field(default_factory=list)         # без этих строк позиция — «нет данных»
    always_ask: bool = False                                  # без подбора всегда нужен производитель
    status: str = "pre"
    summary: str = ""

    def rows(self) -> list[Row]:
        return [r for _, rs in self.groups for r in rs]

    def as_dict(self) -> dict:
        return {"groups": [{"name": n, "rows": [r.as_dict() for r in rs]} for n, rs in self.groups],
                "warnings": self.warnings, "status": self.status, "summary": self.summary, "kind": self.kind}


ASK = {
    "hx": ["Тип, марка теплообменника", "Площадь поверхности теплообмена F, м²", "Число пластин, компоновка (ходы)",
           "Потери давления фактические, греющая / нагреваемая сторона, кПа",
           "Материал пластин и уплотнений", "Условный проход патрубков DN", "Масса, кг", "Габариты, мм",
           "Срок поставки"],
    "pump": ["Тип, марка насоса", "Подача и напор в рабочей точке", "Мощность электродвигателя N, кВт",
             "Напряжение, число фаз", "Частотное регулирование (встроенное / внешнее)", "Условный проход патрубков DN",
             "Масса, кг", "Габариты (монтажная длина), мм"],
    "tank": ["Тип, марка бака", "Номинальный объём, л", "Давление предварительной настройки, МПа",
             "Максимальное рабочее давление, МПа", "Присоединение", "Масса, кг", "Габариты, мм"],
    "valve": ["Тип, марка клапана", "Kvs, м³/ч", "Условный проход DN", "Тип, марка электропривода",
              "Управляющий сигнал, напряжение питания", "Время полного хода, с", "Характеристика регулирования"],
    "rdd": ["Тип, марка регулятора", "Kvs, м³/ч", "Условный проход DN", "Диапазон настройки перепада, кПа",
            "Комплект импульсных трубок"],
    "safety": ["Тип, марка клапана", "Условный проход входа / выхода DN", "Давление настройки, МПа",
               "Пропускная способность, кг/ч"],
    "meter": ["Тип, марка тепловычислителя", "Расходомеры: тип, DN, диапазон расходов",
              "Термопреобразователи: тип, длина погружной части", "Преобразователи давления: тип, диапазон",
              "Архив, интерфейсы, передача данных", "Соответствие требованиям ТСО к узлу учёта"],
    "auto": ["Тип, марка контроллера", "Состав шкафа автоматики", "Входы / выходы", "Диспетчеризация (протокол)",
             "Степень защиты IP", "Габариты, мм"],
    "generic": ["Тип, марка", "Технические характеристики", "Масса, кг", "Габариты, мм"],
}


def _pipe_of(ins) -> str | None:
    return ins.meta.get("pipe") or ins.meta.get("tap_on")


def element_calc(ins, h: Hydro, title: str) -> ElementCalc:
    """Параметры элемента по его месту в схеме (модуль, роль, трубопровод)."""
    s = h.s
    key = ins.meta.get("key") or ""
    module = key.split(".")[0] if key else ins.meta.get("module", "")
    role = key.split(".", 1)[1] if "." in key else ""
    eq = {**h.m.equipment_defaults.get(ins.block, {}), **h.m.equipment.get(key, {})}
    code = _pipe_of(ins)
    e = ElementCalc()
    blk = ins.block
    marka = eq.get("MARKA") or ins.attrs.get("MARKA", "")

    def attr(k: str) -> str:
        return ins.attrs.get(k, "") or eq.get(k, "")

    def pipe_rows(g_label: str = "Расход") -> list[Row]:
        rows: list[Row] = []
        if not code:
            return rows
        g, t, why = h.flow(module, code)
        rows.append(Row("Трубопровод", code))
        if g:
            rows.append(Row(g_label, f"{f(g, 2)} т/ч", "calc", why))
        if t is not None:
            rows.append(Row("Температура среды", f"{f(t, 0)} °C", "calc", why))
        return rows

    def dn_row(dn_calc: int | None, why: str) -> Row:
        if eq.get("DN"):
            return Row("Условный проход DN", eq["DN"], "pick")
        if dn_calc:
            e.fill["DN"] = str(dn_calc)
            return Row("Условный проход DN", str(dn_calc), "pre", why)
        return Row("Условный проход DN", "—", "none")

    def pick_rows() -> list[Row]:
        return [Row("Тип, марка", marka, "pick") if marka else Row("Тип, марка", "—", "none")]

    if blk == "ITP_TO_PLAST":
        e.kind, e.always_ask = "hx", True
        hx = h.circ[module].hx if module in h.circ else h.gvs_hx.get(role) or h.gvs_hx.get("hx")
        if hx:
            fm = hx.formulas
            e.groups.append((f"Режим: {hx.regime}", [
                Row("Назначение", hx.title),
                Row("Тепловая мощность аппарата", f"{f(hx.q, 1)} кВт",
                    "calc" if hx.q != hx.q_total or fm.get("q1") or "ступень" in hx.title else "in",
                    f"нагрузка {f(hx.q_total, 1)} кВт, {hx.count} шт." if hx.count > 1 else fm.get("q1", "")),
                Row("Греющая вода, вход / выход", f"{f(hx.tg1, 0)} / {f(hx.tg2, 0)} °C", "calc",
                    "τ1 — по графику ТСО; " + (fm.get("tau2") or fm.get("tg2", ""))),
                Row("Нагреваемая вода, вход / выход", f"{f(hx.th1, 0)} / {f(hx.th2, 0)} °C",
                    "calc" if "ступень" in hx.title else "in", fm.get("t_mid", "")),
                Row("Расход греющей воды", f"{f(hx.g_heat, 2)} т/ч", "calc", fm.get("g_heat", "")),
                Row("Расход нагреваемой воды", f"{f(hx.g_cold, 2)} т/ч", "calc", fm.get("g_cold", "")),
            ]))
            e.groups.append(("Гидравлика", [
                Row("Допустимые потери давления по сторонам", f"{f(s.dp_hx_kpa, 0)} кПа", "cfg"),
                Row("Потери давления фактические", "—", "none"),
                Row("DN патрубков, греющая / нагреваемая",
                    f"{dn_for(hx.g_heat, s.v_max) or '—'} / {dn_for(hx.g_cold, s.v_max) or '—'}", "pre",
                    f"по скорости воды ≤ {f(s.v_max)} м/с"),
            ]))
            f_pick = eq.get("F") or ins.attrs.get("F")
            e.groups.append(("Подбор", [
                Row("Средний температурный напор Δtср", f"{f(hx.lmtd, 1)} °C", "calc", fm.get("lmtd", "")),
                Row("Площадь F (оценка)", f"{f(hx.f_est, 1)} м²", "pre",
                    fm.get("f", "") + f"; k = {f(s.hx_k, 0)} Вт/(м²·К) — допущение"),
                Row("Запас поверхности", f"{f(s.hx_reserve_pct, 0)} %", "cfg"),
                Row("Площадь F принятая", f_pick, "pick") if f_pick else Row("Площадь F принятая", "—", "none"),
                Row("Число пластин, ходы", "—", "none"),
                *pick_rows(),
            ]))
            e.fill["Q"] = f(hx.q, 0)
            e.spec_extra = (f"греющая вода {f(hx.tg1, 0)}→{f(hx.tg2, 0)} °C, "
                            f"нагреваемая {f(hx.th1, 0)}→{f(hx.th2, 0)} °C")
            e.summary = (f"Q {f(hx.q, 0)} кВт · греющая {f(hx.tg1, 0)}→{f(hx.tg2, 0)} °C, {f(hx.g_heat, 2)} т/ч · "
                         f"нагреваемая {f(hx.th1, 0)}→{f(hx.th2, 0)} °C, {f(hx.g_cold, 2)} т/ч · F≈{f(hx.f_est, 1)} м²")
        e.ask = ASK["hx"]
    elif blk == "ITP_NASOS":
        e.kind = "pump"
        rows: list[Row] = []
        g = head = None
        if module in h.circ and role == "pump":
            cc = h.circ[module]
            g, head = cc.g_sec, cc.head
            rows.append(Row("Подача G", f"{f(g, 2)} м³/ч", "calc", cc.hx.formulas["g_cold"]))
            if head is not None:
                rows.append(Row("Напор H", f"{f(head, 1)} м", "pre",
                                f"H = (Δpсист {f(cc.c.dp_system_kpa, 0)} + ΔpТО {f(s.dp_hx_kpa, 0)} + ΔpИТП "
                                f"{f(s.dp_itp_kpa, 0)}) кПа / 9,81 · {f(1 + s.pump_margin_pct / 100, 2)}"))
            else:
                rows.append(Row("Напор H", "—", "none", "нет сопротивления системы"))
            rows.append(Row("Резервирование", cc.c.pump_redundancy.replace("1+1", "1 раб. + 1 рез.")))
        elif module == "GVS":
            g = h.g_circ
            rows.append(Row("Подача G", f"{f(g, 2)} м³/ч", "calc", "G = 3,6·Qц / (c·10 °C)") if g
                        else Row("Подача G", "—", "none", "нет теплопотерь циркуляции"))
            rows.append(Row("Напор H", "—", "none", "по гидравлике циркуляции (раздел ВК)"))
        elif module == "MU":
            head = h.h_makeup
            if h.g_makeup:
                rows.append(Row("Подпитка нормативная", f"{f(h.g_makeup, 3)} м³/ч", "calc",
                                "0,75 % объёма систем в час (СП 124.13330)"))
            rows.append(Row("Подача G", "—", "none", "по времени заполнения систем; задаёт проектировщик"))
            rows.append(Row("Напор H", f"{f(head, 1)} м", "pre", "H = отметка верхней точки + 5 м − P2 сети")
                        if head else Row("Напор H", "—", "none"))
        e.groups.append(("Режим", rows))
        n_pick = eq.get("N") or ins.attrs.get("N")
        e.groups.append(("Подбор", [*pick_rows(), Row("Мощность N", f"{n_pick} кВт", "pick") if n_pick
                                    else Row("Мощность N", "—", "none")]))
        if g:
            e.fill["G"] = f(g, 1)
        g_pipe = h.flow(module, code)[0] if code else None
        if g or g_pipe:
            e.fill["DN"] = str(dn_for(g or g_pipe, s.v_max) or "")
        if head:
            e.fill["H"] = f(head, 0)
        e.required = ["Подача G", "Напор H"]
        e.summary = " · ".join(x for x in (g and f"G {f(g, 2)} м³/ч", head and f"H {f(head, 1)} м") if x)
        e.ask = ASK["pump"]
    elif blk in ("ITP_KLAPAN_REG_M", "ITP_KLAPAN_3H_M"):
        e.kind = "valve"
        vc = h.circ.get(module)
        if vc:
            g, kv, kvs, dpv, auth, kvs_src = vc.g_net, vc.kv, vc.kvs, vc.dp_valve, vc.auth, vc.kvs_src
        else:
            hx = h.gvs_hx.get("hx_stage2") or h.gvs_hx.get("hx")
            g = hx.g_heat if hx else 0.0
            kv, kvs_calc, _ = kvs_for_authority(g, s.dp_valve_kpa, s.dp_hx_kpa + s.dp_itp_kpa, s.auth_min)
            kvs_eq = num(eq.get("KVS"))
            kvs, kvs_src = (kvs_eq, "pick") if kvs_eq else (kvs_calc, "calc")
            dpv = 100 * (g / kvs) ** 2 if kvs else 0.0
            auth = dpv / (dpv + s.dp_hx_kpa + s.dp_itp_kpa)
        bad = auth < s.auth_min
        e.groups.append(("Режим", [
            Row("Расход греющей воды", f"{f(g, 2)} т/ч", "calc", "расход через теплообменник"),
            Row("Потери на клапане, не менее", f"{f(s.dp_valve_kpa, 0)} кПа", "cfg")]))
        e.groups.append(("Подбор", [
            Row("Kv предельный", f"{f(kv, 2)} м³/ч", "calc",
                f"Kv = G / √(Δp/100), Δp — не меньше {f(s.dp_valve_kpa, 0)} кПа и обеспечивает a ≥ "
                f"{f(s.auth_min, 2)}"),
            Row("Kvs принятый", f(kvs, 1), kvs_src, "ближайший меньший из ряда Kvs" if kvs_src == "calc" else ""),
            Row("Потери при принятом Kvs", f"{f(dpv, 1)} кПа", "calc",
                f"Δp = 100·(G/Kvs)² = 100·({f(g, 2)}/{f(kvs, 1)})²"),
            Row("Авторитет a", f(auth, 2), "calc",
                f"a = Δpкл / (Δpкл + ΔpТО + ΔpИТП) = {f(dpv, 1)} / ({f(dpv, 1)} + {f(s.dp_hx_kpa, 0)} + "
                f"{f(s.dp_itp_kpa, 0)})", bad),
            dn_row(dn_for_kvs(kvs), "типичный DN для принятого Kvs"),
            *pick_rows()]))
        if bad:
            e.warnings.append(f"Авторитет клапана {f(auth, 2)} меньше {f(s.auth_min, 2)}: примите меньший Kvs "
                              "или увеличьте потери на клапане в настройках расчёта.")
        e.fill["KVS"] = f(kvs, 1)
        e.summary = f"G {f(g, 2)} т/ч · Kvs {f(kvs, 1)} · a {f(auth, 2)}"
        e.ask = ASK["valve"]
    elif blk == "ITP_RDD":
        e.kind = "rdd"
        g = h.g_net
        dpv_max = max([cc.dp_valve for cc in h.circ.values()] + [s.dp_valve_kpa])
        setp = round_up(dpv_max + s.dp_hx_kpa + s.dp_itp_kpa, 5)
        rows = [Row("Расход", f"{f(g, 2)} т/ч", "calc", "сумма расходов греющей воды контуров и ГВС")]
        kvs = None
        if h.p1 is not None and h.p2 is not None:
            avail = (h.p1 - h.p2) * 1000
            rows.append(Row("Располагаемый напор на вводе", f"{f(avail, 0)} кПа", "tu", "P1 − P2 по ТУ"))
            drop = avail - setp
            rows.append(Row("Уставка перепада", f"{f(setp, 0)} кПа", "pre",
                            f"наибольшие потери на регулирующем клапане {f(dpv_max, 0)} + ΔpТО {f(s.dp_hx_kpa, 0)} + "
                            f"ΔpИТП {f(s.dp_itp_kpa, 0)} кПа, округлено до 5"))
            if drop > 0:
                kv = g / math.sqrt(drop / 100)
                kvs = num(eq.get("KVS")) or kvs_pick(kv)
                rows.append(Row("Потери на регуляторе", f"{f(drop, 0)} кПа", "calc", "располагаемый − уставка"))
                rows.append(Row("Kvs", f(kvs, 1), "pick" if eq.get("KVS") else "calc",
                                f"Kv = G/√(Δp/100) = {f(kv, 2)} → ближайший больший"))
            else:
                rows.append(Row("Потери на регуляторе", f"{f(drop, 0)} кПа", "calc", "располагаемый − уставка", True))
                e.warnings.append("Располагаемого напора на вводе не хватает на уставку регулятора.")
            e.fill["DP_SET"] = f"{f(setp, 0)} кПа"
        else:
            rows.append(Row("Располагаемый напор", "—", "none", "нет P1, P2 в ТУ"))
        e.groups.append(("Режим", rows))
        e.groups.append(("Подбор", [dn_row(dn_for_kvs(kvs) if kvs else None, "типичный DN для Kvs"), *pick_rows()]))
        if kvs:
            e.fill["KVS"] = f(kvs, 1)
        e.required = ["Kvs"]
        e.summary = f"G {f(g, 2)} т/ч · уставка {f(setp, 0)} кПа" + (f" · Kvs {f(kvs, 1)}" if kvs else "")
        e.ask = ASK["rdd"]
    elif blk == "ITP_BAK_RASSH":
        e.kind = "tank"
        tc = h.circ.get(module)
        rows = []
        if tc:
            rows += [Row("Объём системы", f"{f(tc.v_l, 0)} л", "in") if tc.v_l else Row("Объём системы", "—", "none"),
                     Row("Начальное давление", f"{f(tc.p_static, 2)} МПа", "pre",
                         f"(отметка {f(tc.c.h_top_m)} м + 5 м) · 0,00981") if tc.p_static is not None
                     else Row("Начальное давление", "—", "none"),
                     Row("Максимальное давление", f"{f(tc.pset - 0.05, 2)} МПа", "pre", "Pнастр клапана − 0,05")
                     if tc.pset else Row("Максимальное давление", "—", "none")]
            if tc.tank_v:
                v = next((t for t in TANK_SERIES if t >= tc.tank_v), TANK_SERIES[-1])
                rows.append(Row("Объём бака требуемый", f"{f(tc.tank_v, 0)} л", "calc",
                                f"V = Vсист·e / (1 − (Pнач + 0,1)/(Pмакс + 0,1)), e = "
                                f"{f(interp(EXPANSION, tc.c.t_supply), 4)} при {f(tc.c.t_supply, 0)} °C"))
                rows.append(Row("Объём бака по ряду", f"{v} л", "pre", "ближайший больший типоразмер"))
                e.fill["V"] = str(v)
            else:
                rows.append(Row("Объём бака", "—", "none", "нужны объём системы и отметка верхней точки"))
        e.groups.append(("Режим", rows))
        e.groups.append(("Подбор", pick_rows()))
        e.required = ["Объём бака по ряду"]
        e.summary = f"V {e.fill.get('V', '—')} л"
        e.ask = ASK["tank"]
    elif blk == "ITP_KLAPAN_PRED":
        e.kind = "safety"
        sc = h.circ.get(module)
        rows = pipe_rows()
        q = sc.c.q_kw if sc else (h.m.gvs.q_max_kw if h.m.gvs else None)
        if sc and sc.pset:
            src = "pick" if eq.get("PSET") else "pre"
            rows.append(Row("Давление настройки", f"{f(sc.pset, 2)} МПа", src,
                            "" if src == "pick" else "Pст + H + 0,05 МПа, округлено до 0,05"))
            e.fill["PSET"] = f"{f(sc.pset, 2)} МПа"
        elif eq.get("PSET"):
            rows.append(Row("Давление настройки", eq["PSET"], "pick"))
        else:
            rows.append(Row("Давление настройки", "—", "none", "по наибольшему давлению холодной воды и PN ТО"))
        dn = None
        if q:
            dn = 15 if q <= 100 else 20 if q <= 300 else 25 if q <= 800 else 32 if q <= 1500 else 40
        rows.append(dn_row(dn, f"оценка по тепловой мощности {f(q, 0)} кВт; уточнить по пропускной способности"))
        e.groups.append(("Режим", rows))
        e.groups.append(("Подбор", pick_rows()))
        e.required = ["Давление настройки"]
        e.summary = " · ".join(f"DN {r.value}" if r.name == "Условный проход DN" else f"Pнастр {r.value}"
                               for r in rows
                               if r.name in ("Давление настройки", "Условный проход DN") and r.value != "—")
        e.ask = ASK["safety"]
    elif blk == "ITP_MANOMETR" or (blk == "ITP_DATCHIK" and ins.attrs.get("TAG", "").startswith("P")):
        e.kind = "generic"
        p, src, why = h.pressure(module, code) if code else (None, "none", "")
        scale = range_max(attr("DIAP"))
        rows = [Row("Трубопровод", code or "—")]
        rows.append(Row("Рабочее давление", f"{f(p, 2)} МПа", src, why) if p is not None
                    else Row("Рабочее давление", "—", "none", why))
        if p is not None:
            need = next((sc for sc in SCALES_MPA if p <= sc * 2 / 3), SCALES_MPA[-1])
            if not scale:
                e.fill["DIAP"] = f"0–{f(need)} МПа"
                scale = need
            ok = p <= scale * 2 / 3
            rows.append(Row("Шкала", f"0–{f(scale)} МПа", "pick" if attr("DIAP") else "pre"))
            rows.append(Row("Рабочее не более 2/3 шкалы", "да" if ok else "нет", "calc",
                            f"{f(p, 2)} ≤ {f(scale * 2 / 3, 2)} МПа", not ok))
            if not ok:
                e.warnings.append(f"Рабочее давление {f(p, 2)} МПа больше 2/3 шкалы: возьмите шкалу 0–{f(need)} МПа.")
        e.groups.append(("Режим", rows))
        e.groups.append(("Подбор", pick_rows()))
        e.summary = rows[1].value
        if blk == "ITP_DATCHIK":
            e.fill.pop("DIAP", None)
            rows[:] = [r for r in rows if r.name not in ("Шкала", "Рабочее не более 2/3 шкалы")]
            e.warnings.clear()
    elif blk in ("ITP_TERMOMETR", "ITP_DATCHIK"):
        e.kind = "generic"
        rows = [Row("Трубопровод", code or "—")]
        if code:
            g, t, why = h.flow(module, code)
            rows.append(Row("Температура среды", f"{f(t, 0)} °C", "calc", why) if t is not None
                        else Row("Температура среды", "—", "none"))
            scale = range_max(attr("DIAP"))
            if t is not None and scale and blk == "ITP_TERMOMETR":
                ok = t <= scale * 0.9
                rows.append(Row("Шкала с запасом", "да" if ok else "нет", "calc", f"{f(t, 0)} ≤ 0,9·{f(scale, 0)}",
                                not ok))
        elif ins.attrs.get("NAIM"):
            rows.append(Row("Назначение", ins.attrs["NAIM"]))
        e.groups.append(("Режим", rows))
        e.groups.append(("Подбор", pick_rows()))
        e.summary = rows[1].value if len(rows) > 1 else ""
    elif blk == "ITP_TEPLOVYCH":
        e.kind, e.always_ask = "meter", True
        tau1, tau2 = h.net_design()
        e.groups.append(("Режим", [
            Row("Расход теплоносителя наибольший", f"{f(h.g_net, 2)} т/ч", "calc", "сумма расходов греющей воды"),
            Row("Температуры", f"{f(tau1, 0)} / {f(tau2, 0)} °C", "tu"),
            Row("Давления P1 / P2", f"{f(h.p1, 2)} / {f(h.p2, 2)} МПа" if h.p1 is not None else "—",
                "tu" if h.p1 is not None else "none"),
            Row("DN расходомеров", str(dn_for(h.g_net, 2.0) or "—"), "pre",
                "по скорости ≤ 2 м/с; уточнить по динамическому диапазону")]))
        e.groups.append(("Подбор", pick_rows()))
        e.summary = f"G до {f(h.g_net, 2)} т/ч"
        e.ask = ASK["meter"]
    elif blk == "ITP_KONTROLLER":
        e.kind, e.always_ask = "auto", True
        n_reg = len(h.circ) + (1 if h.m.gvs else 0)
        e.groups.append(("Состав", [Row("Контуров регулирования", str(n_reg), "calc", "контуры + ГВС"),
                                    Row("Насосных групп", str(n_reg + 1), "calc",
                                        "контуры, циркуляция ГВС, подпитка")]))
        e.groups.append(("Подбор", pick_rows()))
        e.summary = f"{n_reg} контуров регулирования"
        e.ask = ASK["auto"]
    else:
        rows = pipe_rows()
        if code:
            g, _, _ = h.flow(module, code)
            if blk == "ITP_SPUSKNIK":
                pipe_dn = dn_for(g, s.v_max)
                rows.append(dn_row(next((d for lim, d in DRAIN_DN if (pipe_dn or 0) <= lim), 100) if pipe_dn else None,
                                   f"по DN трубопровода {pipe_dn} (оценка)"))
            else:
                v_dn = 2.0 if blk in ("ITP_RASHODOMER", "ITP_VODOSCHETCHIK") else s.v_max
                dn = dn_for(g, v_dn)
                rows.append(dn_row(dn, f"по скорости воды ≤ {f(v_dn)} м/с"
                                   + ("; уточнить по диапазону расходов прибора" if v_dn != s.v_max else "")))
                dn_used: float | None = num(eq.get("DN")) or dn
                if g and dn_used:
                    vel = velocity(g, dn_used)
                    rows.append(Row("Скорость", f"{f(vel, 2)} м/с", "calc", "v = G / (ρ·π·DN²/4)", vel > 3))
        elif "DN" in ins.attrs:
            rows.append(dn_row(None, ""))
        if "PN" in ins.attrs:
            pn = attr("PN")
            rows.append(Row("PN", pn, "pick" if pn else "none"))
        e.groups.append(("Режим", rows))
        e.groups.append(("Подбор", pick_rows()))
        e.summary = " · ".join(f"DN {r.value}" if r.name == "Условный проход DN" else r.value
                               for r in rows if r.name in ("Условный проход DN", "Расход") and r.value != "—") or title
        e.required = ["Условный проход DN"] if "DN" in ins.attrs else []
        e.ask = ASK["generic"]
    # статус
    if marka:
        e.status = "ok"
    elif e.always_ask or any(r.src == "none" for r in e.rows() if r.name in e.required):
        e.status = "none"
    else:
        e.status = "pre"
    return e
