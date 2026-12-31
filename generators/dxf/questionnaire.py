"""Опросные листы производителям по позициям спецификации без данных подбора (статус «нет данных»).

Один файл XLSX: лист «Перечень» и по листу на позицию. Исходные данные — расчётные параметры элемента
(calcparams.py) с источником; что заполняет производитель — по типу оборудования.

Для загрузки ответов обратно (answers.py) в файле есть скрытый лист «_itp» — какие элементы схемы стоят
за каждым опросным листом, — и скрытый столбец F с кодом поля у каждой строки раздела 2.
"""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

from .calcparams import SRC_NAMES
from .elementcalc import ASK, ElementCalc
from .model import ProjectModel
from .spec import SpecRow

KIND_TITLES = {"hx": "пластинчатый теплообменник", "pump": "насос", "tank": "расширительный мембранный бак",
               "upd": "установка поддержания давления",
               "valve": "клапан регулирующий с электроприводом", "rdd": "регулятор перепада давления",
               "safety": "клапан предохранительный", "meter": "узел учёта тепловой энергии",
               "auto": "шкаф автоматики", "generic": "оборудование"}
COMMON = {"hx": [("Рабочая среда", "вода (сетевая / водопроводная)"), ("Давление условное PN", "16"),
                 ("Расчётная температура греющей стороны", "150 °C")],
          "pump": [("Перекачиваемая среда", "вода")], "tank": [("Среда", "вода")],
          "upd": [("Среда", "вода")],
          "valve": [("Среда", "сетевая вода"), ("Давление условное PN", "16"), ("Температура среды до", "150 °C"),
                    ("Управляющий сигнал", "0–10 В (уточнить по контроллеру)"), ("Питание привода", "24 В")],
          "rdd": [("Среда", "сетевая вода"), ("Давление условное PN", "16"), ("Температура среды до", "150 °C")],
          "safety": [("Среда", "вода")], "meter": [("Тип системы", "закрытая, независимое присоединение")],
          "auto": [], "generic": []}


META_SHEET = "_itp"
META_FORMAT = "itp-constructor-questionnaires"
CODE_COL = 6          # скрытый столбец F: код поля строки «Заполняет производитель»


def pending(rows: list[SpecRow]) -> list[SpecRow]:
    """Позиции, по которым нужен опросный лист."""
    return [r for r in rows if r.calc is not None and (r.status == "none" or r.calc.preselected)]


def sheet_name(r: SpecRow, used: set[str]) -> str:
    short = re.split(r",| (?:Q|G|H|V|F|N)=| DN| Kvs", r.name)[0]
    base = f"ОЛ-{r.pos} {short}"[:31].rstrip()
    name, k = base, 2
    while name in used:
        suffix = f" ({k})"
        name = base[:31 - len(suffix)] + suffix
        k += 1
    used.add(name)
    return name


def write_questionnaires(rows: list[SpecRow], path: Path, model: ProjectModel, app_version: str) -> int:
    """Пишет XLSX; возвращает число опросных листов (0 — файл не создаётся)."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    items = pending(rows)
    if not items:
        return 0
    thin = Side(style="thin")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    fill_ask = PatternFill("solid", fgColor="FFF4D6")
    bold = Font(bold=True)
    wrap = Alignment(wrap_text=True, vertical="top")
    p = model.project
    today = date.today().strftime("%d.%m.%Y")

    wb = Workbook()
    idx = wb.active
    idx.title = "Перечень"
    idx.append([f"Опросные листы · {p.code} · {p.object}"])
    idx["A1"].font = Font(bold=True, size=13)
    idx.append([f"Позиции спецификации без данных подбора. Сформировано «ИТП-Конструктор» {app_version}, {today}."])
    idx.append([])
    idx.append(["№", "Опросный лист", "Поз.", "Наименование по спецификации", "Кол.", "Контуры",
                "Что нужно от производителя"])
    for c in idx[4]:
        c.font, c.border = bold, border
    for w, col in zip([5, 24, 6, 60, 6, 34, 60], "ABCDEFG", strict=True):
        idx.column_dimensions[col].width = w

    used: set[str] = {"Перечень", META_SHEET}
    meta: list[list] = []
    for n, r in enumerate(items, 1):
        ec: ElementCalc = r.calc  # type: ignore[assignment]
        name = sheet_name(r, used)
        meta.append([name, r.pos, r.block, json.dumps(sorted(set(r.keys)), ensure_ascii=False), ec.kind, r.name])
        idx.append([n, name, r.pos, r.name, r.qty, ", ".join(r.kontur), "; ".join(a for a, _ in ec.ask[:4])])
        for c in idx[idx.max_row]:
            c.border, c.alignment = border, wrap
        idx.cell(idx.max_row, 2).hyperlink = f"#'{name}'!A1"

        ws = wb.create_sheet(name)
        for w, col in zip([5, 46, 30, 13, 58], "ABCDE", strict=True):
            ws.column_dimensions[col].width = w
        ws.append([f"ОПРОСНЫЙ ЛИСТ № ОЛ-{r.pos}"])
        ws["A1"].font = Font(bold=True, size=14)
        ws.append([f"на {KIND_TITLES.get(ec.kind, 'оборудование')}"])
        ws["A2"].font = Font(size=12)
        ws.append([])
        head = [("Объект", p.object), ("Адрес", p.address), ("Шифр проекта", p.code), ("Стадия", p.stage),
                ("Позиция по спецификации", f"{r.pos} — {r.name}"), ("Количество", f"{r.qty} {r.unit}"),
                ("Контур (назначение)", ", ".join(r.kontur)), ("Проектная организация", p.organization),
                ("ГИП", p.signatures.get("ГИП", "")), ("Дата", today)]
        for label, value in head:
            ws.append(["", label, value])
            ws.cell(ws.max_row, 2).font = bold
            ws.merge_cells(start_row=ws.max_row, start_column=3, end_row=ws.max_row, end_column=5)
        ws.append([])
        ws.append(["1. Исходные данные (заполнено проектировщиком)"])
        ws.cell(ws.max_row, 1).font = Font(bold=True, size=12)
        ws.append(["№", "Параметр", "Значение", "Источник", "Как получено"])
        for c in ws[ws.max_row]:
            c.font, c.border = bold, border
        k = 0
        data = [(nm, val, "принято", "") for nm, val in COMMON.get(ec.kind, [])]
        for group, rs in ec.groups:
            if group.startswith("Режим: "):
                data.append(("Расчётный режим", group.split(": ", 1)[1], "", ""))
            for row in rs:
                if row.src == "none" or row.name == "Тип, марка":
                    continue
                label = row.name if group.startswith("Режим") or group in ("Подбор", "Состав") \
                    else f"{row.name} ({group.lower()})"
                data.append((label, row.value, SRC_NAMES.get(row.src, row.src) or "ввод", row.formula))
        for nm, val, src, how in data:
            k += 1
            ws.append([k, nm, val, src, how])
            for c in ws[ws.max_row]:
                c.border, c.alignment = border, wrap
        ws.append([])
        ws.append(["2. Заполняет производитель"])
        ws.cell(ws.max_row, 1).font = Font(bold=True, size=12)
        ws.append(["№", "Параметр", "Значение", "", "Примечание"])
        for c in ws[ws.max_row]:
            c.font, c.border = bold, border
        for k, (item, code) in enumerate(ec.ask or ASK["generic"], 1):
            ws.append([k, item, "", "", "", code])
            for c in ws[ws.max_row][:5]:
                c.border, c.alignment = border, wrap
            for cn in (3, 4, 5):
                ws.cell(ws.max_row, cn).fill = fill_ask
        ws.column_dimensions["F"].hidden = True
        ws.append([])
        for line in ("Источник «предв.» — оценка предварительного расчёта, уточняется при подборе; «расчёт» — по "
                     "исходным данным проекта; «ТУ» — технические условия теплоснабжающей организации.",
                     "Просим подтвердить подбор или предложить аналог с указанием отличий. "
                     f"Ответ направить: {p.organization}."):
            ws.append(["", line])
            ws.merge_cells(start_row=ws.max_row, start_column=2, end_row=ws.max_row, end_column=5)
            ws.cell(ws.max_row, 2).alignment = wrap
            ws.row_dimensions[ws.max_row].height = 30
        ws.page_setup.orientation = "portrait"
        ws.page_setup.fitToWidth = 1
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_setup.fitToHeight = 0
    ms = wb.create_sheet(META_SHEET)
    ms.append([META_FORMAT, 1, app_version, p.code, today])
    ms.append(["sheet", "pos", "block", "keys", "kind", "name"])
    for entry in meta:
        ms.append(entry)
    ms.sheet_state = "hidden"
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return len(items)
