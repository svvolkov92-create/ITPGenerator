"""Правка арматуры на схеме: добавленное получает позицию, DN и потери; нужное расчёту не убирается."""
import json

import pytest
from conftest import EXAMPLES, ROOT, load_model
from pydantic import ValidationError

from generators.dxf import edits, verify
from generators.dxf.assemble import build_sheet
from itp_engine.core import Engine

ROOM = {"l": 8, "b": 5, "h": 3}
TWO = ROOT / "examples" / "example_2circ_gvs2.json"
FILTER = "C1/ps/1/2:ps_filter"


def add(at, kind, side="after", n=1):
    return {"op": "add", "at": at, "side": side, "kind": kind, "id": f"add{n}"}


def built(path, changes, **scheme):
    d = json.loads(path.read_text(encoding="utf-8"))
    return build_sheet(load_model(path, scheme={**d["scheme"], **scheme, "edits": changes}, room=ROOM), ROOT)


def order(sheet, module, code):
    """Роли элементов по ходу воды на главном участке трубопровода модуля."""
    run = max((r for r in sheet.net.runs if r.module == module and r.code == code), key=lambda r: len(r.inserts))
    return [i.meta["role"] for i in run.inserts]


def test_side_follows_the_water():
    s = built(TWO, [add(FILTER, "balance", "after", 1), add(FILTER, "ball", "before", 2)])
    roles = order(s, "C1", "Т1")
    k = roles.index("ps_filter")
    assert roles[k - 1] == "add2" and roles[k + 1] == "add1"
    slot = "C1/sr/0/6:sr_filter"                 # обратный трубопровод описан против хода воды
    s = built(TWO, [add(slot, "balance", "after")])
    roles = order(s, "C1", "Т21")
    assert roles[roles.index("sr_filter") + 1] == "add1", roles


def test_added_valve_reaches_spec_and_losses():
    a, b = built(TWO, []), built(TWO, [add(FILTER, "balance")])
    row = next(r for r in b.spec if "C1.add1" in r.keys)
    assert "балансировочный" in row.name.lower() and row.qty == 1
    pa, pb = (next(p for p in s.pipes.pipes if p.run.module == "C1" and p.run.code == "Т1") for s in (a, b))
    assert "C1.add1" in [e.key for e in pb.els] and pb.at(*pb.flows["P1"]) and \
        sum(x.dp for x in pb.at(8, 100)) > sum(x.dp for x in pa.at(8, 100))


def test_removed_and_protected():
    s = built(TWO, [{"op": "del", "at": FILTER}, {"op": "del", "at": "C1/ps/1/4:reg_valve"},
                    {"op": "del", "at": "C9/ps/1/2:ps_filter"}])
    assert "ps_filter" not in order(s, "C1", "Т1") and "reg_valve" in order(s, "C1", "Т1")
    assert s.edits[0] == "" and "расчёте" in s.edits[1] and "нет" in s.edits[2]
    states = [p.state for p in verify.params(s, ROOT) if p.item == "Ручная правка"]
    assert states == [verify.CHECK, verify.BAD, verify.BAD]


def test_place_survives_template_changes():
    s = built(TWO, [{"op": "del", "at": "C1/ps/1/7:ps_filter"}])      # номер другой, роль на трубопроводе одна
    assert s.edits[0] == "" and "ps_filter" not in order(s, "C1", "Т1")


def test_edit_without_room_is_skipped_and_others_stay():
    s = built(TWO, [add("GVS/link/1/0:link_valve", "vent"), add(FILTER, "ball", n=2)])
    assert "не помещается" in s.edits[0] and s.edits[1] == "" and "add2" in order(s, "C1", "Т1")


@pytest.mark.parametrize("rows", ["compact", "1", "2"])
@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
def test_every_kind_in_every_layout(path, rows):
    """По одному элементу каждого вида на подающий первого контура — чертёж проходит все проверки."""
    many = [add(FILTER, k, "before" if n % 2 else "after", n) for n, k in enumerate(edits.ADD, 1)]
    d = json.loads(path.read_text(encoding="utf-8"))
    d["scheme"] = {**d["scheme"], "rows": rows, "edits": many}
    r = Engine(ROOT).generate(d)
    assert not [e for e in r["edits"] if e["why"]]
    assert r["checks_ok"], [c["errors"] for c in r["checks"] if not c["ok"]]


def test_model_rejects_broken_edits():
    for bad in ({"op": "add", "at": FILTER}, {"op": "del", "at": "мусор"}, add(FILTER, "rocket")):
        with pytest.raises(ValidationError):
            load_model(TWO, scheme={"template": "IND_GVS2M", "edits": [bad]})


def test_all_documents_with_edits(tmp_path):
    d = json.loads(TWO.read_text(encoding="utf-8"))
    d["scheme"]["edits"] = [add(FILTER, "balance"), {"op": "del", "at": "C1/ps/1/1:pi"}]
    r = Engine(ROOT).release({**d, "room": ROOM}, {}, str(tmp_path), "к", None, ["eom", "ak"], True)
    assert r["checks_ok"] and len(r["files"]) > 15
