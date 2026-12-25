"""Спецификация Word по бланку мастерской: форма 1 ГОСТ 21.110, рамка и основная надпись (library/forms).

Шифр, объект, исполнители, организация — поля документа: в Word их можно править щелчком, шифр меняется сразу на всех
листах. Начальные значения — из проекта.
"""
from __future__ import annotations

import zipfile
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from . import fontmetrics
from .model import ProjectModel

FORM = Path(__file__).parents[2] / "library" / "forms" / "spec_gost_21_110.docx"
EMPTY = "\u00a0" * 4           # пустое поле: иначе Word напечатает в штампе «Место для ввода текста»
WIDTHS = (1134, 7370, 3402, 1984, 2551, 1134, 1134, 1417, 2268)       # графы бланка, 1/20 пункта
CENTER = (0, 3, 4, 5, 6, 7)
ROLES = {"dev": "Разраб.", "chk": "Пров.", "nk": "Н.контр.", "gip": "ГИП"}
FIRST, NEXT, ROW = 24, 29, 8.0  # строк по 8 мм на первом и следующих листах
LINE = 4.4                     # высота строки текста 10,5 пт, мм
SAFE = 2                       # столько строк в конце листа не заполняем: перенос слов в Word может отличаться


def fields(model: ProjectModel) -> dict[str, str]:
    """Поля основной надписи: имя → значение."""
    p = model.project
    out = {"code": f"{p.code}.СО", "object": ", ".join(x for x in (p.object, p.address) if x),
           "building": "Индивидуальный тепловой пункт", "stage": p.stage, "org": p.organization,
           **{k: p.signatures.get(role, "") for k, role in ROLES.items()}}
    blank = ("role1", "name1", "role2", "name2", "d_dev", "d_chk", "d_1", "d_2", "d_nk", "d_gip")
    return {**out, **dict.fromkeys(blank, "")}


def _run(text: Any, head: bool) -> str:
    extra = '<w:b/>' if head else ""
    line = '<w:u w:val="single"/>' if head else ""
    return ('<w:r><w:rPr><w:rFonts w:ascii="GOST type B" w:eastAsia="GOST type B" w:hAnsi="GOST type B" '
            f'w:cs="GOST type B"/>{extra}<w:sz w:val="21"/>{line}</w:rPr>'
            f'<w:t xml:space="preserve">{escape(str(text))}</w:t></w:r>') if text not in ("", None) else ""


def _row(cells: list[Any], head: bool = False) -> str:
    out = []
    for n, (w, c) in enumerate(zip(WIDTHS, cells, strict=True)):
        place = '<w:jc w:val="center"/>' if head or n in CENTER else '<w:ind w:left="28"/>'
        keep = "<w:keepNext/>" if head else ""
        out.append(f'<w:tc><w:tcPr><w:tcW w:w="{w}" w:type="dxa"/><w:vAlign w:val="center"/></w:tcPr>'
                   f"<w:p><w:pPr>{keep}{place}</w:pPr>{_run(c, head)}</w:p></w:tc>")
    return f'<w:tr><w:trPr><w:cantSplit/><w:trHeight w:val="454"/></w:trPr>{"".join(out)}</w:tr>'


def _height(cells: list[Any]) -> float:
    """Высота строки таблицы, мм: сколько строк займёт самая длинная графа."""
    fm, most = fontmetrics.current(), 1
    for w, c in zip(WIDTHS, cells, strict=True):
        room, used, n = w / 56.69 - 2.6, 0.0, 1
        for word in str(c if c is not None else "").split():
            size = fm.width(word + " ", 2.7)
            if used and used + size > room:
                n, used = n + 1, 0.0
            used += size
        most = max(most, n)
    return max(ROW, most * LINE + 1.0)


def _spare(rows: list[list[Any]]) -> int:
    """Сколько пустых строк дочертить до низа последнего листа."""
    left = FIRST * ROW
    for r in rows:
        h = _height(r)
        if h > left:
            left = NEXT * ROW
        left -= h
    return max(0, int(left / ROW) - SAFE)


def write(lines: list[tuple[str, list[Any]]], path: Path, model: ProjectModel) -> Path:
    """lines — строки spec.lines(): («section» или «row», девять граф)."""
    rows = [c for _, c in lines]
    body = "".join(_row(c, kind == "section") for kind, c in lines) + _row([""] * 9) * _spare(rows)
    values = {k: escape(v) or EMPTY for k, v in fields(model).items()}
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(FORM) as src, zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as out:
        for item in src.infolist():
            data = src.read(item)
            if item.filename == "word/document.xml":
                text = data.decode("utf-8")
                mark = text.index("{{rows}}")
                a, b = text.rindex("<w:tr ", 0, mark), text.index("</w:tr>", mark) + len("</w:tr>")
                data = (text[:a] + body + text[b:]).encode("utf-8")
            elif item.filename.startswith(("word/footer", "customXml/item2")):
                text = data.decode("utf-8")
                for k, v in values.items():
                    text = text.replace("{{" + k + "}}", v)
                data = text.encode("utf-8")
            out.writestr(item.filename, data)
    return path
