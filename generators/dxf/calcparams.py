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
SCALES_C = (50, 100, 120, 160)                        # шкалы термометров, °C
# относительное расширение воды при нагреве от 10 °C (по плотности воды)
EXPANSION = ((10, 0.0), (40, 0.0076), (50, 0.0118), (60, 0.0168), (70, 0.0224), (80, 0.0287), (90, 0.0356),
             (95, 0.0393), (100, 0.0432), (110, 0.0512))
MAKEUP_SHARE = 0.0075           # подпитка закрытой системы, доля объёма в час (СП 124.13330, п. 6.16)
DRAIN_DN = ((65, 25), (125, 40), (150, 50), (250, 80), (400, 100))   # спускник по DN трубы (оценка)
DT_CIRC = 10.0                  # остывание воды в циркуляционном кольце ГВС, °C (СП 30.13330)
MIX_MARGIN = 1.1                # запас подачи насоса смешения на перемычке: 1,1·Gдо·u (СП 510.1325800, п. 8.3.4)
MIX_HEAD = 3.0                  # запас напора насоса смешения к потерям системы, м (там же: 2–3 м)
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
            self.h_makeup = max(5.0, max(heights) + 5 - self.p2_min / MPA_PER_M)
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
    def _regime(self, c: Circuit, name: str, tn: float, tau1: float, tau2_sched: float | None) -> Regime:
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
        p1 = self._regime(c, "Р1", self.t_design, *self.net_design())
        regimes = {"P1": p1}
        tb1, tb2 = self.net_break()
        if self.tn_break > self.t_design:
            try:
                regimes["P2"] = self._regime(c, "Р2", self.tn_break, tb1, tb2)
            except CalcError as exc:
                warnings.append(str(exc))
        for r in regimes.values():
            if r.tau2_sched is not None and r.tau2 > r.tau2_sched + 0.5:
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
            pset, pset_src, pset_note = c.p_allow_mpa, "in", "по допустимому давлению системы"
        elif p_work is not None:
            pset, pset_src = round_up(p_work + 0.05, 0.05), "pre"
            pset_note = ("Pст + H + 0,05 МПа, округлено до 0,05 — задайте допустимое давление системы, "
                         "иначе окно давлений бака узкое и бак получается большим")
        if pset and p_work is not None and pset < p_work + 0.05 - 1e-9:
            warnings.append(f"Давление настройки предохранительного клапана {f(pset, 2)} МПа меньше рабочего "
                            f"{f(p_work, 2)} МПа + 0,05: клапан будет срабатывать.")
        tank, tank_note = None, ""
        if c.volume_l and p_st is not None and pset:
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
                        tank, tank_note, warnings)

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
                q1 = float(res["q_stage1_kw"])
            else:
                q1 = z.q_hx * (t_p - tc) / (th - tc) if t_p > tc else 0.0
            q1s[z.id] = q1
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
                "q1": f"Q1 = Q·(t − tх)/(tг − tх), t = τ2 отопления − δmin = {f(t_ret, 1)} − {f(s.dt_min)}",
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
            z.pset = round_up(z.p_cold_max * MPA_PER_M + 0.05, 0.05)
            z.pset_note = (f"наибольший напор холодной воды {f(z.p_cold_max, 0)} м · 0,00981 + 0,05 МПa, "
                           "округлено до 0,05" + ("" if hcw_max is not None or z.booster == "external"
                                                  else "; задан только гарантированный напор — задайте наибольший"))

    # --- трубопроводы
    def zone_of(self, module: str) -> ZoneCalc | None:
        return self.zones.get(module)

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
    ask: list[tuple[str, str]] = field(default_factory=list)  # что заполняет производитель: (параметр, код)
    need: dict[str, float] = field(default_factory=dict)     # расчётные величины для сверки с ответом производителя
    kind: str = "generic"                                     # шаблон опросного листа
    required: list[str] = field(default_factory=list)         # без этих строк позиция — «нет данных»
    always_ask: bool = False                                  # без подбора всегда нужен производитель
    status: str = "pre"
    summary: str = ""
    preselected: bool = False                                 # предварительный подбор: опросный лист всё равно нужен

    def rows(self) -> list[Row]:
        return [r for _, rs in self.groups for r in rs]

    def as_dict(self) -> dict:
        return {"groups": [{"name": n, "rows": [r.as_dict() for r in rs]} for n, rs in self.groups],
                "warnings": self.warnings, "status": self.status, "summary": self.summary, "kind": self.kind}


# что заполняет производитель: (параметр, код поля). Код — куда значение ложится при загрузке ответа:
# атрибут/поле оборудования (MARKA, F, G …) или INFO — в сведения о подборе без влияния на схему.
# Проверочные коды (DP_HX, P0, PMAX, DP_RANGE, GMAX) сверяются с расчётом и тоже сохраняются.
ASK: dict[str, list[tuple[str, str]]] = {
    "hx": [("Тип, марка теплообменника", "MARKA"), ("Изготовитель", "ZAVOD"),
           ("Площадь поверхности теплообмена F, м²", "F"), ("Число пластин, компоновка (ходы)", "INFO"),
           ("Потери давления, греющая сторона, кПа", "DP_HX"), ("Потери давления, нагреваемая сторона, кПа", "INFO"),
           ("Материал пластин и уплотнений", "INFO"), ("Условный проход патрубков DN", "INFO"),
           ("Масса, кг", "MASSA"), ("Габариты, мм", "INFO"), ("Срок поставки", "INFO")],
    "pump": [("Тип, марка насоса", "MARKA"), ("Изготовитель", "ZAVOD"), ("Подача Q в рабочей точке, м³/ч", "G"),
             ("Напор H в рабочей точке, м", "H"), ("Мощность электродвигателя N, кВт", "N"),
             ("Напряжение, число фаз", "INFO"), ("Частотное регулирование (встроенное / внешнее)", "INFO"),
             ("Условный проход патрубков DN", "INFO"), ("Масса, кг", "MASSA"),
             ("Габариты (монтажная длина), мм", "INFO")],
    "tank": [("Тип, марка бака", "MARKA"), ("Изготовитель", "ZAVOD"), ("Номинальный объём, л", "V"),
             ("Давление предварительной настройки, МПа", "P0"), ("Максимальное рабочее давление, МПа", "PMAX"),
             ("Присоединение", "INFO"), ("Масса, кг", "MASSA"), ("Габариты, мм", "INFO")],
    "valve": [("Тип, марка клапана", "MARKA"), ("Изготовитель", "ZAVOD"), ("Kvs, м³/ч", "KVS"),
              ("Условный проход DN", "DN"), ("Тип, марка электропривода", "INFO"),
              ("Управляющий сигнал, напряжение питания", "INFO"), ("Время полного хода, с", "INFO"),
              ("Характеристика регулирования", "INFO"), ("Масса, кг", "MASSA")],
    "rdd": [("Тип, марка регулятора", "MARKA"), ("Изготовитель", "ZAVOD"), ("Kvs, м³/ч", "KVS"),
            ("Условный проход DN", "DN"), ("Диапазон настройки перепада, кПа", "DP_RANGE"),
            ("Комплект импульсных трубок", "INFO"), ("Масса, кг", "MASSA")],
    "safety": [("Тип, марка клапана", "MARKA"), ("Изготовитель", "ZAVOD"), ("Условный проход входа DN", "DN"),
               ("Условный проход выхода DN", "INFO"), ("Давление настройки, МПа", "PSET"),
               ("Пропускная способность, кг/ч", "INFO"), ("Масса, кг", "MASSA")],
    "meter": [("Тип, марка тепловычислителя", "MARKA"), ("Изготовитель", "ZAVOD"),
              ("Расходомеры: тип, DN, диапазон расходов", "INFO"),
              ("Наибольший расход расходомера, м³/ч", "GMAX"),
              ("Термопреобразователи: тип, длина погружной части", "INFO"),
              ("Преобразователи давления: тип, диапазон", "INFO"), ("Архив, интерфейсы, передача данных", "INFO"),
              ("Соответствие требованиям ТСО к узлу учёта", "INFO")],
    "auto": [("Тип, марка контроллера", "MARKA"), ("Изготовитель", "ZAVOD"), ("Состав шкафа автоматики", "INFO"),
             ("Входы / выходы", "INFO"), ("Диспетчеризация (протокол)", "INFO"), ("Степень защиты IP", "INFO"),
             ("Габариты, мм", "INFO")],
    "generic": [("Тип, марка", "MARKA"), ("Изготовитель", "ZAVOD"), ("Технические характеристики", "INFO"),
                ("Масса, кг", "MASSA"), ("Габариты, мм", "INFO")],
}


def _pipe_of(ins) -> str | None:
    return ins.meta.get("pipe") or ins.meta.get("tap_on")


def _valve_rows(v: Valve, s, warn: list[str]) -> list[Row]:
    bad = v.auth < s.auth_min
    if bad:
        warn.append(f"Авторитет клапана {f(v.auth, 2)} меньше {f(s.auth_min, 2)}: примите меньший Kvs "
                    "или увеличьте потери на клапане в настройках расчёта.")
    return [
        Row("Kv предельный", f"{f(v.kv, 2)} м³/ч", "calc",
            f"Kv = Q/√(Δp/100), Q = G/ρ = {f(v.q, 2)} м³/ч при {f(v.t, 0)} °C; Δp не меньше "
            f"{f(s.dp_valve_kpa, 0)} кПа и обеспечивает a ≥ {f(s.auth_min, 2)}"),
        Row("Kvs принятый", f(v.kvs, 1), v.src, "ближайший меньший из ряда Kvs" if v.src == "calc" else ""),
        Row("Потери при принятом Kvs", f"{f(v.dp, 1)} кПа", "calc",
            f"Δp = 100·(Q/Kvs)² = 100·({f(v.q, 2)}/{f(v.kvs, 1)})²"),
        Row("Авторитет a", f(v.auth, 2), "calc",
            f"a = Δpкл / (Δpкл + Δpпрочие) = {f(v.dp, 1)} / ({f(v.dp, 1)} + {f(v.rest, 0)}); прочие: {v.rest_note}",
            bad)]


def element_calc(ins, h: Hydro, title: str) -> ElementCalc:
    """Параметры элемента по его месту в схеме (модуль, роль, трубопровод)."""
    s = h.s
    key = ins.meta.get("key") or ""
    module = key.split(".")[0] if key else ins.meta.get("module", "")
    role = key.split(".", 1)[1] if "." in key else ""
    eq = {**h.m.equipment_defaults.get(ins.block, {}), **h.m.equipment.get(key, {})}
    code = _pipe_of(ins)
    zone = h.zones.get(module)
    e = ElementCalc()
    blk = ins.block
    marka = eq.get("MARKA") or ins.attrs.get("MARKA", "")

    def flow_here() -> tuple[float | None, float | None, str]:
        """Расход и температура на участке трубы, где стоит элемент (network.py)."""
        return ins.meta.get("flow") or h.flow(module, code or "")

    def attr(k: str) -> str:
        return ins.attrs.get(k, "") or eq.get(k, "")

    def pipe_rows(g_label: str = "Расход") -> list[Row]:
        rows: list[Row] = []
        if not code:
            return rows
        g, t, why = flow_here()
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
        hx = h.hx_of(key)
        if hx:
            fm = hx.formulas
            stage = "ступень" in hx.title
            e.groups.append((f"Режим: {hx.regime}", [
                Row("Назначение", hx.title),
                Row("Тепловая мощность аппарата", f"{f(hx.q, 1)} кВт",
                    "calc" if hx.q != hx.q_total or stage else "in",
                    f"нагрузка {f(hx.q_total, 1)} кВт, {hx.count} шт." if hx.count > 1 else fm.get("q1", "")),
                Row("Греющая вода, вход / выход", f"{f(hx.tg1, 0)} / {f(hx.tg2, 0)} °C", "calc",
                    "τ1 — по графику ТСО; " + (fm.get("tau2") or fm.get("tg2", ""))),
                Row("Нагреваемая вода, вход / выход", f"{f(hx.th1, 0)} / {f(hx.th2, 0)} °C",
                    "calc" if stage else "in", fm.get("t_mid", "")),
                Row("Расход греющей воды", f"{f(hx.g_heat, 2)} т/ч", "calc", fm.get("g_heat", "")),
                Row("Расход нагреваемой воды", f"{f(hx.g_cold, 2)} т/ч", "calc", fm.get("g_cold", "")),
            ]))
            e.groups.append(("Гидравлика", [
                Row("Допустимые потери давления по сторонам", f"{f(s.dp_hx_kpa, 0)} кПа", "cfg",
                    "на каждый аппарат, при наибольшем расходе по режимам"),
                Row("Потери давления фактические", "—", "none"),
                Row("DN патрубков, греющая / нагреваемая",
                    f"{dn_for(hx.g_heat, s.v_max, hx.tg1) or '—'} / {dn_for(hx.g_cold, s.v_max, hx.th2) or '—'}",
                    "pre", f"по скорости воды ≤ {f(s.v_max)} м/с"),
            ]))
            f_pick = eq.get("F") or ins.attrs.get("F")
            e.groups.append(("Подбор", [
                Row("Средний температурный напор Δtср", f"{f(hx.lmtd, 1)} °C", "calc", fm.get("lmtd", ""),
                    hx.lmtd is None),
                Row("Площадь F (оценка)", f"{f(hx.f_est, 1)} м²", "pre",
                    fm.get("f", "") + f"; k = {f(s.hx_k, 0)} Вт/(м²·К) — допущение"),
                Row("Запас поверхности", f"{f(s.hx_reserve_pct, 0)} %", "cfg"),
                Row("Площадь F принятая", f_pick, "pick") if f_pick else Row("Площадь F принятая", "—", "none"),
                Row("Число пластин (без концевых)", eq["PREDV"], "pre", "предварительный подбор по каталогу")
                if eq.get("PREDV") else Row("Число пластин, ходы", "—", "none"),
                *pick_rows(),
            ]))
            e.fill["Q"] = f(hx.q, 0)
            e.need.update({"F": hx.f_est or 0, "DP_HX": s.dp_hx_kpa})
            e.spec_extra = (f"греющая вода {f(hx.tg1, 0)}→{f(hx.tg2, 0)} °C, "
                            f"нагреваемая {f(hx.th1, 0)}→{f(hx.th2, 0)} °C")
            e.summary = (f"Q {f(hx.q, 0)} кВт · греющая {f(hx.tg1, 0)}→{f(hx.tg2, 0)} °C, {f(hx.g_heat, 2)} т/ч · "
                         f"нагреваемая {f(hx.th1, 0)}→{f(hx.th2, 0)} °C, {f(hx.g_cold, 2)} т/ч · F≈{f(hx.f_est, 1)} м²")
            if eq.get("PREDV") and hx.f_est and (num(f_pick) or 0) < hx.f_est * 0.999:
                e.warnings.append(f"Предварительно подобранный {marka}: площадь {f_pick or '—'} м² меньше требуемой "
                                  f"{f(hx.f_est, 2)} м² — исходные данные изменились, повторите подбор по каталогу.")
            if module in h.circ:
                e.warnings += [w for w in h.circ[module].warnings if "Возврат" in w or "режиме" in w]
            if zone:
                e.warnings += [w for w in zone.warnings if w.startswith(hx.title)]
                if role == "hx_stage1":
                    e.warnings += [w for w in h.warnings if "I ступень" in w]
        e.ask = ASK["hx"]
    elif blk == "ITP_NASOS":
        e.kind = "pump"
        rows: list[Row] = []
        g = head = None
        if module in h.circ and role == "pump":
            cc = h.circ[module]
            g, head = m3h(cc.g_sec, cc.c.t_return), cc.head
            rows.append(Row("Подача Q", f"{f(g, 2)} м³/ч", "calc",
                            (cc.hx.formulas["g_cold"] if cc.hx else "")
                            + f" = {f(cc.g_sec, 2)} т/ч; Q = G/ρ при {f(cc.c.t_return, 0)} °C"))
            if head is not None:
                rows.append(Row("Напор H", f"{f(head, 1)} м", "pre",
                                f"H = (Δpсист {f(cc.c.dp_system_kpa, 0)} + ΔpТО {f(s.dp_hx_kpa, 0)} + ΔpИТП "
                                f"{f(h.itp(module, 'sec'), 0)}) кПа / 9,81 · {f(1 + s.pump_margin_pct / 100, 2)}"))
            else:
                rows.append(Row("Напор H", "—", "none", "нет сопротивления системы"))
            rows.append(Row("Резервирование", cc.c.pump_redundancy.replace("1+1", "1 раб. + 1 рез.")))
        elif module in h.circ and role == "mix_pump":
            cc = h.circ[module]
            r1 = cc.regimes["P1"]
            g, head = m3h(cc.g_mix or 0, cc.c.t_return), cc.head
            rows.append(Row("Назначение", "смешение: подмес обратной воды системы в подающую"))
            rows.append(Row("Коэффициент смешения u", f(cc.u, 2), "calc",
                            f"u = (τ1 − t1)/(t1 − t2) = ({f(r1.tau1, 0)} − {f(r1.t1, 0)})/"
                            f"({f(r1.t1, 0)} − {f(r1.t2, 0)})"))
            rows.append(Row("Подача Q", f"{f(g, 2)} м³/ч", "calc",
                            f"G = 1,1·u·Gсети (СП 510.1325800, п. 8.3.4) = "
                            f"1,1·{f(cc.u, 2)}·{f(r1.g_net, 2)} = {f(cc.g_mix, 2)} т/ч при "
                            f"{f(cc.c.t_return, 0)} °C"))
            rows.append(Row("Напор H", f"{f(head, 1)} м", "pre",
                            f"H = Δpсист {f(cc.c.dp_system_kpa, 0)} кПа / 9,81 + {f(MIX_HEAD, 0)} м — насос на "
                            "перемычке преодолевает потери системы (СП 510.1325800, п. 8.3.4)")
                        if head is not None else Row("Напор H", "—", "none", "нет сопротивления системы"))
            rows.append(Row("Резервирование", cc.c.pump_redundancy.replace("1+1", "1 раб. + 1 рез.")))
        elif zone and role == "bst_pump":
            g, head = zone.bst_g, zone.bst_h
            rows.append(Row("Назначение", f"повышение давления ХВС, {zone.name}"))
            rows.append(Row("Подача Q", f"{f(g, 2)} м³/ч", "pre", zone.bst_note) if g
                        else Row("Подача Q", "—", "none"))
            rows.append(Row("Напор H", f"{f(head, 1)} м", "calc",
                            f"H = (Hтреб {f(zone.h_required, 0)} + потери в ИТП {f(zone.losses_m, 1)} − Hгар "
                            f"{f(h.m.gvs.h_cold_m if h.m.gvs else None, 0)}) м · {f(1 + s.pump_margin_pct / 100, 2)}")
                        if head else Row("Напор H", "—", "none", "нужны требуемый напор зоны и напор ХВС на вводе"))
            rows.append(Row("Резервирование", zone.booster_redundancy.replace("1+1", "1 раб. + 1 рез.")))
        elif zone:
            g = m3h(zone.g_circ, h.m.gvs.t_hot - DT_CIRC) if zone.g_circ and h.m.gvs else None
            rows.append(Row("Подача Q", f"{f(g, 2)} м³/ч", "calc", f"G = 3,6·Qц / (c·{f(DT_CIRC, 0)} °C)") if g
                        else Row("Подача Q", "—", "none", "нет теплопотерь циркуляции"))
            head = zone.circ_h
            rows.append(Row("Напор H", f"{f(head, 1)} м", "calc",
                            f"H = (потери в системе {f(zone.dp_circ, 0)} + в ИТП {f(zone.circ_own, 1)}) кПа / 9,81 · "
                            f"{f(1 + s.pump_margin_pct / 100, 2)}") if head
                        else Row("Напор H", "—", "none", "нужны потери циркуляции в системе (раздел ВК)"))
        elif module == "MU":
            g, head = h.g_fill, h.h_makeup
            if h.g_makeup:
                rows.append(Row("Подпитка нормативная", f"{f(h.g_makeup, 3)} м³/ч", "calc",
                                "0,75 % объёма систем в час (СП 124.13330, п. 6.16)"))
            rows.append(Row("Подача Q", f"{f(g, 2)} м³/ч", "calc",
                            f"объём систем {f((h.v_total or 0) / 1000, 2)} м³ за {f(s.fill_h, 1)} ч — не более 5 ч "
                            "(СП 510.1325800, п. 8.3.7)") if g
                        else Row("Подача Q", "—", "none", "нет объёмов систем в исходных данных"))
            rows.append(Row("Напор H", f"{f(head, 1)} м", "pre",
                            f"H = отметка верхней точки + 5 м − P2 мин. сети ({f(h.p2_min, 2)} МПа)")
                        if head else Row("Напор H", "—", "none"))
        e.groups.append(("Режим", rows))
        n_pick = eq.get("N") or ins.attrs.get("N")
        e.groups.append(("Подбор", [*pick_rows(), Row("Мощность N", f"{n_pick} кВт", "pick") if n_pick
                                    else Row("Мощность N", "—", "none")]))
        if g:
            e.fill["G"] = f(g, 1)
        g_pipe, t_pipe, _ = flow_here() if code else (None, None, "")
        if g_pipe:
            e.fill["DN"] = str(dn_for(g_pipe, s.v_max, t_pipe or 60) or "")
        if head:
            e.fill["H"] = f(head, 0)
        e.need.update({k: v for k, v in (("G", g), ("H", head)) if v})
        e.required = ["Подача Q", "Напор H"]
        e.summary = " · ".join(x for x in (g and f"Q {f(g, 2)} м³/ч", head and f"H {f(head, 1)} м") if x)
        e.ask = ASK["pump"]
        if zone and role == "bst_pump":
            e.warnings += [w for w in zone.warnings if "насос" in w]
    elif blk in ("ITP_KLAPAN_REG_M", "ITP_KLAPAN_3H_M"):
        e.kind = "valve"
        v = h.circ[module].valve if module in h.circ else zone.valve if zone else None
        if v:
            e.groups.append(("Режим", [
                Row("Расход греющей воды", f"{f(v.g, 2)} т/ч", "calc",
                    "расход из сети на контур" if module in h.circ and not h.circ[module].hx
                    else "расход через теплообменник"),
                Row("Потери на клапане, не менее", f"{f(s.dp_valve_kpa, 0)} кПа", "cfg")]))
            e.groups.append(("Подбор", [*_valve_rows(v, s, e.warnings),
                                        dn_row(dn_for_kvs(v.kvs), "типичный DN для принятого Kvs"), *pick_rows()]))
            e.fill["KVS"] = f(v.kvs, 1)
            e.need.update({"Q": v.q, "KVS": v.kvs, "DP_REST": v.rest, "AUTH_MIN": s.auth_min})
            e.summary = f"G {f(v.g, 2)} т/ч · Kvs {f(v.kvs, 1)} · a {f(v.auth, 2)}"
        else:
            e.groups.append(("Подбор", [Row("Kvs", "—", "none"), *pick_rows()]))
            e.required = ["Kvs"]
        e.ask = ASK["valve"]
    elif blk == "ITP_RDD":
        e.kind = "rdd"
        g = h.g_net
        tau1 = h.net_design()[0]
        q = m3h(g, tau1)
        rows = [Row("Расход", f"{f(g, 2)} т/ч", "calc",
                    f"наибольший по режимам: Р1 {f(h.g_net_p1, 2)}, излом {f(h.g_net_p2, 2)} т/ч")]
        kvs = None
        rows.append(Row("Уставка перепада", f"{f(h.rdd_set, 0)} кПа", "pre",
                        f"наибольшая по контурам и ГВС (и летом) сумма потерь на клапане и остальном участке "
                        f"{f(h.dp_need, 0)} кПа, округлено до 5"))
        if h.p1_min is not None and h.p2_max is not None:
            avail = (h.p1_min - h.p2_max) * 1000
            rows.append(Row("Располагаемый напор наименьший", f"{f(avail, 0)} кПа", "tu",
                            f"P1 мин. − P2 макс. = {f(h.p1_min, 2)} − {f(h.p2_max, 2)} МПа"))
            drop = avail - h.rdd_set
            if drop > 0:
                kv = q / math.sqrt(drop / 100)
                kvs = num(eq.get("KVS")) or kvs_pick(kv)
                e.need.update({"KV": kv, "Q": q, "DROP": drop})
                rows.append(Row("Потери на регуляторе", f"{f(drop, 0)} кПа", "calc",
                                "наименьший располагаемый − уставка"))
                rows.append(Row("Kvs", f(kvs, 1), "pick" if eq.get("KVS") else "calc",
                                f"Kv = Q/√(Δp/100) = {f(q, 2)}/√{f(drop / 100, 2)} = {f(kv, 2)} → ближайший больший"))
            else:
                rows.append(Row("Потери на регуляторе", f"{f(drop, 0)} кПа", "calc",
                                "наименьший располагаемый − уставка", True))
                e.warnings.append("Наименьшего располагаемого напора на вводе не хватает на уставку регулятора.")
            e.fill["DP_SET"] = f"{f(h.rdd_set, 0)} кПа"
            e.need["DP_SET"] = h.rdd_set
        else:
            rows.append(Row("Располагаемый напор", "—", "none", "нет P1, P2 в ТУ"))
        e.groups.append(("Режим", rows))
        e.groups.append(("Подбор", [dn_row(dn_for_kvs(kvs) if kvs else None, "типичный DN для Kvs"), *pick_rows()]))
        if kvs:
            e.fill["KVS"] = f(kvs, 1)
        e.required = ["Kvs"]
        e.summary = f"G {f(g, 2)} т/ч · уставка {f(h.rdd_set, 0)} кПа" + (f" · Kvs {f(kvs, 1)}" if kvs else "")
        e.ask = ASK["rdd"]
    elif blk == "ITP_BAK_RASSH":
        e.kind = "tank"
        tc = h.circ.get(module)
        rows = []
        if tc:
            pe = (tc.pset - 0.05 if tc.pset <= 0.5 else 0.9 * tc.pset) if tc.pset else None
            rows += [Row("Объём системы", f"{f(tc.c.volume_l, 0)} л", "in") if tc.c.volume_l
                     else Row("Объём системы", "—", "none"),
                     Row("Начальное давление", f"{f(tc.p_static, 2)} МПа", "pre",
                         f"(отметка {f(tc.c.h_top_m)} м + 5 м) · 0,00981") if tc.p_static is not None
                     else Row("Начальное давление", "—", "none"),
                     Row("Конечное давление", f"{f(pe, 2)} МПа", "pre",
                         "Pнастр − 0,05 (до 0,5 МПа) или 0,9·Pнастр") if pe else Row("Конечное давление", "—", "none")]
            if tc.tank_v:
                vn = next((t for t in TANK_SERIES if t >= tc.tank_v), TANK_SERIES[-1])
                rows.append(Row("Объём бака требуемый", f"{f(tc.tank_v, 0)} л", "calc", tc.tank_note))
                rows.append(Row("Объём бака по ряду", f"{vn} л", "pre", "ближайший больший типоразмер"))
                e.fill["V"] = str(vn)
                e.need["V"] = tc.tank_v
            if tc.p_static is not None:
                e.need["P0"] = tc.p_static
            if tc.pset:
                e.need["PSET"] = tc.pset
            else:
                rows.append(Row("Объём бака", "—", "none", "нужны объём системы, отметка и давление настройки"))
            e.warnings += [w for w in tc.warnings if "Бак" in w]
        e.groups.append(("Режим", rows))
        e.groups.append(("Подбор", pick_rows()))
        e.required = ["Объём бака по ряду"]
        e.summary = f"V {e.fill.get('V', '—')} л"
        e.ask = ASK["tank"]
    elif blk == "ITP_KLAPAN_PRED":
        e.kind = "safety"
        sc = h.circ.get(module)
        rows = pipe_rows()
        q_heat = sc.c.q_kw if sc else (zone.q_hx if zone else None)
        need_af = steam_relief(q_heat, sc.pset if sc else zone.pset if zone else None) if q_heat else None
        pset, src, note = (sc.pset, sc.pset_src, sc.pset_note) if sc else \
            (zone.pset, "pre", zone.pset_note) if zone and zone.pset else (None, "none", "")
        if eq.get("PSET"):
            rows.append(Row("Давление настройки", eq["PSET"], "pick"))
        elif pset:
            rows.append(Row("Давление настройки", f"{f(pset, 2)} МПа", src, note))
            e.fill["PSET"] = f"{f(pset, 2)} МПа"
        if pset:
            e.need["PSET"] = pset
        else:
            rows.append(Row("Давление настройки", "—", "none",
                            note or "по наибольшему давлению холодной воды и PN теплообменника"))
        dn = None
        if q_heat:
            dn = next(d for lim, d in SAFETY_DN if q_heat <= lim)
        rows.append(dn_row(dn, f"по мощности водоподогревателя {f(q_heat, 0)} кВт (СП 510.1325800, табл. 8.3)"))
        dn_have = num(eq.get("DN"))
        if dn and dn_have and dn_have < dn:
            e.warnings.append(f"DN {f(dn_have, 0)} предохранительного клапана меньше требуемого DN {dn} "
                              "(СП 510.1325800, табл. 8.3).")
        if need_af:
            g_need, af, p1 = need_af
            rows.append(Row("Пропускная способность, не менее", f"{f(g_need, 0)} кг/ч", "calc",
                            f"G = Q/γ = 3600·{f(q_heat, 0)}/{f(3600 * (q_heat or 0) / g_need, 0)} "
                            "(ГОСТ 24570-81, п. 5.1)"))
            alfa, seat = num(eq.get("ALFA")), num(eq.get("DSEAT"))
            if alfa and seat:
                have = 10 * B1_STEAM * 0.9 * alfa * math.pi * seat ** 2 / 4 * (p1 + 0.1)
                rows.append(Row("Пропускная способность принятого", f"{f(have, 0)} кг/ч", "calc",
                                f"G = 10·B1·α·F·(P1 + 0,1), α = 0,9·{f(alfa, 2)}, d = {f(seat, 1)} мм, "
                                f"P1 = {f(p1, 2)} МПа (ГОСТ 24570-81, пп. 5.2, 5.3)", have < g_need))
                if have < g_need:
                    e.warnings.append(f"Предохранительный клапан пропускает {f(have, 0)} кг/ч, нужно "
                                      f"{f(g_need, 0)} кг/ч: примите больший DN или два клапана.")
            else:
                rows.append(Row("Произведение α·F, не менее", f"{f(af, 0)} мм²", "calc",
                                f"α·F = G/(9·B1·(P1 + 0,1)), α — по паспорту, B1 = {f(B1_STEAM, 2)}, "
                                f"P1 = 1,1·Pнастр = {f(p1, 2)} МПа (ГОСТ 24570-81, п. 5.2)"))
        e.groups.append(("Режим", rows))
        e.groups.append(("Подбор", pick_rows()))
        e.required = ["Давление настройки"]
        if sc:
            e.warnings += [w for w in sc.warnings if "предохранительного" in w]
        e.summary = " · ".join(f"DN {r.value}" if r.name == "Условный проход DN" else f"Pнастр {r.value}"
                               for r in rows
                               if r.name in ("Давление настройки", "Условный проход DN") and r.value != "—")
        e.ask = ASK["safety"]
    elif blk == "ITP_MANOMETR" or (blk == "ITP_DATCHIK" and ins.attrs.get("TAG", "").startswith("P")):
        e.kind = "generic"
        p, p_max, src, why = h.pressure(module, code) if code else (None, None, "none", "")
        rows = [Row("Трубопровод", code or "—")]
        if p is not None and p_max is not None:
            rows.append(Row("Рабочее давление", f"{f(p, 2)} МПа", src, why))
            if p_max > p + 1e-9:
                rows.append(Row("Наибольшее давление", f"{f(p_max, 2)} МПа", src, why))
        else:
            rows.append(Row("Рабочее давление", "—", "none", why))
        if blk == "ITP_MANOMETR" and p is not None and p_max is not None:
            need = scale_for(p_max)
            scale = range_max(attr("DIAP"))
            if not scale:
                e.fill["DIAP"] = f"0–{f(need)} МПа"
                scale = need
            top_ok, low_ok = p_max <= scale * 2 / 3 + 1e-9, p >= scale / 3 - 1e-9
            rows.append(Row("Шкала", f"0–{f(scale)} МПа", "pick" if attr("DIAP") else "pre",
                            "наименьшая, при которой наибольшее давление ≤ 2/3 шкалы"))
            rows.append(Row("Давление в пределах 1/3…2/3 шкалы", "да" if top_ok and low_ok else "нет", "calc",
                            f"{f(scale / 3, 2)} ≤ {f(p, 2)}; {f(p_max, 2)} ≤ {f(scale * 2 / 3, 2)} МПа (ГОСТ 2405)",
                            not (top_ok and low_ok)))
            if not top_ok:
                e.warnings.append(f"Давление {f(p_max, 2)} МПа больше 2/3 шкалы 0–{f(scale)}: "
                                  f"возьмите 0–{f(need)} МПа.")
            elif not low_ok:
                better = scale_for(p_max)
                e.warnings.append(f"Рабочее давление {f(p, 2)} МПа меньше 1/3 шкалы 0–{f(scale)} МПа"
                                  + (f": возьмите 0–{f(better)} МПа." if better < scale else "."))
        e.groups.append(("Режим", rows))
        e.groups.append(("Подбор", pick_rows()))
        e.summary = rows[1].value
    elif blk in ("ITP_TERMOMETR", "ITP_DATCHIK"):
        e.kind = "generic"
        rows = [Row("Трубопровод", code or "—")]
        if code:
            g, t, why = flow_here()
            rows.append(Row("Температура среды", f"{f(t, 0)} °C", "calc", why) if t is not None
                        else Row("Температура среды", "—", "none"))
            if t is not None and blk == "ITP_TERMOMETR":
                t_max = max(t, ins.meta.get("t_max") or t, h.net_design()[0] if code == "Т1" else t)
                need = next((sc for sc in SCALES_C if t_max <= 0.9 * sc), SCALES_C[-1])
                scale = range_max(attr("DIAP"))
                if not scale:
                    e.fill["DIAP"] = f"0–{need} °C"
                    scale = need
                ok = t_max <= scale * 0.9
                rows.append(Row("Шкала", f"0–{f(scale, 0)} °C", "pick" if attr("DIAP") else "pre",
                                "наименьшая, при которой температура ≤ 0,9 шкалы"))
                rows.append(Row("Шкала с запасом", "да" if ok else "нет", "calc", f"{f(t_max, 0)} ≤ 0,9·{f(scale, 0)}",
                                not ok))
                if not ok:
                    e.warnings.append(f"Температура {f(t_max, 0)} °C близка к пределу шкалы: возьмите 0–{need} °C.")
        elif ins.attrs.get("NAIM"):
            rows.append(Row("Назначение", ins.attrs["NAIM"]))
        e.groups.append(("Режим", rows))
        e.groups.append(("Подбор", pick_rows()))
        e.summary = rows[1].value if len(rows) > 1 else ""
    elif blk == "ITP_TEPLOVYCH":
        e.kind, e.always_ask = "meter", True
        tau1, tau2 = h.net_design()
        e.groups.append(("Режим", [
            Row("Расход теплоносителя наибольший", f"{f(h.g_net, 2)} т/ч", "calc",
                f"по режимам: Р1 {f(h.g_net_p1, 2)}, излом {f(h.g_net_p2, 2)} т/ч"),
            Row("Температуры", f"{f(tau1, 0)} / {f(tau2, 0)} °C", "tu"),
            Row("Давления P1 / P2", f"{f(h.p1, 2)} / {f(h.p2, 2)} МПа" if h.p1 is not None else "—",
                "tu" if h.p1 is not None else "none"),
            Row("DN расходомеров", str(dn_for(h.g_net, 2.0, tau1) or "—"), "pre",
                "оценка по скорости ≤ 2 м/с; уточнить по динамическому диапазону прибора")]))
        e.groups.append(("Подбор", pick_rows()))
        e.summary = f"G до {f(h.g_net, 2)} т/ч"
        e.need["G"] = m3h(h.g_net, tau1)
        e.ask = ASK["meter"]
    elif blk == "ITP_KONTROLLER":
        e.kind, e.always_ask = "auto", True
        n_reg = len(h.circ) + len(h.zones)
        n_pumps = len(h.circ) + len(h.zones) + 1 + sum(1 for z in h.zones.values() if z.booster == "itp")
        e.groups.append(("Состав", [Row("Контуров регулирования", str(n_reg), "calc", "контуры отопления + зоны ГВС"),
                                    Row("Насосных групп", str(n_pumps), "calc",
                                        "контуры, циркуляция ГВС, подпитка, повысительные ГВС в ИТП")]))
        e.groups.append(("Подбор", pick_rows()))
        e.summary = f"{n_reg} контуров регулирования"
        e.ask = ASK["auto"]
    else:
        rows = pipe_rows()
        if code:
            g, t, _ = flow_here()
            if blk == "ITP_SPUSKNIK":
                pipe_dn = dn_for(g, s.v_max, t or 60)
                rows.append(dn_row(next((d for lim, d in DRAIN_DN if (pipe_dn or 0) <= lim), 100) if pipe_dn else None,
                                   f"оценка по DN трубопровода {pipe_dn} (таблица спускников тепловых сетей), "
                                   "не норматив для ИТП"))
            else:
                v_dn = 2.0 if blk in ("ITP_RASHODOMER", "ITP_VODOSCHETCHIK") else s.v_max
                dn = dn_for(g, v_dn, t or 60)
                rows.append(dn_row(dn, f"по скорости воды ≤ {f(v_dn)} м/с"
                                   + ("; оценка — уточнить по диапазону расходов прибора" if v_dn != s.v_max else "")))
                dn_used: float | None = num(eq.get("DN")) or dn
                if g and dn_used:
                    vel = velocity(g, dn_used, t or 60)
                    rows.append(Row("Скорость", f"{f(vel, 2)} м/с", "calc",
                                    f"v = G/(ρ·π·d²/4), d = {f(PIPE_ID.get(int(dn_used), dn_used), 1)} мм", vel > 3))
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
    if marka and eq.get("PREDV"):         # подбор по каталогу: до ответа производителя — предварительный
        e.status, e.preselected = "pre", True
    elif marka:
        e.status = "ok"
    elif e.always_ask or any(r.src == "none" for r in e.rows() if r.name in e.required):
        e.status = "none"
    else:
        e.status = "pre"
    return e
