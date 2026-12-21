"""Проверка собранного модуля схемы: python desktop/smoke_engine.py путь/к/itp-engine(.exe) пример.json"""
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")  # консоль Windows по умолчанию cp1252
exe, example = sys.argv[1], Path(sys.argv[2])
model = json.loads(example.read_text(encoding="utf-8"))
t0 = time.perf_counter()
p = subprocess.Popen([exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE)


def call(cmd, **args):
    p.stdin.write((json.dumps({"id": 1, "cmd": cmd, "args": args}) + "\n").encode())
    p.stdin.flush()
    resp = json.loads(p.stdout.readline())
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
    ol = call("questionnaires", model=model, path=str(Path(d) / "Опросные листы.xlsx"))
    assert Path(ol["path"]).stat().st_size > 0 and ol["count"] > 0
    print("questionnaires ok", ol["count"])
    imp = call("import_questionnaires", model=model, path=ol["path"])
    assert len(imp["positions"]) == ol["count"]
    print("import_questionnaires ok", len(imp["positions"]))
p.stdin.close()
assert p.wait(timeout=10) == 0
print("OK")
