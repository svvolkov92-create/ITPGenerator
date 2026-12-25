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

from .analysis import dp_allow_text
from .calcparams import f
from .charts import Canvas, chart_font, meter_chart, piezo_chart, pump_chart
from .elementcalc import ElementCalc
from .piping import PIPE_OD
from .reducers import spec_count, spec_name

SRC = {"calc": "расчёт", "pre": "оценка", "tu": "ТУ", "cfg": "настройка", "pick": "подбор", "ref": "справочник",
       "none": "нет данных", "in": "исходные данные"}

CONNECTION = {"auto": "независимое", "independent": "независимое", "dependent": "насос смешения", "direct": "прямое"}


# ---------------------------------------------------------------------- DOCX
class Docx:
    def __init__(self, landscape_a3: bool = False, footer: str = "") -> None:
        self.wide, self.footer = landscape_a3, footer         # footer — подпись внизу листа с его номером
        self.body: list[str] = []
        self.images: list[bytes] = []

    def image(self, png: bytes, width: float, height: float, alt: str, width_cm: float = 16.0) -> None:
        """Рисунок PNG по центру; width и height — для пропорций."""
        self.images.append(png)
        n = len(self.images)
        cx = round(width_cm * 360000)
        cy = round(cx * height / width)
        self.body.append(
            '<w:p><w:pPr><w:jc w:val="center"/></w:pPr><w:r><w:drawing>'
            f'<wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{cx}" cy="{cy}"/>'
            f'<wp:docPr id="{n}" name="Рисунок {n}" descr="{escape(alt, {chr(34): "&quot;"})}"/>'
            '<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
            '<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:nvPicPr>'
            f'<pic:cNvPr id="{n}" name="img{n}.png"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill>'
            f'<a:blip r:embed="rIdImg{n}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr><a:xfrm>'
            f'<a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/>'
            '</a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>')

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

    def table(self, rows: list[list[Any]], widths: list[int], header: bool = True,
              center: tuple[int, ...] = (), bold: frozenset[int] = frozenset()) -> None:
        """center — графы по центру, bold — номера строк полужирным."""
        grid = "".join(f'<w:gridCol w:w="{w}"/>' for w in widths)
        shd = '<w:shd w:val="clear" w:color="auto" w:fill="EDEDED"/>'
        mid, trs = '<w:jc w:val="center"/>', []
        for i, row in enumerate(rows):
            tcs = "".join(
                f'<w:tc><w:tcPr><w:tcW w:w="{widths[j]}" w:type="dxa"/>'
                f'{shd if header and i == 0 else ""}</w:tcPr>'
                f'<w:p><w:pPr>{"<w:keepNext/>" if i in bold else ""}<w:spacing w:after="0"/>'
                f'{mid if j in center or center and header and i == 0 else ""}</w:pPr>'
                f'{self._run(c, bold=header and i == 0 or i in bold, size=18)}</w:p></w:tc>'
                for j, c in enumerate(row))
            head = "<w:tblHeader/>" if header and i == 0 else ""
            trs.append(f"<w:tr><w:trPr><w:cantSplit/>{head}</w:trPr>{tcs}</w:tr>")
        self.body.append(f'<w:tbl><w:tblPr><w:tblStyle w:val="Grid"/><w:tblW w:w="{sum(widths)}" w:type="dxa"/>'
                         f'</w:tblPr><w:tblGrid>{grid}</w:tblGrid>{"".join(trs)}</w:tbl>')
        self.p()

    def save(self, path: Path) -> None:
        ns = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
              'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
              'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"')
        page = ('<w:pgSz w:w="23811" w:h="16838" w:orient="landscape"/><w:pgMar w:top="567" w:right="425" '
                'w:bottom="794" w:left="1134" w:header="284" w:footer="340" w:gutter="0"/>') if self.wide else (
            '<w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1134" w:right="850" w:bottom="1134" '
            'w:left="1701" w:header="709" w:footer="709" w:gutter="0"/>')
        ref = '<w:footerReference w:type="default" r:id="rIdFoot"/>' if self.footer else ""
        sect = f"<w:sectPr>{ref}{page}</w:sectPr>"

        def number(code: str) -> str:
            return "".join(f'<w:r>{x}</w:r>' for x in ('<w:fldChar w:fldCharType="begin"/>',
                                                       f'<w:instrText xml:space="preserve"> {code} </w:instrText>',
                                                       '<w:fldChar w:fldCharType="separate"/>', "<w:t>1</w:t>",
                                                       '<w:fldChar w:fldCharType="end"/>'))
        foot = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:ftr {ns}><w:p><w:pPr><w:jc w:val="right"/>'
                f'</w:pPr>{self._run(self.footer + " · лист ")}{number("PAGE")}{self._run(" из ")}{number("NUMPAGES")}'
                '</w:p></w:ftr>')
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
                  '<Default Extension="png" ContentType="image/png"/>'
                  '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.'
                  'wordprocessingml.document.main+xml"/>'
                  + ('<Override PartName="/word/footer1.xml" ContentType="application/vnd.openxmlformats-officedocument.'
                     'wordprocessingml.footer+xml"/>' if self.footer else "") +
                  '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.'
                  'wordprocessingml.styles+xml"/></Types>')
        rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
                'officeDocument" Target="word/document.xml"/></Relationships>')
        doc_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
                    'styles" Target="styles.xml"/>'
                    + ('<Relationship Id="rIdFoot" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
                       'relationships/footer" Target="footer1.xml"/>' if self.footer else "")
                    + "".join(f'<Relationship Id="rIdImg{n}" Type="http://schemas.openxmlformats.org/officeDocument/'
                              f'2006/relationships/image" Target="media/img{n}.png"/>'
                              for n in range(1, len(self.images) + 1)) + '</Relationships>')
        path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("[Content_Types].xml", ctypes)
            z.writestr("_rels/.rels", rels)
            z.writestr("word/document.xml", document)
            z.writestr("word/styles.xml", styles)
            z.writestr("word/_rels/document.xml.rels", doc_rels)
            if self.footer:
                z.writestr("word/footer1.xml", foot)
            for n, png in enumerate(self.images, 1):
                z.writestr(f"word/media/img{n}.png", png)


# ---------------------------------------------------------------------- записка
def _v(x: Any, d: int = 2, unit: str = "") -> str:
    if x is None or x == "":
        return "—"
    s = f(x, d) if isinstance(x, (int, float)) else str(x)
    return f"{s} {unit}".strip()


def _regimes(doc: Docx, sheet: Any) -> None:
    """Проверки режимов: ГВС, пьезометр, насосы, кавитация, расходомер — с графиками, как в программе."""
    a, hy, font = sheet.analysis, sheet.hydro, chart_font(sheet.man.font_path)

    def chart(c: Canvas | None, caption: str) -> None:
        if c is None or font is None:
            return
        doc.image(c.png(font), c.w, c.h, caption)
        doc.p(caption, center=True, italic=True, size=18)
    doc.h("4. Проверка режимов")
    if font is None:
        doc.p("Графики не вставлены: на компьютере нет ни чертёжного шрифта, ни Arial.", italic=True)
    n = 0

    def sub(title: str) -> None:
        nonlocal n
        n += 1
        doc.h(f"4.{n}. {title}", 2)
    for z in hy.zones.values():
        sub(f"{z.name}: теплообменник в трёх режимах")
        two = "hx_stage1" in z.hx
        doc.table([["Режим", "τ1/τ2, °C", "tх, °C", "Q, кВт", "G сети, т/ч", "F I ст., м²" if two else "F, м²",
                    "F II ст., м²", "Всего, м²"]]
                  + [[r.name, f"{_v(r.tau1, 0)}/{_v(r.tau2, 0)}", _v(r.tc, 0), _v(r.q, 0), _v(r.g_net, 2),
                      _v(None if two and r.f2 is None else r.f1, 2),
                      _v(r.f2, 2), _v(r.f_sum, 2)] for r in z.regimes],
                  [1900, 1200, 900, 1000, 1300, 1100, 1100, 1000])
        doc.p(f"Площадь принята {next(iter(z.hx.values())).f_note}.")
    if a.piezo:
        sub("Пьезометрический график")
        seen: dict[str, Any] = {}
        for p in a.piezo:          # по каждому модулю — график одного режима с наибольшим расходом
            if p.id not in seen or p.g > seen[p.id].g:
                seen[p.id] = p
        for p in seen.values():
            chart(piezo_chart(p), f"{p.title}: давление по элементам, режим «{p.regime_name}»")
        rows = [["Контур, зона", "Режим", "P1/P2, кПа", "Расход, т/ч", "Клапан, кПа", "РДД, кПа"]]
        rows += [[p.title, p.regime_name, f"{_v(p.p1 * 1000, 0)}/{_v(p.p2 * 1000, 0)}", _v(p.g, 2), _v(p.valve_dp, 0),
                  _v(p.rdd_dp, 0) if hy.m.tech_conditions.rdd else "нет"] for p in a.piezo]
        doc.table(rows, [3000, 1700, 1400, 1200, 1100, 1100])
        doc.p(f"Уставка регулятора перепада {_v(hy.rdd_set, 0, 'кПа')}. Излишек напора в каждом режиме гасят "
              "регулирующий клапан и регулятор перепада.")
    if a.pumps:
        sub("Насосы: рабочие точки")
        for pc in a.pumps:
            chart(pump_chart(pc) if pc.curve or pc.nominal else None, f"{pc.title}: характеристики насоса и сети")
            doc.p(f"{pc.title}. {pc.text}")
    if a.cavitation:
        sub("Кавитация регулирующих клапанов и регулятора перепада")
        doc.table([["Клапан", "Режим", "P1, МПа", "z", "Δp, кПа", "Δp доп, кПа", "Вывод"]]
                  + [[c.title, c.regime, _v(c.p1, 2), _v(c.z, 2) + ("" if c.z_src == "pick" else "*"), _v(c.dp, 0),
                      _v(c.dp_allow, 0), "нет кавитации" if c.ok else "ВОЗМОЖНА"] for c in a.cavitation],
                  [2900, 1700, 900, 700, 900, 1100, 1300])
        doc.p("Δp доп = z·(P1 − Pнас), абсолютные давления. " + dp_allow_text(a.cavitation[0]) + "."
              + (" * z — допущение до подбора клапана." if any(c.z_src != "pick" for c in a.cavitation) else ""),
              size=18, italic=True)
    sub("Расходомер узла учёта")
    chart(meter_chart(a.meter), "Диапазоны расходомеров и расходы по режимам")
    doc.p(a.meter.text)
    if any(m.src != "pick" for m in a.meter.meters):
        doc.p(f"Диапазоны приборов без паспорта — допущение: Gmax при {_v(hy.s.meter_v_max, 1)} м/с, "
              f"Gmax/Gmin = {_v(hy.s.meter_range, 0)}.", size=18, italic=True)


def _pipes(doc: Docx, sheet: Any) -> None:
    """Трубопроводы по участкам: длина, потери, изоляция; потери обвязки по контурам."""
    hy, tubes, s = sheet.hydro, sheet.pipes, sheet.model.calc
    doc.h("6. Трубопроводы и изоляция")
    rows: list[list[Any]] = [["Труба", "Участок", "DN", "L, м", "G, т/ч", "v, м/с", "ζ", "Δp, кПа", "Изоляция, мм"]]
    for p in tubes.pipes:
        rows.append([p.run.code, f"{p.run.start} → {p.run.end}", p.dn or "—",
                     _v(p.length, 1) + ("" if p.src == "in" else "*"), _v(p.g, 2), _v(p.v, 2), _v(p.zeta, 1),
                     _v(p.dp, 2), p.iso or "—"])
    doc.table(rows, [700, 3300, 550, 700, 800, 750, 650, 900, 1050])
    doc.p("* — длина по предварительной трассе на плане ИТП или допущение для резервной ветви.", italic=True, size=18)
    doc.p(f"Потери: трение по Альтшулю, эквивалентная шероховатость {_v(s.pipe_ke, 2, 'мм')}; местные сопротивления — "
          "справочные средние значения. Расход — наибольший по режимам.")
    names = {**{k: c.c.name for k, c in hy.circ.items()}, **{k: z.name for k, z in hy.zones.items()}}
    loss = [["Контур, зона", "По сетевой воде, кПа", "По нагреваемой воде, кПа"]]
    loss += [[names[k], *(_v(hy.itp(k, side), 1) + ("" if side in tubes.losses.get(k, {}) else " (настройка)")
                          for side in ("net", "sec"))] for k in names]
    doc.table(loss, [4300, 2600, 2600])
    if tubes.reducers:
        doc.p("Переходы диаметров у арматуры: " + "; ".join(
            f"{spec_name(b, s, z, PIPE_OD)} — {n} шт." for (z, b, s), n in spec_count(tubes.reducers).items())
            + ". Сопротивление — как у плавного перехода с углом 45° (Crane TP-410).")
    if sheet.press and sheet.press.checks:
        doc.p("Проверки гидравлики (ИТП от ввода до выходов к системам):")
        doc.table([["Результат", "Проверка", "Пояснение"], *[
            [{"e": "Ошибка", "w": "Внимание", "o": "Выполнено"}[c.level], c.title, c.text] for c in
              sheet.press.checks]],
            [1300, 3300, 4900])
    doc.p(f"Изоляция — цилиндры НГ, λ = {_v(s.iso_lambda, 3)} Вт/(м·К), коэффициент района K = {_v(s.iso_k, 2)}. Толщина — "
          "по нормам плотности теплового потока в помещении (СП 61.13330.2012, табл. 4 и 5) и температуре поверхности "
          "не выше 40 °C; на холодной воде — без конденсата.")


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
                              "СП 131.13330.2025, табл. 5.1"],
                             ["Температурный график сети τ1/τ2", f"{_v(curve.get('tau1'), 0)}/{_v(curve.get('tau2'), 0)} °C", "ТУ"],
                             ["Срезка графика / точка излома", f"{_v(curve.get('cutoff'), 0)} / {_v(curve.get('break_point'), 0)} °C",
                              "ТУ"]]
    for name, val in (("Давление в подающем P1 (расч. / мин. / макс.)", (tc.p1, tc.p1_min, tc.p1_max)),
                      ("Давление в обратном P2 (расч. / мин. / макс.)", (tc.p2, tc.p2_min, tc.p2_max))):
        rows.append([name, " / ".join(_v(x) for x in val) + " МПа", "ТУ"])
    rows.append(["Статическое давление", _v(tc.pst, 2, "МПа"), "ТУ"])
    doc.table(rows, [5000, 2600, 1900])
    doc.p("Вторичные контуры", bold=True)
    doc.table([["Контур", "Q, кВт", "t1/t2, °C", "Δp сист., кПа", "Отметка, м", "Объём, л", "Pдоп, МПа",
                "Присоединение"]]
              + [[f"{c.id} · {c.name}", _v(c.q_kw, 0), f"{_v(c.t_supply, 0)}/{_v(c.t_return, 0)}",
                  _v(c.dp_system_kpa, 0), _v(c.h_top_m, 1), _v(c.volume_l, 0), _v(c.p_allow_mpa, 2),
                  CONNECTION[c.connection]] for c in m.circuits], [2300, 800, 900, 1000, 950, 900, 950, 1700])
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
               ["Запас напора насоса", _v(cs.pump_margin_pct, 0, "%")],
               ["Коэффициент начала кавитации z до подбора клапана", _v(cs.cav_z, 2)]], [6600, 2900])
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

    if sheet.analysis is not None and hy is not None:
        _regimes(doc, sheet)

    doc.h("5. Расчёт и подбор по позициям")
    n = 0
    for r in sheet.spec:
        ec: ElementCalc | None = r.calc
        if ec is None or not ec.groups:
            continue
        n += 1
        doc.h(f"5.{n}. Поз. {r.pos} — {r.name}", 2)
        if r.marka:
            doc.p(f"Принято: {r.marka}" + (f", {r.vendor}" if r.vendor else "") + f". Количество: {r.qty} {r.unit}.")
        rows = [["Параметр", "Значение", "Источник", "Формула и подстановка"]]
        for gname, items in ec.groups:
            rows.append([gname.upper(), "", "", ""])
            rows += [[x.name, x.value, SRC.get(x.src, x.src), x.formula] for x in items]
        doc.table(rows, [2700, 1700, 1100, 4000])
        for w in ec.warnings:
            doc.p(f"Внимание: {w}", italic=True, size=18)

    if sheet.pipes and any(p.length for p in sheet.pipes.pipes):
        _pipes(doc, sheet)

    warns = hy.all_warnings() if hy is not None else []
    if warns:
        doc.h("7. Замечания расчёта")
        for w in warns:
            doc.p(f"— {w}")
    out = path if path.suffix.lower() == ".docx" else path.with_name(path.name + ".docx")
    doc.save(out)
    return out
