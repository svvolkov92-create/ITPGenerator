"""0.9: подбор теплообменников по каталогу Ридан НН и протокол подбора."""
import json
import zipfile

import pytest
from conftest import ROOT

from generators.dxf.calcparams import HxCalc
from generators.dxf.hxselect import check, load
from itp_engine.core import Engine

EX = ROOT / "examples" / "example_2circ_gvs2_nodata.json"


@pytest.fixture(scope="module")
def eng():
    return Engine(ROOT)


@pytest.fixture
def model():
    return json.loads(EX.read_text(encoding="utf-8"))


def test_catalog_is_consistent():
    ms = load(ROOT)["models"]
    assert len(ms) == 34 and len({m["model"] for m in ms}) == 34
    assert all(0 < m["f"] < m["f_max"] for m in ms)


def test_check_matches_hand_calculation():
    # 450 кВт, 110→65 / 60→80 °C, k = 5000, запас 10 %: F = 7,10 м²
    hx = HxCalc("ТО", "", 450, 450, 110, 65, 60, 80, 8.592, 19.332, 1, 13.953, 7.0954)
    by = {m["model"]: check(m, hx, 3) for m in load(ROOT)["models"]}
    assert (by["НН№07"]["n"], by["НН№07"]["n_max"], by["НН№07"]["verdict"]) == (102, 113, "ok")
    assert by["НН№14"]["n"] == 48 and by["НН№20"]["n_max"] == 109      # 22,89/0,21 без ошибки округления
    assert by["НН№02"]["verdict"] == "area" and by["НН№08"]["verdict"] == "velocity"
    assert by["НН№201"]["verdict"] == "large"                          # DN 500 на 19 т/ч
    assert by["НН№14"]["v_cold"] == pytest.approx(2.81, abs=0.02)


def test_select_covers_every_exchanger(eng, model):
    r = eng.hx_select(model)
    assert {x["key"] for x in r["items"]} == {"C1.hx", "C2.hx", "GVS.hx_stage1", "GVS.hx_stage2"}
    for x in r["items"]:
        assert x["pos"] and sum(m["best"] for m in x["models"]) == 1
        best = next(m for m in x["models"] if m["best"])
        assert best["area"] >= x["f_need"] - 0.01 and best["n"] <= best["n_max"]


def _pick(eng, model, key="C1.hx"):
    x = next(i for i in eng.hx_select(model)["items"] if i["key"] == key)
    b = next(m for m in x["models"] if m["best"])
    model.setdefault("equipment", {})[key] = {
        "MARKA": b["model"], "ZAVOD": "Ридан", "F": str(b["area"]).replace(".", ","), "PREDV": str(b["n"])}
    return b


def test_preselection_stays_preliminary(eng, model, tmp_path):
    before = eng.generate(model)
    b = _pick(eng, model)
    r = eng.generate(model)
    row = next(x for x in r["spec"] if "C1.hx" in x["keys"])
    assert row["marka"] == b["model"] and row["status"] == "pre"
    assert r["questionnaires"] == before["questionnaires"]           # опросный лист всё равно нужен
    assert not any("повторите подбор" in w for w in row["calc"]["warnings"])
    model["circuits"][0]["q_kw"] *= 2                                 # нагрузка выросла — подбор устарел
    row = next(x for x in eng.generate(model)["spec"] if "C1.hx" in x["keys"])
    assert any("повторите подбор" in w for w in row["calc"]["warnings"])


def test_answer_with_same_model_confirms(eng, model, tmp_path):
    from openpyxl import load_workbook
    b = _pick(eng, model)
    ol = tmp_path / "ol.xlsx"
    eng.questionnaires(model, str(ol))
    wb = load_workbook(ol)
    n = 0
    for ws in wb.worksheets:
        for rw in ws.iter_rows():
            if len(rw) > 5 and rw[5].value == "MARKA":
                rw[2].value, n = b["model"], n + 1
    assert n
    wb.save(ol)
    imp = eng.import_questionnaires(model, str(ol))
    pos = next(p for p in imp["positions"] if "C1.hx" in p["keys"])
    assert next(x for x in pos["fields"] if x["code"] == "MARKA")["apply"]


def test_protocol(eng, model, tmp_path):
    b = _pick(eng, model)
    r = eng.hx_protocol(model, str(tmp_path / "Протокол"))
    assert r["count"] == 4 and r["path"].endswith(".docx")
    xml = zipfile.ZipFile(r["path"]).read("word/document.xml").decode()
    for s in ("ПРОТОКОЛ ПОДБОРА", "НН№201", "не данные изготовителя", "ПРИНЯТО",
              f"Принято: {b['model']}", "Модель не принята"):
        assert s in xml
    rel = eng.release(model, {"ver": 1}, str(tmp_path), "Комплект")
    assert any("протокол подбора ТО" in x for x in rel["files"])
