"""Чертежи в PDF: страницы своих форматов 1:1, вектор, закладки по листам."""
import json

from conftest import ROOT, load_model
from pypdf import PdfReader

from generators.dxf import pdf
from generators.dxf.assemble import build_sheet
from itp_engine.core import Engine

EX = ROOT / "examples" / "example_2circ_gvs2.json"
LIB = ROOT / "library" / "ITP_UGO_library.dxf"


def model(**scheme):
    d = json.loads(EX.read_text(encoding="utf-8"))
    return {**d, "room": {"l": 9, "b": 6, "h": 3}, "scheme": {**d["scheme"], **scheme}}


def test_pages_match_the_sheets(tmp_path):
    e = Engine(ROOT)
    m = model(album=True)
    r = e.pdf(m, str(tmp_path / "чертежи"))
    g = e.generate(m)
    doc = PdfReader(r["path"])
    assert r["path"].endswith(".pdf") and r["count"] == len(doc.pages) == len(g["pages"]) > 5
    names = [o.title for o in doc.outline]
    assert names == [f"{n}. {p['title']}" for n, p in enumerate(g["pages"], 1)]
    sheet = e._sheet_last
    for p, page in zip(sheet.pages, doc.pages, strict=True):
        assert abs(float(page.mediabox.width) - p.fmt.w * 72 / 25.4) < 0.01
        assert abs(float(page.mediabox.height) - p.fmt.h * 72 / 25.4) < 0.01
        assert "/XObject" not in page["/Resources"]                 # рисунков нет, только линии и заливки
        assert len(page.get_contents().get_data()) > 5000


def test_scheme_alone_and_true_lineweights(tmp_path):
    s = build_sheet(load_model(EX, scheme={**model()["scheme"], "album": False}), ROOT)
    out, n = pdf.write(s, LIB, tmp_path / "x.pdf")
    text = PdfReader(out).pages[0].get_contents().get_data().decode("ascii")
    assert n == 1
    assert " 0.7 w" in text and " 0.5 w" in text                      # трубы 0,7 мм, обозначения 0,5 мм
    w, h = s.format.w, s.format.h
    xs = [tuple(map(float, ln.split()[:2])) for ln in text.splitlines() if ln.endswith("S") and " m " in ln]
    assert all(-0.01 <= x <= w + 0.01 and -0.01 <= y <= h + 0.01 for x, y in xs)


def test_numbers():
    assert [pdf._n(x) for x in (0, -0.001, 1.5, 2.0, 0.126)] == ["0", "0", "1.5", "2", "0.13"]
