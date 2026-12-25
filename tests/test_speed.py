"""Повторно схема не собирается и не рисуется — и при этом ответ тот же, что при сборке с нуля."""
import json

import pytest
from conftest import ROOT

from generators.dxf import routing
from itp_engine import core
from itp_engine.core import Engine

SRC = json.loads((ROOT / "examples" / "example_2circ_gvs2.json").read_text(encoding="utf-8"))


def model(**room) -> dict:
    m = json.loads(json.dumps(SRC))
    m["room"] = {"l": 8, "b": 5, "h": 2.7, **room}
    m["scheme"]["album"] = True
    return m


def plain(r: dict) -> str:
    return json.dumps({k: v for k, v in r.items() if k != "ms"}, ensure_ascii=False, sort_keys=True)


@pytest.fixture
def built(monkeypatch):
    """Счётчик настоящих сборок схемы."""
    n = []
    real = core.build_sheet
    monkeypatch.setattr(core, "build_sheet", lambda *a: n.append(1) or real(*a))
    return n


def test_one_build_for_scheme_selection_and_documents(built, tmp_path):
    e, m = Engine(ROOT), model()
    first = plain(e.generate(m))
    for cmd in (e.hx_select, e.pump_select, e.valve_select, e.fit_select):
        assert cmd(m)["items"]
    e.export(m, str(tmp_path / "s.dxf"))
    e.spec_file(m, str(tmp_path / "s"), "docx")
    e.report(m, str(tmp_path / "r.docx"))
    e.tasks_issue(m, ["ar", "ov"], str(tmp_path))
    assert len(built) == 1
    assert plain(e.generate(m)) == first                      # документы собранную схему не испортили
    assert plain(Engine(ROOT).generate(m)) == first


def test_edits_and_return_give_the_same_as_from_scratch():
    e, a, b = Engine(ROOT), model(), model()
    b["circuits"][0]["name"] = "Другое имя"
    b["room"]["l"] = 9
    for m in (a, b, a, b):
        got = plain(e.generate(m))
        routing._TRACED.clear()
        assert got == plain(Engine(ROOT).generate(m))


def test_same_drawing_is_not_sent_twice():
    e = Engine(ROOT)
    first = e.generate(model())
    items = {i["key"]: {"x": i["x"], "y": i["y"], "rot": i["rot"]} for i in first["room"]["items"] if i["x"] is not None}
    again = e.generate(model(items=items), have=first["svg_key"])
    assert first["svg"] and again["svg"] == "" and again["svg_key"] == first["svg_key"]
    m = model()
    m["project"]["object"] = "Другой объект"
    other = e.generate(m, have=first["svg_key"])
    assert other["svg"] and other["svg_key"] != first["svg_key"]
    assert e.generate(model(), hidden=["kip"], have=first["svg_key"])["svg"]


def test_moved_equipment_is_traced_again():
    e = Engine(ROOT)
    r = e.generate(model())
    items = {i["key"]: {"x": i["x"], "y": i["y"], "rot": i["rot"]} for i in r["room"]["items"] if i["x"] is not None}
    items["C1.hx"]["x"] += 0.3
    assert [t["pts"] for t in e.generate(model(items=items))["scene"]["tubes"]] != [t["pts"] for t in r["scene"]["tubes"]]


def test_memory_is_bounded():
    e = Engine(ROOT)
    for n in range(core.SHEETS_KEPT + 2):
        m = json.loads(json.dumps(SRC))
        m["project"]["code"] = str(n)
        e.generate(m)
    assert len(e._sheets) == core.SHEETS_KEPT and len(routing._TRACED) <= 8
