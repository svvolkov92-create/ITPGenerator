"""Команды модуля схемы: generate, export, open, save, ping."""
from __future__ import annotations

import base64
import binascii
import json
import os
import sys
import tempfile
import time
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from generators.dxf import (
    calctable,
    edits,
    eqdocs,
    fitselect,
    fixes,
    metering,
    ownregimes,
    pdf,
    piping,
    pressures,
    pumpselect,
    reducers,
    roomplan,
    startup,
    tasks,
    uute,
    uutesheets,
    valveselect,
    verify,
)
from generators.dxf.answers import match_catalog, read_answers, reconcile
from generators.dxf.assemble import build_sheet
from generators.dxf.calcparams import CalcError
from generators.dxf.charts import view as analysis_view
from generators.dxf.checks import run_checks, save_protocol
from generators.dxf.dsl import LayoutError
from generators.dxf.emit import build_doc, compose, digest, page_doc
from generators.dxf.hxselect import as_dict as hx_as_dict
from generators.dxf.hxselect import write_protocol
from generators.dxf.manifest import Manifest
from generators.dxf.model import ProjectModel
from generators.dxf.pickmap import movables, pick_map, spec_rows
from generators.dxf.questionnaire import pending, write_questionnaires
from generators.dxf.report import write_report
from generators.dxf.spec import write_docx, write_xlsx
from generators.dxf.svgview import LAYER_GROUPS, render_svg

from . import VERSION, netdocs, preview, update, userlib

FILE_FORMAT = "itp-constructor-project"
SHEETS_KEPT = 4                 # отмена и возврат, сравнение вариантов — без новой сборки


def resource_root() -> Path:
    """Папка с library/ и templates/: внутри собранного exe — распакованные данные PyInstaller."""
    frozen = getattr(sys, "_MEIPASS", None)
    return Path(frozen) if frozen else Path(__file__).resolve().parents[1]


class UserError(Exception):
    """Ошибка, которую нужно показать инженеру как есть."""

    def __init__(self, message: str, kind: str):
        super().__init__(message)
        self.kind = kind


def _model(data: dict) -> ProjectModel:
    try:
        return ProjectModel.model_validate(data)
    except ValidationError as exc:
        lines = []
        for e in exc.errors()[:8]:
            where = ".".join(str(p) for p in e["loc"])
            empty = e.get("input") is None and e["type"] in ("float_type", "int_type", "string_type", "missing")
            lines.append(f"{where}: не заполнено" if empty else f"{where}: {e['msg']}")
        raise UserError("Исходные данные не прошли проверку модели:\n" + "\n".join(lines), "model") from exc


def _summary(sheet, counted: list, calc_warnings: list[str], n_quest: int, pr) -> dict:
    """Итоги варианта — для сравнения вариантов схемы в программе."""
    h = sheet.hydro
    hx = [i.meta["calc"] for i in counted if i.block == "ITP_TO_PLAST" and i.meta.get("calc") is not None]
    return {"g_net": round(h.g_net, 3) if h else None,
            "f_total": round(sum(e.need.get("F", 0) for e in hx), 2), "hx": len(hx),
            "pumps": sum(1 for i in counted if i.block == "ITP_NASOS"),
            "positions": len(sheet.spec), "elements": len(counted),
            "format": sheet.format.name if sheet.format else "", "rows": sheet.rows,
            "warnings": len(calc_warnings) + len(sheet.warnings),
            "checks_failed": sum(1 for c in pr.checks if not c["ok"]),
            "questionnaires": n_quest}


class Engine:
    def __init__(self, root: Path | None = None):
        self.root = root or resource_root()
        self.lib_dxf = self.root / "library" / "ITP_UGO_library.dxf"
        self.manifest = Manifest(self.root / "library" / "ITP_UGO_manifest.json")
        self._sheets: OrderedDict[str, Any] = OrderedDict()  # последние собранные схемы: подбор, документы, листы
        self._sheet_last: Any = None  # последняя показанная схема — для просмотра листов комплекта
        self._doc: Any = None         # её лист — для перерисовки со скрытыми слоями
        self._drawn = ("", "")        # отпечаток показанного чертежа и его SVG

    # ------------------------------------------------------------------ команды
    def ping(self) -> dict:
        return {"version": VERSION, "library": self.manifest.version}

    def generate(self, model: dict, hidden: list[str] | None = None, have: str = "", trial: bool = False) -> dict:
        """Схема и всё, что из неё следует. have — отпечаток чертежа, который уже на экране: если он не изменился,
        сам чертёж не передаётся. trial — вариант для сравнения: считается полностью, но чертёж не рисуется, а
        показанная схема (её листы и слои) остаётся прежней."""
        t0 = time.perf_counter()
        m = _model(model)
        sheet = self._sheet(m)
        key, svg = "", ""
        if not trial:
            full, hide = compose(sheet), sorted(h for h in hidden or () if h in LAYER_GROUPS)
            key = f"{digest(sheet, full)}:{','.join(hide)}"
            if key != self._drawn[0]:
                self._doc = build_doc(sheet, self.lib_dxf, full=full, reuse=self._doc)
                self._drawn = (key, render_svg(self._doc, self.manifest.font_path, set(hide)))
            svg = "" if have == key else self._drawn[1]
            self._sheet_last = sheet
        plan = sheet.plan
        pr = run_checks(sheet)
        counted = [i for i in sheet.d.inserts if self.manifest.block(i.block).counted]
        calc_warnings = sheet.hydro.all_warnings() if sheet.hydro else []
        n_quest = len(pending(sheet.spec))
        return {
            "svg": svg,
            "svg_key": key,
            "template": sheet.template["id"],
            "template_title": sheet.template["title"],
            "checks": pr.checks,
            "checks_ok": pr.ok,
            "spec": spec_rows(sheet),
            "questionnaires": n_quest,
            "calc_warnings": calc_warnings,
            "analysis": analysis_view(sheet.analysis, sheet.hydro) if sheet.analysis and sheet.hydro else None,
            "summary": _summary(sheet, counted, calc_warnings, n_quest, pr),
            "warnings": sheet.warnings,
            "counts": {"elements": len(counted), "positions": len(sheet.spec)},
            "format": sheet.format.name if sheet.format else "",
            "rows": sheet.rows,
            "pick": pick_map(sheet),
            "movable": movables(sheet),
            "room": roomplan.as_dict(plan) if plan else None,
            "scene": sheet.scene,
            "uute": metering.remarks(sheet, self.root) if sheet.hydro and sheet.pipes else [],
            "pipes": piping.as_dict(sheet.pipes, sheet.hydro) if sheet.pipes and sheet.hydro else None,
            "press": pressures.as_dict(sheet.press, sheet.pipes, sheet.hydro, reducers.places(sheet.all, self.manifest))
            if sheet.press and sheet.pipes and sheet.hydro else None,
            "own": ownregimes.as_dict(sheet.own),
            "edits": [{"text": edits.text(e, sheet.slot_titles), "why": sheet.edits.get(n, "")}
                      for n, e in enumerate(m.scheme.edits)],
            "calc": calctable.table(sheet.hydro) if sheet.hydro else None,
            "pages": [{"title": p.title, "format": p.fmt.name, "scheme": p.scheme} for p in sheet.pages],
            "ms": round((time.perf_counter() - t0) * 1000),
        }

    def render(self, hidden: list[str]) -> dict:
        """Последний собранный лист со скрытыми слоями просмотра (КИП, автоматика, выноски, DN)."""
        if self._doc is None:
            raise UserError("Схема ещё не собрана.", "model")
        return {"svg": render_svg(self._doc, self.manifest.font_path, {h for h in hidden if h in LAYER_GROUPS})}

    def page(self, n: int) -> dict:
        """Лист комплекта последней собранной схемы — для просмотра."""
        sheet = self._sheet_last
        if sheet is None or not 0 <= n < len(sheet.pages):
            raise UserError("Листы комплекта ещё не собраны.", "model")
        doc = self._doc if sheet.pages[n].scheme else page_doc(sheet, self.lib_dxf, n)
        return {"svg": render_svg(doc, self.manifest.font_path), "title": sheet.pages[n].title}

    # ------------------------------------------------------------------ задания смежникам и изменения
    def tasks_issue(self, model: dict, kinds: list[str], folder: str, issued: dict | None = None) -> dict:
        """Задания смежникам DOCX. issued — выданные раньше: {раздел: {no, rows}}; номер и список изменений — от них."""
        m = _model(model)
        sheet = self._sheet(m)
        built = tasks.build(sheet, kinds)
        if not built:
            raise UserError("Не выбран ни один раздел.", "empty")
        base = Path(folder)
        base.mkdir(parents=True, exist_ok=True)
        code = "".join(ch if ch.isalnum() or ch in ".-_" else "_" for ch in (m.project.code or "ИТП"))
        files, out = [], {}
        for k, t in built.items():
            old = (issued or {}).get(k) or {}
            no, rows = int(old.get("no") or 0) + 1, t.rows()
            ch = tasks.diff(old["rows"], rows) if old.get("rows") else []
            name = f"{code} задание {tasks.KINDS[k].replace(', ', '-')} {no}.docx"
            files.append(str(tasks.write(sheet, t, base / name, no, ch, VERSION)))
            out[k] = {"no": no, "rows": rows, "changes": ch}
        return {"files": files, "folder": str(base), "issued": out}

    def tasks_diff(self, model: dict, issued: dict) -> dict:
        """Что изменилось в заданиях с последней выдачи."""
        sheet = self._sheet(_model(model))
        built = tasks.build(sheet, [k for k in issued if issued[k].get("rows")])
        return {k: tasks.diff(issued[k]["rows"], t.rows()) for k, t in built.items()}

    def changes(self, old: dict, new: dict) -> dict:
        """Элементы, изменившиеся между двумя версиями проекта, — для облаков и журнала изменений."""
        return tasks.changed_elements(self._sheet(_model(old)), self._sheet(_model(new)))

    # ------------------------------------------------------------------ обновление программы
    def update_get(self, version: str) -> dict:
        return self._net(lambda: update.download(version))

    def update_run(self, version: str) -> dict:
        return self._net(lambda: update.run(version))

    def export(self, model: dict, path: str) -> dict:
        """Схема DXF + спецификация XLSX + протокол проверок рядом, с одним именем."""
        m = _model(model)
        sheet = self._sheet(m)
        dxf = Path(path)
        if dxf.suffix.lower() != ".dxf":
            dxf = dxf.with_name(dxf.name + ".dxf")
        dxf.parent.mkdir(parents=True, exist_ok=True)
        build_doc(sheet, self.lib_dxf, album=True).saveas(dxf)
        stem = dxf.with_suffix("")
        xlsx = Path(f"{stem} спецификация.xlsx")
        write_xlsx(sheet.spec, xlsx, m, VERSION)
        pr = run_checks(sheet, dxf)
        save_protocol(pr, Path(f"{stem} проверки"))
        return {"dxf": str(dxf), "xlsx": str(xlsx), "checks": f"{stem} проверки.checks.txt",
                "checks_ok": pr.ok, "folder": str(dxf.parent)}

    def pdf(self, model: dict, path: str) -> dict:
        """Листы комплекта одним PDF: страница — лист своего формата, масштаб 1:1."""
        out, n = pdf.write(self._sheet(_model(model)), self.lib_dxf, Path(path))
        return {"path": str(out), "folder": str(out.parent), "count": n}

    def spec_file(self, model: dict, path: str, kind: str) -> dict:
        """Только спецификация: kind — docx (Word) или xlsx (Excel)."""
        if kind not in ("docx", "xlsx"):
            raise UserError("Спецификация выгружается в Word или Excel.", "format")
        m = _model(model)
        sheet = self._sheet(m)
        out = Path(path)
        if out.suffix.lower() != f".{kind}":
            out = out.with_name(f"{out.name}.{kind}")
        out.parent.mkdir(parents=True, exist_ok=True)
        if kind == "docx":
            write_docx(sheet.spec, out, m)
        else:
            write_xlsx(sheet.spec, out, m, VERSION)
        return {"path": str(out), "folder": str(out.parent), "count": len(sheet.spec)}

    def questionnaires(self, model: dict, path: str) -> dict:
        """Опросные листы производителям по позициям без данных подбора — один файл XLSX."""
        m = _model(model)
        try:
            sheet = build_sheet(m, self.root)
        except LayoutError as exc:
            raise UserError(str(exc), "layout") from exc
        except CalcError as exc:
            raise UserError(str(exc), "model") from exc
        target = Path(path)
        if target.suffix.lower() != ".xlsx":
            target = target.with_name(target.name + ".xlsx")
        n = write_questionnaires(sheet.spec, target, m, VERSION)
        if not n:
            raise UserError("Опросные листы не нужны: у всех позиций есть данные подбора или расчёта.", "empty")
        return {"path": str(target), "count": n, "folder": str(target.parent)}

    def import_questionnaires(self, model: dict, path: str) -> dict:
        """Заполненные опросные листы → предложения по подбору со сверкой с текущим расчётом.
        В проект ничего не пишет: применяет инженер после просмотра."""
        m = _model(model)
        try:
            sheets, legacy = read_answers(Path(path))
        except ValueError as exc:
            raise UserError(str(exc), "file") from exc
        sheet = self._sheet(m)
        out = reconcile(sheet, sheets, legacy)
        out["path"] = str(path)
        return out

    # ------------------------------------------------------------------ записка, комплект, ТУ
    def report(self, model: dict, path: str) -> dict:
        """Расчётная записка DOCX: исходные данные, режимы, расчёт по позициям с формулами, допущения."""
        sheet = self._sheet(_model(model))
        out = write_report(sheet, Path(path), VERSION)
        return {"path": str(out), "folder": str(out.parent)}

    def preview(self, model: dict, kind: str, issued: dict | None = None) -> dict:
        """Документ комплекта для просмотра до выпуска: тот же файл, что уйдёт в папку, — разметкой для экрана.
        kind — часть комплекта (report, startup, protocols, questionnaires, uute) или раздел задания смежникам."""
        m = _model(model)
        sheet = self._sheet(m)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            if kind == "report":
                files = [write_report(sheet, out / "a.docx", VERSION)]
            elif kind == "startup":
                files = [startup.write(sheet, out / "a.docx", VERSION)]
            elif kind == "uute":
                files = [self._uute(sheet, out / "a.docx", "docx")]
            elif kind == "protocols":
                files = [Path(f) for f in self._protocols(sheet, out, "")]
            elif kind == "questionnaires":
                files = [out / "a.xlsx"] if write_questionnaires(sheet.spec, out / "a.xlsx", m, VERSION) else []
            elif kind in tasks.KINDS:
                files = [Path(f) for f in self.tasks_issue(model, [kind], tmp, issued)["files"]]
            else:
                raise UserError("Для этого документа просмотра нет.", "format")
            return {"html": "".join(preview.html(f) for f in files)}

    def startup(self, model: dict, path: str) -> dict:
        """Режимная карта и инструкция по пуску DOCX."""
        out = startup.write(self._sheet(_model(model)), Path(path), VERSION)
        return {"path": str(out), "folder": str(out.parent)}

    def uute(self, model: dict, path: str, kind: str) -> dict:
        """Проект узла учёта тепловой энергии: kind — docx (записка), dxf или pdf (чертежи)."""
        if kind not in ("docx", "dxf", "pdf"):
            raise UserError("Проект узла учёта выгружается в Word, DXF или PDF.", "format")
        out = self._uute(self._sheet(_model(model)), Path(path), kind)
        return {"path": str(out), "folder": str(out.parent)}

    def _uute(self, sheet: Any, path: Path, kind: str) -> Path:
        out = path if path.suffix.lower() == f".{kind}" else path.with_name(f"{path.name}.{kind}")
        out.parent.mkdir(parents=True, exist_ok=True)
        if kind == "docx":
            return uute.write(sheet, self.root, out, VERSION)
        if kind == "pdf":
            return pdf.write(uutesheets.build(sheet, self.root), self.lib_dxf, out)[0]
        build_doc(uutesheets.build(sheet, self.root), self.lib_dxf, album=True).saveas(out)
        return out

    def hx_select(self, model: dict) -> dict:
        """Теплообменники схемы с предварительным подбором по каталогу Ридан НН."""
        return hx_as_dict(self._sheet(_model(model)), self.root)

    def hx_protocol(self, model: dict, path: str) -> dict:
        """Протокол подбора теплообменников DOCX."""
        out, n = write_protocol(self._sheet(_model(model)), self.root, Path(path), VERSION)
        return {"path": str(out), "folder": str(out.parent), "count": n}

    def pump_select(self, model: dict) -> dict:
        """Насосы схемы с предварительным подбором по каталогам CNP TD и Ридан."""
        return pumpselect.as_dict(self._sheet(_model(model)), self.root)

    def pump_protocol(self, model: dict, path: str) -> dict:
        """Протокол подбора насосов DOCX."""
        out, n = pumpselect.write_protocol(self._sheet(_model(model)), self.root, Path(path), VERSION)
        return {"path": str(out), "folder": str(out.parent), "count": n}

    def valve_select(self, model: dict) -> dict:
        """Регулирующие и предохранительные клапаны, РДД — предварительный подбор по каталогу Ридан."""
        return valveselect.as_dict(self._sheet(_model(model)), self.root)

    def valve_protocol(self, model: dict, path: str) -> dict:
        """Протокол подбора клапанов DOCX."""
        out, n = valveselect.write_protocol(self._sheet(_model(model)), self.root, Path(path), VERSION)
        return {"path": str(out), "folder": str(out.parent), "count": n}

    def fit_select(self, model: dict) -> dict:
        """Арматура, приборы учёта, КИП и баки — подбор по каталогам российских изготовителей."""
        return fitselect.as_dict(self._sheet(_model(model)), self.root)

    def fit_protocol(self, model: dict, path: str) -> dict:
        """Протокол подбора арматуры и приборов DOCX."""
        out, n = fitselect.write_protocol(self._sheet(_model(model)), self.root, Path(path), VERSION)
        return {"path": str(out), "folder": str(out.parent), "count": n}

    def verify(self, model: dict) -> dict:
        """Проверка параметров: что сходится, что проверить, чего не хватает."""
        return verify.as_dict(self._sheet(_model(model)), self.root)

    # ------------------------------------------------------------------ документы изготовителей
    def documents(self, model: dict, extra: dict | None = None) -> dict:
        """Паспорта, руководства, сертификаты на подобранное оборудование. extra — свои ссылки и отметки из проекта."""
        return eqdocs.as_dict(self._sheet(_model(model)), self.root, extra)

    def docs_register(self, model: dict, path: str, extra: dict | None = None) -> dict:
        """Реестр документов XLSX."""
        out, n = eqdocs.write_register(self._sheet(_model(model)), self.root, Path(path), extra, VERSION)
        if not n:
            out.unlink()
            raise UserError("Реестр пуст: оборудование ещё не подобрано.", "empty")
        return {"path": str(out), "folder": str(out.parent), "count": n}

    def docs_files(self, code: str) -> dict:
        """Список файлов со страницы артикула изготовителя."""
        return self._net(lambda: {"files": netdocs.article_files(self.root, code)})

    def docs_check(self, url: str) -> dict:
        return netdocs.check(url)

    def docs_get(self, url: str, folder: str, item: str, name: str) -> dict:
        """Один документ — в папку folder/item. По одному за запрос: между файлами программа отвечает на остальное."""
        def run() -> dict:
            return {"path": str(netdocs.download(url, Path(folder) / netdocs.safe(item), name))}
        try:
            return self._net(run)
        except OSError as exc:
            raise UserError(f"файл не записан: {exc}", "file") from exc

    @staticmethod
    def _net(fn: Callable[[], dict]) -> dict:
        try:
            return fn()
        except ValueError as exc:
            raise UserError(str(exc), "net") from exc

    def release(self, model: dict, project: dict, folder: str, name: str, skip: list[str] | None = None,
                kinds: list[str] | None = None, uute_set: bool = False) -> dict:
        """Комплект выпуска в одну папку: схема DXF, чертежи PDF, спецификация, протокол проверок, опросные листы,
        расчётная записка и файл проекта той же версии. skip — что не нужно: scheme (с протоколом
        проверок), pdf, spec, report, startup, protocols, questionnaires, project. kinds — задания смежникам: выдаются
        вместе с комплектом, номер выдачи записывается и в файл проекта. uute_set — добавить проект узла учёта."""
        off = set(skip or ())
        m = _model(model)
        sheet = self._sheet(m)
        safe = "".join(ch if ch.isalnum() or ch in " .-_()" else "_" for ch in name).strip() or "ИТП"
        base = Path(folder) / safe
        base.mkdir(parents=True, exist_ok=True)
        code = "".join(ch if ch.isalnum() or ch in ".-_" else "_" for ch in (m.project.code or "ИТП"))
        files: list[str] = []
        dxf = base / f"{code} схема.dxf"
        if "scheme" not in off:
            build_doc(sheet, self.lib_dxf, album=True).saveas(dxf)
            files.append(str(dxf))
        if "pdf" not in off:
            files.append(str(pdf.write(sheet, self.lib_dxf, base / f"{code} чертежи.pdf")[0]))
        if "spec" not in off:
            xlsx = base / f"{code} спецификация.xlsx"
            write_xlsx(sheet.spec, xlsx, m, VERSION)
            files.append(str(xlsx))
            files.append(str(write_docx(sheet.spec, xlsx.with_suffix(".docx"), m)))
        pr = run_checks(sheet, dxf if "scheme" not in off else None)
        if "scheme" not in off:
            save_protocol(pr, base / f"{code} проверки")
            files.append(str(base / f"{code} проверки.checks.txt"))
        ol = base / f"{code} опросные листы.xlsx"
        if "questionnaires" not in off and write_questionnaires(sheet.spec, ol, m, VERSION):
            files.append(str(ol))
        if "report" not in off:
            files.append(str(write_report(sheet, base / f"{code} расчётная записка.docx", VERSION)))
        if "startup" not in off:
            files.append(str(startup.write(sheet, base / f"{code} режимная карта и пуск.docx", VERSION)))
        if "protocols" not in off:
            files += self._protocols(sheet, base, f"{code} ")
        if uute_set:
            files += [str(self._uute(sheet, base / f"{code} УУТЭ {name}", kind))
                      for name, kind in (("записка", "docx"), ("чертежи", "dxf"), ("чертежи", "pdf"))]
        issued: dict = {}
        if kinds:
            r = self.tasks_issue(model, kinds, str(base), project.get("tasks"))
            files += r["files"]
            now = int(time.time() * 1000)
            issued = {k: {"no": v["no"], "at": now, "rows": v["rows"]} for k, v in r["issued"].items()}
            project = {**project, "tasks": {**(project.get("tasks") or {}), **issued}}
        if "project" not in off:
            files.append(self.save(str(base / f"{code}.itp"), project)["path"])
        return {"folder": str(base), "files": files, "checks_ok": pr.ok, "issued": issued}

    def _protocols(self, sheet: Any, base: Path, prefix: str) -> list[str]:
        blocks = {i.block for i in sheet.d.inserts}
        todo: list[tuple[str, Callable[..., tuple[Path, int]]]] = []
        if "ITP_TO_PLAST" in blocks:
            todo.append(("ТО", write_protocol))
        if "ITP_NASOS" in blocks:
            todo.append(("насосов", pumpselect.write_protocol))
        todo += [("клапанов", valveselect.write_protocol), ("арматуры и приборов", fitselect.write_protocol)]
        return [str(fn(sheet, self.root, base / f"{prefix}протокол подбора {name}.docx", VERSION)[0])
                for name, fn in todo]

    def parse_tu(self, path: str = "", data: str = "") -> dict:
        """Значения из ТУ в PDF (текстовый слой): со страницей и фрагментом для проверки.
        Файл — путем или содержимым в base64 (перетаскивание в окно программы: у файла нет пути)."""
        from generators.dxf.tu_pdf import parse_pdf
        try:
            if data:
                with tempfile.TemporaryDirectory() as d:
                    tmp = Path(d) / "tu.pdf"
                    tmp.write_bytes(base64.b64decode(data, validate=True))
                    return parse_pdf(tmp)
            return parse_pdf(Path(path))
        except (ValueError, binascii.Error) as exc:
            raise UserError(str(exc), "file") from exc

    # ------------------------------------------------------------------ каталог и шаблоны мастерской
    def catalog_get(self) -> dict:
        try:
            return {"items": userlib.load_catalog(), "path": str(userlib.catalog_path())}
        except ValueError as exc:
            raise UserError(str(exc), "file") from exc

    def catalog_put(self, items: list) -> dict:
        try:
            return {"items": userlib.save_catalog(items), "path": str(userlib.catalog_path())}
        except ValueError as exc:
            raise UserError(str(exc), "model") from exc

    def catalog_match(self, model: dict, keys: list[str]) -> dict:
        sheet = self._sheet(_model(model))
        try:
            items = userlib.load_catalog()
        except ValueError as exc:
            raise UserError(str(exc), "file") from exc
        return match_catalog(sheet, keys, items)

    def settings_get(self) -> dict:
        """Настройки мастерской и сведения для раздела «О программе»."""
        def lib(name: str) -> dict:
            return json.loads((self.root / "library" / f"{name}.json").read_text(encoding="utf-8"))
        pumps, valves = lib("pumps"), lib("valves")
        about = {"folder": str(userlib.user_dir()), "hx": len(lib("ridan_nn")["models"]),
                 "pumps": sum(len(s["models"]) for s in pumps["series"]),
                 "valves": sum(len(x["models"]) for x in valves.values() if isinstance(x, dict))}
        try:
            return {"values": userlib.load_settings(), "about": about, "error": ""}
        except ValueError as exc:      # испорченный файл не мешает работать: программа скажет и возьмёт заводские
            return {"values": userlib.clean_settings({}), "about": about, "error": str(exc)}

    def settings_put(self, values: dict) -> dict:
        try:
            return {"values": userlib.save_settings(values)}
        except (ValueError, OSError) as exc:
            raise UserError(str(exc), "file") from exc

    def templates(self) -> dict:
        return {"items": userlib.list_templates(), "folder": str(userlib.user_dir() / "templates")}

    def template_save(self, name: str, project: dict, note: str = "") -> dict:
        try:
            return userlib.save_template(name, project, note)
        except ValueError as exc:
            raise UserError(str(exc), "model") from exc

    def template_load(self, name: str) -> dict:
        try:
            return userlib.load_template(name)
        except (ValueError, KeyError) as exc:
            raise UserError(str(exc), "file") from exc

    def template_delete(self, name: str) -> dict:
        try:
            return userlib.delete_template(name)
        except ValueError as exc:
            raise UserError(str(exc), "model") from exc

    # ------------------------------------------------------------------ копии несохранённой работы
    def draft_put(self, draft: str, project: dict, path: str = "") -> dict:
        try:
            return userlib.draft_put(draft, project, path)
        except (ValueError, OSError) as exc:
            raise UserError(str(exc), "file") from exc

    def draft_list(self) -> dict:
        return userlib.draft_list()

    def draft_load(self, draft: str) -> dict:
        try:
            return userlib.draft_load(draft)
        except ValueError as exc:
            raise UserError(str(exc), "file") from exc

    def draft_drop(self, draft: str) -> dict:
        try:
            return userlib.draft_drop(draft)
        except (ValueError, OSError) as exc:
            raise UserError(str(exc), "file") from exc

    def try_fix(self, model: dict, patch: dict, check: str) -> dict:
        """Вариант решения для проверки гидравлики: схема с правкой против последней собранной."""
        base = self._sheet_last
        if base is None or base.press is None:
            raise UserError("Схема ещё не собрана.", "model")
        new = self._sheet(_model(fixes.patched(model, patch)))
        if new.press is None:
            raise UserError("Гидравлика не посчитана.", "model")
        return fixes.verdict(check, base, new)

    def _sheet(self, m: ProjectModel):
        """Собранная схема. Подбор, документы и просмотр спрашивают одну и ту же — собирается она один раз."""
        key = m.model_dump_json()
        if key in self._sheets:
            self._sheets.move_to_end(key)
            return self._sheets[key]
        try:
            sheet = build_sheet(m, self.root)
        except LayoutError as exc:
            raise UserError(str(exc), "layout") from exc
        except CalcError as exc:
            raise UserError(str(exc), "model") from exc
        self._sheets[key] = sheet
        while len(self._sheets) > SHEETS_KEPT:
            self._sheets.popitem(last=False)
        return sheet

    def save(self, path: str, project: dict) -> dict:
        data = {"format": FILE_FORMAT, "format_version": 1, "app_version": VERSION, "project": project}
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        # запись через временный файл: сбой посреди записи не портит проект (ТЗ 10, надёжность)
        fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".itp-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
            os.replace(tmp, target)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
        return {"path": str(target)}

    def open(self, path: str) -> dict:
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise UserError(f"Не удалось прочитать файл проекта: {exc}", "file") from exc
        if not isinstance(data, dict) or data.get("format") != FILE_FORMAT:
            raise UserError("Это не файл проекта ИТП-Конструктора.", "file")
        ver = str(data.get("app_version") or "")
        return {"project": data["project"], "path": str(path), "app_version": ver,
                "calc_changes": update.calc_changes(ver) if ver != VERSION else []}

    # ------------------------------------------------------------------ протокол
    def handle(self, req: dict) -> dict:
        rid = req.get("id")
        cmd = str(req.get("cmd"))
        args = req.get("args") or {}
        commands: dict[str, Callable[..., dict]] = {"ping": self.ping, "generate": self.generate,
                                                    "export": self.export, "save": self.save, "open": self.open,
                                                    "spec_file": self.spec_file, "pdf": self.pdf,
                                                    "questionnaires": self.questionnaires,
                                                    "import_questionnaires": self.import_questionnaires,
                                                    "render": self.render, "page": self.page,
                                                    "tasks_issue": self.tasks_issue, "tasks_diff": self.tasks_diff,
                                                    "changes": self.changes, "try_fix": self.try_fix,
                                                    "update_get": self.update_get, "update_run": self.update_run,
                                                    "report": self.report, "startup": self.startup, "uute": self.uute,
                                                    "preview": self.preview,
                                                    "release": self.release,
                                                    "hx_select": self.hx_select, "hx_protocol": self.hx_protocol,
                                                    "pump_select": self.pump_select,
                                                    "pump_protocol": self.pump_protocol,
                                                    "valve_select": self.valve_select,
                                                    "valve_protocol": self.valve_protocol,
                                                    "fit_select": self.fit_select, "fit_protocol": self.fit_protocol,
                                                    "verify": self.verify, "documents": self.documents,
                                                    "docs_register": self.docs_register,
                                                    "docs_files": self.docs_files, "docs_check": self.docs_check,
                                                    "docs_get": self.docs_get, "parse_tu": self.parse_tu,
                                                    "catalog_get": self.catalog_get, "catalog_put": self.catalog_put,
                                                    "catalog_match": self.catalog_match,
                                                    "settings_get": self.settings_get,
                                                    "settings_put": self.settings_put, "templates": self.templates,
                                                    "template_save": self.template_save,
                                                    "template_load": self.template_load,
                                                    "template_delete": self.template_delete,
                                                    "draft_put": self.draft_put, "draft_list": self.draft_list,
                                                    "draft_load": self.draft_load, "draft_drop": self.draft_drop}
        fn = commands.get(cmd)
        if fn is None:
            return {"id": rid, "ok": False, "kind": "protocol", "error": f"неизвестная команда {cmd!r}"}
        try:
            return {"id": rid, "ok": True, "result": fn(**args)}
        except UserError as exc:
            return {"id": rid, "ok": False, "kind": exc.kind, "error": str(exc)}
        except Exception as exc:  # сбой не должен ронять процесс: программа покажет сообщение
            import traceback
            traceback.print_exc(file=sys.stderr)
            return {"id": rid, "ok": False, "kind": "internal", "error": f"{type(exc).__name__}: {exc}"}
