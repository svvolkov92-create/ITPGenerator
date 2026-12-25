"""Варианты решения для невыполненных проверок гидравлики.

Вариант — правка исходных данных (patch) или то, что нужно запросить у смежника или ТСО (go — куда внести ответ).
Числа здесь — оценка; программа тут же пересобирает схему с правкой (try_patch) и показывает, ушло ли замечание.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from .calcparams import G_ACC, KVS_SERIES, MPA_PER_M, PIPE_ID, Hydro, f, m3h, num, round_up, velocity
from .piping import Pipe, Piping

if TYPE_CHECKING:
    from .pressures import State, Way

HX_DP_MIN = 8.0                # меньше, кПа, допуск теплообменнику не предлагаем: аппарат станет велик (допущение)
AUTH_POOR = 0.2                # авторитет, ниже которого клапан почти не регулирует (допущение)
PN_SERIES = (16.0, 25.0, 40.0)
MAX_RUNS = 6                   # участков в одном варианте


@dataclass
class Fix:
    title: str
    text: str
    patch: dict[str, Any] = field(default_factory=dict)     # equipment, clear, calc, tech_conditions, pipe_dn
    go: str = ""                                            # поле исходных данных или шаг программы


@dataclass
class Check:
    level: str                 # e — ошибка, w — внимание, o — выполнено
    title: str
    text: str
    id: str                    # не меняется при пересчёте: по нему видно, ушло ли замечание
    fixes: list[Fix] = field(default_factory=list)


# ---------------------------------------------------------------------- DN участков
def _bigger(dn: int) -> int | None:
    return next((d for d in sorted(PIPE_ID) if d > dn), None)


def _dn_patch(pipes: list[tuple[Pipe, int]], h: Hydro) -> tuple[dict[str, Any], str]:
    """Новый DN участков; арматура с заданным DN без марки — вместе с трубой, с маркой — остаётся, о ней сказано."""
    eq: dict[str, dict[str, str]] = {}
    stay: list[str] = []
    for p, dn in pipes:
        for e in p.els:
            own = h.m.equipment.get(e.key or "", {})
            if e.kind != "el" or not e.key or not own.get("DN") or (num(own["DN"]) or 0) >= dn:
                continue
            if own.get("MARKA"):
                stay.append(f"{e.name} {own['MARKA']} DN {own['DN']}")
            else:
                eq[e.key] = {"DN": str(dn)}
    patch: dict[str, Any] = {"pipe_dn": {p.key: dn for p, dn in pipes}}
    if eq:
        patch["equipment"] = eq
    return patch, (" Останется подобранная арматура меньшего DN: " + ", ".join(dict.fromkeys(stay)) + "."
                   if stay else "")


def _names(pipes: list[tuple[Pipe, int]]) -> str:
    return "; ".join(f"{p.run.code} {p.run.start} → {p.run.end}: DN {p.dn} → {dn}" for p, dn in pipes)


# ---------------------------------------------------------------------- решения по проверкам
def shortage(pipes: Piping, h: Hydro, st: State, w: Way) -> list[Fix]:
    """Ветви не хватает напора: клапан, трубы, теплообменник или давление на вводе."""
    out: list[Fix] = []
    avail, lack = (st.p1 - st.p2) * 1000, w.rest + w.open - (st.p1 - st.p2) * 1000 + st.rdd
    valve = h.circ[w.module].valve if w.module in h.circ else h.zones[w.module].valve
    key = f"{w.module}.reg_valve"
    left, kv_fix = avail - w.rest, None
    if valve and left > 3:
        q = m3h(w.g, w.t1)
        kvs = next((k for k in KVS_SERIES if k > valve.kvs and 100 * (q / k) ** 2 <= left), None)
        if kvs:
            dp = 100 * (q / kvs) ** 2
            auth = dp / (dp + w.rest)
            was = h.m.equipment.get(key, {}).get("MARKA")
            poor = auth < AUTH_POOR
            kv_fix = (Fix(f"Клапан Kvs {f(kvs, 1)} вместо {f(valve.kvs, 1)}" + (" — крайний вариант" if poor else ""),
                           f"Перепад на открытом клапане {f(dp, 0)} кПа вместо {f(w.open, 0)}, авторитет около "
                           f"{f(auth, 2)}" + (" — клапан почти не будет регулировать" if poor else
                                              f" — ниже {f(h.s.auth_min, 2)}, регулирование грубее"
                                              if auth < h.s.auth_min else "")
                           + (f". Подобранный {was} будет снят — выберите модель на шаге «Подбор»" if was
                              else "") + ".",
                           {"equipment": {key: {"KVS": f"{kvs:g}".replace(".", ",")}}, "clear": [key]}), poor)
    wide = _widen(pipes, w, st.regime, lack)
    if wide:
        patch, stay = _dn_patch(wide, h)
        out.append(Fix("Увеличить DN участков с наибольшими потерями", f"{_names(wide)}.{stay}", patch))
    units = sum(q.dp for q in w.points if q.kind == "hx")
    if units > lack:
        dp_new = math.floor(h.s.dp_hx_kpa * (1 - lack / units))
        if dp_new >= HX_DP_MIN:
            out.append(Fix(f"Заказать теплообменники с потерями не более {dp_new} кПа",
                           f"Сейчас допуск {f(h.s.dp_hx_kpa, 0)} кПа на аппарат. Требование попадёт в опросные "
                           "листы: аппараты станут больше.", {"calc": {"dp_hx_kpa": float(dp_new)}}))
    out.append(Fix(f"Запросить у ТСО напор на вводе не меньше {f(round_up(w.rest + w.open, 5), 0)} кПа",
                   f"Сейчас P1 − P2 = {f(avail, 0)} кПа. Ответ внесите в условия подключения.", go="tu.p1"))
    if kv_fix:                                              # плохой клапан — в конец списка, хороший — в начало
        out.insert(len(out) if kv_fix[1] else 0, kv_fix[0])
    return out


WIDEN_SPARE = 1.3                 # запас: у счётчика и клапана переходы на бо́льшую трубу теряют больше прежних


def _widen(pipes: Piping, w: Way, regime: str, lack: float) -> list[tuple[Pipe, int]]:
    """Участки пути, где следующий DN даёт наибольший выигрыш, пока его не хватит. Потери ~ 1/d⁴·⁵…⁵."""
    gains = []
    for rid in dict.fromkeys(q.run for q in w.points if q.run >= 0):
        p = pipes.by_run(rid)
        dn = _bigger(p.dn) if p and p.dn else None
        if not p or not dn or not p.dn:
            continue
        lost = sum(s.dp for s in p.steps(regime) if s.kind in ("pipe", "el") and s.dn == p.dn)
        gains.append((lost * (1 - (PIPE_ID[p.dn] / PIPE_ID[dn]) ** 4.5), p, dn))
    gains.sort(key=lambda x: -x[0])
    out, total = [], 0.0
    for g, p, dn in gains[:MAX_RUNS]:
        out.append((p, dn))
        total += g
        if total >= lack * WIDEN_SPARE:
            return out
    return []


def speed(h: Hydro, fast: list[tuple[float, Pipe, str]]) -> list[Fix]:
    wide = []
    for _, p, r in fast:
        g, t = p.flows[r]
        dn = next((d for d in sorted(PIPE_ID) if d > (p.dn or 0) and velocity(g, d, t) <= h.s.v_max), None)
        if dn:
            wide.append((p, dn))
    if not wide:
        return []
    patch, stay = _dn_patch(wide, h)
    out = [Fix("Увеличить DN этих участков", f"{_names(wide)}.{stay}", patch)]
    if stay:
        out.append(Fix("Заменить подобранную арматуру", "DN участка задаёт она: выберите модели большего DN на шаге "
                       "«Подбор».", go="pick"))
    return out


def boiling(h: Hydro, low: float, need: float) -> list[Fix]:
    """low — наименьшее давление, need — требуемое, кПа."""
    out = []
    tc = h.m.tech_conditions
    if tc.rdd and tc.rdd_place == "supply":
        out.append(Fix("Перенести РДД на обратный трубопровод",
                       "Регулятор на обратном держит в ИТП давление подающей линии.",
                       {"tech_conditions": {"rdd_place": "return"}}))
    p1 = (h.p1_min or h.p1 or 0) + (need - low) / 1000
    out.append(Fix(f"Запросить у ТСО P1 не ниже {f(round_up(p1, 0.01), 2)} МПа",
                   f"Не хватает {f((need - low) / 1000, 2)} МПа. Ответ внесите в условия подключения.", go="tu.p1"))
    return out


def pressure_class(pipes: Piping, h: Hydro, top: float) -> list[Fix]:
    pn = next((x for x in PN_SERIES if x >= top * 10 - 1e-6), None)
    if pn is None:
        return []
    weak = {i.meta["key"]: h.m.equipment.get(i.meta["key"], {}).get("MARKA", "")
            for p in pipes.pipes if p.run.code in ("Т1", "Т2") for i in p.run.inserts
            if i.meta.get("key") and (num(i.attrs.get("PN")) or pn) < pn}
    named = [m for m in dict.fromkeys(weak.values()) if m]
    return [Fix(f"Арматура сети — PN {f(pn, 0)}",
                f"Элементов: {len(weak)}." + (f" Проверьте, выпускаются ли на это давление: {', '.join(named)}."
                                              if named else ""),
                {"equipment": {k: {"PN": f(pn, 0)} for k in weak}})]


def relief(h: Hydro, c: str, hi: float) -> list[Fix]:
    """Предохранительный клапан контура сработает в рабочем режиме. hi — наибольшее давление, МПа."""
    cc = h.circ[c]
    need, allow = round_up(hi + 0.05, 0.05), cc.c.p_allow_mpa
    head = (cc.head or 0) * MPA_PER_M                       # после насоса давление выше на его напор
    at = f"circuits.{next(i for i, x in enumerate(h.m.circuits) if x.id == c)}"
    out = []
    if allow is None or need + head <= allow + 1e-9:
        out.append(Fix(f"Настроить клапан на {f(need, 2)} МПа",
                       "Убедитесь, что система отопления и бак выдержат это давление.",
                       {"equipment": {f"{c}.safety_valve": {"PSET": f"{f(need, 2)} МПа"}}}))
    else:
        out.append(Fix(f"Оборудование системы на давление не ниже {f(round_up(need + head, 0.05), 2)} МПа",
                       f"Сейчас допустимо {f(allow, 2)} МПа. Согласуйте с разделом ОВ и внесите новое значение.",
                       go=f"{at}.pa"))
    out.append(Fix("Уменьшить сопротивление системы отопления",
                   f"Нужно снизить давление на {f(hi + 0.05 - (cc.pset or 0), 2)} МПа — это напор насоса. "
                   "Согласуйте с разделом ОВ.", go=f"{at}.dp"))
    return out


def cold_water(pipes: Piping, h: Hydro, zone: str, w: Way, have: float) -> list[Fix]:
    """Зоне ГВС не хватает напора холодной воды. have — напор после ИТП, м."""
    z = h.zones[zone]
    lack = ((z.h_required or 0) - have) * G_ACC
    out = []
    units = sum(q.dp for q in w.points if q.kind == "hx")
    if units > lack:
        dp_new = math.floor(h.s.dp_hx_kpa * (1 - lack / units))
        if dp_new >= HX_DP_MIN:
            out.append(Fix(f"Заказать теплообменники с потерями не более {dp_new} кПа",
                           f"Сейчас допуск {f(h.s.dp_hx_kpa, 0)} кПа на аппарат. Требование попадёт в опросные листы.",
                           {"calc": {"dp_hx_kpa": float(dp_new)}}))
    wide = _widen(pipes, w, "P2", lack)
    if wide:
        patch, stay = _dn_patch(wide, h)
        out.append(Fix("Увеличить DN участков с наибольшими потерями", f"{_names(wide)}.{stay}", patch))
    if z.booster == "external":
        out.append(Fix(f"Запросить давление от насосной на {f(lack / 1000, 2)} МПа выше",
                       "Ответ раздела ВК внесите в данные 2-й зоны.", go="gvs.z2.extP"))
    else:
        cold = h.m.gvs.h_cold_m if h.m.gvs else None
        out.append(Fix(f"Напор ХВС на вводе не меньше {f(round_up((cold or 0) + lack / G_ACC, 1), 0)} м",
                       f"Сейчас {f(cold, 0)} м. Нужны повысительные насосы ХВС здания — задание разделу ВК.",
                       go="gvs.hcw"))
        if len(h.zones) == 1:
            out.append(Fix("Разделить ГВС на две зоны", "Верхней зоне напор создадут повысительные насосы в ИТП, "
                           "нижней хватит напора водопровода.", go="gvs"))
    return out


# ---------------------------------------------------------------------- проверка варианта
def patched(model: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    """Исходные данные с правкой; сама модель не меняется."""
    out = {**model, "equipment": {k: dict(v) for k, v in (model.get("equipment") or {}).items()}}
    for k in patch.get("clear", []):
        out["equipment"].pop(k, None)
    for k, v in patch.get("equipment", {}).items():
        out["equipment"].setdefault(k, {}).update(v)
    for part in ("calc", "tech_conditions", "pipe_dn"):
        if patch.get(part):
            out[part] = {**(model.get(part) or {}), **patch[part]}
    return out


def verdict(cid: str, before: Any, after: Any) -> dict[str, Any]:
    """Что изменилось после правки: ушло ли замечание, нет ли новых, как сдвинулись Kvs, РДД и напоры."""
    level = {c.id: c.level for c in before.press.checks}
    now = next((c for c in after.press.checks if c.id == cid), None)
    new = [c.title for c in after.press.checks if c.level != "o" and level.get(c.id, "o") == "o"]
    a, b = before.hydro, after.hydro
    facts: list[str] = []

    def diff(name: str, x: float | None, y: float | None, n: int, unit: str = "") -> None:
        if x is not None and y is not None and f(x, n) != f(y, n):
            facts.append(f"{name}: {f(x, n)} → {f(y, n)}{unit}")
    if a.m.tech_conditions.rdd:
        diff("уставка РДД", a.rdd_set, b.rdd_set, 0, " кПа")
    for k in a.circ:
        diff(f"Kvs {k}", a.circ[k].valve.kvs, b.circ[k].valve.kvs, 1)
        diff(f"авторитет {k}", a.circ[k].valve.auth, b.circ[k].valve.auth, 2)
        diff(f"напор насоса {k}", a.circ[k].head, b.circ[k].head, 1, " м")
    for k, z in a.zones.items():
        zb = b.zones[k]
        if z.valve and zb.valve:
            diff(f"Kvs {z.name}", z.valve.kvs, zb.valve.kvs, 1)
            diff(f"авторитет {z.name}", z.valve.auth, zb.valve.auth, 2)
    return {"solved": now is None or now.level == "o", "left": now.text if now and now.level != "o" else "",
            "new": new, "facts": facts}
