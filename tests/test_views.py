"""Арматура в натуральную длину, опоры, зоны обслуживания, разрезы и аксонометрия."""
import math
from itertools import pairwise

import pytest
from conftest import EXAMPLES, ROOT, load_model

from generators.dxf import armature, scene3d, views
from generators.dxf.assemble import build_sheet
from generators.dxf.piping import El

ROOM = {"l": 10, "b": 6, "h": 3}


@pytest.fixture(scope="module", params=EXAMPLES, ids=lambda p: p.stem)
def sheet(request):
    m = load_model(request.param, room=ROOM)
    m.scheme.album = True
    return build_sheet(m, ROOT)


@pytest.fixture(scope="module")
def scene(sheet):
    return scene3d.scene(sheet.plan, sheet.pipes, ROOT, sheet.model.equipment)


def _el(block="ITP_KRAN_SHAR", dn=50, kind="el"):
    return El("Элемент", "C1.x", kind, dn, block=block)


# ---------------------------------------------------------------------- длины и расстановка
def test_length_from_chosen_model_or_typical():
    assert armature.length(ROOT, _el(), "RJIP Premium FF DN 50")[1] in (True, False)
    assert armature.length(ROOT, _el(), "LD КШ.Ц.Ф.050.040.Н/П.02") == (0.18, True)
    assert armature.length(ROOT, _el(), "") == (0.18, False)
    assert armature.length(ROOT, _el("ITP_KLAPAN_REG_M", 50, "valve"), "") == (0.23, False)


def test_fittings_go_where_they_can_be_reached():
    """Под потолком место есть, но кран ставится на стояк — на удобную высоту."""
    out = armature.fill([(0, 0, 0.1), (0, 0, 2.5), (6, 0, 2.5)], [(_el(), 0.2, True)] * 2)
    assert all(x.axis == 2 and 0.3 <= x.at[2] <= 1.7 for x in out.fits)


def test_fittings_spread_evenly_when_they_fit():
    way = [(0, 0, 0.5), (0, 0, 1.5), (4, 0, 1.5)]
    out = armature.fill(way, [(_el(), 0.2, True)] * 3)
    assert out.need == 0 and [x.at for x in out.fits] == [(0.95, 0, 1.5), (2.0, 0, 1.5), (3.05, 0, 1.5)]


def test_fittings_next_to_pump_and_overflow():
    way = [(0, 0, 0.3), (0.5, 0, 0.3), (0.5, 0, 1.3)]
    out = armature.fill(way, [(_el(), 0.2, True), (_el(), 0.2, True), (_el(), 0.2, True)], "start")
    assert [x.axis for x in out.fits] == [0, 2, 2] and out.need == 0        # второй не вошёл на 0,5 м — пошёл на стояк
    back = armature.fill(way, [(_el(), 0.3, True)] * 5, "end")
    assert back.need > 0 and sum(x.tight for x in back.fits) == round(back.need / 0.35)
    assert back.fits[-1].at[2] > back.fits[-2].at[2]                         # порядок по ходу воды сохранён


def test_fittings_do_not_overlap(scene):
    for t in scene["tubes"]:
        fits = [f for f in t["fit"] if not f["tight"]]
        for a, b in pairwise(fits):
            if a["axis"] == b["axis"] and math.dist(a["at"], b["at"]) == pytest.approx(
                    abs(a["at"][a["axis"]] - b["at"][a["axis"]]), abs=1e-6) and not t["spare"]:
                assert math.dist(a["at"], b["at"]) >= (a["len"] + b["len"]) / 2 - 0.01, t["key"]


def test_fittings_lie_on_their_pipe(scene):
    for t in scene["tubes"]:
        for f in t["fit"]:
            d = min(sum(max(min(a[k], b[k]) - f["at"][k], f["at"][k] - max(a[k], b[k]), 0) for k in range(3))
                    for a, b in pairwise(t["pts"]))
            assert d < 0.011, (t["key"], f["name"])


# ---------------------------------------------------------------------- опоры, баки, проходы
def test_support_spacing_and_kind(sheet):
    frames = [i.rect for i in sheet.plan.items if i.kind in ("inlet", "makeup") and i.x is not None]
    total = 0
    for p in sheet.pipes.pipes:
        if len(p.xyz) < 2 or not p.dn:
            continue
        got = armature.supports(p, p.xyz, sheet.plan.room, [])
        span = armature.SPAN[p.dn][1 if p.iso else 0]
        for a, b in pairwise(p.xyz):
            size = math.dist(a, b)
            if a[2] == b[2] and size >= armature.MIN_LEG:
                on = [s for s in got if s.at[2] == a[2] and abs(math.dist(a, s.at) + math.dist(s.at, b) - size) < 0.01]
                assert len(on) >= size / span - 1e-6, p.key                 # СП 73.13330.2016, табл. 2
        assert all(s.kind == "hang" for s in got if s.at[2] >= 2)
        assert all(s.kind in ("wall", "floor") for s in got if s.at[2] < armature.POST_Z)
        assert all(s.load > 0 and not s.tight for s in got)
        total += len(armature.supports(p, p.xyz, sheet.plan.room, frames))
    assert total


def test_supports_hang_and_stay_clear(sheet, scene):
    """Под потолком — подвесы; тяги и стойки не проходят сквозь трубы и оборудование."""
    high = [s for s in scene["supports"] if s["at"][2] >= armature.HANG_Z]
    assert sum(s["kind"] in ("hang", "yoke") for s in high) >= 0.9 * len(high)
    assert len(scene["loose"]) <= 4
    h, tubes = sheet.plan.room.h, [(t["pts"], t["od"] / 2000) for t in scene["tubes"]]
    for s in scene["supports"]:
        x, y, z = s["at"]
        if s["tight"] or s["kind"] not in ("hang", "floor"):
            continue
        lo, hi = (z + s["od"] / 2000, h) if s["kind"] == "hang" else (0, z - s["od"] / 2000)
        for pts, r in tubes:
            for a, b in pairwise(pts):
                d = math.hypot(*(max(min(a[k], b[k]) - c, c - max(a[k], b[k]), 0) for k, c in enumerate((x, y))))
                hit = d < r and max(a[2], b[2]) + r > lo and min(a[2], b[2]) - r < hi
                held = abs(a[2] - z) < 0.011 and a[2] == b[2] and d < 0.011           # отрезок, который она держит
                assert not hit or held, (s, a, b)


def test_tanks_are_piped(sheet, scene):
    # у бака установки своей подводки нет: он соединён с её блоком
    tanks = {i.key: i for i in sheet.plan.items if i.kind in ("tank", "upd") and i.x is not None
             and not i.key.split("#")[0].endswith(".upd_tank")}
    tubes = {t["tank"]: t for t in scene["tubes"] if t.get("tank")}
    assert set(tubes) == {k for k, i in tanks.items() if i.h + 0.2 <= 2.5}
    for k, t in tubes.items():
        end = t["pts"][-1]
        x0, y0, x1, y1 = tanks[k].rect
        assert end[2] == pytest.approx(tanks[k].h, abs=0.01) and x0 < end[0] < x1 and y0 < end[1] < y1
        assert t["fit"][0]["block"] == "ITP_KRAN_SHAR"                       # п. 8.6.5
        assert t["code"] == next(c.pipes[1] for c in sheet.model.circuits if c.id == k.split(".")[0])


def test_pipes_keep_out_of_passages(scene):
    assert len(scene["low"]) <= 4, [x["text"] for x in scene["low"]]


def test_low_pipe_in_a_passage_is_reported(sheet):
    z = sheet.plan.zones[0]
    p = next(p for p in sheet.pipes.pipes if p.dn and p.run.module != "INLET")
    y = (z.rect[1] + z.rect[3]) / 2
    way = [(z.rect[0] - 3, y, 1.5), (z.rect[2] + 3, y, 1.5)]
    x0, y0, x1, y1 = next(i.rect for i in sheet.plan.items if i.key == z.key)
    if not any(x0 <= q[0] <= x1 and y0 <= q[1] <= y1 for q in way):
        found = armature.crossing(sheet.plan, [(p, way)])
        assert any(x["key"] == z.key and "нужно не ниже 2 м" in x["text"] for x in found)


# ---------------------------------------------------------------------- виды
def test_level_text():
    assert [views.level(z) for z in (0, 2.4, -0.15)] == ["0,000", "+2,400", "−0,150"]


@pytest.mark.parametrize("axis, sign", [(1, 1), (1, -1), (0, 1), (0, -1)])
def test_section_is_not_mirrored(axis, sign):
    """Глаза, право и верх образуют правую тройку: вид нельзя получить только в зеркале."""
    room = type("R", (), {"l": 10, "b": 6, "h": 3})
    c = views.Cut("1", axis, 3, sign)
    x = [c.flat(p, room)[0] for p in ((0, 0, 0), (1, 0, 0), (0, 1, 0))]
    right = (x[1] - x[0], x[2] - x[0], 0)
    look = (0, sign, 0) if axis else (sign, 0, 0)
    up = (right[1] * look[2] - right[2] * look[1], right[2] * look[0] - right[0] * look[2],
          right[0] * look[1] - right[1] * look[0])
    assert up == (0, 0, 1)


def test_hidden_part_of_a_line():
    s = views.Seg((0, 0), (10, 0), 5, 5, {}, None, [(0.2, 0.5), (0.4, 0.6)])
    assert s.shown() == [(0.0, 0.2), (0.6, 1.0)]


def test_far_pipe_breaks_at_crossing():
    a = views.Seg((0, 5), (10, 5), 1, 1, {"n": 1}, None)
    b = views.Seg((5, 0), (5, 10), 2, 2, {"n": 2}, None)
    views._hide_crossed([a, b])
    assert not a.cuts and b.cuts == [(pytest.approx(0.5 - 0.12), pytest.approx(0.5 + 0.12))]


def test_section_planes_do_not_cut_equipment(sheet):
    cs = views.cuts(sheet.plan)
    assert [c.name for c in cs] == [str(n) for n in range(1, len(cs) + 1)] and len(cs) >= 2
    for c in cs:
        hit = [i.key for i in sheet.plan.items if i.x is not None and i.rect[c.axis] < c.at < i.rect[c.axis + 2]]
        assert len(hit) <= (0 if c.axis else 3), (c, hit)


def test_view_sheets_inside_frame_and_labelled(sheet):
    pages = {p.title: p for p in sheet.pages}
    cut = next(p for t, p in pages.items() if t.startswith("Разрезы"))
    ax = pages["Схема трубопроводов в аксонометрии"]
    for p in (cut, ax):
        inner = p.fmt.inner.grow(0.5)
        for q in p.d.polys:
            if q.kind == "plan":
                assert all(inner.x0 <= x <= inner.x1 and inner.y0 <= y <= inner.y1 for x, y in q.points), p.title
    texts = [t.text for t in cut.d.texts]
    assert "0,000" in texts and "+3,000" in texts and "1-1" in texts
    assert any("DN" in t and "; +" in t for t in (t.text for t in ax.d.texts))


def test_labels_do_not_overlap(sheet):
    for p in sheet.pages[-2:]:
        rs = [t.rect() for t in p.d.texts if t.meta.get("kind") == "plan" and " DN " in t.text]
        assert rs and not [1 for i, a in enumerate(rs) for b in rs[i + 1:] if a.overlaps(b, 0.05)]
