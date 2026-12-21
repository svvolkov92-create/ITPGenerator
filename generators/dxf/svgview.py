"""SVG-предпросмотр схемы из документа в памяти (без matplotlib) — для живой схемы в программе."""
from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from ezdxf.addons.drawing import Frontend, RenderContext, layout, svg
from ezdxf.addons.drawing.config import BackgroundPolicy, ColorPolicy, Configuration, LineweightPolicy
from ezdxf.document import Drawing as DxfDocument
from ezdxf.fonts import fonts

_scanned: set[str] = set()
MARGIN = 4.0          # поля предпросмотра вокруг листа, мм (pickmap переводит щелчок с их учётом)


def use_font(font: Path | None) -> None:
    """Чертёжный шрифт — для предпросмотра, даже если он не установлен в системе.
    Сканируется отдельная папка с одним файлом: сканировать системную папку шрифтов долго."""
    if not font or not font.is_file() or str(font) in _scanned:
        return
    folder = Path(tempfile.gettempdir()) / "itp-constructor-fonts"
    folder.mkdir(exist_ok=True)
    shutil.copyfile(font, folder / font.name)
    fonts.font_manager.scan_folder(folder)
    _scanned.add(str(font))


def render_svg(doc: DxfDocument, font: Path | None = None) -> str:
    use_font(font)
    doc.layers.get("ITP_PORT").off()
    backend = svg.SVGBackend()
    cfg = Configuration(background_policy=BackgroundPolicy.WHITE, color_policy=ColorPolicy.COLOR,
                        lineweight_policy=LineweightPolicy.ABSOLUTE, lineweight_scaling=0.5)
    Frontend(RenderContext(doc), backend, config=cfg).draw_layout(doc.modelspace())
    page = layout.Page(0, 0, layout.Units.mm, margins=layout.Margins.all(MARGIN))
    return backend.get_string(page, settings=layout.Settings(fit_page=False, scale=1))
