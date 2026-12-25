"""Трубопроводы ИТП по участкам схемы: DN, длина, потери давления, изоляция, строки спецификации.

Участки, расходы и температуры — из network.py. Длина: ввод инженера, иначе — по трассе на плане помещения
(routing.py). Потери = трение (Альтшуль) + местные сопротивления арматуры, отводов и тройников. Когда длины
известны на всём пути воды через контур, эти потери заменяют в расчёте настройку «Потери в обвязке ИТП».

Изоляция — толщина по нормированной плотности теплового потока для труб в помещении (СП 61.13330.2012,
табл. 4 и 5), проверка температуры поверхности (п. 6.7.1) и отсутствия конденсата на холодной воде.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from . import reducers, routing
from .calcparams import PIPE_ID, dn_for, f, interp, num, rho, velocity
from .drawing import InsertP
from .network import MAIN, SIDE, SPARE, STUB, Network, Node, Run
from .reducers import Reducer
from .spec import SpecRow

# наружный диаметр × стенка, мм: до DN 40 — ГОСТ 3262-75, далее — ГОСТ 10704-91 (внутренние — calcparams.PIPE_ID)
PIPE_OD = {15: (21.3, 2.8), 20: (26.8, 2.8), 25: (33.5, 3.2), 32: (42.3, 3.2), 40: (48.0, 3.5), 50: (57.0, 3.5),
           65: (76.0, 3.5), 80: (89.0, 3.5), 100: (108.0, 4.0), 125: (133.0, 4.0), 150: (159.0, 4.5),
           200: (219.0, 6.0), 250: (273.0, 7.0), 300: (325.0, 8.0), 350: (377.0, 9.0), 400: (426.0, 9.0)}
# оцинкованные для ГВС и ХВС (СП 510.1325800, п. 8.4.1): ГОСТ 3262-75, до DN 150
ZINC_OD = {50: (60.0, 3.5), 65: (75.5, 4.0), 80: (88.5, 4.0), 100: (114.0, 4.5), 125: (140.0, 4.5), 150: (165.0, 4.5)}
# местные сопротивления арматуры — справочные средние значения; Kvs из подбора их заменяет
ZETA = {"ITP_KRAN_SHAR": 0.15, "ITP_ZADVIZHKA": 0.5, "ITP_ZATVOR": 0.8, "ITP_KLAPAN_ZAP": 6.0, "ITP_KLAPAN_OBR": 3.0,
        "ITP_KLAPAN_BAL": 5.0, "ITP_KLAPAN_EM": 6.0, "ITP_FILTR": 4.0, "ITP_GRYAZEVIK": 4.0, "ITP_VSTAVKA": 0.2,
        "ITP_RASHODOMER": 1.0, "ITP_VODOSCHETCHIK": 4.0}
ZETA_BEND, ZETA_TEE = 0.5, 1.5
# перепад считается отдельно: клапан и РДД гасят излишек напора, насос его создаёт
OWN_LOSS = {"ITP_KLAPAN_REG_M": "valve", "ITP_KLAPAN_3H_M": "valve", "ITP_RDD": "rdd", "ITP_NASOS": "pump"}
SPARE_LEN = 1.0                        # длина резервной ветви у насосов и теплообменников, м (допущение)
BEND_EACH = 1.5                        # без трассы на плане — один отвод на столько метров (допущение)

T_ROOM, ALFA = 20.0, 7.0               # воздух помещения, °C, и теплоотдача фольги (СП 61, прил. В)
T_SURF_MAX = 40.0                      # поверхность изоляции в обслуживаемой зоне при воде до 150 °C (п. 6.7.1)
T_DEW = 12.0                           # точка росы при 20 °C и влажности 60 %
ISO_SERIES = (20, 25, 30, 40, 50, 60, 70, 80, 90, 100)
# нормы плотности теплового потока, Вт/м, в помещении при 50/100/150 °C (СП 61.13330.2012)
HEAT_FLUX = {"4": {15: (6, 14, 23), 20: (7, 16, 26), 25: (8, 18, 28), 40: (9, 21, 32), 50: (10, 23, 36),
                   65: (12, 26, 41), 80: (13, 28, 44), 100: (14, 31, 48), 125: (16, 35, 53), 150: (18, 38, 58),
                   200: (22, 46, 70)},
             "5": {15: (6, 16, 25), 20: (7, 18, 28), 25: (8, 20, 31), 40: (10, 23, 36), 50: (11, 25, 40),
                   65: (13, 29, 45), 80: (14, 32, 49), 100: (16, 35, 54), 125: (18, 39, 60), 150: (21, 44, 66),
                   200: (26, 53, 80)}}


@dataclass
class El:
    """Элемент на трубе по ходу воды."""
    name: str
    key: str | None
    kind: str                          # el — арматура, tr — переход, valve, rdd, pump
    dn: int
    zeta: float = 0.0
    kvs: float | None = None
    block: str = ""


@dataclass
class Step:
    """Потери на элементе (или на трубе между элементами) при заданном расходе."""
    name: str
    key: str | None
    kind: str                          # el, tr, valve, rdd, pump, pipe
    dn: int
    v: float
    dp: float                          # кПа; у клапана, РДД и насоса — 0


@dataclass
class Pipe:
    run: Run
    key: str                           # устойчивое имя участка — к нему привязана длина в проекте
    dn: int | None
    od: float = 0.0
    wall: float = 0.0
    zinc: bool = False
    length: float | None = None        # м
    src: str = "none"                  # in — ввод, plan — по плану, pre — допущение, none — нет данных
    plan_len: float | None = None
    route: list[tuple[float, float]] = field(default_factory=list)
    xyz: list[tuple[float, float, float]] = field(default_factory=list)      # та же трасса с отметками
    bends: int = 0
    g: float | None = None
    t: float | None = None
    v: float | None = None
    zeta: float = 0.0
    zeta_note: str = ""
    dp: float | None = None            # кПа
    iso: int | None = None             # толщина изоляции, мм
    iso_note: str = ""
    surf: float | None = None          # температура поверхности изоляции, °C
    flux: float | None = None          # потери тепла, Вт/м
    ke: float = 0.5                    # шероховатость, мм
    els: list[El] = field(default_factory=list)
    reducers: list[Reducer] = field(default_factory=list)
    flows: dict[str, tuple[float, float]] = field(default_factory=dict)     # режим P1, P2, S → т/ч, °C

    def steps(self, regime: str) -> list[Step]:
        """Потери по ходу воды в режиме. Трение и отводы распределены поровну между элементами."""
        if regime not in self.flows or self.length is None:
            return []
        g, t = self.flows[regime]
        return self.at(g, t)

    def at(self, g: float, t: float) -> list[Step]:
        assert self.dn is not None and self.length is not None
        per_m, dyn = friction(g, self.dn, t, self.ke)
        part = (per_m * self.length + self.pipe_zeta * dyn) / 1000 / (len(self.els) + 1)
        v, r = velocity(g, self.dn, t), rho(t)
        out = [Step("Труба", None, "pipe", self.dn, v, part)]
        for e in self.els:
            w = velocity(g, e.dn, t)
            dp = 0.0 if e.kind in ("valve", "rdd", "pump") else \
                100 * (g * 1000 / r / e.kvs) ** 2 if e.kvs else e.zeta * r * w * w / 2000
            out += [Step(e.name, e.key, e.kind, e.dn, w, dp), Step("Труба", None, "pipe", self.dn, v, part)]
        return out

    @property
    def pipe_zeta(self) -> float:
        """Отводы и тройник в начале участка, к скорости в трубе."""
        bends = self.bends if self.src == "plan" else round((self.length or 0) / BEND_EACH)
        return bends * ZETA_BEND + (ZETA_TEE if self.run.start.startswith("тройник") else 0.0)

    @property
    def mass(self) -> float:
        """Масса метра, кг: сталь 7850 кг/м³, оцинкованная тяжелее на 3 %."""
        return 0.02466 * (self.od - self.wall) * self.wall * (1.03 if self.zinc else 1.0)


@dataclass
class Piping:
    pipes: list[Pipe]
    losses: dict[str, dict[str, float]]          # модуль → кПа: P1, P2, S — по сети в режимах, net — в расчётном,
    #                                              sec — после теплообменника, circ — циркуляция ГВС внутри ИТП
    paths: dict[str, dict[str, list[str]]]       # модуль → ключи участков пути
    missing: dict[str, list[str]]                # модуль → участки без длины
    routed: bool = False
    # модуль → путь воды по порядку: участки (id) и аппараты («C1.hx», «C1.sys»); net — по сети, sec — после ТО
    legs: dict[str, dict[str, list[int | str]]] = field(default_factory=dict)

    @property
    def reducers(self) -> list[Reducer]:
        return [r for p in self.pipes for r in p.reducers]

    def by_run(self, rid: int) -> Pipe | None:
        return next((p for p in self.pipes if p.run.id == rid), None)


# ---------------------------------------------------------------------- участки
def run_keys(net: Network) -> dict[int, str]:
    """Имя участка по его концам: не зависит от чисел, названий контуров и порядка сборки."""
    def end(run: Run, n: Node) -> str:
        if n in net.sources:
            return net.sources[n].key
        others = {f"{net.runs[e.run].module}.{e.code}" for e in net.at[n] if e.run != run.id and e.kind != STUB}
        return "+".join(sorted(others)) or "—"
    out: dict[int, str] = {}
    used: dict[str, int] = {}
    for r in net.runs:
        k = f"{r.code}|{end(r, r.a)}|{end(r, r.b)}"
        used[k] = used.get(k, 0) + 1
        out[r.id] = k if used[k] == 1 else f"{k}|{used[k]}"
    return out


def run_size(sheet: Any, run: Run) -> int | None:
    """DN участка: по подобранной арматуре на нём, у магистрали и ввода — их DN, иначе по скорости воды."""
    given = sheet.run_dn.get(run.id)
    if given:
        return int(given.split()[-1])
    trunk = run.kind == MAIN and ("INLET" in run.modules or set(run.modules) == {"MAINS"})
    main = sheet.dns.get(run.code, "") if trunk else ""
    if main:
        return int(main.split()[-1])
    g, t, _ = run.design()
    return dn_for(g, sheet.hydro.s.v_max, t if t is not None else 60)


def radii(sheet: Any) -> dict[int, tuple[float, float]]:
    """Радиус трубы каждого участка и он же с изоляцией, м — чтобы трассы не пересеклись и держали зазор."""
    out = {}
    for run in sheet.net.runs:
        dn = run_size(sheet, run) or (run_size(sheet, sheet.net.runs[run.twin]) if run.twin is not None else None)
        if dn:
            p = Pipe(run, "", dn, PIPE_OD[dn][0])
            p.g, p.t, _ = run.design()
            _insulate(p, sheet)
            out[run.id] = round(p.od / 2000, 4), round((p.od / 2 + (p.iso or 0)) / 1000, 3)
    return out


def _is_zinc(sheet: Any, run: Run) -> bool:
    return any(run.code in z.pipes.values() for z in sheet.hydro.zones.values())


def _elements(p: Pipe, man: Any, dn_calc: dict[int, int]) -> None:
    """Арматура участка по ходу воды и переходы там, где её DN не совпадает с трубой."""
    assert p.dn is not None
    cur, last = p.dn, None

    def step(to: int, ins: InsertP, port: str, outward: bool) -> None:
        nonlocal cur
        if to != cur:
            big, small = max(cur, to), min(cur, to)
            rd = Reducer(big, small, to < cur, p.zinc, p.run.id, ins.meta.get("key"), port,
                         {"ins": ins, "wide_out": (to if outward else cur) == big})
            p.reducers.append(rd)
            p.els.append(El(f"Переход {rd.name}", None, "tr", small, rd.zeta))
        cur = to
    for ins in p.run.inserts:
        kind = OWN_LOSS.get(ins.block, "el")
        if not _in_line(ins) or (kind == "el" and ins.block not in ZETA):
            continue
        dn = int(num(ins.attrs.get("DN")) or dn_calc.get(id(ins)) or p.dn)
        dn = dn if dn in PIPE_ID else p.dn
        way = ins.meta.get("way") or ("", "")
        step(dn, ins, way[0], False)
        kvs = num(ins.attrs.get("KVS")) or num(ins.meta.get("extra", {}).get("KVS"))
        p.els.append(El(man.block(ins.block).title, ins.meta.get("key"), kind, dn, ZETA.get(ins.block, 0.0), kvs,
                        ins.block))
        last = (ins, way[1])
    if last:
        step(p.dn, *last, True)


def _zeta(p: Pipe) -> None:
    """Σζ участка, приведённая к скорости в трубе, и расшифровка — для таблицы."""
    a = PIPE_ID[p.dn or 0]
    own = [(e, e.zeta * (a / PIPE_ID[e.dn]) ** 4) for e in p.els if e.kind in ("el", "tr") and not e.kvs]
    arm, tr = (sum(z for e, z in own if e.kind == k) for k in ("el", "tr"))
    p.zeta = arm + tr + p.pipe_zeta
    n, m = (sum(1 for e, _ in own if e.kind == k) for k in ("el", "tr"))
    tee = p.run.start.startswith("тройник")
    p.zeta_note = (f"арматура {n} шт. — ζ {f(arm, 2)} к скорости в трубе"
                   + (f"; переходы {m} шт. — {f(tr, 2)}" if m else "")
                   + f"; отводы{' и тройник' if tee else ''} — {f(p.pipe_zeta, 1)}")


def _in_line(ins: InsertP) -> bool:
    return bool(ins.meta.get("pipe"))


def friction(g: float, dn: int, t: float, ke_mm: float) -> tuple[float, float]:
    """Удельные потери на трение, Па/м, и динамическое давление, Па. λ — по Альтшулю."""
    d, v, r = PIPE_ID[dn] / 1000, velocity(g, dn, t), rho(t)
    nu = 1.78e-6 / (1 + 0.0337 * t + 0.000221 * t * t)                    # вязкость воды (Пуазейль), м²/с
    lam = 0.11 * (ke_mm / 1000 / d + 68 * nu / (v * d)) ** 0.25
    dyn = r * v * v / 2
    return lam / d * dyn, dyn


def build(sheet: Any, routes: dict[int, routing.Route] | None, dn_calc: dict[int, int] | None = None) -> Piping:
    """routes — трассы по плану помещения (None — плана нет); dn_calc — DN арматуры со своим расчётом (клапаны,
    расходомеры), пока он не задан подбором."""
    net: Network = sheet.net
    hy, s = sheet.hydro, sheet.model.calc
    keys, given = run_keys(net), sheet.model.pipe_len
    planned = routes is not None
    routes = routes or {}
    pipes: list[Pipe] = []
    for run in net.runs:
        if not run.segs:
            continue
        dn = run_size(sheet, run) or (run_size(sheet, net.runs[run.twin]) if run.twin is not None else None)
        p = Pipe(run, keys[run.id], dn, zinc=_is_zinc(sheet, run), ke=s.pipe_ke)
        p.g, p.t, _ = run.design()
        way = routes.get(run.id)
        if way:
            p.plan_len, p.route, p.bends, p.xyz = way.length, way.points, way.bends, way.xyz
        if p.key in given:
            p.length, p.src = given[p.key], "in"
        elif way:
            p.length, p.src = way.length, "plan"
        elif run.kind == SPARE and (planned or given):
            p.length, p.src = SPARE_LEN, "pre"
        if dn:
            p.od, p.wall = (ZINC_OD.get(dn) if p.zinc else None) or PIPE_OD[dn]
            _elements(p, sheet.man, dn_calc or {})
            if p.g:
                t = p.t if p.t is not None else 60
                p.v = velocity(p.g, dn, t)
                if p.length is not None:
                    _zeta(p)
                    p.dp = sum(x.dp for x in p.at(p.g, t))
                for rid in ("P1", "P2"):
                    g, tr = run.flow.get(rid, (None, None))
                    if g:
                        p.flows[rid] = (g, tr if tr is not None else t)
            _insulate(p, sheet)
        pipes.append(p)
    out = Piping(pipes, {}, {}, {}, bool(routes))
    _paths(net, hy, out)
    return out


# ---------------------------------------------------------------------- путь воды
def _walk(net: Network, start: Node, goals: set[Node]) -> list[int | str] | None:
    """Участки от start до ближайшей цели по ходу воды; через I ступень ГВС проходим насквозь (в пути — её ключ)."""
    jump: dict[Node, tuple[Node, str]] = {}
    for n, src in net.sources.items():
        if src.key.endswith(".p_in"):
            out = src.key.removesuffix("p_in") + "p_out"
            for m, x in net.sources.items():
                if x.key == out and "hx_stage1" in x.key:
                    jump[n] = (m, x.key.split("#")[0])
    todo: list[tuple[Node, list[int | str]]] = [(start, [])]
    seen = {start}
    while todo:
        n, runs = todo.pop(0)
        if n in goals:
            return runs
        near: list[tuple[Node, int | str]] = [(e.other(n), e.run) for e in net.at[n] if e.kind == MAIN
                and any((e.flow[r] or 0) * (1 if e.a == n else -1) > 1e-6 for r in ("P1", "P2"))]
        if n in jump:
            near.append(jump[n])
        for m, rid in near:
            if m not in seen:
                seen.add(m)
                todo.append((m, runs if rid in runs else [*runs, rid]))
    return None


def _paths(net: Network, hy: Any, out: Piping) -> None:
    node = {s.key: n for n, s in net.sources.items()}
    inlet, outlet = node.get("INLET.Т1"), node.get("INLET.Т2")

    def add(module: str, side: str, legs: list[tuple[Node | None, Node | None] | str]) -> None:
        """legs — отрезки пути и аппараты между ними."""
        way: list[int | str] = []
        for x in legs:
            if isinstance(x, str):
                way.append(x)
                continue
            part = _walk(net, x[0], {x[1]}) if x[0] and x[1] else None
            if part is None:
                return
            way += [r for r in part if r not in way]
        pipes = [p for r in way if isinstance(r, int) for p in [out.by_run(r)] if p is not None]
        out.paths.setdefault(module, {})[side] = [p.key for p in pipes]
        lost = [p.key for p in pipes if p.dp is None and p.g]
        if lost:
            out.missing.setdefault(module, []).extend(k for k in lost if k not in out.missing.get(module, []))
        elif pipes:
            out.legs.setdefault(module, {})[side] = way
    for cid, cc in hy.circ.items():
        sup, ret = (node.get(f"{cid}.{c}") for c in cc.c.pipes)
        if cc.hx:
            hx = {k: node.get(f"{cid}.hx#1.{k}") for k in ("p_in", "p_out", "s_in", "s_out")}
            add(cid, "net", [(inlet, hx["p_in"]), f"{cid}.hx", (hx["p_out"], outlet)])
            add(cid, "sec", [(ret, hx["s_in"]), f"{cid}.hx", (hx["s_out"], sup)])
        else:
            add(cid, "net", [(inlet, sup), f"{cid}.sys", (ret, outlet)])
    for zid, z in hy.zones.items():
        last = "hx" if "hx" in z.hx else "hx_stage2"
        first = "hx" if "hx" in z.hx else "hx_stage1"
        add(zid, "net", [(inlet, node.get(f"{zid}.{last}#1.p_in")), f"{zid}.{last}",
                         (node.get(f"{zid}.{last}#1.p_out"), outlet)])
        cold: list[tuple[Node | None, Node | None] | str] = [
            (node.get(f"{zid}.{z.pipes['cold']}"), node.get(f"{zid}.{first}#1.s_in")), f"{zid}.{first}"]
        if first != last:
            cold += [(node.get(f"{zid}.{first}#1.s_out"), node.get(f"{zid}.{last}#1.s_in")), f"{zid}.{last}"]
        add(zid, "sec", [*cold, (node.get(f"{zid}.{last}#1.s_out"), node.get(f"{zid}.{z.pipes['hot']}"))])
    _summer_flows(hy, out)
    for module, sides in out.legs.items():
        _losses(module, sides, hy, out)


def _summer_flows(hy: Any, out: Piping) -> None:
    """Лето: по сети идёт только вода зон ГВС, которым принадлежит участок; водоразбор тот же."""
    ways = {z: out.legs.get(z, {}).get("net", []) for z in hy.zones}
    for p in out.pipes:
        mine = [z for z, w in ways.items() if p.run.id in w]
        g = sum(hy.zone_flow(hy.zones[z], "S") for z in mine)
        if g > 0:
            t1, t2 = hy.summer()[0], next(r.tau2 for r in hy.zones[mine[0]].regimes if r.id == "summer")
            after = [x for x in ways[mine[0]] if isinstance(x, str)]
            done = ways[mine[0]].index(p.run.id) > ways[mine[0]].index(after[-1]) if after else False
            p.flows["S"] = (g, t1 if p.run.code == "Т1" else t2 if done else (t1 + t2) / 2)
        elif any(p.run.id in out.legs.get(z, {}).get("sec", []) for z in hy.zones) and "P2" in p.flows:
            p.flows["S"] = p.flows["P2"]


def _losses(module: str, sides: dict[str, list[int | str]], hy: Any, out: Piping) -> None:
    """Потери в трубах и арматуре пути (без аппаратов, клапана и РДД) по режимам."""
    def total(way: list[int | str], regime: str) -> float | None:
        pipes = [p for r in way if isinstance(r, int) for p in [out.by_run(r)] if p is not None]
        sums = [sum(x.dp for x in p.steps(regime)) for p in pipes]
        return sum(sums) if sums and all(regime in p.flows for p in pipes) else None
    res = out.losses.setdefault(module, {})
    for rid in ("P1", "P2", "S"):
        v = total(sides["net"], rid) if "net" in sides else None
        if v is not None:
            res[rid] = v
    z = hy.zones.get(module)
    main = hy.valve_regime(z) if z else "P1"
    if main in res:
        res["net"] = res[main]
    if "sec" in sides:
        res["sec"] = total(sides["sec"], "P2" if z else "P1") or total(sides["sec"], "P1") or 0.0
    if z and z.g_circ:                    # циркуляция: Т4 до врезки, затем теплообменник (II ступень) и Т3
        way = next((p for p in out.pipes if p.run.code == z.pipes["circ"] and p.run.kind == SIDE), None)
        hot = [p for r in sides.get("sec", [])[-1:] if isinstance(r, int) for p in [out.by_run(r)] if p is not None]
        if way is not None and way.dn and way.length is not None and all(p.length is not None for p in hot):
            res["circ"] = sum(x.dp for p in (way, *hot) for x in p.at(z.g_circ, 55))
    if not res:
        del out.losses[module]


# ---------------------------------------------------------------------- изоляция
def _flux_norm(table: str, dn: int, t: float) -> float:
    """Норма, Вт/м: по DN и температуре линейно; DN 32 в таблице нет — между DN 25 и 40."""
    rows = HEAT_FLUX[table]
    cols = [interp(tuple((d, r[k]) for d, r in rows.items()), dn) for k in range(3)]
    return interp(((T_ROOM, 0.0), (50, cols[0]), (100, cols[1]), (150, cols[2])), t)


def _heat(od: float, iso: float, lam: float, t: float) -> tuple[float, float]:
    """Поток через изоляцию, Вт/м (плюс — наружу), и температура поверхности, °C."""
    d, D = od / 1000, (od + 2 * iso) / 1000
    q = (t - T_ROOM) / (math.log(D / d) / (2 * math.pi * lam) + 1 / (math.pi * D * ALFA))
    return q, T_ROOM + q / (math.pi * D * ALFA)


def _insulate(p: Pipe, sheet: Any) -> None:
    s = sheet.model.calc
    assert p.dn is not None
    t = p.run.t_max if p.run.t_max is not None else p.t
    if t is None:
        return
    if t < T_ROOM:                       # холодная вода: на поверхности не должно быть конденсата
        for iso in ISO_SERIES:
            q, ts = _heat(p.od, iso, s.iso_lambda, t)
            if ts >= T_DEW:
                p.iso, p.surf, p.flux = iso, ts, q
                p.iso_note = f"без конденсата: поверхность {f(ts, 1)} °C не ниже точки росы {f(T_DEW, 0)} °C"
                return
        return
    season = p.run.module in sheet.hydro.circ and p.run.code in sheet.hydro.circ[p.run.module].c.pipes
    table = "5" if season else "4"       # отопление работает менее 5000 ч в год, ввод и ГВС — круглый год
    norm = _flux_norm(table, min(p.dn, 200), t) * s.iso_k
    for iso in ISO_SERIES:
        q, ts = _heat(p.od, iso, s.iso_lambda, t)
        p.iso, p.surf, p.flux = iso, ts, q
        if q <= norm and ts <= T_SURF_MAX:
            break
    p.iso_note = (f"поток {f(p.flux, 1)} Вт/м при норме {f(norm, 1)} (СП 61.13330.2012, табл. {table}, "
                  f"K = {f(s.iso_k, 2)}, {f(t, 0)} °C); поверхность {f(p.surf, 0)} °C")
    if p.flux is not None and (p.flux > norm or (p.surf or 0) > T_SURF_MAX):
        p.iso_note += " — НОРМА НЕ ДОСТИГНУТА, нужен расчёт"


# ---------------------------------------------------------------------- спецификация
@lru_cache(maxsize=2)
def materials(root: Path) -> dict:
    """Хомуты и изоляция: library/materials.json."""
    return json.loads((root / "library" / "materials.json").read_text(encoding="utf-8"))


def spec_rows(piping: Piping, model: Any, pos: int, root: Path) -> list[SpecRow]:
    """Трубы и изоляция по размерам, с запасом из настроек, до целого метра вверх."""
    ready = materials(root)["insulation"]
    k = 1 + model.calc.pipe_reserve_pct / 100
    tubes: dict[tuple, list[Pipe]] = {}
    iso: dict[tuple, list[Pipe]] = {}
    for p in piping.pipes:
        if not p.length or not p.dn:
            continue
        tubes.setdefault((p.zinc, p.dn), []).append(p)
        if p.iso:
            iso.setdefault((p.od, p.iso), []).append(p)

    def mm(x: float) -> str:
        return f(x, 1)

    def meters(ps: list[Pipe]) -> int:
        return math.ceil(sum(p.length or 0 for p in ps) * k - 1e-9)
    out: list[SpecRow] = []
    for (zinc, dn), ps in sorted(tubes.items()):
        od, wall = ps[0].od, ps[0].wall
        name = (f"Труба стальная водогазопроводная оцинкованная Ц-{dn}×{mm(wall)} ГОСТ 3262-75" if zinc else
                f"Труба стальная водогазопроводная {dn}×{mm(wall)} ГОСТ 3262-75" if dn <= 40 else
                f"Труба стальная электросварная {mm(od)}×{mm(wall)} ГОСТ 10704-91")
        out.append(SpecRow(0, "Трубопроводы и детали", name, "", "", "", "м", meters(ps), f(ps[0].mass, 2),
                           ", ".join(dict.fromkeys(p.run.code for p in ps)), summary=f"DN {dn}"))
    for (zinc, big, less), n in reducers.spec_count(piping.reducers).items():
        out.append(SpecRow(0, "Трубопроводы и детали", reducers.spec_name(big, less, zinc, PIPE_OD), "", "", "",
                           "шт.", n, "", "", summary=f"DN {big}×{less}"))
    for (od, th), ps in sorted(iso.items()):
        out.append(SpecRow(0, "Изоляция", f"Цилиндр теплоизоляционный минераловатный, кашированный фольгой, группа "
                           f"горючести НГ, для трубы {mm(od)} мм, толщина {th} мм",
                           ready["model"] if ready["th"][0] <= th <= ready["th"][1] else "", "", ready["vendor"], "м",
                           meters(ps), "",
                           ", ".join(dict.fromkeys(p.run.code for p in ps))))
    for n, r in enumerate(out, pos + 1):
        r.pos = n
    return out


def as_dict(piping: Piping, hy: Any) -> dict:
    def r(x: float | None, n: int) -> float | None:
        return round(x, n) if x is not None else None
    rows = [{"key": p.key, "id": p.run.id, "code": p.run.code, "module": p.run.module, "from": p.run.start,
             "to": p.run.end, "spare": p.run.kind == SPARE, "side": p.run.kind == SIDE, "dn": p.dn, "od": p.od,
             "wall": p.wall, "zinc": p.zinc, "len": r(p.length, 2), "src": p.src, "plan": r(p.plan_len, 2),
             "g": r(p.g, 3), "t": r(p.t, 1), "v": r(p.v, 2), "zeta": r(p.zeta, 2), "zeta_note": p.zeta_note,
             "dp": r(p.dp, 2), "iso": p.iso, "iso_note": p.iso_note, "route": [[round(x, 2), round(y, 2)]
                                                                               for x, y in p.route]}
            for p in sorted(piping.pipes, key=lambda p: p.run.kind == SPARE)]
    modules = {**{k: c.c.name for k, c in hy.circ.items()}, **{k: z.name for k, z in hy.zones.items()}}
    return {"rows": rows, "losses": {m: {k: round(v, 2) for k, v in x.items()} for m, x in piping.losses.items()},
            "paths": piping.paths, "missing": piping.missing, "modules": modules, "routed": piping.routed,
            "default": hy.s.dp_itp_kpa}
