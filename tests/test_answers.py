"""Загрузка заполненных опросных листов и поля шага «Подбор»."""
import json

import pytest
from conftest import ROOT, load_model
from openpyxl import load_workbook

from generators.dxf import answers as an
from generators.dxf.assemble import build_sheet
from generators.dxf.elementcalc import ElementCalc
from generators.dxf.pickmap import spec_rows
from generators.dxf.questionnaire import write_questionnaires

NODATA = ROOT / "examples" / "example_2circ_gvs2_nodata.json"


@pytest.fixture(scope="module")
def sheet():
    return build_sheet(load_model(NODATA), ROOT)


def fill(path, values, key=None):
    """Пишет ответы производителя в листы по кодам полей скрытого столбца (key — только лист элемента)."""
    wb = load_workbook(path)
    for name, _pos, _block, keys, *_ in wb["_itp"].iter_rows(min_row=3, values_only=True):
        if key and key not in json.loads(keys):
            continue
        for row in wb[name].iter_rows():
            code = row[5].value if len(row) > 5 else None
            if code in values:
                row[2].value = values[code]
    wb.save(path)


def test_normalize_units():
    assert an.normalize("PSET", "6 бар") == ("0,6 МПа", "")
    assert an.normalize("PSET", 0.6) == ("0,6 МПа", "")
    assert an.normalize("DP_SET", "0,12 МПа") == ("120 кПа", "")
    assert an.normalize("DP_HX", "2 м вод. ст.")[0] == "20"
    assert an.normalize("F", 7.123) == ("7,1", "")
    assert an.normalize("DN", "DN 25") == ("25", "")
    assert an.normalize("G", "много")[1]
    assert an.normalize("MARKA", "  Ридан НН №14 ") == ("Ридан НН №14", "")
    assert an.normalize("F", None) == ("", "")


def test_roundtrip_proposals(sheet, tmp_path):
    path = tmp_path / "ol.xlsx"
    write_questionnaires(sheet.spec, path, sheet.model, "0.7")
    fill(path, {"MARKA": "НН-14", "ZAVOD": "Ридан", "F": 9.5, "MASSA": "120", "INFO": "21 пластина"}, "C1.hx")
    sheets, legacy = an.read_answers(path)
    assert not legacy
    out = an.reconcile(sheet, sheets, legacy)
    hx = next(p for p in out["positions"] if p["keys"] == ["C1.hx"])
    assert hx["keys"] == ["C1.hx"] and hx["status"] == "ok"
    got = {f["code"]: f["new"] for f in hx["fields"]}
    assert got["MARKA"] == "НН-14" and got["F"] == "9,5" and got["ZAVOD"] == "Ридан"
    assert "Число пластин" in got["INFO"]
    assert any(c["level"] == "ok" and "не меньше оценки" in c["text"] for c in hx["checks"])
    assert all(p["status"] == "empty" for p in out["positions"] if p is not hx)


def test_bad_answers_flagged(tmp_path):
    m = load_model(NODATA)
    for c in m.circuits:                   # без объёмов подача подпитки не считается — на насос нужен опросный лист
        c.volume_l = None
    sheet = build_sheet(m, ROOT)
    path = tmp_path / "ol.xlsx"
    write_questionnaires(sheet.spec, path, sheet.model, "0.7")
    fill(path, {"G": "0,5", "H": "5", "F": 1, "DP_HX": "60", "GMAX": "2"})
    out = an.reconcile(sheet, *an.read_answers(path))
    st = {p["pos"]: p for p in out["positions"]}
    texts = " ".join(c["text"] for p in st.values() for c in p["checks"])
    assert "Напор 5 м меньше требуемого" in texts and "меньше оценки" in texts
    assert "ΔpТО" in texts and "расходомера 2 м³/ч меньше" in texts
    assert {p["status"] for p in st.values()} >= {"bad", "warn"}


def test_checks_by_kind():
    valve = ElementCalc(kind="valve", need={"Q": 10.0, "KVS": 10.0, "DP_REST": 40.0, "AUTH_MIN": 0.5})
    assert an._checks(valve, {"KVS": "25"}, 5000)[0]["level"] == "bad"
    assert an._checks(valve, {"KVS": "10"}, 5000)[0]["level"] == "ok"
    rdd = ElementCalc(kind="rdd", need={"KV": 8.0, "DP_SET": 120.0})
    lv = [c["level"] for c in an._checks(rdd, {"KVS": "6,3", "DP_RANGE": "20–80"}, 5000)]
    assert lv == ["bad", "bad"]
    tank = ElementCalc(kind="tank", need={"V": 399.0, "P0": 0.2, "PSET": 1.0})
    lv = [c["level"] for c in an._checks(tank, {"V": "300", "P0": "0,1", "PMAX": "0,6"}, 5000)]
    assert lv == ["bad", "warn", "bad"]
    safety = ElementCalc(kind="safety", need={"PSET": 1.0})
    assert an._checks(safety, {"PSET": "0,6 МПа"}, 5000)[0]["level"] == "warn"


def test_lost_elements_and_legacy(sheet, tmp_path):
    path = tmp_path / "ol.xlsx"
    write_questionnaires(sheet.spec, path, sheet.model, "0.7")
    wb = load_workbook(path)
    ms = wb["_itp"]
    ms.cell(3, 4).value = json.dumps(["NOPE.hx"])
    wb.save(path)
    out = an.reconcile(sheet, *an.read_answers(path))
    assert out["positions"][0]["status"] == "missing"
    # файл без служебного листа (до 0.7.0): позиция — по номеру, поле — по формулировке
    del wb["_itp"]
    name = wb.sheetnames[1]
    for row in wb[name].iter_rows():
        if str(row[1].value).startswith("Тип, марка "):
            row[2].value = "Старый ответ"
    wb.save(path)
    sheets, legacy = an.read_answers(path)
    assert legacy
    out = an.reconcile(sheet, sheets, legacy)
    first = next(p for p in out["positions"] if p["sheet"] == name)
    assert any(f["code"] == "MARKA" and f["new"] == "Старый ответ" for f in first["fields"])


def test_not_a_questionnaire(tmp_path):
    from openpyxl import Workbook
    p = tmp_path / "x.xlsx"
    Workbook().save(p)
    with pytest.raises(ValueError, match="нет опросных листов"):
        an.read_answers(p)


def test_engine_import_command(tmp_path):
    from itp_engine.core import Engine
    model = json.loads(NODATA.read_text(encoding="utf-8"))
    eng = Engine()
    ol = eng.questionnaires(model, str(tmp_path / "ol"))["path"]
    fill(ol, {"MARKA": "M"})
    r = eng.handle({"id": 1, "cmd": "import_questionnaires", "args": {"model": model, "path": ol}})
    assert r["ok"] and all(p["fields"] for p in r["result"]["positions"])
    bad = eng.handle({"id": 2, "cmd": "import_questionnaires", "args": {"model": model, "path": str(tmp_path / "no")}})
    assert not bad["ok"] and bad["kind"] == "file"


def test_spec_fields_for_pick_step(sheet):
    rows = spec_rows(sheet)
    pump = next(r for r in rows if r["block"] == "ITP_NASOS")
    codes = [f["code"] for f in pump["fields"]]
    assert codes[:2] == ["MARKA", "ZAVOD"] and {"G", "H", "N"} <= set(codes) and codes[-1] == "PRIM"
    man = next(r for r in rows if r["block"] == "ITP_MANOMETR")
    assert any(f["code"] == "DIAP" and f["calc"] for f in man["fields"])
    hx = next(r for r in rows if r["block"] == "ITP_TO_PLAST")
    assert next(f for f in hx["fields"] if f["code"] == "F")["calc"]
