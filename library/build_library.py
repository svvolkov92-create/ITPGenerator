# -*- coding: utf-8 -*-
"""
Сборка библиотеки условных обозначений ИТП (ITP_UGO) для генератора схем.

Выход:
  out/ITP_UGO_library.dxf   — DXF R2013: слои, типы линий, текстовый стиль, блоки, лист условных обозначений
  out/ITP_UGO_manifest.json — машиночитаемое описание блоков (порты, атрибуты, габариты, спецификация)

Соглашения (см. manifest.library.conventions):
  * единицы — мм на листе, схема без масштаба, вставка блоков в масштабе 1;
  * поток в линейных блоках — слева направо, базовая точка — порт входа (0,0);
  * порты — POINT на слое ITP_PORT (не печатается) с XDATA "ITP_PORT": имя, тип, направление;
  * геометрия блоков — на слое 0, цвет/вес ПО СЛОЮ (наследуется от слоя вставки).
"""
import json
import math
from pathlib import Path

import ezdxf
from ezdxf.enums import TextEntityAlignment
from ezdxf import bbox as ezbbox

VERSION = "0.6.0"
OUT = Path(__file__).parent          # библиотека пишется рядом с исходником (library/)
FONT_FILE = "GOST_type_B.ttf"       # шрифт мастерской, ГОСТ 2.304 тип Б (library/fonts)

TH = 2.5          # высота основного текста, мм (ряд ГОСТ 2.304: 2,5; 3,5; 5; 7 …)
TH_S = 2.5        # высота текста внутри УГО (ГОСТ 2.304: 2,0 в ряду нет)
TH_POS = 3.5      # номер позиции на выноске — на размер больше основного текста (ГОСТ 2.316)
R_KIP = 5.0       # окружность прибора Ø10 — ГОСТ 21.208-2013 табл. 3 п. 1
R_ACT = 2.5       # исполнительный механизм Ø5 — ГОСТ 21.208-2013 табл. 3 п. 4
STYLE = "ITP_GOST"
APPID = "ITP_PORT"
MC = TextEntityAlignment.MIDDLE_CENTER
ML = TextEntityAlignment.MIDDLE_LEFT
BL = TextEntityAlignment.BOTTOM_LEFT

doc = ezdxf.new("R2013", setup=False, units=ezdxf.units.MM)
doc.header["$INSUNITS"] = 4
doc.header["$MEASUREMENT"] = 1
doc.header["$LTSCALE"] = 1.0
doc.header["$PDMODE"] = 3       # точки-порты крестиком (видны при включённом слое ITP_PORT)
doc.header["$PDSIZE"] = 1.2
doc.appids.new(APPID)
doc.styles.add(STYLE, font=FONT_FILE)

# ---------------------------------------------------------------- типы линий
# ГОСТ 2.303: штриховая — штрихи 2…8 мм, промежутки 1…2 мм.
LINETYPES = {
    "ITP_IMPULS": ([5.5, 4.0, -1.5], "Импульсная линия, штриховая тонкая (ГОСТ 2.303)"),
    "ITP_HIDDEN": ([3.0, 2.0, -1.0], "Штриховая внутри УГО (ГОСТ 2.303, минимальные штрих и промежуток)"),
}
for n, (pat, d) in LINETYPES.items():
    doc.linetypes.add(n, pat, description=d)

# ---------------------------------------------------------------- слои
SERVICE_LAYERS = [
    # имя, ACI, вес (0.01 мм), тип линии, печать, назначение
    # ГОСТ 2.303, 21.206 п. 3.7, 21.208 п. 6.2: УГО и трубопроводы — сплошная толстая основная,
    # линии связи, выноски, надписи — сплошная тонкая (s/3…s/2). Трубопроводы — 0,7 мм, УГО — 0,5 мм:
    # трубы читаются как основа схемы (так принято в проектах мастерской), обозначения не теряются.
    ("ITP_UGO", 7, 50, "Continuous", True, "Вставки блоков УГО — основная линия"),
    ("ITP_PORT", 1, 13, "Continuous", False, "Порты блоков (служебный, не печатается)"),
    ("ITP_TEXT", 7, 18, "Continuous", True, "Надписи, таблица параметров"),
    ("ITP_VYNOSKA", 7, 18, "Continuous", True, "Выноски позиций"),
    ("ITP_IMPULS", 7, 25, "ITP_IMPULS", True, "Импульсные линии регуляторов — штриховая тонкая"),
    ("ITP_SIGNAL", 7, 25, "Continuous", True, "Линии связи автоматики — сплошная тонкая (ГОСТ 21.208 п. 6.2)"),
    ("ITP_LEGEND", 7, 18, "Continuous", True, "Сетка листа условных обозначений"),
    ("ITP_FORMAT", 7, 50, "Continuous", True, "Рамка листа и основная надпись — основная линия (ГОСТ Р 21.101)"),
    ("ITP_FORMAT_THIN", 7, 25, "Continuous", True, "Внешняя граница формата, тонкие линии основной надписи"),
]
# Обозначения трубопроводов — ГОСТ 21.205-2016, раздел 4, табл. 15–17 (сверено по тексту стандарта).
# Т11…Т19 и Т21…Т29 — диапазоны для систем по п. 1 табл. 17 (разные контуры отопления и вентиляции).
PIPE_STYLES = [
    ("Т1", "Трубопровод горячей воды для отопления и вентиляции подающий (тепловая сеть)", 1),
    ("Т2", "Трубопровод горячей воды для отопления и вентиляции обратный (тепловая сеть)", 5),
    ("Т11", "Трубопровод подающий, система 1 (диапазон Т11–Т19, ГОСТ 21.205 табл. 17)", 6),
    ("Т21", "Трубопровод обратный, система 1 (диапазон Т21–Т29, ГОСТ 21.205 табл. 17)", 4),
    ("Т12", "Трубопровод подающий, система 2", 30),
    ("Т22", "Трубопровод обратный, система 2", 140),
    ("Т3", "Трубопровод горячей воды для горячего водоснабжения подающий", 10),
    ("Т4", "Трубопровод горячей воды для горячего водоснабжения циркуляционный", 3),
    ("Т3.2", "Трубопровод горячей воды для горячего водоснабжения подающий, 2-я зона", 12),
    ("Т4.2", "Трубопровод горячей воды для горячего водоснабжения циркуляционный, 2-я зона", 212),
    ("В1", "Водопровод хозяйственно-питьевой", 150),
    ("В1.2", "Водопровод хозяйственно-питьевой, 2-я зона ГВС (после повысительных насосов)", 152),
    ("К1", "Канализация бытовая (сброс, дренаж)", 8),
]
TRANSLIT = {"Т": "T", "В": "V", "К": "K"}


def pipe_layer(code):
    return "ITP_" + "".join(TRANSLIT.get(c, c) for c in code)


for n, aci, lw, lt, plot, desc in SERVICE_LAYERS:
    lay = doc.layers.add(n, color=aci, linetype=lt)
    lay.dxf.lineweight = lw
    lay.dxf.plot = 1 if plot else 0
    lay.description = desc
for code, desc, aci in PIPE_STYLES:
    lay = doc.layers.add(pipe_layer(code), color=aci, linetype="Continuous")
    lay.dxf.lineweight = 70
    lay.description = f"{code} — {desc}"

# ---------------------------------------------------------------- геометрия


def rot(pts, ang, dx=0.0, dy=0.0):
    a = math.radians(ang)
    c, s = math.cos(a), math.sin(a)
    return [(round(x * c - y * s + dx, 6), round(x * s + y * c + dy, 6)) for x, y in pts]


H = 2.0           # полувысота корпуса арматуры: длина 6, высота 4 — пропорция 1,5:1 по рисункам ГОСТ 21.205 табл. 6


def bowtie(x0, L=6.0, h=H):
    """Два треугольника вершинами к центру (корпус арматуры), ось — горизонталь y=0."""
    xc = x0 + L / 2
    return [[(x0, -h), (x0, h), (xc, 0)], [(x0 + L, -h), (x0 + L, h), (xc, 0)]]


def reg_stem(b, top):
    """Стрелка регулирования (ГОСТ 21.205 табл. 5 п. 3): шток сверху, остриё — в центре корпуса."""
    b.line((3, 0), (3, top))
    b.fill([(3, 0), (2.6, 1.2), (3.4, 1.2)])


def actuator_m(b, y0):
    """Исполнительный механизм электромашинный (ГОСТ 21.205 табл. 5 п. 4г): окружность Ø5 с «M»."""
    b.circle((3, y0 + R_ACT), R_ACT); b.text("M", (3, y0 + R_ACT))
    return y0 + 2 * R_ACT


class Block:
    registry = []

    def __init__(self, name, title, category, gost, *, flow_dependent=False, symmetric=False,
                 base_point="порт in", spec=None, notes="", check=True, mirror=False):
        self.name, self.title = name, title
        self.blk = doc.blocks.new(name, dxfattribs={"description": title})
        self.meta = dict(name=name, title=title, category=category, gost=gost,
                         flow_dependent=flow_dependent, symmetric=symmetric,
                         base_point=base_point, allowed_rotations=[0, 90, 180, 270],
                         mirror_allowed=mirror, ports=[], attributes=[], spec=spec,
                         notes=notes, needs_gost_check=check)
        Block.registry.append(self)

    # --- примитивы (слой 0, цвет и вес — по слою)
    def poly(self, pts, closed=False, linetype=None):
        att = {"layer": "0"}
        if linetype:
            att["linetype"] = linetype
        self.blk.add_lwpolyline(pts, close=closed, dxfattribs=att)

    def line(self, a, b, linetype=None):
        self.poly([a, b], linetype=linetype)

    def fill(self, pts):
        h = self.blk.add_hatch(color=256, dxfattribs={"layer": "0"})
        h.paths.add_polyline_path(pts, is_closed=True)
        self.poly(pts, closed=True)

    def circle(self, c, r, filled=False):
        self.blk.add_circle(c, r, dxfattribs={"layer": "0"})
        if filled:
            h = self.blk.add_hatch(color=256, dxfattribs={"layer": "0"})
            h.paths.add_edge_path().add_arc(c, r, 0, 360)

    def arc(self, c, r, a0, a1):
        self.blk.add_arc(c, r, a0, a1, dxfattribs={"layer": "0"})

    def text(self, s, p, h=TH_S, align=MC):
        self.blk.add_text(s, height=h, dxfattribs={"layer": "0", "style": STYLE}).set_placement(p, align=align)

    def tri(self, pts, filled=False):
        (self.fill if filled else lambda q: self.poly(q, closed=True))(pts)

    # --- порты и атрибуты
    def port(self, name, x, y, dx, dy, kind="pipe", note=""):
        pt = self.blk.add_point((x, y), dxfattribs={"layer": "ITP_PORT"})
        pt.set_xdata(APPID, [(1000, name), (1000, kind), (1040, float(dx)), (1040, float(dy))])
        self.meta["ports"].append(dict(name=name, x=x, y=y, dir=[dx, dy], kind=kind, note=note))

    def attr(self, tag, prompt, default="", p=(0, 0), visible=False, h=TH, align=MC):
        a = self.blk.add_attdef(tag, p, default, height=h, dxfattribs={"layer": "0", "style": STYLE})
        a.dxf.prompt = prompt
        a.set_placement(p, align=align)
        if not visible:
            a.dxf.flags = 1
        self.meta["attributes"].append(dict(tag=tag, prompt=prompt, default=default, visible=visible))

    def std_attrs(self, *extra, p=(0, 0)):
        """Общий набор атрибутов (невидимые) + специфические."""
        base = [("POS", "Позиция по спецификации"), ("MARKA", "Тип, марка"),
                ("KOD_BD", "Код записи в базе оборудования"), ("KONTUR", "Контур / система")]
        for tag, prompt in base + list(extra):
            self.attr(tag, prompt, "", p)

    def inline(self, L, kind="pipe"):
        self.port("in", 0, 0, -1, 0, kind)
        self.port("out", L, 0, 1, 0, kind)


SPEC_ARM = "Арматура трубопроводная"
SPEC_KIP = "Контрольно-измерительные приборы и автоматика"
SPEC_EQ = "Оборудование"


def spec(section, template, unit="шт"):
    return dict(section=section, name_template=template, unit=unit, counted=True)


NO_SPEC = dict(counted=False)
G205, G206, G208 = "ГОСТ 21.205-2016", "ГОСТ 21.206-2012", "ГОСТ 21.208-2013"

# ====================================================================== АРМАТУРА
b = Block("ITP_KRAN_SHAR", "Кран шаровой", "armatura", G205, symmetric=True,
          spec=spec(SPEC_ARM, "Кран шаровой {MARKA} DN{DN} PN{PN}"))
for t in bowtie(0): b.tri(t)
b.circle((3, 0), 0.7)                 # табл. 6 п. 16: малая окружность в центре, без заливки
b.inline(6); b.std_attrs(("DN", "Условный проход"), ("PN", "Условное давление"))

b = Block("ITP_ZADVIZHKA", "Задвижка", "armatura", G205, symmetric=True,
          spec=spec(SPEC_ARM, "Задвижка {MARKA} DN{DN} PN{PN}"))
for t in bowtie(0): b.tri(t)
b.line((3, -1.5), (3, 1.5))            # табл. 6 п. 10: вертикальная черта в центре, ~3/4 высоты
b.inline(6); b.std_attrs(("DN", "Условный проход"), ("PN", "Условное давление"))

b = Block("ITP_ZATVOR", "Затвор дисковый поворотный", "armatura", G205, symmetric=True,
          spec=spec(SPEC_ARM, "Затвор дисковый поворотный {MARKA} DN{DN} PN{PN}"))
b.poly([(0, -H), (6, -H), (6, H), (0, H)], closed=True)   # табл. 6 п. 12: прямоугольник с диагональю
b.line((1.4, 1.5), (4.6, -1.5))
b.inline(6); b.std_attrs(("DN", "Условный проход"), ("PN", "Условное давление"))

b = Block("ITP_KLAPAN_ZAP", "Клапан (вентиль) запорный проходной", "armatura", G205,
          spec=spec(SPEC_ARM, "Клапан запорный {MARKA} DN{DN} PN{PN}"))
for t in bowtie(0): b.tri(t)
b.inline(6); b.std_attrs(("DN", "Условный проход"), ("PN", "Условное давление"))   # табл. 6 п. 1а

b = Block("ITP_KLAPAN_OBR", "Клапан обратный", "armatura", G205, flow_dependent=True,
          spec=spec(SPEC_ARM, "Клапан обратный {MARKA} DN{DN} PN{PN}"),
          notes="ГОСТ 21.205 табл. 6 п. 5: среда движется от белого треугольника к чёрному (in → out).")
t1, t2 = bowtie(0); b.tri(t1); b.tri(t2, filled=True)
b.inline(6); b.std_attrs(("DN", "Условный проход"), ("PN", "Условное давление"))

b = Block("ITP_KLAPAN_BAL", "Клапан балансировочный ручной", "armatura", G205, flow_dependent=True,
          spec=spec(SPEC_ARM, "Клапан балансировочный {MARKA} DN{DN} PN{PN}"))
for t in bowtie(0): b.tri(t)
reg_stem(b, 4.0); b.line((1.8, 4.0), (4.2, 4.0))     # регулирующий (табл. 6 п. 4а) + ручной привод (табл. 5 п. 4б)
b.inline(6); b.std_attrs(("DN", "Условный проход"), ("PN", "Условное давление"), ("KVS", "Kvs, м³/ч"),
                         ("NASTR", "Настройка"))

b = Block("ITP_KLAPAN_REG_M", "Клапан регулирующий двухходовой с электроприводом", "armatura",
          f"{G205}, {G208}", flow_dependent=True,
          spec=spec(SPEC_ARM, "Клапан регулирующий {MARKA} DN{DN} Kvs{KVS} с электроприводом"))
for t in bowtie(0): b.tri(t)
reg_stem(b, 3.0); top = actuator_m(b, 3.0)
b.inline(6); b.port("sig", 3, top, 0, 1, "signal", "Привод — линия связи с контроллером")
b.std_attrs(("DN", "Условный проход"), ("PN", "Условное давление"), ("KVS", "Kvs, м³/ч"))

b = Block("ITP_KLAPAN_3H_M", "Клапан регулирующий трёхходовой с электроприводом", "armatura",
          f"{G205}, {G208}", flow_dependent=True,
          spec=spec(SPEC_ARM, "Клапан регулирующий трёхходовой {MARKA} DN{DN} Kvs{KVS} с электроприводом"),
          notes="Порты: in (A) — слева, out (AB) — справа, in_b (B) — снизу.")
for t in bowtie(0): b.tri(t)
b.tri([(1.0, -3.0), (5.0, -3.0), (3, 0)])                 # табл. 6 п. 4в: клапан регулирующий тройной
reg_stem(b, 3.0); top = actuator_m(b, 3.0)
b.inline(6); b.port("in_b", 3, -3.0, 0, -1); b.port("sig", 3, top, 0, 1, "signal")
b.std_attrs(("DN", "Условный проход"), ("PN", "Условное давление"), ("KVS", "Kvs, м³/ч"))

b = Block("ITP_RDD", "Регулятор перепада давления прямого действия", "armatura", G205, flow_dependent=True,
          spec=spec(SPEC_ARM, "Регулятор перепада давления {MARKA} DN{DN} Kvs{KVS}, уставка {DP_SET}"),
          notes="ГОСТ 21.205 табл. 7 п. 5: привод мембранный двухстороннего действия (табл. 5 п. 4и), "
                "внешние отборы. Импульсные порты: imp_p (+) слева в верхнюю камеру, imp_m (−) справа в нижнюю.")
for t in bowtie(0): b.tri(t)
b.line((3, 0), (3, 3.5))
b.blk.add_ellipse((3, 5.0), major_axis=(1.8, 0), ratio=1.5 / 1.8, dxfattribs={"layer": "0"})
b.line((1.2, 5.0), (4.8, 5.0))
b.line((0, 5.9), (1.53, 5.9)); b.line((4.47, 4.1), (6, 4.1))   # подводы к камерам мембраны
b.inline(6)
b.port("imp_p", 0, 5.9, -1, 0, "impulse", "Плюсовая импульсная линия")
b.port("imp_m", 6, 4.1, 1, 0, "impulse", "Минусовая импульсная линия")
b.std_attrs(("DN", "Условный проход"), ("PN", "Условное давление"), ("KVS", "Kvs, м³/ч"),
            ("DP_SET", "Уставка перепада, кПа"))

b = Block("ITP_KLAPAN_EM", "Клапан электромагнитный (соленоидный)", "armatura", f"{G205}, {G208}",
          flow_dependent=True, spec=spec(SPEC_ARM, "Клапан электромагнитный {MARKA} DN{DN} PN{PN}"))
for t in bowtie(0): b.tri(t)
b.line((3, 0), (3, 3.0)); b.poly([(1.0, 3.0), (5.0, 3.0), (5.0, 7.0), (1.0, 7.0)], closed=True)
b.text("S", (3, 5.0))                     # табл. 5 п. 4в: исполнительный механизм электромагнитный
b.inline(6); b.port("sig", 3, 7.0, 0, 1, "signal")
b.std_attrs(("DN", "Условный проход"), ("PN", "Условное давление"))

b = Block("ITP_KLAPAN_PRED", "Клапан предохранительный пружинный угловой", "armatura", G205,
          flow_dependent=True, base_point="порт in (вход снизу)",
          spec=spec(SPEC_ARM, "Клапан предохранительный {MARKA} DN{DN}, Pнастр {PSET}"),
          notes="Вход снизу (in), сброс вправо (out). Сброс — в дренаж с разрывом струи.")
b.tri([(-2, 0), (2, 0), (0, 3)]); b.tri([(3, 1), (3, 5), (0, 3)])        # табл. 6 п. 6б
b.poly([(0, 3), (0, 4), (-1, 4.5), (1, 5.25), (-1, 6), (1, 6.75), (0, 7.25), (0, 8)])
b.port("in", 0, 0, 0, -1); b.port("out", 3, 3, 1, 0, "drain")
b.std_attrs(("DN", "Условный проход"), ("PSET", "Давление настройки, МПа"))

b = Block("ITP_FILTR", "Фильтр сетчатый", "armatura", G205, symmetric=True,
          spec=spec(SPEC_ARM, "Фильтр сетчатый {MARKA} DN{DN} PN{PN}"))
b.poly([(0, 0), (3, 3), (6, 0), (3, -3)], closed=True); b.line((3, -2.4), (3, 2.4), "ITP_HIDDEN")   # табл. 1 п. 1
b.inline(6); b.std_attrs(("DN", "Условный проход"), ("PN", "Условное давление"))

b = Block("ITP_GRYAZEVIK", "Грязевик", "armatura", G205, symmetric=True,
          spec=spec(SPEC_ARM, "Грязевик {MARKA} DN{DN} PN{PN}"),
          notes="Порт drain снизу — для спускника.")
b.poly([(0, 4), (8, 4), (8, -6), (0, -6)], closed=True); b.line((4, 3), (4, -5), "ITP_HIDDEN")
b.inline(8); b.port("drain", 4, -6, 0, -1, "drain")
b.std_attrs(("DN", "Условный проход"), ("PN", "Условное давление"))

b = Block("ITP_VSTAVKA", "Вставка гибкая (виброкомпенсатор)", "armatura", G205, symmetric=True,
          spec=spec(SPEC_ARM, "Вставка гибкая {MARKA} DN{DN} PN{PN}"))
b.line((0, 0), (2.1, 0)); b.line((3.9, 0), (6, 0))          # табл. 4 п. 6а: вставка амортизационная
b.poly([(1.8, -1.8), (2.4, 1.8), (3.0, -1.8), (3.6, 1.8), (4.2, -1.8)])
b.inline(6); b.std_attrs(("DN", "Условный проход"), ("PN", "Условное давление"))

b = Block("ITP_PEREHOD", "Переход концентрический", "armatura", G205,
          spec=spec("Трубопроводы и детали", "Переход {DN}×{DN2}"),
          notes="in — больший диаметр (DN), out — меньший (DN2). При обратном направлении вставлять с поворотом 180°.")
b.poly([(0, -1.5), (0, 1.5), (4, 0.9), (4, -0.9)], closed=True)
b.inline(4); b.std_attrs(("DN", "Больший диаметр"), ("DN2", "Меньший диаметр"))

b = Block("ITP_ZAGLUSHKA", "Заглушка", "armatura", G205, base_point="порт in",
          spec=spec("Трубопроводы и детали", "Заглушка DN{DN}"))
b.line((0, 0), (0.8, 0)); b.poly([(0.8, -1.5), (0.8, 1.5), (1.4, 1.5), (1.4, -1.5)], closed=True)
b.port("in", 0, 0, -1, 0); b.std_attrs(("DN", "Условный проход"))

# составные узлы на отводе (подключаются портом in к трубопроводу)
b = Block("ITP_SPUSKNIK", "Спускник (кран шаровой с заглушкой)", "armatura", G205, base_point="порт in (сверху)",
          spec=spec(SPEC_ARM, "Кран шаровой DN{DN} (спускник)"))
b.line((0, 0), (0, -2))
for t in bowtie(0): b.tri(rot(t, -90, 0, -2))
b.circle((0, -5), 0.7); b.line((0, -8), (0, -9)); b.poly([(-1.5, -9), (1.5, -9), (1.5, -9.6), (-1.5, -9.6)], True)
b.port("in", 0, 0, 0, 1); b.std_attrs(("DN", "Условный проход"))

b = Block("ITP_VOZDUHOOTV", "Воздухоотводчик автоматический с запорным краном", "armatura", G205,
          base_point="порт in (снизу)", spec=spec(SPEC_ARM, "Воздухоотводчик автоматический {MARKA} DN{DN}"))
b.line((0, 0), (0, 1))
for t in bowtie(0): b.tri(rot(t, 90, 0, 1))
b.circle((0, 4), 0.7)
b.line((0, 7), (0, 8))                                     # табл. 6 п. 18: корпус, над ним треугольник
b.poly([(-1.2, 8), (1.2, 8), (1.2, 11.5), (-1.2, 11.5)], closed=True)
b.line((0, 11.5), (0, 12.2)); b.tri([(-1.4, 12.2), (1.4, 12.2), (0, 14.2)])
b.port("in", 0, 0, 0, -1); b.std_attrs(("DN", "Условный проход"))

b = Block("ITP_VORONKA", "Воронка (сброс в дренаж с разрывом струи)", "armatura", G205,
          base_point="порт in (сверху, разрыв струи)", spec=NO_SPEC)
b.poly([(-2.5, -1), (0, -4), (2.5, -1)]); b.line((0, -4), (0, -6))
b.port("in", 0, 0, 0, 1, "drain"); b.port("out", 0, -6, 0, -1, "drain")
for a in ("POS", "KONTUR"):
    b.attr(a, {"POS": "Позиция", "KONTUR": "Контур / система"}[a])

# ====================================================================== КИП и А
# Приборы — ГОСТ 21.208-2013: окружность основной линией (п. 6.2), буквенное обозначение измеряемой
# величины и функций — в верхней части, позиционное обозначение — в нижней (п. 5.4).
# Подключение к трубопроводу — отвод от трубопровода (устройство отборное, ГОСТ 21.205 табл. 1).
def kip_circle(b, cy, tag_default, tag_prompt):
    b.circle((0, cy), R_KIP)
    b.attr("TAG", tag_prompt, tag_default, (0, cy + 1.9), visible=True, h=TH_S)
    b.attr("POS", "Позиция по спецификации", "", (0, cy - 1.9), visible=True, h=TH_S)
    for tag, prompt in (("MARKA", "Тип, марка"), ("KOD_BD", "Код записи в базе оборудования"),
                        ("KONTUR", "Контур / система")):
        b.attr(tag, prompt, "", (0, cy))


b = Block("ITP_MANOMETR", "Манометр показывающий по месту (PG) с краном трёхходовым", "kip", f"{G208}, {G205}",
          base_point="порт in (снизу)", spec=spec(SPEC_KIP, "Манометр {MARKA}, {DIAP} с краном трёхходовым"),
          notes="ГОСТ 21.208 прил. Б: прибор давления показывающий по месту — PG. Кран — «кран пробковый трёхходовой» по ГОСТ 21.205 табл. 6 п. 14.")
b.line((0, 0), (0, 1.0))
b.tri([(-1.2, 1.0), (1.2, 1.0), (0, 2.7)]); b.tri([(-1.2, 4.4), (1.2, 4.4), (0, 2.7)])
b.tri([(1.7, 1.5), (1.7, 3.9), (0, 2.7)]); b.circle((0, 2.7), 0.35, filled=True)   # табл. 6 п. 14
b.line((0, 4.4), (0, 5.0))
kip_circle(b, 5.0 + R_KIP, "PG", "Буквенное обозначение (ГОСТ 21.208)")
b.port("in", 0, 0, 0, -1)
b.attr("DIAP", "Диапазон измерений", "", (0, 8))

b = Block("ITP_TERMOMETR", "Термометр показывающий по месту (TG)", "kip", G208,
          base_point="порт in (снизу)", spec=spec(SPEC_KIP, "Термометр {MARKA}, {DIAP}, с гильзой"),
          notes="ГОСТ 21.208 прил. Б: прибор температуры показывающий по месту — TG (TI — вторичный, на щите).")
b.line((0, 0), (0, 2.0))
kip_circle(b, 2.0 + R_KIP, "TG", "Буквенное обозначение (ГОСТ 21.208)")
b.port("in", 0, 0, 0, -1)
b.attr("DIAP", "Диапазон измерений", "", (0, 7))

b = Block("ITP_DATCHIK", "Прибор (датчик) по месту, обобщённое обозначение", "kip", G208,
          base_point="порт in (снизу, точка отбора)",
          spec=spec(SPEC_KIP, "{NAIM} {MARKA}, {DIAP}"),
          notes="Буквенное обозначение — атрибут TAG по ГОСТ 21.208 прил. Б (TE, PT, FE, LS …), позиция — в нижней части.")
b.line((0, 0), (0, 2.0))
kip_circle(b, 2.0 + R_KIP, "TE", "Буквенное обозначение (ГОСТ 21.208)")
b.port("in", 0, 0, 0, -1, "process", "Точка отбора / гильза")
b.port("sig", 0, 2.0 + 2 * R_KIP, 0, 1, "signal")
b.attr("NAIM", "Наименование прибора", "", (0, 7)); b.attr("DIAP", "Диапазон измерений", "", (0, 7))

b = Block("ITP_RASHODOMER", "Преобразователь расхода (расходомер)", "kip", f"{G205}, {G208}",
          flow_dependent=True, spec=spec(SPEC_KIP, "Преобразователь расхода {MARKA} DN{DN}"))
b.circle((3, 0), 3.0)                                       # табл. 6 п. 27: расходомер, общее обозначение
b.line((0, 0), (3 + 3 * math.cos(math.radians(55)), 3 * math.sin(math.radians(55))))
b.line((0, 0), (3 + 3 * math.cos(math.radians(-55)), 3 * math.sin(math.radians(-55))))
b.attr("TAG", "Буквенное обозначение (ГОСТ 21.208)", "FE", (3, 0))
b.inline(6); b.port("sig", 3, 3, 0, 1, "signal")
b.std_attrs(("DN", "Условный проход"))

b = Block("ITP_VODOSCHETCHIK", "Счётчик воды", "kip", G205, flow_dependent=True,
          spec=spec(SPEC_KIP, "Счётчик воды {MARKA} DN{DN}"))
b.poly([(0, -H), (6, -H), (6, H), (0, H)], closed=True)   # табл. 6 п. 26: водомер
b.fill([(0.4, -H), (6, -H), (6, H - 0.3)])
b.inline(6); b.port("sig", 3, 2, 0, 1, "signal", "Импульсный выход (если есть)")
b.std_attrs(("DN", "Условный проход"))

b = Block("ITP_TEPLOVYCH", "Тепловычислитель", "kip", G208, base_point="левый нижний угол",
          spec=spec(SPEC_KIP, "Тепловычислитель {MARKA}"))
b.poly([(0, 0), (16, 0), (16, 8), (0, 8)], closed=True)
b.attr("TAG", "Надпись", "ТВ", (8, 4), visible=True)
b.port("sig", 8, 0, 0, -1, "signal", "Шина подключения датчиков")
b.std_attrs()

b = Block("ITP_KONTROLLER", "Контроллер (шкаф автоматики)", "kip", G208, base_point="левый нижний угол",
          spec=spec(SPEC_KIP, "Шкаф автоматики {MARKA}"))
b.poly([(0, 0), (24, 0), (24, 10), (0, 10)], closed=True)
b.attr("TAG", "Надпись", "ЩА", (12, 5), visible=True)
b.port("sig", 12, 0, 0, -1, "signal", "Шина линий связи")
b.std_attrs()

# ====================================================================== ОБОРУДОВАНИЕ
b = Block("ITP_NASOS", "Насос центробежный", "equipment", G205, flow_dependent=True,
          spec=spec(SPEC_EQ, "Насос {MARKA}, G={G} м³/ч, H={H} м, N={N} кВт"),
          notes="Сдвоенные и резервные насосы генератор собирает из двух блоков в параллель.")
b.circle((4, 0), 4.0)                                        # табл. 2 п. 3а: насос, общее обозначение
b.fill([(8, 0), (5.6, 1.35), (5.6, -1.35)])                  # залитый треугольник — у выхода
b.inline(8); b.port("sig", 4, 4, 0, 1, "signal", "Питание / управление")
b.std_attrs(("DN", "Присоединительный DN"), ("G", "Подача, м³/ч"), ("H", "Напор, м"), ("N", "Мощность, кВт"))

b = Block("ITP_TO_PLAST", "Теплообменник пластинчатый", "equipment", G205, base_point="левый нижний угол корпуса",
          mirror=True, spec=spec(SPEC_EQ, "Теплообменник пластинчатый {MARKA}, Q={Q} кВт, F={F} м²"),
          notes="Противоток: греющая сторона слева (p_in сверху, p_out снизу), нагреваемая справа "
                "(s_in снизу, s_out сверху). Отражение по горизонтали допускается.")
b.poly([(0, 0), (14, 0), (14, 32), (0, 32)], closed=True)
zz = [(7, 2)] + [(4.5 if i % 2 else 9.5, 2 + i * 2.0) for i in range(1, 15)] + [(7, 30)]
b.poly(zz)
b.port("p_in", 0, 28, -1, 0, "pipe", "Греющая сторона, вход")
b.port("p_out", 0, 4, -1, 0, "pipe", "Греющая сторона, выход")
b.port("s_in", 14, 4, 1, 0, "pipe", "Нагреваемая сторона, вход")
b.port("s_out", 14, 28, 1, 0, "pipe", "Нагреваемая сторона, выход")
b.std_attrs(("Q", "Тепловая мощность, кВт"), ("F", "Площадь поверхности, м²"), p=(7, 16))

b = Block("ITP_BAK_RASSH", "Бак расширительный мембранный", "equipment", G205, base_point="порт in (снизу)",
          symmetric=True, spec=spec(SPEC_EQ, "Бак расширительный мембранный {MARKA}, V={V} л"),
          notes="Изображение симметрично: при подключении сверху вставлять с поворотом 180°.")
b.line((0, 0), (0, 2))
# табл. 2 п. 1б: бак закрытый с давлением выше атмосферного — боковые стороны выпуклые
b.blk.add_lwpolyline([(-3.4, 2, 0, 0, 0), (3.4, 2, 0, 0, 0.28), (3.4, 7, 0, 0, 0), (-3.4, 7, 0, 0, 0.28)],
                     format="xyseb", close=True, dxfattribs={"layer": "0"})
b.port("in", 0, 0, 0, -1); b.std_attrs(("V", "Объём, л"), p=(0, 4.5))

b = Block("ITP_UPD", "Установка поддержания давления", "equipment", G205, base_point="порт in (снизу)",
          symmetric=True, spec=spec(SPEC_EQ, "Установка поддержания давления {MARKA}, бак V={V} л"),
          notes="Насосы, перепускные клапаны, автоматика и безнапорный бак одним обозначением.")
b.line((0, 0), (0, 2)); b.poly([(-4.5, 2), (4.5, 2), (4.5, 9), (-4.5, 9)], closed=True)
b.port("in", 0, 0, 0, -1); b.std_attrs(("V", "Объём бака, л"), ("N", "Мощность насоса, кВт"), p=(0, 4.4))
b.attr("ZNAK", "Надпись в обозначении", "УПД", (0, 4.4), visible=True)

# ====================================================================== СЛУЖЕБНЫЕ
b = Block("ITP_UZEL", "Узел соединения трубопроводов (точка)", "service", G206, base_point="центр",
          spec=NO_SPEC, check=False)
b.circle((0, 0), 0.6, filled=True)
b.port("c", 0, 0, 0, 0, "junction")

b = Block("ITP_STRELKA", "Направление потока", "service", G206, base_point="остриё стрелки на оси трубы",
          spec=NO_SPEC, check=False)
b.fill([(0, 0), (-2.4, 1.6), (-2.4, -1.6)])        # табл. 5 п. 1: короткий широкий треугольник

b = Block("ITP_MARKA_TRUB", "Обозначение трубопровода в разрыве линии", "service", G206,
          spec=NO_SPEC, check=False,
          notes="Вставляется в цепочку как линейный элемент длиной 10 мм; текст — атрибут CODE.")
b.attr("CODE", "Обозначение трубопровода", "Т1", (5, 0), visible=True)
b.inline(10)

b = Block("ITP_VYNOSKA", "Выноска позиции", "service", "ГОСТ 2.316-2008, ГОСТ Р 21.101-2026", base_point="точка внутри контура элемента",
          spec=NO_SPEC, check=False,
          notes="Линия-выноска заканчивается точкой внутри контура элемента; номер позиции — на полке, "
                "шрифт на размер больше основного (3,5 мм). Генератор строит и выноски другой формы.")
b.circle((0, 0), 0.5, filled=True); b.line((0, 0), (5, 5)); b.line((5, 5), (15, 5))
b.attr("POS", "Номер позиции", "1", (10, 5.8), visible=True, h=TH_POS, align=TextEntityAlignment.BOTTOM_CENTER)

# ---------------------------------------------------------------- сверка с ГОСТ (21.12.2026, по рисункам)
# composition — откуда элемент; drawing — «по ГОСТ» (сверено с рисунком таблицы), «составной» (собран из
# обозначений ГОСТ), «нет в ГОСТ» (начертание мастерской — нужно решение ГИПа).
T6, T1, T2, T4, T5, T7 = (f"{G205} табл. {n}" for n in (6, 1, 2, 4, 5, 7))
OK, COMP, NOG = "по ГОСТ", "составной из обозначений ГОСТ", "нет в ГОСТ — начертание мастерской"
GOST_CHECK = {
    "ITP_KRAN_SHAR": (f"{T6} п. 16 «Кран шаровый»", OK),
    "ITP_ZADVIZHKA": (f"{T6} п. 10 «Задвижка (общее обозначение)»", OK),
    "ITP_ZATVOR": (f"{T6} п. 12 «Затвор дисковый»", OK),
    "ITP_KLAPAN_ZAP": (f"{T6} п. 1а «Клапан запорный проходной»", OK),
    "ITP_KLAPAN_OBR": (f"{T6} п. 5а «Клапан обратный проходной»", OK),
    "ITP_KLAPAN_BAL": (f"{T6} п. 4а «Клапан регулирующий проходной» + {T5} п. 4б «привод ручной»", COMP),
    "ITP_KLAPAN_REG_M": (f"{T6} п. 4а «Клапан регулирующий проходной» + {T5} п. 4г «электромашинный»", COMP),
    "ITP_KLAPAN_3H_M": (f"{T6} п. 4в «Клапан регулирующий тройной» + {T5} п. 4г «электромашинный»", COMP),
    "ITP_RDD": (f"{T7} п. 5 «Регулятор перепада давления, внешние отборы»", OK),
    "ITP_KLAPAN_EM": (f"{T6} п. 1а + {T5} п. 4в «исполнительный механизм электромагнитный»", COMP),
    "ITP_KLAPAN_PRED": (f"{T6} п. 6б «Клапан предохранительный угловой»", OK),
    "ITP_FILTR": (f"{T1} п. 1 «Фильтр»", OK),
    "ITP_GRYAZEVIK": (f"В {G205} нет", NOG),
    "ITP_VSTAVKA": (f"{T4} п. 6а «Вставка амортизационная»", OK),
    "ITP_PEREHOD": (f"{G206} табл. 1 «Переход» (рисунок не сверялся — нет файла ГОСТ 21.206)", NOG),
    "ITP_ZAGLUSHKA": (f"{G206} табл. 1 «Заглушка» (рисунок не сверялся — нет файла ГОСТ 21.206)", NOG),
    "ITP_SPUSKNIK": (f"{T6} п. 16 «Кран шаровый» + заглушка", COMP),
    "ITP_VOZDUHOOTV": (f"{T6} п. 18 «Воздухоотводчик автоматический» + п. 16 кран шаровый", COMP),
    "ITP_VORONKA": (f"В {G205} табл. 3 только сантехнические воронки", NOG),
    "ITP_MANOMETR": (f"{G208} прил. Б «PG»; кран — {T6} п. 14 «кран пробковый трёхходовой»", OK),
    "ITP_TERMOMETR": (f"{G208} прил. Б «TG»", OK),
    "ITP_DATCHIK": (f"{G208} табл. 1, 3; прил. Б (TE, PT …)", OK),
    "ITP_RASHODOMER": (f"{T6} п. 27 «Расходомер, общее обозначение»; буквы FE — в атрибуте", OK),
    "ITP_VODOSCHETCHIK": (f"{T6} п. 26 «Водомер (счётчик воды)»", OK),
    "ITP_TEPLOVYCH": (f"{G208} табл. 1 п. 3 «Функциональный блок цифровой техники» — прямоугольник", OK),
    "ITP_KONTROLLER": (f"{G208} табл. 1 п. 3 — прямоугольник", OK),
    "ITP_NASOS": (f"{T2} п. 3а «Насос, общее обозначение»", OK),
    "ITP_TO_PLAST": (f"{T1} п. 2 «Подогреватель» — только двухпортовый, для пластинчатого с четырьмя "
                     "патрубками обозначения нет", NOG),
    "ITP_BAK_RASSH": (f"{T2} п. 1б «Бак закрытый с давлением выше атмосферного»", OK),
    "ITP_UPD": ("прямоугольник с надписью: обозначения установки в ГОСТ 21.205 нет", NOG),
    "ITP_UZEL": (f"{G206}: соединение трубопроводов", OK),
    "ITP_STRELKA": (f"{T5} п. 1 «Направление потока жидкости»", OK),
    "ITP_MARKA_TRUB": (f"{G206} п. 3.8: обозначение в разрыве линии", OK),
    "ITP_VYNOSKA": ("ГОСТ 2.316-2008; ГОСТ Р 21.101-2026", OK),
}
# Точка выноски (ГОСТ 2.316 — внутри контура): у арматуры — в левом треугольнике корпуса, чтобы не закрывать
# знак в центре (окружность крана шарового, черта задвижки, остриё стрелки регулирования).
for blk in Block.registry:
    if blk.name in ("ITP_KRAN_SHAR", "ITP_ZADVIZHKA", "ITP_KLAPAN_ZAP", "ITP_KLAPAN_BAL", "ITP_KLAPAN_REG_M",
                    "ITP_KLAPAN_3H_M", "ITP_RDD", "ITP_KLAPAN_EM"):
        blk.meta["leader_tip"] = [1.0, 0.0]
    elif blk.name == "ITP_UPD":                 # над надписью
        blk.meta["leader_tip"] = [0.0, 7.6]
    elif blk.name == "ITP_KLAPAN_OBR":          # белый треугольник — вход; в залитом точка не видна
        blk.meta["leader_tip"] = [1.0, 0.0]

for blk in Block.registry:
    comp, drw = GOST_CHECK[blk.name]
    blk.meta["gost_check"] = {"composition": comp, "drawing": drw}
    blk.meta["needs_gost_check"] = drw == NOG

# ---------------------------------------------------------------- габариты блоков
for blk in Block.registry:
    ents = [e for e in blk.blk if e.dxftype() not in ("ATTDEF", "POINT")]
    ext = ezbbox.extents(ents, fast=True)
    for p in blk.meta["ports"]:
        ext.extend([(p["x"], p["y"])])
    blk.meta["bbox"] = [round(ext.extmin.x, 3), round(ext.extmin.y, 3), round(ext.extmax.x, 3), round(ext.extmax.y, 3)]

# ---------------------------------------------------------------- лист условных обозначений
msp = doc.modelspace()
CATS = [("armatura", "Арматура"), ("kip", "Приборы и автоматика"), ("equipment", "Оборудование"),
        ("service", "Служебные обозначения")]
COLW = [10, 40, 78, 42]   # №, УГО, наименование, имя блока
TW = sum(COLW)


def tline(a, b_):
    msp.add_line(a, b_, dxfattribs={"layer": "ITP_LEGEND"})


def ttext(s, p, h=TH, align=ML):
    msp.add_text(s, height=h, dxfattribs={"layer": "ITP_TEXT", "style": STYLE}).set_placement(p, align=align)


def wrap(s, n=36):
    words, lines, cur = s.split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > n:
            lines.append(cur); cur = w
        else:
            cur = (cur + " " + w).strip()
    lines.append(cur)
    return lines


rows = []
for cat, cat_title in CATS:
    rows.append(("cat", cat_title))
    for blk in Block.registry:
        if blk.meta["category"] == cat:
            rows.append(("blk", blk))
rows.append(("cat", "Трубопроводы и линии"))
for code, desc, aci in PIPE_STYLES:
    rows.append(("pipe", (code, desc)))
rows.append(("line", ("ITP_IMPULS", "Импульсная линия регулятора (штриховая тонкая)")))
rows.append(("line", ("ITP_SIGNAL", "Линия связи автоматики (сплошная тонкая, ГОСТ 21.208)")))


def row_h(r):
    if r[0] == "cat":
        return 8
    if r[0] == "blk":
        x0, y0, x1, y1 = r[1].meta["bbox"]
        return max(10, (y1 - y0) + 6, 4 * len(wrap(r[1].title)) + 3)
    if r[0] == "pipe":
        return max(8, 4 * len(wrap(r[1][1])) + 3)
    return 8


NCOL = 3
total = sum(row_h(r) for r in rows)
target = total / NCOL
cols, cur, acc = [], [], 0
for r in rows:
    if acc + row_h(r) > target + 6 and len(cols) < NCOL - 1:
        cols.append(cur); cur, acc = [], 0
    cur.append(r); acc += row_h(r)
cols.append(cur)

X0, Y0, GAP = 0.0, 0.0, 14.0
ttext(f"Условные обозначения схемы ИТП — библиотека ITP_UGO, версия {VERSION}", (X0, Y0 + 14), h=5, align=BL)
ttext("Начертания сверены по рисункам ГОСТ 21.205-2016 и ГОСТ 21.208-2013; элементы, которых нет в ГОСТ, — начертание мастерской.",
      (X0, Y0 + 6), h=TH, align=BL)
num = 0
for ci, col in enumerate(cols):
    x = X0 + ci * (TW + GAP)
    y = Y0
    hdr = ["№", "Обозначение", "Наименование", "Блок"]
    tline((x, y), (x + TW, y))
    xs = [x]
    for w in COLW:
        xs.append(xs[-1] + w)
    for i, hname in enumerate(hdr):
        ttext(hname, ((xs[i] + xs[i + 1]) / 2, y - 4), align=MC)
    y -= 8
    tline((x, y), (x + TW, y))
    top = Y0
    for r in col:
        h = row_h(r)
        yc = y - h / 2
        if r[0] == "cat":
            ttext(r[1], (x + 2, yc), h=3.5)
        elif r[0] == "blk":
            num += 1
            blk = r[1]
            x0, y0, x1, y1 = blk.meta["bbox"]
            cx = (xs[1] + xs[2]) / 2 - (x0 + x1) / 2
            cy = yc - (y0 + y1) / 2
            ref = msp.add_blockref(blk.name, (cx, cy), dxfattribs={"layer": "ITP_UGO"})
            ref.add_auto_attribs({})
            ttext(str(num), ((xs[0] + xs[1]) / 2, yc), align=MC)
            lines = wrap(blk.title)
            for k, ln in enumerate(lines):
                ttext(ln, (xs[2] + 2, yc + (len(lines) - 1) * 2.0 - k * 4.0))
            ttext(blk.name, (xs[3] + 2, yc), h=TH)
        elif r[0] == "pipe":
            code, desc = r[1]
            lay = pipe_layer(code)
            msp.add_line((xs[1] + 3, yc), (xs[1] + 14, yc), dxfattribs={"layer": lay})
            ttext(code, (xs[1] + 20, yc), align=MC)
            msp.add_line((xs[1] + 26, yc), (xs[1] + 37, yc), dxfattribs={"layer": lay})
            lines = wrap(desc)
            for k, ln in enumerate(lines):
                ttext(ln, (xs[2] + 2, yc + (len(lines) - 1) * 2.0 - k * 4.0))
            ttext(lay, (xs[3] + 2, yc), h=TH)
        elif r[0] == "line":
            lay, desc = r[1]
            msp.add_line((xs[1] + 3, yc), (xs[1] + 37, yc), dxfattribs={"layer": lay})
            ttext(desc, (xs[2] + 2, yc))
            ttext(lay, (xs[3] + 2, yc), h=TH)
        y -= h
        tline((x, y), (x + TW, y))
    for xv in xs:
        tline((xv, top), (xv, y))

doc.saveas(OUT / "ITP_UGO_library.dxf")

# ---------------------------------------------------------------- манифест
manifest = {
    "library": {
        "name": "ITP_UGO",
        "version": VERSION,
        "status": "состав и правила сверены по тексту ГОСТ 21.205-2016, 21.206-2012, 21.208-2013; начертания — см. gost_check каждого блока",
        "dxf_file": "ITP_UGO_library.dxf",
        "dxf_version": "R2013 (AC1027)",
        "units": "мм на листе",
        "conventions": {
            "scale": "Схема без масштаба. Блоки вставляются в масштабе 1, размеры в мм на листе.",
            "flow": "Линейные блоки нарисованы с потоком слева направо; порт in — в базовой точке (0,0), порт out — справа на оси y=0.",
            "ports": "POINT на слое ITP_PORT с XDATA 'ITP_PORT': [1000 имя, 1000 тип, 1040 dx, 1040 dy]. Координаты — в системе блока.",
            "port_kinds": {
                "pipe": "трубопровод",
                "drain": "сброс / дренаж",
                "process": "точка отбора прибора (гильза, штуцер) на трубопроводе",
                "impulse": "импульсная линия (слой ITP_IMPULS)",
                "signal": "линия связи автоматики (слой ITP_SIGNAL)",
                "junction": "узел соединения, направление не задано",
            },
            "dir": "Единичный вектор наружу из блока — направление, в котором к порту подходит линия.",
            "transform": "world = insert + R(rotation)·S(mirror)·local; dir поворачивается так же. Допустимые повороты — allowed_rotations; отражение — только при mirror_allowed.",
            "geometry_layer": "Геометрия блоков на слое 0, цвет и вес ПО СЛОЮ; блоки вставлять на слой ITP_UGO.",
            "attributes": "Все атрибуты, кроме visible=true, невидимые и служат для связи с моделью проекта и спецификацией.",
            "spec": "name_template — шаблон строки спецификации; {TAG} заменяется значением атрибута. counted=false — в спецификацию не попадает.",
            "replace_graphics": "Графику блока можно перерисовать в CAD без изменения кода генератора, если сохранены имя блока, порты (координаты, имена, XDATA) и теги атрибутов. После правки — запустить validate_library.py.",
        },
        "text": {"style": STYLE, "font": FONT_FILE, "font_dir": "fonts", "height_main": TH,
                 "height_in_symbol": TH_S, "height_position": TH_POS, "height_heading": 3.5},
        "lines": {"pipe_mm": 0.7, "main_mm": 0.5, "thin_mm": 0.25, "basis": "ГОСТ 2.303-68; ГОСТ 21.206-2012 п. 3.7; ГОСТ 21.208-2013 п. 6.2"},
        "norms": [G205, G206, G208, "ГОСТ 2.303-68", "ГОСТ 2.304-81", "ГОСТ 2.316-2008", "ГОСТ Р 21.101-2026", "ГОСТ 21.110-2013"],
    },
    "layers": [dict(name=n, aci=a, lineweight_mm=lw / 100, linetype=lt, plot=p, purpose=d)
               for n, a, lw, lt, p, d in SERVICE_LAYERS],
    "linetypes": [dict(name=n, pattern=p, description=d) for n, (p, d) in LINETYPES.items()],
    "pipe_styles": [dict(code=c, name=d, layer=pipe_layer(c), aci=a, lineweight_mm=0.7,
                         note="ГОСТ 21.205-2016 разд. 4 (сверено по тексту)" if "." not in c
                         else "индекс зоны ГВС — обозначение, принятое в проекте (на базе ГОСТ 21.205-2016)")
                    for c, d, a in PIPE_STYLES],
    "blocks": [blk.meta for blk in Block.registry],
}
(OUT / "ITP_UGO_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"blocks: {len(Block.registry)}; legend columns: {len(cols)}")
