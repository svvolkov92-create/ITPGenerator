"""Режимная карта и инструкция по пуску ИТП в DOCX — из того же расчёта, что схема.

Наладчику: какие расходы, температуры и давления должны показать приборы в каждом режиме, на что настроить
регуляторы, в каком порядке испытать, заполнить и включить узел. Чего в расчёте нет (длины труб, давления ТУ),
в таблицах отмечено прочерком. Нормы: Правила технической эксплуатации (приказ Минэнерго России от 14.05.2025
№ 511), СП 73.13330.2016, СП 510.1325800.2022.
"""
from __future__ import annotations

import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from .calcparams import DT_CIRC, G_ACC, MPA_PER_M, T_IN, UPD_BAND, CalcError, f, m3h
from .network import SPARE
from .ownregimes import OwnRegime
from .pressures import Point, module_title
from .report import Docx, own_regime

RULES = "Правила технической эксплуатации, приказ Минэнерго России от 14.05.2025 № 511"
BASE = (("P1", "Зима, Р1"), ("P2", "Излом"), ("S", "Лето"))
PLAIN = {"ITP_KRAN_SHAR", "ITP_ZADVIZHKA", "ITP_ZATVOR", "ITP_KLAPAN_ZAP", "ITP_VSTAVKA"}
FILL_OVER = 0.05                       # заполнение систем — выше статики, МПа: подпитка держит эту разницу


@dataclass
class Line:
    """Ветвь (контур, зона ГВС) в режиме."""
    q: float
    g: float
    t1: float | None                   # подача и обратка системы; у ГВС — горячая и холодная вода
    t2: float | None
    valve: float | None = None         # перепад на регулирующем клапане, кПа
    need: float | None = None          # нужная доля Kvs, %


@dataclass
class Col:
    """Режим — столбец режимной карты."""
    title: str
    tau1: float | None
    tau2: float | None
    p1: float | None
    p2: float | None
    rdd: float | None
    g: float
    tn: float | None = None
    lines: dict[str, Line] = field(default_factory=dict)
    points: list[Point] = field(default_factory=list)      # давления по сетевой воде: все ветви подряд
    regime: str = ""                                       # P1, P2, S; у своего режима — пусто
    own: OwnRegime | None = None


def _share(g: float, t: float, dp: float | None, kvs: float | None) -> float | None:
    """Доля Kvs, при которой клапан пропускает расход g при перепаде dp, %."""
    return 100 * m3h(g, t) / math.sqrt(dp / 100) / kvs if dp and dp > 0 and kvs else None


def _kvs(hy: Any, m: str) -> float | None:
    v = hy.circ[m].valve if m in hy.circ else hy.zones[m].valve
    return v.kvs if v else None


def columns(sheet: Any) -> list[Col]:
    """Расчётные режимы и свои проверочные."""
    hy, pr, out = sheet.hydro, sheet.press, []
    pipes = {p.run.code: p for p in reversed(sheet.pipes.pipes) if p.run.module == "INLET"
             or p.run.start == "тепловая сеть" or p.run.end == "тепловая сеть"}
    for rid, title in BASE:
        if rid == "S" and not hy.zones:
            continue
        st = pr.states.get(f"{rid}_nom")
        tau1 = {"P1": lambda: hy.net_design()[0], "P2": lambda: hy.net_break()[0], "S": lambda: hy.summer()[0]}[rid]()
        lines: dict[str, Line] = {}
        for m, cc in hy.circ.items():
            r = cc.regimes.get(rid)
            if r:
                lines[m] = Line(r.q, r.g_net, r.t1, r.t2)
        for m, z in hy.zones.items():
            x = next((r for r in z.regimes if r.id == {"P1": "p1", "P2": "break", "S": "summer"}[rid]), None)
            if x:
                lines[m] = Line(x.q, hy.zone_flow(z, rid), hy.m.gvs.t_hot, x.tc)
        for m, line in lines.items():
            w = st.ways.get(m) if st else None
            if w:
                line.valve, line.need = w.valve, _share(w.g, w.t1, w.valve, _kvs(hy, m))
        back = pipes["Т2"].flows.get(rid) if "Т2" in pipes else None
        tau2 = back[1] if back else None
        if rid == "S" and tau2 is None:      # без длин труб летних расходов по участкам нет — по зонам ГВС
            zs = [(hy.zone_flow(z, "S"), r.tau2) for z in hy.zones.values() for r in z.regimes if r.id == "summer"]
            tau2 = sum(g * t for g, t in zs) / sum(g for g, _ in zs) if sum(g for g, _ in zs) else None
        out.append(Col(title, tau1, tau2, st.p1 if st else None, st.p2 if st else None,
                       st.rdd if st else None, sum(x.g for x in lines.values()),
                       {"P1": hy.t_design, "P2": hy.tn_break}.get(rid), lines,
                       [p for w in st.ways.values() for p in w.points] if st else [], rid))
    for n, o in enumerate(sheet.own, 1):
        lines = {b.module: Line(b.heat.q, b.heat.g, b.heat.t1, b.heat.t2, b.have if b.points else None,
                                _share(b.heat.g, o.tau1, b.have if b.points else None, _kvs(hy, b.module)))
                 for b in o.branches if b.heat}
        known = o.p1 is not None and o.p2 is not None
        out.append(Col(f"Свой {n}", o.tau1, o.tau2, o.p1, o.p2, o.rdd if known else None, o.g, o.tn, lines,
                       [p for b in o.branches for p in b.points], own=o))
    return out


def regime_table(sheet: Any, cols: list[Col]) -> list[list[str]]:
    hy = sheet.hydro

    def row(name: str, unit: str, get: Callable[[Col], float | None], d: int) -> list[str]:
        return [f"{name}, {unit}", *(f(get(c), d) for c in cols)]
    rows: list[list[str]] = [["Показатель", *(c.title for c in cols)],
            row("Наружный воздух", "°C", lambda c: c.tn, 0),
            row("Подача сети τ1", "°C", lambda c: c.tau1, 0),
            row("Обратная вода сети τ2", "°C", lambda c: c.tau2, 0),
            row("Давление на вводе P1", "МПа", lambda c: c.p1, 2),
            row("Давление на вводе P2", "МПа", lambda c: c.p2, 2),
            row("Расход из сети", "т/ч", lambda c: c.g, 2),
            row("То же по расходомеру на подающем", "м³/ч", lambda c: m3h(c.g, c.tau1) if c.tau1 else None, 2)]
    if sheet.model.tech_conditions.rdd:
        rows.append(row("Перепад на регуляторе перепада", "кПа", lambda c: c.rdd, 0))
    for m in (*hy.circ, *hy.zones):
        gvs = m in hy.zones

        def of(name: str, m: str = m) -> Callable[[Col], float | None]:
            return lambda c: getattr(c.lines.get(m), name, None)
        rows += [[module_title(hy, m).upper(), *("" for _ in cols)],
                 row("Нагрузка", "кВт", of("q"), 0), row("Расход из сети", "т/ч", of("g"), 2),
                 row("Горячая вода" if gvs else "Подача системы t1", "°C", of("t1"), 0),
                 row("Холодная вода" if gvs else "Обратная вода системы t2", "°C", of("t2"), 0),
                 row("Перепад на регулирующем клапане", "кПа", of("valve"), 0),
                 row("Нужная доля Kvs клапана", "%", of("need"), 0)]
    return rows


# ---------------------------------------------------------------------- график наладки
def curve_table(sheet: Any) -> list[list[str]]:
    """Температуры и расходы отопления через 5 °C наружного воздуха — от излома до расчётной."""
    hy = sheet.hydro
    circ = list(hy.circ.values())
    rows = [["tн, °C", "τ1, °C", *(x for cc in circ for x in (f"{cc.c.id}: t1/t2, °C", f"{cc.c.id}: G сети, т/ч"))]]
    warm = math.floor(min(hy.tn_break, 8) / 5) * 5
    temps = sorted({round(hy.tn_break, 1), *range(warm, math.ceil(hy.t_design), -5), hy.t_design}, reverse=True)
    for tn in temps:
        tau1, tau2 = hy.net_at(tn)
        cells = []
        for cc in circ:
            try:
                r = hy.circuit_regime(cc.c, "", tn, tau1, tau2)
                cells += [f"{f(r.t1, 0)}/{f(r.t2, 0)}", f(r.g_net, 2)]
            except CalcError:
                cells += ["—", "—"]
        rows.append([f(tn, 0), f(tau1, 0), *cells])
    return rows


# ---------------------------------------------------------------------- показания приборов
def _pressure(points: Iterable[Point], run: int, passed: int) -> float | None:
    """Давление на участке после passed элементов по ходу воды, кПа."""
    way: list[Point] = []
    for q in points:                     # общий участок есть в пути каждой ветви — нужен один проход по нему
        if q.kind == "src":
            continue
        if q.run == run:
            way.append(q)
        elif way:
            break
    if not way:
        return None
    if not passed:
        return way[0].p + way[0].dp
    done = [q for q in way if q.kind not in ("pipe", "tr")]
    return done[passed - 1].p if passed <= len(done) else None


def _temperature(sheet: Any, c: Col, pipe: Any) -> float | None:
    hy, run, g = sheet.hydro, pipe.run, sheet.model.gvs
    z = hy.zones.get(run.module)
    if z and run.code == z.pipes["cold"] and c.regime == "S":
        return g.t_cold_summer
    if z and run.code == z.pipes["circ"]:
        return g.t_hot - DT_CIRC
    if z and run.code == z.pipes["hot"] and c.regime == "S" and not run.end.startswith("система"):
        return None                      # летом ступени работают как один аппарат: между ними расчёта нет
    if c.regime in pipe.flows:
        return pipe.flows[c.regime][1]
    if c.regime and run.module in hy.circ:
        return None
    if run.code == "Т1":
        return c.tau1
    if run.end == "тепловая сеть":
        return c.tau2
    line = c.lines.get(run.module)
    if line is None or c.own is None:
        return None
    if z:
        hot = line.t1 if run.end.startswith("система") else None
        return {z.pipes["hot"]: hot, z.pipes["cold"]: line.t2}.get(run.code)
    pair = dict(zip(hy.circ[run.module].c.pipes, (line.t1, line.t2), strict=True))
    return pair.get(run.code) or next((b.heat.tau2 for b in c.own.branches if b.module == run.module and b.heat), None)


def _near(man: Any, run: Any, n: int) -> str:
    """Место прибора относительно заметного соседа: краны и вставки ничего не говорят."""
    def name(items: Iterable[Any]) -> str:
        seen = (i for i in items if i.meta.get("pipe") and i.block not in PLAIN)
        return next((man.block(i.block).title.lower() for i in seen), "")
    before, after = name(reversed(run.inserts[:n])), name(run.inserts[n + 1:])
    if before:
        return f"после: {before}"
    if after:
        return f"до: {after}"
    return f"после: {run.start}" if run.start.startswith("теплообменник") else f"до: {run.end}"


def gauges(sheet: Any, cols: list[Col]) -> list[list[str]]:
    """Манометры и термометры по ходу воды: место и ожидаемое показание в каждом режиме."""
    hy, man = sheet.hydro, sheet.man
    rows: list[list[str]] = []
    places = {"INLET": "ввод", "MU": "подпитка", "MAINS": "магистраль"}
    second = {m: w.points for m, w in sheet.press.second.items()}
    for pipe in sheet.pipes.pipes:
        run = pipe.run
        if run.kind == SPARE:
            continue
        line = [i for i in run.inserts if i.meta.get("pipe")]
        passed = 0
        in_leg = {id(i) for i in line if any(e.key == i.meta.get("key") for e in pipe.els)}
        for n, i in enumerate(run.inserts):
            if i.meta.get("pipe"):
                passed += id(i) in in_leg
                continue
            if i.block not in ("ITP_MANOMETR", "ITP_TERMOMETR"):
                continue
            name = places.get(i.meta["module"]) or module_title(hy, i.meta["module"])
            near = _near(man, run, n)
            cells, press = [], i.block == "ITP_MANOMETR"
            for c in cols:
                if press:
                    points = second.get(run.module, []) if c.lines.get(run.module) else []
                    p = _pressure(c.points, run.id, passed)
                    p = _pressure(points, run.id, passed) if p is None else p
                    cells.append(f(p / 1000, 2) if p is not None else "—")
                else:
                    cells.append(f(_temperature(sheet, c, pipe), 0))
            if any(x != "—" for x in cells):
                rows.append([str(len(rows) + 1), f"{run.code}, {name}; {near}", "МПа" if press else "°C", *cells, ""])
    return rows


# ---------------------------------------------------------------------- уставки и испытания
def settings(sheet: Any) -> list[list[str]]:
    hy, m = sheet.hydro, sheet.model
    rows = [["Что настроить", "Значение", "Пояснение"]]

    def add(name: str, value: str, why: str = "") -> None:
        rows.append([name, value, why])
    if m.tech_conditions.rdd:
        add("Регулятор перепада давления", f"{f(hy.rdd_set, 0)} кПа", "по ветви с наибольшей потребностью")
    for cid, cc in hy.circ.items():
        who = f"{cid} · {cc.c.name}"
        add(f"{who}: график подачи", f"{f(cc.c.t_supply, 0)} °C при {f(hy.t_design, 0)} °C",
            "точки — в таблице раздела 3")
        if cc.head is not None:
            g = cc.g_mix if cc.g_mix and not cc.hx else cc.g_sec
            add(f"{who}: насос", f"{f(m3h(g, cc.c.t_return), 2)} м³/ч, {f(cc.head, 1)} м",
                "постоянный перепад; уточнить по расходу контура")
        if cc.c.independent and cc.p_static is not None:
            if cc.c.hold_unit:
                add(f"{who}: установка поддержания давления", f"{f(cc.p_static, 2)} ± {f(UPD_BAND, 2)} МПа",
                    "насос — на нижнем пределе, перепуск в бак — на верхнем")
            else:
                add(f"{who}: азот в расширительном баке", f"{f(cc.p_static, 2)} МПа",
                    "проверить до заполнения, при пустом баке")
            if cc.c.hold_unit:
                add(f"{who}: подпитка, пуск / стоп", "по уровню в баке",
                    "сигнал — от установки поддержания давления; пределы — по её руководству")
            else:
                add(f"{who}: подпитка, пуск / стоп", f"{f(cc.p_static, 2)} / {f(cc.p_static + FILL_OVER, 2)} МПа",
                    "давление в обратном трубопроводе перед насосом")
        if cc.pset:
            add(f"{who}: предохранительный клапан", f"{f(cc.pset, 2)} МПа", cc.pset_note)
    for z in hy.zones.values():
        add(f"{z.name}: горячая вода", f"{f(m.gvs.t_hot, 0)} °C", "на выходе из теплообменника")
        if z.g_circ:
            add(f"{z.name}: расход циркуляции", f"{f(m3h(z.g_circ, m.gvs.t_hot - DT_CIRC), 2)} м³/ч",
                "выставить балансировочным клапаном (СП 510.1325800.2022, п. 5.14)")
        if z.bst_h:
            add(f"{z.name}: повысительные насосы", f"{f(z.bst_g, 2)} м³/ч, {f(z.bst_h, 1)} м", "")
        if z.pset:
            add(f"{z.name}: предохранительный клапан", f"{f(z.pset, 2)} МПа", "")
    return rows


def _up(x: float) -> float:
    return math.ceil(x * 100 - 1e-9) / 100


def tests(sheet: Any) -> list[list[str]]:
    """Пробные давления: сетевая часть, контуры, ГВС."""
    hy = sheet.hydro
    rows = [["Часть", "Рабочее, МПа", "Пробное, МПа", "Выдержка", "Падение, не более", "Основание"]]
    if hy.p1_max:
        p = hy.p1_max
        test = max(1.5 * p, 0.2) if p <= 0.5 else max(1.25 * p, p + 0.3)
        rows.append(["Трубопроводы сетевой воды", f(p, 2), f(_up(test), 2), "10 мин", "не допускается",
                     "Правила № 511, пп. 426–428"])
    for cid, cc in hy.circ.items():
        if cc.p_work and cc.c.independent:
            rows.append([f"{cid} · {cc.c.name}", f(cc.p_work, 2), f(_up(max(1.5 * cc.p_work, 0.2)), 2), "5 мин",
                         "0,02 МПа", "СП 73.13330.2016, п. 7.3.1"])
    for z in hy.zones.values():
        if z.p_cold_max:
            p = z.p_cold_max * MPA_PER_M
            rows.append([f"{z.name}: нагреваемая сторона", f(p, 2), f(_up(1.5 * p), 2), "10 мин", "0,05 МПа",
                         "СП 73.13330.2016, пп. 7.2.1, 7.2.2"])
    return rows


# ---------------------------------------------------------------------- порядок пуска
def _steps(sheet: Any) -> list[tuple[str, list[str]]]:
    hy, m = sheet.hydro, sheet.model
    rdd, gvs = m.tech_conditions.rdd, bool(hy.zones)
    indep = [cc for cc in hy.circ.values() if cc.c.independent]
    dep = [cc for cc in hy.circ.values() if not cc.c.independent]
    names = "контуры отопления и вентиляции" if len(hy.circ) > 1 else "контур отопления"
    before = [
        "Получить у теплоснабжающей организации разрешение на пуск и согласовать время включения: проверка наладки "
        "гидравлического режима идёт при её представителе (Правила № 511, п. 405).",
        "Назначить руководителя работ, утвердить программу пусконаладки, провести инструктаж (п. 102).",
        "Сверить узел со схемой: арматура, приборы, направление стрелок на клапанах, фильтрах и расходомерах.",
        "Проверить, что манометры и термометры на месте, поверены, шкалы — по проекту; закрыты дренажи и воздушники.",
        "Проверить направление вращения насосов кратким включением на заполненном контуре; всухую не включать."]
    test = ["Испытывать до изоляции труб. Расширительные баки, предохранительные клапаны, датчики давления и "
            "расходомеры, не рассчитанные на пробное давление, отключить или заменить вставками.",
            "Заполнить водой не горячее 40 °C, выпустить воздух, поднять давление до рабочего, осмотреть не менее "
            "10 минут, затем поднять до пробного (п. 436).",
            "Испытание пройдено, если нет течей, деформаций и падения давления сверх указанного в таблице.",
            "Промыть трубопроводы до выхода воды без взвеси (СП 73.13330.2016, п. 6.1.13), после промывки очистить "
            "фильтры и грязевик. Акты — по приложениям СП 73.13330.2016."]
    fill = []
    if indep:
        fill += [("Установку поддержания давления заполнить и запустить по руководству изготовителя: сначала бак до "
                  "рабочего уровня, затем насосы." if any(cc.c.hold_unit for cc in indep) else ""),
                 ("Проверить давление азота в баках при пустой системе — по таблице раздела 4."
                  if any(not cc.c.hold_unit for cc in indep) else ""),
                 "Открыть воздушники в верхних точках. Заполнять систему через линию подпитки снизу, через обратный "
                 "трубопровод" + (f"; на заполнение — не больше {f(m.calc.fill_h, 0)} ч" if hy.g_fill else "") + ".",
                 "Поднять давление до верхнего предела подпитки, закрыть воздушники, повторно выпустить воздух через "
                 "несколько часов."]
    if dep:
        fill.append("Системы с зависимым присоединением заполнять сетевой водой через обратный трубопровод; давление "
                    "в нём — не менее чем на 0,05 МПа выше статики системы (Правила № 511, п. 397).")
    if gvs:
        fill.append("Открыть холодную воду, заполнить нагреваемую сторону ГВС и циркуляцию, выпустить воздух через "
                    "верхние точки и водоразборные краны.")
    start = ["Закрыть регулирующие клапаны вручную. Ослабить пружину регулятора перепада." if rdd else
             "Закрыть регулирующие клапаны вручную.",
             "Открыть арматуру на обратном трубопроводе ввода, затем медленно — на подающем: включают с обратного, "
             "отключают с подающего (п. 398).",
             "Выпустить воздух из сетевой части, осмотреть соединения под рабочим давлением.",
             "Записать давления и температуры на вводе и сравнить с режимной картой. Если P1 − P2 меньше указанного, "
             "остановиться и сообщить теплоснабжающей организации."]
    hydr = []
    if rdd:
        hydr.append(f"Открыть регулирующие клапаны полностью и сжимать пружину регулятора перепада до "
                    f"{f(hy.rdd_set, 0)} кПа между его точками отбора.")
    hydr += [f"Включить насосы, вывести {names} на расход из режимной карты: насосом с частотным регулированием или "
             "балансировочным клапаном. Мерить по перепаду на насосе и его характеристике.",
             "Проверить переключение на резервный насос: остановить рабочий, убедиться в пуске резервного."
             if any(c.pump_redundancy != "1" for c in m.circuits) else "Записать перепад на насосах."]
    if gvs and any(z.g_circ for z in hy.zones.values()):
        hydr.append("Выставить расход циркуляции ГВС по таблице раздела 4 при закрытом водоразборе.")
    heat = ["Перевести регулирующие клапаны в автоматический режим, ввести в контроллер график из раздела 3.",
            "Через 2–3 часа после выхода на режим сравнить температуры с графиком для фактической наружной.",
            "Тепловое испытание отопления — 7 часов: при положительной наружной температуре подача не ниже 60 °C, при "
            "отрицательной — не ниже 50 °C по графику; термостатические клапаны приборов открыты полностью "
            "(СП 73.13330.2016, п. 7.3.5)."]
    if gvs:
        heat.append(f"Проверить горячую воду: {f(m.gvs.t_hot, 0)} °C при наибольшем разборе и после его резкого "
                    "прекращения — перегрев не должен держаться.")
    final = ["Комплексное опробование под нагрузкой — не менее 24 часов непрерывно (Правила № 511, п. 106).",
             "За это время не реже раза в час записать показания приборов в столбец «Факт» раздела 5.",
             "Заполнить акт пусконаладочных работ (п. 107). С неустранёнными дефектами пускать нельзя (п. 108).",
             "Оставить в ИТП схему, эту инструкцию, оперативный журнал и журнал дефектов (п. 401)."]
    stop = ["Отключить насосы, перевести клапаны в ручной режим и закрыть.",
            "Закрыть арматуру на подающем трубопроводе ввода, затем на обратном (п. 398).",
            "При наружной температуре ниже 0 °C и остановке циркуляции слить воду из систем, чтобы они не замёрзли "
            "(п. 446). Сбрасываемая вода — не горячее 40 °C. Сетевую воду из подводящих сетей в приямок не сливать "
            "(СП 510.1325800.2022, п. 7.17)."]
    return [("До пуска", before), ("Испытания и промывка", test), ("Заполнение", fill),
            ("Включение по сетевой воде", start), ("Настройка расходов и давлений", hydr),
            ("Настройка температур", heat), ("Комплексное опробование", final), ("Отключение", stop)]


def _faults(sheet: Any) -> list[list[str]]:
    hy = sheet.hydro
    rows = [["Что видно", "Вероятная причина", "Что делать"],
            ["Расход из сети меньше расчётного, клапан открыт полностью", "мал перепад на вводе или засорён фильтр",
             "сравнить давление до и после фильтра; проверить P1 − P2"],
            ["Обратная вода сети горячее графика", "завышен расход сети, загрязнён теплообменник, мал расход контура",
             "проверить клапан и регулятор перепада, затем расход контура и перепад на теплообменнике"],
            ["Подача контура ниже графика", "мала τ1 или расход сети; загрязнён теплообменник",
             "сверить τ1 с графиком сети; сравнить расход с режимной картой"],
            ["Клапан часто открывается и закрывается", "велик перепад на клапане или резкие настройки регулятора",
             "снизить уставку перепада, увеличить время интегрирования"]]
    if any(cc.c.independent for cc in hy.circ.values()):
        rows += [["Давление контура падает, подпитка включается часто", "утечка или бак потерял давление азота",
                  "проверить систему и бак; норма утечки — 0,25 % объёма воды в час (Правила № 511, п. 442)"],
                 ["Срабатывает предохранительный клапан контура", "мал или неисправен бак, завышена подпитка",
                  "проверить давление азота и пределы подпитки"]]
    if hy.zones:
        rows += [["Горячая вода холоднее нормы утром и вечером", "не хватает расхода сети или площади",
                  "записать расход и температуры в часы разбора, сравнить со столбцом «Излом»"],
                 ["В стояках ночью остывает вода", "мал расход циркуляции", "выставить расход циркуляции заново"]]
    return rows


# ---------------------------------------------------------------------- документ
def _head(doc: Docx, sheet: Any, app_version: str) -> None:
    m, hy = sheet.model, sheet.hydro
    doc.p("РЕЖИМНАЯ КАРТА И ИНСТРУКЦИЯ ПО ПУСКУ", bold=True, center=True, size=32)
    doc.p("Индивидуальный тепловой пункт", center=True)
    doc.p(f"{m.project.code} · {m.project.object}", center=True, bold=True)
    doc.p(f"{m.project.organization} · {date.today().strftime('%d.%m.%Y')} · {m.version} · "
          f"ИТП-Конструктор {app_version}", center=True, italic=True, size=18)
    doc.h("1. Общие сведения")
    doc.table([["Показатель", "Значение"],
               ["Объект", ", ".join(x for x in (m.project.object, m.project.address) if x)],
               ["Отопление и вентиляция", "; ".join(
                   f"{module_title(hy, k)} — {f(cc.c.q_kw, 0)} кВт, "
                   f"{'через теплообменник' if cc.hx else 'зависимое присоединение'}" for k, cc in hy.circ.items())],
               ["Горячее водоснабжение", "; ".join(f"{z.name} — {f(z.q_max, 0)} кВт" for z in hy.zones.values())
                or "нет"],
               ["Расчётная наружная температура", f"{f(hy.t_design, 0)} °C"],
               ["Наибольший расход из сети", f"{f(hy.g_net, 2)} т/ч"]], [3500, 6000])
    doc.p("Значения — расчётные, по проекту. Фактические после наладки записываются в столбец «Факт» и утверждаются "
          "как режимная карта эксплуатации (Правила № 511, п. 32).")


def write(sheet: Any, path: Path, app_version: str) -> Path:
    doc, cols = Docx(), columns(sheet)
    _head(doc, sheet, app_version)
    w = 6100 // len(cols)
    doc.h("2. Режимная карта")
    doc.table(regime_table(sheet, cols), [3400] + [w] * len(cols))
    if not sheet.press.states:
        doc.p("Перепады на клапанах не посчитаны: нет давлений P1 и P2 по ТУ или длин труб.", italic=True, size=18)
    for c in cols:
        if c.own:
            doc.p(f"{c.title} — «{c.own.name}»", bold=True)
            own_regime(doc, c.own)
    doc.p("Допустимые отклонения на границе с тепловой сетью: среднесуточная температура подачи — 3 % от графика, "
          "давление в обратном трубопроводе — 0,05 МПа от договорного; среднесуточная температура обратной воды — не "
          "выше графика (Правила № 511, пп. 440, 441).", size=18)

    doc.h("3. Температурный график для контроллера")
    curve = curve_table(sheet)
    k = len(curve[0]) - 2
    doc.table(curve, [900, 900] + [7700 // k] * k)
    doc.p(f"График построен по формуле Соколова при {f(T_IN, 0)} °C в помещениях. t1 — уставка подачи контура.",
          size=18)

    doc.h("4. Уставки и настройки")
    doc.table(settings(sheet), [4000, 2300, 3200])

    doc.h("5. Показания приборов")
    rows = gauges(sheet, cols)
    if rows:
        n = 4100 // (len(cols) + 1)
        doc.table([["№", "Где стоит (по ходу воды)", "Ед.", *(c.title for c in cols), "Факт"]] + rows,
                  [500, 4300, 600] + [n] * (len(cols) + 1))
        doc.p("Давления — избыточные, при расчётных давлениях на вводе, без поправки на высоту установки манометра: "
              f"1 м высоты — {f(G_ACC, 1)} кПа. Прочерк — в этом режиме ветвь не работает или значение не "
              "рассчитывается.", size=18)
    else:
        doc.p("Показания не посчитаны: задайте помещение или длины труб и давления P1, P2.", italic=True)

    doc.h("6. Порядок пуска")
    for i, (title, steps) in enumerate(_steps(sheet), 1):
        if not steps:
            continue
        doc.h(f"6.{i}. {title}", 2)
        for j, s in enumerate(filter(None, steps), 1):
            doc.p(f"{j}. {s}")
        if title.startswith("Испытания"):
            table = tests(sheet)
            if len(table) > 1:
                doc.table(table, [2400, 1100, 1200, 1200, 1500, 2100])
                doc.p("Пробное давление не должно быть выше допустимого для оборудования и приборов отопления: сверить "
                      "с паспортами.", size=18)

    doc.h("7. Отклонения и причины")
    doc.table(_faults(sheet), [3000, 3000, 3500])
    doc.h("8. Подписи")
    sig = sheet.model.project.signatures or {}
    doc.table([["Составил", sig.get("Разраб.") or "", "Наладку выполнил", ""],
               ["Проверил", sig.get("ГИП") or "", "Принял в эксплуатацию", ""]], [1400, 3200, 2200, 2700], header=False)
    doc.p(f"Основание: {RULES}; СП 73.13330.2016; СП 510.1325800.2022.", size=18, italic=True)
    doc.save(path)
    return path
