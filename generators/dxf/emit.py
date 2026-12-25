"""Запись схемы в DXF: копия библиотеки как шаблон, очищенное пространство модели (ТЗ 7.2, 7.5).

ezdxf.addons.Importer не используется: он не переносит XDATA портов (проверено при сборке библиотеки).
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import ezdxf
from ezdxf.document import Drawing as DxfDocument
from ezdxf.enums import MTextEntityAlignment, TextEntityAlignment

from . import crossings, fontmetrics, reducers
from .album import offsets
from .assemble import Sheet
from .drawing import Drawing

ALIGN = {"ML": TextEntityAlignment.MIDDLE_LEFT, "MR": TextEntityAlignment.MIDDLE_RIGHT,
         "MC": TextEntityAlignment.MIDDLE_CENTER, "BC": TextEntityAlignment.BOTTOM_CENTER,
         "TC": TextEntityAlignment.TOP_CENTER, "BL": TextEntityAlignment.BOTTOM_LEFT,
         "BR": TextEntityAlignment.BOTTOM_RIGHT}
MALIGN = {"ML": MTextEntityAlignment.MIDDLE_LEFT, "MR": MTextEntityAlignment.MIDDLE_RIGHT,
          "MC": MTextEntityAlignment.MIDDLE_CENTER, "BC": MTextEntityAlignment.BOTTOM_CENTER,
          "TC": MTextEntityAlignment.TOP_CENTER, "BL": MTextEntityAlignment.BOTTOM_LEFT,
          "BR": MTextEntityAlignment.BOTTOM_RIGHT}
FALLBACK_FONT = "Arial"   # только для знаков, которых нет в шрифте мастерской (например «°»)


def _mtext_with_fallback(text: str, fm: fontmetrics.FontMetrics) -> str:
    """Текст MTEXT: недостающие в шрифте знаки — во вставке другого шрифта, остальное — шрифтом стиля."""
    out = []
    for ch in text:
        if fm.has(ch) or ch.isspace():
            out.append({"\\": "\\\\", "{": "\\{", "}": "\\}"}.get(ch, ch))
        else:
            out.append(f"{{\\f{FALLBACK_FONT}|b0|i0|c204|p34;{ch}}}")
    return "".join(out)


def write_dxf(sheet: Sheet, lib_dxf: Path, out: Path) -> None:
    build_doc(sheet, lib_dxf, album=True).saveas(out)


def _new_doc(sheet: Sheet, lib_dxf: Path, reuse: DxfDocument | None = None) -> DxfDocument:
    doc = reuse or ezdxf.readfile(lib_dxf)
    msp = doc.modelspace()
    for e in list(msp):
        msp.delete_entity(e)
    if reuse:
        doc.entitydb.purge()
    doc.header["$INSUNITS"] = 4
    doc.header["$PDMODE"] = 3
    doc.header["$PDSIZE"] = 1.0
    proto = doc.layers.get("ITP_T11")
    for name in sheet.extra_layers.values():
        if name not in doc.layers:
            lay = doc.layers.add(name, color=proto.color, linetype=proto.dxf.linetype)
            lay.dxf.lineweight = proto.dxf.lineweight
    m = sheet.model
    doc.header["$PROJECTNAME"] = f"{m.project.code}"
    return doc


def compose(sheet: Sheet) -> Drawing:
    """Лист схемы целиком: с пересечениями, переходами, облаками изменений и рамкой."""
    full = crossings.redraw(sheet.all, sheet.model.scheme.crossings)
    if sheet.model.scheme.reducers == "show":
        full, _ = reducers.draw(full, sheet.man)
    full.extend(sheet.marks)
    full.extend(sheet.frame)
    return full


def digest(sheet: Sheet, full: Drawing) -> str:
    """Отпечаток всего, что _write кладёт в чертёж: одинаковый — чертёж тот же, рисовать заново незачем."""
    what = ([(i.block, i.pl, sorted(i.attrs.items())) for i in full.inserts],
            [(p.points, p.layer, p.kind) for p in full.polys],
            [(t.text, t.pos, t.height, t.align, t.layer, t.meta.get("rotation", 0)) for t in full.texts],
            sorted(sheet.extra_layers.values()))
    return hashlib.sha256(repr(what).encode()).hexdigest()


def build_doc(sheet: Sheet, lib_dxf: Path, album: bool = False, full: Drawing | None = None,
              reuse: DxfDocument | None = None) -> DxfDocument:
    """Документ DXF в памяти — для записи в файл и для живого предпросмотра без файла.
    album — все листы комплекта (если он включён в проекте), иначе только схема; full — готовый compose().
    reuse — прежний документ просмотра: библиотека в нём уже прочитана. В файл такой не пишется."""
    doc = _new_doc(sheet, lib_dxf, reuse)
    msp = doc.modelspace()
    full = full or compose(sheet)
    if not (album and sheet.pages):
        _write(msp, full)
        return doc
    xs = offsets(sheet.pages)
    for n, (p, dx) in enumerate(zip(sheet.pages, xs, strict=True), 1):
        _write(msp, full if p.scheme else p.d.shifted(dx, 0.0))
        _layout(doc, f"{n} {p.title}"[:60], p.fmt.w, p.fmt.h, dx)
    if "Layout1" in doc.layouts:
        doc.layouts.delete("Layout1")
    return doc


def page_doc(sheet: Sheet, lib_dxf: Path, n: int) -> DxfDocument:
    """Один лист комплекта (не схема) — для просмотра в программе."""
    doc = _new_doc(sheet, lib_dxf)
    _write(doc.modelspace(), sheet.pages[n].d)
    return doc


def _layout(doc: DxfDocument, name: str, w: float, h: float, dx: float) -> None:
    """Вкладка листа 1:1 с видовым экраном на его рамку в пространстве модели."""
    lay = doc.layouts.new(name)
    lay.page_setup(size=(w, h), margins=(0, 0, 0, 0), units="mm")
    vp = lay.add_viewport(center=(w / 2, h / 2), size=(w, h), view_center_point=(dx + w / 2, h / 2), view_height=h)
    vp.dxf.layer = "ITP_PORT"             # граница видового экрана не печатается


def _write(msp, full: Drawing) -> None:
    fm = fontmetrics.current()
    for ins in full.inserts:
        layer = "ITP_VYNOSKA" if ins.block == "ITP_VYNOSKA" else "ITP_UGO"
        attribs = {"layer": layer, "rotation": ins.pl.rotation}
        if ins.pl.mirror:
            attribs["xscale"] = -1
        ref = msp.add_blockref(ins.block, ins.pl.insert, dxfattribs=attribs)
        if ins.attrs:
            ref.add_auto_attribs({k: fm.clean(v) for k, v in ins.attrs.items()})
            for a in ref.attribs:
                a.dxf.rotation = 0          # видимые атрибуты всегда горизонтально
                a.dxf.layer = layer
    for p in full.polys:
        if p.kind == "leader_dot":
            x, y = p.points[0]
            pl = msp.add_lwpolyline([(x - 0.2, y, 0, 0, 1), (x + 0.2, y, 0, 0, 1)], format="xyseb", close=True,
                                    dxfattribs={"layer": p.layer})
            pl.dxf.const_width = 0.4
            continue
        msp.add_lwpolyline(p.points, dxfattribs={"layer": p.layer})
    for t in full.texts:
        text = fm.clean(t.text)
        if fm.missing(text):
            mt = msp.add_mtext(_mtext_with_fallback(text, fm),
                               dxfattribs={"layer": t.layer, "style": "ITP_GOST", "char_height": t.height,
                                           "rotation": t.meta.get("rotation", 0)})
            mt.set_location(t.pos, attachment_point=MALIGN[t.align])
            continue
        msp.add_text(text, height=t.height,
                     dxfattribs={"layer": t.layer, "style": "ITP_GOST", "rotation": t.meta.get("rotation", 0)}) \
           .set_placement(t.pos, align=ALIGN[t.align])
