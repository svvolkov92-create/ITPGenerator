"""Настройки мастерской: хранение, проверка значений, состав комплекта выпуска."""
import json

import pytest
from conftest import ROOT

from itp_engine.core import Engine, UserError

EX = ROOT / "examples" / "example_2circ_gvs2_nodata.json"


@pytest.fixture(scope="module")
def eng():
    return Engine(ROOT)


@pytest.fixture(autouse=True)
def userdir(tmp_path, monkeypatch):
    monkeypatch.setenv("ITP_USER_DIR", str(tmp_path / "user"))
    return tmp_path / "user"


def test_settings_round_trip(eng):
    first = eng.settings_get()
    assert first["values"] == {"cfg": {}, "sheet": {}, "release": {}, "pick": {}} and not first["error"]
    assert first["about"]["hx"] == 34 and first["about"]["pumps"] == 246 and first["about"]["valves"] == 44
    values = {"cfg": {"v": 1.0}, "sheet": {"org": "ООО ПМ «Тандем»", "album": False}, "release": {"dir": "D:\\Выпуск"},
              "pick": {"pump": "CNP"}}
    eng.settings_put(values)
    assert eng.settings_get()["values"] == values


@pytest.mark.parametrize("bad", [{"cfg": {"v": "быстро"}}, {"cfg": {"v": True}}, {"sheet": {"org": 5}},
                                 {"cfg": [1]}, []])
def test_bad_values_are_refused(eng, userdir, bad):
    with pytest.raises(UserError):
        eng.settings_put(bad)
    assert not (userdir / "settings.json").exists()


def test_unknown_group_is_dropped(eng):
    assert "secret" not in eng.settings_put({"secret": {"a": 1}, "cfg": {"v": 1.1}})["values"]


def test_broken_file_does_not_block(eng, userdir):
    userdir.mkdir(exist_ok=True)
    (userdir / "settings.json").write_text("{", encoding="utf-8")
    r = eng.settings_get()
    assert "settings.json" in r["error"] and r["values"]["cfg"] == {}


def test_release_parts(eng, tmp_path):
    model = json.loads(EX.read_text(encoding="utf-8"))

    def names(skip):
        r = eng.release(model, {"a": 1}, str(tmp_path), "к" + str(len(skip)), skip)
        return " ".join(f.rsplit("/", 1)[-1] for f in r["files"])
    full, short = names([]), names(["pdf", "report", "startup", "protocols", "questionnaires", "project"])
    for part in ("записка", "чертежи.pdf", "режимная карта", "подбора ТО", "подбора насосов", "подбора клапанов",
                 "опросные", ".itp"):
        assert part in full and part not in short
    for part in ("схема.dxf", "спецификация.xlsx", "проверки"):
        assert part in short


def test_release_only_chosen_and_tasks(eng, tmp_path):
    model = json.loads(EX.read_text(encoding="utf-8"))
    skip = ["scheme", "pdf", "spec", "report", "startup", "protocols", "questionnaires"]
    project = {"code": "1", "tasks": {"ak": {"no": 2, "rows": {}}}}
    r = eng.release(model, project, str(tmp_path), "комплект", skip, ["eom", "ak"])
    names = sorted(f.rsplit("/", 1)[-1] for f in r["files"])
    assert len(names) == 3 and any("АК 3" in n for n in names) and any("ЭОМ 1" in n for n in names)
    assert not any(n.endswith((".dxf", ".xlsx", ".txt")) for n in names)
    assert r["issued"]["eom"]["no"] == 1 and r["issued"]["ak"]["no"] == 3
    saved = json.loads(next(p for p in (tmp_path / "комплект").iterdir() if p.suffix == ".itp").read_text("utf-8"))
    assert {k: v["no"] for k, v in saved["project"]["tasks"].items()} == {"eom": 1, "ak": 3}
    assert project["tasks"] == {"ak": {"no": 2, "rows": {}}}          # данные программы не меняются
