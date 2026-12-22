"""Расчётная записка ИТП в DOCX — из того же расчёта, что схема и спецификация.

DOCX собирается напрямую (Office Open XML: документ, стили, связи) — без зависимостей. Содержание:
исходные данные с источниками, режимы, расчёт по позициям спецификации (значение, источник, формула
с подстановкой — как в карточке элемента программы), предупреждения расчёта и принятые допущения.
"""
from __future__ import annotations

import zipfile
from datetime import date
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from .calcparams import ElementCalc, f

SRC = {"calc": "расчёт", "pre": "оценка", "tu": "ТУ", "cfg": "настройка", "pick": "подбор", "ref": "справочник",
       "none": "нет данных", "in": "исходные данные"}


# ---------------------------------------------------------------------- DOCX
class Docx:
    def __init__(self) -> None:
        self.body: list[str] = []

    @staticmethod
    def _run(text: str, bold: bool = False, size: int | None = None, italic: bool = False) -> str:
        pr = ("<w:b/>" if bold else "") + ("<w:i/>" if italic else "") + (f'<w:sz w:val="{size}"/>' if size else "")
        return (f'<w:r>{f"<w:rPr>{pr}</w:rPr>" if pr else ""}'
                f'<w:t xml:space="preserve">{escape(str(text))}</w:t></w:r>')

    def p(self, text: str = "", style: str = "", bold: bool = False, italic: bool = False, center: bool = False,
          size: int | None = None) -> None:
        ppr = (f'<w:pStyle w:val="{style}"/>' if style else "") + ('<w:jc w:val="center"/>' if center else "")
        self.body.append(f'<w:p>{f"<w:pPr>{ppr}</w:pPr>" if ppr else ""}{self._run(text, bold, size, italic)}</w:p>')

    def h(self, text: str, level: int = 1) -> None:
        self.p(text, f"Heading{level}")

    def table(self, rows: list[list[Any]], widths: list[int], header: bool = True) -> None:
        grid = "".join(f'<w:gridCol w:w="{w}"/>' for w in widths)
        shd = '<w:shd w:val="clear" w:color="auto" w:fill="EDEDED"/>'
        trs = []
        for i, row in enumerate(rows):
            tcs = "".join(
                f'<w:tc><w:tcPr><w:tcW w:w="{widths[j]}" w:type="dxa"/>'
                f'{shd if header and i == 0 else ""}</w:tcPr>'
                f'<w:p><w:pPr><w:spacing w:after="0"/></w:pPr>{self._run(c, bold=header and i == 0, size=18)}</w:p></w:tc>'
                for j, c in enumerate(row))
            trs.append(f"<w:tr>{'<w:trPr><w:tblHeader/></w:trPr>' if header and i == 0 else ''}{tcs}</w:tr>")
        self.body.append(f'<w:tbl><w:tblPr><w:tblStyle w:val="Grid"/><w:tblW w:w="{sum(widths)}" w:type="dxa"/>'
                         f'</w:tblPr><w:tblGrid>{grid}</w:tblGrid>{"".join(trs)}</w:tbl>')
        self.p()

    def save(self, path: Path) -> None:
        ns = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
              'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"')
        sect = ('<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1134" w:right="850" w:bottom="1134" '
                'w:left="1701" w:header="709" w:footer="709" w:gutter="0"/></w:sectPr>')
        document = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {ns}><w:body>' \
                   f'{"".join(self.body)}{sect}</w:body></w:document>'
        styles = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles {ns}>
<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:cs="Arial"/><w:sz w:val="22"/>
<w:lang w:val="ru-RU"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="80" w:line="264" w:lineRule="auto"/>
</w:pPr></w:pPrDefault></w:docDefaults>
<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>
<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/>
<w:pPr><w:keepNext/><w:spacing w:before="240" w:after="120"/><w:outlineLvl w:val="0"/></w:pPr><w:rPr><w:b/><w:sz w:val="28"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/>
<w:pPr><w:keepNext/><w:spacing w:before="200" w:after="80"/><w:outlineLvl w:val="1"/></w:pPr><w:rPr><w:b/><w:sz w:val="24"/></w:rPr></w:style>
<w:style w:type="table" w:styleId="Grid"><w:name w:val="Table Grid"/><w:tblPr><w:tblBorders>
<w:top w:val="single" w:sz="4" w:color="808080"/><w:left w:val="single" w:sz="4" w:color="808080"/>
<w:bottom w:val="single" w:sz="4" w:color="808080"/><w:right w:val="single" w:sz="4" w:color="808080"/>
<w:insideH w:val="single" w:sz="4" w:color="808080"/><w:insideV w:val="single" w:sz="4" w:color="808080"/>
</w:tblBorders><w:tblCellMar><w:left w:w="80" w:type="dxa"/><w:right w:w="80" w:type="dxa"/></w:tblCellMar></w:tblPr></w:style>
</w:styles>'''
        ctypes = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                  '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                  '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                  '<Default Extension="xml" ContentType="application/xml"/>'
                  '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.'
                  'wordprocessingml.document.main+xml"/>'
                  '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.'
                  'wordprocessingml.styles+xml"/></Types>')
        rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
                'officeDocument" Target="word/document.xml"/></Relationships>')
        doc_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
                    'styles" Target="styles.xml"/></Relationships>')
        path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("[Content_Types].xml", ctypes)
            z.writestr("_rels/.rels", rels)
            z.writestr("word/document.xml", document)
            z.writestr("word/styles.xml", styles)
            z.writestr("word/_rels/document.xml.rels", doc_rels)


# ---------------------------------------------------------------------- записка
def _v(x: Any, d: int = 2, unit: str = "") -> str:
    if x is None or x == "":
        return "—"
    s = f(x, d) if isinstance(x, (int, float)) else str(x)
    return f"{s} {unit}".strip()


def write_report(sheet: Any, path: Path, app_version: str) -> Path:
    m, hy = sheet.model, sheet.hydro
    tc, cs = m.tech_conditions, m.calc
    doc = Docx()
    doc.p("РАСЧЁТНАЯ ЗАПИСКА", bold=True, center=True, size=32)
    doc.p("Индивидуальный тепловой пункт — принципиальная схема, подбор оборудования", center=True)
    doc.p(f"{m.project.code} · {m.project.object}", center=True, bold=True)
    doc.p(f"{m.project.organization} · {date.today().strftime('%d.%m.%Y')} · ИТП-Конструктор {app_version}",
          center=True, italic=True, size=18)

    doc.h("1. Исходные данные")
    curve = dict(tc.network_curve or {})
    rows: list[list[Any]] = [["Параметр", "Значение", "Источник"],
                             ["Расчётная температура наружного воздуха", _v(curve.get("t_out_design"), 0, "°C"),
                              "СП 131.13330.2020, табл. 3.1"],
                             ["Температурный график сети τ1/τ2", f"{_v(curve.get('tau1'), 0)}/{_v(curve.get('tau2'), 0)} °C", "ТУ"],
                             ["Срезка графика / точка излома", f"{_v(curve.get('cutoff'), 0)} / {_v(curve.get('break_point'), 0)} °C",
                              "ТУ"]]
    for name, val in (("Давление в подающем P1 (расч. / мин. / макс.)", (tc.p1, tc.p1_min, tc.p1_max)),
                      ("Давление в обратном P2 (расч. / мин. / макс.)", (tc.p2, tc.p2_min, tc.p2_max))):
        rows.append([name, " / ".join(_v(x) for x in val) + " МПа", "ТУ"])
    rows.append(["Статическое давление", _v(tc.pst, 2, "МПа"), "ТУ"])
    doc.table(rows, [5000, 2600, 1900])
    doc.p("Вторичные контуры", bold=True)
    doc.table([["Контур", "Q, кВт", "t1/t2, °C", "Δp сист., кПа", "Отметка, м", "Объём, л", "Pдоп, МПа"]]
              + [[f"{c.id} · {c.name}", _v(c.q_kw, 0), f"{_v(c.t_supply, 0)}/{_v(c.t_return, 0)}",
                  _v(c.dp_system_kpa, 0), _v(c.h_top_m, 1), _v(c.volume_l, 0), _v(c.p_allow_mpa, 2)]
                 for c in m.circuits], [2900, 900, 1000, 1100, 1000, 1100, 1100])
    if m.gvs:
        g = m.gvs
        doc.p("Горячее водоснабжение", bold=True)
        doc.table([["Параметр", "Значение"],
                   ["Нагрузка наибольшая / средняя", f"{_v(g.q_max_kw, 0)} / {_v(g.q_avg_kw, 0)} кВт"],
                   ["Температура горячей воды", _v(g.t_hot, 0, "°C")],
                   ["Холодная вода зимой / летом", f"{_v(g.t_cold_winter, 0)} / {_v(g.t_cold_summer, 0)} °C"],
                   ["Напор ХВС гарантированный / наибольший",
                    f"{_v(g.h_cold_m, 1)} / {_v(g.h_cold_max_m, 1)} м"],
                   ["Требуемый напор на выходе из ИТП", _v(g.h_required_m, 1, "м")],
                   ["Зона 2", g.zone2.name if g.zone2 else "нет"]], [5600, 3900])

    doc.h("2. Принятые допущения")
    doc.table([["Допущение", "Значение"],
               ["Скорость воды для выбора DN, не более", _v(cs.v_max, 2, "м/с")],
               ["Потери на регулирующем клапане, не менее", _v(cs.dp_valve_kpa, 0, "кПа")],
               ["Авторитет регулирующего клапана, не менее", _v(cs.auth_min, 2)],
               ["Потери в теплообменнике по каждой стороне", _v(cs.dp_hx_kpa, 0, "кПа")],
               ["Потери в трубопроводах и арматуре ИТП", _v(cs.dp_itp_kpa, 0, "кПа")],
               ["Коэффициент теплопередачи для оценки площади", _v(cs.hx_k, 0, "Вт/(м²·К)")],
               ["Запас поверхности теплообмена", _v(cs.hx_reserve_pct, 0, "%")],
               ["Скорость в патрубках ТО при подборе по каталогу, не более", _v(cs.hx_port_v, 1, "м/с")],
               ["Недогрев на теплообменнике δmin", _v(cs.dt_min, 0, "°C")],
               ["Запас напора насоса", _v(cs.pump_margin_pct, 0, "%")]], [6600, 2900])
    doc.p("Площади теплообменников — оценка по принятому коэффициенту теплопередачи; к выпуску принимается "
          "расчёт производителя (опросный лист).", italic=True, size=18)

    if hy is not None:
        doc.h("3. Расчётные режимы")
        rr = [["Контур", "Режим", "tн, °C", "τ1/τ2, °C", "Q, кВт", "t1/t2, °C", "G сети, т/ч", "G контура, т/ч"]]
        for cc in hy.circ.values():
            for r in cc.regimes.values():
                rr.append([cc.c.id, r.name, _v(r.tn, 0), f"{_v(r.tau1, 0)}/{_v(r.tau2, 0)}", _v(r.q, 0),
                           f"{_v(r.t1, 0)}/{_v(r.t2, 0)}", _v(r.g_net, 2), _v(r.g_sec, 2)])
        doc.table(rr, [800, 1900, 800, 1100, 900, 1100, 1400, 1500])
        doc.p(f"Расход сетевой воды на ИТП: {_v(hy.g_net, 2, 'т/ч')} (наибольший по режимам).")

    doc.h("4. Расчёт и подбор по позициям")
    n = 0
    for r in sheet.spec:
        ec: ElementCalc | None = r.calc
        if ec is None or not ec.groups:
            continue
        n += 1
        doc.h(f"4.{n}. Поз. {r.pos} — {r.name}", 2)
        if r.marka:
            doc.p(f"Принято: {r.marka}" + (f", {r.vendor}" if r.vendor else "") + f". Количество: {r.qty} {r.unit}.")
        rows = [["Параметр", "Значение", "Источник", "Формула и подстановка"]]
        for gname, items in ec.groups:
            rows.append([gname.upper(), "", "", ""])
            rows += [[x.name, x.value, SRC.get(x.src, x.src), x.formula] for x in items]
        doc.table(rows, [2700, 1700, 1100, 4000])
        for w in ec.warnings:
            doc.p(f"Внимание: {w}", italic=True, size=18)

    warns = hy.all_warnings() if hy is not None else []
    if warns:
        doc.h("5. Замечания расчёта")
        for w in warns:
            doc.p(f"— {w}")
    out = path if path.suffix.lower() == ".docx" else path.with_name(path.name + ".docx")
    doc.save(out)
    return out
