# -*- coding: utf-8 -*-
"""
Проверка согласованности DXF-библиотеки ITP_UGO и манифеста.
Запуск: python validate_library.py [путь_к_dxf] [путь_к_manifest]
Код возврата 0 — без ошибок. Запускать после любой правки блоков в CAD.
"""
import json
import sys
from pathlib import Path

import ezdxf

here = Path(__file__).parent / "out"
dxf_path = Path(sys.argv[1]) if len(sys.argv) > 1 else here / "ITP_UGO_library.dxf"
man_path = Path(sys.argv[2]) if len(sys.argv) > 2 else here / "ITP_UGO_manifest.json"

doc = ezdxf.readfile(dxf_path)
man = json.loads(man_path.read_text(encoding="utf-8"))
errors, warns = [], []
TOL = 1e-6

# слои и типы линий
for lay in man["layers"]:
    if lay["name"] not in doc.layers:
        errors.append(f"нет слоя {lay['name']}")
for ps in man["pipe_styles"]:
    if ps["layer"] not in doc.layers:
        errors.append(f"нет слоя трубопровода {ps['layer']}")
for lt in man["linetypes"]:
    if lt["name"] not in doc.linetypes:
        errors.append(f"нет типа линии {lt['name']}")
if doc.layers.get("ITP_PORT").dxf.plot != 0:
    errors.append("слой ITP_PORT должен быть непечатаемым")

names = set()
for bm in man["blocks"]:
    n = bm["name"]
    if n in names:
        errors.append(f"{n}: дублируется в манифесте")
    names.add(n)
    blk = doc.blocks.get(n)
    if blk is None:
        errors.append(f"{n}: блока нет в DXF")
        continue
    # порты
    dxf_ports = {}
    for e in blk.query("POINT"):
        if e.dxf.layer != "ITP_PORT":
            warns.append(f"{n}: POINT не на слое ITP_PORT")
            continue
        try:
            xd = e.get_xdata("ITP_PORT")
        except ezdxf.DXFValueError:
            errors.append(f"{n}: порт без XDATA ITP_PORT в {tuple(e.dxf.location)}")
            continue
        pname, kind, dx, dy = (v for _, v in xd)
        dxf_ports[pname] = (e.dxf.location.x, e.dxf.location.y, kind, dx, dy)
    man_ports = {p["name"]: p for p in bm["ports"]}
    for pn in set(man_ports) - set(dxf_ports):
        errors.append(f"{n}: порт {pn} есть в манифесте, нет в DXF")
    for pn in set(dxf_ports) - set(man_ports):
        errors.append(f"{n}: порт {pn} есть в DXF, нет в манифесте")
    for pn in set(man_ports) & set(dxf_ports):
        mp, (x, y, kind, dx, dy) = man_ports[pn], dxf_ports[pn]
        if abs(mp["x"] - x) > TOL or abs(mp["y"] - y) > TOL:
            errors.append(f"{n}.{pn}: координаты DXF ({x},{y}) ≠ манифест ({mp['x']},{mp['y']})")
        if mp["kind"] != kind:
            errors.append(f"{n}.{pn}: тип {kind} ≠ {mp['kind']}")
        if abs(mp["dir"][0] - dx) > TOL or abs(mp["dir"][1] - dy) > TOL:
            errors.append(f"{n}.{pn}: направление не совпадает")
        if kind != "junction" and abs((dx * dx + dy * dy) ** 0.5 - 1) > 1e-6:
            errors.append(f"{n}.{pn}: направление не единичное")
    # линейные блоки: in в (0,0)
    if "in" in man_ports and bm["base_point"].startswith("порт in"):
        p = man_ports["in"]
        if abs(p["x"]) > TOL or abs(p["y"]) > TOL:
            errors.append(f"{n}: базовая точка не совпадает с портом in")
    # атрибуты
    dxf_tags = {a.dxf.tag: a for a in blk.query("ATTDEF")}
    man_tags = {a["tag"]: a for a in bm["attributes"]}
    for t in set(man_tags) ^ set(dxf_tags):
        errors.append(f"{n}: атрибут {t} не совпадает между DXF и манифестом")
    for t in set(man_tags) & set(dxf_tags):
        if man_tags[t]["visible"] == bool(dxf_tags[t].is_invisible):
            errors.append(f"{n}.{t}: видимость не совпадает")
    # шаблон спецификации ссылается на существующие атрибуты
    sp = bm.get("spec") or {}
    if sp.get("counted"):
        import re
        for t in re.findall(r"\{(\w+)\}", sp["name_template"]):
            if t not in man_tags:
                errors.append(f"{n}: шаблон спецификации ссылается на отсутствующий атрибут {t}")
    # геометрия на слое 0
    for e in blk:
        if e.dxftype() not in ("POINT",) and e.dxf.layer != "0":
            warns.append(f"{n}: {e.dxftype()} на слое {e.dxf.layer}, ожидается 0")

for b in doc.blocks:
    if b.name.startswith("ITP_") and b.name not in names:
        warns.append(f"блок {b.name} есть в DXF, но не описан в манифесте")

print(f"Блоков в манифесте: {len(man['blocks'])}, портов: {sum(len(b['ports']) for b in man['blocks'])}")
for w in warns:
    print("ПРЕДУПРЕЖДЕНИЕ:", w)
for e in errors:
    print("ОШИБКА:", e)
print("ИТОГ:", "ошибок нет" if not errors else f"{len(errors)} ошибок")
sys.exit(1 if errors else 0)
