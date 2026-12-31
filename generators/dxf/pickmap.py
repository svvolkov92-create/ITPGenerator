"""Карта элементов листа для живой схемы: по щелчку программа показывает параметры элемента.

Координаты — миллиметры листа (как в DXF). Интерфейс переводит щелчок в эти координаты через
view — габарит, по которому построен SVG (лист плюс поля предпросмотра).
"""
from __future__ import annotations

from ezdxf.colors import aci2rgb

from .answers import FIELDS, calc_hint, edit_codes
from .assemble import OWN_DN, Sheet
from .calcparams import dn_for, velocity
from .edits import keep_reason
from .geometry import Rect
from .network import REGIMES, Run
from .svgview import MARGIN

SKIP = {"ITP_UZEL", "ITP_STRELKA", "ITP_MARKA_TRUB", "ITP_VYNOSKA"}
HIDDEN_ATTRS = {"POS", "KOD_BD", "KONTUR", "TAG", "ZNAK"}
ATTR_NAMES = {"MARKA": "Тип, марка", "DN": "Условный проход DN", "DN2": "Меньший диаметр DN", "PN": "PN",
              "KVS": "Kvs, м³/ч", "NASTR": "Настройка", "DP_SET": "Уставка перепада, кПа",
              "PSET": "Давление настройки, МПа", "DIAP": "Диапазон измерений", "NAIM": "Наименование",
              "G": "Подача, м³/ч", "H": "Напор, м", "N": "Мощность, кВт", "Q": "Тепловая мощность, кВт",
              "F": "Площадь поверхности, м²", "V": "Объём, л"}


def _aci_hex(aci: int) -> str:
    """Цвет слоя трубопровода, как на схеме (на белом фоне ACI 7 — чёрный)."""
    if aci in (7, 0, 256):
        return "#1b1a18"
    r, g, b = aci2rgb(aci)
    return f"#{r:02x}{g:02x}{b:02x}"


def _short(title: str) -> str:
    """«Манометр показывающий по месту (PG) с краном…» → «манометр показывающий»."""
    return " ".join(title.split("(")[0].split(",")[0].split()[:2]).lower()


def spec_rows(sheet: Sheet) -> list[dict]:
    """Строки спецификации для программы: с состоянием подбора и расчётными параметрами."""
    out = []
    m = sheet.model
    for r in sheet.spec:
        keys = sorted({k for k in r.keys if k})
        eq = {**m.equipment_defaults.get(r.block, {}), **(m.equipment.get(keys[0], {}) if keys else {})}
        kind = r.calc.kind if r.calc is not None else "generic"
        fields = [{"code": c, "label": FIELDS[c][0], "unit": FIELDS[c][1], "value": eq.get(c, ""),
                   "calc": calc_hint(c, r.calc)}
                  for c in edit_codes(kind, set(sheet.man.block(r.block).tags))] if r.block else []
        out.append({"fields": fields, "info": eq.get("INFO", ""), "pos": r.pos, "section": r.section,
                    "name": r.name, "marka": r.marka, "code": r.code,
                    "vendor": r.vendor, "unit": r.unit, "qty": r.qty, "mass": r.mass, "note": r.note,
                    "status": r.status, "summary": r.summary, "kontur": r.kontur, "block": r.block,
                    "keys": keys, "calc": r.calc.as_dict() if r.calc is not None else None})
    return out


def _run_dn(sheet: Sheet, run: Run) -> int:
    """DN участка по арматуре на нём (у клапанов и счётчиков — свой, по расчёту); 0 — арматуры нет."""
    given = sheet.run_dn.get(run.id, "")
    if given:
        return int(given.split()[-1])
    found = [int(r.value) for ins in run.inserts if ins.block not in OWN_DN and ins.meta.get("calc") is not None
             for r in ins.meta["calc"].rows() if r.name == "Условный проход DN" and str(r.value).isdigit()]
    return max(found, default=0)


def _run_info(sheet: Sheet, run: Run, size: int) -> dict:
    """Участок для карточки: откуда и куда, расход, температура и скорость по режимам, DN, элементы по ходу."""
    g, t, regime = run.design()
    if not size:                       # на участке нет арматуры: магистраль — по DN магистрали, иначе по скорости
        main = sheet.dns.get(run.code, "") if "MAINS" in run.modules else ""
        assert sheet.hydro is not None
        size = int(main.split()[-1]) if main else dn_for(g, sheet.hydro.s.v_max, t if t is not None else 60) or 0

    def speed(g_: float | None, t_: float | None) -> float | None:
        return round(velocity(g_, size, t_ if t_ is not None else 60), 2) if g_ and size else None
    regimes = [{"name": name, "g": round(rg, 3) if rg else None, "t": round(rt, 1) if rt is not None else None,
                "v": speed(rg, rt)} for rid, name in REGIMES for rg, rt in [run.flow[rid]]]
    items: dict[str, str] = {}
    for ins in run.inserts:
        pos = ins.attrs.get("POS", "")
        if pos:
            items.setdefault(pos, f"поз. {pos} {_short(sheet.man.block(ins.block).title)}")
    return {"id": run.id, "module": run.module, "segs": [[round(v, 2) for v in s] for s in run.segs],
            "from": run.start, "to": run.end, "note": run.note, "regime": regime, "regimes": regimes,
            "g": round(g, 3) if g else None, "t": round(t, 1) if t is not None else None, "v": speed(g, t),
            "dn": f"DN {size}" if size else "", "items": list(items.values())}


def pick_map(sheet: Sheet, margin: float = MARGIN) -> dict:
    man = sheet.man
    fmt = sheet.format
    w, h = (fmt.w, fmt.h) if fmt else (0.0, 0.0)
    rows = {str(r.pos): r for r in sheet.spec}
    elements = []
    for ins in sheet.d.inserts:
        if ins.block in SKIP:
            continue
        bd = man.block(ins.block)
        r = bd.world_rect(ins.pl)
        pos = ins.attrs.get("POS", "")
        row = rows.get(pos)
        params = [{"name": ATTR_NAMES.get(k, k), "value": v} for k, v in ins.attrs.items()
                  if v and k not in HIDDEN_ATTRS]
        elements.append({
            "title": bd.title, "block": ins.block, "key": ins.meta.get("key") or "",
            "pos": pos, "tag": ins.attrs.get("TAG", ""), "kontur": ins.attrs.get("KONTUR", ""),
            "spec": row.name if row else "", "unit": row.unit if row else "", "qty": row.qty if row else None,
            "params": params, "rect": [round(r.x0, 2), round(r.y0, 2), round(r.x1, 2), round(r.y1, 2)],
            "slot": ins.meta.get("slot", ""), "add": ins.meta.get("add", ""),
            "keep": keep_reason(ins.block) if ins.meta.get("slot") else "",
            "module": ins.meta.get("module", ""), "pipe": ins.meta.get("pipe") or ins.meta.get("tap_on") or "",
            "calc": ins.meta["calc"].as_dict() if ins.meta.get("calc") is not None else None,
        })
    pipes: dict[str, dict] = {}
    for p in sheet.d.polys:
        if p.kind != "pipe" or not p.code:
            continue
        st = man.pipe_styles.get(p.code, {})
        e = pipes.setdefault(p.code, {"code": p.code, "name": st.get("name", ""), "dn": sheet.dns.get(p.code, ""),
                                      "color": _aci_hex(st.get("aci", 7)), "segs": [], "runs": []})
        e["segs"] += [[round(a[0], 2), round(a[1], 2), round(b[0], 2), round(b[1], 2)] for a, b in p.segments()]
    if sheet.net:
        sizes = {run.id: _run_dn(sheet, run) for run in sheet.net.runs}
        sizes.update({p.run.id: p.dn for p in (sheet.pipes.pipes if sheet.pipes else []) if p.dn})
        for run in sorted(sheet.net.runs, key=lambda r: r.twin is not None):     # резервные ветви — в конце
            if run.segs:
                own = sizes[run.id] or (sizes[run.twin] if run.twin is not None else 0)
                pipes[run.code]["runs"].append(_run_info(sheet, run, own))
    return {"view": {"x0": -margin, "y1": h + margin, "w": w + 2 * margin, "h": h + 2 * margin},
            "format": fmt.name if fmt else "", "elements": elements, "pipes": list(pipes.values())}


def movables(sheet) -> list[dict]:
    """Что можно сдвинуть мышью: выноски, подписи у концов трубопроводов, модули. Координаты — мм листа.
    base — значение сдвига сейчас: программа прибавляет к нему перемещение и хранит в проекте."""
    shifts = sheet.model.scheme.shifts
    out: list[dict] = []

    def add(ident: str, kind: str, title: str, r, base) -> None:
        out.append({"id": ident, "kind": kind, "title": title, "box": [round(v, 2) for v in (r.x0, r.y0, r.x1, r.y1)],
                    "base": [round(v, 2) for v in base], "moved": ident in shifts})
    texts = {t.meta["id"]: t.rect() for t in sheet.leaders.texts if t.meta.get("kind") == "leader"}
    for p in sheet.leaders.polys:
        if p.kind == "leader" and p.meta.get("id") in texts:
            tip, knee, end = p.points[0], p.points[1], p.points[-1]
            r = texts[p.meta["id"]].union(Rect.around([knee, end]))
            add(p.meta["id"], "leader", f"Выноска поз. {p.meta['pos']}", r, (knee[0] - tip[0], knee[1] - tip[1]))
    for ins in sheet.leaders.inserts:
        x, y = ins.pl.insert
        add(ins.meta["id"], "leader", f"Выноска поз. {ins.meta['pos']}", Rect(x + 5, y + 5, x + 15, y + 9.5), (5, 5))
    labels: dict[str, list] = {}
    for t in sheet.d.texts:
        if t.meta.get("label"):
            labels.setdefault(t.meta["label"], []).append(t)
    for ident, ts in labels.items():
        r = ts[0].rect()
        for t in ts[1:]:
            r = r.union(t.rect())
        add(ident, "label", "Подпись «" + " ".join(t.text for t in ts if not t.meta.get("dn_line")) + "»", r,
            shifts.get(ident, (0, 0)))
    for inst, r in sheet.module_boxes.items():
        if inst != "INLET":
            add(f"module:{inst}", "module", f"Модуль {inst}", r, shifts.get(f"module:{inst}", (0, 0)))
    return out
