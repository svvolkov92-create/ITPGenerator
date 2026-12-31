"""Предварительный расчёт, расчётные параметры элементов, спецификация с состояниями, опросные листы."""
import json

import pytest
from conftest import ROOT, load_model
from openpyxl import load_workbook

from generators.dxf import calcparams as cp
from generators.dxf.assemble import build_sheet
from generators.dxf.model import ProjectModel
from generators.dxf.questionnaire import pending, write_questionnaires
from generators.dxf.spec import write_xlsx

NODATA = ROOT / "examples" / "example_2circ_gvs2_nodata.json"


@pytest.fixture(scope="module")
def sheet():
    return build_sheet(load_model(NODATA), ROOT)


def by_key(sheet, key):
    return next(i for i in sheet.d.inserts if i.meta.get("key") == key)


def rows(ec):
    return {r.name: r for r in ec.rows()}


def test_number_helpers():
    assert cp.f(19.333, 2) == "19,33" and cp.f(7.0, 1) == "7" and cp.f(-29, 0) == "−29"
    assert cp.num("0,6 МПа") == 0.6 and cp.num("") is None
    assert cp.range_max("0–1,6 МПа") == 1.6
    assert cp.dn_for(19.33, 1.2) == 80 and cp.dn_for(None, 1.2) is None
    assert cp.dn_for_kvs(10) == 25 and cp.dn_for_kvs(16) == 32


def test_valve_kvs_meets_authority():
    kv, kvs, dp_req = cp.kvs_for_authority(8.59, 25, 35, 0.5)
    assert dp_req == pytest.approx(35)
    assert kvs <= kv and kvs in cp.KVS_SERIES
    dpv = 100 * (8.59 / kvs) ** 2
    assert dpv / (dpv + 35) >= 0.5


def test_circuit_calc_matches_formulas(sheet):
    cc = sheet.hydro.circ["C1"]
    assert cc.g_sec == pytest.approx(3.6 * 450 / (4.19 * 20), rel=1e-6)
    assert cc.hx.tg1 == 110 and cc.hx.tg2 == 65                 # τ1 по таблице при −29, τ2 = t2 + δmin
    assert cc.g_net == pytest.approx(3.6 * 450 / (4.19 * 45), rel=1e-6)
    assert cc.head == pytest.approx((25 + 20 + 15) / 9.81 * 1.1, rel=1e-6)
    assert cc.valve.auth >= 0.5
    p2 = cc.regimes["P2"]                                         # точка излома: +8 °C, τ1 = 70
    assert p2.tau1 == 70 and p2.t1 == pytest.approx(38.7, abs=0.1) and p2.tau2 == pytest.approx(38.8, abs=0.1)


def test_return_above_schedule_is_reported(sheet):
    """τ2 после ТО 65 °C при графике ТСО 59 °C (Р1) — предупреждение, не молчаливое допущение."""
    assert any("возврат в сеть в режиме Р1" in w for w in sheet.hydro.circ["C1"].warnings)


def test_two_stage_heat_balance(sheet):
    """I ступень: греющий поток — обратная вода отопления в изломе + вода после II ступени; выход — по балансу."""
    h = sheet.hydro
    z = h.zones["GVS"]
    st1, st2 = z.hx["hx_stage1"], z.hx["hx_stage2"]
    g_o, t_o = h._heating_break()
    assert st1.g_heat == pytest.approx(g_o + st2.g_heat)
    q_in = cp.K_FLOW ** -1 * st1.g_heat * (st1.tg1 - st1.tg2)       # кВт, отданные греющей водой
    assert q_in == pytest.approx(st1.q, rel=1e-6)
    assert st1.q + st2.q == pytest.approx(380)
    assert st1.th2 == pytest.approx(st2.th1)                        # вода после I ступени входит во II


def test_network_flow_is_max_over_regimes(sheet):
    h = sheet.hydro
    heat_p1 = sum(c.regimes["P1"].g_net for c in h.circ.values())
    heat_p2 = sum(c.regimes["P2"].g_net for c in h.circ.values())
    gvs = h.zones["GVS"]
    assert h.g_net == pytest.approx(max(heat_p1 + gvs.g_net_p1, heat_p2 + gvs.g_net_break))
    assert h.g_net < heat_p1 + gvs.g_net_break                     # не сумма максимумов разных режимов


def test_rdd_uses_min_available_head_and_all_valves(sheet):
    h = sheet.hydro
    assert h.dpv_max == pytest.approx(max([c.valve.dp for c in h.circ.values()] + [h.zones["GVS"].valve.dp, 25]))
    r = rows(by_key(sheet, "INLET.rdd").meta["calc"])
    assert r["Располагаемый напор наименьший"].value == "250 кПа"   # 0,65 − 0,40


def test_safety_and_tank_from_allowable_pressure():
    m = load_model(NODATA)
    m.circuits[0].hold = "tank"
    cc = cp.Hydro(m).circ["C1"]
    assert cc.pset == 0.93 and cc.pset_src == "calc"               # 1,0 МПа минус напор насоса 6,7 м
    assert 300 < cc.tank_v < 460                                    # Vv учтён, Pк = 0,9·Pнастр


def test_manometer_scale_by_pressure(sheet):
    m = by_key(sheet, "INLET.pi")
    assert m.attrs["DIAP"] == "0–1,6 МПа"                           # P1 макс. 0,75 ≤ 2/3·1,6
    sec = [i for i in sheet.d.inserts if i.meta.get("key") == "C2.pi" and i.meta.get("tap_on") == "Т12"][0]
    assert sec.attrs["DIAP"] == "0–0,4 МПа"                         # 0,17 МПа: в пределах 1/3…2/3 шкалы


def test_every_spec_element_has_calc_and_empty_attrs_filled(sheet):
    for ins in sheet.d.inserts:
        bd = sheet.man.block(ins.block)
        if not bd.counted:
            continue
        assert ins.meta.get("calc") is not None, ins.meta.get("key")
        if "DN" in ins.attrs and ins.block not in ("ITP_KLAPAN_PRED",):
            assert ins.attrs["DN"], f"{ins.meta.get('key')}: DN не заполнен"


def test_branch_dn_follows_circuit_flow_not_main(sheet):
    """Ответвление сети на ТО контура C2 — по расходу C2, а не по магистрали Т1."""
    assert by_key(sheet, "C2.ps_valve").attrs["DN"] == "25"
    assert by_key(sheet, "INLET.inlet_valve").attrs["DN"] == sheet.dns["Т1"].split()[-1]


def test_hx_params_and_status(sheet):
    ec = by_key(sheet, "C1.hx").meta["calc"]
    r = rows(ec)
    assert ec.status == "none" and ec.kind == "hx"           # площадь — от производителя
    assert r["Расход греющей воды"].value == "8,59 т/ч" and r["Расход греющей воды"].src == "calc"
    assert r["Площадь F (оценка)"].src == "pre"
    assert "греющая вода 110→65" in ec.spec_extra


def test_reg_valve_and_manometer(sheet):
    v = rows(by_key(sheet, "C1.reg_valve").meta["calc"])
    assert v["Kvs принятый"].value == "10" and not v["Авторитет a"].bad
    m = by_key(sheet, "INLET.pi").meta["calc"]
    assert rows(m)["Рабочее давление"].src == "tu" and m.status == "pre"


def test_equipment_wins_over_calc():
    data = json.loads(NODATA.read_text(encoding="utf-8"))
    data["equipment"] = {"C1.reg_valve": {"KVS": "25", "DN": "40", "MARKA": "VB2"}, "C1.ps_valve": {"DN": "50"}}
    sh = build_sheet(load_model(NODATA, equipment=data["equipment"]), ROOT)
    rv = by_key(sh, "C1.reg_valve")
    assert rv.attrs["KVS"] == "25" and rv.attrs["DN"] == "40" and rv.meta["calc"].status == "ok"
    assert rows(rv.meta["calc"])["Авторитет a"].bad                # Kvs 25 при 8,6 т/ч — авторитет мал
    assert by_key(sh, "C1.ps_filter").attrs["DN"] == "50"         # DN участка — по арматуре инженера


def test_spec_rows_have_status_and_summary(sheet):
    st = {r.status for r in sheet.spec}
    assert st <= {"ok", "pre", "none"} and "none" in st and "pre" in st
    hx = [r for r in sheet.spec if r.block == "ITP_TO_PLAST"]
    assert len(hx) == 4 and all(r.status == "none" and r.summary.startswith("Q ") for r in hx)


def test_hx_table_on_sheet_has_positions(sheet):
    pos = [t.text for t in sheet.d.texts if t.meta.get("pos_of")]
    assert pos and all(p.isdigit() for p in pos)
    assert any(t.text == "Параметры, принятые для расчёта теплообменников" for t in sheet.d.texts)


def test_spec_xlsx_has_calc_sheet(sheet, tmp_path):
    path = tmp_path / "spec.xlsx"
    write_xlsx(sheet.spec, path, sheet.model, "0.0")
    wb = load_workbook(path)
    assert wb.sheetnames == ["Спецификация", "Расчётные параметры"]
    notes = [c.value for c in wb["Спецификация"]["I"] if c.value]
    assert any("опросный лист ОЛ-" in str(n) for n in notes)


def test_questionnaires(sheet, tmp_path):
    items = pending(sheet.spec)
    path = tmp_path / "ol.xlsx"
    n = write_questionnaires(sheet.spec, path, sheet.model, "0.0")
    assert n == len(items) > 0
    wb = load_workbook(path)
    assert wb.sheetnames[0] == "Перечень" and len(wb.sheetnames) == n + 2 and wb["_itp"].sheet_state == "hidden"
    hx = next(name for name in wb.sheetnames if "Теплообменник" in name)
    text = " ".join(str(c.value) for row in wb[hx].iter_rows() for c in row if c.value)
    assert "Заполняет производитель" in text and "Расход греющей воды" in text and "Число пластин" in text


def test_engine_questionnaires_command(tmp_path):
    from itp_engine.core import Engine
    model = json.loads(NODATA.read_text(encoding="utf-8"))
    r = Engine().handle({"id": 1, "cmd": "questionnaires", "args": {"model": model, "path": str(tmp_path / "ol")}})
    assert r["ok"] and r["result"]["count"] > 0 and r["result"]["path"].endswith(".xlsx")


@pytest.mark.parametrize("patch, msg", [
    (lambda m: m["gvs"].update(t_hot=5), "горячей воды"),
    (lambda m: m["tech_conditions"]["network_curve"].update(break_point=41), "нагрев невозможен"),
    (lambda m: m["calc"].update(v_max=0), "v_max"),
    (lambda m: m["circuits"][0].update(t_supply=60), "выше температуры обратной"),
    (lambda m: m["circuits"][0].update(t_supply=115, t_return=70), "нагрев невозможен"),
])
def test_bad_inputs_give_message_not_crash(patch, msg):
    from itp_engine.core import Engine
    model = json.loads(NODATA.read_text(encoding="utf-8"))
    model.setdefault("calc", {})
    patch(model)
    r = Engine().handle({"id": 1, "cmd": "generate", "args": {"model": model}})
    assert not r["ok"] and r["kind"] == "model" and msg in r["error"], r


ZONES = ROOT / "examples" / "example_2zones_booster_itp.json"


def test_two_zones_booster_in_itp():
    sh = build_sheet(load_model(ZONES), ROOT)
    h = sh.hydro
    assert set(h.zones) == {"GVS", "GVS2"}
    z2 = h.zones["GVS2"]
    need = 62 + (2 * 20 + 15) / 9.81
    assert z2.bst_h == pytest.approx((need - sh.model.gvs.h_cold_m) * 1.1)   # минус гарантированный напор ХВС
    pumps = [i for i in sh.d.inserts if i.meta.get("key") == "GVS2.bst_pump"]
    assert len(pumps) == 2 and pumps[0].attrs["H"] == cp.f(z2.bst_h, 0)
    assert {"Т3.2", "Т4.2", "В1.2"} <= {p.code for p in sh.d.polys if p.kind == "pipe"}
    st1 = [z.hx["hx_stage1"] for z in h.zones.values()]
    assert st1[0].tg2 == pytest.approx(st1[1].tg2)                 # общий поток обратной воды, один выход


def test_two_zones_external_station():
    data = json.loads(ZONES.read_text(encoding="utf-8"))
    data["gvs"]["zone2"].update(booster="external", ext_p_mpa=0.5, ext_g_m3h=1.0)
    sh = build_sheet(ProjectModel.model_validate(data), ROOT)
    z2 = sh.hydro.zones["GVS2"]
    assert not [i for i in sh.d.inserts if i.meta.get("key") == "GVS2.bst_pump"]
    assert z2.p_cold == pytest.approx(0.5 / cp.MPA_PER_M)
    assert any("не хватает" in w for w in z2.warnings) and any("расход от насосной" in w for w in z2.warnings)
    assert any("насосной" in t.text for t in sh.d.texts if t.meta.get("kind") == "label")
