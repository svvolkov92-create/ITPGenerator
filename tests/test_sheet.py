"""Лист: формат ГОСТ 2.301, рамка и основная надпись, DN у концов трубопроводов, карта элементов."""
import ezdxf
import pytest
from conftest import ROOT, load_model

from generators.dxf import hydraulics
from generators.dxf.assemble import COMPACT, build_sheet
from generators.dxf.pickmap import pick_map
from generators.dxf.sheetformat import FORMATS, STAMP_H, STAMP_W, by_name


def test_dn_by_velocity():
    assert hydraulics.dn_for(hydraulics.flow_t_h(450, 20)) == 80       # 19,4 т/ч → v ≤ 1,2 м/с
    assert hydraulics.dn_for(None) is None
    assert hydraulics.flow_t_h(100, 0) is None


def test_formats_are_gost_2_301():
    assert by_name("A1").w == 841 and by_name("А2×3").w == 1261 and by_name("А5") is None
    areas = [w * h for _, w, h in FORMATS]
    assert areas == sorted(areas)


def test_scheme_inside_frame_and_clear_of_stamp(built):
    sheet, _ = built
    f = sheet.format
    b = sheet.all.bounds(sheet.man)
    inner = f.inner
    assert inner.x0 <= b.x0 and b.x1 <= inner.x1 and inner.y0 <= b.y0 and b.y1 <= inner.y1
    stamp = f.stamp
    for i in sheet.all.inserts:
        assert not sheet.man.block(i.block).world_rect(i.pl).overlaps(stamp, 0.0)
    for t in sheet.all.texts:
        assert not t.rect().overlaps(stamp, 0.0), t.text


def test_stamp_in_dxf(built):
    sheet, dxf = built
    doc = ezdxf.readfile(dxf)
    texts = {e.dxf.text for e in doc.modelspace().query("TEXT")}
    assert {"Изм.", "Стадия", "Листов", "Инв. № подл.", sheet.model.project.code} <= texts
    assert f"Формат {sheet.format.name}".replace("×", "x") in texts
    frame = [e for e in doc.modelspace().query("LWPOLYLINE") if e.dxf.layer == "ITP_FORMAT"]
    xs = {round(p[0], 3) for e in frame for p in e.get_points("xy")}
    sx = sheet.format.w - 5
    assert {sx - STAMP_W, sx} <= xs
    assert any(round(p[1], 3) == 5 + STAMP_H for e in frame for p in e.get_points("xy"))


def test_fixed_format_and_fallback():
    m = load_model(ROOT / "examples" / "example_1circ_gvs1.json")
    m.scheme.sheet_format = "А0"
    s = build_sheet(m, ROOT)
    assert s.format.name == "А0" and not any("формат" in w for w in s.warnings)
    m.scheme.sheet_format = "А3"
    s = build_sheet(m, ROOT)
    assert s.format.name != "А3" and any("не помещается на формат А3" in w for w in s.warnings)


def test_dn_labels_at_pipe_ends(built):
    sheet, _ = built
    labels = [t for t in sheet.d.texts if t.meta.get("dn_line")]
    assert labels and all(t.text.startswith("DN ") for t in labels)
    assert {t.meta["pipe"] for t in labels} >= {"Т1", "Т2", "Т3" if sheet.model.gvs else "Т11"}


def test_equipment_dn_wins_over_estimate():
    m = load_model(ROOT / "examples" / "example_1circ_gvs1.json")
    m.equipment["INLET.inlet_valve"] = {"DN": "150"}
    s = build_sheet(m, ROOT)
    assert s.dns["Т1"] == "DN 150"


@pytest.mark.parametrize("ex", ["example_1circ_gvs1", "example_2circ_gvs2"])
def test_pick_map(ex):
    s = build_sheet(load_model(ROOT / "examples" / f"{ex}.json"), ROOT)
    pm = pick_map(s)
    assert pm["view"]["w"] == s.format.w + 8 and pm["format"] == s.format.name
    keys = {e["key"] for e in pm["elements"]}
    assert any(k.endswith(".pump") for k in keys)
    valve = next(e for e in pm["elements"] if e["block"] == "ITP_KRAN_SHAR" and e["pos"])
    assert valve["spec"].startswith("Кран шаровой")
    t1 = next(p for p in pm["pipes"] if p["code"] == "Т1")
    assert t1["dn"].startswith("DN ") and t1["segs"]


@pytest.mark.parametrize("ex", ["example_2circ_gvs2.json", "example_2zones_booster_itp.json"])
def test_two_rows(ex):
    """Два ряда: ГВС под отоплением, магистрали переходят по стоякам за вводом, проверки 7.4 проходят."""
    from generators.dxf.checks import run_checks
    one = build_sheet(load_model(ROOT / "examples" / ex, scheme={"template": "IND_GVS2M", "rows": "1"}), ROOT)
    two = build_sheet(load_model(ROOT / "examples" / ex, scheme={"template": "IND_GVS2M", "rows": "2"}), ROOT)
    assert one.rows == 1 and two.rows == 2
    assert all(c["ok"] for c in run_checks(two).checks)
    heat, gvs = two.boxes["heating"], two.boxes["gvs"]
    assert max(r.y0 for r in gvs) < min(r.y0 for r in heat)            # ГВС ниже отопления
    w1 = one.d.bounds(one.man).x1 - one.d.bounds(one.man).x0
    w2 = two.d.bounds(two.man).x1 - two.d.bounds(two.man).x0
    assert w2 < w1 * 0.85
    risers = [p for p in two.d.polys if p.kind == "pipe" and p.meta.get("module") == "MAINS"
              and p.points[0][0] == p.points[-1][0]]
    assert len(risers) == 3
    # позиции — сначала первый ряд: теплообменник контура C1 раньше теплообменников ГВС
    pos = {i.meta.get("key"): int(i.attrs["POS"]) for i in two.d.inserts if i.attrs.get("POS")}
    assert pos["C1.hx"] < pos["GVS.hx_stage2"]


def test_auto_rows_prefers_usual_formats():
    s = build_sheet(load_model(ROOT / "examples" / "example_2zones_booster_itp.json"), ROOT)
    assert s.rows == COMPACT and s.format.name == "А1"
