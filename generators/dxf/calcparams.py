"""Предварительный расчёт ИТП и расчётные параметры каждого элемента схемы.

Это не расчётное ядро (ТЗ 5): формулы упрощённые. Назначение — чтобы у каждого элемента схемы были
параметры с источником и формулой, спецификация была заполнена, а то, что может дать только
производитель, попало в опросные листы. Результаты расчётного ядра (model.results) и подобранное
оборудование (model.equipment) важнее всего, что считается здесь.

Режимы: Р1 — расчётная температура наружного воздуха (τ1 по графику ТСО со срезкой), Р2 — точка
излома графика. Отопление считается в обоих режимах, теплообменник — по худшему; ГВС — в точке излома,
летом и при Р1, площадь — по худшему из трёх.

Источник каждой строки параметров:
    in    — исходные данные (ввод), tu — технические условия, cfg — настройка расчёта,
    calc  — расчёт по исходным данным, pre — предварительная оценка (уточняется),
    pick  — подобранное оборудование, none — нет данных (опросный лист производителю).
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from .model import Circuit, GvsZone, ProjectModel

CP = 4.19                       # кДж/(кг·К)
K_FLOW = 3.6 / CP               # т/ч на 1 кВт при Δt = 1 К
G_ACC = 9.81
MPA_PER_M = 0.00981             # 1 м вод. ст.
T_IN = 20.0                     # расчётная температура внутреннего воздуха, °C
DN_SERIES = (15, 20, 25, 32, 40, 50, 65, 80, 100, 125, 150, 200, 250, 300, 350, 400)   # ГОСТ 28338
# внутренний диаметр стальных труб, мм: до DN 40 — ГОСТ 3262 (обыкновенные), далее — ГОСТ 10704
PIPE_ID = {15: 15.7, 20: 21.2, 25: 27.1, 32: 35.9, 40: 41.0, 50: 50.0, 65: 69.0, 80: 82.0, 100: 100.0,
           125: 125.0, 150: 150.0, 200: 207.0, 250: 259.0, 300: 309.0, 350: 359.0, 400: 408.0}
KVS_SERIES = (0.4, 0.63, 1.0, 1.6, 2.5, 4.0, 6.3, 10.0, 16.0, 25.0, 40.0, 63.0, 100.0, 160.0, 250.0)
KVS_DN = ((4.0, 15), (6.3, 20), (10.0, 25), (16.0, 32), (25.0, 40), (40.0, 50), (63.0, 65), (100.0, 80),
          (160.0, 100), (250.0, 125))          # типичный ряд двухходовых клапанов: наибольший Kvs при DN
TANK_SERIES = (8, 12, 18, 24, 35, 50, 80, 100, 140, 200, 250, 300, 400, 500, 600, 800, 1000, 1500, 2000, 3000)
SCALES_MPA = (0.25, 0.4, 0.6, 1.0, 1.6, 2.5, 4.0)     # верхние пределы манометров, ГОСТ 2405
SCALES_C = (60, 100, 120, 160)                        # шкалы термометров, °C
# относительное расширение воды при нагреве от 10 °C (по плотности воды)
EXPANSION = ((10, 0.0), (40, 0.0076), (50, 0.0118), (60, 0.0168), (70, 0.0224), (80, 0.0287), (90, 0.0356),
             (95, 0.0393), (100, 0.0432), (110, 0.0512))
MAKEUP_SHARE = 0.0075           # подпитка закрытой системы, доля объёма в час (СП 124.13330, п. 6.16)
DRAIN_DN = ((65, 25), (125, 40), (150, 50), (250, 80), (400, 100))   # спускник по DN трубы (оценка)
DT_CIRC = 10.0                  # остывание воды в циркуляционном кольце ГВС, °C (СП 30.13330)
MIX_MARGIN = 1.1                # запас подачи насоса смешения на перемычке: 1,1·Gдо·u (СП 510.1325800, п. 8.3.4)
MIX_HEAD = 3.0                  # запас напора насоса смешения к потерям системы, м (там же: 2–3 м)
HX_RESERVE = 20.0               # запас поверхности нагрева, % (СП 510.1325800, п. 8.2.4)
HX_DP_MAX = 30.0                # сопротивление теплообменника по каждой стороне, кПа (п. 8.2.8)
TOP_HEAD = 10.0                 # избыточный напор подпитки в верхней точке системы, м (п. 6.8)
UPD_TANK = 1.3                  # запас бака установки поддержания давления к объёму расширения (каталог АДЛ)
UPD_BAND = 0.02                 # с какой точностью установка держит давление, МПа (там же)
GVS_ONE_HX = 2000.0             # один теплообменник ГВС в ступени — до 2 МВт (п. 8.2.7)
STAGE1_OUT = 15.0               # греющая вода после I ступени ГВС — не ниже, °C (прил. Д, п. Д.6)
PSV_TABLE_MAX = 1500.0          # выше — предохранительный клапан по ГОСТ 12.2.085 (табл. 8.3)
P_ALLOW_RADIATOR = 0.6          # допустимое давление чугунных радиаторов, МПа — если в проекте не задано
SAFETY_DN = ((100, 15), (400, 20), (800, 25), (math.inf, 32))      # СП 510.1325800.2022, табл. 8.3: кВт → DN
B1_STEAM = 0.51                 # ГОСТ 24570-81, табл. 1 — насыщенный пар при 1 МПа; при меньшем давлении не ниже
EVAPORATION = ((0.1, 2258.0), (0.2, 2202.0), (0.3, 2164.0), (0.4, 2134.0), (0.5, 2109.0), (0.6, 2086.0), (0.8, 2048.0),
               (1.0, 2015.0), (1.2, 1986.0), (1.6, 1935.0))        # теплота парообразования, кДж/кг, по абс. МПа
SRC_NAMES = {"in": "ввод", "tu": "ТУ", "cfg": "настройка", "calc": "расчёт", "pre": "предв.",
             "pick": "подбор", "none": "нет данных", "ref": "справочник"}


class CalcError(ValueError):
    """Исходные данные, при которых расчёт невозможен. Сообщение — для инженера, как есть."""


# ---------------------------------------------------------------------- форматирование и вода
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


def rho(t: float) -> float:
    """Плотность воды, кг/м³ (аппроксимация, 0…150 °C, погрешность до 0,2 %)."""
    return 1000.0 - 0.0178 * abs(t - 4.0) ** 1.7


def m3h(g_t_h: float, t: float) -> float:
    """Массовый расход, т/ч → объёмный, м³/ч при температуре t."""
    return g_t_h * 1000.0 / rho(t)


def dn_for(g_t_h: float | None, v_max: float, t: float = 60.0) -> int | None:
    """Наименьший DN, при котором скорость не больше v_max (по внутреннему диаметру стальной трубы)."""
    if not g_t_h or g_t_h <= 0:
        return None
    d_mm = math.sqrt(4 * m3h(g_t_h, t) / 3600 / (math.pi * v_max)) * 1000
    return next((dn for dn in DN_SERIES if PIPE_ID[dn] >= d_mm), DN_SERIES[-1])


def velocity(g_t_h: float, dn: float, t: float = 60.0) -> float:
    d = PIPE_ID.get(int(dn), float(dn)) / 1000
    return m3h(g_t_h, t) / 3600 / (math.pi * d ** 2 / 4)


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
            return y0 if x1 == x0 else y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return pts[-1][1]


def kvs_pick(kv: float) -> float:
    return next((k for k in KVS_SERIES if k >= kv), KVS_SERIES[-1])


def kvs_for_authority(q_m3h: float, dp_min: float, dp_rest: float, auth_min: float) -> tuple[float, float, float]:
    """Kvs регулирующего клапана: наибольший из ряда, при котором потери на клапане не меньше
    заданных и авторитет не ниже минимального. Возвращает (Kv предельный, Kvs, Δp требуемое)."""
    dp_req = max(dp_min, auth_min / (1 - auth_min) * dp_rest)
    if dp_req <= 0:
        raise CalcError("Потери на регулирующем клапане должны быть больше нуля (настройки расчёта).")
    kv_max = q_m3h / math.sqrt(dp_req / 100) if q_m3h > 0 else 0.0
    below = [k for k in KVS_SERIES if k <= kv_max + 1e-9]
    return kv_max, (below[-1] if below else KVS_SERIES[0]), dp_req


def dn_for_kvs(kvs: float) -> int:
    return next((dn for k, dn in KVS_DN if kvs <= k), KVS_DN[-1][1])


def steam_relief(q_kw: float, pset: float | None) -> tuple[float, float, float] | None:
    """Предохранительный клапан водоподогревателя (ГОСТ 24570-81, разд. 5): расход G = Q/γ, кг/ч; требуемое
    произведение паспортного α на площадь седла, мм²; давление полного открытия, МПа."""
    if not pset:
        return None
    p1 = 1.1 * pset
    r = interp(EVAPORATION, p1 + 0.1)
    g = 3600 * q_kw / r
    return g, g / (10 * B1_STEAM * 0.9 * (p1 + 0.1)), p1


def round_up(x: float, step: float) -> float:
    return math.ceil(x / step - 1e-9) * step


def scale_for(p_max: float) -> float:
    """Наименьшая шкала манометра, при которой наибольшее давление не выше 2/3 шкалы."""
    return next((sc for sc in SCALES_MPA if p_max <= sc * 2 / 3 + 1e-9), SCALES_MPA[-1])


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
    lmtd: float | None = None
    f_est: float | None = None
    g_heat_max: float | None = None   # наибольший по режимам расход греющей через аппарат, т/ч (патрубки)
    f_note: str = ""           # по какому режиму площадь
    formulas: dict = field(default_factory=dict)


@dataclass
class Regime:
    """Контур отопления в режиме: нагрузка, температуры, расходы, площадь ТО."""
    name: str
    tn: float
    tau1: float
    tau2_sched: float | None   # τ2 по графику ТСО
    q: float
    t1: float
    t2: float
    tau2: float                # τ2 после ТО = t2 + δmin
    g_net: float
    g_sec: float
    lmtd: float | None
    f_est: float | None


@dataclass
class Valve:
    g: float                   # т/ч
    t: float                   # температура среды, °C
    q: float                   # м³/ч
    kv: float                  # Kv предельный
    kvs: float
    src: str                   # calc | pick
    dp: float                  # потери при принятом Kvs, кПа
    auth: float
    rest: float = 0.0          # потери остального регулируемого участка, кПа
    rest_note: str = ""


@dataclass
class CircCalc:
    c: Circuit
    hx: HxCalc | None          # None — зависимое присоединение
    regimes: dict[str, Regime]
    g_net: float               # наибольший расход греющей на контур, т/ч
    g_sec: float               # расход в контуре, т/ч
    valve: Valve
    head: float | None         # напор насоса, м
    p_static: float | None     # МПа
    p_work: float | None       # Pст + H, МПа
    pset: float | None
    pset_src: str
    pset_note: str
    tank_v: float | None
    tank_note: str
    warnings: list[str] = field(default_factory=list)
    u: float | None = None         # коэффициент смешения (зависимое присоединение с насосом)
    g_mix: float | None = None     # подача насоса смешения, т/ч
    g_exp: float | None = None     # расход расширения при нагреве на полной мощности, м³/ч (установка поддержания)
    p_ret: tuple[float, float] | None = None   # давление в обратном трубопроводе системы, МПа: мин., макс.


@dataclass
class GvsRegime:
    """Зона ГВС в режиме: площадь теплообменника (ступеней) и расход из сети."""
    id: str                    # break | summer | p1
    name: str
    tau1: float
    tc: float                  # холодная вода
    q: float                   # нагрузка зоны, кВт
    g_net: float               # из сети, т/ч
    tau2: float                # греющая на выходе
    f1: float | None           # I ступень (или весь аппарат), м²
    f2: float | None           # II ступень
    note: str = ""

    @property
    def f_sum(self) -> float:
        return (self.f1 or 0) + (self.f2 or 0)


@dataclass
class ZoneCalc:
    id: str                    # модуль на схеме: GVS, GVS2
    name: str
    pipes: dict[str, str]
    q_max: float
    q_hx: float                # нагрузка теплообменника(ов) зоны
    q_circ: float | None
    hx_redundancy: str
    circ_redundancy: str
    g_hot: float               # т/ч
    g_circ: float | None
    hx: dict[str, HxCalc] = field(default_factory=dict)
    valve: Valve | None = None
    g_net_break: float = 0.0   # из сети, точка излома
    g_net_p1: float = 0.0      # из сети, Р1
    tg2_net: float = 0.0       # греющая после ТО, берущего воду из сети
    h_required: float | None = None
    dp_circ: float | None = None   # потери циркуляции в системе, кПа (раздел ВК)
    circ_own: float | None = None  # то же внутри ИТП: Т4, теплообменник, Т3
    circ_h: float | None = None    # напор насоса циркуляции, м
    losses_m: float = 0.0      # потери по нагреваемой стороне ИТП, м
    booster: str = ""          # "" — без повысительных насосов (1-я зона), itp, external
    booster_redundancy: str = "1+1"
    bst_g: float | None = None     # подача повысительных насосов, м³/ч
    bst_h: float | None = None     # напор, м
    bst_note: str = ""
    p_cold: float | None = None    # напор холодной воды перед ТО зоны, м (рабочий)
    p_cold_max: float | None = None
    p_cold_note: str = ""
    ext_g: float | None = None
    pset: float | None = None
    pset_note: str = ""
    warnings: list[str] = field(default_factory=list)
    regimes: list[GvsRegime] = field(default_factory=list)


class Hydro:
    """Предварительный расчёт по модели: контуры, зоны ГВС, ввод. Всё в т/ч, °C, кПа, МПа, м."""

    def __init__(self, m: ProjectModel, losses: dict[str, dict[str, float]] | None = None):
        self.m = m
        self.s = m.calc
        self.losses = losses or {}       # модуль → потери обвязки, кПа: net — по сети, sec — в контуре (piping.py)
        tc = m.tech_conditions
        self.nc = tc.network_curve or {}
        self.p1, self.p2, self.pst = tc.p1, tc.p2, tc.pst
        self.p1_min = tc.p1_min if tc.p1_min is not None else tc.p1
        self.p1_max = tc.p1_max if tc.p1_max is not None else tc.p1
        self.p2_min = tc.p2_min if tc.p2_min is not None else tc.p2
        self.p2_max = tc.p2_max if tc.p2_max is not None else tc.p2
        self.t_design = float(self.nc.get("t_out_design", -30))
        self.tn_break = self._break_tn()
        self.warnings: list[str] = []
        self.agreed: list[str] = []    # отступления от графика, согласованные с ТСО
        self.circ: dict[str, CircCalc] = {c.id: self._circuit(c) for c in m.circuits}
        self.two_stage = m.scheme.template == "IND_GVS2M"
        self.zones: dict[str, ZoneCalc] = self._zones() if m.gvs else {}
        for z in self.zones.values():
            self._gvs_regimes(z)
        heat_p1 = sum(cc.regimes["P1"].g_net for cc in self.circ.values())
        heat_p2 = sum(cc.regimes["P2"].g_net for cc in self.circ.values() if "P2" in cc.regimes)
        gvs_p1 = sum(z.g_net_p1 for z in self.zones.values())
        gvs_br = sum(z.g_net_break for z in self.zones.values())
        self.g_net_p1, self.g_net_p2 = heat_p1 + gvs_p1, heat_p2 + gvs_br
        self.g_net = max(self.g_net_p1, self.g_net_p2)
        vols = [c.volume_l for c in m.circuits if c.volume_l and c.independent]
        self.v_total = sum(vols) if vols else None
        self.g_makeup = self.v_total / 1000 * MAKEUP_SHARE if self.v_total else None
        self.g_fill = self.v_total / 1000 / self.s.fill_h if self.v_total else None      # подпиточный насос, м³/ч
        heights = [c.h_top_m for c in m.circuits if c.h_top_m is not None and c.independent]
        self.h_makeup = None
        if heights and self.p2_min is not None:
            self.h_makeup = max(5.0, max(heights) + TOP_HEAD - self.p2_min / MPA_PER_M)
        self._final_valves()
        valves = [cc.valve for cc in self.circ.values()] + [z.valve for z in self.zones.values() if z.valve]
        self.dpv_max = max([v.dp for v in valves] + [self.s.dp_valve_kpa])
        itp = max([self.itp(k) for k in (*self.circ, *self.zones)] or [self.s.dp_itp_kpa])
        gvs = [self.zone_need(z, r) for z in self.zones.values() for r in ("P2", "S")]
        self.dp_need = max([*(v.dp + v.rest for v in valves), *gvs, self.s.dp_valve_kpa + self.s.dp_hx_kpa + itp])
        self.rdd_set = round_up(self.dp_need, 5)
        for cc in self.circ.values():
            if not cc.c.independent:
                self._dependent_pressures(cc)

    # --- потери теплообменников ГВС в режимах: допуск dp_hx_kpa — каждому аппарату при его наибольшем расходе
    def _net_flow(self, regime: str) -> float:
        """Вся сетевая вода, т/ч. У двухступенчатой схемы она вся проходит через I ступени."""
        gvs = sum(self.zone_flow(z, regime) for z in self.zones.values())
        return gvs + sum(cc.regimes[regime].g_net for cc in self.circ.values() if regime in cc.regimes)

    @staticmethod
    def zone_flow(z: ZoneCalc, regime: str) -> float:
        """Расход из сети на зону ГВС, т/ч: P1, P2 (излом), S (лето)."""
        if regime == "S":
            return next((r.g_net for r in z.regimes if r.id == "summer"), 0.0)
        return z.g_net_p1 if regime == "P1" else z.g_net_break

    def stage1_dp(self, regime: str) -> float:
        """Потери в I ступени ГВС, кПа: их преодолевает и обратная вода всех контуров отопления."""
        if not (self.two_stage and self.zones):
            return 0.0
        top = max(self._net_flow(r) for r in ("P1", "P2", "S"))
        return self.s.dp_hx_kpa * (self._net_flow(regime) / top) ** 2 if top else 0.0

    def zone_hx_dp(self, z: ZoneCalc, regime: str) -> float:
        """Потери в теплообменнике зоны (у двухступенчатой схемы — во II ступени), кПа."""
        top = max(self.zone_flow(z, r) for r in ("P1", "P2", "S"))
        return self.s.dp_hx_kpa * (self.zone_flow(z, regime) / top) ** 2 if top else 0.0

    def _final_valves(self) -> None:
        """Клапаны — когда известны все расходы: у контуров на пути воды стоит I ступень ГВС, у ГВС наибольший
        расход из сети часто летом, а не в изломе."""
        if self.two_stage and self.zones:
            dp = self.stage1_dp("P1")
            for k, cc in self.circ.items():
                v = cc.valve
                cc.valve = self._valve(f"{k}.reg_valve", v.g, v.t, v.rest + dp,
                                       f"{v.rest_note} + I ступень ГВС {f(dp, 0)}")
        for z in self.zones.values():
            self._circulation(z)
            if z.valve:
                r = self.valve_regime(z)
                summer = r == "S"
                t = self.summer()[0] if summer else self.net_break()[0]
                st1 = self.stage1_dp(r)
                note = (f"режим «{'лето' if summer else 'излом'}»: ТО {f(self.zone_hx_dp(z, r), 0)} + ИТП "
                        f"{f(self.zone_itp(z, r), 0)}" + (f" + I ступень ГВС {f(st1, 0)}" if st1 else ""))
                z.valve = self._valve(f"{z.id}.reg_valve", self.zone_flow(z, r), t, self._zone_rest(z, r), note)

    def valve_regime(self, z: ZoneCalc) -> str:
        """Режим, по которому подбирается клапан зоны ГВС: с наибольшим расходом."""
        return "S" if self.zone_flow(z, "S") > self.zone_flow(z, "P2") else "P2"

    def _circulation(self, z: ZoneCalc) -> None:
        """Насос циркуляции: потери в системе (от ВК) и внутри ИТП, с запасом."""
        if not z.g_circ or not z.g_hot:
            return
        z.circ_own = self.itp(z.id, "circ") + self.s.dp_hx_kpa * (z.g_circ / z.g_hot) ** 2
        if z.dp_circ is not None:
            z.circ_h = (z.dp_circ + z.circ_own) / G_ACC * (1 + self.s.pump_margin_pct / 100)

    def zone_itp(self, z: ZoneCalc, regime: str) -> float:
        return self.itp(z.id, regime)

    def _zone_rest(self, z: ZoneCalc, regime: str) -> float:
        return self.zone_hx_dp(z, regime) + self.stage1_dp(regime) + self.zone_itp(z, regime)

    def zone_need(self, z: ZoneCalc, regime: str) -> float:
        """Напор, нужный зоне ГВС в режиме при открытом клапане, кПа."""
        g = self.zone_flow(z, regime)
        if not z.valve or g <= 0:
            return 0.0
        t = {"P1": self.net_design, "P2": self.net_break, "S": self.summer}[regime]()[0]
        return 100 * (m3h(g, t) / z.valve.kvs) ** 2 + self._zone_rest(z, regime)

    def itp(self, module: str, side: str = "net") -> float:
        """Потери в трубопроводах и арматуре ИТП, кПа: по участкам, если длины известны, иначе из настроек.
        side: P1, P2, S — по сети в режиме, net — в расчётном, sec — после теплообменника, circ — циркуляция."""
        return self.losses.get(module, {}).get(side, self.s.dp_itp_kpa)

    def hx_of(self, key: str) -> HxCalc | None:
        """Теплообменник по ключу элемента схемы («C1.hx», «GVS.hx_stage2»)."""
        module, _, role = key.partition(".")
        if module in self.circ:
            return self.circ[module].hx
        zone = self.zones.get(module)
        return (zone.hx.get(role) or zone.hx.get("hx")) if zone else None

    # --- график сети
    def net_at(self, tn: float) -> tuple[float, float | None]:
        table = self.nc.get("table") or []
        if table:
            rows = sorted(table, key=lambda r: r[0])
            t1 = interp(tuple((r[0], r[1]) for r in rows), tn)
            t2 = interp(tuple((r[0], r[2]) for r in rows), tn)
            return t1, t2
        tau1, tau2 = float(self.nc.get("tau1") or 0), float(self.nc.get("tau2") or 0)
        k = (T_IN - tn) / (T_IN - self.t_design)          # линейный график без таблицы ТСО
        t1 = T_IN + (tau1 - T_IN) * k
        cut = self.nc.get("cutoff")
        return (min(t1, float(cut)) if cut else t1), (T_IN + (tau2 - T_IN) * k if tau2 else None)

    def net_design(self) -> tuple[float, float | None]:
        return self.net_at(self.t_design)

    def _break_tn(self) -> float:
        """Наружная температура точки излома: из ТУ или по таблице графика (где τ1 = τ1 излома)."""
        if self.nc.get("break_t_out") is not None:
            return float(self.nc["break_t_out"])
        brk = float(self.nc.get("break_point") or 70)
        table = sorted(self.nc.get("table") or [], key=lambda r: -r[0])       # от тёплого конца
        for (a, ta, _), (b, tb, _) in zip(table, table[1:], strict=False):
            if ta <= brk <= tb and tb != ta:
                return a + (b - a) * (brk - ta) / (tb - ta)
        if table:
            return float(table[0][0])
        tau1 = float(self.nc.get("tau1") or 0)
        return T_IN - (T_IN - self.t_design) * (brk - T_IN) / (tau1 - T_IN) if tau1 > T_IN else 8.0

    def net_break(self) -> tuple[float, float | None]:
        return float(self.nc.get("break_point") or self.net_at(self.tn_break)[0]), self.net_at(self.tn_break)[1]

    def rdd_drop(self, p1: float, p2: float) -> float:
        """Перепад на регуляторе, кПа, при давлениях на вводе p1, p2, МПа (0 — регулятора нет или мал напор)."""
        return max(0.0, (p1 - p2) * 1000 - self.rdd_set) if self.m.tech_conditions.rdd else 0.0

    # --- контур отопления/вентиляции
    def circuit_regime(self, c: Circuit, name: str, tn: float, tau1: float, tau2_sched: float | None) -> Regime:
        """Контур при температуре наружного воздуха tn и подаче сети tau1: нагрузка, температуры, расходы."""
        s = self.s
        qb = (T_IN - tn) / (T_IN - self.t_design)
        dtp, th = (c.t_supply + c.t_return) / 2 - T_IN, c.t_supply - c.t_return
        t1 = T_IN + dtp * qb ** 0.8 + 0.5 * th * qb            # график контура, формула Соколова (m = 0,25)
        t2 = T_IN + dtp * qb ** 0.8 - 0.5 * th * qb
        q = c.q_kw * qb
        tau2 = t2 + (s.dt_min if c.independent else 0)         # зависимая схема: в сеть уходит вода системы
        if c.connection == "direct":                         # вода сети идёт прямо в приборы
            g = K_FLOW * q / (t1 - t2)
            return Regime(name, tn, tau1, tau2_sched, q, t1, t2, tau2, g, g, None, None)
        if tau1 <= t1:
            raise CalcError(f"Контур {c.id} «{c.name}»: в режиме {name} τ1 = {f(tau1, 0)} °C не выше температуры "
                            f"подачи контура {f(t1, 0)} °C — нагрев невозможен. Проверьте график ТСО и график контура.")
        g_net = K_FLOW * q / (tau1 - tau2)
        g_sec = K_FLOW * q / (t1 - t2)
        if not c.independent:
            return Regime(name, tn, tau1, tau2_sched, q, t1, t2, tau2, g_net, g_sec, None, None)
        L = lmtd(tau1 - t1, tau2 - t2)
        qu = q / 2 if c.hx_redundancy == "2x50" else q
        f_est = qu * 1000 / (s.hx_k * L) * (1 + s.hx_reserve_pct / 100) if L else None
        return Regime(name, tn, tau1, tau2_sched, q, t1, t2, tau2, g_net, g_sec, L, f_est)

    def _circuit(self, c: Circuit) -> CircCalc:
        s = self.s
        warnings: list[str] = []
        p1 = self.circuit_regime(c, "Р1", self.t_design, *self.net_design())
        regimes = {"P1": p1}
        tb1, tb2 = self.net_break()
        if self.tn_break > self.t_design:
            try:
                regimes["P2"] = self.circuit_regime(c, "Р2", self.tn_break, tb1, tb2)
            except CalcError as exc:
                warnings.append(str(exc))
        for r in regimes.values():
            if r.tau2_sched is None or r.tau2 <= r.tau2_sched + 0.5:
                continue
            if c.return_max is not None and r.tau2 <= c.return_max + 0.05:
                self.agreed.append(f"Контур {c.id} «{c.name}», режим {r.name}: возврат в сеть {f(r.tau2, 1)} °C при "
                                   f"{f(r.tau2_sched, 1)} °C по графику, согласовано с ТСО до {f(c.return_max, 1)} °C"
                                   f"{f' ({c.return_doc})' if c.return_doc else ''}.")
            else:
                warnings.append(f"Контур {c.id} «{c.name}», возврат в сеть в режиме {r.name}: "
                                f"τ2 {'после ТО ' if c.independent else ''}{f(r.tau2, 1)} °C выше графика ТСО "
                                f"{f(r.tau2_sched, 1)} °C. Согласуйте с ТСО или снизьте температуру обратной "
                                f"воды контура ({'t2 + δmin' if c.independent else 't2'} ≤ τ2 графика).")
        if not c.independent:
            return self._dependent(c, regimes, warnings)
        decisive = max(regimes.values(), key=lambda r: r.f_est or 0)
        qu = c.hx_unit_q
        share = qu / c.q_kw
        hx = HxCalc(c.name, "зимний расчётный (Р1)", qu, c.q_kw, p1.tau1, p1.tau2, c.t_return, c.t_supply,
                    p1.g_net * share, p1.g_sec * share, c.hx_count, p1.lmtd, decisive.f_est)
        hx.g_heat_max = max(r.g_net for r in regimes.values()) * share
        hx.f_note = (f"по режиму {decisive.name}" + (f" (Р1 {f(p1.f_est, 1)}, Р2 {f(regimes['P2'].f_est, 1)} м²)"
                                                    if "P2" in regimes else ""))
        hx.formulas = {
            "g_heat": f"G = 3,6·Q / (c·(τ1 − τ2)) = 3,6·{f(qu)} / (4,19·({f(p1.tau1)} − {f(p1.tau2)}))",
            "g_cold": f"G = 3,6·Q / (c·(t1 − t2)) = 3,6·{f(qu)} / (4,19·({f(c.t_supply)} − {f(c.t_return)}))",
            "tau2": f"τ2 = t2 + δmin = {f(c.t_return)} + {f(s.dt_min)}; по графику ТСО {f(p1.tau2_sched, 1)} °C",
            "lmtd": f"Δtср = (Δtб − Δtм) / ln(Δtб/Δtм), Δtб = {f(p1.tau1 - c.t_supply)}, Δtм = {f(s.dt_min)}",
            "f": f"F = Q / (k·Δtср)·(1 + z), наибольшая по режимам: {hx.f_note}",
        }
        g_net = max(r.g_net for r in regimes.values())
        valve = self._valve(f"{c.id}.reg_valve", p1.g_net, p1.tau1, s.dp_hx_kpa + self.itp(c.id))
        head = None
        if c.dp_system_kpa is not None:
            head = (c.dp_system_kpa + s.dp_hx_kpa + self.itp(c.id, "sec")) / G_ACC * (1 + s.pump_margin_pct / 100)
        p_st = (c.h_top_m + 5) * MPA_PER_M if c.h_top_m is not None else None
        p_work = p_st + (head or 0) * MPA_PER_M if p_st is not None else None
        pset_eq = num(self.m.equipment.get(f"{c.id}.safety_valve", {}).get("PSET"))
        pset, pset_src, pset_note = None, "none", "нужны отметка верхней точки или допустимое давление системы"
        if pset_eq:
            pset, pset_src, pset_note = pset_eq, "pick", ""
        elif c.p_allow_mpa:
            # клапан стоит на обратном до насоса (СП 510, п. 8.6.7): после насоса давление выше на его напор
            pset = math.floor((c.p_allow_mpa - (head or 0) * MPA_PER_M) * 100 + 1e-6) / 100
            pset_src = "calc"
            pset_note = f"допустимое давление {f(c.p_allow_mpa, 2)} МПа − напор насоса {f(head, 1)} м"
        elif p_work is not None:
            pset, pset_src = round_up(p_work + 0.05, 0.05), "pre"
            pset_note = ("Pст + H + 0,05 МПа, округлено до 0,05 — задайте допустимое давление системы, "
                         "иначе окно давлений бака узкое и бак получается большим")
        if pset is not None and p_st is not None and pset < p_st + 0.05 - 1e-9:
            warnings.append(f"Давление настройки предохранительного клапана {f(pset, 2)} МПа меньше рабочего "
                            f"перед насосом {f(p_st, 2)} МПа + 0,05: клапан будет срабатывать.")
        tank, tank_note, g_exp = None, "", None
        if c.hold_unit:
            if c.volume_l:
                e = interp(EXPANSION, c.t_supply)
                tank = UPD_TANK * c.volume_l * e
                tank_note = (f"V = 1,3·Vсист·e = 1,3·{f(c.volume_l, 0)}·{f(e, 4)}; e — увеличение объёма воды от 10 до "
                             f"{f(c.t_supply, 0)} °C, 1,3 — запас по каталогу изготовителя")
            # прирост объёма при нагреве на полной мощности: Q/(c·ρ) умножить на расширение воды на градус
            g_exp = K_FLOW * c.q_kw * (interp(EXPANSION, c.t_supply) - interp(EXPANSION, c.t_supply - 10)) / 10
        elif c.volume_l and p_st is not None and pset:
            pe = pset - 0.05 if pset <= 0.5 else 0.9 * pset          # конечное давление бака (VDI 4708)
            e = interp(EXPANSION, c.t_supply)
            ve, vv = c.volume_l * e, max(0.005 * c.volume_l, 3.0)
            if pe > p_st:
                tank = (ve + vv) * (pe + 0.1) / (pe - p_st)
                tank_note = (f"V = (Ve + Vv)·(Pк + 0,1)/(Pк − Pнач); Ve = Vсист·e = {f(ve, 1)} л (e = {f(e, 4)} при "
                             f"{f(c.t_supply, 0)} °C), Vv = {f(vv, 1)} л, Pк = {f(pe, 2)}, Pнач = {f(p_st, 2)} МПа")
            else:
                warnings.append(f"Бак не подобрать: конечное давление {f(pe, 2)} МПа не выше начального "
                                f"{f(p_st, 2)} МПа — увеличьте допустимое давление системы.")
        return CircCalc(c, hx, regimes, g_net, p1.g_sec, valve, head, p_st, p_work, pset, pset_src, pset_note,
                        tank, tank_note, warnings, g_exp=g_exp)

    def _dependent(self, c: Circuit, regimes: dict[str, Regime], warnings: list[str]) -> CircCalc:
        """Зависимое присоединение: насос смешения на перемычке (dependent) или прямое (direct)."""
        p1 = regimes["P1"]
        g_net = max(r.g_net for r in regimes.values())
        if c.dp_system_kpa is None:
            warnings.append(f"Контур {c.id} «{c.name}»: нет сопротивления системы — для зависимого присоединения "
                            "без него не считаются авторитет клапана, уставка регулятора и давления.")
        rest = (c.dp_system_kpa or 0) + self.itp(c.id)
        valve = self._valve(f"{c.id}.reg_valve", p1.g_net, p1.tau1, rest,
                            f"система {f(c.dp_system_kpa, 0)} + ИТП {f(self.itp(c.id), 0)}")
        p_st = (c.h_top_m + 5) * MPA_PER_M if c.h_top_m is not None else None
        cc = CircCalc(c, None, regimes, g_net, p1.g_sec, valve, None, p_st, None, None, "none",
                      "система заполнена водой тепловой сети", None, "", warnings)
        if c.connection == "direct":
            if p1.tau1 > c.t_supply + 0.5:
                warnings.append(f"Контур {c.id} «{c.name}»: прямое присоединение невозможно — вода сети "
                                f"{f(p1.tau1, 0)} °C горячее допустимой для системы {f(c.t_supply, 0)} °C. "
                                "Нужен насос смешения или независимая схема.")
            elif p1.tau1 < c.t_supply - 0.5:
                warnings.append(f"Контур {c.id} «{c.name}»: вода сети {f(p1.tau1, 0)} °C холоднее расчётной подачи "
                                f"системы {f(c.t_supply, 0)} °C — система недогреет.")
            return cc
        cc.u = (p1.tau1 - p1.t1) / (p1.t1 - p1.t2)
        cc.g_mix = MIX_MARGIN * cc.u * p1.g_net
        if c.dp_system_kpa is not None:
            cc.head = c.dp_system_kpa / G_ACC + MIX_HEAD
        return cc

    def _dependent_pressures(self, cc: CircCalc) -> None:
        """Давления в системе, заполненной сетевой водой: обратная — выше статики системы (иначе верхние приборы
        опорожнятся), подающая — не выше допустимого для приборов."""
        c = cc.c
        if self.p2_min is None or self.p2_max is None or self.p1_min is None or self.p1_max is None:
            cc.warnings.append(f"Контур {c.id} «{c.name}»: нет давлений P1, P2 по ТУ — проверить зависимое "
                               "присоединение по давлению нельзя.")
            return
        on_ret = self.m.tech_conditions.rdd_place == "return"
        lo = self.p2_min + (self.rdd_drop(self.p1_min, self.p2_max) / 1000 if on_ret else 0)
        hi = self.p2_max + (self.rdd_drop(self.p1_max, self.p2_min) / 1000 if on_ret else 0)
        hi = min(hi, self.p1_max)
        cc.p_ret = (lo, hi)
        cc.p_work = hi + (c.dp_system_kpa or 0) / 1000
        allow, own = c.p_allow_mpa or P_ALLOW_RADIATOR, bool(c.p_allow_mpa)
        if cc.p_static is not None and self.p2_min < cc.p_static:
            cc.warnings.append(f"Контур {c.id} «{c.name}»: давление в обратном {f(self.p2_min, 2)} МПа ниже статики "
                               f"системы {f(cc.p_static, 2)} МПа (отметка {f(c.h_top_m)} м + 5 м) — верхние приборы "
                               "опорожнятся. Нужен регулятор подпора или независимая схема.")
        if cc.p_work > allow + 1e-9:
            tip = " Поставьте регулятор перепада на подающем трубопроводе или примите независимую схему." if on_ret \
                and self.m.tech_conditions.rdd else " Примите независимую схему."
            cc.warnings.append(f"Контур {c.id} «{c.name}»: давление в системе до {f(cc.p_work, 2)} МПа выше "
                               f"допустимого {f(allow, 2)} МПа"
                               + ("." if own else " (допущение для чугунных радиаторов; задайте своё).") + tip)

    def _valve(self, key: str, g: float, t: float, rest: float, note: str = "") -> Valve:
        s = self.s
        q = m3h(g, t)
        kv, kvs_calc, _ = kvs_for_authority(q, s.dp_valve_kpa, rest, s.auth_min)
        kvs_eq = num(self.m.equipment.get(key, {}).get("KVS"))
        kvs = kvs_eq or kvs_calc
        dp = 100 * (q / kvs) ** 2
        return Valve(g, t, q, kv, kvs, "pick" if kvs_eq else "calc", dp, dp / (dp + rest), rest,
                     note or f"ТО {f(s.dp_hx_kpa, 0)} + ИТП {f(self.itp(key.split('.')[0]), 0)}")

    # --- ГВС: одна или две зоны
    def _zone_inputs(self) -> list[tuple[str, str, float, float | None, float | None, dict, str, str, GvsZone | None]]:
        g = self.m.gvs
        assert g is not None
        two = g.zone2 is not None
        out: list[tuple[str, str, float, float | None, float | None, dict, str, str, GvsZone | None]] = [
            ("GVS", "ГВС, 1-я зона" if two else "ГВС", g.q_max_kw, g.q_circ_kw, g.h_required_m, g.pipes,
                g.hx_redundancy, g.circ_pump_redundancy, None)]
        if g.zone2:
            z = g.zone2
            out.append(("GVS2", z.name, z.q_max_kw, z.q_circ_kw, z.h_required_m, z.pipes, z.hx_redundancy,
                        z.circ_pump_redundancy, z))
        return out

    def _zones(self) -> dict[str, ZoneCalc]:
        g, s = self.m.gvs, self.s
        assert g is not None
        tc, th = g.t_cold_winter, g.t_hot
        zones: dict[str, ZoneCalc] = {}
        for zid, name, q_max, q_circ, h_req, pipes, hx_red, circ_red, z2 in self._zone_inputs():
            q_hx = q_max + ((q_circ or 0) if not g.q_includes_circ else 0)
            zones[zid] = ZoneCalc(zid, name, dict(pipes), q_max, q_hx, q_circ, hx_red, circ_red,
                                  K_FLOW * q_max / (th - tc), K_FLOW * q_circ / DT_CIRC if q_circ else None,
                                  h_required=h_req, dp_circ=(z2 or g).dp_circ_kpa, booster=z2.booster if z2 else "",
                                  booster_redundancy=z2.booster_redundancy if z2 else "1+1")
        tb1, tb2 = self.net_break()
        tau1_p1, _ = self.net_design()
        if self.two_stage:
            self._two_stage(zones, tb1, tb2, tau1_p1)
        else:
            for z in zones.values():
                tg2 = s.t_gvs_return
                if tb1 <= max(tg2, th):
                    raise CalcError(f"ГВС: τ1 в точке излома {f(tb1, 0)} °C не выше температуры горячей воды "
                                    f"{f(th, 0)} °C или греющей после ТО {f(tg2, 0)} °C — нагрев невозможен.")
                n = 2 if z.hx_redundancy.startswith("2") else 1
                qu = z.q_hx / 2 if z.hx_redundancy == "2x50" else z.q_hx
                hx = HxCalc(z.name, "точка излома графика", qu, z.q_hx, tb1, tg2, tc, th,
                            K_FLOW * qu / (tb1 - tg2), K_FLOW * qu / (th - tc), n)
                hx.formulas = {"tg2": f"τ2 после ТО ГВС — из настроек расчёта ({f(tg2)} °C)"}
                z.hx["hx"] = self._hx_area(hx)
                z.g_net_break = K_FLOW * z.q_hx / (tb1 - tg2)
                z.g_net_p1 = K_FLOW * z.q_hx / (tau1_p1 - tg2)
                z.tg2_net = tg2
                z.losses_m = (s.dp_hx_kpa + self.itp(z.id, "sec")) / G_ACC
        for z in zones.values():
            if z.g_net_break > 0:
                z.valve = self._valve(f"{z.id}.reg_valve", z.g_net_break, tb1, s.dp_hx_kpa + self.itp(z.id))
            self._zone_cold(z, g)
            for hx in z.hx.values():
                if hx.lmtd is None:
                    z.warnings.append(f"{hx.title}: температурный напор не положительный — теплообменник не "
                                      "обеспечит нагрев при принятых температурах.")
        return zones

    def _heating_break(self) -> tuple[float, float | None]:
        """Обратная вода отопления в точке излома: расход и температура смеси после ТО контуров."""
        regs = [cc.regimes["P2"] for cc in self.circ.values() if "P2" in cc.regimes]
        g = sum(r.g_net for r in regs)
        return g, (sum(r.g_net * r.tau2 for r in regs) / g if g else None)

    def _two_stage(self, zones: dict[str, ZoneCalc], tb1: float, tb2: float | None, tau1_p1: float) -> None:
        """Двухступенчатая смешанная схема (M21) в точке излома.

        I ступень греет смесь обратной воды отопления и воды после II ступени; расход и выход греющей —
        из теплового баланса. Нагрев в I ступени до t = τ2 отопления − δmin (СП 41-101-95)."""
        g, s = self.m.gvs, self.s
        assert g is not None
        tc, th = g.t_cold_winter, g.t_hot
        g_o, t_o = self._heating_break()
        t_ret = t_o if t_o is not None else (tb2 if tb2 is not None else 40.0)
        t_p = min(th - s.dt_min, t_ret - s.dt_min)
        res = self.m.results.get("GVS", {})
        q1s: dict[str, float] = {}
        for z in zones.values():
            if z.id == "GVS" and res.get("q_stage1_kw"):
                q1s[z.id] = float(res["q_stage1_kw"])
            else:
                q1s[z.id] = z.q_hx * (t_p - tc) / (th - tc) if t_p > tc else 0.0
        # после I ступени греющая — не ниже 15 °C (СП 510, прил. Д, п. Д.6): иначе часть нагрузки берёт II ступень
        cut = 1.0
        if not res.get("q_stage1_kw") and self._stage1_out(zones, q1s, 1.0, tb1, tb2) < STAGE1_OUT:
            lo, hi = 0.0, 1.0
            for _ in range(40):
                cut = (lo + hi) / 2
                lo, hi = (cut, hi) if self._stage1_out(zones, q1s, cut, tb1, tb2) > STAGE1_OUT else (lo, cut)
            q1s = {k: q * cut for k, q in q1s.items()}
        for z in zones.values():
            q1 = q1s[z.id]
            q2 = z.q_hx - q1
            t_mid = tc + (th - tc) * q1 / z.q_hx
            tg2_2 = max(tb2 if tb2 is not None else 0.0, t_mid + s.dt_min)
            if tb1 <= max(tg2_2, th):
                raise CalcError(f"ГВС: τ1 в точке излома {f(tb1, 0)} °C не выше температуры горячей воды "
                                f"{f(th, 0)} °C или греющей после II ступени {f(tg2_2, 0)} °C — нагрев невозможен.")
            g2 = K_FLOW * q2 / (tb1 - tg2_2)
            st2 = HxCalc(f"{z.name}, II ступень", "точка излома графика", q2, q2, tb1, tg2_2, t_mid, th, g2, z.g_hot)
            st2.formulas = {"tg2": f"τ2 II ступени = max(τ2 графика в изломе {f(tb2, 1)}; t после I ступени + δmin)",
                            "t_mid": f"t после I ступени = tх + (tг − tх)·Q1/Q = {f(t_mid, 1)} °C"}
            z.hx["hx_stage2"] = self._hx_area(st2)
            z.g_net_break, z.tg2_net = g2, tg2_2
            z.g_net_p1 = K_FLOW * q2 / (tau1_p1 - tg2_2)
            z.losses_m = (2 * s.dp_hx_kpa + self.itp(z.id, "sec")) / G_ACC
        # I ступени всех зон: общий поток обратной воды делится пропорционально нагрузкам
        g2_sum = sum(z.g_net_break for z in zones.values())
        g_tot = g_o + g2_sum
        t_mix = (((g_o * (t_o or 0)) + sum(z.g_net_break * z.tg2_net for z in zones.values())) / g_tot
                 if g_tot else t_ret)
        q1_sum = sum(q1s.values())
        t_out = t_mix - K_FLOW * q1_sum / g_tot if g_tot else t_mix
        for z in zones.values():
            q1 = q1s[z.id]
            t_mid = z.hx["hx_stage2"].th1
            g1 = g_tot * q1 / q1_sum if q1_sum else 0.0
            st1 = HxCalc(f"{z.name}, I ступень", "точка излома графика", q1, q1, t_mix, t_out, tc, t_mid, g1, z.g_hot)
            st1.formulas = {
                "tg2": (f"греющая — обратная вода отопления {f(g_o, 2)} т/ч при {f(t_o, 1)} °C и после II ступеней "
                        f"{f(g2_sum, 2)} т/ч: смесь {f(t_mix, 1)} °C; выход по балансу "
                        f"τ = {f(t_mix, 1)} − 3,6·ΣQ1/(c·ΣG) = {f(t_out, 1)} °C"),
                "q1": f"Q1 = Q·(t − tх)/(tг − tх), t = τ2 отопления − δmin = {f(t_ret, 1)} − {f(s.dt_min)}"
                      + (f"; уменьшено до {f(cut * 100, 0)} %, чтобы греющая вышла не холоднее {f(STAGE1_OUT, 0)} °C "
                         "(СП 510.1325800, прил. Д)" if cut < 1 else ""),
                "g_heat": f"доля потока обратной воды по нагрузке: {f(g_tot, 2)}·{f(q1, 0)}/{f(q1_sum, 0)}"}
            z.hx["hx_stage1"] = self._hx_area(st1, keep_g=True)
            if q1 <= 0:
                z.warnings.append(f"{z.name}: обратная вода отопления в точке излома ({f(t_ret, 1)} °C) не греет "
                                  "холодную воду — I ступень не работает, вся нагрузка на II ступени.")
        for z in zones.values():          # патрубки I ступени: через неё идёт вся обратная вода и в Р1
            z.hx["hx_stage1"].g_heat_max = max(self.stage1_flow(z.id, r, zones) for r in ("P1", "P2"))
        if t_out - tc < 1.0:
            self.warnings.append(f"I ступень ГВС: обратной воды отопления недостаточно — по балансу на выходе "
                                 f"{f(t_out, 1)} °C при холодной {f(tc, 0)} °C.")

    def _stage1_out(self, zones: dict[str, ZoneCalc], q1s: dict[str, float], k: float, tb1: float,
                    tb2: float | None) -> float:
        """Температура греющей воды после I ступеней, если они берут долю k своей нагрузки, °C."""
        g, dt = self.m.gvs, self.s.dt_min
        assert g is not None
        g_sum, t_o = self._heating_break()
        heat = g_sum * (t_o or 0.0)
        q1_sum = 0.0
        for z in zones.values():
            q1 = q1s[z.id] * k
            tg2 = max(tb2 if tb2 is not None else 0.0, g.t_cold_winter + (g.t_hot - g.t_cold_winter) * q1 / z.q_hx + dt)
            g2 = K_FLOW * (z.q_hx - q1) / (tb1 - tg2) if tb1 > tg2 else 0.0
            g_sum, heat, q1_sum = g_sum + g2, heat + g2 * tg2, q1_sum + q1
        return heat / g_sum - K_FLOW * q1_sum / g_sum if g_sum else STAGE1_OUT

    def stage1_flow(self, zone: str, regime: str, zones: dict[str, ZoneCalc] | None = None) -> float:
        """Греющая вода через I ступень зоны, т/ч: обратная вода отопления и всех II ступеней, доля — по нагрузке."""
        zs = zones if zones is not None else self.zones
        total = sum(cc.regimes[regime].g_net for cc in self.circ.values() if regime in cc.regimes)
        total += sum(z.g_net_p1 if regime == "P1" else z.g_net_break for z in zs.values())
        q1 = {k: z.hx["hx_stage1"].q for k, z in zs.items()}
        if not sum(q1.values()):
            q1 = {k: z.q_hx for k, z in zs.items()}
        return total * q1[zone] / sum(q1.values())

    def summer(self) -> tuple[float, bool]:
        """τ1 летом и задана ли она в ТУ (иначе — точка излома графика)."""
        t = self.m.tech_conditions.tau1_summer
        return (t, True) if t else (self.net_break()[0], False)

    def _gvs_regimes(self, z: ZoneCalc) -> None:
        """Теплообменник зоны ГВС в трёх режимах: излом, лето, Р1. Площадь — по худшему.

        Лето: отопление выключено, греет только сетевая вода после II ступени — ступени работают как один
        противоточный аппарат, сравнивается сумма площадей. Расход воды тот же, холодная вода теплее."""
        g, s = self.m.gvs, self.s
        assert g is not None
        zf = 1 + s.hx_reserve_pct / 100
        tc, tcs, th = g.t_cold_winter, g.t_cold_summer, g.t_hot
        tb1 = self.net_break()[0]

        def area(q: float, a1: float, a2: float, b1: float, b2: float) -> float | None:
            if q <= 0:
                return 0.0
            L = lmtd(a1 - b2, a2 - b1)
            return q * 1000 / (s.hx_k * L) * zf if L else None

        unit = 0.5 if z.hx_redundancy == "2x50" else 1.0
        one, st1, st2 = z.hx.get("hx"), z.hx.get("hx_stage1"), z.hx.get("hx_stage2")
        t_ret = one.tg2 if one else (st1.tg2 if st1 else s.t_gvs_return)
        z.regimes.append(GvsRegime("break", "Точка излома", tb1, tc, z.q_hx, z.g_net_break, t_ret,
                                   one.f_est if one else st1.f_est if st1 else None, st2.f_est if st2 else None))
        # лето
        ts1, given = self.summer()
        q_s = z.q_hx * (th - tcs) / (th - tc)
        tg2 = max(s.t_gvs_return, tcs + s.dt_min)
        f_s = area(q_s * unit, ts1, tg2, tcs, th) if ts1 > max(tg2, th) else None
        z.regimes.append(GvsRegime("summer", "Лето", ts1, tcs, q_s, K_FLOW * q_s / (ts1 - tg2) if ts1 > tg2 else 0.0,
                                   tg2, f_s, None, "" if given else "τ1 летом в ТУ не задана — принята точка излома"))
        if f_s is None:
            z.warnings.append(f"{z.name}: летом τ1 = {f(ts1, 0)} °C — воду до {f(th, 0)} °C не нагреть.")
        # Р1 (срезка)
        tau1 = self.net_design()[0]
        if one:
            z.regimes.append(GvsRegime("p1", "Р1 (срезка)", tau1, tc, z.q_hx, z.g_net_p1, one.tg2,
                                       area(z.q_hx * unit, tau1, one.tg2, tc, th), None))
        elif st1 and st2:
            regs = [cc.regimes["P1"] for cc in self.circ.values()]
            g_o = sum(r.g_net for r in regs)
            t_o = sum(r.g_net * r.tau2 for r in regs) / g_o if g_o else tc
            share = z.q_hx / (sum(x.q_hx for x in self.zones.values()) or 1)
            t_p = max(tc, min(th - s.dt_min, t_o - s.dt_min))
            # тепла обратной воды отопления хватает не всегда: выход греющей — не ниже холодной + δmin
            q1_max = min(z.q_hx * (t_p - tc) / (th - tc), g_o * share * max(0.0, t_o - tc - s.dt_min) / K_FLOW)

            def stage(q1: float) -> tuple[float | None, float | None, float, float]:
                """Площади ступеней, расход II ступени и выход греющей при нагрузке I ступени q1."""
                t_mid = tc + (th - tc) * q1 / z.q_hx
                tg2_2 = t_mid + s.dt_min
                g2 = K_FLOW * (z.q_hx - q1) / (tau1 - tg2_2)
                g1 = g_o * share + g2
                t_mix = (g_o * share * t_o + g2 * tg2_2) / g1 if g1 else t_o
                t_out = t_mix - K_FLOW * q1 / g1 if g1 else t_mix
                return (area(q1, t_mix, t_out, tc, t_mid), area(z.q_hx - q1, tau1, tg2_2, t_mid, th), g2, t_out)
            # I ступень уже выбрана по излому: сколько она возьмёт при Р1, остальное — II ступень
            f1_have, lo, hi = st1.f_est or 0.0, 0.0, max(q1_max, 0.0)
            if (stage(hi)[0] or 0) > f1_have:
                for _ in range(50):
                    mid = (lo + hi) / 2
                    lo, hi = (mid, hi) if (stage(mid)[0] or 0) < f1_have else (lo, mid)
            f1, f2, g2, t_out = stage(hi)
            z.regimes.append(GvsRegime("p1", "Р1 (срезка)", tau1, tc, z.q_hx, g2, t_out, f1, f2,
                                       "I ступень — площадь по излому, остаток нагрузки на II ступени"))
        # площадь по худшему режиму
        if one:
            worst = max(z.regimes, key=lambda r: r.f1 or 0)
            if worst.f1:
                one.f_est = worst.f1
            one.f_note = f"по худшему режиму — «{worst.name}» ({self._f_list(z)})"
        elif st1 and st2:
            rb, rs, rp = z.regimes
            f1, f2 = rb.f1 or 0, max(rb.f2 or 0, rp.f2 or 0)
            why = "по худшему из режимов излома и Р1"
            if rs.f1 and f1 + f2 < rs.f1:
                k = rs.f1 / (f1 + f2) if f1 + f2 else 0
                f1, f2, why = f1 * k, f2 * k, "по лету: сумма площадей ступеней"
            if f1:
                st1.f_est = f1
            if f2:
                st2.f_est = f2
            st1.f_note = st2.f_note = f"{why} ({self._f_list(z)})"
        for hx in (one, st1, st2):
            if hx and "f" in hx.formulas:
                hx.formulas["f"] += f"; принято {hx.f_note}"

    @staticmethod
    def _f_list(z: ZoneCalc) -> str:
        return ", ".join(f"{r.name} — {f(r.f_sum, 1)}" for r in z.regimes) + " м²"

    def _hx_area(self, hx: HxCalc, keep_g: bool = False) -> HxCalc:
        s = self.s
        hx.lmtd = lmtd(hx.tg1 - hx.th2, hx.tg2 - hx.th1)
        if hx.lmtd:
            hx.f_est = hx.q * 1000 / (s.hx_k * hx.lmtd) * (1 + s.hx_reserve_pct / 100)
        if not keep_g:
            hx.formulas["g_heat"] = (f"G = 3,6·Q / (c·(τ1 − τ2)) = 3,6·{f(hx.q)} / "
                                     f"(4,19·({f(hx.tg1)} − {f(hx.tg2)}))")
        hx.formulas.update({
            "g_cold": "G = 3,6·Qмакс / (c·(tг − tх)) по нагрузке зоны",
            "lmtd": f"Δtср по противотоку, Δtб = {f(hx.tg1 - hx.th2, 1)}, Δtм = {f(hx.tg2 - hx.th1, 1)}",
            "f": f"F = Q / (k·Δtср)·(1 + z) = {f(hx.q * 1000, 0)} / ({f(s.hx_k, 0)}·{f(hx.lmtd, 2)})"
                 f"·{f(1 + s.hx_reserve_pct / 100, 2)}"})
        hx.f_note = "в точке излома графика"
        return hx

    def _zone_cold(self, z: ZoneCalc, g) -> None:
        """Напор холодной воды перед ТО зоны, повысительные насосы, давление настройки клапана."""
        s = self.s
        hcw, hcw_max = g.h_cold_m, g.h_cold_max_m
        need = z.h_required + z.losses_m if z.h_required is not None else None
        if not z.booster:                                     # от городского водопровода
            z.p_cold, z.p_cold_max = hcw, hcw_max if hcw_max is not None else hcw
            z.p_cold_note = "напор ХВС на вводе"
            if need is not None and hcw is not None and hcw < need:
                z.warnings.append(f"{z.name}: гарантированного напора ХВС {f(hcw, 0)} м не хватает — нужно "
                                  f"{f(need, 1)} м (требуемый {f(z.h_required, 0)} м + потери в ИТП "
                                  f"{f(z.losses_m, 1)} м). Нужны повысительные насосы или вторая зона.")
        elif z.booster == "itp":
            z.bst_g = m3h(z.g_hot, g.t_cold_winter)
            z.bst_note = "по наибольшему часовому расходу зоны; уточнить по секундному расходу (СП 30.13330)"
            if need is not None and hcw is not None:
                h = (need - hcw) * (1 + s.pump_margin_pct / 100)
                if h > 0:
                    z.bst_h = h
                else:
                    z.warnings.append(f"{z.name}: напора ХВС {f(hcw, 0)} м достаточно ({f(need, 1)} м нужно) — "
                                      "повысительные насосы не требуются.")
                z.p_cold = hcw + (z.bst_h or 0)
                z.p_cold_max = (hcw_max if hcw_max is not None else hcw) + (z.bst_h or 0)
                z.p_cold_note = "напор ХВС на вводе + напор повысительных насосов"
        else:                                                 # от насосной водоснабжения
            zin = self.m.gvs.zone2 if self.m.gvs else None
            if zin and zin.ext_p_mpa:
                z.p_cold = z.p_cold_max = zin.ext_p_mpa / MPA_PER_M
                z.p_cold_note = "давление от насосной водоснабжения (исходные данные)"
                if need is not None and z.p_cold < need:
                    z.warnings.append(f"{z.name}: давления от насосной {f(zin.ext_p_mpa, 2)} МПа "
                                      f"({f(z.p_cold, 0)} м) не хватает — нужно {f(need, 1)} м.")
            z.ext_g = zin.ext_g_m3h if zin else None
            need_g = m3h(z.g_hot, g.t_cold_winter)
            if z.ext_g is not None and z.ext_g < need_g:
                z.warnings.append(f"{z.name}: расход от насосной {f(z.ext_g, 2)} м³/ч меньше наибольшего часового "
                                  f"расхода зоны {f(need_g, 2)} м³/ч.")
        if z.p_cold_max is not None:
            z.pset = round_up(1.25 * z.p_cold_max * MPA_PER_M, 0.05)
            z.pset_note = (f"1,25·Pраб (СП 510, п. 5.14), Pраб — наибольший напор холодной воды "
                           f"{f(z.p_cold_max, 0)} м; "
                           "округлено до 0,05" + ("" if hcw_max is not None or z.booster == "external"
                                                  else "; задан только гарантированный напор — задайте наибольший"))

    # --- трубопроводы
    def flow(self, module: str, code: str) -> tuple[float | None, float | None, str]:
        """Расход, температура и пояснение для трубопровода code внутри модуля module."""
        g = self.m.gvs
        tau1, tau2 = self.net_design()
        if module in self.circ:
            cc = self.circ[module]
            c = cc.c
            if code == c.pipes[0]:
                return cc.g_sec, c.t_supply, f"расход контура {c.id}"
            if code == c.pipes[1]:
                return cc.g_sec, c.t_return, f"расход контура {c.id}"
            if code in ("Т1", "Т2"):
                p1 = cc.regimes["P1"]
                return cc.g_net, p1.tau1 if code == "Т1" else p1.tau2, f"греющая вода контура {c.id}"
        z = self.zones.get(module)
        if z and g:
            if code == z.pipes["hot"]:
                return z.g_hot, g.t_hot, f"{z.name}: наибольший часовой расход"
            if code == z.pipes["cold"]:
                return z.g_hot, g.t_cold_winter, f"{z.name}: наибольший часовой расход"
            if code == z.pipes["circ"]:
                return z.g_circ, g.t_hot - DT_CIRC, f"{z.name}: циркуляция Qц / (c·{f(DT_CIRC, 0)} °C)"
            if code == "Т1":
                return z.g_net_break, self.net_break()[0], f"{z.name}: греющая вода из сети"
            if code == "Т2":
                gm = max((hx.g_heat for hx in z.hx.values()), default=None)
                hx_ret = z.hx.get("hx_stage1") or z.hx.get("hx")
                return gm, hx_ret.tg2 if hx_ret else None, f"{z.name}: обратная греющая вода"
        if module == "MU":
            return self.g_fill, tau2, "подпитка: заполнение систем"
        if code == "Т1":
            return self.g_net, tau1, "наибольший расход сети по режимам Р1 и излома"
        if code == "Т2":
            return self.g_net, tau2, "наибольший расход сети по режимам Р1 и излома"
        for cid, cc in self.circ.items():
            if code in cc.c.pipes:
                return self.flow(cid, code)
        for zid, zz in self.zones.items():
            if code in zz.pipes.values():
                return self.flow(zid, code)
        return None, None, ""

    def pressure(self, module: str, code: str) -> tuple[float | None, float | None, str, str]:
        """Рабочее и наибольшее давление в трубопроводе, МПа; источник; пояснение."""
        if module in self.circ and code in self.circ[module].c.pipes:
            cc = self.circ[module]
            if not cc.c.independent:
                if cc.p_ret is None or cc.p_work is None:
                    return None, None, "none", "нет давлений P1, P2 в ТУ"
                dp = (cc.c.dp_system_kpa or 0) / 1000 if code == cc.c.pipes[0] else 0.0
                return cc.p_ret[0] + dp, cc.p_ret[1] + dp, "calc", "система заполнена сетевой водой: P2 + РДД + Δpсист"
            if cc.p_work is None:
                return None, None, "none", "нет отметки верхней точки системы"
            return cc.p_work, cc.p_work, "pre", f"Pст + H = ({f(cc.c.h_top_m)} + 5) м + {f(cc.head, 1)} м"
        for zid, z in self.zones.items():
            if code in z.pipes.values() and (module == zid or module not in self.zones):
                if z.p_cold is None:
                    return None, None, "none", "нет напора холодной воды"
                p_max = z.p_cold_max if z.p_cold_max is not None else z.p_cold
                return z.p_cold * MPA_PER_M, p_max * MPA_PER_M, "pre", z.p_cold_note
        if code == "Т1" and self.p1 is not None:
            return self.p1, self.p1_max, "tu", "давление в подающем по ТУ (рабочее / наибольшее)"
        if code == "Т2" and self.p2 is not None:
            return self.p2, self.p2_max, "tu", "давление в обратном по ТУ (рабочее / наибольшее)"
        return None, None, "none", ""

    def dns(self) -> dict[str, int]:
        """DN магистралей и трубопроводов контуров и зон (подписи на схеме)."""
        out: dict[str, int] = {}
        v = self.s.v_max
        for code in ("Т1", "Т2"):
            dn = dn_for(self.g_net, v, self.net_design()[0])
            if dn:
                out[code] = dn
        for cc in self.circ.values():
            dn = dn_for(cc.g_sec, v, cc.c.t_supply)
            if dn:
                for code in cc.c.pipes:
                    out[code] = dn
        for z in self.zones.values():
            for role in ("hot", "cold", "circ"):
                g_, t_, _ = self.flow(z.id, z.pipes[role])
                dn = dn_for(g_, v, t_ or 60)
                if dn:
                    out[z.pipes[role]] = dn
        return out

    def all_warnings(self) -> list[str]:
        out = [w for cc in self.circ.values() for w in cc.warnings]
        out += [w for z in self.zones.values() for w in z.warnings] + self.warnings
        return list(dict.fromkeys(out))

    def module_dns(self, module: str) -> dict[str, int]:
        """DN трубопроводов внутри модуля: ответвления на теплообменник — по расходу контура или зоны."""
        out: dict[str, int] = {}
        for code in ("Т1", "Т2"):
            g_, t_, _ = self.flow(module, code)
            dn = dn_for(g_, self.s.v_max, t_ or 60)
            if dn:
                out[code] = dn
        z = self.zones.get(module)
        if z:
            for code in z.pipes.values():
                g_, t_, _ = self.flow(module, code)
                dn = dn_for(g_, self.s.v_max, t_ or 60)
                if dn:
                    out[code] = dn
        return out
