"""Модель проекта — подмножество Приложения А ТЗ, нужное генератору схемы.

Полную схему модели оформляет этап 1; здесь только поля, которые читает генератор.
Значения хранятся как во входном JSON; перевод единиц — забота расчётного ядра.
"""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

TANK_MAX_M = 45.0               # статическая высота, до которой применяют мембранные баки, м (СП 510, п. 8.6.1)
DN_ROW = (15, 20, 25, 32, 40, 50, 65, 80, 100, 125, 150, 200, 250, 300, 350, 400)

class _Open(BaseModel):
    model_config = ConfigDict(extra="allow")


class ProjectInfo(_Open):
    code: str
    object: str
    city: str = ""
    stage: str = "Р"
    address: str = ""
    customer: str = ""
    organization: str = "ООО ПМ «Тандем»"                # графа 9 основной надписи
    signatures: dict[str, str] = Field(default_factory=dict)   # «Разраб.» → фамилия и т. д.


class TechConditions(_Open):
    network_curve: dict = Field(default_factory=dict)
    required_scheme: dict = Field(default_factory=dict)
    rdd: bool = True                    # регулятор перепада давления на вводе (M03)
    rdd_place: Literal["return", "supply"] = "return"   # на каком трубопроводе ввода стоит РДД
    p1: float | None = None             # давление в подающем в точке подключения, МПа (расчётное)
    p2: float | None = None             # давление в обратном, МПа
    p1_min: float | None = None         # диапазоны по ТУ: худшие случаи для РДД, подпитки, шкал манометров
    p1_max: float | None = None
    p2_min: float | None = None
    p2_max: float | None = None
    pst: float | None = None            # статическое давление, МПа
    tau1_summer: float | None = None    # τ1 в неотопительный период, °C (нет — точка излома)
    p1_summer: float | None = None      # давления в неотопительный период, МПа
    p2_summer: float | None = None


class Circuit(_Open):
    id: str
    type: str                           # heating | ventilation | floor | other
    name: str
    pipes: list[str]
    q_kw: float = Field(gt=0)
    t_supply: float
    t_return: float
    connection: Literal["auto", "independent", "dependent", "direct"] = "auto"
    # auto и independent — через теплообменник; dependent — насос смешения на перемычке; direct — прямое
    hx_redundancy: str = "1x100"        # 1x100 | 2x50 | 2x100
    pump_redundancy: str = "1+1"        # 1+1 | twin | 1
    metering: str = "common"
    dp_system_kpa: float | None = None  # сопротивление системы (по ОВ)
    h_top_m: float | None = None        # отметка верхней точки системы над ИТП
    volume_l: float | None = None       # объём воды в системе
    p_allow_mpa: float | None = Field(default=None, gt=0)   # допустимое рабочее давление системы (приборы, ТО)
    hold: Literal["auto", "tank", "unit"] = "auto"          # давление держит мембранный бак или установка (УПД)

    return_max: float | None = None     # температура возврата в сеть, согласованная с ТСО сверх графика, °C
    return_doc: str = ""                # основание согласования

    @property
    def hold_unit(self) -> bool:
        """Установка поддержания давления вместо бака: по решению инженера или по высоте системы."""
        return self.independent and (self.hold == "unit" or self.hold == "auto" and (self.h_top_m or 0) > TANK_MAX_M)

    @model_validator(mode="after")
    def _temps(self) -> Circuit:
        if self.t_supply <= self.t_return:
            raise ValueError(f"контур {self.id}: температура подачи {self.t_supply} °C должна быть выше "
                             f"температуры обратной {self.t_return} °C")
        return self

    @field_validator("pipes")
    @classmethod
    def _two_pipes(cls, v: list[str]) -> list[str]:
        if len(v) != 2:
            raise ValueError("у контура два трубопровода: подающий и обратный")
        return v

    @property
    def independent(self) -> bool:
        return self.connection in ("auto", "independent")

    @property
    def hx_count(self) -> int:
        return 2 if self.hx_redundancy.startswith("2") else 1

    @property
    def hx_unit_q(self) -> float:
        return self.q_kw / 2 if self.hx_redundancy == "2x50" else self.q_kw


class GvsZone(_Open):
    """Вторая (верхняя) зона ГВС: свой теплообменник (ступени), циркуляция и подача холодной воды
    повысительными насосами — в составе ИТП (подбираются здесь) или от насосной водоснабжения
    (давление и расход — исходные данные)."""
    name: str = "ГВС, 2-я зона"
    q_max_kw: float = Field(gt=0)
    q_avg_kw: float | None = None
    q_circ_kw: float | None = None
    h_required_m: float | None = None   # требуемый напор ГВС зоны на выходе из ИТП
    dp_circ_kpa: float | None = Field(default=None, ge=0)  # потери циркуляции в системе зоны (раздел ВК)
    pipes: dict[str, str] = Field(default_factory=lambda: {"hot": "Т3.2", "circ": "Т4.2", "cold": "В1.2"})
    hx_redundancy: str = "1x100"
    circ_pump_redundancy: str = "1+1"
    booster: str = "itp"                # itp — насосы в ИТП; external — в насосной водоснабжения
    booster_redundancy: str = "1+1"
    ext_p_mpa: float | None = Field(default=None, gt=0)    # давление ХВС зоны на вводе в ИТП (от насосной)
    ext_g_m3h: float | None = Field(default=None, gt=0)    # расход от насосной

    @field_validator("booster")
    @classmethod
    def _booster(cls, v: str) -> str:
        if v not in ("itp", "external"):
            raise ValueError("повысительные насосы: itp (в составе ИТП) или external (в насосной водоснабжения)")
        return v


class Gvs(_Open):
    q_max_kw: float = Field(gt=0)
    q_avg_kw: float | None = None
    t_hot: float = 60
    t_cold_winter: float = 5
    t_cold_summer: float = 15
    pipes: dict[str, str] = Field(default_factory=lambda: {"hot": "Т3", "circ": "Т4", "cold": "В1"})
    hx_redundancy: str = "1x100"
    circ_pump_redundancy: str = "1+1"
    q_circ_kw: float | None = None      # теплопотери циркуляции
    q_includes_circ: bool = True        # Qмакс из раздела ВК уже включает теплопотери (СП 30)
    h_cold_m: float | None = None       # гарантированный (минимальный) напор ХВС на вводе
    h_cold_max_m: float | None = None   # наибольший напор ХВС на вводе — для Pнастр и шкал
    h_required_m: float | None = None   # требуемый напор ГВС (1-я зона) на выходе из ИТП
    dp_circ_kpa: float | None = Field(default=None, ge=0)  # потери циркуляции в системе 1-й зоны (раздел ВК)
    zone2: GvsZone | None = None

    @model_validator(mode="after")
    def _temps(self) -> Gvs:
        if self.t_hot <= self.t_cold_winter:
            raise ValueError(f"температура горячей воды {self.t_hot} °C должна быть выше холодной "
                             f"{self.t_cold_winter} °C")
        return self


class SchemeEdit(_Open):
    """Правка арматуры на схеме (edits.py): убрать элемент шаблона или добавить новый рядом с ним."""
    op: Literal["del", "add"]
    at: str = Field(pattern=r"^[^/]+/[^/]+/\d+/\d+(\.\d+)?:.*$", max_length=120)    # место: «C1/ps/1/2:ps_filter»
    side: Literal["before", "after"] = "after"                                      # по ходу воды
    kind: Literal["", "ball", "butterfly", "balance", "check", "filter", "mano", "thermo", "drain", "vent"] = ""
    id: str = Field(default="", pattern=r"^(add\d{1,3})?$")                         # роль добавленного элемента

    @model_validator(mode="after")
    def _whole(self) -> SchemeEdit:
        if self.op == "add" and not (self.kind and self.id):
            raise ValueError("у добавленного элемента нет вида или обозначения")
        return self


class Scheme(_Open):
    template: str                       # результат модуля выбора схемы (ТЗ 4)
    sheet_format: str = "auto"          # формат листа по ГОСТ 2.301 («А1», «А2×3» …) или auto
    rows: Literal["auto", "1", "2", "compact"] = "auto"   # раскладка листа (assemble.LAYOUTS)
    signals: Literal["numbers", "lines"] = "numbers"      # линии связи: с разрывом под номерами или сплошные
    crossings: Literal["gap", "arc", "cross"] = "gap"     # пересечение труб: разрыв, дуга или без изменений
    reducers: Literal["show", "hide"] = "show"            # значки переходов диаметров на схеме
    album: bool = False                 # комплект листов в одном DXF: общие данные, схема, спецификация, план
    # ручная правка положения, мм: «leader:ключ#n» — полка относительно острия, «label:…» и «module:…» — сдвиг
    shifts: dict[str, tuple[float, float]] = Field(default_factory=dict)
    edits: list[SchemeEdit] = Field(default_factory=list, max_length=60)       # арматура, правленная вручную


class CalcSettings(_Open):
    """Допущения предварительного расчёта (страница «Расчёт» программы)."""
    v_max: float = Field(default=1.2, gt=0)             # скорость воды для выбора DN, м/с
    dp_valve_kpa: float = Field(default=25, gt=0)       # потери на регулирующем клапане, не менее
    dp_hx_kpa: float = Field(default=20, ge=0)          # допустимые потери в теплообменнике по каждой стороне
    dp_itp_kpa: float = Field(default=15, ge=0)         # потери в обвязке ИТП, пока нет длин участков
    fill_h: float = Field(default=5, gt=0, le=5)        # время заполнения систем, ч: не более 5 (СП 510, п. 8.3.7)
    pipe_ke: float = Field(default=0.5, gt=0, le=5)     # эквивалентная шероховатость труб, мм
    pipe_reserve_pct: float = Field(default=5, ge=0, le=100)   # запас труб и изоляции в спецификации
    iso_lambda: float = Field(default=0.045, gt=0, le=0.2)     # теплопроводность изоляции, Вт/(м·К)
    iso_k: float = Field(default=0.96, gt=0, le=1)      # район строительства: 0,96 — Дальний Восток (СП 61, табл. 13)
    auth_min: float = Field(default=0.5, ge=0, lt=1)    # минимальный авторитет регулирующего клапана
    hx_k: float = Field(default=5000, gt=0)             # коэффициент теплопередачи для оценки площади, Вт/(м²·К)
    hx_reserve_pct: float = Field(default=20, ge=0)     # запас поверхности теплообмена: 20 % (СП 510, п. 8.2.4)
    hx_port_v: float = Field(default=3, gt=0)           # скорость в патрубках ТО при подборе по каталогу, м/с
    dt_min: float = Field(default=5, gt=0)              # недогрев на теплообменнике, °C
    pump_margin_pct: float = Field(default=10, ge=0)    # запас напора насоса
    t_gvs_return: float = 30            # греющая вода после ТО ГВС (одноступенчатая схема) в точке излома, °C
    cav_z: float = Field(default=0.5, gt=0, le=1)       # коэффициент начала кавитации клапана до подбора (паспорт)
    meter_v_max: float = Field(default=10, gt=0)        # расходомер: скорость при Gmax, м/с (до паспорта прибора)
    meter_range: float = Field(default=150, gt=1)       # расходомер: Gmax / Gmin (до паспорта прибора)


class Meter(_Open):
    """Диапазон измерения расходомера по паспорту: заменяет оценку для этого DN."""
    dn: int = Field(gt=0)
    gmin: float = Field(gt=0)
    gmax: float = Field(gt=0)
    name: str = ""

    @model_validator(mode="after")
    def _range(self) -> Meter:
        if self.gmin >= self.gmax:
            raise ValueError(f"расходомер DN {self.dn}: Gmin должен быть меньше Gmax")
        return self


class Opening(_Open):
    """Дверь или ввод в стене: стена (N — верхняя на плане, E, S, W), отступ от её левого (нижнего) угла, ширина, м."""
    wall: Literal["N", "E", "S", "W"] = "S"
    at: float = Field(default=0.5, ge=0)
    width: float = Field(default=0.9, gt=0)


class Obstacle(_Open):
    """Колонна, приямок, шахта — место, занятое в помещении. Координаты левого нижнего угла, м."""
    name: str = "Колонна"
    x: float = 0
    y: float = 0
    l: float = Field(default=0.4, gt=0)      # noqa: E741 — длина по X
    b: float = Field(default=0.4, gt=0)
    pit: bool = False                        # приямок: через него можно пройти по решётке


class RoomItem(_Open):
    """Правка инженера по одному предмету: габариты и положение (нет — автоматически)."""
    l: float | None = Field(default=None, gt=0)      # noqa: E741
    b: float | None = Field(default=None, gt=0)
    h: float | None = Field(default=None, gt=0)
    x: float | None = None
    y: float | None = None
    rot: bool = False


Metre = Annotated[float, Field(ge=-1, le=101, allow_inf_nan=False)]
Point3 = tuple[Metre, Metre, Metre]
Way = Annotated[list[Point3], Field(min_length=2, max_length=60)]


class Room(_Open):
    """Помещение ИТП, заданное инженером: план строится внутри него."""
    l: float = Field(gt=0, le=100)           # noqa: E741 — длина по X, м
    b: float = Field(gt=0, le=100)           # ширина по Y, м
    h: float = Field(default=2.7, gt=0)      # высота в свету
    doors: list[Opening] = Field(default_factory=list)
    inlet: Opening = Field(default_factory=lambda: Opening(wall="W", at=1.6, width=0.6))   # ввод тепловой сети
    obstacles: list[Obstacle] = Field(default_factory=list)
    items: dict[str, RoomItem] = Field(default_factory=dict)
    # трубы, сдвинутые инженером: ключ участка → номер отрезка между аппаратами → точки; концы подтягивает routing.py
    pipes: dict[str, dict[str, Way]] = Field(default_factory=dict)
    nodes: dict[str, Point3] = Field(default_factory=dict)     # сдвинутые тройники, врезки и выходы к системам


class Metering(_Open):
    """Проект узла учёта тепловой энергии: то, чего нет в расчёте ИТП."""
    contract: str = ""                       # договор теплоснабжения: номер и дата
    boundary: str = ""                       # граница балансовой принадлежности
    boundary_m: float | None = Field(default=None, ge=0, le=5000)     # труба от границы до узла учёта, м
    t_in: float = Field(default=20, ge=5, le=30)       # расчётная температура воздуха в здании, °C
    t_cold: float = Field(default=0, ge=0, le=25)      # холодная вода в формуле учёта, °C (п. 112 Правил № 1034)
    remote: str = ""                         # передача данных в ТСО
    demands: str = ""                        # требования ТСО к учёту


class Revision(_Open):
    """Изменение после выпуска: строка основной надписи и облака на схеме."""
    no: int = Field(ge=1)
    doc: str = ""                            # № док. (разрешение)
    date: str = ""
    keys: list[str] = Field(default_factory=list)     # изменённые элементы
    text: str = ""


class CheckRegime(_Open):
    """Свой проверочный режим: подобранное оборудование при других условиях. На подбор не влияет.
    Пустое поле — как в ТУ: τ1 по графику при tn, давления расчётные (без отопления — летние)."""
    name: str = Field(min_length=1, max_length=60)
    tn: float | None = Field(default=None, ge=-60, le=15)      # наружный воздух, °C; нет — расчётная
    tau1: float | None = Field(default=None, ge=30, le=180)    # подача сети, °C
    p1: float | None = Field(default=None, gt=0, le=2.5)       # давления на вводе, МПа
    p2: float | None = Field(default=None, gt=0, le=2.5)
    off: list[str] = Field(default_factory=list)               # выключенные контуры и зоны ГВС: C1, GVS, GVS2


class ProjectModel(_Open):
    project: ProjectInfo
    version: str = "черновик"
    tech_conditions: TechConditions = Field(default_factory=TechConditions)
    circuits: list[Circuit]
    gvs: Gvs | None = None
    scheme: Scheme
    makeup_pump_redundancy: str = "1+1"
    equipment_defaults: dict[str, dict[str, str]] = Field(default_factory=dict)  # по имени блока
    equipment: dict[str, dict[str, str]] = Field(default_factory=dict)           # по ключу «экземпляр.роль»
    results: dict = Field(default_factory=dict)                                 # результаты расчётного ядра
    calc: CalcSettings = Field(default_factory=CalcSettings)
    meters: list[Meter] = Field(default_factory=list)                           # расходомеры по паспортам
    pipe_len: dict[str, float] = Field(default_factory=dict)                    # длины участков, м (piping.py)
    pipe_dn: dict[str, int] = Field(default_factory=dict)                       # DN участков, выбранные инженером
    room: Room | None = None                                                    # помещение ИТП
    revisions: list[Revision] = Field(default_factory=list)                     # изменения после выпуска
    metering: Metering = Field(default_factory=Metering)                        # проект узла учёта (УУТЭ)
    check_regimes: list[CheckRegime] = Field(default_factory=list, max_length=3)    # свои режимы (ownregimes.py)

    @field_validator("pipe_len")
    @classmethod
    def _lengths(cls, v: dict[str, float]) -> dict[str, float]:
        if any(not 0 <= x <= 1000 for x in v.values()):
            raise ValueError("длина участка трубопровода — от 0 до 1000 м")
        return v

    @field_validator("pipe_dn")
    @classmethod
    def _sizes(cls, v: dict[str, int]) -> dict[str, int]:
        if any(x not in DN_ROW for x in v.values()):
            raise ValueError("DN участка трубопровода — из ряда " + ", ".join(map(str, DN_ROW)))
        return v


def pump_count(redundancy: str) -> int:
    """1+1 — два насоса в параллель; сдвоенный (twin) и одиночный — один блок."""
    return 2 if redundancy.replace(" ", "") == "1+1" else 1
