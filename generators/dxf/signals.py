"""Линии связи автоматики с разрывом (ГОСТ 21.408-2013, развёрнутый способ).

П. 5.3.6.2: приборы, не связанные с оборудованием и трубопроводами, — в прямоугольнике «Приборы местные» внизу
схемы, под ним — прямоугольники щитов, у каждого заголовок. П. 5.3.6.4: при сложном расположении линии связи
разрывают, разрывы нумеруют арабскими цифрами по порядку в прямоугольнике. П. 5.3.6.3: позиция — в нижней части
обозначения прибора или справа от него. П. 5.3.6.5: на линиях измеряемых величин — предельное рабочее значение.
"""
from __future__ import annotations

import math
from typing import TYPE_CHECKING

from . import fontmetrics
from .drawing import InsertP, PolyP, TextP
from .geometry import Placement, Point, Rect, rnd

if TYPE_CHECKING:
    from .assemble import Sheet

LAYER = "ITP_SIGNAL"             # всё оформление линий связи: скрывается слоем «Автоматика»
STUB, STUB_NO = 1.8, 3.6         # от прибора до обрыва линии и до середины цифры, мм
TITLE_W, SYMBOL_W, LOCAL_W = 32.0, 40.0, 18.0     # графа заголовка, места под обозначение щита и местный прибор
PITCH, ROW_H = 7.0, 14.0         # шаг линий и высота прямоугольника
VALUES = {"TE": "Температура среды", "PT": "Рабочее давление", "FE": "Расходы по режимам"}
TARGETS = (("heatmeter", "ITP_TEPLOVYCH", "Узел учёта"), ("controller", "ITP_KONTROLLER", "Щит автоматики"))


def _line(sheet: Sheet, a: Point, b: Point) -> None:
    sheet.d.polys.append(PolyP([rnd(a), rnd(b)], LAYER, "signal"))


def _number(sheet: Sheet, n: int, at: Point) -> None:
    sheet.d.texts.append(TextP(str(n), rnd(at), 2.5, "MC", LAYER, {"kind": "signal_no"}))


def _devices(sheet: Sheet, target: str) -> list[InsertP]:
    """Приборы в порядке линий: по модулям сверху вниз, внутри модуля слева направо."""
    order = {m: n for n, m in enumerate(sorted(sheet.module_boxes, key=lambda m: -sheet.module_boxes[m].y1))}
    items = [i for i in sheet.d.inserts if i.meta.get("sig_to") == target and not i.meta.get("in_strip")]
    return sorted(items, key=lambda i: (order.get(i.meta["module"], len(order)), i.pl.insert[0], -i.pl.insert[1]))


def number_lines(sheet: Sheet) -> None:
    """У каждого прибора — короткий отрезок линии связи и номер разрыва."""
    n = 0
    for target, block, _ in TARGETS:
        if not any(i.block == block for i in sheet.d.inserts):
            continue
        for ins in _devices(sheet, target):
            n += 1
            ins.meta["signal_no"] = n
            port = sheet.man.block(ins.block).ports["sig"]
            p, d = ins.pl.point(port.pos), ins.pl.direction(port.dir)
            _line(sheet, p, (p[0] + d[0] * STUB, p[1] + d[1] * STUB))
            _number(sheet, n, (p[0] + d[0] * STUB_NO, p[1] + d[1] * STUB_NO))


def limit_value(ins: InsertP) -> str:
    """Предельное рабочее значение измеряемой величины — из расчёта; у исполнительных устройств его нет."""
    name = VALUES.get(ins.attrs.get("TAG", ""))
    calc = ins.meta.get("calc")
    if not name or not calc:
        return ""
    value = next((str(r.value) for r in calc.rows() if r.name == name), "—")
    return "" if value == "—" else value.split("…")[-1].replace(" ", "\u00a0")     # иначе MTEXT перенесёт


def place_strip(sheet: Sheet) -> None:
    """Прямоугольники приборов и щитов под схемой; линии подходят к ним сверху под своими номерами."""
    man = sheet.man
    strip = [i for i in sheet.d.inserts if i.meta.get("in_strip")]
    if not strip:
        return
    local = [i for i in strip if i.block == "ITP_DATCHIK"]
    b = sheet.d.bounds(man)
    lines = sorted((i for i in sheet.d.inserts if "signal_no" in i.meta), key=lambda i: i.meta["signal_no"])
    x0 = math.ceil(b.x0)
    x_line = x0 + TITLE_W + SYMBOL_W + LOCAL_W
    x1 = x_line + PITCH * max(len(lines), 1)
    # под спускником нижнего ряда нужно место для выноски его позиции
    tight = any(i.block == "ITP_SPUSKNIK" and i.pl.insert[1] - 14 < b.y0 and x0 < i.pl.insert[0] < x1 + 10
                for i in sheet.d.inserts)
    y_no = math.floor(b.y0) - (14.0 if tight else 6.0)
    # от цифр до верхнего прямоугольника — место под предельные значения вдоль линий
    longest = max((fontmetrics.current().width(v, 2.5) for v in map(limit_value, lines) if v), default=0.0)
    top = y_no - max(6.0, math.ceil(longest) + 5.0)
    rows: list[tuple[str, str, list[InsertP]]] = [("local", "Приборы местные", local)] if local else []
    rows += [(t, title, [i for i in strip if i.block == block]) for t, block, title in TARGETS]
    y = top
    edge: dict[str, float] = {}
    for target, title, items in rows:
        if not items:
            continue
        edge[target] = y
        for p, q in (((x0, y), (x1, y)), ((x0, y - ROW_H), (x1, y - ROW_H)), ((x0, y), (x0, y - ROW_H)),
                     ((x1, y), (x1, y - ROW_H)), ((x0 + TITLE_W, y), (x0 + TITLE_W, y - ROW_H))):
            sheet.d.polys.append(PolyP([p, q], LAYER, "table"))
        sheet.d.texts.append(TextP(title, (x0 + 1.5, y - ROW_H / 2), 2.5, "ML", LAYER, {"kind": "table"}))
        ins = items[0]
        r = man.block(ins.block).world_rect(Placement((0.0, 0.0)))
        if target == "local":
            ins.pl = Placement(rnd((x_line - LOCAL_W / 2 - (r.x0 + r.x1) / 2, y - ROW_H / 2 - (r.y0 + r.y1) / 2)))
            sheet.d.texts.append(TextP("наружный воздух", (x_line - LOCAL_W + 1, y - ROW_H / 2), 2.5, "MR",
                                       LAYER, {"kind": "label"}))
        else:
            ins.pl = Placement(rnd((x0 + TITLE_W + 3, y - ROW_H / 2 - (r.y0 + r.y1) / 2)))
            sheet.d.texts.append(TextP("", (x0 + TITLE_W + 3 + r.x1 + 2, y - ROW_H / 2), 3.5, "ML", LAYER,
                                       {"kind": "position", "pos_of": ins.meta["key"]}))
        y -= ROW_H
    for ins in local:                    # местный прибор — рядом со щитом: его линия без разрыва
        p = ins.pl.point(man.block(ins.block).ports["in"].pos)
        _line(sheet, p, (p[0], edge["controller"]))
    for k, ins in enumerate(lines):
        x = x_line + PITCH * (k + 0.5)
        _number(sheet, ins.meta["signal_no"], (x, y_no))
        _line(sheet, (x, y_no - 2.2), (x, edge[ins.meta["sig_to"]]))
        value = limit_value(ins)
        if value:
            sheet.d.texts.append(TextP(value, (x - 1.8, top + 1.5), 2.5, "ML", LAYER,
                                       {"kind": "signal_value", "rotation": 90}))
    sheet.module_boxes["AUTO"] = Rect(x0, y, x1, y_no + 2)
