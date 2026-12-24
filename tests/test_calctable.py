"""Страница «Расчёт»: числа — те же, что в расчёте и на карточках элементов; экран сам не считает."""
import re

import pytest
from conftest import ROOT, load_model

from generators.dxf import calctable
from generators.dxf.calcparams import Hydro
from generators.dxf.model import ProjectModel

EX = ROOT / "examples" / "example_2circ_gvs2.json"
KEYS = {"q", "t1", "tau2", "g2", "g1", "kvs", "auth"}


def _hydro(connection: str = "independent") -> Hydro:
    data = load_model(EX).model_dump(mode="json")
    data["circuits"][0]["connection"] = connection
    return Hydro(ProjectModel.model_validate(data))


def _cells(table: dict) -> list[dict]:
    return [c for reg in table["regimes"].values() for row in reg.values() for c in row.values() if isinstance(c, dict)]


@pytest.mark.parametrize("connection", ["independent", "dependent", "direct"])
def test_numbers_are_those_of_the_calculation(connection):
    h = _hydro(connection)
    t = calctable.table(h)
    for rid, rows in t["regimes"].items():
        assert set(rows) == set(h.circ)
        for cid, row in rows.items():
            cc = h.circ[cid]
            r = cc.regimes[rid]
            assert (row["q"]["v"], row["g1"]["v"], row["tau2"]["v"]) == (r.q, r.g_net, r.tau2)
            assert row["kvs"]["v"] == cc.valve.kvs
            assert set(row) >= KEYS
            assert ("f" in row, "h" in row) == (cc.hx is not None, cc.c.connection != "direct")
            if "h" in row:
                assert row["h"]["v"] == cc.head
        if rid == "P1":
            for cid, row in rows.items():
                assert row["auth"]["v"] == pytest.approx(h.circ[cid].valve.auth, abs=1e-6)


def test_authority_in_other_regime_uses_losses_at_its_own_flow():
    """Потери участка меняются с расходом, как и на клапане: авторитет в Р2 не искажён потерями режима Р1."""
    h = _hydro()
    t = calctable.table(h)["regimes"]
    for cid, cc in h.circ.items():
        k = (cc.regimes["P2"].g_net / cc.regimes["P1"].g_net) ** 2
        assert k < 1
        dp, rest = cc.valve.dp * k, (cc.valve.rest - h.stage1_dp("P1")) * k + h.stage1_dp("P2")
        assert t["P2"][cid]["auth"]["v"] == pytest.approx(dp / (dp + rest), rel=0.06)   # плотность воды — своя


def test_every_number_has_formula_and_substitution():
    for c in _cells(calctable.table(_hydro())):
        assert c["title"] and c["f"] and c["s"] and c["src"]
        assert "None" not in c["s"] and "nan" not in c["s"]


def test_screen_does_not_calculate():
    """Второй расчёт в JS однажды уже разошёлся с программой — не возвращать."""
    js = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "desktop" / "ui" / "js").glob("*.js"))
    code = re.sub(r"`[^`]*`|'[^'\n]*'", "", js)
    assert "4.19" not in code and "Math.log(" not in code
