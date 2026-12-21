"""Запуск: python -m generators.dxf проект.json [-o каталог] [--no-pdf]

Выход: <шифр>_схема.dxf, протокол проверок (.checks.txt/.json), спецификация XLSX, превью PDF.
Код возврата 0 — проверки 7.4 пройдены, 1 — есть ошибки проверок, 2 — схему собрать нельзя.
"""
from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

from .assemble import build_sheet, load_json
from .checks import run_checks, save_protocol
from .dsl import LayoutError
from .emit import write_dxf
from .model import ProjectModel
from .spec import write_xlsx

ROOT = Path(__file__).resolve().parents[2]


def safe_name(s: str) -> str:
    return re.sub(r"[^\w.\- ]+", "_", s).strip("_ ") or "scheme"


def generate(project_path: Path, out_dir: Path, pdf: bool = True, root: Path = ROOT) -> tuple[Path, bool]:
    model = ProjectModel.model_validate(load_json(project_path))
    sheet = build_sheet(model, root)
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = safe_name(model.project.code)
    dxf = out_dir / f"{stem}_scheme.dxf"
    write_dxf(sheet, root / "library" / "ITP_UGO_library.dxf", dxf)
    write_xlsx(sheet.spec, out_dir / f"{stem}_spec.xlsx", model, sheet.man.version)
    pr = run_checks(sheet, dxf)
    save_protocol(pr, out_dir / f"{stem}_scheme")
    if pdf:
        from .preview import render_pdf
        render_pdf(dxf, out_dir / f"{stem}_scheme.pdf", f"{model.project.code} · {sheet.template['title']}")
    return dxf, pr.ok


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Генератор принципиальной схемы ИТП (прототип)")
    ap.add_argument("project", type=Path, help="JSON модели проекта")
    ap.add_argument("-o", "--out", type=Path, default=Path("out"))
    ap.add_argument("--no-pdf", action="store_true")
    a = ap.parse_args(argv)
    t0 = time.perf_counter()
    try:
        dxf, ok = generate(a.project, a.out, pdf=not a.no_pdf)
    except LayoutError as exc:
        print(f"Схему собрать нельзя: {exc}", file=sys.stderr)
        return 2
    print(f"{dxf} · {time.perf_counter() - t0:.1f} с · проверки: {'пройдены' if ok else 'есть ошибки, см. протокол'}")
    return 0 if ok else 1
