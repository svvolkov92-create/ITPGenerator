"""Модель проекта — подмножество Приложения А ТЗ, нужное генератору схемы.

Полную схему модели оформляет этап 1; здесь только поля, которые читает генератор.
Значения хранятся как во входном JSON; перевод единиц — забота расчётного ядра.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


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
    p1: float | None = None             # давление в подающем в точке подключения, МПа (расчётное)
    p2: float | None = None             # давление в обратном, МПа
    p1_min: float | None = None         # диапазоны по ТУ: худшие случаи для РДД, подпитки, шкал манометров
    p1_max: float | None = None
    p2_min: float | None = None
    p2_max: float | None = None
    pst: float | None = None            # статическое давление, МПа


class Circuit(_Open):
    id: str
    type: str                           # heating | ventilation | floor | other
    name: str
    pipes: list[str]
    q_kw: float = Field(gt=0)
    t_supply: float
    t_return: float
    connection: str = "auto"            # auto | independent | dependent
    hx_redundancy: str = "1x100"        # 1x100 | 2x50 | 2x100
    pump_redundancy: str = "1+1"        # 1+1 | twin | 1
    metering: str = "common"
    dp_system_kpa: float | None = None  # сопротивление системы (по ОВ)
    h_top_m: float | None = None        # отметка верхней точки системы над ИТП
    volume_l: float | None = None       # объём воды в системе
    p_allow_mpa: float | None = Field(default=None, gt=0)   # допустимое рабочее давление системы (приборы, ТО)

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
    zone2: GvsZone | None = None

    @model_validator(mode="after")
    def _temps(self) -> Gvs:
        if self.t_hot <= self.t_cold_winter:
            raise ValueError(f"температура горячей воды {self.t_hot} °C должна быть выше холодной "
                             f"{self.t_cold_winter} °C")
        return self


class Scheme(_Open):
    template: str                       # результат модуля выбора схемы (ТЗ 4)
    sheet_format: str = "auto"          # формат листа по ГОСТ 2.301 («А1», «А2×3» …) или auto
    rows: Literal["auto", "1", "2"] = "auto"   # модули в один ряд, в два ряда (ГВС снизу) или авто по формату


class CalcSettings(_Open):
    """Допущения предварительного расчёта (страница «Расчёт» программы)."""
    v_max: float = Field(default=1.2, gt=0)             # скорость воды для выбора DN, м/с
    dp_valve_kpa: float = Field(default=25, gt=0)       # потери на регулирующем клапане, не менее
    dp_hx_kpa: float = Field(default=20, ge=0)          # допустимые потери в теплообменнике по каждой стороне
    dp_itp_kpa: float = Field(default=15, ge=0)         # потери в трубопроводах и арматуре ИТП
    auth_min: float = Field(default=0.5, ge=0, lt=1)    # минимальный авторитет регулирующего клапана
    hx_k: float = Field(default=5000, gt=0)             # коэффициент теплопередачи для оценки площади, Вт/(м²·К)
    hx_reserve_pct: float = Field(default=10, ge=0)     # запас поверхности теплообмена
    hx_port_v: float = Field(default=3, gt=0)           # скорость в патрубках ТО при подборе по каталогу, м/с
    dt_min: float = Field(default=5, gt=0)              # недогрев на теплообменнике, °C
    pump_margin_pct: float = Field(default=10, ge=0)    # запас напора насоса
    t_gvs_return: float = 30            # греющая вода после ТО ГВС (одноступенчатая схема) в точке излома, °C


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


def pump_count(redundancy: str) -> int:
    """1+1 — два насоса в параллель; сдвоенный (twin) и одиночный — один блок."""
    return 2 if redundancy.replace(" ", "") == "1+1" else 1
