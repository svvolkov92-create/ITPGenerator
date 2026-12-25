"""Сцена 3D шага «Помещение»: предметы, трубы с отметками и арматура на них. Экран только рисует.

Размеры предметов — из roomplan.py (каталог, подбор или ввод), трассы — из routing.py, арматура по каталожным длинам,
опоры и зоны обслуживания — из armature.py. Приборы, спускники, воздушники и сбросы клапанов не показаны.
"""
from __future__ import annotations

import math
from itertools import pairwise
from pathlib import Path
from typing import Any

from . import armature
from .calcparams import PIPE_ID, f
from .network import SPARE
from .piping import PIPE_OD, Pipe, Piping
from .roomplan import Item, Plan, door_zone
from .routing import PLINTH, PORTS, front_end

PANEL_Z = 0.8                  # низ щита над полом, м (допущение)
TANK_DN = 25                   # подводка к баку (допущение: DN штуцера в каталоге не указан)
SOURCES = {"in": "введено вручную", "pick": "габариты из подбора", "cat": "каталог",
           "pre": "допущение — модели в каталогах нет"}


def _item(it: Item, plan: Plan) -> dict:
    g = it.gab
    note = SOURCES[it.src]
    if g:
        note = f"{g.model}{'' if g.exact else ' — подходящая модель, ещё не принята'}. {g.source}"
    z0 = PANEL_Z if it.kind == "panel" else PLINTH if it.kind == "pump" else 0.0
    return {"key": it.key, "name": it.name, "kind": it.kind, "pos": it.pos, "x": it.x, "y": it.y, "z": z0,
            "l": round(it.l, 3), "b": round(it.b, 3), "h": round(it.h, 3), "rot": it.rot, "count": it.count,
            "one": round(it.one, 3), "axis": round(g.axis if g and g.axis else it.h / 4, 3), "mass": it.mass,
            "src": it.src, "note": note,
            "front": front_end(it, plan.room) if it.kind == "hx" else 0, "model": g.model if g else ""}


def _fits(done: armature.Placed, p: Pipe, spare: bool) -> list[dict]:
    return [{"key": x.el.key, "name": x.el.name, "kind": x.el.kind, "block": x.el.block, "dn": x.el.dn, "at": x.at,
             "axis": x.axis, "od": PIPE_OD[x.el.dn][0] if x.el.dn in PIPE_ID else p.od, "len": round(x.len, 3),
             "cat": x.cat, "tight": x.tight and not spare} for x in done.fits]


def _spares(plan: Plan, pipes: list[Pipe]) -> list[dict]:
    """Перемычки ко второму насосу группы: сам резервный участок на план не ложится."""
    out = []
    for it in plan.items:
        if it.kind != "pump" or it.count != 2 or it.x is None or it.y is None:
            continue
        main = next((p for p in pipes if p.xyz and p.run.kind != SPARE
                     and any(i.meta.get("key") == it.key for i in p.run.inserts)), None)
        if main is None:
            continue
        x0, y0, x1, y1 = it.rect
        wide = it.rot
        z = round(PLINTH + (it.gab.axis if it.gab and it.gab.axis else it.h / 4), 2)
        runs = [s for s in pairwise(main.xyz) if s[0][2] == s[1][2] and abs(s[0][2] - z) < 0.02
                and abs(s[0][1 if wide else 0] - s[1][1 if wide else 0]) >= it.l - 0.01]
        if not runs:
            continue
        a, b = max(runs, key=lambda s: math.dist(*s))
        far = round((x1 if wide else y1) - it.one / 2, 2)
        way = [a, (far, a[1], z), (far, b[1], z), b] if wide else [a, (a[0], far, z), (b[0], far, z), b]
        out.append({"id": main.run.id, "code": main.run.code, "dn": main.dn, "od": main.od, "iso": main.iso or 0,
                    "pts": way, "spare": True, "fit": []})
    return out


def scene(plan: Plan | None, piping: Piping | None, root: Path | None = None,
          equipment: dict[str, dict[str, str]] | None = None) -> dict | None:
    if plan is None:
        return None
    root, eq = root or Path(__file__).parents[2], equipment or {}
    pipes = piping.pipes if piping else []
    shown = [p for p in pipes if len(p.xyz) > 1 and p.dn]
    tight: list[dict[str, Any]] = []
    frames = [i.rect for i in plan.items if i.kind in ("inlet", "makeup") and i.x is not None]
    ways: list[tuple[Pipe, Any, armature.Placed]] = []          # опоры ставятся, когда известны все трубы
    moved = {i for i, r in plan.routes.items() if r.manual}

    def tube(p: Pipe, way: list[tuple[float, float, float]], spare: bool = False) -> dict[str, Any]:
        done = armature.place(root, p, way, plan, eq)
        if done.need and not spare:             # перемычка ко второму насосу — условная, её длину не судим
            tight.append({"run": p.run.id, "need": round(done.need, 2),
                          "text": f"{p.run.code} DN {p.dn}, {p.run.start} → {p.run.end}: арматуре не хватает "
                                  f"{f(done.need, 2)} м прямой трубы"})
        ways.append((p, way, done))
        return {"id": p.run.id, "key": p.key, "code": p.run.code, "dn": p.dn, "od": p.od, "iso": p.iso or 0,
                "pts": way, "spare": spare, "fit": _fits(done, p, spare),
                **({} if spare else _moves(plan.routes.get(p.run.id)))}
    tubes = [tube(p, p.xyz) for p in shown]
    spare = {p.run.twin: p for p in pipes if p.run.kind == SPARE and p.run.twin is not None}
    for x in _spares(plan, pipes):
        twin = spare.get(x["id"])
        tubes.append(tube(twin, x["pts"], True) | {"id": x["id"]} if twin and twin.dn else x)
    shows = {q.run.id: i for i, q in spare.items()}                   # перемычка на экране — часть рабочей трубы
    taps = _taps(plan, pipes)
    st = armature.site(plan, [*((p.run.id, way, (p.od / 2 + (p.iso or 0)) / 1000) for p, way, _ in ways),
                              *((-1, t["pts"], t["od"] / 2000) for t in taps)],
                       [door_zone(plan.room, d) for d in plan.room.doors])
    held = [(p, s) for p, way, done in ways for s in armature.supports(p, way, plan.room, frames, st, done.fits)]
    hung = [(p, q, kg) for p, way, done in ways for q, kg in armature.lumps(p, way, frames, done.fits, root, eq)]
    for t in taps:                                                    # подводка к баку: труба вне спецификации
        host = next((p for p in pipes if p.run.code == t["code"]), None)
        if host is not None:
            p = Pipe(host.run, t["move"], t["dn"], *PIPE_OD[t["dn"]])
            held += [(p, s) for s in armature.supports(p, t["pts"], plan.room, frames, st, own=-1)]
            hung += [(p, q, kg) for q, kg in armature.lumps(p, t["pts"], frames, [], root, eq)]
    for p, q, kg in hung:                                             # стояки и арматура — на ближайшую опору трубы
        near = [s for o, s in held if o is p] or [s for o, s in held if o.run.code == p.run.code]
        if near:
            min(near, key=lambda s: math.dist(s.at, q)).load += kg
    loose = {p.run.id: {"run": p.run.id, "text": f"{p.run.code} DN {p.dn}, {p.run.start} → {p.run.end}: опоре нет "
                        "свободного места, показана условно"} for p, s in held if s.tight}
    return {"items": [_item(i, plan) for i in plan.items if i.x is not None],
            "tubes": [*tubes, *taps], "ports": {k: [a, u] for k, (a, u, _) in PORTS.items()},
            "supports": [{"at": s.at, "axis": s.axis, "kind": s.kind, "od": round(s.od), "pipe": p.od, "dn": p.dn,
                          "code": p.run.code, "load": round(s.load, 1), "tight": s.tight,
                          "run": shows.get(p.run.id, p.run.id)} for p, s in held],
            "zones": [{"key": z.key, "rect": z.rect} for z in plan.zones],
            "tight": tight, "loose": list(loose.values()),
            "clash": armature.clashes(plan, [(p, p.xyz) for p in shown], moved),
            "low": armature.crossing(plan, [(p, p.xyz) for p in shown])}


def _moves(route: Any) -> dict:
    """Что на экране можно двигать: отрезки трассы между аппаратами и чем закреплены их концы."""
    if route is None:
        return {}
    return {"move": route.key, "manual": route.manual,
            "secs": [{"n": s.n, "pts": s.points, "manual": s.manual,
                      "ends": [{"kind": e.kind, "key": e.key, "axis": e.axis} for e in (s.a, s.b)]}
                     for s in route.sections]}


def _taps(plan: Plan, pipes: list[Pipe]) -> list[dict]:
    """Подводка к баку с краном, опломбированным в открытом положении (СП 510.1325800, п. 8.6.5)."""
    out = []
    for key, way in plan.taps.items():
        code = next((p.run.code for p in pipes if p.run.module == key.split(".")[0] and p.run.code not in ("Т1", "Т2")
                     and any(i.block == "ITP_NASOS" for i in p.run.inserts)), "")
        a, b = way.xyz[-2], way.xyz[-1]
        mid = tuple(round((a[k] + b[k]) / 2, 3) for k in range(3))
        out.append({"id": None, "key": key, "code": code, "dn": TANK_DN, "od": PIPE_OD[TANK_DN][0], "iso": 0,
                    "pts": way.xyz, "spare": False, "tank": key, "len": way.length, **_moves(way),
                    "fit": [{"key": key, "name": "Кран перед баком, пломба в открытом положении", "kind": "el",
                             "block": "ITP_KRAN_SHAR", "dn": TANK_DN, "at": mid, "axis": 2, "od": PIPE_OD[TANK_DN][0],
                             "len": 0.1, "cat": False, "tight": False}]})
    return out
