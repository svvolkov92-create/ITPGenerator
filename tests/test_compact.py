"""Компактная раскладка: ввод в одну линию с первым контуром, остальные модули — рядами под ним."""
import pytest
from conftest import ROOT, load_model

from generators.dxf import assemble
from generators.dxf.assemble import COMPACT, build_sheet
from generators.dxf.checks import run_checks
from generators.dxf.dsl import LayoutError

CASES = [("example_1circ_gvs1", "IND_GVS1"), ("example_2circ_gvs2", "IND_GVS2M"),
         ("example_2zones_booster_itp", "IND_GVS2M"), ("example_2zones_external_gvs1", "IND_GVS1")]


def sheet(ex, template, rows="compact", connection=None, hx=None, **scheme):
    m = load_model(ROOT / "examples" / f"{ex}.json", scheme={"template": template, "rows": rows, **scheme})
    for c in m.circuits:
        c.connection, c.hx_redundancy = connection or c.connection, hx or c.hx_redundancy
        if connection == "direct":
            c.t_supply, c.t_return = 130, 70
    return build_sheet(m, ROOT)


@pytest.mark.parametrize("ex, template, fmt", [(*CASES[0], "А2"), (*CASES[1], "А2"), (*CASES[2], "А1")])
def test_usual_schemes_fit_small_sheets(ex, template, fmt):
    s = sheet(ex, template, "auto")
    assert s.rows == COMPACT and s.format.name == fmt


@pytest.mark.parametrize("connection", ["independent", "dependent", "direct"])
@pytest.mark.parametrize("ex, template", CASES)
def test_same_scheme_as_in_rows(ex, template, connection):
    """Раскладка меняет только место на листе: проверки 7.4, спецификация и расходы участков — те же."""
    a, b = (sheet(ex, template, rows, connection, "2x50") for rows in ("2", "compact"))
    drawing = [c for c in run_checks(b).checks if c["check"].split()[0] in
               ("Порты", "Нет", "Каждая", "Обозначения", "Трубопроводы")]
    assert len(drawing) == 5 and all(c["ok"] for c in drawing), drawing

    def spec(s):
        return sorted((r.block, r.name, r.qty) for r in s.spec if r.block)

    def flows(s):
        return {i.meta["key"]: i.meta["flow"][:2] for i in s.d.inserts if i.meta.get("key") and "flow" in i.meta}
    assert spec(a) == spec(b)
    fa, fb = flows(a), flows(b)
    assert fa.keys() == fb.keys()
    for k in fa:       # подпитка отбирается из общего обратного после всех возвратов: расход тот же, вода другая
        n = 1 if k.startswith("MU.") else 2
        assert fa[k][:n] == pytest.approx(fb[k][:n]), k


def test_inlet_continues_into_first_circuit():
    s = sheet(*CASES[1])
    at = {i.meta.get("key"): i.pl.insert for i in s.d.inserts if i.meta.get("key")}
    assert at["INLET.meter_valve_1"][1] == at["C1.reg_valve"][1]
    inlet, mu = s.module_boxes["INLET"], s.module_boxes["MU"]
    assert mu.y1 < inlet.y0 and mu.x0 < inlet.x1                     # подпитка — под вводом
    rows = [s.module_boxes[k] for k in ("C1", "C2", "GVS")]
    assert all(lo.y1 < up.y0 for up, lo in zip(rows, rows[1:], strict=False))


def test_riser_marks_stay_clear_of_crossings():
    """Обозначение или стрелка на пересечении труб читались бы как соединение — и расчёт участков их так и видел."""
    s = sheet(*CASES[2], connection="dependent")
    level = [(a, b, p) for p in s.d.polys if p.kind == "pipe" for a, b in p.segments() if a[1] == b[1]]
    ends = [q for p in s.d.polys if p.meta.get("riser") for q in p.points]
    nodes = {i.pl.insert for i in s.d.inserts if i.block == "ITP_UZEL"}
    for x, y in ends:
        assert (x, y) in nodes or not any(a[1] == y and min(a[0], b[0]) < x < max(a[0], b[0]) for a, b, _ in level)


def test_tables_stay_in_their_column():
    s = sheet(*CASES[2])
    right = min(i.pl.insert[0] for i in s.d.inserts if i.meta.get("module") == "GVS")
    texts = [t for t in s.d.texts if t.meta.get("kind") in ("table", "notes")]
    assert texts and max(t.rect().x1 for t in texts) < right
    cells = [t for t in texts if t.meta.get("kind") == "table"]
    for n, t in enumerate(cells):
        assert not any(t.rect().overlaps(u.rect(), 0.05) for u in cells[n + 1:]), t.text


def test_manual_module_shift_keeps_scheme_whole():
    s = sheet(*CASES[1], shifts={"module:C2": (30, -10), "module:MU": (0, -20), "module:C1": (10, -10)})
    assert all(c["ok"] for c in run_checks(s).checks)


def test_auto_falls_back_to_rows(monkeypatch):
    """Модуль заказчика, который не ложится под стояки, не мешает собрать схему прежней раскладкой."""
    def broken(*_):
        raise LayoutError("нет")
    monkeypatch.setattr(assemble, "_compact", broken)
    monkeypatch.setattr(assemble, "_ROWS_CHOICE", {})
    assert sheet(*CASES[0], "auto").rows in (1, 2)
