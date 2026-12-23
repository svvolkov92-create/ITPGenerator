"""Оформление линий: линии связи с разрывом по ГОСТ 21.408-2013 и пересечения труб."""
import itertools

import pytest
from conftest import ROOT, load_model

from generators.dxf.assemble import build_sheet
from generators.dxf.checks import run_checks
from generators.dxf.crossings import redraw

TEMPLATE = {"example_1circ_gvs1": "IND_GVS1", "example_2circ_gvs2": "IND_GVS2M",
            "example_2zones_booster_itp": "IND_GVS2M"}


def sheet(ex="example_2circ_gvs2", **scheme):
    return build_sheet(load_model(ROOT / "examples" / f"{ex}.json", scheme={"template": TEMPLATE[ex], **scheme}), ROOT)


def drawing_errors(s):
    return [e for c in run_checks(s).checks if c["check"].split()[0] in
            ("Порты", "Нет", "Каждая", "Обозначения", "Трубопроводы") for e in c["errors"]]


@pytest.mark.parametrize("ex, rows", [*itertools.product(TEMPLATE, ["1", "2", "compact"])])
def test_numbers_match_devices(ex, rows):
    s = sheet(ex, rows=rows, signals="numbers")
    assert not drawing_errors(s) and not s.warnings
    devices = [i for i in s.d.inserts if i.meta.get("sig_to") and not i.meta["key"].startswith("AUTO.")]
    numbers = sorted(int(t.text) for t in s.d.texts if t.meta.get("kind") == "signal_no")
    assert numbers == sorted([*range(1, len(devices) + 1)] * 2)      # у прибора и у прямоугольника
    strip = sorted((t for t in s.d.texts if t.meta.get("kind") == "signal_no"), key=lambda t: t.pos[1])[:len(devices)]
    assert [int(t.text) for t in sorted(strip, key=lambda t: t.pos[0])] == [*range(1, len(devices) + 1)]


def test_strip_is_below_the_scheme():
    s = sheet(signals="numbers")
    auto = s.module_boxes["AUTO"]
    assert all(auto.y1 < r.y0 for k, r in s.module_boxes.items() if k != "AUTO")
    titles = {t.text: t.pos[1] for t in s.d.texts if t.text in ("Приборы местные", "Узел учёта", "Щит автоматики")}
    assert titles["Приборы местные"] > titles["Узел учёта"] > titles["Щит автоматики"]
    assert not auto.overlaps(s.format.stamp, 0.0)
    values = [t.text for t in s.d.texts if t.meta.get("kind") == "signal_value"]
    assert values.count("80\u00a0°C") == 2                           # датчики за теплообменниками C1 и C2


def test_solid_lines_stay_available():
    s = sheet(signals="lines")
    assert not drawing_errors(s) and not any(t.meta.get("kind") == "signal_no" for t in s.d.texts)
    routed = {p.meta.get("from") for p in s.d.polys if p.kind == "signal"}
    assert {i.meta["key"] for i in s.d.inserts if i.meta.get("sig_to")} == routed


def test_same_specification_and_calc():
    a, b = sheet(signals="lines"), sheet(signals="numbers")
    assert sorted((r.block, r.name, r.qty) for r in a.spec) == sorted((r.block, r.name, r.qty) for r in b.spec)
    assert {i.meta.get("key") for i in a.d.inserts} == {i.meta.get("key") for i in b.d.inserts}


def crossings(d):
    segs = [(a, b) for p in d.polys if p.kind == "pipe" for a, b in p.segments()]
    nodes = {i.pl.insert for i in d.inserts if i.block == "ITP_UZEL"}
    return [(v[0][0], h[0][1]) for v in segs if v[0][0] == v[1][0] for h in segs if h[0][1] == h[1][1]
            and min(h[0][0], h[1][0]) < v[0][0] < max(h[0][0], h[1][0])
            and min(v[0][1], v[1][1]) < h[0][1] < max(v[0][1], v[1][1]) and (v[0][0], h[0][1]) not in nodes]


@pytest.mark.parametrize("ex", TEMPLATE)
def test_crossings_are_redrawn(ex):
    d = sheet(ex).all
    assert crossings(d) and redraw(d, "cross") is d
    ends = {q for p in d.polys if p.kind == "pipe" for q in (p.points[0], p.points[-1])}
    for mode in ("gap", "arc"):
        new = redraw(d, mode)
        assert not crossings(new)
        assert ends <= {q for p in new.polys if p.kind == "pipe" for q in (p.points[0], p.points[-1])}
    assert len(redraw(d, "arc").polys) == len(d.polys)               # дуга трубу не разрывает
    assert len(redraw(d, "gap").polys) == len(d.polys) + len(set(crossings(d)))


def test_auto_layer_hides_numbers():
    from generators.dxf.emit import build_doc
    from generators.dxf.svgview import _hidden
    doc = build_doc(sheet(signals="numbers"), ROOT / "library" / "ITP_UGO_library.dxf")
    left = [e.dxf.text for e in doc.modelspace() if e.dxftype() == "TEXT" and not _hidden(e, {"auto"})]
    assert "Щит автоматики" not in left and "Примечания" in left
