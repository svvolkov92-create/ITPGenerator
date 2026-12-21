"""Спецификация по ГОСТ 21.110 из блоков схемы (ТЗ 8.1): строки по name_template манифеста,
объединение одинаковых изделий, сквозная нумерация по разделам, запись POS обратно на схему."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .drawing import Drawing
from .manifest import Manifest
from .model import ProjectModel

SECTION_ORDER = ["Оборудование", "Арматура трубопроводная",
                 "Контрольно-измерительные приборы и автоматика", "Трубопроводы и детали"]
RESERVED = ["Трубопроводы", "Изоляция"]          # в первой версии заполняет проектировщик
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
    for ins in sorted(d.inserts, key=lambda i: (i.pl.insert[0], -i.pl.insert[1])):
        bd = man.block(ins.block)
        if not bd.counted:
            continue
        sp = bd.spec
        name = render_name(sp["name_template"], ins.attrs)
        extra = ins.meta.get("extra", {})
        key = (sp["section"], name, ins.attrs.get("MARKA", ""), ins.attrs.get("KOD_BD", ""), sp.get("unit", "шт"))
        if key not in groups:
            groups[key] = SpecRow(0, sp["section"], name, ins.attrs.get("MARKA", ""),
                                  ins.attrs.get("KOD_BD", ""), extra.get("ZAVOD", ""), sp.get("unit", "шт"), 0,
                                  extra.get("MASSA", ""), extra.get("PRIM", ""))
            order.append(key)
        groups[key].qty += 1
        groups[key].keys.append(ins.meta.get("key") or "")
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


def write_xlsx(rows: list[SpecRow], path: Path, model: ProjectModel, lib_version: str) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, Side

    wb = Workbook()
    ws = wb.active
    ws.title = "Спецификация"
    thin = Side(style="thin")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    head = ["Поз.", "Наименование и техническая характеристика",
            "Тип, марка оборудования. Обозначение документа, опросного листа",
            "Код оборудования, изделия, материала", "Завод-изготовитель", "Единица измерения",
            "Количество", "Масса единицы, кг", "Примечание"]
    widths = [7, 60, 30, 16, 22, 10, 10, 10, 22]
    ws.append([f"{model.project.code} · {model.project.object} · версия проекта: {model.version} · "
               f"ITP_UGO {lib_version} · сформировано генератором (прототип)"])
    ws.append(head)
    ws.append(list(range(1, 10)))
    for c, w in enumerate(widths, 1):
        ws.column_dimensions[chr(64 + c)].width = w
    section = None
    for r in rows:
        if r.section != section:
            section = r.section
            ws.append(["", section])
            ws.cell(ws.max_row, 2).font = Font(bold=True, underline="single")
        ws.append([r.pos, r.name, r.marka, r.code, r.vendor, r.unit, r.qty, r.mass, r.note])
    for name in RESERVED:
        ws.append(["", name])
        ws.cell(ws.max_row, 2).font = Font(bold=True, underline="single")
        ws.append(["", "заполняет проектировщик (в первой версии не считается)"])
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, max_col=9):
        for cell in row:
            cell.border = border
            cell.alignment = Alignment(wrap_text=True, vertical="top",
                                       horizontal="center" if cell.column in (1, 6, 7, 8) else "left")
    for cell in ws[2]:
        cell.font = Font(bold=True)
    ws.freeze_panes = "A4"
    wb.save(path)
