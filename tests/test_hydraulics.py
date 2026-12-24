"""Шаг «Гидравлика»: давления по элементам, переходы диаметров, циркуляция."""
import pytest
from conftest import ROOT, load_model

from generators.dxf import pressures, reducers
from generators.dxf.assemble import build_sheet
from generators.dxf.checks import run_checks
from generators.dxf.emit import build_doc
from generators.dxf.model import Room
from generators.dxf.piping import PIPE_OD

EXAMPLES = ["example_1circ_gvs1", "example_2circ_gvs2", "example_2circ_gvs2_nodata", "example_2zones_booster_itp",
            "example_2zones_external_gvs1"]
ROOM = {"l": 12, "b": 7, "h": 2.8, "doors": [{"wall": "S", "at": 0.5, "width": 0.9}],
        "inlet": {"wall": "W", "at": 2.0, "width": 0.6}}


def sheet(ex="example_2circ_gvs2", edit=None, room=True):
    m = load_model(ROOT / "examples" / f"{ex}.json")
    m.room = Room(**ROOM) if room else None
    tc = m.tech_conditions
    tc.p1, tc.p1_min, tc.p1_max, tc.p2, tc.p2_min, tc.p2_max = 0.7, 0.65, 0.75, 0.35, 0.3, 0.4
    tc.p1_summer, tc.p2_summer = 0.6, 0.4
    if edit:
        edit(m)
    return build_sheet(m, ROOT)


@pytest.mark.parametrize("place", ["return", "supply"])
@pytest.mark.parametrize("ex", EXAMPLES)
def test_pressure_runs_from_p1_to_p2(ex, place):
    s = sheet(ex, lambda m: setattr(m.tech_conditions, "rdd_place", place))
    h, pr = s.hydro, s.press
    assert set(pr.states) == {"P1_nom", "P1_min", "P2_nom", "P2_min", "S_nom"}
    assert set(pr.states["P1_nom"].ways) == set(h.circ) | set(h.zones)
    assert set(pr.states["S_nom"].ways) == set(h.zones)               # летом отопление не работает
    for st in pr.states.values():
        for w in st.ways.values():
            assert w.points[0].p + w.points[0].dp == pytest.approx(st.p1 * 1000)
            assert w.points[-1].p == pytest.approx(st.p2 * 1000)
            assert ({"valve", "hx"} | ({"rdd"} if s.model.tech_conditions.rdd else set())) <= {p.kind for p in w.points}
            if st.net == "nom":
                assert w.valve >= w.open - 0.5, (st.regime, w.module)        # уставки РДД хватает каждой ветви
            elif w.valve < w.open - 0.5:                                     # при худшем напоре — есть замечание
                assert f"head:{w.module}" in {c.id for c in pr.checks if c.level == "e"}


def test_shared_pipe_has_one_pressure():
    """На общем участке давление одинаково, по какой ветви ни считать."""
    s = sheet()
    for st in s.press.states.values():
        seen: dict[int, float] = {}
        for w in st.ways.values():
            for run in {p.run for p in w.points if p.run >= 0}:
                end = [p.p for p in w.points if p.run == run][-1]
                assert seen.setdefault(run, end) == pytest.approx(end, abs=0.01)


def test_dependent_circuit_has_pressures():
    def edit(m):
        c = m.circuits[1]
        c.connection, m.tech_conditions.required_scheme = "dependent", {}
        c.t_supply, c.t_return, c.dp_system_kpa = 95, 55, 20
    s = sheet(edit=edit)
    w = s.press.states["P1_nom"].ways["C2"]
    assert any(p.kind == "sys" and p.dp == pytest.approx(20) for p in w.points)
    assert "C2" not in s.press.second and w.points[-1].p == pytest.approx(350)


def test_no_lengths_no_pressures_but_reducers():
    s = sheet(room=False)
    assert not s.press.states and s.pipes.reducers and s.analysis.piezo


def test_circuit_loop_closes_and_circulation_head():
    s = sheet(edit=lambda m: (setattr(m.gvs, "q_circ_kw", 30), setattr(m.gvs, "dp_circ_kpa", 30)))
    w = s.press.second["C1"]
    head, k = s.hydro.circ["C1"].head, 1 + s.model.calc.pump_margin_pct / 100
    lost = sum(p.dp for p in w.points if p.kind != "pump")
    assert head * 9.81 == pytest.approx(lost * k)                      # напор насоса — потери кольца с запасом
    z = s.hydro.zones["GVS"]
    assert z.circ_h == pytest.approx((30 + z.circ_own) / 9.81 * k) and z.circ_own > s.pipes.losses["GVS"]["circ"]
    pump = next(i for i in s.d.inserts if i.meta.get("key") == "GVS.circ_pump")
    assert pump.attrs["H"]


@pytest.mark.parametrize("ex", EXAMPLES)
def test_reducers_drawn_at_narrow_places(ex):
    s = sheet(ex)
    items = s.pipes.reducers
    assert items and all(r.big > r.small for r in items)
    for p in s.pipes.pipes:                                            # сузилась — должна и расшириться
        assert sum(1 if r.narrowing else -1 for r in p.reducers) == 0
    assert len(reducers.places(s.all, s.man)) == len(items)
    d, lost = reducers.draw(s.all, s.man)
    marks = [p for p in d.polys if p.kind == "reducer"]
    assert len(marks) + lost == len(items) and lost <= len(items) * 0.1
    rows = [r for r in s.spec if "ереход" in r.name]
    assert sum(r.qty for r in rows) == sum(len(reducers.chain(r.big, r.small)) for r in items)
    assert run_checks(s).ok


def test_reducers_switch_changes_only_drawing():
    lib = ROOT / "library" / "ITP_UGO_library.dxf"
    on, off = sheet(), sheet(edit=lambda m: setattr(m.scheme, "reducers", "hide"))
    a, b = (len(build_doc(s, lib).modelspace()) for s in (on, off))
    assert a > b and [r.name for r in on.spec] == [r.name for r in off.spec]
    assert on.hydro.rdd_set == off.hydro.rdd_set


def test_big_step_is_made_of_two_reducers():
    assert reducers.chain(100, 65) == [(100, 65)] and reducers.chain(50, 20) == [(50, 20)]
    assert reducers.chain(65, 25) == [(65, 32), (32, 25)] and reducers.chain(100, 20) == [(100, 50), (50, 20)]
    assert reducers.chain(25, 15) == [(25, 15)] and reducers.chain(40, 15) == [(40, 20), (20, 15)]


def test_reducer_standards():
    assert reducers.spec_name(100, 65, False, PIPE_OD) == "Переход К-108×4–76×3,5 ГОСТ 17378-2001"
    assert "DN 50×32 ГОСТ 17378-2001" in reducers.spec_name(50, 32, False, PIPE_OD)
    assert reducers.spec_name(25, 20, False, PIPE_OD) == "Муфта переходная 25×20 ГОСТ 8957-75"
    assert reducers.spec_name(65, 50, True, PIPE_OD) == "Муфта переходная Ц-65×50 ГОСТ 8957-75"


def test_pressures_for_program():
    s = sheet()
    d = pressures.as_dict(s.press, s.pipes, s.hydro, reducers.places(s.all, s.man))
    assert d["set"] == s.hydro.rdd_set and sum(x["down"] + x["up"] for x in d["reducers"]) == len(s.pipes.reducers)
    assert {c["level"] for c in d["checks"]} <= {"e", "w", "o"} and len(d["rows"]) == len(s.pipes.pipes)
