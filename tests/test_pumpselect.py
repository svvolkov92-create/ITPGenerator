"""Подбор насосов по каталогам CNP TD и Ридан."""
import copy
import json
import zipfile

import pytest
from conftest import EXAMPLES, ROOT

from generators.dxf import pumpselect
from generators.dxf.analysis import curve_at, parse_curve, pump_check
from itp_engine.core import Engine

BASE = json.loads(next(p for p in EXAMPLES if p.stem == "example_2circ_gvs2").read_text(encoding="utf-8"))
BASE["equipment"] = {k: v for k, v in BASE["equipment"].items() if "pump" not in k}
ENGINE = Engine()
CAT = pumpselect.load(ROOT)


def item(r, key):
    return next(x for x in r["items"] if x["key"] == key)


def test_catalog_is_consistent():
    names = [m["model"] for s in CAT["series"] for m in s["models"]]
    assert len(names) == len(set(names)) == 246
    for s in CAT["series"]:
        for m in s["models"]:
            assert m["q"] > 0 and m["h"] > 0 and m["n"] > 9.81 * m["q"] / 3600 * m["h"] * 0.99, m["model"]
            if s["vendor"] == "CNP":
                pts = [tuple(p) for p in m["pts"]]
                assert curve_at(pts, m["q"]) == pytest.approx(m["h"], abs=0.15), m["model"]
                assert parse_curve(pumpselect.curve_text(m)) == pts
                # мощность на валу не меньше гидравлической в номинале
                assert m["n"] > 9.81 * m["q"] / 3600 * m["h"], m["model"]
            else:
                assert "pts" not in m


def test_selected_models_meet_requirement():
    r = ENGINE.pump_select(copy.deepcopy(BASE))
    for key in ("C1.pump", "C2.pump"):
        x = item(r, key)
        assert x["ready"]
        good = [m for m in x["models"] if m["verdict"] in ("ok", "vfd")]
        assert {m["vendor"] for m in good if m["best"]} == {"CNP", "Ридан"}
        for m in good:
            if m["curve"]:
                assert m["hp"] >= x["h"] - 0.01
            else:
                assert m["q"] >= x["q"] and m["h"] >= x["h"]
        for v in ("CNP", "Ридан"):
            best = next(m for m in good if m["best"] and m["vendor"] == v)
            assert not best["high_head"]                       # многоступенчатый — только если циркуляционных нет
            assert best["n"] == min(m["n"] for m in good if m["vendor"] == v and not m["high_head"])


def test_makeup_and_booster_get_a_multistage_pump():
    path = next(p for p in EXAMPLES if p.stem == "example_2zones_booster_itp")
    r = ENGINE.pump_select(json.loads(path.read_text(encoding="utf-8")))
    for key in ("MU.mu_pump", "GVS2.bst_pump"):
        x = item(r, key)
        best = next(m for m in x["models"] if m["best"])
        assert best["model"].startswith("RMV ") and best["q"] >= x["q"] and best["h"] >= x["h"]


def test_pumps_without_data_need_input():
    x = item(ENGINE.pump_select(copy.deepcopy(BASE)), "GVS.circ_pump")
    assert not x["ready"] and not x["models"]
    m = copy.deepcopy(BASE)
    m["equipment"]["GVS.circ_pump"] = {"G": "2,6", "H": "5"}
    x = item(ENGINE.pump_select(m), "GVS.circ_pump")
    assert x["ready"] and any(q["best"] for q in x["models"])


def test_limits_of_temperature_and_pressure():
    td, _, rw, _ = CAT["series"]
    model = td["models"][0]
    c = pump_check("k", "t", 8, 12, 10, 0, pumpselect.curve_text(model))
    assert pumpselect.verdict(c, model, td, 60, 0.5) in ("ok", "vfd")
    assert pumpselect.verdict(c, model, td, 115, 0.5) == "temp"
    assert pumpselect.verdict(c, model, td, 60, 1.3) == "pressure"
    c = pump_check("k", "t", 2, 3, 2.7, 0, "", "2:3,5")
    assert pumpselect.verdict(c, rw["models"][1], rw, 60, 0.5) == "ok"


def test_nominal_check_and_stale_choice():
    m = copy.deepcopy(BASE)
    x = item(ENGINE.pump_select(m), "C1.pump")
    best = next(q for q in x["models"] if q["best"] and q["vendor"] == "Ридан")
    m["equipment"]["C1.pump"] = {"MARKA": best["model"], "ZAVOD": "Ридан", "NOM": best["nom"],
                                 "PREDV": "каталог насосов"}
    r = ENGINE.generate(m)
    p = next(q for q in r["analysis"]["pumps"] if q["key"] == "C1.pump")
    assert p["status"] == "ok" and "Номинал" in p["text"]
    assert next(q for q in r["spec"] if "C1.pump" in q["keys"])["status"] == "pre"      # до ответа изготовителя
    m["circuits"][0]["q_kw"] *= 3
    r = ENGINE.generate(m)
    p = next(q for q in r["analysis"]["pumps"] if q["key"] == "C1.pump")
    assert p["status"] == "bad" and any("не подходит" in e for c in r["checks"] for e in c["errors"])


def test_run_out_is_a_warning():
    c = pump_check("k", "t", 20, 6.7, 6.1, 0, "5:13; 10:12,9; 16:12; 20:10,7")
    assert c.qw is None and c.status == "warn" and "регулирование" in c.text


def test_protocol(tmp_path):
    m = copy.deepcopy(BASE)
    m["equipment"]["C1.pump"] = {"MARKA": "TD50-12G/2", "ZAVOD": "CNP", "QH": "5:13; 10:12,9; 16:12; 20:10,7",
                                 "PREDV": "каталог насосов"}
    out = ENGINE.pump_protocol(m, str(tmp_path / "p.docx"))
    z = zipfile.ZipFile(out["path"])
    xml = z.read("word/document.xml").decode()
    assert "ПРИНЯТО" in xml and "TD50-12G/2" in xml and any("media" in n for n in z.namelist())
