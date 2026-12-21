"""Предварительные расходы и условные проходы трубопроводов для подписей на схеме.

Это не расчётное ядро: G = Q / (c·Δt), DN — наименьший из ряда, при котором скорость воды не больше
V_MAX (внутренний диаметр принят равным DN). Результаты расчётного ядра, если есть, имеют приоритет.
"""
from __future__ import annotations

import math

from .model import ProjectModel

DN_SERIES = (15, 20, 25, 32, 40, 50, 65, 80, 100, 125, 150, 200, 250, 300, 350, 400)   # ГОСТ 28338
V_MAX = 1.2              # м/с
KW_TO_T_H = 0.86         # 1 кВт при Δt = 1 К ≈ 0,86 т/ч


def flow_t_h(q_kw: float, dt: float) -> float | None:
    if q_kw <= 0 or dt <= 0:
        return None
    return KW_TO_T_H * q_kw / dt


def dn_for(g_t_h: float | None, v_max: float = V_MAX) -> int | None:
    if not g_t_h:
        return None
    q_m3_s = g_t_h / 3600.0                         # плотность воды ≈ 1 т/м³
    d_mm = math.sqrt(4 * q_m3_s / (math.pi * v_max)) * 1000
    return next((dn for dn in DN_SERIES if dn >= d_mm), DN_SERIES[-1])


def _result_dn(m: ProjectModel, key: str, pipe: str) -> int | None:
    """DN из результатов расчётного ядра: results[key]["dn"][pipe], если ядро его посчитало."""
    v = m.results.get(key, {}).get("dn", {}).get(pipe)
    return int(v) if v else None


def pipe_dns(m: ProjectModel) -> dict[str, str]:
    """Подписи «DN …» по коду трубопровода (контекст модулей: $dn_<код>)."""
    out: dict[str, int | None] = {}
    nc = m.tech_conditions.network_curve
    tau1, tau2 = float(nc.get("tau1") or 0), float(nc.get("tau2") or 0)
    q_total = sum(c.q_kw for c in m.circuits) + (m.gvs.q_max_kw if m.gvs else 0.0)
    g_net = m.results.get("network", {}).get("G_t_h") or flow_t_h(q_total, tau1 - tau2)
    for code in ("Т1", "Т2"):
        out[code] = _result_dn(m, "network", code) or dn_for(g_net)
    for c in m.circuits:
        g = m.results.get(c.id, {}).get("G_t_h") or flow_t_h(c.q_kw, c.t_supply - c.t_return)
        for code in c.pipes:
            out[code] = _result_dn(m, c.id, code) or dn_for(g)
    if m.gvs:
        g = m.results.get("GVS", {}).get("G_t_h") or flow_t_h(m.gvs.q_max_kw, m.gvs.t_hot - m.gvs.t_cold_winter)
        for role in ("hot", "cold"):
            code = m.gvs.pipes[role]
            out[code] = _result_dn(m, "GVS", code) or dn_for(g)
        circ = m.gvs.pipes["circ"]                  # циркуляция — только из расчётного ядра
        out[circ] = _result_dn(m, "GVS", circ)
    return {code: f"DN {dn}" for code, dn in out.items() if dn}
