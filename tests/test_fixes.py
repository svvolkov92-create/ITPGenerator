"""Варианты решения гидравлики: каждая правка пересобирается, и замечание действительно уходит."""
import json

import pytest
from conftest import ROOT

from generators.dxf import fixes
from generators.dxf.assemble import build_sheet
from generators.dxf.model import ProjectModel
from itp_engine.core import Engine


def _data(ex: str, **parts) -> dict:
    d = json.loads((ROOT / "examples" / f"{ex}.json").read_text(encoding="utf-8"))
    d["room"] = {"l": 8, "b": 5, "h": 2.7}
    for k, v in parts.items():
        d[k] = {**d.get(k, {}), **v}
    return d


NODATA = "example_2circ_gvs2_nodata"
CASES = {
    "head": _data(NODATA, tech_conditions={"p1": 0.32, "p2": 0.1, "p1_min": 0.25, "p2_max": 0.1}),
    "speed": _data("example_1circ_gvs1", calc={"v_max": 0.7}),
    "pn": _data("example_2circ_gvs2", tech_conditions={"p1_max": 1.9}),
    "relief": _data(NODATA, equipment={"C1.safety_valve": {"PSET": "0,30 МПа"}}),
    "cold": _data("example_1circ_gvs1", gvs={"h_required_m": 33, "h_cold_m": 35}),
}


def _build(d: dict):
    return build_sheet(ProjectModel.model_validate(d), ROOT)


@pytest.mark.parametrize("kind", CASES)
def test_fix_removes_the_problem(kind):
    d = CASES[kind]
    s = _build(d)
    found = [c for c in s.press.checks if c.id.split(":")[0] == kind and c.level != "o"]
    assert found
    for c in found:
        assert any(x.patch for x in c.fixes), c.title
        for x in c.fixes:
            assert bool(x.patch) != bool(x.go)                      # либо правка, либо куда внести ответ
            if x.patch:
                r = fixes.verdict(c.id, s, _build(fixes.patched(d, x.patch)))
                assert r["solved"], (x.title, r["left"])


def test_every_warning_offers_a_way_out():
    for d in CASES.values():
        for c in _build(d).press.checks:
            assert c.level == "o" or c.fixes, c.title


def test_shortage_is_reported_once_per_branch():
    ids = [c.id for c in _build(CASES["head"]).press.checks]
    assert len(ids) == len(set(ids))


def test_patch_does_not_touch_the_model():
    d = CASES["head"]
    was = json.dumps(d, sort_keys=True)
    out = fixes.patched(d, {"equipment": {"C1.reg_valve": {"KVS": "16"}}, "clear": ["C1.reg_valve"],
                            "calc": {"dp_hx_kpa": 10}, "pipe_dn": {"k": 50}})
    assert json.dumps(d, sort_keys=True) == was
    assert out["equipment"]["C1.reg_valve"] == {"KVS": "16"} and out["calc"]["dp_hx_kpa"] == 10


def test_chosen_dn_reaches_scheme_and_spec():
    d = _data(NODATA)
    s = _build(d)
    p = next(p for p in s.pipes.pipes if p.run.module == "C2" and p.run.kind == 0 and p.dn == 40)
    s2 = _build({**d, "pipe_dn": {p.key: 65}})
    q = next(x for x in s2.pipes.pipes if x.key == p.key)
    assert q.dn == 65
    assert all(i.attrs["DN"] == "65" for i in q.run.inserts if i.block == "ITP_KRAN_SHAR")


def test_wrong_dn_is_refused():
    with pytest.raises(ValueError):
        ProjectModel.model_validate({**_data(NODATA), "pipe_dn": {"k": 55}})


def test_engine_command():
    e = Engine(ROOT)
    d = CASES["head"]
    g = e.generate(d)
    c = next(c for c in g["press"]["checks"] if c["id"] == "head:C1")
    x = next(x for x in c["fixes"] if x["patch"])
    r = e.handle({"id": 1, "cmd": "try_fix", "args": {"model": d, "patch": x["patch"], "check": c["id"]}})
    assert r["ok"] and r["result"]["solved"] and r["result"]["facts"]
