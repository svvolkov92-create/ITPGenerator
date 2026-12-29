"""Предварительный подбор клапанов по каталогу Ридан и протокол подбора.

    регулирующие клапаны  — VFM-2R: Kvs по потерям и авторитету, кавитация с паспортным z, перепад при закрытии;
    регулятор перепада    — VFG-2R с блоком AFP-R: Kvs по наименьшему напору, настройка, кавитация;
    предохранительные     — RSV: DN по СП 510.1325800.2022, табл. 8.3, и давление настройки. Диаметра седла и
                            коэффициента расхода в открытом каталоге нет — пропускную способность подтверждает паспорт.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

from .analysis import P_ATM, CavCheck, p_sat
from .calcparams import SAFETY_DN, Hydro, Valve, f, m3h
from .report import Docx

CATALOG = Path("library") / "valves.json"
MARK = "каталог клапанов"           # признак предварительного подбора в данных оборудования
VERDICT = {"ok": "подходит", "small": "мал: велики потери", "large": "велик: мал авторитет",
           "over": "велик: регулирует у закрытия", "cav": "возможна кавитация", "close": "привод не закроет",
           "pressure": "давление выше PN", "temp": "вода горячее допустимой", "range": "настройка вне диапазона",
           "dn": "DN меньше требуемого"}
SERIES = ("valve", "valve_small", "rdd", "safety")      # разделы каталога
VALVE_SMALL = 4.0                    # потери больше заданных во столько раз — клапан мал (допущение)
RDD_LARGE = 6.0                      # Kvs больше требуемого во столько раз — регулятор велик (допущение)


@lru_cache(maxsize=4)
def load(root: Path) -> dict:
    return json.loads((root / CATALOG).read_text(encoding="utf-8"))


@dataclass
class Task:
    """Позиция схемы, для которой подбирается клапан."""
    key: str
    kind: str                       # valve | rdd | safety
    title: str
    params: list[tuple[str, str]]   # что подбираем: (параметр, значение)
    ready: bool = True
    why: str = ""                   # чего не хватает
    models: list[dict] = field(default_factory=list)


def _cav_ok(c: CavCheck | None, z: float) -> tuple[bool, float | None]:
    if c is None:
        return True, None
    allow = max(0.0, z * ((c.p1 + P_ATM) * 1000 - p_sat(c.t)))
    return c.dp <= allow + 1e-9, allow


def _best(models: list[dict], key: Any) -> list[dict]:
    good = [m for m in models if m["verdict"] == "ok"]
    if good:
        min(good, key=key)["best"] = True
    return models


def valve_models(v: Valve, hy: Hydro, cav: CavCheck | None, cat: dict) -> list[dict]:
    """Наибольший Kvs, при котором потери и авторитет не меньше заданных, — лучший: меньше шум и кавитация."""
    p1 = hy.p1_max
    close = (hy.p1_max - hy.p2_min) * 10 if hy.p1_max is not None and hy.p2_min is not None else None      # бар
    out = []
    for m in cat["models"]:
        dp = 100 * (v.q / m["kvs"]) ** 2
        auth = dp / (dp + v.rest) if dp + v.rest else 0.0
        cav_ok, allow = _cav_ok(cav, m["z"])
        verdict = "temp" if v.t > cat["t_max"] else "pressure" if p1 is not None and p1 > m["pn"] else \
            "large" if m["kvs"] > v.kv + 1e-9 else "small" if dp > VALVE_SMALL * hy.s.dp_valve_kpa else \
            "close" if close is not None and close > m["dp_max"] else "cav" if not cav_ok else "ok"
        out.append({**m, "vendor": "Ридан", "dp": round(dp, 1), "auth": round(auth, 2), "verdict": verdict,
                    "allow": round(allow) if allow is not None else None, "best": False,
                    "info": f"{cat['series']}, код {m['code']}, привод {m['drive']}, PN {f(m['pn'] * 10, 0)}, "
                            f"закрывает до {m['dp_max']} бар"})
    return _best(out, lambda m: -m["kvs"])


def block_for(dp_set: float, p1: float | None, cat: dict) -> dict | None:
    """Регулирующий блок, у которого уставка ближе всего к середине диапазона (по логарифмической шкале)."""
    fit = [b for b in cat["blocks"] if b["lo"] <= dp_set <= b["hi"] and (p1 is None or p1 <= b["pn"])]
    return min(fit, key=lambda b: abs(math.log(dp_set / math.sqrt(b["lo"] * b["hi"])))) if fit else None


def rdd_models(hy: Hydro, cav: CavCheck | None, cat: dict) -> tuple[list[dict], float | None, float | None]:
    """Регуляторы с выводом, требуемый Kv и потери на регуляторе при наименьшем напоре, кПа."""
    if hy.p1_min is None or hy.p2_max is None:
        return [], None, None
    drop = (hy.p1_min - hy.p2_max) * 1000 - hy.rdd_set
    if drop <= 0:
        return [], None, drop
    tau1, tau2 = hy.net_design()
    t = tau1 if hy.m.tech_conditions.rdd_place == "supply" else tau2 or 70.0
    kv = m3h(hy.g_net, tau1) / math.sqrt(drop / 100)
    block = block_for(hy.rdd_set, hy.p1_max, cat)
    out = []
    for m in cat["models"]:
        cav_ok, allow = _cav_ok(cav, m["z"])
        verdict = "temp" if t > cat["t_max"] else "pressure" if hy.p1_max is not None and hy.p1_max > m["pn"] else \
            "range" if block is None else "small" if m["kvs"] < kv else "over" if m["kvs"] > RDD_LARGE * kv else \
            "cav" if not cav_ok else "ok"
        name = m["model"] + (f" + AFP-R {f(block['lo'] / 100, 2)}–{f(block['hi'] / 100, 2)} бар" if block else "")
        out.append({**m, "model": name, "valve": m["model"], "vendor": "Ридан", "verdict": verdict, "best": False,
                    "allow": round(allow) if allow is not None else None, "load": round(kv / m["kvs"], 2),
                    "mass": round(m["mass"] + (block["mass"] if block else 0), 1),
                    "info": f"клапан {m['code']}" + (f", блок {block['code']}, настройка {f(block['lo'], 0)}–"
                                                     f"{f(block['hi'], 0)} кПа" if block else "")})
    return _best(out, lambda m: m["kvs"]), kv, drop


def safety_models(dn: int, pset: float, t: float, cat: dict) -> list[dict]:
    out = []
    for m in cat["models"]:
        verdict = "temp" if t > cat["t_max"] else "range" if not m["lo"] <= pset <= m["hi"] else \
            "dn" if m["dn"] < dn else "ok"
        out.append({**m, "vendor": "Ридан", "verdict": verdict, "best": False,
                    "info": f"{cat['series']}, код {m['code']}, настройка {f(m['lo'], 1)}–{f(m['hi'], 1)} МПа; "
                            "пропускную способность подтвердить по паспорту"})
    return _best(out, lambda m: m["dn"])


def tasks(sheet: Any, root: Path) -> list[Task]:
    cat, hy = load(root), sheet.hydro
    cav = {c.key: c for c in sheet.analysis.cavitation}
    names = {**{k: f"{k} · {c.c.name}" for k, c in hy.circ.items()}, **{k: z.name for k, z in hy.zones.items()}}
    out: list[Task] = []
    seen: set[str] = set()
    for ins in sheet.d.inserts:
        key = ins.meta.get("key") or ""
        module = key.split(".")[0]
        if not key or key in seen:
            continue
        ec = ins.meta.get("calc")
        if ins.block == "ITP_KLAPAN_REG_M":
            v = hy.circ[module].valve if module in hy.circ else hy.zones[module].valve if module in hy.zones else None
            if v is None:
                continue
            c = cav.get(key)
            t = Task(key, "valve", f"{names[module]}: регулирующий клапан", [
                ("Расход", f"{f(v.g, 2)} т/ч = {f(v.q, 2)} м³/ч при {f(v.t, 0)} °C"),
                ("Kv предельный", f"{f(v.kv, 2)} м³/ч: потери не менее {f(hy.s.dp_valve_kpa, 0)} кПа и авторитет не "
                                  f"менее {f(hy.s.auth_min, 2)}"),
                ("Остальной участок", f"{f(v.rest, 0)} кПа ({v.rest_note})")])
            if c:
                t.params.append(("Перепад в режиме «" + c.regime + "»", f"{f(c.dp, 0)} кПа при P1 = {f(c.p1, 2)} МПа"))
            t.models = valve_models(v, hy, c, cat["valve"])
            small = valve_models(v, hy, c, cat["valve_small"])            # муфтовые: между размерами основного ряда
            if any(m["best"] for m in t.models):
                small = [{**m, "best": False} for m in small]
            t.models += small
        elif ins.block == "ITP_RDD":
            t = Task(key, "rdd", "Ввод: регулятор перепада давления",
                     [("Расход наибольший", f"{f(hy.g_net, 2)} т/ч"), ("Уставка перепада", f"{f(hy.rdd_set, 0)} кПа")])
            t.models, kv, drop = rdd_models(hy, cav.get(key), cat["rdd"])
            if drop is not None:
                t.params.append(("Потери на регуляторе при наименьшем напоре", f"{f(drop, 0)} кПа"))
            if kv is not None:
                t.params.append(("Kv требуемый", f"{f(kv, 2)} м³/ч"))
            else:
                t.ready, t.why = False, ("наименьшего располагаемого напора не хватает на уставку" if drop is not None
                                         else "нет давлений P1, P2 в ТУ")
        elif ins.block == "ITP_KLAPAN_PRED" and ec is not None:
            pset = ec.need.get("PSET")
            dn = _norm_dn(hy, module)
            who = names.get(module, module)
            t = Task(key, "safety", f"{who}: предохранительный клапан", [])
            if pset and dn:
                q = hy.circ[module].c.q_kw if module in hy.circ else hy.zones[module].q_hx
                t.params = [("Мощность водоподогревателя", f"{f(q, 0)} кВт"),
                            ("DN, не менее", f"{dn} (СП 510.1325800.2022, табл. 8.3)"),
                            ("Давление настройки", f"{f(pset, 2)} МПа")]
                t.params += [(r.name, r.value) for r in ec.rows() if r.name.startswith(("Пропускная", "Произведение"))]
                t.models = safety_models(dn, pset, 95.0, cat["safety"])
            else:
                t.ready, t.why = False, "нет давления настройки — задайте допустимое давление системы или напор ХВС"
        else:
            continue
        seen.add(key)
        out.append(t)
    order = {"rdd": 0, "valve": 1, "safety": 2}
    return sorted(out, key=lambda t: order[t.kind])


def _norm_dn(hy: Hydro, module: str) -> int | None:
    q = hy.circ[module].c.q_kw if module in hy.circ else hy.zones[module].q_hx if module in hy.zones else None
    return next(d for lim, d in SAFETY_DN if q <= lim) if q else None


def as_dict(sheet: Any, root: Path) -> dict:
    cat, eq = load(root), sheet.model.equipment
    items = []
    for t in tasks(sheet, root):
        row = next((r for r in sheet.spec if t.key in r.keys), None)
        e = eq.get(t.key, {})
        items.append({"key": t.key, "kind": t.kind, "title": t.title, "pos": row.pos if row else None, "ready": t.ready,
                      "why": t.why, "params": t.params, "models": t.models, "marka": e.get("MARKA", ""),
                      "vendor": e.get("ZAVOD", ""), "predv": e.get("PREDV", ""), "done": e.get("PODTV", "")})
    return {"items": items, "sources": [{"name": f"Ридан {cat[k]['series']}", "source": cat[k]["source"],
                                         "url": cat[k]["url"], "count": len(cat[k]["models"])}
                                        for k in SERIES]}


def write_protocol(sheet: Any, root: Path, path: Path, app_version: str) -> tuple[Path, int]:
    m, cat, data = sheet.model, load(root), as_dict(sheet, root)
    items = data["items"]
    doc = Docx()
    doc.p("ПРОТОКОЛ ПОДБОРА", bold=True, center=True, size=32)
    doc.p("Регулирующие и предохранительные клапаны, регулятор перепада — предварительный подбор", center=True)
    doc.p(f"{m.project.code} · {m.project.object}", center=True, bold=True)
    doc.p(f"{m.project.organization} · {m.version} · {date.today().strftime('%d.%m.%Y')} · "
          f"ИТП-Конструктор {app_version}", center=True, italic=True, size=18)
    doc.h("1. Результат")
    rows: list[list[Any]] = [["Поз.", "Назначение", "Принято", "Вывод"]]
    for x in items:
        sel = next((q for q in x["models"] if q["model"] == x["marka"]), None)
        rows.append([x["pos"] or "—", x["title"], f"{x['marka']}{', ' + x['vendor'] if x['vendor'] else ''}"
                     if x["marka"] else "не принято", VERDICT[sel["verdict"]] if sel else "вне каталога" if x["marka"]
                     else x["why"]])
    doc.table(rows, [700, 3600, 3300, 1900])
    doc.h("2. Каталог и условия подбора")
    doc.table([["Серия", "Источник", "Моделей", "Вода, не выше"]]
              + [[f"Ридан {cat[k]['series']}", cat[k]["source"], len(cat[k]["models"]), f"{cat[k]['t_max']} °C"]
                 for k in SERIES], [1900, 4900, 1100, 1500])
    doc.p("Регулирующий клапан: наибольший Kvs, при котором потери и авторитет не меньше заданных; перепад в режимах "
          "не больше Δp доп = z·(P1 − Pнас) с паспортным z; привод закрывает клапан при наибольшем располагаемом "
          "напоре. Регулятор перепада: наименьший Kvs не менее требуемого Kv; блок — по уставке.")
    doc.p("Предохранительный клапан: DN — по мощности водоподогревателя (СП 510.1325800.2022, табл. 8.3). Пропускная "
          "способность по ГОСТ 24570-81 подтверждается паспортом: коэффициента расхода и диаметра седла в открытом "
          "каталоге нет.")
    doc.p("Подбор предварительный: к выпуску принимается подтверждение изготовителя.", italic=True, size=18)
    doc.h("3. Подбор по позициям")
    for i, x in enumerate(items, 1):
        doc.h(f"3.{i}. {x['title']}" + (f" — поз. {x['pos']}" if x["pos"] else ""), 2)
        if not x["ready"]:
            doc.p(f"Подбор не выполнен: {x['why']}.")
            continue
        doc.table([["Параметр", "Значение"], *[[a, b] for a, b in x["params"]]], [3600, 5900])
        near = [q for q in x["models"] if q["verdict"] == "ok" or q["model"] == x["marka"]]
        size = next((q for q in x["models"] if q["model"] == x["marka"]),
                    next((q for q in x["models"] if q["best"]), x["models"][0]))        # соседи — ближайшие по размеру

        def far(q: dict, size: dict = size) -> float:
            return abs(math.log(q.get("kvs", q["dn"]) / size.get("kvs", size["dn"])))
        others = sorted((q for q in x["models"] if q not in near), key=far)
        show = sorted(near + others[:max(0, 6 - len(near))], key=lambda q: (q["dn"], q.get("kvs", 0)))

        def mark(q: dict, x: dict = x) -> str:
            return VERDICT[q["verdict"]] + (" — ПРИНЯТО" if q["model"] == x["marka"] else "")
        if x["kind"] == "valve":
            doc.table([["Модель", "Потери, кПа", "Авторитет", "z", "Δp доп, кПа", "Вывод"]]
                      + [[q["model"], f(q["dp"], 1), f(q["auth"], 2), f(q["z"], 2), f(q["allow"], 0), mark(q)]
                         for q in show], [3000, 1100, 1100, 800, 1200, 2300])
        elif x["kind"] == "rdd":
            doc.table([["Модель", "Kv / Kvs", "z", "Δp доп, кПа", "Вывод"]]
                      + [[q["model"], f(q["load"], 2), f(q["z"], 2), f(q["allow"], 0), mark(q)] for q in show],
                      [4300, 1100, 800, 1200, 2100])
        else:
            doc.table([["Модель", "Код", "Вывод"]] + [[q["model"], q["code"], mark(q)] for q in show],
                      [3500, 2500, 3500])
        sel = next((q for q in x["models"] if q["model"] == x["marka"]), None)
        if sel:
            doc.p(f"Принято: {sel['model']}. {sel['info']}.")
    doc.h("4. Подписи")
    sg = m.project.signatures
    doc.table([["Должность", "Фамилия", "Подпись", "Дата"], ["Разработал", sg.get("Разраб.", ""), "", ""],
               ["Проверил", sg.get("Пров.", ""), "", ""], ["ГИП", sg.get("ГИП", ""), "", ""]], [2600, 2800, 2200, 1800])
    out = path if path.suffix.lower() == ".docx" else path.with_name(path.name + ".docx")
    doc.save(out)
    return out, len(items)
