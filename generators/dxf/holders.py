"""Опоры и подвесы трубопроводов в документах: строки спецификации, таблицы задания АР/КР, знаки на плане.

Места, вид и нагрузки — из сцены помещения (armature.py, scene3d.py); типы креплений — без марок: их выбирает
проектировщик по каталогу изготовителя.
"""
from __future__ import annotations

from typing import Any

from .calcparams import G_ACC, f
from .spec import SpecRow

SECTION = "Опоры и крепления"
KINDS = {"hang": ("Подвеска трубопровода", "тяга с креплением к перекрытию"),
         "yoke": ("Подвеска трубопровода", "траверса на двух тягах с креплением к перекрытию"),
         "wall": ("Кронштейн настенный под трубопровод", "полка с подкосом"),
         "floor": ("Стойка опорная под трубопровод", "плита с анкерами к полу")}
SHORT = {"hang": "подвес на тяге", "yoke": "подвес на двух тягах", "wall": "кронштейн", "floor": "стойка"}
WALLS = {"W": "левая", "S": "нижняя", "E": "правая", "N": "верхняя"}


def reach(s: dict, room: Any) -> tuple[str, float]:
    """Куда крепится опора и на каком расстоянии, м: перекрытие, стена, пол."""
    x, y, z = s["at"]
    r = s["od"] / 2000
    if s["kind"] in ("hang", "yoke"):
        return "top", max(0.0, room.h - z - r)
    if s["kind"] == "floor":
        return "floor", max(0.0, z - r)
    gaps = {"W": x, "S": y, "E": room.l - x, "N": room.b - y}
    wall = min(gaps, key=lambda k: gaps[k])
    return wall, gaps[wall]


def _groups(supports: list[dict]) -> list[tuple[str, int, list[dict]]]:
    keys = sorted({(list(KINDS).index(s["kind"]), s["dn"], s["pipe"]) for s in supports})
    return [(list(KINDS)[k], dn, [s for s in supports if (s["kind"], s["dn"], s["pipe"]) == (list(KINDS)[k], dn, od)])
            for k, dn, od in keys]


def spec_rows(scene: dict | None, room: Any, pos: int) -> list[SpecRow]:
    """Крепления по видам и диаметрам; в примечании — наибольший вылет и нагрузка, по ним выбирают изделие."""
    out = []
    for n, (kind, dn, L) in enumerate(_groups(scene["supports"] if scene else []), pos + 1):
        name, how = KINDS[kind]
        size = max(reach(s, room)[1] for s in L)
        word = {"hang": "тяга", "yoke": "тяги", "wall": "вылет", "floor": "высота"}[kind]
        tube = f(L[0]["pipe"], 1)
        out.append(SpecRow(n, SECTION, f"{name} DN {dn}: хомут с резиновым вкладышем для трубы {tube} мм, {how}",
                           "", "", "", "компл.", len(L), "",
                           f"{word} до {f(size, 2)} м, нагрузка до {f(max(s['load'] for s in L), 0)} кг",
                           summary=", ".join(dict.fromkeys(s["code"] for s in L))))
    return out


def _kn(kg: float) -> float:
    return kg * G_ACC / 1000


def by_structure(supports: list[dict], room: Any) -> list[tuple[str, list[str]]]:
    """Нагрузки по конструкциям: перекрытие, каждая стена, пол."""
    rows = []
    for k, name in (("top", "Перекрытие"), *((w, f"Стена {t}") for w, t in WALLS.items()), ("floor", "Пол")):
        L = [s for s in supports if reach(s, room)[0] == k]
        if L:
            total = sum(s["load"] for s in L)
            rows.append((f"hold.{k}", [name, str(len(L)), f(_kn(max(s["load"] for s in L)), 2), f(_kn(total), 2),
                                       f(_kn(total) / (room.l * room.b), 2) if k in ("top", "floor") else "—"]))
    return rows


def points(supports: list[dict], room: Any) -> list[tuple[str, list[str]]]:
    """Места крепления: координаты от левого нижнего угла помещения."""
    order = sorted(supports, key=lambda s: (["top", "W", "S", "E", "N", "floor"].index(reach(s, room)[0]), s["at"]))
    out = []
    for n, s in enumerate(order, 1):
        where = reach(s, room)[0]
        x, y, z = s["at"]
        out.append((f"point.{n}", [str(n), {"top": "перекрытие", "floor": "пол"}.get(where) or f"стена {WALLS[where]}",
                                   SHORT[s["kind"]] + (" *" if s["tight"] else ""), f"{s['code']} DN {s['dn']}",
                                   f(x, 2), f(y, 2), f(z, 2), f(_kn(s["load"]), 2)]))
    return out
