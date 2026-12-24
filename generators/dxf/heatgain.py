"""Тепловыделения в помещение ИТП и воздухообмен — для задания разделу ОВ (СП 510.1325800.2022, п. 10.3).

Трубы — по толщине изоляции и температуре воды каждого участка; насосы — потери электродвигателя; теплообменники —
по предельной температуре поверхности изоляции. Холодные трубы тепло забирают, но в запас это не вычитается.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from .calcparams import G_ACC, f, num
from .network import SPARE
from .piping import ALFA, Pipe

T_WORK = 28.0                  # рабочая зона в холодный и переходный периоды — не выше, °C (СП 510, п. 10.3)
DT_SUMMER = 5.0                # летом — не выше наружной по параметрам А + 5 °C (там же)
T_MILD = 10.0                  # наружный воздух переходного периода, °C (СП 60.13330.2020, п. 5.13)
K_SUPPORT = ((150, 1.2), (10_000, 1.15))         # опоры, фланцы, арматура (СП 61.13330.2012, табл. В.1)
T_SURF_HX = 40.0               # поверхность изоляции аппарата — предельная (СП 61.13330.2012, п. 6.7.1), °C
ALFA_FLAT = 10.0               # теплоотдача корпуса аппарата, Вт/(м²·К) (допущение)
ETA_MOTOR, ETA_PUMP = 0.80, 0.50                 # КПД электродвигателя и насоса до выбора марки (допущение)
PANEL_KW = 0.2                 # щит автоматики (допущение)
RHO_AIR, C_AIR = 1.2, 1.005


@dataclass
class Gain:
    name: str
    winter: float              # кВт
    summer: float
    note: str = ""


@dataclass
class HeatGain:
    rows: list[Gain] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def winter(self) -> float:
        return sum(r.winter for r in self.rows)

    @property
    def summer(self) -> float:
        return sum(r.summer for r in self.rows)

    @staticmethod
    def air(q_kw: float, dt: float) -> float:
        """Расход воздуха на удаление теплоты, м³/ч."""
        return 3600 * q_kw / (RHO_AIR * C_AIR * dt)


def pipe_flux(p: Pipe, t_air: float, lam: float) -> float:
    """Поток от метра трубы в воздух помещения, Вт/м, с добавкой на опоры, фланцы и арматуру."""
    t = p.run.t_max if p.run.t_max is not None else p.t
    if t is None or not p.dn or t <= t_air:
        return 0.0
    d, D = p.od / 1000, (p.od + 2 * (p.iso or 0)) / 1000
    r = math.log(D / d) / (2 * math.pi * lam) + 1 / (math.pi * D * ALFA)
    return (t - t_air) / r * next(k for lim, k in K_SUPPORT if p.dn < lim)


def _pumps(sheet: Any, out: HeatGain) -> None:
    from .tasks import pump_list
    w = s = 0.0
    guess: list[str] = []
    for p in pump_list(sheet):
        kw = p["kw"]
        if kw is None:                    # до выбора марки — по подаче и напору
            q, h = num(p["q"]), num(p["h"])
            if not q or not h:
                out.notes.append(f"{p['name']}: нет подачи или напора, тепловыделение не посчитано.")
                continue
            kw = q * h * G_ACC / 3600 / ETA_PUMP / ETA_MOTOR
            guess.append(p["name"])
        loss = kw * (1 - ETA_MOTOR) * p["work"]
        w += loss
        s += 0.0 if p["key"].split(".")[0] in sheet.hydro.circ else loss
    out.rows.append(Gain("Электродвигатели насосов", w, s, f"потери двигателя при КПД {f(ETA_MOTOR, 2)}"))
    if guess:
        out.notes.append("Мощность оценена по подаче и напору до выбора марки: " + "; ".join(guess) + ".")


def calc(sheet: Any) -> HeatGain | None:
    """None — длин труб нет: считать нечего."""
    hy, lam = sheet.hydro, sheet.model.calc.iso_lambda
    pipes = [p for p in (sheet.pipes.pipes if sheet.pipes else []) if p.length and p.run.kind != SPARE]
    if not pipes:
        return None
    out = HeatGain()
    groups: dict[str, list[float]] = {}
    for p in pipes:
        q = pipe_flux(p, T_WORK, lam) * (p.length or 0) / 1000
        heating = p.run.module in hy.circ
        name = "Трубопроводы отопления и вентиляции" if heating else \
            "Трубопроводы ГВС" if p.run.module in hy.zones else "Трубопроводы ввода и подпитки"
        g = groups.setdefault(name, [0.0, 0.0, 0.0])
        g[0] += q
        g[1] += 0.0 if heating else q
        g[2] += p.length or 0
    for name, (w, s, length) in sorted(groups.items()):
        out.rows.append(Gain(name, w, s, f"{f(length, 0)} м, по толщине изоляции и температуре каждого участка"))
    miss = [p.key for p in sheet.pipes.pipes if not p.length and p.run.kind != SPARE]
    if miss:
        out.notes.append(f"Участков без длины: {len(miss)} — их тепло не учтено.")
    from .roomplan import equipment_items
    w = s = 0.0
    n = 0
    for it in (sheet.plan.items if sheet.plan else equipment_items(sheet)):
        if it.kind != "hx":
            continue
        area = 2 * (it.l * it.h + it.b * it.h + it.l * it.b)
        q = ALFA_FLAT * area * (T_SURF_HX - T_WORK) / 1000
        n += 1
        w += q
        s += 0.0 if it.key.split(".")[0] in hy.circ else q
    if n:
        out.rows.append(Gain("Теплообменники в изоляции", w, s,
                             f"{n} шт., поверхность не горячее {f(T_SURF_HX, 0)} °C"))
    _pumps(sheet, out)
    out.rows.append(Gain("Щит автоматики", PANEL_KW, PANEL_KW, "допущение"))
    return out

