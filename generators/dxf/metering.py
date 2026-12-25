"""Узел учёта тепловой энергии: расходы и теплопотребление по установкам, погрешность, потери, приборы, пломбы, кабели.

Состав проекта — п. 44 Правил коммерческого учёта (постановление Правительства РФ № 1034 от 18.11.2013), формулы и
требования к приборам — Методика № 99/пр (приказ Минстроя от 17.03.2014). Документ — uute.py, чертежи — uutesheets.py.
"""
from __future__ import annotations

import calendar
import json
import math
from dataclasses import dataclass
from functools import lru_cache
from itertools import pairwise
from pathlib import Path
from typing import Any

from . import service
from .calcparams import f, m3h, num
from .fitselect import channels, load

GCAL = 0.859845e-3                     # Гкал/ч в 1 кВт
SMALL = 0.2                            # Гкал/ч: ниже — послабления пп. 34 и 39.1 Правил
MONTHS = ("Январь", "Февраль", "Март", "Апрель", "Май", "Июнь", "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь",
          "Декабрь")
YEAR = 2027                            # невисокосный год для числа суток в месяце
DT_MIN = 3.0                           # наименьшая разность температур теплосчётчика, °C (Методика, п. 115)
ARCHIVE = (1440, 183, 36)              # архив: часы, сутки, месяцы (Методика, п. 128)
CASE = (0.6, 0.25, 0.7)                # шкаф прибора учёта: ширина, глубина, высота, м (допущение)
CASE_Z = 1.0                           # низ шкафа от пола, м (допущение)
TRAY_Z = 2.2                           # высота прокладки кабеля по стенам, м (допущение)
CABLE_SPARE = 1.15                     # запас длины кабеля (допущение)


@dataclass
class Unit:
    """Теплопотребляющая установка: сетевая вода и теплота в режимах."""
    name: str
    kind: str                          # heat — отопление и вентиляция, gvs — горячая вода
    g_winter: float                    # т/ч при расчётной температуре наружного воздуха
    g_break: float                     # т/ч в точке излома
    g_summer: float
    q_winter: float                    # кВт
    q_break: float
    q_summer: float
    q_mean: float | None = None        # среднечасовая нагрузка ГВС, кВт


@dataclass
class Point:
    """Режим узла учёта: расход в подающем, температуры, допускаемая погрешность теплосчётчика."""
    name: str
    g: float                           # т/ч
    v: float                           # м³/ч
    t1: float
    t2: float
    ef: float                          # составляющие погрешности, %
    et: float
    ec: float
    ok: bool                           # разность температур не меньше DT_MIN

    @property
    def total(self) -> float:
        return self.ef + self.et + self.ec


@dataclass
class Device:
    key: str
    tag: str                           # обозначение на схеме узла учёта
    name: str
    place: str
    marka: str
    signal: str
    cores: str                         # кабель
    length: int | None = None          # м
    at: tuple[float, float, float] | None = None


@lru_cache(maxsize=2)
def _cities(root: Path) -> dict[str, dict]:
    return json.loads((root / "library" / "climate.json").read_text(encoding="utf-8"))["cities"]


def climate(root: Path, city: str) -> dict | None:
    return _cities(root).get(city)


# ---------------------------------------------------------------------- расходы и теплота
def units(sheet: Any) -> list[Unit]:
    hy, out = sheet.hydro, []
    for cc in hy.circ.values():
        p1, p2 = cc.regimes["P1"], cc.regimes.get("P2")
        out.append(Unit(cc.c.name, "heat", p1.g_net, p2.g_net if p2 else 0.0, 0.0, p1.q, p2.q if p2 else 0.0, 0.0))
    for z in hy.zones.values():
        r = {x.id: x for x in z.regimes}
        summer = r.get("summer")
        out.append(Unit(z.name, "gvs", hy.zone_flow(z, "P1"), hy.zone_flow(z, "P2"), hy.zone_flow(z, "S"), z.q_max,
                        z.q_max, summer.q if summer else 0.0, _mean(sheet.model, z)))
    return out


def _mean(m: Any, z: Any) -> float | None:
    zone2 = m.gvs.zone2 if m.gvs else None
    own = zone2 if zone2 and len(z.id) > 3 and z.id.endswith("2") else m.gvs
    return own.q_avg_kw if own else None


def load_total(sheet: Any) -> float:
    """Расчётная нагрузка узла учёта, Гкал/ч."""
    return sum(u.q_winter for u in units(sheet)) * GCAL


def season(clim: dict) -> list[int]:
    """Сутки отопления по месяцам: холодные месяцы целиком, остаток периода не выше 8 °C — в переходные."""
    size = [calendar.monthrange(YEAR, n)[1] for n in range(1, 13)]
    out = [d if t <= 0 else 0 for d, t in zip(size, clim["t"], strict=True)]
    while (left := clim["days"] - sum(out)) > 0:
        w = [max(0.0, 12 - t) ** 2 if 0 < t and out[n] < size[n] else 0.0 for n, t in enumerate(clim["t"])]
        if not any(w):
            break
        share = [min(size[n] - out[n], int(left * x / sum(w))) for n, x in enumerate(w)]
        if not any(share):                                  # осталось меньше суток на месяц — в самый холодный из них
            share[max(range(12), key=lambda n: w[n])] = 1
        out = [a + b for a, b in zip(out, share, strict=True)]
    return out


def monthly(sheet: Any, root: Path) -> list[dict] | None:
    """Суточное и месячное теплопотребление установок, Гкал (п. 44к Правил). None — нет климата города."""
    m, hy = sheet.model, sheet.hydro
    clim = climate(root, m.project.city)
    if clim is None:
        return None
    t_in, days, out = m.metering.t_in, season(clim), []
    for n, name in enumerate(MONTHS):
        size = calendar.monthrange(YEAR, n + 1)[1]
        k = max(0.0, (t_in - clim["t"][n]) / (t_in - hy.t_design))
        row: dict[str, Any] = {"month": name, "t": clim["t"][n], "days": size, "heat_days": days[n], "units": []}
        for u in units(sheet):
            if u.kind == "heat":
                day = u.q_winter * k * 24 * GCAL if days[n] else 0.0
                row["units"].append((day, day * days[n]))
            elif u.q_mean is None:
                row["units"].append((None, None))
            else:
                s = days[n] / size                           # летняя вода теплее: нагрузка меньше
                q = u.q_mean * (s + (1 - s) * _summer_share(m.gvs))
                row["units"].append((q * 24 * GCAL, q * 24 * GCAL * size))
        out.append(row)
    return out


def _summer_share(g: Any) -> float:
    return (g.t_hot - g.t_cold_summer) / (g.t_hot - g.t_cold_winter)


# ---------------------------------------------------------------------- точность
def points(sheet: Any) -> list[Point]:
    """Допускаемая погрешность теплосчётчика класса 2 в режимах (Методика, п. 115, формулы 12.2–12.5)."""
    pipes = {p.run.code: p for p in (sheet.pipes.pipes if sheet.pipes else [])
             if p.run.module == "INLET" or any(str(e.key).startswith("INLET.fe") for e in p.els)}
    top = meter_range(sheet)[1]
    out = []
    for name, r in (("Зима, расчётная температура", "P1"), ("Точка излома", "P2"), ("Лето", "S")):
        if any(c not in pipes or r not in pipes[c].flows for c in ("Т1", "Т2")):
            continue
        (g, t1), (_, t2) = pipes["Т1"].flows[r], pipes["Т2"].flows[r]
        if g <= 0:
            continue
        v, dt = m3h(g, t1), t1 - t2
        ef = min(5.0, 2 + 0.02 * top / v)
        et, ec = (0.5 + 3 * DT_MIN / dt, 0.5 + DT_MIN / dt) if dt > 0 else (math.inf, math.inf)
        out.append(Point(name, g, v, t1, t2, ef, et, ec, dt >= DT_MIN))
    return out


def meter_dn(sheet: Any) -> int | None:
    fe = next((i for i in sheet.d.inserts if i.meta.get("key") == "INLET.fe1"), None)
    return int(num(fe.attrs["DN"]) or 0) or None if fe else None


def meter_range(sheet: Any) -> tuple[float, float]:
    """Диапазон расходомера, м³/ч: паспортный, а до подбора — по настройкам."""
    dn = meter_dn(sheet)
    row = next((x for x in sheet.analysis.meter.meters if x.dn == dn), None)
    return (row.gmin, row.gmax) if row else (0.0, 0.0)


def losses(sheet: Any) -> dict | None:
    """Потери теплоты и утечка на трубах от границы балансовой принадлежности до узла учёта."""
    from .heatgain import pipe_flux
    length = sheet.model.metering.boundary_m
    if not length:
        return None
    out: dict[str, Any] = {"length": length, "rows": [], "q": 0.0}
    for code in ("Т1", "Т2"):
        p = next((x for x in sheet.pipes.pipes if any(str(e.key).startswith("INLET.fe") for e in x.els)
                  and x.run.code == code), None)
        if p is None or not p.dn:
            return None
        flux = pipe_flux(p, 5.0, sheet.model.calc.iso_lambda)
        out["rows"].append((code, p.dn, p.iso or 0, flux, flux * length / 1000 * GCAL))
        out["q"] += flux * length / 1000 * GCAL
    return out


# ---------------------------------------------------------------------- приборы
def marka(sheet: Any, key: str) -> str:
    return sheet.model.equipment.get(key, {}).get("MARKA", "")


def chosen(sheet: Any, root: Path, key: str) -> dict | None:
    """Принятая модель из каталога — с данными серии."""
    own = marka(sheet, key)
    return next(({**s, **m} for s in load(root) for m in s["models"] if own and m["model"] == own), None)


def devices(sheet: Any) -> list[Device]:
    """Приборы, которые приходят на тепловычислитель, с кабелями."""
    keys = {i.meta["key"]: i for i in sheet.d.inserts if i.meta.get("sig_to") == "heatmeter"}
    rows = [("INLET.fe1", "FE1", "Расходомер", "подающий трубопровод Т1", "импульсный", "4×0,35, экран"),
            ("INLET.fe2", "FE2", "Расходомер", "обратный трубопровод Т2", "импульсный", "4×0,35, экран"),
            ("MU.mu_meter", "FE3", "Счётчик воды", "подпитка", "импульсный", "2×0,35, экран"),
            ("INLET.te1", "TE1", "Термопреобразователь", "подающий трубопровод Т1", "Pt100, четыре провода",
             "4×0,35, экран"),
            ("INLET.te2", "TE2", "Термопреобразователь", "обратный трубопровод Т2", "Pt100, четыре провода",
             "4×0,35, экран"),
            ("INLET.pe1", "PT1", "Датчик давления", "подающий трубопровод Т1", "4–20 мА", "2×0,35, экран"),
            ("INLET.pe2", "PT2", "Датчик давления", "обратный трубопровод Т2", "4–20 мА", "2×0,35, экран")]
    at = _spots(sheet)
    box = cabinet(sheet)
    out = []
    for key, tag, name, place, sig, cores in rows:
        if key not in keys:
            continue
        p = at.get(key)
        d = Device(key, tag, name, place, marka(sheet, key), sig, cores, at=p)
        if p and box:
            d.length = math.ceil(sum(math.dist(a, b) for a, b in pairwise(cable(p, box))) * CABLE_SPARE)
        out.append(d)
    return out


def _spots(sheet: Any) -> dict[str, tuple[float, float, float]]:
    """Где приборы стоят в помещении."""
    if not sheet.scene:
        return {}
    out = {}
    for m in sheet.scene["meters"]:
        n = str(m["key"])[-1]
        out[f"INLET.fe{n}"], out[f"INLET.te{n}"], out[f"INLET.pe{n}"] = m["at"], m["te"], m["pe"]
    for t in sheet.scene["tubes"]:
        for x in t["fit"]:
            if x["key"] == "MU.mu_meter" and not t["spare"]:
                out["MU.mu_meter"] = x["at"]
    return out


Rect4 = tuple[float, float, float, float]


def cabinet(sheet: Any) -> tuple[Rect4, str] | None:
    """Место шкафа учёта на стене: ближе к узлу ввода, не за трубами и оборудованием, с местом перед дверцей."""
    if not sheet.plan or not sheet.scene or not sheet.scene["meters"]:
        return None
    from . import armature
    from .roomplan import door_zone
    room = sheet.plan.room
    tubes = [(n, t["pts"], t["od"] / 2000 + t["iso"] / 1000) for n, t in enumerate(sheet.scene["tubes"])]
    around = service.place(room, armature.site(sheet.plan, [], []).items, tubes)
    ms = [m["at"] for m in sheet.scene["meters"]]
    goal = tuple(sum(m[k] for m in ms) / len(ms) for k in (0, 1))
    w, b, h = CASE
    doors = [door_zone(room, d) for d in room.doors]
    best: tuple[float, Rect4, str] | None = None
    for wall in "WSEN":
        run = room.b if wall in "WE" else room.l
        for k in range(int((run - w) / 0.1) + 1):
            s = round(k * 0.1, 2)
            r: Rect4 = {"W": (0.0, s, b, s + w), "E": (room.l - b, s, room.l, s + w), "S": (s, 0.0, s + w, b),
                        "N": (s, room.b - b, s + w, room.b)}[wall]
            c = ((r[0] + r[2]) / 2, (r[1] + r[3]) / 2)
            step = b / 2 + 0.45
            man = {"W": (c[0] + step, c[1]), "E": (c[0] - step, c[1]), "S": (c[0], c[1] + step),
                   "N": (c[0], c[1] - step)}[wall]
            lo, hi = (r[0], r[1], CASE_Z), (r[2], r[3], CASE_Z + h)
            far = abs(c[0] - goal[0]) + abs(c[1] - goal[1])
            if best is not None and far >= best[0]:
                continue
            if any(r[0] < z[2] and r[2] > z[0] and r[1] < z[3] and r[3] > z[1] for z in doors):
                continue
            if around.clear(lo, hi, -1) and around.stand(*man) is not None:
                best = (far, r, wall)
    return (best[1], best[2]) if best else None


def cable(at: tuple[float, float, float], box: tuple[Rect4, str]) -> list[tuple[float, float, float]]:
    """Путь кабеля: вверх, вдоль осей помещения, вниз к шкафу."""
    r, wall = box
    c = ((r[0] + r[2]) / 2, (r[1] + r[3]) / 2)
    z = max(TRAY_Z, at[2])
    corner = (c[0], at[1]) if wall in "WE" else (at[0], c[1])
    return [at, (at[0], at[1], z), (*corner, z), (*c, z), (*c, CASE_Z + CASE[2])]


def seals(sheet: Any) -> list[tuple[str, str, str]]:
    """Точки пломбирования: номер, прибор, что пломбируется."""
    out = []
    what = {"FE": "фланцевые соединения, крышка электронного блока", "TE": "защитная гильза, головка датчика",
            "PT": "штуцер и кран перед датчиком, разъём"}
    for d in devices(sheet):
        text = "присоединительные гайки, импульсный выход" if d.key == "MU.mu_meter" else what[d.tag[:2]]
        out.append((d.tag, f"{d.name}, {d.place}", text))
    out.append(("ТВ", "Тепловычислитель", "крышка корпуса, доступ к настройкам, дверца шкафа"))
    out.append(("СП", "Спускники и отводы до узла учёта", "закрытое положение кранов"))
    return [(str(n), f"{tag} — {name}", text) for n, (tag, name, text) in enumerate(out, 1)]


def base(sheet: Any, root: Path) -> list[tuple[str, str, str]]:
    """Настроечная база тепловычислителя: параметр, зима, лето. Номера пунктов меню — по руководству прибора."""
    m, hy = sheet.model, sheet.hydro
    lo, hi = meter_range(sheet)
    ch = channels(sheet)
    pts = {p.name: p for p in points(sheet)}
    win, summ = pts.get("Зима, расчётная температура"), pts.get("Лето")
    t_cold = (m.gvs.t_cold_winter, m.gvs.t_cold_summer) if m.gvs else (5.0, 15.0)
    makeup = any(d.key == "MU.mu_meter" for d in devices(sheet))

    def two(a: Any, b: Any, d: int = 1) -> tuple[str, str]:
        return (f(a, d) if a is not None else "—", f(b, d) if b is not None else "—")

    out = [("Схема измерений", *["закрытая, расходомеры на Т1 и Т2" + (", счётчик подпитки" if makeup else "")] * 2),
           ("Каналы: расход / температура / давление", *[f"{ch[0]} / {ch[1]} / {ch[2]}"] * 2),
           ("Формула тепловой энергии", *["Q = M1·(h1 − h2)" + (" + Mп·(h2 − hхв)" if makeup else "")] * 2),
           ("V1, V2: цена импульса", *["по паспорту расходомера"] * 2),
           ("V1, V2: диапазон, м³/ч", *[f"{f(lo, 3)}–{f(hi, 1)}"] * 2)]
    if makeup:
        out.append(("V3 (подпитка): цена импульса", *["по паспорту счётчика"] * 2))
    out += [("t1, t2: характеристика датчиков", *["Pt100 (α = 0,00385 °C⁻¹), подобранная пара"] * 2),
            ("P1, P2: верхний предел, МПа", *[" / ".join(f(x["top"], 1) if x else "—" for x in (
                chosen(sheet, root, k) for k in ("INLET.pe1", "INLET.pe2")))] * 2),
            ("Договорной расход в подающем, т/ч", *two(win.g if win else None, summ.g if summ else None, 2)),
            ("Договорная температура t1 / t2, °C",
             *(f"{f(p.t1, 0)} / {f(p.t2, 0)}" if p else "—" for p in (win, summ))),
            ("Договорное давление P1 / P2, МПа", f"{f(hy.p1, 2)} / {f(hy.p2, 2)}",
             f"{f(m.tech_conditions.p1_summer or hy.p1, 2)} / {f(m.tech_conditions.p2_summer or hy.p2, 2)}"),
            ("Температура холодной воды, °C", *two(t_cold[0], t_cold[1], 0)),
            ("Наименьшая разность температур, °C", *[f(DT_MIN, 0)] * 2),
            ("Отчётный час и дата, часовой пояс", *["по договору теплоснабжения"] * 2)]
    return out                                                                     # type: ignore[return-value]


def remarks(sheet: Any, root: Path) -> list[str]:
    """Чего не хватает проекту узла учёта и что проверить."""
    m, out = sheet.model, []
    if not m.metering.contract:
        out.append("Не указан договор теплоснабжения (п. 44а Правил).")
    if not m.metering.boundary:
        out.append("Не указана граница балансовой принадлежности.")
    if m.metering.boundary_m is None:
        out.append("Не указана длина трубы от границы до узла учёта: потери до узла не посчитаны.")
    names = {"INLET.fe1": "расходомер", "INLET.heat_calc": "тепловычислитель", "INLET.te1": "термопреобразователи",
             "INLET.pe1": "датчики давления"}
    miss = [v for k, v in names.items() if not marka(sheet, k)]
    if miss:
        out.append("Не подобраны: " + ", ".join(miss) + " — шаг «Подбор».")
    c = chosen(sheet, root, "INLET.heat_calc")
    if c and any(a < b for a, b in zip(c["arch"], ARCHIVE, strict=True)):
        out.append(f"У {c['model']} архив короче требуемого (п. 128 Методики).")
    lo, hi = meter_range(sheet)
    if lo and hi / lo < 50:
        out.append("Диапазон расходомера Gmax/Gmin меньше 50 (п. 114 Методики).")
    for p in points(sheet):
        if not p.ok:
            out.append(f"{p.name}: разность температур {f(p.t1 - p.t2, 1)} °C меньше {f(DT_MIN, 0)} °C.")
    if not sheet.analysis.meter.ok:
        out.append(sheet.analysis.meter.text)
    if monthly(sheet, root) is None:
        out.append(f"Для города «{m.project.city or 'не указан'}» нет климатических данных: месячное потребление не "
                   "посчитано.")
    elif any(u.kind == "gvs" and u.q_mean is None for u in units(sheet)):
        out.append("Не задана среднечасовая нагрузка ГВС: её месячное потребление не посчитано.")
    if not sheet.scene:
        out.append("Не задано помещение: нет плана приборов, длин кабелей и проверки прямых участков.")
    else:
        out += [x["text"] + "." for x in sheet.scene["straight"]]
        if any(not x["sure"] for x in sheet.scene["meters"]):
            out.append("Прямые участки приняты 5 и 3 DN с запасом: сверьте с приложением к руководству расходомера.")
        if cabinet(sheet) is None:
            out.append("Для шкафа учёта нет свободного места у стены.")
    return out
