"""0.8: трубопроводы по участкам, слои просмотра, ТУ из PDF, каталог и шаблоны мастерской, записка, комплект."""
import base64
import json
import zipfile

import pytest
from conftest import ROOT

from generators.dxf import tu_pdf
from itp_engine.core import Engine

EX = ROOT / "examples" / "example_2circ_gvs2_nodata.json"


@pytest.fixture(scope="module")
def eng():
    return Engine(ROOT)


@pytest.fixture(scope="module")
def model():
    return json.loads(EX.read_text(encoding="utf-8"))


@pytest.fixture
def userdir(tmp_path, monkeypatch):
    monkeypatch.setenv("ITP_USER_DIR", str(tmp_path / "user"))
    return tmp_path / "user"


def test_pipe_runs_have_flow_and_items(eng, model):
    r = eng.generate(model)
    t21 = next(p for p in r["pick"]["pipes"] if p["code"] == "Т21")
    assert t21["color"].startswith("#")
    run = t21["runs"][0]
    assert run["module"] == "C1" and run["g"] > 0 and run["dn"].startswith("DN") and run["v"] > 0
    assert any("насос" in x for x in run["items"])
    t1 = next(p for p in r["pick"]["pipes"] if p["code"] == "Т1")
    assert {x["module"] for x in t1["runs"]} >= {"INLET", "C1"}
    # ответвление без подобранной арматуры — DN по арматуре участка, а не по магистрали
    runs = {x["module"]: x for x in t1["runs"]}
    assert runs["C2"]["dn"] != runs["MAINS"]["dn"] and 0.3 < runs["C2"]["v"] < 2.5


def test_empty_fields_named_in_model_error(eng, model):
    bad = json.loads(json.dumps(model))
    bad["circuits"][0]["q_kw"] = None
    r = eng.handle({"id": 1, "cmd": "generate", "args": {"model": bad}})
    assert not r["ok"] and r["kind"] == "model" and "circuits.0.q_kw: не заполнено" in r["error"]


def test_render_hidden_layers(eng, model):
    full = eng.generate(model)["svg"]
    bare = eng.render(["kip", "auto", "leaders", "dn"])["svg"]
    assert 0 < len(bare) < len(full) * 0.9
    assert eng.render([])["svg"] == eng.render(["unknown"])["svg"]


TU_TEXT = """ТЕХНИЧЕСКИЕ УСЛОВИЯ № 12-345/ТС от 02.12.2026
Температурный график 130/70 °С со срезкой на 110 °С, точка излома графика 70 °С.
Давление в подающем трубопроводе в точке подключения от 0,65 до 0,75 МПа.
Давление в обратном трубопроводе 3,5 кгс/см2.
Статическое давление 45 м вод. ст.
Нагрузка на отопление и вентиляцию 0,525 Гкал/ч, на горячее водоснабжение 0,327 Гкал/ч."""


def test_tu_text_parsing():
    got = {f.path: f.value for f in tu_pdf.parse(tu_pdf.Text([TU_TEXT]))}
    assert got["project.tuNo"] == "ТУ № 12-345/ТС от 02.12.2026"
    assert got["tu.p1.1"] == 0.65 and got["tu.p1.2"] == 0.75 and got["tu.p2.0"] == pytest.approx(0.343, abs=1e-3)
    assert got["tu.pst"] == pytest.approx(0.441, abs=1e-3)
    assert (got["tu.tau1"], got["tu.tau2"], got["tu.cut"], got["tu.brk"]) == (130, 70, 110, 70)
    assert got["tu.qHeat"] == pytest.approx(610.6, abs=0.1) and got["tu.qGvs"] == pytest.approx(380.3, abs=0.1)


def test_tu_pdf_roundtrip(eng, tmp_path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig = plt.figure(figsize=(8.27, 11.7))
    for i, line in enumerate(TU_TEXT.splitlines()):
        fig.text(0.05, 0.95 - i * 0.03, line, fontsize=8)
    pdf = tmp_path / "tu.pdf"
    fig.savefig(pdf)
    plt.close(fig)
    r = eng.parse_tu(str(pdf))
    paths = {f["path"] for f in r["found"]}
    assert {"tu.tau1", "tu.p1.1", "tu.qGvs"} <= paths and r["pages"] == 1
    # перетаскивание в окно: содержимое файла в base64 вместо пути
    r2 = eng.parse_tu(data=base64.b64encode(pdf.read_bytes()).decode())
    assert r2["found"] == r["found"]
    junk = eng.handle({"id": 1, "cmd": "parse_tu", "args": {"data": "не base64"}})
    assert not junk["ok"] and junk["kind"] == "file"
    blank = tmp_path / "blank.pdf"
    plt.figure().savefig(blank)
    bad = eng.handle({"id": 1, "cmd": "parse_tu", "args": {"path": str(blank)}})
    assert not bad["ok"] and "скан" in bad["error"]


def test_catalog_match(eng, model, userdir):
    eng.catalog_put([{"kind": "pump", "MARKA": "Малый", "G": "1", "H": "2"},
                     {"kind": "pump", "MARKA": "Подходящий", "G": "21", "H": "8", "ZAVOD": "Завод"},
                     {"kind": "pump", "MARKA": "Большой", "G": "60", "H": "30"},
                     {"kind": "valve", "MARKA": "Клапан", "KVS": "10", "DN": "25"}])
    assert (userdir / "catalog.json").exists() and len(eng.catalog_get()["items"]) == 4
    r = eng.catalog_match(model, ["C1.pump"])
    assert r["kind"] == "pump" and r["total"] == 3
    assert r["items"][0]["fields"]["MARKA"] == "Подходящий" and r["items"][0]["level"] in ("ok", "warn")
    assert r["items"][-1]["level"] == "bad"
    with pytest.raises(Exception, match="нет марки"):
        eng.catalog_put([{"kind": "pump"}])


def test_templates(eng, userdir):
    eng.template_save("Жилой дом · 2 контура", {"circuits": [1, 2]}, "типовой")
    assert [t["name"] for t in eng.templates()["items"]] == ["Жилой дом · 2 контура"]
    assert eng.template_load("Жилой дом · 2 контура")["project"] == {"circuits": [1, 2]}
    eng.template_delete("Жилой дом · 2 контура")
    assert eng.templates()["items"] == []


def test_report_and_release(eng, model, tmp_path):
    rep = eng.report(model, str(tmp_path / "записка"))
    assert rep["path"].endswith(".docx")
    with zipfile.ZipFile(rep["path"]) as z:
        xml = z.read("word/document.xml").decode("utf-8")
    assert "РАСЧЁТНАЯ ЗАПИСКА" in xml and "Формула и подстановка" in xml and "СП 131.13330.2025" in xml
    r = eng.release(model, {"x": 1}, str(tmp_path), "00.00.00-ИТП версия 2")
    names = sorted(p.split("/")[-1].split("\\")[-1] for p in r["files"])
    assert any(n.endswith("схема.dxf") for n in names) and any(n.endswith("расчётная записка.docx") for n in names)
    assert any(n.endswith(".itp") for n in names) and any("опросные листы" in n for n in names)
