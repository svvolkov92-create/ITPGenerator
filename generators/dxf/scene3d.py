"""Сцена 3D шага «Помещение»: предметы, трубы с отметками и арматура на них. Экран только рисует.

Размеры предметов — из roomplan.py (каталог, подбор или ввод), трассы — из routing.py, арматура по каталожным длинам,
опоры и зоны обслуживания — из armature.py. Приборы, спускники, воздушники и сбросы клапанов не показаны.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from . import armature, service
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
            "front": front_end(it, plan.items, plan.room) if it.kind == "hx" else 0, "model": g.model if g else ""}


def _fits(done: armature.Placed, p: Pipe, spare: bool) -> list[dict]:
    return [{"key": x.el.key, "name": x.el.name, "kind": x.el.kind, "block": x.el.block, "dn": x.el.dn, "at": x.at,
             "axis": x.axis, "od": PIPE_OD[x.el.dn][0] if x.el.dn in PIPE_ID else p.od, "len": round(x.len, 3),
             "cat": x.cat, "tight": x.tight and not spare} for x in done.fits]


def _spares(plan: Plan, pipes: list[Pipe]) -> list[dict]:
    """Перемычки ко второму насосу группы: сам резервный участок на план не ложится."""
    by = {p.run.id: p for p in pipes}
    return [{"id": rid, "code": by[rid].run.code, "dn": by[rid].dn, "od": by[rid].od, "iso": by[rid].iso or 0,
             "pts": way, "spare": True, "fit": []} for rid, ways in plan.loops.items() if rid in by for way in ways]


def scene(plan: Plan | None, piping: Piping | None, root: Path | None = None,
          equipment: dict[str, dict[str, str]] | None = None) -> dict | None:
    if plan is None:
        return None
    root, eq = root or Path(__file__).parents[2], equipment or {}
    pipes = piping.pipes if piping else []
    shown = [p for p in pipes if len(p.xyz) > 1 and p.dn]
    tight: list[dict[str, Any]] = []
    frames = [i.rect for i in plan.items if i.kind in ("inlet", "makeup") and i.x is not None]
    meters: list[dict] = []
    ways: list[tuple[Pipe, Any, armature.Placed]] = []          # опоры ставятся, когда известны все трубы

    def tube(p: Pipe, way: list[tuple[float, float, float]], spare: bool = False) -> dict[str, Any]:
        done = armature.place(root, p, way, plan, eq)
        if done.need and not spare:             # перемычка ко второму насосу — условная, её длину не судим
            tight.append({"run": p.run.id, "need": round(done.need, 2),
                          "text": f"{p.run.code} DN {p.dn}, {p.run.start} → {p.run.end}: арматуре не хватает "
                                  f"{f(done.need, 2)} м прямой трубы"})
        ways.append((p, way, done))
        mine = [] if spare else armature.meters(root, p, way, done, eq)
        meters.extend(mine)
        return {"id": p.run.id, "key": p.key, "code": p.run.code, "dn": p.dn, "od": p.od, "iso": p.iso or 0,
                "pts": way, "spare": spare, "fit": _fits(done, p, spare),
                "sensors": [{"at": m[k], "kind": k, "axis": m["axis"], "of": m["key"]} for m in mine
                            for k in ("te", "pe")],
                **({} if spare else _moves(plan.routes.get(p.run.id)))}
    tubes = [tube(p, p.xyz) for p in shown]
    spare = {p.run.twin: p for p in pipes if p.run.kind == SPARE and p.run.twin is not None}
    for x in _spares(plan, pipes):
        twin = spare.get(x["id"])
        tubes.append(tube(twin, x["pts"], True) | {"id": x["id"]} if twin and twin.dn else x)
    shows = {q.run.id: i for i, q in spare.items()}                   # перемычка на экране — часть рабочей трубы
    taps = _taps(plan, pipes)
    st = armature.site(plan, [*((p.run.id, way, (p.od / 2 + (p.iso or 0)) / 1000) for p, way, _ in ways),
                              *((-n, t["pts"], t["od"] / 2000) for n, t in enumerate(taps, 1))],
                       [door_zone(plan.room, d) for d in plan.room.doors])
    around = service.place(plan.room, st.items, [*((p.run.id, way, p.od / 2000) for p, way, _ in ways),
                                                 *((-n, t["pts"], t["od"] / 2000) for n, t in enumerate(taps, 1))])
    hard = _serve(around, [*tubes, *taps], shows)
    held = [(p, s) for p, way, done in ways for s in armature.supports(p, way, plan.room, frames, st, done.fits)]
    hung = [(p, q, kg) for p, way, done in ways for q, kg in armature.lumps(p, way, frames, done.fits, root, eq)]
    for n, t in enumerate(taps, 1):                                   # подводка к баку: труба вне спецификации
        host = next((p for p in pipes if p.run.code == t["code"]), None)
        if host is not None:
            p = Pipe(host.run, t["move"], t["dn"], *PIPE_OD[t["dn"]])
            held += [(p, s) for s in armature.supports(p, t["pts"], plan.room, frames, st, own=-n)]
            hung += [(p, q, kg) for q, kg in armature.lumps(p, t["pts"], frames, [], root, eq)]
    for p, q, kg in hung:                                             # стояки и арматура — на ближайшую опору трубы
        near = [s for o, s in held if o is p] or [s for o, s in held if o.run.code == p.run.code]
        if near:
            min(near, key=lambda s: math.dist(s.at, q)).load += kg
    loose = {p.run.id: {"run": p.run.id, "text": f"{p.run.code} DN {p.dn}, {p.run.start} → {p.run.end}: опоре нет "
                        "свободного места, показана условно"} for p, s in held if s.tight}
    return {"items": [_item(i, plan) | {"look": _face(i, around)} for i in plan.items if i.x is not None],
            "tubes": [*tubes, *taps], "ports": {k: [a, u] for k, (a, u, _) in PORTS.items()},
            "supports": [{"at": s.at, "axis": s.axis, "kind": s.kind, "od": round(s.od), "pipe": p.od, "dn": p.dn,
                          "code": p.run.code, "load": round(s.load, 1), "tight": s.tight,
                          "run": shows.get(p.run.id, p.run.id)} for p, s in held],
            "zones": [{"key": z.key, "rect": z.rect} for z in plan.zones],
            "tight": tight, "loose": list(loose.values()),
            "clash": clash_list(plan, pipes), "serve": hard, "meters": meters, "straight": _straight(meters),
            "low": armature.crossing(plan, [(p, p.xyz) for p in shown])}


def _straight(meters: list[dict]) -> list[dict]:
    """Расходомеры, которым не хватает прямой трубы."""
    return [{"run": m["run"],
             "text": f"Расходомер {m['code']} DN {m['dn']}: прямые участки до и после {f(m['have'][0], 2)} и "
                     f"{f(m['have'][1], 2)} м, нужно {f(m['need'][0], 2)} и {f(m['need'][1], 2)} м и место под "
                     f"датчики — удлините узел ввода примерно на {f(max(m['short'], 0.05), 2)} м"}
            for m in meters if not m["ok"]]


def clash_list(plan: Plan, pipes: list[Pipe]) -> list[dict]:
    """Коллизии словами: что с чем пересекается и где."""
    by = {p.run.id: p for p in pipes}
    names = {i.key: i.name for i in plan.items} | {f"obstacle{n}": o.name for n, o in enumerate(plan.room.obstacles)}
    taps = list(plan.taps)

    def name(x: int | str) -> str:
        if isinstance(x, str):
            return f"«{names.get(x, x)}»"
        if x < 0:
            return f"подводка «{names.get(taps[-x - 1], '')}»"
        p = by[x]
        return f"{p.run.code} DN {p.dn} ({p.run.start} → {p.run.end})"
    return [{"run": a, "at": [round(v, 2) for v in at],
             "text": f"Пересечение: {name(a)} и {name(b)}, X {f(at[0], 2)}, Y {f(at[1], 2)}, отметка {f(at[2], 2)} м"}
            for a, b, at in plan.clashes]


def _face(it: Item, around: service.Place) -> list[float]:
    """Куда обращены шкалы, клеммная коробка и дверца: туда, откуда к предмету подходят."""
    x0, y0, x1, y1 = it.rect
    if it.kind == "tank":
        return list(service.side(((x0 + x1) / 2, (y0 + y1) / 2, it.h / 2), it.l / 2, around)[0])
    sides, half = (service.SIDES[:2], (x1 - x0) / 2) if it.rot else (service.SIDES[2:], (y1 - y0) / 2)
    return list(service.side(((x0 + x1) / 2, (y0 + y1) / 2, it.h / 2), half, around, sides)[0])


def _serve(around: service.Place, tubes: list[dict], shows: dict[int, int]) -> list[dict]:
    """Повернуть арматуру к месту обслуживания; вернуть то, к чему не подойти."""
    out: dict[tuple[Any, str], dict] = {}
    back = {v: k for k, v in shows.items()}
    for t in tubes:
        own = back.get(t["id"], t["id"]) if t["spare"] else t["id"]
        if t.get("tank"):
            own = -1 - [x["key"] for x in tubes if x.get("tank")].index(t["key"])
        for x in t["fit"]:
            kind = x["kind"] if x["kind"] in ("valve", "rdd") else x["block"]
            a = service.aim(x["at"], x["axis"], x["len"], x["od"] / 2000, kind, around, own)
            x.update(up=list(a.up), look=list(a.look))
            if t["spare"] or x["tight"] or kind not in service.HANDLED | {"valve", "rdd"} or (a.reach and not a.high):
                continue
            why = "негде встать" if not a.reach else "с пола не дотянуться" if x["at"][2] > 1 else "слишком низко"
            row = out.setdefault((t["key"], why), {"run": t["id"], "code": t["code"], "dn": t["dn"], "why": why,
                                                   "of": []})
            row["of"].append(f"{x['name'].split(' с ')[0].lower()} на {f(x['at'][2], 2)} м")
    return [{"run": r["run"], "text": f"Обслуживание: {r['code']} DN {r['dn']} — {r['why']}: {', '.join(r['of'][:4])}"
             + (f" и ещё {len(r['of']) - 4}" if len(r["of"]) > 4 else "")} for r in out.values()]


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
        name = f"Кран перед {'установкой' if key.endswith('.upd') else 'баком'}, пломба в открытом положении"
        out.append({"id": None, "key": key, "code": code, "dn": TANK_DN, "od": PIPE_OD[TANK_DN][0], "iso": 0,
                    "pts": way.xyz, "spare": False, "tank": key, "len": way.length, **_moves(way),
                    "fit": [{"key": key, "name": name, "kind": "el",
                             "block": "ITP_KRAN_SHAR", "dn": TANK_DN, "at": mid, "axis": 2, "od": PIPE_OD[TANK_DN][0],
                             "len": 0.1, "cat": False, "tight": False}]})
    return out
