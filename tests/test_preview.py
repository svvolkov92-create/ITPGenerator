"""Просмотр документов до выпуска, вариант без замены показанной схемы, возврат, согласованный с ТСО."""
import json

import pytest
from conftest import ROOT

from itp_engine.core import Engine, UserError

EX = ROOT / "examples" / "example_2circ_gvs2_nodata.json"


@pytest.fixture(scope="module")
def eng():
    return Engine(ROOT)


@pytest.fixture
def model():
    return json.loads(EX.read_text(encoding="utf-8"))


@pytest.mark.parametrize("kind,word", [("report", "РАСЧЁТНАЯ ЗАПИСКА"), ("startup", "РЕЖИМНАЯ КАРТА"),
                                       ("protocols", "ПРОТОКОЛ ПОДБОРА"), ("questionnaires", "Опросные листы"),
                                       ("uute", "УЗЛА УЧЁТА"), ("eom", "ЗАДАНИЕ № 1"), ("ar", "АР, КР")])
def test_every_document_has_a_preview(eng, model, kind, word):
    assert word in eng.preview(model, kind)["html"]


def test_preview_escapes_project_text(eng, model):
    model["project"]["object"] = "<img src=x onerror=alert(1)>"
    html = eng.preview(model, "report")["html"]
    assert "<img src=x" not in html and "&lt;img src=x" in html
    with pytest.raises(UserError):
        eng.preview(model, "нет такого")


def test_trial_keeps_the_shown_scheme(eng, model):
    model["scheme"]["album"] = True
    shown = eng.generate(model)
    title = eng.page(0)["title"]
    model["circuits"][0]["q_kw"] = 200
    r = eng.generate(model, trial=True)
    assert r["svg"] == "" and r["summary"]["g_net"] < shown["summary"]["g_net"]
    assert eng.page(0)["title"] == title and eng._drawn[0] == shown["svg_key"]


def test_return_agreed_with_the_network(eng, model):
    over = [w for w in eng.generate(model)["calc_warnings"] if "возврат в сеть" in w]
    assert len(over) == 2
    model["circuits"][0].update(return_max=65, return_doc="письмо № 3")
    r = eng.generate(model)
    left = [w for w in r["calc_warnings"] if "возврат в сеть" in w]
    assert len(left) == 1 and "C2" in left[0]
    cell = r["calc"]["regimes"]["P1"]["C1"]["tau2"]
    assert not cell["bad"] and "согласован" in cell["note"]
    assert "письмо № 3" in eng.preview(model, "report")["html"]
    model["circuits"][0]["return_max"] = 62                                  # согласовано меньше, чем получается
    assert len([w for w in eng.generate(model)["calc_warnings"] if "возврат в сеть" in w]) == 2
