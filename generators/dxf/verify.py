"""Проверка параметров: что в проекте сходится, что проверить и чего не хватает — одним списком.

Своих расчётов здесь нет: строки собраны из подбора, анализа режимов, гидравлики, узла учёта и помещения.
Исходные данные проверяет экран (desktop/ui/js/render.js, checks) и добавляет их к этому списку сам.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from . import edits, fitselect, hxselect, metering, pumpselect, valveselect
from .calcparams import f

OK, CHECK, BAD, NONE = "ok", "check", "bad", "none"      # сходится, проверить, не сходится, нет данных
LEVEL = {"o": OK, "w": CHECK, "e": BAD, "ok": OK, "warn": CHECK, "bad": BAD, "none": NONE}


@dataclass
class Param:
    id: str                    # не меняется при пересчёте: по нему хранится отметка «проверено»
    group: str
    item: str                  # к чему относится
    name: str
    value: str                 # принято
    need: str                  # требуется
    state: str
    note: str = ""
    go: str = ""               # шаг программы, где это исправить
    pos: str = ""


def _hx(sheet: Any, root: Path) -> list[Param]:
    out: list[Param] = []
    v_max = sheet.model.calc.hx_port_v
    for x in hxselect.exchangers(sheet, root):
        hx, at = x["hx"], ("Теплообменники", x["hx"].title)
        pos, key = str(x["pos"] or ""), x["key"]
        if not x["marka"]:
            out.append(Param(f"{key}:marka", *at, "Марка", "не принята", "по расчёту площади", NONE, "", "pick", pos))
            continue
        need, have = hx.f_est, x["area"]
        if need and have:
            out.append(Param(f"{key}:f", *at, "Площадь аппарата", f"{f(have, 2)} м²", f"не менее {f(need, 2)} м²",
                             OK if have >= need * 0.999 else BAD, "", "pick", pos))
        cur = next((m for m in x["models"] if m["model"] == x["marka"]), None)
        if cur:
            v = max(cur["v_heat"], cur["v_cold"])
            out.append(Param(f"{key}:v", *at, "Скорость в патрубках", f"{f(v, 1)} м/с", f"не более {f(v_max, 1)} м/с",
                             OK if v <= v_max else BAD, "", "pick", pos))
        out.append(Param(f"{key}:marka", *at, "Марка", x["marka"], "", OK, x["done"], "pick", pos))
    return out


def _pumps(sheet: Any, root: Path) -> list[Param]:
    out: list[Param] = []
    group = "Насосы"
    for x in pumpselect.pumps(sheet, root):
        c, key, pos, title = x["check"], x["key"], str(x["pos"] or ""), x["title"]
        need = f"{f(c.q0, 2)} м³/ч, {f(c.h0, 1)} м" if c and c.q0 and c.h0 else ""
        if not need:
            out.append(Param(f"{key}:need", group, title, "Подача и напор", "—", "нужны для подбора", NONE,
                             c.text if c else "нет потерь системы или расхода", "pick", pos))
        if not x["marka"]:
            out.append(Param(f"{key}:marka", group, title, "Марка", "не принята", need, NONE, "", "pick", pos))
            continue
        cur = next((m for m in x["models"] if m["model"] == x["marka"]), None)
        point = c.nominal if c and c.nominal else (c.qw, c.hw) if c and c.qw is not None else None
        if c and need:
            out.append(Param(f"{key}:point", group, title, "Номинал" if c.nominal else "Рабочая точка",
                             f"{f(point[0], 1)} м³/ч, {f(point[1], 1)} м" if point else x["marka"], need,
                             CHECK if c.status == "none" else LEVEL[c.status], c.text, "pick", pos))
        if cur:
            bad = cur["verdict"] in ("temp", "pressure")
            limit = cur["info"].split("вода ")[-1].split(", мощность")[0]
            have = f"{f(x['t'], 0)} °C" + (f", {f(x['p'], 2)} МПа" if x["p"] is not None else "")
            out.append(Param(f"{key}:media", group, title, "Температура и давление воды", have, limit,
                             BAD if bad else OK, "", "pick", pos))
            if cur["verdict"] == "vfd":
                out.append(Param(f"{key}:vfd", group, title, "Запас напора", "больше нужного", need, CHECK,
                                 "нужен частотный преобразователь или балансировка", "pick", pos))
            if key.endswith(".circ_pump"):
                hot = f"заказать исполнение {cur['hot']}" if cur["hot"] else \
                    "корпус — нержавеющая сталь, бронза или латунь: уточнить исполнение"
                out.append(Param(f"{key}:body", group, title, "Корпус для горячей воды", x["marka"],
                                 "стойкий к коррозии", CHECK, hot, "pick", pos))
        out.append(Param(f"{key}:marka", group, title, "Марка", x["marka"], "", OK, x["done"], "pick", pos))
    return out


def _valves(sheet: Any, root: Path) -> list[Param]:
    out: list[Param] = []
    group = "Клапаны и регуляторы"
    for t in valveselect.as_dict(sheet, root)["items"]:
        key, pos, title = t["key"], str(t["pos"] or ""), t["title"]
        if not t["ready"]:
            out.append(Param(f"{key}:need", group, title, "Исходные данные", "—", "", NONE, t["why"], "pick", pos))
        cur = next((m for m in t["models"] if m["model"] == t["marka"]), None)
        if not t["marka"]:
            fits = any(m["verdict"] == "ok" for m in t["models"])
            out.append(Param(f"{key}:marka", group, title, "Марка", "не принята", "", NONE,
                             "" if fits or not t["ready"] else "в каталоге нет подходящей модели", "pick", pos))
            continue
        if cur:
            good = cur["verdict"] == "ok"
            need = next((v for n, v in t["params"] if n.startswith("Kv") or n.startswith("DN")), "")
            have = f"Kvs {f(cur['kvs'], 2)}" if cur.get("kvs") else f"DN {cur['dn']}"
            out.append(Param(f"{key}:size", group, title, "Размер", have, need, OK if good else BAD,
                             "" if good else valveselect.VERDICT[cur["verdict"]], "pick", pos))
        if t["kind"] == "safety":
            out.append(Param(f"{key}:flow", group, title, "Пропускная способность", "—", "не меньше расчётной", CHECK,
                             "диаметр седла и коэффициент расхода — из паспорта, в открытом каталоге их нет", "pick",
                             pos))
        out.append(Param(f"{key}:marka", group, title, "Марка", t["marka"], "", OK, t["done"], "pick", pos))
    for c in sheet.analysis.cavitation:
        sure = c.z_src == "pick"
        out.append(Param(f"{c.key}:cav", group, c.title, f"Кавитация, {c.regime}", f"{f(c.dp, 0)} кПа",
                         f"не более {f(c.dp_allow, 0)} кПа", (OK if c.ok else BAD) if sure else OK if c.ok else CHECK,
                         "" if sure else "коэффициент z — допущение до выбора клапана", "regimes"))
    return out


def _fittings(sheet: Any, root: Path) -> list[Param]:
    out: list[Param] = []
    for x in fitselect.items(sheet, root):
        key, pos, title, g = x["key"], str(x["pos"]), x["title"], fitselect.TITLES[x["group"]]
        head = ("Арматура, приборы, баки", f"{title}" if title == g else f"{g}: {title}")
        if x["why"]:
            out.append(Param(f"{key}:need", *head, "Исходные данные", "—", "", NONE, x["why"], "pick", pos))
        if not x["marka"]:
            if not x["why"]:
                out.append(Param(f"{key}:marka", *head, "Марка", "не принята", "", NONE, x["none"], "pick", pos))
            continue
        cur = next((m for m in x["models"] if m["model"] == x["marka"]), None)
        if cur is None:
            out.append(Param(f"{key}:marka", *head, "Марка", x["marka"], "", CHECK,
                             "вне каталога: параметры сверить с паспортом", "pick", pos))
            continue
        for name, have, need, ok in fitselect.compare(cur, x["need"], x["group"]):
            out.append(Param(f"{key}:{name}", *head, name, have, need, OK if ok else BAD, "", "pick", pos))
        out.append(Param(f"{key}:marka", *head, "Марка", x["marka"], "", CHECK if cur.get("ask") else OK,
                         cur.get("ask", ""), "pick", pos))
    return out


def _metering(sheet: Any, root: Path) -> list[Param]:
    group = "Узел учёта"
    out = [Param(f"uute:dt:{p.name}", group, p.name, "Разность температур", f"{f(p.t1 - p.t2, 0)} °C",
                 f"не менее {f(metering.DT_MIN, 0)} °C", OK if p.ok else BAD, "", "regimes")
           for p in metering.points(sheet)]
    lo, hi = metering.meter_range(sheet)
    flows = [q for _, q in sheet.analysis.meter.flows]
    if flows:
        out.append(Param("uute:range", group, "Расходомеры", "Диапазон", f"{f(lo, 3)}–{f(hi, 1)} м³/ч",
                         f"{f(min(flows), 2)}–{f(max(flows), 2)} м³/ч", OK if sheet.analysis.meter.ok else CHECK, "",
                         "regimes"))
    for m in sheet.scene["meters"] if sheet.scene else []:
        a, b = m["times"]
        out.append(Param(f"uute:straight:{m['key']}", group, f"Расходомер {m['code']}", "Прямые участки до и после",
                         f"{f(m['have'][0], 2)} и {f(m['have'][1], 2)} м",
                         f"{f(m['need'][0], 2)} и {f(m['need'][1], 2)} м ({a} и {b} DN)",
                         (OK if m["sure"] else CHECK) if m["ok"] else BAD,
                         "" if m["sure"] else "приняты с запасом: сверить с руководством прибора", "room"))
    known = {"разность температур", "прямые участки", "Не подобраны", "Диапазон"}
    out += [Param(f"uute:{n}", group, "Проект УУТЭ", "Уточнить", "", "", CHECK, s, "docs")
            for n, s in ((s[:40], s) for s in metering.remarks(sheet, root)) if not any(k in s for k in known)]
    return out


def _hydraulics(sheet: Any) -> list[Param]:
    checks = sheet.press.checks if sheet.press else []
    return [Param(f"hyd:{c.id}", "Нормы" if c.id.startswith("norm:") else "Гидравлика", "", c.title, "", "",
                  LEVEL[c.level], c.text, "pipes") for c in checks]


def _own(sheet: Any) -> list[Param]:
    """Свои проверочные режимы: на подбор не влияют, поэтому не «не сходится», а «проверить»."""
    out: list[Param] = []
    for n, r in enumerate(sheet.own):
        bad = [(b.title, " ".join(b.notes)) for b in r.branches if b.state != OK] + \
              [("Узел в целом", t) for s, t in r.checks if s != OK]
        out += [Param(f"own:{n}:{i}", "Свои режимы", r.name, item, "", "", CHECK, text, "regimes")
                for i, (item, text) in enumerate(bad)]
        if not bad:
            out.append(Param(f"own:{n}", "Свои режимы", r.name, "Подобранное оборудование", "справляется", "", OK, "",
                             "regimes"))
    return out


def _edits(sheet: Any) -> list[Param]:
    """Арматура, изменённая на схеме вручную: программа считает потери, а достаточность состава — за инженером."""
    group, item, out = "Схема", "Ручная правка", []
    texts = {n: edits.text(e, sheet.slot_titles) for n, e in enumerate(sheet.model.scheme.edits)}
    done = [t for n, t in texts.items() if not sheet.edits.get(n)]
    if done:
        out.append(Param("edits", group, item, "Состав арматуры", f"правок: {len(done)}", "", CHECK,
                         "; ".join(done) + ". Сверить с нормами и руководствами на оборудование", "scheme"))
    out += [Param(f"edits:{n}", group, item, "Правка не применена", "", "", BAD, f"{t} — {sheet.edits[n]}", "scheme")
            for n, t in texts.items() if sheet.edits.get(n)]
    return out


def _confirmed(sheet: Any) -> list[Param]:
    """Подбор по каталогу до ответа изготовителей — одной строкой на все позиции."""
    rows = [r for r in sheet.spec if any(sheet.model.equipment.get(k, {}).get("PREDV") for k in r.keys)]
    if not rows:
        return []
    wait = [str(r.pos) for r in rows if r.status == "pre"]
    return [Param("confirm", "Подтверждение изготовителей", "Подбор по каталогу", "Ответы на опросные листы",
                  f"{len(rows) - len(wait)} из {len(rows)}", "все позиции", CHECK if wait else OK,
                  f"ждут ответа поз. {', '.join(wait)}" if wait else "", "pick")]


def _elements(sheet: Any, seen: set[str]) -> list[Param]:
    """Предупреждения расчёта, которых ещё нет в списке: по элементам, контурам и зонам."""
    out: list[Param] = []
    names = {k: r.name for r in sheet.spec for k in r.keys}
    own: set[tuple[str, str]] = set()
    for i in sheet.d.inserts:
        ec, key = i.meta.get("calc"), i.meta.get("key") or ""
        for w in ec.warnings if ec else []:
            if w not in seen and (key, w) not in own:
                own.add((key, w))
                out.append(Param(f"{key}:{w[:60]}", "Расчёт элементов", names.get(key, key), "Замечание расчёта",
                                 "", "", CHECK, w, "calc", i.attrs.get("POS", "")))
    known = seen | {w for _, w in own}
    for w in sheet.hydro.all_warnings():
        if w not in known:
            out.append(Param(f"calc:{w[:60]}", "Расчёт элементов", "", "Замечание расчёта", "", "", CHECK, w, "calc"))
    return out


def _room(sheet: Any) -> list[Param]:
    group, plan = "Помещение", sheet.plan
    if plan is None or not sheet.scene:
        return [Param("room:none", group, "Помещение ИТП", "Размеры", "не заданы", "", NONE,
                      "без них нет длин труб, опор и плана", "room")]
    bad = [Param(f"room:{p['a']}:{p['b']}:{n}", group, "Проходы и расстановка", "Замечание", "", "", BAD, p["text"],
                 "room") for n, p in enumerate(plan.problems)]
    if not bad:
        bad.append(Param("room:pass", group, "Проходы и расстановка", "По нормам", "соблюдены", "", OK, "", "room"))
    n = len(plan.clashes)
    bad.append(Param("room:clash", group, "Трубы и оборудование", "Пересечения", str(n) if n else "нет", "нет",
                     BAD if n else OK, "", "room"))
    low = len(sheet.scene["low"])
    bad.append(Param("room:low", group, "Трубы в проходах", "Ниже 2 м", str(low) if low else "нет", "нет",
                     CHECK if low else OK, "", "room"))
    tight = sum(1 for s in sheet.scene["supports"] if s.get("tight"))
    bad.append(Param("room:hold", group, "Опоры", "Нет свободного места", str(tight) if tight else "нет", "нет",
                     CHECK if tight else OK, "", "room"))
    return bad


def _assumed(sheet: Any) -> list[Param]:
    """Допущения, от которых зависят результаты: их подтверждает инженер."""
    s, group = sheet.model.calc, "Допущения расчёта"
    rows = [("hx_k", "Коэффициент теплопередачи", f"{f(s.hx_k, 0)} Вт/(м²·К)", "площадь теплообменников"),
            ("dp_hx_kpa", "Потери в теплообменнике", f"{f(s.dp_hx_kpa, 0)} кПа", "напоры насосов, Kvs, уставка РДД"),
            ("pipe_ke", "Шероховатость труб", f"{f(s.pipe_ke, 2)} мм", "потери в трубах"),
            ("iso_lambda", "Теплопроводность изоляции", f"{f(s.iso_lambda, 3)} Вт/(м·К)", "толщина изоляции"),
            ("iso_k", "Коэффициент района строительства", f(s.iso_k, 2), "толщина изоляции")]
    return [Param(f"cfg:{k}", group, "Настройки расчёта", name, v, "", CHECK, f"влияет на: {what}", "calc")
            for k, name, v, what in rows]


def params(sheet: Any, root: Path) -> list[Param]:
    out = [*_edits(sheet), *_confirmed(sheet), *_hx(sheet, root), *_pumps(sheet, root), *_valves(sheet, root),
           *_fittings(sheet, root)]
    if sheet.pipes:
        out += _metering(sheet, root)
    out += [*_hydraulics(sheet), *_own(sheet), *_room(sheet)]
    out += [*_elements(sheet, {p.note for p in out}), *_assumed(sheet)]
    return out


def as_dict(sheet: Any, root: Path) -> dict:
    return {"items": [asdict(p) for p in params(sheet, root)]}
