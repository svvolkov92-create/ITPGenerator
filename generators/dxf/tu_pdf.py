"""Значения из технических условий в PDF: давления, температурный график, срезка и излом, нагрузки, номер ТУ.

Разбирается только текстовый слой PDF (сканы без текста не распознаются). Ищутся типовые формулировки ТУ
теплоснабжающих организаций; каждое найденное значение возвращается со страницей и фрагментом текста, чтобы
инженер подтвердил его глазами. Пути значений — как в данных программы (tu.p1.0, tu.tau1 …).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

NUM = r"(\d+(?:[.,]\d+)?)"
P_UNIT = r"(МПа|MPa|кгс\s*/\s*см\s*[2²]|кгс|ат[ам]?|бар|м\s*вод\.?\s*ст\.?|м\.?\s*в\.?\s*ст\.?|кПа)"
TO_MPA = {"мпа": 1.0, "mpa": 1.0, "кгс": 0.0980665, "ат": 0.0980665, "атм": 0.101325, "ата": 0.0980665,
          "бар": 0.1, "м": 0.00980665, "кпа": 0.001}
GCAL = 1163.0   # кВт в 1 Гкал/ч


@dataclass
class Found:
    path: str
    label: str
    value: float | str
    unit: str
    page: int
    snippet: str
    sure: bool = True

    def as_dict(self) -> dict:
        return {"path": self.path, "label": self.label, "value": self.value, "unit": self.unit, "page": self.page,
                "snippet": self.snippet, "sure": self.sure}


@dataclass
class Text:
    pages: list[str] = field(default_factory=list)

    def iter(self):
        yield from enumerate(self.pages, 1)


def _num(s: str) -> float:
    return float(s.replace(",", "."))


def _mpa(value: str, unit: str) -> float:
    u = unit.lower().replace(" ", "")
    key = "м" if u.startswith("м") and not u.startswith("мпа") else next((k for k in TO_MPA if u.startswith(k)), "мпа")
    return round(_num(value) * TO_MPA[key], 3)


def _snip(t: str, a: int, b: int) -> str:
    s = t[max(0, a - 40):min(len(t), b + 40)]
    return re.sub(r"\s+", " ", s).strip()


def read_text(path: Path) -> Text:
    try:
        from pypdf import PdfReader
    except ImportError as exc:     # в поставке модуль есть; без него — понятная ошибка, а не сбой
        raise ValueError("Чтение PDF недоступно: нет модуля pypdf.") from exc
    try:
        reader = PdfReader(str(path))
        pages = [(p.extract_text() or "") for p in reader.pages]
    except Exception as exc:
        raise ValueError(f"Не удалось прочитать PDF: {exc}") from exc
    if sum(len(p.strip()) for p in pages) < 40:
        raise ValueError("В файле нет текста — похоже на скан. Сканы программа не распознаёт: "
                         "введите значения вручную или приложите PDF с текстовым слоем.")
    return Text([re.sub(r"[ \t\u00a0]+", " ", p) for p in pages])


def parse(text: Text) -> list[Found]:
    out: list[Found] = []
    seen: set[str] = set()

    def add(f: Found) -> None:
        if f.path not in seen:
            seen.add(f.path)
            out.append(f)

    for page, t in text.iter():
        low = t.lower()
        # номер и дата ТУ
        m = re.search(r"(технические условия|ТУ)\s*№\s*([\w\-/.]+)(?:\s*от\s*(\d{1,2}[./]\d{1,2}[./]\d{2,4}))?", t, re.I)
        if m:
            no = f"ТУ № {m.group(2)}" + (f" от {m.group(3)}" if m.group(3) else "")
            add(Found("project.tuNo", "Номер и дата ТУ", no, "", page, _snip(t, m.start(), m.end())))
        # давления: подающий / обратный, с диапазоном «от … до …» или одним значением
        for key, path, label in (("подающ", "tu.p1", "Давление в подающем P1"), ("обратн", "tu.p2", "Давление в обратном P2")):
            for mm in re.finditer(rf"{key}\w*[^.;\n]{{0,90}}?(?:давлени|напор)\w*[^.;\n]{{0,60}}?|"
                                  rf"(?:давлени|напор)\w*[^.;\n]{{0,40}}?{key}\w*[^.;\n]{{0,40}}?", low):
                tail = t[mm.end():mm.end() + 70]
                rng = re.match(rf"[^\d.;]{{0,60}}?(?:от\s*)?{NUM}\s*(?:{P_UNIT}\s*)?(?:до|[-–…])\s*{NUM}\s*{P_UNIT}", tail, re.I)
                one = re.match(rf"[^\d.;]{{0,60}}?{NUM}\s*{P_UNIT}", tail, re.I)
                a, b = mm.start(), mm.end() + 70
                if rng:
                    unit = rng.group(4)
                    lo, hi = _mpa(rng.group(1), unit), _mpa(rng.group(3), unit)
                    add(Found(f"{path}.1", f"{label}, наименьшее", lo, "МПа", page, _snip(t, a, b)))
                    add(Found(f"{path}.2", f"{label}, наибольшее", hi, "МПа", page, _snip(t, a, b)))
                    add(Found(f"{path}.0", f"{label}, расчётное", round((lo + hi) / 2, 3), "МПа", page, _snip(t, a, b),
                              sure=False))
                    break
                if one:
                    add(Found(f"{path}.0", f"{label}, расчётное", _mpa(one.group(1), one.group(2)), "МПа", page,
                              _snip(t, a, b)))
                    break
        # статический напор
        m = re.search(rf"статическ\w*\s*(?:давлени|напор)\w*[^\d\n]{{0,40}}{NUM}\s*{P_UNIT}", t, re.I)
        if m:
            add(Found("tu.pst", "Статическое давление", _mpa(m.group(1), m.group(2)), "МПа", page, _snip(t, m.start(), m.end())))
        # температурный график τ1/τ2
        m = re.search(r"график\w*[^\d\n]{0,60}?(\d{2,3})\s*[/\-–]\s*(\d{2,3})", low)
        if m:
            add(Found("tu.tau1", "Температура в подающем по графику τ1", _num(m.group(1)), "°C", page, _snip(t, m.start(), m.end())))
            add(Found("tu.tau2", "Температура в обратном по графику τ2", _num(m.group(2)), "°C", page, _snip(t, m.start(), m.end())))
        m = re.search(r"срезк\w*[^\d\n]{0,30}?(\d{2,3})\s*°?", low)
        if m:
            add(Found("tu.cut", "Срезка графика", _num(m.group(1)), "°C", page, _snip(t, m.start(), m.end())))
        m = re.search(r"(?:излом|точк\w* излома)\w*[^\d\n]{0,40}?(\d{2,3})\s*°", low)
        if m:
            add(Found("tu.brk", "Температура в точке излома", _num(m.group(1)), "°C", page, _snip(t, m.start(), m.end())))
        # нагрузки (Гкал/ч → кВт)
        for key, path, label in (("отоплен", "tu.qHeat", "Нагрузка отопления и вентиляции"),
                                 (r"горяч\w* водоснабж|гвс", "tu.qGvs", "Нагрузка ГВС (наибольшая)")):
            for mm in re.finditer(rf"(?:{key})[^\n]{{0,80}}?{NUM}\s*(Гкал\s*/\s*ч(?:ас)?|кВт|МВт)", t, re.I):
                v, u = _num(mm.group(1)), mm.group(2).lower()
                kw = v * GCAL if u.startswith("гкал") else v * 1000 if u.startswith("мвт") else v
                add(Found(path, label, round(kw, 1), "кВт", page, _snip(t, mm.start(), mm.end()),
                          sure=key != "отоплен" or "вентил" in low))
                break
    return out


def parse_pdf(path: Path) -> dict:
    text = read_text(path)
    found = parse(text)
    return {"found": [f.as_dict() for f in found], "pages": len(text.pages)}
