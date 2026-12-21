"""Оформление по перечню ГОСТ/СПДС: шрифт, высоты, линии, выноски, приборы."""
import ezdxf
import pytest
from conftest import ROOT

from generators.dxf import fontmetrics
from generators.dxf.manifest import Manifest

MAN = Manifest(ROOT / "library" / "ITP_UGO_manifest.json")


def test_font_used(built):
    _, dxf = built
    doc = ezdxf.readfile(dxf)
    assert doc.styles.get("ITP_GOST").dxf.font == "GOST_type_B.ttf"


@pytest.mark.parametrize("with_file", [True, False], ids=["font-file", "no-font-file"])
def test_font_gaps_handled(with_file):
    """Шрифт © АСКОН в репозитории не хранится: без файла пробелы шрифта берутся из списка."""
    if with_file and MAN.font_path is None:
        pytest.skip("GOST_type_B.ttf не найден (library/fonts, ITP_FONT_DIR, шрифты Windows)")
    fm = fontmetrics.metrics(str(MAN.font_path) if with_file else None)
    assert fm.missing("°") == {"°"}                 # в приложенном шрифте нет знака градуса
    assert fm.clean("70–130") == "70-130"           # тире заменяется дефисом
    assert fm.width("Т1", 3.5) > fm.width("1", 3.5) > 0


def test_degree_sign_goes_to_fallback_font(built):
    _, dxf = built
    doc = ezdxf.readfile(dxf)
    mt = [e.text for e in doc.modelspace().query("MTEXT") if "°" in e.text]
    assert mt and all("\\fArial" in t for t in mt)
    assert not [e for e in doc.modelspace().query("TEXT") if "°" in e.dxf.text]


def test_text_heights_from_gost_2_304(built):
    """Высоты шрифта — только из ряда ГОСТ 2.304 (2.5; 3.5; 5; 7)."""
    sheet, _ = built
    assert {t.height for t in sheet.all.texts} <= {2.5, 3.5, 5.0, 7.0}


def test_instruments_have_position_inside_and_no_leader(built):
    """ГОСТ 21.208: буквы — в верхней части окружности, позиция — в нижней; выноска не нужна."""
    sheet, _ = built
    instruments = [i for i in sheet.all.inserts if MAN.block(i.block).pos_inside]
    assert instruments
    led = {p.meta.get("for") for p in sheet.leaders.polys} | {i.meta.get("for") for i in sheet.leaders.inserts}
    assert not led & {i.meta.get("key") for i in instruments}


def test_leaders_start_inside_element(built):
    """ГОСТ 2.316: выноска начинается точкой внутри контура обозначения."""
    sheet, _ = built
    rects: dict[str, list] = {}
    for i in sheet.all.inserts:      # ключ не уникален: подающая и обратная ветки
        rects.setdefault(i.meta.get("key"), []).append(MAN.block(i.block).world_rect(i.pl))
    dots = [p for p in sheet.leaders.polys if p.kind == "leader_dot"]
    assert dots
    for p in dots:
        x, y = p.points[0]
        assert any(r.x0 <= x <= r.x1 and r.y0 <= y <= r.y1 for r in rects[p.meta["for"]]), p.meta


def test_line_weights():
    """ГОСТ 21.208 п. 6.2: обозначения — сплошная основная, линии связи — сплошная тонкая."""
    import json
    lines = json.loads((ROOT / "library" / "ITP_UGO_manifest.json").read_text(encoding="utf-8"))["library"]["lines"]
    assert lines["main_mm"] == 0.5 and lines["thin_mm"] == 0.25
    doc = ezdxf.readfile(ROOT / "library" / "ITP_UGO_library.dxf")
    assert doc.layers.get("ITP_UGO").dxf.lineweight == 50
    assert doc.layers.get("ITP_SIGNAL").dxf.lineweight == 25


def test_instrument_letters_per_gost_21_208(built):
    """Прил. Б ГОСТ 21.208: показывающий по месту — G (PG, TG); I — вторичный на щите; датчик давления — PT."""
    sheet, _ = built
    tags = {i.attrs.get("TAG") for i in sheet.all.inserts if MAN.block(i.block).pos_inside}
    assert {"PG", "TG"} <= tags
    assert not tags & {"PI", "TI", "PE"}


def test_every_symbol_has_gost_source():
    import json
    blocks = json.loads((ROOT / "library" / "ITP_UGO_manifest.json").read_text(encoding="utf-8"))["blocks"]
    for b in blocks:
        assert b["gost_check"]["composition"] and b["gost_check"]["drawing"], b["name"]
