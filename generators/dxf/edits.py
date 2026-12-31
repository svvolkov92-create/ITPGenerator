"""Ручная правка арматуры на схеме: убрать элемент шаблона или добавить новый до или после него.

Правка хранится в проекте (model.SchemeEdit) и применяется к описанию модуля до сборки, поэтому добавленный
элемент получает позицию, DN, строку спецификации и потери так же, как элемент шаблона. Место записывается как
«C1/ps/1/2:ps_filter» — модуль, трубопровод, участок, номер элемента и его роль; у насосных групп номер вида 1.3.
По роли место находится и после правки шаблона мастерской.
"""
from __future__ import annotations

import copy
from collections.abc import Callable, Iterator
from typing import Any

from .model import SchemeEdit

# что можно добавить: вид → название и элемент описания модуля
ADD: dict[str, tuple[str, dict]] = {
    "ball": ("Кран шаровой", {"block": "ITP_KRAN_SHAR"}),
    "butterfly": ("Затвор дисковый", {"block": "ITP_ZATVOR"}),
    "balance": ("Клапан балансировочный", {"block": "ITP_KLAPAN_BAL"}),
    "check": ("Клапан обратный", {"block": "ITP_KLAPAN_OBR"}),
    "filter": ("Фильтр сетчатый", {"block": "ITP_FILTR"}),
    "mano": ("Манометр", {"tap": {"block": "ITP_MANOMETR"}}),
    "thermo": ("Термометр", {"tap": {"block": "ITP_TERMOMETR"}}),
    "drain": ("Спускник", {"tap": {"block": "ITP_SPUSKNIK", "side": "D"}}),
    "vent": ("Воздухоотводчик", {"tap": {"block": "ITP_VOZDUHOOTV"}}),
}
REMOVABLE = {"ITP_KRAN_SHAR", "ITP_FILTR", "ITP_GRYAZEVIK", "ITP_VSTAVKA", "ITP_MANOMETR", "ITP_TERMOMETR",
             "ITP_SPUSKNIK", "ITP_VOZDUHOOTV"}
ROOM = 18.0                      # мм: на столько длиннее участок схемы на каждый добавленный элемент
STRETCH = (0.0, 20.0, 40.0, 60.0)     # отступ до теплообменника: длиннее — на обратном трубопроводе больше места


def keep_reason(block: str) -> str:
    """Почему элемент нельзя убрать; пусто — можно."""
    if block in REMOVABLE:
        return ""
    if block == "ITP_KLAPAN_OBR":
        return "Без обратного клапана вода пойдёт в обход насоса или в обратную сторону"
    if block == "ITP_ZADVIZHKA":
        return "Отключающая арматура ввода"
    return "Элемент участвует в расчёте: меняется в исходных данных или решениях"


def _role(item: dict) -> str:
    x = item.get("tap", item)
    return str(x.get("role") or x.get("node") or x.get("block") or "")


def _items(mdef: dict) -> Iterator[tuple[str, dict, dict, list, int, list | None, int]]:
    """Элементы модуля: место, трубопровод, участок, список с номером и, для насосных групп, внешний список."""
    for step in mdef["steps"]:
        run = step.get("run")
        for n, leg in enumerate(run["legs"] if run else []):
            for i, item in enumerate(leg.get("items", [])):
                at = f"{run['id']}/{n}/{i}"
                if "parallel" in item:
                    for k, inner in enumerate(item["parallel"]["items"]):
                        yield f"{at}.{k}:{_role(inner)}", run, leg, item["parallel"]["items"], k, leg["items"], i
                else:
                    yield f"{at}:{_role(item)}", run, leg, leg["items"], i, None, i


def _mark(item: dict, **meta: str) -> None:
    item.get("tap", item)["_edit"] = meta


def tagged(mdef: dict, inst: str) -> dict:
    """Копия описания модуля: каждый элемент знает своё место — по нему его выбирают на экране."""
    out = copy.deepcopy(mdef)
    for at, _, _, items, i, _, _ in list(_items(out)):
        _mark(items[i], slot=f"{inst}/{at}")
    return out


def _find(mdef: dict, at: str) -> tuple | None:
    """Элемент по месту; если шаблон изменился — ближайший с той же ролью на том же трубопроводе."""
    all_ = [(x[3][x[4]].get("tap", x[3][x[4]]).get("_edit", {}).get("slot", ""), x) for x in _items(mdef)]
    exact = next((x for slot, x in all_ if slot == at), None)
    if exact:
        return exact
    place, _, role = at.partition(":")
    head = "/".join(place.split("/")[:2])
    near = [x for slot, x in all_ if role and slot.startswith(f"{head}/") and slot.endswith(f":{role}")]
    return near[0] if len(near) == 1 else None


def _apply(mdef: dict, e: SchemeEdit) -> str:
    """Одна правка на месте; возвращает причину отказа или пустую строку."""
    spot = _find(mdef, e.at)
    if spot is None:
        return "место не найдено: состав схемы изменился"
    _, run, leg, items, i, outer, k = spot
    if e.op == "del":
        reason = keep_reason(items[i].get("tap", items[i]).get("block", ""))
        if not reason:
            del items[i]
        return reason
    new = copy.deepcopy(ADD[e.kind][1])
    new.get("tap", new)["role"] = e.id
    _mark(new, add=e.id)
    if "tap" in new and outer is not None:              # отвод внутри насосной группы не построить — рядом с ней
        items, i = outer, k
    later = (e.side == "after") == (run.get("flow", "forward") == "forward")
    items.insert(i + later, new)
    if isinstance(leg.get("len"), (int, float)):
        leg["len"] += ROOM
    return ""


def assemble(mdef: dict, inst: str, all_edits: list[SchemeEdit], build: Callable[[dict, float], Any],
             error: type[Exception]) -> tuple[Any, dict[int, str]]:
    """Собрать модуль с правками. build(описание, добавка к отступу) → построитель или error, если элементам не
    хватило места. Правка, с которой модуль не собирается, пропускается с причиной; остальные остаются."""
    base = tagged(mdef, inst)
    mine = [(n, e) for n, e in enumerate(all_edits) if e.at.partition("/")[0] == inst]
    done: dict[int, str] = {}

    def attempt(edits: list[tuple[int, SchemeEdit]]) -> Any:
        d = copy.deepcopy(base)
        for n, e in edits:
            done[n] = _apply(d, e)
        last: Exception | None = None
        for extra in STRETCH if edits else STRETCH[:1]:
            try:
                return build(_stretched(d, extra), extra)
            except error as exc:
                last = exc
        assert last is not None
        raise last
    try:
        return attempt(mine), done
    except error:
        if not mine:
            raise
    good: list[tuple[int, SchemeEdit]] = []
    built = attempt([])
    for x in mine:
        try:
            built = attempt([*good, x])
            good.append(x)
        except error:
            done[x[0]] = "не помещается на этом участке схемы"
    return built, {n: done[n] for n, _ in mine}


def _stretched(mdef: dict, extra: float) -> dict:
    if not extra:
        return mdef
    out = copy.deepcopy(mdef)
    for step in out["steps"]:
        for leg in step.get("run", {}).get("legs", []):
            if isinstance(leg.get("tail"), (int, float)):
                leg["tail"] += extra
    return out


def text(e: SchemeEdit, titles: dict[str, str]) -> str:
    """«C1: убран кран шаровой», «ввод: добавлен манометр»."""
    inst, _, rest = e.at.partition("/")
    where = {"INLET": "ввод", "MU": "подпитка", "GVS": "ГВС", "GVS2": "ГВС, 2-я зона"}.get(inst, inst)
    pipe = titles.get(e.at) or rest.partition(":")[2]
    if e.op == "del":
        return f"{where}: убрано — {pipe}"
    return f"{where}: добавлено — {ADD[e.kind][0].lower()} {'после' if e.side == 'after' else 'до'}: {pipe}"


def titles(mdef: dict, inst: str, name: Callable[[str], str]) -> dict[str, str]:
    """Место → название элемента шаблона: убранного на схеме уже нет, а назвать его надо."""
    out = {}
    for at, _, _, items, i, _, _ in _items(mdef):
        block = items[i].get("tap", items[i]).get("block")
        if isinstance(block, str) and not block.startswith("$"):
            title = name(block)
            out[f"{inst}/{at}"] = title[:1].lower() + title[1:]
    return out
