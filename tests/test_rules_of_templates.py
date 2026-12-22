"""Понятные ошибки при несовместимости модели и шаблона; варианты резервирования."""
import pytest
from conftest import EXAMPLES, ROOT, load_model

from generators.dxf.assemble import build_sheet
from generators.dxf.checks import run_checks
from generators.dxf.dsl import LayoutError
from generators.dxf.spec import render_name

BASE = next(p for p in EXAMPLES if "2circ" in p.stem)


def _circuits(n, **kw):
    c = load_model(BASE).circuits[1].model_dump()
    out = []
    for k in range(n):
        out.append({**c, "id": f"C{k + 1}", "name": f"Контур {k + 1}", "pipes": [f"Т1{k + 1}", f"Т2{k + 1}"], **kw})
    return out


def test_six_circuits_pass_checks():
    sheet = build_sheet(load_model(BASE, circuits=_circuits(6)), ROOT)
    pr = run_checks(sheet)
    assert pr.ok, pr.text()


def test_more_than_six_circuits_rejected():
    with pytest.raises(LayoutError, match="не более 6"):
        build_sheet(load_model(BASE, circuits=_circuits(7)), ROOT)


@pytest.mark.parametrize("template", ["IND_GVS1", "IND_GVS2M"])
@pytest.mark.parametrize("place", ["return", "supply"])
@pytest.mark.parametrize("conn", [("dependent", "direct"), ("dependent", "independent"), ("direct", "dependent")])
def test_dependent_connection_schemes(template, place, conn):
    circuits = _circuits(2)
    for c, k in zip(circuits, conn, strict=True):
        c["connection"] = k
    m = load_model(BASE, circuits=circuits)
    m.scheme.template, m.tech_conditions.rdd_place = template, place
    sheet = build_sheet(m, ROOT)
    pr = run_checks(sheet)
    assert pr.ok and not sheet.warnings, pr.text()
    keys = {i.meta.get("key") for i in sheet.d.inserts}
    for c, k in zip(circuits, conn, strict=True):
        assert (f"{c['id']}.hx" in keys) == (k == "independent")
        assert (f"{c['id']}.mix_pump" in keys) == (k == "dependent")
    assert any(i.meta.get("module") == "MU" for i in sheet.d.inserts) == ("independent" in conn)


def test_three_circuits_unknown_pipe_codes_get_layers_and_warning():
    sheet = build_sheet(load_model(BASE, circuits=_circuits(3)), ROOT)
    assert "Т13" in sheet.extra_layers
    assert any("Т13" in w for w in sheet.warnings)
    pr = run_checks(sheet)
    assert pr.ok, pr.text()


@pytest.mark.parametrize("hx,pumps", [("1x100", "1"), ("2x50", "1+1"), ("2x100", "twin")])
def test_redundancy_variants(hx, pumps):
    sheet = build_sheet(load_model(BASE, circuits=_circuits(1, hx_redundancy=hx, pump_redundancy=pumps)), ROOT)
    c1 = [i for i in sheet.d.inserts if i.meta.get("module") == "C1"]
    assert sum(i.block == "ITP_TO_PLAST" for i in c1) == (2 if hx.startswith("2") else 1)
    assert sum(i.block == "ITP_NASOS" for i in c1) == (2 if pumps == "1+1" else 1)
    pr = run_checks(sheet)
    assert pr.ok, pr.text()


def test_render_name_drops_empty_with_unit():
    assert render_name("Теплообменник {MARKA}, Q={Q} кВт, F={F} м²", {"Q": "450"}) == "Теплообменник Q=450 кВт"
    assert render_name("Кран шаровой {MARKA} DN{DN} PN{PN}", {"MARKA": "КШ", "DN": "50"}) == "Кран шаровой DN50"
