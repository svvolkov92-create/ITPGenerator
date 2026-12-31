"""Интерпретатор описания модуля схемы (templates/modules/*.json).

Модуль — последовательность шагов:
  run   — трубопровод: старт (магистраль, порт, узел, точка), участки (legs) с элементами,
          окончание (к порту, к магистрали, открытый конец с надписью, ответвления к узлам);
  place — крупный элемент или группа одинаковых (теплообменники с резервированием).

Элементы участка: линейный блок (block), отвод с узлом на тройнике (tap), именованный узел
для последующих присоединений (node), параллельная группа (parallel — резервные насосы).
Шаг размещения и зазоры — параметры шаблона (layout): grid, gap_item, gap_tap.

Компактная раскладка: магистрали идут не над модулями, а стояками слева от них (risers). Тогда модуль
присоединяется к ним по горизонтали: спуск от магистрали и подъём к ней не строятся, а участок с ключом
"riser" берёт из него свои значения (например, меньшую высоту спуска после теплообменника).
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from itertools import pairwise

from .drawing import Drawing, InsertP, PolyP, TextP, simplify
from .geometry import DIRS, Placement, Point, Rect, add, angle_of, dot, mul, rnd, same, snap_up, sub
from .manifest import BlockDef, Manifest

LINE_PORT_KINDS = ("pipe", "drain")


OTHER_SIDE = 6.0            # мм: между врезками отводов по разные стороны трубы
LABEL_WIDTH = 24.0          # мм: надписи у концов трубопроводов переносятся по словам


def wrap_words(text: str, width: float, height: float) -> list[str]:
    from . import fontmetrics
    fm = fontmetrics.current()
    out: list[str] = []
    for w in text.split():
        if out and fm.width(out[-1] + " " + w, height) <= width:
            out[-1] += " " + w
        else:
            out.append(w)
    return out or [""]


class LayoutError(Exception):
    """Шаблон или модуль не укладывается в лист — сообщение для администратора шаблонов."""


def neg(v: Point) -> Point:
    return (-v[0], -v[1])


def on_axis(base: Point, d: Point, s: float) -> Point:
    """Точка на оси, проходящей через base в направлении d, с координатой s вдоль оси."""
    perp = sub(base, mul(d, dot(base, d)))
    return rnd(add(perp, mul(d, s)))


class _StrictMap(dict):
    def __missing__(self, key):
        raise LayoutError(f"в описании модуля используется неизвестный параметр {{{key}}}")


class Ctx:
    def __init__(self, values: dict):
        self.v = values

    def resolve(self, x):
        if isinstance(x, str):
            if re.fullmatch(r"\$\w+", x):
                key = x[1:]
                if key not in self.v:
                    raise LayoutError(f"в описании модуля используется неизвестный параметр ${key}")
                return self.v[key]
            if "{" in x:
                return x.format_map(_StrictMap(self.v))
        return x

    def truthy(self, node: dict) -> bool:
        if "if" in node and not self.resolve(node["if"]):
            return False
        if "if_not" in node and self.resolve(node["if_not"]):
            return False
        return True


@dataclass
class LegState:
    edge: float                    # координата вдоль оси, где кончается последний занятый интервал
    last_tap: float = -math.inf
    has_items: bool = False
    line: float = -math.inf        # конец последнего элемента на самой трубе
    sides: dict[Point, float] = field(default_factory=dict)     # сторона трубы → конец последнего отвода
    side: Point | None = None      # сторона последнего отвода
    low: bool = False              # последний элемент на трубе невысокий: прибор на отводе может нависать над ним


class Pen:
    """Перо трубопровода: копит точки и сбрасывает их полилинией при разрыве на элементе."""

    def __init__(self, b: ModuleBuilder, layer: str, code: str, start: Point):
        self.b, self.layer, self.code = b, layer, code
        self.pts: list[Point] = [rnd(start)]

    @property
    def at(self) -> Point:
        return self.pts[-1]

    def to(self, p: Point) -> None:
        self.pts.append(rnd(p))

    def jump(self, p: Point) -> None:
        self.flush()
        self.pts = [rnd(p)]

    def flush(self, **meta) -> None:
        pts = simplify(self.pts)
        if len(pts) >= 2:
            self.b.d.polys.append(PolyP(pts, self.layer, "pipe", self.code, {"module": self.b.instance, **meta}))
        self.pts = [self.pts[-1]]


class ModuleBuilder:
    def __init__(self, man: Manifest, mdef: dict, ctx: dict, mains: dict[str, float], layout: dict,
                 instance: str, pipe_layer, risers: dict[str, float] | None = None, row_x: float = 0.0):
        self.man = man
        self.mdef = mdef
        self.ctx = Ctx(ctx)
        self.mains = mains                      # роль магистрали → y в координатах модуля
        self.risers = risers                    # роль магистрали → x стояка (компактная раскладка)
        self.row_x = row_x                      # правее всех стояков: отсюда начинаются элементы модуля
        self.L = layout
        self.instance = instance
        self.pipe_layer = pipe_layer            # код трубопровода → слой (создаёт недостающие)
        self.d = Drawing()
        self.groups: dict[str, tuple[BlockDef, list[Placement], dict]] = {}
        self.nodes: dict[str, tuple[Point, Point]] = {}
        self.run_ends: dict[str, tuple[Point, Point]] = {}
        self.main_links: list[tuple[str, float, str]] = []      # (роль, x, вид); у стояков — (роль, y, вид)
        self.junctions: list[Point] = []
        self.grid = float(layout["grid"])
        self.gap = float(layout["gap_item"])
        self.tap_gap = float(layout["gap_tap"])
        self.offsets: list[float] = ctx.get("hx_offsets") or layout["manifold_offsets"]

    # ------------------------------------------------------------------ шаги
    def build(self) -> ModuleBuilder:
        for step in self.mdef["steps"]:
            if not self.ctx.truthy(step):
                continue
            if "run" in step:
                self.run(step["run"])
            elif "place" in step:
                self.place_group(step["place"])
            else:
                raise LayoutError(f"{self.mdef['code']}: неизвестный шаг {list(step)}")
        for gid, (_, pls, _) in self.groups.items():
            if len(pls) > 1:
                self._unit_fittings(gid)
        seen: list[Point] = []
        for p in self.junctions:
            if not any(same(p, q) for q in seen):
                seen.append(p)
                self.d.inserts.append(InsertP("ITP_UZEL", Placement(p), {}, {"module": self.instance}))
        return self

    # ------------------------------------------------------------------ вспомогательное
    def _err(self, msg: str) -> LayoutError:
        return LayoutError(f"{self.mdef['code']} [{self.instance}]: {msg}")

    def snap(self, s: float) -> float:
        return snap_up(s, self.grid)

    def add_insert(self, blk: BlockDef, pl: Placement, item_attrs: dict | None, role: str | None,
                   extra: dict | None = None) -> InsertP:
        attrs = {a["tag"]: str(a.get("default", "")) for a in blk.attributes}
        if "KONTUR" in attrs:
            attrs["KONTUR"] = str(self.ctx.v.get("kontur", ""))
        for k, v in (item_attrs or {}).items():
            if k not in attrs:
                raise self._err(f"у блока {blk.name} нет атрибута {k}")
            attrs[k] = str(self.ctx.resolve(v))
        meta = {"module": self.instance, "module_code": self.mdef["code"], "role": role,
                "key": f"{self.instance}.{role}" if role else None}
        meta.update(extra or {})
        ins = InsertP(blk.name, pl, attrs, meta)
        self.d.inserts.append(ins)
        return ins

    def port(self, ref: str) -> tuple[Point, Point]:
        gid, pname = ref.split(".")
        idx = 0
        if "#" in gid:
            gid, n = gid.split("#")
            idx = int(n) - 1
        if gid not in self.groups:
            raise self._err(f"ссылка на неразмещённый элемент {gid}")
        blk, pls, _ = self.groups[gid]
        pd = blk.ports[pname]
        pl = pls[idx]
        return pl.point(pd.pos), pl.direction(pd.dir)

    def group_clearance(self, ref: str) -> float:
        gid = ref.split(".")[0].split("#")[0]
        _, pls, _ = self.groups[gid]
        return max(self.offsets) if len(pls) > 1 else 0.0

    def group_rect(self, gid: str) -> Rect:
        blk, pls, _ = self.groups[gid]
        r = blk.world_rect(pls[0])
        for pl in pls[1:]:
            r = r.union(blk.world_rect(pl))
        if len(pls) > 1:
            r = r.grow(max(self.offsets))
        return r

    def coord(self, expr, axis: int) -> float:
        """Координата из выражения: число, port:ID.port, main:роль, below/above/left/right:ID:зазор, end:run."""
        expr = self.ctx.resolve(expr)
        if isinstance(expr, (int, float)):
            return float(expr)
        kind, _, rest = str(expr).partition(":")
        if kind == "port":
            return self.port(rest)[0][axis]
        if kind == "main":
            if rest not in self.mains:
                raise self._err(f"шаблон не назначил магистраль для роли {rest}")
            return self.mains[rest]
        if kind == "end":
            return self.run_ends[rest][0][axis]
        if kind in ("below", "above", "left", "right"):
            gid, _, gap = rest.partition(":")
            r = self.group_rect(gid)
            g = float(gap or 0)
            return {"below": r.y0 - g, "above": r.y1 + g, "left": r.x0 - g, "right": r.x1 + g}[kind]
        raise self._err(f"не понимаю выражение координаты {expr!r}")

    def point_expr(self, expr) -> Point:
        if isinstance(expr, list):
            return (self.coord(expr[0], 0), self.coord(expr[1], 1))
        if "run_end" in expr:
            p = self.run_ends[expr["run_end"]][0]
        elif "port" in expr:
            p = self.port(expr["port"])[0]
        else:
            raise self._err(f"не понимаю точку {expr!r}")
        return rnd((p[0] + float(self.ctx.resolve(expr.get("dx", 0))),
                    p[1] + float(self.ctx.resolve(expr.get("dy", 0)))))

    def _line_port(self, blk: BlockDef, pl: Placement, want: Point):
        for p in blk.ports.values():
            if p.kind in LINE_PORT_KINDS and same(pl.direction(p.dir), want):
                return p
        raise self._err(f"{blk.name} нельзя поставить в линию по направлению {want}")

    def label(self, text: str, at: Point, d: Point, gap: float = 2.0, code: str | None = None,
              ident: str = "") -> None:
        """Надпись у конца трубопровода: строки шаблона («\\n»), длинные — с переносом по словам,
        последней строкой — условный проход трубопровода (DN), если он известен."""
        h = self.L["text_height"]
        lines = [ln for part in str(text).split("\n") for ln in wrap_words(part, LABEL_WIDTH, h)]
        dn = self.ctx.v.get("dn", {}).get(code) if code else None
        if dn:
            lines.append(dn)
        align = {(1, 0): "ML", (-1, 0): "MR", (0, 1): "BC", (0, -1): "TC"}[(int(d[0]), int(d[1]))]
        base = rnd(add(at, mul(d, gap)))
        pitch, n = h + 1.5, len(lines)
        for i, ln in enumerate(lines):
            if d[1] >= 0:       # последняя строка (DN) — на оси трубы, остальные выше: ниже идут отводы приборов
                y = base[1] + (n - 1 - i) * pitch
            else:
                y = base[1] - i * pitch
            self.d.texts.append(TextP(ln, rnd((base[0], y)), h, align, "ITP_TEXT",
                                      {"module": self.instance, "kind": "label", "pipe": code,
                                       "label": f"label:{self.instance}.{ident or code}",
                                       "dn_line": bool(dn) and i == n - 1}))

    def arrow(self, at: Point, flow_dir: Point) -> None:
        self.d.inserts.append(InsertP("ITP_STRELKA", Placement(rnd(at), angle_of(flow_dir)), {},
                                      {"module": self.instance}))

    # ------------------------------------------------------------------ трубопровод
    def run(self, r: dict) -> None:
        rid = r["id"]
        code = self.ctx.resolve(r["pipe"])
        layer = self.pipe_layer(code)
        along = self.ctx.resolve(r.get("flow", "forward")) == "forward"
        start = r["start"]
        legs = [lg for lg in r["legs"] if self.ctx.truthy(lg)]
        end = r.get("end", {})
        if self.risers is not None:
            start, legs, end = self._to_risers(start, legs, end)
        p0, clearance, start_dir = self._start(start, rid)
        first_dir = DIRS[legs[0]["dir"]]
        if start_dir is not None and not same(start_dir, first_dir):
            raise self._err(f"трубопровод {rid}: первый участок должен выходить из порта по направлению {start_dir}")
        pen = Pen(self, layer, code, p0)
        if "label" in start:
            self.label(self.ctx.resolve(start["label"]), p0, neg(first_dir), code=code, ident=f"{rid}.start")
            flow = first_dir if along else neg(first_dir)
            self.arrow(add(p0, mul(first_dir, 4 if along else 1)), flow)
        for i, leg in enumerate(legs):
            d = DIRS[leg["dir"]]
            leg_start = pen.at
            st = LegState(edge=dot(pen.at, d) + (clearance if i == 0 else 0.0))
            for item in leg.get("items", []):
                if self.ctx.truthy(item):
                    self._item(item, pen, d, along, st, rid)
            target_s = self._leg_target(leg, leg_start, d)
            if i < len(legs) - 1:
                if target_s is None:
                    raise self._err(f"трубопровод {rid}: у промежуточного участка нет длины или конечной координаты")
                if st.has_items and target_s < st.edge + self.gap - 1e-6:
                    raise self._err(f"трубопровод {rid}: элементы участка {i + 1} не помещаются до его конца")
                self._mid_node(leg, pen, d, target_s, rid)
                pen.to(on_axis(leg_start, d, target_s))
            else:
                self._finish(end, pen, d, st, target_s, leg, rid, along)
        self.run_ends[rid] = (pen.at, DIRS[legs[-1]["dir"]])

    def _to_risers(self, start: dict, legs: list[dict], end: dict) -> tuple[dict, list[dict], dict]:
        """Трубопровод модуля для присоединения к стоякам: без спуска от магистрали и подъёма к ней."""
        assert self.risers is not None
        legs = [{**lg, **lg.get("riser", {})} for lg in legs if lg.get("riser", True)]   # false — участка нет
        if "main" in start:
            role, down = start["main"], legs[0]
            if down["dir"] not in "UD" or "to_y" not in down:
                raise self._err("от магистрали трубопровод начинается вертикальным участком с to_y")
            start = {"at": [self._riser(role), down["to_y"]], "riser": role}
            legs = [{"dir": "R", "to_x": self.row_x}, *legs[1:]]
        role = end.get("to_main") or end.get("riser")
        if role:
            if legs[-1]["dir"] in "UD":
                legs = legs[:-1]
            last = {k: v for k, v in legs[-1].items() if k != "len"}
            legs = [*legs[:-1], {**last, "to_x": self._riser(role)}]
            end = {"to_riser": role}
        return start, legs, end

    def _riser(self, role: str) -> float:
        assert self.risers is not None
        if role not in self.risers:
            raise self._err(f"шаблон не назначил магистраль для роли {role}")
        return self.risers[role]

    def _start(self, start: dict, rid: str) -> tuple[Point, float, Point | None]:
        if "main" in start:
            role = start["main"]
            x = self.coord(start["x"], 0)
            p = (x, self.coord(f"main:{role}", 1))
            self.main_links.append((role, x, "tap"))
            return rnd(p), 0.0, None
        if "port" in start:
            p, pdir = self.port(start["port"])
            return p, self.group_clearance(start["port"]), pdir
        if "node" in start:
            if start["node"] not in self.nodes:
                raise self._err(f"трубопровод {rid}: нет узла {start['node']}")
            p, _ = self.nodes[start["node"]]
            self.junctions.append(p)
            return p, 0.0, None
        if "at" in start:
            p = self.point_expr(start["at"])
            if "riser" in start:
                self.main_links.append((start["riser"], p[1], "tap"))
            if "join_main" in start:
                self.main_links.append((start["join_main"], p[0], "join"))
            return p, 0.0, None
        raise self._err(f"трубопровод {rid}: не задано начало")

    def _leg_target(self, leg: dict, leg_start: Point, d: Point) -> float | None:
        if "len" in leg:
            return dot(leg_start, d) + float(self.ctx.resolve(leg["len"]))
        if "to_x" in leg:
            if d[0] == 0:
                raise self._err("to_x задан для вертикального участка")
            return self.coord(leg["to_x"], 0) * d[0]
        if "to_y" in leg:
            if d[1] == 0:
                raise self._err("to_y задан для горизонтального участка")
            return self.coord(leg["to_y"], 1) * d[1]
        return None

    def _mid_node(self, leg: dict, pen: Pen, d: Point, target_s: float, rid: str) -> None:
        if "mid_node" not in leg:
            return
        mid = math.floor(((dot(pen.at, d) + target_s) / 2) / self.grid) * self.grid
        p = on_axis(pen.at, d, mid)
        pen.to(p)
        self.nodes[f"{rid}.{leg['mid_node']}"] = (p, d)

    def _finish(self, end: dict, pen: Pen, d: Point, st: LegState, target_s: float | None,
                leg: dict, rid: str, along: bool) -> None:
        tail = float(self.ctx.resolve(leg.get("tail", self.gap if st.has_items else 0)))
        min_s = st.edge + (tail if st.has_items else 0.0)
        if "to_port" in end:
            p, pdir = self.port(end["to_port"])
            if not same(pdir, neg(d)):
                raise self._err(f"трубопровод {rid}: порт {end['to_port']} смотрит не навстречу участку")
            if not same(on_axis(pen.at, d, dot(p, d)), p):
                raise self._err(f"трубопровод {rid}: порт {end['to_port']} не на оси участка")
            room = dot(p, d) - self.group_clearance(end["to_port"])
            if st.has_items and st.edge + self.gap > room + 1e-6:
                raise self._err(f"трубопровод {rid}: элементы не помещаются до порта {end['to_port']}")
            pen.to(p)
            pen.flush()
            return
        if "to_main" in end:
            if d[0] != 0:
                raise self._err(f"трубопровод {rid}: к магистрали подходит только вертикальный участок")
            y = self.coord(f"main:{end['to_main']}", 1)
            if st.has_items and y * d[1] < st.edge + self.gap:
                raise self._err(f"трубопровод {rid}: элементы не помещаются до магистрали")
            pen.to((pen.at[0], y))
            pen.flush()
            self.main_links.append((end["to_main"], pen.at[0], "tap"))
            return
        if "to_riser" in end:
            assert target_s is not None
            if st.has_items and st.edge > self.row_x * d[0] and d[0] < 0:
                raise self._err(f"трубопровод {rid}: элементы не помещаются до стояков")
            pen.to(on_axis(pen.at, d, target_s))
            pen.flush()
            self.main_links.append((end["to_riser"], pen.at[1], "tap"))
            return
        if "feed_rows" in end:
            assert target_s is not None
            pen.to(on_axis(pen.at, d, target_s))
            self._feed_rows(end, pen, rid)
            return
        if "feed_nodes" in end:
            self._feed_nodes(end, pen, d, st, rid)
            return
        if end.get("junction"):
            if target_s is None:
                raise self._err(f"трубопровод {rid}: для врезки нужна конечная координата")
            if st.has_items and target_s < st.edge + self.gap - 1e-6:
                raise self._err(f"трубопровод {rid}: элементы не помещаются до врезки")
            pen.to(on_axis(pen.at, d, target_s))
            pen.flush()
            self.junctions.append(pen.at)
            return
        if "open" in end:
            length = float(self.ctx.resolve(end["open"]))
            s = (st.edge if st.has_items else dot(pen.at, d)) + length
            pen.to(on_axis(pen.at, d, self.snap(s)))
            pen.flush(open_end=True)
            if "label" in end:
                self.label(self.ctx.resolve(end["label"]), pen.at, d, code=pen.code, ident=f"{rid}.end")
            if end.get("arrow"):
                flow = d if along else neg(d)
                self.arrow(add(pen.at, mul(d, -4 if along else -9)), flow)
            return
        # свободный конец: сюда присоединится следующий шаг (элемент или магистраль)
        s = self.snap(max(min_s, target_s if target_s is not None else -math.inf))
        pen.to(on_axis(pen.at, d, s))
        pen.flush()
        if "join_main" in end:
            self.main_links.append((end["join_main"], pen.at[0], "join"))

    # ------------------------------------------------------------------ элементы участка
    def _item(self, item: dict, pen: Pen, d: Point, along: bool, st: LegState, rid: str) -> None:
        if "block" in item:
            self._inline(item, pen, d, along, st)
        elif "tap" in item:
            self._tap(item["tap"], pen, d, st)
        elif "side" in item:                         # узел под отвод: приборам с другой стороны трубы не мешает
            side = DIRS[item["side"]]
            s = self.snap(max(st.line + self.gap, st.last_tap + OTHER_SIDE))
            p = on_axis(pen.at, d, s)
            pen.to(p)
            self.nodes[f"{rid}.{item['node']}"] = (p, d)
            st.sides[side], st.edge = s, max(st.edge, s)
            st.last_tap, st.side, st.has_items = s, side, True
        elif "node" in item:
            s = self.snap(max(st.edge + self.gap, st.last_tap + self.tap_gap / 2))
            p = on_axis(pen.at, d, s)
            pen.to(p)
            self.nodes[f"{rid}.{item['node']}"] = (p, d)
            st.edge, st.last_tap, st.side, st.has_items = s + self.tap_gap / 2 - self.gap, s, None, True
        elif "parallel" in item:
            self._parallel(item["parallel"], pen, d, along, st)
        else:
            raise self._err(f"трубопровод {rid}: неизвестный элемент {list(item)}")

    def _inline(self, item: dict, pen: Pen, d: Point, along: bool, st: LegState, extra: dict | None = None):
        blk = self.man.block(self.ctx.resolve(item["block"]))
        # Блоки, зависящие от направления потока, ставятся по потоку; остальные — «прямо» по ходу
        # построения, чтобы не переворачивать графику (грязевик сливом вниз и т. п.).
        flow = d if (along or not blk.flow_dependent) else neg(d)
        rot = angle_of(flow)
        pl0 = Placement((0.0, 0.0), rot)
        anchor = self._line_port(blk, pl0, neg(d))
        exitp = self._line_port(blk, pl0, d)
        a0 = dot(pl0.point(anchor.pos), d)
        e0 = dot(pl0.point(exitp.pos), d)
        r0 = blk.world_rect(pl0)
        lo = min(dot((x, y), d) for x in (r0.x0, r0.x1) for y in (r0.y0, r0.y1)) - a0
        hi = max(dot((x, y), d) for x in (r0.x0, r0.x1) for y in (r0.y0, r0.y1)) - a0
        s = self.snap(st.edge + self.gap - lo)
        at = on_axis(pen.at, d, s)
        pl = blk.insert_for(anchor.name, at, rot)
        pen.to(at)
        meta = {"sig_to": item.get("sig")} if item.get("sig") else {}
        meta["pipe"] = pen.code
        meta.update(item.get("_edit", {}))
        meta.update(extra or {})
        self.add_insert(blk, pl, item.get("attrs"), item.get("role"), meta)
        pen.jump(pl.point(exitp.pos))
        st.edge = st.line = s + max(hi, e0 - a0)
        st.side, st.low = None, max(r0.y1, -r0.y0) < self.L["tap_stub"] and d[1] == 0
        st.has_items = True

    def _tap(self, t: dict, pen: Pen, d: Point, st: LegState) -> None:
        blk = self.man.block(self.ctx.resolve(t["block"]))
        side = DIRS[t.get("side", "U")]
        if abs(dot(side, d)) > 1e-9:
            raise self._err(f"отвод {blk.name}: сторона {t.get('side')} не перпендикулярна трубопроводу")
        anchor = t.get("port", "in")
        rot = blk.rotation_for(anchor, neg(side))
        stub = float(self.ctx.resolve(t.get("stub", self.L["tap_stub"])))
        pl0 = blk.insert_for(anchor, mul(side, stub), rot)
        r0 = blk.world_rect(pl0)
        corners = [dot((x, y), d) for x in (r0.x0, r0.x1) for y in (r0.y0, r0.y1)]
        lo, hi = min(corners), max(corners)
        if st.side is not None and not same(st.side, side):      # отвод по другую сторону трубы не мешает этому
            busy = max(-math.inf if st.low else st.line, st.sides.get(side, -math.inf))
            s = self.snap(max(busy + self.gap - lo, st.line + self.gap, st.last_tap + OTHER_SIDE))
        elif st.low and st.edge == st.line:
            s = self.snap(max(st.sides.get(side, -math.inf) + self.gap - lo, st.line + self.gap,
                              st.last_tap + self.tap_gap))
        else:
            s = self.snap(max(st.edge + self.gap - lo, st.last_tap + self.tap_gap))
        c = on_axis(pen.at, d, s)
        pen.to(c)
        e = rnd(add(c, mul(side, stub)))
        pl = blk.insert_for(anchor, e, rot)
        if stub > 0:
            self.d.polys.append(PolyP([c, e], pen.layer, "pipe", pen.code, {"module": self.instance}))
            self.junctions.append(c)
        meta = {"sig_to": t.get("sig")} if t.get("sig") else {}
        meta["tap_on"] = pen.code           # отвод: прибор показывает среду этого трубопровода
        meta.update(t.get("_edit", {}))
        self.add_insert(blk, pl, t.get("attrs"), t.get("role"), meta)
        st.sides[side] = max(st.sides.get(side, -math.inf), s + hi)
        st.edge, st.last_tap, st.side, st.has_items = max(st.edge, s + hi), s, side, True

    def _parallel(self, P: dict, pen: Pen, d: Point, along: bool, st: LegState) -> None:
        n = int(self.ctx.resolve(P.get("count", 1)))
        items = [it for it in P["items"] if self.ctx.truthy(it)]
        if n <= 1:
            for it in items:
                self._inline(it, pen, d, along, st)
            return
        side = DIRS[P.get("side", "D")]
        spacing = float(self.ctx.resolve(P.get("spacing", self.L["parallel_spacing"])))
        a_s = self.snap(st.edge + self.gap)
        A = on_axis(pen.at, d, a_s)
        pen.to(A)
        branches: list[tuple[Pen, LegState, Point]] = []
        for k in range(n):
            off_prev = mul(side, spacing * (k - 1)) if k else (0.0, 0.0)
            off = mul(side, spacing * k)
            if k == 0:
                pk = pen
            else:
                start = add(A, off_prev)
                pk = Pen(self, pen.layer, pen.code, start)
                pk.to(add(A, off))
                if k >= 2:
                    self.junctions.append(rnd(start))
            stk = LegState(edge=a_s)
            for it in items:
                self._inline(it, pk, d, along, stk, {"parallel": k + 1})
            branches.append((pk, stk, off_prev))
        b_s = self.snap(max(stk.edge for _, stk, _ in branches) + self.gap)
        B = on_axis(A, d, b_s)
        for k, (pk, _, off_prev) in enumerate(branches):
            pk.to(on_axis(pk.at, d, b_s))
            if k:
                end = rnd(add(B, off_prev))
                pk.to(end)
                pk.flush()
                if k >= 2:
                    self.junctions.append(end)
        self.junctions += [A, B]
        st.edge, st.line, st.side, st.low, st.has_items = b_s, b_s, None, False, True

    def _feed_nodes(self, end: dict, pen: Pen, d: Point, st: LegState, rid: str) -> None:
        """Магистраль с ответвлениями к узлам других модулей (подпитка → обратные контуров)."""
        nodes = sorted(self.ctx.resolve(end["feed_nodes"]), key=lambda p: dot(p, d))
        if not nodes:
            raise self._err(f"трубопровод {rid}: нет узлов для присоединения")
        if dot(nodes[0], d) < st.edge + self.tap_gap:
            raise self._err(f"трубопровод {rid}: оборудование не помещается до первого ответвления")
        up = DIRS[end.get("branch_dir", "U")]
        for idx, node in enumerate(nodes):
            tee = on_axis(pen.at, d, dot(node, d))
            pen.to(tee)
            if idx < len(nodes) - 1:
                self.junctions.append(tee)
            bp = Pen(self, pen.layer, pen.code, tee)
            bst = LegState(edge=dot(tee, up))
            for it in end.get("branch_items", []):
                self._inline(it, bp, up, True, bst, {"branch": idx + 1})
            if dot(node, up) < bst.edge + self.gap:
                raise self._err(f"трубопровод {rid}: ответвление {idx + 1} не помещается по высоте")
            bp.to(node)
            bp.flush()
            self.junctions.append(rnd(node))
        pen.flush()

    def _feed_rows(self, end: dict, pen: Pen, rid: str) -> None:
        """Стояк с ответвлением к узлу каждого ряда: ответвление идёт под рядом и поднимается к узлу."""
        rows = sorted(self.ctx.resolve(end["feed_rows"]), key=lambda r: -r[1])     # (узел, отметка ответвления)
        if not rows:
            raise self._err(f"трубопровод {rid}: нет узлов для присоединения")
        x, y0 = pen.at
        up = DIRS["U"]
        ys = sorted({y0, *(y for _, y in rows)})
        for a, b in pairwise(ys):
            self.d.polys.append(PolyP([(x, a), (x, b)], pen.layer, "pipe", pen.code, {"module": self.instance}))
        for y in ys:
            ends = sum(1 for _, yb in rows if yb == y) + (y == y0) + (y > ys[0]) + (y < ys[-1])
            if ends > 2:
                self.junctions.append((x, y))
        pen.flush()
        for idx, (node, y) in enumerate(rows):
            bp = Pen(self, pen.layer, pen.code, (x, y))
            bp.to((node[0], y))
            bst = LegState(edge=y)
            for it in end.get("branch_items", []):
                self._inline(it, bp, up, True, bst, {"branch": idx + 1})
            if node[1] < bst.edge + self.gap:
                raise self._err(f"трубопровод {rid}: ответвление {idx + 1} не помещается по высоте")
            bp.to(node)
            bp.flush()
            self.junctions.append(rnd(node))

    # ------------------------------------------------------------------ группы оборудования
    def place_group(self, g: dict) -> None:
        gid = g["id"]
        blk = self.man.block(self.ctx.resolve(g["block"]))
        rot = int(self.ctx.resolve(g.get("rotation", 0)))
        mirror = bool(self.ctx.resolve(g.get("mirror", False)))
        at = self.point_expr(g["at"])
        n = int(self.ctx.resolve(g.get("count", 1)))
        sx, sy = (float(self.ctx.resolve(v)) for v in g.get("stack", [0, -46]))
        stack = (sx, sy)
        port_pipes = {k: self.ctx.resolve(v) for k, v in g.get("port_pipes", {}).items()}
        pls = []
        for k in range(n):
            pl = blk.insert_for(g["anchor"], add(at, mul(stack, k)), rot, mirror)
            pls.append(pl)
            self.add_insert(blk, pl, g.get("attrs"), g.get("role", gid),
                            {"unit": k + 1, "group": gid, "sig_to": g.get("sig")})
        self.groups[gid] = (blk, pls, port_pipes)
        if n > 1:
            self._manifolds(gid)

    def _manifolds(self, gid: str) -> None:
        """Коллекторы параллельных аппаратов: верхний порт стороны — ближний коллектор."""
        blk, pls, port_pipes = self.groups[gid]
        offsets = self.offsets
        pipe_ports = [p for p in blk.ports.values() if p.kind == "pipe"]
        by_side: dict[Point, list] = {}
        for p in pipe_ports:
            by_side.setdefault(pls[0].direction(p.dir), []).append(p)
        for side, ports in by_side.items():
            ports.sort(key=lambda p: -pls[0].point(p.pos)[1])
            for k, p in enumerate(ports):
                if p.name not in port_pipes:
                    raise self._err(f"для группы {gid} не задан трубопровод порта {p.name}")
                code = port_pipes[p.name]
                layer = self.pipe_layer(code)
                off = offsets[min(k, len(offsets) - 1)]
                P = [pl.point(p.pos) for pl in pls]
                M = [rnd(add(q, mul(side, off))) for q in P]
                self.d.polys.append(PolyP([M[0], M[-1], P[-1]], layer, "pipe", code, {"module": self.instance}))
                self.junctions.append(M[0])
                for q, m in zip(P[1:-1], M[1:-1], strict=True):
                    self.d.polys.append(PolyP([m, q], layer, "pipe", code, {"module": self.instance}))
                    self.junctions.append(m)

    def _unit_fittings(self, gid: str) -> None:
        """Арматура каждого параллельного аппарата: без неё один нельзя вывести в ремонт (СП 510, п. 8.4.5).
        При 2×50 % на входе нагреваемой воды каждого — предохранительный клапан (п. 8.6.7)."""
        blk, pls, port_pipes = self.groups[gid]
        valve, relief = self.man.block("ITP_KRAN_SHAR"), self.man.block("ITP_KLAPAN_PRED")
        each_relief = bool(self.ctx.v.get("hx_unit_relief"))
        near = self.offsets[0] - 7.5                    # кран — у ближнего коллектора, до пересечения с ним
        for unit, pl in enumerate(pls, 1):
            for p in blk.ports.values():
                if p.kind != "pipe":
                    continue
                at, d, code = pl.point(p.pos), pl.direction(p.dir), port_pipes[p.name]
                vl = valve.insert_for("in", rnd(add(at, mul(d, near))), angle_of(d))
                self._cut(at, vl.point(valve.ports["in"].pos), vl.point(valve.ports["out"].pos), code)
                self.add_insert(valve, vl, None, f"hx_{p.name}_valve", {"pipe": code, "unit": unit})
                if each_relief and p.name == "s_in":
                    c = rnd(add(at, mul(d, 4.0)))
                    e = rnd(add(c, (0.0, float(self.L["tap_stub"]))))
                    self.d.polys.append(PolyP([c, e], self.pipe_layer(code), "pipe", code, {"module": self.instance}))
                    self.junctions.append(c)
                    self.add_insert(relief, relief.insert_for("in", e, relief.rotation_for("in", (0, -1))), None,
                                    "hx_relief", {"tap_on": code, "unit": unit})

    def _cut(self, port: Point, a: Point, b: Point, code: str) -> None:
        """Разрыв трубы, подходящей к порту, на месте арматуры a–b."""
        for k, p in enumerate(self.d.polys):
            if p.kind != "pipe" or p.code != code:
                continue
            for i, (u, v) in enumerate(pairwise(p.points)):
                if _covers(u, v, port) and _covers(u, v, a) and _covers(u, v, b):
                    if dot(sub(a, u), sub(v, u)) > dot(sub(b, u), sub(v, u)):
                        a, b = b, a
                    parts = [[*p.points[:i + 1], a], [b, *p.points[i + 1:]]]
                    self.d.polys[k:k + 1] = [PolyP(q, p.layer, p.kind, p.code, dict(p.meta)) for q in parts]
                    return
        raise self._err(f"у порта {port} нет трубопровода {code} для отсекающего крана")


def _covers(u: Point, v: Point, p: Point) -> bool:
    return (abs((v[0] - u[0]) * (p[1] - u[1]) - (v[1] - u[1]) * (p[0] - u[0])) < 1e-6
            and min(u[0], v[0]) - 1e-6 <= p[0] <= max(u[0], v[0]) + 1e-6
            and min(u[1], v[1]) - 1e-6 <= p[1] <= max(u[1], v[1]) + 1e-6)
