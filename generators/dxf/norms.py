"""Проверки решений по СП 510.1325800.2022 с Изменением № 1 (действует с 01.05.2026) и СанПиН 1.2.3685-21.

Сюда входит то, что зависит от исходных данных и настроек. Что схема выполняет всегда (места клапанов, фильтров,
приборов и спускников), задано шаблонами templates/modules и закреплено тестом tests/test_norms.py.
"""
from __future__ import annotations

from .calcparams import GVS_ONE_HX, HX_DP_MAX, HX_RESERVE, PSV_TABLE_MAX, TANK_MAX_M, Hydro, f
from .fixes import Check, Fix

T_HOT_MIN = 60.0               # в местах водоразбора, °C (СанПиН 1.2.3685-21); до 75 °C
T_HOT_ITP = 65.0               # после водоподогревателя — расчётная (СП 510, прил. Г, п. Г.2)
RDD_EXCESS = 200.0             # излишек перепада на вводе, при котором нужен регулятор, кПа (п. 12.3)


def checks(h: Hydro) -> list[Check]:
    out: list[Check] = []

    def warn(cid: str, title: str, text: str, *fixes: Fix, level: str = "w") -> None:
        out.append(Check(level, title, text, f"norm:{cid}", list(fixes)))
    s, m = h.s, h.m
    if (h.circ or h.zones) and s.hx_reserve_pct < HX_RESERVE:
        warn("reserve", f"Запас поверхности теплообменников {f(s.hx_reserve_pct, 0)} % меньше нормы",
             f"Нужно {f(HX_RESERVE, 0)} % по каждой системе (СП 510.1325800.2022, п. 8.2.4).",
             Fix(f"Принять запас {f(HX_RESERVE, 0)} %", "Расчётная площадь теплообменников вырастет: подбор по "
                 "каталогу нужно повторить.", {"calc": {"hx_reserve_pct": HX_RESERVE}}))
    if s.dp_hx_kpa > HX_DP_MAX:
        warn("dp", f"Потери в теплообменнике {f(s.dp_hx_kpa, 0)} кПа больше нормы",
             f"Допускается не более {f(HX_DP_MAX, 0)} кПа по каждой стороне (СП 510.1325800.2022, п. 8.2.8).",
             Fix(f"Допуск {f(HX_DP_MAX, 0)} кПа", "Требование попадёт в опросные листы.",
                 {"calc": {"dp_hx_kpa": HX_DP_MAX}}), level="e")
    for n, c in enumerate(m.circuits):
        if c.connection != "direct" and c.pump_redundancy.strip() == "1":
            warn(f"pump:{c.id}", f"Контур {c.id}: насос без резерва",
                 "Насосов — не менее двух, один резервный (СП 510.1325800.2022, п. 8.3.8).",
                 Fix("Поставить 1 рабочий и 1 резервный", "", go=f"circuits.{n}.pump"))
        if c.independent and (c.h_top_m or 0) > TANK_MAX_M:
            warn(f"tank:{c.id}", f"Контур {c.id}: высота системы больше {f(TANK_MAX_M, 0)} м",
                 f"Верхняя точка на {f(c.h_top_m, 0)} м. Мембранные баки применяют до {f(TANK_MAX_M, 0)} м, выше нужна "
                 "установка поддержания давления (СП 510.1325800.2022, п. 8.6.1). Программа её пока не подбирает.",
                 Fix("Проверить отметку верхней точки", "Или разделить систему на зоны по высоте.",
                     go=f"circuits.{n}.h"))
        if c.independent and c.hx_unit_q > PSV_TABLE_MAX:
            warn(f"psv:{c.id}", f"Контур {c.id}: предохранительный клапан — по расчёту",
                 f"Мощность теплообменника больше {f(PSV_TABLE_MAX, 0)} кВт: DN по таблице 8.3 не назначают, "
                 "нужен расчёт по ГОСТ 12.2.085-2017.")
    for z in h.zones.values():
        if z.q_hx > GVS_ONE_HX and not z.hx_redundancy.startswith("2"):
            warn(f"hx:{z.id}", f"{z.name}: одного теплообменника мало",
                 f"При нагрузке больше {f(GVS_ONE_HX / 1000, 0)} МВт в ступени нужны два параллельных по 50 % "
                 "(СП 510.1325800.2022, п. 8.2.7).")
    if m.gvs:
        t = m.gvs.t_hot
        fix = Fix(f"Принять {f(T_HOT_ITP, 0)} °C", "Расходы и площади теплообменника ГВС пересчитаются.", go="gvs.th")
        if t < T_HOT_MIN or t > 75:
            warn("gvs", f"Горячая вода {f(t, 0)} °C — вне санитарных пределов",
                 "В местах водоразбора нужно от 60 до 75 °C (СанПиН 1.2.3685-21).", fix, level="e")
        elif t < T_HOT_ITP:
            warn("gvs", f"Горячая вода {f(t, 0)} °C: нет запаса на остывание",
                 "Не ниже 60 °C нужно в точке водоразбора (СанПиН 1.2.3685-21), а по пути вода остывает. Расчётная "
                 f"температура после теплообменника — {f(T_HOT_ITP, 0)} °C (СП 510.1325800.2022, прил. Г).", fix)
    tc = m.tech_conditions
    if not tc.rdd and h.p1_max is not None and h.p2_min is not None:
        over = (h.p1_max - h.p2_min) * 1000 - h.dp_need
        if over > RDD_EXCESS:
            warn("rdd", "На вводе нужен регулятор перепада давления",
                 f"Напор больше требуемого на {f(over, 0)} кПа, предел — {f(RDD_EXCESS, 0)} кПа "
                 "(СП 510.1325800.2022, п. 12.3).",
                 Fix("Поставить РДД на обратном трубопроводе", "", {"tech_conditions": {"rdd": True,
                                                                                       "rdd_place": "return"}}))
    return out
