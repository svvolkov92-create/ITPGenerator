"""Трубы: длины, потери, изоляция, спецификация, трассы на плане; подбор клапанов."""
import math

import pytest
from conftest import ROOT, load_model

from generators.dxf import piping, valveselect
from generators.dxf.analysis import piezo
from generators.dxf.assemble import build_sheet
from generators.dxf.calcparams import m3h, steam_relief
from generators.dxf.checks import run_checks
from generators.dxf.model import Room
from generators.dxf.pickmap import pick_map

EXAMPLES = ["example_1circ_gvs1", "example_2circ_gvs2", "example_2zones_booster_itp"]
ROOM = {"l": 12, "b": 7, "h": 2.8, "doors": [{"wall": "S", "at": 0.5, "width": 0.9}],
        "inlet": {"wall": "W", "at": 2.0, "width": 0.6}}


def sheet(ex="example_2circ_gvs2", room=ROOM, edit=None):
    m = load_model(ROOT / "examples" / f"{ex}.json")
    m.room = Room(**room) if room else None
    if edit:
        edit(m)
    return build_sheet(m, ROOT)


def test_friction_by_hand():
    """DN 50, 1 м/с, 20 °C, kэ = 0,5 мм: λ ≈ 0,0354, R = λ/d·ρv²/2 ≈ 353 Па/м."""
    g = 1000 * math.pi * 0.05 ** 2 / 4 * 3.6
    per_m, dyn = piping.friction(g, 50, 20, 0.5)
    assert dyn == pytest.approx(500, rel=0.01)
    assert per_m == pytest.approx(353, rel=0.02)


def test_pipe_mass():
    s = sheet()
    p = next(p for p in s.pipes.pipes if p.dn == 100 and not p.zinc)
    assert (p.od, p.wall) == (108, 4) and p.mass == pytest.approx(10.26, abs=0.01)      # ГОСТ 10704


@pytest.mark.parametrize("ex", EXAMPLES)
def test_plan_gives_all_lengths(ex):
    s = sheet(ex)
    assert not s.plan.unplaced
    assert all(p.length and p.length > 0 for p in s.pipes.pipes)
    assert not s.pipes.missing
    assert set(s.pipes.losses) == set(s.hydro.circ) | set(s.hydro.zones)
    assert all({"net", "sec"} <= set(x) and min(x.values()) > 0 for x in s.pipes.losses.values())
    room = s.plan.room
    for p in s.pipes.pipes:                     # трассы — внутри помещения и только вдоль стен
        for (x0, y0), (x1, y1) in zip(p.route, p.route[1:], strict=False):
            assert x0 == x1 or y0 == y1
            assert 0 <= min(x0, x1) and max(x0, x1) <= room.l and 0 <= min(y0, y1) and max(y0, y1) <= room.b
    assert run_checks(s).ok


def test_losses_replace_setting():
    base, s = sheet(room=None), sheet()
    assert not base.pipes.losses and base.hydro.itp("C1") == base.model.calc.dp_itp_kpa
    c0, c1 = base.hydro.circ["C1"], s.hydro.circ["C1"]
    sec = s.pipes.losses["C1"]["sec"]
    k = 1 + s.model.calc.pump_margin_pct / 100
    assert c1.head == pytest.approx((c1.c.dp_system_kpa + s.model.calc.dp_hx_kpa + sec) / 9.81 * k)
    assert c0.head != c1.head
    st1 = s.hydro.stage1_dp("P1")
    assert st1 == pytest.approx(s.model.calc.dp_hx_kpa)          # вся вода сети идёт через I ступень ГВС
    assert c1.valve.rest == pytest.approx(s.model.calc.dp_hx_kpa + s.pipes.losses["C1"]["net"] + st1)


@pytest.mark.parametrize("room", [None, ROOM])
@pytest.mark.parametrize("ex", EXAMPLES)
def test_rdd_setting_is_enough_in_every_regime(ex, room):
    """При уставке РДД полностью открытый клапан каждого модуля пропускает расчётный расход — и летом."""
    def edit(m):
        tc = m.tech_conditions
        tc.p1, tc.p2, tc.p1_summer, tc.p2_summer = 0.7, 0.35, 0.6, 0.4
    h = sheet(ex, room, edit).hydro
    seen = set()
    for p in piezo(h):
        v = (h.circ.get(p.id) or h.zones[p.id]).valve
        assert p.valve_dp >= 100 * (m3h(p.g, p.t1) / v.kvs) ** 2 - 1e-6, (p.id, p.regime)
        seen.add(p.regime)
    assert seen == {"P1", "P2", "S"}


def test_narrow_fitting_loses_more():
    """Расходомер DN 50 на трубе DN 100: ζ к скорости в трубе больше в (d1/d2)⁴ раз."""
    p = next(p for p in sheet().pipes.pipes if "INLET.fe1" in {i.meta.get("key") for i in p.run.inserts})
    assert p.dn == 100
    k = (piping.PIPE_ID[100] / piping.PIPE_ID[50]) ** 4
    assert p.zeta > k * piping.ZETA["ITP_RASHODOMER"] > 10


def test_manual_length_wins_and_key_is_stable():
    s = sheet()
    key = next(p.key for p in s.pipes.pipes if p.run.code == "Т21" and p.run.end.startswith("теплообменник"))
    old = next(p for p in s.pipes.pipes if p.key == key)

    def edit(m):
        m.pipe_len = {key: 40}
        m.circuits[0].name = "Другое название"
        m.circuits[0].q_kw *= 1.1
    p = next(p for p in sheet(edit=edit).pipes.pipes if p.key == key)
    assert (p.length, p.src) == (40, "in") and p.dp > old.dp


def test_partial_lengths_keep_setting():
    """Длины известны не на всём пути — потери остаются из настройки, а не занижаются."""
    key = next(p.key for p in sheet(room=None).pipes.pipes if p.run.code == "Т1")
    s = sheet(room=None, edit=lambda m: m.pipe_len.update({key: 5}))
    assert not s.pipes.losses and s.pipes.missing
    assert s.hydro.itp("C1") == s.model.calc.dp_itp_kpa


@pytest.mark.parametrize("ex", EXAMPLES)
def test_insulation_meets_norm(ex):
    for p in sheet(ex).pipes.pipes:
        assert p.iso and "НЕ ДОСТИГНУТА" not in p.iso_note, p.key
        if p.run.t_max < piping.T_ROOM:
            assert p.surf >= piping.T_DEW
        else:
            assert p.surf <= piping.T_SURF_MAX


def test_spec_has_tubes_and_insulation():
    base, s = sheet(room=None), sheet()
    assert all(r.block or "ереход" in r.name for r in base.spec)      # без длин — только переходы, труб нет
    tubes = [r for r in s.spec if r.section == "Трубопроводы и детали" and r.unit == "м"]
    iso = [r for r in s.spec if r.section == "Изоляция"]
    total = sum(p.length for p in s.pipes.pipes)
    assert tubes and iso and [r.pos for r in s.spec] == list(range(1, len(s.spec) + 1))
    assert total * 1.05 <= sum(r.qty for r in tubes) <= total * 1.05 + len(tubes)
    assert {r.unit for r in tubes + iso} == {"м"}
    gvs = [p for p in s.pipes.pipes if p.run.code in ("Т3", "Т4", "В1")]
    assert gvs and all(p.zinc for p in gvs)         # СП 510.1325800, п. 8.4.1


def test_dn_same_on_scheme_and_in_table():
    s = sheet()
    dns = {p.run.id: p.dn for p in s.pipes.pipes}
    for p in pick_map(s)["pipes"]:
        for r in p["runs"]:
            assert r["dn"] == f"DN {dns[r['id']]}"


def test_makeup_pump_flow():
    s = sheet(edit=with_pressures)
    v = sum(c.volume_l for c in s.model.circuits) / 1000
    assert s.hydro.g_fill == pytest.approx(v / 5)
    ck = next(c for c in s.analysis.pumps if c.key == "MU.mu_pump")
    assert ck.q0 == pytest.approx(v / 5)


# ---------------------------------------------------------------------- клапаны
@pytest.mark.parametrize(("q", "dn"), [(100, "15"), (101, "20"), (400, "20"), (401, "25"), (800, "25"), (801, "32")])
def test_safety_valve_dn_by_sp510(q, dn):
    def edit(m):
        m.circuits[0].q_kw = q
        m.equipment.pop("C1.safety_valve", None)
        m.equipment_defaults.pop("ITP_KLAPAN_PRED", None)
    s = sheet(room=None, edit=edit)
    ec = next(i.meta["calc"] for i in s.d.inserts if i.meta.get("key") == "C1.safety_valve")
    assert ec.fill["DN"] == dn


def test_safety_valve_capacity_check():
    g, af, p1 = steam_relief(450, 0.6)
    assert p1 == pytest.approx(0.66) and g == pytest.approx(3600 * 450 / 2056, rel=0.01)
    assert af == pytest.approx(g / (9 * 0.51 * (0.66 + 0.1)))

    def passport(m):
        m.equipment["C1.safety_valve"] = {"ALFA": "0,1", "DSEAT": "20"}
    ec = next(i.meta["calc"] for i in sheet(room=None, edit=passport).d.inserts
              if i.meta.get("key") == "C1.safety_valve")
    assert any("примите больший DN" in w for w in ec.warnings)


def with_pressures(m):
    tc = m.tech_conditions
    tc.p1, tc.p1_min, tc.p1_max, tc.p2, tc.p2_min, tc.p2_max = 0.7, 0.65, 0.8, 0.4, 0.35, 0.42


def test_valve_selection():
    s = sheet(edit=with_pressures)
    items = {t.key: t for t in valveselect.tasks(s, ROOT)}
    assert {"INLET.rdd", "C1.reg_valve", "C2.reg_valve", "GVS.reg_valve", "C1.safety_valve"} <= set(items)
    v = s.hydro.circ["C1"].valve
    best = next(m for m in items["C1.reg_valve"].models if m["best"])
    assert best["kvs"] <= v.kv and best["auth"] >= 0.5 and best["dp"] >= s.model.calc.dp_valve_kpa
    assert all(m["kvs"] <= best["kvs"] for m in items["C1.reg_valve"].models if m["verdict"] == "ok")
    rdd = next(m for m in items["INLET.rdd"].models if m["best"])
    assert 0 < rdd["load"] <= 1 and "AFP-R" in rdd["model"]


def test_rdd_block_contains_setting():
    cat = valveselect.load(ROOT)["rdd"]
    for dp in (6, 20, 90, 135, 250, 500):
        b = valveselect.block_for(dp, 0.8, cat)
        assert b["lo"] <= dp <= b["hi"]
    assert valveselect.block_for(900, 0.8, cat) is None
    assert valveselect.block_for(6, 2.0, cat) is None       # блок 630 см² — до 1,6 МПа


def test_high_pressure_excludes_pn16():
    def edit(m):
        with_pressures(m)
        m.tech_conditions.p1_max = 1.8
    items = {t.key: t for t in valveselect.tasks(sheet(edit=edit), ROOT)}
    assert all(m["verdict"] == "pressure" for m in items["INLET.rdd"].models)
    assert all(m["dn"] <= 50 for m in items["C1.reg_valve"].models if m["verdict"] == "ok")


def test_valve_protocol(tmp_path):
    out, n = valveselect.write_protocol(sheet(edit=with_pressures), ROOT, tmp_path / "p", "0.12")
    assert out.suffix == ".docx" and out.stat().st_size > 5000 and n >= 6
