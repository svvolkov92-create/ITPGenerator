"""Лист: формат по ГОСТ 2.301, рамка и основная надпись по ГОСТ Р 21.101 (форма 3) с дополнительными графами.

Геометрия основной надписи и боковых граф сверена с образцом мастерской (DXF проекта ИОС4.2, СПДС):
надпись 185×55 мм в правом нижнем углу рамки; рамка — 20 мм слева, по 5 мм с остальных сторон.
Формат выбирается наименьший, в который схема помещается вместе с основной надписью, или задаётся явно.
"""
from __future__ import annotations

from dataclasses import dataclass

from . import fontmetrics
from .drawing import Drawing, PolyP, TextP
from .geometry import Rect

# ГОСТ 2.301: основные и дополнительные форматы (ширина × высота листа при горизонтальном расположении)
FORMATS: list[tuple[str, float, float]] = [
    ("А3", 420, 297), ("А2", 594, 420), ("А3×3", 891, 420), ("А1", 841, 594), ("А3×4", 1189, 420),
    ("А2×3", 1261, 594), ("А0", 1189, 841), ("А3×5", 1486, 420), ("А2×4", 1682, 594), ("А3×6", 1783, 420),
    ("А1×3", 1783, 841), ("А2×5", 2102, 594), ("А1×4", 2378, 841), ("А0×2", 1682, 1189), ("А0×3", 2523, 1189),
]
FORMATS.sort(key=lambda f: f[1] * f[2])
# форматы, на которых мастерская обычно выпускает ИТП: при «авто» берутся первыми, остальные — если не вошло
PREFERRED_FORMATS = {"А3", "А2", "А1", "А2×3"}
FRAME_L, FRAME_O = 20.0, 5.0          # отступ рамки слева и с остальных сторон
STAMP_W, STAMP_H = 185.0, 55.0
MARGIN = 3.0                          # от рамки до схемы
L_MAIN, L_THIN = "ITP_FORMAT", "ITP_FORMAT_THIN"
ROLES = ("Разраб.", "Пров.", "", "Н.контр.", "ГИП", "")   # шесть строк подписей формы 3; пустые — запас


@dataclass
class SheetFormat:
    name: str
    w: float
    h: float

    @property
    def inner(self) -> Rect:
        return Rect(FRAME_L, FRAME_O, self.w - FRAME_O, self.h - FRAME_O)

    @property
    def stamp(self) -> Rect:
        return Rect(self.w - FRAME_O - STAMP_W, FRAME_O, self.w - FRAME_O, FRAME_O + STAMP_H)


def by_name(name: str) -> SheetFormat | None:
    n = name.replace("A", "А").replace("x", "×").replace("X", "×").strip()
    return next((SheetFormat(*f) for f in FORMATS if f[0] == n), None)


def fits(fmt: SheetFormat, content: Rect, rects: list[Rect], segs: list[tuple]) -> tuple[float, float] | None:
    """Сдвиг схемы в лист (к левому верхнему углу рамки) или None, если не помещается."""
    inner = fmt.inner
    if content.x1 - content.x0 > inner.x1 - inner.x0 - 2 * MARGIN:
        return None
    if content.y1 - content.y0 > inner.y1 - inner.y0 - 2 * MARGIN:
        return None
    dx, dy = inner.x0 + MARGIN - content.x0, inner.y1 - MARGIN - content.y1
    stamp = fmt.stamp.grow(MARGIN)
    st = Rect(stamp.x0 - dx, stamp.y0 - dy, stamp.x1 - dx, stamp.y1 - dy)    # надпись в координатах схемы
    if any(r.overlaps(st, 0.0) for r in rects) or any(st.hits_segment(a, b, 0.0) for a, b in segs):
        return None
    return dx, dy


def choose(content: Rect, rects: list[Rect], segs: list[tuple], wanted: str | None) -> tuple[SheetFormat, tuple, str]:
    """(формат, сдвиг, предупреждение). Заданный формат, если схема в него не помещается, заменяется."""
    if wanted and wanted.lower() not in ("auto", "авто"):
        f = by_name(wanted)
        if f is None:
            msg = f"формат {wanted} не из ГОСТ 2.301 — выбран автоматически"
        else:
            shift = fits(f, content, rects, segs)
            if shift:
                return f, shift, ""
            msg = f"схема не помещается на формат {f.name} — выбран больший"
    else:
        msg = ""
    for name, w, h in sorted(FORMATS, key=lambda f_: f_[0] not in PREFERRED_FORMATS):
        f = SheetFormat(name, w, h)
        shift = fits(f, content, rects, segs)
        if shift:
            return f, shift, msg
    f = SheetFormat(*FORMATS[-1])
    return f, (f.inner.x0 + MARGIN - content.x0, f.inner.y1 - MARGIN - content.y1), \
        "схема не помещается ни на один формат ГОСТ 2.301 — нужна другая компоновка"


# ---------------------------------------------------------------------------- рамка и надпись
def _line(d: Drawing, a, b, thin: bool = False) -> None:
    d.polys.append(PolyP([a, b], L_THIN if thin else L_MAIN, "frame"))


def _text(d: Drawing, s: str, p, h: float = 2.5, align: str = "ML", rot: float = 0.0) -> None:
    if s:
        d.texts.append(TextP(s, p, h, align, L_THIN, {"kind": "frame", "rotation": rot}))


def _fit_lines(s: str, width: float, heights=(3.5, 2.5), max_lines: int = 2) -> tuple[list[str], float]:
    """Текст в ячейку: сначала крупнее, при необходимости — мельче и в две строки."""
    fm = fontmetrics.current()
    for h in heights:
        words, lines = s.split(), [""]
        for w in words:
            cand = (lines[-1] + " " + w).strip()
            if fm.width(cand, h) <= width or not lines[-1]:
                lines[-1] = cand
            else:
                lines.append(w)
        if len(lines) <= max_lines and all(fm.width(ln, h) <= width for ln in lines):
            return lines, h
    return lines, heights[-1]


def _cell_text(d: Drawing, s: str, cell: Rect, heights=(3.5, 2.5), max_lines: int = 2) -> None:
    if not s:
        return
    lines, h = _fit_lines(s, cell.x1 - cell.x0 - 2, heights, max_lines)
    pitch = h * 1.45
    cx, cy = (cell.x0 + cell.x1) / 2, (cell.y0 + cell.y1) / 2
    for i, ln in enumerate(lines):
        _text(d, ln, (cx, cy + (len(lines) - 1) * pitch / 2 - i * pitch), h, "MC")


def frame(fmt: SheetFormat, info: dict, small: bool = False) -> Drawing:
    """Рамка, основная надпись (форма 3) и дополнительные графы. info — поля надписи."""
    d = Drawing()
    W, H = fmt.w, fmt.h
    for a, b in (((0, 0), (W, 0)), ((W, 0), (W, H)), ((W, H), (0, H)), ((0, H), (0, 0))):
        _line(d, a, b, thin=True)                         # граница формата — тонкая
    i = fmt.inner
    for a, b in (((i.x0, i.y0), (i.x1, i.y0)), ((i.x1, i.y0), (i.x1, i.y1)),
                 ((i.x1, i.y1), (i.x0, i.y1)), ((i.x0, i.y1), (i.x0, i.y0))):
        _line(d, a, b)
    _text(d, f"Формат {fmt.name}", (W - FRAME_O, 1.2), 2.5, "BR")
    (_stamp_small if small else _stamp)(d, fmt, info)
    _side(d)
    return d


def _stamp_small(d: Drawing, fmt: SheetFormat, info: dict) -> None:
    """Форма 6 — последующие листы: графы изменений, обозначение и номер листа, 185×15."""
    X, Y = fmt.w - FRAME_O, FRAME_O

    def P(x, y):
        return (X + x, Y + y)
    for a, b in (((-185, 15), (0, 15)), ((-185, 5), (-120, 5)), ((-10, 7), (0, 7)), ((-185, 0), (-185, 15)),
                 ((-175, 0), (-175, 15)), ((-165, 0), (-165, 15)), ((-155, 0), (-155, 15)), ((-145, 0), (-145, 15)),
                 ((-130, 0), (-130, 15)), ((-120, 0), (-120, 15)), ((-10, 0), (-10, 15))):
        _line(d, P(*a), P(*b))
    _line(d, P(-185, 10), P(-120, 10), thin=True)
    _change_heads(d, X, Y + 2.5)
    _text(d, "Лист", P(-5, 11), 2.5, "MC")
    _text(d, info.get("sheet", "1"), P(-5, 3.5), 3.5, "MC")
    _cell_text(d, info.get("code", ""), Rect(X - 120, Y, X - 10, Y + 15), (5.0, 3.5), 1)


def _change_heads(d: Drawing, X: float, y: float) -> None:
    for x, s in ((-180, "Изм."), (-170, "Кол.уч."), (-160, "Лист"), (-150, "№ док."), (-137.5, "Подп."),
                 (-125, "Дата")):
        h = 2.5 if fontmetrics.current().width(s, 2.5) <= 9.4 else 1.8      # ряд ГОСТ 2.304
        _text(d, s, (X + x, y), h, "MC")


def _stamp(d: Drawing, fmt: SheetFormat, info: dict) -> None:
    X, Y = fmt.w - FRAME_O, FRAME_O                       # правый нижний угол надписи

    def P(x, y):
        return (X + x, Y + y)
    # контур и толстые линии
    for a, b in (((-185, 0), (0, 0)), ((-185, 55), (0, 55)), ((-185, 0), (-185, 55)),
                 ((-185, 30), (0, 30)), ((-185, 35), (-120, 35)), ((-120, 45), (0, 45)),
                 ((-120, 15), (0, 15)), ((-50, 25), (0, 25)),
                 ((-165, 0), (-165, 55)), ((-145, 0), (-145, 55)), ((-130, 0), (-130, 55)),
                 ((-120, 0), (-120, 55)), ((-175, 30), (-175, 55)), ((-155, 30), (-155, 55)),
                 ((-50, 0), (-50, 30)), ((-35, 15), (-35, 30)), ((-20, 15), (-20, 30))):
        _line(d, P(*a), P(*b))
    for y in (5, 10, 15, 20, 25, 40, 45, 50):             # строки по 5 мм — тонкие
        _line(d, P(-185, y), P(-120, y), thin=True)
    _change_heads(d, X, Y + 32.5)
    for k, row in enumerate((info.get("revisions") or [])[-4:]):           # снизу вверх: Изм., Кол.уч., Лист, № док.
        for x, w, s in zip((-180.0, -170.0, -160.0, -150.0, -125.0), (9, 9, 9, 9.4, 9.4), row, strict=True):
            h = 2.5 if fontmetrics.current().width(s, 2.5) <= w else 1.8
            _text(d, s, P(x, 37.5 + 5.0 * k), h, "MC")
    sig = info.get("signatures", {})
    for k, role in enumerate(ROLES):
        row_y = 27.5 - 5 * k
        if role:
            _text(d, role, P(-184, row_y), 2.5, "ML")
            _text(d, sig.get(role, ""), P(-164, row_y), 2.5, "ML")
    for x, s in ((-42.5, "Стадия"), (-27.5, "Лист"), (-10, "Листов")):
        _text(d, s, P(x, 27.5), 2.5, "MC")
    _text(d, info.get("stage", ""), P(-42.5, 20), 3.5, "MC")
    _text(d, info.get("sheet", "1"), P(-27.5, 20), 3.5, "MC")
    _text(d, info.get("sheets", "1"), P(-10, 20), 3.5, "MC")
    R = lambda x0, y0, x1, y1: Rect(X + x0, Y + y0, X + x1, Y + y1)   # noqa: E731
    _cell_text(d, info.get("code", ""), R(-120, 45, 0, 55), (5.0, 3.5), 1)        # графа 1: обозначение
    _cell_text(d, info.get("object", ""), R(-120, 30, 0, 45), (3.5, 2.5), 3)      # графа 2: объект
    _cell_text(d, info.get("section", ""), R(-120, 15, -50, 30), (3.5, 2.5), 3)   # графа 3: раздел, здание
    _cell_text(d, info.get("title", ""), R(-120, 0, -50, 15), (3.5, 2.5), 3)      # графа 4: наименование листа
    _cell_text(d, info.get("organization", ""), R(-50, 0, 0, 15), (3.5, 2.5), 3)  # графа 9: организация


def _side(d: Drawing) -> None:
    """Дополнительные графы слева: «Инв. № подл.», «Подп. и дата», «Взам. инв. №» и «Согласовано»."""
    for a, b in (((8, 5), (8, 90)), ((13, 5), (13, 90)), ((5, 90), (5, 155)), ((10, 90), (10, 155)),
                 ((8, 5), (20, 5)), ((8, 30), (20, 30)), ((8, 65), (20, 65)), ((5, 90), (20, 90)),
                 ((10, 110), (20, 110)), ((10, 130), (20, 130)), ((10, 145), (20, 145)), ((5, 155), (20, 155))):
        _line(d, a, b)
    _line(d, (15, 90), (15, 155), thin=True)
    for s, y in (("Инв. № подл.", 17.5), ("Подп. и дата", 47.5), ("Взам. инв. №", 77.5)):
        _text(d, s, (10.5, y), 2.5, "MC", 90)
    _text(d, "Согласовано", (7.5, 122.5), 2.5, "MC", 90)
