"""Задания смежным разделам: ЭОМ, АК, ВК, АР/КР — из той же схемы, что чертёж и спецификация.

Содержание задания — строки с постоянными ключами: программа хранит выданные строки и после правок
показывает, что изменилось с выдачи. DOCX собирается тем же способом, что расчётная записка.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from . import roomplan
from .calcparams import G_ACC, MPA_PER_M, dn_for, f, m3h, num
from .report import Docx

KINDS = {"eom": "ЭОМ", "ak": "АК", "vk": "ВК", "ar": "АР, КР"}
TITLES = {"eom": "электроснабжение и электрооборудование", "ak": "автоматизация",
          "vk": "водоснабжение и канализация", "ar": "архитектурные и конструктивные решения"}


@dataclass
class Table:
    title: str
    head: list[str]
    rows: list[tuple[str, list[str]]]                 # (ключ строки, ячейки)
    widths: list[int]
    note: str = ""


@dataclass
class Task:
    kind: str
    tables: list[Table] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def rows(self) -> dict[str, dict]:
        """Плоский снимок для сравнения версий: ключ → название строки и значения."""
        return {k: {"name": cells[0], "table": t.title, "cells": dict(zip(t.head[1:], cells[1:], strict=True))}
                for t in self.tables for k, cells in t.rows}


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


def _pumps(sheet: Any) -> list[dict]:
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
                    "work": n_tot - reserve, "reserve": reserve, "kw": kw})
    return out


def _eom(sheet: Any) -> Task:
    t = Task("eom")
    rows, work, inst = [], 0.0, 0.0
    missing = []
    for p in _pumps(sheet):
        kw = p["kw"]
        if kw is None:
            missing.append(p["name"])
        else:
            work += kw * p["work"]
            inst += kw * (p["work"] + p["reserve"])
        rows.append((p["key"], [p["name"], p["pos"], f"{p['work']} / {p['reserve']}", f(kw, 2),
                                "" if kw is None else "~230 В" if kw <= 1.5 else "~400 В",
                                "постоянно, АВР насосов" if p["reserve"] else "постоянно"]))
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
                "~230 В, уравнивание потенциалов оборудования и трубопроводов.",
                "Категорию надёжности электроснабжения принять по категории потребителей теплоты объекта."]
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
    for p in _pumps(sheet):
        n = p["work"] + p["reserve"]
        add(p["key"], p["name"], p["pos"], f"{n} шт.: пуск; работа, авария; АВР" if p["reserve"]
            else f"{n} шт.: пуск; работа, авария", DO=n, DI=2 * n)
    t.tables.append(Table("Точки контроля и управления", ["Оборудование", "Поз.", "Функция", "AI", "AO", "DI", "DO"],
                          rows, [3600, 700, 2800, 600, 600, 600, 600]))
    t.tables.append(Table("Итого сигналов", ["Тип", "Количество"],
                          [(f"sum.{k}", [k, str(v)]) for k, v in tot.items()], [6500, 3000]))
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
                "Состав сигналов насосов уточнить после выбора марок (встроенный частотный преобразователь, шина)."]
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
    t.tables.append(Table("Точки присоединения", ["Назначение", "Трубопровод", "Расход, м³/ч", "DN", "Напор"], rows,
                          [3900, 1500, 1300, 800, 2000]))
    vols = [c.volume_l for c in m.circuits if c.volume_l]
    pit = next((o for o in m.room.obstacles if o.pit), None) if m.room else None
    t.tables.append(Table("Водоотведение", ["Показатель", "Значение"], [
        ("drain.max", ["Наибольший объём опорожняемой системы, м³", f(max(vols) / 1000, 2) if vols else "—"]),
        ("drain.temp", ["Температура сбрасываемой воды", "не выше 40 °C — охладить до сброса"]),
        ("drain.pit", ["Дренажный приямок", f"{f(pit.l * 1000, 0)}×{f(pit.b * 1000, 0)} мм — по плану ИТП" if pit
                       else "предусмотреть, место — по плану ИТП"])], [5500, 4000]))
    t.notes += ["Расходы — наибольшие часовые по нагрузке ГВС; секундные — по расчёту раздела ВК.",
                "Предусмотреть водоразборный кран, дренажный насос с автоматическим включением по уровню или "
                "самотёчный отвод из приямка."]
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
                ("room.doors", ["Двери, открываются наружу", doors or "не заданы"])]
        for n, o in enumerate(r.obstacles, 1):
            if o.pit:
                rows.append((f"room.pit{n}", [o.name, f"{f(o.l * 1000, 0)}×{f(o.b * 1000, 0)} мм, глубина не менее "
                                              "500 мм, с решёткой"]))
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
    t.notes += ["Пол с уклоном к приямку, гидроизоляция; отделка, допускающая влажную уборку.",
                "Ограждающие конструкции — с учётом шума и вибрации насосов; отверстия для ввода тепловой сети и "
                "трубопроводов систем — по плану ИТП."]
    return t


BUILDERS = {"eom": _eom, "ak": _ak, "vk": _vk, "ar": _ar}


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

