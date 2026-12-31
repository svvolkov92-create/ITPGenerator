"""Подбор оборудования: поля, которые инженер вводит вручную (шаг «Подбор»), и загрузка заполненных
опросных листов обратно в проект со сверкой с расчётом.

Значения ложатся в model.equipment по ключам «экземпляр.роль» всех элементов позиции. Здесь ничего не
пишется в модель: команда возвращает предложения «было → станет» и замечания, а применяет их инженер.
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .calcparams import f, num
from .elementcalc import ASK, ElementCalc
from .questionnaire import CODE_COL, META_FORMAT, META_SHEET

# код → (параметр, единица). Единица у PSET и DP_SET входит в значение, как у атрибутов блока.
FIELDS: dict[str, tuple[str, str]] = {
    "MARKA": ("Тип, марка", ""), "ZAVOD": ("Изготовитель", ""), "MASSA": ("Масса", "кг"),
    "PRIM": ("Примечание", ""), "INFO": ("Сведения производителя", ""),
    "F": ("Площадь F", "м²"), "G": ("Подача Q", "м³/ч"), "H": ("Напор H", "м"), "N": ("Мощность N", "кВт"),
    "KVS": ("Kvs", "м³/ч"), "DN": ("Условный проход DN", ""), "DP_SET": ("Уставка перепада", "кПа"),
    "PSET": ("Давление настройки", "МПа"), "V": ("Объём", "л"), "DIAP": ("Диапазон шкалы", ""),
    "DP_HX": ("Потери давления, греющая сторона", "кПа"), "P0": ("Давление предварительной настройки", "МПа"),
    "PMAX": ("Наибольшее рабочее давление", "МПа"), "DP_RANGE": ("Диапазон настройки перепада", "кПа"),
    "GMAX": ("Наибольший расход расходомера", "м³/ч"),
    "QH": ("Характеристика Q:H (0:12; 10:11,5; …)", "м³/ч:м"), "Z": ("Коэффициент кавитации z", ""),
    "ALFA": ("Коэффициент расхода α (паспорт)", ""), "DSEAT": ("Диаметр седла", "мм"),
    "GAB": ("Габариты L×B×H", "мм"),
}
BY_KIND = {"hx": ["F"], "pump": ["G", "H", "N", "QH"], "valve": ["KVS", "DN", "Z"],
           "rdd": ["KVS", "DN", "DP_SET", "Z"],
           "tank": ["V"], "upd": ["V", "N"], "safety": ["DN", "PSET", "ALFA", "DSEAT"]}
DECIMALS = {"F": 1, "G": 2, "H": 1, "N": 2, "KVS": 2, "DN": 0, "V": 0, "MASSA": 1, "P0": 2, "PMAX": 2,
            "DP_HX": 0, "GMAX": 2, "PSET": 2, "DP_SET": 0, "Z": 2, "ALFA": 2, "DSEAT": 1}
TEXT = {"MARKA", "ZAVOD", "PRIM", "INFO", "DIAP", "DP_RANGE", "QH", "GAB"}
# формулировки опросных листов до 0.7.0 (без кодов полей)
LEGACY = {"Подача и напор в рабочей точке": "G+H",
          "Потери давления фактические, греющая / нагреваемая сторона, кПа": "DP_HX",
          "Условный проход входа / выхода DN": "DN", "Условный проход патрубков DN": "INFO"}


def edit_codes(kind: str, attrs: set[str]) -> list[str]:
    """Поля позиции на шаге «Подбор»: марка, изготовитель, параметры по типу, масса, примечание."""
    codes = ["MARKA", "ZAVOD", *BY_KIND.get(kind, [])]
    if "DIAP" in attrs:
        codes.append("DIAP")
    if kind == "generic" and "DN" in attrs:
        codes += ["DN", "KVS"]
    if kind in ("hx", "pump", "tank", "upd", "auto"):           # габариты — для плана помещения
        codes.append("GAB")
    return [*codes, "MASSA", "PRIM"]


def calc_hint(code: str, ec: ElementCalc | None) -> str:
    """Расчётное значение поля — подсказка в пустой ячейке и «было» при сверке."""
    if ec is None:
        return ""
    if code in ec.fill:
        return ec.fill[code]
    if code in ec.need and code in DECIMALS:
        return f(ec.need[code], DECIMALS[code])
    return ""


# ---------------------------------------------------------------------- значения
def _pressure_mpa(text: str) -> float | None:
    """Давление в МПа из ответа производителя: «6 бар», «0,6 МПа», «6 кгс/см²», «600 кПа»."""
    x = num(text)
    if x is None:
        return None
    t = text.lower()
    if "бар" in t or "bar" in t:
        return x / 10
    if "кгс" in t or "атм" in t:
        return x * 0.0980665
    if "кпа" in t or "kpa" in t:
        return x / 1000
    return x


def _dp_kpa(text: str) -> float | None:
    x = num(text)
    if x is None:
        return None
    t = text.lower()
    if "мпа" in t or "mpa" in t:
        return x * 1000
    if "бар" in t or "bar" in t:
        return x * 100
    if re.search(r"\bм\b|м\s*вод|mwc", t):
        return x * 9.81
    return x


def normalize(code: str, raw: Any) -> tuple[str, str]:
    """Значение поля в виде, как его хранит проект. Возвращает (значение, ошибка)."""
    if raw is None:
        return "", ""
    text = (f(raw, 4) if isinstance(raw, float) else str(raw)).strip()
    if not text:
        return "", ""
    if code in TEXT:
        return text, ""
    if code in ("PSET", "P0", "PMAX"):
        x = _pressure_mpa(text)
    elif code in ("DP_SET", "DP_HX"):
        x = _dp_kpa(text)
    else:
        x = num(text)
    if x is None or x <= 0:
        return "", f"«{text}» — не число"
    d = DECIMALS.get(code, 2)
    value = f(x, d)
    if code == "PSET":
        return f"{value} МПа", ""
    if code == "DP_SET":
        return f"{value} кПа", ""
    return value, ""


# ---------------------------------------------------------------------- чтение файла
@dataclass
class Answer:
    label: str
    code: str
    value: Any
    note: str = ""


@dataclass
class Sheet:
    name: str
    pos: int | None
    keys: list[str]
    block: str = ""
    title: str = ""
    answers: list[Answer] = field(default_factory=list)


def read_answers(path: Path) -> tuple[list[Sheet], bool]:
    """Листы опросного файла с ответами. Второе значение — файл старого формата (до 0.7.0)."""
    from openpyxl import load_workbook

    try:
        wb = load_workbook(path, data_only=True, read_only=False)
    except Exception as exc:
        raise ValueError(f"Не удалось прочитать файл: {exc}") from exc
    out: list[Sheet] = []
    if META_SHEET in wb.sheetnames:
        ms = wb[META_SHEET]
        head = [c.value for c in ms[1]]
        if head[0] != META_FORMAT:
            raise ValueError("Служебный лист файла повреждён — сформируйте опросные листы заново.")
        for row in ms.iter_rows(min_row=3, values_only=True):
            if not row or not row[0]:
                continue
            name, pos, block, keys, _kind, title = (list(row) + [None] * 6)[:6]
            sh = Sheet(str(name), int(pos) if pos else None, json.loads(keys or "[]"), str(block or ""),
                       str(title or ""))
            if sh.name in wb.sheetnames:
                ws = wb[sh.name]
                for r in ws.iter_rows(min_row=1, values_only=True):
                    if len(r) >= CODE_COL and r[CODE_COL - 1] and r[1]:
                        sh.answers.append(Answer(str(r[1]), str(r[CODE_COL - 1]), r[2],
                                                 str(r[4] or "").strip()))
            out.append(sh)
        return out, False
    # файл до 0.7.0: позиция — по номеру в имени листа, поле — по формулировке
    labels = {label: code for items in ASK.values() for label, code in items} | LEGACY
    for name in wb.sheetnames:
        m = re.match(r"ОЛ-(\d+)", name)
        if not m:
            continue
        sh = Sheet(name, int(m.group(1)), [])
        section = False
        for r in wb[name].iter_rows(values_only=True):
            first = str(r[0] or "") if r else ""
            if first.startswith("2. Заполняет производитель"):
                section = True
                continue
            if section and len(r) >= 3 and r[1] and str(r[1]) in labels:
                sh.answers.append(Answer(str(r[1]), labels[str(r[1])], r[2], str(r[4] or "").strip()
                                         if len(r) >= 5 else ""))
        out.append(sh)
    if not out:
        raise ValueError("В файле нет опросных листов ИТП-Конструктора.")
    return out, True


# ---------------------------------------------------------------------- сверка с расчётом
def _checks(ec: ElementCalc, new: dict[str, str], hx_k: float) -> list[dict]:
    """Замечания к ответу производителя по расчётным величинам элемента."""
    out: list[dict] = []
    nd = ec.need

    def add(level: str, text: str) -> None:
        out.append({"level": level, "text": text})

    def val(code: str) -> float | None:
        return num(new.get(code)) if new.get(code) else None

    kind = ec.kind
    if kind == "hx":
        x, est = val("F"), nd.get("F")
        if x and est:
            if x < est * 0.95:
                add("warn", f"F {f(x, 1)} м² меньше оценки {f(est, 1)} м² (k = {f(hx_k, 0)} Вт/(м²·К) — допущение). "
                            "Подтвердите по расчёту производителя для обоих режимов.")
            else:
                add("ok", f"F {f(x, 1)} м² не меньше оценки {f(est, 1)} м².")
        dp, dp_set = val("DP_HX"), nd.get("DP_HX")
        if dp and dp_set and dp > dp_set * 1.05:
            add("warn", f"Потери на греющей стороне {f(dp, 0)} кПа больше принятых в расчёте {f(dp_set, 0)} кПа: "
                        "Kvs клапана, авторитет и уставка РДД посчитаны с занижением — поправьте «ΔpТО» "
                        "в настройках расчёта.")
    elif kind == "pump":
        for code, name, req_word in (("G", "Подача", "требуемой"), ("H", "Напор", "требуемого")):
            x, req = val(code), nd.get(code)
            if not x or not req:
                continue
            unit = "м³/ч" if code == "G" else "м"
            if x < req * 0.97:
                add("bad", f"{name} {f(x, 2)} {unit} меньше {req_word} {f(req, 2)} {unit}.")
            elif code == "H" and x > req * 1.5:
                add("warn", f"Напор {f(x, 1)} м больше требуемого {f(req, 1)} м более чем в полтора раза — "
                            "насос будет работать с дросселированием или на низкой частоте.")
            else:
                add("ok", f"{name} {f(x, 2)} {unit} не меньше {req_word} {f(req, 2)} {unit}.")
    elif kind == "valve":
        kvs, q = val("KVS"), nd.get("Q")
        if kvs and q:
            dp = 100 * (q / kvs) ** 2
            a = dp / (dp + nd.get("DP_REST", 0))
            amin = nd.get("AUTH_MIN", 0.5)
            if a < amin - 0.005:
                add("bad", f"При Kvs {f(kvs, 1)} потери на клапане {f(dp, 1)} кПа, авторитет {f(a, 2)} меньше "
                           f"{f(amin, 2)} — клапан великоват (расчётный Kvs {f(nd.get('KVS'), 1)}).")
            else:
                add("ok", f"При Kvs {f(kvs, 1)} потери {f(dp, 1)} кПа, авторитет {f(a, 2)}.")
    elif kind == "rdd":
        kvs, kv = val("KVS"), nd.get("KV")
        if kvs and kv:
            if kvs < kv * 0.98:
                add("bad", f"Kvs {f(kvs, 1)} меньше требуемого {f(kv, 2)}: при наименьшем располагаемом напоре "
                           "регулятор не пропустит расчётный расход.")
            else:
                add("ok", f"Kvs {f(kvs, 1)} не меньше требуемого {f(kv, 2)}.")
        rng, sp = new.get("DP_RANGE"), nd.get("DP_SET")
        if rng and sp:
            nums = [num(x) for x in re.findall(r"\d+(?:[.,]\d+)?", rng)]
            lo, hi = (nums[0], nums[-1]) if len(nums) >= 2 else (None, None)
            if lo is not None and hi is not None and not lo <= sp <= hi:
                add("bad", f"Уставка {f(sp, 0)} кПа вне диапазона настройки регулятора {rng}.")
    elif kind in ("tank", "upd"):
        v, req = val("V"), nd.get("V")
        if v and req:
            add("bad" if v < req - 0.5 else "ok",
                f"Объём {f(v, 0)} л {'меньше' if v < req - 0.5 else 'не меньше'} требуемого {f(req, 0)} л.")
        p0, p0_req = val("P0"), nd.get("P0")
        if p0 and p0_req and abs(p0 - p0_req) > 0.02:
            add("warn", f"Предварительная настройка {f(p0, 2)} МПа, по расчёту нужна {f(p0_req, 2)} МПа — "
                        "укажите настройку бака на монтаже.")
        pmax, pset = val("PMAX"), nd.get("PSET")
        if pmax and pset and pmax < pset - 1e-6:
            add("bad", f"Наибольшее рабочее давление бака {f(pmax, 2)} МПа меньше давления настройки "
                       f"предохранительного клапана {f(pset, 2)} МПа.")
    elif kind == "safety":
        ps, req = val("PSET"), nd.get("PSET")
        if ps and req and abs(ps - req) > 0.005:
            add("warn", f"Давление настройки {f(ps, 2)} МПа, по расчёту {f(req, 2)} МПа.")
    elif kind == "meter":
        g, req = val("GMAX"), nd.get("G")
        if g and req and g < req:
            add("bad", f"Наибольший расход расходомера {f(g, 2)} м³/ч меньше расчётного {f(req, 2)} м³/ч.")
    return out


def reconcile(sheet: Any, sheets: list[Sheet], legacy: bool) -> dict:
    """Предложения по каждому опросному листу: что изменится в подборе и что не сходится с расчётом."""
    m = sheet.model
    by_key: dict[str, Any] = {}
    for ins in sheet.d.inserts:
        k = ins.meta.get("key")
        if k:
            by_key.setdefault(k, ins)
    by_pos = {r.pos: r for r in sheet.spec}
    positions = []
    for sh in sheets:
        keys = sh.keys
        if legacy and sh.pos in by_pos:
            keys = sorted({k for k in by_pos[sh.pos].keys if k})
        present = [k for k in keys if k in by_key]
        item: dict[str, Any] = {"sheet": sh.name, "pos": sh.pos, "name": sh.title, "keys": present,
                                "lost": [k for k in keys if k not in by_key], "fields": [], "checks": [],
                                "status": "ok"}
        positions.append(item)
        if not present:
            item["status"] = "missing"
            item["checks"].append({"level": "bad", "text": "Элементов этой позиции больше нет в схеме — "
                                                          "ответ не к чему применить."})
            continue
        ins = by_key[present[0]]
        row = next((r for r in sheet.spec if present[0] in r.keys), None)
        if row is not None:
            item["pos"], item["name"] = row.pos, row.name
        ec: ElementCalc | None = ins.meta.get("calc")
        eq = {**m.equipment_defaults.get(ins.block, {}), **m.equipment.get(present[0], {})}
        new: dict[str, str] = {}
        info: list[str] = []
        notes: list[str] = []
        for a in sh.answers:
            if a.note:
                notes.append(f"{a.label}: {a.note}")
            if a.code == "G+H":
                nums = re.findall(r"\d+(?:[.,]\d+)?", str(a.value or ""))
                if len(nums) >= 2:
                    new["G"], new["H"] = normalize("G", nums[0])[0], normalize("H", nums[1])[0]
                continue
            if a.code == "INFO":
                v, _ = normalize("INFO", a.value)
                if v:
                    info.append(f"{a.label}: {v}")
                continue
            v, err = normalize(a.code, a.value)
            if err:
                item["checks"].append({"level": "warn", "text": f"{a.label}: {err} — пропущено."})
            elif v:
                new[a.code] = v
        if info:
            new["INFO"] = "; ".join(info)
        if notes:
            new["PRIM"] = "; ".join(notes)
        if not new:
            item["status"] = "empty"
            continue
        if ec is not None:
            item["checks"] += _checks(ec, new, m.calc.hx_k)
        for code, v in new.items():
            old = eq.get(code, "")
            label, unit = FIELDS.get(code, (code, ""))
            item["fields"].append({"code": code, "label": label, "unit": unit, "old": old,
                                   "calc": calc_hint(code, ec), "new": v,
                                   # ответ подтверждает предварительный подбор — марку внести и при совпадении
                                   "apply": v != old or (code == "MARKA" and bool(eq.get("PREDV")))})
        levels = {c["level"] for c in item["checks"]}
        item["status"] = "bad" if "bad" in levels else "warn" if "warn" in levels else "ok"
        if item["lost"]:
            item["checks"].append({"level": "warn", "text": f"Часть элементов позиции исчезла из схемы "
                                                           f"({', '.join(item['lost'])}) — к ним не применяется."})
    return {"positions": positions, "legacy": legacy}


# ---------------------------------------------------------------------- каталог мастерской
_METRIC = {"pump": ("G", "G"), "valve": ("KVS", "KVS"), "rdd": ("KVS", "KV"), "tank": ("V", "V"), "upd": ("V", "V"),
           "hx": ("F", "F"), "safety": ("PSET", "PSET")}
_RANK = {"ok": 0, "warn": 1, "bad": 2}


def match_catalog(sheet: Any, keys: list[str], items: list[dict], limit: int = 8) -> dict:
    """Позиции каталога того же типа, что элемент, — с проверкой по расчёту (как ответы производителей).
    Сначала подходящие, среди них — ближайшие к расчётному значению."""
    ins = next((i for i in sheet.d.inserts if i.meta.get("key") in keys), None)
    if ins is None:
        return {"kind": "", "items": []}
    ec: ElementCalc | None = ins.meta.get("calc")
    kind = ec.kind if ec is not None else "generic"
    ranked: list[tuple[tuple[int, float], dict]] = []
    for it in items:
        if it.get("kind") != kind:
            continue
        fields: dict[str, str] = {}
        for code, raw in it.items():
            if code in ("kind", "id"):
                continue
            v, err = normalize(code, raw)
            if v and not err:
                fields[code] = v
        checks = _checks(ec, fields, sheet.model.calc.hx_k) if ec is not None else []
        level = max((c["level"] for c in checks), key=lambda x: _RANK.get(x, 0), default="ok")
        score = 9.0
        mk = _METRIC.get(kind)
        if mk and ec is not None and num(fields.get(mk[0])) and ec.need.get(mk[1]):
            score = abs(math.log((num(fields[mk[0]]) or 1) / ec.need[mk[1]]))
        ranked.append(((_RANK.get(level, 0), score), {
            "id": it.get("id"), "fields": fields, "level": level,
            "checks": [c["text"] for c in checks if c["level"] != "ok"] or [c["text"] for c in checks][:1]}))
    ranked.sort(key=lambda x: x[0])
    return {"kind": kind, "items": [x for _, x in ranked[:limit]],
            "total": sum(1 for it in items if it.get("kind") == kind)}
