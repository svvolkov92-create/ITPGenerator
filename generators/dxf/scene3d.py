"""Сцена 3D шага «Помещение»: предметы, трубы с отметками и арматура на них. Экран только рисует.

Размеры предметов — из roomplan.py (каталог, подбор или ввод), трассы — из routing.py. Места арматуры на трубе
условные: по ходу воды, поровну на самом длинном отрезке. Обвязка баков и щита не показана.
"""
from __future__ import annotations

import math
from itertools import pairwise
from typing import Any

from .calcparams import PIPE_ID
from .network import SPARE
from .piping import PIPE_OD, Pipe, Piping
from .roomplan import Item, Plan
from .routing import PLINTH, PORTS, front_end

PANEL_Z = 0.8                  # низ щита над полом, м (допущение)
FIT = 0.14                     # меньше этого между соседней арматурой не ставим, м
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


def _spots(way: list[tuple[float, float, float]], n: int) -> list[tuple[tuple[float, float, float], int]]:
    """n мест на самом длинном отрезке: точка и ось трубы (0 — X, 1 — Y, 2 — Z)."""
    a, b = max(pairwise(way), key=lambda s: math.dist(*s))
    n = min(n, int(math.dist(a, b) / FIT))
    axis = max(range(3), key=lambda k: abs(a[k] - b[k]))
    return [((round(a[0] + (b[0] - a[0]) * t, 3), round(a[1] + (b[1] - a[1]) * t, 3),
              round(a[2] + (b[2] - a[2]) * t, 3)), axis) for t in ((k + 1) / (n + 1) for k in range(n))]


def _inside(way: list[tuple[float, float, float]], it: Item) -> list[tuple[float, float, float]]:
    x0, y0, x1, y1 = it.rect
    cut = [p for p in pairwise(way) if all(x0 - 0.01 <= q[0] <= x1 + 0.01 and y0 - 0.01 <= q[1] <= y1 + 0.01
                                           for q in p) and p[0][2] == p[1][2]]
    return list(max(cut, key=lambda s: math.dist(*s))) if cut else []


def _fittings(p: Pipe, inlet: Item | None) -> list[dict]:
    out: list[dict] = []
    els = [e for e in p.els if e.kind in ("el", "valve", "rdd")]
    unit = _inside(p.xyz, inlet) if inlet else []
    for own, way in ((True, unit), (False, p.xyz)):
        part = [e for e in els if (bool(unit) and (e.key or "").startswith("INLET.")) == own]
        if not part or len(way) < 2:
            continue
        for e, (at, axis) in zip(part, _spots(way, len(part)), strict=False):
            out.append({"key": e.key, "name": e.name, "kind": e.kind, "block": e.block, "dn": e.dn, "at": at,
                        "axis": axis, "od": PIPE_OD[e.dn][0] if e.dn in PIPE_ID else p.od})
    return out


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


def scene(plan: Plan | None, piping: Piping | None) -> dict | None:
    if plan is None:
        return None
    pipes = piping.pipes if piping else []
    inlet = next((i for i in plan.items if i.kind == "inlet" and i.x is not None), None)
    tubes: list[dict[str, Any]] = [{"id": p.run.id, "key": p.key, "code": p.run.code, "dn": p.dn, "od": p.od,
                                    "iso": p.iso or 0, "pts": p.xyz, "spare": False, "fit": _fittings(p, inlet)}
                                   for p in pipes if len(p.xyz) > 1 and p.dn]
    return {"items": [_item(i, plan) for i in plan.items if i.x is not None], "tubes": [*tubes, *_spares(plan, pipes)],
            "ports": {k: [a, u] for k, (a, u, _) in PORTS.items()}}
