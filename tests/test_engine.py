"""Модуль схемы настольной программы: команды и протокол."""
import json

from conftest import EXAMPLES, ROOT

from generators.dxf.spec import render_name
from itp_engine import VERSION
from itp_engine.core import Engine

ENGINE = Engine(ROOT)
MODEL = json.loads(next(p for p in EXAMPLES if "2circ" in p.stem).read_text(encoding="utf-8"))


def test_ping():
    r = ENGINE.handle({"id": 7, "cmd": "ping"})
    assert r == {"id": 7, "ok": True, "result": {"version": VERSION, "library": ENGINE.manifest.version}}


def test_generate_returns_svg_checks_and_spec():
    r = ENGINE.handle({"id": 1, "cmd": "generate", "args": {"model": MODEL}})
    assert r["ok"], r
    res = r["result"]
    assert res["svg"].startswith("<?xml") and "<svg" in res["svg"]
    assert res["checks_ok"] and res["template"] == "IND_GVS2M"
    assert res["counts"]["positions"] == len(res["spec"]) > 10
    json.dumps(r, ensure_ascii=True)   # ответ уходит строкой JSON


def test_layout_error_is_user_message():
    bad = dict(MODEL, circuits=[dict(MODEL["circuits"][0], id=f"C{k}", pipes=[f"Т1{k}", f"Т2{k}"])
                                for k in range(1, 8)])
    r = ENGINE.handle({"id": 1, "cmd": "generate", "args": {"model": bad}})
    assert not r["ok"] and r["kind"] == "layout" and "не более 6" in r["error"]


def test_model_error_lists_fields():
    r = ENGINE.handle({"id": 1, "cmd": "generate", "args": {"model": {"project": {}}}})
    assert not r["ok"] and r["kind"] == "model" and "circuits" in r["error"]


def test_unknown_command():
    r = ENGINE.handle({"id": 1, "cmd": "format_c"})
    assert not r["ok"] and r["kind"] == "protocol"


def test_export_writes_three_files(tmp_path):
    r = ENGINE.handle({"id": 1, "cmd": "export", "args": {"model": MODEL, "path": str(tmp_path / "ИТП схема")}})
    assert r["ok"], r
    res = r["result"]
    assert res["dxf"].endswith(".dxf")
    for k in ("dxf", "xlsx", "checks"):
        assert (tmp_path / res[k].split("/")[-1]).stat().st_size > 0


def test_save_open_roundtrip(tmp_path):
    path = tmp_path / "проект.itp"
    project = {"project": {"code": "01-ИТП"}, "circuits": [{"id": "C1"}]}
    assert ENGINE.handle({"id": 1, "cmd": "save", "args": {"path": str(path), "project": project}})["ok"]
    r = ENGINE.handle({"id": 2, "cmd": "open", "args": {"path": str(path)}})
    assert r["ok"] and r["result"]["project"] == project
    assert not list(tmp_path.glob(".itp-*"))   # временный файл не остаётся


def test_open_foreign_file_is_refused(tmp_path):
    f = tmp_path / "x.itp"
    f.write_text('{"a": 1}', encoding="utf-8")
    r = ENGINE.handle({"id": 1, "cmd": "open", "args": {"path": str(f)}})
    assert not r["ok"] and r["kind"] == "file"


def test_spec_names_without_data_have_no_dangling_labels():
    cases = {
        ("Регулятор перепада давления {MARKA} DN{DN} Kvs{KVS}, уставка {DP_SET}", ()): "Регулятор перепада давления",
        ("Клапан предохранительный {MARKA} DN{DN}, Pнастр {PSET}", (("DN", "25"),)): "Клапан предохранительный DN25",
        ("Насос {MARKA}, G={G} м³/ч, H={H} м, N={N} кВт", (("G", "1"), ("N", "2"))): "Насос G=1 м³/ч, N=2 кВт",
        ("Манометр {MARKA}, {DIAP} с краном трёхходовым", ()): "Манометр с краном трёхходовым",
        ("Термометр {MARKA}, {DIAP}, с гильзой", (("DIAP", "0–160 °C"),)): "Термометр 0–160 °C, с гильзой",
    }
    for (tpl, attrs), expected in cases.items():
        assert render_name(tpl, dict(attrs)) == expected
