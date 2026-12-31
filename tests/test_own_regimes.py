"""Свои проверочные режимы: совпадают с расчётом программы в её же условиях, не меняют подбор; режимная карта."""
import json
import re
import zipfile

import pytest
from conftest import EXAMPLES, ROOT, load_model
from pydantic import ValidationError

from generators.dxf import startup, verify
from generators.dxf.assemble import build_sheet
from itp_engine.core import Engine

ROOM = {"l": 8, "b": 5, "h": 3}
TU = {"p1": 0.7, "p1_min": 0.65, "p1_max": 0.75, "p2": 0.35, "p2_min": 0.3, "p2_max": 0.4}
TWO = ROOT / "examples" / "example_2circ_gvs2.json"
HEAT = ROOT / "examples" / "example_1circ_heat.json"


def sheet(path, regimes=(), **tu):
    d = json.loads(path.read_text(encoding="utf-8"))
    d["tech_conditions"].update({**TU, **tu})
    m = load_model(path, tech_conditions=d["tech_conditions"], room=ROOM, check_regimes=list(regimes))
    return build_sheet(m, ROOT)


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
def test_design_conditions_give_the_design_result(path):
    """Пустой режим — это Р1: контуры те же, зоны ГВС — как в таблице «теплообменник в трёх режимах»."""
    s = sheet(path, [{"name": "Р1"}])
    r, h = s.own[0], s.hydro
    assert r.tau1 == h.net_design()[0]
    for b in r.branches:
        assert b.state == "ok" and b.share == 1.0, (b.title, b.notes)
        want = h.circ[b.module].regimes["P1"].g_net if b.module in h.circ else \
            next(x.g_net for x in h.zones[b.module].regimes if x.id == "p1")
        assert b.heat.g == pytest.approx(want, abs=0.1)       # площадь ступеней могла вырасти по лету — расход меньше


def test_pressures_match_hydraulics_in_the_same_regime():
    s = sheet(HEAT, [{"name": "Р1"}])
    own, w = s.own[0].branches[0], s.press.states["P1_nom"].ways["C1"]
    assert (own.rest, own.have, own.open) == pytest.approx((w.rest, w.valve, w.open), rel=1e-6)
    assert own.points[-1].p == pytest.approx(s.model.tech_conditions.p2 * 1000)


def test_own_regimes_never_change_selection():
    a, b = sheet(TWO), sheet(TWO, [{"name": "Авария", "tau1": 80}, {"name": "Ремонт", "off": ["C1"], "p1": 0.5}])
    spec = [[(r.name, r.marka, r.qty, r.summary) for r in s.spec] for s in (a, b)]
    assert spec[0] == spec[1]
    assert a.hydro.rdd_set == b.hydro.rdd_set


def test_less_head_and_colder_network_give_less_heat():
    shares = [sheet(HEAT, [{"name": "x", "p1": p}]).own[0].branches[0].share for p in (0.7, 0.42, 0.38)]
    assert shares[0] == 1.0 > shares[1] > shares[2] > 0
    s = sheet(HEAT, [{"name": "x", "tau1": t} for t in (100, 85, 70)])
    shares = [r.branches[0].share for r in s.own]
    assert shares[0] > shares[1] > shares[2] > 0
    b = s.own[1].branches[0]                      # прошедший расход съедает весь напор, а не больше
    assert b.rest + b.open == pytest.approx(b.rest + b.have, abs=1)
    assert b.heat.q < s.hydro.circ["C1"].c.q_kw


def test_switched_off_circuits():
    s = sheet(TWO, [{"name": "только ГВС", "off": ["C1", "C2"]}, {"name": "ничего", "off": ["C1", "C2", "GVS"]}])
    summer, empty = s.own
    assert summer.summer and [b.module for b in summer.branches] == ["GVS"]
    want = next(x for x in s.hydro.zones["GVS"].regimes if x.id == "summer")
    assert summer.branches[0].heat.g == pytest.approx(want.g_net, rel=0.02)
    assert empty.state == "check" and not empty.branches


def test_regimes_are_validated():
    for bad in ([{"name": ""}], [{"name": "a", "tau1": 500}], [{"name": "a", "p1": -1}], [{"name": "a"}] * 4):
        with pytest.raises(ValidationError):
            load_model(HEAT, check_regimes=bad)


def test_result_reaches_checks_and_report(tmp_path):
    s = sheet(TWO, [{"name": "Авария на трассе", "tau1": 80}])
    rows = [p for p in verify.params(s, ROOT) if p.group == "Свои режимы"]
    assert rows and all(p.state == verify.CHECK for p in rows) and "нужной теплоты" in rows[0].note
    m = s.model.model_dump()
    text = _text(Engine(ROOT).report(m, str(tmp_path / "r.docx"))["path"])
    assert "Проверочный режим «Авария на трассе»" in text


def _text(path) -> str:
    return re.sub(r"<[^>]+>", " ", zipfile.ZipFile(path).read("word/document.xml").decode("utf-8"))


@pytest.mark.parametrize("conn", ["auto", "dependent", "direct"])
@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
def test_regime_map_for_every_scheme(path, conn, tmp_path):
    d = json.loads(path.read_text(encoding="utf-8"))
    for c in d["circuits"]:
        c["connection"] = conn
    d["check_regimes"] = [{"name": "Без первого контура", "off": ["C1"]}, {"name": "Холодная сеть", "tau1": 75}]
    for room in (None, ROOM):                     # без помещения длин труб нет — документ всё равно собирается
        s = build_sheet(load_model(path, circuits=d["circuits"], check_regimes=d["check_regimes"], room=room), ROOT)
        text = _text(startup.write(s, tmp_path / "x.docx", "0"))
        assert "6. Порядок пуска" in text and not re.search(r"\b(None|nan|inf)\b", text)
        assert ("I ступень" in text) == ("IND_GVS2M" in d["scheme"]["template"])
        if not d.get("gvs"):
            assert "Лето" not in text and "орячую воду" not in text


def test_gauges_agree_with_hydraulics():
    s = sheet(TWO)
    cols = startup.columns(s)
    rows = startup.gauges(s, cols)
    p = [r for r in rows if r[2] == "МПа"]
    assert p[0][1].startswith("Т1, ввод") and p[0][3] == "0,7"
    last = [r for r in p if r[1].startswith("Т2, ввод")][-1]
    assert last[3] == "0,35"                      # перед границей — давление обратного по ТУ
    drop = [r for r in p if "регулятор перепада" in r[1]][0]
    before = p[p.index(drop) - 1]
    num = [float(x[3].replace(",", ".")) for x in (before, drop)]
    assert (num[0] - num[1]) * 1000 == pytest.approx(s.press.states["P1_nom"].rdd, abs=12)


def test_test_pressures():
    rows = {r[0]: r for r in startup.tests(sheet(TWO))}
    assert rows["Трубопроводы сетевой воды"][1:3] == ["0,75", "1,05"]      # больше из 1,25·Pраб и Pраб + 0,3
