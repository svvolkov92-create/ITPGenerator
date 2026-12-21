"""Команды модуля схемы: generate, export, open, save, ping."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

from pydantic import ValidationError

from generators.dxf.answers import read_answers, reconcile
from generators.dxf.assemble import build_sheet
from generators.dxf.calcparams import CalcError
from generators.dxf.checks import run_checks, save_protocol
from generators.dxf.dsl import LayoutError
from generators.dxf.emit import build_doc
from generators.dxf.manifest import Manifest
from generators.dxf.model import ProjectModel
from generators.dxf.pickmap import pick_map, spec_rows
from generators.dxf.questionnaire import pending, write_questionnaires
from generators.dxf.spec import write_xlsx
from generators.dxf.svgview import render_svg

from . import VERSION

FILE_FORMAT = "itp-constructor-project"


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
            lines.append(f"{where}: {e['msg']}")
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

    # ------------------------------------------------------------------ команды
    def ping(self) -> dict:
        return {"version": VERSION, "library": self.manifest.version}

    def generate(self, model: dict) -> dict:
        t0 = time.perf_counter()
        m = _model(model)
        try:
            sheet = build_sheet(m, self.root)
        except LayoutError as exc:
            raise UserError(str(exc), "layout") from exc
        except CalcError as exc:
            raise UserError(str(exc), "model") from exc
        doc = build_doc(sheet, self.lib_dxf)
        svg = render_svg(doc, self.manifest.font_path)
        pr = run_checks(sheet)
        counted = [i for i in sheet.d.inserts if self.manifest.block(i.block).counted]
        calc_warnings = sheet.hydro.all_warnings() if sheet.hydro else []
        n_quest = len(pending(sheet.spec))
        return {
            "svg": svg,
            "template": sheet.template["id"],
            "template_title": sheet.template["title"],
            "checks": pr.checks,
            "checks_ok": pr.ok,
            "spec": spec_rows(sheet),
            "questionnaires": n_quest,
            "calc_warnings": calc_warnings,
            "summary": _summary(sheet, counted, calc_warnings, n_quest, pr),
            "warnings": sheet.warnings,
            "counts": {"elements": len(counted), "positions": len(sheet.spec)},
            "format": sheet.format.name if sheet.format else "",
            "rows": sheet.rows,
            "pick": pick_map(sheet),
            "ms": round((time.perf_counter() - t0) * 1000),
        }

    def export(self, model: dict, path: str) -> dict:
        """Схема DXF + спецификация XLSX + протокол проверок рядом, с одним именем."""
        m = _model(model)
        try:
            sheet = build_sheet(m, self.root)
        except LayoutError as exc:
            raise UserError(str(exc), "layout") from exc
        except CalcError as exc:
            raise UserError(str(exc), "model") from exc
        dxf = Path(path)
        if dxf.suffix.lower() != ".dxf":
            dxf = dxf.with_name(dxf.name + ".dxf")
        dxf.parent.mkdir(parents=True, exist_ok=True)
        build_doc(sheet, self.lib_dxf).saveas(dxf)
        stem = dxf.with_suffix("")
        xlsx = Path(f"{stem} спецификация.xlsx")
        write_xlsx(sheet.spec, xlsx, m, self.manifest.version)
        pr = run_checks(sheet, dxf)
        save_protocol(pr, Path(f"{stem} проверки"))
        return {"dxf": str(dxf), "xlsx": str(xlsx), "checks": f"{stem} проверки.checks.txt",
                "checks_ok": pr.ok, "folder": str(dxf.parent)}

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

    def _sheet(self, m: ProjectModel):
        try:
            return build_sheet(m, self.root)
        except LayoutError as exc:
            raise UserError(str(exc), "layout") from exc
        except CalcError as exc:
            raise UserError(str(exc), "model") from exc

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
        return {"project": data["project"], "path": str(path)}

    # ------------------------------------------------------------------ протокол
    def handle(self, req: dict) -> dict:
        rid = req.get("id")
        cmd = str(req.get("cmd"))
        args = req.get("args") or {}
        commands: dict[str, Callable[..., dict]] = {"ping": self.ping, "generate": self.generate,
                                                    "export": self.export, "save": self.save, "open": self.open,
                                                    "questionnaires": self.questionnaires,
                                                    "import_questionnaires": self.import_questionnaires}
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
