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
import math
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

from .calcparams import Hydro, f, m3h, num, range_max
from .model import pump_count
from .report import Docx

CATALOG, TANKS = Path("library") / "fittings.json", Path("library") / "tanks.json"
GROUPS = {"ITP_BAK_RASSH": "tank", "ITP_UPD": "upd", "ITP_RASHODOMER": "meter", "ITP_VODOSCHETCHIK": "water",
          "ITP_KRAN_SHAR": "ball",
          "ITP_SPUSKNIK": "ball", "ITP_ZADVIZHKA": "gate", "ITP_KLAPAN_OBR": "check", "ITP_FILTR": "filter",
          "ITP_GRYAZEVIK": "mud", "ITP_VSTAVKA": "flex", "ITP_MANOMETR": "mano", "ITP_TERMOMETR": "thermo",
          "ITP_KLAPAN_EM": "em", "ITP_VOZDUHOOTV": "vent", "ITP_KONTROLLER": "cabinet"}
METERING = {"INLET.heat_calc": "calc", "INLET.te1": "rtd", "INLET.te2": "rtd", "INLET.pe1": "press",
            "INLET.pe2": "press"}        # приборы узла учёта: их блоки на схеме общие с автоматикой, поэтому — по ключу
TITLES = {"tank": "Расширительные баки", "upd": "Установки поддержания давления",
          "meter": "Расходомеры узла учёта", "calc": "Тепловычислитель",
          "rtd": "Термопреобразователи узла учёта", "press": "Датчики давления узла учёта", "water": "Счётчики воды",
          "ball": "Краны шаровые", "gate": "Задвижки", "check": "Обратные клапаны", "filter": "Фильтры",
          "mud": "Грязевики", "flex": "Гибкие вставки", "em": "Электромагнитные клапаны",
          "vent": "Воздухоотводчики", "mano": "Манометры", "thermo": "Термометры",
          "probe": "Датчики температуры автоматики", "outdoor": "Датчик наружного воздуха",
          "cabinet": "Шкаф автоматики"}
VERDICT = {"ok": "подходит", "dn": "другой DN", "temp": "вода горячее допустимой",
           "pressure": "давление выше допустимого",
           "range": "не покрывает расходы режимов", "small": "мал", "few": "мало входов или контуров",
           "scale": "нет такой шкалы", "hold": "не держит нужное давление", "flow": "мала производительность"}
CALM = 3.0                     # м/с: выше потери в расходомере заметны (то же правило, что в analysis.meter_check)


def group_of(block: str, key: str) -> str | None:
    """Группа каталога для элемента схемы: датчики узла учёта и автоматики различает ключ."""
    if block == "ITP_DATCHIK" and key not in METERING:
        return "outdoor" if key.endswith(".te_outdoor") else "probe" if ".te_" in key else None
    return METERING.get(key) or GROUPS.get(block)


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
    hold: float | None = None                       # МПа: давление, которое держит установка
    pumps: tuple[tuple[int, int, int], tuple[int, int, int]] = ((0, 0, 0), (0, 0, 0))     # контур: отопл., ГВС, подп.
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
    if group == "upd":
        cc = hy.circ[str(rows[0].keys[0]).split(".")[0]]
        n.volume, n.hold, n.p, n.t = cc.tank_v, cc.p_static, cc.pset, cc.c.t_return
        n.q = (cc.g_exp or 0.0, cc.g_exp or 0.0)
        n.why = "" if n.volume and n.hold is not None else "нужны объём системы и отметка верхней точки"
        if not n.why:
            n.params = [("Держать", f"{f(n.hold, 2)} МПа"), ("Бак", f"не менее {f(n.volume, 0)} л"),
                        ("Производительность", f"не менее {f(n.q[0], 2)} м³/ч")]
        return n
    if group == "calc":
        n.t = n.p = None
        n.ch = channels(sheet)
        n.params = [("Входы", f"расход {n.ch[0]}, температура {n.ch[1]}, давление {n.ch[2]}")]
        return n
    if group == "cabinet":
        n.t = n.p = None
        n.pumps = _pumps(sheet)
        n.ch = (len(sheet.hydro.circ), len(sheet.hydro.zones), 0)
        n.params = [("Контуры", f"отопление и вентиляция {n.ch[0]}, ГВС {n.ch[1]}"),
                    ("Насосы", f"всего {sum(map(sum, n.pumps))}")]
        return n
    if group == "outdoor":
        n.t = n.p = None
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
    elif group == "probe":
        n.why = "" if n.t is not None else "нет температуры воды"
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


def _pumps(sheet: Any) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    """Насосы первого и второго контуров шкафа: отопление, циркуляция ГВС, подпитка."""
    m = sheet.model
    heat = [pump_count(c.pump_redundancy) if c.connection != "direct" else 0 for c in m.circuits] + [0, 0]
    count: dict[str, int] = {}
    for i in sheet.d.inserts:
        if i.block == "ITP_NASOS" and (key := str(i.meta.get("key"))).endswith((".circ_pump", ".mu_pump")):
            count[key] = count.get(key, 0) + 1
    hot = [count.get(f"{z}.circ_pump", 0) for z in sheet.hydro.zones] + [0, 0]
    return (heat[0], hot[0], count.get("MU.mu_pump", 0)), (heat[1], hot[1], 0)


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
    elif group == "cabinet":
        return "ok" if m["heat"] >= n.ch[0] and m["gvs"] >= n.ch[1] else "few"
    elif group == "outdoor":
        return "ok"
    elif group == "probe":
        pass
    elif group == "press":
        return "ok" if n.p is not None and n.p <= m["top"] + 1e-9 else "scale"
    elif group == "rtd":
        pass
    elif group == "tank":
        if n.volume is None or m["v"] < n.volume - 1e-6:
            return "small"
    elif group == "upd":
        if n.hold is None or m["hold"] < n.hold - 1e-9:
            return "hold"
        if n.q and m["q"] < n.q[0]:
            return "flow"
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


def compare(m: dict, n: Need, group: str) -> list[tuple[str, str, str, bool]]:
    """Принятая модель против требований: параметр, у изделия, нужно, сходится ли."""
    out: list[tuple[str, str, str, bool]] = []
    if group in ("meter", "water") and n.q:
        lo, hi = n.q if group == "meter" else (n.q[1], n.q[1])
        out.append(("Расход", f"{f(m['qmin'], 3)}–{f(m['qmax'], 1)} м³/ч",
                    f"{f(lo, 2)}–{f(hi, 2)} м³/ч" if lo < hi else f"{f(hi, 2)} м³/ч",
                    m["qmin"] <= lo + 1e-9 and hi <= m.get("qn", m["qmax"]) + 1e-9))
    elif group == "tank" and n.volume:
        out.append(("Объём", f"{f(m['v'], 0)} л", f"не менее {f(n.volume, 0)} л", m["v"] >= n.volume - 1e-6))
    elif group == "upd" and n.volume and n.hold is not None and n.q:
        out += [("Держит давление", f"до {f(m['hold'], 2)} МПа", f"{f(n.hold, 2)} МПа", m["hold"] >= n.hold - 1e-9),
                ("Производительность", f"{f(m['q'], 2)} м³/ч", f"не менее {f(n.q[0], 2)} м³/ч", m["q"] >= n.q[0])]
        if m.get("v"):
            out.append(("Объём бака", f"{f(m['v'], 0)} л", f"не менее {f(n.volume, 0)} л", m["v"] >= n.volume - 0.5))
    elif group == "calc":
        out.append(("Входы V / t / P", " / ".join(map(str, m["ch"])), " / ".join(map(str, n.ch)),
                    all(a >= b for a, b in zip(m["ch"], n.ch, strict=True))))
    elif group == "cabinet":
        out.append(("Контуры отопления / ГВС", f"{m['heat']} / {m['gvs']}", f"{n.ch[0]} / {n.ch[1]}",
                    m["heat"] >= n.ch[0] and m["gvs"] >= n.ch[1]))
    elif group == "press" and n.p is not None:
        out.append(("Верхний предел", f"{f(m['top'], 1)} МПа", f"не менее {f(n.p, 2)} МПа", n.p <= m["top"] + 1e-9))
    elif group in ("mano", "thermo"):
        need = ", ".join(f"0–{f(x, 2)}" for x in n.scales)
        out.append(("Шкалы", "есть в ряду изготовителя" if m["verdict"] != "scale" else "не все", need,
                    m["verdict"] != "scale"))
    elif m.get("dn") and n.dn and group not in ("meter", "water"):
        out.append(("DN", str(m["dn"]), str(n.dn), m["dn"] == n.dn))
    if n.t is not None and m.get("t_lim") is not None:
        out.append(("Температура", f"до {f(m['t_lim'], 0)} °C", f"{f(n.t, 0)} °C", n.t <= m["t_lim"] + 1e-9))
    if n.p is not None and m.get("p_lim") is not None:
        out.append(("Давление", f"до {f(m['p_lim'], 2)} МПа", f"{f(n.p, 2)} МПа", n.p <= m["p_lim"] + 1e-9))
    return out


def _info(s: dict, m: dict, group: str) -> str:
    if group == "calc":
        return (f"Тепловычислитель: входов расхода {m['ch'][0]}, температуры {m['ch'][1]}, давления {m['ch'][2]}; "
                f"{s['power']}; {s['links']}; корпус {s['gab']} мм")
    if group == "cabinet":
        return f"{s['title']}, {m['gab']} мм, IP54, ~230 В; без силовой части насосов"
    out = [s["title"]]
    if s.get("join"):
        out.append(s["join"])
    if m.get("code"):
        out.append(f"код {m['code']}")
    if m.get("pn"):
        out.append(f"PN {f(m['pn'] * 10, 0)}")
    if group == "upd":
        out.append(f"держит до {f(m['hold'], 2)} МПа, {f(m['q'], 2)} м³/ч, насос {f(m['n'], 2)} кВт, 3×380 В")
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
    if group == "upd":
        return (m["n"], m["hold"])
    if group in ("calc", "press", "cabinet"):
        return (sum(m["ch"]) if group == "calc" else m["top"] if group == "press" else m["heat"] + m["gvs"],)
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
                 "ask": s.get("ask", ""), "t_lim": m.get("t", s["t_max"]), "p_lim": _limit(s, m, n.t),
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
    if group == "cabinet":
        return "серийный шкаф рассчитан на два контура отопления и два ГВС — нужен шкаф по заданию на автоматизацию"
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
        if k and group_of(i.block, k):
            size[k] = max(size.get(k, 0), int(num(i.attrs.get("DN")) or 0))
    out: list[tuple[str, list[Any], list[str]]] = []
    for r in sheet.spec:
        keys = sorted({k for k in r.keys if k})
        own = [k for k in keys if k not in METERING]
        group = GROUPS.get(r.block) or next((g for k in own if (g := group_of(r.block, k))), None)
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


def with_tank(m: dict, catalog: list[dict], volume: float) -> dict:
    """Установка вместе с баком: наименьший бак ряда, а если велик и он — несколько наибольших."""
    s = next(x for x in catalog if x["group"] == "upd" and x["series"] == m["series"])
    row = s.get("tanks")
    if not row:
        return m
    one = next((t for t in row if t["v"] >= volume - 0.5), row[-1])
    k = max(1, math.ceil(volume / one["v"] - 1e-3))
    return {**m, "model": f"{m['model']} {k} × {s['tank']} {one['v']}", "v": k * one["v"], "tanks": k, "tank": one,
            "mass": round(m["mass"] + k * one["mass"], 1)}


def items(sheet: Any, root: Path) -> list[dict]:
    cat, out = load(root), []
    order = list(TITLES)
    for group, rows, keys in _rows(sheet):
        r, has = rows[0], set(keys)
        inserts = [i for i in sheet.d.inserts if i.meta.get("key") in has
                   and group_of(i.block, i.meta["key"])]
        n = _need(sheet, rows, inserts, group)
        mixed = sorted({i.meta["key"] for i in inserts if n.dn and num(i.attrs.get("DN")) not in (None, n.dn)})
        if mixed:
            n.params.append(("DN меньше у части ветвей", "марка общая, станет " + str(n.dn)))
        ms = [] if n.why else models(cat, n, group)
        if group == "upd" and n.volume:
            ms = [with_tank(q, cat, n.volume) for q in ms]
        if group == "cabinet":                                    # код заказа: насосы первого и второго контуров
            for q in ms:
                q["model"] += "-{}-{}-В00-К00".format(*("".join(map(str, x)) for x in n.pumps))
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
                    "cat": bool(eq.get("CAT")), "stale": stale, "need": n})
    return sorted(out, key=lambda x: order.index(x["group"]))


def as_dict(sheet: Any, root: Path) -> dict:
    vendors: dict[str, list[str]] = {}
    for s in load(root):
        v = vendors.setdefault(s["group"], [])
        if s["vendor"] not in v:
            v.append(s["vendor"])
    rows = [{k: v for k, v in x.items() if k != "need"} for x in items(sheet, root)]
    return {"items": rows, "groups": TITLES, "vendors": vendors,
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
                 "Шкаф автоматики: контуров и насосов не меньше, чем на схеме; код заказа подтверждает изготовитель.",
                 "Счётчики воды: расход между переходным и номинальным. Манометры и термометры: шкала из расчёта. "
                 "Баки: объём не менее расчётного, рабочее давление не ниже давления настройки клапана.",
                 "Установки поддержания давления: рабочее давление не ниже статического в месте подключения, подача "
                 "насоса не меньше прироста объёма воды при нагреве на полной мощности, бак — 1,3 объёма расширения.",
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
