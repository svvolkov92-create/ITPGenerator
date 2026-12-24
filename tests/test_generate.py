"""Сквозные тесты генератора на примерах: проверки 7.4, порты в DXF, спецификация."""
import copy
import subprocess
import sys

import ezdxf
from conftest import ROOT

from generators.dxf.checks import run_checks
from generators.dxf.drawing import PolyP


def test_checks_pass(built):
    sheet, dxf = built
    pr = run_checks(sheet, dxf)
    assert pr.ok, pr.text()


def test_ports_in_dxf_match_manifest_transform(built):
    """То, что увидит CAD (POINT портов во вставках), совпадает с расчётом по манифесту."""
    sheet, dxf = built
    doc = ezdxf.readfile(dxf)
    man = sheet.man
    names = {b.name: [e.get_xdata("ITP_PORT")[0][1] for e in b if e.dxftype() == "POINT" and e.dxf.layer == "ITP_PORT"]
             for b in doc.blocks if b.name.startswith("ITP_")}
    refs = [e for e in doc.modelspace() if e.dxftype() == "INSERT"]
    ours = sheet.all.inserts
    assert len(refs) == len(ours)
    checked = 0
    for ref, ins in zip(refs, ours, strict=True):
        assert ref.dxf.name == ins.block
        pts = [e for e in ref.virtual_entities() if e.dxftype() == "POINT" and e.dxf.layer == "ITP_PORT"]
        actual = dict(zip(names[ref.dxf.name], [(e.dxf.location.x, e.dxf.location.y) for e in pts], strict=True))
        for pname, pd in man.block(ins.block).ports.items():
            ex = ins.pl.point(pd.pos)
            ax, ay = actual[pname]
            assert abs(ax - ex[0]) < 1e-6 and abs(ay - ex[1]) < 1e-6, (ins.block, pname)
            checked += 1
    assert checked > 100


def test_layers_and_units(built):
    _, dxf = built
    doc = ezdxf.readfile(dxf)
    assert doc.dxfversion == "AC1027" and doc.header["$INSUNITS"] == 4
    assert doc.layers.get("ITP_PORT").dxf.plot == 0
    layers = {e.dxf.layer for e in doc.modelspace()}
    assert {"ITP_UGO", "ITP_T1", "ITP_T2", "ITP_SIGNAL", "ITP_VYNOSKA"} <= layers


def test_spec_matches_scheme(built):
    sheet, _ = built
    counted = [i for i in sheet.d.inserts if sheet.man.block(i.block).counted]
    assert sum(r.qty for r in sheet.spec if r.block) == len(counted)
    assert [r.pos for r in sheet.spec] == list(range(1, len(sheet.spec) + 1))
    assert {i.attrs["POS"] for i in counted} == {str(r.pos) for r in sheet.spec if r.block}


def _broken(sheet):
    s = copy.copy(sheet)
    s.d = copy.deepcopy(sheet.d)
    s.leaders = copy.deepcopy(sheet.leaders)
    return s


def test_checks_catch_disconnected_port(built):
    sheet, _ = built
    s = _broken(sheet)
    victim = next(p for p in s.d.polys if p.kind == "pipe" and p.meta.get("module") not in ("MAINS",))
    s.d.polys.remove(victim)
    pr = run_checks(s)
    assert not pr.checks[0]["ok"]


def test_checks_catch_overlap(built):
    sheet, _ = built
    s = _broken(sheet)
    a, b = [i for i in s.d.inserts if i.block == "ITP_KRAN_SHAR"][:2]
    b.pl = a.pl
    assert not run_checks(s).checks[1]["ok"]


def test_checks_catch_missing_position(built):
    sheet, _ = built
    s = _broken(sheet)
    next(i for i in s.d.inserts if i.block == "ITP_NASOS").attrs["POS"] = ""
    assert not run_checks(s).checks[2]["ok"]


def test_checks_catch_wrong_pipe_code(built):
    sheet, _ = built
    s = _broken(sheet)
    s.d.polys.append(PolyP([(0, -900), (10, -900)], "ITP_T12", "pipe", "Т12"))
    s.expected_codes = set(sheet.expected_codes) - {"Т12"}
    assert not run_checks(s).checks[3]["ok"]


def test_library_validator():
    r = subprocess.run([sys.executable, str(ROOT / "library" / "validate_library.py"),
                        str(ROOT / "library" / "ITP_UGO_library.dxf"), str(ROOT / "library" / "ITP_UGO_manifest.json")],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout
