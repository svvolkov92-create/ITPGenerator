"""Проверка параметров: состояния, устойчивые имена строк, требования рядом с принятым."""
import pytest
import test_fitselect as pick
from conftest import EXAMPLES, ROOT

from generators.dxf import fitselect as fs
from generators.dxf import holders, verify
from generators.dxf.assemble import build_sheet
from itp_engine.core import Engine


@pytest.fixture(scope="module")
def full():
    s = pick._build()
    return pick._build(equipment=pick._apply(fs.items(s, ROOT)))


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
def test_every_example_is_listed(path):
    ps = verify.params(pick._build(path.stem), ROOT)
    assert len({p.id for p in ps}) == len(ps)                   # по имени хранится отметка «проверено»
    assert {p.state for p in ps} <= {verify.OK, verify.CHECK, verify.BAD, verify.NONE}
    assert all(p.name for p in ps) and "None" not in " ".join(p.value + p.need + p.note for p in ps)


def test_missing_equipment_is_no_data(full):
    s = pick._build()
    empty = [p for p in verify.params(s, ROOT) if p.name == "Марка"]
    assert empty and all(p.state == verify.NONE for p in empty)
    fit = [p for p in verify.params(full, ROOT) if p.group.startswith("Арматура")]
    assert fit and all(p.state in (verify.OK, verify.CHECK) for p in fit)


def test_wrong_model_is_reported(full):
    eq = {k: dict(v) for k, v in full.model.equipment.items()}
    x = next(x for x in fs.items(full, ROOT) if x["group"] == "filter")
    other = next(m for s in fs.load(ROOT) if s["group"] == "filter" for m in s["models"] if m["dn"] == 200)
    for k in x["keys"]:
        eq[k]["MARKA"] = other["model"]
    bad = [p for p in verify.params(pick._build(equipment=eq), ROOT) if p.state == verify.BAD and p.name == "DN"]
    assert bad and bad[0].value == "200"


def test_without_a_room():
    from conftest import load_model
    ps = verify.params(build_sheet(load_model(EXAMPLES[0]), ROOT), ROOT)
    assert any(p.id == "room:none" and p.state == verify.NONE for p in ps)


def test_engine_command():
    m = pick._build().model.model_dump()
    assert Engine(ROOT).verify(m)["items"]


def test_clamps_match_the_pipe_and_the_load(full):
    assert holders.clamp(ROOT, 76.0, 100)["model"].startswith("TR2 1/2")
    assert holders.clamp(ROOT, 57.0, 100)["od"][0] <= 57 <= holders.clamp(ROOT, 57.0, 100)["od"][1]
    assert holders.clamp(ROOT, 57.0, 500) is None and holders.clamp(ROOT, 133.0, 10) is None
    rows = [r for r in full.spec if r.section in ("Изоляция", holders.SECTION)]
    assert rows and all(r.marka and r.vendor for r in rows)
