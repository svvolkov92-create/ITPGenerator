"""Проект узла учёта: прямые участки, спускники, приборы, теплопотребление, документ и чертежи."""
import math
import re
import zipfile
from itertools import pairwise

import ezdxf
import pytest
import test_fitselect as pick
from conftest import EXAMPLES, ROOT, load_model

from generators.dxf import armature, metering, uute, uutesheets
from generators.dxf import fitselect as fs
from generators.dxf.assemble import build_sheet
from generators.dxf.checks import run_checks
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


@pytest.mark.parametrize("rows", ["compact", "1", "2"])
@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
def test_sensors_and_makeup_are_after_the_meter(path, rows):
    """Правила № 1034, п. 21: термопреобразователи и отбор подпитки — после расходомера по ходу воды."""
    m = load_model(path)
    m.scheme.rows = rows
    s = build_sheet(m, ROOT)
    at = {i.meta["key"]: i.pl.insert for i in s.d.inserts if i.meta.get("key")}
    assert at["INLET.te1"][0] > at["INLET.fe1"][0] and at["INLET.te2"][0] < at["INLET.fe2"][0]
    if not any(c.independent for c in m.circuits):
        return
    tap = [i.pl.insert for i in s.d.inserts if i.block == "ITP_UZEL" and i.meta.get("module") == "MAINS"
           and abs(i.pl.insert[1] - at["INLET.fe2"][1]) < 1e-6 and i.pl.insert[0] < at["INLET.fe2"][0]]
    assert len(tap) == 1
    assert run_checks(s).ok


def test_makeup_is_tapped_after_the_meter_in_the_room(sheet):
    """В помещении — так же: врезка подпитки между расходомером Т2 и вводом."""
    way = next(p for p in sheet.pipes.pipes if any(e.key == "INLET.fe2" for e in p.els))
    mu = next(p for p in sheet.pipes.pipes if any(e.key == "MU.mu_meter" for e in p.els))
    fe = next(m for m in sheet.scene["meters"] if m["code"] == "Т2")

    def along(q):
        s = 0.0
        for a, b in pairwise(way.xyz):
            if abs(math.dist(a, q) + math.dist(q, b) - math.dist(a, b)) < 0.02:
                return s + math.dist(a, q)
            s += math.dist(a, b)
        return None
    tap = along(mu.xyz[0])
    assert tap is not None and along(fe["at"]) < along(fe["te"]) < along(fe["pe"]) < tap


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
    assert armature.straight(ROOT, "Питерфлоу РС50-72, класс A") == ((2, 2), True)
    assert armature.straight(ROOT, "") == (armature.STRAIGHT, False)


def test_share_keeps_the_required_gaps():
    assert armature._share([0.1, 0.5, 0.1], 1.1) == pytest.approx([0.3, 0.5, 0.3])


def test_instruments_are_picked_from_catalogs(full):
    rows = {r.name: r for r in full.spec if r.block in ("ITP_TEPLOVYCH", "ITP_DATCHIK")}
    assert rows["Тепловычислитель"].marka and rows["Термопреобразователь сопротивления"].marka
    outdoor = next(r for n, r in rows.items() if "наружного" in n)
    assert outdoor.marka != rows["Термопреобразователь сопротивления"].marka        # датчики автоматики — свои
    for s in fs.load(ROOT):
        if s["group"] == "calc":
            assert all(a >= b for a, b in zip(s["arch"], metering.ARCHIVE, strict=True)), s["series"]


def test_wiring_knows_the_terminals(full):
    ds = {d.tag: d for d in metering.devices(full)}
    assert metering.chosen(full, ROOT, "INLET.heat_calc")["series"] == metering.TV7M
    assert [b for _, b in ds["TE2"].ends] == ["X1:1Б", "X1:2Б", "X1:3Б", "X1:4Б"]
    assert ds["FE1"].ends[0] == ("1 (+f)", "X4:1А") and len(ds["FE1"].ends) == ds["FE1"].wires == 4
    used = [t for d in ds.values() for _, b in d.ends for t in re.findall(r"X\d:\d[АБ]", b)]
    assert len(used) == len(set(used))                          # один контакт — одна жила
    card = {r[0]: r[1] for r in metering.program(full, ROOT)}
    assert card["ТВ1: схема измерений СИ"] == card["ТВ1: контроль КТ3"] == card["ТВ1: формула ФРТ"] == "1"


def test_wiring_without_known_devices(sheet):
    assert all(not d.ends for d in metering.devices(sheet)) and not metering.program(sheet, ROOT)


def test_measuring_sections(full):
    for s in metering.sections(full):
        assert s.total == sum(x[2] for x in s.parts) and s.dp > 0 and s.v >= s.v_pipe
        assert [x[2] for x in s.parts if x[0] == "pipe"] == [2 * s.dn, 2 * s.dn]


def test_cabinet_has_a_supply_for_every_meter(full):
    items = {t: n for t, _, n in metering.cabinet_list(full, ROOT)}
    assert items["БП1–БП2"] == 2 and items["—"] == len(metering.journal(full))


def test_cold_water_is_constant(full):
    row = next(r for r in metering.base(full, ROOT) if "холодной" in r[0])
    assert row[1] == row[2] == "0"                              # п. 112 Правил: постоянная или ноль на весь год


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
              "Прямые участки", "Карта настроек ТВ7", "Средства измерений", "Карточка регистрации",
              "Не указан договор теплоснабжения"):
        assert s in text
    assert "None" not in text and "nan" not in text


def test_drawings(sheet, tmp_path):
    b = uutesheets.build(sheet, ROOT)
    build_doc(b, LIB, album=True).saveas(tmp_path / "u.dxf")
    doc = ezdxf.readfile(tmp_path / "u.dxf")
    assert not doc.audit().errors and len(doc.layouts) == len(b.pages) + 1
    titles = " ".join(p.title for p in b.pages)
    for s in ("Общие данные", "Принципиальная схема", "пломбирования", "План узла учёта", "соединений",
              "Кабельный журнал", "Измерительные участки", "Монтажные", "Шкаф учёта", "Спецификация"):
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
    for kind in ("docx", "dxf", "pdf"):
        assert eng.uute(m, str(tmp_path / "узел"), kind)["path"].endswith(kind)
    skip = ["scheme", "pdf", "spec", "report", "startup", "protocols", "questionnaires", "project"]
    files = eng.release(m, {}, str(tmp_path), "к", skip, None, True)["files"]
    assert len(files) == 3 and all("УУТЭ" in f for f in files)
