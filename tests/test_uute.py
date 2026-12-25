"""Проект узла учёта: прямые участки, спускники, приборы, теплопотребление, документ и чертежи."""
import re
import zipfile

import ezdxf
import pytest
import test_fitselect as pick
from conftest import EXAMPLES, ROOT, load_model

from generators.dxf import armature, metering, uute, uutesheets
from generators.dxf import fitselect as fs
from generators.dxf.assemble import build_sheet
from generators.dxf.emit import build_doc
from itp_engine.core import Engine

LIB = ROOT / "library" / "ITP_UGO_library.dxf"
ROOM = {"l": 9, "b": 6, "h": 2.7}


@pytest.fixture(scope="module")
def full():
    """Пример, где приборы узла учёта подобраны по каталогам."""
    s = pick._build()
    return pick._build(equipment=pick._apply(fs.items(s, ROOT)))


@pytest.fixture(scope="module", params=EXAMPLES, ids=lambda p: p.stem)
def sheet(request):
    return build_sheet(load_model(request.param, room=ROOM), ROOT)



def test_drains_do_not_bypass_the_meters(sheet):
    """Правила № 1034, п. 46: спускники — на подающем после расходомера, на обратном — до него по ходу воды."""
    x = {k: [i.pl.insert[0] for i in sheet.d.inserts if i.meta.get("key") == f"INLET.{k}"
             and i.meta.get("module") == "INLET"] for k in ("fe1", "fe2", "drain_valve")}
    drains = {i.meta.get("tap_on") or i.meta.get("pipe"): i.pl.insert[0] for i in sheet.d.inserts
              if i.meta.get("key") == "INLET.drain_valve"}
    # на листе слева — тепловая сеть: у обоих трубопроводов спускник правее, со стороны ИТП
    assert drains["Т1"] > x["fe1"][0] and drains["Т2"] > x["fe2"][0]


def test_makeup_meter_goes_to_the_calculator(sheet):
    assert fs.channels(sheet) == (3, 2, 2)


def test_straight_pipe_is_kept_or_reported(sheet):
    ms = sheet.scene["meters"]
    assert [m["code"] for m in ms] == ["Т1", "Т2"]
    for m in ms:
        assert m["need"] == [round(k * m["dn"] / 1000, 3) for k in m["times"]]
        if m["ok"]:
            assert all(h >= n - 2e-3 for h, n in zip(m["have"], m["need"], strict=True))
    assert len(sheet.scene["straight"]) == sum(not m["ok"] for m in ms)


def test_straight_pipe_by_the_manual():
    assert armature.straight(ROOT, "ВЗЛЕТ ЭР Лайт М DN 50") == ((3, 1), True)
    assert armature.straight(ROOT, "") == (armature.STRAIGHT, False)


def test_share_keeps_the_required_gaps():
    assert armature._share([0.1, 0.5, 0.1], 1.1) == pytest.approx([0.3, 0.5, 0.3])


def test_instruments_are_picked_from_catalogs(full):
    rows = {r.name: r for r in full.spec if r.block in ("ITP_TEPLOVYCH", "ITP_DATCHIK")}
    assert rows["Тепловычислитель"].marka and rows["Термопреобразователь сопротивления"].marka
    outdoor = next(r for n, r in rows.items() if "наружного" in n)
    assert not outdoor.marka                                   # датчики автоматики узел учёта не трогает
    for s in fs.load(ROOT):
        if s["group"] == "calc":
            assert all(a >= b for a, b in zip(s["arch"], metering.ARCHIVE, strict=True)), s["series"]


def test_heating_season_matches_the_code():
    for city, c in metering._cities(ROOT).items():
        days = metering.season(c)
        assert sum(days) == c["days"], city
        assert abs(sum(c["t"]) / 12 - c["year"]) < 0.06, city
        year = sum((20 - t) * d for t, d in zip(c["t"], days, strict=True))
        assert abs(year / ((20 - c["mean"]) * c["days"]) - 1) < 0.03, city       # градусо-сутки по табл. 5.1


def test_accuracy_limits(full):
    for p in metering.points(full):
        assert 2 < p.ef <= 5 and p.ok
        assert p.et == pytest.approx(0.5 + 3 * 3 / (p.t1 - p.t2)) and p.ec == pytest.approx(0.5 + 3 / (p.t1 - p.t2))


def test_cabinet_stands_free(sheet):
    r, _ = metering.cabinet(sheet)
    for it in sheet.plan.items:
        if it.x is not None:
            q = it.rect
            assert not (r[0] < q[2] - 1e-6 and r[2] > q[0] + 1e-6 and r[1] < q[3] - 1e-6 and r[3] > q[1] + 1e-6), it.key


def test_note_covers_the_rules(full, tmp_path):
    out = uute.write(full, ROOT, tmp_path / "пз", "0")
    with zipfile.ZipFile(out) as z:
        text = re.sub(r"<[^>]+>", " ", z.read("word/document.xml").decode("utf-8"))
    assert [r[0] for r in uute.composition(full)] == list("абвгдежзиклмн")
    for s in ("Настроечная база", "Пломбирование", "Почасовой расход", "Формулы расчёта", "Форма отчётной ведомости",
              "Прямые участки", "Не указан договор теплоснабжения"):
        assert s in text
    assert "None" not in text and "nan" not in text


def test_drawings(sheet, tmp_path):
    b = uutesheets.build(sheet, ROOT)
    build_doc(b, LIB, album=True).saveas(tmp_path / "u.dxf")
    doc = ezdxf.readfile(tmp_path / "u.dxf")
    assert not doc.audit().errors and len(doc.layouts) == len(b.pages) + 1
    titles = " ".join(p.title for p in b.pages)
    for s in ("Общие данные", "Принципиальная схема", "пломбирования", "План узла учёта", "соединений", "Монтажные",
              "Спецификация"):
        assert s in titles
    for p in b.pages:                                          # ничего не выходит за лист
        box = p.d.bounds(sheet.man)
        assert box.x0 >= -0.1 and box.y0 >= -0.1 and box.x1 <= p.fmt.w + 0.1 and box.y1 <= p.fmt.h + 0.1, p.title
    assert sheet.pages is not b.pages and "УУТЭ" not in str(sheet.stamp_info)     # комплект ИТП не тронут


def test_without_a_room(tmp_path):
    s = build_sheet(load_model(EXAMPLES[0]), ROOT)
    assert any("Не задано помещение" in x for x in metering.remarks(s, ROOT))
    assert "План" not in " ".join(p.title for p in uutesheets.build(s, ROOT).pages)
    uute.write(s, ROOT, tmp_path / "x.docx", "0")


def test_engine_commands(tmp_path):
    eng = Engine(ROOT)
    m = load_model(EXAMPLES[1], room=ROOM).model_dump()
    assert eng.generate(m)["uute"]
    for kind in ("docx", "dxf"):
        assert eng.uute(m, str(tmp_path / "узел"), kind)["path"].endswith(kind)
    skip = ["scheme", "spec", "report", "protocols", "questionnaires", "project"]
    files = eng.release(m, {}, str(tmp_path), "к", skip, None, True)["files"]
    assert len(files) == 2 and all("УУТЭ" in f for f in files)
