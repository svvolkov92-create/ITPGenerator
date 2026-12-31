"""Решения схемы и расчёта по СП 510.1325800.2022 (Изменение № 1): то, что нашёл аудит, больше не вернётся."""
import pytest
from conftest import EXAMPLES, ROOT, load_model

from generators.dxf import heatgain, tasks
from generators.dxf.assemble import build_sheet
from generators.dxf.calcparams import MPA_PER_M, Hydro

ROOM = {"l": 8, "b": 5, "h": 2.7}


def _sheet(ex="example_2circ_gvs2_nodata", edit=None, **kw):
    m = load_model(ROOT / "examples" / f"{ex}.json", **kw)
    if edit:
        edit(m)
    return build_sheet(m, ROOT)


@pytest.fixture(scope="module", params=EXAMPLES, ids=lambda p: p.stem)
def sheet(request):
    return build_sheet(load_model(request.param), ROOT)


def _on(s, block):
    """Элементы блока: ключ → трубопроводы, на которых они стоят."""
    out: dict[str, set] = {}
    for i in s.d.inserts:
        if i.block == block:
            out.setdefault(i.meta["key"], set()).add(i.meta.get("pipe") or i.meta.get("tap_on"))
    return out


def test_relief_valves_stand_on_return_and_cold_pipes(sheet):
    psv = _on(sheet, "ITP_KLAPAN_PRED")
    for c in sheet.model.circuits:
        assert psv[f"{c.id}.safety_valve"] == {c.pipes[1]}             # п. 8.6.7
    for z in sheet.hydro.zones.values():
        assert psv[f"{z.id}.safety_valve"] == {z.pipes["cold"]}


def test_strainers(sheet):
    on = _on(sheet, "ITP_FILTR")
    assert on["INLET.ret_filter"] == {"Т2"}                             # п. 8.5.13: до регулятора и расходомера
    assert _on(sheet, "ITP_GRYAZEVIK") == {"INLET.mud": {"Т1"}}
    for z in sheet.hydro.zones.values():
        assert on[f"{z.id}.cw_filter"] == {z.pipes["cold"]} and on[f"{z.id}.circ_filter"] == {z.pipes["circ"]}


def test_return_filter_is_upstream_of_regulator_and_meter():
    s = _sheet()
    run = next(r for r in s.net.runs if any(i.meta.get("key") == "INLET.fe2" for i in r.inserts))
    keys = [i.meta.get("key") for i in run.inserts]                     # по ходу воды
    assert keys.index("INLET.ret_filter") < keys.index("INLET.rdd") < keys.index("INLET.fe2")


def test_gauges_around_filters_pumps_and_valves(sheet):
    """Манометр есть на трубе до и после каждого фильтра и насоса (пп. 12.12, 12.13)."""
    gauges = [i for i in sheet.d.inserts if i.block == "ITP_MANOMETR"]
    for i in sheet.d.inserts:
        if i.block not in ("ITP_FILTR", "ITP_NASOS", "ITP_KLAPAN_REG_M") or i.meta.get("parallel", 1) > 1:
            continue
        x, y = i.pl.insert
        on = [g.pl.insert[0] - x for g in gauges
              if (g.meta.get("tap_on"), g.meta["module"]) == (i.meta["pipe"], i.meta["module"])
              and abs(g.pl.insert[1] - y) < 6]
        assert any(-75 < d < 0 for d in on) and any(0 < d < 80 for d in on), i.meta["key"]


def test_drains_and_vents(sheet):
    drains, vents = _on(sheet, "ITP_SPUSKNIK"), _on(sheet, "ITP_VOZDUHOOTV")
    for c in sheet.model.circuits:
        assert f"{c.id}.sr_drain" in drains and vents[f"{c.id}.air_vent"] == {c.pipes[0]}    # пп. 8.4.9, 8.4.10
    for i in sheet.d.inserts:
        if i.block == "ITP_VOZDUHOOTV":
            assert int(i.attrs["DN"]) >= 15
        if i.block == "ITP_SPUSKNIK" and i.meta.get("flow"):
            assert int(i.attrs["DN"]) >= 15


@pytest.mark.parametrize("red, own", [("2x100", 0), ("2x50", 2)])
def test_parallel_exchangers_have_own_valves(red, own):
    def edit(m):
        m.circuits[0].hx_redundancy = red
    s = _sheet(edit=edit)
    cut = [i for i in s.d.inserts if (i.meta.get("key") or "").startswith("C1.hx_") and i.block == "ITP_KRAN_SHAR"]
    assert len(cut) == 8                                                 # п. 8.4.5: 4 патрубка × 2 аппарата
    assert sum(i.meta.get("key") == "C1.hx_relief" for i in s.d.inserts) == own
    units = [r for r in s.net.runs if any(i.meta.get("key") == "C1.hx_s_out_valve" for i in r.inserts)]
    assert len(units) == 2


def test_every_pump_has_flexible_connections(sheet):
    pumps = sum(i.block == "ITP_NASOS" for i in sheet.d.inserts)
    assert sum(i.block == "ITP_VSTAVKA" for i in sheet.d.inserts) == 2 * pumps              # п. 13.7


def test_surface_reserve_and_warning():
    h = Hydro(load_model(EXAMPLES[1]))
    assert h.s.hx_reserve_pct == 20                                       # п. 8.2.4
    s = _sheet(edit=lambda m: setattr(m.calc, "hx_reserve_pct", 10))
    bad = next(c for c in s.press.checks if c.id == "norm:reserve")
    assert bad.fixes[0].patch == {"calc": {"hx_reserve_pct": 20.0}}


def test_makeup_head_keeps_ten_meters_on_top():
    h = _sheet().hydro
    top = max(cc.c.h_top_m for cc in h.circ.values())
    assert h.h_makeup == pytest.approx(top + 10 - h.p2_min / MPA_PER_M)   # п. 6.8


def test_relief_setting_leaves_room_for_pump_head():
    cc = _sheet().hydro.circ["C1"]
    assert cc.pset + cc.head * MPA_PER_M <= cc.c.p_allow_mpa + 1e-9
    assert cc.pset + cc.head * MPA_PER_M > cc.c.p_allow_mpa - 0.011


def test_hot_water_relief_is_125_percent():
    z = _sheet().hydro.zones["GVS"]
    assert z.pset == pytest.approx(-(-1.25 * z.p_cold_max * MPA_PER_M // 0.05) * 0.05)                # п. 5.14


def test_first_stage_outlet_not_colder_than_15():
    def edit(m):
        m.gvs.q_max_kw, m.circuits = 900, m.circuits[1:]                  # мало обратной воды отопления
    s = _sheet(edit=edit)
    st1, st2 = (s.hydro.zones["GVS"].hx[k] for k in ("hx_stage1", "hx_stage2"))
    assert st1.tg2 == pytest.approx(15, abs=0.05)                         # прил. Д, п. Д.6
    assert st1.q + st2.q == pytest.approx(900)
    assert "прил. Д" in st1.formulas["q1"]


@pytest.mark.parametrize("cid, edit", [
    ("norm:pump:C1", lambda m: setattr(m.circuits[0], "pump_redundancy", "1")),
    ("norm:tank:C1", lambda m: setattr(m.circuits[0], "hold", "tank")),            # 48 м, но инженер оставил бак
    ("norm:dp", lambda m: setattr(m.calc, "dp_hx_kpa", 40)),
    ("norm:gvs", lambda m: setattr(m.gvs, "t_hot", 55)),
    ("norm:psv:C1", lambda m: setattr(m.circuits[0], "q_kw", 1800)),
    ("norm:rdd", lambda m: (setattr(m.tech_conditions, "rdd", False), setattr(m.tech_conditions, "p1_max", 0.95)))])
def test_norm_checks(cid, edit):
    assert cid in {c.id for c in _sheet(edit=edit).press.checks}


def test_clean_project_has_no_norm_remarks():
    def edit(m):
        m.gvs.t_hot = 65
        for c in m.circuits:
            c.h_top_m = min(c.h_top_m, 40)
    assert not [c.title for c in _sheet(edit=edit).press.checks if c.id.startswith("norm:")]


# ---------------------------------------------------------------------- задания
def test_ventilation_task():
    s = _sheet(room=ROOM)
    t = tasks.build(s, ["ov"])["ov"]
    g = heatgain.calc(s)
    assert 0 < g.summer < g.winter                                        # летом отопление не греет помещение
    pipes = next(r for r in g.rows if r.name.startswith("Трубопроводы отопления"))
    assert pipes.summer == 0
    air = {k: c for x in t.tables if x.title.startswith("Воздухообмен") for k, c in x.rows}
    assert float(air["air.warm"][3]) == pytest.approx(3600 * g.summer / (1.2 * 1.005 * 5), abs=1)
    assert float(air["air.mild"][3]) == pytest.approx(3600 * g.winter / (1.2 * 1.005 * 18), abs=1)


def test_heat_flux_by_hand():
    s = _sheet(room=ROOM)
    p = next(p for p in s.pipes.pipes if p.run.code == "Т1" and p.iso and p.dn and p.dn < 150)
    import math
    D = p.od + 2 * p.iso
    r = math.log(D / p.od) / (2 * math.pi * 0.045) + 1000 / (math.pi * D * 7)
    assert heatgain.pipe_flux(p, 28, 0.045) == pytest.approx(1.2 * (p.run.t_max - 28) / r)


def test_ventilation_task_without_pipe_lengths():
    t = tasks.build(_sheet(), ["ov"])["ov"]
    assert not t.tables and "Длины трубопроводов не известны" in t.notes[0]


def test_room_requirements_in_tasks():
    s = _sheet(room={"l": 14, "b": 6, "h": 2.8, "obstacles": [{"name": "Приямок", "x": 6, "y": 2.5, "pit": True}]})
    t = tasks.build(s, ["ar", "vk", "eom"])
    rows = {k: c for x in t["ar"].tables for k, c in x.rows}
    assert "800 мм" in rows["room.pit1"][1] and "двух" in rows["room.exits"][1]
    assert any("два, один резервный" in n for n in t["vk"].notes)
    assert any("п. 11.2" in n for n in t["eom"].notes)
