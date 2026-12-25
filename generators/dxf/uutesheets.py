"""Чертежи проекта узла учёта (УУТЭ): отдельный комплект листов DXF по п. 44 Правил коммерческого учёта.

Общие данные, принципиальная схема ИТП, схема узла учёта с пломбами, план с приборами и кабелями, схема соединений,
монтажные схемы, спецификация. Числа — metering.py, записка — uute.py.
"""
from __future__ import annotations

import math
from dataclasses import replace
from itertools import pairwise
from pathlib import Path
from typing import Any

from . import metering, roomplan
from .album import Page, Pen, sheet_fmt, spec_pages, wrap
from .calcparams import f
from .drawing import Drawing, InsertP, PolyP
from .geometry import Placement, Rect
from .sheetformat import STAMP_H, STAMP_W, frame
from .spec import SpecRow

L_SIG = "ITP_SIGNAL"
Pt = tuple[float, float]
SHELVES = ((10, 6), (16, 3), (16, 11), (22, 7), (28, 13), (34, 3), (22, 16), (34, 20), (10, 16))   # вынос номера, мм


class _Draw(Pen):
    """Перо с линиями любых слоёв и размерами."""

    def way(self, pts: list[Pt], layer: str = "ITP_FORMAT_THIN") -> None:
        self.d.polys.append(PolyP([(round(x, 3), round(y, 3)) for x, y in pts], layer, "sheet"))

    def box(self, x0: float, y0: float, x1: float, y1: float, layer: str = "ITP_FORMAT") -> None:
        self.way([(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)], layer)

    def dim(self, x0: float, x1: float, y: float, text: str, up: float = 0.0) -> None:
        """Горизонтальный размер с засечками; up — откуда идут выносные линии."""
        for x in (x0, x1):
            self.way([(x, y - 1.5), (x, up or y + 1.5)])
            self.way([(x - 1.2, y - 1.2), (x + 1.2, y + 1.2)])
        self.way([(x0, y), (x1, y)])
        self.text(text, (x0 + x1) / 2, y + 2.2, 2.5, "MC")

    def seal(self, n: int, x: float, y: float) -> None:
        """Номер пломбы в квадрате."""
        self.box(x - 2.5, y - 2.5, x + 2.5, y + 2.5, "ITP_FORMAT_THIN")
        self.text(str(n), x, y, 2.5, "MC")

    def lines(self, items: list[str], x: float, y: float, width: float) -> float:
        for s in items:
            for ln in wrap(s, width):
                self.text(ln, x, y)
                y -= 4.5
            y -= 1
        return y


# ---------------------------------------------------------------------- листы
def _general(sheet: Any, root: Path, listing: list[tuple[str, str, str]]) -> Page:
    m, fmt, d = sheet.model, sheet_fmt("А3"), Drawing()
    pen = _Draw(d)
    x0, top = fmt.inner.x0 + 5, fmt.inner.y1 - 5
    pen.text("Ведомость рабочих чертежей", x0 + 82.5, top - 4, 3.5, "MC")
    y = pen.table(x0, top - 9, [("Лист", 15.0), ("Наименование", 120.0), ("Примечание", 30.0)],
                  [list(r) for r in listing], center=(0,))
    pen.text("Ведомость ссылочных и прилагаемых документов", x0 + 82.5, y - 10, 3.5, "MC")
    pen.table(x0, y - 15, [("Обозначение", 50.0), ("Наименование", 115.0)],
              [["ПП РФ № 1034", "Правила коммерческого учёта тепловой энергии, теплоносителя"],
               ["Приказ № 99/пр", "Методика осуществления коммерческого учёта тепловой энергии, теплоносителя"],
               ["СП 510.1325800.2022", "Тепловые пункты и системы внутреннего теплоснабжения"],
               ["ГОСТ 21.408-2013", "Правила выполнения рабочей документации автоматизации"],
               [f"{m.project.code}.УУТЭ.ПЗ", "Пояснительная записка"]])
    x1 = x0 + 180
    width = fmt.inner.x1 - 5 - x1
    pen.text("Общие указания", x1 + width / 2, top - 4, 3.5, "MC")
    lo, hi = metering.meter_range(sheet)
    a, b = sheet.scene["meters"][0]["times"] if sheet.scene and sheet.scene["meters"] else (5, 3)
    notes = [f"Узел учёта — на вводе в ИТП. Расчётная нагрузка {f(metering.load_total(sheet), 3)} Гкал/ч, расход "
             f"сетевой воды до {f(sheet.hydro.g_net, 2)} т/ч.",
             f"Расходомеры — DN {metering.meter_dn(sheet) or '—'}, диапазон {f(lo, 3)}–{f(hi, 1)} м³/ч.",
             f"Прямые участки до и после расходомера — не менее {a} и {b} DN; внутренний диаметр трубы на них — по "
             "руководству прибора. Расходомер всегда заполнен водой, сварка рядом с ним — только с монтажной вставкой.",
             "Гильзы термопреобразователей — до оси трубы, навстречу потоку или поперёк него; пара датчиков не "
             "разукомплектовывается.",
             "Перед датчиком давления — кран и трубка-петля; при горячей воде петлю заполнить водой до пуска.",
             "Спускники — на Т1 после расходомера, на Т2 — до него по ходу воды (п. 46 Правил).",
             "Приборы — в отдельном запираемом шкафу (п. 47 Правил); места пломб — на схеме узла учёта.",
             "Сигнальные кабели — экранированные, отдельно от силовых; экран заземлить со стороны шкафа."]
    pen.lines([f"{n}. {s}" for n, s in enumerate(notes, 1)], x1, top - 13, width)
    return Page("Общие данные", fmt, d)


def _elements(sheet: Any, code: str) -> list[Any]:
    """Арматура и приборы узла ввода слева направо: слева — тепловая сеть."""
    p = next((x for x in sheet.pipes.pipes if x.run.code == code
              and any(str(e.key).startswith("INLET.fe") for e in x.els)), None)
    els = [e for e in p.els if e.block and str(e.key).startswith("INLET.")] if p else []
    return els if code == "Т1" else els[::-1]


def _node(sheet: Any) -> Page:
    """Схема узла учёта: трубопроводы ввода, приборы, прямые участки, номера пломб."""
    fmt, d, man = sheet_fmt("А3"), Drawing(), sheet.man
    pen = _Draw(d)
    x0, x1 = fmt.inner.x0 + 22, fmt.inner.x1 - 18
    y_box = fmt.inner.y1 - 92
    nums = {t.split(" — ")[0]: int(n) for n, t, _ in metering.seals(sheet)}
    ds = {x.key: x for x in metering.devices(sheet)}
    ms = {m["key"]: m for m in (sheet.scene["meters"] if sheet.scene else [])}
    pen.text("Схема узла учёта тепловой энергии", x0 - 16, fmt.inner.y1 - 7, 5.0)
    calc = metering.marka(sheet, "INLET.heat_calc")
    pen.box(x0, y_box, x1, y_box + 14)
    pen.text("Шкаф учёта. Тепловычислитель ТВ" + (f" — {calc}" if calc else ""), (x0 + x1) / 2, y_box + 7, 3.5, "MC")
    pen.seal(nums["ТВ"], x1 - 6, y_box + 7)

    def signal(key: str, x: float, y: float, up: bool) -> None:
        pen.way([(x, y), (x, y_box if up else y_box + 14)], L_SIG)
        tag = ds[key].tag
        pen.text(tag, x + 1.5, y + (8 if up else -8), 2.5)
        pen.seal(nums[tag], x + (4.5 if not key.startswith("INLET.fe") else 4.5), y + (13 if up else -13))
    for code, y, up in (("Т1", y_box + 52, False), ("Т2", y_box - 38, True)):
        els = _elements(sheet, code)
        n = "1" if code == "Т1" else "2"
        layer = sheet.pipe_layer(code)
        gap = {f"INLET.fe{n}": 34.0}
        width = sum(man.block(e.block).world_rect(Placement((0, 0))).x1 + gap.get(e.key, 0.0) * 2 for e in els)
        free = (x1 - x0 - width) / (len(els) + 1)
        x, at = x0, x0
        for e in els:
            own, size = gap.get(e.key, 0.0), 8.0 if e.block == "ITP_GRYAZEVIK" else 6.0
            x += free + own
            back = code == "Т2"                              # вода идёт справа налево
            turn = back and e.block == "ITP_RASHODOMER"
            pl = Placement((round(x + size, 3), y), 180) if turn else Placement((round(x, 3), y))
            pen.way([(at, y), (x, y)], layer)
            d.inserts.append(InsertP(e.block, pl, {}, {}))
            if own:                                          # у расходомера сверху размеры: DN — со стороны сигнала
                pen.text(f"DN {e.dn}", x + size / 2 - 2, y + (6 if up else -6), 2.5, "MR")
            else:
                pen.text(f"DN {e.dn}", x + size / 2, y + (-6.5 if up else 6.5), 2.5, "MC")
            if own:
                m = ms.get(e.key)
                a, b = m["times"] if m else (5, 3)
                before, after = (x + size, x + size + own * 0.55) if back else (x - own, x)
                pen.dim(before, after, y - 14 if up else y + 13, f"≥ {a} DN", y)
                before, after = (x - own, x) if back else (x + size, x + size + own * 0.45)
                pen.dim(before, after, y - 14 if up else y + 13, f"≥ {b} DN", y)
                signal(e.key, x + size / 2, y + (3 if up else -3), up)
                step = x + size + own * (0.7 if back else 0.6)
                for k, tag in enumerate(("te", "pe") if not back else ("pe", "te")):
                    key = f"INLET.{tag}{n}"
                    if key in ds:
                        sx = step + 14.0 * k
                        pen.way([(sx, y), (sx, y + (2.5 if up else -2.5))], "ITP_FORMAT")
                        signal(key, sx, y + (2.5 if up else -2.5), up)
            x += size + own
            at = x - own
        pen.way([(at, y), (x1, y)], layer)
        dn = next((p.dn for p in sheet.pipes.pipes if p.run.code == code and any(
            str(e.key).startswith("INLET.fe") for e in p.els)), None)
        pen.text(f"{code}  DN {dn}" if dn else code, x0 - 1, y + 3.5, 3.5)
        pen.text("из тепловой сети →" if code == "Т1" else "← в тепловую сеть", x0 - 1, y + 8.5, 2.5)
        pen.text("в ИТП →" if code == "Т1" else "← из ИТП", x1 - 1, y - 4, 2.5, "MR")
    if "MU.mu_meter" in ds:                                  # счётчик подпитки — отдельной веткой
        y, x = y_box - 74, x0 + 40
        pen.way([(x - 30, y), (x, y)], sheet.pipe_layer("Т2"))
        d.inserts.append(InsertP("ITP_VODOSCHETCHIK", Placement((x, y)), {}, {}))
        pen.way([(x + 6, y), (x + 40, y)], sheet.pipe_layer("Т2"))
        pen.text("Т2, подпитка независимых контуров →", x - 30, y - 5, 2.5)
        pen.way([(x + 3, y + 2), (x + 3, y + 8), (x0 - 10, y + 8), (x0 - 10, y_box + 7), (x0, y_box + 7)], L_SIG)
        pen.text("FE3", x + 5, y + 5, 2.5)
        pen.seal(nums["FE3"], x + 16, y + 5)
    y = pen.table(fmt.inner.x0 + 5, fmt.inner.y0 + 74, [("Пломба", 16.0), ("Место", 88.0), ("Что пломбируется", 92.0)],
                  [list(r) for r in metering.seals(sheet)], head=8.0, row_h=5.5, center=(0,))
    pen.text("Номер в квадрате — место пломбы.", fmt.inner.x1 - STAMP_W, fmt.inner.y0 + STAMP_H + 12)
    pen.text("Манометры, термометры и спускники — на принципиальной схеме.", fmt.inner.x1 - STAMP_W,
             fmt.inner.y0 + STAMP_H + 7)
    return Page("Схема узла учёта. Схема пломбирования", fmt, d)


def _window(plan: Any, box: Any) -> Rect:
    """Что показать крупно: узел ввода со шкафом учёта и полем вокруг, м."""
    it = next(i for i in plan.items if i.key == "INLET")
    r = Rect(*it.rect).union(Rect(*box[0])) if box else Rect(*it.rect)
    room, edge = plan.room, 0.35
    return Rect(max(-0.3, r.x0 - edge), max(-0.3, r.y0 - edge), min(room.l + 0.3, r.x1 + edge + 0.3),
                min(room.b + 0.3, r.y1 + edge))


def _cut(d: Drawing, r: Rect) -> Drawing:
    """Часть чертежа внутри прямоугольника: линии обрезаются, надписи — только целиком внутри."""
    out = Drawing()
    for p in d.polys:
        for (ax, ay), (bx, by) in p.segments():
            t0, t1 = 0.0, 1.0
            for v, lo, hi, dv in ((ax, r.x0, r.x1, bx - ax), (ay, r.y0, r.y1, by - ay)):
                if abs(dv) < 1e-9:
                    if not lo <= v <= hi:
                        t1 = -1.0
                    continue
                a, b = sorted(((lo - v) / dv, (hi - v) / dv))
                t0, t1 = max(t0, a), min(t1, b)
            if t1 - t0 > 1e-6:
                out.polys.append(PolyP([(round(ax + (bx - ax) * t, 3), round(ay + (by - ay) * t, 3)) for t in (t0, t1)],
                                       p.layer, p.kind))
    for t in d.texts:
        q = t.rect()
        if r.x0 <= q.x0 and q.x1 <= r.x1 and r.y0 <= q.y0 and q.y1 <= r.y1:
            out.texts.append(t)
    return out


def _view(sheet: Any, ds: list[Any], box: Any, routes: list[Any], scale: int, zero: Pt, numbered: set[int]) -> Drawing:
    """План с приборами, шкафом и кабелями; numbered — какие приборы подписать номером."""
    plan, k, (x0, y0) = sheet.plan, 1000 / scale, zero
    d = roomplan.draw(plan, x0, y0, scale, routes)
    pen = _Draw(d)

    def P(x: float, y: float) -> Pt:
        return x0 + x * k, y0 + y * k
    if box:
        r = box[0]
        (a, b), (c, e) = P(r[0], r[1]), P(r[2], r[3])
        pen.box(a, b, c, e)
        pen.way([(a, b), (c, e)])
        for _, at in ds:
            pen.way([P(p[0], p[1]) for p in metering.cable(at, box)], L_SIG)
        out = 1 if box[1] == "W" else -1 if box[1] == "E" else 0
        cx, cy = (a + c) / 2, (b + e) / 2
        pen.text("ШУ", cx + out * ((c - a) / 2 + 5), cy if out else (e + 4 if box[1] == "S" else b - 4), 3.5, "MC")
    busy: list[Pt] = []
    walls = [(P(*a), P(*b)) for r, _, _ in routes for a, b in pairwise(r)]
    x1, y1 = P(plan.room.l, plan.room.b)
    for n, (_, at) in enumerate(ds, 1):                        # номер прибора на полке, полки не сталкиваются
        px, py = P(at[0], at[1])
        pen.way([(px - 0.9, py - 0.9), (px + 0.9, py + 0.9)], "ITP_FORMAT")
        pen.way([(px - 0.9, py + 0.9), (px + 0.9, py - 0.9)], "ITP_FORMAT")
        if n not in numbered:
            continue
        spots = [(px + sx * gx, py + sy * gy) for gx, gy in SHELVES for sx in (1, -1) for sy in (1, -1)]
        good = [s for s in spots if x0 + 6 < s[0] < x1 - 6 and y0 + 3 < s[1] < y1 - 3
                and all(abs(s[0] - q[0]) > 7 or abs(s[1] - q[1]) > 4.5 for q in busy)]
        clean = [s for s in good if not any(Rect(min(s[0], s[0] + (5 if s[0] > px else -5)), s[1] - 2,
                                                max(s[0], s[0] + (5 if s[0] > px else -5)), s[1] + 2)
                                            .hits_segment(a, b, 0.0) for a, b in walls)]
        tx, ty = (clean or good or spots)[0]
        busy.append((tx, ty))
        pen.way([(px, py), (tx, ty - 1.8), (tx + (5 if tx > px else -5), ty - 1.8)])
        pen.text(str(n), tx + (2.5 if tx > px else -2.5), ty, 2.5, "MC")
    return d


def _plan(sheet: Any) -> Page | None:
    """План ИТП: приборы узла учёта, шкаф и кабели."""
    plan, scene = sheet.plan, sheet.scene
    if not plan or not scene or not scene["meters"]:
        return None
    ds = [(x, x.at) for x in metering.devices(sheet) if x.at]
    names = ("А3", "А2", "А1")
    fmt, scale = sheet_fmt("А3"), 50
    for name in names:
        fmt = sheet_fmt(name)
        scale = roomplan.scale_of(plan, fmt.inner.x1 - fmt.inner.x0 - STAMP_W - 10, fmt.inner.y1 - fmt.inner.y0 - 20)
        if scale <= 50 or name == names[-1]:
            break
    k = 1000 / scale
    x0, y1 = fmt.inner.x0 + 0.9 * k + 22, fmt.inner.y1 - 16 - 0.9 * k
    y0 = y1 - plan.room.b * k
    keys = {m["key"] for m in scene["meters"]}
    routes = [(p.route, sheet.pipe_layer(p.run.code), f"{p.run.code} DN {p.dn}") for p in sheet.pipes.pipes
              if len(p.route) > 1 and any(e.key in keys or e.key == "MU.mu_meter" for e in p.els)]
    box = metering.cabinet(sheet)
    near = _window(plan, box)
    area = Rect(fmt.inner.x0 + 12, fmt.inner.y0 + 6, fmt.inner.x1 - STAMP_W - 6, y0 - 0.9 * k - 26)
    part = next((s for s in (20, 25) if (near.x1 - near.x0) * 1000 / s <= area.x1 - area.x0
                 and (near.y1 - near.y0) * 1000 / s <= area.y1 - area.y0), 0)
    inside = {n for n, (_, at) in enumerate(ds, 1) if part and near.x0 < at[0] < near.x1 and near.y0 < at[1] < near.y1}
    d = _view(sheet, ds, box, routes, scale, (x0, y0), set(range(1, len(ds) + 1)) - inside)
    pen = _Draw(d)
    if part:                                                   # узел ввода крупно: на общем плане приборы сливаются
        q = 1000 / part
        big = _view(sheet, ds, box, routes, part, (area.x0 - near.x0 * q, area.y0 - near.y0 * q), inside)
        frame_ = Rect(area.x0, area.y0, area.x0 + (near.x1 - near.x0) * q, area.y0 + (near.y1 - near.y0) * q)
        d.extend(_cut(big, frame_))
        pen.way([(frame_.x0, frame_.y0), (frame_.x1, frame_.y0), (frame_.x1, frame_.y1), (frame_.x0, frame_.y1),
                 (frame_.x0, frame_.y0)])
        pen.text(f"Фрагмент 1. М 1:{part}", frame_.x0, frame_.y1 + 5, 3.5)
        pen.box(x0 + near.x0 * k, y0 + near.y0 * k, x0 + near.x1 * k, y0 + near.y1 * k, "ITP_FORMAT_THIN")
        pen.text("Фрагмент 1", x0 + near.x1 * k + 2, y0 + near.y0 * k + 2.5)
    pen.text(f"План узла учёта. М 1:{scale}", fmt.inner.x0 + 6, fmt.inner.y1 - 7, 5.0)
    lx = fmt.inner.x1 - STAMP_W
    pen.text("Приборы узла учёта", lx, fmt.inner.y1 - 9, 3.5)
    y = pen.table(lx, fmt.inner.y1 - 14, [("№", 10.0), ("Обозн.", 16.0), ("Прибор, место", 84.0), ("Отметка, м", 25.0),
                                         ("Кабель, м", 25.0), ("X; Y, м", 25.0)],
                  [[str(n), x.tag, f"{x.name}, {x.place}", f(at[2], 2), str(x.length or "—"),
                    f"{f(at[0], 2)}; {f(at[1], 2)}"] for n, (x, at) in enumerate(ds, 1)], head=10.0, row_h=6.0,
                  center=(0, 1, 3, 4, 5))
    notes = ["1. ШУ — шкаф учёта с тепловычислителем, низ на отметке "
             f"{f(metering.CASE_Z, 1)} м; размеры {f(metering.CASE[0], 1)}×{f(metering.CASE[1], 2)}×"
             f"{f(metering.CASE[2], 1)} м — предварительные." if box else "1. Места для шкафа учёта у стены нет: "
             "освободите стену или увеличьте помещение.",
             f"2. Кабели — по стенам и потолку на отметке не ниже {f(metering.TRAY_Z, 1)} м, показаны условно. Длина "
             f"— с "
             "запасом 15 %.", "3. Координаты — от левого нижнего угла помещения."]
    pen.lines(notes, lx, y - 7, STAMP_W - 4)
    return Page("План узла учёта. Приборы и кабели", fmt, d)


def _wiring(sheet: Any) -> Page:
    """Схема соединений внешних проводок."""
    fmt, d = sheet_fmt("А3"), Drawing()
    pen = _Draw(d)
    ds = metering.devices(sheet)
    x0, top = fmt.inner.x0 + 8, fmt.inner.y1 - 20
    pen.text("Схема соединений внешних проводок", fmt.inner.x0 + 6, fmt.inner.y1 - 7, 5.0)
    step, h, right, W = 20.0, 13.0, fmt.inner.x1 - 90, 104.0
    ports = {"FE": "V", "TE": "t", "PT": "P"}
    bottom = top - step * (len(ds) - 1) - h
    pen.box(right, bottom - 34, right + 80, top + 2)
    calc = metering.marka(sheet, "INLET.heat_calc")
    pen.text("Тепловычислитель ТВ", right + 40, bottom - 10, 3.5, "MC")
    if calc:
        pen.text(calc, right + 40, bottom - 16, 3.5, "MC")
    for n, x in enumerate(ds, 1):
        y = top - step * (n - 1)
        pen.box(x0, y - h, x0 + W, y)
        pen.text(f"{x.tag}  {x.name}", x0 + 2, y - 3.5, 3.5)
        pen.text(x.place + (f", {x.marka}" if x.marka else ""), x0 + 2, y - 9.5)
        wires = int(x.cores.split("×")[0])
        for k in range(wires):
            yy = y - 2.5 - k * (h - 5) / (wires - 1)
            pen.way([(x0 + W, yy), (x0 + W + 12, yy), (x0 + W + 16, y - h / 2)], L_SIG)
            pen.way([(right - 18, y - h / 2), (right - 14, yy), (right, yy)], L_SIG)
        pen.way([(x0 + W + 16, y - h / 2), (right - 18, y - h / 2)], L_SIG)
        mid = (x0 + W + right - 2) / 2
        size = f"L = {x.length} м" if x.length else "L — по месту"
        pen.text(f"{n}   {x.cores}   {size}", mid, y - h / 2 + 2.5, 2.5, "MC")
        pen.text(f"вход {ports[x.tag[:2]]}{x.tag[-1]}", right + 3, y - h / 2, 3.5)
        pen.text(x.signal, right + 26, y - h / 2, 2.5)
    y = bottom - 22
    pen.box(x0, y - h, x0 + W, y)
    pen.text("Блок питания, ~230 В", x0 + 2, y - 3.5, 3.5)
    pen.text("расходомеров, датчиков давления, вычислителя", x0 + 2, y - 9.5)
    pen.way([(x0 + W, y - h / 2), (right, y - h / 2)], L_SIG)
    pen.text("питание — по руководствам приборов", (x0 + W + right) / 2, y - h / 2 + 2.5, 2.5, "MC")
    pen.lines(["1. Номера клемм и полярность — по руководствам принятых приборов.",
               "2. Экраны заземлить со стороны шкафа учёта; корпуса расходомеров соединить с трубопроводом и системой "
               "уравнивания потенциалов.", "3. Выход для передачи данных: "
               + (sheet.model.metering.remote or "по требованиям ТСО") + "."],
              fmt.inner.x1 - STAMP_W, fmt.inner.y0 + STAMP_H + 24, STAMP_W - 4)
    return Page("Схема соединений внешних проводок", fmt, d)


def _mount(sheet: Any) -> Page:
    """Монтажные схемы расходомера, термопреобразователя и датчика давления."""
    fmt, d = sheet_fmt("А3"), Drawing()
    pen = _Draw(d)
    ms = sheet.scene["meters"] if sheet.scene else []
    dn = metering.meter_dn(sheet) or 50
    a, b = ms[0]["times"] if ms else (5, 3)
    pipe = ms[0]["pipe"] if ms else dn
    size = round(ms[0]["len"] * 1000) if ms else None
    pen.text("Монтажные схемы", fmt.inner.x0 + 6, fmt.inner.y1 - 7, 5.0)
    x, y = fmt.inner.x0 + 14, fmt.inner.y1 - 62                                  # расходомер
    pen.text("Расходомер на трубопроводе", x, y + 42, 3.5)
    big, small = 13.0, 8.0 if pipe != dn else 13.0
    for s in (1, -1):
        pen.way([(x, y + s * big), (x + 40, y + s * big), (x + 55, y + s * small), (x + 125, y + s * small)],
                "ITP_FORMAT")
        pen.way([(x + 165, y + s * small), (x + 220, y + s * small), (x + 235, y + s * big), (x + 275, y + s * big)],
                "ITP_FORMAT")
    pen.way([(x - 3, y), (x + 278, y)])
    for fx in (125, 161):
        pen.box(x + fx, y - small - 6, x + fx + 4, y + small + 6)
    pen.box(x + 129, y - small - 3, x + 161, y + small + 3)
    pen.box(x + 137, y + small + 3, x + 153, y + small + 16)
    pen.text("FE", x + 145, y + small + 9.5, 3.5, "MC")
    pen.dim(x + 55, x + 125, y - 24, f"≥ {a} DN = {f(a * dn, 0)} мм", y - small)
    pen.dim(x + 165, x + 220, y - 24, f"≥ {b} DN = {f(b * dn, 0)} мм", y - small)
    pen.dim(x + 125, x + 165, y - 24, f"L = {size} мм" if size and ms[0]["marka"] else "L — по паспорту", y - small - 6)
    pen.text(f"DN {pipe}", x + 20, y + big + 3, 2.5, "MC")
    pen.text(f"DN {dn}", x + 90, y + small + 3, 2.5, "MC")
    pen.text(f"DN {pipe}", x + 255, y + big + 3, 2.5, "MC")
    if pipe != dn:
        pen.text(f"переход {pipe}×{dn}", x + 53, y - big - 4, 2.5, "MR")
    pen.text("поток воды →", x + 2, y + 3, 2.5)
    x, y = fmt.inner.x0 + 34, fmt.inner.y1 - 172                                # термопреобразователь
    pen.text("Термопреобразователь в гильзе", x - 20, y + 62, 3.5)
    for s in (20, -20):
        pen.way([(x - 20, y + s), (x + 60, y + s)], "ITP_FORMAT")
    pen.way([(x - 23, y), (x + 63, y)])
    pen.box(x + 13, y + 20, x + 27, y + 32)
    pen.box(x + 17, y - 4, x + 23, y + 32)
    pen.box(x + 14, y + 32, x + 26, y + 37)
    pen.way([(x + 20, y - 2), (x + 20, y + 40)], "ITP_FORMAT")
    pen.box(x + 11, y + 40, x + 29, y + 50)
    pen.text("TE", x + 20, y + 45, 3.5, "MC")
    for note, tx, ty in (("бобышка", 27, 26), ("гильза, масло или теплопроводная паста", 23, 8),
                      ("конец — за осью трубы", 23, -4)):
        up = 4 if ty > 0 else -4
        pen.way([(x + tx, y + ty), (x + tx + 14, y + ty + up), (x + tx + 18, y + ty + up)])
        pen.text(note, x + tx + 19, y + ty + up)
    x = fmt.inner.x0 + 170                                                     # датчик давления
    pen.text("Датчик давления", x - 10, y + 62, 3.5)
    for s in (8, -20):
        pen.way([(x - 10, y + s), (x + 80, y + s)], "ITP_FORMAT")
    pen.way([(x - 13, y - 6), (x + 83, y - 6)])
    pen.way([(x + 20, y + 8), (x + 20, y + 14)], "ITP_FORMAT")
    pen.way([(x + 16, y + 14), (x + 24, y + 20), (x + 24, y + 14), (x + 16, y + 20), (x + 16, y + 14)], "ITP_FORMAT")
    pen.way([(x + 20, y + 20), (x + 20, y + 26)], "ITP_FORMAT")
    pen.way([(x + 20 + 6 * math.sin(t * math.pi / 12), y + 32 - 6 * math.cos(t * math.pi / 12)) for t in range(25)],
            "ITP_FORMAT")
    pen.way([(x + 20, y + 38), (x + 20, y + 44)], "ITP_FORMAT")
    pen.box(x + 13, y + 44, x + 27, y + 56)
    pen.text("PT", x + 20, y + 50, 3.5, "MC")
    for note, tx, ty in (("кран шаровой DN 15 с пломбой", 24, 17), ("трубка-петля, заполнить водой", 26, 33),
                      ("датчик, резьба М20×1,5", 27, 50)):
        pen.way([(x + tx, y + ty), (x + tx + 10, y + ty)])
        pen.text(note, x + tx + 11, y + ty)
    lx = fmt.inner.x1 - STAMP_W
    pen.lines(["1. Без масштаба. Внутренний диаметр прямых участков, моменты затяжки и заземление — по руководству "
               "расходомера.",
               "2. На время сварки, промывки и поверки ставить монтажную вставку"
               + (f" длиной {size} мм" if size else "") + " (п. 48 Правил).",
               "3. Датчики — за прямым участком: на Т1 после расходомера, на Т2 перед ним по ходу воды.",
               "4. На горизонтальной трубе электронный блок расходомера — вверх или в сторону, не вниз."],
              lx, fmt.inner.y0 + STAMP_H + 34, STAMP_W - 4)
    return Page("Монтажные схемы", fmt, d)


def spec(sheet: Any, root: Path) -> list[SpecRow]:
    """Спецификация узла учёта: приборы — как в общей спецификации ИТП, к ним монтажные изделия и кабели."""
    ds = metering.devices(sheet)
    out: list[SpecRow] = []
    kip, mat = "Приборы узла учёта", "Монтажные изделия и материалы"

    def add(section: str, name: str, qty: int, marka: str = "", vendor: str = "", unit: str = "шт", note: str = "",
            mass: str = "") -> None:
        out.append(SpecRow(len(out) + 1, section, name, marka, "", vendor, unit, qty, mass, note))

    def eq(key: str) -> dict[str, str]:
        return sheet.model.equipment.get(key, {})
    dn = metering.meter_dn(sheet)
    has = {x.key for x in ds}
    for keys, name in ((("INLET.heat_calc",), "Тепловычислитель"),
                       (("INLET.fe1", "INLET.fe2"), f"Расходомер электромагнитный DN {dn or '—'}"),
                       (("INLET.te1", "INLET.te2"), "Термопреобразователь сопротивления, комплект из двух"),
                       (("INLET.pe1", "INLET.pe2"), "Преобразователь избыточного давления"),
                       (("MU.mu_meter",), "Счётчик воды с импульсным выходом, подпитка")):
        real = [k for k in keys if k in has or k == "INLET.heat_calc"]
        if not real:
            continue
        x = eq(real[0])
        pair = "комплект" in name
        add(kip, name, 1 if pair else len(real), x.get("MARKA", ""), x.get("ZAVOD", ""), "компл." if pair else "шт",
            "" if x.get("MARKA") else "подобрать", x.get("MASSA", ""))
    add(kip, "Блок питания приборов узла учёта, ~230 В", 1, note="напряжение — по приборам")
    add(kip, f"Шкаф учёта навесной, запираемый, {f(metering.CASE[0] * 1000, 0)}×{f(metering.CASE[2] * 1000, 0)}×"
             f"{f(metering.CASE[1] * 1000, 0)} мм, IP54", 1, note="размеры предварительные")
    size = round(sheet.scene["meters"][0]["len"] * 1000) if sheet.scene and sheet.scene["meters"] else None
    add(mat, f"Вставка монтажная DN {dn or '—'} вместо расходомера" + (f", L = {size} мм" if size else ""), 2,
        note="п. 48 Правил")
    add(mat, "Гильза защитная термопреобразователя с бобышкой", 2, note="длина — по диаметру трубы")
    add(mat, "Кран шаровой DN 15 и трубка-петля для датчика давления", 2, unit="компл.")
    for cores in dict.fromkeys(x.cores for x in ds):
        ls = [x.length for x in ds if x.cores == cores]
        total = int(sum(v or 0 for v in ls))
        add(mat, f"Кабель сигнальный экранированный, {cores.replace(', экран', '')} мм²", total or 1, unit="м",
            note="" if all(ls) else "длина — по месту")
    return out


def build(sheet: Any, root: Path) -> Any:
    """Схема ИТП с комплектом листов УУТЭ — готова для emit.build_doc(album=True)."""
    code = f"{sheet.model.project.code}.УУТЭ"
    plan = _plan(sheet)
    scheme = Page("Принципиальная схема ИТП с узлом учёта", sheet.format, Drawing(), scheme=True)
    tail = [_node(sheet), *([plan] if plan else []), _wiring(sheet), _mount(sheet), *spec_pages(spec(sheet, root))]
    listing = [("1", "Общие данные", ""), ("2", scheme.title, ""),
               *((str(n), p.title, "") for n, p in enumerate(tail, 3) if not p.small)]
    ps = [_general(sheet, root, listing), scheme, *tail]
    fr = sheet.frame
    for n, p in enumerate(ps, 1):
        info = {**sheet.stamp_info, "code": code, "section": "Узел учёта тепловой энергии", "title": p.title,
                "sheet": str(n), "sheets": str(len(ps)), "revisions": []}
        if p.scheme:
            fr = frame(p.fmt, info)
        else:
            p.d.extend(frame(p.fmt, info, small=p.small))
    return replace(sheet, frame=fr, pages=ps, marks=Drawing())

