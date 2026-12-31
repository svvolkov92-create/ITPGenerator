"""План помещения ИТП: оборудование схемы внутри помещения, которое задал инженер.

Расстановка автоматическая — вдоль стен от ввода тепловой сети, с проходами по СП 510.1325800.2022,
прил. Е. Инженер двигает предметы и правит габариты; проверка одна и та же для обоих случаев.
Координаты — метры, начало в левом нижнем углу помещения.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from itertools import pairwise
from typing import Any

from .calcparams import num
from .drawing import Drawing, PolyP, TextP
from .gabarits import Catalog, Gab
from .geometry import Rect
from .model import ProjectModel, Room, RoomItem
from .routing import PAIR_GAP

# ширина проходов, м (СП 510.1325800.2022, табл. Е.2)
PASS = 0.8                      # между оборудованием, насосами, оборудованием и стеной
PASS_PANEL = 1.6                # между насосом и щитом
WALL_PUMP, WALL_EQ = 0.2, 0.1   # у стены без прохода (табл. Е.3)
DOOR_DEPTH = 1.0                # свободное место перед дверью, м
STEP = 0.05
# габариты до подбора: длина вдоль стены × глубина × высота, м — допущение, заменяются паспортными
DEFAULT_GAB = {"inlet": (3.0, 0.5, 1.6), "hx": (0.8, 0.5, 1.4), "pumps": (1.0, 0.8, 1.0), "pump": (0.6, 0.6, 1.0),
               "makeup": (1.2, 0.6, 1.2), "panel": (0.8, 0.3, 1.2), "upd": (1.0, 0.8, 1.6)}


@dataclass
class Item:
    key: str
    name: str
    kind: str                  # inlet | hx | pump | tank | upd | makeup | panel
    pos: str                   # позиция спецификации
    l: float                   # noqa: E741
    b: float
    h: float
    src: str                   # in — задано инженером, pick — из подбора (GAB), cat — каталог, pre — допущение
    mass: float | None = None
    x: float | None = None
    y: float | None = None
    rot: bool = False          # длинная сторона — вдоль Y
    manual: bool = False
    eq_key: str = ""          # элемент схемы, чья позиция показана
    count: int = 1             # насосов в группе
    gab: Gab | None = None     # модель каталога, по которой взяты размеры

    @property
    def guess(self) -> bool:
        """Размеры ещё не окончательные: модель не принята."""
        return self.src == "pre" or bool(self.gab and not self.gab.exact)

    @property
    def one(self) -> float:
        """Ширина одного насоса группы."""
        return self.b if self.count < 2 else self.b * 0.4 if self.src == "pre" else (self.b - PAIR_GAP) / 2

    @property
    def size(self) -> tuple[float, float]:
        return (self.b, self.l) if self.rot else (self.l, self.b)

    @property
    def rect(self) -> tuple[float, float, float, float]:
        assert self.x is not None and self.y is not None
        w, h = self.size
        return self.x, self.y, self.x + w, self.y + h


@dataclass
class Zone:
    key: str
    name: str
    rect: tuple[float, float, float, float]


@dataclass
class Plan:
    room: Room
    items: list[Item]
    problems: list[dict] = field(default_factory=list)      # {text, a, b, need, have}
    unplaced: list[str] = field(default_factory=list)
    taps: dict[str, Any] = field(default_factory=dict)      # подводки к бакам: ключ → routing.Route
    loops: dict[int, Any] = field(default_factory=dict)     # перемычки ко вторым насосам групп: участок → ломаные
    clashes: list[Any] = field(default_factory=list)        # пересечения: участок, участок или предмет, место
    routes: dict[int, Any] = field(default_factory=dict)    # трассы участков: id → routing.Route

    @property
    def ok(self) -> bool:
        return not self.problems and not self.unplaced

    @property
    def zones(self) -> list[Zone]:
        """Зона обслуживания предмета — проход с той длинной стороны, где он шире."""
        out = []
        for it in self.items:
            if it.x is None or it.y is None:
                continue
            x0, y0, x1, y1 = it.rect
            w, s, e, n = _wall_gaps(self.room, it.rect)
            if it.rot:
                x0, x1 = (x1, x1 + PASS) if e >= w else (x0 - PASS, x0)
            else:
                y0, y1 = (y1, y1 + PASS) if n >= s else (y0 - PASS, y0)
            out.append(Zone(it.key, it.name, (round(x0, 3), round(y0, 3), round(x1, 3), round(y1, 3))))
        return out


def _gab(text: str | None) -> tuple[float, float, float] | None:
    """«850×500×1400» (мм) или «0,85x0,5x1,4» (м) → метры."""
    import re
    if not text:
        return None
    v = [float(x.replace(",", ".")) for x in re.findall(r"\d+(?:[.,]\d+)?", text)]
    if len(v) != 3 or min(v) <= 0:
        return None
    k = 0.001 if max(v) > 20 else 1.0
    return v[0] * k, v[1] * k, v[2] * k


def equipment_items(sheet: Any) -> list[Item]:
    """Предметы плана из схемы: ввод, теплообменники, группы насосов, баки, подпитка, щит."""
    m: ProjectModel = sheet.model
    pos = {i.meta.get("key"): i.attrs.get("POS", "") for i in sheet.d.inserts if i.meta.get("key")}
    hy = sheet.hydro
    edits = m.room.items if m.room else {}
    cat = Catalog(sheet.man.path.parent.parent, hy)
    out: list[Item] = []

    def add(key: str, name: str, kind: str, default: tuple[float, float, float], eq_key: str | None = None,
            gab: Gab | None = None, count: int = 1) -> None:
        eq = m.equipment.get(eq_key or key, {})
        dims, src = _gab(eq.get("GAB")), "pick"
        if dims is None and gab:
            dims, src = (gab.l, gab.b, gab.h), "cat"
        elif dims is None:
            dims, src = default, "pre"
        if kind == "pump" and count == 2 and src != "pre":        # размеры — одного насоса, на плане — группа
            dims = (dims[0], round(2 * dims[1] + PAIR_GAP, 3), dims[2])
        ed = edits.get(key) or RoomItem()
        if ed.l or ed.b or ed.h:
            dims, src = (ed.l or dims[0], ed.b or dims[1], ed.h or dims[2]), "in"
        out.append(Item(key, name, kind, pos.get(eq_key or key, ""), *dims, src,
                        num(eq.get("MASSA")) or (gab.mass if gab else None), ed.x, ed.y, ed.rot,
                        ed.x is not None and ed.y is not None, eq_key or key, count, gab if src == "cat" else None))

    def pumps(key: str, name: str, redundancy: str) -> None:
        two = redundancy.replace(" ", "") == "1+1"
        add(key, name + (" (2 шт.)" if two else ""), "pump", DEFAULT_GAB["pumps" if two else "pump"], None,
            cat.pump(key, m.equipment.get(key, {})), 2 if two else 1)

    def hx(key: str, name: str, count: int) -> None:
        gab = cat.exchanger(key, {**m.equipment_defaults.get("ITP_TO_PLAST", {}), **m.equipment.get(key, {})})
        for n in range(1, count + 1):
            add(key if n == 1 else f"{key}#{n}", name + (f", № {n}" if count > 1 else ""), "hx", DEFAULT_GAB["hx"], key,
                gab)
    add("INLET", "Узел ввода и учёта", "inlet", DEFAULT_GAB["inlet"], "INLET.heat_calc")
    for cid, cc in hy.circ.items():
        c = cc.c
        if cc.hx:
            hx(f"{cid}.hx", f"ТО {cid}", c.hx_count)
            pumps(f"{cid}.pump", f"Насосы {cid}", c.pump_redundancy)
            if c.hold_unit:
                unit = cat.unit(cc.tank_v, cc.p_static, m.equipment.get(f"{cid}.upd", {}).get("MARKA", ""))
                add(f"{cid}.upd", f"Установка давления {cid}", "upd", DEFAULT_GAB["upd"], None,
                    unit[0] if unit else None)
                v = cc.tank_v or 300
                d = max(0.3, round((4 * v / 1000 / (math.pi * 2.5)) ** (1 / 3), 2))
                for n in range(1, (unit[2] if unit and unit[1] else 1) + 1):
                    add(f"{cid}.upd_tank" + (f"#{n}" if n > 1 else ""), f"Бак установки {cid}", "tank",
                        (d, d, round(d * 2.6, 2)), f"{cid}.upd_tank", unit[1] if unit else None)
                continue
            tank = m.equipment.get(f"{cid}.exp_tank", {})
            need = num(tank.get("V")) or cc.tank_v
            v = need or 100
            d = max(0.3, round((4 * v / 1000 / (math.pi * 1.6)) ** (1 / 3), 2))
            add(f"{cid}.exp_tank", f"Бак {cid}", "tank", (d, d, round(d * 1.8, 2)), None,
                cat.tank(need, tank.get("MARKA", ""), cc.pset))
        elif c.connection == "dependent":
            pumps(f"{cid}.mix_pump", f"Насосы смешения {cid}", c.pump_redundancy)
    for z in hy.zones.values():
        for role in sorted(z.hx):
            st = {"hx_stage1": ", I ступень", "hx_stage2": ", II ступень"}.get(role, "")
            hx(f"{z.id}.{role}", z.name + st, 2 if role == "hx" and z.hx_redundancy.startswith("2") else 1)
        pumps(f"{z.id}.circ_pump", f"Циркуляция {z.name}", z.circ_redundancy)
        if z.booster == "itp":
            pumps(f"{z.id}.bst_pump", f"Повысительные {z.name}", z.booster_redundancy)
    if any(i.meta.get("module") == "MU" for i in sheet.d.inserts):
        add("MU", "Узел подпитки", "makeup", DEFAULT_GAB["makeup"], "MU.mu_pump")
    add("AUTO.controller", "Щит автоматики", "panel", DEFAULT_GAB["panel"])
    return out


# ---------------------------------------------------------------------- проверка
def _gap(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    dx = max(b[0] - a[2], a[0] - b[2])
    dy = max(b[1] - a[3], a[1] - b[3])
    if dx < 0 and dy < 0:
        return max(dx, dy)                                  # наложение — отрицательное
    return math.hypot(max(dx, 0), max(dy, 0))


def _need(a: str, b: str) -> float:
    return PASS_PANEL if {a, b} == {"pump", "panel"} else PASS


def door_zone(room: Room, d: Any) -> tuple[float, float, float, float]:
    a, w, k = d.at, d.width, DOOR_DEPTH
    return {"S": (a, 0.0, a + w, k), "N": (a, room.b - k, a + w, room.b), "W": (0.0, a, k, a + w),
            "E": (room.l - k, a, room.l, a + w)}[d.wall]


def _wall_gaps(room: Room, r: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    return r[0], r[1], room.l - r[2], room.b - r[3]         # W, S, E, N


def _wall_problem(room: Room, it: Item) -> tuple[str, float, float] | None:
    r = it.rect
    gaps = _wall_gaps(room, r)
    near = WALL_PUMP if it.kind == "pump" else WALL_EQ
    if min(gaps) < -1e-6:
        return "выходит за стену", 0.0, min(gaps)
    if it.kind != "panel" and min(gaps) < near - 1e-6:      # щит висит на стене
        return "слишком близко к стене", near, min(gaps)
    # хотя бы с одной длинной стороны — проход для обслуживания
    front = max(gaps[0], gaps[2]) if it.rot else max(gaps[1], gaps[3])
    if front < PASS - 1e-6:
        return "нет прохода для обслуживания", PASS, front
    return None


def check(plan: Plan) -> None:
    room, items = plan.room, [i for i in plan.items if i.x is not None]
    plan.problems = []

    def bad(text: str, a: str, b: str = "", need: float = 0.0, have: float = 0.0) -> None:
        plan.problems.append({"text": text, "a": a, "b": b, "need": round(need, 2), "have": round(have, 2)})

    def m(x: float) -> str:
        return f"{max(x, 0):.2f}".replace(".", ",") + " м"
    for n, it in enumerate(items):
        w = _wall_problem(room, it)
        if w:
            bad(f"{it.name}: {w[0]}" + (f" — {m(w[2])}, нужно {m(w[1])}" if w[1] else ""), it.key, "", w[1], w[2])
        for d in room.doors:
            if _gap(it.rect, door_zone(room, d)) < -1e-6:
                bad(f"{it.name} загораживает дверь", it.key)
        for o in room.obstacles:
            g = _gap(it.rect, (o.x, o.y, o.x + o.l, o.y + o.b))
            if g < -1e-6:
                bad(f"{it.name}: наложение на «{o.name}»", it.key)
        for jt in items[n + 1:]:
            g, need = _gap(it.rect, jt.rect), _need(it.kind, jt.kind)
            if g < -1e-6:
                bad(f"{it.name} и {jt.name}: наложение", it.key, jt.key, need, g)
            elif g < need - 1e-6:
                bad(f"Проход {it.name} — {jt.name}: {m(g)}, нужно {m(need)}", it.key, jt.key, need, g)
    for key in plan.unplaced:
        bad(f"{next(i.name for i in plan.items if i.key == key)}: не помещается с нормативными проходами", key)


# ---------------------------------------------------------------------- расстановка
def _wall_order(room: Room) -> list[str]:
    ring = ["W", "N", "E", "S"]
    k = ring.index(room.inlet.wall)
    return ring[k:] + ring[:k]


def _candidates(room: Room, it: Item):
    """Места вдоль стен по часовой стрелке от ввода, затем островом посреди помещения."""
    near = 0.0 if it.kind == "panel" else WALL_PUMP if it.kind == "pump" else WALL_EQ
    for wall in _wall_order(room):
        rot = wall in "WE"
        run = (room.b if rot else room.l) - it.l
        if run < 2 * near:
            continue
        n = int((run - 2 * near) / STEP + 1e-6)
        pos = [near + k * STEP for k in range(n + 1)] + [run - near]
        if wall in "ES":
            pos.reverse()
        if it.kind == "inlet" and wall == room.inlet.wall:          # узел ввода начинается у ввода труб
            hole = room.inlet
            pos.sort(key=lambda a: min(abs(a - hole.at - hole.width), abs(a + it.l - hole.at)))
        for a in pos:
            if wall == "W":
                yield near, a, True
            elif wall == "E":
                yield room.l - near - it.b, a, True
            elif wall == "S":
                yield a, near, False
            else:
                yield a, room.b - near - it.b, False
    for rot in (False, True):
        w, h = (it.b, it.l) if rot else (it.l, it.b)
        nx, ny = int((room.l - w - 2 * PASS) / 0.1), int((room.b - h - 2 * PASS) / 0.1)
        for j in range(ny + 1):
            for i in range(nx + 1):
                yield PASS + i * 0.1, PASS + j * 0.1, rot


def _fits(plan: Plan, it: Item, others: list[Item]) -> bool:
    room = plan.room
    if _wall_problem(room, it):
        return False
    if any(_gap(it.rect, door_zone(room, d)) < -1e-6 for d in room.doors):
        return False
    if any(_gap(it.rect, (o.x, o.y, o.x + o.l, o.y + o.b)) < (0.0 if o.pit else WALL_EQ) - 1e-6
           for o in room.obstacles):
        return False
    return all(_gap(it.rect, o.rect) >= _need(it.kind, o.kind) - 1e-6 for o in others)


def make_plan(sheet: Any) -> Plan | None:
    room = sheet.model.room
    if room is None:
        return None
    plan = Plan(room, equipment_items(sheet))
    done = [i for i in plan.items if i.manual]
    # ввод — первым и у своей стены; затем щит (ему нужен самый широкий проход), крупное — раньше мелкого
    order = {"inlet": 0, "panel": 1, "hx": 2, "pump": 2, "makeup": 3, "upd": 3, "tank": 4}
    for it in sorted((i for i in plan.items if not i.manual), key=lambda i: order[i.kind]):
        for x, y, rot in _candidates(room, it):
            it.x, it.y, it.rot = round(x, 3), round(y, 3), rot
            if _fits(plan, it, done):
                done.append(it)
                break
        else:
            it.x = it.y = None
            plan.unplaced.append(it.key)
    check(plan)
    return plan


def as_dict(plan: Plan) -> dict:
    return {"room": plan.room.model_dump(), "ok": plan.ok, "problems": plan.problems, "unplaced": plan.unplaced,
            "doors": [door_zone(plan.room, d) for d in plan.room.doors],
            "items": [{"key": i.key, "name": i.name, "kind": i.kind, "pos": i.pos, "l": i.l, "b": i.b, "h": i.h,
                       "src": i.src, "x": i.x, "y": i.y, "rot": i.rot, "manual": i.manual, "mass": i.mass,
                       "model": i.gab.model if i.gab else "", "exact": bool(i.gab and i.gab.exact),
                       "from": i.gab.source if i.gab else ""}
                      for i in plan.items]}


# ---------------------------------------------------------------------- чертёж
def scale_of(plan: Plan, w: float, h: float) -> int:
    """Масштаб по ГОСТ 2.302, при котором план с размерами входит в поле w×h мм."""
    for s in (20, 25, 50, 75, 100, 200):
        # плюс стены, открытые двери и ввод с двух сторон (по 1,2 м) и размерные линии
        if (plan.room.l + 1.5) * 1000 / s + 45 <= w and (plan.room.b + 2.4) * 1000 / s + 30 <= h:
            return s
    return 500


def draw(plan: Plan, x0: float, y0: float, scale: int,
         pipes: list[tuple[list[tuple[float, float]], str, str]] | None = None,
         holds: list[dict] | None = None) -> Drawing:
    """План в миллиметрах листа; (x0, y0) — левый нижний внутренний угол помещения.
    pipes — трассы труб: точки в метрах, слой, подпись; holds — опоры сцены."""
    d, room, k = Drawing(), plan.room, 1000 / scale
    main, thin, txt = "ITP_FORMAT", "ITP_FORMAT_THIN", "ITP_TEXT"

    def P(x: float, y: float) -> tuple[float, float]:
        return round(x0 + x * k, 3), round(y0 + y * k, 3)

    def line(pts: list[tuple[float, float]], layer: str = thin, kind: str = "plan") -> None:
        d.polys.append(PolyP([P(*p) for p in pts], layer, kind))

    def text(s: str, x: float, y: float, h: float = 2.5, align: str = "MC", rot: float = 0.0) -> None:
        d.texts.append(TextP(s, (round(x, 3), round(y, 3)), h, align, txt, {"kind": "plan", "rotation": rot}))
    wt = 0.25                                              # толщина стен на плане — условная
    # стены с проёмами дверей
    walls: dict[str, tuple[tuple[float, float], tuple[float, float], float]] = {
        "S": ((0, 0), (1, 0), room.l), "N": ((0, room.b), (1, 0), room.l),
        "W": ((0, 0), (0, 1), room.b), "E": ((room.l, 0), (0, 1), room.b)}
    for wall, (o0, b, L) in walls.items():
        out = {"S": (0, -wt), "N": (0, wt), "W": (-wt, 0), "E": (wt, 0)}[wall]
        cuts = sorted((max(0.0, o.at), min(L, o.at + o.width)) for o in room.doors if o.wall == wall)
        s = 0.0
        for c0, c1 in [*cuts, (L, L)]:
            if c0 > s:
                e0, e1 = (o0[0] + b[0] * s, o0[1] + b[1] * s), (o0[0] + b[0] * c0, o0[1] + b[1] * c0)
                line([e0, e1], main)
                w0, w1 = (wt if s <= 0 else 0.0), (wt if c0 >= L else 0.0)      # наружные углы стен смыкаются
                line([(e0[0] + out[0] - b[0] * w0, e0[1] + out[1] - b[1] * w0),
                      (e1[0] + out[0] + b[0] * w1, e1[1] + out[1] + b[1] * w1)], main)
                for e, corner in ((e0, w0), (e1, w1)):
                    if not corner:
                        line([e, (e[0] + out[0], e[1] + out[1])], main)
            s = c1
    for o in room.doors:                                   # полотно наружу (СП 510.1325800, п. 7.10)
        a, w = o.at, o.width
        leaf: dict[str, tuple[tuple[float, float], tuple[float, float], tuple[float, float]]] = {
            "S": ((a, -wt), (a, -wt - w), (a + w, -wt)),
            "N": ((a, room.b + wt), (a, room.b + wt + w), (a + w, room.b + wt)),
            "W": ((-wt, a), (-wt - w, a), (-wt, a + w)),
            "E": ((room.l + wt, a), (room.l + wt + w, a), (room.l + wt, a + w))}
        hinge, open_, close = leaf[o.wall]
        line([hinge, open_])
        a0 = math.atan2(open_[1] - hinge[1], open_[0] - hinge[0])
        a1 = math.atan2(close[1] - hinge[1], close[0] - hinge[0])
        da = (a1 - a0 + math.pi) % (2 * math.pi) - math.pi
        arc = [a0 + da * t / 12 for t in range(13)]
        line([(hinge[0] + w * math.cos(t), hinge[1] + w * math.sin(t)) for t in arc])
    i = room.inlet                                         # ввод: две трубы сквозь стену
    for off in (0.25, 0.75):
        a = i.at + i.width * off
        ends: dict[str, tuple[tuple[float, float], tuple[float, float]]] = {
            "S": ((a, -0.6), (a, 0.15)), "N": ((a, room.b + 0.6), (a, room.b - 0.15)),
            "W": ((-0.6, a), (0.15, a)), "E": ((room.l + 0.6, a), (room.l - 0.15, a))}
        p, q = ends[i.wall]
        line([p, q], main)
        t = P(*p)
        text("Т1" if off < 0.5 else "Т2", t[0] + (0 if i.wall in "NS" else -3 if i.wall == "W" else 3),
             t[1] + (0 if i.wall in "EW" else -3 if i.wall == "S" else 3))
    for ob in room.obstacles:
        r = (ob.x, ob.y, ob.x + ob.l, ob.y + ob.b)
        line([(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3]), (r[0], r[1])], thin if ob.pit else main)
        line([(r[0], r[1]), (r[2], r[3])])
        if ob.pit:
            line([(r[0], r[3]), (r[2], r[1])])
    n = 0
    rows: list[tuple[str, Item]] = []
    for it in plan.items:
        if it.x is None:
            continue
        n += 1
        r = it.rect
        line([(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3]), (r[0], r[1])], main)
        if it.kind == "tank":
            cx, cy, R = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2, it.l / 2
            line([(cx + R * math.cos(t * math.pi / 12), cy + R * math.sin(t * math.pi / 12)) for t in range(25)])
        c = P((r[0] + r[2]) / 2, (r[1] + r[3]) / 2)
        text(str(n), c[0], c[1], 3.5)
        rows.append((str(n), it))
    boxes = [Rect(*P(i.rect[0], i.rect[1]), *P(i.rect[2], i.rect[3])) for i in plan.items if i.x is not None]
    for pts, layer, label in pipes or []:
        line(pts, layer)
        p0, p1 = max(pairwise(pts), key=lambda e: abs(e[0][0] - e[1][0]) + abs(e[0][1] - e[1][1]))
        pa, pb = P(*p0), P(*p1)
        half, vert = 0.31 * 2.5 * len(label), pa[0] == pb[0]
        if abs(pa[0] - pb[0]) + abs(pa[1] - pb[1]) < 2 * half + 2:
            continue                                       # подпись не помещается на отрезке
        cx, cy = (pa[0] + pb[0]) / 2 - (1.8 if vert else 0), (pa[1] + pb[1]) / 2 + (0 if vert else 1.8)
        dx, dy = (1.4, half) if vert else (half, 1.4)
        place = Rect(cx - dx, cy - dy, cx + dx, cy + dy)
        if not any(place.overlaps(q, 0.0) for q in boxes):
            boxes.append(place)
            text(label, cx, cy, 2.5, "MC", 90 if vert else 0)
    for h in holds or []:                                  # знаки опор — одного размера на листе в любом масштабе
        (ax, ay), mark = P(*h["at"][:2]), 0.8
        n_ = {"floor": 4, "wall": 3}.get(h["kind"], 12)
        turn = {4: math.pi / 4, 3: math.pi / 2}.get(n_, 0.0)
        d.polys.append(PolyP([(round(ax + mark * math.cos(turn + 2 * math.pi * t / n_), 3),
                               round(ay + mark * math.sin(turn + 2 * math.pi * t / n_), 3)) for t in range(n_ + 1)],
                             main, "plan"))
    # размеры: габарит помещения
    for horiz in (True, False):
        L = room.l if horiz else room.b
        a_, b_ = P(0, 0), P(room.l if horiz else 0, 0 if horiz else room.b)
        off = 0.9 * k + 12 if any(o.wall in ("S" if horiz else "W") for o in [*room.doors, room.inlet]) else 14.0
        if horiz:
            y = a_[1] - off
            d.polys += [PolyP([(a_[0] - 2, y), (b_[0] + 2, y)], thin, "plan"),
                        PolyP([(a_[0], a_[1] - 1), (a_[0], y - 2)], thin, "plan"),
                        PolyP([(b_[0], a_[1] - 1), (b_[0], y - 2)], thin, "plan")]
            for x in (a_[0], b_[0]):
                d.polys.append(PolyP([(x - 1.2, y - 1.2), (x + 1.2, y + 1.2)], main, "plan"))
            text(f"{L * 1000:.0f}", (a_[0] + b_[0]) / 2, y + 2.4)
        else:
            x = a_[0] - off
            d.polys += [PolyP([(x, a_[1] - 2), (x, b_[1] + 2)], thin, "plan"),
                        PolyP([(a_[0] - 1, a_[1]), (x - 2, a_[1])], thin, "plan"),
                        PolyP([(a_[0] - 1, b_[1]), (x - 2, b_[1])], thin, "plan")]
            for y in (a_[1], b_[1]):
                d.polys.append(PolyP([(x - 1.2, y - 1.2), (x + 1.2, y + 1.2)], main, "plan"))
            text(f"{L * 1000:.0f}", x - 2.4, (a_[1] + b_[1]) / 2, 2.5, "MC", 90)
    return d


def legend_rows(plan: Plan) -> list[list[str]]:
    """Экспликация оборудования: номер на плане, позиция спецификации, наименование, габариты."""
    out, n = [["№", "Поз.", "Наименование", "Габариты L×B×H, мм"]], 0
    for it in plan.items:
        if it.x is None:
            continue
        n += 1
        out.append([str(n), it.pos or "-", it.name, f"{it.l * 1000:.0f}×{it.b * 1000:.0f}×{it.h * 1000:.0f}"
                    + (" *" if it.guess else "")])
    return out
