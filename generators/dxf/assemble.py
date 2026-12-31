"""Сборка принципиальной схемы ИТП по шаблону топологии (ТЗ 7.3, шаги 1–10)."""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np

from . import (
    album,
    edits,
    fontmetrics,
    holders,
    ownregimes,
    piping,
    pressures,
    reducers,
    roomplan,
    routing,
    scene3d,
    signals,
)
from .analysis import Analysis, analyse
from .calcparams import Hydro, f
from .drawing import Drawing, InsertP, PolyP, TextP
from .dsl import LayoutError, ModuleBuilder, wrap_words
from .elementcalc import element_calc
from .geometry import Placement, Point, Rect, rnd, snap_up
from .hydraulics import pipe_dns
from .leaders import Obstacles, place_leaders
from .manifest import Manifest
from .model import Circuit, ProjectModel, pump_count
from .network import Network
from .router import PEND, Grid, RouteError, stub_out
from .sheetformat import PREFERRED_FORMATS, STAMP_W, SheetFormat, choose, frame
from .spec import SpecRow, apply_equipment, build_spec

DEFAULT_LAYOUT = {
    "grid": 2,                 # крупный шаг сетки размещения, мм (ТЗ 7.3)
    "gap_item": 3,             # минимальный зазор между УГО по трубопроводу
    "gap_tap": 11,             # минимальный шаг между отводами
    "tap_stub": 4,             # длина отвода от тройника до прибора
    "parallel_spacing": 14,
    "manifold_offsets": [10, 15],          # место под отсекающий кран каждого аппарата
    "manifold_offsets_relief": [18, 24],   # и под предохранительный клапан (2×50 %)
    "module_top": 30,          # от нижней магистрали до начала модулей
    "module_gap": 8,
    "band_gap": 30,
    "row_gap": 22,             # от нижнего края первого ряда до магистралей второго
    "row2_main_step": 12,      # шаг магистралей второго ряда: на них нет арматуры, только обозначения
    "riser_step": 6,           # шаг стояков, по которым магистрали переходят во второй ряд
    "lead_gap": 4,             # от ввода до первого стояка и от последнего стояка до модулей
    "stack_gap": 14,           # между рядами компактной раскладки: полки выносок и линии связи
    "text_height": 2.5,
    "marka_min_segment": 34,   # участок магистрали, на котором ставится обозначение в разрыве
}
MU_HEAD = 26               # от обхода под вводом до оси узла подпитки, мм: манометры с полками выносок
TRANSLIT = str.maketrans({"Т": "T", "В": "V", "К": "K", "Р": "R", "П": "P", "О": "O"})


@dataclass
class Sheet:
    man: Manifest
    model: ProjectModel
    template: dict
    layout: dict
    root: Path = Path()                                        # папка с библиотеками и каталогами
    d: Drawing = field(default_factory=Drawing)
    leaders: Drawing = field(default_factory=Drawing)
    spec: list[SpecRow] = field(default_factory=list)
    extra_layers: dict[str, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    expected_codes: set[str] = field(default_factory=set)
    links: list[tuple[str, float, str]] = field(default_factory=list)
    boxes: dict[str, list[Rect]] = field(default_factory=dict)
    stamp_info: dict = field(default_factory=dict)
    marks: Drawing = field(default_factory=Drawing)            # облака изменений (album.py)
    pages: list[Any] = field(default_factory=list)             # листы комплекта (album.py), если он включён
    module_boxes: dict[str, Rect] = field(default_factory=dict)   # модуль → габарит на листе
    dns: dict[str, str] = field(default_factory=dict)          # код трубопровода → «DN …» (hydraulics.py)
    frame: Drawing = field(default_factory=Drawing)            # рамка и основная надпись (sheetformat.py)
    format: SheetFormat | None = None
    analysis: Analysis | None = None                           # проверки режимов (analysis.py)
    hydro: Hydro | None = None                                 # предварительный расчёт (calcparams.py)
    branch_dn: dict[tuple[str, str], str] = field(default_factory=dict)   # (модуль, код) → «DN …» по арматуре
    net: Network | None = None                                 # участки труб с расходом и температурой (network.py)
    run_dn: dict[int, str] = field(default_factory=dict)        # участок → «DN …» по подобранной арматуре
    plan: roomplan.Plan | None = None                          # план помещения (roomplan.py)
    scene: dict | None = None                                  # помещение в 3D: трубы, арматура, опоры (scene3d.py)
    press: pressures.Pressures | None = None                  # давления по элементам (pressures.py)
    own: list[ownregimes.OwnRegime] = field(default_factory=list)      # свои проверочные режимы (ownregimes.py)
    pipes: piping.Piping | None = None                        # длины, потери, изоляция труб (piping.py)
    edits: dict[int, str] = field(default_factory=dict)        # правка арматуры → причина отказа, пусто — принята
    slot_titles: dict[str, str] = field(default_factory=dict)  # место в шаблоне → название элемента (edits.py)
    rows: int = 1                                              # раскладка: 1, 2 (ГВС — вторым рядом) или COMPACT
    side: Rect | None = None                                   # место для таблиц слева от рядов (компактная)

    def pipe_layer(self, code: str) -> str:
        lay = self.man.pipe_layer(code)
        if lay:
            return lay
        if code not in self.extra_layers:
            self.extra_layers[code] = "ITP_" + code.translate(TRANSLIT)
            self.warnings.append(f"обозначения {code} нет в pipe_styles манифеста — создан слой "
                                 f"{self.extra_layers[code]} по образцу ITP_T11")
        return self.extra_layers[code]

    @property
    def all(self) -> Drawing:
        full = Drawing()
        full.extend(self.d)
        full.extend(self.leaders)
        return full


def fmt(v) -> str:
    if v is None or v == "":
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).replace(".", ",")


def load_json(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


# ---------------------------------------------------------------------- контексты модулей
def _has_makeup(sheet: Sheet) -> bool:
    return any(s.get("band") == "bottom" for s in sheet.template["slots"]) \
        and any(c.independent for c in sheet.model.circuits)


def _makeup_tap(sheet: Sheet, b: ModuleBuilder, main: dict) -> Point:
    """Отбор подпитки — на обратном трубопроводе ввода после расходомера по ходу воды (п. 21 Правил № 1034)."""
    x = b.nodes["t2.supply_makeup"][0][0]
    sheet.d.inserts.append(InsertP("ITP_UZEL", Placement((x, float(main["y"]))), {}, {"module": "MAINS"}))
    return x, float(main["y"])


def _instances(sheet: Sheet, slot: dict) -> list[tuple[str, dict]]:
    m, tmpl, mains = sheet.model, sheet.template, {x["id"]: x for x in sheet.template["mains"]}
    net = {role: mains[mid]["pipe"] for role, mid in slot["mains"].items()}

    def unit(redundancy: str) -> dict:
        """Обвязка параллельных теплообменников: коллекторы, свои краны и клапаны."""
        half = redundancy == "2x50"
        off = sheet.layout["manifold_offsets_relief" if half else "manifold_offsets"]
        two = redundancy.startswith("2")
        return {"hx_offsets": off, "hx_unit_relief": half, "hx_tail": 4 + max(off) if two else 8,
                "hx_side": max(off) + 6 if two else 6}
    base = {"net_sup": net.get("net_supply"), "net_ret": net.get("net_return"), "dn": sheet.dns,
            "riser": sheet.rows == COMPACT}
    if slot["slot"] == "inlet":
        rdd, place = m.tech_conditions.rdd, m.tech_conditions.rdd_place
        return [("INLET", {**base, "kontur": "Ввод тепловой сети", "rdd_return": rdd and place == "return",
                           "rdd_supply": rdd and place == "supply", "makeup": _has_makeup(sheet)})]
    if slot.get("for_each") == "circuit":
        cs: list[Circuit] = [c for c in m.circuits if c.type in slot["types"]]
        if len(cs) > slot.get("max", 6):
            raise LayoutError(f"шаблон {tmpl['id']}: контуров {len(cs)}, допускается не более {slot['max']}")
        out = []
        for c in cs:
            n = c.hx_count
            module = slot.get("by_connection", {}).get(c.connection, slot["module"])
            out.append((c.id, {**base, "dn": _module_dn(sheet, c.id), "module_file": module,
                               "sup": c.pipes[0], "ret": c.pipes[1], "name": c.name.lower()[:1] + c.name[1:],
                               "kontur": c.name, "hx_count": n, "hx_q": fmt(round(c.hx_unit_q, 1)),
                               **unit(c.hx_redundancy), "upd": c.hold_unit,
                               "pump_count": pump_count(c.pump_redundancy)}))
            sheet.expected_codes.update(c.pipes)
        return out
    if slot["slot"] == "gvs":
        assert sheet.hydro is not None
        out = []
        for z in sheet.hydro.zones.values():        # одна или две зоны ГВС — по модулю на зону
            n = 2 if z.hx_redundancy.startswith("2") else 1
            sheet.expected_codes.update(z.pipes.values())
            st1, st2 = z.hx.get("hx_stage1"), z.hx.get("hx_stage2")
            bst = z.booster == "itp"
            out.append((z.id, {**base, "dn": _module_dn(sheet, z.id),
                               "hot": z.pipes["hot"], "circ": z.pipes["circ"], "cold": z.pipes["cold"],
                               "kontur": z.name, "hx_count": n,
                               "hx_q": fmt(round(z.q_hx if n == 1 or z.hx_redundancy == "2x100" else z.q_hx / 2)),
                               "hx1_q": fmt(round(st1.q)) if st1 else "", "hx2_q": fmt(round(st2.q)) if st2 else "",
                               **unit(z.hx_redundancy),
                               "pump_count": pump_count(z.circ_redundancy),
                               "booster_itp": bst, "bst_count": pump_count(z.booster_redundancy),
                               "circ_drop": 40 if bst else 24,
                               "cold_label": "От насосной водоснабжения" if z.booster == "external"
                               else "От водопровода"}))
        return out
    raise LayoutError(f"шаблон {tmpl['id']}: неизвестный слот {slot['slot']}")


def _module_dn(sheet: Sheet, module: str) -> dict[str, str]:
    """Подписи DN внутри модуля: ответвления сети на теплообменник — по расходу этого контура."""
    assert sheet.hydro is not None
    own = {code: f"DN {dn}" for code, dn in sheet.hydro.module_dns(module).items()}
    return {**sheet.dns, **own}


# ---------------------------------------------------------------------- сборка
ROW2_SLOTS = {"gvs"}
COMPACT = 3               # раскладка «компактная»: ввод в одну линию с первым контуром, остальные — рядами под ним
LAYOUTS = {"1": 1, "2": 2, "compact": COMPACT}
MAIN_DROP = 34.0          # между подающим и обратным трубопроводами ввода в компактной раскладке, мм


def build_sheet(model: ProjectModel, root: Path) -> Sheet:
    """Лист схемы. Раскладка задана (компактная, в один ряд, в два ряда) или «авто»: компактная, если она
    ложится на обычный формат мастерской; иначе строятся и остальные и берётся лучшая из них."""
    rows = str(model.scheme.rows)
    if rows in LAYOUTS:
        return _build(model, root, LAYOUTS[rows])
    sig = _layout_signature(model)
    if sig in _ROWS_CHOICE:            # состав схемы тот же — правка чисел раскладку не меняет
        return _build(model, root, _ROWS_CHOICE[sig])

    def key(s: Sheet) -> tuple[bool, float]:
        assert s.format is not None
        return s.format.name not in PREFERRED_FORMATS, s.format.w * s.format.h
    found: list[Sheet] = []
    try:
        found.append(_build(model, root, COMPACT))
    except LayoutError:                # модуль заказчика под стояки не раскладывается — остаются ряды
        pass
    if not found or key(found[0])[0]:
        found.append(_build(model, root, 1))
        if key(found[-1])[0] and _two_rows_possible(found[-1]):
            found.append(_build(model, root, 2))
    best = min(found, key=key)
    if len(_ROWS_CHOICE) > 64:
        _ROWS_CHOICE.clear()
    _ROWS_CHOICE[sig] = best.rows
    return best


_ROWS_CHOICE: dict[str, int] = {}


def _layout_signature(model: ProjectModel) -> str:
    """Состав схемы, от которого зависит ширина рядов: модули, резервирование, зоны ГВС, формат."""
    g = model.gvs
    return json.dumps([model.scheme.template, model.scheme.sheet_format, model.scheme.signals,
                       model.tech_conditions.rdd, model.tech_conditions.rdd_place,
                       [(c.type, c.connection, c.hx_redundancy, c.pump_redundancy, c.pipes, len(c.name) // 12)
                        for c in model.circuits],
                       bool(g), g and g.zone2 is not None, g and g.zone2 and g.zone2.booster,
                       g and g.hx_redundancy, g and g.circ_pump_redundancy,
                       [(e.op, e.at, e.side, e.kind) for e in model.scheme.edits]], ensure_ascii=False, default=str)


def _two_rows_possible(sheet: Sheet) -> bool:
    return bool(sheet.boxes.get("heating")) and any(sheet.boxes.get(k) for k in ROW2_SLOTS)


def _module_shift(sheet: Sheet, inst: str) -> tuple[float, float]:
    """Ручной сдвиг модуля, кратный шагу сетки: только вправо и вниз — слева и сверху соседи и магистрали."""
    dx, dy = sheet.model.scheme.shifts.get(f"module:{inst}", (0.0, 0.0))
    g = float(sheet.layout["grid"])
    return max(0.0, round(dx / g) * g), min(0.0, round(dy / g) * g)


def _build(model: ProjectModel, root: Path, rows: int) -> Sheet:
    man = Manifest(root / "library" / "ITP_UGO_manifest.json")
    fontmetrics.use(man.font_path)
    tpath = root / "templates" / "topology" / f"{model.scheme.template}.json"
    if not tpath.exists():
        raise LayoutError(f"нет шаблона топологии {model.scheme.template}")
    tmpl = load_json(tpath)
    layout = {**DEFAULT_LAYOUT, **tmpl.get("layout", {})}
    sheet = Sheet(man, model, tmpl, layout, root=root)
    sheet.rows = rows
    sheet.hydro = Hydro(model)
    sheet.analysis = analyse(sheet.hydro)
    sheet.dns = pipe_dns(model, sheet.hydro)
    grid = float(layout["grid"])
    mains = {x["id"]: x for x in tmpl["mains"]}
    sheet.expected_codes.update(x["pipe"] for x in tmpl["mains"])
    y_low = min(x["y"] for x in tmpl["mains"])
    y_mod = math.floor((y_low - layout["module_top"]) / grid) * grid

    if rows == COMPACT:
        _compact(sheet, root, mains)
    else:
        _rows(sheet, root, mains, y_mod)
    for n, e in enumerate(model.scheme.edits):         # правка модуля, которого больше нет
        sheet.edits.setdefault(n, "этой части схемы больше нет")
        if sheet.edits[n]:
            sheet.warnings.append(f"правка схемы не применена: {edits.text(e, sheet.slot_titles)} — {sheet.edits[n]}")
    numbered = model.scheme.signals == "numbers"
    # автоматика и учёт: устройства над магистралями
    _place_automation(sheet, mains)
    apply_equipment(sheet.d, model)
    _build_network(sheet)
    _dn_from_equipment(sheet)
    _pipes(sheet)
    _apply_calc(sheet)
    sheet.own = ownregimes.solve(sheet)
    for t in sheet.d.texts:                 # подписи, сдвинутые вручную
        lx, ly = model.scheme.shifts.get(t.meta.get("label", ""), (0.0, 0.0))
        t.pos = rnd((t.pos[0] + lx, t.pos[1] + ly))
    # шаг 6: импульсные и сигнальные линии
    _route_lines(sheet)
    if numbered:
        signals.number_lines(sheet)
    # шаг 10: таблица параметров и примечания
    _parameter_table(sheet)
    if numbered:
        signals.place_strip(sheet)
    # шаг 8: позиции по спецификации
    sheet.spec = build_spec(sheet.d, man)
    if sheet.pipes:
        sheet.spec += piping.spec_rows(sheet.pipes, model, len(sheet.spec), root)
    pos_by_key = {i.meta.get("key"): i.attrs.get("POS", "") for i in sheet.d.inserts if i.meta.get("key")}
    for t in sheet.d.texts:
        if t.meta.get("pos_of"):
            t.text = pos_by_key.get(t.meta["pos_of"], "")
    for it in sheet.plan.items if sheet.plan else []:
        it.pos = pos_by_key.get(it.eq_key, "")
    if sheet.plan:
        sheet.scene = scene3d.scene(sheet.plan, sheet.pipes, root, model.equipment)
        sheet.spec += holders.spec_rows(sheet.scene, sheet.plan.room, len(sheet.spec), root)
    # шаг 9: выноски
    sheet.leaders = place_leaders(sheet.d, man, _obstacles(sheet), sheet.warnings, model.scheme.shifts)
    # лист: формат ГОСТ 2.301, рамка и основная надпись (ГОСТ Р 21.101, форма 3)
    _place_on_sheet(sheet)
    return sheet


def _module(sheet: Sheet, mdef: dict, ctx: dict, mains: dict[str, float], inst: str,
            risers: dict[str, float] | None = None, row_x: float = 0.0) -> ModuleBuilder:
    """Модуль схемы с ручными правками арматуры (edits.py)."""
    def build(d: dict, extra: float) -> ModuleBuilder:
        c = {**ctx, "hx_tail": ctx["hx_tail"] + extra} if extra and "hx_tail" in ctx else ctx
        made = ModuleBuilder(sheet.man, d, c, mains, sheet.layout, inst, sheet.pipe_layer, risers, row_x).build()
        rects = [(i, sheet.man.block(i.block).world_rect(i.pl)) for i in made.d.inserts if i.block != "ITP_UZEL"]
        for i, r in rects:
            if i.meta.get("add") and any(o is not i and r.overlaps(q, 0.1) for o, q in rects):
                raise LayoutError(f"{inst}: добавленный элемент накладывается на соседний")
        return made
    b, done = edits.assemble(mdef, inst, sheet.model.scheme.edits, build, LayoutError)
    sheet.edits.update(done)
    if done:
        sheet.slot_titles.update(edits.titles(mdef, inst, lambda block: sheet.man.block(block).title))
    return b


def _rows(sheet: Sheet, root: Path, mains: dict, y_mod: float) -> None:
    """Магистрали над модулями: все модули в один ряд или ГВС — вторым рядом под отоплением."""
    man, model, tmpl, layout = sheet.man, sheet.model, sheet.template, sheet.layout
    rows, grid = sheet.rows, float(layout["grid"])
    x_cursor, feeds = 0.0, []
    tap: Point | None = None

    modular = [s for s in tmpl["slots"] if not s.get("band")]
    row2 = [s for s in modular if rows == 2 and s["slot"] in ROW2_SLOTS]
    risers = sorted({mid for s in row2 for mid in s["mains"].values()}, key=lambda m: -mains[m]["y"])
    corridor = (len(risers) - 1) * layout["riser_step"] + 8 if risers else 0.0

    def place_row(slots: list[dict], row_mains: dict, y_mod: float, x_cursor: float, lead: float = 0.0) -> float:
        """Модули слотов цепочкой слева направо; lead — отступ перед первым модулем после ввода."""
        nonlocal tap
        for slot in slots:
            if slot["slot"] != "inlet":
                x_cursor, lead = x_cursor + lead, 0.0
            for inst, ctx in _instances(sheet, slot):
                mdef = load_json(root / "templates" / "modules" / f"{ctx.get('module_file', slot['module'])}.json")
                sx, sy = _module_shift(sheet, inst)
                y_inst = y_mod + sy
                mains_local = {role: row_mains[mid]["y"] - y_inst for role, mid in slot["mains"].items()}
                b = _module(sheet, mdef, ctx, mains_local, inst)
                if slot["slot"] == "inlet" and ctx["makeup"]:
                    tap = _makeup_tap(sheet, b, mains[slot["mains"]["net_return"]])
                bb = b.d.bounds(man)
                dx = 0.0 if slot["slot"] == "inlet" else snap_up(x_cursor - bb.x0, grid) + sx
                part = b.d.shifted(dx, y_inst)
                if row_mains is not mains:
                    for ins in part.inserts:        # нумерация позиций — по рядам: сначала первый ряд
                        ins.meta["row"] = 2
                sheet.d.extend(part)
                x_cursor = bb.x1 + dx + layout["module_gap"]
                sheet.links += [(row_mains[slot["mains"][role]]["id"], rnd((x + dx, 0))[0], kind)
                                for role, x, kind in b.main_links]
                sheet.boxes.setdefault(slot["slot"], []).append(bb.shift(dx, y_inst))
                sheet.module_boxes[inst] = bb.shift(dx, y_inst)
                for name, (p, _) in b.nodes.items():
                    if name.endswith("." + "makeup"):
                        feeds.append(rnd((p[0] + dx, p[1] + y_inst)))
        return x_cursor

    # шаги 1–3: слоты шаблона, модули цепочками вдоль трубопроводов
    place_row([s for s in modular if s not in row2], mains, y_mod, x_cursor, corridor)
    riser_x0 = snap_up(sheet.boxes["inlet"][0].x1 + 6, grid) if sheet.boxes.get("inlet") else 0.0

    # полоса подпитки внизу листа
    for slot in tmpl["slots"]:
        if slot.get("band") != "bottom" or not feeds or tap is None:
            continue
        mdef = load_json(root / "templates" / "modules" / f"{slot['module']}.json")
        lowest = sheet.d.bounds(man).y0
        band_y = math.floor((lowest - layout["band_gap"]) / grid) * grid + _module_shift(sheet, "MU")[1]
        after = snap_up(sheet.boxes["inlet"][0].x1 + 8 + corridor, grid) if risers else tap[0]    # правее стояков
        ctx = {"src_pipe": mains[slot["mains"]["source"]]["pipe"], "tap_x": tap[0], "band_y": band_y,
               "items_x": after, "items_apart": after > tap[0],
               "feed_nodes": feeds, "pump_count": pump_count(model.makeup_pump_redundancy), "kontur": "Подпитка",
               "dn": sheet.dns}
        mains_world = {role: mains[mid]["y"] for role, mid in slot["mains"].items()}
        b = _module(sheet, mdef, ctx, mains_world, "MU")
        sheet.d.extend(b.d)
        sheet.module_boxes["MU"] = b.d.bounds(man)
        label_x = tap[0] - 3
        sheet.d.texts.append(TextP("Подпитка независимых контуров", (label_x, band_y + 3), 2.5, "MR"))

    all_mains = dict(mains)
    if row2:
        all_mains.update(_second_row(sheet, row2, mains, risers, riser_x0, place_row))
    # шаг 2: магистрали на отметках шаблона, обозначения в разрыве (шаг 7)
    _draw_mains(sheet, all_mains)


def _compact(sheet: Sheet, root: Path, mains: dict) -> None:
    """Компактная раскладка: ввод продолжается первым контуром в одну линию, остальные модули — рядами под
    ним; магистрали уходят вниз стояками сразу за вводом, узел подпитки занимает место под вводом."""
    man, L, grid = sheet.man, sheet.layout, float(sheet.layout["grid"])
    slots = [s for s in sheet.template["slots"] if not s.get("band")]
    inlet = next(s for s in slots if s["slot"] == "inlet")
    supply, ret = inlet["mains"]["net_supply"], inlet["mains"]["net_return"]
    y_in = {supply: 0.0, ret: -MAIN_DROP}
    for m in mains.values():
        m["y"] = y_in.get(m["id"], -MAIN_DROP)

    def module(code: str, ctx: dict, inst: str, risers: dict | None, row_x: float = 0.0) -> ModuleBuilder:
        mdef = load_json(root / "templates" / "modules" / f"{code}.json")
        return _module(sheet, mdef, ctx, {"net_supply": 0.0, "net_return": -MAIN_DROP}, inst, risers, row_x)

    b_in = b = module(inlet["module"], _instances(sheet, inlet)[0][1], "INLET", None)
    sheet.d.extend(b.d)
    box = b.d.bounds(man)
    sheet.boxes["inlet"], sheet.module_boxes["INLET"] = [box], box
    ends = {inlet["mains"][role]: x for role, x, _ in b.main_links}

    # стояки: обратный — первым, сборный (до I ступени ГВС) — последним, тогда они меньше пересекаются с рядами
    order = [ret, supply, *(m for m in mains if m not in (ret, supply))]
    band = next((s for s in sheet.template["slots"] if s.get("band") == "bottom"), None)
    makeup = _has_makeup(sheet)
    x0 = snap_up(max(ends.values()) + L["lead_gap"], grid)
    xs = {mid: x0 + k * L["riser_step"] for k, mid in enumerate(order)}
    x_mu = x0 + len(order) * L["riser_step"]
    row_x = (x_mu if makeup else x_mu - L["riser_step"]) + 2 * L["lead_gap"]
    links: dict[str, list[tuple[float, str]]] = {mid: [] for mid in order}

    feeds: list[tuple[Point, float]] = []
    bottom, n = 0.0, 0
    for slot in slots:
        if slot is inlet:
            continue
        for inst, ctx in _instances(sheet, slot):
            sx, sy = _module_shift(sheet, inst)
            risers = {role: xs[mid] for role, mid in slot["mains"].items()}
            ctx["row_x"] = row_x + sx
            b = module(ctx.get("module_file", slot["module"]), ctx, inst, risers, ctx["row_x"])
            bb = b.d.bounds(man)
            top = -min(y for role, y, _ in b.main_links if role == "net_supply")      # подающий — на оси ввода
            y = (top if n == 0 else math.floor((bottom - L["stack_gap"] - bb.y1) / grid) * grid) + sy
            n += 1
            part = b.d.shifted(0.0, y)
            for ins in part.inserts:
                ins.meta["row"] = n
            sheet.d.extend(part)
            box = bb.shift(0.0, y)
            sheet.boxes.setdefault(slot["slot"], []).append(box)
            sheet.module_boxes[inst] = box
            bottom = box.y0
            for role, yl, kind in b.main_links:
                links[slot["mains"][role]].append((yl + y, kind))
            for name, (p, _) in b.nodes.items():
                if name.endswith(".makeup"):
                    bottom = math.floor((box.y0 - 8) / grid) * grid
                    feeds.append((rnd((p[0], p[1] + y)), bottom))

    if makeup and feeds:
        assert band is not None
        src = mains[band["mains"]["source"]]
        tap = _makeup_tap(sheet, b_in, src)
        y_top = math.floor((sheet.boxes["inlet"][0].y0 - 4) / grid) * grid + _module_shift(sheet, "MU")[1]
        n_pumps = pump_count(sheet.model.makeup_pump_redundancy)
        ctx = {"src_pipe": src["pipe"], "tap_x": tap[0], "tap_y": tap[1], "jog_y": y_top, "mu_riser": x_mu,
               "feed_rows": feeds, "pump_count": n_pumps, "kontur": "Подпитка", "dn": sheet.dns}
        busy = [y for v in links.values() for y, _ in v]

        def makeup_unit(x: float) -> Drawing:
            """Узел подпитки от отметки x: левее отбора — с обходом под вводом."""
            y = y_top - MU_HEAD
            while any(abs(y - q) < 3 for q in busy):             # не по одной линии с присоединениями рядов
                y -= grid
            return module(f"{band['module']}U", {**ctx, "mu_x": x, "mu_y": y, "jog": x < tap[0]}, "MU", None).d

        part = makeup_unit(tap[0])
        row = [man.block(i.block).world_rect(i.pl) for i in part.inserts
               if i.meta.get("role") and not i.meta["role"].startswith("mu_branch")]
        shift = max(0.0, snap_up(max(r.x1 for r in row) + 2 * L["lead_gap"] - x0, grid))     # узел — до стояков
        sheet.d.extend(makeup_unit(tap[0] - shift) if shift else part)
        box = Rect(min(r.x0 for r in row), min(r.y0 for r in row), max(r.x1 for r in row),
                   max(r.y1 for r in row)).shift(-shift, 0.0)
        sheet.module_boxes["MU"] = box
        sheet.d.texts.append(TextP("Подпитка независимых контуров", (box.x0, box.y0 - 4), 2.5, "ML"))
    _draw_risers(sheet, mains, xs, links, ends)


def _draw_risers(sheet: Sheet, mains: dict, xs: dict[str, float], links: dict, ends: dict[str, float]) -> None:
    """Стояки магистралей: от ввода вниз через все присоединения; узел — где сходятся три трубы."""
    L = sheet.layout

    def pipe(m: dict, a: Point, b: Point) -> None:
        sheet.d.polys.append(PolyP([a, b], sheet.pipe_layer(m["pipe"]), "pipe", m["pipe"],
                                   {"module": "MAINS", "riser": a[0] == b[0]}))
    for mid, x_end in ends.items():
        pipe(mains[mid], (x_end, mains[mid]["y"]), (xs[mid], mains[mid]["y"]))
    level = [(a, b) for p in sheet.d.polys if p.kind == "pipe" for a, b in p.segments() if a[1] == b[1]]
    for mid, x in xs.items():
        m = mains[mid]
        ys = [y for y, _ in links[mid]] + ([m["y"]] if mid in ends else [])
        if len(ys) < 2:
            sheet.warnings.append(f"магистраль {mid} ({m['pipe']}): присоединений меньше двух — не построена")
            continue
        uniq = sorted(set(ys), reverse=True)
        for y in uniq:
            if ys.count(y) + (y < uniq[0]) + (y > uniq[-1]) > 2:
                sheet.d.inserts.append(InsertP("ITP_UZEL", Placement((x, y)), {}, {"module": "MAINS"}))
        down = m.get("flow", "R") == "R"                 # к потребителям — вниз, к вводу — вверх
        for top, low in pairwise(uniq):
            # обозначение и стрелка — в самом длинном просвете: не на пересечении с трубами рядов
            cross = {a[1] for a, b in level if min(a[0], b[0]) <= x <= max(a[0], b[0]) and low < a[1] < top}
            stops = sorted({top, low, *cross}, reverse=True)
            a, b = max(pairwise(stops), key=lambda g: g[0] - g[1])
            if a - b < L["marka_min_segment"]:
                pipe(m, (x, top), (x, low))
                continue
            c = math.floor(((a + b) / 2 - 5) / L["grid"]) * L["grid"]
            pipe(m, (x, top), (x, c + 10))
            pipe(m, (x, c), (x, low))
            sheet.d.inserts.append(InsertP("ITP_MARKA_TRUB", Placement((x, c), 90), {"CODE": m["pipe"]},
                                           {"module": "MAINS"}))
            sheet.d.inserts.append(InsertP("ITP_STRELKA", Placement((x, c - 4) if down else (x, c + 14),
                                                                    270 if down else 90), {}, {"module": "MAINS"}))


def _second_row(sheet: Sheet, slots: list[dict], mains: dict, used: list[str], xr: float, place_row) -> dict:
    """Второй ряд модулей под первым (и под полосой подпитки). Магистрали переходят в него по стоякам
    сразу за вводом и идут вправо в том же порядке, что и в первом ряду. Верхняя магистраль — на дальнем
    стояке: магистрали второго ряда не пересекают стояки."""
    L, man, grid = sheet.layout, sheet.man, float(sheet.layout["grid"])
    y_top2 = math.floor((sheet.d.bounds(man).y0 - L["row_gap"]) / grid) * grid
    mains2 = {mid: {**mains[mid], "id": f"{mid}.2", "y": y_top2 - k * L["row2_main_step"]}
              for k, mid in enumerate(used)}
    y_mod2 = math.floor((min(m["y"] for m in mains2.values()) - L["module_top"]) / grid) * grid
    n = len(used)
    x_last = xr + (n - 1) * L["riser_step"]
    place_row(slots, mains2, y_mod2, x_last + L["module_gap"])
    for r, mid in enumerate(used):            # used — сверху вниз; верхняя магистраль — правый стояк
        x = x_last - r * L["riser_step"]
        m, m2 = mains[mid], mains2[mid]
        sheet.links += [(mid, x, "riser"), (m2["id"], x, "riser")]
        sheet.d.polys.append(PolyP([(x, float(m["y"])), (x, float(m2["y"]))], sheet.pipe_layer(m["pipe"]), "pipe",
                                   m["pipe"], {"module": "MAINS"}))
    sheet.boxes["row2"] = [Rect(xr, min(m["y"] for m in mains2.values()), x_last, y_top2)]
    return {m2["id"]: m2 for m2 in mains2.values()}


def _place_on_sheet(sheet: Sheet) -> None:
    man, m = sheet.man, sheet.model
    full = sheet.all
    rects = [man.block(i.block).world_rect(i.pl) for i in full.inserts] + [t.rect() for t in full.texts]
    segs = [s for p in full.polys for s in p.segments()]
    content = full.bounds(man)
    fmt, (dx, dy), msg = choose(content, rects, segs, m.scheme.sheet_format)
    if msg:
        sheet.warnings.append(msg)
    g = sheet.layout["grid"]
    dx, dy = round(dx / g) * g, round(dy / g) * g      # сдвиг кратен шагу сетки размещения
    sheet.d = sheet.d.shifted(dx, dy)
    sheet.leaders = sheet.leaders.shifted(dx, dy)
    if sheet.net:
        sheet.net.shift(dx, dy)
    sheet.boxes = {k: [r.shift(dx, dy) for r in v] for k, v in sheet.boxes.items()}
    sheet.module_boxes = {k: r.shift(dx, dy) for k, r in sheet.module_boxes.items()}
    sheet.format = fmt
    p = m.project
    obj = ", ".join(x for x in (p.object, p.address) if x)
    n_marks = 0
    if m.revisions:
        busy = _obstacles(sheet)
        for tx in sheet.leaders.texts:
            busy.add_rect(tx.rect().grow(0.5))
        n_marks = album.mark_changes(sheet, busy)
    revs = [[str(r.no), str(n_marks) if r is m.revisions[-1] else "", "-", r.doc, r.date] for r in m.revisions]
    sheet.stamp_info = {
        "code": p.code, "object": obj, "section": "Индивидуальный тепловой пункт", "title": "Принципиальная схема",
        "stage": p.stage, "sheet": "1", "sheets": "1",
        "organization": p.organization, "signatures": p.signatures, "revisions": revs,
    }
    sheet.frame = frame(fmt, sheet.stamp_info)
    if m.scheme.album:
        sheet.pages = album.pages(sheet)


def _draw_mains(sheet: Sheet, mains: dict) -> None:
    L = sheet.layout
    for mid, m in mains.items():
        xs = sorted(x for (lid, x, _) in sheet.links if lid == mid)
        if len(xs) < 2:
            sheet.warnings.append(f"магистраль {mid} ({m['pipe']}): присоединений меньше двух — не построена")
            continue
        y, code = float(m["y"]), m["pipe"]
        layer = sheet.pipe_layer(code)
        uniq: list[float] = []
        for x in xs:
            if not uniq or abs(x - uniq[-1]) > 1e-6:
                uniq.append(x)
        counts = {x: sum(1 for v in xs if abs(v - x) < 1e-6) for x in uniq}
        for i, x in enumerate(uniq):
            if 0 < i < len(uniq) - 1 or counts[x] > 1:
                sheet.d.inserts.append(InsertP("ITP_UZEL", Placement((x, y)), {}, {"module": "MAINS"}))
        flow = 1 if m.get("flow", "R") == "R" else -1
        for a, b in pairwise(uniq):
            if b - a < L["marka_min_segment"]:
                sheet.d.polys.append(PolyP([(a, y), (b, y)], layer, "pipe", code, {"module": "MAINS"}))
                continue
            c = math.floor(((a + b) / 2 - 5) / L["grid"]) * L["grid"]
            sheet.d.polys.append(PolyP([(a, y), (c, y)], layer, "pipe", code, {"module": "MAINS"}))
            sheet.d.polys.append(PolyP([(c + 10, y), (b, y)], layer, "pipe", code, {"module": "MAINS"}))
            sheet.d.inserts.append(InsertP("ITP_MARKA_TRUB", Placement((c, y)), {"CODE": code}, {"module": "MAINS"}))
            tip = (c + 18, y) if flow > 0 else (c - 8, y)
            if a + 4 < tip[0] - 3 and tip[0] + 3 < b - 4:
                sheet.d.inserts.append(InsertP("ITP_STRELKA", Placement(tip, 0 if flow > 0 else 180), {},
                                               {"module": "MAINS"}))


def _build_network(sheet: Sheet) -> None:
    """Участки труб между тройниками и аппаратами; каждому элементу — расход и температура его участка."""
    assert sheet.hydro is not None
    sheet.net = Network(sheet.d, sheet.man, sheet.hydro)
    for run in sheet.net.runs:
        g, t, regime = run.design()
        for ins in run.inserts:
            if g:
                ins.meta["flow"] = (g, t, f"участок «{run.start} → {run.end}», режим {regime}"
                                    + (f"; {run.note}" if run.note else ""))
                ins.meta["t_max"] = run.t_max


def _pipes(sheet: Sheet) -> None:
    """Длины, потери и изоляция участков; потери с известными длинами заменяют в расчёте настройку."""
    sheet.plan = roomplan.make_plan(sheet)
    assert sheet.net is not None
    routes = routing.trace(sheet.net, sheet.plan, piping.radii(sheet),
                           piping.run_keys(sheet.net)) if sheet.plan else None
    dns: dict[int, int] = {}
    for _ in range(4):                    # DN клапанов и расходомеров зависит от потерь, потери — от этих DN
        sheet.pipes = piping.build(sheet, routes, dns)
        if sheet.pipes.losses:
            sheet.hydro = Hydro(sheet.model, sheet.pipes.losses)
        new = _calc_dns(sheet)
        if new == dns:
            break
        dns = new
    assert sheet.hydro is not None and sheet.pipes is not None
    reducers.mark(sheet.pipes.reducers, sheet.d.inserts)
    sheet.press = pressures.solve(sheet.pipes, sheet.hydro)
    sheet.analysis = analyse(sheet.hydro, pressures.piezo(sheet.press, sheet.hydro))


def _calc_dns(sheet: Sheet) -> dict[int, int]:
    """DN арматуры со своим расчётом, у которой он не задан подбором."""
    assert sheet.hydro is not None
    out = {}
    for ins in sheet.d.inserts:
        if ins.block in OWN_DN and not ins.attrs.get("DN"):
            dn = element_calc(ins, sheet.hydro, "").fill.get("DN")
            if dn:
                out[id(ins)] = int(dn)
    return out


OWN_DN = {"ITP_KLAPAN_REG_M", "ITP_KLAPAN_3H_M", "ITP_RDD", "ITP_KLAPAN_PRED", "ITP_SPUSKNIK", "ITP_RASHODOMER",
          "ITP_VODOSCHETCHIK", "ITP_VOZDUHOOTV"}   # DN по своему расчёту, а не по трубопроводу


def _dn_from_equipment(sheet: Sheet) -> None:
    """DN, заданный инженером у арматуры на трубопроводе, важнее оценки по скорости: подписи — по нему.
    Учитывается по модулю: ответвление контура на сеть (Т1 в модуле C2) — не магистраль Т1."""
    found: dict[str, int] = {}
    local: dict[tuple[str, str], int] = {}
    by_run: dict[int, int] = {}
    for ins in sheet.d.inserts:
        code, dn = ins.meta.get("pipe"), ins.attrs.get("DN", "")
        if code and dn.isdigit() and ins.block not in OWN_DN:
            found[code] = max(found.get(code, 0), int(dn))
            k = (ins.meta.get("module", ""), code)
            local[k] = max(local.get(k, 0), int(dn))
            if "run" in ins.meta:
                by_run[ins.meta["run"]] = max(by_run.get(ins.meta["run"], 0), int(dn))
    assert sheet.net is not None
    forced = sheet.model.pipe_dn            # DN участка, выбранный инженером, важнее DN его арматуры
    if forced:
        for rid, key in piping.run_keys(sheet.net).items():
            if key in forced:
                by_run[rid] = forced[key]
    for code, size in found.items():
        if code in ("Т1", "Т2"):            # магистраль — по арматуре ввода, ответвления не в счёт
            if ("INLET", code) in local:
                sheet.dns[code] = f"DN {local[('INLET', code)]}"
            continue
        sheet.dns[code] = f"DN {size}"
    for k, size in local.items():
        sheet.branch_dn[k] = f"DN {size}"
    for run in sheet.net.runs:              # у резервной ветви без своей арматуры — DN рабочей
        size = by_run.get(run.id) or (by_run.get(run.twin, 0) if run.twin is not None else 0)
        if size:
            sheet.run_dn[run.id] = f"DN {size}"
    for t in sheet.d.texts:
        k = (t.meta.get("module", ""), t.meta.get("pipe"))
        if t.meta.get("dn_line") and k in sheet.branch_dn:
            t.text = sheet.branch_dn[k]


def _apply_calc(sheet: Sheet) -> None:
    """Расчётные параметры каждого элемента: пустые атрибуты (DN, G, H, Kvs, V …) — из расчёта,
    подобранное оборудование не трогается. Параметры с источниками — в meta["calc"]."""
    from .pickmap import SKIP

    assert sheet.hydro is not None and sheet.analysis is not None
    for ins in sheet.d.inserts:
        if ins.block in SKIP:
            continue
        bd = sheet.man.block(ins.block)
        ec = element_calc(ins, sheet.hydro, bd.title)
        branch = sheet.run_dn.get(ins.meta.get("run", -1))
        if "DN" in ec.fill and branch and ins.block not in OWN_DN:
            ec.fill["DN"] = branch.split()[-1]
            for r in ec.rows():
                if r.name == "Условный проход DN" and r.src == "pre":
                    r.value, r.src, r.formula = ec.fill["DN"], "pick", "по DN арматуры на этом участке"
        sheet.analysis.annotate(ins.meta.get("key"), ec)
        for k, v in ec.fill.items():
            if k in ins.attrs and not ins.attrs[k] and v:
                ins.attrs[k] = v
        ins.meta["calc"] = ec


def _devices(sheet: Sheet, target: str) -> list[InsertP]:
    return [i for i in sheet.d.inserts if i.meta.get("sig_to") == target]


def _place_automation(sheet: Sheet, mains: dict) -> None:
    man, auto = sheet.man, sheet.template.get("automation", {})
    y_top = max(m["y"] for m in mains.values())
    grid = sheet.layout["grid"]
    numbered = sheet.model.scheme.signals == "numbers"
    box = sheet.boxes["inlet"][0]

    def put(block: str, port: str, at: Point, role: str, inst: str, attrs: dict, sig: str | None = None):
        key = f"{inst}.{role}"
        bd = man.block(block)
        pl = Placement(rnd((box.x0 + 2, y_top - 14))) if numbered else bd.insert_for(port, rnd(at), 0)
        a = {t["tag"]: str(t.get("default", "")) for t in bd.attributes}
        a.update(attrs)
        if numbered:                    # место в прямоугольнике внизу листа даст signals.place_strip
            inst = "AUTO"
        meta = {"module": inst, "role": role, "key": key, "device": True, "in_strip": numbered}
        if sig:
            meta["sig_to"] = sig
        ins = InsertP(block, pl, a, meta)
        sheet.d.inserts.append(ins)
        return ins

    hm = _devices(sheet, "heatmeter")
    if hm and "heatmeter" in auto:
        x = snap_up(sum(i.pl.insert[0] for i in hm) / len(hm), grid)
        put("ITP_TEPLOVYCH", "sig", (x, y_top + auto["heatmeter"]["dy"]), "heat_calc", "INLET",
            {"KONTUR": "Узел учёта"})
    ctl = _devices(sheet, "controller")
    if ctl and "controller" in auto:
        heat = sheet.boxes.get("heating") or sheet.boxes.get("gvs")
        x = snap_up(heat[0].x0 + 40, grid) if heat else 0.0
        y_ctl = y_top + auto["controller"]["dy"]
        if sheet.rows == COMPACT:       # щит — под вводом и подпиткой, между рядами: линии связи короче
            low = min(r.y0 for k, r in sheet.module_boxes.items() if k in ("INLET", "MU"))
            y_ctl = math.floor((low - (0 if numbered else 24)) / grid) * grid
            left = snap_up(sheet.d.bounds(man).x0, 1)
            risers = [p.points[0][0] for p in sheet.d.polys if p.meta.get("riser")]
            # один контур без ГВС: стояков нет, граница — сам контур
            right = min(risers or [heat[0].x0 if heat else box.x1]) - (
                sheet.layout["riser_step"] if "MU" in sheet.module_boxes else 0.0)
            x = snap_up(right - 60, grid)
            sheet.side = Rect(left, y_ctl - 1000, right - 4, y_ctl - (8 if numbered else 18))
        put("ITP_KONTROLLER", "sig", (x, y_ctl), "controller", "AUTO",
            {"KONTUR": "Автоматика"})
        if auto.get("outdoor_sensor"):
            s = put("ITP_DATCHIK", "in", (x - 34, y_ctl - 6), "te_outdoor", "AUTO",
                    {"TAG": "TE", "NAIM": "Датчик температуры наружного воздуха", "KONTUR": "Автоматика"},
                    sig="controller")
            if not numbered:
                sheet.d.texts.append(TextP("наружный воздух", (s.pl.insert[0], s.pl.insert[1] - 2.5), 2.5,
                                           "TC"))


def _routing_grid(sheet: Sheet) -> Grid:
    man = sheet.man
    area = sheet.d.bounds(man).grow(60)
    g = Grid(area, 1.0)
    for ins in sheet.d.inserts:
        if ins.block in ("ITP_UZEL",):
            g.mark_point(ins.pl.insert)
            continue
        r = man.block(ins.block).world_rect(ins.pl)
        if ins.block == "ITP_MARKA_TRUB":
            r = r.grow(2.0)
        g.block_rect(r)
    for p in sheet.d.polys:
        if p.kind == "pipe":
            g.mark_line(p.points, "pipe", p.code)
    for t in sheet.d.texts:
        g.block_rect(t.rect())
    if sheet.side is not None:              # поле таблиц линии связи не занимают
        g.block_rect(sheet.side)
    return g


def _route_lines(sheet: Sheet) -> None:
    man = sheet.man
    g = _routing_grid(sheet)

    def port_world(ins: InsertP, name: str):
        pd = man.block(ins.block).ports[name]
        return ins.pl.point(pd.pos), ins.pl.direction(pd.dir)

    def clear_near(p: Point, d: Point, n: int = 3):
        for k in range(n + 1):
            i, j = g.ij((p[0] + d[0] * k, p[1] + d[1] * k))
            if g.inside(i, j):
                g.f[i, j] &= np.uint8(0xFE)

    # импульсные линии РДД: imp_p — к подающему, imp_m — к обратному
    supply = sheet.template["mains"][0]
    for ins in [i for i in sheet.d.inserts if i.block == "ITP_RDD"]:
        # регулятор на обратном: «+» — с подающей магистрали, «−» — со своего трубопровода до регулятора;
        # на подающем: «+» — со своего трубопровода после регулятора, «−» — с обратной магистрали
        own = ("imp_m", None, ins.pl.insert[1])
        far = ("imp_p", supply["pipe"], float(supply["y"]))
        if ins.meta.get("pipe") == supply["pipe"]:
            ret = next(x for x in reversed(sheet.template["mains"]) if x["pipe"] != supply["pipe"])
            own, far = ("imp_m", supply["pipe"], float(supply["y"])), ("imp_p", ret["pipe"], float(ret["y"]))
        for pname, code, y_line in (far, own):
            p, d = port_world(ins, pname)
            code = code or next(pp.code or "" for pp in sheet.d.polys
                                if pp.kind == "pipe" and any(abs(q[1] - y_line) < 1e-6 for q in pp.points))
            s = stub_out(p, d)
            clear_near(p, d)
            jl = g.ij((0.0, y_line))[1]
            targets = {c for c in g.code_cells.get(code, set()) if c[1] == jl}

            def goal(i, j, nd, targets=targets):
                if (i, j) not in targets or g.f[i, j] & (1 | PEND):
                    return False
                horizontal_pipe = g.f[i, j] & 2
                return (nd in (1, 3)) if horizontal_pipe else (nd in (0, 2))
            try:
                path = g.route(s, d, goal, Rect.around([p]).grow(90), bend=4.0,
                               heuristic=lambda i, j, jl=jl: abs(j - jl))
            except RouteError:
                sheet.warnings.append(f"импульсная линия {pname} РДД не проложена")
                continue
            pts = [p, *path]
            sheet.d.polys.append(PolyP(_simplify(pts), "ITP_IMPULS", "impulse", None, {"module": "INLET"}))
            sheet.d.inserts.append(InsertP("ITP_UZEL", Placement(path[-1]), {}, {"module": "INLET", "impulse": True}))
            g.mark_line(_simplify(pts), "signal")
            g.mark_point(path[-1])

    if sheet.model.scheme.signals == "numbers":
        return
    # сигнальные линии: к тепловычислителю и к контроллеру
    for target_block, target in (("ITP_TEPLOVYCH", "heatmeter"), ("ITP_KONTROLLER", "controller")):
        dst = next((i for i in sheet.d.inserts if i.block == target_block), None)
        devs = _devices(sheet, target)
        if not dst or not devs:
            continue
        tp, td = port_world(dst, "sig")
        ts = stub_out(tp, td)
        clear_near(tp, td)
        ti, tj = g.ij(ts)
        arrive = (3 if td[1] < 0 else 1) if td[0] == 0 else (2 if td[0] < 0 else 0)
        arrive = (arrive + 2) % 4   # движемся навстречу направлению порта
        devs.sort(key=lambda i: abs(i.pl.insert[0] - tp[0]) + abs(i.pl.insert[1] - tp[1]))
        for ins in devs:
            p, d = port_world(ins, "sig")
            s = stub_out(p, d)
            clear_near(p, d)
            win = Rect.around([p, tp]).grow(40)

            def goal_sig(i, j, nd):
                return i == ti and j == tj and nd == arrive

            def h(i, j):
                return abs(i - ti) + abs(j - tj)
            try:
                path = g.route(s, d, goal_sig, win, heuristic=h)
            except RouteError:
                try:
                    path = g.route(s, d, goal_sig, win.grow(120), heuristic=h)
                except RouteError:
                    sheet.warnings.append(f"линия связи {ins.meta.get('key')} → {target_block} не проложена")
                    continue
            pts = _simplify([p, *path, tp])
            sheet.d.polys.append(PolyP(pts, "ITP_SIGNAL", "signal", None, {"from": ins.meta.get("key")}))
            g.mark_line(pts, "signal")


def _simplify(pts):
    from .drawing import simplify
    return simplify(pts)


ROW_H, LINE_H = 8.0, 3.5                   # строка таблицы (ГОСТ 2.316) и шаг строк текста внутри неё, мм


def _col_widths(widths: list[float], rows: list[list], fit: float | None = None) -> list[float]:
    """Ширина столбцов по тексту; fit — уложить таблицу в эту ширину за счёт переноса в самых широких."""
    fm = fontmetrics.current()
    texts = [[str(r[i][0] if isinstance(r[i], tuple) else r[i]) for r in rows] for i in range(len(widths))]
    full = [max(fm.width(t, 2.5) for t in col) + 3 for col in texts]
    if fit is None:
        return [math.ceil(max(w, f_) / 2) * 2 for w, f_ in zip(widths, full, strict=True)]
    word = [max(fm.width(w, 2.5) for t in col for w in (t.split() or [""])) + 3 for col in texts]
    out = [math.ceil(max(f_, 10.0)) for f_ in full]
    while sum(out) > fit:
        k = max(range(len(out)), key=lambda i: out[i] - word[i])
        if out[k] - 1 < word[k]:
            break
        out[k] -= 1
    return [float(w) for w in out]


def _cells(widths: list[float], rows: list[list]) -> tuple[list[list[list[str]]], list[float]]:
    """Текст ячеек по строкам и высоты строк таблицы: в 8 мм входят две строки текста."""
    lines = [[wrap_words(str(v[0] if isinstance(v, tuple) else v), w - 2.9, 2.5)
              for w, v in zip(widths, row, strict=True)] for row in rows]
    return lines, [max(ROW_H, max(len(c) for c in row) * LINE_H + 1.0) for row in lines]


def _table_size(widths: list[float], rows: list[list], foot: str) -> tuple[float, float]:
    """Ширина и высота таблицы с заголовком над ней и примечанием под ней."""
    return sum(_col_widths(widths, rows)), 7.0 + len(rows) * ROW_H + (4.0 if foot else 0.0)


def _table(sheet: Sheet, x0: float, y0: float, title: str, widths: list[float], rows: list[list],
           foot: str = "", fit: float | None = None) -> tuple[float, float]:
    """Таблица на листе (ГОСТ 2.316: заголовок над таблицей; строки 8 мм, текст 2,5 мм, заголовок 3,5 мм).
    Ячейка — строка или пара (текст, meta); столбец не уже текста, а при заданной ширине fit длинный текст
    переносится. Возвращает (низ с примечанием, ширину)."""
    widths = _col_widths(widths, rows, fit)
    tw = sum(widths)
    lines, heights = _cells(widths, rows)
    sheet.d.texts.append(TextP(title, (x0, y0 + 3), 3.5, "BL", "ITP_TEXT", {"kind": "table"}))
    y = y0
    for row, cells, h in zip(rows, lines, heights, strict=True):
        sheet.d.polys.append(PolyP([(x0, y), (x0 + tw, y)], "ITP_TEXT", "table"))
        x = x0
        for w, val, cell in zip(widths, row, cells, strict=True):
            extra = val[1] if isinstance(val, tuple) else {}
            top = y - h / 2 + (len(cell) - 1) * LINE_H / 2
            for k, text in enumerate(cell):
                sheet.d.texts.append(TextP(text, (x + 1.5, top - k * LINE_H), 2.5, "ML", "ITP_TEXT",
                                           {"kind": "table", **extra}))
            x += w
        y -= h
    sheet.d.polys.append(PolyP([(x0, y), (x0 + tw, y)], "ITP_TEXT", "table"))
    yb, x = y, x0
    for w in [0.0, *widths]:
        x += w
        sheet.d.polys.append(PolyP([(x, y0), (x, yb)], "ITP_TEXT", "table"))
    for ln in (wrap_words(foot, fit, 2.5) if fit else [foot]) if foot else []:
        yb -= 4
        sheet.d.texts.append(TextP(ln, (x0, yb), 2.5, "ML", "ITP_TEXT", {"kind": "table"}))
    return yb, tw


def _parameter_table(sheet: Sheet) -> None:
    m, man, hy = sheet.model, sheet.man, sheet.hydro
    assert hy is not None
    b = sheet.d.bounds(man)
    x0, y0 = 0.0, math.floor((b.y0 - 24) / 2) * 2
    res = m.results
    nc = m.tech_conditions.network_curve

    def g_of(key: str, calc: float | None) -> str:
        core = res.get(key, {}).get("G_t_h")
        return fmt(core) if core else (f(calc, 2) if calc else "-")

    rows: list[list] = [["Контур", "Трубопроводы", "Q, кВт", "График, °C", "G (Р1), т/ч"]]
    q_total = sum(c.q_kw for c in m.circuits) + sum(z.q_max for z in hy.zones.values())
    rows.append(["Тепловая сеть", "Т1/Т2", fmt(round(q_total, 1)),
                 f"{fmt(nc.get('tau1', ''))}/{fmt(nc.get('tau2', ''))}" if nc else "", g_of("network", hy.g_net)])
    for c in m.circuits:
        rows.append([c.name, "/".join(c.pipes), fmt(c.q_kw), f"{fmt(c.t_supply)}/{fmt(c.t_return)}",
                     g_of(c.id, hy.circ[c.id].g_sec)])
    if m.gvs:
        for z in hy.zones.values():
            title = "Горячее водоснабжение" + (z.name.removeprefix("ГВС") if len(hy.zones) > 1 else "")
            rows.append([title, f"{z.pipes['hot']}/{z.pipes['circ']}", fmt(z.q_max),
                         f"{fmt(m.gvs.t_hot)}/{fmt(m.gvs.t_cold_winter)}", g_of(z.id, z.g_hot)])
    p_args: tuple[str, list[float], list[list], str] = ("Таблица параметров теплоносителя",
                                                         [64.0, 30, 20, 28, 26], rows,
              "G — предварительный расчёт; при наличии — результаты расчётного ядра")
    # теплообменники: параметры, по которым их подбирает производитель
    hx_rows: list[list] = [["Поз.", "Назначение", "Q, кВт", "Греющая, °C", "G гр., т/ч",
                            "Нагреваемая, °C", "G нагр., т/ч", "Кол., шт.", "Запас F, %"]]
    items = [(f"{cid}.hx", cc.hx) for cid, cc in hy.circ.items() if cc.hx]
    items += [(f"{z.id}.{r}", hx) for z in hy.zones.values() for r, hx in sorted(z.hx.items(), reverse=True)]
    for key, hx in items:
        hx_rows.append([("", {"pos_of": key}), hx.title, f(hx.q, 0), f"{f(hx.tg1, 0)}/{f(hx.tg2, 0)}",
                        f(hx.g_heat, 2), f"{f(hx.th1, 0)}/{f(hx.th2, 0)}", f(hx.g_cold, 2), str(hx.count),
                        f(m.calc.hx_reserve_pct, 0)])
    hx_args: tuple[str, list[float], list[list], str] = (
               "Параметры, принятые для расчёта теплообменников", [12.0, 40, 14, 20, 18, 20, 18, 14, 16], hx_rows,
               "Температуры — на входе / выходе аппарата. "
               f"Допустимые потери давления — {f(m.calc.dp_hx_kpa, 0)} кПа по каждой стороне. "
               "Площадь и компоновка — по расчёту производителя (опросный лист).")
    notes = [n.replace("{library_version}", sheet.man.version) for n in sheet.template.get("notes", [])]
    if sheet.dns:
        notes.append(f"Условные проходы (DN) — предварительные, по скорости воды не более {fmt(m.calc.v_max)} м/с "
                     "(внутренний диаметр стальных труб по ГОСТ 3262 и ГОСТ 10704); уточняются гидравлическим "
                     "расчётом.")
    if m.scheme.signals == "numbers":
        notes.append("Линии связи показаны с разрывом: одинаковые цифры — у прибора и над прямоугольниками щитов. "
                     "Вдоль линий — предельные рабочие значения (ГОСТ 21.408-2013, п. 5.3.6.4, 5.3.6.5).")
    if m.scheme.crossings != "cross":
        notes.append("Пересечение трубопроводов без соединения показано "
                     + ("разрывом" if m.scheme.crossings == "gap" else "дугой") + ", соединение — точкой.")
    dep = [c for c in m.circuits if not c.independent]
    if dep:
        notes.append("Присоединение контуров " + ", ".join(
            f"{c.id} — {'через насос смешения' if c.connection == 'dependent' else 'прямое'}" for c in dep)
            + " зависимое: система заполняется водой тепловой сети.")
    held = [c.id for c in m.circuits if c.hold_unit]
    if held:
        notes.append(f"Контур {', '.join(held)}: давление держит установка (СП 510.1325800.2022, п. 8.6.1) "
                     "с безнапорным баком; узел подпитки пополняет систему по сигналу уровня в её баке.")
    if any(z.booster == "external" for z in hy.zones.values()):
        notes.append("Повысительные насосы холодной воды 2-й зоны ГВС — в насосной водоснабжения (раздел ВК); "
                     "давление и расход на вводе в ИТП — по исходным данным.")

    if sheet.side is not None:       # компактная раскладка: столбиком в свободном поле слева от рядов
        x, fit = sheet.side.x0, sheet.side.x1 - sheet.side.x0
        y, _ = _table(sheet, x, sheet.side.y1 - 7, *p_args, fit=fit)
        if len(hx_rows) > 1:
            y, _ = _table(sheet, x, y - 14, *hx_args, fit=fit)
        _notes(sheet, x, y - 14, [[*wrap_words(f"{k}. {n}", fit, 2.5)] for k, n in enumerate(notes, 1)])
        return
    # где ставить: при двух рядах — справа от второго ряда, если там хватает места; иначе — под схемой
    # (справа внизу остаётся место под основную надпись)
    gap = 20.0
    pw, _ = _table_size(*p_args[1:])
    hw, _ = _table_size(*hx_args[1:]) if len(hx_rows) > 1 else (0.0, 0.0)
    region = None
    row2 = [r for k in ROW2_SLOTS for r in sheet.boxes.get(k, [])] if sheet.rows == 2 else []
    if row2:      # справа от второго ряда; если там узко — столбиком, лист станет шире, но не выше
        rx0 = snap_up(max(r.x1 for r in row2) + gap, 2)
        region = (rx0, math.floor((max(r.y1 for r in row2) - 6) / 2) * 2, max(b.x1 - rx0, pw, hw, 180.0))
    if region is None:
        region = (x0, y0, max(b.x1 - x0 - STAMP_W - 10, pw))
    rx, ry, rw = region
    note_w = min(250.0, rw)
    note_lines = [[*wrap_words(f"{k}. {n}", note_w, 2.5)] for k, n in enumerate(notes, 1)]
    blocks: list[tuple[str, float]] = [("param", pw)]
    if hw:
        blocks.append(("hx", hw))
    blocks.append(("notes", max(sheet_text_w(ls) for ls in note_lines) if note_lines else 40.0))
    x, y, shelf = float(rx), float(ry), 0.0
    for name, w in blocks:
        if x > rx and x + w > rx + rw:
            x, y, shelf = rx, y - shelf - 14, 0.0
        if name == "param":
            yb, _ = _table(sheet, x, y, *p_args)
        elif name == "hx":
            yb, _ = _table(sheet, x, y, *hx_args)
        else:
            yb = _notes(sheet, x, y, note_lines)
        shelf = max(shelf, y - yb)
        x += w + gap


def _notes(sheet: Sheet, x: float, y: float, notes: list[list[str]]) -> float:
    sheet.d.texts.append(TextP("Примечания", (x, y + 3), 3.5, "BL", "ITP_TEXT", {"kind": "notes"}))
    y -= 4
    for lines in notes:
        for ln in lines:
            sheet.d.texts.append(TextP(ln, (x, y), 2.5, "ML", "ITP_TEXT", {"kind": "notes"}))
            y -= 4.5
        y -= 1.5
    return y


def sheet_text_w(lines: list[str]) -> float:
    fm = fontmetrics.current()
    return max(fm.width(ln, 2.5) for ln in lines)


def _obstacles(sheet: Sheet) -> Obstacles:
    man, ob = sheet.man, Obstacles()
    for ins in sheet.d.inserts:
        r = man.block(ins.block).world_rect(ins.pl)
        if ins.block == "ITP_MARKA_TRUB":
            r = r.grow(1.8)
        ob.add_rect(r.grow(0.6), ins)
    for p in sheet.d.polys:
        for a, b in p.segments():
            ob.add_seg(a, b, "pipe" if p.kind == "pipe" else "line" if p.kind in ("signal", "impulse") else None)
    for t in sheet.d.texts:
        ob.add_rect(t.rect().grow(0.6), None)
    return ob
