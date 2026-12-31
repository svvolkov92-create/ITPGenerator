"""Задания смежным разделам: ЭОМ, АК, ВК, ОВ, АР/КР — из той же схемы, что чертёж и спецификация.

Содержание задания — строки с постоянными ключами: программа хранит выданные строки и после правок
показывает, что изменилось с выдачи. DOCX собирается тем же способом, что расчётная записка.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from . import heatgain, holders, roomplan
from .calcparams import G_ACC, MPA_PER_M, dn_for, f, m3h, num
from .report import Docx

KINDS = {"eom": "ЭОМ", "ak": "АК", "vk": "ВК", "ov": "ОВ", "ar": "АР, КР"}
TITLES = {"eom": "электроснабжение и электрооборудование", "ak": "автоматизация",
          "vk": "водоснабжение и канализация", "ov": "вентиляция помещения ИТП",
          "ar": "архитектурные и конструктивные решения"}

# подъёмные устройства по массе, кг (СП 510.1325800.2022, п. 7.15)
LIFT = ((150, "ручная таль"), (1000, "монорельс с ручной талью или ручной однобалочный кран"),
        (2000, "ручной однобалочный кран"), (float("inf"), "электрический однобалочный кран"))


@dataclass
class Table:
    title: str
    head: list[str]
    rows: list[tuple[str, list[str]]]                 # (ключ строки, ячейки)
    widths: list[int]
    note: str = ""
    watch: bool = True                                # сравнивать с прошлой выдачей


@dataclass
class Task:
    kind: str
    tables: list[Table] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def rows(self) -> dict[str, dict]:
        """Плоский снимок для сравнения версий: ключ → название строки и значения."""
        return {k: {"name": cells[0], "table": t.title, "cells": dict(zip(t.head[1:], cells[1:], strict=True))}
                for t in self.tables if t.watch for k, cells in t.rows}


def _groups(sheet: Any, block: str) -> list[tuple[str, list[Any]]]:
    """Элементы блока по ключу (рабочий и резервный насосы — одна строка)."""
    out: dict[str, list[Any]] = {}
    for i in sheet.d.inserts:
        if i.block == block and i.meta.get("key"):
            out.setdefault(i.meta["key"], []).append(i)
    return list(out.items())


def _pump_name(sheet: Any, key: str) -> str:
    module, _, role = key.partition(".")
    hy = sheet.hydro
    place = f"{module} · {hy.circ[module].c.name}" if module in hy.circ else \
        hy.zones[module].name if module in hy.zones else ""
    kind = {"pump": "Циркуляционные насосы", "mix_pump": "Насосы смешения", "circ_pump": "Насосы циркуляции ГВС",
            "bst_pump": "Повысительные насосы ХВС", "mu_pump": "Насосы подпитки"}.get(role, "Насосы")
    return f"{kind}: {place}" if place else kind


def pump_list(sheet: Any) -> list[dict]:
    red = {"pump": lambda h, m: h.circ[m].c.pump_redundancy, "mix_pump": lambda h, m: h.circ[m].c.pump_redundancy,
           "circ_pump": lambda h, m: h.zones[m].circ_redundancy, "bst_pump": lambda h, m: h.zones[m].booster_redundancy}
    out = []
    for key, items in _groups(sheet, "ITP_NASOS"):
        module, _, role = key.partition(".")
        r = red[role](sheet.hydro, module) if role in red else sheet.model.makeup_pump_redundancy
        reserve = 1 if r.replace(" ", "") in ("1+1", "twin") else 0
        n_tot = max(len(items), 1 + reserve)
        kw = num(items[0].attrs.get("N"))
        out.append({"key": key, "pos": items[0].attrs.get("POS", ""), "name": _pump_name(sheet, key),
                    "work": n_tot - reserve, "reserve": reserve, "kw": kw,
                    "q": items[0].attrs.get("G"), "h": items[0].attrs.get("H")})
    return out


def _eom(sheet: Any) -> Task:
    t = Task("eom")
    rows, work, inst = [], 0.0, 0.0
    missing = []
    for p in pump_list(sheet):
        kw = p["kw"]
        if kw is None:
            missing.append(p["name"])
        else:
            work += kw * p["work"]
            inst += kw * (p["work"] + p["reserve"])
        rows.append((p["key"], [p["name"], p["pos"], f"{p['work']} / {p['reserve']}", f(kw, 2),
                                "" if kw is None else "~230 В" if kw <= 1.5 else "~400 В",
                                "постоянно, АВР насосов" if p["reserve"] else "постоянно"]))
    for key, items in _groups(sheet, "ITP_UPD"):
        kw = num(items[0].attrs.get("N"))
        if kw is None:
            missing.append(f"установка поддержания давления {key.split('.')[0]}")
        else:                                                  # два насоса, работают по очереди
            work, inst = work + kw, inst + 2 * kw
        rows.append((key, [f"Установка поддержания давления: {key.split('.')[0]}", items[0].attrs.get("POS", ""),
                           "1 / 1", f(kw, 2), "~400 В", "постоянно, свой шкаф"]))
    for key, what in (("AUTO.controller", "Щит автоматики ИТП"), ("INLET.heat_calc", "Тепловычислитель узла учёта")):
        it = next((i for i in sheet.d.inserts if i.meta.get("key") == key), None)
        if it:
            rows.append((key, [what, it.attrs.get("POS", ""), "1 / 0", "—", "~230 В", "постоянно"]))
    t.tables.append(Table("Электроприёмники", ["Потребитель", "Поз.", "Раб. / рез.", "N 1 шт., кВт", "Питание",
                                               "Режим"], rows, [3300, 700, 1000, 1200, 1100, 2200],
                          "Напряжение — предварительно, до выбора насосов: до 1,5 кВт — 230 В, больше — 400 В."))
    t.tables.append(Table("Итого", ["Показатель", "Значение"], [
        ("sum.work", ["Мощность одновременно работающих насосов, кВт", f(work, 2)]),
        ("sum.inst", ["Установленная мощность насосов, кВт", f(inst, 2)])], [6500, 3000]))
    if missing:
        t.notes.append("Мощность не задана и в сумму не вошла: " + "; ".join(missing) + ".")
    t.notes += ["Предусмотреть ввод питания в щит ИТП, рабочее и аварийное освещение, ремонтное освещение и розетку "
                "~230 В, заземление и уравнивание потенциалов оборудования и трубопроводов (СП 510.1325800.2022, "
                "пп. 11.3–11.8).",
                "Категория надёжности — II; для многоквартирных, высотных и уникальных зданий — I "
                "(СП 510.1325800.2022, п. 11.2).",
                "Каждый насос — через отдельный автоматический выключатель (п. 8.3.3).",
                "Насосы отопления, вентиляции, смешения и повысительные — с частотным регулированием (п. 12.21).",
                "Предусмотреть питание двух дренажных насосов (рабочий и резервный) и вытяжной вентиляции ИТП; "
                "мощность — по разделам ВК и ОВ."]
    return t


def _ak(sheet: Any) -> Task:
    t = Task("ak")
    rows: list[tuple[str, list[str]]] = []
    tot = {"AI": 0, "AO": 0, "DI": 0, "DO": 0}

    def add(key: str, name: str, pos: str, what: str, **sig: int) -> None:
        for k, v in sig.items():
            tot[k] += v
        rows.append((key, [name, pos, what, *(str(sig[k]) if sig.get(k) else "" for k in tot)]))

    def where(module: str) -> str:
        h = sheet.hydro
        if module in h.circ:
            return f"{module} · {h.circ[module].c.name}"
        return h.zones[module].name if module in h.zones else {"INLET": "ввод", "AUTO": "наружный воздух",
                                                              "MU": "подпитка"}.get(module, module)
    for block, title in (("ITP_DATCHIK", "Датчик"), ("ITP_KLAPAN_REG_M", "Регулирующий клапан"),
                         ("ITP_KLAPAN_3H_M", "Регулирующий клапан"), ("ITP_KLAPAN_EM", "Клапан соленоидный")):
        for key, items in _groups(sheet, block):
            i = items[0]
            if i.meta.get("sig_to") != "controller":
                continue
            name = i.attrs.get("NAIM") or title
            if block == "ITP_DATCHIK":
                add(key, f"{name}: {where(i.meta['module'])}", i.attrs.get("POS", ""), "температура, сигнал в щит",
                    AI=1)
            elif block == "ITP_KLAPAN_EM":
                add(key, f"{name}: {where(i.meta['module'])}", i.attrs.get("POS", ""), "открыть / закрыть", DO=1)
            else:
                add(key, f"{name}: {where(i.meta['module'])}", i.attrs.get("POS", ""),
                    "управление 0–10 В, обратная связь", AO=1, AI=1)
    for p in pump_list(sheet):
        n = p["work"] + p["reserve"]
        add(p["key"], p["name"], p["pos"], f"{n} шт.: пуск; работа, авария; АВР" if p["reserve"]
            else f"{n} шт.: пуск; работа, авария", DO=n, DI=2 * n)
    for key, items in _groups(sheet, "ITP_UPD"):
        add(key, f"Установка поддержания давления: {where(key.split('.')[0])}", items[0].attrs.get("POS", ""),
            "работа, авария, запрос подпитки", DI=3)
    t.tables.append(Table("Точки контроля и управления", ["Оборудование", "Поз.", "Функция", "AI", "AO", "DI", "DO"],
                          rows, [3600, 700, 2800, 600, 600, 600, 600]))
    t.tables.append(Table("Итого сигналов", ["Тип", "Количество"],
                          [(f"sum.{k}", [k, str(v)]) for k, v in tot.items()], [6500, 3000]))
    t.tables.append(Table("Помещение ИТП", ["Точка контроля", "Функция"], [
        ("room.pit", ["Уровень воды в приямке", "нижний — стоп, верхний — пуск, аварийный — второй насос и сигнал"]),
        ("room.pump", ["Дренажные насосы", "работа, авария; защита от сухого хода; запрет пуска при горячей воде"]),
        ("room.t", ["Температура воздуха", f"включение вентиляции, сигнал выше {f(heatgain.T_WORK, 0)} °C"]),
        ("room.door", ["Доступ в помещение, пропажа питания", "сигнал диспетчеру"])], [3600, 5900],
        "СП 510.1325800.2022, пп. 12.3, 12.5, прил. И. В итог сигналов схемы не входят: их число — по выбранным "
        "приборам."))
    hy = sheet.hydro
    par: list[tuple[str, list[str]]] = []
    for cid, cc in hy.circ.items():
        par.append((f"set.{cid}", [f"{cid} · {cc.c.name}: график подачи", f"{f(cc.c.t_supply, 0)} °C при "
                                   f"{f(hy.t_design, 0)} °C наружного воздуха"]))
    for z in hy.zones.values():
        par.append((f"set.{z.id}", [f"{z.name}: температура горячей воды", f"{f(sheet.model.gvs.t_hot, 0)} °C"]))
    if sheet.model.tech_conditions.rdd:
        par.append(("set.rdd", ["Регулятор перепада прямого действия, уставка", f"{f(hy.rdd_set, 0)} кПа"]))
    t.tables.append(Table("Уставки", ["Параметр", "Значение"], par, [6000, 3500]))
    t.notes += ["Тепловычислитель — отдельный прибор узла учёта; объём передачи данных — по требованиям ТСО.",
                "Состав сигналов насосов уточнить после выбора марок (встроенный частотный преобразователь, шина).",
                "Датчик наружного воздуха — на северном или северо-восточном фасаде (СП 510.1325800.2022, п. 12.3).",
                "Предусмотреть переключение насосов: при аварии и по наработке; работу без постоянного персонала и "
                "ручной режим (пп. 12.1–12.3)."]
    return t


def _vk(sheet: Any) -> Task:
    m, hy = sheet.model, sheet.hydro
    t = Task("vk")
    rows: list[tuple[str, list[str]]] = []
    for z in hy.zones.values():
        tc = m.gvs.t_cold_winter
        need = z.h_required + z.losses_m if z.h_required is not None and not (z.booster == "itp") else None
        rows.append((f"{z.id}.cold", [f"{z.name}: холодная вода на приготовление", z.pipes["cold"],
                                      f(m3h(z.g_hot, tc), 2), str(dn_for(z.g_hot, m.calc.v_max, tc) or "—"),
                                      f"{f(need, 0)} м ({f(need * MPA_PER_M, 2)} МПа)" if need else
                                      "насосы в ИТП" if z.booster == "itp" else "—"]))
        rows.append((f"{z.id}.hot", [f"{z.name}: горячая вода из ИТП", z.pipes["hot"], f(m3h(z.g_hot, m.gvs.t_hot), 2),
                                     str(dn_for(z.g_hot, m.calc.v_max, m.gvs.t_hot) or "—"),
                                     f"{f(z.h_required, 0)} м" if z.h_required is not None else "—"]))
        rows.append((f"{z.id}.circ", [f"{z.name}: циркуляция в ИТП", z.pipes["circ"],
                                      f(m3h(z.g_circ, m.gvs.t_hot - 10), 2) if z.g_circ else "—",
                                      str(dn_for(z.g_circ, m.calc.v_max) or "—"), "—"]))
    if rows:
        t.tables.append(Table("Точки присоединения", ["Назначение", "Трубопровод", "Расход, м³/ч", "DN", "Напор"], rows,
                              [3900, 1500, 1300, 800, 2000]))
    vols = [c.volume_l for c in m.circuits if c.volume_l]
    pit = next((o for o in m.room.obstacles if o.pit), None) if m.room else None
    t.tables.append(Table("Водоотведение", ["Показатель", "Значение"], [
        ("drain.max", ["Наибольший объём опорожняемой системы, м³", f(max(vols) / 1000, 2) if vols else "—"]),
        ("drain.temp", ["Температура сбрасываемой воды", "не выше 40 °C — охладить до сброса"]),
        ("drain.pit", ["Дренажный приямок", f"{f(pit.l * 1000, 0)}×{f(pit.b * 1000, 0)} мм — по плану ИТП" if pit
                       else "предусмотреть, место — по плану ИТП"])], [5500, 4000]))
    t.notes += ["Расходы — наибольшие часовые по нагрузке ГВС; секундные — по расчёту раздела ВК." if rows else
                "Горячего водоснабжения в ИТП нет: холодная вода на приготовление горячей не нужна.",
                "Слив — с разрывом струи через приямок не менее 500×500 мм, глубиной не менее 800 мм, со съёмной "
                "решёткой (СП 510.1325800.2022, пп. 7.16, 10.5).",
                "Дренажных насосов — два, один резервный; материалы — на температуру сливаемой воды. Подача — на "
                "систему с наибольшим объёмом (пп. 7.16, 10.6).",
                "Сливать в приямок воду подводящих тепловых сетей нельзя (п. 7.17).",
                "Предусмотреть водоразборный кран со шлангом для промывки и уборки (п. 10.4)."]
    return t


def _ov(sheet: Any) -> Task:
    t = Task("ov")
    g, hy = heatgain.calc(sheet), sheet.hydro
    t_out = f(hy.t_design, 0)
    if g is None:
        t.notes.append("Длины трубопроводов не известны, тепловыделения не посчитаны: задайте помещение (шаг "
                       "«Помещение») или длины участков (шаг «Гидравлика»).")
    else:
        t.tables.append(Table("Тепловыделения", ["Источник", "Зима, кВт", "Лето, кВт", "Как посчитано"],
                              [(f"gain.{n}", [r.name, f(r.winter, 2), f(r.summer, 2), r.note])
                               for n, r in enumerate(g.rows, 1)]
                              + [("gain.sum", ["Всего", f(g.winter, 2), f(g.summer, 2), ""])],
                              [3300, 1200, 1200, 3800],
                              ("Летом работают ввод и ГВС, отопление отключено. " if hy.zones else
                               "Летом отопление отключено, ГВС нет: остаётся тепло ввода. ")
                              + "Воздух помещения принят "
                              f"{f(heatgain.T_WORK, 0)} °C, трубы и аппараты — в изоляции."))
        vol = sheet.plan.room.l * sheet.plan.room.b * sheet.plan.room.h if sheet.plan else None
        rows = []
        for key, name, q, dt, note in (
                ("warm", "Тёплый", g.summer, heatgain.DT_SUMMER, "наружная — параметры А, в помещении на 5 °C выше"),
                ("mild", "Переходный", g.winter, heatgain.T_WORK - heatgain.T_MILD,
                 f"наружная {f(heatgain.T_MILD, 0)} °C, в помещении {f(heatgain.T_WORK, 0)} °C"),
                ("cold", "Холодный", g.winter, heatgain.T_WORK - hy.t_design,
                 f"наружная {t_out} °C, в помещении {f(heatgain.T_WORK, 0)} °C; приток — с рециркуляцией")):
            v = g.air(q, dt)
            rows.append((f"air.{key}", [name, f(q, 2), f(dt, 0), f(v, 0), f(v / vol, 1) if vol else "—", note]))
        t.tables.append(Table("Воздухообмен на удаление теплоты",
                              ["Период", "Q, кВт", "Δt, °C", "L, м³/ч", "Крат., 1/ч", "Условия"], rows,
                              [1300, 900, 900, 1100, 1100, 4200],
                              "L = 3600·Q / (ρ·c·Δt), ρ = 1,2 кг/м³, c = 1,005 кДж/(кг·К)."))
        t.notes += g.notes
    room = sheet.plan.room if sheet.plan else None
    if room:
        t.tables.insert(0, Table("Помещение", ["Показатель", "Значение"], [
            ("room.size", ["Размеры, м", f"{f(room.l, 2)}×{f(room.b, 2)}, высота {f(room.h, 2)}"]),
            ("room.vol", ["Объём, м³", f(room.l * room.b * room.h, 1)])], [5500, 4000]))
    t.notes += ["Вентиляция — приточно-вытяжная, расчёт воздухообмена по тепловыделениям; предусмотреть рециркуляцию "
                "удаляемого воздуха (СП 510.1325800.2022, п. 10.3).",
                f"Температура в рабочей зоне: в холодный и переходный периоды не выше {f(heatgain.T_WORK, 0)} °C, "
                "летом — не выше наружной по параметрам А + 5 °C (там же).",
                "Проверить теплопоступления в смежные жилые и общественные помещения; при превышении — дополнительная "
                "изоляция ограждений (там же).",
                "Отопление ИТП не требуется, если тепловыделений достаточно; проверить режим с отключённым "
                "оборудованием (п. 10.2).",
                "Включение вентиляции — по датчику температуры воздуха; сигнал в щит автоматики ИТП.",
                "Шум вентиляторов вместе с насосами — в пределах норм смежных помещений (раздел 13)."]
    return t


def _ar(sheet: Any) -> Task:
    t = Task("ar")
    plan = sheet.plan
    if plan is None:
        t.notes.append("Помещение ИТП в программе не задано: размеры, двери и нагрузки — после компоновки "
                       "(шаг «Помещение»).")
        items = roomplan.equipment_items(sheet)
    else:
        r = plan.room
        doors = "; ".join(f"{f(d.width, 2)} м, стена {dict(N='верхняя', S='нижняя', W='левая', E='правая')[d.wall]}"
                          for d in r.doors)
        rows = [("room.size", ["Размеры в плане", f"{f(r.l, 2)}×{f(r.b, 2)} м"]),
                ("room.h", ["Высота в свету, не менее", f"{f(r.h, 2)} м"]),
                ("room.doors", ["Двери, открываются наружу", doors or "не заданы"]),
                ("room.pass", ["Высота проходов, не менее", "2,0 м (СП 510.1325800.2022, п. 7.10)"])]
        if max(r.l, r.b) > 12:
            rows.append(("room.exits", ["Выходы", "не менее двух: длина помещения больше 12 м (п. 7.10)"]))
        big = max((i for i in plan.items if i.kind not in ("inlet", "makeup", "panel")),
                  key=lambda i: min(i.l, i.b), default=None)
        if big:
            rows.append(("room.hole", ["Монтажный проём, не менее",
                                       f"{f(min(big.l, big.one) + 0.2, 2)}×{f(big.h + 0.2, 2)} м — {big.name} + 0,2 м "
                                       "(п. 7.14)"]))
        for n, o in enumerate(r.obstacles, 1):
            if o.pit:
                rows.append((f"room.pit{n}", [o.name, f"{f(o.l * 1000, 0)}×{f(o.b * 1000, 0)} мм, глубина не менее "
                                              "800 мм, со съёмной решёткой"]))
        t.tables.append(Table("Помещение", ["Показатель", "Значение"], rows, [4500, 5000]))
        items = plan.items
    rows2, total, unknown = [], 0.0, 0
    for it in items:
        mass = it.mass * it.count if it.mass else None      # масса в подборе и каталоге — одного насоса
        if mass:
            total += mass
        else:
            unknown += 1
        area = it.l * it.b
        rows2.append((it.key, [it.name, f"{it.l * 1000:.0f}×{it.b * 1000:.0f}×{it.h * 1000:.0f}"
                               + (" *" if it.guess else ""), f(mass, 0),
                               f(mass * G_ACC / 1000 / area, 1) if mass and area else "—",
                               "на стене" if it.kind == "panel" else "фундамент 100 мм" if it.kind == "pump"
                               else "пол / рама"]))
    t.tables.append(Table("Оборудование", ["Оборудование", "Габариты, мм", "Масса, кг", "Нагрузка, кПа", "Установка"],
                          rows2, [3300, 2000, 1100, 1300, 1800],
                          "* — габариты и масса до подбора, предварительные. Масса — без воды, по данным "
                          "производителя."))
    t.tables.append(Table("Итого", ["Показатель", "Значение"],
                          [("sum.mass", ["Масса оборудования с известной массой, кг", f(total, 0)]),
                           ("sum.unknown", ["Позиций без массы", str(unknown)])], [6500, 3000]))
    holds = sheet.scene["supports"] if sheet.scene else []
    if holds:
        t.tables.append(Table("Крепление трубопроводов: нагрузки", [
            "Конструкция", "Точек", "Наибольшая на точку, кН", "Всего, кН", "В среднем, кПа"],
            holders.by_structure(holds, plan.room), [3000, 1200, 2000, 1500, 1800],
            "Нагрузки нормативные: трубы с водой, изоляция, арматура; стояки отнесены к ближайшей опоре. Коэффициенты "
            "надёжности принимает раздел КР. У подвеса на двух тягах нагрузка на точку делится пополам. Масса "
            "арматуры до подбора — наибольшая по каталогам того же вида и DN, чего в каталогах нет — принята. Не "
            "учтены масса самих креплений, температурные усилия и вибрация. Трубы внутри рам узла ввода и подпитки "
            "опираются на раму."))
        t.tables.append(Table("Крепление трубопроводов: места", [
            "№", "Конструкция", "Крепление", "Труба", "X, м", "Y, м", "Отметка оси, м", "Нагрузка, кН"],
            holders.points(holds, plan.room), [600, 1800, 1900, 1400, 850, 850, 1200, 1200],
            "X и Y — от левого нижнего угла помещения на плане ИТП, отметка — от чистого пола. Места предварительные."
            + (" * — свободного места для опоры не нашлось, показана условно." if any(s["tight"] for s in holds)
               else ""), watch=False))
        t.notes.append("Предусмотреть несущую способность перекрытия, стен и пола в местах крепления трубопроводов; "
                       "перегородки, которые не держат кронштейны, указать в ответе — трубы будут закреплены иначе.")
    heavy = max(((it.mass or 0, it.name) for it in items), default=(0, ""))
    if heavy[0] > 36:
        lift = next(name for lim, name in LIFT if heavy[0] <= lim)
        t.notes.append(f"Подъём оборудования: {lift} — самый тяжёлый предмет «{heavy[1]}», {f(heavy[0], 0)} кг "
                       "(СП 510.1325800.2022, п. 7.15); допускаются инвентарные передвижные средства.")
    t.notes += ["Пол с уклоном 0,01 к приямку, гидроизоляция. Стены до 1,5 м — плитка или влагостойкая краска, выше — "
                "клеевая окраска; потолок и стены допускают влажную уборку (пп. 7.16, 7.18).",
                "Помещение не располагать смежно, под и над жилыми комнатами, палатами, классами, если уровень шума и "
                "вибрации насосов не доказан расчётом (раздел 13).",
                "Проходы труб через стены — в гильзах с зазором до изоляции не менее 100 мм и упругой заделкой; "
                "отверстия — по плану ИТП (п. 13.8)."]
    return t


BUILDERS = {"eom": _eom, "ak": _ak, "vk": _vk, "ov": _ov, "ar": _ar}


def build(sheet: Any, kinds: list[str]) -> dict[str, Task]:
    return {k: BUILDERS[k](sheet) for k in kinds if k in BUILDERS}


def diff(old: dict[str, dict], new: dict[str, dict]) -> list[dict]:
    """Что изменилось с выдачи: добавлено, убрано, новые значения."""
    out = []
    for k, r in new.items():
        o = old.get(k)
        if o is None:
            out.append({"key": k, "name": r["name"], "kind": "add", "text": "добавлено"})
            continue
        ch = [f"{c}: {o['cells'].get(c) or '—'} → {v or '—'}" for c, v in r["cells"].items()
              if c != "Поз." and (o["cells"].get(c) or "") != (v or "")]
        if ch or o["name"] != r["name"]:
            out.append({"key": k, "name": r["name"], "kind": "edit",
                        "text": "; ".join(ch) or f"было «{o['name']}»"})
    out += [{"key": k, "name": o["name"], "kind": "del", "text": "исключено"} for k, o in old.items() if k not in new]
    return out


def write(sheet: Any, task: Task, path: Path, no: int, changes: list[dict], app_version: str) -> Path:
    m = sheet.model
    d = Docx()
    d.p(f"ЗАДАНИЕ № {no}", bold=True, center=True, size=30)
    d.p(f"разделу {KINDS[task.kind]} — {TITLES[task.kind]}", center=True, bold=True)
    d.p(f"{m.project.code} · {m.project.object}", center=True)
    d.p(f"Индивидуальный тепловой пункт · {m.project.organization} · {date.today():%d.%m.%Y} · версия проекта "
        f"{m.version} · ИТП-Конструктор {app_version}", center=True, italic=True, size=18)
    if no > 1:
        d.h("Изменения с предыдущей выдачи", 2)
        if changes:
            d.table([["Что", "Изменение"]] + [[c["name"], c["text"]] for c in changes], [4000, 5500])
        else:
            d.p("Изменений нет.")
    for t in task.tables:
        d.h(t.title, 2)
        d.table([t.head] + [cells for _, cells in t.rows], t.widths)
        if t.note:
            d.p(t.note, italic=True, size=18)
    if task.notes:
        d.h("Требования и примечания", 2)
        for n, s in enumerate(task.notes, 1):
            d.p(f"{n}. {s}")
    d.p()
    sig = m.project.signatures or {}
    d.table([["Выдал", sig.get("ГИП") or sig.get("Разраб.") or "", "Принял", ""]], [1500, 3250, 1500, 3250],
            header=False)
    d.save(path)
    return path


def changed_elements(old: Any, new: Any) -> dict:
    """Различия двух листов по элементам: ключи для облаков и тексты для журнала изменений."""
    def snap(sheet: Any) -> dict[str, tuple[str, int, dict]]:
        out: dict[str, tuple[str, int, dict]] = {}
        for i in sheet.d.inserts:
            k = i.meta.get("key")
            if not k or i.block == "ITP_VYNOSKA":
                continue
            attrs = {a: v for a, v in i.attrs.items() if a not in ("POS", "KONTUR", "KOD_BD", "TAG")}
            n = out[k][1] + 1 if k in out else 1
            out[k] = (i.block, n, out[k][2] if k in out else attrs)
        return out
    a, b = snap(old), snap(new)
    man = new.man
    keys, texts = [], []
    names = {"MARKA": "марка", "KVS": "Kvs", "DP_SET": "уставка", "PSET": "настройка", "F": "F, м²", "G": "Q, м³/ч",
             "H": "H, м", "N": "N, кВт", "Q": "Q, кВт", "V": "V, л", "NAIM": "наименование", "DIAP": "шкала"}

    pos: dict[str, str] = {}
    for sheet in (old, new):              # номер — по новой схеме, у исключённых — по прежней
        pos.update({i.meta["key"]: i.attrs.get("POS", "") for i in sheet.d.inserts if i.meta.get("key")})
    places = {"INLET": "ввод", "MU": "подпитка", "AUTO": "автоматика"}

    def title(block: str, key: str = "") -> str:
        name = man.block(block).title
        if not key:
            return name
        module = key.partition(".")[0]
        zone = new.hydro.zones.get(module) or old.hydro.zones.get(module)
        where = places.get(module) or (zone.name if zone else module)
        return f"{name}{', поз. ' + pos[key] if pos.get(key) else ''} ({where})"
    for k, (block, n, attrs) in b.items():
        o = a.get(k)
        if o is None:
            keys.append(k)
            texts.append(f"{title(block, k)}: добавлено, {n} шт.")
            continue
        ch = [f"{names.get(t, t)} {o[2].get(t) or '—'} → {v or '—'}" for t, v in attrs.items() if o[2].get(t, "") != v]
        if o[0] != block:
            ch.insert(0, f"вместо «{title(o[0])}»")
        if o[1] != n:
            ch.append(f"количество {o[1]} → {n}")
        if ch:
            keys.append(k)
            texts.append(f"{title(block, k)}: " + ", ".join(ch))
    texts += [f"{title(o[0], k)}: исключено" for k, o in a.items() if k not in b]
    return {"keys": keys, "texts": texts}

