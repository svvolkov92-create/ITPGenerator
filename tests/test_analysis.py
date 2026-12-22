"""Проверки режимов: насосы, ГВС, пьезометр, кавитация, расходомер, зависимое присоединение."""
import pytest
from conftest import EXAMPLES, load_model

from generators.dxf.analysis import analyse, curve_at, dp_allow, p_sat, parse_curve
from generators.dxf.calcparams import Hydro

BASE = next(p for p in EXAMPLES if p.stem == "example_2circ_gvs2")


def model(**kw):
    m = load_model(BASE)
    tc = m.tech_conditions
    tc.p1, tc.p1_min, tc.p1_max = 0.70, 0.65, 0.75
    tc.p2, tc.p2_min, tc.p2_max = 0.35, 0.30, 0.40
    tc.tau1_summer, tc.p1_summer, tc.p2_summer = 70, 0.60, 0.40
    m.gvs.q_circ_kw = 30
    for k, v in kw.items():
        setattr(m, k, v)
    return m


def run(m):
    h = Hydro(m)
    return h, analyse(h)


def test_saturation_pressure_and_allowed_drop():
    assert p_sat(100) == pytest.approx(101.3, rel=0.01)
    assert p_sat(110) == pytest.approx(143.3, rel=0.01)          # таблицы воды и пара
    assert p_sat(130) == pytest.approx(270.1, rel=0.01)
    assert dp_allow(0.70, 110, 0.5) == pytest.approx(329, abs=2)
    assert dp_allow(0.70, 130, 0.5) == pytest.approx(266, abs=2)
    assert dp_allow(0.0, 130, 0.5) == 0                          # вода уже кипит


@pytest.mark.parametrize("text", ["10", "10:12", "a:b; 1:2", "5:1; 5:2"])
def test_bad_pump_curve(text):
    with pytest.raises(ValueError):
        parse_curve(text)


def test_pump_curve_points():
    pts = parse_curve("10:11,5; 0:12\n20:10")
    assert pts == [(0, 12), (10, 11.5), (20, 10)]
    assert curve_at(pts, 15) == pytest.approx(10.75)
    assert curve_at(pts, 25) is None


def _pump(curve):
    m = model()
    m.equipment.setdefault("C1.pump", {})["QH"] = curve
    return next(p for p in run(m)[1].pumps if p.key == "C1.pump")


def test_pump_working_point():
    p = _pump("0:12; 10:11,5; 20:10; 30:6")
    assert p.status == "ok"
    assert p.hw == pytest.approx(curve_at(p.curve, p.qw), abs=0.01) == pytest.approx(p.net(p.qw), abs=0.01)
    assert _pump("0:5; 20:4; 30:2").status == "bad"               # напора не хватает
    assert _pump("0:5; 10:4").status == "bad"                     # расчётная подача вне характеристики
    assert _pump("0:20; 40:18; 80:10").status == "warn"           # подача много больше расчётной
    assert "не читается" in _pump("мусор").text
    assert _pump("").status == "none"


def test_piezo_closes_to_return_pressure():
    for place in ("return", "supply"):
        m = model()
        m.tech_conditions.rdd_place = place
        h, a = run(m)
        assert {p.id for p in a.piezo} == {"C1", "C2", "GVS"}
        for p in a.piezo:
            assert p.points[0].p == p.p1 and p.points[-1].p == pytest.approx(p.p2)
            assert p.rdd_dp == pytest.approx((p.p1 - p.p2) * 1000 - h.rdd_set)
        worst = next(p for p in a.piezo if p.id == "C1" and p.regime == "P1")
        assert worst.valve_dp >= h.circ["C1"].valve.dp - 1e-6     # излишек уставки гасит клапан


def test_piezo_shortage_is_an_error():
    m = model()
    m.tech_conditions.p1 = 0.37
    _, a = run(m)
    assert any(not c["ok"] for c in a.checks() if "напор" in c["check"])


def test_cavitation_uses_passport_z():
    m = model()
    assert all(c.ok for c in run(m)[1].cavitation)
    m.equipment["INLET.rdd"] = {"Z": "0,3"}
    _, a = run(m)
    c = next(c for c in a.cavitation if c.key == "INLET.rdd")
    assert c.z == 0.3 and not c.ok and c.dp > c.dp_allow
    assert any("Кавитация" in x["check"] and not x["ok"] for x in a.checks())


def test_meter_covers_regimes():
    m = model()
    _, a = run(m)
    lo, hi = min(q for _, q in a.meter.flows), max(q for _, q in a.meter.flows)
    pick = next(x for x in a.meter.meters if x.dn == a.meter.pick)
    assert pick.gmin <= lo and pick.gmax >= hi and pick.v <= 3
    m.calc.meter_range = 2                       # прибор с узким диапазоном режимы не покроет
    assert not run(m)[1].meter.ok
    from generators.dxf.model import Meter
    m.meters = [Meter(dn=50, gmin=0.1, gmax=60)]
    a = run(m)[1]
    assert a.meter.pick == 50 and next(x for x in a.meter.meters if x.dn == 50).src == "pick"


def test_gvs_three_regimes_take_the_worst_area():
    m = model()
    m.scheme.template = "IND_GVS1"
    h, _ = run(m)
    z = h.zones["GVS"]
    assert [r.id for r in z.regimes] == ["break", "summer", "p1"]
    assert z.regimes[1].f1 > z.regimes[0].f1 > z.regimes[2].f1    # лето хуже излома
    assert z.hx["hx"].f_est == z.regimes[1].f1
    m.scheme.template = "IND_GVS2M"
    z = run(m)[0].zones["GVS"]
    total = sum(x.f_est for x in z.hx.values())
    assert total >= max(r.f_sum for r in z.regimes) - 1e-6


def test_mixing_pump_and_pressures():
    m = model()
    c = m.circuits[0]
    c.connection, c.h_top_m, c.p_allow_mpa = "dependent", 20, 1.0
    h, _ = run(m)
    cc = h.circ["C1"]
    r = cc.regimes["P1"]
    assert cc.hx is None and r.tau2 == c.t_return
    assert cc.u == pytest.approx((r.tau1 - r.t1) / (r.t1 - r.t2))
    assert cc.g_mix == pytest.approx(1.1 * cc.u * r.g_net)        # СП 510.1325800, п. 8.3.4
    assert cc.g_sec == pytest.approx((1 + cc.u) * r.g_net)        # баланс смешения
    assert not any("ниже статики" in w or "выше допустимого" in w for w in cc.warnings)
    c.h_top_m, c.p_allow_mpa = 40, 0.5
    w = run(m)[0].circ["C1"].warnings
    assert any("ниже статики" in x for x in w) and any("выше допустимого" in x for x in w)


def test_direct_connection_needs_matching_temperature():
    m = model()
    m.circuits[0].connection = "direct"
    assert any("прямое присоединение невозможно" in x for x in run(m)[0].circ["C1"].warnings)
