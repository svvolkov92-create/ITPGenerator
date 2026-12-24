"""Правка положения, помещение, комплект листов, задания, изменения, обновление."""
import copy
import hashlib
import io
import json
import zipfile

import ezdxf
import pytest
from conftest import EXAMPLES, ROOT

from generators.dxf import roomplan
from generators.dxf.assemble import build_sheet
from generators.dxf.model import ProjectModel
from itp_engine import update
from itp_engine.core import Engine, UserError

BASE = json.loads(next(p for p in EXAMPLES if p.stem == "example_2circ_gvs2").read_text(encoding="utf-8"))
ENGINE = Engine()


def model(**kw):
    m = copy.deepcopy(BASE)
    m.update(kw)
    return m


def test_manual_shifts_survive_rebuild():
    r = ENGINE.generate(model())
    mv = {x["id"]: x for x in r["movable"]}
    assert len(mv) == len(r["movable"])                           # идентификаторы не повторяются
    lead = next(k for k in mv if k.startswith("leader:C1.hx"))
    m = model()
    m["scheme"]["shifts"] = {lead: [12, 16], "module:C2": [30, -10], "label:C1.ss.end": [5, -6], "module:C1": [-50, 40]}
    r2 = ENGINE.generate(m)
    mv2 = {x["id"]: x for x in r2["movable"]}
    assert r2["checks_ok"]
    assert mv2[lead]["base"] == [12, 16] and mv2[lead]["moved"]
    valve = {k: next(e["rect"][0] for e in x["pick"]["elements"] if e["key"] == "C2.reg_valve")
             for k, x in (("a", r), ("b", r2))}
    assert valve["b"] == pytest.approx(valve["a"] + 30)           # оборудование уехало, врезка в стояк осталась
    up = 0 if r2["format"] == r["format"] else r2["pick"]["view"]["h"] - r["pick"]["view"]["h"]    # лист мог стать выше
    x0, y0, x1, y1 = mv["module:C1"]["box"]
    assert mv2["module:C1"]["box"] == pytest.approx([x0, y0 + up, x1, y1 + up])     # влево и вверх модуль не уходит
    dx = mv2["label:C1.ss.end"]["box"][0] - mv["label:C1.ss.end"]["box"][0]
    assert dx == pytest.approx(5, abs=0.1)


ROOM = {"l": 8, "b": 5, "doors": [{"wall": "S", "at": 0.5, "width": 0.9}],
        "obstacles": [{"name": "Приямок", "x": 7.3, "y": 0.1, "l": 0.5, "b": 0.5, "pit": True}]}


def plan(room):
    sheet = build_sheet(ProjectModel.model_validate(model(room=room)), ROOT)
    return roomplan.make_plan(sheet)


def test_room_plan_keeps_passages():
    p = plan(ROOM)
    assert p.ok and all(i.x is not None for i in p.items)
    for n, a in enumerate(p.items):
        x0, y0, x1, y1 = a.rect
        assert x0 >= 0 and y0 >= 0 and x1 <= 8 and y1 <= 5
        for b in p.items[n + 1:]:
            need = 1.6 if {a.kind, b.kind} == {"pump", "panel"} else 0.8
            assert roomplan._gap(a.rect, b.rect) >= need - 1e-6, (a.name, b.name)


def test_small_room_reports_what_does_not_fit():
    p = plan({"l": 4, "b": 3})
    assert p.unplaced and any("не помещается" in x["text"] for x in p.problems)


def test_manual_position_is_checked():
    room = {**ROOM, "items": {"C1.pump": {"x": 0.6, "y": 0.2}}}
    p = plan(room)
    assert any("загораживает дверь" in x["text"] for x in p.problems)
    assert next(i for i in p.items if i.key == "C1.pump").manual


def test_album_sheets_layouts_and_numbers(tmp_path):
    m = model(room=ROOM)
    m["scheme"]["album"] = True
    r = ENGINE.generate(m)
    titles = [p["title"] for p in r["pages"]]
    assert titles[:3] == ["Общие данные", "Принципиальная схема", "Спецификация оборудования, изделий и материалов"]
    assert titles[-3].startswith("План ИТП") and titles[-2].startswith("Разрезы 1-1")
    assert titles[-1] == "Схема трубопроводов в аксонометрии"
    assert "<svg" in ENGINE.page(0)["svg"]
    out = ENGINE.export(m, str(tmp_path / "a.dxf"))
    assert out["checks_ok"]
    doc = ezdxf.readfile(out["dxf"])
    assert len(doc.layout_names()) == len(titles) + 1
    assert not doc.audit().errors
    single = ENGINE.generate(model())
    assert single["pages"] == []


def test_spec_sheets_contain_every_position():
    m = model()
    m["scheme"]["album"] = True
    sheet = build_sheet(ProjectModel.model_validate(m), ROOT)
    texts = [t.text for p in sheet.pages if "Спецификация" in p.title
             for t in p.d.texts if t.meta.get("kind") == "sheet"]
    assert {str(r.pos) for r in sheet.spec} <= set(texts)
    for p in sheet.pages:                                         # ничего не выходит за рамку
        if p.scheme:
            continue
        inner = p.fmt.inner.grow(0.5)
        for t in p.d.texts:
            if t.meta.get("kind") in ("sheet", "plan"):
                q = t.rect()
                assert inner.x0 <= q.x0 and q.x1 <= inner.x1 and inner.y0 <= q.y0 and q.y1 <= inner.y1, t.text


def test_revision_clouds_and_stamp():
    m = model(revisions=[{"no": 1, "doc": "15-26", "date": "22.12.26", "keys": ["C1.pump", "GVS.reg_valve"]}])
    sheet = build_sheet(ProjectModel.model_validate(m), ROOT)
    assert {t.text for t in sheet.marks.texts} == {"1-1", "1-2"}
    stamp = [t.text for t in sheet.frame.texts]
    assert "15-26" in stamp and "22.12.26" in stamp


def test_changes_between_versions():
    new = model()
    new["circuits"][0]["q_kw"] = 600
    r = ENGINE.changes(model(), new)
    assert "C1.hx" in r["keys"] and len(r["texts"]) >= len(r["keys"])
    assert ENGINE.changes(model(), model()) == {"keys": [], "texts": []}


def test_tasks_issue_and_diff(tmp_path):
    kinds = ["eom", "ak", "vk", "ar"]
    r = ENGINE.tasks_issue(model(room=ROOM), kinds, str(tmp_path))
    assert len(r["files"]) == 4 and all(v["no"] == 1 for v in r["issued"].values())
    issued = json.loads(json.dumps(r["issued"]))
    assert all(not v for v in ENGINE.tasks_diff(model(room=ROOM), issued).values())
    new = model(room=ROOM)
    new["equipment"].setdefault("C1.pump", {})["N"] = "2,2"
    d = ENGINE.tasks_diff(new, issued)
    assert any("2,2" in x["text"] for x in d["eom"]) and not d["vk"]
    r2 = ENGINE.tasks_issue(new, ["eom"], str(tmp_path), issued)
    assert r2["issued"]["eom"]["no"] == 2
    xml = zipfile.ZipFile(r2["files"][0]).read("word/document.xml").decode()
    assert "Изменения с предыдущей выдачи" in xml and "2,2" in xml


def test_report_has_regime_charts(tmp_path):
    m = model()
    m["tech_conditions"].update(p1=0.7, p2=0.35)
    z = zipfile.ZipFile(ENGINE.report(m, str(tmp_path / "r.docx"))["path"])
    pics = [n for n in z.namelist() if n.startswith("word/media/")]
    assert len(pics) >= 4 and z.read(pics[0]).startswith(b"\x89PNG")
    rels = z.read("word/_rels/document.xml.rels").decode()
    assert all(n.removeprefix("word/") in rels for n in pics)


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _fake(monkeypatch, body, digest, size=None):
    name = "ITP-Konstruktor-9.9.9-setup.exe"
    url = f"https://github.com/{update.REPO}/releases/download/v9.9.9/{name}"
    rel = {"tag_name": "v9.9.9", "assets": [{"name": name, "browser_download_url": url,
                                             "size": len(body) if size is None else size, "digest": digest}]}
    monkeypatch.setattr(update, "_get", lambda u, t: _Resp(json.dumps(rel).encode() if "api." in u else body))


def test_update_is_verified(monkeypatch, tmp_path):
    monkeypatch.setenv("ITP_USER_DIR", str(tmp_path))
    body = b"setup" * 1000
    _fake(monkeypatch, body, "sha256:" + hashlib.sha256(body).hexdigest())
    out = ENGINE.update_get("9.9.9")
    assert open(out["path"], "rb").read() == body
    _fake(monkeypatch, body, "sha256:" + "0" * 64)
    with pytest.raises(UserError, match="контрольная сумма"):
        ENGINE.update_get("9.9.9")
    _fake(monkeypatch, body, "")
    with pytest.raises(UserError, match="контрольную сумму"):
        ENGINE.update_get("9.9.9")
    with pytest.raises(UserError, match="номер версии"):
        ENGINE.update_run("../x")


def test_old_project_lists_calc_changes(tmp_path):
    p = tmp_path / "old.itp"
    data = {"format": "itp-constructor-project", "app_version": "0.9.0", "project": {}}
    p.write_text(json.dumps(data), encoding="utf-8")
    r = ENGINE.open(str(p))
    assert r["app_version"] == "0.9.0" and r["calc_changes"]
    ENGINE.save(str(p), {"ver": 1})
    assert ENGINE.open(str(p))["calc_changes"] == []
