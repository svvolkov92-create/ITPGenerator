"""Спецификация по ГОСТ 21.110 из блоков схемы (ТЗ 8.1): строки по name_template манифеста,
объединение одинаковых изделий, сквозная нумерация по разделам, запись POS обратно на схему."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .drawing import Drawing
from .manifest import Manifest
from .model import ProjectModel

SECTION_ORDER = ["Оборудование", "Арматура трубопроводная",
                 "Контрольно-измерительные приборы и автоматика", "Трубопроводы и детали"]
RESERVED = [("Трубопроводы", "Трубопроводы и детали"), ("Изоляция", "Изоляция")]   # без длин участков — вручную
NOT_IN_NAME = {"MARKA", "KOD_BD", "POS", "KONTUR"}


@dataclass
class SpecRow:
    pos: int
    section: str
    name: str
    marka: str
    code: str
    vendor: str
    unit: str
    qty: int
    mass: str = ""
    note: str = ""
    keys: list[str] = field(default_factory=list)
    status: str = "pre"              # ok — подобрано, pre — по предварительному расчёту, none — нет данных
    summary: str = ""                # расчётные параметры одной строкой
    kontur: list[str] = field(default_factory=list)
    calc: Any = None                 # ElementCalc представительного элемента (calcparams.py)
    block: str = ""
    rep_key: str = ""                # элемент, чьи параметры показаны у строки


STATUS_RANK = {"none": 0, "pre": 1, "ok": 2}


UNIT_TOKEN = re.compile(r"^(м²|м³/ч|м|л|кВт|кПа|МПа|бар|°C|т/ч)[,;]?$")


def _render_clause(clause: str, attrs: dict[str, str], first: bool) -> tuple[str, bool, bool]:
    """Подстановка в одну часть шаблона (между запятыми).

    Возвращает (текст, все_атрибуты_пусты, последнее_слово_выпало)."""
    out: list[str] = []
    skip_unit = False
    had_tags = all_empty = False
    last_dropped = False
    tokens = [t for t in clause.split(" ") if t]
    for tok in tokens:
        if skip_unit and UNIT_TOKEN.match(tok):
            skip_unit = False
            last_dropped = True
            continue
        skip_unit = False
        tags = re.findall(r"\{(\w+)\}", tok)
        vals = {t: ("" if t in NOT_IN_NAME else attrs.get(t, "")) for t in tags}
        if tags:
            had_tags = True
        if tags and not any(vals.values()):
            skip_unit = True
            last_dropped = True
            continue
        out.append(re.sub(r"\{(\w+)\}", lambda m: vals[m.group(1)], tok))
        last_dropped = False
    all_empty = had_tags and not any(attrs.get(t) and t not in NOT_IN_NAME
                                     for t in re.findall(r"\{(\w+)\}", clause))
    if all_empty and len(tokens) <= 2 and not first:
        return "", True, True   # «уставка {DP_SET}», «G={G} м³/ч» — без значения часть не нужна
    return " ".join(out), all_empty, last_dropped


def render_name(template: str, attrs: dict[str, str]) -> str:
    """Строка спецификации по name_template. Пустой атрибут убирает своё слово с единицей
    измерения, а короткую часть вида «уставка {DP_SET}» — целиком."""
    parts = [p.strip() for p in template.split(",")]
    s = ""
    glue = ""
    for i, part in enumerate(parts):
        text, _, last_dropped = _render_clause(part, attrs, i == 0)
        if text:
            s = f"{s}{glue}{text}" if s else text
            glue = " " if last_dropped and i == 0 else ", "
        elif i == 0:
            glue = ""
    return re.sub(r"\s+", " ", s).strip(" ,;")


def apply_equipment(d: Drawing, model: ProjectModel) -> None:
    """Заполняет атрибуты из подобранного оборудования: сначала по имени блока, затем по ключу
    «экземпляр.роль». Поля, которых нет среди атрибутов блока (ZAVOD, MASSA, PRIM), идут в спецификацию."""
    for ins in d.inserts:
        key = ins.meta.get("key")
        extra: dict[str, str] = {}
        extra.update(model.equipment_defaults.get(ins.block, {}))
        if key:
            extra.update(model.equipment.get(key, {}))
        for k, v in extra.items():
            if k in ins.attrs:
                ins.attrs[k] = str(v)
            else:
                ins.meta.setdefault("extra", {})[k] = str(v)


def build_spec(d: Drawing, man: Manifest) -> list[SpecRow]:
    groups: dict[tuple, SpecRow] = {}
    order: list[tuple] = []
    for ins in sorted(d.inserts, key=lambda i: (i.meta.get("row", 1), i.pl.insert[0], -i.pl.insert[1])):
        bd = man.block(ins.block)
        if not bd.counted:
            continue
        sp = bd.spec
        name = render_name(sp["name_template"], ins.attrs)
        ec = ins.meta.get("calc")
        if ec is not None and ec.spec_extra:
            name = f"{name}, {ec.spec_extra}"
        extra = ins.meta.get("extra", {})
        key = (sp["section"], name, ins.attrs.get("MARKA", ""), ins.attrs.get("KOD_BD", ""), sp.get("unit", "шт"))
        if key not in groups:
            groups[key] = SpecRow(0, sp["section"], name, ins.attrs.get("MARKA", ""),
                                  ins.attrs.get("KOD_BD", ""), extra.get("ZAVOD", ""), sp.get("unit", "шт"), 0,
                                  extra.get("MASSA", ""), extra.get("PRIM", ""))
            order.append(key)
        row = groups[key]
        row.qty += 1
        row.keys.append(ins.meta.get("key") or "")
        row.block = ins.block
        kontur = ins.attrs.get("KONTUR", "")
        if kontur and kontur not in row.kontur:
            row.kontur.append(kontur)
        if ec is not None:
            first = row.calc is None
            k = str(ins.meta.get("key") or "")
            # у строки — параметры элемента контура, если он есть: у него больше расчётных данных
            better = not first and not row.rep_key.startswith("C") and k.startswith("C")
            if first or better:
                row.calc, row.summary, row.rep_key = ec, ec.summary, k
            row.status = ec.status if first else min(row.status, ec.status, key=STATUS_RANK.__getitem__)
        ins.meta["spec_key"] = key
    rows = sorted((groups[k] for k in order),
                  key=lambda r: (SECTION_ORDER.index(r.section) if r.section in SECTION_ORDER else 99,
                                 order.index((r.section, r.name, r.marka, r.code, r.unit))))
    for n, row in enumerate(rows, 1):
        row.pos = n
    by_key = {(r.section, r.name, r.marka, r.code, r.unit): r.pos for r in rows}
    for ins in d.inserts:
        if "spec_key" in ins.meta:
            ins.attrs["POS"] = str(by_key[ins.meta["spec_key"]])
    return rows


HEAD = ("Поз.", "Наименование и техническая характеристика",
        "Тип, марка, обозначение документа, опросного листа", "Код продукции", "Поставщик", "Ед. измерения", "Кол.",
        "Масса 1 ед., кг", "Примечание")                       # ГОСТ 21.110, форма 1
FOOTNOTE = ("Технические характеристики без марки — по предварительному расчёту, уточняются при подборе оборудования.")


def lines(rows: list[SpecRow]) -> list[tuple[str, list[Any]]]:
    """Строки таблицы для Word и Excel: («section» или «row», девять граф)."""
    out: list[tuple[str, list[Any]]] = []
    section = None
    for r in rows:
        if r.section != section:
            section = r.section
            out.append(("section", ["", section, "", "", "", "", "", "", ""]))
        note = r.note or {"none": f"нет данных подбора — опросный лист ОЛ-{r.pos}",
                          "pre": "по предварительному расчёту" if r.block else ""}.get(r.status, "")
        out.append(("row", [r.pos, r.name, r.marka, r.code, r.vendor, r.unit, r.qty, r.mass, note]))
    for name, sect in RESERVED:
        if not any(r.section == sect and not r.block for r in rows):
            out.append(("section", ["", name, "", "", "", "", "", "", ""]))
            out.append(("row", ["", "длины участков не заданы (шаг «Гидравлика») — заполняет проектировщик",
                                "", "", "", "", "", "", ""]))
    return out


def write_docx(rows: list[SpecRow], path: Path, model: ProjectModel, version: str) -> Path:
    """Спецификация DOCX на листах А3 по форме 1 ГОСТ 21.110; шапка повторяется на каждом листе."""
    from .report import Docx

    p = model.project
    d = Docx(landscape_a3=True, footer=f"{p.code} · Спецификация оборудования, изделий и материалов")
    d.p("Спецификация оборудования, изделий и материалов", bold=True, center=True, size=28)
    d.p(f"{p.code} · {p.object} · Индивидуальный тепловой пункт", center=True)
    d.p(f"{p.organization} · стадия {p.stage} · версия проекта {model.version}", center=True, size=18)
    data = lines(rows)
    d.table([list(HEAD), *(cells for _, cells in data)], [round(w * 56.69) for w in DOC_WIDTHS], center=(0, 5, 6, 7),
            bold=frozenset(n for n, (kind, _) in enumerate(data, 1) if kind == "section"))
    d.p(FOOTNOTE, size=18)
    sg = p.signatures
    d.table([[role, sg.get(role, ""), "", ""] for role in ("Разраб.", "Пров.", "ГИП", "Н. контр.")],
            [1700, 3000, 2000, 1500], header=False)
    d.p(f"ИТП-Конструктор {version}", size=16, italic=True)
    d.save(path)
    return path


DOC_WIDTHS = (15, 125, 55, 35, 45, 20, 20, 25, 50)              # графы, мм: примечание шире, чем в форме 1


def _number(v: Any) -> Any:
    """Масса числом, если это число: в Excel по ней считают."""
    try:
        return float(str(v).replace(",", "."))
    except ValueError:
        return v


def write_xlsx(rows: list[SpecRow], path: Path, model: ProjectModel, version: str) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, Side

    wb = Workbook()
    ws = wb.active
    ws.title = "Спецификация"
    thin = Side(style="thin")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    widths = [7, 60, 30, 16, 22, 10, 10, 10, 22]
    ws.append([f"{model.project.code} · {model.project.object} · ИТП · версия проекта {model.version} · "
               f"ИТП-Конструктор {version}"])
    ws["A1"].font = Font(bold=True, size=12)
    ws.append(HEAD)
    ws.append(list(range(1, 10)))
    for c, w in enumerate(widths, 1):
        ws.column_dimensions[chr(64 + c)].width = w
    for kind, cells in lines(rows):
        ws.append([*cells[:7], _number(cells[7]), cells[8]])
        if kind == "section":
            ws.cell(ws.max_row, 2).font = Font(bold=True, underline="single")
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, max_col=9):
        for cell in row:
            cell.border = border
            cell.alignment = Alignment(wrap_text=True, vertical="top",
                                       horizontal="center" if cell.column in (1, 6, 7, 8) else "left")
    for row in ws.iter_rows(min_row=1, max_row=ws.max_row, max_col=9):
        for cell in row:
            cell.font = Font(name="Arial", size=12 if cell.row == 1 else 10, underline=cell.font.underline,
                             bold=cell.font.bold or cell.row == 2)
            if cell.row in (2, 3):
                cell.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
    ws.freeze_panes = "A4"
    _print(ws, "2:3")
    ws.append([])
    ws.append(["", FOOTNOTE + " Расчётные параметры позиций — на листе «Расчётные параметры»."])
    ws.cell(ws.max_row, 2).alignment = Alignment(wrap_text=True, vertical="top")
    _calc_sheet(wb, rows)
    wb.save(path)


def _print(ws: Any, head: str) -> None:
    """Печать на А3 по ширине листа, шапка — на каждой странице."""
    ws.page_setup.orientation, ws.page_setup.paperSize = "landscape", 8
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = head
    ws.oddFooter.right.text = "Лист &P из &N"


STATUS_TEXT = {"ok": "подобрано", "pre": "предварительно", "none": "нет данных"}


def _calc_sheet(wb, rows: list[SpecRow]) -> None:
    """Лист «Расчётные параметры»: по каждой позиции — параметры элемента с источником и формулой."""
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    from .calcparams import SRC_NAMES

    ws = wb.create_sheet("Расчётные параметры")
    thin = Side(style="thin")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    head = ["Поз.", "Наименование", "Кол.", "Контуры", "Состояние", "Группа", "Параметр", "Значение", "Источник",
            "Как получено"]
    ws.append(["Параметры предварительные: упрощённый расчёт до подключения расчётного ядра. "
               "«нет данных» — заполняет производитель по опросному листу."])
    ws.append(head)
    for c in ws[2]:
        c.font, c.border = Font(bold=True), border
    for w, col in zip([6, 44, 6, 26, 14, 22, 34, 22, 12, 60], "ABCDEFGHIJ", strict=True):
        ws.column_dimensions[col].width = w
    shade = PatternFill("solid", fgColor="F2F2F2")
    for r in rows:
        ec = r.calc
        if ec is None:
            continue
        first = True
        for group, rs in ec.groups:
            for row in rs:
                ws.append([r.pos if first else "", r.name if first else "", r.qty if first else "",
                           ", ".join(r.kontur) if first else "", STATUS_TEXT.get(r.status, "") if first else "",
                           group, row.name, row.value, SRC_NAMES.get(row.src, row.src) or "ввод", row.formula])
                for c in ws[ws.max_row]:
                    c.border = border
                    c.alignment = Alignment(wrap_text=True, vertical="top")
                    if first:
                        c.fill = shade
                if row.bad:
                    ws.cell(ws.max_row, 8).font = Font(color="C0392B", bold=True)
                first = False
        for w in ec.warnings:
            ws.append(["", "", "", "", "", "Внимание", w])
            ws.cell(ws.max_row, 7).font = Font(color="C0392B")
    ws.freeze_panes = "A3"
    _print(ws, "2:2")
