"""Подбор арматуры, приборов учёта, КИП и баков по каталогам российских изготовителей и протокол подбора.

    арматура, фильтры, грязевики, вставки — DN позиции, температура и давление среды;
    расходомеры узла учёта — диапазон расходов по режимам, скорость не выше спокойной;
    счётчики воды — расход между переходным и номинальным;
    манометры и термометры — шкала из расчёта; баки — объём и давление настройки контура.

Подбирается строка спецификации целиком: у одинаковых изделий одна марка. Паспортный Kvs арматуры заменяет в
гидравлике справочное сопротивление, диапазон расходомера — допущение из настроек.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

from .calcparams import Hydro, f, m3h, num, range_max
from .report import Docx

CATALOG, TANKS = Path("library") / "fittings.json", Path("library") / "tanks.json"
GROUPS = {"ITP_BAK_RASSH": "tank", "ITP_RASHODOMER": "meter", "ITP_VODOSCHETCHIK": "water", "ITP_KRAN_SHAR": "ball",
          "ITP_SPUSKNIK": "ball", "ITP_ZADVIZHKA": "gate", "ITP_KLAPAN_OBR": "check", "ITP_FILTR": "filter",
          "ITP_GRYAZEVIK": "mud", "ITP_VSTAVKA": "flex", "ITP_MANOMETR": "mano", "ITP_TERMOMETR": "thermo"}
METERING = {"INLET.heat_calc": "calc", "INLET.te1": "rtd", "INLET.te2": "rtd", "INLET.pe1": "press",
            "INLET.pe2": "press"}        # приборы узла учёта: их блоки на схеме общие с автоматикой, поэтому — по ключу
TITLES = {"tank": "Расширительные баки", "meter": "Расходомеры узла учёта", "calc": "Тепловычислитель",
          "rtd": "Термопреобразователи узла учёта", "press": "Датчики давления узла учёта", "water": "Счётчики воды",
          "ball": "Краны шаровые", "gate": "Задвижки", "check": "Обратные клапаны", "filter": "Фильтры",
          "mud": "Грязевики", "flex": "Гибкие вставки", "mano": "Манометры", "thermo": "Термометры"}
VERDICT = {"ok": "подходит", "dn": "другой DN", "temp": "вода горячее допустимой",
           "pressure": "давление выше допустимого",
           "range": "не покрывает расходы режимов", "small": "мал", "few": "мало входов", "scale": "нет такой шкалы"}
CALM = 3.0                     # м/с: выше потери в расходомере заметны (то же правило, что в analysis.meter_check)


@dataclass
class Need:
    """Что требуется от изделия — наибольшее по всем элементам строки спецификации."""
    dn: int | None = None
    t: float | None = None
    p: float | None = None                          # МПа
    q: tuple[float, float] | None = None            # м³/ч: наименьший и наибольший расход
    scales: tuple[float, ...] = ()
    ch: tuple[int, int, int] = (0, 0, 0)            # входы тепловычислителя: расход, температура, давление
    volume: float | None = None
    params: list[tuple[str, str]] = field(default_factory=list)
    why: str = ""                                   # чего не хватает для подбора


@lru_cache(maxsize=4)
def load(root: Path) -> list[dict]:
    """Все серии одним списком; у баков группа tank."""
    fit = json.loads((root / CATALOG).read_text(encoding="utf-8"))["series"]
    tanks = json.loads((root / TANKS).read_text(encoding="utf-8"))["series"]
    return [*({"group": "tank", "join": "", **s} for s in tanks), *fit]


def _need(sheet: Any, rows: list[Any], inserts: list[Any], group: str) -> Need:
    hy: Hydro = sheet.hydro
    n = Need(dn=max((int(d) for i in inserts if (d := num(i.attrs.get("DN")))), default=None))
    ts, ps, qs = [], [], []
    for i in inserts:
        module, code = i.meta.get("module", ""), i.meta.get("pipe") or i.meta.get("tap_on")
        flow = i.meta.get("flow")
        t = i.meta.get("t_max") or (flow[1] if flow else None)
        if code == "Т1":
            t = max(t or 0, hy.net_design()[0])
        if t is not None:
            ts.append(t)
        if code:
            p = hy.pressure(module, code)[1]
            if p is not None:
                ps.append(p)
        if flow:
            qs.append(m3h(flow[0], flow[1] or 60))
    n.t, n.p = max(ts, default=None), max(ps, default=None)
    if group == "tank":
        cc = hy.circ.get(str(rows[0].rep_key or rows[0].keys[0]).split(".")[0])
        n.volume, n.p, n.t = (cc.tank_v, cc.pset, cc.c.t_return) if cc else (None, None, None)
        n.why = "" if n.volume and n.p else "нужны объём системы, отметка и давление настройки"
        if not n.why:
            n.params = [("Объём", f"не менее {f(n.volume, 0)} л"), ("Давление настройки", f"{f(n.p, 2)} МПа")]
        return n
    if group == "calc":
        n.t = n.p = None
        n.ch = channels(sheet)
        n.params = [("Входы", f"расход {n.ch[0]}, температура {n.ch[1]}, давление {n.ch[2]}")]
        return n
    if group == "meter":
        flows = [q for _, q in sheet.analysis.meter.flows]
        n.q = (min(flows), max(flows))
        n.params.append(("Расходы по режимам", f"{f(n.q[0], 2)}…{f(n.q[1], 2)} м³/ч"))
    elif group == "water":
        n.q = (min(qs), max(qs)) if qs else None
        n.why = "" if n.q else "нет расхода"
        if n.q:
            n.params.append(("Расход", f"{f(n.q[1], 2)} м³/ч"))
    elif group in ("rtd", "press"):
        n.why = "" if (n.t if group == "rtd" else n.p) is not None else "нет температуры или давления ввода"
    elif group in ("mano", "thermo"):
        n.scales = tuple(sorted({x for i in inserts if (x := range_max(i.attrs.get("DIAP", "")))}))
        n.why = "" if n.scales else "нет шкалы: не хватает давления или температуры"
        if n.scales:
            unit = "МПа" if group == "mano" else "°C"
            n.params.append(("Шкалы", ", ".join(f"0–{f(x, 2)}" for x in n.scales) + f" {unit}"))
    else:
        n.why = "" if n.dn else "нет DN"
        if n.dn:
            n.params.append(("DN", str(n.dn)))
    if n.t is not None:
        n.params.append(("Температура", f"до {f(n.t, 0)} °C"))
    if n.p is not None:
        n.params.append(("Давление", f"до {f(n.p, 2)} МПа"))
    return n


def channels(sheet: Any) -> tuple[int, int, int]:
    """Сколько приборов приходит на тепловычислитель: расход (со счётчиком подпитки), температура, давление."""
    keys = {i.meta["key"] for i in sheet.d.inserts if i.meta.get("sig_to") == "heatmeter"}
    groups = [METERING.get(k) for k in keys]
    return groups.count(None), groups.count("rtd"), groups.count("press")


def _limit(s: dict, m: dict, t: float | None) -> float | None:
    """Допустимое давление с учётом температуры, МПа: между точками паспорта — по прямой."""
    pn, pt = m.get("pn"), s.get("pt")
    if not pt or t is None or t <= pt[0][0]:
        return pn
    for (t0, p0), (t1, p1) in zip(pt, pt[1:], strict=False):
        if t <= t1:
            return p0 + (p1 - p0) * (t - t0) / (t1 - t0)
    return pt[-1][1]


def _verdict(s: dict, m: dict, n: Need, group: str) -> str:
    t_max = m.get("t", s["t_max"])
    if group in ("mano", "thermo"):
        if any(min(abs(x - y) for y in m["scales"]) > 1e-6 for x in n.scales):
            return "scale"
    elif group == "calc":
        return "ok" if all(a >= b for a, b in zip(m["ch"], n.ch, strict=True)) else "few"
    elif group == "press":
        return "ok" if n.p is not None and n.p <= m["top"] + 1e-9 else "scale"
    elif group == "rtd":
        pass
    elif group == "tank":
        if n.volume is None or m["v"] < n.volume - 1e-6:
            return "small"
    elif group == "meter":
        if n.q is None or m["qmin"] > n.q[0] + 1e-9 or n.q[1] > m["qmax"] + 1e-9:
            return "range"
    elif group == "water":
        if n.q is None or m["qmin"] > n.q[1] + 1e-9 or n.q[1] > m.get("qn", m["qmax"]) + 1e-9:
            return "range"
    elif m["dn"] != n.dn:
        return "dn"
    if n.t is not None and t_max is not None and n.t > t_max + 1e-9:
        return "temp"
    top = _limit(s, m, n.t)
    return "pressure" if n.p is not None and top is not None and n.p > top + 1e-9 else "ok"


def _info(s: dict, m: dict, group: str) -> str:
    if group == "calc":
        return (f"Тепловычислитель: входов расхода {m['ch'][0]}, температуры {m['ch'][1]}, давления {m['ch'][2]}; "
                f"{s['power']}; {s['links']}; корпус {s['gab']} мм")
    out = [s["title"]]
    if s.get("join"):
        out.append(s["join"])
    if m.get("code"):
        out.append(f"код {m['code']}")
    if m.get("pn"):
        out.append(f"PN {f(m['pn'] * 10, 0)}")
    if group == "press":
        return ", ".join([*out, f"0–{f(m['top'], 1)} МПа"])
    if group == "rtd":
        out.append(f"наименьшая разность температур {m['dt']} °C")
    t_max = m.get("t", s["t_max"])
    out.append(f"до {f(t_max, 0)} °C" if t_max is not None else "температуру подтвердить у изготовителя")
    if m.get("len"):
        out.append(f"длина {m['len']} мм")
    if group in ("meter", "water"):
        out.append(f"диапазон {f(m['qmin'], 3)}–{f(m['qmax'], 1)} м³/ч")
    return ", ".join(out)


def _rank(m: dict, n: Need, group: str) -> tuple:
    """Меньше — лучше: у расходомера — спокойная скорость, затем меньший DN и более простой класс."""
    if group == "tank":
        return (m["v"],)
    if group in ("calc", "press"):
        return (sum(m["ch"]) if group == "calc" else m["top"],)
    if group == "rtd":
        return (-m["cls"],)
    if group == "meter" and n.q:
        v = n.q[1] / (3.14159 * (m["dn"] / 1000) ** 2 / 4 * 3600)
        return (0, m["dn"], -m["qmin"]) if v <= CALM else (1, -m["dn"], -m["qmin"])
    if group == "water":
        return (m["dn"],)
    return (m.get("pn", 0), m.get("mass", 0))


def models(catalog: list[dict], n: Need, group: str) -> list[dict]:
    """Модели группы с выводом. best — лучшая у каждого изготовителя."""
    out: list[dict] = []
    for s in sorted(catalog, key=lambda x: x["group"] != group):
        also = s.get("also", {}).get(group)          # расходомер, который годится и счётчиком подпитки: до какого DN
        if s["group"] != group and also is None:
            continue
        rows = [{**m, "vendor": s["vendor"], "series": s["series"], "verdict": _verdict(s, m, n, group), "best": False,
                 "info": _info(s, m, group)} for m in s["models"] if also is None or m["dn"] <= also]
        good = [m for m in rows if m["verdict"] == "ok"]
        if good and not any(x["best"] and x["vendor"] == s["vendor"] for x in out):
            min(good, key=lambda m: _rank(m, n, group))["best"] = True
        out += rows
    top = [m for m in out if m["best"]]
    if top:                                          # рекомендация одна: первый изготовитель, у баков — меньший объём
        (min(top, key=lambda m: m["v"]) if group == "tank" else top[0])["rec"] = True
    return out


def reason(ms: list[dict], group: str) -> str:
    """Почему подходящей модели нет."""
    near = [m for m in ms if m["verdict"] not in ("dn", "scale")]
    if near:
        return "; ".join(dict.fromkeys(VERDICT[m["verdict"]] for m in near))
    if group in ("mano", "thermo", "press"):
        return "нет такой шкалы"
    return "в каталоге DN " + ", ".join(map(str, sorted({m["dn"] for m in ms if "dn" in m})))


def _rows(sheet: Any) -> list[tuple[str, list[Any], list[str]]]:
    """Что подбирается вместе: (группа, строки спецификации, ключи элементов). Один ключ бывает у двух элементов
    разного DN (ветви подпитки) — тогда марка одна, по большему DN; приборы со шкалами — все одной маркой."""
    size: dict[str, int] = {}
    for i in sheet.d.inserts:
        k = i.meta.get("key")
        if k and (i.block in GROUPS or k in METERING):
            size[k] = max(size.get(k, 0), int(num(i.attrs.get("DN")) or 0))
    out: list[tuple[str, list[Any], list[str]]] = []
    for r in sheet.spec:
        group = GROUPS.get(r.block)
        keys = sorted({k for k in r.keys if k})
        if not group and any(k in METERING for k in keys):
            keys = [k for k in keys if k in METERING]
            out.append((METERING[keys[0]], [r], keys))
            continue
        if not group or not keys or (group == "meter" and not all(k.startswith("INLET.") for k in keys)):
            continue
        if group in ("mano", "thermo"):
            same = next((x for x in out if x[0] == group), None)
            if same:
                same[1].append(r)
                same[2].extend(k for k in keys if k not in same[2])
                continue
        else:
            dn = max((int(num(i.attrs.get("DN")) or 0) for i in sheet.d.inserts if i.attrs.get("POS") == str(r.pos)),
                     default=0)
            keys = [k for k in keys if size.get(k, 0) == dn]
        if keys:
            out.append((group, [r], keys))
    return out


def items(sheet: Any, root: Path) -> list[dict]:
    cat, out = load(root), []
    order = list(TITLES)
    for group, rows, keys in _rows(sheet):
        r, has = rows[0], set(keys)
        inserts = [i for i in sheet.d.inserts if (i.block in GROUPS or i.meta.get("key") in METERING)
                   and i.meta.get("key") in has]
        n = _need(sheet, rows, inserts, group)
        mixed = sorted({i.meta["key"] for i in inserts if n.dn and num(i.attrs.get("DN")) not in (None, n.dn)})
        if mixed:
            n.params.append(("DN меньше у части ветвей", "марка общая, станет " + str(n.dn)))
        ms = [] if n.why else models(cat, n, group)
        eq = sheet.model.equipment.get(keys[0], {})
        ok = [m for m in ms if m["verdict"] == "ok"]
        cur = next((m for m in ms if m["model"] == r.marka), None)
        show = ok if cur is None or cur in ok else [cur, *ok]
        stale = VERDICT[cur["verdict"]] if cur and cur["verdict"] != "ok" else ""
        out.append({"key": keys[0], "keys": keys, "group": group, "pos": ", ".join(str(x.pos) for x in rows),
                    "title": r.name if len(rows) == 1 else TITLES[group],
                    "qty": len(keys) if group in METERING.values() else sum(x.qty for x in rows),
                    "set_dn": n.dn if group in ("meter", "water") or mixed else None, "dn_keys": mixed,
                    "ready": not n.why, "why": n.why, "params": n.params, "models": show,
                    "none": "" if ok or n.why else reason(ms, group), "marka": r.marka, "vendor": r.vendor,
                    "cat": bool(eq.get("CAT")), "stale": stale})
    return sorted(out, key=lambda x: order.index(x["group"]))


def as_dict(sheet: Any, root: Path) -> dict:
    vendors: dict[str, list[str]] = {}
    for s in load(root):
        v = vendors.setdefault(s["group"], [])
        if s["vendor"] not in v:
            v.append(s["vendor"])
    return {"items": items(sheet, root), "groups": TITLES, "vendors": vendors,
            "sources": [{"name": f"{s['vendor']} {s['series']}", "source": s["source"], "url": s["url"],
                         "count": len(s["models"])} for s in load(root)]}


# ---------------------------------------------------------------------- протокол
def write_protocol(sheet: Any, root: Path, path: Path, app_version: str) -> tuple[Path, int]:
    m, data = sheet.model, as_dict(sheet, root)
    doc = Docx()
    doc.p("ПРОТОКОЛ ПОДБОРА", bold=True, center=True, size=32)
    doc.p("Арматура, приборы учёта, контрольно-измерительные приборы и баки", center=True)
    doc.p(f"{m.project.code} · {m.project.object}", center=True, bold=True)
    doc.p(f"{m.project.organization} · {m.version} · {date.today().strftime('%d.%m.%Y')} · "
          f"ИТП-Конструктор {app_version}", center=True, italic=True, size=18)
    doc.h("1. Результат")
    for g, title in TITLES.items():
        rows = [x for x in data["items"] if x["group"] == g]
        if not rows:
            continue
        doc.h(title, 2)
        table: list[list[Any]] = [["Поз.", "Кол.", "Требуется", "Принято", "Вывод"]]
        for x in rows:
            cur = next((q for q in x["models"] if q["model"] == x["marka"]), None)
            verdict = VERDICT[cur["verdict"]] if cur else "вне каталога" if x["marka"] else x["why"] or x["none"] \
                or "не принято"
            table.append([x["pos"], x["qty"], "; ".join(f"{a}: {b}" for a, b in x["params"]) or "—",
                          f"{x['marka']}{', ' + x['vendor'] if x['vendor'] else ''}" if x["marka"] else "—", verdict])
        doc.table(table, [700, 600, 3400, 3100, 1700])
    doc.h("2. Правила подбора")
    for text in ("Арматура, фильтры, грязевики, вставки: DN позиции; наибольшие температура и давление среды не выше "
                 "допустимых для изделия, с учётом снижения давления при нагреве, если оно есть в каталоге.",
                 "Расходомеры: диапазон прибора покрывает расходы всех режимов — от летней ночи до зимнего максимума; "
                 f"предпочтение — скорости не выше {f(CALM, 0)} м/с. Прибор согласуется с ТСО.",
                 "Тепловычислитель: входов не меньше, чем приборов на схеме, включая счётчик подпитки. "
                 "Термопреобразователи — подобранной парой. Датчики давления: предел не ниже наибольшего давления.",
                 "Счётчики воды: расход между переходным и номинальным. Манометры и термометры: шкала из расчёта. "
                 "Баки: объём не менее расчётного, рабочее давление не ниже давления настройки клапана.",
                 "Материалы для горячей и холодной воды питьевого качества и действующие документы на изделия "
                 "подтверждает изготовитель."):
        doc.p(text)
    doc.h("3. Каталоги")
    used = {(x["vendor"], q["series"]) for x in data["items"] for q in x["models"] if q["model"] == x["marka"]}
    doc.table([["Изготовитель, серия", "Источник", "Моделей", "Принято"]]
              + [[f"{s['vendor']} {s['series']}", s["source"], len(s["models"]),
                  "да" if (s["vendor"], s["series"]) in used else ""] for s in load(root)], [3300, 4200, 1000, 1000])
    doc.h("4. Подписи")
    sg = m.project.signatures
    doc.table([["Должность", "Фамилия", "Подпись", "Дата"], ["Разработал", sg.get("Разраб.", ""), "", ""],
               ["Проверил", sg.get("Пров.", ""), "", ""], ["ГИП", sg.get("ГИП", ""), "", ""]], [2600, 2800, 2200, 1800])
    out = path if path.suffix.lower() == ".docx" else path.with_name(path.name + ".docx")
    doc.save(out)
    return out, len(data["items"])
