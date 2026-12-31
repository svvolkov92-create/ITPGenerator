"""Параметры элемента схемы: режим, подбор, статус, замечания — для карточки, спецификации и опросных листов.

Считает Hydro (calcparams.py); здесь — что из расчёта относится к элементу и как это показать. На каждый вид
оборудования — своя функция, таблица BLOCKS внизу.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .calcparams import (
    B1_STEAM,
    DRAIN_DN,
    DT_CIRC,
    HX_RESERVE,
    MIX_HEAD,
    PIPE_ID,
    PSV_TABLE_MAX,
    SAFETY_DN,
    SCALES_C,
    TANK_SERIES,
    UPD_BAND,
    Hydro,
    Valve,
    ZoneCalc,
    dn_for,
    dn_for_kvs,
    f,
    kvs_pick,
    m3h,
    num,
    range_max,
    scale_for,
    steam_relief,
    velocity,
)
from .drawing import InsertP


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
    "upd": [("Тип, марка установки", "MARKA"), ("Изготовитель", "ZAVOD"), ("Объём бака, л", "V"),
            ("Рабочая точка насоса при поддерживаемом давлении, м³/ч и м", "INFO"),
            ("Наибольшее рабочее давление, МПа", "PMAX"), ("Мощность насоса, кВт; питание", "INFO"),
            ("Присоединение к системе, к баку и к подпитке", "INFO"), ("Сигналы в автоматику ИТП", "INFO"),
            ("Масса, кг", "MASSA"), ("Габариты блока и бака, мм", "INFO")],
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


@dataclass
class Ctx:
    """Элемент схемы и всё, что нужно для его расчёта."""
    ins: InsertP
    h: Hydro
    title: str
    e: ElementCalc
    key: str
    module: str                                               # модуль схемы: INLET, C1, GVS…
    role: str                                                 # роль в модуле: pump, hx, reg_valve…
    eq: dict[str, str]                                        # принято в подборе
    code: str | None                                          # трубопровод

    @property
    def zone(self) -> ZoneCalc | None:
        return self.h.zones.get(self.module)

    @property
    def marka(self) -> str:
        return self.eq.get("MARKA") or self.ins.attrs.get("MARKA", "")

    def flow_here(self) -> tuple[float | None, float | None, str]:
        """Расход и температура на участке трубы, где стоит элемент (network.py)."""
        return self.ins.meta.get("flow") or self.h.flow(self.module, self.code or "")

    def attr(self, k: str) -> str:
        return self.ins.attrs.get(k, "") or self.eq.get(k, "")

    def pipe_rows(self, g_label: str = "Расход") -> list[Row]:
        rows: list[Row] = []
        if not self.code:
            return rows
        g, t, why = self.flow_here()
        rows.append(Row("Трубопровод", self.code))
        if g:
            rows.append(Row(g_label, f"{f(g, 2)} т/ч", "calc", why))
        if t is not None:
            rows.append(Row("Температура среды", f"{f(t, 0)} °C", "calc", why))
        return rows

    def dn_row(self, dn_calc: int | None, why: str) -> Row:
        if self.eq.get("DN"):
            return Row("Условный проход DN", self.eq["DN"], "pick")
        if dn_calc:
            self.e.fill["DN"] = str(dn_calc)
            return Row("Условный проход DN", str(dn_calc), "pre", why)
        return Row("Условный проход DN", "—", "none")

    def pick_rows(self) -> list[Row]:
        return [Row("Тип, марка", self.marka, "pick") if self.marka else Row("Тип, марка", "—", "none")]


Pump = tuple[float | None, float | None, list[Row]]           # подача м³/ч, напор м, строки режима


def _hx(c: Ctx) -> None:
    """Теплообменник или ступень ГВС."""
    ins, h, s, e, eq = c.ins, c.h, c.h.s, c.e, c.eq
    key, module, role, zone, marka = c.key, c.module, c.role, c.zone, c.marka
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
            Row("Запас поверхности", f"{f(s.hx_reserve_pct, 0)} %", "cfg", "не менее 20 % (СП 510.1325800, п. 8.2.4)",
                s.hx_reserve_pct < HX_RESERVE),
            Row("Площадь F принятая", f_pick, "pick") if f_pick else Row("Площадь F принятая", "—", "none"),
            Row("Число пластин (без концевых)", eq["PREDV"], "pre", "предварительный подбор по каталогу")
            if eq.get("PREDV") else Row("Число пластин, ходы", "—", "none"),
            *c.pick_rows(),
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


def _pump_circuit(c: Ctx) -> Pump:
    """Циркуляционный насос контура."""
    h, s, module = c.h, c.h.s, c.module
    rows: list[Row] = []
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
    return g, head, rows


def _pump_mixing(c: Ctx) -> Pump:
    """Насос смешения на перемычке."""
    h, module = c.h, c.module
    rows: list[Row] = []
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
    return g, head, rows


def _pump_booster(c: Ctx, zone: ZoneCalc) -> Pump:
    """Повысительный насос ХВС зоны."""
    h, s = c.h, c.h.s
    rows: list[Row] = []
    g, head = zone.bst_g, zone.bst_h
    rows.append(Row("Назначение", f"повышение давления ХВС, {zone.name}"))
    rows.append(Row("Подача Q", f"{f(g, 2)} м³/ч", "pre", zone.bst_note) if g
                else Row("Подача Q", "—", "none"))
    rows.append(Row("Напор H", f"{f(head, 1)} м", "calc",
                    f"H = (Hтреб {f(zone.h_required, 0)} + потери в ИТП {f(zone.losses_m, 1)} − Hгар "
                    f"{f(h.m.gvs.h_cold_m if h.m.gvs else None, 0)}) м · {f(1 + s.pump_margin_pct / 100, 2)}")
                if head else Row("Напор H", "—", "none", "нужны требуемый напор зоны и напор ХВС на вводе"))
    rows.append(Row("Резервирование", zone.booster_redundancy.replace("1+1", "1 раб. + 1 рез.")))
    return g, head, rows


def _pump_circulation(c: Ctx, zone: ZoneCalc) -> Pump:
    """Циркуляция ГВС."""
    h, s = c.h, c.h.s
    rows: list[Row] = []
    g = m3h(zone.g_circ, h.m.gvs.t_hot - DT_CIRC) if zone.g_circ and h.m.gvs else None
    rows.append(Row("Подача Q", f"{f(g, 2)} м³/ч", "calc", f"G = 3,6·Qц / (c·{f(DT_CIRC, 0)} °C)") if g
                else Row("Подача Q", "—", "none", "нет теплопотерь циркуляции"))
    head = zone.circ_h
    rows.append(Row("Напор H", f"{f(head, 1)} м", "calc",
                    f"H = (потери в системе {f(zone.dp_circ, 0)} + в ИТП {f(zone.circ_own, 1)}) кПа / 9,81 · "
                    f"{f(1 + s.pump_margin_pct / 100, 2)}") if head
                else Row("Напор H", "—", "none", "нужны потери циркуляции в системе (раздел ВК)"))
    return g, head, rows


def _pump_makeup(c: Ctx) -> Pump:
    """Подпитка независимых контуров."""
    h, s = c.h, c.h.s
    rows: list[Row] = []
    g, head = h.g_fill, h.h_makeup
    if h.g_makeup:
        rows.append(Row("Подпитка нормативная", f"{f(h.g_makeup, 3)} м³/ч", "calc",
                        "0,75 % объёма систем в час (СП 124.13330, п. 6.16)"))
    rows.append(Row("Подача Q", f"{f(g, 2)} м³/ч", "calc",
                    f"объём систем {f((h.v_total or 0) / 1000, 2)} м³ за {f(s.fill_h, 1)} ч — не более 5 ч "
                    "(СП 510.1325800, п. 8.3.7)") if g
                else Row("Подача Q", "—", "none", "нет объёмов систем в исходных данных"))
    rows.append(Row("Напор H", f"{f(head, 1)} м", "pre",
                    f"H = отметка верхней точки + 10 м (СП 510.1325800, п. 6.8) − P2 мин. сети ({f(h.p2_min, 2)} МПа)")
                if head else Row("Напор H", "—", "none"))
    return g, head, rows


def _pump(c: Ctx) -> None:
    """Насос: подача и напор — по назначению."""
    ins, h, s, e, eq, module, role, zone, code = c.ins, c.h, c.h.s, c.e, c.eq, c.module, c.role, c.zone, c.code
    e.kind = "pump"
    g: float | None = None
    head: float | None = None
    rows: list[Row] = []
    if module in h.circ and role == "pump":
        g, head, rows = _pump_circuit(c)
    elif module in h.circ and role == "mix_pump":
        g, head, rows = _pump_mixing(c)
    elif zone and role == "bst_pump":
        g, head, rows = _pump_booster(c, zone)
    elif zone:
        g, head, rows = _pump_circulation(c, zone)
    elif module == "MU":
        g, head, rows = _pump_makeup(c)
    e.groups.append(("Режим", rows))
    n_pick = eq.get("N") or ins.attrs.get("N")
    e.groups.append(("Подбор", [*c.pick_rows(), Row("Мощность N", f"{n_pick} кВт", "pick") if n_pick
                                else Row("Мощность N", "—", "none")]))
    if g:
        e.fill["G"] = f(g, 1)
    g_pipe, t_pipe, _ = c.flow_here() if code else (None, None, "")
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


def _reg_valve(c: Ctx) -> None:
    """Регулирующий клапан."""
    h, s, e, module, zone = c.h, c.h.s, c.e, c.module, c.zone
    e.kind = "valve"
    v = h.circ[module].valve if module in h.circ else zone.valve if zone else None
    if v:
        e.groups.append(("Режим", [
            Row("Расход греющей воды", f"{f(v.g, 2)} т/ч", "calc",
                "расход из сети на контур" if module in h.circ and not h.circ[module].hx
                else "расход через теплообменник"),
            Row("Потери на клапане, не менее", f"{f(s.dp_valve_kpa, 0)} кПа", "cfg")]))
        e.groups.append(("Подбор", [*_valve_rows(v, s, e.warnings),
                                    c.dn_row(dn_for_kvs(v.kvs), "типичный DN для принятого Kvs"), *c.pick_rows()]))
        e.fill["KVS"] = f(v.kvs, 1)
        e.need.update({"Q": v.q, "KVS": v.kvs, "DP_REST": v.rest, "AUTH_MIN": s.auth_min})
        e.summary = f"G {f(v.g, 2)} т/ч · Kvs {f(v.kvs, 1)} · a {f(v.auth, 2)}"
    else:
        e.groups.append(("Подбор", [Row("Kvs", "—", "none"), *c.pick_rows()]))
        e.required = ["Kvs"]
    e.ask = ASK["valve"]


def _rdd(c: Ctx) -> None:
    """Регулятор перепада давления."""
    h, e, eq = c.h, c.e, c.eq
    e.kind = "rdd"
    g = h.g_net
    tau1 = h.net_design()[0]
    q = m3h(g, tau1)
    rows = [Row("Расход", f"{f(g, 2)} т/ч", "calc",
                f"наибольший по режимам: Р1 {f(h.g_net_p1, 2)}, излом {f(h.g_net_p2, 2)} т/ч")]
    kvs = None
    rows.append(Row("Уставка перепада", f"{f(h.rdd_set, 0)} кПа", "pre",
                    f"наибольшая по контурам{' и ГВС (и летом)' if h.zones else ''} сумма потерь на клапане и "
                    f"остальном участке {f(h.dp_need, 0)} кПа, округлено до 5"))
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
    e.groups.append(("Подбор", [c.dn_row(dn_for_kvs(kvs) if kvs else None, "типичный DN для Kvs"), *c.pick_rows()]))
    if kvs:
        e.fill["KVS"] = f(kvs, 1)
    e.required = ["Kvs"]
    e.summary = f"G {f(g, 2)} т/ч · уставка {f(h.rdd_set, 0)} кПа" + (f" · Kvs {f(kvs, 1)}" if kvs else "")
    e.ask = ASK["rdd"]


def _tank(c: Ctx) -> None:
    """Расширительный бак."""
    h, e, module = c.h, c.e, c.module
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
    e.groups.append(("Подбор", c.pick_rows()))
    e.required = ["Объём бака по ряду"]
    e.summary = f"V {e.fill.get('V', '—')} л"
    e.ask = ASK["tank"]


def _upd(c: Ctx) -> None:
    """Установка поддержания давления: насосы, перепуск, безнапорный бак."""
    h, e = c.h, c.e
    e.kind = "upd"
    cc = h.circ[c.module]
    rows = [Row("Объём системы", f"{f(cc.c.volume_l, 0)} л", "in") if cc.c.volume_l
            else Row("Объём системы", "—", "none"),
            Row("Поддерживаемое давление", f"{f(cc.p_static, 2)} МПа", "calc",
                f"(отметка {f(cc.c.h_top_m)} м + 5 м) · 0,00981; точность ±{f(UPD_BAND, 2)} МПа")
            if cc.p_static is not None else Row("Поддерживаемое давление", "—", "none")]
    if cc.g_exp is not None:
        rows.append(Row("Производительность, не менее", f"{f(cc.g_exp, 2)} м³/ч", "calc",
                        "прирост объёма воды при нагреве на полной мощности: G = 3,6·Q/c · Δe/Δt"))
    if cc.tank_v:
        rows.append(Row("Объём бака требуемый", f"{f(cc.tank_v, 0)} л", "calc", cc.tank_note))
        e.fill["V"] = f(cc.tank_v, 0)
        e.need["V"] = cc.tank_v
    if cc.pset:
        e.need["PSET"] = cc.pset
    e.groups.append(("Режим", rows))
    e.groups.append(("Подбор", c.pick_rows()))
    e.required = ["Объём системы", "Поддерживаемое давление"]
    e.summary = f"P {f(cc.p_static, 2)} МПа · бак {f(cc.tank_v, 0)} л"
    e.ask = ASK["upd"]


def _safety(c: Ctx) -> None:
    """Предохранительный клапан."""
    h, e, eq, module, zone = c.h, c.e, c.eq, c.module, c.zone
    e.kind = "safety"
    sc = h.circ.get(module)
    rows = c.pipe_rows()
    q_heat = sc.c.q_kw if sc else (zone.q_hx if zone else None)
    if q_heat and c.role == "hx_relief":                      # свой клапан каждого из двух аппаратов по 50 %
        q_heat /= 2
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
    rows.append(c.dn_row(dn, f"по мощности водоподогревателя {f(q_heat, 0)} кВт (СП 510.1325800, табл. 8.3)"
                         + ("; больше 1500 кВт — расчёт по ГОСТ 12.2.085-2017" if (q_heat or 0) > PSV_TABLE_MAX
                            else "")))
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
    e.groups.append(("Подбор", c.pick_rows()))
    e.required = ["Давление настройки"]
    if sc:
        e.warnings += [w for w in sc.warnings if "предохранительного" in w]
    e.summary = " · ".join(f"DN {r.value}" if r.name == "Условный проход DN" else f"Pнастр {r.value}"
                           for r in rows
                           if r.name in ("Давление настройки", "Условный проход DN") and r.value != "—")
    e.ask = ASK["safety"]


def _pressure_gauge(c: Ctx) -> None:
    """Манометр или датчик давления."""
    h, e, module, code, blk = c.h, c.e, c.module, c.code, c.ins.block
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
        scale = range_max(c.attr("DIAP"))
        if not scale:
            e.fill["DIAP"] = f"0–{f(need, 2)} МПа"
            scale = need
        top_ok, low_ok = p_max <= scale * 2 / 3 + 1e-9, p >= scale / 3 - 1e-9
        rows.append(Row("Шкала", f"0–{f(scale, 2)} МПа", "pick" if c.attr("DIAP") else "pre",
                        "наименьшая, при которой наибольшее давление ≤ 2/3 шкалы"))
        rows.append(Row("Давление в пределах 1/3…2/3 шкалы", "да" if top_ok and low_ok else "нет", "calc",
                        f"{f(scale / 3, 2)} ≤ {f(p, 2)}; {f(p_max, 2)} ≤ {f(scale * 2 / 3, 2)} МПа (ГОСТ 2405)",
                        not (top_ok and low_ok)))
        if not top_ok:
            e.warnings.append(f"Давление {f(p_max, 2)} МПа больше 2/3 шкалы 0–{f(scale, 2)}: "
                              f"возьмите 0–{f(need, 2)} МПа.")
        elif not low_ok:
            better = scale_for(p_max)
            e.warnings.append(f"Рабочее давление {f(p, 2)} МПа меньше 1/3 шкалы 0–{f(scale, 2)} МПа"
                              + (f": возьмите 0–{f(better, 2)} МПа." if better < scale else "."))
    e.groups.append(("Режим", rows))
    e.groups.append(("Подбор", c.pick_rows()))
    e.summary = rows[1].value


def _thermometer(c: Ctx) -> None:
    """Термометр или другой датчик."""
    ins, h, e, code, blk = c.ins, c.h, c.e, c.code, c.ins.block
    e.kind = "generic"
    rows = [Row("Трубопровод", code or "—")]
    if code:
        g, t, why = c.flow_here()
        rows.append(Row("Температура среды", f"{f(t, 0)} °C", "calc", why) if t is not None
                    else Row("Температура среды", "—", "none"))
        if t is not None and blk == "ITP_TERMOMETR":
            t_max = max(t, ins.meta.get("t_max") or t, h.net_design()[0] if code == "Т1" else t)
            need = next((sc for sc in SCALES_C if t_max <= 0.9 * sc), SCALES_C[-1])
            scale = range_max(c.attr("DIAP"))
            if not scale:
                e.fill["DIAP"] = f"0–{need} °C"
                scale = need
            ok = t_max <= scale * 0.9
            rows.append(Row("Шкала", f"0–{f(scale, 0)} °C", "pick" if c.attr("DIAP") else "pre",
                            "наименьшая, при которой температура ≤ 0,9 шкалы"))
            rows.append(Row("Шкала с запасом", "да" if ok else "нет", "calc", f"{f(t_max, 0)} ≤ 0,9·{f(scale, 0)}",
                            not ok))
            if not ok:
                e.warnings.append(f"Температура {f(t_max, 0)} °C близка к пределу шкалы: возьмите 0–{need} °C.")
    elif ins.attrs.get("NAIM"):
        rows.append(Row("Назначение", ins.attrs["NAIM"]))
    e.groups.append(("Режим", rows))
    e.groups.append(("Подбор", c.pick_rows()))
    e.summary = rows[1].value if len(rows) > 1 else ""


def _heat_meter(c: Ctx) -> None:
    """Тепловычислитель."""
    h, e = c.h, c.e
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
    e.groups.append(("Подбор", c.pick_rows()))
    e.summary = f"G до {f(h.g_net, 2)} т/ч"
    e.need["G"] = m3h(h.g_net, tau1)
    e.ask = ASK["meter"]


def _controller(c: Ctx) -> None:
    """Контроллер шкафа автоматики."""
    h, e = c.h, c.e
    e.kind, e.always_ask = "auto", True
    n_reg = len(h.circ) + len(h.zones)
    conn = [x.c.connection for x in h.circ.values()]    # прямое присоединение — без насоса, без ТО — без подпитки
    n_pumps = (sum(x != "direct" for x in conn) + ("independent" in conn) + len(h.zones)
               + sum(1 for z in h.zones.values() if z.booster == "itp"))
    e.groups.append(("Состав", [Row("Контуров регулирования", str(n_reg), "calc", "контуры отопления + зоны ГВС"),
                                Row("Насосных групп", str(n_pumps), "calc",
                                    "контуры, циркуляция ГВС, подпитка, повысительные ГВС в ИТП")]))
    e.groups.append(("Подбор", c.pick_rows()))
    e.summary = f"{n_reg} контуров регулирования"
    e.ask = ASK["auto"]


def _fitting(c: Ctx) -> None:
    """Прочая арматура, расходомеры, спускники."""
    ins, s, e, eq, blk, title = c.ins, c.h.s, c.e, c.eq, c.ins.block, c.title
    rows = c.pipe_rows()
    if c.code:
        g, t, _ = c.flow_here()
        if blk == "ITP_SPUSKNIK":
            pipe_dn = dn_for(g, s.v_max, t or 60)
            rows.append(c.dn_row(next((d for lim, d in DRAIN_DN if (pipe_dn or 0) <= lim), 100) if pipe_dn else None,
                               f"по DN трубопровода {pipe_dn} (таблица спускников тепловых сетей); "
                               "не меньше DN 25 при DN трубы от 32 и DN 15 при меньших (СП 510.1325800, п. 8.4.10)"))
        elif blk == "ITP_VOZDUHOOTV":
            rows.append(c.dn_row(15, "не менее DN 15 (СП 510.1325800, п. 8.4.10)"))
        else:
            v_dn = 2.0 if blk in ("ITP_RASHODOMER", "ITP_VODOSCHETCHIK") else s.v_max
            dn = dn_for(g, v_dn, t or 60)
            rows.append(c.dn_row(dn, f"по скорости воды ≤ {f(v_dn)} м/с"
                               + ("; оценка — уточнить по диапазону расходов прибора" if v_dn != s.v_max else "")))
            dn_used: float | None = num(eq.get("DN")) or dn
            if g and dn_used:
                vel = velocity(g, dn_used, t or 60)
                rows.append(Row("Скорость", f"{f(vel, 2)} м/с", "calc",
                                f"v = G/(ρ·π·d²/4), d = {f(PIPE_ID.get(int(dn_used), dn_used), 1)} мм", vel > 3))
    elif "DN" in ins.attrs:
        rows.append(c.dn_row(None, ""))
    if "PN" in ins.attrs:
        pn = c.attr("PN")
        rows.append(Row("PN", pn, "pick" if pn else "none"))
    e.groups.append(("Режим", rows))
    e.groups.append(("Подбор", c.pick_rows()))
    e.summary = " · ".join(f"DN {r.value}" if r.name == "Условный проход DN" else r.value
                           for r in rows if r.name in ("Условный проход DN", "Расход") and r.value != "—") or title
    e.required = ["Условный проход DN"] if "DN" in ins.attrs else []
    e.ask = ASK["generic"]


BLOCKS = {
    "ITP_TO_PLAST": _hx, "ITP_NASOS": _pump, "ITP_KLAPAN_REG_M": _reg_valve, "ITP_KLAPAN_3H_M": _reg_valve,
    "ITP_RDD": _rdd, "ITP_BAK_RASSH": _tank, "ITP_UPD": _upd, "ITP_KLAPAN_PRED": _safety,
    "ITP_MANOMETR": _pressure_gauge,
    "ITP_TERMOMETR": _thermometer, "ITP_DATCHIK": _thermometer, "ITP_TEPLOVYCH": _heat_meter,
    "ITP_KONTROLLER": _controller,
}


def element_calc(ins: InsertP, h: Hydro, title: str) -> ElementCalc:
    """Параметры элемента по его месту в схеме (модуль, роль, трубопровод)."""
    key = ins.meta.get("key") or ""
    module = key.split(".")[0] if key else ins.meta.get("module", "")
    role = key.split(".", 1)[1] if "." in key else ""
    eq = {**h.m.equipment_defaults.get(ins.block, {}), **h.m.equipment.get(key, {})}
    c = Ctx(ins, h, title, ElementCalc(), key, module, role, eq, _pipe_of(ins))
    pressure = ins.block == "ITP_DATCHIK" and ins.attrs.get("TAG", "").startswith("P")
    (_pressure_gauge if pressure else BLOCKS.get(ins.block, _fitting))(c)
    e = c.e
    # статус
    if c.marka and eq.get("PREDV") and not eq.get("PODTV"):     # до ответа производителя — предварительный
        e.status, e.preselected = "pre", True
    elif c.marka:
        e.status = "ok"
    elif e.always_ask or any(r.src == "none" for r in e.rows() if r.name in e.required):
        e.status = "none"
    else:
        e.status = "pre"
    return e
