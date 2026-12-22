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


# слои просмотра, которые можно скрыть в программе (на выпуск DXF не влияют)
KIP_BLOCKS = {"ITP_MANOMETR", "ITP_TERMOMETR", "ITP_DATCHIK"}
AUTO_BLOCKS = {"ITP_KONTROLLER", "ITP_TEPLOVYCH"}
LAYER_GROUPS = ("kip", "auto", "leaders", "dn")


def _hidden(e, hidden: set[str]) -> bool:
    t, layer = e.dxftype(), e.dxf.layer
    if "kip" in hidden and t == "INSERT" and e.dxf.name in KIP_BLOCKS:
        return True
    if "auto" in hidden and (layer in ("ITP_SIGNAL", "ITP_IMPULS") or t == "INSERT" and e.dxf.name in AUTO_BLOCKS):
        return True
    if "leaders" in hidden and layer == "ITP_VYNOSKA":
        return True
    return "dn" in hidden and t == "TEXT" and e.dxf.text.startswith("DN ")


def render_svg(doc: DxfDocument, font: Path | None = None, hidden: set[str] | None = None) -> str:
    use_font(font)
    doc.layers.get("ITP_PORT").off()
    backend = svg.SVGBackend()
    cfg = Configuration(background_policy=BackgroundPolicy.WHITE, color_policy=ColorPolicy.COLOR,
                        lineweight_policy=LineweightPolicy.ABSOLUTE, lineweight_scaling=0.5)
    hide = set(hidden or ())
    Frontend(RenderContext(doc), backend, config=cfg).draw_layout(
        doc.modelspace(), filter_func=(lambda e: not _hidden(e, hide)) if hide else None)
    page = layout.Page(0, 0, layout.Units.mm, margins=layout.Margins.all(MARGIN))
    return backend.get_string(page, settings=layout.Settings(fit_page=False, scale=1))
