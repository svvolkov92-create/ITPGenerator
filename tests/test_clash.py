"""Коллизии и обслуживание: трубы не проходят друг сквозь друга и сквозь оборудование, ручки обращены к проходу."""
import math
from itertools import pairwise

import pytest
from conftest import EXAMPLES, ROOT, load_model

from generators.dxf import clash, service
from generators.dxf.assemble import build_sheet
from generators.dxf.checks import run_checks
from generators.dxf.clash import Solid, Tube, hits

ROOMS = ({"l": 8, "b": 5, "h": 2.7}, {"l": 9, "b": 6, "h": 3}, {"l": 7, "b": 6, "h": 3.2}, {"l": 10, "b": 5, "h": 2.7})


# ---------------------------------------------------------------------- проверка
def test_crossing_and_near_miss():
    a = Tube(1, [(0, 0, 1), (2, 0, 1)], 0.05)
    assert len(hits([a, Tube(2, [(1, -1, 1), (1, 1, 1)], 0.05)])) == 1
    assert not hits([a, Tube(2, [(1, -1, 1.11), (1, 1, 1.11)], 0.05)])
    assert hits([a, Tube(2, [(1, -1, 1.09), (1, 1, 1.09)], 0.05)])


def test_joint_is_allowed_only_where_pipes_meet():
    host = Tube(1, [(0, 0, 1), (4, 0, 1)], 0.05, {2: [(1, 0, 1)]})
    tee = Tube(2, [(1, 0, 1), (1, 2, 1)], 0.05, {1: [(1, 0, 1)]})
    assert not hits([host, tee])
    back = Tube(2, [(1, 0, 1), (1, 1, 1), (3, 1, 1), (3, -1, 1)], 0.05, {1: [(1, 0, 1)]})
    assert [round(h.at[0]) for h in hits([host, back])] == [3]
    along = Tube(2, [(1, 0, 1), (3, 0, 1), (3, 2, 1)], 0.05, {1: [(1, 0, 1)]})           # легла поверх трубы
    assert hits([host, along])


def test_equipment_lets_in_only_its_own_end():
    box = Solid("hx", "ТО", ((2, 0, 0), (3, 1, 1)))
    assert hits([Tube(1, [(0, 0.5, 0.5), (4, 0.5, 0.5)], 0.05)], [box])
    assert not hits([Tube(1, [(0, 0.5, 0.5), (2, 0.5, 0.5)], 0.05, {}, frozenset(), frozenset({"hx"}))], [box])
    assert not hits([Tube(1, [(0, 0.5, 0.5), (4, 0.5, 0.5)], 0.05, {}, frozenset({"hx"}))], [box])


# ---------------------------------------------------------------------- трассировка
@pytest.fixture(scope="module", params=[(e, r) for e in EXAMPLES for r in ROOMS],
                ids=lambda p: f"{p[0].stem}-{p[1]['l']}x{p[1]['b']}")
def sheet(request):
    path, room = request.param
    return build_sheet(load_model(path, room=room), ROOT)


def test_pipes_do_not_cross(sheet):
    """Не больше одной коллизии даже в тесном помещении — и та названа в предупреждениях."""
    assert len(sheet.scene["clash"]) <= 1, [c["text"] for c in sheet.scene["clash"]]
    check = next(c for c in run_checks(sheet).checks if "не пересекаются между собой" in c["check"])
    assert check["ok"] and check["warnings"] == [c["text"] for c in sheet.scene["clash"]]


def test_drawn_scene_has_no_other_clashes(sheet):
    """То же, но по нарисованным трубам и без подсказок трассировщика: соединением считается только общий конец."""
    tubes = [(n, t) for n, t in enumerate(sheet.scene["tubes"]) if not t["spare"]]
    known = {frozenset((c["run"],)) for c in sheet.scene["clash"]}
    found = hits([Tube(n, [tuple(p) for p in t["pts"]], t["od"] / 2000) for n, t in tubes])
    by = dict(tubes)
    for h in found:
        a, b = by[h.a], by[h.b]
        joint = any(math.dist(h.at, e) < clash.JOINT * (a["od"] + b["od"]) / 2000 + 0.15
                    for t in (a, b) for e in (t["pts"][0], t["pts"][-1]))
        assert joint or any(x["id"] in k for x in (a, b) for k in known), (a["key"], b["key"], h.at)


def test_pump_pipe_follows_the_pump_axis(sheet):
    for it in sheet.plan.items:
        if it.kind != "pump" or it.x is None:
            continue
        x0, y0, x1, y1 = it.rect
        for t in sheet.scene["tubes"]:
            for a, b in pairwise(t["pts"]):
                mid = [(p + q) / 2 for p, q in zip(a, b, strict=True)]
                if x0 < mid[0] < x1 and y0 < mid[1] < y1 and a[2] == b[2] and mid[2] < it.h:
                    assert (a[0] == b[0]) == it.rot, (it.key, t["key"])


# ---------------------------------------------------------------------- обслуживание
def test_handles_face_free_side(sheet):
    n = 0
    for t in sheet.scene["tubes"]:
        for x in t["fit"]:
            assert sorted(map(abs, x["up"])) == [0, 0, 1] and sorted(map(abs, x["look"])) == [0, 0, 1]
            assert not x["up"][x["axis"]] and not x["look"][x["axis"]]                   # не вдоль трубы
            assert x["look"][2] == 0
            n += 1
    assert n and len(sheet.scene["serve"]) <= 8, [s["text"] for s in sheet.scene["serve"]]
    assert all(sum(map(abs, i["look"])) == 1 for i in sheet.scene["items"])


class Room:
    l, b, h = 4, 4, 3          # noqa: E741


def test_side_avoids_walls_and_equipment():
    around = service.place(Room, [((0, 0, 0), (4, 0.1, 3)), ((2, 1.5, 0), (3, 2.5, 2))], [])
    assert service.side((1, 0.3, 1), 0.05, around, service.SIDES[2:]) == ((0, 1, 0), True)        # от стены
    assert service.side((1.9, 2, 1), 0.05, around, service.SIDES[:2]) == ((-1, 0, 0), True)       # от аппарата


def test_high_valve_turns_to_the_person_and_low_one_up():
    around = service.place(Room, [], [])
    assert service.aim((2, 2, 1), 0, 0.2, 0.05, "ITP_KRAN_SHAR", around, 1).up == service.UP
    high = service.aim((2, 2, 1.8), 0, 0.2, 0.05, "ITP_KRAN_SHAR", around, 1)
    assert high.up == high.look and high.reach and not high.high
    assert service.aim((2, 2, 2.4), 0, 0.2, 0.05, "ITP_KRAN_SHAR", around, 1).high


def test_handle_does_not_hit_a_pipe():
    around = service.place(Room, [], [(7, [(0, 2, 1.15), (4, 2, 1.15)], 0.05)])          # труба прямо над краном
    assert service.aim((2, 2, 1), 0, 0.2, 0.03, "ITP_KRAN_SHAR", around, 1).up != service.UP
