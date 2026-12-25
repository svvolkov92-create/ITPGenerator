"""Опоры в документах: спецификация, задание АР/КР, лист плана; спецификация в Word и Excel."""
import math
import zipfile
from itertools import pairwise
from xml.etree import ElementTree

import openpyxl
import pytest
from conftest import EXAMPLES, ROOT, load_model

from generators.dxf import armature, holders, tasks
from generators.dxf.assemble import build_sheet
from generators.dxf.spec import HEAD, write_docx, write_xlsx
from itp_engine.core import Engine, UserError

ROOM = {"l": 8, "b": 5, "h": 2.7}
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


@pytest.fixture(scope="module", params=EXAMPLES, ids=lambda p: p.stem)
def sheet(request):
    return build_sheet(load_model(request.param, room=ROOM), ROOT)


# ---------------------------------------------------------------------- нагрузки
def test_nothing_is_lost_between_supports(sheet):
    """Сумма нагрузок — вся масса труб и арматуры вне рам узла ввода и подпитки."""
    frames = [i.rect for i in sheet.plan.items if i.kind in ("inlet", "makeup") and i.x is not None]
    total = sum(s["load"] for s in sheet.scene["supports"])
    least = 0.0
    for t in sheet.scene["tubes"]:
        p = next((p for p in sheet.pipes.pipes if p.run.id == t["id"] and p.dn == t["dn"]), None)
        if p is None or t["spare"]:
            continue
        for a, b in pairwise(t["pts"]):
            if not any(x0 - 0.5 <= q[0] <= x1 + 0.5 and y0 - 0.5 <= q[1] <= y1 + 0.5
                       for x0, y0, x1, y1 in frames for q in (a, b)):
                least += armature.metre(p) * math.dist(a, b)
    assert total > least > 0


def test_structures_add_up(sheet):
    L, room = sheet.scene["supports"], sheet.plan.room
    rows = holders.by_structure(L, room)
    assert sum(int(c[1]) for _, c in rows) == len(L) == len(holders.points(L, room))
    kn = sum(float(c[3].replace(",", ".")) for _, c in rows)
    assert kn == pytest.approx(sum(s["load"] for s in L) * 9.81 / 1000, abs=0.05)


def test_tank_pipes_are_held(sheet):
    taps = [t for t in sheet.scene["tubes"] if t.get("tank")]
    long = [t for t in taps if any(a[2] == b[2] and math.dist(a, b) > 0.5 for a, b in pairwise(t["pts"]))]
    for t in long:
        assert any(all(min(a[k], b[k]) - 0.01 <= s["at"][k] <= max(a[k], b[k]) + 0.01 for k in range(3))
                   for s in sheet.scene["supports"] for a, b in pairwise(t["pts"])), t["tank"]


# ---------------------------------------------------------------------- документы
def test_supports_are_in_the_specification(sheet):
    rows = [r for r in sheet.spec if r.section == holders.SECTION]
    assert sum(r.qty for r in rows) == len(sheet.scene["supports"])
    assert [r.pos for r in sheet.spec] == list(range(1, len(sheet.spec) + 1))
    assert sheet.spec[-len(rows):] == rows                                  # номера прежних позиций не сдвинулись


def test_no_room_no_supports():
    s = build_sheet(load_model(EXAMPLES[0]), ROOT)
    assert s.scene is None and not any(r.section == holders.SECTION for r in s.spec)
    assert not any("Крепление" in t.title for t in tasks.build(s, ["ar"])["ar"].tables)


def test_task_has_loads_and_places(sheet):
    t = tasks.build(sheet, ["ar"])["ar"]
    names = [x.title for x in t.tables]
    assert "Крепление трубопроводов: нагрузки" in names and "Крепление трубопроводов: места" in names
    keys = t.rows()
    assert "hold.top" in keys and not any(k.startswith("point.") for k in keys)      # сверка выдач — по итогам


def test_word_and_excel_hold_every_row(sheet, tmp_path):
    m = sheet.model
    doc, book = tmp_path / "s.docx", tmp_path / "s.xlsx"
    write_docx(sheet.spec, doc, m)
    write_xlsx(sheet.spec, book, m, "0")
    with zipfile.ZipFile(doc) as z:
        for n in z.namelist():
            if n.endswith((".xml", ".rels")):
                ElementTree.fromstring(z.read(n))
            assert b"{{" not in z.read(n), n                                        # все поля бланка заполнены
        root = ElementTree.fromstring(z.read("word/document.xml"))
    table = [["".join(t.text or "" for t in c.iter(f"{W}t")) for c in r.iter(f"{W}tc")]
             for r in next(root.iter(f"{W}tbl")).iter(f"{W}tr")]
    ws = openpyxl.load_workbook(book).active
    cells = [[c.value for c in r] for r in ws.iter_rows(min_row=2, max_col=9)]
    assert tuple(table[0]) == HEAD == tuple(cells[0])
    for r in sheet.spec:
        assert any(x[0] == str(r.pos) and x[1] == r.name and x[6] == str(r.qty) for x in table), r.name
        assert any(x[0] == r.pos and x[1] == r.name and x[6] == r.qty for x in cells), r.name
    assert all(isinstance(x[7], (int, float)) for x in cells if x[1] and str(x[1]).startswith("Труба стальная"))
    assert ws.page_setup.orientation == "landscape" and ws.print_title_rows


def test_stamp_is_filled_from_the_project_and_stays_editable(sheet, tmp_path):
    m = sheet.model.model_copy(deep=True)
    m.project.code, m.project.object, m.project.organization = "15-26-ИТП", "Дом & сад <1>", "ООО «Ромашка»"
    m.project.signatures = {"Разраб.": "Первый", "ГИП": "Второй"}
    path = write_docx(sheet.spec, tmp_path / "s.docx", m)
    with zipfile.ZipFile(path) as z:
        first, others = (ElementTree.fromstring(z.read(f"word/footer{n}.xml")) for n in (3, 2))
        store = {e.tag.rpartition("}")[2]: e.text for e in ElementTree.fromstring(z.read("customXml/item2.xml"))}
    fields = {s.find(f"{W}sdtPr/{W}tag").get(f"{W}val"): "".join(t.text or "" for t in s.iter(f"{W}t"))
              for s in first.iter(f"{W}sdt")}
    assert fields["code"] == "15-26-ИТП.СО" and fields["object"].startswith("Дом & сад <1>")
    assert (fields["org"], fields["dev"], fields["gip"]) == ("ООО «Ромашка»", "Первый", "Второй")
    assert fields == {k: v for k, v in store.items() if k in fields}                 # поле и хранилище совпадают
    code = [s for s in others.iter(f"{W}sdt")]
    assert len(code) == 1 and code[0].find(f"{W}sdtPr/{W}dataBinding") is not None    # шифр меняется на всех листах


def test_form_has_nobody_elses_data():
    """Репозиторий открытый: в бланке не должно остаться фамилий и объекта из присланного образца."""
    with zipfile.ZipFile(ROOT / "library" / "forms" / "spec_gost_21_110.docx") as z:
        assert "docProps/custom.xml" not in z.namelist()
        first = ElementTree.fromstring(z.read("word/footer3.xml"))
        texts = {t.text for t in first.iter(f"{W}t") if t.text}
        core = z.read("docProps/core.xml").decode()
    assert texts <= {"Изм.", "Кол.уч", "Лист", "№док", "№ док", "Подпись", "Дата", "Разраб.", "Пров.", "Н.контр.",
                     "ГИП",
                     "Стадия", "Листов", "Спецификация оборудования,", "изделий и материалов", "1", "15"} \
        | {t for t in texts if t.startswith("{{")}, texts
    assert core.count("ИТП-Конструктор") == 2


def test_engine_saves_only_the_specification(tmp_path):
    e, m = Engine(ROOT), load_model(EXAMPLES[0]).model_dump()
    assert e.spec_file(m, str(tmp_path / "Спецификация"), "docx")["path"].endswith("Спецификация.docx")
    assert e.spec_file(m, str(tmp_path / "Спецификация.xlsx"), "xlsx")["count"] > 0
    assert len(list(tmp_path.iterdir())) == 2
    with pytest.raises(UserError):
        e.spec_file(m, str(tmp_path / "x"), "pdf")
