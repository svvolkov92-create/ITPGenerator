"""Перенос труб инженером: трасса остаётся там, куда её поставили, концы подтягиваются, соседи обходят."""
import math
from itertools import pairwise

import pytest
from conftest import EXAMPLES, ROOT, load_model
from pydantic import ValidationError

from generators.dxf import routing, scene3d
from generators.dxf.assemble import build_sheet

ROOM = {"l": 8, "b": 5, "h": 2.7}
MAIN = ROOT / "examples" / "example_2circ_gvs2.json"


def build(path=MAIN, **room):
    s = build_sheet(load_model(path, room=ROOM | room), ROOT)
    return s, scene3d.scene(s.plan, s.pipes)


def tubes(scene: dict) -> dict:
    return {t["move"]: t for t in scene["tubes"] if t.get("move")}


def straight(pts) -> bool:
    return all(sum(abs(a[k] - b[k]) > 1e-6 for k in range(3)) == 1 for a, b in pairwise(pts))


@pytest.fixture(scope="module")
def auto():
    return build()


# ---------------------------------------------------------------------- ломаная
def test_refit_keeps_way_between_same_ends():
    way = [(0, 0, 1), (2, 0, 1), (2, 3, 1), (5, 3, 1)]
    assert routing.refit(way, way[0], way[-1]) == way


def test_refit_follows_moved_ends():
    way = [(0, 0, 1), (2, 0, 1), (2, 3, 1), (5, 3, 1)]
    got = routing.refit(way, (0, 0.5, 1), (5, 2.5, 1.5))
    assert got[0] == (0, 0.5, 1) and got[-1] == (5, 2.5, 1.5) and straight(got)
    assert any(a[0] == b[0] == 2 and a[1] != b[1] for a, b in pairwise(got))         # средний отрезок на месте


def test_refit_straightens_slanted_input():
    assert straight(routing.refit([(0, 0, 1), (2, 3, 2)], (0, 0, 1), (2, 3, 2)))


# ---------------------------------------------------------------------- перенос
@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
def test_sections_cover_the_pipe(path):
    s, sc = build(path)
    for p in s.pipes.pipes:
        if p.xyz:
            secs = s.plan.routes[p.run.id].sections
            on = [q for x in secs for q in x.points]
            assert all(any(math.dist(q, w) < 0.011 for w in on) or q in (p.xyz[0], p.xyz[-1]) for q in p.xyz), p.key
            assert not any(x.manual for x in secs)
    assert not sc["clash"]


def test_moved_pipe_stays_where_it_was_put(auto):
    _, sc = auto
    n = 0
    for key, t in tubes(sc).items():
        sec = t["secs"][0]
        way = [list(p) for p in sec["pts"]]
        k = next((i for i in range(1, len(way) - 2) if way[i][2] == way[i + 1][2] > 1.5), None)
        if k is None or key.startswith("tank") or t["secs"][0]["ends"][0]["kind"] == "tap":
            continue
        ax = 1 if way[k][0] != way[k + 1][0] else 0
        d = 0.2 if way[k][ax] + 0.2 < (8, 5)[ax] - 0.1 else -0.2
        u, v = list(way[k]), list(way[k + 1])
        u[ax] += d
        v[ax] += d
        s2, sc2 = build(pipes={key: {"0": [*way[:k + 1], u, v, *way[k + 1:]]}})
        got = tubes(sc2)[key]
        assert got["manual"] and straight(got["pts"])
        assert any(all(min(a[i], b[i]) - 0.011 <= min(u[i], v[i]) and max(u[i], v[i]) <= max(a[i], b[i]) + 0.011
                       for i in range(3)) for a, b in pairwise(got["pts"])), key
        pipe = next(p for p in s2.pipes.pipes if p.run.id == got["id"])
        assert pipe.src == "plan" and pipe.length == pytest.approx(
            sum(math.dist(a, b) for a, b in pairwise(pipe.xyz)), abs=0.02)                 # длина ушла в гидравлику
        n += 1
    assert n >= 4


def test_moved_tee_takes_its_pipes_along(auto):
    s, sc = auto
    end = next(e for t in tubes(sc).values() for x in t["secs"] for e in x["ends"] if e["kind"] == "tee")
    node = next(n for n, k in ((n, k) for t in s.plan.routes.values() for n, k in
                               ((t.sections[0].points[0], t.sections[0].a.key),
                                (t.sections[-1].points[-1], t.sections[-1].b.key))) if k == end["key"])
    to = (round(node[0] + 0.3, 2), round(node[1] - 0.2, 2), node[2])
    s2, _ = build(nodes={end["key"]: to})
    at = [p for r in s2.plan.routes.values() for p, e in ((r.sections[0].points[0], r.sections[0].a),
                                                          (r.sections[-1].points[-1], r.sections[-1].b))
          if e.key == end["key"]]
    assert len(at) >= 3 and all(math.dist(p, to) < 0.011 for p in at)


def test_exit_moves_along_the_wall(auto):
    _, sc = auto
    t = next(t for t in tubes(sc).values() if any(e["kind"] == "exit" for e in t["secs"][-1]["ends"]))
    e = t["secs"][-1]["ends"][1]
    x, y, z = t["pts"][-1]
    to = (round(x + 0.4, 2), y, z - 0.3) if y in (0, 5) else (x, round(y + 0.4, 2), z - 0.3)
    got = tubes(build(nodes={e["key"]: to})[1])[t["move"]]["pts"][-1]
    assert got == pytest.approx(to, abs=0.011)


def test_pinned_pipe_follows_moved_equipment(auto):
    """Закреплённая труба не отрывается от теплообменника, который переставили."""
    s, sc = auto
    items = {i.key: {"x": i.x, "y": i.y, "rot": i.rot} for i in s.plan.items if i.x is not None}
    items["C1.hx"]["x"] += 0.25
    pins = {k: {str(x["n"]): x["pts"] for x in t["secs"] if len(x["pts"]) > 1} for k, t in tubes(sc).items()}
    s2, sc2 = build(items=items, pipes=pins)
    hx = next(i for i in s2.plan.items if i.key == "C1.hx").rect
    mine = [t for k, t in tubes(sc2).items() if "C1.hx#1" in k]
    assert len(mine) == 4
    for t in mine:
        assert straight(t["pts"])
        assert any(hx[0] - 0.01 <= p[0] <= hx[2] + 0.01 and hx[1] - 0.01 <= p[1] <= hx[3] + 0.01
                   for p in (t["pts"][0], t["pts"][-1]))


def test_pipe_through_equipment_is_reported(auto):
    s, sc = auto
    hx = next(i for i in s.plan.items if i.key == "C2.hx").rect
    t = tubes(sc)["Т1|INLET.Т1|C1.Т1+MAINS.Т1"]
    a, b = t["secs"][-1]["pts"][0], t["secs"][-1]["pts"][-1]
    x, y = (hx[0] + hx[2]) / 2, (hx[1] + hx[3]) / 2
    way = [a, (a[0], a[1], 0.4), (a[0], y, 0.4), (x, y, 0.4), (x, b[1], 0.4), (b[0], b[1], 0.4), b]
    got = build(pipes={t["move"]: {str(t["secs"][-1]["n"]): way}})[1]["clash"]
    assert any("задевает «ТО C2" in c["text"] for c in got)


def test_room_can_shrink_under_moved_pipes(auto):
    pins = {k: {str(x["n"]): x["pts"] for x in t["secs"] if len(x["pts"]) > 1} for k, t in tubes(auto[1]).items()}
    s, _ = build(l=6, h=2.4, pipes=pins)
    for p in s.pipes.pipes:
        for x, y, z in p.xyz:
            assert -1e-6 <= x <= 6 + 1e-6 and -1e-6 <= y <= 5 + 1e-6 and 0 < z <= 2.4


def test_unknown_names_are_ignored_and_garbage_refused(auto):
    far = {"нет такой трубы": {"0": [(0, 0, 1), (1, 0, 1)]}}
    assert tubes(build(pipes=far)[1])["Т1|INLET.Т1|C1.Т1+MAINS.Т1"]["pts"] == \
        tubes(auto[1])["Т1|INLET.Т1|C1.Т1+MAINS.Т1"]["pts"]
    for bad in ([(0, 0, 1)], [(0, 0, 1), (float("nan"), 0, 1)], [(0, 0, 1), (1e9, 0, 1)]):
        with pytest.raises(ValidationError):
            load_model(MAIN, room=ROOM | {"pipes": {"Т1": {"0": bad}}})
