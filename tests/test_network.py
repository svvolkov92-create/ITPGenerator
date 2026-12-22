"""Участки труб: делятся тройниками и аппаратами, расходы и температуры сходятся по всей схеме."""
import pytest
from conftest import ROOT, load_model

from generators.dxf.assemble import build_sheet
from generators.dxf.checks import run_checks
from generators.dxf.network import MAIN, STUB
from generators.dxf.pickmap import pick_map

EXAMPLES = ["example_1circ_gvs1", "example_2circ_gvs2", "example_2zones_booster_itp"]


def sheet(ex, template, rows="2", connection=None, hx=None, volume=None):
    m = load_model(ROOT / "examples" / f"{ex}.json", scheme={"template": template, "rows": rows})
    for c in m.circuits:
        if connection == "direct":
            c.t_supply, c.t_return = m.tech_conditions.network_curve["cutoff"], 50
        c.connection = connection or c.connection
        c.hx_redundancy = hx or c.hx_redundancy
    if hx and m.gvs:
        m.gvs.hx_redundancy = hx
    return build_sheet(m, ROOT)


def run_of(net, code, start="", end=""):
    return next(r for r in net.runs if r.code == code and start in r.start and end in r.end)


@pytest.mark.parametrize("hx", ["1x100", "2x50", "2x100"])
@pytest.mark.parametrize("connection", ["independent", "dependent", "direct"])
@pytest.mark.parametrize("template", ["IND_GVS1", "IND_GVS2M"])
@pytest.mark.parametrize("ex", EXAMPLES)
def test_mass_balance_and_continuity(ex, template, connection, hx):
    s = sheet(ex, template, connection=connection, hx=hx)
    net, h = s.net, s.hydro
    for rid, total in (("P1", h.g_net_p1), ("P2", h.g_net_p2)):
        assert run_of(net, "Т1", "тепловая сеть").flow[rid][0] == pytest.approx(total)
        assert run_of(net, "Т2", end="тепловая сеть").flow[rid][0] == pytest.approx(total)
        for n, edges in net.at.items():
            main = [e for e in edges if e.kind == MAIN]
            assert all(e.flow[rid] is not None for e in main)
            if n not in net.sources:
                assert sum(e.flow[rid] * (1 if e.b == n else -1) for e in main) == pytest.approx(0, abs=1e-6)
    for n, edges in net.at.items():          # между тройниками труба не делится, в каком бы модуле она ни шла
        live = [e for e in edges if e.kind != STUB]
        if len(live) == 2 and n not in net.sources and live[0].code == live[1].code:
            assert live[0].run == live[1].run
    overlaps = next(c for c in run_checks(s).checks if c["check"].startswith("Трубопроводы не накладываются"))
    assert overlaps["ok"], overlaps["errors"]


def test_two_stage_return_water_path():
    """Обратная вода: отопление → I ступень ГВС (с водой II ступени) → ввод. Т2 на схеме — четыре разные трубы."""
    s = sheet("example_2circ_gvs2", "IND_GVS2M")
    net, z = s.net, s.hydro.zones["GVS"]
    st1, st2 = z.hx["hx_stage1"], z.hx["hx_stage2"]
    heat = next(r for r in net.runs if r.code == "Т2" and {"MAINS", "GVS"} <= set(r.modules)
                and "Отопление" in r.start)                       # одна труба через границу модуля
    into, out = run_of(net, "Т2", "тройник", "I ступень»"), run_of(net, "Т2", "ГВС, I ступень»")
    inlet = run_of(net, "Т2", end="тепловая сеть")
    g_heat = sum(c.regimes["P1"].g_net for c in s.hydro.circ.values())
    assert heat.flow["P1"] == (pytest.approx(g_heat), pytest.approx(65))
    assert into.flow["P2"] == (pytest.approx(st1.g_heat), pytest.approx(st1.tg1))
    assert out.flow["P2"] == (pytest.approx(st1.g_heat), pytest.approx(st1.tg2))
    assert into.flow["P1"][0] == pytest.approx(g_heat + z.g_net_p1)
    for rid in ("P1", "P2"):                 # от выхода I ступени до ввода параметры не меняются
        assert out.flow[rid] == (pytest.approx(inlet.flow[rid][0]), pytest.approx(inlet.flow[rid][1]))
    assert run_of(net, "Т3", "I ступень»").flow["P2"][1] == pytest.approx(st2.th1)
    # патрубки I ступени проверяются по наибольшему из режимов расходу
    assert st1.g_heat_max == pytest.approx(into.flow["P1"][0])


def test_elements_take_parameters_of_their_run():
    s = sheet("example_2circ_gvs2", "IND_GVS2M")
    seen = 0
    for r in s.net.runs:
        g, t, _ = r.design()
        for ins in r.inserts:
            if ins.block == "ITP_TERMOMETR" and g:
                seen += 1
                assert ins.meta["flow"][:2] == (g, t)
    assert seen > 8


def test_mixing_pump_branch():
    s = sheet("example_2circ_gvs2", "IND_GVS1", connection="dependent")
    r = next(r for r in s.net.runs if r.note.startswith("подмес") and r.module == "C1")
    p1 = s.hydro.circ["C1"].regimes["P1"]
    assert r.flow["P1"] == (pytest.approx(p1.g_sec - p1.g_net), pytest.approx(p1.t2))
    assert run_of(s.net, "Т11", end="система").flow["P1"][1] == pytest.approx(p1.t1)     # смесь — график контура


def test_spare_branch_and_makeup():
    s = sheet("example_2circ_gvs2", "IND_GVS2M", hx="2x100")
    spare = [r for r in s.net.runs if r.twin is not None]
    assert spare and all(r.flow == s.net.runs[r.twin].flow and r.note.startswith("резервная") for r in spare)
    mu = [r for r in s.net.runs if r.module == "MU" and r.twin is None]
    trunk = max(mu, key=lambda r: r.flow["P1"][0])
    assert trunk.flow["P1"][0] == pytest.approx(s.hydro.g_makeup)
    feeds = [r for r in mu if r.end.startswith("переход")]
    assert sum(r.flow["P1"][0] for r in feeds) == pytest.approx(s.hydro.g_makeup)


@pytest.mark.parametrize("rows", ["1", "2"])
@pytest.mark.parametrize("template", ["IND_GVS1", "IND_GVS2M"])
def test_makeup_descent_has_its_own_lane(template, rows):
    """Спуск подпитки раньше ложился на обратный трубопровод первого контура."""
    checks = {c["check"]: c for c in run_checks(sheet("example_2circ_gvs2", template, rows)).checks}
    assert checks["Трубопроводы не накладываются друг на друга"]["ok"]


def test_overlap_check_catches():
    s = sheet("example_2circ_gvs2", "IND_GVS2M")
    p = next(p for p in s.d.polys if p.kind == "pipe" and p.meta["module"] == "C1")
    s.d.polys.append(p.shifted(0, 0))
    checks = {c["check"]: c for c in run_checks(s).checks}
    assert not checks["Трубопроводы не накладываются друг на друга"]["ok"]


def test_pick_map_runs_for_card():
    s = sheet("example_2circ_gvs2", "IND_GVS2M")
    pipes = {p["code"]: p for p in pick_map(s)["pipes"]}
    runs = [r for p in pipes.values() for r in p["runs"]]
    assert len({r["id"] for r in runs}) == len(runs)
    for p in pipes.values():                 # участки покрывают трубопровод целиком
        def length(segs):
            return sum(abs(x1 - x0) + abs(y1 - y0) for x0, y0, x1, y1 in segs)
        assert length(p["segs"]) == pytest.approx(sum(length(r["segs"]) for r in p["runs"]))
    r = next(r for r in pipes["Т2"]["runs"] if r["to"] == "тепловая сеть")
    assert [q["name"] for q in r["regimes"]] == ["Р1", "излом графика"] and r["regime"] == "Р1" and r["v"] > 0
