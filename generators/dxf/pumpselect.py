"""Предварительный подбор насосов по каталогам CNP и Ридан и протокол подбора.

Каталог (library/pumps.json): у CNP TD есть точки характеристики Q–H — по ним находится рабочая точка. У Ридан
в открытых таблицах только номинальные подача и напор: насос принимается, если требуемая точка не правее и не
выше номинальной (характеристика убывает, значит напор в требуемой подаче не ниже номинального).
"""
from __future__ import annotations

import json
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

from .analysis import RUN_OUT, PumpCheck, curve_at, pump_check, pump_checks
from .calcparams import MPA_PER_M, Hydro, f
from .charts import chart_font, pump_chart
from .report import Docx

CATALOG = Path("library") / "pumps.json"
VERDICT = {"ok": "подходит", "vfd": "с регулированием", "chart": "проверить по графику изготовителя",
           "head": "мал напор", "flow": "мала подача", "large": "велик", "temp": "вода горячее допустимой",
           "pressure": "давление выше допустимого"}
GOOD = ("ok", "vfd")
EXCESS = 2.5             # напор больше требуемого во столько раз — насос заведомо велик (допущение)
SMALL_FLOW = 0.3         # подача меньше этой доли номинальной — насос заведомо велик (допущение)


@lru_cache(maxsize=4)
def load(root: Path) -> dict:
    return json.loads((root / CATALOG).read_text(encoding="utf-8"))


def curve_text(model: dict) -> str:
    return "; ".join(f"{f(q, 1)}:{f(h, 1)}" for q, h in model.get("pts", []))


def verdict(c: PumpCheck, model: dict, series: dict, t: float, p: float | None) -> str:
    assert c.q0 and c.h0
    if t > series["t_max"]:
        return "temp"
    if p is not None and p > series["pn"]:
        return "pressure"
    q0, h0, pts = c.q0, c.h0, model.get("pts")
    if pts:
        if q0 > pts[-1][0]:
            return "flow"
        hp = curve_at([(a, b) for a, b in pts], max(q0, pts[0][0])) or 0.0
        if hp < h0 - 1e-6:
            return "head"
    else:
        hp = model["h"]
        if q0 > model["q"] or h0 > hp:
            if q0 <= model["q"] * 1.2 and h0 <= hp * 1.2:
                return "chart"
            return "flow" if q0 > model["q"] * 1.2 else "head"
    if hp > h0 * EXCESS or q0 < model["q"] * SMALL_FLOW:
        return "large"
    if pts:
        return "ok" if c.qw is not None and c.qw <= q0 * RUN_OUT else "vfd"
    return "ok" if hp <= h0 * 1.3 and q0 >= model["q"] * 0.7 else "vfd"


def select(c: PumpCheck, catalog: dict, t: float, p: float | None) -> list[dict]:
    """Модели каталогов с выводом; best — наименьшая мощность среди подходящих у каждого изготовителя.
    Многоступенчатые насосы — только там, где циркуляционные не подходят."""
    out = []
    for s in catalog["series"]:
        for m in s["models"]:
            text = curve_text(m)
            nom = "" if text else f"{f(m['q'], 1)}:{f(m['h'], 1)}"
            r = pump_check(c.key, c.title, c.q0, c.h0, c.h_net, c.h_stat, text, nom)
            v = verdict(r, m, s, t, p)
            hp = curve_at(r.curve, c.q0) if r.curve and c.q0 else None
            info = (f"патрубки DN {m['dn']}" + (f", монтажная длина {m['len']} мм" if m.get("len") else "")
                    + f", вода до {s['t_max']} °C, до {f(s['pn'], 1)} МПа, мощность {s['power']}")
            out.append({"vendor": s["vendor"], "series": s["series"], "model": m["model"], "dn": m["dn"], "q": m["q"],
                        "h": m["h"], "n": m["n"], "power": s["power"], "mass": m.get("mass"), "len": m.get("len"),
                        "hp": round(hp, 2) if hp is not None else None, "qw": r.qw and round(r.qw, 2),
                        "hw": r.hw and round(r.hw, 2), "curve": text, "nom": nom, "info": info, "verdict": v,
                        "best": False, "hot": m.get("hot", ""),
                        "high_head": s.get("high_head", False)})
    for vendor in {x["vendor"] for x in out}:
        good = [x for x in out if x["vendor"] == vendor and x["verdict"] in GOOD]
        if good:
            min(good, key=lambda x: (x["high_head"], x["n"], x["verdict"] != "ok", x["mass"] or 0))["best"] = True
    return out


def _medium(h: Hydro, key: str) -> tuple[float, float | None]:
    """Температура воды в насосе, °C, и наибольшее давление, МПа."""
    module, _, role = key.partition(".")
    if module in h.circ:
        cc = h.circ[module]
        return cc.c.t_return, cc.p_work
    z = h.zones.get(module)
    if z and h.m.gvs:
        p = z.p_cold_max * MPA_PER_M if z.p_cold_max is not None else None
        return (h.m.gvs.t_cold_winter if role == "bst_pump" else h.m.gvs.t_hot), p
    return h.net_design()[1] or 70.0, None


def pumps(sheet: Any, root: Path) -> list[dict]:
    """Насосы схемы с подбором. Без требуемых подачи и напора подбор не строится — сказано, чего не хватает."""
    cat, hy, m = load(root), sheet.hydro, sheet.model
    checks = {c.key: c for c in pump_checks(hy)}
    out: list[dict] = []
    seen: set[str] = set()
    for ins in sheet.d.inserts:
        key = ins.meta.get("key") or ""
        if ins.block != "ITP_NASOS" or not key or key in seen:
            continue
        seen.add(key)
        row = next((r for r in sheet.spec if key in r.keys), None)
        eq = {**m.equipment_defaults.get(ins.block, {}), **m.equipment.get(key, {})}
        c = checks.get(key)
        ready = c is not None and bool(c.q0) and bool(c.h0) and c.h_net is not None
        t, p = _medium(hy, key)
        names = {"circ_pump": "Насосы циркуляции ГВС", "mu_pump": "Насосы подпитки"}
        module, _, role = key.partition(".")
        zone = hy.zones.get(module)
        name = names.get(role, "Насос") + (f", {zone.name}" if zone and len(hy.zones) > 1 else "")
        out.append({"key": key, "pos": row.pos if row else None, "check": c, "ready": ready, "t": t, "p": p,
                    "title": c.title if c else name,
                    "models": select(c, cat, t, p) if ready and c else [], "marka": eq.get("MARKA", ""),
                    "vendor": eq.get("ZAVOD", ""), "predv": eq.get("PREDV", ""), "done": eq.get("PODTV", "")})
    return out


def as_dict(sheet: Any, root: Path) -> dict:
    items = []
    for x in pumps(sheet, root):
        c = x.pop("check")
        items.append({**x, "q": c.q0 if c else None, "h": c.h0 if c else None})
    return {"items": items, "sources": [{"name": f"{s['vendor']} {s['series']}", "source": s["source"], "url": s["url"],
                                         "count": len(s["models"])} for s in load(root)["series"]]}


# ---------------------------------------------------------------------- протокол
def write_protocol(sheet: Any, root: Path, path: Path, app_version: str) -> tuple[Path, int]:
    m, cat = sheet.model, load(root)
    items = pumps(sheet, root)
    font = chart_font(sheet.man.font_path)
    checks = {c.key: c for c in sheet.analysis.pumps}
    doc = Docx()
    doc.p("ПРОТОКОЛ ПОДБОРА", bold=True, center=True, size=32)
    doc.p("Насосы ИТП — предварительный подбор", center=True)
    doc.p(f"{m.project.code} · {m.project.object}", center=True, bold=True)
    doc.p(f"{m.project.organization} · {m.version} · {date.today().strftime('%d.%m.%Y')} · "
          f"ИТП-Конструктор {app_version}", center=True, italic=True, size=18)
    doc.h("1. Результат")
    rows: list[list[Any]] = [["Поз.", "Назначение", "Q, м³/ч", "H, м", "Принято", "Вывод"]]
    for x in items:
        c, sel = x["check"], next((q for q in x["models"] if q["model"] == x["marka"]), None)
        rows.append([x["pos"] or "—", x["title"], f(c.q0, 2) if c else "—", f(c.h0, 1) if c else "—",
                     f"{x['marka']}{', ' + x['vendor'] if x['vendor'] else ''}" if x["marka"] else "не принято",
                     VERDICT[sel["verdict"]] if sel else "вне каталога" if x["marka"]
                     else "" if x["ready"] else "нет требуемых подачи и напора"])
    doc.table(rows, [600, 3000, 900, 800, 2200, 1900])
    doc.h("2. Условия подбора")
    doc.table([["Каталог", "Источник", "Моделей", "Вода, не выше", "Давление, не выше"]]
              + [[f"{s['vendor']} {s['series']}", s["source"], len(s["models"]), f"{s['t_max']} °C",
                  f"{f(s['pn'], 1)} МПа"]
                 for s in cat["series"]], [1300, 4000, 1100, 1500, 1500])
    doc.p("CNP TD — по точкам характеристики Q–H из каталога. Ридан — по номинальной точке: насос принимается, если "
          "требуемые подача и напор не больше номинальных; рабочая точка — по графику изготовителя. "
          "«С регулированием» — напор заметно больше требуемого: частотный преобразователь, скорость или балансировка.")
    if sheet.model.gvs:
        doc.p("Для ГВС — исполнение с корпусом из нержавеющей стали, бронзы или латуни; масса и марка в каталоге — для "
              "чугунного корпуса.")
    doc.p("Подбор предварительный: к выпуску принимается подтверждение изготовителя (опросный лист). Предпочтение — "
          "наименьшая мощность. Кавитационный запас (NPSH) не проверяется.", italic=True, size=18)
    doc.h("3. Подбор по насосам")
    for i, x in enumerate(items, 1):
        c = x["check"]
        doc.h(f"3.{i}. {x['title']}" + (f" — поз. {x['pos']}" if x["pos"] else ""), 2)
        if not x["ready"] or c is None:
            doc.p("Подбор не выполнен: нет требуемых подачи или напора. Введите их в подборе позиции.")
            continue
        doc.table([["Параметр", "Значение"], ["Требуемая подача", f"{f(c.q0, 2)} м³/ч"],
                   ["Требуемый напор с запасом", f"{f(c.h0, 1)} м"], ["Потери сети без запаса", f"{f(c.h_net, 1)} м"],
                   ["Температура воды", f"{f(x['t'], 0)} °C"],
                   ["Рабочее давление", f"{f(x['p'], 2)} МПа" if x["p"] is not None else "нет данных"]], [4700, 4700])
        good = sorted((q for q in x["models"] if q["verdict"] in (*GOOD, "chart") or q["model"] == x["marka"]),
                      key=lambda q: (q["n"], q["model"]))[:14]
        rows = [["Модель", "Изготовитель", "DN", "Qном / Hном", "Рабочая точка", "N, кВт", "Масса, кг", "Вывод"]]
        for q in good:
            rows.append([q["model"], q["vendor"], q["dn"], f"{f(q['q'], 1)} / {f(q['h'], 1)}",
                         f"{f(q['qw'], 1)} / {f(q['hw'], 1)}" if q["qw"] else "—", f"{f(q['n'], 2)} ({q['power']})",
                         f(q["mass"], 0), VERDICT[q["verdict"]] + (" — ПРИНЯТО" if q["model"] == x["marka"] else "")])
        if good:
            doc.table(rows, [1400, 1300, 500, 1200, 1200, 1000, 800, 2000])
        else:
            doc.p("В каталогах нет подходящей модели.", bold=True)
        ck = checks.get(x["key"])
        if ck and (ck.curve or ck.nominal) and font:
            ch = pump_chart(ck)
            if ch:
                doc.image(ch.png(font), ch.w, ch.h, x["title"])
            doc.p(f"{x['marka'] or 'Насос'}. {ck.text}")
    doc.h("4. Подписи")
    sg = m.project.signatures
    doc.table([["Должность", "Фамилия", "Подпись", "Дата"], ["Разработал", sg.get("Разраб.", ""), "", ""],
               ["Проверил", sg.get("Пров.", ""), "", ""], ["ГИП", sg.get("ГИП", ""), "", ""]], [2600, 2800, 2200, 1800])
    out = path if path.suffix.lower() == ".docx" else path.with_name(path.name + ".docx")
    doc.save(out)
    return out, len(items)
