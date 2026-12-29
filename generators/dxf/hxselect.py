"""Предварительный подбор разборных пластинчатых теплообменников по каталогу Ридан НН и протокол подбора.

Каталог (library/ridan_nn.json) даёт площадь пластины, наибольшую площадь аппарата и DN патрубков. Этого хватает
на проверку площади и скорости в патрубках; коэффициент теплопередачи — допущение проекта, потери давления не
считаются. Поэтому подбор всегда предварительный: позиция остаётся в опросных листах до ответа производителя.
"""
from __future__ import annotations

import json
import math
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

from .calcparams import HxCalc, f, m3h, num
from .model import CalcSettings
from .report import Docx

CATALOG = Path("library") / "ridan_nn.json"
DONE = "PODTV"           # марка подтверждена изготовителем: дата и основание
MARK = "PREDV"           # признак предварительного подбора в данных оборудования: число пластин
VERDICT = {"ok": "подходит", "area": "мала площадь", "velocity": "велика скорость", "large": "велик типоразмер"}
V_PORT_MIN = 0.3         # м/с: если в патрубках обеих сторон медленнее, аппарат заведомо велик для этих расходов (допущение)


@lru_cache(maxsize=4)
def load(root: Path) -> dict:
    return json.loads((root / CATALOG).read_text(encoding="utf-8"))


def port_velocity(g_t_h: float, t: float, dn: float) -> float:
    return m3h(g_t_h, t) / 3600 / (math.pi * (dn / 1000) ** 2 / 4)


def check(model: dict, hx: HxCalc, v_max: float) -> dict:
    """Одна модель каталога для теплообменника: пластины, скорости в патрубках, вывод."""
    need = hx.f_est or 0.0
    n = math.ceil(need / model["f"] - 1e-9)
    n_max = math.floor(model["f_max"] / model["f"] + 1e-6)
    v_heat = port_velocity(hx.g_heat_max or hx.g_heat, hx.tg1, model["dn"])
    v_cold = port_velocity(hx.g_cold, hx.th2, model["dn"])
    verdict = "area" if n > n_max else "velocity" if max(v_heat, v_cold) > v_max \
        else "large" if max(v_heat, v_cold) < V_PORT_MIN else "ok"
    return {"model": model["model"], "dn": model["dn"], "f": model["f"], "n": n, "n_max": n_max,
            "area": round(n * model["f"], 2), "fill": round(n / n_max, 3), "v_heat": round(v_heat, 2),
            "v_cold": round(v_cold, 2), "verdict": verdict, "best": False}


def select(hx: HxCalc, s: CalcSettings, catalog: dict) -> list[dict]:
    """Все модели каталога с выводом; best — первая подходящая по возрастанию DN и площади пластины."""
    if not hx.f_est:
        return []
    out = [check(m, hx, s.hx_port_v) for m in sorted(catalog["models"], key=lambda m: (m["dn"], m["f"]))]
    for x in out:
        if x["verdict"] == "ok":
            x["best"] = True
            break
    return out


def exchangers(sheet: Any, root: Path) -> list[dict]:
    """Теплообменники схемы (по одному на контур или ступень ГВС) с подбором по каталогу."""
    cat, hy, m = load(root), sheet.hydro, sheet.model
    out: list[dict] = []
    seen: set[str] = set()
    for ins in sheet.d.inserts:
        key = ins.meta.get("key") or ""
        if ins.block != "ITP_TO_PLAST" or not key or key in seen:
            continue
        seen.add(key)
        hx = hy.hx_of(key)
        if hx is None:
            continue
        row = next((r for r in sheet.spec if key in r.keys), None)
        eq = {**m.equipment_defaults.get(ins.block, {}), **m.equipment.get(key, {})}
        out.append({"key": key, "pos": row.pos if row else None, "hx": hx, "models": select(hx, m.calc, cat),
                    "marka": eq.get("MARKA", ""), "vendor": eq.get("ZAVOD", ""), "area": num(eq.get("F")),
                    "predv": eq.get(MARK, ""), "done": eq.get(DONE, "")})
    return out


def as_dict(sheet: Any, root: Path) -> dict:
    cat = load(root)
    items = []
    for x in exchangers(sheet, root):
        hx = x.pop("hx")
        items.append({**x, "title": hx.title, "count": hx.count, "q": round(hx.q, 1),
                      "f_need": round(hx.f_est, 2) if hx.f_est else None})
    return {"items": items, "source": cat["source"], "url": cat["url"], "vendor": cat["vendor"]}


# ---------------------------------------------------------------------- протокол
def write_protocol(sheet: Any, root: Path, path: Path, app_version: str) -> tuple[Path, int]:
    """Протокол предварительного подбора теплообменников в DOCX: исходные данные, расчёт площади, проверка каждой
    модели каталога и принятое решение."""
    m, s, cat = sheet.model, sheet.model.calc, load(root)
    items = exchangers(sheet, root)
    doc = Docx()
    doc.p("ПРОТОКОЛ ПОДБОРА", bold=True, center=True, size=32)
    doc.p("Разборные пластинчатые теплообменники ИТП — предварительный подбор", center=True)
    doc.p(f"{m.project.code} · {m.project.object}", center=True, bold=True)
    doc.p(f"{m.project.organization} · {m.version} · {date.today().strftime('%d.%m.%Y')} · "
          f"ИТП-Конструктор {app_version}", center=True, italic=True, size=18)

    doc.h("1. Результат")
    rows: list[list[Any]] = [["Поз.", "Назначение", "Q, кВт", "F треб., м²", "Принято", "Пластин", "F, м²", "Кол."]]
    for x in items:
        hx = x["hx"]
        rows.append([x["pos"] or "—", hx.title, f(hx.q, 0), f(hx.f_est, 2),
                     f"{x['marka']}{', ' + x['vendor'] if x['vendor'] else ''}" if x["marka"] else "не принято",
                     x["predv"] or "—", f(x["area"], 2) if x["area"] else "—", hx.count])
    doc.table(rows, [600, 2500, 800, 1000, 1800, 1200, 800, 700])

    doc.h("2. Условия подбора")
    doc.table([["Условие", "Значение", "Основание"],
               ["Каталог", cat["title"], cat["source"]],
               ["Коэффициент теплопередачи k", f"{f(s.hx_k, 0)} Вт/(м²·К)", "допущение проекта, не данные изготовителя"],
               ["Запас поверхности", f"{f(s.hx_reserve_pct, 0)} %", "настройка расчёта"],
               ["Скорость в патрубках, не более", f"{f(s.hx_port_v, 1)} м/с", "допущение проекта, не предел изготовителя"],
               ["Скорость в патрубках, не менее", f"{f(V_PORT_MIN, 1)} м/с хотя бы с одной стороны", "допущение: ниже — типоразмер завышен"],
               ["Наибольшее число пластин", "Fмакс / f", "расчёт по каталогу, без концевых пластин"]],
              [3300, 2700, 3400])
    doc.p("Потери давления и число ходов не рассчитаны: каталог не содержит гидравлических характеристик пластин. "
          "Подбор предварительный, к выпуску принимается расчёт изготовителя по опросному листу.", italic=True, size=18)

    doc.h("3. Подбор по теплообменникам")
    for i, x in enumerate(items, 1):
        hx = x["hx"]
        fm = hx.formulas
        doc.h(f"3.{i}. {hx.title}" + (f" — поз. {x['pos']}" if x["pos"] else ""), 2)
        g_heat = hx.g_heat_max or hx.g_heat
        doc.table([["Параметр", "Значение", "Как получено"],
                   ["Режим", hx.regime, ""],
                   ["Мощность одного аппарата", f"{f(hx.q, 1)} кВт",
                    f"нагрузка {f(hx.q_total, 1)} кВт, аппаратов {hx.count}"],
                   ["Греющая вода, вход / выход", f"{f(hx.tg1, 1)} / {f(hx.tg2, 1)} °C", fm.get("tau2") or fm.get("tg2", "")],
                   ["Нагреваемая вода, вход / выход", f"{f(hx.th1, 1)} / {f(hx.th2, 1)} °C", fm.get("t_mid", "")],
                   ["Расход греющей воды", f"{f(hx.g_heat, 2)} т/ч", fm.get("g_heat", "")],
                   ["Расход греющей для проверки патрубка", f"{f(g_heat, 2)} т/ч", "наибольший по режимам"],
                   ["Расход нагреваемой воды", f"{f(hx.g_cold, 2)} т/ч", fm.get("g_cold", "")],
                   ["Среднелогарифмический напор", f"{f(hx.lmtd, 2)} °C", fm.get("lmtd", "")],
                   ["Требуемая площадь", f"{f(hx.f_est, 2)} м²", fm.get("f", "")]], [3200, 1900, 4300])
        if not x["models"]:
            doc.p("Подбор невозможен: температурный напор или нагрузка не положительные.", bold=True)
            continue
        rows = [["Модель", "DN", "f, м²", "Пластин нужно / наиб.", "F, м²", "v греющей, м/с", "v нагрев., м/с", "Вывод"]]
        large = [c for c in x["models"] if c["verdict"] == "large" and c["model"] != x["marka"]]
        for c in x["models"]:
            if c in large:
                continue
            rows.append([c["model"], c["dn"], f(c["f"], 3), f"{c['n']} / {c['n_max']}", f(c["area"], 2),
                         f(c["v_heat"], 2), f(c["v_cold"], 2),
                         VERDICT[c["verdict"]] + (" — ПРИНЯТО" if c["model"] == x["marka"] else "")])
        doc.table(rows, [1100, 600, 800, 1400, 900, 1200, 1200, 2200])
        if large:
            doc.p(f"Типоразмер завышен (в патрубках обеих сторон менее {f(V_PORT_MIN, 1)} м/с): "
                  + ", ".join(c["model"] for c in large) + ".", size=18)
        sel = next((c for c in x["models"] if c["model"] == x["marka"]), None)
        if sel:
            doc.p(f"Принято: {x['marka']}, {cat['vendor']}, пластин {x['predv'] or sel['n']}, F = {f(x['area'], 2)} м², "
                  f"DN {sel['dn']}, количество {hx.count}. Вывод проверки: {VERDICT[sel['verdict']]}.", bold=True)
        elif x["marka"]:
            doc.p(f"Принято вне каталога: {x['marka']}{', ' + x['vendor'] if x['vendor'] else ''}.", bold=True)
        else:
            doc.p("Модель не принята.", bold=True)
    doc.h("4. Подписи")
    sg = m.project.signatures
    doc.table([["Должность", "Фамилия", "Подпись", "Дата"], ["Разработал", sg.get("Разраб.", ""), "", ""],
               ["Проверил", sg.get("Пров.", ""), "", ""], ["ГИП", sg.get("ГИП", ""), "", ""]], [2600, 2800, 2200, 1800])
    out = path if path.suffix.lower() == ".docx" else path.with_name(path.name + ".docx")
    doc.save(out)
    return out, len(items)
