"""Страница «Расчёт»: контуры по режимам, у каждого числа — формула, подстановка и источники.

Считает только Hydro; здесь — представление. Экран программы сам ничего не вычисляет.
"""
from __future__ import annotations

from typing import Any

from .calcparams import (
    DT_CIRC,
    G_ACC,
    K_FLOW,
    MIX_HEAD,
    T_IN,
    CircCalc,
    Hydro,
    Regime,
    dn_for,
    f,
    m3h,
    velocity,
)

Src = tuple[str, str, str]                 # название, значение, источник


def _cell(value: float | None, digits: int, unit: str, title: str, formula: str, subst: str, src: list[Src],
          note: str = "", bad: bool = False) -> dict[str, Any]:
    return {"v": value, "d": digits, "unit": unit, "title": title, "f": formula, "s": subst, "src": src,
            "note": note, "bad": bad}


def _itp_src(h: Hydro, module: str, side: str) -> str:
    return "по участкам" if side in h.losses.get(module, {}) else "настройка"


def _heat(h: Hydro, cc: CircCalc, r: Regime) -> dict[str, dict]:
    """Нагрузка, температуры и расходы контура в режиме."""
    c, s = cc.c, h.s
    qb = (T_IN - r.tn) / (T_IN - h.t_design)
    dt, th = (c.t_supply + c.t_return) / 2 - T_IN, c.t_supply - c.t_return
    over = r.tau2_sched is not None and r.tau2 > r.tau2_sched + 0.5
    note = f"По графику ТСО τ2 = {f(r.tau2_sched, 1)} °C." if r.tau2_sched is not None else ""
    if over and c.return_max is not None and r.tau2 <= c.return_max + 0.05:
        over, note = False, f"{note} Возврат до {f(c.return_max, 1)} °C согласован с ТСО."
    if over:
        note += " Возврат в сеть выше графика — согласуйте с ТСО или снизьте t2 контура."
    return {
        "q": _cell(r.q, 0, "кВт", "Тепловая нагрузка в режиме", "Q = Qр · (tв − tн) / (tв − tн.р)",
                   f"Q = {f(c.q_kw, 0)} · ({f(T_IN, 0)} − ({f(r.tn, 0)})) / ({f(T_IN, 0)} − ({f(h.t_design, 0)})) = "
                   f"{f(r.q, 1)} кВт",
                   [("Расчётная нагрузка", f"{f(c.q_kw, 0)} кВт", "ОВ"), ("tн режима", f"{f(r.tn, 0)} °C", "ТУ"),
                    ("tв", f"{f(T_IN, 0)} °C", "допущение")]),
        "t1": _cell(r.t1, 1, "°C", "Температура подачи вторичного контура", "t11 = tв + Δt′ · Q̄^0,8 + 0,5 · θ′ · Q̄",
                    f"t11 = {f(T_IN, 0)} + {f(dt, 1)} · {f(qb, 3)}^0,8 + 0,5 · {f(th, 0)} · {f(qb, 3)} = "
                    f"{f(r.t1, 1)} °C",
                    [("График контура", f"{f(c.t_supply, 0)}/{f(c.t_return, 0)} °C", "ОВ"),
                     ("Q̄ режима", f(qb, 3), "расчёт")]),
        "tau2": _cell(r.tau2, 1, "°C", "Температура сетевой воды после ТО" if cc.hx else "Температура обратной воды",
                      "τ2 = t21 + δmin" if cc.hx else "τ2 = t21: в сеть уходит вода системы",
                      f"τ2 = {f(r.t2, 1)} + {f(s.dt_min)} = {f(r.tau2, 1)} °C" if cc.hx else f"τ2 = {f(r.tau2, 1)} °C",
                      [("t21", f"{f(r.t2, 1)} °C", "расчёт"),
                       *([("δmin", f"{f(s.dt_min)} °C", "настройка")] if cc.hx else [])], note, over),
        "g2": _cell(r.g_sec, 2, "т/ч", "Расход во вторичном контуре", "G = 3,6 · Q / (c · (t11 − t21))",
                    f"G = 3,6 · {f(r.q, 1)} / (4,19 · ({f(r.t1, 1)} − {f(r.t2, 1)})) = {f(r.g_sec, 2)} т/ч",
                    [("Q режима", f"{f(r.q, 1)} кВт", "расчёт")]),
        "g1": _cell(r.g_net, 2, "т/ч", "Расход сетевой воды", "G = 3,6 · Q / (c · (τ1 − τ2))",
                    f"G = 3,6 · {f(r.q, 1)} / (4,19 · ({f(r.tau1, 1)} − {f(r.tau2, 1)})) = {f(r.g_net, 2)} т/ч",
                    [("τ1 по графику", f"{f(r.tau1, 0)} °C", "ТУ"), ("τ2", f"{f(r.tau2, 1)} °C", "расчёт")])
        if cc.c.connection != "direct" else
        _cell(r.g_net, 2, "т/ч", "Расход сетевой воды", "Вся вода системы — из сети", f"G = {f(r.g_net, 2)} т/ч",
              [("Расход в контуре", f"{f(r.g_sec, 2)} т/ч", "расчёт")]),
    }


def _exchanger(h: Hydro, cc: CircCalc, r: Regime) -> dict[str, dict]:
    if not cc.hx:
        return {}
    s, a, b = h.s, r.tau1 - r.t1, r.tau2 - r.t2
    qu = r.q * cc.hx.q / cc.hx.q_total
    return {
        "lmtd": _cell(r.lmtd, 1, "°C", "Среднелогарифмический температурный напор",
                      "Δtср = (Δtб − Δtм) / ln(Δtб / Δtм)",
                      f"Δtср = ({f(a, 1)} − {f(b, 1)}) / ln({f(a, 1)} / {f(b, 1)}) = {f(r.lmtd, 2)} °C",
                      [("Δtб", f"{f(a, 1)} °C", "расчёт"), ("Δtм", f"{f(b, 1)} °C", "расчёт")]),
        "f": _cell(r.f_est, 1, "м²", "Площадь теплообменника (оценка)", "F = Qед / (k · Δtср) · (1 + z)",
                   f"F = {f(qu * 1000, 0)} / ({f(s.hx_k, 0)} · {f(r.lmtd, 2)}) · "
                   f"(1 + {f(s.hx_reserve_pct / 100, 2)}) = {f(r.f_est, 2)} м²",
                   [("k", f"{f(s.hx_k, 0)} Вт/(м²·К)", "настройка"), ("z", f"{f(s.hx_reserve_pct, 0)} %", "настройка")],
                   "Окончательная площадь — по расчёту производителя (опросный лист)."),
    }


def _valve(h: Hydro, cc: CircCalc, r: Regime, rid: str) -> dict[str, dict]:
    """Клапан подобран в Р1; в другом режиме — тот же Kvs, а потери остального участка — при расходе режима."""
    v, s, cid = cc.valve, h.s, cc.c.id
    q = m3h(r.g_net, r.tau1)
    dp = 100 * (q / v.kvs) ** 2
    k = (r.g_net / cc.regimes["P1"].g_net) ** 2 if cc.regimes["P1"].g_net else 0.0
    own = (s.dp_hx_kpa if cc.hx else cc.c.dp_system_kpa or 0.0) * k
    itp = h.itp(cid, rid) if rid in h.losses.get(cid, {}) else h.itp(cid) * k
    st1 = h.stage1_dp(rid)
    rest = own + itp + st1
    auth = dp / (dp + rest) if dp + rest else 0.0
    bad = rid == "P1" and auth < s.auth_min - 1e-9
    name = "ΔpТО" if cc.hx else "Δpсист"
    picked = v.src == "pick"
    return {
        "kvs": _cell(v.kvs, 1, "м³/ч", "Kvs регулирующего клапана (подбор в Р1)",
                     "Kv ≤ Q / √(Δp/100), Q = G/ρ; Δp ≥ max(Δpкл.мин, a/(1 − a) · Δpпрочие); Kvs — ближайший "
                     "меньший из ряда. В других режимах — тот же Kvs",
                     f"Kv ≤ {f(v.kv, 2)} → Kvs {f(v.kvs, 1)}{' (принят в подборе)' if picked else ''}; в режиме "
                     f"Q = {f(q, 2)} м³/ч, Δp = 100 · (Q/Kvs)² = {f(dp, 1)} кПа",
                     [("Потери на клапане, не менее", f"{f(s.dp_valve_kpa, 0)} кПа", "настройка"),
                      ("Авторитет, не менее", f(s.auth_min, 2), "настройка")]),
        "auth": _cell(auth, 2, "", "Авторитет регулирующего клапана",
                      f"a = Δpкл / (Δpкл + {name} + ΔpИТП{' + ΔpI ст.' if st1 else ''})",
                      f"a = {f(dp, 1)} / ({f(dp, 1)} + {f(own, 1)} + {f(itp, 1)}{f' + {f(st1, 1)}' if st1 else ''}) = "
                      f"{f(auth, 2)}",
                      [(name, f"{f(own, 1)} кПа", "настройка" if cc.hx else "ОВ"),
                       ("ΔpИТП", f"{f(itp, 1)} кПа", _itp_src(h, cid, "net")),
                       *([("I ступень ГВС на обратной воде", f"{f(st1, 1)} кПа", "расчёт")] if st1 else [])],
                      f"Меньше {f(s.auth_min, 2)}: уменьшите Kvs или увеличьте потери на клапане." if bad
                      else "" if rid == "P1" else "Требование к авторитету — для расчётного режима Р1.", bad),
    }


def _pump(h: Hydro, cc: CircCalc) -> dict[str, dict]:
    c, s = cc.c, h.s
    if c.connection == "direct":
        return {}
    dp = ("Сопротивление системы", f"{f(c.dp_system_kpa)} кПа", "ОВ")
    if not cc.hx:
        return {"h": _cell(cc.head, 1, "м", "Напор насоса смешения",
                           f"H = Δpсист / 9,81 + {f(MIX_HEAD, 0)} м (СП 510.1325800, п. 8.3.4)",
                           f"H = {f(c.dp_system_kpa)} / {f(G_ACC, 2)} + {f(MIX_HEAD, 0)} = {f(cc.head, 2)} м", [dp])}
    itp = h.itp(c.id, "sec")
    return {"h": _cell(cc.head, 1, "м", "Напор циркуляционного насоса",
                       "H = (Δpсист + ΔpТО + ΔpИТП) / 9,81 · (1 + запас)",
                       f"H = ({f(c.dp_system_kpa)} + {f(s.dp_hx_kpa)} + {f(itp, 1)}) / {f(G_ACC, 2)} · "
                       f"(1 + {f(s.pump_margin_pct / 100, 2)}) = {f(cc.head, 2)} м",
                       [dp, ("ΔpТО", f"{f(s.dp_hx_kpa)} кПа", "настройка"),
                        ("ΔpИТП", f"{f(itp, 1)} кПа", _itp_src(h, c.id, "sec"))])}


def table(h: Hydro) -> dict[str, Any]:
    """Всё расчётное для шагов «Контуры», «ГВС» и «Расчёт»."""
    regimes: dict[str, dict] = {"P1": {}, "P2": {}}
    circuits = {}
    for cid, cc in h.circ.items():
        for rid, r in cc.regimes.items():
            regimes[rid][cid] = {"con": cc.c.connection, "tau1": r.tau1, "t2": r.t2, **_heat(h, cc, r),
                                 **_exchanger(h, cc, r), **_valve(h, cc, r, rid), **_pump(h, cc)}
        c = cc.c
        g = K_FLOW * c.q_kw / (c.t_supply - c.t_return)
        dn = dn_for(g, h.s.v_max, c.t_supply)
        circuits[cid] = {"g": round(g, 4), "dn": dn, "v": round(velocity(g, dn, c.t_supply), 4) if dn else None}
    zones = {z.id: {"g": round(z.g_hot, 4), "circ": round(z.g_circ, 4) if z.g_circ else None,
                    "vol": round(m3h(z.g_hot, h.m.gvs.t_cold_winter), 4) if h.m.gvs else None}
             for z in h.zones.values()}
    return {"regimes": regimes, "circuits": circuits, "zones": zones, "tau1": h.net_design()[0],
            "dt_circ": DT_CIRC}
