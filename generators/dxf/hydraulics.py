"""Условные проходы трубопроводов для подписей на схеме.

Расходы и DN считает предварительный расчёт (calcparams.Hydro): G = 3,6·Q/(c·Δt), DN — наименьший из
ряда, при котором скорость воды не больше заданной (по внутреннему диаметру стальной трубы).
Результаты расчётного ядра, если есть, имеют приоритет.
"""
from __future__ import annotations

from .calcparams import K_FLOW, Hydro
from .calcparams import dn_for as _dn_for
from .model import ProjectModel

V_MAX = 1.2              # м/с, по умолчанию (настройка расчёта model.calc.v_max)


def flow_t_h(q_kw: float, dt: float) -> float | None:
    if q_kw <= 0 or dt <= 0:
        return None
    return K_FLOW * q_kw / dt


def dn_for(g_t_h: float | None, v_max: float = V_MAX) -> int | None:
    return _dn_for(g_t_h, v_max)


def _result_dn(m: ProjectModel, key: str, pipe: str) -> int | None:
    """DN из результатов расчётного ядра: results[key]["dn"][pipe], если ядро его посчитало."""
    v = m.results.get(key, {}).get("dn", {}).get(pipe)
    return int(v) if v else None


def pipe_dns(m: ProjectModel, hydro: Hydro | None = None) -> dict[str, str]:
    """Подписи «DN …» по коду трубопровода (контекст модулей: $dn_<код>)."""
    h = hydro or Hydro(m)
    out: dict[str, int | None] = dict(h.dns())
    for code in ("Т1", "Т2"):
        out[code] = _result_dn(m, "network", code) or out.get(code)
    for c in m.circuits:
        for code in c.pipes:
            out[code] = _result_dn(m, c.id, code) or out.get(code)
    for z in h.zones.values():
        for code in z.pipes.values():
            out[code] = _result_dn(m, z.id, code) or out.get(code)
    return {code: f"DN {dn}" for code, dn in out.items() if dn}
