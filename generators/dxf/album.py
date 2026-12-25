"""Комплект листов в одном DXF: общие данные, схема, спецификация, план, разрезы и аксонометрия ИТП.

Схема остаётся в начале координат модели (как в одиночном листе), остальные листы стоят рядом в ряд; для
печати каждому листу делается своя вкладка (emit.py). Оформление: ведомости и основная надпись — ГОСТ Р 21.101,
спецификация — форма 1 по ГОСТ 21.110.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from . import fontmetrics, roomplan, views
from .calcparams import f
from .drawing import Drawing, PolyP, TextP
from .geometry import Rect
from .leaders import Obstacles
from .sheetformat import (
    FRAME_O,
    L_MAIN,
    L_THIN,
    STAMP_H,
    STAMP_W,
    SheetFormat,
    by_name,
    frame,
)

GAP = 60.0                                # между листами в пространстве модели, мм
SMALL_H = 15.0                            # форма 6 — последующие листы
SPEC_COLS = (("Позиция", 20.0), ("Наименование и техническая характеристика", 130.0),
             ("Тип, марка, обозначение документа, опросного листа", 60.0), ("Код продукции", 35.0),
             ("Поставщик", 45.0), ("Ед. изме- рения", 20.0), ("Кол.", 20.0), ("Масса 1 ед., кг", 25.0),
             ("Примечание", 40.0))        # ГОСТ 21.110, форма 1 — 395 мм
LAYER_CLOUD = "ITP_IZM"


@dataclass
class Page:
    title: str
    fmt: SheetFormat
    d: Drawing                            # содержание листа; у схемы — пусто (она в sheet.all)
    small: bool = False                   # малая основная надпись (последующий лист того же документа)
    scheme: bool = False


def wrap(s: str, width: float, h: float = 2.5) -> list[str]:
    fm = fontmetrics.current()
    lines = [""]
    for w in s.split():
        while fm.width(w, h) > width and len(w) > 1:             # длинное слово — по знакам
            k = next((n for n in range(len(w) - 1, 0, -1) if fm.width(w[:n], h) <= width), 1)
            if lines[-1]:
                lines.append("")
            lines[-1], w = w[:k], w[k:]
            lines.append("")
        cand = (lines[-1] + " " + w).strip()
        if fm.width(cand, h) <= width or not lines[-1]:
            lines[-1] = cand
        else:
            lines.append(w)
    return [ln for ln in lines if ln] or [""]


def sheet_fmt(name: str) -> SheetFormat:
    fmt = by_name(name)
    assert fmt is not None
    return fmt


class Pen:
    def __init__(self, d: Drawing):
        self.d = d

    def line(self, a, b, thin: bool = False) -> None:
        self.d.polys.append(PolyP([a, b], L_THIN if thin else L_MAIN, "sheet"))

    def text(self, s: str, x: float, y: float, h: float = 2.5, align: str = "ML") -> None:
        if s:
            self.d.texts.append(TextP(s, (round(x, 3), round(y, 3)), h, align, "ITP_TEXT", {"kind": "sheet"}))

    def table(self, x0: float, y0: float, cols: list[tuple[str, float]], rows: list[list[str]], head: float = 15.0,
              row_h: float = 8.0, center: tuple[int, ...] = ()) -> float:
        """Таблица по ГОСТ: толстая шапка, строки 8 мм; длинный текст занимает несколько строк. Возвращает низ."""
        xs = [x0]
        for _, w in cols:
            xs.append(xs[-1] + w)
        self.line((x0, y0), (xs[-1], y0))
        self.line((x0, y0 - head), (xs[-1], y0 - head))
        for (title, w), x in zip(cols, xs, strict=False):
            ls = wrap(title, w - 2)
            for k, ln in enumerate(ls):
                self.text(ln, x + w / 2, y0 - head / 2 + (len(ls) - 1) * 1.8 - k * 3.6, 2.5, "MC")
        y = y0 - head
        for row in rows:
            cells = [wrap(str(v), cols[i][1] - 3) for i, v in enumerate(row)]
            n = max(len(c) for c in cells)
            for i, ls in enumerate(cells):
                for k, ln in enumerate(ls):
                    cx = xs[i] + cols[i][1] / 2 if i in center else xs[i] + 1.5
                    self.text(ln, cx, y - row_h * k - row_h / 2, 2.5, "MC" if i in center else "ML")
            for k in range(n):
                self.line((x0, y - row_h * (k + 1)), (xs[-1], y - row_h * (k + 1)), thin=True)
            y -= row_h * n
        for x in xs:
            self.line((x, y0), (x, y))
        self.line((x0, y), (xs[-1], y))
        return y


# ---------------------------------------------------------------------- листы
def spec_pages(spec: list[Any]) -> list[Page]:
    fmt = sheet_fmt("А3")
    items: list[tuple[list[str], int]] = []
    section = None
    for r in spec:
        if r.section != section:
            section = r.section
            items.append((["", section, "", "", "", "", "", "", ""], 1))
        row = [str(r.pos), r.name, r.marka, r.code, r.vendor, r.unit, str(r.qty), r.mass, r.note]
        n = max(len(wrap(v, SPEC_COLS[i][1] - 3)) for i, v in enumerate(row))
        items.append((row, n))
    top = fmt.inner.y1
    cap_first = int((top - 15 - FRAME_O - STAMP_H - 4) // 8)
    cap_next = int((top - 15 - FRAME_O - SMALL_H - 4) // 8)
    chunks: list[list[list[str]]] = [[]]
    left = cap_first
    for k, (row, n) in enumerate(items):
        # заголовок раздела не остаётся последней строкой листа
        need = n + (items[k + 1][1] if not row[0] and k + 1 < len(items) else 0)
        if need > left and chunks[-1]:
            chunks.append([])
            left = cap_next
        chunks[-1].append(row)
        left -= n
    out = []
    for k, rows in enumerate(chunks):
        d = Drawing()
        Pen(d).table(fmt.inner.x0, top, list(SPEC_COLS), rows, center=(0, 5, 6, 7))
        out.append(Page("Спецификация оборудования, изделий и материалов", fmt, d, small=k > 0))
    return out


def _plan_page(sheet: Any, plan: roomplan.Plan) -> Page:
    legend = roomplan.legend_rows(plan)
    names = ("А3", "А2", "А1")
    fmt, scale = sheet_fmt("А1"), 100
    for name in names:
        fmt = sheet_fmt(name)
        w = fmt.inner.x1 - fmt.inner.x0 - STAMP_W - 10
        h = fmt.inner.y1 - fmt.inner.y0 - 20
        scale = roomplan.scale_of(plan, w, h)
        if scale <= 50 or name == names[-1]:
            break
    k = 1000 / scale
    # место под проёмы и размеры слева и снизу
    x0 = fmt.inner.x0 + 0.9 * k + 22
    y1 = fmt.inner.y1 - 16 - 0.9 * k
    routes = [(p.route, sheet.pipe_layer(p.run.code), f"{p.run.code} DN {p.dn}")
              for p in (sheet.pipes.pipes if sheet.pipes else []) if len(p.route) > 1]
    if sheet.scene:                                       # подводки к бакам: на них тоже стоят опоры
        routes += [(plan.taps[t["tank"]].points, sheet.pipe_layer(t["code"]), f"{t['code']} DN {t['dn']}")
                   for t in sheet.scene["tubes"] if t.get("tank")]
    holds = sheet.scene["supports"] if sheet.scene else []
    d = roomplan.draw(plan, x0, y1 - plan.room.b * k, scale, routes, holds)
    if routes:                                            # без труб разрезов в комплекте нет
        d.extend(views.cut_marks(plan, x0, y1 - plan.room.b * k, scale))
    pen = Pen(d)
    pen.text(f"План ИТП. М 1:{scale}", fmt.inner.x0 + 6, fmt.inner.y1 - 7, 5.0)
    lx = fmt.inner.x1 - STAMP_W
    y = pen.table(lx, fmt.inner.y1 - 14, [("№", 12.0), ("Поз.", 14.0), ("Наименование", 99.0),
                                         ("Габариты L×B×H, мм", 60.0)], legend[1:], head=10.0, center=(0, 1))
    pen.text("Экспликация оборудования", lx, fmt.inner.y1 - 9, 3.5)
    notes = [f"1. Помещение {f(plan.room.l, 2)}×{f(plan.room.b, 2)} м, высота в свету {f(plan.room.h, 2)} м — "
             "по заданию инженера.",
             "2. Проходы — не менее 0,8 м, между насосом и щитом — 1,6 м (СП 510.1325800.2022, табл. Е.2)."]
    if any(i.guess for i in plan.items):
        notes.append("3. * — габариты до подбора оборудования, предварительные.")
    if routes:
        notes.append(f"{len(notes) + 1}. Трассы трубопроводов — предварительные, под потолком; выходы к системам — у "
                     "ближайшей стены, уточняются по разделам ОВ и ВК. Дренаж и воздушники не показаны.")
    if holds:
        notes.append(f"{len(notes) + 1}. Опоры труб: кружок — подвес к перекрытию, треугольник — кронштейн к стене, "
                     "квадрат — стойка на пол. Места предварительные, нагрузки — в задании АР/КР.")
    if not plan.ok:
        notes.append(f"{len(notes) + 1}. ВНИМАНИЕ: нарушений проходов и расстановки — {len(plan.problems)}.")
    y -= 8
    for s in notes:
        for ln in wrap(s, STAMP_W - 4):
            pen.text(ln, lx, y)
            y -= 4.5
    return Page("План ИТП. Расстановка оборудования", fmt, d)


VIEW_SCALES = (25, 40, 50, 100)           # крупнее — лучше: на 1:50 обвязка насосов уже сливается


def _fit(size: Any) -> tuple[SheetFormat, int]:
    """Лист и масштаб вида: сначала крупный масштаб, в нём — наименьший лист. size(масштаб) → варианты (ширина,
    высота), мм."""
    for scale in VIEW_SCALES:
        need = size(scale)
        for name in ("А3", "А2", "А1"):
            fmt = sheet_fmt(name)
            if any(w <= fmt.inner.x1 - fmt.inner.x0 - 10 and h <= fmt.inner.y1 - fmt.inner.y0 - 10 for w, h in need):
                return fmt, scale
    return sheet_fmt("А1"), VIEW_SCALES[-1]


def _section_page(sheet: Any, plan: roomplan.Plan, scene: dict) -> Page:
    """Разрезы — столбцом слева от основной надписи; не вошли — последний справа над ней."""
    cs = views.cuts(plan)
    gap, foot = 12.0, STAMP_H + 34

    def column(b: list[Rect]) -> tuple[float, float]:
        return max(r.x1 - r.x0 for r in b), sum(r.y1 - r.y0 + gap for r in b) - gap

    def size(scale: int) -> list[tuple[float, float]]:
        b = [views.bounds(views.section(plan, scene, c, scale, sheet.pipe_layer)) for c in cs]
        w, h = column(b)
        out = [(w + 14 + STAMP_W, h)]
        if len(b) > 1:
            (w1, h1), last = column(b[:-1]), b[-1]
            out.append((w1 + 14 + max(last.x1 - last.x0, STAMP_W), max(h1, last.y1 - last.y0 + gap + foot)))
        return out
    fmt, scale = _fit(size)
    d = Drawing()
    made = [views.section(plan, scene, c, scale, sheet.pipe_layer) for c in cs]
    boxes = [views.bounds(x) for x in made]
    x0, top = fmt.inner.x0 + 5, fmt.inner.y1 - 5
    w, h = size(scale)[0]
    aside = len(made) > 1 and (h > top - fmt.inner.y0 - 5 or w > fmt.inner.x1 - x0 - 5)
    y = top
    for v, r in list(zip(made, boxes, strict=True))[:-1 if aside else None]:
        d.extend(v.shifted(x0 - r.x0, y - r.y1))
        y -= r.y1 - r.y0 + gap
    y = fmt.inner.y0 + foot
    if aside:
        r = boxes[-1]
        d.extend(made[-1].shifted(x0 + column(boxes[:-1])[0] + 14 - r.x0, top - r.y1))
        y = min(y, top - (r.y1 - r.y0) - gap)
    pen = Pen(d)
    for s in (f"1. Масштаб 1:{scale}. Отметки — от чистого пола ИТП, м; у труб — по оси.",
              "2. Номера оборудования и положение секущих плоскостей — по плану ИТП.",
              "3. Трассы предварительные; изоляция, опоры, приборы, спускники и воздушники не показаны."):
        for ln in wrap(s, STAMP_W - 4):
            pen.text(ln, fmt.inner.x1 - STAMP_W, y)
            y -= 4.5
    names = ", ".join(f"{c.name}-{c.name}" for c in cs)
    return Page(f"Разрез{'ы' if len(cs) > 1 else ''} {names}", fmt, d)


def _axon_page(sheet: Any, plan: roomplan.Plan, scene: dict) -> Page:
    def size(scale: int) -> list[tuple[float, float]]:
        r = views.bounds(views.axonometry(plan, scene, scale, sheet.pipe_layer))
        return [(r.x1 - r.x0, r.y1 - r.y0 + STAMP_H + 24)]
    fmt, scale = _fit(size)
    v = views.axonometry(plan, scene, scale, sheet.pipe_layer)
    r = views.bounds(v)
    d = v.shifted(fmt.inner.x0 + 5 - r.x0, fmt.inner.y1 - 8 - r.y1)
    pen = Pen(d)
    y = fmt.inner.y0 + STAMP_H + 14
    for s in ("1. Фронтальная изометрия, без масштаба. Отметки осей труб — от чистого пола ИТП, м.",
              "2. Номера оборудования — по плану ИТП. Уклоны и опоры назначаются при рабочем проектировании трасс."):
        for ln in wrap(s, STAMP_W - 4):
            pen.text(ln, fmt.inner.x1 - STAMP_W, y)
            y -= 4.5
    return Page("Схема трубопроводов в аксонометрии", fmt, d)


def _general_page(sheet: Any, listing: list[tuple[str, str, str]]) -> Page:
    m, hy = sheet.model, sheet.hydro
    d = Drawing()
    pen = Pen(d)
    fmt = sheet_fmt("А2")
    x0, top = fmt.inner.x0 + 5, fmt.inner.y1 - 5
    pen.text("Ведомость рабочих чертежей основного комплекта", x0 + 92.5, top - 4, 3.5, "MC")
    y = pen.table(x0, top - 9, [("Лист", 15.0), ("Наименование", 140.0), ("Примечание", 30.0)],
                  [list(r) for r in listing], center=(0,))
    y -= 14
    pen.text("Ведомость ссылочных и прилагаемых документов", x0 + 92.5, y, 3.5, "MC")
    code = m.project.code
    refs = [["", "Ссылочные документы", ""],
            ["ГОСТ Р 21.101-2026", "Основные требования к проектной и рабочей документации", ""],
            ["ГОСТ 21.205-2016", "Условные обозначения элементов трубопроводных систем зданий и сооружений", ""],
            ["ГОСТ 21.206-2012", "Условные обозначения трубопроводов", ""],
            ["ГОСТ 21.208-2013", "Автоматизация технологических процессов. Обозначения условные приборов", ""],
            ["СП 510.1325800.2022", "Тепловые пункты и системы внутреннего теплоснабжения", "Изм. № 1"],
            ["СП 124.13330.2012", "Тепловые сети", ""],
            ["СП 61.13330.2012", "Тепловая изоляция оборудования и трубопроводов", ""],
            ["СП 131.13330.2025", "Строительная климатология", ""],
            ["", "Прилагаемые документы", ""],
            [f"{code}.РР", "Расчётная записка", ""], [f"{code}.ОЛ", "Опросные листы на оборудование", ""]]
    pen.table(x0, y - 5, [("Обозначение", 60.0), ("Наименование", 95.0), ("Примечание", 30.0)], refs)
    # правая часть: показатели и общие указания
    x1 = x0 + 200
    width = fmt.inner.x1 - 5 - x1
    pen.text("Основные показатели", x1 + width / 2, top - 4, 3.5, "MC")
    rows = [["Тепловая сеть (ввод)", "Т1/Т2", "", curve(m), f(hy.g_net, 2)]]
    for c in m.circuits:
        rows.append([c.name, "/".join(c.pipes), f(c.q_kw, 1), f"{f(c.t_supply, 0)}/{f(c.t_return, 0)}",
                     f(hy.circ[c.id].g_sec, 2)])
    for z in hy.zones.values():
        rows.append([z.name, f"{z.pipes['hot']}/{z.pipes['circ']}", f(z.q_max, 1),
                     f"{f(m.gvs.t_hot, 0)}/{f(m.gvs.t_cold_winter, 0)}", f(z.g_hot, 2)])
    total = sum(c.q_kw for c in m.circuits) + sum(z.q_max for z in hy.zones.values())
    rows.append(["Всего", "", f(total, 1), "", ""])
    y = pen.table(x1, top - 9, [("Система", width - 145), ("Трубопроводы", 35.0), ("Расход теплоты, кВт", 35.0),
                                ("Температуры, °C", 35.0), ("Расход воды, т/ч", 40.0)], rows, center=(1, 2, 3, 4))
    y -= 14
    pen.text("Общие указания", x1 + width / 2, y, 3.5, "MC")
    y -= 8
    for n, s in enumerate(general_notes(sheet), 1):
        for ln in wrap(f"{n}. {s}", width):
            pen.text(ln, x1, y)
            y -= 5
        y -= 1.5
    return Page("Общие данные", fmt, d)


def curve(m: Any) -> str:
    c = m.tech_conditions.network_curve or {}
    if not c.get("tau1"):
        return ""
    return f"{f(float(c['tau1']), 0)}/{f(float(c['tau2']), 0)}" if c.get("tau2") else f(float(c["tau1"]), 0)


def general_notes(sheet: Any) -> list[str]:
    """Общие указания — только то, что следует из данных проекта; остальное дописывает инженер."""
    m, hy, tc = sheet.model, sheet.hydro, sheet.model.tech_conditions
    extra = m.project.model_extra or {}
    out = []
    if extra.get("tu_no"):
        out.append(f"Основание для проектирования — технические условия {extra['tu_no']}"
                   + (f", {extra['tso']}" if extra.get("tso") else "") + ".")
    c = tc.network_curve or {}
    if c.get("tau1"):
        s = f"Температурный график тепловой сети {curve(m)} °C"
        if c.get("cutoff"):
            s += f" со срезкой {f(float(c['cutoff']), 0)} °C"
        if c.get("break_point"):
            s += f", точка излома {f(float(c['break_point']), 0)} °C"
        out.append(s + f"; расчётная температура наружного воздуха {f(hy.t_design, 0)} °C.")
    if tc.p1 is not None and tc.p2 is not None:
        out.append(f"Давление в точке подключения: P1 = {f(tc.p1, 2)} МПа, P2 = {f(tc.p2, 2)} МПа"
                   + (f", статическое {f(tc.pst, 2)} МПа" if tc.pst is not None else "") + ".")
    kinds = {"independent": "независимое, через теплообменник", "dependent": "зависимое, с насосом смешения",
             "direct": "зависимое, прямое"}
    for cc in m.circuits:
        kind = "independent" if cc.independent else cc.connection
        out.append(f"Присоединение «{cc.name}» — {kinds[kind]}; график {f(cc.t_supply, 0)}/{f(cc.t_return, 0)} °C.")
    if m.gvs:
        scheme = "двухступенчатая смешанная" if hy.two_stage else "одноступенчатая параллельная"
        zones = ", две зоны" if len(hy.zones) > 1 else ""
        out.append(f"Горячее водоснабжение — закрытая схема, {scheme}{zones}, {f(m.gvs.t_hot, 0)} °C, с циркуляцией.")
    if tc.rdd:
        where = "подающем" if tc.rdd_place == "supply" else "обратном"
        out.append(f"На {where} трубопроводе ввода — регулятор перепада давления, уставка {f(hy.rdd_set, 0)} кПа.")
    out += ["Трубопроводы ГВС и холодной воды — из оцинкованных труб на резьбе, без сварки по покрытию; "
            "арматура на них — коррозионностойкая (СП 510.1325800.2022, пп. 8.4.1, 8.4.6).",
            "Спускники — в низших, воздушники — в высших точках трубопроводов; на греющей воде воздушники — стальные "
            "шаровые краны (п. 8.4.10). Перед расширительным баком — кран, опломбированный в открытом положении "
            "(п. 8.6.5).",
            "Арматура и фланцы — в съёмной изоляции той же толщины, что на трубе (п. 8.7.3); окраска и кольца — по "
            "ГОСТ Р 71918-2024 (п. 8.7.4).",
            "Насосы — на виброизолирующих основаниях; трубы в проходах стен не заделывать жёстко (пп. 13.7, 13.8)."]
    out.append("Условные проходы, площади теплообменников и параметры насосов — по предварительному расчёту; "
               "до заказа оборудования уточняются по ответам производителей.")
    return out


def pages(sheet: Any) -> list[Page]:
    """Листы по порядку. Номера листов и основные надписи проставляются здесь же."""
    assert sheet.format is not None
    scheme = Page("Принципиальная схема", sheet.format, Drawing(), scheme=True)
    spec = spec_pages(sheet.spec)
    tail = []
    plan = sheet.plan
    if plan:
        tail.append(_plan_page(sheet, plan))
        scene = sheet.scene
        if scene and scene["tubes"]:
            tail += [_section_page(sheet, plan, scene), _axon_page(sheet, plan, scene)]
    listing: list[tuple[str, str, str]] = [("1", "Общие данные", ""), ("2", scheme.title, "")]
    first, last = 3, 2 + len(spec)
    listing.append((str(first) if first == last else f"{first}–{last}", spec[0].title, ""))
    listing += [(str(last + 1 + i), p.title, "") for i, p in enumerate(tail)]
    revs = sheet.model.revisions
    if revs:                              # изменение внесено на лист схемы — отметка в ведомости
        listing[1] = (listing[1][0], listing[1][1], "Изм. " + ", ".join(str(r.no) for r in revs[-3:]))
    out = [_general_page(sheet, listing), scheme, *spec, *tail]
    for n, p in enumerate(out, 1):
        info = {**sheet.stamp_info, "title": p.title, "sheet": str(n), "sheets": str(len(out)),
                "revisions": sheet.stamp_info.get("revisions") if p.scheme else []}
        fr = frame(p.fmt, info, small=p.small)
        if p.scheme:
            sheet.frame = fr
        else:
            p.d.extend(fr)
    return out


def offsets(ps: list[Page]) -> list[float]:
    """Сдвиг листов по X в пространстве модели: схема — в нуле, предыдущие — слева, следующие — справа."""
    k = next(i for i, p in enumerate(ps) if p.scheme)
    out = [0.0] * len(ps)
    x = 0.0
    for i in range(k - 1, -1, -1):
        x -= ps[i].fmt.w + GAP
        out[i] = x
    x = 0.0
    for i in range(k + 1, len(ps)):
        x += ps[i - 1].fmt.w + GAP
        out[i] = x
    return out


# ---------------------------------------------------------------------- изменения после выпуска
def _cloud(r: Rect) -> list[tuple[float, float]]:
    """Облако: дуги выпуклостью наружу по контуру прямоугольника (отрезками — их читает любая программа)."""
    pts: list[tuple[float, float]] = []
    corners = [(r.x0, r.y0), (r.x1, r.y0), (r.x1, r.y1), (r.x0, r.y1), (r.x0, r.y0)]
    for (ax, ay), (bx, by) in zip(corners, corners[1:], strict=False):
        L = math.hypot(bx - ax, by - ay)
        n = max(2, round(L / 6))
        ux, uy = (bx - ax) / L, (by - ay) / L
        s = L / n
        for k in range(n):
            cx, cy = ax + ux * s * (k + 0.5), ay + uy * s * (k + 0.5)
            for t in range(7):
                a = math.pi * t / 6
                along, out = -math.cos(a) * s / 2, math.sin(a) * s * 0.42
                pts.append((round(cx + ux * along + uy * out, 3), round(cy + uy * along - ux * out, 3)))
    pts.append(pts[0])
    return pts


def mark_changes(sheet: Any, busy: Obstacles) -> int:
    """Облака последнего изменения на схеме. Возвращает число участков (графа «Кол.уч.»).
    busy — занятые места: номер участка ставится там, где он ничего не закрывает."""
    revs = sheet.model.revisions
    if not revs:
        return 0
    last = revs[-1]
    keys = set(last.keys)
    man = sheet.man
    rects = [man.block(i.block).world_rect(i.pl).grow(3.5) for i in sheet.d.inserts if i.meta.get("key") in keys]
    merged = True
    while merged:                         # соседние элементы — одно облако
        merged = False
        for a in range(len(rects)):
            for b in range(a + 1, len(rects)):
                if rects[a].grow(2).overlaps(rects[b]):
                    rects[a] = rects[a].union(rects[b])
                    del rects[b]
                    merged = True
                    break
            if merged:
                break
    rects.sort(key=lambda r: (r.x0, -r.y1))
    sheet.extra_layers.setdefault("ИЗМ", LAYER_CLOUD)
    for r in rects:
        busy.add_rect(r)
    for n, r in enumerate(rects, 1):
        sheet.marks.polys.append(PolyP(_cloud(r), LAYER_CLOUD, "cloud"))
        s = f"{last.no}-{n}"              # номер изменения и участка в параллелограмме (ГОСТ Р 21.101)
        w = fontmetrics.current().width(s, 3.5) + 4
        w4 = w + 2
        places = [(px, py) for gap in (2, 6, 12, 20) for px, py in (
            (r.x1 + gap, r.y1 + gap), (r.x0 - w4 - gap, r.y1 + gap), (r.x1 + gap, r.y0 - 6 - gap),
            (r.x0 - w4 - gap, r.y0 - 6 - gap), ((r.x0 + r.x1 - w4) / 2, r.y1 + gap + 1),
            ((r.x0 + r.x1 - w4) / 2, r.y0 - 7 - gap))]
        x, y = next((p for p in places if not busy.collides([Rect(p[0], p[1], p[0] + w4, p[1] + 6)], [])), places[0])
        busy.add_rect(Rect(x, y, x + w4, y + 6))
        sheet.marks.polys.append(PolyP([(x, y), (x + w, y), (x + w + 2, y + 6), (x + 2, y + 6), (x, y)],
                                       LAYER_CLOUD, "cloud"))
        sheet.marks.texts.append(TextP(s, (x + 1 + w / 2, y + 3), 3.5, "MC", LAYER_CLOUD, {"kind": "cloud"}))
    return len(rects)
