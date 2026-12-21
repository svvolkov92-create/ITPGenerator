"""Запись схемы в DXF: копия библиотеки как шаблон, очищенное пространство модели (ТЗ 7.2, 7.5).

ezdxf.addons.Importer не используется: он не переносит XDATA портов (проверено при сборке библиотеки).
"""
from __future__ import annotations

from pathlib import Path

import ezdxf
from ezdxf.document import Drawing as DxfDocument
from ezdxf.enums import TextEntityAlignment

from .assemble import Sheet

ALIGN = {"ML": TextEntityAlignment.MIDDLE_LEFT, "MR": TextEntityAlignment.MIDDLE_RIGHT,
         "MC": TextEntityAlignment.MIDDLE_CENTER, "BC": TextEntityAlignment.BOTTOM_CENTER,
         "TC": TextEntityAlignment.TOP_CENTER, "BL": TextEntityAlignment.BOTTOM_LEFT}


def write_dxf(sheet: Sheet, lib_dxf: Path, out: Path) -> None:
    build_doc(sheet, lib_dxf).saveas(out)


def build_doc(sheet: Sheet, lib_dxf: Path) -> DxfDocument:
    """Документ DXF в памяти — для записи в файл и для живого предпросмотра без файла."""
    doc = ezdxf.readfile(lib_dxf)
    msp = doc.modelspace()
    for e in list(msp):
        msp.delete_entity(e)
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

    full = sheet.all
    for ins in full.inserts:
        layer = "ITP_VYNOSKA" if ins.block == "ITP_VYNOSKA" else "ITP_UGO"
        attribs = {"layer": layer, "rotation": ins.pl.rotation}
        if ins.pl.mirror:
            attribs["xscale"] = -1
        ref = msp.add_blockref(ins.block, ins.pl.insert, dxfattribs=attribs)
        if ins.attrs:
            ref.add_auto_attribs(ins.attrs)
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
        msp.add_text(t.text, height=t.height, dxfattribs={"layer": t.layer, "style": "ITP_GOST"}) \
           .set_placement(t.pos, align=ALIGN[t.align])
    return doc
