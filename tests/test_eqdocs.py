"""Документы изготовителей: ссылки по марке, чего не хватает, сроки, реестр, загрузка файлов."""
import json
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import quote, urlsplit

import openpyxl
import pytest
import test_fitselect as pick
from conftest import ROOT

from generators.dxf import eqdocs
from generators.dxf import fitselect as fs
from itp_engine import netdocs
from itp_engine.core import Engine

TODAY = date(2026, 12, 28)


@pytest.fixture(scope="module")
def full():
    s = pick._build()
    eq = pick._apply(fs.items(s, ROOT))
    eq["C1.pump"] = {"MARKA": "RV 65-160/2", "ZAVOD": "Ридан"}
    eq["INLET.rdd"] = {"MARKA": "VFG-2R DN 40 Kvs 20 + AFP-R 0,50–3,00 бар", "ZAVOD": "Ридан"}
    eq["C1.hx"] = {"MARKA": "Своя марка 1", "ZAVOD": "Неизвестный завод"}
    return pick._build(equipment=eq)


def _item(sheet, marka, extra=None):
    return next(i for i in eqdocs.items(sheet, ROOT, extra, TODAY) if i.marka.startswith(marka))


def test_data_file_is_consistent():
    data = eqdocs.documents(ROOT)
    assert set(data["series"]) <= {v["series"] for v in eqdocs.index(ROOT).values()}
    for s in data["series"].values():
        for d in s["docs"]:
            assert d["kind"] in eqdocs.KINDS and d["state"] in ("ok", "page", "cmp") and netdocs._clean(d["url"])
            assert set(d.get("covers", [])) <= set(eqdocs.KINDS)
            assert d["state"] != "cmp" or d["note"]                # расхождение всегда объяснено


def test_ridan_pumps_have_unique_articles():
    rows = [m for s in json.loads((ROOT / "library/pumps.json").read_text("utf-8"))["series"] if s["vendor"] == "Ридан"
            for m in s["models"]]
    codes = {m["model"]: m["code"] for m in rows}
    assert len(set(codes.values())) == len(rows)
    # по страницам ridan.ru и каталогу RC.HE.15.02
    assert codes["RV 65-160/2"] == "015P2019" and codes["RV 32-200/2"] == "015P2247"
    assert codes["RMV 1-2F"] == "015P2092" and codes["RMV 20-8F"] == "015P2242" and codes["RW 32-120S"] == "015P1018"


def test_every_picked_position_has_passport_and_certificate_line(full):
    data = eqdocs.items(full, ROOT, today=TODAY)
    assert len(data) == sum(1 for r in full.spec if r.block and r.marka)
    for i in data:
        kinds = {k for d in i.docs for k in (d.kind, *d.covers)}
        assert {eqdocs.PASSPORT, eqdocs.CERT} <= kinds, i.marka
        assert all(d.url or d.state == "ask" for d in i.docs)


def test_article_page_and_compound_mark(full):
    page = next(d for d in _item(full, "RV 65").docs if d.kind == eqdocs.PAGE)
    assert page.url == "https://ridan.ru/product/015P2019/docs" and eqdocs.PASSPORT in page.covers
    assert _item(full, "VFG-2R").code == "065B2392R1"


def test_unknown_mark_only_asks(full):
    assert {d.state for d in _item(full, "Своя марка").docs} == {"ask"}


def test_expiring_type_approval_is_warned(full):
    assert "30.12.2026" in _item(full, "Питерфлоу").warn
    meter = eqdocs.items(full, ROOT, today=date(2027, 1, 5))
    assert "закончилось" in next(i for i in meter if i.marka.startswith("Питерфлоу")).warn


def test_project_links_marks_and_files(full):
    url = eqdocs.documents(ROOT)["series"]["LD КШ.Ц.Ф"]["docs"][0]["url"]
    ld = _item(full, "LD КШ.Ц.Ф").marka
    extra = {"own": {ld: [{"kind": "Сертификат", "title": "Декларация 2026", "url": "https://example.com/d.pdf"}]},
             "seen": {url: "2026-12-28"},
             "files": {"015P2019": [{"kind": "Паспорт", "title": "015P2019 Паспорт", "url": "https://ridan.ru/files/1.pdf"}]}}
    docs = _item(full, ld, extra).docs
    assert [d.state for d in docs if d.url == url] == ["seen"]
    assert [d.title for d in docs if d.kind == eqdocs.CERT] == ["Декларация 2026"]          # просить уже нечего
    pump = _item(full, "RV 65", extra).docs
    assert pump[0].title == "015P2019 Паспорт" and pump[0].scope == "article"


def test_same_series_is_one_record(full):
    g = eqdocs.merged(eqdocs.items(full, ROOT, today=TODAY))
    ld = [x for x in g if x["markas"][0].startswith("LD ")]
    assert len(ld) == 1 and len(ld[0]["pos"]) > 3 and ld[0]["name"].startswith("Кран шаровой")
    assert sum(len(x["pos"]) for x in g) == len(eqdocs.items(full, ROOT))


def test_register(full, tmp_path):
    m = full.model.model_dump()
    r = Engine(ROOT).docs_register(m, str(tmp_path / "реестр"))
    wb = openpyxl.load_workbook(r["path"])
    assert wb.sheetnames == ["Паспорта", "Расхождения"]
    ws = wb["Паспорта"]
    assert ws.max_row == 4 + r["count"] and [c.value for c in ws[4]] == eqdocs.HEAD
    links = [ws.cell(n, 9) for n in range(5, ws.max_row + 1)]
    assert all((c.value == "Открыть") == bool(c.hyperlink) for c in links) and any(c.hyperlink for c in links)
    assert wb["Расхождения"].max_row > 4


def test_empty_register_is_refused(tmp_path):
    m = pick._build().model.model_dump()
    r = Engine(ROOT).handle({"id": 1, "cmd": "docs_register", "args": {"model": m, "path": str(tmp_path / "a.xlsx")}})
    assert not r["ok"] and r["kind"] == "empty" and not list(tmp_path.iterdir())


# ---------------------------------------------------------------------- сеть: свой сервер вместо сайтов
PAGE = f"""<html><a href="/files/1977/1977336-015P2026_{quote('Паспорт')}.pdf">x</a>
<a href="/files/1977/1977337-015P2026_{quote('Руководство_по_эксплуатации')}.pdf">x</a>
<a href="/files/2042/2042904-{quote('ЕАЭС N RU Д-RU.РА08.В.71568_25')}.pdf">x</a>
<a href="/files/2042/download/2042906-{quote('Ридан_RV_Насос')}.zip">x</a>
<a href="/files/2042/2042907-RC.HE.15.04%20{quote('Насосное оборудование 2025')}.pdf">x</a>
<a href="/files/setup.exe">x</a><a href="https://other.example/a.pdf">x</a><a href="/catalog">x</a></html>"""


@pytest.fixture(scope="module")
def site():
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            path = urlsplit(self.path).path
            kinds = {"/docs": ("text/html; charset=utf-8", PAGE.encode()),
                     "/a.pdf": ("application/pdf", b"%PDF-1.4 ok"),
                     "/bad.pdf": ("application/pdf", b"<html>captcha"),
                     "/setup.exe": ("application/octet-stream", b"MZ"),
                     "/" + quote("Паспорт изделия") + ".pdf": ("application/octet-stream", b"%PDF-1.4 ok")}
            if path not in kinds:
                self.send_error(403 if path == "/closed" else 404)
                return
            self.send_response(200)
            self.send_header("Content-Type", kinds[path][0])
            self.end_headers()
            self.wfile.write(kinds[path][1])

        def log_message(self, *a):
            pass
    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


def test_article_page_files(site):
    files = netdocs.parse_files(PAGE, site + "/docs")
    assert [f["kind"] for f in files] == ["Паспорт", "Руководство", "Сертификат", "Каталог", "Модель"]
    assert files[0]["title"] == "015P2026 Паспорт" and all(f["url"].startswith(site) for f in files)


def test_download(site, tmp_path):
    out = netdocs.download(site + "/a.pdf", tmp_path / "x", 'Паспорт: "насос" 1/2')
    assert out.name == "Паспорт_ _насос_ 1_2.pdf" and out.read_bytes().startswith(b"%PDF")
    # кириллица и пробел в адресе
    assert netdocs.download(site + "/Паспорт изделия.pdf", tmp_path, "б").suffix == ".pdf"
    for path, text in (("/docs", "страница"), ("/bad.pdf", "другое содержимое"), ("/setup.exe", "страница"),
                       ("/none", "больше нет"), ("/closed", "не отдаёт")):
        with pytest.raises(ValueError, match=text):
            netdocs.download(site + path, tmp_path / "y", "a")
    assert not (tmp_path / "y").exists()


def test_check_and_bad_addresses(site):
    e = Engine(ROOT)
    assert e.docs_check(site + "/a.pdf") == {"ok": True, "text": "файл"}
    assert e.docs_check(site + "/docs")["text"] == "страница" and not e.docs_check(site + "/none")["ok"]
    for bad in ("file:///etc/passwd", "ftp://a.b/c", "нет", "http://"):
        assert not e.docs_check(bad)["ok"]
    assert e.handle({"id": 1, "cmd": "docs_files", "args": {"code": "../x"}})["kind"] == "net"
