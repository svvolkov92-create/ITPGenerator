"""Документы изготовителей на подобранное оборудование: паспорта, руководства, сертификаты.

Ссылки — из каталогов программы (источник серии) и library/documents.json; у «Ридан» — страница документов по артикулу.
Свои ссылки, отметки «сверено» и список файлов со страницы артикула хранит проект: extra = {own: {марка: [...]},
seen: {адрес: дата}, files: {артикул: [...]}}.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import date
from functools import lru_cache
from itertools import takewhile
from pathlib import Path
from typing import Any

from .metering import CERT_DAYS
from .model import ProjectModel

PASSPORT, MANUAL, CERT, CATALOG, NOTE, MODEL, PAGE = ("Паспорт", "Руководство", "Сертификат", "Каталог", "Описание",
                                                     "Модель", "Страница")
KINDS = (PASSPORT, MANUAL, CERT, CATALOG, NOTE, MODEL)
STATES = {"ok": "проверено", "seen": "проверено", "page": "не открывали", "cmp": "сверить", "ask": "запросить",
          "own": "добавлено вами"}
# вид документа по названию источника в каталоге программы
BY_SOURCE = (("паспорт", PASSPORT), ("описание типа", CERT), ("техническое описание", NOTE), ("руководство", MANUAL))


@dataclass
class Doc:
    kind: str
    title: str
    url: str = ""
    edition: str = ""
    state: str = "ask"                                  # STATES
    scope: str = "series"                               # series — на всю серию, article — на этот артикул
    note: str = ""
    covers: list[str] = field(default_factory=list)     # виды документов, которые есть внутри


@dataclass
class Item:
    """Изделие спецификации с маркой."""
    pos: int
    keys: list[str]
    section: str
    name: str
    marka: str
    vendor: str
    qty: int
    code: str
    docs: list[Doc]
    warn: str = ""


def _read(root: Path, name: str) -> dict:
    return json.loads((root / "library" / f"{name}.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=4)
def documents(root: Path) -> dict:
    return _read(root, "documents")


@lru_cache(maxsize=4)
def index(root: Path) -> dict[str, dict]:
    """Модель каталога → серия: изготовитель, источник, артикул, срок утверждения типа."""
    hx, valves = _read(root, "ridan_nn"), _read(root, "valves")
    series = [{**hx, "series": "НН"}]
    series += [{"vendor": valves["vendor"], **valves[k]} for k in ("valve", "valve_small", "rdd", "safety")]
    series += [s for f in ("pumps", "fittings", "tanks") for s in _read(root, f)["series"]]
    return {m["model"]: {"series": s["series"], "vendor": s["vendor"], "source": s.get("source", ""),
                         "url": s.get("url", ""), "code": m.get("code", ""), "until": s.get("until", ""),
                         "reg": s.get("reg", "")} for s in series for m in s["models"]}


def find(root: Path, marka: str) -> dict | None:
    """Изделие каталога по марке. У регулятора перепада к марке клапана дописан блок: «VFG-2R … + AFP-R …»."""
    known = index(root)
    return known.get(marka) or next((known[m] for m in sorted(known, key=len, reverse=True)
                                     if marka.startswith((m + " ", m + ",", m + ";", m + "-"))), None)


def _day(iso: str) -> str:
    return date.fromisoformat(iso).strftime("%d.%m.%Y")


def _of_catalog(root: Path, hit: dict, files: list[dict]) -> list[Doc]:
    data = documents(root)
    extra = data["series"].get(hit["series"], {}).get("docs", [])
    out: list[Doc] = []
    if hit["code"] and hit["vendor"] == data["article"]["vendor"]:
        out += [Doc(x["kind"], x["title"], x["url"], state="page", scope="article") for x in files]
        out.append(Doc(PAGE, f"Все документы артикула {hit['code']} на сайте изготовителя",
                       data["article"]["url"].format(code=hit["code"]), state="page", scope="article",
                       covers=[] if files else [PASSPORT, MANUAL, CERT]))
    out += [Doc(**{k: v for k, v in x.items() if k != "own"}) for x in extra]
    if hit["url"] and not any(x.get("own") for x in extra) and hit["url"] not in {d.url for d in out}:
        low = hit["source"].lower()
        kind = next((k for word, k in BY_SOURCE if word in low), CATALOG)
        out.append(Doc(kind, hit["source"], hit["url"], state="ok",
                       note="По этому документу заполнен каталог программы"))
    if hit["until"]:
        have = next((d for d in out if d.kind == CERT and hit["reg"] in d.title), None)
        if have:
            have.edition = f"до {_day(hit['until'])}"
        else:
            out.append(Doc(CERT, f"Утверждение типа, госреестр {hit['reg']}", edition=f"до {_day(hit['until'])}",
                           note="Свидетельство запросить у изготовителя или скачать в ФГИС «Аршин»"))
    return out


def _missing(docs: list[Doc]) -> list[Doc]:
    """Чего нет: паспорт и сертификат нужны всегда, руководство — если его не заменяет паспорт."""
    have = {k for d in docs for k in (d.kind, *d.covers)}
    want = {PASSPORT: "Паспорт изделия", CERT: "Сертификат или декларация о соответствии"}
    if not have & {PASSPORT, MANUAL}:
        want[MANUAL] = "Руководство по эксплуатации"
    return [Doc(k, t, note="Запросить у изготовителя или поставщика") for k, t in want.items() if k not in have]


def _rank(d: Doc) -> int:
    """Порядок в списке: страница артикула — первой, пока файлов с неё нет; затем паспорт, руководство, сертификат."""
    if d.kind == PAGE:
        return 0 if d.covers else 9
    return 1 + (PASSPORT, MANUAL, CERT, NOTE, CATALOG, MODEL).index(d.kind)


def items(sheet: Any, root: Path, extra: dict | None = None, today: date | None = None) -> list[Item]:
    x, now = extra or {}, today or date.today()
    own, seen, files = x.get("own") or {}, x.get("seen") or {}, x.get("files") or {}
    out = []
    for r in sheet.spec:
        if not r.marka or not r.block:
            continue
        hit = find(root, r.marka)
        docs = _of_catalog(root, hit, files.get(hit["code"]) or []) if hit else []
        docs += [Doc(str(d["kind"]), str(d["title"]), str(d["url"]), state="own", scope="article")
                 for d in own.get(r.marka) or []]
        for d in docs:
            if d.url in seen and d.state in ("page", "cmp"):
                d.state = "seen"
        warn = ""
        if hit and hit["until"] and (date.fromisoformat(hit["until"]) - now).days < CERT_DAYS:
            over = date.fromisoformat(hit["until"]) < now
            warn = (f"Утверждение типа {hit['reg']} {'закончилось' if over else 'действует до'} {_day(hit['until'])}. "
                    "Проверьте продление в ФГИС «Аршин» до заказа.")
        out.append(Item(r.pos, sorted(k for k in r.keys if k), r.section, r.name, r.marka, r.vendor, r.qty,
                        hit["code"] if hit else "", sorted(docs + _missing(docs), key=_rank), warn))
    return out


def _common(names: list[str]) -> str:
    """Общее начало названий: «Кран шаровой DN20 PN16» и «Кран шаровой DN65 PN16» — «Кран шаровой»."""
    words = [n.split() for n in names]
    out = [w[0] for w in takewhile(lambda w: len(set(w)) == 1, zip(*words, strict=False))]
    return " ".join(out).rstrip(",;") or names[0]


def merged(data: list[Item]) -> list[dict]:
    """Одинаковые документы у нескольких позиций (краны одной серии) — одной записью: позиции и марки перечислены."""
    out: dict[tuple, dict] = {}
    for i in data:
        docs = [asdict(d) for d in i.docs]
        key = (i.vendor, i.warn, i.code, json.dumps(docs, ensure_ascii=False))
        g = out.setdefault(key, {"pos": [], "keys": i.keys, "names": [], "markas": [], "vendor": i.vendor,
                                 "code": i.code, "docs": docs, "warn": i.warn})
        g["pos"].append(i.pos)
        g["names"].append(i.name)
        if i.marka not in g["markas"]:
            g["markas"].append(i.marka)
    return [{**g, "name": _common(g.pop("names"))} for g in out.values()]


def as_dict(sheet: Any, root: Path, extra: dict | None = None) -> dict:
    data = items(sheet, root, extra)
    return {"items": [asdict(i) for i in data], "groups": merged(data),
            "unpicked": sum(1 for r in sheet.spec if r.block and not r.marka), "kinds": list(KINDS)}


# ---------------------------------------------------------------------- реестр
HEAD = ["№", "Поз.", "Оборудование", "Марка, артикул", "Изготовитель", "Вид", "Документ", "Редакция, срок", "Ссылка",
        "Состояние"]
WIDTHS = [5, 10, 34, 26, 22, 14, 44, 18, 12, 40]
HEAD2 = ["№", "Поз.", "Марка", "Что не сходится", "Документ"]
WIDTHS2 = [5, 10, 30, 80, 46]


def write_register(sheet: Any, root: Path, path: Path, extra: dict | None, version: str) -> tuple[Path, int]:
    """Реестр документов XLSX: лист «Паспорта» и лист «Расхождения»."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    m: ProjectModel = sheet.model
    data = merged(items(sheet, root, extra))
    side = Side(style="thin", color="BFBFBF")
    wb = Workbook()

    def fill(ws: Any, title: str, sub: str, head: list[str], widths: list[int], rows: list[list]) -> None:
        ws.append([title])
        ws.append([sub])
        ws.append([])
        ws.append(head)
        for row in rows:
            ws.append(row)
        for c, w in enumerate(widths, 1):
            ws.column_dimensions[chr(64 + c)].width = w
        for row in ws.iter_rows(min_row=4, max_row=ws.max_row, max_col=len(head)):
            for cell in row:
                cell.font = Font(name="Arial", size=10, bold=cell.row == 4)
                cell.border = Border(left=side, right=side, top=side, bottom=side)
                cell.alignment = Alignment(wrap_text=True, vertical="top")
                if cell.row == 4:
                    cell.fill = PatternFill("solid", fgColor="F2F2F2")
        ws["A1"].font, ws["A2"].font = Font(name="Arial", size=12, bold=True), Font(name="Arial", size=9)
        ws.freeze_panes = "A5"
        ws.page_setup.orientation, ws.page_setup.paperSize = "landscape", 9
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.print_title_rows = "4:4"

    ws = wb.active
    ws.title = "Паспорта"
    rows: list[list] = []
    urls: list[str] = []
    diff: list[list] = []
    for g in data:
        pos, marka = ", ".join(map(str, g["pos"])), ", ".join([*g["markas"], *filter(None, [g["code"]])])
        for d in g["docs"]:
            state = STATES[d["state"]] + (f". {d['note']}" if d["note"] else "")
            rows.append([len(rows) + 1, pos, g["name"], marka, g["vendor"], d["kind"], d["title"], d["edition"] or "—",
                         "Открыть" if d["url"] else "—", state])
            urls.append(d["url"])
        if g["warn"]:
            diff.append([pos, marka, g["warn"], "Утверждение типа"])
        diff += [[pos, marka, d["note"], d["title"]] for d in g["docs"] if d["state"] == "cmp"]
    sub = (f"{m.project.code} · {m.project.object} · версия {m.version} · {date.today().strftime('%d.%m.%Y')} · "
           f"ИТП-Конструктор {version}. «Проверено» — документ открыт, изделие сверено.")
    fill(ws, "Паспорта, руководства и сертификаты на оборудование ИТП", sub, HEAD, WIDTHS, rows)
    for n, url in enumerate(urls, 5):
        if url:
            cell = ws.cell(n, 9)
            cell.hyperlink, cell.font = url, Font(name="Arial", size=10, color="0563C1", underline="single")
    fill(wb.create_sheet("Расхождения"), "Расхождения между подбором и документами изготовителей",
         "Разобрать до заказа оборудования.", HEAD2, WIDTHS2, [[n, *x] for n, x in enumerate(diff, 1)])
    out = path if path.suffix.lower() == ".xlsx" else path.with_name(path.name + ".xlsx")
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    return out, len(rows)
