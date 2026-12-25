"""Проверки результата (ТЗ 7.4). Протокол сохраняется рядом со схемой."""
from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast

import ezdxf
import numpy as np

from . import fontmetrics
from .assemble import Sheet
from .drawing import Drawing, InsertP, PolyP, TextP
from .geometry import Rect
from .leaders import Obstacles
from .manifest import Manifest

SKIP_OVERLAP = {"ITP_UZEL", "ITP_STRELKA"}
REQUIRED_ATTRS = ("DN",)


@dataclass
class Protocol:
    checks: list[dict] = field(default_factory=list)

    def add(self, name: str, errors: list[str], warnings: list[str] | None = None) -> None:
        self.checks.append({"check": name, "ok": not errors, "errors": errors, "warnings": warnings or []})

    @property
    def ok(self) -> bool:
        return all(c["ok"] for c in self.checks)

    def text(self) -> str:
        lines = []
        for c in self.checks:
            lines.append(f"[{'OK' if c['ok'] else 'ОШИБКА'}] {c['check']}")
            lines += [f"    ошибка: {e}" for e in c["errors"]]
            lines += [f"    предупреждение: {w}" for w in c["warnings"]]
        lines.append(f"ИТОГ: {'проверки пройдены' if self.ok else 'есть ошибки'}")
        return "\n".join(lines)


def _k(p) -> tuple[float, float]:
    return (round(p[0], 3), round(p[1], 3))


def run_checks(sheet: Sheet, dxf_path: Path | None = None) -> Protocol:
    man, full = sheet.man, sheet.all
    pipes = [p for p in full.polys if p.kind == "pipe"]
    pr = Protocol()
    pr.add("Порты pipe соединены с трубопроводами или заглушены", *_ports(man, full, pipes))
    ob = Obstacles()
    items = [i for i in full.inserts if i.block not in SKIP_OVERLAP and i.block != "ITP_VYNOSKA"]
    rects = [(man.block(i.block).world_rect(i.pl), i) for i in items]
    for r, i in rects:
        ob.add_rect(r, i)
    errs = [*_symbol_overlaps(man, ob, rects), *_lines_through(full, ob), *_text_overlaps(man, full, rects)]
    pr.add("Нет наложения УГО и пересечения текста с геометрией", errs, list(sheet.warnings))
    pr.add("Каждая позиция схемы есть в спецификации и наоборот", *_positions(sheet))
    pr.add("Обозначения трубопроводов соответствуют контурам модели", _pipe_codes(sheet, pipes))
    # проверки режимов: насосы, располагаемый напор, кавитация, расходомер (analysis.py)
    if sheet.analysis:
        pr.checks += sheet.analysis.checks()
    if dxf_path is not None:
        pr.add(*_dxf_file(dxf_path))
    if sheet.scene:                        # компоновка ещё меняется, поэтому предупреждение, а не ошибка
        pr.add("Трубы в помещении не пересекаются между собой и с оборудованием", [],
               [x["text"] for x in sheet.scene["clash"]])
    # два трубопровода не идут по одной линии: на чертеже их не различить
    pr.add("Трубопроводы не накладываются друг на друга", _overlapped(pipes))
    return pr


Rects = list[tuple[Rect, InsertP]]


def _ports(man: Manifest, full: Drawing, pipe_polys: list[PolyP]) -> tuple[list[str], list[str]]:
    """Порты типа pipe соединены с трубопроводом или заглушены; у труб нет висящих концов."""
    pipe_pts: dict[tuple, int] = {}
    for p in pipe_polys:
        for q in (p.points[0], p.points[-1]):
            pipe_pts[_k(q)] = pipe_pts.get(_k(q), 0) + 1
    port_pts: dict[tuple, list[str]] = {}
    for ins in full.inserts:
        bd = man.block(ins.block)
        for pd in bd.ports.values():
            if pd.kind == "pipe":
                port_pts.setdefault(_k(ins.pl.point(pd.pos)), []).append(f"{ins.block}.{pd.name}")
    errs = []
    for ins in full.inserts:
        bd = man.block(ins.block)
        for pd in bd.ports.values():
            if pd.kind != "pipe" or ins.block == "ITP_ZAGLUSHKA":
                continue
            k = _k(ins.pl.point(pd.pos))
            if k in pipe_pts or len(port_pts.get(k, [])) > 1:
                continue
            errs.append(f"{ins.block}.{pd.name} ({ins.meta.get('key') or ins.meta.get('module')}) в {k} не соединён")
    # висящие концы трубопроводов: конец — порт (в том числе отбор прибора), точка на другом
    # трубопроводе или открытый конец
    for ins in full.inserts:
        for pd in man.block(ins.block).ports.values():
            if pd.kind in ("process", "drain"):
                port_pts.setdefault(_k(ins.pl.point(pd.pos)), []).append(f"{ins.block}.{pd.name}")
    warns = []
    segs = [(a, b) for p in pipe_polys for a, b in p.segments()]
    for p in pipe_polys:
        for q in (p.points[0], p.points[-1]):
            k = _k(q)
            if k in port_pts or pipe_pts.get(k, 0) > 1:
                continue
            if p.meta.get("open_end") and q == p.points[-1]:
                continue
            if any(_on_seg(q, a, b) for a, b in segs if not (_k(a) == k or _k(b) == k)):
                continue
            if p.meta.get("module") == "INLET" and q == p.points[0]:
                continue      # начало ввода — открытый конец с надписью
            warns.append(f"висящий конец трубопровода {p.code} в {k}")
    return errs, warns


def _symbol_overlaps(man: Manifest, ob: Obstacles, rects: Rects) -> list[str]:
    """Наложение габаритов УГО."""
    errs: list[str] = []
    for r, i in rects:
        if r.x1 - r.x0 < 1e-6 or r.y1 - r.y0 < 1e-6:
            continue
        for k in ob._cells(r):
            for idx in ob.rb.get(k, ()):
                r2, jo = ob.rects[idx]
                j = cast(InsertP, jo)
                if j is i or id(j) < id(i):
                    continue
                if r.overlaps(r2, 0.05):
                    msg = f"наложение {i.block} ({i.meta.get('key')}) и {j.block} ({j.meta.get('key')})"
                    if msg not in errs:
                        errs.append(msg)
    return errs


def _lines_through(full: Drawing, ob: Obstacles) -> list[str]:
    """Трубопроводы и сигнальные линии не проходят сквозь чужое УГО."""
    errs: list[str] = []
    for p in full.polys:
        if p.kind not in ("pipe", "signal", "impulse"):
            continue
        for a, b in p.segments():
            box = Rect.around([a, b]).grow(0.1)
            for k in ob._cells(box):
                for idx in ob.rb.get(k, ()):
                    r, io = ob.rects[idx]
                    i = cast(InsertP, io)
                    if i.block == "ITP_MARKA_TRUB":
                        continue
                    if r.hits_segment(a, b, 0.3):
                        msg = f"линия {p.code or p.kind} проходит сквозь {i.block} ({i.meta.get('key')})"
                        if msg not in errs:
                            errs.append(msg)
    return errs


def _near(rects: list[Rect]) -> Callable[[Rect], list[int]]:
    """Номера прямоугольников, до которых от данного нет просвета: остальные точно не пересекаются."""
    v = np.array([(r.x0, r.y0, r.x1, r.y1) for r in rects]).reshape(-1, 4)

    def find(r: Rect) -> list[int]:
        return np.flatnonzero((v[:, 0] <= r.x1) & (v[:, 2] >= r.x0) & (v[:, 1] <= r.y1) & (v[:, 3] >= r.y0)).tolist()
    return find


def _text_overlaps(man: Manifest, full: Drawing, rects: Rects) -> list[str]:
    """Надписи, позиции и таблица не пересекают УГО, линии и друг друга."""
    errs: list[str] = []
    texts: list[tuple[Rect, TextP | InsertP]] = [(t.rect(), t) for t in full.texts]
    for ins in full.inserts:
        if ins.block == "ITP_VYNOSKA":
            x, y = ins.pl.insert
            texts.append((Rect(x + 7, y + 5.3, x + 13, y + 9.3), ins))
        if ins.block == "ITP_MARKA_TRUB":
            x, y = ins.pl.insert
            w = fontmetrics.current().width(ins.attrs.get("CODE", ""), 2.5)
            texts.append((Rect(x + 5 - w / 2, y - 1.25, x + 5 + w / 2, y + 1.25), ins))
    line_segs = [(a, b) for p in full.polys if p.kind in ("pipe", "signal", "impulse", "leader")
                 for a, b in p.segments()]
    near_rect, near_seg, near_text = _near([r for r, _ in rects]), _near([Rect.around([a, b]) for a, b in line_segs]), \
        _near([r for r, _ in texts])
    for n, (tr, t) in enumerate(texts):
        if t.meta.get("kind") == "table":
            continue
        own = t if isinstance(t, InsertP) else None
        for r, i in (rects[k] for k in near_rect(tr)):
            if i is own:
                continue
            if tr.overlaps(r, 0.1):
                errs.append(f"текст «{_txt(t)}» "
                            f"пересекает {i.block} ({i.meta.get('key')})")
        if isinstance(t, TextP):
            for a, b in (line_segs[k] for k in near_seg(tr)):
                if tr.hits_segment(a, b, 0.1):
                    errs.append(f"текст «{t.text}» пересекает линию")
                    break
        for tr2, t2 in (texts[k] for k in near_text(tr) if k > n):
            if tr.overlaps(tr2, 0.1):
                errs.append(f"тексты «{_txt(t)}» и «{_txt(t2)}» пересекаются")
    return errs


def _positions(sheet: Sheet) -> tuple[list[str], list[str]]:
    """Позиции схемы ↔ спецификация."""
    man, full = sheet.man, sheet.all
    errs = []
    spec_pos = {str(r.pos) for r in sheet.spec if r.block}      # трубы и изоляция на схеме без позиций
    scheme_pos = set()
    for ins in full.inserts:
        if man.block(ins.block).counted:
            pos = ins.attrs.get("POS", "")
            if not pos:
                errs.append(f"{ins.block} ({ins.meta.get('key')}) без позиции")
            elif pos not in spec_pos:
                errs.append(f"позиция {pos} на схеме отсутствует в спецификации")
            scheme_pos.add(pos)
    errs += [f"позиция {p} спецификации отсутствует на схеме" for p in sorted(spec_pos - scheme_pos, key=int)]
    leader_pos = {i.attrs.get("POS") for i in sheet.leaders.inserts} | {t.text for t in sheet.leaders.texts}
    leader_pos |= {t.text for t in full.texts if t.meta.get("kind") == "position"}
    inside_pos = {i.attrs.get("POS") for i in full.inserts if man.block(i.block).pos_inside}
    errs += [f"позиция {p} без выноски" for p in sorted(scheme_pos - leader_pos - inside_pos - {""},
                                                       key=lambda s: int(s or 0))]
    qty = sum(r.qty for r in sheet.spec if r.block)
    counted = sum(1 for i in full.inserts if man.block(i.block).counted)
    if qty != counted:
        errs.append(f"количество по спецификации {qty} ≠ числу элементов на схеме {counted}")
    warns = sorted({f"{i.meta.get('key')}: не заполнен атрибут {t}" for i in full.inserts
                    if man.block(i.block).counted for t in REQUIRED_ATTRS if t in i.attrs and not i.attrs[t]})
    return errs, warns


def _pipe_codes(sheet: Sheet, pipe_polys: list[PolyP]) -> list[str]:
    """Обозначения трубопроводов и слои соответствуют контурам модели."""
    man, full = sheet.man, sheet.all
    errs = []
    used = {p.code for p in pipe_polys if p.code}
    errs += [f"на схеме трубопровод {c}, которого нет в модели проекта" for c in sorted(used - sheet.expected_codes)]
    errs += [f"трубопровод {c} модели не показан на схеме" for c in sorted(sheet.expected_codes - used)]
    for ins in full.inserts:
        if ins.block != "ITP_MARKA_TRUB":
            continue
        code = ins.attrs.get("CODE")
        bd = man.block(ins.block)
        for pd in bd.ports.values():
            k = _k(ins.pl.point(pd.pos))
            codes = {p.code for p in pipe_polys if p.code and (_k(p.points[0]) == k or _k(p.points[-1]) == k)}
            if codes and code not in codes:
                errs.append(f"обозначение {code} в разрыве линии {sorted(codes)}")
    for p in pipe_polys:
        code_ = p.code or ""
        lay = sheet.man.pipe_layer(code_) or sheet.extra_layers.get(code_)
        if p.layer != lay:
            errs.append(f"трубопровод {p.code} на слое {p.layer}, ожидается {lay}")
    return sorted(set(errs))


def _dxf_file(path: Path) -> tuple[str, list[str], list[str]]:
    """Контроль сохранённого DXF: открывается, audit ezdxf без ошибок."""
    errs = []
    doc = ezdxf.readfile(path)
    aud = doc.audit()
    errs += [str(e.message) for e in aud.errors]
    if doc.dxfversion != "AC1027":
        errs.append(f"версия DXF {doc.dxfversion}, ожидается AC1027 (R2013)")
    n = len(doc.modelspace())
    return (f"DXF открывается, audit без ошибок ({n} объектов, {doc.dxfversion})", errs,
            [f"audit исправил: {f.message}" for f in aud.fixes])


def _txt(t: TextP | InsertP) -> str:
    if isinstance(t, TextP):
        return t.text
    return t.attrs.get("POS") or t.attrs.get("CODE", "")


def _overlapped(polys: list[PolyP]) -> list[str]:
    """Наложения отрезков разных трубопроводов: отрезки одной прямой сравниваются по порядку вдоль неё."""
    lines: dict[tuple[int, float], list[tuple[float, float, PolyP]]] = {}
    for p in polys:
        for a, b in p.segments():
            k = 0 if abs(a[0] - b[0]) < 1e-6 else 1        # 0 — вертикаль, 1 — горизонталь
            lo, hi = sorted((a[1 - k], b[1 - k]))
            if abs(a[k] - b[k]) < 1e-6 and hi - lo > 0.01:
                lines.setdefault((k, round(a[k], 2)), []).append((lo, hi, p))
    errs = []
    for (k, at), segs in lines.items():
        segs.sort(key=lambda s: s[:2])
        _, reach, last = segs[0]
        for lo, hi, p in segs[1:]:
            if lo < reach - 0.01:
                errs.append(f"{last.code} ({last.meta.get('module')}) и {p.code} ({p.meta.get('module')}) идут "
                            f"по одной линии {'xy'[k]} = {at:g}, {min(hi, reach) - lo:g} мм")
            if hi > reach:
                reach, last = hi, p
    return errs


def _on_seg(q, a, b, tol: float = 1e-3) -> bool:
    if abs(a[0] - b[0]) < tol:
        return abs(q[0] - a[0]) < tol and min(a[1], b[1]) - tol <= q[1] <= max(a[1], b[1]) + tol
    if abs(a[1] - b[1]) < tol:
        return abs(q[1] - a[1]) < tol and min(a[0], b[0]) - tol <= q[0] <= max(a[0], b[0]) + tol
    return False


def save_protocol(pr: Protocol, base: Path) -> None:
    Path(f"{base}.checks.json").write_text(json.dumps(pr.checks, ensure_ascii=False, indent=2), encoding="utf-8")
    Path(f"{base}.checks.txt").write_text(pr.text(), encoding="utf-8")
