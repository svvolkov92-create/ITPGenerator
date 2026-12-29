"""ИТП без горячего водоснабжения: схема во всех раскладках и все документы; копии несохранённой работы."""
import json
import subprocess
import sys

import docx
import pytest
from conftest import ROOT

from generators.dxf import tasks, verify
from itp_engine import userlib
from itp_engine.core import Engine
from itp_engine.core import _model as _parse

BASE = json.loads((ROOT / "examples" / "example_1circ_heat.json").read_text(encoding="utf-8"))


def _model(n: int, conn: str, **scheme) -> dict:
    circuits = [{**BASE["circuits"][0], "id": f"C{i}", "name": f"Отопление {i}", "pipes": [f"Т1{i}", f"Т2{i}"],
                 "connection": conn} for i in range(1, n + 1)]
    return {**BASE, "circuits": circuits, "scheme": {**BASE["scheme"], **scheme}}


@pytest.mark.parametrize("rows", ["auto", "compact", "1", "2"])
@pytest.mark.parametrize("conn", ["independent", "dependent", "direct"])
@pytest.mark.parametrize("n", [1, 3])
def test_every_layout_passes_checks(n, conn, rows):
    for signals in ("numbers", "lines"):
        r = Engine(ROOT).generate(_model(n, conn, rows=rows, signals=signals))
        assert r["checks_ok"], [c for c in r["checks"] if not c["ok"]]
        assert not any("не построена" in w for w in r["warnings"])


def test_all_documents_do_not_mention_absent_hot_water(tmp_path):
    e = Engine(ROOT)
    m = {**_model(1, "independent"), "room": {"l": 8, "b": 5, "h": 3}}
    r = e.release(m, {}, str(tmp_path), "без ГВС", kinds=list(tasks.KINDS), uute_set=True)
    assert r["checks_ok"] and len(r["files"]) >= 18
    for f in r["files"]:
        if f.endswith(".docx") and ("УУТЭ" in f or "задание" in f):
            d = docx.Document(f)
            text = " ".join([p.text for p in d.paragraphs]
                            + [c.text for t in d.tables for x in t.rows for c in x.cells])
            assert "I ступень" not in text and "почасового графика водоразбора" not in text, f
            assert "None" not in text and "nan" not in text, f


def test_pump_groups_follow_the_connection():
    def groups(conn: str) -> str:
        s = Engine(ROOT)._sheet(_parse(_model(2, conn)))
        ec = next(i.meta["calc"] for i in s.d.inserts if i.block == "ITP_KONTROLLER")
        return next(r.value for r in ec.rows() if r.name == "Насосных групп")
    assert [groups(c) for c in ("independent", "dependent", "direct")] == ["3", "2", "0"]


def test_confirmed_position_needs_no_questionnaire():
    pump = {"MARKA": "RW 32-120S", "ZAVOD": "Ридан", "PREDV": "каталог насосов"}
    m = _model(1, "independent")

    def state(eq: dict) -> tuple[str, str]:
        s = Engine(ROOT)._sheet(_parse({**m, "equipment": {"C1.pump": eq}}))
        return next(p.state for p in verify.params(s, ROOT) if p.id == "confirm"), \
            next(r.status for r in s.spec if "C1.pump" in r.keys)
    assert state(pump) == (verify.CHECK, "pre")
    assert state({**pump, "PODTV": "подтверждено 29.12.2026"}) == (verify.OK, "ok")


# ---------------------------------------------------------------------- копии несохранённой работы
PUT = """
import sys, time
from itp_engine import userlib
userlib.draft_put(sys.argv[1], {"project": {"code": "Ш-1", "name": "Дом"}}, "")
print("ok", flush=True)
time.sleep(float(sys.argv[2]))
"""


def _run(name: str, live: float) -> subprocess.Popen:
    p = subprocess.Popen([sys.executable, "-c", PUT, name, str(live)], cwd=ROOT, stdout=subprocess.PIPE, text=True)
    assert p.stdout and p.stdout.readline().strip() == "ok"
    return p


def test_draft_is_offered_only_after_the_window_is_gone(tmp_path, monkeypatch):
    monkeypatch.setenv("ITP_USER_DIR", str(tmp_path))
    p = _run("a1", 60)
    assert userlib.draft_list()["items"] == []                  # второе окно программы ещё работает
    p.kill()
    p.wait(10)
    items = userlib.draft_list()["items"]
    assert [(x["id"], x["code"], x["newer"]) for x in items] == [("a1", "Ш-1", False)]
    assert userlib.draft_load("a1")["project"]["project"]["name"] == "Дом"
    userlib.draft_drop("a1")
    assert userlib.draft_list()["items"] == [] and not list((tmp_path / "autosave").iterdir())


def test_broken_draft_does_not_stop_the_start(tmp_path, monkeypatch):
    monkeypatch.setenv("ITP_USER_DIR", str(tmp_path))
    (tmp_path / "autosave").mkdir()
    (tmp_path / "autosave" / "x.json").write_text("{", encoding="utf-8")
    assert userlib.draft_list()["items"] == []
