"""Подбор арматуры, приборов и баков: правила, общие ключи, влияние на расчёт, протокол."""
import json

import pytest
from conftest import EXAMPLES, ROOT

from generators.dxf import fitselect as fs
from generators.dxf.assemble import build_sheet
from generators.dxf.calcparams import num
from generators.dxf.model import ProjectModel


def _build(ex: str = "example_2circ_gvs2_nodata", equipment: dict | None = None, **tc):
    d = json.loads((ROOT / "examples" / f"{ex}.json").read_text(encoding="utf-8"))
    d["equipment"] = equipment or {}
    d["room"] = {"l": 8, "b": 5, "h": 2.7}
    d["tech_conditions"].update(tc)
    return build_sheet(ProjectModel.model_validate(d), ROOT)


def _apply(items: list[dict]) -> dict:
    """То же, что кнопка «Подобрать все» (desktop/ui/js/fittings.js, applyFit)."""
    eq: dict = {}
    for x in items:
        m = next((m for m in x["models"] if m.get("rec")), None)
        if not m:
            continue
        for k in x["keys"]:
            e = eq.setdefault(k, {})
            e |= {"MARKA": m["model"], "ZAVOD": m["vendor"], "CAT": "1"}
            if m.get("kvs"):
                e["KVS"] = str(m["kvs"]).replace(".", ",")
            if x["group"] == "press":
                e["DIAP"] = f"0–{m['top']} МПа".replace(".", ",")
            if x["group"] == "tank":
                e["V"] = str(m["v"])
            if x["group"] in ("meter", "water") or k in x["dn_keys"]:
                e["DN"] = str(m["dn"])
    return eq


@pytest.fixture(scope="module")
def nodata():
    return _build()


def test_catalogs_are_consistent():
    names = []
    for s in fs.load(ROOT):
        assert s["group"] in fs.TITLES and s["source"] and s["url"].startswith("http")
        names += [m["model"] for m in s["models"]]
        for m in s["models"]:
            assert m.get("pn") is None or 0.4 <= m["pn"] <= 4
            if "qmin" in m:
                assert 0 < m["qmin"] < m["qmax"]
        if all("kvs" in m for m in s["models"]):
            k = [m["kvs"] for m in s["models"]]
            assert k == sorted(k), s["series"]
    assert len(names) == len(set(names))


def test_every_chosen_model_fits(nodata):
    for x in fs.items(nodata, ROOT):
        for m in x["models"]:
            assert m["verdict"] == "ok"
        if x["group"] in ("ball", "check", "filter", "mud", "flex", "gate"):
            assert len({m["dn"] for m in x["models"]}) <= 1
        assert len([m for m in x["models"] if m.get("rec")]) == (1 if x["models"] else 0)


def test_meter_covers_all_regimes(nodata):
    x = next(x for x in fs.items(nodata, ROOT) if x["group"] == "meter")
    flows = [q for _, q in nodata.analysis.meter.flows]
    assert {m["vendor"] for m in x["models"]} == {"Термотроник", "Теплоком", "Взлёт"}
    for m in x["models"]:
        assert m["qmin"] <= min(flows) and max(flows) <= m["qmax"]


def test_tank_pressure_and_volume(nodata):
    tanks = [x for x in fs.items(nodata, ROOT) if x["group"] == "tank"]
    assert tanks
    for x in tanks:
        cc = nodata.hydro.circ[x["key"].split(".")[0]]
        for m in x["models"]:
            assert m["v"] >= cc.tank_v and m["pn"] >= cc.pset


def test_hot_and_high_pressure_water_excludes_weak_models():
    need = fs.Need(dn=50, t=150, p=1.58)
    check = {m["model"]: m["verdict"] for m in fs.models(fs.load(ROOT), need, "check")}
    assert check["Гранлок CVS16 DN 50"] == "pressure" and check["NVD-812R DN 50"] == "ok"      # 1,55 МПа при 150 °C
    flex = fs.models(fs.load(ROOT), fs.Need(dn=50, t=110, p=0.5), "flex")
    assert next(m for m in flex if m["dn"] == 50)["verdict"] == "temp"


def test_reason_names_available_sizes():
    ms = fs.models(fs.load(ROOT), fs.Need(dn=250, t=110, p=0.7), "gate")
    assert all(m["verdict"] != "ok" for m in ms) and "50, 65, 80" in fs.reason(ms, "gate")


def test_nothing_is_left_without_a_model(nodata):
    """Все группы, для которых есть данные, закрыты каталогами."""
    xs = fs.items(nodata, ROOT)
    assert {"em", "vent", "probe", "outdoor", "cabinet", "gate", "flex"} <= {x["group"] for x in xs}
    assert not [x["title"] for x in xs if not x["why"] and not x["models"]]


def test_automation_cabinet_code(nodata):
    x = next(x for x in fs.items(nodata, ROOT) if x["group"] == "cabinet")
    rec = next(m for m in x["models"] if m.get("rec"))
    assert rec["model"] == "КОНТУР А21-222-200-В00-К00"          # два контура отопления, один ГВС, все насосы парами
    three = fs.models(fs.load(ROOT), fs.Need(ch=(3, 1, 0)), "cabinet")
    assert all(m["verdict"] == "few" for m in three) and "задани" in fs.reason(three, "cabinet")


def test_recommended_solenoid_and_vent_hold_the_pressure():
    cat = fs.load(ROOT)
    vents = {m["model"]: m["verdict"] for m in fs.models(cat, fs.Need(dn=15, t=80, p=1.2), "vent")}
    assert vents["Гранрег КАТ88 DN 15"] == "pressure" and vents["Гранрег КАТ12 DN 15"] == "ok"
    em = {m["model"]: m["verdict"] for m in fs.models(cat, fs.Need(dn=20, t=130, p=0.6), "em") if m["dn"] == 20}
    assert sorted(em.values()) == ["ok", "temp"]


@pytest.mark.parametrize("ex", [p.stem for p in EXAMPLES])
def test_pick_all_is_stable(ex):
    """После «Подобрать все» изделия остаются подходящими, а повторный подбор ничего не меняет."""
    s = _build(ex)
    eq = _apply(fs.items(s, ROOT))
    after = fs.items(_build(ex, eq), ROOT)
    for x in after:
        assert not x["stale"], (x["title"], x["marka"], x["stale"])
        if x["models"]:
            assert x["marka"], x["title"]


def test_gauge_scale_keeps_two_digits(nodata):
    """0–0,25 МПа — шкала по ГОСТ 2405; округлённой «0–0,2» не бывает, и манометр к ней не подобрать."""
    scales = {i.attrs["DIAP"] for i in nodata.d.inserts if i.block == "ITP_MANOMETR"}
    assert "0–0,2 МПа" not in scales and "0–0,3 МПа" not in scales


def test_passport_kvs_goes_to_losses(nodata):
    s = _build(equipment=_apply(fs.items(nodata, ROOT)))
    els = [e for p in s.pipes.pipes for e in p.els if e.block == "ITP_FILTR"]
    assert els and all(e.kvs for e in els)
    assert s.pipes.losses["C1"]["sec"] != nodata.pipes.losses["C1"]["sec"]
    assert all(num(i.attrs["DN"]) for i in s.d.inserts if i.block == "ITP_KRAN_SHAR")


def test_protocol(nodata, tmp_path):
    out, n = fs.write_protocol(nodata, ROOT, tmp_path / "p", "0.20")
    assert out.suffix == ".docx" and out.stat().st_size > 5000 and n > 20
