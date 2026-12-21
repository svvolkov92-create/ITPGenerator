"""Модель проекта — подмножество Приложения А ТЗ, нужное генератору схемы.

Полную схему модели оформляет этап 1; здесь только поля, которые читает генератор.
Значения хранятся как во входном JSON; перевод единиц — забота расчётного ядра.
"""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator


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
    pst: float | None = None            # статическое давление, МПа


class Circuit(_Open):
    id: str
    type: str                           # heating | ventilation | floor | other
    name: str
    pipes: list[str]
    q_kw: float
    t_supply: float
    t_return: float
    connection: str = "auto"            # auto | independent | dependent
    hx_redundancy: str = "1x100"        # 1x100 | 2x50 | 2x100
    pump_redundancy: str = "1+1"        # 1+1 | twin | 1
    metering: str = "common"
    dp_system_kpa: float | None = None  # сопротивление системы (по ОВ)
    h_top_m: float | None = None        # отметка верхней точки системы над ИТП
    volume_l: float | None = None       # объём воды в системе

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


class Gvs(_Open):
    q_max_kw: float
    q_avg_kw: float | None = None
    t_hot: float = 60
    t_cold_winter: float = 5
    t_cold_summer: float = 15
    pipes: dict[str, str] = Field(default_factory=lambda: {"hot": "Т3", "circ": "Т4", "cold": "В1"})
    hx_redundancy: str = "1x100"
    circ_pump_redundancy: str = "1+1"
    q_circ_kw: float | None = None      # теплопотери циркуляции
    h_cold_m: float | None = None       # гарантированный напор ХВС на вводе


class Scheme(_Open):
    template: str                       # результат модуля выбора схемы (ТЗ 4)
    sheet_format: str = "auto"          # формат листа по ГОСТ 2.301 («А1», «А2×3» …) или auto


class CalcSettings(_Open):
    """Допущения предварительного расчёта (страница «Расчёт» программы)."""
    v_max: float = 1.2                  # скорость воды для выбора DN, м/с
    dp_valve_kpa: float = 25            # потери на регулирующем клапане
    dp_hx_kpa: float = 20               # допустимые потери в теплообменнике по каждой стороне
    dp_itp_kpa: float = 15              # потери в трубопроводах и арматуре ИТП
    auth_min: float = 0.5               # минимальный авторитет регулирующего клапана
    hx_k: float = 5000                  # коэффициент теплопередачи для оценки площади, Вт/(м²·К)
    hx_reserve_pct: float = 10          # запас поверхности теплообмена
    dt_min: float = 5                   # недогрев на теплообменнике, °C
    pump_margin_pct: float = 10         # запас напора насоса
    t_gvs_return: float = 30            # греющая вода после ТО ГВС в точке излома, °C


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
