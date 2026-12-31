"""Установка поддержания давления вместо бака: когда ставится, что считается, где видна."""
import json

import pytest
from conftest import EXAMPLES, ROOT, load_model

from generators.dxf import fitselect, startup, tasks
from generators.dxf.assemble import build_sheet
from itp_engine.core import Engine

TWO = ROOT / "examples" / "example_2circ_gvs2.json"
ROOM = {"l": 9, "b": 6, "h": 3}


def built(path=TWO, hold="auto", height=60, **eq):
    d = json.loads(path.read_text(encoding="utf-8"))
    d["circuits"][0].update(hold=hold, h_top_m=height)
    return build_sheet(load_model(path, circuits=d["circuits"], room=ROOM,
                                  equipment={**d.get("equipment", {}), **eq}), ROOT)


def keys(s):
    return {i.meta.get("key") for i in s.d.inserts}


@pytest.mark.parametrize("hold, height, unit", [("auto", 45, False), ("auto", 46, True), ("tank", 60, False),
                                                ("unit", 10, True)])
def test_when_the_unit_is_used(hold, height, unit):
    s = built(hold=hold, height=height)
    assert ("C1.upd" in keys(s)) == unit and ("C1.exp_tank" in keys(s)) != unit
    warned = any(c.id == "norm:tank:C1" for c in s.press.checks)
    assert warned == (hold == "tank")


def test_volume_and_flow():
    cc = built().hydro.circ["C1"]
    c = cc.c
    assert cc.tank_v == pytest.approx(1.3 * c.volume_l * 0.0287, rel=1e-6)         # 1,3 объёма расширения до 80 °C
    # 450 кВт греют 450·3,6/4,19 = 387 т·К/ч; вода у 80 °C расширяется на 0,00063 на градус
    assert cc.g_exp == pytest.approx(387 * 0.00063, rel=0.01)
    assert cc.p_static == pytest.approx((c.h_top_m + 5) * 0.00981)


def test_catalog_choice():
    s = built()
    x = next(i for i in fitselect.items(s, ROOT) if i["group"] == "upd")
    best = next(m for m in x["models"] if m.get("rec"))
    assert best["hold"] >= s.hydro.circ["C1"].p_static and best["v"] >= s.hydro.circ["C1"].tank_v
    assert best["model"].endswith("× БР 200") and best["vendor"] == "АДЛ"
    cheaper = [m for m in x["models"] if m["verdict"] == "ok" and m["n"] < best["n"] and m["vendor"] == best["vendor"]]
    assert not cheaper
    big = fitselect.with_tank({**best, "model": "X"}, fitselect.load(ROOT), 12000)
    assert big["tanks"] == 3 and big["v"] == 15000                                 # наибольший бак ряда — 5000 л


def test_chosen_unit_is_on_the_plan_and_in_tasks():
    s = built()
    m = next(q for i in fitselect.items(s, ROOT) if i["group"] == "upd" for q in i["models"] if q.get("rec"))
    s = built(**{"C1.upd": {"MARKA": m["model"], "ZAVOD": m["vendor"], "V": "200", "N": "0,75"}})
    items = {i.key: i for i in s.plan.items}
    assert (items["C1.upd"].l, items["C1.upd"].h) == (0.85, 1.255) and items["C1.upd_tank"].l == 0.56
    assert "C1.upd" in s.plan.taps
    t = tasks.build(s, ["eom", "ak"])
    assert any("поддержания давления" in c[0] and c[3] == "0,75" for _, c in t["eom"].tables[0].rows)
    assert any(k == "C1.upd" for k, _ in t["ak"].tables[0].rows)
    rows = startup.settings(s)
    assert any("установка поддержания" in r[0] for r in rows) and not any("C1" in r[0] and "азот" in r[0] for r in rows)


@pytest.mark.parametrize("rows", ["compact", "1", "2"])
@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
def test_units_on_every_circuit(path, rows):
    d = json.loads(path.read_text(encoding="utf-8"))
    for c in d["circuits"]:
        c["hold"] = "unit"
    d["scheme"]["rows"] = rows
    r = Engine(ROOT).generate(d)
    assert r["checks_ok"], [c["errors"] for c in r["checks"] if not c["ok"]]
