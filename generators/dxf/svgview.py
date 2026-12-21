"""SVG-предпросмотр схемы из документа в памяти (без matplotlib) — для живой схемы в программе."""
from __future__ import annotations

from ezdxf.addons.drawing import Frontend, RenderContext, layout, svg
from ezdxf.addons.drawing.config import BackgroundPolicy, ColorPolicy, Configuration, LineweightPolicy
from ezdxf.document import Drawing as DxfDocument


def render_svg(doc: DxfDocument) -> str:
    doc.layers.get("ITP_PORT").off()
    backend = svg.SVGBackend()
    cfg = Configuration(background_policy=BackgroundPolicy.WHITE, color_policy=ColorPolicy.COLOR,
                        lineweight_policy=LineweightPolicy.ABSOLUTE, lineweight_scaling=0.5)
    Frontend(RenderContext(doc), backend, config=cfg).draw_layout(doc.modelspace())
    page = layout.Page(0, 0, layout.Units.mm, margins=layout.Margins.all(4))
    return backend.get_string(page, settings=layout.Settings(fit_page=False, scale=1))
