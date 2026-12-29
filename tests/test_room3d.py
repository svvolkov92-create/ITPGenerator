"""3D-вид помещения: габариты из каталогов, трассы с отметками, сцена для экрана."""
import json
import math
from itertools import combinations, pairwise

import pytest
from conftest import EXAMPLES, ROOT, load_model

from generators.dxf import gabarits, scene3d, tasks
from generators.dxf.assemble import build_sheet

ROOM = {"l": 8, "b": 5, "h": 2.7}


@pytest.fixture(scope="module", params=EXAMPLES, ids=lambda p: p.stem)
def sheet(request):
    return build_sheet(load_model(request.param, room=ROOM), ROOT)


def _sheet(equipment: dict):
    m = load_model(ROOT / "examples" / "example_2circ_gvs2_nodata.json", room=ROOM)
    m.equipment.update(equipment)
    return build_sheet(m, ROOT)


def _item(s, key: str):
    return next(i for i in s.plan.items if i.key == key)


# ---------------------------------------------------------------------- габариты
def test_exchanger_frame_follows_plate_count():
    short = _item(_sheet({"C1.hx": {"MARKA": "НН№14", "PREDV": "30"}}), "C1.hx")
    long = _item(_sheet({"C1.hx": {"MARKA": "НН№14", "PREDV": "60"}}), "C1.hx")
    assert (short.l, short.b, short.h) == (0.393, 0.306, 0.904)
    assert (long.l, long.mass) == (0.593, 178)
    assert short.src == "cat" and short.gab.exact


def test_plates_beyond_frames_are_not_invented():
    it = _item(_sheet({"C1.hx": {"MARKA": "НН№14", "PREDV": "900"}}), "C1.hx")
    assert it.src == "pre" and it.gab is None


def test_picked_pump_takes_catalog_size():
    s = _sheet({"C1.pump": {"MARKA": "RV 50-240/2"}})
    it = _item(s, "C1.pump")
    assert (it.l, it.h, it.count) == (0.34, 0.558, 2)
    assert it.b == pytest.approx(2 * it.one + 0.2)


def test_own_size_is_more_important_than_catalog():
    it = _item(_sheet({"C1.pump": {"MARKA": "RV 50-240/2", "GAB": "500×400×900"}}), "C1.pump")
    assert it.src == "pick" and (it.l, it.h) == (0.5, 0.9)


def test_unknown_model_keeps_assumption():
    assert _item(_sheet({"C1.pump": {"MARKA": "Насос без каталога"}}), "C1.pump").src == "pre"


def test_catalog_dimensions_are_sane():
    pumps = json.loads((ROOT / "library" / "pumps.json").read_text(encoding="utf-8"))
    for s in pumps["series"]:
        for m in s["models"]:
            if "dim" in m:
                ln, b, h = m["dim"]
                assert 100 < ln < 1300 and 80 < b < 900 and 100 < h < 2200, m["model"]
                assert m["axis"] < h
                assert ln >= m.get("len", 0) or s["series"] == "TD", m["model"]
    hx = json.loads((ROOT / "library" / "ridan_nn.json").read_text(encoding="utf-8"))
    for m in hx["models"]:
        for col in range(3):
            vals = [r[col] for r in m.get("frames", [])]
            assert vals == sorted(vals), m["model"]
    for t in gabarits.load_tanks(ROOT):
        vols = [m["v"] for m in t["models"]]
        assert vols == sorted(vols)


def test_task_for_builders_counts_both_pumps():
    s = _sheet({"C1.pump": {"MARKA": "RV 50-240/2"}})
    one = _item(s, "C1.pump").mass
    rows = next(t for t in tasks.build(s, ["ar"])["ar"].tables if t.title == "Оборудование").rows
    assert float(dict(rows)["C1.pump"][2].replace(",", ".")) == pytest.approx(2 * one, abs=0.6)


# ---------------------------------------------------------------------- трассы
def test_every_pipe_goes_along_axes_inside_room(sheet):
    r = sheet.plan.room
    ways = [p for p in sheet.pipes.pipes if p.xyz]
    assert ways
    for p in ways:
        assert p.length == pytest.approx(max(0.3, sum(math.dist(a, b) for a, b in pairwise(p.xyz))), abs=0.02)
        for a, b in pairwise(p.xyz):
            assert sum(abs(a[k] - b[k]) > 1e-6 for k in range(3)) == 1, p.key
        for x, y, z in p.xyz:
            assert -1e-6 <= x <= r.l + 1e-6 and -1e-6 <= y <= r.b + 1e-6 and 0 < z <= r.h, p.key


def test_neighbour_runs_meet_at_the_same_height(sheet):
    """Участки одной трубы стыкуются в точке, а не на разных отметках."""
    ends: dict = {}
    for p in sheet.pipes.pipes:
        if p.xyz and p.run.kind == 0:
            for n, at in ((p.run.a, p.xyz[0]), (p.run.b, p.xyz[-1])):
                ends.setdefault(n, []).append(at)
    joints = [v for v in ends.values() if len(v) > 1]
    if not joints:                          # один контур без ГВС: труба идёт от ввода к нему без ответвлений
        assert len(sheet.hydro.circ) + len(sheet.hydro.zones) == 1
    for v in joints:
        assert max(math.dist(v[0], q) for q in v) < 0.02


def test_pipes_do_not_run_through_each_other(sheet):
    """Чужие трубы не пересекаются; узел подпитки — одно изделие, внутри него трубы не разводятся."""
    mu = _item(sheet, "MU").rect if any(i.key == "MU" for i in sheet.plan.items) else (0, 0, 0, 0)
    bad = 0
    pipes = [p for p in sheet.pipes.pipes if p.xyz]
    for p, q in combinations(pipes, 2):
        if "MU" in p.run.modules and "MU" in q.run.modules:
            continue
        if 2 in (p.run.kind, q.run.kind) and (p.run.code, p.run.module) == (q.run.code, q.run.module):
            continue                                          # ветвь резерва сходится со своей же трубой
        ends = [p.xyz[0], p.xyz[-1], q.xyz[0], q.xyz[-1]]
        for a, b in pairwise(p.xyz):
            for c, d in pairwise(q.xyz):
                gap = [max(min(c[k], d[k]) - max(a[k], b[k]), min(a[k], b[k]) - max(c[k], d[k]), 0) for k in range(3)]
                at = [min(max(min(a[k], b[k]), min(c[k], d[k])), max(a[k], b[k])) for k in range(3)]
                inside = mu[0] - 0.3 < at[0] < mu[2] + 0.3 and mu[1] - 0.3 < at[1] < mu[3] + 0.3
                if math.hypot(*gap) < (p.od + q.od) / 2000 and not inside and min(math.dist(at, e) for e in ends) > 0.4:
                    bad += 1
    assert bad <= 1


# ---------------------------------------------------------------------- сцена
def test_scene_is_complete(sheet):
    sc = scene3d.scene(sheet.plan, sheet.pipes)
    json.dumps(sc)
    assert [i["key"] for i in sc["items"]] == [i.key for i in sheet.plan.items if i.x is not None]
    own = [t for t in sc["tubes"] if not t["spare"] and not t.get("tank")]
    assert len(own) == len([p for p in sheet.pipes.pipes if p.xyz and p.dn])
    for t in sc["tubes"]:
        assert t["od"] > 0 and all(f["od"] > 0 for f in t["fit"])
    assert any(f["kind"] == "valve" for t in sc["tubes"] for f in t["fit"])


def test_no_room_no_scene():
    s = build_sheet(load_model(ROOT / "examples" / "example_1circ_gvs1.json"), ROOT)
    assert scene3d.scene(s.plan, s.pipes) is None
