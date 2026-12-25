"""Коллизии в помещении: трубы между собой, трубы и оборудование.

Проверка строгая: стенки труб не касаются нигде, кроме места, где трубы соединены, — тройника или врезки. У своего
аппарата трубе разрешён только концевой отрезок к патрубку. Одна и та же проверка ведёт трассировку (routing.py) и
показывает инженеру то, что осталось.
"""
from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass, field
from itertools import pairwise

import numpy as np

XYZ = tuple[float, float, float]
Box = tuple[XYZ, XYZ]
TOUCH = 0.002                  # касание стенок не считается пересечением, м
JOINT = 1.7                    # соединение труб — не дальше стольких сумм радиусов от точки врезки


@dataclass
class Tube:
    """Труба: ломаная, радиус стенки и места, где она соединена с другими: труба → точки."""
    id: int
    way: list[XYZ]
    r: float
    joints: dict[int, list[XYZ]] = field(default_factory=dict)
    own: frozenset[str] = frozenset()        # оборудование, через которое труба проходит
    ports: frozenset[str] = frozenset()      # аппараты, к патрубкам которых она подходит концом


@dataclass
class Solid:
    key: str
    name: str
    box: Box


@dataclass
class Hit:
    a: int                     # труба
    b: int | str               # другая труба или ключ предмета
    at: XYZ


def _legs(way: list[XYZ]) -> list[tuple[XYZ, XYZ]]:
    return [(a, b) for a, b in pairwise(way) if a != b]


def hits(tubes: Iterable[Tube], solids: Iterable[Solid] = (), only: set[int] | None = None) -> list[Hit]:
    """Все пересечения, по одному на пару; only — лишь те, где участвует труба из этого набора."""
    by = {t.id: t for t in tubes}
    segs = [(t, n, a, b) for t in by.values() for n, (a, b) in enumerate(_legs(t.way))]
    if not segs:
        return []
    ends = np.array([(a, b) for _, _, a, b in segs])
    lo, hi, r = ends.min(1), ends.max(1), np.array([t.r for t, *_ in segs])
    ids = np.array([t.id for t, *_ in segs])
    out: dict[tuple[int, int | str], Hit] = {}
    rows = range(len(segs)) if only is None else [i for i, s in enumerate(segs) if s[0].id in only]
    for i in rows:
        t = segs[i][0]
        gap = np.maximum(np.maximum(lo - hi[i], lo[i] - hi), 0.0)
        near = (np.sqrt((gap * gap).sum(1)) < r + t.r - TOUCH) & (ids != t.id)
        for j in np.flatnonzero(near).tolist():
            q = segs[j][0]
            key = (min(t.id, q.id), max(t.id, q.id))
            if key in out:
                continue
            c0, c1 = np.maximum(lo[i], lo[j]), np.minimum(hi[i], hi[j])
            apart = c0 > c1
            mid = (c0 + c1) / 2
            zone = [tuple(np.where(apart, mid, c).tolist()) for c in (c0, c1)]
            free = JOINT * (t.r + q.r) + 0.02
            if not any(all(math.dist(p, z) <= free for z in zone) for p in t.joints.get(q.id, [])):
                out[key] = Hit(t.id, q.id, zone[0])       # type: ignore[arg-type]
    for s in solids:
        x0, x1 = np.array(s.box[0]), np.array(s.box[1])
        over = (np.minimum(hi + r[:, None], x1) - np.maximum(lo - r[:, None], x0)).min(1) > 0.01
        for i in np.flatnonzero(over).tolist():
            t, n, a, b = segs[i]
            if (only is not None and t.id not in only) or s.key in t.own or (t.id, s.key) in out:
                continue
            if s.key in t.ports and n in (0, len(_legs(t.way)) - 1):
                continue
            at = tuple(np.clip((np.array(a) + np.array(b)) / 2, x0, x1).tolist())
            out[t.id, s.key] = Hit(t.id, s.key, at)       # type: ignore[arg-type]
    return list(out.values())
