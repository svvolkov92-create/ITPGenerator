"""Проверка собранного модуля схемы: python desktop/smoke_engine.py путь/к/itp-engine(.exe) пример.json"""
import base64
import io
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")  # консоль Windows по умолчанию cp1252
exe, example = sys.argv[1], Path(sys.argv[2])
model = json.loads(example.read_text(encoding="utf-8"))
t0 = time.perf_counter()
user = tempfile.mkdtemp(prefix="itp-user-")       # каталог и шаблоны мастерской — не в профиль сборочной машины
p = subprocess.Popen([exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env={**os.environ, "ITP_USER_DIR": user})


def raw(cmd, **args):
    p.stdin.write((json.dumps({"id": 1, "cmd": cmd, "args": args}) + "\n").encode())
    p.stdin.flush()
    return json.loads(p.stdout.readline())


def call(cmd, **args):
    resp = raw(cmd, **args)
    assert resp["ok"], resp
    return resp["result"]


print("ping", call("ping"), f"{time.perf_counter() - t0:.1f} с")
t = time.perf_counter()
r = call("generate", model=model)
assert r["svg"].startswith("<?xml") and r["checks_ok"], r["checks"]
print(f"generate {r['template']} {r['counts']} {time.perf_counter() - t:.2f} с")
with tempfile.TemporaryDirectory() as d:
    out = call("export", model=model, path=str(Path(d) / "Проверка ИТП.dxf"))
    for k in ("dxf", "xlsx", "checks"):
        assert Path(out[k]).stat().st_size > 0, k
    print("export ok", out["checks_ok"])
    for kind in ("docx", "xlsx"):
        sp = call("spec_file", model=model, path=str(Path(d) / "Спецификация"), kind=kind)
        assert sp["path"].endswith(kind) and Path(sp["path"]).stat().st_size > 0
    print("spec_file ok", sp["count"])
    ol = call("questionnaires", model=model, path=str(Path(d) / "Опросные листы.xlsx"))
    assert Path(ol["path"]).stat().st_size > 0 and ol["count"] > 0
    print("questionnaires ok", ol["count"])
    imp = call("import_questionnaires", model=model, path=ol["path"])
    assert len(imp["positions"]) == ol["count"]
    print("import_questionnaires ok", len(imp["positions"]))
    assert len(call("render", hidden=["kip", "dn"])["svg"]) < len(r["svg"])
    print("render ok")
    rep = call("report", model=model, path=str(Path(d) / "Записка.docx"))
    assert Path(rep["path"]).stat().st_size > 0
    print("report ok")
    dwg = call("pdf", model=model, path=str(Path(d) / "Чертежи.pdf"))
    assert Path(dwg["path"]).read_bytes()[:5] == b"%PDF-" and dwg["count"] >= 1, dwg
    print("pdf ok, pages:", dwg["count"])
    x = next(i for i in call("fit_select", model=model)["items"] if any(m["best"] for m in i["models"]))
    best = next(m for m in x["models"] if m["best"])
    eq = {**model.get("equipment", {}), **{k: {"MARKA": best["model"], "ZAVOD": best["vendor"]} for k in x["keys"]}}
    assert call("documents", model={**model, "equipment": eq})["items"]
    reg = call("docs_register", model={**model, "equipment": eq}, path=str(Path(d) / "Реестр.xlsx"))
    print("documents ok", reg["count"])
    hx = call("hx_select", model=model)
    assert hx["items"] and all(any(m["best"] for m in x["models"]) for x in hx["items"])
    pr = call("hx_protocol", model=model, path=str(Path(d) / "Протокол.docx"))
    assert Path(pr["path"]).stat().st_size > 0 and pr["count"] == len(hx["items"])
    print("hx_select, hx_protocol ok", pr["count"])
    ps = call("pump_select", model=model)
    assert any(m["best"] for x in ps["items"] for m in x["models"])
    pp = call("pump_protocol", model=model, path=str(Path(d) / "Насосы.docx"))
    assert Path(pp["path"]).stat().st_size > 0
    print("pump_select, pump_protocol ok", pp["count"])
    vs = call("valve_select", model=model)
    assert any(m["best"] for x in vs["items"] for m in x["models"])
    vp = call("valve_protocol", model=model, path=str(Path(d) / "Клапаны.docx"))
    assert Path(vp["path"]).stat().st_size > 0
    print("valve_select, valve_protocol ok", vp["count"])
    ft = call("fit_select", model=model)
    assert any(m["best"] for x in ft["items"] for m in x["models"])
    fp = call("fit_protocol", model=model, path=str(Path(d) / "Арматура.docx"))
    assert Path(fp["path"]).stat().st_size > 0
    print("fit_select, fit_protocol ok", fp["count"])
    rel = call("release", model=model, project={"ver": 1}, folder=d, name="Комплект версия 1")
    assert len(rel["files"]) >= 5 and all(Path(f).exists() for f in rel["files"])
    print("release ok", len(rel["files"]))
    m2 = json.loads(json.dumps(model))
    m2["scheme"]["album"] = True
    m2["circuits"][1]["connection"] = "dependent"
    m2["room"] = {"l": 9, "b": 6, "doors": [{"wall": "S", "at": 0.5, "width": 0.9}]}
    g2 = call("generate", model=m2)
    assert g2["checks_ok"] and g2["analysis"]["meter"]["svg"] and g2["room"]["items"] and len(g2["pages"]) >= 4
    assert "<svg" in call("page", n=0)["svg"]
    tk = call("tasks_issue", model=m2, kinds=["eom", "ak", "vk", "ar"], folder=d)
    assert len(tk["files"]) == 4 and all(Path(f).exists() for f in tk["files"])
    assert call("changes", old=model, new=m2)["keys"]
    print("0.10: режимы, листы, план, задания ok", len(g2["pages"]))
    call("catalog_put", items=[{"kind": "pump", "MARKA": "Проверка", "G": "10", "H": "10"}])
    assert call("catalog_match", model=model, keys=["C1.pump"])["total"] == 1
    call("template_save", name="Проверка", project={"ver": 1})
    assert [t["name"] for t in call("templates")["items"]] == ["Проверка"]
    print("catalog, templates ok")
from pypdf import PdfWriter  # noqa: E402  pypdf в собранном модуле: пустой PDF без текста — понятный отказ

buf = io.BytesIO()
w = PdfWriter()
w.add_blank_page(200, 200)
w.write(buf)
tu = raw("parse_tu", data=base64.b64encode(buf.getvalue()).decode())
assert not tu["ok"] and tu["kind"] == "file" and "скан" in tu["error"], tu
print("parse_tu ok")
p.stdin.close()
assert p.wait(timeout=10) == 0
print("OK")
