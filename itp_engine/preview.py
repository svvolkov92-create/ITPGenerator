"""Просмотр документов комплекта до выпуска: свои же DOCX и XLSX — простой разметкой для экрана."""
from __future__ import annotations

import base64
import zipfile
from html import escape
from pathlib import Path
from xml.etree import ElementTree as ET

from openpyxl import load_workbook

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
SHEETS_SHOWN = 12              # опросных листов бывает больше сорока — для просмотра хватает первых


def html(path: Path) -> str:
    return _xlsx(path) if path.suffix.lower() == ".xlsx" else _docx(path)


def _docx(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        body = ET.fromstring(z.read("word/document.xml")).find(f"{W}body")
        rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("word/_rels/document.xml.rels"))}
        out = []
        for e in body if body is not None else ():
            if e.tag == f"{W}p":
                out.append(_paragraph(e, z, rels))
            elif e.tag == f"{W}tbl":
                out.append(_table(e, z, rels))
    return "".join(out)


def _paragraph(p: ET.Element, z: zipfile.ZipFile, rels: dict[str | None, str | None]) -> str:
    style = p.find(f"{W}pPr/{W}pStyle")
    name = style.get(f"{W}val", "") if style is not None else ""
    parts = []
    for r in p.iter(f"{W}r"):
        text = "".join("\n" if t.tag == f"{W}br" else "\t" if t.tag == f"{W}tab" else t.text or ""
                       for t in r if t.tag in (f"{W}t", f"{W}br", f"{W}tab"))
        if text:
            s = escape(text).replace("\n", "<br>")
            parts.append(f"<b>{s}</b>" if r.find(f"{W}rPr/{W}b") is not None else s)
        for blip in r.iter(f"{A}blip"):
            png = base64.b64encode(z.read(f"word/{rels[blip.get(f'{R}embed')]}")).decode()
            parts.append(f'<img src="data:image/png;base64,{png}" alt="">')
    if not parts:
        return ""
    tag = {"Heading1": "h3", "Heading2": "h4"}.get(name, "p")
    jc = p.find(f"{W}pPr/{W}jc")
    center = ' class="c"' if jc is not None and jc.get(f"{W}val") == "center" else ""
    return f"<{tag}{center}>{''.join(parts)}</{tag}>"


def _table(t: ET.Element, z: zipfile.ZipFile, rels: dict[str | None, str | None]) -> str:
    rows = []
    for tr in t.findall(f"{W}tr"):
        head = "th" if tr.find(f"{W}trPr/{W}tblHeader") is not None else "td"
        cells = []
        for tc in tr.findall(f"{W}tc"):
            span = tc.find(f"{W}tcPr/{W}gridSpan")
            wide = f' colspan="{int(span.get(f"{W}val", "1"))}"' if span is not None else ""
            cells.append(f"<{head}{wide}>{''.join(_paragraph(p, z, rels) for p in tc.findall(f'{W}p'))}</{head}>")
        rows.append(f"<tr>{''.join(cells)}</tr>")
    return f"<table>{''.join(rows)}</table>"


def _xlsx(path: Path) -> str:
    book = load_workbook(path, read_only=True, data_only=True)
    out = []
    for ws in book.worksheets[:SHEETS_SHOWN]:
        rows = []
        for row in ws.iter_rows(values_only=True):
            cells = ["" if c is None else str(c) for c in row]
            while cells and not cells[-1]:
                cells.pop()
            if cells:
                rows.append(f"<tr>{''.join(f'<td>{escape(c)}</td>' for c in cells)}</tr>")
        out.append(f"<h3>{escape(ws.title)}</h3><table>{''.join(rows)}</table>")
    more = len(book.worksheets) - SHEETS_SHOWN
    book.close()
    return "".join(out) + (f"<p>…и ещё листов: {more}. Целиком — в файле.</p>" if more > 0 else "")
